#!/usr/bin/env bash
# agent-update.sh — one command: pull the new plugin version, reload this session, confirm the version.
#
#   agent-update.sh         claude plugin marketplace update, then claude plugin update for every installed scope this
#                           repo uses (agent_update.py pull, under the update lock); prints "auto-pipeline <old> -> <new>"
#                           (one line more per scope that changed) or "already newest <v>"; then the reload of this
#                           session (Orca pane: agent-reload.sh self; else the exact step "type /reload-plugins")
#   agent-update.sh all     the same for CEO or main manager only (the role is checked first, before anything runs),
#                           then the other live sessions still on an old version (agent_update.py others): found from Claude Code's
#                           own files ($CLAUDE_CONFIG_DIR/sessions/<pid>.json, only while the pid lives and its
#                           procStart fits), the pane handle from the pid's own environment, the plugin version from
#                           its child processes (unknown = old); the CEO
#                           sees every session on the machine and updates the scopes of its ceo_repos, a main manager only the sessions
#                           under its repo and its worktrees; Orca ones reload through agent-reload.sh, the others are
#                           named with the step to type
#
# Exit 0: updated or already newest, the reload started or its step printed. Exit 1: a step failed (its cause and a
# fix on one line). Exit 2: usage. Versions are read with agent-version.sh (running, newest). bash 3.2 safe.
# Spec: skills/update/SKILL.md, tests/test_agent_update_skill.py.
set -u

case "$0" in */*) _d=${0%/*}; [ -n "$_d" ] || _d=/;; *) _d=.;; esac
SELF_DIR=$(cd "$_d" 2>/dev/null && pwd -P)
PLUGIN=auto-pipeline

ALL=0
case "${1:-}" in
  "") ;;
  all) ALL=1 ;;
  *) echo "usage: agent-update.sh [all]" >&2; exit 2 ;;
esac

fail() { echo "UPDATE FAILED: $1"; exit 1; }

one_line() { printf '%s' "$1" | tr '\n' ' ' | sed 's/  */ /g; s/^ //; s/ $//' | cut -c1-300; }

# the repo and its worktrees: the scopes and sessions of this repo
FOLDERS=()
. "$SELF_DIR/agent-roots.sh" 2>/dev/null
if roots_read "$PWD" 2>/dev/null; then
  FOLDERS=("$PROJECT_ROOT")
  while IFS= read -r _l; do
    case "$_l" in "worktree "*) FOLDERS+=("${_l#worktree }") ;; esac
  done < <(git -C "$PROJECT_ROOT" worktree list --porcelain 2>/dev/null)
else
  FOLDERS=("$PWD")
fi

# the role first: all with any role but main stops before an update or a reload
if [ "$ALL" = 1 ]; then
  role_read 2>/dev/null
  if [ "${role:-}" != main ]; then
    echo "UPDATE FAILED: all refused: only the CEO or a main manager updates the other sessions (this one is: ${role:-unknown}): run /auto-pipeline:update without all"
    exit 1
  fi
fi

command -v claude >/dev/null 2>&1 || fail "claude CLI not found: install Claude Code or put claude on PATH, then run /auto-pipeline:update again"
command -v python3 >/dev/null 2>&1 || fail "python3 not found: install python3, then run /auto-pipeline:update again"

ver_newest() { "$SELF_DIR/agent-version.sh" newest 2>/dev/null | cut -f1; }

OLD=$("$SELF_DIR/agent-version.sh" running 2>/dev/null)
OLD=${OLD%% *}   # a dev checkout prints "<version> (dev checkout ...)"
[ -n "$OLD" ] || OLD=$(ver_newest)

err=$(claude plugin marketplace update "$PLUGIN" 2>&1 </dev/null) \
  || fail "marketplace update failed: $(one_line "$err"). Check the network, then run claude plugin marketplace update $PLUGIN by hand"

# the CEO (all) also updates the project scopes of its ceo_repos, not every repo on the machine
if [ "$ALL" = 1 ]; then
  while IFS= read -r _l; do
    case "$_l" in
      "") ;;
      "!"*) echo "all: ${_l#!}: only the scopes of this repo were updated" ;;
      *) FOLDERS+=("$_l") ;;
    esac
  done < <(python3 "$SELF_DIR/agent_update.py" ceo-repos "${PROJECT_ROOT:-$PWD}" 2>&1 </dev/null)
fi
SCOPES=$(python3 "$SELF_DIR/agent_update.py" pull "${FOLDERS[@]}" 2>&1 </dev/null); rc=$?
[ "$rc" = 0 ] || fail "plugin update failed: $(one_line "$SCOPES")"

NEW=$(ver_newest)
[ -n "$NEW" ] || fail "no installed version found after the update: run claude plugin list and check that $PLUGIN is installed"

RC=0
if [ -n "$OLD" ] && [ "$OLD" = "$NEW" ]; then
  echo "already newest $NEW"
else
  echo "$PLUGIN ${OLD:-unknown} -> $NEW"
  [ -n "$SCOPES" ] && echo "$SCOPES"
  out=$("$SELF_DIR/agent-reload.sh" self 2>&1 </dev/null); rc=$?
  if [ "$rc" = 0 ]; then
    echo "$(one_line "$out")"
  else
    echo "not in Orca: type /reload-plugins"
    echo "($(one_line "$out"))"
  fi
  echo "After the reload the repo's init-on-upgrade change lines show on the next start."
fi

if [ "$ALL" = 1 ]; then
  others=$(python3 "$SELF_DIR/agent_update.py" others "$NEW" "$SELF_DIR" "${FOLDERS[@]}" 2>&1 </dev/null); rc=$?
  echo "$others"
  [ "$rc" = 0 ] || RC=1
fi
exit "$RC"
