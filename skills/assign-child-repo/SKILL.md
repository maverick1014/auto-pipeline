---
name: assign-child-repo
description: Make another repo a child of this one, or undo it. Run in the parent repo when the human asks to make a repo its child (or to remove one).
---
# /assign-child-repo

Run in the parent repo: `${CLAUDE_PLUGIN_ROOT}/bin/agent-child-repo.sh <repo-name>`. To undo: `${CLAUDE_PLUGIN_ROOT}/bin/agent-child-repo.sh --remove <repo-name>`.

Print the output to the human, nothing else. A refusal line goes to him as it is. Never edit `agent_repo.conf` by hand for this. A `child facts empty in <child>: ...` line names the child facts still empty (core_paths, build_cmd, related_cmd, api_paths): the child's main manager fills them in the child's `agent_repo.conf` (nothing is seeded here).
