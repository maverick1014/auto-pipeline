# repo-rules

A skill that sets up or audits the rule documents of a repo, and checks whether agents really read and follow them.

## Owner words

- 2026-12-04: the pain: a repo's rule docs were never tidied, and nobody checked that agents read them, so agents did work the team did not expect.
- 2026-12-04, his answers to the design questions:
  - 1: the name `/auto-pipeline:repo-rules` is ok.
  - 2 and 3: research the doc set and the checks, then propose them.
  - 4: list first, he picks; pure staleness is fixed directly.
  - 5: manual only, no cron.
  - 6: "let me review first", so there is no publish and the target is the working branch.
- 2026-12-04, final answers:
  - Doc set as researched. UI_STANDARD.md is kept (Option 2), with a pointer in CLAUDE.md.
  - UI_STANDARD.md has all 10 sections.
  - Checks 1-4 run by default; check 5 only on request.
  - Drafts are short, and the owner confirms each one.
  - Superseded ADRs are deleted (git keeps the history).
  - The reviewer checks UI diffs against UI_STANDARD.md.
- 2026-12-07: "can start now" (hold lifted).

## Modes

- **setup**: a repo with no rule docs, or poor ones.
- **audit**: a repo with rule docs. It reports drift against the doc set and the checks below.

Both modes are run by hand only, never on a timer.

## Doc set

Never create an empty doc. Create a doc only when its first real content exists.

| File | Purpose | How the agent gets it |
|---|---|---|
| `CLAUDE.md` | At most 200 lines. Commands, must-know facts, and one pointer line per doc below that says when to read it | Loaded every session |
| `AGENTS.md` | Only when the repo also serves other tools. It is then a symlink to, or a one-line pointer to, CLAUDE.md. Never two different copies | Loaded by those tools |
| `ARCHITECTURE.md` | The map of the code: modules, where things live, data flow, invariants. No step-by-step text | Pointer line |
| `UI_STANDARD.md` | Only in a repo with UI. Has the 10 sections below | Pointer line; the reviewer reads it for UI diffs |
| `CODING_STANDARDS.md` | Only when first needed. Rules that need judgement, not a linter | Read by the reviewer |
| `GLOSSARY.md` | Only when first needed. Project terms, 1-2 sentences each, plus words to avoid | Pointer line |
| `docs/adr/NNNN-slug.md` | Only for a decision that is hard to reverse, surprising, and a real trade-off. 1-3 sentences. A superseded ADR is deleted | Pointer line: "ADRs of the area you touch" |
| hooks, lint, CI | Every must-always rule. Prose cannot enforce it | Run by the tool |

## UI_STANDARD.md sections

1. **Sources of truth**: the token file and the component folder. These win over this doc.
2. **Tokens only**: no raw colours, sizes or spacing.
3. **Components to reuse**: one index of name, when to use it, and its path. Search the index before creating a new component.
4. **Layout and responsive**: page shells, breakpoints, and the widths to test (desktop and phone 390).
5. **States**: loading, empty, filtered-empty with a next action, error.
6. **Forms**: labels, validation, errors, autocomplete, and no disabled submit.
7. **Accessibility**: contrast floor 4.5:1 for text, touch target 44px on phone, focus visible. A known gap is listed as a potential issue, not hidden.
8. **Copy and i18n**: tone, the glossary, and no hard-coded strings where the repo translates.
9. **Never list**: the short list of things never to do, gathered from the rules.
10. **Done checklist**: screenshots at the test widths, the states checked, and the a11y output.

## Checks

1. **Static lint** (script `agent-rules-lint.sh`). It flags:
   - CLAUDE.md over 200 lines
   - a pointer to a missing file
   - an AGENTS.md that is a second copy
   - an empty doc
   - a backticked repo path that no longer exists (a stale path)
   - the same rule sentence in two docs
   - an ADR marked superseded
   - a must-always rule written only in prose ("always", "never", "must" with no hook, lint or test named), flagged as a hint
2. **Load map**:
   - The plugin hook `InstructionsLoaded` appends one line per load to `.git/agent_instructions_loaded.log`: time, session, repo-relative `file_path`, `memory_type`, `load_reason`, `trigger_file_path`.
   - `agent-rules-sessions.sh loads` lists each rule doc with its load count and reasons, and lists the rule docs that were never loaded.
3. **Transcript audit** (`agent-rules-sessions.sh sessions [--last N]`):
   - It reads this repo's session transcripts (JSONL in the Claude config dir's `projects/<repo>` folder).
   - For each pointer doc with a scope (UI_STANDARD.md for `ui_paths`, ARCHITECTURE.md for any code edit, ADRs for their area), it counts the sessions that edited in that scope before the doc was read or loaded.
   - Reading a doc is not obeying it. The report says so.
4. **Diff audit**:
   - The skill launches a reviewer with fresh context on the last N commits (default 20) against the rule docs.
   - The reviewer reports only rule breaks, with file:line and the rule broken, never style.
   - A repo with UI_STANDARD.md gets its UI diffs checked against it.
5. **Golden task** (on request only): a fresh agent does one small real task, and the result is graded against the rules. The skill text only, no script.

## Flow

1. Explore the repo, run checks 1-4, then show ONE numbered findings list. Each item has a recommendation.
2. Pure staleness is fixed directly and listed as done: a dead path or a pointer to a moved file.
3. The owner picks items ("1A 2B").
4. Drafts are short. The owner confirms each one before it is written.
5. Commit on the repo's working branch. Never publish.

## Reviewer

agents/reviewer.md gets one line: in a repo with `UI_STANDARD.md`, a diff touching `ui_paths` is also read against it, and each break is reported with its section number.

## Privacy

- Transcripts and load logs never leave the machine.
- Reports hold counts and repo-relative paths only: no prompt text, no user names, no home paths.

## Tasks (parallel, each its own fast lane)

- **repo-rules-skill**: `skills/repo-rules/SKILL.md`, templates `skills/repo-rules/templates/` (CLAUDE.md, ARCHITECTURE.md, UI_STANDARD.md with the 10 sections, adr.md), the reviewer line, and a rules/map.md row. Docs.
- **repo-rules-lint**: `bin/agent-rules-lint.sh` (+ python helper if needed) and tests. Examples 1-7.
- **repo-rules-sessions**: the `InstructionsLoaded` hook (hooks/hooks.json + a small logger script), `bin/agent-rules-sessions.sh loads|sessions`, and tests. Examples 8-9. CORE REVIEW, because it adds a hook.

The skill calls the scripts by these names and flags. Each task keeps to its own files.

## Examples (EXAMPLES TEST)

1. CLAUDE.md of 250 lines gives one finding, `CLAUDE.md: 250 lines (max 200)`, and exit 1.
2. CLAUDE.md pointing to `docs/missing.md` gives the finding `pointer to a missing file: docs/missing.md`.
3. An AGENTS.md beside CLAUDE.md with different content, and not a symlink or one-line pointer, gives a finding. A symlink gives none.
4. A doc with only headings gives the finding `empty doc`.
5. A backticked path `src/old.ts` that does not exist gives the finding `stale path`.
6. The same rule sentence in CLAUDE.md and ARCHITECTURE.md gives the finding `said twice`.
7. A clean sample repo gives no findings and exit 0. `--json` prints the same findings as JSON.
8. Transcript audit:
   - Fixture 1: an Edit of `apps/web/x.tsx` (with `ui_paths=apps/web/**`) before any Read or load of UI_STANDARD.md counts as 1 "UI edit without the standard".
   - Fixture 2: Read first, then Edit, counts as 0.
   - The output has no prompt text and no home path.
9. Load map:
   - The hook logs a payload with file_path, memory_type and load_reason as one line, and always exits 0.
   - `loads` shows each doc with its count and reasons.
   - A rule doc that was never loaded is listed as `never loaded`.
10. Every new shipped file holds no private value: no email, no 10-or-more-digit id, no company or product name.

## Not in scope

- A timer or cron.
- A golden-task runner script.
- Checks across repos.
- Rewriting a repo's rules without the owner's pick (pure staleness is the only exception).
