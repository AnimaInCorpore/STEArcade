"""Sprites at the picture's edges: Pac-Man's render_frame with Pengo's board (run/pengo_sim on Musashi with its
Blitter) against the reference renderer over pictures made up for it (games/pacman/tools/sprite_test.py's cases, with
the banks).

    python sprite_test.py [--quick] [--tag pengo_sim]

The Z80 block gets a tile map (random codes and colours), the sprite RAMs a list and the latch random banks (tiles and
sprites, colours, palette); render_frame draws it into a buffer; the test plays the VBL and compares the 224 x 274
picture (machine.Pengo.render_raw & 15, turned, the shown lines: tools/assets.py SHOWN), the buffer's palette bank and
the side bands (black: the edges lie on 16-pixel groups, clipping is exact):
  * sprites across the left and right edges at every pixel (every shift, inside and outside), flips, codes with
    transparent rows and holes, every transparency pattern (also the colours whose pen 0 is opaque), overlaps (entry
    0 on top); shapes with generated code (tools/assets.py: the coverage's) and without (the row path);
  * sprites whose rows cross a 64 KB boundary of a buffer (the row path: the generated code steps the low word);
  * sprites into the bands (lines 1-15 and 264-287: band_restore) and MAME's wrapped copy (the copy 256 lines up);
  * consecutive pictures: the sprites move and the banks change, so the buffers' damage is restored, all three
    buffers in turn, and the tiles drawn again in the other banks.
"""
from pathlib import Path
import argparse
import random
import sys
import numpy as np
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / 'engine')]
from machine68k import Register as R
from sim import Sim, TRAP1
from machine import Pengo, Gfx
from paths import ROOT, build_dir
from render_test import ste_picture, expected, LB
import assets

BUILD = build_dir('pengo')


class Harness:
    def __init__(self, tag):
        run = ROOT / 'run' / tag
        self.s = s = Sim(str(run / 'PENGO.PRG'), run_dir=run, ram_kib=16384)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(BUILD / (tag + '.map')).items()}
        self.mem, self.cpu = s.mem, s.cpu
        self.a6 = sym['g_block'] + 0x8000
        for a, x in ((0x9100, 0xCC), (0x9101, 0xB0), (0x9102, 0xFF), (0x9103, 0xFF)):
            self.mem.w8(self.addr(a), x)
        self.run_to({sym['sim_wait']})        # (booted: init_render done; the game's own state is overwritten)
        self.ref = Pengo()
        self.sprite_pixels = 0
        self.banks = set()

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

    def latch(self, gfx, ct, pal):
        r = self.ref
        r.latch[7], r.latch[6], r.latch[2] = gfx, ct, pal
        for b in range(8):
            self.mem.w8(self.addr(0x9040 + b), r.latch[b] | 0xFE * (b & 1))     # (the bits above bit 0: noise)

    def tiles(self, rnd):
        codes = bytes(rnd.randrange(256) for _ in range(0x400))
        colours = bytes(rnd.randrange(256) for _ in range(0x400))           # (bits 5-7: not decoded)
        self.ref.ram[0:0x400] = codes
        self.ref.ram[0x400:0x800] = colours
        self.mem.w_block(self.addr(0x8000), codes + colours)

    def sprites(self, ents):
        """ents: {entry 0-7: (code 0-63, colour 0-31, X, line, flip x, flip y)} (X: the picture column, line: the
        buffer line); the banks come from the latch"""
        r = self.ref
        for o in range(8):
            code, colour, X, line, fx, fy = ents.get(o, (0, 0, 100, 272, 0, 0))
            y = (239 - X) & 255
            x = (272 - line) & 255
            r.ram[0xFF0 + 2 * o] = (code << 2 | fy << 1 | fx) & 255
            r.ram[0xFF1 + 2 * o] = colour
            r.sprite2[2 * o], r.sprite2[2 * o + 1] = y, x
        self.mem.w_block(self.addr(0x8FF0), bytes(r.ram[0xFF0:0x1000]))
        self.mem.w_block(self.addr(0x9020), bytes(r.sprite2))

    def render(self):
        """render_frame once (returning to sim_render_ret), then the VBL's part; -> (the buffer drawn, its bank)"""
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
        return mem.r32(sym['buf_base'] + 4 * (ready - 1)), mem.r8(sym['buf_pal'] + ready - 1)

    def check(self, label):
        base, bank = self.render()
        got = ste_picture(self.mem, base)
        r = self.ref
        exp = expected(r)
        n = int((got[:, 48:272] != exp).sum())
        nb = int((got[:, :48] != 0).sum() + (got[:, 272:] != 0).sum())
        self.sprite_pixels += sum(1 for o in range(8) if r.ram[0xFF1 + 2 * o] & 31)
        self.banks.add((r.latch[7], r.latch[6], r.latch[2]))
        if n or nb or bank != r.latch[2]:
            ys, xs = np.nonzero(got[:, 48:272] != exp)
            print('%s: %d pixels differ, %d band pixels, palette bank %d (%d), first (display line, X) %s' % (
                label, n, nb, bank, r.latch[2], list(zip(ys[:4].tolist(), xs[:4].tolist()))))
            return False
        return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--quick', action='store_true')
    ap.add_argument('--tag', default='pengo_sim')
    args = ap.parse_args()
    h = Harness(args.tag)
    rnd = random.Random(7)
    g = Gfx()
    pats = assets.patterns(g)
    pa = assets.pa
    pat = {c: pa.colour_pattern(g, c, pats) for c in range(64)}
    by_pattern = {(b, p): [c & 31 for c in range(32 * b, 32 * b + 32) if pat[c] == p]
                  for b in (0, 1) for p in range(len(pats))}
    shift = pa.shape_shift(g)
    prepared = pa.coverage_shapes(g, BUILD, pats)    # (pattern << 9 | code << 2 | flip x << 1 | flip y)
    gen = sorted(prepared)

    def holes(code):
        px = np.rot90(g.sprites[code], -1) != 0
        rows = [r for r in range(16) if px[r].any()]
        inner = any((~px[r] & (np.cumsum(px[r]) > 0) & (np.cumsum(px[r][::-1])[::-1] > 0)).any() for r in range(16))
        return 0 < len(rows) < 16 and inner
    hole_codes = [c for c in range(128) if holes(c)]
    print('codes with transparent rows and holes: %d; shapes with generated code: %d; patterns %s' % (
        len(hole_codes), len(gen), pats))
    state = {'gfx': 0, 'ct': 0}

    def pick(gen_first=True):
        """-> (code, colour, flip x, flip y) in the latch's banks: a shape with generated code, or any (mostly the row
        path)"""
        gb, cb = state['gfx'], state['ct']
        if gen_first and rnd.randrange(3):
            mine = [sid for sid in gen if (sid >> 2 & 127) >> 6 == gb and by_pattern[(cb, sid >> shift)]]
            if mine:
                sid = rnd.choice(mine)
                return sid >> 2 & 63, rnd.choice(by_pattern[(cb, sid >> shift)]), sid >> 1 & 1, sid & 1
        p = rnd.choice([p for p in range(len(pats)) if by_pattern[(cb, p)]])
        codes = [c & 63 for c in hole_codes if c >> 6 == gb] + list(range(64))
        return rnd.choice(codes), rnd.choice(by_pattern[(cb, p)]), rnd.randrange(2), rnd.randrange(2)

    def ent(X, line, shape=None):
        code, colour, fx, fy = shape or pick()
        return code, colour, X, line, fx, fy
    ok = bad = 0

    def result(passed):
        nonlocal ok, bad
        if passed:
            ok += 1
        else:
            bad += 1

    def banks(gfx=None, ct=None, pal=None):
        state['gfx'] = rnd.randrange(2) if gfx is None else gfx
        state['ct'] = rnd.randrange(2) if ct is None else ct
        h.latch(state['gfx'], state['ct'], rnd.randrange(2) if pal is None else pal)
    h.tiles(rnd)
    steps = range(-18, 3) if not args.quick else (-17, -9, -1, 0)
    for edge in ('left', 'right'):
        for dx in steps:
            banks()
            X = dx if edge == 'left' else 224 - 16 - dx
            ents = {7: ent(X, 40 + rnd.randrange(20)), 6: ent(X, 120), 5: ent(X + (4 if edge == 'left' else -4), 200),
                    4: ent(100 + dx, 80), 3: ent(103 + dx, 84)}                  # (4 under 3)
            for k in range(3):                # (generated shapes at every shift too)
                ents[k] = ent(X + 3 * k, 150 + 20 * k, pick(True))
            h.sprites(ents)
            result(h.check('%s edge, X %d' % (edge, X)))
    # every transparency pattern in both colour banks, in both sprite banks
    for b in (0, 1):
        for gb in (0, 1):
            for p in range(len(pats)):
                if not by_pattern[(b, p)]:
                    continue
                banks(gb, b)
                ents = {o: ent(-8 + 31 * o, 30 + 29 * o, (rnd.randrange(64), rnd.choice(by_pattern[(b, p)]),
                                                         rnd.randrange(2), rnd.randrange(2))) for o in range(8)}
                h.sprites(ents)
                result(h.check('pattern %s, colour bank %d, sprite bank %d' % (pats[p], b, gb)))
    # 64 KB crossings: sprites on the lines of a buffer that cross a 64 KB boundary
    lines = set()
    for i in range(3):
        base = h.mem.r32(h.sym['buf_base'] + 4 * i)
        nxt = (base + 0x10000) & ~0xFFFF
        if nxt < base + 288 * LB:
            lines.add((nxt - base) // LB)
    crossings = 0
    for line in sorted(lines):
        for k in range(0, 16, 3):
            banks()
            L = min(max(line - k, 16), 255)
            ents = {o: ent(X + k, L) for o, X in enumerate((-5, 30, 77, 150, 215, 64))}
            h.sprites(ents)
            for _ in range(3):                    # (each buffer in turn)
                crossings += 1
                result(h.check('64 KB crossing, line %d' % L))
    print('64 KB crossings tried: %d pictures (lines %s)' % (crossings, sorted(lines)))
    # the bands and the wrap: sprites from line 1 into the top band, from 257 into the bottom band and beyond 264 (the
    # wrapped copy reaches the picture from 257 on)
    for step in range(30 if not args.quick else 6):
        banks()
        ents = {o: ent(rnd.randrange(-16, 224), rnd.choice((rnd.randrange(1, 24), rnd.randrange(257, 287),
                                                              rnd.randrange(1, 287)))) for o in range(8)}
        h.sprites(ents)
        result(h.check('bands, step %d' % step))
    # consecutive pictures: moving sprites, the banks changing now and then
    for step in range(60 if not args.quick else 12):
        if step % 9 == 0:
            banks()
        ents = {o: ent(-16 + (o * 29 + step * 5) % 240, 1 + (o * 37 + step * 7) % 272) for o in range(8)}
        h.sprites(ents)
        result(h.check('sequence step %d' % step))
    print('sprites drawn: %d; banks (gfx, colours, palette) seen: %s' % (h.sprite_pixels, sorted(h.banks)))
    print('%s: %d pictures exact, %d differ' % ('PASS' if not bad else 'FAIL', ok, bad))
    return int(bad != 0)


if __name__ == '__main__':
    sys.exit(main())
