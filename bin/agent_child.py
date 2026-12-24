#!/usr/bin/env python3
"""agent_child.py: the parent-child repo facts (requirements/child-repo.md) and the assign/remove script behind
/auto-pipeline:assign-child-repo. Python 3.9 stdlib.

Facts: the parent's agent_repo.conf has child_repos=<name>:<abs path>[,...], the child's has parent_repo=<abs path>.
A pair counts only when both sides name each other.

API: children(root), parent_of(root), problems(root), lock_pid(root), managed(root) (the hub's managed_repos=).
CLI: agent_child.py parent-of <root> | children <root> | <repo-name> | --remove <repo-name> (assign, cwd in the parent).
One refusal = one line, exit 1, nothing changes."""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import agent_conf  # noqa: E402

CONF = "agent_repo.conf"


class Refuse(Exception):
    pass


def git(root, *args):
    """(returncode, stdout) of git in root."""
    try:
        r = subprocess.run(["git", "-C", root] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           universal_newlines=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return r.returncode, r.stdout.strip()


def main_worktree(folder):
    """The main worktree of the repo that holds FOLDER; FOLDER itself when git does not know it."""
    code, text = git(folder, "worktree", "list", "--porcelain")
    if code == 0:
        for line in text.splitlines():
            if line.startswith("worktree "):
                return line[len("worktree "):]
    return folder


def values(root):
    """{key: last value} of <main worktree of root>/agent_repo.conf; {} when unreadable."""
    found = {}
    try:
        with open(os.path.join(main_worktree(root), CONF), encoding="utf-8", errors="replace") as fh:
            for line in fh.read().splitlines():
                if line.strip().startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                found[key.strip()] = value.strip()
    except OSError:
        pass
    return found


def norm(path):
    return os.path.realpath(path.rstrip("/") or "/")


def entries(root):
    """[(name, path)] of the child_repos= of root, as written."""
    out = []
    for item in values(root).get("child_repos", "").split(","):
        name, sep, path = item.strip().partition(":")
        if sep and name.strip() and path.strip():
            out.append((name.strip(), path.strip().rstrip("/") or "/"))
    return out


def managed(root, warn=True):
    """[(name, path)] of the managed_repos= of the hub ROOT (requirements/hub-repo-mode.md), checked.
    A bad entry (no name:path, relative path, path not an existing folder, duplicate name, the hub itself) is
    left out with one warning on stderr. Never raises; no fact gives []."""
    out = []
    try:
        raw = values(root).get("managed_repos", "")
        seen = set()
        for item in raw.split(","):
            item = item.strip()
            if not item:
                continue
            name, sep, path = item.partition(":")
            name, path = name.strip(), path.strip()
            why = ""
            if not (sep and name and path):
                why = "not <name>:<abs path>"
            elif not os.path.isabs(path):
                why = "path %s is not absolute" % path
            elif not os.path.isdir(path):
                why = "path %s does not exist" % path
            elif name in seen:
                why = "name listed twice"
            elif names(path, root):
                why = "that is the hub itself"
            if why:
                if warn:
                    sys.stderr.write("managed_repos: %s left out: %s\n" % (item.split(":", 1)[0] or item, why))
                continue
            seen.add(name)
            out.append((name, path.rstrip("/") or "/"))
    except Exception as exc:  # never raise: the fact is advisory
        if warn:
            sys.stderr.write("managed_repos: not read: %s\n" % exc)
    return out


def hub_of(root, project_dir):
    """(hub folder, name) when PROJECT_DIR is a hub (its agent_repo.conf has managed_repos=) that lists the repo ROOT
    (a main worktree or any worktree of it), else ("", ""). Quiet, never raises."""
    try:
        if not project_dir or not os.path.isdir(project_dir):
            return "", ""
        hub = main_worktree(project_dir)
        if names(hub, root):
            return "", ""
        for name, path in managed(hub, warn=False):
            if names(path, root):
                return hub, name
    except Exception:
        pass
    return "", ""


def raw_parent(root):
    return values(root).get("parent_repo", "").rstrip("/")


def names(a, b):
    """True when path A and path B are the same repo (the same main worktree)."""
    return norm(main_worktree(a)) == norm(main_worktree(b)) if os.path.isdir(a) and os.path.isdir(b) \
        else norm(a) == norm(b)


def children(root):
    """[(name, path)] of the children of root that name root back."""
    return [(n, p) for n, p in entries(root) if raw_parent(p) and names(raw_parent(p), root)]


def parent_of(root):
    """The parent repo path of root when that parent names root back, else ''."""
    parent = raw_parent(root)
    if parent and any(names(p, root) for _, p in entries(parent)):
        return parent
    return ""


def problems(root):
    """One line per one-sided claim, naming the missing side."""
    out = []
    for name, path in entries(root):
        if not (raw_parent(path) and names(raw_parent(path), root)):
            out.append("child %s of %s: %s must say parent_repo=%s" % (name, root, os.path.join(path, CONF), root))
    parent = raw_parent(root)
    if parent and not any(names(p, root) for _, p in entries(parent)):
        out.append("parent %s of %s: %s must list %s in child_repos=" % (parent, root, os.path.join(parent, CONF), root))
    return out


def state_dir(root):
    """Where the seat lock, the closed list and the watch status of ROOT live: the git common dir, else (a plain-folder
    hub, no git) <root>/.auto-pipeline, as agent-roots.sh PROJECT_GITDIR. Every lock reader uses it."""
    code, gd = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if code == 0 and gd:
        return gd
    return os.path.join(root, ".auto-pipeline")


def lock_pid(root):
    """The live pid in <git common dir>/agent_main.lock (first word), else None."""
    gd = state_dir(root)
    try:
        with open(os.path.join(gd, "agent_main.lock"), encoding="utf-8", errors="replace") as fh:
            pid = int(fh.read().split()[0])
    except (OSError, ValueError, IndexError):
        return None
    try:
        os.kill(pid, 0)
    except PermissionError:
        return pid
    except OSError:
        return None
    return pid


# ------------------------------------------------------------------ assign / remove

def find_child(parent, name):
    """The main checkout of the repo called NAME: the sibling folder, else `orca repo list`; None when not found."""
    sibling = os.path.join(os.path.dirname(parent), name)
    if os.path.isdir(sibling) and git(sibling, "rev-parse", "--git-dir")[0] == 0:
        return main_worktree(sibling)
    try:
        r = subprocess.run(["orca", "repo", "list", "--json"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           universal_newlines=True, timeout=60)
        for repo in json.loads(r.stdout)["result"]["repos"]:
            path = str(repo.get("path", ""))
            if path and os.path.basename(path.rstrip("/")).lower() == name.lower() and os.path.isdir(path):
                return main_worktree(path)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def check_ready(root):
    """Refuse when the conf is dirty or the checkout is off its working branch."""
    code, dirty = git(root, "status", "--porcelain", "--", CONF)
    if code == 0 and dirty:
        raise Refuse("%s has uncommitted changes in %s: commit or undo them first" % (root, CONF))
    want = agent_conf.working_branch(root)
    now = git(root, "symbolic-ref", "--short", "-q", "HEAD")[1]
    if not want or now != want:
        raise Refuse("%s is on %s, not on its working branch %s: switch to it first"
                     % (root, now or "no branch", want or "(none stored)"))


def read_conf(root):
    try:
        with open(os.path.join(root, CONF), encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def set_key(root, key, value):
    """Write key=value into root's conf: the last line of the key is replaced, else appended; value None drops the
    key's lines. Returns the whole line written ('' when dropped)."""
    lines = read_conf(root).splitlines()
    idx = [i for i, l in enumerate(lines) if "=" in l and not l.strip().startswith("#") and l.split("=", 1)[0].strip() == key]
    if value is None:
        lines = [l for i, l in enumerate(lines) if i not in idx]
        line = ""
    else:
        line = "%s=%s" % (key, value)
        if idx:
            lines[idx[-1]] = line
            lines = [l for i, l in enumerate(lines) if i not in idx[:-1]]
        else:
            lines.append(line)
    with open(os.path.join(root, CONF), "w", encoding="utf-8") as fh:
        fh.write("".join(l + "\n" for l in lines))
    return line


def commit(root, message):
    for args in (("add", CONF), ("commit", "-q", "-m", message, "--", CONF)):
        code, _ = git(root, *args)
        if code != 0:
            raise Refuse("git %s failed in %s" % (args[0], root))


def head(root):
    return git(root, "rev-parse", "-q", "--verify", "HEAD")[1]


def write_commit_all(steps):
    """steps: [(root, side, key, value, message)]. Write and commit one side, then the next. A failure restores what
    this run wrote: the failed side's conf is checked out again; an earlier side's commit is undone only while it is
    still that repo's HEAD. Raises one Refuse line naming the side that failed. Returns the lines written."""
    made = []
    lines = []
    for root, side, key, value, message in steps:
        before = head(root)
        try:
            lines.append(set_key(root, key, value))
            commit(root, message)
        except Refuse as exc:
            git(root, "reset", "-q", "HEAD", "--", CONF)
            git(root, "checkout", "--", CONF)
            for r, prev, now in reversed(made):
                if head(r) == now:
                    git(r, "reset", "-q", "--soft", prev)
                    git(r, "reset", "-q", "HEAD", "--", CONF)
                    git(r, "checkout", "--", CONF)
            raise Refuse("refused: the commit on the %s side failed (%s), nothing was kept: %s" % (side, root, exc))
        made.append((root, before, head(root)))
    return lines


def parent_main():
    code, top = git(os.getcwd(), "rev-parse", "--show-toplevel")
    if code != 0:
        raise Refuse("not inside a git repo: run it in the parent repo")
    return main_worktree(top)


CHILD_FACTS = ("core_paths", "build_cmd", "related_cmd", "api_paths")


def empty_facts(child):
    """The child facts that stay empty after an assign (core_paths with one entry only counts as thin), by name.
    Print only: nothing is seeded or written (audit-small-gaps c)."""
    have = values(child)
    out = []
    for key in CHILD_FACTS:
        text = have.get(key, "").strip()
        if not text:
            out.append(key)
        elif key == "core_paths" and len([x for x in text.split(",") if x.strip()]) == 1:
            out.append("core_paths (one entry only)")
    return out


def assign(name):
    parent = parent_main()
    child = find_child(parent, name)
    if not child:
        raise Refuse("no repo named %s: not a sibling folder of %s and not in orca repo list" % (name, parent))
    if norm(child) == norm(parent):
        raise Refuse("%s is this repo: a repo cannot be its own child" % name)
    other = raw_parent(child)
    if other and not names(other, parent):
        raise Refuse("%s already has parent_repo=%s: a child has one parent" % (name, other))
    if values(child).get("child_repos"):
        raise Refuse("%s has child_repos= itself: no grandchildren, one level only" % name)
    if values(parent).get("parent_repo"):
        raise Refuse("%s has parent_repo= itself: it is a child, one level only" % parent)
    if any(n == name and names(p, child) for n, p in children(parent)):
        print("already a child: %s of %s" % (name, parent))
        return 0
    for root in (parent, child):
        check_ready(root)
    kept = [(n, p) for n, p in entries(parent) if n != name]
    label = os.path.basename(parent)
    msg = "child-repo: assign %s as a child of %s" % (name, label)
    line, back = write_commit_all([
        (parent, "parent", "child_repos", ",".join("%s:%s" % (n, p) for n, p in kept + [(name, child)]), msg),
        (child, "child", "parent_repo", parent, msg)])
    print(line)
    print(back)
    print("committed only: push the working branch of %s and of %s" % (parent, child))
    gaps = empty_facts(child)
    if gaps:
        print("child facts empty in %s: %s; the main manager fills them in its agent_repo.conf "
              "(its tool blocks hardly fire without them)" % (child, ", ".join(gaps)))
    return 0


def remove(name):
    parent = parent_main()
    kept = [(n, p) for n, p in entries(parent) if n != name]
    mine = [p for n, p in entries(parent) if n == name]
    if not mine:
        raise Refuse("%s is not in child_repos= of %s" % (name, parent))
    child = main_worktree(mine[-1]) if os.path.isdir(mine[-1]) else ""
    touch_child = bool(child) and raw_parent(child) != "" and names(raw_parent(child), parent)
    check_ready(parent)
    if touch_child:
        check_ready(child)
    msg = "child-repo: remove %s" % name
    steps = [(parent, "parent", "child_repos", ",".join("%s:%s" % kv for kv in kept) if kept else None, msg)]
    if touch_child:
        steps.append((child, "child", "parent_repo", None, msg))
    write_commit_all(steps)
    print("removed %s from the children of %s" % (name, parent))
    print("committed only: push the working branch of %s%s" % (parent, " and of %s" % child if touch_child else ""))
    return 0


def todo_repo_of(root, task):
    """The managed repo name on the todo line TASK of the hub ROOT (" | repo <name>"), '' when none or no line."""
    try:
        with open(os.path.join(root, "agent_todo.txt"), encoding="utf-8", errors="replace") as fh:
            for line in fh:
                f = line.rstrip("\n").split(" | ")
                if f[0].strip() == task:
                    for x in f[3:]:
                        if x.startswith("repo ") and x[5:].strip():
                            return x[5:].strip()
                    return ""
    except OSError:
        pass
    return ""


def hub_mark(hub, wt):
    """hub-repo-mode: mark the worktree WT of a managed repo of HUB as a hub worktree: the file agent_hub (the hub's path)
    in the worktree's own git dir, never tracked. The guard treats any session in that worktree as a session of the hub."""
    wt = os.path.realpath(wt)
    if not os.path.isdir(wt):
        raise Refuse("hub mark: %s is not a folder" % wt)
    c1, gd = git(wt, "rev-parse", "--path-format=absolute", "--git-dir")
    c2, cd = git(wt, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if c1 != 0 or c2 != 0 or not gd:
        raise Refuse("hub mark: %s is not a git worktree" % wt)
    if norm(gd) == norm(cd):
        raise Refuse("hub mark: %s is a main checkout, not a worktree: only a worktree of a managed repo is marked" % wt)
    main = main_worktree(wt)
    if not any(names(p, main) for _, p in managed(hub, warn=False)):
        raise Refuse("hub mark: %s is not a repo of managed_repos= of %s" % (main, hub))
    with open(os.path.join(gd, "agent_hub"), "w", encoding="utf-8") as fh:
        fh.write(os.path.realpath(hub) + "\n")
    return gd


def hub_branch(task):
    """The hub's branch of a task in a managed repo: hub-<task>; a task that already begins with hub- keeps its name."""
    return task if task.startswith("hub-") else "hub-%s" % task


def hub_end(root, task):
    """hub-repo-mode: the end of a hub task. Pushes hub-<task> of the managed repo the todo line names and opens a PR to
    that repo's prerelease (staging) branch. Never merges or promotes. One line per refusal, nothing changes."""
    name = todo_repo_of(root, task)
    if not name:
        raise Refuse("hub end: todo line %s names no managed repo (agent-file.sh todo repo \"%s\" <name>)" % (task, task))
    path = dict(managed(root, warn=False)).get(name)
    if not path:
        raise Refuse("hub end: %s is not in managed_repos= of %s" % (name, root))
    branch = hub_branch(task)
    if git(path, "rev-parse", "--verify", "-q", "refs/heads/%s" % branch)[0] != 0:
        raise Refuse("hub end: %s has no branch %s" % (name, branch))
    base = agent_conf.production_branch(path)
    try:
        r = subprocess.run(["git", "-C", path, "push", "-u", "origin", branch], stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, universal_newlines=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Refuse("hub end: push of %s in %s failed: %s" % (branch, name, exc))
    if r.returncode != 0:
        lines = r.stderr.strip().splitlines() or ["push failed"]
        why = next((l for l in lines if l.startswith(("fatal:", "error:"))), lines[-1])
        raise Refuse("hub end: push of %s in %s failed: %s" % (branch, name, why))
    gh = os.environ.get("AGENT_HUB_GH") or "gh"
    title = "%s: hub task" % task
    try:
        r = subprocess.run([gh, "pr", "create", "--base", base, "--head", branch, "--title", title,
                            "--body", "Opened by the hub for task %s. The hub never merges: the owner of this repo does." % task],
                           cwd=path, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
                           timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Refuse("hub end: %s pushed, but the PR was not opened (%s): run gh pr create --base %s --head %s in %s"
                     % (branch, exc, base, branch, path))
    if r.returncode != 0:
        why = (r.stderr.strip().splitlines() or ["gh failed"])[-1]
        raise Refuse("hub end: %s pushed, but the PR was not opened (%s)" % (branch, why))
    print("hub end: %s pushed to %s; PR to %s: %s" % (branch, name, base, (r.stdout.strip().splitlines() or [""])[-1]))
    return 0


def hub_init(argv):
    """hub-repo-mode: agent-init.sh --hub <entries> [<dir>]. Writes managed_repos= and the empty agent files; no git."""
    if not argv or len(argv) > 2 or argv[0].startswith("-"):
        raise Refuse("usage: agent-init.sh --hub <name>:<abs path>[,<name>:<abs path>...] [<dir>]")
    hub = os.path.abspath(argv[1]) if len(argv) == 2 else os.getcwd()
    good, bad, seen = [], [], set()
    for item in argv[0].split(","):
        item = item.strip()
        name, sep, path = item.partition(":")
        name, path = name.strip(), path.strip()
        if not (sep and name and path) or not os.path.isabs(path):
            bad.append("%s: not <name>:<abs path>" % (item or "(empty)"))
        elif not os.path.isdir(path):
            bad.append("%s: %s does not exist" % (name, path))
        elif name in seen:
            bad.append("%s: listed twice" % name)
        elif os.path.exists(hub) and norm(path) == norm(hub):
            bad.append("%s: that is the hub itself" % name)
        else:
            seen.add(name)
            good.append("%s:%s" % (name, path.rstrip("/") or "/"))
    if bad:
        raise Refuse("hub init: %s" % "; ".join(bad))
    probe = hub
    while probe and not os.path.isdir(probe) and probe != os.path.dirname(probe):
        probe = os.path.dirname(probe)
    code, top = git(probe, "rev-parse", "--show-toplevel")
    if code == 0 and top and norm(top) != norm(hub):
        raise Refuse("hub init: %s sits inside the git repo %s: a plain-folder hub must not (make it a git repo of its "
                     "own, or pick another folder)" % (hub, top))
    os.makedirs(hub, exist_ok=True)
    conf = os.path.join(hub, CONF)
    line = "managed_repos=%s" % ",".join(good)
    try:
        with open(conf, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        lines = []
    if line in lines:
        said = "managed_repos= already set"
    else:
        keep = [l for l in lines if not l.strip().startswith("managed_repos=")]
        with open(conf, "w", encoding="utf-8") as fh:
            fh.write("".join(l + "\n" for l in keep + [line]))
        said = "wrote %s" % line
    for f in ("agent_todo.txt", "agent_completed.txt", "agent_ideas.txt", "agent_worktree.txt"):
        if not os.path.exists(os.path.join(hub, f)):
            open(os.path.join(hub, f), "a").close()
    print("hub init: %s in %s; agent files ready%s" % (said, conf,
          "" if os.path.exists(os.path.join(hub, ".git")) else " (no git here: the seat lives in .auto-pipeline)"))
    return 0


def main(argv):
    try:
        if len(argv) >= 1 and argv[0] == "hub-init":
            return hub_init(argv[1:])
        if len(argv) == 3 and argv[0] == "hub-mark":
            gd = hub_mark(argv[1], argv[2])
            print("hub mark: %s is a worktree of the hub %s (%s/agent_hub)" % (argv[2], argv[1], gd))
            return 0
        if len(argv) == 3 and argv[0] == "hub-end":
            return hub_end(argv[1], argv[2])
        if len(argv) == 2 and argv[0] == "managed":
            for name, path in managed(argv[1], warn=False):
                print("%s %s" % (name, path))
            return 0
        if len(argv) == 3 and argv[0] == "hub-of":
            print(hub_of(argv[1], argv[2])[0])
            return 0
        if len(argv) == 2 and argv[0] == "parent-of":
            print(parent_of(argv[1]))
            return 0
        if len(argv) == 2 and argv[0] == "children":
            for n, p in children(argv[1]):
                print("%s\t%s" % (n, p))
            return 0
        if len(argv) == 2 and argv[0] == "--remove":
            return remove(argv[1])
        if len(argv) == 1 and not argv[0].startswith("-"):
            return assign(argv[0])
    except Refuse as exc:
        sys.stderr.write("%s\n" % exc)
        return 1
    sys.stderr.write("usage: agent-child-repo.sh <repo-name> | --remove <repo-name>\n")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
