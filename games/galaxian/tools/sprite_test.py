"""Sprites, bullets and scrolled bands at the picture's edges: gxrender.s's render_frame (run/<game>_sim on Musashi with
its Blitter) against the reference renderer (gxboard.py), in the shown colours, over pictures made up for it.

    python sprite_test.py [--game galaxian|scramble|frogger] [--quick] [--tag T]

The Z80 block gets a tile map (random codes), the object RAM random column colours and scrolls, sprites and bullets;
render_frame draws it into a buffer; the test plays the VBL and compares the 224 x 256 picture (gxboard.Video.render_raw
with the stars off, turned, through the pen map) and the side bands (black: the edges lie on 16-pixel groups,
clipping is exact):
  * sprites across the left and right edges at every pixel (every shift, inside and outside), flips, overlapping
    sprites (entry 0 on top); shapes with generated code (the coverage's) and without (the row path);
  * sprites under the line buffer's clip at the top (picture lines 0-16) and into the guard lines at the bottom;
  * sprites whose rows cross a 64 KB boundary of a buffer (the row path: the generated code steps the low word);
  * consecutive pictures: sprites, bullets and the bands' scrolls move, so the buffers' damage is restored from the
    strips, all three buffers in turn.
"""
from pathlib import Path
import argparse
import pickle
import random
import sys
import numpy as np
HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[3] / 'engine')]
from machine68k import Register as R
from sim import Sim, TRAP1
from gxboard import Video, VideoState
from paths import ROOT, build_dir
from render_test import ste_picture

LB, PIC_TOP = 160, 10
MAP = {'galaxian': (0x5000, 0x5800, 'GALAXIAN.PRG'), 'scramble': (0x4800, 0x5000, 'SCRAMBLE.PRG'),
       'frogger': (0xA800, 0xB000, 'FROGGER.PRG')}


class Harness:
    def __init__(self, game, tag):
        self.game = game
        self.vram, self.obj, prg = MAP[game]
        run = ROOT / 'run' / tag
        self.build = build_dir(game)
        self.s = s = Sim(str(run / prg), run_dir=run, ram_kib=16384)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(self.build / (tag + '.map')).items()}
        self.mem, self.cpu = s.mem, s.cpu
        self.a6 = sym['g_block'] + 0x8000
        while self.run_to({sym['sim_wait'], sym['sim_frame_done']}) != sym['sim_wait']:
            sp = self.cpu.r_reg(R.A7)         # (Frogger's boot ends its first frame first: on to its wait)
            self.cpu.w_pc(self.mem.r32(sp))
            self.cpu.w_reg(R.A7, sp + 4)      # (booted: init_render done; the game's own state is overwritten)
        self.v = Video(game)
        self.pmap = np.frombuffer((self.build / 'gx_penmap.bin').read_bytes(), np.uint8)
        self.zmem = bytearray(0x10000)
        self.sprite_pixels = 0
        if 'gx_stars_on' in sym:
            self.mem.w8(sym['gx_stars_on'], 0)

    def addr(self, a):
        return self.a6 + (a if a < 0x8000 else a - 0x10000)

    def run_to(self, targets):
        cpu, s = self.cpu, self.s
        total = 0
        while total < 2_000_000_000:
            total += cpu.execute(2000).cycles
            pc = cpu.r_pc()
            if pc in targets:
                return pc
            if pc in (self.sym['z80_badpc'], self.sym['z80_badpc'] + 4) or s.terminated:
                raise RuntimeError('stopped at %06x' % (pc - s.base))
            if pc == TRAP1:
                s.gemdos()
        raise RuntimeError('timeout at %06x' % (self.cpu.r_pc() - self.s.base))

    def poke(self, a, data):
        self.zmem[a:a + len(data)] = data
        self.mem.w_block(self.addr(a), bytes(data))

    def render(self):
        """render_frame once (returning to sim_render_ret), then the VBL's part; -> the buffer drawn"""
        sym, mem, cpu = self.sym, self.mem, self.cpu
        mem.w8(sym['tiles_all'], 0xFF)        # (the tile map as poked: every cell)
        a7 = cpu.r_reg(R.A7)
        sp = a7 - 64
        mem.w32(sp, sym['sim_render_ret'])
        cpu.w_reg(R.A7, sp)
        cpu.w_pc(sym['render_frame'])
        self.run_to({sym['sim_render_ret']})
        cpu.w_reg(R.A7, a7)
        ready = mem.r8(sym['frame_ready'])
        mem.w16(sym['prev_idx'], mem.r16(sym['shown_idx']))
        mem.w8(sym['frame_ready'], 0)
        mem.w16(sym['shown_idx'], ready - 1)
        return mem.r32(sym['buf_base'] + 4 * (ready - 1))

    def check(self, label):
        got = ste_picture(self.mem, self.render())
        st = VideoState(self.zmem[self.vram:self.vram + 0x400], self.zmem[self.obj:self.obj + 0x100])
        raw = self.v.render_raw(st)[16:240]
        exp = np.ascontiguousarray(np.rot90(self.pmap[raw], -1))
        self.sprite_pixels += int((raw < 32).sum())
        n = int((got[:, 48:272] != exp).sum())
        nb = int((got[:, :48] != 0).sum() + (got[:, 272:] != 0).sum())
        if n or nb:
            ys, xs = np.nonzero(got[:, 48:272] != exp)
            print('%s: %d pixels differ, %d band pixels, first (Y, X) %s' % (label, n, nb,
                                                                          list(zip(ys[:4].tolist(), xs[:4].tolist()))))
            return False
        return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--game', default='galaxian')
    ap.add_argument('--quick', action='store_true')
    ap.add_argument('--tag', default=None)
    args = ap.parse_args()
    game = args.game
    h = Harness(game, args.tag or game + '_sim')
    frog = game == 'frogger'
    rnd = random.Random(7)
    seen = set()
    for f in sorted(h.build.glob('cover[0-9]*.pkl')):
        for (code, col, fx, fy) in pickle.loads(f.read_bytes())['sprites']:
            seen.add((code, bool(fx), bool(fy)))
    gen = sorted(seen)
    rows = [(c, fx, fy) for c in range(64) for fx in (False, True) for fy in (False, True) if (c, fx, fy) not in seen]
    print('sprite shapes: %d with generated code, %d on the row path' % (len(gen), len(rows)))

    def pick():
        code, fx, fy = rnd.choice(gen if rnd.randrange(3) else rows or gen)
        return code, rnd.randrange(8), fx, fy

    def entry(spec, X, Y, n):
        """the 4 object RAM bytes of sprite n showing spec at picture X, Y"""
        code, colour, fx, fy = spec
        b0 = (16 + X + (1 if n < 3 else 0)) & 255
        if frog:
            b0 = ((b0 >> 4) | (b0 << 4)) & 255
        return bytes((b0, code | (0x40 if fx else 0) | (0x80 if fy else 0), colour, (Y - 1) & 255))

    def sprites(ents, bullets=()):
        obj = bytearray(h.zmem[h.obj:h.obj + 0x100])
        for n in range(8):
            obj[0x40 + 4 * n:0x44 + 4 * n] = ents.get(n, bytes((0, 0, 0, 0)))
        for w in range(8):
            obj[0x60 + 4 * w:0x64 + 4 * w] = bytes(4)
        for w, line, b3 in bullets:
            obj[0x60 + 4 * w + 1] = (0xFF - line + (1 if w < 3 else 0)) & 255
            obj[0x60 + 4 * w + 3] = b3
        h.poke(h.obj, obj)

    def tiles(scroll=True):
        h.poke(h.vram, bytes(rnd.randrange(256) for _ in range(0x400)))
        obj = bytearray(h.zmem[h.obj:h.obj + 0x100])
        for tx in range(32):
            obj[2 * tx] = rnd.randrange(256) if scroll and rnd.randrange(2) else 0
            obj[2 * tx + 1] = rnd.randrange(8)
        h.poke(h.obj, obj)

    def scrolls(step):
        obj = bytearray(h.zmem[h.obj:h.obj + 0x40])
        for tx in range(32):
            if tx % 3:
                obj[2 * tx] = (obj[2 * tx] + tx * step) & 255
        h.poke(h.obj, obj)

    ok = bad = 0

    def verdict(label):
        nonlocal ok, bad
        if h.check(label):
            ok += 1
        else:
            bad += 1
    tiles(scroll=False)
    steps = range(-18, 3) if not args.quick else (-16, -9, -1, 0)
    for edge in ('left', 'right'):
        for dx in steps:
            X = dx if edge == 'left' else 224 - 16 - dx
            ents = {7: entry(pick(), X, 40 + rnd.randrange(20), 7),
                    6: entry(pick(), X, 120, 6),
                    5: entry(pick(), X + (4 if edge == 'left' else -4), 200, 5),
                    4: entry(pick(), 100 + dx, 80, 4),
                    3: entry(pick(), 103 + dx, 84, 3)}          # (over the one before)
            for k, s in enumerate(gen[::max(1, len(gen) // 3)][:3]):   # (generated shapes at every shift too)
                ents[k] = entry((s[0], rnd.randrange(8), s[1], s[2]), X + 3 * k, 140 + 30 * k, k)
            sprites(ents)
            verdict('%s edge, X %d' % (edge, X))
    # the top (the line buffer's clip: lines 0-16) and the bottom (the guard lines)
    for step in range(24 if not args.quick else 4):
        ents = {}
        for n in range(8):
            Y = rnd.choice((rnd.randrange(0, 20), rnd.randrange(236, 256)))
            ents[n] = entry(pick(), rnd.randrange(-16, 224), Y, n)
        sprites(ents)
        verdict('top / bottom, step %d' % step)
    # 64 KB crossings: sprites on the lines of a buffer that cross a 64 KB boundary
    lines = set()
    for i in range(3):
        base = h.mem.r32(h.sym['buf_base'] + 4 * i)
        nxt = (base + 0x10000) & ~0xFFFF
        if nxt < base + (PIC_TOP + 256) * LB:
            lines.add(((nxt - base) // LB) - PIC_TOP)
    crossings = 0
    for line in sorted(lines):
        for k in range(0, 16, 3):
            ents = {}
            for n, X in enumerate((-5, 30, 77, 150, 215, 64)):
                ents[n] = entry(pick(), X + k, max(17, line - k), n)
            sprites(ents)
            for _ in range(3):                    # (each buffer in turn)
                crossings += 1
                verdict('64 KB crossing, line %d' % (line - k))
    print('64 KB crossings tried: %d pictures (lines %s)' % (crossings, sorted(lines)))
    # consecutive pictures: moving sprites and bullets over scrolling bands and a changing tile map
    tiles()
    for step in range(60 if not args.quick else 12):
        if step % 20 == 0:
            tiles()
        scrolls(step)
        ents = {n: entry(pick(), -16 + (n * 29 + step * 5) % 240, (n * 37 + step * 7) % 256, n) for n in range(8)}
        bullets = [(w, 16 + (w * 53 + step * 11) % 224, (w * 71 + step * 13) % 256) for w in range(8)]
        bullets.append((2, bullets[4][1], 99))            # (two shells on one line: the higher entry wins)
        sprites(ents, bullets)
        verdict('sequence step %d' % step)
    print('sprite and tile pixels compared: %d' % h.sprite_pixels)
    print('%s: %d pictures exact, %d differ' % ('PASS' if not bad else 'FAIL', ok, bad))
    return int(bad != 0)


if __name__ == '__main__':
    sys.exit(main())
