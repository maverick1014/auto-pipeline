# hub-repo-mode

Request: v4-plus Manager (relayed from "v4-plus Helper - Autopilot Explainer"), owner order v4-plus 2026-12-23 12:15: "ok to send but also, tell the manager that this hub will replace the parent child relationship ya. but also need to let him evalaute whether the v4-plus and v4-migration repo can accept this or not". Start: owner 2026-12-23 "ok for the hub-repo-mode also can do it ya".
Owner answers here: B "is not nesccary the hub is a git repo ya, it can be just a normal repo also can"; C "the parent and child relationship is replace the current one".
Evaluation (read-only, file:line evidence): hub-repo-mode Review, 2026-12-23 (state file).

## Why
`~/lark-autopilot`: a local folder with the plugin, never pushed. An Orca cron every 2 h starts its manager if none is live, else pokes it to re-read the Lark "Support - Product" board. The manager only allocates; fixes are made in the managed repos (v4-plus, v4-pospro, plus-api, plus-1, plus-2, plus-3). It closes itself when no card is in flight. Old lark-bug-autopilot stays off. Approval per card: the 16 Nov standing approval (To Verify max, staging + PR, a V3 data fix needs a yes).

## Design
1. Fact, hub conf only: `managed_repos=<name>:<abs path>[,...]`. One-sided: the managed repo gets no tracked file and no commit (untracked agent_state.txt in a hub worktree and .git/info/exclude are allowed).
2. The hub may be a plain folder or a git repo (owner B). No git: seat lock, closed list and watch status in `<hub>/.auto-pipeline` (one `state_dir(root)` helper used by every lock reader), agent files stay in the folder (`files move` refuses in one line), no ap-data, no working branch, root found by walking up to the folder whose agent_repo.conf has `managed_repos=`. Git hub: as today, local only.
3. The hub manager is the main manager of the hub only. In a managed repo it acts only through its own worktrees and branches (`hub-<task>`), never that repo's main checkout, working branch or seat. W12 "never edit another repo" and "a child with a live manager gets a peer task" do not apply to a managed repo for the hub's manager. Every other rule stays (failing test first, workers, reviewer, checks, staging + open PR, never merge main; two managers in one repo = separate worktrees, the second to merge resolves the conflict).
4. Todo lines live on the hub board with the repo named. Facts for a managed repo: its own agent_repo.conf, else `<hub>/managed/<name>.conf`.
5. The hub works like an outside developer (owner 2026-12-23: "for the hub plan is actually we can consider as an individual agent ... it is actually the same as others developer working on other place and you will not know, except in the github"): it pushes its branch and opens a PR to the managed repo's staging/working branch; it never promotes or merges a managed repo. Its todo, state and time records live in the hub only; the managed repo sees the work through git/GitHub (branch, PR), as with any other developer. Accepted limitation.
6. Parent/child STAYS (owner 2026-12-23 later: "so which mean remain the parent and child relationship right ? then just remain will do ya"; this replaces his earlier C answer). The hub is added next to it: a managed repo may itself be a parent (v4-plus with child v4-migration); the hub manages v4-plus and opens worktrees there, and a v4-plus promote still needs `--paired` for v4-migration as today. No migration, no new pairing feature.

## Slices
1. managed_repos fact + parser. 2. Rule text (W12, setup, glossary). 3. Guard and roots role: hub-main via CLAUDE_PROJECT_DIR, no live-seat refusal in managed repos. 4. Watch, board, merge lookup, CONTRACT CHECK counterpart read managed repos. 5. Hub end of task = push + PR (no promote, no merge in a managed repo). 6. managed/<name>.conf. 8. No-git hub (state_dir, root walk-up, skip working branch) + `agent-init.sh --hub`.

## Examples
- Hub conf `managed_repos=v4-plus:/Users/maverick/v4-plus`: the hub manager opens worktree hub-fix-x in v4-plus while v4-plus Manager is live: allowed; v4-plus main checkout untouched.
- The same from a non-hub repo: refused (W12).
- A managed repo with no agent_repo.conf: facts read from <hub>/managed/<name>.conf.
- Hub manages v4-plus (which keeps child_repos=v4-migration): a hub promote of v4-plus still asks --paired for v4-migration.
- lark-autopilot as a plain folder: agent-start takes the seat in .auto-pipeline, a second start sees it live, the board reads and writes; no git command runs there.


## A hub card, start to PR (hub-gate fix, 2026-12-24)
1. `todo add <task> ... --checks "PR REVIEW"`, then `todo repo "<task>" <managed repo name>`; the worktree is `hub-<task>` in the managed repo (a task already named `hub-x` keeps that name: branch `hub-x`, never `hub-hub-x`), then `hub mark <worktree>`.
2. Build, launch the reviewer from the hub (the guard records it in `<hub>/.auto-pipeline/agent_launches.jsonl`, a git-less hub too), file the CHECK lines in the hub's agent_state.txt.
3. `agent-file.sh checks gate "<task>" --dir <managed worktree>`: the default base is `origin/<the managed repo's prerelease (staging) branch>`, the same branch `hub end` opens its PR to; the gate reads the launch records of the worktree's repo and of the hub (state dir).
4. A docs-only diff plans no BUILD or test block. If a RELATED TESTS pass is filed anyway with no test to run, the evidence is `no related test: <why>`; the gate accepts it only for a docs-only diff and refuses it for a code diff.
5. `agent-file.sh hub end "<task>"`: pushes `hub-<task>` and opens the PR. Never merge, never promote.

## Examples (hub-gate)
- Plain-folder hub, reviewer launch recorded in `<hub>/.auto-pipeline`: PR REVIEW from that reviewer passes the gate.
- Docs-only diff against the managed repo's staging branch: gate passes with no test lines; code diff with `no related test: ...`: refused.
- Task `hub-y` ends on branch `hub-y`; task `z` ends on `hub-z`.
