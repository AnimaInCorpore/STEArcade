"""The STE picture (run/zaxxon_sim: the translated logic and render.s on Musashi with its Blitter) against the
reference renderer, frame by frame, in the shown colour indices.

    python render_test.py [frames] [--seed N] [--start F] [--every K] [--shots DIR] [--stop] [--prof]

The logic runs as in logic_test.py (the reference's port schedule, ref/cover.py's inputs and cheats); every frame
render_frame draws, and the test reads the published buffer (the VBL's part is played by the test: it becomes the shown
one).  Expected: machine.Video's layers (the background, the sprites, the characters, MAME's order and wrap) turned as
MAME's ROT90 turns them, each through its colour map (tools/assets.py: build/zaxxon/zx_colours.npz: the background's
values through bgidx, the sprites' and characters' pens through pen), and the buffer's palette the one of the
background colour bank.  Checked from frame --start on, every --every-th: the 224 x 256 picture exact, the side bands
(screen x 0-47, 272-319: on 16-pixel groups) black.  Reports the 68000 cycles a picture (CPU and Blitter: Musashi's
count of render_frame, the logic apart).
"""
from pathlib import Path
import argparse
import bisect
import collections
import random
import sys
import numpy as np
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / 'ref'),
                str(Path(__file__).resolve().parents[3] / 'engine')]
from machine68k import Register as R
from sim import Sim, TRAP1
from machine import ZaxxonPort, Video, VIS_Y0, VIS_Y1
from paths import ROOT, build_dir
import cover

BUILD = build_dir('zaxxon')
PCS = __import__('os').environ.get('PCS')   # (a routine: its sampled cycles by offset, with --prof)
LB, GUARD = 160, 32


def planes_to_idx(words):
    """[..., 4] plane words (big-endian ints) -> [..., 16] indices"""
    bits = np.arange(15, -1, -1)
    out = np.zeros(words.shape[:-1] + (16,), np.uint8)
    for p in range(4):
        out |= (((words[..., p, None] >> bits) & 1) << p).astype(np.uint8)
    return out


def ste_picture(mem, base):
    """[256, 320] indices of the buffer's picture lines"""
    raw = bytes(mem.r_block(base + GUARD * LB, 256 * LB))
    arr = np.frombuffer(raw, '>u2').reshape(256, 20, 4).astype(np.int64)
    return planes_to_idx(arr).reshape(256, 320)


class Colours:
    def __init__(self):
        c = np.load(BUILD / 'zx_colours.npz')
        self.bgidx, self.pen = c['bgidx'], c['pen']
        self.pal = (c['pal0'], c['pal1'])


def expected(v, m, col):
    """[256, 224] indices: the layers of machine.Video.render_raw, each through its map"""
    if m.bg_enable:
        bmp = col.bgidx[v.background(m.bg_position, 0)].astype(np.int32)
    else:
        bmp = np.zeros((256, 256), np.int32)
    over = np.full((256, 256), -1, np.int32)
    v.sprites(over, m.spriteram)
    v.chars(over, m.videoram, m.fg_color)
    bmp[over >= 0] = col.pen[over[over >= 0]]
    return np.ascontiguousarray(np.rot90(bmp[VIS_Y0:VIS_Y1], -1))


class Harness:
    """the simulator build and the reference in lock-step (logic_test.py's schedule), a picture each frame"""

    def __init__(self, seed, prof=False, tag='zaxxon_sim'):
        run = ROOT / 'run' / tag
        self.s = s = Sim(str(run / 'ZAXXON.PRG'), run_dir=run, ram_kib=16384)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(BUILD / (tag + '.map')).items()}
        self.mem, self.cpu = s.mem, s.cpu
        self.bad = {sym['z80_badpc'], sym['z80_badpc'] + 4}
        self.a6 = sym['g_block'] + 0x8000
        self.m = m = ZaxxonPort(*cover.dsw(seed))
        m.cpu.afmask = 0xc1
        for a, x in ((0x7F00, 0), (0x7F01, 0), (0x7F02, m.dsw02), (0x7F03, m.dsw03), (0x7F04, 0)):
            self.mem.w8(self.addr(a), x)
        self.seed = seed
        self.rnd = random.Random(seed)
        self.state = {'two': seed == 10, 'nocoin': seed == 13}
        self.keys = 0
        self.cyc = collections.Counter()
        self.prof = collections.Counter() if prof else None
        self.prof_start = 0
        self.pcs = collections.Counter()
        import re as _re
        absolute = {m[1] for m in _re.finditer(r'\s0x[0-9a-f]{8} (\S+?): \S+ abs', (BUILD / (tag + '.map')).read_text())}
        labels = sorted((x, k) for k, x in sym.items() if not k.startswith(('Z', 'S0', 'L')) and k not in absolute)
        self.lv, self.labels = [x for x, _ in labels], labels
        self.run_to({sym['sim_wait']})
        m.frame = -1
        m.run_to_idle()
        m.booted = True
        self.f = 0

    def addr(self, a):
        return self.a6 + (a if a < 0x8000 else a - 0x10000)

    def run_to(self, targets, count=None):
        cpu, s = self.cpu, self.s
        total = 0
        chunk = 64 if (self.prof is not None and count == 'render' and self.f >= self.prof_start) else 2000
        while total < 2_000_000_000:
            n = cpu.execute(chunk).cycles
            total += n
            if chunk == 64:
                pc = cpu.r_pc()
                i = bisect.bisect_right(self.lv, pc) - 1
                name = self.labels[i][1] if i >= 0 else '?'
                self.prof[name] += n
                if name == PCS:
                    self.pcs[pc - self.labels[i][0]] += n
            pc = cpu.r_pc()
            if pc in targets:
                if count is not None and self.f >= self.prof_start:
                    self.cyc[count] += total
                return pc
            if pc in self.bad or s.terminated:
                raise RuntimeError('CPU stopped at %06x, d7=%08x' % (pc - s.base, cpu.r_reg(R.D7)))
            if pc == TRAP1:
                s.gemdos()
        raise RuntimeError('CPU timeout at %06x' % (cpu.r_pc() - s.base))

    def resume(self):
        sp = self.cpu.r_reg(R.A7)
        self.cpu.w_pc(self.mem.r32(sp))
        self.cpu.w_reg(R.A7, sp + 4)

    def set_inputs(self, inp):
        """the reference's inputs and the runtime's (as its VBL makes them: SW00, SW01, the start keys, the coin keys'
        presses into the latches while U55 enables them)"""
        m, mem, sym = self.m, self.mem, self.sym
        m.set_inputs(**inp)
        mem.w8(self.addr(0x7F00), m.sw00)
        mem.w8(self.addr(0x7F01), m.sw01)
        mem.w8(sym['sw100_keys'], m.sw100)
        k = (1 if inp.get('coin') else 0) | (2 if inp.get('coin2') else 0)
        presses = k & ~self.keys
        self.keys = k
        st = mem.r8(sym['coin_status'])
        for n in range(2):
            if presses & (1 << n) and mem.r8(self.addr(0xC000 + n)) & 1:
                st |= 0x20 << n
        mem.w8(sym['coin_status'], st)
        mem.w8(self.addr(0x7F04), (m.sw100 & 0x1F) | st)

    def frame(self, inputs=None):
        """one arcade frame and its picture -> the published buffer's base"""
        m, mem, sym, f = self.m, self.mem, self.sym, self.f
        self.set_inputs(cover.inputs(f, self.rnd, self.state) if inputs is None else inputs)
        if inputs is None:
            before = bytes(m.ram)
            cover.cheats(self.seed, f, m)
            for i in range(0x1000):
                if before[i] != m.ram[i]:
                    mem.w8(self.addr(0x6000 + i), m.ram[i])
        mem.w8(sym['vbl_pending'], 1)
        m.frame = f
        m.run_frame_port()
        self.resume()
        self.run_to({sym['sim_render_start']}, 'logic')
        self.resume()
        b0 = self.s.blitter.cycles
        self.run_to({sym['sim_frame_done']}, 'render')
        if self.f >= self.prof_start:
            self.cyc['blit'] += self.s.blitter.cycles - b0
            self.cyc['n'] += 1
        ready = mem.r8(sym['frame_ready'])            # (vbl_video's bookkeeping: the published buffer shown)
        mem.w16(sym['prev_idx'], mem.r16(sym['shown_idx']))
        self.pal_bank = None
        if ready:
            mem.w8(sym['frame_ready'], 0)
            mem.w16(sym['shown_idx'], ready - 1)
            p = mem.r32(sym['pal_ptr'] + 4 * (ready - 1))
            self.pal_bank = 0 if p == sym['zx_pal0'] else 1 if p == sym['zx_pal1'] else -1
        base = mem.r32(sym['buf_base'] + 4 * (ready - 1)) if ready else None
        self.resume()
        self.run_to({sym['sim_wait']})
        self.f += 1
        return base


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('frames', nargs='?', type=int, default=600)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--start', type=int, default=0, help='compare from this frame on')
    ap.add_argument('--every', type=int, default=1)
    ap.add_argument('--shots', default=None)
    ap.add_argument('--stop', action='store_true', help='stop at the first difference')
    ap.add_argument('--quiet', action='store_true')
    ap.add_argument('--prof', action='store_true', help='sample render_frame\'s pc every 64 cycles: cycles by routine')
    ap.add_argument('--tag', default='zaxxon_sim', help='the build in run/<tag> (build.py --sim --tag)')
    args = ap.parse_args()
    col = Colours()
    h = Harness(args.seed, args.prof, args.tag)
    h.prof_start = args.start
    v = Video()
    bad_frames = checked = 0
    for f in range(args.frames):
        base = h.frame()
        if base is None or f < args.start or (f - args.start) % args.every:
            continue
        got = ste_picture(h.mem, base)
        exp = expected(v, h.m, col)
        diff = got[:, 48:272] != exp
        n = int(diff.sum())
        nb = int((got[:, :48] != 0).sum() + (got[:, 272:] != 0).sum())
        pal_bad = h.pal_bank != (1 if h.m.bg_color else 0)
        checked += 1
        if n or nb or pal_bad:
            bad_frames += 1
            ys, xs = np.nonzero(diff)
            print('frame %d: %d pixels differ, %d band pixels%s; first (y, x) at %s' % (
                f, n, nb, ', the wrong palette' if pal_bad else '', list(zip(ys[:5].tolist(), xs[:5].tolist()))),
                flush=True)
            if args.shots:
                save(args.shots, f, got, exp, col)
            if args.stop:
                break
        elif not args.quiet and checked % 200 == 0:
            print('%d pictures exact (frame %d)' % (checked, f), flush=True)
    n = max(1, h.cyc['n'])
    if args.prof:
        n = max(1, args.frames - args.start)
        tot = sum(h.prof.values())
        import re as _re
        g = collections.Counter()
        for k, c in h.prof.items():
            g[_re.sub(r'^(zsh)_\w+', r'\1_*', k)] += c
        for k, c in g.most_common(30):
            print('%-24s %8d cycles a picture %5.1f%%' % (k, c // n, 100 * c / tot))
        for off, c in sorted(h.pcs.items()):
            print('%s+%04x %7d' % (PCS, off, c // n))
    print('%s: %d frames checked (seed %d), %d differ; a picture: render_frame %d CPU cycles + %d Blitter bus cycles; '
          'the logic %d cycles a frame (Musashi)' % ('PASS' if not bad_frames else 'FAIL', checked, args.seed,
                                                    bad_frames, h.cyc['render'] // n, h.cyc['blit'] // n,
                                                    h.cyc['logic'] // n))
    return int(bad_frames != 0)


def save(d, f, got, exp, col):
    from PIL import Image
    cols = np.array(col.pal[0], np.uint8)
    Path(d).mkdir(parents=True, exist_ok=True)
    e = np.zeros_like(got)
    e[:, 48:272] = exp
    dm = np.zeros((256, 320, 3), np.uint8)
    dm[:, 48:272][got[:, 48:272] != exp] = (255, 0, 255)
    dm[:, :48][got[:, :48] != 0] = (255, 255, 0)
    dm[:, 272:][got[:, 272:] != 0] = (255, 255, 0)
    Image.fromarray(np.hstack((cols[got], cols[e], dm))).save(Path(d) / ('r%05d.png' % f))


if __name__ == '__main__':
    sys.exit(main())
