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

Rule A1. `agent-runtime.sh launch [--tab] <path> <title> <command>` in a Bash call is a launch, the same as `orca terminal create --worktree path:<path> --title <title> --command <command>`: the same decision (`decide_pane`), the same refusal text, the same LAUNCH record, the same hub check (AP_HUB). It holds in every runtime kind.
Rule A2. After the call the record gets `pane <handle>` from the output (`terminal:<digits>:ttys<digits>`; under orca the JSON handle, as today). Several launches in one call: handles in output order.
Rule A3. `agent-room.sh reserve-pane --name <task> <handle>` accepts the `terminal:` handle and writes its `by main` record as today.
Rule A4. `agent-runtime.sh close <handle>` drops the record of that pane; `close <window id>` (bare number) drops the record whose handle has that window id.
Rule A5. `agent-runtime.sh type <window id> <tty> <text>` (or `type <handle> <text>`) is a pane send, the same as `orca terminal send --terminal <handle> --text <text> --enter`: the prompt-answer rule (only the main manager, only a pane it launched) and the `[<model> <effort>]` header check hold.
Rule A6. An Agent launch with a bare plugin agent name (a key of `agent_conf.AGENT_MODEL_SETTING`, e.g. `merge-deputy`) gets model and effort of its setting, like `auto-pipeline:merge-deputy`. Not when `<name>.md` exists in `.claude/agents/` of the session's checkout, of the main repo, or of the user's Claude home (`$CLAUDE_CONFIG_DIR`, else `~/.claude`): then the input stays untouched. The prefixed name is always the plugin's.
Rule A7. A guard error still never blocks (today's fail-open rule); a command that only mentions the words is no launch.

Examples (role main, `about-page` is an open todo task, `ghost` is not):

| # | Call | Result |
|---|---|---|
| G1 | `agent-runtime.sh launch /w/about-page "about-page Task Manager" "AGENT_ROLE=task-manager claude ..."` | allowed; record `tm-pane \| task about-page ... by main \| worktree /w/about-page` |
| G2 | G1, output `terminal:812:ttys004` | the record gets `pane terminal:812:ttys004` |
| G3 | G1 with `ghost Task Manager` | blocked: not an open todo task |
| G4 | title `My window` | blocked: names no open todo task |
| G5 | `launch --tab <path> <title> <command>` | as G1, title and path read after `--tab` |
| G6 | full path in quotes, `bash <path>/agent-runtime.sh launch ...`, `AGENT_RUNTIME=terminal <path>/agent-runtime.sh launch ...`, inside `$( )` | as G1 / G3 |
| G7 | `WT=/w/about-page; agent-runtime.sh launch "$WT" ...` | as G1, worktree expanded |
| G8 | title `"$T"` (unknown to the guard) | allowed, as for orca today |
| G9 | `echo "agent-runtime.sh launch /w x y"`, `grep launch bin/agent-runtime.sh`, `agent-runtime.sh osa launch-window ...`, `agent-runtime.sh kind` | no launch, no record, allowed |
| G10 | `launch /w/about-page` (words missing: the script itself refuses with usage) | no launch, allowed |
| G11 | task manager session launches `ghost Task Manager` | allowed and recorded under its own task, as for orca today |
| G12 | output has no handle (a failed launch) | record stays without a pane, pruned as today |
| G13 | hub worktree, command without `AP_HUB=` | blocked with the AP_HUB line |
| G14 | `reserve-pane --name about-page terminal:812:ttys004` | record `reserve_terminal:812:ttys004`, pane set, `by main` |
| G15 | `close terminal:812:ttys004`; `close 812` | that record is gone; a record of `terminal:81:ttys004` stays |
| G16 | subagent: `type 812 ttys004 1` | blocked: a subagent never answers a prompt |
| G17 | main: `type 812 ttys004 1`, pane launched by main | allowed |
| G18 | main: `type 812 ttys004 1`, no record of that window | the "not launched by you" warning |
| G19 | main: `type 812 ttys004 "/goal <text>"` | allowed, no prompt answer |

| # | Agent call (`helper_model` = `sonnet-5.6:high`, `reviewer_model` = `opus-5.6:high`) | Result |
|---|---|---|
| M1 | `merge-deputy` | model `sonnet`, effort `high` |
| M2 | `reviewer` | model `opus`, effort `high` |
| M3 | `auto-pipeline:reviewer`, own `.claude/agents/reviewer.md` exists | model and effort set (the prefix names the plugin) |
| M4 | `reviewer`, own file in the checkout, in the main repo, or in the user's Claude home | untouched |
| M5 | `Explore`, `general-purpose`, `other-plugin:reviewer`, no type | untouched |

## B. Runtime and resume

- `launch` prints the handle (window and tab launch), the tty read in the same script that made the tab. `read`, `type` and `close` take the handle, or the old forms with a bare window id. `close <handle>` refuses with error 1003 when tab 1 has another tty: nothing is killed, nothing is closed
- `agent-resume.sh` in terminal mode: a working or final line whose window is alive (its LAUNCH handle, not gone, not ended) → `no, pane is live`; else a new window with `AGENT_ROLE=task-manager claude --resume '<task> Task Manager' ...`. The task-name, resource and room checks of the orca branch hold; `--dry-run` says `would`. A failed launch says `no, launch failed` and gives the reservation back. The new handle goes into the reservation and a LAUNCH record. Never "start by hand with the Agent tool"

## C. Watch and tell

- `agent-watch.sh --all` runs in terminal mode for the task managers of this machine. Pane = the newest LAUNCH tm-pane handle of the task. Signals, STAGE carry, STALL, ROOM and MAX as under orca. Ended or gone → `WATCH LOST` once, with a `relaunch` line made of `agent-runtime.sh launch` and `claude --resume`
- No orca call is made in terminal mode. One failed read (Terminal busy) is a failed read, not a loss
- The WATCH start line and the board warning hold in terminal mode as under orca (`no_watch_runtime` is False for `terminal`); plain and cloud stay silent
- `agent-file.sh tell`: the block goes into the file first. The pointer is typed only when the session is not ended, no turn runs and the input box is empty. Ended or gone → `TELL FAIL ... no pane`; busy → `pane not idle`, nothing typed. Delivery is proven by the pointer on the screen or an `ACK <sha8>` line
- `/goal`: `agent-runtime.sh read <handle>` shows an empty box, then `agent-runtime.sh type <handle> "/goal <text>"`

## D. Text

- `skills/dispatch/SKILL.md` step 7 gets a **terminal** branch; `agents/merge-deputy.md` step 6 a terminal case: `agent-runtime.sh close <handle>`, `git worktree remove`, `git worktree prune`, `git branch -d`, leftovers named in the report
- `rules/worktrees.md`, `rules/setup.md`, `rules/routing.md`, `rules/watch.md`, `skills/merge`, `skills/close-case` where they say Orca only; row E3 and the closed gap rows of `requirements/full-flow-test-list.md`

## Not in scope

The CEO watch, `agent-manager-open.sh`, city windows, a task manager on another machine in terminal mode, the cleanup sweep closing windows.
