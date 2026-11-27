"""Bomb Jack (MAME `bombjack`, Tehkan 1984): the reference board, from MAME 0.286 tecmo/bombjack.cpp.

CPU: main Z80 at 4 MHz (X1; engine/z80.py).  The sound board (a 3 MHz Z80 and three AY-3-8910 at 1.5 MHz) only hears
the command latch ($B800 write): sound_log keeps (frame, command); tools/sound.py runs it.
Screen: 12 MHz / 2 = 6 MHz pixel clock, 384 x 264 total (a line is 256 Z80 cycles, a frame 67,584: 59.19 Hz), 256 x 224
visible (lines 16-239), ROT90 (MAME's snapshot is 224 wide, 256 high).  VBLANK starts at line 240: the main CPU's NMI
is asserted there while nmi_on ($B000 bit 0) is 1 (a write of 0 clears the line; the edge is what the Z80 takes); the
sound CPU's NMI line follows VBLANK.

Main CPU map: $0000-$7FFF and $C000-$DFFF ROM, $8000-$8FFF RAM, $9000-$93FF video RAM, $9400-$97FF colour RAM,
    $9800-$987F sprite RAM (mirror $0180, write only), $9A00/$9A01 the sprite control latches (mirror $01FE, 4 bits,
    write only), $9C00-$9CFF palette RAM (mirror $0100, xBGR_444 little-endian pairs: 128 colours), $9E00 the
    background latch (mirror $01FF, 5 bits: bits 0-3 the picture, bit 4 on), $B000-$B7FF the I/O (mirror $07F8):
    reads P1, P2, SYSTEM, watchdog, SW1, SW2; writes $B000 nmi_on, $B003 watchdog enable, $B004 flip; $B800 (mirror
    $07FF) the sound latch.  Everything else reads 0.

Video: background 16 x 16 tiles of 16x16 3bpp (bgmaps ROM: code byte at (picture << 9) + cell, attribute at + $100:
colour bits 0-3, flip y bit 7), opaque, drawn only when the latch's bit 4 is set; a 32 x 32 tilemap of 8x8 3bpp
characters (code = video byte + colour RAM bit 4 x 256, colour bits 0-3), pen 0 transparent; then sprites 31 down to 8
(24; the last drawn, 8, on top): 4 bytes (code, attr: colour 0-3 / flip x 6 / flip y 7, y, x), 16x16 3bpp, or 32x32
(code | $40 modulo 64; the odd entry of a pair skipped) for the pairs between the two control latches; y = 241 - y
(32x32: 225 - y), pen 0 transparent.  Pens: colour x 8 + pixel, every layer into the same 128 colours.
"""
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "engine"))
from paths import EXTRACTED
from z80 import Z80
import mamegfx as G

LINE = 256
LINES = 264
FRAME = LINE * LINES
VBLANK_LINE = 240
VISIBLE = (0, 255, 16, 239)
ROMS = ("09_j01b.bin", "10_l01b.bin", "11_m01b.bin", "12_n01b.bin")
ROM_C000 = "13.1r"

# MAME's defaults: SW1 1 coin 1 credit both slots, 3 lives, upright ($40), demo sounds on ($80);
# SW2 bonus none, bird speed hard ($10), enemies hard ($40), special coin easy
SW1, SW2 = 0xC0, 0x50
SYSTEM_IDLE = 0xF0                       # (bits 4-7 unused, active low; coins and starts active high)


def load(name):
    return (EXTRACTED / "bombjack" / name).read_bytes()


def image():
    """the main CPU's 64 KB with the ROMs in place (RAM and I/O 0)"""
    mem = bytearray(0x10000)
    mem[:0x8000] = b"".join(load(n) for n in ROMS)
    mem[0xC000:0xE000] = load(ROM_C000)
    return mem


def palette_rgb(mem):
    """the 128 colours of the palette RAM ($9C00-$9CFF, xBGR_444, the low byte first: GGGGRRRR, ----BBBB)"""
    p = np.frombuffer(bytes(mem[0x9C00:0x9D00]), np.uint8).astype(np.int32)
    lo, hi = p[0::2], p[1::2]
    r, g, b = lo & 15, lo >> 4, hi & 15
    return (np.stack([r, g, b], 1) * 0x11).astype(np.uint8)


class Video:
    def __init__(self):
        planes = [0, 0x2000 * 8, 0x4000 * 8]
        sx = list(range(8)) + list(range(64, 72)) + list(range(256, 264)) + list(range(320, 328))
        sy = list(range(0, 64, 8)) + list(range(128, 192, 8)) + list(range(512, 576, 8)) + list(range(640, 704, 8))
        fg = load("03_e08t.bin") + load("04_h08t.bin") + load("05_k08t.bin")
        self.chars = G.decode_gfx(fg, 8, 8, 512, [0, 0x1000 * 8, 0x2000 * 8], sx[:8], sy[:8], 64)
        bg = load("06_l08t.bin") + load("07_n08t.bin") + load("08_r08t.bin")
        self.bgtiles = G.decode_gfx(bg, 16, 16, 256, planes, sx[:16], sy[:16], 256)
        spr = load("16_m07b.bin") + load("15_l07b.bin") + load("14_j07b.bin")
        self.sprites = G.decode_gfx(spr, 16, 16, 256, planes, sx[:16], sy[:16], 256)
        self.large = G.decode_gfx(spr, 32, 32, 64, planes, sx, sy, 1024)
        self.bgmaps = load("02_p04t.bin") * 2
        self.bg_cache = {}

    def background(self, pic):
        """the 256 x 256 pen pixmap of background picture pic (0-15)"""
        if pic not in self.bg_cache:
            base = pic << 9
            codes = np.frombuffer(self.bgmaps[base:base + 0x100], np.uint8).reshape(16, 16).astype(np.int32)
            attr = np.frombuffer(self.bgmaps[base + 0x100:base + 0x200], np.uint8).reshape(16, 16)
            bm, _ = G.tile_pixmap(self.bgtiles, codes, attr & 15, np.zeros_like(attr), attr & 0x80, 16, 16, 0, 8)
            self.bg_cache[pic] = bm.astype(np.int16)
        return self.bg_cache[pic]

    @staticmethod
    def large_sprite(ctrl, index):
        rev = 1 if ctrl[0] > ctrl[1] else 0
        return ctrl[rev] < index <= ctrl[rev ^ 1]

    def sprite_list(self, mem, ctrl, flip=False):
        """the drawn sprites in order (the last on top): (large, code, colour, flipx, flipy, x, y)"""
        out = []
        for sprite in range(31, 7, -1):
            o = 0x9800 + sprite * 4
            code, attr, y, x = mem[o], mem[o + 1], mem[o + 2], mem[o + 3]
            fx, fy = bool(attr & 0x40), bool(attr & 0x80)
            large = self.large_sprite(ctrl, sprite >> 1)
            if large:
                if sprite & 1:
                    continue
                code |= 0x40
            vpos = 224 if large else 240
            y = vpos + 1 - y
            if flip:
                x, y, fx, fy = vpos - x, vpos - y, not fx, not fy
            out.append((large, code, attr & 15, fx, fy, x, y))
        return out

    def render_raw(self, mem, bg_latch, ctrl, flip=False):
        """the screen's pens [256 rows, 256] (rows 16-239 visible; unrotated) from the main CPU's memory and latches"""
        if bg_latch & 0x10:
            bm = self.background(bg_latch & 15).copy()
            if flip:
                bm = bm[::-1, ::-1].copy()
        else:
            bm = np.zeros((256, 256), np.int16)
        vram = np.frombuffer(bytes(mem[0x9000:0x9400]), np.uint8).reshape(32, 32).astype(np.int32)
        cram = np.frombuffer(bytes(mem[0x9400:0x9800]), np.uint8).reshape(32, 32)
        fg, raw = G.tile_pixmap(self.chars, vram | ((cram & 0x10).astype(np.int32) << 4), cram & 15,
                                np.zeros_like(cram), np.zeros_like(cram), 32, 32, 0, 8)
        if flip:
            fg, raw = fg[::-1, ::-1], raw[::-1, ::-1]
        bm = np.where(raw != 0, fg, bm).astype(np.int16)
        for large, code, colour, fx, fy, x, y in self.sprite_list(mem, ctrl, flip):
            G.draw_gfx(bm, VISIBLE, self.large if large else self.sprites, code, 8 * colour, fx, fy, x, y,
                       lambda s: s == 0)
        return bm

    def render_rgb(self, mem, bg_latch, ctrl, flip=False, rotate=True):
        """the visible picture as MAME's snapshot shows it: [256, 224, 3] rotated (ROT90), else [224, 256, 3]"""
        rgb = palette_rgb(mem)[self.render_raw(mem, bg_latch, ctrl, flip)[VISIBLE[2]:VISIBLE[3] + 1]]
        return np.ascontiguousarray(np.rot90(rgb, -1)) if rotate else rgb


class BombJack:
    def __init__(self, sw1=SW1, sw2=SW2):
        self.mem = image()
        self.system, self.p1, self.p2 = SYSTEM_IDLE, 0, 0
        self.sw1, self.sw2 = sw1, sw2
        self.nmi_on = False
        self.nmi_line = False
        self.bg = 0
        self.ctrl = [0, 0]
        self.flip = False
        self.sound_cmd = 0
        self.sound_log = []
        self.frame = 0
        self.cpu = Z80(self.rd, self.wr)
        self.video = None

    def rd(self, a):
        if a < 0x8000 or 0xC000 <= a < 0xE000 or 0x8000 <= a < 0x9800:
            return self.mem[a]
        if 0x9C00 <= a < 0x9E00:
            return self.mem[0x9C00 | (a & 0xFF)]
        if 0xB000 <= a < 0xB800:
            r = a & 7
            if r == 0:
                return self.p1
            if r == 1:
                return self.p2
            if r == 2:
                return self.system
            if r == 4:
                return self.sw1
            if r == 5:
                return self.sw2
            return 0x00                       # (the watchdog's reset_r and the unused ports)
        return 0x00                           # (write-only and unmapped: MAME's default unmap value)

    def wr(self, a, v):
        if 0x8000 <= a < 0x9800:
            self.mem[a] = v
        elif 0x9800 <= a < 0x9A00:
            self.mem[0x9800 | (a & 0x7F)] = v
        elif 0x9A00 <= a < 0x9C00:
            self.ctrl[a & 1] = v & 15
            self.mem[0x9A00 | (a & 1)] = v & 15
        elif 0x9C00 <= a < 0x9E00:
            self.mem[0x9C00 | (a & 0xFF)] = v
        elif 0x9E00 <= a < 0xA000:
            self.bg = v & 0x1F
            self.mem[0x9E00] = self.bg
        elif 0xB000 <= a < 0xB800:
            r = a & 7
            if r == 0:
                self.nmi_on = bool(v & 1)
                if not self.nmi_on:
                    self.nmi_line = False
            elif r == 4:
                self.flip = bool(v & 1)
        elif 0xB800 <= a < 0xC000:
            self.sound_cmd = v
            self.sound_log.append((self.frame, v))

    def run_frame(self):
        """MAME's schedule: runs to the next VBLANK and starts it (the NMI)."""
        c = self.cpu
        target = (self.frame + 1) * FRAME - (FRAME - VBLANK_LINE * LINE)
        while c.cycles < target:
            c.step()
        if self.nmi_on and not self.nmi_line:
            self.nmi_line = True
            c.nmi()
        self.frame += 1

    def render_raw(self):
        if self.video is None:
            self.video = Video()
        return self.video.render_raw(self.mem, self.bg, self.ctrl, self.flip)

    def render_rgb(self, rotate=True):
        if self.video is None:
            self.video = Video()
        return self.video.render_rgb(self.mem, self.bg, self.ctrl, self.flip, rotate)


# The wait loops of the task kernel (the port's hooks): pc -> (counter, its size or None, resume pc).  Reaching pc with
# the counter nonzero (None: always) means the task spins until the next NMI: the frame's work is done there.  The NMI
# then returns to `resume` (the loop's head, which polls again).  $806E is the frame countdown the NMI decrements
# ($09E2); $0232 is the scheduler's scan with no task ready (jp $0216), $4534 the title's coin / start poll, $49CB the
# end of the play's start-button poll ($49AD-$49D1, which polls until the countdown runs out).
HOOKS = {0x0232: (None, None, 0x0216), 0x4534: (None, None, 0x450B),
         0x09F3: (0x806E, 2, 0x09F3), 0x49CB: (0x806E, 2, 0x49AD)}
for _pc in (0x40D9, 0x41DD, 0x46BB, 0x5136, 0x5348, 0x540A, 0x579D, 0x57B1, 0x57F7, 0x588A, 0x64C2):
    HOOKS[_pc] = (0x806E, 1, _pc)
del _pc


# The boot's self-test ($0120: call $03C7, the ROM checksums and the test screen; call $0720, the RAM test: ~1184
# frames, 20 s, with the NMI off) is skipped: jp $0126 (the RAM, video RAM, palette and latches are cleared there).
SKIP_TESTS = {0x0120: bytes([0xC3, 0x26, 0x01])}


def patched_image():
    mem = image()
    for a, b in SKIP_TESTS.items():
        mem[a:a + len(b)] = b
    return mem


class BombJackPort(BombJack):
    """The STE runtime's schedule, one call of run_frame_port an arcade frame.

    The main CPU's program is a kernel of five tasks preempted by the VBLANK NMI ($0066 -> $01C0: the registers saved
    on the task's stack, the frame's work, then the first ready task resumed or started; $0216-$0232 scans the task
    states while none is ready).  The tasks wait for the NMI in small loops on the countdown $806E (HOOKS).  The port
    delivers the NMI only at a hook that spins (with the hook's resume pc as the return address), so a task that
    overruns its frame on the arcade (rare: stage set-up) finishes its work here before the NMI comes; the arcade's
    play loop ($468D) then skips the rest of its round of calls.
    """

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.mem[:] = patched_image()
        self.booted = False
        self.nmi_count = 0
        self.hook = None

    def spinning(self, pc):
        h = HOOKS.get(pc)
        if h is None:
            return False
        addr, size, _ = h
        if addr is None:
            return True
        v = self.mem[addr] | (self.mem[addr + 1] << 8 if size == 2 else 0)
        return v != 0

    def run_to_hook(self, limit=8 * FRAME):
        """the CPU (at least one instruction) until a hook that spins"""
        c = self.cpu
        end = c.cycles + limit
        while True:
            c.step()
            if c.pc in HOOKS and self.spinning(c.pc):
                self.hook = c.pc
                return
            if c.cycles > end:
                raise RuntimeError('no wait loop reached (pc %04X, frame %d)' % (c.pc, self.frame))

    def run_frame_port(self):
        c = self.cpu
        if not self.booted:
            self.run_to_hook(limit=20 * FRAME)
            self.booted = True
        if self.nmi_on:
            c.iff2, c.iff1 = c.iff1, 0
            c.halted = False
            c.push(HOOKS[self.hook][2])
            c.pc = 0x66
            self.nmi_count += 1
            self.run_to_hook()
        self.frame += 1


if __name__ == "__main__":
    import time
    g = BombJackPort()
    t = time.time()
    for _ in range(600):
        g.run_frame_port()
    print("600 frames in %.1f s, hook %04X, NMIs %d, sound commands %d" % (
        time.time() - t, g.hook, g.nmi_count, len(g.sound_log)))
