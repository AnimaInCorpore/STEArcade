"""Bomb Jack: the reference board (tools/machine.py) against MAME.

    MAME=...\\mame.exe python games/bombjack/ref/mame_cmp_bombjack.py [frame ...] [--keep DIR]

One MAME run (engine/mame_frames.lua) dumps the main CPU's $8000-$97FF (RAM, video and colour RAM) and $9C00-$9CFF
(the palette RAM), the screen and the pens at the frames.  The sprite RAM, the sprite control latches and the
background latch are write-only (they read 0 through the CPU's space): write taps on $9800-$9FFF give their last
values (the tap state before the frame's writes, then the frame's writes in order, the mirrors folded).
(1) render: the reference renderer draws MAME's memory and latches: 0 differing pixels, the palette RAM's colours
    against MAME's pens;
(2) logic: the reference machine in MAME's schedule (BombJack.run_frame) from power-on to the same frames: its RAM
    against MAME's, without the stacks of the five tasks and the kernel ($8C00-$8FFF hold them; the NMI pushes the
    registers the CPU had).
"""
from pathlib import Path
import sys

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "tools"), str(Path(__file__).resolve().parents[3] / "engine")]
from machine import BombJack, Video, palette_rgb
import mame_cmp

FRAMES = [300, 1200, 1300, 1500, 2000, 2500, 3000, 4000, 5000, 6000]
RAM = [(0x8000, 0x8BFF), (0x9000, 0x97FF), (0x9C00, 0x9CFF)]


def latches(d, frame):
    """(sprite RAM bytes [128], control latches [2], background latch) from the taps"""
    st = mame_cmp.load_tap_state(d, frame)
    spr, ctrl, bg = bytearray(128), [0, 0], 0
    writes = [(o, x) for (t, o), x in sorted(st.items())] + [(o, x) for t, l, o, x in mame_cmp.load_taps(d, frame)]
    for o, x in writes:
        if 0x9800 <= o < 0x9A00:
            spr[o & 0x7F] = x
        elif 0x9A00 <= o < 0x9C00:
            ctrl[o & 1] = x & 15
        elif 0x9E00 <= o < 0xA000:
            bg = x & 0x1F
    return spr, ctrl, bg


def main():
    frames, keep = mame_cmp.parse_args(FRAMES)
    d = mame_cmp.run_mame("bombjack", frames, ["maincpu:0x8000:0x97ff", "maincpu:0x9c00:0x9cff"],
                          taps=["maincpu:0x9800:0x9fff"], keep=keep, pens_every=True)
    video = Video()
    m = BombJack()
    worst = 0
    for f in frames:
        mem = mame_cmp.load_dump(d, f, "maincpu", 0x8000)
        mame_cmp.load_dump(d, f, "maincpu", 0x9C00, into=mem)
        spr, ctrl, bg = latches(d, f)
        mem[0x9800:0x9880] = spr
        pens = mame_cmp.load_pens(d, f)
        pal = palette_rgb(mem)
        pd = int(np.any(pal != pens[:128], axis=1).sum())
        rgb = video.render_rgb(mem, bg, ctrl)
        shot = mame_cmp.load_shot(d, f)
        n = mame_cmp.diff_pixels(rgb, shot)
        worst = max(worst, n, pd)
        mame_cmp.save_compare(d / ("cmp%d.png" % f), rgb, shot)
        while m.frame < f:
            m.run_frame()
        k, tot, first = mame_cmp.ram_diff(m.mem, mem, RAM)
        own = mame_cmp.diff_pixels(m.render_rgb(), shot)
        print("frame %5d: bg %02X ctrl %d,%d; pens %d of 128 differ; render %5d pixels differ; logic RAM %4d of %d "
              "bytes differ %s; its own picture %d pixels" % (f, bg, ctrl[0], ctrl[1], pd, n, k, tot, " ".join(first),
                                                               own))
    print("compare pictures (reference | MAME | differences) in", d)
    return int(worst != 0)


if __name__ == "__main__":
    sys.exit(main())
