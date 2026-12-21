# Setup and settings
Read when: you set up a repo, read or change a setting, put a number in code, or pack a repo for cloud sessions.

- Numbers that are not settings are fixed constants in `bin/agent_conf.py`. Never hard-code.

S1. Settings
- Settings live only in /plugin -> Installed -> auto-pipeline -> Configure, user level (Claude Code keeps them in `~/.claude/settings.json` `pluginConfigs`)
- Why: the plugin is a developer workflow, one setup for every repo
- A profile switch leaves Configure empty: an empty profile reads the newest sibling Orca profile's (then `~/.claude`'s) known, non-secret settings, read only, shown as "(from profile <id8>)" with one start line; set them in Configure to keep them
- Configure holds the 29 settings
- Repo facts (core paths, guard tests, test commands, edges, real-data access) live in the committed `agent_repo.conf` at the main repo root, not in Configure (R8)
- Repo facts `child_repos=<name>:<abs path>[,...]` (parent) and `parent_repo=<abs path>` (child): set by `/auto-pipeline:assign-child-repo`, both sides must name each other
- Two more repo facts, globs: `api_paths` (a diff touching one plans SECURITY) and `ui_paths` (with `api_paths` in one diff, plans CONTRACT CHECK); empty, neither
- Optional repo fact `doc_folders` (comma-separated folders or globs of the repo's own docs, e.g. `changelog,qa,docs`): clean-up never lists a file under them; empty = the docs rule alone
- Optional repo fact `kept_docs` (comma-separated folders or globs): docs the repo requires; clean-up shows them as kept (repo rule), never as rows
- Optional repo fact `registry_files` (comma-separated globs, e.g. `apps/api/test/integration/spec-groups.json`): a data file of the repo's tests that is no test config; a change plans the tests that name it, never every module or an owner sign (it wins over `test_config`)
- Optional repo fact `not_db_paths` (comma-separated globs, e.g. `src/migration/**`): paths never counted as a DB migration or schema, whatever their name (a file under a `migration` folder is a DB migration only when it is `.sql`, has a number or timestamp prefix, is `.rb` in `migrate`, or is under `<migration folder>/versions`; a glob with no slash, `*`, `**` or `**/*`, or with a wildcard (`*`, `?`, `[`) in its first path part, is refused; the other items still apply)
- Optional repo fact `protect_branches` (comma-separated globs, e.g. `live-*,hotfix/*`): branches clean-up never deletes, on top of its built-in list (main, master, production, staging, release*, deploy*, develop, gh-pages, the working and production branch, a task base, a branch with a worktree or open PR)
- Two repo facts for the branches (`agent_repo.conf`, shown by `agent-settings.sh branches`; both default to origin/HEAD): `prerelease_branch` (the tested combined branch tasks publish to; the old key `production_branch` is its alias) and `deploy_branch` (the branch a host deploys from; clean-up never deletes it); same branch = a merge is publish and deploy, else published, not deployed (R8 of `rules/branches.md`)
- Two optional repo facts for `/build-rules`: `rule_docs` (comma-separated globs; when set, the lint and `loads` scan exactly these files, empty = the default set) and `ui_standard` (path of the UI standard doc, default `UI_STANDARD.md`; shop-app has `docs/UI_STANDARDS.md`). One optional repo fact for spec pages: `brand_color` (`#RRGGBB`, the accent the `spec-page` build uses; unset = the standard blue).
- Store release facts (the release-playstore and release-appstore skills read them from `agent_repo.conf`; a missing one stops the script with one line naming it): `store_app_dir`, `store_build_args`, `store_android_package`, `store_play_dev_id`, `store_play_app_id`, `store_play_account`, `store_play_notes_langs`, `store_ios_bundle`, `store_ios_apple_id`, `store_ios_team`, `store_ios_notes_langs`, `store_keystore_where`, `store_export_compliance`, `store_demo_check`, `store_symbols_dir`, `store_release_history` (optional: the release history file the store skills keep current)
- Design slot facts (`/auto-pipeline:design-slots`, `bin/agent-design-slots.sh`): `design.brief`, `design.examples`, `design.mock`, `design.domain`, `design.architect` = the name of a `.claude/agents/<name>.md` of the repo; an empty or missing key uses the plugin default `design-<slot>` (`domain` has none and is skipped); any other `design.*` key, or a missing file, is refused with one line
- New terminals use the "Permissions: Permission mode" setting, default bypassPermissions
- `/auto-pipeline:settings` shows them as a table and never changes them
- No settings file in a repo, none on a machine: start and init move an old repo or machine settings file into Configure once (keys still unset there only, a value the human set is never overwritten) and say each move
- A cloud session (no plugin) runs the defaults
- Also holds the watch and housekeep config (`housekeep_interval_min`)
- Context guard: `context_clear_at` (tokens, default 150000, 0 = off) is where a main manager, task manager or CEO saves state, then clears or compacts itself (`rules/context.md`)
- CEO watch: `ceo_watch_min` (default 5, 0 = off) sets how often `bin/agent-ceo-watch.sh` sweeps; silent limit is the constant `ceo_watch_silent_min`
- Setup: init offers to merge the permission rules into `.claude/settings.json` (`agent-init.sh --add-permissions`); agents never hand-edit JSON. Manager default `opus-5.5:high`; `xhigh` is an install choice
- Setup: the allow lines for a CEO-ordered publish, merge and production push are printed by `agent-settings.sh allow-block [<dir>]` (init points to it) (rules/ceo.md); never written
- Setup: under Orca `projects` is a symlink and every memory write asks; init (and `agent-init.sh --memory-dir <dir>`, and a worktree's session start) writes `autoMemoryDirectory` (the real path of the main repo's memory dir) into the git-ignored `.claude/settings.local.json`; a plain terminal gets nothing; known limit: a repo path over 200 characters gets a truncated slug in Claude Code and is not handled
- Setup: init asks all vs selected repos; `agent-init.sh --scope` writes the files; agents never hand-edit JSON
- Setup: Claude Code deletes a chat transcript idle more than `cleanupPeriodDays` (default 30); chat history is disposable, the agent files are the record, so no step reads a transcript older than that (a verify with its transcript gone refuses with one line naming the retention; the gate reads the stored sign); init offers the key after a yes (current value kept, a warning below 2 days), and `--permission-audit` covers min(21, it) days
- Setup: after a plugin update the start re-runs the repo-level init once (`agent-init.sh --upgrade`: merge only, backup first, one line per change, version in `<git dir>/agent_init_version`); user-level settings only after a remembered yes, a new choice is asked once
- Update: `/auto-pipeline:update` (`bin/agent-update.sh`) pulls the new plugin version, reloads this session and prints `auto-pipeline <old> -> <new>`; after the reload the init-on-upgrade change lines show on the next start
- Auto update (setting on): the start runs no claude command; it starts one detached worker (`agent_update.py bgsync`, under the update lock, raw output `plugins/.auto-pipeline-update.out`, result lines `plugins/.auto-pipeline-update.log`) at most once per 10 min (stamp `plugins/.auto-pipeline-update.stamp`) that refreshes the marketplace clone (`claude plugin marketplace update`), runs `claude plugin update` for every installed scope and re-reads `installed_plugins.json`; a scope that fails is retried only after the next fetch. The next start prints the result once (`updated ...`) or each start until fixed: `UPDATE FAILED`, `STALE SCOPE`, `UPDATE LOCK`, `update stamp not written: <cause>`, `UPDATE FAILED: could not start the update worker` or `update worker crashed`; never silence.

W17 (settings)
- A Main or Task manager model below the floor is refused; the default is used (`agent_conf.py`)

Cloud pack
- Installing into a cloud repo: the cloud-pack skill (`/auto-pipeline:cloud-pack`, `bin/agent-cloud-pack.sh`; `--update` refreshes only bin, PRINCIPLES.md, VERSION and packed skills/agents)
- A cloud session reads only what is committed: `git clone https://github.com/maverick1014/auto-pipeline /tmp/ap && /tmp/ap/bin/agent-cloud-pack.sh .`, then commit and push (the Claude GitHub App must be on the repo), then open a new session
- A pack repo runs the plugin on a machine that has it and the pack in the cloud, never both: every packed hook command starts with `agent-pack-off.sh` and stands down only when the plugin's own start wrote its live marker (`agent_plugin_live_<claude pid>` in the git common dir) for this session; anything unproven runs the pack. The start prints one `STALE PACK` line with the `--update` command when the pack is older than the plugin; the repo's own manager runs it in its own repo
- The pack lands in `.claude/auto-pipeline/` (bin, PRINCIPLES.md, VERSION), `.claude/skills`, `.claude/agents`, `.claude/settings.json`, one pointer line in `CLAUDE.md`, the four `agent_*.txt`, `.secrets/`, `AGENTS.md`
