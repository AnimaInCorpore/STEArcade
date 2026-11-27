"""Build SCRAMBLE.PRG for a 4 MB Atari STE (--sim: the Musashi build for the tests).

    python tools/build.py [--sim] [--debug] [--assets] [--frames N] [-D NAME=VALUE ...] [--tag T]

-D NOSOUND=1: without the sound board (src/ksound.s; tools/sndgen.py needs ref/cover_sound.py's coverage).
"""
from pathlib import Path
import argparse
import json
import subprocess
import sys
HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[2] / 'scramble' / 'tools'), str(HERE.parents[3] / 'engine')]
import gen
from paths import build_dir, ROOT, EXTRACTED
from toolchain import assemble_link


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sim', action='store_true')
    ap.add_argument('--debug', action='store_true')
    ap.add_argument('--assets', action='store_true', help='make the graphics and colours again')
    ap.add_argument('--frames', type=int, default=0)
    ap.add_argument('-D', dest='defines', action='append', default=[])
    ap.add_argument('--tag', help='another run/<tag> folder (default scramble / scramble_sim)')
    args = ap.parse_args()
    build = build_dir('scramble')
    if not (EXTRACTED / 'scramble' / 's1.2d').exists():
        subprocess.run([sys.executable, str(Path(__file__).resolve().parent / 'prepare.py')], check=True)
    (build / 'scramble.rom').write_bytes(gen.image()[:0x4000])
    import gxassets
    if args.assets or not (build / 'gx_assets.s').exists():
        gxassets.build('scramble')
    text, report, _ = gen.generate()
    (build / 'code_main.s').write_text(text)
    (build / 'translation.json').write_text(json.dumps(report, indent=1) + '\n')
    print('main:', {k: v for k, v in report.items() if k not in ('unsupported', 'tables', 'io')},
          len(report['unsupported']), 'unsupported')
    defs = list(args.defines)
    if not any(d.startswith('NOSOUND') for d in defs):
        import sndgen
        (build / 'snd.rom').write_bytes(sndgen.image('scramble')[:0x1800])
        stext, srep = sndgen.generate('scramble')
        (build / 'snd_code.s').write_text(stext)
        print('sound: instructions', srep['instructions'], 'unsupported', len(srep['unsupported']), 'missing',
              len(srep['missing']))
    tag = args.tag or ('scramble_sim' if args.sim else 'scramble')
    out = ROOT / 'run' / tag / 'SCRAMBLE.PRG'
    out.parent.mkdir(parents=True, exist_ok=True)
    defs += (['SIM=1'] if args.sim else []) + (['DEBUG=1'] if args.debug else [])
    if args.frames:
        defs.append('FRAMES=%d' % args.frames)
    assemble_link('scramble', 'scramble.s', tag, str(out), defs)
    print('built %s, %d bytes' % (out, out.stat().st_size))


if __name__ == '__main__':
    main()
