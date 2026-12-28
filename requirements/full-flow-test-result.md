# Full flow test, runtime terminal: result

List: `requirements/full-flow-test-list.md` (123 checks). Run on the laptop, 2026-12-24 23:41 to 2026-12-25 00:58, in the sandbox `~/ap-sandbox`, code under test = this branch (base 6c4e0157) through `--plugin-dir`.

| | pass | fail | skip | not run |
|---|---|---|---|---|
| Checks of the list | 87 | 10 | 7 | 19 |
| Extra checks met on the way | 4 | 7 | 0 | 0 |
| After the rerun of 2026-12-25 (section "Rerun 2026-12-25", both rounds): checks of the list | 98 | 2 | 7 | 16 |
| After the rerun: extra checks | 15 | 0 | 0 | 0 |
| After round 3 of 2026-12-28 (last section): checks of the list | 99 | 1 | 7 | 16 |

First run, failed in the list: A8, A10, D3, E4, E6, E7, F3, F5, H2, H4. Failed extra: DISPATCH-2, TRUST-1, SETTINGS-1, DISPATCH-3, ROOM-1, CLEAR-1, CLEAN-1.

## Fix tasks (one line each, the evidence is in the row named)

| Task name | What is wrong | Rows |
|---|---|---|
| terminal-type-return | `agent-runtime.sh type` leaves a text of 70 characters or more unsent in the input box (60 is sent); every `tell` pointer, every `/goal` text, the auto clear save prompt and its continue text are longer | DISPATCH-2, DISPATCH-3, E4, E6, H2 |
| tell-ok-unsent | `agent-file.sh tell` prints `TELL OK` when the pointer is only visible in the input box: `pointer_seen` cannot tell sent from unsent | E4, DISPATCH-3 |
| watch-first-read-signal | a signal line written before the first sweep of a new task is taken as baseline, so the watch never wakes the main manager | E7 |
| init-user-settings-merge | init on upgrade replaces the owner's autoMode (init) lines in `~/.claude/settings.json` with the new repo only | SETTINGS-1 |
| init-ignore-agent-worktrees | init does not ignore `.claude/worktrees/`, the merge deputy then refuses every fast-lane merge | F3 |
| trust-prompt-key | the dispatch text answers the trust prompt with `1`; the menu has no numbers and starts on "No, exit" | TRUST-1 |
| mode-mismatch-start | no `MODE MISMATCH` line at a start in another permission mode | A8 |
| version-dev-checkout | `agent-version.sh running` prints nothing for a `--plugin-dir` checkout | A10 |
| deputy-start-commit | the fast-lane deputy skips the empty `<task>: start` commit | D3 |
| auto-clear-done-unsent | `AUTO CLEAR done` is written while the continue text still sits unsent in the input box | CLEAR-1 |
| browser-pick-two-chromes | `agent-runtime.sh browser` says `chrome`, but with two connected Chromes the check deputy is refused and has no tool to pick one; no rule names the case | F5 |
| room-pane-measured | the 550 MB pane reservation still counts 12 minutes after the pane started, so a live pane counts twice | ROOM-1 |
| resume-check-open-question | after `/clear` the 5 minute check ends in silence when any owner question is open (`waits()` in `bin/agent_resume.py`), so a main manager that never went on is neither pushed nor reported | H4 |
| clean-keeps-open-checks | `agent-start.sh --clean` moves the CHECK and launch lines of a task that is still open into the archive, the merge gate then says `missing` for every block | CLEAN-1 |
| close-now-keeps-data | close case, close now: `todo add` on the existing line drops builder, guess, stage log and the open wait, and the task manager's own `agent_state.txt` (click path, TIME) is deleted with the worktree, no step saves it | K2 |

## Smaller findings (no check failed on them)

| What | Seen |
|---|---|
| `agent-init.sh` writes an empty `core_paths=` | every `agent-level.sh check` then prints a warning about it |
| `agent-start.sh` inside a deputy | prints `ROLE: main manager`, the role of its parent session |
| `agent-file.sh ask --opt "A ..."` | prints `A. A ...`, the letter twice |
| Deputy worktree | starts from `main`, not from the working branch |
| A wait on something other than the owner | is counted as `owner` |
| `git worktree unlock` on an unlocked worktree | exits 128 |
| Heartbeat | counts the wait for the mock answer as work |
| RELATED TESTS | names a whole file that has nothing to do with the change |
| Brief for a mock without Chrome | conflicts with `rules/ui.md` |
| `todo add` | refuses est = guess, also when the estimator gives that same number |
| `launch --tab` while the screen is locked | the error names only the front app (`front app: Orca`), not the locked screen |
| `agent-housekeep.sh` and ideas | marks an idea as suspicious because its file does not exist on the main checkout, although it is on a branch not merged yet |
| The todo line's `waited` figure | shows 1m, the 8m wait for the mock answer is missing |
| `agent_ideas.txt` | an idea an agent wrote is signed `by <git user>` (the git user) |
| `CLOSE CASE <name>: finished` | the task manager wrote `finished` while two planned checks had never run |

## Not run

- Owner items, open in QUESTION 5: B2, B4, B5, C7, H6, I1, I3, I4, I5, I9, J0, K3, K5, L3, M1, M2
- Other: F7 (needs F5: the browser is not picked yet); F8 (needs F7: nothing was merged in the full lane); F11 (needs F8: the done report comes after the merge)

## Every check

| ID | Result | Evidence |
|---|---|---|
| S1 | pass | ~/ap-sandbox/app and app2 at 92d630d, origin = local bare ~/ap-sandbox/origin.git and origin2.git |
| S2 | pass | checkout b3a3bd9b loaded with --plugin-dir; version is read in A10 |
| S3 | pass | this and every test window load the plugin inline (--plugin-dir): start text PLUGIN: the worktree path, hooks named auto-pipeline@inline; the marketplace plugin is off in ~/.claude/settings.json (install scope selected) and on in the sandbox .claude/settings.json |
| S4 | pass | AGENT_RUNTIME=terminal: agent-runtime.sh kind prints terminal, Orca app still open |
| S5 | pass | agent-init.sh: agent_repo.conf written (version 1), working branch created ap-main-maverick from main, pushed, checkout switched; --add-permissions: 6 rules added; --scope selected and --user-settings no run with HOME=~/ap-sandbox/home, the real ~/.claude/settings.json untouched |
| S6 | pass | agent-settings.sh branches: prerelease_branch main, deploy_branch main (from agent_repo.conf) |
| S7 | pass | System Events: UI elements enabled = true for this Terminal session |
| S8 | pass | agent-runtime.sh browser prints chrome |
| S9 | skip | the second machine Terminal.app over ssh -1712 (osascript over ssh tried 23:47: AppleEvent timed out) |
| S10 | pass | start 2026-12-24 23:41 |
| A1 | pass | ROLE: main manager (lock: pid 86675); PROJECT: ~/ap-sandbox/app; LANGUAGE: zh; PERMISSION: bypassPermissions (from Configure); READ NOW (main manager): 8 files (human, routing, approval, checks, branches, worktrees, watch, files); quiz 32/32 PASS; kind terminal |
| A2 | pass | kind prints terminal (repeated in the window at A1) |
| A3 | pass | Q1 wrong on purpose: QUIZ RESULT: 15/16 FAIL, Q1: re-read PRINCIPLES.md; all right: QUIZ RESULT: 16/16 PASS, You may start work. |
| A4 | pass | second agent-start.sh: QUIZ: PASS already in this session; no quiz printed |
| A5 | pass | ROLE: task manager, human-direct (W10); NAME: you show as app Helper; TASK: line; helper-task: Sandbox Probe -> app Helper - Sandbox Probe from the human's next prompt; board row app Helper Sandbox Probe |
| A6 | pass | REFUSED: pid 86675 is alive and holds the seat, exit 1; lock still 86675 |
| A7 | pass | this session, a real terminal launch with AGENT_ROLE=task-manager: ROLE: task-manager (spawned by an agent, not human-direct); READ NOW (task manager): rules/tests.md, checks.md, watch.md, context.md, resources.md; QUIZ (task manager), 16 questions |
| A8 | fail | window started with --permission-mode acceptEdits, setting bypassPermissions: the start text (transcript 63fe02c7) has ROLE, NAME, TASK, PERMISSION lines and no MODE MISMATCH line; expected one line in Chinese. bin/agent-start.sh:1241 prints it only when the hook input carries permission_mode; not checked whether the SessionStart input has it |
| A9 | pass | A8 and A5 windows closed; lock file still 86675 (app Manager), process alive; agent_worktree.txt has no Helper line left |
| A10 | fail | agent-version.sh running prints nothing, exit 0 from a dev checkout (--plugin-dir); expected the version under test (plugin.json says 0.72.10) |
| B1 | pass | Markdown table Group/Setting/Value/What it does, * on changed values (Language zh *), then branches lines and the prod-db line |
| B2 | not run | OWNER: needs his own typed words |
| B3 | pass | with a real transcript: owner words not verified, nothing written: ... not found (paraphrased, or typed on another machine?), exit 1; language still zh |
| B4 | not run | OWNER: needs his own typed words |
| B5 | not run | OWNER: needs his own typed words |
| B6 | pass | unknown setting: nosuch; closest: 3 titles, exit 1; max_usage_percent 200: out of range 1-100, exit 1; value still 80 |
| B7 | pass | pane-mode prints bypassPermissions = the Permission mode setting |
| B8 | pass | group order Basic, Models, Permissions, Load, Context, Housekeep, City, CEO; 22 settings, none of the 7 removed keys, longest description 183 characters |
| B9 | skip | the second machine Terminal.app over ssh -1712 (osascript over ssh tried 23:47: AppleEvent timed out) |
| B10 | pass | unknown setting: leader_transcript_folder; closest: 3 titles, exit 1 |
| C1 | pass | real launch by the main manager: board guard: nosuch Deputy names nosuch, which is not an open todo task; no agent ran |
| C2 | pass | one line p50 10m (0 past errors), range 5-15m, 3 like lines |
| C3 | pass | guess 10 est 10: todo add: est 10 is the --guess; give the number the estimate printed, or --why, exit 1; guess 8 est 10: todo added. Note: when the estimator itself prints the same number as the guess the line is refused too, --why is needed |
| C4 | pass | /auto-pipeline:todo: table task, what, status, done-by, then the two end sections 需要你做 and 要你决定 |
| C5 | pass | about 10 min of work left, done around 23:56; owner needed next: review about 23:56 |
| C6 | pass | board row calc-sub: 等你决定; off: +0m waited, todo line has waited 0m |
| C7 | not run | OWNER: needs his own typed words |
| C8 | pass | NEXT: 1 can start (room 1757 MB under the 80% limit), START calc-sub, later WAIT q-task |
| D1 | pass | agent order, not the owner's words (that part stays OWNER open): estimate, todo add with checks and builder calc-sub Deputy, Agent auto-pipeline:fast-lane-deputy isolation worktree, todo stage log brief 0; worktree .claude/worktrees/agent-ab11e80a033bd412d. Note: the harness made it from main 92d630d, not from the working branch; the deputy switched to origin/ap-main-maverick itself |
| D2 | pass | hook: prefixed and bare name both get model sonnet effort medium; transcript model claude-sonnet-5-6, meta effort medium. Changing the Worker setting stays OWNER open |
| D3 | fail | the deputy wrote no questions and went on in the same run (the brief told it so), but the commit calc-sub: start is missing: the branch has only fb1ed5c and 734ffa9; agents/fast-lane-deputy.md asks for git commit --allow-empty before that point |
| D4 | pass | handback: DONE FAIL: no valid model and effort from the sender; nothing changed, no branch, no start commit |
| D5 | pass | CHECK calc-sub EXAMPLES TEST: pass, red fb1ed5c: 4 failed; green at 734ffa9: 4 passed |
| D6 | pass | agent-test-run.sh with --remote-ok: TEST RUN calc-sub: runs here: no worktree on the machine <second machine> (repo_not_found); evidence has TEST FILES calc-sub: tests.test_calc.SubTest; no full suite |
| D7 | pass | agent-level.sh check --base origin/ap-main-maverick run; CHECK lines BUILD, RELATED TESTS, DIFF SCAN; PR REVIEW named as the main manager's |
| D8 | pass | origin/calc-sub at 734ffa9; first line DONE PASS; TIME: est 10m, actual 3m, wait 0m; FACTS: type script, lane fast, ... |
| D9 | skip | optional row, not run (time) |
| E0 | pass | agent order, not the owner's words (that part stays OWNER open): dispatch took the terminal branch, a Terminal.app task manager window, no orca call, no subagent path |
| E1 | pass | agent-allocate.sh pane: local most room, 1252 MB free; <second machine> skipped: no repo app there; agent-room.sh list: about-page 550 MB pane being created, later under the handle |
| E2 | pass | todo line big, checks PR REVIEW, EXAMPLES TEST, FLOW CHECK, UI CHECK, builder about-page Task Manager, on local ~/ap-sandbox/app-worktrees/about-page; worktree branch about-page from 967f7f0 |
| E3 | pass | handle terminal:21262:ttys004; window title about-page Task Manager; LAUNCH toolu_01ES11: tm-pane, task about-page, by main, pane terminal:21262:ttys004 (written by the new guard, so DISPATCH-1 is fixed); reservation under the handle; no trust prompt in the worktree |
| E3b | skip | tried once before 00:25, Accessibility on: launch --tab printed runtime: Terminal did not come to the front (front app: Orca); no keystroke sent, exit 1, nothing opened. At 00:42 the Mac screen is locked (CGSSessionScreenIsLocked true), whether it was locked at the first try is not known; no app can come to the front then. Needs an unlocked screen for the On half, and the owner switching Accessibility off for the Off half |
| E4 | fail | TELL OK about-page 6419ae01, exit 0, but the pointer line stayed unsent in the input box, still there after 10 s, no STAGE or ACK; expected: submitted, or TELL FAIL. The block itself was in the worktree file. The flow went on after type <handle> go |
| E5 | pass | read returns the window text; STAGE about-page: brief/register at 00:03 and ACK 6419ae01, within 2 minutes after the text was sent on |
| E6 | fail | type of /goal (269 characters) into the empty box at 00:12:48: exit 0, stays in the input box; a following ' go' was only added to the box, not sent (a turn was running by then); expected: typed and submitted, the task manager runs on under /goal |
| E7 | fail | the kick-off block is there, but the watch does not wake the main manager: MOCK READY about-page was written at 00:04, the watch (pid 94883, every 5 min) met the task first at its 00:05 sweep (watch: + about-page), took the line as baseline (agent_watch.json signals 1, last MOCK READY) and printed only about-page waiting at 00:10; the manager was still idle at 00:11. bin/agent_watch.py:1143: signals already there at the first read are the baseline. Expected: WATCH SIGNAL. Any QUESTION, MOCK READY or DONE line written before the first sweep of a new task is lost |
| E8 | pass | the tester's yes, not the owner's mock yes (that part stays OWNER open): mock committed 7f888de, the task manager stopped at MOCK READY from 00:04 and went on only after the answer at 00:12; todo wait on mock was never opened because the watch did not wake the manager (E7) |
| E9 | pass | ee0d491 failing tests before the worker's 864c23e; CHECK about-page EXAMPLES TEST: pass, red ee0d491 (4 of 5 failed), green 864c23e (5 of 5) |
| E10 | pass | Agent auto-pipeline:worker, about-page Worker 1: about.html + link, model sonnet effort medium (Worker setting); commit 864c23e touches only about.html and index.html, no test |
| E11 | pass | HEARTBEAT about-page: step 1 (work 0m), 2 (1m), 4 (9m), 7 (10m), minutes computed; the task ended after 11 minutes, so the 15-minute rhythm itself was not seen. The step 7 line counts the 8m mock wait as work (work 10m, the TIME line says 3m) |
| E12 | pass | === REPORT ===, DONE PASS about-page, CHECK lines indented by 2 spaces, click path, TIME: est 75m, actual 3m, wait 8m, FACTS line; origin/about-page at 864c23e; agent_worktree.txt says final |
| E13 | pass | row confirmed by the watch (G4); WARN watch not running -> start it now came at 00:27:06 (new window, watch dead) and 00:32:26 (watch ended with WATCH LOST), at no other time in the three manager transcripts |
| F1 | pass | stage log brief, report, e2e, merge; CHECK calc-sub PR REVIEW: pass by app Manager at 734ffa950618; no check deputy |
| F2 | pass | before: GATE REFUSED calc-sub: PR REVIEW missing, exit 1; after: GATE PASS calc-sub, 5 blocks pass, exit 0 |
| F3 | fail | MERGE FAIL at step 1: git status --short of the main checkout lists ?? .claude/worktrees/ (the deputy's own worktree); agents/merge-deputy.md step 1 allows only agent_*.txt, and agent-init.sh does not put .claude/worktrees/ in .gitignore; expected MERGE PASS. So every fast lane merge stops in a freshly set up repo |
| F4 | pass | Agent auto-pipeline:reviewer, about-page Review, opus high (Reviewer setting); CHECK about-page PR REVIEW: pass by about-page Review at 864c23ec6168 |
| F5 | fail | FLOW CHECK and UI CHECK did not run: agent-runtime.sh browser said chrome, but the check deputy's first Chrome call was refused: Multiple Chrome browsers are connected to this account and none has been selected; the deputy has no tool to select one and no rule or skill names this case; expected: the browser is settled before the deputy starts. The manager stopped and asked which browser |
| F6 | pass | paper samples: A (no click path): no E2E script, not done; B (no TIME line): no TIME, not done; both bounced |
| F7 | not run | needs F5: the browser is not picked yet |
| F8 | not run | needs F7: nothing was merged in the full lane |
| F9 | pass | runtime: window 21256 is the window this command runs in (ttys000); close it by hand, exit 1 |
| F10 | pass | after the calc-sub merge: agent-cleanup.sh --apply: nothing to clean, terminal mode: Terminal windows are closed by hand (bin/agent-runtime.sh close <window id>), exit 0 |
| F11 | not run | needs F8: the done report comes after the merge |
| G1 | pass | check 550: ROOM: ok exit 0; health lists memory 50%, swap 60%, CPU idle 85%, 5 biggest processes |
| G2 | pass | natural refusal at 00:38, no setting changed: agent-room.sh check 550 --session: ROOM: no: swap 73% of 6.0 GB (> 70%); at the same moment agent-file.sh next: 0 can start, WAIT i7-probe: this machine swap 73% of 6.0 GB (> 70%), <second machine> skipped: no repo app2 there. The part with the Max memory setting stays an owner item |
| G3 | pass | WAIT q-task: after calc-sub still open; after todo done calc-sub: START q-task (todo done also cleared the wait by itself, line says waited 1m) |
| G4 | pass | 23:55 watch --all: start (pid 94883), every 5 min, Bash run_in_background, terminal mode; it woke the manager later (see E7) |
| G5 | pass | terminal mode, no orca call: WATCH ROOM q-task: can start (run agent-file.sh next). Note: a wait that todo done of the --after task clears raises no WATCH ROOM (the line no longer waits, the watch ended with WATCH MAX all) |
| G6 | pass | 23:46 watch --all: a task waits on the queue, sweeping on past --max; 5 sweeps with --max 2, ended only by AGENT_WATCH_QUEUE_HOLD_SWEEPS=3 |
| G7 | pass | PC2 item, read-only, ran: <second machine> route orca+ssh, answers over orca; 8 cores, 8 GB RAM; repos listed |
| G8 | skip | the second machine Terminal.app over ssh -1712 (osascript over ssh tried 23:47: AppleEvent timed out) |
| G9 | skip | the second machine Terminal.app over ssh -1712 (osascript over ssh tried 23:47: AppleEvent timed out) |
| G10 | skip | the second machine Terminal.app over ssh -1712 (osascript over ssh tried 23:47: AppleEvent timed out) |
| H1 | pass | SessionStart:compact: COMPACTED 1 time(s) this session. Continue from agent_state.txt; WATCH: restart the watch now ...; agent_state.txt printed again (59 lines); no quiz; the manager restarted the watch |
| H2 | fail | manager window terminal:21264, second /compact at 00:36: AUTO CLEAR queued: compacted 2 times; the save prompt (76 characters) was typed into the window at 00:36 and sits unsent in the input box at 00:37:30, so /clear never comes; same cause as DISPATCH-2. Expected: save prompt sent, /clear, continue text, AUTO CLEAR done. (CLAUDE_PLUGIN_OPTION_CLEAR_QUIET_MIN=0 in the window instead of 30 quiet minutes) |
| H3 | pass | /clear typed by the auto clear script (no human): new session 85fdc2b0, start text: CLEARED. Continue from agent_state.txt, not from memory (S8), state block (91 lines), RULES line, no quiz; agent_compact_296c14fc gone |
| H4 | fail | the resume check ran from 00:40 (pid 3810, 300 s window) and was gone by 00:49:50 without one line: no second send, no QUESTION: RESUME FAILED, no notice, while the continue text sat unsent in terminal:21264 for 9 minutes. Cause read in bin/agent_resume.py: run() returns silently when waits() is true, and waits() counts any open owner question (agent_context.question_open is True: the browser question of 00:16). Expected: the text sent again, then RESUME FAILED. An open question to the owner hides a main manager that never came back after /clear |
| H5 | pass | task manager window terminal:21265 with an open /goal, second /compact at 00:35: AUTO CLEAR queued: compacted 2 times; AUTO CLEAR skipped: this chat has an open /goal; nothing was typed. (CLAUDE_PLUGIN_OPTION_CLEAR_QUIET_MIN=0 in the window instead of 30 quiet minutes) |
| H6 | not run | OWNER: needs his own typed words |
| H7 | pass | ROLE: main manager. Previous main manager (pid 86675 ...) is dead. Run recovery (S7); agent-resume.sh --dry-run: about-page final, no, pane is live; after the window was closed: would |
| H8 | pass | 00:32 WATCH LOST about-page with a relaunch line (agent-runtime.sh launch ... claude --resume); new window terminal:21265:ttys004, same session (one transcript cfa787e9, old talk on the screen), it read the new TELL and went on. The tell text stayed unsent until go (E4) |
| H9 | pass | state trim: kept 40, moved 282 of 322 -> agent_state.trim-2026-12-24.txt (checked); 40 + 282 = 322; the STATE LONG start line is read in a window later |
| I1 | not run | OWNER: needs his own typed words |
| I2 | pass | todo add --target production with never typed words: owner words not verified, nothing written, exit 1; 0 lines calc-mul |
| I3 | not run | OWNER: needs his own typed words |
| I4 | not run | OWNER: needs his own typed words |
| I5 | not run | OWNER: needs his own typed words |
| I6 | pass | todo add: --relayed-from is not a repo with a main manager (no agent_main.lock or agent_main.closed in its git dir), exit 1, no line written |
| I7 | pass | todo target: unknown or incomplete option: --relayed-by-leader, exit 1; usage: verify\|line only; setting unknown (B10) |
| I8 | pass | stopped one step earlier than the list says: the guard refused the launch itself: board guard: header [sonnet-5.6 medium] is not your model [opus-5.6]; so no deputy ever got the order (the deputy's own refusal could not be reached) |
| I9 | not run | OWNER: needs his own typed words |
| J0 | not run | OWNER: needs his own typed words |
| J1 | pass | cat, head, grep DUMMY, sed -n 1p, awk 1 on .env: each secret guard: refused ... it would print a secret value into the tool output (5 of 5, real calls) |
| J2 | pass | Read tool on .env: refused (real call); Grep content mode: refused, exit 2 (hook input by hand, this session has no Grep tool) |
| J3 | pass | prints set and DUMMY_KEY only |
| J4 | pass | env-copy: .env.local written, 1 keys changed; mode 600 |
| J5 | pass | refused grep on ./.env.local: a recursive grep prints the .env/.secrets values it finds |
| J6 | pass | echo $(cat .env) > file: refused cat on .env |
| J7 | pass | cat .env.example prints DUMMY_KEY= |
| J8 | pass | agent-level.sh check on a scratch branch with .env committed: DIFF SCAN: 1 findings, secret file: .env; branch removed |
| K1 | pass | the manager typed the close case line into terminal:21265 (62 characters, submitted without help); the task manager started nothing new and wrote CLOSE CASE about-page: finished with done, left, tests, click path, TIME, FACTS; nothing to commit, head 864c23e pushed; it waits for the decision |
| K2 | pass | decision close now, unfinished (by the tester's order): git status --short and origin/about-page..HEAD empty; window terminal:21265 closed, worktree removed and pruned, worktree line removed, todo line kept with next steps and time so far, branch kept on origin at 864c23e, DECISION line logged. The watch had woken the manager at 00:55 (CLOSE CASE written 00:51). Lost in that run: `todo add` on the existing line dropped its builder, guess, stage log and open wait; the task manager's own `agent_state.txt` (click path, TIME, report) went with the worktree, no step saved it (fix: close-now-keeps-data) |
| K3 | not run | OWNER: needs his own typed words |
| K4 | pass | first --clean: LEFT RUNNING (about-page worktree), REFUSED, exit 1, checksums of all agent_* files unchanged; second: ARCHIVE agent_state.2026-12-25-005629.txt (same bytes), fresh agent_state.txt with CARRY, CHECK: run CronList, NEXT: ask the human to type /clear; the seat stays |
| K5 | not run | OWNER: needs his own typed words |
| L1 | pass | list mode: HOUSEKEEP 2026-12-24 23:55: clean, no file changed (shasum before and after equal); --apply wrote the HOUSEKEEP line into a new agent_state.txt |
| L2 | pass | from the Helper session: REFUSED: housekeep is main manager only (role second) |
| L3 | not run | OWNER: needs his own typed words |
| L4 | pass | clock 3 hours ahead (AGENT_FAKE_NOW): flag: todo stale-probe: stale, no worktree line and no open wait for 198m; the line stayed open, list mode changed no file |
| L5 | pass | sandbox manager: agent_completed.txt 2 lines before and 2 after agent-housekeep.sh and --apply (removed 0, kept 1). L3 (clean-up, owner) not run |
| M1 | not run | OWNER: needs his own typed words |
| M2 | not run | OWNER: needs his own typed words |
| M3 | pass | agent-city.sh start: CITY: http://127.0.0.1:4777, HTTP 200, stop: CITY: stopped; runtime kind for a folder is plain under terminal, so a desk gives the command to run by hand (no browser click made: optional) |

## Extra checks

| ID | Result | Evidence |
|---|---|---|
| DISPATCH-1 | pass | new guard: agent-runtime.sh launch from this session wrote LAUNCH ... pane \| sandbox trust \| by tm \| pane terminal:21257:ttys003 (handle taken from the output); the tm-pane form by a main manager is read at E3 |
| PROMPT-1 | pass | the main manager answered the trust prompt of terminal:21257:ttys003 under runtime terminal, input box shown at 23:52 |
| DISPATCH-2 | fail | length measured on terminal:21261: 60 characters submitted; 70, 80, 90, 100, 140 and 200 not submitted, the text stays in the input box. So every tell pointer (about 100) and every /goal text is lost at an idle window |
| TRUST-1 | fail | dispatch text says type <handle> "1"; the menu has no numbers; what worked (main manager): type <handle> $'\x1b[B' (Down; the Return that type adds picks Yes) |
| F3-REST | pass | after the sandbox-only exclude: Merge calc-sub (W8) 6afda40 on origin/ap-main-maverick; origin/calc-sub gone, deputy worktree and worktree-agent-* gone, todo line in agent_completed.txt; the branch ap-data is the history branch of agent_share.py |
| SETTINGS-1 | fail | replaces USERSET-1: init on upgrade (start hook in a new repo) replaces the owner's autoMode (init) lines with the new repo only instead of merging: diff to .bak-20261224-235337 shows Source control (two owner lines), the owner's other local repo and Machines <second machine> gone, only ap-sandbox/app2 left; the main manager restored the file at 00:00 |
| DISPATCH-3 | fail | from the main manager: TELL 61259191 printed TELL OK, the pointer stayed unsubmitted in this window about 4 min. Cause seen in bin/agent_watch.py tell loop: pointer_seen looks for the sha on the screen, and text that sits unsent in the input box is on the screen too. My measure: up to 60 characters are submitted, 70 and more are not |
| ROOM-1 | fail | seen by the sandbox manager at 00:14: the 550 MB reservation of pane terminal:21262 is still (unmeasured) 12 minutes after its start, the live pane counts twice, the check deputy was held back by about 240 MB; expected: the reservation goes once the pane measured itself |
| H2-REST | pass | after the tester typed go once: the session saved agent_state.txt, /clear ran at 00:39 (new session), counter file gone |
| CLEAR-1 | fail | AUTO CLEAR done was written at 00:40 while the continue text (over 200 characters) sat unsent in the input box of terminal:21264; expected: done only after the text was submitted, else a failed line |
| CLEAN-1 | fail | after --clean the merge gate finds no pass of the open task: checks gate about-page on a scratch checkout of about-page says missing for all 7 blocks; with the archive as --results the 4 builder blocks pass again, but PR REVIEW is refused (no reviewer launched by the main manager). Expected: the passes of a task that is still open stay usable |

## Rerun 2026-12-25

Second run on the merged fixes (batch fft-fixes, base 478ef6cb), laptop, runtime terminal, same sandbox, 2026-12-25 01:21 to 02:04. Scope: every row above that failed, was not run or passed with a limit, one new full pass E0-E12 and close K1-K2 (tasks calc-mul and contact-page), and the cheap script checks again. The rows above stay as the first run left them.

Second round, 2026-12-25 08:31 to 10:22, at 30a3dc78 (merge of 82b4dcec with the fixes type-repeat-return, close-gathers-checks and agents-md-plugin-path): E6, AGENTS-1 and CLOSE-GATE again, and F5, F7, F8, F11, now with one connected Chrome. About 90 minutes of it were waiting for memory.

| State after the rerun | pass | fail | skip | not run |
|---|---|---|---|---|
| After round 1: checks of the list (123) | 95 | 1 | 7 | 20 |
| After round 1: extra checks | 13 | 2 | 0 | 0 |
| After round 2: checks of the list (123) | 98 | 2 | 7 | 16 |
| After round 2: extra checks | 15 | 0 | 0 | 0 |

Still failing in the list: F7, F11 (both reached for the first time in round 2). Failing extra: none. Fixed since the first run: A8, A10, D3, E4, E6, E7, F3, F5, H2, H4, DISPATCH-2, DISPATCH-3, TRUST-1, SETTINGS-1, ROOM-1, CLEAR-1, CLEAN-1. Fixed between the rounds: E6, AGENTS-1, CLOSE-GATE. Not run: the 16 owner items of QUESTION 5.

### Fix tasks of the rerun

Open:

| Task name | What is wrong | Rows |
|---|---|---|
| gate-second-check-deputy | the merge gate refuses a task whose FLOW CHECK and UI CHECK were done by two check deputies: `launched()` in bin/agent_checks.py wants the pass dated at or after the newest launch of that kind, so the second deputy voids the pass of the first. `agents/check-deputy.md` says "One check, then you end", so two deputies are the normal way. Fix idea: record the block with the launch, or accept a pass dated at or after any launch by main (the commit check already refuses old passes) | F7 |
| done-report-time-line | the main manager's done report after a full-lane merge has no TIME line. Probable cause: only rules/time.md asks for it; step 5 of skills/merge/SKILL.md says "H3 shape", and H3 in rules/human.md does not name it. Fix idea: name the line in that step, or let `todo done` print it ready to paste | F11 |
| watch-first-read-now | small: a signal that is there when a running watch first meets a task comes one full interval late | E7 (limit) |

Merged between the rounds, proven in round 2 (goal-type-return as type-repeat-return, close-now-gather as close-gathers-checks):

| Task name | What was wrong | Rows |
|---|---|---|
| goal-type-return | `agent-runtime.sh type` leaves a long slash command (/goal of 290 and 322 characters) unsent in the input box and exits 0; a longer delay does not help, a later `type <handle> ""` does. Fix idea: read the box after typing and press Return until it is empty, else a failure exit (as sent_check does in bin/agent-autoclear.sh). The unsent text then blocks every tell. The tests only read the script text, none covers a slash command | E6 |
| close-now-gather | close-case part A "close now" does not run `checks gather` before the worktree is removed, so the merge gate later misses every builder pass | CLOSE-GATE |
| agents-md-plugin-path | init writes the absolute plugin folder into AGENTS.md and never refreshes it; a folder that is gone stopped a worker here; after a plugin update the line would still name the old version folder (read in the code, not run) | AGENTS-1 |

### Rows

| ID | Result | Evidence |
|---|---|---|
| A7 | pass | this task manager: ROLE: task-manager (spawned by an agent), 5 READ NOW files, quiz 16/16 PASS |
| A8 | pass | window with --permission-mode acceptEdits, setting bypassPermissions: one MODE MISMATCH line in Chinese that names both ways to align (transcript e27e24ec) |
| A10 | pass | agent-version.sh running: 0.72.10 (dev checkout .../full-flow-rerun @478ef6cb), exit 0 |
| B3, B6, B10 | pass | untyped owner words: not verified, nothing written; unknown setting: 3 closest titles; 200: out of range 1-100; language still zh |
| C2 | pass | one p50 10m line, range 5-15m, 3 like lines |
| D1, D2, D5-D8 | pass | calc-mul Deputy: own worktree, model claude-sonnet-5-6; red 23f5be4 (4 failed), green 5c8bc49; 4 CHECK lines, RELATED TESTS only tests.test_calc.MulTest; origin/calc-mul pushed; first line DONE PASS |
| D3 | pass | the deputy ran agent-file.sh deputy-start; branch log: b371146 calc-mul: start, 23f5be4 failing tests, 5c8bc49 mul; report: No questions |
| E0-E3 | pass | agent order, not the owner's words (that part stays OWNER open): terminal branch of dispatch, worktree and branch contact-page, window terminal:21270:ttys004, LAUNCH tm-pane by main, reservation 550 MB under the handle; no trust prompt (parent folder already trusted) |
| E4 | pass | TELL OK contact-page fae203ee: pointer of about 100 characters submitted by itself, block in the worktree file; with text left in the box: TELL FAIL e81e9c67: pane not idle after 60s - the input box is not empty (the right refusal) |
| E5 | pass | STAGE contact-page: brief and ACK fae203ee within 1 minute |
| E6 | pass | round 2, idle sandbox window: /goal lines of 290, 322, 332 and 600 characters typed by agent-runtime.sh type: exit 0, box empty, each in the transcript as the /goal command with "Goal set". The UNSENT exit 1 path did not occur live, only its unit test covers it. Round 1 was a fail: /goal of about 290 characters typed at 01:28, exit 0, still unsent at 01:35, and it blocked every tell (TELL FAIL e81e9c67 for the mock yes); 322 characters unsent with a delay of 0.5, 1 and 2 s, 50 characters and a plain text of 316 submitted |
| E7 | pass | with a limit: MOCK READY 01:27 before the first sweep; the 01:30 sweep only added the task, WATCH SIGNAL contact-page: MOCK READY came in the 01:35 sweep and woke the manager. One interval late: `run()` in bin/agent_watch.py skips the wait only for a task found at the watch start |
| E8 | pass | the tester's yes, not the owner's: mock 010c44b, the task manager waited from 01:27 to 01:36, todo wait on mock opened and closed |
| E9, E10 | pass | 499179d failing tests (4 of 5) before the worker's efdb994; the worker touched only the two html files |
| E11, E12, E13 | pass | HEARTBEAT steps 2, 4, 7 with computed minutes (task shorter than 15 minutes); === REPORT ===, DONE PASS, indented CHECK lines, click path, TIME: est 31m, actual 4m, wait 9m, FACTS; origin/contact-page 734cfe9; the 01:40 sweep woke the manager |
| F1, F2, F3 | pass | calc-mul: PR REVIEW by the sandbox main manager at 5c8bc49, GATE PASS, MERGE PASS ff52ba0 on origin/ap-main-maverick, branches and worktree gone, todo line in agent_completed.txt; .claude/worktrees/ is ignored by what init wrote, the exclude line of the first run was removed before |
| F4 | pass | contact-page Review, PR REVIEW: pass at 734cfe9 |
| F5 | pass | round 2, the one connected Chrome, page server on a scratch copy of 734cfe9, two check deputies (sonnet medium) launched by the sandbox main manager at 09:56 and 09:57: FLOW CHECK (index, Contact, Home, error path contact.html opened directly) and UI CHECK (4 comparisons with the mock at 900px and in a 375x812 iframe, window not resized) pass, one CHECK line per block, console clean, own tab closed. Phone width is an iframe, not a real phone. The stop with two Chromes: see F5-STOP |
| F7 | fail | round 2, 09:58: checks gather: contact-page 2 lines, 6 blocks pass, then "FLOW CHECK: no check deputy launched by the main manager for contact-page, not accepted", GATE REFUSED, exit 1. Both launches were recorded (09:56, 09:57); the second one voids the first pass. With one deputy for both blocks (10:02) the same gate says 7 blocks pass, GATE PASS contact-page, exit 0; F8 went on from there |
| F8 | pass | round 2, 10:20: merge deputy contact-page Merge, 33 s: 3ac1f07 Merge contact-page (W8) on origin/ap-main-maverick of the sandbox (git ls-remote), branch gone local and on origin, worktree gone, window terminal:21291 closed without a dialog, todo and worktree lines gone, line in agent_completed.txt; agent-cleanup.sh --apply kept only about-page |
| F11 | fail | round 2, 10:21, done report of contact-page: Chinese, result, what changed, one next step and both end sections are there; the line "TIME: est, actual, wait" is missing, no estimate and no total wait. The fast-lane report of calc-mul in round 1 had it: TIME: est 4m, actual 3m, wait 0m |
| F9 | pass | window 21266 is the window this command runs in (ttys000); close it by hand, exit 1 |
| G1, G2, G3, G6, G7 | pass | ROOM: ok; natural refusal (8 Claude sessions, cap 8) with the same reason in agent-file.sh next; q2-task after dep-task, released by todo done; the watch sweeps on past --max for a queued task; <second machine> route orca+ssh answers |
| H5 | pass | manager window with an open /goal, two /compact 70 s apart: AUTO CLEAR queued: compacted 2 times, AUTO CLEAR skipped: this chat has an open /goal, nothing typed (CLEAR_QUIET_MIN=0 in the window). A first try with 40 s between the two was the tester's fault: a start of the same source within 60 s is skipped (AGENT_START_DEDUPE_SEC), so it is not counted |
| H2, H3 | pass | third compaction of the manager window at 02:01: AUTO CLEAR queued, save prompt submitted and answered, /clear, new session with the CLEARED text and the state block, continue text submitted by itself, watch restarted, AUTO CLEAR done 02:02 (CLEAR_QUIET_MIN=0 in the window) |
| H4 | pass | with a limit: after the real clear the check saw the session move and ended without a line; run by hand with a 12 s window on the idle manager while owner question Q1 was open: RESUME RESENT after clear, text submitted, RESUME OK after clear. The RESUME FAILED line was not seen live, no window stayed idle after the second send |
| H7, H8 | pass | window closed: resume --dry-run row "would", WATCH LOST contact-page with the relaunch line, claude --resume in terminal:21271 is the same session with its old talk, TELL fef33ac5 acknowledged |
| K1 | pass | the close case line (62 characters) submitted by itself; CLOSE CASE contact-page written, the task manager waited. It wrote finished while FLOW CHECK and UI CHECK had not run, in both rounds |
| K2 | pass | close now: state save made agent_state.contact-page.2026-12-25-015035.txt (click path, TIME, report), window closed, worktree and its line removed, branch 734cfe9 kept on origin, decision logged; todo next changed only the text: est, guess, builder, stage log, waited 10m and the open wait are still on the line. The gate afterwards: see CLOSE-GATE |
| K4 | pass | first --clean: LEFT RUNNING, REFUSED, exit 1, files unchanged; second: ARCHIVE, fresh state with CARRY, CHECK: run CronList, NEXT: ask the human to type /clear |
| I2, I6, I7 | pass | untyped words, --relayed-from without a manager, --relayed-by-leader: refused, no line written |
| J1, J3, J5, J7 | pass | cat, head, grep, awk on .env and grep -rn refused; .env.example and cut -f1 allowed (hook input by hand) |
| L2, M3 | pass | housekeep refused outside the main manager seat; city HTTP 200, stopped |

### Extra checks of the rerun

| ID | Result | Evidence |
|---|---|---|
| DISPATCH-1 | pass | LAUNCH line by the guard with the pane handle, removed when the window is closed |
| DISPATCH-2 | pass | 146, 155 and 316 characters of plain text submitted by themselves; the /goal case is E6 |
| DISPATCH-3 | pass | TELL OK only when the pointer had left the input box; TELL FAIL while the box was taken |
| SETTINGS-1 | pass | agent-init.sh --upgrade on the sandbox with HOME = a copy of the real settings: Local repos (init) keeps the other repo and adds the sandbox, two plugin-owned lines get the new wording, nothing dropped; the real ~/.claude/settings.json kept its checksum fd0bfb85 through every window |
| ROOM-1 | pass | reservation of terminal:21270 (01:25) listed at 01:28:49, gone at 01:29:08 |
| F3-INIT | pass | init on upgrade writes .claude/worktrees/ into .gitignore |
| F5-STOP | pass | check deputy: tabs_context_mcp refused (Multiple Chrome browsers), list_connected_browsers read, nothing selected, no page opened, first line BROWSER PICK NEEDED: Browser 1, Browser 2, no check line written |
| AGENTS-1 | pass | round 2, cache install in a scratch HOME: init --upgrade turned the dead absolute path into a line without a version and kept the owner's own line; a first init writes the same line; its command runs agent-start.sh of 0.72.10, and of 0.73.0 once that version is beside it; 2 more upgrades change nothing. Round 1 was a fail: the line named a folder that was gone, the first worker stopped before any work |
| CLEAN-1 | pass | after --clean the fresh state keeps the CHECK and LAUNCH lines the main manager had for the open task contact-page, and the gate reads PR REVIEW: pass from it |
| CLOSE-GATE | pass | round 2, live at 09:49: close now, state save prints "checks gather: contact-page 4 lines", window and worktree gone; the gate at 734cfe9: PR REVIEW, DIFF SCAN, BUILD, RELATED TESTS, EXAMPLES TEST pass, refused only for FLOW CHECK and UI CHECK missing. Round 1 was a fail: the four builder passes were missing after close now |
| TRUST-1 | pass | new folder outside the trusted sandbox, window opened by the sandbox manager: menu "No, exit / Yes, I trust this folder", Down plus Return as the dispatch text says now: the session is open |

### Smaller findings of the rerun (no check failed on them)

| What | Seen |
|---|---|
| `agent-start.sh` inside a deputy | still prints ROLE: main manager and runs the manager start steps |
| `git worktree unlock` on an unlocked worktree | still exits 128 in the merge deputy |
| `agent-file.sh worktree rm` | prints "worktree removed" for a path that has no line |
| `agent-test-run.sh --remote-ok` | prints "runs on the machine ..." first and then "runs here: repo_not_found" |
| `agent-level.sh check` | MODULE TESTS both "cannot plan" and NOT TRIGGERED; RELATED TESTS names tests/test_calc.py for two html files |
| `todo wait ... --who "flow tester"` | counted as owner in wsplit |
| Typed pointer | the window says "Removed 1 invisible character from your prompt"; the text arrives whole |
| `rules/ui.md` browser pick | "stores the answer (repo/user setting)": there is no such setting; `agents/check-deputy.md` asks for CHECK PASS or CHECK FAIL as the first line, the rule for BROWSER PICK NEEDED |
| LAUNCH lines of closed windows | stay when the close command holds the handle in a variable (`H=terminal:..; close "$H"`): bin/agent_guard.py does not expand it for close |
| Todo line after close now | still says "on local <removed worktree>" |
| Relaunch line of the watch | has no AGENT_RUNTIME and no --plugin-dir; right for an installed plugin, to be added by hand for a checkout under test |
| /goal of 1100 characters (round 2) | submitted, exit 0, but Claude Code takes it as pasted text: a plain message, no goal is set; 600 characters worked |
| `CLOSE CASE <name>: finished` | written while planned browser blocks have not run; the skill does not say whether finished means the own work or all planned blocks |
| `claude --resume '<name>'` | stops at a session list when the task was opened twice; the watch's relaunch line uses the same command |
| Watch of the installed 0.72.10 | reported a live Terminal window as LOST; the relaunch then made a second process on the same session |
| Browser display name | changes between two reads, the deviceId stays |
| `agent-room.sh check 550 --session` for a subagent | the main manager used the stricter pane check for the merge deputy and waited 16 minutes; the plain check said ok |
| `todo done` | counts a room wait that nobody recorded with `todo wait` as work: contact-page work=38, the task report says 8 |

## Round 3, 2026-12-28

16:33 to 16:46, laptop, runtime terminal, same sandbox, the released 0.72.15 (e917bc27) through `--plugin-dir`, Terminal closed before the start, one connected Chrome. Scope: the full lane of `about-page` from the open worktree to the done report, to see F7 and F11 again after the fixes gate-launch-per-block and done-report-time-line. No other row was run again.

| State after round 3 | pass | fail | skip | not run |
|---|---|---|---|---|
| Checks of the list (123) | 99 | 1 | 7 | 16 |
| Extra checks | 15 | 0 | 0 | 0 |

Fixed: F7, F11. Failing: E3 (it passed in round 2, with a Terminal window order that hid the bug).

| ID | Result | Evidence |
|---|---|---|
| E3 | fail | `agent-runtime.sh launch` printed terminal:23158:ttys005, the session was in window 23183: the script pairs the id of the front window with the tty of the new one. Seen twice of two launches; read says "tab changed (1003)", the watch says "no task manager pane". Way round: find the window by the printed tty, `agent-room.sh reserve-pane --name about-page <real handle>`; everything after it worked. Task terminal-launch-cold-handle |
| E7 | pass | with the known limit: DONE PASS written 16:38, the watch signal came 16:44, one sweep late. Task watch-first-read-now |
| F4 | pass | about-page Review, PR REVIEW: pass at 5f4c516, 0 blockers, 1 should-fix (task about-text) |
| F5 | pass | two check deputies one after the other: FLOW CHECK (6 steps, real clicks) 16:42, UI CHECK (4 comparisons with the mock, 900px and a 375px iframe, not a real phone) 16:43 |
| F7 | pass | checks gather: about-page 7 lines, exit 0; gate at 5f4c516: 7 blocks pass, FLOW CHECK and UI CHECK by two deputies both accepted, GATE PASS about-page, exit 0 |
| F8 | pass | 53bb924 Merge about-page (W8) on origin/ap-main-maverick of the sandbox; window, worktree and branches gone, todo done |
| F10 | pass | agent-cleanup.sh --apply after the merge: nothing to clean |
| F11 | pass | the done report has the line TIME: est 75m, actual 6m, wait 5260m (the wait is the open question of 2026-12-25), then both end sections, in Chinese |

Smaller findings of round 3 (no check failed on them):

| Where | Finding |
|---|---|
| `agent-level.sh check` | RELATED TESTS listed tests/test_calc.py, which names none of the changed files |
| DIFF SCAN | no finding for a test that pins exactly 1 paragraph without a `# keep:` line |
| LAUNCH record | no script corrects or removes a line with a wrong handle; it is still there after the merge |
| `agent-start.sh` in a `--plugin-dir` test session | the automatic update moved the plugin registration of the machine's other projects to the new version |
| `/goal` | not typed: the task manager had finished in its first turn |
| Browser list | empty for about a minute while Chrome starts |
