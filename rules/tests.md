# Tests
Read when: you write, pick or run a test, or fix a bug a review or check found.

R8 (tests)
- Standard (owner 2026-12-23, strict; binds every repo with the plugin): W20
- Tests stay as a cheap guard: light related tests in every task; a bug that a review or check finds gets a small test with its fix (W3)

W3. TDD
- Task manager writes the failing tests → worker writes code → tests pass
- Task managers never write product code; workers never write tests: PRINCIPLES.md (Roles)
- No test = not started
- Full lane only; fast lane → R1

W4. Multi-agent tests
- Tests are organised module → feature
- Each task tests only the part it touched (owner 2026-12-22): RELATED TESTS are test CLASSES, picked by `agent-level` for every repo (printed as `<test file>::<Class>`): the classes the task added or changed (from the diff), the classes that call the changed function or shell subcommand, and the contract classes; a code file with none of these runs its own test file; never a wildcard, never a whole big file for a small change. `related_scope=wide` in `agent_repo.conf` turns this off. The rules tests (GUARD TESTS) run only when a rules/, skills/, agents/, PRINCIPLES.md or GLOSSARY.md file is touched, and then only the guard classes that name the touched file. A fix round runs only the tests that failed plus the touched test class. The full suite runs only at release; a break across files is caught there
- Which tests run follows the blocks (R8): the light RELATED TESTS and GUARD TESTS per task; MODULE TESTS only when its trigger fires, light ones only; a heavy one goes to the release run or the nightly
- Batch (owner 2026-12-17: "when all done only do a single test ya, it will be much more faster then test it 1 by 1"): a deputy runs only the test files it added or changed plus the rules guard tests, as RELATED TESTS, filed with the note "one full run at batch end"; the batch gets ONE full run at the end, before publish; the heavy RELATED set that `agent-level` names is deferred to that run
- Every test run goes through `agent-test-run.sh` (S5)
- The main manager and the merge deputy never re-run tests the task manager already passed. Only on a merge conflict: test the conflicted part
- After a bounce: re-run only the tests that failed and the touched test class, not the suite

S5. Test runs
- Every test run goes through `agent-test-run.sh`: it reserves its measured peak MB while it runs, and the monitor watches it
- One small shared reservation list per machine (every running job: pid, reserved MB; a dead pid frees its entry): two agents, also of different repos, never count the same free memory
- Measured weights live per machine (`agent_test_weights.json` in the git common dir); `agent_repo.conf` `weight.<key>` lines are seeds only
- Every test run caps its own parallelism, e.g. `jest --maxWorkers=2`, `flutter test -j 2`
- Every test run that can run in the background runs in the background by default (Bash `run_in_background`)

W20. Standard
- Tests first, with a red proof, only for money, permission, approval and gate logic. Other code: a behaviour test when it pays
- A rule-wording change is a doc change: no test run, no EXAMPLES TEST
- Tests that run in seconds run on the laptop
- Rubbish: never written, deleted when found. Word-check tests (assert a phrase is in a rule, skill, doc or page text), internal count pins (a number of lines, rules or entries), doc tests, tests named after a task or fix round (kept only when they check behaviour, renamed by what they check), duplicates, tests of removed features, demos
- DIFF SCAN flags an added word-check test or count pin unless the line, or the line before it, carries `# keep: <reason>` (`// keep: <reason>` in JS, TS and Dart)
- Code with zero callers is deleted too. Requirement docs stay
