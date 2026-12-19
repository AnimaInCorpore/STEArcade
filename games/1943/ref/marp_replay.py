"""A MARP recording through 1943: the reference follows it in the recording MAME's schedule, and the translated program
is checked in lock-step from states of the recorded game (cut and compare).

    python ref/marp_replay.py ref [--rec R.zip] [--frames N] [--shift 0] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut <S.npz> [--rec R.zip] [--lockstep 600] [--first i] [--count n]

The recording: engine/marp.py RECORDINGS['1943'] (assets/roms/marp/1943/: WolfMAME 0.155, MAMEINP 3.5) unless --rec
names another.  Its five ports are 0.155's driver order (insertion): SYSTEM, P1, P2, DSWA, DSWB ($F8, $FF).

`ref` (docs/marp.md): `Mame155`, the reference board (tools/machine.py) as MAME 0.155 ran 1943: the Z80 at 6 MHz (24 MHz
/ 4), its registers as MAME starts them (SP 0, F = Z, IX = IY = $FFFF: pushed unset), one held IRQ a frame at the
vertical blank (irq0_line_hold, not today's lines 144 and 240), SYSTEM as recorded (bit 3, the VBLANK input, is
IPT_SPECIAL without a handler there: always 1), and the protection as 0.155 simulated it: c1943_protection_r answers the
last value written to $C807 at once from a table (the i8751 was not dumped yet; today's driver and the port run its
firmware, which answers at its next INT1).  MAME's schedule to the attosecond: vertical blank n at n * FP (FP = 10**18
// 60, vertical blank 0 at time 0), and the CPU's timeslice to it ends at the first instruction end at or past whole
cycle n * FP // (10**18 // 6,000,000); an interrupt is not taken right after EI, not even across a timeslice's end
(m_after_ei).  Frame n runs from vertical blank n (the recording's frame n of inputs; the IRQ held, but for frame 0) to
vertical blank n + 1 (--shift 0).  Checked against WolfMAME 0.169 (1943's timing as in 0.155) playing the recording
(F030Arcade scripts/mame_inp_dump.py, its frame hook 120 frames late: -autoboot_delay): its debugger's trace
(totalcycles at every instruction) equal in about the first 300 frames, and RAM $E000-$EFFF equal at every frame end
120-4119.  It prints the stage ($E450) and score (eight digits at $E110-$E117) now and then and at the end the score
against the listed one (marp.listed_score).  With --snaps it keeps a snapshot about every --every frames: the first
frame end from there whose foreground is idle (the scheduler's scan $00B6-$00D4, SP $EF80, $EF86 clear, no task at $EF80
ready, no IRQ held) - video RAM, RAM, the buffered sprites, the latches, the protection's last command.

`cut`: the translated program (run/1943_sim, Musashi; logic_test.py's build, the i8751 firmware translated) and the
port's reference (machine.Game1943 in port mode: IRQs at lines 144 and 240, the firmware's INT1 between) boot together;
at each snapshot both get its state (their Z80 registers stay their own: the scan reloads every register it uses; the
i8751's RAM stays the boot's on both, its command and reply are the snapshot's) and run --lockstep arcade frames with
the recording's inputs from there, compared every frame as logic_test.py compares them (video RAM, RAM, the buffered
sprites, the latches, the i8751's RAM and reply, every character RAM change marked).
"""
from pathlib import Path
import argparse
import json
import re
import sys
import time

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
import marp  # noqa: E402
from machine import Game1943  # noqa: E402

SET = '1943'
SCORE, STAGE = 0xE110, 0xE450       # (the score: eight digits, a byte each)
TASKS = 0xEF80                      # the scheduler's 16 tasks, 8 bytes each: ready when the first is 4 or more
FP = 10 ** 18 // 60                 # the frame period (attoseconds, HZ_TO_ATTOSECONDS(60)): vertical blank n at n * FP

# MAME 0.155 c1943_protection_r: "This data comes from a table at $21a containing 64 entries"
PROT = {0x24: 0x1d, 0x60: 0xf7, 0x01: 0xac, 0x55: 0x50, 0x56: 0xe2, 0x2a: 0x58, 0xa8: 0x13, 0x22: 0x3e, 0x3b: 0x5a,
        0x1e: 0x1b, 0xe9: 0x41, 0x7d: 0xd5, 0x43: 0x54, 0x37: 0x6f, 0x4c: 0x59, 0x5f: 0x56, 0x3f: 0x2f, 0x3e: 0x3d,
        0xfb: 0x36, 0x1d: 0x3b, 0x27: 0xae, 0x26: 0x39, 0x58: 0x3c, 0x32: 0x51, 0x1a: 0xa8, 0xbc: 0x33, 0x30: 0x4a,
        0x64: 0x12, 0x11: 0x40, 0x33: 0x35, 0x09: 0x17, 0x25: 0x04}


class Mame155(Game1943):
    """machine.Game1943 as MAME 0.155 runs 1943 (the module's description)"""
    CLOCK = 6_000_000

    def __init__(self):
        super().__init__()
        self.prot = 0
        c = self.cpu                    # MAME's Z80 as z80_device::device_start leaves it: SP 0, F = Z, IX = IY = $FFFF
        c.sp, c.f, c.ix, c.iy = 0, 0x40, 0xFFFF, 0xFFFF   # (the interrupt handlers push them unset)

    def rd8(self, addr):
        if addr == 0xC000:
            return self.inputs[0]
        if addr == 0xC007:
            return PROT.get(self.prot, 0)
        return Game1943.rd8(self, addr)

    def wr8(self, addr, value):
        if addr == 0xC807:
            self.prot = value
        else:
            Game1943.wr8(self, addr, value)

    def step(self):
        c = self.cpu
        if self.pending_irq and not c.ei_delay and c.irq():
            self.pending_irq = False
            self.irq_count += 1
        c.ei_delay = False
        c.step()

    def run_to(self, t):
        """the CPU's timeslices to time t (attoseconds): it runs while its whole cycles (MAME's attoseconds per cycle,
        10**18 // clock) fall short of t; the last instruction may overrun"""
        target = t // (10 ** 18 // self.CLOCK)
        while self.cpu.cycles < target:
            self.step()

    def run_frame(self):
        if self.frame:
            self.pending_irq = True
        self.run_to((self.frame + 1) * FP)
        self.frame += 1


def digits(b):
    return int(''.join('%d' % v for v in b), 10) if all(v < 10 for v in b) else -1


def inputs(rec):
    return (rec.ports[:, :5] & 0xFF).astype(np.uint8)


def idle(m):
    c = m.cpu
    return (0x00B6 <= c.pc <= 0x00D4 and c.sp == TASKS and not m.pending_irq and m.mem[0xEF86] == 0 and
            all(m.mem[TASKS + 8 * i] < 4 for i in range(16)))


def state(m):
    return np.frombuffer(bytes(m.mem[0xD000:0xD805]) + bytes(m.mem[0xE000:0x10000]) + bytes(m.sprites) +
                         bytes([m.control, m.layers, m.bank, m.prot]), np.uint8)


def run_ref(a):
    rec = marp.load(a.recording)
    p = inputs(rec)
    frames = min(a.frames or rec.frames - max(a.shift, 0), rec.frames - max(a.shift, 0))
    m = Mame155()
    m.inputs[:] = (int(v) for v in p[0, :5])
    best, top_stage, snaps, next_snap = 0, 0, [], a.every
    t0 = time.monotonic()
    for f in range(frames):
        g = f + a.shift
        if g >= 0:
            m.inputs[:] = (int(v) for v in p[g, :5])
        m.run_frame()
        s = digits(m.mem[SCORE:SCORE + 8])
        best = max(best, s)
        top_stage = max(top_stage, m.mem[STAGE])
        if a.snaps and f >= next_snap and idle(m):
            snaps.append((f, state(m)))
            next_snap = f + a.every
            np.savez_compressed(a.snaps.with_name(a.snaps.stem + '.tmp.npz'), frame=np.array([x[0] for x in snaps]),
                                state=np.array([x[1] for x in snaps]))
            a.snaps.with_name(a.snaps.stem + '.tmp.npz').replace(a.snaps)
        if f % a.print_every == 0 or f == frames - 1:
            print(json.dumps(dict(frame=f, stage=m.mem[STAGE], score=s, best=best,
                                  frames_per_s=round(f / max(time.monotonic() - t0, 1e-3)))), flush=True)
    listed = marp.listed_score(a.recording)
    print(json.dumps(dict(recording=Path(a.recording).name, shift=a.shift, frames=frames, of=rec.frames,
                          listed_score=listed, best_score=best, top_stage=top_stage,
                          followed=best == listed if listed else None, snapshots=len(snaps),
                          seconds=round(time.monotonic() - t0))), flush=True)


class Lockstep:
    """logic_test.py's driver: the sim build and the port's reference, booted together, compared every frame."""

    def __init__(self, prg, run, mapfile, code):
        from machine68k import Register as R
        from sim import Sim, TRAP1
        self.R, self.TRAP1 = R, TRAP1
        self.s = s = Sim(str(prg), ram_kib=16384, run_dir=run)
        s.mem.set_trace_mode(False)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(mapfile).items()}
        self.mem, self.cpu = s.mem, s.cpu
        self.mem.w16(sym['render_frame'], 0x4E75)
        self.stops = {sym[n]: n for n in ('sim_wait', 'sim_frame_done', 'z80_badpc')}
        self.block = sym['g_block']
        self.ref = ref = Game1943()
        ref.cpu.afmask = 0xC1                         # (push / pop af: the translation keeps S Z C)
        lines = code.read_text().splitlines()
        merged = {int(h[1], 16) for h in (re.match(r'^Z([0-9A-F]{4,5}):\t\t; push .* \(merged\)', l) for l in lines)
                  if h}
        merged |= {int(l[1:l.index(':')], 16) for l, n in zip(lines, lines[1:])
                   if re.match(r'^Z[0-9A-F]{4,5}:', l) and n.strip() == '; (inline)'}
        self.dead, site = set(), [0]
        step0, write0 = ref.cpu.step, ref.cpu.wr8

        def ref_step():
            pc = ref.cpu.pc
            site[0] = 0x10000 + ref.bank * 0x4000 + pc - 0x8000 if 0x8000 <= pc < 0xC000 else pc
            return step0()

        def ref_write(a_, v):
            (self.dead.add if site[0] in merged else self.dead.discard)(a_)
            return write0(a_, v)

        ref.cpu.step, ref.cpu.wr8 = ref_step, ref_write
        ref.scanline = 16
        ref.run_to_idle()
        ref.booted = True
        if self.run_to_stop() != 'sim_wait':
            raise RuntimeError('the 68000 did not reach its idle point in the boot')
        self.compare(-1)
        self.last_text = None
        self.frame = 0

    def z80(self, a):
        return self.block + a - 0x8000

    def run_to_stop(self):
        cpu, used = self.cpu, 0
        while used < 400_000_000:
            used += cpu.execute(2000).cycles
            pc = cpu.r_pc()
            if pc in self.stops:
                return self.stops[pc]
            if pc == self.TRAP1:
                self.s.gemdos()
            if self.s.terminated or pc == 0x600:
                raise RuntimeError('the runtime terminated at %06x: %s' % (pc, self.s.log[-3:]))
        raise RuntimeError('the 68000 exceeded its budget')

    def resume(self):
        sp = self.cpu.r_reg(self.R.A7)
        self.cpu.w_pc(self.mem.r32(sp))
        self.cpu.w_reg(self.R.A7, sp + 4)

    def compare(self, f):
        ref, mem, sym = self.ref, self.mem, self.sym
        for name, lo, hi in (('video RAM', 0xD000, 0xD805), ('RAM', 0xE000, 0x10000)):
            got, want = mem.r_block(self.z80(lo), hi - lo), ref.mem[lo:hi]
            d = [lo + i for i in range(hi - lo) if got[i] != want[i] and lo + i not in self.dead]
            if d:
                raise RuntimeError('frame %d: %s differs in %d bytes, first %s' % (
                    f, name, len(d), ['%04X got %02X want %02X' % (x, got[x - lo], want[x - lo]) for x in d[:8]]))
        got = mem.r_block(sym['g_sprites'], 512)
        want = bytes(b for o in range(0, 4096, 32) for b in ref.sprites[o:o + 4])
        if got != want:
            raise RuntimeError('frame %d: the sprite buffer differs at entry %d' % (
                f, next(i for i in range(512) if got[i] != want[i]) // 4))
        for name, want in (('g_bank', ref.bank), ('g_control', ref.control), ('g_layers', ref.layers),
                           ('g_mcu_response', ref.mcu.response), ('mcu_command', ref.mcu.command)):
            if mem.r8(sym[name]) != want:
                raise RuntimeError('frame %d: %s %02X, reference %02X' % (f, name, mem.r8(sym[name]), want))
        got = mem.r_block(sym['mcu_ram'], 256)
        if got != ref.mcu.ram:
            i = next(i for i in range(256) if got[i] != ref.mcu.ram[i])
            raise RuntimeError('frame %d: i8751 RAM %02X: %02X, reference %02X' % (f, i, got[i], ref.mcu.ram[i]))

    def cut(self, st, dswa, dswb):
        """both sides get the snapshot's video RAM, RAM, buffered sprites, latches and protection command"""
        ref, mem, sym = self.ref, self.mem, self.sym
        vid, ram = bytes(st[:0x805]), bytes(st[0x805:0x805 + 0x2000])
        spr = bytes(st[0x2805:0x3805])
        control, layers, bank, prot = (int(v) for v in st[0x3805:0x3809])
        ref.mem[0xD000:0xD805], ref.mem[0xE000:0x10000] = vid, ram
        mem.w_block(self.z80(0xD000), vid)
        mem.w_block(self.z80(0xE000), ram)
        ref.sprites[:] = spr
        mem.w_block(sym['g_sprites'], bytes(b for o in range(0, 4096, 32) for b in spr[o:o + 4]))
        ref.control, ref.layers, ref.bank = control, layers, bank
        mem.w8(sym['g_control'], control)
        mem.w8(sym['g_layers'], layers)
        mem.w8(sym['g_bank'], bank)
        mem.w8(sym['g_bank4'], bank * 4)
        tabs = sym['bank_tabs']
        mem.w32(sym['g_winbase'], mem.r32(tabs + 4 * bank))
        mem.w32(sym['g_wdispatch'], mem.r32(tabs + 32 + 4 * bank))
        ref.mcu.command, ref.mcu.response = prot, PROT.get(prot, 0)
        mem.w8(sym['mcu_command'], prot)
        mem.w8(sym['g_mcu_response'], ref.mcu.response)
        ref.inputs[3:5] = [dswa, dswb]
        mem.w8(sym['g_inputs'] + 3, dswa)
        mem.w8(sym['g_inputs'] + 4, dswb)
        mem.w_block(sym['chr_blocks'], bytes(64))
        self.last_text = None
        self.dead.clear()

    def step(self, sys_in, p1, p2):
        ref, mem, sym = self.ref, self.mem, self.sym
        ref.inputs[:3] = [sys_in, p1, p2]
        vbl = mem.r8(sym['g_inputs']) & 8
        mem.w8(sym['g_inputs'], sys_in & ~8 | vbl)
        mem.w8(sym['g_inputs'] + 1, p1)
        mem.w8(sym['g_inputs'] + 2, p2)
        f = self.frame
        ref.run_frame_port()
        mem.w8(sym['vbl_pending'], 1)
        self.resume()
        stop = self.run_to_stop()
        if stop != 'sim_frame_done':
            raise RuntimeError('frame %d: stopped at %s, target %04X' % (f, stop, mem.r16(sym['g_dispatch_pc'])))
        self.compare(f)
        text = bytes(ref.mem[0xD000:0xD800])
        marks = mem.r_block(sym['chr_blocks'], 64)
        if self.last_text is not None:
            for i in range(2048):
                if text[i] != self.last_text[i] and not marks[i >> 5]:
                    raise RuntimeError('frame %d: %04X changed without its mark in chr_blocks' % (f, 0xD000 + i))
        self.last_text = text
        mem.w_block(sym['chr_blocks'], bytes(64))
        self.resume()
        if self.run_to_stop() != 'sim_wait':
            raise RuntimeError('frame %d: the foreground did not idle' % f)
        self.frame += 1


def run_cut(a):
    from paths import ROOT, build_dir
    rec = marp.load(a.recording)
    p = inputs(rec)
    z = np.load(a.snaps)
    frames, states = z['frame'], z['state']
    last = len(frames) if a.count is None else min(len(frames), a.first + a.count)
    run = ROOT / 'run' / a.tag
    ls = Lockstep(run / '1943.PRG', run, build_dir('1943') / (a.tag + '.map'), build_dir('1943') / 'code_1943.s')
    t0, done, stages = time.monotonic(), 0, set()
    for k in range(a.first, last):
        c = int(frames[k])
        ls.cut(states[k], int(p[c, 3]), int(p[c, 4]))
        stages.add(int(ls.ref.mem[STAGE]))
        n = min(a.lockstep, rec.frames - c - 1 - a.shift)
        for j in range(n):
            try:
                ls.step(*(int(v) for v in p[c + 1 + j + a.shift, :3]))
            except RuntimeError as e:
                raise SystemExit('snapshot %d (recording frame %d), frame %d after the cut: %s' % (k, c, j, e))
        done += n
        print(json.dumps(dict(snapshot=k, frame=c, stage=int(ls.ref.mem[STAGE]), lockstep=n, exact=True)), flush=True)
    print('PASS: %d snapshots (%d-%d, stages %s), %d frames in lock-step; video RAM, RAM, sprite buffer, latches, '
          'i8751 RAM and reply exact, every character RAM change marked (%d s)' % (
              last - a.first, a.first, last - 1, sorted(stages), done, time.monotonic() - t0))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('ref', help='the reference in MAME 0.155\'s schedule through the recording')
    r.add_argument('--rec', dest='recording', default=str(marp.recording_path(SET)))
    r.add_argument('--frames', type=int)
    r.add_argument('--shift', type=int, default=0, help='frame n gets recording frame n + shift')
    r.add_argument('--every', type=int, default=3000, help='a snapshot about every n frames')
    r.add_argument('--print-every', type=int, default=6000)
    r.add_argument('--snaps', type=Path, help='keep the snapshots (.npz)')
    c = sub.add_parser('cut', help='the translated program in lock-step from the snapshots')
    c.add_argument('snaps', type=Path)
    c.add_argument('--rec', dest='recording', default=str(marp.recording_path(SET)))
    c.add_argument('--shift', type=int, default=0, help='as `ref` ran')
    c.add_argument('--lockstep', type=int, default=600, help='frames after each cut')
    c.add_argument('--first', type=int, default=0)
    c.add_argument('--count', type=int)
    c.add_argument('--tag', default='1943_sim', help='the build in run/<tag> (build.py --sim)')
    a = ap.parse_args()
    (run_ref if a.cmd == 'ref' else run_cut)(a)


if __name__ == '__main__':
    main()
