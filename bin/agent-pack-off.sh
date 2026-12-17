#!/usr/bin/env bash
# agent-pack-off.sh — the stand-down check at the start of every packed hook command
# (agent-cloud-pack.sh writes: bash .../agent-pack-off.sh || bash .../<the hook>).
#
#   exit 0   the plugin's own hooks run in this session: the packed hook stands down
#   exit 1   run the packed hook (anything unproven runs the pack: fail open, never a lost guard)
#
# Proof: the plugin's own agent-start.sh (the plugin copy, never the packed one) writes
# <git common dir>/agent_plugin_live_<claude pid> at SessionStart. This script stands down only when that
# marker exists for this session's claude pid and the pid is alive. Markers of dead pids are removed.
# A cloud session (CLAUDE_CODE_REMOTE=true) never stands down. Settings text is never trusted: a plugin
# named in a settings file may not be installed or loaded. Prints nothing, never reads stdin.
[ "${CLAUDE_CODE_REMOTE:-}" = true ] && exit 1
gd=$(git -C "${CLAUDE_PROJECT_DIR:-.}" rev-parse --path-format=absolute --git-common-dir 2>/dev/null) || exit 1
[ -n "$gd" ] || exit 1
set -- "$gd"/agent_plugin_live_*
[ -e "$1" ] || exit 1
. "${0%/*}/agent-roots.sh" 2>/dev/null || exit 1
pid=$(agent_pid 2>/dev/null)
for m in "$@"; do
  p=${m##*agent_plugin_live_}
  case "$p" in ''|*[!0-9]*) continue;; esac
  pid_alive "$p" || rm -f "${m:?}"
done
case "$pid" in ''|*[!0-9]*) exit 1;; esac
[ -e "$gd/agent_plugin_live_$pid" ] && pid_alive "$pid" && exit 0
exit 1
