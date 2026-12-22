# spec-page round 4 (draft): polish from test round 3

Source: test round 3 of the spec-page skill at 236669fb by the same helper as rounds 1-2. Verdict: PASS; all 8 round-2 findings fixed. Builders needed 0 own CSS/JS for owner questions, test checklist and reference list; flow 54 JS (data + the SpecUI.flow call); improvement only for its mock. The items below are polish, none blocks a release. Not approved yet: the owner decides if and when.

| # | Where | Seen | Expected |
|---|---|---|---|
| 1 | narrow tables at 375 | a table whose th, `.sp-who` or `.sp-pill` do not wrap still overflows; `is-stack` needs a hand-written `data-label` on every cell | a part fills `data-label` from the th, or those cells wrap |
| 2 | `is-stack` + `tr.is-group` | group row shows as an inset grey bar | a full-width row |
| 3 | flow worked-example tables (`is-wide` in a panel) at 375 | open on the left columns; the key columns start off-screen | start scrolled to the tinted columns, or stack |
| 4 | mock bar at 375 | sticky and ~222 px tall | not sticky, or compact on a phone |
| 5 | mock wiring | no part drives `.sp-seg` Today/Proposed or `.sp-cases` buttons; every mock rewrites that JS | views.js or a small mock part does it |
| 6 | reference cards | an empty cell still shows its label; cards ~280 px tall | hide empty labels; label and value on one line |
| 7 | find.js | searches only visible text | a `data-search` hook for hidden words (e.g. an old type name) |
| 8 | colours | `.sp-newtag` in a new row has the row's green (invisible); `.sp-tkey` swatches faint in light mode; `.sp-step-who` has no blocks / does-not-block modifier; no wait variant of `.sp-need`; no neutral panel next to `.sp-panel.is-yes/.is-no` | each visible and provided |
| 9 | `.sp-switch` | its input loses to page CSS of normal strength | higher specificity |
| 10 | SKILL.md store path rule | "3 segments, never 2" reads as global; decisions.js / tests.js rightly use 2 on a plain artifact | say the 3-segment rule is for the Data type store only |
| 11 | samples vs parts | improvement sample uses a bare `<footer>` and its own panel tints; samples still carry `oq-`/`tc-`/`rl-` CSS the parts now cover | samples use `.sp-footer`, `.sp-panel.is-yes/.is-no` and the parts |
| 12 | SKILL.md §7 | stub sample answer id d1 matches no sample; no build flag to insert the stub; no full-length recipe at 375; pages over 16384 px give no PNG and no error; smooth scroll needs `--force-prefers-reduced-motion` headless; a full-height shot lights the last tab | each said or provided |
| 13 | SKILL.md parts table | missing `.sp-points.is-small`, `td.is-code`, `is-key`, `is-num`, `.sp-mono`, `.sp-y/.sp-x`; `.sp-mockframe` exists but no word on when to use it | listed |

Also open from earlier reviews (ideas): `overflow-wrap: anywhere` on `td.is-code` cards; block-note part; unprefixed classes on the questions page.

Approved 2026-12-22 ("2. ok"), all 13 rows and the "Also open" line.

## Defaults picked (logged by the task manager, no owner call)
- Item 1: both. `tabs` fills `data-label` from the column's `th` text on every `td` that has none, in `table.sp-table.is-stack` and `table.sp-ref`, at once (no bar needed). A spanning cell (`colspan` > 1) or an empty `th` gives no label; a hand-written label stays. Under 640 px `.sp-table th`, `.sp-who` and `.sp-pill` in a table wrap.
- Item 2: under 640 px the grey of `.sp-table.is-stack tr.is-group` sits on the row; its cell has no background.
- Item 3: scroll, not stack. `tabs` starts an overflowing `.sp-tablewrap` so its tinted columns (`th.is-diff`, `th.is-clear`) end in view: scrollLeft = right edge of the last tinted th + 8 - box width, never past the first tinted th's left edge - 8, within 0..max; at once, on `load` and on `viewchange`.
- Item 4: not sticky. Under 640 px `.sp-bar:has(.sp-mock-ctl:not([hidden]))` is `position: static`.
- Item 5: `views` wires every `.sp-seg` / `.sp-cases` button: pressed one at a time in its group; `data-ver` is copied to the mock view (`#v-<data-view>` of the `.sp-toc` that holds the group, else the closest `.sp-view`); `data-scr` shows `.sp-mscreen[data-screen]` of that view; then `window` gets `mockchange` with `detail: {key: ver|scr|case, value}`.
- Item 6: under 640 px an empty cell (`td:empty`) is hidden in `.sp-ref` and `.is-stack` cards; the reference label is an inline-block on the value's line (no full width); `td.is-code` wraps anywhere.
- Item 7: the search text of a row = its text + every `data-search` value on the row or inside it.
- Item 8: `.sp-newtag` solid green in a new row; `.sp-tkey i.is-diff/.is-clear` get an edge in the strong colour; `.sp-step-who.is-blk` (blocks, red) and `.sp-step-who.is-info` (does not block, blue); `.sp-need.is-wait`; `.sp-panel.is-neutral`.
- Item 9: every `.sp-switch input` rule has 2+ classes/attributes (e.g. `.sp-switch input[type="checkbox"]`).
- Item 12: `stub.js` seeds a row for an id in every sample that saves answers (d1, q1, t1); `build.sh --stub` (first argument) puts `stub.js` right after `<body>`.
- Block-note part: `.sp-blocknote` (orange tint, orange left edge); replaces `.oq-note` and the questions page `.callout`.
- Questions page: "sp- prefix" read with SKILL.md's rule that a page never makes `sp-` classes: a part's `sp-` name where a part does the job (`.sp-blocknote`), else the page's own `sq-` prefix, modifiers `is-*` (`is-done`, `is-primary`, `is-armed`, `is-bad`).
- Ideas: `tabs` centres once on `load` (the DOMContentLoaded line goes); `brand-css.sh` reuses `br` for `on_ink`; flow tiles keep the who-acts `.sp-role`; `fl-blk` -> `.sp-step-who.is-blk/.is-info`; `.nf-tw` -> `.sp-tablewrap` + `.sp-table.is-wide`.

## Examples (become the tests: tests/test_spec_page_round4.py)
| Input | Expected |
|---|---|
| is-stack table, th "Option", "", "Cost"; a group row colspan 4; a cell with data-label="Effect" | cells labelled Option, Effect (kept), none, Cost; the group cell none |
| sp-ref table th " Name " | label "Name" |
| a plain .sp-table | no labels |
| wrap 375, table 900, tinted 500-740 / 300-900 / none | scrollLeft 373 / 292 / 0 |
| click Today, screen 2, case B in the mock bar | #v-mock data-ver=today; screen 2 shown; one pressed per group; mockchange {ver,today}, {scr,2}, {case,b} |
| search "bn-old-7" / "legacy" | the row with that data-search (on the row / on a cell) shows |
| build.sh --stub | stub.js before the body; without the flag no stub |
| each sample at 375 and 1300, light and dark (UI CHECK) | no sideways scroll, no clipped text; flow worked examples start on the tinted columns; mock bar scrolls away; reference cards shorter, no empty labels |
