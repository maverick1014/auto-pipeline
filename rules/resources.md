# Resources and placement
Read when: before a run, build, pane or agent starts; you place a job or a test run on a machine; memory or usage is over the limit; you count panes.

W7 (placement)
- Placement: every job goes to a connected machine first (the one with the most room by S3); the local machine only when no connected machine has room or the job needs it; no machine is special; local stays clean and fast for the human
- Every dispatch asks `agent-allocate.sh <job kind> --repo <path>` where a job goes (this machine, an Extra machine, or `queue`; skill allocate): subagents first, a batch for another machine goes to ONE session there (requirements/machine-pool.md)
- Before a new task-manager pane or a remote job run `agent-allocate.sh pane --repo <repo> --mb <pane MB>` and use the machine it names (owner rule: other machines first, the laptop last); `local` runs here, `queue` waits and tells the human; browser, E2E and never-remote repos stay local
- Subagents (deputies, reviewers) run in this session; a batch for another machine goes to ONE session there (requirements/machine-pool.md rule 4)
- The automatic nightly starts only where there is room, else it says so; the main manager places a nightly by hand like any heavy job: a connected machine with the most room first
- A full run (`agent-nightly.sh --start`, batch end, release) starts only when no other test run is live on the machine it uses: it prints one waiting line, waits at most 30 minutes, then starts with a note; how many deputies or jobs run side by side is sized by free memory (`agent-allocate.sh`, `agent-room.sh`), never a fixed count
- While a connected machine exists the automatic nightly never runs the full suite locally; it says so and the main manager places it there
- A deputy or worker on the laptop runs its tests and type checks with `agent-test-run.sh --remote-ok`: they go to the first of the "Extra machines" (the old "Full run machine" is read as a one-item list) when it has room, the agent stays on the laptop; no machine, no room or a failed send runs it here with one `runs here: <why>` line. Never remote: browser E2E, repos in the Configure list "Tests: never send these repos to another machine", `--local-only`, `test_run_remote=off`, `AGENT_TEST_RUN_REMOTE=0` (requirements/tests-to-pc2.md)
- Under a "never local" order use `agent-test-run.sh --remote-only [--remote-wait <min>]`: it waits for room on the machine (default 20 min, one `remote-only: waiting for room on <machine>: <why>` line a minute), never runs here, and refuses with exit 4 when no room comes or the run cannot go remote.
- A heavy job that must run alone: `agent-test-run.sh --key <key> --lock <name> -- <command>` (one run at a time per machine for that name); never build a lock by hand.
- Never put `rm`, `rmdir` or `mv` inside a `bash -c` / `sh -c` string or a long one-liner: the permission checker cannot see into it and prompts even in bypass mode, and an agent cannot answer a prompt. Call a script file, or take a machine lock with `agent-test-run.sh --lock <name>` (waits with a timeout, a dead owner's lock is taken over, released on exit). Briefs say `--lock`, never `flock` (macOS has none).

S3. Resource guard
- A run (a test command, a build, a new agent pane) starts when need <= the limit: need = memory in use now + memory reserved by other runs + this run's own need; limit = the "Load: Max memory %" setting (default 80): `agent-room.sh check`
- `agent-room.sh check` also refuses while the machine is over its health limits: CPU idle < 20% or swap > 90% used (`ROOM: no: ...`)
- A new agent, pane, nightly or full run is also refused while swap is over 70% of the total or macOS memory pressure is warn or critical: `ROOM: no: swap 84% of 9.2 GB (> 70%)`, `ROOM: no: memory pressure warn`; plain test runs keep the limits above
- Known to need = the measured peak MB; a Claude pane counts too (about 300-550 MB; 550 MB while never measured)
- A run that was never measured is not held back: it starts at once with a monitor on its memory; the monitor runs for every test or build run, measured or not
- Over the limit the monitor stops the newest, unmeasured one first, records its peak MB, and the run is tried again when there is room. Only test and build runs are stopped
- CPU: a parallel test runner uses as many processes as keep CPU under the same limit (`{workers}`). Long but light runs just go
- `agent-room.sh health`: read only, memory, swap, CPU idle, the 5 biggest processes, TMPDIR files by kind and owner. `agent-room.sh sweep [--apply] [--hours N]`: this repo's own temp kinds older than 3 h (N) and not in use; without `--apply` it only lists (requirements/machine-health.md)
- The watch looks every 5 min (AGENT_HEALTH_EVERY_S) and prints one `WATCH HEALTH <machine>:` line when a connected machine is over the health limits

S4. Usage cap
- Over the limit: start nothing new; close done and idle panes first; stop test runs before anything else (`agent-room.sh relief`: test and build runs, newest unmeasured first, never a pane)
- A working agent is left alone: never stop a working agent, tell the main manager instead, one line: which machine, how much over, what it did
- `agent-resources.sh relief` is another command: it stops watches only, what the pipeline owns: `agent-watch.sh --all` processes left by tests, watches of repos with no live main manager
- The sweep (W8) runs `agent-resources.sh stop-leftovers`: this repo's orphan watch and finished test watches only, no table
- A task manager over cap parks: commit, write state, set idle; the main manager closes its pane; resume brings it back
- After a test run and in the sweep, the idle build daemons born during that run (Gradle, Kotlin, dart, tsc, jest; registry `agent_daemons.json`) are stopped; nothing else, never an IDE one
- The human's apps, the IDE, other repos' sessions and runners, other Gradle or node runners: never killed by an agent. One table to the human: process · MB · CPU · what · suggestion
- Setting "Load: Max memory %": default 80 (the S3 limit)

S6. No count caps
- No count caps: no fixed count of agents, task managers or subagents per machine; a new agent pane is admitted by the same rule as any job (S3)
- A pane in state working or permission is a busy agent; a done or idle pane and the main manager are not counted when the memory rule (S3) adds up panes
- A finished idle pane (state done): its own repo's main manager closes it once its task is merged, dropped or closed
- Never one still waiting on a merge, a question or a decision (W8 closes it after the merge). Never another repo's panes
- Session cap: setting "Load: Max Claude sessions" (0 = 4 at 8 GB RAM or less, else 8): a pane or job launch over it is refused, `ROOM: no: 4 Claude sessions running (cap 4)`
