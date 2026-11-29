"""Frame by frame: the translated program (run/ladybug_sim, Musashi) against the reference's port schedule
(machine.LadyBugPort.run_frame_port) through attract, coin, start and play.

    python logic_test.py [frames] [--seed N]      (seeds as ref/cover.py: cheats, DIP switches)

Compared every frame: the RAM $6000-$6FFF (the stack bytes only a merged `push rr; pop rr'` would have written are
dead below SP and left out, as the 64 bytes below SP), the sprite RAM $7000-$73FF, the video RAM $D000-$D7FF, the
flip latch ($A000 bit 0), the hooks' phase and IN1's VBLANK bits, the SN76489 bytes of the frame.  Every changed video
RAM cell must be listed (gen.py tile_marks: cell_list / cell_dirty).  Reports the 68000 cycles of the logic a frame
(Musashi; the drawing is switched off: render_frame returns at once).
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
from machine import LadyBugPort
from paths import ROOT, build_dir
import cover

BUILD = build_dir('ladybug')
IN_DSW0, IN_DSW1 = 0x9002, 0x9003
CELLS = 1024


class Runtime:
    """the simulator build with the addresses the tests use"""

    def __init__(self, tag='ladybug_sim'):
        run = ROOT / 'run' / tag
        self.s = s = Sim(str(run / 'LADYBUG.PRG'), run_dir=run)
        s.mem.set_trace_mode(False)
        self.sym = {k: v + s.base for k, v in s.symbols(BUILD / (tag + '.map')).items()}
        self.mem, self.cpu = s.mem, s.cpu
        self.bad = {self.sym['z80_badpc'], self.sym['z80_badpc'] + 4}
        self.a6 = self.sym['g_block'] + 0x8000
        self.cycles = 0

    def addr(self, a):
        return self.a6 + (a if a < 0x8000 else a - 0x10000)

    def run_to(self, targets):
        s, cpu = self.s, self.cpu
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
        cpu, mem = self.cpu, self.mem
        sp = cpu.r_reg(R.A7)
        cpu.w_pc(mem.r32(sp))
        cpu.w_reg(R.A7, sp + 4)

    def set_inputs(self, m):
        """the reference's inputs into the runtime's (the hook copies them into the block at the frame's start)"""
        mem, sym = self.mem, self.sym
        mem.w8(sym['lb_p1'], m.in0 & m.p1)
        mem.w8(sym['lb_sys'], 0xFF & ~m.coin)
        mem.w8(self.addr(IN_DSW0), m.dsw0)
        mem.w8(self.addr(IN_DSW1), m.dsw1)

    def poke_ram(self, before, after):
        for i in range(0x1000):
            if before[i] != after[i]:
                self.mem.w8(self.addr(0x6000 + i), after[i])


def merged_pushes():
    merged = set()
    for line in (BUILD / 'code_main.s').read_text().splitlines():
        hit = re.match(r'^Z([0-9A-F]{4}):\t\t; push .* \(merged\)', line)
        if hit:
            merged.add(int(hit[1], 16))
    return merged


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('frames', nargs='?', type=int, default=3000)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--quiet', action='store_true')
    ap.add_argument('--tag', default='ladybug_sim', help='the build in run/<tag> (build.py --sim --tag)')
    ap.add_argument('--budget', type=int, default=None, help='BUDGET_STEPS of the build (build.py -D BUDGET_STEPS=n)')
    args = ap.parse_args()
    rt = Runtime(args.tag)
    mem, sym = rt.mem, rt.sym
    mem.w16(sym['render_frame'], 0x4e75)
    wait, done = sym['sim_wait'], sym['sim_frame_done']

    m = LadyBugPort(*cover.dsw(args.seed), budget=args.budget)
    m.cpu.afmask = 0xc1
    m.sound_log = []
    rt.set_inputs(m)
    rnd = random.Random(args.seed)
    merged = merged_pushes()
    dead, site = set(), [0]
    step0, write0 = m.cpu.step, m.cpu.wr8

    def ref_step():
        site[0] = m.cpu.pc
        return step0()

    def ref_write(a, v):
        (dead.add if site[0] in merged else dead.discard)(a)
        return write0(a, v)

    m.cpu.step, m.cpu.wr8 = ref_step, ref_write
    snd = [0]

    def compare(f):
        sp = m.cpu.sp
        for lo, hi, ram in ((0x6000, 0x7000, m.ram), (0x7000, 0x7400, m.spriteram), (0xD000, 0xD800, m.vram)):
            want = bytes(ram)
            got = bytes(mem.r_block(rt.addr(lo), hi - lo))
            diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and lo + i not in dead and
                    not (sp - 64 <= lo + i < sp)]
            if diff:
                raise RuntimeError('frame %d: %d RAM differences, ref pc %04x %s' % (
                    f, len(diff), m.cpu.pc, [(hex(a), hex(got[a - lo]), hex(want[a - lo])) for a in diff[:12]]))
        regs = (mem.r8(rt.addr(0xA000)) & 1, mem.r8(sym['lb_vb']) != 0, mem.r8(rt.addr(0x9001)) & 0xC0)
        want = (m.flip, m.vb, m.in1() & 0xC0)
        if regs != want:
            raise RuntimeError('frame %d: flip, blank, IN1 %s, reference %s' % (f, regs, want))
        head = mem.r8(sym['snd_head'])
        got = [(mem.r8(sym['snd_ring'] + ((snd[0] + i) & 255)), mem.r8(sym['snd_ring'] + ((snd[0] + i + 1) & 255)))
               for i in range(0, (head - snd[0]) & 255, 2)]
        want = [(chip, v) for fr, cyc, chip, v in m.sound_log if fr == f]
        del m.sound_log[:]
        if got != want:
            raise RuntimeError('frame %d: SN76489 bytes %s, reference %s' % (f, got[:16], want[:16]))
        snd[0] = head

    last = [None]

    def rows(f):
        now = bytes(mem.r_block(rt.addr(0xD000), 0x800))
        marks = bytes(mem.r_block(sym['cell_dirty'], CELLS))
        listed = sorted(mem.r16(sym['cell_list'] + 2 * k) for k in range((mem.r32(sym['cell_ptr']) - sym['cell_list']) // 2))
        if listed != sorted(i for i in range(CELLS) if marks[i]):
            raise RuntimeError('frame %d: cell_list and cell_dirty disagree' % f)
        if last[0] is not None and not mem.r8(sym['tiles_all']):
            for i in range(0x800):
                if now[i] != last[0][i] and not marks[i & 0x3ff]:
                    raise RuntimeError('frame %d: %04x changed, its cell not listed (a writer missing in gen.py)' % (
                        f, 0xD000 + i))
        last[0] = now
        for i in range(CELLS):
            mem.w8(sym['cell_dirty'] + i, 0)
        mem.w32(sym['cell_ptr'], sym['cell_list'])
        mem.w8(sym['tiles_all'], 0)

    rt.run_to({wait})
    m.frame = -1
    m.run_frame_port()                        # (the boot to the first frame's end)
    m.frame = 0
    compare(-1)
    rows(-1)
    state = {'seed': args.seed}
    rt.cycles = 0
    for f in range(args.frames):
        cover.apply_inputs(m, f, rnd, state)
        rt.set_inputs(m)
        before = bytes(m.ram)
        cover.cheats(args.seed, f, m, state)
        rt.poke_ram(before, bytes(m.ram))
        mem.w8(sym['vbl_pending'], 1)
        m.frame = f
        m.run_frame_port()
        m.frame = f
        rt.resume()
        if rt.run_to({done, sym['sim_render_start']}) != done:
            rt.resume()
            rt.run_to({done})
        compare(f)
        rt.resume()
        rt.run_to({wait})
        rows(f)
        if f % 1000 == 999 and not args.quiet:
            print('%d frames exact (level %02X)' % (f + 1, m.ram[cover.LEVEL - 0x6000]), flush=True)
    print('PASS: %d frames (seed %d), RAM, sprite and video RAM, flip, the blank, SN76489 bytes exact; every video RAM '
          'change listed' % (args.frames, args.seed))
    print('68000 cycles a frame (the logic, no drawing; Musashi): %d' % (rt.cycles // args.frames))


if __name__ == '__main__':
    main()
