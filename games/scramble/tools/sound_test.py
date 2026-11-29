"""The STE's sound player (src/ksound.s on Musashi: the translated driver, the AY register files, the YM mix-down)
against its model (tools/ksound.py STEBoard), every arcade frame of a game run; shared by Scramble and Frogger.

    python sound_test.py [frames] [--seed N] [--game scramble|frogger] [--tag T]

The game runs as in its logic_test.py (seeds as its ref/cover.py); each frame the commands of the frame before go to
the model (the runtime runs snd_frame before the NMI that writes the next ones), and the sound RAM (but the dead stack
below SP), the AYs' registers, the YM's registers (snd_ym_cache) and its channel choice must be equal.
"""
from pathlib import Path
import argparse
import importlib
import sys
HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[2] / 'galaxian' / 'tools'), str(HERE.parents[3] / 'engine')]
from paths import ROOT
from ksound import STEBoard, RAM_BASE


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('frames', nargs='?', type=int, default=3000)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--game', default='scramble')
    ap.add_argument('--tag', default=None)
    args = ap.parse_args()
    game = args.game
    sys.path[:0] = [str(ROOT / 'games' / game / 'tools'), str(ROOT / 'games' / game / 'ref')]
    lt = importlib.import_module('logic_test')
    t = lt.Lockstep(args.seed, args.tag or game + '_sim')
    mem, sym = t.mem, t.sym
    g = sym['snd_g'] + 0x8000                 # (the sound CPU's address 0)
    base = RAM_BASE[game]
    ram_at = g + (base if base < 0x8000 else base - 0x10000)
    b = STEBoard(game)
    prev = [e[-1] for e in t.m.sound_log if e[0] < 0]
    writes = 0
    for f in range(args.frames):
        t.frame()
        b.run_frame(prev)
        last = prev
        prev = [e[-1] for e in t.m.sound_log if e[0] == f]
        ram = bytes(mem.r_block(ram_at, 0x400))
        sp = b.cpu.sp & 0x3FF if base <= b.cpu.sp < base + 0x400 else 0x400
        live = [i for i in range(0x400) if not 0x300 <= i < sp]           # (below SP: dead)
        if any(ram[i] != b.ram[i] for i in live):
            d = [(hex(base + i), ram[i], b.ram[i]) for i in live if ram[i] != b.ram[i]]
            raise RuntimeError('frame %d: sound RAM (address, STE, model) %s; commands %s' % (f, d[:10], last))
        n = 16 * b.chips
        ay = bytes(mem.r_block(sym['snd_ay'], n))
        want = bytes(x for chip in b.ay for x in chip)
        if ay != want:
            d = [(i >> 4, i & 15, ay[i], want[i]) for i in range(n) if ay[i] != want[i]]
            raise RuntimeError('frame %d: AY registers (chip, reg, STE, model) %s; commands %s' % (f, d[:8], last))
        ym = bytes(mem.r_block(sym['snd_ym_cache'], 14))
        if list(ym) != b.ym.cache[:14]:
            raise RuntimeError('frame %d: YM registers %s, model %s' % (f, list(ym), b.ym.cache[:14]))
        ch = [x if x < 128 else x - 256 for x in mem.r_block(sym['snd_ymch'], 3)]
        if ch != b.ym.ch:
            raise RuntimeError('frame %d: YM channels %s, model %s' % (f, ch, b.ym.ch))
        writes += len(b.ym_log[-1])
        t.finish()
        if f % 1000 == 999:
            print('%d frames equal' % (f + 1), flush=True)
    n = sum(1 for e in t.m.sound_log if e[0] < args.frames - 1)
    print('PASS: %d frames (seed %d): sound RAM, AY registers, YM registers and channels equal; %d commands, %d YM '
          'writes' % (args.frames, args.seed, n, writes))


if __name__ == '__main__':
    main()
