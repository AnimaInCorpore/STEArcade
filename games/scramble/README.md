# Scramble (Konami, 1981) on the Atari STE

![Scramble on the STE (Hatari)](docs/screenshot.png)

**Status: Work in progress**

Konami's 1981 side-scroller: a jet flies over mountains, through caves and a city to the enemy base, bombing fuel
tanks to keep its fuel up.

* The game's logic and picture match the arcade exactly in tests (the arcade's own 11 colours, the blinking stars, the
  scrolling landscape).
* Music and sound effects play from the arcade's own sound program (its two sound chips mixed onto the STE's one).
* It runs at about 71% of the arcade's speed with about 21 pictures a second (measured 2026-11-27, with sound): the
  scrolling landscape is redrawn every frame.
* Still to do: more speed, the cocktail-table screen flip, a check of a complete game.

## Build and run

```sh
python port.py prepare scramble           # verify assets/roms/scramble.zip, unpack to assets/roms/extracted/scramble/
python port.py cover scramble             # coverage: ref/cover.py seeds 1-16, ref/cover_sound.py scramble 0-3
python port.py build scramble             # -> run/scramble/SCRAMBLE.PRG (--sim: run/scramble_sim)
python port.py test scramble              # logic, render, sprite and sound tests
python port.py mame scramble              # the reference against MAME (MAME=...wolfmame-0248/mame.exe)
powershell -File games/scramble/tools/hatari.ps1 -Frames 3000   # Hatari: counters, an AVI, stills (DEBUG + AUTOPLAY)
```

Supply `assets/roms/scramble.zip` (MAME's set; `docs/rom_manifest.json` lists the 14 files).  Nothing ROM-derived is
in git.  The renderer, the reference video and the MAME comparison are Galaxian's (`games/galaxian/`); the sound board
(`tools/ksound.py`, `tools/sndgen.py`, `src/ksound.s`, `ref/cover_sound.py`, `tools/sound_test.py`) is shared with
[Frogger](../frogger/README.md).

## Controls

**5/6** coin 1 / 2, **1/2** start, **arrows** fly, **Space / Z** laser, **Control / X** bomb, a joystick's fire both;
Jaguar pads: A laser, B bomb, C both.  Either joystick plays (the upright cabinet's one control panel).  DIP switches:
MAME's defaults (3 lives, coinage A 1/1, upright).

## State

* **Reference against MAME** (`ref/mame_cmp_scramble.py`, 2026-11-27, WolfMAME 0.248, the attract mode at frames
  300-6000): **0 differing pixels** at every frame (stars, shells, sprites, the landscape), the 32 pens equal.  The RAM
  equals MAME's but for the protection: the authoritative 0.286 source models the protection PAL (`theend_protection`:
  nibble operations, IN2 bits 5 and 7 from the result's bit 7) where WolfMAME 0.248 has another model, so the copy of
  IN2 (`$4012`) and the per-object flags `$4260-$4274` (written 0 then 1 by `$1F6D`: transients the dump catches) differ
  at some frames.  The 0.286 source is the reference (`AGENTS.md`).  The stars' blink: MAME's periodic 555 timer also
  fires at time 0 (one state more than counting periods).
* **The port's schedule against MAME's** (6,000 NMIs of the attract mode): equal but for those transient flags and one
  16-cell landscape column three frames apart.
* **Logic** (`tools/logic_test.py`, 2026-11-27): exact against the reference's port schedule every frame (RAM, video and
  object RAM, the latches, the protection's state, the sound commands, every video cell marked): seeds 1, 5, 8, 9, 12
  6,000 frames each (play, the cave and the base by cheat, two players, the attract cycle).
* **Picture** (`games/galaxian/tools/render_test.py --game scramble`, 2026-11-27): exact, the side bands black: seed 1
  130 pictures, seed 5 386 (the cave).
* **Sprites** (`games/galaxian/tools/sprite_test.py --game scramble`): 162 made-up pictures exact.
* **Sound** (`tools/sound_test.py`, 2026-11-27): the translated driver, the AY registers and the YM's equal the model
  (`ksound.STEBoard`) every frame, 3,000 frames (307 commands).  The model against MAME's timing (`MameBoard`) and the
  audio against MAME's are not compared yet.
* **Hatari** (`tools/hatari.ps1`, DEBUG + AUTOPLAY, 3,000 VBLs, sound on): no crash, no late border event; the stills
  show the attract mode and the play over the landscape.
* Open: speed, the cocktail flip, a full game; the sound against MAME's audio.

## How it works

MAME set `scramble` (Konami, machine config `scramble`: `scramble_base`, the map `theend_map`).  The main 3.072 MHz Z80
translated (`engine/z80x.py`) and checked in lock-step; the sound board's 1.789772 MHz Z80 translated too, its two
AY-3-8910 on the YM2149.  The picture: the Galaxian family's renderer (`games/galaxian/src/gxrender.s`).

### The board and the reference

`tools/machine.py`: ROM `$0000-$3FFF`, RAM `$4000-$47FF`, video RAM `$4800`, object RAM `$5000`, the latches at
`$6801-$6807` (NMI, coin counter, blue background, stars, flips), the two 8255 PPIs at `$8000-$FFFF` (address bit 8
PPI 0: IN0-IN2; bit 9 PPI 1: the sound latch, the sound control, the protection on port C).  The video:
`games/galaxian/tools/gxboard.py` (the blue background, the stars without scrolling but blinking with a 555, 2-pixel
yellow shells).  Konami kept Galaxian's task loop: the idle hook is `$01CE`.  `ld a,r` (random numbers, `$2296`,
`$25FF`, `$26A3`) reads a 16-bit shift register in the port and its reference (Time Pilot's: the refresh register
counts the arcade's instructions).

### Translation

`tools/gen.py`: 4,204 instructions.  The PPIs are plain loads and stores; after each store to them `sc_ppi_<reg>`
(`src/scramble.s`) runs the PPI's write: the sound command on port B bit 3's falling edge, the protection's nibbles
(`machine.Scramble.protection_w`), the control words; it keeps the read-back bytes (`$8202`, `$9212`, IN2's protection
bits) current.  The boot's clearing of the video RAM's mirror also writes the base.

### Sound

`tools/ksound.py` (the board: `MameBoard`, the STE's `TickBoard` / `STEBoard`, the YM mix-down), `tools/sndgen.py`
(the driver translated: `out (n),a` / `in a,(n)` to the AY register files), `src/ksound.s` (Pooyan's player): each
arcade frame the commands through the driver's IRQ handler, then 5.768 ticks of its loop from `$02C7` (after the timer
waits) to `$02B2`; the three loudest of the six AY channels on the YM.  The RC filters are not modelled.

## Speed

| measured | setup | logic | pictures | Musashi |
|---|---|---|---|---|
| 2026-11-27 | Hatari, `hatari.ps1 -Frames 3000` (AUTOPLAY, DEBUG), with sound | 42.8 /s (71%) | 21.1 /s | a frame with its picture ~135-160k cycles: the bands' composition ~35k (every band scrolls each frame), the Z80 code ~29k, the stars ~18k |

Open: the landscape scrolls every band each frame, so the band composition is the largest cost; candidates are
composing only the columns that hold pixels, or the STE's hardware scroll for the playfield.

## Tests and tools

```sh
python games/scramble/tools/logic_test.py 6000 --seed 5
python games/galaxian/tools/render_test.py 3000 --game scramble --seed 5 --start 300 --every 7
python games/galaxian/tools/sprite_test.py --game scramble
python games/scramble/tools/sound_test.py 3000
python games/galaxian/tools/prof.py 1500 --start 1200 --game scramble
python games/scramble/ref/mame_cmp_scramble.py
```

## Lessons

### 2026-11-27: the protection differs between MAME versions

WolfMAME 0.248 models the protection PAL with a table of nibble sequences, the 0.286 source with operations; the game
runs on with either, but RAM comparisons against the binary show the difference.  Check a game's protection model in
the authoritative source before calling a RAM difference a bug.

### 2026-11-27: random commands crash the sound driver

The driver jumps into data on commands it never gets: the random sound coverage uses the game's own commands only.

## Verification

The coverage seeds are the lock-step and render evidence above.  No recorded play yet.  Full-game verification
follows the [status policy](../../docs/port-status.md); nothing here claims a complete playthrough.
