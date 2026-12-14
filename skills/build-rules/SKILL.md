---
name: build-rules
description: Set up or audit a repo's rule documents (CLAUDE.md, ARCHITECTURE.md, UI_STANDARD.md, ADRs) and check that agents read and follow them. Use when the human asks for it; manual only, never on a timer.
---
# /build-rules: set up or audit a repo's rule docs (requirements/repo-rules.md)

Words to the human: the Language setting. File names, commands and paths stay as printed.

Two modes: **setup** (no rule docs, or poor ones) and **audit** (rule docs exist; report drift). Run by hand only.

## Doc set

Never create an empty doc: create one only when its first real content exists. Templates are in `${CLAUDE_PLUGIN_ROOT}/skills/build-rules/templates/`.

| File | Rule |
|---|---|
| `CLAUDE.md` | At most 200 lines: commands, must-know facts, one pointer line per doc below with "when to read". Template `CLAUDE.md` |
| `AGENTS.md` | Only when other tools use the repo. A symlink to CLAUDE.md or a one-line pointer. Never a second copy |
| `ARCHITECTURE.md` | The map: modules, where things live, data flow, invariants. No step-by-step text. Template `ARCHITECTURE.md` |
| `UI_STANDARD.md` | Only in a repo with UI. The 10 sections. Template `UI_STANDARD.md` |
| `CODING_STANDARDS.md` | Only when first needed: rules that need judgement, not a linter. The reviewer reads it |
| `GLOSSARY.md` | Only when first needed: terms (1-2 sentences) and words to avoid |
| `docs/adr/NNNN-slug.md` | Only for a decision that is hard to reverse, surprising, and a real trade-off. 1-3 sentences. A superseded ADR is deleted. Template `adr.md` |
| hooks, lint, CI | Every must-always rule. Prose cannot enforce it |

## Checks

Run 1-4 by default. Check 5 only on request.

1. **Static lint**: `${CLAUDE_PLUGIN_ROOT}/bin/agent-rules-lint.sh` (`--json` for JSON, `--hints` to add the hint lines). The doc set is the repo fact `rule_docs` when set. Flags: CLAUDE.md over 200 lines, pointer to a missing file, AGENTS.md as a second copy, empty doc, stale backticked path, same rule sentence in two docs, ADR marked superseded, a must-always rule in prose only (hint, only with `--hints`). Agent files under `agents/` may share a line.
2. **Load map**: `${CLAUDE_PLUGIN_ROOT}/bin/agent-rules-sessions.sh loads`. Each rule doc with its load count and reasons, and the docs never loaded.
3. **Transcript audit**: `${CLAUDE_PLUGIN_ROOT}/bin/agent-rules-sessions.sh sessions [--last N]`. Per pointer doc with a scope, the sessions that edited in that scope before the doc was read or loaded. Say in the report: reading a doc is not obeying it.
4. **Diff audit**: first `${CLAUDE_PLUGIN_ROOT}/bin/agent-file.sh todo add "repo-rules-audit" small "<one line>" <est>` (the board guard refuses a launch with no open todo line); launch the plugin `reviewer` agent with the description `repo-rules-audit Review`, fresh context, on the last N commits (default 20) against the rule docs; at the end `todo drop "repo-rules-audit" "audit run"`, never `todo done`, so the estimator does not learn from an audit. The order to the reviewer says "audit". It reports rule breaks only, each with file:line and the rule broken, never style. A repo with a UI standard doc (the repo fact `ui_standard`, default `UI_STANDARD.md`) gets its UI diffs checked against it.
5. **Golden task** (on request only): a fresh agent does one small real task; grade the result against the rules. No script.

A script missing or failing: say so in the findings, go on with the other checks.

## Flow

1. Explore the repo, run checks 1-4, show ONE numbered findings list (rules/human.md). Each item has a recommendation.
2. A dead path or pointer is fixed directly, and listed as done, only when its new place is certain (`git log --follow` or exactly one file of that name finds it). The fix updates the path; it never removes text. A path with no certain new place (a runtime file missing from a fresh clone, say) goes into the numbered list.
3. The human picks items ("1A 2B").
4. Drafts are short, built from the templates. The human confirms each one before it is written.
5. Commit on the repo's working branch. Never publish.

## Privacy

- Transcripts and load logs never leave the machine.
- Reports hold counts, short session ids and repo-relative paths only: no prompt text, no user names, no home paths.
