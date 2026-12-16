# Zaxxon (Sega, 1982) on the Atari STE

![Zaxxon on the STE (Hatari)](docs/screenshot.png)

**Status: Incomplete**

Sega's isometric shooter: fly through the fortresses and space, mind your altitude and your fuel, and meet the robot
Zaxxon.

* The game plays like the arcade: its logic matches the arcade's in tests, and its picture matches it pixel for pixel in
  the shown colours (two sets of 16 colours, one for each of the arcade's background colour banks).
* There is no sound: the arcade makes its sounds with analogue circuits, and the samples MAME uses are not part of the
  ROM set.
* Speed (measured 2026-11-27 in Hatari, 4 MB STE): about 96% of the arcade's speed in play (57 of 60 arcade frames a
  second) at about 21 pictures a second (16 or more nine times in ten); the attract mode runs faster.
* Not done: sound, the cocktail-table (two players facing each other) screen flip, the other sets (Super Zaxxon,
  Future Spy and the Zaxxon clones).

## Build and run

```sh
python port.py prepare zaxxon             # verify assets/roms/zaxxon.zip, unpack to assets/roms/extracted/zaxxon/
python port.py cover zaxxon               # coverage: ref/cover.py seeds 1-13 (~2 min in parallel)
python port.py build zaxxon               # -> run/zaxxon/ZAXXON.PRG (tools/build.py --sim: run/zaxxon_sim)
python port.py test zaxxon                # lock-step (seeds 1, 7, 10), render (seeds 1, 7), sprite edges
python port.py mame zaxxon                # the reference against MAME's picture (ref/mame_cmp_zaxxon.py)
powershell -File games/zaxxon/tools/hatari.ps1 -Frames 1500   # Hatari (hidden; AUTOPLAY), counters, stills
python games/zaxxon/tools/logic_test.py 8000 --seed 7   # the translation in lock-step with the reference
python games/zaxxon/tools/render_test.py 3000 --start 100 --every 3 [--prof]   # the STE picture against the reference
python games/zaxxon/tools/sprite_test.py  # made-up pictures: edges, shifts, holes, MAME's wrap, 64 KB crossings
```

Supply `assets/roms/zaxxon.zip` (MAME's parent set `zaxxon`; `docs/rom_manifest.json` has the 17 files' sizes, CRCs
and SHA-1s).  Nothing ROM-derived is in git: the graphics, colours and ROM image are made into `build/zaxxon/` and
assembled into the program.  `tools/hatari.ps1` takes the Python of `venv/` or, in a worktree without one,
`$env:STEARCADE_PYTHON`.  Paths are relative to this folder; `engine/`, `tools/`, `port.py` and `docs/` at the top are
the repository's.

## Controls

**5/6** coin 1 / 2, **1/2** start, **arrow keys** steer (up dives, down climbs, as the arcade's stick), **Space /
Control / Z** fire, **Esc** quits.  Joystick port 1 player 1, port 0 player 2 (the cocktail side's up and down swapped
as the board wires them); Jaguar pads as in the other ports.  DIP switches: MAME's defaults (3 lives, bonus 10000,
sound on, upright, 1 coin 1 credit); `-D DSW02=` / `-D DSW03=` at the build change them.

## State

* **Logic**: exact against the reference's port schedule.  `tools/logic_test.py`: RAM $6000-$6FFF, video RAM, sprite
  RAM, the U56 latches (IRQ enable, colour banks, background enable and position), the 8255's ports, the coin latches,
  every changed video RAM cell listed.  Seed 1 3,000 frames; seeds 4, 7 (MAME's lives, fuel and invincibility cheats:
  later fortresses, space, Zaxxon), 10 (two players), 11 (DIP switches), 12 (free play), 13 (the attract cycle) 12,000
  frames each (2026-11-27).
* **Picture**: exact in the shown colour indices: `tools/render_test.py` 0 differences in 2,900 consecutive pictures of
  seed 1 (attract and play) and in every 7th picture of 12,000 frames of seeds 4, 7, 10, 13; `tools/sprite_test.py`
  196 made-up pictures exact (both side edges at every shift, flips, holes, sprites under opaque and partial
  characters, MAME's wrap copies, 64 KB crossings, moving sequences with the background on and off and both colour
  banks).  Sprites clip at the picture's group-aligned left and right edges ([AGENTS.md](../../AGENTS.md)), whole into
  the guard lines above and below.  `BLIT_STATS=256`: every pass HOG, the longest 256 bus cycles.
* **The reference against MAME**: `ref/mame_cmp_zaxxon.py` (WolfMAME 0.248 binary; its `zaxxon_v.cpp` paths match the
  authoritative 0.286 source as far as the comparison reaches): 0 of 256 pens and 0 of 57,344 pixels differ at frames
  700, 1500, 2500, 4000 and 6000 (attract and its demo play, the background on).  The bank-1 colours and the cocktail
  flip were not in those frames.
* **Hatari** (F030Arcade build, STE, 4 MB, TOS 2.06): boot, attract, coin, start, play through fortress and space in
  the AUTOPLAY build (6,000 VBLs); no crash, no late border event.  Program 2.58 MB loaded (text, data, BSS).
* **Not done**, most important first: sound; the speed (below); the cocktail flip (`$C006`; the reference does not draw
  it either); Super Zaxxon and the other sets of the driver.  Translated but never run by the coverage: the test mode
  (NMI $0066 and $4A82-$4F3B; its `cpd` at $4B8F stops at `z80_unsupported`).

## How it works

MAME set `zaxxon` (`sega/zaxxon.cpp`, video `zaxxon_v.cpp`, sound `zaxxon_a.cpp`).  One Z80 at 3.04 MHz; its 24 KB
program is statically translated to 68000 code (`engine/z80x.py`) and checked against a reference board in lock-step.
The picture is MAME's ROT90 picture, 224 x 256, centred in the 320-pixel screen with the top and bottom borders open.

### The board and the reference

`tools/machine.py` follows MAME: 60 Hz, 264 lines of 384 pixel clocks (50,688 CPU cycles a frame), VBLANK and IRQ0 at
line 240, held until the handler writes U56 Q0 = 0.  Video RAM $8000-$83FF (32 x 32 characters, 2 bits, the colour from
the PROM u72 by cell row and column), sprite RAM $A000-$A0FF (32 sprites of 32 x 32, 3 bits; MAME draws offsets
$7C-$00 with its wrap copies), the background: a 256 x 4096 pixmap built from the tilemap ROMs (32 x 512 tiles of 3
bits, 16 colours), read by line y at row (y - 2 pos) & 4095 and column (x + $3F - y / 2) & 255: a shear that scrolls it
diagonally, wrapping every 256 lines.  Colours: 256 pens from the PROM mro16 through MAME's resistor networks
(`compute_resistor_weights`, ported).  The coin inputs are latches the program clears through U55.

### Translation

`tools/gen.py` translates from the coverage (`ref/cover.py`, seeds 1-13: random play, MAME's cheats, two players, the
DIP switches, the attract cycle) with leaf functions of up to 16 instructions emitted in place.  The inputs ($C000-$C003,
$C100) are read from $7F00-$7F04 (unmapped on the board), so the program's stores to U55 at the same addresses are plain
stores; the stores that clear a coin latch call `zx_coin_*`.  `call $002A` with a word table behind it ($023E) is a
table call.  The video RAM writers list their cells for the renderer.

### Schedule

The foreground is a task loop at $01F4; the IRQ handler queues tasks and counts frames in $600D.  The port's hook is
$01F4 with the queue empty and $600D equal to the foreground's copy $6010 (`machine.ZaxxonPort`): there the picture is
drawn when due, the next arcade frame awaited and the IRQ delivered with the token $7001 as its return address.  The
loop's round counter $600C feeds the random number ($19AE): it counts this schedule's rounds (deterministic), not the
arcade's, so the port cannot follow a recording.  Six arcade frames to five VBLs; MAX_SKIP 3.

### Picture

`src/render.s`; the method and its costs are in [speed.md](../../docs/speed.md) (its tables) and
[sprite-preparation.md](../../docs/sprite-preparation.md#what-the-ports-found).

* **The background is not a hardware-scrolled ring.**  On the screen MAME's sheared pixmap moves two pixels across and
  one line down per position step and wraps every 256 lines, and the character layer masks it into a diagonal band
  (opaque black characters, the band's edges drawn by characters $5C-$5F along the same 2:1 slope).  A ring would need
  black side bands (48 pixels each side) and twin columns and lines kept at every step: masked strips over all 512 lines
  of every ring (~50k cycles a ring and step, estimated).  Instead `tools/assets.py` shears the pixmap once into a strip
  of 256 lines x 4352 pixels in STE planes (557 KB; `V[(Y - pos) & 255][(X + 2 pos + 3856) & 4095]` is the picture's
  background, checked against MAME's formula) and each picture copies it into the character layer's transparent runs
  only: per picture line a list of runs (made again for the lines of changed characters; pixel-exact, so the diagonal
  edges need nothing more), a Blitter pass a run (HOP 2, OP 3, end masks at the run's ends, the skew of the window's
  x; skew, FXSR / NFSR and the source steps from per-shift tables).  The runs are generated code (`gen_runs`: per run
  its immediates, the Blitter registers written only where they differ from the run before), made again once the
  runs stayed unchanged for a picture; while they change, a loop interprets them.  Never FXSR with NFSR: Hatari's NFSR skips the last
  read and its shift, so the last word would take the word before (found by the render test: a one-pixel run).
* **The characters** are composed into an image of their own (F: black where transparent) when the video RAM changes
  them, with an opacity mask per line; each buffer gets the changed cells from F (movep.l).
* **Sprites**: each 32 x 32 sprite as two 16-pixel halves with `engine/sprite_programs.py` (code for the coverage's 144
  half shapes, the row path for the rest; baked per code byte, colour and half on first use), clipped at the side edges,
  whole into 32 guard lines above and below (MAME's wrap copies drawn where they reach the picture).  The characters are
  above the sprites: after each half, F's opaque pixels are copied back over it through the opacity mask (a masked
  one-word pass where a sprite word meets opaque pixels; 8-line bands without any skipped).
* **Colours**: two palettes, one per background colour bank ($FFFA, switched with the picture in the VBL): one STE index
  per background value, sprite pen and character pen for both banks, from a weighted k-means in Oklab over (bank 0,
  bank 1) colour pairs: 8 slots for the background's pairs, 7 for the sprites and the text, black fixed
  ([colours.md](../../docs/colours.md)).  The arcade shows up to 22 colours a frame (31 in the coverage); rare
  background pairs are the worst mapped (one bank-1 blue shows orange).

### Sound

Not implemented.  The board's 8255 triggers discrete circuits (ship engine, missiles, explosions, alarms); MAME plays
samples (`zaxxon_a.cpp`) that are not in the ROM set.  The translation keeps the 8255's port bytes ($FF3C-$FF3E,
compared in lock-step), ready for a player of synthesized effects.

## Speed

| Date | Setup | Logic | Pictures | Musashi cycles |
|---|---|---|---|---|
| 2026-11-27 | Hatari, `tools/hatari.ps1 -Frames 6000 -Avi 0` (AUTOPLAY: coin, start, scripted play), DEBUG build, 4 MB | play: 96%, median 57.5 arcade frames a second (2-s windows), min 35; 53.5 over the whole run | play: median 21 a second, 10th percentile 16, min 9; 24.4 over the run | logic ~48k an arcade frame in play (`logic_test.py`); a picture in play ~146k CPU + ~101k Blitter bus (`render_test.py --prof`) |
| 2026-11-27 | the same, `-D REN_RUNCODE=0` (the runs interpreted) | play: 92%, median 55, min 31; 52.1 over the run | play: median 17.5, 10th percentile 13, min 10.5; 21.1 over the run | a picture in play ~187k CPU + ~101k Blitter bus |

Where a picture's time goes (seed 1's play, Musashi, `render_test.py --prof`): the characters' priority restore over
the sprites ~37k CPU, the background's run code ~29k CPU and ~75k Blitter bus cycles (the copy itself: the floor of
this method), the per-sprite-half setup ~33k, the generated sprite code ~15k, the damage restore ~9k.  What made it
faster, newest first: the runs as generated code (`gen_runs`, 2026-11-27: the background 75k -> 29k CPU a picture in
play; seeds 1 / 4 / 7 / 13 169k / 208k / 225k / 201k -> 127k / 159k / 163k / 166k CPU a picture; Hatari play median 17.5
-> 21 pictures a second in an A/B of the same tree); per-shift tables for the skew and the source steps and stepped
line pointers in the interpreted copy (101k -> 75k); the priority restore inline with band skips.  The worst 2-second
windows (a heavy stretch of play: 31-35 arcade frames, 9-10.5 pictures a second in both builds) are logic as much as
picture.  Proposals not done (they keep the gameplay): the sprite setup with held registers (est. -15k), a cheaper
priority restore (per sprite, only the lines whose band has opaque words in its columns), and the hardware ring
estimated above (it would drop most of the background's bus cycles, at the cost of the band and twin maintenance).  The logic: ~2,100 Z80 instructions a frame in play, ~23 68000 cycles each.

## Tests and tools

* `tools/logic_test.py N --seed S`: lock-step against the reference (the compared state: State).
* `tools/render_test.py N --start F [--seed S] [--every K] [--prof] [--shots DIR]`: the STE picture against the
  reference; `--prof` the cycles of a picture by routine.  `tools/build.py --sim -D REN_RUNCODE=0`: the interpreted runs.
* `tools/sprite_test.py`: made-up pictures (edges, 16 shifts, holes, flips, MAME's wrap, characters over sprites, 64 KB).
* `tools/hatari.ps1`: Hatari (hidden), counters and stills (`-Avi 0`: no recording, for long runs).
* `ref/cover.py SEED [FRAMES]`: coverage; `ref/mame_cmp_zaxxon.py [frame ...]`: the reference against MAME.
* `tools/assets.py`: the strip, the characters, the sprites, the colours (prints the worst mapped colours).

## Lessons

### 2026-11-27: Hatari's NFSR with FXSR

A run whose source pixel lies right of its destination pixel in the word needs FXSR; when its source then needs one word
fewer than the reads, NFSR looks right, but Hatari's blitter (and `engine/sim.py`, which follows it) skips the last read
*and its shift*: the last destination word takes the word before.  Read the extra word instead.  2,900 pictures had
matched before a one-pixel run at the right shift met the case.

### 2026-11-27: the reference's shear constant

MAME's `draw_background` adds `((y >> 1) ^ 0xff) + 1 + 0x3f` (0x40 minus the one-pixel load delay): deriving the strip
from 0x40 matched only at small positions.  Check a derived formula against the reference over the whole range.

## Verification

A recorded expert game (MARP): `fw666_zaxxon_2077100_wolf184.zip` (WolfMAME 0.184, MAMEINP 3.5, 446,242 frames, 124
minutes; [docs/marp.md](../../docs/marp.md)), `ref/marp_replay.py`:

* **The reference follows it** (`marp_replay.py ref`, 2026-12-16): `machine.Zaxxon.run_frame` in MAME's schedule with
  the recording's ports (sorted by tag: COIN, DSW02 $7F, DSW03 $33, SERVICESW, SW00, SW01, SW100; a coin key sets its
  latch while U55 enables it), recording frame n driving reference frame n (MAME reads the first record at time 0).
  It plays the whole recording: 2,077,100 points, MARP's listed score (P1's six BCD digits at $6032 wrap twice).  It
  follows only with MAME's T-states for the (ix+d) instructions (`engine/z80.py` counted them 4 too many until
  2026-12-16): the task loop's rounds ($600C) feed the random number ($19AE), and with the old count the reference
  lost its lives within 9,000 frames.  100 minutes in Python (74 frames a second).
* **Cut and compare** (`marp_replay.py cut`, 2026-12-16): 148 snapshots of that run, one about every 3,000 frames where
  the next IRQ finds the foreground idle in its task loop ($01F4-$020F, the queue empty), each given to the port's
  reference (`ZaxxonPort`) and the translated program (`run/zaxxon_sim`, Musashi) and run 600 arcade frames in
  lock-step with the recording's inputs: 88,800 frames, RAM, video and sprite RAM, U56, the background position, the
  8255 and the coin latches exact, every video RAM change marked.  Six runs side by side, ~3 minutes each.  The first
  cuts found four `rst $28` handlers untranslated, where the STE program would have stopped (`z80_badpc`): $2B91,
  $2C29 and $38B7 (the discovery ended a table at its smallest entry, which in Zaxxon lies before the table:
  `rst28_forward`, `engine/discover.py`) and $600A's state 13, $2C3C (the table at $090C has code among its unused
  entries: `RST28_COUNTS` in `tools/gen.py`).  Since the Lady Bug and Mr. Do! cuts the stores of code no seed ran
  list their cells too (`discover.uncovered_writes`; a scan had found 12 unmarked video RAM stores here, e.g. $0CF6,
  $3560); all 148 cuts again on that build: exact.

No playthrough yet; the AUTOPLAY run in Hatari reaches play in the first fortress and space.  The game has no PPO
profile.  See the [status and full-game verification policy](../../docs/port-status.md).
