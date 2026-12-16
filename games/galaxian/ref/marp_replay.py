"""A MARP recording through Galaxian (engine/marp_cut.py, docs/marp.md): the reference follows it in MAME's schedule
(`ref`), and the translated program is checked in lock-step from states of the recorded game (`cut`).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut [S.npz] [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['galaxian'] unless --rec names another (WolfMAME 0.106 raw: IN0, IN1, IN2 =
ports 0-2, active high, the driver's order).

`ref`: machine.Galaxian.run_frame with the recording's ports (recording frame n + 1 drives reference frame n); the DIP
switches from its first row (IN0 bit 5 the cabinet, IN1 bits 6-7 the coinage, IN2 the bonus and lives; the recording:
cocktail, 1 coin 1 credit, bonus 7000, 3 lives).  The score is P1's six BCD digits at $40A2 (low byte first; it wraps
at 1,000,000; the RAM test's patterns in the first BOOT frames are no score; $40A8 is the high score, which stays at
the last value before a wrap: $21FE clears $40A2 / $40A5 / $40A8 for P1 / P2 / high), the wave $421C, lives $421D
(MAME's cheat).  A snapshot is taken where VBLANK finds the foreground idle:
the NMI just taken (pc $0066) with its return address in the task loop $200A-$2018 (not in the idle work $2067) and
the queue empty; it keeps the RAM, video and object RAM, SP and the latches (NMI enable, stars, flips, the sound's).

`cut`: the translated program (run/<tag>, Musashi; logic_test.py's build) and the port's reference
(machine.GalaxianPort) boot together; at each snapshot both get its RAM, video and object RAM and latches (their
registers stay their own, equal from the boot: the task loop holds nothing in them), and run --lockstep arcade frames
with the recording's inputs from there, compared every frame as logic_test.py compares them (RAM, video and object
RAM, NMI enable, stars, the sound latch, every changed video RAM cell listed).
"""
from pathlib import Path
import re
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
from marp_cut import Game, SimRunner, main  # noqa: E402
from paths import build_dir  # noqa: E402
from machine import Galaxian, GalaxianPort  # noqa: E402

SCORE, STAGE, LIVES = 0x40A2, 0x421C, 0x421D
LOOP = range(0x200A, 0x2019)                  # the task loop without its idle work ($2014 calls $2067)
AREAS = ((0x4000, 0x4400), (0x5000, 0x5400), (0x5800, 0x5900))
IN0, IN1, IN2, WDOG = 0x8100, 0x8101, 0x8102, 0x8103
DIP_MASK = (0x20, 0xC0, 0xFF)                 # the DIP bits of IN0, IN1, IN2 (bits 6-7 of IN0: service, never set)
BOOT = 120                                    # frames of the RAM test (its patterns are no score: cleared at frame 87)


def dips(row0):
    return tuple(int(row0[i]) & DIP_MASK[i] for i in range(3))


def bcd(b):
    return int('%02x%02x%02x' % (b[2], b[1], b[0]), 10) if all(v >> 4 < 10 and v & 15 < 10 for v in b) else -1


def ram_of(mem):
    return np.concatenate([np.frombuffer(bytes(mem[lo:hi]), np.uint8) for lo, hi in AREAS])


def latches_of(m):
    """NMI enable, stars, flip x, flip y, the sound latch $6800-$6807, the LFO $6004-$6007, the pitch $7800"""
    return np.array([m.nmi_enable, m.stars_on] + list(m.flip) + list(m.sound) + list(m.lfo) + [m.pitch], np.uint8)


class GalaxianGame(Game):
    set = port = 'galaxian'
    shift = 1
    score_wrap = 1_000_000
    tag = 'galaxian_sim'

    def ref(self, row0):
        return Galaxian(*dips(row0))

    def frame(self, m, row, f):
        m.in0, m.in1 = int(row[0]) & 0xFF & ~DIP_MASK[0], int(row[1]) & 0xFF & ~DIP_MASK[1]
        m.frame = f
        m.run_frame()

    def state(self, m):
        if m.frame < BOOT:
            return dict(score=-1, stage=0, lives=0)
        return dict(score=bcd(m.mem[SCORE:SCORE + 3]), stage=m.mem[STAGE], lives=m.mem[LIVES])

    def snapshot(self, m):
        """the NMI was just taken with the foreground in its task loop (not the idle work) and the queue empty"""
        if m.cpu.pc != 0x66:
            return None
        sp = m.cpu.sp
        ret = m.mem[sp] | m.mem[(sp + 1) & 0xFFFF] << 8
        if ret not in LOOP or not m.mem[0x4000 | m.mem[0x40A1]] & 0x80:
            return None
        return dict(ram=ram_of(m.mem), latch=latches_of(m), sp=np.array(sp))

    def lockstep(self, tag, row0):
        return Lockstep(tag, dips(row0))


class Lockstep:
    """logic_test.py's driver: the sim build and the port's reference, booted together, compared every frame."""

    def __init__(self, tag, dip):
        self.r = r = SimRunner('galaxian', tag, 'GALAXIAN.PRG')
        self.sym, self.mem = r.sym, r.mem
        self.wait, self.done = r.sym['sim_wait'], r.sym['sim_frame_done']
        self.a6 = r.sym['g_block'] + 0x8000
        self.m = m = GalaxianPort(*dip)
        m.cpu.afmask = 0xc1
        for a_, v in ((IN0, m.dips[0]), (IN1, m.dips[1]), (IN2, m.dips[2]), (WDOG, 0xFF)):
            self.mem.w8(self.addr(a_), v)
        merged = set()
        for line in (build_dir('galaxian') / 'code_main.s').read_text().splitlines():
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
        self.last, self.frame = None, 0
        r.run_to({self.wait})
        m.frame = -1
        m.run_to_idle()
        m.booted = True
        self.compare(-1, latch=False)
        self.rows(-1)

    def addr(self, a):
        return self.a6 + (a if a < 0x8000 else a - 0x10000)

    def compare(self, f, latch=True):
        m, mem = self.m, self.mem
        sp = m.cpu.sp
        for lo, hi in AREAS:
            want = bytes(m.mem[lo:hi])
            got = self.r.read(self.addr(lo), hi - lo)
            diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and lo + i not in self.dead and
                    not (sp - 64 <= lo + i < sp)]
            if diff:
                raise RuntimeError('frame %d: %d RAM differences, ref pc %04x %s' % (
                    f, len(diff), m.cpu.pc, [(hex(a_), hex(got[a_ - lo]), hex(want[a_ - lo])) for a_ in diff[:12]]))
        got = [mem.r8(self.addr(a_)) & 1 for a_ in (0x7001, 0x7004)]
        if got != [m.nmi_enable, m.stars_on]:
            raise RuntimeError('frame %d: NMI enable / stars %s, reference %s' % (f, got, [m.nmi_enable, m.stars_on]))
        got = [mem.r8(self.addr(0x6800 + r)) & 1 for r in range(8)] + \
              [mem.r8(self.addr(0x6004 + r)) & 1 for r in range(4)] + [mem.r8(self.addr(0x7800))]
        want = m.sound + m.lfo + [m.pitch]
        if latch and got != want:
            raise RuntimeError('frame %d: the sound latch %s, reference %s' % (f, got, want))

    def rows(self, f):
        mem, sym = self.mem, self.sym
        now = self.r.read(self.addr(0x5000), 0x400)
        marks = self.r.read(sym['cell_dirty'], 1024)
        listed = sorted(mem.r16(sym['cell_list'] + 2 * k)
                        for k in range((mem.r32(sym['cell_ptr']) - sym['cell_list']) // 2))
        if listed != sorted(i for i in range(1024) if marks[i]):
            raise RuntimeError('frame %d: cell_list and cell_dirty disagree' % f)
        if self.last is not None and not mem.r8(sym['tiles_all']):
            for i in range(0x400):
                if now[i] != self.last[i] and not marks[i]:
                    raise RuntimeError('frame %d: %04x changed, its cell not listed (a writer missing in gen.py)' % (
                        f, 0x5000 + i))
        self.last = now
        self.r.write(sym['cell_dirty'], bytes(1024))
        mem.w32(sym['cell_ptr'], sym['cell_list'])
        mem.w8(sym['tiles_all'], 0)

    def cut(self, snap, k):
        """both sides get the snapshot's RAM, video and object RAM and latches"""
        m, mem = self.m, self.mem
        # the port's reference at its idle has the SP the board's foreground had before the NMI's push
        if m.cpu.sp != (int(snap['sp']) + 2) & 0xFFFF:
            raise SystemExit('snapshot %d: the board idles with SP %04x, the port %04x' % (
                k, int(snap['sp']) + 2, m.cpu.sp))
        o = 0
        for lo, hi in AREAS:
            blk = bytes(snap['ram'][o:o + hi - lo])
            m.mem[lo:hi] = blk
            self.r.write(self.addr(lo), blk)
            o += hi - lo
        la = [int(v) for v in snap['latch']]
        m.nmi_enable, m.stars_on, m.flip = la[0], la[1], la[2:4]
        m.sound, m.lfo, m.pitch = la[4:12], la[12:16], la[16]
        m.nmi_line = False
        for a_, v in zip((0x7001, 0x7004, 0x7006, 0x7007), la[:4]):
            mem.w8(self.addr(a_), v)
        for r in range(8):
            mem.w8(self.addr(0x6800 + r), m.sound[r])
        for r in range(4):
            mem.w8(self.addr(0x6004 + r), m.lfo[r])
        mem.w8(self.addr(0x7800), m.pitch)
        mem.w8(self.sym['gx_stars_on'], m.stars_on)
        mem.w8(self.sym['tiles_all'], 1)
        self.last = None

    def step(self, row):
        m, mem, r = self.m, self.mem, self.r
        m.in0, m.in1 = int(row[0]) & 0xFF & ~DIP_MASK[0], int(row[1]) & 0xFF & ~DIP_MASK[1]
        mem.w8(self.addr(IN0), m.in0 | m.dips[0])
        mem.w8(self.addr(IN1), m.in1 | m.dips[1])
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
        return ' (RAM, video and object RAM, NMI enable, stars, sound latch; every video RAM change marked)'


if __name__ == '__main__':
    main(GalaxianGame())
