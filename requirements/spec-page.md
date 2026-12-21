# spec-page: one standard format for spec pages (Artifacts)

Owner words (Maverick, 2026-12-21, relayed by "v4-plus Helper - Spec Page Skill", confirmed in the auto-pipeline chat "1. a 2. a"): "for this features i want you pass all to the autopipeline to do. so that he can only do a final version that can let all others use it." / "you just keep going will do, then pass back to the agent who call you do this job for testing". Theme: "the theme color just use the one standard will do, no need follow niagawan. since this is a public repo".

## Source material (read only, never shipped as is)
- Handoff folder `/Users/maverick/ap-handoff/spec-page/` (69 files, from v4-plus `spec-page-skill` c1786ef20): `SKILL.md` (the approved rules), `PLUGIN-NOTES.md`, `RULES-DRAFT.md` (rule history, Niagawan words: copy none), `build.sh`, `assets/`, `design-system/`, `INDEX.md` (file list + the Niagawan-specific list to keep out).
- Design system artifact "Spec Pages": https://claude.ai/artifact/TG7ZbVGfN8zHPu2wpKPriU (tokens light + dark, brand book, 23 components, `window.SpecUI` helpers).
- 7 approved sample artifacts, structure reference only (they hold Niagawan data; copy no data, name, URL): New feature PRp98M2qnNqNva9hpd8ipP · Improvement 1M4GcNXs6Q93YqpH1DQtbn · Analysis report (Data type) J3z1XXTpF4z6MbWHpwSyoh · Flow GeRfVD8Pmqjj4JVUffkQHQ · Owner questions ChceTpDkt9LwrAFy1pfq1k · Test checklist QCb2ZuybNW4cYTTMZXL8pu · Reference list PkCHxZUDo7KNSTK535thxs (all https://claude.ai/artifact/<id>).

## What ships in the plugin
1. Skill `skills/spec-page/` with its own command (`/auto-pipeline:spec-page`): SKILL.md = the approved rules (types, before you build, writing, shared frame, per type, build, check, publish), made generic: no Niagawan name, file or rule code; "the repo's own UI rule book, if it has one" in place of docs/UI_STANDARDS.md.
2. The page parts: shared frame (from `assets/`: head, base, tabs, views, decisions, tests) restyled on the Spec Pages design-system tokens and components (`sp-` bundle css/js), so a page picks components per situation: stat tiles, bar / column / line charts, data table, status matrix, flow and sequence diagrams, step tiles, state / option / resource / decision cards, test rows, find bar, mock frame. Only the generic mock frame from `mock.css`; no Niagawan screen styles.
3. Theme: standard neutral (design-system tokens, light + dark). Brand colour is a repo setting (agent_repo.conf or the settings the plugin already has, the builder picks the existing mechanism); none set = the standard blue.
4. `build.sh` (or the plugin's script style) that assembles one page from the parts + a body, as today.
5. One sample per type (7), about one made-up company, real-looking but invented, no Niagawan word: in `skills/spec-page/examples/`. The analysis report sample uses Claude's Data artifact type layout (CSV + page).
6. The design skills (design-lane, design-plan, design-mock agent where it makes pages) and the question skill use spec-page for their Artifact pages (link to it, no second copy of the rules).

## Rules that must stay (owner-approved)
Visual first, text last; points not paragraphs; real data only; never draw a screen mock without a real reference; a rule Claude invented is an open question, not a rule; "What we need from you" only on pages that need a decision; answers saved on the page (A Approve / B Change / C On hold / D Reject + note) with the user "profile" scope, never "Someone"; test checklist is for people on a real device only; analysis report uses the Data artifact type; pages private, never shared by default.

## Examples (become the tests)
| Input | Expected |
|---|---|
| grep the shipped skill folder for Niagawan words (Niagawan, V3, V4 Plus, PosPro, #0072AE, #00AEFF, #5CC4FF, Maverick, Bryant, docs/UI_STANDARDS.md, U-25) | 0 hits |
| `build.sh "Order Label Tests" body.html out.html tabs tests` | one HTML file with title, head, frame css, body, tabs.js + tests.js |
| build with an unknown part name | refused, names the part |
| brand colour setting unset | pages use the standard token blue |
| brand colour set to a hex | the page's accent token is that hex |
| each of the 7 samples | exists, uses the shared frame (except analysis: Data layout), no Niagawan word |
| question skill / design skills text | points to spec-page for pages |
| decisions.js with a stub `window.claude` returning no profile name | shows the date only, never "Someone" |

## Checks
PR REVIEW, EXAMPLES TEST, UI CHECK (the 7 samples at 1300 px and 375 px, light and dark: frame, tabs, no sideways scroll). Tests run on pc2 only. Browser work on the laptop.

## After build
Hand the result to "v4-plus Helper - Spec Page Skill" (SendMessage) to test against the 7 approved samples; its feedback comes back as follow-up rounds. Release only on the owner's yes.

## Not in this task
Publishing sample artifacts publicly; changing the v4-plus copy; a new design system artifact (the existing one is the reference).
