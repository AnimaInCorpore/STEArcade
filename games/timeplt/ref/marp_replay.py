"""A MARP recording through Time Pilot: the reference follows it in MAME's schedule, and the translated program is
checked in lock-step from states of the recorded game (cut and compare).

    python ref/marp_replay.py ref [--rec R.zip] [--frames N] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut <S.npz> [--rec R.zip] [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['timeplt'] (assets/roms/marp/timeplt/) unless --rec names another.

`ref` (docs/marp.md): machine.Timeplt.run_frame with the recording's ports (engine/marp.py; IN0, IN1, IN2, DSW0,
DSW1 = ports 0-4; recording frame n + 1 drives reference frame n).  It prints the stage, lives and score now and then
and at the end the score (P1's six BCD digits at $AD33, low byte first, the millions counted at each wrap) against the
listed one (MARP's: marp.listed_score).  With --snaps it keeps a snapshot about every --every frames: the first frame
from there whose VBLANK finds the foreground idle (the NMI's return address in the task loop $0B90-$0B9D, the queue
empty) - RAM $A000-$AFFF, the sprite RAMs and the latch.

`cut`: the translated program (run/<tag>, Musashi; logic_test.py's build) and the port's reference
(machine.TimepltPort) boot together; at each snapshot both get its RAM, sprite RAMs and latch (their registers stay
their own, equal from the boot: the task loop holds nothing in them) and the same `ld a,r` state, and run --lockstep
arcade frames with the recording's inputs from there, compared every frame as logic_test.py compares them (RAM,
sprite RAMs, latch Q0, the sound commands, the reused clouds, every changed video RAM cell listed).  The port's own
schedule (tasks in zero time, `ld a,r` its shift register) leaves the recorded game after a few frames; the cut
checks the translation from states the coverage seeds may never reach (late stages, the recorded player's moves).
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
from machine import Timeplt, TimepltPort  # noqa: E402

SCORE, LIVES, STAGE = 0xAD33, 0xAD10, 0xAD11
LOOP = range(0x0B90, 0x0B9E)
AREAS = ((0xA000, 0xB000), (0xB000, 0xB100), (0xB400, 0xB500))


def bcd(b):
    return int('%02x%02x%02x' % (b[2], b[1], b[0]), 10) if all(v >> 4 < 10 and v & 15 < 10 for v in b) else -1


def inputs(rec):
    p = (rec.ports[:, :5] & 0xFF).astype(np.uint8)
    return p


def idle_at_vblank(m):
    """the NMI was just taken with the foreground in its task loop and the queue empty"""
    if not m.latch[0]:
        return False
    sp = m.cpu.sp
    ret = m.mem[sp] | m.mem[(sp + 1) & 0xFFFF] << 8
    return ret in LOOP and m.mem[0xAC00 | m.mem[0xA9B3]] & 0x80 != 0


def run_ref(a):
    rec = marp.load(a.recording)
    p = inputs(rec)
    frames = min(a.frames or rec.frames - 1, rec.frames - 1)
    m = Timeplt(int(p[1, 3]), int(p[1, 4]))
    millions, last, best, top_stage = 0, 0, 0, 0
    snaps, next_snap = [], a.every
    t0 = time.monotonic()
    for f in range(frames):
        m.system, m.p1, m.p2 = (int(v) for v in p[f + 1, :3])
        m.dsw0, m.dsw1 = int(p[f + 1, 3]), int(p[f + 1, 4])
        m.frame = f
        m.run_frame()
        s = bcd(m.mem[SCORE:SCORE + 3])
        if s >= 0:
            if last >= 900000 and s < 100000:
                millions += 1
            last = s
            best = max(best, millions * 1000000 + s)
        top_stage = max(top_stage, m.mem[STAGE])
        if a.snaps and f >= next_snap and idle_at_vblank(m):
            snaps.append((f, np.concatenate([np.frombuffer(bytes(m.mem[lo:hi]), np.uint8) for lo, hi in AREAS]),
                          np.array(m.latch, np.uint8), m.cpu.sp))
            next_snap = f + a.every
            save_snaps(a.snaps, snaps)                   # (kept as they come: `cut` can start on the first ones)
        if f % a.print_every == 0 or f == frames - 1:
            print(json.dumps(dict(frame=f, stage=m.mem[STAGE], lives=m.mem[LIVES], score=millions * 1000000 + max(s, 0),
                                  frames_per_s=round(f / max(time.monotonic() - t0, 1e-3)))), flush=True)
    listed = marp.listed_score(a.recording)
    print(json.dumps(dict(recording=Path(a.recording).name, frames=frames, of=rec.frames, listed_score=listed,
                          best_score=best, top_stage=top_stage, followed=best == listed if listed else None,
                          snapshots=len(snaps), seconds=round(time.monotonic() - t0))), flush=True)


def save_snaps(path, snaps):
    tmp = path.with_name(path.stem + '.tmp.npz')
    np.savez_compressed(tmp, frame=np.array([s[0] for s in snaps]), ram=np.array([s[1] for s in snaps]),
                        latch=np.array([s[2] for s in snaps]), sp=np.array([s[3] for s in snaps]))
    tmp.replace(path)


class Lockstep:
    """logic_test.py's driver: the sim build and the port's reference, booted together, compared every frame."""

    def __init__(self, tag, dsw0, dsw1):
        from machine68k import Register as R
        from sim import Sim, TRAP1
        from paths import ROOT, build_dir
        self.R, self.TRAP1 = R, TRAP1
        build = build_dir('timeplt')
        run = ROOT / 'run' / tag
        self.s = s = Sim(str(run / 'TIMEPLT.PRG'), run_dir=run)
        s.mem.set_trace_mode(False)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(build / (tag + '.map')).items()}
        self.mem, self.cpu = s.mem, s.cpu
        self.mem.w16(sym['render_frame'], 0x4e75)
        self.wait, self.done = sym['sim_wait'], sym['sim_frame_done']
        self.bad = {sym['z80_badpc'], sym['z80_badpc'] + 4}
        self.a6 = sym['g_block'] + 0x8000
        self.m = m = TimepltPort(dsw0, dsw1)
        m.cpu.afmask = 0xc1
        for a_, v in ((0x7F00, 0xFF), (0x7F01, dsw1), (0x7F02, 0xFF), (0x7F03, 0xFF), (0x7F04, 0xFF), (0x7F05, dsw0)):
            self.mem.w8(self.addr(a_), v)
        merged = set()
        for line in (build / 'code_main.s').read_text().splitlines():
            hit = re.match(r'^Z([0-9A-F]{4}):\t\t; push .* \(merged\)', line)
            if hit:
                merged.add(int(hit[1], 16))
        self.dead, site = set(), [0]
        step0, write0 = m.cpu.step, m.cpu.wr8

        def ref_step():
            site[0] = m.cpu.pc
            return step0()

        def ref_write(a_, v):
            (self.dead.add if site[0] in merged else self.dead.discard)(a_)
            return write0(a_, v)

        m.cpu.step, m.cpu.wr8 = ref_step, ref_write
        self.snd, self.last, self.frame = 0, None, 0
        self.run_to({self.wait})
        m.frame = -1
        m.run_to_idle()
        m.booted = True
        self.compare(-1, clouds=False)
        self.rows(-1)

    def addr(self, a):
        return self.a6 + (a if a < 0x8000 else a - 0x10000)

    def run_to(self, targets):
        total = 0
        while total < 400_000_000:
            total += self.cpu.execute(2000).cycles
            pc = self.cpu.r_pc()
            if pc in targets:
                return pc
            if pc in self.bad or self.s.terminated:
                raise RuntimeError('CPU stopped at %06x, d7=%08x, log=%s' % (
                    pc - self.s.base, self.cpu.r_reg(self.R.D7), self.s.log[-3:]))
            if pc == self.TRAP1:
                self.s.gemdos()
        raise RuntimeError('CPU timeout at %06x' % (self.cpu.r_pc() - self.s.base))

    def resume(self):
        sp = self.cpu.r_reg(self.R.A7)
        self.cpu.w_pc(self.mem.r32(sp))
        self.cpu.w_reg(self.R.A7, sp + 4)

    def compare(self, f, clouds=True):
        m, mem, sym = self.m, self.mem, self.sym
        sp = m.cpu.sp
        for lo, hi in AREAS:
            want = bytes(m.mem[lo:hi])
            got = bytes(mem.r_block(self.addr(lo), hi - lo))
            diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and lo + i not in self.dead and
                    not (sp - 64 <= lo + i < sp)]
            if diff:
                raise RuntimeError('frame %d: %d RAM differences, ref pc %04x %s' % (
                    f, len(diff), m.cpu.pc, [(hex(a_), hex(got[a_ - lo]), hex(want[a_ - lo])) for a_ in diff[:12]]))
        if (mem.r8(self.addr(0xC300)) & 1) != m.latch[0]:
            raise RuntimeError('frame %d: latch Q0 %d, reference %d' % (f, mem.r8(self.addr(0xC300)) & 1, m.latch[0]))
        head = mem.r8(sym['snd_head'])
        got = [mem.r8(sym['snd_ring'] + ((self.snd + i) & 255)) for i in range((head - self.snd) & 255)]
        want = [v for fr, v in m.sound_log if fr == f]
        if got != want:
            raise RuntimeError('frame %d: sound commands %s, reference %s' % (f, got, want))
        self.snd = head
        if clouds:
            n = mem.r16(sym['cloud_n'])
            got = [tuple(mem.r_block(sym['cloud_list'] + 6 * i, 6)) for i in range(n)]
            got = [(g[1],) + g[2:] for g in got]
            if got != [tuple(e) for e in m.extra]:
                raise RuntimeError('frame %d: reused clouds %s, reference %s' % (f, got, m.extra))

    def rows(self, f):
        mem, sym = self.mem, self.sym
        now = bytes(mem.r_block(self.addr(0xA000), 0x800))
        marks = bytes(mem.r_block(sym['cell_dirty'], 1024))
        listed = sorted(mem.r16(sym['cell_list'] + 2 * k)
                        for k in range((mem.r32(sym['cell_ptr']) - sym['cell_list']) // 2))
        if listed != sorted(i for i in range(1024) if marks[i]):
            raise RuntimeError('frame %d: cell_list and cell_dirty disagree' % f)
        if self.last is not None and not mem.r8(sym['tiles_all']):
            for i in range(0x800):
                if now[i] != self.last[i] and not marks[i & 0x3ff]:
                    raise RuntimeError('frame %d: %04x changed, its cell not listed (a writer missing in gen.py)' % (
                        f, 0xA000 + i))
        self.last = now
        for i in range(1024):
            mem.w8(sym['cell_dirty'] + i, 0)
        mem.w32(sym['cell_ptr'], sym['cell_list'])
        mem.w8(sym['tiles_all'], 0)

    def cut(self, ram, latch, rnd):
        """both sides get the snapshot's RAM, sprite RAMs, latch and `ld a,r` state"""
        m, mem = self.m, self.mem
        o = 0
        for lo, hi in AREAS:
            blk = bytes(ram[o:o + hi - lo])
            m.mem[lo:hi] = blk
            for i, v in enumerate(blk):
                mem.w8(self.addr(lo + i), v)
            o += hi - lo
        m.latch = [int(v) for v in latch]
        for q, v in enumerate(m.latch):
            mem.w8(self.addr(0xC300 + 2 * q), v)
            mem.w8(self.addr(0xC301 + 2 * q), v)
        m.nmi_line = False
        m.rnd_state = rnd
        mem.w16(self.sym['rnd_state'], rnd)
        mem.w8(self.sym['tiles_all'], 1)
        self.last = None

    def step(self, system, p1, p2):
        m, mem = self.m, self.mem
        m.system, m.p1, m.p2 = system, p1, p2
        for a_, v in zip((0x7F02, 0x7F03, 0x7F04), (system, p1, p2)):
            mem.w8(self.addr(a_), v)
        mem.w8(self.sym['vbl_pending'], 1)
        f = self.frame
        m.frame = f
        m.run_frame_port()
        self.resume()
        if self.run_to({self.done, self.sym['sim_render_start']}) != self.done:
            self.resume()
            self.run_to({self.done})
        self.compare(f)
        self.resume()
        self.run_to({self.wait})
        self.rows(f)
        self.frame += 1
        return len(m.extra)


def run_cut(a):
    rec = marp.load(a.recording)
    p = inputs(rec)
    z = np.load(a.snaps)
    frames, rams, latches, sps = z['frame'], z['ram'], z['latch'], z['sp']
    last = len(frames) if a.count is None else min(len(frames), a.first + a.count)
    ls = Lockstep(a.tag, int(p[1, 3]), int(p[1, 4]))
    t0, done, clouds, stages = time.monotonic(), 0, 0, set()
    for k in range(a.first, last):
        c = int(frames[k])
        # the port's reference at its idle has the SP the board's foreground had before the NMI's push
        if ls.m.cpu.sp != (int(sps[k]) + 2) & 0xFFFF:
            raise SystemExit('snapshot %d (frame %d): the board idles with SP %04x, the port %04x' % (
                k, c, int(sps[k]) + 2, ls.m.cpu.sp))
        ls.cut(rams[k], latches[k], (0xACE1 ^ (k * 0x9E37)) & 0xFFFF or 1)
        stages.add(ls.m.mem[STAGE])
        n = min(a.lockstep, rec.frames - c - 2)
        for j in range(n):
            try:
                clouds += ls.step(*(int(v) for v in p[c + 2 + j, :3]))
            except RuntimeError as e:
                raise SystemExit('snapshot %d (recording frame %d), frame %d after the cut: %s' % (k, c, j, e))
        done += n
        print(json.dumps(dict(snapshot=k, frame=c, stage=int(ls.m.mem[STAGE]), lockstep=n, exact=True)), flush=True)
    print('PASS: %d snapshots (%d-%d, stages %s), %d frames in lock-step, %d reused clouds; RAM, sprite RAM, latch, '
          'sound commands exact, every video RAM change marked (%d s)' % (
              last - a.first, a.first, last - 1, sorted(stages), done, clouds, time.monotonic() - t0))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('ref', help='the reference in MAME\'s schedule through the recording')
    r.add_argument('--rec', dest='recording', default=str(marp.recording_path('timeplt')))
    r.add_argument('--frames', type=int)
    r.add_argument('--every', type=int, default=3000, help='a snapshot about every n frames')
    r.add_argument('--print-every', type=int, default=6000)
    r.add_argument('--snaps', type=Path, help='keep the snapshots (.npz)')
    c = sub.add_parser('cut', help='the translated program in lock-step from the snapshots')
    c.add_argument('snaps', type=Path)
    c.add_argument('--rec', dest='recording', default=str(marp.recording_path('timeplt')))
    c.add_argument('--lockstep', type=int, default=600, help='frames after each cut')
    c.add_argument('--first', type=int, default=0)
    c.add_argument('--count', type=int)
    c.add_argument('--tag', default='timeplt_sim', help='the build in run/<tag> (build.py --sim --tag)')
    a = ap.parse_args()
    (run_ref if a.cmd == 'ref' else run_cut)(a)


if __name__ == '__main__':
    main()
