"""Coverage of the Konami sound board's Z80 in the STE's schedule (tools/ksound.py TickBoard), for tools/sndgen.py;
shared by Scramble and Frogger.

    python ref/cover_sound.py <game> <seed> [frames]  ->  build/<game>/cover_sound<seed>.pkl

Seed 0: the game's commands (the sound_log of the main coverage, build/<game>/cover<seed>.pkl, every seed: each frame's
commands in turn); seeds 1-: random commands (a command in a frame with probability 1/8: one the game sent; other bytes
send the driver into data).  pcs, jumps (computed jumps' targets), io ((pc, port, 'in' / 'out')), commands (Counter);
odd: accesses the translation does not expect (outside the ROM, RAM and filters, deselected AYs, the timer outside
the waits): the run stops.
"""
import collections
import pickle
import random
import sys
from pathlib import Path
HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1] / 'tools'), str(HERE.parents[2] / 'galaxian' / 'tools'), str(HERE.parents[3] / 'engine')]
from ksound import TickBoard
from paths import build_dir


def game_commands(game):
    """-> each frame's commands of the main coverage's runs (in frame order, run after run)"""
    out = []
    for f in sorted(build_dir(game).glob('cover[0-9]*.pkl')):
        d = pickle.loads(f.read_bytes())
        per = collections.defaultdict(list)
        for entry in d.get('sound_log', ()):
            per[entry[0]].append(entry[-1])
        out += [per.get(fr, []) for fr in range(d['frames'])]
    return out


def commands(game, seed, frames):
    known = sorted({c for fr in game_commands(game) for c in fr}) or list(range(64))
    if seed == 0:
        return game_commands(game)
    rnd = random.Random(seed)
    out = []
    for _ in range(frames):
        if rnd.randrange(8):
            out.append([])
        else:
            out.append([rnd.choice(known)])
    return out


def main():
    game = sys.argv[1]
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    frames = int(sys.argv[3]) if len(sys.argv) > 3 else 20000
    b = TickBoard(game)
    c = b.cpu
    pcs, jumps, io = set(), set(), set()
    computed = [False]
    step0, rd = c.step, b.rd
    site = [0]

    def step():
        pc = c.pc
        site[0] = pc
        pcs.add(pc)
        if computed[0]:
            jumps.add(pc)
        op = rd(pc)
        computed[0] = op == 0xe9 or op in (0xdd, 0xfd) and rd((pc + 1) & 0xffff) == 0xe9
        return step0()
    in0, out0 = c.io_in, c.io_out

    def io_in(port):
        io.add((site[0], port & 0xFF, 'in'))
        return in0(port)

    def io_out(port, v):
        io.add((site[0], port & 0xFF, 'out'))
        return out0(port, v)
    c.step, c.io_in, c.io_out = step, io_in, io_out
    cmds = collections.Counter()
    for fc in commands(game, seed, frames):
        cmds.update(fc)
        b.run_frame(fc)
        if b.odd:
            raise RuntimeError('unexpected accesses (pc, address, kind): %s' % sorted(set(b.odd))[:20])
    out = build_dir(game) / ('cover_sound%d.pkl' % seed)
    out.write_bytes(pickle.dumps({'pcs': pcs, 'jumps': jumps, 'io': io, 'commands': cmds, 'seed': seed,
                                  'frames': frames}))
    print(out, len(pcs), 'pcs,', len(jumps), 'jump targets,', len(cmds), 'distinct commands')


if __name__ == '__main__':
    main()
