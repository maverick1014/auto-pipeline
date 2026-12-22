# The watch
Read when: you start, restart or handle the watch (main manager), or report, ask or send a heartbeat as a task manager.

W15. Watch
- After a watch wake the first action is to start the watch again, then handle the signal
- The watch also wakes the main manager when there is room for a queued task (WATCH ROOM)
- A board warning (watch not running, not confirmed, blocked on a permission prompt, a pane without a task line) reaches the main manager through `agent-file.sh next` and the board warning hook; it reacts in the same turn
- `blocked on prompt` (a pane sits on a Claude Code permission prompt or question; WARN line and WATCH STALL), a pane the main manager launched itself (its LAUNCH pane record by main is the proof: written for `orca terminal create` and for dispatch's `agent-room.sh reserve-pane --name <task> <handle>`) → answer it yourself (you launched it): read the pane (`orca terminal read`), check the command is within the task, log it first: `agent-file.sh state add "PROMPT ANSWER <pane>: <the prompt text> | choice <c> | why <why>"`, then send the choice by its option number: `orca terminal send --terminal <handle> --text <1|2|3> --enter`. Escape caveat: with `--enter` orca makes embedded Escape bytes inert in an agent pane, so an arrow answer may not move the cursor; answer by the option number, never by an arrow. The command is outside the task, or you doubt it → do not send, tell the human
- A pane the manager did not launch (a human-direct Helper, a pane opened by hand) → tell the human at once: only a human answers its permission prompt; then add the missing allow rule or change the command. Workers, deputies and subagents never answer a prompt for another pane (the guard refuses it)
- Stall detection is the watch: each sweep reads the pane screen and the `agent_state.txt` file; 3 sweeps with neither changed = STALL. The same watch runs the housekeep timer (W8)
- Verify every launch within 2 min: seen working, never a sweep 'ok' (rules/routing.md)
- One `agent-watch.sh --all` in the background (Bash run_in_background) watches every task manager, local and on another machine: its pane and its worktree `agent_state.txt` (a report goes under `=== REPORT ===`); restart it after each wake (a follower keeps the board moving meanwhile, log `agent_watch_follow.log`; the next watch replaces it and signals what it only logged)
- A follower (detached `agent_watch.py --all --follow`) only logs and keeps the board moving, it wakes nobody and never replaces a session watch; it ends at once on a plugin update, and a wake it logged that nobody heard for 5 min (`watch_unheard_min`) goes to `.git/agent_watch_unheard.txt`: the next watch prints it as UNHEARD and the CEO board shows `unheard N`; a delivered wake never fires twice, one WATCH REMIND comes if it is still unhandled after 5 min; handled = a QUESTION:/MOCK READY answered, a DONE FAIL told, a DONE PASS whose todo line reached stage e2e or merge, got a CHECK line or is done (CLOSE CASE never reminds)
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
- After a compact or clear restart the watch with run_in_background; never start the watch with `&` (a live pid wakes no one)
- Start and resume print the `agent-watch.sh --all` command when no watch runs
- The board says `not confirmed <n>m` when a task is not watched or has been quiet
- A stall → nudge once, wait 10 min, then salvage (commit what is there) and redispatch
- Every brief says how to report, how to ask, how to report done (pass/fail) and the heartbeat
