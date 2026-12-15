#!/usr/bin/env bash
# agent-ceo.sh — the optional CEO registry (requirements/relay-verify.md 1, 2, 5).
#   agent-ceo.sh assign      only when the newest human prompt of this session is his typed /auto-pipeline:assign-ceo
#   agent-ceo.sh unassign    the same with /auto-pipeline:unassign-ceo
#   agent-ceo.sh show        who is the CEO
# Registry: $HOME/.auto-pipeline/ceo.json. Exit 0 ok, 1 refused (stdout says why), 2 usage.
set -eu
exec python3 -B "$(dirname "$0")/agent_ceo_registry.py" "$@"
