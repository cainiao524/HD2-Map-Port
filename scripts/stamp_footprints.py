"""Stamp footprints (generated_stamp_settings) and their registrations (generated_location_groups), build 25480438.

  python -I stamp_footprints.py <decrypted dl_bin folder> summary          table: registration set x map type
  python -I stamp_footprints.py <decrypted dl_bin folder> <key hex> [...]  one stamp: shape, memory offsets, registrations

The folder holds the decrypted current dl_bins (darkfluid-port 0.9.0 wrote them to hd2_old/20240601/dec/current).
Names: stamp_names_25480438.txt next to this file (key -> packages/generated/stamps/<name>), optional.

generated_stamp_settings.dl_bin: one LDLD instance (StampHashMap), data at 0x18: {offset 0x10, count 0x1000}, a hash map
of 4096 slots x 0x70 = u64 key + Stamp (0x68). Slot = key & 0xFFF, linear probing (empty slot key 0). Stamp (names from
FileDiver datalibrary/zone_settings.go): +0x00 circles {x, y, r, flattening, flatten u8} 0x14; +0x10 rectangles {x, y,
half x, half y, rotation rad, flattening, flatten u8} 0x1C; +0x20 entry points 0xC; +0x30 splines 0x20; +0x40 extensions
0x38; +0x50 proxies 0x30; +0x60 u8 rotation type, +0x61 u8 flags. In memory the whole file (header included) sits at a
64 KB aligned address with the offsets turned into pointers, so record address = base + file offset.

generated_location_groups.dl_bin: LevelGenerationLocation instances (0x38: id, u32, f32, u32 4, u32 6, f32 90, f32 130,
u32 max count, u8 LocationFlags, +0x28 groups) -> LevelGenerationLocationGroup (0x18: id, +8 LocationStampInfo[]) ->
LocationStampInfo 0x1C8 (key at +8; offsets here are the struct's, the same in memory). +0xD8 radius, +0xDC centre,
+0xE4 radius are 0 in the file: the game fills them with the bounding radius about the stamp origin (ICBM 49.7,
TCS+ 186.5, drills 51.8 / 84.6 in darkfluid-port logs; computed here as `bound`).
"""
import collections, math, os, struct, sys

LOCATION_SETS = {
    "f28cfc63": "objectives", "495d456d": "enemy bases", "832b6beb": "POI", "65bf7446": "caches",
    "6791752a": "extraction", "417ca3d9": "magma crossing", "a29b3765": "a29b3765 (?)", "af13d778": "af13d778 (?)",
    "e97abf26": "e97abf26 (one)", "e6f9311b": "e6f9311b (one)", "3823ed6d": "3823ed6d (one)", "a7463c95": "a7463c95 (one)",
    "54d7d238": "54d7d238 (empty)", "11c5e9a9": "11c5e9a9 (253 m)"}
MAP_FLAG = {0: "wild", 1: "defend-horde", 2: "colony", 3: "city", 5: "factory"}


def stamps(folder):
    b = open(os.path.join(folder, "generated_stamp_settings.dl_bin"), "rb").read()
    d = b[0x18:]
    off0, cnt = struct.unpack_from("<qQ", d, 0)

    def arr(o, size):
        off, c = struct.unpack_from("<qQ", d, o)
        return [] if off < 0 or c == 0 else [off + size * i for i in range(c)]
    out = {}
    for i in range(cnt):
        o = off0 + i * 0x70
        key = struct.unpack_from("<Q", d, o)[0]
        if not key:
            continue
        h = o + 8
        out[key] = dict(
            slot=i, file_off=0x18 + h,
            circles=[struct.unpack_from("<4f?", d, p) for p in arr(h, 0x14)],
            circles_off=[0x18 + p for p in arr(h, 0x14)][:1],
            rects=[struct.unpack_from("<6f?", d, p) for p in arr(h + 0x10, 0x1C)],
            rects_off=[0x18 + p for p in arr(h + 0x10, 0x1C)][:1],
            entries=len(arr(h + 0x20, 0xC)), splines=len(arr(h + 0x30, 0x20)), extensions=len(arr(h + 0x40, 0x38)),
            proxies=len(arr(h + 0x50, 0x30)), rotation=d[h + 0x60], flags=d[h + 0x61])
    return out


def bound(s):
    r = 0.0
    for c in s["circles"]:
        r = max(r, math.hypot(c[0], c[1]) + c[2])
    for q in s["rects"]:  # rotation is 0 on every registered stamp
        r = max(r, math.hypot(abs(q[0]) + q[2], abs(q[1]) + q[3]))
    return r


def registrations(folder):
    b = open(os.path.join(folder, "generated_location_groups.dl_bin"), "rb").read()
    n, o, out = struct.unpack_from("<I", b, 0)[0], 4, []
    for _ in range(n):
        size = struct.unpack_from("<I", b, o + 12)[0]
        base = o + 24
        lid = struct.unpack_from("<I", b, base)[0]
        goff, gc = struct.unpack_from("<qQ", b, base + 0x28)
        for g in range(gc if goff >= 0 else 0):
            go = base + goff + 0x18 * g
            gid = struct.unpack_from("<I", b, go)[0]
            io, ic = struct.unpack_from("<qQ", b, go + 8)
            for k in range(ic if io >= 0 else 0):
                s = base + io + 0x1C8 * k

                def lst(at, fmt):
                    off, c = struct.unpack_from("<qQ", b, s + at)
                    z = struct.calcsize(fmt)
                    return [] if off < 0 or not c else [struct.unpack_from(fmt, b, base + off + z * i)[0] for i in range(c)]
                out.append(dict(
                    set=f"{lid:08x}", group=f"{gid:08x}", key=struct.unpack_from("<Q", b, s + 8)[0],
                    levels=struct.unpack_from("<H", b, s + 0x60)[0], mission_tags=lst(0xC0, "<B"), race=b[s + 0xE8],
                    satellites=[f"{x:08x}" for x in lst(0x100, "<I")], u110=b[s + 0x110],
                    sub=struct.unpack_from("<II", b, s + 0x134), clearance=struct.unpack_from("<f", b, s + 0x148)[0],
                    guard=b[s + 0x15F], flags=struct.unpack_from("<H", b, s + 0x160)[0], map_flag=b[s + 0x190]))
        o = base + size
    return out


def map_kind(r):
    m = MAP_FLAG.get(r["map_flag"], str(r["map_flag"]))
    if r["map_flag"] == 2:
        m += " inside" if r["sub"][0] == 24 else " outside"
    elif r["map_flag"] in (3, 5):
        m += " lot" if r["sub"][0] in (7, 8, 9, 10) else (" edge" if r["sub"][1] == 7 else "")
    return m


def names():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stamp_names_25480438.txt")
    if not os.path.exists(p):
        return {}
    return {int(a, 16): b for a, b in (l.split() for l in open(p) if l.strip() and not l.startswith("#"))}


def shape_text(s):
    c = ", ".join(f"({x:.0f},{y:.0f}) r{r:.0f}" for x, y, r, *_ in s["circles"][:6]) + (" ..." if len(s["circles"]) > 6 else "")
    q = ", ".join(f"{2 * hx:.0f}x{2 * hy:.0f} at ({x:.0f},{y:.0f})" for x, y, hx, hy, *_ in s["rects"])
    return f"{len(s['circles'])} circles [{c}]; {len(s['rects'])} rects [{q}]"


def main():
    folder = sys.argv[1]
    S, R, N = stamps(folder), registrations(folder), names()
    if sys.argv[2:] == ["summary"]:
        rows = collections.defaultdict(list)
        for r in R:
            if r["key"] in S:
                rows[(LOCATION_SETS.get(r["set"], r["set"]), map_kind(r))].append(r)
        print("set | map | n | circle-only / rect-only / both | bound min-median-max m | rect sizes | clearance")
        for (st, m), v in sorted(rows.items()):
            sh = [S[r["key"]] for r in v]
            b = sorted(bound(s) for s in sh)
            co = sum(1 for s in sh if s["circles"] and not s["rects"])
            ro = sum(1 for s in sh if s["rects"] and not s["circles"])
            sizes = sorted({f"{2 * q[2]:.0f}x{2 * q[3]:.0f}" for s in sh for q in s["rects"]})
            clr = dict(collections.Counter(r["clearance"] for r in v))
            print(f"{st} | {m} | {len(v)} | {co}/{ro}/{len(v) - co - ro} | {b[0]:.0f}-{b[len(b) // 2]:.0f}-{b[-1]:.0f} | "
                  f"{' '.join(sizes[:8])}{' ...' if len(sizes) > 8 else ''} | {clr}")
        return
    for a in sys.argv[2:]:
        k = int(a, 16)
        s = S.get(k)
        print(f"== {k:016x} {N.get(k, '')}")
        if not s:
            print("   not in generated_stamp_settings"); continue
        print(f"   slot {s['slot']:#x}, key at file +{s['file_off'] - 8:#x}, shape header at +{s['file_off']:#x} "
              f"(memory: 64 KB aligned base + same offset)")
        print(f"   {shape_text(s)}; bound {bound(s):.1f} m; entries {s['entries']} splines {s['splines']} "
              f"extensions {s['extensions']} proxies {s['proxies']} rotation {s['rotation']}")
        if s["rects_off"]:
            print(f"   first rectangle at file +{s['rects_off'][0]:#x} (64 KB boundary + {s['rects_off'][0] & 0xFFFF:#x})")
        if s["circles_off"]:
            print(f"   first circle at file +{s['circles_off'][0]:#x}")
        for r in R:
            if r["key"] == k:
                print(f"   registered: set {r['set']} ({LOCATION_SETS.get(r['set'], '?')}) group {r['group']}: {map_kind(r)}, "
                      f"map flag {r['map_flag']}, subregion {r['sub'][0]}/{r['sub'][1]}, clearance {r['clearance']:g}, "
                      f"guard {r['guard']}, race {r['race']}, mission tags {r['mission_tags']}, levels {r['levels']:#x}")


if __name__ == "__main__":
    main()
