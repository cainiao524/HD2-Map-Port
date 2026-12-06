"""Read-only Source 1 formats. Extracted addon content is data, never code."""
import binascii
import io
import json
import lzma
import math
import re
import struct
import zipfile
from pathlib import Path, PurePosixPath

import numpy as np
from PIL import Image


def unpack(fmt, data, offset=0):
    return struct.unpack_from("<" + fmt, data, offset)


def cstring(stream):
    result = bytearray()
    while True:
        value = stream.read(1)
        if not value:
            raise ValueError("unterminated string")
        if value == bytes([0]):
            return result.decode("utf-8", "replace")
        result.extend(value)
        if len(result) > 65536:
            raise ValueError("overlong string")


def safe_name(name):
    path = PurePosixPath(name.replace(chr(92), "/"))
    if path.is_absolute() or not path.parts or any(part in ("..", ".") or ":" in part for part in path.parts):
        raise ValueError(f"unsafe archive name: {name!r}")
    return str(path).lower()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


class GMA:
    def __init__(self, path):
        self.path = Path(path)
        with self.path.open("rb") as stream:
            if stream.read(4) != b"GMAD":
                raise ValueError("not a GMA")
            self.version = stream.read(1)[0]
            if self.version not in (1, 2, 3):
                raise ValueError(f"GMA version {self.version}")
            stream.read(16)
            if self.version > 1:
                while cstring(stream):
                    pass
            self.title, self.description, self.author = [cstring(stream) for _ in range(3)]
            self.addon_version = unpack("I", stream.read(4))[0]
            entries = []
            seen = set()
            while unpack("I", stream.read(4))[0]:
                name = safe_name(cstring(stream))
                size, crc = unpack("qI", stream.read(12))
                if size < 0 or name in seen:
                    raise ValueError("invalid size or duplicate archive path")
                entries.append(dict(name=name, size=size, crc=crc))
                seen.add(name)
            offset = stream.tell()
            for entry in entries:
                entry["offset"] = offset
                offset += entry["size"]
            if offset > self.path.stat().st_size:
                raise ValueError("GMA entries extend beyond archive")
            self.entries = entries

    def extract(self, destination):
        destination = Path(destination).resolve()
        destination.mkdir(parents=True, exist_ok=True)
        manifest = destination.parent / "gma_manifest.json"
        old = json.loads(manifest.read_text("utf-8")) if manifest.exists() else {}
        fingerprint = [str(self.path.resolve()), self.path.stat().st_size, self.path.stat().st_mtime_ns]
        verified = old.get("verified", {}) if old.get("source") == fingerprint else {}
        with self.path.open("rb") as source:
            for number, entry in enumerate(self.entries):
                target = destination.joinpath(*PurePosixPath(entry["name"]).parts)
                if not target.resolve().is_relative_to(destination):
                    raise ValueError("extraction escaped destination")
                if target.is_file() and target.stat().st_size == entry["size"] and verified.get(entry["name"]) == entry["crc"]:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = target.with_suffix(target.suffix + ".partial")
                source.seek(entry["offset"])
                remaining, crc = entry["size"], 0
                with temporary.open("wb") as output:
                    while remaining:
                        block = source.read(min(remaining, 4 << 20))
                        if not block:
                            raise EOFError(entry["name"])
                        output.write(block)
                        crc = binascii.crc32(block, crc)
                        remaining -= len(block)
                if crc != entry["crc"]:
                    raise ValueError(f"GMA CRC mismatch: {entry["name"]}")
                temporary.replace(target)
                verified[entry["name"]] = crc
                if number % 100 == 0:
                    atomic_json(manifest, dict(source=fingerprint, verified=verified))
                    print(f"GMA {number + 1}/{len(self.entries)}", flush=True)
        atomic_json(manifest, dict(source=fingerprint, version=self.version, entries=self.entries, verified=verified))


class VPK:
    def __init__(self, path):
        self.path = Path(path)
        with self.path.open("rb") as stream:
            signature, self.version, length = unpack("3I", stream.read(12))
            if signature != 0x55AA1234 or self.version not in (1, 2):
                raise ValueError(f"unsupported VPK: {path}")
            if self.version == 2:
                stream.read(16)
            self.data_offset = stream.tell() + length
            tree = io.BytesIO(stream.read(length))
        self.entries = {}
        while extension := cstring(tree):
            while folder := cstring(tree):
                while filename := cstring(tree):
                    crc, preload_size, archive, offset, size, terminator = unpack("IHHIIH", tree.read(18))
                    if terminator != 65535:
                        raise ValueError("bad VPK tree terminator")
                    preload = tree.read(preload_size)
                    name = safe_name(("" if folder == " " else folder + "/") + filename + "." + extension)
                    self.entries[name] = (archive, offset, size, preload, crc)

    def read(self, name):
        archive, offset, size, preload, crc = self.entries[name]
        if archive == 0x7FFF:
            path, offset = self.path, self.data_offset + offset
        else:
            path = self.path.with_name(self.path.name.removesuffix("_dir.vpk") + f"_{archive:03}.vpk")
        with path.open("rb") as stream:
            stream.seek(offset)
            result = preload + stream.read(size)
        if len(result) != len(preload) + size or binascii.crc32(result) != crc:
            raise ValueError(f"VPK length/CRC mismatch: {name}")
        return result


TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([^\s{}"]+)|([{}])')


def keyvalues(text):
    text = re.sub(r"//[^\r\n]*", "", text)
    tokens = [(quoted.replace(chr(92) + chr(34), chr(34)) if quoted else bare or brace)
              for quoted, bare, brace in TOKEN.findall(text)]
    cursor = 0

    def block():
        nonlocal cursor
        result = {}
        while cursor < len(tokens):
            key = tokens[cursor]
            cursor += 1
            if key == "}":
                break
            if cursor >= len(tokens):
                raise ValueError("KeyValues missing value")
            value = tokens[cursor]
            cursor += 1
            result[key.lower()] = block() if value == "{" else value
        return result

    return block()


class BSP:
    def __init__(self, path):
        self.data = Path(path).read_bytes()
        if self.data[:4] != b"VBSP" or unpack("I", self.data, 4)[0] != 20:
            raise ValueError("expected BSP v20")
        self.lumps = [unpack("4I", self.data, 8 + 16 * index) for index in range(64)]
        self.entities = [keyvalues("entity {" + part + "}")["entity"]
                         for part in re.findall(r"\{([^{}]*)\}", self.lump(0).decode("utf-8", "replace"))]
        self.planes = self.array(1, np.dtype([("normal", "<f4", 3), ("distance", "<f4"), ("type", "<i4")]))
        self.vertices = self.array(3, "<f4").reshape(-1, 3)
        self.edges = self.array(12, "<u2").reshape(-1, 2)
        self.surfedges = self.array(13, "<i4")
        self.texinfo = self.array(6, np.dtype([("texture", "<f4", (2, 4)), ("lightmap", "<f4", (2, 4)),
                                             ("flags", "<u4"), ("texdata", "<i4")]))
        self.texdata = self.array(2, np.dtype([("reflectivity", "<f4", 3), ("name", "<i4"),
                                             ("width", "<i4"), ("height", "<i4"), ("view", "<i4", 2)]))
        strings, offsets = self.lump(43), self.array(44, "<i4")
        self.material_names = [strings[int(offset):].split(bytes([0]), 1)[0].decode("utf-8", "replace").lower()
                               for offset in offsets]
        self.faces = self.array(7, np.dtype([("plane", "<u2"), ("side", "u1"), ("onnode", "u1"),
                                            ("firstedge", "<i4"), ("numedges", "<i2"), ("texinfo", "<i2"),
                                            ("dispinfo", "<i2"), ("fog", "<i2"), ("rest", "u1", 40)]))
        self.models = self.array(14, np.dtype([("mins", "<f4", 3), ("maxs", "<f4", 3), ("origin", "<f4", 3),
                                              ("headnode", "<i4"), ("firstface", "<i4"), ("numfaces", "<i4")]))
        self.brushes = self.array(18, np.dtype([("firstside", "<i4"), ("numsides", "<i4"), ("contents", "<u4")]))
        self.brushsides = self.array(19, np.dtype([("plane", "<u2"), ("texinfo", "<i2"), ("dispinfo", "<i2"), ("bevel", "<i2")]))
        self.nodes = self.array(5, np.dtype([("plane", "<i4"), ("children", "<i4", 2), ("mins", "<i2", 3),
                                            ("maxs", "<i2", 3), ("firstface", "<u2"), ("numfaces", "<u2"),
                                            ("area", "<i2"), ("padding", "<i2")]))
        leaf_stride = 32 if self.lumps[10][2] == 1 else 56
        self.leafs = [unpack("IhH6h4Hh", self.lump(10), offset) for offset in range(0, len(self.lump(10)), leaf_stride)]
        self.leafbrushes = self.array(17, "<u2")
        self.leaffaces = self.array(16, "<u2")
        self.pak = zipfile.ZipFile(io.BytesIO(self.lump(40)))
        self.pak_names = {safe_name(name): name for name in self.pak.namelist() if not name.endswith("/")}

    def lump(self, index):
        offset, size, _, _ = self.lumps[index]
        result = self.data[offset:offset + size]
        if result[:4] == b"LZMA":
            actual, packed = unpack("II", result, 4)
            props, dictionary = result[12], unpack("I", result, 13)[0]
            lc, rem = props % 9, props // 9
            filters = [dict(id=lzma.FILTER_LZMA1, dict_size=dictionary, lc=lc, lp=rem % 5, pb=rem // 5)]
            result = lzma.decompress(result[17:17 + packed], format=lzma.FORMAT_RAW, filters=filters)
            if len(result) != actual:
                raise ValueError("BSP LZMA size mismatch")
        return result

    def array(self, index, dtype):
        return np.frombuffer(self.lump(index), dtype=dtype)

    def material(self, texinfo):
        if texinfo < 0:
            return "tools/toolsnodraw"
        return self.material_names[int(self.texdata[int(self.texinfo[texinfo]["texdata"])]["name"])]

    def polygon(self, face):
        edges = self.surfedges[int(face["firstedge"]):int(face["firstedge"] + face["numedges"])]
        return self.vertices[[self.edges[abs(int(edge)), 0 if edge >= 0 else 1] for edge in edges]].astype(float)

    def leaf_at(self, point, node=0):
        while node >= 0:
            entry = self.nodes[node]
            plane = self.planes[entry["plane"]]
            node = int(entry["children"][int(np.dot(point, plane["normal"]) < plane["distance"])])
        return -node - 1

    def model_leafs(self, model):
        stack, result = [int(self.models[model]["headnode"])], set()
        while stack:
            node = stack.pop()
            if node < 0:
                result.add(-node - 1)
            else:
                stack.extend(map(int, self.nodes[node]["children"]))
        return result

    def model_brushes(self, model):
        result = set()
        for leaf_index in self.model_leafs(model):
            leaf = self.leafs[leaf_index]
            result.update(map(int, self.leafbrushes[leaf[11]:leaf[11] + leaf[12]]))
        return result

    def static_props(self):
        data = self.lump(35)
        output = []
        for index in range(unpack("I", data)[0]):
            name, flags, version, offset, size = unpack("IHHII", data, 4 + index * 16)
            if name != 0x73707270:
                continue
            body = self.data[offset:offset + size]
            count = unpack("I", body)[0]
            names = [body[4 + number * 128:4 + (number + 1) * 128].split(bytes([0]), 1)[0].decode("utf-8", "replace")
                     for number in range(count)]
            cursor = 4 + count * 128
            leaf_count = unpack("I", body, cursor)[0]
            cursor += 4 + 2 * leaf_count
            count = unpack("I", body, cursor)[0]
            cursor += 4
            if not count:
                continue
            stride, remainder = divmod(len(body) - cursor, count)
            if remainder or stride < 56:
                raise ValueError(f"sprp v{version}: invalid stride {stride}")
            for number in range(count):
                record = body[cursor + number * stride:cursor + (number + 1) * stride]
                values = unpack("6f3HBBi", record)
                output.append(dict(model=names[values[6]], origin=values[:3], angles=values[3:6],
                                   solid=values[9], skin=values[11], classname="prop_static",
                                   id=f"static_{number}", sprp_version=version, stride=stride))
        return output


class Assets:
    def __init__(self, extracted, install, bsp):
        self.extracted, self.install, self.bsp = Path(extracted), Path(install), bsp
        self.vpks = [VPK(path) for folder in ("garrysmod", "sourceengine", "hl2", "cstrike")
                     for path in sorted((self.install / folder).glob("*_dir.vpk"))]
        self.sources, self.missing = {}, set()

    def read(self, name):
        name = safe_name(name)
        if name in self.bsp.pak_names:
            self.sources[name] = "bsp:pakfile"
            return self.bsp.pak.read(self.bsp.pak_names[name])
        for folder in (self.extracted, self.install / "garrysmod", self.install / "sourceengine", self.install / "hl2", self.install / "cstrike"):
            path = folder / name
            if path.is_file():
                self.sources[name] = str(path)
                return path.read_bytes()
        for archive in self.vpks:
            if name in archive.entries:
                self.sources[name] = str(archive.path)
                return archive.read(name)
        self.missing.add(name)
        return None

    def vmt(self, name, chain=()):
        name = name.lower().removesuffix(".vmt").removeprefix("materials/")
        if name in chain or len(chain) > 16:
            raise ValueError(f"VMT include cycle: {chain + (name,)}")
        data = self.read("materials/" + name + ".vmt")
        if data is None:
            return {"shader": "missing", "$basetexture": name, "$surfaceprop": "concrete"}
        parsed = keyvalues(data.decode("utf-8-sig", "replace"))
        if not parsed:
            raise ValueError(f"empty VMT {name}")
        shader, body = next(iter(parsed.items()))
        if shader == "patch":
            result = self.vmt(body["include"], chain + (name,)).copy()
            result.update(body.get("insert", {}))
            result.update(body.get("replace", {}))
            return result
        body["shader"] = shader
        return body


def image_bytes(fmt, width, height, depth=1):
    if fmt in (13, 20):
        return max(1, (width + 3) // 4) * max(1, (height + 3) // 4) * 8 * depth
    if fmt in (14, 15):
        return max(1, (width + 3) // 4) * max(1, (height + 3) // 4) * 16 * depth
    channels = {0: 4, 1: 4, 2: 3, 3: 3, 4: 2, 5: 1, 6: 2, 8: 1, 11: 4, 12: 4, 16: 4,
                17: 2, 18: 2, 19: 2, 21: 2, 22: 2, 24: 8, 25: 8, 26: 4, 27: 4}.get(fmt)
    if channels is None:
        raise ValueError(f"unsupported VTF format {fmt}")
    return width * height * channels * depth


def decode_vtf(data):
    if data[:4] != b"VTF" + bytes([0]):
        raise ValueError("not a VTF")
    major, minor, header_size = unpack("3I", data, 4)
    if major != 7 or not 0 <= minor <= 5:
        raise ValueError(f"VTF {major}.{minor}")
    width, height, flags, frames, firstframe = unpack("HHIHH", data, 16)
    fmt, mip_count, lowfmt, lowwidth, lowheight = unpack("IBIBB", data, 52)
    depth = unpack("H", data, 63)[0] if minor >= 2 else 1
    faces = (7 if minor < 5 and firstframe != 65535 else 6) if flags & 0x4000 else 1
    high_offset = None
    if minor >= 3:
        resources = unpack("I", data, 68)[0]
        for number in range(resources):
            tag, resource_flags, offset = unpack("3sBI", data, 80 + 8 * number)
            if tag == bytes([0x30, 0, 0]):
                if resource_flags & 2:
                    raise ValueError("inline VTF high-resolution resource")
                high_offset = offset
    if high_offset is None:
        low_size = image_bytes(lowfmt, lowwidth, lowheight) if lowwidth and lowheight else 0
        high_offset = header_size + low_size
    for mip in range(mip_count - 1, 0, -1):
        high_offset += image_bytes(fmt, max(1, width >> mip), max(1, height >> mip), max(1, depth >> mip)) * frames * faces
    size = image_bytes(fmt, width, height)
    pixels = data[high_offset:high_offset + size]
    if len(pixels) != size:
        raise ValueError("truncated VTF mip")
    if fmt in (13, 14, 15, 20):
        fourcc = {13: b"DXT1", 14: b"DXT3", 15: b"DXT5", 20: b"DXT1"}[fmt]
        header = struct.pack("7I", 124, 0x81007, height, width, size, 0, 1) + bytes(44)
        header += struct.pack("II4s5I", 32, 4, fourcc, 0, 0, 0, 0, 0) + struct.pack("5I", 0x1000, 0, 0, 0, 0)
        image = Image.open(io.BytesIO(b"DDS " + header + pixels)).convert("RGBA")
    elif fmt in (0, 1, 2, 3, 11, 12, 16):
        raw = {0: "RGBA", 1: "ABGR", 2: "RGB", 3: "BGR", 11: "ARGB", 12: "BGRA", 16: "BGRX"}[fmt]
        image = Image.frombytes("RGB" if fmt in (2, 3, 16) else "RGBA", (width, height), pixels, "raw", raw).convert("RGBA")
    elif fmt == 5:
        image = Image.frombytes("L", (width, height), pixels).convert("RGBA")
    elif fmt == 6:
        image = Image.frombytes("LA", (width, height), pixels).convert("RGBA")
    elif fmt == 8:
        image = Image.new("RGBA", (width, height), (255, 255, 255, 255))
        image.putalpha(Image.frombytes("L", (width, height), pixels))
    elif fmt == 22:
        values = np.frombuffer(pixels, np.uint8).reshape(height, width, 2)
        normal = (values.astype(float) - 128) / 127
        blue = np.sqrt(np.maximum(0, 1 - (normal ** 2).sum(2))) * 127 + 128
        image = Image.fromarray(np.dstack([values, blue.astype(np.uint8), np.full((height, width), 255, np.uint8)]))
    elif fmt in (24, 25):
        values = np.frombuffer(pixels, "<f2" if fmt == 24 else "<u2").reshape(height, width, 4)
        values = values if fmt == 24 else values / 65535
        image = Image.fromarray(np.clip(values * 255, 0, 255).astype(np.uint8))
    else:
        raise ValueError(f"VTF format {fmt}: size known, decoder not implemented")
    return image, dict(version=f"{major}.{minor}", format=fmt, width=width, height=height, frames=frames, faces=faces, depth=depth)


def source_rotation(angles):
    pitch, yaw, roll = np.radians(angles)
    cpitch, spitch, cyaw, syaw, croll, sroll = math.cos(pitch), math.sin(pitch), math.cos(yaw), math.sin(yaw), math.cos(roll), math.sin(roll)
    return np.array([[cyaw * cpitch, cyaw * spitch * sroll - syaw * croll, cyaw * spitch * croll + syaw * sroll],
                     [syaw * cpitch, syaw * spitch * sroll + cyaw * croll, syaw * spitch * croll - cyaw * sroll],
                     [-spitch, cpitch * sroll, cpitch * croll]])


class StudioModel:
    def __init__(self, assets, name, skin=0, body=0):
        self.name = name
        data = assets.read(name)
        if data is None:
            raise FileNotFoundError(name)
        signature, self.version, checksum = unpack("4sII", data)
        if signature != b"IDST" or self.version not in (44, 45, 46, 47, 48, 49):
            raise ValueError(f"MDL version {self.version}: {name}")
        self.bounds = np.array(unpack("6f", data, 104)).reshape(2, 3)
        surface_offset = unpack("I", data, 308)[0]
        self.surfaceprop = cstring(io.BytesIO(data[surface_offset:])) if surface_offset else "concrete"
        texture_count, texture_offset, folder_count, folder_offset, skinrefs, families, skin_offset, body_count, body_offset = unpack("9I", data, 204)
        folders = [cstring(io.BytesIO(data[unpack("I", data, folder_offset + number * 4)[0]:])) for number in range(folder_count)]
        self.materials = []
        for number in range(texture_count):
            start = texture_offset + number * 64
            texture = cstring(io.BytesIO(data[start + unpack("I", data, start)[0]:]))
            candidates = [(folder + texture).replace(chr(92), "/").lower() for folder in folders or [""]]
            chosen = next((candidate for candidate in candidates if assets.read("materials/" + candidate + ".vmt") is not None), candidates[0])
            self.materials.append(chosen)
        skins = np.frombuffer(data, "<u2", families * skinrefs, skin_offset).reshape(families, skinrefs) if families and skinrefs else None
        skin_table = skins[min(max(0, skin), families - 1)] if skins is not None else np.arange(texture_count)
        prefix = name[:-4]
        vvd = assets.read(prefix + ".vvd")
        vtx = assets.read(prefix + ".dx90.vtx")
        if vtx is None:
            vtx = assets.read(prefix + ".vtx")
        if vvd is None or vtx is None:
            raise FileNotFoundError(f"VVD/VTX: {name}")
        if vvd[:4] != b"IDSV" or unpack("I", vvd, 8)[0] != checksum or unpack("I", vtx, 16)[0] != checksum:
            raise ValueError(f"MDL/VVD/VTX checksum mismatch: {name}")
        lod_vertices = unpack("I", vvd, 16)[0]
        fixups, fixup_offset, vertex_start = unpack("3I", vvd, 48)
        vertex_dtype = np.dtype([("weights", "u1", 16), ("position", "<f4", 3), ("normal", "<f4", 3), ("uv", "<f4", 2)])
        raw_vertices = np.frombuffer(vvd, vertex_dtype, (len(vvd) - vertex_start) // 48, vertex_start)
        if fixups:
            vertex_data = np.concatenate([raw_vertices[source:source + count] for lod, source, count in
                                          (unpack("3I", vvd, fixup_offset + number * 12) for number in range(fixups))])
        else:
            vertex_data = raw_vertices[:lod_vertices]
        if len(vertex_data) != lod_vertices:
            raise ValueError(f"VVD LOD0 fixup mismatch: {name}")
        vtx_body_count, vtx_body_offset = unpack("2I", vtx, 28)
        if vtx_body_count != body_count:
            raise ValueError("VTX body part count mismatch")
        self.primitives = []
        for body_index in range(body_count):
            body_start = body_offset + body_index * 16
            _, model_count, base, model_offset = unpack("4I", data, body_start)
            model_index = (body // base) % model_count if base and model_count else 0
            model_start = body_start + model_offset + model_index * 148
            mesh_count, mesh_offset, _, vertex_index = unpack("4I", data, model_start + 72)
            vbody_start = vtx_body_offset + body_index * 8
            vmodel_count, vmodel_offset = unpack("2I", vtx, vbody_start)
            if model_index >= vmodel_count:
                raise ValueError("VTX selected body model missing")
            vmodel_start = vbody_start + vmodel_offset + model_index * 8
            _, vlod_offset = unpack("2I", vtx, vmodel_start)
            vlod_start = vmodel_start + vlod_offset
            vmesh_count, vmesh_offset = unpack("2I", vtx, vlod_start)
            if vmesh_count != mesh_count:
                raise ValueError("VTX mesh count mismatch")
            for mesh_index in range(mesh_count):
                mesh_start = model_start + mesh_offset + mesh_index * 116
                material, _, _, mesh_vertex_offset = unpack("4I", data, mesh_start)
                vmesh_start = vlod_start + vmesh_offset + mesh_index * 9
                group_count, group_offset = unpack("2I", vtx, vmesh_start)
                for group_index in range(group_count):
                    group_start = vmesh_start + group_offset + group_index * 25
                    vertex_count, vertices_offset, index_count, indices_offset, strip_count, strips_offset = unpack("6I", vtx, group_start)
                    original_ids = np.ndarray((vertex_count,), "<u2", vtx, group_start + vertices_offset + 4, (9,)).astype(np.int64)
                    selected = vertex_data[original_ids + mesh_vertex_offset + vertex_index // 48]
                    indices = np.frombuffer(vtx, "<u2", index_count, group_start + indices_offset)
                    triangles = []
                    for strip_index in range(strip_count):
                        strip_start = group_start + strips_offset + strip_index * 27
                        count, offset = unpack("2I", vtx, strip_start)
                        strip_flags = vtx[strip_start + 18]
                        strip = indices[offset:offset + count]
                        if strip_flags & 1:
                            triangles.extend(strip.reshape(-1, 3))
                        elif strip_flags & 2:
                            triangles.extend([(strip[number + (number % 2)], strip[number + 1 - (number % 2)], strip[number + 2])
                                              for number in range(len(strip) - 2) if len(set(map(int, strip[number:number + 3]))) == 3])
                        else:
                            raise ValueError(f"unknown VTX strip flags {strip_flags}")
                    self.primitives.append(dict(material=self.materials[int(skin_table[material])],
                                                pos=selected["position"].astype(float), nrm=selected["normal"].astype(float),
                                                uv=selected["uv"].copy(), idx=np.array(triangles, np.int64).reshape(-1, 3)[:, ::-1].copy()))


def phy_solids(data):
    header_size, _, count, checksum = unpack("4I", data)
    cursor, result = header_size, []
    for solid_index in range(count):
        size = unpack("I", data, cursor)[0]
        end = cursor + 4 + size
        if end > len(data) or data[cursor + 4:cursor + 8] != b"VPHY":
            raise ValueError("unsupported PHY collision model")
        version, model_type = unpack("HH", data, cursor + 8)
        if model_type != 0:
            raise ValueError(f"unsupported PHY model type {model_type}")
        surface = cursor + 32
        if data[surface + 44:surface + 48] != b"IVPS":
            raise ValueError("PHY IVPS signature missing")
        root_offset = unpack("I", data, surface + 32)[0]
        stack, visited = [surface + root_offset], set()
        solid_triangles = []
        while stack:
            node = stack.pop()
            if node in visited or not surface <= node <= end - 28:
                raise ValueError("invalid PHY ledge tree")
            visited.add(node)
            right, ledge_offset = unpack("ii", data, node)
            if right:
                stack.extend((node + 28, node + right))
                continue
            ledge = node + ledge_offset
            point_offset, _, flags, triangle_count = unpack("iIIH", data, ledge)
            point_start = ledge + point_offset
            triangles = []
            for number in range(triangle_count):
                start = ledge + 16 + number * 16
                triangles.append([unpack("H", data, start + 4 + edge * 4)[0] for edge in range(3)])
            triangles = np.array(triangles, np.int64)
            if not len(triangles):
                continue
            point_count = int(triangles.max()) + 1
            if point_start < surface or point_start + point_count * 16 > end:
                raise ValueError("PHY point range invalid")
            points = np.frombuffer(data, "<f4", point_count * 4, point_start).reshape(-1, 4)[:, :3].astype(float)
            points = points[:, [0, 2, 1]] * np.array([1, 1, -1]) / 0.0254
            solid_triangles.append(points[triangles])
        result.append(dict(index=solid_index, triangles=np.concatenate(solid_triangles) if solid_triangles else np.zeros((0, 3, 3))))
        cursor = end
    text = data[cursor:].split(bytes([0]), 1)[0].decode("utf-8", "replace")
    metadata = [keyvalues("solid {" + part + "}")["solid"] for part in re.findall(r"solid\s*\{([^{}]*)\}", text)]
    for solid in result:
        solid.update(next((entry for entry in metadata if int(entry.get("index", -1)) == solid["index"]), {}))
    return result, checksum


def triangulate(polygon):
    return np.array([(0, index, index + 1) for index in range(1, len(polygon) - 1)], np.int64).reshape(-1, 3)


def brush_polygons(bsp, brush_index):
    brush = bsp.brushes[brush_index]
    sides = bsp.brushsides[int(brush["firstside"]):int(brush["firstside"] + brush["numsides"])]
    planes = bsp.planes[sides["plane"]]
    for side_index, (side, plane) in enumerate(zip(sides, planes)):
        if side["bevel"]:
            continue
        normal = plane["normal"].astype(float)
        origin = normal * plane["distance"]
        basis = np.eye(3)[int(np.argmin(np.abs(normal)))]
        horizontal = np.cross(normal, basis)
        horizontal /= np.linalg.norm(horizontal)
        vertical = np.cross(normal, horizontal)
        polygon = np.array([origin - horizontal * 131072 - vertical * 131072,
                            origin + horizontal * 131072 - vertical * 131072,
                            origin + horizontal * 131072 + vertical * 131072,
                            origin - horizontal * 131072 + vertical * 131072])
        for other_index, other in enumerate(planes):
            if other_index == side_index:
                continue
            distance = polygon @ other["normal"] - other["distance"]
            clipped = []
            for index in range(len(polygon)):
                following = (index + 1) % len(polygon)
                inside, next_inside = distance[index] <= 0.001, distance[following] <= 0.001
                if inside:
                    clipped.append(polygon[index])
                if inside != next_inside:
                    fraction = distance[index] / (distance[index] - distance[following])
                    clipped.append(polygon[index] + fraction * (polygon[following] - polygon[index]))
            polygon = np.array(clipped).reshape(-1, 3)
            if len(polygon) < 3:
                break
        if len(polygon) >= 3:
            yield side, polygon


def displacement(bsp, index):
    data = bsp.lump(26)
    start = np.array(unpack("3f", data, index * 176))
    vertex_offset, triangle_offset, power = unpack("3i", data, index * 176 + 12)
    face_index = unpack("H", data, index * 176 + 36)[0]
    face = bsp.faces[face_index]
    base = bsp.polygon(face)
    if len(base) != 4 or not 2 <= power <= 4:
        raise ValueError(f"invalid displacement {index}")
    base = np.roll(base, -int(np.argmin(np.linalg.norm(base - start, axis=1))), axis=0)
    width = (1 << power) + 1
    rows, columns = np.meshgrid(np.linspace(0, 1, width), np.linspace(0, 1, width), indexing="ij")
    positions = ((1 - columns)[..., None] * ((1 - rows)[..., None] * base[0] + rows[..., None] * base[1])
                 + columns[..., None] * ((1 - rows)[..., None] * base[3] + rows[..., None] * base[2])).reshape(-1, 3)
    vertices = np.frombuffer(bsp.lump(33), "<f4", width * width * 5, vertex_offset * 20).reshape(-1, 5)
    positions += vertices[:, :3] * vertices[:, 3:4]
    indices = []
    for row in range(width - 1):
        for column in range(width - 1):
            first = row * width + column
            if (row + column) & 1:
                indices.extend(((first, first + width, first + 1), (first + 1, first + width, first + width + 1)))
            else:
                indices.extend(((first, first + width, first + width + 1), (first, first + width + 1, first + 1)))
    indices = np.array(indices, np.int64)
    normal = bsp.planes[int(face["plane"])]["normal"]
    if np.dot(np.cross(positions[indices[0, 1]] - positions[indices[0, 0]], positions[indices[0, 2]] - positions[indices[0, 0]]), normal) < 0:
        indices = indices[:, ::-1].copy()
    tags = np.frombuffer(bsp.lump(48), "<u2", len(indices), triangle_offset * 2).copy()
    normals = np.zeros_like(positions)
    triangle_normals = np.cross(positions[indices[:, 1]] - positions[indices[:, 0]], positions[indices[:, 2]] - positions[indices[:, 0]])
    for corner in range(3):
        np.add.at(normals, indices[:, corner], triangle_normals)
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
    return dict(pos=positions, nrm=normals, idx=indices, alpha=vertices[:, 4].copy(), tags=tags, face=face_index, base=base)
