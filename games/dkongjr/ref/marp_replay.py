"""A MARP recording through Donkey Kong Junior: games/dkong/ref/marp_replay.py (its description) with Junior's board,
translation and addresses.

    python ref/marp_replay.py ref [--rec R.zip] [--frames N] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut <S.npz> [--rec R.zip] [--lockstep 600] [--first i] [--count n]

The recording: engine/marp.py RECORDINGS['dkongjr'] (WolfMAME 0.106, raw: IN0, IN1, IN2, DSW0 = ports 0-3).  The
board is Donkey Kong's, and so is the schedule the recording needs: 0.106's 60 Hz frame (51,200 cycles), MAME's Z80
(engine/z80mame.py), recording frame n + 1 driving reference frame n.  The idle loop is Donkey Kong's ($02BD, the
pass counter $6019 in the random byte $6018); the score P1's six BCD digits at $60B2, $6228 lives, $6227 the stage,
$6229 the level; the NMI token of the translation $6001.
"""
import importlib.util
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('dk_marp_replay', HERE.parents[1] / 'dkong' / 'ref' / 'marp_replay.py')
dk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dk)
sys.path[:] = [p for p in sys.path if Path(p).resolve() != (HERE.parents[1] / 'dkong' / 'tools').resolve()]
sys.path.insert(0, str(HERE.parent / 'tools'))


class Junior(dk.Game):
    name = 'dkongjr'
    mset = 'dkongjr'
    nmi_token = 0x6001

    @staticmethod
    def machine():
        from machine import DKongJr
        return DKongJr()

    @staticmethod
    def lock():
        import logic_test
        return logic_test.Lock()


if __name__ == '__main__':
    dk.main(Junior, __doc__)
