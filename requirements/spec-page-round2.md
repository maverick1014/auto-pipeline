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

## Defaults picked by the task manager (logged, no owner call)
- One class system: the `sp-` prefix. Modifiers are `is-*`, always on an element that also has an `sp-` class or sits inside one. Ids a js part reads start with `sp-`.
- Where frame.css and components.css both style the same thing, the frame.css look (the look of the approved samples) is kept under the `sp-` name and the other rule is deleted.
- No `.sp` wrapper: no rule needs a parent class (item 8).
- Bare element rules only for the page base: `*`, `html`, `body`, `main`, `section`, `h1`-`h3`, `p`, `a`, `code`, `pre`, `img`, `svg`, `video`, `iframe`, `:root`, `:focus-visible`. Tables are styled only through `.sp-table` (item 9: one border line).
- Reference-list find bar: a new js part `find` (build.sh knows it).
- Show changes: one marker `.sp-change[data-change]`, the toggle is built into views.js.
- A page with no resources keeps the Resources needed section with one line "None needed".
- Role colours: 8 (two more, light and dark, each with a tint and an `.sp-r-<name>` class).

## Class contract (the parts, the samples and the questions page use only these)
Old name -> new name. `x/y` = modifiers.

| Part | Old | New |
|---|---|---|
| tokens.css | `.display .heading .subheading .body .small .label .figure .code` | `.sp-text-display .sp-text-heading .sp-text-subheading .sp-text-body .sp-text-small .sp-text-label .sp-text-figure .sp-text-code` |
| sticky bar (tabs.js) | `.bar` `.bar .name` `.toc` `.toc a.on` | `.sp-bar` `.sp-bar-name` `.sp-toc` `.sp-toc a.is-on` (+ `aria-current="true"`); tabs.js sets `--sp-bar-h` (bar height, px) on `<html>`; components.css `.sp-tabs`/`.sp-tab` deleted |
| page tabs (views.js) | `.views button[data-view]` `.view#v-<name>` `.toc[data-view]` `[data-open-view]` | `.sp-views button[data-view]` `.sp-view#v-<name>` `.sp-toc[data-view]` `[data-open-view]` |
| Show changes (views.js) | page-made toggles, `.new-mark` + `.newtag`, `.sp-change` dashed | `<input type="checkbox" data-sp-show-changes>` inside `.sp-switch`; unchecked adds `is-plain` to `<html>`; `.sp-change[data-change="NEW"]` rounded red dotted outline + its label from the attribute; `html.is-plain .sp-change` has no outline and no label; the label never sits over right-aligned controls |
| header | `.head .chips .type.new/.imp/.ana/.flow .tag .lede` | `.sp-head .sp-chips .sp-type[data-type="new|improvement|analysis|flow|questions|test|reference"] .sp-tag .sp-lede` |
| facts | `.facts .status.x .k-num.pend/.blk/.ok .k-sub .kpts` | `.sp-facts .sp-status.is-x .sp-k-num.is-pend/.is-blk/.is-ok .sp-k-sub .sp-kpts` |
| ask | `.ask .ask .label .ask .do` | `.sp-ask .sp-ask-label .sp-ask-do` (brand text uses `--brand-ink`) |
| sections | `.short .sec-head .eyebrow .note .panel .pair ol.next ul.pts(.small)` | `.sp-short .sp-sechead .sp-eyebrow .sp-hint .sp-panel .sp-pair ol.sp-next ul.sp-points(.is-small)` |
| tables | `.tbl table td.n td.topic .why .pill.wait/ok/bad/info/hold` | `.sp-tablewrap table.sp-table td.is-n td.is-topic .sp-why .sp-pill.is-wait/is-ok/is-bad/is-info/is-hold` |
| option table (owner questions) | page-made | `table.sp-table.is-stack`: under 640 px each row is a card, `td[data-label]` shows its label; `tr.is-rec` green with the Recommended tag |
| Before -> Now | page-made | `.sp-table td.is-before` (struck, muted) `.sp-arrow` `td.is-now` |
| roles | `.r-blue ... .legend .chip .who-chip` | `.sp-r-blue/teal/purple/amber/green/rose/+2` (each sets `--role` and `--tint`) `.sp-keyrow .sp-key .sp-who` |
| hand-drawn diagram | `.chart .box(.bad/.wait) .num .t1 .t2 .rn .dia .ar(.no) .mk .mkb .lb(.no)` | `.sp-figure .sp-fig-box(.is-bad/.is-wait) .sp-fig-num .sp-fig-t1 .sp-fig-t2 .sp-fig-rn .sp-fig-dia .sp-fig-ar(.is-no) .sp-fig-mk .sp-fig-mkb .sp-fig-lb(.is-no)`; tabs.js starts a wide `.sp-figure` / `.sp-diagram` centred |
| decisions (decisions.js) | `.dec-top #dec-prog #dec-bar #dec-msg .decs .dec[data-id] .res .dec-head .dec-n .dec-status .dec-ans .choices .choice[data-choice] textarea .dec-by .sr .res-tag #k-pend #k-block` | `.sp-dec-top #sp-dec-prog .sp-dec-bar > i#sp-dec-bar #sp-dec-msg .sp-decs .sp-dec[data-id] .sp-dec.is-res .sp-dec-head .sp-dec-n .sp-dec-status(.sp-pill) .sp-dec-ans .sp-choices .sp-choice[data-choice] textarea.sp-note .sp-dec-by .sp-sr .sp-res-tag #sp-k-pend #sp-k-block`; components.css `.sp-res*`, `.sp-dec-no`, `.sp-answered` deleted |
| live answer in "At a glance" (decisions.js) | page-made | any `[data-sp-glance="<decision id>"]` gets the live answer: status word, plus " - <note>" when there is a note; "—" when unanswered |
| test checklist (tests.js) | `table.tests tr[data-t] td.n td.rcell td.when td.exp .rbtns .choice.rbtn[data-r] .rnote tr.r-pass .area .area-head .area-bar i.pass .area-n #c-pass #c-fail #c-blk #c-not #t-msg .tfilter button[data-f]` | `table.sp-table.sp-tests tr[data-t] td.is-n td.is-rcell td.is-when td.is-expect .sp-rbtns .sp-choice.sp-rbtn[data-choice="pass|fail|blk"] .sp-rnote tr.is-pass/.is-fail/.is-blk .sp-area .sp-area-head .sp-area-bar i.is-pass/.is-fail/.is-blk .sp-area-n #sp-c-pass #sp-c-fail #sp-c-blk #sp-c-not #sp-t-msg .sp-tfilter button[data-f="all|not|fail|noneed"]`, `tr[data-need]` = needs a resource |
| reference list (find.js, new) | page-made | `.sp-find` (sticky, `top: var(--sp-bar-h)`, flush under the bar) `input.sp-search` `.sp-fchips` `.sp-fchip[data-group]` (count in its `b`, filled by find.js; `data-group="all"` = every group) `.sp-fchip.is-toggle[data-toggle="removed"]` `.sp-fsep` `.sp-found` (rows shown); `table.sp-table.sp-ref tr[data-group]` `tr.is-new` (whole row green) `tr.is-removed` (hidden until the toggle is on, struck) `.sp-moved` `.sp-newtag`; search matches the row text |
| mock (views) | `.mock .mbar .mbody .mock-empty .mockframe .open-mock .mock-hint .subh .mscreen .mock-ctl .seg .sw-lbl .cases` | `.sp-mock .sp-mbar .sp-mbody .sp-mock-empty .sp-mockframe .sp-open-mock .sp-mock-hint .sp-subh .sp-mscreen .sp-mock-ctl .sp-seg .sp-switch .sp-cases` (a gap after its label); components.css `.sp-mock-bar .sp-mock-body .sp-empty` deleted |
| charts (components.js) | `.sp-hbar .sp-seg` | `.sp-hbar-seg` (item 5) |
| flow diagram (SpecUI.flow) | box left, no waiting style | svg centred in `.sp-diagram`; node `kind: 'wait'` -> `.sp-dg-box.is-wait` dashed; edge `wait: true` -> `.sp-dg-edge.is-wait` dashed; the svg keeps its drawn width and scrolls in its box at 375 px (text never shrinks); edge labels inside the drawing |
| `.sp-role` | wraps | one line |
