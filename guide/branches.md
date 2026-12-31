# The working branch

The working branch (`ap-main-<name>`) is a person's own long-lived integration branch. Every task merges there first. It reaches the production branch (`main`) only after green affected tests and the owner's yes.

## Three layers

| Layer | Branch | Owner | Lifetime | What lands there |
|---|---|---|---|---|
| 1. Task branch | Named after the task, e.g. `claims-race-fix` (own worktree) | One task | Deleted after the merge | The work of that one task |
| 2. Working branch | `ap-main-<name>` | One per person | Kept | Every merged task of that person |
| 3. Production branch | `main` | Shared | Kept | The released version |

## Compared with the usual GitHub flow

| | Usual GitHub flow | Here |
|---|---|---|
| A feature branch merges into | `main`, by a pull request | The working branch |
| What goes to `main` | Every merged feature | Only the working branch, on the owner's yes |
| Branches in the middle | None | One working branch per person |

It is the same idea as the `develop` branch of git-flow, but one per person.

## Worked example

1. The task `claims-race-fix` is built on its own branch and worktree.
2. It is merged into `ap-main-<name>`. Its branch is deleted.
3. When the batch is done, the tests affected since `main`, plus the guard tests, are green.
4. The owner says ok. The working branch is published to `main`.

One ok covers what his words mean: the same task's retries, bug fixes found while verifying, the version bump and the release. A batch he names is covered as a whole. In the plugin repo `agent-promote.sh` bumps the patch version itself (a `--task` merge and a full publish), so merge and release happen in one call.

That is how 0.50.0 went out on 2026-11-30.

## Why the extra layer

1. **Fast.** Each task runs only its related tests. Batch end and release run only what the diff from `main` affects, plus the guard tests.
2. **Safe.** Nothing reaches `main` without the owner's yes.
3. **Many people.** Each person has their own working branch. Other people's releases on `main` are merged in at the start of a batch and again before a publish (`agent-promote.sh --sync`). The release check runs on that result.

## How it is created

| Question | Answer |
|---|---|
| Name | `ap-main-` + the git `user.name` in lower case, every run of other characters becomes one `-`. `Jane` gives `ap-main-jane`; `Jane Lee` gives `ap-main-jane-lee`. |
| No `user.name` | The login name; if that is empty too, `user`. |
| Made by | `/auto-pipeline:init`, and checked at every main manager start. |
| Where it comes from | If origin already has it, the clone tracks it. Otherwise it is made from the production branch and pushed to origin. |
| Stored | Once per clone, in git config `auto-pipeline.workingbranch`. A clone that already stored a name keeps it. |
| Checkout | A new repo is switched to it by init. A repo that already uses the plugin only gets a WORKING BRANCH line telling you to run `git switch ap-main-<name>` at a quiet point (no uncommitted work, no merge running). |
| Rename | Change "Flow: Working branch" in Configure (`/plugin` > Installed > auto-pipeline > Configure) before the first start in a clone. A clone that already stored a name keeps it. To switch, also run `git config --local --unset auto-pipeline.workingbranch`; the next main manager start then makes the new branch from `main`, and work not yet on `main` stays on the old branch. A setting equal to the production branch is never used. |

## Not temporary

The working branch is never deleted by the clean-up or the sweep. It is pushed to origin. The next batch reuses it.

## Urgent fix

An urgent fix skips the working branch:

1. Branch from `main`.
2. Make the smallest fix; review it and run its related tests.
3. Publish to `main` (`agent-promote.sh --task`; his words at dispatch are the yes).
4. Merge `main` back into the working branch.

## Caveat

Two people with the same git `user.name` share one working branch. Give each person a different `user.name`.
