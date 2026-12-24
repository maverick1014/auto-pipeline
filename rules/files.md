# Repo files
Read when: you write an agent_* file, add or remove a doc, or the owner gives a rule.

## R3. Docs
- Allowed docs: requirement, test, main idea (`PRINCIPLES.md`); entry files `CLAUDE.md` and `AGENTS.md` (one line pointing to `bin/agent-start.sh`); `README.md` (the tree and the flow for newcomers); `guide/` (pages for people, own README); config folders `.claude-plugin/`, `agents/`, `skills/`, `hooks/`, `bin/`. Nothing else
- A rule or correction the owner gives, a preference included → rule text (PRINCIPLES.md or rules/), through a task with PR REVIEW, and the quiz when it changes a decision an agent makes; never only an auto memory. Rule text reaches every agent, machine and repo and is tested; a memory reaches one machine's main-manager sessions. Memory holds only personal setup facts that must not go into the public repo (machine names, local paths)
- Rubbish: `/auto-pipeline:clean-up` lists other docs, old state copies, finished mocks and stale agent_* lines and removes only rows the human says yes to. Only docs the plugin wrote (agent_ names) are offered; every other doc is the repo's own and kept (in doubt, keep; repo facts `kept_docs`, `doc_folders`)

## R4. No changelog
- Git history is the record

## R5. Task files
- `agent_todo.txt` = open tasks only, always current. Done → `agent_completed.txt` (one `data` line written by `agent-file.sh todo done`, no test results). No other task tracking. Never launch an agent to write these files: `bin/agent-file.sh` does
- `agent_completed.txt` is never deleted, trimmed or cleaned; only an explicit owner order does
- The housekeep pass never closes a todo line: it flags one whose branch is merged, and one gone stale (no worktree line, no open wait, quiet longer than the interval of W8)
- Finished records, the estimate model and (setting "Team: Task files in git") ideas and todo go to the data branch (`ap-data`), written and pushed by the script; the repo value in `agent_repo.conf` wins over a member's setting. A hand-changed working copy: the next write saves the old copy and warns; `agent-file.sh files restore <file>` puts it back. A shared todo task is worked only by its owner, assignee or taker (`todo assign`, `todo take`)

## R6. Ideas file
- `agent_ideas.txt` = optional improvements outside the current task, nothing else. A gap or should-fix that affects the result (correctness, completeness, money figures, V3 = V4 parity) → `todo add`, never an idea
- Agents append and keep it clean; the human reviews it on his own time; housekeep removes exact duplicates and flags suspects, never removes a suspect

## R7. Worktree file
- `agent_worktree.txt` = one line per live worktree: path, task manager, module, status (working | final | idle). The task manager updates its own line, the deputy removes it after cleanup, the main manager reads it before every dispatch (W9). Housekeep removes a line whose folder is gone and has no live pane; other old lines are only flagged

## Secrets
- `.secrets/`, `.env`, `.env.*` (not `.env.example`): agents may write or copy them on the owner's order or when the task needs it; never print a value, never commit one, never send one to an outside service. Read a value into a variable (`V=$(grep '^KEY=' .env | cut -d= -f2-)`, use `"$V"`), list names with `cut -d= -f1`, copy with changed keys with `agent-secret.sh env-copy <src> <dst> --set KEY=VALUE`
