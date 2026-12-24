#!/usr/bin/env bash
# agent-test-run.sh — a test run under the memory gate (check-blocks sections 24 and 25).
#
#   agent-test-run.sh --key <key> -- <command...>      "{workers}" in the command = the process count that keeps CPU under the limit
#
# No slots. It reserves its known MB (<git common dir>/agent_test_weights.json; weight.<key>= in agent_repo.conf is only a seed, never written)
# in the machine's reservation list while it runs. An unknown weight starts at once and is monitored: every 0.5 s, over the Max cap RAM/CPU use %
# limit and this run the pick (newest unmeasured first) -> it stops itself, records its peak, waits for room, runs again.
# A wait is capped by AGENT_TEST_RUN_WAIT_S (default 3600), then exit 3 with the ROOM line. Exit code = the command's.
#
#   agent-test-run.sh --key <key> --remote-ok -- <command...>   (deputies and workers pass --remote-ok)
# The run goes to the connected machine (the first of the "Other remote machines" setting) through Orca or ssh (agent_remote.py finds the route): the tree, uncommitted too, as a temp commit
# on refs/agent-run/<...> of origin; output (last 150 lines), exit code and weight come back; ref, worktree and terminal are removed on
# every exit. Any problem (no machine, no room there, push refused, no clone there) runs it HERE with one
# "TEST RUN <key>: runs here: <why>" line. Never remote: --local-only, browser E2E, a repo named in the Configure setting
# "Load: Repos that stay on this machine", test_run_remote=off in agent_repo.conf, AGENT_TEST_RUN_REMOTE=0. A key in serial_keys (default tsc, the API type check) runs one at a time per machine
# ($AGENT_TSC_LOCK, default ~/.claude/api-tsc.lock.d). Without --remote-ok nothing changes.
#   agent-test-run.sh --key <key> --remote-only [--remote-wait <min>] -- <command...>   (an agent under "never local")
# Waits for room on the connected machine (one "remote-only: waiting for room on <machine>: <why>" line a minute), never runs here;
# no room after --remote-wait minutes (default 20), or any other reason to stay here: "remote-only: refused: <why>", exit 4.
#   agent-test-run.sh --key <key> --lock <name> -- <command...>   (a heavy job that must run alone; never build a lock by hand)
# A named machine lock: one run at a time per machine for <name> ([A-Za-z0-9_.-]). The folder <lock dir>/<name>.lock.d
# ($AGENT_LOCK_DIR, default ~/.claude/agent-locks) holds an `owner` line "<pid> <time>". It waits AGENT_TEST_RUN_WAIT_S
# (default 3600) then exit 3 with a ROOM line; a dead owner's lock is taken over; it is released on every exit. A run sent
# to the connected machine takes the lock there (the machine's installed wrapper must know --lock).
# Logic: agent_nightly.py (testrun).
exec python3 "$(cd "$(dirname "$0")" && pwd -P)/agent_nightly.py" testrun "$@"
