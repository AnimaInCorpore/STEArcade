"""Bank-aware whole-program 1943 Z80 -> 68000 translation."""
from pathlib import Path
import sys
import pickle
import re
import json
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / 'engine')]
import os
import z80x, z80dis, discover
from z80x import Emitter, compute_liveness, Unsupported, hx, swap16
from translate import compile_code

from paths import build_dir, require_coverage

WIN_LO, WIN_HI, VBASE = 0x8000, 0xc000, 0x10000
IDLE = 0x00d4
BUILD = build_dir('1943')
# calls of leaf functions of up to this many instructions in the fixed ROM (0000-7FFF) are emitted in place
# (z80x Config.inline_leaves, as Commando)
INLINE = 32
# hand-written 68000 routines for Z80 code from these addresses on (src/1943.s)
NATIVES = {0x00B6: 'nat_scan'}    # the task kernel's scan for a ready task (00B6-00D4)


def virt(pc, bank):
    return VBASE + bank*0x4000 + pc-WIN_LO


def real(pc):
    return WIN_LO + ((pc-VBASE) & 0x3fff) if pc >= VBASE else pc


def image():
    rom = (BUILD / 'maincpu.rom').read_bytes()
    return rom[:0x8000] + bytes([0x76])*0x8000 + rom[0x10000:]


def decode(rom, pc):
    ins = z80dis.decode(rom, pc)
    if pc < VBASE:
        return ins
    base = (pc-VBASE)//0x4000
    def fix(o):
        if o[0] != 'addr':
            return o
        if ins.mn in ('jr','djnz'):
            # Relative targets wrap at the Z80's 64 KB boundary, not the virtual bank boundary.
            delta = ((o[1] - ((pc+ins.length) & 0xffff) + 0x8000) & 0xffff) - 0x8000
            target = (real(pc)+ins.length+delta) & 0xffff
        else:
            target = o[1]
        return ('addr', virt(target, base) if WIN_LO <= target < WIN_HI else target)
    ops = [fix(o) for o in ins.ops]
    target = next((o[1] for o in ops if o[0]=='addr'), ins.target)
    return ins._replace(ops=ops, target=target)


class GameEmitter(Emitter):
    """The main CPU: banked window, stubs, window reads.

    The translator keeps A' BC' DE' HL' in a3 a0 a1 a2, so no address register is free for the
    window: accesses to it use the marker register `aW` in the lines of an instruction, and
    emit_ins turns that into  pea (a0) / move.l g_winbase,a0 ... move.l (sp)+,a0  around the
    instruction (flag neutral: pea and movea leave the CCR alone).  g_winbase = the current
    bank's copy + $8000 (the Z80 address - $10000 is the offset)."""

    def __init__(self, *a, window_sites=(), text_writers=(), **k):
        super().__init__(*a, **k)
        self.window_sites = set(window_sites)
        self.text_writers = set(text_writers)
        self.stubs = set()

    def x_ld_i_a(self, ins):                  # the interrupt vector page (the program checks it)
        self.e("move.b d0,g_ireg")

    def x_ld_a_i(self, ins):
        self.e("move.b g_ireg,d0")
        self.e("tst.b d0")
        self.flags(z80x.S | z80x.Z, const_clear=z80x.H | z80x.N)

    def label_of(self, pc):
        if WIN_LO <= pc < WIN_HI:             # a window address from fixed code: the bank decides
            self.stubs.add(pc)
            return "BK%04X" % pc
        return super().label_of(pc)

    def ret_value(self, pc):                  # (a call pushes the real address)
        return real(pc)

    def direct_ok(self, rp):                  # (a return point in the window: which bank it is in, the ret cannot tell)
        return rp in self.code and real(rp) == rp

    def mem(self, addr, off=0, io_read=False):
        a = (addr + off) & 0xFFFF
        if WIN_LO <= a < WIN_HI:
            return "%d(aW)" % (a - 0x10000)
        return super().mem(addr, off, io_read)

    win_src = None

    def ind(self, reg, disp=0):
        if self.win_src == reg:              # a block instruction reading the window
            return "%d(aW,%s.w)" % (disp, reg) if disp else "(aW,%s.w)" % reg
        return super().ind(reg, disp)

    def win_check(self, reg):
        """lines: aW = the window's base if the address in reg is in 8000-BFFF, else a6"""
        l = self.new_label()
        # (as a signed word, 8000-BFFF is exactly the range below C000)
        return ["lea (a6),aW", "cmp.w #$C000,%s" % reg, "bge.s %s" % l, "move.l g_winbase,aW", l + ":"]

    def block_win(self, fn, ins):
        """a block instruction at a site that read the window: aW = the base of the source (hl)"""
        if ins.pc in self.window_sites:
            for line in self.win_check("d3"):
                self.lines.append(line) if line.endswith(":") else self.e(line)
            self.win_src = "d3"
        try:
            fn(ins)
        finally:
            self.win_src = None

    def x_ldir(self, ins): self.block_win(super().x_ldir, ins)     # (z80x: on address registers, by longs where it can)
    def x_ldi(self, ins): self.block_win(super().x_ldi, ins)
    def x_ldd(self, ins): self.block_win(super().x_ldd, ins)
    def x_lddr(self, ins): self.block_win(super().x_lddr, ins)
    def x_cpi(self, ins): self.block_win(super().x_cpi, ins)
    def x_cpir(self, ins): self.block_win(super().x_cpir, ins)

    def read8(self, op, io_read=True):
        pre, ea = Emitter.read8(self, op, io_read)
        if op[0] == 'ind' and self.cur is not None and self.cur.pc in self.window_sites:
            match = re.fullmatch(r'(-?\d+)?\(a6,(d\d|a2)\.w\)', ea)
            if match:
                reg = match[2]
                if reg == 'a2':                 # (iy+d), IY in a2: checked in d5 as Gun.Smoke does (1942's MARP
                    pre += ['move.w a2,d5']     # cut found the same gap: docs/marp.md)
                    reg = 'd5'
                pre += self.win_check(reg)
                ea = f'{match[1] or ""}(aW,{match[2]}.w)'
        return pre, ea

    def emit_ins(self, pc, live_out_override=None, with_label=True):
        n0 = len(self.lines)
        super().emit_ins(pc, live_out_override, with_label)
        self.window_wrap(n0)                  # (z80x: a0 = the window, saved only where it holds BC')
        if pc in self.text_writers:
            self.text_mark(self.code[pc])

    def text_mark(self, ins):
        """after a store to the character RAM (D000-D7FF): its block of 32 bytes marked in chr_blocks (0-31 the codes,
        32-63 the attributes; the renderer compares only those), the CCR kept (the flag analysis may keep flags in it)"""
        if ins.mn in discover.BLOCK_MOVES:     # (a block move, docs/marp-text-writers.json: every block)
            for b in range(64):
                self.e('st chr_blocks+%d' % b)
            return
        if ins.mn not in discover.STORE_MNS:
            raise Unsupported('character RAM writer %s' % ins.mn)
        dst = ins.ops[-1] if ins.mn in ('set', 'res') else ins.ops[0]
        if dst[0] == 'ind16':
            self.e('st chr_blocks+%d' % (((dst[1] - 0xd000) >> 5) & 63))   # (Scc leaves the CCR alone)
            return
        if dst[0] != 'ind' or dst[1] not in ('hl', 'ix', 'iy', 'de', 'bc'):
            raise Unsupported('character RAM writer %r' % (dst,))
        assert 'a0' in self.free_aregs()
        self.e('move sr,d5')
        self.e('move.w %s,d7' % {'hl': 'd3', 'ix': 'd4', 'iy': 'a2', 'de': 'd2', 'bc': 'd1'}[dst[1]])
        if dst[1] == 'bc':
            self.e('ror.w #8,d7')              # (z80x keeps BC byte-swapped)
        if len(dst) > 2 and dst[2]:
            self.e('add.w #%d,d7' % dst[2])
        self.e('lsr.w #5,d7')
        self.e('and.w #63,d7')                 # (D000 / 32 = $680: the block)
        self.e('lea chr_blocks,a0')
        self.e('st (a0,d7.w)')
        self.e('move d5,ccr')


    def mem(self, addr, off=0, io_read=False):
        if addr >= 0x10000:
            return 'g_iy' if addr == 0x10000 and off == 0 else 'g_fshadow'
        a = (addr + off) & 0xffff
        if WIN_LO <= a < WIN_HI:
            return f'{a-0x10000}(aW)'
        if io_read and 0xc000 <= a <= 0xc004:
            return f'g_inputs+{a-0xc000}'
        if io_read and a == 0xc007:
            return 'g_mcu_response'
        return Emitter.mem(self, addr, off, io_read)

    def dispatch_d7(self):
        self.e('ror.w #8,d7')
        self.e('jmp g_dispatch')

    def label_of(self, pc):
        if WIN_LO <= pc < WIN_HI:
            self.stubs.add(pc)
            return f'BK{pc:04X}'
        return Emitter.label_of(self, pc)

    def x_in(self, ins):
        raise Unsupported('1943 has no mapped input ports')

    def x_out(self, ins):
        raise Unsupported('1943 has no mapped output ports')


def inside(pc):
    """the addresses of code: the fixed ROM and the banks' virtual copies"""
    return pc < 0x8000 or pc >= VBASE


# The fixed ROM's jump tables (`ld hl,T; add hl,de; ld e,(hl); inc hl; ld d,(hl); ex de,hl; jp (hl)`) whose entries the
# coverage runs did not all reach: T -> entries.  Random play reached 5AE2 (2026-10-10: z80_badpc, a silent quit);
# discover's hl_tables finds them too, but also reads data and the banked tables (all covered) as tables.
JUMP_TABLES = {0x59bc: 15,              # 59A4: by (ix+10) & $0F, the type of an object
               0x5c18: 8}               # 5BDE: by e - 1


def table_roots(rom):
    return {rom[t + 2*i] | rom[t + 2*i + 1] << 8 for t, n in JUMP_TABLES.items() for i in range(n)}


def script_handler_roots(rom):
    """The objects' scripts (7-byte records read at 5773, 5D89, 61C1, 6417; 5 bytes at 68D3) call a handler with a
    record 00, lo, hi; most handlers sit right behind their record (the word points 2 bytes on).  The scripts come
    from tables and the banked stage data too, so they are not walked; random play reached 7877 (2026-10-10)."""
    return {a + 2 for a in range(0x100, 0x7ffe) if rom[a - 1] == 0 and rom[a] | rom[a + 1] << 8 == a + 2}


# Code only the MARP recording's game reached (virtual pcs, docs/marp-entries.json: engine/marp_coverage.py,
# docs/marp.md): the scripts' handlers, short routines and runs of `ld b,n / ld c,n / jp T` stubs, in the fixed ROM and
# banks 0, 1, 4 and 6 (cut 2, frame 9,574: $870C in bank 4, `jp (hl)` at $602D), which neither the coverage seeds nor
# the record scan above found: 414 entries in the whole recording
MARP_ENTRIES = set(json.loads((Path(__file__).resolve().parents[1] / 'docs' / 'marp-entries.json').read_text()))


def generate(extra_roots=()):
    rom = image()
    require_coverage('1943', [f'cover{s}.pkl' for s in range(1, 41)])    # (port.py COVER's seeds)
    pcs, wread, twrites, wdata = set(), set(), set(), set()
    for path in BUILD.glob('cover*.pkl'):
        with path.open('rb') as f:
            d = pickle.load(f)
        if d.get('set') != (BUILD / 'set.txt').read_text().strip():
            raise ValueError(f'Coverage set mismatch: {path}')
        for bank, pc in d['pcs']:
            pcs.add(virt(pc, bank) if bank >= 0 else pc)
        for bank, pc in d.get('wread', ()):
            wread.add(virt(pc, bank) if bank >= 0 else pc)
        for bank, pc in d.get('wdata', ()):
            wdata.add(virt(pc, bank) if bank >= 0 else pc)
        for bank, pc in d.get('twrites', ()):
            twrites.add(virt(pc, bank) if bank >= 0 else pc)
    roots = {0, 0x38, 0x66, IDLE, *extra_roots, *table_roots(rom), *script_handler_roots(rom), *MARP_ENTRIES}
    saved = discover.decode
    discover.decode = decode
    skip_cache = {}
    try:
        while True:
            code, tables = discover.discover(rom, sorted(roots | pcs), known=pcs, rst28_tables=False)
            missing = discover.skip_returns(rom, code, inside, skip_cache) - set(code)  # (the allocators, the compares)
            if not missing:
                break
            roots.update(missing)
    finally:
        discover.decode = saved
    code = {pc: ins for pc, ins in code.items() if pc < 0x8000 or pc >= VBASE}
    cfg = z80x.Config(mode='signed', block=0x10000, table_entries=0xc000,
                      iyaddr=0x10000, fshadow=0x10002, io_read_redirect={},
                      write_hooks=[(0xc804,0xc804,"g_control_w",None),
                                   (0xc806,0xc806,"g_dma",None),
                                   (0xc807,0xc807,"g_mcu_w",None),
                                   (0xd806,0xd806,"g_layer_w",None)],
                      rst28_tables=False, bit_s=True, inline_leaves=INLINE, inline_limit=0x8000, inline_rst=True,
                      inline_jumps=True, **z80x.FAST)
    # The indirect reads that may read the banked window get its guard: the block instructions, every site the coverage
    # saw reading the window (data, not its own bytes) and every site it never ran.  A site it ran only with other
    # addresses reads the block directly (a miss would show in logic_test.py: the reference reads the bank).
    # The sites are kept in docs/window-sites.json (a build without coverage files takes them from there; coverage
    # files write it again; W_GUARD_ALL=1 guards every indirect access).  logic_test.py --audit finds sites the coverage
    # missed on Musashi runs (w_sites_audit_*.pkl).
    blocks = ('ldir', 'lddr', 'ldi', 'ldd', 'cpi', 'cpir')
    indirect = {pc for pc, ins in code.items() if ins.mn in blocks or any(o[0] == 'ind' for o in ins.ops)}
    sites_file = Path(__file__).resolve().parents[1] / 'docs' / 'window-sites.json'
    if os.environ.get('W_GUARD_ALL'):
        sites = indirect
    elif pcs:
        sites = {pc for pc in indirect if pc in wdata or pc not in pcs}
        if sites_file.exists():
            sites |= indirect & set(json.loads(sites_file.read_text()))
        for f in BUILD.glob('w_sites_audit_*.pkl'):
            with f.open('rb') as h:
                sites |= indirect & set(pickle.load(h))
        sites_file.write_text(json.dumps(sorted(sites)) + '\n')
    elif sites_file.exists():
        sites = indirect & set(json.loads(sites_file.read_text()))
    else:
        sites = indirect
    joins = set(roots)                        # (compile_code adds the return points and the code addresses held as numbers)
    for nxt, targets in tables.values():
        joins |= set(targets)
    # The writers of the character RAM (D000-D7FF) the coverage saw set chr_written (the renderer compares the RAM with
    # its copy only then; logic_test.py checks that no change of the RAM comes without it).  So do the writers the MARP
    # recording's game ran (docs/marp-text-writers.json: cut 52, frame 159,003 wrote $D5C1 from code no seed ran).
    # Marking every store of the code no seed ran (discover.uncovered_writes, 541 sites, ~25 KB) does not fit: the fixed
    # code ends 662 bytes before its dispatch table's 128 KB reach.
    twrites |= set(json.loads((Path(__file__).resolve().parents[1] / 'docs' / 'marp-text-writers.json').read_text()))
    em = compile_code(code, joins, cfg, {IDLE}, emitter=GameEmitter, ijmp_flags=True, flags_at={IDLE}, window_sites=sites,
                      text_writers=twrites, natives=NATIVES)
    report = {'instructions':len(code), 'unsupported':em.unsupported, 'window_sites':len(sites), 'text_writers': len(twrites),
              'unguarded': sum(1 for pc, ins in code.items() if any(o[0] == 'ind' for o in ins.ops) and pc not in sites),
              'banks': sorted({(pc-VBASE)//0x4000 for pc in code if pc>=VBASE})}
    banks = report['banks']
    lines, regions = dispatch_tables(em, code, banks)
    out = ['; Generated 1943 main Z80, fixed and eight ROM banks', '\tsection text,code', *lines]
    for pc in sorted(em.refs-set(code)):
        out += [f'Z{pc:04X}:', f'\tmove.w #${real(pc):04x},d7', '\tjmp z80_badpc']
    for pc in sorted(em.stubs):
        out += [f'BK{pc:04X}:', f'\tmove.w #${pc:04x},d7', '\tjmp g_dispatch']
    # per bank: the window's base (g_winbase), its dispatch table (g_wdispatch; g_wd_none: a bank without code)
    out += ['\tsection data,data', '\teven', 'bank_tabs:']
    out += [f'\tdc.l bank_rom+${0x8000 + bank*0x4000:x}' for bank in range(8)]
    out += [f'\tdc.l {"g_wd_b%d" % bank if bank in banks else "g_wd_none"}' for bank in range(8)]
    out += ['\tsection text,code', 'g_wd_none:                          ; (a bank without code: every page bad)',
            f'\tdcb.l {0x4000 // WPAGE},g_wbad_none', 'g_wbad_none:', f'\tdcb.w {WPAGE},(g_bad_none-g_wbad_none)/2',
            'g_bad_none:', '\tmoveq #-1,d7', '\tjmp z80_badpc']
    (BUILD / 'dispatch.json').write_text(json.dumps(regions) + '\n')   # (logic_test.py checks the tables against the map)
    return '\n'.join(out)+'\n', report, code


WPAGE = 64      # window addresses a dispatch page (a bank's table)


def dispatch_tables(em, code, banks):
    """The natural-PC dispatch tables (g_dispatch), built as data at assembly time: for the fixed code a word per Z80
    address, (the entry - the table) / 2, unsigned; for a bank a directory long per WPAGE addresses and pages of words,
    (the entry - the page) / 2.  A table is in the text section right before its region's code (the fixed code, each bank's
    code), so the entries are offsets from the table itself (g_dispatch: jmp (a4,d7.l)); vasm rejects an entry beyond
    128 KB.  Every address that is not an entry (no code, or a merged label: em.no_entry) goes to the region's stub
    g_bad_<region> after the table.  The line before a table must end its flow (a jump), so nothing falls into it.
    Returns the lines and {region: [the first index, the table's words, its Z80 entries (by index)]} for logic_test.py."""
    entries = sorted(pc for pc in code if pc not in em.no_entry)
    regions = [('fx', 0x8000, {pc: pc for pc in entries if pc < WIN_LO})]
    regions += [(f'b{bank}', 0x4000, {pc: pc - VBASE - bank*0x4000 for pc in entries
                                      if VBASE+bank*0x4000 <= pc < VBASE+(bank+1)*0x4000}) for bank in banks]
    lines = list(em.lines)
    where = {}
    for i, line in enumerate(lines):
        m = re.match(r'Z([0-9A-F]+):', line)
        if m:
            where[int(m.group(1), 16)] = i
    starts = [min(where[pc] for pc in pcs) for _, _, pcs in regions]
    for n, (name, size, pcs) in enumerate(regions):
        end = starts[n+1] if n+1 < len(regions) else len(lines)
        if not all(starts[n] <= where[pc] < end for pc in pcs):
            raise RuntimeError(f'dispatch region {name}: the code is not in address order')
        if n:
            prev = next(lines[i] for i in range(starts[n]-1, -1, -1) if lines[i].strip() and not lines[i].lstrip().startswith(';'))
            if not re.match(r'\t(bra|jmp|rts)\b', prev):
                raise RuntimeError(f'dispatch region {name}: the code before its table may fall through ({prev!r})')
    spans = {}
    for n in reversed(range(len(regions))):
        name, size, pcs = regions[n]
        at = {i: pc for pc, i in pcs.items()}
        bad = f'g_bad_{name}'
        if name == 'fx':
            # the fixed code's table: a word per address $0000-$7FFF, (the entry - the table) / 2
            spans[name] = 0, size
            rows, run = [f'g_wd_{name}:'], 0
            for i in range(size):
                if i not in at:
                    run += 1
                    continue
                if run:
                    rows.append(f'\tdcb.w {run},({bad}-g_wd_{name})/2')
                    run = 0
                rows.append(f'\tdc.w (Z{at[i]:04X}-g_wd_{name})/2')
            if run:
                rows.append(f'\tdcb.w {run},({bad}-g_wd_{name})/2')
        else:
            # a bank's: a directory long per WPAGE-byte page of the window (g_wd_<bank>, g_wdispatch), the page's
            # address; a page a word per address, (the entry - the page) / 2; pages without an entry share the
            # region's g_wbad_<bank> (rare: ~3 window dispatches a tick; 104 KB of flat bank tables -> ~50 KB)
            spans[name] = 0, size
            pages, dirs = [], []
            for pg in range(size // WPAGE):
                idx = [at.get(pg * WPAGE + j) for j in range(WPAGE)]
                if any(idx):
                    pages.append((f'g_wp_{name}_{pg:03X}', idx))
                    dirs.append(pages[-1][0])
                else:
                    dirs.append(f'g_wbad_{name}')
            rows = [f'g_wd_{name}:'] + [f'\tdc.l {",".join(dirs[i:i+8])}' for i in range(0, len(dirs), 8)]
            rows += [f'g_wbad_{name}:', f'\tdcb.w {WPAGE},({bad}-g_wbad_{name})/2']
            for label, idx in pages:
                rows.append(f'{label}:')
                rows += [f'\tdc.w {",".join(f"(Z{pc:04X}-{label})/2" if pc is not None else f"({bad}-{label})/2" for pc in idx[j:j+8])}'
                         for j in range(0, WPAGE, 8)]
        rows += [f'{bad}:', '\tmoveq #-1,d7', '\tjmp z80_badpc']   # (z80_badpc reports g_dispatch_pc)
        lines[starts[n]:starts[n]] = rows
    return lines, {name: [*spans[name], sorted(pcs.values())] for name, size, pcs in regions}


if __name__ == '__main__':
    text, report, _ = generate()
    (BUILD / 'code_1943.s').write_text(text)
    (BUILD / 'translation.json').write_text(json.dumps(report,indent=2)+'\n')
    print(report)
    if report['unsupported']:
        raise SystemExit(1)
