# Known traps
Read when: a push, pane launch or message is refused or lost, you look for a pane, work on Linux outside Orca, the screen is locked, the start shows MODE MISMATCH or STALE PLUGIN, or you need a .env or .secrets value.

## W16. Known traps
- A push to the working branch denied by the auto-mode classifier, or a pane launch refused: never retry or work around, never a higher mode or another route. Hand the owner one `! git push ...` line, or ask for an allow rule; launch panes with the mode `agent-settings.sh pane-mode` prints and tell the owner in one line
- A cross-session message held because permission modes differ → say so, ask the owner to click Deliver, never type it into the pane. MODE MISMATCH line at start → tell the owner once, plainly; never change a mode, never skip the approval
- Remote Orca pane: a long `terminal send` (~4 KB) arrives cut → write the brief into the worktree's `agent_state.txt` in chunks and send a one-line pointer. A send while the target is mid-turn can be lost: re-read and resend. `terminal read` shows only the visible screen: use `--cursor`
- Find another agent's pane with `orca worktree ps --json`, never by its title. A pane that died after idle compaction is resumed by name (`claude --resume '<task> Task Manager'`), never `--continue` (several panes share a folder)
- Linux outside Orca: bare `orca` is the screen reader, use `orca-ide`. Screen locked → the Chrome extension tab is hidden: use headless Chrome and tell the owner
- STALE PLUGIN line → call the newest bin path, in every brief too; no restart. `/reload-plugins`: Orca types it itself at the next idle point; elsewhere the human types it; restart only on "did not take"
- An `rm` / `rmdir` on a variable path always uses `${VAR:?}` (`rm -rf "${S:?}/x"`); a var that may be empty gets `[ -z "$V" ] || rm ...`; a reviewed exception carries `# rm-guard: ok <why>`
- The secret guard reads the command text: it cannot see a script file that prints a secret, a path built at run time, `docker compose config` or `node -p "require('dotenv')..."`. Never print a secret file by any route (R2). An interpreter write (`python -c "open(...)"`) is not caught by the write guard either
- Terminal.app runtime: after cmd-T the selected tab of the manager's window is still the manager's: list the window ids before and after and use the new one (`oldIds`/`newIds`; `before` and `after` are reserved AppleScript words). Terminal sessions use `~/.claude`, Orca sessions their profile home: two settings copies, and no ListAgents or SendMessage across the two
