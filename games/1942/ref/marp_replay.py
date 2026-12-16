"""A MARP recording through 1942: the reference follows it in the recording MAME's schedule, and the translated program
is checked in lock-step from states of the recorded game (cut and compare).

    python ref/marp_replay.py ref [--rec R.zip] [--frames N] [--shift 0] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut <S.npz> [--rec R.zip] [--lockstep 600] [--first i] [--count n]

The recording: engine/marp.py RECORDINGS['1942'] (assets/roms/marp/1942/: WolfMAME 0.169, MAMEINP 3.5) unless --rec
names another.  Its five ports are 0.169's driver order (insertion): SYSTEM, P1, P2, DSWA, DSWB ($77, $FF: 0.169's
defaults, two lives).

`ref` (docs/marp.md): `Mame169`, the reference board (tools/machine.py) as MAME 0.169 ran 1942: the Z80 at 4 MHz (12 MHz
/ 3), its registers as MAME starts them (SP 0, F = Z, IX = IY = $FFFF: the interrupt handlers push them unset), the full
flags pushed; the scanline timer's RST 10 at line 240 (the vertical blank) and RST 08 at line 0 (HOLD_LINE: one held
interrupt, a new vector replaces the held one; no line-0 event at time 0).  MAME's schedule to the attosecond: vertical
blank n at n * FP (FP = 10**18 // 60, vertical blank 0 at time 0), line 0 sixteen scan times (FP // 256) after it, and
the CPU's timeslice to a time t ends at the first instruction end at or past whole cycle t // (10**18 // 4,000,000); an
interrupt is not taken right after EI, not even across a timeslice's end (m_after_ei).  Frame n runs from vertical blank
n (the recording's frame n of inputs; RST 10 held, but for frame 0) to vertical blank n + 1 (--shift 0).  Checked
against WolfMAME 0.169 playing the recording (F030Arcade scripts/mame_inp_dump.py, its frame hook 120 frames late:
-autoboot_delay): its debugger's trace (totalcycles at every instruction) equal in about the first 280 frames, and RAM
$E000-$EFFF equal at every frame end 120-4119.  The schedule of today's driver (3 MHz, 262 lines, RST 08 at line 109
from the PROM: machine.py run_frame) leaves the recorded game: the player loses every life in the first 3,000 frames.
It prints the stage, lives and score now and then and at the end the score (eight digits at $E040-$E047) against the
listed one (marp.listed_score).  With --snaps it keeps a snapshot about every --every frames: the first frame end from
there whose foreground is idle (the scheduler's scan $0087-$009A, SP $EFBE, no task slot at $EFC0 ready) - RAM, sprite,
character and background RAM, the latches.

`cut`: the translated program (run/1942_sim, Musashi; logic_test.py's build) and the port's reference
(machine.Machine1942 in port mode) boot together; at each snapshot both get its state (their registers stay their own:
the scan reloads every register it uses) and run --lockstep arcade frames with the recording's inputs from there,
compared every frame as logic_test.py compares them (RAM, sprite, character and background RAM, the scroll, the ROM and
palette banks, every video RAM change flagged).
"""
from pathlib import Path
import argparse
import json
import re
import sys
import time

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
import marp  # noqa: E402
from machine import Machine1942  # noqa: E402

SET = '1942'
SCORE, LIVES, STAGE = 0xE040, 0xE101, 0xE103     # (the score: eight digits, a byte each)
SLOTS = 0xEFC0                      # the scheduler's 16 task slots, 4 bytes each: ready when the first is $20 or more
FP = 10 ** 18 // 60                 # the frame period (attoseconds, HZ_TO_ATTOSECONDS(60)): vertical blank n at n * FP
LINE0 = 16 * (FP // 256)            # line 0: 16 scan times (FP // 256 each) after the vertical blank (line 240)


class Mame169(Machine1942):
    """machine.Machine1942 as MAME 0.169 runs 1942 (the module's description)"""
    CLOCK = 4_000_000

    def __init__(self):
        super().__init__()
        self.cpu.afmask = 0xFF
        c = self.cpu                    # MAME's Z80 as z80_device::device_start leaves it: SP 0, F = Z, IX = IY = $FFFF
        c.sp, c.f, c.ix, c.iy = 0, 0x40, 0xFFFF, 0xFFFF   # (the interrupt handlers push them unset)

    def step(self):
        """MAME's Z80 loop: the held interrupt is checked before each instruction but the one after EI (m_after_ei,
        which a timeslice's end keeps: machine.Machine1942.step drops it at a frame's end)"""
        c = self.cpu
        if self.pending and not c.ei_delay:
            self.take_irq()
        c.ei_delay = False
        c.step()

    def run_to(self, t):
        """the CPU's timeslices to time t (attoseconds): it runs while its whole cycles (MAME's attoseconds per cycle,
        10**18 // clock) fall short of t; the last instruction may overrun"""
        target = t // (10 ** 18 // self.CLOCK)
        while self.cpu.cycles < target:
            self.step()

    def run_frame(self):
        if self.frame:
            self.pending = [0xD7]
        self.run_to(self.frame * FP + LINE0)
        self.pending = [0xCF]
        self.run_to((self.frame + 1) * FP)
        self.frame += 1


def digits(b):
    return int(''.join('%d' % v for v in b), 10) if all(v < 10 for v in b) else -1


def inputs(rec):
    return (rec.ports[:, :5] & 0xFF).astype(np.uint8)


def idle(m):
    c = m.cpu
    return (0x0087 <= c.pc <= 0x009A and c.sp == 0xEFBE and not m.pending and
            all(m.ram[SLOTS - 0xE000 + 4 * i] < 0x20 for i in range(16)))


def state(m):
    return np.frombuffer(bytes(m.ram) + bytes(m.sprram) + bytes(m.fg) + bytes(m.bg) + bytes(m.scroll) +
                         bytes([m.palette_bank, m.bank, m.control, m.latch]), np.uint8)


def run_ref(a):
    rec = marp.load(a.recording)
    p = inputs(rec)
    frames = min(a.frames or rec.frames - max(a.shift, 0), rec.frames - max(a.shift, 0))
    m = Mame169()
    m.dswa, m.dswb = int(p[0, 3]), int(p[0, 4])
    best, top_stage, snaps, next_snap = 0, 0, [], a.every
    t0 = time.monotonic()
    for f in range(frames):
        g = f + a.shift
        if g >= 0:
            m.sys_in, m.p1, m.p2, m.dswa, m.dswb = (int(v) for v in p[g, :5])
        m.run_frame()
        s = digits(m.ram[SCORE - 0xE000:SCORE - 0xE000 + 8])
        best = max(best, s)
        top_stage = max(top_stage, m.ram[STAGE - 0xE000])
        if a.snaps and f >= next_snap and idle(m):
            snaps.append((f, state(m)))
            next_snap = f + a.every
            np.savez_compressed(a.snaps.with_name(a.snaps.stem + '.tmp.npz'), frame=np.array([x[0] for x in snaps]),
                                state=np.array([x[1] for x in snaps]))
            a.snaps.with_name(a.snaps.stem + '.tmp.npz').replace(a.snaps)
        if f % a.print_every == 0 or f == frames - 1:
            print(json.dumps(dict(frame=f, stage=m.ram[STAGE - 0xE000], lives=m.ram[LIVES - 0xE000], score=s, best=best,
                                  frames_per_s=round(f / max(time.monotonic() - t0, 1e-3)))), flush=True)
    listed = marp.listed_score(a.recording)
    print(json.dumps(dict(recording=Path(a.recording).name, shift=a.shift, frames=frames, of=rec.frames,
                          listed_score=listed, best_score=best, top_stage=top_stage,
                          followed=best == listed if listed else None, snapshots=len(snaps),
                          seconds=round(time.monotonic() - t0))), flush=True)


class Lockstep:
    """logic_test.py's driver: the sim build and the port's reference, booted together, compared every frame."""

    def __init__(self, prg, run, mapfile, code):
        from machine68k import Register as R
        from sim import Sim, TRAP1
        import logic_test
        self.R, self.TRAP1, self.lt = R, TRAP1, logic_test
        self.s = s = Sim(str(prg), run_dir=run)
        s.mem.set_trace_mode(False)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(mapfile).items()}
        s.bad = sym['z80_badpc']
        self.mem, self.cpu = s.mem, s.cpu
        self.mem.w16(sym['render_frame'], 0x4E75)
        self.wait, self.done = sym['sim_wait'], sym['sim_frame_done']
        self.block = sym['g_block']
        self.ref = ref = Machine1942()
        lines = code.read_text().splitlines()
        inline = {int(l[1:5], 16) for l, n in zip(lines, lines[1:])
                  if re.match(r'Z[0-9A-F]{4}:', l) and n.strip() == '; (inline)'}
        self.dead, site = set(), [None]
        step0, write0 = ref.cpu.step, ref.cpu.wr8

        def ref_step():
            site[0] = ref.cpu.pc
            return step0()

        def ref_write(a_, v):
            (self.dead.add if site[0] in inline else self.dead.discard)(a_)
            return write0(a_, v)

        ref.cpu.step, ref.cpu.wr8 = ref_step, ref_write
        self.prev = {}
        if self.run_to({self.wait}) != self.wait:
            raise RuntimeError('the 68000 did not reach its idle point in the boot')
        ref.run_to_idle()
        ref.booted = True
        self.compare(-1)
        self.frame = 0

    def z80(self, a):
        return self.block + a - 0x8000

    def run_to(self, pcs):
        pc = self.lt.run_to(self.s, pcs)
        if pc is None:
            raise RuntimeError('the 68000 stopped at %06X (%s), log %s' % (
                self.cpu.r_pc() - self.s.base, self.lt.name_of(self.sym, self.cpu.r_pc()), self.s.log[-3:]))
        return pc

    def resume(self):
        sp = self.cpu.r_reg(self.R.A7)
        self.cpu.w_pc(self.mem.r32(sp))
        self.cpu.w_reg(self.R.A7, sp + 4)

    def compare(self, f):
        ref, mem, sym = self.ref, self.mem, self.sym
        for name, addr, want in self.lt.ref_ranges(ref):
            got = bytes(mem.r_block(self.z80(addr), len(want)))
            d = [i for i in range(len(want)) if got[i] != want[i] and addr + i not in self.dead]
            if d:
                raise RuntimeError('frame %d: %s differs in %d bytes, first %s' % (
                    f, name, len(d), ['%04X got %02X want %02X' % (addr + i, got[i], want[i]) for i in d[:8]]))
        for name, addr, ln in (('fg', 0xD000, 0x800), ('bg', 0xD800, 0x400)):
            now = bytes(mem.r_block(self.z80(addr), ln))
            if self.prev.get(name) is not None and now != self.prev[name] and not mem.r8(sym[name + '_dirty']):
                raise RuntimeError('frame %d: the %s RAM changed without its dirty flag (a store site no coverage '
                                   'run saw)' % (f, name))
            self.prev[name] = now
            mem.w8(sym[name + '_dirty'], 0)
        if mem.r8(self.z80(0xC806)) & 3 != ref.bank:
            raise RuntimeError('frame %d: ROM bank %d, reference %d' % (f, mem.r8(self.z80(0xC806)) & 3, ref.bank))
        if mem.r8(self.z80(0xC805)) & 3 != ref.palette_bank:
            raise RuntimeError('frame %d: palette bank %d, reference %d' % (
                f, mem.r8(self.z80(0xC805)) & 3, ref.palette_bank))

    def cut(self, st, dswa, dswb):
        """both sides get the snapshot's RAM, sprite, character and background RAM, scroll and latches"""
        ref, mem, sym = self.ref, self.mem, self.sym
        o = 0
        for name, addr, n in (('ram', 0xE000, 0x1000), ('sprram', 0xCC00, 0x80), ('fg', 0xD000, 0x800),
                              ('bg', 0xD800, 0x400), ('scroll', 0xC802, 2)):
            blk = bytes(st[o:o + n])
            getattr(ref, name)[:] = blk
            for i, v in enumerate(blk):
                mem.w8(self.z80(addr + i), v)
            o += n
        ref.palette_bank, ref.bank, ref.control, ref.latch = (int(v) for v in st[o:o + 4])
        for addr, v in ((0xC805, ref.palette_bank), (0xC806, ref.bank), (0xC804, ref.control), (0xC800, ref.latch),
                        (0xC003, dswa), (0xC004, dswb)):
            mem.w8(self.z80(addr), v)
        ref.dswa, ref.dswb = dswa, dswb
        mem.w8(sym['g_bank'], ref.bank)
        mem.w32(sym['g_winbase'], sym['g_win'] + 0x8000 + ref.bank * 0x4000)
        mem.w8(sym['fg_dirty'], 1)
        mem.w8(sym['bg_dirty'], 1)
        self.prev = {}
        self.dead.clear()

    def step(self, sys_in, p1, p2):
        ref, mem = self.ref, self.mem
        ref.sys_in, ref.p1, ref.p2 = sys_in, p1, p2
        for addr, v in ((0xC000, sys_in), (0xC001, p1), (0xC002, p2)):
            mem.w8(self.z80(addr), v)
        mem.w8(self.sym['vbl_pending'], 1)
        f = self.frame
        ref.frame = f
        ref.run_frame_port()
        self.resume()
        if self.run_to({self.done, self.wait}) == self.done:
            self.compare(f)
            self.resume()
            self.run_to({self.wait})
        else:
            raise RuntimeError('frame %d: the foreground idled without a frame to draw' % f)
        self.frame += 1


def run_cut(a):
    from paths import ROOT, build_dir
    rec = marp.load(a.recording)
    p = inputs(rec)
    z = np.load(a.snaps)
    frames, states = z['frame'], z['state']
    last = len(frames) if a.count is None else min(len(frames), a.first + a.count)
    run = ROOT / 'run' / a.tag
    ls = Lockstep(run / '1942.PRG', run, build_dir('1942') / (a.tag + '.map'), build_dir('1942') / 'code_1942.s')
    t0, done, stages = time.monotonic(), 0, set()
    for k in range(a.first, last):
        c = int(frames[k])
        ls.cut(states[k], int(p[c, 3]), int(p[c, 4]))
        stages.add(int(ls.ref.ram[STAGE - 0xE000]))
        n = min(a.lockstep, rec.frames - c - 1 - a.shift)
        for j in range(n):
            try:
                ls.step(*(int(v) for v in p[c + 1 + j + a.shift, :3]))
            except RuntimeError as e:
                raise SystemExit('snapshot %d (recording frame %d), frame %d after the cut: %s' % (k, c, j, e))
        done += n
        print(json.dumps(dict(snapshot=k, frame=c, stage=int(ls.ref.ram[STAGE - 0xE000]), lockstep=n, exact=True)),
              flush=True)
    print('PASS: %d snapshots (%d-%d, stages %s), %d frames in lock-step; RAM, sprite, character and background RAM, '
          'scroll, banks exact, every video RAM change flagged (%d s)' % (
              last - a.first, a.first, last - 1, sorted(stages), done, time.monotonic() - t0))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('ref', help='the reference in MAME 0.169\'s schedule through the recording')
    r.add_argument('--rec', dest='recording', default=str(marp.recording_path(SET)))
    r.add_argument('--frames', type=int)
    r.add_argument('--shift', type=int, default=0, help='frame n gets recording frame n + shift')
    r.add_argument('--every', type=int, default=3000, help='a snapshot about every n frames')
    r.add_argument('--print-every', type=int, default=6000)
    r.add_argument('--snaps', type=Path, help='keep the snapshots (.npz)')
    c = sub.add_parser('cut', help='the translated program in lock-step from the snapshots')
    c.add_argument('snaps', type=Path)
    c.add_argument('--rec', dest='recording', default=str(marp.recording_path(SET)))
    c.add_argument('--shift', type=int, default=0, help='as `ref` ran')
    c.add_argument('--lockstep', type=int, default=600, help='frames after each cut')
    c.add_argument('--first', type=int, default=0)
    c.add_argument('--count', type=int)
    c.add_argument('--tag', default='1942_sim', help='the build in run/<tag> (build.py --sim)')
    a = ap.parse_args()
    (run_ref if a.cmd == 'ref' else run_cut)(a)


if __name__ == '__main__':
    main()
