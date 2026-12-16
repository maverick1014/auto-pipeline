#!/usr/bin/env bash
# agent-decide-hook.sh — Stop hook (requirements/decide-list.md): while the owner's question list has an open question,
# the last reply of the main manager or the CEO is checked: a decide section that leaves an open question out, shows a
# number that is not the question's own, or has another heading blocks the stop ONCE with a one-line reason
# (marker per reply in $PROJECT_GITDIR/agent_decide.seen; a stop_hook_active stop is never blocked). No open question
# = one grep, nothing else runs. Task managers, workers and subagents (AGENT_ROLE set, agent_id) are never checked.
# Always exit 0, no stderr.
set -u
[ -z "${AGENT_ROLE:-}" ] || exit 0
[ -t 0 ] && exit 0
IN=$(cat 2>/dev/null) || IN=""
. "$(dirname "$0")/agent-roots.sh" 2>/dev/null || exit 0
{
  eval "$(printf '%s' "$IN" | python3 -c 'import json,sys,shlex
try:
    d=json.load(sys.stdin)
    print("HCWD=%s; SID=%s; TR=%s; ACT=%s; SUB=%s" % (shlex.quote(str(d.get("cwd",""))), shlex.quote(str(d.get("session_id",""))), shlex.quote(str(d.get("transcript_path",""))), shlex.quote(str(d.get("stop_hook_active",""))), "1" if d.get("agent_id") else ""))
except Exception: print("HCWD=; SID=; TR=; ACT=; SUB=1")' 2>/dev/null)"
  [ -z "$SUB" ] || exit 0
  roots_read "$HCWD"
  STORE="$PROJECT_GITDIR/agent_ask.txt"
  grep -q '^Q[0-9]* | open | ' "$STORE" 2>/dev/null || exit 0
  role_read
  lang=$(setting language 2>/dev/null) || lang=en
  case "$lang" in zh) ;; *) lang=en;; esac
  python3 "$PLUGIN_ROOT/bin/agent_decide.py" "$STORE" "$lang" "" hook "$role" "$SID" "$TR" "$ACT" "$PROJECT_GITDIR/agent_decide.seen"
} 2>/dev/null
exit 0
