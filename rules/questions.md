# Question list
Read when: the human asks for the pending questions or says he answered the question page. Where the skill /auto-pipeline:question and this file differ, this file wins.

## W18. Question list
- The human runs `/auto-pipeline:question`: one script, no agent, `bin/agent-file.sh questions` (task manager or Helper: `--self`; subagents never). Sources: `PARKED:` lines, `todo wait` of kind mock, question or review, `QUESTION:` lines of agent_state.txt (answered by an `ANSWER:` line after it)
- 10 or fewer: a numbered list in chat under the decide heading (H3), nothing dropped; he answers like `1A 2B — note`. A = the recommendation: only `1A` or a plain ok is a yes, any other letter is a choice; a question whose approving option is not A is rewritten so it is
- More than 10: `questions --page <file>` (in your scratchpad), publish it with the Artifact tool, then one chat line: the count, the link, answer all, then tell me; no Artifact tool → the chat list of all. One url per repo and session (`QUESTIONS PAGE:` line)
- He says 答完了, done or answered (or pastes `1A 2B`): read all answers at once with ArtifactData (the answers collection and the map file), show one table: question, answer; per answered question `questions answer <id> "<answer>"`. An unpicked question stays open
- With a live CEO the open questions go to the CEO (H3, rules/ceo.md); an answer waits in the store and prints at the next start as `ANSWERED while you were away`. Headers and words in the Language setting
