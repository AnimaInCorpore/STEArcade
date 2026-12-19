# Track & Field (Konami, 1983) on the Atari STE

![Track & Field on the STE (Hatari)](docs/screenshot.png)

**Status: Incomplete**

Konami's 1983 athletics game: hammer the run buttons through the 100 m dash, long jump, javelin, hurdles, hammer throw
and high jump.

* The game's logic and picture match the arcade exactly in tests (the colours as close as the STE's 16 allow).
* Sound effects, speech and the music play; a few short sounds outside the tunes are still missing.
* It runs at about 96% of the arcade's speed, 43.5 pictures a second on average with sound, dipping briefly when the
  screen changes (measured 2026-12-15).
* Not yet done: a check of a complete game, the cocktail-table screen flip, the service mode and players 3 and 4.
* It fits on one 720 KB floppy.

## Build and run

```sh
python port.py cover trackfld               # coverage: ref/cover.py seeds 1-12 (~1 min in parallel)
python port.py build trackfld               # -> run/trackfld/TRACKFLD.PRG
python port.py test trackfld                # lock-step (seeds 1, 6, 10), render (seed 6), sprite edges, sound (seed 1)
python port.py run trackfld shot@30         # Hatari (F030Arcade build), screenshot at 30 s
python port.py mame trackfld                # the reference against MAME 0.289 (ref/mame_cmp_trackfld.py)
python games/trackfld/tools/prepare.py      # verify assets/roms/trackfld.zip, unpack to assets/roms/extracted/trackfld/
python games/trackfld/tools/build.py        # -> run/trackfld/TRACKFLD.PRG (--sim: run/trackfld_sim; --assets: colours again)
python games/trackfld/tools/logic_test.py 20000 --seed 6  # the translation in lock-step with the reference
python games/trackfld/tools/render_test.py 3000 --seed 6 --start 1000   # the STE picture against the reference
python games/trackfld/tools/sprite_test.py                # edges, all 16 shifts, holes, guards, 64 KB crossings
games/trackfld/tools/bench.sh 6000          # Hatari speed (its own Hatari, killed by PID): logic and pictures a second
python games/trackfld/ref/mame_cmp_trackfld.py [frame ...]  # the reference against MAME 0.289
python games/trackfld/ref/cover_sound.py trackfld <seed> 20000  # sound coverage: seeds 1-12 the game's, 101-103 random
python games/trackfld/tools/sound_test.py 6000 --seed 1   # the STE's sound player against tools/sound.py every frame
python games/trackfld/ref/sound_cmp.py trackfld 1 4000    # the STE's sound schedule against the MAME-timed board
SOUND=1 AVI=1 games/trackfld/tools/bench.sh 6000          # Hatari with sound: run/trackfld_bench/trackfld.avi, .wav
```

Supply `assets/roms/trackfld.zip` (MAME's parent set; `docs/rom_manifest.json` has the files' sizes, CRCs and
SHA-1s).  Nothing ROM-derived is in git: the graphics, colours and ROM image are made into `build/trackfld/` and
assembled into the program.  The program with the sound and the generated sprite code (the 0.7 release, 2026-11-02):
3,225,196 bytes to load (`tools/release.py` MAX_LOAD 3,700,000), a 720 KB floppy.  Paths are relative to this
folder; `engine/`, `tools/`, `port.py` and `docs/` at the top are the repository's.

## Controls

**5/6** coin 1 / 2, **1/2** start, run with **Left / Right** (or **Z / C**) in turn, the action (jump, throw, the
angle: hold) with **Up / Space / Control / X**, **Esc** quits.  Joystick port 1 player 1, port 0 player 2: left and
right run, up and fire act.  Jaguar pad / PowerPad: pad A player 1, pad B player 2, the D-pad's left / right and
**A / C** run, **B** and up act, **Option** coin, **Pause** start.  DIP switches: MAME's defaults (1 life, the game
continues after the last event, no bonus, the records kept, normal difficulty, demo sounds on).

## State

* **Logic**: exact against the reference's port schedule.  `tools/logic_test.py`: RAM $1800-$1FFF, NVRAM and video
  RAM $2800-$3FFF, the latch (Q0, Q7), the sound commands (Q1's rising edges).  Seeds 1-12 20,000 frames each
  (attract, the name entry, play to the game over and again; every event from its start by MAME's cheats with
  always-qualify and infinite lives; two players; the other DIP switches).
* **Picture**: exact in the shown colours.  `tools/render_test.py`: 0 differences in 715 sampled pictures of seed 6's
  play (frames 1000-6000) and 150 of seed 1's attract; `tools/sprite_test.py`: 154 made-up pictures exact (both side
  edges at every shift, holes, flips, overlaps, MAME's x - 256 wrap, the guard lines, 64 KB crossings, 60 pictures in
  a row with moving sprites, scrolls and tiles).  `BLIT_STATS=256`: every pass HOG, the longest 132 bus cycles.  The
  reference equals MAME (How it works).
* **Sound**: `tools/sound_test.py`: the STE player equals its model every frame (seeds 1, 6, 8; with the tick and note
  natives of 2026-12-15 seeds 1, 6, 8 and 10, 6,000 frames each); `ref/sound_cmp.py`:
  98.0% of the SN voices' audible states equal to the MAME-timed board's; the AVI from Hatari has the effects, the
  speech and tune 0 (Sound).
* **Hatari** (F030Arcade build, STE, 4 MB, TOS 2.06): boot, attract, coin, the name entry, the 100 m dash, deaths;
  no crash, no late border event in 6,000 VBLs.
* Not done, most important first: a full-game playthrough; the DAC's pulses outside the tunes (Sound); the cocktail
  flip; the service mode; players 3 and 4 (IN1).

## How it works

MAME set `trackfld` (Konami GX361; `konami/trackfld.cpp`, `trackfld_a.cpp`).  The main CPU, a KONAMI-1 (an MC6809
with encrypted opcodes, 40 KB of ROM), is statically translated to 68000 code (`engine/m6809x.py`) and checked
against a reference board in lock-step; its idle point is a native that delivers the IRQ.  The sound board's Z80
driver is translated too: its SN76489A's tones and noise play on the STE's YM2149, the VLM5030's speech and the DAC
tunes are rendered offline and played on the DMA sound (Hyper Sports uses the same player).  The picture is MAME's,
256 x 224, centred in the 320-pixel screen with the top and bottom borders open, sprites by generated code
(`engine/sprite_programs.py`), exact against the reference in the shown colours; one 16-colour palette by the shared
default fitter, flat.  Speed: 96% of the arcade's rate (median 60 arcade frames a second), 43.5 pictures a second on
average, median 49, 10th percentile 22.5, with the sound (Hatari, `SOUND=1 tools/bench.sh 6000`, the AUTOPLAY script,
DEBUG build, 4 MB, 2026-12-15).

### The board and the reference

`tools/machine.py` follows MAME's `konami/trackfld.cpp`: the KONAMI-1 at 1.536 MHz, 60.6 Hz, the IRQ at the VBLANK
while the LS259 latch's Q7 is 1; RAM $1800-$1FFF (the sprite RAMs and the row scrolls in it), NVRAM $2800-$2FFF, video
and colour RAM $3000-$3FFF (64 x 32 tiles of 8 x 8, 4 bpp, x scrolled per tile row), 32 sprites of 16 x 16 (4 bpp,
transparent where the lookup PROM's entry is 0), ROM $6000-$FFFF.  `ref/mame_cmp_trackfld.py` (2026-10-29): 0 of 512
pens and 0 pixels differ at frames 60-3600; the MAME-timed reference's RAM equals MAME's but for 1-3 stack bytes.

### Translation

`tools/gen.py`: the 6809's 64 KB are one block (`tf_mem`: RAM, NVRAM, video RAM and the ROM at their addresses), so
every slot's base is the same and an indexed access needs no slot.  The sites the coverage saw touch the I/O
($1000-$12FF) or store to the video RAM go through `main_io_r` / `main_io_w`, except the byte stores whose address is
in $3000-$3FFF: those write the byte and list the cell for the renderer themselves (`video_inline`, 246 of 344 sites;
word stores still call `main_io_w`; ~37 video RAM stores a frame).  Since every slot holds one page for good, no
jump, call or return checks a page (`fixed_slots`); the 68030 forms run (`fast_forms`), the return compares ordered by
the coverage's counts of each return; a call's live flags come from its callee's summary (`call_summaries`: what it
reads first, what it passes through) instead of every caller's needs, which halved the flag-keeping wrappers.

### Schedule

The port (`machine.TrackFieldPort`, `src/trackfld.s`): the foreground is a task loop ($6160: LDX <$1A; LDD ,X; ASLA;
BCS: the queue at $2900, an empty entry has bit 7); the IRQ handler ($6600) plays the game and queues tasks.  The idle
point $6160 with an empty queue is a native (`tf_idle`, gen.py NATIVES): the picture is drawn when due, the next
arcade frame awaited and the IRQ delivered (Q7 1) with $6160 as its return address; its RTI comes back there.  Six
arcade frames to five VBLs; MAX_SKIP 3.

### Picture

* **The playfield**: the 64 x 32 tilemap in STE planes, 768 pixels wide (the first 256 again at the end: a window at
  any scroll never wraps); a changed cell converted on first use per (code, colour, flips) into a tile cache (a long a
  row) and written with movep.l.
* **Rows**: a tile row is copied from the playfield into a buffer only when its scroll differs from what that buffer
  holds there, a cell of it changed, or the buffer's last sprites covered it: one HOG pass per plane and line (16
  words, FXSR and the skew for the scroll: 132 bus cycles, the addresses running on to the next plane).  A row that
  only the buffer's last sprites covered (its scroll and cells unchanged) is copied over the 16-pixel groups g0 .. g1
  they touched (X count n, FXSR's pre-read kept); the spans are noted per buffer and row where the sprites are drawn.
* **Sprites**: baked on first use per (code, colour, flips) into a cache slot; generated code (`tools/assets.py`
  sprite_programs, `engine/sprite_programs.py`) for the coverage's 414 shapes (3,774 routines, 274 KB of end mask
  streams), the row path for the others and 64 KB crossings: the method, the shapes and the measurement are in
  [sprite-preparation.md](../../docs/sprite-preparation.md).  Clipped at the group-aligned edges (screen x 32 and 288),
  whole into 16 guard lines above and below (cleared before the buffer's next picture).
* **Colours** (2026-11-05): the arcade shows 24 colours in the coverage; black and 15 by the shared default fitter,
  flat (`engine/palette_native.py`, one STE index per PROM pen; text and HUD glyphs flat, black slot zero;
  [colours](../../docs/colours.md)): mean OKLab distance x 100 over the non-black pixels 0.651 (the old Oklab k-means
  fit 0.604), sprite pixels 1.200 (1.345), tile pixels 0.346 (0.319).

### Sound

The board (MAME 0.286 `konami/trackfld.cpp` sound_map, `trackfld_a.cpp`, the authoritative source tree of `AGENTS.md`;
`tools/sound.py`, shared with Hyper Sports): a Z80 at 14.318181 MHz / 4 = 3.579545 MHz; ROM $0000-$3FFF (c2_d13.bin at
$0000-$1FFF), RAM $4000-$43FF (mirrored to $5FFF), the command latch $6000, the timer $8000 (total cycles / 1024, &
$0F), the SN76489A (14.318181 MHz / 8) written through a latch ($A000) and a strobe ($C000), the 8-bit DAC $E000, the
VLM5030 (3.579545 MHz, its 8 KB ROM c9_d15.bin): BSY $E002 bit 4, its pins $E003 + A7-A9 (A8 ST, A9 RST), its data
$E004 (mirror $1FF8).  The main CPU's latch Q1 rising edge raises the IRQ (HOLD_LINE, IM 1).

The driver: the loop's head $01A8 (`ei`) waits for a rising edge of the timer's bit 1 (every 4096 cycles: 873.9 ticks a
second, 14.4 an arcade frame), then runs the three SN channels' effects (each followed by an `ei; nop; nop; di`
window), the speech queue ($032A: the next phrase, its data byte and an ST pulse, when BSY has been low for 16 ticks),
the DAC envelope ($400B) and returns to the head through the tune check ($01A1).  The IRQ handler $0038 reads the
latch: 0 all off, $01-$34 an effect (from $1F on all three channels), $40 / $41 a tune, $80-$C4 phrases into the
queue, $FF speaks the queue.  A tune ($0251: `rst $10` through $13C6 with $400A) is a cycle-timed routine, interrupts
off: a 16-step waveform on the DAC with busy-wait delays, the SN's tones beside it; tune 0 (5.1 s, at a game's start)
and tune 1 (4.0 s, the DAC alone).

* **Reference** (`MameBoard`): the sound CPU at its clock, the timer from its cycles, the VLM5030 emulated up to each
  access (`engine/vlm5030.py`: MAME's vlm5030.cpp in Python, its integer arithmetic; BSY as MAME's stream gives it),
  commands at given cycles, the IRQ taken at the first instruction with interrupts on.
* **The STE's schedule** (`TickBoard`, time in half Z80 cycles): each arcade frame the commands of the frame before
  each run the IRQ handler (a subroutine, TOKEN as the return address), then the frame's time (118,125: 59,062.5
  cycles) runs ticks from $01B7 (after the wait) to the loop's head (8,192 each).  The VLM: BSY high from ST's rising
  edge; ST's falling edge starts the phrase of the latched byte, busy for its measured length (`phrase_busy`: the
  samples until BSY falls, 440 cycles each); a tick counts it down; RST rising while busy stops it.  A tune is a hook
  at $0251 with its measured effect (`tunes()`: the RAM bytes and SN registers it leaves, run once on the cycle-timed
  board): the effect at once, its time taken from the schedule (the time goes below 0: no ticks until it has passed;
  the commands meanwhile wait, only the last delivered, as the held IRQ line gives the last latch value).
  `ref/sound_cmp.py trackfld 1 4000` feeds both with the game's commands: each SN voice's audible states in order (the
  time left out) **98.0%** equal (3,182 of 3,247), the phrases and tunes started 6 of 6 in the same order; the STE
  starts an effect up to a frame (16.5 ms) later.
* **Coverage** (`ref/cover_sound.py`, shared): seeds 1-12 the game's commands of `ref/cover.py`'s seeds, 101-103 random
  commands (20,000 frames each): 1,734 instructions translated, no unexpected access (the timer is read only in the
  waits, the RAM's mirrors never).
* **Translation** (`tools/sndgen.py`, shared; `engine/z80x.py` FAST, the 64 KB block): the static `ld (nn),a` /
  `ld a,(nn)` of the I/O become the SN latch and strobe (`snd_sn_w`: the byte into the register file as MAME's
  sn76496_base_device::write keeps it), the VLM's data byte, the command latch, BSY (`snd_bsy`); the 8 sites that set
  the VLM's pins with `ld (hl),a` call `snd_vlm_pins` with HL; the `rst $10` jump table is emitted at its calls
  (Pooyan's helper).  Natives (`src/sound.s`): the tune routine (`snd_tune`: its measured effect, its samples on the
  DMA) and, since 2026-12-15 (Hyper Sports' carried over), the tick (`snd_tick` at the tick's start, $01B8: the three
  channels' slots, $4008 := k; the state $4001 + 2k - 2 clear: the start handler through the table at $0429; else the
  effect $4000 + 2k - 2 through the step table at $0485; then the speech queue $032A, the DAC envelope $0205, C :=
  ($4000) | ($4002), the tune check $01A1).  An idle slot (effect 0) is skipped; a note step (the handlers $0753 / $075B
  / $0763: `ld ix,$402A / $4034 / $403E; call $04E1; ret`, $04E1 `ld a,(ix+0); cp $FF; ret z; call $050B; xor a; ret`,
  $050B `dec (ix+1); ret nz`) whose count does not run out is counted down in place (`snd_note`, shared with Hyper
  Sports; `sndgen.py note_handlers` finds the handlers in the step table and makes their entries).  Every other slot
  enters the driver's code with the Z80 stack as its two calls leave it (the tick's real return address, whose
  dispatch entry comes back to the native: `TICK_RETURNS`).  Ticks at once (which also does the old `snd_idle`'s idle
  ticks): with no tune to start, no phrase queued and no DAC envelope, when every slot is idle or a note step that goes
  on, the frame's remaining ticks (no more than the least note allows) only count the notes down and pass in one step,
  their time taken off the VLM's busy time as `snd_next` would; after a tick in which a slot ran an effect of its own
  the check is skipped.
* **Player** (`src/sound.s`, shared): `snd_frame` before each IRQ: the commands of `snd_ring`, the frame's ticks in one
  run (the hook at the loop's head starts the next tick while the time allows), then `snd_ym`: the SN's four voices on
  the YM's three channels, the three loudest (ties: the lower voice), a voice keeping its YM channel while chosen (Mr.
  Do!'s method); a tone's period N -> N x 4,000,000 / 1,789,772 (the YM at 2 MHz / 16 P, the SN at 1.789772 MHz /
  32 N), the noise on its channel with the tone off and the YM's noise period (the SN's shift period x 2,000,000 /
  1,789,772, at most 31: the SN's slower noises play at the YM's slowest), the attenuation (2 dB steps) to the YM's
  level 15 - round(2 a / 3) (~3 dB), 15 -> 0; only changed registers written.
* **DMA** (`sndgen.pcm`, `snd_dma`): the 62 phrases of the VLM ROM's table (27.0 s), rendered by `engine/vlm5030.py`
  (8,135 Hz, resampled), and the two tunes (9.1 s: the cycle-timed board's SN and DAC writes synthesized as MAME mixes
  them, the SN 1.0 and the DAC 0.4, box-filtered) at 12,517 Hz, 8 bits, mono, the phrases and the tunes each scaled to
  a peak of 100: 451 KB.  A phrase or a tune starts at the end of the frame that started it, playing once; a stop ends
  it.  With the sound the program grew from 331,595 to 1,198,772 bytes (the samples 451 KB, the driver's dispatch
  table 256 KB, its 64 KB block).
* Not done: the DAC's pulses outside the tunes (effect $0D's envelope, $400B: a pulse of a decaying level every 7
  ticks, ~125 Hz; 1,000-1,400 pulses in a 20,000-frame game seed): the single DMA stream plays phrases and tunes,
  pulses would need a mixing ring as Kung-Fu Master's voices; the relative levels of the YM and the DMA are a guess;
  the SN's periodic noise plays as white noise.

## Speed

| Date | Setup | Logic | Pictures | Musashi cycles |
|---|---|---|---|---|
| 2026-12-15 | Hatari, `SOUND=1 tools/bench.sh 6000` (the AUTOPLAY script; no recorded play for this port yet), DEBUG build, 4 MB, with the sound and **its tick and note natives** (Sound) | 96%: 57.4 arcade frames a second (2-s windows: median 60, 10th percentile 49, least 28.5) | mean 43.5, median 49.0, 10th percentile 22.5, least 16.5; 5,215 pictures in 6,001 VBLs | logic with the sound 24.2k / 44.5k / 39.6k an arcade frame (`logic_test.py` seed 1 3,000 frames, seed 6 20,000, seed 10 8,000; before 33.4k / 47.7k / 42.9k); seed 1, frames 1000-1600: the sound 30.0k -> 9.9k, the logic with it 43.2k -> 23.1k |
| 2026-12-15 | the same before the natives (c88fd29) | 95%: 57.2 (median 60, 10th percentile 49, least 28.5) | mean 43.0, median 48.5, 10th percentile 22.0, least 17.0; 5,159 pictures in 6,001 VBLs | |
| 2026-11-02 | Musashi, seed 6's play (`render_test.py 4000 --seed 6 --start 1000 --every 4`; the logic `logic_test.py 3000 --seed N`) | | | logic with the sound 39.7k an arcade frame (seed 6), 33.4k (seed 1); a picture CPU + Blitter mean 66.1k, median 52.5k, p90 106.5k |
| 2026-10-29 | Hatari, `tools/bench.sh 6000` (the AUTOPLAY script: coin, start, the name, running), DEBUG build, 4 MB, with the sound | 95%, median 60 arcade frames a second | 41.9 on average, median 47.5, 10th percentile 23 | |
| 2026-10-29 | the same without the sound (`EXTRA="-D NOSOUND=1"`) | 95% | 44.0, median 49, 10th percentile 30 | |

The dips are the screen changes (a whole new tile map: ~1,800 cells converted and drawn into the playfield).  Where a
picture's time went (2026-10-29, `tools/render_test.py 1600 --seed 6 --start 1000`, Musashi): 62.2k CPU + 33.6k
Blitter bus cycles; of the CPU's, the tiles ~21.6k (`tile_draw`, `render_tiles`), the rows ~11.4k (`draw_rows`), the
sprites ~17k (`draw_sprites` 6.6k, `draw_cell` 6.5k, the generated code 3.9k).  The sound's cost (`logic_test.py`,
Musashi, with / without the sound, 2026-10-29): seed 1 35.0k / 19.7k cycles an arcade frame, seed 6 42.2k / 31.9k
(3,000 frames; 20,000 frames of seed 6: 50.4k / 37.5k); in Hatari the logic keeps its 95%, the pictures 44.0 -> 41.9 a
second.  With the tick and note natives (2026-12-15) the sound is small (seed 1, frames 1000-1600: 9.9k, of it the YM
mix-down `snd_ym` 2.0k, the tick 1.9k, the SN writes 0.8k), but the AUTOPLAY bench gains little (43.0 -> 43.5 pictures
a second): its slow windows are the screen changes, not the sound.

What made it fast, newest first:
* **The sound's tick and note natives** (2026-12-15, Hyper Sports' carried over; Sound): the logic with the sound
  24.2k / 44.5k / 39.6k (seeds 1 / 6 / 10; before 33.4k / 47.7k / 42.9k); Hatari's AUTOPLAY 43.0 -> 43.5 pictures a
  second, the logic 95% -> 96%.
* **Sprite damage restores only the sprites' groups** (2026-11-02; Rows above): a picture, CPU + Blitter, mean 75.5k
  -> 66.1k (-12.5%), median 60.8k -> 52.5k (-13.6%), p90 105.0k -> 106.5k (+1.5%: the pictures with many changed rows
  pay the span bookkeeping and gain little); the Blitter 32.9k -> 19.9k, the CPU 42.6k -> 46.2k.
* **Video RAM stores inline** (2026-11-02, `video_inline`): the logic with the sound 42.3k -> 39.7k cycles an arcade
  frame (seed 6, -6.0%), seed 1 35.1k -> 33.4k (-4.9%); in the render run median 30.1k -> 26.1k, the screen changes'
  maximum 1.24M -> 0.94M.
* **Generated sprite code** (2026-10-29): a picture 69.7k + 36.7k -> 62.2k + 33.6k (`-D REN_GEN=0`: every sprite on
  the row path, 27k CPU for the sprites); Hatari 40.8 -> 41.9 pictures a second (median 47.5 both, 10th percentile
  22 -> 23).
* **The translator's flag work** (2026-10-29, `fixed_slots`, `call_summaries`): 10-17% off the logic.
* **The sound's idle native** (`snd_idle`): the frame's idle ticks pass at once (since 2026-12-15 part of `snd_tick`).

Measured, not kept: nothing recorded for this port.

Techniques other ports use that may apply:
[speed.md](../../docs/speed.md#techniques-that-look-applicable-elsewhere-2026-11-07).

## Tests and tools

* `tools/logic_test.py N --seed S`: lock-step against the reference (the compared state: State); the logic's Musashi
  cycles an arcade frame.
* `tools/render_test.py N --seed S --start F [--every K]`: the STE picture against the reference, with per-picture
  cycle percentiles; `-D REN_GEN=0` builds put every sprite on the row path.
* `tools/sprite_test.py`: made-up pictures (edges, 16 shifts, holes, flips, overlaps, the x - 256 wrap, guards, 64 KB).
* `tools/bench.sh N`: Hatari, logic and pictures a second (`EXTRA="-D NOSOUND=1"` without the sound; `SOUND=1 AVI=1`
  records the AVI and WAV).
* `tools/sound_test.py N --seed S` (2026-10-29): the STE player against `STEBoard` every frame (the sound RAM, the SN's
  registers, the YM's registers and channel choice, the schedule's time, the VLM's busy time, the DMA's last
  request): seeds 1, 6 and 8, 6,000 frames each, equal (13, 12 and 35 phrases, tune 0); with the tick and note natives
  (2026-12-15) seeds 1, 6, 8 and 10 (seed 10: 17 phrases).  The logic, render, sprite and sound tests pass with the
  sound build (`port.py test`'s list; seed 1's sound test in it since 2026-12-15).
* `ref/sound_cmp.py GAME SEED N`: the STE's sound schedule against the MAME-timed board (Sound).
* `ref/cover_sound.py GAME SEED N`: the sound Z80's coverage (shared with Hyper Sports).
* `ref/mame_cmp_trackfld.py [frame ...]`: the reference against MAME.
* Hatari with sound (`SOUND=1 AVI=1 tools/bench.sh 6000`): the AVI's sound track is silent until the AUTOPLAY's coin
  (19 s: the attract sends no commands), then has the effects, the speech (phrases found in it by correlation) and
  tune 0 (its notes' frequencies in order); the dominant frequencies of the played parts 94-1,700 Hz.

## Verification

No playtest beyond the AUTOPLAY script (coin, start, the name entry, running) in Hatari; the lock-step seeds reach
every event by MAME's cheats.

A recorded expert game (MARP): `ago_trackfld_94320_wolf95.zip` (WolfMAME 0.95, raw, 32,712 frames, 9 minutes;
[docs/marp.md](../../docs/marp.md)), `ref/marp_replay.py` (2026-12-15):

* **The reference follows it to the end**: 94,320 points, MARP's listed score (six BCD digits at $2A80, then a fixed
  0), all six events (6 minutes in Python; shift 1).  It follows only with the main CPU at 2.048 MHz and 60 frames a
  second, the clock of the MAME that recorded it.  With MAME 0.286's source (18.432 MHz / 12 = 1.536 MHz, 60.606 Hz)
  the tasks take longer, and at frame ~1,061 the expert's first press in the 100 m dash comes before the gun (a flying
  start, then no qualification).  The 0.286 source stays the port's reference.
* **Cut and compare**: 54 snapshots, one per 3,000 frames where the foreground waits in its task loop ($6160-$6166),
  each given to `TrackFieldPort` and the translated program and run 600 frames in lock-step: 32,110 frames exact (RAM,
  NVRAM, video RAM, latch Q0/Q7, the sound commands).  Before the fix 22 of them stopped at untranslated code: the
  computed jumps' tables (`JMP [A,X]`) had entries no coverage seed ran (the long jump's phases at $D32E, the high
  jump's at $E2E4, the javelin's steep throw at $E8C5, a main-loop task at $654C).  gen.py's `JUMP_TABLES` (six
  tables, their lengths from the code before each site) now gives every entry as a root.

Full-game verification follows the [status policy](../../docs/port-status.md); nothing here claims a complete playthrough.
