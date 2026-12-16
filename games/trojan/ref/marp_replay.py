"""A MARP recording through Trojan: the reference plays it in MAME's schedule, and the translated program is checked
in lock-step from states of the recorded game (cut and compare).

    python ref/marp_replay.py ref [--rec R.zip] [--schedule 0.169|today] [--frames N] [--shift 0] [--every 500]
                                  [--snaps S.npz]
    python ref/marp_replay.py cut <S.npz> [--rec R.zip] [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['trojanr'] (assets/roms/marp/trojanr/: MAME 0.36b5, 16 u16 ports a frame)
unless --rec names another.  Its ports 0-4 are IN0, IN1, IN2, DSW0, DSW1 = $F808-$F80C (SERVICE, P1, P2, $FC at
$F80B, $FF at $F80C): 0.169's ports in its insertion order (SERVICE, P1, P2, DSWA at $F80B, DSWB at $F80C) and their
defaults; today's driver names the two switches the other way round (DSWB at $F80B).  The reference's `inputs` are
$F808-$F80C in the same order.

`ref` (docs/marp.md): the recording's MAME, 0.36b5, is not in the local MAME history (the git clone starts at 0.121),
so its schedule is not known.  --schedule 0.169 (the default): `Mame169`, machine.Trojan as MAME 0.169 runs trojanr:
the Z80 at 3 MHz (12 MHz / 4), a 60 Hz screen of 256 lines, at each frame update (n / 60 s: the recording's frame n
of inputs) the sprite buffer copied (vblank_copy_rising) and, when bit 3 of $F80E is set, a held RST 10h
(lwings_interrupt, $D7: the NMI's handler at $0010); no IRQ at line 128, no DMA ($F808 writes are a watchdog), the
slices of today's MAME scheduler (machine.Trojan.run_until).  Checked against WolfMAME 0.169 playing the recording
(converted to MAMEINP 3.5 with 0.169's frame times, the ports as the defaults, digital 0; F030Arcade
scripts/mame_inp_dump.py, its frame hook 120 frames late): frames 120-2999 equal in $C000-$DFFF but the stack
($CF00-$CFFF).  --schedule today: machine.Trojan.run_frame, today's driver (the port's reference: 3 MHz, 282 lines,
the NMI at line 248, the IRQ at line 128, the sprite DMA), recording frame n + 1 driving frame n (--shift 1).  It prints
the lives and score now and then and at the end the score (BCD $CE91-$CE93, shown with a trailing 0) against the
listed one (MARP's: marp.listed_score).  With --snaps it keeps a snapshot about every --every frames: the first frame
end from there that finds the foreground in its idle loop ($0491-$04A3, $A000-$A005: `ei / call $0498 / jp $0491`,
the queue check) with the task queue empty and the frame interrupt enabled - RAM $C000-$EFFF, the palette, the scroll
registers, $F80E and the sprite buffer, where the loop's SP at $0491 is the boot's ($D000).

`cut`: the translated program (run/<tag>, Musashi; logic_test.py's build) and the port's reference
(machine.TrojanPort) boot together; at each snapshot both get its RAM, palette, registers, $F80E (the ROM bank) and
sprite buffer (their registers stay their own, equal from the boot: the idle loop holds nothing in them, the NMI
handler writes $F80E from $C03B before any banked access) and run --lockstep arcade frames with the recording's
inputs from there, compared every frame as logic_test.py compares them (RAM, palette, registers, $F80E, the sprite
buffer, the SP, every video RAM / palette change flagged).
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
from machine import Trojan, TrojanPort, IDLE_PC, QUEUE  # noqa: E402

FP169 = 10 ** 18 // 60                      # MAME 0.169's frame period (attoseconds): the frame updates' times

SET = 'trojanr'
SCORE, LIVES = 0xCE91, 0xCDA0
# the idle loop: $0491 ei, $0492 call $0498, $0495 jp $0491; $0498-$04A3 (bank 0, jp $A000), $A000-$A005 the queue check
LOOP_TOP = (0x0491, 0x0492, 0x0495)
LOOP_CALLED = (0x0498, 0x049B, 0x049D, 0x04A0, 0x04A3, 0xA000, 0xA003, 0xA004, 0xA005)
RAM = (0xC000, 0xF000)
LOOP_SP = 0xD000                    # the idle loop's SP at $0491 (the boot's; the attract mode's waits enter it deeper)


class Mame169(Trojan):
    """machine.Trojan as MAME 0.169 runs trojanr (the module's description)"""

    def wr(self, a, v):
        if a in (0xF808, 0xF809, 0xF80C, 0xF80D):
            return                              # (a watchdog, unmapped, the two sound latches: not the main board's)
        if a == 0xF80E:
            self.bankreg = v
            self.regs["flip"] = not v & 1
            self.bank = v >> 1 & 3
            self.nmi_mask = v >> 3 & 1
            return
        Trojan.wr(self, a, v)

    def irq_ack(self):
        self.cpu.set_input("irq", 0)            # HOLD_LINE: released by the acknowledge
        return 0xD7                             # RST 10h

    def run_frame(self):
        """from frame update n (the caller set recording frame n's inputs) to update n + 1"""
        if self.frame:
            self.sprites[:] = self.mem[0xDE00:0xDF80]
            if self.nmi_mask:
                self.cpu.set_input("irq", 1)
        self.run_until((self.frame + 1) * FP169)
        self.frame += 1


def bcd(b):
    return int('%02x%02x%02x' % tuple(b), 10) * 10 if all(v >> 4 < 10 and v & 15 < 10 for v in b) else -1


def inputs(rec):
    return (rec.ports[:, :5] & 0xFF).astype(np.uint8)


def idle_sp(m):
    """the SP the idle loop has at $0491 when the frame ends there with the task queue empty, else None"""
    pc, sp = m.cpu.PC, m.cpu.SP
    if not m.nmi_mask or m.mem[m.mem[QUEUE] | m.mem[QUEUE + 1] << 8] != 0xFF:
        return None
    if pc in LOOP_TOP:
        return sp
    if pc in LOOP_CALLED and (pc < 0x8000 or m.bank == 0):
        return (sp + 2) & 0xFFFF
    return None


def run_ref(a):
    rec = marp.load(a.recording)
    p = inputs(rec)
    frames = min(a.frames or rec.frames - max(a.shift, 0), rec.frames - max(a.shift, 0))
    m = (Mame169 if a.schedule == '0.169' else Trojan)(int(p[0, 4]), int(p[0, 3]))
    best, lost, lives = 0, [], 0
    snaps, next_snap = [], a.every
    t0 = time.monotonic()
    for f in range(frames):
        g = max(f + a.shift, 0)
        m.inputs[:] = (int(v) for v in p[g, :5])
        m.run_frame()
        s = bcd(m.mem[SCORE:SCORE + 3])
        best = max(best, s)
        if m.mem[LIVES] < lives:
            lost.append(f)
        lives = m.mem[LIVES]
        if a.snaps and f >= next_snap:
            sp = idle_sp(m)
            if sp == LOOP_SP:
                snaps.append((f, np.frombuffer(bytes(m.mem[RAM[0]:RAM[1]]) + bytes(m.pal_hi) + bytes(m.pal_lo) +
                                               bytes(m.scroll) + bytes([m.regs['scroll2x'], m.regs['image'],
                                                                        m.bankreg]) + bytes(m.sprites), np.uint8), sp))
                next_snap = f + a.every
                save_snaps(a.snaps, snaps)               # (kept as they come: `cut` can start on the first ones)
        if f % a.print_every == 0 or f == frames - 1:
            print(json.dumps(dict(frame=f, lives=m.mem[LIVES], score=s, best=best,
                                  frames_per_s=round(f / max(time.monotonic() - t0, 1e-3)))), flush=True)
    listed = marp.listed_score(a.recording)
    print(json.dumps(dict(recording=Path(a.recording).name, schedule=a.schedule, shift=a.shift, lives_lost=lost,
                          frames=frames, of=rec.frames,
                          listed_score=listed, best_score=best, followed=best == listed if listed else None,
                          snapshots=len(snaps), seconds=round(time.monotonic() - t0))), flush=True)


def save_snaps(path, snaps):
    tmp = path.with_name(path.stem + '.tmp.npz')
    np.savez_compressed(tmp, frame=np.array([s[0] for s in snaps]), state=np.array([s[1] for s in snaps]),
                        sp=np.array([s[2] for s in snaps]))
    tmp.replace(path)


class Lockstep:
    """logic_test.py's driver: the sim build and the port's reference, booted together, compared every frame."""

    def __init__(self, prg, run, mapfile, code, dswa, dswb):
        from machine68k import Register as R
        from sim import Sim, TRAP1
        self.R, self.TRAP1 = R, TRAP1
        self.s = s = Sim(str(prg), run_dir=run)
        s.mem.set_trace_mode(False)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(mapfile).items()}
        self.mem, self.cpu = s.mem, s.cpu
        self.mem.w16(sym['render_frame'], 0x4E75)
        self.stops = {sym[n]: n for n in ('sim_wait', 'sim_frame_done', 'z80_badpc')}
        self.block = sym['g_block']
        self.ref = ref = TrojanPort(dswa, dswb)
        self.mem.w8(sym['tr_dsw'], dswb)
        self.mem.w8(sym['tr_dsw'] + 1, dswa)
        merged = {int(h[1], 16) for h in (re.match(r'^Z([0-9A-F]{4,5}):\t\t; push .* \(merged\)', l)
                                          for l in code.read_text().splitlines()) if h}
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
        self.last = {}
        if self.run_to_stop() != 'sim_wait':
            raise RuntimeError('the 68000 did not reach its idle point in the boot')
        ref.run_to_idle()
        ref.booted = True
        self.compare(-1)
        self.flags(-1)
        self.frame = 0

    def z80(self, a):
        return self.block + 0x8000 + (a if a < 0x8000 else a - 0x10000)

    def run_to_stop(self):
        cpu, used = self.cpu, 0
        while used < 400_000_000:
            used += cpu.execute(2000).cycles
            pc = cpu.r_pc()
            if pc in self.stops:
                return self.stops[pc]
            if pc == self.TRAP1:
                self.s.gemdos()
            if self.s.terminated:
                raise RuntimeError('the runtime terminated at %06x: %s' % (pc, self.s.log[-3:]))
        raise RuntimeError('the 68000 exceeded its budget at %06x' % self.cpu.r_pc())

    def resume(self):
        sp = self.cpu.r_reg(self.R.A7)
        self.cpu.w_pc(self.mem.r32(sp))
        self.cpu.w_reg(self.R.A7, sp + 4)

    def sp(self):
        return (self.cpu.r_reg(self.R.A5) & 0xFFFFFF) - self.z80(0x10000) & 0xFFFF

    def compare(self, f):
        ref, mem, sym = self.ref, self.mem, self.sym
        got, want, sp = mem.r_block(self.z80(0xC000), 0x3800), ref.mem[0xC000:0xF800], ref.cpu.sp
        d = [i for i in range(len(want)) if got[i] != want[i] and not (0xCF80 <= 0xC000 + i < sp)
             and 0xC000 + i not in self.dead]
        if d:
            raise RuntimeError('frame %d: %d bytes differ, first %s' % (
                f, len(d), ['%04X got %02X want %02X' % (0xC000 + i, got[i], want[i]) for i in d[:8]]))
        regs = bytes(mem.r_block(self.z80(0xF800), 6))
        if regs != bytes(ref.mem[0xF800:0xF806]):
            raise RuntimeError('frame %d: registers %s, reference %s' % (f, regs.hex(), ref.mem[0xF800:0xF806].hex()))
        if mem.r8(sym['g_bankreg']) != ref.bankreg:
            raise RuntimeError('frame %d: $F80E %02X, reference %02X' % (f, mem.r8(sym['g_bankreg']), ref.bankreg))
        if bytes(mem.r_block(sym['tr_sprites'], 0x180)) != bytes(ref.sprites):
            raise RuntimeError('frame %d: the sprite buffer differs' % f)
        if self.sp() != sp:
            raise RuntimeError('frame %d: SP %04X, reference %04X' % (f, self.sp(), sp))

    def flags(self, f):
        mem, sym = self.mem, self.sym
        for flag, a_, size in (('fg_written', 0xE000, 0x800), ('bg_written', 0xE800, 0x800),
                               ('pal_written', 0xF000, 0x800)):
            now = bytes(mem.r_block(self.z80(a_), size))
            if flag in self.last and now != self.last[flag] and not mem.r8(sym[flag]):
                i = next(i for i in range(size) if now[i] != self.last[flag][i])
                raise RuntimeError('frame %d: %04X changed without %s' % (f, a_ + i, flag))
            self.last[flag] = now
            mem.w8(sym[flag], 0)

    def cut(self, st, sp):
        """both sides get the snapshot's RAM, palette, registers, $F80E and sprite buffer"""
        ref, mem, sym = self.ref, self.mem, self.sym
        if sp != ref.cpu.sp or self.sp() != sp:
            raise RuntimeError("the snapshot's idle SP %04X is not the boot's (%04X, %04X)"
                               % (sp, ref.cpu.sp, self.sp()))
        o = 0
        for addr, n in ((0xC000, 0x3000), (0xF000, 0x400), (0xF400, 0x400), (0xF800, 6)):
            blk = bytes(st[o:o + n])
            ref.mem[addr:addr + n] = blk
            mem.w_block(self.z80(addr), blk)
            o += n
        ref.pal_hi[:], ref.pal_lo[:] = ref.mem[0xF000:0xF400], ref.mem[0xF400:0xF800]
        ref.scroll[:] = ref.mem[0xF800:0xF804]
        ref.regs.update(scroll1x=ref.scroll[0] | ref.scroll[1] << 8, scroll1y=ref.scroll[2] | ref.scroll[3] << 8,
                        scroll2x=ref.mem[0xF804], image=ref.mem[0xF805])
        bankreg = int(st[o])
        ref._bank(bankreg)
        ref.mem[0xF80E] = bankreg
        mem.w8(self.z80(0xF80E), bankreg)
        mem.w8(sym['g_bankreg'], bankreg)
        b4 = (bankreg & 6) * 2
        mem.w8(sym['g_bank'], b4)
        mem.w32(sym['g_wdispatch'], mem.r32(sym['tr_dispatch_targets'] + b4))
        mem.w32(sym['g_winbase'], mem.r32(sym['tr_winbases'] + b4))
        spr = bytes(st[o + 1:o + 1 + 0x180])
        ref.sprites[:] = spr
        mem.w_block(sym['tr_sprites'], spr)
        for flag in ('fg_written', 'bg_written', 'pal_written'):
            mem.w8(sym[flag], 1)
        self.last = {}
        self.dead.clear()

    def step(self, sys_in, p1, p2):
        ref, mem, sym = self.ref, self.mem, self.sym
        ref.inputs[:3] = [sys_in, p1, p2]
        for i, v in enumerate((sys_in, p1, p2)):
            mem.w8(sym['tr_inputs'] + i, v)
        mem.w8(sym['vbl_pending'], 1)
        f = self.frame
        ref.run_frame_port()
        self.resume()
        stop = self.run_to_stop()
        if stop != 'sim_frame_done':
            raise RuntimeError('frame %d: stopped at %s (pc %04X)' % (f, stop, mem.r16(sym['g_dispatch_pc'])))
        self.compare(f)
        self.resume()
        if self.run_to_stop() != 'sim_wait':
            raise RuntimeError('frame %d: not back at the idle point' % f)
        self.flags(f)
        self.frame += 1


def run_cut(a):
    from paths import ROOT, build_dir
    rec = marp.load(a.recording)
    p = inputs(rec)
    z = np.load(a.snaps)
    frames, states, sps = z['frame'], z['state'], z['sp']
    last = len(frames) if a.count is None else min(len(frames), a.first + a.count)
    run = ROOT / 'run' / a.tag
    ls = Lockstep(run / 'TROJAN.PRG', run, build_dir('trojan') / (a.tag + '.map'),
                  build_dir('trojan') / 'code_trojan.s', int(p[0, 4]), int(p[0, 3]))
    t0, done, played = time.monotonic(), 0, 0
    for k in range(a.first, last):
        c = int(frames[k])
        ls.cut(states[k], int(sps[k]))
        lives, score = int(ls.ref.mem[LIVES]), bcd(ls.ref.mem[SCORE:SCORE + 3])
        played += bool(lives)
        n = min(a.lockstep, rec.frames - c - 1 - a.shift)
        for j in range(n):
            try:
                ls.step(*(int(v) for v in p[c + 1 + j + a.shift, :3]))
            except RuntimeError as e:
                raise SystemExit('snapshot %d (recording frame %d), frame %d after the cut: %s' % (k, c, j, e))
        done += n
        print(json.dumps(dict(snapshot=k, frame=c, lives=lives, score=score, lockstep=n, exact=True)), flush=True)
    print('PASS: %d snapshots (%d-%d, %d in play), %d frames in lock-step; RAM, palette, registers, $F80E, sprite '
          'buffer, SP exact, every video RAM / palette change flagged (%d s)' % (
              last - a.first, a.first, last - 1, played, done, time.monotonic() - t0))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('ref', help='the reference in MAME\'s schedule through the recording')
    r.add_argument('--rec', dest='recording', default=str(marp.recording_path(SET)))
    r.add_argument('--frames', type=int)
    r.add_argument('--schedule', choices=('0.169', 'today'), default='0.169')
    r.add_argument('--shift', type=int, help='reference frame n gets recording frame n + shift (0.169: 0, today: 1)')
    r.add_argument('--every', type=int, default=500, help='a snapshot about every n frames')
    r.add_argument('--print-every', type=int, default=1000)
    r.add_argument('--snaps', type=Path, help='keep the snapshots (.npz)')
    c = sub.add_parser('cut', help='the translated program in lock-step from the snapshots')
    c.add_argument('snaps', type=Path)
    c.add_argument('--rec', dest='recording', default=str(marp.recording_path(SET)))
    c.add_argument('--shift', type=int, default=0, help='as `ref` ran')
    c.add_argument('--lockstep', type=int, default=600, help='frames after each cut')
    c.add_argument('--first', type=int, default=0)
    c.add_argument('--count', type=int)
    c.add_argument('--tag', default='trojan_sim', help='the build in run/<tag> (build.py --sim)')
    a = ap.parse_args()
    if a.cmd == 'ref':
        if a.shift is None:
            a.shift = 0 if a.schedule == '0.169' else 1
        run_ref(a)
    else:
        run_cut(a)


if __name__ == '__main__':
    main()
