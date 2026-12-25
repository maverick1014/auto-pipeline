# remote-ssh-transport

The alias setting was replaced 2026-12-24 by requirements/settings-cleanup.md section 1; the rest stands.

Owner 2026-12-23: "actually the connection method dont care what it use, as long as connected will do." (asked whether the flow works without Orca). pc2 now answers `ssh pc2` (key auth, set up 2026-12-23).

## Change
- The plugin reaches an Extra machine either through Orca (`--environment <name>`, as today) or through ssh (`ssh <host alias>`), per machine, in the personal settings (Configure), never in a repo file. Auto: Orca when the Orca CLI and the environment answer, else ssh when an ssh alias is set and `ssh -o BatchMode=yes <alias> true` answers, else the machine counts as unreachable (as today).
- Every remote job today done through Orca works through ssh too: allocate (room check), the remote test run (agent-test-run.sh --remote-ok), the remote nightly full run (worktree of the exact commit on the remote, run full_cmd, read the result back with the commit it ran), cleanup of remote worktrees.
- One small transport layer (run a command, copy a file / read output) used by those callers; no second copy of each caller.
- No silent fallback to the laptop where the repo says remote only (full_run_where=remote): unreachable by both = refused/waits, as today.

## Examples
- Orca not running, ssh alias pc2 set: `agent-allocate.sh deputy` reports pc2's free memory read over ssh.
- Orca not running: `agent-nightly.sh --start` with full_run_where=remote runs on pc2 over ssh and records the commit pc2 ran.
- Neither Orca nor ssh answers: the remote run is refused with one line naming both.
- Orca running: behaviour unchanged.
