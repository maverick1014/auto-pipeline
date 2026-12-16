#!/usr/bin/env python3
"""agent_daemons.py - stop the idle build daemons a test run started (swap-relief, rules/resources.md S4).

  agent_daemons.py stop [<folder>]    stop the registered daemons of this repo that are idle; one line per stop:
                                      "stopped <name> pid <n> (idle, from <path>)". Nothing to stop: no output.

How a daemon is "ours": a real Gradle or Kotlin daemon has the user's daemon folder as its cwd, parent pid 1 and no repo
path, so folders cannot tell. Instead agent-test-run.sh takes a snapshot of the daemon-kind processes before and after a
run (begin / register_new); the ones born during the run are written to <git common dir>/agent_daemons.json with pid,
start time (ps lstart), kind and repo. Only a registered process whose pid AND start time still match, that is idle
(CPU under IDLE_CPU percent) and not under an IDE is stopped, the match checked again right before the kill. Nothing
outside the registry is ever stopped (the owner's own `tsc --watch`, IDE daemons, other repos); no git folder means no
registry and nothing stopped. jest, tsc and dart are tied to the run only through its process tree (the pid or an
ancestor in the run's process group); Gradle and Kotlin by the daemon log and parent, since Gradle daemons detach.
Test seams: `ps` is read from PATH, AGENT_DAEMON_KILL_SIGNAL (default TERM). Standard library only.
"""

import fcntl
import glob
import json
import os
import re
import signal
import subprocess
import sys

IDLE_CPU = 5.0
REGISTRY = "agent_daemons.json"
KINDS = (
    ("GradleDaemon", re.compile(r"org\.gradle\.launcher\.daemon\.bootstrap\.GradleDaemon|\bGradleDaemon\b")),
    ("KotlinCompileDaemon", re.compile(r"KotlinCompileDaemon")),
    ("dart analysis server", re.compile(r"analysis_server|dartdev.*language-server|dart.*language-server")),
    ("tsc --watch", re.compile(r"(^|[\s/])tsc(\.js)?\s.*(--watch|\s-w(\s|$))")),
    ("jest worker", re.compile(r"jest-worker/build/workers/processChild|jest_worker|jest-worker")),
)
IDE = re.compile(r"IntelliJ|IDEA|Android Studio|/idea\b|Visual Studio Code|Code Helper|\.vscode|/Cursor|Cursor Helper|"
                 r"Xcode|/Zed\b|WebStorm|PyCharm|CLion|GoLand|Rider|AppCode|Fleet", re.I)
ROW = re.compile(r"\s*(\d+)\s+(\d+)\s+(\d+)\s+([\d.,]+)\s+(\w{3}\s+\w{3}\s+\d+\s+[\d:]+\s+\d{4})\s+(.*\S)")


def sh(argv, timeout=20):
    try:
        return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              universal_newlines=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def processes():
    """{pid: (ppid, cpu, start, args, pgid)} from ps; start is ps lstart with blanks squeezed.
    Raises OSError when ps fails or lists nothing (callers fail closed)."""
    try:
        res = subprocess.run(["ps", "-Ao", "pid=,ppid=,pgid=,pcpu=,lstart=,args="], stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True, timeout=20)
    except (OSError, subprocess.SubprocessError) as exc:
        raise OSError("ps failed: %s" % exc)
    if res.returncode != 0 or not res.stdout.strip():
        raise OSError("ps failed or listed nothing")
    table = {}
    for line in res.stdout.splitlines():
        m = ROW.match(line)
        if m:
            try:
                cpu = float(m.group(4).replace(",", "."))
            except ValueError:
                cpu = 0.0
            table[int(m.group(1))] = (int(m.group(2)), cpu, " ".join(m.group(5).split()), m.group(6), int(m.group(3)))
    return table


def kind_of(args):
    if IDE.search(args):
        return None
    return next((n for n, rx in KINDS if rx.search(args)), None)


def snapshot(table=None):
    """{(pid, start): kind} of every daemon-kind process now."""
    table = processes() if table is None else table
    out = {}
    for pid, (_, _, start, args, _) in table.items():
        kind = kind_of(args)
        if kind:
            out[(pid, start)] = kind
    return out


def repo_files(folder):
    """(registry path, repo top folder) of the git repo of folder, or (None, None)."""
    top = sh(["git", "-C", folder, "rev-parse", "--show-toplevel"]).strip()
    gdir = sh(["git", "-C", folder, "rev-parse", "--path-format=absolute", "--git-common-dir"]).strip()
    if not top or not gdir or not os.path.isdir(gdir):
        return None, None
    return os.path.join(gdir, REGISTRY), top


def load(path):
    try:
        with open(path) as fh:
            data = json.load(fh)
        return [e for e in data if isinstance(e, dict) and "pid" in e and "start" in e] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def update(path, change):
    """Read the registry under a lock, let change(list) -> list, write it back (atomic)."""
    with open(path + ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        new = change(load(path))
        tmp = path + ".tmp%d" % os.getpid()
        with open(tmp, "w") as fh:
            json.dump(new, fh)
        os.replace(tmp, path)


def begin():
    """Before a run: the daemon-kind processes that already exist. None (register nothing) when ps fails."""
    try:
        return set(snapshot())
    except Exception:
        return None


def scopes(folder):
    """This repo's folders: the main checkout and every worktree, as given and resolved."""
    out = set()
    for root in [folder, sh(["git", "-C", folder, "rev-parse", "--show-toplevel"]).strip()]:
        if root:
            out.update((root.rstrip("/"), os.path.realpath(root).rstrip("/")))
    for line in sh(["git", "-C", folder, "worktree", "list", "--porcelain"]).splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree "):].strip()
            out.update((path.rstrip("/"), os.path.realpath(path).rstrip("/")))
    out.discard("")
    out.discard("/")
    return sorted(out)


def inside(path, roots):
    return bool(path) and any(path == r or path.startswith(r + "/") for r in roots)


def gradle_dirs(pid):
    """The currentDir= lines of the daemon log ~/.gradle/daemon/<ver>/daemon-<pid>.out.log (seam: AGENT_GRADLE_HOME)."""
    home = os.environ.get("AGENT_GRADLE_HOME") or os.environ.get("GRADLE_USER_HOME") or os.path.expanduser("~/.gradle")
    dirs = []
    for log in glob.glob(os.path.join(home, "daemon", "*", "daemon-%d.out.log" % pid)):
        try:
            with open(log, errors="replace") as fh:
                for line in fh.read(300000).splitlines():
                    m = re.search(r"currentDir=([^,}]+)", line)
                    if m:
                        dirs.append(m.group(1).strip())
        except OSError:
            pass
    return dirs


def in_run(pid, table, groups):
    """Is pid, or an ancestor of it, in one of the run's process groups (the run starts in a new session, so its
    group id is its session id)? A process outside the run's tree (the owner's, a sibling agent's) is not."""
    seen = set()
    cur = pid
    while cur and cur not in seen and cur in table:
        seen.add(cur)
        if table[cur][4] in groups:
            return True
        cur = table[cur][0]
    return False


def tied(pid, kind, table, roots, tied_gradle, groups=()):
    """Is this process of this repo's run? Gradle: the daemon log (it detaches); Kotlin: under a tied Gradle;
    jest/tsc/dart: only through the run's own process tree (groups), never by cwd alone."""
    if kind == "GradleDaemon":
        return any(inside(d, roots) or inside(os.path.realpath(d), roots) for d in gradle_dirs(pid))
    if kind == "KotlinCompileDaemon":
        row = table.get(pid)
        return bool(row) and (row[0] in tied_gradle or row[4] in tied_gradle)
    return in_run(pid, table, set(groups or ()))


def register_new(folder, before, groups=None):
    """After a run: write the daemon-kind processes born since begin() AND tied to this repo to its registry.
    groups: the process group ids (= session ids) of the run; none given, no jest/tsc/dart is registered."""
    if before is None:
        return []
    try:
        path, top = repo_files(folder)
        if not path:
            return []
        table = processes()
        roots = scopes(folder)
        born = [(k, kind) for k, kind in snapshot(table).items() if k not in before]
        mine = {e["pid"] for e in load(path) if e.get("kind") == "GradleDaemon"}
        tied_gradle = set(mine)
        for (pid, start), kind in born:
            if kind == "GradleDaemon" and tied(pid, kind, table, roots, tied_gradle, groups):
                tied_gradle.add(pid)
        rows = [{"pid": pid, "start": start, "kind": kind, "repo": top} for (pid, start), kind in born
                if (kind == "GradleDaemon" and pid in tied_gradle) or
                (kind != "GradleDaemon" and tied(pid, kind, table, roots, tied_gradle, groups))]
        if not rows:
            return []

        def add(cur):
            have = {(e["pid"], e["start"]) for e in cur}
            return cur + [r for r in rows if (r["pid"], r["start"]) not in have]
        update(path, add)
        return rows
    except Exception:
        return []


def under_ide(pid, table):
    seen = set()
    cur = table.get(pid, (0, 0, "", "", 0))[0]
    while cur and cur not in seen and cur in table:
        seen.add(cur)
        ppid, _, _, args, _ = table[cur]
        if IDE.search(args):
            return True
        cur = ppid
    return False


def stop_registered(folder, out=None):
    """Stop this repo's registered idle daemons; entries of dead or reused pids are dropped. Returns the lines."""
    lines = []
    path, top = repo_files(folder)
    if not path or not os.path.exists(path):
        return lines
    sig = getattr(signal, "SIG" + os.environ.get("AGENT_DAEMON_KILL_SIGNAL", "TERM"), signal.SIGTERM)
    try:
        table = processes()
    except OSError:
        return lines
    keep, gone = [], []
    for e in load(path):
        pid, start = e["pid"], e["start"]
        row = table.get(pid)
        if not row or row[2] != start or not kind_of(row[3]):
            gone.append(e)                  # dead, or the pid is another process now: never touched
            continue
        if row[1] > IDLE_CPU or under_ide(pid, table):
            keep.append(e)
            continue
        try:
            again = processes().get(pid)    # right before the kill: still the same process?
        except OSError:
            break
        if not again or again[2] != start:
            gone.append(e)
            continue
        try:
            os.kill(pid, sig)
        except OSError:
            gone.append(e)
            continue
        line = "stopped %s pid %d (idle, from %s)" % (e.get("kind", kind_of(row[3])), pid, e.get("repo", top))
        lines.append(line)
        gone.append(e)
        if out:
            out(line)
    if gone:
        dropped = {(e["pid"], e["start"]) for e in gone}
        update(path, lambda cur: [e for e in cur if (e["pid"], e["start"]) not in dropped])
    return lines


def main(argv):
    if argv and argv[0] == "stop" and len(argv) <= 2:
        folder = argv[1] if len(argv) == 2 else os.getcwd()
        try:
            import agent_nightly                 # the same guard as after a run: not while a job of this repo is live
            agent_nightly.stop_daemons(folder)
        except ImportError:
            stop_registered(folder, out=print)
        return 0
    sys.stderr.write("usage: agent_daemons.py stop [<folder>]\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
