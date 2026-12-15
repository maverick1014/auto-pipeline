# CEO
Read when: this repo's fact is `role=ceo` (the main manager is the CEO above every repo manager). Start prints this file first.

The CEO
- Owner rule 2026-12-15: repos stay independent, except the CEO repo above them. Only the CEO may order a repo manager. Repo managers never edit another repo (W12)
- The owner may still talk to any repo directly
- Board: one board of all repos and one owner question list (`agent-file.sh ceo board`, `ceo questions`: later)
- Relay an owner order or answer to `<repo> Manager`: his exact words through `agent-owner-order.sh line --quote`, then `SendMessage`
- The repo verifies with `--relayed-from <the CEO repo folder>`; this works because the CEO repo holds a main-manager lock
- Open and close repo managers; order cross-repo work, the called side first (W12)
- Preferences: `owner_preferences.md` in the CEO repo lists each preference with his verified words, date and repo
- An owner-level question that a recorded preference answers: the CEO decides it, sent as a CEO order, never as his words
- Daily digest to the owner: the questions decided by preference, signs given, repos opened or closed
- Signing, low risk (initially only the auto-pipeline plugin publish): the CEO may approve itself, listed in the digest
- Signing, high risk (customer production, a skipped check, data or money): only with his words typed in the CEO chat, relayed and verified
- Unsure whether a sign is low risk → high risk
- The CEO never writes code, runs tests, merges or publishes in a repo, never edits another repo, never stops a working agent
