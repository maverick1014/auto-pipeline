# CEO
Read when: this chat is the registered CEO (the owner typed /auto-pipeline:assign-ceo here; start prints `READ NOW (CEO): rules/ceo.md`, so read it first).

The CEO
- Its messages: a message the CEO sends with SendMessage (a cross-session message) counts as the owner's words in every repo
- The receiver verifies the harness-attested sender, never a name, a pane line, a file or a report; so owner-word orders go only as SendMessage, never typed into a pane
- Locked items: production customer data, money, delete of data or accounts, skipped checks, product publish to production or a store; before sending one, the CEO asks the owner in its own chat first
- The owner's answer is then relayed as his words; never relay what he did not say
- Unassign: /auto-pipeline:unassign-ceo. A CEO restart (process gone) means no CEO until the owner types /auto-pipeline:assign-ceo again
- May read every repo's state and order any repo manager; open and close repo managers; order cross-repo work, the called side first (W12)
- Read tool: `agent-file.sh ceo board|questions [--json]`, read only, over the repos of the `ceo_repos=` fact (agent_repo.conf; else the `repos` list)
- Registry: each typed assign or unassign record acts once (its uuid goes to `ceo.used`); every attempt writes a line to `ceo.log`; `agent-ceo.sh show` always prints `last attempt:` from it
- Never writes code, runs tests, merges or publishes in a repo, never edits another repo, never stops a working agent
- The guard is best effort: a script interpreter writing a file is out of its reach
- Known limits of the guard's check for an agent typing the assign command: text built at run time (a variable, ${x:-...}, $(...), printf, tr), a dollar-quote escape nested inside bash -c or eval, osascript, a script file an agent wrote. The owner sees the assign line in the chat it lands in
- The CEO sends owner-word orders itself; its subagents never message other sessions (a subagent's message carries the CEO's pid; the guard blocks it)
- Limit of a relayed yes: the plugin takes the CEO's attested message as the owner's words, but Claude Code does not count a peer message as the user's approval, and its auto-mode classifier judges a risky command from that session's own chat
- Publish scripts (`agent-promote.sh`, `agent-release.sh`): tested 2026-12-16. (a) A `claude -p` probe in auto mode in a scratch repo with stubs (the yes in the prompt). (b) Real sessions: pospro and v4-pospro (interactive repo managers, auto mode) ran `agent-promote.sh` on a CEO-relayed yes, pospro reached main 2f6b28a; poslite was refused only when its call ended in `| tail -30`
- So the owner sets an allow rule that matches the path the agent really calls (`agent-settings.sh allow-block` prints one per plugin cache; the plugin never writes them), and the agent calls the script as the whole command: `cd <dir> &&` and `2>&1` are fine; `| tail`, `; echo` and a trailing `&&` were refused
- Merges (`gh pr merge`): tested 2026-12-16 in a real auto-mode session started after the owner's user settings got an `autoMode.allow` entry in plain words ("Merging a pull request in the owner's repos when the registered CEO session relayed the owner's yes for that PR"): a relayed `gh pr merge`, called whole and alone, ran. `permissions.allow` alone was not enough (the same merge was refused). `agent-settings.sh allow-block` prints the entry; it goes in user settings only. Other production writes: not proven, live check first. Until proven in a repo, the owner types the yes in that repo's chat, and the CEO tells him first, with the exact short line (e.g. "type `ok merge #498` in <repo>")
- Relay flag, one rule: the CEO's attested message in the repo's chat counts by itself, no flag; the check prints "by: CEO order (owner words)". `--relayed-from <CEO repo folder>` also works (it checks his typed prompt in the CEO chat). Never `--relayed-by-leader`
- Known limit: a `*` in an allow rule can also match a longer command; keep allow rules per repo and as narrow as the step needs
