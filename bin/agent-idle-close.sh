#!/usr/bin/env bash
# agent-idle-close.sh <state dir> <project root> <session pid> — the end of an idle main manager's close (manager-on-demand,
# rules/context.md). Run by the waiter of agent-reload.sh AFTER it typed /exit: it waits for the session pid to end
# (AGENT_IDLE_EXIT_WAIT seconds, default 60), then releases the seat (agent-start.sh --release with CLAUDE_PID=<pid>), and only
# then writes the state line "MANAGER CLOSED idle: resume with ...". When the session did not end or the release failed it
# writes "MANAGER CLOSE cancelled: <why>" instead (the manager, if alive, goes on). Exit 0 closed, 1 cancelled, 2 usage.
set -u
[ $# -eq 3 ] || { echo "usage: agent-idle-close.sh <state dir> <project root> <session pid>" >&2; exit 2; }
STATE_DIR=$1; ROOT=$2; PID=$3
case "$0" in */*) _d=${0%/*}; [ -n "$_d" ] || _d=/;; *) _d=.;; esac
SELF_DIR=$(cd "$_d" 2>/dev/null && pwd -P) || exit 1
note() { ( cd "$STATE_DIR" 2>/dev/null && "$SELF_DIR/agent-file.sh" state add "$1" ) >/dev/null 2>&1 </dev/null; }
cancel() { note "MANAGER CLOSE cancelled: $1"; echo "IDLE CLOSE: cancelled: $1"; exit 1; }
case "$PID" in ''|*[!0-9]*) cancel "no session pid, seat kept";; esac
W=${AGENT_IDLE_EXIT_WAIT:-60}; case "$W" in ''|*[!0-9]*) W=60;; esac
i=0
while kill -0 "$PID" 2>/dev/null && [ "$i" -lt $((W * 5)) ]; do sleep 0.2; i=$((i + 1)); done
if kill -0 "$PID" 2>/dev/null; then cancel "the session (pid $PID) did not end after /exit"; fi
GD=$( cd "$ROOT" 2>/dev/null && git rev-parse --path-format=absolute --git-common-dir 2>/dev/null ) || GD=""
holder=""; [ -f "$GD/agent_main.lock" ] && read -r holder _ < "$GD/agent_main.lock" 2>/dev/null
taken=""
if [ "$holder" = "$PID" ]; then   # the seat is still ours: release it; another holder or none = nothing to release
  out=$( cd "$ROOT" 2>/dev/null && CLAUDE_PID=$PID "$SELF_DIR/agent-start.sh" --release 2>&1 </dev/null ) || {
    now=""; [ -f "$GD/agent_main.lock" ] && read -r now _ < "$GD/agent_main.lock" 2>/dev/null
    if [ -n "$now" ] && [ "$now" != "$PID" ]; then taken=$now; else cancel "the seat was not released: ${out%%$'\n'*}"; fi
  }
elif [ -n "$holder" ]; then taken=$holder
fi
if [ -n "$taken" ]; then
  note "MANAGER CLOSED (seat already taken by $taken): resume with agent-ceo.sh open-manager $ROOT or the next start; it reads this file and continues"
  echo "IDLE CLOSE: closed, seat already taken by $taken"; exit 0
fi
note "MANAGER CLOSED idle: resume with agent-ceo.sh open-manager $ROOT (the CEO, a dispatch) or the next start; it reads this file and continues"
echo "IDLE CLOSE: closed, seat released"
exit 0
