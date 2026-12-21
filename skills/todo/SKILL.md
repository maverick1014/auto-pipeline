---
name: todo
description: Show the todo board: one table of every open task, wait on the owner, owner to-do and parked question, then the decide section. Use when the human asks for the todo.
---
# /todo — show the board (rules/board.md W14)

Words to the human: the Language setting. A spawned worker, deputy or reviewer never runs this: do nothing.

1. Your role, from the `YOU:` line of your start text:
   - main manager (`<repo> Manager`): the board of the whole repo, `BOARD=""`; it also shows each child repo's rows, marked `[<child>]`.
   - task manager, or a human-direct Helper, or a session with no live main manager: the board of your own task and its workers only, `BOARD=" --self"`.
2. Run this one command from the project folder, nothing else (no agent, no other file read):
   `${CLAUDE_PLUGIN_ROOT}/bin/agent-file.sh board$BOARD`
3. Show its output as printed: the table, every row, nothing added, dropped or changed, then its note lines.
   It is the short board: task, what, status with its percent, one done-by time. Add ` --full` (all 10 columns) only when the human asks for detail.
4. Then the you-need-to-do section: run `agent-file.sh youdo ["<action>" ...]` (an action only the human can do, with where and the exact text; none given prints 无 / none) and paste its output (items come out as `**TD1.**`, `**TD2.**`). Then the decide section: run `agent-file.sh decide` and paste its output (heading in the Language setting, every open question by its own bold number: the question, each option on its own indented line, the recommendation with its reason last; H3). A new question for the owner is filed first with `agent-file.sh ask "<question>" [--opt "A ..." --opt "B ..."] --rec "<choice>" --why "<reason>"`; rows already in the board (waits, parked questions) are not asked a second time.
