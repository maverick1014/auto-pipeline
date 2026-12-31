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
    """(value of the fact, name of the repo it comes from when that is not FOLDER, names when several have one)."""
    folder = os.path.realpath(folder)
    here = os.path.basename(folder) if os.path.exists(os.path.join(folder, ".git")) else ""
    base = os.path.dirname(folder) if here else folder
    try:
        names = sorted(os.listdir(base))
    except OSError:
        names = [here] if here else []
    having = [n for n in names if fact(os.path.join(base, n))]
    if len(having) > 1:
        return "", "", having
    if not having:
        return "", "", []
    return fact(os.path.join(base, having[0])), "" if having[0] == here else having[0], []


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
    sys.stdout.reconfigure(errors="backslashreplace")   # a bad entry may hold any character
    print("\n".join(show_lines(argv[0])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
