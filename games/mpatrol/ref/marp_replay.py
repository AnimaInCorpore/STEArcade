"""A MARP recording through Moon Patrol (engine/marp_cut.py, docs/marp.md): the reference follows it in MAME's
schedule (`ref`), and the translated program is checked in lock-step from states of the recorded game (`cut`).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut [S.npz] [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['mpatrol'] unless --rec names another (WolfMAME 0.104, raw: six ports, IN0,
IN1, IN2, DSW1, DSW2 and DSW1's coinage; see dsw() for the DIP switches, Moon104 for the timing).  The reference does
not follow the expert's game (Moon104): the cut still checks the translation from the states it reaches.

`ref`: Moon104 (the board in the recording's MAME's schedule) with the recording's ports (recording frame n + SHIFT
drives reference frame n); the score is six BCD digits at $E500 (low byte first), the course $E510, the checkpoint
$E50E, the lives $E515.  A snapshot is taken where the IRQ finds the foreground at the head of its work loop ($026E,
where the port's schedule waits): it is kept at the acknowledge, before the push, so it is the state before that
frame's handler; it holds the inputs of that frame (`row`), the text RAM $8000-$87FF, the RAM $E000-$E7FF, the sprite
RAM, the six video registers, the flip latch and SP.

`cut`: the translated program (run/<tag>, Musashi; logic_test.py's build) and the port's reference
(machine.MoonPatrolPort) boot together; at each snapshot both get its RAMs, sprite RAM, video registers, flip and the
same `ld a,r` state, and both foregrounds are put at the work loop's head with the board's SP (the port: idle_pc and
SP; the program: the hook's continuation Z026E_r and the saved a5 on the 68000 stack at sim_wait); the registers stay
their own, equal from the boot (the loop's head holds nothing in them).  The snapshot's frame runs first with its own
inputs, then --lockstep arcade frames with the recording's inputs from the frame after it, compared every frame as
logic_test.py compares them (the RAMs, the sprite RAM, the video registers, the flip latch, the sound commands).  The
port's own schedule (the work loop once a frame, `ld a,r` its shift register) leaves the recorded game after a few
frames; the cut checks the translation from states the coverage seeds may never reach.
"""
from pathlib import Path
import re
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
from marp_cut import Game, SimRunner, main  # noqa: E402
from paths import build_dir  # noqa: E402
from machine import AS, MoonPatrol, MoonPatrolPort  # noqa: E402

SCORE, CHECKPOINT, COURSE, LIVES = 0xE500, 0xE50E, 0xE510, 0xE515
LOOP = 0x026E                            # the work loop's head (helpers, then the IRQ's task queue)
AREAS = ((0x8000, 0x8800), (0xE000, 0xE800))
REGS = (0, 2, 3, 4, 5, 6)                # io_regs (port >> 5) of machine.regs: scroll, bg1 x/y, bg2 x/y, control


def bcd(b):
    return int('%02x%02x%02x' % (b[2], b[1], b[0]), 10) if all(v >> 4 < 10 and v & 15 < 10 for v in b) else -1


class Moon104(MoonPatrol):
    """The board as the recording's MAME (WolfMAME 0.104) is taken to have run it: Kung-Fu Master's model
    (kungfum/ref/marp_replay.py KungFu106, which follows its 0.106 recording) with the old m52 driver's frame rate as
    remembered, not read (57 frames/s, VBLANK 1790 us; MAME 0.286: 56.74 Hz from the screen's raw parameters): the
    Z80 at 3.072 MHz, the first VBLANK one period less 1790 us after the start, then one every period, the IRQ taken
    at the first instruction boundary from it, its acknowledge not counted in R.  It does not follow the recording
    (of 56.74, 56.75, 57, 55 and 60 Hz, VBLANK 0, 1790 and 2500 us, 3.072 and 4 MHz, R counted or not at the
    acknowledge, shifts 0-2 and DSW1 $07, $FF or $F7, none keeps the expert alive past frame 7824; changing R once
    before a death moves it: the deaths come from the `ld a,r` random numbers, so the schedule differs somewhere)."""
    HZ, PERIOD, R_ACK = 3072000, AS // 57, False
    FIRST = PERIOD - 1790 * 10 ** 12

    def __init__(self, *a):
        super().__init__(*a)
        self.apc = AS // self.HZ

    def irq_ack(self):
        if not self.R_ACK:
            self.cpu.R = (self.cpu.R - 1) & 0xFF    # (z80mame's take_interrupt has just counted it)
        return super().irq_ack()

    def run_frame(self):
        self.video_log = []
        target = self.FIRST + self.frame * self.PERIOD
        while True:
            delta = target - self.local
            if delta < self.apc:
                break
            ran = self.cpu.run(delta // self.apc)
            self.local += ran * self.apc
        self.frame += 1
        self.cpu.set_input("irq", 1)


def dsw(row0):
    """(DSW1, DSW2): the 0.104 driver kept DSW1's coinage nibble in a sixth port (mode 1: its low nibble, mode 2: its
    high one) and merged it into DSW1's high nibble at the read (as remembered); the recording: $07, $FD, $FF -> DSW1
    $F7 (5 lives, a bonus life at 10000, 1 coin 1 credit), DSW2 $FD (upright, coin mode 1, no cheats)"""
    d1, d2, extra = (int(v) & 0xFF for v in row0[3:6])
    return (d1 & 0x0F) | ((extra << 4 if d2 & 4 else extra) & 0xF0), d2


class MoonPatrolGame(Game):
    set = port = 'mpatrol'
    shift = 1
    score_wrap = 1_000_000
    tag = 'mpatrol_sim'

    def ref(self, row0):
        m = Moon104(*dsw(row0))
        m.cut = None
        ack0 = m.irq_ack

        def ack():
            """the IRQ is taken: with the foreground at the work loop's head, keep the state before the handler"""
            c = m.cpu
            if c.PC == LOOP:
                m.cut = dict(ram=np.concatenate([np.frombuffer(bytes(m.mem[lo:hi]), np.uint8) for lo, hi in AREAS]),
                             spr=np.frombuffer(bytes(m.sprite_ram), np.uint8).copy(),
                             regs=np.array(m.regs, np.uint8), flip=np.array(m.flip), sp=np.array(c.SP),
                             row=np.array([m.in0, m.in1, m.in2], np.uint8))
            return ack0()

        m.cpu.irq_ack_cb = ack
        return m

    def frame(self, m, row, f):
        m.in0, m.in1, m.in2 = (int(v) & 0xFF for v in row[:3])
        m.frame = f
        m.cut = None
        if len(m.sound_log) > 4096:
            del m.sound_log[:]
        m.run_frame()

    def state(self, m):
        return dict(score=bcd(m.mem[SCORE:SCORE + 3]), course=m.mem[COURSE], checkpoint=m.mem[CHECKPOINT],
                    lives=m.mem[LIVES])

    def snapshot(self, m):
        """this frame's IRQ found the foreground at the work loop's head (kept at the acknowledge)"""
        return m.cut

    def lockstep(self, tag, row0):
        return Lockstep(tag, *dsw(row0))


class Lockstep:
    """logic_test.py's driver: the sim build and the port's reference, booted together, compared every frame."""

    def __init__(self, tag, dsw1, dsw2):
        from machine68k import Register
        self.R = Register
        self.r = r = SimRunner('mpatrol', tag, 'MPATROL.PRG', no_render=False)
        self.sym, self.mem = r.sym, r.mem
        self.wait, self.done = r.sym['sim_wait'], r.sym['sim_frame_done']
        self.a6 = r.sym['g_block'] + 0x8000
        self.m = m = MoonPatrolPort(dsw1, dsw2)
        m.cpu.afmask = 0xC1
        self.put_inputs()
        merged = set()
        for line in (build_dir('mpatrol') / 'code_mpatrol.s').read_text().splitlines():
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
        self.snd, self.frame, self.cuts = 0, 0, 0
        r.run_to({self.wait})
        m.frame = -1
        m.run_to_idle()
        m.booted = True
        self.check_wait()
        self.compare(-1)

    def addr(self, a):
        return self.a6 + (a if a < 0x8000 else a - 0x10000)

    def put_inputs(self):
        m = self.m
        for i, v in enumerate((m.in0, m.in1, m.in2, m.dsw1, m.dsw2)):
            self.mem.w8(self.sym['io_in'] + i, v)

    def check_wait(self):
        """at sim_wait the 68000 stack holds sim_wait's return, next_frame's, the hook's d0-d7/a0-a6 (a5: the Z80
        SP), then the hook's continuation: they must be the port's idle pc and SP"""
        a7 = self.r.cpu.r_reg(self.R.A7)
        cont, a5 = self.mem.r32(a7 + 68), self.mem.r32(a7 + 60)
        want = self.sym['Z%04X_r' % self.m.idle_pc]
        if cont != want or a5 != self.addr(self.m.cpu.sp) or self.m.irq_wait_pc is not None:
            raise SystemExit('sim_wait: continuation %06x, a5 %06x; the port idles at %04x (%06x), SP %04x (%06x)' % (
                cont, a5, self.m.idle_pc, want, self.m.cpu.sp, self.addr(self.m.cpu.sp)))
        return a7

    def compare(self, f):
        m, mem, sym = self.m, self.mem, self.sym
        for lo, hi in AREAS:
            want = bytes(m.mem[lo:hi])
            got = self.r.read(self.addr(lo), hi - lo)
            diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and lo + i not in self.dead]
            if diff:
                raise RuntimeError('frame %d: %d RAM differences, ref pc %04x %s' % (
                    f, len(diff), m.cpu.pc, [(hex(a_), hex(got[a_ - lo]), hex(want[a_ - lo])) for a_ in diff[:12]]))
        if self.r.read(self.addr(0xC800), 0x100) != bytes(m.sprite_ram[:0x100]):
            raise RuntimeError('frame %d: the sprite RAM differs' % f)
        regs = [mem.r8(sym['io_regs'] + i) for i in REGS]
        if regs != m.regs:
            raise RuntimeError('frame %d: video registers %s, reference %s' % (f, regs, m.regs))
        if mem.r8(sym['io_flip']) & 1 != m.flip ^ (~m.dsw2 & 1):
            raise RuntimeError('frame %d: the flip latch %02x, reference %d' % (f, mem.r8(sym['io_flip']), m.flip))
        head = mem.r8(sym['snd_head'])
        got = [mem.r8(sym['snd_ring'] + ((self.snd + i) & 255)) for i in range((head - self.snd) & 255)]
        want = [v for fr, v in m.sound_log if fr == f]
        if got != want:
            raise RuntimeError('frame %d: sound commands %s, reference %s' % (f, got, want))
        self.snd = head
        del m.sound_log[:]

    def cut(self, snap, k):
        """both sides get the snapshot's RAMs, sprite RAM, video registers, flip and the same `ld a,r` state; both
        foregrounds wait at the work loop's head with the board's SP; then the snapshot's frame runs with its inputs"""
        m, mem, sym = self.m, self.mem, self.sym
        sp = int(snap['sp'])
        a7 = self.check_wait()
        o = 0
        for lo, hi in AREAS:
            blk = bytes(snap['ram'][o:o + hi - lo])
            m.mem[lo:hi] = blk
            self.r.write(self.addr(lo), blk)
            o += hi - lo
        spr = bytes(snap['spr'])
        m.sprite_ram[:] = spr
        self.r.write(self.addr(0xC800), spr)
        m.regs = [int(v) for v in snap['regs']]
        for i, v in zip(REGS, m.regs):
            mem.w8(sym['io_regs'] + i, v)
        m.flip = int(snap['flip'])
        mem.w8(sym['io_flip'], m.flip ^ (~m.dsw2 & 1))
        rnd = (0xACE1 ^ (k * 0x9E37)) & 0xFFFF or 1
        m.rnd_state = rnd
        mem.w16(sym['rnd_state'], rnd)
        m.idle_pc, m.cpu.sp = LOOP, sp
        mem.w32(a7 + 68, sym['Z%04X_r' % LOOP])
        mem.w32(a7 + 60, self.addr(sp))
        self.dead.clear()
        self.cuts += 1
        self.step(snap['row'])

    def step(self, row):
        m, mem, r = self.m, self.mem, self.r
        m.in0, m.in1, m.in2 = (int(v) & 0xFF for v in row[:3])
        self.put_inputs()
        mem.w8(self.sym['vbl_pending'], 1)
        f = self.frame
        m.frame = f
        m.run_frame_port()
        r.resume()
        if r.run_to({self.done, self.sym['sim_render_start']}) != self.done:
            r.resume()
            r.run_to({self.done})
        self.compare(f)
        r.resume()
        r.run_to({self.wait})
        self.frame += 1

    def state(self):
        m = self.m
        return dict(course=m.mem[COURSE], checkpoint=m.mem[CHECKPOINT], lives=m.mem[LIVES])

    def summary(self):
        return (' (text RAM, RAM, sprite RAM, video registers, flip, sound commands; each cut\'s own frame first: '
                '%d more)' % self.cuts)


if __name__ == '__main__':
    main(MoonPatrolGame())
