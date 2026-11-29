"""Bomb Jack's sound board (MAME 0.286 tecmo/bombjack.cpp): the reference, the model of the STE's schedule and its YM
mix-down.

The board: a Z80 at 12 MHz / 4 = 3 MHz, its program space masked to $7FFF: ROM $0000-$3FFF (01_h03t.3h at $0000-$1FFF,
the socket at $2000 empty: 0), RAM $4000-$47FF (mirrored over $1800), the command latch $6000 (mirrored over $1FFF; a
read clears it).  Its I/O space (masked to $FF): AY-3-8910 #1 address $00 / data $01 (read: data), #2 $10 / $11, #3
$80 / $81 (each mirrored over $6E), all three at 12 MHz / 8 = 1.5 MHz, their ports unused.  The VBLANK line is its NMI
(once a frame; no IRQ).  The main CPU writes the latch ($B800).

The driver (01_h03t.3h): the NMI handler ($0066, `ex af,af'; exx`) sets bit 0 of $4390 and copies the latch to $4391
(the read clears it); the loop ($008B) takes the command ($009F), runs the 18 voices ($0137: 48 bytes each from
$4000) and the three chips' register images ($049B: 16 bytes each at $4360, $4370, $4380), writes all 16 registers of
each chip ($04E6: `out (c),a` to the address port, then the data port), then waits for the NMI's bit ($0094-$0099)
and goes round.  A command written by the main CPU during a frame is read at the next VBLANK: one a frame (the main
CPU queues them at $8700 and sends one per NMI, $62BE).

Reference (MameBoard): the sound CPU at its clock beside the main CPU in MAME's schedule (machine.BombJack with the
latch writes' cycles): the NMI at each VBLANK, the latch written at the main CPU's instant.

The STE's schedule (PortBoard, src/sound.s): each arcade frame the NMI handler runs with the command the main CPU wrote
during the previous frame's work (0 when none: the latch was cleared), then the loop from the wait (WAIT) until it
comes back there with the NMI's bit clear (the hook).  The register images at $4360-$438F after the frame are the AYs'
registers (the driver writes every one of them each frame).

YM: each arcade frame the three loudest audible channels of the nine (volume or envelope, tone or noise on) go to the
YM2149's three, a channel keeping its YM channel while it stays chosen; the periods scaled 1500000 -> 2000000 (x 4 / 3);
noise and envelope from the chip of the first chosen channel that uses them (Pooyan's games/pooyan/tools/sound.py YM).
"""
from pathlib import Path
import sys

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / 'engine')]
from machine import load, BombJack, FRAME, VBLANK_LINE, LINE
from z80 import Z80

CLOCK = 3000000
MAIN_CLOCK = 4000000
AY_CLOCK = 1500000
YM_CLOCK = 2000000
TOKEN = 0x7FFE                            # (never code: the latch's mirror)
WAIT = 0x0097                             # the wait for the NMI's bit: `bit 0,(hl); jr z,$0097`
FLAG = 0x4390
IMAGES = 0x4360                           # the three chips' 16 registers
AY_MASK = (0xFF, 0x0F, 0xFF, 0x0F, 0xFF, 0x0F, 0x1F, 0xFF, 0x1F, 0x1F, 0x1F, 0xFF, 0xFF, 0x0F, 0xFF, 0xFF)


def rom():
    return load('01_h03t.3h')


class Board:
    """the board's memory and AYs around engine/z80.py; ay[3][16] the register files, writes [(cycle, chip, reg, v)],
    odd: accesses the translation would not expect (pc, address, kind), outs: the pcs of the out instructions"""

    def __init__(self, code=None):
        code = rom() if code is None else code
        self.mem = bytearray(0x8000)
        self.mem[:len(code)] = code
        self.ay = [[0] * 16 for _ in range(3)]
        self.addr = [0, 0, 0]
        self.active = [True, True, True]
        self.latch = 0
        self.writes = []
        self.odd = []
        self.outs = set()
        self.cpu = Z80(self.rd, self.wr, self.io_in, self.io_out)

    def rd(self, a):
        a &= 0x7FFF
        if a < 0x4000:
            return self.mem[a]
        if a < 0x6000:
            if a >= 0x4800:
                self.odd.append((self.cpu.pc, a, 'ram mirror'))
            return self.mem[0x4000 | (a & 0x7FF)]
        v = self.latch
        self.latch = 0
        if a != 0x6000:
            self.odd.append((self.cpu.pc, a, 'latch mirror'))
        return v

    def wr(self, a, v):
        a &= 0x7FFF
        if 0x4000 <= a < 0x6000:
            if a >= 0x4800:
                self.odd.append((self.cpu.pc, a, 'ram mirror'))
            self.mem[0x4000 | (a & 0x7FF)] = v
        else:
            self.odd.append((self.cpu.pc, a, 'store'))

    @staticmethod
    def chip(port):
        p = port & 0x91
        return {0x00: 0, 0x01: 0, 0x10: 1, 0x11: 1, 0x80: 2, 0x81: 2}.get(p), p & 1

    def io_in(self, port):
        self.odd.append((self.cpu.pc, port & 0xFF, 'in'))
        k, data = self.chip(port & 0xFF)
        if k is None or not data or not self.active[k]:
            return 0xFF
        r = self.addr[k]
        return self.ay[k][r] & AY_MASK[r]

    def io_out(self, port, v):
        self.outs.add(self.cpu.pc)
        k, data = self.chip(port & 0xFF)
        if k is None:
            self.odd.append((self.cpu.pc, port & 0xFF, 'out'))
            return
        if not data:
            self.active[k] = v >> 4 == 0
            if self.active[k]:
                self.addr[k] = v & 15
            else:
                self.odd.append((self.cpu.pc, port & 0xFF, 'deselect'))
        elif self.active[k]:
            self.ay[k][self.addr[k]] = v
            self.writes.append((self.cpu.cycles, k, self.addr[k], v))

    def images(self):
        """the three chips' registers as the driver's RAM holds them"""
        return [list(self.mem[IMAGES + 16 * k:IMAGES + 16 * k + 16]) for k in range(3)]


class MameBoard(Board):
    """the reference: the sound CPU at its clock, the NMI at each VBLANK, latch writes at the main CPU's instants"""

    def __init__(self, code=None):
        super().__init__(code)
        self.frame = 0

    def run_to(self, t):
        c = self.cpu
        while c.cycles < t:
            c.step()

    def command(self, main_cycle, v):
        self.run_to(main_cycle * CLOCK // MAIN_CLOCK)
        self.latch = v

    def vblank(self):
        """runs to the next VBLANK and takes the NMI"""
        self.frame += 1
        self.run_to(((self.frame - 1) * FRAME + VBLANK_LINE * LINE) * CLOCK // MAIN_CLOCK)
        self.cpu.nmi()


class PortBoard(Board):
    """the sound Z80 in the STE's schedule"""

    def __init__(self, code=None):
        super().__init__(code)
        self.frame = 0
        self.run_to_wait()                      # the boot: RAM cleared, to the wait for the first NMI

    def run_to_wait(self, limit=2000000):
        c = self.cpu
        for _ in range(limit):
            c.step()
            if c.pc == WAIT and not self.mem[FLAG] & 1:
                return
        raise RuntimeError('the sound CPU did not come to its wait (pc %04X)' % c.pc)

    def run_frame(self, command):
        c = self.cpu
        self.latch = command
        c.push(c.pc)
        c.push(TOKEN)
        c.pc = 0x0066
        for _ in range(1000):
            c.step()
            if c.pc == TOKEN:
                break
        else:
            raise RuntimeError('the sound NMI did not return')
        c.pc = c.pop()
        self.run_to_wait()
        self.frame += 1


class TimedBombJack(BombJack):
    """machine.BombJack (MAME's schedule) with each command's main CPU cycle: timed [(cycle, command)]"""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.timed = []

    def wr(self, a, v):
        n = len(self.sound_log)
        super().wr(a, v)
        if len(self.sound_log) > n:
            self.timed.append((self.cpu.cycles, self.sound_log[-1][1]))


def scale(p):
    """an AY period -> the YM's: x 2000000 / 1500000 as src/sound.s snd_scale (p + p * 21845 >> 16)"""
    return p + ((p * 21845) >> 16)


class YM:
    """src/sound.s snd_ym: the YM2149's registers from the AYs each arcade frame; frame() -> writes [(reg, value)]"""

    def __init__(self, chips=3):
        self.n = 3 * chips
        self.ch = [-1, -1, -1]
        self.cache = [0xFF] * 16

    def frame(self, ay):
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
            out[13] = ay[env][13] & 15
        writes = []
        for r in range(14):
            if r == 13:
                if env >= 0:                    # (the driver writes register 13 every frame: the envelope restarts)
                    self.cache[13] = out[13]
                    writes.append((13, out[13]))
                continue
            if out[r] != self.cache[r]:
                self.cache[r] = out[r]
                writes.append((r, out[r]))
        return writes


class STEBoard(PortBoard):
    """PortBoard and YM: what src/sound.s does in an arcade frame (the YM writes of each frame in ym_log)"""

    def __init__(self, code=None):
        super().__init__(code)
        self.ym = YM(3)
        self.ym_log = []

    def run_frame(self, command):
        super().run_frame(command)
        self.ym_log.append(self.ym.frame(self.images()))
