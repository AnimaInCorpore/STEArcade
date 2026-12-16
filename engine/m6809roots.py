"""Roots for a 6809 translation (engine/m6809x.py) beyond what the coverage ran: the code addresses a program names in
its data and its immediates.

A game's object scripts and state machines keep their handlers as words (tables behind `JMP [A,X]`, a sound's next
step in RAM) or load them with `LDU #handler` for a later `JMP ,U`.  A coverage seed reaches only the handlers its play
meets; MARP recordings reached others (docs/marp.md: Super Basketball $B05B, Jail Break $A058, $B7CE, $B7E5).  These
helpers find the candidates and keep those that look like code:

* `data_roots`: words of the data area and 16-bit immediates of executed loads (LDD / LDX / LDY / LDU #) that point
  into the code at the start of a basic block (right after an executed return, jump or branch-always);
* `continuation_roots`: the same immediates in translated code that no coverage run executed (a continuation named in
  code that other roots brought in: repeat to a fixed point);
* `computed_tables`: the tables of computed jumps in translated code (their entries are roots: Jail Break's $AC1D
  JSR [B,X] through $EC5D, in a routine no seed ran);
* `uncovered_io`: the I/O sites of translated code that no coverage run executed;

each kept only if it decodes as ordinary code up to its first jump (`plausible`) and everything it reaches before a
known instruction does too (`clean`).
"""
from m6809dis import decode

ENDS = ("ret", "jmp", "ijmp", "rti")


def plausible(rd, ops, dp, v, limit=24):
    """ordinary instructions (no undocumented opcode) from v up to a jump or return, at most `limit` of them"""
    pc = v
    for _ in range(limit):
        try:
            i = decode(rd, pc, dp, rd_op=ops)
        except Exception:
            return False
        if i.mn.upper().startswith("X") or i.mn.upper() in ("NOP2",) or i.flow == "halt":
            return False
        if i.flow in ENDS:
            return True
        pc += i.length
    return True


def clean(rd, ops, dp, v, exec_, lo, hi, limit=600):
    """everything reachable from v (fall-through, branches, calls) before a known instruction decodes as ordinary code
    inside [lo, hi)"""
    seen, work = set(), [v]
    while work and len(seen) < limit:
        pc = work.pop()
        while pc not in seen and pc not in exec_:
            seen.add(pc)
            if not lo <= pc < hi:
                return False
            try:
                i = decode(rd, pc, dp, rd_op=ops)
            except Exception:
                return False
            if i.mn.upper().startswith("X") or i.mn.upper() in ("NOP2",) or i.flow in ("halt", "swi", "wait"):
                return False
            if i.target is not None and i.flow in ("jmp", "jcc", "call"):
                work.append(i.target)
            if i.flow in ENDS:
                break
            pc += i.length
    return True


def _ends_imms(rd, ops, dp, pcs, keep_imm):
    ends, imm = set(), set()
    for pc in pcs:
        i = decode(rd, pc, dp, rd_op=ops)
        if i.flow in ENDS or i.mn.upper() in ("BRA", "LBRA"):
            ends.add(pc + i.length)
        t = i.text.upper().replace(" ", "")
        if keep_imm(pc) and t[:3] in ("LDD", "LDX", "LDY", "LDU") and t[3:5] == "#$" and len(t) == 9:
            imm.add(int(t[5:], 16))
    return ends, imm


def data_roots(mem, exec_, dp, ops, code, data, clean_hi=0xFFE0):
    """code addresses no coverage run reached, named by the data's words ([data[0], data[1])) or by the immediates of
    executed loads, inside code = (lo, end): block starts after an executed return / jump that decode as code"""
    rd = lambda a: mem[a & 0xFFFF]
    ends, imm = _ends_imms(rd, ops, dp, exec_, lambda pc: True)
    pool = {rd(a) << 8 | rd(a + 1) for a in range(data[0], data[1] - 1)}
    ok = lambda v: (code[0] <= v < code[1] and v not in exec_ and plausible(rd, ops, dp, v)
                    and clean(rd, ops, dp, v, exec_, code[0], clean_hi))
    return {v for v in pool if v in ends and ok(v)} | {v for v in imm if ok(v)}     # (an immediate may name a state inside a routine)


def continuation_roots(mem, code_map, exec_, dp, ops, code, clean_hi=0xFFE0, ldu_inside=False):
    """the immediates of loads in translated code (code_map: pc -> instruction, m6809x.discover's) that no coverage
    run executed, when they name a block start (after a return, jump or branch-always) inside code = (lo, end) that
    decodes as code and is not translated yet; with ldu_inside an `LDU #` may name a state inside a routine too (a
    program whose sequences keep their next step in U: Jail Break's $BCAC LDU #$BCD2)"""
    rd = lambda a: mem[a & 0xFFFF]
    ends, imm, ldu = set(), set(), set()
    for v, i in code_map.items():
        if i.flow in ENDS or i.mn.upper() in ("BRA", "LBRA"):
            ends.add(v + i.length)
        t = i.text.upper().replace(" ", "")
        if v not in exec_ and t[:3] in ("LDD", "LDX", "LDY", "LDU") and t[3:5] == "#$" and len(t) == 9:
            imm.add(int(t[5:], 16))
            if t[:3] == "LDU":
                ldu.add(int(t[5:], 16))
    return {v for v in imm if (v in ends or (ldu_inside and v in ldu)) and code[0] <= v < code[1] and v not in code_map
            and plausible(rd, ops, dp, v) and clean(rd, ops, dp, v, exec_, code[0], clean_hi)}


def computed_tables(code_map, back=6):
    """{site: table base} of the computed jumps and calls through a table (JMP / JSR [A|B|D,X|Y|U]) in translated code
    (code_map: m6809x.discover's) whose base register is loaded with an immediate (LDX / LDY / LDU #) at most `back`
    instructions before"""
    byend = {v + i.length: v for v, i in code_map.items()}
    out = {}
    for v, i in code_map.items():
        if not (i.mode == "idx" and i.arg.indirect and i.arg.kind in ("acc_a", "acc_b", "acc_d")
                and i.flow in ("ijmp", "icall")):
            continue
        w = v
        for _ in range(back):
            w = byend.get(w)
            if w is None:
                break
            t = code_map[w].text.upper().replace(" ", "")
            if t[:3] == "LD" + i.arg.reg.upper():
                if t[3:5] == "#$" and len(t) == 9:
                    out[v] = int(t[5:], 16)
                break
    return out


STORES = ("st", "clr", "neg", "com", "inc", "dec", "asl", "lsl", "lsr", "asr", "rol", "ror")


def uncovered_io(code_map, covered, dp, io_static, reads=False):
    """the sites of translated code that no coverage run executed and that must go through the runtime, for a port
    whose I/O sites are exactly the coverage's (m6809x Program.io_sites): an access with a static address (direct,
    extended, PC relative) where io_static(address, write) holds, and every store (ST, CLR) through a register or a
    pointer (its address is unknown: main_io_w takes every address); with reads, every load through one too (a port
    whose video RAM is read through the runtime).  A read-modify-write through a register stays a memory access
    (m6809x has no I/O form of most; in these programs they count object fields in RAM).  Jumps, calls and LEA are not
    accesses.  MARP: Jail Break's STA $2042 at
    $90D8, a routine no seed ran, left the scroll mode in the ctrl register unchanged (docs/marp.md)"""
    out = set()
    for v, i in code_map.items():
        if v in covered or i.mode not in ("dir", "ext", "idx") or i.flow in ("jmp", "ijmp", "call", "icall"):
            continue
        mn = i.mn[1:] if i.mn.startswith("x") else i.mn
        if mn.startswith("lea") or mn.startswith("j") or mn in ("bsr", "lbsr"):
            continue
        write = mn.startswith("st") or mn in STORES
        if i.mode == "dir":
            a = dp << 8 | i.arg
        elif i.mode == "ext":
            a = i.arg
        elif not i.arg.indirect and i.arg.kind in ("pcr8", "pcr16"):
            a = i.arg.addr
        else:
            a = None
        if a is not None:
            if io_static(a, write) or io_static((a + 1) & 0xFFFF, write):     # (a word's second byte too)
                out.add(v)
        elif mn.startswith("st") or mn == "clr" or reads and not write:
            out.add(v)
    return out
