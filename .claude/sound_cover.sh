#!/bin/bash
cd /c/Arbeit/STEArcade
for g in trackfld hyperspt; do
  for s in 1 2 3 4 5 6 7 8 9 10 11 12 101 102 103; do
    echo "$g $s"
  done
done | xargs -P 8 -L 1 bash -c 'python games/trackfld/ref/cover_sound.py $0 $1 20000 > .claude/prep/snd_$0_$1.log 2>&1; echo "$0 $1 exit $?" >> .claude/prep/sound_summary.txt'
for g in trackfld hyperspt; do
  python port.py build $g > .claude/prep/$g.log2 2>&1 && echo "$g: build ok after sound cover" >> .claude/prep/sound_summary.txt || echo "$g: BUILD FAILED after sound cover" >> .claude/prep/sound_summary.txt
done
echo "SOUND DONE" >> .claude/prep/sound_summary.txt
