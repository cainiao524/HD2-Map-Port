"""Resumable, offline GMod Shanghai front end. Run with python -I."""
import argparse
import collections
import hashlib
import json
import math
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from PIL import Image

from gmod_glb import GLB, SCALE
from gmod_source import (Assets, BSP, GMA, StudioModel, atomic_json, brush_polygons,
                         decode_vtf, displacement, phy_solids, source_rotation, triangulate, unpack)

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "extracted_shanghai"
MAP = "gm_bf4shanghai"
SOURCE = Path(os.environ.get("HD2_GMOD_GMA", "F:/Game/Steam/steamapps/workshop/content/4000/3814870430/gmpublisher.gma"))
INSTALL = Path(os.environ.get("HD2_GMOD_DIR", "F:/Game/Steam/steamapps/common/GarrysMod"))
SKY_CUTOFF = -2000.0
TOOL_PARTS = ("nodraw", "skip", "hint", "trigger", "clip", "invisible", "areaportal", "occluder", "blocklight", "skybox")


def vector(text, default=(0, 0, 0)):
    return np.array(default, float) if not text else np.fromstring(text, sep=" ")


def tool(name):
    return name.startswith(("tools/", "skybox/")) or any(part in name.lower().split("/")[-1] for part in TOOL_PARTS)


def hidden_surface(bsp, texinfo):
    return texinfo < 0 or tool(bsp.material(texinfo)) or bool(int(bsp.texinfo[texinfo]["flags"]) & 0x386)


def clip_bounds(polygon, lower, upper):
    result = polygon
    for axis in range(3):
        for limit, sign in ((lower[axis], -1), (upper[axis], 1)):
            if len(result) < 3:
                return np.empty((0, 3))
            distance = sign * (result[:, axis] - limit)
            clipped = []
            for index in range(len(result)):
                following = (index + 1) % len(result)
                inside, next_inside = distance[index] <= 1e-4, distance[following] <= 1e-4
                if inside:
                    clipped.append(result[index])
                if inside != next_inside:
                    fraction = distance[index] / (distance[index] - distance[following])
                    clipped.append(result[index] + fraction * (result[following] - result[index]))
            result = np.array(clipped).reshape(-1, 3)
    return result


def sky_regions(bsp):
    areas = {}
    for leaf in bsp.leafs:
        area = leaf[2] & 511
        if area:
            areas[area] = max(areas.get(area, -np.inf), leaf[8])
    sky_areas = {area for area, maximum in areas.items() if maximum < SKY_CUTOFF}
    face_areas, brush_areas = collections.defaultdict(set), collections.defaultdict(set)
    for leaf in bsp.leafs:
        area = leaf[2] & 511
        if not area:
            continue
        for index in bsp.leaffaces[leaf[9]:leaf[9] + leaf[10]]:
            face_areas[int(index)].add(area)
        for index in bsp.leafbrushes[leaf[11]:leaf[11] + leaf[12]]:
            brush_areas[int(index)].add(area)
    return sky_areas, {index for index, found in face_areas.items() if found <= sky_areas}, {index for index, found in brush_areas.items() if found <= sky_areas}


def group(surface):
    surface = surface.lower()
    mapping = (("wood", "wood"), ("metal", "metal"), ("chain", "metal"), ("grate", "metal"),
               ("glass", "stone"), ("tile", "stone"), ("brick", "stone"), ("rock", "stone"),
               ("stone", "stone"), ("marble", "stone"), ("sand", "gravel"), ("dirt", "gravel"),
               ("grass", "gravel"), ("gravel", "gravel"), ("mud", "gravel"))
    return next((destination for key, destination in mapping if key in surface), "concrete")


class Materials:
    def __init__(self, assets, visual, directory):
        self.assets, self.visual, self.directory = assets, visual, directory
        self.indices, self.recipes, self.decoded = {}, {}, {}
        self.errors = {}
        self.cache = OUTPUT / "texture_cache.json"
        if self.cache.exists():
            self.decoded = json.loads(self.cache.read_text("utf-8"))
        self.directory.mkdir(parents=True, exist_ok=True)

    def recipe(self, name):
        if name not in self.recipes:
            self.recipes[name] = self.assets.vmt(name)
        return self.recipes[name]

    def texture(self, name, normal=False):
        name = name.replace(chr(92), "/").lower().removeprefix("materials/").removesuffix(".vtf")
        key = ("normal:" if normal else "colour:") + name
        filename = ("normal_" if normal else "colour_") + hashlib.sha256(key.encode()).hexdigest()[:20] + ".png"
        path = self.directory / filename
        if key in self.decoded and path.is_file():
            return filename
        data = self.assets.read("materials/" + name + ".vtf")
        if data is None:
            self.errors[key] = "not found (pakfile, addon, loose GMod/Source, mounted VPKs)"
            return None
        try:
            image, metadata = decode_vtf(data)
            cap = 512 if normal else 1024
            image.thumbnail((cap, cap), Image.Resampling.LANCZOS)
            temporary = path.with_suffix(".png.tmp")
            image.save(temporary, format="PNG")
            temporary.replace(path)
            self.decoded[key] = dict(metadata, output=list(image.size), downscaled=list(image.size) != [metadata["width"], metadata["height"]], filename=filename)
            atomic_json(self.cache, self.decoded)
            return filename
        except (ValueError, OSError, NotImplementedError) as error:
            self.errors[key] = str(error)
            return None

    def add(self, name):
        if name in self.indices:
            return self.indices[name]
        recipe = self.recipe(name)
        base = recipe.get("$basetexture")
        colour = self.texture(base) if base else None
        normal = recipe.get("$normalmap") or recipe.get("$bumpmap")
        normal = self.texture(normal, True) if normal else None
        if not colour:
            fallback = "fallback_" + hashlib.sha256(name.encode()).hexdigest()[:16] + ".png"
            if recipe.get("shader") == "water" or recipe.get("$surfaceprop") == "water":
                numbers = [float(value) for value in __import__("re").findall(r"[0-9.]+", recipe.get("$fogcolor", "40 65 70"))]
                rgb = tuple(int(value) for value in (numbers[:3] if len(numbers) >= 3 else (40, 65, 70)))
            else:
                rgb = (170, 70, 170) if recipe.get("shader") == "missing" else (150, 150, 150)
            Image.new("RGBA", (4, 4), rgb + (255,)).save(self.directory / fallback)
            colour = fallback
        material = dict(name=name, pbrMetallicRoughness=dict(baseColorTexture=dict(index=self.visual.texture(colour)),
                                                          metallicFactor=0, roughnessFactor=0.85), doubleSided=True)
        if normal:
            material["normalTexture"] = dict(index=self.visual.texture(normal))
        if recipe.get("$alphatest", "0") not in ("0", "0.0"):
            material.update(alphaMode="MASK", alphaCutoff=float(recipe.get("$alphatestreference", 0.5)))
        elif recipe.get("$translucent", "0") not in ("0", "0.0"):
            material["alphaMode"] = "BLEND"
        self.indices[name] = self.visual.material(material)
        return self.indices[name]

    def water(self, name):
        recipe = self.recipe(name)
        return recipe.get("shader") == "water" or recipe.get("$surfaceprop") in ("water", "slime") or recipe.get("%compilewater") == "1"

    def surface(self, name):
        return self.recipe(name).get("$surfaceprop", "concrete")

    def bake_displacement(self, primitive, index):
        name = primitive["material"]
        recipe = self.recipe(name)
        if not recipe.get("$basetexture2"):
            return False
        first = self.texture(recipe["$basetexture"])
        second = self.texture(recipe["$basetexture2"])
        if not first or not second:
            return False
        side = int(round(math.sqrt(len(primitive["pos"]))))
        size = 1024
        alpha = np.asarray(Image.fromarray(primitive["alpha"].reshape(side, side).astype(np.float32)).resize((size, size), Image.Resampling.BILINEAR)) / 255
        uv = primitive["uv"].reshape(side, side, 2)
        coordinates = np.stack([np.asarray(Image.fromarray(uv[:, :, axis]).resize((size, size), Image.Resampling.BILINEAR)) for axis in range(2)], axis=2)

        def sample(filename, transform=""):
            image = np.asarray(Image.open(self.directory / filename).convert("RGBA")) / 255
            coords = coordinates.copy()
            match = __import__("re").search(r"scale\s+([-0-9.]+)\s+([-0-9.]+)", transform)
            if match:
                coords = (coords - 0.5) * np.array([float(match[1]), float(match[2])]) + 0.5
            horizontal = (coords[:, :, 0] % 1) * image.shape[1]
            vertical = (coords[:, :, 1] % 1) * image.shape[0]
            left, top = np.floor(horizontal).astype(int), np.floor(vertical).astype(int)
            right, bottom = (left + 1) % image.shape[1], (top + 1) % image.shape[0]
            fraction_x, fraction_y = (horizontal - left)[..., None], (vertical - top)[..., None]
            return ((image[top, left] * (1 - fraction_x) + image[top, right] * fraction_x) * (1 - fraction_y)
                    + (image[bottom, left] * (1 - fraction_x) + image[bottom, right] * fraction_x) * fraction_y)

        first_pixels = sample(first, recipe.get("$basetexturetransform", ""))
        second_pixels = sample(second, recipe.get("$basetexturetransform2", ""))
        linear_first = np.where(first_pixels[:, :, :3] <= 0.04045, first_pixels[:, :, :3] / 12.92, ((first_pixels[:, :, :3] + 0.055) / 1.055) ** 2.4)
        linear_second = np.where(second_pixels[:, :, :3] <= 0.04045, second_pixels[:, :, :3] / 12.92, ((second_pixels[:, :, :3] + 0.055) / 1.055) ** 2.4)
        linear = linear_first * (1 - alpha[..., None]) + linear_second * alpha[..., None]
        rgb = np.where(linear <= 0.0031308, linear * 12.92, 1.055 * np.maximum(linear, 0) ** (1 / 2.4) - 0.055)
        filename = f"displacement_{index}_blend.png"
        Image.fromarray(np.clip(np.dstack((rgb, np.ones((size, size)))) * 255 + 0.5, 0, 255).astype(np.uint8)).save(self.directory / filename)
        baked_name = name + f"__displacement_{index}"
        material = dict(name=baked_name, pbrMetallicRoughness=dict(baseColorTexture=dict(index=self.visual.texture(filename)), metallicFactor=0, roughnessFactor=0.85))
        normal_names = [recipe.get("$bumpmap"), recipe.get("$bumpmap2") or recipe.get("worldvertextransition_dx9", {}).get("$bumpmap2")]
        normals = [self.texture(value, True) if value else None for value in normal_names]
        if normals[0]:
            first_normal = sample(normals[0])[:, :, :3] * 2 - 1
            second_normal = sample(normals[1])[:, :, :3] * 2 - 1 if normals[1] else first_normal
            normal = first_normal * (1 - alpha[..., None]) + second_normal * alpha[..., None]
            normal /= np.maximum(np.linalg.norm(normal, axis=2, keepdims=True), 1e-12)
            normal_file = f"normal_displacement_{index}_blend.png"
            Image.fromarray(np.clip(np.dstack(((normal + 1) / 2, np.ones((size, size)))) * 255 + 0.5, 0, 255).astype(np.uint8)).resize((512, 512), Image.Resampling.LANCZOS).save(self.directory / normal_file)
            material["normalTexture"] = dict(index=self.visual.texture(normal_file))
        self.indices[baked_name] = self.visual.material(material)
        self.recipes[baked_name] = dict(recipe, baked_from=name)
        rows, columns = np.meshgrid(np.linspace(0, 1, side), np.linspace(0, 1, side), indexing="ij")
        primitive["uv"] = np.stack((columns, rows), axis=2).reshape(-1, 2).astype("<f4")
        primitive["material"] = baked_name
        return True


def entity_transforms(bsp):
    names = {entity["targetname"]: entity for entity in bsp.entities if entity.get("targetname")}
    cached = {}

    def transform(entity, chain=()):
        identity = entity.get("hammerid", entity.get("id", "world"))
        if identity in cached:
            return cached[identity]
        if identity in chain:
            raise ValueError("entity parent cycle")
        origin, angles = vector(entity.get("origin")), vector(entity.get("angles"))
        rotation = source_rotation(angles)
        delta = np.zeros(3)
        if entity.get("classname") == "func_door":
            opened = entity.get("spawnpos", "0") == "1" or int(entity.get("spawnflags", 0)) & 1
            if opened:
                move_angles = vector(entity.get("movedir"))
                direction = np.array([0, 0, 1 if move_angles[0] == -1 else -1]) if move_angles[0] in (-1, -2) else source_rotation(move_angles)[:, 0]
                model = bsp.models[int(entity["model"][1:])]
                extent = model["maxs"] - model["mins"]
                distance = float(np.dot(np.abs(direction), extent) - float(entity.get("lip", 0)))
                delta = direction * distance
        elif entity.get("classname") == "func_door_rotating" and int(entity.get("spawnflags", 0)) & 1:
            axis = 2 if int(entity.get("spawnflags", 0)) & 64 else 0 if int(entity.get("spawnflags", 0)) & 128 else 1
            opened_angles = np.zeros(3)
            opened_angles[axis] = float(entity.get("distance", 90)) * (-1 if int(entity.get("spawnflags", 0)) & 2 else 1)
            rotation = rotation @ source_rotation(opened_angles)
        parent_name = entity.get("parentname", "").split(",")[0]
        parent = names.get(parent_name)
        if parent:
            parent_rotation, parent_origin = transform(parent, chain + (identity,))
            base_rotation = source_rotation(vector(parent.get("angles")))
            relative_rotation = parent_rotation @ base_rotation.T
            origin = (origin - vector(parent.get("origin"))) @ relative_rotation.T + parent_origin
            rotation = relative_rotation @ rotation
            delta = relative_rotation @ delta
        cached[identity] = rotation, origin + delta
        return cached[identity]

    return transform


def face_primitive(bsp, face):
    positions = bsp.polygon(face)
    normal = bsp.planes[int(face["plane"])]["normal"]
    info = bsp.texinfo[int(face["texinfo"])]
    texture = bsp.texdata[int(info["texdata"])]
    uv = (positions @ info["texture"][:, :3].T + info["texture"][:, 3]) / np.maximum(1, [texture["width"], texture["height"]])
    indices = triangulate(positions)
    area_normal = np.cross(positions[indices[:, 1]] - positions[indices[:, 0]], positions[indices[:, 2]] - positions[indices[:, 0]]).sum(0)
    if np.dot(area_normal, normal) < 0:
        indices = indices[:, ::-1].copy()
    return dict(pos=positions, nrm=np.tile(normal, (len(positions), 1)), uv=uv.astype("<f4"), idx=indices, material=bsp.material(int(face["texinfo"])))


def merge_primitives(primitives):
    grouped = collections.defaultdict(list)
    for primitive in primitives:
        grouped[primitive["material"]].append(primitive)
    output = []
    for name, pieces in sorted(grouped.items()):
        positions, normals, uvs, indices, vertex_offset = [], [], [], [], 0
        for piece in pieces:
            positions.append(piece["pos"])
            normals.append(piece.get("nrm", np.tile([0, 0, 1], (len(piece["pos"]), 1))))
            uvs.append(piece.get("uv", np.zeros((len(piece["pos"]), 2))))
            indices.append(piece["idx"] + vertex_offset)
            vertex_offset += len(piece["pos"])
        if positions:
            output.append(dict(material=name, pos=np.concatenate(positions), nrm=np.concatenate(normals),
                               uv=np.concatenate(uvs), idx=np.concatenate(indices)))
    return output


def collision_primitive(triangles, surface):
    return dict(material=surface, pos=triangles.reshape(-1, 3), idx=np.arange(len(triangles) * 3).reshape(-1, 3))


def survey(bsp):
    sky = next(entity for entity in bsp.entities if entity.get("classname") == "sky_camera")
    leaf_index = bsp.leaf_at(vector(sky["origin"]))
    controls = []
    transform = entity_transforms(bsp)
    for entity in bsp.entities:
        if entity.get("classname") not in ("func_door", "func_door_rotating", "func_button"):
            continue
        rotation, origin = transform(entity)
        name = entity.get("targetname", "")
        model = bsp.models[int(entity["model"][1:])]
        controls.append(dict(id=entity["hammerid"], classname=entity["classname"], name=name,
                             source_origin=vector(entity.get("origin")).tolist(), spawn_origin=origin.tolist(),
                             source_size=(model["maxs"] - model["mins"]).tolist(),
                             spawnpos=entity.get("spawnpos", "0"), parent=entity.get("parentname"),
                             likely_gate="C tower elevator" if name.startswith("c_ele") else
                             "B building elevator" if name.startswith("b_ele") else
                             "E building elevator" if name.startswith("e_ele") else
                             "traffic barrier" if "traffic" in name else "building entrance/fence or nearby lift",
                             outputs={key: value for key, value in entity.items() if key.startswith("on")}))
    return dict(source=str(SOURCE), entities=len(bsp.entities), entity_classes=dict(collections.Counter(entity.get("classname") for entity in bsp.entities)),
                bsp_version=20, faces=len(bsp.faces), brush_models=len(bsp.models), brushes=len(bsp.brushes),
                displacements=len(bsp.lump(26)) // 176, static_props=len(bsp.static_props()),
                sky_camera=sky, sky_leaf=leaf_index, sky_area=bsp.leafs[leaf_index][2] & 511,
                sky_cutoff_units=SKY_CUTOFF, controls=controls)


def convert(bsp, assets, report, door_skip):
    visual, physics = GLB(), GLB([dict(name=name) for name in ("concrete", "stone", "metal", "wood", "gravel")])
    physics_materials = {material["name"]: index for index, material in enumerate(physics.document["materials"])}
    directory = OUTPUT / "glb" / "maps" / MAP
    materials = Materials(assets, visual, directory)
    counts, surface_counts, errors = collections.Counter(), collections.Counter(), {}
    transform = entity_transforms(bsp)
    bounds = [np.full(3, np.inf), np.full(3, -np.inf)]
    collision_bounds = [np.full(3, np.inf), np.full(3, -np.inf)]
    ground_heights = collections.Counter()
    water_heights = collections.Counter()
    sky_areas, sky_faces, sky_brushes = sky_regions(bsp)
    world = bsp.models[0]
    world_points = [bsp.polygon(face) for index, face in enumerate(bsp.faces[:int(world["numfaces"])])
                    if index not in sky_faces and face["numedges"] >= 3 and not hidden_surface(bsp, int(face["texinfo"]))
                    and bsp.polygon(face)[:, 2].max() >= SKY_CUTOFF]
    playable_low, playable_high = np.concatenate(world_points).min(0), np.concatenate(world_points).max(0)
    report.update(sky_areas=sorted(sky_areas), sky_leaf_faces=len(sky_faces), sky_leaf_brushes=len(sky_brushes),
                  playable_clip_bounds_units=[playable_low.tolist(), playable_high.tolist()])

    def update_bounds(positions, rotation, origin, scale=1.0, collision=False):
        placed = positions @ rotation.T * scale + origin
        target = collision_bounds if collision else bounds
        target[0] = np.minimum(target[0], placed.min(0))
        target[1] = np.maximum(target[1], placed.max(0))
        return placed

    def add_collision(name, primitives, rotation, origin, scale=1.0):
        by_group = collections.defaultdict(list)
        for primitive in primitives:
            if not len(primitive["idx"]):
                continue
            destination = primitive["material"]
            by_group[destination].append(primitive)
            update_bounds(primitive["pos"], rotation, origin, scale, True)
        for destination, pieces in sorted(by_group.items()):
            mesh = physics.mesh("physics_" + destination, pieces, physics_materials, physics=True)
            physics.instance(mesh, name, rotation, origin, scale)

    def keep_polygon(positions):
        return positions[:, 2].max() >= SKY_CUTOFF

    entity_list = [(0, dict(classname="worldspawn", id="world"))]
    entity_list.extend((int(entity["model"][1:]), entity) for entity in bsp.entities if entity.get("model", "").startswith("*"))
    world_face_points = []
    for model_index, entity in entity_list:
        classname = entity.get("classname", "")
        identity = entity.get("hammerid", entity.get("id", "world"))
        if classname.startswith("trigger_") or classname in ("func_areaportal", "func_occluder", "func_smokevolume"):
            counts["brush_entities_tool_or_volume"] += 1
            continue
        if identity in door_skip or entity.get("targetname") in door_skip:
            counts["brush_entities_door_skip"] += 1
            continue
        if classname == "func_brush" and entity.get("startdisabled") == "1":
            counts["brush_entities_start_disabled"] += 1
            continue
        rotation, origin = transform(entity)
        model = bsp.models[model_index]
        visual_pieces = []
        model_positions = []
        for face_index in range(int(model["firstface"]), int(model["firstface"] + model["numfaces"])):
            face = bsp.faces[face_index]
            if face["numedges"] < 3 or face["dispinfo"] >= 0:
                continue
            name = bsp.material(int(face["texinfo"]))
            if face_index in sky_faces:
                counts["faces_skybox"] += 1
                continue
            if hidden_surface(bsp, int(face["texinfo"])):
                counts["faces_tool"] += 1
                continue
            primitive = face_primitive(bsp, face)
            placed = primitive["pos"] @ rotation.T + origin
            if not keep_polygon(placed):
                counts["faces_skybox"] += 1
                continue
            materials.add(name)
            visual_pieces.append(primitive)
            model_positions.append(primitive["pos"])
            if model_index == 0:
                world_face_points.append(placed)
            if materials.water(name):
                counts["water_visual_faces"] += 1
                water_heights[round(float(placed[:, 2].mean()), 2)] += 1
            counts["brush_visual_faces"] += 1
        if visual_pieces:
            mesh = visual.mesh(f"brush_{model_index}", merge_primitives(visual_pieces), materials.indices)
            visual.instance(mesh, f"{classname}_{identity}", rotation, origin)
            update_bounds(np.concatenate(model_positions), rotation, origin)
        if classname == "func_breakable_surf":
            counts["glass_entities_visual_only"] += 1
            continue
        if classname == "func_brush" and entity.get("solidity") == "1":
            counts["brush_entities_never_solid"] += 1
            continue
        collision_pieces = []
        for brush_index in sorted(bsp.model_brushes(model_index)):
            if brush_index in sky_brushes:
                counts["brushes_sky_area"] += 1
                continue
            brush = bsp.brushes[brush_index]
            contents = int(brush["contents"])
            if contents & (0x10000 | 0x20000):
                counts["brushes_clip"] += 1
                continue
            if contents & (0x20 | 0x10):
                counts["brushes_water"] += 1
                continue
            if not contents & (1 | 2 | 8):
                counts["brushes_non_solid"] += 1
                continue
            for side, polygon in brush_polygons(bsp, brush_index):
                name = bsp.material(int(side["texinfo"]))
                if hidden_surface(bsp, int(side["texinfo"])):
                    counts["brush_collision_sides_tool"] += 1
                    continue
                placed = polygon @ rotation.T + origin
                if not keep_polygon(placed):
                    counts["brush_collision_sides_skybox"] += 1
                    continue
                if materials.water(name):
                    counts["brush_collision_sides_water"] += 1
                    continue
                if model_index == 0 and ((placed < playable_low - 0.01).any() or (placed > playable_high + 0.01).any()):
                    polygon = clip_bounds(polygon, playable_low, playable_high)
                    counts["brush_collision_sides_playable_clipped"] += 1
                    if len(polygon) < 3:
                        counts["brush_collision_sides_outside_playable"] += 1
                        continue
                    placed = polygon
                surface = materials.surface(name)
                triangles = polygon[triangulate(polygon)]
                collision_pieces.append(collision_primitive(triangles, group(surface)))
                surface_counts[surface] += len(triangles)
                counts["brush_collision_triangles"] += len(triangles)
                normal = np.cross(placed[1] - placed[0], placed[2] - placed[0])
                if normal[2] > 0.7 * np.linalg.norm(normal):
                    ground_heights[round(float(placed[:, 2].mean()), 1)] += len(triangles)
        if collision_pieces:
            add_collision(f"brush_{model_index}_{identity}", merge_primitives(collision_pieces), rotation, origin)
        if model_index % 100 == 0:
            print(f"brush model {model_index}/{len(bsp.models)}", flush=True)
    playable = np.concatenate(world_face_points)
    playable_low, playable_high = playable.min(0), playable.max(0)
    report["world_visible_bounds_units"] = [playable_low.tolist(), playable_high.tolist()]
    for index in range(len(bsp.lump(26)) // 176):
        primitive = displacement(bsp, index)
        face = bsp.faces[primitive["face"]]
        name = bsp.material(int(face["texinfo"]))
        if tool(name) or not keep_polygon(primitive["pos"]):
            counts["displacements_excluded"] += 1
            continue
        info = bsp.texinfo[int(face["texinfo"])]
        texture = bsp.texdata[int(info["texdata"])]
        primitive["uv"] = ((primitive["pos"] @ info["texture"][:, :3].T + info["texture"][:, 3]) / np.array([texture["width"], texture["height"]])).astype("<f4")
        primitive["material"] = name
        materials.add(name)
        if materials.bake_displacement(primitive, index):
            counts["displacements_blend_baked"] += 1
        mesh = visual.mesh(f"displacement_{index}", [primitive], materials.indices)
        visual.instance(mesh, f"displacement_{index}")
        update_bounds(primitive["pos"], np.eye(3), np.zeros(3))
        if not materials.water(name):
            surface = materials.surface(name)
            triangles = primitive["pos"][primitive["idx"]]
            add_collision(f"displacement_{index}", [collision_primitive(triangles, group(surface))], np.eye(3), np.zeros(3))
            surface_counts[surface] += len(triangles)
            counts["displacement_collision_triangles"] += len(triangles)
        counts["displacements_kept"] += 1
    prototypes = {}
    props = bsp.static_props() + [dict(entity, id=entity.get("hammerid")) for entity in bsp.entities
                                 if entity.get("classname", "").startswith(("prop_dynamic", "prop_physics"))]
    missing_models, fallbacks, phy_checksum_warnings = {}, collections.Counter(), {}
    for number, entity in enumerate(props):
        identity, name = entity["id"], entity["model"].lower()
        entity = dict(entity, origin=" ".join(map(str, entity["origin"])), angles=" ".join(map(str, entity["angles"]))) if isinstance(entity.get("origin"), (tuple, list)) else entity
        rotation, origin = transform(entity)
        if origin[2] < SKY_CUTOFF:
            counts["props_skybox"] += 1
            continue
        key = name, int(entity.get("skin", 0)), int(entity.get("body", 0))
        scale = float(entity.get("modelscale", 1))
        if key not in prototypes:
            try:
                model = StudioModel(assets, name, key[1], key[2])
                pieces = [primitive for primitive in model.primitives if not tool(primitive["material"])]
                for primitive in pieces:
                    materials.add(primitive["material"])
                vmesh = visual.mesh(name, pieces, materials.indices)
                physics_data = assets.read(name[:-4] + ".phy")
                physics_meshes = []
                if physics_data is not None:
                    solids, checksum = phy_solids(physics_data)
                    mdl_data = assets.read(name)
                    if checksum != unpack("I", mdl_data, 8)[0]:
                        phy_checksum_warnings[name] = dict(phy=checksum, mdl=unpack("I", mdl_data, 8)[0], action="keep original supplied PHY; never substitute a box")
                    physical_pieces = []
                    for solid in solids:
                        surface = solid.get("surfaceprop", model.surfaceprop)
                        physical_pieces.append(collision_primitive(solid["triangles"], group(surface)))
                    for primitive in merge_primitives(physical_pieces):
                        mesh = physics.mesh("physics_" + primitive["material"], [primitive], physics_materials, physics=True)
                        physics_meshes.append((mesh, primitive["pos"], primitive["material"], len(primitive["idx"])))
                else:
                    physical_pieces = [collision_primitive(primitive["pos"][primitive["idx"]], group(model.surfaceprop)) for primitive in pieces]
                    for primitive in merge_primitives(physical_pieces):
                        mesh = physics.mesh("physics_" + primitive["material"], [primitive], physics_materials, physics=True)
                        physics_meshes.append((mesh, primitive["pos"], primitive["material"], len(primitive["idx"])))
                positions = np.concatenate([primitive["pos"] for primitive in pieces])
                prototypes[key] = (vmesh, physics_meshes, positions, physics_data is None, model.surfaceprop)
            except (ValueError, IndexError, FileNotFoundError, OSError, __import__("struct").error) as error:
                errors[str(key)] = str(error)
                prototypes[key] = None
        prototype = prototypes[key]
        if prototype is None:
            missing_models[name] = missing_models.get(name, 0) + 1
            continue
        vmesh, physics_meshes, positions, fallback, surface = prototype
        placed = positions @ rotation.T * scale + origin
        if (placed[:, :2].max(0) < playable_low[:2] - 128).any() or (placed[:, :2].min(0) > playable_high[:2] + 128).any():
            counts["props_outside_playable"] += 1
            continue
        visual.instance(vmesh, f"{entity["classname"]}_{identity}", rotation, origin, scale)
        update_bounds(positions, rotation, origin, scale)
        if int(entity.get("solid", 6)):
            for mesh, points, destination, triangles in physics_meshes:
                physics.instance(mesh, str(identity), rotation, origin, scale)
                update_bounds(points, rotation, origin, scale, True)
                surface_counts[surface + (" (visual fallback)" if fallback else " (PHY)")] += triangles
                counts["prop_collision_triangles"] += triangles
            if fallback:
                fallbacks[name] += 1
            counts["props_collision_instances"] += 1
        else:
            counts["props_originally_non_solid"] += 1
        counts["props_visual_instances"] += 1
        if number % 250 == 0:
            print(f"props {number}/{len(props)}; unique {len(prototypes)}", flush=True)
    visual.save(directory / "world.glb")
    physics.save(OUTPUT / "physglb" / "maps" / MAP / "world_physics_physics.glb")
    report.update(counts=dict(counts), source_surfaces=dict(surface_counts), model_errors=errors, missing_models=missing_models,
                  phy_visual_fallbacks=dict(fallbacks), phy_checksum_warnings=phy_checksum_warnings, texture_errors=materials.errors, texture_stats=materials.decoded,
                  visual=visual.stats, physics=physics.stats, bounds_units=[value.tolist() for value in bounds],
                  collision_bounds_units=[value.tolist() for value in collision_bounds],
                  upward_brush_heights_units=ground_heights.most_common(), water_heights_units=water_heights.most_common(),
                  materials={name:materials.recipe(name) for name in materials.indices},
                  missing_assets=sorted(assets.missing), lookup_sources=assets.sources,
                  searched_vpks=[str(archive.path) for archive in assets.vpks], door_skip=sorted(door_skip))
    atomic_json(OUTPUT / "report.json", report)
    print("GLB export complete", visual.stats, physics.stats, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("extract", "survey", "convert"))
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    if args.stage == "extract":
        GMA(SOURCE).extract(OUTPUT / "gma")
        return
    bsp = BSP(OUTPUT / "gma" / "maps" / (MAP + ".bsp"))
    report = survey(bsp)
    if args.stage == "survey":
        atomic_json(OUTPUT / "survey.json", report)
        print(json.dumps({key: value for key, value in report.items() if key not in ("controls",)}, ensure_ascii=False, indent=2))
        return
    import remake
    door_skip = set(remake.MAPS.get("shanghai", {}).get("door_skip", ()))
    fingerprint = hashlib.sha256(b"".join((Path(__file__).read_bytes(), Path(__file__).with_name("gmod_source.py").read_bytes(),
                                          Path(__file__).with_name("gmod_glb.py").read_bytes(), json.dumps(sorted(door_skip)).encode(),
                                          str((OUTPUT / "gma" / "maps" / (MAP + ".bsp")).stat().st_mtime_ns).encode()))).hexdigest()
    done = OUTPUT / "convert.done.json"
    outputs = (OUTPUT / "glb" / "maps" / MAP / "world.glb", OUTPUT / "physglb" / "maps" / MAP / "world_physics_physics.glb")
    if not args.force and done.exists() and json.loads(done.read_text("utf-8")).get("fingerprint") == fingerprint and all(path.exists() for path in outputs):
        print("cached GLB conversion: complete")
        return
    assets = Assets(OUTPUT / "gma", INSTALL, bsp)
    convert(bsp, assets, report, door_skip)
    atomic_json(done, dict(fingerprint=fingerprint))


if __name__ == "__main__":
    main()
