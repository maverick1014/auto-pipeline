#!/usr/bin/env python3
"""agent_guard.py - the logic of the board-trust launch hook (rules: requirements/board-trust.md).

Reads one hook JSON on stdin. Prints exactly one line on stdout, the protocol line
agent-guard.sh maps:

    OK              silent allow
    WARN <line>     allow, <line> goes to stderr
    BLOCK <line>    <line> goes to stderr, exit 2

This script never raises and always exits 0: any error becomes
"WARN board guard: <what>; allowed".
"""

import datetime
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import time

NAME = r"[A-Za-z0-9][A-Za-z0-9._-]*"
READ_ONLY = {"Explore", "Plan", "claude-code-guide", "web-fetch", "statusline-setup"}
TYPE_KINDS = {"worker": "worker", "fast-lane-deputy": "deputy", "merge-deputy": "merge", "Explore": "explore",
              "Plan": "plan", "claude-code-guide": "guide"}
PANE_KINDS = ("tm-pane", "shell-pane", "pane", "helper-pane")
FIELD_ORDER = ("since", "pid", "by", "type", "agent", "pane", "env", "worktree")
FMT = "%Y-%m-%d %H:%M"

OK = ("OK", "")

RE_P1 = re.compile(r"^(%s)\s+Worker\s+(\d+)(?:\s*:\s*(.*))?$" % NAME, re.I | re.S)
RE_P24 = re.compile(r"^(%s)\s+(Deputy|Merge|Reviewer)\b(?:\s*:\s*(.*))?$" % NAME, re.I | re.S)
RE_BRACKET = re.compile(r"^\[[^\]]*\]\s*")
RE_T1 = re.compile(r"^(%s)\s+Task\s+Manager\b" % NAME, re.I)
RE_T3 = re.compile(r"^(%s)\s+Helper(?:\s+-\s+.*)?\s*$" % NAME, re.I | re.S)
RE_T2 = re.compile(r"^(%s)(?:\s+(.*))?$" % NAME, re.S)
RE_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


class Warn(Exception):
    pass


# ------------------------------------------------------------------ small helpers

def one_line(s):
    return " ".join(str(s).split())


def q(s):
    s = one_line(s)
    return s if len(s) <= 80 else s[:77] + "..."


def alive(pid):
    if pid <= 0:
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def git(cwd, *args):
    """(returncode, stdout); (None, "") when git is missing or too slow (the caller allows silently)."""
    try:
        r = subprocess.run(["git", "-C", cwd] + list(args), capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        return None, ""
    return r.returncode, r.stdout


def now_str():
    return os.environ.get("AGENT_FAKE_NOW") or time.strftime(FMT)


def parse_time(s):
    try:
        return datetime.datetime.strptime(s.strip(), FMT)
    except (ValueError, AttributeError):
        return None


def session_pid():
    v = os.environ.get("CLAUDE_PID", "").strip()
    if v:
        return int(v) if v.isdigit() and int(v) > 0 else None
    p = os.getppid()
    for _ in range(10):
        if p <= 1:
            break
        r = subprocess.run(["ps", "-o", "ppid=,comm=", "-p", str(p)], capture_output=True, text=True, timeout=2)
        parts = r.stdout.strip().split(None, 1)
        if len(parts) < 2:
            break
        if os.path.basename(parts[1].strip()) == "claude":
            return p
        if not parts[0].isdigit():
            break
        p = int(parts[0])
    return None


def read_conf(main):
    """state_keep_hours, the fixed constant; 24.0 on any error. MAIN is kept for old callers."""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        old = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            if here not in sys.path:
                sys.path.insert(0, here)
            import agent_conf
        finally:
            sys.dont_write_bytecode = old
        value = float(agent_conf.get("state_keep_hours"))
        return value if value > 0 else 24.0
    except Exception:
        return 24.0


def read_todo(main):
    """(set of open task names, None) or (None, why)."""
    try:
        with open(os.path.join(main, "agent_todo.txt"), encoding="utf-8", errors="replace") as fh:
            names = set()
            for line in fh:
                first = line.split(" | ", 1)[0].strip()
                if first:
                    names.add(first)
            return names, None
    except OSError as e:
        return None, e.strerror or type(e).__name__


# ------------------------------------------------------------------ the Bash command parse

RE_HEREDOC = re.compile(r"<<(-?)[ \t]*(?:'([^'\n]*)'|\"([^\"\n]*)\"|([A-Za-z_][A-Za-z0-9_]*))")


def cut_heredocs(s):
    """The text without heredoc bodies and their terminator lines (cut before any quote is read)."""
    if "<<" not in s:
        return s
    lines = s.split("\n")
    out, i = [], 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        pending = []
        for m in RE_HEREDOC.finditer(line):
            if line[max(0, m.start() - 1):m.start()] == "<":
                continue
            pending.append((m.group(1) == "-", m.group(2) if m.group(2) is not None else
                            (m.group(3) if m.group(3) is not None else m.group(4))))
        for strip, delim in pending:
            while i < len(lines):
                body = lines[i].rstrip("\r")
                i += 1
                if (body.lstrip("\t") if strip else body) == delim:
                    break
    return "\n".join(out)


class _Redir(str):
    """A word that starts a redirection: optional digits, then an unquoted < or >. A quoted ">x" is a plain str."""


def split_commands(s):
    """Simple commands of a shell text: lists of words, quotes removed. Heredoc bodies, comments and
    quoted text never start a command; a command starts after ; & && || | ( $( ` and newline."""
    s = cut_heredocs(s)
    cmds, words = [], []
    cur = [None]
    redir = [False]
    i, n = 0, len(s)

    def endword():
        if cur[0] is not None:
            words.append(_Redir(cur[0]) if redir[0] else cur[0])
            cur[0] = None
        redir[0] = False

    def endcmd():
        if words:
            cmds.append(list(words))
            del words[:]

    def add(t):
        cur[0] = (cur[0] or "") + t

    while i < n:
        c = s[i]
        if c == "\\":
            if i + 1 < n:
                if s[i + 1] != "\n":
                    add(s[i + 1])
                i += 2
            else:
                i += 1
            continue
        if c == "'":
            j = s.find("'", i + 1)
            if j < 0:
                j = n
            add(s[i + 1:j])
            cur[0] = cur[0] or ""
            i = j + 1
            continue
        if c == '"':
            j, buf = i + 1, []
            while j < n and s[j] != '"':
                if s[j] == "\\" and j + 1 < n and s[j + 1] in '"\\$`\n':
                    if s[j + 1] != "\n":
                        buf.append(s[j + 1])
                    j += 2
                    continue
                buf.append(s[j])
                j += 1
            add("".join(buf))
            cur[0] = cur[0] or ""
            i = j + 1
            continue
        if c in " \t\r":
            endword()
            i += 1
            continue
        if c == "\n":
            endword()
            endcmd()
            i += 1
            continue
        if c == "#" and cur[0] is None:
            j = s.find("\n", i)
            i = n if j < 0 else j
            continue
        if c == "$" and s[i + 1:i + 2] == "(":
            endword()
            endcmd()
            i += 2
            continue
        if c in ";&|()`":
            if c == "&" and i > 0 and s[i - 1] in "<>":
                add(c)
                i += 1
                continue
            endword()
            endcmd()
            i += 1
            continue
        if c in "<>" and (cur[0] is None or cur[0].isdigit()):
            redir[0] = True
        add(c)
        i += 1
    endword()
    endcmd()
    return cmds


def opt_values(words, keys):
    out = {}
    k = 0
    while k < len(words):
        w = words[k]
        if w.startswith("--"):
            name, eq, val = w[2:].partition("=")
            if name in keys:
                if eq:
                    out[name] = val
                elif k + 1 < len(words):
                    out[name] = words[k + 1]
                    k += 1
        k += 1
    return out


SKIP_WORDS = ("env", "time", "then", "do", "else", "{", "!")
OPS = {("terminal", "create"): "create", ("terminal", "close"): "close",
       ("worktree", "create"): "wt_create", ("worktree", "rm"): "wt_rm",
       ("terminal", "send"): "send", ("orchestration", "send"): "send"}


RE_VAR = re.compile(r"\$(?:([A-Za-z_][A-Za-z0-9_]*)|\{([A-Za-z_][A-Za-z0-9_]*)\})")


def expand_vars(v, env):
    """v with $NAME / ${NAME} replaced from env (plain literal values only). A name not in env stays as it is."""
    return RE_VAR.sub(lambda m: env.get(m.group(1) or m.group(2), m.group(0)), v)


RE_BARE_REDIR = re.compile(r"^[0-9]*(<<-?|<<<|<>|>>|[<>]&|[<>])$")   # the operator only: its target is the next word
RE_HANDLE = re.compile(r"terminal:[0-9]+:ttys[0-9]+")
RE_TTY = re.compile(r"ttys[0-9]+")
RUNTIME_VERBS = ("launch", "type", "close")


def drop_redirs(words):
    out, target = [], False
    for w in words:
        if isinstance(w, _Redir):
            target = bool(RE_BARE_REDIR.match(w))
        elif target:
            target = False
        else:
            out.append(w)
    return out


def runtime_call(words):
    """(verb, args) of `agent-runtime.sh launch|type|close` or the sourced runtime_<verb>, else None.
    Redirections are dropped first, so none of them counts as a word of the call."""
    w = drop_redirs(words)
    while w and (RE_ASSIGN.match(w[0]) or w[0] in SKIP_WORDS):
        w = w[1:]
    if w and os.path.basename(w[0]) in ("bash", "sh", "zsh"):
        w = w[1:]
        while w and w[0].startswith("-"):
            w = w[1:]
    if w and w[0].startswith("runtime_") and w[0][8:] in RUNTIME_VERBS:
        return w[0][8:], w[1:]
    if len(w) > 1 and os.path.basename(w[0]) == "agent-runtime.sh" and w[1] in RUNTIME_VERBS:
        return w[1], w[2:]
    return None


def window_launch(args, env):
    """The opts of `launch [--tab] <path> <title> <command>`, as of `orca terminal create`. Missing words are empty."""
    if args[:1] == ["--tab"]:
        args = args[1:]
    path, title, command = (list(args) + ["", "", ""])[:3]
    path = expand_vars(path, env)
    if path.startswith("~"):
        path = os.path.expanduser(path)
    return {"title": title, "command": command, "worktree": path}


def window_type(args):
    """The opts of `type <handle> <text>` or `type <id> <tty> <text>`, as of `orca terminal send --enter`. No text
    is Enter alone, a prompt answer."""
    n = len(args)
    if n and RE_HANDLE.fullmatch(args[0]):
        handle, rest = args[0], args[1:]
    elif n > 1 and RE_TTY.fullmatch(args[1]) or n > 2 and "$" in args[1]:
        handle, rest = "terminal:%s:%s" % (args[0], args[1]), args[2:]
    else:   # also 3+ words whose second is no tty: only a handle in a variable can run that, its text is the second
        handle, rest = (args[0] if n else ""), args[1:]
    return {"terminal": handle, "text": rest[0] if rest else "", "_tsend": "1", "_enter": "1"}


def bash_launches(command):
    """[(op, opts)] of every orca (or Terminal window) launch command in a Bash text, in order.
    op: create | send | close | reserve | wt_create | wt_rm. A worktree value with $NAME is expanded from an earlier
    NAME=value / export NAME=value of the same text; if it cannot be, it keeps its `$`."""
    found = []
    env = {}
    for words in split_commands(command):
        aw = words[1:] if words[0] == "export" else words
        if all(RE_ASSIGN.match(x) for x in aw):
            for x in aw:
                name, _, val = x.partition("=")
                if val and not re.search(r"[$`]", val):
                    env[name] = val
                else:
                    env.pop(name, None)
            continue
        k = 0
        while k < len(words) and (RE_ASSIGN.match(words[k]) or words[k] in SKIP_WORDS):
            k += 1
        w = words[k:]
        call = runtime_call(words)   # the runtime script's verbs are a pane launch, send and close
        if call:
            verb, args = call
            if verb == "launch":
                found.append(("create", window_launch(args, env)))
            elif verb == "type":
                found.append(("send", window_type(args)))
            elif args:
                found.append(("close", {"terminal": args[0]}))
            continue
        if len(w) >= 5 and os.path.basename(w[0]) == "agent-room.sh" and w[1] == "reserve-pane" and w[2] == "--name":
            found.append(("reserve", {"name": w[3], "terminal": w[4]}))   # dispatch: the pane of a task manager
            continue
        if len(w) < 3 or os.path.basename(w[0]) != "orca":
            continue
        pair = (w[1], w[2])
        if pair in OPS:
            opts = opt_values(w[3:], ("title", "command", "environment", "worktree", "terminal", "name", "text", "body", "repo"))
            if pair == ("terminal", "send"):
                opts["_tsend"] = "1"
                if "--enter" in w[3:]:
                    opts["_enter"] = "1"
                if any(x == "--retry-request" or x.startswith("--retry-request=") for x in w[3:]):
                    opts["_retry"] = "1"
            if "worktree" in opts and "$" in opts["worktree"]:
                opts["worktree"] = expand_vars(opts["worktree"], env)
            found.append((OPS[pair], opts))
    return found


POINTS = {
    "dispatch": ("Dispatch: route it by rules/routing.md (W9); its blocks (--checks) by rules/checks.md (R8). "
                 "The hook only points."),
    "merge": ("Merge: the gate by rules/checks.md (R8); the merge and the cleanup by rules/worktrees.md (W8). "
              "The hook only points."),
    "push": "Push: a push that is denied: rules/traps.md (W16). The hook only points.",
}
POINT_AGENTS = {"fast-lane-deputy": "dispatch", "merge-deputy": "merge", "reviewer": "merge",
                "check-deputy": "merge"}
_UPDATE = {"input": None}     # helper-model-apply: the launch's tool input with model and effort set
_POINT = {"moment": None, "ctx": None, "sid": ""}


def git_subcommand(args):
    """The git subcommand of the words after `git` (global options skipped)."""
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-C", "-c", "--git-dir", "--work-tree", "--namespace"):
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        return a
    return ""


def bash_moment(command, ops):
    """dispatch | merge | push | None for a Bash text (the first one found, in command order)."""
    if any(op == "create" for op, _ in ops):
        return "dispatch"
    for words in split_commands(command):
        k = 0
        while k < len(words) and (RE_ASSIGN.match(words[k]) or words[k] in SKIP_WORDS):
            k += 1
        w = words[k:]
        if not w:
            continue
        if os.path.basename(w[0]) in ("bash", "sh") and len(w) > 1:
            w = w[1:]
        name = os.path.basename(w[0])
        rest = w[1:]
        if name == "agent-file.sh":
            for a, b in zip(rest, rest[1:]):
                if (a, b) == ("todo", "add"):
                    return "dispatch"
                if (a, b) == ("checks", "gate"):
                    return "merge"
        elif name == "agent-promote.sh" and "--task" in rest:
            return "merge"
        elif name == "git" and git_subcommand(rest) == "push":
            return "push"
    return None


def point_line(ctx):
    """The pointer line of this call, or None (already given in this session, or no session id and no marker)."""
    moment = _POINT["moment"]
    if not moment or ctx is None:
        return None
    sid = re.sub(r"[^A-Za-z0-9_.-]", "_", _POINT["sid"])
    if sid:
        path = os.path.join(ctx["common"], "agent_point_%s_%s" % (sid, moment))
        if os.path.exists(path):
            return None
        try:
            with open(path, "w") as fh:
                fh.write(ctx["now"] + "\n")
        except OSError:
            return None
    return POINTS[moment]


def pane_title(opts):
    t = opts.get("title")
    if t is None or not t.strip():
        m = re.search(r"--name(?:=|\s+)(?:'([^']*)'|\"([^\"]*)\"|(\S+))", opts.get("command", ""))
        t = (m.group(1) or m.group(2) or m.group(3) or "") if m else ""
    return t.strip()


def path_value(v):
    return v[5:] if v.startswith("path:") else v


# ------------------------------------------------------------------ record lines

def parse_launch(line):
    if not line.startswith("LAUNCH "):
        return None
    head, sep, rest = line[7:].rstrip("\n").partition(": ")
    if not sep:
        return None
    parts = rest.split(" | ")
    if len(parts) < 3:
        return None
    d = {"key": head, "kind": parts[0], "title": parts[2],
         "task": parts[1][5:] if parts[1].startswith("task ") else parts[1]}
    for p in parts[3:]:
        k, _, v = p.partition(" ")
        d[k] = v
    return d


def build_launch(d):
    parts = ["%s" % d["kind"], "task %s" % d["task"], d["title"]]
    for k in FIELD_ORDER:
        if d.get(k) not in (None, ""):
            parts.append("%s %s" % (k, d[k]))
    for k in d:
        if k not in FIELD_ORDER and k not in ("key", "kind", "task", "title") and d[k] not in (None, ""):
            parts.append("%s %s" % (k, d[k]))
    return "LAUNCH %s: %s\n" % (d["key"], " | ".join(parts))


def clean_title(t):
    t = " ".join(str(t).split())
    t = t.replace(" | ", " / ")
    t = t.strip(" |")
    return t or "-"


def should_prune(d, now, keep_hours):
    kind = d.get("kind", "")
    pid = d.get("pid", "")
    since, nw = parse_time(d.get("since", "")), parse_time(now)
    dead = pid.isdigit() and not alive(int(pid))
    if kind in PANE_KINDS:
        # a pane outlives the session that opened it: pruned only when the session is dead and the line is old
        if dead and since and nw and (nw - since).total_seconds() > keep_hours * 3600:
            return True
    elif dead:
        return True
    if not d.get("agent") and not d.get("pane"):
        if since and nw and (nw - since).total_seconds() > 120:
            return True
    return False


def prune(lines, ctx):
    """Drop the records should_prune names, except those of a task whose todo line is open (launch-line-prune:
    a live deputy's line never goes while its task is open, whatever its kind or pid)."""
    out = []
    opens = None
    own = os.path.basename(ctx["folder"].rstrip("/"))
    for line in lines:
        d = parse_launch(line)
        # resume-keeps-name: the worktree's own task manager record (tm_<folder>, written by agent-init.sh, tell and
        # resume) stays while the worktree exists, whatever this machine's todo says (a pc2 clone lacks the task)
        if d is not None and d.get("kind") == "tm-pane" and d.get("key") == "tm_" + own and d.get("task") == own:
            out.append(line)
            continue
        if d is not None and should_prune(d, ctx["now"], ctx["keep"]):
            if opens is None:
                opens = read_todo(ctx["main"])[0] or set()
            if d.get("task") not in opens:
                continue
        out.append(line)
    return out


# ------------------------------------------------------------------ the state file, under a lock

class Busy(Exception):
    pass


def sig(path):
    try:
        st = os.stat(path)
        return (st.st_size, st.st_mtime_ns)
    except OSError:
        return None


def read_lines(path):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape", newline="") as fh:
            return fh.read().splitlines(True)
    except FileNotFoundError:
        return []


def with_newline(lines):
    """The lines, the last one ended by a newline."""
    if lines and not lines[-1].endswith("\n"):
        lines = lines[:-1] + [lines[-1] + "\n"]
    return lines


def rewrite(ctx, path, compute):
    for _ in range(3):
        before = sig(path)
        new = compute(read_lines(path))
        if new is None:
            return
        data = "".join(new)
        for tmpdir in (ctx["gitdir"], os.path.dirname(path)):
            tmp = os.path.join(tmpdir, "agent_state.guard.%d.tmp" % os.getpid())
            try:
                with open(tmp, "w", encoding="utf-8", errors="surrogateescape", newline="") as fh:
                    fh.write(data)
                try:
                    os.chmod(tmp, os.stat(path).st_mode & 0o7777)
                except OSError:
                    pass
                if sig(path) != before:
                    break
                os.replace(tmp, path)
                return
            except OSError:
                continue  # e.g. across devices: try the folder itself
            finally:
                if os.path.exists(tmp):
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass
    raise Warn("state file changed while writing")


class StateLock:
    """The flock `state add` / `state trim` take: <git dir>/agent_state.lock. 2 s, then Busy."""

    def __init__(self, gitdir):
        self.path = os.path.join(gitdir, "agent_state.lock")
        self.fd = None

    def __enter__(self):
        self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
        deadline = time.time() + 2.0
        while True:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                if time.time() >= deadline:
                    os.close(self.fd)
                    self.fd = None
                    raise Busy()
                time.sleep(0.05)

    def __exit__(self, *exc):
        if self.fd is not None:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_UN)
            finally:
                os.close(self.fd)
        return False


def add_record(ctx, line):
    """Append one record (one per key); prune on the way."""
    path = os.path.join(ctx["folder"], "agent_state.txt")
    key = parse_launch(line)["key"]
    with StateLock(ctx["gitdir"]):
        lines = read_lines(path)
        for old in lines:
            d = parse_launch(old)
            if d is not None and d["key"] == key:
                return
        pruned = prune(lines, ctx)
        if len(pruned) == len(lines):
            with open(path, "a", encoding="utf-8", errors="surrogateescape", newline="") as fh:
                if lines and not lines[-1].endswith("\n"):
                    fh.write("\n")
                fh.write(line)
        else:
            rewrite(ctx, path, lambda ls: with_newline(prune(ls, ctx)) + [line])


def edit_records(ctx, mutate):
    """mutate(list of lines) -> new list or None (no change). Edits and removals only."""
    path = os.path.join(ctx["folder"], "agent_state.txt")
    if mutate(read_lines(path)) is None:
        return False
    with StateLock(ctx["gitdir"]):
        def compute(lines):
            new = mutate(lines)
            return None if new is None else prune(new, ctx)
        rewrite(ctx, path, compute)
    return True


def mut_set(match, **fields):
    def mutate(lines):
        out, hit = [], False
        for line in lines:
            d = parse_launch(line)
            if d is not None and match(d):
                d.update(fields)
                line = build_launch(d)
                hit = True
            out.append(line)
        return out if hit else None
    return mutate


def mut_remove(match):
    def mutate(lines):
        out = [line for line in lines if not (parse_launch(line) and match(parse_launch(line)))]
        return out if len(out) != len(lines) else None
    return mutate


# ------------------------------------------------------------------ roles and own task

def own_task(ctx):
    main, folder = ctx["main"], ctx["folder"]
    try:
        with open(os.path.join(main, "agent_worktree.txt"), encoding="utf-8", errors="replace") as fh:
            for line in fh:
                parts = [p.strip() for p in line.split(" | ")]
                if len(parts) >= 2 and parts[0] and os.path.realpath(parts[0]) == os.path.realpath(folder):
                    if parts[1] and not parts[1].startswith("task manager"):
                        return parts[1]
    except OSError:
        pass
    try:
        with open(os.path.join(folder, "agent_state.txt"), encoding="utf-8", errors="replace") as fh:
            for line in fh:
                m = re.match(r"\s*TODO LINE:\s*([^|]*?)\s*\|", line)
                if m and m.group(1):
                    return m.group(1)
    except OSError:
        pass
    return os.path.basename(folder.rstrip("/"))


def find_role(payload, ctx):
    if payload.get("agent_id") and payload.get("hook_event_name") in ("PreToolUse", "PostToolUse"):
        return "free"
    if os.environ.get("AGENT_ROLE") == "task-manager":
        return "tm"
    try:
        with open(os.path.join(ctx["common"], "agent_main.lock"), encoding="utf-8", errors="replace") as fh:
            first = fh.readline().split()
        if first and first[0].isdigit() and ctx["pid"] is not None and int(first[0]) == ctx["pid"] \
                and alive(int(first[0])):
            return "main"
        if first and first[0].isdigit() and alive(int(first[0])):
            return "free"        # another session holds this repo's seat: it wins
    except OSError:
        pass
    # a child repo with no live seat of its own: the parent's main manager is its main manager (child-repo)
    try:
        with open(os.path.join(ctx["main"], "agent_repo.conf"), encoding="utf-8", errors="replace") as fh:
            named = "parent_repo=" in fh.read()
        if named and ctx["pid"] is not None:
            child = child_module()
            parent = child.parent_of(ctx["main"])
            if parent and child.lock_pid(parent) == ctx["pid"]:
                return "main"
    except Exception:
        pass
    return "free"


# ------------------------------------------------------------------ decisions

class Decision:
    def __init__(self, kind, task, title, block=None, warn=None):
        self.kind, self.task, self.title, self.block, self.warn = kind, task, title, block, warn


def base_type(stype):
    return (stype or "general-purpose").split(":")[-1]


def parse_desc(desc):
    """P1-P4: (task, kind, title) or None."""
    d = desc.strip()
    m = RE_P1.match(d)
    if m:
        return m.group(1), "worker %s" % m.group(2), (m.group(3) or "").strip() or d
    m = RE_P24.match(d)
    if m:
        return m.group(1), {"deputy": "deputy", "merge": "merge", "reviewer": "reviewer"}[m.group(2).lower()], \
            (m.group(3) or "").strip() or d
    return None


def not_open_msg(desc, task):
    return ('board guard: "%s" names %s, which is not an open todo task. Run agent-file.sh todo add "%s" ... '
            'first, then launch again.' % (q(desc), task, task))


def batch_form(desc):
    """The end of a refusal for a `batch ...` description: the one form decide_agent accepts."""
    if first_word(desc).lower() != "batch":
        return ""
    return (' For the BATCH REVIEW before a publish the description is `batch Reviewer: BATCH REVIEW` with agent '
            'type auto-pipeline:reviewer.')


def first_word(text):
    t = text.strip()
    w = re.split(r"[\s:]", t, 1)[0] if t else ""
    return w.rstrip(",.;:)")


def quiet_todo(ctx):
    opens, _ = read_todo(ctx["main"])
    return opens or set()


def child_module():
    here = os.path.dirname(os.path.abspath(__file__))
    old = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        if here not in sys.path:
            sys.path.insert(0, here)
        import agent_child
        return agent_child
    finally:
        sys.dont_write_bytecode = old


def child_task(ctx, task, desc):
    """A task that is not on this board: look on each child board. None when no child board has it, else
    (block, ) with block None (allowed, checked against that board) or the refusal text."""
    try:
        if not task or "child_repos=" not in open(os.path.join(ctx["main"], "agent_repo.conf"),
                                                  encoding="utf-8", errors="replace").read():
            return None
        child = child_module()
        for name, path in child.children(ctx["main"]):
            opens, _ = read_todo(path)
            if not opens or task not in opens:
                continue
            pid = child.lock_pid(path)
            if pid is not None and pid != ctx["pid"]:
                return ('board guard: "%s" names %s, a task of child repo %s, whose own main manager (pid %s) is '
                        'live: send it there as a peer task.' % (q(desc), task, name, pid),)
            return (None,)
    except Exception:
        return None
    return None


def decide_agent(ctx, desc, stype):
    base = base_type(stype)
    kind_t = TYPE_KINDS.get(base, "agent")
    pd = parse_desc(desc)
    first = first_word(desc)
    role = ctx["role"]
    if role == "tm":
        # rule 4: never blocked. A name counts only when it is the own task or an open todo task of the main
        # repo; any other name is a role label: own task, kind and title from the pattern.
        own = own_task(ctx)
        opens = quiet_todo(ctx)
        if pd:
            return Decision(pd[1], pd[0] if (pd[0] == own or pd[0] in opens) else own, pd[2])
        return Decision(kind_t, first if (first == own or first in opens) else own, desc)
    opens, why = read_todo(ctx["main"])
    if role == "free":
        if pd:
            return Decision(pd[1], pd[0], pd[2])
        if opens is not None and first in opens:
            return Decision(kind_t, first, desc)
        return Decision(kind_t, os.path.basename(ctx["folder"].rstrip("/")), desc)
    # main
    folder_name = os.path.basename(ctx["main"].rstrip("/"))
    if opens is None:
        warn = "board guard: cannot read agent_todo.txt (%s); allowed" % why
        if pd:
            return Decision(pd[1], pd[0], pd[2], warn=warn)
        return Decision(kind_t, folder_name, desc, warn=warn)
    ro = base in READ_ONLY
    if pd:
        if pd[0] in opens:
            return Decision(pd[1], pd[0], pd[2])
        if pd[0] == "batch" and pd[1] == "reviewer" and stype == "auto-pipeline:reviewer":
            # the BATCH REVIEW before a publish: a reviewer for the key "batch", which is no todo task
            return Decision(pd[1], "batch", pd[2])
        if not ro:
            ct = child_task(ctx, pd[0], pd[2])
            if ct:
                return Decision(pd[1], pd[0], pd[2], block=ct[0])
            return Decision(pd[1], pd[0], pd[2], block=not_open_msg(desc, pd[0]) + batch_form(desc))
    elif first in opens:
        return Decision(kind_t, first, desc)
    elif not ro:
        ct = child_task(ctx, first, desc)
        if ct:
            return Decision(kind_t, first, desc, block=ct[0])
    if ro:
        return Decision(kind_t, "%s Manager" % folder_name, desc)
    return Decision(kind_t, "%s Manager" % folder_name, desc,
                    block='board guard: "%s" names no open todo task, and a %s agent can write files. Start the '
                          'description with an open task ("<task> Worker <n>: ...") or run agent-file.sh todo add '
                          'first.' % (q(desc), base) + batch_form(desc))


def parse_title(title):
    """(kind, task, source) source: T1 T2 T3 T4 or None."""
    m = RE_BRACKET.match(title)
    rest = title[m.end():] if m else title
    m1 = RE_T1.match(rest)
    if m1:
        return "tm-pane", m1.group(1), "T1"
    m3 = RE_T3.match(rest)
    if m3:
        return "helper-pane", "%s Helper" % m3.group(1), "T3"
    if m:
        m2 = RE_T2.match(rest)
        if m2:
            return ("shell-pane" if "shell" in (m2.group(2) or "").lower() else "pane"), m2.group(1), "T2"
        return "pane", None, None
    word = first_word(rest)
    return "pane", word or None, "T4"


def decide_pane(ctx, title):
    kind, task, src = parse_title(title)
    role = ctx["role"]
    folder_name = os.path.basename(ctx["folder"].rstrip("/"))
    main_name = os.path.basename(ctx["main"].rstrip("/"))
    unknown = "$" in title or "`" in title  # a shell variable or substitution: the real title is not known
    if src == "T3":
        return Decision(kind, task, title)
    if role == "tm":
        own = own_task(ctx)
        if src in ("T1", "T2") and (task == own or task in quiet_todo(ctx)):
            return Decision(kind, task, title)
        return Decision(kind, own, title)
    opens, why = read_todo(ctx["main"])
    if role == "free":
        if src in ("T1", "T2"):
            return Decision(kind, task, title)
        if src == "T4" and opens is not None and task in opens:
            return Decision(kind, task, title)
        return Decision("pane" if src != "T1" else kind, folder_name, title)
    # main
    if opens is None:
        warn = "board guard: cannot read agent_todo.txt (%s); allowed" % why
        if src in ("T1", "T2"):
            return Decision(kind, task, title, warn=warn)
        return Decision("pane", folder_name, title, warn=warn)
    if src in ("T1", "T2"):
        if task in opens:
            return Decision(kind, task, title)
        if unknown:
            return Decision(kind, task, title)
        ct = child_task(ctx, task, title)
        if ct:
            return Decision(kind, task, title, block=ct[0])
        return Decision(kind, task, title, block='board guard: pane "%s" names %s, which is not an open todo task. '
                        'Run agent-file.sh todo add "%s" ... first.' % (q(title), task, task))
    if src == "T4" and task in opens:
        return Decision("pane", task, title)
    if src == "T4" and not unknown:
        ct = child_task(ctx, task, title)
        if ct:
            return Decision("pane", task, title, block=ct[0])
    if unknown:
        return Decision("pane", "%s Manager" % main_name, title)
    return Decision("pane", folder_name, title,
                    block='board guard: pane "%s" names no open todo task. Title it "<task> ..." or run '
                          'agent-file.sh todo add first.' % q(title))


def plain_hub(cwd):
    """The nearest folder up from CWD whose agent_repo.conf has managed_repos= (a hub with no git), else ''."""
    d = os.path.realpath(cwd) if os.path.isdir(cwd) else ""
    while d and d != "/":
        if "managed_repos=" in _conf_text(d):
            return d
        d = os.path.dirname(d)
    return ""


def hub_for(main):
    """The hub folder when this session's CLAUDE_PROJECT_DIR is a hub that lists the repo MAIN, else ''."""
    pd = os.environ.get("CLAUDE_PROJECT_DIR", "")
    if not pd or "managed_repos=" not in _conf_text(pd):
        return ""
    try:
        return child_module().hub_of(main, pd)[0]
    except Exception:
        return ""


def _conf_text(folder):
    try:
        with open(os.path.join(folder, "agent_repo.conf"), encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def managed_repo_dirs(hub_dir):
    """Main worktrees of the repos the hub at HUB_DIR manages (quiet)."""
    try:
        hub = child_module().main_worktree(hub_dir) if os.path.isdir(hub_dir) else hub_dir
        return [p for _, p in child_module().managed(hub, warn=False)]
    except Exception:
        return []


def _in_managed_path(path, hub):
    """The main folder of the managed repo of HUB that holds PATH (its .git included), else ''."""
    real = os.path.realpath(path)
    for m in managed_repo_dirs(hub):
        m = os.path.realpath(m)
        if real == m or real.startswith(m.rstrip("/") + "/"):
            return m
    return ""


def _managed_hit(d, pd):
    """(top, common, main) of the managed repo of the hub PD that holds folder D, else None."""
    d = os.path.realpath(d)
    while d and not os.path.isdir(d) and d != os.path.dirname(d):
        d = os.path.dirname(d)
    rc, out = git(d, "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-common-dir")
    lines = out.split("\n") if rc == 0 else []
    if len(lines) < 2:
        return None
    rc, wl = git(d, "worktree", "list", "--porcelain")
    mains = [l[9:] for l in wl.split("\n") if l.startswith("worktree ")][:1] if rc == 0 else []
    if not mains or not any(os.path.realpath(mains[0]) == os.path.realpath(p) for p in managed_repo_dirs(pd)):
        return None
    return os.path.realpath(lines[0]), os.path.realpath(lines[1]), os.path.realpath(mains[0])


def _marker_hub(d):
    """The hub named by the agent_hub marker in the git dir of the worktree that holds folder D (a file read, no git
    start), when that hub lists the worktree's repo; else ''. The marker is written by `agent-file.sh hub mark`."""
    try:
        d = os.path.realpath(d)
        for _ in range(12):
            dot = os.path.join(d, ".git")
            if os.path.isfile(dot):
                with open(dot, encoding="utf-8", errors="replace") as fh:
                    line = fh.readline().strip()
                if not line.startswith("gitdir:"):
                    return ""
                gd = line[7:].strip()
                gd = gd if os.path.isabs(gd) else os.path.join(d, gd)
                with open(os.path.join(gd, "agent_hub"), encoding="utf-8", errors="replace") as fh:
                    hub = fh.readline().strip()
                if not hub or "managed_repos=" not in _conf_text(hub):
                    return ""
                rc, wl = git(d, "worktree", "list", "--porcelain")
                main = next((l[9:] for l in wl.split("\n") if l.startswith("worktree ")), "") if rc == 0 else ""
                ok = main and any(os.path.realpath(main) == os.path.realpath(p) for p in managed_repo_dirs(hub))
                return hub if ok else ""
            if os.path.exists(dot) or d == os.path.dirname(d):
                return ""
            d = os.path.dirname(d)
    except OSError:
        pass
    return ""


def session_hub_via(payload):
    """(hub, via) of this session, ("", "") when it is no hub session. via: project (CLAUDE_PROJECT_DIR is the hub: the
    hub's own manager), ap_hub (the dispatch line of a hub task carries AP_HUB) or marker (its folder is a worktree
    the hub marked)."""
    for key, via in (("CLAUDE_PROJECT_DIR", "project"), ("AP_HUB", "ap_hub")):
        v = os.environ.get(key, "")
        if v and "managed_repos=" in _conf_text(v):
            return v, via
    for d in (str(payload.get("cwd") or ""), os.environ.get("CLAUDE_PROJECT_DIR", "")):
        hub = _marker_hub(d) if d else ""
        if hub:
            return hub, "marker"
    return "", ""


def session_hub(payload):
    return session_hub_via(payload)[0]


RE_UNRESOLVED = re.compile(r"\$(?:[A-Za-z_{(]|$)|`")
XARGS_VALUE_FLAGS = ("-I", "-J", "-L", "-n", "-P", "-s", "-E", "-d", "-a", "-R", "-S", "--max-args", "--max-procs",
                     "--replace", "--delimiter", "--arg-file", "--max-lines", "--max-chars", "--eof")


RE_DEFAULT_WORD = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*):-([^}]*)\}")
RE_REQUIRED_WORD = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*):\?[^}]*\}")
RE_SHELL_C = re.compile(r"^-[A-Za-z]*c[A-Za-z]*$")
HUB_WRAPPERS = {"xargs": XARGS_VALUE_FLAGS, "timeout": ("-s", "-k", "--signal", "--kill-after"),
                "nice": ("-n", "--adjustment"), "nohup": (), "time": ("-f", "-o", "--format", "--output"),
                "stdbuf": ("-i", "-o", "-e", "--input", "--output", "--error"), "command": ()}


def _relative_glob(w):
    return bool(w) and w[0] not in "/~-" and not RE_UNRESOLVED.search(w) and "(" not in w and ".." not in w.split("/")


def _assigned(command, env=None, depth=0):
    """{NAME: value} of the NAME=value / export NAME=value words of one Bash text (inner `sh -c` texts too), in order.
    Safe unresolved forms: a variable set from mktemp is a temp path; a `for` variable over relative globs is a
    relative path (the first glob)."""
    env = {} if env is None else env
    try:
        cmds = split_commands(command)
        for i, words in enumerate(cmds):
            if not words:
                continue
            if words[0] == "for" and len(words) >= 4 and words[2] == "in":
                vals = words[3:]
                if all(_relative_glob(w) for w in vals):
                    env[words[1]] = vals[0]
                else:
                    env.pop(words[1], None)
                continue
            aw = words[1:] if words[0] == "export" else words
            if aw and all(RE_ASSIGN.match(x) for x in aw):
                nxt = cmds[i + 1][0] if i + 1 < len(cmds) and cmds[i + 1] else ""
                for x in aw:
                    name, _, val = x.partition("=")
                    if val == "" and os.path.basename(nxt) == "mktemp":
                        env[name] = "/tmp/_mktemp"
                        continue
                    val = expand_vars(val, env)
                    if val and not RE_UNRESOLVED.search(val):
                        env[name] = val
                    else:
                        env.pop(name, None)
            elif depth < 3 and os.path.basename(words[0]) in _SHELLS:
                for k, a in enumerate(words):
                    if RE_SHELL_C.match(a) and k + 1 < len(words):
                        _assigned(words[k + 1], env, depth + 1)
                        break
    except Exception:
        pass
    return env


def _expand(v, venv):
    """V with the same-command variables, ${NAME:-word}, the environment and ~ resolved; an unset $TMPDIR is /tmp."""
    v = RE_DEFAULT_WORD.sub(lambda m: (venv or {}).get(m.group(1)) or os.environ.get(m.group(1)) or m.group(2), v)
    # ${NAME:?} / ${NAME:?msg} (the form the rm guard asks for): the value, or left as it is (unresolved) when unset
    v = RE_REQUIRED_WORD.sub(lambda m: (venv or {}).get(m.group(1)) or os.environ.get(m.group(1)) or m.group(0), v)
    v = os.path.expandvars(os.path.expanduser(expand_vars(v, venv or {})))
    return re.sub(r"\$\{TMPDIR\}|\$TMPDIR\b", "/tmp", v)


def _unwrap(c):
    """A parsed command with its leading wrappers (xargs, timeout, nice, nohup, time, stdbuf, command) and their flags
    taken off: the command they run."""
    for _ in range(8):
        flags = HUB_WRAPPERS.get(c["name"])
        if flags is None:
            return c
        args, i = c["args"], 0
        while i < len(args) and args[i].startswith("-") and args[i] != "--":
            i += 2 if args[i] in flags else 1
        if i < len(args) and args[i] == "--":
            i += 1
        if c["name"] == "timeout" and i < len(args):
            i += 1
        if i >= len(args):
            return dict(c, name="", args=[])
        c = dict(c, name=os.path.basename(args[i]).lower(), args=args[i + 1:])
    return c


def _base_dir(c, cwd, venv):
    """(folder a command runs in after its cd prefixes, True when that folder is unresolved)."""
    b = c.get("base")
    if not b:
        return cwd, False
    v = _expand(b, venv)
    return os.path.join(cwd, v), bool(RE_UNRESOLVED.search(v))


def _reaches_hub(real, pd, with_git=True):
    """True when the folder REAL is the hub, an ancestor of it, or (with_git) is, holds or sits in a managed git dir."""
    hubreal = os.path.realpath(pd)
    if real == hubreal or hubreal.startswith(real.rstrip("/") + "/"):
        return True
    if with_git:
        for m in managed_repo_dirs(pd):
            g = os.path.join(os.path.realpath(m), ".git")
            if real == g or real.startswith(g + "/") or g.startswith(real.rstrip("/") + "/"):
                return True
    return False


HUB_MERGE_MSG = ("board guard: the hub never promotes or merges a managed repo: end the task with "
                 "agent-file.sh hub end \"<task>\" (push + PR).")
RE_GH_MERGE = re.compile(r"/pulls/\d+/merge\b|/merges\b")
HUB_VALUE_FLAGS = {"push": ("-o", "--push-option", "--receive-pack", "--exec", "--repo"),
                   "branch": ("-u", "--set-upstream-to", "--contains", "--sort", "--format", "--points-at", "--merged",
                              "--no-merged"),
                   "tag": ("-m", "-F", "-u", "--message", "--file", "--contains", "--sort", "--format"),
                   "config": ("--file", "-f", "--blob"), "notes": ("-m", "-F", "-C", "-c", "--ref", "--message", "--file")}
RE_HEX = re.compile(r"^[0-9a-f]{7,40}$")


def _gh_words(args):
    """The subcommand words of a gh call, its global flags (-R/--repo and any other -flag) skipped."""
    out, k = [], 0
    while k < len(args):
        a = args[k]
        if a in ("-R", "--repo"):
            k += 2
            continue
        if a.startswith("-"):
            k += 1
            continue
        out.append(a)
        k += 1
    return out


def _positional(rest, sub=""):
    vals = HUB_VALUE_FLAGS.get(sub, ())
    out, k = [], 0
    while k < len(rest):
        a = rest[k]
        if a == "--":
            out += rest[k + 1:]
            break
        if a.startswith("-") and a != "-":
            if a in vals:
                k += 1
        else:
            out.append(a)
        k += 1
    return out


def _hubish(name):
    n = name.lstrip("+")
    for pre in ("refs/heads/", "refs/tags/", "refs/remotes/origin/", "origin/"):
        if n.startswith(pre):
            n = n[len(pre):]
            break
    return n.startswith("hub-")


def _git_kind(sub, rest):
    """None (read only) | write | ref | push | worktree-add: what a hub session's git command does."""
    flags = [a.split("=", 1)[0] for a in rest if a.startswith("-")]
    pos = _positional(rest, sub)
    if sub == "push":
        return "push"
    if sub in HUB_GIT_WRITES or sub in ("gc", "prune"):
        return "write"
    if sub == "update-ref":
        return "ref"
    if sub == "branch":
        wf = ("-d", "-D", "-m", "-M", "-c", "-C", "--delete", "--move", "--copy", "-f", "--force", "--edit-description",
              "-u", "--set-upstream-to", "--unset-upstream", "-t", "--track", "--no-track")
        if any(f in wf for f in flags):
            return "ref"
        if pos and not any(f in ("--list", "-l") for f in flags):
            return "ref"
        return None
    if sub == "tag":
        if any(f in ("-d", "--delete", "-a", "-s", "-f", "--force", "-m", "-F", "-u") for f in flags):
            return "ref"
        if pos and not any(f in ("-l", "--list", "-v", "--verify") for f in flags):
            return "ref"
        return None
    if sub == "symbolic-ref":
        return "ref" if (len(pos) >= 2 or any(f in ("-d", "--delete", "-m") for f in flags)) else None
    if sub == "worktree":
        first = pos[0] if pos else ""
        if first in ("remove", "move", "lock", "unlock"):
            return "worktree-rm"
        return None if first == "list" else ("worktree-add" if first == "add" else "write")
    if sub == "config":
        if any(f in ("--unset", "--unset-all", "--add", "--replace-all", "--edit", "-e", "--rename-section",
                     "--remove-section") for f in flags):
            return "write"
        if any(f in ("--get", "--get-all", "--get-regexp", "--list", "-l", "--get-urlmatch", "--get-color") for f in flags):
            return None
        return "write" if len(pos) >= 2 else None
    if sub == "notes":
        return None if (not pos or pos[0] in ("list", "show")) else "write"
    if sub == "fetch":
        return "fetch" if any(":" in x for x in pos[1:]) else None
    return None


def _git_parse(c, cwd, venv=None):
    """(sub, rest, work dirs, git dirs, unresolved) of one parsed git command: -C, --git-dir, --work-tree (both
    spellings) and the GIT_DIR / GIT_WORK_TREE words in front of it."""
    args = c["args"]
    work, gits, unresolved, k, sub = None, [], False, 0, None
    d = cwd

    def val(v):
        nonlocal unresolved
        v = _expand(v, venv)
        if RE_UNRESOLVED.search(v):
            unresolved = True
        return v
    if c.get("base"):
        d = os.path.join(cwd, val(c["base"]))
    for w in c.get("env", []):
        name, _, v = w.partition("=")
        if name == "GIT_DIR":
            gits.append(os.path.join(d, val(v)))
        elif name == "GIT_WORK_TREE":
            work = os.path.join(d, val(v))
    while k < len(args):
        a = args[k]
        if a == "-C" and k + 1 < len(args):
            d = os.path.join(d, val(args[k + 1]))
            k += 1
        elif a == "--git-dir" and k + 1 < len(args):
            gits.append(os.path.join(d, val(args[k + 1])))
            k += 1
        elif a == "--work-tree" and k + 1 < len(args):
            work = os.path.join(d, val(args[k + 1]))
            k += 1
        elif a.startswith("--git-dir="):
            gits.append(os.path.join(d, val(a.split("=", 1)[1])))
        elif a.startswith("--work-tree="):
            work = os.path.join(d, val(a.split("=", 1)[1]))
        elif a in ("-c", "--namespace") and k + 1 < len(args):
            k += 1
        elif not a.startswith("-"):
            sub = a
            break
        k += 1
    rest = args[k + 1:] if sub else []
    return sub, rest, [work or d], gits, unresolved


def _dir_problem(d, pd):
    """A refusal text when a write in folder D breaks the hub's rule for a managed repo, else None."""
    hit = _managed_hit(d, pd)
    if not hit:
        return None
    top, common, main = hit
    if common == os.path.join(top, ".git") or main == top:
        return ("board guard: %s is the main checkout of a repo the hub manages: the hub works there only in its "
                "own worktree on a branch hub-<task>." % one_line(top)[:120])
    rc, br = git(os.path.realpath(d) if os.path.isdir(d) else top, "rev-parse", "--abbrev-ref", "HEAD")
    if not br.strip().startswith("hub-"):
        return ("board guard: %s is on branch %s: the hub works in a managed repo only on a branch hub-<task>."
                % (one_line(top)[:120], br.strip() or "(none)"))
    return None


def _path_problem(path, cwd, pd, venv=None, via="project"):
    p = _expand(path, venv)
    if not p:
        return None
    if RE_UNRESOLVED.search(p):
        return ("board guard: a write to %s in a hub session has an unresolved $VAR, $( or backtick path: write the "
                "folder out." % one_line(path)[:80])
    p = p if os.path.isabs(p) else os.path.join(cwd, p)
    real = os.path.realpath(p)
    if os.path.basename(real) == "agent_hub":
        return "board guard: agent_hub is the hub marker of a worktree: no session writes or removes it."
    if via != "project":
        hubreal = os.path.realpath(pd)
        if real == os.path.join(hubreal, "agent_repo.conf") or (
                os.path.dirname(real) == os.path.join(hubreal, "managed") and real.endswith(".conf")):
            return ("board guard: %s holds the facts of the hub: only the hub's own manager edits it."
                    % one_line(real)[:120])
    m = _in_managed_path(real, pd)
    if m and (real == os.path.join(m, ".git") or real.startswith(os.path.join(m, ".git") + "/")):
        return ("board guard: %s is in the git dir of a repo the hub manages: the hub never writes it." % one_line(real)[:120])
    return _dir_problem(real if os.path.isdir(real) else os.path.dirname(real), pd)


def _new_branch_problem(rest):
    for k, a in enumerate(rest):
        name = None
        if a in ("-b", "-B", "-c", "-C", "--orphan") and k + 1 < len(rest):
            name = rest[k + 1]
        elif a.startswith("--orphan="):
            name = a.split("=", 1)[1]
        if name is not None and not name.startswith("hub-"):
            return ("board guard: a new branch %s in a repo the hub manages must be named hub-<task>." % one_line(name)[:80])
    return None


def _push_problem(rest, d):
    flags = [a for a in rest if a.startswith("-")]
    for f in flags:
        if f in ("--all", "--mirror", "--tags", "--prune") or f.startswith("--all"):
            return "board guard: git push %s in a repo the hub manages is refused: push only hub-<task> refs." % f
    pos = _positional(rest, "push")
    specs = pos[1:]
    if not specs:
        return ("board guard: git push with no refspec in a repo the hub manages is refused: name it, "
                "git push origin hub-<task>.")
    for spec in specs:
        sp = spec.lstrip("+")
        src, colon, dst = sp.partition(":")
        if not colon:
            dst = src
        if dst == "HEAD" and not colon or sp == "HEAD":
            rc, br = git(d, "rev-parse", "--abbrev-ref", "HEAD")
            dst = br.strip()
        if dst.startswith("refs/heads/"):
            dst = dst[len("refs/heads/"):]
        if not dst.startswith("hub-"):
            return ("board guard: git push of %s in a repo the hub manages is refused: push only hub-<task> refs."
                    % one_line(spec)[:80])
    return None


def _remote_managed(rest, d, pd):
    """True when the remote of a push (a path, a file:// URL, the origin URL of a managed repo, or a remote name for
    one of those) is a repo the hub manages."""
    pos = _positional(rest, "push")
    remote = pos[0] if pos else ""
    if not remote:
        return False
    urls = [remote]
    code, url = git(d, "remote", "get-url", remote)
    if code == 0 and url.strip():
        urls.append(url.strip())
    origins = []
    for m in managed_repo_dirs(pd):
        code, ou = git(m, "remote", "get-url", "origin")
        if code == 0 and ou.strip():
            origins.append(ou.strip())
    for u in urls:
        path = os.path.expanduser(u[7:] if u.startswith("file://") else u)
        if os.path.isabs(path) or path.startswith(".") or os.path.isdir(os.path.join(d, path)):
            if _in_managed_path(path if os.path.isabs(path) else os.path.join(d, path), pd):
                return True
        if u in origins:
            return True
    return False


def _fetch_problem(rest):
    for spec in _positional(rest, "fetch")[1:]:
        src, colon, dst = spec.lstrip("+").partition(":")
        if not colon or not dst or dst.startswith("refs/remotes/"):
            continue
        if dst.startswith("refs/heads/"):
            dst = dst[len("refs/heads/"):]
        if not dst.startswith("hub-"):
            return ("board guard: git fetch into the local ref %s in a repo the hub manages is refused: fetch only into "
                    "hub-<task> refs." % one_line(dst)[:80])
    return None


def _ref_problem(rest, sub=""):
    for a in _positional(rest, sub):
        if not (_hubish(a) or a == "HEAD" or RE_HEX.match(a)):
            return ("board guard: %s is not a hub-<task> ref: the hub changes only hub-<task> branches and tags in a "
                    "repo it manages." % one_line(a)[:80])
    return None


def _git_problem(c, cwd, pd, venv=None):
    sub, rest, works, gits, unresolved = _git_parse(c, cwd, venv)
    kind = _git_kind(sub, rest) if sub else None
    if kind is None:
        return None
    if unresolved:
        return ("board guard: git %s with an unresolved $VAR path in a hub session: write the folder out "
                "(the hub cannot tell which repo it is)." % sub)
    here = any(_managed_hit(w, pd) or _in_managed_path(w, pd) for w in works) or \
        any(_in_managed_path(g, pd) for g in gits)
    if kind == "push":
        return _push_problem(rest, works[0]) if (here or _remote_managed(rest, works[0], pd)) else None
    if kind == "fetch":
        return _fetch_problem(rest) if here else None
    if kind == "worktree-rm":
        if not here:
            return None
        pos = _positional(rest, "worktree")
        targets = pos[1:2] if pos[:1] == ["move"] else pos[1:]
        for t in targets:
            p = _dir_problem(os.path.join(works[0], _expand(t, venv)), pd)
            if p:
                return p
        return None
    if kind == "worktree-add":
        return _new_branch_problem(rest) if here else None
    for w in works:
        p = _dir_problem(w, pd)
        if p:
            return p
    for g in gits:
        m = _in_managed_path(g, pd)
        if m:
            return ("board guard: %s is the git dir of the main checkout of a repo the hub manages: the hub works there "
                    "only in its own worktree on a branch hub-<task>." % one_line(g)[:120])
    if here and sub in ("checkout", "switch"):
        return _new_branch_problem(rest)
    if here and kind == "ref":
        return _ref_problem(rest, sub)
    return None


def hub_write_block(payload):
    """hub-repo-mode: a session of a hub (the hub itself, a session of its tasks) never writes in a managed repo's main
    checkout or git dir, in one of its worktrees only on a branch hub-<task>; it changes only hub-<task> refs, pushes
    only hub-<task> refs, and never promotes or merges there; no session removes the marker of a hub worktree, and a
    session of a task never edits the hub's facts. A BLOCK line, else None."""
    pd, via = session_hub_via(payload)
    if not pd:
        return None
    tool = payload.get("tool_name")
    tin = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    cwd = payload.get("cwd") or os.getcwd()
    if tool in WRITE_TOOLS:
        path = str(tin.get(WRITE_TOOLS[tool]) or "")
        return _path_problem(path, cwd, pd, None, via) if path else None
    if tool != "Bash":
        return None
    command = str(tin.get("command") or "")
    venv = _assigned(command)
    for op, opts in bash_launches(command):
        if op == "create" and opts.get("worktree"):          # a pane into a marked worktree must carry AP_HUB
            wtp = path_value(opts["worktree"])
            mh = _marker_hub(wtp) if os.path.isdir(wtp) else ""
            m = re.search(r"AP_HUB=['\"]?([^\s'\"]+)", opts.get("command", ""))
            if mh and not (m and os.path.realpath(m.group(1)) == os.path.realpath(mh)):
                return ("board guard: %s is a hub worktree: start its Claude with AP_HUB=%s in --command "
                        "(AGENT_ROLE=task-manager AP_HUB=<hub> claude ...)." % (one_line(wtp)[:100], mh))

    def check(c0, depth=0):
        c = _unwrap(c0)
        name = c["name"]
        d, bad = _base_dir(c, cwd, venv)
        if name == "gh":
            words = _gh_words(c["args"])
            if words[:2] == ["pr", "merge"] or (words[:1] == ["api"] and any(RE_GH_MERGE.search(a) for a in c["args"])):
                return HUB_MERGE_MSG
        if name == "agent-promote.sh" or (name in _SHELLS and any(
                os.path.basename(a) == "agent-promote.sh" for a in c["args"])):
            if bad or _managed_hit(d, pd) or _in_managed_path(d, pd):
                return HUB_MERGE_MSG
        if name == "git":
            p = _git_problem(c, cwd, pd, venv)
            if p:
                return p
        if via != "project":
            if name == "find":
                a = c["args"]
                acts = any(x == "-delete" for x in a) or any(
                    x in ("-exec", "-execdir", "-ok", "-okdir") and k + 1 < len(a)
                    and os.path.basename(a[k + 1]) in ("rm", "rmdir", "unlink", "shred", "mv") for k, x in enumerate(a))
                if acts:
                    starts = []
                    for x in a:
                        if x.startswith(("-", "(", "!")):
                            break
                        starts.append(x)
                    for x in starts or ["."]:
                        xe = _expand(x, venv)
                        if RE_UNRESOLVED.search(xe) or _reaches_hub(os.path.realpath(os.path.join(d, xe)), pd):
                            return ("board guard: find with -delete or -exec rm over %s would reach the hub, its marker "
                                    "or a managed git dir: refused." % one_line(x)[:80])
            if name in ("rm", "rmdir", "mv", "unlink", "shred"):
                a = c["args"]
                srcs = [x for k, x in enumerate(a) if not x.startswith("-") and not (k and a[k - 1] in ("-t", "--target-directory"))]
                if name == "mv" and not any(x in ("-t", "--target-directory") or x.startswith("--target-directory=")
                                            for x in a):
                    srcs = srcs[:-1]          # the destination of a mv is a place, not something moved
                for x in srcs:
                    xe = _expand(x, venv)
                    if not RE_UNRESOLVED.search(xe) and _reaches_hub(os.path.realpath(os.path.join(d, xe)), pd, False):
                        return "board guard: %s is the hub folder (or holds it): a hub task never removes or moves it." \
                            % one_line(x)[:80]
        if name in _SHELLS and c0["name"] != name and depth < 3:     # sh -c behind xargs / timeout / ...
            for k, a in enumerate(c["args"]):
                if RE_SHELL_C.match(a) and k + 1 < len(c["args"]):
                    for sc in _walk(c["args"][k + 1], c.get("base"), 0, True, None, True):
                        r = check(sc, depth + 1)
                        if r:
                            return r
                    break
        return None

    for c in _walk(command, strict=True):
        r = check(c)
        if r:
            return r
    for t in bash_write_targets(command, strict=True):
        p = _path_problem(t, cwd, pd, venv, via)
        if p:
            return p
    return None


def decide_worktree(ctx, name, repo=""):
    if ctx["role"] != "main" or not name:
        return Decision("", "", "")
    opens, why = read_todo(ctx["main"])
    own_hub = (not repo) or (repo.startswith("path:") and os.path.realpath(repo[5:]) == os.path.realpath(ctx["main"]))
    if not own_hub and managed_repo_dirs(ctx["main"]):
        if not name.startswith("hub-"):
            return Decision("", "", "", block='board guard: worktree "%s" in a repo the hub manages must be named '
                                              'hub-<task>.' % q(name))
        name = name[4:]
    if opens is None:
        return Decision("", "", "", warn="board guard: cannot read agent_todo.txt (%s); allowed" % why)
    if name in opens:
        return Decision("", "", "")
    ct = child_task(ctx, name, name)
    if ct:
        return Decision("", "", "", block=ct[0])
    return Decision("", "", "", block='board guard: worktree "%s" is not an open todo task. Run agent-file.sh todo '
                                      'add "%s" ... first.' % (q(name), name))


# ------------------------------------------------------------------ the events

def make_context(payload):
    cwd = payload.get("cwd") or os.getcwd()
    if not isinstance(cwd, str) or not cwd:
        cwd = os.getcwd()
    rc, out = git(cwd, "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-dir", "--git-common-dir")
    plain = ""
    if rc not in (0, None):
        plain = plain_hub(cwd)       # a hub that is a plain folder: no git, its seat and files in the folder
        if not plain:
            return None
    elif rc != 0:
        return None
    if plain:
        folder, gitdir, common, main = plain, os.path.join(plain, ".auto-pipeline"), os.path.join(plain, ".auto-pipeline"), plain
    else:
        lines = out.split("\n")
        if len(lines) < 3 or not lines[0]:
            return None
        folder, gitdir, common = lines[0], lines[1], lines[2]
        rc, out = git(cwd, "worktree", "list", "--porcelain")
        main = None
        if rc == 0:
            for line in out.split("\n"):
                if line.startswith("worktree "):
                    main = line[9:]
                    break
    managed_main = ""
    if main:
        hub = hub_for(main)
        if hub:      # hub-repo-mode: a hub session in a managed repo's worktree works on the hub's board and seat
            rc, hc = git(hub, "rev-parse", "--path-format=absolute", "--git-common-dir")
            if rc != 0 or not hc.strip():
                hc = os.path.join(hub, ".auto-pipeline")      # a plain-folder hub: no git, state_dir
            if rc is not None and os.path.isfile(os.path.join(hub, "agent_todo.txt")):
                managed_main, main, common = main, hub, hc.strip()
    if not main or not os.path.isfile(os.path.join(main, "agent_todo.txt")):
        return None
    ctx = {"folder": folder, "gitdir": gitdir, "common": common, "main": main,
           "keep": read_conf(main), "now": now_str(), "pid": session_pid(), "managed_main": managed_main}
    ctx["role"] = find_role(payload, ctx)
    return ctx


def model_header(ctx, text, transcript, sid=""):
    """(block, note) of model-floor (requirements/model-floor.md): an order's header must be the sender's current
    model (the effort is not compared), and a main manager under the floor needs the owner's MODEL OK."""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        old = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            if here not in sys.path:
                sys.path.insert(0, here)
            import agent_model
        finally:
            sys.dont_write_bytecode = old
        block, note = agent_model.header_verdict(text, transcript)
        if not block and note is None and agent_model.HEADER.match(text or ""):
            block = agent_model.below_floor_verdict(ctx["common"], transcript, ctx["role"], sid)
        return block, note
    except Exception:
        return None, None


def key_of(tid, n):
    """The record key of the n-th (1-based) create of one Bash call."""
    tid = tid or "toolu_none_%d" % int(time.time())
    return tid if n == 1 else "%s#%d" % (tid, n)


# ------------------------------------------------------------------ protected paths (relay-verify hardening)

HUB_GIT_WRITES = ("commit", "add", "rm", "mv", "checkout", "switch", "reset", "merge", "rebase", "cherry-pick", "pull",
                  "restore", "clean", "revert", "stash", "apply", "am")
WRITE_TOOLS = {"Write": "file_path", "Edit": "file_path", "NotebookEdit": "notebook_path"}
PROTECT_WHY = "agents never write transcripts, the plugin, a pack's bin, the CEO registry or the owner-word records"
OWNER_RECORDS = ("agent_owner_claims.json", "agent_owner_words.json", "agent_task_blocks.json")
_SKIP_PREFIX = {"sudo", "command", "env", "time", "nohup", "exec", "builtin", "then", "do", "else", "if", "while",
                "until", "elif", "!", "{", "}"}


def _config_homes():
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from agent_owner_order import config_homes
        return config_homes()
    except Exception:
        import glob
        home = os.path.expanduser("~")
        out = [os.environ["CLAUDE_CONFIG_DIR"]] if os.environ.get("CLAUDE_CONFIG_DIR") else []
        out.append(os.path.join(home, ".claude"))
        out.extend(sorted(glob.glob(os.path.join(home, "Library", "Application Support", "orca",
                                                 "claude-profiles", "*", "home"))))
        return out


_HOMES = {}     # the real paths of the config homes, read once per run (run() clears it)


def _real_homes():
    key = (os.environ.get("HOME"), os.environ.get("CLAUDE_CONFIG_DIR"))
    if key not in _HOMES:
        _HOMES[key] = [os.path.realpath(os.path.expandvars(os.path.expanduser(h))) for h in _config_homes()]
    return _HOMES[key]


def _under(path, base):
    return path == base or path.startswith(base.rstrip("/") + "/")


def protected_path(path, cwd):
    """Why `path` is protected (a short text), or None. Compared case-folded: macOS volumes ignore case."""
    if not path:
        return None
    if os.path.basename(path.rstrip("/")).lower().startswith("agent_plugin_live_"):
        return "pack-dual live marker"   # <git common dir>/agent_plugin_live_*: only the plugin's own hooks write it
    path = os.path.expandvars(os.path.expanduser(path))
    if not os.path.isabs(path):
        path = os.path.join(cwd or os.getcwd(), path)
    real = os.path.realpath(path)
    low = real.lower()
    if os.path.basename(low) in OWNER_RECORDS:
        return "owner record"   # transcript-retention: the gate trusts these files in place of the chat; only the plugin's scripts write them
    homes = list(_real_homes())
    m = re.match(r"^(.*/Library/Application Support/orca/claude-profiles/[^/]+/home)(/|$)", real, re.I)
    if m:   # an Orca profile home that does not exist (yet) is a config home too
        homes.append(m.group(1))
    for h in homes:
        h = h.lower()
        proj = os.path.join(h, "projects")
        if _under(low, proj):
            parts = low[len(proj):].strip("/").split("/")
            if not (len(parts) >= 2 and parts[1] == "memory"):
                return "transcript dir"
        if _under(low, os.path.join(h, "plugins")):
            return "plugin dir"
    reg_dir = os.path.join(os.path.realpath(os.path.expanduser("~")), ".auto-pipeline").lower()
    if low in (reg_dir, os.path.join(reg_dir, "ceo.json")):
        return "CEO registry"
    for cand in (low, os.path.abspath(path).lower()):   # a pack bin: any repo's .claude/auto-pipeline/bin
        if "/.claude/auto-pipeline/bin/" in cand.rstrip("/") + "/":
            return "pack bin"
    return None


def _strip_heredocs(text):
    out, end = [], None
    for line in text.split("\n"):
        if end is not None:
            if line.strip() == end:
                end = None
            continue
        out.append(line)
        m = re.search(r"<<-?\s*(?:'([^']+)'|\"([^\"]+)\"|\\?([A-Za-z0-9_]+))", line)
        if m and "<<<" not in line:
            end = m.group(1) or m.group(2) or m.group(3)
    return "\n".join(out)


def _tokens(text):
    """Shell-ish tokens: ("sep",), ("redir", op), ("word", text)."""
    toks, cur, has, i, n = [], [], False, 0, len(text)

    def flush():
        nonlocal cur, has
        if has:
            toks.append(("word", "".join(cur)))
        cur, has = [], False

    while i < n:
        c = text[i]
        if c in " \t\r":
            flush()
        elif c in ";\n()":
            flush()
            toks.append(("sep", c) if c in "()" else ("sep",))
        elif c == "|":
            flush()
            toks.append(("sep",))
            if text[i + 1:i + 2] in ("|", "&"):
                i += 1
        elif c == "&":
            if text[i + 1:i + 2] == ">":
                flush()
                i += 1
                if text[i + 1:i + 2] == ">":
                    i += 1
                toks.append(("redir", "&>"))
            else:
                flush()
                toks.append(("sep",))
                if text[i + 1:i + 2] == "&":
                    i += 1
        elif c in "<>":
            if has and "".join(cur).isdigit():
                cur, has = [], False
            else:
                flush()
            op = c
            while text[i + 1:i + 2] in ("<", ">", "|", "&") and len(op) < 3:
                if c == "<" and text[i + 1] != "<":
                    break
                i += 1
                op += text[i]
            toks.append(("redir", op))
        elif c == "'":
            j = text.find("'", i + 1)
            j = n if j < 0 else j
            cur.append(text[i + 1:j])
            has = True
            i = j
        elif c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                if text[j] == "\\" and j + 1 < n:
                    j += 1
                    if text[j] == "\n":       # a backslash-newline is dropped, as the shell does
                        j += 1
                        continue
                cur.append(text[j])
                j += 1
            has = True
            i = j
        elif c == "\\" and i + 1 < n:
            i += 1
            if text[i] != "\n":              # a backslash-newline is dropped, as the shell does
                cur.append(text[i])
                has = True
        else:
            cur.append(c)
            has = True
        i += 1
    flush()
    return toks


_SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
_ASSIGN_VERBS = {"assign", "unassign", "hook", "pretool", "_wait"}
RE_REG_IMPORT = re.compile(r"\b(?:import|from)\s+agent_ceo_registry\b", re.I)
VAR_WORDS = (".auto-pipeline", ".claude/auto-pipeline/bin", "agent_plugin_live_",
             "agent_owner_", "agent_task_blocks")
VAR_DIR_WORDS = ("/projects/", "/plugins/")        # count only next to the Claude config home
VAR_HOME_WORDS = (".claude", "claude-profiles", "claude_config_dir")


def _rel(base, t):
    """A relative write target read from the folder a `cd` prefix moved to."""
    return t if not base or t[:1] in ("/", "~", "$") else os.path.join(base, t)


def _assign_hit(name, args):
    """True when this command runs the CEO assign paths (only the owner's typed command may, via the hook)."""
    plain = [a for a in args if not a.startswith("-")]
    if name == "agent_ceo_registry.py":
        return True
    if name == "agent-ceo.sh":
        return bool(plain) and plain[0].lower() in _ASSIGN_VERBS
    if name in _SHELLS or name.startswith("python"):
        for k, a in enumerate(args):
            b = os.path.basename(a).lower()
            if b in ("agent_ceo_registry.py", "agent_ceo_registry"):
                return True
            if b == "agent-ceo.sh":
                rest = [x for x in args[k + 1:] if not x.startswith("-")]
                return bool(rest) and rest[0].lower() in _ASSIGN_VERBS
    return False


def _wrapped_assign(w):
    """True when agent-ceo.sh appears anywhere in this simple command (behind env, nice, timeout, xargs, sudo ...)
    and the first word after it that is no option is assign, unassign or hook."""
    for k, a in enumerate(w):
        if os.path.basename(a).lower() == "agent-ceo.sh":
            rest = [x for x in w[k + 1:] if not x.startswith("-")]
            if rest and rest[0].lower() in _ASSIGN_VERBS:
                return True
    return False


UNKNOWN_DIR = "$UNKNOWN_DIR"       # the folder of a popd / cd - nobody can know: unresolved in a hub session
_NOTSET = object()


def _cd_step(name, args, base, prev, stack, strict):
    """(new base, new previous folder) after one cd / pushd / popd; STACK is the pushd stack. The earlier folder that
    cannot be known (popd with no pushd, pushd +N / -n, cd - with no earlier cd) is UNKNOWN_DIR when STRICT (a hub
    session fails closed on it), else None (the cwd: what the readers always did)."""
    unk = UNKNOWN_DIR if strict else None
    dirs = [a for a in args if a != "--" and not (a.startswith("-") and a != "-")]
    flags = [a for a in args if a.startswith("-") and a not in ("-", "--")]
    plus = any(re.match(r"^\+\d+$", a) for a in args)
    if name == "popd":
        if flags or plus or not stack:
            return unk, base
        return stack.pop(), base
    if name == "pushd":
        stack.append(base)
        if flags or plus or not dirs:
            return unk, base
        return _rel(base, dirs[0]), base
    if dirs == ["-"]:
        return (unk if prev is _NOTSET else prev), base
    if dirs:
        return _rel(base, dirs[0]), base
    return base, prev


def _scan(command, base, depth, out, hits, strict=False):
    stack, prev = [], _NOTSET
    segs, words, redirs, swallow = [], [], [], False
    for t in _tokens(_strip_heredocs(command)):
        if t[0] == "sep":
            segs.append((words, redirs))
            words, redirs, swallow = [], [], False
            if len(t) > 1:
                segs.append((t[1], None))        # a parenthesis: the folder is saved at ( and given back at )
        elif t[0] == "redir":
            swallow = t[1]
        elif swallow:
            op, swallow = swallow, False
            if ">" in op and not (op.endswith("&") and (t[1].isdigit() or t[1] == "-")):
                redirs.append(t[1])
        else:
            words.append(t[1])
    segs.append((words, redirs))
    saved = []
    for w, redirs in segs:
        if redirs is None:
            if w == "(":
                saved.append((base, list(stack), prev))
            elif saved:
                base, st, prev = saved.pop()
                stack[:] = st
            continue
        out += [_rel(base, r) for r in redirs]
        while w and (w[0] in _SKIP_PREFIX or RE_ASSIGN.match(w[0])):
            w = w[1:]
        if not w:
            continue
        name = os.path.basename(w[0]).lower()
        args = w[1:]
        if name in ("cd", "pushd", "popd"):
            base, prev = _cd_step(name, args, base, prev, stack, strict)
            continue
        if name == "dirs":
            if "-c" in args:
                stack.clear()
            continue
        if _assign_hit(name, args) or _wrapped_assign(w):
            hits.append(name)
        if depth < 4:
            inner = None
            if name in _SHELLS:
                for k, a in enumerate(args):
                    if re.match(r"^-[A-Za-z]*c[A-Za-z]*$", a):
                        rest = [x for x in args[k + 1:] if not x.startswith("-")]
                        inner = rest[0] if rest else None
                        break
            elif name == "eval":
                inner = " ".join(args)
            if inner:
                _scan(inner, base, depth + 1, out, hits, strict)
        add = lambda ts: out.extend(_rel(base, x) for x in ts)  # noqa: E731
        opts = [a for a in args if a.startswith("-") and a != "-"]
        plain = [a for a in args if not (a.startswith("-") and a != "-")]
        if name == "tee":
            add(plain)
        elif name in ("cp", "mv", "install", "ln", "link"):
            tdir = None
            for k, a in enumerate(args):
                if a == "-t" and k + 1 < len(args):
                    tdir = args[k + 1]
                elif a.startswith("--target-directory="):
                    tdir = a.split("=", 1)[1]
                elif re.match(r"^-[A-Za-z]*t.+", a) and not a.startswith("--") and name != "ln":
                    tdir = a[a.index("t") + 1:]
            if tdir:
                add([tdir])
                plain = [a for a in plain if a != tdir]
            elif plain:
                add([plain[-1]])
            if name == "link":
                linked = True
            elif name == "ln":
                linked = not any(a == "--symbolic" or (re.match(r"^-[A-Za-z]*s", a) and not a.startswith("--"))
                                 for a in args)
            else:
                linked = name == "cp" and any(a == "--link" or (re.match(r"^-[A-Za-z]*l", a) and not
                                                                  a.startswith("--")) for a in args)
            if linked:   # a hard link to a protected file writes through it: its sources count as targets too
                add(plain if (tdir or len(plain) < 2) else plain[:-1])
            if name == "mv":
                add(plain[:-1] if not tdir else plain)
        elif name == "rsync":
            if len(plain) >= 2:
                add([plain[-1]])
        elif name in ("curl", "wget"):
            for k, a in enumerate(args):
                if name == "curl":
                    if a in ("-o", "--output") and k + 1 < len(args):
                        add([args[k + 1]])
                    elif a.startswith("--output="):
                        add([a.split("=", 1)[1]])
                    elif re.match(r"^-[A-Za-z]*o.+", a) and not a.startswith("--"):
                        add([a[a.index("o") + 1:]])
                else:
                    if a in ("-O", "--output-document", "-P", "--directory-prefix") and k + 1 < len(args):
                        add([args[k + 1]])
                    elif a.startswith(("--output-document=", "--directory-prefix=")):
                        add([a.split("=", 1)[1]])
                    elif a.startswith(("-O", "-P")) and len(a) > 2 and not a.startswith("--"):
                        add([a[2:]])
        elif name in ("rm", "rmdir", "touch", "unlink", "shred"):
            add(plain)
        elif name in ("truncate", "chmod", "chown", "chgrp"):
            skip = set()
            for k, a in enumerate(args):
                if name == "truncate" and a in ("-s", "-r", "--size", "--reference") and k + 1 < len(args):
                    skip.add(args[k + 1])
            rest = [a for a in plain if a not in skip]
            add(rest[1:] if name != "truncate" else rest)
        elif name in ("sed", "perl"):
            if any(re.match(r"^-[A-Za-z]*i", o) and not o.startswith("--") or o.startswith("--in-place")
                   for o in opts):
                add(plain)
        elif name == "dd":
            add([a[3:] for a in args if a.startswith("of=")])


def bash_write_targets(command, hits=None, strict=False):
    """Paths one Bash line writes to (the destinations only; reads are never listed). `hits` collects the
    names of CEO assign-path commands found."""
    out = []
    _scan(command, None, 0, out, [] if hits is None else hits, strict)
    return out


RE_CLAUDE_RESUME = re.compile(r"(?:^|[\s;&|(`'\"/])claude\b[^|;&\n]*?(?:--resume\b|\s-r\b)", re.I)
RE_CLAUDE_WORD = re.compile(r"(?:^|[\s;&|(`'\"/])claude(?:\s|$)", re.I)
RE_ORCA_CREATE = re.compile(r"\borca\s+terminal\s+create\b", re.I)


def ceo_resume_block(command):
    """A BLOCK line when this Bash command could start a claude resume of the registered CEO session (an agent making
    a live CEO without the owner): it names the registered session id or ceo.json together with a claude launch
    (`claude --resume` / `-r`, any claude word, or `orca terminal create`). A resume never re-binds by itself (the
    owner types the assign), so this only keeps an agent from reading the id to start the owner's session."""
    low = command.lower()
    sid = ""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import agent_ceo_registry as reg
        if os.path.isfile(reg.registry_path()):
            sid = str((reg.read_registry() or {}).get("session") or "")
    except Exception:
        sid = ""
    if not ("ceo.json" in low or (len(sid) >= 8 and sid.lower() in low)):
        return None
    if RE_CLAUDE_RESUME.search(command) or RE_CLAUDE_WORD.search(command) or RE_ORCA_CREATE.search(command):
        return ("board guard: protected CEO registry: a command that names the CEO session or ceo.json never also "
                "launches claude or an orca terminal (an agent never starts the owner's CEO session)")
    return None


def protected_block(payload):
    """A BLOCK line when this PreToolUse call writes into a protected path, else None."""
    tool = payload.get("tool_name")
    tin = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    cwd = payload.get("cwd") or os.getcwd()
    if tool in WRITE_TOOLS:
        paths = [str(tin.get(WRITE_TOOLS[tool]) or "")]
    elif tool == "Bash":
        command = str(tin.get("command") or "")
        why_resume = ceo_resume_block(command)
        if why_resume:
            return why_resume
        hits = []
        paths = bash_write_targets(command, hits)
        if hits or RE_REG_IMPORT.search(command):
            return ("board guard: protected CEO registry %s: only the owner's own typed command assigns the CEO"
                    % (hits[0] if hits else "agent_ceo_registry"))
        low = command.lower()
        named = any(w in low for w in VAR_WORDS) or (
            any(w in low for w in VAR_DIR_WORDS) and any(w in low for w in VAR_HOME_WORDS))
    else:
        return None
    for path in dict.fromkeys(paths):      # each different target once
        why = protected_path(path, cwd)
        if not why and tool == "Bash" and named and re.search(r"\$[A-Za-z_{(]|`|\$\(",
                                                             os.path.expandvars(os.path.expanduser(path))):
            why = "variable write target"
        if (not why and tool == "Bash" and re.search(r"agent_owner_|agent_task_blocks", path)
                and re.search(r"[*?\[{]", path)):
            why = "glob write target"                    # .git/agent_owner_*.json names an owner record by pattern
        if why:
            if why == "pack-dual live marker":
                return ("board guard: protected %s %s: agents never write the agent_plugin_live_* marker"
                        % (why, one_line(path)[:120]))
            return "board guard: protected %s %s: %s" % (why, one_line(path)[:120], PROTECT_WHY)
    return None


RE_CEO_CMD = re.compile(r"/auto-pipeline:(?:un)?assign-ceo", re.I)


_RE_SEQ = re.compile(r"(-?\d+|[A-Za-z])\.\.(-?\d+|[A-Za-z])(?:\.\.(-?\d+))?$")    # used with .match


def _seq_items(inner, cap):
    """Items of a {x..y[..step]} group (integers or single letters, either direction); None when it is no sequence;
    False when it holds more than cap items, or a number of over 18 digits (int() raises on a very long one, and a
    check that raises lets the call through)."""
    m = _RE_SEQ.match(inner)
    if not m:
        return None
    a, b, st = m.group(1), m.group(2), m.group(3)
    if a.lstrip("-").isdigit() != b.lstrip("-").isdigit():
        return None
    num = a.lstrip("-").isdigit()
    if any(len(v.lstrip("-")) > 18 for v in (a, b, st) if v):
        return False
    x, y = (int(a), int(b)) if num else (ord(a), ord(b))
    step = abs(int(st)) if st and int(st) else 1
    if abs(y - x) // step + 1 > cap:
        return False
    rng = range(x, y + 1, step) if x <= y else range(x, y - 1, -step)
    return [str(v) if num else chr(v) for v in rng]


_RE_DQ = re.compile(r"\$'((?:[^'\\]|\\.)*)'", re.S)
_RE_DQ_ESC = re.compile(r"\\(x[0-9A-Fa-f]{1,2}|[0-7]{1,3}|u[0-9A-Fa-f]{1,4}|U[0-9A-Fa-f]{1,8}|c.|.)", re.S)
_DQ_ONE = {"a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v"}


def _dq_one(m):
    e = m.group(1)
    try:
        if e[0] in "xuU" and len(e) > 1:
            return chr(int(e[1:], 16))
        if e[0] in "01234567":
            return chr(int(e, 8) & 255)
        if e[0] == "c" and len(e) == 2:
            return chr(ord(e[1]) & 31)
    except (ValueError, OverflowError):
        return ""
    return _DQ_ONE.get(e, e)


def _dollar_quotes(text):
    """Decode every $'...' part the way bash and zsh do."""
    return _RE_DQ.sub(lambda m: _RE_DQ_ESC.sub(_dq_one, m.group(1)), text)


_RE_BRACE = re.compile(r"[{},]")


def _brace_pairs(t):
    """{index of a "{": (index of its "}", [indexes of the commas at its own depth])} of every matched pair; one pass."""
    pairs, stack = {}, []
    for m in _RE_BRACE.finditer(t):
        c = m.group()
        if c == "{":
            stack.append((m.start(), []))
        elif not stack:
            continue
        elif c == "}":
            i, cuts = stack.pop()
            pairs[i] = (m.start(), cuts)
        else:
            stack[-1][1].append(m.start())
    return pairs


def _group_items(t, i, j, cap):
    """_seq_items of t[i+1:j], matched in place first: a deep nest is never copied group by group."""
    return _seq_items(t[i + 1:j], cap) if _RE_SEQ.match(t, i + 1, j) else None


def _over_cap(t, pairs, cap):
    """True when the groups that are in no other expandable group already give more than cap variants (their counts
    multiply), or when one of them is a sequence of more than cap items."""
    total, past = 1, -1
    for i in sorted(pairs):
        if i < past:
            continue
        j, cuts = pairs[i]
        if cuts:
            count = len(cuts) + 1
        else:
            items = _group_items(t, i, j, cap)
            if items is False:
                return True
            if items is None:
                continue
            count = len(items)
        total, past = total * count, j
        if total > cap:
            return True
    return False


def _brace_variants(text, cap=64):
    """Bash brace expansion of {a,b,...} (nested, several groups): the list of variants, or None above cap."""
    if _over_cap(text, _brace_pairs(text), cap):
        return None
    todo, out = [text], []
    while todo:
        t = todo.pop()
        pairs = _brace_pairs(t)
        for i in sorted(pairs):
            j, cuts = pairs[i]
            if cuts:
                pts = [i] + cuts + [j]
                alts = [t[pts[k] + 1:pts[k + 1]] for k in range(len(pts) - 1)]
            else:
                alts = _group_items(t, i, j, cap)
                if alts is False:
                    return None
                if alts is None:
                    continue
            for alt in alts:
                todo.append(t[:i] + alt + t[j + 1:])
            break
        else:
            out.append(t)
        if len(out) + len(todo) > cap:
            return None
    return out


def _ceo_norm(t):
    return re.sub(r"[^a-z:]", "", t.lower())


_RE_BENIGN_WORD = re.compile(
    r"(?<![\w{}'\"\\])(?:last_assistant_message|assistants|assistant|assisted|assist|assign-child-repo)(?![\w{}'\"\\])")


def _strip_benign(w, text):
    """w without its benign words, but only when the whole command is one simple read command: none of $ ` | < > ;
    & ( ) [ * ? or a newline (a glob can pick letters out of a benign word), and the first word (after an optional time) is grep, rg, ls, cat, head, tail, wc or stat.
    Anything else could rewrite a benign word into the command, so w stays unchanged and the old block holds."""
    return _RE_BENIGN_WORD.sub(" ", w) if _simple_read(text) else w


def _simple_read(text):
    return not re.search(r"[$`|<>;&()\[*?\n]", text) \
        and bool(re.match(r"\s*(?:time\s+)?(?:grep|rg|ls|cat|head|tail|wc|stat)\s", text))


def _ceo_old_fallback(text):
    """The old fallback, kept so nothing it blocked gets through: the plugin path and the letters "assi" in the
    normalised text, after whole literal brace-free benign words are removed from the raw text."""
    n = _ceo_norm(_strip_benign(text, text))
    return "autopipel" in n and "assi" in n


_RE_WORD_SPLIT =re.compile(r"\$\{IFS\}|\$IFS|[\s;&|<>()]+")


def _in_order(low, name="assignceo"):
    """True when the letters of name stand in low in this order, anything between."""
    p = 0
    for c in name:
        p = low.find(c, p) + 1
        if not p:
            return False
    return True


def _fold_groups(low):
    """low with every brace group (with all it holds) turned into one "*"; one pass over the matched pairs."""
    out, p, pairs = [], 0, _brace_pairs(low)
    for i in sorted(pairs):
        if i >= p:
            out.extend((low[p:i], "*"))
            p = pairs[i][0] + 1
    out.append(low[p:])
    return "".join(out)


def _ceo_fallback_hit(text):
    """The whole command is over the brace cap: split it into shell words (whitespace, ; & | < > ( ), ${IFS}), expand
    each word on its own and run the exact match on every variant. A single word that is still over the cap and
    holds the letters of the assign name in order (braces removed) is blocked, fail closed."""
    simple = _simple_read(text)
    for w in _RE_WORD_SPLIT.split(text):
        if not w:
            continue
        variants = _brace_variants(w)
        if variants is None:
            low = (_RE_BENIGN_WORD.sub(" ", w) if simple else w).lower()
            if _in_order(re.sub(r"[^a-z]", "", low)):
                return True
            # a group may hold any text: a sequence like {a..z} stands for every letter
            if re.search(r"\*?".join("(?:%s|\\*)" % c for c in "assignceo"), re.sub(r"[^a-z*]", "", _fold_groups(low))):
                return True
        elif any("autopipeline:assignceo" in n or "autopipeline:unassignceo" in n
                 for n in map(_ceo_norm, variants)):
            return True
    return False


# guard-ceo-text-false-hit: a let-through decision, so this lexer is its own, strict and small. split_commands,
# cut_heredocs, _tokens and _walk read loosely (good to block, unsafe to let through) and are not used here.
# the hook has a few seconds and a hook that times out lets the call through: a refusal stays fast at any length
CEO_TEXT_LIMIT = 16 * 1024      # characters outside heredoc bodies
CEO_REDIRECT_LIMIT = 20         # redirects of any form in one command string
_CEO_NULL = re.compile(r">[ \t]*/dev/null(?=[ \t\n;|&]|$)")
_CEO_PLAIN = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_./:@%+,=~^-")
_CEO_HEADS = frozenset(("true", "cat", "head", "tail", "wc", "ls", "echo"))
_CEO_SEARCH = frozenset(("grep", "egrep", "fgrep", "rg"))
_CEO_FLAG = re.compile(r"--|-[abcehilnoqrsvwxABCEFGHILPRgmt0-9]+|--(?:include|exclude|exclude-dir|glob|type|max-count|"
                       r"color)(?:=.*)?|--(?:count|line-number|ignore-case|fixed-strings|files-with-matches|hidden|"
                       r"no-ignore|no-heading)", re.S)
_CEO_HEREDOC = re.compile(r"<<'([A-Za-z0-9_]+)'(?=[ \t\n>]|$)")


def _ceo_lex(command):
    """The commands of a Bash line as dicts {words, redirs, redirected, sep}, words as (value, quoted); None on
    anything that is not listed here, and at the first character past a limit."""
    if not isinstance(command, str) or "\0" in command:
        return None
    cmds, words, redirs = [], [], []
    word, quoted = None, False      # the pieces of the word being read (None: none); whether any part was quoted
    redirected, total, bodies = False, 0, 0     # this command has a redirect; redirects in all; heredoc body length
    redir, heredoc = False, None    # a > or >> waits for its target; the NAME of this command's heredoc
    i, n = 0, len(command)

    def end_word():
        nonlocal word, quoted, redir
        if word is not None:
            (redirs if redir else words).append(("".join(word), quoted))
            word, quoted, redir = None, False, False

    def end_command(sep):
        nonlocal words, redirs, redirected, heredoc
        cmds.append({"words": words, "redirs": redirs, "redirected": redirected, "sep": sep})
        words, redirs, redirected, heredoc = [], [], False, None

    def redirect():
        nonlocal redirected, total
        redirected, total = True, total + 1
        return total <= CEO_REDIRECT_LIMIT

    while i < n:
        stop = min(n, CEO_TEXT_LIMIT + bodies)     # nothing at or past this is read
        if i >= stop:
            return None
        c = command[i]
        if c in "'\"":
            j = i + 1
            part = []
            while j < stop and command[j] != c:
                d = command[j]
                if c == '"':
                    if d in "$`":
                        return None
                    if d == "\\" and j + 1 < n:
                        if command[j + 1] == "\n":
                            return None
                        if command[j + 1] in '$`"\\':
                            j += 1
                            d = command[j]
                part.append(d)
                j += 1
            if j >= stop:
                return None
            word, quoted = [] if word is None else word, True
            if part:
                word.append("".join(part))
            i = j + 1
        elif c in _CEO_PLAIN or c in "*?[]":
            if not word and (c == "=" or c in "*?[]"):
                return None
            word = [] if word is None else word
            word.append(c)
            i += 1
        elif c in " \t":
            end_word()
            i += 1
        elif c == ">":
            if word is not None and not quoted and "".join(word).isdigit():   # a digit before > is a file descriptor
                if "".join(word) != "2" or redir or not redirect():
                    return None
                word = None
                if command.startswith(">&1", i) and command[i + 3:i + 4] in ("", " ", "\t", "\n", ";", "|", "&"):
                    i += 3
                    continue
                m = _CEO_NULL.match(command, i)
                if not m:
                    return None
                i = m.end()
                continue
            end_word()
            if redir or not redirect():
                return None
            redir = True
            i += 2 if command.startswith(">>", i) else 1
        elif c == "<":
            if word is not None and not quoted and "".join(word).isdigit():
                return None
            end_word()
            m = _CEO_HEREDOC.match(command, i)
            if not m or redir or heredoc is not None or not words or words[0] != ("cat", False) \
                    or not redirect():
                return None
            heredoc = m.group(1)
            i = m.end()
        elif c in ";&|\n":
            end_word()
            if redir:
                return None
            if c == "\n" and heredoc is not None:
                name, i = heredoc, i + 1
                body = i
                while True:     # the body ends at the first line exactly equal to NAME
                    if i >= n:
                        return None
                    end = command.find("\n", i)
                    end = n if end < 0 else end
                    line, i = command[i:end], end + 1
                    if line == name:
                        break
                bodies += i - body
                end_command("\n")
                continue
            if c == "\n":
                if words or redirected:
                    end_command("\n")
                i += 1          # an empty line, or the line break after && || |
                continue
            sep = command[i:i + 2] if command[i:i + 2] in ("&&", "||", "|&", ";;", "&>", ";&") else c
            if sep not in (";", "&&", "||", "|") or heredoc is not None or not (words or redirected):
                return None
            end_command(sep)
            i += len(sep)
        else:
            return None
    end_word()
    if redir or heredoc is not None or n - bodies > CEO_TEXT_LIMIT:
        return None
    if words or redirected:
        end_command("")
    if not cmds or cmds[-1]["sep"] in ("&&", "||", "|"):
        return None
    return cmds


def _ceo_target_ok(path, base):
    """True when a redirect may write `path`: /dev/null, or a literal file outside /dev and .git that is not
    protected, not an agent file and, when it exists, a regular file."""
    if path == "/dev/null":
        return True
    if not path or path.startswith("~") or any(ch in path for ch in "*?[$"):
        return False
    if not os.path.isabs(path):
        if not base or not os.path.isabs(base):
            return False
        path = os.path.join(base, path)
    if os.path.exists(path) and not os.path.isfile(path):     # Linux: a pipe under /proc resolves to no real name
        return False
    real = os.path.realpath(path)
    parts = real.lower().split("/")
    named = [p for p in os.path.normpath(path).lower().split("/") if p]
    if parts[1] in ("dev", "proc") or named[:1] == ["proc"] or ".git" in parts:
        return False
    if os.path.lexists(real) and (os.path.islink(real) or not os.path.isfile(real)):
        return False
    return not protected_path(real, base) and not _is_agent_file(real)


def ceo_text_harmless(command, cwd):
    """True when a Bash command that holds the CEO command text can only search for it or write it into a file.
    Accepted leftover: a file holding it can be written (as Write/Edit can); earlier commands' state is unseen."""
    cmds = _ceo_lex(command)
    if not cmds:
        return False
    base, targets = cwd, []
    for k, cmd in enumerate(cmds):      # first every head and flag; the file system is asked about targets after
        if not cmd["words"] or cmd["words"][0][1]:     # no head word, or a quoted one
            return False
        head, args = cmd["words"][0][0], [w for w, _ in cmd["words"][1:]]
        if head == "cd":
            if k or cmd["redirected"] or cmd["sep"] not in (";", "&&", "\n") or len(args) != 1:
                return False
            base = args[0]
            if not os.path.isabs(base) or any(ch in base for ch in "*?[$~") or ".." in base.split("/") \
                    or not os.path.isdir(base) or not os.access(base, os.X_OK):
                return False
            continue
        if head in _CEO_SEARCH:
            if any(a.startswith("-") and not _CEO_FLAG.fullmatch(a) for a in args):
                return False
        elif head not in _CEO_HEADS:
            return False
        targets.extend(t for t, _ in cmd["redirs"])
    return all(_ceo_target_ok(t, base) for t in dict.fromkeys(targets))


def ceo_command_block(payload):
    """BLOCK line when an agent's Bash command or SendMessage text holds the owner's CEO command: the prompt hook
    takes a header-less typed prompt as the owner's, so an agent must never put it into a pane or a message.
    Bash: brace groups expanded, then each variant normalised (letters and ':' only); a hit passes only when
    ceo_text_harmless says the raw command cannot send the text anywhere. SendMessage: the literal only."""
    tool = payload.get("tool_name")
    tin = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    hit = False
    if tool == "Bash":
        text = _dollar_quotes(str(tin.get("command") or "").replace("\\\n", ""))
        hit = bool(RE_CEO_CMD.search(text))
        variants = None if hit else _brace_variants(text)
        if not hit and variants is None:
            hit = _ceo_old_fallback(text) or _ceo_fallback_hit(text)
        elif not hit:
            hit = any("autopipeline:assignceo" in n or "autopipeline:unassignceo" in n
                      for n in map(_ceo_norm, variants))
        if hit:
            try:
                hit = ceo_text_harmless(tin.get("command"), payload.get("cwd")) is not True
            except Exception:
                pass    # a crash in the let-through check refuses, as before
    elif tool == "SendMessage":
        hit = bool(RE_CEO_CMD.search(json.dumps(tin, ensure_ascii=False) + " " + json.dumps(tin)))
    else:
        return None
    if hit:
        return ("only the owner types /auto-pipeline:assign-ceo (or unassign-ceo) himself; an agent never sends it "
                "into a pane, a terminal or a message")
    return None


_SEAM = r"AGENT_(?:FAKE_CLAUDE_PID|TESTING)"
# Block when EITHER holds: BASE (the rule of 0.71.0, AGENT_(FAKE_CLAUDE_PID|TESTING)\W{0,4}[=,] on the plain text, quotes
# and backslashes cut) matches, so the blocked set is a superset of the old one; or NEW (this regex) matches the plain
# or the collapsed text. NEW adds the assignment forms BASE misses: a dict-literal colon, setdefault/putenv/update,
# environ[NAME] = v with spaces, a quoted X="a b" value before NAME=v, env behind a wrapper, NAME=v after if/while.
# Accepted over-block, owner decision: BASE also blocks reads that write the name with = or , right after it
# (grep NAME=, [ "$NAME" = 1 ], environ.get("NAME", ""), a commit message). The block message tells the agent how to
# phrase a read: the name with no = or , right after it. Reads like ${NAME:-}, env | grep NAME, printenv pass.
RE_FAKE_BASE = re.compile(r"AGENT_(?:FAKE_CLAUDE_PID|TESTING)\W{0,4}[=,]", re.I)
# NEW is a tuple of small independent regexes for the forms BASE misses (a shell NAME=v is always BASE's: every match
# of the old command-position and env parts ended in NAME=, which BASE matches on the plain text). Each is linear: no
# chain, the update( window is capped.
RE_FAKE_SEAM = tuple(re.compile(x, re.I) for x in (
    r"\b\w+\s*\[\s*" + _SEAM + r"\s*\]\s*\+?=(?!=)",
    r"\b(?:setdefault|putenv|setenv)\s*\(\s*" + _SEAM,
    r"\bupdate\s*\([^)]{0,200}?\b" + _SEAM,
    r"(?<!\$)[{,]\s*" + _SEAM + r"\s*:",
    r"[(,]\s*" + _SEAM + r"\s*=(?!=)"))


def _seam_hit(text):
    return any(r.search(text) for r in RE_FAKE_SEAM)


_RE_ASSIGN_END = re.compile(r"(?<!\w)[A-Za-z_]\w*=$")


def _collapse_assigned_quotes(text):
    """Scan the quotes left to right; a quoted string that opens right after an unquoted X= becomes v (FOO="a b" has
    a space in the value); every other quoted string is kept as it is, so a closed "...X=" never opens one."""
    out, i, n = [], 0, len(text)
    last = {'"': text.rfind('"'), "'": text.rfind("'")}
    while i < n:
        c = text[i]
        if c not in "\"'":
            k = i
            while k < n and text[k] not in "\"'":
                k += 1
            out.append(text[i:k])
            i = k
            continue
        j = text.find(c, i + 1) if last[c] > i else -1   # last[c]: no scan to the end for every lone quote
        if j < 0:
            out.append(c)  # a lone quote is a literal: go on after it
            i += 1
            continue
        out.append("v" if _RE_ASSIGN_END.search(text, max(0, i - 200), i) else text[i:j + 1])
        i = j + 1
    return "".join(out)


def fake_seam_block(payload):
    """BLOCK line when a Bash command sets AGENT_FAKE_CLAUDE_PID or AGENT_TESTING (the test seam of the CEO identity:
    only the plugin's own test runner sets them, in its process env, never in an agent's command). Quotes and
    backslashes are cut first. Known limit: a name built at run time."""
    if payload.get("tool_name") != "Bash":
        return None
    tin = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    text = _dollar_quotes(str(tin.get("command") or "").replace("\\\n", ""))
    # BASE on the plain text (quotes cut, no pairing) or NEW on the plain or the collapsed text (see RE_FAKE_BASE)
    plain = re.sub(r"[\\'\"]", "", text)
    collapsed = re.sub(r"[\\'\"]", "", _collapse_assigned_quotes(text))
    if RE_FAKE_BASE.search(plain) or _seam_hit(plain) or _seam_hit(collapsed):
        return ("AGENT_FAKE_CLAUDE_PID and AGENT_TESTING are the plugin's test seam; an agent never sets them in a "
                "command (run tests with agent-test-run.sh). A read that only names them is blocked too when "
                "= or , follows the name: grep for the name without =, and write the names in a commit message "
                "without = or , right after them")
    return None


def ceo_subagent_block(payload):
    """BLOCK line when a subagent of the live CEO chat calls SendMessage (it would carry the CEO's words)."""
    if payload.get("tool_name") != "SendMessage" or not payload.get("agent_id"):
        return None
    reg = os.path.join(os.path.expanduser("~"), ".auto-pipeline", "ceo.json")
    if not os.path.isfile(reg):
        return None
    sid = payload.get("session_id")
    if not sid:
        return None
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import agent_ceo_registry
    live = agent_ceo_registry.live_ceo()
    if live and live.get("session") == sid:
        return ("a subagent of the CEO chat never messages other sessions (its message would carry the CEO's "
                "words); the CEO sends it itself")
    return None


RE_CEO_ANSWER = re.compile(r"agent-file\.sh\b[^|;&\n]*?\bceo\s+answer\b|agent_ceo\.py\b[^|;&\n]*?\banswer\b", re.I)


def ceo_answer_block(payload):
    """BLOCK line when a Bash call runs `agent-file.sh ceo answer` and the harness payload's session is not the live registered
    CEO's main thread (ceo-question-store: only the CEO files the owner's answer in a repo; the env of the process is not
    trusted, the payload's session_id is)."""
    if payload.get("tool_name") != "Bash":
        return None
    tin = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    text = str(tin.get("command") or "").replace("\\\n", "")
    if not RE_CEO_ANSWER.search(text):
        return None
    if live_ceo_session(payload) and not payload.get("agent_id"):
        return None
    return ("only the live registered CEO chat (its main thread) runs agent-file.sh ceo answer: it files the owner's "
            "answer in a repo's question store; a repo agent or a subagent asks the CEO instead")


ESC_SPELLINGS = re.compile(r"\\x1[bB]|\\e|\\E|\\u001[bB]|\\033|\\x1b")
KEY_SPELLINGS = ((re.compile(r"\\x0[dD]|\\r|\\015|\\u000[dD]"), "\r"), (re.compile(r"\\x0[aA]|\\n|\\012|\\u000[aA]"), "\n"))


def is_prompt_answer(o):
    """True when a `orca terminal send` (opts of bash_launches) may answer a Claude Code permission prompt or
    question: --retry-request; or a text that is only CR/LF or blank with --enter (or no --text at all with
    --enter); or a text whose first key (quotes and escape marks dropped) is 1-9, y, n or an arrow key
    (an escape then [ or O and A-D). A text without --enter is written to the pane as typed, so its first key counts."""
    if not o.get("_tsend"):
        return False
    if o.get("_retry"):
        return True
    raw = o.get("text")
    enter = bool(o.get("_enter"))
    if raw is None:
        return enter
    t = ESC_SPELLINGS.sub("\x1b", str(raw))
    for rx, ch in KEY_SPELLINGS:
        t = rx.sub(ch, t)
    t = t.replace("$'", "").replace("'", "").replace('"', "").replace("$", "")
    if re.search(r"\x1b[\[O][A-Da-d]", t):
        return True
    t = t.replace("\x1b", "")
    if t.strip(" \t\r\n") == "":
        return enter or "\r" in t or "\n" in t
    return t.lstrip(" \t\r\n")[0].lower() in "123456789yn"


def live_ceo_session(payload):
    """True when this payload's session is the live registered CEO chat of this machine."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import agent_ceo_registry as reg
        if not os.path.isfile(reg.registry_path()):
            return False
        return bool(payload.get("session_id") and reg.caller_ceo(payload.get("session_id")))
    except Exception:
        return False


PROMPT_WHY = ("board guard: only the main manager or the registered CEO answers a permission prompt, and only of a "
              "pane it launched itself; a worker, deputy or subagent never approves for others (tell the main manager)")


def prompt_answers(ops):
    return [o for op, o in ops if op == "send" and is_prompt_answer(o)]


def pane_class(ctx, handle):
    """"own" (a LAUNCH pane record by main: written by the guard for `orca terminal create` and for dispatch's
    `agent-room.sh reserve-pane --name <task> <handle>`), "human" (a helper-pane record, or the pane field of a
    Helper-joined or human-direct worktree line: helper-join owns that field), else "unknown". A human mark wins."""
    if not handle:
        return "unknown"
    own = False
    for folder in {ctx["folder"], ctx["main"]}:
        for line in read_lines(os.path.join(folder, "agent_state.txt")):
            d = parse_launch(line)
            if d is None or d.get("pane") != handle:
                continue
            if d.get("kind") == "helper-pane":
                return "human"
            own = own or d.get("by") == "main"
    for line in read_lines(os.path.join(ctx["main"], "agent_worktree.txt")):
        f = [x.strip() for x in line.split(" | ")]
        if ("pane " + handle) in f[2:] and (f[1].startswith("task manager, human-direct")
                                           or any(x.startswith("session ") for x in f[2:])):
            return "human"
    return "own" if own else "unknown"


def prompt_answer_verdict(ctx, payload, ops):
    """manager-answers-prompts: a Bash call that answers a prompt with `orca terminal send` (see is_prompt_answer).
    Only the main manager or the live registered CEO may, and only for a pane it launched: a worker, deputy,
    subagent, task manager or Helper -> ("BLOCK", line); a pane of a Helper or a human-direct session -> BLOCK for
    the manager too (it goes to the human); an unknown pane -> WARN. None: not an answer, or allowed."""
    sends = prompt_answers(ops)
    if not sends:
        return None
    if payload.get("agent_id"):
        return ("BLOCK", PROMPT_WHY)
    if ctx is None:
        return None
    ceo = live_ceo_session(payload)
    if ctx["role"] != "main" and not ceo:
        return ("BLOCK", PROMPT_WHY)
    for o in sends:
        c = pane_class(ctx, o.get("terminal", ""))
        if c == "human":
            return ("BLOCK", "board guard: pane %s is a Helper or human-direct pane: only a human answers its "
                    "prompt; tell the human" % o.get("terminal"))
    for o in sends:
        if pane_class(ctx, o.get("terminal", "")) == "unknown":
            return ("WARN", "board guard: pane %s is not launched by you (no LAUNCH record, reservation or task "
                    "line of the main manager): a pane the manager did not launch goes to the human; read it "
                    "first" % (o.get("terminal") or "(no --terminal)"))
    return None


_SECRET_WARN = {"line": ""}


def secret_warn(e):
    """Never silent: the secret check broke; the call is allowed and one WARN line says so (the error type only)."""
    secret_warn_add("secret guard: could not check (%s); allowed" % type(e).__name__)


def secret_warn_add(text):
    """Keep every secret WARN line (joined by ' | ')."""
    if text not in _SECRET_WARN["line"]:
        _SECRET_WARN["line"] = (_SECRET_WARN["line"] + " | " + text) if _SECRET_WARN["line"] else text


# ------------------------------------------------------------------ never-rules guards
# requirements/never-rules-guards.md: four "never" rules the guard enforces; each message says what to do instead.

RE_AGENT_FILE = re.compile(r"^agent_[A-Za-z0-9_.-]*\.txt$", re.I)
RE_RM_OK = re.compile(r"#\s*rm-guard:\s*ok\s+\S")                   # a reviewed exception (tests/rmguard.py)
RE_RM_SAFE = re.compile(r"\$\{[A-Za-z_][A-Za-z_0-9]*:\?[^}]*\}")
RE_RM_VAR = re.compile(r"\$[A-Za-z_0-9@*#?{]")
NEVER_AGENT_FILE = ("board guard: agent_*.txt files are written only through bin/agent-file.sh: run "
                    "bin/agent-file.sh <command> instead of a Write, Edit, redirect, tee or sed -i")
NEVER_RESET = ("board guard: git reset --hard never runs in the main checkout (it wipes uncommitted work): "
               "work in a worktree, or save the work first with git stash push -u -m <tag>")
NEVER_DASH_C = ("board guard: rm, rmdir or mv inside bash -c / sh -c / zsh -c: the permission checker cannot see "
                "into it; run it as its own command")
NEVER_RM_VAR = ("board guard: rm on a variable path: write ${VAR:?} (rm -rf \"${OUT:?}/cache\") so an empty "
                "variable cannot reach /")


def _is_agent_file(path):
    return bool(path) and bool(RE_AGENT_FILE.match(os.path.basename(str(path).rstrip("/"))))


def _walk(command, base=None, depth=0, in_shell=False, out=None, strict=False):
    """Simple commands of one Bash line as dicts {name, args, redirs, base, in_shell}: the `cd` prefix moves
    `base`; the inner text of bash -c / sh -c / eval is walked too (in_shell True for the shell -c ones)."""
    out = [] if out is None else out
    stack, prev = [], _NOTSET
    segs, words, redirs, swallow = [], [], [], False
    for t in _tokens(_strip_heredocs(command)):
        if t[0] == "sep":
            segs.append((words, redirs))
            words, redirs, swallow = [], [], False
            if len(t) > 1:
                segs.append((t[1], None))        # a parenthesis: the folder is saved at ( and given back at )
        elif t[0] == "redir":
            swallow = t[1]
        elif swallow:
            op, swallow = swallow, False
            if ">" in op and not (op.endswith("&") and (t[1].isdigit() or t[1] == "-")):
                redirs.append(t[1])
        else:
            words.append(t[1])
    segs.append((words, redirs))
    saved = []
    for w, redirs in segs:
        if redirs is None:
            if w == "(":
                saved.append((base, list(stack), prev))
            elif saved:
                base, st, prev = saved.pop()
                stack[:] = st
            continue
        pre = []
        while w and (w[0] in _SKIP_PREFIX or RE_ASSIGN.match(w[0])):
            if RE_ASSIGN.match(w[0]):
                pre.append(w[0])
            w = w[1:]
        name = os.path.basename(w[0]).lower() if w else ""
        args = w[1:]
        if name in ("cd", "pushd", "popd"):
            base, prev = _cd_step(name, args, base, prev, stack, strict)
            continue
        if name == "dirs":
            if "-c" in args:
                stack.clear()
            continue
        out.append({"name": name, "args": args, "redirs": redirs, "base": base, "in_shell": in_shell, "env": pre})
        if depth < 4 and name:
            inner, shell = None, False
            if name in _SHELLS:
                for k, a in enumerate(args):
                    if re.match(r"^-[A-Za-z]*c[A-Za-z]*$", a):
                        rest = [x for x in args[k + 1:] if not x.startswith("-")]
                        inner, shell = (rest[0] if rest else None), True
                        break
            elif name == "eval":
                inner = " ".join(args)
            if inner:
                _walk(inner, base, depth + 1, in_shell or shell, out, strict)
    return out


def _is_main_checkout(directory):
    """True when `directory` is inside the main worktree of a repo (git common dir == <toplevel>/.git)."""
    try:
        r = subprocess.run(["git", "-C", directory, "rev-parse", "--path-format=absolute", "--show-toplevel",
                            "--git-common-dir"], capture_output=True, text=True, timeout=3)
        top, common = r.stdout.strip().splitlines()[:2]
    except Exception:
        return False
    return r.returncode == 0 and os.path.realpath(common) == os.path.realpath(os.path.join(top, ".git"))


def _reset_dir(cmd, cwd):
    """(is `git reset --hard`, the folder it runs in) for one git command."""
    args, d, sub, k = cmd["args"], cwd, None, 0
    if cmd["base"]:
        d = os.path.join(d, os.path.expanduser(cmd["base"]))
    while k < len(args):
        a = args[k]
        if a == "-C" and k + 1 < len(args):
            d = os.path.join(d, os.path.expanduser(args[k + 1]))
            k += 1
        elif a in ("-c", "--git-dir", "--work-tree", "--namespace") and k + 1 < len(args):
            k += 1
        elif not a.startswith("-"):
            sub = a
            break
        k += 1
    hard = sub == "reset" and "--hard" in args[k + 1:]
    return hard, d


def never_block(payload):
    """A BLOCK line when this PreToolUse call breaks one of the four never rules, else None."""
    tool = payload.get("tool_name")
    tin = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    if tool in WRITE_TOOLS:
        return NEVER_AGENT_FILE if _is_agent_file(tin.get(WRITE_TOOLS[tool])) else None
    if tool != "Bash":
        return None
    command = str(tin.get("command") or "")
    cwd = payload.get("cwd") or os.getcwd()
    cmds = _walk(command)
    for c in cmds:                                              # 1. agent_*.txt: redirect, tee, sed -i, perl -i
        name, args = c["name"], c["args"]
        targets = list(c["redirs"])
        plain = [a for a in args if not a.startswith("-")]
        if name == "tee":
            targets += plain
        elif name in ("sed", "perl") and any(re.match(r"^-[A-Za-z]*i", o) and not o.startswith("--")
                                             or o.startswith("--in-place") for o in args if o.startswith("-")):
            targets += plain
        if any(_is_agent_file(t) for t in targets):
            return NEVER_AGENT_FILE
    for c in cmds:                                              # 2. git reset --hard in the main checkout
        if c["name"] == "git" and "--hard" in c["args"]:
            hard, d = _reset_dir(c, cwd)
            if hard and _is_main_checkout(d):
                return NEVER_RESET
    for c in cmds:                                              # 3. rm, rmdir, mv inside a shell -c string
        if c["in_shell"] and c["name"] in ("rm", "rmdir", "mv"):
            return NEVER_DASH_C
    if not RE_RM_OK.search(command):
        for c in cmds:                                          # 4. rm on a variable path without ${VAR:?}
            if c["name"] in ("rm", "rmdir"):
                for a in c["args"]:
                    if not a.startswith("-") and RE_RM_VAR.search(RE_RM_SAFE.sub("", a).replace("$$", "")):
                        return NEVER_RM_VAR
    return None


def secret_print_block(command, cwd=None):
    """secret-print-guard: a refusal line when the command would print the content of .env, .env.* or .secrets/*."""
    try:
        import agent_secret_guard
        got = agent_secret_guard.secret_block(command, cwd)
        for line in agent_secret_guard.LAST_WARNS:
            secret_warn_add(line)
        return got
    except ImportError as e:     # a missing guard file; any other error refuses in handle()
        secret_warn(e)
        return None


CHECK_FAILED = "board guard: this command could not be checked (%s) and is refused; write it in a simpler form"
_STAGE = {"check": False}       # True while a PreToolUse Bash call is in its checks, before disarm_timer()


def handle(payload):
    _STAGE["check"] = payload.get("hook_event_name") == "PreToolUse" and payload.get("tool_name") == "Bash"
    try:
        return handle_call(payload)
    except Exception as e:
        if not _STAGE["check"]:
            raise                # the board part: allowed with a WARN (main)
        return ("BLOCK", CHECK_FAILED % type(e).__name__)


def handle_call(payload):
    if payload.get("hook_event_name") == "PreToolUse":
        blocked = (ceo_command_block(payload) or ceo_subagent_block(payload) or ceo_answer_block(payload)
                   or fake_seam_block(payload))
        if blocked:
            return ("BLOCK", blocked)
    ev = payload.get("hook_event_name")
    tool = payload.get("tool_name")
    tin = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    tid = payload.get("tool_use_id") or ""
    ops = []
    kind = None
    if ev == "PreToolUse" and (tool in WRITE_TOOLS or tool == "Bash"):
        blocked = protected_block(payload) or never_block(payload) or hub_write_block(payload)
        if blocked:
            return ("BLOCK", blocked)
    if ev == "PreToolUse" and tool in ("Read", "Grep"):
        try:
            import agent_secret_guard
            blocked = agent_secret_guard.tool_block(tool, tin)
        except Exception as e:
            secret_warn(e)
            blocked = None
        if blocked:
            return ("BLOCK", blocked)
    if ev == "PreToolUse" and tool == "Bash":
        blocked = secret_print_block(str(tin.get("command") or ""), payload.get("cwd"))
        if blocked:
            return ("BLOCK", blocked)
    if ev in ("PreToolUse", "PostToolUse"):
        if tool in ("Agent", "Task"):
            kind = "agent"
            if ev == "PreToolUse":
                _POINT["moment"] = POINT_AGENTS.get(base_type(str(tin.get("subagent_type") or "")))
        elif tool == "SendMessage" and ev == "PreToolUse":
            kind = "send"
        elif tool == "Bash":
            command = str(tin.get("command") or "")
            ops = bash_launches(command)
            if ev == "PreToolUse":
                _POINT["moment"] = bash_moment(command, ops)
            if not ops and not _POINT["moment"]:
                return OK
            kind = "bash"
        else:
            return OK
    elif ev not in ("SubagentStart", "SubagentStop"):
        return OK

    if ev == "PreToolUse" and kind == "bash" and payload.get("agent_id") and prompt_answers(ops):
        return ("BLOCK", PROMPT_WHY)    # before any early return: a subagent never answers a prompt
    disarm_timer()
    _STAGE["check"] = False
    ctx = make_context(payload)
    if ctx is None:
        return OK
    _POINT["ctx"] = ctx
    _POINT["sid"] = str(payload.get("session_id") or "")
    quiet = ctx["role"] == "free"

    if ev == "PreToolUse":
        if ctx["pid"] is None:  # unknown session: no record, never main
            return OK
        note = None
        if not payload.get("agent_id"):   # a subagent's own model is not in the settings: not checked
            texts = [str(tin.get("prompt") or "")] if kind == "agent" else [
                o.get("text") or o.get("body") or "" for op, o in ops if op == "send"]
            for text in texts:
                block, note = model_header(ctx, text, payload.get('transcript_path'), payload.get("session_id"))
                if block:
                    return ("BLOCK", block)
        answered = prompt_answer_verdict(ctx, payload, ops) if kind == "bash" else None
        if answered:
            return answered
        if kind == "bash" and not any(op in ("create", "wt_create") for op, _ in ops):
            return ("WARN", note) if note else OK
        if kind == "send":
            record_resume(ctx, str(tin.get("to") or ""), tid)
            return OK
        if kind == "bash":
            items, n = [], 0
            for op, opts in ops:
                if op == "wt_create":
                    items.append((decide_worktree(ctx, opts.get("name", ""), opts.get("repo", "")), None))
                elif op == "create":
                    n += 1
                    d = decide_pane(ctx, pane_title(opts))
                    extra = {}
                    if opts.get("environment"):
                        extra["env"] = opts["environment"]
                    if opts.get("worktree") and "$" not in opts["worktree"]:
                        extra["worktree"] = path_value(opts["worktree"])
                    items.append((d, (key_of(tid, n), extra)))
            return finish(ctx, items, quiet)
        desc = str(tin.get("description") or "")
        stype = str(tin.get("subagent_type") or "") or "general-purpose"
        d = decide_agent(ctx, desc, stype)
        res = finish(ctx, [(d, (key_of(tid, 1), {"type": stype}))], quiet, desc)
        return ("WARN", note) if note and res == OK else res

    if ev == "PostToolUse":
        if not tid:
            return OK
        if kind == "agent":
            resp = payload.get("tool_response")
            if not isinstance(resp, dict) or not resp.get("status"):
                return OK
            aid = str(resp.get("agentId") or "")
            remember_agent(ctx, tid, aid)
            if resp.get("status") == "completed":
                run_edit(ctx, mut_remove(lambda d: d["key"] == tid or (aid != "" and d.get("agent") == aid)))
                return OK
            if not aid:
                return OK

            def mutate(lines):
                out, hit = [], False
                for line in lines:
                    d = parse_launch(line)
                    if d is not None:
                        if d["key"] == tid:
                            d["agent"] = aid
                            line = build_launch(d)
                            hit = True
                        elif d.get("agent") == aid:
                            d.pop("agent")
                            line = build_launch(d)
                            hit = True
                    out.append(line)
                return out if hit else None
            run_edit(ctx, mutate)
            return OK
        resp = payload.get("tool_response")
        text = resp.get("stdout") if isinstance(resp, dict) else resp
        text = text if isinstance(text, str) else json.dumps(text)
        handles = re.findall(r'"handle"\s*:\s*"([^"]+)"', text) or \
            re.findall(r"term_[\w-]+|%s" % RE_HANDLE.pattern, text)
        paths = [m.rsplit("::", 1)[-1] for m in re.findall(r'"worktreeId"\s*:\s*"([^"]+)"', text)] or \
            re.findall(r'"path"\s*:\s*"([^"]+)"', text)
        n = 0
        for op, opts in ops:
            if op == "create":
                n += 1
                f = {}
                if n <= len(handles):
                    f["pane"] = handles[n - 1]
                if "$" in opts.get("worktree", "") and n <= len(paths) and paths[n - 1] and "$" not in paths[n - 1]:
                    f["worktree"] = path_value(paths[n - 1])
                if f:
                    run_edit(ctx, mut_set(lambda d, k=key_of(tid, n): d["key"] == k, **f))
            elif op == "reserve" and ctx["role"] == "main" and not payload.get("agent_id"):
                # manager-answers-prompts: the pane the main manager reserved for a task manager is its own for good
                # (the reservation is dropped at the pane's first measure); a durable LAUNCH record says so
                h, task = opts.get("terminal", ""), opts.get("name", "")
                if h and task and (re.match(r"[A-Za-z0-9_.-]+$", h) or RE_HANDLE.fullmatch(h)) and re.match(r"[A-Za-z0-9_.-]+$", task):
                    fields = {"key": "reserve_%s" % h, "kind": "tm-pane", "task": task,
                              "title": clean_title("%s Task Manager" % task), "since": ctx["now"],
                              "pid": str(ctx["pid"]), "by": "main", "pane": h}
                    try:
                        add_record(ctx, build_launch(fields))
                    except Busy:
                        pass
            elif op == "close":
                h = opts.get("terminal", "")
                if h.isdigit():     # `agent-runtime.sh close <window id>`: the handle of that window, on any tty
                    run_edit(ctx, mut_remove(lambda d, h="terminal:%s:" % h: d.get("pane", "").startswith(h)))
                elif h:
                    run_edit(ctx, mut_remove(lambda d, h=h: d.get("pane") == h))
            elif op == "wt_create" and ctx["role"] == "main" and not payload.get("agent_id") and managed_repo_dirs(ctx["main"]):
                for made in paths:      # hub-repo-mode: a worktree of a managed repo is marked as the hub's (never tracked)
                    try:
                        child_module().hub_mark(ctx["main"], made)
                    except Exception:
                        pass
            elif op == "wt_rm":
                w = path_value(opts.get("worktree", ""))
                if w and "$" not in w:
                    run_edit(ctx, mut_remove(lambda d, w=w: d.get("worktree") == w))
        return OK

    if ev == "SubagentStart":
        aid = str(payload.get("agent_id") or "")
        atype = base_type(str(payload.get("agent_type") or ""))
        pid = ctx["pid"]
        if not aid or pid is None:
            return OK

        def mutate(lines):
            for idx in range(len(lines)):  # the OLDEST unlinked record of this session and type
                d = parse_launch(lines[idx])
                if d is None or d.get("agent") or d.get("kind") in PANE_KINDS:
                    continue
                if d.get("pid") != str(pid) or base_type(d.get("type", "")) != atype:
                    continue
                d["agent"] = aid
                out = list(lines)
                out[idx] = build_launch(d)
                return out
            return None
        if not run_edit(ctx, mutate):
            for c in other_folders(ctx):
                if run_edit(c, mutate):
                    break
        return OK

    if ev == "SubagentStop":
        aid = str(payload.get("agent_id") or "")
        if aid:
            gone = mut_remove(lambda d: d.get("agent") == aid)
            if not run_edit(ctx, gone):
                for c in other_folders(ctx):
                    if run_edit(c, gone):
                        break
        return OK
    return OK


def run_edit(ctx, mutate):
    """Post-side edits: failures here never block; a busy lock is a WARN (silent for the free role)."""
    try:
        return edit_records(ctx, mutate)
    except Busy:
        if ctx["role"] != "free":
            raise Warn("board guard: state file busy; allowed")
    return False


def other_folders(ctx):
    """Contexts of every other worktree of the repo. A subagent started with isolation worktree runs with its cwd in
    a fresh worktree, but its LAUNCH record sits in the launching session's folder (rule 1, 3): look there too."""
    out = []
    rc, text = git(ctx["folder"], "worktree", "list", "--porcelain")
    if rc != 0:
        return out
    for line in text.split("\n"):
        if not line.startswith("worktree "):
            continue
        folder = line[9:]
        if folder == ctx["folder"] or not os.path.isfile(os.path.join(folder, "agent_state.txt")):
            continue
        rc, gd = git(folder, "rev-parse", "--path-format=absolute", "--git-dir")
        if rc == 0 and gd:
            c = dict(ctx)
            c["folder"], c["gitdir"] = folder, gd.split("\n")[0]
            out.append(c)
    return out


def named_blocks(kind, description, task):
    """gate-launch-per-block: the blocks the launch's description names; [] also when the helper cannot run."""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import agent_blocks
        return agent_blocks.launch_blocks(kind, description, task)
    except Exception:
        return []


def write_launch_record(ctx, task, stype, description=""):
    """F2: a durable line per reviewer / check-deputy / fast-lane-deputy launch in <git common dir>/agent_launches.jsonl."""
    base = base_type(stype)
    if base not in ("reviewer", "check-deputy", "fast-lane-deputy"):
        return
    rec = {"task": task, "type": base, "by": ctx["role"], "at": ctx["now"]}
    blocks = named_blocks(base, description, task)
    if blocks:
        rec["blocks"] = blocks
    try:
        with open(os.path.join(ctx["common"], "agent_launches.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
    except OSError:
        pass


def first_stage(ctx, task):
    """board-fast-lane rule 1: a fast-lane deputy launch for an open task whose todo line has no stage field
    writes the first stage (todo stage also writes "started"). Never raises, never blocks."""
    try:
        with open(os.path.join(ctx["main"], "agent_todo.txt"), encoding="utf-8", errors="replace") as fh:
            line = next((l for l in fh if l.split(" | ", 1)[0].strip() == task), None)
        if line is None or any(f.startswith("stage ") and not f.startswith("stage log ")
                               for f in line.rstrip("\n").split(" | ")[1:]):
            return
        here = os.path.dirname(os.path.abspath(__file__))
        env = dict(os.environ, CLAUDE_PROJECT_DIR=ctx["main"])   # a session whose cwd is in another repo
        subprocess.run([os.path.join(here, "agent-file.sh"), "todo", "stage", task, "brief"], cwd=ctx["main"],
                       capture_output=True, text=True, timeout=3, stdin=subprocess.DEVNULL, env=env)
    except Exception:
        pass


def known_path(ctx):
    return os.path.join(ctx["common"], "agent_known_agents.jsonl")


def remember_agent(ctx, tid, aid):
    """board-fast-lane rule 3: one line per launched agent with an id, so a later SendMessage to it is known."""
    if not aid:
        return
    try:
        for line in read_lines(os.path.join(ctx["folder"], "agent_state.txt")):
            d = parse_launch(line)
            if d is not None and d["key"] == tid:
                rec = {"agent": aid, "task": d["task"], "kind": d["kind"], "title": d["title"],
                       "type": d.get("type", "")}
                with open(known_path(ctx), "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec) + "\n")
                prune_known(ctx)
                return
    except OSError:
        pass


KNOWN_KEEP = 200


def prune_known(ctx):
    """requirements/guard-followups.md rule 5: over KNOWN_KEEP lines keep those of open tasks, then the last KNOWN_KEEP.
    Never raises (a failed prune leaves the file as it is)."""
    try:
        lines = read_lines(known_path(ctx))
        if len(lines) <= KNOWN_KEEP:
            return
        opens, _ = read_todo(ctx["main"])
        if opens:
            keep = []
            for line in lines:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict) and r.get("task") in opens:
                    keep.append(line)
        else:
            keep = lines
        keep = keep[-KNOWN_KEEP:]
        tmp = known_path(ctx) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write("".join(l.rstrip("\n") + "\n" for l in keep))
        os.replace(tmp, known_path(ctx))
    except (OSError, TypeError):
        pass


def record_resume(ctx, to, tid):
    """board-fast-lane rule 3: a SendMessage to a known deputy / worker of an open task is a launch record."""
    if not to or ctx["pid"] is None:
        return
    try:
        known = None
        with open(known_path(ctx), encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict) and (r.get("agent") == to or r.get("title") == to):
                    known = r
        if known is None or base_type(known.get("type", "")) not in ("fast-lane-deputy", "worker"):
            return
        opens, _ = read_todo(ctx["main"])
        if not opens or known["task"] not in opens:
            return
        for line in read_lines(os.path.join(ctx["folder"], "agent_state.txt")):
            d = parse_launch(line)
            if d is not None and d.get("agent") == known["agent"]:
                return
        fields = {"key": tid or "toolu_none_%d" % int(time.time()), "kind": known["kind"], "task": known["task"],
                  "title": clean_title(known["title"]), "since": ctx["now"], "pid": str(ctx["pid"]),
                  "by": ctx["role"], "type": known.get("type", ""), "agent": known["agent"]}
        add_record(ctx, build_launch(fields))
    except (OSError, Busy, KeyError, TypeError, AttributeError):   # a bad record never warns
        pass


def finish(ctx, items, quiet, description=""):
    """items: [(Decision, (key, extra) or None)]. Block (whole call) or record, then the protocol line."""
    for d, _ in items:
        if d.block:
            return ("BLOCK", d.block)
    warn = next((d.warn for d, _ in items if d.warn), None)
    for d, rec in items:
        if rec is None:
            continue
        key, extra = rec
        fields = {"key": key, "kind": d.kind, "task": d.task, "title": clean_title(d.title), "since": ctx["now"],
                  "pid": str(ctx["pid"]), "by": ctx["role"]}
        fields.update(extra)
        write_launch_record(ctx, d.task, fields.get("type", ""), description)
        try:
            add_record(ctx, build_launch(fields))
        except Busy:
            if not quiet and not warn:
                warn = "board guard: state file busy; allowed"
            break
        if d.kind == "deputy" and base_type(fields.get("type", "")) == "fast-lane-deputy":
            first_stage(ctx, d.task)
    if warn and not quiet:
        return ("WARN", warn)
    return OK


def conf_module():
    here = os.path.dirname(os.path.abspath(__file__))
    old = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        if here not in sys.path:
            sys.path.insert(0, here)
        import agent_conf
        return agent_conf
    finally:
        sys.dont_write_bytecode = old


def _agent_named(path, name):
    if os.path.basename(path)[:-3] == name:
        return True
    with open(path, encoding="utf-8-sig", errors="replace") as fh:
        if fh.readline().strip() != "---":
            return False
        for line in fh:     # the frontmatter only
            if line.strip() == "---":
                break
            if line.startswith("name:"):
                return line[5:].strip().strip("\"'") == name
    return False


def _raise(e):
    raise e


def own_agent(payload, name):
    """True when the session's checkout, the main repo or the user's Claude home has an agent NAME of its own.
    A read error raises: the caller then leaves the input as it is."""
    folders = set()
    for d in {str(payload.get("cwd") or ""), os.environ.get("CLAUDE_PROJECT_DIR", "")} - {""}:
        rc, top = git(d, "rev-parse", "--show-toplevel")
        if rc is None:
            raise OSError("git did not answer")
        folders.add(os.path.join(top.strip() if rc == 0 else d, ".claude", "agents"))
        rc, wl = git(d, "worktree", "list", "--porcelain")
        if rc is None:
            raise OSError("git did not answer")
        if rc == 0 and wl.startswith("worktree "):
            folders.add(os.path.join(wl.split("\n", 1)[0][9:], ".claude", "agents"))
    home = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    folders.add(os.path.join(home, "agents"))
    seen = set()    # a linked subfolder is read once: no loop
    for folder in folders:
        try:
            os.stat(folder)     # not isdir: it hides a folder we may not read
        except (FileNotFoundError, NotADirectoryError):
            continue
        for root, dirs, files in os.walk(folder, onerror=_raise, followlinks=True):
            real = os.path.realpath(root)
            if real in seen:
                del dirs[:]
                continue
            seen.add(real)
            if any(f.endswith(".md") and _agent_named(os.path.join(root, f), name) for f in files):
                return True
    return False


def model_update(payload):
    """helper-model-apply: the tool input of a launch of a plugin agent type with `model` and `effort` of its
    Configure setting (agent_conf.AGENT_MODEL_SETTING), else None. A plugin type is "auto-pipeline:<name>", or the
    bare <name> when there is no own agent of that name. The setting always wins over a model or effort the caller set (the reviewer too: reviewer_model is
    already floor-checked by agent_conf). The model is the family word the Agent tool
    takes (agent_conf.cli_model); a model it has no word for is left out, the effort still set."""
    if payload.get("hook_event_name") != "PreToolUse" or payload.get("tool_name") not in ("Agent", "Task"):
        return None
    tin = payload.get("tool_input")
    if not isinstance(tin, dict):
        return None
    stype = str(tin.get("subagent_type") or "")
    conf = conf_module()
    name = stype[len("auto-pipeline:"):] if stype.startswith("auto-pipeline:") else stype
    key = conf.AGENT_MODEL_SETTING.get(name)
    if not key or (name == stype and own_agent(payload, name)):
        return None
    spec = str(conf.get(key))
    model = conf.cli_model(spec)
    out = dict(tin)
    if model in conf.MODEL_FAMILIES:
        out["model"] = model
    else:
        out.pop("model", None)
    out["effort"] = spec.rsplit(":", 1)[-1]
    return out


LONG_INPUT = 4000       # characters: a Bash command or a Grep / Read input over this also gets the wall-clock limit
CPU_LIMIT_S = 2.0
WALL_LIMIT_S = 3.0


def arm_timer(payload):
    """A hook that times out lets the call through, so a PreToolUse check ends itself first. No python handler (an
    `except Exception` would swallow it): the signal ends python and agent-guard.sh refuses the call. CPU time for
    every call; wall time too for a long input, so a short command that only waits is never refused."""
    if payload.get("hook_event_name") != "PreToolUse":
        return
    tool = payload.get("tool_name")
    tin = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    size = 0
    if tool == "Bash":
        size = len(str(tin.get("command") or ""))
    elif tool in ("Grep", "Read"):
        size = len(json.dumps(tin, ensure_ascii=False))
    try:
        both = (signal.SIGPROF, signal.SIGALRM)
        for s in both:
            signal.signal(s, signal.SIG_DFL)
        signal.pthread_sigmask(signal.SIG_UNBLOCK, both)
        signal.setitimer(signal.ITIMER_PROF, CPU_LIMIT_S)
        if size > LONG_INPUT:
            signal.setitimer(signal.ITIMER_REAL, WALL_LIMIT_S)
    except (AttributeError, OSError, ValueError):
        return
    stall = os.environ.get("AGENT_GUARD_TEST_STALL") if os.environ.get("AGENT_TESTING") == "1" else None
    while stall == "loop":     # test seam: a check that never ends, and one that only waits
        pass
    if stall == "sleep":
        time.sleep(WALL_LIMIT_S + 1)


def disarm_timer():
    """Before anything that locks or writes (make_context): no record is cut in the middle."""
    try:
        signal.setitimer(signal.ITIMER_PROF, 0)
        signal.setitimer(signal.ITIMER_REAL, 0)
    except (AttributeError, OSError, ValueError):
        pass


def run(raw):
    try:
        payload = json.loads(raw)
        # a lone surrogate cannot be encoded: a check or the refusal line would fail on it
        payload = json.loads(re.sub("[\ud800-\udfff]", "\ufffd", json.dumps(payload, ensure_ascii=False)))
    except ValueError:
        return ("WARN", "board guard: bad hook JSON; allowed")
    if not isinstance(payload, dict):
        return ("WARN", "board guard: bad hook JSON; allowed")
    _POINT.update(moment=None, ctx=None, sid="")
    _UPDATE["input"] = None
    _SECRET_WARN["line"] = ""
    _HOMES.clear()
    try:
        arm_timer(payload)
        res = handle(payload)
    finally:
        disarm_timer()
    if res[0] == "BLOCK":
        return res
    if _SECRET_WARN["line"] and res[0] == "OK":
        res = ("WARN", _SECRET_WARN["line"])
    elif _SECRET_WARN["line"] and res[0] == "WARN":
        res = ("WARN", _SECRET_WARN["line"] + " | " + res[1])      # never drop the secret WARN
    try:
        _UPDATE["input"] = model_update(payload)
    except Exception:
        _UPDATE["input"] = None    # never a block: the launch goes on with the agent file's own defaults
    line = point_line(_POINT["ctx"])
    return res + (line,) if line else res


def main():
    try:
        sys.stdout.reconfigure(errors="backslashreplace")   # a refusal line is never lost to the locale
    except (AttributeError, ValueError):
        pass
    try:
        raw = sys.stdin.read()
        got = run(raw)
        status, text = got[0], got[1]
        point = got[2] if len(got) > 2 else ""
    except Warn as e:
        point = ""
        status, text = "WARN", str(e) if str(e).startswith("board guard:") else "board guard: %s; allowed" % e
    except Exception as e:  # never raise
        point = ""
        what = one_line("%s %s" % (type(e).__name__, e))[:60]
        status, text = "WARN", "board guard: %s; allowed" % what
    line = status if not text else "%s %s" % (status, one_line(text))
    try:
        upd = _UPDATE["input"] if status in ("OK", "WARN") else None
        sys.stdout.write(("POINT %s\n" % one_line(point) if point else "")
                         + ("UPDATE %s\n" % json.dumps(upd, ensure_ascii=True) if upd else "") + line + "\n")
        sys.stdout.flush()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        pass
    sys.exit(0)
