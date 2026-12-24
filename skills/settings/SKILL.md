---
name: settings
description: Show the current auto-pipeline settings as a table, or change one the owner asks for (agent-settings.sh set). Use when the human asks what a setting is or how to change one. No skill is needed to change one in plain conversation.
---
# /settings: show or change the settings

Words to the human: the Language setting. Keys and values stay as printed.

## Show

Run `${CLAUDE_PLUGIN_ROOT}/bin/agent-settings.sh` and show its Markdown table as printed (Group, Setting, Value, What it does; a * marks a value that is not the default). In a repo, then run `${CLAUDE_PLUGIN_ROOT}/bin/agent-settings.sh branches` and show its lines as printed (the repo's prerelease and deploy branch, set in `agent_repo.conf`). Then run `${CLAUDE_PLUGIN_ROOT}/bin/agent-settings.sh prod-db` and show its lines as printed: the production DB setting (checkboxes Create / Read / Update / Delete, default none). It prints a table only when this repo has production DB access, else one line saying it is not shown; it names the repo fact it used. Nothing else.

## Change

A setting changes when the owner asks for it or approves it in plain conversation, in any session (no skill needed). Run `${CLAUDE_PLUGIN_ROOT}/bin/agent-settings.sh set <key|title> <value> --owner-quote "<his exact words>" [--means "<what>"]` (the key, or the title without its group, any case). His words are verified like any owner approval (a short answer needs `--question "<the question it answered>"`). It prints one line, `set: <Title>: <old> -> <new> (takes effect at the next session start)`, or one refusal line (unknown setting with the 3 closest titles, bad value with the reason, words not verified, configure failure): show it and stop. Never change a setting on your own idea, and never edit a settings file by hand. The owner can still use /plugin -> Installed -> auto-pipeline -> Configure.

The production DB ticks change only through init: `${CLAUDE_PLUGIN_ROOT}/bin/agent-init.sh --user-settings yes --prod-db <create,read,update,delete|none>`, after the human picked the verbs (init-user-settings).
