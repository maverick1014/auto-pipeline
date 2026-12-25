---
name: close-case
description: Run when the human or the main manager says close case. Task manager or human-direct session - settle down and send the CLOSE CASE report. Main manager - decide on a CLOSE CASE report (finish first or close now), or wrap up the whole repo.
---
# /close-case — settle a case, or wrap up the whole repo (rules/close-case.md W13)

`[<model> <effort>]` = yours, from the `YOU:` line of your start text.

Pick your part: task manager or human-direct session (a `<name> Task Manager` or `<repo> Helper`) -> part C. Main manager -> parts A and B. A spawned worker, deputy or reviewer never runs this. Only a mention of the words (a brief, a quote)? Do nothing. The upper decision on your report (finish first, close now)? Follow it.

## A. One CLOSE CASE report

The report's TIME line keeps work and wait apart: est, actual (agent work only), wait. Missing → ask for it once.

1. `finished` → run `/merge`.
2. `unfinished` → review it against the requirement doc, then decide:
   - **finish first** → `SendMessage` it, text starting `[<model> <effort>]`: go on to DONE, then report `DONE PASS <name>` as usual; later `/merge`.
   - **close now** → keep the pushed branch, never delete it.
     - First save its data: `${CLAUDE_PLUGIN_ROOT}/bin/agent-file.sh state save "<worktree path>" "<name>"` copies the task manager's `agent_state.txt` (click path, TIME, report) to `agent_state.<name>.<date time>.txt` in the main repo and files the task's CHECK lines into the main `agent_state.txt` (no duplicates, so the gate on the pushed branch still sees them); name the printed `state saved:` line in your decision log. It fails → do not remove the worktree.
     - Close its pane (orca or terminal): `${CLAUDE_PLUGIN_ROOT}/bin/agent-runtime.sh close <terminal handle>`.
     - Remove the worktree: orca → `orca worktree rm --worktree path:<worktree path> --json`; terminal or plain → `git worktree remove <worktree path>`, then `git worktree prune`.
     - `${CLAUDE_PLUGIN_ROOT}/bin/agent-file.sh worktree rm "<worktree path>"`.
     - Keep the todo line open with the next steps: `${CLAUDE_PLUGIN_ROOT}/bin/agent-file.sh todo next "<name>" "<what>; next: <next steps>; branch <branch>; work so far <n>m, wait <n>m"` (it changes only the text: est, guess, builder, stage log and an open wait stay; never `todo add` on an open line, it replaces the whole line; never put " | " inside the text). A design or designed line is refused by todo next: put the next steps into agent_state.txt only and leave the line as it is.
3. Log the decision in your `agent_state.txt` (date, name, decision, why). Human away → decide by the requirement doc, add "owner not seen".

## C. Task manager or human-direct session: settle down

1. Start nothing new. Running workers finish their slice or stop cleanly.
2. Save `agent_state.txt`. Commit + push the branch, a WIP commit if unfinished. Never lose work.
3. Report to the upper level: a task manager writes its report into its `agent_state.txt` with `agent-file.sh state block` (one block on stdin; one line: `agent-file.sh state add`); the watch wakes the main manager. A human-direct session reports to the main manager `<repo> Manager` (not listed: the `<repo>-<xx>` row) with `SendMessage`. Another machine: print it in this terminal and say so. No live main manager: print the report here, the human decides. First line `CLOSE CASE <name>: finished` or `CLOSE CASE <name>: unfinished`. Then: what is done, what is left + next steps, tests run + results, E2E click path, new ideas, `TIME: est <n>m, actual <n>m, wait <n>m`.
4. Wait for the decision: finish first, or close now. Never close yourself.

## B. The human says close case (whole repo)

1. Read `agent_worktree.txt`. Send the words `[<model> <effort>] close case: run /auto-pipeline:close-case, part C` to every live task manager (`<name> Task Manager`) and human-direct session (`<repo> Helper - <Task Name>`, or `<repo> Helper`, or its `<repo>-<xx>` row): `SendMessage`, or type it into its pane, `orca terminal send --terminal <handle> --text "[<model> <effort>] close case: run /auto-pipeline:close-case, part C" --enter`; runtime terminal: `${CLAUDE_PLUGIN_ROOT}/bin/agent-runtime.sh type <handle> "[<model> <effort>] close case: run /auto-pipeline:close-case, part C"`. A session on another machine: tell the human it must be read in its own terminal.
2. Hold new dispatches. Collect every CLOSE CASE report, wait max 30 min each, then record it "no report".
3. Apply part A to each report. Merge what passes with `/merge`.
4. Run `${CLAUDE_PLUGIN_ROOT}/bin/agent-file.sh todo followups`; list each hit in the CLOSE CASE report, one short line each (a requirement doc's later step with no todo line).
5. Close every pane and worktree left. Stop the crons you started: `CronList` then `CronDelete` each. Then `${CLAUDE_PLUGIN_ROOT}/bin/agent-file.sh show` to check the agent files.
6. Then ONE final table to the human, every task one row (rules/close-case.md).
7. Under the final table, ask the human in his language: clean this session for the next round, yes or no? No, or no answer: nothing changes.
8. Yes → `${CLAUDE_PLUGIN_ROOT}/bin/agent-start.sh --clean "<open decision for the owner>" ...` (one argument per carry line). It checks first: LEFT RUNNING → stop it, run `--clean` again. Then do its NEXT line as your last action, nothing after it (orca: it types /clear into your own pane; terminal, plain, cloud: the human types /clear). Same lock, same name: you stay the main manager.
9. The other choice, rare: the human types a line that makes this session stop being main manager, except the three cases of W10. Get the line with `${CLAUDE_PLUGIN_ROOT}/bin/agent-close-case.sh --release-line` (the hook script prints the path of the plugin installed now) and show it as printed.
