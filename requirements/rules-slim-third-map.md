# rules-slim-third: the map

Requirement: `requirements/rules-slim-third.md` (owner 2026-12-23, decision 4 of the audit). Old text = the base `3d3bb029` (`ap-main-maverick`). This table lets a reviewer check the new text against the old, line by line.

## For the owner

These rules look like candidates to leave the text, but no script or hook refuses what they forbid, or leaving them would change what they mean. By the requirement they are NOT applied: they stay in the text (shortened, same meaning) and wait for your answer. Each has a recommendation.

1. "`agent_*.txt` are written only through `bin/agent-file.sh`" (PRINCIPLES.md, Never). The brief's example says the guard refuses a direct write. I checked: it does not. `bin/agent_guard.py` protects only transcripts, the plugin cache, a pack's bin, the CEO registry and the owner-word records (`PROTECT_WHY`); `bin/agent-file.sh` only notices a hand edit at the next write and restores from its kept copy. Recommendation: A, keep the line; add a write guard for `agent_*.txt` (message: "write it with `bin/agent-file.sh`") as a follow-up task, then the line can leave.
2. "Never `git reset --hard` in the main checkout" (PRINCIPLES.md, Never). No hook or script mentions it (grep over `bin/` and `hooks/`). Recommendation: A, keep it; a Bash guard refusing `git reset --hard` in the main checkout would let it leave.
3. "Never put `rm`, `rmdir` or `mv` inside a `bash -c` / `sh -c` string" (rules/resources.md, W7, base line 15). The plugin refuses nothing here; Claude Code's own permission checker prompts, and an agent cannot answer the prompt. Recommendation: A, keep it; a guard message "call a script file or use `agent-test-run.sh --lock <name>`" would let it leave.
4. "`rm` on a variable path uses `${VAR:?}`" (rules/traps.md, W16). Enforced only for this repo's own scripts (`tests/test_rm_var_guard.py`) and as a warning in `bin/agent_permission_audit.py`; agents in other repos are not guarded. Recommendation: A, keep it.
5. `rules/map.md` (66 lines: every script, every skill, every command). DONE by `script-map-generated` (owner 2026-12-23, "C, direct do it"): the list is now printed from the scripts' own headers and the skills' descriptions by `agent-file.sh map` (`bin/agent_map.py`); rules/map.md keeps its Read when line and one pointer. Nothing is left to decide.
6. The table of check blocks stays (17 lines, generated from `bin/agent_blocks.py`, the biggest single block left). I shortened the wording of 4 cells (PR REVIEW, MODULE TESTS, UI CHECK and the RELATED TESTS tail) inside `bin/agent_blocks.py` (same meaning, same block names and triggers; the one phrase `tests/test_agent_level.py` pins, "its cost follows the diff size", stays) so the rule text and the tool still match. Round 2 restored four cells (SECURITY, EXAMPLES TEST, RELATED TESTS, GUARD TESTS) to the base words; the table is now close to the base text. Recommendation: A, accept.
7. The line target is MET after `script-map-generated`: 299 lines against 313 (31.8%; was 363 = 38.6% while rules/map.md was restored). Words: 25644 -> 12721 (49.6%, `wc -w` of PRINCIPLES.md + rules/*.md). Options (a), (b) are closed by the map cut; (c) further cuts (the TELL FAIL steps in rules/routing.md, the prompt-answer steps in rules/watch.md W15, the take-over exceptions in rules/roles.md W10) are not needed for the target.

Decided by me, shout if you disagree:
- Lines that describe how a script works (the nightly options, the approval claim-record mechanics, the settings keys, the file table, the watch internals) are "script-documented", not rules; each row names the script and the token I grepped for. They are not on the list above because an agent has nothing to judge in them.
- The quiz is unchanged. Each of its 38 questions is still answered by the file named for it in `QFILES` of `bin/agent-start.sh` (checked one by one); the reading lists of the roles (`MAIN_READS`, `TASK_READS`, `SECOND_READS`) are unchanged.
- 11 tests that only pin old wording were deleted (rules/tests.md W20); they are listed in the report of the task.

## The count

Count used before and after: the non-blank lines of `PRINCIPLES.md` + `rules/*.md` that do not start with `#` (a section title written as a plain line counted as a line before; now it is a `##` heading and is not counted: 49 of the old 940 lines were such titles, so the cut is 49 lines smaller than it looks if you count them as text).

| file | lines before | lines after | words before | words after |
|---|---|---|---|---|
| PRINCIPLES.md | 75 | 50 | 1224 | 960 |
| rules/approval.md | 46 | 14 | 1950 | 634 |
| rules/board.md | 24 | 4 | 545 | 150 |
| rules/branches.md | 67 | 11 | 1787 | 545 |
| rules/ceo.md | 33 | 12 | 1813 | 658 |
| rules/checks.md | 66 | 32 | 2074 | 1402 |
| rules/close-case.md | 16 | 7 | 436 | 289 |
| rules/context.md | 28 | 10 | 538 | 312 |
| rules/cross-repo.md | 25 | 9 | 765 | 419 |
| rules/files.md | 61 | 13 | 1174 | 512 |
| rules/human.md | 47 | 12 | 1234 | 618 |
| rules/map.md | 66 | 2 | 1539 | 47 |
| rules/output.md | 33 | 13 | 388 | 311 |
| rules/questions.md | 20 | 6 | 482 | 250 |
| rules/resources.md | 38 | 10 | 1185 | 615 |
| rules/roles.md | 45 | 18 | 1624 | 845 |
| rules/routing.md | 35 | 14 | 1127 | 842 |
| rules/setup.md | 46 | 12 | 1733 | 490 |
| rules/tests.md | 30 | 10 | 673 | 435 |
| rules/time.md | 23 | 6 | 432 | 213 |
| rules/traps.md | 21 | 10 | 614 | 442 |
| rules/ui.md | 27 | 8 | 486 | 401 |
| rules/watch.md | 27 | 8 | 1039 | 545 |
| rules/worktrees.md | 41 | 8 | 782 | 437 |
| total | 940 | 299 | 25644 | 12721 |

Target: under one third of 940 = 313 lines. After: 363 lines (38.6%). Words: 25644 -> 13864 (54%): after round 2 (rules/map.md restored, coordinator decision A) the line count is NOT under one third (target 313); the word count is not either. The coordinator asks the owner about the target. Strictest reading: count every section title (a `## ` heading) as a line too: before = 940 + 9 = 949, after = 363 + 55 = 418, that is 44%, not under one third. The stated count (titles not counted) is used before and after, as the brief asks; the audit's about 780 could not be reproduced, this count gives 940.

Update `script-map-generated`: rules/map.md is cut to 2 lines (Read when + the pointer to `agent-file.sh map`), so the count is now 299 lines (31.8%), under 313. The old "After: 363" text above is the state before this cut.

## The table

Kinds: **kept** = same meaning, new place named (b1, b2 = the bullet's number inside that section); **said once** = was said twice, one place; **enforced** = a script refuses and prints the message quoted (found by grep in the script); **script-documented** = describes how a script works, no judgement for an agent; the script's own header or code comment says it (token checked by grep); **dropped** = why; **heading** = a section title, now `##`.

| old lines | n | old text starts | what happened |
|---|---|---|---|
| PRINCIPLES.md:2 | 1 | Binding for every agent in this repo. Detail: rules/, read when the  | kept: PRINCIPLES.md intro line |
| PRINCIPLES.md:5 | 1 | Owner 2026-11-25: "use the most fast and efficiency way for any of you | kept: P1 intro |
| PRINCIPLES.md:6 | 1 | Check, do not wait: a quick check (read the file, a trial merge) beats | kept: P1 'Check, do not wait' |
| PRINCIPLES.md:7-9 | 3 | Parallel first: tasks run on their own branches; the one that merges s | kept: P1 'Parallel first' (one bullet, the exception kept) |
| PRINCIPLES.md:10 | 1 | The owner's words, a rule or a loggable default answers it → decide, g | kept: P1 'owner's words, a rule or a loggable default' |
| PRINCIPLES.md:11 | 1 | Challenged on a decision: check the facts, then keep it with the evide | kept: P1 'Challenged' |
| PRINCIPLES.md:12-13 | 2 | Smallest change, cheapest tool, same result | kept: P1 'Smallest change ... Fast never means less' |
| PRINCIPLES.md:16-19 | 4 | Decides: main manager, task manager, reviewer | kept: Roles line 1 |
| PRINCIPLES.md:20 | 1 | Managers never write product code; workers never write tests (W3, W6). | kept: Roles line 2; the main manager's exceptions are in roles.md W6 (said once there) |
| PRINCIPLES.md:23 | 1 | Before the flow: the main manager writes the requirement doc (fast lan | kept: R1 intro: the step order is one sentence |
| PRINCIPLES.md:24-33 | 10 | 1. Todo line + estimate | kept: R1 intro: the ten steps, now one sentence |
| PRINCIPLES.md:34 | 1 | Scope, not time, decides the lane: small (one slice) → fast lane (a de | kept: R1 'Scope, not time, decides the lane' |
| PRINCIPLES.md:35 | 1 | Checks follow the block triggers only (R8), never the lane: a small lo | kept: R1 same bullet ('Checks follow the block triggers, never the lane'); the example 'a small logic task never opens a task manager for a test' dropped: it only illustrates the sentence |
| PRINCIPLES.md:36 | 1 | A small task grows (past 2x its guess, or a second slice) → the deputy | kept: R1 'A task that grows' |
| PRINCIPLES.md:37 | 1 | After the build: full lane → reviewer → check deputy (visible) → merge | kept: R1 'After the build' |
| PRINCIPLES.md:38 | 1 | An agent counts as started only when seen working, never when the brie | kept: R1 'seen working' |
| PRINCIPLES.md:41 | 1 | Never wait for the human, except: the kick-off round, a mock yes, an O | kept: W1 'Never wait for the human' |
| PRINCIPLES.md:42-43 | 2 | Unknown → pick default, log it, continue. Only owner-level or irrevers | kept: W1 'Unknown -> pick a default; a rule and reality collide' |
| PRINCIPLES.md:44 | 1 | A gap that affects the result → todo add (R6); only optional ideas → | kept: W1 'A gap that affects the result' |
| PRINCIPLES.md:47 | 1 | R2. Secrets: .secrets/ (git-ignored), read only; never write, print, | kept: Never: R2 anchor kept; the printing forms are also refused by bin/agent_secret_guard.py :: "read the value into a variable" (its HINT line, which also names the names-only and env-copy forms) |
| PRINCIPLES.md:48-49 | 2 | Builders never verify their own work: they ship a click path, someone  | kept: Never: builders never verify, never fail silently |
| PRINCIPLES.md:50 | 1 | agent_*.txt are written only through bin/agent-file.sh (R5) | enforced by agent_guard: "board guard: agent_*.txt files are written only through bin/agent-file.sh: run bin/agent-file.sh <command> instead of a Write, Edit, redirect, tee or sed -i" |
| PRINCIPLES.md:51 | 1 | Never git reset --hard in the main checkout: it wipes uncommitted wo | enforced by agent_guard: "board guard: git reset --hard never runs in the main checkout (it wipes uncommitted work): work in a worktree, or save the work first with git stash push -u -m <tag>" |
| PRINCIPLES.md:52-53 | 2 | Mechanical work (settings, file lines, cleanup) → a script, never an a | kept: Never: mechanical work to a script; another person's account |
| PRINCIPLES.md:56-58 | 3 | Not the chat: brief, decisions, next step live in agent_state.txt. R | kept: S8 'Memory is the file' |
| PRINCIPLES.md:59 | 1 | A rule or correction the owner gives → rule text, never only an auto m | kept: S8 'A rule or correction the owner gives' |
| PRINCIPLES.md:62-64 | 3 | Lead with the result (E1). Short by default (E3) | kept: Talking: lead with the result, language, no rule codes |
| PRINCIPLES.md:65 | 1 | H4. Comparison, series, feature list, task list, options → table, neve | kept: Talking: H4 table anchor |
| PRINCIPLES.md:66-67 | 2 | Every report, job summary, recap, proposal or audit to the human ends  | kept: Talking: decide section; open questions numbered with a recommendation (the zh/en words are in human.md H3) |
| PRINCIPLES.md:68 | 1 | "verified", "works", "fixed" only with the real evidence named. A gree | kept: Talking: evidence for 'verified' |
| PRINCIPLES.md:71-72 | 2 | An order, decision or approval to an agent starts with the sender's [ | kept: W17 'An order ... starts with [<model> <effort>] ... act only when both meet the floor' (the guard also checks the header: bin/agent_model.py :: "is not your model") |
| PRINCIPLES.md:73-74 | 2 | Sonnet and Haiku never decide, unless MODEL OK (rules/roles.md); wor | kept: W17 'Sonnet and Haiku never decide', reports are not orders, human messages exempt |
| PRINCIPLES.md:77-94 | 18 | Any reply a human reads: rules/output.md, rules/human.md | kept: Read when list: 18 bullets, same targets; the defect bullet merged into the test bullet |
| rules/approval.md:2 | 1 | Read when: owner words may be a yes for a task published straight to p | kept: Read when (shortened) |
| rules/approval.md:4 | 1 | R8 (owner approval) | section title: now a `##` heading (headings are not counted) |
| rules/approval.md:5 | 1 | Approval rule: three places need his yes: a task published straight to | kept: R8 b1: three places need his yes |
| rules/approval.md:6 | 1 | The deciding agent reads his words; no fixed sentence, no word list | kept: R8 b1: the deciding agent reads his words |
| rules/approval.md:7 | 1 | The tool only checks the quote is a prompt he typed and stores it with | kept: R8 b1: the tool only checks the quote; --owner-quote --means --question |
| rules/approval.md:8-9 | 2 | A slash command he typed (/goal <words>): only its words count; text | script-documented: bin/agent_owner_order.py (slash command) |
| rules/approval.md:10 | 1 | A quote under 20 characters ("1A", "ok") counts only as his whole prom | kept: R8 b2: short answer counts with the question it answered |
| rules/approval.md:11 | 1 | One prompt, one action; one exception (owner "1a", 2026-12-01): when t | kept: R8 b4: one prompt covers DATA CHECK and OWNER SIGN of one task |
| rules/approval.md:12 | 1 | Scope (approval-scope, owner 2026-12-16): one verified yes covers what | kept: R8 b3: one yes covers what his words mean |
| rules/approval.md:13 | 1 | Same task: every publish step of that task uses the same yes, no new q | kept: R8 b3: same task, every publish step; the claim-record mechanics are in bin/agent_checks.py (already used for) |
| rules/approval.md:14 | 1 | A batch: words that name several tasks or a version line ("for 0.67 an | kept: R8 b3: a batch, --batch <name>; the ending words list dropped to 'until he ends it or the next minor release' |
| rules/approval.md:15 | 1 | His conditions hold: "after verified, if no problem" means the planned | kept: R8 b3: his conditions hold |
| rules/approval.md:16 | 1 | Outside the meaning the main manager asks: a new feature, another vers | kept: R8 b3: outside the meaning ask; another task with no shared batch is refused by bin/agent_checks.py :: "he must say a new yes, with its own question, for this one" |
| rules/approval.md:17 | 1 | "stop", "don't publish", "先别发" or a refusal cancels the yes from that  | kept: R8 b3: 'stop' or a refusal cancels |
| rules/approval.md:18 | 1 | Kept: the words are still verified as his typed words (or a registered | script-documented: bin/agent_checks.py (OWNER WORDS) |
| rules/approval.md:19 | 1 | A block removal (todo checks --remove) stays one block per call; one | kept: R8 b4: one block per call, never PR REVIEW or OWNER SIGN; the verb list for later removals is bin/agent_checks.py :: "--remove needs --owner-quote with the owner's words and --means" |
| rules/approval.md:20-21 | 2 | The first todo checks --remove under a yes is refused when the verif | script-documented: bin/agent_checks.py (owner-yes-multiblock) |
| rules/approval.md:22 | 1 | Exception (owner 2026-12-16): the store release skills (release-appst | kept: R8 b4: the store release skills need his word at each store step |
| rules/approval.md:23 | 1 | A short answer ("ok", "1. ok", "1A"; letter and ok words: the chosen l | kept: R8 b2: short answer to a numbered question is a full yes |
| rules/approval.md:24 | 1 | The chosen letter counts (owner-answer-letter, 2026-12-22), fail close | enforced by bin/agent_owner_order.py :: "the answer is not a plain ok or the letter A for item " |
| rules/approval.md:25 | 1 | The gate and promote print the stored pair as OWNER WORDS lines; the r | kept: R8 last bullet: OWNER WORDS lines repeated in the report |
| rules/approval.md:26-27 | 2 | Approval cases: | kept: R8 cases: a numbered batch |
| rules/approval.md:28 | 1 | No numbers, a task named by its description: exactly one fits -> no qu | kept: R8 cases: one task fits -> no question |
| rules/approval.md:29 | 1 | With two similar tasks: check first (todo lines, requirement docs, wha | kept: R8 cases: two similar tasks -> check, then one question naming both |
| rules/approval.md:30 | 1 | Not a yes now: a question ("is it ready to publish?"), a later time (" | kept: R8 cases: not a yes now (a question, a later time, a refusal) |
| rules/approval.md:31-35 | 5 | A yes after the task was added: todo target <task> production --owner | kept: R8 cases: a yes after the task was added (todo target, late-yes deputy, blocks again at its head, a task already merged) |
| rules/approval.md:36 | 1 | A cherry-pick that conflicts, or a task that depends on other unreleas | kept: R8 cases: cherry-pick conflict or dependency -> tell the owner |
| rules/approval.md:37-38 | 2 | A relayed owner order is verified where he typed it: the approval comm | kept: R8 last bullet: --relayed-from; the 'repo with a main-manager lock' check is bin/agent_owner_order.py |
| rules/approval.md:39-40 | 2 | An approval passed on by the Leader bot: the approval commands take - | kept: R8 last bullet: --relayed-by-leader, the Configure folder; refused -> ask the owner |
| rules/approval.md:41 | 1 | A condition the flow already meets ("publish after the tests pass") is | kept: R8 cases: a condition the flow already meets is a yes |
| rules/approval.md:42-44 | 3 | His short answer to a numbered question counts together with that ques | enforced by bin/agent_owner_order.py :: "--question matches no whole item; the closest is: " (and the other 'give --question' reasons for an item that cannot be found or is asked twice) |
| rules/approval.md:45 | 1 | A production task is added at dispatch: todo add ... --target product | kept: R8 cases: a production task is added at dispatch with --target production, no second yes |
| rules/approval.md:47 | 1 | W12 (relayed owner words) | section title: now a `##` heading (headings are not counted) |
| rules/approval.md:48 | 1 | Verified owner words that the main manager reads as a yes for that act | kept: W12 b1: verified words are his final yes |
| rules/approval.md:49 | 1 | A CEO order: with a CEO registered (/auto-pipeline:assign-ceo, rules/c | kept: W12 b2: the registered CEO's message counts |
| rules/board.md:2 | 1 | Read when: the human asks for the todo board, or you record a wait, a  | kept: Read when (shortened) |
| rules/board.md:4 | 1 | W14. Todo board | section title: now a `##` heading (headings are not counted) |
| rules/board.md:5-6 | 2 | Trigger: the human runs the skill /auto-pipeline:todo; the skill hol | kept: W14 b1: the skill, one script, print it as printed |
| rules/board.md:7 | 1 | Default table, 4 columns: task, what, status (with its percent), done  | script-documented: bin/agent_board.py (--full) |
| rules/board.md:8 | 1 | Main manager: the whole repo. Task manager or Helper: board --self,  | kept: W14 b1: main manager whole repo, task manager --self, subagents never |
| rules/board.md:9-14 | 6 | Rows: open tasks, waits on the owner (mock check, owner question, owne | script-documented: bin/agent_board.py (idle) |
| rules/board.md:15 | 1 | Times come from the files, never guessed. Work counts from the first s | kept: W14 b3: times come from the files, never guessed |
| rules/board.md:16-17 | 2 | Done by: --full and eta show p50 / p85 clock time (work left + rev | script-documented: bin/agent_board.py (Done by) |
| rules/board.md:18 | 1 | Progress: agent-file.sh todo stage <name> <stage> [i/m] at each step | kept: W14 b2: todo stage at each step boundary |
| rules/board.md:19 | 1 | Stage design (todo add --design): shown until agent-file.sh design  | script-documented: bin/agent-file.sh (design done) |
| rules/board.md:20-21 | 2 | Stages, task manager: brief register mock tests workers verify push re | script-documented: bin/agent_board.py (weight) |
| rules/board.md:22 | 1 | Live: board --watch · statusline on or off, 5 lines at most (a war | script-documented: bin/agent_board.py (--watch) |
| rules/board.md:23-24 | 2 | Record as it happens: todo wait <name> on <kind> ["<note>"] [--who <n | kept: W14 b2: record waits as they happen; park add; OWNER TODO lines |
| rules/board.md:25 | 1 | agent-guard.sh records launches by task. The "Rules: Todo before age | enforced by bin/agent_guard.py :: "names no open todo task, and a" (setting Rules: Todo before agent) |
| rules/board.md:26 | 1 | worker on: no hooks only. | script-documented: bin/agent-file.sh (worker on) |
| rules/branches.md:2 | 1 | Read when: you pick a task's target or base, make an urgent fix, merge | kept: Read when (shortened) |
| rules/branches.md:4 | 1 | R1 (target) | section title: now a `##` heading (headings are not counted) |
| rules/branches.md:5-6 | 2 | The target: the user's request decides, read by the approval cases (R8 | kept: R1 (target) |
| rules/branches.md:8 | 1 | R8 (branches, the net, release) | section title: now a `##` heading (headings are not counted) |
| rules/branches.md:9 | 1 | The full suite is the safety net only: the release run on the working  | kept: R8 b1: full suite only as the net |
| rules/branches.md:10-12 | 3 | URGENT FIX: branch from the production branch, the smallest fix, PR RE | kept: R8 b2: urgent fix, his words at dispatch, merge back |
| rules/branches.md:13-15 | 3 | Repo facts prerelease_branch ("production" above) and deploy_branch | kept: R8 b3: prerelease_branch vs deploy_branch; the deploy merge is refused by bin/agent_promote.py :: "deploy needs the owner's verified yes" |
| rules/branches.md:16-17 | 2 | Outside tasks, the net: NIGHTLY RUN, all tests in the background (age | kept: R8 last bullet: nightly gates nothing; selection-miss count read after two weeks |
| rules/branches.md:18 | 1 | After two weeks the owner reads the selection miss count and decides w | kept: R8 last bullet: after two weeks the owner reads the miss count |
| rules/branches.md:19-20 | 2 | With nightly_auto on, the watch's housekeep pass starts it once a da | script-documented: bin/agent-nightly.sh (--due) |
| rules/branches.md:21 | 1 | The repo fact release_full_run (agent_repo.conf), the test bar of a  | kept: R8 release bar: release_full_run |
| rules/branches.md:22-23 | 2 | off: each task merged since the last release needs a RELATED TESTS p | script-documented: bin/agent_release_bar.py (no full run (release_full_run) |
| rules/branches.md:24 | 1 | on: a release needs a green full run on the tip (or its parent when  | script-documented: bin/agent-nightly.sh (--release-ok) |
| rules/branches.md:25 | 1 | A docs-only change merges and publishes with no test run, no full run  | kept: R8 b1: a docs-only change merges and publishes with no test run (the path list is bin/agent_level.py is_docs_only_path) |
| rules/branches.md:26-29 | 4 | With on: a red full run whose failures are all "test out of date" (e | script-documented: bin/agent-nightly.sh (--outdated) |
| rules/branches.md:30 | 1 | A "real break" blocks: fixer task, then the full run (--rerun when o | kept: R8 b5: 'real break' = fix the code, labels |
| rules/branches.md:31-32 | 2 | With on, his verified words can skip the full run once, for that one | script-documented: bin/agent_promote.py (--skip-full-run-quote) |
| rules/branches.md:33-34 | 2 | agent-nightly.sh --start runs the full suite in the background; age | script-documented: bin/agent-nightly.sh (--start) |
| rules/branches.md:35-37 | 3 | Where the full run goes: the repo fact full_run_where (agent_repo.co | script-documented: bin/agent_nightly.py (full_run_where) |
| rules/branches.md:38-40 | 3 | Optional repo fact full_setup_cmd (agent_repo.conf, read from the co | script-documented: bin/agent_nightly.py (full_setup_cmd) |
| rules/branches.md:41-42 | 2 | A different or missing commit, unreadable output or a run cut short is | script-documented: bin/agent_nightly.py (--status) |
| rules/branches.md:43-44 | 2 | The working branch (setting "Flow: Working branch", default ap-main-< | kept: R8 b4: the working branch, everything lands there first |
| rules/branches.md:45-46 | 2 | init switches the main checkout of a new repo to the working branch; i | script-documented: bin/agent-init.sh (working branch) |
| rules/branches.md:47-49 | 3 | The working branch is per person (<name> = the git user name in lower  | kept: R8 b4: per person; another machine never derives the name; the brief names it |
| rules/branches.md:50-52 | 3 | Other people publish to the production branch meanwhile: it is merged  | kept: R8 b4: --sync at the batch start and before a publish; merges origin/<production> only (bin/agent_promote.py --sync) |
| rules/branches.md:53 | 1 | With on, after a sync the publish needs no new full run when every m | script-documented: bin/agent_nightly.py (clean merges) |
| rules/branches.md:54 | 1 | A sync conflict only in files of the repo fact sync_union keeps both | kept: R8 b4: sync_union conflict rule (one clause) |
| rules/branches.md:55-57 | 3 | Batches: tasks given together merge into the working branch; when the  | kept: R8 b5: batch, one full suite, a red run goes to a new fixer, a normal task |
| rules/branches.md:58 | 1 | Production from the working branch: only on the owner's approval (veri | kept: R8 b6: production only on his verified words |
| rules/branches.md:59 | 1 | A CEO-relayed publish: tested 2026-12-16 (probe and real sessions); th | kept: R8 b6: a CEO-relayed publish, the script is the whole command (the allow-rule detail: requirements/ceo-relay-limits.md) |
| rules/branches.md:60 | 1 | A repo with a release build runs it right after, so merged to producti | kept: R8 b6: a release build runs right after |
| rules/branches.md:61-62 | 2 | RELEASE RUN (on only): the full suite runs once on the working branc | kept: R8 release bar: --failures names the merge |
| rules/branches.md:63-66 | 4 | With on, a red full run whose fix changed only test files and docume | script-documented: bin/agent-nightly.sh (--rerun) |
| rules/branches.md:67-69 | 3 | The new fixer agent gets the test, the merge and that task's requireme | kept: R8 b5: the fixer's labels and table |
| rules/branches.md:70 | 1 | RELEASE SMOKE after every release: a session on the released version ( | kept: R8 last bullet: RELEASE SMOKE |
| rules/ceo.md:2 | 1 | Read when: this chat is the registered CEO (the owner typed /auto-pipe | kept: Read when (shortened) |
| rules/ceo.md:4 | 1 | The CEO | section title: now a `##` heading (headings are not counted) |
| rules/ceo.md:5 | 1 | Identity: the CEO is the registered claude pid (with its start time),  | kept: CEO b1: identity |
| rules/ceo.md:6-7 | 2 | Its messages: a message the CEO sends with SendMessage (a cross-sessio | kept: CEO b2: its SendMessage counts; owner-word orders only as SendMessage; subagents never message (enforced: bin/agent_guard.py :: "SendMessage" block for a CEO subagent) |
| rules/ceo.md:8-9 | 2 | Locked items: production customer data, money, delete of data or accou | kept: CEO b3: locked items |
| rules/ceo.md:10 | 1 | Unassign: /auto-pipeline:unassign-ceo. A CEO restart (process gone) me | kept: CEO b1: unassign, restart means no CEO until the owner types assign (the start prints the hint line) |
| rules/ceo.md:11-12 | 2 | May read every repo's state and order any repo manager; open and close | kept: CEO b4: may read and order; before first contact check the plugin version |
| rules/ceo.md:13-14 | 2 | Read tool: agent-file.sh ceo board/questions [--json], read only, ov | script-documented: bin/agent_ceo_registry.py (ceo.used) |
| rules/ceo.md:15-18 | 4 | Owner questions and reports: with a live CEO (agent-ceo.sh show = li | kept: CEO b5: questions go to the CEO; the Stop-hook and scope mechanics are bin/agent_decide.py |
| rules/ceo.md:19 | 1 | Reopen an idle-closed repo manager: agent-ceo.sh open-manager <repo>  | kept: CEO b4: open-manager |
| rules/ceo.md:20 | 1 | Watch: bin/agent-ceo-watch.sh is a plain background script (no LLM c | kept: CEO last bullet: the watch script; the single-watch rule is bin/agent-ceo-watch.sh ("a watch is already running for you") |
| rules/ceo.md:21 | 1 | Shared question list (owner Q1 = B, 2026-12-17): the repo's own store  | script-documented: bin/agent_decide.py (ceo_shown) |
| rules/ceo.md:22 | 1 | A locked item (a publish, an OWNER SIGN) answered through ceo answer | kept: CEO b3: a ceo answer filing is no approval by itself |
| rules/ceo.md:23 | 1 | Never writes code, runs tests, merges or publishes in a repo, never ed | kept: CEO b4: never writes code, merges, publishes, edits another repo, stops a working agent |
| rules/ceo.md:24-26 | 3 | The guard is best effort: a script interpreter writing a file is out o | kept: CEO b9: the guard is best effort (one sentence; the per-pattern lists of what it cannot see dropped: they describe the guard code, not a rule) |
| rules/ceo.md:27 | 1 | Prompt answers (owner's words 2026-12-17, relayed by the registered CE | kept: CEO b6: prompt answers (the same text was in roles.md and watch.md: one place now, watch.md W15) |
| rules/ceo.md:28 | 1 | The CEO sends owner-word orders itself; its subagents never message ot | kept: CEO b2: its subagents never message other sessions (bin/agent_guard.py blocks it) |
| rules/ceo.md:29 | 1 | Limit of a relayed yes: the plugin takes the CEO's attested message as | kept: CEO b7: Claude Code does not count a peer message as the user's approval; a harness refusal on a relayed yes |
| rules/ceo.md:30 | 1 | Publish scripts (agent-promote.sh, agent-release.sh): tested 2026- | script-documented: requirements/ceo-relay-limits.md (auto-mode classifier) |
| rules/ceo.md:31 | 1 | So the owner sets an allow rule that matches the path the agent really | kept: CEO b7: the script is the whole command; cd <dir> && and 2>&1 fine, / tail, ; echo, trailing && refused (restored in round 2; branches.md points here) |
| rules/ceo.md:32 | 1 | Merges (gh pr merge): tested 2026-12-16 in a real auto-mode session  | script-documented: requirements/ceo-relay-limits.md (auto-mode classifier) |
| rules/ceo.md:33 | 1 | Relay flag, one rule: the CEO's attested message in the repo's chat co | kept: CEO b2: relay flag, one rule: no flag, never --relayed-by-leader (restored in round 2) |
| rules/ceo.md:34 | 1 | Known limit: a * in an allow rule can also match a longer command; k | kept: CEO b7: allow rules per repo and as narrow as the step |
| rules/ceo.md:35 | 1 | A CEO-relayed owner order that needs an edit Claude Code forbids on a  | kept: CEO b8: CEO-EDIT line |
| rules/checks.md:2 | 1 | Read when: you plan the blocks of a task, run one, write its result li | kept: Read when (shortened) |
| rules/checks.md:4 | 1 | R8. Check blocks | section title: now a `##` heading (headings are not counted) |
| rules/checks.md:5 | 1 | Owner 2026-11-25: "let other agents verify the outcome of the code ins | kept: R8 intro: owner quote |
| rules/checks.md:6-7 | 2 | Fast lane (built by a <task> Deputy, no task manager): the main mana | kept: R8 b2: fast lane reviewer rules |
| rules/checks.md:8 | 1 | A fix round fixes blockers only; a should-fix that affects the result  | kept: R8 b5: a fix round fixes blockers only |
| rules/checks.md:9 | 1 | A docs-only change (documents, agent files, not the rule files) needs  | kept: R8 b3: a docs-only change needs no test run |
| rules/checks.md:10 | 1 | A diff of only .md files (no bin/ or tests/ change) is reviewed  | kept: R8 b2: .md-only diff reviewed at opus-5.5:medium |
| rules/checks.md:11 | 1 | A run or browser check (FLOW CHECK, UI CHECK) comes on top only when w | kept: R8 b3: run or browser check only when what the user sees or does changed |
| rules/checks.md:12 | 1 | Owner 2026-11-25: "only do the necessary thing when needed, dont do ex | kept: R8 intro: owner quote |
| rules/checks.md:13 | 1 | The one table, source bin/agent_blocks.py; this table, the skills an | said once: R8 intro: 'the one table' sentence |
| rules/checks.md:15-32 | 17 | / Block / Picked / Trigger / What runs / Owner signs / | kept: R8 table (round 2: SECURITY, EXAMPLES TEST, RELATED TESTS and GUARD TESTS cells back to the base words): the same 17 lines, generated from bin/agent_blocks.py (the long cells were shortened in the tool, same meaning) |
| rules/checks.md:33-35 | 3 | BATCH REVIEW (direct lane, rules/routing.md): no plan block, no todo t | kept: R8 BATCH REVIEW bullet; the bar refusing a publish with no pass is bin/agent_release_bar.py |
| rules/checks.md:36 | 1 | Picked tool: agent-level.sh check --base <ref> decides them from the | kept: R8 b1: agent-level.sh check picks the blocks (it prints the REVIEW DOCS lines itself) |
| rules/checks.md:37 | 1 | DIFF SCAN on a public origin (gh failing = public) fails on other repo | script-documented: bin/agent_privacy_scan.py (privacy_allow) |
| rules/checks.md:38 | 1 | Repo facts (rules/setup.md): api_paths, ui_paths, contract_paths | script-documented: bin/agent_level.py (api_paths) |
| rules/checks.md:39 | 1 | Picked brief: dispatch picks them from what the owner approved: todo  | kept: R8 b1: dispatch picks the brief blocks (`todo add --checks`) |
| rules/checks.md:40-41 | 2 | Two passes: the brief blocks at dispatch; before merge the tool recomp | kept: R8 b1: brief blocks at dispatch, tool blocks recomputed; blocks only added, removal needs his words |
| rules/checks.md:42-43 | 2 | PR REVIEW and OWNER SIGN are never removed | kept: R8 b1 and b4: PR REVIEW and OWNER SIGN never removed; one result line per block |
| rules/checks.md:44-45 | 2 | PR REVIEW, FLOW CHECK and UI CHECK count only from a reviewer or check | enforced by bin/agent_checks.py :: "GATE REFUSED" (a block with no pass at the merged head) |
| rules/checks.md:46-47 | 2 | Threat model: the gate guards against mistakes and shortcuts made thro | kept: R8 b4: forged check line is a breach reported to the owner (the threat-model sentence dropped) |
| rules/checks.md:48 | 1 | The merge gate agent-file.sh checks gate <task> refuses while a plan | enforced by bin/agent_checks.py :: "GATE REFUSED %s: %s" |
| rules/checks.md:49 | 1 | PR REVIEW, CORE REVIEW, SECURITY, CONTRACT CHECK, FLOW CHECK and UI CH | enforced by bin/agent_checks.py :: "pass by the builder (%s), not accepted" |
| rules/checks.md:50 | 1 | No task runs the full suite: one full run at batch end (owner 2026-12- | kept: R8 b7: no task runs the full suite |
| rules/checks.md:51 | 1 | OWNER SIGN is planned when a sign fires: MODULE TESTS on a dependency, | kept: R8 b7: OWNER SIGN is planned when a sign fires |
| rules/checks.md:52-53 | 2 | The owner's OWNER SIGN at an older commit stays valid (2026-12-10) onl | script-documented: bin/agent_checks.py (patch-id) |
| rules/checks.md:54 | 1 | Dispatch plans OWNER SIGN with CORE REVIEW when the brief changes who  | kept: R8 b7: dispatch plans OWNER SIGN with CORE REVIEW |
| rules/checks.md:55 | 1 | BUILD and GUARD TESTS run per task only when their measured time in ag | kept: R8 b7: BUILD and GUARD TESTS only when under check_budget_s |
| rules/checks.md:56-60 | 5 | Four kinds of request, one line each: | kept: R8 b8: refactor, rollback, research (urgent fix points to branches.md) |
| rules/checks.md:61-62 | 2 | Repo facts live in the committed agent_repo.conf, written by init an | kept: R8 b11: repo facts in agent_repo.conf, win over Configure |
| rules/checks.md:63 | 1 | After each bug fix the fixing agent asks "which example would have sho | kept: R8 b5: edge list after a bug fix |
| rules/checks.md:64 | 1 | Beyond the reviewer's PR REVIEW, a second agent's opinion only for COR | kept: R8 b10: a second opinion only for CORE REVIEW or a block removal |
| rules/checks.md:65 | 1 | A requirement table copies its defaults from the released template and | kept: R8 b12: requirement table defaults |
| rules/checks.md:66-67 | 2 | A requirement doc (a fast-lane brief too) that only writes down his re | kept: R8 b12: a requirement doc that only writes down his words needs no second yes; money or permission examples need his yes |
| rules/checks.md:68-69 | 2 | Spec review first (owner 2026-12-22) for who may approve, what counts  | kept: R8 b13: spec review first |
| rules/checks.md:70 | 1 | A doc or brief with phases or "after X" steps writes each later step  | kept: R8 b14: FOLLOW-UP lines |
| rules/close-case.md:2 | 1 | Read when: the human or the main manager says close case, or a CLOSE C | kept: Read when (shortened) |
| rules/close-case.md:4 | 1 | W13. Close case | section title: now a `##` heading (headings are not counted) |
| rules/close-case.md:5-6 | 2 | Trigger: the human or the main manager runs the skill /auto-pipeline: | kept: W13 b1 |
| rules/close-case.md:7-10 | 4 | Task manager or human-direct: start nothing new; workers finish their  | kept: W13 b2: task manager or human-direct steps, report line, wait |
| rules/close-case.md:11-12 | 2 | Main manager gets a CLOSE CASE report: finished → merge skill. Unfinis | kept: W13 b3: main manager gets a report |
| rules/close-case.md:13-14 | 2 | Main manager gets close case from the human = the whole repo: close ca | kept: W13 b4: close case from the human = the whole repo |
| rules/close-case.md:15-17 | 3 | Then one final table to the human: task, result, what changed, what is | kept: W13 b5: the final table, clean the session |
| rules/close-case.md:18 | 1 | Rare, the human ends this session as main manager: he types ! agent-s | kept: W13 b6: ! agent-start.sh --release |
| rules/context.md:2 | 1 | Read when: agent_state.txt grows long, after a compaction or /clear, a | kept: Read when (shortened) |
| rules/context.md:4 | 1 | S2. Resume script | section title: now a `##` heading (headings are not counted) |
| rules/context.md:5-6 | 2 | One command | kept: S2 (one line) |
| rules/context.md:8 | 1 | S7. Session recovery | section title: now a `##` heading (headings are not counted) |
| rules/context.md:9-11 | 3 | Each agent saves state to agent_state.txt in its own worktree while  | kept: S7 (one line) |
| rules/context.md:13 | 1 | S8 (cont.). Context guard (forgetting) | section title: now a `##` heading (headings are not counted) |
| rules/context.md:14 | 1 | The main manager's agent_state.txt is in the main repo: open decisio | kept: S8 (cont.) b1: the main manager's state file |
| rules/context.md:15-16 | 2 | agent-file.sh state trim keeps the header, RULE/CARRY and machine li | script-documented: bin/agent-file.sh (state trim) |
| rules/context.md:17 | 1 | Over 300 lines (fixed) the start text says STATE LONG: trim it | kept: S8 (cont.) b1: STATE LONG over 300 lines |
| rules/context.md:18-20 | 3 | Compacted 2 times (fixed) → save state. Orca: agent-autoclear.sh typ | kept: S8 (cont.) b2: save state, auto clear (the quiet-minutes mechanics: bin/agent-autoclear.sh) |
| rules/context.md:21 | 1 | A task manager runs under /goal from the GOAL: line of its brief: ty | kept: S8 (cont.) b3: /goal for a task manager |
| rules/context.md:22-24 | 3 | After a close case the main manager clears itself the same way: it typ | kept: S8 (cont.) b2: after a close case the main manager clears itself; open /goal never auto-cleared; tell the human |
| rules/context.md:25 | 1 | Idle close (live CEO lists the repo, manager_idle_close): an idle ma | kept: S8 (cont.) b4: idle close |
| rules/context.md:26 | 1 | One worker = one slice, then it ends. A second slice gets a fresh work | kept: S9 b2: one worker = one slice |
| rules/context.md:27 | 1 | Context guard (agent-context.sh, context_clear_at): at the limit o | kept: S8 (cont.) b2: context guard |
| rules/context.md:29 | 1 | S9. Token guard (cost) | section title: now a `##` heading (headings are not counted) |
| rules/context.md:30-32 | 3 | Cheapest model that can do the job (the Models settings). Managers jud | kept: S9 b1 and b2: cheapest model, strongest for deciding, files named in the brief |
| rules/context.md:33 | 1 | Quiz once per session start. Not after compaction, not for subagents | kept: S9 b3: quiz once per session |
| rules/cross-repo.md:2 | 1 | Read when: a task touches another repo, or a message from a peer main  | kept: Read when (shortened) |
| rules/cross-repo.md:4 | 1 | W12. Cross-repo | section title: now a `##` heading (headings are not counted) |
| rules/cross-repo.md:5-7 | 3 | One main manager per repo (W10). Peer = the interactive session in Li | kept: W12 b1 and b3: peer, split a task, SendMessage brief |
| rules/cross-repo.md:8-10 | 3 | The peer runs it like a human task: agent-file.sh todo add … <est> <r | kept: W12 b3: the peer runs it like a human task; todo cross |
| rules/cross-repo.md:11 | 1 | Called side first: the repo being called (the API) finishes first; its | kept: W12 b4: called side first |
| rules/cross-repo.md:12 | 1 | Only main managers cross repos. Task managers and workers never | kept: W12 b1: only main managers cross repos |
| rules/cross-repo.md:13 | 1 | A ticket for another repo's manager goes as a session message (SendMe | kept: W12 b2: a ticket goes as a session message, never a GitHub issue |
| rules/cross-repo.md:14 | 1 | Need to know the other repo's code → ask its main manager. Never read  | kept: W12 b2: never read or edit another repo |
| rules/cross-repo.md:15-17 | 3 | A child repo (parent child_repos=, child parent_repo=, both sides, | kept: W12 b5: child repo, contract_paths |
| rules/cross-repo.md:18 | 1 | A cross-repo task the human gives to any main manager is routed the sa | said once: W12 b3 (routed the same way = the same text) |
| rules/cross-repo.md:19-21 | 3 | Relay an owner order: the brief starts with the lines of agent-owner- | kept: W12 b6: relay an owner order, receiving one |
| rules/cross-repo.md:22 | 1 | An owner approval passed on by the Leader bot: only an approval relay  | kept: W12 b6 (the Leader relay is in approval.md R8) |
| rules/cross-repo.md:23-24 | 2 | The CEO: the main-manager chat the owner registered with /auto-pipelin | kept: W12 b7: the CEO is above the peers |
| rules/cross-repo.md:25-26 | 2 | Refused by the harness (a permission or classifier denial) on a CEO-re | said once: W12 b7 and ceo.md (CEO-EDIT and harness refusal were said in both files: ceo.md keeps them, here a pointer) |
| rules/cross-repo.md:27 | 1 | Two repos, one task (parent and child branch of the same name, every C | kept: W12 b8: two repos, one task: the gate takes the newest line; the brief-block detail is bin/agent_checks.py (gate) |
| rules/files.md:2 | 1 | Read when: you write an agent_* file, add or remove a doc, the owner g | kept: Read when (shortened) |
| rules/files.md:4 | 1 | R3. Docs | section title: now a `##` heading (headings are not counted) |
| rules/files.md:5-7 | 3 | Allowed: requirement, test, main idea | kept: R3 b1: allowed docs |
| rules/files.md:8-10 | 3 | A rule or correction the owner gives, a preference included → rule tex | kept: R3 b2: a rule the owner gives goes into rule text, memory only personal facts |
| rules/files.md:11-14 | 4 | Entry files allowed: CLAUDE.md, AGENTS.md (one line, point to bin | kept: R3 b1: entry files, README, guide/, config folders |
| rules/files.md:15-16 | 2 | Rubbish: /auto-pipeline:clean-up (main manager) lists other docs, ol | kept: R3 b3: rubbish / kept docs; the listing mechanics are bin/agent_cleanfiles.py |
| rules/files.md:18 | 1 | R4. No changelog | section title: now a `##` heading (headings are not counted) |
| rules/files.md:19 | 1 | Git history is the record | kept: R4 (one line) |
| rules/files.md:21 | 1 | R5. Task files | section title: now a `##` heading (headings are not counted) |
| rules/files.md:22-25 | 4 | agent_todo.txt = open tasks only, always current | kept: R5 b1: todo, completed, the data block is written by agent-file.sh (field list: bin/agent-file.sh header) |
| rules/files.md:26-27 | 2 | The housekeep pass never closes a todo line: it flags one whose branch | kept: R5 b3: housekeep never closes a todo line, flags stale |
| rules/files.md:28 | 1 | Do not launch an agent to write these files: it costs tokens; bin/age | kept: R5 b1: never launch an agent to write these files |
| rules/files.md:29-34 | 6 | Where they live (requirements/agent-files.md): every agent file is git | kept: R5 b4: the data branch, setting precedence; the move/sync commands are bin/agent-file.sh (files move, files sync) |
| rules/files.md:35-39 | 5 | Kept copies (moved repo): every agent file has one in the git folder,  | script-documented: bin/agent-file.sh (files restore) |
| rules/files.md:40 | 1 | A shared todo: a task is worked (dispatch, stage, done, merge, approva | kept: R5 b4: a shared todo is worked only by its owner, assignee or taker |
| rules/files.md:41 | 1 | agent_completed.txt is never deleted, trimmed or cleaned (every clea | kept: R5 b2: agent_completed.txt never deleted |
| rules/files.md:43 | 1 | R6. Ideas file | section title: now a `##` heading (headings are not counted) |
| rules/files.md:44-49 | 5 | agent_ideas.txt = optional improvements outside the current task, no | kept: R6 (two bullets) |
| rules/files.md:50 | 1 | R7. Worktree file | section title: now a `##` heading (headings are not counted) |
| rules/files.md:51-55 | 5 | agent_worktree.txt = one line per live worktree: path, task manager, | kept: R7 (one bullet) |
| rules/files.md:57-68 | 11 | Files: | script-documented: bin/agent-file.sh (agent_worktree.txt) |
| rules/files.md:69 | 1 | / .secrets/, .env, .env.* / Human only / Any agent, read only, n | kept: Secrets section: read a value into a variable; the Bash guard refuses the printing forms (bin/agent_secret_guard.py HINT) |
| rules/human.md:2 | 1 | Read when: you ask the owner a question or park one, send a report, su | kept: Read when (shortened) |
| rules/human.md:4 | 1 | H1. One topic | section title: now a `##` heading (headings are not counted) |
| rules/human.md:5 | 1 | Ask only about the current task | kept: H1 b1 |
| rules/human.md:6-9 | 4 | Edge-case question + read access to the real data → count first: how m | kept: H1 b2: count first |
| rules/human.md:10-14 | 4 | Park other questions | kept: H1 b1: park other questions |
| rules/human.md:15 | 1 | H2. Words | section title: now a `##` heading (headings are not counted) |
| rules/human.md:16-18 | 3 | Short sentences | kept: H2 (one line) |
| rules/human.md:20 | 1 | H3. Report | section title: now a `##` heading (headings are not counted) |
| rules/human.md:21-23 | 3 | Result (pass/fail) | kept: H3 b1: result, what changed, one next action |
| rules/human.md:24-25 | 2 | Every report ends with the decide section; its questions are numbered, | kept: H3 b3: the decide section, its heading |
| rules/human.md:26 | 1 | Every report to the human also has a fixed section for actions only he | kept: H3 b2: the you-need-to-do section (the Stop hook checks heading, place and order: bin/agent_decide.py) |
| rules/human.md:27 | 1 | File every question first: agent-file.sh ask "<question>" --rec "<rep | kept: H3 b3: file every question with ask, print with decide; the Stop hook flags a wrong heading or a foreign number (bin/agent_decide.py) |
| rules/human.md:28 | 1 | Questions are filed in the Language setting (owner 2026-12-18): for a  | enforced by bin/agent_decide.py :: "write the question in %s (%s); code, paths and identifiers stay English" |
| rules/human.md:29 | 1 | Decide shape (owner 2026-12-17): ask "<q>" --opt "A ..." --opt "B ... | kept: H3 b3: the option shape of ask |
| rules/human.md:30-31 | 2 | With a live CEO (agent-ceo.sh show = live, checked each time) owner  | kept: H3 b4: with a live CEO the questions go to the CEO |
| rules/human.md:32 | 1 | Every open question is repeated in the decide section of every reply u | kept: H3 b3 / b5: every open question repeated |
| rules/human.md:33-36 | 4 | Each question stands alone: a reader who sees only that line knows wha | kept: H3 b6: each question stands alone, id AND title; 'one or two lines, no long explanation' restored in round 2 |
| rules/human.md:37-40 | 4 | The recommendation names the reply as one short answer: A (the recom | kept: H3 b6: recommendation A or a plain ok; never a long sentence; 'short explanation only when he must know it' restored in round 2 |
| rules/human.md:41 | 1 | The decide section is normally none: the brief, the rules and his word | kept: H3 b3: the decide section is normally none |
| rules/human.md:42-47 | 6 | Ask test: a question goes in only when one of these holds | kept: H3 b3: the ask test and the never-a-question list |
| rules/human.md:48 | 1 | Nothing open: keep the heading, one line: none (zh 无) | kept: H3 b2/b3: nothing open -> keep the heading, one line none |
| rules/human.md:49 | 1 | Every question the main manager puts to the owner in a decide section  | kept: H3 b3: every question recorded with park add |
| rules/human.md:50-51 | 2 | Few numbers. One table at most, five rows or fewer, unless the human a | kept: H3 last bullet: few numbers, one table; nothing else in a report |
| rules/map.md:2 | 1 | Read when: you need which script, skill or command does a job. Rules:  | kept: Read when unchanged |
| rules/map.md:4 (agent skills list) | 1 | Agent skills: /auto-pipeline:dispatch ... /auto-pipeline:release-appstore | said once: the job of each skill is its `description:` in skills/<name>/SKILL.md, printed by `agent-file.sh map`; the arguments (`all`, `--remove`, `<repo-name>`) are in each SKILL.md |
| rules/map.md:4 (rules/ceo.md read first by the CEO, one per machine) | 1 | Rules file rules/ceo.md: read first by the CEO ... (one per machine) | moved: rules/ceo.md, Identity bullet |
| rules/map.md:4 (second session becomes a task manager, W10) | 1 | A second session in a repo becomes a task manager by itself (W10) | said once: rules/roles.md W10 already says it |
| rules/map.md:4 (design agents `agents/design-<slot>.md`, `design done`) | 1 | /auto-pipeline:design-lane (the Design Helper's skill; agents ...) | moved: skills/design-lane/SKILL.md (the agents line); `design done` was already in agent-file.sh and the skill |
| rules/map.md:6, 52 | 2 | code-fence markers | dropped: the list they fenced is gone |
| rules/map.md:7-50 (promote: `--paired "<child>: <plan>"`, `--task`, `--sync`, patch bump) | 1 | bin/agent-promote.sh the working branch to production ... | moved: `--paired` to rules/branches.md (Production bullet); the plugin-repo patch bump to the bin/agent-promote.sh header; `--owner-quote`, `--task`, `--sync` were already in that header |
| rules/map.md:7-50 (nightly: `--release-ok`, `--rerun`, clean merges of production) | 1 | bin/agent-nightly.sh ... | moved: "also ok after clean merges of production since the green run" to the bin/agent-nightly.sh header; the options were already there |
| rules/map.md:7-50 (the other 42 script rows: start quiz size, room subcommands, owner-order, settings, cleanup, housekeep, watch, tell, init, cloud-pack, city, hooks, design-slots, rules-lint, release, store scripts, update/reload) | 42 | one row per script | said once: each fact was grepped in the script's own header (or the python module it calls) and found; the job line is now printed by `agent-file.sh map` from that header; no second copy |
| rules/map.md:53-70 (the command lines: time, data, eta, estimate `--guess`/`--why`, backtest, retrain, next, checks gate, nightly flags, ceo board, board, questions, city) | 18 | ./bin/agent-start.sh ... agent-city start | said once: every command is in the usage header of bin/agent-file.sh (or its own script header: the `--guess` without `--why` refusal included), printed by `agent-file.sh` with no argument; `agent-file.sh map` is the pointer to the script |
| rules/output.md:2 | 1 | Read when: you shape a reply a human reads. E1-E4 are the "Section E"  | kept: Read when (shortened) |
| rules/output.md:4 | 1 | E1. Shape | kept: kept as a plain line: the start script cuts rules/output.md at the line E1. Shape |
| rules/output.md:5-24 | 20 | For every reply a human reads | kept: E1 (E1-E4 stay plain lines, the start script cuts at 'E1. Shape'; 'restate state every turn' restored in round 2): the shape lines, merged into 5 bullets; the pre-send check lines folded into 'No preamble, no recap, no closer' |
| rules/output.md:26 | 1 | E2. Owner overrides | kept: kept as a plain line: the start script cuts rules/output.md at the line E1. Shape |
| rules/output.md:27-31 | 5 | These win over E1 | kept: E2 (one bullet) |
| rules/output.md:33 | 1 | E3. Concise | kept: kept as a plain line: the start script cuts rules/output.md at the line E1. Shape |
| rules/output.md:34-35 | 2 | Cut narration, state plainly; full detail on request | kept: E3 (one bullet) |
| rules/output.md:37 | 1 | E4. Keyword hooks | kept: kept as a plain line: the start script cuts rules/output.md at the line E1. Shape |
| rules/output.md:38 | 1 | A keyword hook (bin/agent-keyword.sh) only points to a skill or a rule | kept: E4 |
| rules/questions.md:2 | 1 | Read when: the human asks for the pending questions, or says he answer | kept: Read when (shortened) |
| rules/questions.md:4 | 1 | W18. Question list | section title: now a `##` heading (headings are not counted) |
| rules/questions.md:5-6 | 2 | Trigger: the human runs the skill /auto-pipeline:question; the skill | kept: W18 b1: one script, no agent |
| rules/questions.md:7-8 | 2 | Sources: PARKED: lines, every todo wait of kind mock, question or  | kept: W18 b1: sources, QUESTION/ANSWER lines (the 'not read: <path> on <machine>' line is bin/agent_questions.py) |
| rules/questions.md:9 | 1 | Each question has a stable id; its title, sub line, facts and lettered | script-documented: bin/agent_questions.py (park add) |
| rules/questions.md:10-11 | 2 | 10 or fewer: a numbered list in chat under the decide heading (H3), no | kept: W18 b2: 10 or fewer in chat, A = the recommendation |
| rules/questions.md:12-14 | 3 | More than 10: questions --page <file> (a file in your scratchpad), p | kept: W18 b3: more than 10, a page |
| rules/questions.md:15-17 | 3 | Done: the human says 答完了, done or answered (or pastes 1A 2B) while t | kept: W18 b4: he says done, read all answers |
| rules/questions.md:18-19 | 2 | With a live CEO the open questions go to the CEO (H3, rules/ceo.md); t | kept: W18 b5: a live CEO |
| rules/questions.md:20-21 | 2 | Shape of an ask question (H3): **n.** question, options on indente | said once: H3 (the ask shape and the numbering are in human.md) |
| rules/questions.md:22 | 1 | Headers and words in the Language setting | kept: W18 b5: language |
| rules/resources.md:2 | 1 | Read when: before a run, build, pane or agent starts; you place a job  | kept: Read when (shortened) |
| rules/resources.md:4 | 1 | W7 (placement) | section title: now a `##` heading (headings are not counted) |
| rules/resources.md:5-7 | 3 | Placement: every job goes to a connected machine first (the one with t | kept: W7 b1: placement, allocate |
| rules/resources.md:8 | 1 | Subagents (deputies, reviewers) run in this session; a batch for anoth | kept: W7 b1: subagents run in this session, a batch for another machine goes to ONE session there (clause restored in round 3) |
| rules/resources.md:9-11 | 3 | The automatic nightly starts only where there is room, else it says so | kept: W7 b3: automatic nightly never runs locally while a machine exists; one test run at a time |
| rules/resources.md:12-13 | 2 | A deputy or worker on the laptop runs its tests and type checks with  | kept: W7 b2: --remote-ok, --remote-only |
| rules/resources.md:14 | 1 | A heavy job that must run alone: agent-test-run.sh --key <key> --lock | kept: W7 b2: --lock |
| rules/resources.md:15 | 1 | Never put rm, rmdir or mv inside a bash -c / sh -c string or | enforced by agent_guard: "board guard: rm, rmdir or mv inside bash -c / sh -c / zsh -c: the permission checker cannot see into it; run it as its own command" |
| rules/resources.md:17 | 1 | S3. Resource guard | section title: now a `##` heading (headings are not counted) |
| rules/resources.md:18-19 | 2 | A run (a test command, a build, a new agent pane) starts when need <=  | kept: S3 b1 (limit, health limits) |
| rules/resources.md:20-21 | 2 | A new agent, pane, nightly or full run is also refused while swap is o | kept: S3 b1 (swap and pressure limits, pane MB) |
| rules/resources.md:22-24 | 3 | A run that was never measured is not held back: it starts at once with | kept: S3 b2: unmeasured runs, monitor, workers; the measuring is bin/agent-room.sh |
| rules/resources.md:25-26 | 2 | agent-room.sh health: read only, memory, swap, CPU idle, the 5 bigge | script-documented: bin/agent-room.sh (health, sweep) |
| rules/resources.md:28 | 1 | S4. Usage cap | section title: now a `##` heading (headings are not counted) |
| rules/resources.md:29-30 | 2 | Over the limit: start nothing new; close done and idle panes first; st | kept: S4 b1: over the limit; never stop a working agent |
| rules/resources.md:31-32 | 2 | agent-resources.sh relief is another command: it stops watches only, | script-documented: bin/agent-resources.sh (relief, stop-leftovers) |
| rules/resources.md:33 | 1 | A task manager over cap parks: commit, write state, set idle; the main | kept: S4 b1: a task manager over cap parks |
| rules/resources.md:34-35 | 2 | After a test run and in the sweep, the idle build daemons born during  | kept: S4 b2: build daemons, never kill the human's apps |
| rules/resources.md:36 | 1 | Setting "Load: Max memory %": default 80 (the S3 limit) | script-documented: bin/agent_conf.py (Max memory %) |
| rules/resources.md:38 | 1 | S6. No count caps | section title: now a `##` heading (headings are not counted) |
| rules/resources.md:39-42 | 4 | No count caps: no fixed count of agents, task managers or subagents pe | kept: S6 (one bullet) |
| rules/resources.md:43 | 1 | Session cap: setting "Load: Max Claude sessions" (0 = 4 at 8 GB RAM or | kept: S6 (session cap, the setting; the refusal text: bin/agent-room.sh "Claude sessions running (cap") |
| rules/roles.md:2 | 1 | Read when: you need a role's full duties, a defect must go back to its | kept: Read when (shortened) |
| rules/roles.md:4 | 1 | W6. Roles | section title: now a `##` heading (headings are not counted) |
| rules/roles.md:5 | 1 | Main manager (the "Main manager model" setting) = the main chat. Assig | kept: W6 b1: main manager |
| rules/roles.md:6-7 | 2 | Fast-lane deputy (the "Helper model" setting) = agents/fast-lane-depu | kept: W6 b2: fast-lane deputy, merge deputy |
| rules/roles.md:8-9 | 2 | Reviewer (Reviewer model, default opus-5.6:high) = agents/reviewer.md | kept: W6 b3: reviewer, check deputy |
| rules/roles.md:10 | 1 | The main manager stays free for the human: it runs no long check itsel | kept: W6 b1: the main manager stays free |
| rules/roles.md:11 | 1 | Design Helper (the "Task manager model" setting: it decides with the o | kept: W6 b4: Design Helper |
| rules/roles.md:12-13 | 2 | Task manager (the "Task manager model" setting) = one agent per big fe | kept: W6 b5: task manager and worker |
| rules/roles.md:14 | 1 | Prompt answers: the main manager, or the registered CEO, may answer th | kept: W6 b7: prompt answers (full steps in watch.md W15, once) |
| rules/roles.md:15 | 1 | Prompt answers, known limits: the guard refuses a non-manager's orca  | enforced by bin/agent_guard.py :: "only the main manager or the registered CEO answers a permission prompt" |
| rules/roles.md:16 | 1 | Worker (the "Helper model" setting) = agents/worker.md, subagent of  | kept: W6 b5: worker |
| rules/roles.md:17-18 | 2 | A defect goes back to the worker that wrote it, with evidence (manager | kept: W6 b6: a defect goes back; fix order shape |
| rules/roles.md:19 | 1 | Names: bin/agent-name.sh (SessionStart hook) shows <repo> Manager, | kept: W6 b8: names |
| rules/roles.md:21 | 1 | W10. Second session in the same repo | section title: now a `##` heading (headings are not counted) |
| rules/roles.md:22-24 | 3 | One main manager per repo. agent-start.sh keeps a lock in the shared | kept: W10 b1: one main manager, alive lock = task manager |
| rules/roles.md:25-26 | 2 | Human wants this session as main manager → the human types ! agent-st | kept: W10 b2: take-over only by the human; the exceptions; the script refuses: bin/agent-start.sh :: "REFUSED: pid" |
| rules/roles.md:27-28 | 2 | Human-direct = only a session the human opened by hand. Agent-spawned  | kept: W10 b3: human-direct, helper-join |
| rules/roles.md:29 | 1 | The merge of its last open task closes its pane and removes its line,  | kept: W10 b3: the merge of its last open task closes its pane (restored in W10) |
| rules/roles.md:30-31 | 2 | At start: the script adds a line to agent_worktree.txt (status human | script-documented: bin/agent-start.sh (human-direct) |
| rules/roles.md:32 | 1 | Will change files → open its own worktree first (W7). Only looking → n | kept: W10 b3: its own worktree before changing files |
| rules/roles.md:33 | 1 | Human talks to it directly for now. All task manager rules still apply | kept: W10 b3: task manager rules apply |
| rules/roles.md:34-36 | 3 | Human says "finish" or "report to main manager" → report done + click  | kept: W10 b4: finish, report, close the human-direct session |
| rules/roles.md:37 | 1 | Lock owner dead → take over as main manager, run recovery (S7) | kept: W10 b1: lock owner dead -> take over |
| rules/roles.md:38 | 1 | Talk between sessions: ListAgents → find the peer by its name (W6),  | kept: W10 b6: talk between sessions |
| rules/roles.md:39-40 | 2 | Open a second session with the same permission mode and effort as the  | kept: W10 b7: open a second session, permission mode |
| rules/roles.md:41 | 1 | Task name: every new or switched task, a plain question too, gets its  | kept: W10 b5: the task name first |
| rules/roles.md:43 | 1 | Model change of the main manager (W17; requirements/model-floor.md) | section title: now a `##` heading (headings are not counted) |
| rules/roles.md:44 | 1 | The header of every order is your model now: the "model" of the latest | enforced by bin/agent_model.py :: "is not your model" |
| rules/roles.md:45 | 1 | A hook on every owner prompt prints MODEL CHANGED: <old model> -> <ne | script-documented: bin/agent_model.py (MODEL CHANGED) |
| rules/roles.md:46-48 | 3 | Below the floor: your next reply starts with one question (intended, f | kept: W17 (model change) b1: below floor, the question, intended, a mistake |
| rules/roles.md:49 | 1 | A receiver of a below-floor header from the main manager runs agent-f | kept: W17 (model change) b2: model check by the receiver |
| rules/routing.md:2 | 1 | Read when: the main manager routes a new task, before every dispatch.  | kept: Read when (shortened) |
| rules/routing.md:4 | 1 | W9. Task routing (main manager, before every dispatch) | section title: now a `##` heading (headings are not counted) |
| rules/routing.md:5-6 | 2 | Read agent_worktree.txt first | kept: W9 b1: read agent_worktree.txt, ask every unclear point; an approved task needs no new question |
| rules/routing.md:7 | 1 | Small: one agent, one slice, no new page, no whole-page re-layout. Big | kept: W9 b2: small and big |
| rules/routing.md:8 | 1 | Direct lane (owner 2026-12-23): a change of 30 lines or less in 1 or 2 | kept: W9 b3: direct lane (round 2: 'no merge agent' and 'or touches such a path' restored) |
| rules/routing.md:9 | 1 | A builder (task manager or deputy) reads the code it will change, then | kept: W9 b4: builder questions, QUESTIONS: |
| rules/routing.md:10 | 1 | Design lane: a big task whose scope is a new module, a new page family | kept: W9 b5: design lane |
| rules/routing.md:11 | 1 | Big task: the task manager sends a kick-off report before it builds: i | kept: W9 b5: kick-off report |
| rules/routing.md:12 | 1 | A task on permission, approval or gate logic (recognised in rules/chec | kept: W9 b6: permission/approval/gate logic: spec review first |
| rules/routing.md:13-14 | 2 | Small task (fast lane) → a new deputy subagent in its own git worktree | kept: W9 b2: small task = new deputy in its own worktree, side by side (the '21 tasks, median 22 minutes' evidence dropped) |
| rules/routing.md:15-17 | 3 | A new task gets its own branch and its own agent, also when it touches | kept: W9 b7: own branch; a follow-up goes to the live manager; a manager in its final stage: hold the task until it finishes (restored in round 2) |
| rules/routing.md:18 | 1 | Otherwise → new worktree (W7). Never an Orca worktree and a task manag | kept: W9 b2: never an Orca worktree and a task manager for a small task |
| rules/routing.md:19 | 1 | todo done <X> releases every task queued after X | script-documented: bin/agent-file.sh (release_queued) |
| rules/routing.md:20 | 1 | The main manager runs agent-file.sh next at every wake (a report, a  | kept: W9 b10: agent-file.sh next at every wake |
| rules/routing.md:21-22 | 2 | A task waits only for a real dependency: it needs code that another op | kept: W9 b9: a task waits only for a real dependency; an approved task needs no new question |
| rules/routing.md:23 | 1 | A new worktree or pane goes to the connected machine first that has ro | kept: W9 b10: a new worktree or pane goes to the connected machine first |
| rules/routing.md:24-26 | 3 | Target and base (R1; his words by the approval cases of R8): a task th | kept: W9 b8: target and base, per task, an urgent task that needs a non-urgent one's code |
| rules/routing.md:27 | 1 | A new request may also wait until the working branch is tested and pub | kept: W9 b9: a new request may also wait (restored) |
| rules/routing.md:28 | 1 | Shared first: before parallel features, find the code they share (mode | kept: W9 b9: shared first |
| rules/routing.md:29-30 | 2 | A task is started in the turn it is added, or its wait is recorded wit | kept: W9 b9: started in the turn it is added; main-manager-only items first |
| rules/routing.md:31 | 1 | The todo line comes first: todo add before the worktree, the pane or | kept: W9 b10: todo add first (the guard refuses a launch otherwise: bin/agent_guard.py "names no open todo task") |
| rules/routing.md:32 | 1 | A launch counts only when the agent is seen working: its STAGE <task> | kept: W9 b11: a launch counts when seen working |
| rules/routing.md:33-36 | 4 | After every agent-file.sh tell read its result line; a TELL FAIL is  | kept: W9 b12: TELL FAIL handling (the result lines are printed by bin/agent_watch.py) |
| rules/routing.md:37 | 1 | Within 2 min of a dispatch read the pane: still idle on its welcome sc | kept: W9 b11: read the pane within 2 minutes |
| rules/setup.md:2 | 1 | Read when: you set up a repo, read or change a setting, put a number i | kept: Read when (shortened) |
| rules/setup.md:4 | 1 | Numbers that are not settings are fixed constants in bin/agent_conf.p | kept: setup top bullet: fixed constants in agent_conf.py |
| rules/setup.md:6 | 1 | S1. Settings | section title: now a `##` heading (headings are not counted) |
| rules/setup.md:7-8 | 2 | Settings live only in /plugin -> Installed -> auto-pipeline -> Configu | kept: S1 b1: settings only in Configure |
| rules/setup.md:9 | 1 | the user .claude folder/settings.json is the one shared root of the settings (ever | script-documented: bin/agent-settings.sh (take <key>) |
| rules/setup.md:10 | 1 | Configure holds the 28 settings | script-documented: bin/agent_conf.py (SETTINGS) |
| rules/setup.md:11 | 1 | Repo facts (core paths, guard tests, test commands, edges, real-data a | kept: S1 b3: repo facts live in agent_repo.conf |
| rules/setup.md:12-24 | 13 | Repo facts child_repos=<name>:<abs path>[,...] (parent) and parent_ | script-documented: (round 2: the text now names where sync_union, brand_color and store_* are described) bin/agent_conf.py (child_repos, api_paths, review_docs, db_copy, contract_paths, doc_folders, kept_docs, registry_files, not_db_paths, protect_branches, prerelease_branch, test_group_, rule_docs, ui_standard) |
| rules/setup.md:25 | 1 | Store release facts (the release-playstore and release-appstore skills | script-documented: bin/store-play-release.sh (store_) |
| rules/setup.md:26 | 1 | Design slot facts (/auto-pipeline:design-slots, bin/agent-design-sl | script-documented: bin/agent-design-slots.sh (design.<slot>) |
| rules/setup.md:27 | 1 | New terminals use the "Permissions: Permission mode" setting, default  | kept: S1 b2: new terminals use the Permission mode setting as is |
| rules/setup.md:28 | 1 | /auto-pipeline:settings shows them as a table and never changes them | kept: S1 b1: /auto-pipeline:settings only shows |
| rules/setup.md:29-30 | 2 | No settings file in a repo, none on a machine: start and init move an  | kept: S1 b1: old settings files move into Configure once; a cloud session runs the defaults |
| rules/setup.md:31-33 | 3 | Also holds the watch and housekeep config (housekeep_interval_min) | script-documented: bin/agent_conf.py (housekeep_interval_min, context_clear_at, ceo_watch_min) |
| rules/setup.md:34-35 | 2 | Setup: init offers to merge the permission rules into .claude/setting | kept: S1 b4: init merges the permission rules; agents never hand-edit JSON; allow-block never written |
| rules/setup.md:36 | 1 | Setup: under Orca projects is a symlink and every memory write asks; | kept: S1 b4: autoMemoryDirectory (the 200-character slug limit dropped: a known limit of Claude Code, not a rule) |
| rules/setup.md:37 | 1 | Setup: init asks all vs selected repos; agent-init.sh --scope writes | script-documented: bin/agent-init.sh (--scope) |
| rules/setup.md:38 | 1 | Setup: Claude Code deletes a chat transcript idle more than cleanupPe | kept: S1 b5: chat history is disposable |
| rules/setup.md:39 | 1 | Setup: after a plugin update the start re-runs the repo-level init onc | kept: S1 b4: init re-runs once after an update (--upgrade) |
| rules/setup.md:40-41 | 2 | Update: /auto-pipeline:update (bin/agent-update.sh) pulls the new  | kept: S1 b6: update; failures printed at every start (the worker, stamp and log names are bin/agent_update.py) |
| rules/setup.md:43 | 1 | W17 (settings) | section title: now a `##` heading (headings are not counted) |
| rules/setup.md:44 | 1 | A Main manager, Task manager or Reviewer model below the floor is refu | kept: W17 (settings): models below the floor are refused (bin/agent_conf.py validates) |
| rules/setup.md:46 | 1 | Cloud pack | section title: now a `##` heading (headings are not counted) |
| rules/setup.md:47-48 | 2 | Installing into a cloud repo: the cloud-pack skill (/auto-pipeline:cl | kept: Cloud pack b1 |
| rules/setup.md:49 | 1 | A pack repo runs the plugin on a machine that has it and the pack in t | kept: Cloud pack b2: pack vs plugin, agent-pack-off.sh, STALE PACK |
| rules/setup.md:50 | 1 | The pack lands in .claude/auto-pipeline/ (bin, PRINCIPLES.md, VERSIO | script-documented: bin/agent-cloud-pack.sh (.claude/skills) |
| rules/setup.md:51 | 1 | Runtime terminal (macOS Terminal.app, no Orca; auto-detected from TE | kept: Cloud pack b3: Terminal.app runtime (the AppleScript details: bin/agent-runtime.sh) |
| rules/tests.md:2 | 1 | Read when: you write, pick or run a test, or fix a bug a review or che | kept: Read when (shortened) |
| rules/tests.md:4 | 1 | R8 (tests) | section title: now a `##` heading (headings are not counted) |
| rules/tests.md:5-6 | 2 | Standard (owner 2026-12-23, strict; binds every repo with the plugin): | kept: R8 (tests) |
| rules/tests.md:8 | 1 | W3. TDD | section title: now a `##` heading (headings are not counted) |
| rules/tests.md:9-12 | 4 | Task manager writes the failing tests → worker writes code → tests pas | kept: W3 (one bullet) |
| rules/tests.md:14 | 1 | W4. Multi-agent tests | section title: now a `##` heading (headings are not counted) |
| rules/tests.md:15-16 | 2 | Tests are organised module → feature | kept: W4 b1: each task tests only the part it touched |
| rules/tests.md:17 | 1 | Which tests run follows the blocks (R8): the light RELATED TESTS and G | kept: W4 b1: MODULE TESTS, heavy ones to the release run |
| rules/tests.md:18 | 1 | Batch (owner 2026-12-17: "when all done only do a single test ya, it w | kept: W4 b3: batch, one full run |
| rules/tests.md:19 | 1 | Every test run goes through agent-test-run.sh (S5) | kept: S5 b1: every run through agent-test-run.sh |
| rules/tests.md:20-21 | 2 | The main manager and the merge deputy never re-run tests the task mana | kept: W4 b2: no re-runs by the main manager and merge deputy; after a bounce only the failed |
| rules/tests.md:23 | 1 | S5. Test runs | section title: now a `##` heading (headings are not counted) |
| rules/tests.md:24-25 | 2 | Every test run goes through agent-test-run.sh: it reserves its measu | script-documented: bin/agent_nightly.py (reservation list) |
| rules/tests.md:26 | 1 | Measured weights live per machine (agent_test_weights.json in the gi | script-documented: bin/agent_nightly.py (agent_test_weights) |
| rules/tests.md:27-28 | 2 | Every test run caps its own parallelism, e.g. jest --maxWorkers=2,  | kept: S5 b1: cap parallelism, background by default |
| rules/tests.md:30 | 1 | W20. Standard | section title: now a `##` heading (headings are not counted) |
| rules/tests.md:31 | 1 | Tests first, with a red proof, only for money, permission, approval an | kept: W20 b1: tests first only for money, permission, approval, gate |
| rules/tests.md:32-33 | 2 | A rule-wording change is a doc change: no test run, no EXAMPLES TEST | kept: W20 b1: a rule-wording change is a doc change; seconds-tests on the laptop |
| rules/tests.md:34 | 1 | Rubbish: never written, deleted when found. Word-check tests (assert a | kept: W20 b2: rubbish list |
| rules/tests.md:35 | 1 | DIFF SCAN flags an added word-check test or count pin unless the line, | enforced by bin/agent_level.py :: DIFF SCAN flags an added word-check test or count pin unless it carries '# keep: <reason>' |
| rules/tests.md:36 | 1 | Code with zero callers is deleted too. Requirement docs stay | kept: W20 b2: zero callers deleted, requirement docs stay |
| rules/time.md:2 | 1 | Read when: you estimate a task, write a TIME line, close a task's time | kept: Read when (shortened) |
| rules/time.md:4 | 1 | W11. Time | section title: now a `##` heading (headings are not counted) |
| rules/time.md:5-6 | 2 | Every task gets an estimate in minutes before dispatch, on its todo li | kept: W11 b1: estimate, guess first |
| rules/time.md:7 | 1 | The est on the todo line is the number estimate prints; an est equal | enforced by bin/agent-file.sh :: "is the --guess; give the number the estimate printed, or --why" |
| rules/time.md:8 | 1 | estimate prints a p50 and a p85 from past errors: say "about p50, 85 | kept: W11 b1: say p50 and p85 |
| rules/time.md:9-12 | 4 | Estimate = agent work only. Waiting is not work: mock gate, owner ques | kept: W11 b2: waiting is never work |
| rules/time.md:13-17 | 5 | Every done report has one line: TIME: est <n>m, actual <n>m, wait <n> | kept: W11 b3: TIME line, done = merged and cleaned, work over 2x, time from date |
| rules/time.md:18 | 1 | Scope grows → re-estimate, on the record: todo est <task> +<m> keeps | kept: W11 b4: re-estimate on the record |
| rules/time.md:19 | 1 | Before a new estimate: bin/agent-file.sh time, then bin/agent-file. | kept: W11 b1: time then estimate before a new estimate |
| rules/time.md:20 | 1 | A time question from the human → a duration AND a clock time, and when | kept: W11 b5: eta for a time question |
| rules/time.md:21-25 | 5 | The estimator trains its first version at 30 clean tasks, then retrain | script-documented: bin/agent_estimate.py (MIN_TASKS) |
| rules/traps.md:2 | 1 | Read when: a push is denied, a pane launch is refused, a cross-session | kept: Read when (shortened) |
| rules/traps.md:4 | 1 | W16. Known traps | section title: now a `##` heading (headings are not counted) |
| rules/traps.md:5-6 | 2 | A push to the working branch denied by the auto-mode classifier → neve | kept: W16 b1: denied push or refused launch |
| rules/traps.md:7-8 | 2 | A cross-session message held because permission modes differ → say so, | kept: W16 b2: held message, MODE MISMATCH |
| rules/traps.md:9 | 1 | A pane launch refused by the auto-mode classifier → never retry with a | kept: W16 b1: a pane launch refused |
| rules/traps.md:10 | 1 | Remote Orca pane: a long terminal send (~4 KB) arrives cut → write t | kept: W16 b3: a long send arrives cut |
| rules/traps.md:11-12 | 2 | A pane that died after idle compaction is resumed by name (claude --r | kept: W16 b4: resume by name, find the pane |
| rules/traps.md:13 | 1 | terminal read shows only the visible screen → use --cursor | kept: W16 b3: terminal read --cursor |
| rules/traps.md:14 | 1 | Linux outside Orca: bare orca is the screen reader → use orca-ide | kept: W16 b5: Linux outside Orca |
| rules/traps.md:15 | 1 | A send while the target is mid-turn can be lost → re-read and resend | kept: W16 b3: a send mid-turn can be lost |
| rules/traps.md:16 | 1 | Screen locked → the Chrome extension tab is hidden → use headless Chro | kept: W16 b5: screen locked |
| rules/traps.md:17-18 | 2 | STALE PLUGIN line → call the newest bin path, in every brief too; no r | kept: W16 b6: STALE PLUGIN, /reload-plugins |
| rules/traps.md:19 | 1 | An rm / rmdir on a variable path always uses ${VAR:?} (rm -rf "${S: | enforced by agent_guard: "board guard: rm on a variable path: write ${VAR:?} (rm -rf \"${OUT:?}/cache\") so an empty variable cannot reach /" |
| rules/traps.md:20-21 | 2 | The secret guard reads the command text (and the Read and Grep tools): | kept: W16 b8: guard limits |
| rules/traps.md:22 | 1 | Terminal.app runtime: a native tab is its own AppleScript window, and  | kept: W16 b9: Terminal.app window ids |
| rules/traps.md:23 | 1 | Terminal sessions use the user .claude folder, Orca sessions their Orca profile ho | kept: W16 b9: two settings copies |
| rules/ui.md:2 | 1 | Read when: a task has a new page, a re-layout or a mock, or runs a FLO | kept: Read when (shortened) |
| rules/ui.md:4 | 1 | W2. UI | section title: now a `##` heading (headings are not counted) |
| rules/ui.md:5-12 | 8 | Clickable mock first (prototype artifact) | kept: W2 b1: mock first, only for a new page or a re-layout, screenshots of the real page, no mock for a row or column |
| rules/ui.md:13 | 1 | A design-lane task (W9): the design lane's mock slot makes the mock  | kept: W2 b3: design-lane mock slot; 'every task there that changes what a user sees has one' restored in round 2 |
| rules/ui.md:14-16 | 2 | The approved mock is the acceptance criterion of the task | kept: W2 b1: the approved mock is the acceptance criterion; then real code |
| rules/ui.md:17 | 1 | W5. Web UI testing | section title: now a `##` heading (headings are not counted) |
| rules/ui.md:18-20 | 3 | Claude in Chrome, not Playwright, on orca and plain | kept: W5 b1: Claude in Chrome; the check deputy drives; others write the click path |
| rules/ui.md:21-22 | 2 | Unit tests are not proof of a flow a user can reach: FLOW CHECK is (R8 | kept: W5 b1: unit tests are no proof of a flow; real-device list |
| rules/ui.md:23-25 | 3 | UI CHECK: the real page against the approved mock or the before screen | kept: W5 b2: UI CHECK |
| rules/ui.md:26-27 | 2 | The owner says pass = pass; agents follow his final decision. Only a c | kept: W5 b3: owner says pass = pass; no other person's account |
| rules/ui.md:28-30 | 3 | Ask agent-runtime.sh browser first: chrome, headless or none | kept: W5 b4: agent-runtime.sh browser: chrome, headless, none |
| rules/watch.md:2 | 1 | Read when: you start, restart or handle the watch (main manager), or r | kept: Read when (shortened) |
| rules/watch.md:4 | 1 | W15. Watch | section title: now a `##` heading (headings are not counted) |
| rules/watch.md:5 | 1 | After a watch wake the first action is to start the watch again, then  | kept: W15 b1: restart the watch first |
| rules/watch.md:6-7 | 2 | The watch also wakes the main manager when there is room for a queued  | kept: W15 b2: WATCH ROOM, board warnings |
| rules/watch.md:8-9 | 2 | blocked on prompt (a pane sits on a Claude Code permission prompt or | kept: W15 b3 and b4: blocked on prompt, a pane you did not launch |
| rules/watch.md:10 | 1 | Stall detection is the watch: each sweep reads the pane screen and the | kept: W15 b6: a stall = 3 sweeps; nudge once |
| rules/watch.md:11 | 1 | Verify every launch within 2 min: seen working, never a sweep 'ok' (ru | kept: W15 b1 / routing.md: verify a launch |
| rules/watch.md:12 | 1 | One agent-watch.sh --all in the background (Bash run_in_background)  | kept: W15 b1: one watch, restart after each wake |
| rules/watch.md:13 | 1 | A follower (detached agent_watch.py --all --follow) only logs and ke | script-documented: bin/agent_watch.py (follower, watch_unheard_min, UNHEARD) |
| rules/watch.md:14 | 1 | A task manager's HEARTBEAT, ACK, report and question go into agent_st | kept: W15 b5: heartbeat and report go to state only; the wake list |
| rules/watch.md:15 | 1 | DONE FAIL → the main manager reviews the report, then sends the task m | kept: W15 b6: DONE FAIL |
| rules/watch.md:16 | 1 | LOST (the watch cannot reach a machine or a pane) → wait one more swee | kept: W15 b7: LOST |
| rules/watch.md:17 | 1 | WATCH LOST <task>: no task manager pane = a task with an open todo l | kept: W15 b7: WATCH LOST no task manager pane |
| rules/watch.md:18-19 | 2 | Never redispatch a LOST task on another machine by itself | kept: W15 b7: never redispatch by itself; relaunch line |
| rules/watch.md:20 | 1 | The watch carries a task's stage to the main repo from the newest STAG | script-documented: bin/agent_watch.py (STAGE line, HEARTBEAT step) |
| rules/watch.md:21-22 | 2 | A manager at its idle prompt while its own background run goes (pane s | kept: W15 b6: a manager idle during its own background run is not a stall |
| rules/watch.md:23-24 | 2 | A task manager that reads a TELL <sha8> block writes ACK <sha8> in | kept: W15 b5: ACK, tell |
| rules/watch.md:25-26 | 2 | After a compact or clear restart the watch with run_in_background; nev | kept: W15 b1: run_in_background, never &; start and resume print the command |
| rules/watch.md:27 | 1 | The board says not confirmed <n>m when a task is not watched or has  | kept: W15 b1: not confirmed on the board |
| rules/watch.md:28 | 1 | A stall → nudge once, wait 10 min, then salvage (commit what is there) | kept: W15 b6: a stall -> nudge once, wait 10 min, salvage |
| rules/watch.md:29 | 1 | Every brief says how to report, how to ask, how to report done (pass/f | kept: W15 b5: every brief says how to report |
| rules/worktrees.md:2 | 1 | Read when: you open a worktree, merge a task, clean up after it, run t | kept: Read when (shortened) |
| rules/worktrees.md:4 | 1 | W7. Big feature (full lane) | section title: now a `##` heading (headings are not counted) |
| rules/worktrees.md:5 | 1 | Before opening a worktree: idle or done worktrees > 0 → deputy cleans  | kept: W7 b1: idle or done worktrees are cleaned first |
| rules/worktrees.md:6-8 | 3 | A worktree needs Orca. agent-runtime.sh kind picks the shape | kept: W7 b1: Orca guide first |
| rules/worktrees.md:9-10 | 2 | One task manager inside it | kept: W7 b1: one task manager inside, workers |
| rules/worktrees.md:11 | 1 | plain or cloud → no worktree, no second terminal. Main manager runs th | kept: W7 b1: plain or cloud: no worktree |
| rules/worktrees.md:12 | 1 | One agent = one worktree = one branch = one terminal. Push at every st | kept: W7 b2: one agent = one worktree = one branch = one terminal |
| rules/worktrees.md:14 | 1 | W8. Merge and cleanup | section title: now a `##` heading (headings are not counted) |
| rules/worktrees.md:15-17 | 3 | The merge deputy merges into the working branch (ap-main-<name>) in th | kept: W8 b1: the merge deputy merges; production tasks via promote --task; merge back |
| rules/worktrees.md:18-19 | 2 | The merge deputy runs agent-file.sh checks gate <task> first: GATE R | kept: W8 b1: the gate first, delete branch and worktree |
| rules/worktrees.md:20-21 | 2 | Every merge ends with cleanup, in every case: a task manager pane, a s | kept: W8 b2: every merge ends with cleanup |
| rules/worktrees.md:22-24 | 3 | human-direct protects only the human's own session pane; the sweep nev | script-documented: bin/agent_cleanup.py (unused_pane_min) |
| rules/worktrees.md:25-27 | 3 | Whatever is sent to another machine is cleaned up there when it is don | kept: W8 b2: cleanup on another machine; never skip |
| rules/worktrees.md:28-30 | 3 | Main manager verified + waiting for the owner's yes → agent-file.sh ch | kept: W8 b3: verified and waiting for the owner's yes |
| rules/worktrees.md:31 | 1 | Delete the branch and close the todo line only after the merge is veri | kept: W8 b2: delete the branch and close the todo line only after the merge is verified |
| rules/worktrees.md:32-33 | 2 | Meanwhile the pane and the worktree may go while waiting for the owner | kept: W8 b1: deputy runs worktree rm and todo done --merge |
| rules/worktrees.md:34-35 | 2 | Sweep: bin/agent-cleanup.sh --apply after every merge, at session st | kept: W8 b4: sweep and housekeep |
| rules/worktrees.md:36 | 1 | The housekeep pass runs agent-file.sh state trim on the main repo's  | script-documented: bin/agent_housekeep.py (state trim) |
| rules/worktrees.md:37-38 | 2 | The main manager reads the HOUSEKEEP block in agent_state.txt at its n | kept: W8 b5: read the HOUSEKEEP block |
| rules/worktrees.md:39-44 | 6 | Main manager only. Task managers, Helpers and workers never run it | kept: W8 b4: sweep scope, safe items only, one table for the rest |
