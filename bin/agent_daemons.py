#!/usr/bin/env python3
"""agent_daemons.py - stop the idle build daemons a run left behind (swap-relief, rules/resources.md S4).

  agent_daemons.py stop [<folder>]    stop idle Gradle / Kotlin compile daemons, dart analysis servers, `tsc --watch`
                                      and jest workers whose working folder (or command line) lies in this repo or
                                      one of its worktrees; one line per stop:
                                      "stopped <name> pid <n> (idle, from <path>)". Nothing to stop: no output.

Only a process of this repo's folders (git worktree list of <folder>, default the current folder) is touched.
Never a process of another folder, never one under an IDE (IntelliJ, Android Studio, VS Code, Cursor, Xcode,
Zed: the parent chain is checked), never one that is busy (CPU over IDLE_CPU percent).
Test seams: `ps` and `lsof` are read from PATH, AGENT_DAEMON_KILL_SIGNAL (default TERM).
Standard library only.
"""

import os
import re
import signal
import subprocess
import sys

IDLE_CPU = 5.0
# (name, pattern on the command line). The first match names the process.
KINDS = (
    ("GradleDaemon", re.compile(r"org\.gradle\.launcher\.daemon\.bootstrap\.GradleDaemon|\bGradleDaemon\b")),
    ("KotlinCompileDaemon", re.compile(r"KotlinCompileDaemon")),
    ("dart analysis server", re.compile(r"analysis_server|dartdev.*language-server|dart.*language-server")),
    ("tsc --watch", re.compile(r"(^|[\s/])tsc(\.js)?\s.*(--watch|\s-w(\s|$))")),
    ("jest worker", re.compile(r"jest-worker/build/workers/processChild|jest_worker|jest-worker")),
)
IDE = re.compile(r"IntelliJ|IDEA|Android Studio|/idea\b|Visual Studio Code|Code Helper|\.vscode|/Cursor|Cursor Helper|"
                 r"Xcode|/Zed\b|WebStorm|PyCharm|CLion|GoLand|Rider|AppCode|Fleet", re.I)


def sh(argv, timeout=20):
    try:
        return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              universal_newlines=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def real(path):
    try:
        return os.path.realpath(path)
    except OSError:
        return path


def scopes(folder):
    """This repo's folders: the folder itself and every worktree of its repo, as given and resolved."""
    out = set()
    top = sh(["git", "-C", folder, "rev-parse", "--show-toplevel"]).strip()
    for root in [folder, top]:
        if root:
            out.add(root.rstrip("/") or "/")
            out.add(real(root).rstrip("/") or "/")
    for line in sh(["git", "-C", folder, "worktree", "list", "--porcelain"]).splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree "):].strip()
            out.add(path.rstrip("/"))
            out.add(real(path).rstrip("/"))
    out.discard("")
    out.discard("/")
    return sorted(out)


def processes():
    """{pid: (ppid, cpu, args)} from ps."""
    table = {}
    for line in sh(["ps", "-Ao", "pid=,ppid=,pcpu=,args="]).splitlines():
        m = re.match(r"\s*(\d+)\s+(\d+)\s+([\d.,]+)\s+(.*\S)", line)
        if m:
            try:
                cpu = float(m.group(3).replace(",", "."))
            except ValueError:
                cpu = 0.0
            table[int(m.group(1))] = (int(m.group(2)), cpu, m.group(4))
    return table


def cwd_of(pid):
    for line in sh(["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"]).splitlines():
        if line.startswith("n"):
            return line[1:]
    return ""


def under_ide(pid, table):
    seen = set()
    cur = table.get(pid, (0, 0, ""))[0]
    while cur and cur not in seen and cur in table:
        seen.add(cur)
        ppid, _, args = table[cur]
        if IDE.search(args):
            return True
        cur = ppid
    return False


def inside(path, roots):
    return any(path == r or path.startswith(r + "/") for r in roots)


def in_scope(pid, args, roots):
    """(True, where) when the process cwd or command line lies in one of the roots."""
    cwd = cwd_of(pid)
    if cwd and (inside(cwd, roots) or inside(real(cwd), roots)):
        return True, cwd
    for r in roots:
        if r + "/" in args or args.endswith(r):
            return True, r
    return False, ""


def stop_idle(folder, out=None):
    """Stop this repo's idle build daemons; return the printed lines."""
    lines = []
    me = os.getpid()
    roots = scopes(folder)
    if not roots:
        return lines
    table = processes()
    sig = getattr(signal, "SIG" + os.environ.get("AGENT_DAEMON_KILL_SIGNAL", "TERM"), signal.SIGTERM)
    for pid in sorted(table):
        ppid, cpu, args = table[pid]
        if pid == me:
            continue
        name = next((n for n, rx in KINDS if rx.search(args)), None)
        if not name or IDE.search(args) or cpu > IDLE_CPU or under_ide(pid, table):
            continue
        ok, where = in_scope(pid, args, roots)
        if not ok:
            continue
        try:
            os.kill(pid, sig)
        except OSError:
            continue
        line = "stopped %s pid %d (idle, from %s)" % (name, pid, where)
        lines.append(line)
        if out:
            out(line)
    return lines


def main(argv):
    if argv and argv[0] == "stop" and len(argv) <= 2:
        stop_idle(argv[1] if len(argv) == 2 else os.getcwd(), out=print)
        return 0
    sys.stderr.write("usage: agent_daemons.py stop [<folder>]\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
