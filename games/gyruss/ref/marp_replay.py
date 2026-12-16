"""A MARP recording through Gyruss: the reference follows it in MAME's schedule, and the translated program is checked
in lock-step from states of the recorded game (cut and compare; docs/marp.md, engine/marp_replay.py).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz] [--shift k]
    python ref/marp_replay.py cut <S.npz> [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['gyruss'] (WolfMAME 0.106, raw: SYSTEM, P1, P2, DSW1, DSW2, DSW3 = ports 0-5,
the order of MAME konami/gyruss.cpp's INPUT_PORTS; DSW2 $0B, DSW3 $00).  Recording frame n + 1 drives reference frame n
(shift 1).

`ref`: Board, machine.Gyruss in the timing that follows the recording to its listed score: the main Z80 at 3.072 MHz and
the sub 6809 at 2 MHz in a 60 Hz frame of 256 lines, the CPUs taking turns every line (MAME 0.286's source: the sub at
18.432 MHz / 12 = 1.536 MHz, 60.606 Hz, where the expert's game is lost within 9,000 frames).  The game's end, played
without input after frame 691,918, is not followed: the idle ship scores 200 at frames 696,252 and 708,830 (the
README).  The score: P1's six BCD digits at $9663 (low byte first, no fixed digit; P2's at $9666); it wraps at
1,000,000.  Snapshots: frames whose VBLANK finds the main CPU's foreground in its task loop ($05F4-$0601, the NMI's
return address on the stack) with the queue empty and the sub CPU at its idle ($F0B6) - the main CPU's colour / video
RAM, RAM and shared RAM, the sub CPU's RAM, the latch, the sub's IRQ mask, the stack pointers.

`cut`: the sim build (run/gyruss_sim) and machine.GyrussPort boot together; at each snapshot both get its RAMs, latch,
sub IRQ mask and the same `ld a,r` state and run --lockstep frames with the recording's inputs, compared as
logic_test.py compares (main RAM, sub RAM, latch Q0/Q5, the sub's IRQ mask, the sound commands, every changed colour /
video RAM cell listed).
"""
from pathlib import Path
import re
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
import marp_replay as R  # noqa: E402
import machine  # noqa: E402
from machine import Gyruss, GyrussPort  # noqa: E402

SCORE = 0x9663
LOOP = range(0x05F4, 0x0602)
MAIN_AREAS = ((0x8000, 0x8800), (0x9000, 0xA800))
MAIN_HZ, SUB_HZ, REFRESH = 3072000, 2000000, 60


class Board(Gyruss):
    """machine.Gyruss with other clocks and frame rate: the CPUs take turns every line (256 lines a frame), each its
    share of hz / refresh / 256 cycles (the fractions carried)"""

    def __init__(self, dsw1, dsw2, dsw3, main_hz=MAIN_HZ, sub_hz=SUB_HZ, refresh=REFRESH):
        super().__init__(dsw1, dsw2, dsw3)
        self.mline = main_hz / refresh / machine.LINES
        self.sline = sub_hz / refresh / machine.LINES
        self.mt = self.st = 0.0
        self.mused = self.sused = 0

    def run_line(self):
        m = self.main
        self.mt += self.mline
        target = int(self.mt)
        while m.cycles < target:
            m.step()
        self.st += self.sline
        s = self.sub
        if int(self.st) > s.cycles:
            s.run(int(self.st) - s.cycles)


class Lockstep:
    """logic_test.py's driver: the sim build and the port's reference, booted together, compared every frame"""

    def __init__(self, tag, dsw1, dsw2, dsw3):
        from machine68k import Register as Rg
        from sim import Sim, TRAP1
        from paths import ROOT, build_dir
        self.R, self.TRAP1 = Rg, TRAP1
        build = build_dir('gyruss')
        run = ROOT / 'run' / tag
        self.s = s = Sim(str(run / 'GYRUSS.PRG'), run_dir=run)
        s.mem.set_trace_mode(False)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(build / (tag + '.map')).items()}
        self.mem, self.cpu = s.mem, s.cpu
        self.mem.w16(sym['render_frame'], 0x4e75)
        self.wait, self.done = sym['sim_wait'], sym['sim_frame_done']
        self.bad = {sym['z80_badpc'], sym['z80_badpc'] + 4, sym['sub_badpc']}
        self.a6 = sym['g_block'] + 0x8000
        self.m = m = GyrussPort(dsw1, dsw2, dsw3)
        m.main.afmask = 0xc1
        self.io = sym['io_in']
        for off, v in ((0, m.dsw2), (4, 0xFF), (5, 0xFF), (6, 0xFF), (7, m.dsw1), (8, m.dsw3)):
            self.mem.w8(self.io + off, v)
        merged = set()
        for line in (build / 'code_main.s').read_text().splitlines():
            hit = re.match(r'^Z([0-9A-F]{4}):\t\t; push .* \(merged\)', line)
            if hit:
                merged.add(int(hit[1], 16))
        self.dead, site = set(), [0]
        step0, write0 = m.main.step, m.main.wr8

        def ref_step():
            site[0] = m.main.pc
            return step0()

        def ref_write(a_, v):
            (self.dead.add if site[0] in merged else self.dead.discard)(a_)
            return write0(a_, v)

        m.main.step, m.main.wr8 = ref_step, ref_write
        self.snd, self.last, self.frame = 0, None, 0
        self.run_to({self.wait})
        m.frame = -1
        m.run_to_idle()
        m.run_sub_to_idle()
        m.booted = True
        m.frame = 0
        self.compare(-1)
        self.rows(-1)

    def addr(self, a):
        return self.a6 + (a if a < 0x8000 else a - 0x10000)

    def run_to(self, targets):
        total = 0
        while total < 400_000_000:
            total += self.cpu.execute(2000).cycles
            pc = self.cpu.r_pc()
            if pc in targets:
                return pc
            if pc in self.bad or self.s.terminated:
                raise RuntimeError('CPU stopped at %06x, d7=%08x, log=%s' % (
                    pc - self.s.base, self.cpu.r_reg(self.R.D7), self.s.log[-3:]))
            if pc == self.TRAP1:
                self.s.gemdos()
        raise RuntimeError('CPU timeout at %06x' % (self.cpu.r_pc() - self.s.base))

    def resume(self):
        sp = self.cpu.r_reg(self.R.A7)
        self.cpu.w_pc(self.mem.r32(sp))
        self.cpu.w_reg(self.R.A7, sp + 4)

    def compare(self, f):
        m, mem, sym = self.m, self.mem, self.sym
        for lo, hi in MAIN_AREAS:
            want = bytes(m.mem[lo:hi])
            got = bytes(mem.r_block(self.addr(lo), hi - lo))
            sp = m.main.sp
            diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and lo + i not in self.dead and
                    not (sp - 64 <= lo + i < sp)]
            if diff:
                raise RuntimeError('frame %d: %d main RAM differences, ref pc %04x %s' % (
                    f, len(diff), m.main.pc, [(hex(a_), hex(got[a_ - lo]), hex(want[a_ - lo])) for a_ in diff[:12]]))
        for q in (0, 5):
            if (mem.r8(self.addr(0xC180 + q)) & 1) != m.latch[q]:
                raise RuntimeError('frame %d: latch Q%d %d, reference %d' % (
                    f, q, mem.r8(self.addr(0xC180 + q)) & 1, m.latch[q]))
        want = bytes(m.sub_mem[0x4000:0x4800])
        got = bytes(mem.r_block(sym['sub_ram'], 0x800))
        diff = [0x4000 + i for i in range(0x800) if want[i] != got[i]]
        if diff:
            raise RuntimeError('frame %d: %d sub RAM differences, ref pc %04x %s' % (
                f, len(diff), m.sub.pc, [(hex(a_), hex(got[a_ - 0x4000]), hex(want[a_ - 0x4000])) for a_ in diff[:12]]))
        if (mem.r8(sym['sub_mask']) & 1) != m.sub_irq_mask:
            raise RuntimeError('frame %d: the sub IRQ mask differs' % f)
        head = mem.r8(sym['snd_head'])
        got = [mem.r8(sym['snd_ring'] + ((self.snd + i) & 255)) for i in range((head - self.snd) & 255)]
        want = [v for fr, v in m.sound_log if fr == f]
        if got != want:
            raise RuntimeError('frame %d: sound commands %s, reference %s' % (f, got, want))
        self.snd = head

    def rows(self, f):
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

    def check(self, snap):
        if self.m.main.sp != (int(snap['sp']) + 2) & 0xFFFF:
            return 'the board idles with SP %04x, the port %04x' % ((int(snap['sp']) + 2) & 0xFFFF, self.m.main.sp)
        if self.m.sub.s != int(snap['sub_s']):
            return 'the board\'s sub idles with S %04x, the port\'s %04x' % (int(snap['sub_s']), self.m.sub.s)
        return None

    def cut(self, snap, k):
        """both sides get the snapshot's RAMs, latch, the sub's IRQ mask and the same `ld a,r` state"""
        m, mem, sym = self.m, self.mem, self.sym
        ram, o = snap['ram'], 0
        for lo, hi in MAIN_AREAS:
            blk = bytes(ram[o:o + hi - lo])
            m.mem[lo:hi] = blk
            for i, v in enumerate(blk):
                mem.w8(self.addr(lo + i), v)
            o += hi - lo
        blk = bytes(snap['sub_ram'])
        m.sub_mem[0x4000:0x4800] = blk
        mem.w_block(sym['sub_ram'], blk)
        m.latch = [int(v) for v in snap['latch']]
        for q, v in enumerate(m.latch):
            mem.w8(self.addr(0xC180 + q), v)
        m.nmi_line = False
        m.sub_irq_mask = int(snap['sub_mask'])
        mem.w8(sym['sub_mask'], m.sub_irq_mask)
        rnd = (0xACE1 ^ (k * 0x9E37)) & 0xFFFF or 1
        m.rnd_state = rnd
        mem.w16(sym['rnd_state'], rnd)
        mem.w8(sym['tiles_all'], 1)
        self.last = None

    def step(self, row):
        m, mem = self.m, self.mem
        Game.feed(m, row)
        for off, v in ((4, m.system), (5, m.p1), (6, m.p2)):
            mem.w8(self.io + off, v)
        mem.w8(self.sym['vbl_pending'], 1)
        f = self.frame
        m.frame = f
        m.run_frame_port()
        m.frame = f
        self.resume()
        if self.run_to({self.done, self.sym['sim_render_start']}) != self.done:
            self.resume()
            self.run_to({self.done})
        self.compare(f)
        self.resume()
        self.run_to({self.wait})
        self.rows(f)
        self.frame += 1


class Game:
    mset = game = 'gyruss'
    tag = 'gyruss_sim'
    shift = 1
    hz = MAIN_HZ
    wrap = 10 ** 6
    compared = ('main RAM, sub RAM, latch Q0/Q5, the sub IRQ mask and the sound commands exact, every video RAM change '
                'listed')

    @staticmethod
    def inputs(rec):
        return (rec.ports[:, :6] & 0xFF).astype(np.uint8)

    @staticmethod
    def board(p, hz):
        return Board(int(p[0, 3]), int(p[0, 4]), int(p[0, 5]), main_hz=hz)

    @staticmethod
    def feed(m, row):
        m.system, m.p1, m.p2 = int(row[0]), int(row[1]), int(row[2])

    @staticmethod
    def score(m):
        return R.bcd(m.mem[SCORE:SCORE + 3][::-1])

    @staticmethod
    def status(m):
        return dict()

    @staticmethod
    def idle(m):
        """the NMI was just taken, the main's foreground in its task loop and the queue empty; the sub at its idle"""
        if not m.latch[0] or m.sub.pc != GyrussPort.SUB_IDLE:
            return False
        sp = m.main.sp
        ret = m.mem[sp] | m.mem[(sp + 1) & 0xFFFF] << 8
        return ret in LOOP and m.mem[(m.rom[0x5865] << 8) | m.mem[0x9433]] & 0x80 != 0

    @staticmethod
    def snap(m):
        ram = np.concatenate([np.frombuffer(bytes(m.mem[lo:hi]), np.uint8) for lo, hi in MAIN_AREAS])
        return dict(ram=ram, sub_ram=np.frombuffer(bytes(m.sub_mem[0x4000:0x4800]), np.uint8).copy(),
                    latch=np.array(m.latch, np.uint8), sub_mask=np.uint8(m.sub_irq_mask), sp=np.int64(m.main.sp),
                    sub_s=np.int64(m.sub.s))

    @staticmethod
    def lockstep(p, tag):
        return Lockstep(tag, int(p[0, 3]), int(p[0, 4]), int(p[0, 5]))


if __name__ == '__main__':
    R.main(Game)
