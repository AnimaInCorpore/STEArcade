"""The STE port's graphics and colours (build/bombjack/, ROM-derived: never committed).

    python tools/assets.py [--training]      (--training: docs/colour_training.json from the coverage first)

The picture is turned as MAME's ROT90 turns it: picture pixel (X, Y), X 0-223, Y 0-255, is the arcade's raw pixel
(x = Y, y = 239 - X); a turned n x n image T[row][col] = raw[n - 1 - col][row] (np.rot90(raw, -1)).  Pixel values
(pens 0-7: three planes) are kept; the colours are applied on the STE (the palette RAM changes at run time).
* bj_chr.bin: the 512 characters turned: 8 rows, a row three bytes (the pens' bits 0-2; the leftmost pixel the MSB):
  24 bytes a character.
* bj_bgpairs.bin: the 256 background tiles turned, as pixel pairs: 16 rows of 8 bytes, a pair's pens (left << 3 |
  right) << 2 (an offset into a table of longs), then the same mirrored (the attribute's flip y): 128 bytes a variant,
  variant * 256 + code.
* bj_spr.bin: the 256 16x16 sprites turned: 16 rows of three words, then the bits reversed (MAME's flip y): 192 bytes
  a variant, code * 2 + variant.  MAME's flip x reverses the rows.
* bj_big.bin: the 64 32x32 sprites turned: 32 rows of the two halves' three words (left half's three, right half's
  three), then the same mirrored (flip y: the halves swapped, each bit-reversed): 768 bytes a variant.
* bj_bgmap.bin: the background maps ROM (02_p04t.bin twice, as MAME loads it).
Pens 113-119 and 121-127 (palettes 14 and 15 but their pen 0) cycle through a rainbow every few frames (the
multiplier's box, small items): they take the STE indices 14 and 15, whose colours the renderer sets every picture to
the current colours of pens 116 and 124 (RAINBOW, RAINBOW_REP); the other 14 indices are fitted per stage without
them.
* bj_assets.s: bj_keymap (32 bytes: background latch & $1F -> its colour table), bj_pals (per table 16 STE colours),
  bj_bgpens (per picture the pens its shown tiles use: 16 bytes, pen 8 k + b at bit 7 - b of byte k), the generated
  sprite code
  (engine/sprite_programs.py: bj_shapes; shape = code << 2 | flip x << 1 | flip y for 16x16, 1024 + (code << 3 |
  flip x << 2 | flip y << 1 | half) for a 32x32 half), bj_order.bin (per shape its opaque rows grouped by mask, 32
  bytes), bj_sstream.bin (the end mask streams), bj_maps.bin (per table 4096 bytes: an RGB444 colour (R << 8 | G << 4 |
  B) -> its STE index).

Colours: one 16-colour STE palette per background picture (the latch's value; [colours.md]: "fixed palette, fitted
per stage"), fitted by the shared default fitter (engine/palette_quantize.py, flat) on the pixel counts of that stage's
pictures in the coverage (docs/colour_training.json: per latch value the sprite and the tile pixels' RGB444 counts,
small and checked in); latch values the coverage never showed take the fit of all of them.  Every RGB444 colour maps to
its nearest palette colour (PQ.flat_map), so the run time maps a pen through its current colour.
"""
from pathlib import Path
import collections
import json
import pickle
import sys
import numpy as np
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / 'engine')]
from machine import Video, load
from paths import build_dir, ROOT
import palette_quantize as PQ
import sprite_programs as sp

BUILD = build_dir('bombjack')
TRAINING = ROOT / 'games' / 'bombjack' / 'docs' / 'colour_training.json'
NSHAPES = 1024 + 512
FITTED = 14                                  # the fitted colours; STE indices 14 and 15 follow the rainbows
RAINBOW = {**{p: 14 for p in range(113, 120)}, **{p: 15 for p in range(121, 128)}}
RAINBOW_REP = {14: 116, 15: 124}             # (the pen whose colour each slot shows)


def training():
    """docs/colour_training.json from the coverage pickles: per background latch (and 'all') [sprite, tile] RGB444
    pixel counts"""
    keys = collections.defaultdict(lambda: [collections.Counter(), collections.Counter()])
    for f in sorted(BUILD.glob('cover[0-9]*.pkl')):
        d = pickle.loads(f.read_bytes())
        for bg, c in d['layers'].items():
            for (layer, rgb), n in c.items():
                k = 0 if layer == 2 else 1
                keys['%02X' % bg][k][rgb] += n
                keys['all'][k][rgb] += n
        for bg, c in d['colours'].items():           # (the rainbow pens have their own slots: not fitted)
            for (pen, rgb), n in c.items():
                if pen in RAINBOW:
                    for key in ('%02X' % bg, 'all'):
                        left = n
                        for h in keys[key][::-1]:            # (the tiles' counts first)
                            take = min(left, h[rgb])
                            h[rgb] -= take
                            left -= take
                            if not h[rgb]:
                                del h[rgb]
    doc = {'note': 'Bomb Jack: per background latch value the sprite and tile pixels\' RGB444 counts of the coverage '
                   '(ref/cover.py, every 8th picture); tools/assets.py fits a palette per key',
           'keys': {k: [sorted([r, n] for r, n in h.items()) for h in v] for k, v in sorted(keys.items())}}
    TRAINING.write_text(json.dumps(doc, separators=(',', ':')) + '\n')
    print('colour training:', {k: [len(h) for h in v] for k, v in keys.items()})


def rgb8(c):
    return ((c >> 8) & 15) * 17, ((c >> 4) & 15) * 17, (c & 15) * 17


def fits():
    """-> (the keys in table order, per table (palette [16 RGB], map [4096]))"""
    doc = json.loads(TRAINING.read_text())
    inputs = np.array([rgb8(c) for c in range(4096)])
    out = []
    names = sorted(k for k in doc['keys'] if k != 'all') + ['all']
    for k in names:
        layers = [collections.Counter({rgb8(r): n for r, n in h}) for h in doc['keys'][k]]
        palette, _ = PQ.fit(layers, inputs, count=FITTED, cache=BUILD / 'palette_cache', dither=False)
        out.append((np.pad(palette, ((0, 16 - FITTED), (0, 0))), PQ.flat_map(palette, inputs)))
    return names, out


def turned(img):
    return np.rot90(img, -1)


def plane_bits(img, width, planes=3):
    """per row the pen bit planes, the leftmost pixel the most significant bit"""
    out = []
    for r in range(img.shape[0]):
        w = [0] * planes
        for c in range(width):
            for bit in range(planes):
                w[bit] |= ((int(img[r, c]) >> bit) & 1) << (width - 1 - c)
        out.append(w)
    return out


def chars(v):
    out = bytearray()
    for code in range(512):
        for w in plane_bits(turned(v.chars[code]), 8):
            out += bytes(w)
    return bytes(out)


def words(img):
    out = bytearray()
    for w in plane_bits(img, 16):
        out += b''.join(x.to_bytes(2, 'big') for x in w)
    return out


def bg_pairs(v):
    out = bytearray()
    for var in range(2):
        for code in range(256):
            t = turned(v.bgtiles[code])
            if var:
                t = t[:, ::-1]                            # (flip y: the raw rows reversed = the turned columns)
            for r in range(16):
                out += bytes(((int(t[r, 2 * i]) << 3) | int(t[r, 2 * i + 1])) << 2 for i in range(8))
    return bytes(out)


def sprites(v):
    out = bytearray()
    for code in range(256):
        t = turned(v.sprites[code])
        out += words(t) + words(t[:, ::-1])
    return bytes(out)


def big(v):
    out = bytearray()
    for code in range(64):
        t = turned(v.large[code])
        for img in (t, t[:, ::-1]):
            for r in range(32):
                for half in (0, 1):
                    for w in plane_bits(img[r:r + 1, 16 * half:16 * half + 16], 16)[0]:
                        out += w.to_bytes(2, 'big')
    return bytes(out)


def masks16(img):
    return [sum(1 << (15 - c) for c in range(16) if int(img[r, c])) for r in range(img.shape[0])]


def shape_masks(v, sid):
    """the turned shape's row masks as the renderer draws it (flip x: rows reversed, flip y: columns mirrored)"""
    if sid < 1024:
        code, fx, fy = sid >> 2, sid >> 1 & 1, sid & 1
        t = turned(v.sprites[code])
        half = 0
    else:
        k = sid - 1024
        code, fx, fy, half = k >> 3, k >> 2 & 1, k >> 1 & 1, k & 1
        t = turned(v.large[code])
    if fx:
        t = t[::-1]
    if fy:
        t = t[:, ::-1]
    if sid >= 1024:
        t = t[:, 16 * half:16 * half + 16]
    return masks16(t)


def coverage_shapes():
    seen = set()
    for f in sorted(BUILD.glob('cover[0-9]*.pkl')):
        for (large, code, colour, fx, fy) in pickle.loads(f.read_bytes())['sprites']:
            if large:
                for half in (0, 1):
                    seen.add(1024 + ((code & 63) << 3 | int(fx) << 2 | int(fy) << 1 | half))
            else:
                seen.add(code << 2 | int(fx) << 1 | int(fy))
    return sorted(seen)


def build():
    if not TRAINING.exists():
        training()
    v = Video()
    (BUILD / 'bj_chr.bin').write_bytes(chars(v))
    (BUILD / 'bj_bgpairs.bin').write_bytes(bg_pairs(v))
    (BUILD / 'bj_spr.bin').write_bytes(sprites(v))
    (BUILD / 'bj_big.bin').write_bytes(big(v))
    (BUILD / 'bj_bgmap.bin').write_bytes(v.bgmaps)
    names, tables = fits()
    keymap = []
    for latch in range(32):
        k = '%02X' % latch
        keymap.append(names.index(k) if k in names else names.index('all'))
    lines = ['; generated by games/bombjack/tools/assets.py: the colours, the background map facts and the sprite code',
             '\tsection data,data', 'BJ_TABLES = %d' % len(tables),
             'bj_keymap:\tdc.b ' + ','.join(str(x) for x in keymap), 'bj_pals:']
    for palette, _ in tables:
        lines.append('\tdc.w ' + ','.join('$%03X' % w for w in PQ.ste_words(palette)))
    lines.append('bj_bgpens:')
    for pic in range(16):
        used = set()
        for r in range(1, 15):                       # (the rows shown)
            for c in range(16):
                cell = (pic << 9) + r * 16 + c
                code, a = v.bgmaps[cell], v.bgmaps[cell + 0x100]
                used |= {8 * (a & 15) + int(x) for x in set(v.bgtiles[code].ravel().tolist())}
        mask = bytes(sum(1 << (7 - b) for b in range(8) if 8 * k + b in used) for k in range(16))
        lines.append('\tdc.b ' + ','.join('$%02X' % x for x in mask))
    (BUILD / 'bj_maps.bin').write_bytes(b''.join(bytes(int(x) for x in mp) for _, mp in tables))
    shapes = {sid: shape_masks(v, sid) for sid in coverage_shapes()}
    progs, stream, st = sp.programs(shapes, NSHAPES, table='bj_shapes', stream_sym='bj_sstream', record='bjr')
    print('generated code: %(routines)d routines (%(code_lines)d lines) for %(shapes)d shapes x 16 shifts x 3 clips; '
          'stream blocks %(stream_blocks)d, %(stream_bytes)d bytes' % st)
    order = sp.order_table([shape_masks(v, sid) for sid in range(1024)] +
                           [shape_masks(v, sid) for sid in range(1024, NSHAPES)], 32)
    (BUILD / 'bj_order.bin').write_bytes(order)
    (BUILD / 'bj_sstream.bin').write_bytes(stream)
    lines += ['\teven'] + progs + ['\tsection data,data']
    (BUILD / 'bj_assets.s').write_text('\n'.join(lines) + '\n')
    for k, (palette, mp) in zip(names, tables):
        print('palette %s:' % k, ' '.join('%X%X%X' % tuple(int(x) // 17 for x in c) for c in palette))


if __name__ == '__main__':
    if '--training' in sys.argv:
        training()
    build()
