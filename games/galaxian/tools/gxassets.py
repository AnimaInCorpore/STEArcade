"""The Galaxian family's STE graphics and colours (build/<game>/, ROM-derived: never committed), for gxrender.s.

    python tools/gxassets.py galaxian|scramble|frogger

The picture is turned as MAME's ROT90 turns it: picture pixel (X, Y), X 0-223, Y 0-255, is the arcade's raw pixel
(x = Y, y = 239 - X); a turned image T[row][col] = raw[n - 1 - col][row].
* gx_spr.bin: the 64 sprites turned, unflipped: 16 rows, a row four words (the pens' bits 0-3, 2 and 3 zero; the
  leftmost pixel the MSB), then the same 16 rows with the bits reversed (MAME's flip y): 256 bytes a sprite.  MAME's
  flip x (object RAM bit 6) reverses the rows.
* gx_tiles.bin: the 256 tiles turned: 8 rows, a row four bytes (the pens' bits 0-3): 32 bytes a tile (a raw tile
  column is a turned row, the raw rows from the bottom up its pixels from the left).
* gx_assets.s: gx_pal (16 STE colours), gx_tpen (32 bytes: colour * 4 + pen -> STE index, $FF for pen 0: the band's
  background), gx_spen (256 bytes: colour * 16 + pen -> STE index, $FF for pen 0: transparent), gx_colmap (8 bytes:
  the colour code -> its PROM colour: Frogger rotates the bits), gx_bgidx (the backgrounds' STE indices), GX_WHITE /
  GX_YELLOW (the bullets), gx_starcol (64 bytes: a star colour's STE index), the generated sprite code
  (engine/sprite_programs.py: gx_shapes, shape = code << 2 | flip x << 1 | flip y, the coverage's shapes), gx_order.bin
  (per shape the opaque rows grouped by mask, 16 bytes), gx_sstream.bin (the end mask streams).
* gx_stars.bin (Galaxian): the period's stars in the generator's order: the step (long), the colour's STE index * 4
  (word); no two are on consecutive steps (the pixel would show the second clock's: checked).
* gx_stars2.bin (Scramble): per blink state (gx_s2_offs) the count and the pixels of the stars (the star field does
  not move): 4 x (picture line Y = raw x), 4 x (raw line y - 16: st_col's entry), 4 x the STE index.
* gx_penmap.bin: the reference's pens (gxboard: 0-31 PROM, 32-95 stars, the bullets and backgrounds) -> STE index.

Colours (docs/colours.md, "exact where it fits"): the PROM's 32 pens hold 10-14 colours; with the backgrounds and the
bullets every game fits the STE's 16, one index per colour (rounded to the STE's 4 bits a gun).  Index 0 is the
background black; a second black ("opaque black", GX_OBLACK) is the PROM's black on a tile or sprite pixel, so the stars
(drawn on index 0 only) stay behind it.  The stars' 64 colours take the nearest of the others (Oklab).
"""
from pathlib import Path
import collections
import pickle
import sys
import numpy as np
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / 'engine')]
from gxboard import Video, VideoState, star_list, P_STAR, P_WHITE, P_YELLOW, P_BLACK, P_SCRBLUE, P_FROGBLUE, NPENS
from paths import build_dir
import sprite_programs as sp
import palette_quantize as PQ


def coverage(game):
    pens, sprites = collections.Counter(), collections.Counter()
    for f in sorted(build_dir(game).glob('cover[0-9]*.pkl')):
        d = pickle.loads(f.read_bytes())
        pens.update(d.get('pens', {}))
        sprites.update(d.get('sprites', {}))
    return pens, sprites


def ste_level(v):
    return int(round(int(v) * 15 / 255))


def ste_rgb(c):
    return tuple(ste_level(v) * 17 for v in c)


def ste_word(c):
    w = 0
    for v in c:
        n = ste_level(v)
        w = (w << 4) | ((n >> 1) | ((n & 1) << 3))
    return w


def palette(game, v=None):
    """-> (16 STE colours as 8-bit RGB, the pen map [NPENS], the opaque black's index or None)"""
    v = v or Video(game)
    pens, _ = coverage(game)
    stars = game != 'frogger'
    cols = [(0, 0, 0)]
    order = []
    for p in range(32):
        if p & 3:
            order.append(p)
    extra = {'galaxian': [P_WHITE, P_YELLOW], 'scramble': [P_YELLOW, P_SCRBLUE], 'frogger': [P_FROGBLUE]}[game]
    for p in extra + [P_WHITE, P_YELLOW]:
        if p not in extra and not pens.get(p):
            continue                                 # (a bullet colour the game never shows)
        order.append(p)
    idx = {}
    oblack = None
    for p in order:
        c = ste_rgb(v.pens[p])
        if c == (0, 0, 0) and p < 32:
            if not stars:
                idx[p] = 0
                continue
            if oblack is None:
                oblack = len(cols)
                cols.append((0, 0, 0))
            idx[p] = oblack
            continue
        if c not in cols[1:] or cols.index(c) == oblack:
            cols.append(c)
        idx[p] = max(i for i, x in enumerate(cols) if x == c and i != 0 and i != oblack)
    assert len(cols) <= 16, '%s: %d colours' % (game, len(cols))
    pmap = np.zeros(NPENS, np.uint8)
    for p, i in idx.items():
        pmap[p] = i
    pmap[P_BLACK] = 0
    lit = [i for i in range(len(cols)) if i != 0 and i != oblack]
    lab = PQ.oklab(np.array([cols[i] for i in lit], float))
    for s in range(64):
        d = ((PQ.oklab(np.array([v.pens[P_STAR + s]], float)) - lab) ** 2).sum(1)
        pmap[P_STAR + s] = lit[int(d.argmin())]
    cols += [(0, 0, 0)] * (16 - len(cols))
    return cols, pmap, oblack


def turned(img):
    return np.rot90(img, -1)


def plane_words(img, width):
    out = []
    for r in range(img.shape[0]):
        w = [0, 0, 0, 0]
        for c in range(width):
            for bit in range(4):
                w[bit] |= ((int(img[r, c]) >> bit) & 1) << (width - 1 - c)
        out.append(w)
    return out


def turned_sprites(v):
    out = bytearray()
    for code in range(64):
        t = turned(v.sprites[code])
        for img in (t, t[:, ::-1]):
            for w in plane_words(img, 16):
                out += b''.join(x.to_bytes(2, 'big') for x in w)
    return bytes(out)


def turned_tiles(v):
    out = bytearray()
    for code in range(256):
        for w in plane_words(turned(v.tiles[code]), 8):
            out += bytes(w)
    return bytes(out)


def shape_masks(v, code, fx, fy):
    """the turned sprite's 16 row masks for MAME's flips (flip x: the rows reversed, flip y: the bits), pen 0
    transparent"""
    t = turned(v.sprites[code])
    if fx:
        t = t[::-1]
    if fy:
        t = t[:, ::-1]
    return [sum(1 << (15 - c) for c in range(16) if t[r, c]) for r in range(16)]


def shape_id(code, fx, fy):
    return code << 2 | int(fx) << 1 | int(fy)


def build(game):
    build = build_dir(game)
    v = Video(game)
    cols, pmap, oblack = palette(game, v)
    _, seen = coverage(game)
    (build / 'gx_spr.bin').write_bytes(turned_sprites(v))
    (build / 'gx_tiles.bin').write_bytes(turned_tiles(v))
    tpen = [0xFF if p & 3 == 0 else int(pmap[p]) for p in range(32)]
    spen = [0xFF] * 256
    for c in range(8):
        for p in range(1, 4):
            spen[16 * c + p] = int(pmap[4 * c + p])
    colmap = [v.colour(c) for c in range(8)]
    bgidx = [0, int(pmap[P_SCRBLUE]) if game == 'scramble' else int(pmap[P_FROGBLUE]) if game == 'frogger' else 0]
    lines = ['; generated by games/galaxian/tools/gxassets.py (%s): the colours, pen maps and sprite code' % game,
             '\tsection data,data',
             'gx_pal:\tdc.w ' + ','.join('$%03X' % ste_word(c) for c in cols),
             'gx_tpen:\tdc.b ' + ','.join(str(x) for x in tpen), 'gx_spen:']
    lines += ['\tdc.b ' + ','.join(str(x) for x in spen[i:i + 16]) for i in range(0, 256, 16)]
    lines += ['gx_colmap:\tdc.b ' + ','.join(str(x) for x in colmap),
              'gx_bgidx:\tdc.b ' + ','.join(str(x) for x in bgidx),
              'gx_starcol:\tdc.b ' + ','.join(str(int(pmap[P_STAR + s])) for s in range(64)), '\teven',
              'GX_WHITE = %d' % pmap[P_WHITE], 'GX_YELLOW = %d' % pmap[P_YELLOW],
              'GX_OBLACK = %d' % (oblack if oblack is not None else 0)]
    shapes = {}
    for (code, col, fx, fy) in seen:
        sid = shape_id(code, fx, fy)
        shapes.setdefault(sid, shape_masks(v, code, fx, fy))
    progs, stream, st = sp.programs(shapes, 256, table='gx_shapes', stream_sym='gx_sstream', prefix='gxs',
                                    record='gxr')
    print('generated code: %(routines)d routines (%(code_lines)d lines) for %(shapes)d shapes x 16 shifts x 3 clips; '
          'stream blocks %(stream_blocks)d, %(stream_bytes)d bytes' % st)
    order = sp.order_table([shape_masks(v, code, fx, fy) for code in range(64) for fx in (0, 1) for fy in (0, 1)], 16)
    (build / 'gx_order.bin').write_bytes(order)
    (build / 'gx_sstream.bin').write_bytes(stream)
    lines += progs + ['\tsection data,data']
    (build / 'gx_assets.s').write_text('\n'.join(lines) + '\n')
    (build / 'gx_penmap.bin').write_bytes(bytes(int(x) for x in pmap))
    (build / 'gx_colours.bin').write_bytes(bytes(c for col in cols for c in col))
    if game == 'galaxian':
        sl = star_list()
        ks = {k for k, _ in sl}
        out = bytearray()
        for k, c in sl:
            assert k + 1 not in ks             # (gxrender.s: the second clock's star would win)
            out += k.to_bytes(4, 'big') + (4 * int(pmap[P_STAR + c])).to_bytes(2, 'big')
        (build / 'gx_stars.bin').write_bytes(bytes(out))
        print('stars:', len(sl), 'pairs', sum(1 for k, _ in sl if k + 1 in ks))
    if game == 'scramble':
        out, offs = bytearray(), []
        for blink in range(4):
            st = VideoState()
            st.stars_on, st.blink = 1, blink
            ys, xs, clk, pen = v.star_field(st)
            pix = {}
            for i in sorted(range(len(ys)), key=lambda i: clk[i]):      # (the second clock's star wins)
                pix[(int(ys[i]), int(xs[i]))] = int(pen[i])
            offs.append(len(out))
            out += len(pix).to_bytes(2, 'big')
            for (y, x), pn in sorted(pix.items()):
                out += (4 * x).to_bytes(2, 'big') + (4 * (y - 16)).to_bytes(2, 'big') + (4 * int(pmap[pn])).to_bytes(2, 'big')
        (build / 'gx_stars2.bin').write_bytes(bytes(out))
        with (build / 'gx_assets.s').open('a') as fa:
            fa.write('gx_s2_offs:\tdc.w %s\n' % ','.join(str(o) for o in offs))
        print('blinking stars: %s pixels a state' % [int.from_bytes(out[o:o + 2], 'big') for o in offs])
    print('palette (as shown):', cols[:16], 'opaque black', oblack)


if __name__ == '__main__':
    build(sys.argv[1] if len(sys.argv) > 1 else 'galaxian')
