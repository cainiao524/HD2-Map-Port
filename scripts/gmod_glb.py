"""Small, deterministic GLB writer matching glb_np/remake Source2Viewer input."""
import json
import struct
from pathlib import Path

import numpy as np


SCALE = 0.0254
AXES = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], float)


class GLB:
    def __init__(self, materials=()):
        self.binary = bytearray()
        self.document = dict(asset=dict(version="2.0", generator="gmod_source (local private testing)"),
                             scenes=[dict(nodes=[])], scene=0, nodes=[], meshes=[], buffers=[],
                             bufferViews=[], accessors=[], materials=list(materials),
                             images=[], textures=[], samplers=[dict(wrapS=10497, wrapT=10497)])
        self.stats = dict(meshes=0, primitives=0, source_vertices=0, placed_vertices=0, placed_triangles=0, instances=0)
        self.mesh_stats = []

    def texture(self, uri):
        for number, image in enumerate(self.document["images"]):
            if image["uri"] == uri:
                return number
        index = len(self.document["images"])
        self.document["images"].append(dict(uri=uri))
        self.document["textures"].append(dict(source=index, sampler=0))
        return index

    def material(self, material):
        index = len(self.document["materials"])
        self.document["materials"].append(material)
        return index

    def accessor(self, values, kind):
        values = np.ascontiguousarray(values)
        self.binary.extend(bytes((-len(self.binary)) % 4))
        offset = len(self.binary)
        self.binary.extend(values.tobytes())
        view = len(self.document["bufferViews"])
        self.document["bufferViews"].append(dict(buffer=0, byteOffset=offset, byteLength=values.nbytes))
        component = {"float32": 5126, "uint16": 5123, "uint32": 5125}[values.dtype.name]
        accessor = dict(bufferView=view, componentType=component, count=len(values), type=kind)
        if kind == "VEC3":
            accessor.update(min=values.min(0).tolist(), max=values.max(0).tolist())
        index = len(self.document["accessors"])
        self.document["accessors"].append(accessor)
        return index

    def mesh(self, name, primitives, materials, physics=False):
        output = []
        vertices, triangle_count = 0, 0
        for primitive in primitives:
            positions, indices = primitive["pos"], primitive["idx"]
            for first in range(0, len(indices), 20000):
                triangles = indices[first:first + 20000]
                if not len(triangles):
                    continue
                used, inverse = np.unique(triangles, return_inverse=True)
                selected = positions[used] @ AXES.T * SCALE
                attributes = dict(POSITION=self.accessor(selected.astype("<f4"), "VEC3"))
                if not physics:
                    normal = primitive.get("nrm", np.tile([0, 0, 1], (len(positions), 1)))[used] @ AXES.T
                    attributes["NORMAL"] = self.accessor(normal.astype("<f4"), "VEC3")
                    attributes["TEXCOORD_0"] = self.accessor(primitive.get("uv", np.zeros((len(positions), 2)))[used].astype("<f4"), "VEC2")
                indices_accessor = self.accessor(inverse.reshape(-1).astype("<u2"), "SCALAR")
                output.append(dict(attributes=attributes, indices=indices_accessor, material=materials[primitive["material"]]))
                vertices += len(used)
                triangle_count += len(triangles)
        if not output:
            return None
        index = len(self.document["meshes"])
        self.document["meshes"].append(dict(name=name, primitives=output))
        self.mesh_stats.append((vertices, triangle_count))
        self.stats["meshes"] += 1
        self.stats["primitives"] += len(output)
        self.stats["source_vertices"] += vertices
        return index

    def instance(self, mesh, name, rotation=None, origin=None, scale=1.0):
        if mesh is None:
            return
        matrix = np.eye(4)
        matrix[:3, :3] = AXES @ (np.eye(3) if rotation is None else rotation) @ AXES.T * scale
        matrix[:3, 3] = AXES @ (np.zeros(3) if origin is None else origin) * SCALE
        index = len(self.document["nodes"])
        self.document["nodes"].append(dict(name=name, mesh=mesh, matrix=matrix.T.reshape(-1).tolist()))
        self.document["scenes"][0]["nodes"].append(index)
        vertices, triangles = self.mesh_stats[mesh]
        self.stats["placed_vertices"] += vertices
        self.stats["placed_triangles"] += triangles
        self.stats["instances"] += 1

    def save(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.binary.extend(bytes((-len(self.binary)) % 4))
        self.document["buffers"] = [dict(byteLength=len(self.binary))]
        encoded = json.dumps(self.document, separators=(",", ":")).encode("utf-8")
        encoded += b" " * ((-len(encoded)) % 4)
        temporary = path.with_suffix(".glb.tmp")
        with temporary.open("wb") as output:
            output.write(struct.pack("<4sII", b"glTF", 2, 28 + len(encoded) + len(self.binary)))
            output.write(struct.pack("<I4s", len(encoded), b"JSON"))
            output.write(encoded)
            output.write(struct.pack("<I4s", len(self.binary), b"BIN" + bytes([0])))
            output.write(self.binary)
        temporary.replace(path)
