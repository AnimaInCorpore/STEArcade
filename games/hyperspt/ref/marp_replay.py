"""A MARP recording through Hyper Sports: the reference follows it in MAME's schedule, and the translated program is
checked in lock-step from states of the recorded game (cut and compare; docs/marp.md, engine/marp_replay.py).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz] [--shift k] [--hz HZ]
    python ref/marp_replay.py cut <S.npz> [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['hyperspt'] (WolfMAME 0.106, raw: SYSTEM, P1_P2, P3_P4, DSW1, DSW2 = ports
0-4, the order of MAME konami/hyperspt.cpp's INPUT_PORTS; DSW2 $F0).  Recording frame n + 1 drives reference frame n.

`ref`: machine.HyperSports with the recording's ports, its main CPU at 2.048 MHz and 60 frames a second (--hz), as Track & Field's 0.95 recording: the recording follows only so.  With MAME 0.286's
1.536 MHz (60.606 Hz) the game lags the recording and the expert's 100 m freestyle stays without a qualification
(18,400 by frame 20,000, the event never changes).  The score: six BCD digits at $3480 (then a fixed 0).  Snapshots:
frames whose VBLANK finds the foreground in its task loop ($41B1-$41B7) with the queue empty and the IRQ enabled
(latch Q7, I clear) - the sprite RAM $1000-$10FF, video RAM, RAM and NVRAM $2000-$3FFF, the latch, S.

`cut`: the sim build (run/hyperspt_sim) and machine.HyperSportsPort boot together; at each snapshot both get its RAM and
latch and run --lockstep frames with the recording's inputs, compared as logic_test.py compares (sprite RAM, video RAM,
RAM, NVRAM, latch Q0/Q7, the sound commands).
"""
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
import marp_replay as R  # noqa: E402
import machine  # noqa: E402
from machine import HyperSports, HyperSportsPort  # noqa: E402

SCORE, EVENT = 0x3480, 0x3068
LOOP = range(0x41B1, 0x41B8)
AREAS = ((0x1000, 0x1100), (0x2000, 0x4000))


class Board(HyperSports):
    """the MAME-schedule reference at another main CPU clock: hz / 60 cycles a frame, the IRQ at each frame's end"""

    def __init__(self, dsw1, dsw2, hz):
        super().__init__(dsw1, dsw2)
        self.per_frame = None if hz == machine.CPU_HZ else hz / 60.0
        self.t = 0.0

    def run_frame(self):
        if self.per_frame is None:
            return super().run_frame()
        c = self.cpu
        self.t += self.per_frame
        c.run(int(self.t) - c.cycles)
        if self.latch[7]:
            c.set_irq(True)
        self.frame += 1


class Lockstep(R.SimLockstep):
    PRG, MEM, LATCH, LATCH_BITS = 'HYPERSPT.PRG', 'hs_mem', 'hs_latch', (0, 7)
    IO = (('io_sys', 'system'), ('io_in0', 'p1_p2'), ('io_in1', 'p3_p4'))
    DSW = (('io_dsw1', 'dsw1'), ('io_dsw2', 'dsw2'))
    AREAS = AREAS


class Game:
    mset = game = 'hyperspt'
    tag = 'hyperspt_sim'
    shift = 1
    hz = 2048000
    compared = 'RAM, NVRAM, video RAM, latch Q0/Q7 and the sound commands exact'

    @staticmethod
    def board(p, hz):
        return Board(int(p[0, 3]), int(p[0, 4]), hz)

    @staticmethod
    def feed(m, row):
        m.system, m.p1_p2, m.p3_p4 = int(row[0]), int(row[1]), int(row[2])

    @staticmethod
    def score(m):
        s = R.bcd(m.mem[SCORE:SCORE + 3])
        return s * 10 if s >= 0 else -1

    @staticmethod
    def status(m):
        return dict(event=int(m.mem[EVENT]))

    @staticmethod
    def idle(m):
        q = m.mem[0x301E] << 8 | m.mem[0x301F]
        return m.cpu.pc in LOOP and m.mem[q] & 0x80 != 0 and m.latch[7] and not m.cpu.cc & 0x10

    @staticmethod
    def snap(m):
        return dict(ram=R.areas_of(m, AREAS), latch=np.array(m.latch, np.uint8), sp=np.int64(m.cpu.s))

    @staticmethod
    def lockstep(p, tag):
        return Lockstep('hyperspt', tag, HyperSportsPort(int(p[0, 3]), int(p[0, 4])), Game.feed)


if __name__ == '__main__':
    R.main(Game)
