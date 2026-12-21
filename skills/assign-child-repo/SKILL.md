---
name: assign-child-repo
description: Make another repo a child of this one, or undo it. Run in the parent repo when the human asks to make a repo its child (or to remove one).
---
# /assign-child-repo

Run in the parent repo: `${CLAUDE_PLUGIN_ROOT}/bin/agent-child-repo.sh <repo-name>`. To undo: `${CLAUDE_PLUGIN_ROOT}/bin/agent-child-repo.sh --remove <repo-name>`.

Print the output to the human, nothing else. A refusal line goes to him as it is. Never edit `agent_repo.conf` by hand for this.
