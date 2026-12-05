"""Indoor lights for a ported map: native HD2 light units placed in the stamp. The game's own sun and sky stay the only
outdoor light (nothing of CS2's sun or its baked lighting is carried over), so the map follows the game's time of day.

CS2 lights its interiors mostly with baked bounce light (lightmaps); its compiled entity lump keeps only the light
entities (de_dust2: 25 light_rect, 4 light_barn, 2 light_omni2, 1 light_environment = the sun). Two kinds of light go in:

  cs2    every CS2 light entity under a roof (a collision face within ROOF_MAX above it). The ones out in the open are
         CS2's bounce cards and sky fills, stand-ins for the sun's bounce; the game's sun does that job, so they stay out.
         Colour = CS2 colour (sRGB -> linear) x lumens / pi x CS2_SCALE; range = CS2 range (inches -> m), at most
         RANGE_MAX.
  fill   what the lightmap gave the covered floors: one soft light per FILL_STEP grid cell of covered floor (an
         up-facing collision face with a down-facing one 2..FILL_GAP m above it), FILL_HEIGHT over the floor, warm
         (sunlit sand bounce), FILL_RANGE. These are constant: they do not dim at night.

Light unit: a copy of the game's content/env_ship/shiplight (976 bytes: no mesh, no GPU data, one root node, one omni
light on it). Its two references (+0x10 geometry group ddf83b892394e370, the whole ship's, 200 MB of GPU data; +0x18
material core/units/light) are cleared: the game's mission light units (habs_lamp_wall_01, ...) have both 0.
Light record (HD2SDK stingray/unit.py Light, 112 bytes) at the LightList offset + 16:
  +0x00 name  +0x04 node  +0x08 colour f32 x3  +0x14 intensity  +0x18 falloff start  +0x1C falloff end
  +0x20 falloff exponent  +0x24 start angle  +0x28 end angle  +0x2C ?  +0x30 shadow bias  +0x34 5 x f32
  +0x48 flags u8 (0x1 shadow, 0x2 disabled, 0x4 indirect, 0x10 volumetric, 0x40 direct; the template 0x60)
  +0x4C type u32 (0 omni, 1 spot, 2 box, 3 directional)
Game scale for the colour (luminous intensity, about candela): mission lamps 395 (habs_lamp_wall_01, 10 m) to
2900 (base_light_01_head_01, 12 m); the ship's ceiling lights 82 (4.5 m).

  lights(game) -> ([(unit hash, (x, y, z) stamp coordinates)], [(type, name, main, stream, gpu)])
"""
import math, os, re, struct, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "..", "..", "analysis"))
import hd2data as hd
import remake

TEMPLATE = "content/env_ship/shiplight"
INCH = 0.0254
CS2_SCALE = 1.0        # x lumens / pi
RANGE_MAX = 25.0
ROOF_MAX = 15.0        # a CS2 light counts as indoor if a collision face lies within this above it
FILL = True
FILL_STEP = 5.0        # one fill light per covered cell of this size (m)
FILL_GAP = 8.0         # covered: a ceiling 2..FILL_GAP m over the floor (12 took in a sealed 12 m hall east of CT)
FILL_HEIGHT = 2.4      # over the floor (at most 70 % of the way to the ceiling)
FILL_COLOUR = (1.0, 0.80, 0.58)   # linear; sunlit sand bounce
FILL_CD = 80.0
FILL_RANGE = 8.0
FLAGS = 0x60


def srgb_to_linear(c):
    c = np.asarray(c, dtype=np.float64) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def cs2_lights(path):
    """The light entities of a CS2 compiled entity lump (Source2Viewer's decompiled .vents), sun excluded."""
    text = open(path, encoding="utf-8", errors="replace").read()
    out, seen = [], set()
    for block in re.split(r"^====\d+====$", text, flags=re.M):
        kv = dict(re.findall(r"^(\S+)\s+(.*)$", block, flags=re.M))
        cls = kv.get("classname", "").strip('"')
        if not cls.startswith("light_") or cls == "light_environment" or kv.get("enabled", "true") != "true":
            continue
        vec = lambda k: [float(x) for x in kv[k].strip("[] ").split(",")]
        origin = vec("origin")
        key = (cls, tuple(round(v, 1) for v in origin))
        if key in seen:      # de_dust2 has one light_rect twice
            continue
        seen.add(key)
        out.append(dict(cls=cls, origin=origin, colour=vec("color")[:3], lumens=float(kv.get("brightness_lumens", "0").strip('"')),
                        range=float(kv.get("range", "0")) * INCH))
    return out


def src_to_stamp(o):
    """CS2 map coordinates (inches) -> stamp coordinates; Source2Viewer's glTF has (x, y, z) = (y, z, x) * 0.0254
    (checked with the sun's node and the spawn points, 2026-12-05)."""
    o = np.atleast_2d(np.asarray(o, dtype=np.float64)) * INCH
    return remake.to_hd2(np.c_[o[:, 1], o[:, 2], o[:, 0]])


class Columns:
    """Vertical-line queries against the map's collision triangles (stamp coordinates, z up)."""
    CELL = 2.0

    def __init__(self):
        remake.frame()
        ps = [p for p in remake._cache["phys"] if p["mesh"] not in remake.SKIP]
        T = np.concatenate([remake.to_hd2(p["pos"])[p["idx"]] for p in ps])
        n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        keep = np.abs(n[:, 2]) > 1e-9
        self.T, self.nz = T[keep], np.sign(n[keep, 2])
        lo = np.floor(self.T[:, :, :2].min(1) / self.CELL).astype(np.int64)
        hi = np.floor(self.T[:, :, :2].max(1) / self.CELL).astype(np.int64)
        self.cells = {}
        for i in range(len(self.T)):
            for cx in range(lo[i, 0], hi[i, 0] + 1):
                for cy in range(lo[i, 1], hi[i, 1] + 1):
                    self.cells.setdefault((cx, cy), []).append(i)
        self.cells = {k: np.array(v) for k, v in self.cells.items()}

    def hits(self, x, y):
        """[(z, +1 up-facing | -1 down-facing)] where the vertical line through (x, y) crosses a triangle, sorted by z."""
        ix = self.cells.get((int(math.floor(x / self.CELL)), int(math.floor(y / self.CELL))))
        if ix is None:
            return []
        T = self.T[ix]
        a, b, c = T[:, 0], T[:, 1], T[:, 2]
        d1 = (b[:, 0] - a[:, 0]) * (y - a[:, 1]) - (b[:, 1] - a[:, 1]) * (x - a[:, 0])
        d2 = (c[:, 0] - b[:, 0]) * (y - b[:, 1]) - (c[:, 1] - b[:, 1]) * (x - b[:, 0])
        d3 = (a[:, 0] - c[:, 0]) * (y - c[:, 1]) - (a[:, 1] - c[:, 1]) * (x - c[:, 0])
        inside = ((d1 >= 0) & (d2 >= 0) & (d3 >= 0)) | ((d1 <= 0) & (d2 <= 0) & (d3 <= 0))
        if not inside.any():
            return []
        T, s = T[inside], self.nz[ix][inside]
        n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        z = T[:, 0, 2] - (n[:, 0] * (x - T[:, 0, 0]) + n[:, 1] * (y - T[:, 0, 1])) / n[:, 2]
        o = np.argsort(z)
        return list(zip(z[o].tolist(), s[o].tolist()))


def fill_points(col):
    x0, x1, y0, y1 = remake.footprint()
    pts = []
    for x in np.arange(x0 + FILL_STEP / 2, x1, FILL_STEP):
        for y in np.arange(y0 + FILL_STEP / 2, y1, FILL_STEP):
            h = col.hits(x, y)
            for (zf, sf), (zc, sc) in zip(h, h[1:]):
                if sf > 0 and sc < 0 and 2.0 <= zc - zf <= FILL_GAP:
                    pts.append((float(x), float(y), zf + min(FILL_HEIGHT, 0.7 * (zc - zf))))
    return pts


def light_unit(template, colour, falloff_end):
    u = bytearray(template)
    struct.pack_into("<QQ", u, 0x10, 0, 0)
    ll = struct.unpack_from("<I", u, 0x38)[0]
    assert struct.unpack_from("<I", u, ll)[0] == 1
    r = ll + 16
    struct.pack_into("<3f", u, r + 0x08, *colour)
    struct.pack_into("<f", u, r + 0x18, 0.0)
    struct.pack_into("<f", u, r + 0x1C, falloff_end)
    u[r + 0x48] = FLAGS
    struct.pack_into("<I", u, r + 0x4C, 0)
    return bytes(u)


def lights(game, ents):
    U = hd.TYPE["unit"]
    template = game.read(U, hd.h64(TEMPLATE), 0)
    assert template is not None and len(template) == 976, "template light unit missing"
    col = Columns()
    place, res = [], []
    kept = skipped = 0
    for k, L in enumerate(cs2_lights(ents)):
        p = src_to_stamp(L["origin"])[0]
        roof = [z for z, _ in col.hits(p[0], p[1]) if p[2] - 0.3 < z < p[2] + ROOF_MAX]
        if not roof:
            skipped += 1
            print(f"  light {L['cls']} at {p.round(1)}: open sky, left out ({L['lumens']:.0f} lm)")
            continue
        rgb = srgb_to_linear(L["colour"]) * L["lumens"] / math.pi * CS2_SCALE
        rng = min(max(L["range"], 2.0), RANGE_MAX)
        name = f"content/{remake.TAG}/lights/cs2_{k}"
        h = int(hd.h64(name), 16)
        res.append((U, f"{h:016x}", light_unit(template, rgb, rng), b"", b""))
        place.append((h, tuple(float(v) for v in p)))
        kept += 1
        print(f"  light {L['cls']} at {p.round(1)}: colour {rgb.round(1)}, range {rng:.1f} m")
    nf = 0
    if FILL:
        pts = fill_points(col)
        name = f"content/{remake.TAG}/lights/fill"
        h = int(hd.h64(name), 16)
        res.append((U, f"{h:016x}", light_unit(template, np.array(FILL_COLOUR) * FILL_CD, FILL_RANGE), b"", b""))
        place += [(h, p) for p in pts]
        nf = len(pts)
    print(f"  lights: {kept} CS2 lights under a roof ({skipped} in the open left out), {nf} fill lights")
    return place, res


if __name__ == "__main__":
    remake.configure(sys.argv[1] if len(sys.argv) > 1 else "dust2hq")
    game = hd.DataDir(os.environ.get("HD2_GAME_DATA", r"F:\Game\A\HD2\HellForgev5\game\data"))
    ents = os.path.join(remake.ROOT, "ents", "maps", remake.MAPS[remake.MAP]["map"], "entities", "default_ents.vents")
    place, res = lights(game, ents)
    print(len(place), "placements,", len(res), "units")
