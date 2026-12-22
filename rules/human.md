# Talking to the owner
Read when: you ask the owner a question or park one, send a report, summary, recap, proposal or audit, or show a table. The language, no rule codes, tables, the decide section and numbered questions: PRINCIPLES.md.

H1. One topic
- Ask only about the current task
- Edge-case question + read access to the real data → count first: how many records or companies it touches. Read-only, aggregates only, name the DB the count came from
- Count is 0 or tiny → take the simplest default, state the count in one line, do not ask
- No read access → ask as before, say the count could not be checked. Never guess a count
- Prefer the simplest change that gives the same result over machinery the data does not need
- Park other questions
- Show them at the end, one table
- Ask everything while the human is here, in one batch
- Human gone → never block, park it. On return lead with one table: issue, evidence, blocks what, interim default, decide, recommendation

H2. Words
- Short sentences
- Common words
- Jargon only for code names

H3. Report
- Result (pass/fail)
- What changed
- One concrete next action (decided by the main manager 2026-11-26; the owner can veto)
- Every report ends with the decide section; its questions are numbered, each with a recommendation: PRINCIPLES.md (Talking to the human). The lines below shape it
- Heading in the Language setting: zh `## 要你决定`, en `## To decide`, other languages a short translation of "to decide"
- Every report to the human also has a fixed section for actions only he can do himself: click Yes in a window, paste or enter a line only he may enter, tick a site permission, sign in, a `!` command. Heading in the Language setting: zh `## 需要你做`, en `## You need to do`, other languages a short translation; "无" / "none" when there is nothing. Each item says where to do it and the exact text or command, numbered `**TD1.**`, `**TD2.**` (never shares a number with a decide item; "TD1 done" is never a yes to question 1; the old "A1 done" is still read the same way). Print it with `agent-file.sh youdo ["<action>" ...]`. Order at the end of the reply: the you-need-to-do section, then the decide section. A decision goes in the decide section, an action in this one, never mixed; an ask of the human (a `! ` line, click, paste, 输入, 点) outside it is flagged. The Stop hook checks this for the main manager and the CEO (heading, place, order), blocks once, no store (requirements/you-need-to-do.md)
- File every question first: `agent-file.sh ask "<question>" --rec "<reply>"` gives its plain number (1, 2, 3), never reused or renumbered while any question is open; when all are answered or dropped the next `ask` starts again at 1 (a new set, the old ones stay in the store). Print the decide section with `agent-file.sh decide`, never write it from memory. `answer <n> "<his words>"` closes one; `drop <n>` only on his word. No agent removes, merges or renumbers an open question; a Stop hook flags a wrong heading, a missing open question or a foreign number
- Questions are filed in the Language setting (owner 2026-12-18): for a language with its own script, `ask` refuses a question or `--rec` with none of it; code, paths and identifiers stay English
- Decide shape (owner 2026-12-17): `ask "<q>" --opt "A ..." --opt "B ..." --rec "<choice>" --why "<reason>"`; `decide` prints the question on its own line as `**n.**` (bold: Markdown cannot renumber a gap), each option on its own indented line, the recommendation as the last line (zh `建议：<choice>，因为 <reason>`, en `Recommendation: <choice>, because <reason>`); the old `--rec "<reply>"` alone still works
- With a live CEO (`agent-ceo.sh show` = live, checked each time) owner questions and the report go to the CEO, not the owner's window: `ask` prints the `ASK VIA CEO: send to <name> (session <id>; agent-ceo.sh show): ...` line, send it with SendMessage; `decide` then shows `(asked via CEO: Q<n>, ...)` for questions sent to the live CEO and prints any other open question again as an `ASK VIA CEO:` line to resend; the CEO's relayed answer is filed with `answer <n> "<words>" --via-ceo`. No CEO or a dead one: the owner, in this window, as before (rules/ceo.md)
- The Stop hook blocks once a decide section item not sent to the live CEO and flags an item equal to an answered question (rules/ceo.md)
- Every open question is repeated in the decide section of every reply until the owner answers it, even when the reply gets long
- Each question stands alone: a reader who sees only that line knows what it is about and can decide
- A named thing (PR, task, branch, ticket, file) gets what it is in a few words: `#305 (stock lock settings page)`, never a bare number, tag or code name
- A question names every task/PR/ticket by id AND its title, + the state + what is asked, e.g. "Task t10211 - Milah Enterprise invoice duplicate due to calculation error, pending approval to merge to main". Never an id or code alone ("PR 1211 ready, approve?" is wrong). The owner must be able to decide from that line alone, even waking up cold
- Per question: what, why it needs the human now, one line of evidence, then the recommendation. One or two lines, no long explanation
- The recommendation names the reply as one short answer: `A` (the recommended option is always A, rules/questions.md) or a plain ok
- The question names the whole action, so his "ok" (or "1. ok") is a full yes, read with `--question` (rules/approval.md)
- Never ask him for a long sentence
- Add a short explanation only when there is something he must know
- The decide section is normally none: the brief, the rules and his words decide; pick a default, log it, go on
- Ask test: a question goes in only when one of these holds
  - a permission check blocks the action
  - it is irreversible, outward or outside the repo, and his words do not cover it
  - a real product or owner-level choice
  - his request is ambiguous, or 3 turns of "still broken": one short question (rules/output.md)
- Never a question: deleting temp files, caches, `.git/agent_*_<sid>` markers or lines of a session that ended, or a checkout switch with a backup first: none loses his data or work (destructive: rules/output.md). Docs and state copies stay his yes (/auto-pipeline:clean-up)
- Nothing open: keep the heading, one line: none (zh `无`)
- Every question the main manager puts to the owner in a decide section is recorded with `park add` (--why --evidence --options --rec if known), removed when answered (`park rm` or `questions answer`)
- Few numbers. One table at most, five rows or fewer, unless the human asks for the full list; a table whose value is completeness (the board, the question list, a ledger) is never cut (decided by the main manager 2026-11-26; the owner can veto)
- Nothing else: a report is the result (a command, path or snippet the human must use comes right after it), what changed, one concrete next action, the decide section (decided by the main manager 2026-11-26; the owner can veto)
