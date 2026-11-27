"""Sprites at the picture's edges: render.s's render_frame (run/ladybug_sim on Musashi with its Blitter) against the
reference renderer, in the shown colours, over pictures made up for it.

    python sprite_test.py [--quick] [--tag ladybug_sim]

The Z80 block gets random tile maps (codes, colours: both character banks; the per-row scroll registers left 0, as the
game keeps them) and a sprite list (ladybug_video_device's blocks: a sprite at coarse y 16 k goes into block k, in a
block entry 0 is on top, a lower block over a higher one); render_frame draws it into a buffer; the test plays the VBL
and compares the 192 x 240 picture (machine.LadyBug.render_raw, turned, through the pen map) and the side bands
(black: the edges lie on 16-pixel groups, clipping is exact):
  * 16 x 16 sprites across the left (as far as the hardware places them: picture X -8) and right edges at every pixel
    (every shift, inside and outside), flips, images with transparent rows and holes, sprites overlapping; images with
    generated code (tools/assets.py sprite_programs: the coverage's shapes) and images without (the row path);
  * 8 x 8 sprites (all on the row path) at every shift and across the right edge;
  * sprites above and below the picture (the guard lines);
  * entries that are not shown (byte 0 bit 7 clear) and blocks cut short by a 0 byte;
  * sprites whose rows cross a 64 KB boundary of a buffer (the row path: the generated code steps the low word);
  * consecutive pictures: the sprites move and the tiles change, so the buffers' damage is restored, all three buffers
    in turn.
"""
from pathlib import Path
import argparse
import random
import sys
import numpy as np
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / 'engine')]
from machine68k import Register as R
from sim import Sim, TRAP1
from machine import LadyBug, Gfx, VIS_X0, VIS_X1, VIS_Y0, VIS_Y1
from paths import ROOT, build_dir
from render_test import ste_picture, LEFT, W, GUARD, LB
import assets

BUILD = build_dir('ladybug')


class Harness:
    def __init__(self, tag):
        run = ROOT / 'run' / tag
        self.s = s = Sim(str(run / 'LADYBUG.PRG'), run_dir=run, ram_kib=16384)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(BUILD / (tag + '.map')).items()}
        self.mem, self.cpu = s.mem, s.cpu
        self.a6 = sym['g_block'] + 0x8000
        self.mem.w8(self.addr(0x9002), 0xDF)
        self.mem.w8(self.addr(0x9003), 0xFF)
        self.run_to({sym['sim_wait']})        # (booted: init_render done; the game's own state is overwritten)
        self.ref = LadyBug()
        self.ref.gfx = Gfx()
        self.pmap = np.frombuffer((BUILD / 'lb_penmap.bin').read_bytes(), np.uint8)
        self.sprite_pixels = 0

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
        self.mem.w_block(self.addr(a), bytes(data))

    def tiles(self, vram):
        self.ref.vram[:] = vram
        self.poke(0xD000, vram)
        self.mem.w8(self.sym['tiles_all'], 0xFF)

    def sprites(self, sr):
        self.ref.spriteram[:] = sr
        self.poke(0x7000, sr)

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
        base = self.render()
        got = ste_picture(self.mem, base)
        raw = self.ref.render_raw()[VIS_Y0:VIS_Y1, VIS_X0:VIS_X1]
        exp = np.ascontiguousarray(self.pmap[raw].T[::-1])
        self.sprite_pixels += int((raw >= 32).sum())
        n = int((got[:, LEFT:LEFT + W] != exp).sum())
        nb = int((got[:, :LEFT] != 0).sum() + (got[:, LEFT + W:] != 0).sum())
        if n or nb:
            ys, xs = np.nonzero(got[:, LEFT:LEFT + W] != exp)
            print('%s: %d pixels differ, %d band pixels, first (y, x) %s' % (label, n, nb,
                                                                          list(zip(ys[:4].tolist(), xs[:4].tolist()))))
            return False
        return True


def sprite(image, colour, X, Y, flipx=False, flipy=False, shown=True):
    """a sprite at picture X, Y: image < 128 a 16 x 16 one (X -8 .. 199, Y -23 .. 232), else 8 x 8 (image - 128; X
    0 .. 207, Y -15 .. 240) -> (block, 4 bytes)"""
    big = image < 128
    ypos, xpos = (X + 40, 232 - Y) if big else (X + 32, 240 - Y)
    assert 0x20 <= ypos < 0xF0 and 0 <= xpos < 256, (image, X, Y)
    code = image << 2 if big else image - 128
    b0 = (0x80 if shown else 0) | (0x40 if big else 0) | (0x20 if flipx else 0) | (0x10 if flipy else 0) | (ypos & 15)
    return ypos >> 4, bytes((b0 or 1, code & 0xFF, ((code >> 4) & 0x10) | (colour & 15), xpos))


def sprite_ram(sprites, cut=()):
    """the sprites (each (block, bytes)) in their blocks in the order given (the first of a block on top); cut: blocks
    that get a 0 entry and then one more sprite (not shown: the block ends at the 0)"""
    sr = bytearray(0x400)
    fill = {}
    for blk, e in sprites:
        n = fill.get(blk, 0)
        if n >= 15:
            continue
        sr[blk * 64 + 4 * n:blk * 64 + 4 * n + 4] = e
        fill[blk] = n + 1
    for blk in cut:
        n = fill.get(blk, 0)
        if n <= 14:
            sr[blk * 64 + 4 * (n + 1):blk * 64 + 4 * (n + 2)] = bytes((0xC5, 0x10, 0x03, 0x80))
    return sr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--quick', action='store_true')
    ap.add_argument('--tag', default='ladybug_sim')
    args = ap.parse_args()
    h = Harness(args.tag)
    rnd = random.Random(7)
    g = h.ref.gfx
    prepared = {s for s, fx, fy in assets.coverage_shapes()}

    def holes(img):
        px = assets.turned(img) != 0
        n = px.shape[0]
        rows = [r for r in range(n) if px[r].any()]
        inner = any((~px[r] & (np.cumsum(px[r]) > 0) & (np.cumsum(px[r][::-1])[::-1] > 0)).any() for r in range(n))
        return 0 < len(rows) < n and inner
    big = [c for c in range(128) if holes(g.big[c])]
    gen = [c for c in big if c in prepared]
    rows = [c for c in big if c not in prepared] or [c for c in range(128) if c not in prepared]
    small = [128 + c for c in range(512) if g.small[c].any()]
    print('16 x 16 images with transparent rows and holes: %d (%d with generated code); row path images: %d; 8 x 8 '
          'images with pixels: %d' % (len(big), len(gen), len(rows), len(small)))

    def vram():
        v = bytearray(rnd.randrange(256) for _ in range(0x800))
        for r in range(32):
            v[((r & 3) << 5) | (r >> 2)] = 0          # (the per-row scroll registers: 0, as in the game)
        return v
    ok = bad = 0

    def pick():
        return rnd.choice(gen if rnd.randrange(3) else rows)

    def count(res):
        nonlocal ok, bad
        if res:
            ok += 1
        else:
            bad += 1
    h.tiles(vram())
    steps = range(-18, 9) if not args.quick else (-17, -9, -1, 0, 8)
    for edge in ('left', 'right'):
        for dx in steps:
            X = max(-8, dx) if edge == 'left' else W - 16 - dx
            sp = [sprite(pick(), rnd.randrange(16), X, 20 + rnd.randrange(20)),
                  sprite(pick(), rnd.randrange(16), X, 110, flipx=True),
                  sprite(pick(), rnd.randrange(16), min(199, X + (4 if edge == 'left' else -4)), 200, flipy=bool(dx & 1)),
                  sprite(pick(), rnd.randrange(16), 100 + dx, 80, flipx=bool(dx & 2), flipy=True),
                  sprite(pick(), rnd.randrange(16), 103 + dx, 84),           # (under the one before: the same block)
                  sprite(pick(), rnd.randrange(16), 100 + dx, 99, shown=False)]
            for k, c in enumerate(gen[:6]):   # (generated shapes at every shift too)
                sp.append(sprite(c, rnd.randrange(16), min(199, max(-8, X + 3 * k)), 130 + 15 * k, flipx=bool(k & 1)))
            sp.append(sprite(pick(), rnd.randrange(16), min(199, max(-8, X + 1)), -20 + (dx & 7)))   # (the guard lines)
            sp.append(sprite(pick(), rnd.randrange(16), min(199, max(-8, X + 2)), 230 - (dx & 3)))
            for k in range(4):                # 8 x 8 sprites (the row path)
                sx = (max(0, X + 5 * k) if edge == 'left' else min(207, X + 8 + 2 * k))
                sp.append(sprite(rnd.choice(small), rnd.randrange(16), sx, 150 + 20 * k - (dx & 15),
                                 flipx=bool(k & 1), flipy=bool(k & 2)))
            sp.append(sprite(rnd.choice(small), rnd.randrange(16), 50, 233 + (dx & 7)))
            sp.append(sprite(rnd.choice(small), rnd.randrange(16), 70, -15 + (dx & 7)))
            h.sprites(sprite_ram(sp, cut=(5, 8)))
            count(h.check('%s edge, X %d' % (edge, X)))
    # 64 KB crossings: sprites on the lines of a buffer that cross a 64 KB boundary
    lines = set()
    for i in range(3):
        base = h.mem.r32(h.sym['buf_base'] + 4 * i)
        nxt = (base + 0x10000) & ~0xFFFF
        if nxt < base + (GUARD + 240) * LB:
            lines.add(((nxt - base) // LB) - GUARD)
    crossings = 0
    for line in sorted(lines):
        for k in range(0, 16, 3):
            sp = []
            for i, X in enumerate((-5, 30, 77, 150, 185, 64)):
                sp.append(sprite(pick(), rnd.randrange(16), min(199, X + k), min(232, max(-23, line - k)), flipy=bool(i & 1)))
            sp.append(sprite(rnd.choice(small), rnd.randrange(16), 100 + k, min(240, max(-15, line - k // 2))))
            h.sprites(sprite_ram(sp))
            for _ in range(3):                    # (each buffer in turn)
                crossings += 1
                count(h.check('64 KB crossing, line %d' % (line - k)))
    print('64 KB crossings tried: %d pictures (lines %s)' % (crossings, sorted(lines)))
    # consecutive pictures: moving sprites over changing tiles
    v = vram()
    for step in range(60 if not args.quick else 12):
        for _ in range(40):
            i = rnd.randrange(0x800)
            if (i & 0x3FF) >= 0x80:
                v[i] = rnd.randrange(256)
        h.ref.vram[:] = v
        h.poke(0xD000, v)
        h.mem.w8(h.sym['tiles_all'], 0xFF)
        sp = []
        for n in range(80):
            if (n + step) % 3 == 0:
                continue
            if n % 5 == 4:
                img = rnd.choice(small)
                X, Y = (n * 29 + step * 5) % 208, -15 + (n * 37 + step * 7) % 256
            else:
                img = pick()
                X, Y = -8 + (n * 29 + step * 5) % 208, -23 + (n * 37 + step * 7) % 256
            sp.append(sprite(img, rnd.randrange(16), X, Y, flipx=bool(n & 1), flipy=bool(n & 2)))
        h.sprites(sprite_ram(sp))
        count(h.check('sequence step %d' % step))
    print('sprite pixels compared: %d' % h.sprite_pixels)
    print('%s: %d pictures exact, %d differ' % ('PASS' if not bad else 'FAIL', ok, bad))
    return int(bad != 0)


if __name__ == '__main__':
    sys.exit(main())
