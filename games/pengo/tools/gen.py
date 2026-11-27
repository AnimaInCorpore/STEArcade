"""Pengo: the Z80 program (32 KB, flat) translated to 68000 code, with the Z80's time.

    python gen.py   ->  build/pengo/code_main.s, translation.json, budget.json

Pengo's play runs free: its loops are paced by delay loops (`ld b,$00 / djnz $`), not by the frame interrupt, which
comes between any two instructions (the IM 1 handler at $0038).  So the translation keeps the Z80's time (Black Tiger's
cycle budget, games/blktiger/tools/cycle_budget.py, MAME's cycle tables z80_cycles.py): every block of straight code
charges its original cycles before it runs and calls the runtime (cyc_poll, src/pengo.s) when the count went negative;
there an arcade frame ends (the picture, the wait for the STE's frame) and the interrupt is taken, mid-task, as on the
board.  The budget is cyc_base (a long in memory) + the signed upper word of d4 (IX is d4's low word; no translated code
writes d4 as a long): a block charges `subi.l #n<<16,d4` (16 cycles; a long in memory cost 28-36), cyc_poll moves what
does not fit a word between the two.  The extras of taken branches (jr cc, djnz, call cc, ret cc) are charged where
they happen, ldir's 21 * BC - 5 and cpir's 21 * n - 5 through cyc_long.  Two forms are faster than the Z80 here, with
the same budget:
* `djnz $` (a delay loop on itself): its 13 * B - 5 cycles at once, B = 0 (the interrupt comes after the loop, not
  inside it: the loop changes nothing the handler reads);
* the frame waits (`ld a,(nn) / and a / jr nz` on itself while the IRQ counts the byte down: $28D4, $28DE, $09CB, found
  by waits()): cyc_wait spends the budget to where the loop's next charge goes negative (exactly the loop's
  arithmetic), the frame ends there.
The block starts and their costs go to budget.json: machine.PengoPort (the lock-step reference) charges the same.

Roots: reset, the IRQ handler $0038, and the coverage (build/pengo/cover<seed>.pkl, ref/cover.py).  The handler restarts
the foreground at $0490 (a credit), $1003 and $01C7 (the service mode) with SP set anew and `reti`: hooks there reset
the 68000 stack (the handler was entered from cyc_poll).
Memory-mapped I/O: the reads of DSW1 $9000, DSW0 $9040, IN1 $9080 and IN0 $90C0 read IO_IN's bytes (the runtime keeps the
inputs there); stores to $9000-$90FF are plain stores (the runtime reads the WSG registers $9000-$901F, the sprite
coordinates $9020-$902F and the latch $9040-$9047).  The stores to the video and colour RAM ($8000-$87FF) list the cell
they hit (cell_dirty, cell_list) through pm_mark_* routines that keep the flags (Pac-Man's writer marks).
"""
from pathlib import Path
import json
import os
import pickle
import re
import sys
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / 'engine')]
import z80x
import discover
from translate import compile_code
from paths import build_dir, require_coverage
from machine import load, PROGRAM, table_cycles as z80_cycles, IRQ_IM1   # (Black Tiger's z80_cycles.py: MAME's tables)

BUILD = build_dir('pengo')
SEEDS = [int(x) for x in os.environ.get('PG_SEEDS', '').split(',') if x] or range(1, 15)
ROM_END = 0x8000
IRQ = 0x0038
RESTARTS = (0x0490, 0x1003, 0x01C7)         # the handler's `ld sp,$8FF0 / push <pc> / reti` targets
HOOKS = list(RESTARTS)
WAIT_ITER = 29                              # a frame wait's pass: ld a,(nn) 13 + and a 4 + jr nz taken 12
RAM_CODE = {0x8C24}                         # `CB op / ret` the program builds at $8C24 (op set at $30DF): pengo.s Z8C24
ROM_STORES = {0x051F, 0x13EB, 0x140A, 0x1429, 0x1448}   # checksums stored to $7FF0-$7FFF (the boot, the ROM test):
                                                         # ROM, ignored by the board
IO_IN = {0x9000: 0x9100, 0x9040: 0x9101, 0x9080: 0x9102, 0x90C0: 0x9103}
IADDR = 0x9104
REPEATS = {'ldir', 'lddr', 'cpir', 'cpdr', 'inir', 'indr', 'otir', 'otdr'}
# calls of leaf functions of up to this many instructions are emitted in place, rst helpers and inner jumps too
INLINE = int(os.environ.get('PG_INLINE', '16'))


def waits(code):
    """the frame waits: pc -> the RAM byte of `ld a,(nn) / and a / jr nz,pc` (only the IRQ changes it while it spins)"""
    out = {}
    for pc, ins in code.items():
        if ins.mn == 'ld' and ins.ops == [('r8', 'a'), ('ind16', ins.ops[1][1])] and ins.ops[1][1] >= 0x8000:
            a2 = code.get(pc + 3)
            j = code.get(pc + 4)
            if a2 is not None and a2.text == 'and a,a' and j is not None and j.mn == 'jr' and \
                    j.ops[0] == ('cc', 'nz') and j.target == pc:
                out[pc] = ins.ops[1][1]
    return out


def image():
    rom = b''.join(load(n) for n in PROGRAM)
    return rom + bytes(0x10000 - len(rom))


def coverage():
    require_coverage('pengo', ['cover%d.pkl' % s for s in SEEDS])
    pcs, jumps, writes, io, outs, halts = set(), set(), set(), set(), set(), set()
    for s in SEEDS:
        d = pickle.loads((BUILD / ('cover%d.pkl' % s)).read_bytes())
        pcs |= d['pcs']
        jumps |= d['jumps']
        writes |= d['writes']
        io |= d['io']
        outs |= d['outs']
        halts |= d['halts']
    return pcs, jumps, writes, io, outs, halts


def block_starts(code, joins, hooks):
    """the pcs where a block of straight code starts (Black Tiger's cycle budget): entries, jump / call / rst targets,
    the instruction after every transfer, code without a fall-through predecessor"""
    ends = {pc + ins.length for pc, ins in code.items()}
    s = set(joins) | set(hooks)
    for pc, ins in code.items():
        if ins.target is not None and ins.target in code and ins.flow in ('jmp', 'jcc', 'call', 'ccall', 'rst'):
            s.add(ins.target)
        if ins.flow != 'seq':
            s.add(pc + ins.length)
        if pc not in ends:
            s.add(pc)
    return {p for p in s if p in code}


def block_cost(code, rom, starts, start):
    """the base cycles of the instructions from start to the block's transfer or the next start (ldir: charged when it
    runs)"""
    total, pc = 0, start
    while True:
        ins = code[pc]
        base, _ = z80_cycles(rom[pc:pc + ins.length])
        if ins.mn not in ('ldir', 'cpir'):
            total += base
        if ins.flow != 'seq':
            return total
        pc += ins.length
        if pc not in code or pc in starts:
            return total


class PEmitter(z80x.Emitter):
    """the Z80 cycle budget (see the module docs), the writer marks, the I/O forms"""

    def __init__(self, *a, tile_sites=None, rom=None, **k):
        super().__init__(*a, **k)
        self.tile_sites = tile_sites or {}
        self.rom = rom
        self.waits = waits(self.code)

    # ---- the budget ---------------------------------------------------------------------------------
    def starts(self):
        s = self.__dict__.get('_cyc_starts')
        if s is None:
            for pc, ins in self.code.items():
                if ins.mn in REPEATS and ins.mn not in ('ldir', 'cpir'):
                    raise RuntimeError('cycle budget: %s at %04X has no dynamic charge' % (ins.mn, pc))
            s = self._cyc_starts = block_starts(self.code, self.joins, self.hooks)
        return s

    def cost(self, start):
        return block_cost(self.code, self.rom, self.starts(), start)

    def charge(self, n, keep_ccr, poll):
        """n cycles off the count in d4's upper word (the low word, IX, is not touched)"""
        assert 0 <= n < 0x8000
        out = ['\tmove sr,-(a7)'] if keep_ccr else []
        if n:
            out.append('\tsubi.l #$%X,d4' % (n << 16))
        else:
            out.append('\ttst.l d4')
        if poll:
            ok = self.new_label()
            out += ['\tbpl.s %s' % ok, '\tjsr cyc_poll', '%s:' % ok]
        if keep_ccr:
            out.append('\tmove (a7)+,ccr')
        return out

    def after_labels(self, n0, lines):
        i = n0
        while i < len(self.lines) and re.match(r'^(Z[0-9A-F]{4}(_r)?|Lx\d+):', self.lines[i]):
            i += 1
        self.lines[i:i] = lines

    def emit_ins(self, pc, live_out_override=None, with_label=True):
        n0 = len(self.lines)
        super().emit_ins(pc, live_out_override, with_label)
        if self.transfer is None and pc in self.starts():      # (the final emission; inline copies too)
            lines = self.charge(self.cost(pc), self.ccr_in.get(pc, 0), True)
            if pc in self.waits:
                lines += self.wait_skip(pc)
            self.after_labels(n0, lines)
        mark = self.tile_sites.get(pc)
        if mark:
            self.e(mark)                      # (the marks keep the flags)

    def emit_copy(self, pc, push, pop):
        n0 = len(self.lines)
        super().emit_copy(pc, push, pop)
        if self.transfer is None and pc in self.starts():
            self.after_labels(n0, self.charge(self.cost(pc), self.ccr_in.get(pc, 0), True))

    def wait_skip(self, pc):
        """a frame wait whose byte is not 0: cyc_wait spends the budget to where the loop's charge at pc goes
        negative (c % 29 - 29 from c >= 0) and ends the frame there; then the loop's code as usual (it reads the byte
        again).  The flags are not live here (and a sets them)."""
        skip = self.new_label()
        return ['\ttst.b %s' % self.mem(self.waits[pc]), '\tbeq.s %s' % skip, '\tjsr cyc_wait', '%s:' % skip]

    def taken(self, extra, target):
        self.lines += self.charge(extra, self.ccr_in.get(target, 0) if target is not None else 0, False)

    def x_jr(self, ins):
        if ins.ops[0][0] == 'addr':
            return super().x_jr(ins)
        cc, tgt = ins.ops[0][1], ins.ops[1][1]
        skip = self.new_label()
        self.branch(cc, skip, inv=True)
        self.taken(5, tgt)
        self.jmp_to(tgt)
        self.lines.append(skip + ':')

    def x_djnz(self, ins):
        tgt = ins.ops[0][1]
        if tgt == ins.pc:
            # a delay loop on itself: 13 * B - 5 cycles (8 of them charged at its block start), B = 0
            keep = self.ccr_in.get(ins.pc + ins.length, 0)
            if keep:
                self.e('move sr,-(a7)')
            self.e('moveq #0,d7')
            self.e('move.b d1,d7')            # (B: d1's low byte)
            self.e('subq.b #1,d7')            # (B - 1; 0 -> 255)
            self.e('mulu #13,d7')
            self.e('swap d7')                 # (<< 16: at most 3315)
            self.e('sub.l d7,d4')
            self.e('sf d1')
            if keep:
                self.e('move (a7)+,ccr')
            return
        skip = self.new_label()
        self.e('subq.b #1,d1')
        self.e('beq %s' % skip)
        self.taken(5, tgt)
        self.jmp_to(tgt)
        self.lines.append(skip + ':')

    def x_call(self, ins):
        ops = ins.ops
        if ops[0][0] == 'addr':
            return super().x_call(ins)
        cc, tgt, nxt = ops[0][1], ops[1][1], ins.pc + ins.length
        body = self.inline_body(tgt) if self.transfer is None else None
        skip = self.new_label()
        self.branch(cc, skip, inv=True)
        self.taken(7, tgt)
        if body:
            self.emit_inline(body, nxt)
        else:
            self.push_ret(nxt)
            self.jmp_to(tgt)
        self.lines.append(skip + ':')

    def x_ret(self, ins):
        if not ins.ops:
            return super().x_ret(ins)
        skip = self.new_label()
        self.branch(ins.ops[0][1], skip, inv=True)
        self.taken(6, None)                   # (the dispatch after it sets the CCR anew)
        self.dispatch_ret(ins.pc)
        self.lines.append(skip + ':')

    def x_ldir(self, ins):
        keep = self.ccr_in.get(ins.pc, 0)
        lines = ['\tmove sr,-(a7)'] if keep else []
        lines += ['\tmoveq #0,d7', '\tmove.w d1,d7', '\tror.w #8,d7',      # BC (d1 holds it byte-swapped)
                  '\tsubq.l #1,d7', '\tand.l #$ffff,d7', '\taddq.l #1,d7',  # 0 = 65536
                  '\tmove.l d7,d5', '\tlsl.l #2,d5', '\tadd.l d5,d7',       # 21 * BC: n + 4n + 16n
                  '\tlsl.l #2,d5', '\tadd.l d5,d7', '\tsubq.l #5,d7', '\tjsr cyc_long']
        if keep:
            lines.append('\tmove (a7)+,ccr')
        self.lines += lines
        super().x_ldir(ins)

    def x_cpir(self, ins):
        """21 * n - 5 for the n passes it made (BC before minus after; 0 = 65536), charged after it; the flags kept"""
        keep = self.ccr_in.get(ins.pc, 0)
        if keep:
            self.e('move sr,-(a7)')
        self.e('move.w d1,cyc_bc')
        if keep:
            self.e('move (a7)+,ccr')
        super().x_cpir(ins)
        nz = self.new_label()
        self.lines += ['\tmove sr,-(a7)', '\tmove.w cyc_bc,d7', '\tror.w #8,d7', '\tmove.w d1,d5', '\tror.w #8,d5',
                       '\tsub.w d5,d7', '\tand.l #$ffff,d7', '\tbne.s %s' % nz, '\tmove.l #$10000,d7', nz + ':',
                       '\tmove.l d7,d5', '\tlsl.l #2,d5', '\tadd.l d5,d7', '\tlsl.l #2,d5', '\tadd.l d5,d7',
                       '\tsubq.l #5,d7', '\tjsr cyc_long', '\tmove (a7)+,ccr']

    def emit_inline(self, body, nxt):
        """z80x's, with the charge of a block that is only the leaf's `ret` (a jump target inside the body): the base
        emits no code for the ret"""
        cur, lo = self.cur, self.lo
        targets = {self.code[p].target for p in body if self.code[p].flow in ('jmp', 'jcc')}
        self._imap = {p: self.new_label() for p in body if p in targets}
        self.e('; (inline)')
        for pc in body:
            if pc in self._imap:
                self.lines.append(self._imap[pc] + ':')
            ins = self.code[pc]
            if ins.mn == 'ret':
                if ins.ops:
                    raise RuntimeError('inline: conditional ret at %04X' % pc)
                if pc in self.starts():
                    self.lines += self.charge(self.cost(pc), self.ccr_in.get(pc, 0), True)
                continue
            self.emit_ins(pc, with_label=False)
        self._imap = None
        self.jmp_to(nxt)
        self.cur, self.lo = cur, lo

    def inline_body(self, t):
        """no leaf with a conditional ret in place: its taken extra would not be charged"""
        body = super().inline_body(t)
        if body and any(self.code[p].flow == 'cret' for p in body):
            self.__dict__['_inline'][t] = None
            return None
        return body

    def x_ei(self, ins):
        self.e('jsr cyc_ei')                  # (IFF1 on; an interrupt pending since a frame end is taken at the next block)

    def x_di(self, ins):
        self.e('clr.b pm_iff')

    def x_ex(self, ins):
        if ins.ops == [('ind', 'sp', 0), ('r16', 'iy')] or ins.ops == [('ind', 'sp'), ('r16', 'iy')]:
            self.e('move.w (a5),d7')          # (the service mode's RAM test keeps its return address in IY)
            self.e('ror.w #8,d7')
            self.e('move.w a2,d5')
            self.e('ror.w #8,d5')
            self.e('move.w d5,(a5)')
            self.e('movea.w d7,a2')
            return
        super().x_ex(ins)

    # ---- the board --------------------------------------------------------------------------------
    def x_ld(self, ins):
        if ins.pc in ROM_STORES:
            self.e('; (a store to the ROM: nothing on the board)')
            return
        super().x_ld(ins)

    def x_in(self, ins):
        raise z80x.Unsupported('in ' + ins.text)

    def x_out(self, ins):
        raise z80x.Unsupported('out ' + ins.text)

    def x_halt(self, ins):
        raise z80x.Unsupported('halt')


def tile_marks(code, writes):
    """pc -> the line that marks the video / colour RAM cell its store hit (a routine per address register; static
    stores mark their cell directly; block moves mark every cell).  Pac-Man's (games/pacman/tools/gen.py)."""
    out = {}
    for pc in sorted({pc for pc, a in writes if 0x8000 <= a < 0x8800}):
        ins = code.get(pc)
        if ins is None:
            continue
        if ins.mn in ('ldir', 'lddr', 'ldi', 'ldd'):
            out[pc] = 'bsr pm_mark_all'
            continue
        dst = (ins.ops[-1] if ins.mn in ('set', 'res') else ins.ops[0]) if ins.ops else None
        if ins.mn in ('push', 'call', 'rst') or dst is None:
            raise RuntimeError('video RAM write by %04X %s' % (pc, ins.text))
        if dst[0] == 'ind16':
            out[pc] = 'pea %d.w\n\tbsr pm_mark_n\n\taddq.l #4,a7' % (dst[1] & 0x3ff)
            if ins.mn == 'ld' and ins.ops[1][0] == 'r16':          # (ld (nn),rr: two bytes)
                out[pc] += '\n\tpea %d.w\n\tbsr pm_mark_n\n\taddq.l #4,a7' % ((dst[1] + 1) & 0x3ff)
        elif dst[0] == 'ind' and dst[1] in ('hl', 'de', 'bc', 'ix', 'iy') and ins.mn in (
                'ld', 'inc', 'dec', 'set', 'res', 'rlc', 'rrc', 'rl', 'rr', 'sla', 'sra', 'srl', 'sll', 'rld', 'rrd'):
            if dst[1] in ('ix', 'iy'):
                out[pc] = 'pea %d.w\n\tbsr pm_mark_%s\n\taddq.l #4,a7' % (dst[2], dst[1])
            else:
                out[pc] = 'bsr pm_mark_%s' % dst[1]
        else:
            raise RuntimeError('video RAM write by %04X %s (form)' % (pc, ins.text))
    return out


def check_io(code, io, outs, halts):
    """the accesses the translation handles: static reads of the input ports, stores to $9000-$90FF only, no out, no
    halt"""
    for pc, a, rw in sorted(io):
        ins = code.get(pc)
        if ins is None:
            continue
        if rw == 'r':
            if not (ins.mn == 'ld' and ins.ops[1] == ('ind16', a) and a in IO_IN):
                raise RuntimeError('I/O read of %04X by %04X %s' % (a, pc, ins.text))
        elif not 0x9000 <= a < 0x9100 and pc not in ROM_STORES:
            raise RuntimeError('store to %04X by %04X %s' % (a, pc, ins.text))
    if outs:
        raise RuntimeError('out: %s' % sorted(outs)[:8])
    if halts:
        raise RuntimeError('halts at %s' % sorted(halts))


def generate():
    rom = image()
    pcs, jumps, writes, io, outs, halts = coverage()
    pcs = {p for p in pcs if p < ROM_END}
    known = set(pcs)
    roots = {0, IRQ} | set(HOOKS) | {j for j in jumps if j < ROM_END}
    cache = {}
    while True:
        code, tables = discover.discover(rom, sorted(roots | known), known=known, rst28_tables=False, hl_tables=True)
        code = {pc: ins for pc, ins in code.items() if pc < ROM_END}
        missing = discover.skip_returns(rom, code, lambda pc: pc < ROM_END, cache) - set(code)
        if not missing:
            break
        roots |= missing
    check_io(code, io, outs, halts)
    cfg = z80x.Config(mode='signed', block=0x10000, table_entries=0x10000, iyaddr=0x9106, fshadow=0x9108,
                      io_read_redirect=IO_IN, write_hooks=[], nmi_token=None, token_sym='z80_badpc',
                      rst28_tables=False, hl_tables=True, bit_s=False, iff_sym='pm_iff', iaddr=IADDR,
                      inline_leaves=INLINE, inline_limit=ROM_END, inline_rst=True, inline_jumps=True, **z80x.FAST)
    joins = set(roots)
    for nxt, targets in tables.values():
        joins |= set(targets)
    marks = tile_marks(code, writes)
    em = compile_code(code, joins, cfg, set(HOOKS), emitter=PEmitter, ijmp_flags=True, flags_at=set(HOOKS),
                      tile_sites=marks, rom=rom)
    seen = [u for u in em.unsupported if u[0] in known]
    if seen:
        raise RuntimeError('observed instructions cannot be translated: %s' % seen)
    out = ['; generated: Pengo Z80 -> 68000 (games/pengo/tools/gen.py)', '\tsection text,code']
    out += em.lines
    missing = sorted(p for p in em.refs if p not in code and p not in RAM_CODE)
    for p in missing:
        out += ['Z%04X:\tmove.w #$%04X,d7' % (p, p), '\tjmp z80_badpc']
    out += ['\tsection data,data'] + dispatch_table(code, em)
    starts = em.starts()
    budget = {'starts': {'%04X' % p: em.cost(p) for p in sorted(starts)},
              'djnz_self': ['%04X' % p for p, i in sorted(code.items()) if i.mn == 'djnz' and i.target == p],
              'irq_ack': IRQ_IM1,
              # the calls emitted in place (inline leaves): their return address is never written (a dead stack word)
              'inline_calls': ['%04X' % p for p, i in sorted(code.items())
                               if (i.flow in ('call', 'ccall') or i.flow == 'rst' and cfg.inline_rst)
                               and i.target in code and em.inline_body(i.target)]}
    report = {'instructions': len(code), 'unsupported': em.unsupported, 'missing': ['%04X' % p for p in missing],
              'tables': {'%04X' % k: ['%04X' % t for t in v[1]] for k, v in tables.items()},
              'tile_sites': len(marks), 'jumps': len(jumps), 'coverage': len(pcs), 'blocks': len(starts),
              'discovered_only': len(set(code) - pcs), 'io': sorted(io)}
    return '\n'.join(out) + '\n', report, code, budget


def dispatch_table(code, em):
    """a long per Z80 address in byte-swapped order (the word a ret reads from the Z80 stack): the translated label,
    else z80_badpc (Time Pilot's layout); the cycle budget's token returns to cyc_poll"""
    labels = {p: 'Z%04X' % p for p in code if p not in em.no_entry}
    rows, run = ['\tcnop 0,4', 'z80_dispatch_sw:'], 0
    for swapped in range(65536):
        pc = ((swapped & 255) << 8) | (swapped >> 8)
        label = labels.get(pc)
        if pc == 0xFFFF:
            label = 'cyc_ret'                 # (CYC_TOKEN: the interrupt handler's return into cyc_poll)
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


def write(text, report, budget):
    (BUILD / 'code_main.s').write_text(text)
    (BUILD / 'translation.json').write_text(json.dumps(report, indent=1) + '\n')
    (BUILD / 'budget.json').write_text(json.dumps(budget) + '\n')


if __name__ == '__main__':
    text, report, _, budget = generate()
    write(text, report, budget)
    print({k: v for k, v in report.items() if k not in ('unsupported', 'tables', 'io')}, len(report['unsupported']),
          'unsupported')
