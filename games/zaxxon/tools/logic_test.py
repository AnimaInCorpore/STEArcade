"""Frame by frame: the translated program (run/zaxxon_sim, Musashi) against the reference's port schedule
(machine.ZaxxonPort.run_frame_port) through attract, coin, start and play.

    python logic_test.py [frames] [--seed N]      (seeds as ref/cover.py: cheats, DIP switches)

Compared every frame: the RAM $6000-$6FFF (the stack bytes only a merged `push rr; pop rr'` would have written are
dead below SP and left out), the video RAM $8000-$83FF, the sprite RAM $A000-$A0FF, the latch bytes the runtime and
the renderer read ($FFF0 the IRQ enable, $FFF1 / $FFFA the colour banks, $FFFB the background enable, $FFF8 / $FFF9
the background position), the 8255's ports ($FF3C-$FF3E) and the coin latches (SW100 as the program reads it).
Every changed video RAM cell must be listed (gen.py tile_marks, cell_list / cell_dirty).  Reports the 68000 cycles of
the logic a frame (Musashi; the drawing is switched off: render_frame returns at once).
"""
from pathlib import Path
import argparse
import random
import re
import sys
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / 'ref'),
                str(Path(__file__).resolve().parents[3] / 'engine')]
from machine68k import Register as R
from sim import Sim, TRAP1
from machine import ZaxxonPort
from paths import ROOT, build_dir
import cover

BUILD = build_dir('zaxxon')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('frames', nargs='?', type=int, default=3000)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--quiet', action='store_true')
    ap.add_argument('--tag', default='zaxxon_sim', help='the build in run/<tag> (build.py --sim --tag)')
    args = ap.parse_args()
    run = ROOT / 'run' / args.tag
    s = Sim(str(run / 'ZAXXON.PRG'), run_dir=run)
    s.mem.set_trace_mode(False)
    sym = {k: v + s.base for k, v in s.symbols(BUILD / (args.tag + '.map')).items()}
    mem, cpu = s.mem, s.cpu
    mem.w16(sym['render_frame'], 0x4e75)
    wait, done = sym['sim_wait'], sym['sim_frame_done']
    bad = {sym['z80_badpc'], sym['z80_badpc'] + 4}
    a6 = sym['g_block'] + 0x8000

    def addr(a):
        return a6 + (a if a < 0x8000 else a - 0x10000)

    m = ZaxxonPort(*cover.dsw(args.seed))
    m.cpu.afmask = 0xc1
    for a, v in ((0x7F00, 0), (0x7F01, 0), (0x7F02, m.dsw02), (0x7F03, m.dsw03), (0x7F04, 0)):
        mem.w8(addr(a), v)
    rnd = random.Random(args.seed)
    merged = set()
    for line in (BUILD / 'code_main.s').read_text().splitlines():
        hit = re.match(r'^Z([0-9A-F]{4}):\t\t; push .* \(merged\)', line)
        if hit:
            merged.add(int(hit[1], 16))
    dead, site = set(), [0]
    step0, write0 = m.cpu.step, m.cpu.wr8

    def ref_step():
        site[0] = m.cpu.pc
        return step0()

    def ref_write(a, v):
        (dead.add if site[0] in merged else dead.discard)(a)
        return write0(a, v)

    m.cpu.step, m.cpu.wr8 = ref_step, ref_write
    cycles = [0]

    def run_to(targets):
        total = 0
        while total < 400_000_000:
            total += cpu.execute(2000).cycles
            pc = cpu.r_pc()
            if pc in targets:
                cycles[0] += total
                return pc
            if pc in bad or s.terminated:
                raise RuntimeError('CPU stopped at %06x, d7=%08x, log=%s' % (pc - s.base, cpu.r_reg(R.D7), s.log[-3:]))
            if pc == TRAP1:
                s.gemdos()
        raise RuntimeError('CPU timeout at %06x' % (cpu.r_pc() - s.base))

    def resume():
        sp = cpu.r_reg(R.A7)
        cpu.w_pc(mem.r32(sp))
        cpu.w_reg(R.A7, sp + 4)

    def compare(f):
        sp = m.cpu.sp
        for lo, hi, src in ((0x6000, 0x7000, m.ram), (0x8000, 0x8400, m.videoram), (0xA000, 0xA100, m.spriteram)):
            want = bytes(src)
            got = bytes(mem.r_block(addr(lo), hi - lo))
            diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and lo + i not in dead and
                    not (sp - 64 <= lo + i < sp)]
            if diff:
                raise RuntimeError('frame %d: %d RAM differences, ref pc %04x %s' % (
                    f, len(diff), m.cpu.pc, [(hex(a), hex(got[a - lo]), hex(want[a - lo])) for a in diff[:12]]))
        latch = [mem.r8(addr(0xFFF0 + i)) & 1 for i in range(4)] + [mem.r8(addr(0xFFF8 + i)) & 1 for i in range(4)]
        if latch != m.latch2:
            raise RuntimeError('frame %d: U56 %s, reference %s' % (f, latch, m.latch2))
        pos = mem.r8(addr(0xFFF8)) | ((mem.r8(addr(0xFFF9)) & 7) << 8)
        if pos != m.bg_position:
            raise RuntimeError('frame %d: background position %03x, reference %03x' % (f, pos, m.bg_position))
        ppi = [mem.r8(addr(0xFF3C + i)) for i in range(3)]
        if ppi != m.ppi[:3]:
            raise RuntimeError('frame %d: 8255 ports %s, reference %s' % (f, ppi, m.ppi[:3]))
        coins = mem.r8(sym['coin_status'])
        want = (m.coin_status[0] << 5) | (m.coin_status[1] << 6) | (m.coin_status[2] << 7)
        if coins != want:
            raise RuntimeError('frame %d: coin latches %02x, reference %02x' % (f, coins, want))

    last = [None]

    def rows(f):
        now = bytes(mem.r_block(addr(0x8000), 0x400))
        marks = bytes(mem.r_block(sym['cell_dirty'], 1024))
        listed = sorted(mem.r16(sym['cell_list'] + 2 * k) for k in range((mem.r32(sym['cell_ptr']) - sym['cell_list']) // 2))
        if listed != sorted(i for i in range(1024) if marks[i]):
            raise RuntimeError('frame %d: cell_list and cell_dirty disagree' % f)
        if last[0] is not None and not mem.r8(sym['tiles_all']):
            for i in range(0x400):
                if now[i] != last[0][i] and not marks[i]:
                    raise RuntimeError('frame %d: %04x changed, its cell not listed (a writer missing in gen.py)' % (
                        f, 0x8000 + i))
        last[0] = now
        for i in range(1024):
            mem.w8(sym['cell_dirty'] + i, 0)
        mem.w32(sym['cell_ptr'], sym['cell_list'])
        mem.w8(sym['tiles_all'], 0)

    run_to({wait})
    m.frame = -1
    m.run_to_idle()
    m.booted = True
    m.frame = 0
    compare(-1)
    rows(-1)
    state = {'two': args.seed == 10, 'nocoin': args.seed == 13}
    cycles[0] = 0
    keys = [0]
    for f in range(args.frames):
        inp = cover.inputs(f, rnd, state)
        m.set_inputs(**inp)
        # the runtime's inputs: SW00, SW01, the start keys and the coin keys' edges (as the VBL makes them)
        mem.w8(addr(0x7F00), m.sw00)
        mem.w8(addr(0x7F01), m.sw01)
        mem.w8(sym['sw100_keys'], m.sw100)
        k = (1 if inp.get('coin') else 0) | (2 if inp.get('coin2') else 0)
        presses = k & ~keys[0]
        keys[0] = k
        st = mem.r8(sym['coin_status'])
        for n in range(2):
            if presses & (1 << n) and mem.r8(addr(0xC000 + n)) & 1:
                st |= 0x20 << n
        mem.w8(sym['coin_status'], st)
        mem.w8(addr(0x7F04), (m.sw100 & 0x1F) | st)
        before = bytes(m.ram)
        cover.cheats(args.seed, f, m)
        for i in range(0x1000):
            if before[i] != m.ram[i]:
                mem.w8(addr(0x6000 + i), m.ram[i])
        mem.w8(sym['vbl_pending'], 1)
        m.frame = f
        m.run_frame_port()
        resume()
        if run_to({done, sym['sim_render_start']}) != done:
            resume()
            run_to({done})
        compare(f)
        resume()
        run_to({wait})
        rows(f)
        if f % 1000 == 999 and not args.quiet:
            print('%d frames exact (position %03x)' % (f + 1, m.bg_position), flush=True)
    print('PASS: %d frames (seed %d), RAM, video and sprite RAM, U56, the 8255 and the coin latches exact; every '
          'video RAM change marked' % (args.frames, args.seed))
    print('68000 cycles a frame (the logic, no drawing; Musashi): %d' % (cycles[0] // args.frames))


if __name__ == '__main__':
    main()
