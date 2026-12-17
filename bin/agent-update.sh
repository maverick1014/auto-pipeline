#!/usr/bin/env bash
# agent-update.sh — one command: pull the new plugin version, reload this session, confirm the version.
#
#   agent-update.sh         claude plugin marketplace update, claude plugin update; prints
#                           "auto-pipeline <old> -> <new>" or "already newest <v>"; then the reload of this session
#                           (Orca pane: agent-reload.sh self; else the exact step "type /reload-plugins")
#   agent-update.sh all     the same, then the other live sessions of this repo that still run the old version
#                           (CEO or main manager only): Orca ones reload through agent-reload.sh, the others are named
#                           with the step to type
#
# Exit 0: updated or already newest, the reload started or its step printed. Exit 1: a step failed (its cause and a
# fix on one line). Exit 2: usage. Versions are read with agent-version.sh (running, newest). The other sessions come
# from the STALE PLUGIN marks of agent-version.sh hook (agent_stale_<sid> and its .reload file in the project git dir);
# an Orca handle is found from the session's process environment. bash 3.2 safe.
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

command -v claude >/dev/null 2>&1 || fail "claude CLI not found: install Claude Code or put claude on PATH, then run /auto-pipeline:update again"

ver_newest() { "$SELF_DIR/agent-version.sh" newest 2>/dev/null | cut -f1; }

OLD=$("$SELF_DIR/agent-version.sh" running 2>/dev/null)
[ -n "$OLD" ] || OLD=$(ver_newest)

err=$(claude plugin marketplace update "$PLUGIN" 2>&1 </dev/null) \
  || fail "marketplace update failed: $(one_line "$err"). Check the network, then run claude plugin marketplace update $PLUGIN by hand"
err=$(claude plugin update "$PLUGIN@$PLUGIN" 2>&1 </dev/null) \
  || fail "plugin update failed: $(one_line "$err"). Run claude plugin update $PLUGIN@$PLUGIN by hand"

NEW=$(ver_newest)
[ -n "$NEW" ] || fail "no installed version found after the update: run claude plugin list and check that $PLUGIN is installed"

RC=0
if [ -n "$OLD" ] && [ "$OLD" = "$NEW" ]; then
  echo "already newest $NEW"
else
  echo "$PLUGIN ${OLD:-unknown} -> $NEW"
  out=$("$SELF_DIR/agent-reload.sh" self 2>&1 </dev/null); rc=$?
  if [ "$rc" = 0 ]; then
    echo "$(one_line "$out")"
  else
    echo "not in Orca: type /reload-plugins"
    echo "($(one_line "$out"))"
  fi
  echo "After the reload the repo's init-on-upgrade change lines show on the next start."
fi

# ---------------------------------------------------------------- all: the other sessions

all_sessions() {
  local sid f rf handle out rc n=0 me=${CLAUDE_CODE_SESSION_ID:-}
  . "$SELF_DIR/agent-roots.sh" 2>/dev/null || { echo "all failed: agent-roots.sh not found: reinstall the plugin"; RC=1; return; }
  roots_read "$PWD" || { echo "all failed: not inside a git repo: cd into the repo and run it again"; RC=1; return; }
  role_read 2>/dev/null
  if [ "${role:-}" != main ]; then
    echo "all refused: only the CEO or a main manager updates the other sessions (this one is: ${role:-unknown})"; RC=1; return
  fi
  for f in "$PROJECT_GITDIR"/agent_stale_*; do
    [ -f "$f" ] || continue
    case "$f" in *.reload) continue ;; esac
    sid=${f##*/agent_stale_}
    { [ -n "$sid" ] && [ "$sid" != "$me" ]; } || continue
    rf="$f.reload"
    # a reload was sent for the newest version and not reported as failed or not taking: that session is done
    if [ -f "$rf" ] && [ "$(sed -n 1p "$rf")" = "$NEW" ] && [ -z "$(sed -n 2p "$rf")" ]; then continue; fi
    n=$((n + 1))
    handle=""
    if command -v orca >/dev/null 2>&1; then
      handle=$(ps eww -u "$(id -u)" -o args= 2>/dev/null | grep "CLAUDE_CODE_SESSION_ID=$sid" | head -1 \
               | sed -n 's/.*ORCA_TERMINAL_HANDLE=\([^ ]*\).*/\1/p')
    fi
    if [ -n "$handle" ]; then
      out=$(ORCA_TERMINAL_HANDLE=$handle "$SELF_DIR/agent-reload.sh" self 2>&1 </dev/null); rc=$?
      if [ "$rc" = 0 ]; then
        echo "session $sid (Orca $handle): reload queued ($(one_line "$out"))"
      else
        echo "session $sid (Orca $handle): reload failed ($(one_line "$out")): in that pane type /reload-plugins"
      fi
    else
      echo "session $sid: not reachable as an Orca pane from here: in that session type /reload-plugins"
    fi
  done
  [ "$n" -gt 0 ] || echo "no other live session of this repo is on an old version"
}

[ "$ALL" = 1 ] && all_sessions
exit "$RC"
