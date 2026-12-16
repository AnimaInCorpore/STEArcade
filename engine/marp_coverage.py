"""A MARP recording's coverage against a port's translation (docs/marp.md): the port's MAME-schedule model
(ref/marp_replay.py) plays the whole recording, and every pc it enters other than by falling through from the
instruction before (jump and call targets, return points, computed jumps) is looked up in the translation
(build/<g>/code_<g>.s), as is every read of the ROM window ($8000-$BFFF, operand fetches aside) at a pc whose code
does not take the window's base (g_winbase / aW), and, where a port marks its character RAM only from the writers it
knows (1943), every pc that writes it.

    python engine/marp_coverage.py <game> [--frames N] [--write]

Window code pcs are virtual, $10000 + bank * $4000 + pc - $8000, as the banked ports' gen.py count them.  An entry
inside a merged pair whose instruction before falls through is an interrupt's return (MAME takes interrupts anywhere;
the ports deliver them at the idle point) and is not counted.  --write adds the missing entries to
games/<g>/docs/marp-entries.json (the discovery roots gen.py reads: code that only the recorded game reached, the
enemy scripts' handlers of Gun.Smoke and 1943), the unguarded window reads to games/<g>/docs/window-sites.json and
the character RAM's writers to games/<g>/docs/marp-text-writers.json.
In Python at about 20-40 frames a second: Gun.Smoke 80 minutes, 1942 and Commando 2 hours, 1943 3.5.
"""
from pathlib import Path
import argparse
import importlib.util
import json
import re
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'engine'))
import marp  # noqa: E402
import z80dis  # noqa: E402
from paths import build_dir  # noqa: E402

# game: (the model class in ref/marp_replay.py, ROM banked into the window with code there, the character RAM whose
# writers gen.py takes from docs/marp-text-writers.json or None)
GAMES = {'1942': ('Mame169', False, None), '1943': ('Mame155', True, (0xD000, 0xD800)),
         'commando': ('Mame181', False, None), 'gunsmoke': ('Mame154', True, None)}


def load(game):
    sys.path[:0] = [str(ROOT / 'games' / game / 'tools')]
    spec = importlib.util.spec_from_file_location('marp_replay', ROOT / 'games' / game / 'ref' / 'marp_replay.py')
    mr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mr)
    if game == 'commando':
        from machine import Program
        img = Program()
    else:
        from gen import image
        img = image()
        img = img[0] if isinstance(img, tuple) else img
    return mr, img


def translation(game, img):
    """pc -> (comment, 68000 lines) of each translated instruction; the pcs inside merged pairs (-> the pair's)"""
    src = (build_dir(game) / ('code_%s.s' % game)).read_text(errors='replace')
    blocks = {int(m[1], 16): (m[2], m[3]) for m in re.finditer(
        r'^Z([0-9A-F]{4,5}):\t\t; ([^\n]*)\n((?:(?!Z[0-9A-F]{4,5}:\t\t; )[^\n]*\n)*)', src, re.M)}
    merged = {}
    for pc, (text, _) in blocks.items():
        if text.endswith('(merged)'):
            q = pc
            for _ in text.split(' / ')[:-1]:
                q += z80dis.decode(img, q).length
                merged[q] = pc
    return blocks, merged


def run(game, frames=None):
    cls, banked, text = GAMES[game]
    mr, img = load(game)
    m = getattr(mr, cls)()
    cpu = m.cpu
    rec = marp.load(marp.recording_path(mr.SET))
    p = mr.inputs(rec)
    cur, nxt, lens = [0, 0], [None], {}
    entries, wreads, twrites = set(), {}, set()
    step0, rd0, wr0 = cpu.step, cpu.rd8, cpu.wr8

    def step():
        pc = cpu.pc
        v = 0x10000 + m.bank * 0x4000 + pc - 0x8000 if banked and 0x8000 <= pc < 0xC000 else pc
        cur[0], cur[1] = pc, v
        if v != nxt[0]:
            entries.add(v)
        n = lens.get(v)
        if n is None:
            n = lens[v] = z80dis.decode(img, v).length
        nxt[0] = v + n
        return step0()

    def rd(a):
        if 0x8000 <= a < 0xC000 and not cur[0] <= a < cur[0] + 4:
            wreads.setdefault(cur[1], set()).add(a)
        return rd0(a)

    def wr(a, v):
        if text[0] <= a < text[1]:
            twrites.add(cur[1])
        return wr0(a, v)

    cpu.step, cpu.rd8 = step, rd
    if text:
        cpu.wr8 = wr
    n = min(frames or rec.frames, rec.frames)
    t0 = time.monotonic()
    for f in range(n):
        if game == '1942':
            m.sys_in, m.p1, m.p2, m.dswa, m.dswb = (int(v) for v in p[f, :5])
        else:
            m.inputs[:] = (int(v) for v in p[f, :5])
        m.run_frame()
        if f % 20000 == 0:
            print(json.dumps(dict(frame=f, entries=len(entries), seconds=round(time.monotonic() - t0))), flush=True)
    blocks, merged = translation(game, img)
    missing = sorted(v for v in entries if v not in blocks and v not in merged and not 0xC000 <= v < 0x10000)
    unguarded = sorted(v for v in wreads if banked or game == '1942'
                       if v in blocks and 'g_winbase' not in blocks[v][1] and 'aW' not in blocks[v][1])
    return n, missing, unguarded, sorted(twrites)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('game', choices=sorted(GAMES))
    ap.add_argument('--frames', type=int)
    ap.add_argument('--write', action='store_true',
                    help='add the findings to docs/marp-entries.json, window-sites.json and marp-text-writers.json')
    a = ap.parse_args()
    n, missing, unguarded, twrites = run(a.game, a.frames)
    print(json.dumps(dict(game=a.game, frames=n, missing=['%05X' % v for v in missing],
                          unguarded=['%05X' % v for v in unguarded], text_writers=['%05X' % v for v in twrites])))
    if a.write:
        docs = ROOT / 'games' / a.game / 'docs'
        for name, new in (('marp-entries.json', missing), ('window-sites.json', unguarded),
                          ('marp-text-writers.json', twrites)):
            path = docs / name
            old = set(json.loads(path.read_text())) if path.exists() else set()
            if new or path.exists():
                path.write_bytes((json.dumps(sorted(old | set(new))) + '\n').encode())


if __name__ == '__main__':
    main()
