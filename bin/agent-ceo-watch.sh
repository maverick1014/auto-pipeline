#!/usr/bin/env bash
# agent-ceo-watch.sh — the CEO watch: a plain background loop, no LLM call per check (rules/ceo.md).
# The CEO runs it with Bash run_in_background; it exits on the first new event and prints one line per event.
# Setting ceo_watch_min (default 5, 0 = off). Read only: never sends to a pane. The work: bin/agent_ceo_watch.py.
set -u
exec python3 -B "$(dirname "$0")/agent_ceo_watch.py" "$@"
