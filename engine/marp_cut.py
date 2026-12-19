"""The shared driver of a port's MARP replay (docs/marp.md): the reference follows a recording (`ref`), and the
translated program runs in lock-step from snapshots of it (`cut`).

A port's `ref/marp_replay.py` defines a Game (its board's parts) and calls main(Game()):

    python games/<g>/ref/marp_replay.py ref [--rec R.zip] [--frames N] [--every 3000] [--snaps S.npz] [--shift k]
    python games/<g>/ref/marp_replay.py cut [S.npz] [--rec R.zip] [--lockstep 600] [--first i] [--count n] [--tag T]

`ref`: the port's reference in MAME's schedule, recording frame n + shift driving reference frame n; the score (the
counter's wraps counted), stage and lives printed every --print-every frames, at the end the best score against
MARP's listed one (marp.listed_score).  --snaps (default build/<g>/marp_snaps.npz) keeps a snapshot about every
--every frames, the first frame from there where Game.snapshot gives one (an idle point), saved as they come.
`cut`: Game.lockstep boots the translated program and the port's schedule reference together; at each snapshot both
get its state (Lockstep.cut) and run --lockstep arcade frames with the recording's inputs from the frame after it.
Any difference raises: the run stops and names the snapshot and frame.
"""
from pathlib import Path
import argparse
import json
import sys
import time

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import marp  # noqa: E402
from paths import build_dir  # noqa: E402


class Game:
    """A port's parts (override them)."""
    set = None                 # marp.RECORDINGS key
    port = None                # games/<port>
    shift = 1                  # recording frame n + shift drives reference frame n
    score_wrap = None          # the score counter's range (1_000_000 for six digits), None: no wrap
    tag = None                 # the sim build's run/<tag> (logic_test.py's)

    def ref(self, row0):
        """the MAME-schedule reference, its DIP switches from the recording's row row0"""
        raise NotImplementedError

    def frame(self, board, row, f):
        """one reference frame with the inputs of this recording row (uint32 ports)"""
        raise NotImplementedError

    def state(self, board):
        """dict(score=the counter (-1: not a number now), stage=..., lives=...)"""
        raise NotImplementedError

    def snapshot(self, board):
        """a dict of uint8 / int arrays (the same shapes every time) at an idle point, else None"""
        raise NotImplementedError

    def lockstep(self, tag, row0):
        """an object with cut(snap dict, k), step(row) (raises at a difference) and state()"""
        raise NotImplementedError


class SimRunner:
    """The translated program in Musashi as the ports' logic_test.py drive it: the sim build run/<tag>/<prg> with its
    map, the drawing switched off (render_frame returns), run_to a set of addresses, resume after a stop."""

    def __init__(self, port, tag, prg, no_render=True, bad=('z80_badpc',)):
        from machine68k import Register as R
        from sim import Sim, TRAP1
        from paths import ROOT
        self.R, self.TRAP1 = R, TRAP1
        run = ROOT / 'run' / tag
        self.s = s = Sim(str(run / prg), run_dir=run)
        s.mem.set_trace_mode(False)
        self.sym = {k: v + s.base for k, v in s.symbols(build_dir(port) / (tag + '.map')).items()}
        self.mem, self.cpu = s.mem, s.cpu
        if no_render:
            self.mem.w16(self.sym['render_frame'], 0x4e75)
        self.bad = set()
        for b in bad:
            if b in self.sym:
                self.bad |= {self.sym[b], self.sym[b] + 2, self.sym[b] + 4}

    def run_to(self, targets, limit=400_000_000):
        total = 0
        while total < limit:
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

    def write(self, addr, data):
        for i, v in enumerate(bytes(data)):
            self.mem.w8(addr + i, v)

    def read(self, addr, n):
        return bytes(self.mem.r_block(addr, n))


def save_snaps(path, frames, snaps):
    tmp = path.with_name(path.stem + '.tmp.npz')
    keys = snaps[0].keys()
    np.savez_compressed(tmp, frame=np.array(frames), **{k: np.array([s[k] for s in snaps]) for k in keys})
    tmp.replace(path)


def run_ref(g, a):
    rec = marp.load(a.recording)
    rows = rec.ports
    shift = g.shift if a.shift is None else a.shift
    frames = min(a.frames or rec.frames - shift, rec.frames - shift)
    board = g.ref(rows[shift])
    wraps, last, best, top = 0, -1, 0, {}
    frames_kept, snaps, next_snap = [], [], a.every
    t0 = time.monotonic()
    for f in range(frames):
        g.frame(board, rows[f + shift], f)
        st = g.state(board)
        s = st['score']
        if s >= 0:
            if g.score_wrap and last >= g.score_wrap * 9 // 10 and s < g.score_wrap // 10:
                wraps += 1
            last = s
            best = max(best, wraps * (g.score_wrap or 0) + s)
        for k, v in st.items():
            if k != 'score':
                top[k] = max(top.get(k, v), v)
        if a.snaps and f >= next_snap:
            snap = g.snapshot(board)
            if snap is not None:
                frames_kept.append(f)
                snaps.append(snap)
                next_snap = f + a.every
                save_snaps(a.snaps, frames_kept, snaps)
        if f % a.print_every == 0 or f == frames - 1:
            print(json.dumps(dict(frame=f, **{k: int(v) for k, v in st.items() if k != 'score'},
                                  score=wraps * (g.score_wrap or 0) + max(s, 0),
                                  frames_per_s=round(f / max(time.monotonic() - t0, 1e-3)))), flush=True)
    listed = marp.listed_score(a.recording)
    print(json.dumps(dict(recording=Path(a.recording).name, shift=shift, frames=frames, of=rec.frames,
                          listed_score=listed, best_score=best, followed=best == listed if listed else None,
                          top={k: int(v) for k, v in top.items()}, snapshots=len(snaps),
                          seconds=round(time.monotonic() - t0))), flush=True)


def run_cut(g, a):
    rec = marp.load(a.recording)
    rows = rec.ports
    shift = g.shift if a.shift is None else a.shift
    z = np.load(a.snaps)
    frames = z['frame']
    keys = [k for k in z.files if k != 'frame']
    data = {k: z[k] for k in keys}
    last = len(frames) if a.count is None else min(len(frames), a.first + a.count)
    ls = g.lockstep(a.tag or g.tag, rows[shift])
    t0, done, seen = time.monotonic(), 0, {}
    for k in range(a.first, last):
        c = int(frames[k])
        ls.cut({key: data[key][k] for key in keys}, k)
        n = min(a.lockstep, rec.frames - (c + shift + 1))
        for j in range(n):
            try:
                ls.step(rows[c + shift + 1 + j])
            except RuntimeError as e:
                raise SystemExit('snapshot %d (reference frame %d), frame %d after the cut: %s' % (k, c, j, e))
        done += n
        st = ls.state()
        for key, v in st.items():
            seen.setdefault(key, set()).add(int(v))
        print(json.dumps(dict(snapshot=k, frame=c, lockstep=n, exact=True, **{key: int(v) for key, v in st.items()})),
              flush=True)
    extra = ls.summary() if hasattr(ls, 'summary') else ''
    print('PASS: %d snapshots (%d-%d), %d frames in lock-step exact%s; %s (%d s)' % (
        last - a.first, a.first, last - 1, done, extra,
        ', '.join('%s %d-%d' % (key, min(v), max(v)) for key, v in seen.items()), time.monotonic() - t0))


def main(g):
    ap = argparse.ArgumentParser(description=sys.modules['__main__'].__doc__ or __doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    snaps = build_dir(g.port) / 'marp_snaps.npz'
    rec = str(marp.recording_path(g.set))
    r = sub.add_parser('ref', help="the reference in MAME's schedule through the recording")
    r.add_argument('--rec', dest='recording', default=rec)
    r.add_argument('--frames', type=int)
    r.add_argument('--shift', type=int, help='recording frame n + shift drives reference frame n (default %d)' % g.shift)
    r.add_argument('--every', type=int, default=3000, help='a snapshot about every n frames')
    r.add_argument('--print-every', type=int, default=6000)
    r.add_argument('--snaps', default=str(snaps), help='keep the snapshots (.npz; "" for none)')
    c = sub.add_parser('cut', help='the translated program in lock-step from the snapshots')
    c.add_argument('snaps', type=Path, nargs='?', default=snaps)
    c.add_argument('--rec', dest='recording', default=rec)
    c.add_argument('--shift', type=int)
    c.add_argument('--lockstep', type=int, default=600, help='frames after each cut')
    c.add_argument('--first', type=int, default=0)
    c.add_argument('--count', type=int)
    c.add_argument('--tag', help='the build in run/<tag> (default %s)' % g.tag)
    a = ap.parse_args()
    if a.cmd == 'ref':
        a.snaps = Path(a.snaps) if a.snaps else None
    (run_ref if a.cmd == 'ref' else run_cut)(g, a)
