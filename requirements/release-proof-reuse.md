# release-proof-reuse

Owner 2026-12-31 (typed in the v4-plus session, verified): "even for release it should only check for the previous production changes and current production changes, between them the file diffent changes and only run the test only it affect will do".

## Today

`agent_release_bar.check` (repo fact `release_full_run=off`) runs the related tests of `<production>...<tip>` and the listed guard files. Its result is not stored: `agent-nightly.sh --release-ok` runs them, then `agent-promote.sh` calls the same check and runs them again. v4-plus 2026-12-31: 1007 test files, twice.

## The rule

- A green test run of `check` is stored. A later `check` that would run the same tests on the same code uses it and runs nothing.
- Only the test run (`related_run`) is replaced. Everything else in `check` runs every time, before the stored run is looked at: the task records (a RELATED or GUARD TESTS fail refuses), BATCH REVIEW, the git reads, the owner's words in promote.
- File `agent_release_proof.json` in the git common dir, one record, written with `atomic_write`: `tip`, `prod` (full shas), `related` (true/false), `guards` (list), `conf` (a hash of what `agent_repo.conf` of the main checkout says, without `edge=` lines and comments), `plugin` (version of the running plugin), `finished`.
- It counts only when all of these hold:
  1. `prod` is the commit the production ref names now
  2. `tip` is the tip now, or an ancestor of it and `<stored tip>..<tip>` is docs-only (`docs_only_range`) with no commit in between that touches another path (a revert hides one)
  3. it covers the run that is due: `related` is true or none is due, and every guard file that is due is in `guards`
  4. `conf` and `plugin` are the same
  5. `finished` is not in the future and at most 24 hours old
- Any doubt runs the tests: no file, unreadable, not an object, a missing or wrong-typed field, a sha git does not know. A git failure refuses as today (`GitFailed`).
- A red run or a run that did not finish stores nothing and deletes the stored record.
- A record that cannot be written: one warning line on stderr, the green result stands.
- The release line says it: `, tests of <tip7> reused (<finished>)`.
- `release_full_run=on`: nothing changes. It has its own record (`agent_nightly.json`).

## Examples

| # | Stored green | Now | Result |
|---|---|---|---|
| 1 | tip T, prod P | the same T and P | reused, no test process starts |
| 2 | T, P | `--release-ok`, then `agent-promote.sh` | one test run in all |
| 3 | T, P | a code commit on T | runs |
| 4 | T, P | a docs-only commit on T | reused |
| 5 | T, P | a code commit and its revert on T | runs |
| 6 | T, P | production moved to P2 | runs |
| 7 | T, P | a RELATED TESTS fail line of a merged task was filed after it | refused |
| 8 | T, P | `related_cmd` or `guard_tests` changed in agent_repo.conf | runs |
| 9 | T, P | only an `edge=` line added to agent_repo.conf | reused |
| 10 | T, P, guards only (`related` false) | related tests are due | runs |
| 11 | T, P | 25 hours later, or `finished` in the future | runs |
| 12 | T, P | the file is empty, `[]`, cut, or has no `prod` | runs |
| 13 | none, the run is red | the check again | runs again, refused while red |
| 14 | T, P | the plugin was updated | runs |
| 15 | T, P | the tip was reset to an older commit | runs |

## Known limit

The record is a plain file in `.git`, like `agent_nightly.json` and the CHECK lines: a forged one is a breach, not something the tool can see.

## Defaults (main manager)

24 hours; one record; docs-only commits after the run keep it, because a release that waits for another repo gets such commits; no new setting.
