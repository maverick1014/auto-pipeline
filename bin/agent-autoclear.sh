#!/usr/bin/env bash
# agent-autoclear.sh — the waiter behind the auto /clear (state-trim A5). Started detached by
# agent-start.sh at the compaction named by compact_clear_at; runs in the foreground itself.
#
#   agent-autoclear.sh <terminal handle> <session id> [--spawned]
#
# <terminal handle>: an Orca pane handle, or "terminal:<window id>:<tty>" (tty: ttys + digits, else exit 2) for tab 1 of
# a macOS Terminal.app window. A read or type that finds another tty there (error 1003: the tab was moved) ->
# "failed at step <n>: tab_changed", nothing more typed. For a window no
# orca call is made: agent-runtime.sh reads and types it; idle = no "esc to interrupt" near the input box and a prompt
# box on screen, looked at every compact_clear_check_sec seconds. All else below is the same for both.
# Writes its pid to <git dir>/agent_autoclear_<session id> and removes it when it ends.
# Before each typed text: `orca terminal wait --for tui-idle` (an error whose code holds
# "timeout": wait again; any other error: failed), then `orca terminal read --json`: the last
# tail line starting with the prompt mark must be empty after the mark; else wait
# compact_clear_check_sec and check again (one "AUTO CLEAR waiting" line in agent_state.txt).
# Steps 1 and 3 also wait until no human typed for clear_quiet_min minutes (agent-owner-order.sh human-quiet);
# a human at step 3 -> once quiet, back to step 1.
# Never clears a chat with an open /goal (owner 2026-12-18): before step 2 and before step 4 it asks
# `agent-owner-order.sh goal-open`; open or unreadable -> one "AUTO CLEAR skipped" line, nothing typed, exit 0.
# Types: 2 the save prompt, 4 /clear, 6 the continue prompt (agent_resume.py text; a main manager's one adds the watch restart step; a cleared chat has no open goal to re-type).
# Appends "AUTO CLEAR done | <date>" or "AUTO CLEAR failed at step <n>: <code> | <date>".
# agent-resume-check.sh (did the session go on?) starts right after /clear was typed (step 4: a box that never empties
# at step 5 is told by it), again after "done" and after a failure (--why <code>); a new start replaces the older one.
# AGENT_SESSION_PID (terminal: handles only; unset: no check): that process gone -> "failed at step <n>: session_ended",
# nothing is typed into the shell that is left.
# AGENT_FAKE_NOW="YYYY-MM-DD HH:MM" replaces the clock (tests). Missing arguments: usage, exit 2.

set -u
SPAWNED=0
ARGS=()
for a in "$@"; do
  if [ "$a" = "--spawned" ]; then SPAWNED=1; else ARGS+=("$a"); fi
done
set -- "${ARGS[@]+"${ARGS[@]}"}"
if [ $# -lt 2 ] || [ -z "$1" ] || [ -z "$2" ]; then
  echo "usage: agent-autoclear.sh <terminal handle> <session id> [--spawned]" >&2; exit 2
fi
H=$1; SID=$2
WID=""; WTTY=""
case "$H" in
  terminal:*)
    rest=${H#terminal:}; WID=${rest%%:*}; n=""
    case "$rest" in *:ttys*) WTTY=${rest#*:}; n=${WTTY#ttys};; esac
    case "$WID" in ''|*[!0-9]*) n="";; esac
    case "$n" in ''|*[!0-9]*) echo "agent-autoclear.sh: not a terminal:<window id>:<tty> handle: $H" >&2; exit 2;; esac;;
esac
. "$(dirname "$0")/agent-roots.sh"
roots_read "$PWD"

PIDF="$PROJECT_GITDIR/agent_autoclear_$SID"
SF="$STATE_DIR/agent_state.txt"
mkdir -p "$PROJECT_GITDIR" 2>/dev/null || true
echo "$$" > "$PIDF"
STEP=1; CHILD=""
trap '[ -n "$CHILD" ] && kill "$CHILD" 2>/dev/null; rm -f "${PIDF:?}"; [ -z "$TMPO" ] || rm -f "${TMPO:?}"' EXIT
trap 'trap - TERM INT HUP; [ -n "$CHILD" ] && kill "$CHILD" 2>/dev/null; add "AUTO CLEAR failed at step $STEP: stopped by a signal"; exit 143' TERM INT HUP

# bg_out <file> <cmd...>: run in the background and wait, so a signal trap runs at once; rc = the command's
TMPO="${TMPDIR:-/tmp}/agent_autoclear_$$.out"
bg() {
  "$@" >"$TMPO" 2>&1 </dev/null &
  CHILD=$!
  wait "$CHILD"; local rc=$?
  CHILD=""
  OUT=$(cat "$TMPO" 2>/dev/null); rm -f "${TMPO:?}"
  return $rc
}

now() { echo "${AGENT_FAKE_NOW:-$(date '+%Y-%m-%d %H:%M')}"; }
add() {
  { [ -s "$SF" ] && [ -n "$(tail -c1 "$SF")" ] && echo
    printf '%s | %s\n' "$1" "$(now)"; } >> "$SF"
}

check_sec=$(setting compact_clear_check_sec 2>/dev/null | tr -d '[:space:]') || check_sec=""
case "$check_sec" in ''|*[!0-9]*) check_sec=30;; esac

# error code of an orca JSON answer on stdin: result.. error.code, else the text
errcode() {
  python3 -c '
import json, sys
raw = sys.stdin.read()
try:
    e = json.loads(raw).get("error")
    c = e.get("code") if isinstance(e, dict) else e
    print(c or "error")
except Exception:
    print((raw.strip().splitlines() or ["error"])[0][:60])
' 2>/dev/null || echo error
}

# box_state: prints empty | text | none for the last "❯" line of the pane tail; rc 1 = read failed
box_state() {
  python3 -c '
import json, sys
try:
    d = json.loads(sys.stdin.read())
    t = d["result"]["terminal"]["tail"]
except Exception:
    print("ERR"); sys.exit(0)
if isinstance(t, str):
    t = t.split("\n")
last = None
for i, l in enumerate(t):
    if l.startswith("\u276f"):
        last = i
if last is None:
    print("none")
elif last == 0 or last + 1 >= len(t) or not t[last - 1].startswith("\u2500") or not t[last + 1].startswith("\u2500"):
    print("text")
else:
    print("empty" if t[last][1:].replace("\u00a0", " ").strip() == "" else "text")
' 2>/dev/null
}

# term_state: empty | text | none as box_state, or busy (a turn runs), for the screen text of a Terminal window
term_state() {
  python3 -c '
import sys
t = sys.stdin.buffer.read().decode("utf-8", "replace").split("\n")
last = None
for i, l in enumerate(t):
    if l.startswith("\u276f"):
        last = i
framed = (last is not None and 0 < last < len(t) - 1
          and t[last - 1].startswith("\u2500") and t[last + 1].startswith("\u2500"))
above, below = (t[:last - 1], t[last - 1:]) if framed else (t, [])
# only next to the box, as agent_resume.py: the words further up are talk, not a running turn
if any("esc to interrupt" in l for l in [l for l in above if l.strip()][-5:] + below):
    print("busy")
elif last is None:
    print("none")
elif not framed:
    print("text")
else:
    print("empty" if t[last][1:].replace("\u00a0", " ").strip() == "" else "text")
' 2>/dev/null || echo ERR
}

# ---- the pane: everything that reaches it, an Orca pane or a Terminal window ($WID set) ----
rt() { env AGENT_RUNTIME=terminal "$(dirname "$0")/agent-runtime.sh" "$@"; }

# pane_code: the short code of the last failed call ($OUT): orca's error code, or osascript's error number
pane_code() {
  local n
  if [ -z "$WID" ]; then printf '%s' "$OUT" | errcode; return; fi
  n=$(printf '%s' "$OUT" | sed -n 's/.*(\(-\{0,1\}[0-9][0-9]*\)).*/\1/p' | tail -n 1)
  [ "$n" != 1003 ] || { echo "tab_changed"; return; }
  echo "osascript_${n:-failed}"
}

# pane_wait <step>: orca: until tui-idle. A window has no such call: its read says whether a turn runs.
pane_wait() {
  local code
  [ -z "$WID" ] || return 0
  while :; do
    bg orca terminal wait --terminal "$H" --for tui-idle --json && return 0
    code=$(pane_code)
    case "$code" in *timeout*) continue;; esac
    fail "$1" "$code"
  done
}

# pane_read <step>: ST = empty | text | none | busy (a window only) | ERR
pane_read() {
  if [ -n "$WID" ]; then
    bg rt read "$WID" "$WTTY" || fail "$1" "$(pane_code)"
    ST=$(printf '%s' "$OUT" | term_state)
  else
    bg orca terminal read --terminal "$H" --json || fail "$1" "$(pane_code)"
    ST=$(printf '%s' "$OUT" | box_state)
  fi
}

# pane_send <text>: type it and return
pane_send() {
  if [ -n "$WID" ]; then bg rt type "$WID" "$WTTY" "$1"
  else bg orca terminal send --terminal "$H" --text "$1" --enter; fi
}

# resume_check [--why <code>]: detached; it types the continue text once more when the session stands still
resume_check() {
  local flag=()
  [ "$SPAWNED" = 1 ] && flag=(--spawned)
  "$(dirname "$0")/agent-resume-check.sh" start "$H" "$SID" --after clear "${flag[@]+"${flag[@]}"}" "$@" \
    >/dev/null 2>&1 </dev/null || true
}

fail() { add "AUTO CLEAR failed at step $1: $2"; resume_check --why "$2"; exit 1; }

# session_check <step>: a window outlives its session; the shell left in it is never typed into
session_check() {
  [ -n "$WID" ] || return 0
  case "${AGENT_SESSION_PID:-}" in ''|*[!0-9]*) return 0;; esac
  kill -0 "$AGENT_SESSION_PID" 2>/dev/null || fail "$1" "session_ended"
}

warned=0
# ready <step>: wait for idle, check the box is empty; returns only when typing is allowed
ready() {
  STEP=$1
  while :; do
    session_check "$1"
    pane_wait "$1"
    pane_read "$1"
    case "$ST" in
      empty) session_check "$1"; return 0;;
      ERR) fail "$1" "bad_read";;
      busy) ;;
      *) if [ "$warned" = 0 ]; then add "AUTO CLEAR waiting: input box not empty"; warned=1; fi;;
    esac
    # the pane may have changed state: wait for idle again before the next read
    bg sleep "$check_sec"
  done
}

type_text() {
  STEP=$1
  session_check "$1"
  pane_send "$2" || fail "$1" "$(pane_code)"
  # tui-idle can come back before the pane went busy: let the turn start first
  bg sleep "$check_sec"
}

# unsent <text>: yes when the input box (the last prompt line to the next rule) still holds that text: typed, not sent.
# Reads stdin: an orca JSON answer or a window's screen text.
unsent() {
  UNSENT_NEEDLE=$1 python3 -c '
import json, os, sys
raw = sys.stdin.buffer.read().decode("utf-8", "replace")
try:
    t = json.loads(raw)["result"]["terminal"]["tail"]
    t = t.split("\n") if isinstance(t, str) else t
except Exception:
    t = raw.split("\n")
rule = lambda l: l.strip().startswith("─")
for i in range(len(t) - 1, 0, -1):
    if t[i].startswith("❯") and rule(t[i - 1]):
        j = i + 1
        while j < len(t) and not rule(t[j]):
            j += 1
        print("yes" if os.environ["UNSENT_NEEDLE"] in "".join(t[i:j]) else "no")
        break
else:
    print("no")
' 2>/dev/null || echo no
}

# sent_check <step> <text>: after the last text was typed, the box must not still hold it: one more Return, one more
# look, else the step fails (a long text can stay in the box unsent)
sent_check() {
  local tries=0
  while :; do
    pane_read "$1"
    [ "$(printf '%s' "$OUT" | unsent "$2")" = yes ] || return 0
    [ "$tries" -lt 1 ] || fail "$1" "unsent"
    tries=$((tries + 1))
    pane_send "" || fail "$1" "$(pane_code)"
    bg sleep "$check_sec"
  done
}

# goal_check: an open /goal (or a goal state that cannot be read) ends the run here: one line, nothing typed
goal_check() {
  local res rc
  res=$("$(dirname "$0")/agent-owner-order.sh" goal-open --session "$SID" --repo "$PWD" 2>/dev/null </dev/null); rc=$?
  case $rc in
    1) return 0;;
    0) add "AUTO CLEAR skipped: this chat has an open /goal";;
    *) add "AUTO CLEAR skipped: the goal state cannot be read";;
  esac
  exit 0
}

quiet_min=$(setting clear_quiet_min 2>/dev/null) || quiet_min=""
quiet_min=$(printf '%s' "${quiet_min%% (from *}" | tr -d '[:space:]')
case "$quiet_min" in ''|*[!0-9]*) quiet_min=30;; esac

# gate: runs BEFORE ready; waits until no human has typed for clear_quiet_min minutes (agent-owner-order.sh
# human-quiet). rc 0 = quiet at once, 1 = it had to wait. clear_quiet_min 0: no gate. Exit 2 (unknown): a pane a
# human talks to waits (one line); a --spawned task manager is cleared as today.
gate() {
  local res rc told=0 waited=0 told_unknown=0 at
  [ "$quiet_min" -gt 0 ] || return 0
  while :; do
    res=$("$(dirname "$0")/agent-owner-order.sh" human-quiet --session "$SID" --minutes "$quiet_min" \
          --repo "$PWD" 2>/dev/null </dev/null); rc=$?
    case $rc in
      0) return $waited;;
      1) if [ "$told" = 0 ]; then
           at=${res##* }
           add "AUTO CLEAR waiting: a human typed at $at; the clear waits for $quiet_min quiet minutes"
           told=1
         fi;;
      *) [ "$SPAWNED" = 1 ] && return $waited
         if [ "$told_unknown" = 0 ]; then
           add "AUTO CLEAR waiting: the transcript of this session cannot be read"
           told_unknown=1
         fi;;
    esac
    waited=1
    bg sleep "$check_sec"
  done
}

# prep <step>: the gate, then ready; when ready took 2 seconds or more (it waited) both run again, until ready
# returns at once (clear_quiet_min 0: once; --spawned only changes the unreadable-transcript branch), so no text is typed a moment after anything but a passing gate and an empty box (C13).
# rc 1 = the gate had to wait on the way.
told_unsettled=0
prep() {
  local w=0 t0 rounds=0
  while :; do
    gate || w=1
    t0=$SECONDS
    ready "$1"
    # every pane repeats (the owner types into task manager panes too); a run with no gate does not
    [ "$quiet_min" -le 0 ] || [ $(( SECONDS - t0 )) -lt 2 ] && break
    # H6: at most 3 rounds; then one line (once), the normal interval, and a fresh start
    rounds=$(( rounds + 1 ))
    if [ "$rounds" -ge 3 ]; then
      if [ "$told_unsettled" = 0 ]; then
        add "AUTO CLEAR waiting: the pane did not settle in 3 rounds; trying again later"
        told_unsettled=1
      fi
      bg sleep "$check_sec"
      rounds=0
    fi
  done
  return $w
}

while :; do
  prep 1
  goal_check
  type_text 2 "AUTO CLEAR: save agent_state.txt now (S8), nothing else. /clear comes next."
  prep 3 && break
  # a human typed during the save turn: once quiet, back to step 1
done
goal_check
type_text 4 "/clear"
# from here the cleared session has nothing to go on with until step 6: the check watches it meanwhile
resume_check
prep 5
# built at the moment of typing: an upgrade since the start names the new plugin root
flag=""; [ "$SPAWNED" = 1 ] && flag=--spawned
CONT=$(python3 "$(dirname "$0")/agent_resume.py" text $flag --plugin "$PLUGIN_ROOT" 2>/dev/null </dev/null) || CONT=""
[ -n "$CONT" ] || CONT="CLEARED: continue from agent_state.txt (S8)."
type_text 6 "$CONT"
sent_check 6 "CLEARED: continue"
add "AUTO CLEAR done"
resume_check
exit 0
