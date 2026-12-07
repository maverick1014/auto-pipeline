---
name: design-slots
description: Choose which of the repo's own agents fills each design slot (brief, examples, mock, domain, architect). Use when the human wants their own agent in the design flow.
---
# /design-slots: the repo's own agent per design slot (requirements/phase-a-design-lane.md, Slots)

Words to the human: the Language setting. Slot names, agent names and commands stay as printed.

The 5 slots are fixed: `brief`, `examples`, `mock`, `domain`, `architect`. This skill never adds a slot. A slot left alone uses the plugin's default agent `design-<slot>`; `domain` has no default and is skipped when empty.

1. Run `${CLAUDE_PLUGIN_ROOT}/bin/agent-design-slots.sh resolve` and `${CLAUDE_PLUGIN_ROOT}/bin/agent-design-slots.sh check`. Show the 5 slots with who fills each now. A `check` line is a problem to show first (`resolve` then prints only that line). A broken key (a missing file) is cleared with `set <slot> ""` or pointed at a real agent; an unknown key such as `design.reviewer` cannot be changed by `set`: say so and delete that line from `agent_repo.conf` only with the human's OK.
2. List the repo's own agents: the files in `.claude/agents/*.md` (the name is the file name without `.md`). None → say so, stop: nothing to choose, the defaults stay (a broken key that `check` showed is still offered to be cleared).
3. Ask ONE numbered list, one question per slot (rules/human.md). Each question: the slot in one line, the options (the repo's agents, "the plugin default" or "none" for `domain`), and your recommendation first, with the reason. Recommend a repo agent only when its name or description fits the slot; else the default.
4. For each answer that is a repo agent run `${CLAUDE_PLUGIN_ROOT}/bin/agent-design-slots.sh set <slot> <agent>`. "Default" → `set <slot> ""` (removes the key). A refusal line (unknown slot, missing file) → show it as printed, change nothing else.
5. Run `resolve` again and show the result. Tell the human `agent_repo.conf` changed and is committed with the repo.
