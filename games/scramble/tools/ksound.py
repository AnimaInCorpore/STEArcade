"""The Konami sound board of Scramble and Frogger (MAME 0.286 galaxian/galaxian.cpp: konami_sound_2x_ay8910 and
konami_sound_1x_ay8910): the reference, the model of the STE's schedule and its YM mix-down.  After Pooyan's
(games/pooyan/tools/sound.py, Time Pilot's board: the same driver design).

    b = KBoard('scramble')                      # or 'frogger'

The board: a Z80 at 14.318181 MHz / 8 = 1.789772 MHz, its IRQ (IM 1, HOLD_LINE) raised by the main board's PPI 1 port B
bit 3 falling edge, the command in PPI 1 port A, read through AY #0's port A.  AY #0's port B reads the timer
(konami_sound_timer_r: the cycles x 8 mod 40960; bit 7 the last divide-by-2, high for the second 2560 cycles of every
5120; Frogger swaps bits 3 and 5).  The AYs are on the I/O ports (MAME's decoding is simplistic: several bits at once
are possible; the driver uses one at a time):
* Scramble (konami_sound_map / _portmap): ROM $0000-$1FFF (ot1-ot3: $0000-$17FF), RAM $8000-$83FF (mirror $6C00),
  stores to $9000-$9FFF (mirror $6000) set the RC filters; ports: writes bit 4 AY #1's address, else bit 5 its data;
  bit 6 AY #0's address, else bit 7 its data; reads bit 5 AY #1's data, bit 7 AY #0's (ANDed).
* Frogger (frogger_sound_map / _portmap, global mask $7FFF): ROM $0000-$1FFF (608, 609, 610; the first with D0 and D1
  swapped: decode_frogger_sound), RAM $4000-$43FF (mirror $1C00), stores to $6000-$6FFF (mirror $1000) the filters;
  ports: writes bit 6 AY #0's data, else bit 7 its address; reads bit 6 its data.
The AYs (MAME ay8910.cpp, as Pooyan's): an address write with a non-zero upper nibble deselects the chip; register
reads are masked to the register's width; the ports read their callbacks when they are inputs.

The driver (both games: Konami's, as Pooyan's): its loop's head LOOP (`ei`), waits for the timer's bit 7 to fall and
rise, then TICK (`di`) and the slots, back to LOOP; the IRQ handler $0038 reads the command into a slot.  Scramble:
LOOP $02B2, TICK $02C7; Frogger: LOOP $0136, TICK $014D (its wait loop also counts in $403F, which the STE's
schedule leaves out).
MameBoard: the sound CPU at its clock, each command at the main CPU's instant; TickBoard: the STE's schedule (each
arcade frame the commands of the frame before through the IRQ handler, then TICKS_FX ticks from TICK to LOOP);
STEBoard: TickBoard and the YM (each frame the three loudest audible channels of the AYs' on the YM2149's three, the
periods x 2000000 / 1789772).
"""
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[2] / 'galaxian' / 'tools'), str(HERE.parents[3] / 'engine')]
from z80 import Z80
from gxboard import load, FRAME, bitswap01

CLOCK = 14318181 // 8
MAIN_CLOCK = 3072000
TICK_CYCLES = 5120
TICKS_FX = round(CLOCK * FRAME * 65536 / (MAIN_CLOCK * TICK_CYCLES))


def ticks_fx(game):
    """the driver's ticks an arcade frame, 16.16: Scramble waits for the timer's bit 7 (every 5120 cycles: 5.768 a
    frame), Frogger for its bit 3 (MAME's bit 5 of the counter, swapped: every 2560 cycles: 11.536 a frame)"""
    return round(CLOCK * FRAME * 65536 / (MAIN_CLOCK * GAMES[game]['tick_cycles']))
YM_CLOCK = 2000000
TOKEN = 0xFFFE
RAM_BASE = {'scramble': 0x8000, 'frogger': 0x4000}       # (the RAM's own addresses: the translation's block)
AY_MASK = (0xFF, 0x0F, 0xFF, 0x0F, 0xFF, 0x0F, 0x1F, 0xFF, 0x1F, 0x1F, 0x1F, 0xFF, 0xFF, 0x0F, 0xFF, 0xFF)
GAMES = {'scramble': dict(roms=('ot1.5c', 'ot2.5d', 'ot3.5e'), chips=2, loop=0x02B2, tick=0x02C7, tick_cycles=5120),
         'frogger': dict(roms=('frogger.608', 'frogger.609', 'frogger.610'), chips=1, loop=0x0136, tick=0x014D,
                         tick_cycles=2560,
                         # the sound commands' handlers: `ld hl,$01A7 / call $019D` (add a,a ... jp (hl)), which the
                         # discovery's hl_tables does not take for a jump; the coverage missed 6 of them ($06EB: the
                         # MARP recording, 2026-12-16)
                         tables=((0x01A7, 25),))}


def rom(game):
    code = bytearray(b''.join(load(game, n) for n in GAMES[game]['roms']))
    if game == 'frogger':
        for i in range(0x800):
            code[i] = bitswap01(code[i])
    return bytes(code)


def timer(cycles, game):
    c = (cycles * 8) % 40960
    hibit = 0
    if c >= 20480:
        hibit, c = 1, c - 20480
    v = hibit << 7 | ((c >> 14) & 1) << 6 | ((c >> 13) & 1) << 5 | ((c >> 11) & 1) << 4 | 0x0E
    if game == 'frogger':
        v = (v & ~0x28) | ((v >> 3) & 1) << 5 | ((v >> 5) & 1) << 3
    return v


def ram_index(game, a):
    """the RAM byte of an address, or None"""
    if game == 'scramble':
        return (a & 0x3FF) if a >= 0x8000 and (a & ~0x6C00) & 0xFC00 == 0x8000 else None
    a &= 0x7FFF
    return (a & 0x3FF) if (a & ~0x1C00) & 0xFC00 == 0x4000 else None


def is_filter(game, a):
    if game == 'scramble':
        return a >= 0x8000 and (a & ~0x6000) & 0xF000 == 0x9000
    return (a & 0x7FFF) & 0xE000 == 0x6000


def port_write(game, port):
    """-> [(chip, is_address)] the port's write reaches"""
    if game == 'scramble':
        out = []
        if port & 0x10:
            out.append((1, True))
        elif port & 0x20:
            out.append((1, False))
        if port & 0x40:
            out.append((0, True))
        elif port & 0x80:
            out.append((0, False))
        return out
    if port & 0x40:
        return [(0, False)]
    if port & 0x80:
        return [(0, True)]
    return []


def port_read(game, port):
    """-> [chip] whose data the port's read ANDs"""
    if game == 'scramble':
        return [k for k, bit in ((1, 0x20), (0, 0x80)) if port & bit]
    return [0] if port & 0x40 else []


class PPI:
    """an 8255 in mode 0: the control word sets the ports' directions (and clears the outputs), bit set / reset writes
    port C's output bits; reads of an input port call inp(port), output latches are read back"""

    def __init__(self, inp, out):
        self.inp, self.out = inp, out
        self.ctrl = 0x9B                         # (all inputs after reset)
        self.latch = [0, 0, 0]

    def inputs(self):
        c = self.ctrl
        return bool(c & 0x10), bool(c & 0x02), (0xF0 if c & 0x08 else 0) | (0x0F if c & 0x01 else 0)

    def read(self, r):
        a_in, b_in, c_in = self.inputs()
        if r == 0:
            return self.inp(0) if a_in else self.latch[0]
        if r == 1:
            return self.inp(1) if b_in else self.latch[1]
        if r == 2:
            v = self.inp(2) if c_in else 0
            return (v & c_in) | (self.latch[2] & ~c_in & 0xFF)
        return 0xFF

    def write(self, r, v):
        if r < 3:
            self.latch[r] = v
            a_in, b_in, c_in = self.inputs()
            if (r == 0 and not a_in) or (r == 1 and not b_in) or (r == 2 and c_in != 0xFF):
                self.out(r, v if r < 2 else self.latch[2] | c_in)
        elif v & 0x80:
            self.ctrl = v
            self.latch = [0, 0, 0]
            a_in, b_in, c_in = self.inputs()
            for p, ins in ((0, a_in), (1, b_in)):
                if not ins:
                    self.out(p, 0)
            if c_in != 0xFF:
                self.out(2, c_in)
        else:
            bit = (v >> 1) & 7
            self.latch[2] = (self.latch[2] & ~(1 << bit)) | ((v & 1) << bit)
            a_in, b_in, c_in = self.inputs()
            if c_in != 0xFF:
                self.out(2, self.latch[2] | c_in)


class KBoard:
    """the board around engine/z80.py; ay[k][16] the register files, writes [(cycle, chip, reg, v)]"""

    def __init__(self, game, code=None):
        self.game = game
        g = GAMES[game]
        self.chips = g['chips']
        code = rom(game) if code is None else code
        self.mem = bytearray(0x10000)
        self.mem[:len(code)] = code
        self.ram = bytearray(0x400)
        self.ay = [[0] * 16 for _ in range(self.chips)]
        self.addr = [0] * self.chips
        self.active = [True] * self.chips
        self.latch = 0
        self.filter = 0
        self.writes = []
        self.odd = []
        self.cpu = Z80(self.rd, self.wr, self.io_in, self.io_out)

    def timer(self):
        return timer(self.cpu.cycles, self.game)

    def rd(self, a):
        if a < 0x2000:
            return self.mem[a]
        i = ram_index(self.game, a)
        if i is not None:
            if a & ~0x3FF != RAM_BASE[self.game]:
                self.odd.append((self.cpu.pc, a, 'ram mirror'))
            return self.ram[i]
        self.odd.append((self.cpu.pc, a, 'read'))
        return 0

    def wr(self, a, v):
        i = ram_index(self.game, a)
        if i is not None:
            if a & ~0x3FF != RAM_BASE[self.game]:
                self.odd.append((self.cpu.pc, a, 'ram mirror'))
            self.ram[i] = v
        elif is_filter(self.game, a):
            self.filter = a
        else:
            self.odd.append((self.cpu.pc, a, 'write'))

    def ay_data(self, k):
        if not self.active[k]:
            return 0xFF
        r = self.addr[k]
        if k == 0 and r == 14 and not self.ay[0][7] & 0x40:
            self.ay[0][14] = self.latch
        elif k == 0 and r == 15 and not self.ay[0][7] & 0x80:
            self.ay[0][15] = self.timer()
        return self.ay[k][r] & AY_MASK[r]

    def io_in(self, port):
        v = 0xFF
        for k in port_read(self.game, port & 0xFF):
            v &= self.ay_data(k)
        return v

    def io_out(self, port, v):
        for k, is_addr in port_write(self.game, port & 0xFF):
            if is_addr:
                self.active[k] = v >> 4 == 0
                if self.active[k]:
                    self.addr[k] = v & 15
                else:
                    self.odd.append((self.cpu.pc, port, 'deselect'))
            elif self.active[k]:
                self.ay[k][self.addr[k]] = v
                self.writes.append((self.cpu.cycles, k, self.addr[k], v))


class MameBoard(KBoard):
    """the reference: the sound CPU at its clock, commands at the main CPU's instants"""

    def __init__(self, game, code=None):
        super().__init__(game, code)
        self.irq = False

    def run_to(self, t):
        c = self.cpu
        while c.cycles < t:
            if self.irq and c.iff1 and not c.ei_delay:
                self.irq = False
                c.irq()
                continue
            c.ei_delay = False
            c.step()

    def command(self, main_cycle, v):
        self.run_to(main_cycle * CLOCK // MAIN_CLOCK)
        self.latch = v
        self.irq = True


class TickBoard(KBoard):
    """the sound Z80 in the STE's schedule"""

    def __init__(self, game, code=None):
        super().__init__(game, code)
        g = GAMES[game]
        self.loop, self.tick = g['loop'], g['tick']
        self.frame = 0
        self.acc = 0
        self.run_until({self.loop})

    def timer(self):
        self.odd.append((self.cpu.pc, 0, 'timer'))
        return 0

    def run_until(self, pcs, limit=2000000):
        c = self.cpu
        for _ in range(limit):
            c.step()
            if c.pc in pcs:
                return
        raise RuntimeError('the sound CPU did not come to %s (pc %04X)' % (sorted(pcs), c.pc))

    def command(self, v):
        c = self.cpu
        self.latch = v
        c.push(c.pc)
        c.push(TOKEN)
        c.pc = 0x0038
        self.run_until({TOKEN, self.loop})
        if c.pc == TOKEN:
            c.pc = c.pop()
        # (else the command restarted the driver: Frogger's $FF is `rst $00`, the boot again to the loop's head;
        # the IRQ never returns, the stack is the boot's: the runtime's snd_hook ends the run there too)

    def run_frame(self, commands):
        for v in commands:
            self.command(v)
        self.acc += ticks_fx(self.game)
        n, self.acc = self.acc >> 16, self.acc & 0xFFFF
        for _ in range(n):
            self.cpu.pc = self.tick
            self.run_until({self.loop})
        self.frame += 1


def scale(p):
    """an AY period -> the YM's: x 2000000 / 1789772 (p + p * 7698 >> 16)"""
    return p + ((p * 7698) >> 16)


class YM:
    """the YM2149's registers from the AYs each arcade frame (Pooyan's snd_ym): frame() -> writes [(reg, value)]"""

    def __init__(self, chips=2):
        self.n = 3 * chips
        self.ch = [-1, -1, -1]
        self.cache = [0xFF] * 16

    def frame(self, ay, env_written):
        score = []
        for c in range(self.n):
            chip, v = divmod(c, 3)
            r = ay[chip]
            vol = r[8 + v] & 0x1F
            s = -1
            if vol and (not r[7] >> v & 1 or not r[7] >> (v + 3) & 1):
                s = 15 if vol & 16 else vol
            score.append(s)
        pick = []
        for _ in range(3):
            best, bc = -1, -1
            for c in range(self.n):
                if score[c] > best:
                    best, bc = score[c], c
            pick.append(bc)
            if bc >= 0:
                score[bc] = -2
        new = [-1, -1, -1]
        for i, c in enumerate(pick):
            if c >= 0:
                for k in (2, 1, 0):
                    if self.ch[k] == c:
                        new[k] = c
                        pick[i] = -1
        for c in pick:
            if c >= 0:
                new[new.index(-1)] = c
        self.ch = new
        out = [0] * 16
        mixer = 0x3F
        noise = env = -1
        for k in range(3):
            c = new[k]
            if c < 0:
                continue
            chip, v = divmod(c, 3)
            r = ay[chip]
            p = min(scale((r[2 * v] | r[2 * v + 1] << 8) & 0x0FFF), 0x0FFF)
            out[2 * k], out[2 * k + 1] = p & 0xFF, p >> 8
            vol = r[8 + v] & 0x1F
            out[8 + k] = vol
            if vol & 16 and env < 0:
                env = chip
            if not r[7] >> v & 1:
                mixer &= ~(1 << k)
            if not r[7] >> (v + 3) & 1:
                mixer &= ~(8 << k)
                if noise < 0:
                    noise = chip
        out[7] = mixer | 0xC0
        if noise >= 0:
            out[6] = min(scale(ay[noise][6] & 0x1F), 31)
        if env >= 0:
            p = min(scale(ay[env][11] | ay[env][12] << 8), 0xFFFF)
            out[11], out[12] = p & 0xFF, p >> 8
            out[13] = ay[env][13]
        writes = []
        for r in range(14):
            if r == 13:
                if env >= 0 and env_written[env]:
                    self.cache[13] = out[13]
                    writes.append((13, out[13]))
                continue
            if out[r] != self.cache[r]:
                self.cache[r] = out[r]
                writes.append((r, out[r]))
        return writes


class STEBoard(TickBoard):
    """TickBoard and YM: what the STE's player does in an arcade frame (the YM writes of each frame in ym_log)"""

    def __init__(self, game, code=None):
        self.env_written = [False] * GAMES[game]['chips']
        self.dirty = True
        super().__init__(game, code)
        self.ym = YM(self.chips)
        self.ym_log = []

    def io_out(self, port, v):
        for k, is_addr in port_write(self.game, port & 0xFF):
            if not is_addr and self.active[k]:
                if self.addr[k] == 13:
                    self.env_written[k] = True
                self.dirty = True
        super().io_out(port, v)

    def run_frame(self, commands):
        super().run_frame(commands)
        w = []
        if self.dirty:
            self.dirty = False
            w = self.ym.frame(self.ay, self.env_written)
        self.env_written = [False] * self.chips
        self.ym_log.append(w)
