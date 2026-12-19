# Time Pilot (Konami, 1982) on the Atari STE

![Time Pilot on the STE (Hatari)](docs/screenshot.png)

**Status: Incomplete**

Konami's 1982 shoot-'em-up in which your plane fights through five eras of air war, from biplanes to UFOs.

* The game plays exactly like the arcade: its logic and its picture match the arcade's in tests, colours included
  (squeezed into the STE's 16 colours).
* Music and effects come from the game's own sound program (translated, since 2026-12-15); it matches its model in
  tests, but nobody has listened to it yet, and the arcade's six sound voices are squeezed into the STE's three (the
  board's sound filters are not imitated).
* The game runs at the arcade's full speed; with the sound, typically 21 pictures a second in play and never fewer than
  14 (32 and 25 without it); 50 in the attract mode (measured 2026-12-15).
* Not yet done: the cocktail-table (two players facing each other) screen flip and the Space Pilot bootleg.

## Build and run

```sh
python port.py cover timeplt               # coverage: ref/cover.py seeds 1-13, ref/cover_sound.py (~10 min in parallel)
python port.py build timeplt               # -> run/timeplt/TIMEPLT.PRG (-D NOSOUND=1 through tools/build.py: no sound)
python port.py test timeplt                # lock-step (seeds 1, 4, 9), render (seeds 1, 8), sprite edges, sound
python port.py run timeplt shot@30         # Hatari (F030Arcade build), screenshot at 30 s
python port.py mame timeplt                # the reference against MAME 0.289 (ref/mame_cmp_timeplt.py)
python games/timeplt/tools/prepare.py      # verify assets/roms/timeplt.zip, unpack to assets/roms/extracted/timeplt/
python games/timeplt/tools/build.py        # -> run/timeplt/TIMEPLT.PRG (--sim: run/timeplt_sim; --assets: colours again)
python games/timeplt/tools/logic_test.py 8000 --seed 4   # the translation in lock-step with the reference
python games/timeplt/tools/render_test.py 3000 --start 1000   # the STE picture against the reference, every frame
python games/timeplt/tools/perf_test.py 1600 --start 1000     # the logic's cycles by Z80 instruction (Musashi)
python games/timeplt/tools/sound_test.py 3000 --seed 4        # the translated sound driver, AYs and YM against tools/sound.py
python games/timeplt/ref/cover_sound.py 1 20000               # sound coverage: seeds 1-13 the game's commands, 101-103 random
python games/timeplt/ref/sound_cmp.py 1 6000                  # the STE's sound schedule against the MAME-timed sound board
games/timeplt/tools/bench.sh 6000          # Hatari speed (its own Hatari, killed by PID): logic and pictures a second
powershell -File games/timeplt/tools/hatari.ps1 -Frames 3000 -Sound 1   # hidden Hatari, counters (-Avi 1: AVI, audio)
python games/timeplt/ref/mame_cmp_timeplt.py [frame ...]  # the reference against MAME 0.289
```

`bench.sh` takes `PY` (the Python), `HATARI`, `TOS`, `SOUND` (Hatari's `--sound`: off by default, 44100 to hear it),
`PLAY=1` (the recorded play of `tools/play_search.py`) and `EXTRA` (more build.py options) from the environment.

Supply `assets/roms/timeplt.zip` (MAME's parent set; `docs/rom_manifest.json` has the 11 files' sizes, CRCs and
SHA-1s).  Nothing ROM-derived is in git: the graphics, colours and ROM image are made into `build/timeplt/` and
assembled into the program.  `docs/f030-roots.json` holds only instruction addresses (F030Arcade's reference and
Go-Explore runs); the coverage pickles add this repository's.  Paths are relative to this folder; `engine/`, `tools/`,
`port.py` and `docs/` at the top are the repository's.

## Controls

**5/6** coin 1 / 2, **1/2** start, **arrow keys** turn the plane, **Space / Control / Z** fire, **Esc** quits.  Joystick
port 1 player 1, port 0 player 2; Jaguar pads as in the other ports.  DIP switches: MAME's defaults (3 lives, bonus
10000 / 50000, difficulty 4, demo sounds on).

## State

* **Logic**: exact against the reference's port schedule.  `tools/logic_test.py`: RAM $A000-$AFFF, the sprite RAMs,
  latch Q0, the sound commands (latch Q2's rising edge), the reused clouds, every changed video RAM cell listed.
  Seed 1 3,000 frames, seeds 4 and 9 8,000 (infinite lives from stage 1-5 / invincible: every era, stage changes,
  the later loops), seed 10 6,000 (two players), seed 13 8,000 (games from stages 10-60: the stage counter's
  icons); with the natives seeds 1, 4, 9, 10 3,000 frames each.  The reference follows a recorded expert game (MARP)
  to its end and its listed score, and 105 states of that game (stages 1-54) run 62,847 frames in lock-step exact
  (Verification).
* **Picture**: exact in the shown colours: `tools/render_test.py`, 0 differences in 600 consecutive pictures of
  seed 1's play and in 3,000 of seed 8 (era 5); `tools/sprite_test.py`: 150 made-up pictures exact (both side edges at
  every shift, the generated and the row path, holes, flips, reused clouds, the score bands, 64 KB crossings, 60
  pictures in a row).  Sprites clip at the picture's group-aligned left and right edges
  ([AGENTS.md](../../AGENTS.md)), whole into the guard lines below.  `BLIT_STATS=256`: every pass HOG, the longest
  256 bus cycles.  The reference equals MAME (How it works).
* **Sound** (2026-12-15): the translated driver runs the game's own commands in the simulator and equals its model
  (`tools/sound.py` STEBoard) every arcade frame: sound RAM, both AYs' registers, the YM's registers and channel choice
  (`tools/sound_test.py`, seeds 1, 4 and 10, 3,000 frames each: 260 / 234 / 248 commands, 7,217 / 5,678 / 6,361 YM
  writes); with the sound natives (Sound, Natives) seeds 1, 4 and 10 (3,000 frames) and 9 and 13 (6,000 frames: 788
  and 399 commands, 22,926 and 11,878 YM writes) equal.  The tests above pass with the sound build, its natives too
  (2026-12-15: `logic_test.py` seeds 1 / 4 / 9, 3,000 / 8,000 / 6,000 frames; `render_test.py` seeds 1 and 8, 667 and
  600 pictures; `sprite_test.py` 168 pictures).  The STE's tick
  schedule against the MAME-timed board (`ref/sound_cmp.py`, 6,000 frames): each channel's audible states in order
  93.4% (seed 1), 95.1% (seed 4) and 95.2% (seed 9) equal (Sound: the engine sweep's restarts, the board's own extra
  ticks).  Hatari with its sound on: the release build boots and runs the attract mode (stills at VBL 1,000 and 3,000,
  no CRASH.TXT); the recorded play's 9,000 arcade frames and a 1,500-VBL `hatari.ps1 -Sound 1` AUTOPLAY run with no
  crash and no late border event (Speed).  Heard: nobody.
* **Hatari** (F030Arcade build, STE, 4 MB, TOS 2.06): attract, coin, start, play, deaths; no crash, no late border
  event.
* Not done, most important first: the sound's cost (Speed: pictures in play 32.5 -> 21 a second, its natives
  included); nobody has listened to the sound, and it is not compared with MAME's audio; the board's RC filters; the cocktail flip; Space Pilot
  (`spaceplt`, the bootleg: its own code ROMs, coverage and checks).  Translated but not lock-step tested (never seen
  by the coverage or the MARP game): `$2BD5`-`$2C70`, `$2DD2`, `$3C7F`, `$4597`, `$4824`-`$484C`; the beam waits
  `$109F`-`$1195` run in MAME's schedule only.

## How it works

MAME set `timeplt` (`konami/timeplt.cpp`).  The main Z80 program (24 KB) is statically translated to 68000 code
(`engine/z80x.py`, with natives for the cloud routine and three ROM checksums) and checked against a reference board in
lock-step; the sound board's Z80 driver is translated too (Pooyan's and Roc'n Rope's method: its two AY-3-8910s are
register files, their six voices go to the YM2149's three each arcade frame; Sound).  The picture is MAME's ROT90
picture, 224 x 256, centred in the 320-pixel screen with the top and bottom borders open, sprites by generated code
(`engine/sprite_programs.py`), exact against the reference in the shown colours; one 16-colour palette by the shared
default fitter, flat.  Speed (2026-12-15, with the sound and its natives): 99% of the arcade's rate (59.7 arcade frames
a second in play); in play 21.0 pictures a second (median of 2-s windows), 15.5 (10th percentile), 14.5 at the least,
50 in the attract mode; without the sound 32.5 / 27.0 / 25.0 (Speed).  Started 2026-10-25
from F030Arcade's Falcon port (`F030Arcade/games/timeplt`: its executed-pc roots, the cloud-reuse capture, the
scanline-255 schedule).

### The board and the reference

`tools/machine.py` follows MAME's `konami/timeplt.cpp`: a 3.072 MHz Z80, 60 Hz, 256 lines (VBLANK and the NMI at
line 240); video RAM $A000-$A7FF (32 x 32 tiles, 2 bpp, colour bit 4 = category 1: drawn over the sprites), 24
sprites of 16 x 16 ($B010-$B03F, $B410-$B43F), inputs at $C200-$C360 (with mirrors), the LS259 latch at $C300-$C30F.
`ref/mame_cmp_timeplt.py` (2026-10-25): 0 of 384 pens and 0 pixels differ at frames 60-3600, the reference rendered
line by line from MAME's logged writes (MAME draws by scanline); the MAME-timed reference's RAM equals MAME's but for
2-4 stack bytes.

### Translation

`tools/gen.py` translates from the coverage (`ref/cover.py` seeds 1-13 and `docs/f030-roots.json`) with `bit_s` off
(the lock-step tests show the flags tasks save stay exact) and leaf functions of up to 16 instructions emitted in place
(`TP_INLINE`).  Natives (`gen.py NATIVES`, `src/timeplt.s`): the cloud routine $0F97 (called ~4 times a frame; with
the beam at 255 a fast exit when no slot is to be reused) and three ROM checksums folded into the random byte every
frame (constant sums: `CK_*`).  The video RAM writers list their cells for the renderer (the tile marks without
saving a0).

### Schedule

The port (`machine.TimepltPort`, `src/timeplt.s`): the foreground is a task loop; its idle point $0B93 with an empty
queue ($AC00 + [$A9B3], bit 7) is the hook where the picture is drawn, the next arcade frame awaited and the NMI
delivered with the token $6001 as its return address.  Six arcade frames to five VBLs; MAX_SKIP 3.

The clouds are multiplexed: the NMI handler waits for the beam ($C000) to pass a cloud sprite in the upper half and
moves it 128 lines down and 128 pixels across.  The beam reads 255 in the port (the waits end at once); the 16 clears
of y bit 7 ($0FAC-$118D) first call `cloud_save_<slot>`, which keeps the slot's old content (the first per frame);
before a picture `cloud_check` keeps those whose slot moved as a reuse moves it, and the renderer draws both
contents (F030Arcade's `beam.s`).  The reference does the same (`TimepltPort.extra`); `logic_test.py` compares the
lists.  The port's own schedule (tasks in zero time, `ld a,r` its shift register) cannot follow a recording.

### Picture

* **Sprites** ([sprite preparation](../../docs/sprite-preparation.md)): per shape (code x flips, the 358 the coverage
  saw) and shift, rows grouped by mask, a pass type per row as stefastbobs2 chooses it (a 16-pixel row whose pixels
  stay in one destination word after the shift is a one-word pass; two words with NFSR otherwise), and for the
  clipped side cases one word only.  Each row is baked aligned at the left of its source word with its own skew
  (73ff9b3, 2026-10-25), so a one-word pass in the right word needs no FXSR; only the left clip of a straddling row
  keeps one.  Code per shape and pattern of types (4,085 routines shared by content), end masks from a stream
  (217 KB, shared by content); the Blitter state written only where it changes, the destination's low word stepped.
  ~42 CPU cycles a row.  The per-sprite setup (`draw_one`, ~900 cycles) keeps the Blitter pointers in registers;
  damage is the drawn lines and words only.  18 sprite shapes without generated code (codes 62-63, 141-143, 184-191
  flipped in y, 200-203, 252; found by the MARP game's coverage) take the row path.
* **Tiles**: the writers list changed cells (no row scans); per-colour row converters for the clean screen.
* **Front tiles**: the score bands (picture lines 0-31, 248-255: front in every column) are restored as rectangles
  after the sprites; sprites wholly inside them are not drawn.
* **Colours**: the arcade shows 18-22 colours in an era (25 in all); one palette of black and 15 (`tools/assets.py`
  `palette()`): since 2026-11-05 the shared bounded flat fit (`engine/palette_native.py` over the default fitter, one
  STE index per PROM pen, coverage seeds including 13); text and HUD glyphs stay flat, black stays slot zero
  ([colours](../../docs/colours.md)).  It replaced an Oklab fit (mean error 1.3 a channel) that showed pure green as
  yellow and red as orange.  Per-era palettes would be exact.

### Sound

Since 2026-12-15, after [Pooyan's](../pooyan/README.md#sound) and [Roc'n Rope's](../rocnrope/README.md) sound (the same
board; their `tools/sound.py`, `tools/sndgen.py`, `tools/sound_test.py`, `ref/cover_sound.py`, `ref/sound_cmp.py` and
`src/sound.s`, copied and given Time Pilot's ROM, entry points and coverage).

The board (MAME 0.286 `shared/timeplt_a.cpp`, `timeplt_audio`, the source tree of [AGENTS.md](../../AGENTS.md);
`tools/sound.py`): a Z80 at 14.318181 MHz / 8 = 1.789772 MHz, ROM $0000-$2FFF (Time Pilot's `tm7`, 4 KB, at
$0000-$0FFF), RAM $3000-$33FF, AY #1 data $4000 / address $5000, AY #2 data $6000 / address $7000, stores to
$8000-$FFFF set six RC low-pass filters (not imitated: the YM has none).  AY #1's port A reads the command latch, its
port B the timer (`timeplt_timer[(cycles / 512) % 10]`, one period in 5,120 cycles).  The main CPU (`konami/timeplt.cpp`)
writes the command to $C000 and raises the sound IRQ (HOLD_LINE, IM 1) at the rising edge of the LS259's Q2 ($C304,
`q_out_cb<2>` -> `sh_irqtrigger_w`): `$55F8` writes the command, Q2 1, six `nop`s, Q2 0, one command a call.  Q3
($C306, the amplifier's mute) is written only by the boot's latch clear.

Time Pilot's driver (disassembled with `engine/z80dis.py`): the boot ($0000 -> $009B) clears the RAM, sets SP $3400 and
IM 1, silences the voices, mixers $38; the loop's head **$00BF** (`ei`), the timer wait $00C0-$00C5 (`ld a,$0F; rst $08;
and $F0; jr nz`: until the timer's $00 phase; Pooyan's and Roc'n Rope's drivers wait for bit 7's rising edge instead),
then **$00C7** (`di`) and the six slots ($3000-$300B: effect and state; slot k = [$300E] drives AY (k-1)/3's voice
(k-1)%3), each followed by an `ei; nop; nop; di` window, `jp $00BF`.  One pass takes more than the 512 cycles of the
$00 phase (678 at the least), so the loop runs once a timer period, 5.826 times an arcade frame.  The IRQ handler
**$0038** (`exx; ex af,af'; call $0040; ...; ret`, interrupts left off) reads the latch: 0 clears every slot; $01-$20
start an effect (restarted if a slot has it, else a free slot, else the slot of the lowest lower effect), bit 7 stops
it, $21-$7F are ignored.  The game sends $00-$1B and the stops $86, $8C-$90, $9C-$A0; on the AYs the driver writes only
the tone periods, the volumes and the mixers (no noise, no envelope).  Its helpers: `rst $08` (select and read) and the
`rst $28` jump table are Pooyan's (`sndgen.helpers` finds them by their code); its register write `rst $18` / `$20`
(`ld (address),a; ld a,c; ld (data),a; ret`: register A := C) is not Pooyan's form and is translated as it stands.

* **Reference** (`MameBoard`): the sound CPU at its clock, each command at the main CPU's cycle in MAME's schedule
  (`TimedTimeplt`), the IRQ taken at the first instruction with interrupts enabled.
* **The STE's schedule** (`TickBoard`): each arcade frame the commands of the frame before each run the IRQ handler
  (TOKEN $FFFE as the return address), then the frame's 5.826 ticks (16.16 fixed point) run the loop from $00C7 to
  $00BF.  `ref/sound_cmp.py` (6,000 frames): each channel's audible states in order, the time left out, 93.4% equal
  for seed 1 (35,910 of 38,464), 95.1% for seed 4, 95.2% for seed 9 (Pooyan: 99.96%, Roc'n Rope 99.25%; the script
  wants 99% and exits 1).  The differences (seed 1's first 2,500 frames looked at: 27 blocks on AY #1's voice A, one
  elsewhere) are the engine's sweep, effect $07: a 22-step period ramp the game restarts by command every few frames
  (every 6 in the attract demo); a restart lands a tick earlier or later in the ramp (the STE starts a command up to a
  frame late, with 5 or 6 ticks a frame), which cuts a step or adds a ramp.  The same notes, a tick apart.  MAME's
  board itself does not run one tick a period: in seed 1's 6,000 frames it runs 35 extra ticks, a race in the driver
  (the IRQ handler selects AY #1's register 14 and does not restore 15: an IRQ between the wait's `ld ($5000),a` and
  its `ld a,($4000)` makes the wait read the command as the timer, and a command below $10 ends it at once; checked
  at the 4 extra ticks of frames 0-1,400: commands $03, $07, $07, $02), and skips 27 periods where a tick took longer
  than one (the tunes $1A / $1B set up a phrase in up to ~11,000 cycles).  The STE's schedule has neither (its handler
  runs outside the wait, its tick count is fixed).  The arcade's sound clock is not locked to its video clock, so
  where its ticks fall against the commands varies there too.
* **Coverage** (`ref/cover_sound.py`): seeds 1-13 the game's commands of `ref/cover.py`'s seeds (attract with demo
  sounds, every era, the guardians, two players, no demo sounds, the late stages; 20,000 frames each), seeds 101-103
  random commands (20,000 frames): 1,399 pcs, 65 computed-jump targets, no unexpected access (RAM mirrors, deselected
  AYs, the timer outside the wait).  The game's seeds alone reach all 1,399 pcs.
* **Translation** (`tools/sndgen.py`, `engine/z80x.py` FAST, the 64 KB block): 1,428 instructions, helpers `$0008`
  (select) and `$0028` (table), 0 unsupported, 0 missing.  The AYs' accesses are the static `ld (nn),a` / `ld a,(nn)`
  (the coverage checks it); the filter stores (`ld (hl),a` at $01FA) stay plain stores.
* **Natives** (2026-12-15, Hyper Sports' sound natives carried over; `src/sound.s`, `sndgen.py` `natives`): the tick
  from $00C7 (`snd_tick`, after the timer wait and the `di`): the six slots ($300E := k; the state $3001 + 2k - 2 clear:
  the start handler through the table at $0A92; else the effect $3000 + 2k - 2 through the step table at $0AD4) in
  68000 code.  An idle slot (effect 0) is skipped; a note step (effects $1C-$20, the music's channels: `ld ix,nn; call
  $01FC; xor a; ret`, $01FC `dec (ix+1); ret nz`; `sndgen.py note_steps` finds them in the ROM) whose count does not run
  out is counted down in place.  Every other slot enters the driver's code with the Z80 stack as its two calls leave it
  (the tick's real return address, whose dispatch entry comes back to the native: `TICK_RETURNS`; the `pop hl` at $02C9
  and $0B2A see the same words).  Ticks at once: when every slot is idle or a note step that goes on, the frame's
  remaining ticks (no more than the least note allows) only count the notes down and pass in one step; after a tick in
  which a slot ran an effect of its own the check is skipped.  The tone period routine $01AA (`snd_period`: slot k's
  two period registers of AY (k - 1) / 3, called by the effects every tick) writes the AY register file directly.
* **Player** (`src/sound.s`): `snd_frame` before each NMI: the commands of `tp_sound`'s ring through the IRQ handler,
  then the frame's ticks in one run (the hook at $00BF starts the next tick); `snd_ym` puts the three loudest audible
  of the six channels on the YM (a channel keeps its YM channel while chosen; [Kung-Fu Master's
  method](../kungfum/README.md#sound)), the periods x 2000000 / 1789772 through a 4,096-entry table; only changed
  registers written.  `-D NOSOUND=1` leaves the sound out.
* **Heard**: nobody listened.  Hatari's AVI of a DEBUG + AUTOPLAY run with its sound on (44.1 kHz, 2,500 VBLs,
  2026-12-15): silent until the coin (the AUTOPLAY coin comes before the attract demo's first sound at arcade frame
  844), then the start tune (spectral peaks stepping 131 -> 524 -> 662 -> 787 -> 467 Hz in 2-s windows), then in play
  a low drone (peaks 41-73 Hz, RMS ~1,700) with louder bursts (RMS ~5,000).  Not compared with MAME's audio.

## Speed

| Date | Setup | Logic | Pictures | Musashi cycles |
|---|---|---|---|---|
| 2026-12-15 | Hatari, `PLAY=1 SOUND=44100 tools/bench.sh 9000` (the recorded play), DEBUG build, 4 MB, **with the sound and its natives** (the tick, the note steps, ticks at once, the period routine: Sound) | 99%: 59.5 arcade frames a second over the run, 59.7 in play (2-s windows: median 60, 10th percentile 58.5, least 47.5) | play: mean 24.6, median 21.0, 10th percentile 15.5, least 14.5; attract 50; 4,058 pictures in 7,662 VBLs | logic + sound 60.3k / 61.9k / 73.8k an arcade frame (`logic_test.py` seeds 1 / 4 / 9; before 65.7k / 66.7k / 78.7k); the sound 7.9k (seed 4, frames 1000-1600; before 14.8k), 14.4k (seed 1; before 15.9k); the recorded play 76.0k (frames 1000-9000; before 80.2k), its sound 19.0k (frames 2000-4000; before 22.8k) |
| 2026-12-15 | Hatari, `PLAY=1 SOUND=44100 tools/bench.sh 9000` (the recorded play, a new `tools/play_search.py 9000` recording), DEBUG build, 4 MB, **with the sound** (no sound natives) | 99%: 59.3 arcade frames a second over the run, 59.4 in play (2-s windows: median 60, 10th percentile 58, least 47) | play: mean 22.6, median 19.0, 10th percentile 15.0, least 14.0; attract 50; 3,813 pictures in 7,691 VBLs | logic + sound 65.7k / 66.7k / 78.7k an arcade frame (`logic_test.py` seeds 1 / 4 / 9); the sound ~14.8k of it (seed 4, frames 1000-1600: the driver 12.2k, `snd_ym` 1.6k, `snd_frame` and its hooks 1.0k) |
| 2026-12-15 | the same without the sound (the build before it, `NOSOUND`; Hatari `--sound off`) | 100%: 59.7 over the run, 59.9 in play | play: mean 34.4, median 32.5, 10th percentile 27.0, least 25.0; attract 50; 5,375 pictures in 7,636 VBLs | logic 48.5k / 48.3k / 55.5k (seeds 1 / 4 / 9, `-D NOSOUND=1`) |
| 2026-10-25 | Hatari, `PLAY=1 tools/bench.sh 9000` (the recorded play, `tools/play_search.py`: 9,000 ticks, infinite lives from tick 840), DEBUG build, 4 MB | 100%, 59.9 arcade frames a second | play: 32.5 median of 2-s windows, 26.5 10th percentile, 24.5 at the least; attract 50 | logic ~52k an arcade frame in play (`tools/perf_test.py`); a picture in play ~73k CPU + ~30k Blitter bus (`tools/render_test.py --prof`) |

The logic: the arcade's Z80 is busy ~31k of its 51k cycles a frame (3,179 instructions); the translation costs ~16
68000 cycles per Z80 instruction, ~55% of the STE in Hatari.  That alone rules out 50 pictures a second in play.  At
the port's start the pictures a second in play were 15.5-18.

**The sound's cost** (2026-12-15): the logic keeps the arcade's rate (59.7 frames a second in play), but the sound
comes out of the pictures: in play 21 a second instead of 32.5 (median), often at the MAX_SKIP floor (15: a picture
every fourth arcade frame).  Before its natives the driver's translation was flat (Musashi, seed 4: the six-slot loop
$00BF-$0168 3.8k and its two entries $0169-$0196 4.2k, the per-slot call and its `ret` through the dispatch table: 35
slot visits a frame; ~14 68000 cycles per Z80 instruction).  The natives (Sound, Natives) took the sound 14.8k ->
7.9k (seed 4, frames 1000-1600: the tick's native alone 9.7k, then the batched ticks and the period routine), 15.9k
-> 14.4k (seed 1: mostly effects) and in the recorded play 22.8k -> 19.0k (frames 2000-4000); the logic tests' logic
+ sound 65.7k / 66.7k / 78.7k -> 60.3k / 61.9k / 73.8k (seeds 1 / 4 / 9); the pictures in play 19.0 -> 21.0
(median), 22.6 -> 24.6 (mean).  What is left in play is the effects' own work: the engine's sweep ($056F-$0585: the
period + 16 every tick, then `snd_period`), the period writes (~3.1k), the YM mix-down `snd_ym` (~3.1k), the table
jumps and the handlers' returns through the dispatch table.  Further: `-D NOSOUND=1` (the old speed); which to keep is
the user's call (AGENTS.md: drop costly effects only with the user's OK).

What made it fast, newest first (the sound's natives 2026-12-15, the rest 2026-10-25):
* **The sound's natives** (2026-12-15, Hyper Sports' carried over; Sound): the sound 14.8k -> 7.9k cycles an arcade
  frame (seed 4), the recorded play's logic + sound 80.2k -> 76.0k; Hatari's recorded play 19.0 -> 21.0 pictures a
  second (median), 3,813 -> 4,058 pictures in the run.
* **Sprites**: the generated code per shape and pass-type pattern with mask streams (Picture): a picture ~211k CPU +
  55k Blitter -> ~73k + 30k together with the tile and score-band changes; the steps are measured in
  [sprite preparation](../../docs/sprite-preparation.md#what-the-ports-found).
* **Tiles**: cell lists from the writers instead of row scans; per-colour row converters.
* **Logic** ~60k -> ~52k Musashi cycles an arcade frame: `bit_s` off, the cloud and checksum natives, the tile marks
  without saving a0.  The translated code is near its floor elsewhere (the collision loop's inner loop is ~80 cycles
  an iteration already).

Techniques other ports use that may apply:
[speed.md](../../docs/speed.md#techniques-that-look-applicable-elsewhere-2026-11-07).

## Tests and tools

* `tools/logic_test.py N --seed S`: lock-step against the reference (the compared state: State).
* `tools/render_test.py N --start F [--seed S] [--every K] [--prof]`: the STE picture against the reference; `--prof`
  the CPU and Blitter cycles of a picture by routine.
* `tools/sprite_test.py`: made-up pictures (edges, 16 shifts, holes, flips, reused clouds, the score bands, 64 KB).
* `tools/perf_test.py N --start F`: the logic's cycles by Z80 instruction (Musashi).
* `tools/sound_test.py N --seed S [--tag T]`: the sound player (the translated driver, the AY register files, the YM
  mix-down) against `tools/sound.py` STEBoard every arcade frame.
* `ref/cover_sound.py S [N]`: the sound driver's coverage (seeds 1-13 the game's commands, 101-103 random);
  `tools/sndgen.py` requires all 16 (`port.py cover`).
* `ref/sound_cmp.py S N`: the STE's tick schedule against the MAME-timed sound board (exits 1 below 99% equal: 93.4%
  for seed 1, Sound).
* `tools/bench.sh N` (`PLAY=1`: the recorded play of `tools/play_search.py`): Hatari, logic and pictures a second.
* `tools/hatari.ps1` (Roc'n Rope's): a hidden Hatari run of a DEBUG build, the counters, `-Sound 1 -Avi 1` the audio.
* `ref/mame_cmp_timeplt.py [frame ...]`: the reference against MAME.

## Lessons

### 2026-11-04: a recorded game found unmarked writers

The MARP game's coverage against seeds 1-12: the stage counter's icons for 30, 10 and 5 stages (`$0DE0`-`$0E8C`, 8
video and colour RAM stores) had never run, so the translation did not mark those cells and the STE would not have
redrawn them from stage 10 on.  Seed 13 (games from stages 10-60) now covers them (`logic_test.py --seed 13` stopped
at frame 999 without it).

## Verification

A recorded expert game (MARP): `dyo_timeplt_2903800_wolf106.zip` (replay.marpirc.net; WolfMAME 0.106, 87.6
minutes, 315,449 frames; [docs/marp.md](../../docs/marp.md), `engine/marp.py` reads it), `ref/marp_replay.py`:

* **The reference follows it** (`marp_replay.py ref`, 2026-12-15, again 2026-12-16 with MAME's T-states for the (ix+d)
  instructions, `engine/z80.py` had counted 4 more; first done 2026-11-04): `machine.Timeplt.run_frame`
  in MAME's schedule with the recording's IN0, IN1, IN2, DSW0, DSW1 (DSW0 $FF, DSW1 $7B), recording frame n + 1
  driving reference frame n.  It plays the recorded game to its end: stage 54, the game over and the initials entry
  ("DY.."), 2,903,700 points (P1's six BCD digits at $AD33 wrap twice), MARP's listed score.  (The file name says
  2,903,800; the 2026-11-04 note "100 apart" compared with the name.)  78-88 minutes in Python (60-67 frames a
  second: about the game's own time).
* **Cut and compare** (`marp_replay.py cut`, 2026-12-15, again 2026-12-16 from the new run's snapshots): 105
  snapshots of that run, one about every 3,000 frames
  where VBLANK finds the foreground idle in its task loop (stages 1-54), each given to the port's reference
  (`TimepltPort`) and the translated program (`run/timeplt_sim`, Musashi; the same `ld a,r` state on both sides) and
  run 600 arcade frames in lock-step with the recording's inputs: 62,847 frames, RAM, sprite RAMs, latch, sound
  commands and 480,896 reused clouds exact, every video RAM change marked.  The port's schedule does not keep to the
  recorded game after a cut (tasks in zero time, its own random numbers), so this checks the translation on the
  expert's late-game states, not that the STE plays the recording.  Four runs side by side, ~6 minutes.

Full-game verification follows the [status policy](../../docs/port-status.md); nothing here claims a complete playthrough.
