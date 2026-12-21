# spec-page round 3: what test round 2 found

Source: test round 2 of the spec-page skill at bf5e57a by the same helper as round 1 (requirements/spec-page.md, spec-page-round2.md). Method: analysis sample in a real Data host (decision saved and read back), fresh agents rebuilt 5 types from approved pages with SKILL.md + parts only, brand set, 1300/375, light/dark, a stub `window.claude`. Verdict: NOT PASS. All 3 blockers and the 11 round-1 items passed; 8 smaller items left, mostly phone.

Goal unchanged: a builder makes any of the 7 types from SKILL.md + parts alone; no own CSS or JS for what the rules require; every type readable at 375 px. Same public-repo rules (no source-company word, colour, name or link).

## Findings
| # | Where | Seen | Expected |
|---|---|---|---|
| 1 | phone, flow diagram (tabs.js centre, SpecUI.flow) | centre() centres the whole drawing; at 375 the main chain is cut on the right ("Support · Check inte…"), side boxes in view | at 375 the main column (numbered boxes) starts in view; side boxes may be off-screen |
| 2 | phone, tables | every `.sp-table` gets min-width 560 and scrolls; a 2-column table pushes its key column off-screen; "At a glance" live Answer column off-screen; `is-stack` documented only for owner questions | narrow tables fit 375 with no min-width; `is-stack` documented for every type |
| 3 | phone, reference list | 6 columns squeezed into 560 = rows ~185 px; sticky find bar takes ~290 of 700 px, 2 rows visible | approved rule: under 640 each row is a card; the find bar stops being sticky |
| 4 | phone, improvement mock | Try-a-case buttons sit right of the bar; `.sp-fsep` wraps onto its own line | buttons wrap inside the bar; no lone separator line |
| 5 | SKILL.md §4.6 vs samples | §4.6 says every page keeps Resources ("None needed"); owner-questions and flow samples have none; both agents tripped | one answer, the approved rule: Resources section only if any; SKILL.md and samples agree |
| 6 | part gaps (agents filled them) | test checklist: frame.css always draws the line under the header (approved: none); `.sp-tkey` has no Pass/Fail/Blocked/Not run swatches; no number circle for worked-example headings; `.sp-step-who` ("blocks / does not block" on step tiles) undocumented; no tinted yes/no panel class (§3 asks for it) | the parts provide each, SKILL.md names each |
| 7 | undocumented names | `.sp-role`/`.sp-r-*` for topic/group chips (samples invent `oq-chip`, `rl-grp`); `.sp-need`; two legend systems (`.sp-keyrow/.sp-key` and `.sp-role-legend`); the `viewchange` event (needed to size anything in the hidden Mock tab); `#sp-dec-msg` sits outside `.sp-dec-top` in a sample (unstyled) | parts table in SKILL.md lists them; one legend system; samples use only listed names and match the table |
| 8a | `.sp-table .is-num` | mono font also on headers and text cells ("0 ✓ after Fix") | mono only on the number cells |
| 8b | stacked `.sp-change` | its label sits on the text above | label never covers text |
| 8c | `.sp-switch` | "on" colour fixed change-red, wrong for app toggles in a mock | brand colour by default; red only for the Show changes switch |
| 8d | reference list removed rows | every cell struck, incl. the explanation | explanation cell not struck |
| 8e | test checklist areas | each area table sizes its columns on its own (misaligned) | same column widths in every area |
| 8f | find.js | moved-to link fails when the target row is hidden; no hint when a search only matches removed rows; only the Removed toggle | the link shows its target (clears what hides it) and scrolls to it; hint "matches only in removed rows" with a way to show them; a second toggle "New on <date>" (`data-toggle="new"`) |
| 8g | SKILL.md §7 check | each agent wrote its own `window.claude` stub; the 2000 px screenshot misses long pages; `${CLAUDE_PLUGIN_ROOT}` only resolves inside a plugin | ship `stub.js` (local stub of the host calls the parts use); a full-length screenshot command; the path also for the cloud-pack layout (`.claude/skills/spec-page`) |

## Defaults picked (logged, no owner call)
- Item 1: SpecUI.flow marks the main column on its svg (`data-sp-main-x`, the drawn centre x of the numbered chain); tabs.js centre() scrolls to it when present, else centres the drawing.
- Item 2: `.sp-table` has no min-width; `.sp-table.is-wide` keeps min-width 560 and scrolls in `.sp-tablewrap`. `is-stack` works on any `.sp-table` and SKILL.md says so for every type.
- Item 3: `table.sp-ref` stacks like `is-stack` under 640 (each `td[data-label]` shows its label); `.sp-find` is `position: static` under 640.
- Item 5: the approved rule wins: Resources needed only when there is one; the round-2 "None needed" default is dropped from SKILL.md and samples.
- Item 6: header line off by `.sp-head.is-noline` (the test sample uses it); `.sp-tkey i.is-pass/.is-fail/.is-blk/.is-not`; `.sp-numc` number circle; `.sp-step-who` documented; `.sp-panel.is-yes` / `.sp-panel.is-no` tinted panels.
- Item 7: one legend system `.sp-keyrow .sp-key`; `.sp-role-legend` deleted. Topic/group chips are `.sp-role.sp-r-<name>`.
- Item 8c: `.sp-switch` on = `--brand`; `.sp-switch.is-change` on = change red (views.js Show changes switch carries it).

## Examples (become the tests)
| Input | Expected |
|---|---|
| components.css `.sp-table` rule | no min-width; `.sp-table.is-wide` has min-width 560 |
| components.css under 640 px | `.sp-ref` rows stack with labels; `.sp-find` not sticky |
| SpecUI.flow output | svg carries `data-sp-main-x`; tabs.js centre() reads it |
| every class/id used in the 6 samples and the questions page | defined in a part and named in SKILL.md's parts table (no `oq-`, `rl-` or other page-made class for a part's job) |
| SKILL.md | no "None needed"; names `.sp-head.is-noline`, `.sp-tkey` swatches, `.sp-numc`, `.sp-step-who`, `.sp-panel.is-yes/.is-no`, `.sp-need`, `viewchange`, `stub.js`, the cloud-pack path; one legend system |
| `.sp-table .is-num` rules | mono only on `td.is-num`; `th.is-num` only right-aligns |
| find.js harness: hidden moved-to target | link click shows the row and scrolls to it |
| find.js harness: search matching only removed rows | hint shown; New toggle filters to `tr.is-new` |
| removed row | `.sp-why` / explanation cell not struck |
| each sample at 375 (UI CHECK) | no sideways page scroll; flow main column in view; reference rows as cards; Try-a-case wraps inside the bar; At a glance Answer visible |

## Done when
The same helper reruns its round 3 (rebuild 5 types from SKILL.md + parts only, analysis in the Data host, 375 and 1300) and reports PASS.
