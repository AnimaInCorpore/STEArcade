"""The STE's sound player (src/sound.s on Musashi: the translated driver, the YM mix-down) against its model
(tools/sound.py STEBoard), every arcade frame of a game run.

    python sound_test.py [frames] [--seed N] [--tag bombjack_sim]

The game runs as in render_test.py (seeds as ref/cover.py); each frame the model gets the last command the frame
before wrote (0: none; the runtime runs snd_frame before the NMI that writes the next one), and the sound RAM
$4000-$47FF (but the dead stack below SP: inlined calls push no return address; the chips' register images
$4360-$438F among it), the YM's registers (snd_ym_cache) and its channel choice must be equal.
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
    ap.add_argument('--tag', default='bombjack_sim')
    args = ap.parse_args()
    h = Harness(args.seed, tag=args.tag)
    mem, sym = h.mem, h.sym
    g = sym['snd_g'] + 0x8000                 # (the sound CPU's address 0)
    b = STEBoard()
    boot = [v for f, v in h.m.sound_log if f < 0]
    prev = boot[-1] if boot else 0
    writes = 0
    for f in range(args.frames):
        h.frame()
        b.run_frame(prev)
        last = prev
        now = [v for fr, v in h.m.sound_log if fr == f]
        prev = now[-1] if now else 0
        ram = bytes(mem.r_block(g + 0x4000, 0x800))
        live = [i for i in range(0x800) if not b.cpu.sp - 64 <= 0x4000 + i < b.cpu.sp]
        if any(ram[i] != b.mem[0x4000 + i] for i in live):
            d = [(hex(0x4000 + i), ram[i], b.mem[0x4000 + i]) for i in live if ram[i] != b.mem[0x4000 + i]]
            raise RuntimeError('frame %d: sound RAM (address, STE, model) %s; command %02X' % (f, d[:10], last))
        ym = bytes(mem.r_block(sym['snd_ym_cache'], 14))
        if list(ym) != b.ym.cache[:14]:
            raise RuntimeError('frame %d: YM registers %s, model %s' % (f, list(ym), b.ym.cache[:14]))
        ch = [x if x < 128 else x - 256 for x in mem.r_block(sym['snd_ymch'], 3)]
        if ch != b.ym.ch:
            raise RuntimeError('frame %d: YM channels %s, model %s' % (f, ch, b.ym.ch))
        writes += len(b.ym_log[-1])
        if f % 1000 == 999:
            print('%d frames equal' % (f + 1), flush=True)
    n = sum(1 for fr, v in h.m.sound_log if 0 <= fr < args.frames - 1)
    print('PASS: %d frames (seed %d): sound RAM (the chips\' register images too), YM registers and channels equal; '
          '%d commands, %d YM writes' % (args.frames, args.seed, n, writes))


if __name__ == '__main__':
    main()
