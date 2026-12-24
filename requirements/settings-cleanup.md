# settings-cleanup (owner 2026-12-24)

One task for every Configure change the owner decided on 2026-12-24. It replaces the queued tasks machines-general and leader-relay-remove. Setting keys stay unless removed, so saved values persist.

## Owner words
- Machines: "for now onaward we are not mainly using orca anymore ya, what i want to make it a general one ... i have a server is linked by orca, another is ssh. how can you handle it ? ... this setting mainly is to let the agent know what server we have now"; "1A" to the one-setting plan.
- Leader: "this setting should not in the plugin ya. becasue very weird"; "1. A" (remove the whole feature).
- Names: "i want to rename all of them. becasue i actually cannot understand. for the ordering i approve you proposal", then his line-by-line list (below).
- Runtime: "1. A" (remove the setting, always auto).
- Team: "2. A thiss one delete it will do ... for the task sharing we should use third parties app outside of the repo for task allocation and should not all together in this repo setting which make it complicated".

## 1. One machines setting
- `extra_machines` is the only machines setting: a comma list of machine names. Per name the plugin finds the route: an Orca environment of that name -> Orca; else an ssh Host of that name in `~/.ssh/config` -> ssh. `ssh:<alias>` / `orca:<name>` force one route.
- An Orca name and an ssh alias that resolve to the same IP are one machine: Orca first, ssh when Orca does not answer.
- `extra_machine_ssh` is removed. Its value moves once at start into `extra_machines` (each `name=alias` pair becomes the Orca name, the alias is matched by IP; an alias with no Orca name is added as `ssh:<alias>`), the move said in one line.
- `agent-allocate.sh --list` shows per machine its route (orca, ssh, orca+ssh) and whether it answers now.
- `rules/resources.md`: a short "Connection methods" table (route, what it needs, how it is found, what happens when it does not answer). A new route is one more row.

## 2. Remove
| Key | Why | After |
|---|---|---|
| `leader_transcript_folder` | owner: feature removed | `--relayed-by-leader` gone from every approval command, the Leader transcript parser and its tests gone, `CONFIGURE_ONLY` entry gone; `--owner-quote` and `--relayed-from` unchanged |
| `extra_machine_ssh` | merged into `extra_machines` | see 1 |
| `runtime` | always auto | `agent-runtime.sh` detection unchanged; `AGENT_RUNTIME` env stays for tests and scripts |
| `todo_before_agent` | a strict rule, always on | the guard always refuses a launch with no open todo task |
| `private_names` | owner: remove | DIFF SCAN privacy part no longer reads a name list; its other checks stay |
| `task_files`, `task_take`, `data_branch` | task sharing belongs in an outside app | the shared-todo feature is removed (git-shared todo/ideas, `todo take`, the data branch); agent files stay local; no repo sets them today (checked laptop and pc2 `agent_repo.conf`) |

## 3. Titles and order
Order: Basic, Models, Permissions, Load, Rules (empty after removal: drop the group), Team (empty: drop), Context, Housekeep, City, CEO.

| Key | Title |
|---|---|
| language | Basic: Language |
| auto_update | Basic: Auto update |
| auto_resume | Basic: Auto resume agents after restart |
| working_branch | Basic: Agent working branch (ap-main-<name>) |
| main_manager | Models: Main manager (model:effort) |
| task_manager | Models: Task manager (model:effort) |
| reviewer_model | Models: Reviewer (model:effort) |
| helper_model | Models: Helper (model:effort) |
| worker_model | Models: Worker (model:effort) (added by helper-model-apply) |
| permission_mode | Permissions: Permission mode |
| max_usage_percent | Load: Max cap RAM/CPU use % (Avoid hang) |
| max_sessions | Load: Max agents at once |
| extra_machines | Load: Other remote machines (Auto job allocation) |
| test_run_never_remote | Load: Repos that stay on this machine |
| clear_quiet_min | Context: Wait X min before auto clear (context will be auto saved) |
| context_clear_at | Context: Clear or compact at (tokens) |
| manager_idle_close | Context: Close idle main manager when have CEO |
| watch_quiet_min | Housekeep: Flag a task stuck after (min) |
| housekeep_interval_min | Housekeep: Clean up every (min) |
| city_port | City: Port |
| city_idle_min | City: Close when unused (min) |
| ceo_watch_min | CEO: Watch every (min) |

`agent_conf.py` SETTINGS and `.claude-plugin/plugin.json` userConfig stay in sync; descriptions stay at most 200 characters, plain words first.

## Base
After helper-model-apply merges (it adds `worker_model` and changes the model rows).
