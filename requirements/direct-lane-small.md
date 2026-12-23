# direct-lane-small

Owner 2026-12-23, audit page https://claude.ai/artifact/QTu5oDSjfG9SLf6VVvNrtQ, decision 1 "A direct lane for very small changes": Approve.
Proposal approved: "for a change of about 30 lines or less in 1 or 2 files, with no money, permission, guard, hook or database code, the agent that got the task edits, runs one related test, commits and pushes"; "one reviewer agent reads the whole batch at its end"; "You give up the review before each small merge".

## Change
- New lane, direct: a change of 30 lines or less in 1 or 2 files, with no money, permission, guard, hook or database code (no core_paths, no hooks/, no db paths).
- The agent that got the task (main manager included: the one exception to "managers never write product code") edits on the working branch, runs one related test (none for a rule-wording change), commits and pushes. No deputy, no merge agent, no estimate, no per-block check lines.
- BATCH REVIEW: before a publish, one launched reviewer reads every direct commit since the last release as one diff, and writes one line. The release bar refuses a publish that has direct commits with no BATCH REVIEW pass at or after the newest of them.
- A direct change that turns out bigger, or touches a forbidden path: it becomes a normal fast-lane task.
- Rule text: rules/routing.md (lane choice), rules/roles.md (the exception), rules/checks.md (BATCH REVIEW block).

## Examples
- A 5-line fix in bin/agent_board.py: direct; one related test; pushed; no check lines.
- A 10-line change in bin/agent_guard.py: not direct (guard).
- 3 files of 5 lines: not direct.
- A publish with 2 direct commits and no BATCH REVIEW: refused, naming the commits.
- A publish with BATCH REVIEW pass at the newest direct commit: allowed.
- A publish with a direct commit after the BATCH REVIEW: refused.
