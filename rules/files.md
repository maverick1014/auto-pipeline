# Repo files
Read when: you write an agent_* file, add or remove a doc, the owner gives a rule, or need which file is written and read by whom.

R3. Docs
- Allowed: requirement, test, main idea
- Nothing else
- `PRINCIPLES.md` = main idea doc
- A rule or correction the owner gives, a preference included → rule text (the plugin's PRINCIPLES.md or rules/), through a task with PR REVIEW, and the quiz when the rule changes a decision an agent makes; never only an auto memory
- Rule text reaches every agent, machine and repo that installs the plugin, and it is tested; a memory reaches only one machine's main-manager sessions
- Memory holds only personal setup facts that must not go into the public repo: machine names, local paths
- Entry files allowed: `CLAUDE.md`, `AGENTS.md` (one line, point to `bin/agent-start.sh`)
- `README.md` allowed: the picture of the tree and the flow, for people new to the repo
- `guide/` holds the pages for users (people) to read, with its own `README.md` (owner 2026-11-30)
- Config, not docs, allowed: `.claude-plugin/`, `agents/`, `skills/`, `hooks/`, `bin/`
- Rubbish: `/auto-pipeline:clean-up` (main manager) lists other docs, old state copies, finished mocks and stale agent_* lines; removes only rows the human says yes to; a product repo's real docs stay by a no
- A repo's own doc folders (repo fact `doc_folders`) are never listed; the list starts with a summary per top folder, a group over 50 rows is only summarised (`--group <folder>` prints it; `--yes all` skips it)

R4. No changelog
- Git history is the record

R5. Task files
- `agent_todo.txt` = open tasks only, always current
- Done → agent_completed.txt: date, name, what, then one `data` block written by `agent-file.sh`: repo, type, lane, mock, est, work, wait, clock, bounces, workers, files, lines, tests, adds, guess, level (old tasks only, - for new ones), typed, est0, added, built, stages, slices, by (the git user name)
- No test results in it, that is report material
- No other task tracking
- The housekeep pass never closes a todo line: it flags one whose branch is merged into the working branch or the production branch
- A stale todo line is flagged too: no worktree line, no open wait, quiet longer than the interval of W8
- Do not launch an agent to write these files: it costs tokens; `bin/agent-file.sh` writes them (the rule: PRINCIPLES.md, Never)
- Where they live (requirements/agent-files.md): every agent file is git-ignored in the main checkout
- The finished records and the estimate model, and by the setting "Team: Task files in git" the ideas and the todo, go onto the data branch (setting "Team: Data branch", default ap-data)
- The script that writes one of them commits it there and pushes it at once
- The repo value in `agent_repo.conf` wins over a member's setting
- Cloud keeps them in the tree
- A repo that still tracks them stays as before (no data branch) until `agent-file.sh files move` in the main checkout (content kept, a copy in the git folder); `files sync` merges the newest data by hand
- Kept copies (moved repo): every agent file has one in the git folder, refreshed on every write
- A missing working copy is restored from its kept copy, with one line
- A working copy changed outside the scripts: a write first saves the old kept copy under a stamped name and warns; `agent-file.sh files restore <file>` puts it back
- `files restore <file>` first saves the current working copy too, so a second restore undoes it; a name picks an older saved copy, `--list` shows them
- Saved copies older than 7 days are removed; the newest 5 per file always stay; a restore never removes one
- A shared todo: a task is worked (dispatch, stage, done, merge, approval words) only by its owner, its assignee (`todo assign`, the owner only) or, with the setting "Team: Who may take a task" anyone, its taker (`todo take`)
- `agent_completed.txt` is never deleted, trimmed or cleaned (every clean-up skips it); only on an explicit owner order

R6. Ideas file
- `agent_ideas.txt` = optional improvements outside the current task, nothing else
- A gap or should-fix that affects the result (correctness, completeness, money figures, V3 = V4 parity) → `todo add` (a task, fixed), never an idea (owner 2026-12-16)
- Agents append, keep it clean and current
- Human reviews it on his own time
- The housekeep pass removes an exact duplicate idea (the first stays) and flags suspects (an idea naming a task finished after it, or a file that is gone), never removes a suspect

R7. Worktree file
- `agent_worktree.txt` = one line per live worktree: path, task manager, module, status (working | final | idle)
- Task manager updates its own line. Deputy removes the line after cleanup
- Main manager reads it before every dispatch (W9)
- The housekeep pass removes a line whose worktree folder is gone and has no live pane; a working, final or old human-direct line (no pid field) is only flagged
- A human-direct line whose session's pid on this machine is gone is removed, with that session's files (`agent-file.sh session-end --dead`)

Files:

| File | Who writes it | Who reads it |
|---|---|---|
| `agent_todo.txt` | `agent-file.sh todo add` / `todo done` | Every agent at start |
| `agent_completed.txt` | `agent-file.sh todo done`, one data line per task | Human, `agent-file.sh time` |
| `agent_estimate.txt` | `agent-file.sh retrain`, also the daily training in the 00:00-06:00 window (`estimate-train`): first version at 30 clean tasks, then after every 10 new finished tasks | `agent-file.sh estimate` |
| `agent_ideas.txt` | `agent-file.sh idea add` | Human, on his own time |
| `agent_repo.conf` (committed, repo root) | `bin/agent-init.sh`, agents via `agent-file.sh edge add` | `agent-level.sh`, the merge gate, init |
| `agent_worktree.txt` | `agent-file.sh worktree set` / `rm` | Main manager before every dispatch |
| `agent_watch.json` (git dir, git-ignored by being there) | `agent-watch.sh --all` | `agent-watch.sh`, the board, the city (stall) |
| `agent_state.txt` | Each session: `agent-file.sh state add`; `state trim` moves old lines to `agent_state.trim-<date>.txt` (todo done, housekeep) | The same session, after a start, compaction or clear |
| `.secrets/` | Human only | Any agent, read only, never printed |

Secret files are never printed (R2). Enforced: the Bash guard (`bin/agent_secret_guard.py`, through `agent-guard.sh`) refuses a command whose stdout would carry the content of `.env`, `.env.*` (not `.env.example`, `.env.sample`, `.env.template`) or `.secrets/*`: cat, head, tail, less, more, bat, sed without `-i`, awk, grep or rg without `-c -l -L -q`, `cp` then `cat` the copy, `source` then `env`, `printenv`, `set` or `echo $VAR`, diff, xxd, od, strings. Allowed: names only (`cut -d= -f1`, `grep -o '^[A-Z_]*='`, `sed 's/=.*//'`, `awk -F= '{print $1}'`), counts and tests (`grep -c`, `-l`, `-q`, `test -f`, `ls`, `wc -l`), and a value read into a variable and used without printing (`V=$(grep '^KEY=' .env | cut -d= -f2-); psql "$V"`). To change a key in a copy, use `bin/agent-secret.sh env-copy <src> <dst> [--set KEY=VALUE]... [--unset KEY]`: it prints only "env-copy: <dst> written, N keys changed" and keeps mode 600. Known limit: the guard reads the command text only. It cannot see a script file that prints a secret, a recursive `grep -r` over a folder that holds a `.env`, or the Read tool; those stay a rule for the agent.
