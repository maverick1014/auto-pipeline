#!/usr/bin/env python3
"""FOLLOW-UP lines of requirements/*.md (follow-up-todo, owner rule 2026-12-15).

A line `FOLLOW-UP: <task> after <gating task>` (an optional "- " or "* " first, the part may sit in backticks) is a later step of a requirement doc.
It "has a todo line" when its task is a name in agent_todo.txt (first field) or agent_completed.txt (second field).

  agent_followup.py <root> done <task>   the follow-ups gated on <task> with no todo line, one WARNING line each
  agent_followup.py <root> list          every follow-up with no todo line, or "no unqueued follow-ups"

Always exit 0: a warning never changes the verb that prints it. Any read failure prints nothing (list: the none line).
"""
import glob
import os
import re
import sys

LINE = re.compile(r"^\s*(?:[-*]\s+)?`?FOLLOW-UP:\s*(\S+)\s+after\s+(\S+)")


def clean(name):
    """A name without the trailing punctuation and backticks of its sentence."""
    return name.rstrip("`.,;:)")


def names(path, field):
    out = set()
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                parts = raw.rstrip("\n").split(" | ")
                if len(parts) > field:
                    out.add(parts[field].strip())
    except OSError:
        pass
    return out


def follow_ups(root):
    """[(task, gate, relative file, line number)] in file and line order."""
    found = []
    for path in sorted(glob.glob(os.path.join(root, "requirements", "*.md"))):
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                for n, raw in enumerate(fh, 1):
                    m = LINE.match(raw)
                    if m:
                        found.append((clean(m.group(1)), clean(m.group(2)), "requirements/" + os.path.basename(path), n))
        except OSError:
            continue
    return found


def unqueued(root):
    have = names(os.path.join(root, "agent_todo.txt"), 0) | names(os.path.join(root, "agent_completed.txt"), 1)
    return [f for f in follow_ups(root) if f[0] not in have]


def line(f):
    return "WARNING follow-up %s (after %s, %s:%d) has no todo line: todo add it and queue it" % f


def main(argv):
    if len(argv) < 3:
        return 0
    root, verb = argv[1], argv[2]
    try:
        hits = unqueued(root)
    except Exception:
        hits = []
    if verb == "done" and len(argv) > 3:
        hits = [f for f in hits if f[1] == argv[3]]
        for f in hits:
            print(line(f))
    elif verb == "list":
        for f in hits:
            print(line(f))
        if not hits:
            print("no unqueued follow-ups")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
