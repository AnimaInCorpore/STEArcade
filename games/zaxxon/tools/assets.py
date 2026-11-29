"""The STE port's graphics and colours (build/zaxxon/, ROM-derived: never committed).

    python tools/assets.py [--check]

The picture is turned as MAME's ROT90 turns it: picture pixel (X, Y), X 0-223, Y 0-255, is the raw pixel
(x = Y, y = 239 - X).

* zx_strip.bin: the background, sheared and turned once for all positions.  MAME's draw_background reads, for raw line
  y and column x, pixmap row r = (y - 2 pos) & 4095 at column (x + $3F - (y >> 1)) & 255 (pos: the 11-bit position).
  With y = 239 - X that is V[(Y - pos) & 255][(X + 2 pos + 3856) & 4095] for the strip
  V[v][k] = pixmap[4095 - k][(v + $3F - ((4095 - k) >> 1)) & 255]: a window of 224 x 256 at
  (kx, ky) = ((2 pos + 3856) & 4095, -pos & 255), the lines wrapping at 256 (render.s takes line (Y + ky) & 255).
  256 lines of 4352 pixels (the first 256 again after the 4096: no wrap inside a line), 272 groups of four plane
  words a line (2176 bytes), the pixels' STE colour indices (zx_bgidx: the same for both colour banks).
* zx_chars.bin: the 256 characters turned: 8 rows (picture Y), a row two bytes (the pixels' bit 0, then bit 1; the
  leftmost pixel the MSB).
* zx_spr.bin: the 64 sprites turned, unflipped: 32 rows, a row three longs (the pixels' bits 0-2; the leftmost
  pixel the MSB), then the same 32 rows with the bits reversed (MAME's flip y): 768 bytes a sprite.  MAME's flip x
  (code bit 6) reverses the rows.
* zx_assets.s: the two palettes (zx_pal0, zx_pal1: background colour bank 0 / 1), zx_spen (256: sprite pen ->
  index), zx_cpen (2 x 16 x 4: character bank, colour code, pixel -> index), zx_cellcol (1024: a cell's colour code,
  the PROM u72 at sx + 32 (sy / 4)), zx_sy / zx_sx (256 each: MAME's find_minimum_y / _x), the sprite halves' generated
  code (engine/sprite_programs.py: shapes code << 3 | flip x << 2 | flip y << 1 | half, the coverage's), zx_order.bin.

Colours: 16 slots, each a pair (bank 0's colour, bank 1's colour), black fixed; a weighted k-means in Oklab over the
pairs: the background pixmap's values (bank 0 and bank 1 colour, weighted by the coverage's share of each bank), the
sprites' pens (the coverage's draws) and the characters' (each both banks' same colour, the sprites at 8x as the default
fitter weights them), counts compressed by the default fitter's power 0.75 and chroma bonus; snapped to 4 bits a gun.
One index per background value, sprite pen and character pen, for both banks: a bank switch is a palette switch.
"""
from pathlib import Path
import collections
import pickle
import sys
import numpy as np
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / 'engine')]
from machine import Gfx, SPRITE_Y, SPRITE_X, load, PROMS, Video
from paths import build_dir
import palette_quantize as pq
import sprite_programs as sp

BUILD = build_dir('zaxxon')
STRIP_W = 4096 + 256
STRIP_GROUPS = STRIP_W // 16
BG_SLOTS = 8                       # palette slots of the background's (bank 0, bank 1) pairs


def coverage():
    sprites, banks = collections.Counter(), collections.Counter()
    for f in sorted(BUILD.glob('cover[0-9]*.pkl')):
        d = pickle.loads(f.read_bytes())
        sprites.update(d['sprites'])
        for k, v in d['banks'].items():
            banks[k] += sum(v.values())
    return sprites, banks


def fit(g):
    """-> (pal0, pal1: 16 RGB each, multiples of 17), bgidx (pixmap value -> index), pen index (256: sprite pens),
    char index ([bank][code][pixel])"""
    rgb = g.rgb[:256].astype(int)
    sprites, banks = coverage()
    total = banks[(1, 0)] + banks[(1, 128)]
    wb = np.array([max(banks[(1, 0)], 1), max(banks[(1, 128)], 1)], float) / max(total, 1)
    wb = np.sqrt(wb / wb.max())                               # (bank 1 shows in ~3% of the background's pictures)
    vals, cnt = np.unique(g.pixmap, return_counts=True)
    items, weights, kinds = [], [], []
    for v, n in zip(vals, cnt):
        items.append((rgb[v], rgb[v + 128]))
        weights.append(float(n) ** pq.FREQUENCY_POWER)
        kinds.append(('bg', int(v)))
    spen = collections.Counter()
    for (cb, col), n in sprites.items():
        if cb == 0xFF:
            continue
        tile = g.sprites[cb & 0x3F]
        pix, pc = np.unique(tile[tile != 0], return_counts=True)
        for p, c in zip(pix, pc):
            spen[(col & 0x1F) * 8 + int(p)] += n * int(c)
    for p, n in spen.items():
        items.append((rgb[p], rgb[p]))
        weights.append(pq.SPRITE_WEIGHT * float(n) ** pq.FREQUENCY_POWER)
        kinds.append(('spr', p))
    codes = sorted(set(np.frombuffer(g.color_codes, np.uint8) & 0x0F))
    big = max(weights)
    for bank in (0, 1):
        for c in codes:
            for pix in (1, 2, 3):
                p = bank * 0x80 + c * 8 + pix
                items.append((rgb[p], rgb[p]))
                weights.append(big * (1 if bank == 0 else .05))   # (text flat and exact; bank 1: the test mode)
                kinds.append(('chr', p))
    lab = np.array([np.concatenate([pq.oklab(a), pq.oklab(b)]) for a, b in items])
    chroma = np.sqrt((lab[:, 1:3] ** 2).sum(1))
    w = np.array(weights) * (1 + pq.CHROMA_GAIN * chroma ** 2 / (chroma ** 2 + .1 ** 2))
    isbg = np.array([k[0] == 'bg' for k in kinds])

    def dist(a, b):
        return ((a[:, None, :] - b[None, :, :]) ** 2).sum(2)

    def kmeans(sel, slots, fixed):
        """weighted k-means of the selected items into `slots` new centres beside the fixed ones (farthest first)"""
        x, wx = lab[sel], w[sel]
        cen = list(fixed)
        while len(cen) < len(fixed) + slots:
            d = dist(x, np.array(cen)).min(1) * wx
            cen.append(x[int(d.argmax())])
        cen = np.array(cen)
        for _ in range(60):
            a = dist(x, cen).argmin(1)
            for k in range(len(fixed), len(cen)):
                m = a == k
                if m.any():
                    cen[k] = (x[m] * wx[m, None]).sum(0) / wx[m].sum()
        return cen[len(fixed):]

    black = np.concatenate([pq.oklab((0, 0, 0)), pq.oklab((0, 0, 0))])
    # the background's pairs first (BG_SLOTS of their own), then the sprites' and the text's colours (the rest)
    bgc = kmeans(isbg, BG_SLOTS, [black])
    spc = kmeans(~isbg, 15 - BG_SLOTS, [black] + list(bgc))
    centres = np.array([black] + list(bgc) + list(spc))
    # back to RGB: each slot's members' weighted mean per bank, snapped to 4 bits a gun
    a = dist(lab, centres).argmin(1)
    pal = np.zeros((2, 16, 3))
    for k in range(1, 16):
        m = a == k
        if not m.any():
            continue
        for b in (0, 1):
            cols = np.array([items[i][b] for i in np.nonzero(m)[0]], float)
            pal[b, k] = (cols * w[m, None]).sum(0) / w[m].sum()
    pal = (np.round(pal / 17) * 17).clip(0, 255).astype(int)
    plab = np.concatenate([pq.oklab(pal[0]), pq.oklab(pal[1])], axis=1)
    a = dist(lab, plab).argmin(1)
    bgidx = np.zeros(256, np.uint8)
    pen = np.zeros(256, np.uint8)
    cidx = np.zeros((2, 16, 4), np.uint8)
    for (kind, p), k in zip(kinds, a):
        if kind == 'bg':
            bgidx[p] = k
    allpen = np.array([np.concatenate([pq.oklab(rgb[p]), pq.oklab(rgb[p])]) for p in range(256)])
    pen[:] = dist(allpen, plab).argmin(1)
    for bank in (0, 1):
        for c in range(16):
            for pix in range(4):
                cidx[bank, c, pix] = pen[bank * 0x80 + c * 8 + pix]
            cidx[bank, c, 0] = 0
    report(g, pal, bgidx, pen, kinds, items, w)
    return pal[0], pal[1], bgidx, pen, cidx


def report(g, pal, bgidx, pen, kinds, items, w):
    err = []
    for (kind, p), (c0, c1), wt in zip(kinds, items, w):
        k = bgidx[p] if kind == 'bg' else pen[p]
        e = max(np.abs(pal[0][k] - c0).max(), np.abs(pal[1][k] - c1).max() if kind == 'bg' else 0)
        err.append((e, kind, p, tuple(c0), tuple(c1), tuple(pal[0][k]), tuple(pal[1][k])))
    err.sort(reverse=True)
    print('palette 0:', [tuple(int(x) for x in c) for c in pal[0]])
    print('palette 1:', [tuple(int(x) for x in c) for c in pal[1]])
    print('worst (max channel error, layer, pen, bank 0 / 1 colour -> slot colours):')
    for e in err[:10]:
        print('  ', int(e[0]), e[1:])


def strip(g, bgidx):
    """V[v][k] (module docstring) as STE planes: 256 lines x STRIP_GROUPS groups x 4 words"""
    k = np.arange(STRIP_W) % 4096
    r = 4095 - k
    v = np.arange(256)
    cols = (v[:, None] + 0x3F - (r[None, :] >> 1)) & 255
    pix = g.pixmap[r[None, :], cols]                          # [256][STRIP_W] pixmap values
    idx = bgidx[pix]
    return planar(idx)


def planar(idx):
    """[lines][width] colour indices -> interleaved STE planes (big-endian words), width a multiple of 16"""
    h, w = idx.shape
    bits = ((idx[:, :, None] >> np.arange(4)[None, None, :]) & 1).astype(np.uint8)   # [h][w][plane]
    bits = bits.reshape(h, w // 16, 16, 4).transpose(0, 1, 3, 2)                       # [h][group][plane][16]
    words = np.packbits(bits, axis=-1, bitorder='big')                                 # [h][group][plane][2]
    return words.tobytes()


def turned_chars(g):
    """per code 8 rows (picture row j = native column j), a row: bit-0 byte, bit-1 byte; picture column i = native
    row 7 - i (the MSB i = 0)"""
    out = bytearray()
    for code in range(256):
        t = np.rot90(g.chars[code], -1)                       # T[j][i] = c[7 - i][j]
        for row in t:
            b0 = sum(((int(row[i]) >> 0) & 1) << (7 - i) for i in range(8))
            b1 = sum(((int(row[i]) >> 1) & 1) << (7 - i) for i in range(8))
            out += bytes((b0, b1))
    return bytes(out)


def turned_sprite(g, code, fx=0, fy=0):
    tile = g.sprites[code]
    if fx:
        tile = tile[:, ::-1]
    if fy:
        tile = tile[::-1, :]
    return np.rot90(tile, -1)                                 # T[j][i] = tile[31 - i][j]


def turned_sprites(g):
    out = bytearray()
    for code in range(64):
        t = turned_sprite(g, code)
        for img in (t, t[:, ::-1]):
            for row in img:
                for bit in range(3):
                    v = sum(((int(row[i]) >> bit) & 1) << (31 - i) for i in range(32))
                    out += v.to_bytes(4, 'big')
    return bytes(out)


def half_masks(g, code, fx, fy, half):
    t = turned_sprite(g, code, fx, fy)[:, 16 * half:16 * half + 16]
    return [sum(1 << (15 - c) for c in range(16) if t[r, c]) for r in range(32)]


def shape_id(code, fx, fy, half):
    return code << 3 | fx << 2 | fy << 1 | half


def coverage_shapes():
    sprites, _ = coverage()
    seen = set()
    for (cb, col), n in sprites.items():
        if cb != 0xFF:
            seen.add((cb & 0x3F, (cb >> 6) & 1, (cb >> 7) & 1))
    return sorted(seen)


def sprite_programs(g):
    shapes = {}
    for code, fx, fy in coverage_shapes():
        for half in (0, 1):
            m = half_masks(g, code, fx, fy, half)
            if any(m):
                shapes[shape_id(code, fx, fy, half)] = m
    lines, stream, stats = sp.programs(shapes, 512, line=160, prefix='zsh', table='zx_shapes', record='zsr',
                                       stream_sym='zx_sstream', xc_sym='B_XC')
    print('generated code: %(routines)d routines (%(code_lines)d lines) for %(shapes)d half shapes x 16 shifts x 3 '
          'clips; stream blocks %(stream_blocks)d, %(stream_bytes)d bytes' % stats)
    return lines, stream


def row_orders(g):
    return sp.order_table([half_masks(g, code, fx, fy, half) for code in range(64) for fx in (0, 1) for fy in (0, 1)
                           for half in (0, 1)], 32)


def bg_tables():
    """render.s background: per window shift k = kx & 15 (16 tables) and run index (db << 4 | e & 15, db = X0 & 15,
    e = db + w): the skew byte (skew = -k & 15, FXSR when the source pixel lies further right in its word than the
    destination's: k > 0 and db + k < 16; else NFSR when the run's source words are fewer than its destination words:
    db + k >= 16, e & 15 > 0 and (e & 15) + k <= 16) -> zx_bgctl (16 x 256 bytes); the source's group step (8 when the
    source pixel is in the next group: db + k >= 16) and the source Y increment's difference to the destination's (-8
    with FXSR: one read more; +8 with NFSR: one less) -> zx_bgadj (16 x 256 x 2 words)"""
    ctl, adj = bytearray(), bytearray()
    for k in range(16):
        for i in range(256):
            db, r = i >> 4, i & 15
            skew = -k & 15
            t = db + k
            if k and t < 16:
                c, delta, a = 0x80 | skew, 0, -8
            elif t >= 16:
                nfsr = r > 0 and r + k <= 16
                c, delta, a = skew | (0x40 if nfsr else 0), 8, 8 if nfsr else 0
            else:
                c, delta, a = 0, 0, 0
            ctl.append(c)
            adj += delta.to_bytes(2, 'big') + (a & 0xFFFF).to_bytes(2, 'big')
    return bytes(ctl), bytes(adj)


def check(g, bgidx, data):
    """the strip against Video.background for some positions (in indices)"""
    v = Video()
    v.gfx = g
    lines = np.frombuffer(data, '>u2').reshape(256, STRIP_GROUPS, 4)
    rng = np.random.default_rng(1)
    for pos in list(rng.integers(0, 2048, 6)) + [0, 1, 2047]:
        raw = v.background(int(pos), 0)[16:240]               # raw lines 16-239: pixmap values
        disp = np.rot90(raw, -1)                              # [Y][X]
        kx, ky = (2 * int(pos) + 3856) & 4095, -int(pos) & 255
        for Y in (0, 77, 255):
            line = lines[(Y + ky) & 255]
            for X in (0, 13, 100, 223):
                k = kx + X
                word = line[k >> 4]
                bit = 15 - (k & 15)
                got = sum(((int(word[p]) >> bit) & 1) << p for p in range(4))
                if got != bgidx[disp[Y, X]]:
                    raise SystemExit('strip: position %d, X %d, Y %d: %d, want %d' % (pos, X, Y, got, bgidx[disp[Y, X]]))
    print('strip: exact at the sampled positions')


def build(checking=False):
    g = Gfx()
    pal0, pal1, bgidx, pen, cidx = fit(g)
    data = strip(g, bgidx)
    check(g, bgidx, data)
    (BUILD / 'zx_strip.bin').write_bytes(data)
    (BUILD / 'zx_chars.bin').write_bytes(turned_chars(g))
    (BUILD / 'zx_spr.bin').write_bytes(turned_sprites(g))
    (BUILD / 'zx_order.bin').write_bytes(row_orders(g))
    ctl, adj = bg_tables()
    (BUILD / 'zx_bgctl.bin').write_bytes(ctl)
    (BUILD / 'zx_bgadj.bin').write_bytes(adj)
    cc = np.frombuffer(g.color_codes, np.uint8)
    cellcol = bytes(int(cc[(i % 32) + 32 * (i // 128)]) & 15 for i in range(1024))
    words = lambda p: ','.join('$%03X' % w for w in pq.ste_words(p))
    lines = ['; generated by games/zaxxon/tools/assets.py: the colours, pen maps and tables', '\tsection data,data',
             'zx_pal0:\tdc.w ' + words(pal0), 'zx_pal1:\tdc.w ' + words(pal1), 'zx_spen:']
    lines += ['\tdc.b ' + ','.join(str(int(x)) for x in pen[i:i + 16]) for i in range(0, 256, 16)]
    lines += ['zx_cpen:'] + ['\tdc.b ' + ','.join(str(int(x)) for x in cidx[b, c]) for b in (0, 1) for c in range(16)]
    lines += ['zx_cellcol:'] + ['\tdc.b ' + ','.join(str(x) for x in cellcol[i:i + 32]) for i in range(0, 1024, 32)]
    lines += ['zx_sy:'] + ['\tdc.b ' + ','.join(str(x) for x in SPRITE_Y[i:i + 16]) for i in range(0, 256, 16)]
    lines += ['zx_sx:'] + ['\tdc.b ' + ','.join(str(x) for x in SPRITE_X[i:i + 16]) for i in range(0, 256, 16)]
    progs, stream = sprite_programs(g)
    (BUILD / 'zx_sstream.bin').write_bytes(stream)
    lines += ['\teven'] + progs + ['\tsection data,data']
    (BUILD / 'zx_assets.s').write_text('\n'.join(lines) + '\n')
    np.savez(BUILD / 'zx_colours.npz', pal0=pal0, pal1=pal1, bgidx=bgidx, pen=pen, cidx=cidx)
    print('strip %d bytes, chars %d, sprites %d, stream %d' % (len(data), 4096, 64 * 768, len(stream)))


if __name__ == '__main__':
    build('--check' in sys.argv)
