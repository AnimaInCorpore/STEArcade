"""MARP recordings (replay.marpirc.net: whole expert games recorded in MAME / WolfMAME) as per-frame input values.

    python engine/marp.py <recording.zip | .inp> [--ports N] [--show 0:20]    # what a recording holds

The recordings of the released ports are kept in assets/roms/marp/<set>/ (gitignored, like the ROM sets; the list and
how they were chosen: docs/marp.md).  `load()` reads every format they come in and returns the values the board's
input ports read, frame by frame, in the order the recording stores them:

  raw       WolfMAME up to 0.106 (and its 0.9x): a 32-byte header (the set name in 9 bytes, 'W' and the version
            byte, then reserved), then one record a frame: 30 big-endian u32 port values and one more u32
  XINP      MAME / WolfMAME 0.107-0.130: a 72-byte header ('XINP', the set name, the version string, the start
            time), then 132-byte records: three u32 (the frame's time, the speed), then 30 big-endian u32 ports
  MAMEINP   0.131 on (format 3.0 / 3.5): a 64-byte header ('MAMEINP\\0', the start time, the format at 0x10/0x11,
            the set at 0x14, the version string at 0x20), then a zlib stream of records: the frame's time (s32
            seconds, s64 attoseconds), the speed (u32), then per port two u32: the default value and the pressed
            bits; the board reads default XOR pressed.  Ports up to 0.16x in the driver's insertion order, later
            sorted by tag: map them by their values (the DIP switches) and the driver
  old       MAME 0.36: a 32-byte header (the set name), then 16 big-endian u16 port values a frame

A stream cut short (the recording stopped) is read to its last whole record.  The frame rate is the recording's
(the MAMEINP times; the others are the driver's: pass it to the replay).  Nothing here knows a game: each port's
replay maps the ports to its board (SYSTEM, P1, P2, DSW) and aligns the frames (docs/marp.md).
"""
import argparse
import os
import re
import struct
import sys
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SITE = "http://replay.marpirc.net/inp/"

# The recordings of the released ports (2026-12-15, docs/marp.md): the MARP set -> (the port's directory, the file,
# its directory on the site, MARP's listed score).  The listing's score is the one to reach: the file names round some
# (Time Pilot's says 2,903,800, the listing 2,903,700; Juno First's 30,150,191 against 30,150,190).
RECORDINGS = {
    "dkong":    ("dkong",    "up_dkong_1206800_wolf106.zip",        "1/a/1", 1_206_800),
    "1942":     ("1942",     "pro_1942_12367860_wolf169.zip",       "8/a/8", 12_367_860),
    "galaga":   ("galaga",   "bar_galaga_6169130_wolf183.zip",      "9/f/5", 6_169_130),
    "blktiger": ("blktiger", "fw666_blktiger_2006700_wolf184.zip",  "3/c/3", 2_006_700),
    "commando": ("commando", "jky_commando_1210700_wolf181.zip",    "e/9/3", 1_210_700),
    "gunsmoke": ("gunsmoke", "bbh_gunsmoke_1383750_wolf154.zip",    "2/c/6", 1_383_750),
    "gauntlet": ("gauntlet", "ter_gauntlet_1126715_wolf106.zip",    "d/d/1", 1_126_715),
    "kungfum":  ("kungfum",  "ppk_kungfum_970480_wolf106.zip",      "f/d/c", 970_480),
    "trojanr":  ("trojan",   "br_trojanr_121600_m36b5.zip",         "8/1/7", 121_600),
    "gyruss":   ("gyruss",   "kig666_gyruss_4217250_wolf106.zip",   "b/7/f", 4_217_250),
    "1943":     ("1943",     "vis_1943_3188080_wolf155.zip",        "a/b/0", 3_188_080),
    "bublbobl": ("bublbobl", "br_bublbobl_9999990_wolf288.zip",     "f/2/e", 9_999_990),
    "timeplt":  ("timeplt",  "dyo_timeplt_2903800_wolf106.zip",     "7/4/f", 2_903_700),
    "dkongjr":  ("dkongjr",  "dkg_dkongjr_1323200_wolf106.zip",     "5/5/2", 1_323_200),
    "puckman":  ("pacman",   "jhp_puckman_3333360_wolf178.zip",     "5/7/4", 3_333_360),
    "trackfld": ("trackfld", "ago_trackfld_94320_wolf95.zip",       "a/7/4", 94_320),
    "hyperspt": ("hyperspt", "ago_hyperspt_342370_wolf106.zip",     "4/e/7", 342_370),
    "pooyan":   ("pooyan",   "dyo_pooyan_1721950_wolf106.zip",      "f/5/b", 1_721_950),
    "mrdo":     ("mrdo",     "daz_mrdo_9999950_wolf216.zip",        "f/8/6", 9_999_950),
    "ladybug":  ("ladybug",  "jrv_ladybug_1103500_wolf185.zip",     "d/8/d", 1_103_500),
    "mpatrol":  ("mpatrol",  "zy_mpatrol_933810_wolf104.zip",       "a/d/1", 933_810),
    "mario":    ("mario",    "g68_mario_1702730_wolf131.zip",       "9/e/7", 1_702_730),
    "yiear":    ("yiear",    "han_yiear_9999900_wolf194.zip",       "1/4/f", 9_999_900),
    "sbasketb": ("sbasketb", "evl_sbasketb_314100_wolf177.zip",     "5/e/1", 314_100),
    "jailbrek": ("jailbrek", "pnw_jailbrek_9999900_wolf106.zip",    "7/b/0", 9_999_900),
    "dkong3":   ("dkong3",   "jrv_dkong3_14523000_wolf223.zip",     "1/1/4", 14_523_000),
    "junofrst": ("junofrst", "fw666_junofrst_30150191_wolf184.zip", "2/0/0", 30_150_190),
    "zaxxon":   ("zaxxon",   "fw666_zaxxon_2077100_wolf184.zip",    "a/8/b", 2_077_100),
    "galaxian": ("galaxian", "inx_galaxian_1769990_wolf106.zip",    "e/e/1", 1_769_990),
    "scramble": ("scramble", "elf_scramble_1918250_wolf106.zip",    "9/7/5", 1_918_250),
    "frogger":  ("frogger",  "pat_frogger_1033790_wolf108.zip",     "8/4/6", 1_033_790),
}


def marp_dir():
    """$MARP_DIR, else assets/roms/marp; in a git worktree without it, the main checkout's"""
    if os.environ.get("MARP_DIR"):
        return Path(os.environ["MARP_DIR"])
    d = ROOT / "assets" / "roms" / "marp"
    g = ROOT / ".git"
    if not d.exists() and g.is_file() and "gitdir:" in g.read_text():
        return Path(g.read_text().split("gitdir:")[1].strip()).parents[2] / "assets" / "roms" / "marp"
    return d


def recording_path(mset):
    """<marp_dir>/<set>/<file> of RECORDINGS (from SITE + its directory + the file; downloads need the user's OK)"""
    return marp_dir() / mset / RECORDINGS[mset][1]


def listed_score(path):
    """MARP's listed score of a recording: RECORDINGS' if it is one of them, else the file name's number"""
    name = Path(path).name
    for r in RECORDINGS.values():
        if r[1] == name:
            return r[3]
    m = re.search(r"_(\d+)_[a-z]+[0-9a-z]*\.(zip|inp)$", name)
    return int(m[1]) if m else None


@dataclass
class Recording:
    path: str
    format: str                 # raw / XINP / MAMEINP 3.x / old
    set: str
    version: str                # the recording MAME's version (string or the raw byte)
    ports: np.ndarray           # uint32 [frames, ports]: what the board reads
    times: np.ndarray = None    # float64 seconds of each frame (MAMEINP), else None
    extra: np.ndarray = None    # the raw records' 31st word (uint32), else None
    header: bytes = b""
    notes: list = field(default_factory=list)

    @property
    def frames(self):
        return len(self.ports)

    @property
    def fps(self):
        if self.times is not None and len(self.times) > 2:
            return 1.0 / float(np.median(np.diff(self.times[:2000])))
        return None


def read_inp_bytes(path):
    """The .inp in a MARP zip (the largest .inp member), or the file itself."""
    path = Path(path)
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.lower().endswith(".inp")]
            if not names:
                raise ValueError("%s holds no .inp" % path)
            name = max(names, key=lambda n: z.getinfo(n).file_size)
            return z.read(name)
    return path.read_bytes()


def _raw_records(body, nports=30, lead=0, trail=1, endian=">"):
    """Records of u32: `lead` words, `nports` port values, `trail` words (WolfMAME up to 0.106: 0 + 30 + 1; XINP:
    3 + 30 + 0); a partial last record is dropped.  -> (ports, the first extra word)"""
    words = lead + nports + trail
    n = len(body) // (4 * words)
    a = np.frombuffer(body[:n * 4 * words], dtype=endian + "u4").reshape(n, words)
    extra = a[:, 0] if lead else a[:, lead + nports]
    return a[:, lead:lead + nports].astype(np.uint32), extra.astype(np.uint32)


def _mameinp(b, nports=None):
    """MAMEINP 3.x: the zlib stream's records; the port count from the record size whose frame times step evenly."""
    d = zlib.decompressobj().decompress(b[64:])          # (a stream cut short: what there is)
    cands = []
    for p in ([nports] if nports else range(1, 40)):
        rec = 16 + 8 * p
        n = len(d) // rec
        if n < 3:
            continue
        a = np.frombuffer(d[:rec * min(n, 400)], np.uint8).reshape(-1, rec)
        t = a[:, 0:4].copy().view("<i4")[:, 0] + a[:, 4:12].copy().view("<i8")[:, 0] / 1e18
        dt = np.diff(t)
        if (dt > 0.005).all() and (dt < 0.05).all() and dt.std() < 1e-4:
            cands.append(p)
    if not cands:
        raise ValueError("MAMEINP: no record size gives evenly stepping frame times")
    p = nports or cands[0]
    rec = 16 + 8 * p
    n = len(d) // rec
    a = np.frombuffer(d[:n * rec], np.uint8).reshape(n, rec)
    t = a[:, 0:4].copy().view("<i4")[:, 0] + a[:, 4:12].copy().view("<i8")[:, 0] / 1e18
    pv = a[:, 16:].copy().view("<u4").reshape(n, p, 2)
    return pv[:, :, 0] ^ pv[:, :, 1], t, ["%d ports (record %d bytes; also fit: %s)" % (p, rec, cands)]


def load(path, nports=None):
    """A recording -> Recording (see the module's description)."""
    b = read_inp_bytes(path)
    if b[:8] == b"MAMEINP\0":
        ports, times, notes = _mameinp(b, nports)
        return Recording(str(path), "MAMEINP %d.%d" % (b[0x10], b[0x11]), b[0x14:0x20].split(b"\0")[0].decode("latin-1"),
                         b[0x20:0x40].split(b"\0")[0].decode("latin-1"), ports, times=times, header=b[:64], notes=notes)
    if b[:4] == b"XINP":
        # (0.108: a 72-byte header, then 132-byte records: three words (the frame's time and the speed), 30 ports)
        ports, extra = _raw_records(b[72:], lead=3, trail=0)
        return Recording(str(path), "XINP", b[7:16].split(b"\0")[0].decode("latin-1"),
                         b[16:48].split(b"\0")[0].decode("latin-1"), ports, extra=extra, header=b[:72])
    name = b[:9].split(b"\0")[0].decode("latin-1")
    if b[9:10] == b"W":
        ports, extra = _raw_records(b[32:])
        return Recording(str(path), "raw", name, "wolf%d" % b[10], ports, extra=extra, header=b[:32])
    # MAME 0.36: 16 u16 ports a frame
    n = (len(b) - 32) // 32
    a = np.frombuffer(b[32:32 + 32 * n], ">u2").reshape(n, 16).astype(np.uint32)
    return Recording(str(path), "old", name, "0.36", a, header=b[:32],
                     notes=["MAME 0.36: 16 u16 ports a frame (assumed from the record's repetition)"])


def used_ports(rec):
    """The ports that are not all zero, with their first value and how often they change."""
    out = []
    for i in range(rec.ports.shape[1]):
        col = rec.ports[:, i]
        if col.any():
            out.append((i, int(col[0]), int((np.diff(col) != 0).sum())))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("recording")
    ap.add_argument("--ports", type=int, help="MAMEINP: the port count (else from the record size)")
    ap.add_argument("--show", default="", help="frames to print, a:b")
    a = ap.parse_args()
    r = load(a.recording, a.ports)
    fps = r.fps
    print("%s: %s, set %s, %s, %d frames%s" % (Path(r.path).name, r.format, r.set, r.version, r.frames,
          (", %.3f fps, %.1f minutes" % (fps, r.frames / fps / 60)) if fps else ""))
    for n in r.notes:
        print("  " + n)
    for i, v0, ch in used_ports(r):
        print("  port %2d: first $%02X, %d changes" % (i, v0, ch))
    if r.extra is not None:
        print("  the 31st word: first %d, last %d, %d distinct" % (r.extra[0], r.extra[-1], len(np.unique(r.extra[:5000]))))
    if a.show:
        lo, hi = (int(x) for x in a.show.split(":"))
        used = [i for i, _, _ in used_ports(r)]
        for f in range(lo, min(hi, r.frames)):
            print("  %7d %s" % (f, " ".join("%02X" % r.ports[f, i] for i in used)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
