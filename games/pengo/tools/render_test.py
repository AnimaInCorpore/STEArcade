"""The STE picture (run/pengo_sim: the translated logic and Pac-Man's renderer on Musashi with its Blitter) against the
reference renderer, frame by frame.

    python render_test.py [frames] [--seed N] [--start F] [--every K] [--shots DIR] [--stop] [--prof]

The logic runs as in logic_test.py (Lockstep: the reference's port schedule, ref/cover.py's inputs and cheats); at
every arcade frame's end render_frame draws, and the test reads the published buffer (the VBL's part is played by the
test: it becomes the shown one).  Expected: the reference's colour indices (machine.Pengo.render_raw, & 15: the STE
pixel is the index in the palette bank) turned as MAME's ROT90 turns them, the 274 shown lines (tools/assets.py SHOWN),
and the buffer's palette bank (render.s buf_pal) the reference's latch bit 2.  Checked from frame --start on, every
--every-th: the 224 x 274 picture exact, the side bands (screen x 0-47, 272-319) black.  Reports the 68000 cycles a
picture (CPU and Blitter: Musashi's count of render_frame, the logic apart).
"""
from pathlib import Path
import argparse
import bisect
import collections
import re
import sys
import numpy as np
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / 'ref'),
                str(Path(__file__).resolve().parents[3] / 'engine')]
from machine import Gfx
from logic_test import Lockstep, BUILD
from assets import SHOWN, GT

LB = 160
NL = len(SHOWN)                                     # 274: what Hatari shows with both borders open


def planes_to_idx(words):
    """[..., 4] plane words (big-endian ints) -> [..., 16] indices"""
    bits = np.arange(15, -1, -1)
    out = np.zeros(words.shape[:-1] + (16,), np.uint8)
    for p in range(4):
        out |= (((words[..., p, None] >> bits) & 1) << p).astype(np.uint8)
    return out


def ste_picture(mem, base, lines=NL):
    """[lines, 320] indices of the buffer's shown lines"""
    raw = bytes(mem.r_block(base + GT * LB, lines * LB))
    arr = np.frombuffer(raw, '>u2').reshape(lines, 20, 4).astype(np.int64)
    return planes_to_idx(arr).reshape(lines, 320)


def expected(m):
    raw = m.render_raw() & 15                           # [raw y 224][raw x 288]
    turned = np.rot90(raw, -1)                          # [raw x (the line) 288][X 224]
    return np.ascontiguousarray(turned[SHOWN])


class Harness(Lockstep):
    """Lockstep with the renderer, a picture each frame (self.base: the published buffer)"""

    def __init__(self, seed, prof=False, tag='pengo_sim'):
        super().__init__(seed, tag, ram_kib=16384, stub_render=False)
        self.cyc = collections.Counter()
        self.prof = collections.Counter() if prof else None
        self.prof_start = 0
        absolute = {g[1] for g in re.finditer(r'\s0x[0-9a-f]{8} (\S+?): \S+ abs', (BUILD / (tag + '.map')).read_text())}
        labels = sorted((x, k) for k, x in self.sym.items() if not k.startswith(('Z', 'S0', 'L')) and k not in absolute)
        self.lv, self.labels = [x for x, _ in labels], labels
        self.boot()

    def sample(self, targets):
        cpu = self.cpu
        while True:
            n = cpu.execute(64).cycles
            self.cycles += n
            pc = cpu.r_pc()
            i = bisect.bisect_right(self.lv, pc) - 1
            self.prof[self.labels[i][1] if i >= 0 else '?'] += n
            if pc in targets:
                return

    def frame_pic(self):
        """one arcade frame and its picture -> the published buffer's base (None: none published)"""
        sym, f = self.sym, self.f
        m, mem = self.m, self.mem
        import cover
        cover.apply_inputs(m, f, self.rnd, self.state)
        before = bytes(m.ram)
        cover.cheats(self.seed, f, m, self.state)
        after = bytes(m.ram)
        for i in range(len(after)):
            if before[i] != after[i]:
                mem.w8(self.addr(0x8000 + i), after[i])
        self.ports()
        mem.w8(sym['vbl_pending'], 1)
        m.frame = f
        m.run_frame_port()
        self.resume()
        c0 = self.cycles
        hit = self.run_to({sym['sim_render_start'], sym['sim_frame_done']})
        if f >= self.prof_start:
            self.cyc['logic'] += self.cycles - c0
        if hit == sym['sim_render_start']:
            self.resume()
            self.picture(f)
            if self.prof is None or f < self.prof_start:
                c0 = self.cycles
                b0 = self.s.blitter.cycles
                self.run_to({sym['sim_frame_done']})
                if f >= self.prof_start:
                    self.cyc['render'] += self.cycles - c0
                    self.cyc['blit'] += self.s.blitter.cycles - b0
                    self.cyc['n'] += 1
                self.publish()
        self.resume()
        self.run_to({sym['sim_wait']})
        self.f += 1
        return self.base

    def picture(self, f):
        """--prof: render_frame sampled from sim_render_start to sim_frame_done"""
        if self.prof is not None and f >= self.prof_start:
            c0, b0 = self.cycles, self.s.blitter.cycles
            self.sample({self.sym['sim_frame_done']})
            self.cyc['render'] += self.cycles - c0
            self.cyc['blit'] += self.s.blitter.cycles - b0
            self.cyc['n'] += 1
            self.publish()

    def publish(self):
        """vbl_video's bookkeeping: the published buffer shown"""
        mem, sym = self.mem, self.sym
        ready = mem.r8(sym['frame_ready'])
        mem.w16(sym['prev_idx'], mem.r16(sym['shown_idx']))
        self.base = None
        if ready:
            mem.w8(sym['frame_ready'], 0)
            mem.w16(sym['shown_idx'], ready - 1)
            self.base = mem.r32(sym['buf_base'] + 4 * (ready - 1))
            self.bank = mem.r8(sym['buf_pal'] + ready - 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('frames', nargs='?', type=int, default=600)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--start', type=int, default=0, help='compare from this frame on')
    ap.add_argument('--every', type=int, default=1)
    ap.add_argument('--shots', default=None)
    ap.add_argument('--stop', action='store_true', help='stop at the first difference')
    ap.add_argument('--prof', action='store_true', help='sample render_frame\'s pc every 64 cycles: cycles by routine')
    ap.add_argument('--tag', default='pengo_sim', help='the build in run/<tag> (build.py --sim --tag)')
    args = ap.parse_args()
    h = Harness(args.seed, args.prof, args.tag)
    h.prof_start = args.start
    bad_frames = checked = 0
    banks = collections.Counter()
    for f in range(args.frames):
        h.base = None
        base = h.frame_pic()
        if base is None or f < args.start or (f - args.start) % args.every:
            continue
        got = ste_picture(h.mem, base)
        exp = expected(h.m)
        diff = got[:, 48:272] != exp
        n = int(diff.sum())
        nb = int((got[:, :48] != 0).sum() + (got[:, 272:] != 0).sum())
        bank_ok = h.bank == h.m.latch[2]
        banks[(h.m.latch[2], h.m.latch[6], h.m.latch[7])] += 1
        checked += 1
        if n or nb or not bank_ok:
            bad_frames += 1
            ys, xs = np.nonzero(diff)
            print('frame %d: %d pixels differ, %d band pixels, palette bank %d (reference %d); first (display line, '
                  'X) at %s' % (f, n, nb, h.bank, h.m.latch[2], list(zip(ys[:5].tolist(), xs[:5].tolist()))),
                  flush=True)
            if args.shots:
                save(args.shots, f, got, exp, h.m.latch[2])
            if args.stop:
                break
    n = max(1, h.cyc['n'])
    if args.prof:
        tot = sum(h.prof.values())
        g = collections.Counter()
        for k, c in h.prof.items():
            g[re.sub(r'^(shp|tconv)_\w+', r'\1_*', k)] += c
        for k, c in g.most_common(30):
            print('%-24s %8d cycles a picture %5.1f%%' % (k, c // n, 100 * c / tot))
    print('%s: %d frames checked (seed %d), %d differ; banks (palette, colours, gfx) seen %s; a picture: render_frame '
          '%d CPU cycles + %d Blitter bus cycles; the logic %d cycles a frame (Musashi)' % (
              'PASS' if not bad_frames else 'FAIL', checked, args.seed, bad_frames, dict(banks),
              h.cyc['render'] // n, h.cyc['blit'] // n, h.cyc['logic'] // max(1, args.frames - args.start)))
    return int(bad_frames != 0)


def save(d, f, got, exp, bank):
    from PIL import Image
    cols = np.array(Gfx().palette[16 * bank:16 * bank + 16], np.uint8)
    Path(d).mkdir(parents=True, exist_ok=True)
    e = np.zeros_like(got)
    e[:, 48:272] = exp
    dm = np.zeros(got.shape + (3,), np.uint8)
    dm[:, 48:272][got[:, 48:272] != exp] = (255, 0, 255)
    dm[:, :48][got[:, :48] != 0] = (255, 255, 0)
    dm[:, 272:][got[:, 272:] != 0] = (255, 255, 0)
    Image.fromarray(np.hstack((cols[got], cols[e], dm))).save(Path(d) / ('r%05d.png' % f))


if __name__ == '__main__':
    sys.exit(main())
