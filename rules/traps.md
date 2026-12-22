# Known traps
Read when: a push is denied, a pane launch is refused, a cross-session message is held, a pane send is cut or lost, you look for another agent's pane, read a terminal, work on Linux outside Orca, the screen is locked, the start text shows MODE MISMATCH or STALE PLUGIN, or you need a value from a .env or .secrets file.

W16. Known traps
- A push to the working branch denied by the auto-mode classifier → never retry or work around
- Hand the owner one `! git push ...` line, or ask for an allow rule (init prints `Bash(git push origin <working branch>)` as optional)
- A cross-session message held because permission modes differ → say so, ask the owner to click Deliver, never type it into the pane
- MODE MISMATCH line at start (this session's mode differs from the Permission mode setting) → tell the owner once, plainly; never change a mode, never skip the approval
- A pane launch refused by the auto-mode classifier → never retry with a higher mode or another route; launch with the mode `agent-settings.sh pane-mode` prints and tell the owner in one line
- Remote Orca pane: a long `terminal send` (~4 KB) arrives cut → write the brief into the worktree's `agent_state.txt` in chunks, send a one-line pointer
- A pane that died after idle compaction is resumed by name (`claude --resume '<task> Task Manager'`), never by `--continue` (several panes share a folder)
- Find another agent's pane with `orca worktree ps --json`, never by its title (titles are often from an old task)
- `terminal read` shows only the visible screen → use `--cursor`
- Linux outside Orca: bare `orca` is the screen reader → use `orca-ide`
- A send while the target is mid-turn can be lost → re-read and resend
- Screen locked → the Chrome extension tab is hidden → use headless Chrome and tell the owner
- STALE PLUGIN line → call the newest bin path, in every brief too; no restart; an older version never retrains agent_estimate.txt
- `/reload-plugins`: in Orca the session types it itself at its next idle point (agent-reload.sh); elsewhere, or on a "did not run" line, the human types it; restart only on "did not take"
- An rm / rmdir on a variable path always uses `${VAR:?}` (`rm -rf "${S:?}/x"`): Claude Code stops on `"$S/x"`, and an empty `$S` would delete a parent; a var that may be empty gets `[ -z "$V" ] || rm ...`; a reviewed exception carries `# rm-guard: ok <why>` (tests/test_rm_var_guard.py)
- The secret guard reads the command text (and the Read and Grep tools): it cannot see a script file that prints a secret, a path built at run time, `docker compose config` or `node -p "require('dotenv')..."` → never print a secret file by any route (R2)
- Guard limit: an interpreter write (`python -c "open(...)"`) is not caught by the write guard, for the owner records and the earlier transcript trust alike; a signed claim is a later idea
- Terminal.app runtime: a native tab is its own AppleScript window, and after cmd-T `selected tab of window id <manager>` is still the manager's tab (a `do script` there types into the manager's own Claude input) → list the window ids before and after cmd-T and use the one new window id; `before` and `after` are reserved AppleScript words (error -2741), name them oldIds/newIds; a cross-session message between sessions of different permission modes is held for a Deliver click (say so, never type it)
- Terminal sessions use `~/.claude`, Orca sessions their Orca profile home: two settings copies, and no ListAgents or SendMessage across the two
