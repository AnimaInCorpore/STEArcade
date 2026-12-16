"""A MARP recording through Pac-Man: the reference follows it in MAME's schedule, and the translated program is checked
in lock-step from states of the recorded game (cut and compare; docs/marp.md).

    python ref/marp_replay.py ref [--rec R.zip] [--frames N] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut <S.npz> [--rec R.zip] [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['puckman'] (WolfMAME 0.178, MAMEINP 3.5, the ports sorted by tag: DSW1,
DSW2, IN0, IN1 = ports 0-3; DSW1 $CD: 1 coin 1 credit, 5 lives, bonus at 10000, normal).  It is a game of `puckman`
(Namco), the port's set `pacman` (Midway): the same board and RAM, other program ROMs (the texts, the ghosts' names).

`ref`: machine.Pacman (MAME's schedule: the IRQ raised at the vertical blank, line 224, held until the handler clears
latch bit 0) with puckman's eight program ROMs from assets/roms/puckman.zip and the recording's ports; recording frame
n drives reference frame n.  It prints the level, lives and score now and then and at the end the score (P1's six BCD
digits at $4E80, low byte first, while $4E00 is 3 (a game); the millions counted at each wrap) against MARP's listed one.  With --snaps it keeps
a snapshot about every --every frames: the first frame from there whose IRQ finds the foreground idle (the task loop's
spin at $238D, the ring empty: where the port's schedule delivers it) - RAM $4000-$4FFF, the sprite coordinates, the
WSG registers, the latch, the IM 2 vector and SP.

`cut`: the translated program (run/<tag>, Musashi; logic_test.py's build) and the port's reference
(machine.PacmanPort, Midway's ROMs) boot together; at each snapshot both get its RAM, sprite coordinates, WSG registers,
latch and vector (their registers stay their own, equal from the boot: the spin holds nothing in them) and run
--lockstep arcade frames with the recording's inputs from there, compared every frame as logic_test.py compares them
(RAM, latch bit 0, vector, IFF1, WSG registers, sprite coordinates, every changed video RAM cell listed).  The port's
schedule (the IRQ when the foreground waits) leaves the recorded game within frames; the cut checks the translation
from states the coverage seeds may never reach (the late levels, the recorded player's moves).
"""
from pathlib import Path
import argparse
import json
import re
import sys
import time
import zipfile

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
import marp  # noqa: E402
import machine as PM  # noqa: E402
from paths import ROOT  # noqa: E402

SCORE, LIVES, LEVEL, MODE = 0x4E80, 0x4E14, 0x4E13, 0x4E00     # (MODE 3: a game in play; the boot's RAM test leaves
                                                                # patterns in the score)
IDLE = PM.PacmanPort.IDLE
PUCKMAN = ('pm1_prg1.6e', 'pm1_prg2.6k', 'pm1_prg3.6f', 'pm1_prg4.6m', 'pm1_prg5.6h', 'pm1_prg6.6n', 'pm1_prg7.6j',
           'pm1_prg8.6p')


def bcd(b):
    return int('%02x%02x%02x' % (b[2], b[1], b[0]), 10) if all(v >> 4 < 10 and v & 15 < 10 for v in b) else -1


def puckman_rom():
    with zipfile.ZipFile(ROOT / 'assets' / 'roms' / 'puckman.zip') as z:
        return b''.join(z.read(n) for n in PUCKMAN)


def idle(m):
    """the foreground spins at the task loop with the ring empty (PacmanPort.waits without the halt)"""
    if m.cpu.pc != IDLE or m.cpu.halted:
        return False
    hl = m.ram[0xc82] | (m.ram[0xc83] << 8)
    return m.rd8(hl) & 0x80 != 0


def state(m):
    return (np.frombuffer(bytes(m.ram), np.uint8).copy(), np.frombuffer(bytes(m.sprite2), np.uint8).copy(),
            np.frombuffer(bytes(m.sound), np.uint8).copy(), np.array(m.latch, np.uint8), m.vector, m.cpu.sp)


def run_ref(a):
    rec = marp.load(a.recording)
    p = (rec.ports & 0xFF).astype(np.uint8)
    frames = min(a.frames or rec.frames, rec.frames)
    m = PM.Pacman(dsw1=int(p[0, 0]))
    m.rom = puckman_rom()
    m.dsw2 = int(p[0, 1])
    cpu = m.cpu
    millions, last, best, top = 0, 0, 0, 0
    snaps, next_snap = [], a.every
    t0 = time.monotonic()
    for f in range(frames):
        m.dsw1, m.dsw2, m.in0, m.in1 = (int(v) for v in p[f, :4])
        m.frame = f
        # (machine.Pacman.run_frame with frame_line 224: the IRQ is raised at the frame's start)
        if a.snaps and f >= next_snap and m.latch[0] and cpu.iff1 and idle(m):
            snaps.append((f,) + state(m))
            next_snap = f + a.every
            save_snaps(a.snaps, snaps)                   # (kept as they come: `cut` can start on the first ones)
        m.run_frame()
        s = bcd(m.ram[SCORE - 0x4000:SCORE - 0x4000 + 3]) if m.ram[MODE - 0x4000] == 3 else -1
        if s >= 0:
            if last >= 900000 and s < 100000:
                millions += 1
            last = s
            best = max(best, millions * 1000000 + s)
        if s >= 0:
            top = max(top, m.ram[LEVEL - 0x4000])
        if f % a.print_every == 0 or f == frames - 1:
            print(json.dumps(dict(frame=f, level=m.ram[LEVEL - 0x4000], lives=m.ram[LIVES - 0x4000],
                                  score=millions * 1000000 + max(s, 0),
                                  frames_per_s=round(f / max(time.monotonic() - t0, 1e-3)))), flush=True)
    listed = marp.listed_score(a.recording)
    print(json.dumps(dict(recording=Path(a.recording).name, frames=frames, of=rec.frames, listed_score=listed,
                          best_score=best, top_level=int(top), followed=best == listed if listed else None,
                          snapshots=len(snaps), seconds=round(time.monotonic() - t0))), flush=True)


def save_snaps(path, snaps):
    tmp = path.with_name(path.stem + '.tmp.npz')
    cols = ('frame', 'ram', 'sprite2', 'sound', 'latch', 'vector', 'sp')
    np.savez_compressed(tmp, **{c: np.array([s[i] for s in snaps]) for i, c in enumerate(cols)})
    try:
        tmp.replace(path)
    except PermissionError:             # (a reader holds it open on Windows: the next save writes them all)
        pass


class Lockstep:
    """logic_test.py's driver as a class: the sim build and the port's reference, compared every frame."""

    def __init__(self, tag, dsw1, dsw2):
        from machine68k import Register as R
        from sim import Sim, TRAP1
        from paths import build_dir
        self.R, self.TRAP1 = R, TRAP1
        build = build_dir('pacman')
        run = ROOT / 'run' / tag
        self.s = s = Sim(str(run / 'PACMAN.PRG'), run_dir=run)
        s.mem.set_trace_mode(False)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(build / (tag + '.map')).items()}
        self.mem, self.cpu = s.mem, s.cpu
        self.mem.w16(sym['render_frame'], 0x4e75)
        self.wait, self.done = sym['sim_wait'], sym['sim_frame_done']
        self.bad = {sym['z80_badpc'], sym['z80_badpc'] + 4}
        self.a6 = sym['g_block'] + 0x8000
        self.m = m = PM.PacmanPort(dsw1=dsw1)
        m.dsw2 = dsw2
        m.cpu.afmask = 0xc1
        for a_, v in ((0x5100, 0xFF), (0x5101, 0xFF), (0x5102, m.dsw1), (0x5103, m.dsw2)):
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
        self.last, self.frame = None, 0
        self.mem.w32(sym['cell_ptr'], sym['cell_list'])
        self.run_to({self.wait})                         # the boot to its halt
        m.run_to_wait()
        self.compare(-1)
        self.cells(-1)
        while m.cpu.halted or m.cpu.pc != IDLE:              # the boot to the task loop (the attract mode's first frames)
            self.step(0xFF, 0xFF)
            if self.frame > 600:
                raise RuntimeError('the port did not reach the task loop')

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

    def compare(self, f):
        m, mem, sym = self.m, self.mem, self.sym
        sp = m.cpu.sp
        for lo, hi in ((0x4000, 0x4800), (0x4C00, 0x5000)):
            want = bytes(m.ram[lo - 0x4000:hi - 0x4000])
            got = bytes(mem.r_block(self.addr(lo), hi - lo))
            diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and lo + i not in self.dead and
                    not (sp - 64 <= lo + i < sp)]
            if diff:
                raise RuntimeError('frame %d: %d RAM differences, ref pc %04x %s' % (
                    f, len(diff), m.cpu.pc, [(hex(a_), hex(got[a_ - lo]), hex(want[a_ - lo])) for a_ in diff[:12]]))
        got = bytes(mem.r_block(self.addr(0x5040), 0x30))
        snd = [v & 15 for v in got[:0x20]]
        if snd != list(m.sound):
            raise RuntimeError('frame %d: WSG registers %s, reference %s' % (f, bytes(snd).hex(), m.sound.hex()))
        if got[0x20:] != bytes(m.sprite2):
            raise RuntimeError('frame %d: sprite coordinates %s, reference %s' % (f, got[0x20:].hex(), m.sprite2.hex()))
        checks = (('latch bit 0', mem.r8(self.addr(0x5000)) & 1, m.latch[0]),
                  ('vector', mem.r8(sym['pm_vector']), m.vector), ('IFF1', 1 if mem.r8(sym['pm_iff']) else 0, m.cpu.iff1))
        for name, g, w in checks:
            if g != w:
                raise RuntimeError('frame %d: %s %02x, reference %02x' % (f, name, g, w))

    def cells(self, f):
        mem, sym = self.mem, self.sym
        now = bytes(mem.r_block(self.addr(0x4000), 0x800))
        marks = bytes(mem.r_block(sym['cell_dirty'], 1024))
        listed = sorted(mem.r16(sym['cell_list'] + 2 * k)
                        for k in range((mem.r32(sym['cell_ptr']) - sym['cell_list']) // 2))
        if listed != sorted(i for i in range(1024) if marks[i]):
            raise RuntimeError('frame %d: cell_list and cell_dirty disagree' % f)
        if self.last is not None and not mem.r8(sym['tiles_all']):
            for i in range(0x800):
                if now[i] != self.last[i] and not marks[i & 0x3ff]:
                    raise RuntimeError('frame %d: %04x changed, its cell not listed (a writer missing in gen.py)' % (
                        f, 0x4000 + i))
        self.last = now
        for i in range(1024):
            mem.w8(sym['cell_dirty'] + i, 0)
        mem.w32(sym['cell_ptr'], sym['cell_list'])
        mem.w8(sym['tiles_all'], 0)

    def cut(self, ram, sprite2, sound, latch, vector):
        """both sides get the snapshot's RAM, sprite coordinates, WSG registers, latch and vector"""
        m, mem = self.m, self.mem
        m.ram[:] = bytes(ram)
        m.sprite2[:] = bytes(sprite2)
        m.sound[:] = bytes(sound)
        m.latch = [int(v) for v in latch]
        m.vector = int(vector)
        m.irq_line = False
        mem.w_block(self.addr(0x4000), bytes(ram))
        mem.w_block(self.addr(0x5040), bytes(sound))
        mem.w_block(self.addr(0x5060), bytes(sprite2))
        for b, v in enumerate(m.latch):
            mem.w8(self.addr(0x5000 + b), v)
        mem.w8(self.sym['pm_vector'], m.vector)
        mem.w8(self.sym['tiles_all'], 1)
        self.last = None

    def step(self, in0, in1):
        m, mem = self.m, self.mem
        m.in0, m.in1 = in0, in1
        mem.w8(self.addr(0x5100), in0)
        mem.w8(self.addr(0x5101), in1)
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
        self.cells(f)
        self.frame += 1


def run_cut(a):
    rec = marp.load(a.recording)
    p = (rec.ports & 0xFF).astype(np.uint8)
    with np.load(a.snaps) as f:                 # (read whole and closed: `ref` may still be saving it)
        z = {k: f[k] for k in f.files}
    frames = z['frame']
    last = len(frames) if a.count is None else min(len(frames), a.first + a.count)
    ls = Lockstep(a.tag, int(p[0, 0]), int(p[0, 1]))
    t0, done, levels = time.monotonic(), 0, set()
    for k in range(a.first, last):
        c = int(frames[k])
        if ls.m.cpu.sp != int(z['sp'][k]):
            raise SystemExit('snapshot %d (frame %d): the board idles with SP %04x, the port %04x' % (
                k, c, int(z['sp'][k]), ls.m.cpu.sp))
        ls.cut(z['ram'][k], z['sprite2'][k], z['sound'][k], z['latch'][k], z['vector'][k])
        levels.add(int(ls.m.ram[LEVEL - 0x4000]))
        s0 = bcd(ls.m.ram[SCORE - 0x4000:SCORE - 0x4000 + 3])
        n = min(a.lockstep, rec.frames - c)
        for j in range(n):
            try:
                ls.step(int(p[c + j, 2]), int(p[c + j, 3]))
            except RuntimeError as e:
                raise SystemExit('snapshot %d (recording frame %d), frame %d after the cut: %s' % (k, c, j, e))
        done += n
        print(json.dumps(dict(snapshot=k, frame=c, level=int(ls.m.ram[LEVEL - 0x4000]),
                              lives=int(ls.m.ram[LIVES - 0x4000]),
                              score=[s0, bcd(ls.m.ram[SCORE - 0x4000:SCORE - 0x4000 + 3])], lockstep=n, exact=True)),
              flush=True)
    print('PASS: %d snapshots (%d-%d, levels %s), %d frames in lock-step; RAM, latch, vector, IFF1, WSG registers and '
          'sprite coordinates exact, every video RAM change marked (%d s)' % (
              last - a.first, a.first, last - 1, sorted(levels), done, time.monotonic() - t0))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('ref', help='the reference in MAME\'s schedule through the recording')
    r.add_argument('--rec', dest='recording', default=str(marp.recording_path('puckman')))
    r.add_argument('--frames', type=int)
    r.add_argument('--every', type=int, default=3000, help='a snapshot about every n frames')
    r.add_argument('--print-every', type=int, default=6000)
    r.add_argument('--snaps', type=Path, help='keep the snapshots (.npz)')
    c = sub.add_parser('cut', help='the translated program in lock-step from the snapshots')
    c.add_argument('snaps', type=Path)
    c.add_argument('--rec', dest='recording', default=str(marp.recording_path('puckman')))
    c.add_argument('--lockstep', type=int, default=600, help='frames after each cut')
    c.add_argument('--first', type=int, default=0)
    c.add_argument('--count', type=int)
    c.add_argument('--tag', default='pacman_sim', help='the build in run/<tag> (build.py --sim --tag)')
    a = ap.parse_args()
    (run_ref if a.cmd == 'ref' else run_cut)(a)


if __name__ == '__main__':
    main()
