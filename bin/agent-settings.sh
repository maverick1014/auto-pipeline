#!/usr/bin/env bash
# agent-settings.sh — show the settings. No agent, no tokens. They change only in Claude Code:
# /plugin -> Installed -> auto-pipeline -> Configure
#   ./agent-settings.sh [show]      the settings table, with a * on a value that is not the default
#   ./agent-settings.sh get <key>   one line: the value and where it comes from
#   ./agent-settings.sh pane-mode   the --permission-mode for a new pane: the Permission mode setting as is
#   ./agent-settings.sh allow-block [<dir>]   print the allow lines for a CEO-ordered publish and merge (never writes a file)
#   ./agent-settings.sh statusline on|off|refresh   progress status line in Claude Code settings.json, sets refreshInterval; refresh: only to a plugin cache root
set -eu
PLUGIN_ROOT=$(cd "$(dirname "$0")/.." && pwd -P)
PYBIN="$PLUGIN_ROOT/bin"
CHANGE="settings change only in /plugin -> Installed -> auto-pipeline -> Configure"

usage() { sed -n '2,9p' "$0"; }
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

# pane_mode: the Permission mode setting as is (the owner's setting; no cap at this session's own mode).
pane_mode() {
  local want
  want=$(getv permission_mode) || exit 1
  echo "${want%% (from *}"
}

statusline() {
  PYTHONPATH="$PYBIN${PYTHONPATH:+:$PYTHONPATH}" python3 "$PYBIN/agent_update.py" statusline "$1" "$PLUGIN_ROOT"
}

# allow_block: the owner's allow lines for the steps a CEO orders in a repo (rules/ceo.md). Prints only.
allow_block() {
  local dir="${1:-.}" prod
  prod=$(py -c 'import sys, agent_conf as a; print(a.production_branch(sys.argv[1]))' "$dir" 2>/dev/null) || prod=""
  [ -n "$prod" ] || prod="<your production branch>"
  local cd1="${CLAUDE_CONFIG_DIR:-${HOME:-}/.claude}" cd2="${HOME:-}/.claude" sep="" d
  local rules='      "Bash(bin/agent-promote.sh *)",
      "Bash(bin/agent-release.sh *)",'
  for d in "$cd1" "$cd2"; do
    [ "$d" = "$cd2" ] && [ "$d" = "$cd1" ] && [ -n "$sep" ] && continue
    [ -n "$d" ] && [ "$d" != "/.claude" ] || continue
    rules="$rules
      \"Bash($d/plugins/cache/auto-pipeline/auto-pipeline/*/bin/agent-promote.sh *)\",
      \"Bash($d/plugins/cache/auto-pipeline/auto-pipeline/*/bin/agent-release.sh *)\","
    sep=1
    [ "$cd1" = "$cd2" ] && break
  done
  cat <<BLOCK
{
  "permissions": {
    "allow": [
$rules
      "Bash(gh pr merge *)"
    ]
  }
}
BLOCK
  echo "Optional, a production push: \"Bash(git push origin $prod)\"."
  echo "Warning: \"gh pr merge *\" allows any PR in that repo, including --admin (skips branch protection) and -R <other repo>; put it in that repo's .claude/settings.local.json only, never in user settings."
  echo "The auto-mode classifier may still refuse a merge or a production step. autoMode.allow in your user settings is the documented classifier-side exemption; its entries are plain-language rules, not Bash(...) patterns. Neither is proven here (a refusal was seen with a gh pr merge allow rule in place): run a live check in that repo before relying on either."
  echo "Add these to this repo's .claude/settings.local.json yourself (the plugin never writes permission settings). Without them (and until a live check passes), a merge, a push or a production write ordered by the CEO needs your own typing in that repo's chat."
}

case "${1:-}" in
  allow-block) [ $# -le 2 ] || { usage >&2; exit 2; }; allow_block "${2:-.}"; exit 0;;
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
