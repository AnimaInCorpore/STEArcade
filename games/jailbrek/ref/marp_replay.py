"""A MARP recording through Jail Break: the reference follows it in MAME's schedule, and the translated program is
checked in lock-step from states of the recorded game (cut and compare; docs/marp.md, engine/marp_replay.py).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz] [--shift k]
    python ref/marp_replay.py cut <S.npz> [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['jailbrek'] (WolfMAME 0.106, raw: SYSTEM, P1, P2, DSW1, DSW2, DSW3 = ports 0-5,
the order of MAME konami/jailbrek.cpp's INPUT_PORTS; DSW2 $59, DSW3 $0F: MAME's defaults).  Recording frame n + 1 drives
reference frame n (shift 1).

`ref`: Board, machine.JailBreak in mode '60': the main CPU at WolfMAME 0.106's clock, about 3 MHz (3.0 and 3.072 MHz
give the same score and lives at every 20,000th frame to the end; 1.536 MHz, MAME 0.286's source and WolfMAME 0.169's,
misses the first coin), 60 frames a second, the IRQ at each frame's end and an NMI pulse from a free 500 Hz timer
(WolfMAME 0.248's, measured there as a pulse every 3,072 cycles of 1.536 MHz from power-on).  MAME 0.286's source: the
005849's timer every 16 lines of a 60.606 Hz frame.  The score: six BCD digits at $1572, then a fixed 0 (the routine at
$834F-$8374); it stops at 999,990, the listed 9,999,900.  Snapshots: frames whose VBLANK finds the foreground in its
task loop ($8073-$8078: LDX <$3C; LDD ,X; ASLA; BCS) with the queue empty and the IRQ enabled (ctrl 4 bit 1, I clear) -
RAM, sprite RAM, video RAM, colour RAM and the scroll RAM $0000-$203F, the ctrl registers, S.

`cut`: the sim build (run/jailbrek_sim) and machine.JailBreakPort boot together; at each snapshot both get its RAM and
ctrl registers (the speech chip idle on both sides) and run --lockstep frames with the recording's inputs, compared as
logic_test.py compares (RAM, the ctrl registers, the speech chip's BSY and its count, the SN76489A's registers).
"""
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
import marp_replay as R  # noqa: E402
import machine  # noqa: E402
from machine import JailBreak, JailBreakPort  # noqa: E402

SCORE = 0x1572
LOOP = range(0x8073, 0x8079)
AREAS = ((0x0000, 0x2040),)
MODE = '60'
HZ = 3000000


class Board(JailBreak):
    """machine.JailBreak in one of the timings: '286' (MAME 0.286's source: the 005849's timer every 16 lines of a
    60.606 Hz frame), '248' (the 0.248 binary, measured: an NMI pulse every 3072 cycles from power-on, the IRQ at each
    25344-cycle frame's end), '60' (as '248' with 60 Hz frames: 25600 cycles)"""

    def __init__(self, dsw1, dsw2, dsw3, mode=MODE, hz=HZ, refresh=60, nmi_hz=500):
        super().__init__(dsw1, dsw2, dsw3)
        self.mode = mode
        self.mame248 = mode in ('248', '60')
        self.hz, self.refresh, self.nmi_hz = hz, refresh, nmi_hz
        self.k, self.nk = 0, 1
        self.nmi_next = hz // nmi_hz

    def run_frame(self):
        if self.mode != '60':
            return super().run_frame()
        c = self.cpu
        self.k += 1
        end = self.k * self.hz // self.refresh
        while True:
            t = min(self.nmi_next, end)
            if t > c.cycles:
                c.run(t - c.cycles)
            if t == self.nmi_next:
                self.nk += 1
                self.nmi_next = self.nk * self.hz // self.nmi_hz
                if self.ctrl[4] & 1:
                    c.set_nmi(True)
                    c.set_nmi(False)
            if t == end:
                break
        if self.ctrl[4] & 2:
            c.set_irq(True)
        self.frame += 1


class Lockstep(R.SimLockstep):
    PRG, MEM = 'JAILBREK.PRG', 'jb_mem'
    IO = (('io_sys', 'system'), ('io_p1', 'p1'), ('io_p2', 'p2'))
    DSW = (('io_dsw1', 'dsw1'), ('io_dsw2', 'dsw2'), ('io_dsw3', 'dsw3'))
    AREAS = AREAS

    def __init__(self, *a, **k):
        self.sn = {'regs': [0] * 8, 'latch': 0, 'at': 0}
        super().__init__(*a, **k)

    def compare(self, f):
        m, mem, sym = self.m, self.mem, self.sym
        sp = self.ref_sp()
        for lo, hi in self.AREAS:
            want = bytes(m.mem[lo:hi])
            got = bytes(mem.r_block(self.base + lo, hi - lo))
            diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and not (sp - 64 <= lo + i < sp)]
            if diff:
                raise RuntimeError('frame %d: %d RAM differences, ref pc %04x %s' % (
                    f, len(diff), m.cpu.pc, [(hex(a), hex(got[a - lo]), hex(want[a - lo])) for a in diff[:12]]))
        ctrl = list(mem.r_block(sym['jb_ctrl'], 8))
        if ctrl != m.ctrl:
            raise RuntimeError('frame %d: ctrl %s, reference %s' % (f, ctrl, m.ctrl))
        if mem.r16(sym['jb_bsy_left']) != m.bsy_left or mem.r8(sym['jb_bsy']) != m.bsy:
            raise RuntimeError('frame %d: BSY %d count %d, reference %d %d' % (
                f, mem.r8(sym['jb_bsy']), mem.r16(sym['jb_bsy_left']), m.bsy, m.bsy_left))
        sn = self.sn                              # (logic_test.py sound: the SN76489A's register file)
        for fr, kind, v in m.sound_log[sn['at']:]:
            if kind == 'sn':
                if v & 0x80:
                    sn['latch'] = v >> 4 & 7
                    sn['regs'][sn['latch']] = sn['regs'][sn['latch']] & 0x3F0 | v & 15
                elif sn['latch'] & 1 or sn['latch'] == 6:
                    sn['regs'][sn['latch']] = sn['regs'][sn['latch']] & 0x3F0 | v & 15
                else:
                    sn['regs'][sn['latch']] = sn['regs'][sn['latch']] & 15 | (v & 0x3F) << 4
        sn['at'] = len(m.sound_log)
        got = [mem.r16(sym['jb_sn'] + 2 * i) for i in range(8)]
        if got != sn['regs']:
            raise RuntimeError('frame %d: SN registers %s, reference %s' % (f, got, sn['regs']))

    def cut(self, snap, k):
        m, mem, sym = self.m, self.mem, self.sym
        blk = bytes(snap['ram'])
        m.mem[0:0x2040] = blk
        mem.w_block(self.base, blk)
        m.ctrl = [int(v) for v in snap['ctrl']]
        for n, v in enumerate(m.ctrl):
            m.mem[0x2040 + n] = v
            mem.w8(sym['jb_ctrl'] + n, v)
            mem.w8(self.base + 0x2040 + n, v)
        m.bsy = m.bsy_left = 0                    # (the speech chip idle on both sides)
        mem.w8(sym['jb_bsy'], 0)
        mem.w16(sym['jb_bsy_left'], 0)


class Game:
    mset = game = 'jailbrek'
    tag = 'jailbrek_sim'
    shift = 1
    hz = HZ
    wrap = 10 ** 8                                  # (the score stops at 999,990 x 10: no wrap)
    compared = 'RAM, the ctrl registers, the speech chip\'s BSY and the SN76489A\'s registers exact'

    @staticmethod
    def inputs(rec):
        return (rec.ports[:, :6] & 0xFF).astype(np.uint8)

    @staticmethod
    def board(p, hz):
        return Board(int(p[0, 3]), int(p[0, 4]), int(p[0, 5]), hz=int(hz))

    @staticmethod
    def feed(m, row):
        m.system, m.p1, m.p2 = int(row[0]), int(row[1]), int(row[2])

    @staticmethod
    def score(m):
        s = R.bcd(m.mem[SCORE:SCORE + 3])
        return s * 10 if s >= 0 else -1

    @staticmethod
    def status(m):
        return dict(lives=int(m.mem[0x15CE]))

    @staticmethod
    def idle(m):
        q = m.mem[JailBreakPort.QPTR] << 8 | m.mem[JailBreakPort.QPTR + 1]
        return m.cpu.pc in LOOP and m.mem[q] & 0x80 != 0 and m.ctrl[4] & 2 and not m.cpu.cc & 0x10

    @staticmethod
    def snap(m):
        return dict(ram=R.areas_of(m, AREAS), ctrl=np.array(m.ctrl, np.uint8), sp=np.int64(m.cpu.s))

    @staticmethod
    def lockstep(p, tag):
        return Lockstep('jailbrek', tag, JailBreakPort(int(p[0, 3]), int(p[0, 4]), int(p[0, 5])), Game.feed)


if __name__ == '__main__':
    R.main(Game)
