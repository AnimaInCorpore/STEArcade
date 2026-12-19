"""The STE picture (run/jailbrek_sim: the translated logic and render.s on Musashi with its Blitter) against the
reference renderer, frame by frame, in the shown colours.

    python render_test.py [frames] [--seed N] [--start F] [--every K] [--shots DIR] [--stop] [--prof]

The logic runs as in logic_test.py (the reference's port schedule, ref/cover.py's inputs and cheats); every frame
render_frame draws, the test calls the VBL's vbl_video and reads the published buffer as its video registers show it
(base, fine scroll, line width: a wrong line width shows as a wrong picture).  Expected: the reference's pens (machine.Video.render_raw at the frame's end, raw lines 16-239) through the pen
map (tools/assets.py: build/jailbrek/jb_penmap.bin).  Checked from frame --start on, every --every-th: the 240 x 224
picture exact, the side bands (screen x 0-47, 288-319: on 16-pixel groups) black.  Reports the 68000 cycles a picture
(CPU and Blitter: Musashi's count of render_frame, the logic apart).
"""
from pathlib import Path
import argparse
import os
import bisect
import collections
import random
import sys
import numpy as np
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / 'ref'),
                str(Path(__file__).resolve().parents[3] / 'engine')]
from machine68k import Register as R
from sim import Sim, TRAP1
from machine import JailBreakPort, Video
from paths import ROOT, build_dir
import cover

BUILD = build_dir('jailbrek')
PCS = __import__('os').environ.get('PCS')   # (a routine: its sampled cycles by offset, with --prof)
LB, PIC_TOP, LINES, LEFT, PICW = 168, 20, 224, 48, 240      # (LB: render.s's; PICW: the arcade's picture; the buffer's groups
                                                            # are 256 wide)
AREAS = ((0x0000, 0x2040),)


def planes_to_idx(words):
    """[..., 4] plane words (big-endian ints) -> [..., 16] indices"""
    bits = np.arange(15, -1, -1)
    out = np.zeros(words.shape[:-1] + (16,), np.uint8)
    for p in range(4):
        out |= (((words[..., p, None] >> bits) & 1) << p).astype(np.uint8)
    return out


def fine_of(mem, sym, base):
    """the hardware scroll's fine offset the buffer at base is shown with (buf_fine)"""
    if 'buf_fine' not in sym:
        return 0
    for i in range(3):
        if mem.r32(sym['buf_base'] + 4 * i) == base:
            return mem.r16(sym['buf_fine'] + 2 * i)
    raise RuntimeError('no buffer at %x' % base)


def shown(s):
    """the video registers as the program left them: (video base, fine scroll, line width)"""
    io = s.io
    return io[0x201] << 16 | io[0x203] << 8 | io[0x20D], io[0x265] & 15, io[0x20F]


def call(h, label):
    """the program's subroutine `label` (returning to sim_render_ret), the CPU's pc and stack kept"""
    cpu, mem, sym = h.cpu, h.mem, h.sym
    pc, a7 = cpu.r_pc(), cpu.r_reg(R.A7)
    mem.w32(a7 - 64, sym['sim_render_ret'])
    cpu.w_reg(R.A7, a7 - 64)
    cpu.w_pc(sym[label])
    h.run_to({sym['sim_render_ret']})
    cpu.w_reg(R.A7, a7)
    cpu.w_pc(pc)


def ste_picture(mem, base, fine=0, linewid=None):
    """[224, 320] indices of the picture lines as the shifter shows the buffer at base: a line starts `fine` pixels in
    (HSCROLL; with it the shifter reads a group more, 84 words, else 80), the next line `linewid` words after the words
    read ($ffff820f: an unsigned byte, as the STE's and Hatari's video.c add it).  linewid None: render.s's for LB"""
    read = 168 if fine else 160
    if linewid is None:
        linewid = (LB - read) // 2
    step = read + 2 * (linewid & 0xFF)
    raw = bytes(mem.r_block(base + PIC_TOP * step, (LINES - 1) * step + 168))
    arr = np.frombuffer(raw, '>u2')
    w = step // 2
    rows = np.stack([arr[y * w:y * w + 84] for y in range(LINES)]).reshape(LINES, 21, 4).astype(np.int64)
    return planes_to_idx(rows).reshape(LINES, 336)[:, fine:fine + 320]


def expected(v, m, pmap):
    return pmap[v.render_raw(m.mem)[16:240, 8:248]]


class Harness:
    """the simulator build and the reference in lock-step (logic_test.py's schedule), a picture each frame"""

    def __init__(self, seed, prof=False, tag='jailbrek_sim'):
        run = ROOT / 'run' / tag
        self.s = s = Sim(str(run / 'JAILBREK.PRG'), run_dir=run, ram_kib=16384)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(BUILD / (tag + '.map')).items()}
        self.mem, self.cpu = s.mem, s.cpu
        self.bad = {sym['main_badpc'], sym['main_badpc'] + 4}
        self.base = sym['jb_mem']
        self.m = m = JailBreakPort(*cover.dsw(seed))
        self.mem.w8(sym['io_dsw1'], m.dsw1)
        self.mem.w8(sym['io_dsw2'], m.dsw2)
        self.mem.w8(sym['io_dsw3'], m.dsw3)
        for n in ('io_sys', 'io_p1', 'io_p2'):
            self.mem.w8(sym[n], 0xFF)
        self.seed = seed
        self.rnd = random.Random(seed)
        self.state = {'two': seed in (4, 6)}
        self.cyc = collections.Counter()
        self.prof = collections.Counter() if prof else None
        self.prof_start = 0
        self.prof_what = 'render'
        self.pcs = collections.Counter()
        import re as _re
        absolute = {m[1] for m in _re.finditer(r'\s0x[0-9a-f]{8} (\S+?): \S+ abs', (BUILD / (tag + '.map')).read_text())}
        labels = sorted((x, k) for k, x in sym.items() if not k.startswith(('L',) if os.environ.get('PROF_M') else ('M0', 'L')) and k not in absolute)
        self.lv, self.labels = [x for x, _ in labels], labels
        self.run_to({sym['sim_wait']})
        m.frame = -1
        m.run_to_idle()
        m.booted = True
        self.f = 0

    def run_to(self, targets, count=None):
        cpu, s = self.cpu, self.s
        total = 0
        chunk = 64 if (self.prof is not None and count == self.prof_what and self.f >= self.prof_start) else 2000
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
            if self.seed == 13:                  # (the search bot's recorded play: tools/play_search.py, lives cheat from 420)
                if not hasattr(self, 'replay'):
                    self.replay = cover.replay_ticks()
                m.system, m.p1 = self.replay[f % len(self.replay)]
                m.p2 = 0xFF
            else:
                m.system, m.p1, m.p2 = cover.inputs(f, self.rnd, self.state)
            before = bytes(m.mem)
            if self.seed == 13:
                if f >= 420:
                    m.mem[cover.LIVES1] = 8
            else:
                cover.cheats(self.seed, f, m, self.state)
            after = bytes(m.mem)
            for lo, hi in AREAS:
                for a in range(lo, hi):
                    if before[a] != after[a]:
                        mem.w8(self.base + a, after[a])
        else:
            m.system, m.p1 = inputs
        for n, x in (('io_sys', m.system), ('io_p1', m.p1), ('io_p2', m.p2)):
            mem.w8(sym[n], x)
        mem.w8(sym['vbl_pending'], 1)
        m.frame = f
        m.run_frame_port()
        m.frame = f
        self.resume()
        self.run_to({sym['sim_render_start']}, 'logic')
        self.resume()
        b0 = self.s.blitter.cycles
        self.run_to({sym['sim_frame_done']}, 'render')
        if self.f >= self.prof_start:
            self.cyc['blit'] += self.s.blitter.cycles - b0
            self.cyc['n'] += 1
        ready = mem.r8(sym['frame_ready'])
        call(self, 'vbl_video')                       # (the VBL's part: the published buffer shown, the video registers set)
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
    ap.add_argument('--prof', nargs='?', const='render', choices=('render', 'logic'),
                    help='sample the pc every 64 cycles of the picture (render_frame) or of the logic: cycles by routine')
    ap.add_argument('--tag', default='jailbrek_sim', help='the build in run/<tag> (build.py --sim --tag)')
    args = ap.parse_args()
    pmap = np.frombuffer((BUILD / 'jb_penmap.bin').read_bytes(), np.uint8)
    h = Harness(args.seed, args.prof, args.tag)
    h.prof_start = args.start
    h.prof_what = args.prof or 'render'
    v = Video()
    bad_frames = checked = 0
    for f in range(args.frames):
        base = h.frame()
        if base is None or f < args.start or (f - args.start) % args.every:
            continue
        vbase, fine, lw = shown(h.s)                  # (as the shifter shows it: the registers vbl_video wrote)
        assert vbase == base and fine == fine_of(h.mem, h.sym, base), (hex(vbase), hex(base), fine)
        got = ste_picture(h.mem, base, fine, lw)
        if h.m.ctrl[4] & 8:
            continue                              # (the cocktail flip: not in the reference renderer)
        exp = expected(v, h.m, pmap)
        diff = got[:, LEFT:LEFT + PICW] != exp
        n = int(diff.sum())
        nb = int((got[:, :LEFT] != 0).sum() + (got[:, LEFT + PICW:] != 0).sum())
        checked += 1
        if n or nb:
            bad_frames += 1
            ys, xs = np.nonzero(diff)
            print('frame %d: %d pixels differ, %d band pixels; first (y, x) at %s' % (
                f, n, nb, list(zip(ys[:5].tolist(), xs[:5].tolist()))), flush=True)
            if args.shots:
                save(args.shots, f, got, exp)
            if args.stop:
                break
        elif args.shots and f % 500 == 0:
            save(args.shots, f, got, exp)
    n = max(1, h.cyc['n'])
    if args.prof:
        n = max(1, args.frames - args.start)
        tot = sum(h.prof.values())
        for k, c in h.prof.most_common(int(os.environ.get('PROF_N', 30))):
            print('%-24s %8d cycles a picture %5.1f%%' % (k, c // n, 100 * c / tot))
        for off, c in sorted(h.pcs.items()):
            print('%s+%04x %7d' % (PCS, off, c // n))
    print('%s: %d frames checked (seed %d), %d differ; a picture: render_frame %d CPU cycles + %d Blitter bus cycles; '
          'the logic %d cycles a frame (Musashi)' % ('PASS' if not bad_frames else 'FAIL', checked, args.seed,
                                                    bad_frames, h.cyc['render'] // n, h.cyc['blit'] // n,
                                                    h.cyc['logic'] // n))
    return int(bad_frames != 0)


def save(d, f, got, exp):
    from PIL import Image
    cols = np.frombuffer((BUILD / 'jb_colours.bin').read_bytes(), np.uint8).reshape(16, 3)
    Path(d).mkdir(parents=True, exist_ok=True)
    e = np.zeros_like(got)
    e[:, LEFT:LEFT + PICW] = exp
    dm = np.zeros((LINES, 320, 3), np.uint8)
    dm[:, LEFT:LEFT + PICW][got[:, LEFT:LEFT + PICW] != exp] = (255, 0, 255)
    dm[:, :LEFT][got[:, :LEFT] != 0] = (255, 255, 0)
    dm[:, LEFT + PICW:][got[:, LEFT + PICW:] != 0] = (255, 255, 0)
    Image.fromarray(np.hstack((cols[got], cols[e], dm))).save(Path(d) / ('r%05d.png' % f))


if __name__ == '__main__':
    sys.exit(main())
