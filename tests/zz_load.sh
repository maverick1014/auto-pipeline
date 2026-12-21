#!/bin/bash
# usage: load.sh <module.Class.test>; 8 parallel runs + 4 cpu hogs, run from the repo root
cd "$(dirname "$0")" || exit 2
for i in 1 2 3 4; do (timeout 100 python3 -c "while True: pass" &); done
pids=""
for i in 1 2 3 4 5 6 7 8; do python3 -m unittest "$1" >/tmp/lwl_$i.log 2>&1 & pids="$pids $!"; done
f=0; for p in $pids; do wait $p || f=$((f+1)); done
echo "FAILED RUNS: $f of 8"
tail -n 6 /tmp/lwl_*.log | grep -E "FAIL|Error|OK" | sort | uniq -c
