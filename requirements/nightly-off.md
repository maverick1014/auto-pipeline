# nightly-off

Owner 2026-12-01, about the automatic nightly of this repo: "then for your own nightly auto pipeline that one can close already ya no needed anymore", then "1. i want close B" (B = the automatic once-a-night full run).

## Fix

- New repo fact `nightly_auto` in agent_repo.conf: `off` (default since nightly-default-off, owner 2026-12-22) or `on`. An unknown value counts as off, one warning line.
- `off`: the automatic nightly never starts (agent_nightly.py `due()` returns False: neither the housekeep start after `nightly_hour` nor the session-start catch-up after 24 h).
- A run started by hand or by the flow (`agent-nightly.sh --start`: batch end, release) is not affected; `--release-ok` and the publish keep needing a green run.
- `agent-nightly.sh --status` shows one line when the automatic nightly is off.
- This repo's agent_repo.conf gets `nightly_auto=off`.
- One rule line in rules/branches.md next to the `nightly_hour` line.

## Examples (tests)

- `nightly_auto=off`, after nightly_hour, last run 30 h old, no watch: `due()` is False.
- Not set or `on`: today's results (existing tests).
- `nightly_auto=off` and `--start`: the run starts.
- An unknown value: treated as `on`, with one warning line.
