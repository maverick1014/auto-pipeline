# child-repo: a parent repo's manager runs a child repo directly

Owner 2026-12-21: "normally this case is just move the v4-migration folder into the v4-plus ... this one is similar, just the folder is not together ... it is more like a relationship thing, means the parent repo is able to direct update for child repo".

Approved by the owner 2026-12-21 ("A1 Agree"); behaviour 1 (own child seat) and 7 (assign skill) added by him in the same message.

## Goal
A child repo behaves as if it were a folder inside its parent: the parent's main manager runs it; a session opened in the child alone still works as today. Case: v4-plus (parent) -> v4-migration (child, vendors v4-plus's schema; 4.1.62 shipped migration 0556 without a v4-migration re-vendor deploy -> every production clone failed with MIG_SCHEMA_DRIFT).

## Facts (agent_repo.conf)
- Parent: `child_repos=<name>:<abs path>[,...]`
- Child: `parent_repo=<abs path>`
- Both sides must name each other, else a refusal names the missing side (no one-sided claim)

## Behaviour
1. Seat: the child's own live lock wins. A session opened in the child works as usual (owner 2026-12-21: "some times the changes is only related to the child, and i want work for child only"): it takes the child seat as today. With no live child lock, the parent's live lock pid is the child's main manager (find_role returns main for it). While a child seat is live, the parent manager does not act in the child: it sends child work to that seat as a peer task
2. Files: the child keeps its own agent_todo.txt, agent_state.txt, agent_repo.conf, gate, promote, nightly; scripts still run with the cwd in the child (`cd <child> && <plugin>/bin/...`), unchanged
3. Board guard: a launch from the parent session whose task is not on the parent board is looked up on each child board; found -> allowed and checked against that board
4. Board and watch: the parent's todo skill and watch also list the child's open lines and worktrees, each row marked `<child>`
5. Paired publish: a parent promote is refused while a child exists, unless `--paired "<child>: <plan>"` names each child's re-vendor deploy or `--paired "<child>: none (<why>)"`; after the publish it prints the child task line to open
6. Rules: the cross-repo rule says a child repo is not "another repo" for its parent's manager (read, edit through the flow, promote all allowed); the never-read-another-repo line still holds for every non-child repo
7. Setup skill `/auto-pipeline:assign-child-repo <repo-name>`, run in the parent: finds the child's main checkout by name (sibling folder, then `orca repo list`), refuses a missing repo, a repo already a child of another parent, a child that has children, or a dirty agent_repo.conf; writes both facts, commits each agent_repo.conf on its repo's working branch, prints both lines. `--remove <repo-name>` undoes it. Mechanical, a script behind the skill
8. Docs: README.md, guide/README.md, GLOSSARY.md (parent repo, child repo), rules/map.md and rules/setup.md updated in the same branch (owner 2026-12-21: "you remember to update the doc also ya")

## Out of scope
- More than one level (a child of a child), a child shared by two parents: refused
- Any other repo pair stays peer-to-peer as today

## Checks
EXAMPLES TEST (find_role in child, guard lookup, promote --paired refusal/pass, one-sided conf refusal, child own seat wins over parent, assign/remove script and its refusals), PR REVIEW.
