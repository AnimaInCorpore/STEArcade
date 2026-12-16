# Galaxian (Namco, 1979) on the Atari STE

![Galaxian on the STE (Hatari)](docs/screenshot.png)

**Status: Incomplete**

Namco's 1979 space shooter: a swarm of aliens sways above the player's ship and dives at it in formation.

* The game's logic and picture match the arcade exactly in tests, the scrolling star field included (16 STE colours
  hold the arcade's own; the stars take the nearest of them).
* The sounds (the melodies, the swarm's hum, the shots and the explosions) are imitated on the STE's sound chip: the
  arcade makes them with analog circuits, so they sound alike, not the same.
* It runs at about 93% of the arcade's speed with about 27 pictures a second (measured 2026-11-27, with sound).
* Still to do: more speed for the picture, the cocktail-table screen flip, a check of a complete game.

## Build and run

```sh
python port.py prepare galaxian           # verify assets/roms/galaxian.zip, unpack to assets/roms/extracted/galaxian/
python port.py cover galaxian             # coverage, seeds 1-15 -> build/galaxian/cover<seed>.pkl
python port.py build galaxian             # -> run/galaxian/GALAXIAN.PRG (--sim: run/galaxian_sim, the Musashi build)
python port.py test galaxian              # logic, render, sprite and sound tests (see "Tests and tools")
python port.py mame galaxian              # the reference against MAME (MAME=<a MAME 0.286 or WolfMAME 0.248 exe>)
python games/galaxian/ref/cover.py <seed> 20000
python games/galaxian/tools/gen.py        # -> build/galaxian/code_main.s, translation.json (needs the coverage)
python games/galaxian/tools/machine.py    # the reference in MAME's schedule: 600 frames
powershell -File games/galaxian/tools/hatari.ps1 -Frames 3000   # Hatari: counters, an AVI, stills (DEBUG + AUTOPLAY)
```

Supply `assets/roms/galaxian.zip` (MAME's set; `docs/rom_manifest.json` has the 8 files' sizes, CRCs and SHA-1s).
Nothing ROM-derived is in git.

## Controls

**5/6** coin 1 / 2, **1/2** start, **left / right arrows** move the ship, **Space / Control / Z** fire, **Esc** quits;
either joystick and either Jaguar pad play (the upright cabinet has one control panel; the second joystick is also the
cocktail table's second control).  DIP switches: MAME's defaults (upright, 1 coin 1 credit, bonus 7000, 3 lives).

## State

* **Reference against MAME** (`ref/mame_cmp_galaxian.py`, 2026-11-27, the official MAME 0.286 binary
  `C:\Arbeit\AmigaUniWarS\build\mame\mame.exe` and WolfMAME 0.248: the same results; the attract mode at
  frames 300-6000): the reference machine from power-on has MAME's RAM, video and object RAM at every frame, the 32
  PROM pens are equal, and the reference renderer draws MAME's three times wider bitmap (`Video.render_mame`) with **0
  differing pixels**, stars, shells and sprites included.  The renderer follows the authoritative MAME 0.286 source
  (`galaxian/galaxian_v.cpp`); 0.248 draws the same.  The stars' origin is set when `$7004` rises from the beam
  position of the write (MAME's `vpos * 512 + hpos`); the reference's cycle count needed 3 cycles less than the
  instruction's start to match both binaries (`Galaxian.STAR_SKEW`).  Boot frames (the RAM test writing the video RAM while
  the beam draws: MAME's partial updates) are not compared.
* **The port's schedule against MAME's** (the NMI at the idle hook instead of at line 240): RAM equal at every NMI over
  3,000 frames of the attract mode except NMI 32-122, where the arcade's NMI 31 interrupts an idle pass after its test
  of `$425F` and runs the credit display's path once (`$40AB` and three cells differ for 1.5 s, then equal again).
* **Logic** (`tools/logic_test.py`, 2026-11-27): exact against the reference's port schedule every frame (RAM, video and
  object RAM, the NMI enable, the stars, the sound latch, every changed cell marked): seeds 1, 5, 9, 11, 13 6,000
  frames each (play, waves ended by cheat, two players, other DIP switches, the attract cycle).
* **Picture** (`tools/render_test.py`, 2026-11-27): exact, the side bands black: seeds 1, 5, 9, 386 pictures each
  (every 7th of frames 300-3000).
* **Sprites** (`tools/sprite_test.py`): 162 made-up pictures exact (both side edges at every shift, flips, the line
  buffer's clip at the top, the guard lines, 64 KB crossings, scrolled bands, shells and missiles; 2.9 million pixels).
* **Sound** (`tools/sound_test.py`): the STE player equals the model every frame (seed 1, 3,000 frames).  The model
  itself is an approximation of the analog board (see Sound); not compared against MAME's audio.
* **Hatari** (`tools/hatari.ps1`, DEBUG + AUTOPLAY, 3,000 VBLs, sound on): no crash, no late border event; the stills
  show the attract mode, the swarm, play and shots.
* Open: the cocktail flip (the reference stops on a flipped screen), a full game.

## How it works

MAME set `galaxian` (Namco set 1, `galaxian/galaxian.cpp`, machine config `galaxian`).  One 3.072 MHz Z80, statically
translated to 68000 code (`engine/z80x.py`), checked in lock-step; no sound CPU (discrete analog sound).  The picture is
the turned 224 x 256 picture centred in the 320-pixel screen, drawn by the Galaxian family's renderer
(`src/gxrender.s`, shared with [Scramble](../scramble/README.md) and [Frogger](../frogger/README.md)).

### The board and the reference

`tools/gxboard.py` (the family's video, shared) and `tools/machine.py` follow MAME: a frame is 264 lines of 192 cycles
(60.6 Hz), the NMI at line 240 while `$7001` bit 0 is set.  ROM `$0000-$27FF`, RAM `$4000-$43FF`, video RAM
`$5000-$53FF`, object RAM `$5800-$58FF` (column scrolls and colours, 8 sprites, 8 bullets), inputs `$6000` / `$6800` /
`$7000` (active high), the latches at `$6000-$7007`, the pitch `$7800`.  Tiles 8 x 8 and sprites 16 x 16 at 2 bits a
pixel; each tile column has its own colour and vertical scroll (the swarm's sway and the ship row); the hardware's
bullets (one shell and one missile a line); the 17-bit star generator.  Colours: one 32-byte PROM through resistor
networks (`compute_resistor_weights`, RGB_MAXIMUM 224), 64 star colours, the bullets' white and yellow.

### Translation

`tools/gen.py`: `z80x.FAST`, the flat 64 KB block, inline leaves; `rst $28` jumps through the word table behind it
(discover's `rst_data`, Pac-Man's form).  4,180 instructions, none unsupported.  The inputs are read at `$8100-$8103`
(unmapped on the board); the I/O stores stay plain stores the runtime reads once a frame.  `cpdr` (`$1383`, followed by
`ret nz; ret po`) was added to `engine/z80x.py` (2026-11-27: `x_cpdr`; P/V after `cpir` / `cpdr` read past
flag-neutral conditional returns and jumps).

### Schedule

`src/galaxian.s` (Pooyan's runtime).  The foreground is a task loop (`$200A`; an empty queue runs the idle work `$2067`,
the swarm's rows rewritten from RAM); the port's hook is `$2017` after one idle pass: there the picture is drawn when
due and the NMI delivered with the token `$8000` as its return address.  Six arcade frames to five VBLs.  The stars'
origin starts when the hook sees `$7004` rise (taken as MAME's beam position at line 28 of the attract mode) and steps
back once a delivered frame.

### Picture

`src/gxrender.s` (shared): three display buffers, no clean screen.  Each tile column is a band of 8 picture lines with
a strip: its 32 cells turned, 512 pixels (twice), 4 planes after each other, baked per (background, colour, code) on
first use.  A band is composed into a buffer (a skewed HOG Blitter copy a plane) when its strip or scroll changed
since that buffer showed it; whatever is drawn over the tiles is restored from the strips (stars: their pixel set
back).  Stars: the generator's 256 stars at this frame's origin, drawn on background pixels only (a second black, the
"opaque black", keeps them behind black tile pixels).  Sprites: Pooyan's baked cache and generated code
(`engine/sprite_programs.py`), the row path for the clip at the top (picture lines 0-16) and 64 KB crossings, clipped at
the group-aligned side edges.  Bullets: CPU pixels over everything.

### Colours

Exact (`docs/colours.md`, "exact where it fits"): the PROM's 11 colours, black for the background, a second black for
black tile and sprite pixels, the bullets' white and yellow: 15 of 16.  The 64 star colours take the nearest (Oklab).

### Sound

`tools/sound.py` (the model and its tables) and `src/galsound.s` (the same on the 68000, once an arcade frame).  YM
channel A: the pitch counter's tone (QC, or QD with VOL2; volume with VOL1 / VOL2), or, while the pitch is silent, the
background's lowest enabled 555 raised by the LFO's DAC; B: the fire 555's rising sweep (1.4-5.4 kHz over 16 frames);
C: the hit's noise.  The RC filters, the 555s' waveforms and the band pass are not modelled.

## Speed

| measured | setup | logic | pictures | Musashi |
|---|---|---|---|---|
| 2026-11-27 | Hatari, `hatari.ps1 -Frames 3000` (AUTOPLAY, DEBUG), with sound | 55.8 /s (93%) | 26.8 /s | a frame with its picture in play ~155-184k cycles: the Z80 code ~45k, the stars ~61k, the bands' composition and restore ~35k |

What made it faster: the star loop with tables and an index jump for the colour (86k -> 61k a picture); Blitter
pieces started directly instead of through `blit_go` (24k less).  Open: the stars are the largest cost; the bands
could compose only the columns that hold pixels.

## Tests and tools

```sh
python games/galaxian/tools/logic_test.py 6000 --seed 5   # the translation in lock-step with the reference
python games/galaxian/tools/render_test.py 3000 --start 300 --every 7   # the STE picture against the reference
python games/galaxian/tools/sprite_test.py                # made-up pictures: edges, shifts, top clip, 64 KB, scrolls
python games/galaxian/tools/sound_test.py 3000            # the YM player against the sound model
python games/galaxian/tools/prof.py 1500 --start 1200     # cycles a frame by routine (Musashi)
python games/galaxian/ref/mame_cmp_galaxian.py            # the reference against MAME (port.py mame galaxian)
```

## Lessons

### 2026-11-27: the tile columns scroll

Galaxian sways its swarm and moves the player's ship row with the per-column scroll registers: the family's renderer
needed scrolled bands from the first game on, not only for Scramble and Frogger.

### 2026-11-27: the simulator's trace mode

`Sim.mem.set_trace_mode(False)` (the logic test's speed-up) switches off the I/O callbacks: the Blitter never runs.  A
render harness must keep them.

## Verification

The coverage seeds (waves by cheat, two players, the DIP switches, the attract cycle) are the lock-step and render
evidence above.

A recorded expert game (MARP): `inx_galaxian_1769990_wolf106.zip` (WolfMAME 0.106 raw, 1,240,182 frames, 344
minutes; [docs/marp.md](../../docs/marp.md)), `ref/marp_replay.py` (2026-12-16):

* **The reference follows it to the end**: 1,769,990 points, MARP's listed score (P1's six BCD digits at $40A2 wrap
  once), about 480 waves (the wave counter $421C wraps past 255), the game over in the recording's last frames (271
  minutes in Python, 76 frames a second).  The DIP switches from the first row: the cocktail cabinet (IN0 bit 5), 1
  coin 1 credit, bonus 7000, 3 lives.  Shifts 0, 1 and 2 play the same game a frame apart over 20,000 frames (wave 7,
  4 lives, 26,770 / 26,770 / 26,800 points); shift 1 is the raw format's (Time Pilot's).  The run printed $40A8, the
  high score, which stays at 999,930 after P1's score wraps; P1's score in the run's snapshots reaches 1,769,990
  (snapshot 407, frame 1,237,132), and the script reads $40A2 since.
* **Cut and compare**: 409 snapshots, one per 3,000 frames where the NMI interrupts the task loop with the queue
  empty, each given to `GalaxianPort` and the translated program and run 600 frames in lock-step (the last 47): 244,847
  frames exact (RAM, video and object RAM, NMI enable, stars, the sound latch; every video RAM change marked), all waves of
  the game.  A scan had found 4 video RAM stores without marks in code no seed ran; gen.py marks every store of
  uncovered code since (`discover.uncovered_writes`), and all cuts ran on that build.

Full-game verification follows the [status policy](../../docs/port-status.md); nothing here claims a complete playthrough.
