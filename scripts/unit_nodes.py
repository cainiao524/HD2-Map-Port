"""Add nodes (transforms) to a HELLDIVERS 2 unit resource, so physics actors with those names get built.

A unit builds only the physics actors whose name (actor record +0) is one of its node names (tested on the bridge
war table, 2026-12-03). The node table is the TransformInfo section (HD2SDK stingray/unit.py, TransformInfo):

  u32 count, 12 bytes pad
  count x 64  local transform: 3x3 rotation (36), position (12), scale (12), f32 0
  count x 64  world matrix 4x4 (row-major, translation in the last row)
  count x 4   u16 1 (0 for the root), u16 parent index
  count x 4   u32 name hash (murmur64 >> 32)

New nodes go at the end (existing indices stay), with identity transforms under `parent`. Every section after
TransformInfo moves by the growth and the header offsets follow, as convert_unit.py does for the LOD list.

  add_nodes(unit_main, [name_hash, ...], parent=0) -> new unit main
  read_nodes(unit_main) -> [(name_hash, parent)]
"""
import os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "analysis"))
import convert_unit as cu

IDENT_LOCAL = struct.pack("<9f3f3ff", 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 1, 1, 0)
IDENT_WORLD = struct.pack("<16f", 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)


def _layout(u, t):
    n = struct.unpack_from("<I", u, t)[0]
    base = t + 16
    return n, base, base + 64 * n, base + 128 * n, base + 132 * n, base + 136 * n


def read_nodes(u):
    h = cu.read_header(u)
    n, lt, wm, ent, nm, end = _layout(u, h["TransformInfo"])
    parents = struct.unpack_from(f"<{2 * n}H", u, ent)[1::2]
    return list(zip(struct.unpack_from(f"<{n}I", u, nm), parents))


def add_nodes(u, names, parent=0):
    h = cu.read_header(u)
    t = h["TransformInfo"]
    if not t:
        raise ValueError("unit has no TransformInfo")
    n, lt, wm, ent, nm, end = _layout(u, t)
    old_end = cu.section_end(h, len(u), "TransformInfo")
    if end > old_end:
        raise ValueError("node table runs past its section")
    have = set(struct.unpack_from(f"<{n}I", u, nm))
    if have & set(names) or len(set(names)) != len(names):
        raise ValueError("node names clash")
    k = len(names)
    sec = bytearray(struct.pack("<I", n + k) + u[t + 4:t + 16])
    sec += u[lt:wm] + IDENT_LOCAL * k
    sec += u[wm:ent] + IDENT_WORLD * k
    sec += u[ent:nm] + struct.pack("<HH", 1, parent) * k
    sec += u[nm:end] + struct.pack(f"<{k}I", *names)
    sec += b"\0" * (-len(sec) % 16)
    delta = len(sec) - (old_end - t)
    out = bytearray(u[:t] + bytes(sec) + u[old_end:])
    for f in cu.OFFSET_FIELDS:
        o, fmt = cu.FIELD_AT[f]
        v = h[f]
        if v and v > t:
            struct.pack_into("<" + fmt, out, o, v + delta)
    return bytes(out)


if __name__ == "__main__":
    sys.path.insert(0, os.path.join(HERE, "..", "..", "analysis"))
    import hd2data as hd
    d = hd.DataDir(os.environ.get("HD2_GAME_DATA", r"F:\Game\A\HD2\HellForgev5\game\data"))
    u = d.read(hd.TYPE["unit"], sys.argv[1] if len(sys.argv) > 1 else "3b9bcf29e38da0a6", 0)
    v = add_nodes(u, [0x11111111, 0x22222222])
    print(len(u), "->", len(v), read_nodes(v)[-3:])
    h0, h1 = cu.read_header(u), cu.read_header(v)
    for f in cu.OFFSET_FIELDS:
        if h0[f]:
            a, b = h0[f], h1[f]
            ea, eb = cu.section_end(h0, len(u), f), cu.section_end(h1, len(v), f)
            if f != "TransformInfo":
                assert u[a:ea] == v[b:eb], f
    print("all other sections identical after the move")
