# relay-verify: a manager directs other managers without the owner retyping

Owner words (verified, relayed by the CEO maverick-ai, typed 2026-12-15 13:41): "1. proceed" to "方案 A–F 照做吗？"; "2. ok" to the scope of E (the CEO may approve only "plugin publish" and "merge into a repo's working branch").
Goal (owner): secure AND easy. This doc only writes down the plan he approved.

## Root causes seen 2026-12-15
1. `agent-owner-order.sh verify` searches transcripts by text: it fails from other sessions/profiles (trip-shiyawase: "only in a tool_result, peer line" for a real 13:38 prompt that verifies from maverick-ai), and two prompts with the same words cannot be told apart.
2. Owner messages typed while a session is mid-turn are stored as tool_result attachments; verify refuses them.
3. Panes opened by managers run in another permission mode than the opener: `agent-settings.sh pane-mode` prints `auto (setting bypassPermissions, capped at this session's mode)` in sessions that run bypassPermissions (reproduced in auto-pipeline 2026-12-15). Cross-session messages are then held, and the auto-mode classifier denied a relayed merge.
4. `agent-promote.sh` has one `--relayed-from` for both the publish words and the skip words (task skip-quote-time).

## Plan (order: A+B+C, then D+F, E last)
A. Verify by exact pointer: the relay line (`agent-owner-order.sh line`) carries the transcript path and the message uuid of his prompt. Verify opens that record only: it must be a harness-written user record (not tool_result text), the quote is in it, the question is in the assistant message before it, the machine matches. No search, no --time ambiguity. The old text-search form stays readable for one release, marked old.
B. Mid-turn messages count: the harness's own mid-turn user-message record is accepted by record type/structure only; any other tool_result text, even with the same words, is refused. Guard tests with forged text (a file read, a peer message, a subagent report carrying the words).
C. Panes opened by the CEO or a manager use the opener's Permission mode setting, never wider than the opener's own mode; fix the cap bug that caps bypassPermissions to auto.
D. `--skip-full-run-quote` gets its own source and time (task skip-quote-time builds `--skip-relayed-from`, `--skip-time`, `--skip-question`; D adds the pointer form).
E. Standing grants: the owner types a grant once in the CEO chat (scope = repo(s) + action). The CEO then approves inside it and logs each use for the daily digest. Initial scope (his "2. ok"): plugin publish; merge into a repo's working branch. Never covered: production customer data, money, skipped checks, deletes, production publish of products. A grant is verified like his words (A), can be revoked by him, and every use names the grant.
F. Failed verify: the receiver sends the CEO one line (reason + pointer); the CEO repairs and re-relays; only the CEO asks the owner, only when his words are really missing; never "go type it in another window".

## Checks
Failing tests first. PR REVIEW + CORE REVIEW by a launched reviewer walk (gate change). E changes who can approve: OWNER SIGN. Own release round 0.68.0; publish words from the owner separately.

## E examples (EXAMPLES TEST; a permission rule: they wait for the owner's yes before code)
Proposed by the relay-verify task manager, 2026-12-15. Defaults the owner may change are marked (default).
- E1 grant: he types a grant in the CEO chat in his own words (no fixed sentence). The CEO stores it: `agent-file.sh grant add --repos "<abs repo>[,<abs repo>]" --action "plugin publish"|"merge working" --owner-quote "<his words>" --pointer "<file>#<id>"`, verified like his words (A). It gets an id (g1, g2, ...) and lives in the CEO repo's git dir (default). No end date until he revokes (default).
- E2 use: the CEO approves inside a grant and relays it; the receiving manager runs the approval command with `--grant g1 --relayed-from <CEO repo> --means "<the action>"` in place of --owner-quote. It passes only when g1 exists, is not revoked, names this repo and this action. The stored record and the gate's OWNER WORDS line say "approved by grant g1 (his words "...", typed <minute>)".
- E3 another repo: g1 names only auto-pipeline; used in trip-shiyawase -> refused "grant g1 does not cover <repo>".
- E4 another action: g1 is "merge working"; used with agent-promote.sh -> refused "grant g1 does not cover plugin publish".
- E5 never covered, refused at `grant add` and at use, whatever his grant words say: a production publish of a product (agent-promote.sh in a repo that is not a Claude Code plugin, i.e. no .claude-plugin/plugin.json), a block left out (todo checks --remove, --skip-full-run-quote), OWNER SIGN, DATA CHECK or DB CHECK on a data change, any delete, money. Refusal text: "a grant never covers <what>; his own words are needed".
- E6 "plugin publish" = agent-promote.sh in a repo with .claude-plugin/plugin.json; "merge working" = the merge into the working branch of a task that waits for his review.
- E7 revoke: he types it in the CEO chat; the CEO runs `agent-file.sh grant revoke g1 --owner-quote "<his words>" --pointer "<file>#<id>"`. A later use is refused "grant g1 revoked <minute>". Only his verified words add or revoke a grant.
- E8 log: every use writes one line in the CEO repo, `GRANT USE g1 · <repo> · <action> · <means> · <minute>`; `agent-file.sh ceo grants` lists grants and today's uses for the daily digest.
- E9 who: a grant is used only through a relay from the CEO repo (--relayed-from must be the repo that holds the grant); a use without it is refused. The decider floor still holds for the CEO's order.
