#!/usr/bin/env python3
"""The CEO role in a cloud session (requirements/cloud-ceo.md): the repo list and what to print about it.

In the cloud the CEO has no extra power, so there is no registry, no pid and no typed-record check here. This file only
reads the repo fact ceo_github_repos=<owner>/<name>[,...] of agent_repo.conf and prints. It writes nothing.

    agent_ceo_cloud.py show <root>     what `agent-ceo.sh show` prints in the cloud; exit 3 = not this case, run the usual show
    agent_ceo_cloud.py start <root>    the one start line; nothing when the repo has no list
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

ENTRY = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?/(?!\.{1,2}$)[A-Za-z0-9._-]+")
READ = 'rules/ceo.md, "In the cloud"'
ADD = "add ceo_github_repos=<owner>/<name>[,...] to agent_repo.conf; nothing is handed out until then"


def in_cloud(env=None):
    return (os.environ if env is None else env).get("CLAUDE_CODE_REMOTE", "") == "true"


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


def repos(root):
    import agent_conf
    return parse(agent_conf.repo_conf(root)[0].get("ceo_github_repos", ""))


def count(good):
    return "%d repo%s" % (len(good), "" if len(good) == 1 else "s")


def show_lines(root):
    good, bad = repos(root)
    if good:
        out = ["CLOUD CEO: this chat hands work to %s:" % count(good)] + ["- " + r for r in good]
    else:
        out = ["CLOUD CEO: no repo in the list: " + ADD]
    out += ["left out: %s (want <owner>/<name>)" % b for b in bad]
    if good:
        out.append("READ NOW: " + READ)
    return out


def start_lines(root):
    good, bad = repos(root)
    if not good:
        return []
    left = "; left out: %s (want <owner>/<name>)" % ", ".join(bad) if bad else ""
    return ["CLOUD CEO: this chat hands work to %s (list: agent-ceo.sh show)%s. Follow %s. A session the CEO opened is "
            "not the CEO: its brief wins" % (count(good), left, READ)]


def main(argv):
    if len(argv) != 2 or argv[0] not in ("show", "start"):
        sys.stderr.write("usage: agent_ceo_cloud.py show|start <root>\n")
        return 2
    import agent_ceo_registry
    if not in_cloud() or agent_ceo_registry.live_ceo():
        return 3
    for line in (show_lines if argv[0] == "show" else start_lines)(argv[1]):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
