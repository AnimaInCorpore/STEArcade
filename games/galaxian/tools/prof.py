"""Where a frame's 68000 cycles go (Musashi, the port's schedule with pictures): render_frame's routines by sampled pc.

    python prof.py [frames] [--seed N] [--start F] [--game G]

Runs logic_test's lock-step harness with drawing on; from frame --start, the pc is sampled every 64 cycles and
charged to the nearest label before it (the generated sprite code as gxs_*, the translated Z80 code as Z*).
Prints the cycles a frame by routine.
"""
from pathlib import Path
import argparse
import bisect
import collections
import importlib
import os
import re
import sys
HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[3] / 'engine')]
from machine68k import Register as R
from paths import ROOT, build_dir
from sim import TRAP1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('frames', nargs='?', type=int, default=600)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--start', type=int, default=300)
    ap.add_argument('--game', default='galaxian')
    args = ap.parse_args()
    sys.path[:0] = [str(ROOT / 'games' / args.game / 'tools'), str(ROOT / 'games' / args.game / 'ref')]
    lt = importlib.import_module('logic_test')
    t = lt.Lockstep(args.seed, args.game + '_sim', render=True)
    tag = args.game + '_sim'
    absolute = {m[1] for m in re.finditer(r'\s0x[0-9a-f]{8} (\S+?): \S+ abs',
                                          (build_dir(args.game) / (tag + '.map')).read_text())}
    labels = sorted((x, k) for k, x in t.sym.items() if not k.startswith(('S0', 'L')) and k not in absolute)
    lv = [x for x, _ in labels]
    prof = collections.Counter()
    on = [False]

    def run_to(targets):
        cpu, s = t.cpu, t.s
        total = 0
        while total < 2_000_000_000:
            n = cpu.execute(64 if on[0] else 2000).cycles
            total += n
            pc = cpu.r_pc()
            if on[0]:
                i = bisect.bisect_right(lv, pc) - 1
                name = labels[i][1] if i >= 0 else '?'
                if re.match(r'Z[0-9A-F]{4}', name) and not os.environ.get('PROF_Z'):
                    name = 'Z80 code'                     # (PROF_Z=1: by translated label)
                name = re.sub(r'^gxs_\d+', 'gxs_*', name)
                prof[name] += n
            if pc in targets:
                t.cycles += total
                return pc
            if pc in t.bad or s.terminated:
                raise RuntimeError('stopped at %06x' % (pc - s.base))
            if pc == TRAP1:
                s.gemdos()
        raise RuntimeError('timeout')
    t.run_to = run_to
    for f in range(args.frames):
        on[0] = f >= args.start
        t.frame()
        mem, sym = t.mem, t.sym
        ready = mem.r8(sym['frame_ready'])
        mem.w16(sym['prev_idx'], mem.r16(sym['shown_idx']))
        if ready:
            mem.w8(sym['frame_ready'], 0)
            mem.w16(sym['shown_idx'], ready - 1)
        t.finish()
    n = max(1, args.frames - args.start)
    tot = sum(prof.values())
    print('cycles a frame (logic and picture, Musashi, the Blitter included): %d' % (tot // n))
    for k, c in prof.most_common(25):
        print('%-24s %8d %5.1f%%' % (k, c // n, 100 * c / tot))


if __name__ == '__main__':
    main()
