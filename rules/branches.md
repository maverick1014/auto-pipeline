# Branches, the net, release
Read when: you pick a task's target or base, make an urgent fix, merge into production, end a batch, start or read a nightly or release run, or a full run is red.

R1 (target)
- The target: the user's request decides, read by the approval cases (R8). It says publish or merge to main -> the task, once its own checks pass (its blocks; no full suite), goes straight into the production branch, and the deploy follows by itself (here: the release build; a repo like v4: its own sync)
- No such words, or unclear -> the working branch (ap-main-<name>, setting "Flow: Working branch"); nothing goes to production by itself

R8 (branches, the net, release)
- The full suite is the safety net only: the release run on the working branch and the nightly, never in a task; a heavy test never blocks a merge
- URGENT FIX: branch from the production branch, the smallest fix, PR REVIEW and the light related tests
- Here his verified words at dispatch, read as the publish of that task, are his final yes (W12); no second yes after the fix, and none for a later step or fix round of that task or its batch (rules/approval.md, Scope)
- Then merge to production (`agent-promote.sh --task`; the deploy follows) and merge production back into the working branch
- Outside tasks, the net: NIGHTLY RUN, all tests once every night in the background (`agent-nightly.sh`); it gates nothing
- A failure the nightly finds that the causing task's own RELATED or MODULE run did not find is a selection miss: one line, the test and the merge (`agent-nightly.sh --misses`)
- After two weeks the owner reads the selection miss count and decides whether the nightly goes too
- The watch's housekeep pass starts it once a day after 22:00 (`nightly_hour`) when no heavy test runs; no watch alive: the next session start, when the last run is older than 24 hours
- The repo fact `nightly_auto` (agent_repo.conf): `on` (default) or `off` (no automatic nightly; `--start` and `--release-ok` unchanged)
- A release needs a green full run on the tip of the working branch (or on its parent when the tip only bumps the plugin version): the last nightly on that commit, or one background run; no other pre-release run
- A release also takes a green re-run on the tip (after a sync of production: see the sync line below)
- A red full run whose failures are all "test out of date" (each cited) does not block the release (owner 2026-12-15); a note or an unlabeled entry still blocks
- Only a failed test (one that maps to a test file) can be labeled, never a note or a "not run" row
- Label each: `agent-nightly.sh --outdated "<entry>" --cite "<sha | requirements/<file>.md:<line>>" --todo <task>`; todo add a small fix task first, it runs after the merge
- Then `--release-ok` is ok and names each entry with its todo; `--failures` shows the label
- A "real break" blocks: fixer task, then the full run (`--rerun` when only tests and documents changed)
- His verified words can skip the full run once, for that one commit (his words must be a prompt of their own): `agent-promote.sh ... --skip-full-run-quote "<his words>"` (printed as `OWNER WORDS skip full run`)
- The skip words have their own `--skip-time "<t>"`, `--skip-question "<q>"`, `--skip-relayed-from <folder>` (each optional, each only narrows): they verify apart from the publish words, even from another repo
- `agent-nightly.sh --start` runs the full suite in the background; `agent-nightly.sh --release-ok` only checks that a green run covers the commit
- Where the full run goes: the repo fact `full_run_where` (agent_repo.conf): `either` (default), `remote` (only the connected machine, never here), `local`
- The connected machine is the person's setting "Load: Full run machine" (an Orca environment name); it is never written into a repo file
- `agent-nightly.sh --start` then cuts a worktree of the exact commit there (Orca only), runs `full_cmd` there and records it only when that machine reports the commit it ran
- Optional repo fact `full_setup_cmd` (agent_repo.conf, read from the commit like `full_cmd`, e.g. `pnpm install --frozen-lockfile`): the connected machine runs it first in the fresh worktree, before `full_cmd`
- Optional repo fact `full_link_files` (relative paths, e.g. `lib/config.dart`): the local run symlinks these ignored files into its scratch tree; the connected machine uses `full_setup_cmd`
- A failing setup is a failed run ("full_setup_cmd failed, exit N"); `npm_config_yes=false` is set so npx never waits for a "y"; the local run does not use it (it links the dependency folders itself)
- A different or missing commit, unreadable output or a run cut short is a failed run, never green; the remote worktree and terminal go after success, failure and timeout, a left one at the next start
- `agent-nightly.sh --status` says where the last full run ran; `--release-ok` and the publish take a green run from the connected machine like a local one
- The working branch (setting "Flow: Working branch", default `ap-main-<name>`) is only a branch
- Everything merged or pushed lands there first, never on the production branch by accident: the main checkout is switched to the working branch
- init switches the main checkout of a new repo to the working branch; in a repo that already uses the plugin the main manager switches it at a quiet point after the start's WORKING BRANCH line
- A repo whose working branch exists but whose main checkout is not switched yet: merges go into the production branch as before (section 33 of requirements/check-blocks.md); the gate's base is then origin/<production>
- The working branch is per person (<name> = the git user name in lower case, only letters, digits and "-"): worked out once per clone and stored, pushed to origin
- A task manager or deputy on another machine never derives it again (git user names differ between machines); every brief names the branch
- It belongs to that person: the sweep never deletes it, nobody else merges into it
- Other people publish to the production branch meanwhile: it is merged into the working branch at the start of a batch and again before a publish (`agent-promote.sh --sync`)
- After a sync the publish needs no new full run when every merge of production since the green run is clean (no conflict outside documents); a conflict resolved by hand in any other file -> the full run
- A sync conflict only in files of the repo fact `sync_union` keeps both sides' lines (working branch first); any other conflict: the sync waits
- Batches: tasks given together merge into the working branch; when the last one of the batch is merged, ONE full suite runs on the working branch (`agent-nightly.sh --start`)
- A red batch run goes to a new fixer agent, never back to the builder
- The fixer is a normal task: todo add first, a brief with target, base and both branches, its own PR REVIEW and gate; then `agent-nightly.sh --start` again
- Production from the working branch: only on the owner's approval (verified words) and only from a green commit: `agent-promote.sh --owner-quote "<his words>" --means "<what you read>"`
- A repo with a release build runs it right after, so merged to production = published
- RELEASE RUN: the full suite runs once on the working branch before such a publish (the batch run on that commit counts)
- Release run failures: `agent-nightly.sh --failures` names, for each failing test, the merge that introduced it (it runs that test across the merges since the last green run)
- A red full run whose fix changed only test files and documents: `agent-nightly.sh --rerun` (failed + changed + guard + doc-reading tests); green counts for the publish; any code change needs the full run
- `full_cmd` prints `FAIL: <repo-relative test file> [text]` per failing file (a re-run needs it); repo fact `related_not_run` = the text `related_cmd` prints for a file it did not run (re-run red)
- A step that fails without naming files prints `FAIL: <step> exit <n>` (no file: full run); repo facts `rerun_cmd` (default related_cmd) and `scan_marks` (tests that scan the tree join the re-run)
- Repo fact `rerun_skip=<glob>,<glob>`: matching files the re-run adds are dropped (a failed or changed one that matches refuses)
- The new fixer agent gets the test, the merge and that task's requirement, and labels each failure
- "test out of date": update it, cite the requirement line or commit that changed the behaviour on purpose; "real break": fix the code
- No check is deleted without a twin; the fixer's report is a table of these labels: test | merge | task | label | cite or fix
- RELEASE SMOKE after every release: a session on the released version (after /reload-plugins, or a fresh one) uses it for real (start, one subagent launch and finish, the user-facing flows that changed)
