#!/usr/bin/env python3
"""agent_estimate_train.py: the estimator's daily training (agent-file.sh estimate-train).

Once per calendar day and machine (a stamp file in the git common dir holds the date), only in the night window
00:00-06:00 local time, from the first trigger inside it (agent-start.sh, the housekeep pass of the watch). Outside the
window a trigger does nothing (a missed night is no training that day). `--force` ignores the window and the stamp.
`todo add` and `todo done` never train.

    agent_estimate_train.py <git common dir> <project root> <today YYYY-MM-DD> [--force]

Skipped with one line (also in <git dir>/agent_estimate.log) when agent-room.sh check says no room; then no stamp is
written, so the next trigger of the day may still train. The run is `agent-file.sh estimate-train-run` at nice 19, in
its own process group, killed at the time limit (AGENT_ESTIMATE_TRAIN_LIMIT_S, default 1200). The stamp is written
before the run, so a run that hangs or is killed still counts as the day's run. Nothing stays running.
Test hooks: AGENT_ESTIMATE_TRAIN_CMD (a shell command replaces the run), AGENT_ESTIMATE_TRAIN_LIMIT_S.
"""

import os
import signal
import subprocess
import sys
import datetime
import time

HERE = os.path.dirname(os.path.abspath(__file__))
STAMP = "agent_estimate_train.stamp"
LOCK = "agent_estimate_train.lock"
LOG = "agent_estimate.log"
NEED_MB = 300
LIMIT_S = 1200
WINDOW_END_H = 6      # the night window is 00:00 to this hour, local time


def say(gitdir, line):
    print(line)
    try:
        with open(os.path.join(gitdir, LOG), "a") as fh:
            fh.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), line))
    except OSError:
        pass


def hour_now():
    """The local hour; AGENT_FAKE_NOW ("YYYY-MM-DD HH:MM") for tests."""
    try:
        if os.environ.get("AGENT_TESTING") != "1":
            raise ValueError("a test clock only under AGENT_TESTING=1")
        return datetime.datetime.strptime(os.environ.get("AGENT_FAKE_NOW", "").strip(), "%Y-%m-%d %H:%M").hour
    except ValueError:
        return datetime.datetime.now().hour


def stamped(gitdir):
    try:
        with open(os.path.join(gitdir, STAMP)) as fh:
            return fh.read().strip()
    except OSError:
        return ""


def pid_alive(pid):
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except (OSError, ValueError):
        return True
    return True


def read_owner(path):
    try:
        with open(path) as fh:
            return fh.read().strip()
    except OSError:
        return ""


def release_lock(gitdir):
    """Removes the lock only while it still holds this process's pid."""
    path = os.path.join(gitdir, LOCK)
    if read_owner(path) != str(os.getpid()):
        return
    try:
        os.remove(path)
    except OSError:
        pass


def take_lock(gitdir):
    """Takes the lock while holding a flock on a guard file (never removed, released at once when the process dies),
    so the check of a dead lock, its removal and the new creation are one step for all takers. True when this
    process holds the lock."""
    guard = None
    try:
        import fcntl
        guard = os.open(os.path.join(gitdir, LOCK + ".guard"), os.O_CREAT | os.O_RDWR)
        fcntl.flock(guard, fcntl.LOCK_EX)
    except (ImportError, OSError):
        pass                                             # no flock here: the O_EXCL creation below still decides
    try:
        return take_lock_unguarded(gitdir)
    finally:
        if guard is not None:
            os.close(guard)


def take_lock_unguarded(gitdir):
    """A lock file holding the owner's pid, created atomically (O_CREAT|O_EXCL), so two trainings never run at once.
    A lock of a dead pid is renamed to a unique name (one taker wins) and the creation is tried once more.
    True when this process holds it."""
    path = os.path.join(gitdir, LOCK)
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            owner = read_owner(path)
            if owner and pid_alive(owner):
                return False
            if not owner:                                # created a moment ago, the pid not yet written: a live taker
                try:
                    if time.time() - os.path.getmtime(path) < 10:
                        return False
                except OSError:
                    continue
            stale = "%s.stale.%d.%d" % (path, os.getpid(), time.time_ns())
            try:
                os.rename(path, stale)                   # one taker wins this rename of the dead lock
            except OSError:
                continue                                 # another taker moved it first: look again
            if read_owner(stale) != owner:               # it was a fresh lock of another taker: give it back, no overwrite
                try:
                    os.link(stale, path)
                except OSError:
                    pass
                try:
                    os.remove(stale)
                except OSError:
                    pass
                return False
            try:
                os.remove(stale)
            except OSError:
                pass
            continue
        except OSError:
            return True                                  # cannot lock (read-only dir): do not block the training
        with os.fdopen(fd, "w") as fh:
            fh.write("%d\n" % os.getpid())
        return True
    return False


def has_room():
    room = os.path.join(HERE, "agent-room.sh")
    if not os.path.isfile(room):
        return True, ""
    try:
        res = subprocess.run([room, "check", str(NEED_MB)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, universal_newlines=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return False, "ROOM: no: the check did not answer"
    return res.returncode == 0, (res.stdout.strip().splitlines() or [""])[0]


def limit_s():
    try:
        return max(1, float(os.environ.get("AGENT_ESTIMATE_TRAIN_LIMIT_S", "") or LIMIT_S))
    except ValueError:
        return LIMIT_S


def run_limited(cmd, cwd, limit):
    """Runs cmd in its own process group; kills the group at the limit. Returns (rc, killed)."""
    try:
        proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, universal_newlines=True, start_new_session=True)
    except OSError as exc:
        return 1, str(exc)
    try:
        out, _ = proc.communicate(timeout=limit)
        return proc.returncode, out
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            proc.communicate(timeout=10)
        except Exception:
            pass
        return None, ""


def main(argv):
    if len(argv) < 3:
        sys.stderr.write("usage: agent_estimate_train.py <git dir> <root> <today> [--force]\n")
        return 2
    gitdir, root, today = argv[0], argv[1], argv[2]
    force = "--force" in argv[3:]
    if not force and hour_now() >= WINDOW_END_H:
        return 0                                         # outside 00:00-06:00: nothing, a missed night is no training
    if not force and stamped(gitdir) == today:
        return 0                                         # trained today on this machine: nothing
    if not take_lock(gitdir):
        say(gitdir, "estimate train: skipped, another training is running")
        return 0
    try:
        return train(gitdir, root, today)
    finally:
        release_lock(gitdir)


def train(gitdir, root, today):
    ok, why = has_room()
    if not ok:
        say(gitdir, "estimate train: skipped, no room (%s)" % why)
        return 0
    try:
        with open(os.path.join(gitdir, STAMP), "w") as fh:
            fh.write(today + "\n")
    except OSError:
        pass
    custom = os.environ.get("AGENT_ESTIMATE_TRAIN_CMD", "")
    if custom:
        cmd = ["nice", "-n", "19", "sh", "-c", custom]
    else:
        cmd = ["nice", "-n", "19", os.path.join(HERE, "agent-file.sh"), "estimate-train-run"]
    limit = limit_s()
    rc, out = run_limited(cmd, root, limit)
    if rc is None:
        say(gitdir, "estimate train: killed after %d s (time limit)" % limit)
        return 0
    for line in out.splitlines():
        say(gitdir, line)
    if rc != 0:
        say(gitdir, "estimate train: failed (exit %d)" % rc)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
