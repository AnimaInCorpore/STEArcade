# Moon Patrol (Irem, 1982) on the Atari STE

![Moon Patrol on the STE (Hatari)](docs/screenshot.png)

**Status: Verification pending**

* Irem's moon-buggy classic: jump the craters and shoot the rocks and the attackers from above.
* The whole arcade picture with its parallax mountains, hills and city, the music, the effects and the voices work;
  the game's logic and its pictures match the arcade exactly in tests, except that a few rare frames with more than 16
  colours show one or two shades slightly off.
* Runs at about 95% of the arcade's speed, 27 pictures a second (measured 2026-11-01).  A new scene, such as the move
  from the hills to the city, makes a short hitch of about half a second.
* A complete playthrough and the cocktail cabinet's flipped screen have not been checked yet.
* Runs on a plain 4 MB STE (it needs only about 1.1 MB).

## Build and run

```sh
python port.py prepare mpatrol            # verify assets/roms/mpatrol.zip, unpack to assets/roms/extracted/mpatrol/
python port.py cover mpatrol              # the nine coverage seeds, 20,000 frames each (~2 min each, in parallel)
python port.py build mpatrol              # -> run/mpatrol/MPATROL.PRG (--sim: run/mpatrol_sim for the tests)
python port.py test mpatrol               # logic, render, sprite and sound tests (see "Tests and tools")
python port.py run mpatrol                # Hatari (tools/hatari.sh)
python port.py mame mpatrol               # the reference against MAME
python games/mpatrol/tools/prepare.py     # the same steps by the port's own scripts
for s in $(seq 1 9); do python games/mpatrol/ref/cover.py $s 20000; done
python games/mpatrol/tools/build.py [--sim]
python games/mpatrol/tools/machine.py 300 2400     # run the reference board, pictures to build/mpatrol/ref<frame>.png
python games/mpatrol/tools/shots.py 250 1000       # Hatari screenshots at those VBLs (no window: engine/mamewin.py)
```

`docs/rom_manifest.json` lists the 17 files of the parent set (MAME's names, sizes, CRCs, SHA-1s).  Paths are relative
to this folder; `engine/`, `tools/`, `port.py` and `docs/` at the top are the repository's.

**MAME.**  The authoritative MAME for this port is the 0.286 source in
`F030Arcade/third_party/jsm68kdisassembler/third_party/mame` (the reference follows its `src/mame/irem/m52.cpp`).  Its
`m68k.exe` has no M52 driver; `mpatrol.exe` next to it is the same source built with only that driver, in its own
build folder (MSYS2 UCRT64, from that folder):

```sh
mingw32-make MINGW64=/c/msys64/ucrt64 ARCHITECTURE=_x64 TOOLCHAIN=/c/msys64/ucrt64/bin/ \
  BUILDDIR=build_mpatrol SUBTARGET=mpatrol SOURCES=src/mame/irem/m52.cpp REGENIE=1 NOWERROR=1 -j32
MAME=<mpatrol.exe> python games/mpatrol/ref/mame_cmp_mpatrol.py [frame ...] [--play] [--keep <absolute dir>]
```

(`OS=Windows_NT MSYSTEM=UCRT64`, `/c/msys64/ucrt64/bin` and `/c/msys64/usr/bin` first in PATH,
`CXXFLAGS=-D__USE_W32_SOCKETS`, as its `build_m68k_all.sh`.)  `--keep` needs an absolute path: MAME runs inside that
folder.

## Controls

From `src/mpatrol.s` (`key_table`): **left / right arrows** slow down / speed up, **up**, **Alt** or **X** jumps,
**Space / Ctrl / Z** fires, **1/2** start, **5/6** coin 1 / 2, **Esc** quits.  Joystick port 1 player 1, port 0 player
2 (up jumps, fire fires).  Jaguar pad / PowerPad (`engine/rt/jagpad.s`): pad A player 1, pad B player 2, **A** fires,
**B** jumps, **Option** coin, **Pause** start, keypad **1/2** start, **5/6** coin, **\*** + **#** quit.

## State

* **Reference == MAME 0.286** (`ref/mame_cmp_mpatrol.py`, 2026-10-29): all 780 pens equal; at frames 60, 300, 600,
  900, 1200, 1500, 1800, 2100, 2400, 2700, 3000 and 3600 of the attract mode 0 differing pixels (the reference drawing
  MAME's memory and registers, and drawing its own), and the reference machine from power-on equal to MAME in the text
  RAM and RAM (4 KB), the sprite RAM, the six video registers and the sound commands.  With input (`--play`, the same
  inputs and DIP switches read by MAME through `engine/mame_frames.lua`'s INPUTS read taps and by the reference):
  coin, start, invulnerable random driving: all equal at frames 420-8400, the city background (control $03) from
  frame 5488 on included.
* **Logic**: exact.  `tools/logic_test.py` runs the translation (Musashi) in lock-step with `MoonPatrolPort` through the
  coverage seeds' inputs, cheats and DIP switches: the text RAM, the RAM, the sprite RAM, the six video registers, the
  flip latch and the sound commands equal every frame, 20,000 frames of each of the nine seeds.
* **Picture**: `tools/render_test.py` exact (the STE picture against the reference in the shown colours, frame by
  frame, the buffers rotating as the VBL shows them) but in the frames with more than 16 colours on the playfield
  (counted apart; seed 5: 4 of 800 sampled frames).  Every Blitter pass HOG, at most 64 bus accesses
  (`BLIT_STATS=256`: the longest 248 bus cycles, no shared-bus pass).
* **Sprites**: `tools/sprite_test.py`: 520 made-up pictures exact (every sprite x 0-255: both side edges at all 16
  shifts, inside, clipped, culled; flips, transparent holes, overlap order, the guard lines, each buffer's lines
  crossing 64 KB, 240 consecutive pictures of moving sprites over scrolling backgrounds and ground; the side bands
  checked clean).
* **Sound**: the STE player equals its model every frame (`tools/sound_test.py`); the model is checked against MAME's
  source only, not against a MAME run (no M52 MAME binary on the Mac).
* **Hatari** (`tools/shots.py`): the attract mode as the arcade's; `bench.sh` with sound (below).
* Open: frames with 17 or 18 playfield colours borrow the nearest colour's slot (two palettes, a split at picture line
  186 or 196, would make them exact: measured, not done).
* Open: a new scene (the hills to the city) and the game's start bake everything once: 2.4-3.4M cycles, a hitch of
  about half a second.
* Open: speed (below): the hills over the mountains, generated sprite code, writer marks for the text RAM, the bakes
  spread over several pictures; then a play recording (`bench.sh` REPLAY / PLAYBACK) for Hatari figures per course.
* Open: compare the sound board's reference with MAME's (a trace of the 6803 or the AY writes from `mpatrol.exe`).
* Not covered: the flip screen (cocktail); the service mode ($3300-$393B, DSW2 bit 7) is not translated.

## How it works

MAME set `mpatrol` (Irem M52, the parent set, `irem/m52.cpp`; `assets/roms/mpatrol.zip` also holds the Williams clone
`mpatrolw`).  The main Z80 program (16 KB, flat) is statically translated to 68000 code and run on idle hooks; the M52
"Sound C" board's M6803 driver is translated too and plays its two AY-3-8910s on the YM2149; the MSM5205 voices are
decoded offline and played through the DMA sound.  The picture (240 x 252, the side edges on 16-pixel groups, top and
bottom borders open) is drawn with the Blitter into three buffers that keep their picture: the score panel as an image
of its own, the parallax backgrounds, the text layer and the sprites redrawn only in changed 16-pixel groups.  Logic
and picture are exact (but frames with more than 16 colours on the playfield); full-game checks pending.  Speed
(2026-11-01, Hatari, 4 MB STE, 6000 VBLs of AUTOPLAY with sound): 54.1 arcade frames a second (95% of the arcade's
56.74) and 27.0 pictures a second (median 22, 10th percentile 14.5).  The program loads 1.13 MB.

### The board and the reference

* **Main CPU**: Z80 at 3.072 MHz, 16 KB of ROM (flat, no banking), 2 KB of RAM at $E000.  IRQ 0 at the VBLANK
  (HOLD_LINE), 56.74 Hz (384 x 282 at 6.144 MHz): 54,144 CPU cycles a frame.  A custom "protection" read at $8800
  returns popcount(bg1 x & $7F) ^ (bg1 x >> 7) of the last write to I/O port $40.
* **Picture**: 240 x 252 (x 136-375, lines 22-273), drawn back to front: the sprite palette's pen 0; the distant
  mountains (256 x 64, 2bpp, own x / y); the hills *or* the city (256 x 64, 2bpp, sharing the second x / y), each with
  its lowest colour filled over the 128 lines below; the text layer (32 x 32 tiles of 8 x 8, 2bpp, 512 codes, 128
  colours; tile rows 0-6 opaque, the score panel), whose tilemap lines 192-255 (the ground) scroll by the scroll
  register and the rest stay; 64 sprites of 16 x 16 (3bpp with a zero plane: 4 pens, 16 colours), drawn per group of
  16 from the last entry to the first, with transparency by colour lookup (a pen is transparent when the lookup PROM
  gives colour 0).  No partial updates: the state at the VBLANK is the picture.
* **Colours**: three PROM palettes through resistor networks (text 512 pens, sprites 256 through a lookup PROM,
  backgrounds 12).  The reference shows up to 23 colours in one frame (median 15) and 28 overall in 9,000 frames of
  attract and random play; the score panel (tile rows 0-6: picture lines 0-49) uses 8, the playfield below it 26.
* **Sound**: Irem's M52 "Sound C" board: the M6803 driver (4 KB, `mp-s1.1a`), two AY-3-8910s and one MSM5205, on a
  smaller map than Kung-Fu Master's M62 board (see "Sound").

`tools/machine.py` is the reference board (MAME's Z80 core, MAME's timing, the renderer from m52.cpp of the current
MAME source).  It boots without patches (no long self-test), runs the attract mode (title, demo play, insert coin) and
plays: coin, start, the beginner course, scoring, dying, the continue countdown, game over.

**Coverage** (`ref/cover.py`): nine seeds of 20,000 frames in the port's schedule (RAM addresses from MAME's cheats,
mpatrol.xml): 1-2 plain play (deaths, continue, game over, new games; seed 2 two players), 3-6 invulnerable with MAME's
"finish current section" every 900 frames (every point of the Beginner and Champion courses, the courses after them:
$E510 up to 5), 7 the sector selection DIP switch, 8 the stop mode, 9 other DIP switches (5 lives, no bonus, 1 coin 2
credits, coin mode 2).  Together 4,030 pcs, 65 computed jump targets, 50 text RAM writers, 158 sprite (code, colour,
flip) combinations on the screen.  Static discovery (`engine/discover.py`) finds 631 more pcs: the service mode
($3300-$393B, DSW2 bit 7: left out, as in Kung-Fu Master), the typewriter's pause codes ($0310), rare paths of the game
($184E, $11BC, $07B1: other coinage settings).

### Translation

`tools/gen.py`, `src/mpatrol.s`.  The 16 KB program is translated statically (`translate.compile_code`, `z80x.FAST`,
the signed 64 KB block): 4,312 instructions from the coverage's pcs and computed jump targets, the hooks, and every
entry of the three jump tables (`gen.TABLES`: the object types at $020C through `rst $28`, 49 words; the work loop's
tasks at $02D3, 11; $08F5, 24), plus what static discovery reaches from them; the service mode ($3300 on) is left out
(`z80_badpc`).  The memory-mapped I/O lives in the Z80 block, so reads need nothing: the runtime keeps IN0, IN1, IN2,
DSW1, DSW2 at $D000-$D004 (copied there when an arcade frame starts; the program also reads them through (de) and
(hl)) and the protection byte at $8800 (computed when port $40 is written).  The stores to the latches
(`ld ($D000),a`, the sound command; `ld ($D001),a`, the flip latch) get a write hook (`mp_sound` / `mp_flip`) that
takes A and puts the input byte back.  The ports (`out ($C0),a`, `out (c),a`, `outi`) go to `mp_out_*` routines that
store the byte into `io_regs` by port >> 5 and keep the flags, but `outi`, whose S, Z, N and C are MAME's (B - 1; the
carry of (hl) + l).  `ld a,r` (13 sites) reads `z80_rnd`, a 16-bit shift register (`rnd`, the random numbers at
$1B45), as in Kung-Fu Master.  No inline leaves and no writer marks yet.

### Schedule

`tools/machine.py` `MoonPatrolPort`, `src/mpatrol.s`.  The IRQ handler ($0038) does the game: it copies the sprite
list ($E100) to the sprite RAM and writes the scroll registers ($056D), counts the frame ($E04E) and two timers ($E050,
$E051: decremented every frame, wrapping), reads the inputs ($E053 = IN0 inverted) and runs the game's step ($040E and
on); at $0104 (a coin in the attract mode) it restarts the foreground with a new stack.  The foreground waits for the
IRQ in loops on RAM the IRQ changes; those pcs are the idle hooks (the runtime draws there, waits for the next arcade
frame and delivers the IRQ with a token as its return address, as Kung-Fu Master's):

| pc | waits while | what |
|---|---|---|
| $026E | always (once a frame) | the work loop: five helpers, then the IRQ's task queue ($E600, $E1CF / $E1D0) |
| $05ED, $0359, $0315 | $E050 != 0 | waits of $E050 frames (screens, the typewriter texts) |
| $078E | $E047 != 0 | until the IRQ clears $E047 |
| $010D | no start (`starts()`) | "push start": start 1, or start 2 with more than one credit (0533) |
| $01A7 | $E050 != 0 and no start | the continue's countdown ($E054 every $40 frames) |
| $0B59 | $E051 > 1 | sector selection: no new start 1 press until the time runs out |
| $00AF (in the IRQ) | IN0 bit 0 set | stop mode: the handler waits for start 1; the next frame goes on there, no new IRQ |

The work loop's helpers run once a frame instead of as often as the arcade's spare time allows; they are gated by the
IRQ's counters and the game's state, so the game is the same: in the attract mode every port frame equals a MAME frame
pixel for pixel (the port 7 frames ahead after the boot, whose frames with interrupts off the arcade loses, 15 by
frame 2400).  `src/mpatrol.s` holds the hooks (`z80_hook`, the conditions of `MoonPatrolPort.HOOKS`, the stop mode's
wait inside the handler) and the STE runtime (the hardware, the borders, keyboard, joysticks and Jaguar pads).  The VBL
counts the arcade's 56.7376 frames a second on the STE's 50 (`ARCADE_FRAC`); MAX_SKIP 3 arcade frames in a row may go
undrawn while the game is behind.

### Picture

`src/render.s`, `src/text.s`, `src/sprites.s`, `tools/assets.py`.  The arcade picture (240 x 252) lies at screen x
32-271, so both side edges are on 16-pixel groups (AGENTS.md's clipping applies); the borders are open
(`engine/rt/borders.s`, PIC_TOP 10, PIC_LINES 252).

* **The score panel** (tile rows 0-6, opaque; picture lines 0-49) is an image of its own with its own 9 colours
  (BD_HUD + BD_VSWITCH, as Kung-Fu Master's), its cells drawn with `movep.l` rows when the text RAM changes
  (`hud_update`).  Picture lines 250-251 show tile row 0's first lines (the tilemap wraps): only the RAM clear writes
  that row, so they stay black (slot 0).
* **The playfield** (lines 50-251) is drawn with the Blitter into one of three buffers (one neither shown nor shown in
  the frame before), each with its own 16 colours, and published for the VBL.  A buffer keeps its picture (`pf_draw`):
  its scene (control, x / y registers, scroll: `bstate`) and its changed 16-pixel groups a line (`pf_dirty`: set by
  baked text cells in every buffer, by drawn sprites in the buffer) say what must be drawn again.  The lines fall into
  segments (the boundaries of the mountains' rows and fill, the hills' / city's rows with transparent pixels, their
  opaque rows, their fill, the ground at line 186); a segment whose background's x changed is drawn whole, the others
  only in their changed groups (runs of lines with the same groups).  Each drawn line starts with its frontmost opaque
  layer, so every word is written once or twice, not four times:
  - slot 0, or a fill (the mountains' or the hills' / city's slot: a pass a plane, 4 lines a start);
  - the mountains' rows (their image twice side by side: any x is one stretch with the Blitter's skew and pre-read):
    planes 0-1 copied, 2-3 cleared;
  - the hills' or the city's rows: copies of planes 0-2 (plane 3 cleared) where nothing, slot 0 or the mountains' fill
    lies behind them (a version of the image with the fill's slot in its holes); over the mountains' image the
    mountains' row first, then the row's passes, prepared in `tools/assets.py` (`bg_pieces`: runs of opaque words with a
    partial word at either end, END1 / END3 and both Y increments ready, per row and shift; clipped at the range's ends
    only; OP 3 copy passes, HOP 2);
  - the text (`src/text.s`): images of the fixed rows and of the ground ring (twice side by side), baked when a cell
    changes, with mask planes, counts of opaque pixels and group bits a line (groups with pixels, groups without a
    transparent pixel); the ground also baked with the hills' / city's fill slot in its holes (`gr_imgf`), so the
    ground's lines over that fill (the craters, the edge) are plain 4-plane copies; full text lines copies without a
    background; the others in pieces from the group bits ([partial] full* [partial] a pass, 4 planes);
  - the sprites (`src/sprites.s`): listed in the arcade's order, baked per (code, colour, flip x) on first use (their
    opaque rows aligned at the source word, `engine/sprite_programs.py`'s layout), drawn a row a pass as `pass_of` /
    `clipped_pass` would (the inner word only at the side edges), whole into the guard lines above and below; their
    groups marked changed in the buffer's lines.

### Colours

Explicit colour sets, direct indices ([colours.md](../../docs/colours.md#what-each-port-uses)), separate panel and
playfield palettes; the shared default fitter is not used.  The playfield shows up to 18 colours a frame (34 distinct
STE colours over the game).  Its palette: slots 0 .. MP_NPIN - 1 (5) pinned to the scene (the background and the
mountains' and the hills' or the city's colours: `tools/assets.py pinned()`, black ones folded into slot 0), the rest
(11) given to colour ids while text cells (counted) or this picture's sprites use them; a cached image or sprite keeps
its slots and is baked again when one changed.  With more than 16 colours on the playfield an id borrows the nearest
colour's slot (seed 5: 4 of 800 sampled frames have 17 or 18); a borrowed text colour gets a slot of its own once one
is free.  The scene (the hills' / city's pinned colours) is kept while no background shows.

### Sound

`tools/sound.py`, `tools/sndgen.py`, `src/sound.s` (2026-10-29): Kung-Fu Master's method
([its README](../kungfum/README.md#sound)) on this board.

* **The board** (MAME 0.286 `irem/irem.cpp`, `m52_soundc_audio_device`, `m52_small_sound_map`): the M6803 at
  3.579545 MHz (E 894,887 Hz) with its RAM $80-$FF; the external map has `global_mask(0x7fff)`: $0000-$0FFF writes the
  MSM5205's nibble (offset bit 0; bit 1 would be a second MSM5205, which this board has not), $1000-$1FFF the IRQ
  acknowledge (only while the latch has bit 7), the 4 KB ROM at $7000 (the program runs at the mirror $F000, where the
  vectors are).  Port 1 / port 2 drive the two AY-3-8910s (3.579545 / 4 MHz) as on the M62 board; AY 45M's port A reads
  the command latch, its port B sets the MSM5205's prescaler (the driver writes $13: S96, 4-bit, 4 kHz) and reset; AY
  45L's port A (the M62 boards' analog drums) drives nothing here.  The IRQ: a command with bit 7 0 (the game writes
  each command, then the command | $80: `05D4`); the NMI: the MSM5205's VCK, 4 kHz.  MAME's discrete "filtermix" (the
  AYs' tied outputs, filters) is not modelled.  `sound.Board` is the reference: Kung-Fu Master's 6803 model (MAME's
  cycle table, the IRQ / NMI timing fitted to MAME's traces there) on this map and frame (54,144 main CPU cycles at
  3.072 MHz).
* **The driver** (`mp-s1.1a`, the M62 drivers' family): the reset $FB00, the main loop $FB1B (the tick's counters when
  $C0 > 0, the command $BC: 0 stop all, 1-3 the ADPCM voices, $10-$17 effects into slots 1-3, $18-$1F tunes into slot 0
  after a reset; the four slots' sequencers; software volume decay; port B = $D8 | $BE), the IRQ $FC8B ($BC = latch &
  $1F), the NMI $FBD9 (the voice's nibble, $BD, a tick every 16th NMI: 250 a second).  The voices (table $F400): 1
  $F000 for $400 bytes, 2 $F004 for $E0 bytes and then voice 3 (the loop chains it: $BC = 3), 3 $F004 for $3FC bytes:
  the same 1 KB of ADPCM in the ROM's first quarter.  The game sends 0, 1-3 and $10-$1F (the coverage seeds; the
  voices from the Beginner course's later points on).
* **On the STE** (`src/sound.s`, from `next_frame` once an arcade frame before the IRQ; `-D NOSOUND=1` builds without):
  the driver translated by `tools/sndgen.py` (`engine/m6801x.py`; 531 instructions, the NMI and IRQ handlers left out),
  one iteration of the main loop per command ($BC = command & $1F) and per tick (141/32 an arcade frame: 250 /
  56.7376), the busy waits and the loop's port B write skipped (`sound.SKIP`); the two AYs' register files go to the
  YM2149 each frame through Kung-Fu Master's `snd_ym`.  The voices: decoded offline on the exact board
  (`sound.voice_signal`: the MSM5205 of MAME's msm5205.cpp, from the start until 20 ms after its reset; voice 2 with
  voice 3 behind it), resampled to 6258 Hz as signed bytes (`build/mpatrol/snd_voices.bin`, 8 KB), played through a
  DMA ring as Kung-Fu Master's (2 KB, 700 bytes ahead); 0 and $18-$1F end the voice.
* **Verified.**  `tools/sound_test.py` (snd_frame on Musashi against `sound.STEBoard`, the driver on the 6803 model in
  the STE's schedule): the driver's RAM, both AYs' registers, the YM's registers and channel choice and the DMA ring
  equal in every frame: 20,000 frames of each coverage seed's game commands (seeds 1-9: 579-836 commands, 12-17k YM
  writes each) and 20,000 frames of random commands (all 20 commands).  The STE schedule against the exact board
  (commands at their frame, NMIs at 4 kHz): the AY registers equal at 99.7 % of 4,000 frame ends of seed 3 (the others
  a tick apart).  Hatari (`bench.sh` with SOUND=1 AVI=1, the AVI's audio to WAV): the attract mode silent (as the
  arcade's), the music and effects from the coin on, its strongest tones at 82, 148 and 166 Hz as the model's YM
  periods of tune $18 give; a VOICE_TEST build (`-D VOICE_TEST=1`: voices 1-3 in turn every 128 frames) plays the three
  voices on the DMA sound (0.5-0.75 s each).
* **Cost.**  snd_frame 10-11.6k 68000 cycles an arcade frame on average (Musashi; median 6.6-8.1k, max 39k: a
  command's reset and a tick), snd_mix 1.5k.

## Speed

| measured | setup | logic | pictures | Musashi, CPU + Blitter a picture |
|---|---|---|---|---|
| 2026-11-01 | Hatari, `bench.sh`, 6000 VBLs of AUTOPLAY, with sound, MAX_SKIP 3 | 54.1 /s (95%; median 56, 10th percentile 48) | 27.0 /s (median 22, 10th percentile 14.5; 50 in the attract mode's quiet stretches) | |
| 2026-11-01 | Musashi, `render_test.py`, attract mode (seed 1, frames 0-599) | | | 240k (median 241k, 90th percentile 273k) |
| 2026-11-01 | Musashi, play (seed 3, frames 900-1999) | | | 228k (median 259k, 90th percentile 317k) |
| 2026-11-01 | Musashi, play, bench inputs (`--autoplay`, frames 900-3999) | | | 181k (median 173k, 90th percentile 297k) |

The logic takes 24.6k-29.1k 68000 cycles a frame (Musashi), a fifth of an STE frame, plus the sound's 10-11.6k.

What made it fast (2026-11-01, the renderer 531k -> 240k a picture in the attract mode, 492k -> 228k in play; Hatari
35 -> 54.1 arcade frames and 12 -> 27.0 pictures a second; each step measured with `render_test.py --prof`, every
picture exact):

* the per-buffer damage and the frontmost layer first: 531k -> 363k in the attract mode;
* the text pieces from group bits instead of shifting 15 masks a line and scanning every word: the ground's text 80k
  -> 45k a picture in play; the ground over the fill as copies of `gr_imgf`: -> 12k;
* segments instead of a classification a line (the per-line loops cost as much as they saved);
* changed groups instead of whole lines (the sky is dirtied every frame by the buggy's shots, text cells);
* prepared passes for the hills over the mountains and their tables set once a picture: 67k -> 56k;
* the sprite list without a call an entry, the colours' slots only for the colours shown: 45k -> 15k of bookkeeping;
* the text RAM compare unrolled: 17k -> 14k; the bake with a byte-to-four-planes table: 24k -> 17k;
* blank tiles not baked, and the scene (the hills' / city's pinned colours) kept while no background shows: it flipped
  at every control $FF and baked all 800 cells again (3-8M cycles a picture);
* MAX_SKIP 3 (2: 50.8 arcade frames / 27.2 pictures a second): the game keeps the arcade's speed more often, the
  picture rate stays.

Where a picture's time goes now (play, seed 3 frames 1200-1599, 284k, the Blitter 70k): the copies 65k (mostly
Blitter), the hills over the mountains 56k (30 lines, ~2.5 passes a line; the CPU per pass), the sprites' rows 30k (a
pass a row; `engine/sprite_programs.py` generated code not tried here), the text bakes 17k, fills 17k, the text RAM
compare 14k (writer marks from gen.py would remove it), the segments' bookkeeping ~30k.

The sound's share: 2026-10-29 (the renderer before 2026-11-01, Hatari, 6000 VBLs of AUTOPLAY) 36.4 arcade frames /
12.8 pictures a second without sound (`EXTRA="-D NOSOUND=1"`), 35.1 / 12.1 with it (-3.6 % / -5 %); not measured again
with the new renderer.

Techniques other ports use that may apply:
[speed.md](../../docs/speed.md#techniques-that-look-applicable-elsewhere-2026-11-07).

## Tests and tools

```sh
python games/mpatrol/tools/logic_test.py 20000 --seed 1   # the translation in lock-step with MoonPatrolPort
python games/mpatrol/tools/render_test.py 4000 --seed 3 --vbl 0.8   # the STE picture against the reference
python games/mpatrol/tools/sprite_test.py [--quick]       # sprites at the edges, every shift, holes, guards, 64 KB
python games/mpatrol/tools/sound_test.py 20000 --seed 1   # the STE's sound player against its model (--random: all)
games/mpatrol/tools/bench.sh [VBLs]                 # Hatari speed (own Hatari, its PID); SOUND=1 AVI=1: the audio as WAV
```

`render_test.py`: `--vbl` < 1 drops some pictures as the VBL does; `--layers` one layer at a time; `--prof` /
`--phases` / `--within` the cycles by routine; `--autoplay` the bench builds' inputs; `--buckets`.  `port.py test
mpatrol` runs prepare, the simulator build, `logic_test.py` (3000 frames, and 6000 of seed 3: the Beginner course to
its end), `render_test.py 600 --seed 1` (attract) and `4000 --seed 3 --vbl 0.8` (play), `sprite_test.py` and
`sound_test.py 3000`.

## Lessons

### 2026-11-01: a counter that measured only the CPU

`render_test.py` counted only the CPU's cycles until 2026-11-01: the 369k a picture reported before was that; with the
Blitter's bus cycles the renderer took 531k (attract) / 492k (play).

### 2026-11-01: the scene flipped at every control $FF

The hills' / city's pinned colours changed whenever no background showed (control $FF), and every change baked all 800
text cells again: 3-8M cycles a picture.  Keeping the scene while no background shows removed it.

### 2026-10-29: WolfMAME is no reference for the M52 picture

WolfMAME 0.162 / 0.184's m52 video (MAME 0.183's `video/m52.cpp`) puts the backgrounds at x + 128 / y + 14 (now
+ 124 / + 16), the sprites at x + 128 (now + 129) in another order, fills with pen 0 and draws hills and city together.

## Verification

The coverage seeds (nine x 20,000 frames: every point of the Beginner and Champion courses by MAME's "finish current
section" cheat, two players, the DIP switches, the stop mode) are the lock-step and render evidence above; the play
against MAME reached frame 8400 with random input.  No recorded play (`bench.sh` REPLAY / PLAYBACK) yet.

A recorded expert game (MARP): `zy_mpatrol_933810_wolf104.zip` (WolfMAME 0.104 raw, 322,507 frames, 933,810 points;
[docs/marp.md](../../docs/marp.md)), `ref/marp_replay.py` (2026-12-16):

* **The reference does not follow it.**  The game takes its random numbers from `ld a,r`, so only the recording
  MAME's exact schedule keeps the expert alive, and the source of 0.104 is not here.  `Moon104` takes Kung-Fu Master's
  model (which follows its 0.106 recording to frame 11,530) with the old m52 driver's frame rate as remembered (57 Hz,
  VBLANK 1790 us; MAME 0.286: 56.74 Hz from the screen's raw parameters).  Of 56.74-60 Hz, VBLANK 0-2500 us, 3.072 and
  4 MHz, R counted at the acknowledge or not, shifts 0-2 and three DSW1 values, none keeps the expert alive past frame
  7,824.  The full run: game over in the Beginner course, then the attract mode (3,000 points at best).
* **Cut and compare**: 101 snapshots, one per 3,000 frames at the work loop's head ($026E; the first at frame 3,719
  in the expert's game at point E, the rest the attract mode), each given to `MoonPatrolPort` and the translated
  program and run 600 frames in lock-step: 60,600 frames exact (text RAM, RAM, sprite RAM, the video registers, flip,
  the sound commands); earlier 9 snapshots of a 30,000-frame run, 5,400 frames exact.

Full-game verification follows the [status policy](../../docs/port-status.md); nothing here claims a complete playthrough.
