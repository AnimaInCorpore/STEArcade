"""The ports' MARP replays (docs/marp.md), the shared part: the reference through a recording with snapshots at idle
frames, the score and its wraps, and cut and compare (each snapshot into the port's schedule reference and the
translated sim build, then lock-step with the recording's inputs).  Time Pilot's games/timeplt/ref/marp_replay.py is
the model; a port's ref/marp_replay.py gives a `Game` and calls main(Game):

    python ref/marp_replay.py ref [--rec R.zip] [--frames N] [--every 3000] [--snaps S.npz] [--shift k] [--hz HZ]
    python ref/marp_replay.py cut <S.npz> [--rec R.zip] [--lockstep 600] [--first i] [--count n] [--tag T]

Game (its methods take the board `m`):
    mset, game, tag            the MARP set, the port's directory, the sim build (run/<tag>)
    shift                      recording frame f + shift drives reference frame f (--shift overrides it)
    hz                         the recording MAME's main CPU clock where it is not MAME 0.286's (--hz overrides it)
    board(p, hz)               the MAME-schedule reference, the DIP switches from the recording's first row
    feed(m, row)               one frame's ports (p's row) into the board
    score(m) -> int            the shown score (-1 while it is not all BCD); wrap: its counter's modulus
    status(m) -> dict          for the progress lines (stage, lives, ...)
    idle(m)                    the foreground idles at this VBLANK: a snapshot may be cut here
    snap(m) -> dict            numpy arrays: the RAM areas, the latch, the stack pointer, ...
    lockstep(p, tag)           an object with .m (the port's reference), check(snap) (None or why the cut does not
                               fit), cut(snap, k) and step(row) (raises RuntimeError at a difference)
    inputs(rec) -> p           the recording's ports as the board's (uint8 [frames, n]); default: the first 5 ports
"""
from pathlib import Path
import argparse
import json
import sys
import time

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import marp  # noqa: E402


def bcd(bs):
    """the BCD bytes (most significant first) as a number, -1 when a nibble is not a digit"""
    v = 0
    for b in bs:
        if b >> 4 > 9 or b & 15 > 9:
            return -1
        v = v * 100 + (b >> 4) * 10 + (b & 15)
    return v


class Wraps:
    """the shown score with its counter's wraps counted (a fall from the top tenth to the bottom tenth)"""

    def __init__(self, wrap):
        self.wrap, self.n, self.last, self.best = wrap, 0, 0, 0
        self.started = False                     # (counted from the first 0: a RAM test's pattern is no score)

    def update(self, s):
        self.started = self.started or s == 0
        if s < 0 or not self.started:
            return
        if self.last >= self.wrap * 9 // 10 and s < self.wrap // 10:
            self.n += 1
        self.last = s
        self.best = max(self.best, self.n * self.wrap + s)

    @property
    def now(self):
        return self.n * self.wrap + self.last


def save_snaps(path, snaps):
    tmp = path.with_name(path.stem + '.tmp.npz')
    keys = snaps[0].keys()
    np.savez_compressed(tmp, **{k: np.array([s[k] for s in snaps]) for k in keys})
    for _ in range(120):
        try:
            tmp.replace(path)
            return
        except PermissionError:                 # (Windows: a reader has it open; Juno First's reference stopped here)
            time.sleep(0.5)
    tmp.replace(path)


def load_snaps(path):
    with np.load(path) as z:                    # (closed at once: the reference replaces the file as it runs)
        d = {k: z[k] for k in z.files}
    return [{k: d[k][i] for k in d} for i in range(len(d['frame']))]


def run_ref(G, a):
    rec = marp.load(a.recording)
    p = G.inputs(rec)
    shift = G.shift if a.shift is None else a.shift
    hz = a.hz or G.hz
    frames = min(a.frames or rec.frames - max(shift, 0), rec.frames - max(shift, 0))
    m = G.board(p, hz)
    sc = Wraps(G.wrap)
    snaps, next_snap = [], a.every
    t0 = time.monotonic()
    for f in range(frames):
        G.feed(m, p[max(f + shift, 0)])
        m.frame = f
        m.run_frame()
        sc.update(G.score(m))
        if a.snaps and f >= next_snap and G.idle(m):
            s = dict(frame=np.int64(f), **G.snap(m))
            snaps.append(s)
            next_snap = f + a.every
            save_snaps(a.snaps, snaps)                   # (kept as they come: `cut` can start on the first ones)
        if f % a.print_every == 0 or f == frames - 1:
            print(json.dumps(dict(frame=f, score=sc.now, **G.status(m),
                                  frames_per_s=round(f / max(time.monotonic() - t0, 1e-3)))), flush=True)
    listed = marp.listed_score(a.recording)
    print(json.dumps(dict(recording=Path(a.recording).name, shift=shift, hz=hz, frames=frames, of=rec.frames,
                          listed_score=listed, best_score=sc.best, wraps=sc.n,
                          followed=sc.best == listed if listed else None, snapshots=len(snaps),
                          seconds=round(time.monotonic() - t0))), flush=True)


def run_cut(G, a):
    rec = marp.load(a.recording)
    p = G.inputs(rec)
    shift = G.shift if a.shift is None else a.shift
    snaps = load_snaps(a.snaps)
    last = len(snaps) if a.count is None else min(len(snaps), a.first + a.count)
    ls = G.lockstep(p, a.tag or G.tag)
    t0, done, failed = time.monotonic(), 0, []
    for k in range(a.first, last):
        s = snaps[k]
        c = int(s['frame'])
        why = ls.check(s)
        if why:
            raise SystemExit('snapshot %d (frame %d): %s' % (k, c, why))
        ls.cut(s, k)
        st = G.status(ls.m)
        n = min(a.lockstep, len(p) - c - 1 - shift)
        for j in range(n):
            try:
                ls.step(p[c + 1 + shift + j])
            except RuntimeError as e:
                msg = 'snapshot %d (recording frame %d), frame %d after the cut: %s' % (k, c, j, e)
                if not a.keep_going:
                    raise SystemExit(msg)
                print('FAIL ' + msg, flush=True)
                failed.append((k, c, j))
                done += j
                ls = G.lockstep(p, a.tag or G.tag)      # (a fresh boot for the next snapshot)
                break
        else:
            done += n
            print(json.dumps(dict(snapshot=k, frame=c, **st, lockstep=n, exact=True)), flush=True)
    if failed:
        raise SystemExit('FAIL: %d of %d snapshots (%d-%d) left the translation: %s; %d frames exact (%d s)' % (
            len(failed), last - a.first, a.first, last - 1, ', '.join('%d (frame %d + %d)' % f for f in failed), done,
            time.monotonic() - t0))
    print('PASS: %d snapshots (%d-%d), %d frames in lock-step: %s (%d s)' % (
        last - a.first, a.first, last - 1, done, G.compared, time.monotonic() - t0))


def main(G):
    G.wrap = getattr(G, 'wrap', 10 ** 7)
    G.hz = getattr(G, 'hz', None)
    if not hasattr(G, 'inputs'):
        G.inputs = staticmethod(lambda rec: (rec.ports[:, :5] & 0xFF).astype(np.uint8))
    ap = argparse.ArgumentParser(description=sys.modules[G.__module__].__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('ref', help='the reference in MAME\'s schedule through the recording')
    r.add_argument('--frames', type=int)
    r.add_argument('--every', type=int, default=3000, help='a snapshot about every n frames')
    r.add_argument('--print-every', type=int, default=6000)
    r.add_argument('--snaps', type=Path, help='keep the snapshots (.npz)')
    r.add_argument('--hz', type=float, help='the main CPU clock (default: the recording MAME\'s, Game.hz)')
    c = sub.add_parser('cut', help='the translated program in lock-step from the snapshots')
    c.add_argument('snaps', type=Path)
    c.add_argument('--lockstep', type=int, default=600, help='frames after each cut')
    c.add_argument('--first', type=int, default=0)
    c.add_argument('--count', type=int)
    c.add_argument('--keep-going', action='store_true', help='a failing snapshot is reported, the next one cut')
    c.add_argument('--tag', help='the build in run/<tag> (build.py --sim --tag; default %s)' % G.tag)
    for x in (r, c):
        x.add_argument('--rec', dest='recording', default=str(marp.recording_path(G.mset)))
        x.add_argument('--shift', type=int,
                       help='recording frame f + shift drives reference frame f (default %d)' % G.shift)
    a = ap.parse_args()
    (run_ref if a.cmd == 'ref' else run_cut)(G, a)


class SimLockstep:
    """A port's logic_test.py driver as a class: the sim build (Musashi) and the port's schedule reference booted
    together, then compared every frame: the RAM areas (the 64 bytes below the reference's stack pointer left out),
    the latch bits, the sound commands of the frame.  For the 6809 ports whose 6809 memory is one block at sym[MEM]
    (address a at sym[MEM] + a).  A subclass sets the names; boot_ref() and the hooks fit it to the port."""
    PRG = MEM = LATCH = None
    LATCH_BITS = ()
    IO = ()                     # (symbol, board attribute) of the inputs
    DSW = ()                    # (symbol, board attribute) of the DIP switches
    AREAS = ()
    BAD = (0, 4, 10)            # offsets from main_badpc (the entry, after the SR, the SIM build's loop)
    TRACE = False               # (True: the sim's trace mode stays on, e.g. for its emulated Blitter)

    def __init__(self, game, tag, port, feed):
        from machine68k import Register as R
        from sim import Sim, TRAP1
        from paths import ROOT, build_dir
        self.R, self.TRAP1 = R, TRAP1
        build = build_dir(game)
        run = ROOT / 'run' / tag
        self.s = s = Sim(str(run / self.PRG), run_dir=run)
        if not self.TRACE:
            s.mem.set_trace_mode(False)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(build / (tag + '.map')).items()}
        self.mem, self.cpu = s.mem, s.cpu
        self.mem.w16(sym['render_frame'], 0x4e75)
        self.wait, self.done = sym['sim_wait'], sym['sim_frame_done']
        self.bad = {sym['main_badpc'] + k for k in self.BAD}
        self.base = sym[self.MEM]
        self.m = m = port
        self.feed = lambda row: feed(port, row)
        for n, attr in self.DSW:
            self.mem.w8(sym[n], getattr(m, attr))
        for n, attr in self.IO:
            self.mem.w8(sym[n], getattr(m, attr))
        self.snd, self.frame = 0, 0
        self.run_to({self.wait})
        m.frame = -1
        self.boot_ref()
        self.compare(-1)

    def boot_ref(self):
        self.m.run_to_idle()
        self.m.booted = True

    def run_to(self, targets):
        total = 0
        while total < 400_000_000:
            total += self.cpu.execute(2000).cycles
            pc = self.cpu.r_pc()
            if pc in targets:
                return pc
            if pc in self.bad or self.s.terminated:
                raise RuntimeError('CPU stopped at %06x, d7=%08x (badpc %04x)%s, log=%s' % (
                    pc - self.s.base, self.cpu.r_reg(self.R.D7), self.mem.r16(self.sym['badpc']), self.bad_target(),
                    self.s.log[-3:]))
            if pc == self.TRAP1:
                self.s.gemdos()
        raise RuntimeError('CPU timeout at %06x' % (self.cpu.r_pc() - self.s.base))

    def bad_target(self):
        """the 6809 address main_dispatch found no code for: a0 is the page's stub main_pb_NN, d7 the offset * 2"""
        a0 = self.cpu.r_reg(self.R.A0)
        for p in range(8):
            if self.sym.get('main_pb_%02X' % p) == a0:
                return ': no code at $%04X' % ((p << 13) | (self.cpu.r_reg(self.R.D7) & 0x3FFF) >> 1)
        return ''

    def resume(self):
        sp = self.cpu.r_reg(self.R.A7)
        self.cpu.w_pc(self.mem.r32(sp))
        self.cpu.w_reg(self.R.A7, sp + 4)

    def ref_sp(self):
        return self.m.cpu.s

    def sound(self, f):
        """the sound commands of frame f as the sim's ring has them and as the reference logged them"""
        mem, sym = self.mem, self.sym
        head = mem.r8(sym['snd_head'])
        got = [mem.r8(sym['snd_ring'] + ((self.snd + i) & 255)) for i in range((head - self.snd) & 255)]
        self.snd = head
        return got, [v for fr, v in self.m.sound_log if fr == f]

    def compare(self, f):
        m, mem, sym = self.m, self.mem, self.sym
        sp = self.ref_sp()
        for lo, hi in self.AREAS:
            want = bytes(m.mem[lo:hi])
            got = bytes(mem.r_block(self.base + lo, hi - lo))
            diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and not (sp - 64 <= lo + i < sp)]
            if diff:
                raise RuntimeError('frame %d: %d RAM differences, ref pc %04x %s' % (
                    f, len(diff), m.cpu.pc, [(hex(a_), hex(got[a_ - lo]), hex(want[a_ - lo])) for a_ in diff[:12]]))
        latch = list(mem.r_block(sym[self.LATCH], 8))
        if [latch[q] for q in self.LATCH_BITS] != [m.latch[q] for q in self.LATCH_BITS]:
            raise RuntimeError('frame %d: latch %s, reference %s' % (f, latch, m.latch))
        got, want = self.sound(f)
        if got != want:
            raise RuntimeError('frame %d: sound commands %s, reference %s' % (f, got, want))

    def check(self, snap):
        if int(snap['sp']) != self.ref_sp():
            return 'the board idles with S %04x, the port %04x' % (int(snap['sp']), self.ref_sp())
        return None

    def cut(self, snap, k):
        """both sides get the snapshot's RAM areas and latch (their registers stay their own, equal from the boot:
        the idle loop holds nothing in them)"""
        m, mem = self.m, self.mem
        ram, o = snap['ram'], 0
        for lo, hi in self.AREAS:
            blk = bytes(ram[o:o + hi - lo])
            m.mem[lo:hi] = blk
            mem.w_block(self.base + lo, blk)
            o += hi - lo
        m.latch = [int(v) for v in snap['latch']]
        for q, v in enumerate(m.latch):
            mem.w8(self.sym[self.LATCH] + q, v)

    def step(self, row):
        m, mem, sym = self.m, self.mem, self.sym
        self.feed(row)
        for n, attr in self.IO:
            mem.w8(sym[n], getattr(m, attr))
        mem.w8(sym['vbl_pending'], 1)
        f = self.frame
        m.frame = f
        m.run_frame_port()
        m.frame = f
        self.resume()
        if self.run_to({self.done, sym['sim_render_start']}) != self.done:
            self.resume()
            self.run_to({self.done})
        self.compare(f)
        self.resume()
        self.run_to({self.wait})
        self.frame += 1


def areas_of(m, areas):
    return np.concatenate([np.frombuffer(bytes(m.mem[lo:hi]), np.uint8) for lo, hi in areas])
