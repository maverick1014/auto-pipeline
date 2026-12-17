#!/usr/bin/env bash
# agent-secret.sh — secret files without printing them (PRINCIPLES.md R2).
#   agent-secret.sh env-copy <src> <dst> [--set KEY=VALUE]... [--unset KEY]...
# Copies an env file with the changed keys. Prints only "env-copy: <dst> written, N keys changed" (key
# names, never a value). The copy is mode 600. Logic: agent_secret_guard.py.
exec python3 "$(cd "$(dirname "$0")" && pwd -P)/agent_secret_guard.py" "$@"
