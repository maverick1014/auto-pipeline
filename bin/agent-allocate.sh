#!/usr/bin/env bash
# agent-allocate.sh — the queue waiter (requirements/machine-pool.md): where does a job go?
#
#   agent-allocate.sh <job kind> [--repo <path>] [--mb N]   one line: <machine|local|queue> <reason>
#   agent-allocate.sh --list [--repo <path>]                read only: this machine and each Extra machine, its repos and size
#
# Job kinds: test, fullrun, task, merge, ... (any word); `e2e` and `local` never go remote. No Extra machines = `local` at once,
# no remote call. Logic: agent_allocate.py. Orca only, never ssh.
case "$0" in */*) _alloc_dir=${0%/*}; [ -n "$_alloc_dir" ] || _alloc_dir=/;; *) _alloc_dir=.;; esac
exec python3 "$(cd "$_alloc_dir" && pwd -P)/agent_allocate.py" "$@"
