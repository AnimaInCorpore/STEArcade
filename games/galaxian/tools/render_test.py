"""The STE picture (run/galaxian_sim: the translated logic and gxrender.s on Musashi with its Blitter) against the
reference renderer (gxboard.Video.render_raw, the port's schedule), frame by frame, in the shown colours.

    python render_test.py [frames] [--seed N] [--start F] [--every K] [--shots DIR] [--stop] [--game G]

The logic runs as in logic_test.py (ref/cover.py's inputs and cheats); every frame render_frame draws, and the test
reads the published buffer (the VBL's part is played by the test).  Expected: the reference's pens turned as MAME's
ROT90 turns them, through the pen map (gxassets.py: build/<game>/gx_penmap.bin).  Checked from frame --start on, every
--every-th: the 224 x 256 picture exact, the side bands (screen x 0-47, 272-319: on 16-pixel groups) black.  Reports
the 68000 cycles a picture (CPU and Blitter: Musashi's count of render_frame, the logic apart).
"""
from pathlib import Path
import argparse
import collections
import importlib
import sys
import numpy as np
HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[3] / 'engine')]
from paths import ROOT, build_dir
from gxboard import Video

LB, PIC_TOP = 160, 10


def planes_to_idx(words):
    """[..., 4] plane words (big-endian ints) -> [..., 16] indices"""
    bits = np.arange(15, -1, -1)
    out = np.zeros(words.shape[:-1] + (16,), np.uint8)
    for p in range(4):
        out |= (((words[..., p, None] >> bits) & 1) << p).astype(np.uint8)
    return out


def ste_picture(mem, base):
    """[256, 320] indices of the buffer's picture lines"""
    raw = bytes(mem.r_block(base + PIC_TOP * LB, 256 * LB))
    arr = np.frombuffer(raw, '>u2').reshape(256, 20, 4).astype(np.int64)
    return planes_to_idx(arr).reshape(256, 320)


def expected(v, st, pmap):
    raw = v.render_raw(st)[16:240]
    return np.ascontiguousarray(np.rot90(pmap[raw], -1))


def save(d, f, got, exp, cols):
    from PIL import Image
    Path(d).mkdir(parents=True, exist_ok=True)
    e = np.zeros_like(got)
    e[:, 48:272] = exp
    dm = np.zeros((256, 320, 3), np.uint8)
    dm[:, 48:272][got[:, 48:272] != exp] = (255, 0, 255)
    dm[:, :48][got[:, :48] != 0] = (255, 255, 0)
    dm[:, 272:][got[:, 272:] != 0] = (255, 255, 0)
    Image.fromarray(np.hstack((cols[got], cols[e], dm))).save(Path(d) / ('r%05d.png' % f))


def picture(t):
    """after t.frame(): the published buffer's base (the VBL's bookkeeping played), or None"""
    mem, sym = t.mem, t.sym
    ready = mem.r8(sym['frame_ready'])
    mem.w16(sym['prev_idx'], mem.r16(sym['shown_idx']))
    if not ready:
        return None
    mem.w8(sym['frame_ready'], 0)
    mem.w16(sym['shown_idx'], ready - 1)
    return mem.r32(sym['buf_base'] + 4 * (ready - 1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('frames', nargs='?', type=int, default=600)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--start', type=int, default=0, help='compare from this frame on')
    ap.add_argument('--every', type=int, default=1)
    ap.add_argument('--shots', default=None)
    ap.add_argument('--stop', action='store_true', help='stop at the first difference')
    ap.add_argument('--game', default='galaxian')
    ap.add_argument('--tag', default=None, help='the build in run/<tag> (build.py --sim --tag)')
    args = ap.parse_args()
    game = args.game
    sys.path[:0] = [str(ROOT / 'games' / game / 'tools'), str(ROOT / 'games' / game / 'ref')]
    lt = importlib.import_module('logic_test')
    build = build_dir(game)
    pmap = np.frombuffer((build / 'gx_penmap.bin').read_bytes(), np.uint8)
    cols = np.frombuffer((build / 'gx_colours.bin').read_bytes(), np.uint8).reshape(16, 3)
    t = lt.Lockstep(args.seed, args.tag or game + '_sim', render=True)
    v = Video(game)
    bad_frames = checked = 0
    cyc = collections.Counter()
    for f in range(args.frames):
        c0, b0 = t.cycles, t.s.blitter.cycles
        t.frame()
        base = picture(t)
        cyc['all'] += t.cycles - c0
        cyc['blit'] += t.s.blitter.cycles - b0
        cyc['n'] += 1
        if base is not None and f >= args.start and (f - args.start) % args.every == 0:
            got = ste_picture(t.mem, base)
            exp = expected(v, t.m.video_state(), pmap)
            diff = got[:, 48:272] != exp
            n = int(diff.sum())
            nb = int((got[:, :48] != 0).sum() + (got[:, 272:] != 0).sum())
            checked += 1
            if n or nb:
                bad_frames += 1
                ys, xs = np.nonzero(diff)
                print('frame %d: %d pixels differ, %d band pixels; first (y, x) at %s' % (
                    f, n, nb, list(zip(ys[:5].tolist(), xs[:5].tolist()))), flush=True)
                if args.shots:
                    save(args.shots, f, got, exp, cols)
                if args.stop:
                    t.finish()
                    break
        t.finish()
    n = max(1, cyc['n'])
    print('%s: %d frames checked (seed %d), %d differ; a frame with its picture: %d CPU cycles (logic and drawing) '
          '+ %d Blitter bus cycles (Musashi)' % ('PASS' if not bad_frames else 'FAIL', checked, args.seed, bad_frames,
                                                 cyc['all'] // n, cyc['blit'] // n))
    return int(bad_frames != 0)


if __name__ == '__main__':
    sys.exit(main())
