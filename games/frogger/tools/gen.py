"""Frogger: the main Z80 program (12 KB, flat) translated to 68000 code, with the Z80 cycle budget.

    python gen.py   ->  build/frogger/code_main.s, translation.json, budget.json

Frogger's game runs in the foreground (a loop of its logic and a counted delay, not synchronised with the frame) while
the NMI moves the lanes each frame: how often the foreground passes in a frame is the game's timing.  So the port
takes the NMI where the board would, by the Z80's time: the cycle budget of Black Tiger's (games/blktiger/tools/
cycle_budget.py, from F030Arcade): each block's original cycles (MAME's tables, games/blktiger/tools/z80_cycles.py) are
charged to z80_cyc at the block's start, then a negative counter calls cyc_poll, where the frame ends: the picture,
the host's pacing, the sound board, and the NMI (with $B808 set) entered with the token CYC_TOKEN as its return
address (its ret comes back to cyc_poll: cyc_ret).  Taken jr cc / djnz / call cc / ret cc add their extra cycles, an
ldir or lddr 21 x BC - 5 before it.  Leaves, rst helpers and jumps are not inlined (every block start keeps its label and its
charge); the same starts and costs (budget.json) drive the reference (machine.FroggerPort).

Memory-mapped I/O: the static reads of the PPIs (IN0-IN2 at $E000 / $E002 / $E004: the runtime's input bytes; IN3 at
$D004: 0) and of the watchdog ($8800: $FF) are plain loads of the block; after each store to PPI 1 ($D000-$DFFF) the
hook fg_ppi_<reg> runs its write (machine.PPI: the sound latch, the sound control's bit 3 falling edge: a command).
The video RAM stores ($A800-$ABFF) list their cell (gx_mark_*).
"""
from pathlib import Path
import json
import os
import pickle
import sys
HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[2] / 'galaxian' / 'tools'), str(HERE.parents[2] / 'scramble' / 'tools'),
                str(HERE.parents[2] / 'blktiger' / 'tools'), str(HERE.parents[3] / 'engine')]
import z80x
import discover
from translate import compile_code
from paths import build_dir, require_coverage
from z80_cycles import cycles as z80_cycles
from machine import rom_image, CYC_TOKEN

BUILD = build_dir('frogger')
SEEDS = [int(x) for x in os.environ.get('FG_SEEDS', '').split(',') if x] or range(1, 15)
ROM_END = 0x3000
VIDEO = (0xA800, 0xAC00)
READS = {0xE000, 0xE002, 0xE004, 0xD004, 0x8800, 0x4000}     # ($4000: the boot looks for an expansion ROM: unmapped, $FF)
REPEATS = {'ldir', 'lddr', 'cpir', 'cpdr', 'inir', 'indr', 'otir', 'otdr'}
TAKEN = {'jr': 5, 'djnz': 5, 'call': 7, 'ret': 6}


def image():
    rom = rom_image()
    return rom + bytes(0x10000 - len(rom))


def coverage():
    require_coverage('frogger', ['cover%d.pkl' % s for s in SEEDS])
    pcs, jumps, writes, io = set(), set(), set(), set()
    for s in SEEDS:
        d = pickle.loads((BUILD / ('cover%d.pkl' % s)).read_bytes())
        pcs |= d['pcs']
        jumps |= d['jumps']
        writes |= d['writes']
        io |= d['io']
    return pcs, jumps, writes, io


def budget(code, joins, rom):
    """the block starts (where a charge and a poll go) and each one's cost: the base cycles of its instructions up to
    its transfer or the next start (an ldir charged apart)"""
    starts = set(joins)
    ends = {pc + ins.length for pc, ins in code.items()}
    for pc, ins in code.items():
        if ins.mn in REPEATS and ins.mn not in ('ldir', 'lddr'):
            raise RuntimeError('cycle budget: %s at %04X has no dynamic charge' % (ins.mn, pc))
        if ins.target is not None and ins.target in code and ins.flow in ('jmp', 'jcc', 'call', 'ccall', 'rst'):
            starts.add(ins.target)
        if ins.flow != 'seq':
            starts.add(pc + ins.length)
        if pc not in ends:
            starts.add(pc)
    starts &= set(code)
    cost = {}
    for s in starts:
        total, pc = 0, s
        while True:
            ins = code[pc]
            base, _ = z80_cycles(rom[pc:pc + ins.length])
            if ins.mn not in ('ldir', 'lddr'):
                total += base
            if ins.flow != 'seq':
                break
            pc += ins.length
            if pc not in code or pc in starts:
                break
        cost[s] = total
    return cost


# The counted delay $036B-$036E (`ld a,h; or l; dec hl; jr nz,$036B`, after `ld hl,($83C7)`: 256 passes, half the
# translation's time): a native.  The translation would charge 21 cycles at each pass's start (the block's cost), poll,
# and 5 more for the taken jr; when the whole loop fits in the frame's budget (26 HL + 21) it is charged at once, else
# it goes pass by pass with the same charges and polls (the frame ends at the same pass).  It leaves HL $FFFF, A 0 and
# goes on at $0370 (`ld a,($83FE); or a`: no flag is live there).
DELAY = (0x036B, 0x036C, 0x036D, 0x036E)
DELAY_NATIVE = ['.pass:', '	moveq #0,d7', '	move.w d3,d7', '	mulu #26,d7', '	add.l #21,d7', '	cmp.l z80_cyc,d7',
                '	bgt.s .part', '	sub.l d7,z80_cyc', '	move.w #$FFFF,d3', '	clr.b d0', '	bra Z0370',
                # the frame ends inside the loop: the k whole passes before it (k = (budget - 21) / 26 + 1 <= HL),
                # then the pass whose charge goes negative polls
                '.part:', '	move.l z80_cyc,d7', '	sub.l #21,d7', '	bmi.s .poll', '	divu #26,d7', '	and.l #$FFFF,d7',
                '	addq.l #1,d7', '	sub.w d7,d3', '	mulu #26,d7', '	sub.l d7,z80_cyc',
                '.poll:', '	subi.l #21,z80_cyc', '	bpl.s .ok', '	jsr cyc_poll', '.ok:', '	tst.w d3', '	beq.s .done',
                '	subq.w #1,d3', '	subq.l #5,z80_cyc', '	bra.s .pass', '.done:', '	move.w #$FFFF,d3', '	clr.b d0',
                '	bra Z0370']


def splice_delay(lines):
    """the translation of $036B-$036E replaced by DELAY_NATIVE (the labels of $036C-$036E kept, unreachable)"""
    import re
    i = next(k for k, l in enumerate(lines) if l.startswith('Z036B:'))
    j = i + 1
    while not re.match(r'^Z(?!036[C-E])[0-9A-F]{4}:', lines[j]):
        j += 1
    keep = [l.split('	')[0][:-1] for l in lines[i + 1:j] if re.match(r'^Z036[C-E]:', l)]
    return lines[:i] + ['Z036B:		; (native: the counted delay $036B-$036E)'] + DELAY_NATIVE +         [x for k in keep for x in (k + ':', '	move.w #$%s,d7' % k[1:5], '	jmp z80_badpc')] + lines[j:]


class FEmitter(z80x.Emitter):
    cost = {}

    def __init__(self, *a, tile_sites=None, **k):
        super().__init__(*a, **k)
        self.tile_sites = tile_sites or {}

    def x_in(self, ins):
        raise z80x.Unsupported('in ' + ins.text)

    def x_out(self, ins):
        raise z80x.Unsupported('out ' + ins.text)

    def _charge(self, n, keep, poll):
        out = ['\tmove sr,-(a7)'] if keep else []
        out.append('\tsubi.l #%d,z80_cyc' % n if n else '\ttst.l z80_cyc')
        if poll:
            ok = self.new_label()
            out += ['\tbpl.s %s' % ok, '\tjsr cyc_poll', '%s:' % ok]
        if keep:
            out.append('\tmove (a7)+,ccr')
        return out

    def _after_labels(self, n0, lines):
        import re
        i = n0
        while i < len(self.lines) and re.match(r'^[A-Za-z]+[0-9A-F]{4,5}(_r)?:', self.lines[i]):
            i += 1
        self.lines[i:i] = lines

    def emit_ins(self, pc, live_out_override=None, with_label=True):
        n0 = len(self.lines)
        super().emit_ins(pc, live_out_override, with_label)
        mark = self.tile_sites.get(pc)
        if mark:
            self.e(mark)                      # (the marks and hooks keep the flags)
        if with_label and pc in self.cost:
            self._after_labels(n0, self._charge(self.cost[pc], self.ccr_in.get(pc, 0), True))

    def emit_copy(self, pc, push, pop):
        n0 = len(self.lines)
        super().emit_copy(pc, push, pop)
        if pc in self.cost:
            self._after_labels(n0, self._charge(self.cost[pc], self.ccr_in.get(pc, 0), True))

    def _taken(self, extra, target):
        self.lines += self._charge(extra, self.ccr_in.get(target, 0) if target is not None else 0, False)

    def x_jr(self, ins):
        if ins.ops[0][0] == 'addr':
            return super().x_jr(ins)
        cc, tgt = ins.ops[0][1], ins.ops[1][1]
        skip = self.new_label()
        self.branch(cc, skip, inv=True)
        self._taken(5, tgt)
        self.jmp_to(tgt)
        self.lines.append(skip + ':')

    def x_djnz(self, ins):
        tgt = ins.ops[0][1]
        skip = self.new_label()
        self.e('subq.b #1,d1')
        self.e('beq %s' % skip)
        self._taken(5, tgt)
        self.jmp_to(tgt)
        self.lines.append(skip + ':')

    def x_call(self, ins):
        ops = ins.ops
        if ops[0][0] == 'addr':
            return super().x_call(ins)
        cc, tgt, nxt = ops[0][1], ops[1][1], ins.pc + ins.length
        skip = self.new_label()
        self.branch(cc, skip, inv=True)
        self._taken(7, tgt)
        self.push_ret(nxt)
        self.jmp_to(tgt)
        self.lines.append(skip + ':')

    def x_ret(self, ins):
        if not ins.ops:
            return super().x_ret(ins)
        skip = self.new_label()
        self.branch(ins.ops[0][1], skip, inv=True)
        self._taken(6, None)
        self.dispatch_ret(ins.pc)
        self.lines.append(skip + ':')

    def x_ldir(self, ins, repeat=None):
        keep = self.ccr_in.get(ins.pc, 0)
        lines = ['\tmove sr,-(a7)'] if keep else []
        lines += ['\tmoveq #0,d7', '\tmove.w d1,d7', '\tror.w #8,d7',
                  '\tsubq.l #1,d7', '\tand.l #$ffff,d7', '\taddq.l #1,d7',
                  '\tmove.l d7,d5', '\tlsl.l #2,d5', '\tadd.l d5,d7',
                  '\tlsl.l #2,d5', '\tadd.l d5,d7', '\tsubq.l #5,d7', '\tsub.l d7,z80_cyc']
        if keep:
            lines.append('\tmove (a7)+,ccr')
        self.lines += lines
        (repeat or super().x_ldir)(ins)

    def x_lddr(self, ins):
        self.x_ldir(ins, super().x_lddr)


def store_line(ins, routine, pc):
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
    for pc in sorted({pc for pc, a in writes if VIDEO[0] <= a < VIDEO[1] + 0x400}):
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
        elif dst[0] == 'ind' and dst[1] in ('hl', 'de', 'bc', 'ix', 'iy'):
            if dst[1] in ('ix', 'iy'):
                out[pc] = 'pea %d.w\n\tbsr gx_mark_%s\n\taddq.l #4,a7' % (dst[2], dst[1])
            else:
                out[pc] = 'bsr gx_mark_%s' % dst[1]
        else:
            raise RuntimeError('video RAM write by %04X %s (form)' % (pc, ins.text))
    return out


def check_io(code, io, writes):
    hooks = {}
    for pc, a, rw in sorted(io):
        ins = code.get(pc)
        if ins is None:
            continue
        if rw == 'r':
            if a not in READS:
                raise RuntimeError('read of %04X by %04X %s' % (a, pc, ins.text))
        elif 0xD000 <= a < 0xE000:
            hooks[pc] = store_line(ins, 'fg_ppi', pc)
        elif a < 0x8000 or 0xAC00 <= a < 0xB000 or 0xB100 <= a < 0xB800 or 0xC000 <= a < 0xD000 or a >= 0xF000:
            raise RuntimeError('store to %04X by %04X %s' % (a, pc, ins.text))
        elif 0xE000 <= a < 0xF000 and a != 0xE006:
            raise RuntimeError('PPI 0 store to %04X by %04X %s' % (a, pc, ins.text))
    for pc, a in writes:
        if 0xAC00 <= a < 0xB000:
            raise RuntimeError('video RAM mirror store %04X by %04X' % (a, pc))
    return hooks


#: video RAM stores no coverage seed reaches, (pc, an address it writes): the 2x2 block at DE ($0A05: the frog homes'
#: tiles, $A924 / $A864 / ..., $AB64 and $A9E4 in the MARP recording, docs/marp.md)
STATIC_WRITES = {(0x0A06, 0xA924), (0x0A09, 0xA925), (0x0A0F, 0xA944), (0x0A12, 0xA945)}


def generate():
    rom = image()
    pcs, jumps, writes, io = coverage()
    writes = writes | STATIC_WRITES
    pcs = {p for p in pcs if p < ROM_END}
    known = set(pcs)
    roots = {0, 0x66} | {j for j in jumps if j < ROM_END}
    cache = {}
    while True:
        code, tables = discover.discover(rom, sorted(roots | known), known=known, rst28_tables=False, hl_tables=True)
        code = {pc: ins for pc, ins in code.items() if pc < ROM_END}
        missing = discover.skip_returns(rom, code, lambda pc: pc < ROM_END, cache) - set(code)
        if not missing:
            break
        roots |= missing
    hooks = check_io(code, io, writes)
    cfg = z80x.Config(mode='signed', block=0x10000, table_entries=0x10000, iyaddr=0x7FF0, fshadow=0x7FF2,
                      iaddr=0x7FF4, io_read_redirect={}, write_hooks=[], nmi_token=CYC_TOKEN, token_sym='cyc_ret',
                      rst28_tables=False, hl_tables=True, bit_s=False, inline_leaves=0, inline_limit=ROM_END,
                      inline_rst=False, inline_jumps=False, **z80x.FAST)
    joins = set(roots)
    for nxt, targets in tables.values():
        joins |= set(targets)
    marks = tile_marks(code, writes | discover.uncovered_writes(code, pcs, VIDEO[0], VIDEO[1] + 0x400))   # (docs/marp.md)
    for pc, line in hooks.items():
        marks[pc] = marks[pc] + '\n\t' + line if pc in marks else line
    FEmitter.cost = budget(code, joins, rom)
    em = compile_code(code, joins, cfg, set(), emitter=FEmitter, ijmp_flags=True, flags_at=set(), tile_sites=marks)
    seen = [u for u in em.unsupported if u[0] in known]
    if seen:
        raise RuntimeError('observed instructions cannot be translated: %s' % seen)
    out = ['; generated: Frogger main Z80 -> 68000 with the cycle budget (games/frogger/tools/gen.py)',
           '\tsection text,code']
    out += splice_delay(em.lines)
    missing = sorted(p for p in em.refs if p not in code)
    for p in missing:
        out += ['Z%04X:\tmove.w #$%04X,d7' % (p, p), '\tjmp z80_badpc']
    out += ['\tsection data,data'] + dispatch_table(code, em)
    report = {'instructions': len(code), 'unsupported': em.unsupported, 'missing': ['%04X' % p for p in missing],
              'tables': {'%04X' % k: ['%04X' % t for t in v[1]] for k, v in tables.items()},
              'tile_sites': len(marks), 'ppi_sites': len(hooks), 'jumps': len(jumps), 'coverage': len(pcs),
              'block_starts': len(FEmitter.cost), 'discovered_only': len(set(code) - pcs)}
    return '\n'.join(out) + '\n', report, code


def dispatch_table(code, em):
    labels = {p: 'Z%04X' % p for p in code if p not in em.no_entry}
    labels[CYC_TOKEN] = 'cyc_ret'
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


def write_all():
    text, report, _ = generate()
    (BUILD / 'code_main.s').write_text(text)
    (BUILD / 'translation.json').write_text(json.dumps(report, indent=1) + '\n')
    (BUILD / 'budget.json').write_text(json.dumps({'%04X' % k: v for k, v in sorted(FEmitter.cost.items())}) + '\n')
    return report


if __name__ == '__main__':
    report = write_all()
    print({k: v for k, v in report.items() if k not in ('unsupported', 'tables')}, len(report['unsupported']),
          'unsupported')
