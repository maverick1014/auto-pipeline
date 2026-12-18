#!/usr/bin/env bash
# agent-decide-hook.sh — Stop hook (requirements/decide-list.md): while the owner's question list has an open question,
# the last reply of the main manager or the CEO is checked: a decide section that leaves an open question out, shows a
# number that is not the question's own, or has another heading, or a report-style reply with no decide section,
# blocks the stop ONCE with a one-line reason (marker per reply in $PROJECT_GITDIR/agent_decide.seen; a
# stop_hook_active stop is never blocked). Nothing open = the repo roots (one git call) and one grep of the store, no
# python (unless the payload carries a reply: the you-need-to-do section of a report is checked with nothing open too).
# Task managers, workers and subagents (AGENT_ROLE set, agent_id) are never checked; a non-main session without
# ~/.auto-pipeline/ceo.json (no CEO registered) starts no python either.
# Exits 0 in every case, also when python3 is missing; no stderr.
set -u
[ -z "${AGENT_ROLE:-}" ] || exit 0
[ -t 0 ] && exit 0
IN=$(cat 2>/dev/null) || IN=""
. "$(dirname "$0")/agent-roots.sh" 2>/dev/null || exit 0
{
  # the session's own project: the payload cwd (cut out with sed, no python), else CLAUDE_PROJECT_DIR, else PWD
  HCWD=$(printf '%s' "$IN" | sed -n 's/.*"cwd" *: *"\([^"\\]*\)".*/\1/p' | head -n 1)
  roots_read "$HCWD"
  STORE="$PROJECT_GITDIR/agent_ask.txt"
  role_read
  # THE GATE (one place): python starts only when a question is open or the payload carries a reply (nothing to check
  # otherwise), and, for any session but the main manager, only while a CEO is registered (no registry file, no python)
  [ "$role" = main ] || [ -f "${HOME:-/nonexistent}/.auto-pipeline/ceo.json" ] || exit 0
  grep -q '^Q[0-9]* | open | ' "$STORE" 2>/dev/null || printf '%s' "$IN" | grep -q '"last_assistant_message"\|"transcript_path"' || exit 0
  lang=$(setting language 2>/dev/null) || lang=en
  case "$(printf '%s' "$lang" | tr 'A-Z_' 'a-z-')" in zh|zh-*) lang=zh;; *) lang=en;; esac   # same rule as lang_ui in agent-file.sh
  AGENT_ASK_ROOT=$PROJECT_ROOT python3 "$PLUGIN_ROOT/bin/agent_decide.py" "$STORE" "$lang" "" hook "$role" "$PROJECT_GITDIR/agent_decide.seen" <<<"$IN"
} 2>/dev/null
exit 0
