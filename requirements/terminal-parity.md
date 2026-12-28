# terminal-parity: runtime `terminal` works like `orca` for the whole flow

Owner 2026-12-24: the runtime `terminal` (Terminal.app windows, no Orca) must work like orca for the whole flow, so the full-flow terminal test can pass. Closes rows 1, 2, 4, 5, 7 of "Known gaps" in `requirements/full-flow-test-list.md`.
Kick-off answers (main manager, 2026-12-24 15:28): `launch` prints the full handle; bare agent names get the setting unless an own agent file exists; the watch runs in terminal mode.

## Words

| Word | Meaning |
|---|---|
| handle | `terminal:<window id>:<tty>`, e.g. `terminal:812:ttys004`. The one name of a Terminal window in LAUNCH records, reservations, tell, watch and close |
| ended | no `claude` process on the tty of the handle: the window is open, a shell is left in it |
| gone | the window is closed, or tab 1 has another tty (error 1003) |

## A. Guard (gate logic: spec review before code)

Rule A1. `agent-runtime.sh launch [--tab] <path> <title> <command>` in a Bash call is a launch, the same as `orca terminal create --worktree path:<path> --title <title> --command <command>`: the same decision (`decide_pane`), the same refusal text, the same LAUNCH record, the same hub check (AP_HUB), the same dispatch pointer. It holds in every runtime kind. `--tab` was removed and the runtime refuses it; the guard still reads that form as a launch and judges it the same way.
- It is a launch whatever the number of words after it: missing words are empty, extra words are ignored. An empty title is decided as for orca (`--name` in the command, else blocked for main).
- Before the words are counted, every redirection is dropped: a word that starts with optional digits and then `<` or `>` (so also `0<`, `1>`, `<<`, `<<<`, `<>`, `>&2`, `2>&1`). When the word holds only the operator, the next word (its target) is dropped too. The same for `type` and `close`.
- The script is recognised by its basename as the first word, after `NAME=value` words, or after `bash`, `sh` or `zsh` (any path) with leading `-` options. The same for `type` and `close`.
- A leading `~` in the path is expanded before the hub check and the record.
- A command whose first word is `runtime_launch`, `runtime_type` or `runtime_close` (the sourced form) is read like the verb.
Rule A2. After the call the record gets `pane <handle>` from the output (`terminal:<digits>:ttys<digits>`; under orca the JSON handle, as today). Several launches in one call: handles in output order.
Rule A3. `agent-room.sh reserve-pane --name <task> <handle>` accepts today's handle form, or exactly `terminal:<digits>:ttys<digits>`, and writes its `by main` record as today; anything else writes no record.
Rule A4. `agent-runtime.sh close <handle>` drops the record of that pane; `close <window id>` (bare number) drops the record whose handle has that window id. A `close` that fails (error 1003) leaves the record.
Rule A5. `agent-runtime.sh type` is a pane send, the same as `orca terminal send --terminal <handle> --text <text> --enter`: the prompt-answer rule (only the main manager or the live registered CEO, only a pane it launched, never a pane marked human) and the `[<model> <effort>]` header check hold. It is the terminal runtime's only send, so without this rule a subagent could approve a permission prompt that orca refuses.
- A first word `terminal:<id>:<tty>`, or exactly two words, is `<handle> <text>`; else `<id> <tty> <text>`. No text left, or two words of which the first is no handle and the second is `ttys<n>`, counts as Enter alone: a prompt answer.
- Three or more words, the first no handle and the second a literal that is not `ttys<n>`: read as `<handle> <text>`, so a third word cannot hide an answer. A second word with a `$` is a tty.
- `agent-file.sh helper-join` writes `pane terminal:<own-window>` in terminal mode, so a joined Helper's window is known as human.
Rule A6. An Agent launch with a bare plugin agent name (a key of `agent_conf.AGENT_MODEL_SETTING`, e.g. `merge-deputy`, exact spelling) gets model and effort of its setting, like `auto-pipeline:merge-deputy`. The prefixed name is always the plugin's.
- Not when the repo or the user has an own agent of that name: any `*.md` under `.claude/agents/` (subfolders included) of the session's checkout, of the main repo, or under `agents/` of the user's Claude home (`$CLAUDE_CONFIG_DIR`, else `~/.claude`), whose file name or frontmatter `name:` is `<name>`. Then the input stays untouched. A read error: untouched.
- The session's checkout is the git top level of the payload `cwd` and of `CLAUDE_PROJECT_DIR`.
Rule A7. A guard error still never blocks (today's fail-open rule); a command that only mentions the words is no launch.
Rule A8. The prefilter `agent-guard.sh` sends to python every Bash call whose text has `agent-runtime.sh` and anywhere after it `launch`, `type` or `close`, or has `runtime_launch|type|close`. It only decides whether python looks: a redirection, a quote or a line break between the script and the verb hides nothing, and python still decides what is a call.

Examples (role main, `about-page` is an open todo task, `ghost` is not):

| # | Call | Result |
|---|---|---|
| G1 | `agent-runtime.sh launch /w/about-page "about-page Task Manager" "AGENT_ROLE=task-manager claude ..."` | allowed; record `tm-pane \| task about-page ... by main \| worktree /w/about-page`; the dispatch pointer is shown |
| G1b | G1 with `2>&1 </dev/null` at the end | as G1 |
| G2 | G1, output `terminal:812:ttys004` | the record gets `pane terminal:812:ttys004` |
| G3 | G1 with `ghost Task Manager` | blocked: not an open todo task |
| G4 | title `My window` | blocked: names no open todo task |
| G5 | `launch --tab <path> <title> <command>` (removed: the runtime refuses it) | as G1, title and path read after `--tab` |
| G6 | full path in quotes, `bash <path>/agent-runtime.sh launch ...`, `bash -x <path>/agent-runtime.sh launch ...`, `AGENT_RUNTIME=terminal <path>/agent-runtime.sh launch ...`, inside `$( )`, `. <path>/agent-runtime.sh; runtime_launch ...` | as G1 / G3 |
| G6b | `bash <path>/agent-runtime.sh type 812 ttys004 1`; `bash <path>/agent-runtime.sh close 812` | as G16; as G15 |
| G7 | `WT=/w/about-page; agent-runtime.sh launch "$WT" ...` | as G1, worktree expanded |
| G8 | title `"$T"` (unknown to the guard) | allowed, as for orca today |
| G9 | `echo "agent-runtime.sh launch /w x y"`, `grep launch bin/agent-runtime.sh`, `agent-runtime.sh osa launch-window ...`, `agent-runtime.sh kind` | no launch, no record, allowed |
| G10 | `launch /w/about-page`; `launch $(pwd)/w "about-page Task Manager" ...` (cut by the guard's parser) | main: blocked, names no open todo task, as `orca terminal create` with no title |
| G10b | `launch "$WT" "ghost Task Manager" $(cat cmd)` | blocked, as G3 |
| G11 | task manager session launches `ghost Task Manager` | allowed and recorded under its own task, as for orca today |
| G12 | output has no handle (a failed launch) | record stays without a pane, pruned as today |
| G13 | a hub session, `launch` into an existing worktree with the hub marker (absolute, or a home path with a leading `~`), command without `AP_HUB=` | blocked with the AP_HUB line |
| G14 | `reserve-pane --name about-page terminal:812:ttys004` | record `reserve_terminal:812:ttys004`, pane set, `by main` |
| G15 | `close terminal:812:ttys004`; `close 812` | that record is gone; a record of `terminal:81:ttys004` stays. A `close` that exits non-zero leaves the record: the guard gets no PostToolUse for it, so the test sends only the PreToolUse |
| G16 | subagent, task manager or Helper: `type 812 ttys004 1` | blocked: only the main manager or the registered CEO answers a prompt |
| G16b | subagent: `type terminal:812:ttys004 1 >/dev/null`, `type "$H" 1 2> /dev/null`, `type 2>/dev/null 812 ttys004 1`, `type 812 ttys004 $(printf 1)`, `type 812 ttys004 ""`, `type "$H" 1 0</dev/null`, `type "$H" 1 <<< x`, `type "$H" 1 <<EOF` (with a body) | blocked |
| G16c | the live registered CEO's session, not main: `type 812 ttys004 1` | not blocked by the role; the pane rules of G17, G18 and G18b hold, as for orca |
| G17 | main: `type 812 ttys004 1`, `type terminal:812:ttys004 1`, pane launched by main | allowed |
| G18 | main: `type 812 ttys004 1`, no record of that window | the "not launched by you" warning |
| G18b | main: `type 812 ttys004 1`, where 812 is a `helper-pane` record or a joined Helper's worktree line | blocked, only a human answers |
| G19 | main: `type 812 ttys004 "/goal <text>"` | allowed, no prompt answer |
| G19b | main: `type <handle> "[<another model> high] ..."` | blocked by the header rule, as for orca |
| G20 | G3 with a backslash-newline, and with a tab, before `launch` | blocked |
| G21 | subagent: `agent-runtime.sh 2>/dev/null type 812 ttys004 1`, `agent-runtime.sh "type" 812 ttys004 1`; main: G3 as `agent-runtime.sh 2>/dev/null launch ...`, `agent-runtime.sh 'launch' ...` | blocked |
| G22 | subagent: `type "$H" 1 more`, `type 812 "$T" 1` | blocked |

All G tests run through `agent-guard.sh`, with no `plugins`, `projects` or `resume` in the command (those words start python anyway).

| # | Agent call (`helper_model` = `sonnet-5.6:high`, `reviewer_model` = `opus-5.6:high`) | Result |
|---|---|---|
| M1 | `merge-deputy` | model `sonnet`, effort `high` |
| M2 | `reviewer` | model `opus`, effort `high` |
| M3 | `auto-pipeline:reviewer`, own `.claude/agents/reviewer.md` exists | model and effort set (the prefix names the plugin) |
| M4 | `reviewer`, own file in the checkout, in the main repo, or in the user's Claude home; also `agents/team/reviewer.md` and `my-review.md` with `name: reviewer` | untouched |
| M5 | `Explore`, `general-purpose`, `other-plugin:reviewer`, `Reviewer`, no type | untouched |

## B. Runtime and resume

- `launch` prints the handle, the tty read in the same script that made the tab. `read`, `type` and `close` take the handle, or the old forms with a bare window id. `close <handle>` refuses with error 1003 when tab 1 has another tty: nothing is killed, nothing is closed
- `state <handle>` prints `live` (a `claude` process on the tty), `ended`, `gone`, or `unknown` (Terminal gave another error). The watch, tell and resume ask it, so the rule is in one place. A Terminal that does not answer holds it 5 seconds at most, then `unknown`
- `agent-resume.sh` in terminal mode: a working or final line whose window is alive (its LAUNCH handle, not gone, not ended) → `no, pane is live`; else a new session with `AGENT_ROLE=task-manager claude --resume '<task> Task Manager' ...`. The task-name, resource and room checks of the orca branch hold; `--dry-run` says `would`. `unknown` → `no, Terminal is not answering`: never a second window beside one that may live. A failed launch says `no, launch failed` and gives the reservation back. The new handle goes into the reservation and a LAUNCH record. Never "start by hand with the Agent tool". The LAUNCH record cannot be written → one `WARN` line names the window, because the next resume would not know it

## C. Watch and tell

- `agent-watch.sh --all` runs in terminal mode for the task managers of this machine. Pane = the newest LAUNCH tm-pane handle of the task. Signals, STAGE carry, STALL, ROOM and MAX as under orca. Ended or gone → `WATCH LOST` once, with a `relaunch` line made of `agent-runtime.sh launch` and `claude --resume`
- No orca call is made in terminal mode. One failed read (Terminal busy) is a failed read, not a loss
- The WATCH start line and the board warning hold in terminal mode as under orca (`no_watch_runtime` is False for `terminal`); plain and cloud stay silent
- `agent-file.sh tell`: the block goes into the file first. The pointer is typed only when the session is not ended, no turn runs and the input box is empty. Ended or gone → `TELL FAIL ... no pane`; busy → `pane not idle`, nothing typed. Delivery is proven by the pointer on the screen or an `ACK <sha8>` line
- The advice on a permission prompt (watch STALL, board warning) names `agent-runtime.sh type <handle> <number>` for a pane that is a Terminal window, and nothing of Orca
- `/goal`: `agent-runtime.sh read <handle>` shows an empty box, then `agent-runtime.sh type <handle> "/goal <text>"`

## D. Text

- `skills/dispatch/SKILL.md` step 7 gets a **terminal** branch; `agents/merge-deputy.md` step 6 a terminal case: `agent-runtime.sh close <handle>`, `git worktree remove`, `git worktree prune`, `git branch -d`, leftovers named in the report
- `rules/worktrees.md`, `rules/setup.md`, `rules/routing.md`, `rules/watch.md`, `skills/merge`, `skills/close-case` where they say Orca only; row E3 and the closed gap rows of `requirements/full-flow-test-list.md`

## Not in scope

The CEO watch, `agent-manager-open.sh`, city windows, a task manager on another machine in terminal mode, the cleanup sweep closing windows, direct `osascript` (also fed by `agent-runtime.sh osa`), and the wrappers that slip past the guard for orca today too (`command`, `nohup`, `exec`, `eval`, `bash -c`, a variable holding the program).
