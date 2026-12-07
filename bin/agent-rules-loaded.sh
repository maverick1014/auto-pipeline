#!/usr/bin/env bash
# agent-rules-loaded.sh — the InstructionsLoaded hook (hooks/hooks.json).
# One line per rule doc Claude Code loads, appended to <git common dir>/agent_instructions_loaded.log:
#   time, session id, repo-relative file_path (`outside` for a file outside the repo), memory_type,
#   load_reason, repo-relative trigger_file_path (`-` when none). The log keeps its last 5000 lines.
# Read by `bin/agent-rules-sessions.sh loads|sessions` (requirements/repo-rules.md, check 2).
#
# Fail-open: prints nothing, nothing on stderr, always exit 0 (bad JSON, no repo, no python3 -> nothing).
# No network, no git process: one python3 start. Bash 3.2 safe; no external command before python3.
case "${1:-}" in
  -h|--help) echo "usage: agent-rules-loaded.sh   (hook: reads the InstructionsLoaded JSON on stdin; see the header)"; exit 0;;
esac
exec 2>/dev/null
command -v python3 >/dev/null 2>&1 || exit 0
case "$0" in */*) D="${0%/*}";; *) D=".";; esac
python3 -I "$D/agent_rules_sessions.py" log
exit 0
