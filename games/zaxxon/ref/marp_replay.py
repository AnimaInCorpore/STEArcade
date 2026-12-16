"""A MARP recording through Zaxxon (engine/marp_cut.py, docs/marp.md): the reference follows it in MAME's schedule
(`ref`), and the translated program is checked in lock-step from states of the recorded game (`cut`).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz]
    python ref/marp_replay.py cut [S.npz] [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['zaxxon'] unless --rec names another (WolfMAME 0.184, MAMEINP 3.5: the
ports sorted by tag: 0 COIN, 1 DSW02, 2 DSW03, 3 SERVICESW, 4 SW00, 5 SW01, 6 SW100; SW100's coin latch bits 5-7 are
the board's (zaxxon_coin_r), not recorded).

`ref`: machine.Zaxxon.run_frame with the recording's ports, recording frame n driving reference frame n (shift 0: MAME
starts at the beginning of a VBLANK, reads the recording's first frame at time 0 and the next at each VBLANK, before
the IRQ).  A coin key's press sets its latch while U55 enables it (zaxxon_coin_inserted, at the frame's start).  The
task loop's rounds ($600C) feed the random number, so the reference follows the recording only with MAME's T-states
(engine/z80.py's indexed memory forms counted 4 too many before 2026-12-15: the reference then left the recording
within 2,000 frames).  The score is P1's six BCD digits at $6032 (low byte first; wraps at 1,000,000), lives $6067, fuel $62B1.  A snapshot is
taken at a frame's end where the IRQ comes next with the foreground idle: in the task loop's own instructions
$01F4-$020F (no register live, SP the loop's), the queue empty and $600D = $6010 (the per-IRQ work done): RAM, video
and sprite RAM, both LS259s, the background position, the 8255, the coin latches and keys, SP.

`cut`: the translated program (run/<tag>, Musashi; logic_test.py's build) and the port's reference
(machine.ZaxxonPort) boot together; at each snapshot both get its RAM, video and sprite RAM, U55 / U56, the
background position, the 8255's ports and the coin latches (their registers stay their own, equal from the boot: the
task loop holds nothing in them; the random number is RAM: $600B-$600D), and run --lockstep arcade frames with the
recording's inputs from there, compared every frame as logic_test.py compares them (RAM, video and sprite RAM, U56,
the background position, the 8255, the coin latches; every changed video RAM cell listed).  The port's own schedule
(tasks in zero time, $600C counting its rounds) does not keep to the recorded game after a cut; the cut checks the
translation from states the coverage seeds may never reach (the recorded player's moves, later rounds).
"""
from pathlib import Path
import re
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
from marp_cut import Game, SimRunner, main  # noqa: E402
from paths import build_dir  # noqa: E402
from machine import Zaxxon, ZaxxonPort  # noqa: E402

COIN, DSW02, DSW03, SW00, SW01, SW100 = 0, 1, 2, 4, 5, 6      # the recording's ports (sorted by tag)
SCORE, LIVES, FUEL = 0x6032, 0x6067, 0x62B1
LOOP = range(0x01F4, 0x0210)                                     # the task loop's own instructions ($01F4-$020F)


def bcd(b):
    return int('%02x%02x%02x' % (b[2], b[1], b[0]), 10) if all(v >> 4 < 10 and v & 15 < 10 for v in b) else -1


def coins(m, keys):
    """the coin keys held this frame (COIN bits 0-2): a press sets the latch U55 enables (zaxxon_coin_inserted)"""
    for n in range(3):
        if keys & (1 << n) and not m.coin_in & (1 << n) and m.latch1[n]:
            m.coin_status[n] = 1
    m.coin_in = keys


class ZaxxonGame(Game):
    set = port = 'zaxxon'
    shift = 0
    score_wrap = 1_000_000
    tag = 'zaxxon_sim'

    def ref(self, row0):
        return Zaxxon(int(row0[DSW02]) & 0xFF, int(row0[DSW03]) & 0xFF)

    def frame(self, m, row, f):
        m.sw00, m.sw01, m.sw100 = int(row[SW00]) & 0xFF, int(row[SW01]) & 0xFF, int(row[SW100]) & 0x1F
        coins(m, int(row[COIN]) & 7)
        m.frame = f
        m.run_frame()

    def state(self, m):
        r = m.ram
        return dict(score=bcd(r[SCORE - 0x6000:SCORE - 0x5FFD]), lives=r[LIVES - 0x6000], fuel=r[FUEL - 0x6000])

    def snapshot(self, m):
        """the IRQ comes at the next frame's start with the foreground idle in its task loop (see the description)"""
        c, r = m.cpu, m.ram
        if not (m.int_enabled and c.iff1 and not c.ei_delay and not c.halted and c.pc in LOOP):
            return None
        if not r[r[0x31]] & 0x80 or r[0x0D] != r[0x10]:
            return None
        return dict(ram=np.frombuffer(bytes(m.ram), np.uint8).copy(),
                    vram=np.frombuffer(bytes(m.videoram), np.uint8).copy(),
                    sprites=np.frombuffer(bytes(m.spriteram), np.uint8).copy(),
                    latch1=np.array(m.latch1, np.uint8), latch2=np.array(m.latch2, np.uint8),
                    ppi=np.array(m.ppi, np.uint8), coins=np.array(m.coin_status + [m.coin_in], np.uint8),
                    inputs=np.array([m.sw00, m.sw01, m.sw100], np.uint8),
                    pos=np.array(m.bg_position), sp=np.array(c.sp), pc=np.array(c.pc))

    def lockstep(self, tag, row0):
        return Lockstep(tag, int(row0[DSW02]) & 0xFF, int(row0[DSW03]) & 0xFF)


class Lockstep:
    """logic_test.py's driver: the sim build and the port's reference, booted together, compared every frame."""
    AREAS = ((0x6000, 0x7000, 'ram'), (0x8000, 0x8400, 'videoram'), (0xA000, 0xA100, 'spriteram'))

    def __init__(self, tag, dsw02, dsw03):
        self.r = r = SimRunner('zaxxon', tag, 'ZAXXON.PRG', bad=('z80_badpc',))
        self.sym, self.mem = r.sym, r.mem
        self.wait, self.done = r.sym['sim_wait'], r.sym['sim_frame_done']
        self.a6 = r.sym['g_block'] + 0x8000
        self.m = m = ZaxxonPort(dsw02, dsw03)
        m.cpu.afmask = 0xc1
        for a_, v in ((0x7F00, 0), (0x7F01, 0), (0x7F02, dsw02), (0x7F03, dsw03), (0x7F04, 0)):
            self.mem.w8(self.addr(a_), v)
        merged = set()
        for line in (build_dir('zaxxon') / 'code_main.s').read_text().splitlines():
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
        self.keys, self.last, self.frame, self.frames = 0, None, 0, 0
        r.run_to({self.wait})
        m.frame = -1
        m.run_to_idle()
        m.booted = True
        self.compare(-1)
        self.rows(-1)

    def addr(self, a):
        return self.a6 + (a if a < 0x8000 else a - 0x10000)

    def compare(self, f):
        m, mem = self.m, self.mem
        sp = m.cpu.sp
        for lo, hi, name in self.AREAS:
            want = bytes(getattr(m, name))
            got = self.r.read(self.addr(lo), hi - lo)
            diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and lo + i not in self.dead and
                    not (sp - 64 <= lo + i < sp)]
            if diff:
                raise RuntimeError('frame %d: %d RAM differences, ref pc %04x %s' % (
                    f, len(diff), m.cpu.pc, [(hex(a_), hex(got[a_ - lo]), hex(want[a_ - lo])) for a_ in diff[:12]]))
        latch = [mem.r8(self.addr(0xFFF0 + i)) & 1 for i in range(4)] + [mem.r8(self.addr(0xFFF8 + i)) & 1
                                                                         for i in range(4)]
        if latch != m.latch2:
            raise RuntimeError('frame %d: U56 %s, reference %s' % (f, latch, m.latch2))
        pos = mem.r8(self.addr(0xFFF8)) | ((mem.r8(self.addr(0xFFF9)) & 7) << 8)
        if pos != m.bg_position:
            raise RuntimeError('frame %d: background position %03x, reference %03x' % (f, pos, m.bg_position))
        ppi = [mem.r8(self.addr(0xFF3C + i)) for i in range(3)]
        if ppi != m.ppi[:3]:
            raise RuntimeError('frame %d: 8255 ports %s, reference %s' % (f, ppi, m.ppi[:3]))
        got = mem.r8(self.sym['coin_status'])
        want = (m.coin_status[0] << 5) | (m.coin_status[1] << 6) | (m.coin_status[2] << 7)
        if got != want:
            raise RuntimeError('frame %d: coin latches %02x, reference %02x' % (f, got, want))

    def rows(self, f):
        mem, sym = self.mem, self.sym
        now = self.r.read(self.addr(0x8000), 0x400)
        marks = self.r.read(sym['cell_dirty'], 1024)
        listed = sorted(mem.r16(sym['cell_list'] + 2 * k)
                        for k in range((mem.r32(sym['cell_ptr']) - sym['cell_list']) // 2))
        if listed != sorted(i for i in range(1024) if marks[i]):
            raise RuntimeError('frame %d: cell_list and cell_dirty disagree' % f)
        if self.last is not None and not mem.r8(sym['tiles_all']):
            for i in range(0x400):
                if now[i] != self.last[i] and not marks[i]:
                    raise RuntimeError('frame %d: %04x changed, its cell not listed (a writer missing in gen.py)' % (
                        f, 0x8000 + i))
        self.last = now
        self.r.write(sym['cell_dirty'], bytes(1024))
        mem.w32(sym['cell_ptr'], sym['cell_list'])
        mem.w8(sym['tiles_all'], 0)

    def cut(self, snap, k):
        """both sides get the snapshot's RAM, video and sprite RAM, latches, 8255 and coin latches"""
        m, mem, sym = self.m, self.mem, self.sym
        # the port's reference idles at $01F4 with the loop's SP, as the board's foreground before its IRQ
        if m.cpu.pc != ZaxxonPort.IDLE or m.cpu.sp != int(snap['sp']):
            raise SystemExit('snapshot %d: the board idles with SP %04x (pc %04x), the port with SP %04x (pc %04x)' % (
                k, int(snap['sp']), int(snap['pc']), m.cpu.sp, m.cpu.pc))
        for (lo, hi, name), key in zip(self.AREAS, ('ram', 'vram', 'sprites')):
            blk = bytes(snap[key])
            getattr(m, name)[:] = blk
            self.r.write(self.addr(lo), blk)
        m.latch1 = [int(v) for v in snap['latch1']]
        m.latch2 = [int(v) for v in snap['latch2']]
        m.bg_position = pos = int(snap['pos'])
        if m.latch2[4] != pos & 1 or m.latch2[5] != pos >> 8 & 1:
            raise SystemExit('snapshot %d: U56 Q4 / Q5 %d %d, the position %03x' % (k, m.latch2[4], m.latch2[5], pos))
        m.ppi = [int(v) for v in snap['ppi']]
        m.coin_status = [int(v) for v in snap['coins'][:3]]
        m.coin_in = self.keys = int(snap['coins'][3]) & 3
        m.irq_line = False
        for n, v in enumerate(m.latch1):
            mem.w8(self.addr(0xC000 + n), v)
        for i in range(4):
            mem.w8(self.addr(0xFFF0 + i), m.latch2[i])
        mem.w8(self.addr(0xFFF8), pos & 0xFF)
        mem.w8(self.addr(0xFFF9), pos >> 8)
        mem.w8(self.addr(0xFFFA), m.latch2[6])
        mem.w8(self.addr(0xFFFB), m.latch2[7])
        for i in range(4):
            mem.w8(self.addr(0xFF3C + i), m.ppi[i])
        st = (m.coin_status[0] << 5) | (m.coin_status[1] << 6) | (m.coin_status[2] << 7)
        mem.w8(sym['coin_status'], st)
        sw100 = int(snap['inputs'][2])
        mem.w8(sym['sw100_keys'], sw100)
        mem.w8(self.addr(0x7F04), (sw100 & 0x1F) | st)
        self.dead.clear()
        mem.w8(sym['tiles_all'], 1)
        self.last = None

    def step(self, row):
        m, mem, r, sym = self.m, self.mem, self.r, self.sym
        m.sw00, m.sw01, m.sw100 = int(row[SW00]) & 0xFF, int(row[SW01]) & 0xFF, int(row[SW100]) & 0x1F
        k = int(row[COIN]) & 3
        coins(m, k)
        # the runtime's inputs: SW00, SW01, the start keys and the coin keys' edges (as the VBL makes them)
        mem.w8(self.addr(0x7F00), m.sw00)
        mem.w8(self.addr(0x7F01), m.sw01)
        mem.w8(sym['sw100_keys'], m.sw100)
        presses = k & ~self.keys
        self.keys = k
        st = mem.r8(sym['coin_status'])
        for n in range(2):
            if presses & (1 << n) and mem.r8(self.addr(0xC000 + n)) & 1:
                st |= 0x20 << n
        mem.w8(sym['coin_status'], st)
        mem.w8(self.addr(0x7F04), (m.sw100 & 0x1F) | st)
        mem.w8(sym['vbl_pending'], 1)
        f = self.frame
        m.frame = f
        m.run_frame_port()
        r.resume()
        if r.run_to({self.done, sym['sim_render_start']}) != self.done:
            r.resume()
            r.run_to({self.done})
        self.compare(f)
        r.resume()
        r.run_to({self.wait})
        self.rows(f)
        self.frame += 1
        self.frames += 1

    def state(self):
        r = self.m.ram
        return dict(score=max(bcd(r[SCORE - 0x6000:SCORE - 0x5FFD]), 0), lives=r[LIVES - 0x6000])

    def summary(self):
        return ' (RAM, video and sprite RAM, U56, the background position, the 8255, the coin latches; every video ' \
               'RAM change marked)'


if __name__ == '__main__':
    main(ZaxxonGame())
