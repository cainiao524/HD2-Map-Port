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
MAP_LIFT = 10.0         # the whole map stands this high over the stamp's ground: the bugs walk on the game's own
                        # navigation, which ignores the map's collision (tests 12-15), and cannot climb 10 m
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
    "remake": dict(root="extracted_remake", map="fy_iceworld_remake", name="content/iceworld/fy_iceworld_remake",
                   tag="iceworld_remake", terrain={"physics_group"},
                   skip={"physics_npcclip_playerclip", "physics_sky"},
                   skip_visual={"tree_deciduous_cards_01", "lightshaft_001", "cedar_branch_01",
                                "hr_aztec_tree_dead_branches", "urban_trees_branches02_small",
                                "downey_willow_bush_kit_01", "snow01"}),
    # the CS2 game folder's maps/fy_iceworld.vpk (the first one converted): one collision group, the whole map.
    # The map is walled in (4.9 m). The platform stands level with the wall tops, its edge against the south wall's
    # face (the wall is a face, no thickness: an overlap would show as a ledge inside). From the platform the players
    # step onto the map's own ramp in the south wall's middle (x -1..1, 4.7 m at the wall down to 3.4 m, then a drop)
    # and jump in. No way back up (the user: no ramp; the players redeploy outside).
    "old": dict(root="extracted", map="fy_iceworld", name="content/iceworld/fy_iceworld", tag="iceworld_old",
                terrain={"physics_group_brick"}, skip={"physics_npcclip_playerclip", "physics_sky"},
                skip_visual=set(), platform_rise=4.9, platform_overlap=-0.05),
    # CS2 maps/de_dust2.vpk. Collision: every group (concrete, wood, metal, ...) as layered columns. The playable
    # part is walled in; the flat ground round it (z -0.8, the main floor) reaches the map's south edge at x -32..5.
    # From the T spawn a road (x -26..-19) runs south to that ground, closed by a wall 1 m thick, 2.9 m high at
    # y -12..-11; the map stays as it is (the user: no changes; the players redeploy into the map). The lowest place
    # the players reach is 3.8 m under the main floor: lift 14.
    # Not drawn: the BLEND materials (decals, signs, dust, light shafts) and the alpha-cut plants, cards, bars and
    # wire (no HD2 cutout material yet; solid they would wall off windows and fences).
    "dust2": dict(root="extracted_dust2", map="de_dust2", name="content/cs2/de_dust2", tag="cs2_de_dust2",
                  terrain="all", lift=14.0, tex_max=1024, nrm_max=512,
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
}
MAP = None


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
    MAP_LIFT = c.get("lift", 10.0)
    FLOOR_LIFT = 0.2 + MAP_LIFT
    TEX_MAX, NRM_MAX = c.get("tex_max", 2048), c.get("nrm_max", 1024)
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
        _cache["frame"] = (cx, cy, g[:, 1].min())
        _cache["phys"] = prims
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
    e = np.stack([np.linalg.norm(T[:, (k + 1) % 3] - T[:, k], axis=1) for k in range(3)], axis=1)
    area = np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1) / 2
    keep = (e.min(1) > 1e-3) & (area > 1e-6)
    T = T[keep]
    cen = T.mean(1)
    pieces_ = []

    def split(ix):
        if len(ix) <= MESH_TRIS:
            pieces_.append(ix); return
        c = cen[ix]; ax = int(np.argmax(c.max(0) - c.min(0)))
        o = ix[np.argsort(c[:, ax], kind="stable")]; m = len(o) // 2
        split(o[:m]); split(o[m:])
    split(np.arange(len(T)))
    out = [pw.MeshShape(T[ix], material="default", name=f"{NAME}/mesh{k}") for k, ix in enumerate(pieces_)]
    print(f"  collision: {len(ps)} meshes, {len(T)} triangles ({int((~keep).sum())} degenerate dropped) -> "
          f"{len(out)} mesh shapes")
    return out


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
    mats = {}
    try:
        cmap = colour_maps(js)
        nmap = normal_maps(js)
        for m in js["materials"]:
            name = m["name"]
            if name in mats or name in SKIP_VISUAL:   # a name can fill several material slots (dust2: 713, 275 names)
                continue
            mat = bytearray(fr_mat)
            for slot in imat.SLOTS_DEFAULT:
                struct.pack_into("<Q", mat, 0x88 + 4 * ns + 8 * slot, p_tex[slot])
            if name in SKIP_VISUAL:
                continue
            if name in cmap and os.path.isfile(os.path.join(TEXDIR, cmap[name])):
                th = hd.h64(f"content/{TAG}/textures/{name}")
                head, blocks, size = imat.texture(os.path.join(TEXDIR, cmap[name]), fr_tex)
                res.append((T, th, head, b"", blocks))
                struct.pack_into("<Q", mat, 0x88 + 4 * ns + 8 * imat.SLOT_COLOUR, int(th, 16))
                note = f"{size[0]}x{size[1]}"
            else:
                struct.pack_into("<Q", mat, 0x88 + 4 * ns + 8 * imat.SLOT_COLOUR, p_tex[imat.SLOT_COLOUR])
                note = "no colour map (parent default)"
            nf = nmap.get(name)
            if nf and "normal" in nf and not nf.startswith("default_normal") and os.path.isfile(os.path.join(TEXDIR, nf)):
                nh = hd.h64(f"content/{TAG}/normals/{name}")
                imat.MAX_SIZE = NRM_MAX
                head, blocks, size = imat.texture(os.path.join(TEXDIR, nf), fr_tex, normal=True)
                imat.MAX_SIZE = TEX_MAX
                res.append((T, nh, head, b"", blocks))
                struct.pack_into("<Q", mat, 0x88 + 4 * ns + 8 * imat.SLOT_NORMAL, int(nh, 16))
                note += f", normal {size[0]}x{size[1]}"
            mh = hd.h64(f"content/{TAG}/materials/{name}")
            res.append((M, mh, bytes(mat), b"", b""))
            mats[name] = int(mh, 16)
            print(f"  material {name}: {note}")
    finally:
        imat.MAX_SIZE = old_max
    return mats, res


VIS_MAX_VERTS = 1_200_000   # per visual unit (48 MB of vertices): dust2 in one unit (4.1 M vertices, a 165 MB
                            # buffer) crashed at boot, a GPU resource left null (exe+0x6a9c1d calls GetDesc on it);
                            # the remake's single 85 MB unit loads
VIS_MAX_MATERIALS = 64


def visual_units(base, mats):
    """[(resource name, unit, gpu)]: the map's visual mesh, one group per primitive (Source2 keeps every primitive
    under 65536 vertices, so u16 indices), each unit's material list = the materials it uses, in the Firing Range
    vertex layout. Big maps are split (primitives sorted by material) into units of at most VIS_MAX_VERTS vertices
    and VIS_MAX_MATERIALS materials; the first keeps NAME, the others are NAME_part<k>."""
    _, prims = glb_np.primitives(WORLD)
    prims = [p for p in prims if p["material"] not in SKIP_VISUAL]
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
