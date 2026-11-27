"""The Galaxian family's reference boards against MAME (MAME env var: e.g. WolfMAME 0.248), shared by the ports'
ref/mame_cmp_<game>.py: one MAME run (engine/mame_frames.lua) dumps the main CPU's work RAM, video and object RAM, the
screen and the pens at the frames; (1) logic: the reference machine in MAME's schedule from power-on, its RAM against
MAME's; (2) render: the reference renderer draws MAME's memory (the latches and the stars' state from the reference
machine, whose RAM is MAME's) in MAME's three times wider bitmap (gxboard.Video.render_mame); (3) the 32 PROM pens.
"""
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "engine"))
from gxboard import Video
import mame_cmp


def main(game, machine_cls, dumps, ram, base, default_frames):
    frames, keep = mame_cmp.parse_args(default_frames)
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


