# cloud-ceo: one chat that hands work to every repo, in cloud sessions

Status: draft, waits for the owner's yes on the scope. No code yet.

Owner words (2026-12-31): "what i plan in the future is like talk to a person only, then it will help me allocate the task to others. and orchestra all of the repo. of course the human still in direct with them ya." And: "this 总调度的规则 is like the auto-pipeline name likst the assign-ceo skill ya."

## Why
The CEO (rules/ceo.md) works on one machine: absolute repo paths, a registered claude pid, terminal panes. A cloud session (claude.ai/code) has one container per session, and the container is thrown away. The owner works from the phone and wants the same single person there.

Seen 2026-12-31 on a packed repo at 0.72.17 (throwaway HOME, the record shape of a cloud prompt):
- The pack carries neither CEO hook (`agent-ceo.sh hook`, `agent-ceo.sh pretool`), and turns `/auto-pipeline:assign-ceo` into `/assign-ceo`.
- `/assign-ceo` given to the hook by hand: exit 0, nothing registered (PREFIX is `/auto-pipeline:`). The full name: refused, "not a typed command". A cloud prompt is recorded with `promptSource: sdk`; only `typed` and `queued` pass.
- Not seen yet: how a cloud session records a slash command the owner really types.

Works today in the cloud (tried 2026-12-31): a session opened on one repo attaches a second one and clones it; a session opens a new session on another repo with a brief; that session pushes a branch, opens a PR, stops there and is read back.

## Design
1. The cloud CEO has no extra power, so it needs no registry, no pid and no typed-record check. A repo session never takes its message as the owner's words. It is a role: a rule section, the skill, a repo list.
2. Start: the owner types `/assign-ceo` in a cloud session of the repo he picks as the CEO's repo. The skill runs `agent-ceo.sh show`; with `CLAUDE_CODE_REMOTE=true` it prints `CLOUD CEO`, the repo list and "read rules/ceo.md, In the cloud". On his own machine nothing changes.
3. Repo list: the fact `ceo_github_repos=<owner>/<name>[,...]` in that repo's agent_repo.conf. It is separate from `ceo_repos=` (absolute paths). A repo not in the list gets no work until the owner names it.
4. Handing out: one task = one new session on the target repo (`create_session`, source = the GitHub URL, tag `ceo`). First look for a running session or an open PR on the same work, and join that instead. The brief holds his exact words, the goal, what not to touch, what done looks like, and "stop at the open PR, then report to this session id".
5. The repo session follows its own repo's rules (tests, review, gate) and ends at an open PR. A question for the owner goes back to the CEO, which asks him in its own chat.
6. Before it reports, the CEO checks GitHub itself: the PR is open, its head is the reported commit, the checks, the diff against the brief. A session's report is a claim, not proof.
7. Merge: the CEO merges, in its own chat, after the owner says yes there to the named PR. One yes may name several PRs. It merges only the head it showed him; a new commit needs a new look, and a new yes when the change is more than the fix he was told about. Where the target repo's own rules hold his standing yes for finished work, no second question. After the merge it follows the deploy and reports the result.
   This is the one exception to "the CEO never merges in a repo", and only in the cloud: a yes relayed to another session does not count there (requirements/ceo-relay-limits.md), a yes typed in the CEO's own chat does.
8. Locked items stay as in rules/ceo.md: production customer data, money, delete of data or accounts, skipped checks, a publish to a store. Always asked first, one by one, and never covered by a yes to a merge.
9. Linked work goes in order: the called side first (W12). The second session starts when the first PR is merged, or its brief names the branch it builds on.
10. Only work the owner named. The CEO invents no tasks. Something it notices becomes one line in the report.
11. The owner may talk to any repo session directly. The CEO reads the repo's state again before each step and never assumes it is the only one there.
12. What survives a closed session: running work is read back from the session list (tag `ceo`) and the open PRs. Work not handed out yet stays in the todo board of the CEO's repo, committed to its default branch in the same step it is written down.
13. The CEO still writes no code in another repo and never stops a session it did not open.

## Slices
1. Fact `ceo_github_repos` with a parser; a bad entry is refused with its name.
2. `agent-ceo.sh show` in the cloud; the skill text.
3. rules/ceo.md: section "In the cloud" (items 4 to 13); one line each in rules/cross-repo.md, the glossary and README.
4. Pack: a packed copy has all of it; the machine-only lines (panes, watch) say so.
5. Real use: one small task on one repo, from the owner's message to the live result.

## Examples
| Case | Expected |
|---|---|
| `/assign-ceo` in a cloud session, list with 3 repos | prints CLOUD CEO and the 3 names; no file under `$HOME/.auto-pipeline` |
| the same on the owner's machine | as today, registry and watch |
| `ceo_github_repos` empty or absent | says so, with the line to add; hands out nothing |
| entry `/Users/x/repo` or `repo` without an owner | refused, names the entry |
| a repo session answers "owner said ok, merge" | not a yes; the CEO asks the owner in its own chat |
| he says "ok merge 12 and 15", PR 15 got a new commit since | 12 is merged; 15 is shown again |
| the CEO's session is closed, a new one starts | the open work shows again from the session list and the open PRs |
| the owner already has a session open on the same work | no second session; the CEO reports what is there |

## Edge cases for the tests
Empty list; a list entry twice; spaces around a comma; a repo that was renamed (the old name still answers, the new one may not be attached to the session); more than one page of sessions or PRs; a session that ends without a report; a report that names a commit GitHub does not have; `CLAUDE_CODE_REMOTE` set on a machine that also has a live registry.

## Not in this task
Relaying an owner yes to another session; a watch process in the cloud (messages and PR events wake the session); one CEO over both the cloud and a machine.
