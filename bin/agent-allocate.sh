#!/usr/bin/env bash
# agent-allocate.sh — the queue waiter (requirements/machine-pool.md): where does a job go?
#
#   agent-allocate.sh <job kind> [--repo <path>] [--mb N]   one line: <machine|local|queue> <reason>
#   agent-allocate.sh --list [--repo <path>]                read only: this machine and each other remote machine: route
#                                                           (orca, ssh, orca+ssh, none), which one answers, size, repos
#
# Job kinds: test, fullrun, task, merge, ... (any word); `e2e` and `local` never go remote. No other remote machines = `local` at once,
# no remote call. Logic: agent_allocate.py; a machine is
# reached through Orca or ssh (agent_remote.py).
case "$0" in */*) _alloc_dir=${0%/*}; [ -n "$_alloc_dir" ] || _alloc_dir=/;; *) _alloc_dir=.;; esac
exec python3 "$(cd "$_alloc_dir" && pwd -P)/agent_allocate.py" "$@"
