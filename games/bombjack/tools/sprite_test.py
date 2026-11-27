"""Sprites at the picture's edges: render.s's render_frame (run/bombjack_sim on Musashi with its Blitter) against the
reference renderer, in the shown colours, over pictures made up for it.

    python sprite_test.py [--quick] [--tag bombjack_sim]

The Z80 block gets a background (the latch: a stage picture), a palette RAM (the reference's at a frame of play), a
character map (random codes and colours), the sprite RAM a list and the control latches a range of 32 x 32 pairs;
render_frame draws it into a buffer; the test plays the VBL and compares the 224 x 256 picture
(machine.Video.render_raw, turned, through the pens' STE indices as render_test.py computes them) and the side bands
(black: the edges lie on 16-pixel groups, clipping is exact):
  * 16 x 16 and 32 x 32 sprites across the left and right edges at every pixel (every shift, inside and outside),
    flips, sprites overlapping (entry 8 on top); shapes with generated code (the coverage's) and shapes without (the
    row path); pen 0 is transparent inside the shapes too (holes);
  * sprites whose rows cross a 64 KB boundary of a buffer (the row path: the generated code steps the low word);
  * sprites at the picture's top and bottom (whole into the guard lines below);
  * consecutive pictures: the sprites move, so the buffers' damage is restored, all three buffers in turn; the
    palette RAM changes (a flashing colour: the sprite cache's variants).
"""
from pathlib import Path
import argparse
import random
import sys
import numpy as np
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / 'ref'),
                str(Path(__file__).resolve().parents[3] / 'engine')]
from machine68k import Register as R
from sim import Sim, TRAP1
from machine import Video, BombJackPort
from paths import ROOT, build_dir
from render_test import ste_picture, tables, pen_map
import assets
import cover

BUILD = build_dir('bombjack')
LB, PIC_TOP = 160, 10


class Harness:
    def __init__(self, tag):
        run = ROOT / 'run' / tag
        self.s = s = Sim(str(run / 'BOMBJACK.PRG'), run_dir=run, ram_kib=16384)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(BUILD / (tag + '.map')).items()}
        self.mem, self.cpu = s.mem, s.cpu
        self.a6 = sym['g_block'] + 0x8000
        for a, x in ((0xB100, 0), (0xB101, 0), (0xB102, 0xF0), (0xB104, 0xC0), (0xB105, 0x50)):
            self.mem.w8(self.a6 + a - 0x10000, x)
        self.run_to({sym['sim_wait']})        # (booted: init_render done; the game's own state is overwritten)
        self.v = Video()
        self.keymap, self.maps, _ = tables()
        self.zmem = bytearray(0x10000)
        self.bg, self.ctrl = 0, [0, 0]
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
        self.zmem[a:a + len(data)] = data
        self.mem.w_block(self.a6 + a - 0x10000, bytes(data))

    def latches(self, bg, ctrl):
        self.bg, self.ctrl = bg, list(ctrl)
        self.poke(0x9E00, bytes((bg,)))
        self.poke(0x9A00, bytes(ctrl))

    def sprites(self, ents):
        """ents: {entry 8-31: (code, attributes, y, x)}"""
        for n in range(32):
            self.poke(0x9800 + 4 * n, bytes(ents.get(n, (0, 0, 0, 0))))

    def render(self):
        """render_frame once (returning to sim_render_ret), then the VBL's part; -> the buffer drawn"""
        sym, mem, cpu = self.sym, self.mem, self.cpu
        mem.w8(sym['tiles_all'], 0xFF)        # (the character map as poked: every cell)
        mem.w8(sym['pal_dirty'], 0xFF)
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
        raw = self.v.render_raw(self.zmem, self.bg, self.ctrl)[16:240]

        class M:
            mem, bg = self.zmem, self.bg
        exp = np.ascontiguousarray(np.rot90(pen_map(M, self.keymap, self.maps)[raw], -1))
        n = int((got[:, 48:272] != exp).sum())
        nb = int((got[:, :48] != 0).sum() + (got[:, 272:] != 0).sum())
        if n or nb:
            ys, xs = np.nonzero(got[:, 48:272] != exp)
            print('%s: %d pixels differ, %d band pixels, first (y, x) %s' % (label, n, nb,
                                                                          list(zip(ys[:4].tolist(), xs[:4].tolist()))))
            return False
        return True


def entry(spec, X, Y):
    """(code, attributes, y, x) of a sprite spec (large, code, colour, flip x, flip y) at picture X, Y: x byte = Y, y
    byte = X + 17"""
    large, code, colour, fx, fy = spec
    return (code & 255, (0x40 if fx else 0) | (0x80 if fy else 0) | colour & 15, (X + 17) & 255, Y & 255)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--quick', action='store_true')
    ap.add_argument('--tag', default='bombjack_sim')
    args = ap.parse_args()
    h = Harness(args.tag)
    rnd = random.Random(7)
    # a palette RAM of play (the reference after 1000 frames of ref/cover.py's seed 4: stage colours, sprites)
    m = BombJackPort(*cover.dsw(4))
    r2, st = random.Random(4), {}
    for f in range(1000):
        m.system, m.p1, m.p2 = cover.inputs(f, r2, st)
        cover.cheats(4, f, m, st)
        m.run_frame_port()
    h.poke(0x9C00, m.mem[0x9C00:0x9D00])
    h.latches(m.bg | 0x10, (0, 0))
    prepared = set(assets.coverage_shapes())
    colours = [0, 4, 11, 5, 13, 14, 15, 9]
    gen16 = [(0, sid >> 2, rnd.choice(colours), sid >> 1 & 1, sid & 1) for sid in sorted(prepared) if sid < 1024]
    row16 = [(0, code, rnd.choice(colours), fx, fy) for code in range(256) for fx in (0, 1) for fy in (0, 1)
             if (code << 2 | fx << 1 | fy) not in prepared]
    big = [(1, (sid - 1024) >> 3, rnd.choice(colours), (sid - 1024) >> 2 & 1, (sid - 1024) >> 1 & 1)
           for sid in sorted(prepared) if sid >= 1024 and not sid & 1]
    bigrow = [(1, code, rnd.choice(colours), fx, fy) for code in range(64) for fx in (0, 1) for fy in (0, 1)
              if 1024 + (code << 3 | fx << 2 | fy << 1) not in prepared]
    print('sprite specs: 16x16 %d generated, %d row path; 32x32 %d generated, %d row path' % (
        len(gen16), len(row16), len(big), len(bigrow)))

    def pick(large=False):
        if large:
            return rnd.choice(big if rnd.randrange(2) else bigrow)
        return rnd.choice(gen16 if rnd.randrange(3) else row16)

    def chars():
        h.poke(0x9000, bytes(rnd.choice((0, 0, rnd.randrange(256))) for _ in range(0x400)))
        h.poke(0x9400, bytes(rnd.randrange(32) for _ in range(0x400)))
    ok = bad = 0
    chars()
    # large pairs: entries 20-27 (pairs 10-13: lo 9 < pair <= hi 13)
    h.latches(h.bg, (9, 13))
    large_entries = (20, 22, 24, 26)
    steps = range(-34, 3) if not args.quick else (-32, -17, -16, -9, -1, 0)
    for edge in ('left', 'right'):
        for dx in steps:
            X = dx if edge == 'left' else 224 - 16 - dx
            XL = dx if edge == 'left' else 224 - 32 - dx
            ents = {31: entry(pick(), X, 40 + rnd.randrange(20)), 30: entry(pick(), X, 120),
                    29: entry(pick(), X + (4 if edge == 'left' else -4), 200), 28: entry(pick(), 100 + dx, 80),
                    18: entry(pick(), 103 + dx, 84), 8: entry(pick(), 50, 30)}
            for k, e in enumerate(large_entries):
                ents[e] = entry(pick(True), XL + 3 * k, 150 + 25 * k)
            for k in range(6):                   # (generated shapes at every shift too)
                ents[9 + k] = entry(gen16[(k * 7 + dx) % len(gen16)], X + 3 * k, 5 + 22 * k)
            h.sprites(ents)
            if h.check('%s edge, X %d' % (edge, X)):
                ok += 1
            else:
                bad += 1
    # 64 KB crossings: sprites on the lines of a buffer that cross a 64 KB boundary
    lines = set()
    for i in range(3):
        base = h.mem.r32(h.sym['buf_base'] + 4 * i)
        nxt = (base + 0x10000) & ~0xFFFF
        if nxt < base + (PIC_TOP + 256) * LB:
            lines.add(((nxt - base) // LB) - PIC_TOP)
    crossings = 0
    for line in sorted(lines):
        for k in range(0, 32, 5):
            ents = {}
            for i, X in enumerate((-5, 30, 77, 150, 200, 64)):
                ents[31 - i] = entry(pick(), X + k % 16, max(0, line - k % 16))
            for i, e in enumerate(large_entries):
                ents[e] = entry(pick(True), 20 + 50 * i, max(0, line - k))
            h.sprites(ents)
            for _ in range(3):                    # (each buffer in turn)
                crossings += 1
                if h.check('64 KB crossing, line %d' % (line - k)):
                    ok += 1
                else:
                    bad += 1
    print('64 KB crossings tried: %d pictures (lines %s)' % (crossings, sorted(lines)))
    # the top and bottom: whole sprites into the guard lines
    for step in range(20 if not args.quick else 4):
        ents = {}
        for n in range(8, 32):
            Y = rnd.choice((rnd.randrange(0, 16), rnd.randrange(224, 256)))
            ents[n] = entry(pick(n in large_entries), rnd.randrange(-32, 224), Y)
        h.sprites(ents)
        if h.check('top / bottom, step %d' % step):
            ok += 1
        else:
            bad += 1
    # consecutive pictures: moving sprites over a changing character map, a flashing colour
    pal = bytearray(h.zmem[0x9C00:0x9D00])
    for step in range(60 if not args.quick else 12):
        if step % 20 == 0:
            chars()
        pal[2 * 33] = (0x04, 0x08, 0x0C, 0x0F, 0x00)[step % 5]          # (pen 33: sprite colour 4's red, flashing)
        pal[2 * 90] = rnd.randrange(256)                                  # (colour 11)
        h.poke(0x9C00, pal)
        ents = {}
        for n in range(8, 32):
            ents[n] = entry(pick(n in large_entries), -32 + (n * 29 + step * 5) % 256, (n * 37 + step * 7) % 256)
        h.sprites(ents)
        if h.check('sequence step %d' % step):
            ok += 1
        else:
            bad += 1
    print('%s: %d pictures exact, %d differ' % ('PASS' if not bad else 'FAIL', ok, bad))
    return int(bad != 0)


if __name__ == '__main__':
    sys.exit(main())
