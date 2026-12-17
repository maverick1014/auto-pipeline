# Self audit and clean-up, 2026-12-17

Owner words (relayed by the CEO, 2026-12-17): self audit and clean up with the plugin's own skills. Remove rubbish, dead code, duplicates and superseded parts; simplify flows. Owner-dated rules are LISTED, not removed. Commits must be revertible. Gates and the full run must be green.

Slice 1 (branch `self-audit-1217`): the audit table, the dogfood move-list, the flow candidates, and the removal of dead code with zero callers. Nothing else is changed.

This repo is public. The dogfood move-list below is therefore in general terms only: no other repo's name, no memory file name, no settings content. The exact items are in the local todo lines.

How the items were found (the plugin's own tools plus one grep scan):
- `agent-cleanup.sh` (dry run, changes nothing) and `agent-cleanup.sh --files` (dry run).
- A scan that counts every word of every file and lists each `def` in `bin/*.py` and each `name() {` in `bin/*.sh` whose name appears once (its own definition). Tests, docs, skills and rules are in the count, so a name used only by a test is not listed.
- A scan that lists every `bin/` file no other file names (none found).

## 1. Audit table

| item | kind | evidence | action |
|---|---|---|---|
| `_split_items` in `bin/agent_conf.py` | dead | one word hit in the whole repo: its own `def` (`bin/agent_conf.py:706` at base f9f55b6) | removed in this branch |
| `pkg_roots` (a method) in `bin/agent_level.py` | dead | one hit: its `def` (`bin/agent_level.py:1390`); `package_of` and `inherited_deps` next to it call `manifests()` directly | removed in this branch |
| `read_seen` in `bin/agent_model.py` | dead | one hit: its `def` (`bin/agent_model.py:224`); every caller uses `read_seen_info` | removed in this branch (`read_seen_info` stays) |
| `canonical_line` in `bin/agent_owner_order.py` | dead | one hit: its `def` (`:438`); callers use `canonical_match` | removed in this branch (core path: CORE REVIEW) |
| `question_stands` in `bin/agent_owner_order.py` | dead | one hit: its `def` (`:443`) | removed in this branch (core path: CORE REVIEW) |
| `line_bytes` in `bin/agent-start.sh` | dead | one hit: its definition (`bin/agent-start.sh:1067`); `bytes_sum` is the live one | removed in this branch |
| `text_bytes` in `bin/agent-start.sh` | dead | one hit: its definition (`bin/agent-start.sh:1069`) | removed in this branch |
| `do_POST`, `do_OPTIONS` in `bin/agent_city.py` | dead (false alarm) | one word hit each, but they are `http.server` handler methods the framework calls by name | kept: called by the framework |
| `bin/` files nobody names | dead | the scan found none | kept: nothing to remove |
| two idea lines that name a file that no longer exists | rubbish | `agent-cleanup.sh --files` rows I1 and I2 | todo: the owner picks them with `agent-cleanup.sh --files --yes I1,I2` (nothing is removed without his --yes) |
| leftover task worktrees, on the laptop and on the second machine | rubbish | `agent-cleanup.sh` kept table: unpushed, unmerged, or uncommitted changes | todo: they belong to other open tasks; the main manager closes each one when its task ends |
| `CLAUDE.md` and `AGENTS.md` | duplicate (false alarm) | `AGENTS.md` is a symlink to `CLAUDE.md` (`ls -l AGENTS.md`), one file | kept: the symlink is the entry for other tools; `tests/test_init_on_upgrade.py:175` guards it |
| `_parse_old` and `_helper_candidate` in `bin/agent_conf.py` | not superseded | `_parse_old` is the live general parser of the user file (`bin/agent_conf.py:546`, `:840`); `_helper_candidate` only maps three old helper keys forward | kept: live code and a migration |
| `todo level` and `todo add --level <A-D>` | superseded | `bin/agent-file.sh:5,9,141,142`: "old callers only (levels are gone, use todo checks)"; no caller in `skills/`, `rules/`, `agents/`, `PRINCIPLES.md` or any other `bin/*.sh` | todo: remove with its tests and the old data read in a task of its own (it touches the stored line format, more than dead code) |

Counts: 7 dead removed, 1 dead false alarm kept, 2 rubbish idea lines (owner's --yes), 1 rubbish group of worktrees (not ours to remove), 1 duplicate false alarm kept (symlink), 1 old-config item kept (live), 1 superseded (todo).

The test `tests/test_dead_code_removed.py` greps the tracked files and fails when any removed name comes back. Each removal is its own commit and reverts cleanly (revert the commit, then drop the name from the test list).

## 2. Owner-dated rules (LISTED, none removed)

| rule | where | date |
|---|---|---|
| Dogfood the plugin, highest rule | `CLAUDE.md:1` | owner 2026-12-17 |
| Never use or log into another person's or company's account on production to try anything | `PRINCIPLES.md:53` | owner 2026-12-15 |
| Small tasks run side by side, never share a checkout | `rules/routing.md:12` | owner 2026-11-25 |
| One prompt, one action; DATA CHECK + OWNER SIGN exception | `rules/approval.md:11` | owner 2026-12-01 |
| Approval scope: one verified yes covers what his words mean | `rules/approval.md:12` | owner 2026-12-16 |
| Store release skills need his word at each store step | `rules/approval.md:20` | owner 2026-12-16 |
| Short and numbered answers count as one numbered line | `rules/approval.md:40,41` | dated in the line |
| CEO may answer the permission prompt of an agent pane it launched | `rules/ceo.md:22` | owner 2026-12-17 |
| Docs-only change merges and publishes with no test run | `rules/branches.md:23`, `rules/checks.md:11` | owner 2026-12-16 |
| A red full run with only "test out of date" failures does not block a release | `rules/branches.md:24` | owner 2026-12-15 |
| Main manager role line | `rules/roles.md:5` | dated in the line |
| Waiting is never inside work, the tail or a forecast | `rules/time.md:11` | owner 2026-11-26 |
| `guide/` holds user pages with its own README | `rules/files.md:13` | owner 2026-11-30 |
| Only docs the plugin wrote are offered for clean-up; others are kept | `rules/files.md:16` | owner 2026-12-17 |
| A gap that affects the result is a todo, never an idea | `rules/files.md:45`, `rules/checks.md:10` | owner 2026-11-27, 2026-12-16 |
| One concrete next action in a report | `rules/human.md:23` | main manager 2026-11-26, owner may veto |
| Decide shape: `ask --opt --rec --why` | `rules/human.md:28` | owner 2026-12-17 |
| Few numbers, one table of five rows at most | `rules/human.md:49,50` | dated in the line |
| No task runs the full suite; MODULE TESTS is the largest per-task check | `rules/checks.md:50` | owner 2026-11-25 |
| A doc with phases writes each later step `FOLLOW-UP: <task> after <gate>` | `rules/checks.md:69` | owner 2026-12-15 |
| Close-case report to the upper level | `rules/close-case.md:8` | dated in the line |
| `/design-plan`: plan from the flow, not from the owner's idea | `skills/design-plan/SKILL.md:5` | owner 2026-12-01 |
| `/flow-diagram`: the owner-approved way | `skills/flow-diagram/SKILL.md:5` | 2026-11-27 |
| `/merge` batch step 9 | `skills/merge/SKILL.md:45` | dated in the line |

All kept: owner-dated. Two of them pull against each other and are flagged under section 4 (candidate 5).

## 3. Dogfood move-list (memory or hand-made fixes the owner's machines rely on)

Read only. Sources: the auto-memory of this repo, the memory of other repos where it holds an agent rule, and the permission lines and settings of the user, profile and repo settings files. Nothing was edited. Exact names and values are in the local todo lines, never here.

| item | where it lives today | what the plugin covers today | what is missing | todo (local) |
|---|---|---|---|---|
| Every job and agent goes to the second machine first, the laptop last | a memory of this repo (owner, 2026-11-27) | tests and builds: the "Full run machine" setting (`bin/agent_conf.py:117`), `agent-test-run.sh --remote-ok`, `rules/resources.md:8`, `agent-room.sh check` | new agent panes and task managers on the second machine first; the room check before dispatch | `dogfood-agents-pc2-first` |
| Temporary trial: related tests only, no batch full run | a memory of this repo (owner, 2026-11-27) | `rules/checks.md:50`; the nightly on the second machine by the same setting; `agent-nightly.sh --release-ok` | the memory is out of date against the owner's 2026-12-17 "one full run at batch end"; the plugin text must carry the current rule, then the owner deletes the memory | `dogfood-trial-memory-retire` |
| Seat commands allowed without typing | hand-made permission lines and an auto-mode allow text in the user settings (owner, 2026-10-07) | `agent_user_settings.py` writes `ALLOW_LINES` (push, PR merge, cleanup, subagent launch) and the production-DB lines | the seat-command lines and the auto-mode text are not written by init; a new user is asked every time | `dogfood-seat-allow-lines` |
| Merge and plugin-cache read permission lines | hand-made permission lines in the user settings | the merge-deputy line in `ALLOW_LINES` covers the merge in prose for auto mode | the exact allow rules for the case without bypass | in `dogfood-seat-allow-lines` |
| Pinned old plugin paths, and a broad delete permission line | hand-made lines in a user settings file and a repo-local settings file | a statusline launcher that picks the newest installed version (`agent_user_settings.py:66-74`), `repair_statusline`, the wildcard form of the seat lines | one default config still holds a pinned old path (the repair did not reach it); no audit flags a hand-made pinned version or a broad delete permission | `dogfood-stale-settings-paths` |
| The CEO checks a repo runs its own plugin version before first contact | a memory of the CEO's repo (owner, 2026-12-15) and that repo's preference text | `rules/ceo.md` (registry, watch, relay) | no step that reads a repo's plugin version and orders the update | `dogfood-ceo-plugin-version-check` |
| A production-DB read stopgap line (CEO) | not found in any readable settings file | `agent_user_settings.py apply --prod-db create,read|none` writes the production-DB lines | nothing found missing | none |
| Plugin options in the user settings | the owner's settings | the Configure settings (`bin/agent_conf.py`), personal keys never written into a repo | nothing: these are the plugin's own settings | none |
| Memory of other repos that holds agent rules (autonomy, worktree isolation, production access, generation permission) | memory of those repos | `permission_mode`, `rules/worktrees.md`, `rules/routing.md:12`, `PRINCIPLES.md:53` | these are those repos' own facts, not plugin gaps | none |

Todo lines added: 5 (names above).

## 4. Flow simplification candidates (not changed in this slice)

1. Many small clean-up scripts: `agent-cleanup.sh` (`agent_cleanup.py` 1532 lines plus `agent_cleanfiles.py` 999), `agent-housekeep.sh` (816), `agent-disk-clean.sh` (458), `agent-idle-close.sh`, `agent-room.sh sweep`. Each has its own list, apply and state line (`bin/agent-housekeep.sh:1`, `bin/agent-disk-clean.sh:1`, `agent-cleanup.sh -h`). One list/apply entry with kinds would cut what a new user has to learn.
2. Legacy level API: `todo level`, `todo add --level`, old 0-4 read, copied to `level=` in done lines (`bin/agent-file.sh:5,9,141,142`). Zero callers in skills, rules, agents or other scripts. Removing it shrinks the 2410-line `agent-file.sh` and the done-line format.
3. Release path split in three: `agent_promote.py` (887 lines), `agent_release.py` (448), `agent_nightly.py --release-ok` (3392); `skills/merge/SKILL.md:45` chains them at batch end. One release step list that calls the others would give a user one command.
4. Three watchers: `agent_watch.py` (2275), `agent_ceo_watch.py` (395), `agent_watchfile.py` (228), each with its own sweep and state signal. A shared sweep core would remove repeated state-file handling.
5. Test-run rules pull two ways: `rules/checks.md:50` (2026-11-25, no task runs the full suite), a temporary memory (2026-11-27, no batch full run), and the owner's 2026-12-17 order of one full run at batch end, which `skills/merge/SKILL.md:45` already does through `agent-nightly.sh`. One sentence in `rules/tests.md` for "per task / per batch / release" would replace the three sources.

## 5. Checks of this branch

- EXAMPLES TEST: `tests/test_dead_code_removed.py` (each removed name has no reference left in the tracked files). Written first, red on the base, green after the removal commits.
- GUARD TESTS: `tests/test_rules_text.py`, `tests/test_rules_structure.py`.
- RELATED TESTS: the test files of the touched modules.
- Core paths touched (`bin/agent_owner_order.py`, `bin/agent_conf.py`): CORE REVIEW and PR REVIEW are for someone else.
- Owner order 2026-12-17: one full run at batch end, not in this slice.
