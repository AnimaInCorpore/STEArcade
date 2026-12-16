"""A MARP recording through Bubble Bobble (engine/marp_cut.py, docs/marp.md): the reference follows it in MAME's
schedule (`ref`), and the translated program is checked in lock-step from states of the recorded game (`cut`).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz] [--shift k]
    python ref/marp_replay.py cut [S.npz] [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['bublbobl'] unless --rec names another (WolfMAME 0.288, MAMEINP 3.5: the
ports sorted by tag, DSW0 $FE, DSW1 $FF, IN0, IN1, IN2 = ports 0-4).

`ref`: MameBoard (machine.Bublbobl in MAME's schedule, a frame from one vertical blank to the next; the class says
where it is not MAME's) with the recording's ports; recording frame n + 1 drives reference frame n (MAME reads record
0 at power on and record k at the k-th vertical blank, the board starting at the vertical blank's position).  The
score is P1's six BCD digits at $E641 (low byte first; it stops at 999999, shown with a 0 after it: 9,999,990), the
round $E64B + 1, the lives $E651.  A snapshot is taken where the next vertical blank finds the main CPU in its idle
loop ($01ED, interrupts on, none pending), the sub CPU in its own ($000A) and the MCU in its own ($F043, I clear):
the main CPU's RAM ($C000-$F9FF, $FC00-$FFFF), the MCU's RAM, port registers and the glue's latches, the bank latch
$FB40, the SPs (checked, not copied).

`cut`: the translated program (run/<tag>, Musashi, the drawing off; logic_test.py's build) and the port's reference
(machine.Bublbobl run_frame_port) boot together; at each snapshot both get its RAM, the MCU's state, the bank latch
and the same `ld a,r` state (their registers stay their own: the idle loops hold nothing in them), and run --lockstep
rounds of the game's interrupts with the recording's inputs, compared after each as logic_test.py compares (the RAM
but the stacks' tokens, the merged pushes' dead bytes excepted) and also the MCU's RAM $40-$EF, the random state and
the interrupt flags; every changed video RAM page must be marked.
"""
from pathlib import Path
import re
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
from marp_cut import Game, SimRunner, main  # noqa: E402
from paths import build_dir  # noqa: E402
import machine  # noqa: E402
from machine import Bublbobl, CYCLES_PER_LINE, LINES, VBLANK_LINE, VBLANK_END  # noqa: E402

MCU_IDLE = 0xF043
MCU_PER_LINE = 64                   # the 6801's E clock: 1 MHz, 64 us a line
SCORE, ROUND, LIVES = 0xE641, 0xE64B, 0xE651


def bcd(b):
    """P1's score: six BCD digits, low byte first ($30A5 adds to it; it stops at 999999), shown with a 0 after them"""
    return int('%02x%02x%02x' % (b[2], b[1], b[0])) * 10 if all(v >> 4 < 10 and v & 15 < 10 for v in b) else -1


def stage(v):
    """the round, 1-100 ($E64B counts from 0; the attract mode's demo leaves 100 there)"""
    return v + 1 if v < 100 else 0


class MameBoard(Bublbobl):
    """machine.Bublbobl in MAME's schedule (run_frame's: the CPUs a line at a time, the main CPU first, the MCU's 64
    cycles last), its frame MAME's: from one vertical blank to the next (MAME takes a recording's inputs at the
    vertical blank's start), power on at the vertical blank's position with the first vertical blank a frame later
    (MAME's screen.cpp).  Differences from run_frame: the lines run against the time since power on (no drift of the
    frame's start), a released sub CPU starts at the time of its release (Z80.reset clears the cycles), an
    interrupt's acknowledge counts R up as MAME's Z80 does (r_ack), the CPUs' idle loops ($01ED, $000A, $F043) are
    skipped to the line's end at their own cost (cycles, R; equal to stepping them), and the sound CPU is not run
    (the main CPU never reads its latch or the semaphores: a read raises).

    Not MAME's: MAME runs the CPUs in slices of up to 1/6000 s (1000 main CPU cycles) cut by timers and synchronize()
    (the MCU's bus reads pulse IS3 for 1 us, the YM2203 / YM3526 timers, the latches), so its main CPU takes the
    MCU's interrupt at another point of its idle loop than here, and `ld a,r` (the game's random numbers) reads
    other values: the reference plays the recorded game, not MAME's copy of it.  Exact would need MAME's scheduler
    and the sound board's timers (engine/m72board.py and namcos1.py model such a scheduler).  Measured (2026-12-16,
    engine/z80.py with MAME's (ix+d) timing): shift 1 follows the expert to round 7 (170,740 at frame 15000), then
    the score stops at 172,250 from frame ~16500 on; shifts 0 and 2 stop scoring in rounds 5 and 4 (frames ~10000)."""

    def __init__(self, dsw0=0xFE, dsw1=0xFF, in0=0xF3, in1=0xFF, in2=0xFF, r_ack=True):
        super().__init__()
        self.dsw0, self.dsw1 = dsw0, dsw1
        self.in0, self.in1, self.in2 = in0, in1, in2
        self.r_ack = r_ack          # MAME's Z80 counts R up at an interrupt's acknowledge (machine's Z80 does not)
        self.lines = 0              # lines run since power on
        self.fb40 = 0
        self.idle_cost = {}
        self.idle = (self.IDLE_MAIN, self.IDLE_SUB, MCU_IDLE)
        # MAME's screen starts at the vertical blank's position (screen.cpp: time is measured from its start), its
        # first VBLANK callback a frame later; the recording's first record is read at time 0 (ioport.cpp, the
        # final config's frame_update), record k at the k-th vertical blank (the records' times: k frames)
        self.line = VBLANK_LINE     # the next line (0-263)
        self.power_on = True
        self.run_lines(LINES)
        self.power_on = False

    def rd_main(self, a):
        if 0xFA00 <= a < 0xFA80:
            raise RuntimeError('the main CPU reads the sound latch %04X (pc %04X): run the sound CPU' % (a, self.main.pc))
        return super().rd_main(a)

    def bankswitch_w(self, v):
        held = self.sub_held
        super().bankswitch_w(v)
        self.fb40 = v
        if held and not self.sub_held:
            self.sub.cycles = self.main.cycles

    def skip_z80(self, cpu, t, key):
        """an idle loop of one instruction to the time t: n more passes of its cost"""
        c = self.idle_cost.get(key)
        if c is None:
            r0, c0, pc0 = cpu.r, cpu.cycles, cpu.pc
            cpu.step()
            assert cpu.pc == pc0 and cpu.r == (r0 & 0x80) | ((r0 + 1) & 0x7F), key
            self.idle_cost[key] = cpu.cycles - c0
            return
        n = (t - cpu.cycles + c - 1) // c
        cpu.cycles += c * n
        cpu.r = (cpu.r & 0x80) | ((cpu.r + n) & 0x7F)

    def run_lines(self, n):
        main, sub, mcu = self.main, self.sub, self.mcu
        idle_main, idle_sub, idle_mcu = self.idle
        for _ in range(n):
            line = self.line
            self.lines += 1
            t = self.lines * CYCLES_PER_LINE
            if line == VBLANK_LINE and not (self.power_on and self.lines == 1):
                self.sub_irq = True
                mcu.irq1 = True
            elif line == VBLANK_END:
                mcu.irq1 = False
            while main.cycles < t:
                if self.irq_main and main.iff1:
                    self.irq_main = False
                    main.irq(self.mcram[0])
                    if self.r_ack:
                        main.r = (main.r & 0x80) | ((main.r + 1) & 0x7F)
                elif main.pc == idle_main and not main.halted:
                    self.skip_z80(main, t, 'main')
                    continue
                main.step()
            if self.sub_held:
                sub.cycles = max(sub.cycles, t)
            else:
                while sub.cycles < t:
                    if self.sub_irq and sub.iff1:
                        self.sub_irq = False
                        sub.irq()
                        if self.r_ack:
                            sub.r = (sub.r & 0x80) | ((sub.r + 1) & 0x7F)
                    elif sub.pc == idle_sub and not sub.halted:
                        self.skip_z80(sub, t, 'sub')
                        continue
                    sub.step()
            tm = self.lines * MCU_PER_LINE
            if self.mcu_held:
                mcu.cycles = tm
            else:
                while mcu.cycles < tm:
                    if mcu.wai:
                        mcu.tick(4)
                        mcu.check_irq()
                        continue
                    mcu.check_irq()
                    if mcu.pc == idle_mcu and not mcu.irq1 and not mcu.tcsr & 0x0C:
                        c = self.idle_cost.get('mcu')
                        if c is None:
                            c0 = mcu.cycles
                            mcu.step()
                            assert mcu.pc == idle_mcu
                            self.idle_cost['mcu'] = mcu.cycles - c0
                        else:
                            mcu.tick(c * ((tm - mcu.cycles + c - 1) // c))
                        continue
                    mcu.step()
            self.line = (line + 1) % LINES

    def run_frame(self):
        """from this vertical blank to the next"""
        self.run_lines(LINES)
        self.frame += 1


def mcu_io(m):
    """the MCU's port registers and the glue's latches: DDR1-4, data 1-4, P3CSR, TCSR, P1-P4 out, P3 in"""
    u = m.mcu
    return np.array(u.ddr + u.data + [u.p3csr, u.tcsr, m.p1_out, m.p2_out, m.p3_out, m.p4_out, m.p3_in], np.uint8)


class BubbleBobble(Game):
    set = port = 'bublbobl'
    shift = 1
    score_wrap = None
    tag = 'bublbobl_sim'

    def ref(self, row0):
        return MameBoard(*(int(v) & 0xFF for v in row0[:5]))

    def frame(self, m, row, f):
        m.in0, m.in1, m.in2 = (int(v) & 0xFF for v in row[2:5])
        m.frame = f
        m.run_frame()

    def state(self, m):
        s = m.shared
        return dict(score=bcd(s[SCORE - 0xE000:SCORE - 0xE000 + 3]), stage=stage(s[ROUND - 0xE000]),
                    lives=s[LIVES - 0xE000])

    def snapshot(self, m):
        """the next vertical blank finds the three CPUs in their idle loops, nothing pending"""
        main_, sub, mcu = m.main, m.sub, m.mcu
        if (m.sub_held or m.mcu_held or m.irq_main or m.sub_irq or mcu.irq1 or main_.halted or sub.halted or
                main_.pc != m.IDLE_MAIN or not main_.iff1 or sub.pc != m.IDLE_SUB or not sub.iff1 or
                mcu.pc != MCU_IDLE or mcu.cc & 0x10 or mcu.wai):
            return None
        return dict(vram=np.frombuffer(bytes(m.vram), np.uint8), oram=np.frombuffer(bytes(m.oram), np.uint8),
                    shared=np.frombuffer(bytes(m.shared), np.uint8), pal=np.frombuffer(bytes(m.pal), np.uint8),
                    mcram=np.frombuffer(bytes(m.mcram), np.uint8), mcu_ram=np.frombuffer(bytes(mcu.ram), np.uint8),
                    mcu_reg=np.frombuffer(bytes(mcu.reg), np.uint8), mcu_io=mcu_io(m),
                    regs=np.array([main_.sp, sub.sp, mcu.sp, main_.i, main_.im, sub.im, m.fb40], np.uint16))

    def lockstep(self, tag, row0):
        return Lockstep(tag, row0)


RANGES = [(0xC000, 0xF7C0), (0xF800, 0xFA00), (0xFC00, 0x10000)]   # logic_test.py's (F7C0-F7FF: the stacks' tokens)
AREAS = (('vram', 0xC000), ('oram', 0xDD00), ('shared', 0xE000), ('pal', 0xF800), ('mcram', 0xFC00))


class Lockstep:
    """logic_test.py's driver: the sim build (drawing off) and the port's reference (machine.Bublbobl
    run_frame_port), booted together, compared after every round of the game's interrupts."""

    def __init__(self, tag, row0):
        from sim import FRAME_CYCLES
        self.r = r = SimRunner('bublbobl', tag, 'BUBBLE.PRG')
        self.s, self.sym, self.mem = r.s, r.sym, r.mem
        sym = self.sym
        self.g = sym['g_block']
        self.done = sym['sim_frame_done']
        self.idle_lo, self.idle_hi = sym['Z01ED'], sym['Z01ED_r'] + 4      # the main CPU's foreground: jr $01ED
        self.hook, self.D7 = sym['z80_hook'], r.R.D7                        # (its z80_hook call, d7 = $01ED)
        self.m = m = Bublbobl()
        m.main.afmask = m.sub.afmask = 0xC1
        dsw0, dsw1 = int(row0[0]) & 0xFF, int(row0[1]) & 0xFF
        m.dsw0, m.dsw1 = dsw0, dsw1
        self.mem.w8(sym['dsw0'], dsw0)
        self.mem.w8(sym['dsw1'], dsw1)
        # the translator merges `push rr / pop rr'` into a move: what such a push writes is not compared (logic_test)
        merged = set()
        for line in (build_dir('bublbobl') / 'bb_code.s').read_text().splitlines():
            hit = re.match(r'^([ZY])([0-9A-F]{4,5}):\t\t; push .* \(merged\)', line)
            if hit:
                merged.add((hit[1], int(hit[2], 16)))
        self.dead = dead = set()
        self.writer = writer = {}       # the video RAM's writers in this round: address -> (CPU, pc)
        for tag_, z in (('Z', m.main), ('Y', m.sub)):
            def hook(tag_, z):
                step0, write0 = z.step, z.wr8
                site = [None]

                def step():
                    pc = z.pc
                    if tag_ == 'Z' and 0x8000 <= pc < 0xC000:
                        pc += ((m.bank ^ 4) & 7) * 0x4000
                    site[0] = (tag_, pc)
                    return step0()

                def write(ad, v):
                    (dead.add if site[0] in merged else dead.discard)(ad)
                    if 0xC000 <= ad < 0xDD00:
                        writer[ad] = site[0]
                    return write0(ad, v)
                z.step, z.wr8 = step, write
            hook(tag_, z)
        self.frame, self.last = 0, None
        # the boot: logic_test's first frame (the 68000 with its VBL every FRAME_CYCLES)
        self.inputs(row0)
        m.run_frame_port()
        cpu, total, vbl = self.r.cpu, 0, FRAME_CYCLES
        while True:
            total += cpu.execute(2000).cycles
            pc = cpu.r_pc()
            if pc == self.done:
                break
            if pc in r.bad or self.s.terminated:
                raise RuntimeError('68000 stopped at %06x during the boot' % (pc - self.s.base))
            if pc == r.TRAP1:
                self.s.gemdos()
            if total >= vbl and self.s.irq(4, 28):
                vbl += FRAME_CYCLES
        self.compare(-1)
        self.marks(-1)

    def inputs(self, row):
        """IN0's low nibble (its high one is the MCU's outputs; the runtime ORs in0_val into the P1 latch), IN1, IN2"""
        m, mem, sym = self.m, self.mem, self.sym
        m.in0, m.in1, m.in2 = int(row[2]) & 0x0F, int(row[3]) & 0xFF, int(row[4]) & 0xFF
        mem.w8(sym['in0_val'], m.in0)
        mem.w8(sym['in1_val'], m.in1)
        mem.w8(sym['in2_val'], m.in2)

    def round(self):
        """the 68000 from its last stop (in a VBL, at sim_frame_done) back to the main CPU's idle loop, then the next
        VBL to its sim_frame_done"""
        r, cpu = self.r, self.r.cpu
        r.resume()
        n = 0
        while True:
            cpu.execute(97)
            pc = cpu.r_pc()
            if self.idle_lo <= pc < self.idle_hi or (pc == self.hook and cpu.r_reg(self.D7) & 0xFFFF == 0x01ED and
                                                     not self.mem.r8(self.sym['current'])):
                break
            if pc in r.bad or self.s.terminated:
                raise RuntimeError('68000 stopped at %06x, log %s' % (pc - self.s.base, self.s.log[-3:]))
            if pc == r.TRAP1:
                self.s.gemdos()
            n += 1
            if n > 1_000_000:
                raise RuntimeError('68000 does not return to the idle loop (pc %06x)' % (pc - self.s.base))
        if not self.s.irq(4, 28):
            raise RuntimeError('VBL masked at the idle loop')
        r.run_to({self.done})

    def compare(self, f):
        m, mem, sym = self.m, self.mem, self.sym
        main_ram = bytes(m.vram) + bytes(m.oram) + bytes(m.shared) + bytes(m.pal) + bytes(0x200) + bytes(m.mcram)
        for lo, hi in RANGES:
            got = self.r.read(self.g + lo, hi - lo)
            want = main_ram[lo - 0xC000:hi - 0xC000]
            if got == want:
                continue
            d = [lo + i for i in range(hi - lo) if got[i] != want[i] and lo + i not in self.dead]
            if d:
                raise RuntimeError('frame %d: %d RAM differences, first %s' % (
                    f, len(d), [(hex(a), hex(got[a - lo]), hex(want[a - lo])) for a in d[:12]]))
        got = self.r.read(sym['mcu_mem'] + 0x40, 0xB0)
        want = bytes(m.mcu.ram[0x40:0xF0])
        d = [0x40 + i for i in range(0xB0) if got[i] != want[i]]
        if d:
            raise RuntimeError('frame %d: MCU RAM differs %s' % (f, [(hex(a), hex(got[a - 0x40]), hex(want[a - 0x40]))
                                                                      for a in d[:12]]))
        if mem.r16(sym['rnd_state']) != m.rnd_state:
            raise RuntimeError('frame %d: the random state %04X, reference %04X' % (
                f, mem.r16(sym['rnd_state']), m.rnd_state))
        got = (bool(mem.r8(sym['main_irq'])), bool(mem.r8(sym['g1_iff'])), bool(mem.r8(sym['g2_iff'])))
        want = (bool(m.irq_main), bool(m.main.iff1), bool(m.sub.iff1))
        if got != want:
            raise RuntimeError('frame %d: main_irq, g1_iff, g2_iff %s, reference %s' % (f, got, want))

    def marks(self, f):
        """every 128-byte page of the video RAM that changed in this round is marked (gen.VRAM_WRITERS; the clearing
        ldir sets vmark_all); the drawing is off, so the marks are checked and cleared here, per round, as rf_vdiff
        consumes them (logic_test.py checks them against the renderer's copy)"""
        mem, sym = self.mem, self.sym
        now = self.r.read(self.g + 0xC000, 0x1D00)
        pages = self.r.read(sym['vmarks'] + 0x180, 58)
        every = mem.r8(sym['vmark_all'])
        mem.w8(sym['vmark_all'], 0)
        if self.last is not None and not every:
            for pg in range(58):
                if now[pg * 128:pg * 128 + 128] != self.last[pg * 128:pg * 128 + 128] and not pages[pg]:
                    i = next(i for i in range(pg * 128, pg * 128 + 128) if now[i] != self.last[i])
                    who = self.writer.get(0xC000 + i)
                    raise RuntimeError('frame %d: video RAM %04X changed without its page mark: written at %s, not in '
                                       'gen.VRAM_WRITERS' % (f, 0xC000 + i, '%s%04X' % who if who else '?'))
        self.last = now
        self.writer.clear()
        self.r.write(sym['vmarks'] + 0x180, bytes(58))

    def cut(self, snap, k):
        """both sides get the snapshot's RAM, the MCU's RAM and ports, the bank latch and the same random state; their
        CPU registers stay their own (equal from the boot: the idle loops hold nothing in them)"""
        m, mem, sym = self.m, self.mem, self.sym
        regs = [int(v) for v in snap['regs']]
        main_sp, sub_sp, mcu_sp, i_reg, im_main, im_sub, fb40 = regs
        have = (m.main.sp, m.sub.sp, m.mcu.sp, m.main.i, m.main.im, m.sub.im)
        if have != tuple(regs[:6]):
            raise SystemExit('snapshot %d: the board idles with SP %04X %04X %04X I %02X IM %d %d, the port with %s' % (
                k, *regs[:6], ' '.join('%04X' % v for v in have)))
        if m.sub_held or m.mcu_held or fb40 & 0x30 != 0x30:
            raise SystemExit('snapshot %d: FB40 %02X, the port has the sub CPU / MCU held: %s %s' % (
                k, fb40, m.sub_held, m.mcu_held))
        for name, lo in AREAS:
            blk = bytes(snap[name])
            getattr(m, name)[:] = blk
            self.r.write(self.g + lo, blk)
        # the bank latch: the reference's fields, the runtime's (bb_bank / bb_set_bank)
        m.bank, m.video_enable, m.flip = fb40 & 7, bool(fb40 & 0x40), bool(fb40 & 0x80)
        bank = (fb40 ^ 4) & 7
        bank = bank if bank < 4 else 4
        mem.w8(sym['g_fb40'], fb40)
        mem.w8(sym['g_bank'], bank)
        mem.w16(sym['g_bank4'], (bank << 2) & 12)
        mem.w32(sym['g_winbase'], sym['g_win'] + 0x8000 + bank * 0x4000)
        mem.w8(sym['video_enable'], fb40 & 0x40)
        mem.w8(sym['video_flip'], fb40 & 0x80)
        # the MCU: its RAM, port registers and the glue's latches
        u, io = m.mcu, [int(v) for v in snap['mcu_io']]
        u.ram[:] = bytes(snap['mcu_ram'])
        u.reg[:] = bytes(snap['mcu_reg'])
        u.ddr, u.data = io[0:4], io[4:8]
        u.p3csr, u.tcsr = io[8], io[9]
        m.p1_out, m.p2_out, m.p3_out, m.p4_out, m.p3_in = io[10:15]
        mm = sym['mcu_mem']
        self.r.write(mm + 0x40, bytes(snap['mcu_ram'])[0x40:])
        self.r.write(mm + 8, bytes(snap['mcu_reg'])[8:0x20])
        self.r.write(mm, bytes([io[0], io[1], io[4], io[5], io[2], io[3], io[6], io[7]]))
        mem.w8(sym['p1_out'], io[10])
        mem.w8(sym['p2_out'], io[11])
        mem.w8(sym['p3_in'], io[14])
        m.irq_main = m.sub_irq = m.mcu.irq1 = False
        rnd = (0xACE1 ^ (k * 0x9E37)) & 0xFFFF or 1
        m.rnd_state = rnd
        mem.w16(sym['rnd_state'], rnd)
        self.dead.clear()
        self.frame = 0
        self.last = bytes(snap['vram'])
        self.r.write(sym['vmarks'] + 0x180, bytes(58))

    def step(self, row):
        m = self.m
        self.inputs(row)
        f = self.frame
        m.frame = f
        m.run_frame_port()
        self.round()
        self.compare(f)
        self.marks(f)
        self.frame += 1

    def state(self):
        return dict(stage=stage(self.m.shared[ROUND - 0xE000]))

    def summary(self):
        return ' (RAM C000-F7BF, F800-F9FF, FC00-FFFF, the MCU RAM $40-$EF, the random state; every video RAM change marked)'


if __name__ == '__main__':
    main(BubbleBobble())
