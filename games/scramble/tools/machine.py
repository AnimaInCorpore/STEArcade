"""Scramble (MAME `scramble`, Konami 1981): the reference board, from MAME 0.286 galaxian/galaxian.cpp (machine config
`scramble`: scramble_base = konami_base + konami_sound_2x_ay8910, the map theend_map, the protection theend_protection),
the video in games/galaxian/tools/gxboard.py.

Main CPU: a Z80 at 3.072 MHz, the NMI at VBLANK (line 240) while $6801 bit 0 is set.  A frame is 264 lines of 192 cycles.
Map (theend_map, unmapped reads $FF): $0000-$3FFF ROM, $4000-$47FF RAM, $4800-$4BFF video RAM (mirrored to $4FFF),
$5000-$50FF object RAM (mirrored to $57FF), writes $6801 NMI enable, $6802 coin counter, $6803 the blue background,
$6804 the stars, $6806 / $6807 flip x / y (mirror $07F8), reads $7000 the watchdog; $8000-$FFFF the two 8255 PPIs
(theend_ppi8255_r/_w: address bit 8 PPI 0, bit 9 PPI 1, bits 0-1 the register; both when both bits are set).
PPI 0: port A IN0, B IN1, C IN2 (inputs, active low: IN2 bits 5 and 7 the protection's bit 7, inverted); PPI 1: port A the sound
latch, B the sound control (bit 3's falling edge raises the sound CPU's IRQ, bit 4 mutes), C the protection (a PAL:
theend_protection_w / _r on its output and input).
The sound board (konami_sound_2x_ay8910: a Z80 at 1.789772 MHz, two AY-3-8910) is in ksound.py; here only the latch and
the trigger: sound_log [(frame, cycle, command)].
"""
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[2] / 'galaxian' / 'tools'), str(HERE.parents[3] / 'engine')]
from z80 import Z80
from gxboard import Video, VideoState, LINE, FRAME, VBLANK_LINE, BLINK_FRAMES, load
from ksound import PPI

GAME = 'scramble'
ROMS = ('s1.2d', 's2.2e', 's3.2f', 's4.2h', 's5.2j', 's6.2l', 's7.2m', 's8.2p')
SOUND_ROMS = ('ot1.5c', 'ot2.5d', 'ot3.5e')
# MAME's defaults: IN1 3 lives (bits 0-1 0), IN2 coinage A 1/1 (0), upright (0)
IN1_DIP, IN2_DIP = 0x00, 0x00
BLINK_FX = round(BLINK_FRAMES * 65536)                 # (3,302,860)
VBL_FX = VBLANK_LINE * LINE * 65536 // FRAME           # the VBLANK's place in its frame (59,578)


def rom_image():
    return b''.join(load(GAME, n) for n in ROMS)


def sound_rom():
    return b''.join(load(GAME, n) for n in SOUND_ROMS)


class Scramble:
    """MAME's schedule (run_frame: to the next VBLANK, then the NMI)."""

    def __init__(self, in1_dip=IN1_DIP, in2_dip=IN2_DIP):
        self.mem = bytearray(0x10000)
        self.mem[:0x4000] = rom_image()
        self.in0 = self.in1 = self.in2 = 0xFF         # the players' bits, active low (the DIP bits added on reads)
        self.dips = (in1_dip, in2_dip)
        self.nmi_enable = 0
        self.nmi_line = False
        self.stars_on = 0
        self.background = 0
        self.flip = [0, 0]
        self.prot_state = 0
        self.prot_result = 0
        self.sound_latch = 0
        self.sound_ctrl = 0
        self.sound_log = []                           # (frame, cycle, command) at each trigger
        self.frame = 0
        self.ppi = [PPI(self.ppi0_in, lambda p, v: None), PPI(self.ppi1_in, self.ppi1_out)]
        self.cpu = Z80(self.rd, self.wr)
        self.video = None

    # ---- the PPIs ------------------------------------------------------------------------------------------------
    def ppi0_in(self, p):
        if p == 0:
            return self.in0
        if p == 1:
            return (self.in1 & 0xFC) | self.dips[0]
        prot = (~self.prot_result >> 7) & 1          # (IP_ACTIVE_LOW: MAME inverts the custom bits; MAME 0.286's RAM)
        return (self.in2 & 0x51) | self.dips[1] | prot << 5 | prot << 7

    def ppi1_in(self, p):
        return self.prot_result if p == 2 else 0x00   # (IN3: 0)

    def ppi1_out(self, p, v):
        if p == 0:
            self.sound_latch = v
        elif p == 1:
            old, self.sound_ctrl = self.sound_ctrl, v
            if old & 0x08 and not v & 0x08:
                self.sound_log.append((self.frame, self.cpu.cycles, self.sound_latch))
        else:
            self.protection_w(v)

    def protection_w(self, data):
        self.prot_state = ((self.prot_state << 4) | (data & 0x0F)) & 0xFFFFFFFF
        num1, num2, op = (self.prot_state >> 8) & 15, (self.prot_state >> 4) & 15, self.prot_state & 15
        if op == 0x6:
            self.prot_result ^= 0x80
        elif op == 0x9:
            self.prot_result = min(num1 + 1, 0xF) << 4
        elif op == 0xB:
            self.prot_result = max(num2 - num1, 0) << 4
        elif op == 0xA:
            self.prot_result = 0x00
        elif op == 0xF:
            self.prot_result = max(num1 - num2, 0) << 4

    # ---- the bus -------------------------------------------------------------------------------------------------
    def rd(self, a):
        if a < 0x4000:
            return self.mem[a]
        if a < 0x4800:
            return self.mem[a]
        if a < 0x5000:
            return self.mem[0x4800 | (a & 0x3FF)]
        if a < 0x5800:
            return self.mem[0x5000 | (a & 0xFF)]
        if a < 0x7000:
            return 0xFF
        if a < 0x7800:
            return 0xFF                                # (the watchdog)
        if a < 0x8000:
            return 0xFF
        o = a - 0x8000
        v = 0xFF
        if o & 0x100:
            v &= self.ppi[0].read(o & 3)
        if o & 0x200:
            v &= self.ppi[1].read(o & 3)
        return v

    def wr(self, a, v):
        if 0x4000 <= a < 0x4800:
            self.mem[a] = v
        elif 0x4800 <= a < 0x5000:
            self.mem[0x4800 | (a & 0x3FF)] = v
        elif 0x5000 <= a < 0x5800:
            self.mem[0x5000 | (a & 0xFF)] = v
        elif 0x6800 <= a < 0x7000:
            r = a & 7
            if r == 1:
                self.nmi_enable = v & 1
                if not v & 1:
                    self.nmi_line = False
            elif r == 3:
                self.background = v & 1
            elif r == 4:
                self.stars_on = v & 1
            elif r in (6, 7):
                self.flip[r - 6] = v & 1
        elif a >= 0x8000:
            o = a - 0x8000
            if o & 0x100:
                self.ppi[0].write(o & 3, v)
            if o & 0x200:
                self.ppi[1].write(o & 3, v)

    # ---- frames --------------------------------------------------------------------------------------------------
    def run_frame(self):
        c = self.cpu
        target = self.frame * FRAME + VBLANK_LINE * LINE
        while c.cycles < target:
            c.step()
        if self.nmi_enable and not self.nmi_line:
            self.nmi_line = True
            c.nmi()
        self.frame += 1

    def blink(self, frame):
        """the stars' blink state at frame's picture: MAME's 555 timer (gxboard.BLINK_FRAMES a period) from power-on,
        its periods by the time of the frame's VBLANK, + 1 (MAME's periodic timer fires at time 0 too); in 16.16 frames
        (BLINK_FX, VBL_FX) as the runtime counts them"""
        t = (frame - 1) * 65536 + VBL_FX
        return 1 if t < 0 else (t // BLINK_FX + 1) & 3

    def video_state(self, mem=None, frame=None):
        mem = self.mem if mem is None else mem
        st = VideoState(mem[0x4800:0x4C00], mem[0x5000:0x5100])
        st.stars_on = self.stars_on
        st.background = self.background
        st.flip_x, st.flip_y = self.flip
        st.blink = self.blink(self.frame if frame is None else frame)
        return st

    def render_rgb(self, rotate=True):
        if self.video is None:
            self.video = Video(GAME)
        return self.video.render_rgb(self.video_state(), rotate)


class ScramblePort(Scramble):
    """The STE runtime's schedule, one call of run_frame_port an arcade frame: Galaxian's task loop (Konami kept it):
    $01C1 reads the queue entry at $4000 + [$40A1]; an empty one calls the idle work $0204 and goes round ($01CE
    jr $01C1).  The port's hook is $01CE: there the NMI ($0066 -> $09C0) is delivered (while $6801 allows it) with TOKEN
    as its return address; then the foreground runs until the queue is empty again and the idle work has run once.
    Each sound command (PPI 1 port B bit 3's falling edge) is logged with the frame (sound_log).  `ld a,r` (the game's
    random numbers: $2296, $25FF, $26A3) reads a 16-bit shift register instead of the refresh register."""
    TOKEN = 0x7800                         # (the watchdog's read address: never code)
    IDLE = 0x01CE

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.booted = False
        self.nmi_count = 0
        self.cpu.r_hook = self.rnd             # `ld a,r` reads the port's shift register (Time Pilot's: the refresh
        self.rnd_state = 0xACE1                # register counts the arcade's instructions, which the port cannot)

    def rnd(self):
        s = self.rnd_state
        s = (s >> 1) ^ (0xB400 if s & 1 else 0)
        self.rnd_state = s
        return s & 0xFF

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


if __name__ == '__main__':
    import time
    g = Scramble()
    t = time.time()
    for _ in range(600):
        g.run_frame()
    print('600 frames in %.1f s, pc %04X, stars %d bg %d, sound commands %d, NMI %d' % (
        time.time() - t, g.cpu.pc, g.stars_on, g.background, len(g.sound_log), g.nmi_enable))
