# release-changed-tests-bar

Owner 2026-12-23, for every plugin user: "actually for publish no need to do full suit ya, just ensure all of the changes part test is pass will do." He accepts the rare risk to save time.

## Change

- New repo fact `release_full_run` in agent_repo.conf: `off` (default) or `on`.
- `off`: a publish (`agent-promote.sh`, and `agent-nightly.sh --release-ok`) needs no full run. Every task merged into the working branch since the production branch (`Merge <task> (W8)`) has a RELATED TESTS pass at its merged head in the gate record (a docs-only task needs none). A commit that belongs to no task and is not docs-only has its related tests run once (`agent_level.py check --base <production>`), green. Red or a failed task record blocks.
- One line: `release: no full run (release_full_run=off): <n> tasks with related tests green[, <m> direct commits tested]`.
- `on`: as before (a green full run on the tip, or `--skip-full-run-quote`).

## Examples

- off, every task gated: the publish goes with no nightly.
- off, a direct code commit: its related tests run once; green publishes, red refuses.
- off, a direct docs-only commit: nothing runs.
- off, a task whose last RELATED TESTS line is a fail: refused.
- on: the publish needs the nightly as today.
