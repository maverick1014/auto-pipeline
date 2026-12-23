# Map: scripts and commands
Read when: you need to know which script, skill or command does a job.

- Scripts cost no tokens and say what they do in their own header (the first lines of `bin/<name>`; `bin/agent-file.sh` lists every subcommand). Skills: `skills/<name>/SKILL.md`, its description names the trigger
- The ones you call most: `agent-file.sh` (the only writer of agent_*.txt: todo, state, check, checks gate, board, ask, decide, time, estimate, eta), `agent-level.sh check --base <ref>` (the blocks a diff triggers), `agent-test-run.sh` (every test run), `agent-promote.sh` (working branch to production, `--sync`), `agent-nightly.sh` (full run, release bar), `agent-cleanup.sh` (the sweep), `agent-watch.sh --all` (the watch), `agent-settings.sh` (show settings, `pane-mode`, `allow-block`), `agent-start.sh` (rules, quiz, lock)
