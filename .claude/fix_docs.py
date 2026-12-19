import re


def edit(path, pairs):
    """pairs: (old, new) literal, or (re.compile, new) regex"""
    s = open(path, encoding='utf-8', newline='').read()
    for old, new in pairs:
        if hasattr(old, 'sub'):
            s2 = old.sub(lambda m: new, s, count=1)
        else:
            s2 = s.replace(old, new, 1)
        if s2 == s:
            print('NO CHANGE', path, str(old)[:60])
        s = s2
    open(path, 'w', encoding='utf-8', newline='').write(s)


R = lambda p: re.compile(p, re.S)

edit('README.md', [
    (R(r"The experimental ports are not registered and not released:\s+Splatterhouse, Galaga '88, Mr\. HELI and Dragon Spirit have STE programs with their own build, test and bench scripts;\s+Pac-Mania has board and reference work only\."),
     "Juno First and Super Xevious are experimental but registered (and in the release list).  Not registered and not "
     "released: Splatterhouse, Galaga '88, Mr. HELI and Dragon Spirit have STE programs with their own build, test and "
     "bench scripts; Pac-Mania has board and reference work only."),
    (R(r"Double Dragon ©\s+1987\s+Technos Japan\."),
     "Double Dragon © 1987 Technos Japan; Mario Bros. © 1983 and Donkey Kong 3 © 1983 Nintendo; Mikie © 1984, Yie Ar "
     "Kung-Fu © 1985, Super Basketball © 1984, Jail Break © 1986, Juno First © 1983 and Roc'n Rope © 1983 Konami; Dig Dug "
     "© 1982 and Super Xevious © 1984 Namco."),
    ("about 73% speed, ~16 pictures a second", "83-90% speed, 19-31 pictures a second"),
    ("9 seeds x 20000 frames", "9 seeds x 30000 frames"),
])

edit('games/mikie/README.md', [("Status: **Experimental**:", "Status: **Incomplete** (root README):")])
edit('games/digdug/README.md', [
    ("Status: **Experimental / deferred** (root README)", "Status: **Incomplete** (root README)"),
    ("(Hatari 14 MB, the screenshot above:", "(Hatari, the screenshot above:"),
    (R(r"Hatari needs 14 MB for this program \(`--memsize 14`\): the `tools/windows/run.ps1` helper passes `--memsize 4`, so start\s+Hatari directly"),
     "Hatari runs it with 4 MB (`--memsize 4`, what `tools/windows/run.ps1` passes); to record, start Hatari directly"),
])
edit('games/dkong3/README.md', [("**Verification pending** (the logic", "**Incomplete** (root README: the logic")])
edit('games/xevious/README.md', [("Status: **Experimental** (root README)", "Status: **Experimental / deferred** (root README)")])
edit('games/junofrst/README.md', [("Status **Experimental**:", "Status **Experimental / deferred** (root README):")])
edit('games/rocnrope/README.md', [("recorded or PPO play, no full-game run, no sound:", "recorded or PPO play, no full-game run, sound only as register streams (never heard):")])
edit('games/mario/README.md', [
    ("# Mario Bros., Atari STE (in progress)", "# Mario Bros., Atari STE"),
    ("State (2026-11-07):", "Status: **Incomplete** (root README).  State (2026-11-08):"),
    ("(pens come from the 0.248 binary)", "(the pens come from WolfMAME 0.248, a binary; the 0.286 source tree is authoritative, AGENTS.md)"),
    (R(r"speed \(the picture's 113k cycles\), a coverage that reaches the later phases, the `tools/release.py` list\s+and the main README's rows, full-game checks"),
     "speed (the picture's ~96k CPU cycles + ~45k Blitter bus cycles: `tools/profile.py`), a coverage that reaches the later "
     "phases, full-game checks"),
])
edit('docs/porting-guide.md', [("fits (12 ports; not Black Tiger, 1943 or Double Dragon at 0.99-1.26 MB packed)",
                                "fits (all but the largest, e.g. Black Tiger, 1943 and Double Dragon at 0.99-1.26 MB packed; "
                                "release.py says which)")])
edit('tools/release.py', [
    (R(r"Donkey Kong Junior, Pac-Man,\s*\nPooyan, Mr\. Do!, Moon Patrol, Track & Field and Hyper Sports are new: their logic and picture are checked against\s*\nthe reference, their full-game verification is pending\."),
     "Donkey Kong Junior, Pac-Man,\
"
     "Pooyan, Mr. Do!, Moon Patrol, Track & Field and Hyper Sports are new: their logic and picture are checked against\
"
     "the reference, their full-game verification is pending.  Mario Bros., Mikie, Yie Ar Kung-Fu, Super Basketball, Jail\
"
     "Break, Donkey Kong 3, Roc'n Rope, Juno First and Super Xevious are newer still: logic and picture are checked against\
"
     "the reference, their sound was not listened to and they were not played through; Juno First and Super Xevious are slow.\
"
     "Dig Dug (3.66 MB, 18-33 pictures a second) is not in this release."),
])
