# Resources and placement
Read when: before a run, build, pane or agent starts; you place a job or a test run on a machine; memory or usage is over the limit; you count panes.

W7 (placement)
- Placement: every job goes to a connected machine first (the one with the most room by S3); the local machine only when no connected machine has room or the job needs it; no machine is special; local stays clean and fast for the human
- The automatic nightly starts only where there is room, else it says so; the main manager places a nightly by hand like any heavy job: a connected machine with the most room first
- While a connected machine exists the automatic nightly never runs the full suite locally; it says so and the main manager places it there
- A deputy or worker on the laptop runs its tests and type checks with `agent-test-run.sh --remote-ok`: they go to the "Full run machine" when it has room, the agent stays on the laptop; no machine, no room or a failed send runs it here with one `runs here: <why>` line. Never remote: browser E2E, repos in the Configure list "Tests: never send these repos to another machine", `--local-only`, `test_run_remote=off`, `AGENT_TEST_RUN_REMOTE=0` (requirements/tests-to-pc2.md)
- Under a "never local" order use `agent-test-run.sh --remote-only [--remote-wait <min>]`: it waits for room on the machine (default 20 min, one `remote-only: waiting for room on <machine>: <why>` line a minute), never runs here, and refuses with exit 4 when no room comes or the run cannot go remote.

S3. Resource guard
- A run (a test command, a build, a new agent pane) starts when need <= the limit: need = memory in use now + memory reserved by other runs + this run's own need; limit = the "Load: Max memory %" setting (default 80): `agent-room.sh check`
- `agent-room.sh check` also refuses while the machine is over its health limits: CPU idle < 20% or swap > 90% used (`ROOM: no: ...`)
- It also refuses a new agent, pane or heavy run while swap used is over 70% of the total, or macOS memory pressure is warn or critical: `ROOM: no: swap 84% of 9.2 GB (> 70%)`, `ROOM: no: memory pressure warn` (Linux: /proc/meminfo swap, no pressure term)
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
- After every `agent-test-run.sh` run and in the sweep, idle build daemons of this repo and its worktrees (Gradle, Kotlin compile, dart analysis server, `tsc --watch`, jest workers) are stopped: `stopped <name> pid <n> (idle, from <path>)`; one of another folder or under an IDE is kept (`bin/agent_daemons.py`)
- The human's apps, the IDE, other repos' sessions and runners, other Gradle or node runners: never killed by an agent. One table to the human: process · MB · CPU · what · suggestion
- Setting "Load: Max memory %": default 80 (the S3 limit)

S6. No count caps
- No count caps: no fixed count of agents, task managers or subagents per machine; a new agent pane is admitted by the same rule as any job (S3)
- A pane in state working or permission is a busy agent; a done or idle pane and the main manager are not counted when the memory rule (S3) adds up panes
- A finished idle pane (state done): its own repo's main manager closes it once its task is merged, dropped or closed
- Never one still waiting on a merge, a question or a decision (W8 closes it after the merge). Never another repo's panes
- Session cap: the "Load: Max Claude sessions" setting (0 = 4 at 8 GB RAM or less, else 8) refuses a pane or job launch when that many Claude sessions run on the machine: `ROOM: no: 4 Claude sessions running (cap 4)`; the launcher queues it
