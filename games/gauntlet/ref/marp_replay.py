"""A MARP recording through Gauntlet (engine/marp_cut.py, docs/marp.md): the reference board follows it in MAME's
schedule (`ref`), and the patched program is checked against the original from states of the recorded game (`cut`).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz] [--shift k]
    python ref/marp_replay.py cut [S.npz] [--lockstep 600] [--first i] [--count n]

The recording: engine/marp.py RECORDINGS['gauntlet'] (WolfMAME 0.106, raw: 30 big-endian u32 a frame, ports 0-5
used).  The ports are 0.106's `gauntlet` input definitions in their order, as the authoritative 0.286 driver
(atari/gauntlet.cpp) still has them: 0-3 the players' words at $803000/2/4/6 (active low: bit 0 magic, 1 fire, 4-7
right / left / down / up), 4 $803008 (only bit 3, the service switch, is the recording's: 1 = off; bits 4-6 are the
board's), 5 the sound CPU's $1020 (bits 3..0 coin 1..4, active low).  The values go to the board unchanged.
The recorder mapped one joystick to players 1, 3 and 4 (ports 0, 2 and 3 are equal in every frame; port 1, player 2,
is never pressed) and pressed coin 4 once (frames 468-471): the game is the Elf's (player 4) on one credit; the
magic button at 510-514 joins.  The raw records' 31st word ($xx8243E1) is not an input.

The shift: 5.  The game after the join is frame-locked (no lag frame in play until the first crowds), so the inputs
keep their place relative to the join whatever the shift; the shift only decides the state the join finds, and that
repeats every 16 frames of shift (an attract-mode phase; the RNG seed $904846, never initialised, is $C800 at the
join for shifts -23 to 40).  Shifts 5, 21, 37 and -11 give the same game; the other phases (shifts -30 to 40 tried)
lose the Elf in level 1 (dead by frame 2600-3100, or stuck at 30 points).  With 5 (2026-12-15, 15,000 frames): level
1 with the health kept up by food, level 2 from frame ~7,800, then from ~11,500 the health drains (708 -> 206 at
15,000, score 3,310, still level 2): most likely the replay leaves the recording there, where crowds make the game
lag and the lag frames depend on the CPUs' timing (the reference's 68010 is MAME 0.289's Musashi, which counts no
per-bit shift cycles below the 68030; 0.286 and 0.106 count 2 a bit; a core with them did not follow in level 1 either
at shifts 0-2, so it alone is not the answer).

`ref`: machine.Gauntlet (MAME's schedule: the 68010, the 6502, the POKEY; the EEPROM blank, $FF, at power-on: the
game writes its defaults) runs a frame (vertical blank to vertical blank) per recording row; the score is the best
of the four players' longs at $9048EE + 4 k (P1-P4, binary), health the word at $9048D8 + 4 k, the level $904004.
A snapshot is taken where the frame ends with the main program idle in its main loop's wait ($40C22-$40C28: the
frame counter $904002 still 0, SR $2300, the IRQ 4 not taken yet), no sound command or reply pending, the 6502 out of
reset and the slapstic idle: the video RAM, palette, work RAM, EEPROM, x scroll, the registers, the slapstic's bank
and the 6502's coin byte ($40).

`cut`: the port's schedule reference (tools/stemodel.py PortModel: the original program, arcade map, the real
slapstic) and the patched program (PortModel(patched=True): build/gauntlet/program.bin on the STE's map; no sim
build: logic_test.py compares these two) both take the snapshot as tools/boot.py's state is taken at the BIOS's
hand-off (the patched one with the registers and the pointer longs relocated, $90 -> $3F ...), with PC at the
wait ($40C22), and run --lockstep VBLs with the recording's inputs from the frame after it, compared every VBL as
logic_test.py compares them (video RAM, palette, work RAM, EEPROM, the sound commands, the idle points, the
writers' marks).  The pointer longs: the patched program keeps window addresses in its own form only at these
places of $904000-$904FFF at an idle point (POINTERS: seeds 0, 1, 12, 13 of logic_test.py's runs, 8000 VBLs each,
every 25th VBL, and one a cut found): the stack, the frame queue $904FA8 (flags in the top byte) and the hint box's
pointer $904B26.  A pointer missed stops the patched side with an access outside the STE map (LeakError), never
silently: a cut's error, not the port's, if its address is not one of these.
"""
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE), str(HERE.parents[2] / 'engine')]
from marp_cut import Game, main  # noqa: E402

SCORES, HEALTH, LEVEL = 0x9048EE, 0x9048D8, 0x904004     # P1-P4: longs / words at a stride of 4
COUNTER = 0x904002                                       # the frame counter the IRQ 4 handler counts up
WAIT = (0x40C22, 0x40C24, 0x40C26, 0x40C28)              # tst.w (a2); bne.s $40c2a; clr.w (a3); bra.s $40c22
COIN_SWITCH = (0x08, 0x04, 0x02, 0x01)                   # $1020: coin 1-4 (players 1-4), active low
SOUND_COINS = 0x40                                       # the 6502's coin byte (tools/sound_hle.py)
# the longs of $904000-$904FFF where the patched program holds a window address in its form at an idle point (the
# stack, the frame queue $904FA8; $904B26: the hint box's alphanumerics pointer, $4B600 clears the box through it,
# found by a cut: none of the seeds showed a hint at a sampled VBL)
POINTERS = (0x4B26, 0x4D9E, 0x4DAC, 0x4DB4, 0x4DBC, 0x4FAE, 0x4FB2, 0x4FB6, 0x4FBA, 0x4FD2, 0x4FFC)
MIRROR = {0x90: 0x90, 0x98: 0x90, 0xB0: 0x90, 0xB8: 0x90, 0x80: 0x80, 0x91: 0x91, 0x93: 0x93}   # (high byte)


def word(mem, a):
    return (int(mem[a]) << 8) | int(mem[a + 1])


def long_(mem, a):
    return (word(mem, a) << 16) | word(mem, a + 2)


def players(mem):
    return [long_(mem, SCORES + 4 * k) for k in range(4)], [word(mem, HEALTH + 4 * k) for k in range(4)]


def reloc_long(v):
    """an arcade window address (flags in the top byte kept, a mirror's offset kept) in the STE's form, else None"""
    from patch import MAP
    hb = (v >> 16) & 0xFF
    base = MIRROR.get(hb)
    if base is None:
        return None
    for name, lo, hi, ste in MAP:
        if lo >> 16 == base and lo <= (base << 16 | (v & 0xFFFF)) < hi:
            return (v - ((lo - ste) & 0xFF0000)) & 0xFFFFFFFF
    return None


class GauntletGame(Game):
    set = port = 'gauntlet'
    shift = 5
    score_wrap = None
    tag = None                                           # (no sim build: the patched program on the 68010 core)

    def ref(self, row0):
        from machine import Gauntlet
        return Gauntlet()

    def frame(self, m, row, f):
        m.inputs = [int(v) & 0xFFFF for v in row[:4]]
        m.service = not int(row[4]) & 0x08
        m.coins = int(row[5]) & 0xFF
        m.run_frame()

    def state(self, m):
        scores, health = players(m.cpu.mem)
        k = max(range(4), key=lambda i: scores[i])
        return dict(score=scores[k], player=k + 1 if scores[k] else 0, health=health[k], level=word(m.cpu.mem, LEVEL),
                    playing=sum(1 << i for i in range(4) if health[i]))

    def snapshot(self, m):
        """the main loop waits for the frame (the IRQ 4 of this vertical blank not taken yet), nothing pending"""
        c = m.cpu
        if c.pc not in WAIT or c.sr & 0x2700 != 0x2300 or c.a(2) != COUNTER or c.a(3) != (c.a(6) - 2) & 0xFFFFFFFF:
            return None
        if word(c.mem, COUNTER) or m.mainlatch.written or m.soundlatch.written or m.main.queues.get(6):
            return None
        if not hasattr(m, 'sound') or m.sound.suspended or m.sound.queues.get('reset') or c.slapstic_state()[0]:
            return None
        mem = c.mem
        eeprom = np.full(0x400, 0xFF, np.uint8)
        eeprom[1::2] = np.frombuffer(bytes(m.eeprom.data), np.uint8)
        return dict(vram=mem[0x900000:0x906000].copy(), palette=mem[0x910000:0x910800].copy(),
                    ram=mem[0x800000:0x802000].copy(), eeprom=eeprom, xscroll=np.array(m.xscroll & 0xFFFF),
                    regs=np.array([c.get(i) for i in range(16)], np.uint32), sr=np.array(c.sr), pc=np.array(c.pc),
                    bank=np.array(c.slapstic_state()[1]), coins=np.array(m.snd_devices.ram[SOUND_COINS]),
                    mframe=np.array(m.frame))

    def lockstep(self, tag, row0):
        return Lockstep(row0)


class Lockstep:
    """logic_test.py's pair: the original program and the patched one on the STE runtime's schedule (tools/stemodel.py),
    compared every VBL."""

    def __init__(self, row0):
        import stemodel
        from stemodel import PortModel
        self.stemodel = stemodel
        self.a = PortModel(patched=False)
        self.b = PortModel(patched=True)
        self.prev = int(row0[5]) & 0xFF
        self.frames = 0
        self.relocated = 0

    # ---- the cut ------------------------------------------------------------------------------
    def load(self, m, snap):
        from patch import ste_addr
        import m68kmame as M
        c = m.cpu
        parts = dict(vram=bytearray(bytes(snap['vram'])), palette=bytes(snap['palette']), ram=bytes(snap['ram']),
                     eeprom=bytes(snap['eeprom']), xscroll=int(snap['xscroll']).to_bytes(2, 'big'))
        regs = [int(v) for v in snap['regs']]
        if m.patched:
            v = parts['vram']
            for o in POINTERS:
                x = int.from_bytes(v[o:o + 4], 'big')
                y = reloc_long(x)
                if y is not None:
                    v[o:o + 4] = y.to_bytes(4, 'big')
                    self.relocated += 1
            regs = [ste_addr(r) if ste_addr(r) is not None else r for r in regs]
        for name, data in parts.items():
            m.mem[m.win[name]:m.win[name] + len(data)] = np.frombuffer(bytes(data), np.uint8)
        a3 = regs[11] & 0xFFFFFF                          # (the wait's clr.w (a3), as at $40C22 after the bra.s)
        m.mem[a3:a3 + 2] = (0, 0)
        for i, r in enumerate(regs):
            c.set(i, r)
        c.set(M.SR, int(snap['sr']))
        if m.patched:
            c.set(M.ISP, regs[15])
        c.set(M.PC, WAIT[0])
        bank = int(snap['bank'])
        if m.patched:
            m.load_window(bank)
        else:                                             # (the slapstic idle with the snapshot's bank)
            keep = self.stemodel.SLAPSTIC_START
            self.stemodel.SLAPSTIC_START = bank
            try:
                m.slapstic()
            finally:
                self.stemodel.SLAPSTIC_START = keep
            m.bank = bank
        c.set_input(self.stemodel.IRQ4, 0)
        c.set_input(self.stemodel.IRQ6, 0)
        m.sound = self.stemodel.SoundModel()
        m.sound.coin_byte = int(snap['coins'])
        m.reply = 0xFF
        m.frame = 1                                       # (not the first VBL: step() raises the IRQ 4)
        m.stopped = m.leak = None
        m.pf_marks.clear()
        m.al_marked = False

    def cut(self, snap, k):
        for m in (self.a, self.b):
            self.load(m, snap)
        self.last_pf = self.b.window_bytes('vram')[:0x2000]
        self.last_al = self.b.window_bytes('vram')[0x5000:0x5F00]
        self.f = 0

    # ---- a VBL ----------------------------------------------------------------------------------
    def step(self, row):
        from logic_test import AREAS, differs
        a, b = self.a, self.b
        coins = int(row[5]) & 0xFF
        for k, bit in enumerate(COIN_SWITCH):
            if not coins & bit and self.prev & bit:       # (a press: one count)
                a.sound.coin(k)
                b.sound.coin(k)
        self.prev = coins
        for k in range(4):
            a.inputs[k] = b.inputs[k] = int(row[k]) & 0xFFFF
        f = self.f
        ia, ib = a.step(), b.step()
        bad = []
        if ia != ib:
            bad.append('idle point %s vs %s' % (ia, ib))
        sp = a.cpu.a(7) - 0x900000                      # (the dead stack below SP, as logic_test.py)
        for area in AREAS:
            x, y = a.window_bytes(area), b.window_bytes(area)
            if area == 'vram' and 0x4000 <= sp <= 0x5000:
                x = x[:sp - 0x400] + bytes(0x400) + x[sp:]
                y = y[:sp - 0x400] + bytes(0x400) + y[sp:]
            i = differs(x, y)
            if i is not None:
                s0 = i & ~1
                bad.append('%s +%04X (arcade $%06X): %s vs %s' % (
                    area, i, dict(vram=0x900000, palette=0x910000, ram=0x800000, eeprom=0x802000)[area] + i,
                    x[s0 - 2:s0 + 4].hex(), y[s0 - 2:s0 + 4].hex()))
        pf = b.window_bytes('vram')[:0x2000]
        if ib != 'busy':
            missed = [q for q in range(256) if pf[q * 32:q * 32 + 32] != self.last_pf[q * 32:q * 32 + 32] and
                      q not in b.pf_marks]
            if missed:
                bad.append('playfield written without a mark: %s' % ['column %d quarter %d' % (q >> 2, q & 3)
                                                                     for q in missed])
            b.pf_marks.clear()
            self.last_pf = pf
            al = b.window_bytes('vram')[0x5000:0x5F00]
            if al != self.last_al and not b.al_marked:
                i = next(i for i in range(len(al)) if al[i] != self.last_al[i])
                bad.append('the alphanumerics written without a mark (row %d column %d)' % (i >> 7, (i & 127) >> 1))
            b.al_marked = False
            self.last_al = al
        if a.sound.commands != b.sound.commands:
            bad.append('sound %s vs %s' % (a.sound.commands[-3:], b.sound.commands[-3:]))
        if bad:
            raise RuntimeError('VBL %d: %s (pc $%06X / $%06X)' % (f, '; '.join(bad), a.cpu.pc, b.cpu.pc))
        self.f += 1
        self.frames += 1

    def state(self):
        scores, health = players(self.a.mem)
        return dict(level=word(self.a.mem, LEVEL), score=max(scores))

    def summary(self):
        return (" (video RAM, palette, work RAM, EEPROM, sound commands, idle points, writers' marks; %d pointer longs "
                "relocated)" % self.relocated)


if __name__ == '__main__':
    main(GauntletGame())
