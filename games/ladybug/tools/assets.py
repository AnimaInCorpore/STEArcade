"""The STE port's graphics and colours (build/ladybug/, ROM-derived: never committed).

    python tools/assets.py

The picture is turned as MAME's ROT270 turns it (machine.LadyBug.render_rgb): picture pixel (X, Y), X 0-191, Y 0-239,
is the arcade's raw pixel (x = 247 - Y, y = 32 + X); a turned image T[row][col] = raw[col][n - 1 - row] (np.rot90 by
+90 degrees).
* lb_tiles.bin: the 512 characters turned: 8 rows, a row two longs (the pens' bit 0 in each of the four bytes, then
  bit 1; the leftmost pixel the MSB of each byte): 64 bytes a character, so a row's four STE planes come from long
  operations (render.s tile_conv).
* lb_spr.bin: the 640 sprite images (shape s: the 128 of 16 x 16, then the 512 of 8 x 8 as 128 + code) turned,
  unflipped: 16 rows, a row two words (the pens' bit 0, then bit 1), then the same 16 rows with each row's bits
  reversed (raw flip y): 128 bytes an image.  An 8 x 8 image fills rows 0-7, bits 15-8 (its reversal stays there).
  Raw flip x reverses the image's rows (16, or 8).
* lb_assets.s: lb_pal (16 STE colours), lb_cpen (32 bytes: character pen -> colour index), lb_spen (64 bytes: sprite
  colour * 4 + pen -> colour index), the sprite shapes' generated code (engine/sprite_programs.py) for the coverage's
  shapes (shape << 2 | flip x << 1 | flip y).
* lb_order.bin, lb_sstream.bin: the shapes' row orders and end mask streams.

Colours: the arcade's 32 PROM colours are 20 different ones, 17 of them seen in the coverage (ref/cover.py's pen
counts, every 16th frame of the 13 seeds): black and 15 from the shared default fitter, flat (engine/palette_native.py,
docs/colours.md).
"""
from pathlib import Path
import collections
import pickle
import sys
import numpy as np
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / 'engine')]
from machine import Gfx
from paths import build_dir
import sprite_programs as sp
import palette_native as pn

BUILD = build_dir('ladybug')
NSHAPES = 640                     # 128 big + 512 small images


def ste_word(c):
    conv = lambda n: ((n >> 1) & 7) | ((n & 1) << 3)
    r, g, b = (int(v) // 17 for v in c)
    return (conv(r) << 8) | (conv(g) << 4) | conv(b)


def covers():
    files = sorted(BUILD.glob('cover[0-9]*.pkl'))
    if not files:
        raise SystemExit('no build/ladybug/cover<seed>.pkl: run ref/cover.py first (port.py cover ladybug)')
    return [pickle.loads(f.read_bytes()) for f in files]


def histogram(data=None):
    h = collections.Counter()
    for d in data or covers():
        h.update(d['pens'])
    return h


def palette(g=None, data=None):
    """-> (16 colours, pen map [96])"""
    g = g or Gfx()
    pens = g.rgb[:96].astype(int)
    cols, pairs = pn.prom('ladybug', histogram(data), pens, lambda p: p >= 32)
    return [tuple(map(int, c)) for c in cols], pairs >> 4


def turned(img):
    """T[row][col] = img[col][n - 1 - row] (ROT270)"""
    return np.rot90(img, 1)


def rows_bits(img, width):
    out = []
    for r in range(img.shape[0]):
        w = [0, 0]
        for c in range(img.shape[1]):
            for bit in (0, 1):
                w[bit] |= ((int(img[r, c]) >> bit) & 1) << (width - 1 - c)
        out.append(w)
    return out


def turned_tiles(g):
    """the 512 characters: 8 rows of (bit 0 in 4 bytes, bit 1 in 4 bytes)"""
    out = bytearray()
    for code in range(512):
        for b0, b1 in rows_bits(turned(g.chars[code]), 8):
            out += bytes((b0,) * 4 + (b1,) * 4)
    return bytes(out)


def image(g, s):
    """shape s's raw image (16 x 16 or 8 x 8)"""
    return g.big[s] if s < 128 else g.small[s - 128]


def turned_sprites(g):
    out = bytearray()
    for s in range(NSHAPES):
        t = turned(image(g, s))
        n = t.shape[0]
        for img in (t, t[:, ::-1]):
            rows = rows_bits(img, 16) + [[0, 0]] * (16 - n)
            for w0, w1 in rows:
                out += w0.to_bytes(2, 'big') + w1.to_bytes(2, 'big')
    return bytes(out)


def shape_masks(g, s, fx, fy):
    """the turned image's 16 row masks for the raw flips (flip x: the rows reversed; flip y: the bits); an 8 x 8 image
    in rows 0-7, bits 15-8"""
    t = turned(image(g, s))
    if fx:
        t = t[::-1]
    if fy:
        t = t[:, ::-1]
    n = t.shape[0]
    return [sum(1 << (15 - c) for c in range(n) if t[r, c]) for r in range(n)] + [0] * (16 - n)


def coverage_shapes(data=None):
    seen = collections.Counter()
    for d in data or covers():
        for (big, code, color, fx, fy), n in d['sprites'].items():
            seen[(code if big else 128 + code, int(fx), int(fy))] += n
    return sorted(seen)


def sprite_programs(g, data=None):
    """engine/sprite_programs.py for the coverage's shapes (s << 2 | flip x << 1 | flip y): lb_shapes, the generated
    code (shp_*), the records (shr_*); the end mask streams -> lb_sstream"""
    shapes = {s << 2 | fx << 1 | fy: shape_masks(g, s, fx, fy) for s, fx, fy in coverage_shapes(data)}
    lines, stream, stats = sp.programs(shapes, NSHAPES * 4, table='lb_shapes', stream_sym='lb_sstream')
    print('generated code: %(routines)d routines (%(code_lines)d lines) for %(shapes)d shapes x 16 shifts x 3 clips; '
          'stream blocks %(stream_blocks)d, %(stream_bytes)d bytes' % stats)
    return lines, stream


def row_orders(g):
    """lb_order: per shape 16 bytes: the opaque rows in bake order (grouped by mask), $FF after the last"""
    return sp.order_table([shape_masks(g, s, fx, fy) for s in range(NSHAPES) for fx in (0, 1) for fy in (0, 1)], 16)


def build():
    g = Gfx()
    data = covers()
    cols, pmap = palette(g, data)
    (BUILD / 'lb_tiles.bin').write_bytes(turned_tiles(g))
    (BUILD / 'lb_spr.bin').write_bytes(turned_sprites(g))
    (BUILD / 'lb_order.bin').write_bytes(row_orders(g))
    progs, stream = sprite_programs(g, data)
    (BUILD / 'lb_sstream.bin').write_bytes(stream)
    lines = ['; generated by games/ladybug/tools/assets.py: the colours and pen maps, the sprite shapes\' code',
             '\tsection data,data',
             'lb_pal:\tdc.w ' + ','.join('$%03X' % ste_word(c) for c in cols), 'lb_cpen:']
    lines += ['\tdc.b ' + ','.join(str(int(x)) for x in pmap[i:i + 16]) for i in range(0, 32, 16)]
    lines += ['lb_spen:']
    lines += ['\tdc.b ' + ','.join(str(int(x)) for x in pmap[32 + i:32 + i + 16]) for i in range(0, 64, 16)]
    lines += ['\teven'] + progs + ['\tsection data,data']
    (BUILD / 'lb_assets.s').write_text('\n'.join(lines) + '\n')
    (BUILD / 'lb_penmap.bin').write_bytes(bytes(int(x) for x in pmap))
    (BUILD / 'lb_colours.bin').write_bytes(bytes(c for col in cols for c in col))
    h = histogram(data)
    pens = g.rgb[:96].astype(float)
    err = np.abs(np.array(cols, float)[pmap] - pens)
    w = np.array([h.get(p, 0) for p in range(96)], float)
    print('colours', cols)
    print('mean error a channel (weighted by pixels): %.2f' % ((err.mean(1) * w).sum() / max(w.sum(), 1)))
    worst = sorted(((err[p].max(), p) for p in range(96) if w[p] > 0), reverse=True)[:6]
    print('worst pens (max channel error, pen, rgb -> ste):', [(int(e), p, tuple(int(x) for x in pens[p]),
                                                               cols[pmap[p]]) for e, p in worst])


if __name__ == '__main__':
    build()
