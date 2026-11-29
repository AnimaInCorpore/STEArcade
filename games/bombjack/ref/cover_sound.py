"""Coverage of the sound Z80 in the STE's schedule (tools/sound.py PortBoard).

    python ref/cover_sound.py <seed> [frames]  ->  build/bombjack/cover_sound<seed>.pkl

Seed 0: the game's own commands (the reference in the port's schedule with ref/cover.py's seeds 1, 4 and 10, one after
the other: the latch of each frame the last command the frame before wrote); seeds 1-3: random commands of the driver's
(VALID: $01 its reset, $10-$2E the effects and tunes of its table at $06B2, $90-$AE their stops; other values index
past the tables and hang it), one every 1-40 frames.  pcs, jumps (targets of computed jumps), odd (accesses the
translation does not expect), outs (the pcs after the `out` instructions), commands (the commands seen).
"""
import collections
import pickle
import random
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'tools'), str(Path(__file__).resolve().parent),
                str(Path(__file__).resolve().parents[3] / 'engine')]
from sound import PortBoard
from paths import build_dir

VALID = [0x01] + list(range(0x10, 0x2F)) + list(range(0x90, 0xAF))


def game_commands(frames):
    """the latch value of each frame of the game's own play (ref/cover.py seeds 1, 4, 10)"""
    from machine import BombJackPort
    import cover
    out = []
    for seed in (1, 4, 10):
        m = BombJackPort(*cover.dsw(seed))
        rnd = random.Random(seed)
        state = {'two': seed in (10, 11)}
        n = 0
        for f in range(frames // 3):
            m.system, m.p1, m.p2 = cover.inputs(f, rnd, state)
            cover.cheats(seed, f, m, state)
            m.run_frame_port()
            new = m.sound_log[n:]
            n = len(m.sound_log)
            out.append(new[-1][1] if new else 0)
    return out


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    frames = int(sys.argv[2]) if len(sys.argv) > 2 else 20000
    b = PortBoard()
    c = b.cpu
    pcs, jumps = set(), set()
    computed = [False]
    step0 = c.step

    def step():
        pc = c.pc
        pcs.add(pc)
        if computed[0]:
            jumps.add(pc)
        op = b.mem[pc & 0x7FFF]
        computed[0] = op == 0xE9 or op in (0xDD, 0xFD) and b.mem[(pc + 1) & 0x7FFF] == 0xE9
        return step0()
    c.step = step
    if seed == 0:
        cmds = game_commands(frames)
    else:
        rnd = random.Random(seed)
        cmds, nxt = [], 0
        for f in range(frames):
            if f >= nxt:
                cmds.append(rnd.choice(VALID))
                nxt = f + rnd.randrange(1, 40)
            else:
                cmds.append(0)
    for v in cmds:
        b.run_frame(v)
    out = build_dir('bombjack') / ('cover_sound%d.pkl' % seed)
    out.write_bytes(pickle.dumps({'pcs': pcs, 'jumps': jumps, 'odd': b.odd, 'outs': b.outs,
                                  'commands': collections.Counter(cmds)}))
    print(out, len(pcs), 'pcs', len(jumps), 'jumps', len(b.odd), 'odd accesses', 'outs', sorted('%04X' % p for p in b.outs))


if __name__ == '__main__':
    main()
