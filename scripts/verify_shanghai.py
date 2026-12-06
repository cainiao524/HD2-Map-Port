"""Decode the built Shanghai physics and compare it with source triangles, offline."""
import collections
import csv
import hashlib
import io
import itertools
import json
import math
import os
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np

import build_tcs_iceworld as backend
import cms_decode
import glb_np
import hd2data as hd
import remake
from gmod_source import Assets, BSP, StudioModel, atomic_json, phy_solids

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "extracted_shanghai"
BUILD = ROOT / "build" / "tcs-shanghai-keeplogic"
TOLERANCE = 0.008


def bounds(triangles):
    points = triangles.reshape(-1, 3)
    return np.array([points.min(0), points.max(0)])


def compare_triangles(source, decoded, samples=96):
    assert source.shape == decoded.shape, (source.shape, decoded.shape)
    error = float(np.abs(bounds(source) - bounds(decoded)).max())
    assert error <= TOLERANCE, ("bounds differ", error)
    buckets = collections.defaultdict(list)
    for index, cell in enumerate(np.floor(decoded.mean(1) / 0.05).astype(np.int64)):
        buckets[tuple(cell)].append(index)
    maximum = 0.0
    selected = np.unique(np.linspace(0, len(source) - 1, min(samples, len(source))).astype(int))
    permutations = list(itertools.permutations(range(3)))
    for index in selected:
        triangle = source[index]
        cell = np.floor(triangle.mean(0) / 0.05).astype(np.int64)
        candidates = [candidate for offset in itertools.product((-1, 0, 1), repeat=3)
                      for candidate in buckets.get(tuple(cell + offset), ())]
        assert candidates, ("triangle centroid missing", triangle.tolist())
        possible = decoded[candidates]
        distances = [np.linalg.norm(possible[:, permutation] - triangle, axis=2).max(1) for permutation in permutations]
        distance = float(np.min(distances))
        maximum = max(maximum, distance)
        assert distance <= TOLERANCE, ("sample differs", distance)
    return dict(triangles=len(source), bounds_error_m=error, sampled_triangles=len(selected),
                sampled_vertices=3 * len(selected), maximum_sample_error_m=maximum)


def source_groups():
    remake.frame()
    grouped = collections.defaultdict(list)
    for primitive in remake._cache["phys"]:
        assert remake.hd2_material(primitive["mesh"]) == primitive["mesh"].removeprefix("physics_")
        grouped[remake.hd2_material(primitive["mesh"])].append(remake.to_hd2(primitive["pos"])[primitive["idx"]])
    result = {}
    for material, pieces in grouped.items():
        triangles = np.concatenate(pieces)
        result[material] = dict(raw_triangles=len(triangles), source_bounds_m=bounds(triangles).tolist())
    return result


def verify_collision(pack):
    shapes = remake.collision_meshes()
    expected_groups = source_groups()
    actual_groups = {}
    details = []
    for start in range(0, len(shapes), backend.COL_CHUNK):
        part = shapes[start:start + backend.COL_CHUNK]
        low = np.min([bounds(shape.tris)[0] for shape in part], axis=0)
        high = np.max([bounds(shape.tris)[1] for shape in part], axis=0)
        placement = np.array([(low[0] + high[0]) / 2, (low[1] + high[1]) / 2, -backend.COL_SINK])
        name = remake.NAME + f"_col_{start // backend.COL_CHUNK:03d}"
        resource = pack.read(hd.TYPE["physics"], hd.h64(name), 0)
        assert resource, name
        actor_offset = struct.unpack_from("<I", resource, 0x4C)[0]
        assert resource[actor_offset:actor_offset + 4] == b"AR  "
        actor_count = struct.unpack_from("<I", resource, actor_offset + 4)[0]
        assert actor_count == len(part)
        for local_index, shape in enumerate(part):
            actor = actor_offset + struct.unpack_from("<I", resource, actor_offset + 8 + local_index * 4)[0]
            actual_material = struct.unpack_from("<I", resource, actor + 0x44)[0]
            assert actual_material == backend.pw.thin(shape.material)
            assert shape.material in ("concrete", "stone", "metal", "wood", "gravel")
            decoded = np.array(cms_decode.decode(cms_decode.tag_of(resource, local_index))["tris"]) + placement
            assert 0 < len(decoded) <= 20000
            compared = compare_triangles(shape.tris, decoded)
            compared.update(shape=start + local_index, unit=name, material=shape.material, bounds_m=bounds(decoded).tolist())
            details.append(compared)
            group = actual_groups.setdefault(shape.material, dict(triangles=0, shapes=0, bounds=np.array([[np.inf] * 3, [-np.inf] * 3])))
            group["triangles"] += len(decoded)
            group["shapes"] += 1
            group["bounds"][0] = np.minimum(group["bounds"][0], bounds(decoded)[0])
            group["bounds"][1] = np.maximum(group["bounds"][1], bounds(decoded)[1])
            print("decoded", start + local_index, shape.material, len(decoded), "triangles", flush=True)
    for material, actual in actual_groups.items():
        expected = expected_groups[material]
        assert actual["triangles"] == sum(len(shape.tris) for shape in shapes if shape.material == material)
        expected.update(triangles=actual["triangles"], shapes=actual["shapes"], decoded_bounds_m=actual["bounds"].tolist(),
                        dropped_degenerate=expected["raw_triangles"] - actual["triangles"])
        assert np.abs(np.array(expected["source_bounds_m"]) - actual["bounds"]).max() <= TOLERANCE
    return dict(groups=expected_groups, shapes=len(shapes), units=math.ceil(len(shapes) / backend.COL_CHUNK),
                triangles=sum(item["triangles"] for item in details), details=details,
                sampled_vertices=sum(item["sampled_vertices"] for item in details),
                maximum_sample_error_m=max(item["maximum_sample_error_m"] for item in details))


def verify_visual(pack):
    document, primitives = glb_np.primitives(remake.WORLD)
    for primitive in primitives:
        assert np.isfinite(primitive["pos"]).all()
        assert np.isfinite(primitive["uv"]).all()
        assert np.isfinite(primitive["nrm"]).all()
        assert len(primitive["pos"]) <= 65536
        primitive["material"] = remake.mat_key(document["materials"][primitive["material_index"]])
    primitives.sort(key=lambda primitive: primitive["material"])
    chunks, current, vertices, names = [], [], 0, set()
    for primitive in primitives:
        if current and (vertices + len(primitive["pos"]) > 1200000 or len(names | {primitive["material"]}) > 64):
            chunks.append(current)
            current, vertices, names = [], 0, set()
        current.append(primitive)
        vertices += len(primitive["pos"])
        names.add(primitive["material"])
    chunks.append(current)
    result = []
    for index, chunk in enumerate(chunks):
        name = remake.NAME + (f"_part{index}" if index else "")
        gpu = pack.read(hd.TYPE["unit"], hd.h64(name), 2)
        assert gpu and pack.read(hd.TYPE["unit"], hd.h64(name), 0)
        result.append(dict(name=name, vertices=sum(len(piece["pos"]) for piece in chunk),
                           triangles=sum(len(piece["idx"]) for piece in chunk), materials=len({piece["material"] for piece in chunk}),
                           gpu_bytes=len(gpu)))
    return result


def footprint_and_controls(report):
    backend.MAP, backend.NAME = "shanghai", remake.NAME
    backend.set_layout()
    cx, cy, z0 = remake.frame()
    low, high = np.array(report["bounds_units"]) * 0.0254 - np.array([cx, cy, z0])
    platform = backend.PLATFORM
    needed = [min(low[0], platform[0]) - 35, min(low[1], platform[2]) - 35,
              max(high[0], platform[1]) + 35, max(high[1], platform[3]) + 35]
    text = (ROOT / "tcs_area_shanghai.txt").read_text("utf-8")
    lot = [float(value) for value in re.search(r"# tcs lot: (.*)", text)[1].split()]
    circles = [[float(value) for value in line.split()[1:]] for line in text.splitlines() if line.startswith("circle ")]
    assert len(circles) <= 64 and all(0 < circle[2] < 400 for circle in circles)
    assert lot[0] <= needed[0] and lot[1] <= needed[1] and lot[2] >= needed[2] and lot[3] >= needed[3], (lot, needed)
    corners = [[horizontal, vertical] for horizontal in (lot[0], lot[2]) for vertical in (lot[1], lot[3])]
    maximum_corner = max(math.hypot(*corner) for corner in corners)
    maximum_circle = max(math.hypot(horizontal, vertical) + radius for horizontal, vertical, radius in circles)
    assert maximum_corner < 778.24 and maximum_circle < 778.24
    tile_errors = []
    for horizontal, vertical, radius in circles:
        for offset_x, offset_y in itertools.product((-56.25, 56.25), repeat=2):
            corner = np.array([horizontal + offset_x, vertical + offset_y], np.float32).astype(float)
            center = np.array([horizontal, vertical], np.float32).astype(float)
            tile_errors.append(float(np.linalg.norm(corner - center) - np.float32(radius)))
    assert max(tile_errors) <= 0 and len({circle[0] for circle in circles}) == 8 and len({circle[1] for circle in circles}) == 8
    controls = [dict(control, likely_gate="D building elevator" if control["name"].startswith("d_ele") else control["likely_gate"])
                for control in report["controls"]]
    control_path = OUTPUT / "doors_buttons.tsv"
    with control_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=chr(9))
        writer.writerow(["hammer_id", "class", "name", "source_xyz_units", "spawn_xyz_units", "stamp_xyz_m", "spawnpos", "parent", "probable_gate", "skipped"])
        for control in controls:
            position = np.array(control["spawn_origin"]) * 0.0254 - [cx, cy, z0]
            writer.writerow([control["id"], control["classname"], control["name"], control["source_origin"], control["spawn_origin"],
                             np.round(position, 4).tolist(), control["spawnpos"], control["parent"], control["likely_gate"],
                             control["id"] in report["door_skip"] or control["name"] in report["door_skip"]])
    return dict(frame_m=[cx, cy, z0], visual_bounds_m=[low.tolist(), high.tolist()], platform=list(platform),
                chargers=backend.CHARGER_ROW, egg=backend.EGG_AT, extraction=backend.LZ_AT, lift=remake.MAP_LIFT,
                required_lot_with_35m_margin=needed, lot=lot, circles=len(circles), maximum_corner_radius_m=maximum_corner,
                maximum_circle_radius_m=maximum_circle, controls_file=str(control_path),
                tile_corner_maximum_excess_m=max(tile_errors), area_sha256=hashlib.sha256(text.encode()).hexdigest(),
                controls_groups=dict(collections.Counter(control["likely_gate"] for control in controls)))


def scale_proof():
    bsp = BSP(OUTPUT / "gma" / "maps" / "gm_bf4shanghai.bsp")
    assets = Assets(OUTPUT / "gma", os.environ.get("HD2_GMOD_DIR", "F:/Game/Steam/steamapps/common/GarrysMod"), bsp)
    model_name = "models/props_c17/oildrum001"
    model = StudioModel(assets, model_name + ".mdl")
    visual = np.concatenate([primitive["pos"] for primitive in model.primitives])
    solids, _ = phy_solids(assets.read(model_name + ".phy"))
    physical = np.concatenate([solid["triangles"].reshape(-1, 3) for solid in solids])
    visual_height = float(np.ptp(visual, axis=0)[2])
    physical_height = float(np.ptp(physical, axis=0)[2] * 0.0254)
    measured = physical_height / visual_height
    assert abs(measured - 0.0254) < 1e-8
    original = ROOT / "extracted_bf4" / "assembled" / "siege_tower_assembled.obj"
    vertices = np.array([[float(value) for value in line.split()[1:4]] for line in original.read_text().splitlines() if line.startswith("v ")])
    body = vertices[vertices[:, 1] > 30]
    return dict(metres_per_unit=0.0254, measured_metres_per_unit=measured, oildrum_vvd_height_units=visual_height,
                oildrum_phy_height_m=physical_height, bf4_body_width_depth_m=np.ptp(body, axis=0)[[0, 2]].tolist(),
                bf4_top_above_lobby_m=float(vertices[:, 1].max()), gmod_c_tower_top_units=8669, gmod_street_units=192,
                gmod_c_tower_height_above_street_m=(8669 - 192) * 0.0254,
                elevator_door_height_units=110, elevator_door_height_m=110 * 0.0254,
                note="GMod is a rebuilt map, not a dimension-identical BF4 extraction; oversized doors are not a reason to rescale it.")


def main():
    remake.configure("shanghai")
    report = json.loads((OUTPUT / "report.json").read_text("utf-8"))
    log = (ROOT / "build" / "shanghai_backend.log").read_text("utf-8")
    assert "read back OK:" in log, "backend build did not finish"
    inputs = [Path(remake.WORLD), Path(remake.PHYS)]
    bundle = BUILD / (backend.TCS_BUNDLE + ".patch_0")
    assert bundle.stat().st_mtime >= max(path.stat().st_mtime for path in inputs)
    pack = hd.DataDir(str(BUILD), files=[str(bundle)])
    collision = verify_collision(pack)
    assert sum(group["raw_triangles"] for group in collision["groups"].values()) == report["physics"]["placed_triangles"]
    visual = verify_visual(pack)
    texture_stats = report["texture_stats"]
    result = dict(ok=True, read_back="read back OK", collision=collision, visual_units=visual,
                  scale_proof=scale_proof(),
                  visual_triangles=sum(unit["triangles"] for unit in visual), layout=footprint_and_controls(report),
                  textures=dict(decoded=len(texture_stats), downscaled=sum(item["downscaled"] for item in texture_stats.values()),
                                colour=sum(key.startswith("colour:") for key in texture_stats), normals=sum(key.startswith("normal:") for key in texture_stats),
                                errors=report["texture_errors"], displacement_blends=report["counts"].get("displacements_blend_baked", 0)),
                  counts=report["counts"], missing_models=report["missing_models"], phy_visual_fallbacks=report["phy_visual_fallbacks"],
                  phy_checksum_warnings=report["phy_checksum_warnings"], source_material_count=len(report["materials"]),
                  missing_materials={name:recipe for name, recipe in report["materials"].items() if recipe.get("shader") == "missing"},
                  searched_vpks=report["searched_vpks"], unresolved_lookup_paths=report["missing_assets"],
                  gpu_bytes=sum(path.stat().st_size for path in BUILD.glob("*.gpu_resources")),
                  build_bytes=sum(path.stat().st_size for path in BUILD.iterdir() if path.is_file()),
                  frontend_fingerprint=json.loads((OUTPUT / "convert.done.json").read_text())["fingerprint"])
    assert result["gpu_bytes"] <= 2.5 * 1024 ** 3, "GPU budget exceeded"
    result["pack_files"] = {path.name:dict(bytes=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
                            for path in BUILD.iterdir() if path.is_file()}
    atomic_json(ROOT / "build" / "shanghai_verification.json", result)
    print("Shanghai verification OK", len(visual), "visual units", collision["shapes"], "shapes", collision["triangles"], "triangles", flush=True)


if __name__ == "__main__":
    main()
