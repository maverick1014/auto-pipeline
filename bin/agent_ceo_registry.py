#!/usr/bin/env python3
"""The optional CEO: one machine registry (requirements/relay-verify.md 1, 2, 5).

  agent_ceo_registry.py hook|show     (run through agent-ceo.sh; assign / unassign are refused on the command line)
  live_ceo() -> the registry dict when its pid is alive with the same start time, else None.

Registry: $HOME/.auto-pipeline/ceo.json {"repo","session","pid","pid_start","machine","assigned","typed"}.
assign / unassign happen only in the UserPromptSubmit hook (the harness runs it in the session the owner typed in, so
the hook JSON session_id and the parent-walk claude pid belong together), and only when the newest human prompt of that
session is the typed slash command, at most 30 min old. "typed" is the uuid of that record: one typed command assigns
one pid.
"""
import glob
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agent_owner_order import (agent_typed, base_kind, command_args, command_name, config_homes,  # noqa: E402
                               content_parts, cut_pasted, local_state, machine_name, parse_ts)

MAX_AGE = 30 * 60
PREFIX = "/auto-pipeline:"
SAFE = re.compile(r"[A-Za-z0-9_-]+")


def registry_path():
    return os.path.join(os.path.expanduser("~"), ".auto-pipeline", "ceo.json")


def lstart(pid):
    try:
        env = dict(os.environ, LC_ALL="C", LC_TIME="C")   # lstart follows the locale: store and compare the C form
        r = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, timeout=5,
                           env=env)
        return r.stdout.strip()
    except Exception:
        return ""


def session_pid():
    v = os.environ.get("CLAUDE_PID", "").strip()
    if v:
        return int(v) if v.isdigit() and int(v) > 0 else None
    p = os.getppid()
    for _ in range(10):
        if p <= 1:
            break
        try:
            r = subprocess.run(["ps", "-o", "ppid=,comm=", "-p", str(p)], capture_output=True, text=True, timeout=5)
        except Exception:
            break
        parts = r.stdout.strip().split(None, 1)
        if len(parts) < 2:
            break
        if os.path.basename(parts[1].strip()) == "claude":
            return p
        if not parts[0].isdigit():
            break
        p = int(parts[0])
    return None


def read_registry():
    try:
        with open(registry_path(), "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def live_ceo():
    data = read_registry()
    if not data:
        return None
    pid, start = data.get("pid"), data.get("pid_start")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0 or not isinstance(start, str) or not start:
        return None
    return data if lstart(pid) == start else None


def write_registry(data):
    path = registry_path()
    d = os.path.dirname(path)
    os.makedirs(d, mode=0o700, exist_ok=True)
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, path)


def now_epoch():
    fake = os.environ.get("AGENT_FAKE_NOW")
    if fake:
        try:
            return time.mktime(time.strptime(fake, "%Y-%m-%d %H:%M"))
        except ValueError:
            pass
    return time.time()


def newest_prompt(path):
    """(epoch, name or None, agent_typed, uuid) of the newest human prompt in one transcript, else None."""
    best, caveat = None, False
    try:
        fh = open(path, "r", encoding="utf-8", errors="replace")
    except OSError:
        return None
    with fh:
        for raw in fh:
            try:
                obj = json.loads(raw)
            except Exception:
                continue
            if not isinstance(obj, dict) or obj.get("type") != "user":
                continue
            text, _, has_result = content_parts(obj.get("message"))
            skip, caveat = local_state(obj, text, has_result, caveat)
            if skip:
                continue
            typed_cmd = command_args(obj, has_result, text) is not None
            if base_kind(obj, has_result) is not None and not typed_cmd:
                continue
            epoch = parse_ts(obj.get("timestamp") or "")
            if epoch is None:
                continue
            cut = cut_pasted(text)
            best = (epoch, command_name(text) if typed_cmd else None, agent_typed(cut), obj.get("uuid"))
    return best


def typed_by_owner(command, sid):
    """The uuid of the newest human prompt of session sid when it is the typed /auto-pipeline:<command>, fresh, else None."""
    if not sid or not SAFE.fullmatch(sid):
        return None
    newest = None
    for home in config_homes():
        for path in glob.glob(os.path.join(glob.escape(home), "projects", "*", sid + ".jsonl")):
            cand = newest_prompt(path)
            if cand and (newest is None or cand[0] > newest[0]):
                newest = cand
    if newest is None:
        return None
    epoch, name, agent, uuid = newest
    now = now_epoch()
    if not agent and name == PREFIX + command and epoch <= now + 60 and now - epoch <= MAX_AGE:
        return uuid if isinstance(uuid, str) and uuid else ""
    return None


def git_toplevel(cwd):
    r = subprocess.run(["git", "-C", cwd, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else os.path.abspath(cwd)


def retire_role_fact(repo):
    conf = os.path.join(repo, "agent_repo.conf")
    try:
        with open(conf, "r", encoding="utf-8") as fh:
            lines = fh.readlines()
    except OSError:
        return
    keep = [l for l in lines if not re.fullmatch(r"\s*role\s*=\s*ceo\s*", l)]
    if len(keep) != len(lines):
        tmp = conf + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.writelines(keep)
        os.replace(tmp, conf)


def refuse(command):
    print("%s-ceo: only the owner's own %s%s-ceo typed in this chat assigns the CEO" % (command, PREFIX, command))
    return 1


def assign(sid, cwd):
    typed = typed_by_owner("assign-ceo", sid)
    if typed is None:
        return refuse("assign")
    pid = session_pid()
    if not pid:
        print("assign-ceo: cannot find this session's claude process")
        return 1
    repo = git_toplevel(cwd)
    old = read_registry() or {}
    if typed and old.get("typed") == typed and old.get("pid") != pid:
        return refuse("assign")
    same = old.get("session") == sid and old.get("repo") == repo
    data = {"repo": repo, "session": sid, "pid": pid, "pid_start": lstart(pid), "machine": machine_name(),
            "assigned": old.get("assigned") if same and old.get("assigned") else time.strftime("%Y-%m-%d %H:%M"),
            "typed": typed}
    write_registry(data)
    retire_role_fact(repo)
    tail = "%s (session %s, pid %s)" % (repo, sid, pid)
    if same:
        print("CEO already assigned: " + tail)
    elif old.get("repo") and old.get("repo") != repo:
        print("CEO moved from %s to %s" % (old["repo"], repo))
        print("CEO assigned: " + tail)
    else:
        print("CEO assigned: " + tail)
    return 0


def unassign(sid):
    if typed_by_owner("unassign-ceo", sid) is None:
        return refuse("unassign")
    old = read_registry()
    if not os.path.exists(registry_path()):
        print("no CEO registered")
        return 0
    try:
        os.remove(registry_path())
    except OSError:
        pass
    print("CEO unassigned: %s" % ((old or {}).get("repo") or "-"))
    return 0


def show():
    d = read_registry()
    if not d:
        print("no CEO registered")
        return 0
    pid = d.get("pid")
    alive = isinstance(pid, int) and bool(d.get("pid_start")) and lstart(pid) == d.get("pid_start")
    print("CEO: %s · session %s · pid %s %s · assigned %s"
          % (d.get("repo"), d.get("session"), pid, "live" if alive else "gone", d.get("assigned")))
    return 0


NOT_HOOK = "assign-ceo: runs only from the owner's typed /auto-pipeline:assign-ceo (the prompt hook)"


def hook():
    """The UserPromptSubmit hook: stdin is the hook JSON. Any prompt but the two typed commands: silent, exit 0."""
    try:
        data = json.loads(sys.stdin.read())
    except Exception:
        return 0
    if not isinstance(data, dict) or not isinstance(data.get("prompt"), str):
        return 0
    prompt = data["prompt"].strip()
    if prompt not in (PREFIX + "assign-ceo", PREFIX + "unassign-ceo"):
        return 0
    sid = data.get("session_id")
    sid = sid if isinstance(sid, str) else ""
    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) and data.get("cwd") else os.getcwd()
    if prompt == PREFIX + "assign-ceo":
        return assign(sid, cwd)
    return unassign(sid)


def main(argv):
    cmd = argv[0] if argv else ""
    if cmd == "hook":
        return hook()
    if cmd in ("assign", "unassign"):
        print(NOT_HOOK)
        return 1
    if cmd == "show":
        return show()
    sys.stderr.write("usage: agent-ceo.sh show (assign and unassign run only from the prompt hook)\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
