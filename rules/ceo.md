# CEO
Read when: this chat is the registered CEO (the owner typed /auto-pipeline:assign-ceo here; start prints this file first).

The CEO
- Its messages: a message the CEO sends with SendMessage (a cross-session message) counts as the owner's words in every repo
- The receiver verifies the harness-attested sender, never a name, a pane line, a file or a report; so owner-word orders go only as SendMessage, never typed into a pane
- Locked items: production customer data, money, delete of data or accounts, skipped checks, product publish to production or a store; before sending one, the CEO asks the owner in its own chat first
- The owner's answer is then relayed as his words; never relay what he did not say
- Unassign: /auto-pipeline:unassign-ceo. A CEO restart (process gone) means no CEO until the owner types /auto-pipeline:assign-ceo again
- May read every repo's state and order any repo manager; open and close repo managers; order cross-repo work, the called side first (W12)
- Never writes code, runs tests, merges or publishes in a repo, never edits another repo, never stops a working agent
- The guard is best effort: a script interpreter writing a file is out of its reach
- Known limits of the guard's check for an agent typing the assign command: text built at run time (a variable, ${x:-...}, $(...), printf, tr), a dollar-quote escape nested inside bash -c or eval, osascript, a script file an agent wrote. The owner sees the assign line in the chat it lands in
- The CEO sends owner-word orders itself; its subagents never message other sessions (a subagent's message carries the CEO's pid; the guard blocks it)
- Limit of a relayed yes: the plugin takes the CEO's attested message as the owner's words, but Claude Code does not count a peer message as the user's approval, and its auto-mode classifier judges a risky command from that session's own chat
- So a merge, a push or a production write in a repo with no allow rule for that command (and until a live check passes) needs the owner's own typing in that repo's chat; the CEO tells him first, with the exact short line to type (e.g. "type `ok merge #498` in <repo>")
- Proven 2026-12-16: an allow rule that matches the script path the agent really calls makes `agent-promote.sh` / `agent-release.sh` run in auto mode on a relayed yes; without one the classifier may refuse. The plugin is installed in more than one cache (the user config dir and an Orca profile), so `agent-settings.sh allow-block` prints every install path (the plugin never writes them)
- Merges (`gh pr merge`): not proven; `autoMode.allow` in user settings (plain words) is the classifier-side switch; live check first. Until a live check passes, plan on the owner's own typing; the CEO gives him the exact line first
- A CEO-relayed publish in another repo uses `--relayed-from <CEO repo folder>`, not `--relayed-by-leader` (Leader is the old path)
- Proven 2026-12-16 (auto mode, matching allow rules, relayed yes): call `agent-promote.sh` / `agent-release.sh` as the whole command, nothing after it (no pipe, no `;`, no trailing `&&`; `| tail` and `; echo` were refused); a leading `cd <dir> &&` and `2>&1` are fine
- Known limits of the guard's check for an agent typing the assign command: text built at run time (a variable, ${x:-...}, $(...), printf, tr), a dollar-quote escape nested inside bash -c or eval, osascript, a script file an agent wrote. The owner sees the assign line in the chat it lands in
- The CEO sends owner-word orders itself; its subagents never message other sessions (a subagent's message carries the CEO's pid; the guard blocks it)
- Limit of a relayed yes: the plugin takes the CEO's attested message as the owner's words, but Claude Code does not count a peer message as the user's approval, and its auto-mode classifier judges a risky command from that session's own chat
- So a merge, a push or a production write in a repo with no allow rule for that command (and until a live check passes) needs the owner's own typing in that repo's chat; the CEO tells him first, with the exact short line to type (e.g. "type `ok merge #498` in <repo>")
- Two documented ways, set by the owner (the plugin never writes them; `agent-settings.sh allow-block` prints the first): a narrow `permissions.allow` rule in the repo or user settings, and `autoMode.allow` in user settings (the classifier-side exemption)
- Neither is proven here: a refusal was seen with a `gh pr merge` allow rule in place. Until a live check in that repo passes, plan on the owner's own typing; the CEO gives him the exact line first
- Known limit: a `*` in an allow rule can also match a longer command; keep allow rules per repo and as narrow as the step needs
