#!/usr/bin/env bash
# agent-settings.sh — show the settings. No agent, no tokens. They change only in Claude Code:
# /plugin -> Installed -> auto-pipeline -> Configure
#   ./agent-settings.sh [show]      the settings table, with a * on a value that is not the default
#   ./agent-settings.sh get <key>   one line: the value and where it comes from
#   ./agent-settings.sh pane-mode   the --permission-mode for a new pane: the setting, capped at this session's own mode
#   ./agent-settings.sh statusline on|off|refresh   progress status line in Claude Code settings.json, sets refreshInterval; refresh: only to a plugin cache root
set -eu
PLUGIN_ROOT=$(cd "$(dirname "$0")/.." && pwd -P)
PYBIN="$PLUGIN_ROOT/bin"
CHANGE="settings change only in /plugin -> Installed -> auto-pipeline -> Configure"

usage() { sed -n '2,8p' "$0"; }
py() { PYTHONPATH="$PYBIN${PYTHONPATH:+:$PYTHONPATH}" python3 "$@"; }

getv() {
  py - "$1" <<'PY'
import sys, agent_conf as a
k = sys.argv[1]
try:
    print(f"{a.text(a.get(k))} (from {a.source(k)})")
except KeyError:
    sys.exit(f"unknown setting: {k}")
PY
}

# pane_mode: the Permission mode setting, capped at this session's own mode (rank + cap: agent-panemode.sh, shared
# with agent-resume.sh). Capped: one line on stderr.
pane_mode() {
  local want
  want=$(getv permission_mode) || exit 1
  want=${want%% (from *}
  if [ -n "${CLAUDE_CODE_SESSION_ID:-}" ]; then
    { . "$PLUGIN_ROOT/bin/agent-roots.sh" && roots_read "${CLAUDE_PROJECT_DIR:-$PWD}"; } 2>/dev/null || true
  fi
  . "$PLUGIN_ROOT/bin/agent-panemode.sh"
  pane_mode_cap "$want" "${PROJECT_GITDIR:-}"
  [ "$PANE_CAPPED" -eq 0 ] || echo "pane mode: $PANE_MODE (setting $want, capped at this session's mode)" >&2
  echo "$PANE_MODE"
}

statusline() {
  PYTHONPATH="$PYBIN${PYTHONPATH:+:$PYTHONPATH}" python3 "$PYBIN/agent_update.py" statusline "$1" "$PLUGIN_ROOT"
}

case "${1:-}" in
  statusline)
    case "${2:-}" in
      on|off|refresh) [ $# -eq 2 ] || { usage >&2; exit 2; }; statusline "$2" || exit 1; exit 0;;
      *) echo "usage: agent-settings.sh statusline on|off|refresh" >&2; exit 2;;
    esac;;
esac

case "${1:-}" in
  ""|show) [ $# -le 1 ] || { echo "$CHANGE"; exit 1; }; py "$PYBIN/agent_conf.py" show;;
  pane-mode) [ $# -eq 1 ] || { usage >&2; exit 2; }; pane_mode;;
  get) [ $# -eq 2 ] || { usage >&2; exit 2; }; getv "$2";;
  -h|--help) usage;;
  *) echo "$CHANGE"; exit 1;;
esac
