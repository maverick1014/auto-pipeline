#!/bin/bash
# temp: 8 parallel runs of one test + 4 cpu hogs; usage: zz_load.sh <module.Class.test>
cd "$(dirname "$0")" || exit 2
for i in $(seq 1 16); do python3 -c "
import time
e = time.time() + 120
while time.time() < e: pass" & done
pids=""
for i in $(seq 1 24); do python3 -m unittest "$1" >/tmp/lwl_$i.log 2>&1 & pids="$pids $!"; done
f=0; for p in $pids; do wait $p || f=$((f+1)); done
echo "FAILED RUNS: $f of 24"
tail -n 12 /tmp/lwl_1.log
tail -qn 3 /tmp/lwl_*.log | grep -E "FAIL|OK" | sort | uniq -c
kill $(jobs -p) 2>/dev/null
