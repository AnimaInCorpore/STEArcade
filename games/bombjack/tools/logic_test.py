"""Frame by frame: the translated program (run/bombjack_sim, Musashi) against the reference's port schedule
(machine.BombJackPort.run_frame_port) through attract, coin, start and play.

    python logic_test.py [frames] [--seed N]      (seeds as ref/cover.py: cheats, DIP switches)

Compared every frame: the RAM $8000-$8FFF (the five tasks' stacks too; the 64 bytes below the running SP and below
each task's saved SP ($8004 + 2 n) are left out: a merged `push rr; pop rr'` does not write them, nor bytes only such a
push would have written), the video and colour RAM $9000-$97FF, the sprite RAM $9800-$987F, the palette RAM
$9C00-$9CFF, the background latch ($9E00 & $1F), the sprite control latches ($9A00 / $9A01 & 15), the NMI enable
($B000 bit 0), the sound commands of the frame.  Every changed video / colour RAM cell must be listed (gen.py
tile_marks: cell_list / cell_dirty) and every palette change marked (pal_dirty).  Reports the 68000 cycles of the
logic a frame (Musashi; the drawing is switched off: render_frame returns at once).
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
from machine import BombJackPort
from paths import ROOT, build_dir
import cover

BUILD = build_dir('bombjack')
IN_P1, IN_P2, IN_SYSTEM, IN_SW1, IN_SW2 = 0xB100, 0xB101, 0xB102, 0xB104, 0xB105
RAM = ((0x8000, 0x9000), (0x9000, 0x9800), (0x9800, 0x9880), (0x9C00, 0x9D00))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('frames', nargs='?', type=int, default=3000)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--quiet', action='store_true')
    ap.add_argument('--tag', default='bombjack_sim', help='the build in run/<tag> (build.py --sim --tag)')
    args = ap.parse_args()
    run = ROOT / 'run' / args.tag
    s = Sim(str(run / 'BOMBJACK.PRG'), run_dir=run)
    s.mem.set_trace_mode(False)
    sym = {k: v + s.base for k, v in s.symbols(BUILD / (args.tag + '.map')).items()}
    mem, cpu = s.mem, s.cpu
    mem.w16(sym['render_frame'], 0x4e75)
    wait, done = sym['sim_wait'], sym['sim_frame_done']
    bad = {sym['z80_badpc'], sym['z80_badpc'] + 4}
    if 'snd_badpc' in sym:
        bad |= {sym['snd_badpc'] + 4}
    a6 = sym['g_block'] + 0x8000

    def addr(a):
        return a6 + (a if a < 0x8000 else a - 0x10000)

    m = BombJackPort(*cover.dsw(args.seed))
    m.cpu.afmask = 0xc1
    for a, v in ((IN_P1, 0), (IN_P2, 0), (IN_SYSTEM, 0xF0), (IN_SW1, m.sw1), (IN_SW2, m.sw2)):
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
        while total < 800_000_000:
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

    snd = [0]

    def skipped():
        """the dead stack bytes: the kernel's stack ($8F80-$8FFF) below SP (all of it while a task runs: the NMI
        reloads SP); each task's 128 bytes below its top ($007A table: $8F80, $8F00 ... $8D80): all of them when the
        task is not suspended (its state $800E + n bit 7 clear), else below its saved SP ($8004 + 2 n), and the running
        task's below SP"""
        sp = m.cpu.sp
        out = set(range(0x8F80, sp if 0x8F80 <= sp <= 0x9000 else 0x9000))
        for k in range(5):
            top = 0x8F80 - 0x80 * k
            if top - 0x80 < sp <= top:
                low = sp
            elif m.mem[0x800E + k] & 0x80:
                low = m.mem[0x8004 + 2 * k] | m.mem[0x8005 + 2 * k] << 8
                low = min(max(low, top - 0x80), top)
            else:
                low = top
            out |= set(range(top - 0x80, low))
        return out

    def compare(f):
        skip = skipped()
        for lo, hi in RAM:
            want = bytes(m.mem[lo:hi])
            got = bytes(mem.r_block(addr(lo), hi - lo))
            diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and lo + i not in dead and lo + i not in skip]
            if diff:
                raise RuntimeError('frame %d: %d RAM differences, ref pc %04x %s' % (
                    f, len(diff), m.cpu.pc, [(hex(a), hex(got[a - lo]), hex(want[a - lo])) for a in diff[:12]]))
        latches = (mem.r8(addr(0x9E00)) & 0x1F, mem.r8(addr(0x9A00)) & 15, mem.r8(addr(0x9A01)) & 15,
                   mem.r8(addr(0xB000)) & 1)
        if latches != (m.bg, m.ctrl[0], m.ctrl[1], int(m.nmi_on)):
            raise RuntimeError('frame %d: latches %s, reference %s' % (f, latches, (m.bg, *m.ctrl, int(m.nmi_on))))
        head = mem.r8(sym['snd_head'])
        got = [mem.r8(sym['snd_ring'] + ((snd[0] + i) & 255)) for i in range((head - snd[0]) & 255)]
        want = [v for fr, v in m.sound_log if fr == f]
        if got != want:
            raise RuntimeError('frame %d: sound commands %s, reference %s' % (f, got, want))
        snd[0] = head

    last = [None, None]

    def rows(f):
        now = bytes(mem.r_block(addr(0x9000), 0x800))
        pal = bytes(mem.r_block(addr(0x9C00), 0x100))
        marks = bytes(mem.r_block(sym['cell_dirty'], 1024))
        listed = sorted(mem.r16(sym['cell_list'] + 2 * k) for k in range((mem.r32(sym['cell_ptr']) - sym['cell_list']) // 2))
        if listed != sorted(i for i in range(1024) if marks[i]):
            raise RuntimeError('frame %d: cell_list and cell_dirty disagree' % f)
        if last[0] is not None and not mem.r8(sym['tiles_all']):
            for i in range(0x800):
                if now[i] != last[0][i] and not marks[i & 0x3ff]:
                    raise RuntimeError('frame %d: %04x changed, its cell not listed (a writer missing in gen.py)' % (
                        f, 0x9000 + i))
        if last[1] is not None and pal != last[1] and not mem.r8(sym['pal_dirty']):
            raise RuntimeError('frame %d: the palette RAM changed without pal_dirty' % f)
        last[0], last[1] = now, pal
        for i in range(1024):
            mem.w8(sym['cell_dirty'] + i, 0)
        mem.w32(sym['cell_ptr'], sym['cell_list'])
        mem.w8(sym['tiles_all'], 0)
        mem.w8(sym['pal_dirty'], 0)

    run_to({wait})
    m.frame = -1
    m.run_to_hook(limit=20 * 67584)
    m.booted = True
    m.frame = 0
    compare(-1)
    rows(-1)
    state = {'two': args.seed in (10, 11)}
    cycles[0] = 0
    for f in range(args.frames):
        m.system, m.p1, m.p2 = cover.inputs(f, rnd, state)
        for a, v in zip((IN_SYSTEM, IN_P1, IN_P2), (m.system, m.p1, m.p2)):
            mem.w8(addr(a), v)
        before = bytes(m.mem[0x8000:0x9000])
        cover.cheats(args.seed, f, m, state)
        after = bytes(m.mem[0x8000:0x9000])
        for i in range(0x1000):
            if before[i] != after[i]:
                mem.w8(addr(0x8000 + i), after[i])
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
            print('%d frames exact (background %02X)' % (f + 1, m.bg), flush=True)
    print('PASS: %d frames (seed %d), RAM, sprite and palette RAM, latches, sound commands exact; every video RAM and '
          'palette change marked' % (args.frames, args.seed))
    print('68000 cycles a frame (the logic, no drawing; Musashi): %d' % (cycles[0] // args.frames))


if __name__ == '__main__':
    main()
