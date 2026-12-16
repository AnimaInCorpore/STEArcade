"""A MARP recording through Mr. Do! (engine/marp_cut.py, docs/marp.md): the reference follows it in MAME's schedule
(`ref`), and the translated program is checked in lock-step from states of the recorded game (`cut`).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut [S.npz] [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['mrdo'] unless --rec names another (WolfMAME 0.216, MAMEINP 3.5, 59.943
frames a second as machine.py's screen; the 0.216 driver has the 0.286 one's clocks, screen, IRQ and ports).

`ref`: machine.MrDo.run_frame with the recording's ports.  MAMEINP sorts them by tag: DSW1, DSW2, P1, P2 = ports 0-3
(the board's $A002, $A003, $A000, $A001; all active low as the board reads them: P2's coin 1 is bit 6).  Recording
frame n + shift drives reference frame n (shift: MrDoMarp.shift, 0: MAME takes a frame's inputs at the vblank's start,
before that vblank's IRQ; shifts 1 and 2 give the same game one and two frames earlier, as the game starts from the
coin and start presses, so the recording does not decide it).  The score is P1's six BCD digits at $E098-$E09A
(high byte first; the counter wraps at 1,000,000), lives $E097, the scene $E09B (BCD).  A snapshot is taken where the
frame ends with the foreground in one of its spins ($00AC after the boot, $0154 after a maze search: SP $EB80, interrupts
enabled; the next frame's IRQ comes there): the video RAM, sprite RAM, RAM, the flip latch and the scroll registers.

`cut`: the translated program (run/<tag>, Musashi; logic_test.py's build) and the port's reference (machine.MrDoPort)
boot together; at each snapshot both get its video RAM, sprite RAM, RAM, flip latch and scroll registers (their
registers stay their own, equal from the boot: the spins hold nothing in them; SP is $EB80 at both spins and at the
board's snapshot, the IRQ handler saves and restores every register it uses or restarts a search on a fresh stack),
and run --lockstep arcade frames with the recording's inputs from there, compared every frame as logic_test.py
compares them (video, sprite and work RAM, flip, scroll, the SN76489 bytes of the frame, every changed video RAM cell
listed).  The port's own schedule (the IRQ only at the spins: a maze search is never cut into) does not keep to the
recorded game after a cut; the cut checks the translation from states the coverage seeds may never reach.
"""
from pathlib import Path
import re
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
from marp_cut import Game, SimRunner, main  # noqa: E402
from paths import build_dir  # noqa: E402
from machine import MrDo, MrDoPort  # noqa: E402

SCORE, LIVES, SCENE = 0xE098, 0xE097, 0xE09B
SP_IDLE = 0xEB80
IN_P1, IN_P2, IN_DSW1, IN_DSW2 = 0xA000, 0xA001, 0xA002, 0xA003
CELLS = 2048


def bcd(b):
    return int('%02x%02x%02x' % (b[0], b[1], b[2]), 10) if all(v >> 4 < 10 and v & 15 < 10 for v in b) else -1


def scene(r):
    """the scene counter is BCD ($10 after $09)"""
    v = r[SCENE - 0xE000]
    return (v >> 4) * 10 + (v & 15)


def ports(row):
    """the recording's row (DSW1, DSW2, P1, P2) -> (p1, p2, dsw1, dsw2)"""
    dsw1, dsw2, p1, p2 = (int(v) & 0xFF for v in row[:4])
    return p1, p2, dsw1, dsw2


class MrDoMarp(Game):
    set = port = 'mrdo'
    shift = 0
    score_wrap = 1_000_000
    tag = 'mrdo_sim'

    def ref(self, row0):
        p1, p2, dsw1, dsw2 = ports(row0)
        return MrDo(dsw1, dsw2)

    def frame(self, m, row, f):
        m.p1, m.p2, m.dsw1, m.dsw2 = ports(row)
        m.run_frame()

    def state(self, m):
        r = m.ram
        return dict(score=bcd(r[SCORE - 0xE000:SCORE - 0xE000 + 3]), scene=scene(r), lives=r[LIVES - 0xE000])

    def snapshot(self, m):
        """the frame ended with the foreground in a spin (SP $EB80, interrupts on): the next IRQ comes there"""
        c = m.cpu
        if c.pc not in MrDoPort.HOOKS or c.sp != SP_IDLE or not c.iff1 or m.irq_line or c.halted:
            return None
        return dict(vram=np.frombuffer(bytes(m.vram), np.uint8), spriteram=np.frombuffer(bytes(m.spriteram), np.uint8),
                    ram=np.frombuffer(bytes(m.ram), np.uint8),
                    regs=np.array([m.flip, m.scrollx, m.scrolly, c.pc], np.int32))

    def lockstep(self, tag, row0):
        p1, p2, dsw1, dsw2 = ports(row0)
        return Lockstep(tag, dsw1, dsw2)


class Lockstep:
    """logic_test.py's driver: the sim build and the port's reference, booted together, compared every frame."""

    def __init__(self, tag, dsw1, dsw2):
        self.r = r = SimRunner('mrdo', tag, 'MRDO.PRG')
        self.sym, self.mem = r.sym, r.mem
        self.wait, self.done = r.sym['sim_wait'], r.sym['sim_frame_done']
        self.a6 = r.sym['g_block'] + 0x8000
        self.m = m = MrDoPort(dsw1, dsw2)
        m.cpu.afmask = 0xc1
        m.sound_log = []
        for a_, v in ((IN_P1, 0xFF), (IN_P2, 0xFF), (IN_DSW1, dsw1), (IN_DSW2, dsw2)):
            self.mem.w8(self.addr(a_), v)
        merged = set()
        for line in (build_dir('mrdo') / 'code_main.s').read_text().splitlines():
            hit = re.match(r'^Z([0-9A-F]{4}):\t\t; push .* \(merged\)', line)
            if hit:
                merged.add(int(hit[1], 16))
        self.dead, site = set(), [0]
        step0, write0 = m.cpu.step, m.cpu.wr8

        def ref_step():
            site[0] = m.cpu.pc
            return step0()

        def ref_write(a_, v):
            (self.dead.add if site[0] in merged else self.dead.discard)(a_)
            return write0(a_, v)

        m.cpu.step, m.cpu.wr8 = ref_step, ref_write
        self.snd, self.last, self.frame, self.searches = 0, None, 0, 0
        r.run_to({self.wait})
        m.frame = -1
        m.run_to_idle()
        m.booted = True
        m.frame = 0
        self.compare(-1)
        self.rows(-1)

    def addr(self, a):
        return self.a6 + (a if a < 0x8000 else a - 0x10000)

    def compare(self, f):
        m, mem, sym = self.m, self.mem, self.sym
        sp = m.cpu.sp
        for lo, hi, ram in ((0x8000, 0x9000, m.vram), (0x9000, 0x9100, m.spriteram), (0xE000, 0xF000, m.ram)):
            want = bytes(ram)
            got = self.r.read(self.addr(lo), hi - lo)
            diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and lo + i not in self.dead and
                    not (sp - 64 <= lo + i < sp)]
            if diff:
                raise RuntimeError('frame %d: %d RAM differences, ref pc %04x %s' % (
                    f, len(diff), m.cpu.pc, [(hex(a_), hex(got[a_ - lo]), hex(want[a_ - lo])) for a_ in diff[:12]]))
        regs = (mem.r8(self.addr(0x9800)) & 1, mem.r8(self.addr(0xF000)), mem.r8(self.addr(0xF800)))
        if regs != (m.flip, m.scrollx, m.scrolly):
            raise RuntimeError('frame %d: flip, scroll x, y %s, reference %s' % (
                f, regs, (m.flip, m.scrollx, m.scrolly)))
        head = mem.r8(sym['snd_head'])
        got = [(mem.r8(sym['snd_ring'] + ((self.snd + i) & 255)), mem.r8(sym['snd_ring'] + ((self.snd + i + 1) & 255)))
               for i in range(0, (head - self.snd) & 255, 2)]
        want = [(chip, v) for fr, cyc, chip, v in m.sound_log if fr == f]
        del m.sound_log[:]
        if got != want:
            raise RuntimeError('frame %d: SN76489 bytes %s, reference %s' % (f, got[:16], want[:16]))
        self.snd = head

    def rows(self, f):
        mem, sym = self.mem, self.sym
        now = self.r.read(self.addr(0x8000), 0x1000)
        marks = self.r.read(sym['cell_dirty'], CELLS)
        listed = sorted(mem.r16(sym['cell_list'] + 2 * k)
                        for k in range((mem.r32(sym['cell_ptr']) - sym['cell_list']) // 2))
        if listed != sorted(i for i in range(CELLS) if marks[i]):
            raise RuntimeError('frame %d: cell_list and cell_dirty disagree' % f)
        if self.last is not None and not mem.r8(sym['tiles_all']):
            for i in range(0x1000):
                if now[i] != self.last[i] and not marks[(i & 0x3ff) | ((i & 0x800) >> 1)]:
                    raise RuntimeError('frame %d: %04x changed, its cell not listed (a writer missing in gen.py)' % (
                        f, 0x8000 + i))
        self.last = now
        self.r.write(sym['cell_dirty'], bytes(CELLS))
        mem.w32(sym['cell_ptr'], sym['cell_list'])
        mem.w8(sym['tiles_all'], 0)

    def cut(self, snap, k):
        """both sides get the snapshot's video RAM, sprite RAM, RAM, flip latch and scroll registers"""
        m, mem = self.m, self.mem
        if m.cpu.pc not in m.HOOKS or m.cpu.sp != SP_IDLE or not m.cpu.iff1:
            raise SystemExit('snapshot %d: the port is not in a spin (pc %04x, SP %04x, iff1 %d)' % (
                k, m.cpu.pc, m.cpu.sp, m.cpu.iff1))
        for lo, key, ram in ((0x8000, 'vram', m.vram), (0x9000, 'spriteram', m.spriteram), (0xE000, 'ram', m.ram)):
            blk = bytes(snap[key])
            ram[:] = blk
            self.r.write(self.addr(lo), blk)
        flip, sx, sy, _ = (int(v) for v in snap['regs'])
        m.flip, m.scrollx, m.scrolly = flip, sx, sy
        mem.w8(self.addr(0x9800), flip)
        mem.w8(self.addr(0xF000), sx)
        mem.w8(self.addr(0xF800), sy)
        self.dead.clear()
        mem.w8(self.sym['tiles_all'], 1)
        self.last = None

    def step(self, row):
        m, mem, r = self.m, self.mem, self.r
        m.p1, m.p2, m.dsw1, m.dsw2 = ports(row)
        for a_, v in ((IN_P1, m.p1), (IN_P2, m.p2), (IN_DSW1, m.dsw1), (IN_DSW2, m.dsw2)):
            mem.w8(self.addr(a_), v)
        mem.w8(self.sym['vbl_pending'], 1)
        f = self.frame
        m.frame = f
        idle = m.idle_pc
        m.run_frame_port()
        r.resume()
        if r.run_to({self.done, self.sym['sim_render_start']}) != self.done:
            r.resume()
            r.run_to({self.done})
        self.compare(f)
        r.resume()
        r.run_to({self.wait})
        self.rows(f)
        self.frame += 1
        self.searches += m.idle_pc != idle

    def state(self):
        r = self.m.ram
        return dict(scene=scene(r), lives=r[LIVES - 0xE000])

    def summary(self):
        return ' (video, sprite and work RAM, flip, scroll, SN76489 bytes; every video RAM change marked; %d spin ' \
               'changes)' % self.searches


if __name__ == '__main__':
    main(MrDoMarp())
