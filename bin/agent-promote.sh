#!/usr/bin/env bash
# agent-promote.sh — the working branch to production, only on the owner's verified words (check-blocks sections 28-30, 34).
#
#   agent-promote.sh --owner-quote "<words>" --means "<action>" [--question "<q>"] [--time <t>] [--relayed-from <folder>] [--relayed-by-leader <transcript file> --time "YYYY-MM-DD HH:MM"]
#       publish: verify the words, sync (production into the working branch), the last nightly must be green on the working
#       branch tip, production must be an ancestor; then push the tip to origin/<production>, the local production ref follows,
#       the checkout stays on the working branch; the release build (bin/agent-release.sh --push) runs right after.
#       --paired "<child>: <plan>" (once per child repo; or "<child>: none (<why>)"): a repo with child_repos refuses to publish without it; prints a CHILD TASK line per child after.
#       in the plugin repo both the full publish and --task bump the patch version when it is not above the release branch.
#       --skip-full-run-quote "<words>": when the nightly is not ok, his separate verified words skip the full run for this publish, for this commit only;
#         the skip words may have their own [--skip-time <t>] [--skip-question "<q>"] [--skip-relayed-from <folder>] (each optional, each only narrows);
#   agent-promote.sh --task "<task>" --branch <branch> [--results <file>] [--paired "<child>: <plan>"]...
#       the direct path: first the task's CHECK lines are gathered from its worktree (agent_worktree.txt);
#       --results <file> (a task on another machine: the CHECK lines of its REPORT) goes on to the gate; the words are the ones stored at `todo add --target production --owner-quote` (no quote here);
#       the gate runs first (agent-file.sh checks gate), nothing is pushed on GATE REFUSED; then <branch> is merged (--no-ff) into origin/<production> in a short-lived worktree and pushed, the
#       release build runs, then production is merged back into the working branch and pushed.
#   agent-promote.sh --sync
#       in the main checkout (on the working branch): merge origin/<production> into the working branch when it is not in
#       yet, push the working branch.
#
#   agent-promote.sh --deploy --owner-quote "<words>" --means "<action>" [--question "<q>"] [--time <t>] [--relayed-from <folder>] [--relayed-by-leader <transcript file>]
#       when deploy_branch differs from the prerelease branch: after verifying his words, merge origin/<prerelease> into origin/<deploy>
#       (fast-forward, else a merge commit; never a force push). --task also takes --target <branch>: only the prerelease branch is allowed.
#
# Production (= prerelease) branch: prerelease_branch (old key production_branch) in agent_repo.conf, else the target of origin/HEAD, else main.
# Deploy branch: deploy_branch in agent_repo.conf, else origin/HEAD (see agent-settings.sh branches).
# One refusal = one line, exit 1, nothing changes. Logic: agent_promote.py.
exec python3 "$(cd "$(dirname "$0")" && pwd -P)/agent_promote.py" "$@"
