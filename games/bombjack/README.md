# Bomb Jack (Tehkan, 1984) on the Atari STE

![Bomb Jack on the STE (Hatari)](docs/screenshot.png)

**Status: Incomplete**

Tehkan's 1984 platform game in which Jack leaps around five stage pictures collecting bombs.

* The game's logic, picture and sound match the arcade model exactly in the tests; the colours are the 16 the STE
  can show at once, chosen for each stage picture.
* The music and effects play (the three sound chips' nine voices folded onto the STE's three).
* In play it runs at the arcade's full speed (median; 82% at the slowest tenth) and draws about 30-35 pictures a
  second (Hatari, 2026-11-27); stage changes and the title take longer.
* Still to do: the cocktail-table screen flip, a check of a complete game, listening to the sound.

## Build and run

```sh
python port.py prepare bombjack            # verify assets/roms/bombjack.zip, unpack to assets/roms/extracted/bombjack/
python port.py cover bombjack              # coverage: ref/cover.py seeds 1-15, ref/cover_sound.py 0-3 -> build/bombjack/
python port.py build bombjack              # -> run/bombjack/BOMBJACK.PRG (--sim: run/bombjack_sim, the Musashi build)
python port.py test bombjack               # logic, render, sprite and sound tests (see "Tests and tools")
python port.py mame bombjack               # the reference against MAME (MAME=...\mame.exe)
python games/bombjack/tools/assets.py --training   # docs/colour_training.json from the coverage, then the assets
powershell -File games/bombjack/tools/hatari.ps1 -Frames 3000   # Hatari: counters, an AVI, stills (DEBUG + AUTOPLAY)
```

Supply `assets/roms/bombjack.zip` (MAME's set; `docs/rom_manifest.json` has the 16 files' sizes, CRCs and SHA-1s).
Nothing ROM-derived is in git but the colour counts (`docs/colour_training.json`).  `hatari.ps1` takes the Python from
`PYTHON` or `venv/bin/python.exe`.

## Controls

**5/6** coin 1 / 2, **1/2** start, **arrows** move Jack, **Space / Control / Z** jump (hold a direction to steer,
press again in the air to float), **Esc** quits; joystick port 1 player 1, port 0 player 2; Jaguar pads.  DIP
switches: MAME's defaults (3 lives, upright, demo sounds on; bird speed and enemies "hard", special coin easy).

## State

* **Reference against MAME 0.286** (`ref/mame_cmp_bombjack.py`, `port.py mame bombjack`, 2026-11-27, the
  `mame0286b` binary matching the authoritative source of `AGENTS.md`): the reference renderer draws MAME's memory and
  latches with **0 differing pixels** at frames 300-6000 (boot screen, title, high-score table, attract demo on two
  stages), and the palette RAM's 128 colours equal MAME's pens at every frame.  The write-only sprite RAM and latches
  come from write taps.  The logic in MAME's schedule (`BombJack.run_frame`, `engine/z80.py`) is not frame-exact: with
  `engine/z80mame.py` its RAM equals MAME's at frames 1200 and 1300 at an instant ~10k cycles after VBLANK (where
  MAME's frame_done dump lands), then the attract demo's random state drifts; the port runs its own schedule anyway
  (below), so this was not pursued.  No difference between the 0.286 source and the binary was seen.
* **Logic** (`tools/logic_test.py`, 2026-11-27): exact against the reference's port schedule every frame (RAM
  $8000-$8FFF with the five task stacks' live parts, video and colour RAM, sprite and palette RAM, the latches, the
  NMI enable, the sound commands; every video RAM change marked, every palette change flagged): seeds 1, 4, 5, 9, 10,
  12 and 14 for 8,000 frames each (attract, coin, play, every stage by cheats, two players, the DIP switches): 56,000
  frames, with the natives and guards below.
* **Picture** (`tools/render_test.py`, 2026-11-27): exact in the shown STE indices, the side bands black: seed 1 540
  pictures (every 5th of frames 300-3000: attract, title, play), seed 4 600 (every 9th of frames 600-6000: every
  stage).  Seed 1's average a picture 84k CPU + 10k Blitter cycles (Musashi), a play picture ~65k + ~10k; a stage
  change ~4M (the background drawn, every cell composed and copied).  `BLIT_STATS=256`: every pass HOG, the longest
  256 bus cycles, none on a shared bus.
* **Sprites** (`tools/sprite_test.py`): 196 made-up pictures exact (16 x 16 and 32 x 32 sprites at both side edges at
  every shift, flips, generated and row path, 64 KB crossings on two lines, the guard lines, 60 moving pictures with
  flashing sprite colours).
* **Sound** (`tools/sound_test.py`, 2026-11-27): the STE player equals its model `STEBoard` every frame (seed 1, 3,000
  frames: the driver's RAM with the chips' register images, the YM's registers and channel choice).  Nobody has
  listened to it; it was not compared with MAME's audio.
* **Hatari** (`tools/hatari.ps1`, DEBUG + AUTOPLAY, 1,500 and 6,000 VBLs, 2026-11-27): no crash, no late border
  event; the stills show the boot, the high-score table, the title and play (the screenshot above).
* Open: speed (the logic), the cocktail flip (`$B004`; the reference draws it, the STE does not), a recorded play, a
  complete game, the sound against MAME.

## How it works

MAME set `bombjack` (`tecmo/bombjack.cpp`, the video in the same driver).  The 4 MHz main Z80 is statically translated
to 68000 code and checked in lock-step; the sound board's 3 MHz Z80 driver is translated too, its three AY-3-8910s
mixed onto the YM2149.  The picture is the turned 224 x 256 picture centred in the 320-pixel screen: a background
picture drawn when the stage changes, the character layer composed over it into a clean screen, the sprites drawn by
the Blitter with generated code (`engine/sprite_programs.py`).  Colours: a 16-colour palette per stage picture.

### The board and the reference

`tools/machine.py` follows MAME's driver: a 4 MHz Z80, 6 MHz pixel clock, 384 x 264 (a line 256 Z80 cycles, a frame
67,584: 59.19 Hz), lines 16-239 visible, ROT90.  ROM $0000-$7FFF and $C000-$DFFF (data only: no code ran there),
RAM $8000-$8FFF, video RAM $9000-$93FF, colour RAM $9400-$97FF, sprite RAM $9800-$987F (write only), the sprite control
latches $9A00/$9A01 (which entry pairs are 32 x 32), palette RAM $9C00-$9CFF (128 colours, xBGR_444), the background
latch $9E00 (bits 0-3 the picture of the maps ROM, bit 4 on), the I/O at $B000 (inputs active high; writes: $B000 the
NMI enable, $B004 flip), the sound latch $B800.  The VBLANK NMI (while $B000 bit 0 is 1).

The program is a kernel of five tasks (stacks of 128 bytes from $8F80 down) preempted by the NMI: the handler ($0066 ->
$01C0) saves the registers on the running task's stack, does the frame's work, then resumes the first ready task with
`retn` or starts one.  The tasks wait for the NMI in small loops on the countdown $806E, which the NMI decrements.

**The port's schedule** (`BombJackPort`): those wait loops are the hooks (`machine.HOOKS`: 13 loops on $806E, the
scheduler's idle scan $0216-$0232, the title's coin / start poll $450B-$4534, the play's start poll $49AD-$49D1;
`gen.py` emits a table): reaching one whose countdown is not 0 ends the frame's work; the next NMI is delivered there
with the loop's head as its return address.  A task that overruns its frame on the arcade (stage set-up, 1-7 frames of
work; the play loop $468D then skips the rest of its round) finishes its work here before the NMI comes.  The boot's
self-test (`$0120`: ROM checksums and a RAM test with the NMI off, ~1,184 frames) is skipped by `jp $0126`
(`machine.SKIP_TESTS`; nothing reads those bytes later: the coverage checks it).

RAM (MAME's cheats): lives $819B, invincibility $824A, "finish this level" $81A2 = 0, credits $8017.

**Coverage** (`ref/cover.py` seeds 1-15, 20,000 frames each): 7,332 pcs; the five stage pictures ($10-$14) by the
cheats, the title ($1D), two players, the DIP switches.  The sound Z80 (`ref/cover_sound.py`): the game's own commands
and random ones of the driver's ($01, $10-$2E and their stops $90-$AE): 643 pcs.

### Translation

`tools/gen.py`, Pooyan's settings: `z80x.FAST`, the flat 64 KB block, inline leaves (16 instructions): 8,381
instructions, every one the coverage ran.  70 video / colour RAM write sites mark their cell (`bj_mark_*`), palette
writes set `pal_dirty`; the input reads go to $B100-$B105 (an image of the I/O block: $B000 is also the NMI enable's
store); `ld ($B800),a` calls `bj_sound`.  Flags exact at the hooks and `bit` setting S (the NMI saves AF on the task
stacks).  The text printers `$00CF` / `$00D8` read three inline bytes after their call and return past them
(`$0B8A` rewrites the stacked return address): `engine/discover.py` got `call_data` (the code goes on at the call + 6)
and their rets go through the dispatch table.

### Schedule

**Natives** (`gen.py` NATIVES, `src/bombjack.s`; each checked by the lock-step test, the flags after each shown dead
by its callers' code): `$0982` / `$0996` copy 8-byte sprite entries; `$18C7` is |HL|.  **Guards** (`gen.py` GUARDS,
lines put at an instruction's start): `$6590` returns at once on its three early exits instead of saving and
restoring six registers; `$0684` adds 16 x A to IY at once instead of a loop of `add iy,de`.  The sound driver's
natives (`sndgen.py`): `$04E6`, its 16 register writes of a chip (nothing on the STE), and `$03F8`, a 16-bit
division (`divu`).

### Schedule

`src/bombjack.s` (Pooyan's runtime): `z80_hook` looks the pc up in `bj_hooks`; a loop that spins draws the picture when
due, waits for an arcade frame (59.19 a second from the VBL in 16.16 fixed point), runs the sound board's frame and
jumps to the NMI with a fresh 68000 stack.  Inputs: keyboard, joysticks and Jaguar pads as Pooyan's, the arcade's
active-high bits.

### Picture

`src/render.s`, after Pooyan's.  Three display buffers, a clean screen and the background alone (`bg_img`).

* **Background**: the latch's picture, 14 x 16 tiles of 16 x 16 (each a group of four plane words), drawn pixel by
  pixel through the pens' STE indices when the latch changes or a pen the picture shows changes its index
  (`bj_bgpens`); with bit 4 clear, pen 0's colour everywhere.
* **Characters**: a listed cell is composed over `bg_img` into the clean screen (`movep.l`: the background where the
  character is transparent) and listed for each display buffer; baked per (code, colour) on first use and again when
  its colour's epoch moves on.  Cells of a colour whose pens change index are found through per-colour bitmaps.
* **Sprites**: entries 31 down to 8, 16 x 16, or 32 x 32 for the pairs between the control latches (drawn as two
  16-pixel-wide halves of 32 rows).  Baked per (shape, colour) into a cache with up to 20 variants a key (the
  colour's eight pen indices: a flashing colour's states stay baked); the coverage's 161 shapes have generated code,
  the rest and 64 KB crossings the row path; clipped at the side edges (the inner word), whole into the guard lines.

### Colours

`tools/assets.py`: one 16-colour STE palette per background latch value (the five stages, the title; others the fit of
all), fitted by the shared default fitter (`engine/palette_quantize.py`, flat) on the coverage's pixel counts of that
stage (`docs/colour_training.json`); every RGB444 colour maps to its nearest (4 KB a table), so a pen's index follows
its current colour in the palette RAM.  The arcade's colours are RGB444 like the STE's: what is chosen is exact.
Palettes 14 and 15's pens 1-7 cycle through a rainbow every few frames (the multiplier's box, small items): they take
the STE indices 14 and 15, whose colours are set every picture to pens 116 and 124's (the box cycles as one colour
instead of a gradient); the other 14 are fitted.  The palette goes with each published picture.

### Sound

The board (`tools/sound.py`): a 3 MHz Z80, ROM $0000-$1FFF, RAM $4000-$47FF, the command latch $6000 (a read clears
it), three AY-3-8910 at 1.5 MHz on I/O ports $00/$01, $10/$11, $80/$81; the VBLANK is its NMI.  The driver keeps each
chip's 16 registers as an image in its RAM ($4360-$438F) and writes all of them every frame; its NMI handler reads one
command a frame (the main CPU queues them at $8700 and sends one per NMI).  No envelopes are used; noise on chip 1.

* **The STE's schedule** (`PortBoard`, `src/sound.s`): each arcade frame the NMI handler with the command the main
  CPU wrote during the frame before, then the loop until it waits again (the hook at $0097).  The `out`s are
  translated as nothing: the player reads the images.  675 instructions.
* **YM** (`snd_ym`, Pooyan's method for nine channels): the three loudest audible channels on the YM's three, a channel
  keeping its YM channel while chosen; periods x 4 / 3 (1.5 -> 2 MHz) through a table.
* The reference in MAME's schedule (`MameBoard`, `TimedBombJack`) exists but was not compared with the STE's schedule
  yet.

## Speed

| measured | setup | logic | pictures | Musashi |
|---|---|---|---|---|
| 2026-11-27 | Hatari, `hatari.ps1 -Frames 6000 -Avi 0` (DEBUG + AUTOPLAY, with sound; boot, attract, coin, play), the natives | 53.3 /s over the run (90%); play windows (2 s) median 59 (100%), 10th percentile 48.5 | 30.5 /s over the run; play median 34.5, 10th percentile 17 | logic 56-96k cycles an arcade frame (8,000 frames of each seed, with sound), a play picture ~65k + 10k Blitter |
| 2026-11-27 | Hatari, `hatari.ps1 -Frames 9000 -Avi 0 -Extra -D,PLAYBACK=1` (the recorded play of `tools/play_inputs.py`: seed 1's 6,000 arcade frames of coin, start, play; with sound) | 6,000 frames in 5,647 VBLs: 53.1 /s (90%) | 31.2 /s (30.2 without `ldir_const`) | |
| 2026-11-27 | the same before the natives | 50.7 /s (86%); play median 56, 10th percentile 47 | 22.4 /s; play median 16.5, 10th percentile 12.5 | logic 72-118k |

The logic decides the picture rate: the pictures get what it leaves.  It costs ~75k 68000 cycles (Musashi) for an
arcade frame whose Z80 work averages ~27k cycles (0.4 of a frame); the rest of its profile is flat (push / pop-heavy
object routines, short `ldir`s, the kernel's NMI handler).

What made the logic faster (2026-11-27; `logic_test.py`, Musashi, the average of 8,000 frames: seed 1 94.3k -> 74.7k,
4 98.8k -> 78.7k, 5 104.8k -> 83.6k, 9 118.4k -> 95.9k, 10 92.2k -> 73.1k, 12 80.1k -> 63.3k, 14 71.6k -> 55.8k):

* **The sound driver's register writes** (`$04E6`, 48 rounds of `out` a frame that write nothing on the STE) as a
  native, its division `$03F8` with `divu`, `snd_ym` skipped when the images did not change (a third of the frames):
  ~20k -> ~13k a frame.
* **`$6590`'s early exits** before its six pushes (~9k -> ~1.5k a frame), the sprite entry copies `$0982` / `$0996`,
  the multiply loop `$0684`, `|HL|` `$18C7`.
* **`ldir` of a known count** (`engine/z80x.py` `Config.ldir_const`, on here; `BJ_LDIR_CONST=0` builds without):
  the `ldir`s whose count every path sets with `ld bc,nn` copy unrolled (34 of them): logic -2.1..-2.4% on every seed
  (seed 1 74.7k -> 73.1k, 9 95.9k -> 94.0k); the recorded play in Hatari 5,688 -> 5,647 VBLs, 30.2 -> 31.2 pictures a
  second (with the buffers moved by `-D BUF_PAD=$D00`: 30.3 -> 31.0).
* Not worth it: larger inline leaves (`BJ_INLINE` 32 or 64: 85.1k -> 84.8k).

**Benches**: the AUTOPLAY script writes its inputs from the VBL, so a build of another speed plays another game: one
build moved by 3 KB gave 30.5 or 24.1 pictures a second.  Compare builds with the recorded play (`PLAYBACK`,
`tools/play_inputs.py`): its inputs go to each arcade frame, the game is the same.

What made the picture fast (Musashi, seed 1's play, frames 1000-3000):

What made the picture fast (Musashi, seed 1's play, frames 1000-3000):

* **Rainbow slots** instead of mapping the cycling pens to the nearest fitted colour: the background was redrawn and
  characters re-baked every few frames (310k -> 176k a picture).
* **Sprite variants per colour state** instead of re-baking a flashing colour's sprites (bake_sprite 58k -> 4k a
  picture; 120k -> 65k).
* **Per-colour cell bitmaps** instead of scanning the colour RAM when a colour changes.
* **The background by pixel pairs** (`bj_bgpairs` through per-colour tables of longs, `movep.l`) instead of pixel by
  pixel: a stage change 12-15M -> 4M cycles.
* **Generated sprite code** (`-D REN_GEN=0` builds the row path alone): seed 1 82.2k + 10.7k -> 76.4k + 8.9k a
  picture, seed 4 98.2k + 7.8k -> 94.3k + 6.6k (frames 1000-1600, exact both): kept.

Techniques other ports use that may apply: more natives (the object routines `$062F`, `$2205`, `$20C0`), leaner
hooks ([speed.md](../../docs/speed.md#techniques-that-look-applicable-elsewhere-2026-11-07)).

## Tests and tools

```sh
python games/bombjack/tools/logic_test.py 8000 --seed 4   # the translation in lock-step with the reference
python games/bombjack/tools/render_test.py 3000 --start 300 --every 5 [--prof] [--shots DIR]
python games/bombjack/tools/sprite_test.py                # made-up pictures: both edges at every shift, 32x32, 64 KB
python games/bombjack/tools/sound_test.py 3000            # the sound driver and YM mix against sound.py
python games/bombjack/tools/play_inputs.py 6000          # build/bombjack/play_inputs.bin: the recorded play for PLAYBACK
python games/bombjack/ref/mame_cmp_bombjack.py [frame ...] [--keep DIR]   # the reference against MAME
python games/bombjack/ref/cover.py <seed> 20000           # coverage (OPENBLAS_NUM_THREADS=1 when many run at once)
python games/bombjack/ref/cover_sound.py <seed> 20000
```

`port.py test bombjack` runs prepare, the simulator build, `logic_test.py` (3000 frames, and 6000 of seed 4: the
stages), `render_test.py` (seed 1 and seed 4), `sprite_test.py` and `sound_test.py 3000`.

## Lessons

### 2026-11-27: a task kernel's wait loops as hooks

The NMI preempts the tasks wherever they are, but they spend nearly all their waiting in small loops on one countdown.
Hooking those loops, with a native test of the countdown (a loop whose countdown is already 0 must not end the frame)
and the loop's head as the NMI's return address, gives a deterministic port schedule; a cycle limit in the reference's
`run_to_hook` finds any wait loop that is missing.

### 2026-11-27: dead stack in a multi-stack kernel

The lock-step test leaves out the stack below SP; with five task stacks, a finished task's whole stack is dead too
(inlined calls write no return address there), and the scheduler's idle loop runs on the last task's SP, exactly on
the boundary of two task regions: the regions are open at the bottom.

### 2026-11-27: a fixed-point frame rate and the carry

The VBL adds 59.19 / 50 arcade frames in 16.16 fixed point.  `move.w d0,vbl_acc` between the `add.w` and the `bcc`
cleared the carry: the game ran at exactly 50 arcade frames a second until the bench's per-window rates showed it.

### 2026-11-27: colour cycling and run-time pen maps

Mapping every pen through its current colour is exact but makes cycling pens change index every few frames: each
change re-baked characters and sprites and redrew the background (one picture 4M cycles).  Dedicated slots for the
rainbow, sprite variants per colour state and per-pen background masks fixed it.

## Verification

The coverage seeds (every stage by cheats, two players, the DIP switches, the attract cycle) are the lock-step and
render evidence above.  No recorded play, no complete game.

Full-game verification follows the [status policy](../../docs/port-status.md); nothing here claims a complete playthrough.
