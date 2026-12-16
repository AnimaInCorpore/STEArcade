"""A MARP recording through Mario Bros.: the reference runs it in MAME's schedule, and the translated program is checked
in lock-step from states of that game (cut and compare; docs/marp.md).

    python ref/marp_replay.py ref [--rec R.zip] [--frames N] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut <S.npz> [--rec R.zip] [--lockstep 600] [--first i] [--count n]

The recording: engine/marp.py RECORDINGS['mario'] (WolfMAME 0.131, MAMEINP 3.0, the ports in the driver's order: IN0,
IN1, DSW, MONITOR = ports 0-3; DSW $80: 3 lives, 1 coin 1 credit, bonus at 20000, medium).

`ref`: tools/machine.py's board on MAME's Z80 (engine/z80mame.py) in MAME 0.286's schedule, which it follows
instruction for instruction (PC, R and SP equal at the end of each of the first 3,000 frames of this recording,
MAME's Lua): 67,584 cycles a frame (the first 67,583: the reset), the NMI line raised at each frame's start while
the mask (latch bit 4) is set and cleared only by a mask write of 0 (mario_state::vblank_irq, nmi_mask_w: an edge
NMI), and the Z80 DMA's bus request: the CPU stops at the RDY write for 8 DMA clocks a byte + 2 (z80dma.cpp: the
read and the write 4 clocks each, the request and acknowledge; 3,082 cycles for the game's 385 bytes).  Recording
frame n drives reference frame n.  The program reads `ld a,r` for its random numbers ($0E9F), so the instruction count
matters.  It prints the score now and then and at the end the score (P1's six BCD digits at $6820, high byte first,
the millions counted at each wrap) against MARP's listed one.  With --snaps it keeps a snapshot about every --every
frames: the first NMI from there that interrupts the idle loop's head $01CB (SP $6800) - RAM $6000-$77FF, the latch,
the scroll register.

`cut`: tools/logic_test.py's lock-step pair (the translated program on Musashi and the port's reference, NMI at every
third pass of $01CB), as games/dkong/ref/marp_replay.py: at each snapshot both sides get its RAM, latch and scroll and
run --lockstep frames compared at every pass and after every NMI (registers, RAM, scroll, latch).
"""
import importlib.util
from pathlib import Path
import json
import sys
import time

import numpy as np

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('dk_marp_replay', HERE.parents[1] / 'dkong' / 'ref' / 'marp_replay.py')
dk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dk)
sys.path[:] = [p for p in sys.path if Path(p).resolve() != (HERE.parents[1] / 'dkong' / 'tools').resolve()]
sys.path.insert(0, str(HERE.parent / 'tools'))
import marp  # noqa: E402

SCORE, IDLE, STACK = 0x6820, 0x01CB, 0x6800
FIRST_FRAME = 67583                 # MAME's first frame after the reset (the rest: machine.CYCLES_PER_FRAME)


def bcd(b):
    return int('%02x%02x%02x' % (b[0], b[1], b[2]), 10) if all(v >> 4 < 10 and v & 15 < 10 for v in b) else -1


def dma_stall(n):
    """CPU cycles the Z80 DMA holds the bus for n bytes (MAME z80dma.cpp at the CPU's 4 MHz)"""
    return 8 * n + 2


class Game(dk.Game):
    name = mset = 'mario'
    idle, stack_top = IDLE, STACK
    nmi_token = 0xE001                  # tools/gen.py TOKEN
    area = (0x6000, 0x7800)
    boot_inputs = (0, 0, 0)

    @staticmethod
    def machine():
        from machine import Mario
        return Mario()

    @staticmethod
    def lock():
        import logic_test
        return logic_test.Lock()


class MarioBoard:
    """machine.Mario on z80mame in MAME 0.286's schedule (the module's description)"""

    def __init__(self, dsw):
        from z80mame import Z80Mame
        import machine
        self.CPF = machine.CYCLES_PER_FRAME
        self.m = m = machine.Mario(dsw=dsw)
        self.cpu = cpu = Z80Mame(m.rd8, self.wr8, m.io_in, m.io_out)
        m.cpu = cpu
        self.total = self.target = 0
        self.frame = 0

    def wr8(self, a, v):
        m = self.m
        m.wr8(a, v)
        if a == 0x7E84 and not v & 1:
            self.cpu.set_input('nmi', 0)
        if m.dma.stolen:
            self.cpu.icount -= dma_stall(m.dma.transfers[-1][2])
            m.dma.stolen = 0

    def run_frame(self, in0, in1, dsw):
        m, cpu = self.m, self.cpu
        m.in0, m.in1, m.dsw = in0, in1, dsw
        m.frame = self.frame
        if m.nmi_mask:
            cpu.set_input('nmi', 1)
        self.target += self.CPF if self.frame else FIRST_FRAME
        while self.target > self.total:
            self.total += cpu.run(self.target - self.total)
        self.frame += 1


def latches(m):
    return np.array(list(m.latch) + [m.scroll], np.uint8)


def run_ref(a, G=Game):
    rec = marp.load(a.recording)
    p = (rec.ports & 0xFF).astype(np.uint8)
    frames = min(a.frames or rec.frames, rec.frames)
    b = MarioBoard(int(p[0, 2]))
    m, cpu = b.m, b.cpu
    lo, hi = G.area
    millions, last, best = 0, 0, 0
    snaps, next_snap = [], [a.every]
    t0 = time.monotonic()

    def at_nmi():
        cpu.hook = None
        if cpu.PC == 0x66 and cpu.SP == STACK - 2 and m.rd8(cpu.SP) | m.rd8(cpu.SP + 1) << 8 == IDLE:
            snaps.append((b.frame - 1, np.frombuffer(bytes(m.ram), np.uint8).copy(), latches(m)))
            next_snap[0] = b.frame - 1 + a.every
            dk.save_snaps(a.snaps, snaps)

    for f in range(frames):
        cpu.hook = at_nmi if a.snaps and f >= next_snap[0] and m.nmi_mask else None
        b.run_frame(int(p[f, 0]), int(p[f, 1]), int(p[f, 2]))
        cpu.hook = None
        s = bcd(m.ram[SCORE - 0x6000:SCORE - 0x6000 + 3])
        if s >= 0:
            if last >= 900000 and s < 100000:
                millions += 1
            last = s
            best = max(best, millions * 1000000 + s)
        if f % a.print_every == 0 or f == frames - 1:
            print(json.dumps(dict(frame=f, score=millions * 1000000 + max(s, 0), pc='%04X' % cpu.PC,
                                  r='%02X' % ((cpu.R & 0x7F) | (cpu.R2 & 0x80)),
                                  frames_per_s=round(f / max(time.monotonic() - t0, 1e-3)))), flush=True)
    listed = marp.listed_score(a.recording)
    print(json.dumps(dict(recording=Path(a.recording).name, frames=frames, of=rec.frames, listed_score=listed,
                          best_score=best, followed=best == listed if listed else None, snapshots=len(snaps),
                          seconds=round(time.monotonic() - t0))), flush=True)


class Lockstep(dk.Lockstep):
    def cut(self, ram, latch):
        """both sides at the loop head get the snapshot's RAM, latch and scroll register"""
        from logic_test import BLOCK
        L, (lo, hi) = self.L, self.G.area
        L.ref.ram[:] = bytes(ram)
        L.mem.w_block(BLOCK + lo, bytes(ram))
        L.ref.latch = [int(v) for v in latch[:8]]
        L.ref.scroll = int(latch[8])
        for i, v in enumerate(L.ref.latch):
            L.mem.w8(BLOCK + 0x7E80 + i, v)
        L.mem.w8(BLOCK + 0x7D00, L.ref.scroll)


def run_cut(a, G=Game):
    rec = marp.load(a.recording)
    p = (rec.ports & 0xFF).astype(np.uint8)
    with np.load(a.snaps) as f:                 # (read whole and closed: `ref` may still be saving it)
        z = {k: f[k] for k in f.files}
    frames, rams, latches_ = z['frame'], z['ram'], z['latch']
    last = len(frames) if a.count is None else min(len(frames), a.first + a.count)
    ls = Lockstep(G)
    t0, done = time.monotonic(), 0
    dsw = int(p[0, 2])
    for k in range(a.first, last):
        c = int(frames[k])
        ls.cut(rams[k], latches_[k])
        s0 = bcd(ls.L.ref.ram[SCORE - 0x6000:SCORE - 0x6000 + 3])
        n = min(a.lockstep, rec.frames - c - 1)
        try:
            # the snapshot is the NMI of reference frame c (inputs: recording frame c) at the loop head
            ls.nmi((int(p[c, 0]), int(p[c, 1]), dsw), 'snapshot %d cut' % k)
            for j in range(1, n):
                q = p[c + j]
                ls.frame((int(q[0]), int(q[1]), dsw), 'snapshot %d frame %d' % (k, j))
            ls.to_idle('snapshot %d end' % k)
        except RuntimeError as e:
            raise SystemExit('snapshot %d (recording frame %d): %s' % (k, c, e))
        done += n
        print(json.dumps(dict(snapshot=k, frame=c, score=[s0, bcd(ls.L.ref.ram[SCORE - 0x6000:SCORE - 0x6000 + 3])],
                              lockstep=n, exact=True)), flush=True)
    print('PASS: %d snapshots (%d-%d), %d frames in lock-step; registers, RAM, scroll and latch exact at every pass '
          'of $%04X and after every NMI (%d s)' % (last - a.first, a.first, last - 1, done, G.idle,
                                                   time.monotonic() - t0))


if __name__ == '__main__':
    dk.run_ref, dk.run_cut = run_ref, run_cut
    dk.main(Game, __doc__)
