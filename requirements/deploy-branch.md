# deploy-branch: the deployment branch and the prerelease branch are two repo settings

Status: written from the owner's words (auto-pipeline Manager chat, 2026-12-17). It only writes down his words, so no second yes is needed for the doc.

Owner words (typed, 2026-12-17):
- "this one is based on the setting ya. so need to be configure at the setting there. which is your deployment brnach and which is your latest prerelease branch. the user should be able set at config."
- "it is set both to main, then the agent should know when the moment it merge to main is already consider published. when it is prouduction, then measns the user will need to merge main to production before go further."
- "hermm this is just alike a extra knowledge point ya. default will set to the user master brnach on it."
- Earlier, relayed by the CEO (2026-12-16): "for the prodcution branch should be only the deployemnt branch ya. then for main is the latest combined brnach that have being tested."

## Rules

1. Two repo settings, set by the user in the repo config (agent_repo.conf) and shown by the settings skill:
   - `prerelease_branch`: the latest combined, tested branch. Tasks publish here. Today's `production_branch` fact means this branch, so it is the alias and the old key keeps working.
   - `deploy_branch`: the branch a host deploys from.
2. Default for both: the repo's default branch (origin/HEAD, usually main or master).
3. When both name the same branch, a merge into it is the publish and the deploy. Agents report it as published; nothing more is needed.
4. When they differ (for example prerelease main, deploy production):
   - a merge into the prerelease branch is published but not yet deployed;
   - the deploy is a merge of the prerelease branch into the deploy branch, and only the user does it, or an agent on the user's verified yes for that deploy;
   - no task ever merges straight into the deploy branch;
   - agents know this: reports, the board and the release line say "published to <prerelease>, not deployed: merge <prerelease> into <deploy>";
   - cleanup never deletes the deploy branch (already true since 0.68.8).
5. This is a knowledge point. The existing flow (gate, promote, release) stays as it is; only the branch names, the report wording and the deploy step follow the two settings.

## Examples (these become the failing tests)

| Setting | Event | Expected |
|---|---|---|
| none set, origin/HEAD = main | promote a task | merged into main; the line says published (= deployed) |
| prerelease=main, deploy=main | promote | same as above |
| prerelease=main, deploy=production | promote | merged into main; the line says "published to main, not deployed: merge main into production" |
| prerelease=main, deploy=production | a task with target production | refused: tasks never merge into the deploy branch; target the prerelease branch |
| prerelease=main, deploy=production | deploy with the user's verified yes | merges main into production (fast-forward or merge commit, never a force push), prints the deploy line |
| deploy=production, no yes | deploy | refused, one line naming the missing yes |
| only production_branch=main set (old key) | promote | works as prerelease=main, deploy=main |
| origin/HEAD = master | nothing set | both default to master |
