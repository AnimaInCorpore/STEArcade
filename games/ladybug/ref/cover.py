"""Coverage of the Z80 program in the port's schedule (tools/machine.py LadyBugPort.run_frame_port), with scripted play.

    python ref/cover.py <seed> [frames]  ->  build/ladybug/cover<seed>.pkl

pcs, jumps (where computed jumps went: jp (hl) / (ix) / (iy)), writes ((pc, address) of the stores to the video RAM
$D000-$D7FF, the sprite RAM $7000-$73FF and the I/O $8000-$CFFF), io ((pc, address, 'r' / 'w') of the accesses outside
ROM, RAM and video RAM), ports ((pc) of `in` / `out`), halts (pcs), sprites (Counter of (big, code, colour, flips) of
the drawn entries), pens (Counter of the pens in the visible picture, every 16th frame), levels (Counter of the level $606E).

Seeds: 1-3 attract, coin, start and random play to the game over, and again; 4-6 infinite lives (MAME cheat $6066) and
random play, seed 6 with direction changes every few frames; 7 two players; 8 the other DIP switches (medium, 3-letter
names, 5 lives, 2 coins 1 credit) and coin 2 (the IRQ); 9 free play, hardest; 10 the rack test switch (DSW0 bit 3) in
play now and then: the levels go by; 11 infinite lives and MAME's "one object to end the level" ($60A9 = 1) every 1500
frames: the later levels; 12 the letters (MAME's EXTRA / SPECIAL cheats $609E / $609D one short), infinite lives;
13 a high score (the score poked high before the game over): the name entry.  The cocktail cabinet (flip screen) and
the freeze switch are left out: the port is upright and has no switch for them.
"""
import collections
import pickle
import random
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'tools'), str(Path(__file__).resolve().parents[3] / 'engine')]
from machine import LadyBugPort, DSW0_DEFAULT, DSW1_DEFAULT, UP, LEFT, RIGHT, DOWN, VIS_X0, VIS_X1, VIS_Y0, VIS_Y1
from paths import build_dir

LIVES, LEVEL_END, EXTRA, SPECIAL, LEVEL, SCORE = 0x6066, 0x60A9, 0x609E, 0x609D, 0x606E, 0x606A
SEEDS = range(1, 14)


def dsw(seed):
    if seed == 8:
        return 0x02 | 0x00 | 0x08 | 0x10 | 0x40 | 0x00, 0xAA        # medium, 3 letters, 5 lives; 2C/1C both
    if seed == 9:
        return 0x00 | 0x04 | 0x08 | 0x10 | 0x00 | 0x80, 0xFF        # hardest, free play
    return DSW0_DEFAULT, DSW1_DEFAULT


def inputs(frame, rnd, state):
    """-> (joy, coin, start1, start2, rack): the joystick bits pressed (active high), the coins (bit 0 / 1), the
    switches"""
    seed = state['seed']
    two = seed == 7
    joy = coin = 0
    start1 = start2 = False
    rack = seed == 10 and state.get('phase') == 'play' and (frame // 300) % 4 == 3
    if state.setdefault('phase', 'attract') == 'attract' and frame >= state.setdefault('coin_at', 300 + rnd.randrange(1500)):
        state['phase'], state['t0'] = 'coin', frame
    if state['phase'] == 'coin':
        t = frame - state['t0']
        slot = 2 if seed == 8 and state.get('games', 0) % 2 else 1
        if seed != 9 and (t < 4 or (two or seed == 8) and 20 <= t < 24 or seed == 8 and two and 40 <= t < 44):
            coin = slot
        elif 80 <= t < 84:
            start2, start1 = two, not two
        elif t >= 84:
            state['phase'], state['t0'] = 'play', frame
            state['games'] = state.get('games', 0) + 1
    if state['phase'] == 'play':
        if frame >= state.get('next', 0):
            state['next'] = frame + rnd.choice((2, 4, 6) if seed == 6 else (4, 8, 16, 30, 60, 90))
            state['joy'] = rnd.choice((UP, DOWN, LEFT, RIGHT, UP, DOWN, LEFT, RIGHT, 0, UP | LEFT))
        joy = state['joy']
        if frame - state['t0'] > 3000 and frame % 3000 == 0:
            state['phase'], state['t0'] = 'coin', frame   # (coin and start again: a new game after a game over)
    return joy, coin, start1, start2, rack


def apply_inputs(m, frame, rnd, state):
    joy, coin, start1, start2, rack = inputs(frame, rnd, state)
    m.set_inputs(joy, coin, start1, start2)
    d0 = dsw(state['seed'])[0]
    m.dsw0 = d0 & ~0x08 if rack else d0


def cheats(seed, frame, m, state):
    """RAM pokes between frames (logic_test.py makes the same on the 68000 side)"""
    ram = m.ram
    if 4 <= seed <= 6 or seed in (11, 12):
        ram[LIVES - 0x6000] = 6
    if seed == 11 and frame % 1500 == 1499:
        ram[LEVEL_END - 0x6000] = 1
    if seed == 12 and frame % 2000 == 1999:
        ram[EXTRA - 0x6000] = 0xF0 if (frame // 2000) % 2 else 0xE1
        ram[SPECIAL - 0x6000] = 0xC0 if (frame // 2000) % 2 else 0x81
    if seed == 13 and frame % 3000 == 2000:
        ram[SCORE + 1 - 0x6000] = 0x50            # (the score, BCD from $606A up: 15,000 or more: a high score)
        ram[SCORE + 2 - 0x6000] = 0x01


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    frames = int(sys.argv[2]) if len(sys.argv) > 2 else 20000
    rnd = random.Random(seed)
    d0, d1 = dsw(seed)
    m = LadyBugPort(dsw0=d0, dsw1=d1)
    c = m.cpu
    pcs, jumps, writes, io, ports, halts = set(), set(), set(), set(), set(), set()
    site = [0]
    computed = [False]
    step0, rd0, wr0 = c.step, m.rd8, m.wr8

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
        if op in (0xD3, 0xDB) or op == 0xED and rd0((pc + 1) & 0xFFFF) & 0xC6 == 0x40:
            ports.add(pc)
        return step0()

    def rd(a):
        if 0x7000 <= a < 0xD000 or a >= 0xD800:
            io.add((site[0], a, 'r'))
        return rd0(a)

    def wr(a, v):
        if 0x7000 <= a < 0xD800:
            writes.add((site[0], a))
        if a < 0x6000 or 0x7400 <= a < 0xD000 or a >= 0xD800:
            io.add((site[0], a, 'w'))
        return wr0(a, v)
    c.step, c.rd8, c.wr8 = step, rd, wr

    levels = collections.Counter()
    sprites = collections.Counter()
    pens = collections.Counter()
    state = {'seed': seed}
    for frame in range(frames):
        apply_inputs(m, frame, rnd, state)
        cheats(seed, frame, m, state)
        m.run_frame_port()
        levels[m.ram[LEVEL - 0x6000]] += 1
        for code, color, fx, fy, sx, sy, big in m.sprite_list():
            sprites[(big, code, color, fx, fy)] += 1
        if frame % 16 == 0:
            bmp = m.render_raw()[VIS_Y0:VIS_Y1, VIS_X0:VIS_X1]
            v, n = __import__('numpy').unique(bmp, return_counts=True)
            for a, b in zip(v.tolist(), n.tolist()):
                pens[a] += b
        if frame % 2000 == 0:
            print(f'seed {seed} frame {frame}: {len(pcs)} pcs, level {m.ram[LEVEL - 0x6000]:02X}', flush=True)
    out = build_dir('ladybug') / f'cover{seed}.pkl'
    out.write_bytes(pickle.dumps({'pcs': pcs, 'jumps': jumps, 'writes': writes, 'io': io, 'ports': ports,
                                  'halts': halts, 'levels': levels, 'sprites': sprites, 'pens': pens, 'seed': seed,
                                  'frames': frames}))
    print(out, len(pcs), 'pcs, levels', sorted('%02X' % s for s in levels))


if __name__ == '__main__':
    main()
