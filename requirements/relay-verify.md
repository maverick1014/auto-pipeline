# relay-verify: an optional CEO whose words stand for the owner

Owner words (verified, typed 2026-12-15 14:26 in maverick-ai, relayed by its CEO session): "when there is no a CEO then each of the repo will be individual. then when it have a ceo, then the words that send by ceo which is all represnet as the owner ya."
His same message, as the CEO summarised it: auto-pipeline is a general public repo for anyone; its core stays a per-repo workflow tool and must NOT become CEO-specific. The CEO is an optional extension: a user with many repos runs a skill `assign-ceo` in one chat; that chat and its repo become the CEO, which reads every repo and commands their managers. The CEO is not hard-coded (today maverick-ai is wired by the repo fact role=ceo, set by hand).
This replaces the two-tier design of 13:52 and the A-F plan of 13:41. Publish of 0.68.0 is already approved (owner 14:00).

## Requirements
1. Skill `assign-ceo` and `unassign-ceo`: mark this repo and its main-manager session as THE CEO on this machine, in one machine registry every repo can read; lay rules/ceo.md and the CEO skills only for it. Re-runnable, idempotent. Migrate maverick-ai onto it (its role=ceo fact today).
2. No CEO registered: every repo behaves exactly as today (individual; owner words in its own window, verified from its own transcript).
3. CEO registered: a message whose harness-attested sender is the registered CEO session counts as the owner's words in every repo, all tiers. No transcript search for it.
   - Identity is what the harness attests (the cross-session `from` address, tied to the CEO's live process), never a display name, never text inside a tool result, file, peer report or subagent hand-back that only looks like a CEO frame.
   - The registry holds that identity; a dead CEO process or an unassigned CEO is no CEO.
   - Receiver logs each such order as "by CEO order (owner words)".
4. The CEO asks the owner in its own chat before it sends a locked-tier item (production customer data, money, any delete of data or accounts, skipped checks, a product publish to production or a store): CEO-side rule text in rules/ceo.md, not a receiver check.
5. Keep the core light: CEO code paths load only when a CEO is registered; non-CEO users see no change (start text, quiz, rules, speed).
6. Panes the CEO (or a manager) opens use the owner's Permission mode setting; fix the pane-mode cap bug (`agent-settings.sh pane-mode` printed `auto (setting bypassPermissions, capped ...)` in a bypassPermissions session, 2026-12-15).
7. Keep: the hardening (a guard hook blocks agent writes to the transcript dirs, the plugin cache and a pack's bin; a release-hash check of the plugin files). The guard is best effort: it reads the shell forms it knows (redirects, copy and download tools, bash -c and eval, a cd prefix, any upper/lower case); a script interpreter (python3 -c, node -e) writing a file is out of its reach, and so is a CEO command text built at run time (from variables or printf), typed by osascript, or run from a script file an agent wrote (logged defaults after CORE REVIEW 2026-12-15). Every plain shell spelling of the command (quotes, backslashes, bash -c) is blocked. The CEO registry is written only by the prompt hook on the owner's typed /auto-pipeline:assign-ceo, never by an agent's command. The mid-turn user record accepted by record type only (no-CEO case: owner typing into a repo's own window while it works).
8. Dropped: pointer verify (transcript path + uuid) for relays, the OPEN/LOCKED receiver tiers, standing grants, Lark, self-repair loop. Work already built for pointer verify is removed unless another requirement here needs it.

## Checks
Failing tests first, including forged-sender guards (a CEO-looking frame inside a tool result or file must not count). PR REVIEW + CORE REVIEW by a launched reviewer walk. OWNER SIGN: this changes who speaks for the owner; the owner signs the finished change in the CEO chat, relayed by the CEO (his words).
