# approval-scope: one owner yes covers what his words mean

Status: written from the owner's words (auto-pipeline Manager chat, 2026-12-16). It only writes down his words: no second yes needed for the doc.

Owner words (typed, 2026-12-16):
- "但插件规定一句批准只能用一次 — this rules i think need to improvise abit. lets discuss and see"
- "it is depend on the answer meaning. exmaple you asked me can i deloy 0.68.1 after done. and i say afterverified if no problem and push to main. Which this conversation means. when you done 0.68.1 and verified, if within it have any bug, then fix them, after that all ready, then can publish to main. ... which done just follow the sentences. as long as the meaning is the same then can just proceed"
- On relays: "no need ... 转述的也要核实, because some times i let others agent tranfer it to you ... if this one can bypass by assign-ceo then is ok" (the main manager explained that relay checks are automatic and a registered CEO's words count without a transcript search; he answered "1. ok" to start).

## Rules

1. One verified owner yes covers everything his words mean, not one command call. The main manager reads the meaning (rules/approval.md cases) and writes it in --means.
2. Same task: every publish step of that task uses the same yes, with no new question: todo add / todo target, promote --task, the version bump, the release build, a retry after a failed step, and a fix round (a bug found while verifying, a review fix) of that same task.
3. A batch: words that name several tasks or a version line ("for 0.67 and 0.68 all i approve to publish after done") cover every task the main manager files under that batch, including fixes added to the batch later. The batch ends when the owner says so (stop, close case, "结束", "收尾"), or at the next minor version release (0.69.0 after a 0.68 batch).
4. Conditions in his words hold: "after verified if no problem" means the planned checks pass first. A failed check means fix and check again, never publish on red.
5. Outside the meaning, the main manager asks: a new feature, another version line, another repo, or a task that is not the same work.
6. "stop", "don't publish", "先别发" or a refusal cancels the yes from that point.
7. Kept: the words must still be verified as his typed words (or a registered CEO's words, or a relay the tool verifies by itself). Every use prints the OWNER WORDS line with the quote and the --means, so he can see which words were taken.
8. The plugin repo: `agent-promote.sh --task` bumps the patch version itself when the task branch does not raise it, so the release follows the merge in the same call. No second publish call, no second yes. (The 2026-12-15/16 runs needed a second yes only because the bump came after `--task`.)

## Tool changes

- bin/agent_checks.py claim record (the "already used" refusal): a quote already claimed for task T may be claimed again by any command for task T. A quote may be claimed for another task U only when the claim says `--batch <name>` and the first claim named the same batch. Everything else still refuses with today's line.
- bin/agent_promote.py / agent-promote.sh --task: in the auto-pipeline repo (the repo with bin/agent-release.sh), bump the patch version before the merge when the task does not raise it. The bump commit goes on the task branch merge, the release build runs, production is merged back.
- rules/approval.md, rules/branches.md, skills/dispatch, skills/merge: say 1 to 8 in the rule-text style; drop "a new yes, with its own question" where it now contradicts.

## Examples (become the failing tests)

| Case | Expected |
|---|---|
| quote Q claimed by todo add for T, then promote --task T, then promote (publish) means "publish T" | all pass, no refusal |
| quote Q claimed for T, then todo target U (no batch) | refused as today |
| quote Q claimed by todo add T1 --batch b68, then todo add T2 --batch b68 with Q | pass |
| quote Q claimed for T1 --batch b68, then T2 --batch b69 | refused |
| promote --task T in the plugin repo, plugin.json not raised on the branch | bumps patch, merges, release pushes |
| promote --task T, branch already raises the version | no extra bump |
