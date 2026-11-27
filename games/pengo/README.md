# Pengo (Sega, 1982) on the Atari STE

![Pengo on the STE (Hatari)](docs/screenshot.png)

**Status: Verification pending**

Sega's ice-block maze game, in its unencrypted world version.  The picture matches the arcade pixel for pixel in tests
(14 of its 288 lines do not fit the STE's screen: nine that only the attract mode's landscape sky uses, four of the
bottom wall's stripes and one line of the copyright sign), and the game's logic matches the arcade exactly in tests,
including its timing: Pengo's play is paced by the arcade processor's own speed, and the port counts that time.  The
sound is imitated by the STE's own sound chip and has not been compared by ear.  On a plain 4 MB STE it runs at about
84% of the arcade's speed with about 27 pictures a second (measured 2026-11-27 in Hatari).  Still to do: the controls
tried by hand, a natural playthrough of the 16 rounds, and more speed.

## Build and run

```sh
python port.py prepare pengo              # verify assets/roms/pengo.zip, unpack (see below)
python port.py cover pengo                # coverage, seeds 1-14 (build/pengo/cover<seed>.pkl; ~8 min each)
python port.py build pengo                # -> run/pengo/PENGO.PRG (--sim: run/pengo_sim/PENGO.PRG)
python port.py test pengo                 # logic, render, sprite and sound tests (see "Tests and tools")
python port.py run pengo                  # Hatari (tools/hatari.sh)
python port.py mame pengo                 # the reference against MAME (WolfMAME 0.248, below)
python games/pengo/tools/machine.py 1500 out.png      # the reference boots and saves a picture
powershell -File games/pengo/tools/hatari.ps1 -Frames 3000 -NoAvi -Sound 44100 -Extra -DAUTOPLAY=1   # a speed run
```

`tools/prepare.py` verifies the 14 files of MAME's set `pengo` (the parent of the merged `pengo.zip`) against
`docs/rom_manifest.json` and writes them to `assets/roms/extracted/pengo/` and `build/pengo/mame_roms/pengo/`.  The
coverage pickles are needed by the translation and the sprite code.  Paths are relative to this folder.

## Controls

Arrows or joystick move, **Space** / **Control** / **Alternate** / **Z** or the joystick's fire push, **5** / **6**
coin, **1** / **2** start, **Esc** quits.  Jaguar pad / PowerPad (`engine/rt/jagpad.s`): either pad's D-pad moves
Pengo (the players take turns), **A** / **B** / **C** push, **Option** coin, **Pause** start, keypad **1** / **2**
start, **5** / **6** coin, **\*** + **#** quit.  A coin key gives the program a pulse of two arcade frames however long
it is held (MAME's `PORT_IMPULSE(2)`: the program rejects a coin held longer than nine frames).

## State

* **Reference against MAME** (`ref/mame_cmp_pengo.py`, 2026-11-27; WolfMAME 0.248's `pengo2u`, the same ROMs as
  0.286's `pengo`): the reference renderer draws MAME's memory with 0 differing pixels at all 12 frames (300-14000,
  among them the attract mode's landscape at 1800, 2200 and 7200 with all three banks switched), all 512 pens exactly
  MAME's.  The reference machine from power on keeps MAME's RAM through frame 14000 (only dead stack bytes and, now
  and then, one pass of the free-running loop apart, which catches up), its own pictures equal MAME's but at frame
  4000 (39 pixels, a sprite one step ahead).
* **Logic**: `tools/logic_test.py` compares at every arcade frame's end against `PengoPort`, the reference with the
  translation's schedule: the RAM `$8000-$8FFF` (dead stack bytes left out: below SP, the return addresses of inlined
  calls and merged pushes, the F byte of `push af`, the handler's frame while it runs), the WSG registers, the sprite
  coordinates, the latch bits, IFF1 and the cycle budget itself; every changed video RAM cell marked.  2026-11-27:
  seed 1 6000 frames, seed 5 (infinite lives, rounds) 8000, seed 7 (two players) 6000, seed 10 (the service mode)
  6000 frames, seed 13 (round 6 on, the rack test in turns) 6000 frames pass.
* **Picture** (2026-11-27): `render_test.py` seed 2 (play) frames 300-4000 every 7th: 529 pictures equal; seed 12
  (the attract cycle) frames 1400-2600 every 5th: 240 equal, 157 of them in the banked landscape; side bands black,
  the palette bank of every picture right.
* **Sprites**: `sprite_test.py`: 180 made-up pictures exact (both edges at every pixel, flips, codes with holes, all
  five transparency patterns, among them the colours whose pen 0 is opaque, all eight bank combinations, 64 KB
  crossings, the bands, the wrapped copy, moving sequences in all three buffers).
* **Sound**: `sound_test.py`: the YM's registers equal `tools/sound.py`'s image of the WSG every frame of a game and
  for 2000 random register sets.
* **Hatari** (`tools/hatari.ps1`, 2026-11-27): AUTOPLAY runs of 1200 and 3000 VBLs, no crash; stills of the attract
  mode and the play match the reference.
* Open: the sound against MAME's audio and by ear; the controls by hand; a natural playthrough (the coverage reaches
  rounds 1-16 and the intermissions through the rack test switch and MAME's cheats, not by play).
* Not done: the flip screen (cocktail; the port is upright: the upright game never sets it, seed 11 shows the cocktail
  game does), the speed of a plain STE in play.  No PPO profile (`engine/ppo_profiles.py`: deferred).

## How it works

MAME set `pengo` ("Pengo (World, not encrypted, rev A)", machine `pengou` in `pacman/pengo.cpp`, video
`pacman/pacman_v.cpp`): Pac-Man's board with a 32 KB program, twice the graphics, banks and the Namco WSG.  The one
Z80 is statically translated to 68000 code that keeps the Z80's time (a cycle budget), so the frame interrupt comes
mid-task as on the board.  The picture, the colours and the sound are [Pac-Man](../pacman/README.md)'s code with
Pengo's board: `games/pacman/src/render.s` (parameters), `games/pacman/src/wsg.s`, `games/pacman/tools/assets.py`
and `sound.py`.

### The board and the reference

`tools/machine.py` (`Pengo`), from MAME's `pengo.cpp` and `pacman_v.cpp`:

* Z80 at 3.072 MHz, 192 cycles a line, 264 lines, 50688 cycles a frame (60.606 Hz), IM 1: the IRQ (rst `$38`) is a
  level raised at the vertical blank (line 224) while latch bit 0 is set, cleared by the handler's write of 0.
* ROM `0000-7FFF`; video RAM `8000`, colour RAM `8400`, RAM `8800-8FEF`, sprite RAM `8FF0` (code / flips, colour);
  writes `9000-901F` the WSG, `9020-902F` the sprite coordinates, `9040-9047` the latch (0 IRQ enable, 1 sound enable,
  2 palette bank, 3 flip screen, 4-5 coin counters, 6 colour lookup bank, 7 tile / sprite bank), `9070` watchdog;
  reads `9000` DSW1, `9040` DSW0, `9080` IN1, `90C0` IN0 (each over 64 bytes).
* The Z80's cycles are MAME's (`games/blktiger/tools/z80_cycles.py`, the tables of MAME's z80.cpp): `engine/z80.py`
  charges the `(ix+d)` instructions 4 cycles more than MAME, and Pengo's free-running play drifted against MAME from
  frame 800 on until the reference took the tables' counts.  The first frame ends at the first vertical blank (MAME
  starts at line 0).
* Renderer: 36 x 28 tiles with the Namco mapping, 8 sprites of 16 x 16 drawn 7 down to 0 at the same offset (Pengo
  has no `xoffsethack`), clipped to raw x 16-271 and also drawn at x - 256; the banks: tile code + 256 and sprite code
  + 64 (latch bit 7), colour + 32 (bit 6: the lookup PROM's second 128 entries), palette + 16 (bit 2).  A sprite pen
  is transparent where its lookup entry is 0.  Colours: MAME's resistor weights (Pac-Man's network).

**Against MAME** (`ref/mame_cmp_pengo.py [frames]`): `engine/mame_frames.lua` dumps `$8000-$8FFF`, the pens and the
screen at each frame and logs the writes to `$9020-$902F` and `$9040-$9047` (write only).

**Coverage** (`ref/cover.py <seed> [frames]`, 30000 frames each, on the MAME-timed reference): random 4-way play with
the push button, MAME's cheats (infinite lives `$8814`, the invincibility patch at ROM `$4C2B`, the game time
`$8C5B`), the rack test switch held in turns (a round is cleared as it starts, the intermission follows every even
round), the round `$8812` poked to 6 and 12, two players, the other DIP switches, the service mode, the cocktail table,
the attract cycle.  2026-11-27: 6807 pcs.  What it found:

* Pengo's play loops are paced by delay loops (`ld b,$00 / djnz $`), not by the frame interrupt, which lands anywhere:
  the reason for the cycle budget.
* The IRQ handler restarts the foreground with SP set anew and `reti` to `$0490` (a credit), `$1003` and `$01C7` (the
  service mode).
* A routine built in RAM: `$8C24` holds `CB op / ret`, the op (bit / set / res n,(hl)) written at `$30DF`; the
  program jumps there.
* Checksums stored into the ROM (`$7FF0-$7FFF`: the boot at `$051F`, the ROM test): the board ignores them.
* The service mode's RAM test keeps its return address in IY (`ex (sp),iy`) and runs with interrupts off for long
  stretches.

### Translation

`tools/gen.py` (`engine/z80x.py` FAST, signed 64 KB block, `translate.compile_code`, inline leaves of 16
instructions without conditional rets): 7498 instructions, 2727 blocks, nothing unsupported, nothing missing.

* **The cycle budget** (Black Tiger's method, `games/blktiger/tools/cycle_budget.py`): every block of straight code
  charges its MAME cycles before it runs, `subi.l #n<<16,d4` on the upper word of d4 (IX is its low word; no translated
  code writes d4 as a long), and calls `cyc_poll` when the word went negative.  The budget is `cyc_base` + that word
  (`cyc_poll` moves what does not fit, the word kept within -16384..32767).  Taken `jr cc` / `djnz` / `call cc` /
  `ret cc` charge their extra cycles, `ldir` 21 * BC - 5 and `cpir` 21 * n - 5 through `cyc_long`.  The block starts
  and costs go to `budget.json`, which `machine.PengoPort` charges the same way.
* Faster than the Z80, the same budget: `djnz $` charges its 13 * B - 5 at once; the frame waits (`ld a,(nn) / and a
  / jr nz` on itself: `$28D4`, `$28DE`, `$09CB`, found by `waits()`) jump to where the loop's next charge would go
  negative (`cyc_wait`: c % 29 - 29).
* `$8C24` is a native (`Z8C24`) doing the op it finds and the `ret`, charged as its 3 bytes; the ROM stores are left
  out; `ei` calls `cyc_ei`; the stores to the video and colour RAM mark their cell (Pac-Man's writer marks).

### Schedule

`src/pengo.s` and `machine.PengoPort`: when the budget goes negative at a block start, an arcade frame ends there
(`pm_frame`: the picture when due, the wait for the STE's frame, the WSG on the YM, the inputs) and gets the next
frame's 50688 cycles; the IRQ is pending from a frame end with latch bit 0 set and is taken (13 cycles) at the first
poll where IFF1 allows: the handler runs as a subroutine of `cyc_poll` (a token on the Z80 stack returns into it).
Under `di` frames go on passing with the IRQ pending; `ei` then makes the next block poll.  The handler's restarts
reset the 68000 stack (hooks at `$0490`, `$1003`, `$01C7`).  Six arcade frames to five VBLs, at most three pending and
three pictures skipped in a row while the game is behind.

### Picture

Pac-Man's renderer (`games/pacman/src/render.s`, see [its README](../pacman/README.md#picture)) with Pengo's board: the
RAM addresses, no `xoffsethack`, a 32768-key sprite cache (7-bit codes, 6-bit colours), 179 shapes with generated
code (`engine/sprite_programs.py`, 2295 routines, a 217 KB stream; [sprite-preparation.md](../../docs/sprite-preparation.md)),
the banks (a tile or colour bank change draws every cell again, as MAME marks the tilemap dirty), the palette per
buffer (set as the VBL shows it), opaque pen 0 (`PM_PEN0`).  The lines: shown 0-6 (the scores), 16-273 (the egg row,
the ice field and its walls: buffer line = arcade line, MAME clips the sprites to 16-271), 278-286 (the bottom wall's
last two lines, the round and copyright row); left out 7-15 (only the landscape's sky: 1596 of 12855 sampled
pictures), 274-277 (four of the bottom wall's eight stripes: they stay alternating) and 287.

### Colours

Explicit colour indices ([colours.md](../../docs/colours.md)): the STE pixel is the lookup PROM's 4-bit entry, the
STE palette the palette PROM's bank (`pm_pal`: two rows of 16).  Entry 0 is black in both banks: the side bands stay
black.  Five transparency patterns: none, {0}, {0, 1}, {0, 2}, {0, 3}.

### Sound

Pac-Man's model and player (`games/pacman/tools/sound.py`, `src/wsg.s`) with Pengo's waveform PROM `pr1635.ic51`
(strongest harmonics 2, 1, 1, 4, 2, 1, 2, 1): each WSG voice a square wave on its YM channel, once an arcade frame.

## Speed

| measured | setup | logic | pictures | Musashi |
|---|---|---|---|---|
| 2026-11-27 | Hatari, `hatari.ps1 -Frames 3000 -NoAvi -Sound 44100 -Extra -DAUTOPLAY=1`: 3001 VBLs, 3060 arcade frames, 1633 pictures | 51.0 /s (84%) | 27.2 /s | logic 38k cycles a frame in the attract mode, 107k in play (seed 2); a picture 22-51k CPU + 4-7k Blitter |

The Z80 never idles in play, so the logic needs about 107k of the 133k cycles an arcade frame has at 8 MHz.  What
made it this fast: the budget in d4's upper word (182k -> 107k a frame in play with the frame waits; a long in memory
cost 28-36 cycles a block), the frame waits skipped, `djnz $` at once, inline leaves.  Next candidates: natives for
the object loop (`$2D8F`, the jump table dispatch, and `$4C1C` / `$4C83` / `$491F`), fewer polls (only at loop heads),
a Mega STE run.  Techniques other ports use: [speed.md](../../docs/speed.md#techniques-that-look-applicable-elsewhere-2026-11-07).

## Tests and tools

```sh
python games/pengo/tools/logic_test.py 6000 --seed <n>           # lock-step: Musashi against PengoPort
python games/pengo/tools/render_test.py 3000 --seed <n> --every 3   # the picture against the reference
python games/pengo/tools/sprite_test.py                          # edges, holes, patterns, banks, bands, 64 KB
python games/pengo/tools/sound_test.py 3000                      # snd_update against tools/sound.py
python games/pengo/ref/mame_cmp_pengo.py [frames]                # the reference against MAME's picture and RAM
powershell -File games/pengo/tools/hatari.ps1 [-NoAvi]           # a hidden Hatari run (AVI ~1.8 MB a VBL)
```

`port.py test pengo` runs prepare, the simulator build, `logic_test.py` (3000 frames, 8000 of seed 5, 4000 of seed
7), `render_test.py` (seed 2 from frame 300, seed 12 from 1400: the banked landscape), `sprite_test.py` and
`sound_test.py 3000`.

## Lessons

### 2026-11-27: a free-running game needs the Z80's time

Pac-Man's schedule (the IRQ at the idle loop) would have run Pengo's play faster than the arcade: its loops are timed
by the CPU, the IRQ lands anywhere.  The cycle budget makes the port's frame ends and IRQs those of a reference that
charges the same blocks (`PengoPort`), checked to the cycle every frame.  Three bugs the budget compare found at once:
an inlined leaf's `ret` block not charged, a `bne.s *+8` over a `move.l #$10000` that vasm shortens, a deep negative
budget clamped to -32768 that the next block wrapped to positive.  The service mode needed frames to go on passing
under `di` (the IRQ pending) or the port ran without pictures or pacing.

### 2026-11-27: engine/z80.py's (ix+d) cycles

`engine/z80.py` charges `ld a,(ix+d)` and its kin 23 cycles, MAME 19; harmless for ports synchronised by their idle
loop, a drift of the free-running loops for Pengo.  The port's reference counts with MAME's tables instead of changing
the shared core.

## Verification

The coverage seeds (random play to the game over, rounds 1-16 and the intermissions by the rack test switch and MAME's
cheats, two players, the DIP switches, the service mode, the cocktail table) and the lock-step, render and sprite
tests above; AUTOPLAY runs in Hatari.  Wanted for **Complete**: a natural playthrough in Hatari (no cheats or RAM
pokes) of the 16 rounds, with the build identity, the input recording and a fresh replay kept, and full speed.

Full-game verification follows the [status policy](../../docs/port-status.md); nothing here claims a complete playthrough.
