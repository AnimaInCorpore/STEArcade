"""The STE's sound player (src/sound.s on Musashi: the translated driver, the AY register files, the YM mix-down)
against its model (tools/sound.py STEBoard), every arcade frame of a game run.

    python sound_test.py [frames] [--seed N] [--tag timeplt_sim]

The build: python tools/build.py --sim (the sound is in it).  The game runs as in render_test.py (seeds as ref/cover.py);
each frame the commands of the frame before go to the model (the runtime runs snd_frame before the NMI that writes the
next ones), and the sound RAM $3000-$33FF (but the dead stack below SP), the two AYs' registers, the YM's registers
(snd_ym_cache) and its channel choice must be equal.  Roc'n Rope's tools/sound_test.py.
"""
from pathlib import Path
import argparse
import sys
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / 'ref'),
                str(Path(__file__).resolve().parents[3] / 'engine')]
from render_test import Harness
from sound import STEBoard


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('frames', nargs='?', type=int, default=3000)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--tag', default='timeplt_sim')
    args = ap.parse_args()
    h = Harness(args.seed, tag=args.tag)
    mem, sym = h.mem, h.sym
    h.bad |= {sym['snd_badpc'], sym['snd_badpc'] + 4}     # (the SIM build's snd_badpc loops there)
    g = sym['snd_g'] + 0x8000                 # (the sound CPU's address 0)
    b = STEBoard()
    prev = [v for f, v in h.m.sound_log if f < 0]
    writes = 0
    for f in range(args.frames):
        h.frame()
        b.run_frame(prev)
        last = prev
        prev = [v for fr, v in h.m.sound_log if fr == f]
        ram = bytes(mem.r_block(g + 0x3000, 0x400))
        live = [i for i in range(0x400) if not 0x3300 <= 0x3000 + i < b.cpu.sp]    # (below SP: dead; the inlined
        if any(ram[i] != b.mem[0x3000 + i] for i in live):                      # rst helpers push no return address)
            d = [(hex(0x3000 + i), ram[i], b.mem[0x3000 + i]) for i in live if ram[i] != b.mem[0x3000 + i]]
            raise RuntimeError('frame %d: sound RAM (address, STE, model) %s; commands %s' % (f, d[:10], last))
        ay = bytes(mem.r_block(sym['snd_ay'], 32))
        want = bytes(x for chip in b.ay for x in chip)
        if ay != want:
            d = [(i >> 4, i & 15, ay[i], want[i]) for i in range(32) if ay[i] != want[i]]
            raise RuntimeError('frame %d: AY registers (chip, reg, STE, model) %s; commands %s' % (f, d[:8], last))
        ym = bytes(mem.r_block(sym['snd_ym_cache'], 14))
        if list(ym) != b.ym.cache[:14]:
            raise RuntimeError('frame %d: YM registers %s, model %s' % (f, list(ym), b.ym.cache[:14]))
        ch = [x if x < 128 else x - 256 for x in mem.r_block(sym['snd_ymch'], 3)]
        if ch != b.ym.ch:
            raise RuntimeError('frame %d: YM channels %s, model %s' % (f, ch, b.ym.ch))
        writes += len(b.ym_log[-1])
        if f % 1000 == 999:
            print('%d frames equal' % (f + 1), flush=True)
    n = sum(1 for fr, v in h.m.sound_log if fr < args.frames - 1)
    print('PASS: %d frames (seed %d): sound RAM, AY registers, YM registers and channels equal; %d commands, %d YM '
          'writes' % (args.frames, args.seed, n, writes))


if __name__ == '__main__':
    main()
