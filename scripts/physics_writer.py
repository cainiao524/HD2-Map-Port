"""Write HELLDIVERS 2 physics resources made of static convex actors.

  res = build_physics(name, shapes)       shapes: [Shape(points, material="concrete", filter=..., name=...)]
                                          returns the physics resource bytes (Stingray wrapper + one TAG0 each)

Each shape becomes one actor (template "static") holding one hknpConvexShape, the layout the game uses for most
props (AR count = SH count, kind word 4). Vertices are written where they are (the actor matrix is identity), and the
hull keeps its exact geometry with the game's usual convex radius of 0.015 m (game boxes keep their vertices on the
outer extents too, see survey_boxes.py).

The Havok part reuses the TYPE section of a game convex shape (5d0ada6adbd9b025, actor 0) byte for byte and writes
DATA, ITEM and PTCH anew in the same item order:
  1 hknpConvexShape   2 hkRefCountedProperties   3 vertices hkFloat3   4 planes hkVector4   5 faces
  6 indices hkUint8   7 faceLinks Edge   8 vertexEdges Edge   9 hkRefCountedProperties::Entry   10 mass properties
"""
import math, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "analysis"))
import havok_tag as hk
import convex_hull as ch
import hd2data as hd

TEMPLATE = os.path.join(HERE, "..", "samples", "5d0ada6adbd9b025.physics")

STATIC = 0x072CE5BA          # murmur64("static") >> 32: actor template
KIND_CONVEX = 4              # shape kind word (0 sphere, 1 box, 2 capsule, 3 mesh, 4 convex)
KIND_MESH = 3
FILTER_STATIC = 0xF786F2A5   # the collision filter most static props use (oil pump, cover walls, statues); name unknown
CONVEX_RADIUS = 0.015
DENSITY = 1000.0             # the game's mass = 1000 x volume


def thin(name):
    return hd.murmur64(name.encode()) >> 32


def name_hash(name):
    return hd.murmur64(name.encode())


# ---------------------------------------------------------------------------------------------------------------- #
# packed values

def half16(x):
    """hkHalf16: the top 16 bits of the float."""
    return struct.unpack("<I", struct.pack("<f", x))[0] >> 16


def packed_vector3(v):
    """hkPackedVector3: three int16 mantissas and the top 16 bits of a float scale; component = (m << 16) * scale."""
    m = max(abs(c) for c in v)
    if m == 0:
        return [0, 0, 0, 0]
    # scale so that the largest component uses ~15 bits: m / (scale * 65536) <= 32767
    e = math.ceil(math.log2(m / (32767.0 * 65536.0)))
    scale = 2.0 ** e
    sbits = struct.unpack("<I", struct.pack("<f", scale))[0]
    assert sbits & 0xFFFF == 0
    out = [max(-32768, min(32767, round(c / (scale * 65536.0)))) for c in v]
    return out + [sbits >> 16]


IDENTITY_AXES = [-32768, -32768, -32768, -2771]   # majorAxisSpace of the game's axis-aligned box (925b08e8)


# ---------------------------------------------------------------------------------------------------------------- #

class Shape:
    def __init__(self, points, material="concrete", filter_=FILTER_STATIC, name=None):
        self.hull = ch.Hull(points)
        self.material = material
        self.filter = filter_
        self.name = name


class MeshShape:
    """A triangle mesh (hknpCompressedMeshShape, kind 3): tris = float array (n, 3, 3)."""
    def __init__(self, tris, material="default", filter_=FILTER_STATIC, name=None):
        import numpy as np
        self.tris = np.asarray(tris, dtype=np.float64)
        self.material = material
        self.filter = filter_
        self.name = name

    @property
    def points(self):
        return self.tris.reshape(-1, 3)


def _template():
    b = open(TEMPLATE, "rb").read()
    j = b.find(b"TAG0") - 4
    sz = struct.unpack_from(">I", b, j)[0] & 0x3FFFFFFF
    return hk.Tagfile(b[j:j + sz])


def write_convex_tag(hull, user_data):
    t = _template()
    T = {it_i: it.type for it_i, it in enumerate(t.items)}
    root_type = t.items[1].type
    vol, com, ipd = hull.mass_properties()
    mass = vol * DENSITY

    data = bytearray()

    def place(blob):
        while len(data) % 16:
            data.append(0)
        off = len(data)
        data.extend(blob)
        return off

    nv, nf, ni = len(hull.verts), len(hull.faces), len(hull.indices)
    # 1 root: hknpConvexShape (0x70)
    root = bytearray(0x70)
    struct.pack_into("<HBBB", root, 0x18, 0x143, 0, 0, 2)        # flags, type, numShapeKeyBits, dispatchType
    struct.pack_into("<f", root, 0x20, CONVEX_RADIUS)
    struct.pack_into("<Q", root, 0x28, user_data)
    struct.pack_into("<Q", root, 0x30, 2)                       # properties -> item 2
    ext = [max(v[k] for v in hull.verts) - min(v[k] for v in hull.verts) for k in range(3)]
    struct.pack_into("<H", root, 0x38, half16(min(0.1, max(0.005, 0.25 * min(ext)))))
    for k, item in enumerate((3, 4, 5, 6, 7, 8)):
        struct.pack_into("<II", root, 0x3C + 8 * k, item, 0)
    o_root = place(root)
    o_verts = place(b"".join(struct.pack("<3f", *v) for v in hull.verts))
    o_planes = place(b"".join(struct.pack("<4f", *p) for p in hull.planes))
    faces, first = [], 0
    for f, a in zip(hull.faces, hull.min_half_angle):
        faces.append(struct.pack("<HBB", first, len(f), a)); first += len(f)
    o_faces = place(b"".join(faces))
    o_idx = place(bytes(hull.indices))
    o_links = place(b"".join(struct.pack("<HBB", f, e, 0) for f, e in hull.face_links))
    o_vedges = place(b"".join(struct.pack("<HBB", f, e, 0) for f, e in hull.vertex_edges))
    props = bytearray(0x28); struct.pack_into("<Q", props, 0x18, 9)
    o_props = place(props)
    entry = bytearray(0x10); struct.pack_into("<QH", entry, 0, 10, 0xF100)
    o_entry = place(entry)
    mp = bytearray(0x38)
    cmp_ = packed_vector3(com) + packed_vector3([x * mass for x in ipd]) + IDENTITY_AXES
    struct.pack_into("<12h", mp, 0x18, *[x - 65536 if x > 32767 else x for x in cmp_])
    struct.pack_into("<ff", mp, 0x30, mass, vol)
    o_mass = place(mp)
    while len(data) % 16:
        data.append(0)

    counts = {1: 1, 2: 1, 3: nv, 4: nf, 5: nf, 6: ni, 7: ni, 8: nv, 9: 1, 10: 1}
    offs = {1: o_root, 2: o_props, 3: o_verts, 4: o_planes, 5: o_faces, 6: o_idx, 7: o_links, 8: o_vedges,
            9: o_entry, 10: o_mass}
    assert [it.type.name if it.type else None for it in t.items] == [None, "hknpConvexShape", "hkRefCountedProperties",
        "hkFloat3", "hkVector4", "hknpConvexHull::Face", "hkUint8", "hknpConvexHull::Edge", "hknpConvexHull::Edge",
        "hkRefCountedProperties::Entry", "hknpShapeMassProperties"], "template item layout changed"
    for k in range(1, 11):
        t.items[k].offset, t.items[k].count = offs[k], counts[k]
    # patches: same types, offsets moved to the new places
    new_patches = []
    for ty, old in t.patches:
        if ty.name == "hkArray":
            new_patches.append((ty, [o_props + 0x18]))
        elif ty.name == "hkRefPtr" and old == [0x30]:
            new_patches.append((ty, [o_root + 0x30]))
        elif ty.name == "hkRefPtr":
            new_patches.append((ty, [o_entry]))
        else:
            new_patches.append((ty, old))          # hull rel arrays sit in the root at fixed offsets
    t.patches = new_patches
    t.data = data
    return t.to_bytes(), (vol, mass, com)


# ---------------------------------------------------------------------------------------------------------------- #
# Stingray wrapper

def _pad16(b):
    return b + b"\0" * (-len(b) % 16)


def original_actor_blocks(b):
    """The actor blocks (record + SH + TAG0 + padding) of an existing physics resource, as raw bytes."""
    ar, cnt = 0x60, struct.unpack_from("<I", b, 0x64)[0]
    starts = [ar + struct.unpack_from("<I", b, 0x68 + 4 * k)[0] for k in range(cnt)]
    mr_at = struct.unpack_from("<I", b, 0x50)[0]
    ends = starts[1:] + [mr_at]
    return [b[s:e] for s, e in zip(starts, ends)]


def build_physics(resource_name, shapes, node=None, keep_from=None, actor_names=None, actor_flags=1, kind_bits=0):
    """node: the unit node every new actor hangs on (default: each actor's own name hash, for a new unit).
    actor_names: the actor name (record +0) of each new actor, in place of its own name hash (a unit builds only
    actors whose names it lists: give names of the unit's nodes).
    actor_flags: actor record +0x0C (1 as the Firing Range mod writes it; the game's static buildings 0x31 or 0x11).
    kind_bits: high bits of the shape kind word (the game's buildings: 0x1900 with actor flags 0x31, 0x1000 with 0x11).
    keep_from: an existing physics resource (bytes) whose header and actors are kept; the new actors are appended
    and the resource keeps that resource's name hash."""
    full = name_hash(resource_name) if keep_from is None else struct.unpack_from("<Q", keep_from, 8)[0]
    user_data = (full >> 32) << 32
    actors = [] if keep_from is None else original_actor_blocks(keep_from)
    for k, s in enumerate(shapes):
        nm = s.name or f"{resource_name}#{k}"
        name = thin(nm)
        node_k = name if node is None else node
        if actor_names is not None:
            name = actor_names[k]
        if isinstance(s, MeshShape):
            import cms
            tag, _ = cms.mesh_tag(s.tris, user_data)
            kind = KIND_MESH
        else:
            tag, _ = write_convex_tag(s.hull, user_data)
            kind = KIND_CONVEX
        sh = bytearray(b"SH  " + struct.pack("<III", 0, 0x20, len(tag)))
        sh += struct.pack("<QII", name_hash(nm + "/shape"), kind, 0)
        sh = bytes(sh[:0x20].ljust(0x20, b"\0")) + tag
        rec = bytearray(0xD0)
        struct.pack_into("<IIII", rec, 0, name, STATIC, node_k, actor_flags)
        rec[0x14:0x30] = b"\xff" * 0x1C
        struct.pack_into("<II", rec, 0x38, 1, 0x40)
        mat = thin(s.material) if isinstance(s.material, str) else s.material
        flt = thin(s.filter) if isinstance(s.filter, str) else s.filter
        struct.pack_into("<IIII", rec, 0x40, kind | kind_bits, mat, flt, thin(nm + "/shape"))
        struct.pack_into("<16f", rec, 0x50, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)
        struct.pack_into("<II", rec, 0xC8, len(sh), 0x90)
        actors.append(_pad16(bytes(rec) + sh))
    n = len(actors)
    ar_head = _pad16(b"AR  " + struct.pack("<I", n) + b"\0" * (4 * n))
    rel, offs = len(ar_head), []
    for a in actors:
        offs.append(rel); rel += len(a)
    ar = bytearray(ar_head)
    struct.pack_into(f"<{n}I", ar, 8, *offs)
    ar = bytes(ar) + b"".join(actors)
    ar_at = 0x60
    mr_at = ar_at + len(ar)
    vr_at = mr_at + 0x10
    if keep_from is not None:
        head = bytearray(keep_from[:0x60])
    else:
        head = bytearray(0x60)
        struct.pack_into("<QQ", head, 0, hk.PHYSICS_MAGIC, full)
        tail_name = resource_name.encode()[-23:]
        head[0x20:0x20 + len(tail_name)] = tail_name
        struct.pack_into("<QQ", head, 0x38, full, full)
        head[0x48:0x4C] = b"PR  "
    struct.pack_into("<III", head, 0x4C, ar_at, mr_at, vr_at)
    body = bytes(head) + ar + b"MR  " + b"\0" * 12 + b"VR  " + b"\0" * 8
    out = bytearray(body)
    struct.pack_into("<I", out, 0x10, len(out))
    return bytes(out)


if __name__ == "__main__":
    # smoke test: a 4 x 2 x 1 m box and a slanted wedge, parsed back
    box = Shape([(x, y, z) for x in (-2, 2) for y in (0, 2) for z in (-0.5, 0.5)], name="test/box")
    wedge = Shape([(0, 0, 0), (3, 0, 0), (0, 0, 2), (3, 0, 2), (0, 1.5, 0), (3, 1.5, 0)], material="stone", name="test/wedge")
    res = build_physics("content/iceworld/test_collision", [box, wedge])
    print("bytes", len(res))
    r = hk.PhysicsResource(res)
    i = 0
    while (j := res.find(b"TAG0", i)) >= 0:
        st = j - 4; sz = struct.unpack_from(">I", res, st)[0] & 0x3FFFFFFF
        t = hk.Tagfile(res[st:st + sz])
        v = t.value(1)[0]
        print(" shape", t.items[3].count, "verts", t.items[5].count, "faces", "radius", round(v["convexRadius"], 4),
              "mass", round(t.value(10)[0]["compressedMassProperties"]["mass"], 2), "rt", t.to_bytes() == res[st:st + sz])
        i = st + sz
