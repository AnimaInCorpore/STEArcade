"""Lady Bug's sound on the STE, in Python: the model of src/sound.s (tools/sound_test.py compares them).  After Mr. Do!'s
(games/mrdo/tools/sound.py), with the noise.

The two SN76489s (4 MHz) as MAME's sn76496.cpp keeps their registers; once an arcade frame their eight voices (the six
tones, voices 0-2 the first chip's, 3-5 the second's; the two noises, voices 6 and 7) go to the YM2149's three
channels: the three loudest audible ones (ties: the lower voice), a YM channel holding a chosen voice keeps it, the
others take the rest in order.
* A tone: period N (0 counts as 1024) -> the YM's N (the YM at 2 MHz: 2000000 / (16 P) = 4000000 / (32 N)).
* A noise (the game uses the first chip's, white, rates 0 and 2): the channel's noise on, its tone off; the YM's one
  noise period (register 6) from the loudest noise chosen: rate 0-2 -> 16, 32, 64 (the SN shifts at 4 MHz / (512 <<
  rate), the YM's noise at 125000 / P), rate 3 -> tone 2's N; at most 31.  Periodic noise (bit 2 clear) is played as
  white noise.
* Attenuation a (2 dB a step) -> the YM's level 15 - round(2 a / 3) (~3 dB a step), 15 -> 0.
"""

SN_CLOCK = 4000000
YM_CLOCK = 2000000
VTAB = (15, 14, 14, 13, 12, 12, 11, 10, 10, 9, 8, 8, 7, 6, 6, 0)


def ym_period(n):
    """the YM period for an SN period (0 counts as 1024)"""
    return n or 1024


def noise_period(sn):
    rate = sn.reg[6] & 3
    p = (sn.reg[4] or 1024) if rate == 3 else 16 << rate
    return min(p, 31)


class SN76489:
    """the registers of MAME's sn76496_base_device (an SN76489): 0, 2, 4 periods, 6 the noise control, 1, 3, 5, 7
    volumes; after reset all 0 (the volumes the loudest)"""

    def __init__(self):
        self.reg = [0] * 8
        self.latch = 0

    def write(self, v):
        if v & 0x80:
            r = self.latch = (v >> 4) & 7
            self.reg[r] = (self.reg[r] & 0x3F0) | (v & 0x0F)
        else:
            r = self.latch
            if r in (0, 2, 4):
                self.reg[r] = (self.reg[r] & 0x0F) | ((v & 0x3F) << 4)
            else:
                self.reg[r] = (self.reg[r] & 0x3F0) | (v & 0x0F)


def voice_volume(sn, k):
    """voice k's attenuation register"""
    return sn[k // 3].reg[2 * (k % 3) + 1] & 15 if k < 6 else sn[k - 6].reg[7] & 15


class STESound:
    """src/sound.s: the register files, the YM's channel choice (ch) and registers (cache: 16, 0xFF not written yet)"""

    def __init__(self):
        self.sn = [SN76489(), SN76489()]
        self.ch = [-1, -1, -1]
        self.cache = [0xFF] * 16
        self.writes = []
        self.ym()

    def frame(self, data):
        """data: the (chip, byte) pairs of an arcade frame -> the YM writes [(register, value)]"""
        for chip, v in data:
            self.sn[chip].write(v)
        return self.ym() if data else []

    def ym(self):
        keys = []
        for k in range(8):
            a = voice_volume(self.sn, k)
            if a != 15:
                keys.append(((16 - a) * 8 + 7 - k, k))
        pick = [k for _, k in sorted(keys, reverse=True)[:3]]
        new = [-1, -1, -1]
        rest = []
        for k in pick:
            if k in self.ch:
                new[self.ch.index(k)] = k
            else:
                rest.append(k)
        for k in rest:
            new[new.index(-1)] = k
        self.ch = new
        regs = [0] * 16
        mixer = 0x3F
        noise = None
        for j, k in enumerate(new):
            if k < 0:
                continue
            regs[8 + j] = VTAB[voice_volume(self.sn, k)]
            if k < 6:
                sn = self.sn[k // 3]
                p = ym_period(sn.reg[2 * (k % 3)])
                regs[2 * j], regs[2 * j + 1] = p & 0xFF, p >> 8
                mixer &= ~(1 << j)
            else:
                mixer &= ~(8 << j)
        for k in pick:                         # (the loudest noise chosen sets the period)
            if k >= 6:
                noise = k
                break
        regs[6] = noise_period(self.sn[noise - 6]) if noise is not None else 0
        regs[7] = mixer | 0xC0
        out = []
        for r in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10):
            if regs[r] != self.cache[r]:
                self.cache[r] = regs[r]
                out.append((r, regs[r]))
        self.writes.append(out)
        return out
