# guide

The home of every page meant for users (people) to read.

| Page | What it is |
|---|---|
| [`agent-flow.html`](agent-flow.html) | The agent flow in English: from your request to the release, the optional CEO, the two lanes, the merge gate, one ok per task. |
| [`agent-relations.html`](agent-relations.html) | Who talks to whom, in Chinese, with a toggle: with the CEO, or normal (each repo on its own). |
| [`branches.md`](branches.md) | The working branch `ap-main-<name>`: the three layers (task, working, `main`), why, how it is made, one ok per task, urgent fixes. |

Open a page: a `.md` page reads on GitHub or in any Markdown viewer; a `.html` page opens in a browser.

Rule: pages for users go here. The rules the agents follow stay in `rules/` (and `PRINCIPLES.md`).

`agent-flow.html` is also shipped inside the plugin as `skills/flow-diagram/reference.html` (the two files are identical; a test checks it), because `guide/` does not ship with the plugin.
