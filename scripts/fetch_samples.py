"""Copies the game resources the scripts use as templates into ../samples (they are the game's files: not in git).

  python -I fetch_samples.py            (HD2_GAME_DATA: the game's data folder, default the HellForge copy)

  5ae9a9da3521e252.unit (+ .gpu)   the base box unit every new unit is built from (3 nodes, 1 static actor)
  5d0ada6adbd9b025.physics         convex shape template (physics_writer.py)
  7d0c4ee7abd87998.physics         triangle mesh template, one static actor with one hknpCompressedMeshShape (cms.py)
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "..", "..", "analysis"))
import hd2data as hd

GAME = os.environ.get("HD2_GAME_DATA", r"F:\Game\A\HD2\HellForgev5\game\data")
OUT = os.path.join(HERE, "..", "samples")
NEED = [("unit", "5ae9a9da3521e252", ".unit"), ("physics", "5d0ada6adbd9b025", ".physics"),
        ("physics", "7d0c4ee7abd87998", ".physics")]

if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    game = hd.DataDir(GAME)
    for typ, name, ext in NEED:
        main, gpu = game.read(hd.TYPE[typ], name, 0), game.read(hd.TYPE[typ], name, 2)
        open(os.path.join(OUT, name + ext), "wb").write(main)
        if gpu:
            open(os.path.join(OUT, name + ext + ".gpu"), "wb").write(gpu)
        print(name + ext, len(main), "bytes", f"(gpu {len(gpu)})" if gpu else "")
