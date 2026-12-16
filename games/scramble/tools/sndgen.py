"""The Konami sound board's Z80 driver (Scramble, Frogger) translated to 68000 code (engine/z80x.py), after Pooyan's
games/pooyan/tools/sndgen.py.

    python tools/sndgen.py <game>   -> build/<game>/snd_code.s

Labels X<pc>, the dispatch table snd_dispatch_sw, the register map of the main program's translation (z80x.FAST);
src/ksound.s saves the main program's registers around it.  The AYs are on the I/O ports (ksound.py): `out (n),a`
selects a register (snd_addr + chip: A & 15) or writes the data into the register file snd_ay (marking snd_dirty, and
snd_env + chip for the envelope's shape), `in a,(n)` reads a register through snd_in (AY #0's port A: the command
latch, port B: the timer, 0 here: the schedule leaves out the waits).  Only these static forms (the coverage's io:
any other stops the build).  The RAM, its mirrors and the filter stores are plain loads and stores into the block.

The runtime enters at $0000 (the boot), $0038 (a command, TOKEN as the return address) and TICK (a tick, after the
timer waits) and comes back at the loop's head LOOP (the hook snd_hook) or TOKEN.
"""
from pathlib import Path
import pickle
import sys
HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[2] / 'galaxian' / 'tools'), str(HERE.parents[3] / 'engine')]
import z80x
import discover
from translate import compile_code
from ksound import GAMES, TOKEN, rom, port_write, port_read
from paths import build_dir, require_coverage

ROM_END = 0x2000


def image(game):
    r = rom(game)
    return r + bytes(0x10000 - len(r))


class SEmitter(z80x.Emitter):
    game = 'scramble'

    def x_out(self, ins):
        port, src = ins.ops
        if port[0] != 'port' or src != ('r8', 'a'):
            raise z80x.Unsupported('out ' + ins.text)
        for k, is_addr in port_write(self.game, port[1]):
            if is_addr:
                self.e('moveq #15,d7')
                self.e('and.b d0,d7')
                self.e('move.b d7,snd_addr+%d' % k)
                continue
            skip = self.new_label()
            self.e('moveq #0,d7')
            self.e('move.b snd_addr+%d,d7' % k)
            self.e('lea snd_ay+%d,a0' % (16 * k))
            self.e('move.b d0,(a0,d7.w)')
            self.e('st snd_dirty')
            self.e('cmp.b #13,d7')
            self.e('bne.s %s' % skip)
            self.e('st snd_env+%d' % k)
            self.lines.append(skip + ':')

    def x_in(self, ins):
        dst, port = ins.ops
        if port[0] != 'port' or dst != ('r8', 'a'):
            raise z80x.Unsupported('in ' + ins.text)
        chips = port_read(self.game, port[1])
        if len(chips) != 1:
            raise z80x.Unsupported('in ' + ins.text + ' (not one chip)')
        self.e('moveq #%d,d7' % chips[0])
        self.e('bsr snd_in')
        self.e('move.b d7,d0')                # (in a,(n): no flags)


def coverage(game):
    require_coverage(game, ['cover_sound0.pkl'])
    pcs, jumps, io = set(), set(), set()
    for f in sorted(build_dir(game).glob('cover_sound*.pkl')):
        d = pickle.loads(f.read_bytes())
        pcs |= d['pcs']
        jumps |= d['jumps']
        io |= d.get('io', set())
    return {p for p in pcs if p < ROM_END}, {j for j in jumps if j < ROM_END}, io


def check_io(code, io):
    for pc, port, kind in sorted(io):
        ins = code.get(pc)
        if ins is None or ins.mn != kind or ('port', port) not in ins.ops or ('r8', 'a') not in ins.ops:
            raise RuntimeError('AY access %s %02X by %04X %s' % (kind, port, pc, ins.text if ins else '?'))


def generate(game):
    g = GAMES[game]
    loop, tick = g['loop'], g['tick']
    rom_img = image(game)
    pcs, jumps, io = coverage(game)
    roots = {0, 0x38, loop, tick} | jumps
    for t, n in g.get('tables', ()):                  # (word tables of handlers: ksound.GAMES)
        roots |= {w for w in (rom_img[t + 2 * i] | (rom_img[t + 2 * i + 1] << 8) for i in range(n)) if w}
    cache = {}
    while True:
        code, tables = discover.discover(rom_img, sorted(roots | pcs), known=pcs, rst28_tables=False, hl_tables=True)
        code = {pc: ins for pc, ins in code.items() if pc < ROM_END}
        missing = discover.skip_returns(rom_img, code, lambda pc: pc < ROM_END, cache) - set(code)
        if not missing:
            break
        roots |= missing
    check_io(code, io)
    SEmitter.game = game
    cfg = z80x.Config(prefix='X', table='snd_dispatch', token_sym='snd_token_ret', mode='signed', block=0x10000,
                      iyaddr=0x2FF0, fshadow=0x2FF2, io_read_redirect={}, write_hooks=[], nmi_token=TOKEN,
                      table_entries=0x10000, rst28_tables=False, hl_tables=True, bit_s=False, inline_leaves=6,
                      inline_limit=ROM_END, inline_rst=True, **z80x.FAST)
    joins = set(roots)
    for nxt, targets in tables.values():
        joins |= set(targets)
    em = compile_code(code, joins, cfg, {loop}, emitter=SEmitter, ijmp_flags=True, flags_at={loop})
    out = ['; generated: %s sound Z80 -> 68000 (games/scramble/tools/sndgen.py)' % game, '\tsection text,code']
    out += [l.replace('z80_hook', 'snd_hook').replace('z80_badpc', 'snd_badpc').replace('z80_rnd', 'snd_badpc')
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
    game = sys.argv[1] if len(sys.argv) > 1 else 'scramble'
    text, rep = generate(game)
    (build_dir(game) / 'snd_code.s').write_text(text)
    print({k: v for k, v in rep.items() if k not in ('tables', 'unsupported')}, len(rep['unsupported']), 'unsupported')
