"""A MARP recording through Frogger (engine/marp_cut.py, docs/marp.md): the reference follows it in MAME's schedule
(`ref`), and the translated program is checked in lock-step from states of the recorded game (`cut`).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut [S.npz] [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['frogger'] unless --rec names another (MAME 0.108 XINP: IN0, IN1, IN2 =
ports 0-2, PPI 0's ports A-C, active low, the driver's order).

`ref`: machine.Frogger.run_frame with the recording's ports (recording frame n + 1 drives reference frame n); the DIP
switches from its first row (IN1 bits 0-1 the lives, IN2 bits 1-3 the coinage and cabinet; the recording: 5 lives,
A 1/1 B 1/1 C 1/1, upright).  The score is P1's four BCD digits at $83ED (low byte first) in tens of points (the
screen's fifth digit is always 0): it wraps at 100,000.  The level $83B7, lives $83E5 (MAME's cheat).  A snapshot is
taken where VBLANK interrupts the foreground in its counted delay: the NMI just taken (pc $0066) with its return address
in $036B-$036F (the main loop's delay, where it holds only the count in HL); it keeps the RAM, video and object RAM, SP,
the latches and both PPIs.

`cut`: the translated program (run/<tag>, Musashi; logic_test.py's build) and the port's reference
(machine.FroggerPort: the Z80 cycle budget) boot together and run in lock-step.  The port's frames end where the budget
runs out, mostly in the same delay ($036B, the native's polled pass); before each cut both run frames with nothing
pressed (compared as all others) until a frame ends there.  Then both get the snapshot's RAM, video and object RAM,
latches and PPI 1's state (the sound latch and control); their registers (the delay's count in HL), the budget and SP
stay their own, equal from the lock-step.  They run --lockstep arcade frames with the recording's inputs from there,
compared at every frame's end as logic_test.py compares them (RAM, video and object RAM, the NMI enable, the cycle
budget, the sound commands, every changed video RAM cell listed).  The sim's sound board (snd_frame) is switched off:
the reference has no sound CPU, so its state is in no snapshot, and after a cut it would get the game's commands on top
of its own history (it then left its translation at $06EB, a routine of the driver the sound coverage never reached;
ksound.STEBoard runs it).  The sim's start code sets the default DIP switches: the boot is held at Z0000 while the
recording's are written, as the board's boot reads them.
The cut found (2026-12-16) the video RAM stores of $0A05-$0A15 (a 2x2 block of tiles $6C-$6F at DE, e.g. $A9E4, $AB64)
without their cell marks: no coverage run reached that routine, so gen.py has no tile marks for its stores.
"""
from pathlib import Path
import re
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[1] / 'galaxian' / 'tools'),
                str(HERE.parents[1] / 'scramble' / 'tools'), str(HERE.parents[2] / 'engine')]
from marp_cut import Game, SimRunner, main  # noqa: E402
from paths import build_dir  # noqa: E402
from machine import Frogger, FroggerPort  # noqa: E402

SCORE, STAGE, LIVES = 0x83ED, 0x83B7, 0x83E5
DELAY = 0x036B                               # the counted delay's block start (gen.py DELAY)
DELAY_PCS = range(0x036B, 0x0370)            # its instructions ($036B-$036E, jr nz's operand $036F)
AREAS = ((0x8000, 0x8800), (0xA800, 0xAC00), (0xB000, 0xB100))
IN0, IN1, IN2 = 0xE000, 0xE002, 0xE004
ALIGN = 3000                                 # frames at most to a frame end in the delay before a cut


def dips(row0):
    """IN1 bits 0-1 (lives), IN2 bits 1-3 (coinage, cabinet)"""
    return int(row0[1]) & 0x03, int(row0[2]) & 0x0E


def bcd(b):
    return 10 * int('%02x%02x' % (b[1], b[0]), 10) if all(v >> 4 < 10 and v & 15 < 10 for v in b) else -1


def ram_of(mem):
    return np.concatenate([np.frombuffer(bytes(mem[lo:hi]), np.uint8) for lo, hi in AREAS])


def latches_of(m):
    """NMI enable, flip x, flip y, the sound latch and control, PPI 0's control and latches, PPI 1's"""
    return np.array([m.nmi_enable] + list(m.flip) + [m.sound_latch, m.sound_ctrl] +
                    [m.ppi[0].ctrl] + list(m.ppi[0].latch) + [m.ppi[1].ctrl] + list(m.ppi[1].latch), np.uint8)


def set_inputs(m, row):
    m.in0, m.in1, m.in2 = (int(v) & 0xFF for v in row[:3])


class FroggerGame(Game):
    set = port = 'frogger'
    shift = 1
    score_wrap = 100_000
    tag = 'frogger_sim'

    def ref(self, row0):
        return Frogger(*dips(row0))

    def frame(self, m, row, f):
        set_inputs(m, row)
        m.frame = f
        m.run_frame()

    def state(self, m):
        return dict(score=bcd(m.mem[SCORE:SCORE + 2]), stage=m.mem[STAGE], lives=m.mem[LIVES])

    def snapshot(self, m):
        """the NMI was just taken with the foreground in the main loop's counted delay"""
        if m.cpu.pc != 0x66:
            return None
        sp = m.cpu.sp
        ret = m.mem[sp] | m.mem[(sp + 1) & 0xFFFF] << 8
        if ret not in DELAY_PCS:
            return None
        return dict(ram=ram_of(m.mem), latch=latches_of(m), sp=np.array(sp))

    def lockstep(self, tag, row0):
        return Lockstep(tag, dips(row0))


class Lockstep:
    """logic_test.py's driver: the sim build and the port's reference, booted together, compared every frame."""

    def __init__(self, tag, dip):
        self.r = r = SimRunner('frogger', tag, 'FROGGER.PRG', bad=('z80_badpc', 'snd_badpc'))
        self.sym, self.mem = r.sym, r.mem
        self.mem.w16(self.sym['snd_frame'], 0x4e75)      # (the sound board's frame off: its state is no snapshot's)
        self.wait, self.done = r.sym['sim_wait'], r.sym['sim_frame_done']
        self.a6 = r.sym['g_block'] + 0x8000
        self.m = m = FroggerPort(*dip)
        m.cpu.afmask = 0xc1
        merged = set()
        for line in (build_dir('frogger') / 'code_main.s').read_text().splitlines():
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
        self.snd, self.nlog, self.last, self.frame, self.aligned = 0, 0, None, 0, 0
        # the boot reads the DIP switches: the sim's start code sets its defaults, so the recording's go in after it
        # (a loop at the reset entry Z0000 while the ports are written)
        z0 = self.sym['Z0000']
        word = self.mem.r16(z0)
        self.mem.w16(z0, 0x60FE)
        r.run_to({z0})
        self.mem.w16(z0, word)
        self.inputs()
        r.run_to({self.done})                 # (the boot to the first frame's end)
        r.resume()
        r.run_to({self.wait})
        m.frame = -1
        m.run_until_poll()
        m.booted = True
        self.compare(-1)                      # (the boot's sound commands: frame -1)
        self.rows(-1)

    def addr(self, a):
        return self.a6 + (a if a < 0x8000 else a - 0x10000)

    def inputs(self):
        for a_, p in ((IN0, 0), (IN1, 1), (IN2, 2)):
            self.mem.w8(self.addr(a_), self.m.ppi0_in(p))

    def compare(self, f):
        m, mem, sym = self.m, self.mem, self.sym
        sp = m.cpu.sp
        for lo, hi in AREAS:
            want = bytes(m.mem[lo:hi])
            got = self.r.read(self.addr(lo), hi - lo)
            diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and lo + i not in self.dead and
                    not (sp - 64 <= lo + i < sp)]
            if diff:
                raise RuntimeError('frame %d: %d RAM differences, ref pc %04x %s' % (
                    f, len(diff), m.cpu.pc, [(hex(a_), hex(got[a_ - lo]), hex(want[a_ - lo])) for a_ in diff[:12]]))
        if (mem.r8(self.addr(0xB808)) & 1) != m.nmi_enable:
            raise RuntimeError('frame %d: NMI enable %d, reference %d' % (f, mem.r8(self.addr(0xB808)) & 1, m.nmi_enable))
        cyc = mem.r32(sym['z80_cyc'])
        cyc -= (1 << 32) if cyc & 0x80000000 else 0
        if cyc != m.budget:
            raise RuntimeError('frame %d: the cycle budget %d, reference %d (pc %04X)' % (f, cyc, m.budget, m.cpu.pc))
        head = mem.r8(sym['snd_head'])
        got = [mem.r8(sym['snd_ring'] + ((self.snd + i) & 255)) for i in range((head - self.snd) & 255)]
        want = [v for fr, _, v in m.sound_log[self.nlog:] if fr == f]
        if got != want:
            raise RuntimeError('frame %d: sound commands %s, reference %s' % (f, got, want))
        self.snd, self.nlog = head, len(m.sound_log)

    def rows(self, f):
        mem, sym = self.mem, self.sym
        now = self.r.read(self.addr(0xA800), 0x400)
        marks = self.r.read(sym['cell_dirty'], 1024)
        listed = sorted(mem.r16(sym['cell_list'] + 2 * k)
                        for k in range((mem.r32(sym['cell_ptr']) - sym['cell_list']) // 2))
        if listed != sorted(i for i in range(1024) if marks[i]):
            raise RuntimeError('frame %d: cell_list and cell_dirty disagree' % f)
        if self.last is not None and not mem.r8(sym['tiles_all']):
            for i in range(0x400):
                if now[i] != self.last[i] and not marks[i]:
                    raise RuntimeError('frame %d: %04x changed, its cell not listed (a writer missing in gen.py)' % (
                        f, 0xA800 + i))
        self.last = now
        self.r.write(sym['cell_dirty'], bytes(1024))
        mem.w32(sym['cell_ptr'], sym['cell_list'])
        mem.w8(sym['tiles_all'], 0)

    def cut(self, snap, k):
        """both sides (a frame end in the delay) get the snapshot's RAM, video and object RAM, latches and PPI 1"""
        m, mem, sym = self.m, self.mem, self.sym
        released = (0xFF, 0xFF, 0xFF)
        for n in range(ALIGN):
            if m.cpu.pc == DELAY:
                break
            self.step(released)
            self.aligned += 1
        else:
            raise SystemExit('snapshot %d: no frame of the port ended in the delay ($036B) in %d frames (pc %04X)' % (
                k, ALIGN, m.cpu.pc))
        # the port's frame ends in the delay with the SP the board's foreground had before the NMI's push
        if m.cpu.sp != (int(snap['sp']) + 2) & 0xFFFF:
            raise SystemExit('snapshot %d: the board waits with SP %04x, the port %04x' % (
                k, int(snap['sp']) + 2, m.cpu.sp))
        o = 0
        for lo, hi in AREAS:
            blk = bytes(snap['ram'][o:o + hi - lo])
            m.mem[lo:hi] = blk
            self.r.write(self.addr(lo), blk)
            o += hi - lo
        la = [int(v) for v in snap['latch']]
        m.nmi_enable, m.flip = la[0], la[1:3]
        m.sound_latch, m.sound_ctrl = la[3:5]
        m.ppi[0].ctrl, m.ppi[0].latch = la[5], la[6:9]
        m.ppi[1].ctrl, m.ppi[1].latch = la[9], la[10:13]
        m.nmi_line = False
        for a_, v in ((0xB808, m.nmi_enable), (0xB810, m.flip[0]), (0xB80C, m.flip[1])):
            mem.w8(self.addr(a_), v)
        mem.w8(sym['snd_latch_m'], m.sound_latch)
        mem.w8(sym['snd_ctl'], m.sound_ctrl)
        mem.w8(sym['ppi1_ctl'], m.ppi[1].ctrl)
        mem.w8(sym['tiles_all'], 1)
        self.last = None

    def step(self, row):
        m, mem, r = self.m, self.mem, self.r
        set_inputs(m, row)
        self.inputs()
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
        self.rows(f)
        self.frame += 1

    def state(self):
        return dict(stage=self.m.mem[STAGE], lives=self.m.mem[LIVES])

    def summary(self):
        return (' (RAM, video and object RAM, NMI enable, cycle budget, sound commands; every video RAM change marked; '
                '%d frames before the cuts to reach the delay)' % self.aligned)


if __name__ == '__main__':
    main(FroggerGame())
