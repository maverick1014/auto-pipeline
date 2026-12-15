# relay-verify: two tiers, only real danger locked

Owner words (verified, relayed by the CEO maverick-ai, typed 2026-12-15 13:52): "1 . ok" to "按“放开 / 锁住”两档简化吗？"; "2. this one no need ya, no need to do lark. just ask me here will do. then i will reply" to "“锁住”那一档，Lark 审批卡片发给谁批？".
Goal (owner): it got too complicated; make it simple, keep only real danger locked. This replaces the A-F plan of 13:41. This doc only writes down his words and the CEO's final design.

## Tier OPEN: a CEO order is enough
- No owner words, no transcript verify. The order comes from the CEO (`maverick-ai Manager`) and the sender meets the decider floor (W17)
- Covers: mock gate yes, merge into a repo's working branch, plugin publish, plugin or pack update, close or drop stale tasks, dispatch, relaunch managers
- The repo acts and logs one line "by CEO order: <what> (<sender> <model effort>)"

## Tier LOCKED: only the owner's own words
- Covers: production customer data, money, any delete of data or accounts, skipped checks, a product publish to production or to a store. Unsure -> LOCKED
- Asked ONLY in the CEO chat (no Lark, no other window); the CEO relays them, the receiver verifies them
- One verify path, made reliable:
  - by exact message pointer: the relay line carries the transcript path and the message uuid; verify opens that record only, no text search, no --time ambiguity, works from any repo and any Claude profile
  - the harness mid-turn user record is accepted by record type only; any other tool_result text (file read, peer message, subagent report), even with the same words, is refused (forged-text guard tests)
  - separate skip source and time (task skip-quote-time: `--skip-relayed-from`, `--skip-time`, `--skip-question`)

## Also
- Managers opened by the CEO or a manager run in the opener's permission mode, never wider; fix the pane-mode cap bug (`agent-settings.sh pane-mode` printed `auto (setting bypassPermissions, capped ...)` in a bypassPermissions session, 2026-12-15)
- Hardening: a guard hook blocks agent writes to the transcript dirs, the plugin cache and a pack's bin; a release-hash check of the plugin files
- Pack repos (Shiyawase): report the trade-off of enabling the installed plugin at project scope instead of the committed pack (answer to the CEO, no build in this task)

## Dropped
Lark card, the standing-grant tool, the CEO self-repair loop.

## Checks
Failing tests first. PR REVIEW + CORE REVIEW by a launched reviewer walk (gate change: who may approve). Own release round 0.68.0. Until the new rules ship, the 0.68.0 publish needs the owner's words; after, it is OPEN tier.
