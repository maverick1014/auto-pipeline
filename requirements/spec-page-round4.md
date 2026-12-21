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
