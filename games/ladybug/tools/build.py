"""Build LADYBUG.PRG for a 4 MB Atari STE (--sim: the Musashi build for the tests).

    python tools/build.py [--sim] [--debug] [--assets] [--frames N] [-D NAME=VALUE ...] [--tag T]
"""
from pathlib import Path
import argparse
import json
import subprocess
import sys
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / 'engine')]
import gen
from paths import build_dir, ROOT, EXTRACTED
import palette_native as pn
from toolchain import assemble_link


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sim', action='store_true')
    ap.add_argument('--debug', action='store_true')
    ap.add_argument('--assets', action='store_true', help='make the graphics and colours again')
    ap.add_argument('--frames', type=int, default=0)
    ap.add_argument('-D', dest='defines', action='append', default=[])
    ap.add_argument('--tag', help='another run/<tag> folder (default ladybug / ladybug_sim)')
    args = ap.parse_args()
    build = build_dir("ladybug")
    if not (EXTRACTED / "ladybug" / "l1.c4").exists():
        subprocess.run([sys.executable, str(Path(__file__).resolve().parent / 'prepare.py')], check=True)
    (build / 'ladybug.rom').write_bytes(gen.image()[:0x8000])
    try:
        import assets                         # (the renderer's graphics, colours and sprite code)
    except ImportError:
        assets = None
    if assets and (args.assets or pn.changed('ladybug') or not (build / 'lb_assets.s').exists()):
        assets.build()
        pn.stamp('ladybug')
    text, report, _ = gen.generate()
    (build / 'code_main.s').write_text(text)
    (build / 'translation.json').write_text(json.dumps(report, indent=1) + '\n')
    print('main:', {k: v for k, v in report.items() if k not in ('unsupported', 'tables', 'io')},
          len(report['unsupported']), 'unsupported')
    defs = list(args.defines)
    if not any(d.startswith('BUDGET_STEPS=') for d in defs):     # (the reference's: machine.LadyBugPort)
        defs.append('BUDGET_STEPS=%d' % gen.LadyBugPort.BUDGET_STEPS)
    tag = args.tag or ('ladybug_sim' if args.sim else "ladybug")
    out = ROOT / 'run' / tag / 'LADYBUG.PRG'
    out.parent.mkdir(parents=True, exist_ok=True)
    defs += (['SIM=1'] if args.sim else []) + (['DEBUG=1'] if args.debug else [])
    if args.frames:
        defs.append('FRAMES=%d' % args.frames)
    assemble_link("ladybug", 'ladybug.s', tag, str(out), defs)
    print('built %s, %d bytes' % (out, out.stat().st_size))


if __name__ == '__main__':
    main()
