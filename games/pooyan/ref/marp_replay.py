"""A MARP recording through Pooyan: the reference follows it in MAME's schedule, and the translated program is checked
in lock-step from states of the recorded game (cut and compare; docs/marp.md, engine/marp_replay.py).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz] [--shift k]
    python ref/marp_replay.py cut <S.npz> [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['pooyan'] (WolfMAME 0.106, raw: IN0 (SYSTEM), IN1, IN2, DSW0, DSW1 = ports 0-4,
the order of MAME konami/pooyan.cpp's INPUT_PORTS; DSW1 $7B).  Recording frame n drives reference frame n (shift 0;
shifts 1 and 2 lose the expert's lives from frames ~72,900 and ~100,000 on).

`ref`: Board, machine.Pooyan in the recording MAME's frame: 60 frames a second of 51,200 cycles (3.072 MHz), the VBLANK
(the NMI) from line 240 of 256.  It plays the whole recording to the listed 1,721,950.  MAME 0.286's source: a raw
screen of 264 lines of 192 cycles (60.606 Hz), the VBLANK from line 240: machine.Pooyan.run_frame follows it too, with
the same scores, to frame 120,000 (the length tried).  The score: six BCD digits at $88A2 (low byte first, no fixed
digit; P1's); it wraps at 1,000,000 (the listed score is one wrap and 721,950).  Snapshots: frames whose VBLANK finds
the foreground in its task loop ($020F-$021D) with the queue empty, the NMI enabled (latch Q0) - RAM, colour and video
RAM $8000-$8FFF, the sprite RAMs, the latch, SP.

`cut`: the sim build (run/pooyan_sim) and machine.PooyanPort boot together; at each snapshot both get its RAM, sprite
RAMs and latch and run --lockstep frames with the recording's inputs, compared as logic_test.py compares (RAM, sprite
RAMs, latch Q0, the sound commands, every changed colour / video RAM cell listed).
"""
from pathlib import Path
import re
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
import marp_replay as R  # noqa: E402
import machine  # noqa: E402
from machine import Pooyan, PooyanPort  # noqa: E402

SCORE = 0x88A2
LOOP = range(0x020F, 0x021E)
AREAS = ((0x8000, 0x9000), (0x9000, 0x9100), (0x9400, 0x9500))
IN_DSW1, IN_SYSTEM, IN_P1, IN_P2, IN_DSW0 = 0xB100, 0xB101, 0xB102, 0xB103, 0xB104   # (logic_test.py)
HZ = 3072000
REFRESH = 60.0
VBLANK_AT = 240 / 256        # (WolfMAME 0.169: raw 3.93216 MHz, 256 x 256 total, the VBLANK from line 240)


class Board(Pooyan):
    """machine.Pooyan at the recording MAME's frame rate: hz / REFRESH cycles a frame, the VBLANK (the NMI) at
    VBLANK_AT of each frame"""

    def __init__(self, dsw0, dsw1, hz=HZ, refresh=REFRESH, at=VBLANK_AT):
        super().__init__(dsw0, dsw1)
        self.per = hz / refresh
        self.at = at
        self.k = 0

    def run_frame(self):
        c = self.cpu
        target = int((self.k + self.at) * self.per)
        while c.cycles < target:
            c.step()
        if self.latch[0] and not self.nmi_line:
            self.nmi_line = True
            c.nmi()
        self.k += 1
        self.frame += 1


class Lockstep:
    """logic_test.py's driver: the sim build and the port's reference, booted together, compared every frame"""

    def __init__(self, tag, dsw0, dsw1):
        from machine68k import Register as Rg
        from sim import Sim, TRAP1
        from paths import ROOT, build_dir
        self.R, self.TRAP1 = Rg, TRAP1
        build = build_dir('pooyan')
        run = ROOT / 'run' / tag
        self.s = s = Sim(str(run / 'POOYAN.PRG'), run_dir=run)
        s.mem.set_trace_mode(False)
        self.sym = sym = {k: v + s.base for k, v in s.symbols(build / (tag + '.map')).items()}
        self.mem, self.cpu = s.mem, s.cpu
        self.mem.w16(sym['render_frame'], 0x4e75)
        self.wait, self.done = sym['sim_wait'], sym['sim_frame_done']
        self.bad = {sym['z80_badpc'], sym['z80_badpc'] + 4}
        self.a6 = sym['g_block'] + 0x8000
        self.m = m = PooyanPort(dsw0, dsw1)
        m.cpu.afmask = 0xc1
        for a_, v in ((IN_DSW1, m.dsw1), (IN_SYSTEM, 0xFF), (IN_P1, 0xFF), (IN_P2, 0xFF), (IN_DSW0, m.dsw0)):
            self.mem.w8(self.addr(a_), v)
        merged = set()
        for line in (build / 'code_main.s').read_text().splitlines():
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
        self.snd, self.last, self.frame = 0, None, 0
        self.run_to({self.wait})
        m.frame = -1
        m.run_to_idle()
        m.booted = True
        m.frame = 0
        self.compare(-1)
        self.rows(-1)

    def addr(self, a):
        return self.a6 + (a if a < 0x8000 else a - 0x10000)

    def run_to(self, targets):
        total = 0
        while total < 400_000_000:
            total += self.cpu.execute(2000).cycles
            pc = self.cpu.r_pc()
            if pc in targets:
                return pc
            if pc in self.bad or self.s.terminated:
                raise RuntimeError('CPU stopped at %06x, d7=%08x, log=%s' % (
                    pc - self.s.base, self.cpu.r_reg(self.R.D7), self.s.log[-3:]))
            if pc == self.TRAP1:
                self.s.gemdos()
        raise RuntimeError('CPU timeout at %06x' % (self.cpu.r_pc() - self.s.base))

    def resume(self):
        sp = self.cpu.r_reg(self.R.A7)
        self.cpu.w_pc(self.mem.r32(sp))
        self.cpu.w_reg(self.R.A7, sp + 4)

    def compare(self, f):
        m, mem, sym = self.m, self.mem, self.sym
        sp = m.cpu.sp
        for lo, hi in AREAS:
            want = bytes(m.mem[lo:hi])
            got = bytes(mem.r_block(self.addr(lo), hi - lo))
            diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and lo + i not in self.dead and
                    not (sp - 64 <= lo + i < sp)]
            if diff:
                raise RuntimeError('frame %d: %d RAM differences, ref pc %04x %s' % (
                    f, len(diff), m.cpu.pc, [(hex(a_), hex(got[a_ - lo]), hex(want[a_ - lo])) for a_ in diff[:12]]))
        if (mem.r8(self.addr(0xA180)) & 1) != m.latch[0]:
            raise RuntimeError('frame %d: latch Q0 %d, reference %d' % (f, mem.r8(self.addr(0xA180)) & 1, m.latch[0]))
        head = mem.r8(sym['snd_head'])
        got = [mem.r8(sym['snd_ring'] + ((self.snd + i) & 255)) for i in range((head - self.snd) & 255)]
        want = [v for fr, v in m.sound_log if fr == f]
        if got != want:
            raise RuntimeError('frame %d: sound commands %s, reference %s' % (f, got, want))
        self.snd = head

    def rows(self, f):
        mem, sym = self.mem, self.sym
        now = bytes(mem.r_block(self.addr(0x8000), 0x800))
        marks = bytes(mem.r_block(sym['cell_dirty'], 1024))
        listed = sorted(mem.r16(sym['cell_list'] + 2 * k)
                        for k in range((mem.r32(sym['cell_ptr']) - sym['cell_list']) // 2))
        if listed != sorted(i for i in range(1024) if marks[i]):
            raise RuntimeError('frame %d: cell_list and cell_dirty disagree' % f)
        if self.last is not None and not mem.r8(sym['tiles_all']):
            for i in range(0x800):
                if now[i] != self.last[i] and not marks[i & 0x3ff]:
                    raise RuntimeError('frame %d: %04x changed, its cell not listed (a writer missing in gen.py)' % (
                        f, 0x8000 + i))
        self.last = now
        for i in range(1024):
            mem.w8(sym['cell_dirty'] + i, 0)
        mem.w32(sym['cell_ptr'], sym['cell_list'])
        mem.w8(sym['tiles_all'], 0)

    def check(self, snap):
        # the port's reference at its hook has the SP the board's foreground had before the NMI's push
        if self.m.cpu.sp != (int(snap['sp']) + 2) & 0xFFFF:
            return 'the board idles with SP %04x, the port %04x' % ((int(snap['sp']) + 2) & 0xFFFF, self.m.cpu.sp)
        return None

    def cut(self, snap, k):
        """both sides get the snapshot's RAM, sprite RAMs and latch"""
        m, mem = self.m, self.mem
        ram, o = snap['ram'], 0
        for lo, hi in AREAS:
            blk = bytes(ram[o:o + hi - lo])
            m.mem[lo:hi] = blk
            for i, v in enumerate(blk):
                mem.w8(self.addr(lo + i), v)
            o += hi - lo
        m.latch = [int(v) for v in snap['latch']]
        for q, v in enumerate(m.latch):
            mem.w8(self.addr(0xA180 + q), v)
        m.nmi_line = False
        mem.w8(self.sym['tiles_all'], 1)
        self.last = None

    def step(self, row):
        m, mem = self.m, self.mem
        Game.feed(m, row)
        for a_, v in zip((IN_SYSTEM, IN_P1, IN_P2), (m.system, m.p1, m.p2)):
            mem.w8(self.addr(a_), v)
        mem.w8(self.sym['vbl_pending'], 1)
        f = self.frame
        m.frame = f
        m.run_frame_port()
        m.frame = f
        self.resume()
        if self.run_to({self.done, self.sym['sim_render_start']}) != self.done:
            self.resume()
            self.run_to({self.done})
        self.compare(f)
        self.resume()
        self.run_to({self.wait})
        self.rows(f)
        self.frame += 1


class Game:
    mset = game = 'pooyan'
    tag = 'pooyan_sim'
    shift = 0
    hz = HZ
    wrap = 10 ** 6
    compared = 'RAM, sprite RAMs, latch Q0 and the sound commands exact, every video RAM change listed'

    @staticmethod
    def inputs(rec):
        return (rec.ports[:, :5] & 0xFF).astype(np.uint8)

    @staticmethod
    def board(p, hz):
        return Board(int(p[0, 3]), int(p[0, 4]), hz=hz)

    @staticmethod
    def feed(m, row):
        m.system, m.p1, m.p2 = int(row[0]), int(row[1]), int(row[2])

    @staticmethod
    def score(m):
        if SCORE is None:
            return -1
        return R.bcd(m.mem[SCORE:SCORE + 3][::-1])

    @staticmethod
    def status(m):
        return dict()

    @staticmethod
    def idle(m):
        """the NMI was just taken with the foreground in its task loop ($020F-$021D, its return address on the stack;
        not in the idle work the loop calls) and the queue empty"""
        if not m.latch[0]:
            return False
        sp = m.cpu.sp
        ret = m.mem[sp] | m.mem[(sp + 1) & 0xFFFF] << 8
        return ret in LOOP and m.mem[0x8800 + m.mem[0x88A1]] & 0x80 != 0

    @staticmethod
    def snap(m):
        return dict(ram=R.areas_of(m, AREAS), latch=np.array(m.latch, np.uint8), sp=np.int64(m.cpu.sp))

    @staticmethod
    def lockstep(p, tag):
        return Lockstep(tag, int(p[0, 3]), int(p[0, 4]))


if __name__ == '__main__':
    R.main(Game)
