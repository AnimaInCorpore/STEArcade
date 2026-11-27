"""The STE port's graphics and colours (build/pengo/, ROM-derived: never committed): Pac-Man's asset builder
(games/pacman/tools/assets.py build()) with Pengo's board.

    python tools/assets.py

The same files and symbols as Pac-Man's (src/render.s is Pac-Man's renderer, games/pacman/src/render.s):
* pm_spr.bin: the 128 sprites (two banks of 64) turned, 128 bytes each; pm_tiles.bin: the 512 tiles (two banks), 16
  bytes each.
* pm_assets.s: pm_pal (two rows of 16: the palette PROM's two banks; latch bit 2 picks one), pm_cpen (64 colours x 4
  pens: the colour index in the bank; the colour lookup bank, latch bit 6, adds 32), pm_cpat (per colour its
  transparency pattern, -1: every pen black), pm_cells / pm_ckind, the tile converters (pm_tconv: 64 colours x 4
  kinds), the sprite programs (pm_shapes: shape = pattern << 9 | code << 2 | flips, the coverage's shapes).
A pen is transparent where its lookup entry is 0 (MAME's transpen_mask of the colour & $3F); entry 0 is black in both
palette banks.  Unlike Pac-Man's, some colours have no transparent pen (pen 0 not black): PM_PEN0 in src/pengo.s.

The lines (src/pengo.s, the README): Hatari shows 274 of the 288 with both borders open.  Shown: 0-6 (the scores),
16-273 (the eggs' row, the ice field with its walls: buffer line = arcade line, the sprites' MAME clip 16-271), 278-286
(the bottom wall's last two lines, the round and the credit row).  Left out: 7-15 (drawn only by the attract mode's
intermission, its sky), 274-277 (four lines of the bottom wall's stripes: they stay alternating) and 287 (a few pixels of
the copyright sign).  The display starts at buffer line 9 (GT).
"""
from pathlib import Path
import importlib.util
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / 'engine')]
import machine                              # (Pengo's: imported first, so Pac-Man's module below finds it as `machine`)
from paths import build_dir

_saved = list(sys.path)
_spec = importlib.util.spec_from_file_location('pacman_assets', HERE.parents[1] / 'pacman' / 'tools' / 'assets.py')
pa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pa)
sys.path[:] = _saved

BUILD = build_dir('pengo')
GT = 9
SHOWN = list(range(0, 7)) + list(range(16, 274)) + list(range(278, 287))
KINDS = [tuple(range(0, 8)), tuple(range(0, 7)), (0, 1, 6, 7), tuple(range(0, 8))]   # (4 a colour: the 4th unused)


def patterns(g):
    """the transparent pens of the colours that draw something, in a fixed order"""
    out = set()
    for c in range(64):
        tr = tuple(p for p in range(4) if g.lut[4 * c + p] == 0)
        if len(tr) < 4:
            out.add(tr)
    return sorted(out)


def build():
    g = machine.Gfx()
    assert len(SHOWN) == 274
    pats = patterns(g)
    pa.build(g, BUILD, pats, SHOWN, GT, KINDS, ncolours=64, palettes=2, by='games/pengo/tools/assets.py')
    print('transparency patterns:', pats)
    return pats


if __name__ == '__main__':
    build()
