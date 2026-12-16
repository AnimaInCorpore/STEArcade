"""How long the frames took: python frametimes.py TIMES.BIN

A build with -D TIMES=1 -D DEBUG=1 --frames N starts MFP Timer D at every VBL (256 ticks
of 81.4 us, i.e. 652.8 CPU cycles) and records its count when the Z80 NMI(s) and when the
frame's drawing are done, with the skipped-VBL count, the palette bank, the NMIs so far
(the VBLs' and the main thread's hook's: six arcade frames in five VBLs), the Timer D ticks
of the hook's NMIs since the last record, the frames owed and the NMIs deferred so far (the
main thread's Z80 SP odd: the hook runs them); it writes the 8-byte records to TIMES.BIN
when it quits.  A frame during which a VBL was skipped ran into the next frame.
"""
import sys
from collections import Counter

TICK = 652.8                # CPU cycles per Timer D tick (prescaler 200)
FRAME = 160256              # CPU cycles per 50 Hz frame
FRAME_TICKS = FRAME / TICK  # 245.5
VBL_HZ = 8021247 / FRAME    # 50.05 (PAL STE)
ARCADE_HZ = 60.606          # the arcade's frame rate (MAME dkong: 6.144 MHz / 384 / 264)

d = open(sys.argv[1], "rb").read()
recs = [d[i:i + 8] for i in range(0, len(d) - 7, 8)]
nmi, ticks, banks, hook, nmis, owed = [], [], [], [], [], []
last_skip = recs[0][2]
last_nmi = recs[0][4]
skipped = 0
for t_nmi, t_end, skip, bank, n_nmi, t_hook, n_owed, n_odd in recs:
    banks.append(bank)
    a = (256 - t_nmi) & 0xFF
    b = (256 - t_end) & 0xFF
    over = (skip - last_skip) & 0xFF
    last_skip = skip
    skipped += over
    if over:
        b += over * 256           # the timer wrapped (once per 20.8 ms)
        if a > b:
            a += 256
    nmi.append(a)
    ticks.append(b)
    hook.append(t_hook)
    nmis.append((n_nmi - last_nmi) & 0xFF)
    last_nmi = n_nmi
    owed.append(n_owed)

n = len(ticks)
vbls = n + skipped                # (the first record's NMIs are not counted: they came before it)
frames = sum(nmis[1:])
rate = frames / (vbls - 1) * VBL_HZ
pct = lambda t: 100.0 * t / FRAME_TICKS
late = sum(1 for t in ticks if t >= FRAME_TICKS)
print("%d frames drawn in %d VBLs, %d (%.1f%%) ran into the next VBL" % (n, vbls, late, 100.0 * late / n))
print("arcade frames: %d, %.1f a second (%.1f%% of the arcade's %.2f); NMIs a VBL: %s" % (
    frames, rate, 100.0 * rate / ARCADE_HZ, ARCADE_HZ,
    ", ".join("%d: %d" % kv for kv in sorted(Counter(nmis[1:]).items()))))
print("average %.0f%% of a frame (Z80 NMI %.0f%%, drawing %.0f%%; the hook's NMIs %.1f%% more), max %.0f%% "
      "(NMI max %.0f%%, drawing max %.0f%%)" % (
          pct(sum(ticks) / n), pct(sum(nmi) / n), pct(sum(t - a for t, a in zip(ticks, nmi)) / n), pct(sum(hook) / n),
          pct(max(ticks)), pct(max(nmi)), pct(max(t - a for t, a in zip(ticks, nmi)))))
print("frame time, percent of a frame:")
hist = Counter(min(int(pct(t)) // 10 * 10, 200) for t in ticks)
for b in sorted(hist):
    bar = "#" * (hist[b] * 60 // n + (1 if hist[b] else 0))
    label = "%3d-%3d%%" % (b, b + 9) if b < 200 else "   200%+"
    print("  %s %5d %s" % (label, hist[b], bar))
worst = sorted(range(n), key=lambda i: -ticks[i])[:12]
print("longest frames (index: total = NMI + drawing, percent; bank):")
print("  " + ", ".join("%d: %.0f = %.0f + %.0f; %d" % (i, pct(ticks[i]), pct(nmi[i]), pct(ticks[i] - nmi[i]), banks[i]) for i in worst))
changes = sum(1 for i in range(1, n) if banks[i] != banks[i - 1])
print("palette bank changes (the tiles they recolour drawn again): %d" % changes)
print("frames owed at the records: %s; NMIs deferred to the hook (the Z80 SP odd in the VBL): %d" % (
    ", ".join("%d: %d" % kv for kv in sorted(Counter(owed).items())), (recs[-1][7] - recs[0][7]) & 0xFF))
