---
name: assign-ceo
description: Make this session the CEO of the machine. Run only when the human types /auto-pipeline:assign-ceo himself.
---
# /assign-ceo

The prompt hook already acted on his typed command. Run `${CLAUDE_PLUGIN_ROOT}/bin/agent-ceo.sh show`. If it shows no change, wait about 3 seconds and run it once more (the hook's waiter may still be running), then print the output to the human, nothing else. A "last attempt:" line says why the hook refused; if it says waiting, wait about 3 seconds more and run show once more.

If it shows no CEO, say the prompt hook did not see the command. Never try to assign by hand: only the hook assigns, the command line refuses and the guard blocks it.

After a CEO restart the owner types /auto-pipeline:assign-ceo again.
