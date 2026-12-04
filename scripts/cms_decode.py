"""Decode a hknpCompressedMeshShape TAG0 (HELLDIVERS 2, Havok 2019.01) into plain Python data, to learn the format.

  d = decode(tag_bytes)   d["tris"]: [(a, b, c)] points, d["sections"], d["simd"], ...
"""
import struct, sys, os
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import havok_tag as ht


def items_by_type(t):
    return {k: it for k, it in enumerate(t.items) if it.type}


def arr(t, v):
    """('arr', item) -> list of values ([] for item 0)."""
    return t.value(v[1]) if v[1] else []


def shared_vertex(q, dmin, dmax):
    x, y, z = q & 0x1FFFFF, (q >> 21) & 0x1FFFFF, q >> 42
    return (dmin[0] + x * (dmax[0] - dmin[0]) / 0x1FFFFF,
            dmin[1] + y * (dmax[1] - dmin[1]) / 0x1FFFFF,
            dmin[2] + z * (dmax[2] - dmin[2]) / 0x3FFFFF)


def packed_vertex(q, parms):
    x, y, z = q & 0x7FF, (q >> 11) & 0x7FF, q >> 22
    return (parms[0] + x * parms[3], parms[1] + y * parms[4], parms[2] + z * parms[5])


def decode(tag):
    t = ht.Tagfile(tag)
    shape = t.value(1)[0]
    data = t.value(shape["data"][1])[0]
    mt = data["meshTree"]
    dmin, dmax = mt["domain"]["min"], mt["domain"]["max"]
    sections = arr(t, mt["sections"])
    prims = arr(t, mt["primitives"])
    svi = arr(t, mt["sharedVerticesIndex"])
    packed = arr(t, mt["packedVertices"])
    shared = arr(t, mt["sharedVertices"])
    runs = arr(t, mt["primitiveDataRuns"])
    tris, quads, per_section = [], 0, []
    for si, s in enumerate(sections):
        verts = []
        for k in range(s["numPackedVertices"]):
            verts.append(packed_vertex(packed[s["firstPackedVertexIndex"] + k], s["codecParms"]))
        ns = 0
        out = []
        for p in range(s["numPrimitives"]):
            idx = prims[s["firstPrimitiveIndex"] + p]["indices"]
            ns = max(ns, max(idx) + 1 - s["numPackedVertices"])
            out.append(idx)
        for k in range(max(0, ns)):
            verts.append(shared_vertex(shared[svi[s["firstSharedVertexIndex"] + k]], dmin, dmax))
        ptris = []
        for idx in out:
            a, b, c, d = (verts[i] for i in idx)
            ptris.append((a, b, c))
            if idx[2] != idx[3]:
                ptris.append((a, c, d)); quads += 1
        tris += ptris
        per_section.append(dict(verts=verts, prims=out, tris=ptris, nshared=ns))
    return dict(t=t, shape=shape, data=data, mt=mt, sections=sections, prims=prims, svi=svi, packed=packed,
                shared=shared, runs=runs, tris=tris, quads=quads, per_section=per_section,
                nodes5=arr(t, mt["nodes"]), simd=arr(t, data["simdTree"]["nodes"]))


def tag_of(physics_bytes, k=0):
    i = -1
    for _ in range(k + 1):
        i = physics_bytes.find(b"TAG0", i + 1)
    s = i - 4
    return physics_bytes[s:s + (struct.unpack_from(">I", physics_bytes, s)[0] & 0x3FFFFFFF)]


if __name__ == "__main__":
    b = open(sys.argv[1], "rb").read()
    d = decode(tag_of(b))
    import numpy as np
    P = np.array(d["tris"]).reshape(-1, 3)
    print(len(d["sections"]), "sections", len(d["prims"]), "prims", d["quads"], "quads", len(d["tris"]), "tris")
    print("bounds", P.min(0).round(3), P.max(0).round(3), "domain", d["mt"]["domain"])
    for si, (s, ps) in enumerate(zip(d["sections"], d["per_section"])):
        V = np.array(ps["verts"])
        lo, hi = np.array(s["domain"]["min"][:3]), np.array(s["domain"]["max"][:3])
        inside = bool(((V >= lo - 1e-3) & (V <= hi + 1e-3)).all())
        if si < 4 or not inside:
            print(si, {k: s[k] for k in s if k not in ("nodes", "domain", "codecParms")}, "inside", inside,
                  "nodes", s["nodes"][1] and len(d["t"].value(s["nodes"][1])))
