# The watch
Read when: you start, restart or handle the watch (main manager), or report, ask or send a heartbeat as a task manager.

W15. Watch
- After a watch wake the first action is to start the watch again, then handle the signal
- The watch also wakes the main manager when there is room for a queued task (WATCH ROOM)
- A board warning (watch not running, not confirmed, blocked on a permission prompt, a pane without a task line) reaches the main manager through `agent-file.sh next` and the board warning hook; it reacts in the same turn
- `blocked on prompt` (a pane sits on a Claude Code permission prompt; WARN line and WATCH STALL) → tell the human at once: only a human answers a permission prompt, never an agent; then add the missing allow rule or change the command
- Stall detection is the watch: each sweep reads the pane screen and the `agent_state.txt` file; 3 sweeps with neither changed = STALL. The same watch runs the housekeep timer (W8)
- Verify every launch within 2 min: seen working, never a sweep 'ok' (rules/routing.md)
- One `agent-watch.sh --all` in the background (Bash run_in_background) watches every task manager, local and on another machine: its pane and its worktree `agent_state.txt` (a report goes under `=== REPORT ===`); restart it after each wake (a follower keeps the board moving meanwhile, log `agent_watch_follow.log`; the next watch replaces it and signals what it only logged)
- A task manager's HEARTBEAT, ACK, report and question go into `agent_state.txt` only, never SendMessage; only DONE PASS, DONE FAIL, QUESTION:, MOCK READY, CLOSE CASE and the watch's STALL and LOST wake the main manager
- DONE FAIL → the main manager reviews the report, then sends the task manager a fix order (where, what is seen, what is expected, evidence). Never merged, never closed silently
- LOST (the watch cannot reach a machine or a pane) → wait one more sweep; still lost → tell the owner in one line with the machine and the task
- `WATCH LOST <task>: no task manager pane` = a task with an open todo line lost its pane (said once per loss): check the pane at once, it never comes back by itself
- Never redispatch a LOST task on another machine by itself
- A lost task manager pane whose worktree is intact: run the `relaunch` line the watch printed under WATCH LOST (`claude --resume '<task> Task Manager'`), then `agent-file.sh tell` it to continue from agent_state.txt; never start a fresh task manager for it
- The watch carries a task's stage to the main repo from the newest STAGE line or HEARTBEAT step (0-7 = brief to report); the heartbeat's work minutes (computed) and text go to the progress cell
- A manager at its idle prompt while its own background run goes (pane shows shells or monitors, or its newest state line says started, for watch_quiet_min) is not a stall
  - The shells on screen stop excusing it when the state file is quiet over 4 x watch_quiet_min, or the pane shows "Compacted while idle"
- A task manager that reads a `TELL <sha8>` block writes `ACK <sha8>` into its agent_state.txt (tell judges delivery by it)
- Long text to a task manager: `agent-file.sh tell <task> "<msg>"` (the block goes into its file, one pointer line to its pane, receipt checked)
- Start and resume print the `agent-watch.sh --all` command when no watch runs
- The board says `not confirmed <n>m` when a task is not watched or has been quiet
- A stall → nudge once, wait 10 min, then salvage (commit what is there) and redispatch
- Every brief says how to report, how to ask, how to report done (pass/fail) and the heartbeat
