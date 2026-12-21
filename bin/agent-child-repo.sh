#!/usr/bin/env bash
# agent-child-repo.sh — make a repo the child of this one (requirements/child-repo.md), or undo it.
#
#   agent-child-repo.sh <repo-name>
#       run with the cwd in the parent repo (any folder of it). Finds the child's main checkout: the sibling folder
#       <name>, else `orca repo list`. Writes child_repos=<name>:<path> into the parent's agent_repo.conf and
#       parent_repo=<parent> into the child's, commits each file on its repo's working branch (no push), prints both lines.
#   agent-child-repo.sh --remove <repo-name>
#       drops both facts and commits the same way.
#
# Refused (one line, exit 1, nothing changes): repo not found, the repo is the parent, the child has another parent or
# children, the parent is a child, a dirty agent_repo.conf, a checkout off its working branch. Logic: agent_child.py.
exec python3 "$(cd "$(dirname "$0")" && pwd -P)/agent_child.py" "$@"
