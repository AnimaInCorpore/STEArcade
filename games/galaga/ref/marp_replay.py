"""A MARP recording through Galaga's reference (docs/marp.md, test 1).

    python ref/marp_replay.py ref [--rec R.zip] [--frames N] [--shift 0] [--hle] [--print-every 1000]

The recording: engine/marp.py RECORDINGS['galaga'] (WolfMAME 0.183, MAMEINP 3.5: the ports sorted by tag: DSWA,
DSWB, IN0H, IN0L, IN1H, IN1L = ports 0-5; DSWA $F6, DSWB $C7: 1 coin 1 credit, no bonus, 5 lives).  0.183's driver
(galaga.cpp, the 0.184 source in C:/Arbeit/mymame) hands the 51XX IN0L (fire, starts), IN0H (coins), IN1L (the
joystick), IN1H (the cocktail's) as its four inputs; the reference reads them as MAME 0.286 does, IN0 = the joysticks
(low: the player's, high: the cocktail's), IN1 = fire and starts (low), coins (high).  A coin (frames 997-1005)
and start 2 (1049): the reference (either 51XX) and MAME 0.286 start a two-player game, both turns on one joystick.

`ref`: tools/machine.py's Galaga (three engine/z80.py CPUs in 128-cycle slices, `run_frame`) with the real 51XX and
54XX (default) or, with --hle, the 51XX simulated as MAME 0.183 had it (namco51.cpp's C code with the MB8843
disabled: machine.Namco51).  Recording frame n + shift drives reference frame n.  It prints both scores (six digits
each in the video RAM, low digit first: 1UP at $83F8, 2UP at $83E3) and at the end the better one against MARP's.

No `cut`: the port has no lock-step driver of its translated CPUs against the reference (README, Missing), so there is
nothing to cut snapshots into yet.
"""
from pathlib import Path
import argparse
import json
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
import marp  # noqa: E402

SCORES = (('1up', 0x83F8), ('2up', 0x83E3))


def score(m, a):
    """the six digits (0-9; $24 a blank) low digit first; None while not shown"""
    d = m.ram[a - 0x8000:a - 0x8000 + 6]
    if any(v not in range(10) and v != 0x24 for v in d) or all(v == 0x24 for v in d):
        return None
    return int(''.join('0' if v == 0x24 else str(v) for v in reversed(d)))


def run_ref(a):
    from machine import Galaga
    rec = marp.load(a.recording)
    p = rec.ports
    frames = min(a.frames or rec.frames - a.shift, rec.frames - a.shift)
    m = Galaga(mcu=not a.hle)
    m.dswa, m.dswb = int(p[0, 0]) & 0xFF, int(p[0, 1]) & 0xFF
    millions = {k: 0 for k, _ in SCORES}
    last = {k: 0 for k, _ in SCORES}
    best = 0
    t0 = time.monotonic()
    for f in range(frames):
        q = p[f + a.shift]
        m.in0 = (int(q[4]) & 15) << 4 | int(q[5]) & 15
        m.in1 = (int(q[2]) & 15) << 4 | int(q[3]) & 15
        m.run_frame()
        now = {}
        for k, adr in SCORES:
            s = score(m, adr)
            if s is not None:
                if last[k] >= 900000 and s < 100000:
                    millions[k] += 1
                last[k] = s
                best = max(best, millions[k] * 1000000 + s)
            now[k] = None if s is None else millions[k] * 1000000 + s
        if f % a.print_every == 0 or f == frames - 1:
            print(json.dumps(dict(frame=f, **now, frames_per_s=round(f / max(time.monotonic() - t0, 1e-3)))),
                  flush=True)
    listed = marp.listed_score(a.recording)
    print(json.dumps(dict(recording=Path(a.recording).name, frames=frames, of=rec.frames, shift=a.shift,
                          mcu='hle' if a.hle else 'real', listed_score=listed, best_score=best,
                          followed=best == listed if listed else None, seconds=round(time.monotonic() - t0))),
          flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('ref', help='the reference through the recording')
    r.add_argument('--rec', dest='recording', default=str(marp.recording_path('galaga')))
    r.add_argument('--frames', type=int)
    r.add_argument('--shift', type=int, default=0)
    r.add_argument('--hle', action='store_true', help="the 51XX simulated as MAME 0.183 had it")
    r.add_argument('--print-every', type=int, default=1000)
    a = ap.parse_args()
    run_ref(a)


if __name__ == '__main__':
    main()
