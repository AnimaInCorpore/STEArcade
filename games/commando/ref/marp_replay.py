"""A MARP recording through Commando: the reference follows it in the recording MAME's schedule, and the translated
program is checked in lock-step from states of the recorded game (cut and compare).

    python ref/marp_replay.py ref [--rec R.zip] [--frames N] [--shift 0] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut <S.npz> [--rec R.zip] [--lockstep 600] [--first i] [--count n]

The recording: engine/marp.py RECORDINGS['commando'] (assets/roms/marp/commando/: WolfMAME 0.181, MAMEINP 3.5) unless
--rec names another.  0.181 wrote its ports sorted by tag: DSW1, DSW2, P1, P2, SYSTEM (ORDER makes them SYSTEM, P1, P2,
DSW1, DSW2: $C000-$C004).  The DIP switches are the recording's ($FF, $1F).

`ref` (docs/marp.md): `Mame181`, the reference board (tools/machine.py) as MAME 0.181 ran Commando: the Z80 at 4 MHz
(PHI_MAIN, "too complicated to trace from schematics"), its registers as MAME starts them (SP 0, F = Z, IX = IY = $FFFF:
the interrupt handler pushes IY unset), the full flags pushed; one held RST 10h ($D7) a frame at the vertical blank
(commando_interrupt; the interrupt PROM vtb5.6l "not used", so no RST 08h and none of today's 262-line PROM schedule).
MAME's schedule to the attosecond: vertical blank n at n * FP (FP = 10**18 // 60, vertical blank 0 at time 0), and the
CPU's timeslice to it ends at the first instruction end at or past whole cycle n * FP // (10**18 // 4,000,000); an
interrupt is not taken right after EI, not even across a timeslice's end (m_after_ei).  Frame n runs from vertical blank
n (the recording's frame n of inputs; the interrupt held, but for frame 0) to vertical blank n + 1 (--shift 0).  Checked
against WolfMAME 0.169 (Commando's timing as in 0.181; the ports reordered to 0.169's insertion order) playing the
recording (F030Arcade scripts/mame_inp_dump.py, its frame hook 120 frames late: -autoboot_delay): its debugger's trace
(totalcycles at every instruction) equal in about the first 250 frames, and RAM $E000-$EFFF equal at every frame end
120-4119.  (An earlier schedule in whole lines of a 256-line screen left the recording: a game over at 50,400.)  It
prints the area counter ($EDA9), lives ($EDA0) and score (BCD at $EE91-$EE93, times 10) now and then and at the end the
score against the listed one (marp.listed_score).  With --snaps it keeps a snapshot about every --every frames: the
first frame end from there whose foreground is idle (the loop at $8000-$800C, the queue at ($ED82) empty, no interrupt
held) - RAM $D000-$FFFF, the sprite buffer, scroll and control latches.

`cut`: the translated program (run/commando_sim, Musashi; logic_test.py's build) and the port's reference
(machine.Commando in port mode: RST 08h and RST 10h a tick) boot together; at each snapshot both get its state (their
registers stay their own: the idle loop reloads every register it uses) and run --lockstep arcade frames with the
recording's inputs from there, compared every frame as logic_test.py compares them (RAM $D000-$FFFF, the scroll and
control latches, the sprite buffer, every tile and character RAM change flagged).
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
from machine import Commando  # noqa: E402

SET = 'commando'
SCORE, LIVES, AREA = 0xEE91, 0xEDA0, 0xEDA9     # (the score: three BCD bytes, times 10)
QUEUE = 0xED82                      # the foreground's queue pointer: idle when it points at $FF
ORDER = (4, 2, 3, 0, 1)             # 0.181's sorted ports -> SYSTEM, P1, P2, DSW1, DSW2
FP = 10 ** 18 // 60                 # the frame period (attoseconds, HZ_TO_ATTOSECONDS(60)): vertical blank n at n * FP


class Mame181(Commando):
    """machine.Commando as MAME 0.181 runs Commando (the module's description)"""
    CLOCK = 4_000_000

    def __init__(self):
        super().__init__()
        c = self.cpu                    # MAME's Z80 as z80_device::device_start leaves it: SP 0, F = Z, IX = IY = $FFFF
        c.sp, c.f, c.ix, c.iy = 0, 0x40, 0xFFFF, 0xFFFF   # (the interrupt handlers push them unset)

    def run_to(self, t):
        """the CPU's timeslices to time t (attoseconds): it runs while its whole cycles (MAME's attoseconds per cycle,
        10**18 // clock) fall short of t; the last instruction may overrun"""
        target = t // (10 ** 18 // self.CLOCK)
        while self.cpu.cycles < target:
            self.step()

    def run_frame(self):
        if self.frame:
            self.pending = 0xD7
        self.run_to((self.frame + 1) * FP)
        self.frame += 1


def score(m):
    b = m.mem[SCORE:SCORE + 3]
    return int(bytes(b).hex()) * 10 if all(v >> 4 < 10 and v & 15 < 10 for v in b) else -1


def inputs(rec):
    return (rec.ports[:, :5] & 0xFF).astype(np.uint8)[:, ORDER]


def idle(m):
    c = m.cpu
    return (((c.pc in (0x8000, 0x8001, 0x8004) and c.sp == 0xF000) or (0x8007 <= c.pc <= 0x800C and c.sp == 0xEFFE))
            and m.pending is None and m.mem[m.mem[QUEUE] | m.mem[QUEUE + 1] << 8] == 0xFF)


def state(m):
    return np.frombuffer(bytes(m.mem[0xD000:0x10000]) + bytes(m.sprites) + bytes(m.scroll) +
                         bytes([m.control, m.latch]), np.uint8)


def run_ref(a):
    rec = marp.load(a.recording)
    p = inputs(rec)
    frames = min(a.frames or rec.frames - max(a.shift, 0), rec.frames - max(a.shift, 0))
    m = Mame181()
    m.inputs[:] = (int(v) for v in p[0])
    best, top_area, snaps, next_snap = 0, 0, [], a.every
    t0 = time.monotonic()
    for f in range(frames):
        g = f + a.shift
        if g >= 0:
            m.inputs[:] = (int(v) for v in p[g])
        m.run_frame()
        s = score(m)
        best = max(best, s)
        top_area = max(top_area, m.mem[AREA])
        if a.snaps and f >= next_snap and idle(m):
            snaps.append((f, state(m)))
            next_snap = f + a.every
            np.savez_compressed(a.snaps.with_name(a.snaps.stem + '.tmp.npz'), frame=np.array([x[0] for x in snaps]),
                                state=np.array([x[1] for x in snaps]))
            a.snaps.with_name(a.snaps.stem + '.tmp.npz').replace(a.snaps)
        if f % a.print_every == 0 or f == frames - 1:
            print(json.dumps(dict(frame=f, area=m.mem[AREA], lives=m.mem[LIVES], score=s, best=best,
                                  frames_per_s=round(f / max(time.monotonic() - t0, 1e-3)))), flush=True)
    listed = marp.listed_score(a.recording)
    print(json.dumps(dict(recording=Path(a.recording).name, shift=a.shift, frames=frames, of=rec.frames,
                          listed_score=listed, best_score=best, top_area=top_area,
                          followed=best == listed if listed else None, snapshots=len(snaps),
                          seconds=round(time.monotonic() - t0))), flush=True)


class Lockstep:
    """logic_test.py's driver: the sim build and the port's reference, booted together, compared every frame."""

    def __init__(self, prg, run, mapfile, code):
        from machine68k import Register as R
        from sim import Sim, TRAP1
        self.R, self.TRAP1 = R, TRAP1
        self.s = s = Sim(str(prg), run_dir=run)
        s.mem.set_trace_mode(False)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(mapfile).items()}
        self.mem, self.cpu = s.mem, s.cpu
        self.mem.w16(sym['render_frame'], 0x4E75)
        self.wait, self.done, self.bad = sym['sim_wait'], sym['sim_frame_done'], sym['z80_badpc']
        self.block = sym['g_block']
        self.ref = ref = Commando()
        ref.cpu.afmask = 0xC1                         # (push / pop af: the translation keeps S Z C)
        lines = code.read_text().splitlines()
        inline = {int(l[1:5], 16) for l, n in zip(lines, lines[1:]) if l.startswith('Z') and n.strip() == '; (inline)'}
        self.dead, site = set(), [None]
        step0, write0 = ref.cpu.step, ref.wr8

        def ref_step():
            site[0] = ref.cpu.pc
            try:
                return step0()
            finally:
                site[0] = None

        def ref_write(a_, v):
            (self.dead.add if site[0] in inline else self.dead.discard)(a_)
            return write0(a_, v)

        ref.cpu.step, ref.wr8, ref.cpu.wr8 = ref_step, ref_write, ref_write
        self.rowmark = sym['fg_marks'] + 0x680
        self.last = {}
        self.run_to({self.wait})
        ref.run_to_idle()
        ref.booted = True
        self.compare(-1)
        self.hooks(-1)
        self.frame = 0

    def z80(self, a):
        return self.block + a - 0x8000

    def run_to(self, targets):
        cpu, total = self.cpu, 0
        while total < 100_000_000:
            total += cpu.execute(2000).cycles
            pc = cpu.r_pc()
            if pc in targets:
                return pc
            if pc in (self.bad, self.bad + 4) or self.s.terminated:
                raise RuntimeError('the 68000 stopped at %06x, d7=%08x, log %s' % (
                    pc - self.s.base, cpu.r_reg(self.R.D7), self.s.log[-3:]))
            if pc == self.TRAP1:
                self.s.gemdos()
        raise RuntimeError('the 68000 timed out at %06x' % (cpu.r_pc() - self.s.base))

    def resume(self):
        sp = self.cpu.r_reg(self.R.A7)
        self.cpu.w_pc(self.mem.r32(sp))
        self.cpu.w_reg(self.R.A7, sp + 4)

    def compare(self, f):
        ref, mem = self.ref, self.mem
        want = bytes(ref.mem[0xD000:])
        got = bytes(mem.r_block(self.z80(0xD000), len(want)))
        d = [i for i in range(len(want)) if want[i] != got[i] and 0xD000 + i not in self.dead]
        if d:
            raise RuntimeError('frame %d: %d RAM differences, first %s' % (
                f, len(d), ['%04X got %02X want %02X' % (0xD000 + i, got[i], want[i]) for i in d[:8]]))
        for a_, v in list(zip(range(0xC808, 0xC80C), ref.scroll)) + [(0xC804, ref.control)]:
            if mem.r8(self.z80(a_)) != v:
                raise RuntimeError('frame %d: latch %04X %02X, reference %02X' % (f, a_, mem.r8(self.z80(a_)), v))
        if bytes(mem.r_block(self.sym['sprite_buffer'], 384)) != ref.sprites:
            raise RuntimeError('frame %d: the sprite buffer differs' % f)

    def hooks(self, f):
        mem, sym = self.mem, self.sym
        for flag, a_, size in (('bg_written', 0xD800, 0x800), ('fg_written', 0xD000, 0x800)):
            now = bytes(mem.r_block(self.z80(a_), size))
            if self.last.get(flag) is not None and now != self.last[flag] and not mem.r8(sym[flag]):
                marks = bytes(mem.r_block(self.rowmark, 64)) if flag == 'fg_written' else bytes(64)
                bad = [i for i in range(size) if now[i] != self.last[flag][i] and not marks[i >> 5]]
                if bad:
                    raise RuntimeError('frame %d: %04X changed without %s or its row mark' % (f, a_ + bad[0], flag))
            self.last[flag] = now
            mem.w8(sym[flag], 0)
            if flag == 'fg_written':
                mem.w_block(self.rowmark, bytes(64))

    def cut(self, st, dsw1, dsw2):
        """both sides get the snapshot's RAM, sprite buffer and latches"""
        ref, mem, sym = self.ref, self.mem, self.sym
        ram, spr = bytes(st[:0x3000]), bytes(st[0x3000:0x3180])
        scroll, (control, latch) = bytes(st[0x3180:0x3184]), (int(v) for v in st[0x3184:0x3186])
        ref.mem[0xD000:0x10000] = ram
        mem.w_block(self.z80(0xD000), ram)
        ref.sprites[:] = spr
        mem.w_block(sym['sprite_buffer'], spr)
        ref.scroll[:] = scroll
        ref.control, ref.latch = control, latch
        for a_, v in list(zip(range(0xC808, 0xC80C), scroll)) + [(0xC804, control), (0xC800, latch),
                                                                    (0xC003, dsw1), (0xC004, dsw2)]:
            mem.w8(self.z80(a_), v)
        ref.inputs[3:5] = [dsw1, dsw2]
        mem.w8(sym['bg_written'], 1)
        mem.w8(sym['fg_written'], 1)
        self.last = {}
        self.dead.clear()

    def step(self, sys_in, p1, p2):
        ref, mem = self.ref, self.mem
        ref.inputs[:3] = [sys_in, p1, p2]
        for a_, v in zip(range(0xC000, 0xC003), (sys_in, p1, p2)):
            mem.w8(self.z80(a_), v)
        mem.w8(self.sym['vbl_pending'], 1)
        f = self.frame
        ref.run_frame_port()
        self.resume()
        self.run_to({self.done})
        self.compare(f)
        self.resume()
        self.run_to({self.wait})
        self.hooks(f)
        self.frame += 1


def run_cut(a):
    from paths import ROOT, build_dir
    rec = marp.load(a.recording)
    p = inputs(rec)
    z = np.load(a.snaps)
    frames, states = z['frame'], z['state']
    last = len(frames) if a.count is None else min(len(frames), a.first + a.count)
    run = ROOT / 'run' / a.tag
    ls = Lockstep(run / 'COMMANDO.PRG', run, build_dir('commando') / (a.tag + '.map'),
                  build_dir('commando') / 'code_commando.s')
    t0, done, areas = time.monotonic(), 0, set()
    for k in range(a.first, last):
        c = int(frames[k])
        ls.cut(states[k], int(p[c, 3]), int(p[c, 4]))
        areas.add(int(ls.ref.mem[AREA]))
        n = min(a.lockstep, rec.frames - c - 1 - a.shift)
        for j in range(n):
            try:
                ls.step(*(int(v) for v in p[c + 1 + j + a.shift, :3]))
            except RuntimeError as e:
                raise SystemExit('snapshot %d (recording frame %d), frame %d after the cut: %s' % (k, c, j, e))
        done += n
        print(json.dumps(dict(snapshot=k, frame=c, area=int(ls.ref.mem[AREA]), lockstep=n, exact=True)), flush=True)
    print('PASS: %d snapshots (%d-%d, area counter %d-%d), %d frames in lock-step; RAM, latches, sprite buffer exact, '
          'every tile and character RAM change flagged (%d s)' % (
              last - a.first, a.first, last - 1, min(areas), max(areas), done, time.monotonic() - t0))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('ref', help='the reference in MAME 0.181\'s schedule through the recording')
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
    c.add_argument('--tag', default='commando_sim', help='the build in run/<tag> (build.py --sim)')
    a = ap.parse_args()
    (run_ref if a.cmd == 'ref' else run_cut)(a)


if __name__ == '__main__':
    main()
