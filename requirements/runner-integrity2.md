# runner-integrity2: the full run says which files did not run; a local nightly reads full_cmd from its own commit

Owner 2026-11-30 approved (batch B3, B4). Follows runner-integrity (2026-11-27). Two ideas from the reviews of 2026-11-26.

## Today

- B3 (found: a test file whose tests are all skipped, or that ends the process at import with exit 0, counts green). runner-integrity already made run2 red for most of it: NOT LISTED (exit, exception, failed import, no tests at import) and ALL SKIPPED (every started test skipped, `all_skip_ok` is the one honest exception). What is left: (1) a file that run2 cannot split by its classes (load_tests) and that runs zero tests (its tests appear only in the real run) passes: the count check is skipped for it and it is not "all skipped" either; (2) the three kinds are three different lines, none says "not run", and no line sums them up.
- B4: `agent-nightly.sh --start` with full_run_where local or either runs `full_cmd` as read from the main checkout's working tree, but runs it in a scratch worktree of the tip commit. Edit agent_repo.conf without committing and the nightly runs a command its commit does not have (the remote run already reads the commit: `git show <commit>:agent_repo.conf`).

## The rule (decided, logged here)

1. A test file counts as "not run" when it is in the run and no test of it really ran: not listed (NOT LISTED), every started test skipped (ALL SKIPPED), or zero tests ran although the file was in a process (NEW: `NOT RUN: <file>: 0 tests ran`, with its own `  ERROR: <file> (tests.<file>) NOT RUN` line the nightly reads).
2. The run is red while any file is not run. The exception stays `all_skip_ok=<file>: <reason>` in agent_repo.conf (the runner's own honest skips; it also covers the zero-ran case for that file). A file with some tests run and some skipped is fine.
3. When one or more files did not run, the run prints one closing line `NOT RUN (<n> files): <name>, <name>` (names only, not starting with FAIL/ERROR, so the nightly reads each file once from its own ERROR line).
4. The existing lines (NOT LISTED, ALL SKIPPED, the ERROR lines, exit codes) stay as they are.
5. B4: a local nightly run reads full_cmd from the commit it runs (`git show <commit>:agent_repo.conf`). `AGENT_NIGHTLY_CMD` still wins (a proof of the mechanics). A commit with no agent_repo.conf or no full_cmd falls back to the working tree's command, as the remote run does.

## Examples (the failing tests come from these)

- A fixture file with a load_tests that is not listable and whose run has zero tests: run2 exits 1, prints `NOT RUN: <file>: 0 tests ran`, an ERROR line, and the closing line naming it; the same file in all_skip_ok: green.
- A file with all tests skipped, a file that exits 0 at import: red as before and each also named in the closing `NOT RUN (2 files): a, b` line; the other (running) file is not named.
- A file with one test run and one skipped: green, no closing line.
- The nightly record of a red full run names the zero-ran file (failed_tests of the output).
- B4: the working tree's agent_repo.conf says full_cmd=`echo wrong`, the committed one says a command that makes a marker file: after `--start --wait` the marker exists and the status is green. With AGENT_NIGHTLY_CMD set, that command runs.

## Not in this task

The remote machine run, the selection of related tests, `--time` mode.
