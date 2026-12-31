---
name: unassign-ceo
description: Remove the CEO of the machine. Run only when the human types /auto-pipeline:unassign-ceo himself.
---
# /unassign-ceo

In a cloud session nothing is registered: hand out no more work, name the sessions still running, and stop here.

On his machine: the prompt hook acts on his typed command; this skill's own show call can complete the unassign too (the PreToolUse fallback claim runs on `agent-ceo.sh show`). Run `${CLAUDE_PLUGIN_ROOT}/bin/agent-ceo.sh show`. If it shows no change, wait about 3 seconds and run it once more (the hook's waiter may still be running), then print the output to the human, nothing else. If it still shows a CEO, print what the "last attempt:" line says; if that says waiting, wait about 3 seconds more and run show once more. Never try to unassign by hand: only his typed command does, the command line refuses and the guard blocks it.
