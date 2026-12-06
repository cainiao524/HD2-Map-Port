"""fy_iceworld remake (CS2 workshop 3232823461) for HELLDIVERS 2: collision shapes, the visual unit and its materials.

Source: steamapps/workshop/content/730/3232823461 (the dir vpk holds maps/fy_iceworld_remake.vpk and the workshop
materials). extracted_remake/src/combined.vpk packs both; Source2Viewer exported
  glb/maps/fy_iceworld_remake/world.glb                       2.49 M triangles, 156 primitives, 53 materials
  physglb/maps/fy_iceworld_remake/world_physics_physics.glb   physics_group (2.08 M triangle soup) + small groups

Collision: the terrain triangle soup becomes height columns: a CELL grid, each cell's top = the highest collision
surface over it (triangles sampled densely enough that no cell is missed), heights rounded to STEP, equal neighbouring
cells merged into rectangles (greedy), each rectangle one static box from the map floor up. The small groups (rock,
vehicle, wood, boxes, carpet, rubber) become one convex hull per connected piece. physics_npcclip_playerclip and
physics_sky stay out (no invisible walls).

Axes as before: glTF (x, y, z) -> HD2 (x, -z, y); the map is centred on the physics_group bounds with its lowest point
at z = 0. Mesh space = (x - cx, y - z0, z + cy) (the base unit's mesh node turns y-up into z-up).
"""
import io, math, os, struct, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "..", "..", "analysis"))
import glb_np
import physics_writer as pw
import iceworld_materials as imat
import build_iceworld_mesh as bim
import convert_unit as cu
import hd2data as hd

CELL, STEP = 1.0, 0.25
GAP, SLAB = 1.8, 0.3      # head room that splits a cell's surfaces into layers; thickness of an upper layer
BOX_FLOOR = -2.0        # column boxes reach this far under the stamp's ground
TEX_MAX = 2048          # colour maps (most are 4K in the map); test 8 had 1024 and looked blurred
NRM_MAX = 1024          # normal maps
MAP_LIFT = 0.0          # the map's main floor this high over the stamp's ground. Since the triangle-mesh collision
                        # (v2) the bugs path on the map's own collision, so the map no longer stands 10-14 m up (the
                        # box collision of tests 12-15 they walked through). The lift now only keeps the map's
                        # lowest walkable floor at the ground, so the planet's terrain fills nothing the map has
                        # under its main floor.
FLOOR_LIFT = 0.2 + MAP_LIFT   # the map's main floor above the stamp's ground (z 0)

# Per map: where Source2Viewer's export is, the unit's resource name, the tag of its texture/material names, the
# collision meshes made of height layers ("all": every mesh not skipped; the rest become convex pieces), the ones left
# out (no invisible walls), the materials not drawn (skip_blend: also every BLEND material), and the mission platform:
# its top above the map's main floor (platform_rise), how far it reaches in under the map's south edge
# (platform_overlap), its centre x (platform_x, map coordinates; default the map's middle). ramps: wedges added to the
# map, (x0, x1, y0, y1, z_low, z_high, side the high end is on: "-y" | "+y"), in the map's own coordinates (metres,
# x east, y north, z up, before centring: glTF (x, y, z) -> (x, -z, y)).
# remake: materials drawn with alpha in CS2 (tree and bush cards, light shafts, a snow decal layer); the Firing Range
# material has no alpha test, so in test 8 they drew as solid panels.
MAPS = {
    # lift 2.1: a shallow trench down the middle and a few pits reach 2.04 m under the main floor (the lowest
    # upward collision face; the drawn mesh has bits down to 2.7 m, under the ground, unseen).
    "remake": dict(root="extracted_remake", map="fy_iceworld_remake", name="content/iceworld/fy_iceworld_remake",
                   tag="iceworld_remake", terrain={"physics_group"}, lift=2.1,
                   skip={"physics_npcclip_playerclip", "physics_sky"},
                   skip_visual={"tree_deciduous_cards_01", "lightshaft_001", "cedar_branch_01",
                                "hr_aztec_tree_dead_branches", "urban_trees_branches02_small",
                                "downey_willow_bush_kit_01", "snow01"}),
    # the CS2 game folder's maps/fy_iceworld.vpk (the first one converted): one collision group, the whole map.
    # The map is walled in (4.9 m). The platform stands level with the wall tops, its edge against the south wall's
    # face (the wall is a face, no thickness: an overlap would show as a ledge inside). From the platform the players
    # step onto the map's own ramp in the south wall's middle (x -1..1, 4.7 m at the wall down to 3.4 m, then a drop)
    # and jump in. No way back up (the user: no ramp; the players redeploy outside). Lift 0: nothing lies under the
    # main floor.
    "old": dict(root="extracted", map="fy_iceworld", name="content/iceworld/fy_iceworld", tag="iceworld_old",
                terrain={"physics_group_brick"}, skip={"physics_npcclip_playerclip", "physics_sky"},
                skip_visual=set(), lift=0.0, platform_rise=4.9, platform_overlap=-0.05),
    # CS2 maps/de_dust2.vpk. Collision: every group (concrete, wood, metal, ...) as layered columns. The playable
    # part is walled in; the flat ground round it (z -0.8, the main floor) reaches the map's south edge at x -32..5.
    # From the T spawn a road (x -26..-19) runs south to that ground, closed by a wall 1 m thick, 2.9 m high at
    # y -12..-11; the map stays as it is (the user: no changes; the players redeploy into the map). The middle (mid and
    # the lower tunnels) lies 2-4.5 m under the main floor, the lowest drawn floor 4.66 m under it: lift 4.5 puts that
    # floor at the ground (the collision's lowest faces, 7.3 m under, are undrawn leftovers under the map).
    # Not drawn: the BLEND materials (decals, signs, dust, light shafts) and the alpha-cut plants, cards, bars and
    # wire (no HD2 cutout material yet; solid they would wall off windows and fences).
    "dust2": dict(root="extracted_dust2", map="de_dust2", name="content/cs2/de_dust2", tag="cs2_de_dust2",
                  terrain="all", lift=4.5, tex_max=1024, nrm_max=512,
                  skip={"physics_npcclip_playerclip", "physics_npcclip_playerclip_Wood", "physics_sky",
                        "physics_csgo_grenadeclip"},
                  skip_blend=True,
                  skip_visual={"agave_plant_01", "antenna_card", "dust_chainlink_fence_wire_001",
                               "dust_door_80x128_01_bars", "dust_metal_panels_rusty_alpha_01",
                               "dust_mudbrick_transition", "dust_weeds_01", "dust_window_bars_metal_01_alpha",
                               "dust_window_bars_metal_01b_alpha", "grape_leaves_01", "olive_branch_01",
                               "palm_frond_01", "sagebrush_01", "satellite_dish_card", "sumac_01", "weeds_cressa_01",
                               "zebra_grass_01", "black_simple"},
                  platform_x=-13.5),
    # CS2 maps/de_mirage.vpk, in the Illuminate city "Take Down Overship" cannon stamps (build_city_stamp.py), not the
    # TCS stamps. Collision: every group but the clips (playerclip, grenadeclip, the playerclip ladder, sky); the
    # wooden ladder itself stays (drawn, a flat face). The physics bounds are 150 x 152 m (the city lot is 64 x 64).
    # Lift: the main floor (most common column top) is 4.5 m over the lowest collision; the lowest drawn floor is a
    # 10 x 12 m yard in the south-west (x -57..-48, y -55..-43 in stamp coordinates), 4.5 m under the main floor, the
    # rest of the low ground (the B side street, -1.5..-1) 3 m higher. Lift 4.35 puts that yard at z 0.05.
    # cannon_at: where the stamp's cannon group goes, in stamp coordinates (map centred): the flat out-of-bounds yard in
    # the south-east corner (x 43..75, y -76..-33, open sky, under one CS playerclip box, level with the main floor).
    # Not drawn: BLEND (decals, glass, posters) and the alpha-cut plants, trees, fences, rails, gate bars, ladder rungs
    # and the wall-hole cutout (no HD2 cutout material yet).
    "mirage": dict(root="extracted_mirage", map="de_mirage", name="content/cs2/de_mirage", tag="cs2_de_mirage",
                   terrain="all", lift=4.35, tex_max=1024, nrm_max=512,
                   skip={"physics_npcclip_playerclip", "physics_sky", "physics_csgo_grenadeclip",
                         "physics_ladder_npcclip_playerclip_ladder"},
                   skip_blend=True,
                   skip_visual={"claypot_plants01", "fence001", "flower_a", "flower_b", "flower_barrel", "flower_c",
                                "flower_d", "gate_door01a", "mall_trees_branches01", "mall_trees_branches03",
                                "metalrail011a", "rungs", "urban_trees_branches02_mip0", "urban_trees_branches03",
                                "urban_trees_branches03_medium_animated", "urban_trees_branches03_small",
                                "wall_hole_diffuse"},
                   stamp="city", cannon_at=(59.0, -50.0)),
    # BF4 MP_Siege (Siege of Shanghai) C-point skyscraper, made by build_siege_glb.py from the Frosty export
    # (EA/DICE assets: local only, never published), in the city cannon stamps (build_city_stamp.py). 224 m tall, the
    # lobby floor at glTF y 0, the roof (m_Skyscraper_ConcreteTile_01) at y 220.3 over x -31.5..29.1, z -28.1..28.2.
    # The most common column top would be the roof (the floor slabs of ~50 storeys stack there), so floor_z names
    # the ground outright: the lobby floor (glTF y 0). Collision: the tower's own triangles except the lobby's
    # glass (build_siege_glb.NO_COLLISION), so the lobby can be walked into; nothing else to skip. Textures at
    # their own size (2048, the concrete tiles 4096) as BF4 ships them. cannon_at: on the flat south half of the
    # roof (HD2 y -29..-10, z 220.5); the north half is the sky bar's floor 5-10 m lower (y -9..9, x -25..9) and
    # its terrace (x 9..29). The stamp's controller goes 16 m south of the cannon, and the roof ends at y -28.5,
    # so the cannon stands at y -12. Players reach the roof by reinforcement / redeploy.
    "siege": dict(root="extracted_bf4", map="mp_siege_tower", name="content/bf4/mp_siege_tower", tag="bf4_mp_siege",
                  terrain="all", lift=0.0, tex_max=2048, nrm_max=1024, floor_z=0.0,
                  skip=set(), skip_visual=set(), stamp="city", cannon_at=(-1.0, -12.0)),
}
# GMod gm_bf4shanghai, 2026-12-06: Source -> glTF (x,z,-y)*0.0254, then the unchanged TCS back end.
# Scale proof: oildrum001 VVD height 45 units / PHY height 1.143 m = 0.025400000175 m/unit.
# C tower: (8669-192)*0.0254 = 215.3158 m; the original BF4 tower is 71.6578 x 69.1592 x 224.3351 m.
# The rebuilt map has oversized 110-unit lift doors (2.794 m); do not resize it to fit standard doors.
# Sky_camera leaf 7898, scale 16: exclude sky areas 2/4 and geometry below -2000 units in the empty gap.
# Excluded: 2708 sky faces, 153 sky brushes, 122 sky props, 7 sky displacements; 1424 tool faces,
# 204 player/monsterclip brushes, 23 non-solid brushes, 12 tool/volume entities, 7 never-solid entities.
# World solids are exact clipped brush polygons, without new boundary caps: 58 sides clipped, 15 emptied.
# 183 func_breakable_surf entities and water (866 visible faces / 3 non-sky water brushes) are visual only.
# Kept: 154 displacements, 6405 prop instances; missing light_lowprofile01 VVD skips 259 instances.
# PHY is preferred; 32 missing-PHY model types / 898 instances use visual triangles, never boxes.
# Five collision groups remain distinct: concrete, gravel, metal, stone, wood, not HD2 default.
# 98 doors (55 initially open / 43 closed), 32 buttons: original spawn poses, no scripts or elevators.
# door_skip accepts hammer IDs or targetnames; empty by default. No doors opened for platform access.
# Main street z=192u=4.8768m, lowest walkable riverbed z=-512u=-13.0048m. lift=17.8816 puts
# the riverbed at stamp z=0.2m and street at 18.0816m. Prop roots reach -1.8683m, not walkable floors.
# Ignoring the riverbed would use lift=10.3632: street=10.5632m but bed=-7.3184m (rejected).
# Map-centred visible bounds: x +/-404.292m, y -343.457..340.436m. Source frame centre (-11.65828,-46.65978)m.
# Platform 92x84m, x -46.0003..45.9997, y -429.4571..-345.4571, z=18.0816m; 2m south gap, no ramp.
# platform_x is in source metres, so -11.6586 centres it on the stamp. Ground: street_cobblestone.
# 900m lot centred (0,-43), 64 circles r=79.551003: covers map/platform +35m, corner radius 667.4946m,
# entire circle union <=667.5898m < level-11 wilderness radius 778.24m. This offset still needs game review.
# Visual 5127220 triangles / 9 units (max1198928 vertices, 64 materials); colour1024/normal512, no lights.
# Final collision 2327988 triangles / 172 shapes / 58 units; GPU 772511104 bytes total; read back OK.
MAPS["shanghai"] = dict(root="extracted_shanghai", map="gm_bf4shanghai",
                        name="content/gmod/gm_bf4shanghai", tag="gmod_shanghai", terrain="all",
                        skip=set(), skip_visual=set(), door_skip=set(),
                        floor_z=4.8768, lift=17.8816, platform_x=-11.6586, platform_rise=0.0, platform_overlap=-2.0,
                        tex_max=1024, nrm_max=512, cutout=True, metal=False, lights=False)
# 2026-12-06 Shanghai-v1 in game: metal=True (the HQ-v5 mode the user rejected: "outdoors too dark") made the far
# view and shaded faces too dark; Source normal-map alpha is not roughness. v2 = metal=False, the accepted HQ-v4 look.
# dust2 with every drawn texture at its own resolution (the user's highest-quality test, 2026-12-04): CS2's maps are at
# most 2048 (colour 212 textures, normals 149; about 0.9 GB of BC3 with mips against 0.3 GB at 1024/512).
MAPS["dust2hq"] = dict(MAPS["dust2"], tex_max=8192, nrm_max=8192, cutout=True, tint=True, skip_visual={"black_simple"},
                       lights=True)   # never set metal=True: HQ-v5 experiment, rejected by the user (outdoors too dark); see SKILL.md
# cutout: the glTF MASK materials (chain-link wire, window and door bars, plants, cards) are drawn alpha-cut with
# the foliage material (iceworld_materials.FOLIAGE_*), so skip_visual keeps only black_simple; BLEND stays out.
MAP = None
FLOOR_Z = None


def glb_json(path):
    with open(path, "rb") as f:
        head = f.read(20)
        n = struct.unpack_from("<I", head, 12)[0]
        import json
        return json.loads(f.read(n))


def configure(key):
    global MAP, ROOT, WORLD, PHYS, TEXDIR, NAME, TAG, TERRAIN, SKIP, SKIP_VISUAL, PLATFORM_RISE, PLATFORM_OVERLAP,         PLATFORM_X, RAMPS, MAP_LIFT, FLOOR_LIFT, TEX_MAX, NRM_MAX
    c = MAPS[key]
    MAP = key
    ROOT = os.path.join(HERE, "..", c["root"])
    WORLD = os.path.join(ROOT, "glb", "maps", c["map"], "world.glb")
    PHYS = os.path.join(ROOT, "physglb", "maps", c["map"], "world_physics_physics.glb")
    TEXDIR = os.path.join(ROOT, "glb", "maps", c["map"])
    NAME, TAG, TERRAIN, SKIP = c["name"], c["tag"], c["terrain"], c["skip"]
    SKIP_VISUAL = set(c["skip_visual"])
    if c.get("skip_blend") and os.path.isfile(WORLD):
        SKIP_VISUAL |= {m["name"] for m in glb_json(WORLD)["materials"] if m.get("alphaMode") == "BLEND"}
    PLATFORM_RISE = c.get("platform_rise", 0.0)          # the platform's top above the map's main floor
    PLATFORM_OVERLAP = c.get("platform_overlap", 1.0)    # how far the platform reaches in under the map's south edge
    PLATFORM_X = c.get("platform_x")
    RAMPS = c.get("ramps", [])
    MAP_LIFT = c.get("lift", 0.0)
    FLOOR_LIFT = 0.2 + MAP_LIFT
    TEX_MAX, NRM_MAX = c.get("tex_max", 2048), c.get("nrm_max", 1024)
    global FLOOR_Z
    FLOOR_Z = c.get("floor_z")      # the map's main floor as an absolute glTF height, when the most common column top is not it
    global CUTOUT, TINT
    CUTOUT = c.get("cutout", False)
    TINT = c.get("tint", False)
    global METAL
    METAL = c.get("metal", False)      # colour alpha = CS2 metalness, normal alpha = CS2 roughness (with_metal)
    global LIGHTS
    LIGHTS = c.get("lights", False)    # lights.py: CS2's indoor lights and fill lights under roofs, as HD2 light units
    _cache.clear()


def is_terrain(mesh):
    return TERRAIN == "all" or mesh in TERRAIN


def to_stamp(x, y, z):
    """Map coordinates (x east, y north, z up, uncentred) -> stamp coordinates."""
    cx, cy, z0 = frame()
    return x - cx, y - cy, z - z0


_cache = {}
configure("remake")


def frame():
    if "frame" not in _cache:
        _, prims = glb_np.primitives(PHYS, want=("POSITION",))
        ter = [p for p in prims if is_terrain(p["mesh"]) and p["mesh"] not in SKIP]
        g = np.concatenate([p["pos"] for p in ter])
        cx = (g[:, 0].min() + g[:, 0].max()) / 2
        cy = (-g[:, 2].min() + -g[:, 2].max()) / 2
        _cache["phys"] = prims
        if FLOOR_Z is not None:
            _cache["frame"] = (cx, cy, FLOOR_Z - FLOOR_LIFT)
            print(f"  frame: centre ({cx:.2f}, {cy:.2f}), floor {FLOOR_Z:.2f} m (set by floor_z), "
                  f"lowest point {g[:, 1].min():.2f} m")
            return _cache["frame"]
        _cache["frame"] = (cx, cy, g[:, 1].min())
        # the main floor = the most common column height over the map (the flat snow field, 2.9 m above the
        # lowest point); test 8 put the lowest point at z 0 and the whole map floated
        grid = heights(np.concatenate([to_hd2(p["pos"])[p["idx"]] for p in ter]))
        h = np.round(np.array(list(grid.values())) / 0.1).astype(np.int64)
        floor = np.bincount(h - h.min()).argmax() * 0.1 + h.min() * 0.1
        _cache["frame"] = (cx, cy, g[:, 1].min() + floor - FLOOR_LIFT)
        print(f"  frame: centre ({cx:.2f}, {cy:.2f}), floor {floor:.2f} m above the lowest point")
    return _cache["frame"]


def to_hd2(p):
    cx, cy, z0 = frame()
    return np.c_[p[:, 0] - cx, -p[:, 2] - cy, p[:, 1] - z0]


def footprint():
    """(x0, x1, y0, y1) of what the map draws and collides with, in stamp coordinates."""
    if "footprint" not in _cache:
        frame()
        P = np.concatenate([to_hd2(p["pos"]) for p in _cache["phys"] if p["mesh"] not in SKIP])
        _, prims = glb_np.primitives(WORLD, want=("POSITION",))
        V = np.concatenate([to_hd2(p["pos"]) for p in prims if p["material"] not in SKIP_VISUAL])
        Q = np.concatenate([P, V])
        _cache["footprint"] = (float(Q[:, 0].min()), float(Q[:, 0].max()), float(Q[:, 1].min()), float(Q[:, 1].max()))
    return _cache["footprint"]


def samples(tri):
    """tri (n,3,3) HD2 points -> (cell key, z) of points every CELL/2 over each triangle."""
    e = np.max(np.linalg.norm(tri - np.roll(tri, 1, axis=1), axis=2), axis=1)
    pts = [tri.reshape(-1, 3), tri.mean(axis=1)]
    for t in np.nonzero(e > CELL / 2)[0]:
        n = int(math.ceil(e[t] / (CELL / 2)))
        a, b, c = tri[t]
        u, v = np.meshgrid(np.arange(n + 1), np.arange(n + 1))
        m = (u + v) <= n
        u, v = u[m] / n, v[m] / n
        pts.append(a + np.outer(u, b - a) + np.outer(v, c - a))
    P = np.concatenate(pts)
    ij = np.floor(P[:, :2] / CELL).astype(np.int64)
    return (ij[:, 0] + 100000) * 1000000 + (ij[:, 1] + 100000), P[:, 2]


def layers(tri):
    """The collision surfaces over each CELL as solid layers: {(i, j): [(lo, hi), ...]} bottom up. A cell's samples
    split wherever two heights are more than GAP apart (room to walk under: a tarp, a roof, a beam). The lowest layer
    is ground, solid from below; the ones above are slabs SLAB thick under their lowest point. Test 12 filled each cell
    from the ground to its highest surface, which walled off the ways under overhangs."""
    key, z = samples(tri)
    o = np.lexsort((z, key)); key, z = key[o], z[o]
    brk = np.r_[True, (key[1:] != key[:-1]) | (np.diff(z) > GAP)]
    st = np.nonzero(brk)[0]
    lo, hi, kk = np.minimum.reduceat(z, st), np.maximum.reduceat(z, st), key[st]
    out = {}
    for k_, a, b in zip(kk, lo, hi):
        c = (int(k_ // 1000000) - 100000, int(k_ % 1000000) - 100000)
        out.setdefault(c, []).append((float(a), float(b)))
    return out


def layer_boxes(cells):
    """Greedy rectangles over cells with the same (quantised) layer: [(x0, x1, y0, y1, z0, z1)]."""
    by = {}
    for c, ls in cells.items():
        for n, (a, b) in enumerate(ls):
            lo = BOX_FLOOR if n == 0 else math.floor((a - SLAB) / STEP) * STEP
            hi = max(round(b / STEP) * STEP, lo + STEP)
            by.setdefault((lo, hi), set()).add(c)
    boxes = []
    for (lo, hi), cs in by.items():
        seen = set()
        for (i, j) in sorted(cs):
            if (i, j) in seen:
                continue
            w = 1
            while (i, j + w) in cs and (i, j + w) not in seen:
                w += 1
            d = 1
            while all((i + d, j + c) in cs and (i + d, j + c) not in seen for c in range(w)):
                d += 1
            for a in range(d):
                for c in range(w):
                    seen.add((i + a, j + c))
            boxes.append((i * CELL, (i + d) * CELL, j * CELL, (j + w) * CELL, lo, hi))
    return boxes


def heights(tri):
    """tri (n,3,3) HD2 points -> {(i, j): top z} on the CELL grid, sampling each triangle every CELL/2."""
    e = np.max(np.linalg.norm(tri - np.roll(tri, 1, axis=1), axis=2), axis=1)
    pts = [tri.reshape(-1, 3), tri.mean(axis=1)]
    big = np.nonzero(e > CELL / 2)[0]
    for t in big:
        n = int(math.ceil(e[t] / (CELL / 2)))
        a, b, c = tri[t]
        u, v = np.meshgrid(np.arange(n + 1), np.arange(n + 1))
        m = (u + v) <= n
        u, v = u[m] / n, v[m] / n
        pts.append(a + np.outer(u, b - a) + np.outer(v, c - a))
    P = np.concatenate(pts)
    ij = np.floor(P[:, :2] / CELL).astype(np.int64)
    key = (ij[:, 0] + 100000) * 1000000 + (ij[:, 1] + 100000)
    o = np.argsort(key, kind="stable"); k = key[o]; z = P[o, 2]
    uk, st = np.unique(k, return_index=True)
    top = np.maximum.reduceat(z, st)
    return {(int(kk // 1000000) - 100000, int(kk % 1000000) - 100000): float(t) for kk, t in zip(uk, top)}


def column_boxes(grid):
    q = {c: round(h / STEP) for c, h in grid.items()}
    seen, boxes = set(), []
    for (i, j) in sorted(q):
        if (i, j) in seen:
            continue
        h = q[(i, j)]; w = 1
        while (i, j + w) in q and (i, j + w) not in seen and q[(i, j + w)] == h:
            w += 1
        d = 1
        while all((i + d, j + c) in q and (i + d, j + c) not in seen and q[(i + d, j + c)] == h for c in range(w)):
            d += 1
        for a in range(d):
            for c in range(w):
                seen.add((i + a, j + c))
        boxes.append((i * CELL, (i + d) * CELL, j * CELL, (j + w) * CELL, h * STEP))
    return boxes


def pieces(pos, idx):
    """Connected pieces of a triangle soup (vertices joined by position)."""
    key = np.round(pos, 3)
    _, vid = np.unique(key, axis=0, return_inverse=True)
    vid = vid.reshape(-1)
    parent = np.arange(vid.max() + 1)
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    for t in idx:
        a, b, c = (find(vid[i]) for i in t)
        parent[b] = a; parent[find(c)] = a
    groups = {}
    for t in idx:
        groups.setdefault(find(vid[t[0]]), set()).update(t.tolist())
    return [pos[sorted(g)] for g in groups.values()]


def collision_shapes():
    frame()
    shapes = []
    # all terrain meshes as one triangle soup: layered per mesh, an awning alone over its cells would be filled
    # from the ground up
    ter = [p for p in _cache["phys"] if p["mesh"] not in SKIP and is_terrain(p["mesh"])]
    if ter:
        cells = layers(np.concatenate([to_hd2(p["pos"])[p["idx"]] for p in ter]))
        boxes = layer_boxes(cells)
        for k, (x0, x1, y0, y1, z0, z1) in enumerate(boxes):
            pts = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
            shapes.append(pw.Shape(pts, material="stone", name=f"{NAME}/col{k}"))
        nl = sum(len(v) for v in cells.values())
        print(f"  collision: {', '.join(sorted({p['mesh'] for p in ter}))[:120]}: {sum(len(p['idx']) for p in ter)} "
              f"tris -> {len(cells)} cells, {nl} layers ({nl - len(cells)} above ground) -> {len(boxes)} boxes")
    for p in _cache["phys"]:
        if p["mesh"] in SKIP or is_terrain(p["mesh"]):
            continue
        P = to_hd2(p["pos"])
        if False:
            pass
        else:
            n0 = len(shapes)
            for k, piece in enumerate(pieces(P, p["idx"])):
                if len(piece) < 4 or np.ptp(piece, axis=0).min() < 0.01:
                    continue
                try:
                    shapes.append(pw.Shape([tuple(map(float, v)) for v in piece], material="default",
                                           name=f"{NAME}/{p['mesh']}{k}"))
                except Exception:  # noqa: BLE001 - coplanar points: the piece's bounding box instead
                    lo, hi = piece.min(0), piece.max(0)
                    hi = np.maximum(hi, lo + 0.02)
                    shapes.append(pw.Shape([(float(x), float(y), float(z)) for x in (lo[0], hi[0])
                                            for y in (lo[1], hi[1]) for z in (lo[2], hi[2])],
                                           material="default", name=f"{NAME}/{p['mesh']}{k}"))
            print(f"  collision: {p['mesh']} -> {len(shapes) - n0} convex pieces")
    return shapes


MESH_TRIS = 20000          # triangles per mesh shape (the shared-vertex index is u16)


def collision_meshes():
    """The map's collision as exact triangle meshes (cms.py: hknpCompressedMeshShape): every physics mesh but SKIP,
    in stamp coordinates, degenerate triangles dropped, split into spatially compact pieces of <= MESH_TRIS."""
    frame()
    ps = [p for p in _cache["phys"] if p["mesh"] not in SKIP]
    T = np.concatenate([to_hd2(p["pos"])[p["idx"]] for p in ps])
    M = np.concatenate([np.full(len(p["idx"]), hd2_material(p["mesh"]), dtype=object) for p in ps])
    e = np.stack([np.linalg.norm(T[:, (k + 1) % 3] - T[:, k], axis=1) for k in range(3)], axis=1)
    area = np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1) / 2
    keep = (e.min(1) > 1e-3) & (area > 1e-6)
    T, M = T[keep], M[keep]
    cen = T.mean(1)
    pieces_ = []

    def split(ix):
        if len(ix) <= MESH_TRIS:
            pieces_.append(ix); return
        c = cen[ix]; ax = int(np.argmax(c.max(0) - c.min(0)))
        o = ix[np.argsort(c[:, ax], kind="stable")]; m = len(o) // 2
        split(o[:m]); split(o[m:])
    counts = {}
    for mat in sorted(set(M)):
        ix = np.nonzero(M == mat)[0]
        counts[mat] = len(ix)
        before = len(pieces_)
        split(ix)
        pieces_[before:] = [(mat, p) for p in pieces_[before:]]
    out = [pw.MeshShape(T[ix], material=mat, name=f"{NAME}/mesh{k}") for k, (mat, ix) in enumerate(pieces_)]
    print(f"  collision: {len(ps)} meshes, {len(T)} triangles ({int((~keep).sum())} degenerate dropped) -> "
          f"{len(out)} mesh shapes; materials {counts}")
    return out


# CS2 physics group -> HD2 physics material. 0.2 (dust2-v2) used "default" everywhere and stratagem beacons bounced
# off the whole map (on the game's own ground they stuck); the game's static meshes use metal, stone, concrete, gravel
# and wood (survey of the static mesh actors), so the map gets those, by the CS2 group's own surface name.
HD2_MATERIALS = (("wood", "wood"), ("metal", "metal"), ("chainlink", "metal"), ("rubber", "metal"),
                 ("computer", "metal"), ("rock", "stone"), ("brick", "stone"), ("pottery", "stone"),
                 ("tile", "stone"), ("dirt", "gravel"), ("sand", "gravel"), ("concrete", "concrete"))


def hd2_material(group):
    g = group.lower()
    if MAP == "shanghai" and g in {"physics_" + material for material in ("concrete", "stone", "metal", "wood", "gravel")}:
        return g.removeprefix("physics_")
    return next((m for key, m in HD2_MATERIALS if key in g), "concrete")


def colour_maps(js):
    out = {}
    for m in js["materials"]:
        t = m.get("pbrMetallicRoughness", {}).get("baseColorTexture")
        if t is not None:
            img = js["images"][js["textures"][t["index"]]["source"]]
            if img.get("uri"):
                out[m["name"]] = img["uri"]
    return out


def normal_maps(js):
    out = {}
    for m in js["materials"]:
        t = m.get("normalTexture")
        if t is not None:
            img = js["images"][js["textures"][t["index"]]["source"]]
            if img.get("uri"):
                out[m["name"]] = img["uri"]
    return out


def with_metal(im, m, js):
    """im (RGBA) with its alpha set to the CS2 metalness: the parent's colour slot is BaseColorMetalMap, A = metal.
    Dust2-HQ-v4 and before kept the CS2 colour map's alpha, 255 on 230 of dust2's 274 maps, so the whole map drew as
    bare metal (no diffuse: lamps lit only highlights, interiors stayed dark). The game's own maps: plantationbox 0,
    vending machine 28 on average, the parent's default 0. glTF metallicRoughnessTexture B x metallicFactor; none of
    dust2's 173 such maps has any metal."""
    from PIL import Image
    p = m.get("pbrMetallicRoughness", {})
    f = float(p.get("metallicFactor", 1.0)) if "metallicRoughnessTexture" in p else float(p.get("metallicFactor", 0.0))
    t = p.get("metallicRoughnessTexture")
    if t is not None:
        src = os.path.join(TEXDIR, js["images"][js["textures"][t["index"]]["source"]]["uri"])
        metal = Image.open(src).convert("RGBA").getchannel("B").resize(im.size)
        metal = metal.point(lambda v: int(round(v * f)))
    else:
        metal = Image.new("L", im.size, int(round(255 * f)))
    r, g, b, _ = im.convert("RGBA").split()
    return Image.merge("RGBA", (r, g, b, metal))


def tint_of(m):
    """The glTF material slot's baseColorFactor RGB (linear) when TINT and it is not white, else None. Source2Viewer
    puts CS2's colour tint there (g_vColorTint, the prop's own tint, TextureColor): 478 of dust2's 713 slots, e.g. the
    A-site crate tarps (dust_shipping_crate_tarp_02 in 6 colours). Dust2-HQ-v1 left them out: the tarps came out grey."""
    if not TINT:
        return None
    f = (m.get("pbrMetallicRoughness", {}).get("baseColorFactor") or [1, 1, 1, 1])[:3]
    f = tuple(round(float(c), 3) for c in f)
    return None if all(abs(c - 1) < 1e-3 for c in f) else f


def mat_key(m):
    t = tint_of(m)
    return m["name"] if t is None else m["name"] + "#" + "".join(f"{round(c * 255):02x}" for c in t)


def tinted(png, tint):
    """An RGBA image of png with its colour multiplied by tint in linear light (glTF baseColorFactor)."""
    from PIL import Image
    im = (png if isinstance(png, Image.Image) else Image.open(png)).convert("RGBA")
    if tint is None:
        return im
    a = np.asarray(im).astype(np.float32) / 255
    rgb = a[..., :3]
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4) * np.array(tint, np.float32)
    srgb = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(np.clip(lin, 0, 1), 1 / 2.4) - 0.055)
    a[..., :3] = srgb
    return Image.fromarray(np.clip(a * 255 + 0.5, 0, 255).astype(np.uint8), "RGBA")


def materials(game, fr):
    """Like iceworld_materials.resources, for the remake's materials (colour maps at most TEX_MAX)."""
    js, _ = glb_np.load(WORLD)
    T, M = hd.TYPE["texture"], hd.TYPE["material"]
    fr_mat = fr.read(M, imat.FR_MATERIAL, 0); fr_tex = fr.read(T, imat.FR_TEXTURE, 0)
    parent = game.read(M, imat.PARENT, 0)
    ns = struct.unpack_from("<I", parent, 0x40)[0]
    p_tex = struct.unpack_from(f"<{ns}Q", parent, 0x88 + 4 * ns)
    res = [(M, imat.PARENT, *(game.read(M, imat.PARENT, p) or b"" for p in range(3)))]
    for slot in range(ns):
        n = f"{p_tex[slot]:016x}"
        res.append((T, n, *(game.read(T, n, p) or b"" for p in range(3))))
    old_max, imat.MAX_SIZE = imat.MAX_SIZE, TEX_MAX
    mats, cutout_res = {}, []
    try:
        cmap = colour_maps(js)
        nmap = normal_maps(js)
        normals = {}   # name -> normal texture hash (shared by every tint of a material)
        for m in js["materials"]:
            name, key, tint = m["name"], mat_key(m), tint_of(m)
            if key in mats or name in SKIP_VISUAL:   # a key can fill several material slots (dust2: 713 slots)
                continue
            if CUTOUT and m.get("alphaMode") == "MASK":
                if not cutout_res:
                    cutout_res.append((M, imat.FOLIAGE_MASTER, *(game.read(M, imat.FOLIAGE_MASTER, p) or b"" for p in range(3))))
                    res.append(cutout_res[0])
                mats[key] = cutout_material(game, fr_tex, m, cmap.get(name), nmap.get(name), res, key=key, tint=tint)
                continue
            mat = bytearray(fr_mat)
            for slot in imat.SLOTS_DEFAULT:
                struct.pack_into("<Q", mat, 0x88 + 4 * ns + 8 * slot, p_tex[slot])
            if name in SKIP_VISUAL:
                continue
            if name in cmap and os.path.isfile(os.path.join(TEXDIR, cmap[name])):
                th = hd.h64(f"content/{TAG}/textures/{key}")
                src = os.path.join(TEXDIR, cmap[name])
                head, blocks, size = imat.texture(with_metal(tinted(src, tint), m, js) if METAL else
                                                  (tinted(src, tint) if tint else src), fr_tex)
                res.append((T, th, head, b"", blocks))
                struct.pack_into("<Q", mat, 0x88 + 4 * ns + 8 * imat.SLOT_COLOUR, int(th, 16))
                note = f"{size[0]}x{size[1]}" + (f", tint {tint}" if tint else "")
            else:
                struct.pack_into("<Q", mat, 0x88 + 4 * ns + 8 * imat.SLOT_COLOUR, p_tex[imat.SLOT_COLOUR])
                note = "no colour map (parent default)"
            nf = nmap.get(name)
            if nf and "normal" in nf and not nf.startswith("default_normal") and os.path.isfile(os.path.join(TEXDIR, nf)):
                nh = hd.h64(f"content/{TAG}/normals/{name}")
                if name not in normals:
                    imat.MAX_SIZE = NRM_MAX
                    head, blocks, size = imat.texture(os.path.join(TEXDIR, nf), fr_tex, normal=True, keep_alpha=METAL)
                    imat.MAX_SIZE = TEX_MAX
                    res.append((T, nh, head, b"", blocks))
                    normals[name] = size
                size = normals[name]
                struct.pack_into("<Q", mat, 0x88 + 4 * ns + 8 * imat.SLOT_NORMAL, int(nh, 16))
                note += f", normal {size[0]}x{size[1]}"
            mh = hd.h64(f"content/{TAG}/materials/{key}")
            res.append((M, mh, bytes(mat), b"", b""))
            mats[key] = int(mh, 16)
            print(f"  material {key}: {note}")
    finally:
        imat.MAX_SIZE = old_max
    return mats, res


def cutout_material(game, fr_tex, m, colour, normal, res, key=None, tint=None):
    """An alpha-cut material for a glTF MASK material: a copy of the game's foliage material (FOLIAGE_TEMPLATE) with
    our three textures. The CS2 colour map's alpha, cut at the material's alphaCutoff (glTF default 0.5), becomes a
    0/255 mask in both the colour (Tex0) and the data map (Tex2), so the result does not hang on the template's own
    OpacityThreshold. Returns the material hash."""
    from PIL import Image
    T, M = hd.TYPE["texture"], hd.TYPE["material"]
    name = key or m["name"]
    tpl = bytearray(game.read(M, imat.FOLIAGE_TEMPLATE, 0))
    ns = struct.unpack_from("<I", tpl, 0x40)[0]
    assert ns == 3 and struct.unpack_from("<Q", tpl, 0x18)[0] == int(imat.FOLIAGE_MASTER, 16), "foliage template changed"
    at = 0x88 + 4 * ns
    cut = int(round(255 * m.get("alphaCutoff", 0.5)))
    src = Image.open(os.path.join(TEXDIR, colour)).convert("RGBA") if colour else Image.new("RGBA", (4, 4), (128, 128, 128, 255))
    mask = src.getchannel("A").point(lambda a: 255 if a >= cut else 0)
    r, g, b, _ = tinted(src, tint).split()
    col = Image.merge("RGBA", (r, g, b, mask))
    data = Image.merge("RGBA", (Image.new("L", src.size, 255), Image.new("L", src.size, 200), Image.new("L", src.size, 255), mask))
    th = hd.h64(f"content/{TAG}/cutout/{name}/colour")
    head, blocks, size = imat.texture(col, fr_tex, dxgi=imat.DXGI_BC3_UNORM)
    res.append((T, th, head, b"", blocks))
    dh = hd.h64(f"content/{TAG}/cutout/{name}/data")
    head, blocks, _ = imat.texture(data, fr_tex, dxgi=imat.DXGI_BC3_UNORM)
    res.append((T, dh, head, b"", blocks))
    nh = hd.h64(f"content/{TAG}/cutout/{name}/normal")
    if normal and "normal" in normal and not normal.startswith("default_normal") and os.path.isfile(os.path.join(TEXDIR, normal)):
        old, imat.MAX_SIZE = imat.MAX_SIZE, NRM_MAX
        head, blocks, _ = imat.texture(os.path.join(TEXDIR, normal), fr_tex, normal=True)
        imat.MAX_SIZE = old
        note = "normal map"
    else:
        head, blocks, _ = imat.texture(Image.new("RGBA", (4, 4), (128, 128, 255, 255)), fr_tex, normal=True)
        note = "flat normal"
    res.append((T, nh, head, b"", blocks))
    struct.pack_into("<Q", tpl, at + 8 * imat.FOLIAGE_SLOT_DATA, int(dh, 16))
    struct.pack_into("<Q", tpl, at + 8 * imat.FOLIAGE_SLOT_COLOUR, int(th, 16))
    struct.pack_into("<Q", tpl, at + 8 * imat.FOLIAGE_SLOT_NORMAL, int(nh, 16))
    mh = hd.h64(f"content/{TAG}/cutout/{name}")
    res.append((M, mh, bytes(tpl), b"", b""))
    print(f"  material {name}: alpha-cut (foliage), {size[0]}x{size[1]}, cut {cut}, {note}")
    return int(mh, 16)


VIS_MAX_VERTS = 1_200_000   # per visual unit (48 MB of vertices): dust2 in one unit (4.1 M vertices, a 165 MB
                            # buffer) crashed at boot, a GPU resource left null (exe+0x6a9c1d calls GetDesc on it);
                            # the remake's single 85 MB unit loads
VIS_MAX_MATERIALS = 64


def visual_units(base, mats):
    """[(resource name, unit, gpu)]: the map's visual mesh, one group per primitive (Source2 keeps every primitive
    under 65536 vertices, so u16 indices), each unit's material list = the materials it uses, in the Firing Range
    vertex layout. Big maps are split (primitives sorted by material) into units of at most VIS_MAX_VERTS vertices
    and VIS_MAX_MATERIALS materials; the first keeps NAME, the others are NAME_part<k>."""
    js, prims = glb_np.primitives(WORLD)
    prims = [p for p in prims if p["material"] not in SKIP_VISUAL]
    for p in prims:   # group by the material slot's key (name, plus its colour tint when TINT)
        if p.get("material_index") is not None:
            p["material"] = mat_key(js["materials"][p["material_index"]])
    if sum(len(p["pos"]) for p in prims) > VIS_MAX_VERTS or len({p["material"] for p in prims}) > VIS_MAX_MATERIALS:
        prims.sort(key=lambda p: p["material"])
    chunks, cur, nv, ms = [], [], 0, set()
    for p in prims:
        n = len(p["pos"])
        if cur and (nv + n > VIS_MAX_VERTS or len(ms | {p["material"]}) > VIS_MAX_MATERIALS):
            chunks.append(cur); cur, nv, ms = [], 0, set()
        cur.append(p); nv += n; ms.add(p["material"])
    if cur:
        chunks.append(cur)
    out = []
    for k, ch in enumerate(chunks):
        name = NAME if k == 0 else f"{NAME}_part{k}"
        unit, gpu = visual_unit(base, mats, ch)
        out.append((name, unit, gpu))
    return out


def visual_unit(base, mats, prims):
    cx, cy, z0 = frame()
    names = sorted({p["material"] for p in prims})
    vbs, ibs, groups = [], [], []
    v0 = i0 = 0
    lo, hi, rad = np.full(3, 1e9), np.full(3, -1e9), 0.0
    for p in prims:
        P = np.c_[p["pos"][:, 0] - cx, p["pos"][:, 1] - z0, p["pos"][:, 2] + cy].astype(np.float32)
        N = p.get("nrm", np.tile([0.0, 1.0, 0.0], (len(P), 1)))
        UV = p.get("uv", np.zeros((len(P), 2), np.float32))
        n = len(P)
        assert n <= 65536
        v = np.zeros(n, dtype=[("c", "u1", 4), ("p", "<f4", 3), ("n", "<u4"), ("t", "<f4", 6)])
        v["c"] = 255; v["p"] = P; v["n"] = octa_np(N); v["t"] = np.tile(UV, 3)
        vbs.append(v.tobytes()); ib = p["idx"].astype("<u2").tobytes(); ibs.append(ib)
        groups.append((names.index(p["material"]), v0, n, i0, p["idx"].size))
        v0 += n; i0 += p["idx"].size
        lo = np.minimum(lo, P.min(0)); hi = np.maximum(hi, P.max(0)); rad = max(rad, float(np.linalg.norm(P, axis=1).max()))
    vb = b"".join(vbs); ib = b"".join(ibs)
    keys = [pw.thin("iceworld_material/" + n) for n in names]
    res = [mats.get(n, imat_default()) for n in names]
    unit, gpu = bim.write_unit(base, vb, ib, groups, keys, res, lo, hi, rad)
    print(f"  visual: {len(prims)} groups, {v0} vertices, {i0 // 3} triangles, {len(names)} materials, gpu {len(gpu) >> 20} MiB")
    return unit, gpu


def imat_default():
    return 0x58310E307E9FCDCC


def octa_np(N):
    s = np.abs(N).sum(1, keepdims=True); s[s == 0] = 1
    x, y, z = (N / s).T
    neg = z < 0
    xs, ys = x.copy(), y.copy()
    x = np.where(neg, (1 - np.abs(ys)) * np.where(xs >= 0, 1, -1), xs)
    y = np.where(neg, (1 - np.abs(xs)) * np.where(ys >= 0, 1, -1), ys)
    qx = np.clip(np.round((x * 0.5 + 0.5) * 1023), 0, 1023).astype(np.uint32)
    qy = np.clip(np.round((y * 0.5 + 0.5) * 1023), 0, 1023).astype(np.uint32)
    return qx | (qy << 10) | (511 << 20)


if __name__ == "__main__":
    s = collision_shapes()
    print(len(s), "shapes")
