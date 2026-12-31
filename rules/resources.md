# Resources and placement
Read when: before a run, build, pane or agent starts, you place a job on a machine, or memory is over the limit.

## W7 (placement)
- Every job goes to a connected machine first (the one with the most room by S3); the local machine only when none has room or the job needs it; local stays clean and fast for the human. Ask `agent-allocate.sh <job kind> --repo <path>` (this machine, another remote machine, or `queue`; for a pane add `--mb <pane MB>`); `queue` waits and tells the human. Browser, E2E and never-remote repos stay local. Subagents (deputies, reviewers) run in this session; a batch for another machine goes to ONE session there
- A deputy or worker on the laptop runs its tests and type checks with `agent-test-run.sh --key <key> --remote-ok -- <command>`: the agent stays, the run goes to the first other remote machine with room, else runs here with one `runs here: <why>` line. Under a "never local" order use `--remote-only [--remote-wait <min>]`. A heavy job that must run alone: `--lock <name>`, never a hand-built lock and never `flock` (macOS has none)
- Another remote machine is reached by one of the connection methods below; every remote job (allocate, `--remote-ok` test run, the remote full run, worktree cleanup) works over either, one transport layer (`bin/agent_remote.py`). `full_run_where=remote` never falls back here. Machine names and ssh aliases are personal: never written into a repo file.
- A full run (nightly; release with `release_full_run=on`) starts only when no other test run is live on its machine (waits at most 30 minutes). While a connected machine exists the automatic nightly never runs locally; the main manager places it there. How many jobs run side by side is sized by free memory, never a fixed count

## Connection methods
The setting "Load: Other remote machines (Auto job allocation)" lists each machine: `<name>` (Orca, else ssh), `ssh:<alias>` (ssh only) or `orca:<name>` (Orca only). A new route is one more row.

| Route | What it needs | How it is found | When it does not answer |
|---|---|---|---|
| orca | a connected Orca environment of that name | `orca terminal list --environment <name>`, asked first | the ssh host of the same machine takes over; none = unreachable |
| ssh | key auth, and for a plain name a Host in `.ssh/config` | the Host at the address Orca knows for the name, else (a name Orca does not know) the Host of that name; `ssh:<alias>` as typed | unreachable, the line names what was tried |

An Orca name and an ssh entry at one address are one machine. `agent-allocate.sh --list` shows each machine's route and which one answers.

## S3. Resource guard
- A run (test command, build, new agent pane) starts when need <= limit: need = memory in use + reserved by other runs + its own measured peak (a Claude pane about 300-550 MB); limit = setting "Load: Max cap RAM/CPU use %" (default 80). `agent-room.sh check` also refuses on health limits (CPU idle < 20%, swap > 90%; for a pane or full run swap > 70% or memory pressure warn)
- A never-measured test or build run starts at once under a monitor; over the limit the monitor stops the newest unmeasured one first and it is retried when there is room. Only test and build runs are stopped. A parallel runner caps its own processes (`{workers}`, `--maxWorkers=2`, `-j 2`); every test run goes through `agent-test-run.sh`, in the background by default

## S4. Usage cap
- Over the limit: start nothing new; close done and idle panes first; stop test runs (`agent-room.sh relief`: newest unmeasured first, never a pane). Never stop a working agent: tell the main manager in one line (which machine, how much over, what it did). A task manager over cap parks: commit, write state, set idle; the main manager closes its pane; resume brings it back
- The human's apps, the IDE, other repos' sessions and runners: never killed by an agent; one table to the human: process · MB · CPU · what · suggestion. After a test run and in the sweep the idle build daemons born during the run are stopped, nothing else

## S6. No count caps
- No fixed count of agents, task managers or subagents per machine: a new pane is admitted by S3. A pane in state working or permission is busy; a done or idle pane and the main manager are not counted. A finished idle pane is closed by its own repo's main manager once its task is merged, dropped or closed; never one still waiting on a merge, a question or a decision, never another repo's. Session cap: setting "Load: Max agents at once"
