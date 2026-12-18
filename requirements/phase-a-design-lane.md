# phase-a-design-lane: a design lane for big tasks (Phase A), one flow for every repo

Cross-repo task from shop-app. Owner direction (typed in shop-app, verified):
- 2026-12-04 14:31: "we dont change the v4 flow first. we focus on improve the auto-pipeline on handling the phase A that part. so that it will be more details and stable. then after the auto-pipeline is all stable and really implemented in v4 then we only proceed to tidy up the v4."
- 2026-12-04 14:42: "the main direction now is to let auto-pipeline know how to handle the phase A in v4, so that in the future we can let autopipeline handling all kind of the sitution. now we are combinig the both parties advantages and merge theminto 1 . then in auto-pipeline it will be easier to transfer to otehrs repo too."
- Earlier (shop-app): "Phase A will need to do the Mock alreayd. and not just describe it" / "for those can run parallel use the parallel way" / gate question count "it depends on the complexity".

Owner answers in this repo's main manager session (2026-12-04, numbered questions):
1. D: one Design Helper session per design-lane task, not the main manager, not the task manager ("because of the manager i know is very busy"; the worktree task manager "cannot get to know the real ui").
2. A, plus a setup skill: "let user to setup their own agent flow ... but also not very flexi ya, just before some agent can add only, so that they will not confuse on it" (fixed slots only).
3. A, "but for the question list in 编号清单 is better": mock first, then a numbered list.
4. A: a clickable mock for every design-lane task that changes what a user sees.
5. A: architect step + one shared response-type file + a front-end/back-end contract check.
6. B+: the same launched reviewer, security as its own block line, tool-triggered, fixed checklist.
7. A, "only refer to the current repo only ya, not cross repo".
8. A only: "dont use claude workflow".
Also (in shop-app): no accessibility-check output in a done checklist.

Evidence from shop-app real use (its brief; its parked plan is kept privately in this repo's git dir, phase-a-refs/): Gate questions per module 40, 50, 49, 43, then 111; front end and back end drifted on field names, found after merge (9ee0b42, 08b5c27 there); 42 text-only UI specs did not stop wrong UI; 17 tasks with a clickable mock the owner picked from went well; big tasks 104 min work vs 162 min waiting; accounting after architect forced re-design, so it moved beside the BA step.

## When the design lane runs

A big task (R1) whose scope is a new module, a new page family, a schema change, or one rule across several modules. The main manager decides at dispatch and marks the todo line (`todo add ... --design`). Every other task keeps today's flow.

## Who

- **Design Helper**: one Claude session (Orca pane, title `<task> Design Helper`) per design-lane task, opened by the main manager on the machine that has Chrome (the laptop; browser work stays local). Model and effort: the task manager setting (it decides with the owner, so the decider floor applies). It runs the skill `/auto-pipeline:design-lane`, launches the design subagents, publishes the mock, asks the owner, writes the locked design, writes `DESIGN DONE <task>` with agent-file.sh (the watch wakes the main manager), then closes.
- **Main manager**: opens the Design Helper with a short brief (task, owner words, todo line); on DESIGN DONE it dispatches the task manager with the locked design. It does no design work itself.
- **Task manager**: builds from the locked design. Its mock step is skipped when the design has an approved mock; the approved mock is the UI CHECK reference; the examples are its failing tests.

## Steps inside the Design Helper

- **D1 brief** (slot `brief`): the brief, plus the near-clone check: the closest existing module in THIS repo only (never another repo); when one is close, the brief lists only the differences.
- **D2 wave**, launched in one message, side by side:
  - slot `mock`: a clickable HTML mock started from a Claude-in-Chrome screenshot of the closest real page, desktop and phone width, following the repo's UI standard when it has one. The Design Helper publishes it as an Artifact page and shows the owner at once; his comments go into the brief while the others work.
  - slot `examples`: user stories and examples (input -> expected result) that become the failing tests.
  - slot `domain`: only when the repo fills this slot and the task touches its area (e.g. money -> journal entry shapes).
- **D3** slot `architect`, after D2: schema, API, tradeoffs, and one shared response-type file path that the front end and back end both import; every flag in the brief has the same value in the schema.
- **Gate**: the mock first; then one numbered list, each question with options and a recommendation. A question the docs, the owner's earlier words or a safe default answer is not asked. No fixed cap; more than 10 -> the question page (existing rule). The owner approves once.
- **Output**: `requirements/<task>.md`, the locked design: owner words, brief, near-clone differences, examples table, mock path and Artifact link, domain shapes, architecture (schema, API, shared types file), decisions with the owner's quotes.
- Parallel work uses Agent calls in one message. Never the Claude Code Workflow tool.

## Slots

Fixed slot names: `brief`, `examples`, `mock`, `domain`, `architect`. Nothing else.
- A repo names its own agent per slot in agent_repo.conf: `design.<slot>=<agent name>` (a file `.claude/agents/<agent name>.md` in that repo). An empty or missing key uses the plugin's default agent for that slot (`agents/design-<slot>.md`); `domain` has no default and is skipped when empty.
- An unknown slot name, or an agent file that does not exist: refused with one line that names the 5 slots or the missing file.
- Skill `/auto-pipeline:design-slots`: lists the 5 slots and the repo's own agents, asks which agent fills each (numbered list, recommendation first), writes the keys. It never adds a slot.

## Checks

- **SECURITY** (new block): the tool plans it when the diff touches a path in the repo fact `api_paths` (globs). The same launched reviewer that does PR REVIEW does it, as its own result line, with a fixed checklist: every new or changed endpoint checks login and permission; data is scoped to the tenant or company; input is validated; no secret or personal data in logs or responses. The merge gate refuses without the line.
- **CONTRACT CHECK** (new block): the tool plans it when one diff changes a path in `api_paths` and a path in `ui_paths`. The reviewer checks that the front end uses the shared response types (or the same field names and types as the API). Gate-bound like SECURITY.
- `api_paths` and `ui_paths` are new repo facts; empty -> neither block is planned.

## Examples (EXAMPLES TEST)

1. agent_repo.conf `design.brief=requirements-agent` with `.claude/agents/requirements-agent.md` present: the slot resolver gives that agent for brief, the plugin default for examples, mock and architect, nothing for domain.
2. `design.reviewer=x`: refused, one line naming the 5 slots.
3. `design.mock=ghost` with no `.claude/agents/ghost.md`: refused, one line naming the missing file.
4. `agent-level.sh check` with `api_paths=apps/api/**` and `ui_paths=apps/web/**`: a diff touching only apps/api plans SECURITY and not CONTRACT CHECK; apps/api + apps/web plans both; apps/web only plans neither; empty facts plan neither.
5. The gate refuses a task whose plan has SECURITY (or CONTRACT CHECK) and no such result line; it passes once the reviewer files it.
6. `todo add ... --design`: the board shows the task in stage design; a `DESIGN DONE <task>` state line wakes `agent-watch.sh` like DONE PASS.
7. skills/design-lane/SKILL.md: frontmatter (name, description); names the 5 slots, the order D1, D2 wave, D3, gate; "mock first"; the numbered list; near-clone in the same repo only; never the Workflow tool; output `requirements/<task>.md`.
8. The task manager brief for a task with a locked design has no mock step and names the approved mock as the UI CHECK reference.
9. Every new shipped file holds no private value (no email, no 10-or-more-digit id, no company or product name).

## Not in scope

- The Claude Code Workflow tool (never).
- A near-clone check across repos.
- An accessibility-check step.
- Changing shop-app's own flow; shop-app adopts this after the release (its manager decides with the owner).

## Contract for shop-app (after the release)

The released plugin version; the lane's steps and roles; the slot names and the `design.<slot>` keys; the `api_paths` / `ui_paths` facts; what a repo adds to adopt it (its agents per slot via /auto-pipeline:design-slots, the two path facts); the owner's decisions above.
