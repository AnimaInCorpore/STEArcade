"""Pengo (Sega, 1982; MAME set `pengo`, machine `pengou`) arcade machine model around the reference Z80 (MAME
pacman/pengo.cpp, pacman_v.cpp): Pac-Man's board with a 32 KB program, twice the graphics and banks.

One Z80 at 3.072 MHz (18.432 MHz / 6), the screen 384 x 264 pixel clocks at 6.144 MHz: 192 CPU cycles a line, 50688 a
frame, 60.606 Hz (as Pac-Man).  Memory map (pengo_map; no mirrors):
  0000-7FFF ROM (epr-5128 ... epr-5135a)
  8000-83FF video RAM (tile codes), 8400-87FF colour RAM, 8800-8FEF RAM,
  8FF0-8FFF sprite RAM 1 (per sprite: code << 2 | flip y << 1 | flip x, colour)
  9000-901F Namco WSG registers (write; kept in .sound), 9020-902F sprite RAM 2 (write only: per sprite y, x)
  9040-9047 latch (write, D0): 0 IRQ enable, 1 sound enable, 2 palette bank, 3 flip screen, 4-5 coin counters,
            6 colour lookup bank, 7 tile / sprite bank
  9070 watchdog (write; not modelled)
  reads: 9000-903F DSW1, 9040-907F DSW0, 9080-90BF IN1, 90C0-90FF IN0
Interrupt: IM 1 (rst $38) at the vertical blank (line 224) while latch bit 0 is set; a level, held until the CPU writes
bit 0 = 0 (the handler does at its start).

Reference renderer (pacman_v.cpp screen_update_pacman with VIDEO_START pengo): 36 x 28 tiles (the Namco column/row
mapping), 8 sprites of 16 x 16 (no xoffsethack: all eight at the same offset), 2 bits a pixel, ROT90.  The banks: the
tile and sprite codes get latch bit 7 as their high bit (512 tiles, 128 sprites), the colours latch bit 6 as bit 5 (64
colour sets of the lookup PROM's first 256 entries) and latch bit 2 as bit 6 (the palette PROM's second 16 colours).
Colours from MAME's resistor weights (Pac-Man's network); a sprite pen is transparent where its lookup entry is 0
(MAME's transpen_mask of the colour & $3F), tiles are opaque.  The flip screen (cocktail, player 2) turns both the
tile map and the sprites by 180 degrees (tilemap set_flip; MAME's sprite code does not flip the sprites, see Pengo.render_raw).
"""
import importlib.util
import os
import sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "..", "engine")]
from z80 import Z80
from paths import EXTRACTED
_zspec = importlib.util.spec_from_file_location("z80_cycles", os.path.join(HERE, "..", "..", "blktiger", "tools",
                                                                          "z80_cycles.py"))
z80_cycles = importlib.util.module_from_spec(_zspec)  # MAME's Z80 cycle tables (Black Tiger's cycle budget)
_zspec.loader.exec_module(z80_cycles)
sys.modules.setdefault("z80_cycles", z80_cycles)
table_cycles, IRQ_IM1 = z80_cycles.cycles, z80_cycles.IRQ_IM1

_spec = importlib.util.spec_from_file_location("pacman_machine", os.path.join(HERE, "..", "..", "pacman", "tools",
                                                                               "machine.py"))
pm = importlib.util.module_from_spec(_spec)         # Pac-Man's model: the gfx decode, the resistor weights, save_png
_saved = list(sys.path)
_spec.loader.exec_module(pm)
sys.path[:] = _saved                                # (it puts its own folder first)
decode_gfx, resistor_weights, combine, save_png = pm.decode_gfx, pm.resistor_weights, pm.combine, pm.save_png

ROMDIR = str(EXTRACTED / "pengo")
PROGRAM = ("epr-5128.ic8", "epr-5129.ic7", "epr-5130.ic15", "epr-5131a.ic14", "epr-5132.ic21", "epr-5133.ic20",
           "epr-5134.ic32", "epr-5135a.ic31")

CYCLES_PER_LINE = 192
LINES = 264
CYCLES_PER_FRAME = CYCLES_PER_LINE * LINES   # 50688, 60.606 Hz
VBLANK_LINE = 224

# Inputs (active low).  IN0: up 01, down 02, left 04, right 08, coin1 10, coin2 20, coin3 40, push (button) 80.
# IN1: the same for player 2 (cocktail), service 10, start1 20, start2 40, button 2 80.
UP, DOWN, LEFT, RIGHT = 0x01, 0x02, 0x04, 0x08
BUTTON = 0x80
COIN1 = 0x10
SERVICE = 0x10
START1, START2 = 0x20, 0x40
DSW0_DEFAULT = 0x10 | 0x20 | 0x80   # bonus 30000, demo sounds on, upright, 3 lives, rack test off, medium
DSW1_DEFAULT = 0xCC                 # coin A 1C1C, coin B 1C1C


def load(name):
    with open(os.path.join(ROMDIR, name), "rb") as f:
        return f.read()


class Gfx:
    """Decoded characters (2 banks x 256), sprites (2 x 64), the 32 colours and the 64 x 4 colour lookup table."""

    def __init__(self):
        step4 = lambda s: [s, s + 1, s + 2, s + 3]
        step8 = lambda s, d: [s + d * i for i in range(8)]
        g1, g2 = load("epr-1640.ic92"), load("epr-1695.ic105")    # each: 4 KB tiles, then 4 KB sprites
        gfx = g1[:0x1000] + g2[:0x1000] + g1[0x1000:] + g2[0x1000:]   # MAME's gfx1 region (ROM_CONTINUE)
        self.chars = decode_gfx(gfx[:0x2000], 8, 8, (0, 4), step4(64) + step4(0), step8(0, 8), 16)
        self.sprites = decode_gfx(gfx[0x2000:], 16, 16, (0, 4),
                                  step4(64) + step4(128) + step4(192) + step4(0),
                                  step8(0, 8) + step8(256, 8), 64)
        prom = load("pr1633.ic78")
        rw, gw, bw = resistor_weights([(1000, 470, 220), (1000, 470, 220), (470, 220)])
        self.palette = []
        for c in prom:
            bit = lambda n: (c >> n) & 1
            self.palette.append((combine(rw, bit(0), bit(1), bit(2)), combine(gw, bit(3), bit(4), bit(5)),
                                 combine(bw, bit(6), bit(7))))
        self.lut = [v & 0x0f for v in load("pr1634.ic88")[:256]]   # (colour & $3F) * 4 + pen -> palette (in a bank)
        self.rgb = np.array(self.palette + [(0, 0, 0)], np.uint8)       # index 32: black


class Pengo:
    def __init__(self, dsw0=DSW0_DEFAULT, dsw1=DSW1_DEFAULT, frame_line=VBLANK_LINE):
        """frame_line: the screen line a frame starts at.  224, the start of the vertical blank, is MAME's phase: the
        frame ends where MAME draws the screen, so render_raw after run_frame is MAME's picture of that frame."""
        self.frame_line = frame_line
        self.rom = b"".join(load(n) for n in PROGRAM)
        self.ram = bytearray(0x1000)          # 8000-8FFF
        self.sprite2 = bytearray(0x10)        # 9020-902F
        self.sound = bytearray(0x20)          # 9000-901F
        self.latch = [0] * 8
        self.in0 = 0xff
        self.in1 = 0xff
        self.dsw0 = dsw0
        self.dsw1 = dsw1
        self.cpu = Z80(self.rd8, self.wr8, io_out=self.io_out)
        self.cpu.afmask = 0xC1                # as the translation keeps them (S Z C), like the other Z80 ports
        self.cpu.step = self._mame_step(self.cpu.step)
        self.irq_line = False
        self.frame = 0
        self.gfx = None
        self.io_log = []
        self.sound_log = None                 # a list to collect (frame, cycle, register, value) of the WSG writes
        self.unmapped = []                    # (pc, address, 'r'/'w') outside the map

    def _mame_step(self, step0):
        """the core's step with MAME's cycle counts (z80_cycles: the tables of MAME's z80.cpp).  engine/z80.py charges
        the (ix+d) / (iy+d) instructions 4 cycles more than MAME (ld a,(ix+d) 23 instead of 19); Pengo's play runs free,
        paced by the Z80's time, so the reference has to count as MAME does (the drift showed against MAME from frame
        800 on, 2026-11-27).  Taken branches, repeating ldir passes: the table's extra cycles."""
        cache = {}
        cpu = self.cpu
        rd = self.rd8

        def step():
            if cpu.halted:
                return step0()
            pc = cpu.pc
            t = cache.get(pc)
            if t is None or pc >= 0x8000:
                t = table_cycles(bytes(rd((pc + i) & 0xffff) for i in range(4)))
                if pc < 0x8000:
                    cache[pc] = t
            n = step0()
            base, extra = t
            real = base + extra if extra and n > base else base
            cpu.cycles += real - n
            return real
        return step

    # ---- bus -----------------------------------------------------------
    def rd8(self, a):
        if a < 0x8000:
            return self.rom[a]
        if a < 0x9000:
            return self.ram[a - 0x8000]
        if a < 0x9100:
            r = a & 0xc0
            if r == 0x00:
                return self.dsw1
            if r == 0x40:
                return self.dsw0
            if r == 0x80:
                return self.in1
            return self.in0
        self.unmapped.append((self.cpu.pc, a, 'r'))
        return 0x00                           # (MAME's unmapped read on this map: 0)

    def wr8(self, a, v):
        if a < 0x8000:
            return
        if a < 0x9000:
            self.ram[a - 0x8000] = v
            return
        if a < 0x9020:
            self.sound[a & 0x1f] = v & 0x0f
            if self.sound_log is not None:
                self.sound_log.append((self.frame, self.cpu.cycles, a & 0x1f, v & 0x0f))
        elif a < 0x9030:
            self.sprite2[a & 0x0f] = v
        elif 0x9040 <= a < 0x9048:
            self.latch_w(a & 7, v & 1)
        elif a == 0x9070:
            pass                              # watchdog
        else:
            self.unmapped.append((self.cpu.pc, a, 'w'))

    def latch_w(self, bit, v):
        self.latch[bit] = v
        if bit == 0 and not v:
            self.irq_line = False

    def io_out(self, port, v):
        self.io_log.append((self.frame, port & 0xff, v))

    # ---- inputs --------------------------------------------------------
    def set_inputs(self, joy=0, coin=False, start1=False, start2=False, button=False):
        """joy: UP / DOWN / LEFT / RIGHT bits pressed (active high here)."""
        self.in0 = 0xff & ~joy & ~(COIN1 if coin else 0) & ~(BUTTON if button else 0)
        self.in1 = 0xff & ~(START1 if start1 else 0) & ~(START2 if start2 else 0)

    # ---- time ----------------------------------------------------------
    def run_frame(self):
        """One frame from line frame_line: the IRQ is raised at the vertical blank (line 224) and held until the program
        clears latch bit 0 (MAME: vblank_irq, irq_mask_w)."""
        cpu = self.cpu
        start = cpu.cycles
        vbl = start + ((VBLANK_LINE - self.frame_line) % LINES) * CYCLES_PER_LINE
        end = start + CYCLES_PER_FRAME
        if self.frame == 0 and cpu.cycles == 0 and self.frame_line == VBLANK_LINE:
            end = vbl = start + VBLANK_LINE * CYCLES_PER_LINE    # (power on at line 0: MAME's first frame ends at
                                                                 # the first vertical blank; the game runs free)
        raised = False
        while cpu.cycles < end:
            if not raised and cpu.cycles >= vbl:
                raised = True
                if self.latch[0]:
                    self.irq_line = True
            if self.irq_line and cpu.iff1:
                self.on_irq(cpu.pc)
                cpu.irq()
            cpu.step()
        self.frame += 1

    def on_irq(self, pc):
        """(a hook: the pc the IRQ interrupts)"""

    # ---- rendering -----------------------------------------------------
    def render_raw(self):
        """288 x 224 (x, y) bitmap of palette indices (0-31), as MAME's screen before the rotation."""
        if self.gfx is None:
            self.gfx = Gfx()
        g = self.gfx
        bmp = np.zeros((224, 288), np.uint8)
        ram = self.ram
        lut = np.array(g.lut, np.uint8).reshape(64, 4)
        gb = self.latch[7]
        cb = self.latch[6] << 5
        pb = self.latch[2] << 4                # the palette bank: index + 16
        for row in range(28):
            for col in range(36):
                r, c = row + 2, col - 2
                if c & 0x20:
                    idx = r + ((c & 0x1f) << 5)
                else:
                    idx = c + (r << 5)
                code = ram[idx] | (gb << 8)
                color = (ram[0x400 + idx] & 0x1f) | cb
                bmp[row * 8:row * 8 + 8, col * 8:col * 8 + 8] = lut[color][g.chars[code]] + pb
        if self.latch[3]:
            bmp = bmp[::-1, ::-1]               # (the tile map's flip: the whole layer turned)
        # sprites: 7 down to 0 (Pengo: no xoffsethack), clipped to x 16-271, each also drawn 256 to the left
        for offs in range(14, -2, -2):
            flags = ram[0xff0 + offs]
            code = (flags >> 2) | (gb << 6)
            color = (ram[0xff0 + offs + 1] & 0x1f) | cb
            sx = 272 - self.sprite2[offs + 1]
            sy = self.sprite2[offs] - 31
            tile = g.sprites[code]
            if flags & 1:
                tile = tile[:, ::-1]
            if flags & 2:
                tile = tile[::-1, :]
            pens = lut[color][tile]
            opaque = pens != 0
            pens = pens + pb
            for x0 in (sx, sx - 256):
                ys0, ys1 = max(sy, 0), min(sy + 16, 224)
                xs0, xs1 = max(x0, 16), min(x0 + 16, 272)
                if ys0 >= ys1 or xs0 >= xs1:
                    continue
                sub = pens[ys0 - sy:ys1 - sy, xs0 - x0:xs1 - x0]
                m = opaque[ys0 - sy:ys1 - sy, xs0 - x0:xs1 - x0]
                blk = bmp[ys0:ys1, xs0:xs1]
                blk[m] = sub[m]
        return bmp

    def render_rgb(self):
        bmp = self.render_raw()
        rgb = self.gfx.rgb[bmp]                  # [y][x][3], 224 x 288
        return rgb.transpose(1, 0, 2)[:, ::-1]   # ROT90: 288 tall, 224 wide


RAM_CODE = (0x8C24, 0x8C26)             # `CB op / ret`, built by the program at $8C24 (gen.py RAM_CODE)


class PengoPort(Pengo):
    """The STE runtime's schedule (src/pengo.s cyc_poll, tools/gen.py's cycle budget), one call of run_frame_port an
    arcade frame.

    The budget (cyc) starts at the first vertical blank's cycle (224 lines) and gets a frame's 50688 cycles at every
    frame end.  At every block start of the translation (budget.json: gen.py's block starts and their costs) the block's
    cycles are charged before it runs, then the poll: a negative budget ends an arcade frame (run_frame_port returns
    there: the picture is the port's) and gets the next frame's cycles; the IRQ is pending from a frame end with latch
    bit 0 set and taken (13 cycles, rst $38) at the first poll where IFF1 allows (under di frames go on passing, the
    IRQ stays pending; the port's ei then makes the next block poll: cyc_ei).  The handler's reti returns to the poll
    site, which polls again without a charge.  Dynamic charges as the translation: taken jr cc / djnz +5,
    call cc +7, ret cc +6; ldir 21 * BC - 5 at once, cpir 21 * n - 5 for its n passes (no poll inside); `djnz $` all its 13 * B - 5 at once, B = 0.
    The frame waits ($28D4, $28DE) the translation skips run here as loops: the same budget.
    """

    def __init__(self, *a, budget=None, **k):
        super().__init__(*a, **k)
        if budget is None:
            import json
            from paths import build_dir
            budget = json.loads((build_dir("pengo") / "budget.json").read_text())
        self.costs = {int(p, 16): n for p, n in budget["starts"].items()}
        self.djnz_self = {int(p, 16) for p in budget["djnz_self"]}
        self.ack = budget["irq_ack"]
        self.cyc = VBLANK_LINE * CYCLES_PER_LINE
        self.framed = False             # a frame end reported (run_frame_port returned there), not yet passed
        self.pend = False               # the IRQ line: raised at a frame end with latch bit 0, taken when IFF1 allows
        self.mid_poll = False           # run_frame_port returned inside a poll (the next call goes on there)
        self.resume = None              # (pc, sp): where the handler's reti returns into the poll
        self.skip_charge = False
        self.irq_count = 0
        self.info = {}

    def _info(self, pc):
        """(conditional extra, length, kind): kind 'ldir', 'reti', 'cond' or ''"""
        t = self.info.get(pc)
        if t is None or pc >= 0x8000:
            from z80dis import decode
            if pc < 0x8000:
                ins = decode(self.rom + bytes(0x10000 - len(self.rom)), pc)
                code = self.rom[pc:pc + ins.length]
            elif pc in RAM_CODE:
                mem = bytearray(0x10000)
                mem[pc:pc + 4] = bytes(self.rd8(pc + i) for i in range(4))
                ins = decode(mem, pc)
                code = bytes(mem[pc:pc + ins.length])
            else:
                raise RuntimeError("the port's schedule runs code at %04X (RAM)" % pc)
            base, extra = table_cycles(code)
            kind = ins.mn if ins.mn in ('ldir', 'cpir') else 'reti' if ins.mn == 'reti' else                 'cond' if ins.flow in ('jcc', 'ccall', 'cret') and extra else ''
            if ins.mn in ('lddr', 'cpdr', 'inir', 'indr', 'otir', 'otdr'):
                raise RuntimeError('%s at %04X: no dynamic charge' % (ins.mn, pc))
            t = self.info[pc] = (extra, ins.length, kind)
        return t

    def _poll(self):
        """cyc_poll; True: an arcade frame ends here (the caller stops before the instruction; the next call goes on)"""
        cpu = self.cpu
        while True:
            if self.cyc < 0:
                if not self.framed:
                    self.framed = True
                    self.mid_poll = True
                    return True
                self.framed = False
                if self.latch[0]:
                    self.pend = True        # (a level: pending under di, frames go on passing)
                self.cyc += CYCLES_PER_FRAME
            if self.pend and cpu.iff1:
                self.pend = False
                if self.latch[0]:
                    self.cyc -= self.ack
                    cpu.halted = False
                    cpu.iff1 = cpu.iff2 = 0
                    self.resume = (cpu.pc, cpu.sp)
                    cpu.push(cpu.pc)
                    cpu.pc = 0x38
                    self.irq_count += 1
                    return False
            if self.cyc >= 0:
                return False

    def run_frame_port(self, limit=50_000_000):
        cpu = self.cpu
        step = cpu.step
        for _ in range(limit):
            pc = cpu.pc
            if self.mid_poll or self.skip_charge:
                # back at a poll site whose block is charged: the frame end's return (mid_poll) or the handler's
                # reti into cyc_poll (skip_charge): the poll goes on, then the block runs
                self.mid_poll = self.skip_charge = False
                if self._poll():
                    self.frame += 1
                    return
                if cpu.pc != pc:
                    continue                    # (the IRQ was taken: its handler's first block)
                charged = True
            else:
                n = self.costs.get(pc)
                if pc == 0x8C24:                # (the RAM routine: CB op / ret, a block of its own: pengo.s Z8C24)
                    n = (12 if self.ram[0xC25] & 0xC0 == 0x40 else 15) + 10
                charged = n is not None
                if charged:
                    self.cyc -= n
                    if self._poll():
                        self.frame += 1
                        return
                    if cpu.pc != pc:
                        continue
            if charged and pc in self.djnz_self:
                self.cyc -= 13 * ((cpu.b - 1) & 255)
                cpu.b = 0
                cpu.pc = pc + 2
                continue
            extra, length, kind = self._info(pc)
            if kind == 'ldir':
                bc = cpu.b << 8 | cpu.c
                self.cyc -= 21 * (bc or 0x10000) - 5
                while cpu.pc == pc:
                    step()
                continue
            if kind == 'cpir':
                bc = cpu.b << 8 | cpu.c
                while cpu.pc == pc:
                    step()
                n = (bc - (cpu.b << 8 | cpu.c)) & 0xffff or 0x10000
                self.cyc -= 21 * n - 5
                continue
            step()
            if kind == 'cond' and cpu.pc != (pc + length) & 0xffff:
                self.cyc -= extra
            elif kind == 'reti':
                if self.resume and cpu.pc == self.resume[0] and cpu.sp == self.resume[1]:
                    self.skip_charge = True
                self.resume = None
        raise RuntimeError('no frame end (pc %04X, frame %d)' % (cpu.pc, self.frame))


if __name__ == "__main__":
    import time
    frames = int(sys.argv[1]) if len(sys.argv) > 1 else 600
    out = sys.argv[2] if len(sys.argv) > 2 else "pengo.png"
    m = Pengo()
    t0 = time.time()
    for f in range(frames):
        m.run_frame()
        if f % 120 == 0:
            print("frame", f, "pc %04X" % m.cpu.pc, "latch", m.latch)
    print("%.1f s, %.1f frames/s" % (time.time() - t0, frames / (time.time() - t0)))
    print("port writes:", m.io_log[:10], "unmapped:", m.unmapped[:10])
    save_png(m.render_rgb(), out)
    print("wrote", out)
