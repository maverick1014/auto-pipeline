---
name: spec-page
description: Make a spec page as an Artifact in the standard format: new feature, improvement, analysis report, flow explanation, owner questions, test checklist or reference list. Use when someone asks for a spec, a mock page, a feature discussion page, an analysis or report page, a flow explanation, a page of questions to answer, a test checklist for a tester, or a lookup list, as an Artifact.
---

# Spec page

One format for every spec page, so each reads the same way and is easy to follow. Copy the sample of the type, not this text, when in doubt.

## 1. Pick the type

| Type | Use it for | Sample |
|---|---|---|
| New feature | Something that does not exist yet; usually touches 2+ apps | `examples/new-feature.html` |
| Improvement | A change to a page that exists | `examples/improvement.html` |
| Analysis report | Numbers that answer a question | `examples/analysis/` (Data type: index.html + CSV) |
| Flow explanation | How something works, step by step | `examples/flow.html` |
| Owner questions | A list of open questions to answer | `examples/owner-questions.html` |
| Test checklist | A person testing on the real device | `examples/test-checklist.html` |
| Reference list | A full list people look things up in | `examples/reference-list.html` |

- Samples are in this skill folder, all about one made-up bakery. Each sample's body is `examples/src/<name>.body.html`; its build line is in `examples/src/manifest.txt`.
- "Design options" is not a type: a New feature or Improvement shows its looks in its own Design options section.

## 2. Before you build

- **Real data only.** Every number, row, screen and question comes from a source you can name. No real data: ask; never fill in a made-up example.
- **Never draw a screen without a real reference**: a screenshot of the real app, the owner's screenshot, or the owner's own mock (follow it, do not redesign it). No reference: an empty "No mock yet" box.
- **A rule you thought of yourself is an open question** on the page, never a written rule, until someone answers it.
- Read the repo's UI standard doc before any mock, if it has one (repo fact `ui_standard` in `agent_repo.conf`, default `UI_STANDARD.md`). Mock controls follow it.
- Mock only a screen whose layout changes. One more row in an existing list follows the existing UI: listed as "No new screen", no mock.

## 3. Writing

- **Visual first, text last**: a chart, table, diagram, number tile or mock before words. Words left over are labels and short points.
- **Points, not paragraphs**, everywhere, the lede included.
- Name things the way the reader knows them, never by an internal code, batch or table name.
- Colour so the page is not all white: one colour per actor, tinted yes/no panels, orange for anything blocking.
- Theme: the standard neutral tokens, light and dark. Brand colour: repo fact `brand_color=#RRGGBB` in the repo's `agent_repo.conf` (read by `build.sh` from the repo it runs in). Unset: the standard blue. A bad value: one warning, standard blue.

## 4. The shared frame (all types but the analysis report)

Order:

1. **Sticky bar at the very top**: page tabs (when there are 2 views) + section tabs. A click scrolls the section under the bar; the tab in view is lit.
2. **Header**: type chip, tags (product, card, code, **date as a tag**), title, lede as points.
3. **Facts row**, one row: For · Status · Pending decisions ("N Open of M", plus "N Blocker" in orange only when above 0) · Stage. Test checklist has no facts row; reference list uses Covers · As of · counts · Source.
4. **What we need from you**, only on a page that needs a decision: New feature and Improvement always, any other type only when it has open questions. Test results are not decisions.
5. The type's sections (§5).
6. **Resources needed**: orange cards, "Needs approval" tag; things to buy or approve first. Answered like a decision; unapproved = a Blocker.
7. **Decisions**, answered on the page: **A Approve · B Change · C On hold · D Reject** + a note, saved for everyone.
8. Next steps (numbered), sources.

- Statuses. Page: Draft · Waiting for review · Changes requested · Approved · Building · Released · For information · Parked. Decision: Proposed · Approved · Changed · On hold · Rejected.
- Width: one 1240 px column on every tab. Phone: works at 375 px; tables, diagrams and mocks scroll in their own box or stack into cards; the page never scrolls sideways.

## 5. Per type

**New feature**: one page, two tabs, **Discussion | Mock** (never two pages).
- Discussion: why · what it looks like · how it works (flow diagram, `flow-diagram` skill style) · rules table (the cases that become the first tests) · what each app changes · screens table (mocked / no new screen) · not in phase 1 · resources · decisions + "Spec questions".
- Mock: every changed screen as an interactive full page; a screen switcher, Today / Proposed and Show changes in the top bar.

**Improvement**: same two tabs. Start from the real page today; the Mock tab is the full page (sidebar included), interactive, Today / Proposed. Every change has a rounded red dotted outline labelled NEW / CHANGED, switched by "Show changes". A change asked for during review becomes a new decision, not a silent edit.

**Analysis report**: Claude's **Data** artifact type (`Artifact` quickstart, intent "other"), not the frame. Data in CSV files; the page reads them so every number shows its source. Order: one-sentence answer → what we need from you (if it has decisions) → 4 number tiles → one bar chart (one row per item, numbers printed) → a status table (✓ / ◐ / ✗) → decisions → "How to read this page" folded at the foot. Leave out any chart the reader needs the source document to understand.

**Flow explanation**: flow diagram → a colour legend as whole tinted cards (label, one line, the effect, e.g. "Go Live: blocked") → steps as small tiles (number, name, who acts, blocks or not, "See example →") → one worked example per step, **always a table**, full width. In a table that explains a sum, tint the difference column yellow and what clears it green; the "Left" column has no tint, its text green 0 ✓ / red / blue. No equation blocks.

**Owner questions**: "At a glance" table (#, question, topic, recommendation, live answer) → cards grouped by topic: the question, 1-2 why points, options as a compare table with the recommended row green. A = take the recommendation. Anything that cannot be undone still waits for a yes in chat.

**Test checklist**: for a person on the real device only (agent tests stay in the written spec). No ask, no facts row, no line under the header. Progress tiles (Pass, Fail, Blocked, Not run) → resources needed → tests by area, each with a progress bar. Row: # · Do this · Expect · Result (Pass / Fail / Blocked + note, same buttons as decisions) · Tested (date + name). A case the spec has not settled says "Waits on <question>". Script: the `tests` part.

**Reference list**: generated from one source file, named on the page. Find bar (search, a chip per group with its count, toggles such as "Show removed"), flush under the tabs → the full table, key first and bold; new rows green; removed rows hidden by default, struck through, "→ now <replacement>" → "Changes since the last version": Before (struck) → Now.

## 6. Build

```bash
${CLAUDE_PLUGIN_ROOT}/skills/spec-page/build.sh "<Title>" body.html out.html tabs [views] [decisions] [tests] [components]
```

- Every page gets `tokens.css` + `frame.css` + `components.css` (in `parts/`). The js parts: `tabs` always; `views` for Discussion | Mock; `decisions` for A/B/C/D cards (`.dec[data-id]`); `tests` for a test checklist; `components` = the `window.SpecUI` drawing helpers. An unknown part is refused.
- `body.html` holds the page's own `<style>` (prefix new classes), `<main>`, and its own scripts.
- Title: a 2-4 word name (`<title>`).
- Components (`sp-` classes, `parts/components.css` + `components.js`), pick per situation: stat tiles, bar / column / line charts, data table, status matrix, flow and sequence diagrams, step tiles, state / option / resource / decision cards, option table, test rows, find bar, mock frame, page header, facts row, ask panel, section tabs, badges.

## 7. Check, then publish

1. Render at 1300 px and 375 px, light and dark, with headless Chrome inside an iframe, and look at each. For a page that saves answers, load it once with a stub `window.claude` that returns sample rows.
2. Publish with the Artifact tool. A page that saves answers declares `capabilities: {db: {}, user: {scopes: ["profile"]}}` so it can show who answered; with no name it shows only the date, never "Someone".
3. Pages are private; never share one unless the owner asks.
4. Read answers with `ArtifactData` (`decisions`, `results` collections) when the owner says they answered.
