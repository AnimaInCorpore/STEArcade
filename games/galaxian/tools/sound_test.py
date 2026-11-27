"""The STE's sound player (src/galsound.s, snd_frame) against the model (tools/sound.py Sound) every arcade frame of the
game's own use of the sound latch (the logic harness: ref/cover.py's play).

    python sound_test.py [frames] [--seed N] [--tag T]

snd_frame runs at each frame's delivery, before its NMI: it sees the latch, the LFO's DAC and the pitch the reference
machine had after the frame before; its YM registers (gs_regs) must equal the model's for that state.  Also counts how
often each channel sounded.
"""
from pathlib import Path
import argparse
import collections
import sys
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / 'ref'),
                str(Path(__file__).resolve().parents[3] / 'engine')]
import logic_test as lt
from sound import Sound


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('frames', nargs='?', type=int, default=3000)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--tag', default='galaxian_sim')
    args = ap.parse_args()
    t = lt.Lockstep(args.seed, args.tag)
    model = Sound()
    m = t.m
    state = (0, 0, 0xFF)
    used = collections.Counter()
    for f in range(args.frames):
        want = model.frame(*state)
        t.frame()
        got = list(t.mem.r_block(t.sym['gs_regs'], 11))
        if got != want:
            raise SystemExit('frame %d: YM %s, model %s (latch %02X, DAC %d, pitch %d)' % (f, got, want, *state))
        for ch, r in (('A', 8), ('B', 9), ('C', 10)):
            if want[r]:
                used[ch] += 1
        t.finish()
        latch = sum(m.sound[k] << k for k in range(8))
        lfo = sum(m.lfo[k] << k for k in range(4))
        state = (latch, lfo, m.pitch)
    print('PASS: %d frames (seed %d): the YM registers equal the model\'s every frame; frames sounding: %s' % (
        args.frames, args.seed, dict(used)))


if __name__ == '__main__':
    main()
