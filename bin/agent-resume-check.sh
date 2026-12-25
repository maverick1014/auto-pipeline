#!/usr/bin/env bash
# agent-resume-check.sh — after an auto clear or a compaction: did the session really go on? (resume-reliable)
#
#   agent-resume-check.sh start <terminal handle> <session id> --after clear|compact [--spawned] [--cont] [--why "<text>"]
#   agent-resume-check.sh run   <same arguments>
#
# <terminal handle>: an Orca pane handle, or "terminal:<window id>:<tty>" (a Terminal.app window; tty = ttys<n>). A
# terminal: handle without a valid tty is refused (exit 2). Another tab in that place counts as unreadable.
# start: detached, returns at once; one live check per pane (pid file agent_resume_<handle>.pid in the project's git
# dir). While one lives, a new compaction check is not started; a --cont or --after clear start replaces it (the older
# one is out of date, and only the new one types the continue text). A check that has already said RESUME FAILED and
# only looks on ("<pid> late" in the pid file) is replaced by any new start.
# A human who typed lately is not interrupted: without --cont the second send waits for clear_quiet_min quiet minutes.
# While the auto clear waiter of this session is alive the check types nothing.
# "terminal:" handles only: with AGENT_SESSION_PID set and that process gone, the session ended: nothing is typed.
# run: the check itself, in the foreground (the logic: agent_resume.py).
# --spawned: a task manager (no watch to look for). --cont: first type the continue text at the next idle, empty input
# box. --why: why the auto clear failed, repeated in the RESUME FAILED line.
# Callers: agent-autoclear.sh (after its last step and when it fails), agent-reload.sh (after /clear or /compact) and
# agent-start.sh (every compaction of a task manager or main manager, also when an auto clear is queued).
# AGENT_RESUME_OFF=1: nothing happens. AGENT_RESUME_WINDOW_S (300), AGENT_RESUME_SAMPLE_S (30),
# AGENT_RESUME_LATE_LOOKS (288 looks after a failure, one per window; 0 = none). Missing arguments: usage, exit 2.
# bash 3.2 safe.
set -u

usage() {
  echo "usage: agent-resume-check.sh start|run <handle> <session id> --after clear|compact [--spawned] [--cont] [--why <text>]" >&2
  exit 2
}

MODE=${1:-}
case "$MODE" in start|run) shift;; *) usage;; esac
[ $# -ge 4 ] && [ -n "$1" ] && [ -n "$2" ] || usage
H=$1; SID=$2; shift 2
case "$H" in
  terminal:*) [[ $H =~ ^terminal:[0-9]+:ttys[0-9]+$ ]] \
    || { echo "agent-resume-check.sh: a Terminal handle is terminal:<window id>:<tty>: $H" >&2; exit 2; };;
esac
AFTER=""; CONT=0
REST=()
while [ $# -gt 0 ]; do
  case "$1" in
    --after) [ $# -ge 2 ] || usage; AFTER=$2; REST+=("$1" "$2"); shift 2;;
    --why) [ $# -ge 2 ] || usage; REST+=("$1" "$2"); shift 2;;
    --spawned) REST+=("$1"); shift;;
    --cont) CONT=1; REST+=("$1"); shift;;
    *) usage;;
  esac
done
case "$AFTER" in clear|compact) ;; *) usage;; esac
[ "${AGENT_RESUME_OFF:-}" = 1 ] && exit 0

case "$0" in */*) _d=${0%/*}; [ -n "$_d" ] || _d=/;; *) _d=.;; esac
SELF_DIR=$(cd "$_d" 2>/dev/null && pwd -P)
. "$SELF_DIR/agent-roots.sh"
roots_read "$PWD"
mkdir -p "$PROJECT_GITDIR" 2>/dev/null || true
KEY=${H//[^A-Za-z0-9._-]/_}
PIDF="$PROJECT_GITDIR/agent_resume_$KEY.pid"

alive() {   # alive <pid>: a live resume check
  case "$1" in ''|*[!0-9]*) return 1;; esac
  kill -0 "$1" 2>/dev/null || return 1
  case "$(ps -o args= -p "$1" 2>/dev/null)" in *agent-resume-check*|*agent_resume.py*) return 0;; esac
  return 1
}

if [ "$MODE" = run ]; then
  # this process is the check of the pane now (exec keeps the pid)
  printf '%s\n' "$$" > "$PIDF" 2>/dev/null || true
  exec python3 "$SELF_DIR/agent_resume.py" run "$H" "$SID" "${REST[@]}" --state "$STATE_DIR/agent_state.txt" \
    --gitdir "$PROJECT_GITDIR" --root "$PROJECT_ROOT" --plugin "$PLUGIN_ROOT" --pidfile "$PIDF"
fi

old=""; phase=""
[ -f "$PIDF" ] && read -r old phase < "$PIDF"
if alive "$old"; then
  if [ "$CONT" = 0 ] && [ "$AFTER" = compact ] && [ "$phase" != late ]; then echo "RESUME CHECK: already running"; exit 0; fi
  kill "$old" 2>/dev/null
fi
# `run` execs python, so the pid stays the one written here
pid=$( ( nohup "$SELF_DIR/agent-resume-check.sh" run "$H" "$SID" "${REST[@]}" </dev/null >/dev/null 2>&1 & echo $! ) 2>/dev/null )
[ -n "$pid" ] || { echo "RESUME CHECK: could not start" >&2; exit 1; }
printf '%s\n' "$pid" > "$PIDF" 2>/dev/null || { echo "RESUME CHECK: could not write the pid file" >&2; exit 1; }
exit 0
