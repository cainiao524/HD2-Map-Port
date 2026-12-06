"""Offline format and placement regressions; no game or addon is executed."""
import binascii
import io
import json
import struct
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
from PIL import Image

import glb_np
import gmod_cache
import physics_writer
import remake
from verify_shanghai import compare_triangles
from gmod_glb import GLB, SCALE
from gmod_source import GMA, VPK, decode_vtf, keyvalues, safe_name, source_rotation, phy_solids, brush_polygons, displacement
from gmod_shanghai import entity_transforms, group, clip_bounds, face_primitive, sky_regions, hidden_surface


def vtf(fmt, pixels, width=2, height=2, minor=2, small_mip=b""):
    header = bytearray(80 if minor < 3 else 88)
    struct.pack_into("<4s3I2HI2H", header, 0, b"VTF" + bytes([0]), 7, minor, len(header), width, height, 0, 1, 65535)
    struct.pack_into("<IBIBBH", header, 52, fmt, 2 if small_mip else 1, 0xFFFFFFFF, 0, 0, 1)
    if minor >= 3:
        struct.pack_into("<I", header, 68, 1)
        struct.pack_into("<3sBI", header, 80, bytes([0x30, 0, 0]), 0, len(header))
    return bytes(header) + small_mip + pixels


class Formats(unittest.TestCase):
    def test_archive_paths(self):
        for invalid in ("../x", "/x", "C:/x", "a/../../x", "a:stream"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                safe_name(invalid)
        self.assertEqual(safe_name("Materials/Abc.vtf"), "materials/abc.vtf")

    def test_gma_crc_and_resume(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            data = b"untrusted data only"
            crc = binascii.crc32(data)
            header = b"GMAD" + bytes([3]) + bytes(16) + bytes([0]) + b"title" + bytes([0]) + b"{}" + bytes([0]) + b"author" + bytes([0]) + struct.pack("<I", 1)
            entry = struct.pack("<I", 1) + b"maps/test.bsp" + bytes([0]) + struct.pack("<qII", len(data), crc, 0)
            source = directory / "test.gma"
            source.write_bytes(header + entry + data)
            archive = GMA(source)
            archive.extract(directory / "output")
            target = directory / "output/maps/test.bsp"
            before = target.stat().st_mtime_ns
            archive.extract(directory / "output")
            self.assertEqual(target.read_bytes(), data)
            self.assertEqual(target.stat().st_mtime_ns, before)
            source.write_bytes(header + entry + bytes(len(data)))
            with self.assertRaises(ValueError):
                GMA(source).extract(directory / "second")

    def test_vpk_versions_preload_and_external(self):
        for version in (1, 2):
            for archive_index in (0x7FFF, 0):
                with self.subTest(version=version, archive=archive_index), tempfile.TemporaryDirectory() as temporary:
                    path = Path(temporary) / "test_dir.vpk"
                    data, preload = b"body", b"head"
                    tree = b"vtf" + bytes([0]) + b"materials" + bytes([0]) + b"test" + bytes([0])
                    tree += struct.pack("<IHHIIH", binascii.crc32(preload + data), len(preload), archive_index, 0, len(data), 65535)
                    tree += preload + bytes(3)
                    header = struct.pack("<3I", 0x55AA1234, version, len(tree)) + (bytes(16) if version == 2 else b"")
                    path.write_bytes(header + tree + (data if archive_index == 0x7FFF else b""))
                    if archive_index == 0:
                        path.with_name("test_000.vpk").write_bytes(data)
                    self.assertEqual(VPK(path).read("materials/test.vtf"), preload + data)

    def test_vtf_raw_formats_and_header_versions(self):
        cases = ((0, bytes([10, 20, 30, 40]), (10, 20, 30, 40)),
                 (12, bytes([30, 20, 10, 40]), (10, 20, 30, 40)),
                 (3, bytes([30, 20, 10]), (10, 20, 30, 255)),
                 (5, bytes([70]), (70, 70, 70, 255)),
                 (6, bytes([70, 40]), (70, 70, 70, 40)))
        for minor in (0, 1, 2, 3, 4, 5):
            for fmt, pixel, expected in cases:
                with self.subTest(minor=minor, fmt=fmt):
                    image, metadata = decode_vtf(vtf(fmt, pixel * 4, minor=minor))
                    self.assertEqual(image.getpixel((0, 0)), expected)
                    self.assertEqual(metadata["width"], 2)

    def test_vtf_largest_mip(self):
        image, _ = decode_vtf(vtf(0, bytes([10, 20, 30, 40]) * 4, small_mip=bytes([200, 200, 200, 200])))
        self.assertEqual(image.getpixel((1, 1)), (10, 20, 30, 40))

    def test_vtf_dxt(self):
        block = struct.pack("<HHI", 0xF800, 0, 0)
        for fmt, pixels in ((13, block), (14, bytes([255]) * 8 + block), (15, bytes([255, 255]) + bytes(6) + block)):
            with self.subTest(fmt=fmt):
                image, _ = decode_vtf(vtf(fmt, pixels, 4, 4))
                self.assertEqual(image.getpixel((1, 1)), (255, 0, 0, 255))

    def test_truncated_vtf_fails(self):
        with self.assertRaises(ValueError):
            decode_vtf(vtf(0, bytes(2)))

    def test_keyvalues(self):
        result = keyvalues('"Patch" { // comment\n "include" "a/b.vmt" "replace" { "$surfaceprop" "metal" } }')
        self.assertEqual(result["patch"]["replace"]["$surfaceprop"], "metal")
        self.assertEqual(result["patch"]["include"], "a/b.vmt")

    def test_rotation_axes(self):
        np.testing.assert_allclose(source_rotation([0, 90, 0]) @ [1, 0, 0], [0, 1, 0], atol=1e-12)
        np.testing.assert_allclose(source_rotation([-90, 0, 0]) @ [1, 0, 0], [0, 0, 1], atol=1e-12)

    def test_door_start_open_and_parent_displacement(self):
        class Fake:
            models = [dict(mins=np.array([-2, -2, -2]), maxs=np.array([2, 2, 2]))]
            entities = [dict(classname="func_door", hammerid="1", model="*0", targetname="lift", origin="0 0 10",
                             movedir="-90 0 0", spawnpos="1", lip="-96"),
                        dict(classname="func_door", hammerid="2", model="*0", parentname="lift", origin="2 0 10",
                             movedir="0 0 0", spawnpos="1", lip="0")]
        transform = entity_transforms(Fake())
        np.testing.assert_allclose(transform(Fake.entities[0])[1], [0, 0, 110], atol=1e-12)
        np.testing.assert_allclose(transform(Fake.entities[1])[1], [6, 0, 110], atol=1e-12)

    def test_material_groups_never_default(self):
        for name, expected in (("metalgrate", "metal"), ("wood_panel", "wood"), ("glass", "stone"),
                               ("sand", "gravel"), ("unknown", "concrete")):
            self.assertEqual(group(name), expected)

    def test_shanghai_groups_do_not_change_existing_map_mapping(self):
        for selected in ("remake", "old", "dust2", "mirage", "siege"):
            with mock.patch.object(remake, "MAP", selected):
                self.assertEqual(remake.hd2_material("physics_stone"), "concrete")
                self.assertEqual(remake.hd2_material("physics_gravel"), "concrete")
        with mock.patch.object(remake, "MAP", "shanghai"):
            for material in ("concrete", "stone", "metal", "wood", "gravel"):
                self.assertEqual(remake.hd2_material("physics_" + material), material)

    def test_glb_transform_and_u16_split(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "test.glb"
            glb = GLB([dict(name="concrete")])
            primitive = dict(material="concrete", pos=np.array([[0, 0, 0], [100, 0, 0], [0, 100, 0]], float),
                             idx=np.tile([0, 1, 2], (20001, 1)))
            mesh = glb.mesh("physics_concrete", [primitive], dict(concrete=0), physics=True)
            glb.instance(mesh, "placed", source_rotation([0, 90, 0]), np.array([100, 200, 300]))
            glb.save(path)
            document, pieces = glb_np.primitives(path, want=("POSITION",))
            self.assertEqual(len(pieces), 2)
            self.assertEqual(sum(len(piece["idx"]) for piece in pieces), 20001)
            np.testing.assert_allclose(pieces[0]["pos"].min(0), [0, 300 * SCALE, -300 * SCALE], atol=1e-6)

    def test_brush_polygons_zero_dispinfo_are_not_displacements(self):
        class Fake:
            planes = np.zeros(6, dtype=[("normal", "<f4", 3), ("distance", "<f4")])
            planes["normal"] = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]])
            planes["distance"] = 1
            brushes = [dict(firstside=0, numsides=6)]
            brushsides = np.zeros(6, dtype=[("plane", "<u2"), ("texinfo", "<i2"), ("dispinfo", "<i2"), ("bevel", "<i2")])
            brushsides["plane"] = np.arange(6)
        polygons = list(brush_polygons(Fake(), 0))
        self.assertEqual(len(polygons), 6)
        for side, polygon in polygons:
            self.assertEqual(len(polygon), 4)
            self.assertTrue((np.abs(polygon) <= 1.0001).all())
            self.assertGreater(np.dot(np.cross(polygon[1] - polygon[0], polygon[2] - polygon[0]), Fake.planes[int(side["plane"])]["normal"]), 0)

    def test_playable_clip_does_not_add_boundary_caps(self):
        polygon = np.array([[-2, -2, 0], [2, -2, 0], [2, 2, 0], [-2, 2, 0]], float)
        clipped = clip_bounds(polygon, [-1, -1, -1], [1, 1, 1])
        self.assertEqual(len(clipped), 4)
        np.testing.assert_allclose(clipped[:, 2], 0)
        self.assertEqual(len(clip_bounds(polygon + [0, 0, 2], [-1, -1, -1], [1, 1, 1])), 0)

    def test_face_plane_is_already_oriented_and_source_is_clockwise(self):
        class Fake:
            planes = [dict(normal=np.array([0, 0, -1]))]
            texinfo = [dict(texture=np.array([[1, 0, 0, 0], [0, 1, 0, 0]]), texdata=0)]
            texdata = [dict(width=1, height=1)]
            def polygon(self, face):
                return np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], float)
            def material(self, index):
                return "concrete"
        primitive = face_primitive(Fake(), dict(plane=0, side=1, texinfo=0))
        triangle = primitive["pos"][primitive["idx"][0]]
        np.testing.assert_allclose(primitive["nrm"][0], [0, 0, -1])
        self.assertLess(np.cross(triangle[1] - triangle[0], triangle[2] - triangle[0])[2], 0)

    def test_displacement_zero_tags_do_not_remove_surface(self):
        class Fake:
            faces = [dict(plane=0)]
            planes = [dict(normal=np.array([0, 0, 1]))]
            def polygon(self, face):
                return np.array([[0, 0, 0], [0, 4, 0], [4, 4, 0], [4, 0, 0]], float)
            def lump(self, index):
                if index == 26:
                    return struct.pack("<3f3i", 0, 0, 0, 0, 0, 2) + bytes(152)
                if index == 33:
                    return np.zeros((25, 5), "<f4").tobytes()
                if index == 48:
                    return bytes(64)
                raise AssertionError(index)
        primitive = displacement(Fake(), 0)
        self.assertEqual(len(primitive["idx"]), 32)
        self.assertFalse(primitive["tags"].any())
        np.testing.assert_allclose(primitive["nrm"][:, 2], 1)

    def test_sky_region_face_shared_with_playable_is_preserved(self):
        class Fake:
            leafs = [(0, 0, 2, 0, 0, -8000, 10, 10, -4000, 0, 2, 0, 1),
                     (0, 0, 1, 0, 0, 0, 10, 10, 500, 2, 1, 1, 1)]
            leaffaces = np.array([1, 2, 2])
            leafbrushes = np.array([3, 4])
        areas, faces, brushes = sky_regions(Fake())
        self.assertEqual(areas, {2})
        self.assertEqual(faces, {1})
        self.assertEqual(brushes, {3})

    def test_phy_convex_ledges_and_metre_axes(self):
        data = bytearray(204)
        struct.pack_into("<4I", data, 0, 16, 0, 1, 123)
        struct.pack_into("<I4sHH", data, 16, 184, b"VPHY", 0, 0)
        struct.pack_into("<I", data, 80, 48)
        data[92:96] = b"IVPS"
        struct.pack_into("<2i", data, 96, 0, 28)
        struct.pack_into("<iIIH", data, 124, 32, 0, 0, 1)
        for edge in range(3):
            struct.pack_into("<H", data, 144 + edge * 4, edge)
        struct.pack_into("<12f", data, 156, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0)
        data.extend(b"solid { index 0 surfaceprop metal }" + bytes([0]))
        solids, checksum = phy_solids(data)
        self.assertEqual(checksum, 123)
        self.assertEqual(solids[0]["surfaceprop"], "metal")
        np.testing.assert_allclose(solids[0]["triangles"][0] * SCALE, [[0, 0, 0], [1, 0, 0], [0, 1, 0]])

    def test_collision_cache_is_content_addressed_and_checks_corruption(self):
        triangles = np.array([[[0, 0, 0], [1, 0, 0], [0, 1, 0]]], float)
        shape = physics_writer.MeshShape(triangles, material="metal", name="test")
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(gmod_cache, "CACHE", Path(temporary)), mock.patch.object(gmod_cache.pw, "build_physics", return_value=b"physics") as builder:
            self.assertEqual(gmod_cache.build_physics("test", [shape]), b"physics")
            self.assertEqual(gmod_cache.build_physics("test", [shape]), b"physics")
            self.assertEqual(builder.call_count, 1)
            next(Path(temporary).glob("*.physics")).write_bytes(b"corrupt")
            gmod_cache.build_physics("test", [shape])
            self.assertEqual(builder.call_count, 2)
            gmod_cache.build_physics("test", [shape], actor_flags=3)
            self.assertEqual(builder.call_count, 3)

    def test_decoded_collision_comparison_ignores_storage_order(self):
        source = np.array([[[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 0, 1], [1, 0, 1], [0, 1, 1]]], float)
        decoded = source[::-1, ::-1] + 0.001
        self.assertEqual(compare_triangles(source, decoded)["sampled_vertices"], 6)
        with self.assertRaises(AssertionError):
            compare_triangles(source, decoded + 0.1)


if __name__ == "__main__":
    unittest.main()
