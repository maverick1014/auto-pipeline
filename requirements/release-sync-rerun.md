# release-sync-rerun: a sync of production into the working branch needs no new full run

Cross-repo task from the shop-app main manager. Owner order relayed and verified here (shop-app transcript, typed 2026-12-03 12:23): "send to autopipeline manager to fix this issues. too waste of time". Same prompt: "why i though in autopipeline already fix this issues already, no need everytime main have chages then need torerun the full test ya."

## The case (shop-app, plugin 0.52.0, 2026-12-03)

1. Green full run on 4a58f00. Publish: production had gained PR #360 (code). `agent-promote.sh --sync` conflicted on PROJECT_STATUS.md only, so the sync waited. A hand merge (a7041a5) followed, then `--release-ok` wanted a new full run (26 min on pc2).
2. Publish again: production had gained one commit, docs/AUTO_SYNC_LOG.md (18 lines). The sync merged it (ba2620f), then the publish refused: "the green run no longer covers the tip". Another 26-min full run.

Every production deploy in shop-app writes such a log commit, so a busy production branch can hold a publish for ever.

## History (the owner asked)

Not fixed before. release-check-loosen (2026-11-26) built a top-up run for text-only changes and dropped it after four reviews. fullrun-testonly-rerun (2026-12-02) covers only a red full run whose fix changed only test files. A sync of production was never covered.

## The rule

### A. A sync step, checked from git alone

A sync step is a merge commit S, first parent W (working branch), second parent P, with:
- exactly one merge base B of W and P (`git merge-base --all`), and P an ancestor of `origin/<production>` (after the fetch);
- for every path X where S differs from W (`git diff --no-renames --name-status W S`):
  - W(X) equals B(X) (only production changed it): S(X) equals P(X), a deletion included;
  - W(X) and P(X) both differ from B(X): S(X) equals `git merge-file -p` of W, B, P with no conflict, or, when X matches the repo fact `sync_union`, `git merge-file --union -p`;
  - anything else (a hand edit, a path only the working branch changed, a binary changed on both sides): not a sync step.

### B. The sync chain

G = the commit of the last finished green record (a full run or a green re-run). T = the tip of the working branch. G is an ancestor of T, and every commit on the first-parent line from T down to G (G excluded) is a sync step. The changed files are `git diff --no-renames --name-status G T`.

### C. Production docs only: no run

Docs only: every changed file is a `.md` file outside a test folder (`tests/`, `test/`, `__tests__/`, `__mocks__/`, `__snapshots__/`, `fixtures/`). Its plan:
- the tests the RELATED TESTS picker (`agent_level.related_tests`) names for those files;
- every guard test (`guard_tests`) and every tree-scanning test (scan marks, as `--rerun`) whose source holds the text `.md`.

An empty plan: `agent-nightly.sh --release-ok` accepts T on G's green run, nothing runs, nothing is written. Its line: `NIGHTLY: release ok: green on <G7>; since then only production docs no test reads (<first 3 files> + <n> more)`.

A plan that is not empty: as D, the re-run of those files.

### D. Production code: the sync re-run

`agent-nightly.sh --rerun` also starts on a green base G when B holds and C does not accept. Planned files, sorted, each once:
- (a) the test files added or changed since G (`rerun_test_file`);
- (b) the RELATED TESTS picker over every changed file, deleted ones included;
- (c) `guard_tests`;
- (d) every tree-scanning test file at T (scan marks).

Full run needed (`NIGHTLY: full run needed: <reason>`, exit 1, nothing starts) when:
- a changed file is `agent_repo.conf`, matches `test_config`, or is a dependency, lockfile, CI or test-config file (the picker's `deps` or `ci` kind: the MODULE TESTS all-modules trigger);
- a planned file is in `all_skip_ok`; `rerun_cmd` and `related_cmd` are both unset; `AGENT_NIGHTLY_CMD` is set (as `--rerun` today);
- a changed code file gets no test at all from (a)-(d) (the reason names it).

The run, its placement, its lock, its monitor and its `rerun` weight key: as `--rerun` today. The record: `kind: rerun`, `trigger: sync`, `base` G, `base_failed` [], `base_finished`, `tests`, `why` = `production merged in since the green run on <G7>: <first 5 files> + <n> more`.

Readers:
- `--release-ok` takes a green sync re-run on T: `NIGHTLY: release ok: green on the commit released <T7> (sync re-run of <n> files after the green run on <G7>)`.
- `--release-ok` refusing where D would start: fix text `run agent-nightly.sh --rerun (production merged in since the green run on <G7>)`.
- A red sync re-run: fix text `--start` (the test-only re-run needs a red FULL run as its base).
- `--status`: `(sync re-run of <n> files after the green run <G7>)`. `--due` counts full runs only, as today.

### E. The publish and the sync

- `agent-promote.sh` publish: when its sync merged production in, it no longer refuses outright. It asks `--release-ok` like any tip: C accepts → it publishes in the same call; D → refused with the `--rerun` fix text; else the `--start` fix text.
- New optional repo fact `sync_union` (agent_repo.conf, globs, default empty). A sync conflict (`--sync` or the publish's sync) where every conflicted path matches `sync_union` and is text: each is resolved with `git merge-file --union` (in each conflicting hunk the working branch's lines first, then production's), the merge is committed with git's default message and pushed. Line: `sync: <production> merged into <working> (<short>; union of <files>)`.
- Any other conflicted path, or a binary one: as today (merge aborted, nothing pushed, `sync waits`).

## Accepted limits (inside the owner's words: no new full run each time production moves)

- Production code that breaks the batch through a module no planned test names (an indirect import) is found by the next full run (the next batch run or the nightly), not before the publish.
- A docs file read by a test that neither names it nor holds `.md` (a scan reading every file) is not re-run.
- A sync merge resolved by hand (other than the sync's own union) needs the full run.
- A red full run, then a sync: the full run.
- The MODULE TESTS group commands (`group.<module>`) do not run in the sync re-run; a dependency, lockfile, CI or test-config change needs the full run.

## Examples (EXAMPLES TEST)

1. Green full run on G. Production adds lines to docs/AUTO_SYNC_LOG.md, the sync merges it cleanly, no test names it → `--release-ok` exit 0 with the docs line; the publish pushes in the same call.
2. As 1, but a test file holds the string `docs/AUTO_SYNC_LOG.md` → `--release-ok` refuses with the `--rerun` fix text; `--rerun` plans that test.
3. As 1, but a guard test holds `.md` → `--rerun` plans that guard test.
4. Production changes src/a.py; tests/test_a.py imports it → `--rerun` plans tests/test_a.py, the guard tests and the tree-scanning tests; green → `--release-ok` exit 0 with the sync re-run line.
5. Production changes src/a.py and the working branch changed src/a.py elsewhere; the clean merge-file result equals S → a sync step; the picker's tests run.
6. The sync merge holds a hand edit in src/b.py (the merge-file result differs, or only the working branch changed it) → full run needed, the reason names the merge and src/b.py.
7. Production changes package.json, a lockfile, CI config or agent_repo.conf → full run needed.
8. A plain commit (not a merge) on the working branch after G → full run needed.
9. A merge whose second parent is not reachable from `origin/<production>` → full run needed.
10. Two merge bases (a criss-cross merge) → full run needed.
11. Two syncs after G (docs, then code) → one `--rerun` plans for every file changed since G.
12. The last record is a red full run, then a sync → full run needed.
13. A red sync re-run → `--release-ok` fix text `--start`.
14. A .md file under tests/fixtures/ changed by production → not docs only, it goes to D.
15. `sync_union=PROJECT_STATUS.md`, a sync conflict only in PROJECT_STATUS.md → both sides' lines kept (working first), committed, pushed; that merge passes A.
16. Conflicts in PROJECT_STATUS.md and src/x.py → merge aborted, `sync waits`, nothing pushed (as today).
17. `sync_union` empty or missing → any conflict as today.
18. A production change to a code file that no test names, with no guard or scan-marked test → full run needed, the reason names the file.

## Rule text

rules/branches.md, R8:
- Replace "Other people publish ... and the full suite runs on that result" by:
  - Other people publish to the production branch meanwhile: it is merged into the working branch at the start of a batch and again before a publish (`agent-promote.sh --sync`)
  - After a sync the publish needs no new full run: production docs no test reads → no run; production code → `agent-nightly.sh --rerun` (its tests, the related tests of what it brought, guard and tree-scanning tests); a hand-edited merge, a config or dependency change → the full run
  - A sync conflict only in files of the repo fact `sync_union` keeps both sides' lines (working branch first); any other conflict: the sync waits
- "A release needs a green full run on the tip ..." also names: a green re-run on the tip, or the green run before syncs that brought only docs no test reads.

rules/map.md: the sync re-run in the `agent-nightly.sh --rerun` line; `sync_union` with the repo facts. skills/merge/SKILL.md: the publish step follows `--release-ok`'s fix text.

## shop-app contract

- Plugin version: 0.53.0 (this repo's next release).
- agent_repo.conf: add `sync_union=PROJECT_STATUS.md,docs/AUTO_SYNC_LOG.md` (their own list of files where keeping both sides is right). `related_cmd`, `rerun_cmd`, `guard_tests`, `related_not_run`: as set for fullrun-testonly-rerun. Nothing else.

## Decisions after CORE REVIEW 1 (main manager, 2026-12-03, at be4040e)

Each break is closed by planning more or by the full run; no accepted limit is widened, so no owner question.
- B1 (a test that reads a changed .md by its name parts is never planned): for every changed file (docs and code), plan every test file at T whose source holds its path, its base name, or its stem of 4 or more characters (`git grep -l -F` on T, as (d) of the test-only re-run). For a docs-only sync this list joins the C plan; an empty C plan still means no run.
- B2 (test config and runners count as code): full run needed for a changed file that is
  - named in `full_cmd`, `full_setup_cmd`, `rerun_cmd` or `related_cmd` at G or T (any word of the command that is a path in the repo);
  - `package.json` with any change other than its `version` value;
  - a file whose name holds `setup` (as `rerun_test_file`);
  - `tsconfig*.json`, `jsconfig*.json`, `babel.config.*`, `.babelrc*`, `.swcrc`, `vite.config.*`, `vitest.workspace.*`, `webpack.config.*`, `turbo.json`, `nx.json`, `pnpm-workspace.yaml`, `pyproject.toml`, `setup.cfg`, `Makefile`, `.env*`;
  - a file inside a test folder (`tests/`, `test/`, `__tests__/`, `__mocks__/`, `__snapshots__/`, `fixtures/`) that is not a test file by `rerun_test_file` (a helper, fixture or snapshot).
- B3 (a short-named module is not found): full run needed for a changed code file whose stem is shorter than 4 characters or is `index`, `__init__`, `main` or `mod` (an import names its folder, or a name too short to search).
- Schema and migrations (reviewer question 2): full run needed for a changed `.sql` or `.prisma` file or any file inside a folder named `migrations` or `migration`.
- S1: every git-only refusal (`related_cmd`/`rerun_cmd` unset, `all_skip_ok` of the files known before the picker) comes before `pick_related`.
- S2: `union_resolve` commits with `--no-verify` (a merge commit runs no pre-commit hook either).
- S3: `release_ok` never names `--rerun` while `AGENT_NIGHTLY_CMD` is set (`--start` text, as `rerun_plan`).
- S4: A also checks every path production changed (`git diff --no-renames B P`): where W(X) equals B(X), S(X) must equal P(X). A `-s ours` merge or a dropped production change is not a sync step.
- S5: before it makes its worktree, `pick_related` removes a left `_plan_<pid>` scratch tree whose process is gone (and `git worktree prune`).
- Reviewer note 3: a commit whose only change is a version-only `.claude-plugin/plugin.json` edit counts as a chain step in B (this repo's flow: full run, bump, publish with its sync).
- Examples 19-26 (EXAMPLES TEST): 19 B1 P1 (stem in a joined path) and P4 (base name in a path split in parts); 20 B2 `scripts/full.sh` named in `full_cmd`; 21 B2 package.json `scripts` change, and a `version`-only change that stays allowed; 22 B2 `src/setupTests.ts`, `tsconfig.json`, `tests/helpers.py`; 23 B3 `src/db.py` and `src/index.ts`; 24 `db/migrations/001.sql`; 25 S4 a `-s ours` merge; 26 a version-only bump between G and the sync.

## Decisions after CORE REVIEW 2 (main manager, 2026-12-03, at ccaa7f8; the last fix round)

The name lists keep leaking, so D becomes an allow list: a sync re-run (or the docs no-run) only covers the file classes below; every other changed file needs the full run. A CORE REVIEW 3 break outside the accepted limits drops the feature.
- Allowed classes (anything else: `NIGHTLY: full run needed: <path> is not code, a test, a doc, a style or an asset file`):
  1. docs: `.md` outside a test folder (C);
  2. test files (`rerun_test_file`);
  3. product code: `CODE_EXT` (and `MARKUP_EXT`) files that pass every full-run rule below;
  4. style and asset files: `agent_level.STYLE_EXT`, `agent_level.ASSET_EXT`.
  So data and config files (`.json`, `.yaml`, `.toml`, `.ini`, `.env*`, files with no extension, `locales/*.json`) need the full run. That cost is accepted to keep the gate safe.
- Full run also for (R3, R2): a dotfile (name starts with `.`); a name matching `*.config.*`, `*.conf.*`, `*.preset.*`, `*.workspace.*`; any file inside a folder of `agent_level.SCRIPT_DIRS`; any shell script (`.sh`, `.bash`, `.zsh`); any file in the runner closure: the repo paths named by the words of `full_cmd`, `full_setup_cmd`, `rerun_cmd`, `related_cmd` (at G and T) and by every `scripts` value of every `package.json` at T, then the repo paths named inside those files, recursively (depth 5, at most 300 files; a path token is a word that is an existing file at T, from the repo root or from the naming file's folder).
- R5: migrations and schema use `agent_level.MIGRATION_DIRS` and `agent_level.is_schema_name`, besides `.sql` and `.prisma`.
- R1: a changed doc whose stem is shorter than 4 characters plans every test file at T that holds `.md`.
- Should-fix: the `setup` rule applies to code and config only (`docs/setup.md` stays a doc); the package.json version-only exception compares the file name; the `AGENT_NIGHTLY_CMD` refusal applies to the re-run only, never to the docs no-run accept; `test_22d` also covers the vite config.
- Examples 27-31: 27 R1 `docs/api.md` read through `n + '.md'`; 28 R2 `scripts/steps/lint-step.sh` called by `scripts/full.sh`, and a `tools/check.py` named only inside a package.json `scripts` value; 29 R3 `.eslintrc.json`, `eslint.config.js`, `jest.preset.js`, `locales/en.json`, `Dockerfile`; 30 R5 `alembic/versions/0002_x.py`, `db/migrate/1_x.rb`, `src/db/schema.ts`; 31 `docs/setup.md` docs-only accept, and `apps/x/package.json` version-only.

## Outcome after CORE REVIEW 3 (main manager, 2026-12-03, at b756f26)

The code sync re-run (D) is DROPPED (stop rule: a break in the final review drops it). Round 3 found four more ways a production code file is really part of the runner: a setup file named only in the runner's own config found by convention (`jest.config.*` setupFiles, a package.json `jest` field), a path relative to a folder the runner script `cd`s into, a quoted `bash -c` command, a path behind a shell variable. Each round found another such class; a list or closure of runner files does not end.

Kept, because no review round after their fix found a break in them:
- A, B: the sync step and chain check (with S4, the version-only bump as a chain step).
- C: production docs only (`.md` outside a test folder, not named by a command or the runner closure) → no run when no test reads them; when tests read them (name hits, guard and tree-scanning tests holding `.md`, every `.md` test for a stem under 4 characters, the picker for rule files) → the sync re-run of exactly those tests.
- E: the publish asks `--release-ok` after its sync; `sync_union` conflicts kept on both sides with `--no-verify`.
- The readers' lines and fix texts for these cases.

Changed: any changed file that is not such a doc (code, tests, a `.md` inside a test folder, config, anything) → `NIGHTLY: full run needed: production brought <path>, not only docs (only production docs skip the full run)`; the fix text is `--start`. The code-path helpers that become unused are removed. The D examples (4, 5, 11 code part, 14, 18, 20-30 code cases) assert that refusal instead; none is deleted.

Rule text: "production code -> `agent-nightly.sh --rerun`" becomes "production code or any other file -> the full run"; the sync re-run line names only the tests that read production docs.

## Owner rule after the outcome (2026-12-03; replaces C and D)

Owner words (typed 2026-12-03 in this repo's main manager session): "hermm for this result i not satisfy ya. what i want is when the PR merged to main, exmaple i doing a quick agent for uI fixing, it will also affect the progrmaming code right, then this case i still need to rerun. actually is not needed ya. actually the cases is when both parties is done the testing, then when merging no conflict then can just merge only ya. it is very less possibility caused error. except it have conflict, but if it have conflict with others than document file, then it should have the riskchnaged the same logic. else just pass it will do"

The rule:
- Both sides tested: the working branch by the last green record G (a full run, or a green re-run); production by its own checks (every commit on the production branch counts as tested; default, logged).
- `--release-ok` accepts the tip T with no run when every first-parent commit from T down to G is a version-only `.claude-plugin/plugin.json` bump or a clean sync step. Line: `NIGHTLY: release ok: green on <G7>; since then only clean merges of production (<n> merges, <m> files)`.
- A clean sync step: a merge commit S, first parent W, second parent P reachable from `origin/<production>`, one merge base B; for every path X in `git diff --no-renames W S` and `git diff --no-renames B P`:
  - X is a document (`agent_level.TEXT_EXT`: .md .markdown .txt .rst .adoc) or matches `sync_union`: any content passes (a conflict there, resolved by hand or by union, is fine);
  - otherwise: W(X)==B(X) → S(X)==P(X); P(X)==B(X) or W(X)==P(X) → S(X)==W(X); both changed → S(X) equals the clean `git merge-file` result of W, B, P (no conflict, regular file modes on all sides).
  - Anything else is a conflict resolved by hand or a hand edit in a non-document file → refused: `NIGHTLY: release not ok: merge <S7> changed <path> beyond a clean merge (a conflict outside documents): run agent-nightly.sh --start`.
- Production code, tests, config, dependencies and lockfiles that merge cleanly all pass with no run (owner: "very less possibility caused error").
- Removed: the C and D plans (sync_plan's plans, name_hits, runner_closure, command_words, need_full_file, package_json_changed, pick_related, the sync re-run and its record/readers). `--rerun` stays the test-only re-run after a red full run, unchanged.
- Kept: E (the publish asks `--release-ok` right after its own sync, so a clean sync publishes in the same call; `sync_union` conflicts kept on both sides with `--no-verify`), S4, the version-only chain step.
- Accepted limit (owner): production code that breaks the working branch without a text conflict (a renamed function, a changed dependency or lockfile, a schema change) is found by the next full run (the next batch run or the nightly), not before the publish.

Rule text, rules/branches.md R8: replace the sync bullets by
- After a sync the publish needs no new full run when every merge of production since the green run is clean (no conflict outside documents); a conflict resolved by hand in any other file -> the full run
- A sync conflict only in files of the repo fact `sync_union` keeps both sides' lines (working branch first); any other conflict: the sync waits
and "A release also takes ..." names: a green re-run on the tip, or the green run before clean merges of production.

Examples (EXAMPLES TEST; they replace examples 1-31, every old test file case is turned into one of these or kept as a twin, none deleted without one):
1. Production merges a UI fix (src/Button.tsx, src/Button.test.tsx), the sync is clean → `--release-ok` exit 0 with the clean-merge line; the publish pushes in the same call.
2. Production changes package.json and the lockfile, clean → release ok (owner's limit).
3. Both sides changed src/x.ts in different places, git merges it cleanly → release ok.
4. A conflict in src/x.ts resolved by hand → refused, names the merge and src/x.ts.
5. A conflict only in PROJECT_STATUS.md resolved by hand, no sync_union → release ok.
6. sync_union=PROJECT_STATUS.md: the sync resolves its conflict by union, commits and pushes → release ok.
7. A hand edit in src/y.ts that neither side made (an evil merge) → refused.
8. A `-s ours` merge that drops production's change to src/z.ts → refused.
9. A plain commit on the working branch after G → refused (as today: `--start`).
10. A merge whose second parent is not in origin/<production>, or two merge bases → refused.
11. A version-only plugin.json bump between G and the sync → release ok.
12. A green test-only re-run, then a clean sync → release ok.
13. The last record is red → as today (`--rerun` for a test-only fix, else `--start`).
14. A .txt document changed on both sides and resolved by hand → release ok; a binary file changed on both sides → refused.
15. Two clean syncs after G → release ok, n = 2.
