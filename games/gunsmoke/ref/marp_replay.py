"""A MARP recording through Gun.Smoke: the reference follows it in the recording MAME's schedule, and the translated
program is checked in lock-step from states of the recorded game (cut and compare).

    python ref/marp_replay.py ref [--rec R.zip] [--frames N] [--shift 0] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut <S.npz> [--rec R.zip] [--lockstep 600] [--first i] [--count n]

The recording: engine/marp.py RECORDINGS['gunsmoke'] (assets/roms/marp/gunsmoke/: WolfMAME 0.154, MAMEINP 3.5) unless
--rec names another.  Its five ports are 0.154's driver order (insertion): SYSTEM, P1, P2, DSW1, DSW2 ($F7, $FF).

`ref` (docs/marp.md): `Mame154`, the reference board (tools/machine.py) as MAME 0.154 ran Gun.Smoke: the Z80 at 4 MHz,
its registers as MAME starts them (SP 0, F = Z, IX = IY = $FFFF), the interrupt (RST 38, HOLD_LINE) at the vertical
blank.  MAME's schedule to the attosecond: vertical blank n at n * FP (FP = 10**18 // 60, vertical blank 0 at time 0),
and the CPU's timeslice to it ends at the first instruction end at or past whole cycle n * FP // (10**18 // 4,000,000);
an interrupt is not taken right after EI, not even across a timeslice's end (m_after_ei).  Frame n runs from vertical
blank n (the recording's frame n of inputs; the interrupt held, but for frame 0) to vertical blank n + 1 (--shift 0).
Checked against WolfMAME 0.169 (the same driver but for ROM sets) playing the recording (F030Arcade
scripts/mame_inp_dump.py, its frame hook 120 frames late: -autoboot_delay): its debugger's trace (totalcycles at every
instruction) equal in about the first 300 frames, and RAM $E000-$EFFF equal at every frame end 120-4119; WolfMAME 0.169
reaches the listed score.  Today's driver's schedule (3 MHz, 262 lines: machine.py run_frame) is not the recording's.
It prints the round, lives and score now and then and at the end the score (eight digits at $E608-$E60F, shown with a
trailing 0) against the listed one (marp.listed_score).  With --snaps it keeps a snapshot about every --every frames:
the first frame end from there whose foreground is idle (the scheduler's scan $00B0-$00CE, SP $EF80, $EF86 clear, none
of the eight tasks at $EF80 ready) - RAM, sprite RAM, video RAM, the latches and the sprite buffer.

`cut`: the translated program (run/gunsmoke_sim, Musashi; logic_test.py's build) and the port's reference
(machine.GunSmoke in port mode) boot together; at each snapshot both get its state (their registers stay their own:
the scan reloads every register it uses) and run --lockstep arcade frames with the recording's inputs from there,
compared every frame as logic_test.py compares them (RAM $E000-$FFFF, video RAM, the latches, the bank, the sprite
buffer, every text RAM change flagged).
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
from machine import GunSmoke  # noqa: E402

SET = 'gunsmoke'
SCORE, LIVES, ROUND = 0xE608, 0xE040, 0xE021     # (the score: eight digits, a byte each, and a trailing 0)
TASKS = 0xEF80                      # the scheduler's eight tasks, 8 bytes each: ready when the first is 4 or more
FP = 10 ** 18 // 60          # the frame period (attoseconds, HZ_TO_ATTOSECONDS(60)): vertical blank n at n * FP


class Mame154(GunSmoke):
    """machine.GunSmoke as MAME 0.154 runs Gun.Smoke (the module's description)"""
    CLOCK = 4_000_000

    def __init__(self):
        super().__init__()
        c = self.cpu                    # MAME's Z80 as z80_device::device_start leaves it: SP 0, F = Z, IX = IY = $FFFF
        c.sp, c.f, c.ix, c.iy = 0, 0x40, 0xFFFF, 0xFFFF   # (the interrupt handlers push them unset)

    def step(self):
        c = self.cpu
        if self.pending_irq and not c.ei_delay and c.irq():
            self.pending_irq = False
            self.irq_count += 1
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
            self.pending_irq = True
        self.run_to((self.frame + 1) * FP)
        self.frame += 1


def digits(b):
    return int(''.join('%d' % v for v in b), 10) * 10 if all(v < 10 for v in b) else -1


def inputs(rec):
    return (rec.ports[:, :5] & 0xFF).astype(np.uint8)


def idle(m):
    c = m.cpu
    return (0x00B0 <= c.pc <= 0x00CE and c.sp == 0xEF80 and not m.pending_irq and m.mem[0xEF86] == 0 and
            all(m.mem[TASKS + 8 * i] < 4 for i in range(8)))


def state(m):
    return np.frombuffer(bytes(m.mem[0xD000:0xD803]) + bytes(m.mem[0xE000:0x10000]) + bytes(m.sprites) +
                         bytes([m.control, m.layers, m.bank]), np.uint8)


def run_ref(a):
    rec = marp.load(a.recording)
    p = inputs(rec)
    frames = min(a.frames or rec.frames - max(a.shift, 0), rec.frames - max(a.shift, 0))
    m = Mame154()
    m.inputs[:] = (int(v) for v in p[0, :5])
    best, top_round, snaps, next_snap = 0, 0, [], a.every
    t0 = time.monotonic()
    for f in range(frames):
        g = f + a.shift
        if g >= 0:
            m.inputs[:] = (int(v) for v in p[g, :5])
        m.run_frame()
        s = digits(m.mem[SCORE:SCORE + 8])
        best = max(best, s)
        top_round = max(top_round, m.mem[ROUND])
        if a.snaps and f >= next_snap and idle(m):
            snaps.append((f, state(m)))
            next_snap = f + a.every
            tmp = a.snaps.with_name(a.snaps.stem + '.tmp.npz')
            np.savez_compressed(tmp, frame=np.array([x[0] for x in snaps]), state=np.array([x[1] for x in snaps]))
            tmp.replace(a.snaps)
        if f % a.print_every == 0 or f == frames - 1:
            print(json.dumps(dict(frame=f, round=m.mem[ROUND], lives=m.mem[LIVES], score=s, best=best,
                                  frames_per_s=round(f / max(time.monotonic() - t0, 1e-3)))), flush=True)
    listed = marp.listed_score(a.recording)
    print(json.dumps(dict(recording=Path(a.recording).name, shift=a.shift, frames=frames, of=rec.frames,
                          listed_score=listed, best_score=best, top_round=top_round,
                          followed=best == listed if listed else None, snapshots=len(snaps),
                          seconds=round(time.monotonic() - t0))), flush=True)


class Lockstep:
    """logic_test.py's driver: the sim build and the port's reference, booted together, compared every frame."""

    def __init__(self, tag):
        from machine68k import Register as R
        from sim import Sim, TRAP1
        from paths import ROOT, build_dir
        self.R, self.TRAP1 = R, TRAP1
        run = ROOT / 'run' / tag
        self.s = s = Sim(str(run / 'GUNSMOKE.PRG'), run_dir=run)
        s.mem.set_trace_mode(False)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(build_dir('gunsmoke') / (tag + '.map')).items()}
        self.mem, self.cpu = s.mem, s.cpu
        self.mem.w16(sym['render_frame'], 0x4E75)
        self.wait, self.done, self.bad = sym['sim_wait'], sym['sim_frame_done'], sym['z80_badpc']
        self.a6 = sym['g_block'] + 0x8000
        self.m = m = GunSmoke()
        m.cpu.afmask = 0xC1
        merged = set()
        lines = (build_dir('gunsmoke') / 'code_gunsmoke.s').read_text().splitlines()
        for line, nxt in zip(lines, lines[1:]):
            hit = re.match(r'^Z([0-9A-F]{4,5}):', line)
            if hit and (re.search(r'; push .* \(merged\)', line) or nxt.strip() == '; (inline)'):
                merged.add(int(hit[1], 16))
        self.dead, site = set(), [0]
        step0, write0 = m.cpu.step, m.cpu.wr8

        def ref_step():
            pc = m.cpu.pc
            site[0] = 0x10000 + m.bank * 0x4000 + pc - 0x8000 if 0x8000 <= pc < 0xC000 else pc
            return step0()

        def ref_write(a_, v):
            (self.dead.add if site[0] in merged else self.dead.discard)(a_)
            return write0(a_, v)

        m.cpu.step, m.cpu.wr8 = ref_step, ref_write
        self.last = None
        self.run_to({self.wait})
        m.run_to_idle()
        m.booted = True
        self.compare(-1)
        self.text_flag(-1)
        self.frame = 0

    def addr(self, a):
        return self.a6 + (a if a < 0x8000 else a - 0x10000)

    def run_to(self, targets):
        total = 0
        while total < 400_000_000:
            total += self.cpu.execute(2000).cycles
            pc = self.cpu.r_pc()
            if pc in targets:
                return pc
            if pc in (self.bad, self.bad + 4) or self.s.terminated:
                raise RuntimeError('CPU stopped at %06x, d7=%08x, log=%s' % (
                    pc - self.s.base, self.cpu.r_reg(self.R.D7), self.s.log[-3:]))
            if pc == self.TRAP1:
                self.s.gemdos()
        raise RuntimeError('CPU timeout at %06x' % (self.cpu.r_pc() - self.s.base))

    def resume(self):
        sp = self.cpu.r_reg(self.R.A7)
        self.cpu.w_pc(self.mem.r32(sp))
        self.cpu.w_reg(self.R.A7, sp + 4)

    def compare(self, f):
        m, mem, sym = self.m, self.mem, self.sym
        for lo, hi in ((0xD000, 0xD803), (0xE000, 0x10000)):
            want = bytes(m.mem[lo:hi])
            got = bytes(mem.r_block(self.addr(lo), hi - lo))
            diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and lo + i not in self.dead]
            if diff:
                raise RuntimeError('frame %d: %d RAM differences, pc %04x %s' % (
                    f, len(diff), m.cpu.pc, [(hex(a_), hex(got[a_ - lo]), hex(want[a_ - lo])) for a_ in diff[:12]]))
        for name, a_, want in (('C804', 0xC804, m.control), ('D806', 0xD806, m.layers)):
            if mem.r8(self.addr(a_)) != want:
                raise RuntimeError('frame %d: latch %s %02x, reference %02x' % (f, name, mem.r8(self.addr(a_)), want))
        if mem.r8(sym['g_bank']) != m.bank:
            raise RuntimeError('frame %d: bank %d, reference %d' % (f, mem.r8(sym['g_bank']), m.bank))
        sprites = bytes(b for off in range(0, 4096, 32) for b in m.sprites[off:off + 4])
        if bytes(mem.r_block(sym['sprite_buffer'], 512)) != sprites:
            raise RuntimeError('frame %d: the sprite latch differs' % f)

    def text_flag(self, f):
        mem, sym = self.mem, self.sym
        now = bytes(mem.r_block(self.addr(0xD000), 0x800))
        if self.last is not None and now != self.last and not mem.r8(sym['fg_written']):
            i = next(i for i in range(0x800) if now[i] != self.last[i])
            raise RuntimeError('frame %d: %04x changed without fg_written (a writer missing in gen.py)'
                               % (f, 0xD000 + i))
        self.last = now
        mem.w8(sym['fg_written'], 0)

    def cut(self, st, dsw1, dsw2):
        """both sides get the snapshot's RAM, video RAM, latches and sprite buffer"""
        m, mem, sym = self.m, self.mem, self.sym
        o = 0
        for lo, hi in ((0xD000, 0xD803), (0xE000, 0x10000)):
            blk = bytes(st[o:o + hi - lo])
            m.mem[lo:hi] = blk
            for i, v in enumerate(blk):
                mem.w8(self.addr(lo + i), v)
            o += hi - lo
        m.sprites[:] = bytes(st[o:o + 4096])
        o += 4096
        for k in range(128):
            for j in range(4):
                mem.w8(sym['sprite_buffer'] + 4 * k + j, m.sprites[32 * k + j])
        m.control, m.layers, m.bank = (int(v) for v in st[o:o + 3])
        mem.w8(self.addr(0xC804), m.control)
        mem.w8(self.addr(0xD806), m.layers)
        mem.w8(sym['g_bank'], m.bank)
        mem.w32(sym['g_wdispatch'], mem.r32(sym['gs_dispatch_targets'] + 4 * m.bank))
        mem.w32(sym['g_winbase'], sym['bank_rom'] + 0x8000 + m.bank * 0x4000)
        m.inputs[3], m.inputs[4] = dsw1, dsw2
        mem.w8(self.addr(0xC003), dsw1)
        mem.w8(self.addr(0xC004), dsw2)
        mem.w8(sym['fg_written'], 1)
        self.last = None
        self.dead.clear()

    def step(self, system, p1, p2):
        m, mem = self.m, self.mem
        m.inputs[0], m.inputs[1], m.inputs[2] = system, p1, p2
        for a_, v in ((0xC000, system), (0xC001, p1), (0xC002, p2)):
            mem.w8(self.addr(a_), v)
        mem.w8(self.sym['vbl_pending'], 1)
        m.run_frame_port()
        self.resume()
        self.run_to({self.done})
        self.compare(self.frame)
        self.resume()
        self.run_to({self.wait})
        self.text_flag(self.frame)
        self.frame += 1


def run_cut(a):
    rec = marp.load(a.recording)
    p = inputs(rec)
    z = np.load(a.snaps)
    frames, states = z['frame'], z['state']
    last = len(frames) if a.count is None else min(len(frames), a.first + a.count)
    ls = Lockstep(a.tag)
    t0, done, rounds = time.monotonic(), 0, set()
    for k in range(a.first, last):
        c = int(frames[k])
        ls.cut(states[k], int(p[c, 3]), int(p[c, 4]))
        rounds.add(int(ls.m.mem[ROUND]))
        n = min(a.lockstep, rec.frames - c - 1 - a.shift)
        for j in range(n):
            try:
                ls.step(*(int(v) for v in p[c + 1 + j + a.shift, :3]))
            except RuntimeError as e:
                raise SystemExit('snapshot %d (recording frame %d), frame %d after the cut: %s' % (k, c, j, e))
        done += n
        print(json.dumps(dict(snapshot=k, frame=c, round=int(ls.m.mem[ROUND]), lockstep=n, exact=True)), flush=True)
    print('PASS: %d snapshots (%d-%d, rounds %s), %d frames in lock-step; RAM, video RAM, latches, bank, sprite buffer '
          'exact, every text RAM change flagged (%d s)' % (
              last - a.first, a.first, last - 1, sorted(rounds), done, time.monotonic() - t0))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('ref', help='the reference in MAME 0.154\'s schedule through the recording')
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
    c.add_argument('--tag', default='gunsmoke_sim', help='the build in run/<tag> (build.py --sim)')
    a = ap.parse_args()
    (run_ref if a.cmd == 'ref' else run_cut)(a)


if __name__ == '__main__':
    main()
