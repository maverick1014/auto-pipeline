---
name: update
description: Update the auto-pipeline plugin in one command: pull the new version, reload this session, confirm the version. Run only when the human types /auto-pipeline:update himself. Optional argument `all` (CEO or main manager only) also reloads the other live sessions still on the old version.
argument-hint: "[all]"
---
# /update: pull the new plugin version, reload, confirm

Run `${CLAUDE_PLUGIN_ROOT}/bin/agent-update.sh` (add `all` when the human typed `all`). Print its output to the human as it is, nothing else added. The script does the mechanical part: `claude plugin marketplace update auto-pipeline`, `claude plugin update auto-pipeline@auto-pipeline`, the line `auto-pipeline <old> -> <new>` (or `already newest <v>`), then the reload: in an Orca pane `agent-reload.sh self` types /reload-plugins at the next idle point; outside Orca it prints `not in Orca: type /reload-plugins`, the step the human types.

A line that starts with `UPDATE FAILED` names the cause and the fix: tell the human that line, do not work around it by hand. Never hide a failed step.

`all` is for the CEO or a main manager only; the script checks the role before it updates or reloads anything. It finds the other live sessions from Claude Code's own session files (a dead pid or a reused pid does not count) and reads each one's running plugin version, an unknown one counts as old. The CEO sees every session on the machine and updates the user scope and the project scopes of its ceo_repos; a main manager sees only the sessions under its repo and worktrees. It reloads the old Orca ones and names the others with the step to type. A session it could not read is named with its cause, never skipped. A task manager or Helper: refuse in one line, run nothing.
