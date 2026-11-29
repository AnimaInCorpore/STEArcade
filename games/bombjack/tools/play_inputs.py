"""The recorded play for the PLAYBACK build: ref/cover.py's scripted inputs of a seed (no cheats: they poke RAM) as
build/bombjack/play_inputs.bin, runs of (count, SYSTEM, P1), a count of 0 at the end; src/bombjack.s pb_inputs feeds
them per arcade frame, so a bench plays the same game whatever its speed (the AUTOPLAY script follows the VBLs).

    python tools/play_inputs.py [frames] [--seed N]       (default 6000 frames, seed 1: coin, start, random play)
"""
from pathlib import Path
import argparse
import random
import sys
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / 'ref'),
                str(Path(__file__).resolve().parents[3] / 'engine')]
from paths import build_dir
import cover


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('frames', nargs='?', type=int, default=6000)
    ap.add_argument('--seed', type=int, default=1)
    args = ap.parse_args()
    rnd, state = random.Random(args.seed), {'two': False}
    seq = [cover.inputs(f, rnd, state)[:2] for f in range(args.frames)]
    out = bytearray()
    i = 0
    while i < len(seq):
        n = 1
        while i + n < len(seq) and seq[i + n] == seq[i] and n < 255:
            n += 1
        out += bytes((n, seq[i][0], seq[i][1]))
        i += n
    out.append(0)
    p = build_dir('bombjack') / 'play_inputs.bin'
    p.write_bytes(bytes(out))
    print(p, len(seq), 'frames,', len(out), 'bytes')


if __name__ == '__main__':
    main()
