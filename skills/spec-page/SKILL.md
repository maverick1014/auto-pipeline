---
name: spec-page
description: Make a spec page as an Artifact in the standard format: new feature, improvement, analysis report, flow explanation, owner questions, test checklist or reference list. Use when someone asks for a spec, a mock page, a feature discussion page, an analysis or report page, a flow explanation, a page of questions to answer, a test checklist for a tester, or a lookup list, as an Artifact. It is the format for any human-read page made as an Artifact: an introduction or overview of a product or tool, a proposal or pitch to a manager, a presentation page, an explainer. Intro, overview and explainer are a Flow explanation; a proposal with numbers is an Analysis report, or a New feature by its content.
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

- Any human-read page made as an Artifact uses this skill: an introduction, overview or explainer = Flow explanation; a proposal or pitch = Analysis report (numbers) or New feature (a thing to build); a presentation page = the type of its content.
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
- **Language**: every spec page is written in English by default, even when the Language setting is another language (that setting is for chat replies); only when the person asks for another language is the page in it.
- **Points, not paragraphs**, everywhere, the lede included.
- Name things the way the reader knows them, never by an internal code, batch or table name.
- Colour so the page is not all white: one colour per actor, tinted yes/no panels, orange for anything blocking (`.sp-blocknote`: an orange note for something blocking).
- Theme: the standard neutral tokens, light and dark. Brand colour: repo fact `brand_color=#RRGGBB` in the repo's `agent_repo.conf` (read by `build.sh` from the repo it runs in). Unset: the standard blue. A bad value: one warning, standard blue.

## 4. The shared frame (all types but the analysis report)

Order:

1. **Sticky bar at the very top**: page tabs (when there are 2 views) + section tabs. A click scrolls the section under the bar; the tab in view is lit.
2. **Header**: type chip, tags (product, card, code, **date as a tag**), title, lede as points.
3. **Facts row**, one row: For · Status · Pending decisions ("N Open of M", plus "N Blocker" in orange only when above 0) · Stage. Test checklist has no facts row; reference list uses Covers · As of · counts · Source.
4. **What we need from you**, only on a page that needs a decision: New feature and Improvement always, any other type only when it has open questions. Test results are not decisions.
5. The type's sections (§5).
6. **Resources needed**: a section only when there is one (a page with nothing to buy or approve has no such section, and no placeholder line): orange cards, "Needs approval" tag; things to buy or approve first. Answered like a decision; unapproved = a Blocker.
7. **Decisions**, answered on the page: **A Approve · B Change · C On hold · D Reject** + a note, saved for everyone.
8. Next steps (numbered), sources.

- Statuses. Page: Draft · Waiting for review · Changes requested · Approved · Building · Released · For information · Parked. Decision: Proposed · Approved · Changed · On hold · Rejected.
- Width: one 1240 px column on every tab. Phone: works at 375 px; tables, diagrams and mocks scroll in their own box or stack into cards; the page never scrolls sideways.
- Tables, every type: a narrow table fits 375 px with no min-width; `.sp-table.is-wide` (in `.sp-tablewrap`) keeps 560 px and scrolls; `.is-stack` (`td[data-label]`) stacks each row into a card on any type.
- `tabs` fills `data-label` from the column's `th` on every `td` that has none (in `.is-stack` and `.sp-ref`); a hand-written one stays; a spanning cell or an empty `th` gets none. On a phone `th`, `.sp-who` and `.sp-pill` wrap, and `td:empty` is hidden in cards. An `.sp-table.is-wide` with tinted columns (`th.is-diff`, `th.is-clear`) starts scrolled to them.

## 5. Per type

**New feature**: one page, two tabs, **Discussion | Mock** (never two pages).
- Discussion: why · what it looks like · how it works (flow diagram, `flow-diagram` skill style) · rules table (the cases that become the first tests) · what each app changes · screens table (mocked / no new screen) · not in phase 1 · resources · decisions + "Spec questions".
- Mock: every changed screen as an interactive full page; a screen switcher, Today / Proposed and Show changes in the top bar.
- The `views` part drives `.sp-seg` / `.sp-cases`: buttons `data-ver` (copied to the mock view), `data-scr` (shows `.sp-mscreen[data-screen]`), `data-case`; one pressed at a time per group. It fires `mockchange` on `window` with `detail {key, value}` (`key` = `ver`, `scr` or `case`); the page listens to it and never wires the bar itself. On a phone the bar is not sticky in the Mock tab.
- Change marker (one only): `.sp-change[data-change="NEW|CHANGED"]`, rounded red dotted outline, its label from the attribute. Switch: `<label class="sp-switch"><input type="checkbox" data-sp-show-changes checked> Show changes</label>`. The `views` part drives it (unchecked adds `is-plain` to `<html>`); no page script.

**Improvement**: same two tabs. Start from the real page today; the Mock tab is the full page (sidebar included), interactive, Today / Proposed. Every change has a rounded red dotted outline labelled NEW / CHANGED, switched by "Show changes". A change asked for during review becomes a new decision, not a silent edit.

**Analysis report**: Claude's **Data** artifact type (`Artifact` quickstart, intent "other"), not the frame. Data in CSV files; the page reads them so every number shows its source. Order: one-sentence answer → what we need from you (if it has decisions) → 4 number tiles → one bar chart (one row per item, numbers printed) → a status table (✓ / ◐ / ✗) → decisions → "How to read this page" folded at the foot. Leave out any chart the reader needs the source document to understand.
- Data-type datasets, written out so a builder never guesses:

| Doc | Holds | Shape |
|---|---|---|
| `dash/meta` | the dashboard | `{title, lang?}` (`lang` = page language, English if left out) |
| `datasets/<id>` | one dataset | `{title, description?, source, updated?, fixed?}` |
| `datasets/headline` | the number tiles and figures in the text | CSV file: `source: {kind: 'file', url: '/_blob/<id>', name, format: 'csv'}` + `updated: {at: <ISO time with Z>, by}` on every file write; columns `metric,value,label`, one row per number |
| `datasets/reasons` | the bar chart and the status table | CSV file (same source shape), one row per item: key, name, what goes wrong, the count, ✓ / ◐ / ✗ columns, next step |
| `datasets/decisions` | the saved answers | `{title, source: {kind: 'store', path: 'data/team/decisions'}}`; one doc per decision `data/team/decisions/<id>` = `{choice, note, by, at}` |
| `files/index.html` | the page itself | `{text}`; it reads datasets with `dash.data(id)` and marks numbers with `data-source` / `data-field` / `data-where` |

- In the Data type store (Analysis report) a path is a collection: 3 segments (`data/<group>/<name>`), never 2. A 2-segment path is a document and the write fails ("Not saved. Try again").
- On a plain artifact the parts save to `decisions/<id>` and `results/<id>` (2 segments, right there).

**Flow explanation**: flow diagram (`SpecUI.flow`: node `kind: 'wait'` = dashed waiting box, edge `wait: true` = dashed arrow; centred, scrolls in its box at 375 px; it marks the main column with `data-sp-main-x` on its svg, and `tabs` centres a phone view on that column) → a colour legend as whole tinted cards (label, one line, the effect, e.g. "Go Live: blocked") → steps as small tiles (`.sp-numc` or `.sp-step-no` number, name, `.sp-step-who` (`.sp-step-who.is-blk` blocks, red; `.sp-step-who.is-info` does not block, blue; the tile keeps the who-acts `.sp-role`), "See example →") → one worked example per step (heading with a `.sp-numc` number), **always a table**, full width. In a table that explains a sum, tint the difference column yellow and what clears it green; the "Left" column has no tint, its text green 0 ✓ / red / blue. No equation blocks.

**Owner questions**: "At a glance" table (#, question, topic, recommendation, live answer) → cards grouped by topic: the question, 1-2 why points, options as a compare table with the recommended row green. A = take the recommendation. Anything that cannot be undone still waits for a yes in chat.
- Live answer cell: `<td data-sp-glance="<id>">` (the `decisions` part fills it: status word, " - note", "—" when unanswered).
- Option table: `table.sp-table.is-stack` with `td[data-label]` (a card per row under 640 px); recommended row `tr.is-rec`.

**Test checklist**: for a person on the real device only (agent tests stay in the written spec). No ask, no facts row, no line under the header (`.sp-head.is-noline`). Progress tiles (Pass, Fail, Blocked, Not run) with a key `.sp-tkey` (`i.is-pass` `i.is-fail` `i.is-blk` `i.is-not`) → resources needed (only when there is one) → tests by area, each with a progress bar. Row: # · Do this · Expect · Result (Pass / Fail / Blocked + note, same buttons as decisions) · Tested (date + name). A case the spec has not settled says "Waits on <question>". Script: the `tests` part.
- Tinted panels (§3): `.sp-panel.is-yes` green, `.sp-panel.is-no` red, `.sp-panel.is-neutral` grey.
- Filter keys: `.sp-tfilter button[data-f]` with `all`, `not`, `fail`, `noneed` (no resource needed).

**Reference list**: generated from one source file, named on the page. Find bar (search, a chip per group with its count, toggles such as "Show removed"), flush under the tabs → the full table, key first and bold; new rows green; removed rows hidden by default, struck through, "→ now <replacement>" → "Changes since the last version": Before (struck) → Now.
- Script: the `find` part. The find bar `.sp-find` is sticky, flush under the tabs (under 640 px it is not sticky and the rows are cards, each cell `td[data-label]`). Toggles: `data-toggle="removed"` (Show removed) and `data-toggle="new"` ("New on <date>"); a search that matches only removed rows shows `.sp-fhint` ("matches only in removed rows" + a Show them button); the moved-to link shows its hidden target and scrolls to it. `data-search` on a row or a cell adds hidden words to the search (e.g. an old code). A removed row explains itself with a `span.sp-why` inside a cell (e.g. the Product cell); the span is not struck. New rows `tr.is-new` green; removed rows `tr.is-removed`.
- "Changes since the last version": a Before → Now table: `td.is-before`, `.sp-arrow`, `td.is-now`.

## 6. Build

```bash
${CLAUDE_PLUGIN_ROOT}/skills/spec-page/build.sh "<Title>" body.html out.html tabs [views] [decisions] [tests] [find] [components]
```

- Every page gets `tokens.css` + `frame.css` + `components.css` (in `parts/`). The js parts: `tabs` always; `views` for Discussion | Mock; `decisions` for A/B/C/D cards; `tests` for a test checklist; `find` for a reference list; `components` only when the page calls `SpecUI`. An unknown part is refused.
- `body.html` holds the page's own `<style>`, `<main>`, and its own scripts.
- Title: a 2-4 word name (`<title>`).
- One class system: the `sp-` prefix, modifiers `is-*` (on an element that has an `sp-` class). No wrapper class is needed. A page's own classes use its own short prefix (e.g. `nf-`), never `sp-`.
- Role colours: 8 (blue, teal, purple, amber, green, rose, olive, slate), `.sp-r-<name>` (each sets `--role` and `--tint`; `.sp-r-bad` is the red one). A topic or group chip is `.sp-role.sp-r-<name>`; "needs a resource" is `.sp-need` (`.sp-need.is-wait` while it waits; it wraps). One legend system: `.sp-keyrow` of `.sp-key` (no other legend class). The `viewchange` event: `views` fires it on `window` after a tab switch; size anything in the hidden Mock tab then. The Show changes switch is `.sp-switch.is-change` (on = red; any other `.sp-switch` on = brand).
- Components (`parts/components.css` + `components.js`), pick per situation: stat tiles, bar / column / line charts, data table, status matrix, flow and sequence diagrams, step tiles, state / option / resource / decision cards, option table, test rows, find bar, mock frame, page header, facts row, ask panel, section tabs, badges. `SpecUI` helpers: `barChart`, `columnChart`, `lineChart`, `flow`, `sequence`, `pickGroup`, `tooltip`.

### Parts and the names they need

Use these names exactly; the part finds and styles the page by them.

| Part | Classes, ids, data attributes |
|---|---|
| `tabs` | `.sp-bar` `.sp-bar-name` `.sp-toc` `a.is-on` (+ `aria-current`); sets `--sp-bar-h` (bar height) on `<html>`; centres a wide `.sp-figure` / `.sp-diagram`; fills `data-label`; starts a wide table on its tinted columns |
| `views` | `.sp-views` `.sp-view` (`#v-<name>`) `.sp-toc[data-view]` `[data-open-view]` `[data-sp-show-changes]` `.sp-switch` `.sp-change[data-change]` `is-plain` `.sp-seg` `.sp-cases` `[data-ver]` `[data-scr]` `[data-case]`; fires `mockchange` |
| `decisions` | `.sp-decs` `.sp-dec[data-id]` `.sp-dec.is-res` `.sp-dec-head` `.sp-dec-n` `.sp-dec-status` `.sp-dec-ans` `.sp-choices` `.sp-choice[data-choice]` `.sp-note` `.sp-dec-by` `.sp-sr` `.sp-res-tag` `.sp-dec-top` `.sp-dec-bar` `#sp-dec-prog` `#sp-dec-bar` `#sp-dec-msg` (`#sp-dec-prog` and `#sp-dec-msg` sit inside `.sp-dec-top`) `#sp-k-pend` `#sp-k-block` `.sp-k-num` `.sp-pill` `[data-sp-glance]` |
| `tests` | `.sp-tests` `tr[data-t]` `td.is-n` `td.is-rcell` `td.is-when` `.sp-none` `td.is-expect` `.sp-rbtns` `.sp-rbtn` `.sp-choice` `.sp-rnote` `tr.is-pass/is-fail/is-blk` `.sp-area` `.sp-area-head` `.sp-area-bar` `.sp-area-n` `#sp-c-pass` `#sp-c-fail` `#sp-c-blk` `#sp-c-not` `#sp-t-msg` `.sp-tfilter` `[data-f]` `[data-need]` |
| `find` | `.sp-find` `.sp-search` `.sp-fchips` `.sp-fchip` `[data-group]` `[data-toggle]` `.sp-fsep` `.sp-found` `.sp-fhint` `.sp-ref` `tr.is-new` `tr.is-removed` `.sp-moved` `.sp-why` `.sp-newtag` `[data-search]` (hidden search words) `data-toggle="removed"` `data-toggle="new"` |
| `components` | `window.SpecUI`: `barChart` `columnChart` `lineChart` `flow` `sequence` `pickGroup` `tooltip` (it draws its own `sp-` pieces) |

### CSS parts and the classes they style

Every `sp-` class a sample or the questions page uses is styled by one of these; a page never makes its own class for the same job.

| Group | Classes |
|---|---|
| Frame (`frame.css`) | `.sp-head` `.sp-head.is-noline` `.sp-chips` `.sp-type` `.sp-tag` `.sp-lede` `.sp-facts` `.sp-status` `.sp-kpts` `.sp-ask` `.sp-ask-label` `.sp-ask-do` `.sp-sechead` `.sp-eyebrow` `.sp-hint` `.sp-panel` `.sp-panel.is-yes` `.sp-panel.is-no` `.sp-pair` `.sp-points` `.sp-next` `.sp-footer` `.sp-muted` `.sp-keyrow` `.sp-key` `.sp-table` `.sp-table.is-wide` `.sp-table.is-stack` `.sp-tablewrap` `.sp-why` `.sp-panel.is-neutral` `.sp-blocknote` (orange note for something blocking) `.sp-points.is-small` `td.is-code` (wraps anywhere) `.is-key` (key column, bold) `.is-num` (number column, right) `.sp-mono` (monospace text) |
| Figure (`frame.css`) | `.sp-figure` `.sp-fig-dia` `.sp-fig-box` `.sp-fig-ar` `.sp-fig-lb` `.sp-fig-mk` `.sp-fig-mkb` `.sp-fig-num` `.sp-fig-rn` `.sp-fig-t1` `.sp-fig-t2` `.sp-x` `.sp-y` (a cross / a tick mark) |
| Components (`components.css`) | `.sp-tiles` `.sp-tile` `.sp-tile-label` `.sp-tile-figure` `.sp-tile-meta` `.sp-steps` `.sp-step` `.sp-step-no` `.sp-step-what` `.sp-step-who` `.sp-step-who.is-blk` `.sp-step-who.is-info` `.sp-step-go` `.sp-numc` `.sp-states` `.sp-state` `.sp-state-ic` `.sp-role` `.sp-r-blue` `.sp-r-teal` `.sp-r-purple` `.sp-r-amber` `.sp-r-green` `.sp-r-rose` `.sp-r-olive` `.sp-r-slate` `.sp-r-bad` `.sp-who` `.sp-need` `.sp-need.is-wait` `.sp-tkey` `.sp-arrow` `.sp-newtag` |
| Tests | `.sp-tests` `.sp-tfilter` `.sp-area` `.sp-area-head` `.sp-area-bar` `.sp-area-n` `.sp-none` |
| Find | `.sp-find` `.sp-search` `.sp-fchips` `.sp-fchip` `.sp-fchip.is-toggle` `.sp-fsep` `.sp-found` `.sp-fhint` `.sp-ref` `.sp-moved` |
| Decisions | `.sp-decs` `.sp-dec` `.sp-dec-top` `.sp-dec-bar` `.sp-dec-head` `.sp-dec-n` `.sp-dec-status` `.sp-k-num` `.sp-pill` `.sp-res-tag` `.sp-sr` |
| Mock | `.sp-mock` `.sp-mbar` `.sp-mbody` `.sp-mscreen` `.sp-mock-ctl` `.sp-open-mock` `.sp-subh` `.sp-seg` `.sp-cases` `.sp-switch` `.sp-change` `.sp-mockframe` (a mock that is its own page, shown in an iframe) |
| Bar | `.sp-bar` `.sp-bar-name` `.sp-toc` `.sp-views` `.sp-view` |

## 7. Check, then publish

1. Render with headless Chrome, not the Chrome extension: the extension cannot load claude.ai, and a built page is a local file anyway. Render at 1300 px and at 375 px, light and dark, and look at each.
   - 1300 px: `"<chrome>" --headless --screenshot=/tmp/shot.png --window-size=1300,2000 file://<path>/<page>.html` (add `--force-dark-mode` for dark).
   - 375 px: `--window-size=375,...` lays the page out wider than 375 px. Put the page in an `<iframe>` 375 px wide inside a small wrapper page, then screenshot the wrapper: `<iframe src="<page>.html" style="width:375px;height:2000px;border:0">`, then `"<chrome>" --headless --screenshot=/tmp/shot-375.png --window-size=420,2000 file://<path>/wrap.html`.
   - Dark theme: set the theme in the page, or pass the dark flag as above.
   - Full-length shot: a fixed `--window-size` height cuts a long page. Copy-paste this: it reads the page's `scrollHeight` after the page has loaded (a temp copy writes it into the title; `--dump-dom` prints it), then screenshots at that height. Measuring at parse time cuts the bottom: diagrams and charts draw on DOMContentLoaded and web fonts arrive later. `<chrome>` is the browser path, on macOS `"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"`.
     `<scratch dir>` is your own scratch folder, typed as a literal path: the board guard refuses a write whose target is a variable (`> "$M"`), so the temp copy and the shot use literal relative names after the `cd`.
     ```sh
     cd <scratch dir> && C="<chrome>" && P=<path>/<page>.html
     { cat "$P"; echo "<script>addEventListener('load',()=>setTimeout(()=>{document.title=document.documentElement.scrollHeight},300))</script>"; } > ./m.html
     H=$("$C" --headless --window-size=1300,800 --virtual-time-budget=3000 --dump-dom "file://$PWD/m.html" 2>/dev/null | grep -o '<title>[0-9]*' | grep -o '[0-9]*')
     "$C" --headless --screenshot=./shot.png --window-size=1300,$H "file://$P"
     ```
   - 375 px full length, copy-paste: a temp copy of the page posts its `scrollHeight` to the 375 iframe wrapper, which writes it into its title; then shoot the wrapper at that height.
     ```sh
     C="<chrome>"; P=<path>/<page>.html; D=$(mktemp -d)
     { cat "$P"; echo "<script>addEventListener('load',()=>setTimeout(()=>parent.postMessage(document.documentElement.scrollHeight,'*'),300))</script>"; } > "$D/m.html"
     echo "<body style=margin:0><iframe src=m.html style=width:375px;height:800px;border:0></iframe><script>onmessage=e=>document.title=e.data</script>" > "$D/wrap.html"
     H=$("$C" --headless --window-size=420,800 --virtual-time-budget=3000 --dump-dom "file://$D/wrap.html" 2>/dev/null | grep -o '<title>[0-9]*' | grep -o '[0-9]*')
     echo "<body style=margin:0><iframe src=\"file://$P\" style=\"width:375px;height:${H}px;border:0\"></iframe>" > "$D/shot.html"
     "$C" --headless --screenshot=/tmp/shot-375.png --window-size=420,$H "file://$D/shot.html"
     ```
   - Chrome makes no PNG above 16384 px and gives no error: shoot such a page in parts, or check that the file exists. Smooth scroll in headless needs `--force-prefers-reduced-motion`. A full-height shot lights the last tab (expected, not a bug).
   - For a page that saves answers: `skills/spec-page/stub.js` is a local stub of the host calls the parts use (`window.claude.use('db')` and `'user'`, with sample rows d1 / q1 / t1 that match the samples). `build.sh --stub` (first argument) builds a check copy with it right after `<body>`; never publish that copy.
   - The skill path is `${CLAUDE_PLUGIN_ROOT}/skills/spec-page`; in the cloud pack (`${CLAUDE_PLUGIN_ROOT}` unset) it is `.claude/skills/spec-page`.
2. Publish with the Artifact tool. A page that saves answers declares `capabilities: {db: {}, user: {scopes: ["profile"]}}` so it can show who answered; with no name it shows only the date, never "Someone".
3. Pages are private; never share one unless the owner asks.
4. Read answers with `ArtifactData` (`decisions`, `results` collections) when the owner says they answered.

Taken class names: the `sp-` prefix and every name in the parts table above. A page's own classes use its own prefix (e.g. `nf-`).
