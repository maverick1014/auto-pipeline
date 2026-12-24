---
name: allocate
description: Ask where a job goes (this machine, another remote machine, or the queue). Use before every dispatch, task manager launch, test batch or merge.
---
# /allocate: the queue waiter (rules/resources.md W7, requirements/machine-pool.md)

Run `${CLAUDE_PLUGIN_ROOT}/bin/agent-allocate.sh <job kind> --repo <repo path> [--mb <MB the job needs>]`. It prints one line: `<machine|local|queue> <reason>`. Job kinds: test, fullrun, task, merge, e2e, local.

- `local`: run it here. With no other remote machines it answers at once and calls nothing remote.
- `<machine>`: another remote machine (the entry as typed; orca takes the bare name, without `orca:`) that holds the repo and has the most room. Send ONE session there; it runs its deputies as subagents (each in its own worktree). A batch of small tasks for that machine goes in that one session. A separate pane per small task only for a stated reason.
- `queue`: no machine has room. The job waits on the board; ask again when room appears.
- Browser E2E, repos in "Load: Repos that stay on this machine", and anything pinned to local always answer `local`.

`${CLAUDE_PLUGIN_ROOT}/bin/agent-allocate.sh --list` shows this machine and each other remote machine: its route (orca, ssh, orca+ssh, none), which one answers now, repos found there and size (cores, RAM, disk). Read only. The machines are set in /plugin -> Installed -> auto-pipeline -> Configure -> Load: Other remote machines (Auto job allocation) (comma separated: `<name>` = Orca, else the ssh host of the same machine; `ssh:<alias>` = ssh only; `orca:<name>` = Orca only).
