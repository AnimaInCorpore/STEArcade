#!/bin/bash
cd /c/Arbeit/STEArcade
S=.claude/prep/summary2.txt
(for s in 7 10 11 12; do echo $s; done | xargs -P 4 -L 1 bash -c 'python games/mrdo/ref/pens.py $0 > .claude/prep/mrdo_pens_$0.log 2>&1; echo "mrdo pens $0 exit $?" >> .claude/prep/summary2.txt') &
python port.py cover yiear > .claude/prep/yiear.cover.log 2>&1
echo "yiear cover exit $?" >> $S
wait
for g in mrdo yiear; do
  python port.py build $g > .claude/prep/$g.log3 2>&1 && echo "$g: build ok" >> $S || echo "$g: BUILD FAILED" >> $S
done
echo "PREP2 DONE" >> $S
