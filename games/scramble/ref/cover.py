"""Coverage of the main CPU in the port's schedule (tools/machine.py ScramblePort.run_frame_port), with scripted play.

    python ref/cover.py <seed> [frames]  ->  build/scramble/cover<seed>.pkl

pcs, jumps (where computed jumps went), writes ((pc, address) of the stores to the video RAM $4800-$4FFF and the object
RAM $5000-$57FF), io ((pc, address, 'r' / 'w') of the accesses to $6000-$FFFF, the unmapped holes and stores into the
ROM); pens (the reference pictures' pens, every 8th frame), sprites (code, colour, flip x, flip y), scrolls, the sound
commands (Counter) and the PPI writes (Counter of (address, value)).

Seeds: 1-3 attract, coin, start and random play; 4-8 infinite lives and fuel (MAME's cheats $4108, $4105), 5-8 also
the start stage ($411E = 1-4 while it is 0: the cave, the city, the maze, the base); 9-10 two players; 11 the DIP
switches' other settings (5 lives, coinage 1/2); 12 no coin: the attract cycle; 13-14 random play with fast input
changes; 15-16 lives and fuel, long play through the loops.
"""
import collections
import pickle
import random
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1] / 'tools'), str(HERE.parents[2] / 'galaxian' / 'tools'), str(HERE.parents[3] / 'engine')]
from machine import ScramblePort, IN1_DIP, IN2_DIP
from gxboard import Video
from paths import build_dir

LIVES, FUEL, STAGE = 0x4108, 0x4105, 0x411E


def dips(seed):
    if seed == 11:
        return 0x02, 0x02                        # 5 lives, coinage A 1/2
    return IN1_DIP, IN2_DIP


def inputs(frame, rnd, state, seed=1):
    """-> (IN0, IN1, IN2) player bits, active low (the DIP bits 0 here)"""
    in0 = in1 = in2 = 0xFF
    two = state.get('two', False)
    if state.setdefault('phase', 'attract') == 'attract' and frame >= state.setdefault('coin_at', 300 + rnd.randrange(1500)):
        state['phase'], state['t0'] = 'coin', frame
    if state['phase'] == 'coin':
        t = frame - state['t0']
        if t < 4 or (two or seed == 11) and 20 <= t < 24:
            in0 &= ~0x80                         # coin 1
        elif 80 <= t < 84:
            in1 &= ~(0x40 if two else 0x80)      # start 2 / start 1
        elif t >= 84:
            state['phase'], state['t0'] = 'play', frame
            state['started'] = frame
    if state['phase'] == 'play':
        if frame >= state.get('next', 0):
            fast = seed in (13, 14)
            state['next'] = frame + rnd.choice((2, 4, 8) if fast else (4, 8, 16, 30, 60))
            state['lr'] = rnd.choice([0, 0, 0x10, 0x20, 0x10, 0x20])      # right, left
            state['ud'] = rnd.choice([0, 0, 0x10, 0x40, 0x10, 0x40])      # up, down (IN2)
            state['fire'] = rnd.choice([0, 0x08, 0x08, 0x02, 0x0A])       # laser, bomb
        in0 &= ~state['lr']
        in2 &= ~state['ud']
        if frame % 8 < 4:
            in0 &= ~state['fire']
        if frame - state['t0'] > 3000 and frame % 3000 == 0:
            state['phase'], state['t0'] = 'coin', frame   # (coin and start again: a new game after a game over)
    return in0, in1, in2


def cheats(seed, frame, m, state):
    mem = m.mem
    if (4 <= seed <= 8 or seed in (15, 16)) and frame > 300:
        mem[LIVES] = 5
        mem[FUEL] = 0xFF
    if 5 <= seed <= 8 and state.get('phase') == 'play' and mem[STAGE] == 0:
        mem[STAGE] = seed - 4                    # (MAME's "Select Starting Level": while the stage is 0)


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    frames = int(sys.argv[2]) if len(sys.argv) > 2 else 20000
    rnd = random.Random(seed)
    m = ScramblePort(*dips(seed))
    c = m.cpu
    pcs, jumps, writes, io = set(), set(), set(), set()
    ppi = collections.Counter()
    site = [0]
    computed = [False]
    step0, rd0, wr0 = c.step, m.rd, m.wr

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
        if a >= 0x6000 or 0x4C00 <= a < 0x5000 or 0x5100 <= a < 0x6000:
            io.add((site[0], a, 'r'))
        return rd0(a)

    def wr(a, v):
        if 0x4800 <= a < 0x5800:
            writes.add((site[0], a))
        if a >= 0x6000 or a < 0x4000 or 0x4C00 <= a < 0x5000 or 0x5100 <= a < 0x6000:
            io.add((site[0], a, 'w'))
        if a >= 0x8000:
            ppi[(a, v)] += 1
        return wr0(a, v)
    c.step, c.rd8, c.wr8 = step, rd, wr

    video = Video('scramble')
    pens = collections.Counter()
    sprites = collections.Counter()
    scrolls = collections.Counter()
    sound = collections.Counter()
    state = {'two': seed in (9, 10)}
    if seed == 12:
        state['coin_at'] = frames
    for frame in range(frames):
        m.in0, m.in1, m.in2 = inputs(frame, rnd, state, seed)
        cheats(seed, frame, m, state)
        n0 = len(m.sound_log)
        m.run_frame_port()
        sound.update(v for _, _, v in m.sound_log[n0:])
        st = m.video_state()
        for sx, sy, code, fx, fy, col in video.sprite_list(st):
            if 1 < sx and 0 < sy < 240:
                sprites[(code, col, fx, fy)] += 1
        for tx in range(32):
            scrolls[st.objram[2 * tx]] += 1
        if frame % 8 == 0:
            raw = video.render_raw(st)[16:240]
            cnt = np.bincount(raw.ravel(), minlength=128)
            for p in np.nonzero(cnt)[0]:
                pens[int(p)] += int(cnt[p])
        if frame % 2000 == 0:
            print(f'seed {seed} frame {frame}: {len(pcs)} pcs, stage {m.mem[STAGE]}', flush=True)
    out = build_dir('scramble') / f'cover{seed}.pkl'
    out.write_bytes(pickle.dumps({'pcs': pcs, 'jumps': jumps, 'writes': writes, 'io': io, 'pens': pens,
                                  'sprites': sprites, 'scrolls': scrolls, 'sound': sound, 'ppi': ppi,
                                  'sound_log': m.sound_log, 'seed': seed, 'frames': frames}))
    print(out, len(pcs), 'pcs')


if __name__ == '__main__':
    main()
