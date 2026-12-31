# Tests
Read when: you write, pick or run a test, run a live test round, or fix a bug a review or check found.

## R8 (tests)
- Standard (owner 2026-12-23, strict; binds every repo with the plugin): W20. Tests stay a cheap guard: light related tests in every task; a bug that a review or check finds gets a small test with its fix

## W3. TDD
- Full lane: the task manager writes the failing tests, the worker writes code until they pass; no test = not started. Fast lane: R1

## W4. Multi-agent tests
- Each task tests only the part it touched: RELATED TESTS are test classes picked by `agent-level` (`<test file>::<Class>`): the classes the task added or changed, the classes that call the changed code, the contract classes; never a wildcard or a whole big file for a small change. GUARD TESTS: the run line `agent-level` prints (a rule file in the diff: the listed guard files whole). MODULE TESTS only when its trigger fires, light ones only; a heavy one goes to the release run or the nightly
- A fix round re-runs only the tests that failed plus the touched test class, and GUARD TESTS when it touches a rule or guard file. The main manager and the merge deputy never re-run tests the task manager passed; on a merge conflict test only the conflicted part
- Batch (owner 2026-12-31): a deputy in a batch tests like any other task. Batch end and release, `agent-nightly.sh --release-ok`, never the full suite: a task's RELATED TESTS pass at its merged head counts; a task without one, or a non-docs direct commit, runs the related tests of production..tip; then the listed guard tests. A heavy set goes to the nightly (`nightly_auto` off: by hand, `agent-nightly.sh --start`)

## S5. Test runs
- Every test run goes through `agent-test-run.sh` (reserves its measured peak MB, a monitor watches it) and caps its own parallelism; one that can run in the background does, by default

## Live test round
- Owner 2026-12-28: "mark it down first. then use alternative way to cover the blocked part and keep going". A round on real windows, a browser or a device runs to its end: each issue is one line (step, seen, expected, way round), the blocked part is covered another way, the next step starts. The failed step stays a fail in the result, also when the way round works; a way round never skips a gate, a guard or a permission check
- Only a hard block pauses the round (no other way, and a later step needs it): fix it at once, then the round goes on from that step by itself. The other issues become tasks after the round
- A round is not a FLOW CHECK or UI CHECK (no 15-minute time box). A builder fixes a hard block through the normal flow, never the agent running the round
- The order for another session says this, and names the line it writes when it is done or stopped; the sender's wait wakes on both, and when nothing new is written for 8 minutes

## W20. Standard
- Tests first, with a red proof, only for money, permission, approval and gate logic; other code: a behaviour test when it pays. A rule-wording change is a doc change: no test run, no EXAMPLES TEST. Tests that run in seconds run on the laptop
- Rubbish, never written and deleted when found: word-check tests (assert a phrase in a rule, skill, doc or page text), count pins (a number of lines, rules or entries), doc tests, tests named after a task or fix round (kept only when they check behaviour, renamed by what they check), duplicates, tests of removed features, demos. Code with zero callers is deleted too; requirement docs stay
- DIFF SCAN flags an added word-check test or count pin unless the line, or the line before it, carries `# keep: <reason>` (`// keep:` in JS, TS, Dart)
