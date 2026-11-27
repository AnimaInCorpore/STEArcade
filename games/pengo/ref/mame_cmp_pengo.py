"""The reference (tools/machine.py) against MAME's own picture and RAM (docs/porting-guide.md, "Against MAME's picture").

    python port.py mame pengo [frames ...] [--keep DIR]        # default 300 700 1500 1800 2200 2500 4000 6000 7200 9000 12000 14000

One MAME run (engine/mame_frames.lua through engine/mame_cmp.py; MAME in the MAME environment variable, default the
WolfMAME 0.248 of the F030Arcade checkout, whose set `pengo2u` "Pengo (set 2, rev A, not encrypted)" has exactly the
ROMs of 0.286's `pengo`: build/pengo/mame_roms/pengo2u) dumps $8000-$8FFF, the pens and the screenshot at each frame and
logs the writes to the sprite coordinates ($9020-$902F, write only) and the latch ($9040-$9047).

1. The reference renderer draws MAME's memory with the coordinates and latch bits as they were at the frame's end.
2. The reference machine from power on (machine.Pengo.run_frame: MAME's timing, the IRQ at the vertical blank between
   any two instructions): its RAM against MAME's, and its own picture against MAME's.
No input: both run the attract mode (the title, the demo play with its bank switches, the high scores).
"""
import os
import shutil
import sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "tools"), os.path.join(HERE, "..", "..", "..", "engine")]
os.environ.setdefault("MAME", r"C:\Arbeit\F030Arcade\third_party\wolfmame-0248\mame.exe")
import mame_cmp
import machine
from paths import EXTRACTED, build_dir


def rompath():
    """build/pengo/mame_roms/pengo2u: 0.248's name of the set"""
    out = build_dir("pengo") / "mame_roms"
    (out / "pengo2u").mkdir(parents=True, exist_ok=True)
    for f in (EXTRACTED / "pengo").iterdir():
        shutil.copyfile(f, out / "pengo2u" / f.name)
    return out


def main():
    frames, keep = mame_cmp.parse_args([300, 700, 1500, 1800, 2200, 2500, 4000, 6000, 7200, 9000, 12000, 14000])
    d = mame_cmp.run_mame("pengo2u", frames, ["maincpu:0x8000:0x8fff"],
                          taps=["maincpu:0x9020:0x902f", "maincpu:0x9040:0x9047"], keep=keep, rompath=rompath())
    pens = mame_cmp.load_pens(d)
    g = machine.Gfx()
    # MAME's pens: 512 (128 colours x 4) through the indirect table; pen = colour * 4 + pen
    want = np.array([g.palette[(g.lut[i & 0xff]) | (0x10 if i >= 256 else 0)] for i in range(512)], np.uint8)
    bad_pens = int(np.any(pens[:512] != want, axis=1).sum())
    print("pens: %d of 512 differ from the reference's colours" % bad_pens)
    worst = bad_pens
    m = machine.Pengo()
    for f in frames:
        shot = mame_cmp.load_shot(d, f)
        mem = mame_cmp.load_dump(d, f, "maincpu", 0x8000)
        state = mame_cmp.load_tap_state(d, f)
        reg = {a: state.get(("maincpu", a), 0) for a in range(0x9020, 0x9048)}
        for tag, line, off, data in mame_cmp.load_taps(d, f):
            reg[off] = data
        r = machine.Pengo()
        r.gfx = g
        r.ram[:] = mem[0x8000:0x9000]
        r.sprite2[:] = bytes(reg[0x9020 + i] for i in range(16))
        r.latch = [reg[0x9040 + i] & 1 for i in range(8)]
        rgb = r.render_rgb()
        n = mame_cmp.diff_pixels(rgb, shot)
        mame_cmp.save_compare(os.path.join(str(d), "cmp%d.png" % f), rgb, shot)
        while m.frame < f:
            m.run_frame()
        k, tot, first = mame_cmp.ram_diff(m.ram, mem[0x8000:0x9000], [(0, 0xfff)])
        m.gfx = g
        own = mame_cmp.diff_pixels(m.render_rgb(), shot)
        print("frame %5d: latch %s: render %5d pixels differ; reference RAM %4d of %d bytes differ %s; its own "
              "picture %d pixels" % (f, "".join(map(str, r.latch)), n, k, tot,
                                     " ".join("%04X" % (0x8000 + int(a, 16)) for a in first), own))
        worst = max(worst, n)
    print("compare pictures (reference | MAME | differences) in", d)
    return int(worst != 0)


if __name__ == "__main__":
    sys.exit(main())
