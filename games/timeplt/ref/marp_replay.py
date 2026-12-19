"""A MARP recording through Time Pilot (engine/marp_cut.py, docs/marp.md): the reference follows it in MAME's
schedule (`ref`), and the translated program is checked in lock-step from states of the recorded game (`cut`).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut [S.npz] [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['timeplt'] unless --rec names another.

`ref`: machine.Timeplt.run_frame with the recording's ports (IN0, IN1, IN2, DSW0, DSW1 = ports 0-4; recording frame
n + 1 drives reference frame n); the score is P1's six BCD digits at $AD33 (low byte first), stage $AD11, lives
$AD10.  A snapshot is taken where VBLANK finds the foreground idle (the NMI's return address in the task loop
$0B90-$0B9D, the queue empty): RAM $A000-$AFFF, the sprite RAMs, the latch and SP.

`cut`: the translated program (run/<tag>, Musashi; logic_test.py's build) and the port's reference
(machine.TimepltPort) boot together; at each snapshot both get its RAM, sprite RAMs and latch (their registers stay
their own, equal from the boot: the task loop holds nothing in them) and the same `ld a,r` state, and run --lockstep
arcade frames with the recording's inputs from there, compared every frame as logic_test.py compares them (RAM,
sprite RAMs, latch Q0, the sound commands, the reused clouds, every changed video RAM cell listed).  The port's own
schedule (tasks in zero time, `ld a,r` its shift register) does not keep to the recorded game after a cut; the cut
checks the translation from states the coverage seeds may never reach (late stages, the recorded player's moves).
"""
from pathlib import Path
import re
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
from marp_cut import Game, SimRunner, main  # noqa: E402
from paths import build_dir  # noqa: E402
from machine import Timeplt, TimepltPort  # noqa: E402

SCORE, LIVES, STAGE = 0xAD33, 0xAD10, 0xAD11
LOOP = range(0x0B90, 0x0B9E)
AREAS = ((0xA000, 0xB000), (0xB000, 0xB100), (0xB400, 0xB500))


def bcd(b):
    return int('%02x%02x%02x' % (b[2], b[1], b[0]), 10) if all(v >> 4 < 10 and v & 15 < 10 for v in b) else -1


def ram_of(mem):
    return np.concatenate([np.frombuffer(bytes(mem[lo:hi]), np.uint8) for lo, hi in AREAS])


class TimePilot(Game):
    set = port = 'timeplt'
    shift = 1
    score_wrap = 1_000_000
    tag = 'timeplt_sim'

    def ref(self, row0):
        return Timeplt(int(row0[3]) & 0xFF, int(row0[4]) & 0xFF)

    def frame(self, m, row, f):
        m.system, m.p1, m.p2, m.dsw0, m.dsw1 = (int(v) & 0xFF for v in row[:5])
        m.frame = f
        m.run_frame()

    def state(self, m):
        return dict(score=bcd(m.mem[SCORE:SCORE + 3]), stage=m.mem[STAGE], lives=m.mem[LIVES])

    def snapshot(self, m):
        """the NMI was just taken with the foreground in its task loop and the queue empty"""
        if not m.latch[0]:
            return None
        sp = m.cpu.sp
        ret = m.mem[sp] | m.mem[(sp + 1) & 0xFFFF] << 8
        if ret not in LOOP or not m.mem[0xAC00 | m.mem[0xA9B3]] & 0x80:
            return None
        return dict(ram=ram_of(m.mem), latch=np.array(m.latch, np.uint8), sp=np.array(sp))

    def lockstep(self, tag, row0):
        return Lockstep(tag, int(row0[3]) & 0xFF, int(row0[4]) & 0xFF)


class Lockstep:
    """logic_test.py's driver: the sim build and the port's reference, booted together, compared every frame."""

    def __init__(self, tag, dsw0, dsw1):
        self.r = r = SimRunner('timeplt', tag, 'TIMEPLT.PRG')
        self.sym, self.mem = r.sym, r.mem
        self.wait, self.done = r.sym['sim_wait'], r.sym['sim_frame_done']
        self.a6 = r.sym['g_block'] + 0x8000
        self.m = m = TimepltPort(dsw0, dsw1)
        m.cpu.afmask = 0xc1
        for a_, v in ((0x7F00, 0xFF), (0x7F01, dsw1), (0x7F02, 0xFF), (0x7F03, 0xFF), (0x7F04, 0xFF), (0x7F05, dsw0)):
            self.mem.w8(self.addr(a_), v)
        merged = set()
        for line in (build_dir('timeplt') / 'code_main.s').read_text().splitlines():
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
        self.snd, self.last, self.frame, self.clouds = 0, None, 0, 0
        r.run_to({self.wait})
        m.frame = -1
        m.run_to_idle()
        m.booted = True
        self.compare(-1, clouds=False)
        self.rows(-1)

    def addr(self, a):
        return self.a6 + (a if a < 0x8000 else a - 0x10000)

    def compare(self, f, clouds=True):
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
        if (mem.r8(self.addr(0xC300)) & 1) != m.latch[0]:
            raise RuntimeError('frame %d: latch Q0 %d, reference %d' % (f, mem.r8(self.addr(0xC300)) & 1, m.latch[0]))
        head = mem.r8(sym['snd_head'])
        got = [mem.r8(sym['snd_ring'] + ((self.snd + i) & 255)) for i in range((head - self.snd) & 255)]
        want = [v for fr, v in m.sound_log if fr == f]
        if got != want:
            raise RuntimeError('frame %d: sound commands %s, reference %s' % (f, got, want))
        self.snd = head
        if clouds:
            n = mem.r16(sym['cloud_n'])
            got = [tuple(mem.r_block(sym['cloud_list'] + 6 * i, 6)) for i in range(n)]
            got = [(g[1],) + g[2:] for g in got]
            if got != [tuple(e) for e in m.extra]:
                raise RuntimeError('frame %d: reused clouds %s, reference %s' % (f, got, m.extra))

    def rows(self, f):
        mem, sym = self.mem, self.sym
        now = self.r.read(self.addr(0xA000), 0x800)
        marks = self.r.read(sym['cell_dirty'], 1024)
        listed = sorted(mem.r16(sym['cell_list'] + 2 * k)
                        for k in range((mem.r32(sym['cell_ptr']) - sym['cell_list']) // 2))
        if listed != sorted(i for i in range(1024) if marks[i]):
            raise RuntimeError('frame %d: cell_list and cell_dirty disagree' % f)
        if self.last is not None and not mem.r8(sym['tiles_all']):
            for i in range(0x800):
                if now[i] != self.last[i] and not marks[i & 0x3ff]:
                    raise RuntimeError('frame %d: %04x changed, its cell not listed (a writer missing in gen.py)' % (
                        f, 0xA000 + i))
        self.last = now
        self.r.write(sym['cell_dirty'], bytes(1024))
        mem.w32(sym['cell_ptr'], sym['cell_list'])
        mem.w8(sym['tiles_all'], 0)

    def cut(self, snap, k):
        """both sides get the snapshot's RAM, sprite RAMs, latch and the same `ld a,r` state"""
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
        m.latch = [int(v) for v in snap['latch']]
        for q, v in enumerate(m.latch):
            mem.w8(self.addr(0xC300 + 2 * q), v)
            mem.w8(self.addr(0xC301 + 2 * q), v)
        m.nmi_line = False
        rnd = (0xACE1 ^ (k * 0x9E37)) & 0xFFFF or 1
        m.rnd_state = rnd
        mem.w16(self.sym['rnd_state'], rnd)
        mem.w8(self.sym['tiles_all'], 1)
        self.last = None

    def step(self, row):
        m, mem, r = self.m, self.mem, self.r
        m.system, m.p1, m.p2 = (int(v) & 0xFF for v in row[:3])
        for a_, v in zip((0x7F02, 0x7F03, 0x7F04), (m.system, m.p1, m.p2)):
            mem.w8(self.addr(a_), v)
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
        self.clouds += len(m.extra)

    def state(self):
        return dict(stage=self.m.mem[STAGE])

    def summary(self):
        return ' (RAM, sprite RAMs, latch, sound commands, %d reused clouds; every video RAM change marked)' % self.clouds


if __name__ == '__main__':
    main(TimePilot())
