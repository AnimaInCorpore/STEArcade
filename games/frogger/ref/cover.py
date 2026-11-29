"""Coverage of Frogger's main CPU in MAME's schedule (tools/machine.py Frogger.run_frame: the NMI at line 240; the
port's cycle-budget schedule takes the NMI at block starts of the translation, which needs this coverage first),
with scripted play.

    python ref/cover.py <seed> [frames]  ->  build/frogger/cover<seed>.pkl

pcs, jumps, writes ((pc, address) of the stores to the video RAM $A800-$AFFF and the object RAM $B000-$B7FF), io
((pc, address, 'r' / 'w') of the accesses to $8800-$FFFF and the holes); pens, sprites, scrolls; sound_log.
Seeds: 1-3 attract, coin, start and random play (up more often than down); 4-8 infinite lives (MAME's cheat $83E5)
and time ($83DD), 6-8 also the level ended ($825C = 5, "finish this level now") every 1500-2500 frames; 9-10 two
players; 11 the DIP switches' other settings (5 lives, coinage 2/1); 12 no coin: the attract cycle; 13-14 fast input.
"""
import collections
import pickle
import random
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1] / 'tools'), str(HERE.parents[2] / 'galaxian' / 'tools'),
                str(HERE.parents[2] / 'scramble' / 'tools'), str(HERE.parents[3] / 'engine')]
from machine import Frogger, IN1_DIP, IN2_DIP
from gxboard import Video
from paths import build_dir

LIVES, TIME, LEVEL_END = 0x83E5, 0x83DD, 0x825C


def dips(seed):
    if seed == 11:
        return 0x01, 0x02                        # 5 lives, coinage A 2/1
    return IN1_DIP, IN2_DIP


def inputs(frame, rnd, state, seed=1):
    """-> (IN0, IN1, IN2) player bits, active low"""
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
    if state['phase'] == 'play':
        if frame >= state.get('next', 0):
            fast = seed in (13, 14)
            state['next'] = frame + rnd.choice((3, 6, 10) if fast else (6, 10, 20, 40))
            state['dir'] = rnd.choice([(0, 0x10), (0, 0x10), (0, 0x10), (0, 0x40), (0x10, 0), (0x20, 0), (0, 0)])
            state['held'] = rnd.choice((4, 8, 16))
        lr, ud = state['dir']
        if (frame - state.get('next', 0)) % 24 < state['held']:
            in0 &= ~lr
            in2 &= ~ud
        if frame - state['t0'] > 3000 and frame % 3000 == 0:
            state['phase'], state['t0'] = 'coin', frame
    return in0, in1, in2


def cheats(seed, frame, m, state):
    mem = m.mem
    if 4 <= seed <= 8 and frame > 300:
        mem[LIVES] = 6
        mem[TIME], mem[TIME + 1] = 0x3C, 0x60
        if seed >= 6 and frame % (1500 + 500 * (seed - 6)) == 0:
            mem[LEVEL_END] = 5


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    frames = int(sys.argv[2]) if len(sys.argv) > 2 else 20000
    rnd = random.Random(seed)
    m = Frogger(*dips(seed))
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
        if a >= 0x8800 and not 0xA800 <= a < 0xAC00 and not 0xB000 <= a < 0xB100 or 0x4000 <= a < 0x8000:
            io.add((site[0], a, 'r'))
        return rd0(a)

    def wr(a, v):
        if 0xA800 <= a < 0xB800:
            writes.add((site[0], a))
        if a >= 0x8800 and not 0xA800 <= a < 0xAC00 and not 0xB000 <= a < 0xB100 or a < 0x8000:
            io.add((site[0], a, 'w'))
        return wr0(a, v)
    c.step, c.rd8, c.wr8 = step, rd, wr

    video = Video('frogger')
    pens = collections.Counter()
    sprites = collections.Counter()
    scrolls = collections.Counter()
    state = {'two': seed in (9, 10)}
    if seed == 12:
        state['coin_at'] = frames
    for frame in range(frames):
        m.in0, m.in1, m.in2 = inputs(frame, rnd, state, seed)
        cheats(seed, frame, m, state)
        m.run_frame()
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
            print(f'seed {seed} frame {frame}: {len(pcs)} pcs', flush=True)
    out = build_dir('frogger') / f'cover{seed}.pkl'
    out.write_bytes(pickle.dumps({'pcs': pcs, 'jumps': jumps, 'writes': writes, 'io': io, 'pens': pens,
                                  'sprites': sprites, 'scrolls': scrolls, 'sound_log': m.sound_log, 'seed': seed,
                                  'frames': frames}))
    print(out, len(pcs), 'pcs')


if __name__ == '__main__':
    main()
