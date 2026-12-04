"""List the collision shapes in a glTF binary (Source2Viewer's world_physics.glb): per mesh primitive its vertex
count, triangle count, bounds (in the file's units) and whether it is an axis-aligned box.

  python -I glb_shapes.py <world_physics.glb> [--json out.json]
"""
import json, struct, sys

def load(path):
    b = open(path, "rb").read()
    magic, ver, total = struct.unpack_from("<4sII", b, 0)
    assert magic == b"glTF", magic
    off, js, bin_ = 12, None, None
    while off < total:
        n, kind = struct.unpack_from("<I4s", b, off)
        chunk = b[off + 8: off + 8 + n]
        if kind == b"JSON": js = json.loads(chunk)
        elif kind == b"BIN\0": bin_ = chunk
        off += 8 + n
    return js, bin_

COMP = {5126: ("f", 4), 5125: ("I", 4), 5123: ("H", 2), 5121: ("B", 1)}
NUM = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}

def accessor(js, bin_, i):
    a = js["accessors"][i]; v = js["bufferViews"][a["bufferView"]]
    fmt, size = COMP[a["componentType"]]; k = NUM[a["type"]]
    start = v.get("byteOffset", 0) + a.get("byteOffset", 0); stride = v.get("byteStride", size * k)
    return [struct.unpack_from("<" + fmt * k, bin_, start + j * stride) for j in range(a["count"])]

def quat_mat(q):
    x, y, z, w = q
    return [[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]]

def walk(js, idx, parent, out):
    n = js["nodes"][idx]
    t = n.get("translation", [0, 0, 0]); r = quat_mat(n.get("rotation", [0, 0, 0, 1])); s = n.get("scale", [1, 1, 1])
    def local(p):
        p = [p[0]*s[0], p[1]*s[1], p[2]*s[2]]
        p = [sum(r[i][j]*p[j] for j in range(3)) + t[i] for i in range(3)]
        return parent(p)
    if "matrix" in n:
        m = n["matrix"]
        local = lambda p, m=m: parent([m[i]*p[0] + m[4+i]*p[1] + m[8+i]*p[2] + m[12+i] for i in range(3)])
    if "mesh" in n: out.append((n.get("name", ""), n["mesh"], local))
    for c in n.get("children", []): walk(js, c, local, out)

def shapes(path):
    js, bin_ = load(path)
    found = []
    for sc in js["scenes"]:
        for r in sc.get("nodes", []): walk(js, r, lambda p: p, found)
    res = []
    for name, mi, xf in found:
        mesh = js["meshes"][mi]
        for pi, prim in enumerate(mesh["primitives"]):
            pos = [xf(list(p)) for p in accessor(js, bin_, prim["attributes"]["POSITION"])]
            idx = [i[0] for i in accessor(js, bin_, prim["indices"])] if "indices" in prim else list(range(len(pos)))
            lo = [min(p[k] for p in pos) for k in range(3)]; hi = [max(p[k] for p in pos) for k in range(3)]
            uniq = {tuple(round(c, 3) for c in p) for p in pos}
            box = len(uniq) == 8 and all(any(abs(c - lo[k]) < 1e-2 or abs(c - hi[k]) < 1e-2 for _ in [0]) for p in uniq for k, c in enumerate(p))
            res.append(dict(node=name, mesh=mesh.get("name", ""), prim=pi, material=prim.get("material"), verts=len(uniq),
                            tris=len(idx) // 3, lo=lo, hi=hi, box=box, positions=pos, indices=idx))
    return js, res

if __name__ == "__main__":
    js, res = shapes(sys.argv[1])
    for r in res:
        size = [round(r["hi"][k] - r["lo"][k], 2) for k in range(3)]
        print(f'{r["node"][:40]:40} {r["mesh"][:30]:30} v{r["verts"]:5} t{r["tris"]:5} box={int(r["box"])} size={size} lo={[round(c,1) for c in r["lo"]]}')
    allp = [p for r in res for p in r["positions"]]
    print("total", len(res), "boxes", sum(r["box"] for r in res), "bounds", [round(min(p[k] for p in allp), 1) for k in range(3)], [round(max(p[k] for p in allp), 1) for k in range(3)])
    if "--json" in sys.argv:
        json.dump([{k: v for k, v in r.items()} for r in res], open(sys.argv[sys.argv.index("--json") + 1], "w"))
