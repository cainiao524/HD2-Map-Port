"""fy_iceworld's own materials and textures for HELLDIVERS 2, made the way the Firing Range mod (codex.firing-range
1.2.9) makes its custom ones.

Texture resource (Firing Range c0249ea9fa82fb43): main = a 0xC0-byte Stingray header (u32 fce7da44, u32 0, u32 ffffffff,
zeros: not streamed) + a DX10 DDS header (148 bytes); the pixels, the full mip chain (FULL_MIPS), in .gpu_resources. Colour maps are BC3 sRGB (DXGI 78).

Material resource (Firing Range 0a1066776d814182, 576 bytes): a copy of game material dfbaf36114e49b30 with +0x18 the
parent (that material), 7 texture slots (ids at +0x88, u64 textures at +0xA4): slot 0 1d57dcf3 normal (BC3 linear),
slot 2 848ba63b colour (BC3 sRGB). We copy the Firing Range material, put our colour map in slot 2 and the parent's own
1x1 defaults in the others it changed (0 and 4). Meshes drawn with it use the Firing Range vertex layout: colour RGBA8,
position f32x3, normal (0x1e), uv0..uv2 f32x2 (44 bytes).

  resources(game, fr) -> ({cs material name: material hash}, [(type, name, main, stream, gpu), ...])
"""
import io, json, os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "..", "..", "analysis"))
from PIL import Image
import glb_shapes as gs
import hd2data as hd

EXTRACTED = os.path.join(HERE, "..", "extracted", "glb", "maps", "fy_iceworld")
FR_DATA = os.path.join(HERE, "..", "reference", "firing-range-1.2.9", "data")
FR_MATERIAL = "0a1066776d814182"
FR_TEXTURE = "c0249ea9fa82fb43"
PARENT = "dfbaf36114e49b30"
SLOT_COLOUR, SLOTS_DEFAULT = 2, (0, 4)
SLOT_NORMAL = 0
MAX_SIZE = 2048
FULL_MIPS = True     # write the full mip chain (2026-12-04); the first three maps were built with one mip
DXGI_BC3_SRGB = 78
DXGI_BC3_UNORM = 77

# Alpha-cut (MASK) materials: a copy of the game's plantationbox_6m_01_foliage (86e404abeb7af428), a child of the
# foliage master 2d75cc65d25ef565 (OpacityThreshold, FuzzColor, NormalPullUp, SsThickness...; its units use our vertex
# layout: colour, position, normal, uv). 3 texture slots, ids at +0x88, u64 textures at +0x94, in this order:
#   Tex2 (BC7 in the game): data, R 255, G ~200, B ~AO, A the opacity mask
#   Tex0 (BC3 UNORM 77):    colour RGB, A the opacity mask
#   Tex1 (BC5 83):          normal
FOLIAGE_MASTER = "2d75cc65d25ef565"
FOLIAGE_TEMPLATE = "86e404abeb7af428"   # content/env_super_earth/habs/utilities/materials/plantationbox_6m_01_foliage
FOLIAGE_SLOT_DATA, FOLIAGE_SLOT_COLOUR, FOLIAGE_SLOT_NORMAL = 0, 1, 2


def pow2(n):
    p = 4
    while p * 2 <= n:
        p *= 2
    return p


def texture(png, header_from, normal=False, dxgi=None, keep_alpha=False):
    """normal: a tangent-space normal map, BC3 linear, alpha 151 like the parent's default (128, 128, 255, 151), or
    the map's own alpha with keep_alpha (the parent's slot is NormalXyAoRoughMap: A is roughness, as CS2 keeps it in
    its normal maps' alpha). png may also be a PIL image; dxgi overrides the DXGI format written in the header (the
    pixels are BC3 either way)."""
    im = (png if isinstance(png, Image.Image) else Image.open(png)).convert("RGBA")
    if normal and not keep_alpha:
        r, g, b, _ = im.split()
        im = Image.merge("RGBA", (r, g, b, Image.new("L", im.size, 151)))
    w, h = min(MAX_SIZE, pow2(im.width)), min(MAX_SIZE, pow2(im.height))
    if (w, h) != im.size:
        im = im.resize((w, h), Image.LANCZOS)
    # FULL_MIPS: the whole chain down to 1x1 (each level at least one 4x4 block), as the game's non-streamed textures
    # carry it (Firing Range 7ac0a9ca7c966370: 2048^2, 12 mips, header 44dae7fc 0 ffffffff, all of it in .gpu_resources).
    # A one-mip texture under a streaming header crashed a cbble pack at boot (exe+0x5670b4).
    levels, mw, mh = [], w, h
    while True:
        lv = im if (mw, mh) == (w, h) else im.resize((mw, mh), Image.LANCZOS)
        bio = io.BytesIO()
        lv.save(bio, "DDS", pixel_format="BC3")
        dds = bio.getvalue()
        assert dds[84:88] == b"DX10"
        levels.append(dds[148:])
        assert len(levels[-1]) == max(1, mw // 4) * max(1, mh // 4) * 16, (len(levels[-1]), mw, mh)
        if not FULL_MIPS or (mw, mh) == (1, 1):
            break
        mw, mh = max(1, mw // 2), max(1, mh // 2)
    blocks = b"".join(levels)
    i = header_from.find(b"DDS ")
    head = bytearray(header_from[:i + 148])
    assert head[:12] == bytes.fromhex("44dae7fc00000000ffffffff"), "not a non-streamed texture header"
    struct.pack_into("<III", head, i + 12, h, w, 0)
    struct.pack_into("<I", head, i + 28, len(levels))           # mips
    struct.pack_into("<I", head, i + 128, dxgi or (DXGI_BC3_UNORM if normal else DXGI_BC3_SRGB))
    return bytes(head), blocks, (w, h)


def colour_maps():
    js, _ = gs.load(os.path.join(EXTRACTED, "world.glb"))
    out = {}
    for m in js["materials"]:
        t = m.get("pbrMetallicRoughness", {}).get("baseColorTexture")
        if t is not None:
            out[m["name"]] = js["images"][js["textures"][t["index"]]["source"]]["uri"]
    return out


def resources(game, fr):
    T, M = hd.TYPE["texture"], hd.TYPE["material"]
    fr_mat = fr.read(M, FR_MATERIAL, 0)
    fr_tex = fr.read(T, FR_TEXTURE, 0)
    parent = game.read(M, PARENT, 0)
    ns = struct.unpack_from("<I", parent, 0x40)[0]
    p_tex = struct.unpack_from(f"<{ns}Q", parent, 0x88 + 4 * ns)
    res, mats = [], {}
    # the parent and every texture our materials point at, so they are there whatever the mission loads
    deps = {PARENT: M}
    for slot in range(ns):
        deps[f"{p_tex[slot]:016x}"] = T
    for name, typ in deps.items():
        res.append((typ, name, *(game.read(typ, name, p) or b"" for p in range(3))))
    for cs_name, png in sorted(colour_maps().items()):
        tname = f"content/iceworld/textures/{cs_name}"
        th = hd.h64(tname)
        head, blocks, size = texture(os.path.join(EXTRACTED, png), fr_tex)
        res.append((T, th, head, b"", blocks))
        mat = bytearray(fr_mat)
        struct.pack_into("<Q", mat, 0x88 + 4 * ns + 8 * SLOT_COLOUR, int(th, 16))
        for slot in SLOTS_DEFAULT:
            struct.pack_into("<Q", mat, 0x88 + 4 * ns + 8 * slot, p_tex[slot])
        mh = hd.h64(f"content/iceworld/materials/{cs_name}")
        res.append((M, mh, bytes(mat), b"", b""))
        mats[cs_name] = int(mh, 16)
        print(f"  material {cs_name}: {mh}, colour {png} -> {size[0]}x{size[1]} BC3 sRGB ({len(blocks)} B)")
    return mats, res


if __name__ == "__main__":
    game = hd.DataDir(os.environ.get("HD2_GAME_DATA", r"F:\Game\A\HD2\HellForgev5\game\data"))
    fr = hd.DataDir(os.path.abspath(FR_DATA), files=[os.path.join(os.path.abspath(FR_DATA), "0dff5200594e867f.patch_0")])
    mats, res = resources(game, fr)
    print(len(mats), "materials,", len(res), "resources")
