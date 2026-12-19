"""engine/rt/ikbd.s against byte streams of the IKBD, with overruns as Hatari's acia.c models them.

Assembles a handler loop around ikbd_byte that logs every key byte and joystick packet, feeds it a stream (the ACIA:
$FFFC00 bit 0 while bytes are left; a lost byte sets OVRN after the byte before it is read, as on the MC6850) and
checks the log and quit_flag.

    python engine/ikbd_test.py
"""
import subprocess
import sys
import tempfile
from pathlib import Path

from machine68k import CPUType, Machine, Register as R

from paths import VASM, RT_INCLUDE

ORG = 0x1000
VARS = 0x3000
LOG = 0x4000
SOURCE = """
KEY_ESC = $01
	include	"ikbd.s"
	org	$%x
	bra.w	start
done:	bra.s	done			; (ORG+4)
start:	lea	$%x,a1			; the log
.again:
	ikbd_byte
.not_esc:
	move.b	d2,(a1)+		; a key: its byte
	bra	.again
.packet_byte:
	clr.b	ikbd_state
	move.b	#$ee,(a1)+		; a joystick packet: $EE, 1 / 2, data, the byte as received
	move.b	d0,(a1)+
	move.b	d1,(a1)+
	move.b	d2,(a1)+
	bra	.again
.done:
	move.l	a1,$%x
	bra	done
	org	$%x
send:	ikbd_interrogate		; (SEND)
	bra	done
	org	$%x
quit_flag:	ds.b	1		; (VARS)
	ikbd_vars
	even
""" % (ORG, LOG, VARS + 8, ORG + 0x800, VARS)
SEND = ORG + 0x800

LOST = object()


def run(stream):
    """stream: bytes, a LOST before a byte loses it -> (log bytes, quit_flag)"""
    queue = []                  # [byte, overrun after it]
    lose = False
    for b in stream:
        if b is LOST:
            lose = True
        elif lose:
            lose = False
            assert queue, "a lost byte needs one before it"
            queue[-1][1] = True
        else:
            queue.append([b, False])
    m = Machine(CPUType.M68000, 1024)
    cpu, mem = m.cpu, m.mem
    state = {"sr_ovrn": False}

    def read(addr):
        a = addr & 0xFFFFFF
        if a == 0xFFFC00:
            return (1 if queue else 0) | 0x02 | (0x20 if state["sr_ovrn"] else 0)       # (the transmitter is ready)
        if a == 0xFFFC02:
            b, ovrn = queue.pop(0)
            state["sr_ovrn"] = ovrn
            return b
        return 0

    sent = []

    def write(addr, value):
        if addr & 0xFFFFFF == 0xFFFC02:
            sent.append(value & 0xFF)

    mem.set_special_range_read_func(0xFF0000, 0, read)       # (byte accesses: the ACIA registers)
    mem.set_special_range_write_func(0xFF0000, 0, write)
    mem.w_block(ORG, BIN)
    cpu.pulse_reset()
    cpu.w_reg(R.A7, 0x8000)
    cpu.w_sr(0x2700)
    cpu.w_pc(ORG)
    for _ in range(50):
        cpu.execute(1000)
        if cpu.r_pc() == ORG + 4:
            break
    else:
        sys.exit("ikbd_test: did not finish (pc %x)" % cpu.r_pc())
    end = mem.r32(VARS + 8)
    return bytes(mem.r8(a) for a in range(LOG, end)), mem.r8(VARS)


def send_check(reply, imrb=0x40):
    """ikbd_interrogate: $16 to the keyboard's ACIA, the reply read from it (bytes before the $FD dropped), the ACIA's
    interrupt masked meanwhile and restored -> (sent bytes, bytes left, ikbd_hold, ikbd_mouse, IMRB writes, IMRB,
    ikbd_reply)"""
    m = Machine(CPUType.M68000, 1024)
    cpu, mem = m.cpu, m.mem
    sent, queue, imr_writes = [], list(reply), []
    regs = {0xFFFA15: imrb}

    def read(addr):
        a = addr & 0xFFFFFF
        if a == 0xFFFC00:
            return 0x02 | (1 if queue else 0)
        if a == 0xFFFC02:
            return queue.pop(0)
        return regs.get(a, 0)

    def write(addr, value):
        a = addr & 0xFFFFFF
        if a == 0xFFFC02:
            sent.append(value & 0xFF)
        elif a in regs:
            regs[a] = value & 0xFF
            imr_writes.append(value & 0xFF)

    mem.set_special_range_read_func(0xFF0000, 0, read)
    mem.set_special_range_write_func(0xFF0000, 0, write)
    mem.w_block(ORG, BIN)
    cpu.pulse_reset()
    cpu.w_reg(R.A7, 0x8000)
    cpu.w_sr(0x2700)
    cpu.w_pc(SEND)
    for _ in range(20000):                  # (no reply: the timeout, about 2.2 M cycles)
        cpu.execute(1000)
        if cpu.r_pc() == ORG + 4:
            break
    else:
        sys.exit("ikbd_test: ikbd_interrogate did not finish (pc %x)" % cpu.r_pc())
    assert cpu.r_reg(R.A7) == 0x8000, "ikbd_interrogate left the stack changed"
    return (sent, len(queue), mem.r8(VARS + 4), mem.r8(VARS + 5), imr_writes, regs[0xFFFA15],
            [mem.r8(VARS + 6), mem.r8(VARS + 7)])


def J(port, data, raw=None):
    """a joystick packet in the log: port 1 / 2, the data (port 0's filtered), the byte as received (default: data)"""
    return [0xEE, port, data, data if raw is None else raw]


CASES = [
    # (name, stream, expected log, quit)
    ("keys", [0x4B, 0xCB, 0x1D, 0x9D], [0x4B, 0xCB, 0x1D, 0x9D], False),
    ("Esc tap", [0x01, 0x81], [], True),
    ("Esc, a key between", [0x01, 0x4B, 0x81], [0x4B], False),
    ("Esc, a joystick packet between", [0x01, 0xFF, 0x08, 0x81], J(2, 0x08), False),
    ("joystick up", [0xFF, 0x01, 0xFF, 0x81, 0xFF, 0x00], J(2, 0x01) + J(2, 0x81) + J(2, 0x00), False),
    ("joystick 0", [0xFE, 0x04], J(1, 0x04), False),
    ("mouse packet skipped", [0xF8, 0x01, 0x02, 0x4B], [0x4B], False),
    ("status packet skipped", [0xF6, 1, 1, 1, 1, 1, 1, 0x81, 0x4B], [0x4B], False),
    ("absolute mouse skipped", [0xF7, 1, 0x81, 2, 3, 4, 0x02], [0x02], False),
    ("time of day skipped", [0xFC, 1, 0x81, 2, 3, 4, 5, 0x4B], [0x4B], False),
    # the interrogation's reply ($FD, joystick 0, joystick 1) is what port 0 held at the start: ignored until released,
    # and delivered as a joystick 0 packet of the filtered state
    ("reply, nothing held", [0xFD, 0x00, 0x00, 0xFE, 0x04], J(1, 0x00) + J(1, 0x04), False),
    ("reply, then a key", [0xFD, 0x01, 0x81, 0x4B], J(1, 0x00, 0x01) + [0x4B], False),
    ("held at start: packet before the reply is undone, equal ones ignored until released",
     [0xFE, 0x04, 0xFD, 0x04, 0x00, 0xFE, 0x04, 0xFE, 0x00, 0xFE, 0x04],
     J(1, 0x04) + J(1, 0x00, 0x04) + J(1, 0x00, 0x04) + J(1, 0x00) + J(1, 0x04), False),
    ("held at start: the reply first", [0xFD, 0x04, 0x00, 0xFE, 0x04, 0xFE, 0x00, 0xFE, 0x04],
     J(1, 0x00, 0x04) + J(1, 0x00, 0x04) + J(1, 0x00) + J(1, 0x04), False),
    ("held at start: fire", [0xFD, 0x80, 0x00, 0xFE, 0x80, 0xFE, 0x00, 0xFE, 0x80],
     J(1, 0x00, 0x80) + J(1, 0x00, 0x80) + J(1, 0x00) + J(1, 0x80), False),
    ("held at start: two bits, one let go", [0xFD, 0x06, 0x00, 0xFE, 0x02, 0xFE, 0x00, 0xFE, 0x06],
     J(1, 0x00, 0x06) + J(1, 0x00, 0x02) + J(1, 0x00) + J(1, 0x06), False),
    ("held at start: a new direction passes", [0xFD, 0x04, 0x00, 0xFE, 0x05, 0xFE, 0x01],
     J(1, 0x00, 0x04) + J(1, 0x01, 0x05) + J(1, 0x01), False),
    ("held at start: joystick 1 is not filtered", [0xFD, 0x04, 0x04, 0xFF, 0x04],
     J(1, 0x00, 0x04) + J(2, 0x04), False),
    # a mouse in port 0: opposite directions (its quadrature lines are both low in one phase of four)
    ("mouse: left + right", [0xFE, 0x04, 0xFE, 0x0C, 0xFE, 0x04, 0xFE, 0x81],
     J(1, 0x04) + J(1, 0x00, 0x0C) + J(1, 0x00, 0x04) + J(1, 0x00, 0x81), False),
    ("mouse: up + down", [0xFE, 0x03, 0xFE, 0x01], J(1, 0x00, 0x03) + J(1, 0x00, 0x01), False),
    ("mouse: left + right + fire", [0xFE, 0x8C, 0xFE, 0x80], J(1, 0x00, 0x8C) + J(1, 0x00, 0x80), False),
    ("mouse in the reply", [0xFD, 0x0C, 0x00, 0xFE, 0x01], J(1, 0x00, 0x0C) + J(1, 0x00, 0x01), False),
    ("mouse leaves joystick 1 alone", [0xFE, 0x0C, 0xFF, 0x0C, 0xFF, 0x81], J(1, 0x00, 0x0C) + J(2, 0x0C) + J(2, 0x81), False),
    ("diagonals and fire are a joystick's", [0xFE, 0x05, 0xFE, 0x86, 0xFE, 0x0A, 0xFE, 0x00],
     J(1, 0x05) + J(1, 0x86) + J(1, 0x0A) + J(1, 0x00), False),
    ("joystick 0 unused bits", [0xFE, 0x74], J(1, 0x04, 0x74), False),
    # lost bytes in the reply
    ("reply: joystick 1's byte lost", [0xFD, 0x04, LOST, 0x00, 0xFE, 0x04], J(1, 0x00, 0x04), False),
    ("reply: joystick 0's byte lost", [0xFD, LOST, 0x04, 0x00, 0xFE, 0x04], J(1, 0x04), False),
    ("reply: header lost", [0x4B, LOST, 0xFD, 0x04, 0x00, 0xFE, 0x04], [0x4B, 0x00] + J(1, 0x04), False),  # (joystick 1's byte read as the key 0, which no port has)
    # a lost joystick header: its "up" / "up + fire" data bytes are not Esc
    ("lost header, up", [0x4B, LOST, 0xFF, 0x01, 0xFF, 0x81], [0x4B] + J(2, 0x81), False),
    ("lost header twice", [0x4B, LOST, 0xFF, 0x01, 0xCB, LOST, 0xFF, 0x81], [0x4B, 0xCB], False),
    # a lost data byte: the packet is dropped, the next header is read as one
    ("lost data", [0xFF, LOST, 0x01, 0xFF, 0x81, 0x4B], J(2, 0x81) + [0x4B], False),
    ("lost key byte", [0x4B, LOST, 0xCB, 0x1D], [0x4B, 0x1D], False),
    ("lost Esc press", [0x4B, LOST, 0x01, 0x81], [0x4B], False),
    ("lost in a mouse packet", [0xF8, 0x01, LOST, 0x02, 0x4B], [0x4B], False),
]


def main():
    global BIN
    with tempfile.TemporaryDirectory() as tmp:
        src, out = Path(tmp) / "t.s", Path(tmp) / "t.bin"
        src.write_text(SOURCE)
        r = subprocess.run([VASM, "-Fbin", "-quiet", "-I", str(RT_INCLUDE), "-o", str(out), str(src)],
                           capture_output=True, text=True)
        if r.returncode:
            sys.exit(r.stdout + r.stderr)
        BIN = out.read_bytes()

    fails = 0
    for name, stream, want, quit in CASES:
        log, q = run(stream)
        if list(log) != want or bool(q) != quit:
            print("%s: log %s quit %d, expected %s quit %d" % (name, log.hex(" "), bool(q), bytes(want).hex(" "),
                                                               quit))
            fails += 1
    # (reply bytes, expected ikbd_hold, ikbd_mouse, bytes left, ikbd_reply)
    for name, reply, hold, mouse, left, kept in (
            ("nothing held", [0xFD, 0x00, 0x00], 0x00, 0, 0, [0x00, 0x00]),
            ("left held", [0xFD, 0x04, 0x00], 0x04, 0, 0, [0x04, 0x00]),
            ("left + fire, unused bits", [0xFD, 0xF4, 0x00], 0x84, 0, 0, [0xF4, 0x00]),
            ("before the reply: a startup packet, a key", [0xFE, 0x04, 0x4B, 0xCB, 0xFD, 0x06, 0x80], 0x06, 0, 0,
             [0x06, 0x80]),
            ("left + right: a mouse", [0xFD, 0x0C, 0x00], 0x0C, 1, 0, [0x0C, 0x00]),
            ("up + down: a mouse", [0xFD, 0x03, 0x00], 0x03, 1, 0, [0x03, 0x00]),
            ("joystick 1 is not filtered", [0xFD, 0x00, 0x0C], 0x00, 0, 0, [0x00, 0x0C]),
            ("bytes after the reply are left", [0xFD, 0x00, 0x00, 0x4B], 0x00, 0, 1, [0x00, 0x00]),
            ("no reply", [], 0x00, 0, 0, [0x00, 0x00]),
            ("a cut reply", [0xFD, 0x04], 0x04, 0, 0, [0x04, 0x00])):
        for imrb in (0x40, 0x00):
            sent, rest, got_hold, got_mouse, imr, imr_end, got_kept = send_check(reply, imrb)
            want_imr = [imrb & ~0x40, imrb]
            if ((sent, rest, got_hold, bool(got_mouse), imr_end, imr, got_kept)
                    != ([0x16], left, hold, bool(mouse), imrb, want_imr, kept)):
                print("ikbd_interrogate %s (IMRB %02x): sent %s, %d bytes left, hold %02x, mouse %d, IMRB writes %s, ends %02x,"
                      " reply kept %s" % (name, imrb, bytes(sent).hex(" "), rest, got_hold, got_mouse, imr, imr_end,
                                          bytes(got_kept).hex(" ")))
                fails += 1
    print("ikbd_test:", "FAIL (%d)" % fails if fails else "ok (%d streams, ikbd_interrogate)" % len(CASES))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
