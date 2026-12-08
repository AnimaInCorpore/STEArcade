"""Double Dragon's recorded play (engine/playbot.py: a search bot on the reference machine's port schedule; the coverage
replays it as ref/cover.py seed -1 to reach the later missions, a PLAYBACK build could replay it for the benchmark).

    python games/ddragon/tools/play_search.py [frames] [seed]

Infinite lives by the DIP switch (DSW1 bits 6-7 = 0, MAME's "Infinite (Cheat)"); coin at frame 700, start at 800.
From frame 1000, bit 6 of the recorded P1 byte stands for button 3 (jump, EXTRA bit 1).
The default search follows the camera ($0A65 x, $0A62 y).
Use --guided for combat-aware search and --prefix to resume from an input
recording. Guided runs write to an explicit --output.
"""
import argparse
import copy
from pathlib import Path
import sys

sys.path[:0] = [str(Path(__file__).resolve().parents[3] / "engine"), str(Path(__file__).resolve().parent)]
import machine as M
from paths import build_dir
import playbot

COIN, START = 700, 800
RIGHT, LEFT, UP, DOWN, PUNCH, KICK, JUMP = 1, 2, 4, 8, 0x10, 0x20, 0x40
DSW1 = M.DSW1 & 0x3F
PLAYER = 0x03A2
ENEMIES = range(0x045E, 0x09AE, 0x55)


def cam(m):
    return (m.mem[0xA65] << 8 | m.mem[0xA66]), (m.mem[0xA62] << 8 | m.mem[0xA63])


class Game:
    PLAY = 1000
    POS_WRAP = 0x10000
    HIT_BACK = 20
    STUCK = 120
    RETRIES = 6

    def __init__(self, prefix=()):
        self.prefix = prefix
        self.PLAY = len(prefix) if prefix else Game.PLAY

    def machine(self):
        return M.DDragonPort(M.DSW0, DSW1)

    def start_system(self, t):
        if self.prefix:
            return self.prefix[t][0]
        return 255 & ~(0x40 if t == COIN else 0)

    def start_p1(self, t):
        if self.prefix:
            return self.prefix[t][1]
        return 255 & ~(0x40 if START <= t < START + 6 else 0)

    def tick(self, m, t, system, p1):
        if not system & 0x40:
            m.coin(0x40)
        extra = 0x07
        if t >= Game.PLAY:
            if not p1 & 0x40:
                extra &= ~0x02
            p1 |= 0x40
        m.inputs[0], m.inputs[2] = p1, extra
        m.run_frame_port()
        if len(m.sound_log) > 1000:
            del m.sound_log[:]

    def died(self, m):
        return False

    def pos(self, m):
        x, y = cam(m)
        return (x - y) & 0xFFFF

    def snapshot(self, m):
        """the data of the machine and of its two CPUs (their opcode tables are closures over them: restored in place)"""
        def data(o, skip=()):
            return {k: copy.deepcopy(v) for k, v in o.__dict__.items()
                    if k not in skip and not callable(v) and k != "insn"}
        skip = ("main", "mcu", "sub", "snd", "cpus", "ym", "video", "timers", "queues", "deferred")
        return data(m, skip), data(m.main), data(m.mcu)

    def restore(self, m, s):
        for o, d in zip((m, m.main, m.mcu), s):
            for k, v in d.items():
                setattr(o, k, copy.deepcopy(v))

    def segment(self, rnd):
        """a direction (mostly ahead), attacks, now and then a jump"""
        d = rnd.choice([RIGHT, RIGHT, RIGHT, RIGHT | UP, RIGHT | DOWN, UP, DOWN, LEFT, 0])
        b = rnd.choice([0, PUNCH, KICK, PUNCH, KICK, JUMP | KICK, JUMP])
        return [255 & ~(d | (b if t % 4 < 2 else 0)) for t in range(playbot.SEG)]


class GuidedGame(Game):
    def pos(self, m):
        # The packed BCD score advances during fights even with the camera locked.
        score = int(m.mem[0x03EB:0x03EE].hex())
        return (super().pos(m) + score // 100) % self.POS_WRAP


def helpers(m):
    """the pokes of a helped frame -> [(address, value)]: the player's energy and the timer held up (MAME's cheats for
    ddragonj) and every enemy one hit from falling (the energy is at +$1F of an actor's record, the player's too)"""
    return ([(PLAYER + 0x1F, 0x35), (0x0E5E, 0x99)] +
            [(e + 0x1F, 1) for e in ENEMIES if m.mem[e + 0x1F] > 1])


class HelpedGame(GuidedGame):
    """The guided bot with helpers() before every played frame (ref/cover.py makes the same pokes when it replays)."""

    def tick(self, m, t, system, p1):
        if t >= Game.PLAY:
            for a, v in helpers(m):
                m.mem[a] = v
        super().tick(m, t, system, p1)


def guided_segment(game, machine, _tick, rng):
    """Face the closest attacker, line up on its lane, and vary attacks on retries."""
    if rng.randrange(3) == 0:
        return game.segment(rng)
    mem = machine.mem
    px, py = (int.from_bytes(mem[PLAYER + i:PLAYER + i + 2], "big") for i in (4, 6))
    nearby = []
    for enemy in ENEMIES:
        if mem[enemy] & 0xC0 != 0xC0 or not mem[enemy + 0x1F]:
            continue
        dx = int.from_bytes(mem[enemy + 4:enemy + 6], "big") - px
        dy = int.from_bytes(mem[enemy + 6:enemy + 8], "big") - py
        if abs(dx) <= 64 and abs(dy) <= 40:
            nearby.append((abs(dx) + 2 * abs(dy), dx, dy))
    direction = RIGHT
    attack = 0
    if nearby:
        _, dx, dy = min(nearby)
        direction = RIGHT if dx >= 0 else LEFT
        if abs(dy) > 6:
            direction |= UP if dy > 0 else DOWN
        if abs(dx) <= 36:
            attack = rng.choice((PUNCH, KICK, KICK, JUMP | KICK))
    return [255 & ~(direction | (attack if frame % 4 < 2 else 0)) for frame in range(playbot.SEG)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", type=int, nargs="?", default=30000)
    parser.add_argument("seed", type=int, nargs="?", default=1)
    parser.add_argument("--guided", action="store_true", help="use nearby enemies to guide combat")
    parser.add_argument("--helped", action="store_true", help="--guided with helpers(): energy, timer, weak enemies")
    parser.add_argument("--prefix", type=Path, help="keep these replay inputs before searching")
    parser.add_argument("--prefix-frames", type=int, help="keep only this many frames from --prefix")
    parser.add_argument("--output", type=Path, help="save the resulting replay to this file")
    args = parser.parse_args()
    args.guided |= args.helped
    if (args.guided or args.prefix) and not args.output:
        parser.error("--guided, --helped and --prefix require --output")
    if args.prefix and args.prefix.resolve() == args.output.resolve():
        parser.error("--prefix and --output must be different files")
    prefix = playbot.load(args.prefix) if args.prefix else ()
    if args.prefix_frames is not None:
        if not args.prefix or not Game.PLAY <= args.prefix_frames <= len(prefix):
            parser.error("--prefix-frames must select a prefix that includes startup")
        prefix = prefix[:args.prefix_frames]
    if args.prefix and not Game.PLAY <= len(prefix) < args.frames:
        parser.error("prefix must include startup and leave frames to search")
    out = args.output or build_dir("ddragon") / (
        "play_inputs.bin" if args.seed == 1 else "play_inputs_%d.bin" % args.seed)
    game = (HelpedGame if args.helped else GuidedGame if args.guided else Game)(prefix)
    playbot.record(game, args.frames, args.seed, out, log=lambda s: print(s, flush=True),
                   policy=guided_segment if args.guided else None)


if __name__ == "__main__":
    main()
