"""Coverage of Pengo's Z80 program on the reference (tools/machine.py), with scripted play.

    python ref/cover.py <seed> [frames]  ->  build/pengo/cover<seed>.pkl

The program runs free (its play loops are paced by delay loops, not by the frame interrupt), so the coverage runs the
MAME-timed reference (machine.Pengo.run_frame: the IRQ at the vertical blank between any two instructions); the port's
schedule (machine.PengoPort, the Z80 cycle budget of the translation) differs from it only in where inside a block of
straight code the IRQ is taken.

Recorded: pcs, jumps (where computed jumps went: jp (hl) / (ix) / (iy)), writes ((pc, address) of the stores to the
video and colour RAM $8000-$87FF, the sprite RAM $8FF0-$8FFF and the I/O $9000-$90FF), io ((pc, address, 'r' / 'w') of
the accesses to $9000-$FFFF), outs, halts, sprites (Counter of (code with the bank, colour with the bank, flip x, flip
y) of the drawn entries), lines (per raw x line 0-287: the frames it showed a non-black pixel; seeds 1-4 only).

Seeds: 1-3 attract, coin, start and random 4-way play with the push button to the game over, and again; 4-6 infinite
lives (MAME's cheat, $8814 = 5) and the invincibility patch (MAME's cheat: ROM $4C2B `ret z` -> `nop`; a code patch,
for the coverage only), the rack test switch (DSW0 bit 5, read as a round starts: the round is cleared at once) on and off in turns of 2400,
1500, 900 frames, so the play goes through the rounds and the intermissions (after every even round); 7 two players; 8 the other DIP switches (2 coins 1
credit, 5 lives, bonus 50000, demo sounds off, hardest, coin B 1/2); 9 the rack test switch; 10 the service mode (the
IRQ handler's entry at $1003: RAM, ROM, DIP switch, controls, coin tests); 11 the cocktail cabinet, two players (the
flip screen); 12 no coin: the whole attract cycle; 13-14 infinite lives and invincibility with the game time kept at
its start (MAME's "infinite game time", $8C5B), long button presses, the round ($8812, 1-16) poked to 6 / 12 at the
start and the rack test on and off in turns of 1200 frames.
"""
import collections
import pickle
import random
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'tools'), str(Path(__file__).resolve().parents[3] / 'engine')]
from machine import Pengo, DSW0_DEFAULT, DSW1_DEFAULT, UP, DOWN, LEFT, RIGHT, SERVICE
from paths import build_dir

LIVES1, CREDITS, GAME_TIME, ROUND1 = 0x8814, 0x8808, 0x8C5B, 0x8812
RACK = {4: 2400, 5: 1500, 6: 900, 13: 1200, 14: 1200}     # the rack test pulses' period
INVINCIBLE = 0x4C2B                       # ret z -> nop (MAME's cheat)
SEEDS = range(1, 15)


def dsw(seed):
    """(DSW0, DSW1)"""
    if seed == 8:
        return 0x01 | 0x02 | 0x00 | 0x20 | 0x00, 0x04 | 0x20    # bonus 50000, demo sounds off, 5 lives, hardest; 2C1C, B 1C2C
    if seed == 9:
        return DSW0_DEFAULT & ~0x20, DSW1_DEFAULT                # the rack test
    if seed == 11:
        return DSW0_DEFAULT | 0x04, DSW1_DEFAULT                 # cocktail
    return DSW0_DEFAULT, DSW1_DEFAULT


def inputs(frame, rnd, state):
    """-> (joy, coin, start1, start2, button, service): the joystick bits pressed (active high), the switches"""
    seed = state['seed']
    two = seed in (7, 11)
    joy = 0
    coin = start1 = start2 = button = service = False
    if seed == 10:
        service = 600 <= frame < 610 or frame % 4000 == 3000 or frame % 4000 == 3001
        if frame > 700:
            joy = rnd.choice((UP, DOWN, LEFT, RIGHT, 0)) if frame % 30 == 0 else state.get('joy', 0)
            state['joy'] = joy
            button = frame % 50 < 3
            start1 = frame % 300 < 3
            coin = frame % 500 < 2
        return joy, coin, start1, start2, button, service
    if seed == 12:
        return 0, False, False, False, False, False
    if state.setdefault('phase', 'attract') == 'attract' and frame >= state.setdefault('coin_at', 300 + rnd.randrange(1500)):
        state['phase'], state['t0'] = 'coin', frame
    if state['phase'] == 'coin':
        t = frame - state['t0']
        if t < 3 or (two or seed == 8) and 20 <= t < 23:
            coin = True
        elif 80 <= t < 84:
            start2, start1 = two, not two
        elif t >= 84:
            state['phase'], state['t0'] = 'play', frame
    if state['phase'] == 'play':
        if frame >= state.get('next', 0):
            state['next'] = frame + rnd.choice((4, 8, 16, 30, 60, 90))
            state['joy'] = rnd.choice((UP, DOWN, LEFT, RIGHT, UP, DOWN, LEFT, RIGHT, 0, UP | LEFT))
            state['button'] = rnd.random() < (0.5 if seed in (13, 14) else 0.3)
        joy = state['joy']
        button = state['button'] and frame % (24 if seed in (13, 14) else 6) < 3
        if frame - state['t0'] > 3000 and frame % 3000 == 0:
            state['phase'], state['t0'] = 'coin', frame   # (coin and start again: a new game after a game over)
    return joy, coin, start1, start2, button, service


def apply_inputs(m, frame, rnd, state):
    joy, coin, start1, start2, button, service = inputs(frame, rnd, state)
    m.set_inputs(joy, coin, start1, start2, button)
    if service:
        m.in1 &= ~SERVICE


def cheats(seed, frame, m, state):
    """RAM pokes between frames (the lock-step tests make the same on the 68000 side)"""
    if state.get('phase') != 'play':
        return
    if seed in (4, 5, 6, 13, 14):
        m.ram[LIVES1 - 0x8000] = 5
    if seed in (13, 14) and frame % 600 == 0:
        m.ram[GAME_TIME - 0x8000] = 0
        m.ram[GAME_TIME + 1 - 0x8000] = 1
    if seed in (13, 14) and frame - state['t0'] == 1:
        m.ram[ROUND1 - 0x8000] = 6 if seed == 13 else 12
    if seed in RACK:
        t = frame - state['t0']
        m.dsw0 = (m.dsw0 & ~0x20) if t > 300 and (t // RACK[seed]) % 2 == 0 else (m.dsw0 | 0x20)


def patch(seed, m):
    """the code patches of the coverage seeds (not in the lock-step tests)"""
    if seed in (4, 5, 6, 13, 14):
        rom = bytearray(m.rom)
        rom[INVINCIBLE] = 0x00
        m.rom = bytes(rom)


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    frames = int(sys.argv[2]) if len(sys.argv) > 2 else 30000
    rnd = random.Random(seed)
    d0, d1 = dsw(seed)
    m = Pengo(dsw0=d0, dsw1=d1)
    patch(seed, m)
    c = m.cpu
    pcs, jumps, writes, io, outs, halts = set(), set(), set(), set(), set(), set()
    site = [0]
    computed = [False]
    step0, rd0, wr0, out0 = c.step, m.rd8, m.wr8, c.io_out

    def step():
        pc = c.pc
        site[0] = pc
        pcs.add(pc)
        if computed[0]:
            jumps.add(pc)
        op = rd0(pc)
        computed[0] = op == 0xE9 or op in (0xDD, 0xFD) and rd0((pc + 1) & 0xFFFF) == 0xE9
        if op == 0x76:
            halts.add(pc)
        return step0()

    def rd(a):
        if a >= 0x9000:
            io.add((site[0], a, 'r'))
        return rd0(a)

    def wr(a, v):
        if 0x8000 <= a < 0x8800 or 0x8FF0 <= a < 0x9100:
            writes.add((site[0], a))
        if a < 0x8000 or a >= 0x9000:
            io.add((site[0], a, 'w'))
        return wr0(a, v)

    def out(port, v):
        outs.add((site[0], port & 0xff, v))
        return out0(port, v)
    c.step, c.rd8, c.wr8, c.io_out = step, rd, wr, out

    sprites = collections.Counter()
    latches = collections.Counter()
    lines = np.zeros(288, np.int64)
    state = {'seed': seed}
    for frame in range(frames):
        apply_inputs(m, frame, rnd, state)
        cheats(seed, frame, m, state)
        m.run_frame()
        latches[''.join(map(str, m.latch))] += 1
        gb, cb = m.latch[7], m.latch[6]
        for o in range(0, 16, 2):
            sa, sc = m.ram[0xFF0 + o], m.ram[0xFF1 + o]
            sprites[((sa >> 2) | gb << 6, (sc & 0x1F) | cb << 5, sa & 1, sa >> 1 & 1)] += 1
        if seed <= 4 and frame % 7 == 0:
            lines += m.render_raw().any(axis=0)
        if frame % 2000 == 0:
            print(f'seed {seed} frame {frame}: {len(pcs)} pcs, latch {m.latch}', flush=True)
    out = build_dir('pengo') / f'cover{seed}.pkl'
    out.write_bytes(pickle.dumps({'pcs': pcs, 'jumps': jumps, 'writes': writes, 'io': io, 'outs': outs,
                                  'halts': halts, 'sprites': sprites, 'latches': latches, 'lines': lines,
                                  'seed': seed, 'frames': frames}))
    print(out, len(pcs), 'pcs, latches', dict(latches))


if __name__ == '__main__':
    main()
