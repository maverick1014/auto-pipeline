# release-proof-reuse

Owner 2026-12-31 (typed in the v4-plus session, verified): "even for release it should only check for the previous production changes and current production changes, between them the file diffent changes and only run the test only it affect will do".

## Today

`agent_release_bar.check` (repo fact `release_full_run=off`) runs the related tests of `<production>...<tip>` and the listed guard files. Its result is not stored: `agent-nightly.sh --release-ok` runs them, then `agent-promote.sh` calls the same check and runs them again. v4-plus 2026-12-31: 1007 test files, twice.

## The rule

- A green test run of `check` is stored. A later `check` that would run the same tests on the same code uses it.
- Only the test run (`related_run`) is replaced. Everything else in `check` runs every time, before the stored run is looked at: the task records (a RELATED or GUARD TESTS fail refuses), BATCH REVIEW, the git reads, the owner's words in promote.
- File `agent_release_proof.json` in the git common dir, one record, written with `atomic_write`:
  - `tip`, `prod`: full shas
  - `related` (true/false), `guards` (list): what ran
  - `conf`: hash of the file `agent_conf.conf_file(root)` names (the managed conf in a hub), without `edge=` lines and comments
  - `plugin`: version, plus a hash of `agent_level.py`, `agent_release_bar.py`, `agent_nightly.py`, `agent_conf.py`
  - `links`: one hash over what `link_deps` and `link_files` link from the main checkout: path and content of each `full_link_files` entry (a folder: names, sizes, mtimes); per dependency folder its path and the content of its install state file (`.pnpm/lock.yaml`, `.package-lock.json`, `.yarn-integrity`, `.yarn-state.yml`, `Pods/Manifest.lock`, `vendor/composer/installed.json`, `.dart_tool/package_config.json`; none: the path only). Never the mtime of a dependency folder: test runs write caches there
  - `finished`
- When it is read and written:
  - `tip`, `prod`, `conf`, `plugin`, `links` are read before the run. `related_run` gets the `prod` sha, never the ref name
  - The record is deleted before a whole run starts, so a red or killed run leaves none
  - After a green whole run the fields are read again; one differs: nothing is stored, the green result stands for this call only
  - A reuse never writes the file: `finished` is always the end of the run that ran the whole due set
- It counts only when all of these hold:
  1. `prod` is the commit the production ref names now
  2. `tip` is the tip now: nothing runs. Or `tip` is an ancestor of the tip now and `<stored tip>..<tip>` is docs-only (`docs_only_range`): the small run
  3. it covers the run that is due: `related` is true or no related tests are due, and every guard file that is due is in `guards`
  4. `conf`, `plugin` and `links` are the same
  5. `finished` is not in the future and at most 24 hours old
- The small run, because tests and guards read documents: `related_run` for `<stored tip>..<tip>` with the due guard files. A plan with neither a RELATED TESTS line nor a `NET: RELATED TESTS` line means no related test is due there (only in the small run; the whole run refuses as today). Green: the stored run counts for the rest. Not green for any reason (red, plan refused, timeout): the whole run, and its result decides.
- Any doubt runs the tests: no file, unreadable, not an object, a missing or wrong-typed field, a conf or version that cannot be read (then nothing is stored either). A stored sha must be 40 or 64 hex characters and is resolved with `resolve()` first; empty = the tests run, never a refusal. A git failure on the live reads refuses as today (`GitFailed`).
- A record that cannot be written: one warning line on stderr, the green result stands.
- The release line says it: `, tests of <tip7> reused (<finished>)`.
- `release_full_run=on`: nothing changes. It has its own record (`agent_nightly.json`).

## Examples

| # | Stored green | Now | Result |
|---|---|---|---|
| 1 | tip T, prod P | the same T and P | reused, no test process starts |
| 2 | none | `--release-ok`, then `agent-promote.sh` | one test run in all |
| 3 | T, P | a code commit on T | runs |
| 4 | T, P | a docs-only commit on T | only the guards and the tests that read the document run |
| 5 | T, P | a code commit and its revert on T | runs |
| 6 | T, P | production moved to P2 | runs |
| 7 | T, P | a RELATED TESTS fail line of a merged task was filed after it | refused |
| 8 | T, P | `related_cmd` changed, or a guard file added to `guard_tests` | runs |
| 9 | T, P | an uncommitted `edge=` line in agent_repo.conf | reused; a committed one: as example 4 |
| 10 | T, P, guards only (`related` false) | related tests are due | runs |
| 11 | T, P, `related` true, guards a and b | only the guards are due | reused |
| 12 | T, P | 25 hours later, or `finished` in the future | runs |
| 13 | T, P | the file is empty, `[]`, cut, has no `prod`, `related` is "true" or `guards` is a string | runs |
| 14 | none, the run is red | the check again | runs again, refused while red |
| 15 | T, P | the plugin was updated | runs |
| 16 | T, P | the tip was reset to an older commit | runs |
| 17 | T, P | a docs-only commit that turns a guard or a related test red | refused |
| 18 | T, P | a docs-only commit whose small run cannot be planned | the whole run |
| 19 | T, P | a docs-only commit that no test reads, no guards listed | reused |
| 20 | none | `related_cmd` changed while the green run was going | ok for this call, nothing stored |
| 21 | none | the production ref moved while the run was going | planned against the first sha, nothing stored |
| 22 | T, P | an install changed the installed lock, or a `full_link_files` file changed | runs |
| 23 | T, P | the stored `tip` or `prod` is a sha git does not know | runs, not refused |
| 24 | T, P, 20 hours old | reused, then checked again 5 hours later | runs |
| 25 | T, P | a whole run is killed, then the check again | runs |
| 26 | T, P | BATCH REVIEW is missing or failed | refused, the stored run is not looked at |
| 27 | T, P | `--release-ok` in a linked worktree, publish in the main checkout | reused |
| 28 | none | the record cannot be written | green, one warning line on stderr |
| 29 | T, P, a hub-managed repo | the managed conf changed | runs |

## Known limits

- The record is a plain file in `.git`, like `agent_nightly.json` and the CHECK lines: a forged one is a breach, not something the tool can see.
- A version bump after the check is a code commit in a repo that keeps its version in code: bump first, then `--release-ok`, then publish.

## Defaults (main manager)

24 hours; one record; the small run after docs-only commits, because a release that waits for another repo gets such commits; no new setting. Spec review 2026-12-31: 2 blockers and 4 should-fix, all taken in.
