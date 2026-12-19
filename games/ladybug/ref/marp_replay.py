"""A MARP recording through Lady Bug (engine/marp_cut.py, docs/marp.md): the reference follows it in MAME's schedule
(`ref`), and the translated program is checked in lock-step from states of the recorded game (`cut`).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut [S.npz] [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['ladybug'] unless --rec names another (WolfMAME 0.185, MAMEINP 3.5).

`ref`: the board as WolfMAME 0.185 ran it (Board185 below: machine.LadyBug with that version's screen and Z80 core
timing).  The 0.185 driver's screen was not the 0.286 one (machine.py: raw 312 x 262 at 4.914 MHz, 60.115 Hz, the
blank lines 224-31): `set_refresh_hz(60)`, `set_vblank_time(2500 us)` (the "raw screen parameters" came in 0.228,
MAME commit 974d3ef), so the recording's frames are 1/60 s (its times step by 16.667 ms) and the blank is the first
2500 us of each (10000 of the frame's 66666.7 cycles), from the frame update that also takes the inputs.  MAMEINP
sorts the ports by tag: COIN, CONTP1, CONTP2, DSW0, DSW1, IN0, IN1, IN2 = ports 0-7 (the 0.185 and 0.286 drivers have
the same ports): COIN active high (bit 0 coin 1: its press is the NMI, bit 1 coin 2: the IRQ), CONTP1 the joystick
(active low), IN0's start / tilt bits (its bits 0-4 are CONTP1's, recorded 0), DSW0 / DSW1; CONTP2, IN1 (the blank,
from the beam) and IN2 are not used on the upright cabinet.  Recording frame n + shift drives reference frame n
(LadyBugMarp.shift, 0: with 1 or 2 the game is over before frame 5,500 with under 1,100 points).  The score is six
BCD digits at $6068-$606A (high byte first; wraps at 1,000,000), lives $6066, the level $606E.  A snapshot is taken where the frame ends with the main loop waiting for the blank ($1FD2 / $1FD4 in
the routine $1FC7, after the enemies' path search returned): the RAM, the sprite RAM, the video RAM, the flip latch,
SP, the coins' last state and IFF1.

`cut`: the translated program (run/<tag>, Musashi; logic_test.py's build) and the port's reference
(machine.LadyBugPort) boot together and run in lock-step (no input) until the port's frame ends at the same wait
($1FD2); at each snapshot both get its RAM, sprite RAM, video RAM, flip latch, coin state and IFF, the same `ld a,r`
state, and SP: the port's stack is one byte lower than the board's (LadyBugPort.SP_FIX: $67FE for $67FF), so the
snapshot's stack bytes go one byte lower and SP is the board's - 1 (in the runtime: the hook's saved a5).  The other
registers stay their own, equal from the boot: at $1FD2 HL is $9001 on both and the code after the wait sets every
register before it reads it (IX comes back from the stack).  They then run --lockstep arcade frames with the
recording's inputs, compared every frame as logic_test.py compares them (RAM, sprite and video RAM, flip, the blank
and IN1's blank bits, the SN76489 bytes of the frame, every changed video RAM cell listed).  The port's own schedule
(BUDGET_STEPS search checks a frame, its own random numbers) does not keep to the recorded game after a cut; the cut
checks the translation from states the coverage seeds may never reach.
"""
from pathlib import Path
import re
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
from marp_cut import Game, SimRunner, main  # noqa: E402
from paths import build_dir  # noqa: E402
from machine import LadyBug, LadyBugPort  # noqa: E402

SCORE, LIVES, LEVEL = 0x6068, 0x6066, 0x606E
WAIT = (0x1FD2, 0x1FD4)         # the main loop's wait for the blank (bit 7,(hl) / jp z): the snapshots' point
STACK_TOP = 0x67FF              # the board's first SP; the port's is SP_FIX's $67FE
IN_DSW0, IN_DSW1 = 0x9002, 0x9003
CELLS = 1024
FRAME_AS = 10**18 // 60         # MAME's frame period in attoseconds (HZ_TO_ATTOSECONDS(60), truncated)
CYCLE_AS = 10**18 // 4_000_000  # a Z80 cycle (4 MHz)
BLANK_AS = 2500 * 10**12        # the blank: 2500 us


class Board185(LadyBug):
    """machine.LadyBug as WolfMAME 0.185 ran it: frames of 1/60 s from the power on, the blank the first 2500 us of
    each (MAME 0.185 screen.cpp: the first vblank starts at time 0, then every frame period; vblank() is time <
    the vblank's start + 2500 us), the inputs and a coin's NMI at the frame's start (ioport frame_update, also at time
    0).  Its Z80 core (z80.cpp before 0.26x; engine/z80.py's T-states equal its cc_* tables since the indexed forms'
    fix of 2026-12-15) takes an instruction's cycles before the instruction runs, so IN1 is read at the instruction's
    end time, and an instruction that started before the frame's start does not yet see the new blank (the vblank
    timer fires after it); an interrupt waits one instruction after `ei`.  MAME's scheduler runs the CPU for the
    whole cycles to the vblank timer (floor: emu/schedule.cpp timeslice, the CPU's time is whole cycles from 0), so
    the frame's start is the first instruction boundary at or after floor(k x frame period / cycle): with an
    instruction starting exactly there, the timer fires before it (this decides the iterations of the wait loop at
    $1FD2 and so R, which `ld a,r` reads for the enemies)."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.start_as = 0
        self.ins_pc = 0
        c, step = self.cpu, self.cpu.step

        def step185():
            self.ins_pc = c.pc
            return step()
        c.step = step185

    def ins_cycles(self):
        """the old core's cycles of the instruction that reads IN1 (its reads come after them)"""
        pc, rom = self.ins_pc, self.rom
        op = rom[pc]
        if op == 0xCB:
            return 12 if (rom[pc + 1] & 0xC7) == 0x46 else 15
        if op == 0x3A:
            return 13
        if op in (0x7E, 0x46, 0x4E, 0x56, 0x5E, 0x66, 0x6E, 0xBE, 0xA6, 0xB6, 0xAE, 0x86, 0x96):
            return 7
        raise RuntimeError('IN1 read by an unknown instruction %02x at %04x' % (op, pc))

    def vblank(self):
        return (self.cpu.cycles + self.ins_cycles()) * CYCLE_AS < self.start_as + BLANK_AS

    def run_frame(self):
        cpu = self.cpu
        if self.coin_interrupts():
            cpu.nmi()
        self.start_as = self.frame * FRAME_AS
        end = (self.frame + 1) * FRAME_AS // CYCLE_AS
        while cpu.cycles < end:
            if self.irq_line and cpu.iff1 and not cpu.ei_delay:
                cpu.irq()
                self.irq_line = False
            cpu.ei_delay = False
            cpu.step()
        self.frame += 1


def bcd(b):
    return int('%02x%02x%02x' % (b[0], b[1], b[2]), 10) if all(v >> 4 < 10 and v & 15 < 10 for v in b) else -1


def ports(row):
    """the recording's row (COIN, CONTP1, CONTP2, DSW0, DSW1, IN0, IN1, IN2) -> (coin, p1, in0, dsw0, dsw1) as
    machine.LadyBug keeps them (coin active high; IN0 reads in0 & p1 | $10)"""
    r = [int(v) & 0xFF for v in row[:8]]
    return r[0] & 3, r[1], r[5] | 0x1F, r[3], r[4]


class LadyBugMarp(Game):
    set = port = 'ladybug'
    shift = 0
    score_wrap = 1_000_000
    tag = 'ladybug_sim'

    def ref(self, row0):
        coin, p1, in0, dsw0, dsw1 = ports(row0)
        return Board185(dsw0, dsw1)

    def frame(self, m, row, f):
        m.coin, m.p1, m.in0, m.dsw0, m.dsw1 = ports(row)
        m.run_frame()

    def state(self, m):
        """none during the boot's RAM test (SP not yet set: its patterns read as scores up to 225,180) and before the
        first game sets the lives"""
        r = m.ram
        if not 0x6000 <= m.cpu.sp <= STACK_TOP or r[LIVES - 0x6000] > 9:
            return dict(score=-1, level=0, lives=0)
        return dict(score=bcd(r[SCORE - 0x6000:SCORE - 0x6000 + 3]), level=r[LEVEL - 0x6000], lives=r[LIVES - 0x6000])

    def snapshot(self, m):
        """the frame ended with the main loop waiting for the blank at $1FD2 (no coin 2 IRQ pending)"""
        c = m.cpu
        if c.pc not in WAIT or m.irq_line or c.halted or not 0x6000 < c.sp < STACK_TOP:
            return None
        return dict(ram=np.frombuffer(bytes(m.ram), np.uint8), spriteram=np.frombuffer(bytes(m.spriteram), np.uint8),
                    vram=np.frombuffer(bytes(m.vram), np.uint8),
                    regs=np.array([m.flip, c.sp, m.coin_old, c.iff1, c.pc], np.int32))

    def lockstep(self, tag, row0):
        coin, p1, in0, dsw0, dsw1 = ports(row0)
        return Lockstep(tag, dsw0, dsw1)


class Lockstep:
    """logic_test.py's driver: the sim build and the port's reference, booted together, compared every frame."""

    PARK = 3000                 # frames of no input to wait for the port's frame to end at $1FD2

    def __init__(self, tag, dsw0, dsw1):
        self.r = r = SimRunner('ladybug', tag, 'LADYBUG.PRG')
        self.sym, self.mem = r.sym, r.mem
        self.wait, self.done = r.sym['sim_wait'], r.sym['sim_frame_done']
        self.a6 = r.sym['g_block'] + 0x8000
        self.m = m = LadyBugPort(dsw0, dsw1)
        m.cpu.afmask = 0xc1
        m.sound_log = []
        self.set_inputs()
        merged = set()
        for line in (build_dir('ladybug') / 'code_main.s').read_text().splitlines():
            hit = re.match(r'^Z([0-9A-F]{4}):\t\t; push .* \(merged\)', line)
            if hit:
                merged.add(int(hit[1], 16))
        self.dead, site = set(), [0]
        step0, write0 = m.cpu.step, m.cpu.wr8

        def ref_step():
            site[0] = m.cpu.pc
            return step0()

        def ref_write(a_, v):
            (self.dead.add if site[0] in merged else self.dead.discard)(a_)
            return write0(a_, v)

        m.cpu.step, m.cpu.wr8 = ref_step, ref_write
        self.snd, self.last, self.frame, self.parked = 0, None, 0, 0
        r.run_to({self.wait})
        m.frame = -1
        m.run_frame_port()                        # (the boot to the first frame's end)
        m.frame = 0
        self.compare(-1)
        self.rows(-1)

    def addr(self, a):
        return self.a6 + (a if a < 0x8000 else a - 0x10000)

    def set_inputs(self):
        m, mem, sym = self.m, self.mem, self.sym
        mem.w8(sym['lb_p1'], m.in0 & m.p1)
        mem.w8(sym['lb_sys'], 0xFF & ~m.coin)
        mem.w8(self.addr(IN_DSW0), m.dsw0)
        mem.w8(self.addr(IN_DSW1), m.dsw1)

    def compare(self, f):
        m, mem, sym = self.m, self.mem, self.sym
        sp = m.cpu.sp
        for lo, hi, ram in ((0x6000, 0x7000, m.ram), (0x7000, 0x7400, m.spriteram), (0xD000, 0xD800, m.vram)):
            want = bytes(ram)
            got = self.r.read(self.addr(lo), hi - lo)
            diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and lo + i not in self.dead and
                    not (sp - 64 <= lo + i < sp)]
            if diff:
                raise RuntimeError('frame %d: %d RAM differences, ref pc %04x %s' % (
                    f, len(diff), m.cpu.pc, [(hex(a_), hex(got[a_ - lo]), hex(want[a_ - lo])) for a_ in diff[:12]]))
        regs = (mem.r8(self.addr(0xA000)) & 1, mem.r8(sym['lb_vb']) != 0, mem.r8(self.addr(0x9001)) & 0xC0)
        want = (m.flip, m.vb, m.in1() & 0xC0)
        if regs != want:
            raise RuntimeError('frame %d: flip, blank, IN1 %s, reference %s' % (f, regs, want))
        head = mem.r8(sym['snd_head'])
        got = [(mem.r8(sym['snd_ring'] + ((self.snd + i) & 255)), mem.r8(sym['snd_ring'] + ((self.snd + i + 1) & 255)))
               for i in range(0, (head - self.snd) & 255, 2)]
        want = [(chip, v) for fr, cyc, chip, v in m.sound_log if fr == f]
        del m.sound_log[:]
        if got != want:
            raise RuntimeError('frame %d: SN76489 bytes %s, reference %s' % (f, got[:16], want[:16]))
        self.snd = head

    def rows(self, f):
        mem, sym = self.mem, self.sym
        now = self.r.read(self.addr(0xD000), 0x800)
        marks = self.r.read(sym['cell_dirty'], CELLS)
        listed = sorted(mem.r16(sym['cell_list'] + 2 * k)
                        for k in range((mem.r32(sym['cell_ptr']) - sym['cell_list']) // 2))
        if listed != sorted(i for i in range(CELLS) if marks[i]):
            raise RuntimeError('frame %d: cell_list and cell_dirty disagree' % f)
        if self.last is not None and not mem.r8(sym['tiles_all']):
            for i in range(0x800):
                if now[i] != self.last[i] and not marks[i & 0x3ff]:
                    raise RuntimeError('frame %d: %04x changed, its cell not listed (a writer missing in gen.py)' % (
                        f, 0xD000 + i))
        self.last = now
        self.r.write(sym['cell_dirty'], bytes(CELLS))
        mem.w32(sym['cell_ptr'], sym['cell_list'])
        mem.w8(sym['tiles_all'], 0)

    def run(self, coin, p1, in0):
        m, mem, r = self.m, self.mem, self.r
        m.coin, m.p1, m.in0 = coin, p1, in0
        self.set_inputs()
        mem.w8(self.sym['vbl_pending'], 1)
        f = self.frame
        m.frame = f
        m.run_frame_port()
        m.frame = f
        r.resume()
        if r.run_to({self.done, self.sym['sim_render_start']}) != self.done:
            r.resume()
            r.run_to({self.done})
        self.compare(f)
        r.resume()
        r.run_to({self.wait})
        self.rows(f)
        self.frame += 1

    def park(self, k):
        """lock-step frames with no input until the port's frame ends at the wait $1FD2"""
        for _ in range(self.PARK):
            if self.m.resume == WAIT[0]:
                return
            self.run(0, 0xFF, 0xFF)
            self.parked += 1
        raise SystemExit('snapshot %d: the port did not wait at $1FD2 in %d frames' % (k, self.PARK))

    def cut(self, snap, k):
        """both sides get the snapshot's RAM (the stack one byte lower), sprite and video RAM, flip latch, coin state,
        IFF and SP, and the same `ld a,r` state"""
        self.park(k)
        m, mem, sym, cpu = self.m, self.mem, self.sym, self.r.cpu
        from machine68k import Register as R
        a7 = cpu.r_reg(R.A7)
        if mem.r32(a7 + 4 + 7 * 4) & 0xFFFF != WAIT[0]:          # the hook's saved d7: its pc
            raise SystemExit('snapshot %d: the runtime is not in the hook $1FD2 (d7 %08x)' % (k, mem.r32(a7 + 32)))
        flip, sp, coin_old, iff, pc = (int(v) for v in snap['regs'])
        ram = bytearray(bytes(snap['ram']))
        ram[sp - 1 - 0x6000:STACK_TOP - 1 - 0x6000] = bytes(snap['ram'][sp - 0x6000:STACK_TOP - 0x6000])
        for lo, blk, dst in ((0x6000, bytes(ram), m.ram), (0x7000, bytes(snap['spriteram']), m.spriteram),
                             (0xD000, bytes(snap['vram']), m.vram)):
            dst[:] = blk
            self.r.write(self.addr(lo), blk)
        m.flip = flip
        mem.w8(self.addr(0xA000), flip)
        m.cpu.sp = sp - 1
        mem.w32(a7 + 4 + 13 * 4, self.a6 + sp - 1)             # the hook's saved a5: the Z80 SP
        m.coin_old = coin_old
        mem.w8(sym['lb_coins'], coin_old)
        m.irq_line = False
        mem.w8(sym['lb_irq_line'], 0)
        m.cpu.iff1 = m.cpu.iff2 = iff
        mem.w8(sym['z80_iff'], 0xFF if iff else 0)
        rnd = (0xACE1 ^ (k * 0x9E37)) & 0xFFFF or 1
        m.rnd_state = rnd
        mem.w16(sym['rnd_state'], rnd)
        self.dead.clear()
        mem.w8(sym['tiles_all'], 1)
        self.last = None

    def step(self, row):
        coin, p1, in0, dsw0, dsw1 = ports(row)
        self.m.dsw0, self.m.dsw1 = dsw0, dsw1
        self.run(coin, p1, in0)

    def state(self):
        r = self.m.ram
        return dict(level=r[LEVEL - 0x6000], lives=r[LIVES - 0x6000])

    def summary(self):
        return (' (RAM, sprite and video RAM, flip, the blank, SN76489 bytes; every video RAM change marked; '
                '%d frames of no input to reach the wait)' % self.parked)


if __name__ == '__main__':
    main(LadyBugMarp())
