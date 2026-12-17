#!/usr/bin/env bash
# agent-manager-open.sh <repo> [--why "<words>"] — reopen the main manager of a repo (manager-on-demand, rules/ceo.md).
# Run as `agent-ceo.sh open-manager <repo>` by whoever needs the manager: the CEO (after an answer or a watch event), a
# dispatch. An idle main manager with a live CEO closes itself (agent-context.sh); this is the way back.
#   - refuses (exit 1) when a live main manager holds the lock of the repo, or the repo is not set up
#   - Orca: opens a pane in the repo with the standard manager launch (main_manager model and effort, the permission
#     mode of the pane-mode setting), its first prompt says: read agent_state.txt and continue; records a LAUNCH
#     pane line in the repo's agent_state.txt (by manager-open, the pid of the caller)
#   - plain or cloud: opens nothing, prints the command for the human, exit 1
# The new session's start takes the lock and reads agent_state.txt (S2). bash 3.2 safe.
set -u
case "$0" in */*) _d=${0%/*}; [ -n "$_d" ] || _d=/;; *) _d=.;; esac
SELF_DIR=$(cd "$_d" 2>/dev/null && pwd -P) || exit 1
refuse() { echo "REFUSED: $1"; exit 1; }
[ $# -ge 1 ] || { echo "usage: agent-ceo.sh open-manager <repo> [--why \"<words>\"]" >&2; exit 2; }
REPO=$1; shift
WHY=""
while [ $# -gt 0 ]; do
  case "$1" in
    --why) [ $# -ge 2 ] || { echo "usage: agent-ceo.sh open-manager <repo> [--why \"<words>\"]" >&2; exit 2; }; WHY=$2; shift 2;;
    *) echo "usage: agent-ceo.sh open-manager <repo> [--why \"<words>\"]" >&2; exit 2;;
  esac
done
[ -d "$REPO" ] || refuse "no such folder: $REPO"
. "$SELF_DIR/agent-roots.sh" 2>/dev/null || exit 1
CALLER=$(agent_pid 2>/dev/null) || CALLER=""
roots_read "$REPO" || refuse "$REPO is not a repo the plugin can read"
repo_set_up || refuse "auto-pipeline is not set up in $PROJECT_ROOT (run /auto-pipeline:init there)"
LOCK="$PROJECT_GITDIR/agent_main.lock"
if [ -f "$LOCK" ]; then
  read -r lpid _ < "$LOCK" 2>/dev/null || lpid=""
  if [ -n "$lpid" ] && pid_alive "$lpid"; then
    refuse "a live main manager (pid $lpid) holds the lock of $PROJECT_ROOT; tell it with agent-file.sh tell instead"
  fi
fi
# the opening claim: one launch per seat. mkdir is atomic; a claim younger than AGENT_OPEN_TTL s (180) with no live lock = a pane is
# still starting (its start removes the claim when it takes the lock); an older one is stale and taken over
CLAIM="$PROJECT_GITDIR/agent_main.opening"; TTL=${AGENT_OPEN_TTL:-180}; case "$TTL" in ''|*[!0-9]*) TTL=180;; esac
if ! mkdir "$CLAIM" 2>/dev/null; then
  at=$(head -n 1 "$CLAIM/stamp" 2>/dev/null) || at=""
  case "$at" in ''|*[!0-9]*) # no stamp yet: the other call is between mkdir and its stamp; old only by the folder's own age
    if [ -n "$(find "$CLAIM" -maxdepth 0 -mmin +3 2>/dev/null)" ]; then at=0; else at=$(date +%s); fi;; esac
  if [ $(( $(date +%s) - at )) -lt "$TTL" ]; then
    refuse "already opening: a main manager pane for $PROJECT_ROOT was launched $(( $(date +%s) - at )) s ago ($(sed -n 2p "$CLAIM/handle" 2>/dev/null)); wait for its start"
  fi
  # stale: take it over by an atomic rename; the one whose rename works owns the old folder, a slower taker finds nothing to move and refuses
  OLD="$CLAIM.stale.$$"
  mv "$CLAIM" "$OLD" 2>/dev/null || refuse "already opening: another call took the stale claim"
  rm -f "${OLD:?}/stamp" "${OLD:?}/handle"; rmdir "${OLD:?}" 2>/dev/null
  mkdir "$CLAIM" 2>/dev/null || refuse "already opening: another call took the claim"
fi
unclaim() { rm -f "${CLAIM:?}/stamp" "${CLAIM:?}/handle"; rmdir "${CLAIM:?}" 2>/dev/null; }
# re-check the lock now that the claim is ours: a start may have taken the seat between the first check and the mkdir
if [ -f "$LOCK" ]; then
  read -r lpid _ < "$LOCK" 2>/dev/null || lpid=""
  if [ -n "$lpid" ] && pid_alive "$lpid"; then unclaim; refuse "a live main manager (pid $lpid) holds the lock of $PROJECT_ROOT; tell it with agent-file.sh tell instead"; fi
fi
date +%s > "$CLAIM/stamp"
_ap_base "$PROJECT_ROOT" 2>/dev/null; TITLE="${_AP_BASE:-$(basename "$PROJECT_ROOT")} Manager"
spec=$(setting main_manager 2>/dev/null) || spec=""
spec=${spec%% (from *}; [ -n "$spec" ] || spec="opus-5.5:high"
model=$(python3 "$SELF_DIR/agent_conf.py" cli-model "$spec" 2>/dev/null </dev/null) || model=""
[ -n "$model" ] || model=opus
effort=high; case "$spec" in *:*) effort=${spec#*:};; esac
mode=$("$SELF_DIR/agent-settings.sh" pane-mode 2>/dev/null </dev/null | head -n 1) || mode=""
[ -n "$mode" ] || mode=bypassPermissions
# the first prompt: plain words, no quote that could end the shell word
WHY=$(printf '%s' "$WHY" | tr -d "'\"\`\$\\\\" | tr '\n' ' ' | cut -c1-300)
PROMPT="You are reopened as the main manager of this repo. Read agent_state.txt (the MANAGER CLOSED idle line and the lines above it) and continue from it.${WHY:+ Reason: $WHY}"
CMD="claude --name '$TITLE' --model '$model' --effort $effort --permission-mode $mode '$PROMPT'"
rk=$( . "$SELF_DIR/agent-runtime.sh" && runtime_kind 2>/dev/null </dev/null ) || rk=""
if [ "$rk" != orca ]; then
  unclaim
  echo "NOT OPENED: no Orca here. In $PROJECT_ROOT run: $CMD"
  exit 1
fi
out=$("$SELF_DIR/agent-runtime.sh" launch "$PROJECT_ROOT" "$TITLE" "$CMD" 2>&1 </dev/null) || { unclaim; echo "NOT OPENED: the pane could not be created: ${out%%$'\n'*}"; exit 1; }
handle=$(printf '%s' "$out" | python3 -I -c '
import json, re, sys
raw = sys.stdin.read()
def find(o):
    if isinstance(o, dict):
        if isinstance(o.get("handle"), str):
            return o["handle"]
        o = list(o.values())
    if isinstance(o, list):
        for v in o:
            h = find(v)
            if h:
                return h
    return ""
for chunk in [raw] + raw.splitlines():
    try:
        h = find(json.loads(chunk))
    except ValueError:
        continue
    if h:
        print(h); break
' 2>/dev/null) || handle=""
case "$handle" in ''|*[!A-Za-z0-9._-]*) handle="";; esac
[ -z "$handle" ] || printf '%s\n' "$handle" > "$CLAIM/handle"
if [ -n "$handle" ]; then
  python3 "$SELF_DIR/agent_manager_open.py" record "$PROJECT_ROOT" "$PROJECT_GITDIR" "$handle" "${CALLER:-0}" "$TITLE" >/dev/null 2>&1 </dev/null \
    || echo "WARN: the LAUNCH record could not be written"
fi
echo "OPENED: main manager pane ${handle:-?} for $PROJECT_ROOT ($TITLE); its start reads agent_state.txt and continues"
exit 0
