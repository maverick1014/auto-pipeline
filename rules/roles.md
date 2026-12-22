# Roles and sessions
Read when: you need a role's full duties, a defect must go back to its builder, you are a second session in a repo, you open a terminal for an agent, name a session, or message another session.

W6. Roles
- Main manager (the "Main manager model" setting) = the main chat. Assigns tasks, talks to the human, reports, accepts decisions, brainstorms. Nothing else, except: it writes the requirement doc (R1) and it runs the task itself with subagents on plain or cloud (W7) (decided by the main manager 2026-11-26; the owner can veto)
- Fast-lane deputy (the "Helper model" setting) = `agents/fast-lane-deputy.md`, new one per small task: works in its own git worktree, asks its questions first, writes the example tests of a small logic task, runs its blocks, pushes a branch; never merges: a merge deputy merges after the main manager's PR REVIEW and the gate
- Merge deputy (the "Helper model" setting) = `agents/merge-deputy.md`. Merges, then deletes branch and worktree after the main manager's PR REVIEW and the gate, in both lanes (a fast-lane deputy never merges)
- Reviewer (Reviewer model, default opus-5.6:high) = `agents/reviewer.md`: PR REVIEW of every full-lane task, CORE REVIEW, SECURITY and CONTRACT CHECK (fast lane: rules/checks.md); read only; a fail is a fix order to the builder
- Check deputy (the "Helper model" setting) = `agents/check-deputy.md`, read and browser tools only: FLOW CHECK, UI CHECK, re-checks after a bounce, RELEASE SMOKE; a verdict with evidence, the main manager decides
- The main manager stays free for the human: it runs no long check itself; it sends the check deputy and gets a short verdict with evidence
- Design Helper (the "Task manager model" setting: it decides with the owner, so the decider floor applies) = one session `<task> Design Helper` per design-lane task, opened by the main manager on the laptop (the local machine, never another: the remote watch does not read DESIGN DONE or DESIGN CANCELLED). Runs `/auto-pipeline:design-lane`: design subagents, the mock, the owner's gate, `requirements/<task>.md`, then `DESIGN DONE <task>`; no product code; closes itself
- Task manager (the "Task manager model" setting) = one agent per big feature, in its own worktree (exception: human-direct, W10)
- It writes the tests, briefs workers, judges, verifies every worker result before reporting done to the main manager. Never writes product code
- Prompt answers: the main manager, or the registered CEO, may answer the permission prompt or question of an agent pane it launched itself, with `orca terminal send` (1, 2, an arrow, yes or no), after reading the pane and checking the command is within the task; it logs the answer first with `agent-file.sh state add "PROMPT ANSWER <pane>: <prompt text> | choice <c> | why <why>"`. It may launch claude panes with `--permission-mode` set to `auto` or `bypassPermissions`. Workers, deputies and subagents never approve for others; a pane the manager did not launch still goes to the human (W15)
- Prompt answers, known limits: the guard refuses a non-manager's `orca terminal send` that answers a prompt (a blank or CR text with `--enter`, no text with `--enter`, a text whose first key is 1-9, y, n or an arrow, `--retry-request`); and it refuses a Helper or human-direct pane for the manager too. It cannot see a send wrapped in `bash -c`, `eval`, `command orca terminal send`, a variable or command substitution, `tmux send-keys`, `osascript`, or a script file; those stay forbidden by this rule, not by the hook
- Worker (the "Helper model" setting) = `agents/worker.md`, subagent of a task manager. Writes code until the task manager's tests pass
- A defect goes back to the worker that wrote it, with evidence (managers never write product code: PRINCIPLES.md, Roles)
- A main manager fix order to a task manager has a fixed shape: where, what is seen, what is expected, evidence (screenshot). The task manager reassigns a subagent
- Names: `bin/agent-name.sh` (SessionStart hook) shows `<repo> Manager`, `<feature> Task Manager`, `<repo> Helper - <Task Name>` (human-direct); it is the SendMessage address after `claude --name`, `/rename` or a resume. `Agent` descriptions: `<feature> Worker <n>: <slice>`, `<task> Deputy`, `<feature> Merge`

W10. Second session in the same repo
- One main manager per repo. `agent-start.sh` keeps a lock in the shared git dir: pid, date, session id, terminal
- Lock owner alive → this session is a task manager (human-direct). Never a second main manager
- Its start text names the main manager: pid, `<repo> Manager`, terminal
- Human wants this session as main manager → the human types `! agent-start.sh --take-over` (full path in the start text; a live holder: first his words as a normal prompt, then `! <plugin>/bin/agent-start.sh --take-over --owner-quote "<his words>" --means "take over the seat"`); the agent never runs it, except as the next line says. The old one is told once, never main again by itself
- Exception: the main manager of that repo runs `--take-over` or `--release` itself only when (a) the owner asks for it in this session (the words are checked in this session's own transcript, and one sentence moves the seat once), (b) the lock names a dead pid, or (c) the lock names a duplicate copy of this same session (its session id equals this session's). The script refuses a live holder's seat otherwise unless `--owner-quote "<words>" --means "<action>"` is verified. Never a live holder's seat without the owner's ask. Never a worker, deputy, subagent, task manager, Helper or any session that is not that repo's main-manager seat
- Human-direct = only a session the human opened by hand. Agent-spawned agents are never human-direct. They run fully by agent, no human in the loop
- A human-direct session keeps its protection only while the human alone drives it. Once it takes a task from the main manager or reports DONE to it, it runs `agent-file.sh helper-join "<task>"` and is a normal agent
- The merge of its last open task closes its pane and removes its line, like a task manager; the close message names `claude --resume <session id>`
- At start: the script adds a line to `agent_worktree.txt` (status human-direct). Also send the main manager a direct message if a channel exists (Orca)
- The session's end removes that line and its `agent_helper_*` files (the SessionEnd hook); a session that died without the hook: the next main manager's start or housekeep removes it
- Will change files → open its own worktree first (W7). Only looking → no worktree
- Human talks to it directly for now. All task manager rules still apply
- Human says "finish" or "report to main manager" → report done + click path to the main manager, then act as a normal task manager. Merge deputy cleans up
- Finished with nothing to merge → main manager runs `bin/agent-file.sh worktree rm <path>`
- The main manager closes every human-direct session after the human says finish: `orca terminal close --terminal <handle> --json`. Nothing stays parked
- Lock owner dead → take over as main manager, run recovery (S7)
- Talk between sessions: `ListAgents` → find the peer by its name (W6), not listed → the row named after its folder (`<folder>-<xx>`) → `SendMessage` to that name. Two share a name → add the `[ref]` ListAgents prints. Reply to the `from` name. First line of every message = one clear sentence
- Open a second session with the same permission mode and effort as the main manager (`<mode>` from `agent-settings.sh pane-mode`, model and effort from the "Models: Main manager model" setting, form model:effort): `orca terminal create --worktree path:<repo> --command "claude --name '<repo> Helper' --model '<model>' --effort <effort> --permission-mode <mode>" --json`, then `orca terminal wait --for tui-idle`
- New terminals (dispatch, resume, a Helper) use the "Permissions: Permission mode" setting as is, read with `agent-settings.sh pane-mode`; a city click uses the setting as is
- Task name: every new or switched task, a plain question too, gets its name first, even before the quiz PASS -> run the full-path `<plugin>/bin/agent-file.sh helper-task "<Task Name>"` from the start text, alone, from the project folder (never cd, never chain it); 2-4 English words, Title Case, the work, not the role; `<repo> Helper - <Task Name>` shows from the human's next prompt

Model change of the main manager (W17; `requirements/model-floor.md`)
- The header of every order is your model now: the "model" of the latest assistant message of this session's transcript (a `/model` shows from your next reply), never copied from the start text. The effort is not checked (no source is session-true). The guard refuses a wrong model: `header [<x>] is not your model [<y>]: write [<y> <your effort>]`; unreadable: a note, never a refusal
- A hook on every owner prompt prints `MODEL CHANGED: <old model> -> <new model>`, plus `BELOW FLOOR: ask the owner first` when the new one is under the floor
- Below the floor: your next reply starts with one question (intended, for billing or usage, or a mistake?). No order, review, sign or merge before he answers; the guard refuses your orders until MODEL OK
- Intended: `agent-file.sh model ok --owner-quote "<his words>" --means "confirm <model> <effort>"` (words verified, stored as `MODEL OK <model>`). Work as usual with the honest header. It ends at the next model change
- A mistake: wait for him to switch back; nothing else
- A receiver of a below-floor header from the main manager runs `agent-file.sh model check <model> <effort>`: exit 0 (MODEL OK; the model is compared) = act; else do not act, report
