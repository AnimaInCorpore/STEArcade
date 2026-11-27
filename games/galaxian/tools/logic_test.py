"""Frame by frame: the translated program (run/galaxian_sim, Musashi) against the reference's port schedule
(machine.GalaxianPort.run_frame_port) through attract, coin, start and play.

    python logic_test.py [frames] [--seed N] [--quiet] [--tag T]     (seeds as ref/cover.py: cheats, DIP switches)

Compared every frame: the RAM $4000-$43FF (the stack bytes only a merged `push rr; pop rr'` would have written are
dead below SP and left out), the video RAM $5000-$53FF, the object RAM $5800-$58FF, the NMI enable ($7001), the stars
($7004) and the sound's latch ($6004-$6007, $6800-$6807 bit 0, the pitch $7800) at the frame's end.  Every changed
video RAM cell must be listed (gen.py tile_marks: cell_list / cell_dirty).  Reports the 68000 cycles of the logic a
frame (Musashi; the drawing is switched off: render_frame returns at once).
"""
from pathlib import Path
import argparse
import random
import re
import sys
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / 'ref'),
                str(Path(__file__).resolve().parents[3] / 'engine')]
from machine68k import Register as R
from sim import Sim, TRAP1
from machine import GalaxianPort
from paths import ROOT, build_dir
import cover

BUILD = build_dir('galaxian')
IN0, IN1, IN2, WDOG = 0x8100, 0x8101, 0x8102, 0x8103
RAM = ((0x4000, 0x4400), (0x5000, 0x5400), (0x5800, 0x5900))


class Lockstep:
    """the simulator build and the reference in the port's schedule"""

    def __init__(self, seed, tag='galaxian_sim', render=False):
        run = ROOT / 'run' / tag
        self.s = s = Sim(str(run / 'GALAXIAN.PRG'), run_dir=run, ram_kib=16384)
        if not render:
            s.mem.set_trace_mode(False)          # (no I/O callbacks: the Blitter would not run)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(BUILD / (tag + '.map')).items()}
        self.mem, self.cpu = s.mem, s.cpu
        if not render:
            self.mem.w16(sym['render_frame'], 0x4e75)
        self.bad = {sym['z80_badpc'], sym['z80_badpc'] + 4}
        self.a6 = sym['g_block'] + 0x8000
        self.m = m = GalaxianPort(*cover.dips(seed))
        m.cpu.afmask = 0xc1
        for a, v in ((IN0, m.dips[0]), (IN1, m.dips[1]), (IN2, m.dips[2]), (WDOG, 0xFF)):
            self.mem.w8(self.addr(a), v)
        self.seed = seed
        self.rnd = random.Random(seed)
        self.state = {'two': seed in (9, 10)}
        if seed == 13:
            self.state['coin_at'] = 10 ** 9
        self.merged = set()
        for line in (BUILD / 'code_main.s').read_text().splitlines():
            hit = re.match(r'^Z([0-9A-F]{4}):\t\t; push .* \(merged\)', line)
            if hit:
                self.merged.add(int(hit[1], 16))
        self.dead, site = set(), [0]
        step0, write0 = m.cpu.step, m.cpu.wr8

        def ref_step():
            site[0] = m.cpu.pc
            return step0()

        def ref_write(a, v):
            (self.dead.add if site[0] in self.merged else self.dead.discard)(a)
            return write0(a, v)

        m.cpu.step, m.cpu.wr8 = ref_step, ref_write
        self.cycles = 0
        self.run_to({sym['sim_wait']})
        m.frame = -1
        m.run_to_idle()
        m.booted = True
        m.frame = 0
        self.f = 0

    def addr(self, a):
        return self.a6 + (a if a < 0x8000 else a - 0x10000)

    def run_to(self, targets):
        cpu, s = self.cpu, self.s
        total = 0
        while total < 400_000_000:
            total += cpu.execute(2000).cycles
            pc = cpu.r_pc()
            if pc in targets:
                self.cycles += total
                return pc
            if pc in self.bad or s.terminated:
                raise RuntimeError('CPU stopped at %06x, d7=%08x, log=%s' % (pc - s.base, cpu.r_reg(R.D7), s.log[-3:]))
            if pc == TRAP1:
                s.gemdos()
        raise RuntimeError('CPU timeout at %06x' % (cpu.r_pc() - s.base))

    def resume(self):
        sp = self.cpu.r_reg(R.A7)
        self.cpu.w_pc(self.mem.r32(sp))
        self.cpu.w_reg(R.A7, sp + 4)

    def frame(self):
        """one arcade frame in both; returns at sim_frame_done (the picture drawn when render)"""
        m, mem, sym, f = self.m, self.mem, self.sym, self.f
        m.in0, m.in1 = cover.inputs(f, self.rnd, self.state, self.seed)
        mem.w8(self.addr(IN0), m.in0 | m.dips[0])
        mem.w8(self.addr(IN1), m.in1 | m.dips[1])
        before = bytes(m.mem[0x4000:0x4400])
        cover.cheats(self.seed, f, m, self.state)
        after = bytes(m.mem[0x4000:0x4400])
        for i in range(0x400):
            if before[i] != after[i]:
                mem.w8(self.addr(0x4000 + i), after[i])
        mem.w8(sym['vbl_pending'], 1)
        m.frame = f
        m.run_frame_port()
        self.resume()
        if self.run_to({sym['sim_frame_done'], sym['sim_render_start']}) != sym['sim_frame_done']:
            self.resume()
            self.run_to({sym['sim_frame_done']})

    def finish(self):
        self.resume()
        self.run_to({self.sym['sim_wait']})
        self.f += 1

    def compare(self):
        m, mem, f = self.m, self.mem, self.f
        sp = m.cpu.sp
        for lo, hi in RAM:
            want = bytes(m.mem[lo:hi])
            got = bytes(mem.r_block(self.addr(lo), hi - lo))
            diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and lo + i not in self.dead and
                    not (sp - 64 <= lo + i < sp)]
            if diff:
                raise RuntimeError('frame %d: %d RAM differences, ref pc %04x %s' % (
                    f, len(diff), m.cpu.pc, [(hex(a), hex(got[a - lo]), hex(want[a - lo])) for a in diff[:12]]))
        got = [mem.r8(self.addr(a)) & 1 for a in (0x7001, 0x7004)]
        if got != [m.nmi_enable, m.stars_on]:
            raise RuntimeError('frame %d: NMI enable / stars %s, reference %s' % (f, got, [m.nmi_enable, m.stars_on]))
        got = [mem.r8(self.addr(0x6800 + r)) & 1 for r in range(8)] + \
              [mem.r8(self.addr(0x6004 + r)) & 1 for r in range(4)] + [mem.r8(self.addr(0x7800))]
        want = m.sound + m.lfo + [m.pitch]
        if f > 0 and got != want:
            raise RuntimeError('frame %d: the sound latch %s, reference %s' % (f, got, want))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('frames', nargs='?', type=int, default=3000)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--quiet', action='store_true')
    ap.add_argument('--tag', default='galaxian_sim', help='the build in run/<tag> (build.py --sim --tag)')
    args = ap.parse_args()
    t = Lockstep(args.seed, args.tag)
    sym, mem = t.sym, t.mem
    last = [None]

    def cells(f):
        now = bytes(mem.r_block(t.addr(0x5000), 0x400))
        marks = bytes(mem.r_block(sym['cell_dirty'], 1024))
        listed = sorted(mem.r16(sym['cell_list'] + 2 * k) for k in range((mem.r32(sym['cell_ptr']) - sym['cell_list']) // 2))
        if listed != sorted(i for i in range(1024) if marks[i]):
            raise RuntimeError('frame %d: cell_list and cell_dirty disagree' % f)
        if last[0] is not None and not mem.r8(sym['tiles_all']):
            for i in range(0x400):
                if now[i] != last[0][i] and not marks[i]:
                    raise RuntimeError('frame %d: %04x changed, its cell not listed (a writer missing in gen.py)' % (
                        f, 0x5000 + i))
        last[0] = now
        for i in range(1024):
            mem.w8(sym['cell_dirty'] + i, 0)
        mem.w32(sym['cell_ptr'], sym['cell_list'])
        mem.w8(sym['tiles_all'], 0)

    t.compare()
    cells(-1)
    t.cycles = 0
    for f in range(args.frames):
        t.frame()
        t.compare()
        t.finish()
        cells(f)
        if f % 1000 == 999 and not args.quiet:
            print('%d frames exact' % (f + 1), flush=True)
    print('PASS: %d frames (seed %d), RAM, video and object RAM, NMI enable, stars, sound latch exact; every video '
          'RAM change marked' % (args.frames, args.seed))
    print('68000 cycles a frame (the logic, no drawing; Musashi): %d' % (t.cycles // args.frames))


if __name__ == '__main__':
    main()
