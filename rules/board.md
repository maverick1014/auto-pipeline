# Todo board
Read when: the human asks for the todo board, or you record a wait, a stage, a parked question or an OWNER TODO line.

## W14. Todo board
- The human runs `/auto-pipeline:todo`: print `bin/agent-file.sh board` as printed, every row, then the decide section (H3). Main manager: the whole repo; task manager or Helper: `board --self`; subagents never. `board --full` only when he asks for detail
- Record as it happens: `todo wait <name> on <kind> ["<note>"] [--who <name>] [--after <task>]|off` at every mock check, owner question, owner review, hold and queue; `todo stage <name> <stage> [i/m]` at each step boundary; `todo where` at dispatch; `park add` for a parked question; OWNER TODO lines with `state add`, closed with `owner-todo done`
- Times come from the files, never guessed. The todo line comes before any agent: the guard refuses a main manager launch that names no open todo task (setting "Rules: Todo before agent")
