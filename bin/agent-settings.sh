#!/usr/bin/env bash
# agent-settings.sh — show the settings, and change one the owner asked for. No agent, no tokens. The owner can also change them in Claude Code:
# /plugin -> Installed -> auto-pipeline -> Configure
#   ./agent-settings.sh [show]      the settings as a Markdown table (Group, Setting, Value, What it does), with a * on a value that is not the default
#   ./agent-settings.sh set <key|title> <value> --owner-quote "<his words>" [--means "<what>"] [--question "<q>"] [--time <t>]
#                                   change one setting when the owner asked for it or approved it in plain conversation (his words are verified like any owner approval, agent-owner-order.sh verify; written through claude plugin configure; one line printed; takes effect at the next session start; never hand-edit a settings file)
#   ./agent-settings.sh get <key>   one line: the value and where it comes from
#   ./agent-settings.sh branches [<dir>]   the repo's prerelease_branch and deploy_branch (agent_repo.conf, else origin/HEAD)
#   ./agent-settings.sh pane-mode   the --permission-mode for a new pane: the Permission mode setting as is
#   ./agent-settings.sh allow-block [<dir>]   print the allow lines for a CEO-ordered publish and merge (never writes a file)
#   ./agent-settings.sh prod-db [<dir>]   the production DB setting (Create/Read/Update/Delete ticks); shown only when the repo has production DB access
#   ./agent-settings.sh statusline on|off|refresh   progress status line in Claude Code settings.json, sets refreshInterval; refresh: only to a plugin cache root
#   ./agent-settings.sh take <key>[,<key>...]   keep this profile's value of a key a restore hold left out: copy it to ~/.claude
set -eu
PLUGIN_ROOT=$(cd "$(dirname "$0")/.." && pwd -P)
PYBIN="$PLUGIN_ROOT/bin"
CHANGE="to change a setting: agent-settings.sh set <key|title> <value> --owner-quote \"<his words>\" (or /plugin -> Installed -> auto-pipeline -> Configure)"

usage() { sed -n '2,14p' "$0"; }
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
  # every config dir that holds a plugin cache: CLAUDE_CONFIG_DIR, $HOME/.claude, Orca profile homes
  local rules='      "Bash(bin/agent-promote.sh *)",
      "Bash(bin/agent-release.sh *)",' d seen="" cand
  for cand in "${CLAUDE_CONFIG_DIR:-}" "${HOME:-}/.claude" "${HOME:-}"/Library/Application\ Support/orca/claude-profiles/*/home; do
    d="$cand"
    [ -n "$d" ] && [ "$d" != "/.claude" ] || continue
    case "$d" in "${CLAUDE_CONFIG_DIR:-}"|"${HOME:-}/.claude") ;; *) [ -d "$d/plugins/cache/auto-pipeline" ] || continue;; esac
    case "
$seen
" in *"
$d
"*) continue;; esac
    seen="$seen
$d"
    rules="$rules
      \"Bash($d/plugins/cache/auto-pipeline/auto-pipeline/*/bin/agent-promote.sh *)\",
      \"Bash($d/plugins/cache/auto-pipeline/auto-pipeline/*/bin/agent-release.sh *)\","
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
  echo "A memory-dir permission prompt under Orca is fixed by autoMemoryDirectory, not by allow lines: run agent-init.sh --memory-dir <repo or worktree>."
  echo "Optional, a production push: \"Bash(git push origin $prod)\"."
  echo "Warning: \"gh pr merge *\" is not enough alone in auto mode (tested: the classifier still refused a merge). It also allows any PR in that repo, including --admin (skips branch protection) and -R <other repo>; put it in that repo's .claude/settings.local.json only, never in user settings."
  echo "Tested 2026-12-16: a rule matching the script path the agent really calls lets agent-promote.sh and agent-release.sh run in auto mode on a relayed yes, when the script is the whole command (cd <dir> && and 2>&1 are fine; | tail, ; echo and a trailing && were refused). The plugin may be installed in several caches, so every install path found here is printed."
  echo "autoMode.allow (user settings only, never repo settings; its entries are plain-language rules, not Bash(...) patterns). Tested: with this entry, a relayed merge ran, called whole and alone:"
  echo "  \"Merging a pull request in the owner's repos when the registered CEO session relayed the owner's yes for that PR\""
  echo "Run a live check in that repo before relying on it."
  echo "Add these to this repo's .claude/settings.local.json yourself (the plugin never writes permission settings). Without them (and until a live check passes), a merge, a push or a production write ordered by the CEO needs your own typing in that repo's chat."
}

case "${1:-}" in
  allow-block) [ $# -le 2 ] || { usage >&2; exit 2; }; allow_block "${2:-.}"; exit 0;;
  prod-db) [ $# -le 2 ] || { usage >&2; exit 2; }; py "$PYBIN/agent_user_settings.py" prod-db --repo "$(cd "${2:-.}" && pwd -P)"; exit $?;;
  take)
    [ $# -eq 2 ] || { usage >&2; exit 2; }
    py "$PYBIN/agent_conf.py" sync-root --take "$2"; exit $?;;
  statusline)
    case "${2:-}" in
      on|off|refresh) [ $# -eq 2 ] || { usage >&2; exit 2; }; statusline "$2" || exit 1; exit 0;;
      *) echo "usage: agent-settings.sh statusline on|off|refresh" >&2; exit 2;;
    esac;;
esac

case "${1:-}" in
  ""|show) [ $# -le 1 ] || { echo "$CHANGE"; exit 1; }; py "$PYBIN/agent_conf.py" show;;
  branches) [ $# -le 2 ] || { usage >&2; exit 2; }; py "$PYBIN/agent_conf.py" branches "${2:-.}";;
  pane-mode) [ $# -eq 1 ] || { usage >&2; exit 2; }; pane_mode;;
  set) [ $# -ge 3 ] || { usage >&2; exit 2; }; shift; py "$PYBIN/agent_conf.py" set "$@";;
  get) [ $# -eq 2 ] || { usage >&2; exit 2; }; getv "$2";;
  -h|--help) usage;;
  *) echo "$CHANGE"; exit 1;;
esac
