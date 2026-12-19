"""Scramble: the main Z80 program (16 KB, flat) translated to 68000 code.

    python gen.py   ->  build/scramble/code_main.s (+ translation.json)

Roots: reset, the NMI, the idle hook $01CE and the coverage (build/scramble/cover<seed>.pkl, ref/cover.py in the port's
schedule).  The runtime delivers the NMI at the hook (machine.ScramblePort).
Memory-mapped I/O: the static reads of the watchdog $7000 read $FF (IO_IN: $7F00 in the block); the PPIs ($8000-$FFFF)
are plain loads and stores into the block: after each store the coverage saw there, sc_ppi_<reg> (the address in a
register, or on the stack for a static one; flags kept) runs the PPIs' write (machine.PPI: the sound latch and
trigger, the protection, the control words) and keeps the read-back bytes current: IN0-IN2 at $8100-$8102 (the
runtime's inputs, IN2 with the protection's bits), PPI 1's port C at $8202 and $9212, $FF at the control registers
$9103 (the reads the coverage saw: any other stops the build).  The video RAM stores ($4800-$4FFF) list their cell
(gx_mark_*); the boot's clearing of the mirror $4C00-$4FFF also writes the base's bytes (the same value: checked by the
logic test).  Stores to $6800-$6807 are plain stores the runtime reads (NMI enable, background, stars).
"""
from pathlib import Path
import json
import os
import pickle
import sys
HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[2] / 'galaxian' / 'tools'), str(HERE.parents[3] / 'engine')]
import z80x
import discover
from translate import compile_code
from paths import build_dir, require_coverage
from machine import ScramblePort, rom_image

BUILD = build_dir('scramble')
HOOKS = [ScramblePort.IDLE]
TOKEN = ScramblePort.TOKEN
SEEDS = [int(x) for x in os.environ.get('SC_SEEDS', '').split(',') if x] or range(1, 17)
ROM_END = 0x4000
IO_IN = {0x7000: 0x7F00}
PPI_READS = {0x8100, 0x8101, 0x8102, 0x8202, 0x9212, 0x9103}
VIDEO = (0x4800, 0x5000)
INLINE = int(os.environ.get('SC_INLINE', '16'))


def image():
    rom = rom_image()
    return rom + bytes(0x10000 - len(rom))


def coverage():
    require_coverage('scramble', ['cover%d.pkl' % s for s in SEEDS])
    pcs, jumps, writes, io = set(), set(), set(), set()
    for s in SEEDS:
        d = pickle.loads((BUILD / ('cover%d.pkl' % s)).read_bytes())
        pcs |= d['pcs']
        jumps |= d['jumps']
        writes |= d['writes']
        io |= d['io']
    return pcs, jumps, writes, io


class SEmitter(z80x.Emitter):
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
            self.e(mark)                      # (the marks and the PPI hooks keep the flags)


def site_line(ins, routine, pc):
    """the hook after a store: by its address register, or the static address pushed"""
    dst = ins.ops[0] if ins.ops else None
    if ins.mn != 'ld' or dst is None:
        raise RuntimeError('store by %04X %s (form)' % (pc, ins.text))
    if dst[0] == 'ind16':
        return 'pea %d.w\n\tbsr %s_n\n\taddq.l #4,a7' % (dst[1] - 0x10000 if dst[1] >= 0x8000 else dst[1], routine)
    if dst[0] == 'ind' and dst[1] in ('hl', 'de', 'bc'):
        return 'bsr %s_%s' % (routine, dst[1])
    raise RuntimeError('store by %04X %s (form)' % (pc, ins.text))


def tile_marks(code, writes):
    out = {}
    for pc in sorted({pc for pc, a in writes if VIDEO[0] <= a < VIDEO[1]}):
        ins = code.get(pc)
        if ins is None:
            continue
        if ins.mn in ('ldir', 'lddr', 'ldi', 'ldd') or ins.mn == 'rst':
            out[pc] = 'bsr gx_mark_all'
            continue
        dst = (ins.ops[-1] if ins.mn in ('set', 'res') else ins.ops[0]) if ins.ops else None
        if ins.mn in ('push', 'call') or dst is None:
            raise RuntimeError('video RAM write by %04X %s' % (pc, ins.text))
        if dst[0] == 'ind16':
            out[pc] = 'pea %d.w\n\tbsr gx_mark_n\n\taddq.l #4,a7' % (dst[1] & 0x3ff)
            if ins.mn == 'ld' and ins.ops[1][0] == 'r16':
                out[pc] += '\n\tpea %d.w\n\tbsr gx_mark_n\n\taddq.l #4,a7' % ((dst[1] + 1) & 0x3ff)
        elif dst[0] == 'ind' and dst[1] in ('hl', 'de', 'bc', 'ix', 'iy') and ins.mn in (
                'ld', 'inc', 'dec', 'set', 'res', 'rlc', 'rrc', 'rl', 'rr', 'sla', 'sra', 'srl', 'sll', 'rld', 'rrd'):
            if dst[1] in ('ix', 'iy'):
                out[pc] = 'pea %d.w\n\tbsr gx_mark_%s\n\taddq.l #4,a7' % (dst[2], dst[1])
            else:
                out[pc] = 'bsr gx_mark_%s' % dst[1]
            if ins.mn == 'ld' and dst[1] == 'hl':
                out[pc] = 'bsr sc_vmirror_hl\n\t' + out[pc]        # (the mirror's store also into the base)
        else:
            raise RuntimeError('video RAM write by %04X %s (form)' % (pc, ins.text))
    return out


def check_io(code, io):
    """the accesses the translation handles -> {pc: the PPI hook's line}"""
    hooks = {}
    for pc, a, rw in sorted(io):
        ins = code.get(pc)
        if ins is None:
            continue
        if rw == 'r':
            if a in IO_IN:
                if not (ins.mn == 'ld' and ins.ops[1] == ('ind16', a)):
                    raise RuntimeError('read of %04X by %04X %s (not static)' % (a, pc, ins.text))
            elif a not in PPI_READS:
                raise RuntimeError('read of %04X by %04X %s' % (a, pc, ins.text))
        elif a >= 0x8000:
            hooks[pc] = site_line(ins, 'sc_ppi', pc)
        elif a < 0x4000 or 0x5100 <= a < 0x6800 or 0x7000 <= a < 0x8000 and a & 0x7FF != 5:
            raise RuntimeError('store to %04X by %04X %s' % (a, pc, ins.text))
    return hooks


def generate():
    rom = image()
    pcs, jumps, writes, io = coverage()
    pcs = {p for p in pcs if p < ROM_END}
    known = set(pcs)
    roots = {0, 0x66} | set(HOOKS) | {j for j in jumps if j < ROM_END}
    cache = {}
    while True:
        code, tables = discover.discover(rom, sorted(roots | known), known=known, rst28_tables=False, hl_tables=True)
        code = {pc: ins for pc, ins in code.items() if pc < ROM_END}
        missing = discover.skip_returns(rom, code, lambda pc: pc < ROM_END, cache) - set(code)
        if not missing:
            break
        roots |= missing
    hooks = check_io(code, io)
    cfg = z80x.Config(mode='signed', block=0x10000, table_entries=0x10000, iyaddr=0x7FF0, fshadow=0x7FF2,
                      iaddr=0x7FF4, io_read_redirect=IO_IN, write_hooks=[], nmi_token=TOKEN, token_sym='z80_nmi_ret',
                      rst28_tables=False, hl_tables=True, bit_s=False, inline_leaves=INLINE, inline_limit=ROM_END,
                      inline_rst=True, inline_jumps=True, **z80x.FAST)
    joins = set(roots)
    for nxt, targets in tables.values():
        joins |= set(targets)
    marks = tile_marks(code, writes | discover.uncovered_writes(code, pcs, *VIDEO))     # (docs/marp.md)
    for pc, line in hooks.items():
        marks[pc] = marks[pc] + '\n\t' + line if pc in marks else line
    em = compile_code(code, joins, cfg, set(HOOKS), emitter=SEmitter, ijmp_flags=True, flags_at=set(HOOKS),
                      tile_sites=marks)
    seen = [u for u in em.unsupported if u[0] in known]
    if seen:
        raise RuntimeError('observed instructions cannot be translated: %s' % seen)
    out = ['; generated: Scramble main Z80 -> 68000 (games/scramble/tools/gen.py)', '\tsection text,code']
    out += em.lines
    missing = sorted(p for p in em.refs if p not in code)
    for p in missing:
        out += ['Z%04X:\tmove.w #$%04X,d7' % (p, p), '\tjmp z80_badpc']
    out += ['\tsection data,data'] + dispatch_table(code, em)
    report = {'instructions': len(code), 'unsupported': em.unsupported, 'missing': ['%04X' % p for p in missing],
              'tables': {'%04X' % k: ['%04X' % t for t in v[1]] for k, v in tables.items()},
              'tile_sites': len(marks), 'ppi_sites': len(hooks), 'jumps': len(jumps), 'coverage': len(pcs),
              'discovered_only': len(set(code) - pcs)}
    return '\n'.join(out) + '\n', report, code


def dispatch_table(code, em):
    labels = {p: 'Z%04X' % p for p in code if p not in em.no_entry}
    labels[TOKEN] = 'z80_nmi_ret'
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
    print({k: v for k, v in report.items() if k not in ('unsupported', 'tables')}, len(report['unsupported']),
          'unsupported')
