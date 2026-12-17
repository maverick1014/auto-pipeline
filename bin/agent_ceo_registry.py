#!/usr/bin/env python3
"""The optional CEO: one machine registry (requirements/relay-verify.md 1, 2, 5).

  agent_ceo_registry.py hook|pretool|show     (run through agent-ceo.sh; assign / unassign are refused on the command line)
  live_ceo() -> the registry dict when its pid is alive with the same start time, else None.

Registry: $HOME/.auto-pipeline/ceo.json {"repo","session","pid","pid_start","machine","assigned","typed"}.
assign / unassign happen only in the UserPromptSubmit hook (the harness runs it in the session the owner typed in, so
the hook JSON session_id and the parent-walk claude pid belong together) or by the fallback claim (PreToolUse on the
skill's show, below), and only for a typed slash command record
of that session, at most 30 min old. "typed" is the uuid of that record: one typed command assigns one pid.

The typed record is a user record (not meta, not a sidechain, no tool result, userType external, origin human or
absent, promptSource absent / typed / queued) whose text is only command tags: command-message + command-name (the
shape Claude Code writes for a no-arg skill command) or all three tags with empty command-args. Not agent-typed.
With a hook JSON prompt_id the record is the one whose promptId is that id; without one, the newest human prompt.

Timing: Claude Code runs the hook BEFORE it writes the typed prompt's record. When the record is not there yet the
hook computes the claude pid, starts a detached waiter (private subcommand _wait, payload in env
AGENT_CEO_PAYLOAD) that polls the transcript every 0.2 s for AGENT_CEO_WAIT_SECS (default 20), runs the same checks,
and acts. Every outcome appends a dated line to $HOME/.auto-pipeline/ceo.log (last 50 kept); show prints
"last attempt: <last line>" under "no CEO registered".

Resume (ceo-survives-resume): agent-start.sh (SessionStart, source resume, before the CEO state is read) runs `resume`. A resumed session whose
hook-payload session_id is the registered CEO session and whose registered pid is dead re-binds pid and pid_start (and the
history list when the registry has one); a new session id never; a live registered pid is refused. No argument is read.

Fallback (ceo-claim-fallback): in a long-lived session the prompt hook has been seen never to reach python (no ceo.log).
So the PreToolUse hook (pretool, matcher Bash) on `agent-ceo.sh show` makes the same claim: the newest human prompt of
the session must be the owner's fresh typed assign / unassign record (same checks, so an agent cannot forge it: only a
transcript record counts and the newest prompt must be the command), and the registry must not have been written after
that record (then it was handled, or a later assign superseded it). Same pid and typed uuid: no-op. Always exit 0, no
stdout, never blocks the tool call. Each typed record acts once: its uuid goes to $HOME/.auto-pipeline/ceo.used (last 200),
and act() refuses a used uuid (except the same-pid already-assigned no-op); the mtime rule is the second guard. agent-ceo.sh hook also traces "prompt hook called" and python crashes in ceo.log.
"""
import glob
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agent_owner_order import (COMMAND_TAG, agent_typed, base_kind, command_name, config_homes,  # noqa: E402
                               content_parts, cut_pasted, flag, local_state, machine_name, parse_ts)

MAX_AGE = 30 * 60
LOG_KEEP = 50
USED_KEEP = 200
CHECKING = "%s-ceo: checking your typed command; agent-ceo.sh show confirms in a few seconds"
PREFIX = "/auto-pipeline:"
SAFE = re.compile(r"[A-Za-z0-9_-]+")


def registry_path():
    return os.path.join(os.path.expanduser("~"), ".auto-pipeline", "ceo.json")


def log_path():
    return os.path.join(os.path.expanduser("~"), ".auto-pipeline", "ceo.log")


def log(text):
    """Append one dated line to ceo.log (last LOG_KEEP kept). Never raises: the log must not break the hook."""
    try:
        path = log_path()
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                lines = fh.read().splitlines()
        except OSError:
            lines = []
        lines.append("%s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), " ".join(text.split())))
        tmp = "%s.tmp.%d" % (path, os.getpid())
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines[-LOG_KEEP:]) + "\n")
        os.replace(tmp, path)
    except Exception:
        pass


def last_log_line():
    try:
        with open(log_path(), "r", encoding="utf-8", errors="replace") as fh:
            lines = [l for l in fh.read().splitlines() if l.strip()]
    except OSError:
        return ""
    return lines[-1] if lines else ""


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


def typed_command(obj, has_result, text):
    """The command name ("/auto-pipeline:assign-ceo") of a typed slash command record, else None.

    Exact shape only (see the module docstring): the CEO-local twin of agent_owner_order.command_args, which also
    takes the two-tag form Claude Code writes for a no-arg skill command."""
    if (obj.get("type") != "user" or flag(obj, "isMeta") or flag(obj, "isSidechain") or has_result
            or "toolUseResult" in obj or obj.get("userType") != "external"):
        return None
    origin = obj.get("origin")
    if "origin" in obj and not (isinstance(origin, dict) and origin.get("kind") == "human"):
        return None
    if "promptSource" in obj and obj.get("promptSource") not in ("typed", "queued"):
        return None
    rest, found, pos = text.strip(), {}, 0
    while pos < len(rest):
        m = COMMAND_TAG.match(rest, pos)
        if not m or m.group(1) in found:
            return None
        found[m.group(1)] = m.group(2)
        pos = m.end()
    if "command-name" not in found or "command-message" not in found:
        return None
    if found.get("command-args", "").strip():
        return None
    return found["command-name"].strip()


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
            typed_cmd = typed_command(obj, has_result, text) is not None
            if base_kind(obj, has_result) is not None and not typed_cmd:
                continue
            epoch = parse_ts(obj.get("timestamp") or "")
            if epoch is None:
                continue
            cut = cut_pasted(text)
            best = (epoch, command_name(text) if typed_cmd else None, agent_typed(cut), obj.get("uuid"))
    return best


def newest_of_session(sid):
    """The newest human prompt (epoch, name or None, agent_typed, uuid) of session sid over every config home, else None."""
    if not sid or not SAFE.fullmatch(sid):
        return None
    newest = None
    for home in config_homes():
        for path in glob.glob(os.path.join(glob.escape(home), "projects", "*", sid + ".jsonl")):
            cand = newest_prompt(path)
            if cand and (newest is None or cand[0] > newest[0]):
                newest = cand
    return newest


def fresh(epoch):
    now = now_epoch()
    return epoch <= now + 60 and now - epoch <= MAX_AGE


def typed_by_owner(command, sid):
    """The uuid of the newest human prompt of session sid when it is the typed /auto-pipeline:<command>, fresh, else None."""
    newest = newest_of_session(sid)
    if newest is None:
        return None
    epoch, name, agent, uuid = newest
    if not agent and name == PREFIX + command and fresh(epoch):
        return uuid if isinstance(uuid, str) and uuid else ""
    return None


def by_prompt_id(command, sid, prompt_id):
    """("ok", uuid) | ("bad", reason) | ("soft", reason) | ("none", ""): the record whose promptId is PROMPT_ID in session SID."""
    if not sid or not SAFE.fullmatch(sid):
        return "none", ""
    reason, soft, now = "", "", now_epoch()
    for home in config_homes():
        for path in glob.glob(os.path.join(glob.escape(home), "projects", "*", sid + ".jsonl")):
            try:
                fh = open(path, "r", encoding="utf-8", errors="replace")
            except OSError:
                continue
            with fh:
                for raw in fh:
                    if prompt_id not in raw:
                        continue
                    try:
                        obj = json.loads(raw)
                    except Exception:
                        continue
                    if not isinstance(obj, dict) or obj.get("type") != "user" or obj.get("promptId") != prompt_id:
                        continue
                    text, _, has_result = content_parts(obj.get("message"))
                    name = typed_command(obj, has_result, text)
                    epoch = parse_ts(obj.get("timestamp") or "")
                    if name is None:
                        soft = "the record with this promptId is not a typed command"
                    elif name != PREFIX + command:
                        reason = "the typed command is %s, not %s%s" % (name, PREFIX, command)
                    elif agent_typed(cut_pasted(text)):
                        reason = "the prompt is agent-typed"
                    elif epoch is None or epoch > now + 60 or now - epoch > MAX_AGE:
                        reason = "the typed command is not fresh (over 30 min old or in the future)"
                    else:
                        uuid = obj.get("uuid")
                        return "ok", (uuid if isinstance(uuid, str) and uuid else "")
    if reason:
        return "bad", reason
    return ("soft", soft) if soft else ("none", "")


def locate(command, sid, prompt_id):
    """("ok", typed uuid) | ("bad", reason) | ("soft", reason: not a typed command, the waiter keeps waiting) |
    ("none", "") for the typed command of this hook call."""
    if prompt_id:
        return by_prompt_id(command, sid, prompt_id)
    typed = typed_by_owner(command, sid)
    if typed is None:
        return "bad", "the newest prompt of this session is not the typed %s%s" % (PREFIX, command)
    return "ok", typed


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


def refuse(command, reason="", out=True):
    msg = "%s-ceo: only the owner's own %s%s-ceo typed in this chat assigns the CEO" % (command, PREFIX, command)
    log("%s-ceo: refused: %s" % (command, reason or "no typed command found"))
    if out:
        print(msg)
    return 1


def assign(sid, cwd, typed, pid, out=True):
    """Assign this claude pid as the CEO; TYPED is the uuid of the owner's typed record (already checked)."""
    def say(text):
        if out:
            print(text)
    if not pid:
        log("assign-ceo: refused: cannot find this session's claude process")
        say("assign-ceo: cannot find this session's claude process")
        return 1
    repo = git_toplevel(cwd)
    old = read_registry() or {}
    if typed and old.get("typed") == typed and old.get("pid") != pid:
        return refuse("assign", "this typed command already assigned another pid", out)
    same = old.get("session") == sid and old.get("repo") == repo
    data = {"repo": repo, "session": sid, "pid": pid, "pid_start": lstart(pid), "machine": machine_name(),
            "assigned": old.get("assigned") if same and old.get("assigned") else time.strftime("%Y-%m-%d %H:%M"),
            "typed": typed}
    write_registry(data)
    retire_role_fact(repo)
    tail = "%s (session %s, pid %s)" % (repo, sid, pid)
    if same:
        log("assign-ceo: already assigned: " + tail)
        say("CEO already assigned: " + tail)
        say(watch_hint())
    elif old.get("repo") and old.get("repo") != repo:
        log("assign-ceo: moved from %s to %s" % (old["repo"], tail))
        say("CEO moved from %s to %s" % (old["repo"], repo))
        say("CEO assigned: " + tail)
        say(watch_hint())
    else:
        log("assign-ceo: assigned: " + tail)
        say("CEO assigned: " + tail)
        say(watch_hint())
    return 0


def watch_hint():
    return ("CEO WATCH: run now with Bash run_in_background: %s (no LLM call; it exits on an event with one line each; "
            "handle them, then run it again; if it says a watch is already running for you, you are covered)" % os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-ceo-watch.sh"))


def unassign(out=True):
    old = read_registry()
    if not os.path.exists(registry_path()):
        log("unassign-ceo: no CEO was registered")
        if out:
            print("no CEO registered")
        return 0
    try:
        os.remove(registry_path())
    except OSError:
        pass
    log("unassign-ceo: unassigned: %s" % ((old or {}).get("repo") or "-"))
    if out:
        print("CEO unassigned: %s" % ((old or {}).get("repo") or "-"))
    return 0


def last_attempt():
    last = last_log_line()
    if last:
        print("last attempt: " + last)


def show():
    d = read_registry()
    if not d:
        print("no CEO registered")
        last_attempt()
        return 0
    pid = d.get("pid")
    alive = isinstance(pid, int) and bool(d.get("pid_start")) and lstart(pid) == d.get("pid_start")
    print("CEO: %s · session %s · pid %s %s · assigned %s"
          % (d.get("repo"), d.get("session"), pid, "live" if alive else "gone", d.get("assigned")))
    last_attempt()
    return 0


NOT_HOOK = "assign-ceo: runs only from the owner's typed /auto-pipeline:assign-ceo (the prompt hook or the fallback claim on the skill's show)"


def used_path():
    return os.path.join(os.path.expanduser("~"), ".auto-pipeline", "ceo.used")


def used_uuids():
    try:
        with open(used_path(), "r", encoding="utf-8", errors="replace") as fh:
            return [l.strip() for l in fh.read().splitlines() if l.strip()]
    except OSError:
        return []


def mark_used(typed):
    """Remember the typed record uuid that was acted on (last USED_KEEP). Never raises."""
    if not typed:
        return
    try:
        path = used_path()
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        lines = [u for u in used_uuids() if u != typed] + [typed]
        tmp = "%s.tmp.%d" % (path, os.getpid())
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines[-USED_KEEP:]) + "\n")
        os.replace(tmp, path)
    except Exception:
        pass


def reusable(command, typed, pid):
    """False when this typed record was already acted on, except the same-pid "already assigned" no-op."""
    if not typed or typed not in used_uuids():
        return True
    old = read_registry() or {}
    return command == "assign" and old.get("typed") == typed and old.get("pid") == pid


def act(command, sid, cwd, typed, pid, out=True):
    """Every typed record acts once (ceo.used); the mtime rule in pretool is a second guard."""
    if not reusable(command, typed, pid):
        if command == "unassign" and not os.path.exists(registry_path()):    # another path already did exactly this
            log("unassign-ceo: already handled (%s)" % typed[:8])
            if out:
                print("no CEO registered")
            return 0
        return refuse(command, "this typed record (%s) was already used" % typed[:8], out)
    rc = assign(sid, cwd, typed, pid, out) if command == "assign" else unassign(out)
    if rc == 0:
        mark_used(typed)
    return rc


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
    command = prompt[len(PREFIX):-len("-ceo")]
    sid = data.get("session_id")
    sid = sid if isinstance(sid, str) else ""
    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) and data.get("cwd") else os.getcwd()
    pid_id = data.get("prompt_id")
    pid_id = pid_id if isinstance(pid_id, str) and SAFE.fullmatch(pid_id) else ""
    status, val = locate(command + "-ceo", sid, pid_id)
    if status == "ok":
        return act(command, sid, cwd, val, session_pid())
    if status in ("bad", "soft") or not pid_id:
        return refuse(command, val)
    pid = session_pid()          # the parent walk breaks once the waiter is detached: take it now
    if command == "assign" and not pid:
        return assign(sid, cwd, "", None)
    payload = {"sid": sid, "cwd": cwd, "command": command, "prompt_id": pid_id, "pid": pid}
    try:
        subprocess.Popen([sys.executable, "-B", os.path.abspath(__file__), "_wait"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
                         env=dict(os.environ, AGENT_CEO_PAYLOAD=json.dumps(payload)))
    except Exception as exc:
        log("%s-ceo: refused: cannot start the waiter (%s)" % (command, exc))
        print("%s-ceo: cannot start the waiter" % command)
        return 1
    log("%s-ceo: waiting for the typed record (prompt_id %s)" % (command, pid_id[:8]))
    print(CHECKING % command)
    return 0


def runs_show(command):
    """True when the Bash command line runs agent-ceo.sh show."""
    import shlex
    try:
        lex = shlex.shlex(command, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        words = list(lex)
    except ValueError:
        words = command.split()
    for k, w in enumerate(words[:-1]):
        if os.path.basename(w) == "agent-ceo.sh" and words[k + 1] == "show":
            return True
    return False


def log_once(text):
    """log() unless the last log line already says it (a stale command stays the newest prompt for a while)."""
    last = last_log_line()
    if not last.endswith(" " + " ".join(text.split())):
        log(text)


def pretool():
    """The PreToolUse hook on `agent-ceo.sh show`: the fallback claim when the prompt hook never ran. stdin is the hook
    JSON. Never blocks the tool call: always exit 0, no stdout. Acts only when the newest human prompt of the session
    is the owner's fresh typed assign / unassign record that no later registry write has handled yet."""
    try:
        data = json.loads(sys.stdin.read())
        if (not isinstance(data, dict) or data.get("tool_name") != "Bash"
                or not isinstance(data.get("tool_input"), dict)
                or not isinstance(data["tool_input"].get("command"), str)
                or not runs_show(data["tool_input"]["command"])):
            return 0
        sid = data.get("session_id")
        sid = sid if isinstance(sid, str) else ""
        cwd = data.get("cwd") if isinstance(data.get("cwd"), str) and data.get("cwd") else os.getcwd()
        newest = newest_of_session(sid)
        if newest is None:
            return 0
        epoch, name, agent, uuid = newest
        if agent or name not in (PREFIX + "assign-ceo", PREFIX + "unassign-ceo"):
            return 0
        command = name[len(PREFIX):-len("-ceo")]
        uuid = uuid if isinstance(uuid, str) else ""
        if not fresh(epoch):
            log_once("%s-ceo: claim: refused: the typed command is not fresh (over 30 min old or in the future) (%s)"
                     % (command, uuid[:8]))
            return 0
        try:
            handled = os.path.getmtime(registry_path()) >= epoch     # a registry write after the record handled it
        except OSError:
            handled = False
        if command == "unassign" and not os.path.exists(registry_path()):
            return 0
        if not reusable(command, uuid, session_pid() if command == "assign" else None):
            log_once("%s-ceo: claim: refused: this typed record (%s) was already used" % (command, uuid[:8]))
            return 0
        if command == "unassign":
            if handled or not os.path.exists(registry_path()):
                return 0
        else:
            old = read_registry() or {}
            pid = session_pid()
            if handled or (uuid and old.get("typed") == uuid and old.get("pid") == pid):
                return 0
        log("%s-ceo: claim: the prompt hook did not act; claiming from the typed record %s" % (command, uuid[:8]))
        act(command, sid, cwd, uuid, session_pid() if command == "assign" else None, out=False)
    except Exception as exc:
        log("claim: failed: %s" % exc)
    return 0


def wait_secs():
    try:
        return max(0.0, float(os.environ.get("AGENT_CEO_WAIT_SECS", "20")))
    except ValueError:
        return 20.0


def waiter():
    """The detached waiter: poll the transcript for the typed record, then run the same act as the hook."""
    try:
        p = json.loads(os.environ.get("AGENT_CEO_PAYLOAD", ""))
        command, sid, cwd, pid_id, pid = p["command"], p["sid"], p["cwd"], p["prompt_id"], p["pid"]
        if command not in ("assign", "unassign") or not isinstance(pid_id, str) or not SAFE.fullmatch(pid_id):
            raise ValueError("bad payload")
    except Exception:
        log("ceo waiter: refused: no valid payload")
        return 1
    end = time.monotonic() + wait_secs()
    soft = "the typed command never reached the transcript"
    try:
        while True:
            status, val = locate(command + "-ceo", sid, pid_id)
            if status == "ok":
                return act(command, sid, cwd, val, pid if isinstance(pid, int) else None, out=False)
            if status == "bad":
                return refuse(command, val, out=False)
            if status == "soft":
                soft = val
            if time.monotonic() >= end:
                log("%s-ceo: timeout: %s" % (command, soft))
                return 1
            time.sleep(0.2)
    except Exception as exc:
        log("%s-ceo: failed: %s" % (command, exc))
        return 1


def claude_ancestor(pid):
    """True when a parent of process PID, up the chain, is a claude process (an agent launched this one)."""
    p = pid
    for _ in range(30):
        try:
            r = subprocess.run(["ps", "-o", "ppid=", "-p", str(p)], capture_output=True, text=True, timeout=5)
            parent = r.stdout.strip()
            if not parent.isdigit() or int(parent) <= 1:
                return False
            p = int(parent)
            r = subprocess.run(["ps", "-o", "comm=", "-p", str(p)], capture_output=True, text=True, timeout=5)
        except Exception:
            return False
        if os.path.basename(r.stdout.strip()) == "claude":
            return True
    return False


def resume():
    """Run by agent-start.sh on a resume SessionStart (stdin the hook JSON): re-bind the registry to this claude pid when a
    resumed session is the registered CEO session and the registered pid is dead. The session id comes only from the
    hook payload (stdin; a command-line argument is refused and the guard blocks an agent's call), the pid from the
    parent walk. A different session id, an unreadable registry: silent. A live registered pid: refused, one line."""
    try:
        data = json.loads(sys.stdin.read())
    except Exception:
        return 0
    if not isinstance(data, dict) or data.get("source") != "resume":
        return 0
    sid = data.get("session_id")
    old = read_registry()
    if not isinstance(sid, str) or not sid or not old or old.get("session") != sid:
        return 0
    env_sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "").strip()
    if env_sid and env_sid != sid:      # a payload piped in by a session that is not the resumed one
        log("resume: refused: the payload session is not this process's session")
        return 0
    pid = session_pid()
    if pid and claude_ancestor(pid):
        log("resume: refused: a claude process started this session (session %s)" % sid[:8])
        print("CEO not re-bound: this session was started by another agent")
        return 1
    oldpid, oldstart = old.get("pid"), old.get("pid_start")
    if isinstance(oldpid, int) and not isinstance(oldpid, bool) and isinstance(oldstart, str) and oldstart \
            and lstart(oldpid) == oldstart:
        if oldpid == pid:
            return 0
        log("resume: refused: the registered CEO pid %s is alive (session %s)" % (oldpid, sid[:8]))
        print("CEO not re-bound: the registered pid %s is still alive" % oldpid)
        return 1
    start = lstart(pid) if pid else ""
    if not pid or not start:
        log("resume: refused: cannot find this session's claude process")
        return 1
    new = dict(old, pid=pid, pid_start=start, machine=machine_name())
    if isinstance(old.get("history"), list):
        new["history"] = old["history"] + ["%s re-bound after resume: pid %s -> %s" % (
            time.strftime("%Y-%m-%d %H:%M"), oldpid, pid)]
    write_registry(new)
    log("resume: CEO re-bound after resume (session %s, pid %s -> %s)" % (sid[:8], oldpid, pid))
    print("CEO re-bound after resume (same session %s)" % sid[:8])
    return 0


def main(argv):
    cmd = argv[0] if argv else ""
    if cmd == "resume":
        if len(argv) > 1:
            print("resume: takes no arguments (agent-start.sh feeds it the hook JSON)")
            return 1
        return resume()
    if cmd == "hook":
        return hook()
    if cmd == "promptcmd":      # for agent-ceo.sh hook: assign-ceo | unassign-ceo when the prompt is exactly that command
        try:
            prompt = json.loads(sys.stdin.read()).get("prompt")
        except Exception:
            return 0
        if isinstance(prompt, str) and prompt.strip() in (PREFIX + "assign-ceo", PREFIX + "unassign-ceo"):
            print(prompt.strip()[len(PREFIX):])
        return 0
    if cmd == "pretool":
        return pretool()
    if cmd == "_wait":
        return waiter()
    if cmd in ("assign", "unassign"):
        print(NOT_HOOK)
        return 1
    if cmd == "show":
        return show()
    sys.stderr.write("usage: agent-ceo.sh show (assign and unassign run only from the prompt hook or the fallback claim on show)\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
