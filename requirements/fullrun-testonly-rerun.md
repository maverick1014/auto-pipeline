# fullrun-testonly-rerun: after a red full run, a test-only fix needs no second full run

Cross-repo task from the v4-plus main manager. Owner order relayed and verified here (v4-plus transcript, typed 2026-12-02 14:15): "1. ok" to "1. 把这个改进加进 auto-pipeline 工具的待办？**建议：** 加。像今天这种情况每次可以省约 30 分钟，也不会少检查任何程序代码。" (Add this improvement to the auto-pipeline todo? Recommendation: add. It saves about 30 minutes each time, and no program code goes unchecked.)

## The case (v4-plus, 2026-12-02)

The full run on 0a8e160f2 was red in one file only (`apps/plus/lib/utils/r19-01-hardcoded-english.test.tsx`, an out-of-date guard); every other test passed. The fix 0129e5f3a changed only that test file. The publish still needed a 30-minute full run, because `--release-ok` wants a green full run on the tip.

## Today

- `agent-nightly.sh --release-ok` (read by `agent-promote.sh`) needs a green run on the tip of the working branch, or on its parent when the tip only bumps the plugin version.
- After a red full run, any commit means a new full run.

## The rule

New command `agent-nightly.sh --rerun`. `--start`, the automatic nightly (`--due`) and every other caller stay as they are: they always run the full suite.

Base: the last finished record is a red FULL run on commit R (not an override, not stopped, not running), or a red re-run that stands on such a full run R (the chain always ends at a red full run).

`--rerun` starts only when every point holds; else it prints one line `NIGHTLY: full run needed: <reason>` (the reason names the first file or entry that blocks), starts nothing, exit 1:
1. R is an ancestor of the tip of the working branch.
2. Every change in `git diff --no-renames --name-status R <tip>` is an added or changed (A or M) test file. A test file is what `agent_level.is_test_file` says (a test name such as `test_*.py`, `*_test.*`, `*.test.*`, `*.spec.*`, and a code extension). Its path holds only `A-Z a-z 0-9 . _ / -` and does not start with `-`.
   - One exception, as `released_commits` today: `.claude-plugin/plugin.json` when R and the tip differ only in its version value (`version_only`).
   - Everything else needs the full run: a deleted, renamed or type-changed file; config (`agent_repo.conf`, `conftest.py`, `jest.config.*`, any CI or test config, and every file named in `test_config` of `agent_repo.conf`, also when its name looks like a test); a test helper, fixture, snapshot or runner that is not a test file by that name (here `tests/run2.py`, `tests/sharedrepo.py`); product code; docs.
3. Every failed entry of the base full run (and of the red re-run, when the base is one) maps to a test file that exists at the tip:
   - a python test id, as `test_file()` maps it today;
   - else the first token of the entry that is a path existing at the tip and is a test file.
   - An entry that is a note (`NOTE_PREFIXES`: `full_cmd exit`, `full_setup_cmd failed`, `the connected machine`, `no room ...`, the `... and <n> more` count line) or maps to nothing: full run. A run that was cut off, broke on infrastructure or listed too many failures to name them all never qualifies. An empty failed list: full run.
4. No planned file (below) is named in `all_skip_ok` of `agent_repo.conf`: such a file runs its tests only in the full run and skips them when named, so a re-run would prove nothing.
5. `related_cmd` is set in `agent_repo.conf` at the tip.
6. No `AGENT_NIGHTLY_CMD` override is set (an override run never counts, as today).

The planned files, sorted, each once:
- (a) the test files of the failed entries (point 3);
- (b) the test files added or changed since R;
- (c) the repo's `guard_tests` (tree-scanning tests may read test files);
- (d) every test file at the tip whose source names a changed test file (its path, its base name, or its stem of 4 or more characters; `git grep -l -F` on the tip, so it stays fast on a large repo).

The run: the same path as the full run, only the command differs.
- `related_cmd` filled with the planned paths, each path one shell-quoted word.
- Placement by `full_run_where` (the connected machine first), a scratch worktree of the exact tip, `full_setup_cmd` first on the connected machine, the memory monitor, the run lock.
- A different or missing commit, unreadable output or a run cut short is a red re-run, never green.
- Its own weight key `rerun`: it never writes the `nightly` weight.
- Green = exit 0 and no "not run" line (below). Red = the failed tests read from the output, as the full run reads them.
- New optional repo fact `related_not_run` (agent_repo.conf, read at the tip): the plain text the repo's `related_cmd` prints for a named path it did not run (v4-plus: `skipped (no runner)`). Empty or missing = no such check. When an output line holds that text and names a planned file that is a test file, the re-run is red, its failed entry `not run: <path>`. A planned guard test that is not a test file by name is not judged so (every task's GUARD TESTS runs it the same way).

The record (the nightly status file): `kind: rerun`, `commit` (the tip), `result`, `failed`, `base` (R), `base_failed` (the failed list of the full run on R), `base_finished` (its finish time), `tests` (the planned files), `why` (one line: "only test files changed since the red full run on R: <files, first 5, then + n more>"), `where`.
- A green re-run sets `last_green` to the tip; a red one keeps the old `last_green`.
- A re-run never records a selection miss (a miss is a finding of a full run only).

Readers:
- `--release-ok` takes a green re-run on the tip like a green full run. Its line names it: `NIGHTLY: release ok: green on the commit released <tip7> (test-only re-run of <n> files after the red full run on <R7>)`. `agent-promote.sh` prints that line before it publishes, so the publish output shows what was re-run and why.
- `--release-ok` refusing after a red run: when `--rerun` would start on the tip, its fix text says `run agent-nightly.sh --rerun (only test files changed since the red full run on <R7>)`; else `--start` as today.
- `--status` shows the kind: `NIGHTLY: green <tip7> <time> on a <where> (re-run of <n> test files after the red full run <R7>)`.
- `--due` counts full runs only: a re-run record never stands in for the night's full run (its schedule reads `base_finished`).
- `--failures` on a red re-run works as on a red full run.

## The failure lines a full run must print

The re-run needs the failing test FILES of the full run. The reader takes them from lines the full run prints (locally and on the connected machine): `FAIL: <test id or path> ...` and `ERROR: ...` (unittest, run2.py), `FAILED <path>::...` (pytest), as today. A repo whose `full_cmd` prints only its exit code (`full_cmd exit 1`) or writes the runner output to its own log files gets no re-run: the full run, as today.
- The contract, for any runner: one line per failing test file, `FAIL: <repo-relative path>` (more text after one space may follow, e.g. `FAIL: apps/plus/lib/utils/x.test.tsx > suite > case`). Paths relative to a sub-package (jest, vitest print them so) and project labels (`jsdom`) are the repo's own script's job to turn into this form.
- v4-plus (their part, sent back to their manager): `scripts/test-full.sh` prints that line for each failing file of each step (web: `apps/plus/<path>`, jest: `apps/plus-api/<path>`) to its standard output, besides its step logs.

## Rule text

- rules/branches.md: one line after the release run failures lines: a red full run whose fix changed only test files is re-checked with `agent-nightly.sh --rerun` (failed + changed test files + guard tests on the tip); green counts for the publish; any other changed file needs the full run. One line for the failure-line contract of `full_cmd`.
- skills/merge/SKILL.md step 9: after the fixer, `--rerun` when `--release-ok` names it, else `--start`.
- rules/map.md: `--rerun` in the agent-nightly.sh lines.

## Decided by the main manager (the open points of the brief)

- A test file is `agent_level.is_test_file`, the same test the merge gate's DIFF SCAN uses. Config files never count, also when they live in a test folder.
- A cut-off, stopped or infrastructure-red run never uses this path: it needs a full run.
- The re-run only follows a RED full run. A green full run followed by a test-only commit still needs the full run: that wider "top-up" was built and dropped on 2026-11-26 (requirements/release-check-loosen.md, Outcome); its holes are closed here by points 2-4, the quoted paths, the guard tests and (d).
- The proof is as strong as the repo's `related_cmd` runner, the one every task's RELATED TESTS uses. Here it is `tests/run2.py`, the same runner as the full run, and it makes a file that ran 0 tests red (NOT RUN).
- Stop rule: if the CORE REVIEW finds a case where the re-run is green and a full run on the same tip would be red, and two fix rounds do not close it, the feature is dropped and the v4-plus manager gets DONE FAIL.

## Examples (the failing tests come from these)

1. Red full run on R, failed `test_x (tests.test_a.T)`; one commit changes `tests/test_a.py`: `--rerun` runs `related_cmd` with `tests/test_a.py` and the guard tests on the tip; green: `--release-ok` passes on the tip and its line names the re-run, R and the file count; the record holds base, tests, why.
2. The same, but the commit also changes `bin/x.py`: `--rerun` refuses `full run needed: bin/x.py is not a test file`, starts nothing, exit 1; `--release-ok` refuses with the `--start` fix text.
3. Changed `tests/run2.py`, `conftest.py`, `agent_repo.conf`, `jest.config.js`, `tests/fixtures/a.json`, or `README.md`: full run.
4. Base failed list `["full_cmd exit 1"]`, `["the connected machine: the run stopped half way, ..."]`, or one that ends with `... and 3 more failing rows`: full run.
5. A failed entry naming a path, e.g. `apps/plus/lib/utils/r19-01-hardcoded-english.test.tsx > suite > case`: maps to that file when it exists at the tip and is a test file.
6. A test file deleted or renamed since R: full run.
7. A changed test file whose path holds a space, `;` or `$(`: full run; that path never reaches a shell.
8. The re-run is red: the record is a red re-run; `--release-ok` refuses. A second test-only commit: `--rerun` may run again (the chain ends at R; (a) adds the red re-run's failed files). A code commit after it: full run.
9. The last full run is green on an older commit and only a test file changed since: `--rerun` refuses (only after a red full run).
10. A green re-run at 22:30 after a full run the night before: `--due` is still true after `nightly_hour` (full runs only).
11. A failed file named in `all_skip_ok`: full run.
12. `tests/test_b.py` imports or names a changed `tests/test_a.py`: `tests/test_b.py` joins the planned files.
13. A test-only fix, then a version-only `plugin.json` bump: `--rerun` runs on the tip; `--release-ok` passes.
14. The re-run runs on the connected machine when `full_run_where=remote`, like the full run; a different commit reported there is a red re-run.
15. `AGENT_NIGHTLY_CMD` set: `--rerun` refuses.
16. A changed file named in `test_config` (e.g. `apps/plus/vitest.setup.test.ts` listed there): full run.
17. A full run (local and remote) whose output holds `FAIL: apps/plus/lib/utils/r19-01-hardcoded-english.test.tsx > R19-01 > case`: its record's failed list holds that entry and point 3 maps it to the file.
18. `related_not_run=skipped (no runner)` and the re-run output holds `tests/test_a.py skipped (no runner)` for a planned test file, exit 0: a red re-run, failed `not run: tests/test_a.py`; the same text for a non-test guard path: no effect; `related_not_run` unset: no effect.

## Not in this task

Which tests a task runs. The full run's command. Who may publish. A top-up after a green run.
