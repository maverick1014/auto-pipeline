# UI work and browser checks
Read when: a task has a new page, a re-layout or a mock, or runs a FLOW CHECK, UI CHECK or RELEASE SMOKE.

## W2. UI
- A clickable mock first, only for a new page or a whole-page re-layout (a row or column added to an existing table or list needs none); then the human says yes; then real code. The approved mock is the acceptance criterion and what UI CHECK compares with (R8). A human-read page made as an Artifact uses the `spec-page` skill
- Start from a screenshot of the existing real page (Claude in Chrome) and change only what the task changes: same layout, components, theme; never imagine a page from scratch when one exists. A task on an existing page → the mock is that page unchanged plus only the delta, marked. No existing page → follow the project's current style, no question
- A design-lane task (W9): its `mock` slot makes the mock with Chrome at desktop and phone width as an Artifact page; every task there that changes what a user sees has one; its task manager has no mock step

## W5. Web UI testing
- Claude in Chrome, not Playwright, on orca and plain. The check deputy drives the browser for FLOW CHECK, UI CHECK and RELEASE SMOKE, one at a time; others write the click path and hand it to the main manager, who sends the check deputy. Unit tests are not proof of a flow a user can reach: FLOW CHECK is (R8). What a browser cannot prove goes on a standing "needs a real device" list, never counted as verified
- UI CHECK: the real page against the approved mock or the before screenshot, item by item (layout, content, states, behaviour), desktop and phone width; list every difference. A layout, content or behaviour difference = not done, back to the builder. A difference from the real UI theme (colours, fonts, spacing) is fine: keep the real theme, list it as "theme difference"
- The owner says pass = pass; only a critical problem (crash, wrong data, security) goes to him. On a live site never use or log into another person's or company's account without his permission
- Ask `agent-runtime.sh browser` first: chrome, headless or none. cloud → headless Chromium via Playwright (the extension never reaches a VM). none → print the click path under NEEDS HUMAN E2E and stop for the human; never silent, never forever
