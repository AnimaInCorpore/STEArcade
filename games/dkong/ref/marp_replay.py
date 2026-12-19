"""A MARP recording through Donkey Kong: the reference follows it in the recording MAME's schedule, and the translated
program is checked in lock-step from states of the recorded game (cut and compare; docs/marp.md).

    python ref/marp_replay.py ref [--rec R.zip] [--frames N] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut <S.npz> [--rec R.zip] [--lockstep 600] [--first i] [--count n]

The recording: engine/marp.py RECORDINGS['dkong'] (WolfMAME 0.106, raw: IN0, IN1, IN2, DSW0 = ports 0-3).

`ref`: tools/machine.py's board (memory map, latches) on MAME's Z80 (engine/z80mame.py, cycle exact) in the recording
MAME's schedule: 0.106's 60 Hz frame (3.072 MHz / 60 = 51,200 cycles; MAME 0.286 has 60.606 Hz, 50,688), the frames
on a fixed grid, the NMI pulse at each frame's start while the mask is set, then the frame's cycles; recording frame
n + 1 drives reference frame n.  Both matter: the random byte $6018 adds the idle loop's pass counter $6019 every NMI,
so the passes per frame must be the recording's (0.286's frame leaves the game in the first stage, and so did
engine/z80.py before its (IX+d) T-states were corrected on 2026-12-16; since then it follows to the end as well).  It prints the stage, lives and score now and then and at the end the score (P1's six BCD digits
at $60B2, low byte first, the millions counted at each wrap) against MARP's listed one.  With --snaps it keeps a
snapshot about every --every frames: the first NMI from there that interrupts the idle loop's head $02BD (SP $6C00) -
RAM $6000-$77FF and the latches.

`cut`: tools/logic_test.py's lock-step pair (the translated program on Musashi and the port's reference, NMI at every
third pass of $02BD) boots; at each snapshot both sides, at $02BD, get its RAM and latches (their registers stay
their own, equal from the boot: the loop head reloads what it uses) and take the NMI with the recording's inputs,
then run --lockstep frames compared at every pass of $02BD and after every NMI as logic_test.py compares them
(registers, RAM $6000-$6FFF and $7400-$77FF).  The port's schedule (three passes a frame) leaves the recorded game
within frames (the pass counter is the random seed); the cut checks the translation from states the coverage seeds
may never reach (the late stages, the recorded player's moves).
"""
from pathlib import Path
import argparse
import json
import sys
import time

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
import marp  # noqa: E402


class Game:
    """What the replay needs of a Donkey Kong board game (Junior's file passes its own)."""
    name = 'dkong'
    mset = 'dkong'
    score, lives, stage, level = 0x60B2, 0x6228, 0x6227, 0x6229
    idle, stack_top = 0x02BD, 0x6C00
    area = (0x6000, 0x7800)
    nmi_token = 0x4001
    cycles = 51200                 # WolfMAME 0.106: 60 Hz
    boot_inputs = (0, 0, 0, 0x80)  # logic_test.py's set_inputs at the boot

    @staticmethod
    def machine():
        from machine import DKong
        return DKong()

    @staticmethod
    def lock():
        import logic_test
        return logic_test.Lock()


def bcd(b):
    return int('%02x%02x%02x' % (b[2], b[1], b[0]), 10) if all(v >> 4 < 10 and v & 15 < 10 for v in b) else -1


def latches(m):
    return np.array([m.nmi_mask, m.flip, m.sprite_bank, m.palette_bank, getattr(m, 'gfx_bank', 0)], np.uint8)


def set_latches(m, v):
    m.nmi_mask, m.flip, m.sprite_bank, m.palette_bank = (int(x) for x in v[:4])
    if hasattr(m, 'gfx_bank'):
        m.gfx_bank = int(v[4])


def run_ref(a, G=Game):
    from z80mame import Z80Mame
    rec = marp.load(a.recording)
    p = rec.ports
    frames = min(a.frames or rec.frames - 1, rec.frames - 1)
    m = G.machine()
    m.dsw0 = int(p[1, 3])
    cpu = Z80Mame(m.rd8, m.wr8, lambda port: 0xFF, lambda port, v: None)
    m.cpu = cpu
    lo, hi = G.area
    millions, last, best, top = 0, 0, 0, (0, 0)
    snaps, next_snap = [], [a.every]
    total = target = 0
    t0 = time.monotonic()

    def at_nmi():
        # (the frame's first instruction) the NMI interrupted the loop head with nothing on the foreground's stack
        cpu.hook = None
        if cpu.PC == 0x66 and cpu.SP == G.stack_top - 2 and m.mem[cpu.SP] | m.mem[cpu.SP + 1] << 8 == G.idle:
            snaps.append((m.frame, np.frombuffer(bytes(m.mem[lo:hi]), np.uint8).copy(), latches(m)))
            next_snap[0] = m.frame + a.every
            save_snaps(a.snaps, snaps)                   # (kept as they come: `cut` can start on the first ones)

    for f in range(frames):
        m.in0, m.in1, m.in2 = (int(v) for v in p[f + 1, :3])
        m.dsw0 = int(p[f + 1, 3])
        m.frame = f
        cpu.hook = at_nmi if a.snaps and f >= next_snap[0] and m.nmi_mask else None
        if m.nmi_mask:
            cpu.set_input('nmi', 1)
            cpu.set_input('nmi', 0)
        target += G.cycles
        total += cpu.run(target - total)
        cpu.hook = None
        s = bcd(m.mem[G.score:G.score + 3])
        if s >= 0:
            if last >= 900000 and s < 100000:
                millions += 1
            last = s
            best = max(best, millions * 1000000 + s)
        top = max(top, (m.mem[G.level], m.mem[G.stage]))
        if f % a.print_every == 0 or f == frames - 1:
            print(json.dumps(dict(frame=f, level=m.mem[G.level], stage=m.mem[G.stage], lives=m.mem[G.lives],
                                  score=millions * 1000000 + max(s, 0),
                                  frames_per_s=round(f / max(time.monotonic() - t0, 1e-3)))), flush=True)
    listed = marp.listed_score(a.recording)
    print(json.dumps(dict(recording=Path(a.recording).name, frames=frames, of=rec.frames, listed_score=listed,
                          best_score=best, top_level=int(top[0]), followed=best == listed if listed else None,
                          snapshots=len(snaps), seconds=round(time.monotonic() - t0))), flush=True)


def save_snaps(path, snaps):
    tmp = path.with_name(path.stem + '.tmp.npz')
    np.savez_compressed(tmp, frame=np.array([s[0] for s in snaps]), ram=np.array([s[1] for s in snaps]),
                        latch=np.array([s[2] for s in snaps]))
    try:
        tmp.replace(path)
    except PermissionError:             # (a reader holds it open on Windows: the next save writes them all)
        pass


class Lockstep:
    """logic_test.py's driver as a class: the translated program and the port's reference, NMI at every third pass
    of the loop head, compared at every pass and after every NMI."""

    def __init__(self, G=Game, visits=3):
        from machine68k import Register as R
        self.R, self.G, self.visits = R, G, visits
        self.L = L = G.lock()
        L.set_inputs(*G.boot_inputs)
        self.to_idle('boot')

    def to_idle(self, tag):
        L = self.L
        L.ref_to_idle()
        why = L.run68()
        if why != 'z80_hook':
            raise RuntimeError('%s: 68k stopped: %s d7=%X (the Z80 pc), reference pc %04X' % (
                tag, why, L.cpu.r_reg(self.R.D7) & 0xFFFF, L.ref.cpu.pc))
        if not L.compare(tag):
            raise RuntimeError('%s: lock-step difference (printed above)' % tag)

    def resume(self):
        L = self.L
        L.cpu.w_reg(self.R.A7, L.cpu.r_reg(self.R.A7) + 4)     # the hook pushed its resume label
        L.cpu.w_pc(L.sym['Z%04X_r' % self.G.idle])

    def cut(self, ram, latch):
        """both sides at the loop head get the snapshot's RAM and latches"""
        L, (lo, hi) = self.L, self.G.area
        blk = bytes(ram)
        from logic_test import BLOCK
        L.ref.mem[lo:hi] = blk
        L.mem.w_block(BLOCK + lo, blk)
        set_latches(L.ref, latch)

    def nmi(self, inputs, tag):
        """the NMI on both sides with the frame's inputs (logic_test.py's main loop), from the loop head's hook"""
        L, R = self.L, self.R
        L.cpu.w_reg(R.A7, L.cpu.r_reg(R.A7) + 4)               # the hook pushed its resume label
        L.set_inputs(*inputs)
        cpu = L.ref.cpu
        sp0, pc0 = cpu.sp, cpu.pc
        cpu.nmi()
        n = 0
        while not (cpu.sp == sp0 and cpu.pc == pc0):
            cpu.step()
            n += 1
            if n > 5_000_000:
                raise RuntimeError('%s: the reference NMI did not return' % tag)
        a5 = L.cpu.r_reg(R.A5) - 2
        L.mem.w8(a5, self.G.nmi_token & 0xFF)
        L.mem.w8(a5 + 1, self.G.nmi_token >> 8)
        L.cpu.w_reg(R.A5, a5)
        L.cpu.w_pc(L.sym['Z0066'])
        why = L.run68()
        if why != 'z80_nmi_ret':
            raise RuntimeError('%s: 68k NMI stopped: %s d7=%X (the Z80 pc)' % (tag, why, L.cpu.r_reg(R.D7) & 0xFFFF))
        L.cpu.w_pc(L.sym['Z%04X_r' % self.G.idle])        # the ret token jumps here: nothing pushed on a7
        if not L.compare(tag):
            raise RuntimeError('%s: lock-step difference after the NMI (printed above)' % tag)

    def frame(self, inputs, tag):
        """from the NMI's return: the passes of the loop head to the next NMI (more while the mask is clear, as
        logic_test.py's loop), then the NMI"""
        for v in range(self.visits):
            if v:
                self.resume()
            self.to_idle('%s pass %d' % (tag, v))
        while not self.L.ref.nmi_mask:
            self.resume()
            self.to_idle('%s waiting for the NMI mask' % tag)
        self.nmi(inputs, tag)


def run_cut(a, G=Game):
    rec = marp.load(a.recording)
    p = rec.ports
    with np.load(a.snaps) as f:                 # (read whole and closed: `ref` may still be saving it)
        z = {k: f[k] for k in f.files}
    frames, rams, latches_ = z['frame'], z['ram'], z['latch']
    last = len(frames) if a.count is None else min(len(frames), a.first + a.count)
    ls = Lockstep(G)
    t0, done, levels = time.monotonic(), 0, set()
    dsw = int(p[1, 3])
    for k in range(a.first, last):
        c = int(frames[k])
        ls.cut(rams[k], latches_[k])
        levels.add(int(ls.L.ref.mem[G.level]))
        s0 = bcd(ls.L.ref.mem[G.score:G.score + 3])
        n = min(a.lockstep, rec.frames - c - 2)
        try:
            # the snapshot is the NMI of reference frame c (inputs: recording frame c + 1) at the loop head
            ls.nmi((int(p[c + 1, 0]), int(p[c + 1, 1]), int(p[c + 1, 2]), dsw), 'snapshot %d cut' % k)
            for j in range(1, n):
                q = p[c + 1 + j]
                ls.frame((int(q[0]), int(q[1]), int(q[2]), dsw), 'snapshot %d frame %d' % (k, j))
            ls.to_idle('snapshot %d end' % k)
        except RuntimeError as e:
            raise SystemExit('snapshot %d (recording frame %d): %s' % (k, c, e))
        done += n
        print(json.dumps(dict(snapshot=k, frame=c, level=int(ls.L.ref.mem[G.level]), lives=int(ls.L.ref.mem[G.lives]),
                              score=[s0, bcd(ls.L.ref.mem[G.score:G.score + 3])], lockstep=n, exact=True)), flush=True)
    print('PASS: %d snapshots (%d-%d, levels %s), %d frames in lock-step; registers and RAM exact at every pass of '
          '$%04X and after every NMI (%d s)' % (last - a.first, a.first, last - 1, sorted(levels), done, G.idle,
                                                 time.monotonic() - t0))


def main(G=Game, doc=__doc__):
    ap = argparse.ArgumentParser(description=doc, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('ref', help='the reference in the recording MAME\'s schedule through the recording')
    r.add_argument('--rec', dest='recording', default=str(marp.recording_path(G.mset)))
    r.add_argument('--frames', type=int)
    r.add_argument('--every', type=int, default=3000, help='a snapshot about every n frames')
    r.add_argument('--print-every', type=int, default=6000)
    r.add_argument('--snaps', type=Path, help='keep the snapshots (.npz)')
    c = sub.add_parser('cut', help='the translated program in lock-step from the snapshots')
    c.add_argument('snaps', type=Path)
    c.add_argument('--rec', dest='recording', default=str(marp.recording_path(G.mset)))
    c.add_argument('--lockstep', type=int, default=600, help='frames after each cut')
    c.add_argument('--first', type=int, default=0)
    c.add_argument('--count', type=int)
    a = ap.parse_args()
    (run_ref if a.cmd == 'ref' else run_cut)(a, G)


if __name__ == '__main__':
    main()
