"""Bomb Jack: the main Z80 program (ROM $0000-$7FFF and $C000-$DFFF, flat) translated to 68000 code.

    python gen.py   ->  build/bombjack/code_main.s (+ translation.json)

Roots: reset, the NMI, the kernel's wait loops (machine.HOOKS: the hooks and their resume pcs) and the coverage
(build/bombjack/cover<seed>.pkl, ref/cover.py in the port's schedule).  The runtime delivers the NMI at a hook whose
loop spins (z80_hook, d7 = the pc): it pushes the hook's resume pc and jumps to the NMI; the handler never returns
(it reloads SP and resumes a task with retn), so no token is needed.
Memory-mapped I/O: the static reads of P1, P2, SYSTEM, the watchdog, SW1, SW2 ($B000-$B005 and the mirrors the
coverage saw: IO_IN) read Z80 addresses $B100-$B105 (an unused image of the I/O block): $B000 is also the NMI enable's
write address, which the runtime reads.  Stores to the I/O, the sprite RAM and the latches are plain stores into the
block; the store to the sound latch ($B800) calls bj_sound.  The stores to the video and colour RAM ($9000-$97FF, the
coverage's write sites) list the cell they hit through bj_mark_* routines that keep the flags; the stores to the
palette RAM ($9C00-$9CFF) set pal_dirty (st: the flags stay).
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
from machine import HOOKS, patched_image

BUILD = build_dir('bombjack')
SEEDS = [int(x) for x in os.environ.get('BJ_SEEDS', '').split(',') if x] or range(1, 16)
IN_BASE = 0xB100
SOUND_LATCH = 0xB800
# Natives (src/bombjack.s; each ends with the Z80 ret): the 8-byte sprite entry copies of $0958's loop ($0982: (HL) ->
# (IX), IX - 8; $0996: (HL) -> (IY), IY + 8; B - 1, C + 1 for $0996, HL + 8; the callers' `jr $0967` reaches
# `ld a,b; cp a,$00`: the flags are dead), their destinations the sprite RAM (no cell marks)
# $18C7, HL = |HL| (DE kept; $8000 stays): its two callers ($19AC, $19E8) store HL, then `add hl,bc` and `or a,a` set
# every flag before one is read
NATIVES = {0x0982: 'bj_n0982', 0x0996: 'bj_n0996', 0x18C7: 'bj_n18c7'}
# Guards: lines put at the start of an instruction (after its label).  $6590 (an object routine entered by `call
# $602D`, its only caller $22BC: `jp $6590`) saves AF BC DE HL IX IY, then leaves through $6622 (the same registers
# restored, F too) unless bit 6 of (IX+0) is set, (IX+3) is 0 and (IX+4) is not: those exits return at once (the
# pushed bytes below SP are dead).
GUARDS = {0x6590: ['btst #6,(a6,d4.w)', 'beq.s Lg6590_ret', 'tst.b 3(a6,d4.w)', 'bne.s Lg6590_ret',
                   'tst.b 4(a6,d4.w)', 'bne.s Lg6590_go', 'Lg6590_ret:', 'moveq #0,d7', 'move.w (a5)+,d7',
                   'lsl.l #2,d7', 'move.l 0(a4,d7.l),a3', 'jmp (a3)', 'Lg6590_go:'],
          # $0684-$068B: IY + 16 for each count of A (`cp a,$00; jr z; add iy,de; dec a; jr $0684`, DE = $10 from
          # $067C): done at once, A = 0, so the original `cp` leaves the loop with its own flags
          0x0684: ['moveq #0,d7', 'move.b d0,d7', 'lsl.w #4,d7', 'adda.w d7,a2', 'clr.b d0']}
# the text printers read 3 inline bytes after their call ($0B8A takes them through the stacked return address and
# returns past them): the code goes on at the call + 6; their rets go through the dispatch table (joins: no return
# points assumed for the flag liveness)
CALL_DATA = {0x00CF: 3, 0x00D8: 3}
PRINTERS = {0x00CF, 0x0B1D, 0x00D8, 0x09FD}
INLINE = int(os.environ.get('BJ_INLINE', '16'))
LDIR_CONST = os.environ.get('BJ_LDIR_CONST', '1') != '0'     # (engine/z80x.py Config.ldir_const; 0: the general ldir, to compare)


def in_rom(pc):
    return pc < 0x8000 or 0xC000 <= pc < 0xE000


def in_code(pc):
    """the program's code: $0000-$7FFF ($C000-$DFFF holds data only: the coverage ran no pc there)"""
    return pc < 0x8000


def port_of(a):
    """the input port an I/O read address selects (MAME's mirrors), or None"""
    if 0xB000 <= a < 0xB800 and a & 7 in (0, 1, 2, 3, 4, 5):
        return a & 7
    return None


def image():
    return bytes(patched_image())


def coverage():
    require_coverage('bombjack', ['cover%d.pkl' % s for s in SEEDS])
    pcs, jumps, writes, io = set(), set(), set(), set()
    for s in SEEDS:
        d = pickle.loads((BUILD / ('cover%d.pkl' % s)).read_bytes())
        pcs |= d['pcs']
        jumps |= d['jumps']
        writes |= d['writes']
        io |= d['io']
        if d['rom_reads']:
            raise RuntimeError('the patched ROM bytes are read as data: %s' % dict(d['rom_reads']))
    return pcs, jumps, writes, io


class BEmitter(z80x.Emitter):
    def __init__(self, *a, tile_sites=None, **k):
        super().__init__(*a, **k)
        self.tile_sites = tile_sites or {}

    def x_in(self, ins):
        raise z80x.Unsupported('in ' + ins.text)

    def x_out(self, ins):
        raise z80x.Unsupported('out ' + ins.text)

    def emit_ins(self, pc, live_out_override=None, with_label=True):
        start = len(self.lines)
        super().emit_ins(pc, live_out_override, with_label)
        if pc in GUARDS:
            lab = '%s%04X:' % (self.cfg.prefix, pc)
            k = next(i for i in range(start, len(self.lines)) if self.lines[i].startswith(lab))
            self.lines[k + 1:k + 1] = [l if l.endswith(':') else '	' + l for l in GUARDS[pc]]
        mark = self.tile_sites.get(pc)
        if mark:
            self.e(mark)                      # (the marks keep the flags)


def tile_marks(code, writes):
    """pc -> the line that marks what its store hit: a video / colour RAM cell (a routine per address register; static
    stores mark their cell directly; block moves mark everything), or the palette (st pal_dirty)"""
    out = {}
    pal = {pc for pc, a in writes if 0x9C00 <= a < 0x9E00}
    for pc in sorted({pc for pc, a in writes if 0x9000 <= a < 0x9800} | pal):
        ins = code.get(pc)
        if ins is None:
            continue
        vid = any(p == pc and 0x9000 <= a < 0x9800 for p, a in writes)
        if pc in pal and not vid:
            out[pc] = 'st pal_dirty'
            continue
        both = '\n\tst pal_dirty' if pc in pal else ''      # (a fill routine: both; a needless mark costs a compare)
        if ins.mn in ('ldir', 'lddr', 'ldi', 'ldd'):
            out[pc] = 'bsr bj_mark_all' + both
            continue
        dst = (ins.ops[-1] if ins.mn in ('set', 'res') else ins.ops[0]) if ins.ops else None
        if ins.mn in ('push', 'call', 'rst') or dst is None:
            raise RuntimeError('video RAM write by %04X %s' % (pc, ins.text))
        if dst[0] == 'ind16':
            out[pc] = 'pea %d.w\n\tbsr bj_mark_n\n\taddq.l #4,a7' % (dst[1] & 0x3ff)
            if ins.mn == 'ld' and ins.ops[1][0] == 'r16':          # (ld (nn),rr: two bytes)
                out[pc] += '\n\tpea %d.w\n\tbsr bj_mark_n\n\taddq.l #4,a7' % ((dst[1] + 1) & 0x3ff)
        elif dst[0] == 'ind' and dst[1] in ('hl', 'de', 'bc', 'ix', 'iy') and ins.mn in (
                'ld', 'inc', 'dec', 'set', 'res', 'rlc', 'rrc', 'rl', 'rr', 'sla', 'sra', 'srl', 'sll', 'rld', 'rrd'):
            if dst[1] in ('ix', 'iy'):
                out[pc] = 'pea %d.w\n\tbsr bj_mark_%s\n\taddq.l #4,a7' % (dst[2], dst[1])
            else:
                out[pc] = 'bsr bj_mark_%s' % dst[1]
        else:
            raise RuntimeError('video RAM write by %04X %s (form)' % (pc, ins.text))
        out[pc] += both
    return out


def check_io(code, io, writes):
    """the accesses the translation handles; returns IO_IN (each static input read address -> its byte at IN_BASE)"""
    io_in = {}
    for pc, a, rw in sorted(io):
        ins = code.get(pc)
        if ins is None:
            continue
        if rw == 'w' and in_rom(a):
            raise RuntimeError('store into the ROM at %04X by %04X %s' % (a, pc, ins.text))
        if rw == 'r':
            if 0x9C00 <= a < 0x9D00:
                continue                     # (the palette RAM reads back)
            p = port_of(a)
            if p is None:
                raise RuntimeError('read of %04X by %04X %s (write-only or unmapped)' % (a, pc, ins.text))
            if not (ins.mn == 'ld' and ins.ops[1] == ('ind16', a)):
                raise RuntimeError('I/O read of %04X by %04X %s (not a static load)' % (a, pc, ins.text))
            io_in[a] = IN_BASE + p
        elif a >= 0xB800 and a != SOUND_LATCH:
            raise RuntimeError('sound latch store at the mirror %04X by %04X %s' % (a, pc, ins.text))
        elif a == SOUND_LATCH and not (ins.mn == 'ld' and ins.ops == [('ind16', a), ('r8', 'a')]):
            raise RuntimeError('sound latch store by %04X %s' % (pc, ins.text))
        elif 0xB000 <= a < 0xB800 and a & 0xFFF8 != 0xB000 and pc != 0x090D:   # ($0908: the boot clears $B000-$B00F)
            raise RuntimeError('I/O store at the mirror %04X by %04X %s' % (a, pc, ins.text))
    late = {}
    for pc, a in sorted(writes):
        if 0x9880 <= a < 0x9A00 or 0x9D00 <= a < 0x9E00 or 0x9E01 <= a < 0xA000:
            raise RuntimeError('store at the mirror %04X by %04X' % (a, pc))
        if 0x9A02 <= a < 0x9C00:
            late.setdefault(pc, []).append(a)
    # (the boot's clear of $9A00-$9AC7 hits the sprite control latches through their mirrors: zeros, as at $9A00)
    for pc in late:
        if pc not in (0x0852, 0x0853, 0x0854, 0x0855, 0x0850, 0x0851, 0x0856, 0x0857, 0x0858, 0x0859):
            raise RuntimeError('sprite control store at the mirrors %s by %04X' % (late[pc][:4], pc))
    return io_in


def generate():
    rom = image()
    pcs, jumps, writes, io = coverage()
    if any(not in_code(p) for p in pcs):
        raise RuntimeError('code ran outside $0000-$7FFF: %s' % sorted('%04X' % p for p in pcs if not in_code(p))[:8])
    known = set(pcs)
    resume = {h[2] for h in HOOKS.values()}
    roots = {0, 0x66} | set(HOOKS) | resume | {j for j in jumps if in_code(j)} | PRINTERS
    cache = {}
    while True:
        code, tables = discover.discover(rom, sorted(roots | known), known=known, rst28_tables=False, hl_tables=True,
                                         call_data=CALL_DATA)
        code = {pc: ins for pc, ins in code.items() if in_code(pc)}
        missing = discover.skip_returns(rom, code, in_code, cache) - set(code)
        missing |= {pc + 6 for pc, ins in code.items() if ins.mn == 'call' and ins.target in CALL_DATA} - set(code)
        if not missing:
            break
        roots |= missing
    io_in = check_io(code, io, writes)
    cfg = z80x.Config(mode='signed', block=0x10000, table_entries=0x10000, iyaddr=0xB1F0, fshadow=0xB1F2, iaddr=0xB1F4,
                      io_read_redirect=io_in, write_hooks=[(SOUND_LATCH, SOUND_LATCH, 'bj_sound', None)],
                      nmi_token=0xB000, token_sym='z80_badpc', rst28_tables=False, hl_tables=True, bit_s=True,
                      inline_leaves=INLINE, inline_limit=0x8000, inline_rst=True, inline_jumps=True, ldir_const=LDIR_CONST,
                      **z80x.FAST)
    joins = set(roots)
    for nxt, targets in tables.values():
        joins |= set(targets)
    marks = tile_marks(code, writes)
    em = compile_code(code, joins, cfg, set(HOOKS), emitter=BEmitter, ijmp_flags=True, flags_at=set(HOOKS),
                      tile_sites=marks, natives=NATIVES)
    seen = [u for u in em.unsupported if u[0] in known]
    if seen:
        raise RuntimeError('observed instructions cannot be translated: %s' % seen)
    out = ['; generated: Bomb Jack main Z80 -> 68000 (games/bombjack/tools/gen.py)', '\tsection text,code']
    out += em.lines
    missing = sorted(p for p in em.refs if p not in code)
    for p in missing:
        out += ['Z%04X:\tmove.w #$%04X,d7' % (p, p), '\tjmp z80_badpc']
    out += ['\tsection data,data'] + dispatch_table(code, em) + hook_table()
    report = {'instructions': len(code), 'unsupported': em.unsupported, 'missing': ['%04X' % p for p in missing],
              'tables': {'%04X' % k: ['%04X' % t for t in v[1]] for k, v in tables.items()},
              'tile_sites': len(marks), 'jumps': len(jumps), 'coverage': len(pcs),
              'io_in': {'%04X' % k: '%04X' % v for k, v in sorted(io_in.items())}, 'io': sorted(io)}
    return '\n'.join(out) + '\n', report, code


def dispatch_table(code, em):
    """a long per Z80 address in byte-swapped order (the word a ret reads from the Z80 stack): the translated label,
    else z80_badpc (Gyruss's layout)"""
    labels = {p: 'Z%04X' % p for p in code if p not in em.no_entry}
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


def hook_table():
    """the wait loops for z80_hook: pc, the counter's Z80 address (0: none, always spins), its size, the resume pc
    (byte-swapped, as the NMI pushes it on the Z80 stack); a pc of 0 ends the table"""
    rows = ['\teven', 'bj_hooks:']
    for pc, (addr, size, res) in sorted(HOOKS.items()):
        rows.append('\tdc.w $%04X,$%04X,%d,$%04X' % (pc, addr or 0, size or 0, ((res & 255) << 8) | (res >> 8)))
    rows.append('\tdc.w 0')
    return rows


if __name__ == '__main__':
    text, report, _ = generate()
    (BUILD / 'code_main.s').write_text(text)
    (BUILD / 'translation.json').write_text(json.dumps(report, indent=1) + '\n')
    print({k: v for k, v in report.items() if k not in ('unsupported', 'tables', 'io')}, len(report['unsupported']),
          'unsupported')
