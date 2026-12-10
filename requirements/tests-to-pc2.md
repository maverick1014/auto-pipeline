# tests-to-pc2: a deputy's test and type-check runs go to the connected machine

Owner decision 2026-12-10 (pick #224, option A): a fast-lane deputy (a subagent on the laptop) sends its test and type-check runs to the connected machine (pc2) when that machine has room; the deputy stays on the laptop. The laptop runs it only when no connected machine has room or the remote path fails: one line says why, never silent. Why: deputies' test and tsc runs filled the laptop to 80% memory while the owner tests there.

## The rule

`agent-test-run.sh --key <key> --remote-ok -- <command...>` (deputies, workers and reviewers pass `--remote-ok`; without it nothing changes, so pc2's own wrapper never sends a run on again).

1. The tree of the caller, uncommitted and untracked files too (never ignored ones), becomes a temp commit through a temp index (`read-tree HEAD`, `add -A`, `write-tree`, `commit-tree -p HEAD`); the real index, HEAD and branch are never touched. It is pushed to `refs/agent-run/<key>-<host tag>-<pid>-1` of origin.
2. The machine is the "Full run machine" setting. The nightly's remote run (worktree create, terminal, wrapper script with markers, cleanup) runs the command there under pc2's own `agent-test-run.sh` (its memory gate and monitor). The worktree is named `agent-run-<repo>-<pid>-<sha7>-<host tag>`, so the nightly's `--start` never removes it.
3. Back: the last 150 lines of output (`AGENT_TEST_RUN_OUT_LINES`), the command's exit code (this script's exit code), and the weight (written into the local `agent_test_weights.json` with the same key). A transport failure never changes the contract: it runs here.
4. A key in `serial_keys` (agent_repo.conf, default `tsc`) runs one at a time on the machine: the wrapper waits on the lock folder `$AGENT_TSC_LOCK` (default `~/.claude/api-tsc.lock.d`), takes over a lock of a dead pid, and removes its own on every exit. Waiting is waiting, not failure.
5. Off: `test_run_remote=off` in agent_repo.conf (per repo), `AGENT_TEST_RUN_REMOTE=0` (per call). On by default.
6. Cleanup on every exit path (done, failed, TERM/INT/HUP): terminal closed, remote worktree and branch removed, temp ref deleted on origin. A killed run's leftovers (pid in the name no longer alive) are swept by the next run. A cleanup that fails prints one `note:` line.
7. Runs here with one `TEST RUN <key>: runs here: <why>` line when: the switch is off, `--local-only`, browser E2E (key or command names playwright, cypress, puppeteer, selenium, chrome, e2e), a Shiyawase repo (origin URL, name or path), no machine set, machine not reachable, no origin, the temp commit or the ref push fails or is refused (never another route), no clone on the machine (worktree create fails), no room there (exit 3 with ROOM), or the run broke half way (timeout, unreadable terminal).

## Examples (the tests in tests/test_agent_testrun_remote.py come from these)

- An uncommitted file is read by the command on the machine; the temp ref, worktree and terminal are gone afterwards; the deputy's tree is untouched.
- Exit 4 with 30 lines of output: exit 4 here, the lines printed here.
- No `--remote-ok`: no orca call at all.
- Room refusal on the machine: one `runs here: no room on the machine` line, the command runs here.
- Switch off (repo, env), `--local-only`, browser E2E, Shiyawase origin, no machine, machine down, no clone, push denied by origin: each runs here with one line, nothing left on origin or the machine.
- SIGTERM during a remote run: ref, worktree, terminal removed.
- Type check (`tsc`): waits while a live pid holds the lock, takes over a dead pid's lock, releases its own.
