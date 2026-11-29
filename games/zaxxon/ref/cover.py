"""Coverage of the Z80 in the port's schedule (tools/machine.py ZaxxonPort.run_frame_port), with scripted play.

    python ref/cover.py <seed> [frames]  ->  build/zaxxon/cover<seed>.pkl

pcs, jumps (where computed jumps went: jp (hl) / (ix) / (iy)), writes ((pc, address) of the stores to the video RAM
$8000-$9FFF, the sprite RAM $A000-$BFFF and the I/O $C000-$FFFF), io ((pc, address, 'r' / 'w') of the accesses to
$C000-$FFFF and to unmapped addresses); pens: the pens' pixel counts of the reference pictures (every 8th frame), per
background colour bank too; sprites: Counter of (code byte, colour) entries in the picture's half of the sprite RAM;
positions: the background positions seen.

Seeds: 1-3 attract, coin, start and random play to the game over and again; 4-6 infinite lives and fuel (MAME's
cheats $6067, $62B1): the play goes on through the fortresses, space and Zaxxon; 7-9 the same and invincible ($6407):
deeper; 10 two players; 11 the DIP switches' other bonus, 5 lives, the other coinages; 12 free play (DSW02 lives 00);
13 no coin: the whole attract cycle.
"""
import collections
import pickle
import random
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'tools'), str(Path(__file__).resolve().parents[3] / 'engine')]
from machine import ZaxxonPort, Video, DSW02_DEFAULT, DSW03_DEFAULT
from paths import build_dir

LIVES, FUEL, INVINCIBLE = 0x6067, 0x62B1, 0x6407


def dsw(seed):
    if seed == 11:
        return (DSW02_DEFAULT & ~0x33) | 0x02 | 0x20, 0x5D       # bonus 30000, 5 lives; coin A 1C/3C, coin B 1C/2C
    if seed == 12:
        return DSW02_DEFAULT & ~0x30, DSW03_DEFAULT                # free play
    return DSW02_DEFAULT, DSW03_DEFAULT


def inputs(frame, rnd, state):
    """-> dict for ZaxxonPort.set_inputs"""
    out = {}
    two = state.get('two', False)
    if state.get('nocoin'):
        return out
    if state.setdefault('phase', 'attract') == 'attract' and frame >= state.setdefault('coin_at', 300 + rnd.randrange(1500)):
        state['phase'], state['t0'] = 'coin', frame
    if state['phase'] == 'coin':
        t = frame - state['t0']
        if t < 4 or two and 20 <= t < 24:
            out['coin'] = True
        elif 60 <= t < 64:
            out['start2' if two else 'start1'] = True
        elif t >= 64:
            state['phase'], state['t0'] = 'play', frame
    if state['phase'] == 'play':
        if frame >= state.get('next', 0):
            state['next'] = frame + rnd.choice((4, 8, 16, 30, 60, 120))
            state['joy'] = rnd.choice([0, 1, 2, 4, 8, 5, 6, 9, 10, 1, 2, 4, 8])
            state['fire'] = rnd.choice([False, True, True, True])
        out['joy'] = state['joy']
        out['fire'] = state['fire'] and frame % 6 < 3
        if two:
            p2 = state['joy']
            out['p2'] = (p2 & 3) | ((p2 & 4) << 1) | ((p2 & 8) >> 1) | (0x10 if out['fire'] else 0)
        if frame - state['t0'] > 3000 and frame % 2500 == 0:
            state['phase'], state['t0'] = 'coin', frame   # (coin and start again: a new game after a game over)
    return out


def cheats(seed, frame, m):
    if 4 <= seed <= 9 and frame > 300:
        m.ram[LIVES - 0x6000] = 3
        m.ram[FUEL - 0x6000] = 0x7F
    if 7 <= seed <= 9:
        m.ram[INVINCIBLE - 0x6000] = 0


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    frames = int(sys.argv[2]) if len(sys.argv) > 2 else 20000
    rnd = random.Random(seed)
    m = ZaxxonPort(*dsw(seed))
    c = m.cpu
    pcs, jumps, writes, io = set(), set(), set(), set()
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
        return step0()

    def rd(a):
        if a >= 0xC000 or 0x7000 <= a < 0x8000:
            io.add((site[0], a, 'r'))
        return rd0(a)

    def wr(a, v):
        if a >= 0x8000:
            writes.add((site[0], a))
        if a >= 0xC000 or a < 0x6000 or 0x7000 <= a < 0x8000:
            io.add((site[0], a, 'w'))
        return wr0(a, v)
    c.step, c.rd8, c.wr8 = step, rd, wr

    video = Video()
    pens = collections.Counter()
    banks = collections.defaultdict(collections.Counter)
    sprites = collections.Counter()
    positions = collections.Counter()
    state = {'two': seed == 10, 'nocoin': seed == 13}
    for frame in range(frames):
        m.set_inputs(**inputs(frame, rnd, state))
        cheats(seed, frame, m)
        m.run_frame_port()
        sr = m.spriteram
        for o in range(0, 0x80, 4):
            sprites[(sr[o + 1], sr[o + 2] & 0x1F)] += 1
        positions[m.bg_position] += 1
        if frame % 8 == 0:
            raw = m.render_raw()[16:240]
            cnt = np.bincount(raw.ravel(), minlength=257)
            for p in np.nonzero(cnt)[0]:
                pens[int(p)] += int(cnt[p])
                banks[(m.bg_enable, m.bg_color)][int(p)] += int(cnt[p])
        if frame % 2000 == 0:
            print(f'seed {seed} frame {frame}: {len(pcs)} pcs, position {m.bg_position:03X}', flush=True)
    out = build_dir('zaxxon') / f'cover{seed}.pkl'
    out.write_bytes(pickle.dumps({'pcs': pcs, 'jumps': jumps, 'writes': writes, 'io': io, 'pens': pens,
                                  'banks': dict(banks), 'sprites': sprites, 'positions': positions, 'seed': seed,
                                  'frames': frames}))
    print(out, len(pcs), 'pcs')


if __name__ == '__main__':
    main()
