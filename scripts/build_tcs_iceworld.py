"""fy_iceworld in place of the Deactivate TCS stamps (darkfluid port resources), for an in-game collision test.

  python -I build_tcs_iceworld.py [keeplogic|remove|sink|count1]

What it does:
  - a new unit `content/iceworld/fy_iceworld`: a copy of a small static game prop (BASE_UNIT, not a composite unit:
    patching the composite war table crashed) with one extra node per collision actor, and a physics resource of the
    same name holding fy_iceworld's 107 static convex actors (build_iceworld_collision.py). The prop's own mesh stays
    as the only visual, at the map centre.
  - both TCS stamp levels (TCS-A 465af3d39ab42964, TCS-B 004f0e2fc6bcdb32): every placement is cleared and placement
    0 becomes fy_iceworld at the stamp origin.
      keeplogic (default) the default layer (decoration) is deleted, the other layers (objective units,
              encounters, markers) stay 1000 m down, fy_iceworld takes the default layer's place
      remove  the table is cut to placement 0 (counts 1, other records zeroed) and the placement
              group / layer tables (header u32 index 33 / 46) are rewritten to match
      sink    the other placements stay in the table (same count, the per-placement arrays after the
              table stay valid) but go 1000 m down
      count1  the table is cut to one placement (header counts set to 1, records after it zeroed)
    The entity pool (header +0x30: crates, pipes, spawners, objective markers) also goes 1000 m down.
  - output: a full copy of the zz.darkfluid-resources pack with the TCS bundle rewritten, in
    build/tcs-iceworld-<variant>/ (use it instead of zz.darkfluid-resources, not next to it).

Level placement table (TCS-A, read 2026-12-03): header u32 +0x04 = +0x08 = placement count, table at 0x100, end at
header u32 +0x10. Each record is 96 bytes:
  +0x00 16 B id   +0x10 u64 unit   +0x18 u64 (0 except one record)   +0x20 position f32 x3
  +0x2C rotation quaternion (x, y, z, w)   +0x3C scale x3   +0x48 2 x u32 0   +0x50 quaternion (terrain tilt?)
"""
import collections, contextlib, io, math, os, shutil, struct, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "..", "..", "analysis"))
import hd2data as hd
import patchwriter
import physics_writer as pw
import unit_nodes
import lights
import build_iceworld_mesh as bim
import iceworld_materials as imat
import remake

PACK = os.environ.get("HD2_DARKFLUID_RESOURCES", r"F:\Game\A\HD2\HellForgev5\mods\zz.darkfluid-resources")
GAME = os.environ.get("HD2_GAME_DATA", r"F:\Game\A\HD2\HellForgev5\game\data")
TCS_BUNDLE = "d87885c7eaace597"
LEVELS = {"465af3d39ab42964": "TCS-A", "004f0e2fc6bcdb32": "TCS-B"}
TCS_PACKAGES = {"271dd102d25ce55c": "TCS-A", "e3319b35c54297f8": "TCS-B"}   # the stamps' package resources
BASE_UNIT = "5ae9a9da3521e252"      # 3 nodes, 1 static actor, placed 3x in TCS-A, in many game bundles
MAP = "remake"      # a key of remake.MAPS ("remake": CS2 workshop 3232823461; "old": maps/fy_iceworld.vpk); argv[1]
NAME = remake.NAME
# HD2 materials for the visual mesh, per CS material (build_iceworld_mesh); for now one material from TCS props
# (58310e307e9fcdcc: main material of 1d36c90ab1900636 / 9371f2156d478fdc, same vertex layout as ours)
MESH_MATERIALS = {}
MESH_DEFAULT_MATERIAL = 0x58310E307E9FCDCC
REC = 96
TABLE = 0x100
ENT_REC = 72
DEFAULT_LAYER = 0xCD121F4B      # the layer most placements are in, in both TCS stamps (name unknown)


def ice_shapes():
    with contextlib.redirect_stdout(io.StringIO()):
        import build_iceworld_collision as bic
        return bic.main(os.path.join(HERE, "..", "extracted", "collision_pieces.json"),
                        os.path.join(HERE, "..", "build", "fy_iceworld_collision.physics"))


def placements(lv):
    n = struct.unpack_from("<I", lv, 4)[0]
    assert struct.unpack_from("<I", lv, 8)[0] == n and struct.unpack_from("<I", lv, 0x10)[0] == TABLE + REC * n, \
        "unexpected level layout"
    return n


PER_PLACEMENT = (4, 50, 51, 52)   # header u32 indices of the per-placement u32 arrays (an offset to extra data, or 0)


def ice_record(unit_hash, j=0):
    """unit_hash: a unit hash (placed at the stamp origin) or (hash, (x, y, z))."""
    unit_hash, at = unit_hash if isinstance(unit_hash, tuple) else (unit_hash, (0.0, 0.0, 0.0))
    rec = bytearray(REC)
    rec[0:16] = struct.pack("<Q", unit_hash) + struct.pack("<Q", 0x1CE3_0000_0000_0001 + j)   # an id of our own
    struct.pack_into("<QQ", rec, 0x10, unit_hash, 0)
    struct.pack_into("<3f4f3f", rec, 0x20, *at, 0, 0, 0, 1, 1, 1, 1)
    struct.pack_into("<II4f", rec, 0x48, 0, 0, 0, 0, 0, 1)
    return bytes(rec)


ORDERS = {}   # level name -> new placement order (old index, or None for ours)
CURRENT = [None]   # the level being rewritten


LINKS = 50             # header u32 index of the per-placement link pointers: 0, or an offset to {u32 count, indices}
# objective pieces of the Deactivate TCS stamps (analysis/FULL-PORT-CHECKLIST.md, PORT-PITFALLS.md 5.3); they stay up
CHARGER, CHARGER_BASE, BUTTON, EGG = 0x87DAD37DD7C888DA, 0xB3781B94ADF42D12, 0x7A0D8D42CF953331, 0x480445A33039CE5E
CONTROLLERS = {0xDDA9610E1BE65517, 0x5D9C76C540B4E709}   # the deactivate / egg objective markers (links to the buttons)
# The mission platform (test 16: the user asked for the objectives and the extraction together, level with the map):
# a block south of the map, its top at the map's main floor. On it, from the map's south edge: the three buttons,
# 14 m behind each its battery (87dad37d, about 21 m across), then the one mutated egg and the landing zone (the
# extraction: a placement of 15e08c8f0cdd1e08 named by a kind-5 S0 record; test 10 had none after it went with
# the default layer). set_layout() fills these from the map's footprint.
CHARGER_GAP, BUTTON_AHEAD, PLATFORM_TILE = 26.0, 14.0, 4.0
PLATFORM_MATERIALS = ("snowmain", "snow01", "hr_dust_sand_02", "battlefield/4/mp_shanghai/street/street_cobblestone")   # the first the map has
CHARGER_ROW = EGG_AT = LZ_AT = PLATFORM = None


def set_layout():
    global CHARGER_ROW, EGG_AT, LZ_AT, PLATFORM
    x0, x1, y0, y1 = remake.footprint()
    cx, top = (x0 + x1) / 2, remake.FLOOR_LIFT + remake.PLATFORM_RISE
    if remake.PLATFORM_X is not None:
        cx = remake.to_stamp(remake.PLATFORM_X, 0.0, 0.0)[0]
    CHARGER_ROW = (cx, y0 - 17.0, top)
    EGG_AT = (cx - CHARGER_GAP, y0 - 42.0, top)
    LZ_AT = (cx + 8.0, y0 - 58.0, top)
    PLATFORM = (cx - 46.0, cx + 46.0, y0 - 86.0, y0 + remake.PLATFORM_OVERLAP, top)
    print(f"  layout: map footprint x {x0:.1f}..{x1:.1f} y {y0:.1f}..{y1:.1f}; platform {PLATFORM}")


LZ = {}            # level name -> placement indices named by kind-5 S0 records (filled from the settings in main)   # the one mutated egg kept (test 10: no egg left the objective at 0/0)
STAMP_BASE_LAYER = 0xA0D00A12      # the stamp base unit (no mesh, no actors): kept, 1000 m down


def read_links(lv, at, n):
    out = {}
    for i, off in enumerate(struct.unpack_from(f"<{n}I", lv, at)):
        if off:
            c = struct.unpack_from("<I", lv, off)[0]
            out[i] = (off, list(struct.unpack_from(f"<{c}I", lv, off + 4)))
    return out


def place_logic(lv, n, links):
    """{placement: (x, y, z)} for what stays of the stamp's logic; everything else is deleted (test 9: the user asked
    for no leftover props and no eggs). The three batteries (charger + the base under it + the button that links to it)
    stand side by side just past the map's south end (CHARGER_ROW); the objective controllers stay where they are.
    One mutated egg stays (EGG_AT), the others are deleted."""
    unit = {i: struct.unpack_from("<Q", lv, TABLE + REC * i + 0x10)[0] for i in range(n)}
    pos = {i: struct.unpack_from("<3f", lv, TABLE + REC * i + 0x20) for i in range(n)}
    where = {}
    chargers = sorted((i for i in range(n) if unit[i] == CHARGER), key=lambda i: pos[i][0])
    for k, c in enumerate(chargers):
        cx, cy, cz = pos[c]
        x = CHARGER_ROW[0] + CHARGER_GAP * (k - (len(chargers) - 1) / 2)
        where[c] = (x, CHARGER_ROW[1], CHARGER_ROW[2])
        for b in (i for i in range(n) if unit[i] == CHARGER_BASE and math.dist(pos[i][:2], (cx, cy)) < 1.0):
            where[b] = (x, CHARGER_ROW[1], CHARGER_ROW[2] + pos[b][2] - cz)
        for b in (i for i, (_, t) in links.items() if unit[i] == BUTTON and c in t):
            where[b] = (x, CHARGER_ROW[1] + BUTTON_AHEAD, CHARGER_ROW[2])
    loose = [i for i in range(n) if unit[i] == BUTTON and i not in where]
    for k, i in enumerate(loose):
        where[i] = (CHARGER_ROW[0] + CHARGER_GAP * (k - (len(loose) - 1) / 2), CHARGER_ROW[1] + BUTTON_AHEAD - 3.0,
                    CHARGER_ROW[2])
    for i in range(n):
        if unit[i] in CONTROLLERS:
            where[i] = pos[i]
    for i in LZ.get(CURRENT[0], ()):
        where[i] = LZ_AT
    egg = next((i for i in range(n) if unit[i] == EGG), None)
    if egg is not None:
        where[egg] = EGG_AT
    return where


def keep_logic(lv, unit_hashes):
    """Delete the default layer (decoration) and put fy_iceworld in its place; the other layers (encounters, the
    objective units 480445a3..., markers, the stamp base) stay, 1000 m down, so the mission keeps its objective
    (test 4: deleting them all left no objective). The table, the four per-placement arrays and the group / layer
    tables are rewritten for the new order."""
    out = bytearray(lv)
    n = placements(lv)
    h = struct.unpack_from("<64I", lv, 0)
    g, lt = h[33], h[46]
    k = struct.unpack_from("<I", lv, g)[0]
    groups = [struct.unpack_from("<III", lv, g + 4 + 12 * i) for i in range(k)]
    assert groups[-1][2] == n and [s for _, s, _ in groups] == [0] + [e for _, _, e in groups[:-1]], "group table"
    links = read_links(lv, h[LINKS], n)
    where = place_logic(lv, n, links)
    order, new_groups = [], []                                  # old index (None = fy_iceworld), (hash, start, end)
    for a, s, e in groups:
        start = len(order)
        if a == DEFAULT_LAYER:          # ours, then the battery bases TCS-B keeps in this layer
            order += [None] * len(unit_hashes) + [i for i in range(s, e) if i in where]
        else:
            order += [i for i in range(s, e) if i in where or a == STAMP_BASE_LAYER]
        new_groups.append((a, start, len(order)))
    nn = len(order)
    new_of = {i: j for j, i in enumerate(order) if i is not None}
    ours = iter(unit_hashes)
    for j, i in enumerate(order):
        r = TABLE + REC * j
        if i is None:
            out[r:r + REC] = ice_record(next(ours), j)
        else:
            rec = bytearray(lv[TABLE + REC * i:TABLE + REC * (i + 1)])
            if i in where:
                struct.pack_into("<3f", rec, 0x20, *where[i])
            else:
                struct.pack_into("<f", rec, 0x28, struct.unpack_from("<f", rec, 0x28)[0] - 1000.0)
            out[r:r + REC] = rec
    out[TABLE + REC * nn:TABLE + REC * n] = bytes(REC * (n - nn))
    for hi in PER_PLACEMENT:
        a = h[hi]
        old = struct.unpack_from(f"<{n}I", lv, a)
        new = [0 if i is None else old[i] for i in order] + [0] * (n - nn)
        struct.pack_into(f"<{n}I", out, a, *new)
    # the link lists hold placement indices: renumber them, and drop links to deleted placements
    for i, (off, targets) in links.items():
        kept = [new_of[t] for t in targets if t in new_of]
        struct.pack_into(f"<I{len(targets)}I", out, off, len(kept), *(kept + [0] * (len(targets) - len(kept))))
        if not kept and i in new_of:                       # nothing left to link to: no link list at all
            struct.pack_into("<I", out, h[LINKS] + 4 * new_of[i], 0)
    print(f"  links: {len(links)} lists renumbered, {sum(len(t) for _, t in links.values())} -> "
          f"{sum(1 for _, t in links.values() for x in t if x in new_of)} links; "
          f"{len(where)} objective placements kept, the rest of the stamp's logic deleted")
    for i, (a, s, e) in enumerate(new_groups):
        struct.pack_into("<III", out, g + 4 + 12 * i, a, s, e)
    m = struct.unpack_from("<I", lv, lt)[0]
    by_hash = {a: (s, e) for a, s, e in new_groups}
    for i in range(m):
        a = struct.unpack_from("<I", lv, lt + 4 + 4 * i)[0]
        s, e = by_hash.get(a, (nn, nn) if struct.unpack_from("<I", lv, lt + 4 + 4 * (2 * m + i))[0] >= n else (0, 0))
        struct.pack_into("<I", out, lt + 4 + 4 * (m + i), e - s)
        struct.pack_into("<I", out, lt + 4 + 4 * (2 * m + i), s)
    struct.pack_into("<II", out, 4, nn, nn)
    return out, n, nn, order


def clear_level(lv, unit_hash, variant, name=None):
    if variant == "keeplogic":
        CURRENT[0] = name
        out, n, nn, order = keep_logic(lv, unit_hash)
        ORDERS[name] = order
        print(f"  {n} -> {nn} placements (default layer deleted, the rest sunk)")
        return sink_entities(lv, out, n)
    out = bytearray(lv)
    n = placements(lv)
    for k in range(n):
        r = TABLE + REC * k
        if k == 0:
            struct.pack_into("<QQ", out, r + 0x10, unit_hash, 0)
            struct.pack_into("<3f4f3f", out, r + 0x20, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1)
            struct.pack_into("<II4f", out, r + 0x48, 0, 0, 0, 0, 0, 1)
        elif variant == "sink":
            z = struct.unpack_from("<f", out, r + 0x28)[0]
            struct.pack_into("<f", out, r + 0x28, z - 1000.0)
        else:
            out[r:r + REC] = bytes(REC)
    if variant in ("count1", "remove"):
        struct.pack_into("<II", out, 4, 1, 1)
    if variant == "remove":
        # placement groups (header u32 index 33): u32 k, k x {u32 layer hash, start, end}, index ranges over the table;
        # layer table (index 46): u32 m, m hashes, m counts, m starts. Placement 0 goes into the default layer.
        h = struct.unpack_from("<64I", lv, 0)
        g, lt = h[33], h[46]
        k = struct.unpack_from("<I", lv, g)[0]
        groups = [struct.unpack_from("<III", lv, g + 4 + 12 * i) for i in range(k)]
        assert groups[-1][2] == n and any(a == DEFAULT_LAYER for a, _, _ in groups), "group table"
        dstart = next(s for a, s, _ in groups if a == DEFAULT_LAYER)
        for i, (a, s, e) in enumerate(groups):
            v = (0, 1) if a == DEFAULT_LAYER else ((0, 0) if s < dstart else (1, 1))
            struct.pack_into("<III", out, g + 4 + 12 * i, a, *v)
        m = struct.unpack_from("<I", lv, lt)[0]
        for i in range(m):
            a, c, s = (struct.unpack_from("<I", lv, lt + 4 + 4 * (j * m + i))[0] for j in range(3))
            nc, ns = (1, 0) if a == DEFAULT_LAYER else (0, 0 if s < dstart else 1)
            struct.pack_into("<I", out, lt + 4 + 4 * (m + i), nc)
            struct.pack_into("<I", out, lt + 4 + 4 * (2 * m + i), ns)
    return sink_entities(lv, out, n)


PARTICLE_COUNT, PARTICLE_GROUPS = 18, 34   # header u32 indices: particle emitter count (56-byte records at index 19),
                                          # their group ranges (u32 k, k x {layer, start, end})


def drop_particles(out):
    """TCS-B carries 45 particle emitters (the TCS steam plumes; test 10: they hung in the air): count 0, ranges empty."""
    cnt = struct.unpack_from("<I", out, PARTICLE_COUNT * 4)[0]
    if cnt:
        pg = struct.unpack_from("<I", out, PARTICLE_GROUPS * 4)[0]
        k = struct.unpack_from("<I", out, pg)[0]
        rng = [struct.unpack_from("<III", out, pg + 4 + 12 * i) for i in range(k)]
        assert rng[-1][2] == cnt, ("particle groups", rng, cnt)
        for i, (a, _, _) in enumerate(rng):
            struct.pack_into("<III", out, pg + 4 + 12 * i, a, 0, 0)
        struct.pack_into("<I", out, PARTICLE_COUNT * 4, 0)
    return cnt


def sink_entities(lv, out, n):
    """Deletes the entity pool (header +0x30, header u32 index 27 the count; 72-byte records of prefab props: crates,
    pipes, tower parts). Tests 3-9 moved them 1000 m down and the props still floated over the map, so now the count
    is 0 and the pool's group ranges (header u32 index 37: u32 k, k x {layer, start, end}) are empty."""
    cnt = struct.unpack_from("<I", lv, 27 * 4)[0]
    eg = struct.unpack_from("<I", lv, 37 * 4)[0]
    k = struct.unpack_from("<I", lv, eg)[0]
    ranges = [struct.unpack_from("<III", lv, eg + 4 + 12 * i) for i in range(k)]
    assert ranges[-1][2] == cnt and ranges[0][1] == 0, ("entity group table", ranges, cnt)
    for i, (a, _, _) in enumerate(ranges):
        struct.pack_into("<III", out, eg + 4 + 12 * i, a, 0, 0)
    struct.pack_into("<I", out, 27 * 4, 0)
    # the second pool (count at header u32 index 29, groups at index 38: TCS-A 2, TCS-B 4 items; the stamp settings'
    # S5 prefab list is the first pool + these): the spore tree that stayed in test 11 is one of them
    cnt2 = struct.unpack_from("<I", lv, 29 * 4)[0]
    if cnt2:
        g2 = struct.unpack_from("<I", lv, 38 * 4)[0]
        k2 = struct.unpack_from("<I", lv, g2)[0]
        r2 = [struct.unpack_from("<III", lv, g2 + 4 + 12 * i) for i in range(k2)]
        assert r2[-1][2] == cnt2, ("second pool groups", r2, cnt2)
        for i, (a, _, _) in enumerate(r2):
            struct.pack_into("<III", out, g2 + 4 + 12 * i, a, 0, 0)
        struct.pack_into("<I", out, 29 * 4, 0)
    print(f"  {cnt2} items of the second entity pool and {drop_particles(out)} particle emitters deleted")
    return bytes(out), n, cnt


SETTINGS = ("b8fd4d2cede20ed7", "8105986402e7f076")   # level generator stamp settings (boot bundle, port_lgs.py)
SETTINGS_BUNDLE = "9ba626afa44a3aa3"
S0_REC = 0x44
COL_CHUNK = 3          # actors per collision unit: one per node name of the base box
ROOT_NODE = 0x4A182741
FILTER_FR = 0xA0D00A12   # the Firing Range mod's static collision filter (blocks the player)
# The base box draws a 1 m see-through purple cube in missions (test 12: one per collision unit, all over the map). The
# units stand this far under the ground and their shapes are raised by as much.
COL_SINK = 30.0
# Test 13: the player collided with the map (Firing Range style: actor flags 1, kind 4, filter terrain) but the bugs
# walked through it. Test 14 copied the game's buildings (actor flags 0x31, shape kind 0x1904, filter default) and the
# game crashed loading the mission (exe+0xd827de, a u16 0xffff index into a table of 0x70-byte records): in the game
# 0x11 / 0x31 and the kind's high bits only ever come with several shapes per actor (a compound), never with one.
# So single-shape actors as the game's own single-shape props have them (flags 1, kind 4), with the filter the
# buildings use (default) in place of terrain.
COL_FILTER, COL_ACTOR_FLAGS, COL_KIND_BITS = 0xF2760503, 1, 0


def clean_settings(s, orders):
    """S0 records hang settings on the stamp's placements by absolute index (low u16 of +0; +8 the layer, +0xC the
    unit's hash prefix). Records of deleted placements go, kept ones get their new index, and spawn-set records
    (+2 == 4, a hash at +0x14: the props that floated over the cleared stamp, presumably) go too."""
    out = bytearray(s)
    n0 = struct.unpack_from("<I", s, 4)[0]
    s1 = 8 + n0 * S0_REC
    n1 = struct.unpack_from("<I", s, s1)[0]
    for i in range(n1):
        e = s1 + 4 + 0x40 * i
        key = f"{struct.unpack_from('<Q', s, e + 0x20)[0]:016x}"
        if key not in orders:
            continue
        new_of = {old: j for j, old in enumerate(orders[key]) if old is not None}
        st, cnt = struct.unpack_from("<II", s, e + 0x28)
        kept, drop = [], collections.Counter()
        for j in range(st, st + cnt):
            r = bytearray(s[8 + S0_REC * j:8 + S0_REC * (j + 1)])
            old = struct.unpack_from("<H", r, 0)[0]
            if old not in new_of:
                drop["deleted placement"] += 1; continue
            if r[2] == 4:
                drop["spawn set"] += 1; continue
            struct.pack_into("<H", r, 0, new_of[old])
            kept.append(bytes(r))
        out[8 + S0_REC * st:8 + S0_REC * (st + cnt)] = b"".join(kept) + bytes(S0_REC * (cnt - len(kept)))
        struct.pack_into("<I", out, e + 0x2c, len(kept))
        print(f"  settings {LEVELS[key]}: S0 {cnt} -> {len(kept)} records ({dict(drop)})")
    return bytes(out)


def collision_units(base, base_gpu, shapes):
    """The collision as many invisible units (unchanged copies of the base box, which draws nothing), each with
    COL_CHUNK actors hung on the box's root node and named after the box's own nodes (the game's own actor: name
    4362dbe0, node 4a182741). Each unit stands at its shapes' centre and holds them in its own coordinates, with the
    Firing Range mod's collision filter: test 11 (a row of test boxes) blocked the player only with filter a0d00a12;
    f786f2a5 (tests 8-10) let the player through, whether the box sat at the unit's origin or 70 m from it.
    -> [(unit hash, unit, gpu, physics, position)]"""
    names = [a for a, _ in unit_nodes.read_nodes(base)]
    assert names[0] == ROOT_NODE and len(names) >= COL_CHUNK
    order = [names[2], names[1], names[0]][:COL_CHUNK]          # the mesh node (the game's actor name) first
    out = []
    for c in range(0, len(shapes), COL_CHUNK):
        part = shapes[c:c + COL_CHUNK]
        pts = [v for sh in part for v in (sh.points if isinstance(sh, pw.MeshShape) else sh.hull.verts)]
        cx = (min(v[0] for v in pts) + max(v[0] for v in pts)) / 2
        cy = (min(v[1] for v in pts) + max(v[1] for v in pts)) / 2
        local = [pw.MeshShape(sh.tris + np.array([-cx, -cy, COL_SINK]), material=sh.material, filter_=COL_FILTER,
                              name=sh.name) if isinstance(sh, pw.MeshShape) else
                 pw.Shape([(v[0] - cx, v[1] - cy, v[2] + COL_SINK) for v in sh.hull.verts], material=sh.material,
                          filter_=COL_FILTER, name=sh.name) for sh in part]
        name = f"{NAME}_col_{c // COL_CHUNK:03d}"
        h = int(hd.h64(name), 16)
        physics_builder = pw.build_physics
        if MAP == "shanghai":
            import gmod_cache
            physics_builder = gmod_cache.build_physics
        phys = physics_builder(name, local, node=ROOT_NODE, actor_names=order[:len(part)],
                                actor_flags=COL_ACTOR_FLAGS, kind_bits=COL_KIND_BITS)
        out.append((h, base, base_gpu, phys, (float(cx), float(cy), -COL_SINK)))
    return out


# Collision test row (test 11), on the map's south snow field, west to east. The map's collision never worked (tests
# 8-10) while the batteries (game units) collided, so each item tries one difference:
#   V1  a new red box unit (base-box copy with a mesh), its own physics: one box actor at the unit's origin
#   V2  the same, but the unit at the stamp origin and the box 70 m away from it (as the map's collision is)
#   V3  a copy of the game's battery button unit and its physics, renamed (no change but the name)
#   V4  V1 with the Firing Range mod's collision filter (a0d00a12) instead of f786f2a5
# Result (2026-12-04): V3 and V4 blocked the player, V1 and V2 did not -> the filter. TESTS = False leaves the row out.
TESTS = False
COLLISION = "mesh"     # "mesh": the CS2 collision triangles as they are (cms.py); "boxes": layered columns (tests 13-17)
TEST_ROW_Y, TEST_XS, TEST_BOX = -72.0, (-21.0, -7.0, 7.0, 21.0), (3.0, 1.0, 2.5)


def box_mesh(base, mat, lo, hi, tile=0.0, slope=None):
    """A visible box unit (base box copy with a mesh) from lo to hi (unit coordinates, z up); tile > 0 repeats the
    texture every `tile` metres, else once per face. slope="-y" | "+y": a ramp, its top at z1 on that side (y0 | y1),
    falling to z0 on the other."""
    import numpy as np
    x0, y0, z0 = lo
    x1, y1, z1 = hi
    top = {None: lambda x, y: z1, "-y": lambda x, y: z1 if y == y0 else z0,
           "+y": lambda x, y: z1 if y == y1 else z0}[slope]
    def c(x, y, z):
        return (x, y, top(x, y) if z == z1 else z)
    faces = [((1, 0, 0), [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], (1, 2)),
             ((-1, 0, 0), [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)], (1, 2)),
             ((0, 1, 0), [(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)], (0, 2)),
             ((0, -1, 0), [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], (0, 2)),
             ((0, 0, 1), [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], (0, 1)),
             ((0, 0, -1), [(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)], (0, 1))]
    P, N, UV, idx = [], [], [], []
    for nrm, quad, (ua, ub) in faces:
        quad = [c(*q) for q in quad]
        if nrm == (0, 0, 1) and slope is not None:
            nrm = tuple(np.cross(np.subtract(quad[1], quad[0]), np.subtract(quad[3], quad[0])))
            nrm = tuple(np.divide(nrm, np.linalg.norm(nrm)))
        b_ = len(P)
        for k, q in enumerate(quad):
            P.append((q[0], q[2], -q[1])); N.append((nrm[0], nrm[2], -nrm[1]))   # world (x, y, z) -> mesh (x, z, -y)
            UV.append((q[ua] / tile, q[ub] / tile) if tile else ((0, 1, 1, 0)[k], (0, 0, 1, 1)[k]))
        idx += [(b_, b_ + 1, b_ + 2), (b_, b_ + 2, b_ + 3), (b_, b_ + 2, b_ + 1), (b_, b_ + 3, b_ + 2)]   # both sides
    P = np.array(P, np.float32); N = np.array(N, np.float64); UV = np.array(UV, np.float32)
    v = np.zeros(len(P), dtype=[("c", "u1", 4), ("p", "<f4", 3), ("n", "<u4"), ("t", "<f4", 6)])
    v["c"] = 255; v["p"] = P; v["n"] = remake.octa_np(N); v["t"] = np.tile(UV, 3)
    ib = np.array(idx, "<u2")
    rad = float(np.linalg.norm(P, axis=1).max())
    corners = sorted({c(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)})
    unit, gpu = bim.write_unit(base, v.tobytes(), ib.tobytes(), [(0, 0, len(P), 0, ib.size)],
                               [pw.thin("iceworld_material/box")], [mat], P.min(0), P.max(0), rad)
    return (unit, gpu, corners) if slope is not None else (unit, gpu)


def ramp_units(base, mat):
    """remake.RAMPS (x0, x1, y0, y1, z_low, z_high, "-y" | "+y": the high end), in map coordinates: wedges added to the
    map, each a unit at its centre, drawn and collided as one shape. -> [(unit hash, position)], resources."""
    U, PH = hd.TYPE["unit"], hd.TYPE["physics"]
    place, res = [], []
    for k, (x0, x1, y0, y1, zl, zh, up) in enumerate(remake.RAMPS):
        (x0, y0, zl), (x1, y1, zh) = remake.to_stamp(x0, y0, zl), remake.to_stamp(x1, y1, zh)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        lo, hi = (x0 - cx, y0 - cy, 0.0), (x1 - cx, y1 - cy, zh - zl)
        name = f"{NAME}_ramp{k}"
        h = int(hd.h64(name), 16)
        unit, gpu, corners = box_mesh(base, mat, lo, hi, tile=PLATFORM_TILE, slope=up)
        shape = pw.Shape([tuple(map(float, q)) for q in corners], material="stone", filter_=COL_FILTER,
                         name=name + "/wedge")
        phys = pw.build_physics(name, [shape], node=ROOT_NODE, actor_names=[0x4362DBE0])
        place.append((h, (cx, cy, zl)))
        res += [(U, f"{h:016x}", unit, b"", gpu), (PH, f"{h:016x}", phys, b"", b"")]
        print(f"  ramp {k}: x {x0:.1f}..{x1:.1f}, y {y0:.1f}..{y1:.1f}, z {zl:.2f}..{zh:.2f}, high end {up}")
    return place, res


def platform_unit(base, mat):
    """The mission platform (PLATFORM: x0, x1, y0, y1, top z), a solid block from the ground up, drawn and collided
    as one box. -> (unit hash, position) and its resources."""
    U, PH = hd.TYPE["unit"], hd.TYPE["physics"]
    x0, x1, y0, y1, top = PLATFORM
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    lo, hi = (x0 - cx, y0 - cy, 0.0), (x1 - cx, y1 - cy, top)
    name = f"{NAME}_platform"
    h = int(hd.h64(name), 16)
    unit, gpu = box_mesh(base, mat, lo, hi, tile=PLATFORM_TILE)
    shape = pw.Shape([(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])],
                     material="stone", filter_=COL_FILTER, name=name + "/box")
    phys = pw.build_physics(name, [shape], node=ROOT_NODE, actor_names=[0x4362DBE0])
    return (h, (cx, cy, 0.0)), [(U, f"{h:016x}", unit, b"", gpu), (PH, f"{h:016x}", phys, b"", b"")]


def test_units(base, mats, game):
    """[(unit hash, placement position), ...] and their resources."""
    U, PH = hd.TYPE["unit"], hd.TYPE["physics"]
    mat = mats.get("train_coolingtower_red_01") or next(iter(mats.values()))
    w, d, hgt = TEST_BOX
    place, res = [], []
    for k, x in enumerate(TEST_XS):
        name = f"content/iceworld/collision_test_v{k + 1}"
        h = int(hd.h64(name), 16)
        if k == 2:                                                     # V3: the game's button, renamed
            u = [game.read(U, f"{BUTTON:016x}", p) or b"" for p in range(3)]
            ph = bytearray(game.read(PH, f"{BUTTON:016x}", 0))
            for o in (0x08, 0x38, 0x40):
                struct.pack_into("<Q", ph, o, h)
            res += [(U, f"{h:016x}", *u), (PH, f"{h:016x}", bytes(ph), b"", b"")]
            place.append((h, (x, TEST_ROW_Y, remake.FLOOR_LIFT)))
            continue
        far = k == 1
        centre = (x, TEST_ROW_Y, remake.FLOOR_LIFT) if far else (0.0, 0.0, 0.0)
        unit, gpu = box_mesh(base, mat, (centre[0] - w / 2, centre[1] - d / 2, centre[2]),
                             (centre[0] + w / 2, centre[1] + d / 2, centre[2] + hgt))
        cx, cy, cz = centre
        shape = pw.Shape([(cx + a, cy + b, cz + c) for a in (-w / 2, w / 2) for b in (-d / 2, d / 2) for c in (0, hgt)],
                         material="default", filter_=FILTER_FR if k == 3 else pw.FILTER_STATIC, name=name + "/box")
        phys = pw.build_physics(name, [shape], node=ROOT_NODE, actor_names=[0x4362DBE0])
        res += [(U, f"{h:016x}", unit, b"", gpu), (PH, f"{h:016x}", phys, b"", b"")]
        place.append((h, (0.0, 0.0, 0.0) if far else (x, TEST_ROW_Y, remake.FLOOR_LIFT)))
    return place, res


def main(variant="keeplogic"):
    game = hd.DataDir(GAME)
    src = os.path.join(PACK, f"{TCS_BUNDLE}.patch_0")
    pack = hd.DataDir(PACK, files=[src])
    U, PH, LV = hd.TYPE["unit"], hd.TYPE["physics"], hd.TYPE["level"]
    unit_hash = int(hd.h64(NAME), 16)
    name16 = f"{unit_hash:016x}"

    shapes = remake.collision_meshes() if COLLISION == "mesh" else remake.collision_shapes()
    base = game.read(U, BASE_UNIT, 0)
    base_gpu = game.read(U, BASE_UNIT, 2) or b""
    fr_dir = os.path.abspath(imat.FR_DATA)
    fr = hd.DataDir(fr_dir, files=[os.path.join(fr_dir, "0dff5200594e867f.patch_0")])
    mats, mat_res = remake.materials(game, fr)
    vis = remake.visual_units(base, mats)
    unit, mesh_gpu = vis[0][1], vis[0][2]
    parts = [int(hd.h64(n), 16) for n, _, _ in vis[1:]]   # further visual units, also at the stamp origin
    cols = collision_units(base, base_gpu, shapes)
    set_layout()
    pmat = next((mats[m] for m in PLATFORM_MATERIALS if m in mats), next(iter(mats.values())))
    plat, plat_res = platform_unit(base, pmat)
    ramps, ramp_res = ramp_units(base, pmat)
    tests, test_res = test_units(base, mats, game)
    light_place, light_res = [], []
    if remake.LIGHTS:
        ents = os.path.join(remake.ROOT, "ents", "maps", remake.MAPS[MAP]["map"], "entities", "default_ents.vents")
        light_place, light_res = lights.lights(game, ents)
    ours = [unit_hash] + parts + [plat] + ramps + [(h, at) for h, _, _, _, at in cols] + (tests if TESTS else [])
    ours += light_place

    ssrc = os.path.join(PACK, f"{SETTINGS_BUNDLE}.patch_0")
    spack = hd.DataDir(PACK, files=[ssrc])
    st = spack.read(*SETTINGS, 0)
    n0 = struct.unpack_from("<I", st, 4)[0]
    s1 = 8 + n0 * S0_REC
    for i in range(struct.unpack_from("<I", st, s1)[0]):
        e = s1 + 4 + 0x40 * i
        key = f"{struct.unpack_from('<Q', st, e + 0x20)[0]:016x}"
        if key in LEVELS:
            a0, c0 = struct.unpack_from("<II", st, e + 0x28)
            LZ[key] = [struct.unpack_from("<H", st, 8 + S0_REC * j)[0] for j in range(a0, a0 + c0)
                       if st[8 + S0_REC * j + 2] == 5]
    print("landing zone placements:", {LEVELS[k]: v for k, v in LZ.items()})

    resources = []
    for (typ, name), entries in pack.index.items():
        main_, stream, gpu = (pack.read(typ, name, p) for p in range(3))
        if typ == LV and name in LEVELS:
            main_, n, ne = clear_level(main_, ours if variant == "keeplogic" else unit_hash, variant, name)
            print(f"{LEVELS[name]} {name}: {n} placements ({variant}), fy_iceworld + {len(cols)} collision units; "
                  f"{ne} entities deleted")
        resources.append((typ, name, main_, stream, gpu))
    assert not any(n in {f"{(h[0] if isinstance(h, tuple) else h):016x}" for h in ours} for _, n, *_ in resources)
    first_new = len(resources)
    # the units' mesh buffers live in their .gpu_resources parts; without them the game crashed while loading
    # (memcpy from a null pointer under the GPU driver, 2026-12-03)
    resources.append((U, name16, unit, b"", mesh_gpu))
    for n, u, g in vis[1:]:
        resources.append((U, hd.h64(n), u, b"", g))
    have = {(t, n) for t, n, *_ in resources}
    resources += [r for r in mat_res if (r[0], r[1]) not in have]
    for h, cu_, g, ph, _ in cols:
        resources.append((U, f"{h:016x}", cu_, b"", g))
        resources.append((PH, f"{h:016x}", ph, b"", b""))
    resources += plat_res + ramp_res + light_res
    if TESTS:
        resources += test_res

    # The stamp's package lists what the game loads with it. Test 9: our units drew without being listed, but the
    # collision did not exist; physics is paired to a unit by name, not a dependency, so it is never pulled in.
    added = sorted({(int(t, 16), int(n, 16)) for t, n, *_ in resources[first_new:]})
    PK = hd.TYPE["package"]
    for j, (typ, name, m, st, gp) in enumerate(resources):
        if typ == PK and name in TCS_PACKAGES:
            items = {(int(t, 16), int(n_, 16)) for t, n_ in hd.package_items(m)}
            items = sorted(items | set(added))
            body = bytearray(m[:16]) + b"".join(struct.pack("<QQ", t, n_) for t, n_ in items)
            struct.pack_into("<I", body, 8, len(items))
            resources[j] = (typ, name, bytes(body), st, gp)
            print(f"  package {TCS_PACKAGES[name]} {name}: {len(hd.package_items(m))} -> {len(items)} items")

    out_dir = os.path.join(HERE, "..", "build", f"tcs-{MAP}-{variant}")
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir)
    with open(src, "rb") as f:
        head = f.read(72)
    patchwriter.write_patch(os.path.join(out_dir, f"{TCS_BUNDLE}.patch_0"), resources,
                            header_tail=head[16:72], unknown=struct.unpack_from("<I", head, 12)[0])

    # the boot bundle patch: the same, with the stamp settings cleaned for the new placement order
    sres = []
    for (typ, name) in spack.index:
        parts = [spack.read(typ, name, p) for p in range(3)]
        if (typ, name) == SETTINGS and ORDERS:
            parts[0] = clean_settings(parts[0], ORDERS)
        sres.append((typ, name, *parts))
    with open(ssrc, "rb") as f:
        shead = f.read(72)
    patchwriter.write_patch(os.path.join(out_dir, f"{SETTINGS_BUNDLE}.patch_0"), sres,
                            header_tail=shead[16:72], unknown=struct.unpack_from("<I", shead, 12)[0])

    print(f"visual units {len(vis)} ({name16} ...): gpu {sum(len(g) for _, _, g in vis)}; collision: {len(cols)} units x "
          f"<= {COL_CHUNK} actors ({len(shapes)} actors)")
    print("pack:", os.path.abspath(out_dir), sorted(os.listdir(out_dir)))
    chk = hd.DataDir(out_dir, files=[os.path.join(out_dir, f"{TCS_BUNDLE}.patch_0")])
    for (typ, name) in pack.index:
        for p in range(3):
            if not (p == 0 and ((typ == LV and name in LEVELS) or name in TCS_PACKAGES)):
                assert pack.read(typ, name, p) == chk.read(typ, name, p), (typ, name, p)
    assert chk.read(U, name16, 0) == unit
    schk = hd.DataDir(out_dir, files=[os.path.join(out_dir, f"{SETTINGS_BUNDLE}.patch_0")])
    for (typ, name) in spack.index:
        for p in range(3):
            if not ((typ, name) == SETTINGS and p == 0):
                assert spack.read(typ, name, p) == schk.read(typ, name, p), (typ, name, p)
    print("read back OK:", len(chk.index), "+", len(schk.index), "resources")


if __name__ == "__main__":
    # python -I build_tcs_iceworld.py [map: remake | old | dust2] [variant]
    MAP = sys.argv[1] if len(sys.argv) > 1 else "remake"
    remake.configure(MAP)
    NAME = remake.NAME
    main(sys.argv[2] if len(sys.argv) > 2 else "keeplogic")
