"""Frogger (MAME `frogger`, Konami 1981): the reference board, from MAME 0.286 galaxian/galaxian.cpp (machine config
`frogger`: konami_base + konami_sound_1x_ay8910, the map frogger_map, init_frogger), the video in
games/galaxian/tools/gxboard.py (Frogger's nibble-swapped scroll and sprite y, its colour bits, the river's blue).

Main CPU: a Z80 at 3.072 MHz, the NMI at VBLANK (line 240) while $B808 bit 0 is set.  A frame is 264 lines of 192 cycles.
Map (frogger_map, unmapped reads $FF): $0000-$3FFF ROM (12 KB), $8000-$87FF RAM, $8800 the watchdog's read (mirror
$07FF), $A800-$ABFF video RAM (mirrored to $AFFF), $B000-$B0FF object RAM (mirrored to $B7FF), writes $B808 NMI
enable, $B80C / $B810 flip y / x, $B818 / $B81C coin counters (mirror $07E3); $C000-$FFFF the two 8255 PPIs
(frogger_ppi8255_r/_w: address bit 12 PPI 1, bit 13 PPI 0, bits 1-2 the register).  PPI 0: port A IN0, B IN1, C IN2
(inputs, active low); PPI 1: port A the sound latch, B the sound control (bit 3's falling edge raises the sound CPU's
IRQ), C IN3 (0).  The sound board (one AY-3-8910) is games/scramble/tools/ksound.py; here sound_log [(frame, cycle,
command)].
"""
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[2] / 'galaxian' / 'tools'), str(HERE.parents[2] / 'scramble' / 'tools'),
                str(HERE.parents[3] / 'engine')]
from z80 import Z80
from gxboard import Video, VideoState, LINE, FRAME, VBLANK_LINE, load
from ksound import PPI

GAME = 'frogger'
ROMS = ('frogger.26', 'frogger.27', 'frsm3.7')
CYC_TOKEN = 0xFFFE                       # the cycle budget's NMI return token (never code: above the ROM)
CYC_NMI = 11                             # (the NMI's own cycles)
# MAME's defaults: IN1 3 lives (bits 0-1 0), IN2 coinage A 1/1 (0), upright (0)
IN1_DIP, IN2_DIP = 0x00, 0x00


def rom_image():
    rom = b''.join(load(GAME, n) for n in ROMS)
    return rom + bytes(0x4000 - len(rom))


class Frogger:
    """MAME's schedule (run_frame: to the next VBLANK, then the NMI)."""

    def __init__(self, in1_dip=IN1_DIP, in2_dip=IN2_DIP):
        self.mem = bytearray(0x10000)
        self.mem[:0x4000] = rom_image()
        self.in0 = self.in1 = self.in2 = 0xFF
        self.dips = (in1_dip, in2_dip)
        self.nmi_enable = 0
        self.nmi_line = False
        self.flip = [0, 0]
        self.sound_latch = 0
        self.sound_ctrl = 0
        self.sound_log = []
        self.frame = 0
        self.ppi = [PPI(self.ppi0_in, lambda p, v: None), PPI(self.ppi1_in, self.ppi1_out)]
        self.cpu = Z80(self.rd, self.wr)
        self.video = None

    def ppi0_in(self, p):
        if p == 0:
            return self.in0
        if p == 1:
            return (self.in1 & 0xFC) | self.dips[0]
        return (self.in2 & 0x51) | self.dips[1] | 0xA0     # (bits 5, 7 unused: active low, 1)

    def ppi1_in(self, p):
        return 0x00                                         # (IN3)

    def ppi1_out(self, p, v):
        if p == 0:
            self.sound_latch = v
        elif p == 1:
            old, self.sound_ctrl = self.sound_ctrl, v
            if old & 0x08 and not v & 0x08:
                self.sound_log.append((self.frame, self.cpu.cycles, self.sound_latch))

    def rd(self, a):
        if a < 0x4000:
            return self.mem[a]
        if 0x8000 <= a < 0x8800:
            return self.mem[a]
        if 0xA800 <= a < 0xB000:
            return self.mem[0xA800 | (a & 0x3FF)]
        if 0xB000 <= a < 0xB800:
            return self.mem[0xB000 | (a & 0xFF)]
        if a >= 0xC000:
            o = a - 0xC000
            v = 0xFF
            if o & 0x1000:
                v &= self.ppi[1].read((o >> 1) & 3)
            if o & 0x2000:
                v &= self.ppi[0].read((o >> 1) & 3)
            return v
        return 0xFF

    def wr(self, a, v):
        if 0x8000 <= a < 0x8800:
            self.mem[a] = v
        elif 0xA800 <= a < 0xB000:
            self.mem[0xA800 | (a & 0x3FF)] = v
        elif 0xB000 <= a < 0xB800:
            self.mem[0xB000 | (a & 0xFF)] = v
        elif 0xB800 <= a < 0xC000:
            r = a & 0x1C
            if r == 0x08:
                self.nmi_enable = v & 1
                if not v & 1:
                    self.nmi_line = False
            elif r == 0x0C:
                self.flip[1] = v & 1
            elif r == 0x10:
                self.flip[0] = v & 1
        elif a >= 0xC000:
            o = a - 0xC000
            if o & 0x1000:
                self.ppi[1].write((o >> 1) & 3, v)
            if o & 0x2000:
                self.ppi[0].write((o >> 1) & 3, v)

    def run_frame(self):
        c = self.cpu
        target = self.frame * FRAME + VBLANK_LINE * LINE
        while c.cycles < target:
            c.step()
        if self.nmi_enable and not self.nmi_line:
            self.nmi_line = True
            c.nmi()
        self.frame += 1

    def video_state(self, mem=None, frame=None):
        mem = self.mem if mem is None else mem
        st = VideoState(mem[0xA800:0xAC00], mem[0xB000:0xB100])
        st.flip_x, st.flip_y = self.flip
        return st

    def render_rgb(self, rotate=True):
        if self.video is None:
            self.video = Video(GAME)
        return self.video.render_rgb(self.video_state(), rotate)


class FroggerPort(Frogger):
    """The STE runtime's schedule: the Z80 cycle budget (gen.py; budget.json: each block start's cost).  Before a block
    start's first instruction its cost is charged; a negative budget there ends the frame (run_until_poll returns: the
    runtime's cyc_poll).  run_frame_port then adds the frame's cycles and, while $B808 allows it, enters the NMI with
    CYC_TOKEN as its return address (its own cycles charged); the handler's ret to the token goes back to the block
    start (charged already: a budget still negative ends another frame there).  Taken jr cc / djnz / call cc / ret cc
    add 5 / 5 / 7 / 6 cycles, an ldir or lddr 21 x BC - 5 before it (MAME's tables, games/blktiger/tools/z80_cycles.py).  The
    first frame's budget runs to line 240, as MAME's first NMI."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        import json
        from paths import build_dir
        self.cost = {int(k_, 16): v for k_, v in json.loads((build_dir(GAME) / 'budget.json').read_text()).items()}
        self.budget = VBLANK_LINE * LINE
        self.saved = []
        self.charged = False
        self.repeating = False
        self.booted = False
        self.nmi_count = 0
        self.ops = {}

    def op(self, pc):
        o = self.ops.get(pc)
        if o is None:
            from z80dis import decode
            ins = decode(self.mem, pc)
            kind = None
            if ins.mn in ('ldir', 'lddr'):
                kind = 'ldir'
            elif ins.mn in ('jr', 'call', 'ret') and ins.ops and ins.ops[0][0] == 'cc':
                kind = ins.mn
            elif ins.mn == 'djnz':
                kind = 'djnz'
            o = self.ops[pc] = (kind, ins.length, ins.target)
        return o

    def run_until_poll(self, limit=50000000):
        c = self.cpu
        cost = self.cost
        for _ in range(limit):
            pc = c.pc
            if self.repeating:                  # (engine/z80.py steps a block move a pass at a time: charged once)
                c.step()
                self.repeating = c.pc == pc
                continue
            if pc == CYC_TOKEN:
                c.pc = pc = self.saved.pop()
                self.charged = True
            if pc in cost:
                if not self.charged:
                    self.budget -= cost[pc]
                    self.charged = True
                if self.budget < 0:
                    return
            self.charged = False
            kind, length, target = self.op(pc)
            if kind == 'ldir':
                bc = c.bc or 0x10000
                self.budget -= 21 * bc - 5
                c.step()
                self.repeating = c.pc == pc
                continue
            c.step()
            if kind == 'jr' or kind == 'djnz':
                if c.pc != (pc + length) & 0xFFFF:
                    self.budget -= 5
            elif kind == 'call':
                if c.pc == target:
                    self.budget -= 7
            elif kind == 'ret':
                if c.pc != (pc + length) & 0xFFFF:
                    self.budget -= 6
        raise RuntimeError('no end of a frame (pc %04X)' % c.pc)

    def run_frame_port(self):
        c = self.cpu
        if not self.booted:
            self.run_until_poll()
            self.booted = True
        self.budget += FRAME
        if self.nmi_enable:
            self.saved.append(c.pc)
            c.push(CYC_TOKEN)
            c.pc = 0x66
            c.iff2, c.iff1 = c.iff1, 0
            self.budget -= CYC_NMI
            self.charged = False
            self.nmi_count += 1
        self.run_until_poll()
        self.frame += 1


if __name__ == '__main__':
    import time
    g = Frogger()
    t = time.time()
    for _ in range(600):
        g.run_frame()
    print('600 frames in %.1f s, pc %04X, sound commands %d, NMI %d' % (time.time() - t, g.cpu.pc, len(g.sound_log),
                                                                       g.nmi_enable))
