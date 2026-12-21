# you-need-to-do

Owner words (relayed by the CEO, 2026-12-17): "the auto-pipeline the responce mode, 要你决定 is very stable and good alreayd, but then some of the thing that need your action is did not appear it."

1. Every report to the human ends with two sections, in this order: the you-need-to-do section (zh `## 需要你做`, en `## You need to do`, the Language setting; 无 / none when empty), then the decide section.
2. The you-need-to-do section holds only actions the human must do himself (click Yes, paste or type a line, tick a site permission, sign in, a `!` command), each with where and the exact text. A decision goes in the decide section; never mixed.
3. Items are numbered `**TD1.**`, `**TD2.**` (bold, so Markdown cannot renumber them) and never share a number with the decide items 1, 2 ...; a reply "TD1 done" answers the action, never decide item 1 (owner-order refuses it as a yes). `agent-file.sh youdo ["<action>" ...]` prints it. No store: the heading, its place and the ask check are enough (an action list is not kept between replies).
4. The Stop hook (agent-decide-hook.sh, agent_decide.py) checks the main manager's and the CEO's reply: a report has the section, the heading is right, it comes before the decide section, and an ask of the human outside it is flagged. One block per reply, never a loop.

| example | result |
|---|---|
| both sections, 无 / none | passes |
| report without the section | flagged |
| heading 你需要做 / To do | flagged: wrong heading |
| a `! cmd` or "click Yes" outside the section | flagged |
| decide section before the you-need-to-do section | flagged: wrong order |
