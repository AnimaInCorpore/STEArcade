# Lady Bug (Universal, 1981) on the Atari STE

![Lady Bug on the STE (Hatari)](docs/screenshot.png)

**Status: Verification pending**

Universal's 1981 maze game, where the lady bug eats dots, flips the turnstile doors and collects letters for EXTRA and
SPECIAL while the insects chase her.  The game's logic and picture match the reference exactly in tests, and the
reference matches the arcade's picture in MAME; the colours are close (the arcade shows 17 different colours in play,
the STE 16 at once: a pale yellow becomes yellow).  Music and effects play, not yet compared with the arcade's sound.
It runs at the arcade's full speed in play with 48 to 50 pictures a second (2026-11-27, Hatari); the start of a level
dips to 51-56 arcade frames a second for a few seconds.  To get there the enemies plan their paths a little less
often than on the arcade (Schedule).  A complete playthrough is still to be checked.

## Build and run

```sh
python port.py prepare ladybug             # verify assets/roms/ladybug.zip, unpack (see below)
python port.py cover ladybug               # coverage, seeds 1-13 (build/ladybug/cover<seed>.pkl; ~10 min each, in parallel)
python port.py build ladybug               # -> run/ladybug/LADYBUG.PRG (--sim: run/ladybug_sim/LADYBUG.PRG; --assets: the assets again)
python port.py test ladybug                # logic, render, sprite and sound tests (see "Tests and tools")
python port.py run ladybug                 # Hatari (tools/hatari.sh)
python port.py mame ladybug                # the reference against MAME 0.286 (set MAME=<mame.exe>)
python games/ladybug/tools/prepare.py      # the same steps by the port's own scripts
python games/ladybug/ref/cover.py <seed> 20000
python games/ladybug/tools/assets.py       # the graphics, colours and sprite code (or build.py --assets)
python games/ladybug/tools/build.py [--sim]
python games/ladybug/tools/machine.py 900 out.png        # the reference boots and saves a picture
```

`tools/prepare.py` verifies the thirteen files against `docs/rom_manifest.json` and writes them to
`assets/roms/extracted/ladybug/` and `build/ladybug/mame_roms/ladybug/` (MAME's `-rompath`).  The archive is
`assets/roms/ladybug.zip`, MAME's merged set; the parent's files are at its top.  The palette and the sprite code need
the coverage (`cover*.pkl`: its pen counts and sprite shapes) before `tools/assets.py`.  Paths are relative to this
folder; `engine/`, `tools/`, `port.py` and `docs/` at the top are the repository's.

## Controls

`key_table` in `src/ladybug.s`: Lady Bug has no button.  **Arrows** or either joystick move, **5** / **6** coin,
**1** / **2** start, **Esc** quits.  Jaguar pad / PowerPad (`engine/rt/jagpad.s`): either pad plays (the players take
turns on the upright cabinet), the D-pad moves, **Option** coin, **Pause** start, keypad **1/2** start, **5/6** coin,
**\*** + **#** quit.

## State

* **Reference against MAME** (`ref/mame_cmp_ladybug.py`, MAME 0.286, 2026-11-27, the attract mode from the power on):
  all 96 pens exactly MAME's; at frames 60-2100 (9 checkpoints) the reference's own picture equals MAME's (0 pixels)
  and so does MAME's video RAM drawn by the reference renderer; the RAM differs only in the path search's saved place
  (`$61D3-$61D7`) and the stack.  From frame 2400 on the attract mode drifts (the search's progress depends on the CPU
  timing, which the reference's Z80 core does not have to the cycle): 22-600 pixels at frames 2400-3600.
* **Logic**: `tools/logic_test.py` compares every frame (the RAM, the sprite RAM, the video RAM, the flip latch, the
  hooks' phase and IN1's blank bits, the SN76489 bytes of the frame, and that every changed video RAM cell is listed):
  2026-11-27, seed 1 (3000 frames: attract, coin, play) and seed 11 (6000 frames: levels by cheat), exact.
* **Picture**: `tools/render_test.py` exact against the reference: 100 attract pictures (seed 1), 1000 pictures of play
  (seed 4, frames 1000-4000), 620 of seed 11's later levels (frames 1400-4500).  `tools/sprite_test.py`: 150 made-up pictures exact (16 x 16 and
  8 x 8 sprites at the edges, every shift, flips, holes, hidden entries, cut blocks, 64 KB crossings, consecutive
  pictures).
* **Sound**: `tools/sound_test.py`: the register files, latches, the YM's channel choice and registers equal
  `tools/sound.py` every frame (seed 1, 3000 frames).
* **Hatari** (`tools/hatari.ps1 -Frames 4000`, AUTOPLAY): no crash, no late border event; the pictures look right
  (the intro, the maze in play).
* Open: the colours: one palette of 16 for the 17 seen (the pale yellow `(255,255,81)` of a sprite colour shows as
  yellow, the light blue `(0,174,255)` as `(34,170,255)`).
* Open: the coverage reached levels 1-14 (cheats), the letters and two players (seed 13 pokes a high score; that it
  reaches the name entry is not checked), not every level's
  vegetable or the end of a long game; the 8 x 8 sprites were never seen (drawn by the row path, tested by
  `sprite_test.py`).
* Not checked against MAME: play with input, sound.  Not done: the flip screen (cocktail; the port is upright), the
  freeze switch.

## How it works

MAME set `ladybug` (Lady Bug; MAME 0.286's `universal/ladybug.cpp`, `ladybug_video.cpp`, the authoritative source
tree).  The board has one Z80 at 4 MHz, two SN76489s, one 2-bit tile layer (32 x 32 cells of 8 x 8) with per-row
scroll registers and sprites of 16 x 16 and 8 x 8 (2 bits) from `ladybug_video_device`.  There is no frame interrupt:
the program polls the vertical blank in IN1; coin 1 raises the NMI, coin 2 the IRQ.  The Z80 program is statically
translated to 68000 code with inline leaves and runs in lock-step with the reference's port schedule, the polls of the
blank as hooks.  The two SN76489s' tones and noise play on the YM2149.  The picture is MAME's ROT270 picture,
192 x 240, the tiles composited per cell, the sprites by generated sprite code (`engine/sprite_programs.py`).  The
colours are one fitted palette of 16 (Colours).

### The board and the reference

`tools/machine.py` (`LadyBug`: the arcade's timing; `LadyBugPort`: the port's schedule), from MAME's driver:

* Z80 at 4 MHz.  The screen: 312 x 262 pixel clocks at 4.914 MHz (9.828 MHz / 2), 60.115 Hz, so 66539.68 CPU cycles a
  frame; visible raw x 8-247, y 32-223 (240 x 192), ROT270.  The blank: lines 224-261 and 0-31.
* ROM 0000-5FFF, RAM 6000-6FFF, sprite RAM 7000-73FF (write only), 8000-8FFF reads 0, IN0 9000 (the joystick 0-3,
  start 1 / 2, tilt), IN1 9001 (the second joystick, or the first on the upright cabinet; bit 6 the blank low, bit 7
  high), DSW0 9002 (default $DF), DSW1 9003 ($FF), the video latch A000-A007 (Q0 flip), SN76489 #1 B000-BFFF, #2
  C000-CFFF, video RAM D000-D3FF (codes) / D400-D7FF (colour 0-2, code bit 8 in bit 3), IN2 E000 (unused).
* Coin 1 is the NMI (on the press), coin 2 the IRQ held until taken (IM 1: RST 38).  Both handlers credit the coin; in
  the attract mode the NMI's handler returns to `$035F` instead of the interrupted code (it rewrites its return
  address).
* Colours: `ladybug_palette`'s network (470 / 220 ohm, 470 pull-down, `compute_resistor_weights` as resnet.cpp computes
  it) for the 32 PROM colours; the characters' 32 pens (pen 0 transparent over the bitmap's pen 0, black), the sprites'
  64 through the lookup PROM `10-1.f4` (its nibbles bit-reversed).
* Renderer (`render_raw`): the tile layer with MAME's per-row scroll (row r's scroll is the code at D000 + (r & 3) * 32 +
  r / 4; Lady Bug keeps them 0), then the sprites: the blocks $380 down to $080, in a block the entries before the
  first 0 byte, the last first; ypos = block offset / 4 | byte 0's fine y; a 16 x 16 at (x, ypos - 8), an 8 x 8 at (x,
  ypos); clipped to the visible area, pen 0 transparent.  Upright only.

**Against MAME** (`ref/mame_cmp_ladybug.py [frames]`): `engine/mame_frames.lua` in MAME 0.286 (the official binary;
the repository's `m68k.exe` has no `ladybug`), run hidden through `engine/mamewin.py`, writes the pens, the RAM, the
video RAM and the picture; the timed reference runs from the power on to the same frames.

**Coverage** (`ref/cover.py <seed> [frames]`, 20000 frames each, the seeds in its docstring): random play to the game
over, MAME's cheats (infinite lives `$6066`, "one object to end the level" `$60A9`, the EXTRA / SPECIAL letters), two
players, the other DIP switches and coin 2, the rack test switch, a high score.  2026-11-27: 7391 pcs; levels 1-14
reached.  What it found: the SN76489s are written with `ld (hl),n`, `ld (nn),a` and others; the sound driver reads its
tables' nibbles with `rrd` / `rld` of ROM bytes (and the coin handlers DSW1's): MAME ignores those stores; IN1 is
read at the hooks and at three joystick reads (`$2E7C`, `$3637`, `$5213`); `ld a,r` (random numbers) at 7 sites; no
computed jumps, no `in` / `out` or `halt`.

### Schedule

The arcade's program waits for the blank itself: its main loop runs the game's logic in the active display, then the
enemies' path search (`$447D`, a flood fill over the maze that saves its place at `$61D3-$61D7`) until the blank
begins (`$4524` / `$459C` check IN1 between its steps), waits for the blank (`$1FD2`), writes the sprite RAM and waits
for the blank's end (`$213C`).  Other screens wait the same way (`$052E` / `$0532`, `$1CA6` / `$1CAA` / `$1CB6`,
`$175F` before each sprite RAM byte of the clear).

`machine.LadyBugPort` (the reference) and `src/ladybug.s` (the runtime) make those polls hooks (gen.py `HOOKS`): a
wait for the blank ends the arcade frame when the active display is on (the runtime draws the picture when due, waits
for the next frame, copies the inputs into the block, delivers a new coin's NMI / IRQ with TOKEN as the return
address) and the blank begins; a wait for its end begins the active display; the search gets `BUDGET_STEPS` = 30
checks a frame, then the frame ends there.  Everything else takes no time; IN1's blank bits come from the hooks.  The
arcade's attract mode does 34-60 search steps a frame when busy (the timed reference: median 34).  The searches the
arcade finishes, seed 4's 4000 frames of play (a new search started at `$449A`): the timed reference 1792, the
port's schedule 1315 with 40 steps, 1122 with 30, 930 with 24, 740 with 16; so the enemies' paths come later than on
the arcade, with 30 at about 60% of its pace.  30 since 2026-11-27 (was 40; see Speed).  `ld a,r` reads a 16-bit LFSR in both
(`rnd`, `z80_rnd`).  The program's stack starts at the odd `$67FF`, where the 68000's word pushes take an address
error: both start it at `$67FE` (`SP_FIX`; nothing addresses the stack but through SP).

### Translation

`tools/gen.py`: the program flat (24 KB) in a 64 KB block (`signed` mode, the fast register map), IY / F' / I at
`$8E00-$8E04` (reads there give 0 on the board, the program has none), inline leaves (`INLINE`, `LB_INLINE`), the IRQ
gate `z80_iff`.  8709 instructions (7391 seen by the coverage, 1318 found by discovery), nothing unsupported, nothing
missing.  Every store into $B000-$CFFF is followed by `lb_snd_*` (the byte read back from the block into the sound
ring); the 366 video RAM store sites list their cell (`lb_mark_*`: the address & $3FF) for the renderer; `rrd` / `rld`
of the ROM and of DSW1 are translated without their store.

### Picture

`src/render.s`, `tools/assets.py`; after Mr. Do!'s renderer, the details in `src/render.s`'s header.

* **Turned** as MAME's ROT270: picture pixel (X, Y), 192 x 240, is the raw pixel (x = 247 - Y, y = 32 + X); raw cell
  (tx, ty) is the 8 x 8 cell at X = 8 ty - 32, Y = 240 - 8 tx.  Centred: screen x 64-255 (the edges on 16-pixel
  groups), `PIC_TOP` 18, `PIC_LINES` 240; 24 guard lines above the picture, 20 below.
* **Tiles**: one layer, every shown cell opaque on the screen (pen 0 is black).  A changed video RAM cell (the
  writers' list, compared with a copy) is converted (the colour's four pens from `sel_tab`, long operations) into a
  clean screen with `movep.l` and listed for each display buffer.  The per-row scroll is not drawn: Lady Bug keeps its
  registers 0 (`render_test.py` stops if one is not).
* **Sprites** over the tiles in MAME's order: Time Pilot's preparation (`engine/sprite_programs.py`: rows grouped by
  mask, one- or two-word passes per row and shift, code per shape and pass-type pattern, end masks from a stream;
  [sprite-preparation.md](../../docs/sprite-preparation.md)) for the coverage's 140 shapes (image x flips): 1,735
  routines, 181 KB of streams; others (every 8 x 8 sprite, in the left 8 x 8 of a 16 x 16 box) and 64 KB crossings the
  row path (`draw_cell`).  Clipped at the group-aligned side edges (the inner word only), culled wholly outside; whole
  into the guard lines.  Damage: the drawn lines and words, restored by short HOG copies.

### Colours

The 32 PROM colours are 20 different ones, 17 of them seen in the coverage (`ref/cover.py`'s pen counts, every 16th
frame of the 13 seeds).  One palette of black and 15 from the shared default fitter, flat
([colours.md](../../docs/colours.md); `engine/palette_native.py`, one STE index per pen): mean error 0.48 a channel
over the pixels; the two colours that move are named under State.

### Sound

`src/sound.s`, `tools/sound.py`, after Mr. Do!'s.  The two SN76489s (4 MHz) go to the YM2149: the runtime puts the
game's bytes into a ring; at each arcade frame's start `snd_frame` writes them into two register files as MAME does,
then puts the eight voices (six tones, two noises) on the YM:

* the three loudest audible voices (ties: the lower voice), a YM channel that holds a chosen voice keeping it;
* tone periods N -> N (the SN's 4 MHz / (32 N) is the YM's 2 MHz / (16 N)); attenuation a -> the YM's level
  15 - round(2 a / 3), 15 -> silent;
* a noise voice (the game's effects use the first chip's white noise, rates 0 and 2): the channel's noise on, its
  tone off; the YM's noise period from the loudest noise chosen: rate 0-2 -> 16 << rate, rate 3 -> tone 2's N, at
  most 31.  Periodic noise is played as white noise.

## Speed

| measured | setup | logic | pictures | Musashi |
|---|---|---|---|---|
| 2026-11-27 | Hatari, `tools/hatari.ps1 -Frames 6000` (AUTOPLAY; Hatari's sound off, the player runs), `BUDGET_STEPS` 30 | 60 /s (100%) in 54 of 58 two-second windows; 51-56 in four at the first level's start | 49.7 /s in play (48-50) | logic 59.5k cycles an arcade frame (seed 4, 4000 frames) |
| 2026-11-27 | Musashi, `render_test.py 4000 --seed 4 --start 1000 --every 3` | | | a picture 14.8k CPU + 6.1k Blitter |

The path search's budget (the arcade gives it its spare time; 43% of the Z80 instructions at 40 steps a frame),
measured 2026-11-27, every build exact in lock-step with its reference (`logic_test.py 4000 --seed 4 --budget n`):

| `BUDGET_STEPS` | logic, Musashi (cycles an arcade frame) | Hatari 6000 VBLs: arcade frames / s | pictures / s in play (mean, min) | searches finished in 4000 frames (arcade timing: 1792) |
|---|---|---|---|---|
| 40 | 66.2k | 58.0 (54 of 58 windows at 60) | 46.3, 44 | 1315 |
| **30** (kept) | 59.5k | 58.0 (the same) | 49.7, 48 | 1122 |
| 24 | 53.7k | 58.0 (the same) | 50.0, 50 | 930 |
| 16 | 47.5k | 58.0 (the same) | 50.0, 50 | 740 |

The logic keeps the arcade's pace at every budget (the four slow windows at the first level's start are the same in
all: not the search); the budget buys pictures, 50 a second being the STE's most.  30 takes nearly all of it for the
smallest change to the enemies.  Techniques other ports use that may apply:
[speed.md](../../docs/speed.md#techniques-that-look-applicable-elsewhere-2026-11-07) (a native for the search).

## Tests and tools

```sh
python games/ladybug/tools/logic_test.py 3000 --seed <n>       # the lock-step test
python games/ladybug/tools/render_test.py 3000 --seed 4 --start 1000 --every 3   # the pictures against the reference
python games/ladybug/tools/sprite_test.py                      # made-up pictures: edges, shifts, 8 x 8, 64 KB
python games/ladybug/tools/sound_test.py 3000                  # the sound player against tools/sound.py
python games/ladybug/ref/mame_cmp_ladybug.py [frames]          # the reference against MAME's picture (MAME 0.286)
powershell -File games/ladybug/tools/hatari.ps1 -Frames 4000   # Hatari on Windows (counters, AVI, stills)
games/ladybug/tools/bench.sh 4000                              # the same on macOS
```

`port.py test ladybug` runs prepare, the simulator build, `logic_test.py` (3000 frames, and 6000 of seed 11: the
later levels), `render_test.py 3000 --seed 4 --start 1000 --every 3` (play) and `4500 --seed 11 --start 1400
--every 5` (levels), `sprite_test.py` and `sound_test.py 3000`.

## Lessons

### 2026-11-27: a program that waits for the blank itself

With no frame interrupt the port's frame is where the program waits for the blank; the program's own time-filling
work (the path search, which stops when the blank begins) needs a budget instead of the beam.  Six static wait loops
were found by their form (`bit 7,(hl)` / `bit 6,a` jumping back to themselves); the coverage then checks that IN1 is
read nowhere else but at the hooks and three joystick reads.

### 2026-11-27: an odd stack and stores into the ROM

`ld sp,$67FF` runs fine on the Python reference and Musashi and takes an address error on the STE (Hatari's first run
crashed in the first push): Musashi does not fault on odd word accesses.  The sound driver's `rrd` then `rld` of the
same ROM byte reads its two nibbles on the board (the store is ignored); translated as written they would change the
ROM copy in the block and lose the low nibble.

## Verification

The coverage seeds (random play to the game over, levels 1-14 by MAME's cheats, two players, the DIP switches and coin
2, the rack test, the letters, a high score) are the lock-step and render evidence above.  Wanted: a natural playthrough
in Hatari (every level type, the bonus screens, the high score entry, the build identity and the input recording
kept; the controls and the sound checked by hand).

A recorded expert game (MARP): `jrv_ladybug_1103500_wolf185.zip` (WolfMAME 0.185, MAMEINP 3.5, 278,334 frames, 77
minutes; [docs/marp.md](../../docs/marp.md)), `ref/marp_replay.py` (2026-12-16):

* **The reference follows it to the end**: 1,103,500 points, MARP's listed score, in level 72 (87 minutes in Python,
  53 frames a second; shift 0).  The enemies take `ld a,r`, so the board must run as 0.185 ran it (`Board185`):
  frames of exactly 1/60 s with the VBLANK the first 2,500 us of each (`set_refresh_hz(60)`,
  `set_vblank_time`; the raw screen parameters of the 0.286 source, 60.115 Hz, came in 0.228), the inputs and a
  coin's NMI at the frame's start, and the scheduler's whole cycles up to the VBLANK timer (that decides the rounds of
  the wait at $1FD2, and so R).  The 0.286 source stays the port's reference.
* **Cut and compare**: 92 snapshots, one per 3,000 frames where the main loop waits for the blank ($1FD2 / $1FD4),
  each given to `LadyBugPort` and the translated program and run 600 frames in lock-step: 55,200 frames exact
  (RAM, sprite and video RAM, flip, the blank, the SN76489 bytes; every video RAM change marked), levels 1-72.  The
  cuts found stores without marks: $310F, $318E and $3190 (covered code, colour RAM addresses no seed wrote: the
  colour 7 of a letter not yet collected, the top multiplier step; `STATIC_WRITES`) and, in level 13, the bonus
  value at $D1F0 / $D210 ($08FB-$093B, a routine no seed ran).  gen.py now marks every store of uncovered code
  (`discover.uncovered_writes`, 182 sites).
* Open: `ref/cover.py`'s `SCORE` is $606A, but the score is $6068-$606A, high byte first (the replay reads it there
  and reaches the listed score): seed 13's high-score poke writes $606B / $606C, not the score.

Full-game verification follows the [status policy](../../docs/port-status.md); nothing here claims a complete playthrough.
