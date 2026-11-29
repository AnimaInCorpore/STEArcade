"""Scramble: the reference board (tools/machine.py, games/galaxian/tools/gxboard.py) against MAME (gxmame.py).

    python games/scramble/ref/mame_cmp_scramble.py [frame ...] [--keep DIR]

RAM compared: $4000-$47BF (the stack left out), the video RAM $4800-$4BFF, the object RAM $5000-$50FF.
"""
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1] / "tools"), str(HERE.parents[2] / "galaxian" / "tools"), str(HERE.parents[3] / "engine")]
from machine import Scramble
import gxmame

FRAMES = [300, 600, 900, 1200, 1800, 2400, 3000, 3600, 4800, 6000]
RAM = [(0x4000, 0x47BF), (0x4800, 0x4BFF), (0x5000, 0x50FF)]

if __name__ == "__main__":
    sys.exit(gxmame.main("scramble", Scramble, ("maincpu:0x4000:0x57ff",), RAM, 0x4000, FRAMES))
