"""Frogger: the reference board (tools/machine.py, games/galaxian/tools/gxboard.py) against MAME (gxmame.py).

    python games/frogger/ref/mame_cmp_frogger.py [frame ...] [--keep DIR]

RAM compared: $8000-$87BF (the stack left out), the video RAM $A800-$ABFF, the object RAM $B000-$B0FF.
"""
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1] / "tools"), str(HERE.parents[2] / "galaxian" / "tools"),
                str(HERE.parents[2] / "scramble" / "tools"), str(HERE.parents[3] / "engine")]
from machine import Frogger
import gxmame

FRAMES = [300, 600, 900, 1200, 1800, 2400, 3000, 3600, 4800, 6000]
RAM = [(0x8000, 0x87BF), (0xA800, 0xABFF), (0xB000, 0xB0FF)]

if __name__ == "__main__":
    sys.exit(gxmame.main("frogger", Frogger, ("maincpu:0x8000:0xb0ff",), RAM, 0x8000, FRAMES))
