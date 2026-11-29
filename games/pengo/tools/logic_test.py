"""Frame by frame: the translated program (run/pengo_sim, Musashi) against the reference's port schedule
(machine.PengoPort.run_frame_port: the same cycle budget) through attract, coin, start and play.

    python logic_test.py [frames] [--seed N]      (seeds as ref/cover.py: inputs, RAM cheats, DIP switches; its code
                                                   patch, the invincibility, is left out: the translation is static)

Compared at every arcade frame's end (where the port draws): the RAM $8000-$8FFF (the stack bytes only a merged
`push rr; pop rr'` would have written are dead below SP and left out; while the IRQ handler runs, the word it returns
through is the port's token), the WSG registers $9000-$901F (4 bits), the sprite coordinates $9020-$902F, the latch
bits $9040-$9047, IFF1 and the cycle budget (cyc_base at the frame end against PengoPort.cyc).  Every changed video / colour RAM cell
must be listed (gen.py tile_marks, cell_list / cell_dirty).  Reports the 68000 cycles of the logic a frame (Musashi;
no drawing).
"""
from pathlib import Path
import argparse
import json
import random
import re
import sys
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / 'ref'),
                str(Path(__file__).resolve().parents[3] / 'engine')]
from machine68k import Register as R
from sim import Sim, TRAP1
from machine import PengoPort
from paths import ROOT, build_dir
import cover

BUILD = build_dir('pengo')


class Lockstep:
    """the simulator build and PengoPort in lock-step, stopped at each arcade frame's end (sim_frame_done or, for a
    frame whose picture is skipped, nothing: the harness keeps vbl_pending 1 so every frame is drawn)"""

    def __init__(self, seed, tag='pengo_sim', ram_kib=4096, stub_render=True):
        run = ROOT / 'run' / tag
        self.s = s = Sim(str(run / 'PENGO.PRG'), run_dir=run, ram_kib=ram_kib)
        if stub_render:
            s.mem.set_trace_mode(False)         # (the logic alone: the Blitter needs the trace mode)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(BUILD / (tag + '.map')).items()}
        self.mem, self.cpu = s.mem, s.cpu
        if stub_render:
            self.mem.w16(sym['render_frame'], 0x4e75)
        self.bad = {sym['z80_badpc'], sym['z80_badpc'] + 4}
        self.a6 = sym['g_block'] + 0x8000
        d0, d1 = cover.dsw(seed)
        self.m = m = PengoPort(dsw0=d0, dsw1=d1)
        self.seed = seed
        self.rnd = random.Random(seed)
        self.state = {'seed': seed}
        self.merged = set()
        for line in (BUILD / 'code_main.s').read_text().splitlines():
            hit = re.match(r'^Z([0-9A-F]{4}):\t\t; push .* \(merged\)', line)
            if hit:
                self.merged.add(int(hit[1], 16))
        # (and the calls emitted in place: the port never writes their return address)
        self.merged |= {int(p, 16) for p in json.loads((BUILD / 'budget.json').read_text())['inline_calls']}
        self.dead, self.site = set(), [0]
        step0, write0 = m.cpu.step, m.cpu.wr8

        def ref_step():
            self.site[0] = m.cpu.pc
            return step0()

        def ref_write(a, v):
            site = self.site[0]
            # dead: the stack writes the port leaves out; the F byte of `push af`: d6, whose flags the liveness does
            # not need are not the CPU's (porting-guide: compare it only where the translation makes the flags exact)
            dead = site in self.merged or (a == m.cpu.sp and m.rom[site] == 0xF5 if site < 0x8000 else False)
            (self.dead.add if dead else self.dead.discard)(a)
            return write0(a, v)
        m.cpu.step, m.cpu.wr8 = ref_step, ref_write
        self.ports()
        self.cycles = 0
        self.f = 0

    def addr(self, a):
        return self.a6 + (a if a < 0x8000 else a - 0x10000)

    def ports(self):
        m, mem = self.m, self.mem
        for a, v in ((0x9100, m.dsw1), (0x9101, m.dsw0), (0x9102, m.in1), (0x9103, m.in0)):
            mem.w8(self.addr(a), v)

    def run_to(self, targets):
        cpu, s = self.cpu, self.s
        total = 0
        while total < 2_000_000_000:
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

    def boot(self):
        """both to the first frame's end"""
        sym = self.sym
        self.mem.w32(sym['cell_ptr'], sym['cell_list'])
        self.run_to({sym['sim_wait']})
        self.m.run_frame_port()

    def frame(self, after_frame=None):
        """the next arcade frame on both; after_frame(f) runs while the port stands at its frame end (its picture)"""
        m, mem, sym, f = self.m, self.mem, self.sym, self.f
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
        if self.run_to({sym['sim_frame_done'], sym['sim_render_start']}) != sym['sim_frame_done']:
            self.resume()
            self.run_to({sym['sim_frame_done']})
        if after_frame:
            after_frame(f)
        self.resume()
        self.run_to({sym['sim_wait']})
        self.f += 1

    def compare(self, f):
        m, mem, sym = self.m, self.mem, self.sym
        sp = m.cpu.sp
        # below SP: dead; while the IRQ handler runs (a frame ending inside it), its stack frame too: the port's token
        # where the board pushed the pc, and 2 bytes higher when the IRQ came inside an inlined call
        top = m.resume[1] if m.resume else sp
        want = bytes(m.ram)
        got = bytes(mem.r_block(self.addr(0x8000), 0x1000))
        diff = [0x8000 + i for i in range(0x1000) if want[i] != got[i] and 0x8000 + i not in self.dead and
                not (sp - 64 <= 0x8000 + i < top)]
        if diff:
            raise RuntimeError('frame %d: %d RAM differences, ref pc %04x %s' % (
                f, len(diff), m.cpu.pc, [(hex(a), hex(got[a - 0x8000]), hex(want[a - 0x8000])) for a in diff[:12]]))
        io = bytes(mem.r_block(self.addr(0x9000), 0x48))
        snd = bytes(v & 15 for v in io[:0x20])
        if snd != bytes(m.sound):
            raise RuntimeError('frame %d: WSG registers %s, reference %s' % (f, snd.hex(), m.sound.hex()))
        if io[0x20:0x30] != bytes(m.sprite2):
            raise RuntimeError('frame %d: sprite coordinates %s, reference %s' % (f, io[0x20:0x30].hex(),
                                                                                  m.sprite2.hex()))
        latch = [v & 1 for v in io[0x40:0x48]]
        checks = (('latch', latch, m.latch), ('IFF1', 1 if mem.r8(sym['pm_iff']) else 0, m.cpu.iff1),
                  ('the cycle budget', mem.r32s(sym['cyc_base']) if hasattr(mem, 'r32s') else
                   (lambda v: v - (1 << 32) if v & 0x80000000 else v)(mem.r32(sym['cyc_base'])), m.cyc))
        for name, g, w in checks:
            if g != w:
                raise RuntimeError('frame %d: %s %s, reference %s' % (f, name, g, w))

    last = None

    def cells(self, f):
        mem, sym = self.mem, self.sym
        now = bytes(mem.r_block(self.addr(0x8000), 0x800))
        marks = bytes(mem.r_block(sym['cell_dirty'], 1024))
        listed = sorted(mem.r16(sym['cell_list'] + 2 * k)
                        for k in range((mem.r32(sym['cell_ptr']) - sym['cell_list']) // 2))
        if listed != sorted(i for i in range(1024) if marks[i]):
            raise RuntimeError('frame %d: cell_list and cell_dirty disagree' % f)
        if self.last is not None and not mem.r8(sym['tiles_all']):
            for i in range(0x800):
                if now[i] != self.last[i] and not marks[i & 0x3ff]:
                    raise RuntimeError('frame %d: %04x changed, its cell not listed (a writer missing in gen.py)' % (
                        f, 0x8000 + i))
        self.last = now
        for i in range(1024):
            mem.w8(sym['cell_dirty'] + i, 0)
        mem.w32(sym['cell_ptr'], sym['cell_list'])
        mem.w8(sym['tiles_all'], 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('frames', nargs='?', type=int, default=3000)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--quiet', action='store_true')
    ap.add_argument('--tag', default='pengo_sim', help='the build in run/<tag> (build.py --sim --tag)')
    args = ap.parse_args()
    h = Lockstep(args.seed, args.tag)
    h.boot()
    h.compare(-1)
    h.cells(-1)
    h.cycles = 0
    irq0 = h.m.irq_count
    for f in range(args.frames):
        h.frame(lambda f: (h.compare(f), h.cells(f)))
        if f % 1000 == 999 and not args.quiet:
            print('%d frames exact (round %d, IRQs %d)' % (f + 1, h.m.ram[0x812], h.m.irq_count - irq0), flush=True)
    print('PASS: %d frames (seed %d): RAM, WSG registers, sprite coordinates, latch, IFF1 and the cycle budget exact; '
          'every video RAM change marked; %d IRQs' % (args.frames, args.seed, h.m.irq_count - irq0))
    print('68000 cycles a frame (the logic, no drawing; Musashi): %d' % (h.cycles // args.frames))


if __name__ == '__main__':
    main()
