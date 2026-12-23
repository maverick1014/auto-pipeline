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
5. Promote of a managed repo whose own manager is live: sent to it as a peer task (only the promote); else the hub promotes.
6. Replaces parent/child: one release reads `child_repos=` as `managed_repos=` with a warning and `agent-child-repo.sh --to-hub` converts (removes `parent_repo=` from the child); the next release removes the child-repo code and the assign-child-repo skill. `--paired` reads managed_repos, so v4-plus (managing v4-migration) keeps the re-vendor guard; MIG_SCHEMA_DRIFT is v4-migration runtime code and is unaffected.

## Slices
1. managed_repos fact + parser. 2. Rule text (W12, setup, glossary). 3. Guard and roots role: hub-main via CLAUDE_PROJECT_DIR, no live-seat refusal in managed repos. 4. Watch, board, merge lookup, CONTRACT CHECK counterpart read managed repos. 5. Promote: --paired from managed repos; peer task when the managed seat is live. 6. managed/<name>.conf. 7. Migration (alias + --to-hub, v4-plus/v4-migration convert). 8. No-git hub (state_dir, root walk-up, skip working branch) + `agent-init.sh --hub`.

## Examples
- Hub conf `managed_repos=v4-plus:/Users/maverick/v4-plus`: the hub manager opens worktree hub-fix-x in v4-plus while v4-plus Manager is live: allowed; v4-plus main checkout untouched.
- The same from a non-hub repo: refused (W12).
- A managed repo with no agent_repo.conf: facts read from <hub>/managed/<name>.conf.
- v4-plus with child_repos=v4-migration after the migration release: read as managed, one warning; promote still asks --paired for v4-migration.
- lark-autopilot as a plain folder: agent-start takes the seat in .auto-pipeline, a second start sees it live, the board reads and writes; no git command runs there.

## Paired repos (owner 2026-12-23: "dont just do a special case for this, it should be a skill or what that can be reuse and people known")
- An official, general plugin feature, not a v4-plus special case: any repo may name repos that must keep in step with its publishes (repo fact `paired_repos=<name>:<abs path>[,...]`).
- A skill `/auto-pipeline:pair-repo` adds or removes a pair (it replaces the pairing part of assign-child-repo; shows the fact, writes it through a script, commits on the working branch), listed in `agent-file.sh map` and documented in rules/setup.md and rules/branches.md (the `--paired` publish rule).
- Promote of a repo with paired repos needs `--paired "<repo>: <plan>"` or `none (<why>)` for each, exactly as children need today; independent of hubs and of who manages the repo.
- Migration: v4-plus child_repos=v4-migration becomes paired_repos=v4-migration (pairing) and, if lark-autopilot manages both, managed_repos in the hub. One hub level only (no hub of hubs).
- Example: a repo with `paired_repos=other:/path`, promote without --paired: refused, naming other; with `--paired "other: none (no schema change)"`: allowed and logged.
