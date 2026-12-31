#!/usr/bin/env python3
"""The CEO role in a cloud session (requirements/cloud-ceo.md): what `agent-ceo.sh show` prints about the repo list.

In the cloud the CEO has no extra power, so there is no registry, no pid and no typed-record check here. This file only
reads the repo fact ceo_github_repos=<owner>/<name>[,...] of agent_repo.conf and prints. It writes nothing.

    agent_ceo_cloud.py <folder>     exit 3 = a live registry on this machine: run the usual show

FOLDER is a repo, or the folder that holds the repos of a cloud session with several: the one repo there that has the fact
is used, also when FOLDER is a repo next to it; more than one is a question for the owner.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import agent_conf  # noqa: E402

ENTRY = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?/(?!\.{1,2}$)(?!.*\.git$)[A-Za-z0-9._-]+")
ADD = ("in a private repo add ceo_github_repos=<owner>/<name>[,...] to its agent_repo.conf; in a public repo leave it "
       "out, the owner names the repos in this chat")
READ = 'READ NOW: rules/ceo.md, "In the cloud"'


def parse(value):
    """(good entries once each in order, bad entries as written) of a ceo_github_repos value."""
    good, bad, seen = [], [], set()
    for item in [i.strip() for i in (value or "").split(",") if i.strip()]:
        if not ENTRY.fullmatch(item):
            bad.append(item)
        elif item.lower() not in seen:
            seen.add(item.lower())
            good.append(item)
    return good, bad


def fact(root):
    return agent_conf.repo_conf(root)[0].get("ceo_github_repos", "").strip()


def same_repo(path):
    """The git folder a checkout belongs to: the same for a repo and its worktrees; "" for no repo."""
    dot = os.path.join(path, ".git")
    if os.path.isfile(dot):
        try:
            with open(dot, encoding="utf-8", errors="replace") as fh:
                dot = os.path.join(path, fh.read().partition("gitdir:")[2].strip())
        except OSError:
            return path
    return os.path.realpath(dot).split("/.git/worktrees/")[0].removesuffix("/.git") if os.path.exists(dot) else ""


def find(folder):
    """(value of the fact, name of the repo it comes from when that is not FOLDER, names when several have one)."""
    folder = os.path.realpath(folder)
    base = os.path.dirname(folder) if same_repo(folder) else folder
    try:
        names = sorted(os.listdir(base))
    except OSError:
        names = []
    having = {}   # FOLDER itself first; a repo and its worktrees count once
    for path in [folder] + [os.path.join(base, n) for n in names]:
        if fact(path):
            having.setdefault(same_repo(path) or path, path)
    if len(having) > 1:
        return "", "", sorted(os.path.basename(p) for p in having.values())
    if not having:
        return "", "", []
    path = list(having.values())[0]
    return fact(path), "" if path == folder else os.path.basename(path), []


def show_lines(folder):
    value, name, several = find(folder)
    if several:
        return ["CLOUD CEO: more than one repo here has a list: %s; ask the owner which one is the CEO's repo" % ", ".join(several)]
    good, bad = parse(value)
    out = ["left out: %s (want <owner>/<name>)" % b for b in bad]
    if not good:
        return ["CLOUD CEO: no repo in the list: " + ADD] + out + [READ]
    return (["CLOUD CEO: this chat hands work to %d repo%s%s:" % (len(good), "" if len(good) == 1 else "s",
                                                                 " (list of %s)" % name if name else "")]
            + ["- " + r for r in good] + out + [READ])


def main(argv):
    if len(argv) != 1:
        sys.stderr.write("usage: agent_ceo_cloud.py <folder>\n")
        return 2
    import agent_ceo_registry
    if agent_ceo_registry.live_ceo():
        return 3
    sys.stdout.reconfigure(errors="backslashreplace")   # a bad entry may hold any character
    print("\n".join(show_lines(argv[0])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
