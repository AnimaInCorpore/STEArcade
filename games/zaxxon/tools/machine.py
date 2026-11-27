"""Zaxxon (Sega, 1982, set 1 rev D) arcade machine model around the reference Z80 (MAME sega/zaxxon.cpp, zaxxon_v.cpp,
zaxxon_a.cpp, 0.286).

One Z80 at 3.041 MHz (48.66 MHz / 16).  The screen is 384 x 264 pixel clocks at 6.08 MHz (48.66 / 8): 60.0 Hz,
50688 CPU cycles a frame (192 a line).  Visible: raw x 0-255, y 16-239 (256 x 224), ROT90.
Memory map (zaxxon_map; unmapped reads give 0):
  0000-5FFF ROM (rom3d, rom2d, rom1d)       6000-6FFF RAM
  8000-83FF video RAM (mirror 1C00)          A000-A0FF sprite RAM (mirror 1F00; the picture reads $00-$7F)
  C000 / C001 / C002 / C003 (mirror 18FC) SW00 (P1), SW01 (P2), DSW02, DSW03; C100 (mirror 18FF) SW100
       (start 1 04, start 2 08, the coin latches 20 / 40 / 80)
  write C000-C007 (mirror 18F8) LS259 U55 (D0): 0-2 the coin latch enables (0 clears the latch), 3-4 coin
       counters, 6 flip (0 = flipped)
  write E0F0-E0F3 / E0F8-E0FB (mirror 1F00) LS259 U56 by (A3 ? 4 : 0) | (A & 3): 0 IRQ enable, 1 the character
       colour bank (+$80), 6 the background colour bank (+$80), 7 the background enable; E0F8 / E0F9 also the
       background position (11 bits: low byte, then bits 8-10)
  E03C-E03F (mirror 1F00) the 8255 of the sound board: ports A, B, C (active low triggers), control
Interrupt: IRQ0 asserted at the vertical blank (line 240) while U56 Q0 is set, held until Q0 is written 0 (the
handler does it first); IM 1: RST 38.  NMI (the service switch) -> $0066.
"""
import os
import sys
import numpy as np

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "engine")]
from z80 import Z80

from paths import EXTRACTED
ROMDIR = str(EXTRACTED / "zaxxon")

LINE = 192                       # CPU cycles a line (384 pixel clocks / 2)
LINES = 264
FRAME = LINE * LINES             # 50688
VBLANK_LINE = 240
VIS_Y0, VIS_Y1 = 16, 240         # the raw lines shown

# SW00 / SW01 (active high): right 01, left 02, down 04, up 08 (P1; P2's up / down are the other way round), fire 10
RIGHT, LEFT, DOWN, UP, FIRE = 0x01, 0x02, 0x04, 0x08, 0x10
START1, START2 = 0x04, 0x08      # SW100
DSW02_DEFAULT = 0x7F             # bonus 10000, 3 lives, sound on, upright (MAME's defaults)
DSW03_DEFAULT = 0x33             # 1 coin 1 credit both slots

PROGRAM = ("zaxxon_rom3d.u27", "zaxxon_rom2d.u28", "zaxxon_rom1d.u29")
CHARS = ("zaxxon_rom14.u68", "zaxxon_rom15.u69")
BG_TILES = ("zaxxon_rom6.u113", "zaxxon_rom5.u112", "zaxxon_rom4.u111")
SPRITES = ("zaxxon_rom11.u77", "zaxxon_rom12.u78", "zaxxon_rom13.u79")
TILEMAP = ("zaxxon_rom8.u91", "zaxxon_rom7.u90", "zaxxon_rom10.u93", "zaxxon_rom9.u92")
PROMS = ("mro16.u76", "zaxxon.u72")


def load(name):
    with open(os.path.join(ROMDIR, name), "rb") as f:
        return f.read()


def load_all(names):
    return b"".join(load(n) for n in names)


def decode_planar(data, w, h, planes):
    """MAME's planar layouts (gfx_8x8x2_planar, gfx_8x8x3_planar, zaxxon_spritelayout): `planes` equal parts of the
    region, listed from the last (RGN_FRAC(planes - 1, planes): the most significant bit) to the first; a w x h element is (w / 8) x (h / 8) 8 x 8 blocks, the blocks of a
    row of blocks 8 bytes apart, the rows of blocks w bytes apart (8 x 8: one block of 8 bytes)."""
    part = len(data) // planes
    bw, bh = w // 8, h // 8
    size = 8 * bw * bh
    n = part // size
    out = np.zeros((n, h, w), np.uint8)
    for p in range(planes):
        bits = np.unpackbits(np.frombuffer(data[p * part:(p + 1) * part], np.uint8)).reshape(n, bh, bw, 8, 8)
        # [n][block row][block col][row][bit] -> [n][block row * 8 + row][block col * 8 + bit]
        img = bits.transpose(0, 1, 3, 2, 4).reshape(n, h, w)
        out |= img << p
    return out


def resistor_weights(minval=0, maxval=255, nets=(((1000, 470, 220), 470, 0), ((1000, 470, 220), 470, 0),
                                                 ((470, 220), 470, 0))):
    """compute_resistor_weights(0, 255, -1.0, ...) of MAME's emu/video/resnet.cpp (zaxxon_palette: red and green
    1000 / 470 / 220, blue 470 / 220, pull-downs 470, no pull-ups), autoscaled by the largest network"""
    w = []
    for res, pd, pu in nets:
        ws = []
        for n in range(len(res)):
            r0 = 1.0 / 1e12 if pd == 0 else 1.0 / pd
            r1 = 1.0 / 1e12 if pu == 0 else 1.0 / pu
            for j, r in enumerate(res):
                if j == n:
                    r1 += 1.0 / r
                else:
                    r0 += 1.0 / r
            r0, r1 = 1.0 / r0, 1.0 / r1
            vout = (maxval - minval) * r0 / (r1 + r0) + minval
            ws.append(min(max(vout, minval), maxval))
        w.append(ws)
    scale = maxval / max(sum(ws) for ws in w)
    return [[x * scale for x in ws] for ws in w]


def combine(ws, *bits):
    """combine_weights: the sum in order, + 0.5, truncated"""
    t = 0.0
    for w, b in zip(ws, bits):
        t += w * b
    return int(t + 0.5)


class Gfx:
    """Decoded characters (256, 2 bits), background tiles (1024, 3 bits), sprites (64 of 32 x 32, 3 bits), the 256
    pens, the character colour codes and the background's pixmap (256 x 4096 pens 0-127, before the colour bank)."""

    def __init__(self):
        self.chars = decode_planar(load_all(CHARS), 8, 8, 2)
        self.bg_tiles = decode_planar(load_all(BG_TILES), 8, 8, 3)
        self.sprites = decode_planar(load_all(SPRITES), 32, 32, 3)
        prom = load(PROMS[0])
        self.color_codes = load(PROMS[1])
        rw, gw, bw = resistor_weights()
        rgb = []
        for i in range(256):
            v = prom[i]
            rgb.append((combine(rw, v & 1, v >> 1 & 1, v >> 2 & 1), combine(gw, v >> 3 & 1, v >> 4 & 1, v >> 5 & 1),
                        combine(bw, v >> 6 & 1, v >> 7 & 1)))
        self.rgb = np.array(rgb + [(0, 0, 0)], np.uint8)          # (pen 256: black, the background off)
        self.pixmap = self.make_pixmap()

    def make_pixmap(self):
        """get_bg_tile_info over the 32 x 512 tilemap: code = rom[i] + 256 * (rom[i + $4000] & 3), colour = its >> 4"""
        src = np.frombuffer(load_all(TILEMAP), np.uint8).astype(np.int32)
        code = src[:0x4000] + 256 * (src[0x4000:] & 3)
        color = src[0x4000:] >> 4
        tiles = self.bg_tiles[code].astype(np.uint16) + (color * 8)[:, None, None].astype(np.uint16)
        return tiles.reshape(512, 32, 8, 8).transpose(0, 2, 1, 3).reshape(4096, 256)


def find_minimum_y(value, flip=0):
    flipmask = 0xff if flip else 0
    flipconst = 0xef if flip else 0xf1
    y = 0
    while y < 256:
        if ((value + flipconst + 1) + (y ^ flipmask)) & 0xe0 == 0xe0:
            break
        y += 16
    while True:
        if ((value + flipconst + 1) + ((y - 1) ^ flipmask)) & 0xe0 != 0xe0:
            break
        y -= 1
    return (y + 1) & 0xff


def find_minimum_x(value, flip=0):
    flipmask = 0xff if flip else 0
    x = (value + 0xef + 1) ^ flipmask
    if flipmask:
        x -= 31
    return x & 0xff


SPRITE_Y = [find_minimum_y(v) for v in range(256)]
SPRITE_X = [find_minimum_x(v) for v in range(256)]


class Video:
    """screen_update_zaxxon for the upright screen (the flip is not drawn): the background, the sprites, the
    characters; pens 0-255 (256 = black when the background is off)."""

    def __init__(self):
        self.gfx = Gfx()

    def bg_rows(self, position):
        """the source rows of the raw lines 0-255 and the x offset each line adds (draw_background, skew on, upright)"""
        y = np.arange(256)
        srcy = (y + ((position << 1) ^ 0xfff) + 1) & 0xfff
        xoff = (((y >> 1) ^ 0xff) + 1 + 0x3f) & 0xff
        return srcy, xoff

    def background(self, position, bg_color):
        g = self.gfx
        srcy, xoff = self.bg_rows(position)
        x = np.arange(256)
        cols = (x[None, :] + xoff[:, None]) & 0xff
        return g.pixmap[srcy[:, None], cols] + bg_color

    def sprites(self, bmp, spriteram):
        g = self.gfx
        for offs in range(0x7c, -4, -4):
            sy = SPRITE_Y[spriteram[offs]]
            attr = spriteram[offs + 1]
            flipy, flipx = attr & 0x80, attr & 0x40
            tile = g.sprites[attr & 0x3f]
            if flipx:
                tile = tile[:, ::-1]
            if flipy:
                tile = tile[::-1, :]
            color = (spriteram[offs + 2] & 0x1f) * 8
            sx = SPRITE_X[spriteram[offs + 3]]
            for dy in (0, -256):
                for dx in (0, -256):
                    y0, x0 = sy + dy, sx + dx
                    ya, yb = max(y0, 0), min(y0 + 32, 256)
                    xa, xb = max(x0, 0), min(x0 + 32, 256)
                    if ya >= yb or xa >= xb:
                        continue
                    sub = tile[ya - y0:yb - y0, xa - x0:xb - x0]
                    m = sub != 0
                    blk = bmp[ya:yb, xa:xb]
                    blk[m] = color + sub[m]

    def chars(self, bmp, videoram, fg_color):
        g = self.gfx
        code = np.frombuffer(bytes(videoram[:0x400]), np.uint8)
        idx = np.arange(1024)
        color = np.frombuffer(g.color_codes, np.uint8)[(idx % 32) + 32 * (idx // 128)] & 0x0f
        tiles = g.chars[code].astype(np.uint16)
        pens = tiles + (color.astype(np.uint16) * 8)[:, None, None] + fg_color
        pens = pens.reshape(32, 32, 8, 8).transpose(0, 2, 1, 3).reshape(256, 256)
        opaque = (tiles != 0).reshape(32, 32, 8, 8).transpose(0, 2, 1, 3).reshape(256, 256)
        bmp[opaque] = pens[opaque]

    def render_raw(self, videoram, spriteram, position, bg_enable, bg_color, fg_color):
        """the 256 x 256 raw bitmap of pens (0-256) as MAME's before the rotation; the visible part is [16:240]"""
        if bg_enable:
            bmp = self.background(position, bg_color)
        else:
            bmp = np.full((256, 256), 256, np.uint16)        # (MAME: the palette's black pen)
        self.sprites(bmp, spriteram)
        self.chars(bmp, videoram, fg_color)
        return bmp

    def to_rgb(self, bmp):
        """the visible picture as MAME shows it: ROT90, 224 wide, 256 tall"""
        return np.ascontiguousarray(np.rot90(self.gfx.rgb[bmp[VIS_Y0:VIS_Y1]], -1))


class Zaxxon:
    def __init__(self, dsw02=DSW02_DEFAULT, dsw03=DSW03_DEFAULT):
        self.rom = load_all(PROGRAM)
        self.ram = bytearray(0x1000)         # 6000-6FFF
        self.videoram = bytearray(0x400)     # 8000-83FF
        self.spriteram = bytearray(0x100)    # A000-A0FF
        self.latch1 = [0] * 8                # U55 (C000-C007)
        self.latch2 = [0] * 8                # U56 (E0F0-E0FB)
        self.bg_position = 0
        self.ppi = [0xFF, 0xFF, 0xFF, 0]     # the 8255's ports A-C and control
        self.coin_status = [0, 0, 0]
        self.coin_in = 0                     # COIN bits held (coin 1 01, coin 2 02, service 04)
        self.sw00 = self.sw01 = self.sw100 = 0
        self.dsw02, self.dsw03 = dsw02, dsw03
        self.cpu = Z80(self.rd8, self.wr8)
        self.cpu.afmask = 0xC1               # S Z C, as the translation keeps them
        self.irq_line = False
        self.frame = 0
        self.video = None
        self.sound_log = None                # a list to collect (frame, port, value) of the 8255's writes
        self.io_log = []

    # ---- bus -----------------------------------------------------------
    def rd8(self, a):
        if a < 0x6000:
            return self.rom[a]
        if a < 0x7000:
            return self.ram[a - 0x6000]
        if 0x8000 <= a < 0xA000:
            return self.videoram[a & 0x3FF]
        if 0xA000 <= a < 0xC000:
            return self.spriteram[a & 0xFF]
        if 0xC000 <= a < 0xE000:
            if a & 0x100:
                return self.sw100 | (self.coin_status[0] << 5) | (self.coin_status[1] << 6) | (self.coin_status[2] << 7)
            return (self.sw00, self.sw01, self.dsw02, self.dsw03)[a & 3]
        if a >= 0xE000 and 0x3C <= a & 0xFF <= 0x3F:
            return self.ppi[(a & 3)] if (a & 3) < 3 else 0xFF
        return 0

    def wr8(self, a, v):
        if a < 0x6000:
            return
        if a < 0x7000:
            self.ram[a - 0x6000] = v
        elif 0x8000 <= a < 0xA000:
            self.videoram[a & 0x3FF] = v
        elif 0xA000 <= a < 0xC000:
            self.spriteram[a & 0xFF] = v
        elif 0xC000 <= a < 0xE000:
            self.latch1[a & 7] = v & 1
            if a & 7 < 3:
                for n in range(3):
                    if not self.latch1[n]:
                        self.coin_status[n] = 0
        elif a >= 0xE000:
            lo = a & 0xFF
            if 0x3C <= lo <= 0x3F:
                self.ppi_write(lo & 3, v)
            elif lo & 0xF4 == 0xF0:                  # F0-F3, F8-FB
                a3 = lo & 8
                self.latch2[(4 if a3 else 0) | (lo & 3)] = v & 1
                if a3 and not lo & 2:
                    if lo & 1:
                        self.bg_position = (self.bg_position & 0x0FF) | ((v << 8) & 0x700)
                    else:
                        self.bg_position = (self.bg_position & 0x700) | v
                if lo == 0xF0 and not v & 1:
                    self.irq_line = False
            else:
                self.io_log.append((self.frame, a, v))
        else:
            self.io_log.append((self.frame, a, v))

    def ppi_write(self, port, v):
        if port == 3:
            if v & 0x80:
                self.ppi[3] = v
                self.ppi[0:3] = [0, 0, 0]            # (a mode set clears the outputs)
            else:                                     # port C bit set / reset
                bit = (v >> 1) & 7
                self.ppi[2] = (self.ppi[2] | (1 << bit)) if v & 1 else (self.ppi[2] & ~(1 << bit))
                port, v = 2, self.ppi[2]
            if self.sound_log is not None:
                self.sound_log.append((self.frame, port, v))
            return
        self.ppi[port] = v
        if self.sound_log is not None:
            self.sound_log.append((self.frame, port, v))

    # ---- the video latches ----------------------------------------------
    @property
    def int_enabled(self): return self.latch2[0]
    @property
    def fg_color(self): return self.latch2[1] * 0x80
    @property
    def bg_color(self): return self.latch2[6] * 0x80
    @property
    def bg_enable(self): return self.latch2[7]
    @property
    def flip(self): return 0 if self.latch1[6] else 1

    # ---- inputs --------------------------------------------------------
    def set_inputs(self, joy=0, fire=False, coin=False, start1=False, start2=False, p2=0, coin2=False):
        """joy: RIGHT / LEFT / DOWN / UP bits pressed (active high, as the board)."""
        self.sw00 = joy | (FIRE if fire else 0)
        self.sw01 = p2
        self.sw100 = (START1 if start1 else 0) | (START2 if start2 else 0)
        new = (1 if coin else 0) | (2 if coin2 else 0)
        for n in range(2):
            if new & (1 << n) and not self.coin_in & (1 << n) and self.latch1[n]:
                self.coin_status[n] = 1
        self.coin_in = new

    # ---- time ----------------------------------------------------------
    def run_frame(self):
        """MAME's schedule, one frame from the vertical blank (line 240) on: the IRQ is raised at its start (while
        enabled) and held until the handler clears U56 Q0; render_raw after it is MAME's picture of that frame."""
        cpu = self.cpu
        end = (self.frame + 1) * FRAME
        if self.int_enabled:
            self.irq_line = True
        while cpu.cycles < end:
            if self.irq_line and cpu.iff1 and not cpu.ei_delay:
                cpu.irq()
            cpu.ei_delay = False                 # (set by an ei: the IRQ waits one instruction)
            cpu.step()
        self.frame += 1

    # ---- rendering -----------------------------------------------------
    def render_raw(self):
        if self.video is None:
            self.video = Video()
        return self.video.render_raw(self.videoram, self.spriteram, self.bg_position, self.bg_enable,
                                     self.bg_color, self.fg_color)

    def render_rgb(self):
        return self.video.to_rgb(self.render_raw()) if self.video else Video().to_rgb(self.render_raw())


def save_png(arr, path, scale=2):
    from PIL import Image
    im = Image.fromarray(np.ascontiguousarray(arr))
    if scale != 1:
        im = im.resize((im.width * scale, im.height * scale), Image.NEAREST)
    im.save(path)


if __name__ == "__main__":
    import time
    frames = int(sys.argv[1]) if len(sys.argv) > 1 else 600
    out = sys.argv[2] if len(sys.argv) > 2 else "zaxxon.png"
    m = Zaxxon()
    t0 = time.time()
    for f in range(frames):
        m.set_inputs(coin=200 <= f < 205, start1=300 <= f < 305)
        m.run_frame()
        if f % 120 == 0:
            print("frame", f, "pc %04X" % m.cpu.pc, "pos %03X bg %d" % (m.bg_position, m.bg_enable), m.latch2)
    print("%.1f s, %.1f frames/s" % (time.time() - t0, frames / (time.time() - t0)))
    print("other writes:", m.io_log[:10])
    save_png(m.render_rgb(), out)
    print("wrote", out)


class ZaxxonPort(Zaxxon):
    """The STE runtime's schedule (src/zaxxon.s), one call of run_frame_port an arcade frame.

    The foreground ($01F4) is a task loop: the byte at $6000 + [$6031] with bit 7 clear is a queued task (the IRQ
    handler and the tasks queue them); an empty queue runs $0253 and $028E, counts its rounds in $600C (a part of the
    random number, $19AE) and, once per IRQ ($600D, which the IRQ counts down, against its copy $6010), $2761 and $19E1
    in some modes.  The port's hook is $01F4 with the queue empty and $600D = $6010: there the IRQ is delivered (while
    U56 Q0 allows it) with TOKEN as its return address; on its return the foreground goes on at the hook until it is
    idle there again.  So every task and the per-IRQ work run to their end between two IRQs, and $600C counts the
    rounds of this schedule (deterministic; the arcade's depends on the time the tasks take)."""
    TOKEN = 0x7001                         # (unmapped: never code)
    IDLE = 0x01F4

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.booted = False
        self.irq_count = 0
        self.ins = 0                           # Z80 instructions run (statistics)

    def idle(self):
        r = self.ram
        return r[r[0x31]] & 0x80 and r[0x0D] == r[0x10]

    def run_to_idle(self, limit=20_000_000):
        """the foreground (at least one instruction) until it is idle at the hook"""
        c = self.cpu
        for _ in range(limit):
            c.step()
            self.ins += 1
            if c.pc == self.IDLE and self.idle():
                return
        raise RuntimeError('the foreground did not wait (pc %04X, frame %d)' % (c.pc, self.frame))

    def run_frame_port(self):
        c = self.cpu
        if not self.booted:
            self.run_to_idle()                     # the boot to its first idle round
            self.booted = True
        if self.int_enabled and c.iff1:
            c.iff1 = c.iff2 = 0
            c.halted = False
            c.push(self.TOKEN)
            c.pc = 0x38
            for _ in range(5_000_000):
                c.step()
                self.ins += 1
                if c.pc == self.TOKEN:
                    break
            else:
                raise RuntimeError('the interrupt did not return (frame %d)' % self.frame)
            self.irq_count += 1
            c.pc = self.IDLE
        self.run_to_idle()
        self.frame += 1
