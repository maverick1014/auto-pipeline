#!/usr/bin/env python3
"""agent_context.py - the context guard (context-auto-clear): measure, decide, report. python3 stdlib only.

  agent_context.py hook <setting-free args below>   the decision of the Stop hook (bin/agent-context.sh)
      args: <transcript> <session id> <state file> <ask store> <git dir> <stop_hook_active 0|1> <role> <root>
  agent_context.py hold <git dir> <state dir> <session id> <session pid> <root> <transcript> <queued epoch> <text>
      prints "ok" or why a /clear or /compact must wait: question open (own store, a CEO: every repo of ceo_repos) or
      agent running (an agent LAUNCH record of this session whose pid is alive, task not finished)
      prints ONE line: NONE | BLOCK<TAB>reason | QUEUE<TAB>clear|compact<TAB>tokens<TAB>limit
  agent_context.py idle <transcript> <sid> <ask store> <git dir> <stop_hook_active 0|1> <role> <root> <state dir> <session pid>
      the idle close of a main manager (manager-on-demand), asked when `hook` said NONE: NONE | BLOCK<TAB>reason | QUEUE<TAB>exit
  agent_context.py stats [--last N] [--dir D]       average context per call from the transcripts (read only)

The context of a session = the last assistant record's usage: input + cache_read + cache_creation tokens.
State is "written" only when THIS session's transcript holds an `agent-file.sh state add|block` Bash call newer than
the trigger (the closed mark, else the last code change); the shared agent_state.txt mtime proves nothing, other
writers touch it. Roles: main, takeover, task manager, and the registered CEO session; second and closed never.
Rule (decided): a task just closed and the state is written -> clear (the work unit is over, the file carries
the memory, the start hook prints it again); over the limit mid-work -> compact (the thread of work goes on).
Both at once -> clear. Never: no limit (0), a subagent, state older than the last code change, an open question
in the decide store, a second trigger inside the gap (anti-loop, AGENT_CONTEXT_GAP_MIN, default 20 minutes).
Idle close (manager-on-demand): a main manager with nothing open closes itself ONLY when a live CEO is registered and
the repo is in its ceo_repos (someone must be able to reopen it) and the setting manager_idle_close is on: no open todo
line (waits included), no open question, no running agent of this session, no worktree line, state written (the same
proof as /clear). The human-quiet rule is the waiter's (agent-reload.sh, /exit), as for /clear.
A report is not a code change: the Stop that follows a report would never see a newer state line.
"""

import glob
import json
import os
import re
import sys
import time

CLOSED_MAX_AGE_S = 6 * 3600
GAP_MIN_DEFAULT = 20
TAIL_BYTES = 1024 * 1024
CODE_TOOLS = ("Edit", "Write", "NotebookEdit")
GIT_CHANGE = re.compile(r"\bgit\s+(commit|merge|push|cherry-pick|rebase|revert)\b")
OPEN_Q = re.compile(r"^Q[0-9]* \| open \| ")


def tail_lines(path, nbytes=TAIL_BYTES):
    """The last complete lines of a file (a cut first line is dropped), [] when unreadable."""
    try:
        with open(path, "rb") as fh:
            size = os.fstat(fh.fileno()).st_size
            cut = size > nbytes
            if cut:
                fh.seek(size - nbytes)
            data = fh.read()
    except OSError:
        return []
    lines = data.decode("utf-8", "replace").split("\n")
    if cut:
        lines = lines[1:]
    return [l for l in lines if l.strip()]


def usage_tokens(rec):
    """input + cache_read + cache_creation of an assistant record, else None."""
    if not isinstance(rec, dict) or rec.get("type") != "assistant" or rec.get("isSidechain"):
        return None
    msg = rec.get("message")
    use = msg.get("usage") if isinstance(msg, dict) else None
    if not isinstance(use, dict):
        return None
    try:
        return sum(int(use.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    except (TypeError, ValueError):
        return None


def parse_ts(text):
    """Epoch seconds of an ISO stamp like 2026-12-17T10:00:00.000Z, else None."""
    if not isinstance(text, str):
        return None
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(\.\d+)?", text)
    if not m:
        return None
    import calendar
    return calendar.timegm(tuple(int(x) for x in m.groups()[:6]) + (0, 0, 0)) + float(m.group(7) or 0)


def is_code_change(rec):
    """True when an assistant record edits a file or runs a git command that changes history."""
    msg = rec.get("message") if isinstance(rec, dict) else None
    content = msg.get("content") if isinstance(msg, dict) else None
    if not isinstance(content, list):
        return False
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "tool_use":
            continue
        if block.get("name") in CODE_TOOLS:
            return True
        if block.get("name") == "Bash":
            cmd = (block.get("input") or {}).get("command")
            if isinstance(cmd, str) and GIT_CHANGE.search(cmd):
                return True
    return False


# the command word sits at a command position (the start, or after ; & | or a line break OUTSIDE quotes), so echo, grep
# and quoted text do not count; a path with spaces is quoted
STATE_CALL = re.compile(
    r"^\s*(?:\w+=\S*\s+)*"
    r"(?:\"[^\"]*agent-file\.sh\"|'[^']*agent-file\.sh'|[^\s;&|\"']*agent-file\.sh)\s+state\s+(?:add|block)\b")


def split_commands(cmd):
    """The command segments of a shell line: split at ; & | and a line break that sit outside quotes."""
    parts, cur, quote, i = [], [], "", 0
    while i < len(cmd):
        c = cmd[i]
        if quote:
            if c == "\\" and quote == '"' and i + 1 < len(cmd):
                cur.append(c)
                i += 1
                c = cmd[i]
            elif c == quote:
                quote = ""
        elif c == "\\" and i + 1 < len(cmd):
            cur.append(c)
            i += 1
            c = cmd[i]
        elif c in "\"'":
            quote = c
        elif c in ";&|\n":
            parts.append("".join(cur))
            cur = []
            i += 1
            continue
        cur.append(c)
        i += 1
    parts.append("".join(cur))
    return parts


def is_state_call(cmd):
    return any(STATE_CALL.match(seg) for seg in split_commands(cmd))


def state_call_ids(rec):
    """The tool_use ids of the `agent-file.sh state add|block` Bash calls of an assistant record."""
    msg = rec.get("message") if isinstance(rec, dict) else None
    content = msg.get("content") if isinstance(msg, dict) else None
    ids = []
    for block in content if isinstance(content, list) else []:
        if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") == "Bash":
            cmd = (block.get("input") or {}).get("command")
            if isinstance(cmd, str) and is_state_call(cmd):
                ids.append(block.get("id"))
    return ids


def error_ids(rec):
    """The tool_use ids whose tool_result in this user record is an error."""
    msg = rec.get("message") if isinstance(rec, dict) else None
    content = msg.get("content") if isinstance(msg, dict) else None
    return [b.get("tool_use_id") for b in content if isinstance(b, dict) and b.get("type") == "tool_result"
            and b.get("is_error")] if isinstance(content, list) else []


MACHINE_TEXT = ("<task-notification>", "<command-name>", "<local-command-stdout>", "[Orca:")


def is_human_prompt(rec):
    """A user record the human typed: text, not a tool result, not meta, not a sidechain, not a machine message (a
    finished background task, a command echo, an Orca injection). An origin dict decides alone: kind == human."""
    if not isinstance(rec, dict) or rec.get("type") != "user" or rec.get("isSidechain") or rec.get("isMeta"):
        return False
    origin = rec.get("origin")
    if isinstance(origin, dict):
        return origin.get("kind") == "human"
    msg = rec.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(content, str):
        text = content
    elif isinstance(content, list) and content and all(isinstance(b, dict) and b.get("type") == "text" for b in content):
        text = str(content[0].get("text") or "")
    else:
        return False
    text = text.lstrip()
    return bool(text) and not text.startswith(MACHINE_TEXT)


class Measure(object):
    def __init__(self):
        self.tokens = self.change = self.state = self.prompt = None


def measure(path):
    """tokens of the last assistant record, epoch of the last code change, of the last own state add (its tool_result
    not an error), of the last human prompt: each None when not seen in the transcript tail."""
    m = Measure()
    errors = set()
    for line in reversed(tail_lines(path)):
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict) or rec.get("isSidechain"):
            continue
        kind = rec.get("type")
        if kind == "user":
            errors.update(error_ids(rec))
            if m.prompt is None and is_human_prompt(rec):
                m.prompt = parse_ts(rec.get("timestamp"))
            continue
        if kind != "assistant":
            continue
        if m.tokens is None:
            m.tokens = usage_tokens(rec)
        if m.change is None and is_code_change(rec):
            m.change = parse_ts(rec.get("timestamp"))
        if m.state is None and any(i not in errors for i in state_call_ids(rec)):
            m.state = parse_ts(rec.get("timestamp"))
    return m


def mtime(path):
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


def limit():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import agent_conf
        return int(agent_conf.get("context_clear_at"))
    except Exception:
        return 150000


def gap_s():
    try:
        return max(0, int(os.environ.get("AGENT_CONTEXT_GAP_MIN", GAP_MIN_DEFAULT))) * 60
    except ValueError:
        return GAP_MIN_DEFAULT * 60


def read_json(path):
    try:
        with open(path) as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(path, data):
    tmp = "%s.tmp.%d" % (path, os.getpid())
    try:
        with open(tmp, "w") as fh:
            json.dump(data, fh)
        os.replace(tmp, path)
    except OSError:
        pass


def open_question(store):
    try:
        with open(store, encoding="utf-8", errors="replace") as fh:
            return any(OPEN_Q.match(l) for l in fh)
    except OSError:
        return False


def is_ceo(sid):
    """True when this session is the registered live CEO."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import agent_ceo_registry as reg
        data = reg.live_ceo()
        return bool(data) and bool(sid) and data.get("session") == sid
    except Exception:
        return False


def ceo_open_question(root):
    """True when any repo of ceo_repos has an open owner question (the reader of `agent-file.sh ceo questions`)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import agent_ceo
        return agent_ceo.questions_data(root, time.strftime("%Y-%m-%d %H:%M"), "en")["count"] > 0
    except Exception:
        return True      # unreadable: fail closed, hold


def question_open(store, sid, root):
    return open_question(store) or (is_ceo(sid) and bool(root) and ceo_open_question(root))


def running_agent(state_dir, me):
    """True when an agent LAUNCH record of this session (pid = the session pid) is still alive and its task is open."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import agent_board as b
        root = state_dir
        finished = b.finished_tasks(root)
        now = b.parse_time(time.strftime("%Y-%m-%d %H:%M"))
        for r in b.launch_records(root):
            if r["is_pane"] or str(r["pid"]) != str(me):
                continue
            if b.agent_visible(r, now) and r["task"] not in finished:
                return True
    except Exception:
        return True      # unreadable: fail closed, hold
    return False


EXIT_FLOOR_MIN = 10
START_SCAN_LINES = 400
START_SCAN_BYTES = 512 * 1024


def session_young(transcript, minutes, now=None):
    """Why the idle close waits when the session started less than `minutes` ago (the first timestamped record of the transcript, found by a bounded scan, is its
    start: a manager the owner just opened is not quiet), "" when old enough. Unreadable: fail closed."""
    now = time.time() if now is None else now
    start = None
    try:
        with open(transcript, "rb") as fh:      # real transcripts open with metadata records that carry no timestamp
            head = fh.read(START_SCAN_BYTES)
        for line in head.decode("utf-8", "replace").split("\n")[:START_SCAN_LINES]:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            start = parse_ts(rec.get("timestamp")) if isinstance(rec, dict) else None
            if start is not None:
                break
    except OSError:
        start = None
    if start is None:
        return "the session start cannot be read"
    if now - start < minutes * 60:
        return "the session started less than %d minutes ago" % minutes
    return ""


def hold(gitdir, state_dir, sid, me, root, transcript="", queued="", text=""):
    """"ok", or why a typed /clear or /compact must wait. "stale: ..." = give up for good (the work moved on since the
    state was saved: /clear only). Anything unreadable holds (fail closed)."""
    if text == "/exit":
        why = idle_stale(root)
        if why:
            return "stale: " + why
    if text == "/exit":
        why = session_young(transcript, EXIT_FLOOR_MIN) if transcript else "the transcript cannot be read"
        if why:
            return why
    if text in ("/clear", "/exit"):
        if not transcript or not tail_lines(transcript):
            return "the transcript cannot be read"
        ms = measure(transcript)
        try:
            ref = max([float(queued or 0)] + ([ms.state] if ms.state else []))
        except ValueError:
            ref = float(ms.state or 0)
        if ms.change is not None and ms.change > ref:
            return "stale: a code change since the state was saved"
        if ms.prompt is not None and ms.prompt > ref:
            return "stale: a new human prompt since the state was saved"
    if question_open(os.path.join(gitdir, "agent_ask.txt"), sid, root):
        return "an owner question is open"
    if me and running_agent(state_dir, me):
        return "an agent this session launched is still running"
    return "ok"


def release(gitdir, sid, kind):
    """A /clear that was given up as stale: restore the closed mark and the anti-loop room, so the next Stop decides again."""
    seen = read_json(os.path.join(gitdir, "agent_context_%s.json" % sid))
    seen.pop("last", None)
    write_json(os.path.join(gitdir, "agent_context_%s.json" % sid), seen)
    if kind == "clear":
        try:
            open(os.path.join(gitdir, "agent_context_closed_%s" % sid), "a").close()
        except OSError:
            pass


def fail(gitdir, sid, why):
    """The waiter ended without a send: say it once (the next Stop hook tells the human; never the reload marker)."""
    path = os.path.join(gitdir, "agent_context_%s.json" % sid)
    seen = read_json(path)
    seen["failed"] = why
    write_json(path, seen)


def decide(transcript, sid, state_file, store, gitdir, active, role="main", root="", now=None):
    """The one line of the hook (see the module text)."""
    now = time.time() if now is None else now
    at = limit()
    if at <= 0:
        return "NONE"
    if role not in ("main", "takeover", "spawned") and not is_ceo(sid):
        return "NONE"
    seen0 = read_json(os.path.join(gitdir, "agent_context_%s.json" % sid))
    if seen0.get("failed"):
        why = seen0.pop("failed")
        write_json(os.path.join(gitdir, "agent_context_%s.json" % sid), seen0)
        return "NOTE\t" + why
    ms = measure(transcript)
    tokens, change, state_at = ms.tokens, ms.change, ms.state
    if tokens is None:
        return "NONE"
    marker = os.path.join(gitdir, "agent_context_closed_%s" % sid)
    closed_at = mtime(marker)
    closed = closed_at is not None and now - closed_at <= CLOSED_MAX_AGE_S
    if tokens < at and not closed:
        return "NONE"
    if question_open(store, sid, root):
        return "NONE"
    stamp = os.path.join(gitdir, "agent_context_%s.json" % sid)
    seen = read_json(stamp)
    gap = gap_s()
    if gap and now - float(seen.get("last", 0) or 0) < gap:
        return "NONE"
    cands = [t for t in (change, closed_at if closed else None) if t is not None]
    trigger = max(cands) if cands else None
    if state_at is None or (trigger is not None and state_at <= trigger):
        # state not written: ask once per gap (never inside a stop already blocked by a hook)
        if active or (gap and now - float(seen.get("asked", 0) or 0) < gap):
            return "NONE"
        seen["asked"] = now
        write_json(stamp, seen)
        why = "its task just closed" if closed else "the context is %d tokens (limit %d)" % (tokens, at)
        return ("BLOCK\tContext guard: %s. Save the state first: agent-file.sh state add \"<progress, decisions, "
                "next step>\" (S8). Then stop; this pane clears or compacts itself at its next idle point." % why)
    kind = "clear" if closed else "compact"
    seen["last"] = now
    seen["kind"] = kind
    write_json(stamp, seen)
    if closed_at is not None:
        try:
            os.remove(marker)
        except OSError:
            pass
    return "QUEUE\t%s\t%d\t%d" % (kind, tokens, at)


# ---------------------------------------------------------------- idle close (manager-on-demand)

def conf_value(key, default=None):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import agent_conf
        return agent_conf.get(key)
    except Exception:
        return default


def ceo_scope(root):
    """True only for a live CEO that is not this repo's own caller and lists this repo in ceo_repos (a real path)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import agent_ceo
        import agent_ceo_registry as reg
        ceo = reg.live_ceo()
        if not ceo or not ceo.get("repo") or not root:
            return False
        listed = [agent_ceo.real(p) for p in agent_ceo.listed(agent_ceo.real(ceo["repo"]))]
        return agent_ceo.real(root) in listed
    except Exception:
        return False


def has_text(path):
    """True when the file has a line with a non-space character; a missing file is False, an unreadable one True (fail closed)."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return any(l.strip() for l in fh)
    except FileNotFoundError:
        return False
    except OSError:
        return True


def idle_stale(root):
    """Why the idle close does not apply (setting off, no live CEO for this repo, work open), "" when it applies."""
    if conf_value("manager_idle_close", True) is False:
        return "the setting manager_idle_close is off"
    if not ceo_scope(root):
        return "no live CEO lists this repo in ceo_repos"
    if has_text(os.path.join(root, "agent_todo.txt")):
        return "a todo line is open"
    if has_text(os.path.join(root, "agent_worktree.txt")):
        return "a worktree line is open"
    return ""


def decide_idle(transcript, sid, store, gitdir, active, role, root, state_dir, me, now=None):
    """NONE | BLOCK<TAB>reason | QUEUE<TAB>exit (see the module text)."""
    now = time.time() if now is None else now
    if role != "main" or not sid or is_ceo(sid):
        return "NONE"
    if idle_stale(root) or question_open(store, sid, root):
        return "NONE"
    if me and running_agent(state_dir, me):
        return "NONE"
    if not transcript or not tail_lines(transcript):
        return "NONE"
    ms = measure(transcript)
    stamp = os.path.join(gitdir, "agent_context_%s.json" % sid)
    seen = read_json(stamp)
    gap = gap_s()
    if gap and now - float(seen.get("last", 0) or 0) < gap:
        return "NONE"
    if ms.state is None or (ms.change is not None and ms.state <= ms.change):
        if active or (gap and now - float(seen.get("asked", 0) or 0) < gap):
            return "NONE"
        seen["asked"] = now
        write_json(stamp, seen)
        return ("BLOCK\tIdle close: nothing is open and a live CEO can reopen this manager. Save the state first: "
                "agent-file.sh state add \"<progress, decisions, next step>\" (S8). Then stop; this session closes "
                "itself at its next quiet point and is reopened on demand.")
    seen["last"] = now
    seen["kind"] = "exit"
    write_json(stamp, seen)
    return "QUEUE\texit"


# ---------------------------------------------------------------- stats

def stats_dirs(arg):
    if arg:
        return [arg]
    cfg = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    return [os.path.join(cfg, "projects")]


def collect(dirs, last, match="", skip=""):
    """(list of (timestamp, tokens) of the newest `last` calls, number of files read)."""
    files = []
    for d in dirs:
        files += glob.glob(os.path.join(d, "**", "*.jsonl"), recursive=True)
    if match:
        files = [f for f in files if match in f]
    if skip:
        files = [f for f in files if skip not in f]
    files.sort(key=lambda p: mtime(p) or 0, reverse=True)
    calls, used, seen = [], 0, set()
    for path in files[:60]:
        got = 0
        for line in tail_lines(path, 2 * 1024 * 1024):
            if '"usage"' not in line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            n = usage_tokens(rec)
            mid = (rec.get("message") or {}).get("id")
            if n is not None and mid:
                if mid in seen:      # one API call is written once per content block: count its message.id once
                    continue
                seen.add(mid)
            if n is not None:
                calls.append((str(rec.get("timestamp") or ""), n))
                got += 1
        used += 1 if got else 0
        if len(calls) >= last * 3:
            break
    calls.sort(key=lambda c: c[0], reverse=True)
    return calls[:last], used


def stats(argv):
    last, folder, match, skip = 200, "", "", ""
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--last" and i + 1 < len(argv) and argv[i + 1].isdigit() and int(argv[i + 1]) > 0:
            last = int(argv[i + 1]); i += 2
        elif a == "--dir" and i + 1 < len(argv):
            folder = argv[i + 1]; i += 2
        elif a == "--match" and i + 1 < len(argv):
            match = argv[i + 1]; i += 2
        elif a == "--skip" and i + 1 < len(argv):
            skip = argv[i + 1]; i += 2
        else:
            sys.stderr.write("usage: agent-file.sh context-stats [--last N] [--dir <transcript folder>] [--match <text>] [--skip <text>]\n")
            return 2
    calls, used = collect(stats_dirs(folder), last, match, skip)
    if not calls:
        print("context-stats: no calls found")
        return 0
    vals = [n for _, n in calls]
    avg = sum(vals) // len(vals)
    at = limit()
    over = sum(1 for n in vals if at and n >= at)
    print("context-stats: %d calls from %d transcripts (input + cache read + cache creation)" % (len(vals), used))
    print("average context per call: %d tokens" % avg)
    print("max: %d, min: %d" % (max(vals), min(vals)))
    if at:
        print("calls at or over the limit (%d): %d (%d%%)" % (at, over, over * 100 // len(vals)))
    return 0


def main(argv):
    if argv and argv[0] == "stats":
        return stats(argv[1:])
    if len(argv) == 9 and argv[0] == "hook":
        try:
            print(decide(argv[1], argv[2], argv[3], argv[4], argv[5], argv[6] == "1", argv[7], argv[8]))
        except Exception:
            print("NONE")
        return 0
    if len(argv) == 10 and argv[0] == "idle":
        try:
            print(decide_idle(argv[1], argv[2], argv[3], argv[4], argv[5] == "1", argv[6], argv[7], argv[8], argv[9]))
        except Exception:
            print("NONE")
        return 0
    if len(argv) == 9 and argv[0] == "hold":
        try:
            print(hold(*argv[1:9]))
        except Exception:
            print("the hold check failed")
        return 0
    if len(argv) == 4 and argv[0] == "release":
        release(argv[1], argv[2], argv[3])
        return 0
    if len(argv) == 4 and argv[0] == "fail":
        fail(argv[1], argv[2], argv[3])
        return 0
    sys.stderr.write("usage: agent_context.py hook <transcript> <sid> <state> <ask store> <git dir> <active> <role> <root> | idle <transcript> <sid> <store> <git dir> <active> <role> <root> <state dir> <pid> | hold <git dir> <state dir> <sid> <pid> <root> <transcript> <queued> <text> | release <git dir> <sid> <kind> | fail <git dir> <sid> <why> | stats [--last N] [--dir D]\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
