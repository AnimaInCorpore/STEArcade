"""Galaxian: the main Z80 program (10 KB, flat) translated to 68000 code.

    python gen.py   ->  build/galaxian/code_main.s (+ translation.json)

Roots: reset, the NMI, the idle hook $2017 and the coverage (build/galaxian/cover<seed>.pkl, ref/cover.py in the
port's schedule).  `rst $28` jumps through the word table behind it (discover's rst_data, Pac-Man's rst $20).  The
runtime delivers the NMI at the hook (machine.GalaxianPort): z80_hook (d7 = the pc) returns to go on or jumps to the
NMI with TOKEN as its return address.
Memory-mapped I/O: the static reads of IN0 $6000, IN1 $6800, IN2 $7000 and the watchdog $7800 (the coverage's
addresses: IO_IN) read Z80 addresses $8100-$8103 (unmapped on the board: the runtime keeps the inputs there, $FF for the
watchdog); the stores to $6000-$7FFF are plain stores into the block (the runtime reads the NMI enable $7001, the
stars $7004 and the sound's latch bytes $6004-$6007, $6800-$6807 and pitch $7800 once a frame: the coverage shows no
change held for less than four frames).  The stores to the video RAM ($5000-$53FF, the coverage's write sites) list the
cell they hit through gx_mark_* routines that keep the flags.
"""
from pathlib import Path
import json
import os
import pickle
import sys
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / 'engine')]
import z80x
import discover
from translate import compile_code
from paths import build_dir, require_coverage
from machine import GalaxianPort, rom_image

BUILD = build_dir('galaxian')
HOOKS = [GalaxianPort.IDLE]
TOKEN = GalaxianPort.TOKEN
SEEDS = [int(x) for x in os.environ.get('GX_SEEDS', '').split(',') if x] or range(1, 16)
ROM_END = 0x2800
RST_DATA = {0x28: 'table'}
IN_BASE = 0x8100
IO_IN = {0x6000: IN_BASE, 0x6800: IN_BASE + 1, 0x7000: IN_BASE + 2, 0x7800: IN_BASE + 3}
VIDEO = (0x5000, 0x5400)
INLINE = int(os.environ.get('GX_INLINE', '16'))


def image():
    rom = rom_image()
    return rom + bytes(0x10000 - len(rom))


def coverage():
    require_coverage('galaxian', ['cover%d.pkl' % s for s in SEEDS])
    pcs, jumps, writes, io = set(), set(), set(), set()
    for s in SEEDS:
        d = pickle.loads((BUILD / ('cover%d.pkl' % s)).read_bytes())
        pcs |= d['pcs']
        jumps |= d['jumps']
        writes |= d['writes']
        io |= d['io']
    return pcs, jumps, writes, io


class GEmitter(z80x.Emitter):
    def __init__(self, *a, tile_sites=None, **k):
        super().__init__(*a, **k)
        self.tile_sites = tile_sites or {}

    def x_in(self, ins):
        raise z80x.Unsupported('in ' + ins.text)

    def x_out(self, ins):
        raise z80x.Unsupported('out ' + ins.text)

    def emit_ins(self, pc, live_out_override=None, with_label=True):
        super().emit_ins(pc, live_out_override, with_label)
        mark = self.tile_sites.get(pc)
        if mark:
            self.e(mark)                      # (the marks keep the flags)


def tile_marks(code, writes, prefix='gx'):
    """pc -> the line that marks the cell its store hit (a routine per address register; static stores mark their cell
    directly; block moves and the fill restarts mark everything)"""
    out = {}
    for pc in sorted({pc for pc, a in writes if VIDEO[0] <= a < VIDEO[1]}):
        ins = code.get(pc)
        if ins is None:
            continue
        if ins.mn in ('ldir', 'lddr', 'ldi', 'ldd') or ins.mn == 'rst':
            out[pc] = 'bsr %s_mark_all' % prefix
            continue
        dst = (ins.ops[-1] if ins.mn in ('set', 'res') else ins.ops[0]) if ins.ops else None
        if ins.mn in ('push', 'call') or dst is None:
            raise RuntimeError('video RAM write by %04X %s' % (pc, ins.text))
        if dst[0] == 'ind16':
            out[pc] = 'pea %d.w\n\tbsr %s_mark_n\n\taddq.l #4,a7' % (dst[1] & 0x3ff, prefix)
            if ins.mn == 'ld' and ins.ops[1][0] == 'r16':          # (ld (nn),rr: two bytes)
                out[pc] += '\n\tpea %d.w\n\tbsr %s_mark_n\n\taddq.l #4,a7' % ((dst[1] + 1) & 0x3ff, prefix)
        elif dst[0] == 'ind' and dst[1] in ('hl', 'de', 'bc', 'ix', 'iy') and ins.mn in (
                'ld', 'inc', 'dec', 'set', 'res', 'rlc', 'rrc', 'rl', 'rr', 'sla', 'sra', 'srl', 'sll', 'rld', 'rrd'):
            if dst[1] in ('ix', 'iy'):
                out[pc] = 'pea %d.w\n\tbsr %s_mark_%s\n\taddq.l #4,a7' % (dst[2], prefix, dst[1])
            else:
                out[pc] = 'bsr %s_mark_%s' % (prefix, dst[1])
        else:
            raise RuntimeError('video RAM write by %04X %s (form)' % (pc, ins.text))
    return out


def check_io(code, io, writes):
    """the accesses the translation handles: static reads of the inputs, stores to the I/O at its base addresses"""
    for pc, a, rw in sorted(io):
        ins = code.get(pc)
        if ins is None:
            continue
        if rw == 'r':
            if not (ins.mn == 'ld' and ins.ops[1] == ('ind16', a) and a in IO_IN):
                raise RuntimeError('read of %04X by %04X %s (not a static input read)' % (a, pc, ins.text))
        elif a < 0x4000 or 0x4400 <= a < 0x5000 or a >= 0x8000:
            raise RuntimeError('store to %04X by %04X %s' % (a, pc, ins.text))
        elif 0x5400 <= a < 0x5800 or 0x5900 <= a < 0x6000:
            raise RuntimeError('store to the mirror %04X by %04X %s' % (a, pc, ins.text))
        elif 0x6000 <= a < 0x8000 and a & 0x7F8 and a != 0x7008:
            raise RuntimeError('I/O store at the mirror %04X by %04X %s' % (a, pc, ins.text))


def generate():
    rom = image()
    pcs, jumps, writes, io = coverage()
    pcs = {p for p in pcs if p < ROM_END}
    known = set(pcs)
    roots = {0, 0x66} | set(HOOKS) | {j for j in jumps if j < ROM_END}
    cache = {}
    while True:
        code, tables = discover.discover(rom, sorted(roots | known), known=known, rst28_tables=False, hl_tables=True,
                                         rst_data=RST_DATA)
        code = {pc: ins for pc, ins in code.items() if pc < ROM_END}
        missing = discover.skip_returns(rom, code, lambda pc: pc < ROM_END, cache) - set(code)
        if not missing:
            break
        roots |= missing
    check_io(code, io, writes)
    cfg = z80x.Config(mode='signed', block=0x10000, table_entries=0x10000, iyaddr=0x81F0, fshadow=0x81F2,
                      iaddr=0x81F4, io_read_redirect=IO_IN, write_hooks=[], nmi_token=TOKEN, token_sym='z80_nmi_ret',
                      rst28_tables=False, hl_tables=True, bit_s=False, inline_leaves=INLINE, inline_limit=ROM_END,
                      inline_rst=True, inline_jumps=True, **z80x.FAST)
    joins = set(roots)
    for nxt, targets in tables.values():
        joins |= set(targets)
    marks = tile_marks(code, writes | discover.uncovered_writes(code, pcs, *VIDEO))     # (docs/marp.md)
    em = compile_code(code, joins, cfg, set(HOOKS), emitter=GEmitter, ijmp_flags=True, flags_at=set(HOOKS),
                      tile_sites=marks)
    seen = [u for u in em.unsupported if u[0] in known]
    if seen:
        raise RuntimeError('observed instructions cannot be translated: %s' % seen)
    out = ['; generated: Galaxian main Z80 -> 68000 (games/galaxian/tools/gen.py)', '\tsection text,code']
    out += em.lines
    missing = sorted(p for p in em.refs if p not in code)
    for p in missing:
        out += ['Z%04X:\tmove.w #$%04X,d7' % (p, p), '\tjmp z80_badpc']
    out += ['\tsection data,data'] + dispatch_table(code, em, TOKEN)
    report = {'instructions': len(code), 'unsupported': em.unsupported, 'missing': ['%04X' % p for p in missing],
              'tables': {'%04X' % k: ['%04X' % t for t in v[1]] for k, v in tables.items()},
              'tile_sites': len(marks), 'jumps': len(jumps), 'coverage': len(pcs),
              'discovered_only': len(set(code) - pcs), 'io': sorted(io)}
    return '\n'.join(out) + '\n', report, code


def dispatch_table(code, em, token):
    """a long per Z80 address in byte-swapped order (the word a ret reads from the Z80 stack): the translated label,
    z80_nmi_ret for TOKEN, else z80_badpc (Gyruss's layout)"""
    labels = {p: 'Z%04X' % p for p in code if p not in em.no_entry}
    labels[token] = 'z80_nmi_ret'
    rows, run = ['\tcnop 0,4', 'z80_dispatch_sw:'], 0
    for swapped in range(65536):
        label = labels.get(((swapped & 255) << 8) | (swapped >> 8))
        if label is None:
            run += 1
            continue
        if run:
            rows.append('\tdcb.l %d,z80_badpc' % run)
            run = 0
        rows.append('\tdc.l %s' % label)
    if run:
        rows.append('\tdcb.l %d,z80_badpc' % run)
    return rows


if __name__ == '__main__':
    text, report, _ = generate()
    (BUILD / 'code_main.s').write_text(text)
    (BUILD / 'translation.json').write_text(json.dumps(report, indent=1) + '\n')
    print({k: v for k, v in report.items() if k not in ('unsupported', 'tables', 'io')}, len(report['unsupported']),
          'unsupported')
