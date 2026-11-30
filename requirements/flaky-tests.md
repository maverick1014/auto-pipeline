# flaky-tests — requirements (rule text)

Status: owner approved the batch 2026-11-30. Task `flaky-tests` (todo line, small, checks PR REVIEW, EXAMPLES TEST). Base 284da84 (origin/ap-main-maverick).
Source: agent_ideas.txt lines 13, 19, 21, 26, 27, 43, 57, 68 (2026-11-26 to 2026-11-27) and the reviewer's 2 nightly tests (2026-11-30).

Rule (B5): a flaky test is made deterministic without weakening what it checks: a bound on wall time or memory peak that depends on the machine load becomes a count (process starts, calls, sleeps) or an event the test waits for; live data becomes a fixture; the interpreter's own writes are switched off.

| Test | Cause | Fix |
|---|---|---|
| test_agent_board TestWholeRepo.test_it_writes_nothing | Python wrote bin/__pycache__/*.pyc into the temp copy while the board ran (in this process, or a python the board starts) | in-process `sys.dont_write_bytecode` (already there since 333a459) plus `PYTHONDONTWRITEBYTECODE=1` in the environment for the run; the snapshot stays strict |
| test_agent_room TestTestRun: the monitor stop, the stopped run tried again, the run that is not the pick | the fake RAM switched on wall-clock timers (0.5, 1 s, 2 s) that raced the runner's 0.5 s monitor; under load the order changed | the run itself writes the fake RAM (95 when it starts, 40 when the monitor's SIGTERM stops it); the not-the-pick test waits until each run is listed in the reservation file, then lets "mine" raise the RAM: no timer decides the order |
| test_agent_statusline test_it_is_fast | 2 s wall limit, 3.5 s under load | counts the process starts of the real call (reached 5: bash, dirname, python3, 2 git; limit 6, python3 at most 1, no git asked twice) |
| bin/agent-start.sh comment "is never dropped" (line 1306) | stale | not found any more in the base (already fixed); nothing to do |
| test_agent_release TestRealRepo.test_dry_run_on_this_repo | read the LIVE release tip: the script reads the refs of the repo it sits in, so a release during the run, or a scratch worktree behind the release, turned it red | runs a clone of this commit (with this tree's release script copied in) that has no release ref: "release tip: none", the same ship and left-out checks |
| test_agent_files_fix1 TestDAHangingRemoteCostsOneTimeout | the call count (exactly one hang call, none for the second command) was already the proof; a 10 s wall bound next to it was left | bound 45 s (below the 60 s hang, so it still shows the 1 s timeout cut the call) |
| test_agent_nightly TestC2NightlyIsMonitored.test_the_peak_is_recorded | peak 29 MB under the 50 expected, load | already event based (waits until the reservation shows the 60 MB peak before releasing the process); held 5 parallel runs, no change needed |
| test_agent_estimate_learn test_todo_done_does_not_wait_for_the_backtest | seconds under 6 parallel processes | already proved by order with a gate file; held 5 parallel runs, no change needed |
| test_agent_start TestOncePerSession (4 lock tests, 10 s wall limit) | wall time read 10.3 s on a loaded pc2 | the lock wait is at most 60 tries with one `sleep` each: the test counts the sleeps (at most 60) |
| test_agent_state TestHousekeepTrims.test_an_old_block_is_kept_then_replaced | NOT FOUND. The clock is fixed (AGENT_FAKE_NOW), the env is cleared by run_py, nothing reads the wall time; 5 parallel runs on a loaded laptop (load 12) were green | the guard: the housekeep output and the whole state go into the failure text, so the next one-off can be read. The nightly keeping a failing test's output is runner-integrity2's (tests/run2.py and the nightly), not done here |
| test_agent_nightly test_a_red_full_run_through_run2_names_its_failing_test, test_a_file_run2_cannot_list_is_named_when_it_is_the_only_failure | the fixture copied only tests/run2.py; run2 imports fasttools (842624a), so the copy exited 1 with ModuleNotFoundError. Green in the release run because run2 sets PYTHONPATH to the real tests folder for its children, which hid the missing file; a direct unittest run has no PYTHONPATH | the fixture copies tests/fasttools.py too (a helper, `set_full` untouched) |

B12: `agent-level.sh` lists tests/test_script_speed.py among RELATED TESTS when a line of the quiz in bin/agent-start.sh changes (N, KEY, SALT, QFILES and its list, the *_READS lines, the quiz_body heredoc). The test names no script in the miss of 2026-11-27 (the file was not in the task's branch then); the pin does not depend on that. A change elsewhere in agent-start.sh does not add it by itself.

Examples (tests/test_agent_level.py TestRelated):
1. a quiz question text changes -> RELATED TESTS = tests/test_script_speed.py (the test body names no script).
2. N changes, a question is added, a QFILES entry is added -> the same.
3. a line outside the quiz changes -> none found.
