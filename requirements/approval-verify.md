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

## A. One verified quote, one action

Today a verified quote can be used again for another task or another `--means` (the quote is verified again each time, nothing remembers a first use).

| # | Rule | Example |
|---|---|---|
| A1 | After a verify that accepts, and before anything is written, the command claims the prompt: key = (quote normalised, typed minute; `-` when the output has none), value = (command, task, means, when). Stored in the git common dir of the repo in `agent_owner_claims.json`. First use: recorded, goes on | `todo target t1 production --owner-quote "yes publish it" --means "publish t1"` -> recorded (todo target, t1, "publish t1") |
| A2 | A later claim of the same key with the same task and the same means (whitespace normalised) is allowed, nothing changes | the same command again |
| A3 | A later claim with another task or another means is refused, nothing written, one line naming the first use: `<command prefix>this owner prompt (typed <minute>) was already used for <command> on <task> (means: <means>) at <when>; he must say a new yes for this one` | same quote, task `t2` -> refused, names `todo target` on `t1` |
| A4 | The claim is made by the first-use commands only: `todo add --target production`, `todo target`, `todo checks --remove`, `check ... OWNER SIGN pass`, `model ok`, `agent-promote.sh --owner-quote`. The checks that read a stored approval again at the gate (sign_believed, stored owner words) verify but never claim | the gate re-verifies a stored OWNER SIGN -> still passes |
| A5 | Task is the todo or check task name; `-` for `model ok` and the publish of the working branch | |
| A6 | No git common dir (not a repo): no claim, as `store_words` | |

Defaults (decided): the key is the quote as given with the typed minute (two different substrings of one prompt are two keys; the brief names exactly this key). A refused verify claims nothing. The same quote with another command but the same task and means is allowed (command is recorded, not compared).

## Examples (tests)

1. B6: a `queued_command` attachment record -> verified, file and minute of its timestamp.
2. B6: the prompt as a list of text items -> verified.
3. B7: origin `task-notification`, or `commandMode` not `prompt`, or no `humanTurn`, or sidechain -> not found.
4. B8: the quote only in a tool_result carrying the system reminder text -> only in a tool_result line.
5. B6 + short answer: a short queued prompt needs `--question` standing in the assistant text before it.
6. B6: agent-typed header / pasted block inside a queued prompt -> not counted.
7. A1/A2: same quote, same task, same means twice -> both pass.
8. A3: same quote, another task -> refused, line names the first use, nothing written.
9. A3: same quote, same task, another means -> refused.
10. A4: promote publish and `model ok`, `check OWNER SIGN`, `todo checks --remove` each refuse a reuse; the gate re-verify of a signed task still believes it.
