#!/usr/bin/env python3
"""agent_files_check.py - does the running plugin hold exactly the files of its release?

    agent_files_check.py <plugin root> <marketplace copy>

Compares every ship file of the release commit (HEAD of the marketplace copy, when its
.claude-plugin/plugin.json there has the plugin's version) with the git blob hash of the same path under
<plugin root>. Prints one line, exit 0 (ok, unchecked) or 1 (TAMPERED):
    PLUGIN FILES ok <V> (<n> files match the release)
    PLUGIN FILES TAMPERED <V>: <path> changed, <path> missing, <path> added      (path order)
    PLUGIN FILES unchecked: <why>
Python 3.9, stdlib only. No git call per file: the blob hash is computed here.
"""

import hashlib
import json
import os
import subprocess
import sys

SHIP = [".claude-plugin", "hooks", "bin", "skills", "agents", "PRINCIPLES.md", "rules", "GLOSSARY.md", "NOTICE.md"]
ADDED_DIRS = ("bin", "hooks", "skills", "agents")


def git(copy, *args):
    r = subprocess.run(["git", "-C", copy] + list(args), capture_output=True, timeout=20)
    return r.returncode, r.stdout


def blob(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def installed_copy(root):
    """True when root lies under <config home>/plugins/cache/ (CLAUDE_CONFIG_DIR and ~/.claude, realpath both sides)."""
    homes = [os.environ.get("CLAUDE_CONFIG_DIR") or "", os.path.join(os.path.expanduser("~"), ".claude")]
    real = os.path.realpath(root)
    for h in homes:
        if not h:
            continue
        cache = os.path.realpath(os.path.join(h, "plugins", "cache"))
        if real.startswith(cache + os.sep):
            return True
    return False


def check(root, copy):
    if not installed_copy(root):
        return 0, "PLUGIN FILES unchecked: %s is not an installed plugin copy" % root
    try:
        with open(os.path.join(root, ".claude-plugin", "plugin.json"), encoding="utf-8") as fh:
            mine = str(json.load(fh).get("version") or "")
    except (OSError, ValueError):
        return 0, "PLUGIN FILES unchecked: no readable .claude-plugin/plugin.json in %s" % root
    if not os.path.isdir(copy):
        return 0, "PLUGIN FILES unchecked: no marketplace copy at %s" % copy
    try:
        rc, out = git(copy, "show", "HEAD:.claude-plugin/plugin.json")
    except (OSError, subprocess.SubprocessError):
        return 0, "PLUGIN FILES unchecked: git is not available"
    if rc != 0:
        return 0, "PLUGIN FILES unchecked: the marketplace copy %s is not a git repo with a release commit" % copy
    try:
        theirs = str(json.loads(out.decode("utf-8")).get("version") or "")
    except ValueError:
        return 0, "PLUGIN FILES unchecked: the marketplace copy's plugin.json is not readable"
    if theirs != mine:
        return 0, "PLUGIN FILES unchecked: the marketplace copy is %s, the plugin is %s" % (theirs or "?", mine or "?")
    rc, out = git(copy, "ls-tree", "-r", "-z", "HEAD", "--", *SHIP)
    if rc != 0:
        return 0, "PLUGIN FILES unchecked: git ls-tree failed in %s" % copy
    want = {}
    for ent in out.split(b"\0"):
        if not ent:
            continue
        meta, _, path = ent.partition(b"\t")
        parts = meta.split()
        if len(parts) == 3 and parts[1] == b"blob":
            want[path.decode("utf-8", "surrogateescape")] = (parts[0], parts[2].decode())
    bad = {}
    for rel, (mode, sha) in want.items():
        full = os.path.join(root, rel)
        try:
            if mode == b"120000":
                data = os.readlink(full).encode("utf-8", "surrogateescape")
            else:
                with open(full, "rb") as fh:
                    data = fh.read()
        except OSError:
            bad[rel] = "missing"
            continue
        if blob(data) != sha:
            bad[rel] = "changed"
    for top in ADDED_DIRS:
        for dirpath, dirs, files in os.walk(os.path.join(root, top)):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in files:
                if name == ".DS_Store" or name.endswith(".pyc"):
                    continue
                rel = os.path.relpath(os.path.join(dirpath, name), root).replace(os.sep, "/")
                if rel not in want:
                    bad[rel] = "added"
    if bad:
        return 1, "PLUGIN FILES TAMPERED %s: %s" % (mine, ", ".join("%s %s" % (p, bad[p]) for p in sorted(bad)))
    return 0, "PLUGIN FILES ok %s (%d files match the release)" % (mine, len(want))


def main(argv):
    if len(argv) != 3:
        print("usage: agent_files_check.py <plugin root> <marketplace copy>", file=sys.stderr)
        return 2
    try:
        rc, line = check(os.path.abspath(argv[1]), argv[2])
    except Exception as e:  # never a false alarm from a crash
        rc, line = 0, "PLUGIN FILES unchecked: %s" % " ".join(str(e).split())[:80]
    print(line)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
