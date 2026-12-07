#!/usr/bin/env bash
# agent-rules-lint.sh — static lint of a repo's rule docs (requirements/repo-rules.md, Checks item 1).
# The work is in agent_rules_lint.py; this wrapper only finds it. bash 3.2 safe.
case "$0" in */*) _d=${0%/*}; [ -n "$_d" ] || _d=/;; *) _d=.;; esac
SELF_DIR=$(cd "$_d" 2>/dev/null && pwd -P)
exec python3 "$SELF_DIR/agent_rules_lint.py" "$@"
