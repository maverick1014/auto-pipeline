---
name: settings
description: Show the current auto-pipeline settings in a short table. Use when the human asks what a setting is or how to change one.
---
# /settings: show the settings

Words to the human: the Language setting. Keys and values stay as printed.

## Show

Run `${CLAUDE_PLUGIN_ROOT}/bin/agent-settings.sh` and show its table as printed. In a repo, then run `${CLAUDE_PLUGIN_ROOT}/bin/agent-settings.sh branches` and show its lines as printed (the repo's prerelease and deploy branch, set in `agent_repo.conf`). Then run `${CLAUDE_PLUGIN_ROOT}/bin/agent-settings.sh prod-db` and show its lines as printed: the production DB setting (checkboxes Create / Read / Update / Delete, default none). It prints a table only when this repo has production DB access, else one line saying it is not shown; it names the repo fact it used. Nothing else.

## Change

This skill never changes a setting. Settings live only in Claude Code (the production DB ticks are set by init, below). To change one, tell the human:

change: /plugin -> Installed -> auto-pipeline -> Configure

A change reaches hooks and new agents at the next session start. Never edit a settings file by hand.

The production DB ticks change only through init: `${CLAUDE_PLUGIN_ROOT}/bin/agent-init.sh --user-settings yes --prod-db <create,read,update,delete|none>`, after the human picked the verbs (init-user-settings).
