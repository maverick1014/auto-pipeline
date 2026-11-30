# checks-cleanup: the sweep leaves the data branch alone; `check` records the net blocks

Owner, 2026-11-30: approved the batch (B8, B9).

## B8: the sweep and the data branch

`bin/agent-cleanup.sh` (agent_cleanup.py) listed the data branch (setting `Team: Data branch`, repo value `data_branch` in agent_repo.conf, default `ap-data`) as "unmerged: merge it into the working branch, or remove it by hand" on every run. It has its own history and is never merged or removed.

Rule: `leave_alone` also returns True for the configured data branch (agent_share.branch(root): the repo value, else the setting, else ap-data; local or origin). The working and production branches were already skipped and stay so.

Examples:
- A pushed `ap-data` with its own commit: the list and `--apply` print no row for it; it stays local and on origin.
- `data_branch=my-data` in agent_repo.conf: `my-data` is skipped, and `ap-data` (no longer the data branch) is not special.
- Any other unmerged branch is still listed.

## B9: `agent-file.sh check` and the net blocks

`agent_blocks.NET` holds NIGHTLY RUN, RELEASE RUN and RELEASE SMOKE. They are no gate blocks, so `check` refused them ("unknown block"), and a release smoke could never be recorded.

Decision (default): `check` accepts all three net blocks, because each has a result somebody records (the nightly run, the release run, the release smoke). They are never added to a task's plan: `block_names()` (the table the gate, `todo checks` and agent-level use) stays as is, so `todo checks` still refuses them. A recorded line is read back like any CHECK line.

Examples:
- `check <task> "RELEASE SMOKE" pass --by x --evidence y` writes `CHECK <task> RELEASE SMOKE: pass | by x | ...`.
- `check <task> "LOOKED" pass ...` is still refused (unknown block).
- `todo checks <task> "RELEASE SMOKE"` is still refused.
