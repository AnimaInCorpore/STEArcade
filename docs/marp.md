# Recorded arcade games (MARP)

The MAME Action Replay Page (http://replay.marpirc.net/) keeps whole expert games recorded in MAME and WolfMAME.  A
recording is the inputs of every frame; played on a board that runs as the recording MAME ran, it is the same game
to its listed score.  For the ports it is a test input that no coverage seed gives: an expert reaching the late stages
without cheats, for an hour or more.  The method came from F030Arcade (`docs/marp-replay.md`; Black Tiger, 2026-10)
and is summarised in the [porting guide](porting-guide.md#recorded-arcade-games-as-an-acceptance-test-marp-black-tiger-2026-10-22).

## The recordings

`engine/marp.py` `RECORDINGS` lists one recording per released port with a recording of its set (2026-12-15, the
highest score for the set when its MAME version can be read; downloaded with the user's OK, 87 MB, kept in
`assets/roms/marp/<set>/`, gitignored like the ROMs).  The score is MARP's listing's: some file names round it.

| Set (port) | File | Recorded in | Format | Frames | Minutes | Listed score |
|---|---|---|---|---|---|---|
| dkong | `up_dkong_1206800_wolf106.zip` | WolfMAME 0.106 | raw | 702,537 | 195 | 1,206,800 |
| dkongjr | `dkg_dkongjr_1323200_wolf106.zip` | WolfMAME 0.106 | raw | 736,041 | 204 | 1,323,200 |
| dkong3 | `jrv_dkong3_14523000_wolf223.zip` | WolfMAME 0.223 | MAMEINP 3.5 | 2,440,632 | 671 | 14,523,000 |
| mario | `g68_mario_1702730_wolf131.zip` | WolfMAME 0.131 | MAMEINP 3.0 | 474,492 | 134 | 1,702,730 |
| 1942 | `pro_1942_12367860_wolf169.zip` | WolfMAME 0.169 | MAMEINP 3.5 | 249,138 | 69 | 12,367,860 |
| 1943 | `vis_1943_3188080_wolf155.zip` | WolfMAME 0.155 | MAMEINP 3.5 | 255,037 | 71 | 3,188,080 |
| blktiger | `fw666_blktiger_2006700_wolf184.zip` | WolfMAME 0.184 | MAMEINP 3.5 | 240,662 | 67 | 2,006,700 |
| commando | `jky_commando_1210700_wolf181.zip` | WolfMAME 0.181 | MAMEINP 3.5 | 223,439 | 62 | 1,210,700 |
| gunsmoke | `bbh_gunsmoke_1383750_wolf154.zip` | WolfMAME 0.154 | MAMEINP 3.5 | 152,712 | 42 | 1,383,750 |
| trojanr (trojan) | `br_trojanr_121600_m36b5.zip` | MAME 0.36b5 | old | 30,176 | 8 | 121,600 |
| galaga | `bar_galaga_6169130_wolf183.zip` | WolfMAME 0.183 | MAMEINP 3.5 | 851,948 | 234 | 6,169,130 |
| puckman (pacman) | `jhp_puckman_3333360_wolf178.zip` | WolfMAME 0.178 | MAMEINP 3.5 | 1,415,424 | 389 | 3,333,360 |
| galaxian | `inx_galaxian_1769990_wolf106.zip` | WolfMAME 0.106 | raw | 1,240,182 | 344 | 1,769,990 |
| scramble | `elf_scramble_1918250_wolf106.zip` | WolfMAME 0.106 | raw | 834,878 | 232 | 1,918,250 |
| frogger | `pat_frogger_1033790_wolf108.zip` | MAME 0.108 | XINP | 1,187,293 | 330 | 1,033,790 |
| timeplt | `dyo_timeplt_2903800_wolf106.zip` | WolfMAME 0.106 | raw | 315,449 | 88 | 2,903,700 |
| gyruss | `kig666_gyruss_4217250_wolf106.zip` | WolfMAME 0.106 | raw | 717,017 | 199 | 4,217,250 |
| pooyan | `dyo_pooyan_1721950_wolf106.zip` | WolfMAME 0.106 | raw | 368,138 | 102 | 1,721,950 |
| trackfld | `ago_trackfld_94320_wolf95.zip` | WolfMAME 0.95 | raw | 32,712 | 9 | 94,320 |
| hyperspt | `ago_hyperspt_342370_wolf106.zip` | WolfMAME 0.106 | raw | 113,561 | 32 | 342,370 |
| yiear | `han_yiear_9999900_wolf194.zip` | WolfMAME 0.194 | MAMEINP 3.5 | 810,057 | 223 | 9,999,900 |
| sbasketb | `evl_sbasketb_314100_wolf177.zip` | WolfMAME 0.177 | MAMEINP 3.5 | 37,366 | 10 | 314,100 |
| jailbrek | `pnw_jailbrek_9999900_wolf106.zip` | WolfMAME 0.106 | raw | 1,382,572 | 384 | 9,999,900 |
| junofrst | `fw666_junofrst_30150191_wolf184.zip` | WolfMAME 0.184 | MAMEINP 3.5 | 2,245,197 | 624 | 30,150,190 |
| kungfum | `ppk_kungfum_970480_wolf106.zip` | WolfMAME 0.106 | raw | 135,271 | 38 | 970,480 |
| mpatrol | `zy_mpatrol_933810_wolf104.zip` | WolfMAME 0.104 | raw | 322,507 | 90 | 933,810 |
| mrdo | `daz_mrdo_9999950_wolf216.zip` | WolfMAME 0.216 | MAMEINP 3.5 | 1,419,061 | 395 | 9,999,950 |
| ladybug | `jrv_ladybug_1103500_wolf185.zip` | WolfMAME 0.185 | MAMEINP 3.5 | 278,334 | 77 | 1,103,500 |
| zaxxon | `fw666_zaxxon_2077100_wolf184.zip` | WolfMAME 0.184 | MAMEINP 3.5 | 446,242 | 124 | 2,077,100 |
| bublbobl | `br_bublbobl_9999990_wolf288.zip` | WolfMAME 0.288 | MAMEINP 3.5 | 545,874 | 154 | 9,999,990 |
| gauntlet | `ter_gauntlet_1126715_wolf106.zip` | WolfMAME 0.106 | raw | 593,731 | 165 | 1,126,715 |

Minutes at 60 frames a second where the format keeps no times.  No recording of the port's own set: Mikie, Roc'n
Rope and Super Xevious have none; Double Dragon's is `ddragonw` and Pengo's `pengo2u` (other program ROMs); Pac-Man's
port is `pacman` (Midway), the recording `puckman` (Namco: the same game, other ROMs; its states can still be cut
into the `pacman` translation, below).  Ports outside the release (Bomb Jack, Dig Dug, R-Type and the experimental
ones) were not looked up.

## Reading a recording

`python engine/marp.py <file.zip>` prints the format, the frames and the ports that change; `--show a:b` the ports'
values.  `marp.load(path)` returns a `Recording`: `ports` uint32 [frames, ports], the values the board reads.  The
formats (the module's docstring): WolfMAME's raw records up to 0.106 (30 big-endian u32 ports a frame), 0.107-0.130
XINP (72-byte header, 132-byte records), 0.131 on MAMEINP 3.0 / 3.5 (zlib; default XOR pressed per port), MAME 0.36
(16 u16 a frame).  The ports' order is the driver's (insertion order up to the 0.16x versions, sorted by tag later):
map them per game from the DIP switch values and the driver of that version.

## Three tests, from cheapest

1. **The reference follows the recording** (sync proof): the port's Python reference in MAME's schedule (the
   board's timing, MAME's frame) with the recording's inputs reaches MARP's listed score.  It checks the reference
   and the input mapping, not the STE program.  Recording frame n + 1 drives reference frame n where the recording
   MAME read its inputs at the frame's start (Time Pilot); find the shift that makes the game follow.  Slow in Python
   (Time Pilot 60 frames a second, about the game's own time: 88 minutes): run it once and keep snapshots.
2. **Cut and compare** (Time Pilot, `games/timeplt/ref/marp_replay.py`): at snapshots of test 1 where the
   foreground is idle at VBLANK, the snapshot's RAM goes into the port's schedule reference and the translated
   program (Musashi), both booted together so their registers agree, and they run in lock-step for some hundred
   frames with the recording's inputs, compared as the port's `logic_test.py` compares.  The port's own schedule
   does not keep to the recorded game (tasks in zero time, its own random numbers), so each cut tests the
   translation from a real late-game state: stages, enemies and moves the coverage seeds may not reach.  A cut needs
   an idle point where no register is live (a task loop, a halt) and the snapshot's frame stage (here the NMI just
   taken).
3. **The STE program follows the recording** (Black Tiger, `games/blktiger/tools/marp_replay.py`): a sim build that
   spends the arcade's cycle budget per frame (`--cycles`) plays the whole recording; reaching the listed score proves
   the translation and the schedule together.  Only for ports whose schedule can keep the arcade's timing.

## Status

| Port | Test 1 | Test 2 | Test 3 |
|---|---|---|---|
| Black Tiger | (F030Arcade: equal to a WolfMAME 0.184 dump to the end) | - | follows stages 1-6, leaves in stage 7 (1,766,650 of 2,006,700; 2026-12-15 again, 48 s) |
| Time Pilot | 2026-12-16 (again, with MAME's (ix+d) T-states): to the end, stage 54, 2,903,700 (the listing's score; 78 minutes) | 105 snapshots (stages 1-54), 62,847 frames exact | - |
| Zaxxon | 2026-12-16: to the end, 2,077,100 (the listing's; 100 minutes) | 148 snapshots, 88,800 frames exact (after 2 fixes) | - |
| Galaxian | 2026-12-16: to the end, about 480 waves, 1,769,990 (the listing's; 271 minutes) | 409 snapshots (all waves), 244,847 frames exact | - |
| Frogger | 2026-12-16: to the end, 1,033,790 (the listing's; 273 minutes) | 395 snapshots (all levels), 237,000 frames exact (after 2 fixes) | - |
| Mr. Do! | to scene 49 (803,050 at frame 120,000), then leaves it | 67 snapshots, 40,200 frames exact (after 2 fixes) | - |
| Lady Bug | 2026-12-16: to the end, level 72, 1,103,500 (the listing's; 87 minutes; in 0.185's 60 Hz schedule) | 92 snapshots (levels 1-72), 55,200 frames exact (after 2 fixes) | - |
| Bubble Bobble | to about frame 16,500 (rounds 1-7, 172,250), then leaves it | 29 snapshots, 17,400 frames exact (after 4 fixes) | - |
| Gauntlet | to about frame 11,500 (level 2), then leaves it (3,780) | 29 snapshots, 17,400 frames exact | - |
| Kung-Fu Master | to frame 11,530 (95,270, the second floor), then leaves it | 4 + 6 snapshots, 6,000 frames exact | - |
| Scramble | leaves it within 6,000-8,000 frames (`ld a,r`) | 29 snapshots, 17,400 frames exact (stage 1, attract) | - |
| Moon Patrol | leaves it by frame 7,824 (`ld a,r`) | 101 snapshots, 60,600 frames exact (the first minutes, then the attract mode) | - |
| Donkey Kong | 2026-12-15: to the end, level 22, 1,206,800 (the listing's), in the recording MAME's 60 Hz frame of 51,200 cycles (MAME 0.286's source, 50,688, leaves it in stage 1); 2026-12-16 the same on `engine/z80.py` with the fixed (IX+d) T-states | 232 snapshots, 139,200 frames exact (levels 1-22) | - |
| Donkey Kong Jr. | 2026-12-15: to the end, level 22, 1,323,200 (the listing's), Donkey Kong's schedule; 2026-12-16 the same on `engine/z80.py` | 244 snapshots, 146,332 frames exact (levels 1-22), after one translation fix (`rst $28` table `$1648`: 7 entries, `$5E26` is code) | - |
| Pac-Man (puckman) | 2026-12-15: to the end, level 256, 3,333,360 (the listing's); RAM equal to MAME 0.286's playback at frames 50,000-250,000; 2026-12-16 the same with the fixed (IX+d) T-states | 471 snapshots, 282,600 frames exact (levels 1-256; again 2026-12-16) | - |
| Mario | 2026-12-16: leaves it in phase 2 (4,830 by frame 3,040; equal to MAME 0.286, which leaves it the same way); 41 schedule variants, the best 20,930; the frame is not located (0.131's Z80 and DMA timing) | 5 snapshots, 3,000 frames exact | - |
| Donkey Kong 3 | 2026-12-16: follows stage 1, the game over at about frame 6,200 with 25,400 (MAME 0.286: 40,700); 40,000 of 2,440,632 frames run; the frame is not located | 13 snapshots, 7,800 frames exact | - |
| Galaga | 2026-12-16: does not follow (real 51XX; MAME 0.286 neither); with 0.183's simulated 51XX 39,590 (39,510 with the fixed (IX+d) T-states; the real 51XX then gives MAME 0.286's 3,010 and 1,750); the frame is not located | - (no lock-step driver) | - |
| 1942 | 2026-12-16: to the end, the stage counter at 32, 12,367,860 (the listing's; 97 minutes), in WolfMAME 0.169's schedule to the attosecond (0.286's source, 3 MHz and the PROM's 262 lines, loses every life in the first 3,000 frames) | 83 snapshots (the stage counter 0-32), 49,337 frames exact (after 3 fixes) | - |
| 1943 | 2026-12-16: to the end, the stage counter at 16, 3,188,080 (the listing's; 158 minutes), in 0.155's schedule with its simulated protection | 85 snapshots (the stage counter 0-16, the attract mode), 50,436 frames exact (after 2 fixes: the recording's 414 entries and its character RAM writers) | - |
| Commando | 2026-12-16: to the end, area 42, 1,210,700 (the listing's; 73 minutes), in 0.181's schedule (whole lines of a 256-line screen: a game over at 50,400) | 74 snapshots (areas 0-42), 44,400 frames exact (after 2 fixes) | - |
| Gun.Smoke | 2026-12-16: to the end, the round counter at 10, 1,383,750 (the listing's; 56 minutes), in 0.154's schedule | 50 snapshots (the round counter 0-10), 30,000 frames exact (after 2 fixes) | - |
| Trojan (trojanr) | 2026-12-15: leaves it, the game over at about frame 3,460 with 1,400 (WolfMAME 0.169 the same, RAM equal at frames 120-2,999; 0.286's source leaves it too); the recording's MAME 0.36b5 is not here; the frame is not located | 60 snapshots (6 in play, then the attract mode), 35,526 frames exact (after 1 fix) | - |
| the others | not yet | not yet | - |

Test 1 runs at about the game's own speed in Python (50-90 frames a second for the Z80 boards; Gauntlet 43, Bubble
Bobble 29, the Capcom boards 26-51).  Where the reference leaves the recording, the cut still runs from the states it
reaches: the first minutes of an expert's game, then the attract mode.

## What the recordings found (2026-12-16)

* **`engine/z80.py` counted 4 T-states too many in every (IX+d) / (IY+d) form**: the forms added 12 to the (HL)
  form and `_exec` the prefix's 4 again (`ld r,(ix+d)` 23 for MAME's 19, `inc (ix+d)` 27 for 23, `bit n,(ix+d)` 24
  for 20; `ld (ix+d),n` 23 for 19).  Zaxxon's reference left its recording within minutes; with MAME's T-states it
  follows to the end.  Time Pilot's run was repeated with them (it had followed with the old ones too).  Donkey Kong
  and Donkey Kong Jr., whose references had needed MAME's Z80 (`engine/z80mame.py`) to follow, now follow to the end
  on `engine/z80.py` too (the same scores; per-instruction traces of both cores agree), and Galaga's real 51XX gives
  MAME 0.286's scores.
* **`engine/discover.py`: the jump tables after `rst $28`** end at the smallest entry, which is right where a table's
  entries are routines after it (Donkey Kong) but cut Zaxxon's tables short: $2C38's two entries and $090C's 24
  (entries 1-3 are code just after the table).  `discover(..., rst28_forward=True)` lets only entries after the table
  end it, and `rst28_counts` gives a table's length where the code knows it (Zaxxon's gen.py; the four handlers
  that were untranslated were reached in cuts 1, 61, 94, 106 and 141).
* **Bubble Bobble** (four): the main CPU's `ld hl,T / call $0DA7 / ex de,hl / jp (hl)` dispatch tables were not
  followed, so their handlers were missing (gen.py `dispatch_tables`, discovery repeated until nothing new turns up;
  the tile cache's first part now exceeds the cache, `TC_TAIL`); indirect reads in code no coverage run reached skip
  the window guard (now every read outside the covered code checks it); two VRAM writers without marks (the code
  entry's texts at $1D0A / $1D0E and the 2x2 block at $632E-$6346); `bb_snd_put` saved d1's low word only and so lost
  BC' (the high word, since `exx` is `swap`).
* **Frogger** (two): the 2x2 block writer at $0A05-$0A15 had no tile marks (no coverage run reached it; gen.py
  `STATIC_WRITES`), and six of the sound board's command handlers were untranslated (the table at $01A7, 25 entries;
  sound.s left its translation at $06EB).
* **Lady Bug**: three stores into colour RAM without marks ($310F, $318E, $3190: covered code, addresses no seed
  wrote; gen.py `STATIC_WRITES`), and in level 13 a routine no seed ran ($08FB: the bonus value at $D1F0 / $D210).
* **Mr. Do!**: at scene 27's end a protection read no seed ran (`ld a,($9803)` at $7729, the ROM byte at HL: gen.py
  translated only the sites the coverage read; now every one), and its routine's video RAM stores had no marks.
* **Video RAM stores in code no seed ran** (Lady Bug, Mr. Do!; a scan found such stores in Galaxian, Scramble,
  Frogger, Zaxxon and Kung-Fu Master too): a port's tile marks came only from the coverage's (pc, address) writes.
  `discover.uncovered_writes(code, covered, lo, hi)` adds every store of uncovered code (through a register: marked
  whatever the address, the mark routines mask it; static: if it is video RAM; block moves: all), now in all seven.
* **The references' schedules**: the WolfMAME 0.104-0.106 recordings need the old core's and scheduler's R and VBLANK
  timing for games that read `ld a,r` (Kung-Fu Master's model was found by trying; Moon Patrol's and Scramble's were
  not); Lady Bug's 0.185 recording needs that version's 60 Hz screen and 2,500 us VBLANK (0.286: 60.115 Hz from the
  raw parameters); Gauntlet's m68kmame charges no cycles per shifted bit (0.286's source: 2 a bit).  The 0.286 source
  stays the ports' reference; the differences are in the ports' READMEs.
* **The Capcom Z80 boards in their recordings' MAME** (1942, 1943, Commando, Gun.Smoke): each reference follows its
  recording to the listed score only in that MAME's schedule to the attosecond: vertical blank n at n * 10**18 // 60
  (1942's line 0 sixteen scan times later), a timeslice ends at the first instruction end at or past whole cycle t //
  (10**18 // clock), no interrupt right after EI even across a slice's end (`m_after_ei`), and the Z80's registers as
  MAME starts them (SP 0, F = Z, IX = IY = $FFFF; `engine/z80.py` starts at 0 and SP $FFFF, and the interrupt handlers
  push IY unset into RAM).  With them RAM $E000-$EFFF equals WolfMAME 0.169's at every frame end 120-4,119 in all four.
  Commando in whole lines of a 256-line screen ended in a game over at 50,400.  The versions ran these games otherwise
  than MAME 0.286's source (the ports' reference: 3 MHz Z80s, the 262-line interrupt PROM, 1943's i8751 firmware): the
  READMEs say how.
* **ROM window guards** (1942): indirect reads of the banked window in code no coverage seed ran had no guard (gen.py
  now guards every indirect access outside the covered code, as Bubble Bobble's), two covered sites no seed read there
  ($0685, $0687: `docs/window-sites.json`), and `(iy+d)` reads took the guard's address from a data register only while
  IY lives in a2 (1943's gen.py had the same; Gun.Smoke's was right).
* **Code reached only through data**: Commando's `ld hl,$240D / push hl` and three more pushed return points (discovery
  roots now); Gun.Smoke's runs of `ld hl,nn / jr T` stubs that `jp (hl)` reaches through the scripts (gen.py
  `stub_runs`: the whole run of any root in it); and the handlers, routines and stubs 1943's and Gun.Smoke's scripts
  reach through pointers in data.  `engine/marp_coverage.py <game>` runs a port's MAME model through the whole
  recording and lists every pc entered other than by falling through that has no translated code, and every window read
  at a site without the window base; `--write` adds them to `docs/marp-entries.json` (discovery roots) and
  `docs/window-sites.json`.  1943: 414 entries, Gun.Smoke 61; 1942 and Commando none.  Handlers the recordings do not
  reach are still not known statically.
* **Character RAM stores in code no seed ran**: Commando's text writer at $0B8D wrote $D1CE without a mark
  (`uncovered_writes` now, as in the seven above).  1943's snapshot 52 (frame 159,003) wrote $D5C1 from such code;
  there the marks of every uncovered store (541 sites, about 25 KB) do not fit, the fixed code ending 662 bytes before
  its dispatch table's 128 KB reach, so gen.py marks the writers the whole recording ran
  (`docs/marp-text-writers.json`: 9 more than the seeds', $2097-$2293).  The renderer's 128 bytes a frame still find
  what a missing mark leaves.
* **Trojan's `ldir` across the window's end** ($09B7: $07FF bytes from $BC00 in bank 3 on into RAM at $C000): the
  translation copied every byte from the window; it now copies such a block a byte a turn, each from its own side.
  1942's, 1943's and Gun.Smoke's window block moves (`block_win`) can still read past the window's end; no recording
  reached one.

## Adding a game

`engine/marp_cut.py` is the shared driver: a port's `ref/marp_replay.py` defines a `Game` subclass and calls
`main(Game())`, which gives it the `ref` and `cut` commands (the score's wraps, the snapshots saved as they come to
`build/<g>/marp_snaps.npz`, the lock-step loop, `--shift`, `--first` / `--count` for parallel cuts).  The `Game`
supplies:

* `ref(row0)` and `frame(board, row, f)`: the port's MAME-schedule reference (`machine.<Board>.run_frame`) with the
  recording's ports mapped to the board's, the DIP switches from the recording;
* `state(board)`: the score (search RAM for the BCD of a score the game shows; `score_wrap` for a counter that
  wraps), and stage and lives for the progress lines.  Take the player's score, not the high score: from a fresh
  boot they are equal until the first wrap, after which the high score stays (Galaxian's run read $40A8 and stopped
  at 999,930; P1's $40A2 reached the listed 1,769,990);
* `snapshot(board)`: the state to hand over at an idle point (None elsewhere);
* `lockstep(tag, row0)`: the port's `logic_test.py` driver as a class (`SimRunner` boots the sim build) with
  `cut(snap, k)` (RAM, latches, the random state on both sides, the tile marks reset), `step(row)` and `state()`.

Find the shift with short `ref --frames 20000 --snaps ""` runs at shifts 0-2: the right one keeps the expert's game
going.  Report per game: the reference's final score against the listing (and where it leaves the recording if it
does: compare the shifts, the input mapping, the DIP switches, then the reference's timing), the snapshots and frames
cut, and any lock-step difference (that is a translation bug: fix it as with a coverage seed).

`engine/marp_coverage.py <game>` (1942, 1943, Commando, Gun.Smoke) runs the port's MAME model through the whole
recording and lists what the translation lacks: pcs entered other than by falling through that have no code, window
reads at sites without the guard, and (1943) the character RAM's writers; `--write` adds them to the files gen.py reads
(`docs/marp-entries.json`, `docs/window-sites.json`, `docs/marp-text-writers.json`).  The cuts see 600 of every 3,000
frames; this sees all of them.
