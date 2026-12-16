"""Hyper Sports: the main CPU's program (KONAMI-1, 48 KB at $4000) translated to 68000 code (engine/m6809x.py).

    from gen import generate; report = generate()   -> build/hyperspt/code_main.s, tables_main.s, main_info.s

The program is flat: virtual page = slot = address >> 13.  The opcode bytes are decrypted (m6809.konami1_opcode: the
first byte and the byte after $10 / $11), the operands are plain.  The 68000 side (src/hyperspt.s): the 6809's 64 KB
are one block, hs_mem (the sprite RAM, the video RAM, the RAM, the NVRAM and the ROM at their addresses), so every
slot's VB is hs_mem: a3 (slot 1: the direct page $30xx and the stack) and a4 (slot 0) hold the same base, and an
indexed access uses a4 whatever slot it touched.  The I/O ($1100-$16FF) and the video RAM's stores (the coverage's io
sites) go through main_io_r / main_io_w.  The idle point $41B1 is a native (hs_idle): it delivers the IRQ
(machine.HyperSportsPort).
"""
import collections
import os
import pickle
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / "engine")]
import m6809x
from m6809 import konami1_opcode
from machine import HyperSportsPort, load
from paths import build_dir, require_coverage

RESET, IRQ = 0x4000, HyperSportsPort.IRQ
SEEDS = [int(x) for x in os.environ.get("HS_SEEDS", "").split(",") if x] or range(1, 13)
NATIVES = {HyperSportsPort.IDLE: "hs_idle",
           0x4FBD: "nat_copy_4FBD", 0x4FD2: "nat_copy_4FD2",   # the sprite RAM and scroll copies (src/natives.s)
           0xA62B: "nat_div_A62B"}                              # the division (weightlifting)
ROM_FILES = ("c01", "c02", "c03", "c04", "c05", "c06")
# The jump tables (`LDX/LDY/LDU #T; LDA state; ASLA; JMP [A,X]`) whose code entries the coverage seeds did not all
# reach: T -> entries (each table ends where the next table or the data starts).  The MARP recording (2026-12-15,
# ref/marp_replay.py cut) reached 4C70, 4D10, 6376, 70BA, 8087, AD67, BEA1 and C5FC (main_badpc: "no code at"); a
# scan of every computed jump in the translated code found the others.
JUMP_TABLES = {0xD33A: 5,       # 450E: by <$20 (CCE2)
               0xD3C5: 6,       # 4A16: by <$28 (4C70, 4C97)
               0xD3DF: 7,       # 4D0E: by <$28 (4D10, 4DA4)
               0xD4DF: 10,      # 60A2: by <$2A (6376)
               0xD50F: 3,       # 637F (in 6376): by <$2A (63A8, 6448)
               0xD52B: 5,       # 65BE: (6B02)
               0xD565: 2,       # 6B08 (in 6B02): by <$2A (6B0A, 6B4F)
               0xD571: 14,      # 6BD5: by <$28 (70BA)
               0xD82E: 3,       # 8085: by ($3250), 0-2 (8087, 809E)
               0xD89A: 5,       # 8A33 (in 8A2D): by <$26
               0xEF15: 4,       # 96F7: by <$24 (8A2D)
               0xF2FF: 7,       # A6DA: by <$28 (AD67)
               0xF53F: 8,       # B3EA: by <$2C (B592)
               0xF810: 3,       # BF97: by ($34F4) (BEA1, BED4)
               0xF8D5: 4,       # C153: by <$2A (C1A1, C1C3, C28B)
               0xF8EB: 7,       # C35A: by <$69 (C35C)
               0xF903: 5,       # C4D9: by <$2A (C58A, C5A8, C5FC, C6D6)
               0xF90D: 4,       # C594 (in C58A): by <$2B & 3
               0xF915: 5,       # C5F3 (in C5A8): by <$2C
               0xF931: 5,       # C612 (in C5FC): by <$2C
               0xF93B: 10,      # C7C5 (in C7BF): by <$2E
               0xF94F: 5,       # C9A1 (in C993)
               0xF959: 4,       # CA31
               0xFE73: 7}       # CCE8 (in CCE2): by <$22


def table_roots(mem):
    return sorted({mem[t + 2*i] << 8 | mem[t + 2*i + 1] for t, n in JUMP_TABLES.items() for i in range(n)})


def image():
    """the 64 KB the 6809 sees at power-on: zero but the ROM at $4000-$FFFF"""
    mem = bytearray(0x10000)
    for i, n in enumerate(ROM_FILES):
        mem[0x4000 + i * 0x2000:0x6000 + i * 0x2000] = load(n)
    return bytes(mem)


def page_addr(p):
    return "hs_mem+$%04X" % (p << 13)


def load_cover():
    require_coverage("hyperspt", ["cover%d.pkl" % s for s in SEEDS])
    exec_ = collections.Counter()
    acc = collections.defaultdict(set)
    tg = collections.defaultdict(set)
    wraps, io = set(), set()
    returns = collections.Counter()
    for s in SEEDS:
        d = pickle.loads((build_dir("hyperspt") / ("cover%d.pkl" % s)).read_bytes())
        exec_.update(d["exec"])
        for v, x in d["acc"].items():
            acc[v] |= x
        for v, x in d["targets"].items():
            tg[v] |= x
        wraps |= d["wraps"]
        io |= {pc for pc, a, rw in d["io"]}
        returns.update(d.get("returns", {}))
    return exec_, acc, tg, wraps, io, returns


def program(cover):
    exec_, acc, tg, wraps, io, returns = cover
    mem = image()
    # one base for every slot: an indexed access uses a4 (slot 0) whatever slot the coverage saw
    flat = {v: {(rw, 0, 0, odd) for rw, sl, pg, odd in s} for v, s in acc.items()}
    prog = m6809x.Program("main", "M", lambda p: mem[p << 13:(p + 1) << 13], {p: p for p in range(2, 8)},
                          roots=[RESET, IRQ] + sorted(NATIVES) + table_roots(mem), exec_cover=set(exec_), acc_cover=flat, targets=tg,
                          page_addr=page_addr, io_sites=io, wrap_sites=wraps, dp=0x30, a3_slot=1, a4_slot=0,
                          natives={v: l for v, l in NATIVES.items()
                                   if '%04X' % v not in os.environ.get('HS_NO_NATIVES', '')},
                          opcode_reader=lambda rd: konami1_opcode(rd))
    # flat: every slot holds one page for good, so jumps, calls and returns need no page check; the 68030 forms the
    # 68000 runs too (m6809x Program.fast_forms: flags fixed through d7, returns compared most frequent first by the
    # coverage's counts of the returns to each point)
    prog.fixed_slots = tuple(range(8))
    prog.fast_forms = True
    prog.ret_weights = dict(returns) or dict(exec_)
    prog.call_summaries = True                  # (m6809x: a call's live flags from its callees' summaries)
    prog.video_inline = (0x2000, 0x3000, set(io))   # (m6809x: video RAM byte stores inline, main_io_w outside)
    return prog


def dispatch_tables(prog, code):
    """per code page a table of 8192 words, (the label - the page's base) / 2, its base the long before it (the stub
    main_pb_NN: jmp main_badpc before the page's first label, so 0 is a bad pc); the slots' list (8 longs)"""
    pages = {v >> 13 for v in code}                 # (a ROM page with data only has no table)
    lines = ["\tsection data,data", "\teven", "main_page_tables:"]
    for p in range(8):
        lines.append("\tdc.l %s" % ("main_pt_%02X" % p if p in pages else "main_bad_table"))
    for p in sorted(pages):
        lines.append("\tdc.l main_pb_%02X" % p)
        lines.append("main_pt_%02X:" % p)
        row = []
        for off in range(0x2000):
            v = (p << 13) | off
            row.append("(%s-main_pb_%02X)/2" % (prog.label(v), p) if v in code else "0")
            if len(row) == 16:
                lines.append("\tdc.w " + ",".join(row))
                row = []
    return lines


def page_bases(lines, prog, code):
    first = {}
    for v in sorted(code):
        first.setdefault(v >> 13, prog.label(v))
    starts = {lab + ":": p for p, lab in first.items()}
    out = []
    for line in lines:
        head = line.split("\t", 1)[0]
        if head in starts:
            out.append("main_pb_%02X:\tjmp main_badpc" % starts[head])
        out.append(line)
    return out


def generate():
    build = build_dir("hyperspt")
    prog = program(load_cover())
    lines, rep, em, code = m6809x.translate(prog)
    seen = [u for u in rep["unsupported"] if int(u.split()[0], 16) in prog.exec_cover]
    if seen:
        raise RuntimeError("observed instructions cannot be translated: %s" % seen)
    lines = page_bases(lines, prog, code)
    head = ["; generated by games/hyperspt/tools/gen.py (engine/m6809x.py): the main CPU", "\tsection text,code"]
    (build / "code_main.s").write_text("\n".join(head + lines) + "\n")
    (build / "tables_main.s").write_text("\n".join(dispatch_tables(prog, code)) + "\n")
    info = ["MAIN_RESET equ %s" % prog.label(RESET), "MAIN_IRQ equ %s" % prog.label(IRQ),
            "MAIN_IDLE_T equ %s_t" % prog.label(HyperSportsPort.IDLE)]
    (build / "main_info.s").write_text("\n".join(info) + "\n")
    return rep


if __name__ == "__main__":
    r = generate()
    print("instructions", r["instructions"], "unsupported", len(r["unsupported"]), "missing", len(r["missing"]),
          r["stats"])
    for u in r["unsupported"][:20]:
        print("   ", u)
