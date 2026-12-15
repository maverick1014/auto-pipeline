---
name: unassign-ceo
description: Remove the CEO of the machine. Run only when the human types /auto-pipeline:unassign-ceo himself.
---
# /unassign-ceo

The prompt hook already acted on his typed command. Run `${CLAUDE_PLUGIN_ROOT}/bin/agent-ceo.sh show` and print its output to the human, nothing else.

If it still shows a CEO, say the prompt hook did not see the command. Never try to unassign by hand: only the hook does, the command line refuses and the guard blocks it.
