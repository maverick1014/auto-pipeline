# tell-send: tell finds its pane by handle and judges by the ACK (B11, slice 2 of watch-tell)

Owner approved the batch 2026-11-30. Ideas 38-41, 48, 50 (agent_ideas.txt). Slice 1 = B10 (watch-tell, the watch).
Rows T1-T2 of requirements/watch-tell.md, refined here. Code: `bin/agent_watch.py` (tell_*). The output lines
`TELL OK <task> <sha8>` / `TELL FAIL <task> <sha8>: <reason>` and the stderr line `tell: no pane for ...` stay.

## T1 find the pane by handle, not only by title

- The TM pane of a task is looked for in this order: (1) a LAUNCH `tm-pane` record of the task whose pane is
  still there (read answers, status running), whatever its pid says; (2) the old lookup (live-pid record, title
  "Task Manager", the one Claude pane); (3) the terminals of the worktree path: the pane whose handle is in a LAUNCH
  record, else the only terminal left that is not a shell pane. An `orphaned` terminal that is `connected` counts
  (a pane list entry with `connected: false` never does).
- The machine of a task whose folder is not here: the live-pid record, else the target's machine, else the machine
  of a LAUNCH `tm-pane` record whose pane is there.
- tell always prints a result line on stdout: a failed lookup prints `TELL FAIL <task> <sha8>: no pane (<why>)`
  and keeps the stderr line `tell: no pane for <task>: <why>`; any error inside tell prints
  `TELL FAIL <task> <sha8>: <error>` (never a silent exit).

## T2 send only into an idle pane, retry once, judge by the ACK

- A pointer is sent only when the pane is idle: `terminal wait --for tui-idle` answered AND the screen shows the input
  prompt with no `esc to interrupt`. The wait is 60 s in TOTAL across both attempts (env AGENT_TELL_IDLE_S, tests
  only; no second full wait after a timeout). A timeout is never followed by a send.
- Two attempts at most (the retry). Before the retry: the pointer already on the screen, or the ACK below, ends tell
  with OK (no second pointer).
- Delivery = the pointer line on the screen OR a line `ACK <sha8>` (that exact sha) after the LAST
  `END TELL <sha8>` in the task's agent_state.txt (local read, remote through its shell pane under the lock). A plain
  STAGE line, an ACK without the sha, an ACK of another sha, or any line before the last block never counts (the
  same message told again has the same sha). The task manager writes `ACK <sha8>` when it reads the block
  (rules/watch.md). After the last send tell waits up to 20 s more (env AGENT_TELL_ACK_S, tests only) for that
  line before it says FAIL, so a screen miss is no false FAIL.
- FAIL reasons: `pane not idle after <n>s (block is in the file)` (nothing was sent; n = the time really waited),
  `pointer not seen (block is in the file)` (sent, no sign), `file check` (as today).
- Step 3 of T1 (the only non-shell terminal) takes a pane only if its status is running AND its screen shows the
  Claude Code input box (two lines of `─`); an exited or non-Claude pane is skipped: `no pane`, never `not idle`.

### Examples (tests/test_agent_tell_send.py, the fake orca)
1. LAUNCH record with a dead pid, its pane alive: tell sends to it, TELL OK.
2. No LAUNCH record, one untitled terminal of the worktree, orphaned and connected: TELL OK to it.
3. The same terminal with `connected: false`: TELL FAIL (no pane) on stdout and the stderr line.
4. A pane that never gets idle (tui-idle times out): no send, `TELL FAIL ... pane not idle`; the wait is one total.
5. A pane that shows `esc to interrupt` and no prompt: no send, FAIL.
6. Screen shows no pointer (drop) but `ACK <sha8>` follows the block in the file: TELL OK, one send; remote too.
7. An unrelated STAGE line, or `ACK <other sha>`: not delivered, FAIL after two sends.
8. Lost twice, no ACK: `TELL FAIL ... pointer not seen (block is in the file)`, two sends.
9. An ACK line written before the block (older) does not count.
10. The same message told twice, `ACK <sha8>` and STAGE between the blocks, the second pane busy or the pointer dropped: FAIL.
11. The only terminal is exited, or running but not Claude Code: `no pane`.
