"""Bomb Jack: the sound board's Z80 driver (01_h03t.3h, 8 KB) translated to 68000 code (engine/z80x.py).

    from sndgen import generate; text, report = generate()   -> build/bombjack/snd_code.s

Labels X<pc>, the dispatch table snd_dispatch_sw, the register map of the main program's translation (z80x.FAST: d0
A, d1 BC (byte-swapped), d2 DE, d3 HL, d4 IX, a2 IY, d6 the flags, a5 SP, a6 the sound CPU's 64 KB block, a4 the
table); src/sound.s saves the main program's registers around it.

The driver keeps the three AYs' 16 registers as images in its RAM ($4360-$438F, tools/sound.py) and writes all of
them every frame with `out (c),a` ($04EB / $04F0): the outs are emitted as nothing (the STE player reads the images);
an `in` stops the build.  The command latch ($6000, a static `ld a,($6000)` in the NMI handler and the boot) is a
plain byte of the block: the runtime puts the command there before the NMI and clears it after (the read clears the
latch).  The wait for the NMI ($0097, `bit 0,(hl); jr z,$0097`) is the hook snd_hook.  The runtime enters at $0000
(the boot) and at $0066 (the NMI, TOKEN as its return address) and comes back from the hook.
"""
from pathlib import Path
import pickle
import sys
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / 'engine')]
import z80x
import discover
from translate import compile_code
from sound import WAIT, TOKEN, rom
from paths import build_dir, require_coverage

ROM_END = 0x2000
GAME = 'bombjack'
# Natives (src/sound.s; each ends with the Z80 ret): $04E6, the register writes of a chip (16 x two outs: nothing on the
# STE) -> B = 0, A = the image's last byte, HL + 16 (C unchanged; the flags are dead: `ret`, then $0094 `ld hl,$4390;
# bit 0,(hl)`); $03F8, the 16-bit division HL / DE -> HL the quotient, DE the remainder (by 0: HL = $FFFF, DE = HL),
# BC and AF kept (the routine pushes and pops them)
NATIVES = {0x04E6: 'snd_n04e6', 0x03F8: 'snd_n03f8'}


def image():
    r = rom()
    return r + bytes(0x10000 - len(r))


class SEmitter(z80x.Emitter):
    def x_in(self, ins):
        raise z80x.Unsupported('in ' + ins.text)

    def x_out(self, ins):
        self.e('; %s: the AY registers are read from the driver\'s images' % ins.text)


def coverage():
    """the pcs, computed jumps and the accesses of ref/cover_sound.py's runs"""
    require_coverage(GAME, ['cover_sound0.pkl'])
    pcs, jumps, odd, outs = set(), set(), [], set()
    for f in sorted(build_dir(GAME).glob('cover_sound*.pkl')):
        d = pickle.loads(f.read_bytes())
        pcs |= d['pcs']
        jumps |= d['jumps']
        odd += d['odd']
        outs |= d['outs']
    if odd:
        raise RuntimeError('unexpected sound board accesses: %s' % sorted(set(odd))[:8])
    if outs - {0x04ED, 0x04F2}:             # (the pc after `out (c),a` at $04EB / $04F0)
        raise RuntimeError('outs elsewhere: %s' % sorted('%04X' % p for p in outs))
    if any(p >= ROM_END for p in pcs):
        raise RuntimeError('sound code outside the ROM')
    return pcs, {j for j in jumps if j < ROM_END}


def generate():
    rom_img = image()
    pcs, jumps = coverage()
    roots = {0, 0x66, WAIT} | jumps
    cache = {}
    while True:
        code, tables = discover.discover(rom_img, sorted(roots | pcs), known=pcs, rst28_tables=False, hl_tables=True)
        code = {pc: ins for pc, ins in code.items() if pc < ROM_END}
        missing = discover.skip_returns(rom_img, code, lambda pc: pc < ROM_END, cache) - set(code)
        if not missing:
            break
        roots |= missing
    cfg = z80x.Config(prefix='X', table='snd_dispatch', token_sym='snd_token_ret', mode='signed', block=0x10000,
                      iyaddr=0x7FF0, fshadow=0x7FF2, io_read_redirect={}, write_hooks=[], nmi_token=TOKEN,
                      table_entries=0x10000, rst28_tables=False, hl_tables=True, bit_s=False, inline_leaves=8,
                      inline_limit=ROM_END, inline_rst=True, **z80x.FAST)
    joins = set(roots)
    for nxt, targets in tables.values():
        joins |= set(targets)
    em = compile_code(code, joins, cfg, {WAIT}, emitter=SEmitter, ijmp_flags=True, flags_at=set(), natives=NATIVES)
    out = ['; generated: Bomb Jack sound Z80 -> 68000 (games/bombjack/tools/sndgen.py)', '\tsection text,code']
    out += [l.replace('z80_hook', 'snd_hook').replace('z80_badpc', 'snd_badpc').replace('z80_unsupported', 'snd_badpc')
            for l in em.lines]
    missing = sorted(p for p in em.refs if p not in code)
    for p in missing:
        out += ['X%04X:\tmove.w #$%04X,d7' % (p, p), '\tjmp snd_badpc']
    out += ['\tsection data,data'] + dispatch_table(code, em)
    seen = [u for u in em.unsupported if u[0] in pcs]
    if seen:
        raise RuntimeError('observed sound instructions cannot be translated: %s' % seen)
    report = {'instructions': len(code), 'coverage': len(pcs), 'unsupported': em.unsupported,
              'missing': ['%04X' % p for p in missing],
              'tables': {'%04X' % k: ['%04X' % t for t in v[1]] for k, v in tables.items()}}
    return '\n'.join(out) + '\n', report


def dispatch_table(code, em):
    labels = {p: 'X%04X' % p for p in code if p not in em.no_entry}
    labels[TOKEN] = 'snd_token_ret'
    rows, run = ['\tcnop 0,4', 'snd_dispatch_sw:'], 0
    for swapped in range(65536):
        label = labels.get(((swapped & 255) << 8) | (swapped >> 8))
        if label is None:
            run += 1
            continue
        if run:
            rows.append('\tdcb.l %d,snd_badpc' % run)
            run = 0
        rows.append('\tdc.l %s' % label)
    if run:
        rows.append('\tdcb.l %d,snd_badpc' % run)
    return rows


if __name__ == '__main__':
    text, rep = generate()
    (build_dir(GAME) / 'snd_code.s').write_text(text)
    print({k: v for k, v in rep.items() if k not in ('tables', 'unsupported')}, len(rep['unsupported']), 'unsupported')
