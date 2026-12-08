# estimate-clock: queue time is wait, not work; suspect rows stay out of the estimator

Owner 2026-12-08 (main chat), "1. ok" to: "要不要开一个任务修数据？内容是：每个任务从自己的开始时间计时；工时超过 8 小时、又没有等待记录的，在 `todo done` 时提示。建议：做。" (Open a task to fix the data: each task timed from its own start; work over 8 hours with no wait recorded gets a warning at `todo done`. Recommendation: do it.) "2. ok" to: per-slice estimates for tasks over 30 minutes wait for this task and a retrain, then the numbers decide. This doc writes down item 1; the cause below is what "its own start" means in the code.

## The case (read-only audit 2026-12-08: 9 repos, 566 finished tasks)

- v4-plus 2026-12-01: 11 fast-lane tasks were built in 1-39 min (`built=`), then each sat 84-111 min in stage `e2e` while the main manager reviewed them one after another. Each got work 111-129 min against est 8-32 min.
- Every repo, fast lane, stage `e2e`: median 7 min, p90 48 min, max 855 min. Full lane, stage `report` (DONE PASS waiting for the main manager): median 14 min, p90 151 min.
- event-shiyawase FR-113..116: 4 tasks closed together, each work 413 min, wait 0; their mocks waited for the owner's yes with no wait recorded.
- home-shiyawase raccbook-play-production: est 15 min, work 30123 min, wait 0 (store review). Training already drops it (`MAX_CLOCK`); the record keeps the wrong number.
- Cause: waiting in a queue for one agent (the main manager) counts as work. A task's clock never stops while it waits its turn.

## The rule

1. **Report stage is a wait.** `todo stage <t> report` opens a wait of kind `review` with who `main manager` (note "builder done, waiting for pick-up"). The task's next `todo stage` (any stage), `todo done` or `todo drop` closes it. A wait already open on that line stays as it is; no second wait is opened.
2. **One fast-lane review at a time.** `todo stage <t> e2e` on a small line while another small line of this repo is in stage `e2e` or waits in that queue: the new line gets a `queue` wait `--after <the last line in that queue>` (note "review queue"). Leaving `e2e` (any new stage, `todo done`, `todo drop`) closes the queue wait of the line queued after it, and only that one. Big lines are not changed: their reviewer and check deputy are separate agents that run side by side.
3. **Warning at todo done.** Work over 480 min with wait 0 or none: one stderr line `todo done: warning: <name> work <n>m with no wait recorded; a wait not recorded? fix: agent-file.sh backfill <name> --wait <m> --force`. The line still moves, exit 0.
4. **Estimator skips suspect rows** (training, backtest scoring and measures, for this repo's and other repos' rows; nothing is written into another repo):
   - (a) no wait: work over 480 and wait 0 or "-";
   - (b) shared clock: one of 3 or more rows of the same repo and date whose work is 60 or more and within 3 min of each other.
   - `backtest` prints one more line: `suspect rows skipped: <n> (no wait <a>, shared clock <b>)`.
   - The numbers 480, 3 rows, 60 and 3 min go into `agent_conf.py` next to `estimate_big_min`. They are not hard-coded in `agent_estimate.py`.
5. **Docs:**
   - The `agent-file.sh` header (todo stage, todo done) says the new behaviour.
   - `rules/time.md` gets one line: "Queue time (the report stage, a second fast-lane review) is wait, not work; the tool records it by itself".

## Examples (EXAMPLES TEST)

| # | Given | Expected |
|---|---|---|
| 1 | small A: brief 10:00, report 10:20, e2e 10:50, merge 11:00, done 11:02 | work 32, wait 30 |
| 2 | small A and B both report 10:20; A e2e 10:30; B e2e 10:31; A merge 10:45; B merge 10:55, done 10:56 | B: wait 10:20-10:31 review (11) + 10:31-10:45 queue after A (14) = 25; B work = its brief time + 11 |
| 3 | small A, B, C enter e2e at 10:30, 10:31, 10:32 | B waits after A, C waits after B; A leaves e2e → only B's wait closes |
| 4 | big X and big Y both in e2e at the same time | no queue wait on either |
| 5 | report stage while a `question` wait is open | the question wait stays; no review wait is added |
| 6 | todo done with work 500, wait 0 | the warning line, the line moves, exit 0 |
| 7 | todo done with work 500, wait 20 | no warning |
| 8 | estimator: 3 rows of one repo and date, work 111, 113, 114 | all 3 skipped (shared clock) |
| 9 | 2 such rows, or 3 rows with work 59, 59, 59 | kept |
| 10 | a row with work 600 and wait "-" | skipped (no wait) |
| 11 | a row with work 600 and wait 30 | kept |

## Out of scope

- Editing or backfilling another repo's `agent_completed.txt`.
- Per-slice estimates. That is the follow-up, decided after this merges and the estimator retrains.
- A mock wait that a manager never records (the event-shiyawase case). Rules 3 and 4 catch its data. Recording it stays the manager's duty.

## Blocks

PR REVIEW, EXAMPLES TEST, REAL DATA COUNT (read only: how many rows of the 9 repos' files rule 4 skips, and how the backtest median error and "within 30%" move with them skipped). The tool adds its own blocks from the diff.
