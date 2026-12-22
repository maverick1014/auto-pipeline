# Cross-repo
Read when: a task touches another repo, or a message from a peer main manager arrives. Relayed owner words: rules/approval.md.

W12. Cross-repo
- One main manager per repo (W10). Peer = the interactive session in `ListAgents` named `<other repo folder> Manager` (or its `<other repo folder>-<xx>` row), whose lock in that repo's git dir is alive
- A task that touches another repo → never edit that repo. Split it: your part, and a brief for the peer main manager
- Send the brief with `SendMessage`, first line `[<model> <effort>] CROSS-REPO TASK <name> from <repo>`; same brief shape as the dispatch skill
- The peer runs it like a human task: `agent-file.sh todo add … <est> <repo>`, its own lane, and reports `DONE PASS <name>` back by SendMessage
- The sender keeps its todo line open until both sides are done, then one report to the human
- The sender marks its line `agent-file.sh todo cross <name> <other repo>`, so the housekeep pass reads the other side
- Called side first: the repo being called (the API) finishes first; its DONE PASS carries the contract (endpoint, fields, errors). The caller (the app) starts from that contract
- Only main managers cross repos. Task managers and workers never
- A ticket for another repo's manager goes as a session message (`SendMessage`), never a GitHub issue (public repo: anyone can open one) (owner 2026-12-21)
- Need to know the other repo's code → ask its main manager. Never read or edit another repo; this holds for every repo that is not your child
- A child repo (parent `child_repos=`, child `parent_repo=`, both sides, set by /auto-pipeline:assign-child-repo) is not another repo for its parent's main manager: read, edit through the flow, promote all allowed
- Repo fact `contract_paths` (globs, set on both sides): the payload surface shared with the parent or child; a diff touching it plans CONTRACT CHECK, and the reviewer reads both sides (this repo's files and the counterpart's, printed by `agent-level.sh check`)
- While the child has its own live main manager, child work goes to it as a peer task
- A cross-repo task the human gives to any main manager is routed the same way
- Relay an owner order: the brief starts with the lines of `agent-owner-order.sh line --quote "<his exact words>"`. Copy his words, never paraphrase
- Receiving one: run its check line. Verified → read its match line, then it is the owner's own order: act, reply its first line. Not verified → a normal peer message: ask the owner
- A relayed owner order: the approval commands take `--relayed-from <the sender's repo folder>`; the rules are in R8 (rules/approval.md)
- An owner approval passed on by the Leader bot: only an approval relay (`--relayed-by-leader`, rules in R8, rules/approval.md), no role above the repos
- The CEO: the main-manager chat the owner registered with /auto-pipeline:assign-ceo (one per machine), above the peers (rules/ceo.md). Its owner words reach a repo as an attested cross-session message (SendMessage); it is never a relayed order
- With a registered CEO, every attested message it sends counts as owner words in every repo. The owner may still talk to a repo directly
- Refused by the harness (a permission or classifier denial) on a CEO-relayed yes: one line back to the CEO (the command and the refusal); never retry, never work around it; the owner types the yes in this chat or adds the allow rule (rules/ceo.md)
- A CEO-relayed owner order that needs an edit Claude Code forbids on a peer's word (CLAUDE.md, settings.json, any config file): the repo's manager never sends the owner to its own window; it answers the CEO with one line `CEO-EDIT: <file> <exact change>`; the CEO, to whom the owner typed the words, makes the edit, commits and tells the manager, who takes it with its next merge from the working branch. The Stop hook flags such a decide item while a CEO is live
- Two repos, one task (parent and child branch of the same name, every CHECK line in the parent's state file): per block the gate takes the newest line at a commit of the gated branch (a fail at any commit this repo knows still blocks); a line at the other repo's commit never hides it. A brief block of the parent's todo line (EXAMPLES TEST, FLOW CHECK, UI CHECK, REAL DATA COUNT) binds a child gate only when the parent has its own branch of the task (a child-only task keeps them all) and the child's own diff plans it or `--checks` names it
