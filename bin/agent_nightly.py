#!/usr/bin/env python3
"""agent_nightly.py: the nightly run, selection misses, the memory gate and the monitored test run
(requirements/check-blocks.md sections 15, 17, 24, 25). Called by agent-nightly.sh, agent-test-run.sh, agent-room.sh.

Files in the git common dir: agent_nightly.json, agent_selection_misses.txt, agent_test_weights.json (measured
weights, per machine), agent_nightly_wt (the nightly's scratch worktree). The reservation list is one file per
machine ($AGENT_RESERVE_FILE). Test hooks: AGENT_FAKE_NOW ("YYYY-MM-DD HH:MM"), AGENT_FAKE_RAM, AGENT_FAKE_RAM_FILE,
AGENT_FAKE_RAM_TOTAL_MB, AGENT_FAKE_CPU, AGENT_FAKE_CORES, AGENT_FAKE_HOST, AGENT_TEST_RUN_WAIT_S.
"""

import base64
import datetime
import fnmatch
import fcntl
import hashlib
import json
import math
import os
import re
import resource
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import agent_conf  # noqa: E402
import agent_remote as remote  # noqa: E402

FMT = "%Y-%m-%d %H:%M"
STATUS = "agent_nightly.json"
MISSES = "agent_selection_misses.txt"
WEIGHTS = "agent_test_weights.json"
SCRATCH = "agent_nightly_wt"


def scratch_path(gitdir, name):
    """A scratch tree lives in the temp folder, never under .git (jest ignores every path with "/.git/"):
    <temp>/<name>_<short hash of the git common dir>, one per repo."""
    key = hashlib.sha1(os.path.realpath(gitdir).encode("utf-8", "replace")).hexdigest()[:8]
    return os.path.join(tempfile.gettempdir(), "%s_%s" % (name, key))


def drop_old_scratch(root, gitdir):
    """The scratch trees of an earlier version (<git common dir>/agent_nightly_wt*) are removed, once."""
    try:
        names = [n for n in os.listdir(gitdir) if n == SCRATCH or n.startswith(SCRATCH + "_failures_")]
    except OSError:
        return
    for name in names:
        drop_scratch(root, os.path.join(gitdir, name))


# ------------------------------------------------------------------ small helpers

def now():
    try:
        return datetime.datetime.strptime(os.environ.get("AGENT_FAKE_NOW", "").strip(), FMT)
    except ValueError:
        return datetime.datetime.now()


def parse(text):
    try:
        return datetime.datetime.strptime(str(text).strip(), FMT)
    except (ValueError, TypeError):
        return None


def git(cwd, *args, timeout=60):
    try:
        res = subprocess.run(["git", "-C", cwd] + list(args), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             universal_newlines=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return ""
    return res.stdout.strip() if res.returncode == 0 else ""


def main_root(cwd):
    for line in git(cwd, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            return line[len("worktree "):]
    return git(cwd, "rev-parse", "--show-toplevel") or cwd


def common_dir(cwd):
    return git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir") or os.path.join(cwd, ".git")


def number(key, default):
    try:
        return int(float(agent_conf.get(key)))
    except Exception:
        return default


def pid_alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def ram_used():
    """Percent of RAM in use, -1 when unknown. AGENT_FAKE_RAM_FILE (tests only) is re-read on every sample."""
    fake = os.environ.get("AGENT_FAKE_RAM", "")
    path = os.environ.get("AGENT_FAKE_RAM_FILE", "")
    if path:
        try:
            with open(path) as fh:
                fake = fh.read().strip() or fake
        except OSError:
            pass
    if fake:
        try:
            return int(float(fake))
        except ValueError:
            return -1
    try:
        if sys.platform == "darwin":
            out = subprocess.run(["memory_pressure"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 universal_newlines=True, timeout=20).stdout
            m = re.search(r"free percentage:\s*(\d+)", out)
            return 100 - int(m.group(1)) if m else -1
        total = avail = 0
        with open("/proc/meminfo") as fh:
            for line in fh:
                if line.startswith("MemTotal"):
                    total = int(line.split()[1])
                elif line.startswith("MemAvailable"):
                    avail = int(line.split()[1])
        return (total - avail) * 100 // total if total else -1
    except Exception:
        return -1


def atomic_write(path, text):
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


# ------------------------------------------------------------------ memory gate and reservation list (C23, C24, C27)


def reserve_path():
    return os.environ.get("AGENT_RESERVE_FILE") or os.path.join(os.path.expanduser("~"), ".claude",
                                                                "auto-pipeline-reservations.json")


class locked:
    """Exclusive lock on a file next to the reservation list, for every read-modify-write.
    blocking=False (a signal handler, C10): a few non-blocking tries; .ok is False when the lock was not got."""

    def __init__(self, blocking=True):
        self.blocking, self.ok, self.fh = blocking, True, None

    def __enter__(self):
        path = reserve_path() + ".lock"
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            self.fh = open(path, "a")
            if self.blocking:
                fcntl.flock(self.fh, fcntl.LOCK_EX)
            else:
                for _ in range(20):
                    try:
                        fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except OSError:
                        time.sleep(0.05)
                else:
                    self.ok = False
                    self.fh.close()
                    self.fh = None
        except (OSError, ImportError):
            self.fh = None
        return self

    def __exit__(self, *exc):
        if self.fh:
            try:
                fcntl.flock(self.fh, fcntl.LOCK_UN)
                self.fh.close()
            except OSError:
                pass
        return False


PANE_FLOOR_MB = 550            # the stored pane weight is never below what a pane needs while unmeasured (H7)
UNVERIFIED_HOLD_S = 6 * 3600   # an entry whose start time is unknown or empty expires after 6 hours (C27)
PANE_HOLD_S = 15 * 60       # a pane reserved at launch is dropped after 15 minutes when it never measured itself (C7)


PANE_TTY_SEEN_S = 3 * 60       # a terminal pane whose tty runs a live session is dropped after 3 minutes (room-pane-measured)


def handle_tty(handle):
    """The tty name of a terminal-runtime handle `terminal:<window id>:<tty>` ("ttys012", /dev/ stripped), else ""."""
    parts = str(handle or "").split(":", 2)
    if len(parts) < 3 or parts[0] != "terminal":
        return ""
    tty = parts[2].strip()
    return tty[5:] if tty.startswith("/dev/") else tty


def tty_pids(tty):
    """The pids that run on that tty ([] when none or ps cannot say)."""
    if not re.match(r"^[A-Za-z0-9]+$", tty or ""):
        return []
    try:
        out = subprocess.run(["ps", "-t", tty, "-o", "pid="], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             universal_newlines=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [int(x) for x in out.split() if x.isdigit()]


def pid_tty(pid):
    """The tty name of a process ("ttys012"), "" when none."""
    try:
        out = subprocess.run(["ps", "-o", "tty=", "-p", str(int(pid))], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, universal_newlines=True, timeout=10).stdout.strip()
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""
    return "" if out in ("", "?", "??", "-") else out


def proc_start(pid):
    """The process start time (`ps -o lstart=`), "" when the pid is gone."""
    try:
        env = dict(os.environ, LC_ALL="C", LANG="C", TZ="UTC")
        return subprocess.run(["ps", "-o", "lstart=", "-p", str(int(pid))], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, universal_newlines=True, timeout=10,
                              env=env).stdout.strip()
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


def move_aside(path):
    """A reservation file that is not valid JSON is moved aside, never overwritten silently (C10)."""
    target = "%s.corrupt-%s" % (path, time.strftime("%Y%m%d-%H%M%S"))
    n = 1
    while os.path.exists(target):
        n += 1
        target = "%s.corrupt-%s-%d" % (path, time.strftime("%Y%m%d-%H%M%S"), n)
    try:
        os.replace(path, target)
    except OSError:
        return
    sys.stderr.write("RESERVATIONS: %s could not be read; moved to %s\n" % (path, target))
    sys.stderr.flush()


def still_live(j):
    """A reservation is live while its pid runs with the start time stored with it (a reused pid is not it);
    a handle entry (a pane reserved at launch, no pid yet) lives 15 minutes."""
    if not j.get("pid") and (j.get("handle") or j.get("key")):
        age = time.time() - float(j.get("started", 0) or 0)
        if age >= PANE_HOLD_S:
            return False
        tty = handle_tty(j.get("handle"))
        # a terminal-runtime pane never sets ORCA_TERMINAL_HANDLE: a live session on its tty is the measured pane
        return not (tty and age >= PANE_TTY_SEEN_S and tty_pids(tty))
    if not pid_alive(j.get("pid")):
        return False
    stored = j.get("start")
    if not stored:                                       # it cannot be verified: expires after 6 hours (C27)
        if not j.get("started"):
            return True                                  # no time to count from: kept
        return time.time() - float(j["started"]) < UNVERIFIED_HOLD_S
    now_start = proc_start(j["pid"])
    return not now_start or now_start == stored          # unknown ("") is never pruned


def load_jobs():
    """Live entries only (a dead pid, a reused pid or an old handle is dropped); the caller holds the lock when it
    writes back."""
    path = reserve_path()
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        jobs = data.get("jobs", []) if isinstance(data, dict) else []
    except ValueError:
        move_aside(path)
        return [], False
    except OSError:
        return [], False
    live = [j for j in jobs if isinstance(j, dict) and still_live(j)]
    return live, len(live) != len(jobs)


def save_jobs(jobs):
    path = reserve_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    atomic_write(path, json.dumps({"jobs": jobs}, indent=1) + "\n")


def live_jobs():
    """Every live reservation; dead pids are dropped from the file on every read."""
    with locked():
        jobs, changed = load_jobs()
        if changed:
            try:
                save_jobs(jobs)
            except OSError:
                pass
    return jobs


def total_mb():
    fake = os.environ.get("AGENT_FAKE_RAM_TOTAL_MB", "")
    if fake:
        try:
            return int(float(fake))
        except ValueError:
            return 0
    try:
        if sys.platform == "darwin":
            try:
                # hw.memsize without a process start: the page count times the page size
                size = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
                if size > 0:
                    return size // 1048576
            except (ValueError, OSError, AttributeError):
                pass
            out = subprocess.run(["sysctl", "-n", "hw.memsize"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 universal_newlines=True, timeout=10).stdout
            return int(out.strip()) // 1048576
        with open("/proc/meminfo") as fh:
            for line in fh:
                if line.startswith("MemTotal"):
                    return int(line.split()[1]) // 1024
    except Exception:
        pass
    return 0


def limit_pct():
    return number("max_usage_percent", 80)


def machine():
    """(total MB, used MB, limit MB); used is -1 when RAM cannot be read."""
    total, pct = total_mb(), ram_used()
    if total <= 0 or pct < 0:
        return total, -1, 0
    return total, total * pct // 100, total * limit_pct() // 100


def repo_name():
    """The repo's identity in a reservation: the main root path (the parent of the git common dir), so a run
    started in a task worktree is this repo's and another repo with the same folder name is not (C15)."""
    cwd = os.getcwd()
    gitdir = git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    root = os.path.dirname(gitdir.rstrip("/")) if gitdir else (git(cwd, "rev-parse", "--show-toplevel") or cwd)
    return os.path.realpath(root)


def same_repo(stored):
    try:
        return os.path.realpath(str(stored)) == repo_name()
    except (OSError, ValueError):
        return False


def entry(pid, mb, what, kind, measured, by="runner"):
    """One reservation. by: "runner" (agent-test-run.sh, the nightly: relief may stop it) or "hand" (never stopped);
    start: the process start time, so a reused pid is never taken for it (C1)."""
    return {"pid": int(pid), "mb": int(mb), "what": what, "repo": repo_name(), "since": now().strftime(FMT),
            "started": time.time(), "kind": kind, "measured": bool(measured), "by": by,
            "start": proc_start(pid)}


def trees_mb(jobs):
    """The memory (MB) the reserved jobs' process trees hold now: counted by their reservation instead (C6)."""
    kb = 0
    for j in jobs:
        if j.get("pid"):
            kb += tree_kb(j["pid"])
    return kb // 1024


def machine_limits(strict=False):
    """machine-health rule 2: "CPU idle 2% (< 20%)" and/or "swap 95% used (> 90%)", or "" (within, or not readable).
    strict (a new pane or agent, the nightly or full run; swap-relief): also swap over 70% and memory pressure."""
    try:
        import agent_health
        return agent_health.room_limits_line() if strict else agent_health.limits_line()
    except Exception:
        return ""


def max_sessions():
    """The Max agents at once setting; 0 or unset = by RAM: 4 when the machine has 8 GB or less, else 8."""
    got = number("max_sessions", 0)
    if got > 0:
        return got
    total = total_mb()
    return 4 if 0 < total <= 8192 + 256 else 8


def claude_processes():
    """Live `claude` CLI processes on this machine. Seam AGENT_FAKE_SESSIONS; a fake RAM reads 0 (unknown)."""
    fake = os.environ.get("AGENT_FAKE_SESSIONS", "")
    if fake:
        try:
            return int(float(fake))
        except ValueError:
            return 0
    if os.environ.get("AGENT_FAKE_RAM") or os.environ.get("AGENT_FAKE_RAM_FILE"):
        return 0
    try:
        out = subprocess.run(["ps", "-Ao", "comm="], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, universal_newlines=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return 0
    return sum(1 for line in out.splitlines() if os.path.basename(line.strip()) == "claude")


def session_line(others):
    """"ROOM: no: <n> Claude sessions running (cap <m>)" or "". n = the larger of the live claude processes and the
    pane reservations of the room list (a pane being created has no process yet)."""
    panes = sum(1 for j in others if j.get("kind") == "pane")
    n, cap = max(claude_processes(), panes), max_sessions()
    return "ROOM: no: %d Claude sessions running (cap %d)" % (n, cap) if n >= cap else ""


def room(need, reserve_as=None, session=False, strict=None):
    """(ok, line). need is MB (0 for unknown). session (or a pane reservation): also the Claude session cap. With reserve_as = an entry, it is stored in the same locked step,
    so two agents never count the same free memory. Fails closed when RAM or the total cannot be read."""
    with locked():
        jobs, _ = load_jobs()
        me = reserve_as.get("pid") if reserve_as else None
        handle = reserve_as.get("handle") if reserve_as else None
        key = reserve_as.get("key") if reserve_as else None
        if key and any(j.get("key") == key for j in jobs):      # H8: a pending key that exists is refused
            return False, "reserve-pane: the key %s already exists; nothing replaced" % key
        others = [j for j in jobs if not ((me is not None and j.get("pid") == me)
                                          or (handle and j.get("handle") == handle)
                                          or (key and j.get("key") == key))]
        total, used, limit = machine()
        if used < 0:
            return False, "ROOM: no: RAM unknown"
        reserved = sum(int(j.get("mb", 0) or 0) for j in others)
        used = max(0, used - trees_mb(others))
        if used + reserved + need > limit:
            return False, "ROOM: no: %d MB in use + %d MB reserved + %d MB > %d MB" % (used, reserved, need, limit)
        pane = bool(reserve_as and reserve_as.get("kind") == "pane")
        busy = machine_limits(bool(strict) or session or pane)
        if busy:
            return False, "ROOM: no: " + busy
        if session or pane:
            line = session_line(others)
            if line:
                return False, line
        if reserve_as:
            try:
                save_jobs(others + [reserve_as])
            except OSError:
                pass
    return True, "ROOM: ok"


def wait_room(need, reserve_as=None, announce=None, strict=False):
    """(ok, line): wait for room, capped by AGENT_TEST_RUN_WAIT_S."""
    try:
        cap = float(os.environ.get("AGENT_TEST_RUN_WAIT_S", "3600"))
    except ValueError:
        cap = 3600.0
    end = time.time() + cap
    said = False
    while True:
        ok, line = room(need, reserve_as, strict=strict)
        if ok:
            return True, line
        if time.time() >= end:
            return False, line
        if not said and announce:
            announce("waiting: " + line)
            said = True
        time.sleep(max(0.1, min(1.0, end - time.time())))


IDLE_CAP_S = 1800               # the full run waits at most 30 minutes for the other test runs on its machine


def idle_cap():
    """Seconds the full run waits for the machine to be idle (AGENT_NIGHTLY_IDLE_WAIT_S overrides, 0 = never wait)."""
    try:
        return max(0.0, float(os.environ.get("AGENT_NIGHTLY_IDLE_WAIT_S", IDLE_CAP_S)))
    except ValueError:
        return float(IDLE_CAP_S)


def live_test_runs(me=None):
    """The live reservations of other test or build runs on this machine (a pane or a session is not one)."""
    return [j for j in live_jobs() if j.get("kind", "test") in ("test", "build") and j.get("pid") != me]


def waiting_line(jobs, cap):
    names = ", ".join(sorted(set(str(j.get("what") or "a test run") for j in jobs)))[:100]
    return ("NIGHTLY: waiting: %d test run(s) live on this machine (%s); the full run starts when none is live, "
            "at most %d min" % (len(jobs), names, int(round(cap / 60.0))))


def wait_idle(me=None, say=print):
    """Before a full run starts here: wait while another agent-test-run job is live on this machine (the reservation
    list), one waiting line, capped by idle_cap(); at the cap it starts with one note. Memory sizing stays with the gate."""
    cap = idle_cap()
    try:
        poll = max(0.05, float(os.environ.get("AGENT_NIGHTLY_IDLE_POLL_S", "5")))
    except ValueError:
        poll = 5.0
    jobs = live_test_runs(me)
    if not jobs:
        return
    say(waiting_line(jobs, cap))
    sys.stdout.flush()
    end = time.time() + cap
    while jobs:
        if time.time() >= end:
            say("NIGHTLY: started after the wait cap (%d min) with %d test run(s) still live" % (int(round(cap / 60.0)), len(jobs)))
            sys.stdout.flush()
            return
        time.sleep(min(poll, max(0.05, end - time.time())))
        jobs = live_test_runs(me)


def idle_shell(cap_s):
    """The shell lines of a run on the connected machine that wait for its other test runs (needs G = that machine's
    agent-test-run.sh, T = the token): agent-room.sh next to it lists the live ones. Markers: WAIT (once, when it starts
    to wait) and WAITED (when it stops: "idle" or "capped")."""
    return ('RM="$(dirname "$G")/agent-room.sh"; if [ -n "$G" ] && [ -x "$RM" ] && "$RM" list 2>/dev/null | grep -qE "[|] (test|build)[ (|]"; then '
            'printf "@@NIGHTLY-WAIT %%s\\n" "$T"; I=0; WHY=idle; '
            'while "$RM" list 2>/dev/null | grep -qE "[|] (test|build)[ (|]"; do '
            'if [ "$I" -ge %d ]; then WHY=capped; break; fi; sleep 5; I=$((I+5)); done; '
            'printf "@@NIGHTLY-WAITED %%s %%s %%s\\n" "$T" "$WHY" "$I"; fi' % int(cap_s))


def update_reservation(pid, **fields):
    with locked():
        jobs, _ = load_jobs()
        for j in jobs:
            if j.get("pid") == pid:
                j.update(fields)
        try:
            save_jobs(jobs)
        except OSError:
            pass


def drop_reservation(pid, blocking=True):
    """Drop a reservation. A signal handler passes blocking=False: no second blocking lock there (C10); when the
    lock is busy the stale entry is pruned later (its pid is gone)."""
    with locked(blocking) as lk:
        if not lk.ok:
            return
        jobs, _ = load_jobs()
        try:
            save_jobs([j for j in jobs if j.get("pid") != pid])
        except OSError:
            pass


def pick_of(jobs):
    """The job the monitor stops first: the newest unmeasured live test or build run, else the newest."""
    cands = [j for j in jobs if j.get("kind", "test") in ("test", "build") and j.get("by") == "runner"]
    if not cands:
        return None
    unmeasured = [j for j in cands if not j.get("measured", True)]
    return max(unmeasured or cands, key=lambda j: j.get("started", 0))


def host():
    return os.environ.get("AGENT_FAKE_HOST") or socket.gethostname().split(".")[0]


def pane_need(gitdir):
    got = parse_weight(read_weights(gitdir).get("pane", ""))
    return got[1] if got else 550


def room_main(argv, cwd):
    cmd = argv[0] if argv else ""
    if cmd in ("health", "sweep"):
        import agent_health
        return agent_health.main(argv)
    if cmd == "check" and len(argv) in (2, 3) and (len(argv) == 2 or argv[2] == "--session"):
        if argv[1] == "unknown":
            need = 0
        else:
            try:
                need = int(float(argv[1]))
            except ValueError:
                sys.stderr.write("agent-room.sh check <mb>|unknown\n")
                return 2
        ok, line = room(need, session=len(argv) == 3)
        print(line)
        return 0 if ok else 1
    if cmd == "reserve" and len(argv) >= 4:
        kind, measured, rest = "test", True, argv[1:]
        pos = []
        i = 0
        while i < len(rest):
            if rest[i] == "--kind" and i + 1 < len(rest):
                kind = rest[i + 1]
                i += 2
            elif rest[i] == "--unmeasured":
                measured = False
                i += 1
            else:
                pos.append(rest[i])
                i += 1
        if len(pos) < 3 or kind not in ("test", "build", "pane"):
            sys.stderr.write('agent-room.sh reserve <pid> <mb> "<what>" [--kind test|build|pane] [--unmeasured]\n')
            return 2
        try:
            new = entry(pos[0], pos[1], pos[2], kind, measured, by="hand")
        except ValueError:
            sys.stderr.write("agent-room.sh reserve: pid and mb are numbers\n")
            return 2
        with locked():
            jobs, _ = load_jobs()
            save_jobs([j for j in jobs if j.get("pid") != new["pid"]] + [new])
        return 0
    if cmd == "reserve-pane" and len(argv) == 4 and argv[1] == "--name":
        # the pending reservation takes the new handle (no check, C24)
        key, handle = argv[2], argv[3]
        with locked():
            jobs, _ = load_jobs()
            found = [j for j in jobs if j.get("key") == key]
            rest = [j for j in jobs if j.get("key") != key and j.get("handle") != handle]
            if found:
                new = dict(found[0])
                new.pop("key", None)
            else:
                new = {"mb": pane_need(common_dir(cwd)), "repo": repo_name(), "since": now().strftime(FMT),
                       "kind": "pane", "measured": False, "by": "launch"}
            new.update({"handle": handle, "what": "pane " + handle, "started": time.time()})
            save_jobs(rest + [new])
        return 0
    if cmd == "reserve-pane" and len(argv) in (3, 4):
        pending = len(argv) == 4 and argv[1] == "--pending"
        if len(argv) == 4 and not pending:
            sys.stderr.write("agent-room.sh reserve-pane <handle> <mb> | --pending <key> <mb> | --name <key> <handle>\n")
            return 2
        ident, size = (argv[2], argv[3]) if pending else (argv[1], argv[2])
        try:
            mb = int(float(size))
        except ValueError:
            sys.stderr.write("agent-room.sh reserve-pane <handle> <mb>\n")
            return 2
        new = {"mb": mb, "what": "pane being created" if pending else "pane " + ident, "repo": repo_name(),
               "since": now().strftime(FMT), "started": time.time(), "kind": "pane", "measured": False,
               "by": "launch", ("key" if pending else "handle"): ident}
        ok, line = room(mb, new)               # the check and the reservation in one locked step
        if not ok:
            print(line)
            return 1
        return 0
    if cmd == "release-pane" and len(argv) == 2:
        with locked():
            jobs, _ = load_jobs()
            save_jobs([j for j in jobs if argv[1] not in (j.get("key"), j.get("handle"))])
        return 0
    if cmd == "release" and len(argv) == 2:
        try:
            drop_reservation(int(argv[1]))
        except ValueError:
            return 2
        return 0
    if cmd == "list":
        for j in sorted(live_jobs(), key=lambda j: j.get("started", 0)):
            print("%s | %s MB | %s%s | %s | %s | %s" % (j.get("pid") or j.get("handle") or j.get("key"), j.get("mb"), j.get("kind", "test"),
                                                       "" if j.get("measured", True) else " (unmeasured)",
                                                       j.get("what", ""), os.path.basename(str(j.get("repo", ""))), j.get("since", "")))
        return 0
    if cmd == "numbers":
        total, used, limit = machine()
        if used < 0:
            print("ROOM: no: RAM unknown")
            return 1
        jobs = live_jobs()
        reserved = sum(int(j.get("mb", 0) or 0) for j in jobs)
        print("%d %d %d %d" % (max(0, used - trees_mb(jobs)), reserved, limit, pane_need(common_dir(cwd))))
        return 0
    if cmd == "relief":
        return relief()
    if cmd == "measure-pane" and len(argv) == 2:
        return measure_pane(argv[1], cwd)
    sys.stderr.write("usage: agent-room.sh check <mb>|unknown | reserve <pid> <mb> \"<what>\" [--kind test|build|pane] "
                     "[--unmeasured] | reserve-pane <handle> <mb> | reserve-pane --pending <key> <mb> | "
                     "reserve-pane --name <key> <handle> | release-pane <key> | release <pid> | list | relief | measure-pane <pid>\n")
    return 2


def relief():
    """Over the limit: stop live test and build jobs, newest unmeasured first, until the freed MB brings it under.
    Never a pane or another kind."""
    total, used, limit = machine()
    if used < 0 or used <= limit:
        print("ROOM: ok" if used >= 0 else "ROOM: no: RAM unknown")
        return 0
    over = used - limit
    cands = [j for j in live_jobs() if j.get("kind", "test") in ("test", "build") and j.get("by") == "runner"
             and j.get("repo") and same_repo(j.get("repo")) and j.get("pid") and j.get("start")
             and proc_start(j["pid"]) == j["start"]]
    cands.sort(key=lambda j: (bool(j.get("measured", True)), -j.get("started", 0)))
    stopped, freed = [], 0
    for j in cands:
        if freed >= over:
            break
        try:
            os.kill(int(j["pid"]), signal.SIGTERM)
        except OSError:
            continue
        stopped.append(str(j["pid"]))
        freed += int(j.get("mb", 0) or 0)
        drop_reservation(j["pid"])
    print("OVER LIMIT %s: %d MB over; stopped %d test runs (%s); working agents left alone"
          % (host(), over, len(stopped), ", ".join(stopped)))
    return 0


def tree_kb(root_pid):
    """Summed RSS (KB) of a process and everything below it."""
    try:
        out = subprocess.run(["ps", "-axo", "pid=,ppid=,rss="], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             universal_newlines=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return 0
    rows, kids = {}, {}
    for line in out.splitlines():
        p = line.split()
        if len(p) == 3 and all(x.isdigit() for x in p):
            rows[int(p[0])] = int(p[2])
            kids.setdefault(int(p[1]), []).append(int(p[0]))
    total, todo, seen = 0, [int(root_pid)], set()
    while todo:
        pid = todo.pop()
        if pid in seen:
            continue
        seen.add(pid)
        total += rows.get(pid, 0)
        todo.extend(kids.get(pid, []))
    return total


def measure_pane(pid, cwd):
    try:
        kb = tree_kb(int(pid))
    except ValueError:
        return 2
    if kb <= 0:
        sys.stderr.write("agent-room.sh measure-pane: no such process %s\n" % pid)
        return 1
    mb = int(math.ceil(kb / 1024.0))
    gitdir = common_dir(cwd)
    with locked():
        data = read_weights(gitdir)
        recent = [int(x) for x in (data.get("pane_recent") or []) if isinstance(x, (int, float))][-4:] + [mb]
        data["pane_recent"] = recent
        data["pane"] = "0 s %d MB" % max(max(recent), PANE_FLOOR_MB)      # the highest of the last 5 measurements, not of all time
        try:
            atomic_write(weights_path(gitdir), json.dumps(data, sort_keys=True) + "\n")
        except OSError:
            pass
        handle = os.environ.get("ORCA_TERMINAL_HANDLE", "")
        tty = pid_tty(pid)
        if handle or tty:
            jobs, _ = load_jobs()
            try:
                save_jobs([j for j in jobs if not (handle and j.get("handle") == handle)
                           and not (tty and not j.get("pid") and handle_tty(j.get("handle")) == tty)])
            except OSError:
                pass
    return 0


# ------------------------------------------------------------------ test run (C25, C28)

WEIGHT = re.compile(r"^\s*(\d+)\s*s\s+(\d+)\s*MB\s*$")


def parse_weight(text):
    m = WEIGHT.match(str(text))
    return (int(m.group(1)), int(m.group(2))) if m else None


def weights_path(gitdir):
    return os.path.join(gitdir, WEIGHTS)


def read_weights(gitdir):
    try:
        with open(weights_path(gitdir), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def weight_of(gitdir, conf, key):
    """(weight, measured): the per-machine json wins (measured); weight.<key>= in agent_repo.conf is only a seed
    and is never written."""
    got = parse_weight(read_weights(gitdir).get(key, ""))
    if got:
        return got, True
    try:
        with open(conf, encoding="utf-8") as fh:
            for line in fh.read().splitlines():
                if line.startswith("weight.%s=" % key):
                    seed = parse_weight(line.split("=", 1)[1])
                    if seed:
                        return seed, False
    except OSError:
        pass
    return None, False


def write_weight(gitdir, key, secs, mb, good=True, stopped=False):
    """Store a run's weight. good = the run exited 0: its own values replace the old ones. Any other end never lowers
    the stored time or MB: max(old, new). With no old value: nothing, except a memory stop (stopped), whose time and
    peak are stored because the peak is needed."""
    data = read_weights(gitdir)
    if not good:
        old = parse_weight(data.get(key, ""))
        if old is None:
            if not stopped:
                return
        else:
            secs, mb = max(secs, old[0]), max(mb, old[1])
    data[key] = "%d s %d MB" % (secs, mb)
    atomic_write(weights_path(gitdir), json.dumps(data, sort_keys=True) + "\n")


def child_mb():
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return int(math.ceil(peak / (1048576.0 if sys.platform == "darwin" else 1024.0)))


def group_kb(pgid):
    """Summed RSS (KB) of every process in the process group."""
    try:
        out = subprocess.run(["ps", "-axo", "pgid=,rss="], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             universal_newlines=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return 0
    total = 0
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] == str(pgid) and parts[1].isdigit():
            total += int(parts[1])
    return total


def kill_group(proc):
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except OSError:
            pass
        try:
            proc.wait(timeout=2)
            break
        except subprocess.TimeoutExpired:
            pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


ACTIVE = []
RUN_GROUPS = set()      # process groups (= sessions) of the runs started here, for the daemon registry
STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


def run_monitored(cmd, reserved_mb, **popen):
    """(exit code, peak MB of the whole process tree, stop) with stop None or (used MB, limit MB).
    Every 0.5 s: the tree's memory and the machine's; over the limit and this runner is the pick: stop the group.
    popen: shell, cwd, stdout ... for the nightly's suite."""
    proc = subprocess.Popen(cmd, start_new_session=True, **popen)
    ACTIVE[:] = [proc]
    RUN_GROUPS.add(proc.pid)
    me, peak, stop = os.getpid(), 0, None
    while True:
        peak = max(peak, group_kb(proc.pid), tree_kb(proc.pid))
        if int(math.ceil(peak / 1024.0)) > reserved_mb:
            reserved_mb = int(math.ceil(peak / 1024.0))
            update_reservation(me, mb=reserved_mb)
        try:
            proc.wait(timeout=0.5)
            break
        except subprocess.TimeoutExpired:
            pass
        total, used, limit = machine()
        if used > limit > 0:
            mine = pick_of(live_jobs())
            if mine and mine.get("pid") == me:
                stop = (used, limit)
                kill_group(proc)
                break
    ACTIVE[:] = []
    mb = max(int(math.ceil(peak / 1024.0)), child_mb())
    return proc.returncode, mb, stop


def exit_code(rc):
    return 128 - rc if rc < 0 else rc


def cpu_in_use():
    fake = os.environ.get("AGENT_FAKE_CPU", "")
    if fake:
        try:
            return int(float(fake))
        except ValueError:
            return 50
    script = os.path.join(HERE, "agent-resources.sh")
    try:
        out = subprocess.run(["bash", "-c", '. "$1"; cpu_used', "x", script], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, universal_newlines=True, timeout=30).stdout
        value = int(out.strip().split()[-1])
        return value if value >= 0 else 50
    except Exception:
        return 50


def workers():
    """{workers}: the process count that keeps CPU under the limit: floor(cores x (limit - CPU in use) / 100), at least 1."""
    try:
        cores = int(os.environ.get("AGENT_FAKE_CORES") or os.cpu_count() or 1)
    except ValueError:
        cores = os.cpu_count() or 1
    return max(1, int(cores * (limit_pct() - cpu_in_use()) // 100))


def testrun(argv):
    key, cmd, flags, i, remote_wait, lock, lock_given = None, [], set(), 0, 20 * 60.0, "", False
    while i < len(argv) and argv[i] != "--":
        if argv[i] == "--key" and i + 1 < len(argv):
            key, i = argv[i + 1], i + 2
        elif argv[i] == "--lock" and i + 1 < len(argv):
            lock, lock_given, i = argv[i + 1], True, i + 2
        elif argv[i] in ("--remote-ok", "--local-only", "--remote-only"):
            flags.add(argv[i])
            i += 1
        elif argv[i] == "--remote-wait" and i + 1 < len(argv):
            try:
                remote_wait = float(argv[i + 1]) * 60
            except ValueError:
                remote_wait = -1
            i += 2
        else:
            break
    if i < len(argv) and argv[i] == "--":
        cmd = argv[i + 1:]
    if not key or not cmd or remote_wait < 0 or ("--remote-only" in flags and "--local-only" in flags) \
            or (lock_given and not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$", lock)):
        sys.stderr.write("usage: agent-test-run.sh --key <key> [--remote-ok | --remote-only [--remote-wait <min>]] "
                         "[--local-only] [--lock <name>] -- <command...>\n")
        return 2
    raw = list(cmd)
    LOCK_ASKED[:] = [lock] if lock else []
    try:        # related-tests-names: a ready list of the test files this command runs, for the RELATED TESTS check line
        from agent_checks import test_file_names
        names = test_file_names(" ".join(cmd), [git(os.getcwd(), "rev-parse", "--show-toplevel") or os.getcwd(), os.getcwd()])
        if names:
            print("TEST FILES %s: %s" % (key, " ".join(names)))
            sys.stdout.flush()
    except Exception:
        pass
    top = git(os.getcwd(), "rev-parse", "--show-toplevel") or os.getcwd()
    conf = os.path.join(top, "agent_repo.conf")
    gitdir = common_dir(os.getcwd())
    known, measured = weight_of(gitdir, conf, key)
    if known is None:
        print("TEST RUN %s: unknown weight, starts at once, monitored" % key)
        need = 0
    else:
        print("TEST RUN %s: %d MB known (%d s)" % (key, known[1], known[0]))
        need = known[1]
    sys.stdout.flush()
    if any("{workers}" in a for a in cmd):
        count = str(workers())
        cmd = [a.replace("{workers}", count) for a in cmd]
    me = os.getpid()
    daemons_before = agent_daemons_begin()

    def on_term(signum, frame):
        remote_abort()
        drop_tsc_lock()
        drop_named_lock()
        for proc in ACTIVE:
            kill_group(proc)
        drop_reservation(me, blocking=False)
        os._exit(128 + signum)

    for sig in STOP_SIGNALS:
        signal.signal(sig, on_term)
    announce = lambda t: (print("TEST RUN %s: %s" % (key, t)), sys.stdout.flush())
    what = ("%s: %s" % (key, " ".join(cmd)))[:120]
    try:
        if "--remote-only" in flags:
            return remote_only(top, gitdir, key, raw, flags, announce, remote_wait)
        if "--remote-ok" in flags:
            code = remote_testrun(top, gitdir, key, raw, flags, announce)
            if code is not None:
                return code
            if serial_run(top, key) and not take_tsc_lock(announce, env_seconds("AGENT_TEST_RUN_WAIT_S", 3600)):
                print("ROOM: no: another type check holds the lock on this machine")
                return 3
        if lock:
            try:
                got = take_named_lock(lock, announce, env_seconds("AGENT_TEST_RUN_WAIT_S", 3600))
            except OSError as exc:
                print("ROOM: no: lock %s could not be taken (%s); nothing was run" % (lock, exc))
                return 3
            if not got:
                print("ROOM: no: lock %s is held by another run on this machine" % lock)
                return 3
        while True:
            ok, line = wait_room(need, entry(me, need, what, "test", measured), announce)
            if not ok:
                print(line)
                return 3
            start = time.time()
            try:
                rc, mb, stop = run_monitored(cmd, need)
            except OSError as exc:
                sys.stderr.write("agent-test-run.sh: cannot run %s: %s\n" % (cmd[0], exc))
                rc, mb, stop = 127, child_mb(), None
            secs = int(round(time.time() - start))
            try:
                with locked():
                    write_weight(gitdir, key, secs, mb, good=(stop is None and rc == 0), stopped=(stop is not None))
            except OSError:
                pass
            if stop is None:
                return exit_code(rc)
            print("TEST RUN %s: stopped over the limit (%d MB > %d MB), peak %d MB recorded"
                  % (key, stop[0], stop[1], mb))
            sys.stdout.flush()
            drop_reservation(me)
            need, measured = mb, True
    finally:
        drop_reservation(me)
        drop_tsc_lock()
        drop_named_lock()
        stop_daemons(top, daemons_before)


def agent_daemons_begin():
    try:
        import agent_daemons
        return agent_daemons.begin()
    except Exception:
        return None


def stop_daemons(folder, before=None):
    """After a run and in the sweep (swap-relief): register the build daemons born during the run (before = the
    snapshot taken at its start), then stop this repo's registered idle ones, unless another test or build run of this
    repo is still live (it may be using them). Never fails the run."""
    try:
        import agent_daemons
        if before is not None:
            agent_daemons.register_new(folder, before, set(RUN_GROUPS))
        mine = repo_name()
        if any(j.get("kind", "test") in ("test", "build") and j.get("repo") == mine and j.get("pid") != os.getpid()
               for j in live_jobs()):
            return
        agent_daemons.stop_registered(folder, out=print)
        sys.stdout.flush()
    except Exception:
        pass


# ------------------------------------------------------------------ nightly status (C6)

def status_path(gitdir):
    return os.path.join(gitdir, STATUS)


def read_status(gitdir):
    try:
        with open(status_path(gitdir), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def running(st):
    return bool(st) and st.get("result") == "running" and pid_alive(st.get("pid"))


def last_stamp(st):
    st = st or {}
    if st.get("kind") == "rerun":           # a re-run never stands in for the night's full run: the full run's time counts
        return parse(st.get("base_finished"))      # none recorded: no full run time, never the re-run's own
    return parse(st.get("finished")) or parse(st.get("started"))


def status_line(st):
    if not st:
        return "NIGHTLY: none"
    res = st.get("result", "")
    if res == "override":
        res = "override-%s" % st.get("outcome", "?")      # shown, but not green or red for any reader
    if res == "running":
        res, when = ("running" if running(st) else "none"), st.get("started", "")
        if res == "none":
            return "NIGHTLY: none"
    else:
        when = st.get("finished", "")
    tail = ""
    if st.get("kind") == "rerun" and res != "none":
        tail = " (re-run of %d test files after the red full run %s)" % (len(st.get("tests") or []), str(st.get("base", ""))[:7])
    return "NIGHTLY: %s %s %s%s%s" % (res, str(st.get("commit", ""))[:7], when,
                                    (" on a %s" % st["where"] if st.get("where") else ""), tail)


def overridden():
    """True when the command comes from AGENT_NIGHTLY_CMD, not from agent_repo.conf: such a run never counts for a release."""
    return bool(os.environ.get("AGENT_NIGHTLY_CMD"))


def full_cmd(root):
    if os.environ.get("AGENT_NIGHTLY_CMD"):         # a short command for a proof of the mechanics, never the real run
        return os.environ["AGENT_NIGHTLY_CMD"]
    try:
        return agent_conf.repo_conf(root)[0].get("full_cmd", "")
    except Exception:
        return ""


def watch_alive(root):
    try:
        import agent_watchfile
        return agent_watchfile.live(agent_watchfile.read_status(root))
    except Exception:
        return False


def auto_on(root, warn=False):
    """The repo fact nightly_auto (agent_repo.conf): off (default) or on. Unset or empty is off. An unknown value counts as off, one warning line."""
    try:
        value = agent_conf.repo_conf(root)[0].get("nightly_auto", "").strip().lower()
    except Exception:
        value = ""
    if value == "on":
        return True
    if value not in ("", "off") and warn:
        sys.stderr.write("NIGHTLY: nightly_auto=%s in agent_repo.conf is not on or off, treated as off\n" % value)
    return False


def due(cwd):
    root, gitdir = main_root(cwd), common_dir(cwd)
    if not full_cmd(root):
        return False
    if not auto_on(root, warn=True):
        return False                                    # nightly_auto not on (the default): only a start by hand or by the flow runs
    st = read_status(gitdir)
    if running(st):
        return False
    if st and st.get("result") in ("stopped", "override"):
        st = None                                       # a stopped run is not done (C20); an override run is no nightly
    t, last = now(), last_stamp(st)
    hour_at = t.replace(hour=number("nightly_hour", 22), minute=0, second=0, microsecond=0)
    if t >= hour_at and (last is None or last < hour_at):
        return True
    if not watch_alive(root) and (last is None or (t - last).total_seconds() >= 24 * 3600):
        return True
    return False


# ------------------------------------------------------------------ the run

UNITTEST = re.compile(r"^\s*(?:FAIL|ERROR): (\S.*)$")     # run2.py prints them indented
PYTEST = re.compile(r"^(?:FAILED|ERROR) (\S*(?:::|\.py)\S*)")


def failed_tests(output):
    found = []
    for line in output.splitlines():
        m = UNITTEST.match(line) or PYTEST.match(line)
        if m and m.group(1) not in found:
            found.append(m.group(1))
    return found


TEST_FOLDERS = ("tests", "test", "__tests__", "spec", "e2e")      # run2 prints `test_x (test_a.T.test_x)`: the file is under one


def test_file(root, test_id, exists=None):
    """The repo file a failing test lives in, or "". EXISTS (a function of a repo path) replaces the check of the
    working tree, e.g. a check at one commit."""
    cands = []
    m = re.search(r"\(([\w.]+)\)", test_id)
    if m:
        parts = m.group(1).split(".")
        while parts:
            cands.append(os.path.join(*parts) + ".py")
            parts = parts[:-1]
    path = re.split(r"::", test_id)[0]
    if "::" in test_id:
        cands.insert(0, path)
    for cand in cands:
        for rel in [cand] + [d + "/" + cand for d in TEST_FOLDERS]:
            if (exists(rel) if exists else os.path.isfile(os.path.join(root, rel))):
                return rel
    return ""


def names(body, path):
    base = os.path.basename(path)
    stem = os.path.splitext(base)[0]
    return path in body or base in body or (len(stem) >= 4 and stem in body)


def fill(cmd, tests, quote=False):
    """related_cmd with {tests} and {modules} filled; the paths are added when it has no slot. QUOTE: each path and
    module is one shell-quoted word."""
    q = shlex.quote if quote else (lambda w: w)
    paths = " ".join(q(t) for t in tests)
    modules = " ".join(q(os.path.splitext(t)[0].replace("/", ".")) for t in tests)
    if "{tests}" not in cmd and "{modules}" not in cmd:
        return (cmd + " " + paths).strip()
    return cmd.replace("{tests}", paths).replace("{modules}", modules)


def related_cmd(root):
    try:
        return agent_conf.repo_conf(root)[0].get("related_cmd", "")
    except Exception:
        return ""


MAX_RERUN_MERGES = 20
RERUN_LIMIT_S = 1800        # wall-time cap of all the failures reruns of one process (AGENT_NIGHTLY_RERUN_S): 30 min
RERUN = {}                  # per process: the one where-decision, the one start line, the deadline


def rerun_over():
    """True once the wall-time cap of the failures rerun is spent (the cap starts at its first merge)."""
    return time.time() >= RERUN.get("deadline", float("inf"))


def rerun_where(root):
    """("local", "") | ("remote", env) | ("refuse", line) for the failures rerun: the same decision as the full run
    (plan: full_run_where and the other remote machines), made once. Prints one line when it starts and where, or the
    refusal; never runs here when the full run is to go elsewhere."""
    if "where" not in RERUN:
        mode, env = plan(root)
        try:
            limit = int(os.environ.get("AGENT_NIGHTLY_RERUN_S") or RERUN_LIMIT_S)
        except ValueError:
            limit = RERUN_LIMIT_S
        RERUN["deadline"] = time.time() + limit
        if mode == "refuse":
            print(env)
        else:
            where = "on the connected machine %s" % env if mode == "remote" else "here"
            print("NIGHTLY: failures rerun starts %s (same place as the full run, full_run_where=%s); it stops at the first "
                  "merge that fails the test or after %d min, the one that comes first"
                  % (where, full_where(root), max(1, limit // 60)))
        RERUN["where"] = (mode, env if mode != "local" else "")
        sys.stdout.flush()
    return RERUN["where"]


def remote_first_failing(root, env, rel, cmd, merges):
    """first_failing_merge on the connected machine: one remote_run per merge (oldest first) with the filled
    related_cmd, until a merge fails. None on any run that gave no clear answer (no room, no worktree, a cut)."""
    for sha, subject in merges:
        if rerun_over():
            return None
        if subprocess.run(["git", "-C", root, "cat-file", "-e", "%s:%s" % (sha, rel)],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0:
            continue                                        # not there yet at this merge: never a failure
        job = {"key": "related", "name": "nightly-%s-%s-%s" % (repo_label(root), sha[:7], host_tag(root)), "base": sha,
               "judge": lambda lines: []}
        try:
            got = remote_run(root, env, sha, cmd, job)
        except Exception:
            return None
        if got.get("state") != "ok":
            return None
        if got.get("exit") not in (0, None):
            return (sha, subject)
        if got.get("exit") is None:
            return None
    return None
SCRATCH_TREES = []          # (root, scratch tree) of a --failures rerun going on: a stop signal removes them (C19)


def first_failing_merge(root, gitdir, rel, merges):
    """The first merge (oldest first) at which the test file fails: the file is run in a scratch worktree
    (related_cmd with {tests} and {modules}). A merge where the file does not exist yet is "not there": skipped.
    Each rerun waits for room with the related weight and holds a reservation; at most 20 merges are rerun.
    None when the command is missing, no merge fails, or there is no room."""
    base = related_cmd(root)
    if not base or not rel or not merges:
        return None
    merges = merges[:MAX_RERUN_MERGES]
    cmd = fill(base, [rel], quote=True)
    mode, env = rerun_where(root)
    if mode == "refuse":
        return None                                         # one line said why; nothing runs, here or there
    if mode == "remote":
        return remote_first_failing(root, env, rel, cmd, merges)
    weight, measured = weight_of(gitdir, os.path.join(root, "agent_repo.conf"), "related")
    need = weight[1] if weight else 0
    me = os.getpid()
    ok, _ = wait_room(need, entry(me, need, "the failures rerun", "test", measured))
    if not ok:
        return None
    wt = scratch_path(gitdir, SCRATCH + "_failures" + "_%d" % os.getpid())
    found = None
    SCRATCH_TREES.append((root, wt))
    try:
        drop_old_scratch(root, gitdir)
        drop_scratch(root, wt)
        added = subprocess.run(["git", "-C", root, "worktree", "add", "--detach", wt, merges[0][0]],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if added.returncode != 0:
            return None
        link_deps(root, wt)
        link_files(root, wt)
        for sha, subject in merges:
            if rerun_over():
                return None                                 # the wall-time cap: no answer, the file names decide
            moved = subprocess.run(["git", "-C", wt, "checkout", "-q", "--detach", sha],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if moved.returncode != 0 or not os.path.isfile(os.path.join(wt, rel)):
                continue                                    # not there yet at this merge: never a failure
            try:
                code, mb, stop = run_monitored(cmd, need, shell=True, cwd=wt, stdin=subprocess.DEVNULL,
                                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                continue
            if stop is not None:
                return None                                 # stopped over the limit: no answer, never a guess
            if code != 0:
                found = (sha, subject)
                break
    except OSError:
        found = None
    finally:
        drop_scratch(root, wt)
        drop_reservation(me)
        SCRATCH_TREES[:] = [t for t in SCRATCH_TREES if t[1] != wt]
    return found


def find_merge(root, test_id, green, head, gitdir=None):
    """(short, subject) of the merge that caused the miss: found by running the test file at each first-parent
    merge since the last green commit (at most 20); else by the files the test names; else "unknown" (never the
    newest merge as a guess)."""
    merges = []
    if green:
        out = git(root, "log", "--first-parent", "--merges", "--reverse", "--format=%H\t%s", "%s..%s" % (green, head))
        merges = [line.split("\t", 1) for line in out.splitlines() if "\t" in line]
    pick = None
    rel = test_file(root, test_id)
    if merges and gitdir:
        pick = first_failing_merge(root, gitdir, rel, merges)
    if pick is None and rel and merges:
        try:
            with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as fh:
                body = fh.read()
        except OSError:
            body = ""
        for sha, subject in merges:
            files = git(root, "diff", "--name-only", sha + "^1", sha).splitlines()
            if any(f != rel and names(body, f) for f in files):
                pick = (sha, subject)
                break
    if pick is None and merges:
        return "unknown", ""
    if pick is None:
        out = git(root, "log", "-1", "--format=%H\t%s", head)
        pick = tuple(out.split("\t", 1)) if "\t" in out else (head, "")
    return git(root, "rev-parse", "--short", pick[0]) or pick[0][:7], pick[1]


def record_misses(root, gitdir, prev, failed, commit, stamp):
    green = (prev or {}).get("last_green", "")
    if not green or green == commit:
        return
    old = set((prev or {}).get("failed", [])) if (prev or {}).get("result") == "red" else set()
    lines = []
    for test in failed:
        if test in old or test.startswith("full_cmd exit"):
            continue
        short, subject = find_merge(root, test, green, commit, gitdir)
        lines.append("%s | %s | %s %s" % (stamp, test, short, subject))
    if lines:
        with open(os.path.join(gitdir, MISSES), "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")


DEP_DIRS = ("node_modules", ".venv", "venv", "vendor", ".dart_tool", "Pods")


def dep_places(base, depth=2, rel=""):
    """Relative paths of the dependency folders under base: top level, and down into plain folders
    (packages/<x>/node_modules is two folders down)."""
    found = []
    here = os.path.join(base, rel)
    try:
        names = sorted(os.listdir(here))
    except OSError:
        return found
    for name in names:
        path = os.path.join(here, name)
        if name in DEP_DIRS:
            found.append(os.path.join(rel, name))
        elif depth > 0 and name != ".git" and os.path.isdir(path) and not os.path.islink(path):
            found.extend(dep_places(base, depth - 1, os.path.join(rel, name)))
    return found


def link_deps(root, wt):
    """Symlink the main checkout's dependency folders into the scratch tree (never copies)."""
    for rel in dep_places(root):
        src, dst = os.path.join(root, rel), os.path.join(wt, rel)
        if not os.path.isdir(src) or os.path.lexists(dst):
            continue
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.symlink(src, dst)
        except OSError:
            pass


def unlink_deps(wt):
    """Drop the dependency symlinks first, so removing the scratch tree can never reach the main checkout."""
    for rel in dep_places(wt):
        path = os.path.join(wt, rel)
        if os.path.islink(path):
            try:
                os.unlink(path)
            except OSError:
                pass


def link_file_list(root):
    """The repo fact full_link_files (comma or space separated relative paths) of the main checkout."""
    try:
        with open(os.path.join(root, "agent_repo.conf"), encoding="utf-8") as fh:
            value = agent_conf._parse_old(fh.read()).get("full_link_files", "")
    except Exception:
        return []
    return [i for i in value.replace(",", " ").split()]


def unsafe_link_path(rel):
    return os.path.isabs(rel) or ".." in rel.replace("\\", "/").split("/")


def link_files(root, wt):
    """Symlink the git-ignored files the app needs (full_link_files) from the main checkout into the scratch tree
    (never copies: a file may hold keys). A tracked file already there wins. Returns one note line per path skipped."""
    notes = []
    for rel in link_file_list(root):
        if unsafe_link_path(rel):
            notes.append("NIGHTLY: full_link_files: %s skipped (absolute or with ..)" % rel)
            continue
        src, dst = os.path.join(root, rel), os.path.join(wt, rel)
        if not os.path.lexists(src):
            notes.append("NIGHTLY: full_link_files: %s is not in the main checkout, not linked" % rel)
            continue
        if os.path.lexists(dst):
            continue
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.symlink(src, dst)
        except OSError as exc:
            notes.append("NIGHTLY: full_link_files: %s not linked (%s)" % (rel, exc))
    return notes


def unlink_files(root, wt):
    """Drop the full_link_files symlinks first, so removing the scratch tree can never reach the main checkout."""
    for rel in link_file_list(root):
        if unsafe_link_path(rel):
            continue
        path = os.path.join(wt, rel)
        if os.path.islink(path):
            try:
                os.unlink(path)
            except OSError:
                pass


def drop_scratch(root, wt):
    """Remove the nightly's scratch worktree and its registration, whatever state it is in."""
    if os.path.lexists(wt):
        unlink_deps(wt)
        unlink_files(root, wt)
        git(root, "worktree", "remove", "--force", wt)
        shutil.rmtree(wt, ignore_errors=True)
    git(root, "worktree", "unlock", wt)       # a killed `worktree add` leaves it locked, and prune skips a locked one
    git(root, "worktree", "prune")


class RunLock:
    """One non-blocking lock around a full run (C11): <git common dir>/agent_nightly.lock."""

    def __init__(self, gitdir):
        self.path, self.fh = os.path.join(gitdir, "agent_nightly.lock"), None

    def take(self):
        try:
            self.fh = open(self.path, "a")
            fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except (OSError, ImportError):
            if self.fh:
                self.fh.close()
                self.fh = None
            return False


# ------------------------------------------------------------------ the full run on a connected machine (nightly-on-machine)
# Where it runs: the repo fact full_run_where (either | remote | local, agent_repo.conf) and the person's setting
# "Other remote machines" (a name, never in a repo file). Reached through Orca, else ssh (agent_remote.py): `env` below is the
# entry as typed; orca gets the bare name (remote.orca_name).

WHERE_VALUES = ("either", "remote", "local")
WHERE_LABEL = "connected machine"
NOTE_PREFIXES = ("full_cmd exit", "related_cmd exit", "full_setup_cmd failed", "the connected machine", "no room on the connected machine", "... and ")   # a failed row that is not a test name
SET_LINE = "set Other remote machines in /plugin Configure"
REMOTE = {}                     # the remote run going on (env, path, handle): a stop signal removes it


def full_where(root):
    try:
        value = agent_conf.repo_conf(root)[0].get("full_run_where", "").strip().lower()
    except Exception:
        value = ""
    return value if value in WHERE_VALUES else "either"


def machine_name():
    try:
        names = remote.machines()               # the first of the other remote machines list
        return names[0] if names else ""
    except Exception:
        return ""


def reachable(env):
    return bool(remote.method(env))


def plan(root):
    """("local", <why or "">) | ("remote", <environment>) | ("refuse", <one line>) for the full run of this repo.
    A local answer that could have been remote carries the one line that says why (nightly-scratch)."""
    where = full_where(root)
    if where == "local":
        return "local", ""
    env = machine_name()
    if where == "either":
        if not env:
            return "local", "NIGHTLY: runs here: no other remote machines set"
        if not reachable(env):
            return "local", "NIGHTLY: runs here: the machine %s missed its check (%s)" % (env, remote.check_note(env))
        return "remote", env
    if not env:
        return "refuse", "NIGHTLY: refused: full_run_where=remote and no machine is named: %s" % SET_LINE
    if not reachable(env):
        return "refuse", ("NIGHTLY: refused: full_run_where=remote and the connected machine %s is not reachable%s; "
                          "the run never falls back to this machine"
                          % (env, " (%s)" % remote.check_note(env)))
    return "remote", env


def is_note(test):
    return str(test).startswith(NOTE_PREFIXES)


def orca_call(args, timeout=60):
    """(data, why): the parsed JSON when orca answered ok, else None and a short reason."""
    try:
        res = subprocess.run(["orca"] + args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, universal_newlines=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, str(exc) or exc.__class__.__name__
    try:
        data = json.loads(res.stdout)
    except ValueError:
        data = None
    if res.returncode == 0 and isinstance(data, dict) and data.get("ok") is not False:
        return data, ""
    why = ""
    if isinstance(data, dict) and isinstance(data.get("error"), dict):
        why = str(data["error"].get("message") or data["error"].get("code") or "")
    err = (res.stderr or "").strip().splitlines()
    return None, (why or (err[-1] if err else "") or "orca failed")[:160]


def result_of(data):
    inner = data.get("result") if isinstance(data, dict) else None
    return inner if isinstance(inner, dict) else {}


def repo_label(root):
    url = git(root, "config", "--get", "remote.origin.url") or root
    name = re.sub(r"\.git$", "", url.rstrip("/").replace("\\", "/").rsplit("/", 1)[-1].rsplit(":", 1)[-1])
    return re.sub(r"[^A-Za-z0-9._-]", "-", name) or "repo"


def host_tag(root=None):
    """A short tag of THIS machine and THIS clone (its git common dir): a start never removes the live run of
    another machine, or of another clone of the same repo, on the same remote."""
    import hashlib
    key = socket.gethostname() + "|" + (common_dir(root) if root else "")
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:6]


def remote_name(root, commit):
    return "nightly-%s-%s-%s" % (repo_label(root), commit[:7], host_tag(root))


def left_out_env(root, prev, commit):
    """city-tests-when-needed: AGENT_TEST_LEFT_OUT='<test globs>' before the full command when a test_group_<name> fact has
    none of its paths changed since the last green commit (none known: nothing left out)."""
    green = (prev or {}).get("last_green", "")
    if not green or not commit:
        return ""
    changed = git(root, "diff", "--name-only", green, commit).splitlines()
    if not changed:
        return ""
    body = git(root, "show", "%s:agent_repo.conf" % commit)      # the commit's own fact, not the working tree's (B4)
    if not body:
        return ""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="left_out_") as tmp:
        with open(os.path.join(tmp, "agent_repo.conf"), "w", encoding="utf-8") as fh:
            fh.write(body + "\n")
        out = agent_conf.groups_left_out(agent_conf.repo_conf(tmp)[0], changed)
    return "AGENT_TEST_LEFT_OUT='%s' " % " ".join(out) if out else ""


def conf_at(root, commit, key):
    """A single value of agent_repo.conf as committed in COMMIT (the remote runs that file's full_cmd)."""
    body = git(root, "show", "%s:agent_repo.conf" % commit)
    return agent_conf._parse_old(body).get(key, "") if body else ""


def remote_cleanup(env, path, handle, who="the next --start"):
    """Close the terminal and remove the worktree on the connected machine. A note when that did not work."""
    if remote.METHODS.get(env) == "ssh":
        why = remote.worktree_remove(env, path)
        return "the remote worktree %s was not removed (%s); %s removes it" % (path, why, who) if why else ""
    if handle:
        orca_call(["terminal", "close", "--terminal", handle, "--environment", remote.orca_name(env), "--json"], 30)
    data, why = orca_call(["worktree", "rm", "--worktree", "path:" + path, "--force", "--delete-branch",
                           "--environment", remote.orca_name(env), "--json"], 90)
    if data is None:
        return "the remote worktree %s was not removed (%s); %s removes it" % (path, why, who)
    return ""


def remote_worktrees(env):
    """The paths of the worktrees on the machine: Orca's list, or the folder an ssh run makes them in."""
    if remote.METHODS.get(env) == "ssh":
        return remote.worktree_list(env)
    data, _ = orca_call(["worktree", "list", "--environment", remote.orca_name(env), "--json"], 60)
    rows = result_of(data).get("worktrees") or []
    return [str(row["path"]) for row in rows if isinstance(rows, list) and isinstance(row, dict) and row.get("path")]


def remote_stale(env, root):
    """Remove the worktrees an earlier run of this repo from this machine left there (a killed run)."""
    mine, tag = "nightly-%s-" % repo_label(root), "-" + host_tag(root)
    for path in remote_worktrees(env):
        base = os.path.basename(path.rstrip("/"))
        if base.startswith(mine) and base.endswith(tag):
            remote_cleanup(env, path, None)


def weight_key():
    """An override run is not the repo's full run: its time and memory never replace the 'nightly' weight."""
    return "nightly-override" if overridden() else "nightly"


SERIAL_LOCK = ('LK=${AGENT_TSC_LOCK:-$HOME/.claude/api-tsc.lock.d}; mkdir -p "$(dirname "$LK")"; LT="$LK.n$$"; '
               'while :; do rm -rf "$LT"; mkdir "$LT" && echo $$ >"$LT/pid"; '
               'if [ ! -e "$LK" ] && mv "$LT" "$LK" 2>/dev/null; then '
               'if [ -e "$LK/${LT##*/}" ]; then rm -rf "$LK/${LT##*/}"; else break; fi; fi; '
               'P=$(cat "$LK/pid" 2>/dev/null); '
               'if { [ -n "$P" ] && ! kill -0 "$P" 2>/dev/null; } || '
               '{ [ -z "$P" ] && [ -n "$(find "$LK" -maxdepth 0 -mmin +1 2>/dev/null)" ]; }; then '
               'if mv "$LK" "$LK.s$$" 2>/dev/null; then '
               'if [ "$(cat "$LK.s$$/pid" 2>/dev/null)" = "$P" ]; then rm -rf "$LK.s$$"; '
               'else mv "$LK.s$$" "$LK" 2>/dev/null || rm -rf "$LK.s$$"; fi; fi; '
               'else sleep 2; fi; done; '
               'trap \'[ "$(cat "$LK/pid" 2>/dev/null)" = "$$" ] && rm -rf "$LK"; rm -rf "$LT"\' EXIT')


def remote_script(token, key="nightly", cmd_b64="", setup_b64="", skip_b64="", out_n=0, serial=False, fetch_ref="", gate=False, wait_s=60, lock="", idle_s=0):
    """The one line the connected machine runs in its worktree. Markers carry the commit it ran and the result;
    the output itself stays in a file inside the worktree, so a long run never has to be read back.
    What is closed: the token is in this text only (never an argument, never exported, the file removes itself
    first) and every echoed line of the suite's output is cleaned of control characters and of "@", so printed
    output can never form a marker. The ORCA_* variables are unset for the suite (harmless, not a guarantee).
    Out of scope (a deliberately hostile suite): the open script, the shell history, and its own pane through
    the orca CLI, found by folder.
    The command (base64) is inside this text: script and command arrive together or not at all. An empty
    command exits before BEGIN, never a green run of nothing.
    The setup command (full_setup_cmd, base64, may be empty) runs first in the same worktree; its failure ends the run
    with one ERROR line and its exit code, the suite never starts. npm_config_yes=false is exported (never CI=1,
    npx reads that as yes) so a missing package fails at once instead of asking.
    The not-run text (related_not_run, base64, may be empty): every output line holding it comes back as a SKIP row.
    out_n (deputy test runs): the last out_n output lines come back as OUT rows (cut at 160 characters, cleaned like the others).
    fetch_ref (deputy test runs): the worktree is made from a branch the machine has; the commit to run (a temp ref of
    origin) is fetched and checked out first; a failed fetch prints FETCH and END at once (no wait for the run limit).
    gate (deputy test runs): the setup command and the command both run through the machine's agent-test-run.sh (memory
    gate and monitor), its room wait capped at wait_s seconds (then exit 3 with ROOM); no wrapper on the machine prints
    NOGATE and END at once. The key is shell-quoted everywhere it is typed.
    idle_s (the full run): when above 0 the run first waits, at most idle_s seconds, while another test run is live on the
    machine (its agent-room.sh list), see idle_shell.
    serial (deputy test runs): one run at a time on that machine: it waits for the lock folder $AGENT_TSC_LOCK (default
    ~/.claude/api-tsc.lock.d) after BEGIN, takes over a lock whose pid is dead, and removes its own on every exit."""
    kq = shlex.quote(key)
    lines = [
        'rm -f "$0"; T=%s; F=$(printf %%s \'%s\' | base64 -d); [ -n "$F" ] || exit 1; S=$(printf %%s \'%s\' | base64 -d); K=$(printf %%s \'%s\' | base64 -d); O=$PWD/.nightly-out.log; B=$(git symbolic-ref -q --short HEAD)' % (token, cmd_b64, setup_b64, skip_b64),
        "printf '@@NIGHTLY-%s %s\\n' BEGIN \"$T\"",
        ('if git fetch -q origin %s && git checkout -q --detach FETCH_HEAD; then :; else '
         'printf \'@@NIGHTLY-FETCH %%s failed\\n\' "$T"; rm -f .nightly-run.pgid; printf \'@@NIGHTLY-END %%s\\n\' "$T"; exit 1; fi'
         % shlex.quote(fetch_ref)) if fetch_ref else ':',
        SERIAL_LOCK if serial else ':',
        'R=$(git rev-parse HEAD)',
        '[ -n "$B" ] && git checkout -q --detach HEAD && git branch -q -D "$B"',
    ] + ([
        # a run through the gate trusts the wrapper INSTALLED on the machine, never the copy in the tree it runs
        'G=""; for D in "$CLAUDE_CONFIG_DIR" "$HOME/.claude"; do [ -n "$D" ] || continue; '
        'G=$(ls -d "$D"/plugins/cache/*/auto-pipeline/*/bin/agent-test-run.sh 2>/dev/null | sort -V | tail -n 1); '
        '[ -n "$G" ] && [ -x "$G" ] && break; G=""; done; WK=installed',
        'if [ -z "$G" ] && [ -x ./bin/agent-test-run.sh ]; then G=./bin/agent-test-run.sh; WK=tree; fi',
    ] if gate else [
        'G=./bin/agent-test-run.sh',
        '[ -x "$G" ] || G=$(ls -d "$HOME"/.claude/plugins/cache/*/auto-pipeline/*/bin/agent-test-run.sh 2>/dev/null '
        '| sort -V | tail -n 1)',
    ]) + [
        ('[ -n "$G" ] && [ -x "$G" ] || { rm -f .nightly-run.pgid; printf \'@@NIGHTLY-NOGATE %s\\n\' "$T"; '
         'printf \'@@NIGHTLY-END %s\\n\' "$T"; exit 1; }') if gate else ':',
        idle_shell(idle_s) if idle_s and not gate else ':',
        ('printf \'@@NIGHTLY-WRAP %s %s %s\\n\' "$T" "$WK" "$(printf %s "$G" | LC_ALL=C tr -cd \' -~\' | sed \'s/@/@ /g\')"')
        if gate else ':',
        ('export AGENT_TEST_RUN_WAIT_S=%d' % int(wait_s)) if gate else ':',
        'for V in $(env | sed -n "s/^\\(ORCA_[A-Za-z0-9_]*\\)=.*/\\1/p"); do unset "$V"; done',
        'export npm_config_yes=false; : >"$O"; X=0',
        ('if [ -n "$S" ]; then "$G" --key setup -- bash -c "$S" >>"$O" 2>&1 </dev/null; X=$?; '
         if gate else 'if [ -n "$S" ]; then bash -c "$S" >>"$O" 2>&1 </dev/null; X=$?; ')
        + '[ "$X" -eq 0 ] || printf "ERROR: full_setup_cmd failed, exit %s\\n" "$X" >>"$O"; fi',
        ('if [ "$X" -ne 0 ]; then :; else "$G" --key ' + kq + (' --lock ' + shlex.quote(lock) if lock else '')
         + ' -- bash -c "$F" >>"$O" 2>&1; X=$?; fi') if gate else
        ('if [ "$X" -ne 0 ]; then :; '
         'elif [ -n "$G" ] && [ -x "$G" ]; then "$G" --key ' + kq + ' -- bash -c "$F" >>"$O" 2>&1; X=$?; '
         'else bash -c "$F" >>"$O" 2>&1; X=$?; fi'),
        'W=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1])).get(sys.argv[2],\\"\\"))" '
        '"$(git rev-parse --git-common-dir)/agent_test_weights.json" ' + kq + ' 2>/dev/null)',
        "printf '@@NIGHTLY-%s %s commit=%s exit=%s\\n' RESULT \"$T\" \"$R\" \"$X\"",
        "printf '@@NIGHTLY-%s %s %s\\n' WEIGHT \"$T\" \"$W\"",
        ('NL=$(wc -l < "$O" | tr -d \' \'); [ "$NL" -gt %d ] && printf \'@@NIGHTLY-OUT %%s ... first %%s lines not shown\\n\' '
         '"$T" "$((NL-%d))"' % (int(out_n), int(out_n))) if out_n else ':',
        ('tail -n %d "$O" | while IFS= read -r L; do L=$(printf %%s "$L" | LC_ALL=C tr -cd \' -~\' | cut -c1-160 | sed \'s/@/@ /g\'); '
         'printf \'@@NIGHTLY-OUT %%s %%s\\n\' "$T" "$L"; done' % int(out_n)) if out_n else ':',
        "grep -aE '^[[:space:]]*(FAIL|ERROR): |^(FAILED|ERROR) ' \"$O\" > \"$O.f\"; "
        "head -n 50 \"$O.f\" | "
        "while IFS= read -r L; do L=$(printf %s \"$L\" | LC_ALL=C tr -cd ' -~' | sed 's/@/@ /g'); "
        "printf '@@NIGHTLY-FAIL %s %s\\n' \"$T\" \"$L\"; done",
        "N=$(wc -l < \"$O.f\" | tr -d ' '); [ \"$N\" -gt 50 ] && printf '@@NIGHTLY-FAIL %s ... and %s more failing rows\\n' \"$T\" \"$((N-50))\"; rm -f \"$O.f\"",
        "if [ -n \"$K\" ]; then grep -aF -- \"$K\" \"$O\" > \"$O.k\"; head -n 200 \"$O.k\" | "
        "while IFS= read -r L; do L=$(printf %s \"$L\" | LC_ALL=C tr -cd ' -~' | sed 's/@/@ /g'); "
        "printf '@@NIGHTLY-SKIP %s %s\\n' \"$T\" \"$L\"; done; "
        "N=$(wc -l < \"$O.k\" | tr -d ' '); [ \"$N\" -gt 200 ] && printf '@@NIGHTLY-SKIP %s ... and %s more\\n' \"$T\" \"$((N-200))\"; "
        "rm -f \"$O.k\"; fi",
        "tail -n 3 \"$O\" | while IFS= read -r L; do L=$(printf %s \"$L\" | LC_ALL=C tr -cd ' -~' | sed 's/@/@ /g'); "
        "printf '@@NIGHTLY-TAIL %s %s\\n' \"$T\" \"$L\"; done",
        "rm -f .nightly-run.pgid",
        "printf '@@NIGHTLY-%s %s\\n' END \"$T\"",
    ]
    return "; ".join(lines)


MARK = re.compile(r"^@@NIGHTLY-([A-Z]+) (\S+)(?: (.*))?$")
RESULT = re.compile(r"^commit=(\S*) exit=(-?\d+)$")


def parse_remote(lines, token):
    """What the markers of this run's token say: begin, end, commit, exit, weight, fail rows, tail rows."""
    out = {"waiting": False, "waited": "", "stray": False, "results": 0, "begin": False, "end": False, "commit": None, "exit": None, "weight": "", "fail": [], "skip": [], "tail": [], "out": [], "fetch_failed": False, "nogate": False, "wrap": ""}
    for line in lines:
        m = MARK.match(str(line).strip())
        if not m or m.group(2) != token:
            continue
        kind, rest = m.group(1), m.group(3) or ""
        if kind == "BEGIN":
            out["begin"] = True
        elif kind == "END":
            if out["begin"]:
                out["end"] = True
        elif kind == "RESULT":
            if not out["begin"] or out["end"]:
                out["stray"] = True         # a result line outside BEGIN..END is never the wrapper's
            out["results"] += 1
            r = RESULT.match(rest)
            if r:
                out["commit"], out["exit"] = r.group(1), int(r.group(2))
        elif kind == "WEIGHT":
            out["weight"] = rest
        elif kind == "FAIL":
            out["fail"].append(rest)
        elif kind == "SKIP":
            out["skip"].append(rest)
        elif kind == "TAIL":
            out["tail"].append(rest)
        elif kind == "OUT":
            out["out"].append(rest)
        elif kind == "FETCH":
            out["fetch_failed"] = True
        elif kind == "NOGATE":
            out["nogate"] = True
        elif kind == "WRAP":
            out["wrap"] = rest
        elif kind == "WAIT":
            out["waiting"] = True
        elif kind == "WAITED":
            out["waited"] = rest
    return out


def read_terminal(env, handle):
    data, _ = orca_call(["terminal", "read", "--terminal", handle, "--limit", "400", "--environment", remote.orca_name(env),
                         "--json"], 60)
    tail = (result_of(data).get("terminal") or {}).get("tail") if data else None
    return tail if isinstance(tail, list) else None


PROMPT_ENDS = "$%#>\u276f\u279c\u00bb"       # a shell prompt ends with one of these: $ % # > (heavy angle) (arrow) (guillemet)
CHUNK = 500                     # characters of base64 in one sent line: far under the ~1 KB tty line limit (W16)
NEVER = "the connected machine: the remote run never started (no begin marker in %d s, %d tries)"


def at_prompt(tail):
    """True when the last non-empty line of the terminal reads like a shell prompt: the shell is ready for input."""
    for line in reversed(tail or []):
        text = str(line).rstrip()
        if text:
            return text[-1] in PROMPT_ENDS
    return False


def run_limit(gitdir, key):
    """The time limit (seconds) of a whole remote run, counted from its BEGIN: 2 x the last measured weight,
    at least 20 minutes; no measured weight yet: 3 hours. AGENT_NIGHTLY_REMOTE_TIMEOUT_S overrides."""
    if "AGENT_NIGHTLY_REMOTE_TIMEOUT_S" in os.environ:
        try:
            return float(os.environ["AGENT_NIGHTLY_REMOTE_TIMEOUT_S"])
        except ValueError:
            return 10800.0
    got = parse_weight(read_weights(gitdir).get(key, ""))
    return max(1200.0, 2.0 * got[0]) if got else 10800.0


def env_seconds(name, default):
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return float(default)


def remote_lines(script_b64):
    """The short lines typed into the remote shell, in order: ONE payload (the script with its command inside) is
    written into the worktree in pieces (never one long line, W16). The last line checks the payload whole, its
    byte length and its sha256 (computed here), before it decodes and runs it; on a mismatch it prints nothing,
    so no BEGIN arrives and the caller's retry path runs."""
    lines = ["rm -f .nightly-run.b64"]
    for i in range(0, len(script_b64), CHUNK):
        lines.append("printf %%s %s >> .nightly-run.b64" % script_b64[i:i + CHUNK])
    digest = hashlib.sha256(script_b64.encode("ascii")).hexdigest()
    lines.append('[ "$(wc -c < .nightly-run.b64 | tr -d " ")" = %d ] && '
                 '[ "$( (sha256sum || shasum -a 256) < .nightly-run.b64 2>/dev/null | cut -c1-64)" = %s ] && '
                 'base64 -d < .nightly-run.b64 > .nightly-run.sh && rm -f .nightly-run.b64 && '
                 'bash .nightly-run.sh' % (len(script_b64), digest))
    return lines


def remote_run(root, env, commit, cmd, job=None):
    """Run CMD at COMMIT on the connected machine ENV; a try that never prints BEGIN is cleaned and tried once more.
    {"state": ok | failed | noroom | nocreate, "failed": [...], "note": ..., "weight": ...}. Always cleans up."""
    notes, tries = [], 2
    for attempt in range(tries):
        out = remote_try(root, env, commit, cmd, job)
        if out.get("note"):
            notes.append(out["note"])
        if not out.pop("never", False):
            break
    else:
        out["failed"] = [NEVER % (env_seconds("AGENT_NIGHTLY_BEGIN_S", 60), tries)]
    out["note"] = "; ".join(notes)
    return out


def wait_prompt(env, handle):
    """Read the new terminal until it shows a prompt (AGENT_NIGHTLY_PROMPT_S, default 30 s); go on after that: a lost
    send is caught by the begin check."""
    end, poll = time.time() + env_seconds("AGENT_NIGHTLY_PROMPT_S", 30), env_seconds("AGENT_NIGHTLY_POLL_S", 5)
    while True:
        if at_prompt(read_terminal(env, handle)):
            return True
        if time.time() >= end:
            return False
        time.sleep(min(poll, 1.0))


def build_run(root, commit, cmd, job, token):
    """(script text, key, label, idle_s): the remote script of one run, its command inside (both transports send it)."""
    b64 = lambda text: base64.b64encode(text.encode("utf-8")).decode("ascii")
    if job:
        full, key = cmd, job["key"]             # a re-run: the filled related_cmd, not the commit's full_cmd
    else:
        lead = re.match(r"AGENT_TEST_LEFT_OUT='[^']*' ", cmd)       # the left-out prefix of the run's own command
        c = conf_at(root, commit, "full_cmd")
        full, key = (os.environ.get("AGENT_NIGHTLY_CMD") or ((lead.group(0) if lead else "") + c if c else cmd)), weight_key()
    setup = conf_at(root, commit, "full_setup_cmd")
    label = "related_cmd" if job else "full_cmd"
    skip = (job or {}).get("skip_text", "")
    idle_s = 0 if (job or {}).get("gate") else int(idle_cap())      # the full run waits for the machine to be idle; a deputy test run never
    script = remote_script(token, key, b64(full), b64(setup) if setup else "", b64(skip) if skip else "",
                           (job or {}).get("out", 0), (job or {}).get("serial", False),
                           (job or {}).get("fetch_ref", ""), (job or {}).get("gate", False),
                           (job or {}).get("wait_s", 60), (job or {}).get("lock", ""), idle_s)
    return script, key, label, idle_s


def watch_run(env, root, key, token, idle_s, read, stop, out, ended=None):
    """Read the run's output until its END marker: `read()` gives the lines so far (None = cannot read now), `stop()`
    interrupts the run, `ended()` (ssh) says the connection is over. The parsed markers, or None with the failure in OUT
    (OUT["never"] when the run never began)."""
    poll = env_seconds("AGENT_NIGHTLY_POLL_S", 5)
    begin_s = env_seconds("AGENT_NIGHTLY_BEGIN_S", 60)
    limit = run_limit(common_dir(root), key)
    begin_by, end, bad, got = time.time() + begin_s, None, 0, None
    said_wait = said_waited = False
    while True:
        lines = read()
        if lines is None:
            bad += 1
            if bad >= 3:
                out["failed"] = ["the connected machine: the terminal output cannot be read"]
                return None
        else:
            bad = 0
            got = parse_remote(lines, token)
            if got["begin"] and end is None:
                end = time.time() + limit       # the limit of the whole run counts from BEGIN
            if got["waiting"] and not said_wait:
                said_wait = True
                end = (end or time.time()) + idle_s     # the idle wait is not run time
                print("NIGHTLY: waiting: a test run is live on the machine %s; the full run starts when none is live, at most %d min"
                      % (env, int(round(idle_s / 60.0))))
                sys.stdout.flush()
            if got["waited"] and not said_waited:
                said_waited = True
                if got["waited"].startswith("capped"):
                    print("NIGHTLY: started after the wait cap (%d min) with a test run still live on the machine %s"
                          % (int(round(idle_s / 60.0)), env))
                    sys.stdout.flush()
            if got["end"]:
                return got
            if ended and ended():               # the connection is over and its last lines are read: no END will come
                if not got["begin"]:
                    out["never"] = True
                    out["failed"] = [NEVER % (begin_s, 1)]
                    return None
                return got
        if end is None and time.time() >= begin_by:
            stop()
            out["never"] = True
            out["failed"] = [NEVER % (begin_s, 1)]
            return None
        if end is not None and time.time() >= end:
            stop()
            out["failed"] = ["the connected machine: the run stopped half way, timed out after %d s" % limit]
            return None
        time.sleep(poll)


def interpret_run(got, out, commit, label):
    """Fill OUT from the markers of a finished run: the one place that turns what the machine printed into a state."""
    if got["fetch_failed"]:
        out.update(state="nofetch", failed=["the machine could not fetch the temp ref"])
    elif got["nogate"]:
        out.update(state="nogate", failed=["the test wrapper agent-test-run.sh was not found on the machine"])
    elif got["stray"]:
        out["failed"] = ["the connected machine: a result line outside the run's begin and end"]
    elif got["results"] > 1:
        out["failed"] = ["the connected machine: more than one result line for the run"]
    elif got["commit"] is None or got["exit"] is None:
        out["failed"] = ["the connected machine: the result line is missing or unreadable"]
    elif got["commit"] != commit:
        out["failed"] = ["the connected machine ran %s, not %s" % ((got["commit"] or "no commit")[:7], commit[:7])]
    elif got["exit"] == 3 and any("ROOM" in t for t in got["tail"]):
        out.update(state="noroom", failed=["no room on the connected machine: " + (got["tail"] or [""])[-1]])
    else:
        names = failed_tests("\n".join(got["fail"]))
        names += [r for r in got["fail"] if r.startswith("... and ")][:1]     # the count line after a cut list stays
        out.update(state="ok", weight=got["weight"], exit=got["exit"], skip=got["skip"], out_lines=got["out"], wrap=got["wrap"],
                   failed=[] if got["exit"] == 0 else (names or ["%s exit %d" % (label, got["exit"])]))
        if got["exit"] not in (0, 1) and not any(f.startswith(label + " exit") for f in out["failed"]):
            out["failed"].append("%s exit %d" % (label, got["exit"]))


def remote_try(root, env, commit, cmd, job=None):
    """One try of remote_run. JOB (a re-run): its weight key, its exact command and the not-run text. "never": True in the answer when no BEGIN marker arrived (the run did not start)."""
    out = {"state": "failed", "failed": [], "note": "", "weight": ""}
    try:
        (job or {}).get("sweep", remote_stale)(env, root)
    except Exception:
        pass
    if remote.METHODS.get(env) == "ssh":
        return remote_try_ssh(root, env, commit, cmd, job, out)
    data, why = orca_call(["worktree", "create", "--environment", remote.orca_name(env), "--repo", "name:" + repo_label(root),
                           "--name", (job or {}).get("name") or remote_name(root, commit), "--base-branch", (job or {}).get("base") or commit, "--no-parent",
                           "--setup", "skip", "--json"], 180)
    wt = result_of(data).get("worktree") if data else None
    path = wt.get("path") if isinstance(wt, dict) else None
    if not path:
        out.update(state="nocreate", failed=["the connected machine could not make the worktree of %s: %s"
                                             % (commit[:7], why or "no path in the answer")])
        return out
    handle = None
    REMOTE.update(env=env, path=path, handle=None)
    try:
        data, _ = orca_call(["terminal", "list", "--environment", remote.orca_name(env), "--worktree", "path:" + path, "--json"], 60)
        rows = result_of(data).get("terminals") or []
        if rows and isinstance(rows[0], dict):
            handle = rows[0].get("handle")
        if not handle:
            data, _ = orca_call(["terminal", "create", "--environment", remote.orca_name(env), "--worktree", "path:" + path,
                                 "--json"], 60)
            handle = (result_of(data).get("terminal") or {}).get("handle") or result_of(data).get("handle")
        REMOTE["handle"] = handle
        if not handle:
            out["failed"] = ["the connected machine gave no terminal for the run"]
            return out
        token = uuid.uuid4().hex
        script, key, label, idle_s = build_run(root, commit, cmd, job, token)
        # only letters, digits, + / = are typed into the remote shell: no quote of any shell can break the line
        lines = remote_lines(base64.b64encode(script.encode("utf-8")).decode("ascii"))
        wait_prompt(env, handle)
        for line in lines:
            sent, why = orca_call(["terminal", "send", "--environment", remote.orca_name(env), "--terminal", handle, "--text", line,
                                   "--enter", "--json"], 60)
            if sent is None:
                out["failed"] = ["the connected machine did not take the command (%s)" % why]
                return out
        got = watch_run(env, root, key, token, idle_s, lambda: read_terminal(env, handle),
                        lambda: orca_call(["terminal", "send", "--environment", remote.orca_name(env), "--terminal", handle,
                                           "--interrupt", "--json"], 30), out)
        if got is not None:
            interpret_run(got, out, commit, label)
        return out
    finally:
        out["note"] = remote_cleanup(env, path, handle, (job or {}).get("who", "the next --start"))
        REMOTE.clear()


def remote_try_ssh(root, env, commit, cmd, job, out):
    """remote_try over ssh: a detached worktree in the machine's home, the run script sent on the ssh connection's
    stdin and its markers read from the connection's output; the worktree is removed at the end (the same cleanup)."""
    paths, why = remote.repo_paths(env)
    names = {os.path.basename(main_root(root)).lower(), repo_label(root).lower()}
    repo = next((p for p in paths or [] if os.path.basename(p.rstrip("/")).lower() in names), "")
    if not repo:
        out.update(state="nocreate", failed=["the connected machine could not make the worktree of %s: %s"
                                             % (commit[:7], why or "no repo %s in its home" % repo_label(root))])
        return out
    path, why = remote.worktree_create(env, repo, (job or {}).get("name") or remote_name(root, commit),
                                       (job or {}).get("base") or commit)
    if not path:
        out.update(state="nocreate", failed=["the connected machine could not make the worktree of %s: %s"
                                             % (commit[:7], why)])
        return out
    REMOTE.update(env=env, path=path, handle=None)
    proc = None
    try:
        token = uuid.uuid4().hex
        script, key, label, idle_s = build_run(root, commit, cmd, job, token)
        proc = subprocess.Popen(remote.ssh_argv(env, remote.run_command(path)), stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        lines, errs = [], []

        def pump_err():
            for line in proc.stderr:
                errs.append(line.strip())

        threading.Thread(target=pump_err, daemon=True).start()

        def stop():
            proc.kill()
            remote.kill_run(env, path)

        def pump():
            for line in proc.stdout:
                lines.append(line.rstrip("\r\n"))

        reader = threading.Thread(target=pump, daemon=True)
        reader.start()
        try:
            proc.stdin.write(script)
            proc.stdin.close()
        except OSError:
            pass
        got = watch_run(env, root, key, token, idle_s, lambda: list(lines), stop, out,
                        ended=lambda: proc.poll() is not None and not reader.is_alive())
        if got is not None:
            interpret_run(got, out, commit, label)
        elif out.get("never") and [e for e in errs if e]:
            out["failed"][0] += " (ssh said: %s)" % [e for e in errs if e][-1][:160]
        return out
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
        out["note"] = remote_cleanup(env, path, None, (job or {}).get("who", "the next --start"))
        REMOTE.clear()


def write_final(root, gitdir, base, prev, commit, result, failed, extra=None):
    stamp = now().strftime(FMT)
    final = {"started": base["started"], "commit": commit, "finished": stamp, "result": result, "failed": failed,
             "last_green": commit if result == "green" and not overridden() else base["last_green"]}
    if overridden():
        final.update(result="override", outcome=result, override=True)   # neither green nor red: older readers see no finished run
    final.update(extra or {})
    names = [f for f in failed if not f.startswith("... and ")]     # the count line of a cut list is no test
    if result != "green" and not any(is_note(f) for f in names) and final.get("kind") != "rerun":
        try:
            record_misses(root, gitdir, prev, names, commit, stamp)
        except Exception:
            pass
    atomic_write(status_path(gitdir), json.dumps(final))


def do_remote(root, gitdir, env, commit, cmd, base, prev, either, job=None):
    """The run on the connected machine, recorded here. 0 when recorded, 3 when there was no room (status put back),
    None when the run is to go on here instead (full_run_where=either: no room, no worktree there)."""

    def on_stop(signum, frame):
        if REMOTE:
            try:
                remote_cleanup(REMOTE.get("env", env), REMOTE.get("path", ""), REMOTE.get("handle"))
            except Exception:
                pass
        atomic_write(status_path(gitdir), json.dumps({"started": base["started"], "commit": commit,
                                                      "finished": now().strftime(FMT), "result": "stopped",
                                                      "failed": [], "last_green": base["last_green"]}))
        os._exit(128 + signum)

    for sig in STOP_SIGNALS:
        signal.signal(sig, on_stop)
    try:
        res = remote_run(root, env, commit, cmd, job)
    except Exception as exc:
        res = {"state": "failed", "failed": ["the connected machine: the run broke (%s)" % exc], "note": "",
               "weight": ""}
    if res["state"] in ("noroom", "nocreate") and either:
        print("NIGHTLY: runs here: " + ("no room on the machine %s" if res["state"] == "noroom"
                                         else "no worktree on the machine %s") % env)
        return None
    if res["state"] == "noroom":
        if prev:
            atomic_write(status_path(gitdir), json.dumps(prev))
        else:
            try:
                os.remove(status_path(gitdir))
            except OSError:
                pass
        sys.stdout.write("NIGHTLY: %s\n" % res["failed"][0])
        return 3
    got = parse_weight(res.get("weight", ""))
    if got:
        try:
            with locked():
                write_weight(gitdir, job["key"] if job else weight_key(), got[0], got[1], good=(res.get("exit") == 0))
        except OSError:
            pass
    failed = list(res["failed"])
    if job and res["state"] == "ok":
        failed += [n for n in job["judge_remote"](res.get("skip") or []) if n not in failed]
    ok = res["state"] == "ok" and not failed
    extra = dict((job or {}).get("extra") or {})
    extra["where"] = WHERE_LABEL
    if res.get("note"):
        extra["note"] = res["note"]
    write_final(root, gitdir, base, prev, commit, "green" if ok else "red", [] if ok else failed, extra)
    return 0


# ------------------------------------------------------------------ deputy test runs: a deputy's test run on the connected machine
# Requirement: the doc of the task that added --remote-ok (requirements/, tests-to-*). The deputy's tree (uncommitted too) goes as a temp commit to refs/agent-run/<...> of
# origin; the connected machine runs it in a worktree through the nightly's own remote run; every exit path removes
# the ref, the worktree and the terminal. Any problem on the way: the run goes on HERE with one line saying why.

TEMP_REFS = "refs/agent-run/"
RUNNING = {}                    # the temp ref of the remote test run going on: a stop signal removes it
# A browser E2E run is judged by its RUNNER (the command), never by the free key label or a file name with "e2e" in it.
E2E_RUNNERS = re.compile(r"^(@?playwright([/-].*)?|cypress|puppeteer(-core)?|selenium(-side-runner|-webdriver)?|"
                         r"chromedriver|chromium(-browser)?|google-chrome(-stable)?|chrome)$", re.I)
E2E_SCRIPT = re.compile(r"^(test[:_-])?e2e([:_-][\w:-]*)?$", re.I)
TEST_FILE = re.compile(r"\.(test|spec|guard)\.|\.(m?[jt]sx?|py|sh|json|ya?ml|md|conf|config)$", re.I)
SHELL_SPLIT = re.compile(r"&&|\|\||[;|\n]")
ACTIVE_RUN_NAME = "agent-run-"
KEY_OK = re.compile(r"^[A-Za-z0-9_.:-]+$")


def is_browser_e2e(argv, depth=0):
    """True when ARGV invokes a browser runner (playwright, cypress, puppeteer, selenium, chrome), a script named e2e
    / test:e2e (npm, pnpm, yarn, make...), or an e2e/ folder as the target. A path to a test file (*.test.*, *.spec.*,
    *.guard.*, any source file) is never E2E by its name: it is vitest/node tree scanning."""
    import shlex
    for tok in argv:
        tok = str(tok)
        if depth < 3 and (" " in tok or ";" in tok):         # a `sh -c "<line>"` string: judge each simple command in it
            for part in SHELL_SPLIT.split(tok):
                try:
                    words = shlex.split(part)
                except ValueError:
                    words = part.split()
                if words and is_browser_e2e(words, depth + 1):
                    return True
            continue
        if TEST_FILE.search(tok):
            continue
        name = tok.rstrip("/").rsplit("/", 1)[-1]
        if E2E_RUNNERS.match(name) or E2E_RUNNERS.match(tok) or E2E_SCRIPT.match(tok):
            return True
        if name.lower() == "e2e":                           # an e2e/ folder passed as the target dir
            return True
    return False


def run_git(root, args, env=None, timeout=120):
    try:
        res = subprocess.run(["git", "-C", root] + list(args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, universal_newlines=True, timeout=timeout,
                             env=dict(os.environ, GIT_TERMINAL_PROMPT="0", **(env or {})))
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return 1, "", str(exc) or exc.__class__.__name__
    return res.returncode, res.stdout.strip(), (res.stderr.strip().splitlines() or [""])[-1][:160]


class SecretFile(RuntimeError):
    """A secret-looking file (agent_level's rule) would be in the temp commit: nothing is pushed."""


def temp_commit(root):
    """The sha of a commit holding the whole tree of ROOT (tracked, changed and untracked, never ignored files), made
    through a temp index: the real index, HEAD and the branch are never touched. Raises RuntimeError."""
    fd, idx = tempfile.mkstemp(prefix="agent-run-index-")
    os.close(fd)
    os.remove(idx)
    who = {"GIT_INDEX_FILE": idx, "GIT_AUTHOR_NAME": "agent-run", "GIT_AUTHOR_EMAIL": "agent-run@localhost",
           "GIT_COMMITTER_NAME": "agent-run", "GIT_COMMITTER_EMAIL": "agent-run@localhost"}
    try:
        for args in (["read-tree", "HEAD"], ["add", "-A"]):
            rc, _, err = run_git(root, args, who)
            if rc:
                raise RuntimeError(err or "git %s failed" % args[0])
        import agent_level
        rc, names, err = run_git(root, ["diff", "--cached", "--name-only", "-z", "--no-renames", "--diff-filter=ACMR",
                                        "HEAD"], who)
        if rc:
            raise RuntimeError("the changed paths could not be listed (%s)" % (err or "git diff failed"))
        for path in names.split("\0"):
            if path and agent_level.secret_file(path):
                raise SecretFile(path)
        rc, tree, err = run_git(root, ["write-tree"], who)
        if rc or not tree:
            raise RuntimeError(err or "git write-tree failed")
        rc, sha, err = run_git(root, ["commit-tree", tree, "-p", "HEAD", "-m", "agent-run: temp commit of a test run"], who)
        if rc or not sha:
            raise RuntimeError(err or "git commit-tree failed")
        return sha
    finally:
        for path in (idx, idx + ".lock"):
            try:
                os.remove(path)
            except OSError:
                pass


def serial_run(root, key):
    """True when this key is one-at-a-time per machine (serial_keys in agent_repo.conf, default "tsc": the API type check)."""
    try:
        items = agent_conf.repo_conf(root)[0].get("serial_keys", "tsc")
    except Exception:
        items = "tsc"
    return any(i.strip() and i.strip() in key for i in items.split(","))


def remote_refusal(root, key, argv, flags):
    """"" when this run may go to the connected machine, else the short reason it stays here."""
    if os.environ.get("AGENT_TEST_RUN_REMOTE", "") == "0":
        return "AGENT_TEST_RUN_REMOTE=0"
    try:
        if str(agent_conf.repo_conf(root)[0].get("test_run_remote", "")).strip().lower() == "off":
            return "test_run_remote=off in agent_repo.conf"
    except Exception:
        pass
    if "--local-only" in flags:
        return "local only (--local-only)"
    if not KEY_OK.match(key):
        return "the key %r has characters a remote shell line must not carry (allowed: letters, digits, _ . : -)" % key
    url = git(root, "config", "--get", "remote.origin.url")
    never = []
    try:
        for item in str(agent_conf.get("test_run_never_remote") or "").split(","):
            if item.strip():
                if "/" in item.strip():
                    print("SETTINGS: test_run_never_remote entry '%s' has a '/': only the folder name '%s' is used"
                          % (item.strip(), os.path.basename(os.path.expanduser(item.strip()).rstrip("/"))))
                never.append(os.path.basename(os.path.expanduser(item.strip()).rstrip("/")).lower())
    except Exception:
        never = []
    if never and (os.path.basename(main_root(root)).lower() in never or repo_label(root).lower() in never):
        return "never send: this repo is in the Configure list 'Load: Repos that stay on this machine'"
    if is_browser_e2e(argv):
        return "a browser E2E run stays on this machine"
    env = machine_name()
    if not env:
        return "no other remote machines set"
    if not url:
        return "the repo has no origin to carry the temp ref"
    if not reachable(env):
        return "the machine %s missed its check (%s)" % (env, remote.check_note(env))
    return ""


def drop_temp_ref(root, ref):
    rc, _, err = run_git(root, ["push", "-q", "origin", ":" + ref], timeout=60)
    return "" if rc == 0 else err or "push failed"


def sweep_runs(env, root):
    """Remove what a killed test run of this repo from this machine left: worktrees on the machine and temp refs on
    origin whose pid (in the name) is no longer alive here. A live run of another deputy is never touched."""
    tag = "-" + host_tag(root)
    mine = ACTIVE_RUN_NAME + repo_label(root) + "-"
    for path in remote_worktrees(env):
        base = os.path.basename(path.rstrip("/"))
        if base.startswith(mine) and base.endswith(tag):
            parts = base[:-len(tag)].split("-")
            if len(parts) >= 2 and parts[-2].isdigit() and not pid_alive(parts[-2]):
                remote_cleanup(env, path, None)
    rc, out, _ = run_git(root, ["ls-remote", "origin", TEMP_REFS + "*"], timeout=60)
    for line in out.splitlines() if rc == 0 else []:
        ref = line.split("\t")[-1]
        m = re.search(r"-%s-(\d+)-\d+$" % host_tag(root), ref)
        if m and not pid_alive(m.group(1)):
            drop_temp_ref(root, ref)


def tsc_lock_path():
    return os.environ.get("AGENT_TSC_LOCK") or os.path.join(os.path.expanduser("~"), ".claude", "api-tsc.lock.d")


def read_pid(folder, name="pid"):
    try:
        with open(os.path.join(folder, name)) as fh:
            return (fh.read().split() or [""])[0]
    except OSError:
        return ""


LOCK_ASKED = []         # --lock <name> of this run: a run sent to the machine takes it there, not here
NAMED_LOCK = []         # the folder of the named lock this run holds (prompt-trap: --lock <name>)


def named_lock_path(name):
    base = os.environ.get("AGENT_LOCK_DIR") or os.path.join(os.path.expanduser("~"), ".claude", "agent-locks")
    return os.path.join(base, name + ".lock.d")


def take_named_lock(name, announce, wait_s):
    """--lock <name>: one run at a time per machine for this name. The folder <lock dir>/<name>.lock.d (AGENT_LOCK_DIR,
    default ~/.claude/agent-locks) is made by mkdir (rename of a whole folder) and holds an `owner` line "<pid> <key>";
    a dead owner's lock is taken over. False after wait_s. take_tsc_lock does the work."""
    path = named_lock_path(name)
    if take_tsc_lock(announce, wait_s, path, "owner", "lock " + name, strict=True):
        if os.path.isdir(path) and read_pid(path, "owner") == str(os.getpid()):
            NAMED_LOCK.append(path)
        return True
    return False


def drop_named_lock():
    while NAMED_LOCK:
        path = NAMED_LOCK.pop()
        if read_pid(path, "owner") == str(os.getpid()):
            shutil.rmtree(path, ignore_errors=True)


def take_tsc_lock(announce, wait_s, path=None, owner="pid", what="type check", strict=False):
    """Wait for the one-at-a-time lock folder of this machine and take it (the same folder the machine's wrapper script
    uses). A lock of a dead pid is taken over by a rename: only the run that saw the dead pid removes it. False after wait_s."""
    path, end, told = path or tsc_lock_path(), time.time() + wait_s, False
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
    except OSError:
        if strict:
            raise                       # a named lock: no run without it
        return True                     # no place for a lock: never block a run on it
    while True:
        private = "%s.n%d" % (path, os.getpid())
        try:
            shutil.rmtree(private, ignore_errors=True)
            os.mkdir(private)
            with open(os.path.join(private, owner), "w") as fh:
                fh.write(str(os.getpid()) if owner == "pid" else "%d %s\n" % (os.getpid(), time.strftime("%H:%M:%S")))
            os.rename(private, path)            # a lock folder that exists already is never empty: this fails then
            return True
        except OSError:
            shutil.rmtree(private, ignore_errors=True)
            if not os.path.isdir(path):
                if strict:
                    raise
                return True                     # no way to make a lock here: never block a run on it
        pid = read_pid(path, owner)
        try:
            young = time.time() - os.stat(path).st_mtime < 60
        except OSError:
            continue
        if (pid and not pid_alive(pid)) or (not pid and not young):
            moved = "%s.s%d" % (path, os.getpid())
            try:
                os.rename(path, moved)
            except OSError:
                continue
            if read_pid(moved, owner) == pid:
                shutil.rmtree(moved, ignore_errors=True)
            else:
                try:
                    os.rename(moved, path)
                except OSError:
                    shutil.rmtree(moved, ignore_errors=True)
            continue
        if not told:
            announce("waiting: another %s holds the lock on this machine" % what if what == "type check"
                     else "waiting: %s is held by another run on this machine" % what)
            told = True
        if time.time() >= end:
            return False
        time.sleep(1)


def drop_tsc_lock():
    path = tsc_lock_path()
    if read_pid(path) == str(os.getpid()):
        shutil.rmtree(path, ignore_errors=True)


def remote_abort():
    """A stop signal during a remote test run: the machine's worktree and terminal, then the temp ref."""
    if REMOTE:
        try:
            remote_cleanup(REMOTE.get("env", ""), REMOTE.get("path", ""), REMOTE.get("handle"))
        except Exception:
            pass
    if RUNNING:
        try:
            drop_temp_ref(RUNNING["root"], RUNNING["ref"])
        except Exception:
            pass


REFUSED, NOROOM = 4, "noroom"           # --remote-only: refused (exit 4); no room yet, ask again


def remote_only(root, gitdir, key, argv, flags, announce, wait_s):
    """--remote-only: the run goes to the connected machine and nowhere else. No room there: ask again (each try waits
    AGENT_TEST_RUN_REMOTE_WAIT_S on the machine) and say why, one line each AGENT_TEST_RUN_REMOTE_REFRESH_S (60 s);
    after wait_s (default 20 min) refuse with exit 4. Any other reason to stay here is a refusal too (exit 4)."""
    refresh = env_seconds("AGENT_TEST_RUN_REMOTE_REFRESH_S", 60)
    began, last, tries = time.time(), 0.0, 0
    env = machine_name() or "the connected machine"
    while True:
        tries += 1
        lines = []
        code = remote_testrun(root, gitdir, key, argv, flags, lines.append)
        for text in lines:              # the send lines once; the waiting line at most once per refresh
            if text.startswith("remote-only: waiting"):
                if time.time() - last >= refresh or tries == 1:
                    print("TEST RUN %s: %s" % (key, text))
                    last = time.time()
            elif tries == 1 or not text.startswith(("sending to", "runs on the machine")):
                print("TEST RUN %s: %s" % (key, text))
        sys.stdout.flush()
        if code != NOROOM:
            return code
        left = began + wait_s - time.time()
        if left <= 0:
            announce("remote-only: refused: no room on %s after %d min; nothing was run here"
                     % (env, max(1, int(round(wait_s / 60)))))
            return REFUSED
        time.sleep(max(0.05, min(env_seconds("AGENT_NIGHTLY_POLL_S", 5), left)))


def remote_testrun(root, gitdir, key, argv, flags, announce):
    """Run ARGV (a deputy's test or type-check command) on the connected machine. None: the run goes on here (one line
    said why, never silent). An int: the command's exit code there, its output printed here, its weight recorded here."""
    only = "--remote-only" in flags

    def stay(why):
        """Not remote: the old fallback runs it here (None); --remote-only refuses (REFUSED), it never runs here."""
        announce(("remote-only: refused: " if only else "runs here: ") + why)
        return REFUSED if only else None

    why = remote_refusal(root, key, argv, flags)
    if why:
        return stay(why)
    env = machine_name()
    try:
        commit = temp_commit(root)
    except SecretFile as exc:
        return stay("%s would be pushed (a secret-looking file; nothing was sent)" % exc)
    except (RuntimeError, OSError) as exc:
        return stay("the temp commit could not be made (%s)" % exc)
    safe = re.sub(r"[^A-Za-z0-9_.]", "_", key)[:40]
    ref = "%s%s-%s-%d-%d" % (TEMP_REFS, safe, host_tag(root), os.getpid(), 1)
    announce("sending to %s via temp ref %s (deleted after)" % (env, ref))
    rc, _, err = run_git(root, ["push", "-q", "origin", "%s:%s" % (commit, ref)])
    if rc:
        return stay("the temp ref push was refused (%s)" % (err or "no reason given"))
    RUNNING.update(root=root, ref=ref)
    try:
        job = {"key": key, "skip_text": "", "out": int(env_seconds("AGENT_TEST_RUN_OUT_LINES", 150)),
               "serial": serial_run(root, key), "sweep": sweep_runs, "fetch_ref": ref, "gate": True,
               "wait_s": int(env_seconds("AGENT_TEST_RUN_REMOTE_WAIT_S", 60)), "who": "the next test run",
               "lock": LOCK_ASKED[0] if LOCK_ASKED else "",
               "base": "origin/" + (production_branch(root) or "main"),
               "name": "%s%s-%d-%s-%s" % (ACTIVE_RUN_NAME, repo_label(root), os.getpid(), commit[:7], host_tag(root))}
        announce("runs on the machine %s (temp commit %s)" % (env, commit[:7]))
        cmd = " ".join(shlex.quote(a) for a in argv)
        try:
            res = remote_run(root, env, commit, cmd, job)
        except Exception as exc:
            res = {"state": "failed", "failed": ["the run broke (%s)" % exc], "note": ""}
        state = res.get("state")
        if res.get("note"):
            announce("note: " + res["note"])
        if state == "nocreate":
            return stay("no worktree on the machine %s (%s)" % (env, res["failed"][0]))
        if state == "noroom":
            reason = str((res.get("failed") or [""])[0]).partition(": ")[2] or "no reason given"
            if only:
                announce("remote-only: waiting for room on %s: %s" % (env, reason))
                return NOROOM
            return stay("no room on the machine %s (%s)" % (env, reason))
        if state in ("nofetch", "nogate"):
            return stay("%s (machine %s)" % (res["failed"][0], env))
        if state != "ok" or res.get("exit") is None:
            return stay("the run on the machine %s failed (%s)" % (env, (res.get("failed") or ["unknown"])[0]))
        kind, _, wpath = str(res.get("wrap") or "").partition(" ")
        if kind == "tree":
            announce("no installed wrapper on the machine %s: gated by the repo's own bin/agent-test-run.sh" % env)
        elif wpath:
            announce("gated on the machine by %s" % wpath)
        if LOCK_ASKED and res.get("exit") == 2 and any("usage: agent-test-run.sh" in str(l) for l in res.get("out_lines") or []):
            return stay("remote wrapper too old for --lock: update the plugin on %s" % env)
        for line in res.get("out_lines") or []:
            print(line)
        sys.stdout.flush()
        got = parse_weight(res.get("weight", ""))
        if got:
            try:
                with locked():
                    write_weight(gitdir, key, got[0], got[1], good=(res["exit"] == 0))
            except OSError:
                pass
        return res["exit"]
    finally:
        err = drop_temp_ref(root, ref)
        if err:
            announce("note: the temp ref %s was not removed (%s); the next run removes it" % (ref, err))
        RUNNING.clear()


def do_run(cwd, rerun=False):
    """The foreground run: lock, gate, command (monitored), status, misses. Exit 0 whatever the result.
    RERUN (fullrun-testonly-rerun): the same path, only the command (related_cmd on the planned files), the weight
    key and the record differ; it is planned again under the lock, from the record the lock holder left."""
    root, gitdir = main_root(cwd), common_dir(cwd)
    cmd = full_cmd(root)
    if not cmd and not rerun:
        sys.stdout.write("NIGHTLY: no full_cmd in agent_repo.conf of %s, nothing to run\n" % root)
        return 0
    mode, env = plan(root)
    if mode == "refuse":
        print(env)
        return 1
    lock = RunLock(gitdir)
    if not lock.take():
        print("NIGHTLY: already running")
        return 0
    st = read_status(gitdir) or {}
    prev = st.get("prev") if st.get("result") == "running" else st
    commit = tip_of(root)
    if not commit:                      # git could not read it: no run, and the last record stays
        if lock.fh:
            lock.fh.close()
        print("NIGHTLY: not started: git could not read the tip of the working branch (no commit or no answer); "
              "start it again")
        return 1
    job, extra = None, {}
    if rerun:
        got, why = rerun_plan(root, prev, commit)
        if not got:
            if lock.fh:
                lock.fh.close()
            print("NIGHTLY: full run needed: " + why)
            return 1
        cmd, extra = got["cmd"], got["extra"]
        if got.get("skipped"):
            print(got["skipped"])
        job = {"key": "rerun", "extra": extra, "skip_text": got["not_run"],
               "judge": lambda lines: not_run_entries(lines, got["not_run"], got["tests"]),
               "judge_remote": lambda lines: not_run_entries(lines, got["not_run"], got["tests"], matched=True)}
    elif not os.environ.get("AGENT_NIGHTLY_CMD"):
        # runner-integrity2 B4: the command of the commit the run runs, not the main checkout's working tree
        # (the remote run reads it so too); a commit without agent_repo.conf or full_cmd keeps the tree's command
        cmd = conf_at(root, commit, "full_cmd") or cmd
        cmd = left_out_env(root, prev, commit) + cmd
    base = {"started": now().strftime(FMT), "commit": commit, "finished": "", "result": "running", "failed": [],
            "last_green": (prev or {}).get("last_green", ""), "pid": os.getpid(), "prev": prev}
    base.update(extra)
    atomic_write(status_path(gitdir), json.dumps(base))
    if mode == "remote":
        done = do_remote(root, gitdir, env, commit, cmd, base, prev, full_where(root) == "either", job)
        if done is not None:
            return done
        sys.stdout.flush()
    elif env:
        print(env)                  # a run that could have gone remote says why it runs here
        sys.stdout.flush()
    wkey = "rerun" if rerun else weight_key()
    weight, measured = weight_of(gitdir, os.path.join(root, "agent_repo.conf"), "rerun" if rerun else "nightly")
    me = os.getpid()
    wt = scratch_path(gitdir, SCRATCH)
    log = os.path.join(gitdir, "agent_nightly.log")

    def on_stop(signum, frame):
        for proc in ACTIVE:
            kill_group(proc)
        try:
            drop_scratch(root, wt)
        except Exception:
            pass
        drop_reservation(me, blocking=False)
        atomic_write(status_path(gitdir), json.dumps({"started": base["started"], "commit": commit,
                                                      "finished": now().strftime(FMT), "result": "stopped",
                                                      "failed": [], "last_green": base["last_green"]}))
        os._exit(128 + signum)

    for sig in STOP_SIGNALS:
        signal.signal(sig, on_stop)
    need = weight[1] if weight else 0
    code, output = 0, ""
    try:
        wait_idle(me)                   # start only when no other test run is live on this machine
        while True:
            ok, why = wait_room(need, entry(me, need, "the nightly re-run" if rerun else "the nightly", "test", measured),
                                strict=True)
            if not ok:
                if prev:
                    atomic_write(status_path(gitdir), json.dumps(prev))
                else:
                    try:
                        os.remove(status_path(gitdir))
                    except OSError:
                        pass
                sys.stdout.write("%s\n" % why)
                return 3
            stop = None
            try:
                drop_old_scratch(root, gitdir)
                drop_scratch(root, wt)
                added = subprocess.run(["git", "-C", root, "worktree", "add", "--detach", wt, commit],
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
                if added.returncode != 0:
                    output, code = "cannot make the scratch worktree: " + added.stdout, 128
                else:
                    link_deps(root, wt)
                    link_notes = link_files(root, wt)
                    began = time.time()
                    with open(log, "wb") as out_fh:
                        for note in link_notes:
                            out_fh.write((note + "\n").encode("utf-8"))
                        out_fh.flush()
                        code, mb, stop = run_monitored(cmd, need, shell=True, cwd=wt, stdin=subprocess.DEVNULL,
                                                       stdout=out_fh, stderr=subprocess.STDOUT)
                    try:
                        with locked():
                            write_weight(gitdir, wkey, int(round(time.time() - began)), mb,
                                         good=(stop is None and code == 0), stopped=(stop is not None))
                    except OSError:
                        pass
                    with open(log, encoding="utf-8", errors="replace") as fh:
                        output = fh.read()
                    if code is not None and code < 0:
                        code = exit_code(code)
            except OSError as exc:
                output, code = str(exc), 127
            finally:
                drop_scratch(root, wt)
                drop_reservation(me)
            if stop is None:
                break
            need, measured = mb, True           # stopped over the limit: peak recorded, wait for room, run again
    finally:
        drop_scratch(root, wt)
        drop_reservation(me)
    try:
        with open(log, "w", encoding="utf-8") as fh:
            fh.write(output[-200000:])
    except OSError:
        pass
    label = "related_cmd" if rerun else "full_cmd"
    failed = [] if code == 0 else (failed_tests(output) or ["%s exit %d" % (label, code)])
    if code not in (0, 1) and not any(f.startswith(label + " exit") for f in failed):
        failed.append("%s exit %d" % (label, code))         # a signal or an early stop: the names read are not the whole list
    if job:
        failed += [n for n in job["judge"](output.splitlines()) if n not in failed]
    good = code == 0 and not failed
    stamp = now().strftime(FMT)
    final = {"started": base["started"], "commit": commit, "finished": stamp,
             "result": "green" if good else "red", "failed": failed,
             "last_green": commit if good and not overridden() else base["last_green"]}
    final.update(extra)
    if overridden():
        final.update(result="override", outcome="green" if good else "red", override=True)
    if not good and not rerun:
        try:
            record_misses(root, gitdir, prev, failed, commit, stamp)
        except Exception:
            pass
    atomic_write(status_path(gitdir), json.dumps(final))
    return 0


def sync_first(root):
    """The run lands on the tip a publish will use: origin/<production> is merged into the working branch first (the
    same function as `agent-promote.sh --sync`). A wait or a conflict is one WARN line; the nightly starts anyway."""
    try:
        wb, prod = agent_conf.working_branch(root), agent_conf.production_branch(root)
        if not wb or not prod:
            return
        import agent_promote
        agent_promote.fetch(root)
        if not git(root, "rev-parse", "--verify", "-q", "refs/remotes/origin/%s^{commit}" % prod):
            return                                # no origin or no such branch: nothing to merge
        kind, info = agent_promote.merge_production_in(root, wb, prod)
    except Exception as exc:                      # the nightly gates nothing
        print("NIGHTLY: WARN: the sync of production did not run (%s); run agent-promote.sh --sync" % exc)
        return
    if kind == "merged":
        print("NIGHTLY: origin/%s merged into %s (%s) before the run" % (prod, wb, info))
    elif kind == "conflict" or (kind == "waits" and not info.startswith("no ")):   # "no branch" / "no origin/x": nothing to sync
        print("NIGHTLY: WARN: origin/%s is not in %s, the run starts anyway: %s; run agent-promote.sh --sync" % (prod, wb, info))


def start(cwd, wait):
    root, gitdir = main_root(cwd), common_dir(cwd)
    if not full_cmd(root):
        print("NIGHTLY: no full_cmd in agent_repo.conf of %s, nothing to run" % root)
        return 0
    sync_first(root)
    if wait:
        return do_run(cwd)
    mode, line = plan(root)
    if mode == "refuse":
        print(line)
        return 1
    if running(read_status(gitdir)):
        print("NIGHTLY: already running")
        return 0
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "run"], cwd=cwd, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    if mode == "local":
        jobs = live_test_runs()
        if jobs:
            print(waiting_line(jobs, idle_cap()))       # the background run waits itself; its own output is not shown
    if mode == "local" and line:
        print(line)                 # the background run's own output is not shown: say why it runs here now
    print("NIGHTLY: started in the background")
    return 0


NOT_STORED = "no working branch stored in this clone: run agent-init.sh or start the main manager here"


def working_branch(root):
    """The working branch stored in this clone (section 34, F10): None when nothing is stored; never derived here."""
    return agent_conf.working_branch(root)


def production_branch(root):
    """The production branch of this repo (F13): the one function agent_conf.production_branch."""
    return agent_conf.production_branch(root)


orca_json = remote.orca_json       # one copy, in the transport layer (agent_remote.py)


def machines(cwd=None):
    """(paired, reachable): the names of the paired machines (`orca environment list --json` ->
    result.environments) and those that answer `orca terminal list --environment <name> --json` within 10 s."""
    data = orca_json(["environment", "list", "--json"], 30)
    rows = []
    if isinstance(data, dict):
        inner = data.get("result") if isinstance(data.get("result"), dict) else data
        rows = inner.get("environments") or []
    elif isinstance(data, list):
        rows = data
    paired = []
    for row in rows if isinstance(rows, list) else []:
        name = row.get("name") if isinstance(row, dict) else None
        if name and name not in paired:
            paired.append(str(name))
    reachable = [n for n in paired if orca_json(["terminal", "list", "--environment", n, "--json"], 10) is not None]
    return paired, reachable


def machines_cli(cwd):
    paired, reachable = machines(cwd)
    for name in reachable:
        print(name)
    down = [n for n in paired if n not in reachable]
    if down:
        print("NIGHTLY: the paired machine %s did not answer; it runs here when there is room" % ", ".join(down))
    return 0


def need_stored(root):
    """The stored working branch, or print the one refusal line and return None."""
    wb = working_branch(root)
    if not wb:
        print(NOT_STORED)
    return wb


def tip_of(root):
    """The tip of the working branch (local branch), else HEAD; "" when git could not read the branch (never HEAD's)."""
    import agent_release_bar as bar
    try:
        wb = agent_conf.working_branch(root, read=bar.reader(root))
        sha = bar.ref_sha(root, "refs/heads/" + wb) if wb else ""
    except bar.GitFailed:
        return ""
    return sha or git(root, "rev-parse", "HEAD")


def version_only(root, old, new):
    """True when two versions of plugin.json (commits old and new) differ only in the "version" value: the JSON
    and every changed line."""
    texts = [git(root, "show", "%s:.claude-plugin/plugin.json" % c) for c in (old, new)]
    try:
        a, b = json.loads(texts[0]), json.loads(texts[1])
    except ValueError:
        return False
    if not (isinstance(a, dict) and isinstance(b, dict)
            and isinstance(a.pop("version", None), str) and isinstance(b.pop("version", None), str)):
        return False
    import difflib
    changed = [l for l in difflib.ndiff(texts[0].splitlines(), texts[1].splitlines()) if l[:2] in ("- ", "+ ")]
    return a == b and all('"version"' in l for l in changed)


def released_commits(root, tip):
    """The commits a green nightly may have run on for a release: the tip of the working branch, and its parent
    when the tip only bumps the plugin version (a nightly started after the bump runs on the tip)."""
    if not tip:
        return []
    files = git(root, "diff", "--name-only", tip + "^", tip).splitlines()
    if files == [".claude-plugin/plugin.json"] and version_only(root, tip + "^", tip):
        parent = git(root, "rev-parse", tip + "^")
        return [tip] + ([parent] if parent else [])
    return [tip]


# ------------------------------------------------------------------ the test-only re-run (fullrun-testonly-rerun)

SAFE_PATH = re.compile(r"[A-Za-z0-9._/][A-Za-z0-9._/-]*")     # A-Z a-z 0-9 . _ / - and not a leading - (use fullmatch)
SCAN_MARKS = ("glob(", "glob.", "iglob(", "rglob(", "os.walk(", "walk(", "iterdir(", "listdir(", "scandir(", "readdir",
              "opendir(", "globSync(", "fast-glob", "tinyglobby", "ls-files", '"find"', "'find'", "globby(", "fdir",
              "walkSync(", "walk-sync", "opendirSync(", "addSourceFilesAtPaths(", "createProgram(", "madge(",
              "require.context(", "git grep", "`find", '"find ', "'find ", "discover(", "iter_modules(", "eslint", "ruff",
              "flake8", "pyflakes", "mypy", "compileall", "tsc ", '"tsc"', "'tsc'")


def rerun_test_file(path):
    """A test file for the re-run: a test file by name, and no setup, mock, snapshot or fixture file."""
    import agent_level
    if not agent_level.is_test_file(path):
        return False
    parts = path.split("/")
    return not ("setup" in parts[-1].lower() or any(p in ("__mocks__", "__snapshots__", "fixtures") for p in parts[:-1]))


import agent_level  # noqa: E402  (the doc lists live there, docs-only-gate)
DOC_EXT, NOT_DOC_DIRS = agent_level.DOC_EXT, agent_level.NOT_DOC_DIRS


def rerun_doc(path):
    """A document for the re-run: a markdown-like file outside every test data folder (e2e stays: QA plans live there)."""
    return agent_level.ext_of(path) in DOC_EXT and not any(p in NOT_DOC_DIRS for p in path.split("/")[:-1])


def grep_tip(root, tip, patterns):
    """The files at TIP that hold any of the plain PATTERNS (git grep -l -F, one call), or None on a git failure."""
    args = ["grep", "-l", "-z", "-I", "-F"]
    for pat in patterns:
        args += ["-e", pat]
    raw = git_raw(root, *(args + [tip, "--"]), timeout=300, codes=(0, 1))     # 1 = no file holds one
    if raw is None:
        return None
    return [h[len(tip) + 1:] for h in raw.split("\0") if h.startswith(tip + ":")]
PLUGIN_JSON = ".claude-plugin/plugin.json"


def git_raw(root, *args, timeout=120, codes=(0,)):
    """stdout of a git command exactly (NUL separated output keeps its edges), None on a failure."""
    try:
        res = subprocess.run(["git", "-C", root] + list(args), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             universal_newlines=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return res.stdout if res.returncode in codes else None


def is_ancestor(root, old, new):
    try:
        return subprocess.run(["git", "-C", root, "merge-base", "--is-ancestor", old, new], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def at_commit(root, commit, path):
    return git(root, "cat-file", "-t", "%s:%s" % (commit, path)) == "blob"


def name_status(root, old, new):
    """[(status, path)] of git diff --no-renames --name-status old new (None when git failed)."""
    raw = git_raw(root, "diff", "--no-renames", "--name-status", "-z", old, new)
    if raw is None:
        return None
    parts = raw.split("\0")
    return [(parts[i], parts[i + 1]) for i in range(0, len(parts) - 1, 2) if parts[i]]


def conf_lines(body, key):
    """Every value of KEY= in an agent_repo.conf text (a key may repeat), in file order."""
    out = []
    for line in body.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            if k.strip() == key:
                out.append(v.strip())
    return out


def skip_names(body):
    """The file names (no folder, no .py) of the all_skip_ok= lines that have a reason, as tests/run2.py reads them."""
    names = set()
    for value in conf_lines(body, "all_skip_ok"):
        entry, _, reason = value.partition(":")
        if reason.strip():
            name = os.path.basename(entry.strip())
            names.add(name[:-3] if name.endswith(".py") else name)
    return names


def not_run_entries(lines, text, planned, matched=False):
    """The `not run: <path>` entries: an output line that holds the repo's not-run TEXT and names a planned test file.
    MATCHED: the lines were already picked by the text (the connected machine's SKIP rows): judged by the path only;
    a `... and <n> more` row there (more than 200 rows) is red."""
    import agent_level
    found = []
    if not text:
        return found
    for line in lines:
        if matched and line.startswith("... and ") and "not run: too many lines" not in found:
            found.append("not run: too many lines")
            continue
        if matched or text in line:
            for path in planned:
                # the connected machine cleans its rows (@ -> "@ ", characters outside space..~ dropped): clean the path too
                shown = re.sub(r"[^ -~]", "", path).replace("@", "@ ") if matched else path
                if agent_level.is_test_file(path) and shown in line and "not run: " + path not in found:
                    found.append("not run: " + path)
    return found


def rerun_plan(root, rec, tip):
    """(plan, "") when `--rerun` may start on TIP after the last finished record REC, else (None, why). The rule and
    its six points: requirements/fullrun-testonly-rerun.md. Reads git only."""
    import agent_level
    if overridden():
        return None, "AGENT_NIGHTLY_CMD is set (a run with a command override never counts)"
    rec = rec or {}
    if rec.get("result") != "red" or rec.get("override"):
        return None, "the last finished run is not a red full run (a re-run only follows a red full run)"
    rerun = rec.get("kind") == "rerun"
    last = rec.get("commit") or ""
    if rerun:
        base, base_failed, base_finished = rec.get("base") or "", rec.get("base_failed"), rec.get("base_finished", "")
        if not base or not isinstance(base_failed, list):
            return None, "the red re-run records no base full run"
        entries = list(base_failed) + [f for f in (rec.get("failed") or []) if f not in base_failed]
    else:
        base, base_failed, base_finished = last, list(rec.get("failed") or []), rec.get("finished", "")
        entries = list(base_failed)
    if not tip or not base or git(root, "cat-file", "-t", base) != "commit" or git(root, "cat-file", "-t", last) != "commit":
        return None, "the red run's commit is not in this repo"
    # 1. the red full run is an ancestor of the tip (and the red re-run too, when it is the last record)
    for c in dict.fromkeys([base, last]):
        if not is_ancestor(root, c, tip):
            return None, "the red run's commit %s is not an ancestor of the tip %s" % (c[:7], tip[:7])
    if tip == last:
        return None, "nothing changed since the red run on %s" % last[:7]
    # 2. every change is an added or changed test file (or a version-only plugin.json)
    diff = name_status(root, base, tip)
    if diff is None:
        return None, "git could not list the changes since the red full run on %s" % base[:7]
    body = git(root, "show", "%s:agent_repo.conf" % tip)
    conf_globs = [g for g in agent_level.split_globs(",".join(conf_lines(body, "test_config"))) if g]
    changed, docs = [], []
    for status, path in diff:
        if path == PLUGIN_JSON and status == "M" and version_only(root, base, tip):
            continue
        if rerun_doc(path):                    # a document is never code (owner rule 2026-12-07)
            if agent_level.first_glob(conf_globs, path) is not None:
                return None, "%s is a test config file (test_config)" % path
            docs.append(path)
            continue
        if status not in ("A", "M"):
            return None, "%s is %s, not added or changed" % (path, {"D": "deleted", "R": "renamed", "T": "type-changed"}.get(status, "status " + status))
        if agent_level.first_glob(conf_globs, path) is not None:
            return None, "%s is a test config file (test_config)" % path
        if not rerun_test_file(path):
            return None, "%s is not a test file" % path
        if not SAFE_PATH.fullmatch(path):
            return None, "%s has a character that is not safe in a command" % path
        changed.append(path)
    def doc_patterns(paths):
        pats = []
        for path in paths:
            stem = os.path.splitext(os.path.basename(path))[0]
            for pat in (path,) + ((os.path.basename(path),) if len(stem) >= 6 else ()):
                if pat not in pats:
                    pats.append(pat)
        return pats

    def doc_readers(paths):
        """The test files at the tip that name one of the documents PATHS (path, or a long enough base name)."""
        hits = grep_tip(root, tip, doc_patterns(paths)) if paths else []
        return None if hits is None else [h for h in hits if agent_level.is_test_file(h)]

    readers = doc_readers(docs)
    if readers is None:
        return None, "git could not search the tip for the test files that read a changed document"
    fresh, fresh_readers = changed, readers
    if last != base:
        since = name_status(root, last, tip)
        fresh = [p for s_, p in (since or []) if s_ in ("A", "M") and rerun_test_file(p)]
        fresh_docs = [p for s_, p in (since or []) if rerun_doc(p)]
        fresh_readers = doc_readers([p for p in fresh_docs if p in docs])
        if fresh_readers is None:
            return None, "git could not search the tip for the test files that read a changed document"
    if not fresh and not fresh_readers:
        return None, "no test file changed since the red run on %s" % last[:7]
    # 3. every failed entry maps to a test file at the tip
    def usable(rel):
        return bool(rel) and at_commit(root, tip, rel) and rerun_test_file(rel)

    failed_files = []
    if not entries:
        return None, "the red run lists no failed test"
    for entry in entries:
        if is_note(entry):
            return None, "failed entry '%s' is a note, not a test" % entry[:80]
        rel = test_file(root, entry, lambda r: at_commit(root, tip, r))
        if not usable(rel):
            rel = ""
            for token in entry.split():
                head = token.split("::")[0]
                if head and SAFE_PATH.fullmatch(head) and usable(head):
                    rel = head
                    break
        if not rel:
            return None, "failed entry '%s' maps to no test file at the tip" % entry[:80]
        if not SAFE_PATH.fullmatch(rel):
            return None, "%s has a character that is not safe in a command" % rel
        if agent_level.first_glob(conf_globs, rel) is not None:
            return None, "%s is a test config file (test_config)" % rel
        if rel not in failed_files:
            failed_files.append(rel)
    # repo fact rerun_skip=<glob>,<glob>: files the planner ADDS that match are dropped; a failed or changed one must run
    skip_globs = [g.strip() for v in conf_lines(body, "rerun_skip") for g in v.split(",") if g.strip()]
    for rel in failed_files + changed:
        if any(fnmatch.fnmatchcase(rel, g) for g in skip_globs):
            return None, "%s matches rerun_skip but must run" % rel
    # planned files: failed, changed, guard tests, test files that name a changed test file
    planned = set(failed_files) | set(changed)
    for hit in readers:                         # a test that reads a changed document
        if agent_level.first_glob(conf_globs, hit) is not None:
            return None, "%s is a test config file (test_config)" % hit
        planned.add(hit)
    for guard in [g.strip() for v in conf_lines(body, "guard_tests") for g in v.split(",") if g.strip()]:
        if at_commit(root, tip, guard):
            planned.add(guard)                  # quoted when the command is filled, never refused for its characters
    patterns = []
    for path in changed:
        stem = os.path.splitext(os.path.basename(path))[0]
        for pat in (path, os.path.basename(path)) + ((stem,) if len(stem) >= 4 else ()):
            if pat not in patterns:
                patterns.append(pat)
    marks = [m.strip() for v in conf_lines(body, "scan_marks") for m in v.split(",") if m.strip()] or list(SCAN_MARKS)
    for what, pats in (("name a changed test file", patterns), ("scan the tree", marks)):
        hits = grep_tip(root, tip, pats) if pats else []
        if hits is None:
            return None, "git could not search the tip for the test files that %s" % what
        for hit in hits:
            if agent_level.is_test_file(hit):      # by name only: the setup/mock rule is for changed and failed files
                if agent_level.first_glob(conf_globs, hit) is not None:
                    return None, "%s is a test config file (test_config)" % hit
                planned.add(hit)
    planned = sorted(planned)
    skipped = [f for f in planned if any(fnmatch.fnmatchcase(f, g) for g in skip_globs)]
    if skipped:
        planned = [f for f in planned if f not in skipped]
    # 4. a file named in all_skip_ok skips its tests when named
    skips = skip_names(body)
    for path in planned:
        name = os.path.basename(path)
        if (name[:-3] if name.endswith(".py") else name) in skips:
            return None, "%s is in all_skip_ok: its tests run only in the full run" % path
    # 5. rerun_cmd (default related_cmd) at the tip
    related = (conf_lines(body, "rerun_cmd") or conf_lines(body, "related_cmd") or [""])[-1]
    if not related:
        return None, "related_cmd (or rerun_cmd) is not set in agent_repo.conf at the tip"
    shown = ", ".join(changed[:5]) + (" + %d more" % (len(changed) - 5) if len(changed) > 5 else "")
    what = "only test files changed"
    if docs:
        what = "only test files and documentation changed"
        note = "docs: " + ", ".join(docs[:3]) + (" + %d more" % (len(docs) - 3) if len(docs) > 3 else "")
        shown = (shown + " (%s)" % note) if shown else "(%s)" % note
    extra = {"kind": "rerun", "base": base, "base_failed": base_failed, "base_finished": base_finished, "tests": planned,
             "why": "%s since the red full run on %s: %s" % (what, base[:7], shown)}
    return {"base": base, "tests": planned, "cmd": fill(related, planned, quote=True), "extra": extra,
            "not_run": ((conf_lines(body, "related_not_run") or [""])[-1]),
            "skipped": ("rerun: skipped by rerun_skip: %d files (%s)" % (len(skipped), ", ".join(skipped[:3]))) if skipped else ""}, ""


def rerun_start(cwd, wait):
    """agent-nightly.sh --rerun [--wait]: the refusal is printed here, before anything starts."""
    root, gitdir = main_root(cwd), common_dir(cwd)
    st = read_status(gitdir)
    if running(st):
        print("NIGHTLY: already running")
        return 0
    rec = st.get("prev") if st and st.get("result") == "running" else st
    got, why = rerun_plan(root, rec, tip_of(root))
    if not got:
        print("NIGHTLY: full run needed: " + why)
        return 1
    if wait:
        return do_run(cwd, rerun=True)
    mode, line = plan(root)
    if mode == "refuse":
        print(line)
        return 1
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "run", "--rerun"], cwd=cwd, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    if mode == "local" and line:
        print(line)
    if got.get("skipped"):
        print(got["skipped"])
    print("NIGHTLY: re-run of %d test files started in the background" % len(got["tests"]))
    return 0


def start_fix(root, st):
    """The fix text of a refused release: --rerun when it would start on the tip now, else --start."""
    try:
        got, _ = rerun_plan(root, st, tip_of(root))
    except Exception:
        got = None
    if got:
        return "run %s/agent-nightly.sh --rerun (only test files and documents changed since the red full run on %s)" % (
            HERE, got["base"][:7])
    return "run %s/agent-nightly.sh --start" % HERE


# ------------------------------------------------------------------ clean merges of production (release-sync-rerun)
# Requirement: requirements/release-sync-rerun.md, "Owner rule after the outcome". Since the last green record G the tip
# needs no run when every first-parent commit down to G is a version-only plugin.json bump or a clean sync step.

REGULAR_MODES = ("100644", "100755")


def tree_entries(root, commit, paths):
    """{path: (mode, blob)} of PATHS at COMMIT (a missing path is not in it), or None when git failed."""
    found = {}
    for i in range(0, len(paths), 100):
        raw = git_raw(root, "--literal-pathspecs", "ls-tree", "-r", "-z", commit, "--", *paths[i:i + 100])
        if raw is None:
            return None
        for item in raw.split("\0"):
            if item:
                meta, _, path = item.partition("\t")
                parts = meta.split()
                if len(parts) == 3:
                    found[path] = (parts[0], parts[2])
    return found


def blob_bytes(root, sha):
    try:
        res = subprocess.run(["git", "-C", root, "cat-file", "blob", sha], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return res.stdout if res.returncode == 0 else None


def merged_bytes(root, mine, base, theirs, union):
    """git merge-file -p (--union) of three blobs: the bytes of a clean result, else None (a binary file included)."""
    texts = [blob_bytes(root, sha) if sha else b"" for sha in (mine, base, theirs)]
    if any(t is None or b"\0" in t[:8192] for t in texts):
        return None
    tmp = tempfile.mkdtemp(prefix="sync_step_")
    try:
        names = []
        for n, text in zip("mbt", texts):
            names.append(os.path.join(tmp, n))
            with open(names[-1], "wb") as fh:
                fh.write(text)
        cmd = ["git", "merge-file", "-p"] + (["--union"] if union else []) + names
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return res.stdout if res.returncode == 0 else None


def sync_union_globs(body):
    import agent_level
    values = conf_lines(body, "sync_union")
    return [g for g in agent_level.split_globs(values[-1]) if g] if values else []


def beyond_clean(short, path):
    return "merge %s changed %s beyond a clean merge (a conflict outside documents)" % (short, path)


def sync_step(root, s, prod):
    """(True, "") when commit S is a clean sync step, else (False, why). A document (agent_level.TEXT_EXT) or a path of
    the repo fact sync_union passes with any content; every other path must be what a clean merge gives."""
    import agent_level
    short = s[:7]
    parents = git(root, "rev-list", "--parents", "-n", "1", s).split()[1:]
    if len(parents) != 2:
        return False, "commit %s is not a merge of production (a commit of its own after the green run)" % short
    w, p = parents
    if not is_ancestor(root, p, "refs/remotes/origin/" + prod):
        return False, "merge %s: its second parent %s is not in origin/%s" % (short, p[:7], prod)
    bases = git(root, "merge-base", "--all", w, p).split()
    if len(bases) != 1:
        return False, "merge %s has %d merge bases (a criss-cross merge)" % (short, len(bases))
    diff = name_status(root, w, s)
    prod_diff = name_status(root, bases[0], p)
    if diff is None or prod_diff is None:
        return False, "git could not list the changes of merge %s" % short
    paths = sorted(set(path for _, path in diff) | set(path for _, path in prod_diff))
    if not paths:
        return True, ""
    ents = [tree_entries(root, c, paths) for c in (w, bases[0], p, s)]
    if any(e is None for e in ents):
        return False, "git could not read the files of merge %s" % short
    union = sync_union_globs(git(root, "show", "%s:agent_repo.conf" % w))
    for path in paths:
        if agent_level.ext_of(path) in agent_level.TEXT_EXT or agent_level.first_glob(union, path) is not None:
            continue
        wv, bv, pv, sv = [e.get(path) for e in ents]
        if wv == bv:
            ok = sv == pv                       # only production changed it (a deletion included)
        elif pv == bv or wv == pv:
            ok = sv == wv                       # only the working branch changed it, or both the same way
        else:
            ok = bool(wv and pv and sv and wv[0] == pv[0] == sv[0] and wv[0] in REGULAR_MODES
                      and (not bv or bv[0] in REGULAR_MODES))
            if ok:
                want = merged_bytes(root, wv[1], bv[1] if bv else "", pv[1], False)
                ok = want is not None and want == blob_bytes(root, sv[1])
        if not ok:
            return False, beyond_clean(short, path)
    return True, ""


def is_version_bump(root, c):
    """True when commit C only changes the version value of .claude-plugin/plugin.json (a chain step)."""
    parents = git(root, "rev-list", "--parents", "-n", "1", c).split()[1:]
    return (len(parents) == 1 and git(root, "diff", "--name-only", c + "^", c).splitlines() == [PLUGIN_JSON]
            and version_only(root, c + "^", c))


def sync_chain(root, g, t, prod):
    """(number of merges, "") when every first-parent commit from T down to G (G excluded) is a version-only bump or a
    clean sync step, else (None, why)."""
    if g == t:
        return None, "nothing changed since the green run on %s" % g[:7]
    if not is_ancestor(root, g, t):
        return None, "the green run's commit %s is not an ancestor of the tip %s" % (g[:7], t[:7])
    commits = git(root, "rev-list", "--first-parent", "%s..%s" % (g, t)).split()
    if not commits or git(root, "rev-parse", "%s^" % commits[-1]) != g:
        return None, "the green run on %s is not on the first-parent line of the tip %s" % (g[:7], t[:7])
    merges = 0
    for c in reversed(commits):
        if is_version_bump(root, c):
            continue
        ok, why = sync_step(root, c, prod)
        if not ok:
            return None, why
        merges += 1
    return merges, ""


def clean_merges_line(root, g, tip, prod):
    """(line, "") when TIP needs no run after the green record on G, else (None, why)."""
    merges, why = sync_chain(root, g, tip, prod)
    if merges is None:
        return None, why
    diff = name_status(root, g, tip)
    return "NIGHTLY: release ok: green on %s; since then only clean merges of production (%d merges, %d files)" % (
        g[:7], merges, len(diff or [])), ""


def docs_only_line(root, st, target, prod):
    """docs-only-gate (owner 2026-12-16): the line when every path changed since the last green full run (else since
    production) up to TARGET is a document or an agent file (agent_level.docs_only), else "". No full run is needed."""
    base = ""
    green = (st or {}).get("commit") if (st or {}).get("result") == "green" and not (st or {}).get("override") else ""
    if green and target and is_ancestor(root, green, target):
        base = green
    else:
        import agent_release_bar as bar
        ref = bar.prod_ref(root, prod)       # a failed read raises: no docs-only line
        base = git(root, "merge-base", ref, target) if ref else ""
    if not base or base == target:
        return ""
    diff = name_status(root, base, target)          # the net change, and every commit of its own (a revert hides one)
    raw = git_raw(root, "log", "--no-merges", "--no-renames", "--name-only", "-z", "--format=", "%s..%s" % (base, target))
    if not diff or raw is None or not agent_level.diff_docs_only(root, "%s..%s" % (base, target)) \
            or not agent_level.docs_only(p.strip("\n") for p in raw.split("\0") if p.strip("\n")):
        return ""
    line = "NIGHTLY: release ok: docs-only change (no full run needed): %d files since %s" % (len(diff), base[:7])
    return "\n".join([line] + agent_level.conf_run_key_notes(root, "%s..%s" % (base, target)))


def release_ok(cwd):
    root, gitdir = main_root(cwd), common_dir(cwd)
    import agent_release_bar         # release-changed-tests-bar: release_full_run=off (default) needs no full run
    full = agent_release_bar.full_run_on(root, warn=True)
    try:                      # each fact is read once, strictly, and that value is used for the whole check
        prod = agent_conf.production_branch(root, read=agent_release_bar.reader(root))
    except agent_release_bar.GitFailed as exc:
        print("NIGHTLY: release not ok: %s; run the check again" % exc)
        return 1
    tip = tip_of(root)
    if not full:
        ok, line = agent_release_bar.check(root, tip, prod)
        print(line)
        return 0 if ok else 1
    ok, line = agent_release_bar.batch_review(root, tip, prod)     # direct-lane-small: both paths
    if not ok:
        print(line)
        return 1
    accept = released_commits(root, tip)
    target = accept[-1] if accept else ""
    st = read_status(gitdir)
    if target:
        try:
            line = docs_only_line(root, st, target, prod)
        except Exception:
            line = ""
        if line:
            print(line)
            return 0
    fix = start_fix(root, st) if st and st.get("result") == "red" and not st.get("override") else \
        "run %s/agent-nightly.sh --start" % HERE
    if not target:
        print("NIGHTLY: release not ok: no commit to release; %s" % fix)
        return 1
    if st and st.get("result") == "override":
        print("NIGHTLY: release not ok: the last run used a command override (AGENT_NIGHTLY_CMD), not the repo's full_cmd; %s" % fix)
        return 1
    if not st or st.get("result") not in ("green", "red"):
        print("NIGHTLY: release not ok: no finished nightly; %s" % fix)
        return 1
    if st.get("commit") not in accept:
        if st.get("result") == "green" and not st.get("override"):
            try:
                line, why = clean_merges_line(root, st.get("commit") or "", accept[0], prod)
            except Exception:
                line, why = None, ""
            if line:
                print(line)
                return 0
            if "beyond a clean merge" in why:
                print("NIGHTLY: release not ok: %s: run %s/agent-nightly.sh --start" % (why, HERE))
                return 1
        print("NIGHTLY: release not ok: the last nightly ran on %s, the commit released is %s; %s"
              % (str(st.get("commit"))[:7], target[:7], fix))
        return 1
    target = st.get("commit")
    if st.get("override"):
        print("NIGHTLY: release not ok: the last run on %s used a command override (AGENT_NIGHTLY_CMD), not the repo's full_cmd; %s"
              % (target[:7], fix))
        return 1
    if st.get("result") != "green":
        failed = [f for f in st.get("failed", []) if isinstance(f, str)]
        labels = outdated_labels(st)
        loose = [f for f in failed if note_entry(f) or f not in labels]
        if failed and not loose:                # outdated-no-block: every failed test is labeled out of date, each cited, each with a todo
            print("NIGHTLY: release ok: red only by out-of-date tests on %s (%d: %s); fix them after the release"
                  % (target[:7], len(failed), "; ".join("%s -> todo %s" % (f, labels[f]["todo"]) for f in failed)))
            return 0
        if labels:
            print("NIGHTLY: release not ok: the nightly on %s is red and %d failed entries are not labeled out of date (%s); "
                  "label them with agent-nightly.sh --outdated (notes never can), or fix them, then %s"
                  % (target[:7], len(loose), ", ".join(loose[:3]), fix))
            return 1
        print("NIGHTLY: release not ok: the nightly on %s is red (%s); fix it, then %s"
              % (target[:7], ", ".join(st.get("failed", [])[:3]), fix))
        return 1
    if st.get("kind") == "rerun":
        print("NIGHTLY: release ok: green on the commit released %s (test-only re-run of %d files after the red full run on %s)"
              % (target[:7], len(st.get("tests") or []), str(st.get("base", ""))[:7]))
        return 0
    print("NIGHTLY: release ok: green on the commit released %s" % target[:7])
    return 0


def note_entry(entry):
    """A failed row that is no test name: a note can never be labeled out of date."""
    entry = str(entry)
    return is_note(entry) or entry.startswith("run2 process ") or "COUNT MISMATCH" in entry


def outdated_labels(st):
    """{entry: {"cite", "todo"}} of the labels on a status record that are well formed."""
    raw = (st or {}).get("outdated")
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if isinstance(v, dict) and v.get("cite") and v.get("todo")}


def cite_refusal(root, cite):
    """"" when CITE resolves (a commit of this repo, or requirements/<file>.md:<line> with that line), else why."""
    m = re.fullmatch(r"requirements/([A-Za-z0-9][A-Za-z0-9._-]*\.md):([0-9]+)", cite)
    if m:
        path = os.path.join(root, "requirements", m.group(1))
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                count = len(fh.read().splitlines())
        except OSError:
            return "the cite %s does not resolve: %s does not exist" % (cite, "requirements/" + m.group(1))
        if not 1 <= int(m.group(2)) <= count:
            return "the cite %s does not resolve: the file has %d lines" % (cite, count)
        return ""
    if re.fullmatch(r"[0-9a-f]{7,40}", cite):
        try:
            res = subprocess.run(["git", "-C", root, "cat-file", "-e", cite + "^{commit}"], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        except (OSError, subprocess.SubprocessError):
            res = None
        if res is not None and res.returncode == 0:
            return ""
        return "the cite %s does not resolve: no such commit in this repo" % cite
    return "the cite %s does not resolve: give a commit sha or requirements/<file>.md:<line>" % cite


def labeled_file(root, commit, entry):
    """The test file a failed ENTRY maps to at COMMIT (the entry is a run2 id, a pytest id, or a bare test path), else "".
    An allow-list: "not run: <file>", machine and wrapper errors and anything else unmapped give "" (the re-run's loose
    token search is not used, it would map "not run: tests/x.py")."""
    entry = str(entry)
    if note_entry(entry) or entry.startswith("not run"):
        return ""
    exists = lambda r: at_commit(root, commit, r)
    rel = test_file(root, entry, exists)
    if not rel and SAFE_PATH.fullmatch(entry) and exists(entry):
        rel = entry
    return rel if rel and rerun_test_file(rel) else ""


def open_todo(root, task):
    try:
        with open(os.path.join(root, "agent_todo.txt"), encoding="utf-8", errors="replace") as fh:
            return any(line.split(" | ", 1)[0].strip() == task for line in fh)
    except OSError:
        return False


def outdated(cwd, argv):
    """agent-nightly.sh --outdated "<failed entry>" --cite "<sha | requirements/<file>.md:<line>>" --todo <task>:
    label one failed entry of the LAST red run as an out-of-date test. One refusal = one line, exit 1, nothing stored."""
    entry = argv[0] if argv else ""
    opts = {}
    rest = argv[1:]
    while rest:
        if rest[0] in ("--cite", "--todo") and len(rest) > 1 and rest[0] not in opts:
            opts[rest[0]] = rest[1].strip()
            rest = rest[2:]
        else:
            sys.stderr.write('usage: agent-nightly.sh --outdated "<failed entry>" --cite "<commit sha | requirements/<file>.md:<line>>" '
                             "--todo <task>\n")
            return 2
    cite, todo = opts.get("--cite", ""), opts.get("--todo", "")
    if not entry or not cite or not todo:
        sys.stderr.write('usage: agent-nightly.sh --outdated "<failed entry>" --cite "<commit sha | requirements/<file>.md:<line>>" '
                         "--todo <task>\n")
        return 2
    root, gitdir = main_root(cwd), common_dir(cwd)
    lock = RunLock(gitdir)             # the run writers hold it: a run that finishes in between is never overwritten
    if not lock.take():
        print("NIGHTLY: outdated refused: a run is going on (or another label is being stored); try again when it is done")
        return 1
    try:
        return outdated_locked(root, gitdir, entry, cite, todo)
    finally:
        if lock.fh:
            lock.fh.close()


def outdated_locked(root, gitdir, entry, cite, todo):
    st = read_status(gitdir)
    why = ""
    if not st or st.get("result") != "red" or st.get("override"):
        why = "the last run is not red, nothing to label"
    elif entry not in [f for f in st.get("failed", []) if isinstance(f, str)]:
        why = "%s is not in the failed list of the last run (use the entry as --failures prints it)" % entry
    elif note_entry(entry):
        why = "%s is a note, not a test: notes can never be labeled out of date" % entry
    elif not labeled_file(root, st.get("commit") or "", entry):
        why = "%s maps to no test file at the run's commit %s: only a failed test can be labeled out of date" % (
            entry, str(st.get("commit"))[:7])
    elif "\n" in cite + todo + entry or " | " in cite + todo:
        why = "the cite and the todo must not hold a line break or \" | \""
    else:
        why = cite_refusal(root, cite)
        if not why and not open_todo(root, todo):
            why = "the todo %s is not an open line in agent_todo.txt (todo add the fix task first)" % todo
    if why:
        print("NIGHTLY: outdated refused: %s" % why)
        return 1
    labels = st.get("outdated") if isinstance(st.get("outdated"), dict) else {}
    labels[entry] = {"cite": cite, "todo": todo, "at": now().strftime(FMT)}
    st["outdated"] = labels
    atomic_write(status_path(gitdir), json.dumps(st))
    print("NIGHTLY: %s labeled out of date (cite %s, todo %s)" % (entry, cite, todo))
    return 0


def failures(cwd):
    """C17: one row per failing test of the last red run: <test> | <merge short> <subject> | <task> | <requirement>."""
    root, gitdir = main_root(cwd), common_dir(cwd)
    st = read_status(gitdir)
    if not st or st.get("result") != "red":
        print("NIGHTLY: no red run, no failures")
        return 0

    def on_stop(signum, frame):
        for proc in ACTIVE:
            kill_group(proc)
        for tree_root, tree in list(SCRATCH_TREES):
            try:
                drop_scratch(tree_root, tree)
            except Exception:
                pass
        drop_reservation(os.getpid(), blocking=False)
        os._exit(128 + signum)

    for sig in STOP_SIGNALS:
        signal.signal(sig, on_stop)
    green, head = st.get("last_green", ""), st.get("commit", "")
    for test in st.get("failed", []):
        merge, task, req = "-", "-", "-"
        if green and green != head and not is_note(test):
            short, subject = find_merge(root, test, green, head, gitdir)
            merge = ("%s %s" % (short, subject)).strip()
            m = re.match(r"^Merge (?:branch |pull request )?'?([^\s']+)", subject)
            if m:
                task = m.group(1)
                path = "requirements/%s.md" % task
                if git(root, "cat-file", "-t", "%s:%s" % (head, path)):
                    req = path
        row = [test, merge, task, req]
        lab = outdated_labels(st).get(test)
        if lab:
            row.append("out of date (cite %s, todo %s)" % (lab["cite"], lab["todo"]))
        print(" | ".join(row))
    return 0


def misses(cwd):
    path = os.path.join(common_dir(cwd), MISSES)
    try:
        with open(path, encoding="utf-8") as fh:
            lines = [l for l in fh.read().splitlines() if l.strip()]
    except OSError:
        lines = []
    for line in lines:
        print(line)
    print("misses: %d since %s" % (len(lines), lines[0].split(" | ")[0] if lines else "-"))
    return 0


def resume_prep(argv):
    """agent-resume.sh's four small python3 jobs in ONE start (script-speed). Flags: --gitdir <dir> (the
    git common dir the caller already knows, so numbers does not ask git again), --model <spec> (the
    claude CLI model word), --ps (the `orca worktree ps --json` answer on stdin, to rows), --watch <root>
    <plugin> (the watch start line). Always the room numbers. Output, one line per answer, tab separated:
      M <model word>        P <path> <agents> <is main> <busy>      N <exit code> <numbers text>
      W <watch line>
    A bad ps answer prints the traceback on stderr and exits 1 (the caller stops, as its own python3 did)."""
    import contextlib
    gitdir = spec = None
    ps = False
    watch = None
    i = 0
    while i < len(argv):
        if argv[i] == "--gitdir" and i + 1 < len(argv):
            gitdir = argv[i + 1]
            i += 1
        elif argv[i] == "--model" and i + 1 < len(argv):
            spec = argv[i + 1]
            i += 1
        elif argv[i] == "--ps":
            ps = True
        elif argv[i] == "--watch" and i + 2 < len(argv):
            watch = (argv[i + 1], argv[i + 2])
            i += 2
        i += 1
    out = []
    if ps:
        data = json.load(sys.stdin)
        for w in data.get("result", {}).get("worktrees", []):
            path = w.get("path", "")
            agents = w.get("agents") or []
            is_main = 1 if w.get("isMainWorktree") else 0
            busy = 0
            for a in agents:
                state = a.get("state") if isinstance(a, dict) else a
                if state in ("working", "permission"):
                    busy += 1
            out.append("P\t%s\t%d\t%d\t%d" % (path, len(agents), is_main, busy))
    if spec is not None:
        try:
            out.append("M\t" + agent_conf.cli_model(spec))
        except Exception:
            pass
    rc, text = 1, ""
    try:
        with open(os.devnull, "w") as dn, contextlib.redirect_stderr(dn):
            total, used, limit = machine()
            if used >= 0:
                jobs = live_jobs()
                reserved = sum(int(j.get("mb", 0) or 0) for j in jobs)
                text = "%d %d %d %d" % (max(0, used - trees_mb(jobs)), reserved, limit,
                                        pane_need(gitdir or common_dir(os.getcwd())))
                rc = 0
    except Exception:
        rc, text = 1, ""
    out.append("N\t%d\t%s" % (rc, text))
    if watch:
        try:
            import agent_watchfile
            line = agent_watchfile.start_line(watch[0], watch[1])
        except Exception:
            line = ""
        if line:
            out.append("W\t" + line)
    sys.stdout.write("\n".join(out) + "\n")
    return 0


def main(argv):
    cwd = os.getcwd()
    if argv and argv[0] == "resume-prep":
        return resume_prep(argv[1:])
    if os.environ.get("AGENT_ROOM_CLI") and argv and argv[0] not in ("testrun",):
        return room_main(argv, cwd)
    if argv and argv[0] == "testrun":
        return testrun(argv[1:])
    if argv and argv[0] in ("check", "reserve", "reserve-pane", "release-pane", "release", "list", "numbers", "relief", "measure-pane",
                                          "health", "sweep"):
        return room_main(argv, cwd)
    if argv and argv[0] in ("run", "--start", "--rerun", "--release-ok", "--failures", "--outdated") and not need_stored(main_root(cwd)):
        return 1
    if argv and argv[0] == "run":
        return do_run(cwd, "--rerun" in argv[1:])
    if not argv or argv[0] == "--status":
        print(status_line(read_status(common_dir(cwd))))
        if not auto_on(main_root(cwd)):
            print("NIGHTLY: the automatic nightly is off (nightly_auto is not on in agent_repo.conf; off is the default); a run starts by hand, or for a release with release_full_run=on")
        return 0
    if argv[0] == "--start":
        return start(cwd, "--wait" in argv[1:])
    if argv[0] == "--rerun":
        return rerun_start(cwd, "--wait" in argv[1:])
    if argv[0] == "--due":
        return 0 if due(cwd) else 1
    if argv[0] == "--release-ok":
        return release_ok(cwd)
    if argv[0] == "--machines":
        return machines_cli(cwd)
    if argv[0] == "--where":
        print({"local": "local", "remote": "remote", "refuse": "refused"}[plan(main_root(cwd))[0]])
        return 0
    if argv[0] == "--misses":
        return misses(cwd)
    if argv[0] == "--failures":
        return failures(cwd)
    if argv[0] == "--outdated":
        return outdated(cwd, argv[1:])
    sys.stderr.write("usage: agent-nightly.sh --start [--wait] | --rerun [--wait] | --status | --due | --release-ok | --misses | "
                     "--failures | --outdated | --where\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
