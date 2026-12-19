# Frogger (Konami, 1981) on the Atari STE

![Frogger on the STE (Hatari)](docs/screenshot.png)

**Status: Incomplete**

Konami's 1981 classic: a frog hops across a busy road and a river of logs and turtles to its homes.

* The game's logic and picture match the arcade in tests: the picture exactly, the logic by the arcade program's own
  time (its main loop is not tied to the frame, so the port counts the original processor's cycles).
* Music and sound effects play from the arcade's own sound program.
* It runs at about 78% of the arcade's speed with about 17 pictures a second (measured 2026-11-27, with sound).
* Still to do: more speed, the cocktail-table screen flip, a check of a complete game.

## Build and run

```sh
python port.py prepare frogger            # verify assets/roms/frogger.zip, unpack to assets/roms/extracted/frogger/
python port.py cover frogger              # coverage: ref/cover.py seeds 1-14, the sound board's 0-2
python port.py build frogger              # -> run/frogger/FROGGER.PRG (--sim: run/frogger_sim)
python port.py test frogger               # logic, render, sprite and sound tests
python port.py mame frogger               # the reference against MAME (MAME=<a MAME 0.286 or WolfMAME 0.248 exe>)
powershell -File games/frogger/tools/hatari.ps1 -Frames 3000   # Hatari: counters, an AVI, stills (DEBUG + AUTOPLAY)
```

Supply `assets/roms/frogger.zip` (MAME's set; `docs/rom_manifest.json` lists the 9 files).  Nothing ROM-derived is in
git.  The renderer and the reference video are Galaxian's (`games/galaxian/`), the sound board Scramble's
(`games/scramble/tools/ksound.py`, `sndgen.py`, `src/ksound.s`), the cycle tables Black Tiger's
(`games/blktiger/tools/z80_cycles.py`).

## Controls

**5/6** coin 1 / 2, **1/2** start, **arrows**, either joystick or a Jaguar pad hop the frog (4 ways).  DIP switches:
MAME's defaults (3 lives, coinage A 1/1, upright).

## State

* **Reference against MAME** (`ref/mame_cmp_frogger.py`, 2026-11-27, the official MAME 0.286 binary and WolfMAME
  0.248, the same results; the attract mode at frames
  300-6000): RAM, video and object RAM equal at every frame, the 32 pens equal, **0 differing pixels** (the swapped
  data lines of the second graphics ROM and the sound ROM decoded as `init_frogger` does, the nibble-swapped scroll and
  sprite y, the colour bits, the river's blue left of raw x 128).
* **The port's schedule against MAME's**: the cycle budget takes the NMI at a block start, not at the instruction the
  beam reaches line 240 in: the attract mode keeps MAME's video RAM and all but one RAM byte for 3,600 frames, then the
  demo's play drifts apart (the timing of the NMI against the foreground differs by up to a block).
* **Logic** (`tools/logic_test.py`, 2026-11-27): exact against the reference's cycle-budget schedule at every frame's
  end (RAM, video and object RAM, the NMI enable, the budget itself, the sound commands, every video cell marked):
  seeds 1 3,000 frames, 5, 7, 9, 12 6,000 each (lives and time by cheat, levels ended, two players, the attract cycle).
* **Picture** (`games/galaxian/tools/render_test.py --game frogger`, 2026-11-27): exact, seed 1, 130 pictures.
* **Sprites** (`games/galaxian/tools/sprite_test.py --game frogger`): 162 made-up pictures exact.
* **Sound** (`games/scramble/tools/sound_test.py --game frogger`): the translated driver, the AY's and the YM's
  registers equal the model every frame (3,000 frames).  Not compared with MAME's audio.
* **Hatari** (`tools/hatari.ps1`, DEBUG + AUTOPLAY, 3,000 VBLs, sound on): no crash, no late border event; the stills
  show the river, the road and the frog.
* Open: speed, the cocktail flip, a full game; the sound against MAME's audio.

## How it works

MAME set `frogger` (Konami, machine config `frogger`: `konami_base` + `konami_sound_1x_ay8910`, the map `frogger_map`,
`init_frogger`).  The main 3.072 MHz Z80 translated with the Z80 cycle budget and checked in lock-step; the sound
board's Z80 translated, its AY-3-8910 on the YM2149.  The picture: the Galaxian family's renderer.

### The board and the reference

`tools/machine.py`: ROM `$0000-$2FFF`, RAM `$8000-$87FF`, the watchdog `$8800`, video RAM `$A800`, object RAM `$B000`,
the latches at `$B808-$B81C`, the PPIs at `$C000-$FFFF` (address bit 13 PPI 0: IN0-IN2; bit 12 PPI 1: the sound latch
and control, IN3; the register in bits 1-2).  The sound board: `ksound.py` with one AY (ports bit 6 data, bit 7
address), the first ROM's D0 / D1 swapped, the timer's bits 3 and 5 swapped; the driver waits on bit 3: twice
Scramble's tick rate; a command `$FF` restarts the driver (`rst $00`).

### Schedule: the Z80 cycle budget

Frogger's game runs in its foreground: its logic, then a counted delay (`ld hl,($83C7)`, 256 passes), and again, while
the NMI moves the lanes each frame; how many foreground passes fall in a frame is the game's timing.  So the frame
ends by the Z80's time (`tools/gen.py`, after Black Tiger's `cycle_budget.py` from F030Arcade): each translated block
charges its original cycles (MAME's tables) to `z80_cyc` at its start, taken jr cc / djnz / call cc / ret cc and
ldir / lddr their extra; a negative budget at a block start calls `cyc_poll` (`src/frogger.s`): the picture when due,
the host's pacing, the sound board's frame, the NMI with a token as its return address (its ret comes back to
`cyc_poll`).  Leaves are not inlined (every block start keeps its charge); `budget.json` gives the reference
(`machine.FroggerPort`) the same starts and costs.  The counted delay `$036B-$036E` is a native: charged at once when
it fits in the frame, else its whole passes skipped with one division and the pass that ends the frame polled.

### Picture and colours

The Galaxian family's renderer with Frogger's switches (`GX_FROG`): the river bands (raw x below 128) baked on blue.
Colours exact: 13 PROM colours, the river's blue, black (15 of 16; no stars, so no second black).

## Speed

| measured | setup | logic | pictures | Musashi |
|---|---|---|---|---|
| 2026-11-27 | Hatari, `hatari.ps1 -Frames 3000` (AUTOPLAY, DEBUG), with sound | 46.8 /s (78%) | 17.0 /s | the logic ~105-138k cycles a frame (the foreground runs its passes in a frame's 50,688 Z80 cycles; the budget's charges), the bands' composition ~31k a picture |

What made it faster: the delay's native (276k -> 124k cycles a frame of logic).  Open: the logic's other foreground
loops, the per-block charges (leaves not inlined), the lanes' band composition.

## Tests and tools

```sh
python games/frogger/tools/logic_test.py 6000 --seed 7
python games/galaxian/tools/render_test.py 3000 --game frogger --seed 7 --start 300 --every 7
python games/galaxian/tools/sprite_test.py --game frogger
python games/scramble/tools/sound_test.py 3000 --game frogger
PROF_Z=1 python games/galaxian/tools/prof.py 1200 --start 1100 --game frogger
python games/frogger/ref/mame_cmp_frogger.py
```

## Lessons

### 2026-11-27: a foreground not tied to the frame

The Galaxian and Scramble schedule (the NMI at an idle hook) needs a foreground that waits for the frame; Frogger's
counts its delays, so the port counts the Z80's cycles instead.  A reference with the same charges at the same block
starts keeps the lock-step test exact; engine/z80.py steps a block move a pass at a time, so the reference charges it
once on arrival.

## Verification

The coverage seeds are the lock-step and render evidence above.

A recorded expert game (MARP): `pat_frogger_1033790_wolf108.zip` (MAME 0.108 XINP, 1,187,293 frames, 330 minutes;
[docs/marp.md](../../docs/marp.md)), `ref/marp_replay.py` (2026-12-16):

* **The reference follows it to the end**: 1,033,790 points, MARP's listed score (P1's four BCD digits at $83ED in
  tens of points wrap ten times at 100,000), the level counter $83B7 past 255, the game over at the recording's end
  (273 minutes in Python, 72 frames a second).  The DIP switches from the first row: 5 lives, 1 coin 1 credit,
  upright.  Shifts 0, 1 and 2 are the same over 20,000 frames (level 6, 5 lives, 23,060 points); 1 is kept.
* **Cut and compare**: 395 snapshots, one per 3,000 frames where the NMI interrupts the main loop's counted delay
  ($036B-$036F), each given to `FroggerPort` and the translated program and run 600 frames in lock-step: 237,000
  frames exact (RAM, video and object RAM, the NMI enable, the cycle budget, the sound commands; every video RAM change
  marked), all levels of the game.  The sim's sound board is off in the cuts (the reference has no sound CPU).
* **What it found**: the 2x2 block writer at $0A05-$0A15 (tiles $6C-$6F, e.g. at $A9E4 and $AB64) had no tile marks,
  as no coverage run reached it (gen.py `STATIC_WRITES`); six of the sound driver's command handlers were untranslated
  (the table at $01A7, 25 entries, reached by `ld hl,$01A7 / call $019D`; the sound board left its translation at
  $06EB when it ran in the cuts; `games/scramble/tools/ksound.py` now takes the table).  A scan then found 6 more video RAM stores without
  marks in code no seed ran; gen.py marks every store of uncovered code since (`discover.uncovered_writes`), and all
  cuts ran on that build.

Full-game verification follows the [status policy](../../docs/port-status.md); nothing here claims a complete
playthrough.
