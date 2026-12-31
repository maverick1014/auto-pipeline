#!/usr/bin/env bash
# agent-ceo.sh — the optional CEO registry (requirements/relay-verify.md 1, 2, 5).
#   agent-ceo.sh hook        the UserPromptSubmit hook (stdin: the hook JSON): assign / unassign only for his typed
#                            /auto-pipeline:assign-ceo or /auto-pipeline:unassign-ceo; any other prompt: exit 0, silent
#   agent-ceo.sh pretool     the PreToolUse (Bash) hook: when the tool call runs agent-ceo.sh show it completes the
#                            owner's typed assign / unassign if the prompt hook did not; never blocks, no output
#   agent-ceo.sh show        who is the CEO; in a cloud session (CLAUDE_CODE_REMOTE=true, no live registry) the CLOUD CEO
#                            role and its repo list (bin/agent_ceo_cloud.py, requirements/cloud-ceo.md)
#   agent-ceo.sh open-manager <repo> [--why "<words>"]   reopen the main manager of a repo (Orca pane, standard launch, LAUNCH
#                            recorded); refused while a live manager holds the lock (bin/agent-manager-open.sh)
#   agent-ceo.sh assign|unassign   refused: they run only from the prompt hook or the fallback claim (pretool, on show)
# Registry: $HOME/.auto-pipeline/ceo.json. Exit 0 ok, 1 refused (stdout says why), 2 usage.
set -eu
ceo_log() {   # plain bash trace line, never fails the hook
  { mkdir -p "$HOME/.auto-pipeline" && printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$1" >> "$HOME/.auto-pipeline/ceo.log"; } 2>/dev/null || true
}
if [ "${CLAUDE_CODE_REMOTE:-}" = true ] && [ ! -f "$HOME/.auto-pipeline/ceo.json" ]; then   # no registry in the cloud
  case ${1:-} in hook|pretool) exit 0;; esac
fi
if [ "${1:-}" = hook ]; then
  input=$(cat)
  case "$input" in
    *assign-ceo*) ;;
    *) exit 0 ;;
  esac
  # trace only when the prompt is exactly the skill command (the equality the hook checks); a crash here traces anyway
  cmd=$(printf '%s' "$input" | python3 -B "$(dirname "$0")/agent_ceo_registry.py" promptcmd 2>/dev/null) || cmd=assign-ceo
  [ -n "$cmd" ] || exit 0
  ceo_log "prompt hook called ($cmd)"
  last=$(tail -n 1 "$HOME/.auto-pipeline/ceo.log" 2>/dev/null) || last=""
  errf=$(mktemp 2>/dev/null) || errf=/dev/null
  rc=0
  printf '%s' "$input" | python3 -B "$(dirname "$0")/agent_ceo_registry.py" hook 2>"$errf" || rc=$?
  if [ "$rc" -ne 0 ]; then
    now=$(tail -n 1 "$HOME/.auto-pipeline/ceo.log" 2>/dev/null) || now=""
    if [ "$now" = "$last" ]; then
      ceo_log "prompt hook: python exit $rc: $(head -n 1 "$errf" 2>/dev/null | cut -c1-200)"
    fi
  fi
  [ "$errf" = /dev/null ] || rm -f "${errf:?}"
  exit $rc
fi
if [ "${1:-}" = pretool ]; then   # the PreToolUse fallback claim: silent unless the Bash command runs agent-ceo.sh show
  input=$(cat)
  case "$input" in
    *agent-ceo.sh*show*) ;;
    *) exit 0 ;;
  esac
  printf '%s' "$input" | python3 -B "$(dirname "$0")/agent_ceo_registry.py" pretool >/dev/null 2>&1 || true
  exit 0
fi
case "${1:-}" in
  _*) echo "agent-ceo.sh: private subcommands run only from the prompt hook or the fallback claim" >&2; exit 1 ;;
esac
if [ "${1:-}" = open-manager ]; then   # open-manager <repo> [--why "<words>"]: reopen an idle-closed main manager (manager-on-demand)
  shift
  exec "$(dirname "$0")/agent-manager-open.sh" "$@"
fi
if [ "${1:-}" = show ] && [ "${CLAUDE_CODE_REMOTE:-}" = true ]; then   # exit 3: a live registry on this machine, the usual show
  root=${CLAUDE_PROJECT_DIR:-$PWD}
  root=$(git -C "$root" rev-parse --show-toplevel 2>/dev/null) || root=${CLAUDE_PROJECT_DIR:-$PWD}
  rc=0
  python3 -B "$(dirname "$0")/agent_ceo_cloud.py" "$root" || rc=$?
  [ "$rc" -eq 3 ] || exit "$rc"
fi
exec python3 -B "$(dirname "$0")/agent_ceo_registry.py" "$@"
