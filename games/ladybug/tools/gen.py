"""Lady Bug: the Z80 program (24 KB, flat) translated to 68000 code.

    python gen.py   ->  build/ladybug/code_main.s (+ translation.json)

Roots: reset, the IRQ ($0038, coin 2), the NMI ($0066, coin 1), the hooks (machine.LadyBugPort.HOOKS: the polls of
IN1's VBLANK bits) and the coverage (build/ladybug/cover<seed>.pkl, ref/cover.py in the port's schedule).  The runtime
(src/ladybug.s, machine.LadyBugPort): z80_hook at a hook (d7 = the pc) ends the arcade frame when the hook says so
(the picture, the wait for the next frame, the coins' interrupts with TOKEN as their return address: z80_irq_ret goes
on at the hook) and sets IN1's VBLANK bits in the block for the poll that follows.
Memory-mapped I/O: the inputs $9000-$9003 and IN2 $E000 are read from the block (the runtime keeps them there); every
store into $B000-$CFFF (the SN76489s: `ld (hl),n`, `ld (nn),a` ...) is followed by a call that hands the stored byte
(read back from the block) to the sound ring (lb_snd_*); the video latch $A000-$A007, the sprite RAM $7000-$73FF and
the video RAM are plain stores the renderer reads; the stores to the video RAM ($D000-$D7FF, the coverage's write
sites, and every store of code no seed ran: discover.uncovered_writes) list the cell they hit (lb_mark_*: the
address & $3FF).  `rrd` / `rld` of the ROM (the sound driver reads its
tables' nibbles: `rrd` then `rld` of the same byte, which on the board leave it as it is) and of DSW1 ($9003, the coin
handlers) are translated without their store (no_store: MAME ignores writes there).  `ld sp,$67FF` starts the stack
at $67FE (machine.LadyBugPort.SP_FIX: word pushes need even addresses).  `ld a,($8000)` (the IRQ's "interrupt enable?"
read) reads 0 from the block.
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
from machine import LadyBugPort, load, PROGRAM

BUILD = build_dir('ladybug')
HOOKS = sorted(LadyBugPort.HOOKS)
TOKEN = LadyBugPort.TOKEN
SEEDS = [int(x) for x in os.environ.get('LB_SEEDS', '').split(',') if x] or range(1, 14)
ROM_END = 0x6000
IYADDR, FSHADOW = 0x8E00, 0x8E02            # (reads of $8000-$8FFF give 0 on the board: the program has none there)
IAADDR = 0x8E04
INPUTS = range(0x9000, 0x9004)
IN1 = 0x9001
IN1_READS = {0x2E7C, 0x3637, 0x5213}        # the cocktail player's joystick (its bits 0-3); VBLANK bits as the hooks set
SOUND = range(0xB000, 0xD000)
INLINE = int(os.environ.get('LB_INLINE', '16'))


def image():
    rom = b''.join(load(n) for n in PROGRAM)
    return rom + bytes(0x10000 - len(rom))


def coverage():
    require_coverage('ladybug', ['cover%d.pkl' % s for s in SEEDS])
    pcs, jumps, writes, io, ports, halts = set(), set(), set(), set(), set(), set()
    for s in SEEDS:
        d = pickle.loads((BUILD / ('cover%d.pkl' % s)).read_bytes())
        pcs |= d['pcs']
        jumps |= d['jumps']
        writes |= d['writes']
        io |= d['io']
        ports |= d['ports']
        halts |= d['halts']
    return pcs, jumps, writes, io, ports, halts


def sw(a):
    """an address as a signed word (`pea a.w`: the routine reads the low word)"""
    return a - 0x10000 if a >= 0x8000 else a


def dst_of(ins):
    return (ins.ops[-1] if ins.mn in ('set', 'res') else ins.ops[0]) if ins.ops else None


def site_call(ins, what, pc):
    """the line after a store at pc whose address register is known: `bsr <what>_<reg>` (ix / iy: the displacement
    on the stack), static addresses `pea` the address"""
    if ins.mn in ('ldir', 'lddr', 'ldi', 'ldd'):
        return None
    dst = dst_of(ins)
    if ins.mn in ('push', 'call', 'rst') or dst is None:
        raise RuntimeError('%s store by %04X %s' % (what, pc, ins.text))
    if dst[0] == 'ind16':
        return 'pea %d.w\n\tbsr %s_n\n\taddq.l #4,a7' % (sw(dst[1]), what)
    if dst[0] == 'ind' and dst[1] in ('hl', 'de', 'bc', 'ix', 'iy') and ins.mn in (
            'ld', 'inc', 'dec', 'set', 'res', 'rlc', 'rrc', 'rl', 'rr', 'sla', 'sra', 'srl', 'sll', 'rld', 'rrd'):
        if dst[1] in ('ix', 'iy'):
            return 'pea %d.w\n\tbsr %s_%s\n\taddq.l #4,a7' % (dst[2], what, dst[1])
        return 'bsr %s_%s' % (what, dst[1])
    raise RuntimeError('%s store by %04X %s (form)' % (what, pc, ins.text))


class LEmitter(z80x.Emitter):
    def __init__(self, *a, site_marks=None, no_store=(), **k):
        super().__init__(*a, **k)
        self.site_marks = site_marks or {}
        self.no_store = set(no_store)

    def x_in(self, ins):
        raise z80x.Unsupported('in ' + ins.text)

    def x_out(self, ins):
        raise z80x.Unsupported('out ' + ins.text)

    def x_rrd(self, ins):
        if ins.pc not in self.no_store:
            return super().x_rrd(ins)
        pre, ea = self.read8(('ind', 'hl', 0), io_read=False)
        for l in pre:
            self.e(l)
        self.e('move.b %s,d7' % ea)      # new A = A & $F0 | (hl) & 15 (the store of rrd left out: DSW1)
        self.e('and.b #$0F,d7')
        self.e('and.b #$F0,d0')
        self.e('or.b d7,d0')
        self.flags(z80x.S | z80x.Z, const_clear=z80x.H | z80x.N)

    def x_rld(self, ins):
        if ins.pc not in self.no_store:
            return super().x_rld(ins)
        pre, ea = self.read8(('ind', 'hl', 0), io_read=False)
        for l in pre:
            self.e(l)
        self.e('move.b %s,d7' % ea)      # new A = A & $F0 | (hl) >> 4
        self.e('lsr.b #4,d7')
        self.e('and.b #$F0,d0')
        self.e('or.b d7,d0')
        self.flags(z80x.S | z80x.Z, const_clear=z80x.H | z80x.N)

    def emit_ins(self, pc, live_out_override=None, with_label=True):
        super().emit_ins(pc, live_out_override, with_label)
        for mark in self.site_marks.get(pc, ()):
            self.e(mark)                      # (the marks keep the flags)


def check_io(code, io, ports, halts, writes):
    """the accesses the translation handles; -> the rrd / rld sites of DSW1, {pc: [marks]} of the sound stores"""
    no_store, sound = set(), {}
    hook_set = set(HOOKS)
    for pc, a, rw in sorted(io):
        ins = code.get(pc)
        if ins is None:
            continue
        if rw == 'r':
            if a == IN1:
                if pc not in hook_set and pc not in IN1_READS:
                    raise RuntimeError('a read of IN1 outside the hooks: %04X %s' % (pc, ins.text))
            elif a in INPUTS or a == 0xE000 or a == 0x8000:
                continue
            else:
                raise RuntimeError('read of %04X by %04X %s' % (a, pc, ins.text))
        elif (a == 0x9003 or a < ROM_END) and ins.mn in ('rrd', 'rld'):
            no_store.add(pc)                  # (the ROM's nibbles, DSW1: MAME ignores the store)
        elif a in SOUND:
            m = site_call(ins, 'lb_snd', pc)
            if m is None:
                raise RuntimeError('block store to the sound chips at %04X' % pc)
            sound[pc] = [m]
        elif 0xA000 <= a < 0xA008:
            continue
        else:
            raise RuntimeError('store to %04X by %04X %s' % (a, pc, ins.text))
    if ports:
        raise RuntimeError('in / out at %s' % ['%04X' % p for p in sorted(ports)])
    if halts:
        raise RuntimeError('halts at %s' % sorted(halts))
    for pc, a, rw in io:          # a sound site writes only to the chips, an rrd / rld without its store never RAM
        if pc in sound and rw == 'w' and a not in SOUND:
            raise RuntimeError('the sound store at %04X writes %04X too' % (pc, a))
    for pc, a in writes:
        if pc in no_store and not 0x8000 <= a < 0xD000:
            raise RuntimeError('the rrd / rld at %04X writes %04X too' % (pc, a))
    return no_store, sound


def tile_marks(code, writes):
    """pc -> the line that lists the video RAM cell its store hit (block moves mark every cell)"""
    out = {}
    for pc in sorted({pc for pc, a in writes if 0xD000 <= a < 0xD800}):
        ins = code.get(pc)
        if ins is None:
            continue
        if ins.mn in ('ldir', 'lddr', 'ldi', 'ldd'):
            out[pc] = ['bsr lb_mark_all']
            continue
        out[pc] = [site_call(ins, 'lb_mark', pc)]
        if ins.mn == 'ld' and ins.ops[0][0] == 'ind16' and ins.ops[1][0] == 'r16':   # (ld (nn),rr: two bytes)
            out[pc].append('pea %d.w\n\tbsr lb_mark_n\n\taddq.l #4,a7' % sw(ins.ops[0][1] + 1))
    return out


#: colour RAM stores no coverage seed reaches, (pc, an address it writes): $30F4's colour 7 for a letter not yet
#: collected, $3154's top multiplier step ($609F / $60A2 >= 3; the MARP recording, docs/marp.md)
STATIC_WRITES = {(0x310F, 0xD4BD), (0x318E, 0xD6BD), (0x3190, 0xD6BD)}


def generate():
    rom = image()
    pcs, jumps, writes, io, ports, halts = coverage()
    writes = writes | STATIC_WRITES
    pcs = {p for p in pcs if p < ROM_END}
    roots = {0, 0x38, 0x66} | set(HOOKS) | {j for j in jumps if j < ROM_END}
    cache = {}
    while True:
        code, tables = discover.discover(rom, sorted(roots | pcs), known=pcs, rst28_tables=False, hl_tables=True)
        code = {pc: ins for pc, ins in code.items() if pc < ROM_END}
        missing = discover.skip_returns(rom, code, lambda pc: pc < ROM_END, cache) - set(code)
        if not missing:
            break
        roots |= missing
    no_store, sound = check_io(code, io, ports, halts, writes)
    for pc, sp in LadyBugPort.SP_FIX.items():  # `ld sp,$67FF` -> $67FE: word pushes at even addresses (machine.py)
        ins = code[pc]
        assert ins.mn == 'ld' and ins.ops[0] == ('r16', 'sp') and ins.ops[1][0] == 'imm', ins.text
        code[pc] = ins._replace(ops=[('r16', 'sp'), ('imm', sp)], text='ld sp,$%04X ; (%s: SP_FIX)' % (sp, ins.text))
    for pc, a in writes:
        if a < 0x6000 and pc in code:
            raise RuntimeError('a store into the ROM by %04X %s' % (pc, code[pc].text))
    cfg = z80x.Config(mode='signed', block=0x10000, table_entries=0x10000, iyaddr=IYADDR, fshadow=FSHADOW,
                      iaddr=IAADDR, io_read_redirect={}, write_hooks=[], nmi_token=TOKEN, token_sym='z80_irq_ret',
                      rst28_tables=False, hl_tables=True, bit_s=False, iff_sym='z80_iff',
                      inline_leaves=INLINE, inline_limit=ROM_END, inline_rst=True, inline_jumps=True, **z80x.FAST)
    joins = set(roots)
    for nxt, targets in tables.values():
        joins |= set(targets)
    extra = discover.uncovered_writes(code, pcs, 0xD000, 0xD800)    # (MARP: $08FB's bonus value at $D1F0 / $D210)
    marks = tile_marks(code, writes | extra)
    for pc, m in sound.items():
        marks.setdefault(pc, []).extend(m)
    em = compile_code(code, joins, cfg, set(HOOKS), emitter=LEmitter, ijmp_flags=True, flags_at=set(HOOKS),
                      site_marks=marks, no_store=no_store)
    seen = [u for u in em.unsupported if u[0] in pcs]
    if seen:
        raise RuntimeError('observed instructions cannot be translated: %s' % seen)
    out = ['; generated: Lady Bug Z80 -> 68000 (games/ladybug/tools/gen.py)', '\tsection text,code']
    out += em.lines
    missing = sorted(p for p in em.refs if p not in code)
    for p in missing:
        out += ['Z%04X:\tmove.w #$%04X,d7' % (p, p), '\tjmp z80_badpc']
    out += ['\tsection data,data'] + dispatch_table(code, em)
    report = {'instructions': len(code), 'unsupported': em.unsupported, 'missing': ['%04X' % p for p in missing],
              'tables': {'%04X' % k: ['%04X' % t for t in v[1]] for k, v in tables.items()},
              'tile_sites': sum(1 for pc in marks if pc not in sound), 'sound_sites': ['%04X' % p for p in sorted(sound)],
              'no_store': ['%04X' % p for p in sorted(no_store)], 'jumps': len(jumps),
              'coverage': len(pcs), 'discovered_only': len(set(code) - pcs), 'io': sorted(io)}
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
