# tests-to-pc2: a deputy's test and type-check runs go to the connected machine

Owner decision 2026-12-10 (pick #224, option A): a fast-lane deputy (a subagent on the laptop) sends its test and type-check runs to the connected machine when that machine has room; the deputy stays on the laptop. The laptop runs it only when no connected machine has room or the remote path fails: one line says why, never silent.

Why: the v4-plus report of 2026-12-10 (relayed the same day): on 7 Dec the laptop ran out of memory in v4-plus (OOM); deputies' test and tsc runs filled the laptop to 80% memory while the owner tested there.

## The rule

`agent-test-run.sh --key <key> --remote-ok -- <command...>` (deputies and workers pass `--remote-ok`; reviewers never do, they change nothing; without the flag nothing changes, so the machine's own wrapper never sends a run on again).

1. The key must match `^[A-Za-z0-9_.:-]+$` for the remote path (it is typed into a remote shell line, and also shell-quoted there). Another key runs here with one line.
2. The tree of the caller, uncommitted and untracked files too (never ignored ones), becomes a temp commit through a temp index (`read-tree HEAD`, `add -A`, `write-tree`, `commit-tree -p HEAD`); the real index, HEAD and branch are never touched. If any added or changed path is a secret file by `agent_level.secret_file` (`.env*`, `.secrets/`, `*.pem`, `id_rsa*`), nothing is pushed: runs here with `<path> would be pushed`.
3. One line is printed before the push: `sending to <machine> via temp ref refs/agent-run/<key>-<host tag>-<pid>-1 (deleted after)`. The push is inside the script, so permission rules do not see it; the line makes it visible. It is the same class as the task branches deputies already push.
4. The machine is the "Full run machine" setting. The nightly's remote run (worktree create, terminal, wrapper script with markers, cleanup) runs the command there. The worktree is made from `origin/<production branch>` (worktree create does not fetch a new commit); the script then fetches the temp ref and checks it out. A failed fetch prints a marker and END at once: runs here with `could not fetch the temp ref`, within seconds, not after the run limit. The worktree is named `agent-run-<repo>-<pid>-<sha7>-<host tag>`, so the nightly's `--start` never removes it.
5. The setup command (`full_setup_cmd`) and the command both run through the machine's `agent-test-run.sh` (memory gate and monitor); no setup runs outside the gate. No wrapper found on the machine: nothing runs there, runs here with `the test wrapper agent-test-run.sh was not found`.
6. The machine's room wait is short for these runs: `AGENT_TEST_RUN_REMOTE_WAIT_S` (default 60 s), then exit 3 with ROOM; the laptop runs it with `runs here: no room on the machine <name>`.
7. Back: the last 150 lines of output (`AGENT_TEST_RUN_OUT_LINES`; a cut says `... first <n> lines not shown`), the command's exit code (this script's exit code), and the weight (written into the local `agent_test_weights.json` with the same key). A transport failure never changes the contract: it runs here.
8. A key in `serial_keys` (agent_repo.conf, default `tsc`) runs one at a time per machine: on the connected machine the script waits on the lock folder `$AGENT_TSC_LOCK` (default `~/.claude/api-tsc.lock.d`); the laptop fallback takes the same lock folder on the laptop. A lock of a dead pid is taken over by a rename, so only one waiter wins; a run removes its own lock on every exit. Waiting is waiting, not failure.
9. Off: `test_run_remote=off` in agent_repo.conf (per repo), `AGENT_TEST_RUN_REMOTE=0` (per call), `--local-only` (per call), and the Configure setting "Tests: never send these repos to another machine" (user level, repo folder names, default empty). No repo or person names are in plugin code or rules.
10. Cleanup on every exit path (done, failed, TERM/INT/HUP): terminal closed, remote worktree and branch removed, temp ref deleted on origin. A killed run's leftovers (pid in the name no longer alive) are swept by the next run. A cleanup that fails prints one `note:` line (`the next test run removes it`).
11. Runs here with one `TEST RUN <key>: runs here: <why>` line when: a switch above is off, browser E2E (key or command names playwright, cypress, puppeteer, selenium, chrome, e2e), no machine set, machine not reachable, no origin, the temp commit fails, a secret file is in it, the ref push is refused (never another route), no clone on the machine (worktree create fails), the fetch fails, no wrapper there, no room there, or the run broke half way (timeout, unreadable terminal).

## Examples (the tests in tests/test_agent_testrun_remote.py come from these)

- An uncommitted file is read by the command on the machine; the temp ref, worktree and terminal are gone afterwards; the deputy's tree is untouched.
- Exit 4 with 30 lines of output: exit 4 here, the lines printed here. 400 lines: the last 150 and `first 250 lines not shown`.
- Key `tsc || true`: runs here, exit stays the command's.
- An untracked `.env`: nothing pushed, `.env would be pushed`, the secret is not in origin.
- Origin cannot be fetched from the machine: runs here within seconds.
- `full_setup_cmd` set: it runs through the wrapper (`--key setup`); the wrapper gets the 60 s (or env) room wait.
- Switch off (repo, env), `--local-only`, the Configure list, browser E2E, no machine, machine down, no clone, push denied, no wrapper: each runs here with one line, nothing left on origin or the machine.
- SIGTERM during a remote run: ref, worktree, terminal removed.
- Type check (`tsc`): waits while a live pid holds the lock (on the machine and on the laptop), takes over a dead pid's lock, two waiters never run together, releases its own.
