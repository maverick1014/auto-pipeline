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
