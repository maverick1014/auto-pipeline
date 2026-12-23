# never-rules-guards

Owner 2026-12-23 (question 2, answer "B direct do"): the four "never" rules no script enforces get a guard, then leave the rule text.

## Change (bin/agent_guard.py PreToolUse; each refusal message says what to do instead)
1. A direct write to an `agent_*.txt` file (Write/Edit tool, or a Bash redirect `>`/`>>`/`tee`/`sed -i` onto it) is refused: "write agent files only through bin/agent-file.sh <command>".
2. `git reset --hard` in the main checkout (cwd is the repo's main worktree, not a .claude/worktrees/ or other linked worktree) is refused: "never in the main checkout; use a worktree, or git stash push -u -m <tag>".
3. `rm`, `rmdir` or `mv` inside `bash -c` / `sh -c` / `zsh -c` is refused: "run it as its own command".
4. `rm` with a variable path not written `${VAR:?}` (e.g. `rm -rf "$DIR/x"`, `rm -rf $D`) is refused: "write ${VAR:?} so an empty variable cannot reach /".
- Then the four lines leave PRINCIPLES.md / rules/*.md (the guard teaches them); the rules-slim-third map's owner items 1-4 say "enforced by agent_guard: <message>".
- Guard logic: tests first (red proof), launched reviewer, PR + CORE.

## Examples
- Edit tool on agent_state.txt: refused. `bin/agent-file.sh state add "x"`: allowed.
- `echo x >> agent_todo.txt`: refused. `cat agent_todo.txt`: allowed.
- `git reset --hard origin/x` in /Users/.../repo: refused; in repo/.claude/worktrees/w: allowed.
- `bash -c "rm -rf build"`: refused; `rm -rf build`: allowed (if no variable).
- `rm -rf "$OUT/cache"`: refused; `rm -rf "${OUT:?}/cache"`: allowed.
