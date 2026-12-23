# Setup and settings
Read when: you set up a repo, read or change a setting, put a number in code, or pack a repo for cloud sessions.

- Numbers that are not settings are fixed constants in `bin/agent_conf.py`. Never hard-code

## S1. Settings
- Settings live only in /plugin -> Installed -> auto-pipeline -> Configure (user level, one setup for every repo; the plugin is a developer workflow); `/auto-pipeline:settings` and `agent-settings.sh` only show them. The user's `~/.claude/settings.json` is their shared root: read order root, profile Configure, env, default; a held restore or a "(root kept)" line is told at the start, keep a profile value with `agent-settings.sh take <key>`. Old repo or machine settings files move into Configure once, each move said. A cloud session (no plugin) runs the defaults
- New terminals use the "Permissions: Permission mode" setting as is (default bypassPermissions).
- Repo facts (core paths, guard tests, test commands, edge list, real-data access, `api_paths`, `ui_paths`, `contract_paths`, `db_copy`, `db_runbook`, `review_docs`, `prerelease_branch`, `deploy_branch`, `child_repos`, `managed_repos` (a hub's `<name>:<abs path>` list, one-sided, checked by `agent_child.managed`; `agent-init.sh --hub <name>:<path>[,...] [<dir>]` writes it; a hub may be a plain folder with no git: its seat lives in `.auto-pipeline`; such a folder must not sit inside another git repo, init refuses it), `store_*`, `design.*`, `protect_branches`, `doc_folders`, `kept_docs`, `sync_union`, ...) live in the committed `agent_repo.conf` at the main repo root, not in Configure; most keys are described in `bin/agent_conf.py` (`sync_union` in `bin/agent_level.py`, `brand_color` in the spec-page skill, `store_*` in the store scripts), and init writes them
- Setup: init offers to merge the permission rules into `.claude/settings.json` (`agent-init.sh --add-permissions`); agents never hand-edit JSON. The allow lines for a CEO-ordered publish, merge and production push are printed by `agent-settings.sh allow-block` and never written. Under Orca init writes `autoMemoryDirectory` into the git-ignored `.claude/settings.local.json`. After a plugin update the start re-runs the repo-level init once (`agent-init.sh --upgrade`: merge only, backup first, one line per change); user-level settings only after a remembered yes
- Chat history is disposable (Claude Code deletes a transcript idle past `cleanupPeriodDays`, default 30): the agent files are the record, no step reads a transcript older than that
- Update: `/auto-pipeline:update` pulls the new plugin version, reloads this session and prints `auto-pipeline <old> -> <new>`. With the auto update setting on, the start never runs a claude command itself; a failure is printed at every start (`UPDATE FAILED`, `STALE SCOPE`, `UPDATE LOCK`), never silenced

## W17 (settings)
- A Main manager, Task manager or Reviewer model below the floor is refused; the default is used

## Cloud pack
- Installing into a cloud repo: `/auto-pipeline:cloud-pack` (`bin/agent-cloud-pack.sh`; `--update` refreshes bin, PRINCIPLES.md, VERSION and packed skills/agents). A cloud session reads only what is committed: pack, commit, push (the Claude GitHub App must be on the repo), open a new session
- A repo runs the plugin on a machine that has it and the pack in the cloud, never both: every packed hook starts with `agent-pack-off.sh`, which stands down only when the plugin's own start wrote its live marker for this session. A `STALE PACK` line at the start names the `--update` command; the repo's own manager runs it
- Runtime `terminal` (macOS Terminal.app, no Orca): `agent-runtime.sh launch|read|close`; watch and cleanup do not manage these sessions, read and close them by hand
