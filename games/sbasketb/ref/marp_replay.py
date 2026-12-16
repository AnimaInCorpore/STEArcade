"""A MARP recording through Super Basketball: the reference follows it in MAME's schedule, and the translated program is
checked in lock-step from states of the recorded game (cut and compare; docs/marp.md, engine/marp_replay.py).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz] [--shift k] [--hz HZ]
    python ref/marp_replay.py cut <S.npz> [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['sbasketb'] (WolfMAME 0.177, MAMEINP 3.5, 60 frames a second, five ports
sorted by tag: DSW1, DSW2, P1, P2, SYSTEM; DSW2 $68, the default of the WolfMAME binaries: "Starting Score" 70-78).
Recording frame n drives reference frame n (shift 0).

`ref`: Board (machine.SBasket in the recording's timing) with the recording's ports at 1.4 MHz, the clock the WolfMAME
binaries run the board at (the README: WolfMAME 0.248; WolfMAME 0.169 -listxml; MAME 0.286's source: 1.536 MHz).
WolfMAME 0.169 played the recording (its ports put back in the driver's order) to the listed 314,100; its RAM
($2000-$2FFF, every frame, scripts/mame_inp_dump.py) is the reference's 120 frames on, and two timing details make the
reference equal to it at every frame to the end: the store to Q1 (INTST) that straddles a VBLANK
(machine.SBasket.run_frame, frame 11,853) and the VBLANK 8/3 of a CPU cycle earlier than line 240 of the
reference's 60 Hz frame (Board.vblank: frame 23,294's STA $3C81 starts 7 cycles before line 240 and MAME takes no
IRQ; the phases of a whole cycle leave it at 11,854 or 23,294, 7/3 at 36,653).  The score: player 1's BCD digits at $20A0-$20A2 (then a fixed 0; cover.py's cheat: $20A1-$20A2).  Snapshots: frames whose VBLANK finds the
foreground at the end of its task loop ($611E-$6126: LDX <$1A; LDD ,X; ASLA; LBCS $60F9, registers reloaded each pass)
with the queue empty and the IRQ enabled (latch Q1, I clear) - RAM $2000-$3BFF, the palette bank $3C20, the scroll
$3F80, the latch, S.

`cut`: the sim build (run/sbasketb_sim) and machine.SBasketPort boot together; at each snapshot both get its RAM and
latch and run --lockstep frames with the recording's inputs, compared as logic_test.py compares (RAM, video RAM, sprite
RAM, the palette bank, the scroll, latch Q0/Q1/Q5, the sound commands).
"""
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
import marp_replay as R  # noqa: E402
from machine import LINES, VBLANK_LINE, SBasket, SBasketPort  # noqa: E402

SCORE = 0x20A0
LOOP = range(0x611E, 0x6127)
AREAS = ((0x2000, 0x3C00), (0x3C20, 0x3C21), (0x3F80, 0x3F81))


class Board(SBasket):
    """machine.SBasket in the timing WolfMAME played the recording in: the VBLANK floor(x - 8/3), x the cycle of line
    240 (found against WolfMAME 0.169's RAM to the end of the recording; see the docstring)"""

    def vblank(self, k):
        return ((k * LINES + VBLANK_LINE) * self.hz * 3 - 8 * 60 * LINES) // (60 * LINES * 3)


class Lockstep(R.SimLockstep):
    PRG, MEM, LATCH, LATCH_BITS = 'SBASKETB.PRG', 'sb_mem', 'sb_latch', (0, 1, 5)
    IO = (('io_sys', 'system'), ('io_p1', 'p1'), ('io_p2', 'p2'))
    DSW = (('io_dsw1', 'dsw1'), ('io_dsw2', 'dsw2'))
    AREAS = AREAS
    BAD = (0, 4, 10)

    def boot_ref(self):
        self.m.boot()


class Game:
    mset = game = 'sbasketb'
    tag = 'sbasketb_sim'
    shift = 0
    hz = 1400000
    compared = 'RAM, video RAM, sprite RAM, the palette bank, the scroll, latch Q0/Q1/Q5 and the sound commands exact'

    @staticmethod
    def inputs(rec):
        """-> SYSTEM, P1, P2, DSW1, DSW2 (the recording's ports sorted by tag)"""
        r = (rec.ports[:, :5] & 0xFF).astype(np.uint8)
        return r[:, [4, 2, 3, 0, 1]]

    @staticmethod
    def board(p, hz):
        return Board(int(p[0, 3]), int(p[0, 4]), hz=int(hz))

    @staticmethod
    def feed(m, row):
        m.system, m.p1, m.p2 = int(row[0]), int(row[1]), int(row[2])

    @staticmethod
    def score(m):
        s = R.bcd(m.mem[SCORE:SCORE + 3]) if m.latch[1] else -1      # (not in the self-test: IRQ off, RAM patterns)
        return s * 10 if s >= 0 else -1

    @staticmethod
    def status(m):
        return dict()

    @staticmethod
    def idle(m):
        q = m.mem[0x201A] << 8 | m.mem[0x201B]
        return m.cpu.pc in LOOP and m.mem[q] & 0x80 != 0 and m.latch[1] and not m.cpu.cc & 0x10

    @staticmethod
    def snap(m):
        return dict(ram=R.areas_of(m, AREAS), latch=np.array(m.latch, np.uint8), sp=np.int64(m.cpu.s))

    @staticmethod
    def lockstep(p, tag):
        return Lockstep('sbasketb', tag, SBasketPort(int(p[0, 3]), int(p[0, 4])), Game.feed)


if __name__ == '__main__':
    R.main(Game)
