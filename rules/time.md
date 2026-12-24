# Time
Read when: you estimate a task, write a TIME line or answer a time question.

## W11. Time
- Every task gets an estimate in minutes before dispatch, on its todo line: write your own guess first, then `agent-file.sh estimate ... --guess <m>`; est and guess both go on the line (`todo add ... --guess <m>`). `time` then `estimate` before a new estimate. The tool prints one p50 (the median): say "about p50", one number, never a second one and never plus or minus fixed minutes
- Estimate = agent work only. Waiting is never work, never inside the tail or a forecast (owner 2026-11-26): mock gate, owner question, owner review, hold, queue, suite run
- Every done report has one line `TIME: est <n>m, actual <n>m, wait <n>m`; actual = agent work only. Done = merged and cleaned; `todo done` measures the work itself; the main manager passes the other facts. Work over 2x the estimate → say it in the report, never silent. Time comes from `date`, never guessed
- Scope grows → re-estimate on the record: `todo est <task> +<m>` (the first estimate stays as est0)
- A time question from the human → a duration AND a clock time, and when he is needed next: `agent-file.sh eta` (the board's Done by, one p50 time)
