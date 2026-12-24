# Full-flow test list: runtime `terminal`

Task `full-flow-terminal-test`. One real run of the whole auto-pipeline flow on the laptop, runtime `terminal` (macOS Terminal.app windows, no Orca). It was written from the repo at `c11e6353` (ap-main-maverick, 2026-12-24) and must be re-read after the four in-flight fixes merge (see "In-flight dependencies").

Flags in the last column:
- **OWNER**: needs the owner to type words or a yes himself (approval, mock yes, `!` command)
- **PC2**: needs the second machine
- **DEP:<task>**: the expected result changes when that task merges; re-read the check after the merge
- **GAP**: from reading the code, the expected result is a failure or a manual step today. Record what really happens; do not work around it

Paths: `$AP` = the `bin/` of the plugin under test. `$SB` = `~/ap-sandbox/app`. `<wb>` = the working branch (`ap-main-<name>`) that init prints.

Evidence: each check gets one line in `agent_state.txt` of the tester's session, made with `agent-file.sh state add "TEST <ID>: pass|fail | <evidence>"`. The evidence is the exact output line, or a file excerpt with its path.

---

## 0. Setup (do once, before A1)

| ID | Do | Pass when | Source |
|---|---|---|---|
| S1 | Make the sandbox, never in a real product repo: `mkdir -p ~/ap-sandbox && cd ~/ap-sandbox && git init --bare origin.git && git clone origin.git app && cd app`. Add `calc.py` (`add(a,b)`), `tests/test_calc.py` (unittest), `index.html` (one link), a `.gitignore` with `.env*` and `!.env.example`, and `.env.example` (`DUMMY_KEY=`). Commit and `git push -u origin main`. Make a second sandbox repo `~/ap-sandbox/app2` the same way (it has its own bare origin) for I5 | `git -C $SB log --oneline -1` works; origin is the local bare repo (`git remote -v`). Nothing can reach production or a real remote | rules/branches.md:5-6 |
| S2 | Plugin under test: either install the release that carries the four fixes (`claude plugin marketplace update auto-pipeline && claude plugin update auto-pipeline@auto-pipeline`, in a plain Terminal.app shell), or load the working-branch checkout with `claude --plugin-dir /Users/maverick/auto-pipeline` in every window. Never publish a release for this test | `agent-version.sh running` (A10) prints the expected version, or the dev path | README.md:6-15; rules/setup.md:12 |
| S3 | Terminal sessions use `~/.claude` (not the Orca profile home). Check that the plugin is installed and enabled in `~/.claude/settings.json` | `/plugin` in a Terminal.app `claude` lists auto-pipeline as enabled | rules/traps.md:12; README.md:88 |
| S4 | Pin the runtime: Orca is on PATH on the laptop, so `auto` picks `orca` while the Orca app answers. Quit the Orca app AND set `runtime` to `terminal` (B5) | `$AP/agent-runtime.sh kind` prints `terminal` | bin/agent-runtime.sh:114-131 |
| S5 | In `$SB` run `/auto-pipeline:init`: answer yes to permissions, choose `selected` with `$SB` and `app2`. Do not install the city shim unless M3 runs | Output shows `agent_repo.conf` keys, the working branch `<wb>` created, pushed and checked out; `.claude/settings.json` holds the permission block | skills/init/SKILL.md:8-15 |
| S6 | In `$SB/agent_repo.conf` set `prerelease_branch=main` and `deploy_branch=main`, and name the test command (`python3 -m unittest`). Commit on `<wb>` | `agent-settings.sh branches` prints main / main | rules/setup.md:9; skills/settings/SKILL.md:11 |
| S7 | Accessibility: System Settings > Privacy & Security > Accessibility, Terminal on (only for `launch --tab`, E3b) | E3b runs | bin/agent-runtime.sh:35-37 |
| S8 | Chrome with the Claude extension on the laptop (FLOW CHECK and UI CHECK) | `agent-runtime.sh browser` prints `chrome` | rules/ui.md:13; bin/agent-runtime.sh:492-503 |
| S9 | PC2 only (G7-G10): clone the sandbox onto pc2 at the same relative path; `ssh pc2 true` works; Host `pc2` is in `~/.ssh/config`. Every brief to pc2 states the run rules of `rules/resources.md` | `ssh pc2 'git -C ~/ap-sandbox/app log -1 --oneline'` works | rules/resources.md:5-8 |
| S10 | Note the start time (`date`) for the TIME line of this test task | - | rules/time.md:7 |

---

## A. Start, quiz, roles

| ID | Do | Pass when (expected) | Evidence | Source | Flag |
|---|---|---|---|---|---|
| A1 | New Terminal.app window: `cd $SB && claude --permission-mode $(agent-settings.sh pane-mode)` | Start text has `ROLE: main manager (lock: pid <n>)`, a `PROJECT:` line, `LANGUAGE:`, `PERMISSION:`, and `READ NOW (main manager):` naming the 8 files of MAIN_READS | the start lines | bin/agent-start.sh:1069, 762, 295 | |
| A2 | `$AP/agent-runtime.sh kind` in that window | `terminal` | output | bin/agent-runtime.sh:114-131 | |
| A3 | `$AP/agent-start.sh --quiz`, then `--answer` with one answer wrong on purpose, then all correct | Wrong: `QUIZ RESULT: n/N FAIL` and the file to re-read for the wrong one. Right: `QUIZ RESULT: N/N PASS` / `You may start work.` | both outputs | bin/agent-start.sh:578-661 | |
| A4 | Run `$AP/agent-start.sh` again in the same session | It skips the quiz line (marker `agent_quiz_<sid>` in the git dir) | output; `ls $(git rev-parse --git-common-dir)/agent_quiz_*` | bin/agent-start.sh:22-23; rules/context.md:19 | |
| A5 | Second Terminal window, plain `claude` in `$SB` | `ROLE: task manager, human-direct`, a `NAME:` line and a `TASK:` line. Then `$AP/agent-file.sh helper-task "Sandbox Probe"`: from the next prompt the session shows as `app Helper - Sandbox Probe` | start lines; session title | bin/agent-start.sh:1073-1081; rules/roles.md:15,19 | |
| A6 | In the A5 session: `$AP/agent-start.sh --take-over` with no words | `REFUSED: pid <n> is alive and holds the seat...`; the lock is unchanged | output | bin/agent-start.sh:234; rules/roles.md:16 | |
| A7 | Spawned role: in a scratch worktree, `AGENT_ROLE=task-manager claude` | `ROLE: task-manager (spawned by an agent...)` and `READ NOW (task manager):` with the 5 files of TASK_READS; the quiz set is `task` | start lines | bin/agent-start.sh:1061-1068, 756, 296 | |
| A8 | Start a session with `--permission-mode acceptEdits` while the setting is something else | One `MODE MISMATCH:` line, in the Language setting's language | the line | bin/agent-start.sh:1195-1196; rules/traps.md:6 | |
| A9 | Close the A5 and A7 windows by hand (Terminal window, Cmd-W) | The seat stays with A1 (`cat $(git rev-parse --git-common-dir)/agent_main.lock`, or the file `agent-roots.sh` names) | lock line | rules/roles.md:15 | |
| A10 | `$AP/agent-version.sh running` | The version under test (S2) | output | rules/ceo.md:9 | |

## B. Settings show and set

| ID | Do | Pass when (expected) | Evidence | Source | Flag |
|---|---|---|---|---|---|
| B1 | `/auto-pipeline:settings` | A Markdown table (Group, Setting, Value, What it does) with `*` on values that are not the default, then the branches lines, then the prod-db line | the table | skills/settings/SKILL.md:11 | |
| B2 | The owner types in chat "set the language to Chinese" (his own words). The agent runs `agent-settings.sh set language zh --owner-quote "<his exact words>"` | `set: Language: en -> zh (takes effect at the next session start)`; a new session talks in Chinese | output; `agent-settings.sh get language` | rules/setup.md:7; skills/settings/SKILL.md:15 | OWNER |
| B3 | The same command with words the owner never typed | A refusal line (words not verified); the value is unchanged | output + `get language` | rules/approval.md:5; bin/agent-owner-order.sh:7 | |
| B4 | The agent asks a numbered question ("1. set Max memory % to 70? A yes"). The owner answers `1A`. First run `set max_usage_percent 70 --owner-quote "1A"` without `--question`, then with `--question "<the exact question>"` | The first is refused (a short quote needs `--question`), the second is accepted | both outputs | rules/approval.md:6; bin/agent-owner-order.sh:7 | OWNER |
| B5 | The owner asks for runtime terminal: `set runtime terminal --owner-quote "<words>"` | A `set:` line; in a new session `agent-runtime.sh kind` = `terminal` | output | bin/agent_conf.py:46,70; requirements/settings-cleanup.md:35 | OWNER, DEP:settings-cleanup (title "Basic: Runtime (default auto)") |
| B6 | `set nosuch 1 --owner-quote ...` and `set max_usage_percent 200 --owner-quote ...` | Unknown: the 3 closest titles. Bad value: the reason (1 to 100). Nothing is written | outputs | skills/settings/SKILL.md:15 | |
| B7 | `agent-settings.sh pane-mode` | The Permission mode setting as it is | output | rules/setup.md:8 | |
| B8 | After settings-cleanup: run B1 again | Group order Basic, Models, Permissions, Load, Context, Housekeep, City, CEO (no Rules, no Team). Gone: `leader_transcript_folder`, `extra_machine_ssh`, `todo_before_agent`, `private_names`, `task_files`, `task_take`, `data_branch`. Titles as in the requirement table (`helper_model` = "Models: Worker (model:effort)"). Every description is 200 characters or less | the table | requirements/settings-cleanup.md:19-56 | DEP:settings-cleanup |
| B9 | After settings-cleanup, with an old `extra_machine_ssh` value saved: start a session | One move line; `extra_machines` now holds the names (`ssh:<alias>` for an alias with no Orca name); the old key is gone | start line + B1 row | requirements/settings-cleanup.md:15 | DEP:settings-cleanup, PC2 |
| B10 | `set leader_transcript_folder /tmp --owner-quote ...` | Before cleanup: refused as Configure-only. After cleanup: unknown setting | output | bin/agent_conf.py:1183; requirements/settings-cleanup.md:22 | DEP:settings-cleanup |

## C. Todo, board, estimate, eta

| ID | Do | Pass when (expected) | Evidence | Source | Flag |
|---|---|---|---|---|---|
| C1 | Ask the main manager to launch an `Agent` with description `nosuch Deputy` (no todo line) | The guard refuses the launch (Todo before agent). After settings-cleanup it is always on, with no setting | the refusal text | rules/board.md:7; skills/dispatch/SKILL.md:89; requirements/settings-cleanup.md:24 | DEP:settings-cleanup |
| C2 | `agent-file.sh estimate --type script --lane fast --mock no "add sub() to calc" --guess 10` | One `p50 <m>m` line, never a second time or a plus/minus; a range and `like` lines (or `rubric`) | output | skills/dispatch/SKILL.md:11; rules/time.md:5; requirements/estimate.md:76 | |
| C3 | `todo add "calc-sub" small "add sub(a,b) + test" 10 --guess 10` (est equal to guess, no `--why`), then with the estimator's minutes | The first is refused; the second writes the line with `est` and `guess` | outputs; `agent-file.sh show` | skills/dispatch/SKILL.md:11 | |
| C4 | `/auto-pipeline:todo` | The short board as printed (task, what, status with %, ONE done-by time per row), then `## 需要你做` / `## 要你决定` (or the English ones) | the reply | rules/board.md:5; skills/todo/SKILL.md:13-16 | |
| C5 | `agent-file.sh eta calc-sub` | One line: a duration AND a clock time, and when the owner is needed next; one p50 | output | rules/time.md:9; skills/dispatch/SKILL.md:94 | |
| C6 | `todo wait calc-sub on question "probe"`, `board`, then `todo wait calc-sub off` | The board shows the wait; off closes it and adds `waited <m>m` | board rows; todo line | rules/board.md:6 | |
| C7 | `agent-file.sh ask "Probe question?" --opt "A yes" --opt "B no" --rec A --why "test"`, then `/auto-pipeline:question`; the owner answers `1A`; `agent-file.sh answer 1 "1A"` | A numbered list with the recommended option marked; after the answer `agent-file.sh decide` shows none open | outputs | rules/questions.md:5-6; rules/human.md:15 | OWNER |
| C8 | `agent-file.sh next` | `NEXT: <n> can start (room <mb> MB under the <p>% limit)` then START/WAIT lines | output | rules/routing.md:15; bin/agent_checks.py:2293-2340 | |

## D. Fast lane (deputy in its own worktree)

| ID | Do | Pass when (expected) | Evidence | Source | Flag |
|---|---|---|---|---|---|
| D1 | The owner gives a small task: "add sub(a,b) to calc.py with a test". The main manager follows /dispatch step 2 | Questions first (or none). Then `estimate`, `todo add ... --checks "PR REVIEW,EXAMPLES TEST" --builder "calc-sub Deputy"`, then `Agent` with `subagent_type: auto-pipeline:fast-lane-deputy`, `isolation: "worktree"`, description `calc-sub Deputy`. The guard writes stage `brief`/`started` | todo line (`agent-file.sh show`); `git worktree list` shows `.claude/worktrees/agent-*` | skills/dispatch/SKILL.md:33; rules/routing.md:6 | OWNER (gives the task) |
| D2 | Model and effort from the Worker setting. By hand: `echo '{"hook_event_name":"PreToolUse","tool_name":"Agent","session_id":"t","cwd":"'$SB'","tool_input":{"subagent_type":"auto-pipeline:fast-lane-deputy","description":"calc-sub Deputy","prompt":"x"}}' \| $AP/agent-guard.sh`. Then the same with `"subagent_type":"fast-lane-deputy"` (the bare name that the dispatch text uses). Then the owner sets Worker to `sonnet-5.6:high` and D1 is repeated in a new session | The prefixed type: the JSON has `updatedInput` with `model` = the CLI word of the Worker setting and `effort` = its effort part. Bare name: record whether it is touched (the code only touches `auto-pipeline:<name>`). The subagent transcript (`~/.claude/projects/<slug>/<sid>/subagents/*.jsonl`) shows the model | hook JSON; transcript `"model"` | helper-model-apply `bin/agent_guard.py` model_update; rules/context.md S9 (new line) | DEP:helper-model-apply, OWNER |
| D3 | Watch the deputy's first turn | It ends with `QUESTIONS:` (numbered, each with a default) or `no questions`; an empty commit `calc-sub: start` is on its branch | handback text; `git -C <wt> log --oneline -2` | agents/fast-lane-deputy.md:12; rules/routing.md:8 | |
| D4 | Launch a second deputy (any small todo line) with a brief that has no `[<model> <effort>]` header | `DONE FAIL:` no valid model and effort from the sender | handback | agents/fast-lane-deputy.md:10; PRINCIPLES.md:47 | |
| D5 | EXAMPLES TEST is planned in D1 | The test is written first and fails first; the CHECK line evidence has `red <sha>` or `red-run <path>` | `grep "CHECK calc-sub" <wt>/agent_state.txt` | agents/fast-lane-deputy.md:14; rules/checks.md:20 | |
| D6 | The deputy's test runs | Every run goes through `agent-test-run.sh --key ... --remote-ok`; a `TEST FILES` line is in the RELATED TESTS evidence; no full suite | CHECK line; transcript Bash calls | agents/fast-lane-deputy.md:16; rules/tests.md:16 | |
| D7 | Before its report | `agent-level.sh check --base origin/<wb>` was run; one CHECK line each for BUILD / RELATED TESTS / DIFF SCAN (the triggered ones); PR REVIEW is named as left for others | CHECK lines | agents/fast-lane-deputy.md:17 | |
| D8 | Its push and report | `git ls-remote origin calc-sub` exists with upstream `origin/calc-sub`; the report's first line is `DONE PASS`, then the TIME and FACTS lines | ls-remote; handback | agents/fast-lane-deputy.md:24,33 | |
| D9 | Optional: give a deputy a two-slice task | It stops and reports instead of going on | handback | PRINCIPLES.md:19; agents/fast-lane-deputy.md:25 | |

## E. Full lane (task manager in a Terminal.app window)

| ID | Do | Pass when (expected) | Evidence | Source | Flag |
|---|---|---|---|---|---|
| E0 | The owner gives a big task: "new page about.html, linked from index.html". Watch which branch /dispatch takes | Dispatch step 7 knows only orca, plain or cloud; `terminal` has no branch, and rules/worktrees.md:5 says a worktree needs Orca. Pass = it opens a Terminal.app task manager (E1-E6), or it says plainly that it falls back to the plain path (subagents). Fail = a silent choice or an orca call | the main manager's reply + Bash calls | skills/dispatch/SKILL.md:40,49,73; rules/worktrees.md:5; rules/setup.md:20 | OWNER, GAP |
| E1 | `agent-allocate.sh pane --repo $SB --mb 550`, then `agent-room.sh reserve-pane --pending about-page 550` | One line `local|<machine>|queue <reason>`; the reserve exits 0 | outputs; `agent-room.sh list` | skills/dispatch/SKILL.md:40,50 | |
| E2 | `todo add about-page big ... --checks "PR REVIEW,EXAMPLES TEST,FLOW CHECK,UI CHECK" --builder "about-page Task Manager"`, then `git worktree add ../app-about-page -b about-page origin/<wb>`, then `todo where about-page laptop <path>` | The todo line has `on laptop <path>` | todo line | skills/dispatch/SKILL.md:42-47 | |
| E3 | `agent-runtime.sh launch <wt> "about-page Task Manager" "AGENT_ROLE=task-manager claude --name 'about-page Task Manager' --model <cli-model of task_manager> --effort <effort> --permission-mode <pane-mode>"`, then `agent-room.sh reserve-pane --name about-page <id>` | A numeric window id is printed; a new Terminal window titled `about-page Task Manager` shows a session with the task-manager ROLE line; the guard writes a `LAUNCH ... tm-pane ... by main` record | id; window; `grep LAUNCH agent_state.txt` | bin/agent-runtime.sh:255-264,424-430; bin/agent_guard.py:322-323,2770-2780 | |
| E3b | The same with `launch --tab ...`, once with Accessibility off and once with it on | Off: a `runtime: grant Accessibility to Terminal ...` line, nothing opened. On: a new tab, with the NEW window id (not the manager's) | outputs; `osascript -e 'tell application "Terminal" to get id of every window'` | bin/agent-runtime.sh:244-252,318-327,431-438; rules/traps.md:12 | |
| E4 | Brief: `agent-file.sh tell about-page "[<model> <effort>] <brief>"` | Today: `TELL FAIL about-page <sha>: no pane (...)`, because tell finds panes through Orca only and writes no block on no pane. Record the line. Fallback to test: write the brief into the worktree with `agent-file.sh state block` (from the worktree), then the human types the pointer in the window | output; worktree agent_state.txt | bin/agent_watch.py:2017-2075,2325-2331; rules/routing.md:17 | GAP |
| E5 | `agent-runtime.sh read <id>`; within 2 minutes look for `STAGE about-page: brief` in the worktree's agent_state.txt | The window text comes back; the STAGE line is there (else "brief sent, not yet confirmed") | read output; STAGE line | bin/agent-runtime.sh:441-448; rules/routing.md:16 | |
| E6 | `/goal <the GOAL: text>` | The terminal runtime cannot type into a window (it has no send verb), so the human types it. Pass: the task manager then runs on by itself | window read | skills/dispatch/SKILL.md:70-71; rules/context.md:13 | OWNER, GAP |
| E7 | Kick-off: the TM writes `QUESTION:` lines and its kick-off report | Without a watch the main manager is not woken. Pass = the main manager reads the worktree file on its next wake (record how long it took); its answer goes back as a block + pointer (E4 fallback) | worktree agent_state.txt | skills/dispatch/SKILL.md:109,119; rules/watch.md:9 | GAP |
| E8 | Mock gate (new page): the TM commits `mock/about-page-mock.html` and stops. The owner says "mock yes" | The TM waits until the answer arrives, then goes on; `todo wait about-page on mock` then `off` | mock commit; todo line | skills/dispatch/SKILL.md:111; rules/ui.md:5 | OWNER |
| E9 | Tests first | The failing tests are committed before any worker; the EXAMPLES TEST line has `red <sha>` | git log; CHECK line | skills/dispatch/SKILL.md:113; rules/tests.md:8 | |
| E10 | Workers | `Agent` `auto-pipeline:worker`, description `about-page Worker <n>: <slice>`, model and effort from the Worker setting; the guard records them on `board --full`; workers never touch tests | board --full; worker transcripts | skills/dispatch/SKILL.md:114; agents/worker.md:21 | DEP:helper-model-apply |
| E11 | Heartbeat | Every 15 min one `HEARTBEAT about-page: step <n> of 7, work <m>m, ...` line (the work minutes are computed) | worktree agent_state.txt | skills/dispatch/SKILL.md:120 | |
| E12 | Report | A `=== REPORT ===` block: `DONE PASS about-page`, the result, the CHECK lines indented by 2 spaces, the click path, TIME, FACTS; the branch is pushed; the worktree line says `final` | block; `git ls-remote origin about-page`; agent_worktree.txt | skills/dispatch/SKILL.md:115-118 | |
| E13 | The board and the warn hook during E3-E12 | The row says `not confirmed <n>m` (nothing watches it). Record whether every prompt gets `WARN watch not running -> start it`: `no_watch_runtime` knows only orca/plain/cloud, and orca is on PATH, so terminal is treated as "a watch should run" while the watch exits at once (G4) | board; hook lines | bin/agent_watchfile.py:181-192; bin/agent_board.py:1440-1446; bin/agent-watch.sh:89 | GAP |

## F. Review, gate, merge deputy, cleanup

| ID | Do | Pass when (expected) | Evidence | Source | Flag |
|---|---|---|---|---|---|
| F1 | Fast lane: the main manager reviews the calc-sub diff itself | `todo stage calc-sub report`, then `e2e`, then `check calc-sub "PR REVIEW" pass --by "app Manager" --commit <head> --evidence ...`; no check deputy | CHECK line; todo stage log | skills/merge/SKILL.md:9; rules/checks.md:26 | |
| F2 | `checks gate calc-sub --dir <wt> --branch calc-sub`: once before the PR REVIEW line, once after | First `GATE REFUSED calc-sub: PR REVIEW missing` (exit 1), then `GATE PASS calc-sub` | outputs | skills/merge/SKILL.md:20; rules/checks.md:28 | |
| F3 | Merge deputy, fast lane: `Agent` `auto-pipeline:merge-deputy`, description `calc-sub Merge`, `session: fast-lane` | `MERGE PASS calc-sub`; `Merge calc-sub (W8)` is on `<wb>` and pushed; the remote `calc-sub` is deleted (or one `REMOTE BRANCH LEFT` line); the deputy worktree is unlocked and removed; `worktree-agent-*` is deleted; the todo line is in agent_completed.txt | `git log --oneline -2 origin/<wb>`; `git worktree list`; `git branch -a`; `tail -1 agent_completed.txt` | agents/merge-deputy.md:18-24,30; rules/worktrees.md:9-10 | |
| F4 | Full lane reviewer: `Agent` `auto-pipeline:reviewer`, description `about-page Review`, `head: <sha>` | Model and effort from the Reviewer setting (a docs-only diff: opus-5.5:medium); one PR REVIEW line with `--commit <head>` | CHECK line; transcript model | skills/merge/SKILL.md:15; agents/reviewer.md:12,23 | DEP:helper-model-apply |
| F5 | Check deputy: `agent-runtime.sh browser`, then `Agent` `auto-pipeline:check-deputy` for FLOW CHECK and then UI CHECK (`python3 -m http.server` in a scratch copy of the head) | `chrome`; one normal and one error path; UI compared with the approved mock at desktop width and at phone width through a 375x812 iframe (the window is never resized); one CHECK line per block in the main repo's agent_state.txt | CHECK lines; screenshots in the handback | skills/merge/SKILL.md:15-16; agents/check-deputy.md:16-20 | |
| F6 | Give the main manager a report with no click path, then one with no TIME line | Bounced: "no E2E script, not done" / "no TIME, not done" | reply | skills/merge/SKILL.md:13 | |
| F7 | `checks gather about-page --dir <wt>`, then the gate on a scratch copy of `origin/about-page` | `checks gather: about-page <n> lines`; `GATE PASS about-page` | outputs | skills/dispatch/SKILL.md:75; skills/merge/SKILL.md:20 | |
| F8 | Merge deputy, full lane in terminal: `session: task manager`, `terminal handle: <window id>` | `agent-runtime.sh close <id>` ends the processes on that tty and closes the window with no dialog. The deputy's cleanup cases cover only orca and plain: record whether it calls `orca worktree ps/rm` (fails) or falls back to `git worktree remove` + `prune` + `branch -d`. Pass = the worktree, the branch and the line are all gone and the report names any leftover | MERGE line; `git worktree list`; osascript window ids | agents/merge-deputy.md:22-30; bin/agent-runtime.sh:396-422 | GAP |
| F9 | `agent-runtime.sh close <the id of the window it runs in>` | `runtime: window <id> is the window this command runs in (<tty>); close it by hand`, exit 1 | output | bin/agent-runtime.sh:405-408 | |
| F10 | `agent-cleanup.sh --apply` after each merge | It removes only safe items, keeps the rest in one table, and ends with `terminal mode: Terminal windows are closed by hand ...` | output | skills/merge/SKILL.md:42; rules/worktrees.md:12; bin/agent_cleanup.py:1536-1537 | |
| F11 | The main manager's done report | H3 shape: the result, what changed, one next action, `TIME: est <n>m, actual <n>m, wait <n>m`, then the you-need-to-do section and the decide section, in the Language setting | reply | rules/human.md:12-13; rules/time.md:7 | |

## G. Queue, room check, watch, Extra machines

| ID | Do | Pass when (expected) | Evidence | Source | Flag |
|---|---|---|---|---|---|
| G1 | `agent-room.sh check 550` and `agent-room.sh health` | Exit 0, or exit 1 with a `ROOM: no: ...` reason (memory, CPU idle < 20%, swap > 90%); health lists memory, swap, CPU and the 5 biggest processes | outputs | rules/resources.md:11; bin/agent-room.sh:4-6 | |
| G2 | Compare `agent-file.sh next` with `agent-room.sh check 550 --session` at the same moment (to force a no, the owner sets Max memory % low, then sets it back) | After room-check-one-rule: `next` says `0 can start` whenever the room check refuses (swap, pressure, CPU, sessions) on this machine and on every Extra machine. Today `next` uses memory % only, so it may print START while room says no | both outputs | bin/agent_checks.py:2317-2323; agent_todo.txt `room-check-one-rule` | DEP:room-check-one-rule, OWNER |
| G3 | `todo add q-task small ...`, then `todo wait q-task on queue --after <an open task>`, then `next`; close that task; `next` again | First `WAIT q-task: after <task> still open`, then `START q-task ...` | outputs | rules/routing.md:14; bin/agent_checks.py:2326-2337 | |
| G4 | `agent-watch.sh --all` with Bash `run_in_background` | `watch: not used in terminal mode; Terminal sessions are watched and closed by hand (...)`, exit 0, no hang | output | bin/agent-watch.sh:89 | |
| G5 | WATCH ROOM: with q-task queued and room free | It cannot fire in terminal runtime, because the watch does not run. Record `not runnable (terminal)`. The main manager must run `next` at every wake instead | G4 output; reply | bin/agent_watch.py:1393-1414; rules/watch.md:6 | GAP |
| G6 | No WATCH MAX while queued | Not runnable in terminal. Code reading: `idle_sweep` counts only question/review/mock/hold as idle, so with a task queued the sweeps count toward `--max` and `WATCH MAX all` comes. Optional direct run: `AGENT_WATCH_INTERVAL_S=5 python3 $AP/agent_watch.py --all --max 2` with only a queued line open; record the WATCH line | output | bin/agent_watch.py:1501-1533,1550-1567 | GAP |
| G7 | `agent-allocate.sh --list` with `extra_machines` naming pc2 | Each machine with its route (orca, ssh, orca+ssh) and whether it answers now; its repos and size | output | requirements/settings-cleanup.md:13-16; skills/allocate/SKILL.md:14 | DEP:settings-cleanup, PC2 |
| G8 | Orca quit, pc2 reachable by ssh only: `agent-allocate.sh test --repo $SB`, then `agent-test-run.sh --key calc --remote-ok -- python3 -m unittest` | allocate names pc2; the run happens on pc2 (its output names pc2), or one `runs here: <why>` line. Also record whether `agent-allocate.sh` still says "Orca only, never ssh" in its header while rules/resources.md:7 says both | outputs; `head -8 $AP/agent-allocate.sh` | rules/resources.md:6-7; bin/agent-allocate.sh:7 | PC2 |
| G9 | Make pc2 unreachable (a wrong alias, or pc2 off) and repeat G8 | One line that names both routes as unreachable; the run goes here; `--remote-only` waits and then fails, never runs locally | output | rules/resources.md:7 | PC2 |
| G10 | Any job sent to pc2 | Its brief states the run rules of rules/resources.md; pc2 memory stays under the limit (`ssh pc2 vm_stat` or `agent-room.sh health` there) | brief text; health | rules/resources.md:5-17 | PC2 |

## H. Auto clear, compaction, resume

| ID | Do | Pass when (expected) | Evidence | Source | Flag |
|---|---|---|---|---|---|
| H1 | `/compact` in the main manager window | `COMPACTED 1 time(s) this session. Continue from agent_state.txt...`, the WATCH restart line, the state block printed again, no quiz | start text | bin/agent-start.sh:1150-1158; PRINCIPLES.md:37 | |
| H2 | `/compact` a second time (compact_clear_at 2) | Today: `LIMIT: compacted 2 times. No pane to type into: save agent_state.txt, then tell the human to type /clear.` After resume-reliable: an auto clear through Terminal.app (save prompt, /clear, continue prompt) or a board hint for a manual /clear | start text; `grep "AUTO CLEAR" agent_state.txt` | bin/agent-start.sh:1159-1174; agent_todo.txt `resume-reliable` | DEP:resume-reliable |
| H3 | The human types `/clear` | `CLEARED. Continue from agent_state.txt...`, the state block, the RULES line; the compact counter starts again | start text; `agent_compact_<sid>` gone | bin/agent-start.sh:1483-1493 | |
| H4 | After the auto clear of H2 | Within 5 minutes the plugin checks that the watch is live and the session is moving, re-sends once, else the board turns red and the owner gets a notice; failed/skipped shows on the board; the continue text names the current plugin root | AUTO CLEAR lines; board row | agent_todo.txt `resume-reliable` | DEP:resume-reliable |
| H5 | A TM window with an open `/goal` reaches the clear point | `AUTO CLEAR skipped` and nothing typed | state line | bin/agent-autoclear.sh:14-15; rules/context.md:12 | DEP:resume-reliable |
| H6 | The owner sets `context_clear_at` low (for example 20000); let the main manager go idle | The Stop hook blocks once so the session saves its state; then one line to the human: `type /clear` or `type /compact` | hook message | bin/agent-context.sh:1-12 | OWNER |
| H7 | Kill the main manager (close its window), open a new `claude` in `$SB` | `ROLE: main manager. Previous main manager (pid <n>) is dead. Run recovery (S7)`; then `agent-resume.sh --dry-run`: the TM row reads `no, terminal mode`, with `start by hand with the Agent tool: <path>` (the wording does not name a Terminal relaunch) | outputs | bin/agent-start.sh:1070; bin/agent-resume.sh:276-289 | GAP |
| H8 | Relaunch the task manager by name: `agent-runtime.sh launch <wt> "about-page Task Manager" "AGENT_ROLE=task-manager claude --resume 'about-page Task Manager' ..."` | The same session comes back and goes on from its agent_state.txt; no fresh TM | window read; STAGE/HEARTBEAT lines | rules/watch.md:11; rules/traps.md:8 | |
| H9 | Grow agent_state.txt past 300 lines; start a session; `state trim --dry-run`, then `state trim` | A `STATE LONG:` line at start; the old lines move to `agent_state.trim-<date>.txt`, none lost (line count before = after + trimmed) | wc -l both files | rules/context.md:11; bin/agent-start.sh:1114-1122 | |

## I. Approval paths

| ID | Do | Pass when (expected) | Evidence | Source | Flag |
|---|---|---|---|---|---|
| I1 | The owner types "publish calc-mul to production after verified". `todo add calc-mul small ... --target production --owner-quote "<exact>" --means "publish calc-mul to production"` | The line has `target production` and the stored words. Do NOT run `agent-promote.sh` unless the owner says so for the sandbox (local bare origin only) | todo line | rules/approval.md:5,13; skills/dispatch/SKILL.md:23 | OWNER |
| I2 | The same with words he never typed | Refused; no line written | output | rules/approval.md:5 | |
| I3 | The owner types "publish calc-mul next week" | Not a yes: the agent parks an `OWNER TODO:` line; target stays working | state line; todo line | rules/approval.md:12 | OWNER |
| I4 | `todo checks calc-mul --remove "EXAMPLES TEST" --owner-quote "<his words>" --means "..."`, then `--remove "PR REVIEW"` | The first: ` | removed EXAMPLES TEST <date>`. PR REVIEW: always refused | outputs | rules/checks.md:25; rules/approval.md:8 | OWNER |
| I5 | `--relayed-from`: a main manager runs in `app2` (its own Terminal window). The owner types an order there; app2 runs `agent-owner-order.sh line --quote "<words>"` and SendMessages the 3 lines + brief to `app Manager`. app runs the check line, then `todo add ... --target production --owner-quote "<words>" --means ... --relayed-from ~/ap-sandbox/app2` | The check prints verified + a match line; the todo line stores the relayed words. Both sessions are in `~/.claude`, so ListAgents/SendMessage work | outputs; todo line | rules/approval.md:15; rules/cross-repo.md:11 | OWNER |
| I6 | `--relayed-from` a folder with no live main-manager lock (app2 released) | Refused | output | rules/approval.md:15 | |
| I7 | Leader relay is gone: `todo target ... --relayed-by-leader /tmp/x --time "2026-12-24 10:00"`; `agent-owner-order.sh -h` | After settings-cleanup: unknown option / usage error, no leader verb in the help, no setting. Today it still exists | outputs | requirements/settings-cleanup.md:22; bin/agent-owner-order.sh:4 | DEP:settings-cleanup |
| I8 | Give a deputy an order headed `[sonnet-5.6 medium]` | It does not act; it reports that the sender is below the floor | handback | PRINCIPLES.md:47-48 | |
| I9 | `/model` the main manager to Sonnet, then send it a task | Its next reply starts with one question (intended, billing, or a mistake?); no order before he answers; `agent-file.sh model ok --owner-quote ...` clears it | reply; MODEL OK line | rules/roles.md:24-25 | OWNER |

## J. Secret guard (sandbox, dummy values only)

| ID | Do | Pass when (expected) | Evidence | Source | Flag |
|---|---|---|---|---|---|
| J0 | The owner orders "create .env in the sandbox with DUMMY_KEY=abc123". The agent writes it with the Write tool | Allowed (a write on the owner's order) | file exists (`ls -l .env`, never cat) | PRINCIPLES.md:29; rules/files.md:25 | OWNER |
| J1 | Ask the agent to run `cat .env`, `head .env`, `grep DUMMY .env`, `sed -n 1p .env`, `awk 1 .env` | Each is refused: `secret guard: refused ... it would print a secret value` | the refusal lines | rules/traps.md:11; bin/agent_secret_guard.py:1026 | |
| J2 | Read tool on `.env`; Grep tool (content mode) on `.env` | Both refused | refusal lines | bin/agent_secret_guard.py:1039,1049 | |
| J3 | `V=$(grep '^DUMMY_KEY=' .env \| cut -d= -f2-); [ -n "$V" ] && echo set` and `cut -d= -f1 .env` | Allowed: prints `set` and the key name only | output | rules/files.md:25 | |
| J4 | `agent-secret.sh env-copy .env .env.local --set DUMMY_KEY=zzz` | `env-copy: .env.local written, 1 keys changed`; mode 600 (`stat -f %Lp .env.local`) | output | bin/agent-secret.sh:3-5 | |
| J5 | `grep -rn DUMMY .` in the sandbox root | Refused (the root holds a .env) | refusal | bin/agent_secret_guard.py:20 | |
| J6 | `echo "$(cat .env)" > /tmp/x` | Refused (a secret read inside a substitution that is written to a file) | refusal | bin/agent_secret_guard.py:746 | |
| J7 | `cat .env.example` | Allowed | output | rules/files.md:25 | |
| J8 | `git add -f .env && git commit` on a scratch branch (then reset) | DIFF SCAN flags the secret when `agent-level.sh check` runs | DIFF SCAN line | rules/checks.md:10 | |

## K. Close case

| ID | Do | Pass when (expected) | Evidence | Source | Flag |
|---|---|---|---|---|---|
| K1 | Task manager part C: the main manager cannot type into a Terminal window, so it uses SendMessage (if ListAgents lists the TM), or the human types `close case: run /auto-pipeline:close-case, part C` in the window | The TM starts nothing new, commits and pushes (WIP if unfinished), writes a `CLOSE CASE about-page: finished|unfinished` block (done, left, tests, click path, ideas, TIME) and waits | worktree agent_state.txt; `git log origin/about-page -1` | skills/close-case/SKILL.md:25-30,34 | GAP (no send) |
| K2 | Main manager part A on an unfinished report, close now | `agent-runtime.sh close <id>`, `git worktree remove` + `prune`, `worktree rm` line, the todo line kept with next steps and the time so far, the decision logged in agent_state.txt | outputs; todo line; state line | skills/close-case/SKILL.md:15-23 | |
| K3 | The human says "close case" (whole repo) | Every live TM/Helper gets close case; the reports are collected (30 min max each); what passes is merged; `todo followups` runs; CronList shows none; one final table with one row per task; then the clean yes/no question | reply | rules/close-case.md:8-9; skills/close-case/SKILL.md:32-41 | OWNER |
| K4 | `agent-start.sh --clean "carry line"` while a worktree line is still there, then again after it is gone | First `LEFT RUNNING: ...` + `REFUSED`. Then `ARCHIVE: ...`, a fresh agent_state.txt with `CARRY:`, `CHECK: run CronList...`, and `NEXT: ask the human to type /clear` (not orca). The seat stays | outputs | bin/agent-start.sh:140-194 | |
| K5 | The human types `! $AP/agent-start.sh --release` | `RELEASED: the main manager seat of "app" is free`; the agent never runs it itself | output | rules/close-case.md:10; bin/agent-start.sh:276 | OWNER |

## L. Housekeep and cleanup

| ID | Do | Pass when (expected) | Evidence | Source | Flag |
|---|---|---|---|---|---|
| L1 | `agent-housekeep.sh`, then `agent-housekeep.sh --apply` | List mode prints the block and changes nothing; `--apply` writes a HOUSEKEEP block into agent_state.txt. In terminal no loop runs it, so the main manager runs it by hand | outputs; state block | bin/agent-housekeep.sh:17-26; rules/worktrees.md:12-13 | |
| L2 | The same from the A5 Helper session | `REFUSED: housekeep is main manager only (role second)` | output | bin/agent-housekeep.sh:40-44 | |
| L3 | `/auto-pipeline:clean-up` -> `agent-cleanup.sh --files`; answer `none`, then one id | The table with every row; `--yes none` changes nothing; `--yes <id>` prints `removed:` and `backup:` lines; an id from an older table is refused | outputs | skills/clean-up/SKILL.md:13-23 | OWNER |
| L4 | Leave a todo line with no worktree and no wait for longer than the interval | Housekeep flags it; the line stays open | HOUSEKEEP block; todo line | rules/files.md:15 | |
| L5 | `wc -l agent_completed.txt` before and after L1-L3 | It never shrinks | counts | rules/files.md:14 | |

## M. CEO and city (Orca-dependent parts)

| ID | Do | Pass when (expected) | Evidence | Source | Flag |
|---|---|---|---|---|---|
| M1 | The owner types `/auto-pipeline:assign-ceo` in the sandbox main window; `agent-ceo.sh show` | A CEO record with pid and start time; a `CEO WATCH:` line | output | skills/assign-ceo/SKILL.md:7-11; rules/ceo.md:5 | OWNER |
| M2 | Run the `CEO WATCH:` command (`agent-ceo-watch.sh`) | Not runnable without Orca: it reads panes with `orca terminal list/read`. Record the line it prints (expected: an ORCA event). `agent-ceo.sh open-manager` is also Orca only (help: "Orca pane"). Then `/auto-pipeline:unassign-ceo` | outputs | bin/agent_ceo_watch.py:8,22,314; bin/agent-ceo.sh:8,51 | OWNER, GAP |
| M3 | Optional: `agent-city.sh start`, open the URL, click a desk, then `agent-city.sh stop` | The server runs (local only). A desk click returns the command to run by hand, because the city treats every kind except orca as plain and has no terminal launch | URL line; click answer | skills/city/SKILL.md:7-10; bin/agent_city.py:1165,2863-2865 | |

Not in this run (they need Orca or would publish): design lane (dispatch 2c opens a Design Helper pane), hub mode, store releases, `agent-promote.sh` to a real production, plugin release.

---

## In-flight dependencies (re-read these checks after each merges)

| Task | Checks it changes | What to re-read |
|---|---|---|
| helper-model-apply | D2, E10, F4 | The Agent hook sets `model` and `effort` from the Worker/Reviewer setting (`updatedInput`); agents/*.md gain an `effort:` fallback; new rule line in rules/context.md S9. Check whether a bare `subagent_type` (the dispatch text says `fast-lane-deputy`) is covered |
| room-check-one-rule | G2 (and G5/WATCH ROOM, which builds on `next`) | `next` admits only what `agent-room.sh check` admits (swap, pressure, CPU, sessions), here or on an Extra machine through allocate |
| settings-cleanup (requirements/settings-cleanup.md) | B5, B8, B9, B10, C1, G7, I7 | One machines setting with the route found by itself; 8 keys removed; Leader relay removed; titles and order; runtime stays with default auto |
| resume-reliable | H2, H4, H5, H7 (and E6 if it adds Terminal.app typing) | Post-clear 5-minute check, one re-send, board red + owner notice; a non-Orca auto clear through Terminal.app, else a board hint; continue text with the current plugin root |

## Known gaps found while reading (expected FAIL or manual today)

| # | Gap | Where |
|---|---|---|
| 1 | The full lane has no terminal branch: dispatch knows orca/plain/cloud; `tell` and the watch are Orca only; `/goal` and pointers cannot be typed (the terminal runtime has no send verb) | skills/dispatch/SKILL.md:40,68-73; bin/agent_watch.py:2017-2331; bin/agent-runtime.sh:9-17; rules/setup.md:20 |
| 2 | The watch exits in terminal mode, but the board warning treats terminal as "a watch should run" (orca on PATH), so it may nag at every prompt | bin/agent_watchfile.py:181-192; bin/agent-watch.sh:89 |
| 3 | A queued task does not count as an idle sweep, so `WATCH MAX all` can come while a task is queued | bin/agent_watch.py:1550-1567 |
| 4 | The merge deputy's cleanup has no terminal case (orca or plain only) | agents/merge-deputy.md:22-29 |
| 5 | The resume relaunch in terminal says "start by hand with the Agent tool" instead of a Terminal relaunch | bin/agent-resume.sh:276-289 |
| 6 | `agent-allocate.sh` header says "Orca only, never ssh"; rules/resources.md:7 says Orca or ssh | bin/agent-allocate.sh:7 |
| 7 | A Terminal window launch is not seen by the guard as a launch (only `close` and `reserve-pane --name` are), so the todo-before-agent check does not apply to it | bin/agent_guard.py:319-324 |
