"""Coverage of the main CPU in the port's schedule (tools/machine.py GalaxianPort.run_frame_port), with scripted play.

    python ref/cover.py <seed> [frames]  ->  build/galaxian/cover<seed>.pkl

pcs, jumps (where computed jumps went: jp (hl) / (ix) / (iy)), writes ((pc, address) of the stores to the video RAM
$5000-$57FF and the object RAM $5800-$5FFF), io ((pc, address, 'r' / 'w') of the accesses to $6000-$FFFF, to the
unmapped holes and of stores into the ROM); pens: the pens' pixel counts of the reference pictures (every 8th frame);
sprites: Counter of (code, colour, flip x, flip y) of the sprites on screen; scrolls: Counter of the column scroll
bytes; sound: the sound latch's changes per frame (Counter of (register, value)) and the most in one frame.

Seeds: 1-3 attract, coin, start and random play to the game over and again; 4-8 infinite lives (MAME's cheat $421D)
with the level ended ($4222 = 1, "finish this level now") every 900-2500 frames, so the play goes through the waves;
9-10 two players; 11 the DIP switches' other settings (2 lives, bonus 20000, 2 coins 1 credit); 12 free play (DIP);
13 no coin: the attract cycle; 14-15 random play with fast input changes.
"""
import collections
import pickle
import random
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'tools'), str(Path(__file__).resolve().parents[3] / 'engine')]
from machine import GalaxianPort, IN0_DIP, IN1_DIP, IN2_DIP
from gxboard import Video
from paths import build_dir

LIVES, LEVEL_END = 0x421D, 0x4222


def dips(seed):
    if seed == 11:
        return IN0_DIP, 0x40, 0x03                 # 2 coins 1 credit, bonus 20000, 2 lives
    if seed == 12:
        return IN0_DIP, 0xC0, 0x05                 # free play, bonus 10000, 3 lives
    return IN0_DIP, IN1_DIP, IN2_DIP


def inputs(frame, rnd, state, seed=1):
    """-> (IN0, IN1) player bits, active high"""
    in0 = in1 = 0
    two = state.get('two', False)
    if state.setdefault('phase', 'attract') == 'attract' and frame >= state.setdefault('coin_at', 300 + rnd.randrange(1500)):
        state['phase'], state['t0'] = 'coin', frame
    if state['phase'] == 'coin':
        t = frame - state['t0']
        if seed != 12 and (t < 4 or two and 20 <= t < 24):
            in0 |= 0x01                              # coin 1
        elif seed == 11 and (40 <= t < 44 or two and 50 <= t < 54):
            in0 |= 0x01                              # (2 coins a credit)
        elif 80 <= t < 84:
            in1 |= 0x02 if two else 0x01             # start 2 / start 1
        elif t >= 84:
            state['phase'], state['t0'] = 'play', frame
    if state['phase'] == 'play':
        if frame >= state.get('next', 0):
            fast = seed in (14, 15)
            state['next'] = frame + rnd.choice((2, 4, 8) if fast else (4, 8, 16, 30, 60, 120))
            state['joy'] = rnd.choice([0, 0, 4, 8, 4, 8])
            state['fire'] = rnd.choice([0, 0x10, 0x10, 0x10])
        in0 |= state['joy']
        if frame % 8 < 4:
            in0 |= state['fire']
        if frame - state['t0'] > 3000 and frame % 3000 == 0:
            state['phase'], state['t0'] = 'coin', frame   # (coin and start again: a new game after a game over)
    return in0, in1


def cheats(seed, frame, m, state):
    mem = m.mem
    if 4 <= seed <= 8 and frame > 300:
        mem[LIVES] = 5
        if frame % (900 + 400 * (seed - 4)) == 0:
            mem[LEVEL_END] = 1
            mem[LEVEL_END + 1] = 0


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    frames = int(sys.argv[2]) if len(sys.argv) > 2 else 20000
    rnd = random.Random(seed)
    m = GalaxianPort(*dips(seed))
    c = m.cpu
    pcs, jumps, writes, io = set(), set(), set(), set()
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
        if a >= 0x6000 or 0x4400 <= a < 0x5000 or 0x5400 <= a < 0x5800 or 0x5900 <= a < 0x6000 or 0x2800 <= a < 0x4000:
            io.add((site[0], a, 'r'))
        return rd0(a)

    def wr(a, v):
        if 0x5000 <= a < 0x6000:
            writes.add((site[0], a))
        if a >= 0x6000 or a < 0x4000 or 0x4400 <= a < 0x5000 or 0x5400 <= a < 0x5800 or 0x5900 <= a < 0x6000:
            io.add((site[0], a, 'w'))
        return wr0(a, v)
    c.step, c.rd8, c.wr8 = step, rd, wr

    video = Video('galaxian')
    pens = collections.Counter()
    sprites = collections.Counter()
    scrolls = collections.Counter()
    sound = collections.Counter()
    most = 0
    state = {'two': seed in (9, 10)}
    if seed == 13:
        state['coin_at'] = frames          # (never: attract mode only)
    for frame in range(frames):
        m.in0, m.in1 = inputs(frame, rnd, state, seed)
        cheats(seed, frame, m, state)
        n0 = len(m.sound_log)
        m.run_frame_port()
        ev = m.sound_log[n0:]
        most = max(most, len(ev))
        sound.update((r, v) for _, r, v in ev)
        st = m.video_state()
        for sx, sy, code, fx, fy, col in video.sprite_list(st):
            if 17 - 16 < sx and 16 - 16 < sy < 240:
                sprites[(code, col, fx, fy)] += 1
        for tx in range(32):
            scrolls[st.objram[2 * tx]] += 1
        if frame % 8 == 0:
            raw = video.render_raw(st)[16:240]
            cnt = np.bincount(raw.ravel(), minlength=128)
            for p in np.nonzero(cnt)[0]:
                pens[int(p)] += int(cnt[p])
        if frame % 2000 == 0:
            print(f'seed {seed} frame {frame}: {len(pcs)} pcs', flush=True)
    out = build_dir('galaxian') / f'cover{seed}.pkl'
    out.write_bytes(pickle.dumps({'pcs': pcs, 'jumps': jumps, 'writes': writes, 'io': io, 'pens': pens,
                                  'sprites': sprites, 'scrolls': scrolls, 'sound': sound, 'sound_most': most,
                                  'seed': seed, 'frames': frames}))
    print(out, len(pcs), 'pcs')


if __name__ == '__main__':
    main()
