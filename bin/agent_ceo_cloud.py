#!/usr/bin/env python3
"""The CEO role in a cloud session (requirements/cloud-ceo.md): what `agent-ceo.sh show` prints about the repo list.

In the cloud the CEO has no extra power, so there is no registry, no pid and no typed-record check here. This file only
reads the repo fact ceo_github_repos=<owner>/<name>[,...] of agent_repo.conf and prints. It writes nothing.

    agent_ceo_cloud.py <folder>     exit 3 = a live registry on this machine: run the usual show

FOLDER is a repo, or a folder that holds several repos (a cloud session with more than one): then the one repo in it
that has the fact is used; more than one is a question for the owner.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import agent_conf  # noqa: E402

ENTRY = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?/(?!\.{1,2}$)[A-Za-z0-9._-]+")
ADD = "add ceo_github_repos=<owner>/<name>[,...] to its agent_repo.conf; nothing is handed out until then"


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


def find(folder):
    """(value of the fact, name of the repo below FOLDER it comes from or "", names when several have one)."""
    value = fact(folder)
    if value or os.path.exists(os.path.join(folder, ".git")):
        return value, "", []
    below = [n for n in sorted(os.listdir(folder)) if fact(os.path.join(folder, n))]
    if len(below) == 1:
        return fact(os.path.join(folder, below[0])), below[0], []
    return "", "", below


def show_lines(folder):
    value, name, several = find(folder)
    if several:
        return ["CLOUD CEO: more than one repo here has a list: %s; ask the owner which one is the CEO's repo" % ", ".join(several)]
    good, bad = parse(value)
    out = ["left out: %s (want <owner>/<name>)" % b for b in bad]
    if not good:
        return ["CLOUD CEO: no repo in the list: " + ADD] + out
    return (["CLOUD CEO: this chat hands work to %d repo%s%s:" % (len(good), "" if len(good) == 1 else "s",
                                                                 " (list of %s)" % name if name else "")]
            + ["- " + r for r in good] + out + ['READ NOW: rules/ceo.md, "In the cloud"'])


def main(argv):
    if len(argv) != 1:
        sys.stderr.write("usage: agent_ceo_cloud.py <folder>\n")
        return 2
    import agent_ceo_registry
    if agent_ceo_registry.live_ceo():
        return 3
    print("\n".join(show_lines(argv[0])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
