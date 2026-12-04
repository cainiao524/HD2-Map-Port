"""Write a hknpCompressedMeshShape (Havok 2019.01, HELLDIVERS 2): exact triangle-mesh collision.

  tag = mesh_tag(tris, user_data)       tris: float array (n, 3, 3), stamp/unit coordinates; returns TAG0 bytes

The layout follows the game's own single-mesh terrain actors (template 7d0c4ee7abd87998: one static actor, kind 3,
filter a0d00a12, material default). Format, as decoded from it (cms_decode.py checks every rule below on game data):
  mesh tree      domain (AABB of all vertices); sections (<= 127 primitives, <= 255 vertices each) under a binary
                 AABB tree of 5-byte nodes; each section holds its own binary tree of 4-byte nodes over its primitives
  node AABB      relative to the parent's decoded box: per axis one byte, high nibble h, low nibble l;
                 min = pmin + h*h/226 * extent, max = pmax - l*l/226 * extent (root node: 0, the domain itself)
  node order     depth first; an internal node stores the number of leaves in its left subtree n, so its right child
                 sits at index + 2n. 5-byte: hiData bit 7 = internal, value = (hiData & 0x7f) << 8 | loData (a leaf:
                 the section). 4-byte: data = n << 1 | 1 (internal) or primitive << 1 (leaf)
  vertices       packed: u32, x 11 / y 11 / z 10 bits, v = codecParms[0:3] + q * codecParms[3:6] (per section);
                 shared: u64, x 21 / y 21 / z 22 bits over the mesh domain, reached through sharedVerticesIndex (u16)
  primitive      4 u8 indices into the section's vertices (packed first, then its shared ones); a triangle repeats
                 the third index (a b c c), a quad is a b c d (triangles a b c, a c d)
  shape key      section << 8 | primitive << 1 | triangle of the quad
  SIMD tree      4-wide nodes (SoA lx hx ly hy lz hz, data[4]); node 0 an empty dummy, node 1 the root; an inner
                 node's data = child node indices (0 = empty slot), a leaf node's = primitive shape keys (0xffffffff
                 empty); empty slots have an inverted FLT_MAX box
  connectivity, triangleIsInterior: left empty / zero (the game's own mesh shapes have connectivity empty too)
All triangles are written as triangles (no quads), with packed vertices (shared ones where a section is too large for
1 mm with 11 bits, i.e. where its packed step would be over MAX_STEP).
"""
import math, os, struct, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import havok_tag as hk
import physics_writer as pw

TEMPLATE = os.path.join(HERE, "..", "samples", "7d0c4ee7abd87998.physics")
FLT_MAX = 3.402820018375656e+38
SEC_PRIMS = 127
SEC_VERTS = 255
MAX_STEP = 0.004          # packed vertex step (m) above which a section uses shared vertices
MAX_SHARED = 65535
MARGIN = 1e-4             # node boxes reach this much past what they hold


def _template():
    b = open(TEMPLATE, "rb").read()
    j = b.find(b"TAG0") - 4
    return hk.Tagfile(b[j:j + (struct.unpack_from(">I", b, j)[0] & 0x3FFFFFFF)])


# ---------------------------------------------------------------------------------------------------------------- #
# compressed AABB nodes

def _nib_lo(p, c, e):
    """largest h in 0..15 with p + h*h/226*e <= c."""
    if e <= 0:
        return 0
    h = 0
    while h < 15 and p + (h + 1) * (h + 1) / 226.0 * e <= c:
        h += 1
    return h


def _nib_hi(p, c, e):
    """largest l in 0..15 with p - l*l/226*e >= c."""
    if e <= 0:
        return 0
    l = 0
    while l < 15 and p - (l + 1) * (l + 1) / 226.0 * e >= c:
        l += 1
    return l


def _encode_child(plo, phi, lo, hi):
    """xyz bytes for box (lo, hi) inside (plo, phi), and the decoded box (conservative)."""
    xyz, dlo, dhi = [], [0.0] * 3, [0.0] * 3
    for a in range(3):
        e = phi[a] - plo[a]
        h = _nib_lo(plo[a], lo[a] - MARGIN, e)      # a margin for the game's float32 decoding
        l = _nib_hi(phi[a], hi[a] + MARGIN, e)
        dlo[a] = plo[a] + h * h / 226.0 * e
        dhi[a] = phi[a] - l * l / 226.0 * e
        xyz.append((h << 4) | l)
    return xyz, dlo, dhi


def _build_binary(boxes, ids):
    """Top-down median-split binary tree: ('leaf', id) or ('node', left, right, nleaves_left); boxes: id -> (lo, hi)."""
    if len(ids) == 1:
        return ("leaf", ids[0])
    c = np.array([(np.array(boxes[i][0]) + np.array(boxes[i][1])) / 2 for i in ids])
    ax = int(np.argmax(c.max(0) - c.min(0)))
    order = [ids[k] for k in np.argsort(c[:, ax], kind="stable")]
    m = len(order) // 2
    return ("node", _build_binary(boxes, order[:m]), _build_binary(boxes, order[m:]), m)


def _tree_box(tree, boxes):
    if tree[0] == "leaf":
        return boxes[tree[1]]
    a, b = _tree_box(tree[1], boxes), _tree_box(tree[2], boxes)
    return [min(a[0][k], b[0][k]) for k in range(3)], [max(a[1][k], b[1][k]) for k in range(3)]


def _emit(tree, boxes, plo, phi, out, root=False):
    """Depth-first nodes: out += [(xyz, kind, value)], kind 'leaf' value = id, 'node' value = left leaf count."""
    lo, hi = _tree_box(tree, boxes)
    if root:
        xyz, dlo, dhi = [0, 0, 0], plo, phi
    else:
        xyz, dlo, dhi = _encode_child(plo, phi, lo, hi)
    if tree[0] == "leaf":
        out.append((xyz, "leaf", tree[1]))
        return
    out.append((xyz, "node", tree[3]))
    _emit(tree[1], boxes, dlo, dhi, out)
    _emit(tree[2], boxes, dlo, dhi, out)


# ---------------------------------------------------------------------------------------------------------------- #

def _sections(tris):
    """Split triangles (n, 3, 3) into spatially compact groups of <= SEC_PRIMS triangles and <= SEC_VERTS vertices."""
    cen = tris.mean(axis=1)
    out = []

    def split(ix):
        pts = tris[ix].reshape(-1, 3)
        nv = len(np.unique(np.round(pts, 6), axis=0))
        if len(ix) <= SEC_PRIMS and nv <= SEC_VERTS:
            out.append(ix); return
        c = cen[ix]
        ax = int(np.argmax(c.max(0) - c.min(0)))
        o = ix[np.argsort(c[:, ax], kind="stable")]
        m = len(o) // 2
        split(o[:m]); split(o[m:])
    split(np.arange(len(tris)))
    return out


def mesh_tag(tris, user_data, convex_radius=0.0):
    tris = np.asarray(tris, dtype=np.float64)
    t = _template()
    # type indices of the template's items and patched fields
    ty = {it.type.name: it.type for it in t.items if it.type}
    aabb4_t = t.items[15].type
    patch_t = {}
    for p_ty, offs in t.patches:
        for o in offs:
            patch_t[o] = p_ty
    P_DATA, P_WORDS, P_PROPS, P_ENTRIES = patch_t[64], patch_t[72], patch_t[48], patch_t[824]
    P_SIMD, P_PACKED, P_SHARED, P_RUNS = patch_t[1056], patch_t[1008], patch_t[1024], patch_t[1040]
    P_SECTIONS, P_PRIMS, P_SVI, P_NODES5, P_SECNODES = patch_t[960], patch_t[976], patch_t[992], patch_t[896], patch_t[1344]
    P_OBJECT = patch_t[848]
    tmpl = bytes(t.data)

    dmin = tris.reshape(-1, 3).min(0); dmax = tris.reshape(-1, 3).max(0)
    dext = np.maximum(dmax - dmin, 1e-6)
    groups = _sections(tris)
    assert len(groups) <= 255 * 128, "too many sections"

    shared_keys, shared_vals = {}, []
    packed_all, svi_all, prims_all, sec_recs = [], [], [], []
    sec_boxes = {}
    sec_trees = []
    for si, ix in enumerate(groups):
        st = tris[ix]
        pts = st.reshape(-1, 3)
        lo, hi = pts.min(0), pts.max(0)
        bits = np.array([2047.0, 2047.0, 1023.0])
        step = (hi - lo) / bits
        use_shared = bool((step > MAX_STEP).any())
        keys = np.round(pts, 6)
        uniq, inv = np.unique(keys, axis=0, return_inverse=True)
        inv = inv.reshape(-1)
        if not use_shared:
            sc = np.where(step > 0, step, 1.0)
            q = np.clip(np.round((uniq - lo) / sc), 0, bits).astype(np.int64)
            dec = lo + q * sc
            packed = [int(a) | (int(b) << 11) | (int(c) << 22) for a, b, c in q]
            first_packed = len(packed_all); packed_all += packed
            first_shared = len(svi_all)
            parms = [float(lo[0]), float(lo[1]), float(lo[2]), float(sc[0]), float(sc[1]), float(sc[2])]
            nump = len(packed)
        else:
            q = np.clip(np.round((uniq - dmin) / dext * np.array([0x1FFFFF, 0x1FFFFF, 0x3FFFFF])), 0,
                        np.array([0x1FFFFF, 0x1FFFFF, 0x3FFFFF])).astype(np.int64)
            dec = dmin + q * dext / np.array([0x1FFFFF, 0x1FFFFF, 0x3FFFFF])
            first_packed = len(packed_all)
            first_shared = len(svi_all)
            for a, b, c in q:
                k = int(a) | (int(b) << 21) | (int(c) << 42)
                if k not in shared_keys:
                    shared_keys[k] = len(shared_vals); shared_vals.append(k)
                svi_all.append(shared_keys[k])
            parms = [FLT_MAX, FLT_MAX, FLT_MAX, -math.inf, -math.inf, -math.inf]
            nump = 0
        tri_idx = inv.reshape(-1, 3)
        # drop triangles that collapse after quantising
        ok = (tri_idx[:, 0] != tri_idx[:, 1]) & (tri_idx[:, 1] != tri_idx[:, 2]) & (tri_idx[:, 0] != tri_idx[:, 2])
        tri_idx = tri_idx[ok]
        if len(tri_idx) == 0:
            tri_idx = inv.reshape(-1, 3)[:1]
        first_prim = len(prims_all)
        for a, b, c in tri_idx:
            prims_all.append((int(a), int(b), int(c), int(c)))
        slo, shi = dec.min(0), dec.max(0)
        # the section's own tree over its primitives
        pboxes = {k: (dec[tri_idx[k]].min(0).tolist(), dec[tri_idx[k]].max(0).tolist()) for k in range(len(tri_idx))}
        tree = _build_binary(pboxes, list(range(len(tri_idx))))
        nodes = []
        _emit(tree, pboxes, slo.tolist(), shi.tolist(), nodes, root=True)
        sec_trees.append((nodes, pboxes))
        sec_boxes[si] = (slo.tolist(), shi.tolist())
        sec_recs.append(dict(lo=slo, hi=shi, parms=parms, first_packed=first_packed, first_shared=first_shared,
                             first_prim=first_prim, nump=nump, nprim=len(tri_idx), first_run=si))
    assert len(shared_vals) <= MAX_SHARED, f"{len(shared_vals)} shared vertices (max {MAX_SHARED}): split the mesh"
    # the mesh domain = bounding box of every decoded vertex
    mlo = np.min([s["lo"] for s in sec_recs], axis=0); mhi = np.max([s["hi"] for s in sec_recs], axis=0)
    # top tree over sections
    top = _build_binary(sec_boxes, list(range(len(sec_recs))))
    nodes5 = []
    _emit(top, sec_boxes, mlo.tolist(), mhi.tolist(), nodes5, root=True)
    leaf_index = {}
    for k, (_, kind, v) in enumerate(nodes5):
        if kind == "leaf":
            leaf_index[v] = k
    # shape keys
    keys = []
    for si, s in enumerate(sec_recs):
        for p in range(s["nprim"]):
            keys.append(((si << 8) | (p << 1), si, p))
    max_key = max(k for k, _, _ in keys)
    bits_per_key = max(1, max_key.bit_length())
    num_bits = max_key + 1

    # SIMD tree over primitives (4-wide)
    pbox_all = {}
    for si, (nodes, pboxes) in enumerate(sec_trees):
        for p, b in pboxes.items():
            pbox_all[(si << 8) | (p << 1)] = b
    simd = [None]   # node 0: dummy

    def build4(ids):
        """returns ('leaf', [keys]) packs or node index."""
        if len(ids) <= 4:
            return ("keys", ids)
        c = np.array([(np.array(pbox_all[i][0]) + np.array(pbox_all[i][1])) / 2 for i in ids])
        ax = int(np.argmax(c.max(0) - c.min(0)))
        order = [ids[k] for k in np.argsort(c[:, ax], kind="stable")]
        # full children: chunks of 4^k (k as large as leaves at most 4 of them)
        n = len(order)
        size = 4
        while size * 4 < n:
            size *= 4
        parts = [order[k:k + size] for k in range(0, n, size)]
        return ("node", [build4(p) for p in parts if p])

    def box_of(sub):
        if sub[0] == "keys":
            bs = [pbox_all[k] for k in sub[1]]
        else:
            bs = [box_of(c) for c in sub[1]]
        return [min(b[0][a] for b in bs) for a in range(3)], [max(b[1][a] for b in bs) for a in range(3)]

    def emit4(sub):
        """append nodes for subtree, return node index."""
        me = len(simd); simd.append(None)
        if sub[0] == "keys":
            slots = [(pbox_all[k], k) for k in sub[1]]
            simd[me] = (True, slots)
            return me
        slots = []
        for c in sub[1]:
            if c[0] == "keys" and False:
                pass
            idx = emit4(c)
            slots.append((box_of(c), idx))
        simd[me] = (False, slots)
        return me
    root = build4([k for k, _, _ in keys])
    if root[0] == "keys":
        root = ("node", [root])
    emit4(root)

    # ------------------------------------------------------------------------------------------------------------ #
    data = bytearray()
    items = [None]           # (type, flags, offset, count)
    patches = {}             # patch type -> [offsets]

    def place(blob, typ, count, flags):
        while len(data) % 16:
            data.append(0)
        off = len(data)
        data.extend(blob)
        items.append((typ, flags, off, count))
        return len(items) - 1, off

    def patch(p_ty, off):
        patches.setdefault(p_ty, []).append(off)

    # fixed objects first (their array fields are filled in below, once the item numbers are known)
    i_shape, o_shape = place(tmpl[0:120], ty["hknpCompressedMeshShape"], 1, 16)
    i_props, o_props = place(tmpl[800:848], ty["hkRefCountedProperties"], 1, 16)
    i_data, o_data = place(tmpl[864:864 + 272], ty["hknpCompressedMeshShapeData"], 1, 16)
    words = [0] * ((num_bits + 31) // 32)
    i_words, _ = place(struct.pack(f"<{len(words)}I", *words), t.items[4].type, len(words), 32)
    i_entry, o_entry = place(tmpl[848:864], ty["hkRefCountedProperties::Entry"], 1, 32)
    # mass properties: a solid box over the mesh, as a placeholder (the shape is static)
    vol = float(np.prod(np.maximum(mhi - mlo, 0.01)))
    mp = bytearray(tmpl[134632:134632 + 56])
    com = ((mlo + mhi) / 2).tolist()
    cmp_ = pw.packed_vector3(com) + pw.packed_vector3([vol * 1000.0] * 3) + pw.IDENTITY_AXES
    struct.pack_into("<12h", mp, 0x18, *[x - 65536 if x > 32767 else x for x in cmp_])
    struct.pack_into("<ff", mp, 0x30, vol * 1000.0, vol)
    i_mass, _ = place(bytes(mp), ty["hknpShapeMassProperties"], 1, 16)

    def aabb5(n):
        xyz, kind, v = n
        hi = (0x80 | (v >> 8)) if kind == "node" else (v >> 8)
        return bytes(xyz) + bytes([hi & 0xFF, v & 0xFF])
    i_nodes5, _ = place(b"".join(aabb5(n) for n in nodes5), ty["hkcdCompressedAabbCodecs::Aabb5BytesCodec"],
                        len(nodes5), 32)
    sec_blob = bytearray()
    for si, s in enumerate(sec_recs):
        r = bytearray(96)
        struct.pack_into("<4f", r, 16, *s["lo"].tolist(), 0.0)
        struct.pack_into("<4f", r, 32, *s["hi"].tolist(), 0.0)
        struct.pack_into("<6f", r, 48, *s["parms"])
        struct.pack_into("<IIII", r, 72, s["first_packed"], s["first_shared"], s["first_prim"], s["first_run"])
        struct.pack_into("<BBBBHBB", r, 88, s["nump"], s["nprim"], 1, 0, leaf_index[si], 0, 0)
        sec_blob += r
    i_secs, o_secs = place(bytes(sec_blob), ty["hkcdStaticMeshTree::Section"], len(sec_recs), 32)
    i_prims, _ = place(b"".join(bytes(p) for p in prims_all), ty["hkcdStaticMeshTree::Primitive"], len(prims_all), 32)
    i_svi = i_packed = i_shared = 0
    if svi_all:
        i_svi, _ = place(struct.pack(f"<{len(svi_all)}H", *svi_all), t.items[10].type, len(svi_all), 32)
    if packed_all:
        i_packed, _ = place(struct.pack(f"<{len(packed_all)}I", *packed_all), t.items[11].type, len(packed_all), 32)
    if shared_vals:
        i_shared, _ = place(struct.pack(f"<{len(shared_vals)}Q", *shared_vals), t.items[12].type, len(shared_vals), 32)
    runs = b"".join(struct.pack("<HBB", 0xFFFF, 0, s["nprim"]) for s in sec_recs)
    i_runs, _ = place(runs, ty["hkcdDefaultStaticMeshTree::PrimitiveDataRun"], len(sec_recs), 32)
    sblob = bytearray()
    for k, nd in enumerate(simd):
        r = bytearray(128)
        lo_, hi_ = [[FLT_MAX] * 4 for _ in range(3)], [[-FLT_MAX] * 4 for _ in range(3)]
        dat = [0, 0, 0, 0]
        leaf = False
        if nd is not None:
            leaf, slots = nd
            dat = [0xFFFFFFFF] * 4 if leaf else [0, 0, 0, 0]
            for j, (b, v) in enumerate(slots):
                for a in range(3):
                    lo_[a][j], hi_[a][j] = b[0][a], b[1][a]
                dat[j] = v
        struct.pack_into("<24f", r, 0, *lo_[0], *hi_[0], *lo_[1], *hi_[1], *lo_[2], *hi_[2])
        struct.pack_into("<4I", r, 96, *dat)
        r[112] = 1 if leaf else 0
        sblob += r
    i_simd, _ = place(bytes(sblob), ty["hkcdSimdTree::Node"], len(simd), 32)
    sec_node_items = []
    for nodes, _ in sec_trees:
        blob = b"".join(bytes(xyz) + bytes([(v << 1 | 1) if kind == "node" else (v << 1)]) for xyz, kind, v in nodes)
        sec_node_items.append(place(blob, aabb4_t, len(nodes), 32)[0])
    while len(data) % 16:
        data.append(0)

    # fill in the fixed objects
    sh = bytearray(data[o_shape:o_shape + 120])
    struct.pack_into("<HBBB", sh, 24, 4, 8, bits_per_key, 3)
    struct.pack_into("<f", sh, 32, convex_radius)
    struct.pack_into("<Q", sh, 40, user_data)
    struct.pack_into("<Q", sh, 48, i_props); patch(P_PROPS, o_shape + 48)
    struct.pack_into("<I", sh, 56, 0xFFFFFFFF)
    struct.pack_into("<Q", sh, 64, i_data); patch(P_DATA, o_shape + 64)
    struct.pack_into("<QQ", sh, 72, i_words, 0); patch(P_WORDS, o_shape + 72)
    struct.pack_into("<I", sh, 88, num_bits)
    struct.pack_into("<ii", sh, 96, 0, 0)
    struct.pack_into("<QQ", sh, 104, 0, 0)
    data[o_shape:o_shape + 120] = sh
    pr = bytearray(data[o_props:o_props + 48])
    struct.pack_into("<QQ", pr, 24, i_entry, 0); patch(P_ENTRIES, o_props + 24)
    data[o_props:o_props + 48] = pr
    en = bytearray(data[o_entry:o_entry + 16])
    struct.pack_into("<Q", en, 0, i_mass); patch(P_OBJECT, o_entry)
    data[o_entry:o_entry + 16] = en
    dd = bytearray(272)
    m = 32
    struct.pack_into("<QQ", dd, m + 0, i_nodes5, 0); patch(P_NODES5, o_data + m)
    struct.pack_into("<4f", dd, m + 16, *mlo.tolist(), 0.0)
    struct.pack_into("<4f", dd, m + 32, *mhi.tolist(), 0.0)
    struct.pack_into("<iiIB", dd, m + 48, len(keys), bits_per_key, max_key, 0xFF)
    for off, item, p in ((64, i_secs, P_SECTIONS), (80, i_prims, P_PRIMS), (96, i_svi, P_SVI), (112, i_packed, P_PACKED),
                         (128, i_shared, P_SHARED), (144, i_runs, P_RUNS)):
        struct.pack_into("<QQ", dd, m + off, item, 0)
        if item:
            patch(p, o_data + m + off)
    struct.pack_into("<QQ", dd, 192, i_simd, 0); patch(P_SIMD, o_data + 192)
    dd[208] = 1          # isCompact
    dd[264] = 1          # hasSimdTree
    data[o_data:o_data + 272] = dd
    for si, it in enumerate(sec_node_items):
        o = o_secs + 96 * si
        struct.pack_into("<QQ", data, o, it, 0); patch(P_SECNODES, o)

    # write: items and patches (patch types in the template's order)
    t.data = data
    t.items = [hk.Item(None, 0, 0, 0)] + [hk.Item(a, f, o, c) for a, f, o, c in items[1:]]
    order = [p for p, _ in t.patches]
    t.patches = [(p, sorted(patches[p])) for p in order if p in patches]
    stats = dict(sections=len(sec_recs), prims=len(prims_all), packed=len(packed_all), shared=len(shared_vals),
                 simd=len(simd), keys=len(keys))
    return t.to_bytes(), stats
