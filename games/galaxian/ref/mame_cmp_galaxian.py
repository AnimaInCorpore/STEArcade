"""Galaxian: the reference board (tools/machine.py, gxboard.py) against MAME (MAME env var, e.g. WolfMAME 0.248).

    python games/galaxian/ref/mame_cmp_galaxian.py [frame ...] [--keep DIR]

One MAME run (engine/mame_frames.lua) dumps the main CPU's $4000-$5FFF (RAM, video RAM, object RAM), the screen and
the pens at the frames (MAME's attract mode: no input).
(1) logic: the reference machine (MAME's schedule, Galaxian.run_frame) from power-on to the same frames: its RAM against
    MAME's, without the stack ($43C0-$43FF);
(2) render: the reference renderer draws MAME's memory (the stars' latch and origin from the reference machine, whose
    RAM is MAME's) in MAME's three times wider bitmap (Video.render_mame): differing pixels counted;
(3) pens: the 32 PROM colours against MAME's palette.
"""
from pathlib import Path
import sys

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "tools"), str(Path(__file__).resolve().parents[3] / "engine")]
from machine import Galaxian
import gxmame

FRAMES = [300, 600, 900, 1200, 1800, 2400, 3000, 3600, 4800, 6000]
RAM = [(0x4000, 0x43BF), (0x5000, 0x53FF), (0x5800, 0x58FF)]

if __name__ == "__main__":
    sys.exit(gxmame.main("galaxian", Galaxian, ("maincpu:0x4000:0x5fff",), RAM, 0x4000, FRAMES))
