# Owner approval
Read when: owner words may be a yes (publish straight to production, a left-out block, the working branch published, an OWNER SIGN), or a relayed owner order arrives.

## R8 (owner approval)
- His yes is needed for three things: a task published straight to production, a block left out, the working branch published; an OWNER SIGN too. You read his words for their meaning (no fixed sentence). The tool only checks that the quote is a prompt he typed and stores it: `--owner-quote "<his words>" --means "<the action>"`, plus `--question "<the numbered item>"` when he answered a question
- A short answer ("ok", "1. ok", "1A") is a full yes when the numbered question it answers names the whole action; A (the recommendation) or a plain ok, nothing else. Another letter, extra words or a negation is a choice or a no, never a yes
- One yes covers what his words mean, not one command call. Same task: every publish step, retry and fix round. A batch (his words name several tasks or a version line): every task filed under that batch name (`--batch <name>`) until he ends it or the next minor release. Outside that meaning ask: a new feature, another version line or repo, an unrelated task. His conditions hold ("after verified" = the planned checks pass first, never publish on red). "stop", "don't publish" or a refusal cancels it
- A removal of a block is one block per call, never PR REVIEW or OWNER SIGN; one question naming several blocks covers each of them. One prompt naming both DATA CHECK and OWNER SIGN covers both of the same task, nothing else. The store release skills need his word at each store step
- Approval cases:
  - A numbered batch ("2. publish direct after done, others wait for my review") → task 2 gets target production with his words; the others merge into the working branch and wait
  - A task named by its description: exactly one fits → no question; two similar → check the todo lines, requirement docs and what he said; still unsure → one question naming both
  - Not a yes now: a question ("is it ready?"), a later time ("publish next week": park `state add "OWNER TODO: ..."`), a refusal. A condition the flow already meets ("publish after the tests pass") is a yes
  - A production task is added at dispatch with `todo add ... --target production --owner-quote ... --means "publish <task> to production"`; no second yes later
  - A yes after the task was added: `todo target <task> production --owner-quote ... --means ...`, then a new fast-lane deputy (brief: `late yes of: <task>`, `old branch: <branch>`): a new branch from the production branch, cherry-pick of the task's own commits, every planned block again at its head, then `agent-promote.sh --task` with the new branch; the merge deputy deletes the old branch. A task already merged: the same from the working branch under a new todo line `<task>-publish` (target production, his words, `--checks "<its blocks>"`). A conflicting cherry-pick, or a task that needs other unreleased work → tell the owner (W9)
- A relayed order is verified where he typed it: `--relayed-from <the sender's repo folder>` (a repo that has a main-manager lock; another machine cannot be verified here, ask the owner). Words he gave a bot that is no repo manager do not count: he types them in the repo's own session, nobody types them into a pane for him. Gate and promote print the stored pair as OWNER WORDS lines; repeat them in the report to him

## W12 (relayed owner words)
- Verified words you read as a yes for that action are his final yes, production included; unsure → one question. The decider floor (W17) holds
- On his machine a registered CEO's SendMessage counts as the owner's words (rules/ceo.md; in a cloud session it never does): verify prints "by: CEO order (owner words)"; log it so
