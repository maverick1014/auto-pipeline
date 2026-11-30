# watch-tell: the watch keeps running, answered lines stay quiet; tell finds its pane and judges by the ACK

Owner approved the batch 2026-11-30. Ideas: 5, 11, 32, 38-41, 48, 50, 52, 53 (agent_ideas.txt).
Slice 1 = B10 (the watch, `bin/agent_watch.py`). Slice 2 = B11 (`agent-file.sh tell`) is a second deputy.

## B10 the watch

- **W1 follow after a signal (idea 52).** `agent-watch.sh --all` still prints the signal and exits 0, because
  the exit is what wakes the main manager. Before it exits, a watch of the main manager (no AGENT_ROLE, a live
  main-manager lock) starts a follower: `agent_watch.py --all --follow`, detached, its lines go to
  `<git dir>/agent_watch_follow.log`. The follower keeps the board moving (stage and beat carry, stall, housekeep)
  while nobody restarts the watch. It never advances the reported signal position in the status file, so the
  watch the main manager starts next signals every line the follower only logged (never missed). A line the
  follower logged is logged once (never repeated). A newer `--all` watch replaces the follower (R9 as today,
  and the follower skips the replace step itself). The follower ends at its `--max` (default 20 sweeps) or when
  it is replaced.
- **W2 answered lines stay quiet (idea 53).** A MOCK READY or QUESTION: line that a later line answers
  (`ANSWER:`, `TELL <8 hex>`, `ACK ...`, `mock yes ...`; on a remote machine only ANSWER: and TELL: the one awk command has no room for more) is not signalled when the watch first sees it,
  after a restart or on a remote machine (`FSIG` waiting 0). A DONE line is never skipped this way.
- **W3 a second DONE PASS (idea 32).** A new DONE PASS line (after a fix order, the todo stage already e2e) is
  signalled like the first. A stamped line (`[<date>] DONE PASS ...`) differs in its first 100 chars, so it wakes.
- **W4 a live pane counts (idea 11).** A LAUNCH tm-pane record counts while its pid lives OR its pane lives
  (the pane reads as running on its machine). After a main-manager restart (launcher pid dead) the task manager
  stays located and watched.

### Examples
1. MOCK READY then `ACK mock yes` in the file, no saved signals: no WATCH SIGNAL.
2. MOCK READY, `ANSWER:` later, a restart with an old status: no WATCH SIGNAL; a new DONE PASS after it: one.
3. Remote task: awk answer with waiting 0 and last line MOCK READY: no signal.
4. First DONE PASS signalled, a TELL fix order, todo stage e2e, a second `[stamp] DONE PASS`: one signal.
5. LAUNCH tm-pane with a dead pid but a running pane: the task is watched (no "no task manager pane").
6. A signal of a main-manager watch: the follower starts, logs the next signal, the status file keeps the
   reported position; the next watch signals that line.

## B11 tell (slice 2, not in this branch)

- **T1 find the pane by handle/session, not only by title** (ideas 48, 50): an orphaned but connected pane
  counts; the LAUNCH handle and the worktree path match; tell always prints TELL OK or FAIL.
- **T2 send only into an idle pane, retry once, judge by the TM's ACK/STAGE line** (ideas 38-41): no send after
  a tui-idle timeout; a screen miss is no FAIL when the receiver's ACK/STAGE line for the sha is in its file.
