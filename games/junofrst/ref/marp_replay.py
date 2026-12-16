"""A MARP recording through Juno First: the reference follows it in MAME's schedule, and the translated program is
checked in lock-step from states of the recorded game (cut and compare; docs/marp.md, engine/marp_replay.py).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz] [--shift k]
    python ref/marp_replay.py cut <S.npz> [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['junofrst'] (WolfMAME 0.184, MAMEINP 3.5, 60 frames a second, five ports
sorted by tag: DSW1, DSW2, P1, P2, SYSTEM; DSW2 $7B).  Recording frame n - 1 drives reference frame n (shift -1: the
coin at frame 5,162 lands as in WolfMAME 0.169's playback only so; shifts 0 and +1 differ there).

`ref`: Board, machine.Juno in the timing of the WolfMAME binaries that recorded and play it: the main CPU at 1.5 MHz
(WolfMAME 0.169's -listxml), an old-style 60 Hz screen that starts in its VBLANK, the IRQ every second VBLANK while
latch Q0 allows it.  Its RAM equals WolfMAME 0.169's playback for the 35,000 frames compared.  MAME 0.286's source:
18.432 MHz / 12 = 1.536 MHz and a raw 60.606 Hz screen.  The score: six BCD digits at $8860 (high byte
first, no fixed digit); it wraps at 1,000,000 (the listed 30,150,190 is 30 wraps and 150,190).  Snapshots: frames whose VBLANK finds the foreground in its task loop ($A010-$A015: LDX <$72; LDD ,X;
ASLA; BCS) with the queue empty, the IRQ enabled (latch Q0, I clear) and the IRQ due at this VBLANK - the video RAM
$0000-$7FFF, the palette RAM, RAM $8100-$8FFF, the latch, the bank, S.

`cut`: the sim build (run/junofrst_sim) and machine.JunoPort boot together; at each snapshot both get its RAM, video
RAM (the STE's planar picture: rows 16-239), latch and bank and run --lockstep frames with the recording's inputs,
compared as logic_test.py compares (palette RAM, RAM, the picture, latch Q0/Q4/Q5, the bank, the sound commands).
"""
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
import marp_replay as R  # noqa: E402
from machine import Juno, JunoPort  # noqa: E402

SCORE = 0x8860
LOOP = range(0xA010, 0xA016)
AREAS = ((0x0000, 0x8010), (0x8100, 0x9000))
COMPARED = ((0x8000, 0x8010), (0x8100, 0x9000))     # (logic_test.py; the video RAM as the picture)
HZ = 1500000
REFRESH = 60


class Board(Juno):
    """machine.Juno in WolfMAME 0.169-0.184's timing: the main CPU at 1.5 MHz, an old-style 60 Hz screen that starts in
    its VBLANK (the VBLANKs at k / 60 s, k = 1, 2, ...)"""

    def __init__(self, dsw1, dsw2, hz=HZ, phase=0, toggle=1):
        super().__init__(dsw1, dsw2)
        self.hz, self.phase = hz, phase
        self.toggle = toggle
        self.k = 1
        self.next_vblank = self.vblank(1)

    def vblank(self, k):
        return k * self.hz // REFRESH + self.phase

    def run_frame(self):
        c = self.cpu
        if self.next_vblank > c.cycles:
            c.run(self.next_vblank - c.cycles)
        self.toggle ^= 1
        if self.toggle and self.latch[0]:
            c.set_irq(True)
        self.k += 1
        self.next_vblank = self.vblank(self.k)
        self.frame += 1


def planar(mem):
    """the reference's video RAM (rows 16-239) as src/render.s keeps it: 256 lines (line 255 - x) of 160 bytes, the 224
    pixels (column y - 16) from byte 24, 14 groups of four plane words (logic_test.py picture's inverse)"""
    v = np.frombuffer(bytes(mem[0:0x8000]), np.uint8).reshape(256, 128)
    px = np.empty((256, 256), np.uint8)
    px[:, 0::2] = v & 15
    px[:, 1::2] = v >> 4
    pic = px[16:240, ::-1].T.reshape(256, 14, 16)                       # [line, group, pixel]
    out = np.zeros((256, 160), np.uint8)
    for plane in range(4):
        bits = (pic >> plane) & 1
        w = (bits.astype(np.uint16) << (15 - np.arange(16))).sum(axis=2)   # [line, group]
        out[:, 24 + plane * 2:24 + 14 * 8:8] = w >> 8
        out[:, 25 + plane * 2:24 + 14 * 8:8] = w & 255
    return out.tobytes()


class Lockstep(R.SimLockstep):
    PRG, MEM, LATCH, LATCH_BITS = 'JUNOFRST.PRG', 'jf_mem', 'jf_latch', (0, 4, 5)
    IO = (('io_sys', 'system'), ('io_p1', 'p1'), ('io_p2', 'p2'))
    DSW = (('io_dsw1', 'dsw1'), ('io_dsw2', 'dsw2'))
    AREAS = COMPARED
    BAD = tuple(range(0, 12, 2))
    TRACE = True                # (logic_test.py: the Blitter's registers are emulated, the blits draw through it)

    def __init__(self, *a, **k):
        import sim
        sim0 = sim.Sim
        sim.Sim = lambda *x, **y: sim0(*x, ram_kib=16384, **y)    # (logic_test.py: the Blitter's registers read back)
        try:
            super().__init__(*a, **k)
        finally:
            sim.Sim = sim0

    def compare(self, f):
        super().compare(f)
        import logic_test as L
        mem, m = self.mem, self.m
        if mem.r8(self.sym['jf_bank']) != m.bank:
            raise RuntimeError('frame %d: bank %d, reference %d' % (f, mem.r8(self.sym['jf_bank']), m.bank))
        pic = L.picture(bytes(mem.r_block(self.sym['vram'], 256 * 160)))
        bad = pic != L.expected(m.mem)
        if bad.any():
            ys, xs = np.nonzero(bad)
            raise RuntimeError('frame %d: %d video RAM pixels differ, first (line, column) %s' % (
                f, int(bad.sum()), list(zip(ys[:6].tolist(), xs[:6].tolist()))))

    def cut(self, snap, k):
        m, mem = self.m, self.mem
        ram, o = snap['ram'], 0
        for lo, hi in AREAS:
            blk = bytes(ram[o:o + hi - lo])
            m.mem[lo:hi] = blk
            if lo:
                mem.w_block(self.base + lo, blk)
            else:                                   # (the palette RAM; the video RAM below it as the planar picture)
                mem.w_block(self.base + 0x8000, blk[0x8000:])
            o += hi - lo
        mem.w_block(self.sym['vram'], planar(m.mem))
        m.latch = [int(v) for v in snap['latch']]
        for q, v in enumerate(m.latch):
            mem.w8(self.sym[self.LATCH] + q, v)
        m.bank = int(snap['bank'])
        mem.w8(self.sym['jf_bank'], m.bank)
        m.toggle = 1          # (the snapshot's VBLANK took the IRQ: the port's next frame is one without)


class Game:
    mset = game = 'junofrst'
    tag = 'junofrst_sim'
    shift = -1
    hz = HZ
    wrap = 10 ** 6
    compared = 'palette RAM, RAM, the picture, latch Q0/Q4/Q5, the bank and the sound commands exact'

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
        if SCORE is None:
            return -1
        return R.bcd(m.mem[SCORE:SCORE + 3])

    @staticmethod
    def status(m):
        return dict()

    @staticmethod
    def idle(m):
        q = m.mem[JunoPort.QPTR] << 8 | m.mem[JunoPort.QPTR + 1]
        return (m.cpu.pc in LOOP and m.mem[q] & 0x80 != 0 and m.latch[0] and m.toggle and not m.cpu.cc & 0x10)

    @staticmethod
    def snap(m):
        return dict(ram=R.areas_of(m, AREAS), latch=np.array(m.latch, np.uint8), bank=np.uint8(m.bank),
                    sp=np.int64(m.cpu.s))

    @staticmethod
    def lockstep(p, tag):
        return Lockstep('junofrst', tag, JunoPort(int(p[0, 3]), int(p[0, 4])), Game.feed)


if __name__ == '__main__':
    R.main(Game)
