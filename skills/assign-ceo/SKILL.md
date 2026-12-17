---
name: assign-ceo
description: Make this session the CEO of the machine. Run only when the human types /auto-pipeline:assign-ceo himself.
---
# /assign-ceo

The prompt hook acts on his typed command; this skill's own show call can complete the assign too (the PreToolUse fallback claim runs on `agent-ceo.sh show`). Run `${CLAUDE_PLUGIN_ROOT}/bin/agent-ceo.sh show`. If it shows no change, wait about 3 seconds and run it once more (the hook's waiter may still be running), then print the output to the human, nothing else. If it still shows no CEO, print what the "last attempt:" line says; if that says waiting, wait about 3 seconds more and run show once more. Never try to assign by hand: only his typed command assigns, the command line refuses and the guard blocks it.

After a CEO restart the owner types /auto-pipeline:assign-ceo again.

When the output (or the start text) has a `CEO WATCH:` line, run that command with Bash run_in_background; after it exits on an event and you handled it, run it again.
