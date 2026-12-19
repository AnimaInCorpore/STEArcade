# Super Xevious (Namco, 1984) on the Atari STE

![Super Xevious in Hatari (a still of tools/hatari.ps1's AVI, the picture area)](docs/screenshot.png)

**Status: Experimental / deferred**

Namco's 1984 flying shooter (here its harder Super Xevious version), where you bomb ground targets and shoot down
aircraft over a scrolling landscape.  The picture matches the arcade exactly in tests, and the game's logic matches the
arcade exactly in tests.  The music plays, with plainer tones than the arcade's, but of the noise effects only the
player's explosion exists: shots and other explosions are silent.  It is far too slow to play well: about 47% of the
arcade's speed and 7 pictures a second (2026-11-08); by the measurements, full speed is out of reach for this game on
a standard STE.  A long test run with cheats got far into the game (probably the sixth area); no real game has been
played through.

## Build and run

```sh
python port.py prepare xevious                  # checks assets/roms/sxevious.zip, unpacks it (build does it too)
python port.py build xevious                    # run/xevious/XEVIOUS.PRG (ROMs embedded; needs namco51.zip, namco50.zip, namco54.zip)
python port.py build xevious --sim              # run/xevious_sim/XEVIOUS.PRG, the simulator build the tests use
python port.py test xevious                     # prepare, build, lock-step logic test (2 seeds), renderer tests (2 seeds)
python port.py cover xevious [seed]             # coverage: seeds 1-9 (20000 frames), 11-14 and 31-34 (60000 frames)
python port.py mame xevious [frames ...]        # the reference picture against MAME's (needs MAME=...wolfmame-0248/mame.exe)
games/xevious/tools/bench.ps1 3000              # Hatari fast-forward: pictures and arcade frames a second per 250 VBLs
```

Build switches (`tools/build.py -D NAME=VALUE`): `FRAMES=N` (quits after N VBLs), `RATE=N` (counters to `RATE.BIN`),
`DSWA=` / `DSWB=` (the DIP switch bytes: MAME's defaults `$FF` / `$7F`), `MAX_SKIP=` (pictures skipped in a row while the
game is behind, 3), `--invincible` (MAME's cheat as a ROM patch, for the tests of seeds 31+), `--full-selftest` (keeps the
main CPU's boot self-test).  Layout: `src/` the runtime and renderer (`xevious.s`, `render.s`), `tools/` the reference
machine, translation, assets, build and tests, `ref/` coverage, colour samples and the MAME comparison; coverage pickles and
generated files in `build/xevious/`.  Commands run from the repository root.

ROMs: `assets/roms/sxevious.zip`; the MCU programs in `namco50.zip` (`50xx.bin`, crc a0acbaf7), `namco51.zip` (`51xx.bin`,
crc c2f57ef8) and `namco54.zip` (`54xx.bin`, crc ee7357e0).

## Controls

**5** coin (**6** the second coin slot), **1/2** start, **cursor keys** move (8 directions), **Space/Ctrl** zapper (fire), **Alt** blaster (bomb),
**Esc** quits.  Jaguar pad / PowerPad (STE enhanced ports, [architecture](../../docs/architecture.md#input-all-ports)): the
D-pad moves, **A / C** fire, **B** bomb, **Option** coin, **Pause** start, keypad **1/2** start, **5** coin, **\*** + **#**
quit.  The second button reaches the program through the DIP switch bank ($6800 bit 0), as on the board.  Both players use the one joystick and button (the upright cabinet; the cocktail inputs are not wired).

## State

* The reference (`tools/machine.py`): `ref/mame_cmp_xevious.py` against WolfMAME 0.248 (the pens and the tile code follow
  the 0.286 source; the pictures come from the binary): **0 of 1152 pens and 0 pixels differ** at frames 700, 1000,
  1500, 2200, 3000, 4800, 5600, 6500, 8000, 9500, 11000 and 13000 of the attract mode (scrolling terrain, all sprite sizes
  the demo shows).  The reference's own game follows MAME's RAM for hundreds of frames, then drifts (three Z80s interleaved
  differently): the check is of the renderer and the board's memory map.
* The translation (`tools/logic_test.py`, Musashi against `Xevious.run_frame_port`): **exact** for 8,000 frames of seed 1
  (one player: coin, start, random play, deaths, game over) and of seed 4 (two players), 12,000 frames of seed 32 (MAME's
  invincibility cheat as a ROM patch of both sides: the later areas) and 20,000 frames of seed 31 (the same, before the sound
  check was added).  Compared every frame: the work RAM `$7800-$CFFF` (main CPU's view, the sub CPU's half), the latches, the
  scroll registers, the 51XX's RAM, the sound registers and the YM image; every changed tile RAM block must have been
  marked.  Not lock-stepped: DIP variants (seeds 7-9), seeds 11-14, the build's own timing (the schedule is the reference's).
* The picture (`tools/render_test.py`): 0 of 64,512 pixels differ against `machine.render_raw()` through the colour map at
  every sampled picture (frames 150-3600 of seeds 1, 3 and 31, six consecutive pictures at 400-405), the pixels outside
  the picture area stay black.
* Hatari (F030Arcade's build, 4 MB STE, cycle-exact; `tools/hatari.ps1`: hidden, AUTOPLAY coin / start / pattern, AVI, stills):
  2,500 VBLs, no `CRASH.TXT`; stills show the title, the ready screen, scrolling forest and the area edge, the sprites and
  the foreground text in the right colours.  The autoplay's crude pattern keeps losing Solvalou (the game then reads PLAYER
  ONE / TWO READY), so a long Hatari play with the ship alive and shooting was not looked at.  A 20,000-VBL run of the invincible
  autoplay build (2026-11-08) had no `CRASH.TXT` and reached area byte 6 (Verification).
* Coverage (`ref/cover.py`): CPU1 7,187 translated instructions, CPU2 762, CPU3 555; no unsupported, no missing target.
* Sound (`tools/logic_test.py`): every frame the sound CPU's WSG registers equal the reference's and the YM2149's registers
  equal `tools/sound.py`'s image of them (the model of Galaga's port with Xevious's waveform PROM).  Against MAME's audio
  (`tools/sound_mame.py`, 2026-11-08: MAME's `sxevious` with a coin and start at frames 1200 / 1300, `-wavwrite`; Hatari with
  `--sound 44100`, the AVI's audio, the AUTOPLAY build with `AP_COIN=60`): the start jingle's dominant notes are the same ones in
  both, F3 175 Hz, A4 440 Hz and A#4 466 Hz first (STE 20 / 17 / 10 of 72 windows of 0.2 s, MAME 3 / 16 / 8 of 36); the STE
  plays it in about twice the time (the arcade runs at half speed there).  Differences: **level** (the median RMS is 0.187 on the
  STE, 0.103 in MAME: 1.8 times louder), **timbre** (MAME's PROM waveforms have strong 7th harmonics, 3.1 and 3.3 kHz; the STE has plain
  squares), and the 54XX's effects (shots, explosions other than the player's, the tone under the play) are missing.  The
  in-game part of the capture was not compared (a 24 s Hatari AVI is 1.5 GB: the SSD rule).  **Nobody listened.**
* Missing, most important first: the 54XX's other noises (only the player's explosion, commands $1x / $2x, is a noise burst, as in Galaga's port; MAME's
  discrete circuit and the ground-target explosions are not modelled); a full natural playthrough; **speed** (below; the Blitter's masked sprite passes of
  `AGENTS.md` are done since 2026-11-08); the cocktail flip, a foreground
  scroll and a vertical background scroll other than 0 (the game uses none: `ref/pens.py` saw one value of registers 1-3);
  per-area palettes (one 16-colour fit for all areas); the 54XX's program; the 50XX's own program (translating it needs
  `mb88x` for the MB8842's 128 nibbles of RAM).
* Open: the sound CPU's block is copied in and out around its turns (`g_sound_in` / `g_sound_out`: `$A000-$A0FF`,
  `$A2F0-$A2FF`, `$8028`, `$8571`); the sub CPU's accesses to `$7900-$7FFF` are assumed to stay in that window (coverage:
  `$7900-$7C7F`, `$7F00`).

## How it works

The MAME set **`sxevious`** (Super Xevious, a clone of `xevious`; driver `namco/galaga.cpp` (`xevious_state`), video
`namco/xevious.cpp`, machine `namco/xevious_m.cpp`).  `assets/roms/` has `sxevious.zip` and the device sets
`namco50.zip` ... `namco54.zip` but no `xevious.zip`, so the base game was not ported; the 26 files of
`docs/rom_manifest.json` equal the CRCs and SHA-1s of MAME's `ROM_START( sxevious )`.  Board: three Z80s at 3.072 MHz
(main, sub, sound) on Galaga's board family, the Namco 06XX bus with the **50XX** (a score keeper that Xevious only uses
for a start-up check), the **51XX** (inputs, coins, credits) and the **54XX** (explosion noise), two scrolling tile layers
(background with a pattern ROM logic, foreground characters) and 3-bit sprites.  All three Z80 programs are translated to
68000 code (`tools/gen.py`, `engine/z80x.py`); the 51XX runs its own translated program (`engine/mb88x.py`, as in Galaga);
the 50XX is **simulated** at the register interface for the three commands the game sends; the sound is the Namco WSG's
three voices as the YM2149's square waves and the player's explosion as noise (as in Galaga).  Status: **Experimental / deferred** (root README): the logic is exact in lock-step and the picture is exact against the
reference renderer, which equals MAME's picture, but only one explosion sound exists and the speed is low (the sprites and the foreground are Blitter passes since
2026-11-08, see Speed).

Speed (Hatari, 4 MB STE, `tools/bench.ps1`, invincible build, `AUTOPLAY`, `MAX_SKIP` 3, 2026-11-08, after the natives): 26-32
arcade frames a second (mean 28.8 over 20,000 VBLs, 47% of the arcade's 60.6) and 6.6-8.0 pictures a second (mean 7.2).  After the
sprite passes alone (same day): 27-29 and 6.6-7.4; before them (2026-11-07, attract mode): about 21.5 and 5.4.

### The board and the reference

`tools/machine.py` follows MAME: ROM `$0000-$3FFF` (own per CPU: 16 KB, 8 KB, 4 KB), DIP switches `$6800-$6807` (one bit
of each bank per address), the sound registers `$6800-$681F` (writes), the LS259 latch `$6820-$6827` (IRQ1, IRQ2, NMI3
off, the reset line of CPU2 / CPU3 and the custom chips), the 06XX at `$7000` / `$7100`, work RAM `$7800-$7FFF`, three
2 KB RAMs with the sprite registers at `+$780` (`$8000`, `$9000`, `$A000`), the tile RAMs `$B000` (foreground attributes),
`$B800` (background attributes), `$C000` (foreground codes), `$C800` (background codes), the scroll / flip latch
`$D000-$D07F` (written by the sub CPU; each register is set by one write: data + A0 << 8), and `$F000-$FFFF`: the
background pattern ROM logic (BS latches written, BB0 / BB1 read: `xevious_bb_r`, three ROMs).  The 50XX, 51XX and 54XX run
their real programs on `engine/mb88.py` behind an exact model of the 06XX's clock edges, as in Galaga.  The picture: 288 x
224, the background map 512 x 256 (scroll x, y; dx -20, dy -16), the foreground map (dx -32, dy -18), 64 sprites with
the pens' transparency in the colour look-up PROM (`$80`), double width / height by flags, the flips of `draw_sprites`.
Colours: three 4-bit PROMs through `0x0E / 0x1F / 0x43 / 0x8F` weights, 128 colours + black; 512 + 512 look-up entries.

### Translation and schedule

`tools/gen.py`: CPU1 `z80x.FAST` (signed), CPU2 and CPU3 `FAST_LONG`; hooks at the frame's stops; static and `(hl)` writes
to the scroll latch and the misc latch call the runtime (`g_vhlatch`, `g_latchw`); the tile RAM writers mark 32-byte blocks
(`vblocks`); the 06XX handler's `ldi` ($0067) records the byte it wrote (`n06_last`).  The boot self-test (630 frames) is
skipped (`ste_rom`: `$015A` jumps to the pass result; block 0's checksum byte compensates), and the boot's clear of the
sound registers is a no-op because the STE keeps the DIP switch cells and the sound registers apart.

The schedule is cooperative (`machine.run_frame_port`, `src/xevious.s`): the main CPU's idle loop (`$044C` waits for the
flag `$8000` its IRQ handler sets) and two boot spin loops (`$02AD`, `$0310`) are the frame's stops; there the sub CPU's
foreground runs to its own idle loop (`$0356`, flag `$8002`) and the sound CPU's boot to `$0098` (their register sets
in `ctx2` / `ctx3`), the 51XX gets its frame (TC high, low), the main CPU's IRQ handler runs if the program enabled it, the
sound CPU's NMI handler twice, the picture is drawn and the next frame awaited.  The 06XX's NMIs run right at the control
write, as often as the program keeps the transfer going (event-driven 51XX, as Galaga; a read started from inside the
handler, the next queued transfer, suppresses its first pulse again: MAME's read stretch).  The shared work RAM
`$7900-$7FFF` lies in both the main and the sub CPU's half of the memory block and is copied at every change of CPU.

### The 50XX

Xevious sends the 50XX only `$10` (reset the scores), `$80` (+5) and `$E5` (+90) and reads four bytes after each, at start-up
(coverage: the six runs that logged it, seeds 21, 22 and 31-34, up to 60,000 frames; 8 reads).  The runtime simulates that (`n50_write`,
`n50_pulse`): the score in BCD, the flags `$F0` when it is not 0, the bytes one a pulse, `$FF` after the fourth.  It is not
the chip: the real program's flags depend on time (MAME's cycle-exact reference reads `$E0` where the reference's schedule
reads `$F0`) and on state the game never reaches.

### Picture

`tools/assets.py`: the arcade raster is shown rotated 90 degrees (display x = 223 - raw y, display line = raw x), 224
pixels wide (chunk 3 of the 320 pixel line), 288 lines; one 16-colour palette fitted to the colours seen
(`ref/pens.py` seeds 1 and 6 over 20,000 frames and the invincible 31-34 over 40,000, part of `port.py cover
xevious` since 2026-12-15: the seeds of the earlier fits were not recorded; `engine/palette_quantize.py`, flat); tiles and sprites in display orientation (`bgt.bin`, `fgt.bin`,
`spt.bin`).  `src/render.s`: the background is a ring of 512 lines (plus 288 behind it) updated from the tile RAM writes
(shadow copies tell the changed cells), the picture is one Blitter copy of 288 lines from `(20 + scroll) & 511`, the
sprites and the foreground characters are baked images drawn by Blitter row passes (HOP 2 / OP 3, the opaque pixels as
end masks, since 2026-11-08; before that the CPU drew them row by row: pens' masks from the three bit planes, shifted,
merged, clipped at the picture's edges), the foreground from a list of cells with pixels.

### Sound

The Namco WSG's three voices are the YM2149's square waves and the player's explosion is noise (as in Galaga); the 54XX's other
noises are not modelled.  The checks are in State ("Sound").

## Speed

**After the sprite passes (2026-11-08; the newest figures, after the natives, are in Verification, "Playable?": a mean of
28.8 arcade frames (47%) and 7.2 pictures a second over 20,000 VBLs, the logic 140.9k cycles a frame)**: Hatari (`tools/bench.ps1`, `MAX_SKIP` 3): attract and autoplay now 27-32 arcade frames a second (of 60.6) and 6.8-8.0
pictures a second, against 21.5 and 5.4 before.  The logic (176k cycles a frame, ~4.9M of the 8M a second) now takes more
than the pictures (~440k each, of which the picture copy is ~130k Blitter bus cycles).  Further gains: natives at the hot
logic routines (no routine profile yet), a higher `MAX_SKIP` (the user's call), the picture copy (hardware scroll, see the
table).  Not verified: a long natural playthrough; the autoplay loses its ship often.

Before the sprite passes (older, 2026-11-07): Hatari (4 MB, cycle-exact, fast-forward, `tools/bench.ps1`, 2026-11-07; attract mode `MAX_SKIP` 3: 21.5 arcade frames a
second, 5.4 pictures a second).  In the autoplay (play, 2,000 VBLs): `MAX_SKIP` 1: 14 arcade frames, 7 pictures a second; 3:
about 22 and 5.4; 7: 27 and 3.5 (a picture is skipped while a VBL waits, up to `MAX_SKIP` in a row).  The arcade runs 60.6.
Musashi (`render_test.py --entry`): the logic about 175,000 cycles a frame; a picture 0.85-1.1 million: the sprites 480,000
in a busy scene (about 54 tiles, 16 rows each, `blit_row` about 560 cycles a row: the colour conversion is not the cost,
the shifting and merging of five words into two groups of four planes is), the background ring's changed cells 100,000-340,000
(a scroll step rewrites a row of tiles, a new area all of them; 12 million for the first picture), the picture copy 37,000 CPU
cycles plus about 130,000 Blitter bus cycles, the foreground about 50,000.  A cache of converted sprite tiles (tag, mask and
four planes a row) was tried and not kept: no change.
Proposals of that time (nothing was dropped silently; (1) was done on 2026-11-08, see above and the table): (1) the Blitter's masked sprite passes with shared rows (`AGENTS.md`,
`docs/sprite-preparation.md`) would replace `blit_row` and are the main gain, maybe 2x on the sprites; (2) hardware scrolling
of the ring (no copy, the background shown from the ring itself, sprites drawn into it and restored from a clean ring) saves
the 130,000 bus cycles and most of the ring work but is a redesign; (3) a lower picture rate (`MAX_SKIP` 7: 27 arcade frames a
second, 3.5 pictures) is the cheapest trade and is the user's call; (4) drawing the ground-target sprites and the foreground
every second picture would save about a third of the CPU drawing at some flicker.  The logic (175,000: the translated code,
the copies of the shared RAM windows, the 51XX) leaves 45 arcade frames a second without any picture.

#### Speed audit (2026-11-08, against `docs/speed.md`; logic 175-182k cycles a frame, a picture 0.85-1.1M; Hatari autoplay 22 arcade
frames and 5.4 pictures a second before the sprite passes, `MAX_SKIP` 3):

| Technique | State | Before -> after |
|---|---|---|
| Register maps (`z80x.FAST` / `FAST_LONG`) | applied | - |
| Writer marks for tile RAM (`vwriters`, scroll latch writers) | applied | no RAM comparisons |
| Window guards only at coverage sites | applied (shared RAM windows copied at the stops) | - |
| Leaves in place (`inline_leaves=16`, rst, jumps) | applied (2026-11-08): the logic test treats the return words of inlined calls as dead stack words; exact over 3000 (seed 1) and 6000 frames (seed 3) | logic 181.8k -> 176.0k cycles a frame (-3.2%); Hatari attract 21.5 -> 21.6-23.6 arcade frames, 5.4-6.0 pictures a second (little change: the picture dominates) |
| Natives at hot routines, `flags_at` at the idle hook | not tried (no routine profile yet) | - |
| Sprite cache of converted tiles | tried, rejected | no change |
| Blitter masked sprite passes (`AGENTS.md`) | **applied (2026-11-08)**: each (tile, flips, palette) is baked on first use into a 2048-slot cache (16 masks + 16 rows of 4 plane words); a HOG pass a row (HOP 2 / OP 3, X count 2 with NFSR and the shift in the pass, 1 at shift 0, end masks = the shifted opaque mask, the outer words clipped by a zero end mask); the foreground characters are the same images (8 rows) | `blit_row` ~560 cycles a row -> a pass ~200 CPU + ~80 bus cycles; `render_test` exact (seeds 1, 4, 33) |
| Converted background tiles cached | applied: (tile, flip, colour) keyed, 3000 slots; a cell costs ~300 instead of ~3000 cycles | draw_bg_cell 318k -> 87k a picture (render_test, every 4th frame) |
| Block compare in `update_bg`, foreground list only when its RAM differs from a shadow | applied | update_bg 343k -> 107k (render_test marks every block; less in play) |
| Hardware scroll with twin lines | **not done**, measured estimate: it saves the picture copy (~130k Blitter bus cycles of ~440k a picture) but needs three rings (the displayed one, the one drawn into, a clean one), the sprites' damage restored by rectangle copies (~30k) and sprites drawn into the ring's twin lines: ~100k a picture net, 9% of the whole time (the logic, ~4.9M of 8M cycles a second, dominates) | - |
| Damage only drawn rows, per-slot cache, contour restores | n.a. today (sprites are drawn from the ring and the picture is copied whole) | - |
| Palette stamps / colour cycling | n.a. (one fixed 16-colour set, no cycling) | - |
| Pictures-per-second schedule (`MAX_SKIP`) | applied; trade is the user's call | 1: 14 / 7, 3: 22 / 5.4, 7: 27 / 3.5 |
| Dropping effects (ground sprites / foreground every second picture) | proposed, not done | ~1/3 of the CPU drawing |

Vertical hardware scroll (virtual screens at the scroll position by video address, as Commando / Gun.Smoke) was **not
implemented**: it needs the ring at the screen's stride (160 bytes, now 112 and a Blitter copy to stride 256), sprites drawn
into the ring and restored from a clean ring or a second ring each picture, and a rewrite of `render.s` with its exact tests;
it would remove the 37k CPU + 130k Blitter bus cycles of the picture copy (about 15-20% of a busy picture), while the sprites
(480k) stay. The Blitter masked sprite passes come first.

## Tests and tools

`tools/machine.py` (the reference), `tools/gen.py`, `tools/assets.py`, `tools/build.py`, `tools/logic_test.py` (lock-step),
`tools/render_test.py` (renderer, `--shots` writes the build's pictures), `tools/bench.ps1`, `ref/cover.py`, `ref/pens.py`
(the colours seen), `ref/mame_cmp_xevious.py`.  `port.py test xevious` runs them.

## Lessons

* 2026-11-07: **a pure test of the renderer needs the simulator's trace mode on**: the Blitter starts from a write hook, and
  `set_trace_mode(False)` (the lock-step test's speed-up) leaves every Blitter pass undone: the whole background was black.
* 2026-11-07: **the chip reset must run the event-driven 51XX to its main loop** (`latch_w`): the reference lacked that run
  and the first transfer reached a chip at pc 0, so the STE (which ran it) differed by one pulse for good.
* 2026-11-07: **the 06XX handler pops the next queued transfer**: de' is no longer the port's pointer at the end, so the byte
  of a write is taken at the `ldi` itself (`n06_last`), not from de' - 1 as in Galaga.
* 2026-11-07: a hook that clobbers a register of the translated code (the latch hook's `ctx_reset` left `d0` = A = `$FF`)
  shows up as a RAM byte one frame later: the hook saves everything it uses.
* 2026-11-07: the sub CPU writes the scroll registers: a MAME tap on the main CPU alone saw none (`mame_cmp_xevious.py`).
* 2026-11-07: the invincibility cheat patches code: it needs the same patch and a compensating checksum byte in the reference
  (`Xevious(invincible=True)`) and in the build (`--invincible`) or the boot self-check at `$0240` fails (a spin at `$027E`).
* 2026-11-07: random play reaches 2,650 pcs of the main CPU; invincibility (seeds 31-34, 60,000 frames) 6,100.  Infinite
  lives alone (seeds 11-14) did not get past the first areas.

## Verification

Assisted coverage and tests only (random scripted play, MAME's cheats); no natural full-game playthrough, no Hatari
playtest of the picture, no listening test; no PPO profile.  The speed figures are Hatari fast-forward benchmarks
(autoplay loses its ship often), not a play session.  The 5.4 pictures a second of the 2026-11-07 figures are superseded
by the 6.8-8.0 of 2026-11-08.  See the [status policy](../../docs/port-status.md); the port is **Experimental / deferred**.

### Playable? Profile and budget (2026-11-08)

Measured in Hatari (4 MB STE, TOS 2.06, `tools/bench.ps1`, invincible build, `AUTOPLAY`, `MAX_SKIP` 3), 20,000 VBLs, no
CRASH.TXT: 26.4-32.2 arcade frames a second (mean 28.8, 47% of the arcade's 60.6) and 6.6-8.0 pictures a second (mean 7.2); the
slowest stretches (VBL 14,000-15,000 and 18,000-19,000, many objects) 26 and 6.4-6.8.  How far it got: `RATE.BIN` now records the
main CPU's byte `$8181` (it counts 0, 1, 2, ... as the ground scrolls; in a reference run of 14,000 frames it went 1 to 8 at
about every 1,500-2,500 frames): in the Hatari run it reached **6** (from VBL 5,500 to 19,500: 1, 2, 3, 4, 5, 6 at VBL
5,500 / 10,500 / 14,000 / 14,750 / 18,500 / 19,500).  Whether that byte is the area number of the game's display was not checked
against a screenshot.  The autoplay is a crude scripted pattern with the ship invincible; it is not a play session.

Where the 90% logic and 20 pictures a second stand: out of reach on an 8 MHz STE for this board, by arithmetic.  The logic went
171.8k -> 140.9k cycles a frame (Musashi) with the natives below, i.e. 8.5M cycles a second at 60.6 frames against 8M available
with no picture drawn (at most ~57 frames a second, 94%); a picture costs ~440-510k (about 130-160k of it the Blitter copy of
the ring), so 20 a second would add 9-10M.

Natives (`src/natives.s`, `tools/gen.py` NATIVES; `XEV_NO_NATIVES=1` builds the translation alone), each lock-step exact (seeds 1-4,
31, 32, 3000 frames; `logic_test.py --tasks` histogram of the task handlers):
* the sub CPU's sprite-table conversion `$04ED-$0500` (64 entries, 22k cycles a frame -> 5k);
* the main CPU's task loop: the dispatch at `$0469`, and at the slot calls `$045C`, `$305E`, `$306D` the two quick handlers
  (`$001F` is a `ret`; `$307A` returns at once when the byte at `$7F00 + IXL` is 0) are skipped without the call (about 100
  dispatches a frame, 70 of them quick).
Together -18% of the logic (171.8k -> 140.9k); Hatari 27-29 -> 29-30 arcade frames a second.

Tried and **not** kept:
* a narrower shared-RAM copy (only the 640 bytes the sub touched over 3 seeds x 3000 frames): -6.4% in Musashi, exact in
  the lock-step test, but 5% *slower* in Hatari's play (28.8 -> 26.8 arcade frames a second), which means the sub reads or
  writes more in play than the sampled seeds showed; reverted.  `sync_copy` (18k a frame, 13% of the logic) is within 27% of the
  memory-bus floor (two copies of 1,792 bytes); the Blitter would not be faster than `movem.l`.  A proper fix is to let the
  sub CPU address the main CPU's `$7900-$7FFF` directly, which needs the emitter's long mode to take two bases.

Vertical hardware scroll (measured bound, **not built**): a build without the ring-to-screen copy (`-D NOCOMPOSE=1`, a broken
picture) runs 34-37 arcade frames and 8.4-9.2 pictures a second (against 29.6 and 7.4 the same hour): the copy costs ~160k
cycles a picture (the HOG copy and its register setup).  Drawing the sprites and characters into a persistent buffer that is
displayed with a moved start address would remove it, but needs each buffer's drawn sprites and characters erased from the clean
ring before the next picture (the Blitter copy of each rectangle: ~30 sprites x (250 CPU + 600 bus cycles) and ~50 character cells,
~50-65k) and the changed cells applied to both buffers: a net saving of ~100k a picture (about +10-12% arcade frames a second,
estimated), for a rewrite of `update_bg`, the sprite and character paths and the double buffering.  The targets of 27-32 arcade
frames and 7-8 pictures a second are met without it, so it was left for the user's decision, as was `MAX_SKIP` (7 gives ~38
arcade frames and ~4.5 pictures a second).

Not done: the 54XX's other noises; a Hatari audio capture of the in-game part; a natural play session; Hatari stills after the
natives (the natives change no pixel: `render_test` PASS, 27 pictures, 0 pixels differ, after them); `sprite_test`.
