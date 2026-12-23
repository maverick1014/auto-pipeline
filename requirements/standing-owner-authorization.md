# standing-owner-authorization

Owner 2026-12-23 (question 4, answer "B this one i think can be a file that can be record the long term comment, like in claude.md"): a long-term owner authorization lives in a file; promote accepts it, for this repo only.

## Change
- A repo file of standing owner words (e.g. `owner_standing.md`, committed; or the REPO RULE lines of CLAUDE.md): each entry = date, the owner's exact words, what they allow (e.g. "publish a release of this repo"), scope (this repo).
- An entry counts only if its words are verified once as typed by the owner (bin/agent_owner_order.py finds them in a real owner prompt); the file records where (date/time typed).
- `agent-promote.sh --standing <entry id>` (or automatic when no --owner-quote): uses a verified entry whose scope covers the action; each publish logs which entry it used. No entry, or an unverified one: refused as today.
- Other repos: unchanged (no file = a fresh yes every time).
- The 2026-12-23 REPO RULE ("You can auto continue the flow ... authorized to direct publish a new release by yourself, without owner") is the first entry.
- Approval logic: tests first, launched reviewer, PR + CORE.

## Examples
- Verified entry "publish" in this repo: `agent-promote.sh` with no new quote publishes, log names the entry.
- Same file copied into another repo: refused (scope is the repo path/remote it was verified for).
- An entry whose words were never typed by the owner: refused, "not verified".
- An entry for "publish" used for a deploy to production: refused (scope).
