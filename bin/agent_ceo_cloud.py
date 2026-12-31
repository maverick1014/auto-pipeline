#!/usr/bin/env python3
"""The CEO role in a cloud session (requirements/cloud-ceo.md): what `agent-ceo.sh show` prints about the repo list.

In the cloud the CEO has no extra power, so there is no registry, no pid and no typed-record check here. This file only
reads the repo facts ceo_github_repos=<owner>/<name>[,...] (from the folder) and ceo_publish=auto (from GitHub's default
branch) of agent_repo.conf and prints. It changes no file of the repo.

    agent_ceo_cloud.py <folder>     exit 3 = a live registry on this machine: run the usual show

FOLDER is a repo, or the folder that holds the repos of a cloud session with several: the one repo there that has the fact
is used, also when FOLDER is a repo next to it; more than one is a question for the owner.
"""
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import agent_conf  # noqa: E402

ENTRY = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?/(?!\.{1,2}$)(?!.*\.git$)[A-Za-z0-9._-]+")
ADD = ("in a private repo add ceo_github_repos=<owner>/<name>[,...] to its agent_repo.conf; in a public repo leave it "
       "out, the owner names the repos in this chat")
READ = 'READ NOW: rules/ceo.md, "In the cloud"'
WORDS = re.compile(r"(?=.*\d{4}-\d\d-\d\d).*(?:\"[^\"]+\"|“[^”]+”|「[^」]+」)")   # a date and quoted words
LIMIT = 20   # seconds for all git calls of one show together
OTHER_REPO = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_NAMESPACE")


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


def publish_fact(text):
    """(last ceo_publish value in small letters, the comment on the line above it) in the TEXT of an agent_repo.conf. It
    splits lines and keys the way agent_conf.repo_conf does."""
    value = quote = above = ""
    for line in text.lstrip("\ufeff").splitlines():
        stripped = line.strip()
        if not stripped.startswith("#") and "=" in line:
            key, _, rest = line.partition("=")
            if key.strip() == "ceo_publish":
                value, quote = rest.strip().lower(), above
        above = stripped.lstrip("# ") if stripped.startswith("#") and "ceo_publish" not in stripped else ""
    return value, quote


def git(root, end, *args):
    """The output of a git call in ROOT, None when it fails or END (time.monotonic) comes first. It never asks for a
    password, and a GIT_DIR of the caller does not send it to another repo."""
    env = {k: v for k, v in os.environ.items() if k not in OTHER_REPO}
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        res = subprocess.run(["git", "-C", root] + list(args), stdin=subprocess.DEVNULL, capture_output=True, env=env,
                             encoding="utf-8", errors="replace", timeout=max(0.01, end - time.monotonic()))
    except (OSError, subprocess.SubprocessError):
        return None
    return res.stdout if res.returncode == 0 else None


def github_conf(root):
    """The text of agent_repo.conf at the newest commit of the default branch of origin, None when it cannot be read."""
    end = time.monotonic() + LIMIT
    top = (git(root, end, "rev-parse", "--show-toplevel") or "").strip()
    if not top or os.path.realpath(top) != os.path.realpath(root):   # no repo: git climbed to one around it
        return None
    refs = [line.split("\t") for line in (git(root, end, "ls-remote", "origin", "HEAD") or "").splitlines()]
    commit = next((r[0] for r in refs if len(r) == 2 and r[1] == "HEAD"), "")
    if not commit:
        return None
    place = commit + ":agent_repo.conf"
    text = git(root, end, "show", place)
    if text is None and git(root, end, "fetch", "-q", "--no-tags", "--no-write-fetch-head", "origin", commit) is not None:
        text = git(root, end, "show", place)
    return text


def publish_line(root, listed):
    """PUBLISH: auto only when the newest commit of the default branch on GitHub says so: an edit in the folder, a branch,
    a pull request or an old clone never decides it. ROOT is the repo with the list; LISTED: the list has a repo."""
    ask = "PUBLISH: ask: every merge needs the owner's yes"
    if not listed:
        return ask
    text = github_conf(root)
    if text is None:
        return ask + " (could not read agent_repo.conf on GitHub's default branch)"
    value, quote = publish_fact(text)
    if value != "auto":
        return ask
    if not WORDS.search(quote):
        return ask + " (ceo_publish=auto has no line above it with the owner's words and the date: tell him)"
    return "PUBLISH: auto: finished work goes out without asking, except what rules/ceo.md keeps for the owner; his words: " + quote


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
    """(value of the list, folder of the repo it comes from, names when several have one)."""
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
        return "", folder, sorted(os.path.basename(p) for p in having.values())
    path = list(having.values())[0] if having else folder
    return fact(path), path, []


def show_lines(folder):
    value, root, several = find(folder)
    name = "" if root == os.path.realpath(folder) else os.path.basename(root)
    if several:
        return ["CLOUD CEO: more than one repo here has a list: %s; ask the owner which one is the CEO's repo" % ", ".join(several)]
    good, bad = parse(value)
    out = ["left out: %s (want <owner>/<name>)" % b for b in bad]
    if not good:
        return ["CLOUD CEO: no repo in the list: " + ADD] + out + [publish_line(root, False), READ]
    return (["CLOUD CEO: this chat hands work to %d repo%s%s:" % (len(good), "" if len(good) == 1 else "s",
                                                                 " (list of %s)" % name if name else "")]
            + ["- " + r for r in good] + out + [publish_line(root, True), READ])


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
