# UI work and browser checks
Read when: a task has a new page, a re-layout or a mock, or runs a FLOW CHECK, UI CHECK or RELEASE SMOKE.

W2. UI
- Clickable mock first (prototype artifact)
- Any human-read page made as an Artifact uses the `spec-page` skill
- Start from a screenshot of the existing real page (Claude in Chrome); change only what the task changes. Never imagine a page from scratch when one exists. Same layout, components, theme
- No existing page to screenshot → the mock follows the project's current style (theme, components); the agent proceeds without asking
- Task touches an existing page → the mock is that page unchanged (screenshot or copy of the real page) plus only the delta, marked. No new layout. Owner: "the last time the v3 migration page is good already, just use back tat page"
- A row or column added to a table or list the page already has → no mock needed
- Human says yes
- A mock only for a new page or a whole-page re-layout; the approved mock is what UI CHECK compares with (R8)
- A design-lane task (W9): the design lane's `mock` slot makes the mock with Chrome, desktop and phone width, published as an Artifact page; every task there that changes what a user sees has one. Its task manager has no mock step
- The approved mock is the acceptance criterion of the task
- Then real code

W5. Web UI testing
- Claude in Chrome, not Playwright, on orca and plain
- The check deputy (`agents/check-deputy.md`) drives the browser for FLOW CHECK, UI CHECK and RELEASE SMOKE, one at a time
- Others write the click path and hand it to the main manager, who sends the check deputy
- Unit tests are not proof of a flow a user can reach: FLOW CHECK is (R8)
- What a browser cannot prove goes on a standing "needs a real device" list, never counted as verified
- UI CHECK: the real page against the approved mock or the before screenshot, item by item (layout, content, states, behaviour), desktop and phone width; list every difference
- A layout, content or behaviour difference = not done, back to the builder
- A difference from the real UI theme (colours, fonts, spacing tokens) is fine: keep the real theme, list it as "theme difference" in the report
- The owner says pass = pass; agents follow his final decision. Only a critical problem (crash, wrong data, security) goes to him
- On a live site, never use or log into another person's or company's account without the owner's permission (PRINCIPLES.md Never)
- Ask `agent-runtime.sh browser` first: chrome, headless or none
- cloud → headless Chromium via Playwright, the extension can never reach a VM
- none → print the click path under NEEDS HUMAN E2E and stop, wait for the human. Never silent, never forever
