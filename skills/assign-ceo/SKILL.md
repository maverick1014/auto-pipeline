---
name: assign-ceo
description: Make this session the CEO of the machine, or in a cloud session the one chat that hands work to every listed repo. Run only when the human types it himself; in a cloud session his plain words count too.
---
# /assign-ceo

In a cloud session (`CLAUDE_CODE_REMOTE=true`): a session whose first message has `CEO ORDER` in its first line is never the CEO: say so and stop. Else run `${CLAUDE_PLUGIN_ROOT}/bin/agent-ceo.sh show` once and print its output. When it names more than one repo with a list, ask him that question first. When it starts with `CLOUD CEO`, this chat is the CEO in the cloud: read `rules/ceo.md`, section "In the cloud", follow it, and stop here. The rest of this page is for the owner's own machine.

On his machine: the prompt hook acts on his typed command; this skill's own show call can complete the assign too (the PreToolUse fallback claim runs on `agent-ceo.sh show`). Run `${CLAUDE_PLUGIN_ROOT}/bin/agent-ceo.sh show`. If it shows no change, wait about 3 seconds and run it once more (the hook's waiter may still be running), then print the output to the human, nothing else. If it still shows no CEO, print what the "last attempt:" line says; if that says waiting, wait about 3 seconds more and run show once more. Never try to assign by hand: only his typed command assigns, the command line refuses and the guard blocks it.

After a CEO restart the owner types /auto-pipeline:assign-ceo again.

When the output (or the start text) has a `CEO WATCH:` line, run that command with Bash run_in_background; after it exits on an event and you handled it, run it again.
