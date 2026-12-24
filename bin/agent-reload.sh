#!/usr/bin/env bash
# agent-reload.sh — a session types /reload-plugins into its own Orca pane at its next idle point.
#
#   agent-reload.sh self        start one detached waiter for this pane ($ORCA_TERMINAL_HANDLE), return at once
#                               exit 0: a waiter runs (prints "RELOAD: already waiting" when one lived already)
#                               exit 1: not in an Orca pane (no handle, no `orca`): "RELOAD: not in an Orca pane: type /reload-plugins"
#   agent-reload.sh self --text /clear|/compact   the same waiter typing that text instead (the context guard,
#                               agent-context.sh) or /exit (the idle close of a main manager with a live CEO: it first
#                               runs agent-idle-close.sh, state line + lock release, and types /exit only when that worked);
#                               its own pid file, so a reload waiter and a clear waiter never block each other
#   agent-reload.sh run <h> [--text <t>]   the waiter itself (started by self; not for hands)
#
# The waiter: `orca terminal wait --for tui-idle`, then `orca terminal read`; it sends only when the input box is a
# lone prompt mark between two rules (the human types nothing, no menu, no permission dialog, no queued text). Anything
# else, an unreadable tail too: no send, wait AGENT_RELOAD_SLEEP s (30), try again, give up after AGENT_RELOAD_TRIES
# tries (120 = 60 min) with one log line. After the send it reads the pane for "Reloaded:".
# After a sent /clear or /compact of a task manager or main manager it starts agent-resume-check.sh --cont, which types
# the continue text and checks that the session went on (never for /exit, /reload-plugins, a worker or a deputy).
# With AGENT_RELOAD_ONLY_IF_STALE=1 (the hook) it sends only while this plugin copy is still older than the newest one.
#
# Files in the project's git dir: agent_reload_<handle>.pid (the waiter), agent_reload.log (one line per event),
# agent_stale_<session id>.reload (the version a reload was sent for, or "fail" and the reason when the waiter ended
# without a send; agent-version.sh hook reads it and tells the human once).
# Knobs for tests: AGENT_RELOAD_SETTLE (5 s before the first wait), AGENT_RELOAD_TRIES, AGENT_RELOAD_SLEEP, AGENT_RELOAD_CONFIRM_SLEEP (3), AGENT_RELOAD_WAIT_MS.
# Spec: requirements/auto-reload-plugins.md. bash 3.2 safe.
set -u

case "$0" in */*) _d=${0%/*}; [ -n "$_d" ] || _d=/;; *) _d=.;; esac
SELF_DIR=$(cd "$_d" 2>/dev/null && pwd -P)

TRIES=${AGENT_RELOAD_TRIES:-120}
SLEEP=${AGENT_RELOAD_SLEEP:-30}
CONFIRM_SLEEP=${AGENT_RELOAD_CONFIRM_SLEEP:-3}
WAIT_MS=${AGENT_RELOAD_WAIT_MS:-3600000}
case "$TRIES" in ''|*[!0-9]*) TRIES=120;; esac
case "$WAIT_MS" in ''|*[!0-9]*) WAIT_MS=3600000;; esac

usage() { echo "usage: agent-reload.sh self" >&2; exit 2; }

gitdir_find() {
  if [ -n "${AGENT_RELOAD_GITDIR:-}" ]; then GITDIR=$AGENT_RELOAD_GITDIR; return 0; fi
  . "$SELF_DIR/agent-roots.sh" || return 1
  roots_read "$PWD" || return 1
  GITDIR=$PROJECT_GITDIR
  [ -n "$GITDIR" ]
}

alive() {   # alive <pid>: a live agent-reload.sh
  case "$1" in ''|*[!0-9]*) return 1;; esac
  kill -0 "$1" 2>/dev/null || return 1
  case "$(ps -o args= -p "$1" 2>/dev/null)" in *agent-reload*) return 0;; esac
  return 1
}

# ---------------------------------------------------------------- self

# text_arg <args...>: sets TEXT (default /reload-plugins) and SUF (pid file suffix); only the three known texts
TEXT=/reload-plugins; SUF=""
text_arg() {
  TEXT=/reload-plugins; SUF=""
  [ "${1:-}" = "--text" ] || return 0
  case "${2:-}" in
    /clear) TEXT=/clear; SUF=.clear;;
    /compact) TEXT=/compact; SUF=.compact;;
    /exit) TEXT=/exit; SUF=.exit;;
    /reload-plugins) ;;
    *) usage;;
  esac
}

cmd_self() {
  text_arg "$@"
  local H=${ORCA_TERMINAL_HANDLE:-} key pf pid
  H=${H//[[:space:]]/}
  if [ -z "$H" ] || ! command -v orca >/dev/null 2>&1; then
    echo "RELOAD: not in an Orca pane: type $TEXT"; exit 1
  fi
  if ! gitdir_find; then
    echo "RELOAD: no project git dir: type $TEXT"; exit 1
  fi
  mkdir -p "$GITDIR" 2>/dev/null
  key=${H//[^A-Za-z0-9._-]/_}
  pf="$GITDIR/agent_reload_$key$SUF.pid"
  if [ -f "$pf" ] && alive "$(head -1 "$pf" 2>/dev/null)"; then
    echo "RELOAD: already waiting"; exit 0
  fi
  pid=$( ( AGENT_RELOAD_GITDIR="$GITDIR" nohup "$SELF_DIR/agent-reload.sh" run "$H" ${SUF:+--text "$TEXT"} </dev/null >/dev/null 2>&1 & echo $! ) 2>/dev/null )
  [ -n "$pid" ] || { echo "RELOAD: could not start the waiter: type $TEXT"; exit 1; }
  if ! printf '%s\n' "$pid" > "$pf" 2>/dev/null; then
    kill "$pid" 2>/dev/null
    echo "RELOAD: could not write the pid file: type $TEXT"; exit 1
  fi
  # keep the log small: one line per event, never grows without end
  local lf="$GITDIR/agent_reload.log"
  if [ -f "$lf" ] && [ "$(wc -l < "$lf" 2>/dev/null | tr -d ' ')" -gt 200 ] 2>/dev/null; then
    tail -n 100 "$lf" > "$lf.tmp" 2>/dev/null && mv "$lf.tmp" "$lf" 2>/dev/null
  fi
  echo "RELOAD: waiting for the next idle point"
  exit 0
}

# ---------------------------------------------------------------- the waiter

CHILD=""; TMPO=""; PF=""; LOGF=""; KEY=""; OUT=""

log() { printf '%s %s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$KEY" "$1" >> "$LOGF" 2>/dev/null; }

cleanup() {
  [ -n "$CHILD" ] && kill "$CHILD" 2>/dev/null
  [ -n "$TMPO" ] && rm -f "${TMPO:?}"
  if [ -n "$PF" ] && [ "$(head -1 "$PF" 2>/dev/null)" = "$$" ]; then rm -f "${PF:?}"; fi
}

# bg <cmd...>: run in the background and wait, so a signal ends the waiter at once; rc = the command's, OUT = its output
bg() {
  "$@" >"$TMPO" 2>&1 </dev/null &
  CHILD=$!
  wait "$CHILD"; local rc=$?
  CHILD=""
  OUT=$(cat "$TMPO" 2>/dev/null)
  return $rc
}

errcode() {   # the error code of an orca JSON answer, else its first line
  python3 -I -c '
import json, sys
raw = sys.stdin.read()
try:
    j = json.loads(raw)
    e = j.get("error")
    c = e.get("code") if isinstance(e, dict) else e
    if not c:
        c = ((j.get("result") or {}).get("wait") or {}).get("blockedReason")
    print(c or "error")
except Exception:
    print((raw.strip().splitlines() or ["error"])[0][:60])
' 2>/dev/null || echo error
}

# box_state: empty | text | none | ERR for the last prompt-mark line of the pane tail (JSON on stdin).
# "empty" only for a lone mark with a rule line right above and right below, no composer draft (Orca moves the
# human's typed text into result.terminal.draft, out of the tail), and source "screen" (a missing or other source: no send).
box_state() {
  python3 -I -c '
import json, sys
try:
    d = json.loads(sys.stdin.read())
    t = d["result"]["terminal"]["tail"]
except Exception:
    print("ERR"); sys.exit(0)
if isinstance(t, str):
    t = t.split("\n")
if not isinstance(t, list):
    print("ERR"); sys.exit(0)
term = d["result"]["terminal"]
src = term.get("source")
if src != "screen":
    print("ERR"); sys.exit(0)
draft = term.get("draft")
if draft is not None and draft != "":
    print("text"); sys.exit(0)
last = None
for i, l in enumerate(t):
    if isinstance(l, str) and l.startswith("❯"):
        last = i
if last is None:
    print("none")
elif last == 0 or last + 1 >= len(t) or not t[last - 1].startswith("─") or not t[last + 1].startswith("─"):
    print("text")
else:
    print("empty" if t[last][1:].replace(" ", " ").strip() == "" else "text")
' 2>/dev/null || echo ERR
}

# idle_yes: yes when the wait answer says result.wait.satisfied is true (JSON on stdin), else no
idle_yes() {
  python3 -I -c '
import json, sys
try:
    print("yes" if json.loads(sys.stdin.read())["result"]["wait"]["satisfied"] is True else "no")
except Exception:
    print("no")
' 2>/dev/null || echo no
}

# fail_mark <short reason>: the waiter ends without a send; the hook tells the human once at the next prompt
SENT=0
fail_mark() {
  [ "$SENT" = 0 ] || return 0   # once the send went out, a later end never overwrites the sent marker
  local sid=${AGENT_RELOAD_SID:-${CLAUDE_CODE_SESSION_ID:-}}
  case "$sid" in ''|*[!A-Za-z0-9._-]*) return 0;; esac
  if [ "$TEXT" = /exit ]; then   # the idle close: nothing was released before the send, nothing to undo; the next Stop decides again
    python3 "$SELF_DIR/agent_context.py" fail "$GITDIR" "$sid" "IDLE CLOSE: /exit not sent ($1); the manager stays open, nothing is released" >/dev/null 2>&1 </dev/null
    return 0
  fi
  if [ "$TEXT" != /reload-plugins ]; then   # the context guard: its own marker, the next Stop hook says it once; never the reload marker
    python3 "$SELF_DIR/agent_context.py" fail "$GITDIR" "$sid" "CONTEXT: $TEXT not sent ($1): type $TEXT (or /compact) at a quiet point" >/dev/null 2>&1 </dev/null
    return 0
  fi
  printf 'fail\n%s\n' "$1" > "$GITDIR/agent_stale_$sid.reload" 2>/dev/null
  return 0
}

# ctx_hold: for /clear and /compact only; empty = may send, else why not (printed). Checked right before the send:
# an owner question open (own store, a CEO: every repo), an agent this session launched still running, a human who typed
# inside clear_quiet_min minutes (agent-owner-order.sh human-quiet, the way agent-autoclear.sh waits; unknown = wait,
# except a task manager).
ctx_hold() {
  local why qm rc sid=${AGENT_RELOAD_SID:-${CLAUDE_CODE_SESSION_ID:-}}
  # fail closed: a failed or empty answer holds
  why=$(python3 "$SELF_DIR/agent_context.py" hold "$GITDIR" "${AGENT_CONTEXT_STATE_DIR:-$PWD}" "$sid" "${AGENT_CONTEXT_ME:-}" "${AGENT_CONTEXT_ROOT:-$PWD}" "${AGENT_CONTEXT_TRANSCRIPT:-}" "${AGENT_CONTEXT_QUEUED:-}" "$TEXT" 2>/dev/null </dev/null) || why="the hold check failed"
  [ -n "$why" ] || why="the hold check failed"
  [ "$why" = ok ] || { printf '%s' "$why"; return 0; }
  if [ "$TEXT" = /clear ]; then   # an open /goal (or one that cannot be read) blocks every /clear (owner 2026-12-18)
    "$SELF_DIR/agent-owner-order.sh" goal-open --session "$sid" --repo "${AGENT_CONTEXT_ROOT:-$PWD}" >/dev/null 2>&1 </dev/null; rc=$?
    [ "$rc" = 1 ] || { printf 'this chat has an open /goal'; return 0; }
  fi
  qm=$(python3 "$SELF_DIR/agent_conf.py" get clear_quiet_min 2>/dev/null </dev/null) || qm=""
  qm=$(printf '%s' "${qm%% (from *}" | tr -d '[:space:]')
  case "$qm" in ''|*[!0-9]*) qm=30;; esac
  if [ "$TEXT" = /exit ] && [ "$qm" -lt 10 ]; then qm=10; fi   # the idle close never closes on a quiet shorter than 10 minutes
  [ "$qm" -gt 0 ] || return 0
  "$SELF_DIR/agent-owner-order.sh" human-quiet --session "$sid" --minutes "$qm" --repo "${AGENT_CONTEXT_ROOT:-$PWD}" >/dev/null 2>&1 </dev/null; rc=$?
  case $rc in
    0) ;;
    1) printf 'a human typed within %s minutes' "$qm";;
    *) [ -n "${AGENT_ROLE:-}" ] || printf 'the transcript cannot be read';;
  esac
  return 0
}

# resume_check <handle>: after /clear or /compact nothing else types a continue text (resume-reliable)
resume_check() {
  [ "${AGENT_RESUME_OFF:-}" != 1 ] || return 0
  (
    cd "${AGENT_CONTEXT_STATE_DIR:-$PWD}" 2>/dev/null || exit 0
    . "$SELF_DIR/agent-roots.sh" || exit 0
    roots_read "$PWD" || exit 0
    SID=${AGENT_RELOAD_SID:-${CLAUDE_CODE_SESSION_ID:-}}
    [ -n "$SID" ] || exit 0
    [ -z "${AGENT_CONTEXT_ME:-}" ] || CLAUDE_PID=$AGENT_CONTEXT_ME
    role_read
    case "${AGENT_ROLE:-}" in
      task-manager) flag=--spawned;;
      "") case "$role" in main|takeover) flag="";; *) flag=--spawned;; esac;;   # a Helper has no watch to restart
      *) exit 0;;
    esac
    after=${TEXT#/}
    "$SELF_DIR/agent-resume-check.sh" start "$1" "$SID" --after "$after" --cont $flag
  ) >/dev/null 2>&1 </dev/null
  return 0
}

cmd_run() {
  local H=${1:-} tries=0 st="" code newest sid i why HOLD=""
  [ -n "$H" ] || usage
  shift
  text_arg "$@"
  gitdir_find || exit 0
  KEY=${H//[^A-Za-z0-9._-]/_}
  PF="$GITDIR/agent_reload_$KEY$SUF.pid"
  LOGF="$GITDIR/agent_reload.log"
  TMPO="${TMPDIR:-/tmp}/agent_reload_$$.out"
  trap cleanup EXIT
  trap 'trap - TERM INT HUP; [ -n "$PF" ] && [ "$(head -1 "$PF" 2>/dev/null)" = "$$" ] && fail_mark "waiter stopped"; cleanup; exit 143' TERM INT HUP
  # self writes this pid into the pid file; wait for that (at most 2 s), so an early end cleans up after itself
  i=0
  while [ "$i" -lt 100 ] && [ "$(head -1 "$PF" 2>/dev/null)" != "$$" ]; do
    sleep 0.02; i=$((i + 1))
  done
  if [ "$(head -1 "$PF" 2>/dev/null)" != "$$" ]; then
    # not ours: when no live agent-reload owns the pid file, nobody waits; say so
    alive "$(head -1 "$PF" 2>/dev/null)" || { log "waiter could not take the pid file, no send"; fail_mark "waiter could not start"; }
    PF=""; exit 0
  fi
  # the hook starts this at the prompt, beside Orca's own hooks that mark the pane busy: let that settle first
  bg sleep "${AGENT_RELOAD_SETTLE:-5}"

  while [ "$tries" -lt "$TRIES" ]; do
    tries=$((tries + 1))
    if ! bg orca terminal wait --terminal "$H" --for tui-idle --timeout-ms "$WAIT_MS" --json; then
      code=$(printf '%s' "$OUT" | errcode)
      log "wait failed: $code, no send"
      fail_mark "orca wait failed: $code"
      exit 1
    fi
    if [ "$(printf '%s' "$OUT" | idle_yes)" != "yes" ]; then
      st="notidle"
    else
      if [ "${AGENT_RELOAD_ONLY_IF_STALE:-}" = "1" ] && ! "$SELF_DIR/agent-version.sh" check >/dev/null 2>&1; then
        log "no longer stale, no send"
        exit 0
      fi
      if ! bg orca terminal read --terminal "$H" --screen --json; then
        log "read failed: $(printf '%s' "$OUT" | errcode), no send"
        fail_mark "orca read failed"
        exit 1
      fi
      st=$(printf '%s' "$OUT" | box_state)
    fi
    HOLD=""
    if [ "$st" = "empty" ] && [ "$TEXT" != /reload-plugins ]; then
      HOLD=$(ctx_hold)
      if [ -n "$HOLD" ]; then st="hold"; fi
      case "$HOLD" in
        stale:*)   # the work moved on after the state was saved: no /clear; the next Stop decides again (mark and room restored)
          log "not sent: ${HOLD#stale: }"
          python3 "$SELF_DIR/agent_context.py" release "$GITDIR" "${AGENT_RELOAD_SID:-${CLAUDE_CODE_SESSION_ID:-x}}" "${TEXT#/}" >/dev/null 2>&1 </dev/null
          exit 0;;
      esac
    fi
    if [ "$st" = "empty" ]; then
      SENT=1   # before the send, so a stop while the send is in flight never writes a fail mark over a send that went out
      if ! bg orca terminal send --terminal "$H" --text "$TEXT" --enter --json; then
        SENT=0
        log "send failed: $(printf '%s' "$OUT" | errcode)"
        fail_mark "orca send failed"
        exit 1
      fi
      if [ "$TEXT" = /exit ]; then
        log "sent /exit"
        # the session ends by itself; then the seat is released and the state line written (after the release), or the close is cancelled
        CLOSE=$("$SELF_DIR/agent-idle-close.sh" "${AGENT_CONTEXT_STATE_DIR:-$PWD}" "${AGENT_CONTEXT_ROOT:-$PWD}" "${AGENT_CONTEXT_ME:-}" 2>&1 </dev/null) || true
        log "$CLOSE"
        exit 0
      fi
      if [ "$TEXT" != /reload-plugins ]; then log "sent $TEXT"; resume_check "$H"; exit 0; fi
      bg sleep "$CONFIRM_SLEEP"
      newest=$("$SELF_DIR/agent-version.sh" newest 2>/dev/null | cut -f1)
      sid=${AGENT_RELOAD_SID:-${CLAUDE_CODE_SESSION_ID:-}}
      case "$sid" in ''|*[!A-Za-z0-9._-]*) sid="";; esac
      if [ -n "$sid" ] && [ -n "$newest" ]; then
        printf '%s\n' "$newest" > "$GITDIR/agent_stale_$sid.reload" 2>/dev/null
      fi
      if bg orca terminal read --terminal "$H" --screen --json && case "$OUT" in *Reloaded:*) true;; *) false;; esac; then
        log "sent"
      else
        log "sent, not confirmed"
      fi
      exit 0
    fi
    [ "$tries" -lt "$TRIES" ] && bg sleep "$SLEEP"
  done
  case "$st" in
    ERR) why="pane unreadable";;
    none) why="no input box";;
    notidle) why="pane not idle";;
    hold) why="held: $HOLD";;
    *) why="input box not empty";;
  esac
  log "gave up after $tries tries: $why, no send"
  fail_mark "$why"
  exit 1
}

case "${1:-}" in
  self) shift; cmd_self "$@" ;;
  run)  shift; cmd_run "$@" ;;
  *)    usage ;;
esac
