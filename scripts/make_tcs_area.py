"""Cover a square TCS lot, optionally with a platform, using <=64 circles.

Each rectangular tile is covered by its circumscribed circle. The certificate
checks the four tile corners AFTER decimal serialization and float32 conversion
(the game's storage), so coverage is analytic, not a sampled percentage.
"""
import argparse
import math
from pathlib import Path
import struct


MAX_CIRCLES = 64
MAX_RADIUS = 400.0


def finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise argparse.ArgumentTypeError("coordinates must be finite")
    return number


def f32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def validate_rect(rect):
    if not all(math.isfinite(value) and abs(value) <= 1_000_000 for value in rect):
        raise ValueError("rectangle coordinates must be finite and within +/-1000000 m")
    if rect[0] >= rect[2] or rect[1] >= rect[3]:
        raise ValueError("rectangle needs xmin < xmax and ymin < ymax")


def corners(rect):
    xmin, ymin, xmax, ymax = rect
    return ((xmin, ymin), (xmin, ymax), (xmax, ymin), (xmax, ymax))


def tile_circles(rect, columns, rows):
    xmin, ymin, xmax, ymax = rect
    width = (xmax - xmin) / columns
    height = (ymax - ymin) / rows
    circles = []
    tiles = []
    for row in range(rows):
        for column in range(columns):
            tile = (xmin + column * width, ymin + row * height,
                    xmax if column == columns - 1 else xmin + (column + 1) * width,
                    ymax if row == rows - 1 else ymin + (row + 1) * height)
            center_x = f32(float(f"{(tile[0] + tile[2]) / 2:.6f}"))
            center_y = f32(float(f"{(tile[1] + tile[3]) / 2:.6f}"))
            needed = max(math.hypot(point_x - center_x, point_y - center_y)
                         for point_x, point_y in corners(tile))
            radius = math.ceil((needed + 0.001) * 1000) / 1000
            radius = f32(float(f"{radius:.6f}"))
            if not 0 < radius < MAX_RADIUS:
                raise ValueError("cannot cover this lot with <=64 circles of radius <400 m")
            if radius < needed:
                raise ValueError("float32 rounding invalidated a tile certificate")
            circles.append((center_x, center_y, radius))
            tiles.append(tile)
    return circles, tiles


def make_area(half, center=(0.0, 0.0), platform=None):
    if not math.isfinite(half) or half <= 0:
        raise ValueError("half-width must be finite and positive")
    center_x, center_y = center
    lot = (center_x - half, center_y - half, center_x + half, center_y + half)
    rectangles = [lot]
    if platform is not None:
        validate_rect(platform)
        if not (lot[0] <= platform[0] and lot[1] <= platform[1] and
                lot[2] >= platform[2] and lot[3] >= platform[3]):
            rectangles.append(tuple(platform))
    for rect in rectangles:
        validate_rect(rect)
    if len(rectangles) == 1:
        grids = [(8, 8)]
    else:
        candidates = []
        for side in range(1, 8):
            remaining = MAX_CIRCLES - side * side
            for columns in range(1, remaining + 1):
                for rows in range(1, remaining // columns + 1):
                    lot_radius = math.hypot(half / side, half / side)
                    platform_radius = math.hypot((platform[2] - platform[0]) / (2 * columns),
                                                 (platform[3] - platform[1]) / (2 * rows))
                    score = (max(lot_radius, platform_radius), -(side * side + columns * rows),
                             side, columns, rows)
                    candidates.append((score, [(side, side), (columns, rows)]))
        grids = min(candidates)[1]
    circles = []
    tiles = []
    overshoot = 0.0
    for rect, (columns, rows) in zip(rectangles, grids):
        new_circles, new_tiles = tile_circles(rect, columns, rows)
        for center_x, center_y, radius in new_circles:
            nearest_side = min(center_x - rect[0], center_y - rect[1],
                               rect[2] - center_x, rect[3] - center_y)
            outside_distance = math.hypot(max(rect[0] - center_x, 0, center_x - rect[2]),
                                          max(rect[1] - center_y, 0, center_y - rect[3]))
            circle_overshoot = outside_distance + radius if outside_distance else radius - nearest_side
            overshoot = max(overshoot, circle_overshoot)
        circles.extend(new_circles)
        tiles.extend(new_tiles)
    if len(circles) > MAX_CIRCLES:
        raise ValueError("circle budget exceeded")
    extent = (min(center_x - radius for center_x, _, radius in circles),
              min(center_y - radius for _, center_y, radius in circles),
              max(center_x + radius for center_x, _, radius in circles),
              max(center_y + radius for _, center_y, radius in circles))
    return {"circles": circles, "tiles": tiles, "rectangles": rectangles,
            "grids": grids, "coverage_percent": 100.0,
            "max_overshoot": overshoot, "extent": extent}


def render(area, filename):
    lines = ["# TCS lot: metres in stamp coordinates; generated by make_tcs_area.py",
             f"# tcs source: {filename}"]
    for label, rect in zip(("lot", "platform"), area["rectangles"]):
        lines.append(f"# tcs {label}: " + " ".join(f"{value:.6f}" for value in rect))
    qualifier = "exact" if len(area["rectangles"]) == 1 else "upper bound for union"
    lines.append(f"# Coverage: 100.000000% (tile-corner certificate after float32 conversion)")
    lines.append(f"# Max overshoot: {area['max_overshoot']:.6f} m ({qualifier})")
    lines.append("# Circle bounds: " + " ".join(f"{value:.6f}" for value in area["extent"]))
    for center_x, center_y, radius in area["circles"]:
        lines.append(f"circle {center_x:.6f} {center_y:.6f} {radius:.6f}")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--half", "--half-width", type=finite, required=True, help="square half-width in metres")
    parser.add_argument("--center", type=finite, nargs=2, default=(0.0, 0.0), metavar=("X", "Y"))
    parser.add_argument("--platform", type=finite, nargs=4, metavar=("XMIN", "YMIN", "XMAX", "YMAX"),
                        help="additional rectangle, in absolute stamp coordinates")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        area = make_area(args.half, args.center, args.platform)
    except (ValueError, OverflowError) as error:
        parser.error(str(error))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="\n") as output:
        output.write(render(area, args.output.name))
    print(f"{args.output}: {len(area['circles'])}/64 circles; grids={area['grids']}")
    print(f"coverage={area['coverage_percent']:.6f}% (analytic, float32 tile-corner certificate)")
    qualifier = "exact" if len(area["rectangles"]) == 1 else "upper bound for union"
    print(f"max_overshoot={area['max_overshoot']:.6f} m ({qualifier})")
    print("extent xmin ymin xmax ymax=" + " ".join(f"{value:.6f}" for value in area["extent"]))


if __name__ == "__main__":
    main()
