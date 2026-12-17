# init-user-settings: init sets up the user-level permission settings

Status: written from the owner's words, relayed by the registered CEO (maverick-ai, pid 81535) on 2026-12-17. The doc only writes them down.

Why (CEO audit, 3 weeks, all repos): about 210 actions were blocked. The root causes all sit in user settings that init never touches:
- defaultMode is not auto;
- autoMode.environment describes an unrelated repo, so push and merge look untrusted;
- autoMode.allow has no pipeline actions;
- on Orca, the profile's projects dir is a symlink to ~/.claude/projects, so a memory-file write counts as "outside the working directory".

## Owner decisions (typed 2026-12-17 in the CEO window)

1. "1. yes": init MAY write ~/.claude/settings.json after the user says yes. This replaces the old rule "init never writes it".
2. "no need to ask ya, default the agent is already being open by the manager, then the manager or ceo should have the authority to allow it, thats why we called as autopipeline."
3. "this one can do a setting, and let the user select. for the prodcution db access (if have), then give checkbox to choose. wherher CRUD, let them pick themself, if no pick means totaly cannot auto use for the product db, need human approve will do"
4. "3. ok": add a permission audit.

## Rules

A. init-user-settings (`agent-init.sh`; the settings skill shows the result):
- It asks the user once. On yes it backs up settings.json, merges only (every other key is kept), refuses invalid JSON, and prints exactly what changed. On no it changes nothing and prints the block.
- It writes:
  - skipDangerousModePermissionPrompt true;
  - permissions.defaultMode auto;
  - autoMode.environment, generated from the git remotes of the chosen repos: trusted GitHub orgs and repos, local repo paths, machines, the multi-agent setup, and production targets marked sensitive;
  - the standard autoMode.allow lines: push feature/fix/release/ap-* branches, open PRs, merge-deputy merges a gated PR (including --admin), cleanup of its own worktrees, branches, panes and scratchpad, and launching pipeline subagents;
  - on Orca only, and only when the profile's projects dir is a symlink: additionalDirectories with the real projects dir, plus Edit/Write allow on */memory/** for both path spellings.
- It works for plain and cloud runtimes too, skipping the Orca-only parts.
- Reference: the owner's current machine settings already hold these. Read them; never rewrite them during development.
- Production DB (decision 3): a Configure setting with multi-select checkboxes Create / Read / Update / Delete. It is shown only when the repo has production DB access, and init asks it too.
  - Default is nothing ticked: no automatic production DB use at all, so every production DB action needs the human's approval.
  - Each ticked verb becomes an autoMode.allow line: Read = SELECT/SHOW/EXPLAIN, Create = INSERT, Update = UPDATE, Delete = DELETE.
  - DDL (ALTER/DROP/TRUNCATE) and dumps always stay soft_deny.
  - Credentials are never printed.

B. manager-answers-prompts (decision 2): always written, never asked.
- A main manager or the CEO may answer the permission prompt or question of an agent pane it launched itself (orca terminal send: 1/2/arrow/yes/no).
- It may launch claude panes with --permission-mode auto or bypassPermissions.
- Workers, deputies and subagents never approve for others.
- This replaces the 0.69.x "only a human answers a permission prompt" wording for panes the manager launched. A pane the manager did not launch still goes to the human.

C. permission-audit (decision 4): `agent-init.sh --permission-audit`.
- It scans recent transcripts: CLAUDE_CONFIG_DIR/projects, following symlinks, default 21 days.
- It looks for denied tool calls: a classifier reason, a human rejection, the built-in rm check, a Chrome prompt timeout.
- It groups them by reason, tool and repo, and prints a table plus a fix hint per group.

Publish: approved after the gates pass, by owner decisions 1 and 3, as relayed by the registered CEO.
