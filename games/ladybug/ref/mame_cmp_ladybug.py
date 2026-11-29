"""Lady Bug: the reference board (tools/machine.py, the arcade's timing) against MAME 0.286 (set MAME=<mame.exe>).

    python games/ladybug/ref/mame_cmp_ladybug.py [frame ...] [--keep DIR]

MAME (engine/mame_frames.lua, run hidden through engine/mamewin.py) writes its pens, the RAM 6000-6FFF, the video RAM
D000-D7FF and its picture at each frame; the reference runs from the power on to the same frames (no input: the attract
mode) and is compared: the pens, the RAM and video RAM bytes, its own picture against MAME's, and MAME's video RAM
drawn by the reference renderer with the reference's sprite RAM (MAME's sprite RAM is write only: the reference's
stands in for it where the RAM is equal).
"""
import os
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "tools"), str(Path(__file__).resolve().parents[3] / "engine")]
import mame_cmp
from machine import LadyBug, Gfx
from roms import mame_folder

DEFAULT = [60, 200, 400, 600, 900, 1200, 1500, 1800, 2100, 2400, 3000, 3600]


def main():
    frames, keep = mame_cmp.parse_args(DEFAULT)
    d = mame_cmp.run_mame("ladybug", frames, ["maincpu:0x6000:0x6fff", "maincpu:0xd000:0xd7ff"], keep=keep,
                          rompath=mame_folder("ladybug"))
    g = Gfx()
    pens = mame_cmp.load_pens(d)
    pen_diff = int(np.any(g.rgb[:96] != pens[:96], axis=1).sum())
    print("pens: %d of %d differ" % (pen_diff, 96))
    worst = pen_diff
    m = LadyBug()
    for f in frames:
        mem = mame_cmp.load_dump(d, f, "maincpu", 0x6000)
        mame_cmp.load_dump(d, f, "maincpu", 0xD000, into=mem, space="program")
        shot = mame_cmp.load_shot(d, f)
        while m.frame < f:
            m.run_frame()
        ram = sum(a != b for a, b in zip(m.ram, mem[0x6000:0x7000]))
        vram = sum(a != b for a, b in zip(m.vram, mem[0xD000:0xD800]))
        rgb = m.render_rgb()
        own = mame_cmp.diff_pixels(rgb, shot)
        saved = bytes(m.vram)
        m.vram[:] = mem[0xD000:0xD800]
        rend = mame_cmp.diff_pixels(m.render_rgb(), shot)
        m.vram[:] = saved
        mame_cmp.save_compare(Path(d) / ("cmp%d.png" % f), rgb, shot)
        worst = max(worst, own, ram, vram)
        print("frame %5d: RAM %4d, video RAM %4d bytes differ; the reference's picture %5d pixels, MAME's video RAM "
              "drawn %5d" % (f, ram, vram, own, rend))
    print("compare pictures (reference | MAME | differences) in", d)
    return int(worst != 0)


if __name__ == "__main__":
    sys.exit(main())
