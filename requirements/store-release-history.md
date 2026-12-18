# store-release-history: the store skills keep a per-repo release history file

Owner words (2026-12-09 09:21, typed in the pos-app-next session, relayed by its main manager, OWNER ORDER verified here): "for this one please let autopipeline manager do as a general rules, so when publish it will auto updated the doc ya."

"The doc" is a per-repo release history file. pos-app-next keeps one by hand (`releases/RELEASES.md`, 91 lines; its shape came to this repo as a copy from the pos-app-next manager; this repo never reads pos-app-next). The plugin now owns the shape and the step that keeps it current, so every app repo gets it.

## What ships

- Repo fact `store_release_history` in the app repo's `agent_repo.conf`: the file path from the repo root (pos-app-next: `releases/RELEASES.md`). Unset → every command and both upload scripts print `RELEASE HISTORY: skipped: store_release_history is not set in <conf>` and go on (exit 0). Never silent.
- `bin/store-release-history.py` (python3, stdlib only), reads the facts as the store scripts do (`STORE_CONF`, else `<git top>/agent_repo.conf`; `store_symbols_dir` default `crash-symbols`). It edits the file in place (tmp + rename), changes only the cells and rows it names, prints one `RELEASE HISTORY: <file>: <what changed>` line and `commit it with this step's push`. It never commits or pushes: the agent does.
- Both skills get a "Release history" section: the fact, the events, the commands, where the facts come from, the commit rule. Both upload scripts print one `RELEASE HISTORY:` line at the end of every run, also `--dry-run`: set → the exact `record` line to run once the event is confirmed (version and build filled when the script knows them, iOS from the IPA); unset → the skipped line.
- One line in rules/setup.md (the fact, in the store facts list), one in rules/map.md (the script).

## The file (plugin shape; tables are found by their header row, never by heading text)

A new file is created from a template with no app or company value: `# Release history`, a short "how to keep it current" paragraph (facts from their source; a fact nobody recorded is written `not recorded`; never guessed), then:

1. `## Now (<d Mon yyyy>)`: header `| | Android (Google Play) | iOS (App Store) |`, row `Live in the store`. Other rows a repo adds by hand stay untouched, except a row whose label ends with `latest / min / force` (the gate command fills it).
2. `## Releases`: header `| Version (build) | Build commit | Built | Google Play | App Store | What changed |`. One row per version, newest on top. Version cell `**<v> (<b>)**`; a row matches by the text without `*`.
3. `### Builds that never reached a store`: header `| Build | Commit | Why |`.
4. `## Version gate changes`: header `| Date | Platform | Latest | Min | Force | Why |`, newest on top. (An app's own update gate: latest version, minimum supported, forced update. The heading may differ in a repo; the header row decides.)

An existing file keeps every line the command does not touch, its headings included (pos-app-next's "`pos_app_release` changes" heading stays). A table the command needs and the file lacks is appended at the end with its template heading.

## Commands

- `record --store play|ios --event upload|submit|publish|release|withdraw --version <v> --build <b> [--track <t>] [--note "<text>"] [--changed "<text>"] [--built <YYYY-MM-DD>] [--date <YYYY-MM-DD>]`
  - Store cell = the newest event (git keeps the history): upload `Uploaded to <track> <d Mon>` (iOS: `Delivered <d Mon>`), submit `Submitted <d Mon>`, publish `Published <d Mon>`, release `Released <d Mon>`, withdraw `**Never shipped.** Withdrawn from review <d Mon>`; `--note` adds ` (<note>)`. A store with no event yet: `not yet`.
  - Build commit: first 8 characters of `<symbols>/<v>+<b>/BUILD_SHA.txt`; when `BUILD_SHA-ios.txt` is there and differs: `` `<a>` (Android), `<i>` (iOS) ``. No file → `not recorded`.
  - Built: `--built`, else the author date of the commit that added BUILD_SHA.txt, else `not recorded`. Kept once set.
  - What changed: `--changed` sets it; a new row without it gets `not recorded`; an existing cell is kept.
  - publish or release also sets that store's `Live in the store` cell to `**<v> (<b>)**, <published|released> <d Mon>` and the `## Now (...)` date.
- `gate --platform android|ios|both --latest <v> --min <v> --force true|false --why "<text>" [--date ...]`: a new top row (`<d Mon yyyy>`); the Now `latest / min / force` row's cell(s), when that row exists. The values are read back from the app's gate (the owner's words or the live endpoint), never from a brief: the skill says so.
- `never --version <v> --build <b> --why "<text>"`: a row in the never-shipped table (commit as in record).
- Dates default to today; `--date` overrides. Bad arguments, an unreadable file, or a table header that cannot be parsed stop with one line naming it, before anything is written.

## Rules the skills keep

- Events that record: upload (after the script's success line is seen), submit for review, publish / release, withdraw, a never-shipped build, every gate change. Each after the event is confirmed on screen or in the owner's words, never before.
- Store status from the console or the owner's own words, never from a brief. A fact nobody saw: `not recorded`.
- Commit the file in the same push as the step it records: an upload goes in the crash-symbols commit; a later event is its own commit `release history: <v> (<b>) <store> <event>` on the branch the crash-symbols commits go to.

## General, never company-specific

This repo is public. The template, the script, the tests and the skill text hold no app or company value (no package, URL, table name, product name). Test fixtures use invented values. The existing no-company-value test covers `bin/store-*` and `skills/store-*`.

## Examples (each one a test)

| # | Input | Expected |
|---|---|---|
| 1 | fact unset, `record ...` | skipped line, exit 0, no file |
| 2 | fact set, no file, `record --store play --event upload --track internal --version 1.2.0 --build 7 --changed "X"`, BUILD_SHA.txt `abcdef1234...` | file from the template; top Releases row `**1.2.0 (7)** \| \`abcdef12\` \| <built> \| Uploaded to internal <d> \| not yet \| X` |
| 3 | same, no BUILD_SHA.txt, no --changed | commit `not recorded`, what changed `not recorded` |
| 4 | row exists, `--store play --event publish` | only the Google Play cell changes to `Published <d>`; Now Android `Live in the store` = `**1.2.0 (7)**, published <d>`; Now heading date updated |
| 5 | `--store ios --event release --note "manual release"` | App Store cell `Released <d> (manual release)`; Now iOS cell set |
| 6 | BUILD_SHA-ios.txt differs | commit cell names both |
| 7 | `--store ios --event withdraw` | App Store cell `**Never shipped.** Withdrawn from review <d>` |
| 8 | `gate --platform both --latest 1.2.0 --min 1.1.0 --force false --why "W"` | new top gate row; Now `latest / min / force` row both cells `1.2.0 / 1.1.0 / false` when the row exists, else untouched |
| 9 | `never --version 1.2.0 --build 6 --why "held"` | row in the never-shipped table |
| 10 | a fixture shaped like the pos-app-next file (invented values, custom gate heading, extra Now rows, a row `1.0.2 (13 / 12)`) | after record + gate, `diff` shows only the touched cells, the new rows and the Now date |
| 11 | each upload script, `--dry-run`, fact set / unset | one `RELEASE HISTORY:` line: the record command / the skipped line |
| 12 | skills, rules/setup.md, rules/map.md | the fact and the script are named |
