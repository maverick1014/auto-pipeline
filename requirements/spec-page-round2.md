# spec-page round 2: what the first real-use test found

Source: test round 1 of the spec-page skill at 264f189 by the source repo's spec-page helper (the agent the owner named for testing; owner words in requirements/spec-page.md). Method: the analysis sample in a real Data artifact; two fresh agents rebuilt 5 types from approved pages using ONLY SKILL.md + parts + samples, with a dark brand colour set; screenshots new vs approved; SKILL.md diffed against the approved rules. Verdict: NOT PASS. The pages look close, but each rebuild needed a lot of its own CSS and JS.

Goal: a builder makes any of the 7 types from SKILL.md + parts alone, with no CSS or JS of its own for the parts the rules require. Same rules as requirements/spec-page.md (public repo: no source-company word, colour, name or link).

## Blockers
| # | Where | Seen | Expected |
|---|---|---|---|
| B1 | examples/analysis/index.html (decisions save) | saves to `data/decisions/<id>`: 2 segments = a document, the write fails in the real host ("Not saved. Try again") | a 3-segment collection, e.g. dataset `{kind:'store', path:'data/team/decisions'}` and `data/team/decisions/<id>`; verified on the test artifact: saves, status Approved, "1 of 2 answered". Ship or write out in SKILL.md the dataset docs (dash/meta, datasets/headline, reasons, decisions) so a builder never guesses the store path or dataset shape |
| B2 | parts: two class systems | SKILL.md lists `sp-` components (sp-tabs, sp-facts, sp-ask, sp-dec, mock frame), but tabs.js drives only `.bar/.toc`, decisions.js only `.dec/.choice` + ids `#dec-prog #dec-bar #dec-msg #k-pend #k-block`, views.js only `.views`; the `sp-` versions do nothing | one system; SKILL.md names every class and id each js part needs |
| B3 | tests.js vs components.css | tests.js sets `r-pass`, `.rbtn[data-r]`, `.rnote`, `td.when`, bar pieces `i.pass`; components.css styles `is-pass` / `i.is-pass` and has no rule for `.rbtn`, `.rnote`, `.when`; the rebuild copied ~25 lines of CSS from the sample | CSS and JS use the same names; the parts style the test row on their own |

## Smaller
| # | Where | Seen | Expected |
|---|---|---|---|
| 4 | build.sh brand, dark theme | `--brand` keeps the set colour in dark; frame.css `.eyebrow` and `.ask .label` use `var(--brand)` as text: 3.5:1 on the canvas, 3.0:1 on the ask tint (12px) | text uses `--brand-ink`, or build.sh sets a lighter dark `--brand`; text >= 4.5:1 |
| 5 | components.css:272 | global `.sp-seg` (mock switch) also hits `.sp-hbar .sp-seg` chart pieces | rename one |
| 6 | tokens.css:116-120 | unprefixed `.body .small .label .code` | prefixed (pages collide) |
| 7 | change marker | SKILL says rounded red dotted; `.sp-change` is dashed, `.new-mark` dotted with no Show-changes off state; each page writes its own toggle | one marker, toggle built in |
| 8 | `.sp` wrapper | `.sp a`, `.sp .sp-tab`, `.sp .sp-step` need a `.sp` parent; SKILL.md never says so | SKILL.md says it, or no wrapper needed |
| 9 | tables | frame td bottom border + `.sp-table` td top border = double lines | one border |
| 10 | examples/src/manifest.txt | says `src/<name>.html`, files are `.body.html`; lists components for improvement, which uses no SpecUI | matches the files |
| 11 | missing helpers the rules require (each rebuild wrote its own) | owner questions: live answer copied into "At a glance", option table stacking to cards on phone; reference list: find-bar filter + sticky flush under the tabs, green new row, Before -> Now table; test checklist: filter keys all/not/fail/noneed | parts provide them |
| 12 | SpecUI.flow | box sits left in a wide card (approved: centred); no dashed "waiting" box or dashed arrow; rebuild reports the diagram unreadable at 375 px and the back-arrow label clipped (not re-checked) | centred, waiting style, readable at 375 |
| 13 | SKILL.md check section | dropped: "the Chrome extension cannot load claude.ai" (why headless) and how to render 375 px (window-size 375 lays out wider; iframe needed); "taken class names" line gone while names still collide (5, 6) | restored, with the command |
| 14 | minor | build output mode 0600 (mktemp); `.sp-role` wraps ("Cost of sales" on 2 lines); 6 role colours for 8 groups; `.newtag` overlaps right-aligned controls; "Try a case:" touches its first button; no rule for a page with no resources | 0644; no wrap; enough colours or a rule; no overlap; a gap; a rule |

## Already fine (keep)
brand_color read from the repo, bad value warns and falls back to the standard blue; light theme and layout of the new-feature sample match the approved look; analysis layout, tiles, bar chart and status table work in the Data host.

## Examples (become the tests)
| Input | Expected |
|---|---|
| analysis sample decisions store path | 3 segments (collection), never 2 |
| every class or id a js part queries | styled by a part's CSS and named in SKILL.md |
| tests.js result classes | each has a rule in components.css |
| brand_color set, dark theme | every brand-coloured text >= 4.5:1 on canvas and on the ask tint |
| tokens.css, components.css selectors | no unprefixed generic class (`.body .small .label .code`), no `.sp-seg` clash |
| manifest.txt lines | each names an existing body file; parts listed are used |
| build.sh output | mode 0644 |
| a page built from a body using only part classes (one per type) | no sideways scroll at 375, no own CSS needed (UI CHECK) |

## Done when
The same helper reruns its round (rebuild 5 types from SKILL.md + parts only, analysis in the Data host) and reports PASS.
