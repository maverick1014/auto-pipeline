---
name: assign-ceo
description: Make this session the CEO of the machine. Run only when the human types /auto-pipeline:assign-ceo himself.
---
# /assign-ceo

Run `${CLAUDE_PLUGIN_ROOT}/bin/agent-ceo.sh assign` and print its output to the human, nothing else.

After a CEO restart the owner types /auto-pipeline:assign-ceo again.
