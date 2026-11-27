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

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "tools"), str(Path(__file__).resolve().parents[3] / "engine")]
from machine import Galaxian
from gxboard import Video
import mame_cmp

FRAMES = [300, 600, 900, 1200, 1800, 2400, 3000, 3600, 4800, 6000]
RAM = [(0x4000, 0x43BF), (0x5000, 0x53FF), (0x5800, 0x58FF)]


def main(game="galaxian", machine_cls=Galaxian, dumps=("maincpu:0x4000:0x5fff",), ram=RAM, base=0x4000):
    frames, keep = mame_cmp.parse_args(FRAMES)
    d = mame_cmp.run_mame(game, frames, list(dumps), keep=keep)
    video = Video(game)
    pens = mame_cmp.load_pens(d)
    k = min(len(pens), 32)
    pen_diff = int(np.any(video.pens[:k] != pens[:k], axis=1).sum())
    print("pens: %d of %d differ" % (pen_diff, k))
    worst = pen_diff
    m = machine_cls()
    for f in frames:
        mem = mame_cmp.load_dump(d, f, "maincpu", base)
        while m.frame < f:
            m.run_frame()
        n, tot, first = mame_cmp.ram_diff(m.mem, mem, ram)
        shot = mame_cmp.load_shot(d, f)
        rgb = video.render_mame(m.video_state(mem))
        px = mame_cmp.diff_pixels(rgb, shot)
        own = mame_cmp.diff_pixels(video.render_mame(m.video_state()), shot)
        mame_cmp.save_compare(d / ("cmp%d.png" % f), rgb, shot)
        worst = max(worst, px, n)
        print("frame %5d: logic RAM %4d of %d bytes differ %s; render %5d pixels differ (its own %d)" % (
            f, n, tot, " ".join(first), px, own))
    print("compare pictures (reference | MAME | differences) in", d)
    return int(worst != 0)


if __name__ == "__main__":
    sys.exit(main())
