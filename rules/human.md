# Talking to the owner
Read when: you ask the owner a question, park one, send a report, summary, recap, proposal or audit, or show a table.

## H1. One topic
- Ask only about the current task; park other questions and show them at the end in one table. Ask everything while the human is here, in one batch. Human gone → never block, park it; on return lead with one table: issue, evidence, blocks what, interim default, decide, recommendation
- An edge-case question with read access to the real data → count first (read-only, aggregates only, name the DB): 0 or tiny → take the simplest default and state the count in one line, do not ask. No read access → ask, and say the count could not be checked; never guess a count. Prefer the simplest change that gives the same result

## H2. Words
- Short sentences, common words; jargon only for code names

## H3. Report
- A report is: the result (pass/fail; a command, path or snippet the human must use right after it), what changed, one concrete next action, for a done report the TIME line (format: rules/time.md), then the sections below. Nothing else
- Actions only he can do himself (click Yes in a window, paste a line, sign in, a `!` command): the fixed section `## You need to do` (zh `## 需要你做`), items `**TD1.**`, `**TD2.**`, each with where to do it and the exact text; print it with `agent-file.sh youdo ["<action>" ...]`. Then the decide section `## To decide` (zh `## 要你决定`). A decision never goes in the action section; "none" (无) when empty; with nothing open keep the decide heading and one line: none
- Decide section: normally none; the brief, the rules and his words decide: pick a default, log it, go on. A question goes in only when a permission check blocks the action, or it is irreversible, outward or outside the repo and his words do not cover it, or it is a real product or owner-level choice, or his request is ambiguous (3 turns of "still broken": one short question). Never a question: deleting temp files, caches, session markers, or a checkout switch with a backup first (docs and state copies stay his yes)
- File every question first: `agent-file.sh ask "<question>" --opt "A ..." --opt "B ..." --rec "<choice>" --why "<reason>"`, then print the section with `agent-file.sh decide`, never from memory. `answer <n> "<his words>"` closes one, `drop <n>` only on his word; no agent removes, merges or renumbers an open question (numbers keep counting while any is open, start again at 1 when none is). Questions are filed in the Language setting; code, paths and identifiers stay English. Every question the main manager puts to the owner is also recorded with `park add`, removed when answered
- With a live CEO the questions and the report go to the CEO, not the owner's window (rules/ceo.md)
- Every open question is repeated in the decide section of every reply, under its own number, until he answers it
- Each question stands alone: it names every task, PR, branch or ticket by id AND title ("#305 (stock lock settings page)", never a bare number), the state, what is asked, why it needs him now, one line of evidence, then the recommendation, in one or two lines, no long explanation: A (the recommended option is always A, rules/questions.md) or a plain ok. The question names the whole action, so his "ok" is a full yes (rules/approval.md). Never ask for a long sentence; add a short explanation only when there is something he must know
- Few numbers: one table at most, five rows or fewer, unless he asks for the full list; a table whose value is completeness (the board, the question list, a ledger) is never cut
