"""A MARP recording through Track & Field: the reference follows it in MAME's schedule, and the translated program is
checked in lock-step from states of the recorded game (cut and compare; docs/marp.md, engine/marp_replay.py).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz] [--shift k] [--hz HZ]
    python ref/marp_replay.py cut <S.npz> [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['trackfld'] (WolfMAME 0.95, raw: SYSTEM, IN0, IN1, DSW1, DSW2 = ports 0-4,
the order of MAME konami/trackfld.cpp's INPUT_PORTS; DSW2 $61: 1 life, game continues, upright, bonus 100000, records
erased at the reset, easy, demo sounds on).  Recording frame n + 1 drives reference frame n.

`ref`: machine.TrackField with the recording's ports, its main CPU at 2.048 MHz and 60 frames a second (--hz): the
recording follows only so.  With MAME 0.286's 1.536 MHz (60.606 Hz) the foreground's tasks take longer, the game
lags the recording and at frame ~1061 the player's first press of the 100 m dash comes before the gun (a flying
start, then 19.90 s: no qualification).  The score: six BCD digits at $2A80 (then a fixed 0; $2B74 holds the event's points).  Snapshots: frames whose
VBLANK finds the foreground in its task loop ($6160-$6166) with the queue empty and the IRQ enabled (latch Q7, I clear)
- RAM $1800-$1FFF, NVRAM, video and colour RAM $2800-$3FFF, the latch, S.

`cut`: the sim build (run/trackfld_sim) and machine.TrackFieldPort boot together; at each snapshot both get its RAM and
latch and run --lockstep frames with the recording's inputs, compared as logic_test.py compares (RAM, NVRAM, video RAM,
latch Q0/Q7, the sound commands).
"""
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
import marp_replay as R  # noqa: E402
import machine  # noqa: E402
from machine import TrackField, TrackFieldPort  # noqa: E402

SCORE, LIVES, EVENT = 0x2A80, 0x2B81, 0x2884
LOOP = range(0x6160, 0x6167)
AREAS = ((0x1800, 0x2000), (0x2800, 0x4000))


class Board(TrackField):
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
    PRG, MEM, LATCH, LATCH_BITS = 'TRACKFLD.PRG', 'tf_mem', 'tf_latch', (0, 7)
    IO = (('io_sys', 'system'), ('io_in0', 'in0'), ('io_in1', 'in1'))
    DSW = (('io_dsw1', 'dsw1'), ('io_dsw2', 'dsw2'))
    AREAS = AREAS


class Game:
    mset = game = 'trackfld'
    tag = 'trackfld_sim'
    shift = 1
    hz = 2048000
    compared = 'RAM, NVRAM, video RAM, latch Q0/Q7 and the sound commands exact'

    @staticmethod
    def board(p, hz):
        return Board(int(p[0, 3]), int(p[0, 4]), hz)

    @staticmethod
    def feed(m, row):
        m.system, m.in0, m.in1 = int(row[0]), int(row[1]), int(row[2])

    @staticmethod
    def score(m):
        s = R.bcd(m.mem[SCORE:SCORE + 3])
        return s * 10 if s >= 0 else -1

    @staticmethod
    def status(m):
        return dict(event=int(m.mem[EVENT]), lives=int(m.mem[LIVES]))

    @staticmethod
    def idle(m):
        q = m.mem[0x281A] << 8 | m.mem[0x281B]
        return m.cpu.pc in LOOP and m.mem[q] & 0x80 != 0 and m.latch[7] and not m.cpu.cc & 0x10

    @staticmethod
    def snap(m):
        return dict(ram=R.areas_of(m, AREAS), latch=np.array(m.latch, np.uint8), sp=np.int64(m.cpu.s))

    @staticmethod
    def lockstep(p, tag):
        return Lockstep('trackfld', tag, TrackFieldPort(int(p[0, 3]), int(p[0, 4])), Game.feed)


if __name__ == '__main__':
    R.main(Game)
