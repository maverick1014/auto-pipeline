#!/usr/bin/env bash
# agent-idle-close.sh <state dir> <project root> <session pid> — the close of an idle main manager (manager-on-demand,
# rules/context.md): one state line "MANAGER CLOSED idle: resume with ...", then the main manager lock is released
# cleanly (agent-start.sh --release as that session's pid), so the next start takes the seat. Called by the waiter of
# agent-reload.sh right before it types /exit (Orca) and by agent-context.sh (plain). Exit 0 closed, 1 not released
# (the line it printed says why; nothing was typed). Never asks anything.
set -u
[ $# -eq 3 ] || { echo "usage: agent-idle-close.sh <state dir> <project root> <session pid>" >&2; exit 2; }
STATE_DIR=$1; ROOT=$2; PID=$3
case "$PID" in ''|*[!0-9]*) echo "IDLE CLOSE: no session pid, lock kept"; exit 1;; esac
case "$0" in */*) _d=${0%/*}; [ -n "$_d" ] || _d=/;; *) _d=.;; esac
SELF_DIR=$(cd "$_d" 2>/dev/null && pwd -P) || exit 1
( cd "$STATE_DIR" 2>/dev/null && "$SELF_DIR/agent-file.sh" state add "MANAGER CLOSED idle: resume with agent-ceo.sh open-manager $ROOT (the CEO, a dispatch) or the next start; it reads this file and continues" ) >/dev/null 2>&1 </dev/null \
  || { echo "IDLE CLOSE: the state line could not be written, lock kept"; exit 1; }
out=$( cd "$ROOT" 2>/dev/null && CLAUDE_PID=$PID "$SELF_DIR/agent-start.sh" --release 2>&1 </dev/null ) || { echo "IDLE CLOSE: lock not released: ${out%%$'\n'*}"; exit 1; }
echo "IDLE CLOSE: closed, seat released"
exit 0
