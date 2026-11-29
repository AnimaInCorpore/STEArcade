"""Compare tools/machine.py render_raw() with MAME pixel by pixel (the check every reference gets, docs/porting-guide.md).

    python games/zaxxon/ref/mame_cmp_zaxxon.py [frames...] [--keep DIR]       # default 700 1500 2500 4000

One MAME run (engine/mame_frames.lua through engine/mame_cmp.py; MAME in the MAME environment variable, default the
wolfmame-0248 of the F030Arcade checkout; ROM zips in assets/roms) dumps the RAM, the video and sprite RAM and the
screenshot at each frame and logs the writes to U56 ($FFF0-$FFFB: the IRQ enable, the colour banks, the background
enable and position): the reference renders the dumped memory with the latches' values at the frame's end and the
number of differing pixels is printed (0 = equal to MAME).  The screenshot is the rotated picture (224 x 256).
"""
import os
import sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "tools"), os.path.join(HERE, "..", "..", "..", "engine")]
os.environ.setdefault("MAME", r"C:\Arbeit\F030Arcade\third_party\wolfmame-0248\mame.exe")
import mame_cmp
import machine

if __name__ == "__main__":
    frames, keep = mame_cmp.parse_args([700, 1500, 2500, 4000])
    d = mame_cmp.run_mame("zaxxon", frames, ["maincpu:0x6000:0x6fff", "maincpu:0x8000:0x83ff", "maincpu:0xa000:0xa0ff"],
                          taps=["maincpu:0xfff0:0xfffb"], keep=keep)
    pal = mame_cmp.load_pens(d)
    m = machine.Zaxxon()
    m.video = machine.Video()
    ref_pal = m.video.gfx.rgb[:256]
    bad = int((np.abs(pal[:256].astype(int) - ref_pal.astype(int)).max(axis=1) > 0).sum())
    print("pens: %d of 256 differ from the reference's" % bad)
    total = 0
    for f in frames:
        shot = mame_cmp.load_shot(d, f)
        mem = mame_cmp.load_dump(d, f, "maincpu", 0x6000)
        mame_cmp.load_dump(d, f, "maincpu", 0x8000, into=mem)
        mame_cmp.load_dump(d, f, "maincpu", 0xa000, into=mem)
        m.ram[:] = mem[0x6000:0x7000]
        m.videoram[:] = mem[0x8000:0x8400]
        m.spriteram[:] = mem[0xa000:0xa100]
        state = mame_cmp.load_tap_state(d, f)
        reg = {a: state.get(("maincpu", a), 0) for a in range(0xfff0, 0xfffc)}
        for tag, line, off, data in mame_cmp.load_taps(d, f):
            reg[off] = data
        m.latch2 = [reg[0xfff0 + i] & 1 for i in range(4)] + [reg[0xfff8 + i] & 1 for i in range(4)]
        m.bg_position = reg[0xfff8] | ((reg[0xfff9] & 7) << 8)
        rgb = m.video.to_rgb(m.render_raw())
        n = mame_cmp.diff_pixels(rgb, shot)
        total += n
        print("frame %d: position %03X bg %d banks %d %d: %d of %d pixels differ" % (
            f, m.bg_position, m.bg_enable, m.bg_color, m.fg_color, n, shot.shape[0] * shot.shape[1]))
        if n:
            mame_cmp.save_compare(os.path.join(str(d), "cmp%d.png" % f), rgb, shot)
    print("output in", d)
    sys.exit(1 if total or bad else 0)
