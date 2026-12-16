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
   (Time Pilot ~25-50 frames a second): run it once and keep snapshots.
2. **Cut and compare** (Time Pilot, `games/timeplt/ref/marp_replay.py`): at snapshots of test 1 where the
   foreground is idle at VBLANK, the snapshot's RAM goes into the port's schedule reference and the translated
   program (Musashi), both booted together so their registers agree, and they run in lock-step for some hundred
   frames with the recording's inputs, compared as the port's `logic_test.py` compares.  The port's own schedule
   leaves the recorded game after a few frames (tasks in zero time, its own random numbers), so each cut tests the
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
| Time Pilot | 2026-11-04: to the end, 903,700 on the six-digit counter (2,903,700 with two wraps: the listing's score) | `ref/marp_replay.py cut`: the first 5 snapshots (stages 1-2), 3,000 frames exact; the whole game to follow | - |
| Donkey Kong | 2026-12-15: to the end, level 22, 1,206,800 (the listing's), in the recording MAME's 60 Hz frame of 51,200 cycles (MAME 0.286's source, 50,688, leaves it in stage 1) | 232 snapshots, 139,200 frames exact (levels 1-22) | - |
| Donkey Kong Jr. | 2026-12-15: to the end, level 22, 1,323,200 (the listing's), Donkey Kong's schedule | 244 snapshots, 146,332 frames exact (levels 1-22), after one translation fix (`rst $28` table `$1648`: 7 entries, `$5E26` is code) | - |
| Pac-Man (puckman) | 2026-12-15: to the end, level 256, 3,333,360 (the listing's); RAM equal to MAME 0.286's playback at frames 50,000-250,000 | 471 snapshots, 282,600 frames exact (levels 1-256) | - |
| Mario | 2026-12-16: leaves it in phase 2 (4,830 by frame 3,040; equal to MAME 0.286, which leaves it the same way); 41 schedule variants, the best 20,930; the frame is not located (0.131's Z80 and DMA timing) | 5 snapshots, 3,000 frames exact | - |
| Donkey Kong 3 | 2026-12-16: follows stage 1, the game over at about frame 6,200 with 25,400 (MAME 0.286: 40,700); 40,000 of 2,440,632 frames run; the frame is not located | 13 snapshots, 7,800 frames exact | - |
| Galaga | 2026-12-16: does not follow (real 51XX; MAME 0.286 neither); with 0.183's simulated 51XX 39,590; the frame is not located | - (no lock-step driver) | - |
| the others | not yet | not yet | - |

## Adding a game

Copy `games/timeplt/ref/marp_replay.py`: `run_ref` needs the port's MAME-schedule reference (`machine.<Board>`
`run_frame`), the input ports of the recording mapped to the board's (and the DIP switches from the recording), the
score's RAM address (search for the BCD of a score the game shows), and the idle test for the snapshots; `Lockstep`
is the port's `logic_test.py` driver as a class with `cut` (RAM, latches, the random state on both sides, the tile
marks reset) and `step`.  Report per game: the reference's final score against the listing (and where it leaves the
recording if it does: compare the shifts, the input mapping, the DIP switches, then the reference's timing), the
snapshots and frames cut, and any lock-step difference (that is a translation bug: fix it as with a coverage seed).
