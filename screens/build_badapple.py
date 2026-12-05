"""Bad Apple!! on HELLDIVERS 2 screens (build 25480438): encode an MP4 as Bink 2 and pack the HellForge test pack.

  python -I screens/build_badapple.py encode <in.mp4> <out.bk2> --rad <radvideo64.exe> [--ffmpeg <ffmpeg.exe>]
                                                                 [--height 720]
  python -I screens/build_badapple.py check <file.bk2>
  python -I screens/build_badapple.py pack <badapple.bk2> [--out screens/dist/BadApple-TV]

encode: ffmpeg scales the source to <height> (720 by default; the game's videos are 1920x1080, and hd2-intro-modder
found smaller than 720p shows corrupted), pads it to 16:9 with black, fixes 30 fps and drops the audio (the game's
screen videos carry no audio track; their sound is Wwise), then RAD Video Tools' Bink 2 compressor
(radvideo64 bink2c ... /V6344) makes the .bk2. /V6344 gives the header flags 0x40012 every video of the game has;
RAD Video Tools 2026.11 writes 0x08040012 and hd2-intro-modder refuses that build (2025.05 and 2026.06 are known good).

pack: a HellForge pack (manifest.json + one folder per option, the community pack format):

  tutorial/eb875b898e74d189.patch_0   the training mission's TV video (bk2 7b554b4e5cde80b8,
                                       packages/generated/videos/video_tutorial_idle_flag)
  bridge/883e7f665951e165.patch_0     the five videos of packages/generated/videos/videos_ship_small
  beacon/e4d793e60c63aa56.patch_0     content/videos/stratagems/tank (the Lua screen's video; also the tank's preview
                                       in the stratagem list)
  beacon/9ba626afa44a3aa3.patch_0     the Bingus Shared Loader addon screens/addon/badapple_tv.lua

A video resource is a 16-byte main part (e9 03 00 00, then zeros: copied from the game's own resource and checked)
and the .bk2 file, unchanged, as its stream part. Resources in one patch that take the same video share its bytes.
Reads the game data in HD2_DATA (default F:/Game/A/HD2/HellForgev5/game/data); writes only under --out.
"""
import argparse, json, os, re, shutil, struct, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "analysis")); sys.path.insert(0, os.path.join(ROOT, "scripts"))  # project / HD2-Map-Port
import hd2data as hd  # noqa: E402

DATA = os.environ.get("HD2_DATA") or os.environ.get("HD2_GAME_DATA", r"F:\Game\A\HD2\HellForgev5\game\data")
FFMPEG = os.environ.get("FFMPEG", "ffmpeg")
BK2 = hd.h64("bk2")
LUA = hd.TYPE["lua"]
assert BK2 == "5ee65304478f8db5"
MAIN = bytes.fromhex("e903000000000000") + bytes(8)
GOOD_FLAGS = 0x40012
GUID = "b4d0a991-7e2c-4c55-9a64-0bada991e0ab"

TUTORIAL = ("eb875b898e74d189", ["7b554b4e5cde80b8"])
BRIDGE = ("883e7f665951e165", ["3901b94adf0487a5", "72f92b74e64f25fa", "77cdf8fc5e7995d6", "879ef32c8c87a872",
                               "99e6f63033a48f85"])
BEACON = ("e4d793e60c63aa56", [hd.h64("content/videos/stratagems/tank")])
BOOT = "9ba626afa44a3aa3"
ADDON = os.path.join(HERE, "addon", "badapple_tv.lua")


# --------------------------------------------------------------------------------------------------------- bk2 --
def bk2_info(data):
    """(width, height, frames, fps, flags, audio tracks) of a Bink 2 file, or ValueError."""
    if len(data) < 48 or data[:3] != b"KB2":
        raise ValueError("not a Bink 2 file (no KB2 magic)")
    size = struct.unpack_from("<I", data, 4)[0] + 8
    if size != len(data):
        raise ValueError(f"header says {size} bytes, file has {len(data)}")
    frames, = struct.unpack_from("<I", data, 8)
    w, h, fn, fd, flags, tracks = struct.unpack_from("<IIIIII", data, 20)
    return w, h, frames, fn / fd, flags, tracks


def check(path):
    data = open(path, "rb").read()
    w, h, frames, fps, flags, tracks = bk2_info(data)
    print(f"{path}: {data[:4].decode()} {w}x{h} {frames} frames {fps:.3f} fps ({frames / fps:.1f} s), flags {flags:#x}, "
          f"{tracks} audio track(s), {len(data) / 1e6:.1f} MB")
    problems = []
    if data[:4] != b"KB2n": problems.append(f"container {data[:4]!r}, the game's are KB2n")
    if flags != GOOD_FLAGS: problems.append(f"flags {flags:#x}, the game's are {GOOD_FLAGS:#x} (encode with /V6344)")
    if h < 720: problems.append(f"height {h} < 720 (hd2-intro-modder: smaller shows corrupted)")
    for p in problems: print("  PROBLEM:", p)
    return data, not problems


def encode(a):
    if not os.path.isfile(a.rad): sys.exit(f"no RAD Video Tools at {a.rad}")
    work = tempfile.mkdtemp(prefix="hd2_bink_")  # ASCII path: radvideo64 hangs on non-ASCII ones
    try:
        mid = os.path.join(work, "in.mp4")
        h = a.height
        vf = (f"scale=-2:{h}:flags=lanczos,pad=ceil({h}*16/9/2)*2:{h}:(ow-iw)/2:0:black,setsar=1,fps=30")
        cmd = [a.ffmpeg, "-hide_banner", "-y", "-i", a.input, "-vf", vf, "-an", "-c:v", "libx264", "-preset", "slow",
               "-crf", "10", "-pix_fmt", "yuv420p", mid]
        print(" ".join(cmd)); subprocess.run(cmd, check=True)
        out = os.path.join(work, "out.bk2")
        cmd = [a.rad, "bink2c", mid, out, "/V6344"]
        print(" ".join(cmd)); subprocess.run(cmd, check=True, timeout=7200)
        if not os.path.isfile(out): sys.exit("radvideo64 wrote no output")
        os.makedirs(os.path.dirname(os.path.abspath(a.output)), exist_ok=True)
        shutil.copyfile(out, a.output)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    _, ok = check(a.output)
    if not ok: sys.exit("the .bk2 does not match the game's videos")


# ------------------------------------------------------------------------------------------------------- patch --
def write_patch(path, resources, head):
    """patchwriter.write_patch's layout; a stream part given as the same bytes object as an earlier one shares it."""
    by_type = {}
    for typ, name, main, stream in resources:
        by_type.setdefault(int(typ, 16), {})[int(name, 16)] = (main, stream)
    types = list(by_type)
    nfiles = sum(len(v) for v in by_type.values())
    out_head = struct.pack("<IIII", 0xF0000011, len(types), nfiles, struct.unpack_from("<I", head, 12)[0]) + head[16:72]
    type_rows = b"".join(struct.pack("<QQQII", 0, t, len(by_type[t]), 16, 64) for t in types)
    main_at = len(out_head) + len(type_rows) + 80 * nfiles
    mains, streams, rows, shared, index = bytearray(), bytearray(), [], {}, 1
    for t in types:
        for name, (main, stream) in by_type[t].items():
            mains += b"\0" * ((-(main_at + len(mains))) % 16)
            m_off = main_at + len(mains); mains += main
            s_off = 0
            if stream:
                if id(stream) in shared:
                    s_off = shared[id(stream)]
                else:
                    s_off = (len(streams) + 63) // 64 * 64
                    streams += b"\0" * (s_off - len(streams)) + stream
                    shared[id(stream)] = s_off
            rows.append(struct.pack("<QQQQQQQIIIIII", name, t, m_off, s_off, 0, 0, 0, len(main), len(stream), 0, 16, 64,
                                    index))
            index += 1
    toc = bytearray(out_head + type_rows + b"".join(rows) + mains)
    if len(toc) < 256 * nfiles: toc += b"\0" * (256 * nfiles - len(toc))
    streams += b"\0" * ((-len(streams)) % 64)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as f: f.write(toc)
    with open(path + ".gpu_resources", "wb") as f: pass
    with open(path + ".stream", "wb") as f: f.write(streams)
    print(f"  {path}: {nfiles} resource(s), stream {len(streams) / 1e6:.1f} MB")


def archive_head(d, archive):
    head = d._readers[(archive, 0)](0, 72)
    assert struct.unpack_from("<I", head, 0)[0] == 0xF0000011
    return head


def video_patch(d, out, folder, target, video):
    archive, names = target
    for n in names:
        e = d.index.get((BK2, n))
        if not e: sys.exit(f"bk2 {n} is not in the game data")
        if archive not in [x.archive for x in e]: sys.exit(f"bk2 {n} is not in archive {archive}")
        main = d.read(BK2, n, 0)
        if main != MAIN: sys.exit(f"bk2 {n}: main part {main.hex()} is not the expected {MAIN.hex()}")
    write_patch(os.path.join(out, folder, f"{archive}.patch_0"), [(BK2, n, MAIN, video) for n in names],
                archive_head(d, archive))


def addon_patch(d, out, folder):
    src = open(ADDON, "rb").read()
    path = re.match(r"^-- HD2-Addon: (mods/[A-Za-z0-9_]+/[A-Za-z0-9_/]+)$", src.split(b"\n", 1)[0].decode().strip()).group(1)
    data = struct.pack("<II", len(src), 2) + src
    write_patch(os.path.join(out, folder, f"{BOOT}.patch_0"), [(LUA, hd.h64(path), data, b"")], archive_head(d, BOOT))


def pack(a):
    video, ok = check(a.bk2)
    if not ok and not a.force: sys.exit("refusing a .bk2 unlike the game's (--force to pack it anyway)")
    if os.path.exists(a.out): shutil.rmtree(a.out)
    d = hd.DataDir(DATA)
    video_patch(d, a.out, "tutorial", TUTORIAL, video)
    video_patch(d, a.out, "bridge", BRIDGE, video)
    video_patch(d, a.out, "beacon", BEACON, video)
    addon_patch(d, a.out, "beacon")
    manifest = {
        "Version": 1, "Guid": GUID, "Name": "Bad Apple TV (test)",
        "Description": "Bad Apple!! on the game's video screens (test, build 25480438).\n"
                       "把遊戲裡的影片螢幕換成 Bad Apple!!（測試版）。",
        "Options": [
            {"Name": "Training TV / 新兵訓練電視",
             "Description": "The TV in the training mission plays Bad Apple!! (video_tutorial_idle_flag).",
             "Include": ["tutorial"]},
            {"Name": "Ship screens / 艦上螢幕",
             "Description": "The five videos of videos_ship_small (the ship's screens) become Bad Apple!!.",
             "Include": ["bridge"]},
            {"Name": "SOS beacon screen (Lua, experimental) / SOS 信標大螢幕（實驗）",
             "Description": "Throw an SOS Beacon in a mission: a 16 x 9 m screen playing Bad Apple!! stands over it. "
                            "Needs Bingus Shared Loader. Also replaces the tank stratagem's preview video.",
             "Include": ["beacon"]},
        ],
    }
    with open(os.path.join(a.out, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    print(f"{a.out}: pack written")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("encode"); e.add_argument("input"); e.add_argument("output")
    e.add_argument("--rad", required=True); e.add_argument("--ffmpeg", default=FFMPEG); e.add_argument("--height", type=int, default=720)
    c = sub.add_parser("check"); c.add_argument("bk2")
    k = sub.add_parser("pack"); k.add_argument("bk2"); k.add_argument("--out", default=os.path.join(HERE, "dist", "BadApple-TV"))
    k.add_argument("--force", action="store_true")
    a = p.parse_args()
    if a.cmd == "encode": encode(a)
    elif a.cmd == "check": check(a.bk2)
    else: pack(a)


if __name__ == "__main__":
    main()
