"""fy_iceworld's visual mesh written into a HELLDIVERS 2 unit (a copy of BASE_UNIT, a 1 m box).

  unit, gpu = build(base_unit_main, materials={cs_material_name: hd2_material_hash, ...})

Base unit 5ae9a9da3521e252 (read 2026-12-03): three nodes, root -> 7f30e61c (local rotation +90 deg about x: the mesh
space is y-up, world = (x, -z, y), the same turn as glTF -> HD2) -> 4362dbe0, the mesh's node. One mesh, one stream:
  StreamInfo (one stream at +0x10): 320-byte component table {u32 type, u32 format, u32 index, u64}, u64 count:
      base box: position f32x3 (0, 2), normal packed u32 (1, 0x1e), uv f16x2 (4, 0x21), stride 20;
      written: COMPONENTS (the Firing Range layout, for its materials), stride 44
    +0x170 vertex count, +0x174 stride; +0x198 index count, +0x19c index type (0 = u16);
    +0x1b0 vertex buffer offset, +0x1b4 size, +0x1b8 index buffer offset, +0x1bc size (in the unit's .gpu_resources)
  normal 0x1e: bits 0-9 / 10-19 octahedral x / y as unorm10 (v * 2 - 1); bits 20-29 tangent-ish (511 on most faces)
  MeshInfo record: +0x08 bounds min, +0x14 max, +0x20 radius (max |v|), +0x24 flags (0x3 = drawn with shadows, as
    visible props without LOD groups; the base box had 0x5), +0x28 id, +0x2c node index, +0x68 material count,
    +0x6c material list offset, +0x78 group count, +0x7c group list offset; group = {material index, vertex start,
    vertex count, index start, index count, 0}
  Materials section: u32 n, n u32 keys, n u64 material resources. The base box's CustomizationInfo carried the
    string "invisible"; it is dropped.

The glTF (Source2Viewer world.glb) goes in as mesh space after centring like the collision (build_iceworld_collision):
world (gx - cx, -gz - cy, gy - z0) = mesh (gx - cx, gy - z0, gz + cy). Every triangle also gets a back face (CS walls
only have the inner side).
"""
import json, math, os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "..", "..", "analysis"))
import convert_unit as cu
import glb_shapes as gs
import physics_writer as pw

GLB = os.path.join(HERE, "..", "extracted", "glb", "maps", "fy_iceworld", "world.glb")
PIECES = os.path.join(HERE, "..", "extracted", "collision_pieces.json")
MESH_FLAGS = 0x3
# vertex layout of the Firing Range meshes drawn with its custom materials: colour RGBA8, position, normal, uv0..2
COMPONENTS = [(5, 4, 0), (0, 2, 0), (1, 30, 0), (4, 1, 0), (4, 1, 1), (4, 1, 2)]
STRIDE = 44


def map_offset():
    """cx, cy, z0 of build_iceworld_collision (HD2 axes)."""
    pieces = [p for p in json.load(open(PIECES)) if p["group"] == "physics_group_brick"]
    allv = [(v[0], -v[2], v[1]) for p in pieces for v in p["verts"]]
    cx = (min(v[0] for v in allv) + max(v[0] for v in allv)) / 2
    cy = (min(v[1] for v in allv) + max(v[1] for v in allv)) / 2
    return cx, cy, min(v[2] for v in allv)


def octa(n):
    x, y, z = n
    s = abs(x) + abs(y) + abs(z) or 1.0
    x, y, z = x / s, y / s, z / s
    if z < 0:
        x, y = (1 - abs(y)) * (1 if x >= 0 else -1), (1 - abs(x)) * (1 if y >= 0 else -1)
    q = lambda v: max(0, min(1023, round((v * 0.5 + 0.5) * 1023)))
    return q(x) | q(y) << 10 | 511 << 20


def read_glb():
    js, bin_ = gs.load(GLB)
    found = []
    for sc in js["scenes"]:
        for r in sc.get("nodes", []):
            gs.walk(js, r, lambda p: p, found)
    names = [m.get("name", f"mat{i}") for i, m in enumerate(js["materials"])]
    cx, cy, z0 = map_offset()
    groups = {}                                   # material name -> (verts, indices)
    for _, mi, xf in found:
        for prim in js["meshes"][mi]["primitives"]:
            pos = gs.accessor(js, bin_, prim["attributes"]["POSITION"])
            nrm = gs.accessor(js, bin_, prim["attributes"]["NORMAL"])
            uv = gs.accessor(js, bin_, prim["attributes"]["TEXCOORD_0"])
            idx = [i[0] for i in gs.accessor(js, bin_, prim["indices"])]
            name = names[prim["material"]] if prim.get("material") is not None else "default"
            verts, out = groups.setdefault(name, ([], []))
            remap = {}
            for i in idx:
                if i not in remap:
                    p = xf(list(pos[i]))
                    q = xf([pos[i][k] + nrm[i][k] for k in range(3)])
                    n = [q[k] - p[k] for k in range(3)]
                    l = math.sqrt(sum(c * c for c in n)) or 1.0
                    remap[i] = len(verts)
                    verts.append(((p[0] - cx, p[1] - z0, p[2] + cy), tuple(c / l for c in n), uv[i]))
                out.append(remap[i])
    return groups


def build(base, materials, default_material):
    """base: the base unit's main bytes. materials: {cs material name: hd2 material hash (int)}; others get
    default_material. Returns (unit main, gpu)."""
    groups = read_glb()
    h = cu.read_header(base)
    vb, ib, recs, mat_keys, mat_res = bytearray(), bytearray(), [], [], []
    lo, hi, rad = [1e9] * 3, [-1e9] * 3, 0.0
    for gi, (name, (verts, idx)) in enumerate(sorted(groups.items())):
        v0, i0 = len(vb) // STRIDE, len(ib) // 2
        for side in (1, -1):                      # front faces, then back faces
            for p, n, t in verts:
                nn = tuple(side * c for c in n)
                vb += struct.pack("<4B3fI6f", 255, 255, 255, 255, *p, octa(nn), t[0], t[1], t[0], t[1], t[0], t[1])
                for k in range(3):
                    lo[k] = min(lo[k], p[k]); hi[k] = max(hi[k], p[k])
                rad = max(rad, math.sqrt(sum(c * c for c in p)))
        nv = 2 * len(verts)
        tris = [idx[j:j + 3] for j in range(0, len(idx), 3)]
        for a, b, c in tris:
            ib += struct.pack("<3H", a, b, c)
        for a, b, c in tris:
            o = len(verts)
            ib += struct.pack("<3H", a + o, c + o, b + o)
        recs.append((gi, v0, nv, i0, len(ib) // 2 - i0))
        key = pw.thin("iceworld_material/" + name)
        mat_keys.append(key)
        mat_res.append(materials.get(name, default_material))
        print(f"  group {gi} {name}: {nv} verts, {len(tris) * 2} tris -> material {mat_res[-1]:016x}")
    if max(nv for _, _, nv, _, _ in recs) > 65536:
        raise ValueError("too many vertices in a group for u16 indices")
    return write_unit(base, bytes(vb), bytes(ib), recs, mat_keys, mat_res, lo, hi, rad)


def write_unit(base, vb, ib, groups, mat_keys, mat_res, lo, hi, rad):
    """The base unit with one mesh: vb (STRIDE-byte vertices), ib (u16, group-relative), groups = [(material
    index, vertex start, vertex count, index start, index count)], the mesh's materials (keys) and the unit's
    Materials section (keys -> material resources)."""
    h = cu.read_header(base)
    nverts, nidx = len(vb) // STRIDE, len(ib) // 2
    ib_off = (len(vb) + 15) // 16 * 16
    gpu = vb + b"\0" * (ib_off - len(vb)) + ib
    gpu += b"\0" * (-len(gpu) % 16)

    # StreamInfo: counts and buffer ranges
    s0 = h["StreamInfo"]
    si = bytearray(base[s0:cu.section_end(h, len(base), "StreamInfo")])
    struct.pack_into("<I", si, 0x170, nverts)
    struct.pack_into("<I", si, 0x174, STRIDE)
    si[0x18:0x18 + 320] = bytes(320)
    for c, (typ, fmt, idx) in enumerate(COMPONENTS):
        struct.pack_into("<III", si, 0x18 + 20 * c, typ, fmt, idx)
    struct.pack_into("<Q", si, 0x18 + 320, len(COMPONENTS))
    struct.pack_into("<II", si, 0x198, nidx, 0)
    struct.pack_into("<4I", si, 0x1b0, 0, len(vb), ib_off, len(ib))

    # MeshInfo: one mesh, its material list, n groups
    m0 = h["MeshInfo"]
    mi = bytearray(base[m0:cu.section_end(h, len(base), "MeshInfo")])
    rec = 0x0c
    struct.pack_into("<6f", mi, rec + 0x08, *lo, *hi)
    struct.pack_into("<fI", mi, rec + 0x20, rad, MESH_FLAGS)
    nm, ng = len(mat_keys), len(groups)
    body = bytearray(mi[rec:rec + 0x80])
    struct.pack_into("<II", body, 0x68, nm, 0x80)
    struct.pack_into("<II", body, 0x78, ng, 0x80 + 4 * nm)
    body += struct.pack(f"<{nm}I", *mat_keys)
    for r in groups:
        body += struct.pack("<6I", *r, 0)
    mi = bytes(mi[:rec]) + bytes(body)

    ma = struct.pack("<I", nm) + struct.pack(f"<{nm}I", *mat_keys) + struct.pack(f"<{nm}Q", *mat_res)
    unit = replace_sections(base, {"StreamInfo": bytes(si), "MeshInfo": mi, "Materials": ma, "CustomizationInfo": None})
    print(f"  mesh: {nverts} verts, {nidx // 3} tris, bounds {[round(float(x), 1) for x in lo]} .. {[round(float(x), 1) for x in hi]}")
    return unit, gpu


def replace_sections(u, new):
    """Rebuild a unit with some sections replaced (bytes) or dropped (None), every section 16-aligned, header
    offsets updated."""
    h = cu.read_header(u)
    secs = sorted((v, n) for n, v in h.items() if n in cu.OFFSET_FIELDS and v)
    out = bytearray(u[:secs[0][0]])
    at = {}
    for i, (off, name) in enumerate(secs):
        end = secs[i + 1][0] if i + 1 < len(secs) else len(u)
        piece = new.get(name, u[off:end]) if name in new else u[off:end]
        if piece is None:
            at[name] = 0
            continue
        out += b"\0" * (-len(out) % 16)
        at[name] = len(out)
        out += piece
    out += b"\0" * (-len(out) % 16)
    for name, v in at.items():
        o, fmt = cu.FIELD_AT[name]
        struct.pack_into("<" + fmt, out, o, v)
    return bytes(out)


if __name__ == "__main__":
    sys.path.insert(0, os.path.join(HERE, "..", "..", "analysis"))
    base = open(os.path.join(HERE, "..", "samples", "5ae9a9da3521e252.unit"), "rb").read()
    u, g = build(base, {}, 0x58310E307E9FCDCC)
    print(len(base), "->", len(u), "gpu", len(g))
