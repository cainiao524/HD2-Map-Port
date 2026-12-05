"""numpy glTF reader for big Source2Viewer exports (the fy_iceworld remake has 2.5 M triangles).

  primitives(path) -> [dict(mesh, material, pos (n,3), nrm, uv, idx (m,3))], positions already in world (glTF) space
"""
import json, struct
import numpy as np

COMP = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5121: np.uint8}
NUM = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def load(path):
    b = open(path, "rb").read()
    off, js, bin_ = 12, None, None
    while off < len(b):
        n, kind = struct.unpack_from("<I4s", b, off)
        if kind == b"JSON":
            js = json.loads(b[off + 8:off + 8 + n])
        elif kind == b"BIN\0":
            bin_ = memoryview(b)[off + 8:off + 8 + n]
        off += 8 + n
    return js, bin_


def accessor(js, bin_, i):
    a = js["accessors"][i]
    v = js["bufferViews"][a["bufferView"]]
    dt = np.dtype(COMP[a["componentType"]]); k = NUM[a["type"]]
    start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = v.get("byteStride", dt.itemsize * k)
    if stride == dt.itemsize * k:
        arr = np.frombuffer(bin_, dtype=dt, count=a["count"] * k, offset=start).reshape(a["count"], k)
    else:
        raw = np.frombuffer(bin_, dtype=np.uint8, count=stride * (a["count"] - 1) + dt.itemsize * k, offset=start)
        arr = np.lib.stride_tricks.as_strided(raw, (a["count"], dt.itemsize * k), (stride, 1)).copy().view(dt)
    return arr


def node_matrix(n):
    if "matrix" in n:
        return np.array(n["matrix"], dtype=np.float64).reshape(4, 4).T
    t = n.get("translation", [0, 0, 0]); r = n.get("rotation", [0, 0, 0, 1]); s = n.get("scale", [1, 1, 1])
    x, y, z, w = r
    R = np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                  [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])
    M = np.eye(4); M[:3, :3] = R * np.array(s); M[:3, 3] = t
    return M


def primitives(path, want=("POSITION", "NORMAL", "TEXCOORD_0")):
    js, bin_ = load(path)
    out = []
    def walk(i, parent):
        n = js["nodes"][i]
        M = parent @ node_matrix(n)
        if "mesh" in n:
            mesh = js["meshes"][n["mesh"]]
            for pr in mesh["primitives"]:
                idx = accessor(js, bin_, pr["indices"]).reshape(-1)
                used, inv = np.unique(idx, return_inverse=True)
                d = dict(mesh=mesh.get("name", ""), node=n.get("name", ""),
                         material=js["materials"][pr["material"]]["name"] if pr.get("material") is not None else "",
                         material_index=pr.get("material"), idx=inv.reshape(-1, 3).astype(np.int64))
                p = accessor(js, bin_, pr["attributes"]["POSITION"])[used].astype(np.float64)
                d["pos"] = p @ M[:3, :3].T + M[:3, 3]
                if "NORMAL" in want and "NORMAL" in pr["attributes"]:
                    nn = accessor(js, bin_, pr["attributes"]["NORMAL"])[used].astype(np.float64) @ np.linalg.inv(M[:3, :3]).T
                    d["nrm"] = nn / np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-12)
                if "TEXCOORD_0" in want and "TEXCOORD_0" in pr["attributes"]:
                    d["uv"] = accessor(js, bin_, pr["attributes"]["TEXCOORD_0"])[used].astype(np.float32)
                out.append(d)
        for c in n.get("children", []):
            walk(c, M)
    for sc in js["scenes"]:
        for r in sc.get("nodes", []):
            walk(r, np.eye(4))
    return js, out
