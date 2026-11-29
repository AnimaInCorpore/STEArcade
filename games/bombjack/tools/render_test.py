"""The STE picture (run/bombjack_sim: the translated logic and render.s on Musashi with its Blitter) against the
reference renderer, frame by frame, in the shown colours.

    python render_test.py [frames] [--seed N] [--start F] [--every K] [--shots DIR] [--stop] [--prof]

The logic runs as in logic_test.py (the reference's port schedule, ref/cover.py's inputs and cheats); every frame
render_frame draws, and the test reads the published buffer (the VBL's part is played by the test: it becomes the shown
one).  Expected: the reference's pens (machine.Video.render_raw, the RAM and latches at the frame's end) turned as
MAME's ROT90 turns them, through the pens' colours in the palette RAM and the background latch's colour table
(tools/assets.py: bj_keymap, build/bombjack/bj_maps.bin): the STE indices.  Checked from frame --start on,
every --every-th: the 224 x 256 picture exact, the side bands (screen x 0-47, 272-319: on 16-pixel groups) black.
Reports the 68000 cycles a picture (CPU and Blitter: Musashi's count of render_frame, the logic apart).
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
from machine import BombJackPort, Video
from paths import ROOT, build_dir
import cover

BUILD = build_dir('bombjack')
PCS = __import__('os').environ.get('PCS')   # (a routine: its sampled cycles by offset, with --prof)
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


def tables():
    """(the 32 latch values' tables, the maps [tables, 4096], the palettes [tables, 16, RGB])"""
    import re
    src = (BUILD / 'bj_assets.s').read_text()
    keymap = [int(x) for x in re.search(r'bj_keymap:\tdc.b (.*)', src).group(1).split(',')]
    maps = np.frombuffer((BUILD / 'bj_maps.bin').read_bytes(), np.uint8).reshape(-1, 4096)
    pals = []
    for line in re.findall(r'\tdc.w ((?:\$[0-9A-F]{3},){15}\$[0-9A-F]{3})\n', src):
        row = []
        for w in line.split(','):
            w = int(w[1:], 16)
            row.append([((((w >> sh) & 7) << 1) | ((w >> sh >> 3) & 1)) * 17 for sh in (8, 4, 0)])
        pals.append(row)
    return keymap, maps, np.array(pals, np.uint8)


def pen_map(m, keymap, maps):
    """the 128 pens' STE indices: their colours (palette RAM) through the latch's table, the rainbows' pens their
    slots"""
    p = np.frombuffer(bytes(m.mem[0x9C00:0x9D00]), np.uint8).astype(np.int32)
    key = (p[0::2] & 15) << 8 | (p[0::2] >> 4) << 4 | (p[1::2] & 15)
    pm = maps[keymap[m.bg & 31]][key].copy()
    pm[113:120], pm[121:128] = 14, 15          # (the rainbows' slots: tools/assets.py RAINBOW)
    return pm


def expected(v, m, keymap, maps):
    raw = v.render_raw(m.mem, m.bg, m.ctrl, m.flip)[16:240]
    return np.ascontiguousarray(np.rot90(pen_map(m, keymap, maps)[raw], -1))


class Harness:
    """the simulator build and the reference in lock-step (logic_test.py's schedule), a picture each frame"""

    def __init__(self, seed, prof=False, tag='bombjack_sim'):
        run = ROOT / 'run' / tag
        self.s = s = Sim(str(run / 'BOMBJACK.PRG'), run_dir=run, ram_kib=16384)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(BUILD / (tag + '.map')).items()}
        self.mem, self.cpu = s.mem, s.cpu
        self.bad = {sym['z80_badpc'], sym['z80_badpc'] + 4}
        self.a6 = sym['g_block'] + 0x8000
        self.m = m = BombJackPort(*cover.dsw(seed))
        m.cpu.afmask = 0xc1
        for a, x in ((0xB100, 0), (0xB101, 0), (0xB102, 0xF0), (0xB104, m.sw1), (0xB105, m.sw2)):
            self.mem.w8(self.addr(a), x)
        self.seed = seed
        self.rnd = random.Random(seed)
        self.state = {'two': seed in (10, 11)}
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
        m.run_to_hook(limit=20 * 67584)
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

    def frame(self, inputs=None):
        """one arcade frame and its picture -> the published buffer's base"""
        m, mem, sym, f = self.m, self.mem, self.sym, self.f
        if inputs is None:
            m.system, m.p1, m.p2 = cover.inputs(f, self.rnd, self.state)
            before = bytes(m.mem[0x8000:0x9000])
            cover.cheats(self.seed, f, m, self.state)
            after = bytes(m.mem[0x8000:0x9000])
            for i in range(0x1000):
                if before[i] != after[i]:
                    mem.w8(self.addr(0x8000 + i), after[i])
        else:
            m.system, m.p1 = inputs
        mem.w8(self.addr(0xB102), m.system)
        mem.w8(self.addr(0xB100), m.p1)
        mem.w8(self.addr(0xB101), m.p2)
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
        if ready:
            mem.w8(sym['frame_ready'], 0)
            mem.w16(sym['shown_idx'], ready - 1)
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
    ap.add_argument('--prof', action='store_true', help='sample render_frame\'s pc every 64 cycles: cycles by routine')
    ap.add_argument('--tag', default='bombjack_sim', help='the build in run/<tag> (build.py --sim --tag)')
    args = ap.parse_args()
    keymap, maps, pals = tables()
    h = Harness(args.seed, args.prof, args.tag)
    h.prof_start = args.start
    v = Video()
    bad_frames = checked = 0
    for f in range(args.frames):
        base = h.frame()
        if base is None or f < args.start or (f - args.start) % args.every:
            continue
        got = ste_picture(h.mem, base)
        exp = expected(v, h.m, keymap, maps)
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
                save(args.shots, f, got, exp, pals[keymap[h.m.bg & 31]])
            if args.stop:
                break
    n = max(1, h.cyc['n'])
    if args.prof:
        n = max(1, args.frames - args.start)
        tot = sum(h.prof.values())
        import re as _re
        g = collections.Counter()
        for k, c in h.prof.items():
            g[_re.sub(r'^(shp)_\w+', r'\1_*', k)] += c
        for k, c in g.most_common(30):
            print('%-24s %8d cycles a picture %5.1f%%' % (k, c // n, 100 * c / tot))
        for off, c in sorted(h.pcs.items()):
            print('%s+%04x %7d' % (PCS, off, c // n))
    print('%s: %d frames checked (seed %d), %d differ; a picture: render_frame %d CPU cycles + %d Blitter bus cycles; '
          'the logic %d cycles a frame (Musashi)' % ('PASS' if not bad_frames else 'FAIL', checked, args.seed,
                                                    bad_frames, h.cyc['render'] // n, h.cyc['blit'] // n,
                                                    h.cyc['logic'] // n))
    return int(bad_frames != 0)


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


if __name__ == '__main__':
    sys.exit(main())
