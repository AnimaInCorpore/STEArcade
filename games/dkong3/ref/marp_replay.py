"""A MARP recording through Donkey Kong 3: the reference runs it in MAME's schedule, and the translated program is
checked in lock-step from states of that game (cut and compare; docs/marp.md).

    python ref/marp_replay.py ref [--rec R.zip] [--frames N] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut <S.npz> [--rec R.zip] [--lockstep 600] [--first i] [--count n]

The recording: engine/marp.py RECORDINGS['dkong3'] (WolfMAME 0.223, MAMEINP 3.5: the ports sorted by tag: DSW0, DSW1,
IN0, IN1 = ports 0-3; both DIP banks 0: 1 coin 1 credit, 3 lives, bonus at 30000 / 40000, difficulty 1).

`ref`: tools/machine.py's board on MAME's Z80 (engine/z80mame.py) in MAME 0.286's schedule: 66,000 cycles a frame
(the first 65,999: the reset), the NMI line raised at each frame's start while the mask (7E84 bit 0) is set and
cleared by a mask write of 0 (dkong_state::vblank_irq, nmi_mask_w), and the Z80 DMA (clocked at CLOCK_1H, 3.072 MHz)
holding the bus for 8 DMA clocks a byte + 2: the CPU stops at the RDY write for that time in CPU cycles, rounded up
(4,336 cycles for the game's 416 bytes).  It equals MAME 0.286's PC, R and SP at the end of each of the first 31
frames of this recording (MAME's Lua); later frames differ by an instruction where a frame ends inside the bus
request (MAME's Z80 holds the bus between machine cycles, this model takes the time at the write).  Recording frame n
drives reference frame n.  The program's random numbers read `ld a,r`.  It prints the score now and then and at the
end the score (eight BCD digits at $68EF, high byte first) against MARP's listed one.  With --snaps it keeps a snapshot
about every --every frames: the first NMI from there that interrupts the idle loop's head $0249 (SP $6800) - RAM
$6000-$77FF, the latches, the sound latches.

`cut`: tools/logic_test.py's lock-step pair (the translated program on Musashi and the port's reference, NMI at every
third pass of $0249), as games/dkong/ref/marp_replay.py: at each snapshot both sides get its RAM, latches and sound
latches and run --lockstep frames compared at every pass and after every NMI (registers, RAM, latches, sound latches).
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

SCORE, IDLE, STACK = 0x68EF, 0x0249, 0x6800
FIRST_FRAME = 65999                 # MAME's first frame after the reset (the rest: machine.CYCLES_PER_FRAME)
LATCHES = list(range(0x7E80, 0x7E88)) + [0x7C00, 0x7C80, 0x7D00, 0x7D80]


def bcd(b):
    return int(bytes(b).hex(), 10) if all(v >> 4 < 10 and v & 15 < 10 for v in b) else -1


def dma_stall(n):
    """CPU cycles (4 MHz) the Z80 DMA (3.072 MHz) holds the bus for n bytes: 8 DMA clocks a byte + 2, rounded up"""
    return -((-(8 * n + 2) * 125) // 96)


class Game(dk.Game):
    name = mset = 'dkong3'
    idle, stack_top = IDLE, STACK
    nmi_token = 0xE001                  # tools/gen.py TOKEN
    area = (0x6000, 0x7800)
    boot_inputs = (0, 0, 0, 0)

    @staticmethod
    def lock():
        import logic_test
        return logic_test.Lock()


class DK3Board:
    """machine.DK3 on z80mame in MAME 0.286's schedule (the module's description)"""

    def __init__(self, dsw0, dsw1):
        from z80mame import Z80Mame
        import machine
        self.CPF = machine.CYCLES_PER_FRAME
        self.m = m = machine.DK3(dsw0, dsw1)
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
            del m.dma.transfers[:-1]

    def run_frame(self, in0, in1):
        m, cpu = self.m, self.cpu
        m.in0, m.in1 = in0, in1
        m.frame = self.frame
        if m.nmi_mask:
            cpu.set_input('nmi', 1)
        self.target += self.CPF if self.frame else FIRST_FRAME
        while self.target > self.total:
            self.total += cpu.run(self.target - self.total)
        self.frame += 1


def latches(m):
    return np.array([m.latch[a] for a in range(0x7E80, 0x7E88)] + [m.snd[a] for a in (0x7C00, 0x7C80, 0x7D00)]
                    + [m.sound_cpu_run], np.uint8)


def run_ref(a, G=Game):
    rec = marp.load(a.recording)
    p = (rec.ports & 0xFF).astype(np.uint8)
    frames = min(a.frames or rec.frames, rec.frames)
    b = DK3Board(int(p[0, 0]), int(p[0, 1]))
    m, cpu = b.m, b.cpu
    best = 0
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
        b.run_frame(int(p[f, 2]), int(p[f, 3]))
        cpu.hook = None
        s = bcd(m.ram[SCORE - 0x6000:SCORE - 0x6000 + 4])
        best = max(best, s)
        if f % a.print_every == 0 or f == frames - 1:
            print(json.dumps(dict(frame=f, score=s, pc='%04X' % cpu.PC, r='%02X' % ((cpu.R & 0x7F) | (cpu.R2 & 0x80)),
                                  frames_per_s=round(f / max(time.monotonic() - t0, 1e-3)))), flush=True)
    listed = marp.listed_score(a.recording)
    print(json.dumps(dict(recording=Path(a.recording).name, frames=frames, of=rec.frames, listed_score=listed,
                          best_score=best, followed=best == listed if listed else None, snapshots=len(snaps),
                          seconds=round(time.monotonic() - t0))), flush=True)


class Lockstep(dk.Lockstep):
    def cut(self, ram, latch):
        """both sides at the loop head get the snapshot's RAM, latches and sound latches"""
        from logic_test import BLOCK
        L, (lo, hi) = self.L, self.G.area
        ref = L.ref
        ref.ram[:] = bytes(ram)
        L.mem.w_block(BLOCK + lo, bytes(ram))
        for a, v in zip(LATCHES, (int(x) for x in latch)):
            if a >= 0x7E80:
                ref.latch[a] = v
                L.mem.w8(BLOCK + a, v)
            elif a == 0x7D80:
                ref.sound_cpu_run = v
            else:
                ref.snd[a] = v
                L.mem.w8(BLOCK + a, v)
        ref.gfx_bank = ref.latch[0x7E81] ^ 1
        ref.flip, ref.sprite_bank = ref.latch[0x7E82], ref.latch[0x7E83]
        ref.nmi_mask = ref.latch[0x7E84]
        ref.palette_bank = ref.latch[0x7E86] | ref.latch[0x7E87] << 1


def run_cut(a, G=Game):
    rec = marp.load(a.recording)
    p = (rec.ports & 0xFF).astype(np.uint8)
    with np.load(a.snaps) as f:                 # (read whole and closed: `ref` may still be saving it)
        z = {k: f[k] for k in f.files}
    frames, rams, latches_ = z['frame'], z['ram'], z['latch']
    last = len(frames) if a.count is None else min(len(frames), a.first + a.count)
    ls = Lockstep(G)
    t0, done = time.monotonic(), 0
    d0, d1 = int(p[0, 0]), int(p[0, 1])
    for k in range(a.first, last):
        c = int(frames[k])
        ls.cut(rams[k], latches_[k])
        s0 = bcd(ls.L.ref.ram[SCORE - 0x6000:SCORE - 0x6000 + 4])
        n = min(a.lockstep, rec.frames - c - 1)
        try:
            # the snapshot is the NMI of reference frame c (inputs: recording frame c) at the loop head
            ls.nmi((int(p[c, 2]), int(p[c, 3]), d0, d1), 'snapshot %d cut' % k)
            for j in range(1, n):
                q = p[c + j]
                ls.frame((int(q[2]), int(q[3]), d0, d1), 'snapshot %d frame %d' % (k, j))
            ls.to_idle('snapshot %d end' % k)
        except RuntimeError as e:
            raise SystemExit('snapshot %d (recording frame %d): %s' % (k, c, e))
        done += n
        print(json.dumps(dict(snapshot=k, frame=c, score=[s0, bcd(ls.L.ref.ram[SCORE - 0x6000:SCORE - 0x6000 + 4])],
                              lockstep=n, exact=True)), flush=True)
    print('PASS: %d snapshots (%d-%d), %d frames in lock-step; registers, RAM, latches and sound latches exact at '
          'every pass of $%04X and after every NMI (%d s)' % (last - a.first, a.first, last - 1, done, G.idle,
                                                              time.monotonic() - t0))


if __name__ == '__main__':
    dk.run_ref, dk.run_cut = run_ref, run_cut
    dk.main(Game, __doc__)
