#!/usr/bin/env bash
# agent-ceo.sh — the optional CEO registry (requirements/relay-verify.md 1, 2, 5).
#   agent-ceo.sh hook        the UserPromptSubmit hook (stdin: the hook JSON): assign / unassign only for his typed
#                            /auto-pipeline:assign-ceo or /auto-pipeline:unassign-ceo; any other prompt: exit 0, silent
#   agent-ceo.sh show        who is the CEO
#   agent-ceo.sh assign|unassign   refused: they run only from the prompt hook
# Registry: $HOME/.auto-pipeline/ceo.json. Exit 0 ok, 1 refused (stdout says why), 2 usage.
set -eu
if [ "${1:-}" = hook ]; then
  input=$(cat)
  case "$input" in
    *assign-ceo*) ;;
    *) exit 0 ;;
  esac
  printf '%s' "$input" | python3 -B "$(dirname "$0")/agent_ceo_registry.py" hook
  exit $?
fi
case "${1:-}" in
  _*) echo "agent-ceo.sh: private subcommands run only from the prompt hook" >&2; exit 1 ;;
esac
exec python3 -B "$(dirname "$0")/agent_ceo_registry.py" "$@"
