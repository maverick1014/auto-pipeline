# claims-race-fix

Red release run (0.50.0, 5a1f668): tests/test_agent_checks.py TestApprovalPromptKey.test_two_runs_at_once_keep_both_claims
failed 1 in 24 when 8 copies ran in parallel: exit codes [1, 0] instead of [0, 0].

## Cause

Two `todo target <t> production ...` processes at once. The claim flock in claim_approval is fine (it holds). The race
is in the writes that come after it, which had no lock:

- `Todo.set` wrote to one shared temp file `agent_todo.txt.tmp`, then `os.replace`d it. Writer 1 replaces the file;
  writer 2, which wrote the same temp name, then finds it gone: `FileNotFoundError` at `os.replace`, exit 1. That is
  the `[1, 0]`.
- `Todo.set` also wrote back the lines it read at start-up, so two writers could silently lose the other's line.
- `store_words`, `record_blocks` and `task-end` read, changed and saved their JSON files with no lock (a lost update).

Evidence: two processes calling `Todo.set` at one instant (barrier) on the old code fail with the above traceback every
time (150 of 150); on the fixed code 0 of 150. The test now captures stdout and stderr of both processes in its
assertion message.

## Fix

- `file_lock(root, name)`: a waiting exclusive flock on `<git common dir>/<name>.lock`.
- `Todo.set` takes it, re-reads the todo file under it, changes its line, writes a per-pid temp file, replaces.
- `store_words`, `record_blocks`, `task-end` do their read-modify-write under their own lock.
- Two owner approvals at the same moment now both succeed (one waits for the other); no refusal is added.

## Examples (tests)

- two real `todo target` processes at once: both exit 0, two claims (existing test, output in the message).
- two `Todo.set` at the same instant on two lines: both exit 0, both lines changed (new; fails on the old code 5 of 5).
- a todo line dropped between the first read and the write, or an empty file: Todo.set refuses with one line, file untouched.
- a held lock: the wait ends after LOCK_WAIT (30 s) with a one-line refusal naming the lock file.
- file_lock covers the Python writers only; the shell and agent_share writers of agent_todo.txt are a follow-up task.
