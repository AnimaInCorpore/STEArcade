"""A MARP recording through Scramble (engine/marp_cut.py, docs/marp.md): the reference follows it in MAME's schedule
(`ref`), and the translated program is checked in lock-step from states of the recorded game (`cut`).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut [S.npz] [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['scramble'] unless --rec names another (WolfMAME 0.106 raw: IN0, IN1, IN2 =
ports 0-2, PPI 0's ports A-C, active low, the driver's order).

`ref`: machine.Scramble.run_frame with the recording's ports (recording frame n + 1 drives reference frame n); the DIP
switches from its first row (IN1 bits 0-1 the lives, IN2 bits 1-3 the coinage and cabinet; the recording: 5 lives,
A 1/1, upright).  IN2's bits 5 and 7 are the protection's (the board's own, not the recording's).  The score is P1's
six BCD digits at $40A2 (low byte first; it wraps at 1,000,000), the stage $411E (0-5), lives $4108.  A snapshot is
taken where VBLANK finds the foreground idle: the NMI just taken (pc $0066) with its return address in the task loop
($01C1-$01CF and its piece $041A-$041F, not in the idle work $0204) and the queue empty; it keeps the RAM, video and
object RAM, SP, the latches, both PPIs and the protection's state.
It does not follow this recording (2026-12-16, engine/z80.py with MAME's (ix+d) T-states): with shifts 0-2 all lives are
lost by frame 6,000-8,000 (score 7,240 to 13,310).  The game's random numbers come from `ld a,r` ($2296, $25FF, $26A3),
so the R register must count exactly as in WolfMAME 0.106.  z80.py's nmi() leaves R as it is; MAME 0.286's take_nmi
counts it (m_r++).

`cut`: the translated program (run/<tag>, Musashi; logic_test.py's build) and the port's reference
(machine.ScramblePort) boot together; at each snapshot both get its RAM, video and object RAM, latches, PPI 1's state
(the sound latch and control, port C, the protection) and the same `ld a,r` state (their registers stay their own,
equal from the boot: the task loop holds nothing in them), and run --lockstep arcade frames with the recording's inputs
from there, compared every frame as logic_test.py compares them (RAM, video and object RAM, NMI enable, stars,
background, the protection, the sound commands, every changed video RAM cell listed).  The sim's sound board
(snd_frame) is switched off: the reference has no sound CPU, so its state is in no snapshot.  The sim's start code sets
the default DIP switches: the boot is held at Z0000 while the recording's are written (the boot reads the lives into
$4007).
"""
from pathlib import Path
import re
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[1] / 'galaxian' / 'tools'), str(HERE.parents[2] / 'engine')]
from marp_cut import Game, SimRunner, main  # noqa: E402
from paths import build_dir  # noqa: E402
from machine import Scramble, ScramblePort  # noqa: E402

SCORE, STAGE, LIVES = 0x40A2, 0x411E, 0x4108
LOOP = set(range(0x01C1, 0x01D0)) | set(range(0x041A, 0x0420))  # the task loop without its idle work ($01CB calls $0204)
AREAS = ((0x4000, 0x4800), (0x4800, 0x4C00), (0x5000, 0x5100))
IN0, IN1, IN2 = 0x8100, 0x8101, 0x8102


def dips(row0):
    """IN1 bits 0-1 (lives), IN2 bits 1-3 (coinage, cabinet)"""
    return int(row0[1]) & 0x03, int(row0[2]) & 0x0E


def bcd(b):
    return int('%02x%02x%02x' % (b[2], b[1], b[0]), 10) if all(v >> 4 < 10 and v & 15 < 10 for v in b) else -1


def ram_of(mem):
    return np.concatenate([np.frombuffer(bytes(mem[lo:hi]), np.uint8) for lo, hi in AREAS])


def latches_of(m):
    """NMI enable, background, stars, flip x, flip y, the sound latch and control, the protection's result, PPI 0's
    control and latches, PPI 1's"""
    return np.array([m.nmi_enable, m.background, m.stars_on] + list(m.flip) +
                    [m.sound_latch, m.sound_ctrl, m.prot_result] +
                    [m.ppi[0].ctrl] + list(m.ppi[0].latch) + [m.ppi[1].ctrl] + list(m.ppi[1].latch), np.uint8)


def set_inputs(m, row):
    m.in0, m.in1, m.in2 = (int(v) & 0xFF for v in row[:3])


class ScrambleGame(Game):
    set = port = 'scramble'
    shift = 1
    score_wrap = 1_000_000
    tag = 'scramble_sim'

    def ref(self, row0):
        return Scramble(*dips(row0))

    def frame(self, m, row, f):
        set_inputs(m, row)
        m.frame = f
        m.run_frame()

    def state(self, m):
        return dict(score=bcd(m.mem[SCORE:SCORE + 3]), stage=m.mem[STAGE], lives=m.mem[LIVES])

    def snapshot(self, m):
        """the NMI was just taken with the foreground in its task loop (not the idle work) and the queue empty"""
        if m.cpu.pc != 0x66:
            return None
        sp = m.cpu.sp
        ret = m.mem[sp] | m.mem[(sp + 1) & 0xFFFF] << 8
        if ret not in LOOP or not m.mem[0x4000 | m.mem[0x40A1]] & 0x80:
            return None
        return dict(ram=ram_of(m.mem), latch=latches_of(m), prot=np.array(m.prot_state, np.uint32), sp=np.array(sp))

    def lockstep(self, tag, row0):
        return Lockstep(tag, dips(row0))


class Lockstep:
    """logic_test.py's driver: the sim build and the port's reference, booted together, compared every frame."""

    def __init__(self, tag, dip):
        self.r = r = SimRunner('scramble', tag, 'SCRAMBLE.PRG', bad=('z80_badpc', 'snd_badpc'))
        self.sym, self.mem = r.sym, r.mem
        self.mem.w16(self.sym['snd_frame'], 0x4e75)      # (the sound board's frame off: its state is no snapshot's)
        self.wait, self.done = r.sym['sim_wait'], r.sym['sim_frame_done']
        self.a6 = r.sym['g_block'] + 0x8000
        self.m = m = ScramblePort(*dip)
        m.cpu.afmask = 0xc1
        merged = set()
        for line in (build_dir('scramble') / 'code_main.s').read_text().splitlines():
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
        self.snd, self.nlog, self.last, self.frame = 0, 0, None, 0
        # the boot reads the DIP switches (the lives into $4007): the sim's start code sets its defaults, so the
        # recording's go in after it (a loop at the reset entry Z0000 while the ports are written)
        z0 = self.sym['Z0000']
        word = self.mem.r16(z0)
        self.mem.w16(z0, 0x60FE)
        r.run_to({z0})
        self.mem.w16(z0, word)
        self.inputs()
        r.run_to({self.wait})
        m.frame = -1
        m.run_to_idle()
        m.booted = True
        self.compare(-1)                      # (the boot's sound commands: frame -1)
        self.rows(-1)

    def addr(self, a):
        return self.a6 + (a if a < 0x8000 else a - 0x10000)

    def inputs(self):
        """the sim's IN0-IN2 as logic_test.py writes them (IN2: the protection's bits from the sim's own result)"""
        m, mem, sym = self.m, self.mem, self.sym
        mem.w8(self.addr(IN0), m.ppi0_in(0))
        mem.w8(self.addr(IN1), m.ppi0_in(1))
        in2 = (m.in2 & 0x51) | m.dips[1]
        mem.w8(sym['in2_pl'], in2)
        mem.w8(self.addr(IN2), in2 | (0 if mem.r8(sym['prot_result']) & 0x80 else 0xA0))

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
        got = [mem.r8(self.addr(a_)) & 1 for a_ in (0x6801, 0x6804, 0x6803)]
        if got != [m.nmi_enable, m.stars_on, m.background]:
            raise RuntimeError('frame %d: NMI enable / stars / background %s, reference %s' % (
                f, got, [m.nmi_enable, m.stars_on, m.background]))
        got = (mem.r32(sym['prot_state']), mem.r8(sym['prot_result']))
        if got != (m.prot_state, m.prot_result):
            raise RuntimeError('frame %d: the protection %s, reference %s' % (f, got, (m.prot_state, m.prot_result)))
        head = mem.r8(sym['snd_head'])
        got = [mem.r8(sym['snd_ring'] + ((self.snd + i) & 255)) for i in range((head - self.snd) & 255)]
        want = [v for fr, _, v in m.sound_log[self.nlog:] if fr == f]
        if got != want:
            raise RuntimeError('frame %d: sound commands %s, reference %s' % (f, got, want))
        self.snd, self.nlog = head, len(m.sound_log)

    def rows(self, f):
        mem, sym = self.mem, self.sym
        now = self.r.read(self.addr(0x4800), 0x400)
        marks = self.r.read(sym['cell_dirty'], 1024)
        listed = sorted(mem.r16(sym['cell_list'] + 2 * k)
                        for k in range((mem.r32(sym['cell_ptr']) - sym['cell_list']) // 2))
        if listed != sorted(i for i in range(1024) if marks[i]):
            raise RuntimeError('frame %d: cell_list and cell_dirty disagree' % f)
        if self.last is not None and not mem.r8(sym['tiles_all']):
            for i in range(0x400):
                if now[i] != self.last[i] and not marks[i]:
                    raise RuntimeError('frame %d: %04x changed, its cell not listed (a writer missing in gen.py)' % (
                        f, 0x4800 + i))
        self.last = now
        self.r.write(sym['cell_dirty'], bytes(1024))
        mem.w32(sym['cell_ptr'], sym['cell_list'])
        mem.w8(sym['tiles_all'], 0)

    def cut(self, snap, k):
        """both sides get the snapshot's RAM, video and object RAM, latches, PPI 1 and the protection, and the same
        `ld a,r` state"""
        m, mem, sym = self.m, self.mem, self.sym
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
        m.nmi_enable, m.background, m.stars_on, m.flip = la[0], la[1], la[2], la[3:5]
        m.sound_latch, m.sound_ctrl, m.prot_result = la[5:8]
        m.ppi[0].ctrl, m.ppi[0].latch = la[8], la[9:12]
        m.ppi[1].ctrl, m.ppi[1].latch = la[12], la[13:16]
        m.prot_state = int(snap['prot'])
        m.nmi_line = False
        for a_, v in zip((0x6801, 0x6803, 0x6804, 0x6806, 0x6807), la[:5]):
            mem.w8(self.addr(a_), v)
        mem.w8(sym['snd_latch_m'], m.sound_latch)
        mem.w8(sym['snd_ctl'], m.sound_ctrl)
        mem.w8(sym['ppi1_ctl'], m.ppi[1].ctrl)
        mem.w8(sym['ppi1_c'], m.ppi[1].latch[2])
        mem.w8(sym['prot_result'], m.prot_result)
        mem.w32(sym['prot_state'], m.prot_state)
        cm = (0xF0 if m.ppi[1].ctrl & 0x08 else 0) | (0x0F if m.ppi[1].ctrl & 0x01 else 0)
        back = (m.prot_result & cm) | (m.ppi[1].latch[2] & ~cm & 0xFF)       # (port C read back: scramble.s .rb)
        mem.w8(self.addr(0x8202), back)
        mem.w8(self.addr(0x9212), back)
        mem.w8(sym['gx_stars_on'], m.stars_on)
        rnd = (0xACE1 ^ (k * 0x9E37)) & 0xFFFF or 1
        m.rnd_state = rnd
        mem.w16(sym['rnd_state'], rnd)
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
        return (' (RAM, video and object RAM, NMI enable, stars, background, protection, sound commands; every video '
                'RAM change marked)')


if __name__ == '__main__':
    main(ScrambleGame())
