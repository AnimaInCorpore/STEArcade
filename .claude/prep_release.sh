#!/bin/bash
# Make every registered port buildable (coverage regenerated where missing), logging per game to .claude/prep/<game>.log
cd /c/Arbeit/STEArcade
mkdir -p .claude/prep
GAMES=$(python -c "import sys; sys.path.insert(0,'.'); import port; print(' '.join(port.GAMES))")
for g in $GAMES; do
  log=.claude/prep/$g.log
  if python port.py build $g > $log 2>&1; then
    echo "$g: build ok" >> .claude/prep/summary.txt
    continue
  fi
  if grep -q "no coverage" $log; then
    echo "$g: coverage missing, running cover" >> .claude/prep/summary.txt
    python port.py cover $g > .claude/prep/$g.cover.log 2>&1
    echo "$g: cover exit $?" >> .claude/prep/summary.txt
    if python port.py build $g >> $log 2>&1; then
      echo "$g: build ok after cover" >> .claude/prep/summary.txt
    else
      echo "$g: BUILD FAILED after cover" >> .claude/prep/summary.txt
    fi
  else
    echo "$g: BUILD FAILED (not coverage)" >> .claude/prep/summary.txt
  fi
done
echo "ALL DONE" >> .claude/prep/summary.txt
