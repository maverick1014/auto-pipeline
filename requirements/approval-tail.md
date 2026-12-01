# approval-tail

Owner 2026-12-01: "3. ok" to "另开一个任务，修一个更早就有的批准漏洞吗？同一句"ok"，只要把问题问号后面的字改一改，就能被反复拿来当批准。建议：修，作为下一批第一个任务。"

## Problem (found by the sign-with-block reviewer, older than 0.51.0)

- For a numbered question, `agent-owner-order.sh verify` checks the numbered line of the assistant message only up to its
  first "?" (bin/agent_owner_order.py, about 354-357), but the claim key (bin/agent_checks.py claim_approval) and the
  DATA CHECK + OWNER SIGN pair test read the whole `--question` text.
- So `--question "1. Skip DATA CHECK for t? x"` and `"... ? y"` verify against the same owner prompt and give fresh keys:
  one owner "ok" can be claimed again and again by changing the tail.
- The same prompt can also be claimed under two different, both-real question texts (the bare question, and the question
  with its recommendation), again two keys.
- The OWNER SIGN check writes its CHECK line before its claim (agent_checks.py about 865-882): a refused claim can leave a
  CHECK line behind.

## Fix

1. Verify accepts a `--question` only when its whole normalised text is found in the assistant message before the
   prompt (a tail that is not there is refused, one line naming the cause).
2. The claim key uses a canonical form of the question: the whole assistant line (normalised) that the question matched,
   not the text passed. Two texts that match the same assistant line give the same key. The pair test of row 6
   (v4plus-issues) reads that canonical line.
3. The OWNER SIGN check claims first, then writes its CHECK line; a refused claim writes nothing.
4. Old claim records stay readable; nothing already stored is rewritten.

## Examples (tests)

- `--question` = the real numbered line + a tail that is not in the message: refused, nothing written.
- The same prompt claimed with "2. X?" and then with "2. X? Recommendation: ..." (both in the message) for a different
  action: refused as the same key; for the same action: allowed (same value again).
- The row 6 pair (DATA CHECK removal + OWNER SIGN) still works when the matched line names both blocks; a tail that
  adds "OWNER SIGN" to a line that does not name it is refused.
- An OWNER SIGN whose claim is refused leaves no CHECK line.
- The relayed (--relayed-from) and Leader (--relayed-by-leader) paths follow the same rules.
- Every existing approval test stays green (publish, todo target, todo checks --remove, OWNER SIGN, model ok).
