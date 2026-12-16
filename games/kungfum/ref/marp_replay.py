"""A MARP recording through Kung-Fu Master (engine/marp_cut.py, docs/marp.md): the reference follows it in MAME's
schedule (`ref`), and the translated program is checked in lock-step from states of the recorded game (`cut`).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut [S.npz] [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['kungfum'] unless --rec names another (WolfMAME 0.106, raw: ports 0-4 are
the board's `in` ports 0-4: SYSTEM, P1, P2, DSW1, DSW2; DSW1 $FF and DSW2 $FD, MAME's defaults).

`ref`: KungFu106 (machine.KungFuMaster in the schedule of the recording's MAME, 0.106: 55 Hz, below) with the
recording's ports (recording frame n + 1 drives reference frame n); the score is six BCD digits at $E081 (low byte
first) and a 0 the HUD adds (the counter counts tens), the floor $E080, the lives $E084.  A snapshot is taken where
the IRQ finds the foreground at the head of the play loop ($029C: nothing is live in the registers there; SP $F000,
$EFFE once a floor is cleared, the RAM holding the rest; about one frame in 140 of play): it is kept at the acknowledge,
before the push, so it is the state before that frame's handler; it holds the inputs of that frame (`row`), RAM
$D000-$EFFF, the sprite RAM, the scroll register, the flip latch and SP.

`cut`: the translated program (run/<tag>, Musashi; logic_test.py's build) and the port's reference
(machine.KungFuPort) boot together; at each snapshot both get its RAM, sprite RAM, scroll, flip and the same `ld a,r`
state, and both foregrounds are put at the play loop's head with the board's SP (the port: idle_pc and SP; the
program: the hook's continuation Z029C_r and the saved a5 on the 68000 stack at sim_wait); the registers stay their
own, equal from the boot.  The snapshot's frame runs first with its own inputs, then --lockstep arcade frames with
the recording's inputs from the frame after it, compared every frame as logic_test.py compares them (RAM, sprite RAM,
scroll, the sound commands; every changed tile RAM row marked).  The port's own schedule (the HUD loop once a frame,
`ld a,r` its shift register) leaves the recorded game after a few frames; the cut checks the translation from states
the coverage seeds may never reach.
"""
from pathlib import Path
import re
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
from marp_cut import Game, SimRunner, main  # noqa: E402
from paths import build_dir  # noqa: E402
from machine import AS, KungFuMaster, KungFuPort  # noqa: E402

FLOOR, SCORE, LIVES = 0xE080, 0xE081, 0xE084
LOOP = 0x029C                            # the play loop's head (0217: ld sp,$F000 ... 029C: in a,($04))
RAM = (0xD000, 0xF000)


class KungFu106(KungFuMaster):
    """The board as the recording's MAME (WolfMAME 0.106) ran it, found by the recording (the game reads `ld a,r`
    every frame, so only the instruction-exact schedule follows it): the main Z80 at 3.072 MHz, 55 frames a second,
    the VBLANK IRQ (HOLD_LINE) 1790 us before each frame's end (the old MDRV_VBLANK_DURATION: cpuexec's first VBLANK
    at 1/55 s - 1790 us, then every 1/55 s), and an interrupt acknowledge that leaves R alone (today's core counts
    it).  The rest is machine.KungFuMaster (engine/z80mame.py): the IRQ is taken at the first instruction boundary
    from the VBLANK's cycle on.  Today's 56.34 Hz, a 4 MHz clock or R counted at the acknowledge lose the expert's
    lives within 2000-5000 frames; this keeps them to frame 11530 (95,270 points, the second floor), then loses
    them (the schedule still differs somewhere: no read outside ROM, RAM and ports 0-4 up to there)."""
    PERIOD = AS // 55
    FIRST = PERIOD - 1790 * 10 ** 12

    def irq_ack(self):
        self.cpu.R = (self.cpu.R - 1) & 0xFF        # (z80mame's take_interrupt has just counted it)
        return super().irq_ack()

    def run_frame(self):
        self.video_log = []
        target = self.FIRST + self.frame * self.PERIOD
        while True:
            delta = target - self.local
            if delta < self.apc:
                break
            ran = self.cpu.run(delta // self.apc)
            self.local += ran * self.apc
        self.frame += 1
        self.cpu.set_input("irq", 1)


def bcd(b):
    """the score: six BCD digits, low byte first, and the HUD's 0 (-1 if not BCD now)"""
    return int('%02x%02x%02x' % (b[2], b[1], b[0]), 10) * 10 if all(v >> 4 < 10 and v & 15 < 10 for v in b) else -1


class KungFu(Game):
    set = port = 'kungfum'
    shift = 1
    score_wrap = 10_000_000
    tag = 'kungfum_sim'

    def ref(self, row0):
        m = KungFu106(int(row0[3]) & 0xFF, int(row0[4]) & 0xFF)
        m.cut = None
        ack0 = m.irq_ack

        def ack():
            """the IRQ is taken: with the foreground at the play loop's head, keep the state before the handler"""
            c = m.cpu
            if c.PC == LOOP:
                m.cut = dict(ram=np.frombuffer(bytes(m.mem[RAM[0]:RAM[1]]), np.uint8).copy(),
                             spr=np.frombuffer(bytes(m.sprite_ram), np.uint8).copy(),
                             scroll=np.array(m.scroll), flip=np.array(m.flip), sp=np.array(c.SP),
                             row=np.array([m.system, m.p1, m.p2], np.uint8))
            return ack0()

        m.cpu.irq_ack_cb = ack
        return m

    def frame(self, m, row, f):
        m.system, m.p1, m.p2 = (int(v) & 0xFF for v in row[:3])
        m.frame = f
        m.cut = None
        if len(m.sound_log) > 4096:
            del m.sound_log[:]
        m.run_frame()

    def state(self, m):
        return dict(score=bcd(m.mem[SCORE:SCORE + 3]), floor=m.mem[FLOOR], lives=m.mem[LIVES])

    def snapshot(self, m):
        """this frame's IRQ found the foreground at the play loop's head (kept at the acknowledge)"""
        return m.cut

    def lockstep(self, tag, row0):
        return Lockstep(tag, int(row0[3]) & 0xFF, int(row0[4]) & 0xFF)


class Lockstep:
    """logic_test.py's driver: the sim build and the port's reference, booted together, compared every frame."""

    def __init__(self, tag, dsw1, dsw2):
        from machine68k import Register
        self.R = Register
        self.r = r = SimRunner('kungfum', tag, 'KUNGFUM.PRG')
        self.sym, self.mem = r.sym, r.mem
        self.wait, self.done = r.sym['sim_wait'], r.sym['sim_frame_done']
        self.a6 = r.sym['g_block'] + 0x8000
        self.dsw2 = dsw2
        self.m = m = KungFuPort(dsw1, dsw2)
        m.cpu.afmask = 0xc1
        for i, v in enumerate((0xFF, 0xFF, 0xFF, dsw1, dsw2)):
            self.mem.w8(self.sym['io_ports'] + i, v)
        merged = set()
        for line in (build_dir('kungfum') / 'code_kungfum.s').read_text().splitlines():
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
        self.snd, self.last, self.frame, self.cuts = 0, None, 0, 0
        r.run_to({self.wait})
        m.frame = -1
        m.run_to_idle()
        m.booted = True
        self.check_wait()
        self.compare(-1)
        self.rows(-1)

    def addr(self, a):
        return self.a6 + (a if a < 0x8000 else a - 0x10000)

    def check_wait(self):
        """at sim_wait the 68000 stack holds sim_wait's return, the hook's d0-d7/a0-a6 (a5: the Z80 SP), then the
        hook's continuation: they must be the port's idle pc and SP"""
        a7 = self.r.cpu.r_reg(self.R.A7)
        cont, a5 = self.mem.r32(a7 + 64), self.mem.r32(a7 + 56)
        want = self.sym['Z%04X_r' % self.m.idle_pc]
        if cont != want or a5 != self.addr(self.m.cpu.sp):
            raise SystemExit('sim_wait: continuation %06x, a5 %06x; the port idles at %04x (%06x), SP %04x (%06x)' % (
                cont, a5, self.m.idle_pc, want, self.m.cpu.sp, self.addr(self.m.cpu.sp)))
        return a7

    def compare(self, f):
        m, mem, sym = self.m, self.mem, self.sym
        sp = m.cpu.sp
        lo, hi = RAM
        want = bytes(m.mem[lo:hi])
        got = self.r.read(self.addr(lo), hi - lo)
        diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and lo + i not in self.dead and
                not (sp - 64 <= lo + i < sp)]
        if diff:
            raise RuntimeError('frame %d: %d RAM differences, ref pc %04x %s' % (
                f, len(diff), m.cpu.pc, [(hex(a_), hex(got[a_ - lo]), hex(want[a_ - lo])) for a_ in diff[:12]]))
        if self.r.read(self.addr(0xC000), 0x100) != bytes(m.sprite_ram):
            raise RuntimeError('frame %d: the sprite RAM differs' % f)
        scroll = mem.r8(self.addr(0xA000)) | mem.r8(self.addr(0xB000)) << 8
        if scroll != m.scroll:
            raise RuntimeError('frame %d: scroll %04x, reference %04x' % (f, scroll, m.scroll))
        head = mem.r8(sym['snd_head'])
        got = [mem.r8(sym['snd_ring'] + ((self.snd + i) & 255)) for i in range((head - self.snd) & 255)]
        want = [v for fr, v in m.sound_log if fr == f]
        if got != want:
            raise RuntimeError('frame %d: sound commands %s, reference %s' % (f, got, want))
        self.snd = head
        del m.sound_log[:]

    def rows(self, f):
        mem, sym = self.mem, self.sym
        now = self.r.read(self.addr(0xD000), 0x1000)
        marks = self.r.read(sym['tile_rows'], 32)
        if self.last is not None:
            for i in range(0x1000):
                if now[i] != self.last[i] and not marks[(i & 0x7ff) >> 6]:
                    raise RuntimeError('frame %d: %04x changed, its row not marked (a writer missing in gen.py)' % (
                        f, 0xD000 + i))
        self.last = now
        self.r.write(sym['tile_rows'], bytes(32))

    def cut(self, snap, k):
        """both sides get the snapshot's RAM, sprite RAM, scroll, flip and the same `ld a,r` state; both foregrounds
        wait at the play loop's head with the board's SP; then the snapshot's frame runs with its inputs"""
        m, mem, sym = self.m, self.mem, self.sym
        sp = int(snap['sp'])
        a7 = self.check_wait()
        ram = bytes(snap['ram'])
        m.mem[RAM[0]:RAM[1]] = ram
        self.r.write(self.addr(RAM[0]), ram)
        m.sprite_ram[:] = bytes(snap['spr'])
        self.r.write(self.addr(0xC000), bytes(snap['spr']))
        m.scroll = int(snap['scroll'])
        mem.w8(self.addr(0xA000), m.scroll & 0xFF)
        mem.w8(self.addr(0xB000), m.scroll >> 8)
        m.flip = int(snap['flip'])
        mem.w8(sym['io_flip'], m.flip ^ (~self.dsw2 & 1))
        rnd = (0xACE1 ^ (k * 0x9E37)) & 0xFFFF or 1
        m.rnd_state = rnd
        mem.w16(sym['rnd_state'], rnd)
        m.idle_pc, m.cpu.sp = LOOP, sp
        mem.w32(a7 + 64, sym['Z%04X_r' % LOOP])
        mem.w32(a7 + 56, self.addr(sp))
        self.dead.clear()
        self.r.write(sym['tile_rows'], bytes(32))
        self.last = None
        self.cuts += 1
        self.step(snap['row'])

    def step(self, row):
        m, mem, r = self.m, self.mem, self.r
        m.system, m.p1, m.p2 = (int(v) & 0xFF for v in row[:3])
        for i, v in enumerate((m.system, m.p1, m.p2)):
            mem.w8(self.sym['io_ports'] + i, v)
        mem.w8(self.sym['vbl_pending'], 1)
        f = self.frame
        m.frame = f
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

    def state(self):
        m = self.m
        return dict(floor=m.mem[FLOOR], lives=m.mem[LIVES], state=m.mem[0xE000])

    def summary(self):
        return (' (RAM, sprite RAM, scroll, sound commands; every tile RAM change marked; each cut\'s own frame '
                'first: %d more)' % self.cuts)


if __name__ == '__main__':
    main(KungFu())
