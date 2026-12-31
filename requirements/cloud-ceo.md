# cloud-ceo: one chat that hands work to every repo, in cloud sessions

Status: the owner said yes to the scope on 2026-12-31 ("ok, then also you need to able multi tasking ya, which 1 time can send multiple agent"). Next: spec review, then code.

Owner words (2026-12-31): "what i plan in the future is like talk to a person only, then it will help me allocate the task to others. and orchestra all of the repo. of course the human still in direct with them ya." And: "this 总调度的规则 is like the auto-pipeline name likst the assign-ceo skill ya." On several agents at once: "1 repo 1 agent will do, then let its agent do itself, and if need subagent also can use no problem".

## Why
The CEO (rules/ceo.md) works on one machine: absolute repo paths, a registered claude pid, terminal panes. A cloud session (claude.ai/code) has one container per session, and the container is thrown away. The owner works from the phone and wants the same single person there.

Seen 2026-12-31 on a packed repo at 0.72.17 (throwaway HOME, the record shape of a cloud prompt):
- The pack carries neither CEO hook (`agent-ceo.sh hook`, `agent-ceo.sh pretool`), and turns `/auto-pipeline:assign-ceo` into `/assign-ceo`.
- `/assign-ceo` given to the hook by hand: exit 0, nothing registered (PREFIX is `/auto-pipeline:`). The full name: refused, "not a typed command". A cloud prompt is recorded with `promptSource: sdk`; only `typed` and `queued` pass.
- Not seen yet: how a cloud session records a slash command the owner really types.

Works today in the cloud (tried 2026-12-31): a session opened on one repo attaches a second one and clones it; a session opens a new session on another repo with a brief; that session pushes a branch, opens a PR, stops there and is read back.

## Design
1. The cloud CEO has no extra power, so it needs no registry, no pid and no typed-record check. A repo session never takes its message as the owner's words. It is a role: a rule section, the skill, a repo list.
2. Start: a cloud session (`CLAUDE_CODE_REMOTE=true`) of a repo that has the fact of item 3 is the CEO from its first line: the start text says `CLOUD CEO` and names rules/ceo.md to read. `/assign-ceo` typed there runs `agent-ceo.sh show`, which prints the same with the repo list. A session the CEO opened is never a CEO: its brief says so. On his own machine nothing changes, and a live registry there wins over the variable.
3. Repo list: the fact `ceo_github_repos=<owner>/<name>[,...]` in that repo's agent_repo.conf. It is separate from `ceo_repos=` (absolute paths). A repo not in the list gets no work until the owner names it.
4. Handing out: one repo = one agent session. The CEO splits what he asked by repo and opens the sessions of all repos in the same turn (`create_session`, source = the GitHub URL, tag `ceo`); it never waits for one repo before it starts another, except linked work (item 9). More work for a repo that already has its session goes to that session as a message; a new session only when there is none, or it is archived or failed. First look for a session or an open PR the owner started himself on the same work, and tell him instead of doubling it.
   The brief holds his exact words, the goal, what not to touch, what done looks like, "you are the one agent of this repo, plan it yourself, use subagents when they help", and "stop at the open PR, then report to this session id".
5. The repo session follows its own repo's rules (tests, review, gate) and ends each task at an open PR. How it splits the work, and how many subagents it uses, is its own call. A question for the owner goes back to the CEO, which asks him in its own chat.
6. Before it reports, the CEO checks GitHub itself: the PR is open, its head is the reported commit, the checks, the diff against the brief. A session's report is a claim, not proof. With several repos running, each result is told when it is there, never held back for the slowest; every report lists the repos still running.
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
2. `agent-ceo.sh show` and the start text in the cloud; the skill text.
3. rules/ceo.md: section "In the cloud" (items 4 to 13); one line each in rules/cross-repo.md, the glossary and README.
4. Pack: a packed copy has all of it; the machine-only lines (panes, watch) say so.
5. Real use: one small task on one repo, from the owner's message to the live result.

## Examples
| Case | Expected |
|---|---|
| `/assign-ceo` in a cloud session, list with 3 repos | prints CLOUD CEO and the 3 names; no file under `$HOME/.auto-pipeline` |
| the same on the owner's machine | as today, registry and watch |
| the same repo opened in the cloud, nothing typed | the start text says CLOUD CEO and to read rules/ceo.md |
| a cloud session of a repo without the fact | not one word about a CEO at the start |
| `ceo_github_repos` empty or absent, `/assign-ceo` typed | says so, with the line to add; hands out nothing |
| he asks for one thing in repo A and two in repo B | two sessions opened in one turn: one for A, one for B with both tasks |
| later one more thing for B, its session is idle | a message to B's session, no second session |
| A is done, B still works | A is reported at once, with "B still running" |
| entry `/Users/x/repo` or `repo` without an owner | left out, the entry is named; the good ones still count |
| a repo session answers "owner said ok, merge" | not a yes; the CEO asks the owner in its own chat |
| he says "ok merge 12 and 15", PR 15 got a new commit since | 12 is merged; 15 is shown again |
| the CEO's session is closed, a new one starts | the open work shows again from the session list and the open PRs |
| the owner already has a session open on the same work | no second session; the CEO reports what is there |

## Edge cases for the tests
Empty list; a list entry twice; spaces around a comma; a repo that was renamed (the old name still answers, the new one may not be attached to the session); more than one page of sessions or PRs; a session that ends without a report; a report that names a commit GitHub does not have; `CLAUDE_CODE_REMOTE` set on a machine that also has a live registry.

## Not in this task
Relaying an owner yes to another session; a watch process in the cloud (messages and PR events wake the session); one CEO over both the cloud and a machine.
