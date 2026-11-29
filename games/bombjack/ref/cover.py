"""Coverage of the main CPU in the port's schedule (tools/machine.py BombJackPort.run_frame_port), with scripted play.

    python ref/cover.py <seed> [frames]  ->  build/bombjack/cover<seed>.pkl

pcs, jumps (where computed jumps went: jp (hl) / (ix) / (iy) and the kernel's task starts), writes ((pc, address) of
the stores to $9000-$FFFF: video, colour, sprite and palette RAM, the latches, the I/O), io ((pc, address, 'r' / 'w')
of the accesses to $9800-$FFFF and of stores into the ROM), rom_reads (data reads of the patched bytes SKIP_TESTS);
colours: per background latch a Counter of (pen, RGB444) pixel counts of the reference pictures (every 8th frame),
layers: per latch the pixel counts by layer (0 background, 1 characters, 2 sprites) and RGB444; sprites: Counter of
(large, code, colour, flip x, flip y); palette_writes: per palette entry the number of frames it changed in.

Seeds: 1-3 coin, start and random play to the game over and again; 4-8 MAME's cheats (lives $819B, invincibility
$824A; 4-6 also "finish this level" $81A2 = 0 every 900-1500 frames: the stages in turn); 9 long cheated play to a high
score (the name entry); 10-11 two players; 12 the DIP switches' other settings (5 lives, hardest birds and enemies,
special coin hard, no demo sounds, 1 coin 2 credits); 13 no coin: the whole attract cycle; 14-15 cheated play with
"finish this level" every 400 frames (the later stages, the bonus rounds).
"""
import collections
import pickle
import random
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'tools'), str(Path(__file__).resolve().parents[3] / 'engine')]
from machine import BombJackPort, Video, SW1, SW2, SYSTEM_IDLE, SKIP_TESTS, palette_rgb
from paths import build_dir
import mamegfx as G

LIVES, INVINCIBLE, LEVEL_LEFT = 0x819B, 0x824A, 0x81A2


def dsw(seed):
    if seed == 12:
        return 0x01 | 0x20 | 0x40, 0x18 | 0x60 | 0x80    # 1C 2C, 5 lives, upright, no demo sounds; hardest, special hard
    return SW1, SW2


def inputs(frame, rnd, state):
    """-> (SYSTEM, P1, P2), active high (SYSTEM's bits 4-7 idle high)"""
    system, p1 = SYSTEM_IDLE, 0
    two = state.get('two', False)
    if state.setdefault('phase', 'attract') == 'attract' and frame >= state.setdefault('coin_at', 300 + rnd.randrange(1500)):
        state['phase'], state['t0'] = 'coin', frame
    if state['phase'] == 'coin':
        t = frame - state['t0']
        if t < 4 or two and 20 <= t < 24:
            system |= 0x01                           # coin 1
        elif 60 <= t < 64:
            system |= 0x08 if two else 0x04          # start 2 / start 1
        elif t >= 64:
            state['phase'], state['t0'] = 'play', frame
    if state['phase'] == 'play':
        if frame >= state.get('next', 0):
            state['next'] = frame + rnd.choice((2, 4, 8, 16, 30, 60))
            state['joy'] = rnd.choice([0, 1, 2, 4, 4, 4, 8, 5, 6, 9, 10, 0, 1, 2])
            state['fire'] = rnd.choice([0, 0x10, 0x10])
        p1 = state['joy']
        if frame % 8 < 4:
            p1 |= state['fire']
        if frame - state['t0'] > 3000 and frame % 2500 == 0:
            state['phase'], state['t0'] = 'coin', frame   # (coin and start again: a new game after a game over)
    return system, p1, p1 if two else 0


def cheats(seed, frame, m, state):
    mem = m.mem
    if state.get('phase') != 'play':
        return
    if 4 <= seed <= 9 or seed in (14, 15):
        mem[LIVES] = 5
        mem[INVINCIBLE] = 0x1E
    every = {4: 900, 5: 1200, 6: 1500, 14: 400, 15: 400}.get(seed)
    if every and frame % every == 0:
        mem[LEVEL_LEFT] = 0
    if seed == 9 and frame - state['t0'] > 15000:
        mem[LIVES] = 0                  # (the game ends: the high score's name entry)


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    frames = int(sys.argv[2]) if len(sys.argv) > 2 else 20000
    rnd = random.Random(seed)
    m = BombJackPort(*dsw(seed))
    c = m.cpu
    pcs, jumps, writes, io, rom_reads = set(), set(), set(), set(), collections.Counter()
    site = [0]
    computed = [False]
    step0, rd0, wr0 = c.step, m.rd, m.wr
    patched = set()
    for a, b in SKIP_TESTS.items():
        patched |= set(range(a, a + len(b)))

    def step():
        pc = c.pc
        site[0] = pc
        pcs.add(pc)
        if computed[0]:
            jumps.add(pc)
        op = rd0(pc)
        computed[0] = op == 0xE9 or op in (0xDD, 0xFD) and rd0((pc + 1) & 0xFFFF) == 0xE9 or (
            op == 0xED and rd0((pc + 1) & 0xFFFF) == 0x45)          # (retn: the kernel resumes a task)
        return step0()

    def rd(a):
        if a >= 0x9800 and not 0xC000 <= a < 0xE000:
            io.add((site[0], a, 'r'))
        if a in patched and site[0] not in (a, a - 1, a - 2):
            rom_reads[(site[0], a)] += 1
        return rd0(a)

    def wr(a, v):
        if a >= 0x9000:
            writes.add((site[0], a))
        if a >= 0x9800 or a < 0x8000:
            io.add((site[0], a, 'w'))
        return wr0(a, v)
    c.step, c.rd8, c.wr8 = step, rd, wr

    video = Video()
    colours = collections.defaultdict(collections.Counter)
    layers = collections.defaultdict(collections.Counter)
    sprites = collections.Counter()
    palette_writes = collections.Counter()
    prev_pal = bytes(m.mem[0x9C00:0x9D00])
    state = {'two': seed in (10, 11)}
    if seed == 13:
        state['coin_at'] = frames          # (never: attract mode only)
    stages = collections.Counter()
    for frame in range(frames):
        m.system, m.p1, m.p2 = inputs(frame, rnd, state)
        cheats(seed, frame, m, state)
        m.run_frame_port()
        mem = m.mem
        pal = bytes(mem[0x9C00:0x9D00])
        if pal != prev_pal:
            for i in {k >> 1 for k in range(256) if pal[k] != prev_pal[k]}:
                palette_writes[i] += 1
            prev_pal = pal
        for large, code, colour, fx, fy, x, y in video.sprite_list(mem, m.ctrl):
            sprites[(large, code & (0x3F if large else 0xFF), colour, fx, fy)] += 1
        if frame % 8 == 0:
            raw = video.render_raw(mem, m.bg, m.ctrl)[16:240]
            rgb = palette_rgb(mem)
            key = ((rgb[:, 0] >> 4).astype(np.int32) << 8) | ((rgb[:, 1] >> 4).astype(np.int32) << 4) | (rgb[:, 2] >> 4)
            pk = raw.astype(np.int32) * 4096 + key[raw]
            u, n = np.unique(pk, return_counts=True)
            for p, k in zip(u, n):
                colours[m.bg][(int(p) >> 12, int(p) & 4095)] += int(k)
            # layers: what is on top at each pixel (sprites > characters > background)
            vram = np.frombuffer(bytes(mem[0x9000:0x9400]), np.uint8).reshape(32, 32)
            cram = np.frombuffer(bytes(mem[0x9400:0x9800]), np.uint8).reshape(32, 32)
            _, craw = G.tile_pixmap(video.chars, vram.astype(np.int32) | ((cram & 0x10).astype(np.int32) << 4),
                                    cram & 15, np.zeros_like(cram), np.zeros_like(cram), 32, 32, 0, 8)
            sp = np.zeros((256, 256), bool)
            for large, code, colour, fx, fy, x, y in video.sprite_list(mem, m.ctrl):
                g = video.large if large else video.sprites
                src = g[code % len(g)]
                if fx:
                    src = src[:, ::-1]
                if fy:
                    src = src[::-1, :]
                h = src.shape[0]
                for yy in range(h):
                    sy = y + yy
                    if 0 <= sy < 256:
                        for xx in np.nonzero(src[yy])[0]:
                            if 0 <= x + xx < 256:
                                sp[sy, x + xx] = True
            lay = np.where(sp, 2, np.where(craw != 0, 1, 0))[16:240]
            lk = lay.astype(np.int32) * 4096 + key[raw]
            u, n = np.unique(lk, return_counts=True)
            for p, k in zip(u, n):
                layers[m.bg][(int(p) >> 12, int(p) & 4095)] += int(k)
        stages[m.bg] += 1
        if frame % 2000 == 0:
            print(f'seed {seed} frame {frame}: {len(pcs)} pcs, bg {m.bg:02X}, stage byte {mem[0x8018]:02X}', flush=True)
    out = build_dir('bombjack') / f'cover{seed}.pkl'
    out.write_bytes(pickle.dumps({'pcs': pcs, 'jumps': jumps, 'writes': writes, 'io': io, 'colours': dict(colours),
                                  'layers': dict(layers), 'sprites': sprites, 'palette_writes': palette_writes,
                                  'rom_reads': rom_reads, 'stages': stages, 'seed': seed, 'frames': frames}))
    print(out, len(pcs), 'pcs', 'backgrounds', {'%02X' % k: v for k, v in sorted(stages.items())})


if __name__ == '__main__':
    main()
