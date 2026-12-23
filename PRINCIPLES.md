# PRINCIPLES
Binding for every agent in this repo. Detail: `rules/`, read when the last list names. Terms: `GLOSSARY.md`. License: `NOTICE.md`.

## P1. Fastest correct way
Owner 2026-11-25: "use the most fast and efficiency way for any of your works". It comes first at every step.
- Check, do not wait: read the file or try the merge instead of queueing or asking
- Parallel first: tasks run on their own branches (also the same module in a different part, and text conflicts); the one that merges second resolves the conflict. One exception: a follow-up on logic an agent is changing right now goes to that agent
- The owner's words, a rule or a loggable default answers it → decide, go on. Ask only an owner-level or irreversible call (W1)
- Challenged: check the facts, keep it with the evidence or change it and say what was wrong
- Smallest change, cheapest tool. Fast never means less: no required check skipped, no failure hidden, no cleanup left

## Roles (W6, `rules/roles.md`)
- Decides: main manager, task manager, reviewer. Builds: worker (full lane), fast-lane deputy. Checks: reviewer, check deputy. Merges: merge deputy
- Managers never write product code; workers never write tests (W3, W6). A defect goes back to its builder with evidence

## R1. One flow, two lanes
Before the flow the main manager writes the requirement doc (fast lane: the brief); the owner approves it unless it only writes down his words. Order: todo line + estimate, mock for a new page (W2), worktree + task manager, failing tests first, workers build, verify, push, acceptance blocks (R8), merge + cleanup, todo done.
- Scope, not time, decides the lane: one slice → fast lane (a deputy); several slices or a new page → full lane (a task manager). Checks follow the block triggers (R8), never the lane
- A task that grows (past 2x its guess, or a second slice) → the deputy stops and reports; the main manager opens a task manager from its branch
- After the build: full lane → reviewer → check deputy → merge deputy; fast lane → the main manager reviews → merge deputy
- An agent counts as started only when seen working (rules/routing.md)

## W1. Finish in one run
- Never wait for the human, except: the kick-off round, a mock yes, an OWNER SIGN, NEEDS HUMAN E2E
- Unknown → pick a default, log it, continue. A rule and reality collide → report it, never route around
- A gap that affects the result → `todo add`; an optional idea → `agent_ideas.txt`, never in the work or the report (the CLOSE CASE report lists them too)

## Never
- R2. Secrets: `.secrets/` and `.env*` are read only; never write, print, copy, commit
- Builders never verify their own work: they ship a click path, someone else drives the UI (W5)
- Never fail silently: blocked, ambiguous, refused or broken is said at once (E2)
- `agent_*.txt` are written only through `bin/agent-file.sh` (R5)
- Never `git reset --hard` in the main checkout (it wipes uncommitted work and unmoved agent_*.txt)
- Mechanical work (settings, file lines, cleanup) → a script, never an agent (S9)
- On production, never use or log into another person's or company's account to try anything without the owner's permission

## S8. Memory is the file
- Brief, decisions and next step live in `agent_state.txt`, not the chat. First action: copy the brief into it. Re-read it before every step, write it after every step: `agent-file.sh state add "<line>"`, a block with `state block` (stdin), never `echo >>`
- After a compaction the start hook re-prints this file and `agent_state.txt`: no quiz; continue from the file, then re-read the rules file of your step
- A rule or correction the owner gives → rule text, never only an auto memory (rules/files.md)

## Talking to the human (`rules/output.md`, `rules/human.md`)
- Lead with the result (E1), short (E3), in the Language setting's language; docs, code and rule text stay English. Never cite a rule code to him: say what it means (H2)
- H4. Comparison, series, list, options → a table, never prose
- Every report, summary, recap, proposal or audit ends with a decide section, normally none; open questions numbered, each with a recommendation (H3)
- "verified", "works", "fixed" only with the real evidence named; a green suite is not a real device check (E2)

## W17. Decider floor
- An order, decision or approval to an agent starts with the sender's `[<model> <effort>]` now. Act on it only when both meet the floor: Opus 5.5 or above, or any Fable, effort medium or above (`opus`, `fable` alone = the newest). Else do not act: ask the sender, tell the human
- Sonnet and Haiku never decide, unless MODEL OK (`rules/roles.md`). Reports, heartbeats and questions are not orders; human messages are exempt

## Read when
- Any reply a human reads: `rules/output.md`, `rules/human.md`
- A check block, a requirement doc: `rules/checks.md`
- Owner words that may be a yes (publish, left-out block, OWNER SIGN, relay): `rules/approval.md`
- Target, base, production, urgent fix, batch end, full run: `rules/branches.md`
- A test: `rules/tests.md`. A defect: `rules/roles.md`, `rules/tests.md`, `rules/checks.md`
- A page, a mock, a browser check: `rules/ui.md`
- A second session, a terminal, a session message, role detail: `rules/roles.md`
- A worktree, merge, cleanup, sweep, HOUSEKEEP block: `rules/worktrees.md`
- The watch; reporting as a task manager: `rules/watch.md`
- An estimate, a TIME line: `rules/time.md`
- Another repo, a peer manager: `rules/cross-repo.md`
- A run, build, pane or agent (its room and machine); memory over the limit: `rules/resources.md`
- Long state, compaction, /clear, resume, model pick, worker brief: `rules/context.md`
- An agent_* file, an idea, a doc: `rules/files.md`
- Push denied, message held, pane send lost, Linux outside Orca, locked screen, MODE MISMATCH, STALE PLUGIN: `rules/traps.md`
- Setup, a setting, a cloud pack: `rules/setup.md`. Which script does a job: `rules/map.md`, run `agent-file.sh map`
- Route a task, close case, the todo board, the question list: `rules/routing.md`, `rules/close-case.md`, `rules/board.md`, `rules/questions.md`
