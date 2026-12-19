"""Zaxxon: the Z80 program (24 KB, flat) translated to 68000 code.

    python gen.py   ->  build/zaxxon/code_main.s (+ translation.json)

Roots: reset, the IRQ ($0038), the NMI ($0066: the service switch's test mode), the idle hook $01F4
(machine.ZaxxonPort) and the coverage (build/zaxxon/cover<seed>.pkl, ref/cover.py in the port's schedule).  The
runtime (src/zaxxon.s) delivers the IRQ at the hook: z80_hook (d7 = the pc) returns to go on or jumps to $0038 with
TOKEN as its return address.
Memory-mapped I/O: the static reads of SW00 $C000, SW01 $C001, DSW02 $C002, DSW03 $C003 and SW100 $C100 read Z80
addresses $7F00-$7F04 (unmapped on the board; IO_IN), where the runtime keeps the inputs; so the stores to the LS259
U55 ($C000-$C007: coin latch enables, coin counters, flip) are plain stores into the block, and those to $C000-$C002
that clear a coin latch call zx_coin (COIN_SITES: `ld (bc),a` in the IRQ, `ld (hl),a` at the boot).  The U56 latches
($FFF0-$FFFB: IRQ enable, colour banks, background enable and position) and the 8255 ($FF3C-$FF3F) are plain stores
the runtime and the renderer read.  The stores to the video RAM ($8000-$83FF, the coverage's write sites) list the
cell they hit (cell_dirty, cell_list) through zx_mark_* routines that keep the flags.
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
from machine import ZaxxonPort, load, PROGRAM

BUILD = build_dir('zaxxon')
HOOKS = [ZaxxonPort.IDLE]
TOKEN = ZaxxonPort.TOKEN
SEEDS = [int(x) for x in os.environ.get('ZX_SEEDS', '').split(',') if x] or range(1, 14)
ROM_END = 0x6000
IO_IN = {0xC000: 0x7F00, 0xC001: 0x7F01, 0xC002: 0x7F02, 0xC003: 0x7F03, 0xC100: 0x7F04}
# the stores to U55 Q0-Q2 (coin latch enables; 0 clears the latch): (pc, the address register)
COIN_SITES = {0x00B4: 'bc', 0x00B6: 'bc', 0x00C7: 'bc', 0x00C9: 'bc', 0x00D0: 'bc', 0x00D2: 'bc', 0x01CC: 'hl',
              0x01CE: 'hl', 0x01D0: 'hl'}
# calls of leaf functions of up to this many instructions are emitted in place, rst helpers and inner jumps too
# `call $002A` (the inside of rst $28: pops the table address) with a word table of jump targets behind it ($023E)
TABLE_CALLS = {0x002A: ROM_END}
# rst $28 tables whose end the scan can not see (the address after the rst: entries).  $090C ($600A's states): 24
# entries up to the code at $093C, entries 1-3 never indexed and code ($090E call $0393, $0911 jp $05E9: the scan stops
# there, and state 13's $2C3C went untranslated); $2C38 ($6290): two entries, then the code at $2C3C
RST28_COUNTS = {0x090C: 24, 0x2C38: 2}
INLINE = int(os.environ.get('ZX_INLINE', '16'))


def image():
    rom = b''.join(load(n) for n in PROGRAM)
    return rom + bytes(0x10000 - len(rom))


def coverage():
    require_coverage('zaxxon', ['cover%d.pkl' % s for s in SEEDS])
    pcs, jumps, writes, io = set(), set(), set(), set()
    for s in SEEDS:
        d = pickle.loads((BUILD / ('cover%d.pkl' % s)).read_bytes())
        pcs |= d['pcs']
        jumps |= d['jumps']
        writes |= d['writes']
        io |= d['io']
    return pcs, jumps, writes, io


class ZEmitter(z80x.Emitter):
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


def tile_marks(code, writes):
    """pc -> the line that lists the video RAM cell its store hit (a routine per address register; static stores
    list their cell directly; block moves mark every cell)"""
    out = {}
    for pc in sorted({pc for pc, a in writes if 0x8000 <= a < 0xA000}):
        ins = code.get(pc)
        if ins is None:
            continue
        if ins.mn in ('ldir', 'lddr', 'ldi', 'ldd'):
            out[pc] = 'bsr zx_mark_all'
            continue
        dst = (ins.ops[-1] if ins.mn in ('set', 'res') else ins.ops[0]) if ins.ops else None
        if ins.mn in ('push', 'call', 'rst') or dst is None:
            raise RuntimeError('video RAM write by %04X %s' % (pc, ins.text))
        if dst[0] == 'ind16':
            out[pc] = 'pea %d.w\n\tbsr zx_mark_n\n\taddq.l #4,a7' % (dst[1] & 0x3ff)
            if ins.mn == 'ld' and ins.ops[1][0] == 'r16':          # (ld (nn),rr: two bytes)
                out[pc] += '\n\tpea %d.w\n\tbsr zx_mark_n\n\taddq.l #4,a7' % ((dst[1] + 1) & 0x3ff)
        elif dst[0] == 'ind' and dst[1] in ('hl', 'de', 'bc', 'ix', 'iy') and ins.mn in (
                'ld', 'inc', 'dec', 'set', 'res', 'rlc', 'rrc', 'rl', 'rr', 'sla', 'sra', 'srl', 'sll', 'rld', 'rrd'):
            if dst[1] in ('ix', 'iy'):
                out[pc] = 'pea %d.w\n\tbsr zx_mark_%s\n\taddq.l #4,a7' % (dst[2], dst[1])
            else:
                out[pc] = 'bsr zx_mark_%s' % dst[1]
        else:
            raise RuntimeError('video RAM write by %04X %s (form)' % (pc, ins.text))
    return out


def check_io(code, io, writes):
    """the accesses the translation handles: static reads of the inputs (IO_IN), the coin latch stores (COIN_SITES),
    the video and sprite RAM without their mirrors, nothing else at unmapped addresses"""
    for pc, a, rw in sorted(io):
        ins = code.get(pc)
        if ins is None:
            continue
        if rw == 'r':
            if not (ins.mn == 'ld' and ins.ops[1] == ('ind16', a) and a in IO_IN):
                raise RuntimeError('I/O read of %04X by %04X %s' % (a, pc, ins.text))
            continue
        if 0xC000 <= a <= 0xC002 and pc not in COIN_SITES:
            raise RuntimeError('coin latch store to %04X by %04X %s (not in COIN_SITES)' % (a, pc, ins.text))
        if pc in COIN_SITES:
            reg = COIN_SITES[pc]
            if not (ins.mn == 'ld' and ins.ops[0] == ('ind', reg, 0) and 0xC000 <= a <= 0xC007):
                raise RuntimeError('coin site %04X: %s writes %04X' % (pc, ins.text, a))
            continue
        if not (0xC003 <= a <= 0xC007 or 0xFF3C <= a <= 0xFF3F or 0xFFF0 <= a <= 0xFFFF):
            raise RuntimeError('store to %04X by %04X %s' % (a, pc, ins.text))
    for pc, a in sorted(writes):
        if 0x8400 <= a < 0xA000 or 0xA100 <= a < 0xC000:
            raise RuntimeError('store to the mirror %04X by %04X' % (a, pc))


def generate():
    rom = image()
    pcs, jumps, writes, io = coverage()
    pcs = {p for p in pcs if p < ROM_END}
    roots = {0, 0x38, 0x66} | set(HOOKS) | {j for j in jumps if j < ROM_END}
    cache = {}
    while True:
        code, tables = discover.discover(rom, sorted(roots | pcs), known=pcs, rst28_tables=True, hl_tables=True,
                                        table_calls=TABLE_CALLS, rst28_forward=True, rst28_counts=RST28_COUNTS)
        code = {pc: ins for pc, ins in code.items() if pc < ROM_END}
        missing = discover.skip_returns(rom, code, lambda pc: pc < ROM_END, cache) - set(code)
        if not missing:
            break
        roots |= missing
    check_io(code, io, writes)
    cfg = z80x.Config(mode='signed', block=0x10000, table_entries=0x10000, iyaddr=0x7FF0, fshadow=0x7FF2,
                      io_read_redirect=IO_IN, write_hooks=[], nmi_token=TOKEN, token_sym='z80_irq_ret',
                      rst28_tables=True, hl_tables=True, bit_s=False, inline_leaves=INLINE, inline_limit=ROM_END,
                      inline_rst=True, inline_jumps=True, **z80x.FAST)
    joins = set(roots)
    for nxt, targets in tables.values():
        joins |= set(targets)
    marks = tile_marks(code, writes | discover.uncovered_writes(code, pcs, 0x8000, 0xA000))     # (docs/marp.md)
    for pc in COIN_SITES:
        if pc in code:
            marks[pc] = 'bsr zx_coin_%s' % COIN_SITES[pc]
    em = compile_code(code, joins, cfg, set(HOOKS), emitter=ZEmitter, ijmp_flags=True, flags_at=set(HOOKS),
                      tile_sites=marks)
    seen = [u for u in em.unsupported if u[0] in pcs]
    if seen:
        raise RuntimeError('observed instructions cannot be translated: %s' % seen)
    out = ['; generated: Zaxxon Z80 -> 68000 (games/zaxxon/tools/gen.py)', '\tsection text,code']
    out += em.lines
    missing = sorted(p for p in em.refs if p not in code)
    for p in missing:
        out += ['Z%04X:\tmove.w #$%04X,d7' % (p, p), '\tjmp z80_badpc']
    out += ['\tsection data,data'] + dispatch_table(code, em)
    report = {'instructions': len(code), 'unsupported': em.unsupported, 'missing': ['%04X' % p for p in missing],
              'tables': {'%04X' % k: ['%04X' % t for t in v[1]] for k, v in tables.items()},
              'tile_sites': len(marks), 'jumps': len(jumps), 'coverage': len(pcs),
              'discovered_only': len(set(code) - pcs), 'io': sorted(io)}
    return '\n'.join(out) + '\n', report, code


def dispatch_table(code, em):
    """a long per Z80 address in byte-swapped order (the word a ret reads from the Z80 stack): the translated label,
    z80_irq_ret for TOKEN, else z80_badpc"""
    labels = {p: 'Z%04X' % p for p in code if p not in em.no_entry}
    labels[TOKEN] = 'z80_irq_ret'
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
