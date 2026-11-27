"""The Galaxian board family's video (MAME 0.286 galaxian/galaxian_v.cpp), shared by Galaxian, Scramble and Frogger.

    v = Video('galaxian')                       # 'galaxian' | 'scramble' | 'frogger'
    pix = v.render_raw(state)                   # [256, 256] pens (raw, unrotated; lines 16-239 visible)
    rgb = v.render_rgb(state)                   # the picture as the port shows it: [256, 224, 3] (ROT90)
    big = v.render_mame(state)                  # MAME's own bitmap, 3 times wider (its snapshot: [768, 224, 3])

`state` is a VideoState: the 1 KB video RAM, the 256-byte object RAM, the latches (stars, background, flips) and the
star generator's origin or blink state.

The board (galaxian_v.cpp): an 18.432 MHz crystal, a 6.144 MHz pixel clock, 384 x 264 clocks a frame (60.6 Hz), the
picture 256 x 224 (lines 16-239), turned (ROT90).  MAME draws everything three times wider (GALAXIAN_XSCALE: the stars'
generator is clocked twice in a pixel, unevenly); the port draws one pixel for each of the arcade's.
* Tiles: 32 x 32 cells of 8 x 8, 2 bits a pixel (256 codes), pen 0 transparent; cell (tx, ty) = video RAM ty*32+tx.
  A column has its colour (object RAM 2 tx + 1, bits 0-2) and its vertical scroll (object RAM 2 tx; Frogger swaps its
  nibbles): the pixel at (x, y) is the tile map's (x, (y + scroll) & 255).
* Sprites: 8 of 16 x 16 at object RAM $40 + 4 n (y, code | flip x $40 | flip y $80, colour, x), drawn from 7 to 0
  (0 on top), pen 0 transparent, y = 240 - (byte - (n < 3)), x = byte + 1; the line buffer hides the first 17 pixels.
* Bullets ($60 + 4 n: byte 1 the line, byte 3 the position): on each line the last of entries 0-2 matching y - 1 or
  3-6 matching y is the shell, entry 7 matching y the missile; Galaxian: 4 pixels (white, the missile yellow) at
  x = 251 - byte 3 ..., Scramble: 2 yellow pixels at 250 - byte 3 and 249 - byte 3.  Drawn over everything.
* Backgrounds: Galaxian black and the stars; Scramble a blue (0, 0, $56) when enabled, and the stars without scrolling
  but blinking; Frogger blue (0, 0, $47) left of x 128 (the river), black right of it.
* Stars: a 17-bit LFSR clocked twice a pixel (512 a line), a star where its top 8 bits are 1 and bit 0 is 0, the colour
  from bits 3-8, shown where (y ^ (x >> 3)) & 1.  Galaxian's origin moves one clock back each frame (the stars scroll).
  MAME draws the first clock's star in a pixel's first third, the second's in its other two; the port's single pixel
  shows the second clock's star, else the first's.
Colours: one 32-byte PROM (8 colours x 4 pens) through 1k / 470 / 220 ohm networks (RGB_MAXIMUM 224, 470 ohm
pull-down: compute_resistor_weights), 64 star colours, the bullets' white and yellow, the backgrounds.
"""
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "engine"))
from paths import EXTRACTED
import mamegfx as G

LINE = 192                          # Z80 cycles a line (3.072 MHz, 384 pixel clocks at 6.144 MHz)
LINES = 264
FRAME = LINE * LINES                # 50,688 cycles: 60.606 frames a second
VBLANK_LINE = 240
VISIBLE = (0, 255, 16, 239)
STAR_PERIOD = (1 << 17) - 1
BLINK_FRAMES = 0.693 * (100000 + 2 * 10000) * 10e-6 * 6144000 / (384 * 264)   # the 555's period in frames (50.4)

GFX = {'galaxian': ('galaxian', ('1h.bin', '1k.bin'), '6l.bpr'),
       'scramble': ('scramble', ('c2.5f', 'c1.5h'), 'c01s.6e'),
       'frogger': ('frogger', ('frogger.607', 'frogger.606'), 'pr-91.6l')}

# pens of render_raw: 0-31 the PROM, 32-95 the stars, then the bullets and the backgrounds
P_STAR = 32
P_WHITE, P_YELLOW, P_BLACK, P_SCRBLUE, P_FROGBLUE = 96, 97, 98, 99, 100
NPENS = 101


def load(game, name):
    return (EXTRACTED / game / name).read_bytes()


def bitswap01(v):
    """Frogger's swapped data lines D0 / D1 (decode_frogger_gfx, decode_frogger_sound)"""
    return (v & 0xFC) | ((v & 1) << 1) | ((v >> 1) & 1)


def prom_rgb(prom):
    """galaxian_palette: the 32 PROM colours"""
    rw, gw, bw = G.resistor_weights(0, 224, -1.0, ([1000, 470, 220], 470, 0), ([1000, 470, 220], 470, 0),
                                    ([470, 220], 470, 0))
    out = []
    for v in prom:
        b = [(v >> k) & 1 for k in range(8)]
        out.append((G.combine(rw, b[0], b[1], b[2]), G.combine(gw, b[3], b[4], b[5]), G.combine(bw, b[6], b[7])))
    return out


def star_rgb():
    minval = 224 * 130 // 150
    midval = 224 * 130 // 100
    maxval = 224 * 130 // 60
    starmap = [0, minval, minval + (255 - minval) * (midval - minval) // (maxval - minval), 255]
    out = []
    for i in range(64):
        out.append((starmap[(((i >> 4) & 1) << 1) | ((i >> 5) & 1)], starmap[(((i >> 2) & 1) << 1) | ((i >> 3) & 1)],
                    starmap[((i & 1) << 1) | ((i >> 1) & 1)]))
    return out


def star_table():
    """stars_init: per LFSR step its colour (bits 0-5) and bit 7 = a star"""
    t = np.zeros(STAR_PERIOD, np.uint8)
    sr = 0
    for i in range(STAR_PERIOD):
        en = (sr & 0x1FE01) == 0x1FE00
        t[i] = ((~sr & 0x1F8) >> 3) | (0x80 if en else 0)
        sr = (sr >> 1) | ((((sr >> 12) ^ ~sr) & 1) << 16)
    return t


_STARS = None


def stars():
    global _STARS
    if _STARS is None:
        _STARS = star_table()
    return _STARS


def star_list():
    """the 256-odd stars of the period: (LFSR step, colour)"""
    t = stars()
    idx = np.nonzero(t & 0x80)[0]
    return [(int(i), int(t[i] & 63)) for i in idx]


class VideoState:
    """What the video hardware draws from (one frame's values)."""

    def __init__(self, vram=None, objram=None):
        self.vram = bytearray(vram if vram is not None else bytes(0x400))
        self.objram = bytearray(objram if objram is not None else bytes(0x100))
        self.stars_on = 0
        self.star_origin = 0            # Galaxian: the LFSR step drawn at (0, 0) this frame
        self.blink = 0                  # Scramble: the stars' blink state (& 3)
        self.background = 0             # Scramble: the blue background's enable
        self.flip_x = self.flip_y = 0


class Video:
    def __init__(self, game):
        self.game = game
        folder, gfx, promname = GFX[game]
        g = bytearray(load(folder, gfx[0]) + load(folder, gfx[1]))
        if game == 'frogger':
            for i in range(0x800, 0x1000):
                g[i] = bitswap01(g[i])
        half = 0x800 * 8
        self.tiles = G.decode_gfx(g, 8, 8, 256, [0, half], list(range(8)), [8 * k for k in range(8)], 64)
        sx = list(range(8)) + list(range(64, 72))
        sy = [8 * k for k in range(8)] + [128 + 8 * k for k in range(8)]
        self.sprites = G.decode_gfx(g, 16, 16, 64, [0, half], sx, sy, 256)
        pens = prom_rgb(load(folder, promname)) + star_rgb() + [(255, 255, 255), (255, 255, 0), (0, 0, 0),
                                                                (0, 0, 0x56), (0, 0, 0x47)]
        self.pens = np.array(pens, np.uint8)
        self.frogger = game == 'frogger'
        self.stars = stars() if game != 'frogger' else None

    def colour(self, c):
        """the colour code's PROM colour (frogger_extend_tile_info / _sprite_info rotate its bits)"""
        c &= 7
        return ((c >> 1) & 3) | ((c << 2) & 4) if self.frogger else c

    # ----------------------------------------------------------------------------------------------------------------
    def tilemap(self, st):
        """[256, 256] the tile layer's pens (255: transparent), the columns scrolled"""
        vram = np.frombuffer(bytes(st.vram), np.uint8).reshape(32, 32)
        pix = self.tiles[vram.astype(np.int32)]                   # [ty, tx, 8, 8]
        bm = pix.transpose(0, 2, 1, 3).reshape(256, 256).astype(np.int16)
        out = np.full((256, 256), 255, np.int16)
        o = st.objram
        for tx in range(32):
            s = o[2 * tx]
            if self.frogger:
                s = ((s >> 4) | (s << 4)) & 0xFF
            col = np.roll(bm[:, 8 * tx:8 * tx + 8], -s, axis=0)
            c = self.colour(o[2 * tx + 1]) * 4
            out[:, 8 * tx:8 * tx + 8] = np.where(col == 0, 255, col + c)
        return out

    def sprite_list(self, st):
        """MAME's drawing order (7 first): (x, y, code, flip x, flip y, colour)"""
        o = st.objram
        out = []
        for n in range(7, -1, -1):
            b = o[0x40 + 4 * n:0x44 + 4 * n]
            b0 = ((b[0] >> 4) | (b[0] << 4)) & 0xFF if self.frogger else b[0]
            sy = (240 - (b0 - (1 if n < 3 else 0))) & 0xFF
            out.append(((b[3] + 1) & 0xFF, sy, b[1] & 0x3F, bool(b[1] & 0x40), bool(b[1] & 0x80), self.colour(b[2])))
        return out

    def bullets(self, st, y):
        """the line's (entry, x of the first pixel) for the shell and the missile"""
        o = st.objram
        shell = missile = None
        e = (y - 1) & 0xFF
        for w in range(3):
            if (o[0x61 + 4 * w] + e) & 0xFF == 0xFF:
                shell = w
        for w in range(3, 8):
            if (o[0x61 + 4 * w] + y) & 0xFF == 0xFF:
                if w != 7:
                    shell = w
                else:
                    missile = w
        return [(w, 255 - o[0x63 + 4 * w]) for w in (shell, missile) if w is not None]

    def star_field(self, st):
        """the visible stars: arrays y, x, clock (0: the pixel's first third, 1: the other two), pen"""
        e = np.zeros(0, np.int32)
        if self.stars is None or not st.stars_on:
            return e, e, e, e
        y = np.arange(VISIBLE[2], VISIBLE[3] + 1)
        if self.game == 'galaxian':
            base, mask = st.star_origin + y * 512, np.full(len(y), 0xFF)
        else:
            b = st.blink & 3
            if b == 2:
                y = y[(y & 2) != 0]
            base, mask = y * 512, np.full(len(y), (0x20, 0x08, 0xFF, 0xFF)[b])
        k = np.arange(512)
        v = self.stars[(base[:, None] + k[None, :]) % STAR_PERIOD]
        x = k >> 1
        on = (v & 0x80).astype(bool) & ((v & mask[:, None]) != 0) & (((y[:, None] ^ (x[None, :] >> 3)) & 1) != 0)
        yi, ki = np.nonzero(on)
        return y[yi], ki >> 1, ki & 1, P_STAR + (v[yi, ki] & 63).astype(np.int32)

    def background(self, st):
        bg = np.full((256, 256), P_BLACK, np.int16)
        if self.game == 'scramble' and st.background:
            bg[:] = P_SCRBLUE
        if self.game == 'frogger':
            bg[:, :128] = P_FROGBLUE
        return bg

    # ----------------------------------------------------------------------------------------------------------------
    def render(self, st, scale):
        """the raw bitmap of pens at 1 pixel (the port's) or 3 (MAME's) a pixel: [256, 256 * scale]"""
        assert not st.flip_x and not st.flip_y, 'the flipped (cocktail) screen is not modelled'
        bg = self.background(st)
        bm = np.repeat(bg, scale, axis=1)
        sy_, sx_, sc_, sp_ = self.star_field(st)
        if scale == 3:
            first = sc_ == 0
            bm[sy_[first], 3 * sx_[first]] = sp_[first]
            second = ~first
            bm[sy_[second], 3 * sx_[second] + 1] = sp_[second]
            bm[sy_[second], 3 * sx_[second] + 2] = sp_[second]
        else:
            order = np.argsort(sc_, kind='stable')           # (the second clock's star wins)
            bm[sy_[order], sx_[order]] = sp_[order]
        tm = np.repeat(self.tilemap(st), scale, axis=1)
        bm = np.where(tm != 255, tm, bm)
        clip_x = 17 * scale
        for sx, sy, code, fx, fy, c in self.sprite_list(st):
            g = self.sprites[code]
            if fx:
                g = g[:, ::-1]
            if fy:
                g = g[::-1]
            g = np.repeat(g, scale, axis=1).astype(np.int16)
            y0, y1 = max(sy, VISIBLE[2]), min(sy + 16, VISIBLE[3] + 1)
            x0, x1 = max(sx * scale, clip_x), min(sx * scale + 16 * scale, 256 * scale)
            if y0 >= y1 or x0 >= x1:
                continue
            part = g[y0 - sy:y1 - sy, x0 - sx * scale:x1 - sx * scale]
            dst = bm[y0:y1, x0:x1]
            bm[y0:y1, x0:x1] = np.where(part != 0, 4 * c + part, dst)
        scramble = self.game == 'scramble'
        for y in range(VISIBLE[2], VISIBLE[3] + 1):
            for w, x in self.bullets(st, y):
                if scramble:
                    xs, pen = (x - 5, x - 6), P_YELLOW
                else:
                    xs, pen = range(x - 4, x), (P_YELLOW if w == 7 else P_WHITE)
                for px in xs:
                    if 0 <= px < 256:
                        bm[y, px * scale:px * scale + scale] = pen
        return bm

    def render_raw(self, st):
        return self.render(st, 1)

    def render_rgb(self, st, rotate=True):
        rgb = self.pens[self.render(st, 1)[VISIBLE[2]:VISIBLE[3] + 1]]
        return np.ascontiguousarray(np.rot90(rgb, -1)) if rotate else rgb

    def render_mame(self, st):
        """MAME's snapshot ([768, 224, 3]: ROT90 of its 768 x 224 bitmap)"""
        rgb = self.pens[self.render(st, 3)[VISIBLE[2]:VISIBLE[3] + 1]]
        return np.ascontiguousarray(np.rot90(rgb, -1))
