"""Lady Bug (Universal, 1981) arcade machine model around the reference Z80 (MAME universal/ladybug.cpp,
ladybug_video.cpp, 0.286).

One Z80 at 4 MHz.  The screen is 312 x 262 pixel clocks at 4.914 MHz (9.828 MHz / 2): 60.115 Hz, 66539.68 CPU cycles
a frame (253.97 a line).  Visible: raw x 8-247, y 32-223 (240 x 192), ROT270.
Memory map (no mirrors besides the ranges below; unmapped reads give 0):
  0000-5FFF ROM (l1.c4 ... l6.k4)
  6000-6FFF RAM
  7000-73FF sprite RAM (write only): 16 blocks of 16 entries (abccdddd: enable, 16 x 16, flip y / x, fine y;
            the code; fffghhhh: bank (code bit 8), colour; x); block k gives the coarse y 16 k
  8000-8FFF reads 0 (MAME: "interrupt enable? (toggle)", nopr)
  9000 IN0 (P1 joystick 0-3, start 1 20, start 2 40, tilt 80; active low), 9001 IN1 (the cocktail joystick, or P1's
       on the upright cabinet; 4V 20 (reads 1); VBLANK low 40, VBLANK high 80), 9002 DSW0, 9003 DSW1
  A000-A007 the LS259 video latch (Q0 flip screen; written with the data's bit 0)
  B000-BFFF SN76489 #1, C000-CFFF SN76489 #2 (write)
  D000-D3FF video RAM codes, D400-D7FF colours (bit 3 code bit 8, bits 0-2 colour); the codes of rows 0-3, columns 0-7
            are the per-row scroll registers (row r: D000 + (r & 3) * 32 + r / 4)
  E000 IN2 (unused by Lady Bug: $FF)
Interrupts: none at the vertical blank: the program polls IN1's VBLANK bits.  Coin 1 raises the NMI (edge), coin 2
the IRQ (held until taken; IM 1: RST 38).
"""
import os
import sys
import numpy as np

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "engine")]
from z80 import Z80

from paths import EXTRACTED
ROMDIR = str(EXTRACTED / "ladybug")

LINES = 262
CYCLES_PER_FRAME = 4.0e6 * 312 * LINES / 4.914e6      # 66539.68
CYCLES_PER_LINE = CYCLES_PER_FRAME / LINES
VBLANK_LINE, VBLANK_END = 224, 32
VIS_X0, VIS_X1, VIS_Y0, VIS_Y1 = 8, 248, 32, 224

# Inputs (active low).  IN0: left 01, down 02, right 04, up 08, (10 unused: 1), start1 20, start2 40, tilt 80.
LEFT, DOWN, RIGHT, UP = 0x01, 0x02, 0x04, 0x08
START1, START2 = 0x20, 0x40
VB_LOW, VB_HIGH = 0x40, 0x80
DSW0_DEFAULT = 0xDF             # easy, 10-letter names, rack test off, freeze off, upright, no free play, 3 lives
DSW1_DEFAULT = 0xFF             # 1 coin 1 credit, both slots

PROGRAM = ("l1.c4", "l2.d4", "l3.e4", "l4.h4", "l5.j4", "l6.k4")


def load(name):
    with open(os.path.join(ROMDIR, name), "rb") as f:
        return f.read()


def decode_gfx(data, width, height, planes, xoffs, yoffs, size, n):
    """MAME gfx layout decode: bit offsets count from the MSB of each byte, the first plane is the most significant
    bit of the pixel."""
    out = np.zeros((n, height, width), np.uint8)
    bits = np.unpackbits(np.frombuffer(data, np.uint8))
    for p, po in enumerate(planes):
        for y in range(height):
            for x in range(width):
                off = po + xoffs[x] + yoffs[y] + np.arange(n) * size
                out[:, y, x] |= bits[off] << (len(planes) - 1 - p)
    return out


def resistor_weights(res, pulldown, pullup=0, maxval=255):
    """compute_resistor_weights (emu/video/resnet.cpp) for one network, auto scaled (scaler -1)"""
    w = []
    for n in range(len(res)):
        r0 = 1.0 / 1e12 if pulldown == 0 else 1.0 / pulldown
        r1 = 1.0 / 1e12 if pullup == 0 else 1.0 / pullup
        for j, r in enumerate(res):
            if j == n:
                r1 += 1.0 / r
            else:
                r0 += 1.0 / r
        r0, r1 = 1.0 / r0, 1.0 / r1
        w.append(min(max(maxval * r0 / (r1 + r0), 0.0), float(maxval)))
    scale = maxval / sum(w)
    return [x * scale for x in w]


def bitrev4(x):
    return ((x & 1) << 3) | ((x & 2) << 1) | ((x & 4) >> 1) | ((x & 8) >> 3)


class Gfx:
    """Decoded characters (512 of 8 x 8, 2 bits), sprites (128 of 16 x 16 and 512 of 8 x 8 from the same ROMs, 2 bits)
    and the 96 pens (32 character, 64 sprite) of ladybug_palette."""

    def __init__(self):
        step = lambda s, d, n: [s + d * i for i in range(n)]
        self.chars = decode_gfx(load("l9.f7") + load("l0.h7"), 8, 8, (0, 512 * 64), step(7, -1, 8), step(0, 8, 8), 64, 512)
        spr = load("l8.l7") + load("l7.m7")
        self.big = decode_gfx(spr, 16, 16, (1, 0), step(0, 2, 8) + step(128, 2, 8),
                              step(23 * 16, -16, 8) + step(7 * 16, -16, 8), 64 * 8, 128)
        self.small = decode_gfx(spr, 8, 8, (1, 0), step(0, 2, 8), step(7 * 16, -16, 8), 16 * 8, 512)
        prom, lut = load("10-2.k1"), load("10-1.f4")
        w = resistor_weights((470, 220), 470)
        comb = lambda b0, b1: int(w[0] * b0 + w[1] * b1 + 0.5)
        colors = []
        for i in range(32):
            c = ~prom[i] & 0xFF
            colors.append((comb(c & 1, (c >> 5) & 1), comb((c >> 2) & 1, (c >> 6) & 1), comb((c >> 4) & 1, (c >> 7) & 1)))
        self.colors = colors                          # the 32 indirect colours
        pens = [((i << 3) & 0x18) | ((i >> 2) & 7) for i in range(32)]        # characters
        pens += [bitrev4(lut[i] & 15) for i in range(32)]                      # sprites, pens 32-63
        pens += [bitrev4(lut[i] >> 4) for i in range(32)]                      # pens 64-95
        self.pens = pens
        self.rgb = np.array([colors[p] for p in pens] + [(0, 0, 0)], np.uint8)    # 96 pens, index 96 black


class LadyBug:
    """The board with the arcade's timing: IN1's VBLANK bits from the beam's line, the coins' interrupts at the frame's
    start.  A frame runs from one vertical blank's start (line 224, where MAME draws the picture) to the next."""

    def __init__(self, dsw0=DSW0_DEFAULT, dsw1=DSW1_DEFAULT):
        self.rom = b"".join(load(n) for n in PROGRAM)
        self.ram = bytearray(0x1000)         # 6000-6FFF
        self.spriteram = bytearray(0x400)    # 7000-73FF
        self.vram = bytearray(0x800)         # D000-D7FF
        self.flip = 0
        self.in0 = 0xFF
        self.p1 = 0xFF                       # the joystick (bits 0-3), both IN0's and IN1's (upright)
        self.dsw0 = dsw0
        self.dsw1 = dsw1
        self.coin = 0                        # bit 0 coin 1 (NMI), bit 1 coin 2 (IRQ)
        self.coin_old = 0
        self.irq_line = False
        self.cpu = Z80(self.rd8, self.wr8)
        self.cpu.afmask = 0xC1               # S Z C, as the translation keeps them
        self.frame = 0
        self.gfx = None
        self.sound_log = None                # a list to collect (frame, cycle, chip, value)
        self.io_log = []
        self.io_seen = set()

    # ---- bus -----------------------------------------------------------
    def vblank(self):
        line = int(self.cpu.cycles / CYCLES_PER_LINE) % LINES
        return line >= VBLANK_LINE or line < VBLANK_END

    def in1(self):
        return (self.p1 & 0x1F) | 0x20 | ((VB_HIGH) if self.vblank() else VB_LOW)

    def rd8(self, a):
        if a < 0x6000:
            return self.rom[a]
        if a < 0x7000:
            return self.ram[a - 0x6000]
        if 0xD000 <= a < 0xD800:
            return self.vram[a - 0xD000]
        if 0x9000 <= a < 0x9004:
            if a == 0x9000:
                return self.in0 & self.p1 | 0x10
            if a == 0x9001:
                return self.in1()
            return self.dsw0 if a == 0x9002 else self.dsw1
        if a == 0xE000:
            return 0xFF
        return 0

    def wr8(self, a, v):
        if a < 0x6000:
            return
        if a < 0x7000:
            self.ram[a - 0x6000] = v
        elif a < 0x7400:
            self.spriteram[a - 0x7000] = v
        elif 0xD000 <= a < 0xD800:
            self.vram[a - 0xD000] = v
        elif 0xB000 <= a < 0xD000:
            if self.sound_log is not None:
                self.sound_log.append((self.frame, self.cpu.cycles, (a >> 12) - 0xB, v))
        elif 0xA000 <= a < 0xA008:
            if a == 0xA000:
                self.flip = v & 1
        else:
            self.io_log.append((self.frame, a, v))

    # ---- inputs --------------------------------------------------------
    def set_inputs(self, joy=0, coin=0, start1=False, start2=False):
        """joy: LEFT / DOWN / RIGHT / UP bits pressed (active high here); coin: bit 0 coin 1, bit 1 coin 2."""
        self.p1 = 0xFF & ~joy
        self.in0 = 0xFF & ~((START1 if start1 else 0) | (START2 if start2 else 0))
        self.coin = coin

    def coin_interrupts(self):
        """the coins' lines at the frame's start: coin 1's press is an NMI (edge), coin 2's an IRQ held until taken"""
        new = self.coin & ~self.coin_old
        self.coin_old = self.coin
        if new & 2:
            self.irq_line = True
        return new & 1

    # ---- time ----------------------------------------------------------
    def run_frame(self):
        """to the next vertical blank's start (the first call: from the power on at line 0 to line 224)"""
        cpu = self.cpu
        if self.coin_interrupts():
            cpu.nmi()
        end = (VBLANK_LINE + LINES * self.frame) * CYCLES_PER_LINE
        while cpu.cycles < end:
            if self.irq_line and cpu.iff1:
                cpu.irq()
                self.irq_line = False
            cpu.step()
        self.frame += 1

    # ---- rendering -----------------------------------------------------
    def render_raw(self):
        """the 256 x 256 raw bitmap of pens (0-95) as MAME's before the rotation; the visible part is
        [VIS_Y0:VIS_Y1, VIS_X0:VIS_X1].  Upright only (the flip screen is not drawn)."""
        if self.gfx is None:
            self.gfx = Gfx()
        g = self.gfx
        v = self.vram
        attr = np.frombuffer(bytes(v[0x400:0x800]), np.uint8).astype(np.int32)
        code = np.frombuffer(bytes(v[0:0x400]), np.uint8).astype(np.int32) + ((attr & 8) << 5)
        tiles = g.chars[code]                                   # [1024][8][8]
        pens = tiles.astype(np.uint16) + ((attr & 7) * 4)[:, None, None].astype(np.uint16)
        pens[tiles == 0] = 0                                    # (transparent: the bitmap's pen 0)
        pens = pens.reshape(32, 32, 8, 8).transpose(0, 2, 1, 3).reshape(256, 256)
        bmp = np.empty((256, 256), np.uint16)
        for row in range(32):
            sx = v[((row & 3) << 5) | (row >> 2)]
            bmp[row * 8:row * 8 + 8] = np.roll(pens[row * 8:row * 8 + 8], -sx, 1)
        self.draw_sprites(bmp)
        return bmp

    def sprite_list(self):
        """(code, colour, flip x, flip y, x, y, big) in drawing order (the last is on top), as draw_sprites"""
        sr = self.spriteram
        out = []
        for offs in range(0x380, 0x7F, -0x40):
            i = 0
            while i < 0x40 and sr[offs + i]:
                i += 4
            while i > 0:
                i -= 4
                b0 = sr[offs + i]
                if b0 & 0x80:
                    code = sr[offs + i + 1] | ((sr[offs + i + 2] & 0x10) << 4)
                    ypos = (offs >> 2) | (b0 & 0x0F)
                    big = bool(b0 & 0x40)
                    out.append((code >> 2 if big else code, sr[offs + i + 2] & 0x0F, bool(b0 & 0x20), bool(b0 & 0x10),
                                sr[offs + i + 3], ypos - 8 if big else ypos, big))
        return out

    def draw_sprites(self, bmp):
        g = self.gfx
        for code, color, fx, fy, sx, sy, big in self.sprite_list():
            tile = g.big[code] if big else g.small[code]
            if fx:
                tile = tile[:, ::-1]
            if fy:
                tile = tile[::-1, :]
            n = tile.shape[0]
            x0, x1 = max(sx, VIS_X0), min(sx + n, VIS_X1)
            y0, y1 = max(sy, VIS_Y0), min(sy + n, VIS_Y1)
            if x0 >= x1 or y0 >= y1:
                continue
            sub = tile[y0 - sy:y1 - sy, x0 - sx:x1 - sx]
            m = sub != 0
            blk = bmp[y0:y1, x0:x1]
            blk[m] = 32 + color * 4 + sub[m].astype(np.uint16)

    def render_rgb(self):
        """the visible picture as MAME shows it: ROT270, 192 wide, 240 tall"""
        bmp = self.render_raw()[VIS_Y0:VIS_Y1, VIS_X0:VIS_X1]
        rgb = self.gfx.rgb[bmp]                    # [192][240][3]
        return np.ascontiguousarray(rgb.transpose(1, 0, 2)[::-1, :])    # ROT270: raw x 247 at the top


class LadyBugPort(LadyBug):
    """The STE runtime's schedule (src/ladybug.s), one call of run_frame_port an arcade frame.

    The arcade has no frame interrupt: the program polls IN1's VBLANK bits.  The polls are hooks (gen.py HOOKS):
      START  (1FD2, 052E, 175F, 1CA6, 1CB6) wait for the vertical blank: in the active display the frame ends there (the runtime
             draws the picture and waits for the next arcade frame), then the blank begins;
      END    (0532, 213C, 1CAA) wait for its end: the active display begins;
      BUDGET (4524, 459C) the enemies' path search (447D) runs until the blank begins and saves its place: here it
             gets BUDGET_STEPS checks a frame (the arcade's attract mode does 34-60 when it is busy; 30 here: README, Speed),
             then the frame ends.
    Everything else takes no time: IN1 reads the blank (bit 7 high, bit 6 low) from the hooks' phase; `ld a,r` (the
    program's random numbers: the refresh register) reads a 16-bit LFSR (rnd).  The program's stack starts at the odd
    $67FF, where the translation's word pushes would take an address error: both start it at $67FE (SP_FIX; nothing
    addresses the stack but through SP).  At a frame's
    start (the blank's) a coin's press is delivered: coin 1 the NMI, coin 2 the IRQ when enabled (else held), each
    with TOKEN as the interrupted pc and run to its return; the NMI handler may return elsewhere instead ($035F: a
    coin in the attract mode restarts the program there), and the program goes on there."""
    START = (0x1FD2, 0x052E, 0x175F, 0x1CA6, 0x1CB6)
    END = (0x0532, 0x213C, 0x1CAA)
    BUDGET = (0x4524, 0x459C)
    HOOKS = START + END + BUDGET
    TOKEN = 0xFFFE              # (no code there: the dispatch maps it to the runtime's return)
    BUDGET_STEPS = 30
    SP_FIX = {0x0100: 0x67FE, 0x011B: 0x67FE}   # `ld sp,$67FF` (the boot, the restart): the 68000 pushes words to
                                                # even addresses only; the stack is one byte lower (gen.py the same)

    def __init__(self, *a, budget=None, **k):
        super().__init__(*a, **k)
        self.vb = False
        self.steps = 0
        self.resume = None                 # the hook pc the last frame ended at
        self.budget = budget or self.BUDGET_STEPS
        self.rnd_state = 0xACE1
        self.cpu.r_hook = self.rnd             # `ld a,r` reads the port's random byte (src/ladybug.s z80_rnd)
        step = self.cpu.step

        def step_sp():                         # (SP_FIX: the stack one byte lower, at an even address)
            pc = self.cpu.pc
            n = step()
            if pc in self.SP_FIX:
                self.cpu.sp = self.SP_FIX[pc]
            return n
        self.cpu.step = step_sp
        self.hook_kind = {}
        for pcs, kind in ((self.START, 1), (self.END, 2), (self.BUDGET, 3)):
            for pc in pcs:
                self.hook_kind[pc] = kind

    def in1(self):
        return (self.p1 & 0x1F) | 0x20 | (VB_HIGH if self.vb else VB_LOW)

    def rnd(self):
        """`ld a,r`: the refresh register counts the instructions, which the translation does not; a 16-bit LFSR
        instead (Time Pilot's)"""
        s = self.rnd_state
        s = (s >> 1) ^ (0xB400 if s & 1 else 0)
        self.rnd_state = s
        return s & 0xFF

    def hook(self, pc):
        """True: the frame ends here (before the instruction at pc)"""
        kind = self.hook_kind[pc]
        if kind == 1:
            return not self.vb
        if kind == 2:
            self.vb = False
            return False
        if self.vb:
            return False
        self.steps += 1
        return self.steps >= self.budget

    def interrupt(self, vector):
        """the handler at vector with TOKEN as the interrupted pc, to its retn / reti; -> False when it returned
        elsewhere (the program goes on there)"""
        c = self.cpu
        c.push(self.TOKEN)
        c.pc = vector
        for _ in range(2_000_000):
            ret = self.rom[c.pc] == 0xED and self.rom[c.pc + 1] in (0x45, 0x4D) if c.pc < 0x5FFF else False
            c.step()
            if ret:
                if c.pc == self.TOKEN:
                    return True
                return False
        raise RuntimeError("the interrupt at %04X did not return (frame %d)" % (vector, self.frame))

    def run_frame_port(self, limit=50_000_000):
        c = self.cpu
        if self.resume is not None:
            self.vb = True
            self.steps = 0
            back = True
            if self.coin_interrupts():
                c.iff2 = c.iff1
                c.iff1 = 0
                back = self.interrupt(0x66)
                c.iff1 = c.iff2
            if back and self.irq_line and c.iff1:      # (after an NMI that restarted the program: the next frame)
                self.irq_line = False
                c.iff1 = c.iff2 = 0
                back = self.interrupt(0x38)
            if back:
                c.pc = self.resume
        hooks = self.hook_kind
        for _ in range(limit):
            pc = c.pc
            if pc in hooks and self.hook(pc):
                self.resume = pc
                self.frame += 1
                return
            c.step()
        raise RuntimeError("the frame did not end (pc %04X, frame %d)" % (c.pc, self.frame))


def save_png(arr, path, scale=2):
    from PIL import Image
    im = Image.fromarray(np.ascontiguousarray(arr))
    if scale != 1:
        im = im.resize((im.width * scale, im.height * scale), Image.NEAREST)
    im.save(path)


if __name__ == "__main__":
    import time
    frames = int(sys.argv[1]) if len(sys.argv) > 1 else 600
    out = sys.argv[2] if len(sys.argv) > 2 else "ladybug.png"
    m = LadyBug()
    t0 = time.time()
    for f in range(frames):
        m.run_frame()
        if f % 120 == 0:
            print("frame", f, "pc %04X" % m.cpu.pc, "iff", m.cpu.iff1, "im", m.cpu.im)
    print("%.1f s, %.1f frames/s" % (time.time() - t0, frames / (time.time() - t0)))
    print("other writes:", m.io_log[:10])
    save_png(m.render_rgb(), out)
    print("wrote", out)
