"""Galaxian (MAME `galaxian`, Namco 1979): the reference board, from MAME 0.286 galaxian/galaxian.cpp (machine config
`galaxian`: galaxian_base + the discrete sound `galaxian_sound`), the video in gxboard.py.

CPU: a Z80 at 18.432 MHz / 3 / 2 = 3.072 MHz (engine/z80.py), the NMI at VBLANK (line 240) while the NMI enable ($7001
bit 0) is set; writing 0 there clears the line.  A frame is 264 lines of 192 cycles (50,688: 60.6 Hz).
Map (galaxian_map, unmapped reads $FF): $0000-$3FFF ROM (10 KB of it), $4000-$43FF RAM (mirrored to $47FF), $5000-$53FF
video RAM (mirrored to $57FF), $5800-$58FF object RAM (mirrored to $5FFF); reads $6000 IN0, $6800 IN1, $7000 IN2,
$7800 the watchdog (each mirrored over its 2 KB); writes $6000-$6007 (mirror $07F8): start lamps, coin lockout, coin
counter, the sound's LFO frequency bits ($6004-$6007), $6800-$6807 the sound latch (FS1-FS3, HIT, -, FIRE, VOL1, VOL2),
$7001 NMI enable, $7004 the stars, $7006 / $7007 flip x / y, $7800 the sound's pitch.
Inputs (active high): IN0 coin 1, coin 2, left, right, fire, cabinet (DIP), service; IN1 start 1, start 2, the cocktail
player's left, right, fire, coinage (DIP bits 6-7); IN2 bonus (DIP bits 0-1), lives (bit 2).
"""
from pathlib import Path
import sys

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / "engine")]
from z80 import Z80
from gxboard import Video, VideoState, LINE, FRAME, VBLANK_LINE, STAR_PERIOD, load

ROMS = ("galmidw.u", "galmidw.v", "galmidw.w", "galmidw.y", "7l")
# MAME's defaults: IN0 upright, IN1 1 coin 1 credit, IN2 bonus 7000, 3 lives
IN0_DIP, IN1_DIP, IN2_DIP = 0x00, 0x00, 0x04


def rom_image():
    rom = b"".join(load("galaxian", n) for n in ROMS)
    return rom + bytes(0x4000 - len(rom))


class Galaxian:
    """MAME's schedule (run_frame: to the next VBLANK, then the NMI)."""
    GAME = "galaxian"

    def __init__(self, in0_dip=IN0_DIP, in1_dip=IN1_DIP, in2_dip=IN2_DIP):
        self.mem = bytearray(0x10000)
        self.mem[:0x4000] = rom_image()
        self.in0 = self.in1 = 0                  # the players' bits (active high), the DIP switches added on reads
        self.dips = (in0_dip, in1_dip, in2_dip)
        self.nmi_enable = 0
        self.nmi_line = False
        self.stars_on = 0
        self.star_origin = 0
        self.star_origin_frame = 0
        self.flip = [0, 0]
        self.sound = [0] * 8                     # $6800-$6807 bit 0
        self.lfo = [0] * 4                       # $6004-$6007 bit 0
        self.pitch = 0xFF
        self.sound_log = []                      # (frame, register, value): 0-7 the latch, 8-11 the LFO, 12 the pitch
        self.frame = 0
        self.cpu = Z80(self.rd, self.wr)
        self.video = None

    # ---- the bus -------------------------------------------------------------------------------------------------
    def rd(self, a):
        if a < 0x4000:
            return self.mem[a]
        if a < 0x4800:
            return self.mem[0x4000 | (a & 0x3FF)]
        if a < 0x5000:
            return 0xFF
        if a < 0x5800:
            return self.mem[0x5000 | (a & 0x3FF)]
        if a < 0x6000:
            return self.mem[0x5800 | (a & 0xFF)]
        if a < 0x6800:
            return self.in0 | self.dips[0]
        if a < 0x7000:
            return self.in1 | self.dips[1]
        if a < 0x7800:
            return self.dips[2]
        if a < 0x8000:
            return 0xFF                          # (the watchdog: no data, the bus floats high)
        return 0xFF

    def wr(self, a, v):
        if 0x4000 <= a < 0x4800:
            self.mem[0x4000 | (a & 0x3FF)] = v
        elif 0x5000 <= a < 0x5800:
            self.mem[0x5000 | (a & 0x3FF)] = v
        elif 0x5800 <= a < 0x6000:
            self.mem[0x5800 | (a & 0xFF)] = v
        elif 0x6000 <= a < 0x6800:
            r = a & 7
            if r >= 4 and self.lfo[r - 4] != v & 1:
                self.lfo[r - 4] = v & 1
                self.sound_log.append((self.frame, 4 + r, v & 1))
        elif 0x6800 <= a < 0x7000:
            r = a & 7
            if self.sound[r] != v & 1:
                self.sound[r] = v & 1
                self.sound_log.append((self.frame, r, v & 1))
        elif 0x7000 <= a < 0x7800:
            r = a & 7
            if r == 1:
                self.nmi_enable = v & 1
                if not v & 1:
                    self.nmi_line = False
            elif r == 4:
                if not self.stars_on and v & 1:
                    self.stars_enabled_now()
                self.stars_on = v & 1
            elif r in (6, 7):
                self.flip[r - 6] = v & 1
        elif 0x7800 <= a < 0x8000:
            if v != self.pitch:
                self.pitch = v
                self.sound_log.append((self.frame, 12, v))

    # ---- the stars' origin (galaxian_stars_enable_w, stars_update_origin) ----------------------------------------
    def frame_number(self, cycles):
        """MAME's screen frame_number at a cycle: it counts the VBLANK ends (line 16)"""
        return 0 if cycles < 16 * LINE else (cycles - 16 * LINE) // FRAME + 1

    STAR_SKEW = -3                       # (cycles: the write's beam position against the instruction's start, fitted
                                         # to MAME 0.248's stars at frames 300-6000)

    def stars_enabled_now(self):
        c = (self.cpu.cycles + self.STAR_SKEW) % FRAME
        vpos, hpos = c // LINE, (c % LINE) * 6           # (hpos in MAME's three times wider pixels)
        self.star_origin = STAR_PERIOD - (vpos * 512 + hpos)
        self.star_origin_frame = self.frame_number(self.cpu.cycles)

    def star_origin_at(self, frame_number):
        d = -(frame_number - self.star_origin_frame)
        return (self.star_origin + d) % STAR_PERIOD

    # ---- frames --------------------------------------------------------------------------------------------------
    def run_frame(self):
        """to the next VBLANK (line 240), then the NMI if enabled"""
        c = self.cpu
        target = self.frame * FRAME + VBLANK_LINE * LINE
        while c.cycles < target:
            c.step()
        if self.nmi_enable and not self.nmi_line:
            self.nmi_line = True
            c.nmi()
        self.frame += 1

    def video_state(self, mem=None, frame_number=None):
        """what the video hardware draws this frame (mem: a dump of $5000-$58FF, else the machine's own)"""
        mem = self.mem if mem is None else mem
        st = VideoState(mem[0x5000:0x5400], mem[0x5800:0x5900])
        st.stars_on = self.stars_on
        st.flip_x, st.flip_y = self.flip
        st.star_origin = self.star_origin_at(self.frame if frame_number is None else frame_number)
        return st

    def render_rgb(self, rotate=True):
        if self.video is None:
            self.video = Video(self.GAME)
        return self.video.render_rgb(self.video_state(), rotate)


class GalaxianPort(Galaxian):
    """The STE runtime's schedule, one call of run_frame_port an arcade frame.

    The foreground is a task loop (Pooyan's kind): $200A reads the queue entry at $4000 + [$40A1]; bit 7 set means
    empty, and the loop calls $2067 (the idle work: the swarm's rows redrawn from RAM in a 16-frame cycle, the same
    bytes on every pass of a frame) and goes round ($2017 jr $200A).  The NMI handler ($0066) plays the game.  The
    port's hook is $2017, reached after one idle pass with an empty queue: there the NMI is delivered (while $7001
    allows it) with TOKEN as its return address; on its return the foreground goes on at the hook until the queue is
    empty again and the idle work has run once more.  The stars' origin, when $7004 rises, is taken as if the write
    came at line STAR_LINE (the port has no beam position): the picture's stars are MAME's, shifted along the
    generator's sequence.
    """
    TOKEN = 0x8000                         # (unmapped: never code)
    IDLE = 0x2017
    STAR_POS = 28 * 512 + 1098             # (the beam position MAME's attract mode has at the enabling write: line 28)

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.booted = False
        self.nmi_count = 0

    def stars_enabled_now(self):
        self.star_origin = STAR_PERIOD - self.STAR_POS
        self.star_origin_frame = self.frame + 1

    def run_to_idle(self, limit=20000000):
        c = self.cpu
        for _ in range(limit):
            c.step()
            if c.pc == self.IDLE:
                return
        raise RuntimeError('the foreground did not wait (pc %04X, frame %d)' % (c.pc, self.frame))

    def run_frame_port(self):
        c = self.cpu
        if not self.booted:
            self.run_to_idle()
            self.booted = True
        if self.nmi_enable:
            c.iff2, c.iff1 = c.iff1, 0
            c.halted = False
            c.push(self.TOKEN)
            c.pc = 0x66
            for _ in range(5000000):
                c.step()
                if c.pc == self.TOKEN:
                    break
            else:
                raise RuntimeError('the NMI did not return (frame %d)' % self.frame)
            self.nmi_count += 1
            c.pc = self.IDLE
        self.run_to_idle()
        self.frame += 1

    def video_state(self, mem=None, frame_number=None):
        return super().video_state(mem, self.frame if frame_number is None else frame_number)


if __name__ == "__main__":
    import time
    g = Galaxian()
    t = time.time()
    for _ in range(600):
        g.run_frame()
    print("600 frames in %.1f s, pc %04X, stars %d origin %d, sound events %d" % (
        time.time() - t, g.cpu.pc, g.stars_on, g.star_origin, len(g.sound_log)))
