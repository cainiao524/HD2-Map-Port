"""A ported map in the Illuminate city "Take Down Overship" cannon stamps (mission #148), in place of the TCS stamps.

  python -I build_city_stamp.py <map>        (a remake.MAPS key with stamp="city", e.g. mirage)

Output: build/city-<map>/ with one <bundle>.patch_0 per cannon stamp (CITY_STAMPS). Each holds the stamp's level,
rewritten, and every new resource (visual units, materials, textures, collision units and their physics): the stamp's
bundle is what the game loads with the stamp (the current slim data has no package resource per stamp; the bundle is
the package), so the new resources go into that bundle's patch. Both patches carry the same resources.

Which stamps (analysis 2026-12-04, notes in NOTES.md "城市印模"):
  - TAKE DOWN OVERSHIP = objective table row 82 (game.dll 0x32EF870 + 82 * 0xA0), entity d2089937 (row +0x18); in the
    stamp settings (9ba626afa44a3aa3, b8fd4d2c/81059864) objective type 156. The settings' type numbers are their own
    enumeration (sorted by entity path), not the objective rows: S0 slot records (+2 & 8) give type -> entity.
  - Eight stamps list type 156; four have levels and registrations (generated_location_groups):
      712c83a1741306b8  96 x 96 m lot, subregion 0/24, guard force 0, mission tag 1   ordinary maps
      f7a284ca93149c87  open ground (9 circles), u8 6, guard force 34                   ordinary maps
      c7ce516136b0e10f  64 x 64 m lot centred (-9.9, -0.2), subregion 8/8, guard 34    city
      5a54edf794bde5ed  64 x 64 m lot centred (0.6, -1.1), subregion 8/8, guard 34     city
    Subregion 8 in the first field is the city lot (the bot city stamps use 8 and 9 there); guard force 34 only comes
    with Illuminate objectives. So the city mission draws c7ce or 5a54: both are rewritten.
  - The lot is the stamp's one rectangle in generated_stamp_settings (+0x10 array: centre x, y, half sizes).

What changes in each level (no placement is added, removed or reordered, so the stamp settings' S0 records, which name
placements by index, stay valid and the shared settings patch 9ba626afa44a3aa3 is not touched: this pack does not
clash with zz.darkfluid-resources or the TCS map packs):
  - the cannon group, the placements with S0 records of kind 1 (cannon se_orbital_cannon, the two locks, the two
    cranks under it, the controller 3468f975), 13 (the objective marker 02006d9b, type 156) and 4 (the kill volume
    under the cannon, with a spawn set) moves as one piece to the map's cannon_at, raised to the map's floor there;
    a controller more than 20 m from the cannon is set 16 m south of it instead.
  - our placements (the map's visual units at the lot centre, the collision units) overwrite placements of the
    default layer that have no S0 record, no link and no per-placement data;
  - every other placement (playground, fences, crates, shrubs, the stamp's terrain patch) goes 1000 m down;
  - the entity pool, the second entity pool and the particle emitters are emptied (build_tcs_iceworld.sink_entities).
The map is centred on the lot; at 150 x 152 m it reaches far past the 64 m lot into the city around it.
"""
import os, shutil, struct, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "..", "..", "analysis"))
import hd2data as hd
import patchwriter
import iceworld_materials as imat
import remake
import build_tcs_iceworld as bt

GAME = bt.GAME
# cannon stamp level -> (its bundle, lot centre x, y, lot half size)
CITY_STAMPS = {
    "c7ce516136b0e10f": ("f3a97a38f6fa1fc4", -9.90, -0.19, 32.0),
    "5a54edf794bde5ed": ("afa33110dba14c29", 0.60, -1.10, 32.0),
}
SETTINGS_DUMP = os.environ.get("HD2_STAMP_SETTINGS")   # optional: the settings resource, else read from GAME
REC, TABLE, S0_REC = 96, 0x100, 0x44
DEFAULT_LAYER = 0xCD121F4B
LOGIC_KINDS = {1, 4, 13}
SINK = 1000.0
CONTROLLER = 0x3468F975CF61A436


def settings(game):
    if SETTINGS_DUMP:
        return open(SETTINGS_DUMP, "rb").read()
    return game.read(*bt.SETTINGS, 0)


def s0_records(st, key):
    """{placement index: [kinds]} of the stamp's S0 records."""
    n0 = struct.unpack_from("<I", st, 4)[0]
    s1 = 8 + n0 * S0_REC
    for i in range(struct.unpack_from("<I", st, s1)[0]):
        e = s1 + 4 + 0x40 * i
        if struct.unpack_from("<Q", st, e + 0x20)[0] == int(key, 16):
            a0, c0 = struct.unpack_from("<II", st, e + 0x28)
            out = {}
            for j in range(a0, a0 + c0):
                r = 8 + S0_REC * j
                out.setdefault(struct.unpack_from("<H", st, r)[0], []).append(st[r + 2])
            return out
    raise SystemExit(f"stamp {key} not in the stamp settings")


def floor_at(x, y, r=3.0):
    """The map's top collision surface around (x, y) (stamp coordinates, map centred): the most common cell top."""
    remake.frame()
    ps = [p for p in remake._cache["phys"] if p["mesh"] not in remake.SKIP]
    T = np.concatenate([remake.to_hd2(p["pos"])[p["idx"]] for p in ps])
    lo, hi = T.min(1), T.max(1)                 # triangles whose outline reaches the area (the yard is a few big ones)
    sel = (lo[:, 0] < x + r + 1) & (hi[:, 0] > x - r - 1) & (lo[:, 1] < y + r + 1) & (hi[:, 1] > y - r - 1)
    cells = remake.layers(T[sel])
    tops = [ls[-1][1] for (i, j), ls in cells.items() if abs(i + 0.5 - x) <= r and abs(j + 0.5 - y) <= r]
    assert tops, f"no floor at {(x, y)}"
    return float(np.median(tops))


def rewrite_level(lv, key, s0, ours, lot, cannon_at):
    """ours: [(unit hash, (x, y, z) in stamp coordinates)]. Returns the new level bytes."""
    out = bytearray(lv)
    n = bt.placements(lv)
    h = struct.unpack_from("<64I", lv, 0)
    g = h[33]
    k = struct.unpack_from("<I", lv, g)[0]
    layer = {}
    for a, s, e in (struct.unpack_from("<III", lv, g + 4 + 12 * i) for i in range(k)):
        for i in range(s, e):
            layer[i] = a
    links = bt.read_links(lv, h[bt.LINKS], n)
    linked = set(links) | {t for _, ts in links.values() for t in ts}
    per = {hi: struct.unpack_from(f"<{n}I", lv, h[hi]) for hi in bt.PER_PLACEMENT}
    unit = {i: struct.unpack_from("<Q", lv, TABLE + REC * i + 0x10)[0] for i in range(n)}
    pos = {i: struct.unpack_from("<3f", lv, TABLE + REC * i + 0x20) for i in range(n)}

    logic = sorted(i for i, ks in s0.items() if LOGIC_KINDS & set(ks))
    cannon = next(i for i in logic if 13 in s0[i])            # the objective marker stands over the cannon
    cx, cy = pos[cannon][:2]
    tx, ty, tz = cannon_at
    where = {}
    for i in logic:
        x, y, z = pos[i]
        if unit[i] == CONTROLLER and np.hypot(x - cx, y - cy) > 20.0:
            where[i] = (tx, ty - 16.0, tz + z)
        else:
            where[i] = (x - cx + tx, y - cy + ty, z + tz)
    free = [i for i in range(n) if layer[i] == DEFAULT_LAYER and i not in s0 and i not in linked
            and not any(per[hi][i] for hi in per)]
    assert len(free) >= len(ours), f"{key}: {len(free)} free placements for {len(ours)} of ours"
    lx, ly = lot[:2]
    for j, (i, (uh, at)) in enumerate(zip(free, ours)):
        rec = bytearray(bt.ice_record((uh, (at[0] + lx, at[1] + ly, at[2])), j))
        out[TABLE + REC * i:TABLE + REC * (i + 1)] = rec
    used = set(free[:len(ours)])
    sunk = 0
    for i in range(n):
        r = TABLE + REC * i
        if i in used:
            continue
        if i in where:
            struct.pack_into("<3f", out, r + 0x20, *where[i])
        else:
            struct.pack_into("<f", out, r + 0x28, pos[i][2] - SINK)
            sunk += 1
    print(f"  {key}: {n} placements: {len(logic)} of the cannon group moved to {tuple(round(v, 1) for v in cannon_at)}, "
          f"{len(ours)} ours (in free default-layer slots), {sunk} sunk {SINK:.0f} m")
    for i in logic:
        print(f"     #{i} unit {unit[i]:016x} S0 {s0[i]} {tuple(round(v, 1) for v in pos[i])} -> "
              f"{tuple(round(v, 1) for v in where[i])}")
    out, _, ne = bt.sink_entities(lv, out, n)
    print(f"  {ne} entity pool items deleted")
    return out


def main(key):
    remake.configure(key)
    cfg = remake.MAPS[key]
    assert cfg.get("stamp") == "city", f"{key} is not a city-stamp map"
    bt.NAME = remake.NAME
    game = hd.DataDir(GAME)
    U, PH, LV = hd.TYPE["unit"], hd.TYPE["physics"], hd.TYPE["level"]

    shapes = remake.collision_meshes()
    base = game.read(U, bt.BASE_UNIT, 0)
    base_gpu = game.read(U, bt.BASE_UNIT, 2) or b""
    fr_dir = os.path.abspath(imat.FR_DATA)
    fr = hd.DataDir(fr_dir, files=[os.path.join(fr_dir, "0dff5200594e867f.patch_0")])
    mats, mat_res = remake.materials(game, fr)
    vis = remake.visual_units(base, mats)
    cols = bt.collision_units(base, base_gpu, shapes)
    x0, x1, y0, y1 = remake.footprint()
    ax, ay = cfg["cannon_at"]
    az = floor_at(ax, ay)
    print(f"  map footprint x {x0:.1f}..{x1:.1f} y {y0:.1f}..{y1:.1f} (lot 64 x 64); cannon at ({ax}, {ay}), "
          f"floor {az:.2f}")
    ours = [(int(hd.h64(nm), 16), (0.0, 0.0, 0.0)) for nm, _, _ in vis] + [(hh, at) for hh, _, _, _, at in cols]

    new_res = []
    for nm, u, gp in vis:
        new_res.append((U, hd.h64(nm), u, b"", gp))
    have = {(t, nn) for t, nn, *_ in new_res}
    new_res += [r for r in mat_res if (r[0], r[1]) not in have]
    for hh, cu_, gp, ph, _ in cols:
        new_res.append((U, f"{hh:016x}", cu_, b"", gp))
        new_res.append((PH, f"{hh:016x}", ph, b"", b""))

    st = settings(game)
    out_dir = os.path.join(HERE, "..", "build", f"city-{key}")
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir)
    for lvkey, (bundle, lx, ly, half) in CITY_STAMPS.items():
        lv = game.read(LV, lvkey, 0)
        s0 = s0_records(st, lvkey)
        # cannon_at is in the map's (centred) coordinates; the map stands at the lot centre
        new_lv = rewrite_level(lv, lvkey, s0, ours, (lx, ly, half), (ax + lx, ay + ly, az))
        head = game._readers[(bundle, 0)](0, 72)
        res = [(LV, lvkey, new_lv, b"", b"")] + new_res
        path = os.path.join(out_dir, f"{bundle}.patch_0")
        patchwriter.write_patch(path, res, header_tail=head[16:72], unknown=struct.unpack_from("<I", head, 12)[0])
        chk = hd.DataDir(out_dir, files=[path])
        assert chk.read(LV, lvkey, 0) == new_lv
        for t, nn, m, s_, gp in new_res:
            assert chk.read(t, nn, 0) == m and (chk.read(t, nn, 2) or b"") == gp, (t, nn)
        print(f"  {bundle}.patch_0: {len(res)} resources, main {os.path.getsize(path) >> 20} MiB, "
              f"gpu {os.path.getsize(path + '.gpu_resources') >> 20} MiB")
    print(f"visual units {len(vis)}: " + ", ".join(f"{len(g) >> 20} MiB" for _, _, g in vis) +
          f"; collision {len(cols)} units, {len(shapes)} mesh shapes")
    print("pack:", os.path.abspath(out_dir), sorted(os.listdir(out_dir)))
    print("read back OK")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "mirage")
