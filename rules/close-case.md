# Close case
Read when: the human or the main manager says close case, or a CLOSE CASE report arrives. Where the skill /auto-pipeline:close-case and this file differ, this file wins.

## W13. Close case
- Trigger: the human or the main manager runs `/auto-pipeline:close-case`; it ends a batch's yes (R8). Subagents never get this rule
- Task manager or human-direct: start nothing new; workers finish their slice or stop; save state; commit + push (WIP if unfinished). Never lose work. Report up (a task manager into its `agent_state.txt` with `state block`; a human-direct session with SendMessage; another machine: print it in its terminal): first line `CLOSE CASE <name>: finished` or `: unfinished`, then done, left + next steps, tests + results, click path, new ideas, TIME line (W11). Then wait; never close itself
- Main manager gets a report: finished → merge skill. Unfinished → review, then finish first or close now (branch pushed, its `agent_state.txt` saved with `agent-file.sh state save` (it also gathers the task's CHECK lines into the main `agent_state.txt`) before the worktree goes, todo line kept open with `todo next`, which changes only the text, pane closed, worktree removed). Log every decision in its state file; human away → decide by the requirement doc, mark it "owner not seen"
- Close case from the human = the whole repo: close case to every live task manager and human-direct session, collect and decide each report, merge what passes, close all panes and worktrees, stop its crons, update the agent files, run `agent-file.sh todo followups`
- Then one final table: task, result, what changed, what is left, decisions taken for the human; nothing dropped. Then ask in his language whether to clean this session for the next round: yes → `agent-start.sh --clean`, then `/clear`; no or no answer → nothing changes
- The human ends this session as main manager by typing `! agent-start.sh --release`; the agent never runs it (except the cases of W10)
