"""Pengo's sound on the STE's YM2149: Pac-Man's model (games/pacman/tools/sound.py; the same Namco WSG, the same
register map at $9000-$901F instead of $5040-$505F, the sound enable at latch bit 1, $9041) with Pengo's waveform PROM
pr1635.ic51.  src/pengo.s includes Pac-Man's snd_update (games/pacman/src/wsg.s); tools/sound_test.py compares them.

    python tools/sound.py          the waveforms, their strongest harmonics and levels
"""
from pathlib import Path
import importlib.util
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / 'engine')]
from machine import load

_spec = importlib.util.spec_from_file_location('pacman_sound', HERE.parents[1] / 'pacman' / 'tools' / 'sound.py')
ps = importlib.util.module_from_spec(_spec)
_saved = list(sys.path)
_spec.loader.exec_module(ps)
sys.path[:] = _saved
ps.PROM = load('pr1635.ic51')
ps.NAME = 'games/pengo/tools/sound.py'

waves, analyse, tables, voice, ym_image, emit = ps.waves, ps.analyse, ps.tables, ps.voice, ps.ym_image, ps.emit

if __name__ == '__main__':
    shifts, levels = tables()
    for w, ((h, rms), s) in enumerate(zip(analyse(), waves())):
        print('wave %d %s  harmonic %d  rms %.2f  levels %s' % (w, ''.join('%x' % x for x in s), h, rms,
                                                                 levels[w * 16:w * 16 + 16]))
