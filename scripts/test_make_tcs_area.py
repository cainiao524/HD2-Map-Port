"""Offline checks; run: python -I iceworld/scripts/test_make_tcs_area.py."""
import importlib.util
import math
from pathlib import Path
import random
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("make_tcs_area.py")
SPEC = importlib.util.spec_from_file_location("make_tcs_area", SCRIPT)
AREA = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AREA)


class AreaTests(unittest.TestCase):
    def check_certificate(self, result):
        self.assertLessEqual(len(result["circles"]), 64)
        self.assertEqual(result["coverage_percent"], 100.0)
        serialized = AREA.render(result, "test.txt")
        circles = [tuple(AREA.f32(float(part)) for part in line.split()[1:])
                   for line in serialized.splitlines() if line.startswith("circle ")]
        self.assertEqual(circles, result["circles"])
        for circle, tile in zip(circles, result["tiles"]):
            center_x, center_y, radius = circle
            self.assertTrue(all(math.isfinite(value) for value in circle))
            self.assertGreater(radius, 0)
            self.assertLess(radius, 400)
            for point_x, point_y in AREA.corners(tile):
                self.assertLessEqual(math.hypot(point_x - center_x, point_y - center_y), radius)
        for rect in result["rectangles"]:
            for column in range(21):
                for row in range(21):
                    point_x = rect[0] + (rect[2] - rect[0]) * column / 20
                    point_y = rect[1] + (rect[3] - rect[1]) * row / 20
                    self.assertTrue(any(math.hypot(point_x - center_x, point_y - center_y) <= radius
                                        for center_x, center_y, radius in circles))
        extent = result["extent"]
        for center_x, center_y, radius in circles:
            self.assertLessEqual(extent[0], center_x - radius)
            self.assertLessEqual(extent[1], center_y - radius)
            self.assertGreaterEqual(extent[2], center_x + radius)
            self.assertGreaterEqual(extent[3], center_y + radius)

    def test_requested_steps_and_exact_files(self):
        for half in (110, 200, 300, 450):
            with self.subTest(half=half):
                result = AREA.make_area(half, platform=(-101, -207, 21, -90))
                self.check_certificate(result)
                filename = f"tcs_area_lot{half}.txt"
                text = (SCRIPT.parent.parent / filename).read_text(encoding="utf-8")
                self.assertEqual(text, AREA.render(result, filename))
                if half >= 300:
                    self.assertEqual(result["grids"], [(8, 8)])
                    radius = result["circles"][0][2]
                    self.assertAlmostEqual(result["max_overshoot"], radius - half / 8)

    def test_contained_platform_uses_no_extra_circles(self):
        self.assertEqual(AREA.make_area(300, platform=(-101, -207, 21, -90)), AREA.make_area(300))

    def test_offset_center(self):
        for center in ((17.25, -192.5), (999123.123456, -999123.123456), (0.000001, -0.000001)):
            with self.subTest(center=center):
                self.check_certificate(AREA.make_area(110, center))

    def test_sub_float32_tile_at_large_offset(self):
        result = AREA.make_area(0.00001, (999123.123456, -999123.123456))
        self.check_certificate(result)
        rect = result["rectangles"][0]
        for center_x, center_y, radius in result["circles"]:
            for angle_index in range(360):
                angle = math.radians(angle_index)
                point_x = center_x + radius * math.cos(angle)
                point_y = center_y + radius * math.sin(angle)
                outside = math.hypot(max(rect[0] - point_x, 0, point_x - rect[2]),
                                     max(rect[1] - point_y, 0, point_y - rect[3]))
                self.assertLessEqual(outside, result["max_overshoot"] + 1e-9)

    def test_platform(self):
        for platform in ((-86, -230, 6, -105), (300, -20, 850, 25), (-600, -800, 600, -500)):
            with self.subTest(platform=platform):
                result = AREA.make_area(200, (15, -20), platform)
                self.check_certificate(result)
                self.assertEqual(len(result["rectangles"]), 2)
                self.assertIn("# tcs platform:", AREA.render(result, "test.txt"))

    def test_random_offsets_and_widths(self):
        random_source = random.Random(132)
        for _ in range(20):
            self.check_certificate(AREA.make_area(random_source.uniform(0.1, 1500),
                                  (random_source.uniform(-1000, 1000), random_source.uniform(-1000, 1000))))

    def test_invalid_input(self):
        for half in (0, -1, math.inf, math.nan, 3000):
            with self.subTest(half=half), self.assertRaises(ValueError):
                AREA.make_area(half)
        for center in ((math.inf, 0), (0, math.nan), (1e7, 0)):
            with self.subTest(center=center), self.assertRaises(ValueError):
                AREA.make_area(110, center)
        for platform in ((0, 0, 0, 1), (1, 0, 0, 1), (0, 0, math.inf, 1), (0, 0, 1e7, 1)):
            with self.subTest(platform=platform), self.assertRaises(ValueError):
                AREA.make_area(110, platform=platform)

    def test_cli_output(self):
        build_folder = SCRIPT.parent.parent / "build"
        build_folder.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=build_folder) as folder:
            output = Path(folder) / "area.txt"
            AREA.main(["--half", "110", "--center", "10", "-20", "--platform", "-30", "-250", "40", "-120",
                       "--output", str(output)])
            text = output.read_text(encoding="utf-8")
            self.assertIn("# tcs source: area.txt", text)
            self.assertIn("# tcs lot: -100.000000 -130.000000 120.000000 90.000000", text)
            self.assertLessEqual(sum(line.startswith("circle ") for line in text.splitlines()), 64)


if __name__ == "__main__":
    unittest.main(verbosity=2)
