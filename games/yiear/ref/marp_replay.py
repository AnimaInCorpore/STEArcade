"""A MARP recording through Yie Ar Kung-Fu: the reference follows it in MAME's schedule, and the translated program is
checked in lock-step from states of the recorded game (cut and compare; docs/marp.md, engine/marp_replay.py).

    python ref/marp_replay.py ref [--frames N] [--every 3000] [--snaps S.npz] [--shift k]
    python ref/marp_replay.py cut <S.npz> [--lockstep 600] [--first i] [--count n] [--tag T]

The recording: engine/marp.py RECORDINGS['yiear'] (WolfMAME 0.194, MAMEINP 3.5, six ports sorted by tag: DSW1, DSW2,
DSW3, P1, P2, SYSTEM; DSW2 $5B, MAME's default).  Recording frame n drives reference frame n (shift 0).

`ref`: Board, machine.YieAr in the timing of the WolfMAME binaries that recorded and play it (0.169 to 0.194, an
old-style screen, measured in 0.169's debugger: 60.58 frames a second from power-on in the VBLANK, the IRQ at its start,
the NMI a 480 Hz timer).  Its RAM equals WolfMAME 0.169's playback (stack bytes aside) for the 40,000 frames compared,
and it plays the whole recording to the listed 9,999,900.  MAME 0.286's source has a raw 60.606 Hz screen and the NMI
every 16 lines.  The score: six BCD digits at $5210 (then a fixed 0; the high score at $521C); it stops at 999,990.
Snapshots: frames whose VBLANK finds the foreground in its
task loop ($807C-$8081: LDX <$DA; LDD ,X; ASLA; BCS) with the queue empty and the IRQ enabled (control bit 2, I
clear) - RAM, sprite RAM and video RAM $5000-$5FFF, the control latch, S.

`cut`: the sim build (run/yiear_sim) and machine.YieArPort boot together; at each snapshot both get its RAM and control
latch and run --lockstep frames with the recording's inputs, compared as logic_test.py compares (RAM, video RAM, the
control latch's NMI and IRQ enables, the sound writes: SN76489A data, VLM5030 control and data).
"""
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'tools'), str(HERE.parents[2] / 'engine')]
import marp_replay as R  # noqa: E402
import machine  # noqa: E402
from machine import YieAr, YieArPort  # noqa: E402

SCORE = 0x5210
LOOP = range(0x807C, 0x8082)
AREAS = ((0x5000, 0x6000),)
REFRESH = 60.58             # (WolfMAME 0.169 -listxml; the recording's frame times)
NMI_HZ = 480                # (the debugger: an NMI every 3200 cycles, whatever the frame)


class Board(YieAr):
    """machine.YieAr in WolfMAME 0.169-0.194's timing: the CPU and the screen start together, the screen in its VBLANK
    (the IRQ at k / 60.58 s, k = 1, 2, ...), the NMI a 480 Hz timer whose pulses reach the CPU while control bit 1 is
    set (the 6809's NMI is an edge)"""

    def __init__(self, dsw1, dsw2, dsw3, hz=machine.CPU_HZ):
        super().__init__(dsw1, dsw2, dsw3)
        self.hz = hz
        self.cpu.cycles += machine.SKEW          # (machine.YieAr: MAME 0.248's raw screen starts later)
        self.vk, self.nk = 1, 1
        self.next_vblank, self.next_nmi = self.vblank(1), self.nmi_at(1)

    def vblank(self, k):
        return int(k * self.hz / REFRESH)

    def nmi_at(self, k):
        return k * self.hz // NMI_HZ

    def run_frame(self):
        c = self.cpu
        while True:
            t = min(self.next_nmi, self.next_vblank)
            if t > c.cycles:
                c.run(t - c.cycles)
            if t == self.next_nmi:
                if self.control & 2:
                    c.nmi()
                self.nk += 1
                self.next_nmi = self.nmi_at(self.nk)
            if t == self.next_vblank:
                if self.control & 4:
                    c.set_irq(True)
                self.vk += 1
                self.next_vblank = self.vblank(self.vk)
                break
        self.frame += 1


class Lockstep(R.SimLockstep):
    PRG, MEM = 'YIEAR.PRG', 'ya_mem'
    IO = (('io_sys', 'system'), ('io_in1', 'in1'), ('io_in2', 'in2'))
    DSW = (('io_dsw1', 'dsw1'), ('io_dsw2', 'dsw2'), ('io_dsw3', 'dsw3'))
    AREAS = AREAS
    KIND = {'sn': 0, 'vc': 1, 'vd': 2}

    def boot_ref(self):
        self.m.boot()
        self.m.run_to_idle()
        self.m.booted = True

    def sound(self, f):
        mem, sym = self.mem, self.sym
        head = mem.r8(sym['snd_head'])
        got = [mem.r16(sym['snd_ring'] + 2 * ((self.snd + i) & 255)) for i in range((head - self.snd) & 255)]
        self.snd = head
        return got, [self.KIND[k] << 8 | v for fr, k, v in self.m.sound_log if fr == f]

    def compare(self, f):
        m, mem, sym = self.m, self.mem, self.sym
        sp = self.ref_sp()
        for lo, hi in self.AREAS:
            want = bytes(m.mem[lo:hi])
            got = bytes(mem.r_block(self.base + lo, hi - lo))
            diff = [lo + i for i in range(hi - lo) if want[i] != got[i] and not (sp - 64 <= lo + i < sp)]
            if diff:
                raise RuntimeError('frame %d: %d RAM differences, ref pc %04x %s' % (
                    f, len(diff), m.cpu.pc, [(hex(a), hex(got[a - lo]), hex(want[a - lo])) for a in diff[:12]]))
        ctl = mem.r8(sym['ya_ctl']) & 6
        if ctl != m.control & 6:
            raise RuntimeError('frame %d: control %02x, reference %02x' % (f, ctl, m.control))
        got, want = self.sound(f)
        if got != want:
            raise RuntimeError('frame %d: sound writes %s, reference %s' % (f, got[:12], want[:12]))

    def cut(self, snap, k):
        m, mem = self.m, self.mem
        blk = bytes(snap['ram'])
        m.mem[0x5000:0x6000] = blk
        mem.w_block(self.base + 0x5000, blk)
        m.control = int(snap['control'])
        mem.w8(self.sym['ya_ctl'], m.control)


class Game:
    mset = game = 'yiear'
    tag = 'yiear_sim'
    shift = 0
    hz = machine.CPU_HZ
    wrap = 10 ** 8                                  # (the score stops at 999,990 x 10: no wrap)
    compared = 'RAM, video RAM, the control latch and the sound writes exact'

    @staticmethod
    def inputs(rec):
        """-> SYSTEM, P1, P2, DSW1, DSW2, DSW3 (the recording's ports sorted by tag)"""
        r = (rec.ports[:, :6] & 0xFF).astype(np.uint8)
        return r[:, [5, 3, 4, 0, 1, 2]]

    @staticmethod
    def board(p, hz):
        return Board(int(p[0, 3]), int(p[0, 4]), int(p[0, 5]), hz=int(hz))

    @staticmethod
    def feed(m, row):
        m.system, m.in1, m.in2 = int(row[0]), int(row[1]), int(row[2])

    @staticmethod
    def score(m):
        s = R.bcd(m.mem[SCORE:SCORE + 3])
        return s * 10 if s >= 0 else -1

    @staticmethod
    def status(m):
        return dict()

    @staticmethod
    def idle(m):
        q = m.mem[YieArPort.QPTR] << 8 | m.mem[YieArPort.QPTR + 1]
        return m.cpu.pc in LOOP and m.mem[q] & 0x80 != 0 and m.control & 4 and not m.cpu.cc & 0x10

    @staticmethod
    def snap(m):
        return dict(ram=R.areas_of(m, AREAS), control=np.uint8(m.control), sp=np.int64(m.cpu.s))

    @staticmethod
    def lockstep(p, tag):
        return Lockstep('yiear', tag, YieArPort(int(p[0, 3]), int(p[0, 4]), int(p[0, 5])), Game.feed)


if __name__ == '__main__':
    R.main(Game)
