#!/usr/bin/env python3
"""agent_manager_open.py - the LAUNCH record of a reopened main manager (manager-on-demand). python3 stdlib only.

  agent_manager_open.py record <project root> <git dir> <pane handle> <caller pid> <title>

Appends one pane record to <project root>/agent_state.txt (under the state lock the guard uses):
  LAUNCH manager_<handle>: pane | task main-manager | <title> | since <t> | pid <caller> | by manager-open | pane <handle>
The same handle twice writes once. A pane record is never an agent of a session (agent_context.running_agent skips it).
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def record(root, gitdir, handle, pid, title):
    import agent_guard as g
    fields = {"key": "manager_%s" % handle, "kind": "pane", "task": "main-manager", "title": g.clean_title(title),
              "since": time.strftime(g.FMT), "pid": str(int(pid) or os.getpid()), "by": "manager-open", "pane": handle}
    path = os.path.join(root, "agent_state.txt")
    with g.StateLock(gitdir):
        lines = g.read_lines(path)
        for old in lines:
            d = g.parse_launch(old)
            if d is not None and d["key"] == fields["key"]:
                return 0
        with open(path, "a", encoding="utf-8", errors="surrogateescape", newline="") as fh:
            if lines and not lines[-1].endswith("\n"):
                fh.write("\n")
            fh.write(g.build_launch(fields))
    return 0


def main(argv):
    if len(argv) == 6 and argv[0] == "record":
        try:
            return record(*argv[1:6])
        except Exception as exc:
            sys.stderr.write("record failed: %s\n" % exc)
            return 1
    sys.stderr.write("usage: agent_manager_open.py record <root> <git dir> <handle> <pid> <title>\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
