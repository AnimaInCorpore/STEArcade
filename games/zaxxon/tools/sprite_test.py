"""Sprites at the picture's edges and under the characters: render.s's render_frame (run/zaxxon_sim on Musashi with its
Blitter) against the reference renderer, in the shown colour indices, over pictures made up for it.

    python sprite_test.py [--quick] [--tag zaxxon_sim]

The Z80 block gets a character map (random codes: opaque, transparent and partial characters, the diagonal edge
characters among them), the background on (a random position each picture) or off, the sprite RAM a list; render_frame
draws it into a buffer; the test plays the VBL and compares the 224 x 256 picture (render_test.expected: machine.Video's
layers through the colour maps) and the side bands (black: the edges lie on 16-pixel groups, clipping is exact):
  * sprites across the left and right edges at every pixel (every shift, inside and outside), flips, codes with
    transparent rows and holes, sprites overlapping (offset 0 on top), under opaque and partial characters; codes with
    generated code (tools/assets.py sprite_programs: the coverage's shapes) and codes without (the row path);
  * MAME's wrap: sprites 256 pixels across and 256 lines up again (find_minimum_y / _x near their ends);
  * sprites whose rows cross a 64 KB boundary of a buffer (the row path: the generated code steps the low word);
  * consecutive pictures: the sprites and the background move, so the buffers' damage is restored, all three in turn.
"""
from pathlib import Path
import argparse
import random
import sys
import numpy as np
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / 'engine')]
from machine68k import Register as R
from sim import Sim, TRAP1
from machine import Video, SPRITE_X, SPRITE_Y
from paths import ROOT, build_dir
from render_test import ste_picture, expected, Colours
import assets

BUILD = build_dir('zaxxon')
LB, GUARD = 160, 32
INV_Y = {}
for _v in range(256):
    INV_Y.setdefault(SPRITE_Y[_v], _v)
INV_X = {}
for _v in range(256):
    INV_X.setdefault(SPRITE_X[_v], _v)


class Board:
    """what render_frame reads, as machine.Zaxxon names it (for render_test.expected)"""

    def __init__(self):
        self.videoram = bytearray(0x400)
        self.spriteram = bytearray(0x100)
        self.bg_enable = 1
        self.bg_position = 0
        self.bg_color = 0
        self.fg_color = 0


class Harness:
    def __init__(self, tag):
        run = ROOT / 'run' / tag
        self.s = s = Sim(str(run / 'ZAXXON.PRG'), run_dir=run, ram_kib=16384)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(BUILD / (tag + '.map')).items()}
        self.mem, self.cpu = s.mem, s.cpu
        self.a6 = sym['g_block'] + 0x8000
        self.run_to({sym['sim_wait']})        # (booted: init_render done; the game's own state is overwritten)
        self.v = Video()
        self.col = Colours()
        self.b = Board()
        self.sprite_pixels = 0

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
        self.mem.w_block(self.a6 + a - 0x10000, bytes(data))

    def setup(self, chars=None, bg=None, pos=None, bank=None):
        b = self.b
        if chars is not None:
            b.videoram[:] = chars
            self.poke(0x8000, chars)
            self.mem.w8(self.sym['tiles_all'], 0xFF)
        if bg is not None:
            b.bg_enable = bg
            self.poke(0xFFFB, bytes((bg,)))
        if pos is not None:
            b.bg_position = pos
            self.poke(0xFFF8, bytes((pos & 255, pos >> 8)))
        if bank is not None:
            b.bg_color = 0x80 * bank
            self.poke(0xFFFA, bytes((bank,)))

    def sprites(self, ents):
        """ents: {offset: (code byte, colour, X, Y)} (X = 208 - find_minimum_y(y), Y = find_minimum_x(x))"""
        sr = bytearray(0x100)
        for o in range(0, 0x80, 4):
            sr[o] = INV_Y[240]               # (unused entries: X -32, its wrap copy at 224: nothing shown)
            sr[o + 1], sr[o + 2], sr[o + 3] = 0xFF, 0, 0
        for o, (code, colour, X, Y) in ents.items():
            sr[o:o + 4] = bytes((INV_Y[(208 - X) & 255], code, colour, INV_X[Y & 255]))
        self.b.spriteram[:] = sr
        self.poke(0xA000, sr)

    def render(self):
        """render_frame once (returning to sim_render_ret), then the VBL's part; -> the buffer drawn"""
        sym, mem, cpu = self.sym, self.mem, self.cpu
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
        exp = expected(self.v, self.b, self.col)
        over = np.full((256, 256), -1, np.int32)
        self.v.sprites(over, self.b.spriteram)
        self.sprite_pixels += int((over[16:240] >= 0).sum())
        n = int((got[:, 48:272] != exp).sum())
        nb = int((got[:, :48] != 0).sum() + (got[:, 272:] != 0).sum())
        if n or nb:
            ys, xs = np.nonzero(got[:, 48:272] != exp)
            print('%s: %d pixels differ, %d band pixels, first (y, x) %s' % (label, n, nb,
                                                                          list(zip(ys[:4].tolist(), xs[:4].tolist()))))
            return False
        return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--quick', action='store_true')
    ap.add_argument('--tag', default='zaxxon_sim')
    args = ap.parse_args()
    h = Harness(args.tag)
    rnd = random.Random(7)
    g = h.v.gfx
    prepared = {code | fx << 6 | fy << 7 for code, fx, fy in assets.coverage_shapes()}

    def holes(c):
        px = np.rot90(g.sprites[c], -1) != 0
        rows = [r for r in range(32) if px[r].any()]
        inner = any((~px[r] & (np.cumsum(px[r]) > 0) & (np.cumsum(px[r][::-1])[::-1] > 0)).any() for r in range(32))
        return 0 < len(rows) < 32 and inner
    codes = [c for c in range(64) if holes(c)]
    gen = sorted(cb for cb in prepared if (cb & 0x3F) in codes)
    rows = [c | f << 6 for c in codes for f in range(4) if (c | f << 6) not in prepared]
    print('codes with transparent rows and holes: %d; code bytes with generated code %d, on the row path %d' % (
        len(codes), len(gen), len(rows)))
    opaque = [c for c in range(256) if (g.chars[c] != 0).all()]
    clear = [c for c in range(256) if (g.chars[c] == 0).all()]
    partial = [c for c in range(256) if c not in opaque and c not in clear]

    def chars(density):
        """random characters: mostly transparent, some opaque and partial (the edge characters $5C-$5F too)"""
        out = bytearray()
        for _ in range(0x400):
            r = rnd.random()
            out.append(rnd.choice(clear) if r > density else rnd.choice(opaque) if r < density / 2 else
                       rnd.choice(partial + [0x5C, 0x5D, 0x5E, 0x5F]))
        return out
    ok = bad = 0

    def pick():
        return rnd.choice(gen if rnd.randrange(3) else rows)
    h.setup(chars(0.15), bg=1, pos=0x123, bank=0)
    steps = range(-34, 3) if not args.quick else (-33, -17, -9, -1, 0)
    for edge in ('left', 'right'):
        for dx in steps:
            X = dx if edge == 'left' else 224 - 32 - dx
            ents = {0x00: (pick(), rnd.randrange(32), X, 40 + rnd.randrange(20)),
                    0x04: (pick(), rnd.randrange(32), X, 120),
                    0x08: (pick(), rnd.randrange(32), X + (4 if edge == 'left' else -4), 190),
                    0x0C: (pick(), rnd.randrange(32), 100 + dx, 80),
                    0x10: (pick(), rnd.randrange(32), 103 + dx, 84)}          # (under the one before)
            for k, c in enumerate(gen[:4]):   # (generated shapes at every shift too)
                ents[0x40 + 4 * k] = (c, rnd.randrange(32), X + 3 * k, 150 + 9 * k)
            h.sprites(ents)
            h.setup(pos=rnd.randrange(2048))
            if h.check('%s edge, X %d' % (edge, X)):
                ok += 1
            else:
                bad += 1
    # MAME's wrap: sprites near the ends of find_minimum_y / _x (copies 256 pixels across, 256 lines up)
    for step in range(20 if not args.quick else 5):
        ents = {}
        for i in range(8):
            X = rnd.choice((rnd.randrange(-47, -30), rnd.randrange(-40, 224)))
            Y = rnd.choice((rnd.randrange(224, 256), rnd.randrange(0, 256)))
            ents[4 * i] = (pick(), rnd.randrange(32), X, Y)
        h.sprites(ents)
        h.setup(bg=step & 1, pos=rnd.randrange(2048))
        if h.check('wrap, step %d' % step):
            ok += 1
        else:
            bad += 1
    # 64 KB crossings: sprites on the lines of a buffer that cross a 64 KB boundary
    lines = set()
    for i in range(3):
        base = h.mem.r32(h.sym['buf_base'] + 4 * i)
        nxt = (base + 0x10000) & ~0xFFFF
        if nxt < base + (GUARD + 256) * LB:
            lines.add(((nxt - base) // LB) - GUARD)
    crossings = 0
    h.setup(bg=1)
    for line in sorted(lines):
        for k in range(0, 32, 5):
            ents = {}
            for i, X in enumerate((-5, 30, 77, 150, 200, 64)):
                ents[4 * i] = (pick(), rnd.randrange(32), X + k, max(0, min(255, line - k)))
            h.sprites(ents)
            for _ in range(3):                    # (each buffer in turn)
                crossings += 1
                if h.check('64 KB crossing, line %d' % (line - k)):
                    ok += 1
                else:
                    bad += 1
    print('64 KB crossings tried: %d pictures (lines %s)' % (crossings, sorted(lines)))
    # consecutive pictures: moving sprites, the background moving, the characters changing now and then
    for step in range(60 if not args.quick else 12):
        if step % 15 == 0:
            h.setup(chars(0.3 if step % 30 else 0.1))
        ents = {}
        for i in range(32):
            ents[4 * i] = (pick(), rnd.randrange(32), -30 + (i * 29 + step * 5) % 250, (i * 37 + step * 7) % 256)
        h.sprites(ents)
        h.setup(bg=0 if 40 <= step < 48 else 1, pos=(0x200 + step * 3) & 0x7FF, bank=1 if 20 <= step < 30 else 0)
        if h.check('sequence step %d' % step):
            ok += 1
        else:
            bad += 1
    print('sprite pixels compared: %d' % h.sprite_pixels)
    print('%s: %d pictures exact, %d differ' % ('PASS' if not bad else 'FAIL', ok, bad))
    return int(bad != 0)


if __name__ == '__main__':
    sys.exit(main())
