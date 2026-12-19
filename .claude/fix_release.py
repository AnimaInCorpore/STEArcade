import re, sys
sys.path.insert(0, '.')
import port
p = 'tools/release.py'
s = open(p, encoding='utf-8', newline='').read()
nl = '\r\n' if '\r\n' in s else '\n'
m = re.search(r'^GAMES = \[\r?\n', s, re.M)
a = m.end()
b = re.compile(r'^\]\r?$', re.M).search(s, a).start()
body = s[a:b]
parts = [x for x in re.split(r'(?m)^(?=    \(")', body) if x.strip()]
ents = {re.match(r'    \("([^"]+)"', x).group(1): x for x in parts}
BS = chr(92)


def entry(g, prg, title, state, buttons):
    def lit(t):
        lines = t.split('\n')
        out = []
        for i, l in enumerate(lines):
            end = (BS + 'n') if i < len(lines) - 1 else ''
            out.append('     "' + l + end + '"')
        return nl.join(out)
    return ('    ("%s", "%s", "%s",' % (g, prg, title) + nl + lit(state) + ',' + nl + lit(buttons) + '),' + nl)


ents['dkong3'] = entry('dkong3', 'DKONG3.PRG', 'Donkey Kong 3 (Nintendo 1983)',
    "work in progress: about 84% of the arcade's speed and 27 pictures a second (Hatari); exact logic, picture\n"
    "  and sprites; the sound as recordings of MAME on the DMA (not listened to)",
    "move: the arrows, joystick, pad D-pad.  fire: Space, Control, joystick fire, pad A / C.  coins: 5 / 6,\n"
    "  start: 1 / 2.")
ents['xevious'] = entry('xevious', 'XEVIOUS.PRG', 'Super Xevious (Namco 1984)',
    "experimental: slow (about 22 arcade frames a second, a few pictures a second in Hatari); exact logic\n"
    "  (three Z80s) and picture; the explosion noise only",
    "move: the arrows, joystick, pad D-pad.  zapper: Space, Control, fire, pad A / C.  blaster (bomb): Alternate,\n"
    "  pad B.  coin 5, start 1 / 2.")
ents['junofrst'] = entry('junofrst', 'JUNOFRST.PRG', 'Juno First (Konami 1983)',
    "experimental: about 61% of the arcade's speed, 8 pictures a second (Hatari); exact logic and picture\n"
    "  (224 x 256, the screen turned as the arcade's); sound (YM + DMA effects), not compared with the arcade's audio",
    "Left / Right / Up / Down, the joystick or a pad move the ship; Space, Control, Z or the stick's fire shoot\n"
    "  (X: the second button).  5 / 6 coin, 1 / 2 start.")
ents['rocnrope'] = entry('rocnrope', 'ROCNROPE.PRG', "Roc'n Rope (Konami 1983)",
    "work in progress: the arcade's logic exact, the 224 x 256 picture in 16 colours; sound (the sound Z80\n"
    "  translated, two AYs); later stages not reached",
    "left / right / up / down: the arrows, joystick, pad.  Button 1 (Space, Z, fire, pad A / C), button 2\n"
    "  (Control, X, pad B).  1/2 start, 5/6 coins.")
order = [g for g in port.GAMES if g not in ('rtype', 'digdug')]
s = s[:a] + ''.join(ents[g] for g in order) + s[b:]
open(p, 'w', encoding='utf-8', newline='').write(s)
