# State, context, cost
Read when: agent_state.txt grows long, after a compaction or /clear, at a resume, when you pick a model or brief a worker.

## S2. Resume script
- `agent-resume.sh` is one command: it loads context, memory, agents and saved sessions (S7) and prints the watch command when no watch runs

## S7. Session recovery
- Each agent saves task, progress, decisions and next step to `agent_state.txt` in its own worktree; it is git-ignored and never merges; S2 restores it after a crash

## S8 (cont.). Context guard
- The main manager's state file is in the main repo (open decisions, live sessions, terminal handles). `state trim` moves old lines to `agent_state.trim-<date>.txt`, never lost; over 300 lines the start says STATE LONG: trim it
- At the limit, after the second compaction or at a closed task save state first (never with an open owner question), then `/compact` or `/clear` at idle, else tell the human (`agent-context.sh`, `context_clear_at`; Orca: `agent-autoclear.sh` types the save, `/clear` and continue prompts into its own pane, only when no human typed for the quiet setting). A chat with an open `/goal` is never auto-cleared. After a close case the main manager clears itself the same way; plain or cloud → the human types `/clear`
- After every clear or compaction of a task manager or main manager in an Orca pane or a Terminal.app window, `agent-resume-check.sh` looks for 5 minutes whether the session goes on (main manager: the watch live too). No movement → it types the continue text once more; still none → `QUESTION: RESUME FAILED` in agent_state.txt, a red mark on the board and a notice on the Mac. A session that waits for an answer is never pushed, one a human just typed in only after the quiet setting. Nothing to type into → `AUTO CLEAR skipped` on the board, the human types `/clear`
- A task manager runs under `/goal` from the GOAL: line of its brief, typed after the brief and each answer
- An idle main manager of a repo the live CEO lists may save state, free its seat and type `/exit`; `agent-ceo.sh open-manager <repo>` reopens it (rules/ceo.md)

## S9. Token guard (cost)
- Plugin agents start with the model and effort of their Configure setting (the Agent hook sets them)
- Cheapest model that can do the job (Models settings): deciding roles get the strongest, executing roles a cheaper one. Managers judge, they do not read whole repos
- One worker = one slice, then it ends; a second slice gets a fresh worker with only its files named in the brief. No repo-wide reads
- The quiz runs once per session start, not after a compaction, not for subagents
