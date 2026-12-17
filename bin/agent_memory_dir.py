"""memory-symlink-dir: under Orca, <config dir>/projects is a symlink to ~/.claude/projects, so the auto-memory
dir an agent gets goes through a symlink and every memory write asks "outside working directory ... via a
symlink". The fix that works (live probe 2026-12-17): the repo's own .claude/settings.local.json holds
{"autoMemoryDirectory": "<realpath of projects/<slug>/memory>"}.

    agent_memory_dir.py apply [--repo P] [--config-dir D] [--worktrees-only] [--main M --common G]

--main/--common: the main checkout and the common git dir, when the caller already knows them (the session start): no git is run to find them.
--worktrees-only: do nothing unless P is a linked worktree (the session-start safety net). P is a repo or a worktree of it (default: the current directory). The slug is Claude Code's own: the absolute
real path of the MAIN checkout with every character that is not a letter or digit turned into "-" ("/" and "."
are the ones that occur in paths: /a/.b -> -a--b). A worktree uses the main repo's memory dir (memory is per repo,
not per task). A plain terminal (projects is no symlink) gets nothing. Merge only: every other key kept, a
timestamped backup first, invalid JSON refused (exit 1, nothing written). The file is git-ignored: a main repo gets
the lines in .gitignore (said out loud), a worktree in the common .git/info/exclude (no tracked file touched).
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time

KEY = "autoMemoryDirectory"
REL = os.path.join(".claude", "settings.local.json")
IGNORE_LINES = (".claude/settings.local.json", ".claude/settings.local.json.bak-*")


class Refused(Exception):
    pass


def config_dir(arg=None):
    return arg or os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def slug(path):
    return re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(path))


def git(path, *args):
    try:
        res = subprocess.run(["git", "-C", path] + list(args), capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return ""
    return res.stdout if res.returncode == 0 else ""


def repo_roots(path):
    """(this checkout's toplevel, the main checkout, the common git dir), all real paths; ("", "", "") outside git."""
    top = git(path, "rev-parse", "--show-toplevel").strip()
    if not top:
        return "", "", ""
    main = top
    for line in git(path, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            main = line[len("worktree "):].strip() or top
            break
    common = git(path, "rev-parse", "--git-common-dir").strip()
    if common and not os.path.isabs(common):
        common = os.path.join(path, common)
    return os.path.realpath(top), os.path.realpath(main), os.path.realpath(common) if common else ""


def memory_dir(cfg, main):
    """The real memory dir of the main repo, or None when projects is no symlink (nothing to fix)."""
    proj = os.path.join(cfg, "projects")
    if not os.path.islink(proj):
        return None
    return os.path.realpath(os.path.join(proj, slug(main), "memory"))


def load(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        data = json.loads(text) if text.strip() else {}
    except ValueError as exc:
        raise Refused("%s is not valid JSON (%s). Nothing written." % (path, exc))
    if not isinstance(data, dict):
        raise Refused("%s is not a JSON object. Nothing written." % path)
    return data


def ignored(top, rel):
    try:
        res = subprocess.run(["git", "-C", top, "check-ignore", "-q", "--no-index", rel], capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return False
    return res.returncode == 0


def append_lines(path, lines):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = ""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    have = set(text.splitlines())
    add = [l for l in lines if l not in have]
    if add:
        with open(path, "a", encoding="utf-8") as fh:
            if text and not text.endswith("\n"):
                fh.write("\n")
            fh.write("\n".join(add) + "\n")
    return add


def ensure_ignored(top, is_worktree, common):
    """Make the settings file and its backups git-ignored. Returns the sentence to say, or ""."""
    missing = [l for l in IGNORE_LINES if not ignored(top, l.replace("*", "x"))]
    if not missing:
        return ""
    if is_worktree and common:
        target = os.path.join(common, "info", "exclude")
        shown = ".git/info/exclude"
    else:
        target = os.path.join(top, ".gitignore")
        shown = ".gitignore"
    added = append_lines(target, missing)
    return "added to %s: %s" % (shown, ", ".join(added)) if added else ""


def apply(repo, cfg, worktrees_only=False, known=None):
    if known and known[0] and known[1]:
        top, main, common = os.path.realpath(repo), os.path.realpath(known[0]), os.path.realpath(known[1])
    else:
        top, main, common = repo_roots(repo)
    if not top:
        print("memory dir: %s is not in a git repo: nothing written." % repo)
        return 0
    if worktrees_only and top == main:
        return 0
    want = memory_dir(cfg, main)
    if want is None:
        print("memory dir: %s is no symlink: nothing to fix, nothing written." % os.path.join(cfg, "projects"))
        return 0
    path = os.path.join(top, REL)
    data = load(path)
    if data.get(KEY) == want:
        print("memory dir: unchanged: %s already holds %s." % (path, KEY))
    else:
        if os.path.exists(path):
            backup = "%s.bak-%s" % (path, time.strftime("%Y%m%d-%H%M%S"))
            n = 1
            while os.path.exists(backup):
                backup = "%s.bak-%s-%d" % (path, time.strftime("%Y%m%d-%H%M%S"), n)
                n += 1
            shutil.copy2(path, backup)
            print("memory dir: backup: %s" % backup)
        data[KEY] = want
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        os.replace(tmp, path)
        print("memory dir: wrote %s = %s (%s)" % (KEY, want, path))
    said = ensure_ignored(top, top != main, common)
    if said:
        print("memory dir: " + said)
    return 0


def main(argv):
    if not argv or argv[0] != "apply":
        sys.stderr.write("usage: agent_memory_dir.py apply [--repo P] [--config-dir D] [--worktrees-only] [--main M --common G]\n")
        return 2
    repo, cfg, i, only, known = os.getcwd(), None, 1, False, ["", ""]
    while i < len(argv):
        if argv[i] == "--worktrees-only":
            only, i = True, i + 1
            continue
        if argv[i] in ("--repo", "--config-dir", "--main", "--common") and i + 1 < len(argv):
            if argv[i] in ("--main", "--common"):
                known[0 if argv[i] == "--main" else 1] = argv[i + 1]
            elif argv[i] == "--repo":
                repo = argv[i + 1]
            else:
                cfg = argv[i + 1]
            i += 2
        else:
            sys.stderr.write("agent_memory_dir.py: bad argument: %s\n" % argv[i])
            return 2
    try:
        return apply(repo, config_dir(cfg), only, known)
    except Refused as exc:
        sys.stderr.write("agent-init.sh: %s\n" % exc)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
