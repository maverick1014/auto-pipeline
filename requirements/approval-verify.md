# approval-verify: two approval defects

Owner, 2026-11-30: approved the batch. Ideas of 2026-11-26 ("approval reuse") and 2026-11-27 ("Owner words typed mid-turn").
Code: `bin/agent_owner_order.py` (verify), callers in `bin/agent_checks.py` (todo add/target/checks --remove, check OWNER SIGN, model ok) and `bin/agent_promote.py` (publish). Base of owner-relay: `requirements/owner-relay.md` (B, C unchanged except B6 below).

## B. A message the owner types while the manager is mid-turn

Today: Claude Code stores such a message as a record of its own, not as a `user` line. A real one (session 4ec5e505, 2026-11-27 06:42, "board-eta and cituy-one-sidebar just merge will do"), fields that matter:

```
type: "attachment"   isSidechain: false   userType: "external"   timestamp: "<minute of typing>"
attachment: { type: "queued_command", prompt: "<his words>" (a string, or a list of {type:"text",text}),
              commandMode: "prompt", origin: {kind: "human"}, humanTurn: true, source_uuid, delivery_id }
rendered: [ "<system-reminder> The user sent a new message while you were working: ... </system-reminder>" ]
```

The same words also reach the model inside a system reminder next to a tool result (a `user` line with a `tool_result`): that copy is not a record of him, a tool result can quote anything.

| # | Rule | Example |
|---|---|---|
| B6 | A queued owner message is an owner prompt only from a record that holds ALL of: `type` is `attachment`; `attachment.type` is `queued_command`; `attachment.commandMode` is `prompt`; `attachment.origin.kind` is `human`; `attachment.humanTurn` is `true`; not `isSidechain: true`; `attachment.prompt` is a string or a list whose `text` items are joined. Its time is the record's `timestamp`. Then B3 (agent-typed), B4 (pasted), the injected-block cuts, C (matching), the short-answer question rule and D (time, several matches) apply as for a typed prompt | the record above, quote `just merge will do` with width over the minimum -> `OWNER ORDER verified <file> <minute>` |
| B7 | Never counted: `attachment.origin.kind` other than `human` (`task-notification`, `peer`), `commandMode` other than `prompt`, `humanTurn` not true, a sidechain record, any other attachment type, the `rendered` text (never read), `queue-operation` lines (never read) | a `queued_command` with origin `task-notification` holding the quote -> not found |
| B8 | Text that only stands in tool output, a file read, a system reminder inside a tool result, another agent's text or an assistant line stays not an owner prompt (the old kinds, unchanged) | the quote only in the reminder next to a tool result -> `only in a tool_result line` |

Default D1 (decided, not asked): the Leader transcript check (`--relayed-by-leader`) is not changed; its chat has its own shapes. `human-quiet` is not changed.

## A. One verified prompt, one action per question (amended by the fix order of 2026-11-30)

Today a verified quote can be used again for another task or another `--means`. Verify matches a prompt record; the claim is tied to that record, never to the quote substring.

| # | Rule | Example |
|---|---|---|
| A1 | `verify --with-id 1` prints one more line, `prompt: <id>`: the id of the prompt record it matched (its `uuid`; else session id and timestamp). A resumed session copies a record with the same uuid, so it is the same prompt. Callers always pass it. Leader transcript: the id of its record | the same prompt matched by two different substrings -> the same `prompt:` line |
| A2 | After a verify that accepts, a command claims: key = (prompt id, question text normalised, `` when none); value = (command, task, means, block; block only for `todo checks --remove`). When verify gave no id (an old stub), the quote and typed minute stand in for the id. Stored in the git common dir, `agent_owner_claims.json`; load and save run under a file lock (`agent_owner_claims.json.lock`). Text is normalised with `agent_owner_order.normalise` (NFC, one space) | |
| A3 | The same key with the same task, means and block again: allowed, nothing changes. Another task, means or block: refused, nothing written, one line naming the first use (command, task, block, means, when) | `1A 2A` answering questions 1 and 2: two commands with `--question` of 1 and of 2 -> two passes. The same question for another task -> refused. A substring of the same prompt for another task with no new question -> refused (a second action from one prompt needs its own question). A second `--remove` of another block with the same prompt and question -> refused |
| A4 | Claimed by: `todo add --target production`, `todo target`, `todo checks --remove`, `check ... OWNER SIGN pass`, `model ok`, `agent-promote.sh --owner-quote`. The gate re-verify (`sign_believed`) never claims | |
| A5 | The claim is written only after every refusal check of the command has passed: `check OWNER SIGN` checks the claim before it reads the commit and writes it after the state line; `agent-promote.sh` checks after verify and writes after the push; `model ok` after the repo check. A later refusal burns no claim | `check ... OWNER SIGN --commit <unknown>` -> refused, the same prompt works for another task afterwards |
| A6 | Task is the todo or check task name; `-` for `model ok` and the publish. No git common dir: no claim | |

B10 (round 2): when `--question` is given it must stand in the assistant text right before the matched prompt for any quote length (not only a short one); a made-up question is refused, so a second action from one prompt needs a real numbered question. A damaged `agent_owner_claims.json` is never read as empty: the claim is refused with one line naming the file (A2).

B9 (agent-typed, same round): the header test also matches `from <name> Manager (Claude <model>, ...)`, so another manager's text typed through the input (`OWNER UPDATE ... from event-shiyawase Manager (Claude Opus 5.5, effort xhigh): ...`, `ANSWER from event-shiyawase Manager (Claude Opus 5.5, xhigh): ...`) is never owner words.

Defaults (decided by the coordinator, 2026-11-30): per-repo claims across relays, the task `-` of publish and `model ok`, and pruning of old claims are left to a follow-up. A refused verify claims nothing. The same quote with another command but the same task, means and block is allowed.

## Examples (tests)

1. B6: a `queued_command` attachment record -> verified, file and minute of its timestamp.
2. B6: the prompt as a list of text items -> verified.
3. B7: origin `task-notification`, or `commandMode` not `prompt`, or no `humanTurn`, or sidechain -> not found.
4. B8: the quote only in a tool_result carrying the system reminder text -> only in a tool_result line.
5. B6 + short answer: a short queued prompt needs `--question` standing in the assistant text before it.
6. B6: agent-typed header / pasted block inside a queued prompt -> not counted.
7. A3: same prompt, same task, same means twice -> both pass.
8. A3: two numbered questions of one prompt -> two passes; the same question for another task, or a substring without a new question -> refused naming the first use, nothing written.
9. A3: same task, another means -> refused. Second `--remove` of another block -> refused.
10. A4: promote publish, `model ok`, `check OWNER SIGN`, `todo checks --remove` each refuse a reuse; the gate re-verify of a signed task still believes it.
11. A5: a late refusal leaves no claim. Two runs at once keep both claims.
12. B9: the two real manager headers -> agent-typed.
