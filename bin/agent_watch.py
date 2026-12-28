#!/usr/bin/env python3
"""agent_watch.py - the all mode of bin/agent-watch.sh (requirements/one-watcher.md, rows A, B).

    python3 agent_watch.py --all [--interval-min 5] [--max <n>]

One watcher for every task manager (TM) of this repo: it re-reads the targets (agent_worktree.txt,
agent_todo.txt) every sweep, reads each TM pane and its agent_state.txt (local: the file; another
machine: one short command through the task's shell pane), prints one sweep line, then one WATCH line
per event and exits 0. The TM pane is only read, never sent to.
After each sweep, for the main manager only (no AGENT_ROLE, a live main-manager lock), it runs
bin/agent-housekeep.sh --apply when housekeep_interval_min minutes (the setting, 0 = off, default 120)
have passed since <git dir>/agent_housekeep.last.

The functions that find a task's targets and panes (read_targets, locate, resolve_tm, resolve_shell,
orca) are plain module functions on a Ctx, so another command (tell) can reuse them.
Terminal mode (requirements/terminal-parity.md, C): the panes are Terminal.app windows of this machine (handle
terminal:<window id>:<tty>), read and typed into through bin/agent-runtime.sh; orca is never called.

--max (watch-owner-wait): idle sweeps (no watched task, every open todo line has an open owner wait: question, review,
mock or hold) do not count; they end the watch only at the constant watch_idle_cap_hours (24 h in sweeps; env
AGENT_WATCH_IDLE_CAP_SWEEPS overrides, for tests). A signal, stall, lost or room exits at once as always.
Env: AGENT_WATCH_INTERVAL_S  seconds between sweeps, wins over --interval-min.
"""

import datetime
import fcntl
import json
import math
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))

WAKE = re.compile(r"^(\[[^\]]*\] )?(DONE (PASS|FAIL)|DESIGN DONE|DESIGN CANCELLED|CLOSE CASE|QUESTION:|MOCK READY)")
ANSWER = re.compile(r"^ *(\[[^\]]*\] +)?(ANSWER:|ACK\b|[mM]ock yes\b)")
QUESTION_LINE = re.compile(r"^(\[[^\]]*\] )?QUESTION:")
RESUME_FAILED = re.compile(r"^(\[[^\]]*\] )?QUESTION: RESUME FAILED")
OPEN_WAKE = re.compile(r"^(\[[^\]]*\] )?(MOCK READY|QUESTION:)")
TELL_LINE = re.compile(r"^TELL [0-9a-f]{8} ")
LOGIN_TEXTS = ("Please run /login", "OAuth token has expired", "Invalid API key", "API Error: 401")
GONE_CODES = ("terminal_handle_stale", "terminal_not_found")
BOX_CHARS = " \t\u2502\u2503\u256d\u256e\u2570\u256f\u2500\u250c\u2510\u2514\u2518\u251c\u2524\u2551\u2550\u2554\u2557\u255a\u255d"
DEFAULT_MAX = 20
LAST_CUT = 100
REMOTE_CMD_MAX = 640        # the one remote read command: shorter than this or the task is not watched (R1); 500 until remote-clear-board added the resume state (FRES)


# ---------------------------------------------------------------- small helpers


def out(text=""):
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def hhmm():
    """The time from `date` (a test stubs it)."""
    try:
        r = subprocess.run(["date", "+%H:%M"], capture_output=True, text=True, timeout=10)
        v = r.stdout.strip()
        if r.returncode == 0 and re.match(r"^\d\d:\d\d$", v):
            return v
    except (OSError, subprocess.SubprocessError):
        pass
    return time.strftime("%H:%M")


def now_text():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def parse_time(text):
    try:
        return datetime.datetime.strptime((text or "")[:16], "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def pid_alive(pid):
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (OSError, ValueError, TypeError):
        return False
    return True


def read_text(path):
    try:
        with open(path, "rb") as fh:
            return fh.read().decode("utf-8", "replace")
    except OSError:
        return None


def norm(path):
    try:
        return os.path.realpath(path)
    except (OSError, ValueError):
        return path


def under(path, root):
    if not path or not root:
        return False
    for p in {path, norm(path)}:
        for r in {root, norm(root)}:
            if p == r or p.startswith(r.rstrip("/") + "/"):
                return True
    return False


def same_path(a, b):
    return bool(a) and bool(b) and (a == b or norm(a) == norm(b))


def run_git(args, cwd):
    try:
        r = subprocess.run(["git", "-C", cwd] + args, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout if r.returncode == 0 else ""


class ShellLock:
    """R16: one fcntl lock per shell pane, <git common dir>/agent_shell_<handle>.lock. Waits up to 120 s,
    then goes on without it (a hung holder must not stop the watch)."""

    def __init__(self, gitdir, handle):
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", handle or "none")
        self.gitdir, self.path, self.fh = gitdir, os.path.join(gitdir, "agent_shell_%s.lock" % safe), None

    def __enter__(self):
        try:
            os.makedirs(self.gitdir, exist_ok=True)
            self.fh = open(self.path, "a")
        except OSError:
            return self
        deadline = time.time() + 120
        while True:
            try:
                fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() > deadline:
                    break
                time.sleep(0.1)
        return self

    def __exit__(self, *exc):
        if self.fh:
            self.fh.close()
        return False


# ---------------------------------------------------------------- the terminal runtime


RUNTIME_KINDS = ("orca", "terminal", "plain", "cloud")
_terminal_mode = None


def terminal_mode():
    """True when the runtime is `terminal`: AGENT_RUNTIME, else the setting, else auto. Asked once per run."""
    global _terminal_mode
    if _terminal_mode is None:
        _terminal_mode = runtime_is_terminal()
    return _terminal_mode


def runtime_is_terminal():
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import agent_watchfile
    kind = os.environ.get("AGENT_RUNTIME", "")
    if kind not in RUNTIME_KINDS:
        kind = agent_watchfile.conf_value("", "runtime")
    if kind in RUNTIME_KINDS:
        return kind == "terminal"
    if not agent_watchfile.terminal_app():     # auto under Orca or elsewhere ends here: no process started
        return False
    if shutil.which("orca") is None:
        return True
    try:                                       # Orca installed: the runtime's own probe says whether it answers
        r = subprocess.run([os.path.join(HERE, "agent-runtime.sh"), "kind"], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.stdout.strip() == "terminal"


def resume_lib():
    """agent_resume: the window handle, the runtime script call and the input box rule live there."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import agent_resume
    return agent_resume


def is_window(handle):
    return str(handle).startswith("terminal:") and bool(resume_lib().TERMINAL_HANDLE.fullmatch(handle))


def window_state(handle):
    """live | ended | gone | unknown, as `agent-runtime.sh state` says."""
    rc, text, _ = resume_lib().terminal_runtime("state", handle)
    word = text.strip()
    return word if not rc and word in ("live", "ended", "gone") else "unknown"


def window_read(handle):
    """A window read in the shape of an orca read. A failed read carries no gone code: busy is not lost."""
    state = window_state(handle)
    if state in ("ended", "gone"):
        return Reply(True, {"result": {"terminal": {"status": "exited", "tail": []}}})
    if state != "live":
        return Reply(False, err="terminal: Terminal did not answer")
    pane = resume_lib().Pane(handle)
    if pane.screen is None:
        return Reply(False, err="terminal: %s" % pane.error)
    return Reply(True, {"result": {"terminal": {"status": "running", "tail": pane.screen}}})


def window_idle(handle, limit_s):
    """tell_idle for a window (no `terminal wait` there): poll the screen until nothing is in the way."""
    deadline = time.time() + limit_s
    while True:
        pane = resume_lib().Pane(handle)
        why = pane.blocked()
        if not why:
            return True, ""
        if time.time() >= deadline:
            return False, why + idle_screen_note(pane.screen or [])
        time.sleep(0.3)


# ---------------------------------------------------------------- orca


class Reply:
    def __init__(self, ok, data=None, err="", code=""):
        self.ok, self.data, self.err, self.code = ok, data, err, code

    def result(self):
        if isinstance(self.data, dict) and isinstance(self.data.get("result"), dict):
            return self.data["result"]
        return {}


def orca(args, timeout=60):
    """One orca call -> Reply. err: the error code/message from the JSON on stdout, else stderr,
    else "<what> exit <rc>"."""
    if terminal_mode():     # the one place that keeps every caller off orca
        return Reply(False, err="orca: not used in terminal mode")
    what = "orca " + " ".join(args[:2])
    try:
        p = subprocess.run(["orca"] + list(args), capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        return Reply(False, err="orca: not found")
    except subprocess.TimeoutExpired:
        return Reply(False, err="orca: %s timed out" % " ".join(args[:2]))
    except OSError as e:
        return Reply(False, err="orca: %s" % e)
    data = None
    try:
        data = json.loads(p.stdout)
    except ValueError:
        pass
    if p.returncode == 0 and isinstance(data, dict) and data.get("ok") is not False:
        return Reply(True, data)
    code = msg = ""
    if isinstance(data, dict) and isinstance(data.get("error"), dict):
        code = str(data["error"].get("code") or "")
        msg = code or str(data["error"].get("message") or "")
    if not msg:
        msg = " ".join(p.stderr.split())[:300]
    if not msg:
        msg = "%s exit %d" % (what, p.returncode)
    return Reply(False, data, msg, code)


PANE_MODES = ("default", "acceptEdits", "plan", "auto", "dontAsk", "bypassPermissions")


def env_args(env):
    return ["--environment", env] if env else []


def term_read(env, handle, cursor=None):
    if is_window(handle):
        return window_read(handle)
    if terminal_mode():     # an orca handle of an older record: no pane here
        return Reply(False, err="not a Terminal window handle", code="terminal_not_found")
    args = ["terminal", "read"] + env_args(env) + ["--terminal", handle]
    if cursor:
        args += ["--cursor", cursor]
    return orca(args + ["--json"])


def terminal_of(reply):
    t = reply.result().get("terminal")
    return t if isinstance(t, dict) else None


def tail_of(term):
    tail = term.get("tail")
    if isinstance(tail, str):
        return tail.split("\n")
    return [str(x) for x in (tail or [])]


def exit_cause_text(env, handle):
    """B11: "(<kind>, exit <code>)" from `terminal wait --for exit`, or "(cause unknown)"."""
    if is_window(handle):
        return {"ended": "(session ended, the window is open)", "gone": "(window gone: closed or another tab)"}.get(
            window_state(handle), "(cause unknown)")
    r = orca(["terminal", "wait"] + env_args(env) + ["--terminal", handle, "--for", "exit",
                                                      "--timeout-ms", "2000", "--json"], timeout=30)
    if r.ok:
        w = r.result().get("wait")
        if isinstance(w, dict) and isinstance(w.get("exitCause"), dict) and w["exitCause"].get("kind"):
            code = w.get("exitCode")
            return "(%s, exit %s)" % (w["exitCause"]["kind"], "?" if code is None else code)
    return "(cause unknown)"


# ---------------------------------------------------------------- the project


def roots_hint(cwd):
    """(main worktree, git common dir) as agent-roots.sh exported them (AP_ROOTS_*, only when git answered all three) when
    it asked about this same folder; None otherwise. A main worktree path with a blank is not trusted (the shell reads
    its first word, this file the whole path)."""
    try:
        if os.environ.get("AP_ROOTS_CWD") != cwd:
            return None
        main, gd = os.environ.get("AP_ROOTS_ROOT", ""), os.environ.get("AP_ROOTS_GITDIR", "")
        if not main or not gd or not os.path.isabs(gd) or main != main.strip() or any(c.isspace() for c in main):
            return None
        return main, gd
    except Exception:
        return None


class Ctx:
    def __init__(self, cwd=None):
        start = os.environ.get("CLAUDE_PROJECT_DIR") or cwd or os.getcwd()
        if not os.path.isdir(start):
            start = os.getcwd()
        self.cwd = norm(start)
        hint = roots_hint(self.cwd)
        if hint:   # the calling script (agent-roots.sh) asked git for these two already
            self.main, gd = hint
            self.gitdir = gd
            self.status_path = os.path.join(self.gitdir, "agent_watch.json")
            return
        main = ""
        for line in run_git(["worktree", "list", "--porcelain"], self.cwd).splitlines():
            if line.startswith("worktree "):
                main = line[9:].strip()
                break
        self.main = main or self.cwd
        gd = run_git(["rev-parse", "--path-format=absolute", "--git-common-dir"], self.cwd).strip()
        self.gitdir = gd or os.path.join(self.main, ".auto-pipeline")
        self.status_path = os.path.join(self.gitdir, "agent_watch.json")

    def file(self, name):
        return os.path.join(self.main, name)

    def for_repo(self, repo):
        """The Ctx of another repo's files (a child repo's task): this one when repo is its main folder. It reads
        git, not the environment, so CLAUDE_PROJECT_DIR does not pull it back. One per repo, kept here."""
        if not repo or same_path(repo, self.main):
            return self
        cache = self.__dict__.setdefault("_repo_ctxs", {})
        key = norm(repo)
        if key not in cache:
            c = Ctx.__new__(Ctx)
            c.cwd = c.main = key
            gd = run_git(["rev-parse", "--path-format=absolute", "--git-common-dir"], key).strip()
            c.gitdir = gd or os.path.join(key, ".auto-pipeline")
            c.status_path = os.path.join(c.gitdir, "agent_watch.json")
            cache[key] = c
        return cache[key]

    def git_worktrees(self):
        paths = []
        for line in run_git(["worktree", "list", "--porcelain"], self.main).splitlines():
            if line.startswith("worktree "):
                paths.append(line[9:].strip())
        return paths


def read_lines(path):
    text = read_text(path)
    return [l.rstrip("\r") for l in text.split("\n")] if text else []


class Target:
    def __init__(self, name, path, machine="", repo="", repo_name=""):
        self.name, self.path, self.machine = name, path, machine
        self.repo_name = repo_name   # hub-repo-mode: the managed repo the task is worked in (todo field `repo`), else ""
        self.repo = repo        # the main folder of the repo whose files hold this task


def child_repos(ctx):
    """[(name, path)] of the both-sided child repos of ctx.main (agent_child.children); any doubt: none."""
    try:
        # a repo whose conf names no child_repos has none: no git call to find out (tell asks git once)
        with open(os.path.join(ctx.main, "agent_repo.conf"), encoding="utf-8", errors="replace") as fh:
            if "child_repos=" not in fh.read():
                return []
        here = os.path.dirname(os.path.abspath(__file__))
        old = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            if here not in sys.path:
                sys.path.insert(0, here)
            import agent_child
        finally:
            sys.dont_write_bytecode = old
        return agent_child.children(ctx.main)
    except Exception:
        return []


def read_targets(ctx):
    """The targets of this repo (read_own_targets), then those of each child repo, read the same way from the
    child's own files. A name an earlier repo has is not added twice."""
    targets = read_own_targets(ctx)
    names = {t.name for t in targets}
    for _name, path in child_repos(ctx):
        for t in read_own_targets(ctx.for_repo(path)):
            if t.name not in names:
                names.add(t.name)
                targets.append(t)
    return targets


def read_own_targets(ctx):
    """A1: [Target] in order: worktree lines (working, final), then todo lines with an `on` field."""
    todo_on = {}
    todo_repo = {}
    todo_names = []
    for line in read_lines(ctx.file("agent_todo.txt")):
        parts = line.split(" | ")
        name = parts[0].strip()
        if not name or name.startswith("#"):
            continue
        todo_names.append(name)
        for f in parts[3:]:
            if f.startswith("repo ") and name not in todo_repo:
                todo_repo[name] = f[5:].strip()
            if f.startswith("on "):
                machine, _, path = f[3:].strip().partition(" ")
                if name not in todo_on:
                    todo_on[name] = (machine.strip(), path.strip())
    targets, wt_names = [], set()
    for line in read_lines(ctx.file("agent_worktree.txt")):
        parts = [p.strip() for p in line.split(" | ")]
        if len(parts) < 3 or not parts[0] or not parts[1]:
            continue
        path, name, status = parts[0], parts[1], parts[2]
        if name.startswith("task manager, human-direct") or name in wt_names:
            continue
        wt_names.add(name)
        if status in ("working", "final"):
            targets.append(Target(name, path, todo_on.get(name, ("", ""))[0], ctx.main, todo_repo.get(name, "")))
    for name in todo_names:
        if name in wt_names or name not in todo_on:
            continue
        machine, path = todo_on[name]
        if machine and path:
            wt_names.add(name)
            targets.append(Target(name, path, machine, ctx.main, todo_repo.get(name, "")))
    return targets


def launch_records(ctx, task):
    """The LAUNCH records of a task from the main repo's agent_state.txt, oldest first by `since`."""
    recs = []
    for i, line in enumerate(read_lines(ctx.file("agent_state.txt"))):
        if not line.startswith("LAUNCH "):
            continue
        key, sep, rest = line[7:].partition(": ")
        parts = rest.split(" | ")
        if not sep or len(parts) < 3:
            continue
        if not parts[1].startswith("task ") or parts[1][5:].strip() != task:
            continue
        rec = {"kind": parts[0].strip(), "since": "", "pid": None, "pane": "", "env": "", "i": i}
        for f in parts[3:]:
            k, _, v = f.strip().partition(" ")
            if k in ("since", "pane", "env"):
                rec[k] = v.strip()
            elif k == "pid" and v.strip().isdigit():
                rec["pid"] = int(v.strip())
        recs.append(rec)
    recs.sort(key=lambda r: (r["since"], r["i"]))
    return recs


def list_terminals(env, path):
    r = orca(["terminal", "list"] + env_args(env) + ["--worktree", "path:" + path, "--json"])
    if not r.ok:
        return []
    terms = r.result().get("terminals")
    if not isinstance(terms, list):
        return []
    return [t for t in terms if isinstance(t, dict) and t.get("handle")
            and t.get("connected") is not False and (t.get("orphaned") is not True or t.get("connected") is True)]


def record_live(rec):
    """watch-tell W4 (idea 11): a LAUNCH record counts while its launcher's pid lives OR its pane lives (after a
    main-manager restart the launcher is gone, the task manager pane is not)."""
    if rec["pid"] and pid_alive(rec["pid"]):
        return True
    return bool(rec["pane"]) and not pane_gone(rec["env"], rec["pane"])


def locate(ctx, target):
    """A3: ("", None) local, (env, None) remote, (None, why) not watched."""
    ctx = ctx.for_repo(target.repo)
    if os.path.isdir(target.path):
        return "", None
    if terminal_mode():     # windows of this machine only
        env = target.machine or next((r["env"] for r in reversed(launch_records(ctx, target.name)) if r["env"]), "")
        if env:
            return None, "on %s: a Terminal session reaches this machine only" % env
        return None, "folder not here and no machine known"
    recs = [r for r in launch_records(ctx, target.name)
            if r["kind"] == "tm-pane" and r["env"] and record_live(r)]
    env = recs[-1]["env"] if recs else target.machine
    if not env:
        return None, "folder not here and no machine known"
    return env, None


def resolve_tm(ctx, target, env, skip=()):
    """A4: the TM pane handle or None. Newest live tm-pane record, else the terminal list."""
    ctx = ctx.for_repo(target.repo)
    if terminal_mode():
        # the newest window, whatever its state or its launcher's pid: an ended or closed one is read, so it is LOST
        return next((r["pane"] for r in reversed(launch_records(ctx, target.name))
                     if r["kind"] == "tm-pane" and not r["env"] and is_window(r["pane"]) and r["pane"] not in skip), None)
    recs = [r for r in launch_records(ctx, target.name)
            if r["kind"] == "tm-pane" and r["env"] == (env or "") and r["pane"] and r["pane"] not in skip
            and record_live(r)]
    if recs:
        return recs[-1]["pane"]
    terms = [t for t in list_terminals(env, target.path) if t["handle"] not in skip]
    for t in terms:
        title = str(t.get("title") or "")
        if "Task Manager" in title or ("%s Design Helper" % target.name) in title:
            return t["handle"]
    claude = [t for t in terms if t.get("agentIdentity") == "claude"]
    if len(claude) == 1:
        return claude[0]["handle"]
    return helper_pane(ctx, target, env, skip)


def task_slug(text):
    """A Helper's task name as a todo name: lower case, runs of other characters -> "-"."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def helper_pane(ctx, target, env, skip=()):
    """A task with no task manager pane, named by a human-direct Helper's "task: <Task Name>" line: the live pane
    of that Helper (its title holds "Helper - <Task Name>") among the terminals of the Helper's own folder."""
    if env:
        return None
    for line in read_lines(ctx.file("agent_worktree.txt")):
        parts = [p.strip() for p in line.split(" | ")]
        if len(parts) < 3 or not parts[0] or not parts[1].startswith("task manager, human-direct"):
            continue
        if not parts[2].startswith("task:"):
            continue
        task = parts[2][5:].strip()
        if not task or task_slug(task) != target.name:
            continue
        for t in list_terminals("", parts[0]):
            if t["handle"] not in skip and "Helper - %s" % task in str(t.get("title") or ""):
                return t["handle"]
    return None


def resolve_shell(ctx, target, env, tm_handle="", skip=()):
    """A5: the shell pane handle (remote only) or None."""
    ctx = ctx.for_repo(target.repo)
    recs = [r for r in launch_records(ctx, target.name)
            if r["kind"] == "shell-pane" and r["env"] == env and r["pane"] and r["pane"] not in skip]
    if recs:
        return recs[-1]["pane"]
    cands = [t for t in list_terminals(env, target.path)
             if not t.get("agentIdentity") and t["handle"] not in skip and t["handle"] != tm_handle]
    for t in cands:
        if str(t.get("title") or "") == "%s shell" % target.name:
            return t["handle"]
    for t in cands:
        if "shell" in str(t.get("title") or "").lower():
            return t["handle"]
    return cands[0]["handle"] if cands else None


def no_shell_why(env, target):
    return ('no shell pane on %s; open one: orca terminal create --environment %s --worktree path:%s '
            '--title "%s shell"' % (env, env, target.path, target.name))


# ---------------------------------------------------------------- reading the state file


def scan_state(text):
    """(n wake lines, line count, last wake line, waiting 0|1|2, every wake line)."""
    n, last, w, wakes = 0, "", 0, []
    lines = text.split("\n")
    count = len(lines) - (1 if lines and lines[-1] == "" else 0)
    for line in lines[:count]:
        line = line.rstrip("\r")
        m = WAKE.match(line)
        if m:
            n += 1
            last = line
            wakes.append(line)
            w = 1 if m.group(2)[0] in "QM" else 2
        elif TELL_LINE.match(line):
            w = 0
        elif ANSWER.match(line):
            if w == 1:
                w = 0
    return n, count, last, w, wakes


def wake_answers(text):
    """watch-tell W2: one flag per wake line (the order scan_state gives): True for a MOCK READY or QUESTION: line
    that a later ANSWER:, ACK, mock yes or TELL line answers. A DONE line or CLOSE CASE is never answered this way."""
    lines = text.split("\n")
    count = len(lines) - (1 if lines and lines[-1] == "" else 0)
    flags, open_i = [], []
    for line in lines[:count]:
        line = line.rstrip("\r")
        if WAKE.match(line):
            flags.append(False)
            if OPEN_WAKE.match(line):
                open_i.append(len(flags) - 1)
        elif TELL_LINE.match(line) or ANSWER.match(line):
            for i in open_i:
                flags[i] = True
            open_i = []
    return flags


STEP_STAGES = ["brief", "register", "mock", "tests", "workers", "verify", "push", "report"]
HEARTBEAT_LINE = re.compile(r"^HEARTBEAT (\S+): step ([0-7]) of 7, work (\d+)m, (.*?)(?: \| .*)?$")
STEP_LINE = re.compile(r"^STEP ([0-7])\b")


def progress_of_line(line, name):
    """(stage, beat) of one state line, or None when it says nothing about this task's stage.
    STAGE <name>: <stage>[ <i>/<m>] | since ...; HEARTBEAT <name>: step <n> of 7, work <m>m, <text> [| date]
    (beat "<m>m <text>"); STEP <n> <word>: ... (n = 0..7: brief register mock tests workers verify push report)."""
    line = line.rstrip("\r")
    prefix = "STAGE %s: " % name
    if line.startswith(prefix):
        return re.sub(r" \| since.*", "", line[len(prefix):]), ""
    m = HEARTBEAT_LINE.match(line)
    if m and m.group(1) == name:
        return STEP_STAGES[int(m.group(2))], ("%sm %s" % (m.group(3), m.group(4))).strip()
    m = STEP_LINE.match(line)
    if m:
        return STEP_STAGES[int(m.group(1))], ""
    return None


DATE16 = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d")


def line_time(line):
    """board-eta (requirements/board-eta.md): the time of a STAGE|HEARTBEAT|STEP line: the text after its last " | "
    (a STAGE line's "since <date>"), "YYYY-MM-DD HH:MM"; "" when it has none."""
    if " | " not in line:
        return ""
    t = line.rstrip("\r").rsplit(" | ", 1)[1]
    if t.startswith("since "):
        t = t[6:]
    m = DATE16.match(t)
    return m.group(0) if m else ""


def stage_of(text, name):
    """(stage, beat, since) of the newest STAGE, HEARTBEAT or STEP line of this task by its own time (board-eta: not
    by file position; a tie goes to the later line, a line with no date counts as the newest time seen so far);
    since = the newest date of any STAGE line of this task (it releases the e2e/merge hold, wherever it is);
    ("", "", "") when none."""
    value, full, newest, since = ("", ""), "", "", ""
    for line in text.split("\n"):
        got = progress_of_line(line, name)
        if got:
            stage_line = line.startswith("STAGE ")
            if stage_line:
                full = got[0]
            elif full.split()[:1] == [got[0]]:
                got = (full, got[1])        # a heartbeat of the stage the STAGE line named keeps its "<i>/<m>"
            d = line_time(line)
            if stage_line and d > since:
                since = d
            if d == "" or d >= newest:
                value = got
                newest = max(newest, d)
    return value + (since,)


def remote_command(path):
    """The one short command: FSIG <n> <lines> <waiting> <1 when the newest such line says "started"> <newest
    VALID STAGE|HEARTBEAT|STEP line (a malformed one is skipped, C50), its first 99 chars>|<last wake line> FEND <newest STAGE line date, "YYYY-MM-DDHH:MM", or empty> (R1: no task name in it; Python picks the task's own stage).
    board-eta: newest by the line's own time = its last two words "<date> <hh:mm>" (a STAGE line's "since" date, a
    heartbeat's "| date"); a tie goes to the later line; a line with no date wins and keeps the time seen so far.
    Under REMOTE_CMD_MAX (640) chars or the task is not watched; a DESIGN DONE line is not read here (no room; the Design Helper runs on the laptop, its state file is local)
    (R1: a send is cut only near 4 KB (W16), the tell chunks are 300; a state path of 127 chars must fit)."""
    return ("awk 'NF{r=/^AUTO CLEAR [fs]/?substr($0,1,99):/^(AUTO CLEAR [wq]|RESUME [CF]|CONTEXT|QUESTION: RESUME)/?r:\"\"}"
            "/^(\\[[^]]*\\] )?(DONE (PASS|FAIL)|CLOSE CASE|QUESTION:|MOCK READY)/"
            "{n++;l=$0;w=/^(\\[[^]]*\\] )?[QM]/?1:2}/^TELL |^ *(\\[[^]]*\\] +)?ANSWER:/{if(w==1||/^T/)w=0}"
            "/^(STAGE [^ ]+:|HEARTBEAT [^ ]+: step [0-7]|STEP [0-7])/"
            "{d=$(NF-1)$NF;if(d~/^20[0-9]*-/){if(/^STA/&&d>s)s=d;if(d<m)next;m=d}v=substr($0,1,99);t=/tarted/}"
            "END{print \"FSIG\",n,NR,w,t,v\"|\"substr(l,1,%d),\"FEND\",s,\"FRES\",r}' %s"
            % (LAST_CUT, shlex.quote(path + "/agent_state.txt")))


def split_fsig(rest):
    """(v, last) of the remote answer "<v>|<last wake line>". v (at most 99 chars) keeps the line's own " | " (STAGE:
    " | since <date>", heartbeat: " | <date>"): the separator is the first "|" not followed by a space; a v cut at 99
    chars may end in that line's own "|" (index 98), then the separator is index 99."""
    i = next((k for k, c in enumerate(rest) if c == "|" and rest[k + 1:k + 2] != " "), len(rest))
    if i == 98 and rest[99:100] == "|":
        i = 99
    return rest[:i], rest[i + 1:]


FSIG = re.compile(r"^FSIG (\d*) (\d+) (\d*) ([01]?) (.*) FEND ?(\d{4}-\d\d-\d\d\d\d:\d\d)?(?: ?FRES ?(.*))?$")


class Obs:
    """One read cycle of a target."""

    def __init__(self, kind, err="", lines=None):
        self.kind, self.err, self.lines = kind, err, lines or []
        self.fn = self.fl = self.w = 0
        self.last = self.stage = self.beat = self.since = ""
        self.started = False
        self.wakes = []
        self.answered = []
        self.exited = False


# ---------------------------------------------------------------- the engine


def resume_flag(last, waiting):
    """resume-reliable: the last wake line when it is an open "QUESTION: RESUME FAILED" line, else ""."""
    return last if waiting > 0 and RESUME_FAILED.match(last or "") else ""


def board_resume_line(text):
    """remote-clear-board: the newest open resume line of a state file text (resume, auto clear failed or skipped),
    by the board's own regexes and end lines (agent_board.resume_open), "" for none or when the board cannot load."""
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import agent_board
        found = agent_board.resume_open(text.split("\n")[-agent_board.RESUME_TAIL:])
    except Exception:
        return ""
    return found[3] if found else ""


class Task:
    def __init__(self, target):
        self.name, self.path, self.machine = target.name, target.path, target.machine
        self.repo = target.repo
        self.env = ""
        self.pane = self.shell = ""
        self.listed_pane = self.listed_shell = ""
        self.gone = set()
        self.watched, self.why = False, ""
        self.based = False
        self.base = None            # reported wake line count
        self.last = None            # last wake line seen (R13)
        self.lost = set()           # pane handles already reported LOST (R3)
        self.no_tm_lost = False     # "no task manager pane" already reported LOST for this loss
        self.pending = None         # watch-lost-wake: {"line", "at", "reminded"}: a wake line this watch delivered
        self.no_tm_cleared = False  # this process saw the task watched again after its saved loss
        self.prev_ok, self.prev_screen, self.prev_fp = False, "", None
        self.same = self.idle = self.fails = 0
        self.laststage = self.lastbeat = ""
        self.confirmed = self.changed = ""
        self.stall_reason, self.stall_screen, self.stall_fp = "", "", None
        self.prompt_since = ""      # prompt-trap: when this pane was first seen on a permission prompt
        self.resume = ""            # resume-reliable: the open RESUME FAILED line of the last read
        self.urgent = False
        self.unread = None          # the baseline read, kept while it holds a signal not handled yet


class Engine:
    def __init__(self, ctx, interval_s, interval_min, max_sweeps, follow=False):
        self.ctx, self.iv, self.interval_min, self.max = ctx, interval_s, interval_min, max_sweeps
        self.owns = False
        self.follow = follow        # watch-tell W1: a follower logs its signals and goes on, it reports nothing
        self.tasks = {}
        self.saved = {}
        self.started = now_text()
        self.sweep_time = self.started
        self.printed_why = {}
        self.orphans = []
        self.orphans_printed = set()
        self.repo_id = ""
        self.slots = []
        self.health_next = time.time() + self.health_every()      # machine-health rule 5: the first look is one period in

    # ---- status file

    def load_status(self):
        text = read_text(self.ctx.status_path)
        try:
            data = json.loads(text) if text else {}
        except ValueError:
            data = {}
        return data if isinstance(data, dict) else {}

    def write_status(self):
        tasks = {}
        for name, t in self.tasks.items():
            stall = ""
            if t.stall_reason:
                stall = t.stall_reason + "\n" + t.stall_screen
            old = self.saved.get(name) or {}
            # never read by this process: the saved value stands
            resume = t.resume if t.resume or t.confirmed else old.get("resume") or ""
            if self.follow:         # the follower never moves the reported position: the next watch signals its lines
                # signals, last, stall, stall_file and lost stay as the reporting watch saved them
                tasks[name] = dict(old, path=t.path, env=t.env, pane=t.pane, shell=t.shell, watched=t.watched,
                                   why=t.why, resume=resume, confirmed=t.confirmed or old.get("confirmed") or "",
                                   changed=t.changed or old.get("changed") or "")
                # no_tm_lost: the follower never saves a true of its own; it keeps the reporting watch's value and
                # only clears it once it has seen the task watched again
                tasks[name]["no_tm_lost"] = False if t.no_tm_cleared else bool(old.get("no_tm_lost"))
                tasks[name].setdefault("signals", None)
                tasks[name].setdefault("last", None)
                continue
            tasks[name] = {
                "path": t.path, "env": t.env, "pane": t.pane, "shell": t.shell, "watched": t.watched,
                "why": t.why, "resume": resume,
                "signals": t.base if t.base is not None else (old.get("signals")
                                                              if isinstance(old.get("signals"), int) else None),
                "last": t.last if t.last is not None else old.get("last"),
                "confirmed": t.confirmed or old.get("confirmed") or "",
                "changed": t.changed or old.get("changed") or "", "stall": stall, "prompt": t.prompt_since,
                "stall_file": list(t.stall_fp) if t.stall_fp else None,
                "lines": t.prev_fp[1] if t.prev_fp else old.get("lines"),
                "lost": sorted(t.lost), "no_tm_lost": t.no_tm_lost, "pending": t.pending,
            }
        data = {"pid": os.getpid(), "started": self.started, "sweep": self.sweep_time,
                "interval_min": self.interval_min, "tasks": tasks, "orphans": self.orphans,
                "slots": list(self.slots)}
        if self.follow and self.owns and self.load_status().get("pid") != os.getpid():
            return          # a newer watch took the status file over: the follower writes nothing more
        self.dump_status(data)

    def dump_status(self, data):
        try:
            os.makedirs(self.ctx.gitdir, exist_ok=True)
            tmp = "%s.tmp.%d" % (self.ctx.status_path, os.getpid())
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, self.ctx.status_path)
        except OSError as e:
            out("%s watch: cannot write %s: %s" % (hhmm(), self.ctx.status_path, e))

    # ---- B15

    def is_seat(self):
        """watch-replace-check: False when this watch was started inside a linked worktree of the repo (cwd or
        CLAUDE_PROJECT_DIR, as Ctx reads it): such a watch (a test or side run) never replaces the main one."""
        try:
            for w in self.ctx.git_worktrees():
                if not same_path(w, self.ctx.main) and under(self.ctx.cwd, w):
                    return False
        except Exception:
            pass
        return True

    def replace_older(self):
        st = self.load_status()
        pid = st.get("pid")
        if not isinstance(pid, int) or pid == os.getpid() or not pid_alive(pid):
            return
        last = parse_time(st.get("sweep"))
        try:
            im = float(st.get("interval_min") or 5)
        except (TypeError, ValueError):
            im = 5.0
        if last is None or (datetime.datetime.now() - last).total_seconds() > (2 * im + 2) * 60:
            return
        try:
            args = subprocess.run(["ps", "-o", "args=", "-p", str(pid)], capture_output=True, text=True,
                                  timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            return
        if ("agent-watch" in args or "agent_watch" in args) and "--all" in args:
            st["pid"] = os.getpid()          # R9: the replaced watch reads who replaced it
            self.dump_status(st)
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                return
            out("watch --all: replaced pid %d" % pid)
            time.sleep(0.3)

    # ---- targets

    def refresh(self, t):
        """A3-A5: where the task is and its panes. Sets env, pane, shell, watched, why."""
        ctx = self.ctx
        env, why = locate(ctx, t)
        if why:
            self.mark(t, "", "", "", False, why)
            return
        t.env = env
        if env:
            n = len(remote_command(t.path))
            if n >= REMOTE_CMD_MAX:
                self.mark(t, env, "", "", False, "read command too long (%d chars)" % n)
                return
        pane = resolve_tm_cached(ctx, t, env)
        if not pane:
            self.mark(t, env, "", "", False, "no task manager pane")
            return
        shell = ""
        if env:
            shell = resolve_shell_cached(ctx, t, env, pane)
            if not shell:
                self.mark(t, env, pane, "", False, no_shell_why(env, t))
                return
        self.mark(t, env, pane, shell, True, "")

    def mark(self, t, env, pane, shell, watched, why):
        t.env, t.pane, t.shell, t.watched, t.why = env, pane, shell, watched, why
        if watched:
            self.printed_why.pop(t.name, None)
        elif self.printed_why.get(t.name) != why:
            self.printed_why[t.name] = why
            out("%s watch: %s not watched: %s" % (hhmm(), t.name, why))

    def prepare(self, initial):
        """Re-read the targets; baseline every new watched one. Returns the tasks baselined now."""
        targets = read_targets(self.ctx)
        names = [x.name for x in targets]
        for name in list(self.tasks):
            if name not in names:
                del self.tasks[name]
                self.saved.pop(name, None)
                self.printed_why.pop(name, None)
        ordered = {}
        fresh = []
        for x in targets:
            t = self.tasks.get(x.name)
            if t is None:
                t = Task(x)
                t.lost = set((self.saved.get(x.name) or {}).get("lost") or [])
                t.no_tm_lost = bool((self.saved.get(x.name) or {}).get("no_tm_lost"))
            else:
                t.path, t.machine = x.path, x.machine
            ordered[x.name] = t
        self.tasks = ordered
        for t in self.tasks.values():
            self.refresh(t)
            if t.watched and not t.based:
                self.baseline(t)
                if not initial:
                    out("%s watch: + %s" % (hhmm(), t.name))
                    fresh.append(t.name)
        return fresh

    # ---- reading

    def read_tm(self, t):
        """The TM pane read with A6: -> (Reply, terminal dict or None)."""
        for attempt in (0, 1):
            r = term_read(t.env, t.pane)
            if r.ok:
                term = terminal_of(r)
                return r, term
            if r.code in GONE_CODES and attempt == 0:
                t.gone.add(t.pane)
                t.listed_pane = ""
                new = resolve_tm(self.ctx, t, t.env, t.gone)
                if new and new != t.pane:
                    t.pane = new
                    continue
            return r, None
        return r, None

    def shell_exchange(self, t, cmd):
        """Send cmd through the shell pane under its lock, read the answer with --cursor
        -> (FSIG match or None, err). A shell pane that is gone or not running is resolved once more (A6, R10)."""
        r = None
        for attempt in (0, 1):
            with ShellLock(self.ctx.gitdir, t.shell):
                r = term_read(t.env, t.shell)
                term = terminal_of(r) if r.ok else None
                status = (term or {}).get("status")
                bad = (not r.ok and r.code in GONE_CODES) or (r.ok and status is not None and status != "running")
                if not bad:
                    if not r.ok:
                        return None, r.err
                    return self.shell_send_read(t, cmd, r)
            if attempt == 0:
                t.gone.add(t.shell)
                t.listed_shell = ""
                new = resolve_shell(self.ctx, t, t.env, t.pane, t.gone)
                if new and new != t.shell:
                    t.shell = new
                    continue
            break
        return None, r.err if not r.ok else "shell pane exited"

    def shell_send_read(self, t, cmd, r):
        cursor = str((terminal_of(r) or {}).get("latestCursor") or "")
        if not cursor:
            return None, "no latestCursor in the shell pane read"
        s = orca(["terminal", "send"] + env_args(t.env) + ["--terminal", t.shell, "--text", cmd, "--enter",
                                                           "--json"])
        if not s.ok:
            return None, s.err
        for _ in range(20):
            a = term_read(t.env, t.shell, cursor)
            if not a.ok:
                return None, a.err
            hit = None
            for line in tail_of(terminal_of(a) or {}):
                m = FSIG.match(line.replace("\r", ""))
                if m:
                    hit = m
            if hit:
                return hit, ""
            time.sleep(0.5)
        return None, "no FSIG marker line in the shell pane"

    def observe(self, t):
        """One read cycle. R3: an exited pane still gets its state file read (o.exited)."""
        r, term = self.read_tm(t)
        if not r.ok:
            return Obs("fail", r.err)
        if term is None:
            return Obs("fail", "no result.terminal in the TM pane read")
        lines = tail_of(term)
        status = term.get("status")
        exited = status is not None and status != "running"
        o = Obs("ok", lines=lines)
        o.exited = exited
        if not t.env:
            f = os.path.join(t.path, "agent_state.txt")
            text = read_text(f)
            if text is None:
                return Obs("exited", lines=lines) if exited else Obs("fail", "cannot read %s" % f, lines)
            o.fn, o.fl, o.last, o.w, o.wakes = scan_state(text)
            o.answered = wake_answers(text)
            o.stage, o.beat, o.since = stage_of(text, t.name)
            t.resume = resume_flag(o.last, o.w) or board_resume_line(text)
            body = [l for l in text.split("\n") if l.strip()]
            o.started = bool(body) and "tarted" in body[-1]
            return o
        hit, err = self.shell_exchange(t, remote_command(t.path))
        if hit is None:
            return Obs("exited", lines=lines) if exited else Obs("fail", err, lines)
        o.fn, o.fl, o.w = int(hit.group(1) or 0), int(hit.group(2)), int(hit.group(3) or 0)
        o.started = hit.group(4) == "1"
        v, o.last = split_fsig(hit.group(5))
        t.resume = resume_flag(o.last, o.w) or (hit.group(7) or "")
        o.stage, o.beat = progress_of_line(v, t.name) or ("", "")
        o.since = (hit.group(6) or "")[:10] + " " + (hit.group(6) or "")[10:] if hit.group(6) else ""
        return o

    def run_todo(self, args, repo=""):
        """agent-file.sh todo <args> in the main repo (or the repo of a child task) -> (ok, first line of the message)."""
        cmd = [os.path.join(HERE, "agent-file.sh"), "todo"] + args
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, cwd=repo or self.ctx.main, timeout=60,
                               stdin=subprocess.DEVNULL)
            ok, msg = r.returncode == 0, (r.stderr or r.stdout)
        except (OSError, subprocess.SubprocessError) as e:
            ok, msg = False, str(e)
        return ok, (msg.strip().splitlines() or [""])[0][:150]

    def main_stage_since(self, name, repo=""):
        """board-eta: the "since" of the todo line's stage when it is e2e or merge (the main manager's own), else None."""
        for line in read_lines(self.ctx.for_repo(repo).file("agent_todo.txt")):
            parts = line.split(" | ")
            if parts[0].strip() == name:
                for f in parts[1:]:
                    m = re.match(r"stage (e2e|merge) since (\d{4}-\d\d-\d\d \d\d:\d\d)", f.strip())
                    if m:
                        return m.group(2)
        return None

    def carry_stage(self, t, stage, beat="", since=""):
        """The newest STAGE, HEARTBEAT or STEP line of the task goes into the main repo's todo line (the main repo
        is the brain): its stage by todo stage, a heartbeat's "<m>m <text>" by todo beat.
        board-eta: while the todo stage is e2e or merge, only a STAGE line newer than it is carried (a new round)."""
        held = self.main_stage_since(t.name, t.repo)
        forced = held is not None and bool(since) and since > held
        if held is not None and not forced:
            return
        if stage and (stage != t.laststage or forced):
            old = t.laststage.split()
            # a heartbeat knows only the stage word: it keeps the carried "workers <i>/<m>"
            keep = len(old) == 2 and stage == old[0] and not forced
            if not keep:
                t.laststage, t.lastbeat = stage, ""
                ok, msg = self.run_todo(["stage", t.name] + stage.split()[:2], t.repo)
                if ok:
                    out("%s stage %s: %s" % (hhmm(), t.name, stage))
                else:
                    out("%s stage %s: not carried (%s)" % (hhmm(), t.name, msg))
        if beat and beat != t.lastbeat:
            t.lastbeat = beat
            ok, msg = self.run_todo(["beat", t.name, beat], t.repo)
            if ok:
                out("%s beat %s: %s" % (hhmm(), t.name, beat))
            else:
                out("%s beat %s: not carried (%s)" % (hhmm(), t.name, msg))

    def baseline(self, t):
        """The first read of a task: file signals already there are the baseline (B5, R2, R13)."""
        t.based = True
        saved = self.saved.get(t.name) or {}
        o = self.observe(t)
        sig = saved.get("signals")
        t.pending = saved["pending"] if isinstance(saved.get("pending"), dict) else None
        if o.kind == "exited" or (o.kind == "ok" and o.exited):
            if t.pane not in t.lost:
                t.urgent = True
        if o.kind != "ok":
            if isinstance(sig, int):
                t.base = sig
                if isinstance(saved.get("last"), str):
                    t.last = saved["last"]
            self.load_stall(t, saved)
            return
        self.carry_stage(t, o.stage, o.beat, o.since)
        if isinstance(sig, int):
            if o.fn < sig:
                t.base, t.last = o.fn, o.last
            else:
                t.base = sig
                t.last = saved["last"] if isinstance(saved.get("last"), str) else o.last
        else:
            t.base, t.last = o.fn, o.last
            if not saved and o.fn > 0 and o.w > 0:
                # watch-first-read-signal: a task this watch never saw, its newest wake line still unanswered
                # (no later ANSWER:, ACK or TELL): the manager was never told, so it is not baseline
                t.base, t.last = o.fn - 1, ""
        if o.fn > t.base or (o.fn == t.base and o.last[:LAST_CUT] != (t.last or "")[:LAST_CUT]):
            t.urgent = True
            t.unread = o
        screen = "\n".join(o.lines)
        t.prev_ok, t.prev_screen, t.prev_fp = True, screen, (o.fn, o.fl)
        t.confirmed = now_text()
        t.changed = ""
        if saved.get("changed") and saved.get("lines") == o.fl:
            t.changed = saved["changed"]
        elif not t.env:
            try:
                m = os.path.getmtime(os.path.join(t.path, "agent_state.txt"))
                t.changed = datetime.datetime.fromtimestamp(m).strftime("%Y-%m-%d %H:%M")
            except OSError:
                pass
        if not t.changed:
            t.changed = t.confirmed
        self.load_stall(t, saved)
        if t.stall_reason and not stall_held(t, screen, t.prev_fp):
            t.stall_reason = ""

    def load_stall(self, t, saved):
        s = saved.get("stall")
        if isinstance(s, str) and s:
            t.stall_reason, _, t.stall_screen = s.partition("\n")
            sf = saved.get("stall_file")
            t.stall_fp = tuple(sf) if isinstance(sf, list) and len(sf) == 2 else None

    # ---- one sweep

    def relaunch_line(self, t, open_todo=None):
        """The line that resumes a lost task manager pane by name (a pane that died after idle compaction keeps
        its history), or None when the task has no open todo line or is at stage merge (the merge deputy closes it)."""
        names = self.todo_names() if open_todo is None else open_todo
        if t.name not in names or names[t.name]:
            return None
        try:
            import agent_conf
            spec = str(agent_conf.get("task_manager"))
            model = agent_conf.cli_model(spec)
            effort = spec.partition(":")[2] or "high"
            mode = str(agent_conf.get("permission_mode"))
        except Exception:
            return None
        try:
            root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            p = subprocess.run([os.path.join(root, "bin", "agent-settings.sh"), "pane-mode"], capture_output=True,
                               text=True, timeout=30, stdin=subprocess.DEVNULL)
            if p.returncode == 0:
                for word in p.stdout.splitlines():
                    if word.strip() in PANE_MODES:
                        mode = word.strip()
                        break
        except (OSError, subprocess.SubprocessError):
            pass
        title = "%s Task Manager" % t.name
        if terminal_mode():
            def quoted(text):
                return "'" + text.replace("'", "'\\''") + "'"
            script = shlex.quote(os.path.join(root, "bin", "agent-runtime.sh"))
            return ("  relaunch %s: %s launch %s %s \"AGENT_ROLE=task-manager claude --resume '%s' --name '%s' "
                    "--model '%s' --effort %s --permission-mode %s\"; then agent-file.sh tell: continue from agent_state.txt"
                    % (t.name, script, quoted(t.path), quoted(title), title, title, model, effort, mode))
        return ("  relaunch %s: orca terminal create %s--worktree path:%s --title \"%s\" --command "
                "\"AGENT_ROLE=task-manager claude --resume '%s' --name '%s' --model '%s' --effort %s --permission-mode %s\" --json; "
                "then agent-file.sh tell: continue from agent_state.txt"
                % (t.name, "--environment %s " % t.env if t.env else "", t.path, title, title, title, model, effort, mode))

    def lost(self, t, events):
        """R3: LOST once per pane handle."""
        if t.pane not in t.lost:
            t.lost.add(t.pane)
            line = self.relaunch_line(t)
            events.append(("WATCH LOST %s: pane exited %s" % (t.name, exit_cause_text(t.env, t.pane)),
                           [line] if line else None))
        return "lost"

    def evaluate(self, t, o, events):
        """Folds one Obs into the task; returns the state word of the sweep line."""
        if o.kind == "exited":
            return self.lost(t, events)
        if o.kind == "fail":
            t.fails += 1
            if t.fails >= 3:
                events.append(("WATCH LOST %s: %s" % (t.name, o.err), None))
            return "fail %d/3" % t.fails
        t.fails = 0
        self.carry_stage(t, o.stage, o.beat, o.since)
        now = now_text()
        t.confirmed = now
        screen = "\n".join(o.lines)
        fp = (o.fn, o.fl)
        if t.prev_fp is not None and fp != t.prev_fp:
            t.changed = now
        elif not t.changed:
            t.changed = now
        file_same = t.prev_ok and fp == t.prev_fp
        shells = (shells_running(screen) and not self.shells_lapsed(t, o, now, screen)) or self.run_started(t, o, now)
        if file_same and screen == t.prev_screen and not shells:
            t.same += 1
        else:
            t.same = 0
        idle_prompt = is_idle_prompt(o.lines)
        t.idle = t.idle + 1 if (idle_prompt and file_same and not shells) else 0
        t.prev_ok, t.prev_screen, t.prev_fp = True, screen, fp
        blocked = permission_prompt(o.lines)
        if not blocked:
            t.prompt_since = ""
        elif not t.prompt_since:
            t.prompt_since = now
        waiting = o.w > 0
        held_reason = ""
        if t.stall_reason:
            if stall_held(t, screen, fp):
                held_reason = t.stall_reason
            else:
                t.stall_reason = ""
        # wake lines (B5, R12, R13)
        fired, note, quiet = [], "", []
        if t.base is None or o.fn < t.base:
            t.base, t.last = o.fn, o.last
        elif o.fn > t.base:
            k = o.fn - t.base
            if o.wakes:
                fired = o.wakes[t.base:o.fn]
                quiet = (o.answered + [False] * len(o.wakes))[t.base:o.fn]
            else:
                fired = [o.last]
                quiet = [k == 1 and o.w == 0 and OPEN_WAKE.match(o.last) is not None]
                if k > 1:
                    note = "+%d earlier new wake line%s: read agent_state.txt" % (k - 1, "" if k == 2 else "s")
            t.base, t.last = o.fn, o.last
        elif t.last is not None and o.last[:LAST_CUT] != t.last[:LAST_CUT]:
            fired = [o.last]
            quiet = [o.w == 0 and OPEN_WAKE.match(o.last) is not None]
            t.last = o.last
        else:
            t.last = o.last
        # watch-tell W2: a MOCK READY / QUESTION: line that a later line answered does not wake
        fired = [l for l, q in zip(fired, quiet or [False] * len(fired)) if not q]
        # gate-one-signal: several new QUESTION: lines of one sweep are one gate: one signal, the first line and a count
        asked = [i for i, l in enumerate(fired) if QUESTION_LINE.match(l)]
        if len(asked) > 1:
            more = len(asked) - 1
            fired[asked[0]] += " (+%d more question%s: read agent_state.txt)" % (more, "" if more == 1 else "s")
            fired = [l for i, l in enumerate(fired) if i not in asked[1:]]
        if not self.follow:
            self.track_delivered(t, o, fired, events)
        for i, line in enumerate(fired):
            ev = list(o.lines[-15:])
            if note and i == len(fired) - 1:
                ev = [note] + ev
            events.append(("WATCH SIGNAL %s: %s" % (t.name, line), ev))
        if o.exited:
            return self.lost(t, events)
        if not fired:
            reason = ""
            if blocked and t.same >= 1:
                reason = "blocked on prompt"
            elif login_expired(o.lines):
                reason = "login expired"
            elif not waiting:
                if idle_prompt and t.idle >= 2:
                    reason = "idle prompt"
                elif t.same >= 3:
                    reason = "no change"
            if reason and reason != held_reason:
                t.stall_reason, t.stall_screen, t.stall_fp = reason, screen, fp
                said = prompt_flag(o.lines, t.prompt_since, now) if reason == "blocked on prompt" else reason
                if reason == "blocked on prompt":
                    said += " -> " + prompt_advice(pane_is_managers(self.ctx.for_repo(t.repo), t.name))
                events.append(("WATCH STALL %s: %s" % (t.name, said), o.lines[-15:]))
        if waiting:
            return "waiting"
        if t.idle > 0:
            return "idle %d" % t.idle
        if t.same > 0:
            return "same %d" % t.same
        return "ok"

    def track_delivered(self, t, o, fired, events):
        """watch-lost-wake: a wake line this watch prints is delivered: a restarted watch never fires it again. It is
        reminded ONCE after watch_unheard_min minutes, and only for a line that still needs the manager: QUESTION:,
        MOCK READY (until ANSWER:, ACK or TELL) and DONE FAIL (until a TELL or a fix). A DONE PASS counts as handled
        when its todo line is at stage e2e or merge, a CHECK line of the task is filed, or the todo line is gone
        (a review, gate and merge write no TELL). CLOSE CASE and DESIGN lines never remind. A new wake line starts a
        new record. The follower never calls this."""
        if fired and WAKE.match(o.last or ""):
            t.pending = {"line": o.last, "at": time.time(), "reminded": False}
            return
        p = t.pending
        if not p:
            return
        line = str(p.get("line"))
        if o.w <= 0 or (o.last or "")[:LAST_CUT] != line[:LAST_CUT]:
            t.pending = None
        elif not p.get("reminded") and time.time() - float(p.get("at") or 0) >= unheard_s():
            kind = re.sub(r"^\[[^\]]*\] ", "", line)
            if not (OPEN_WAKE.match(line) or kind.startswith("DONE FAIL")
                    or (kind.startswith("DONE PASS")
                                                  and not self.pass_handled(t.name, p.get("at"), self.task_head(t), t.repo))):
                return
            p["reminded"] = True
            mins = max(1, int((time.time() - float(p.get("at") or 0)) / 60))
            events.append(("WATCH REMIND %s: still unhandled after %d min: %s" % (t.name, mins, line), None))

    def task_head(self, t):
        """The 12-letter head of the task's folder, or "" when it cannot be read."""
        try:
            r = subprocess.run(["git", "-C", t.path, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10)
            return r.stdout.strip()[:12] if r.returncode == 0 else ""
        except (OSError, ValueError, subprocess.SubprocessError):
            return ""

    def pass_handled(self, name, since=None, head="", repo=""):
        """A DONE PASS the manager is working on: the todo line is gone, at stage e2e or merge, or a CHECK line is filed.
        With `since` (the epoch of the pending wake) only a CHECK line dated at or after that minute counts, or one for
        the current `head`: an old round's CHECK lines never hide a fix round's new DONE PASS."""
        found = False
        ctx = self.ctx.for_repo(repo)
        for line in read_lines(ctx.file("agent_todo.txt")):
            parts = line.split(" | ")
            if parts[0].strip() == name:
                found = True
                if any(re.match(r"stage (e2e|merge)\b", f.strip()) for f in parts[1:]):
                    return True
        if not found:
            return True
        prefix = "CHECK %s " % name
        for l in read_lines(ctx.file("agent_state.txt")):
            if not l.lstrip().startswith(prefix):
                continue
            if since is None:
                return True
            if head and re.search(r"\| at %s\b" % re.escape(head[:12]), l):
                return True
            when = parse_time(l.rstrip().rsplit(" | ", 1)[-1])
            floor = datetime.datetime.fromtimestamp(float(since)).replace(second=0, microsecond=0)
            if when is not None and when >= floor:
                return True
        return False

    def shells_lapsed(self, t, o, now, screen):
        """The shells on screen stop excusing an idle prompt when the state file has been quiet for more than
        4 x watch_quiet_min, or the screen says `Compacted while idle` (the background completion is likely lost)."""
        if not is_idle_prompt(o.lines):
            return False
        if "Compacted while idle" in screen:
            return True
        since = parse_time(t.changed)
        here = parse_time(now)
        return since is not None and here is not None and (here - since).total_seconds() / 60 > 4 * quiet_limit()

    def run_started(self, t, o, now):
        """The newest state line says a background run started, and the file has not been quiet for watch_quiet_min
        yet: the manager waits for its own run, not stalled."""
        if not o.started:
            return False
        since = parse_time(t.changed)
        here = parse_time(now)
        return since is not None and here is not None and (here - since).total_seconds() / 60 < quiet_limit()

    def one_sweep(self):
        fresh = self.prepare(False)
        events, states = [], []
        open_todo = None
        for t in self.tasks.values():
            if t.watched:
                t.no_tm_lost = False
                t.no_tm_cleared = True
            if not t.watched:
                if t.why == "no task manager pane" and not t.no_tm_lost:
                    if open_todo is None:
                        open_todo = self.todo_names()
                    # once per loss; no open todo line = a quiet line; stage merge = the merge deputy closes the pane
                    if t.name in open_todo and not open_todo[t.name]:
                        t.no_tm_lost = True
                        line = self.relaunch_line(t, open_todo)
                        events.append(("WATCH LOST %s: no task manager pane" % t.name, [line] if line else None))
                states.append((t.name, "not watched"))
            elif t.name in fresh:
                # watch-first-read-now: a signal already there wakes in this sweep; with none, stall and lost
                # counting starts at the next one
                state = "ok"
                if t.unread is not None:
                    t.prev_ok = False
                    state = self.evaluate(t, t.unread, events)
                states.append((t.name, state))
            else:
                states.append((t.name, self.evaluate(t, self.observe(t), events)))
        self.scan_orphans()
        self.check_slots(events)
        self.sweep_time = now_text()
        out("%s sweep: %s" % (hhmm(), ", ".join("%s %s" % s for s in states) or "no targets"))
        self.write_status()
        self.health_warn()
        for line, evidence in events:
            out(line)
            for l in evidence or []:
                out(l)
        if events:
            self.point_to_rules()
        return events

    @staticmethod
    def health_every():
        try:
            return float(os.environ.get("AGENT_HEALTH_EVERY_S", "300"))
        except ValueError:
            return 300.0

    def health_warn(self):
        """machine-health rule 5: one warning line when a connected machine is over the limits (CPU idle under 20%,
        swap over 90%). Looks every AGENT_HEALTH_EVERY_S (300) seconds, not on every sweep: each look is a shell on that
        machine. Never raises, never ends the watch (it is a line, not a wake)."""
        try:
            if terminal_mode() or time.time() < self.health_next:     # the machines are Orca's
                return
            self.health_next = time.time() + self.health_every()
            if HERE not in sys.path:
                sys.path.insert(0, HERE)
            import agent_health
            for env in agent_health.environments():
                ok, lines = agent_health.remote_exec(env, self.ctx.main, ["limits"], wait_s=45)
                if ok and lines:
                    out("WATCH HEALTH %s: %s" % (env, lines[0]))
        except Exception:
            return

    def point_to_rules(self):
        """One line to the rules of a wake, once per session (marker <git common dir>/agent_point_<sid>_watch)."""
        line = "Handle it: rules/watch.md (W15). The watch only points."
        try:
            sid = re.sub(r"[^A-Za-z0-9_.-]", "_", os.environ.get("CLAUDE_CODE_SESSION_ID", ""))
            if sid:
                marker = os.path.join(self.ctx.gitdir, "agent_point_%s_watch" % sid)
                if os.path.exists(marker):
                    return
                with open(marker, "w") as fh:
                    fh.write(now_text() + "\n")
        except OSError:
            pass
        out(line)

    # ---- the room wake: a queued task that `agent-file.sh next` would start, said once

    def room_ctxs(self):
        """[Ctx] of this repo, then of each both-sided child repo (agent_child.children): the room's files."""
        return [self.ctx] + [self.ctx.for_repo(path) for _n, path in child_repos(self.ctx)]

    def todo_names(self):
        """{name: True when its todo line is at stage merge} of the open todo lines, own and child repos."""
        names = {}
        for rctx in self.room_ctxs():
            for line in read_lines(rctx.file("agent_todo.txt")):
                parts = line.split(" | ")
                name = parts[0].strip()
                if name and not name.startswith("#") and name not in names:
                    names[name] = any(re.match(r"stage merge\b", f.strip()) for f in parts[1:])
        return names

    def queued_in(self, rctx):
        """The names of the open todo lines of one repo with an open queue wait."""
        names = []
        for line in read_lines(rctx.file("agent_todo.txt")):
            parts = line.split(" | ")
            if parts[0].strip() and any(f.startswith("waiting queue ") or f == "waiting queue" for f in parts[3:]):
                names.append(parts[0].strip())
        return names

    def queued_names(self):
        """The names of the open todo lines with an open queue wait, own and child repos."""
        names = []
        for rctx in self.room_ctxs():
            names += [n for n in self.queued_in(rctx) if n not in names]
        return names

    def check_slots(self, events):
        try:
            queued = self.queued_names()
            self.slots = [n for n in self.slots if n in queued]
            if not queued:
                return
            script = os.path.join(HERE, "agent-file.sh")
            for rctx in self.room_ctxs():
                mine = self.queued_in(rctx)
                if not mine:
                    continue
                r = subprocess.run([script, "next"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, universal_newlines=True, cwd=rctx.main, timeout=240)
                if r.returncode != 0:
                    continue
                for line in r.stdout.splitlines():
                    if not line.startswith("START "):
                        continue
                    name = line[6:].split(" | ")[0].strip()
                    if name in mine and name not in self.slots:
                        self.slots.append(name)
                        events.append(("WATCH ROOM %s: can start (run agent-file.sh next)" % name, None))
        except Exception:
            return

    # ---- B16

    def scan_orphans(self):
        ctx = self.ctx
        r = orca(["terminal", "list", "--json"])
        if not r.ok:
            return
        terms = [t for t in (r.result().get("terminals") or []) if isinstance(t, dict)
                 and t.get("connected") is not False and t.get("orphaned") is not True]
        if not self.repo_id:
            for t in terms:
                wid = str(t.get("worktreeId") or "")
                if same_path(t.get("worktreePath"), ctx.main) and "::" in wid:
                    self.repo_id = wid.split("::")[0]
                    break
        if not self.repo_id:
            w = orca(["worktree", "list", "--json"])
            if w.ok:
                for e in (w.result().get("worktrees") or []):
                    if isinstance(e, dict) and same_path(e.get("path"), ctx.main) and e.get("repoId"):
                        self.repo_id = str(e["repoId"])
                        break
        room = self.room_ctxs()
        mine_paths = [ctx.main]
        known = set()
        for rctx in room:
            mine_paths += rctx.git_worktrees() + [rctx.main]
            for line in read_lines(rctx.file("agent_worktree.txt")):
                p = line.split(" | ")[0].strip()
                if p:
                    known.add(p)
                    known.add(norm(p))
            for line in read_lines(rctx.file("agent_todo.txt")):
                for f in line.split(" | ")[3:]:
                    if f.startswith("on "):
                        p = f[3:].strip().partition(" ")[2].strip()
                        if p:
                            known.add(p)
                            known.add(norm(p))
        found = []
        for t in terms:
            path = str(t.get("worktreePath") or "")
            wid = str(t.get("worktreeId") or "")
            mine = bool(self.repo_id) and wid.startswith(self.repo_id + "::")
            mine = mine or any(under(path, m) for m in mine_paths)
            if not mine or t.get("agentIdentity") != "claude" or not path:
                continue
            if any(same_path(path, r.main) for r in room) or path in known or norm(path) in known:
                continue
            found.append({"path": path, "title": str(t.get("title") or ""), "handle": str(t.get("handle") or "")})
        self.orphans = found
        for o in found:
            if o["path"] not in self.orphans_printed:
                self.orphans_printed.add(o["path"])
                out("%s watch: live pane with no task line: %s (%s)" % (hhmm(), o["path"], o["title"]))

    # ---- main loop

    def run(self):
        if self.follow:
            why = version_ends()
            pid = self.load_status().get("pid")
            if not why and isinstance(pid, int) and pid != os.getpid() and str(pid) != os.environ.get(
                    "AGENT_WATCH_PARENT", "") and pid_alive(pid) and is_all_watch(pid):
                why = "a watch runs (pid %d): a follower never takes its place" % pid   # watch-lost-wake
            if why:
                out("%s watch follower ends: %s" % (hhmm(), why))
                return 0
        else:
            if not self.is_seat():
                pid = self.load_status().get("pid")
                if isinstance(pid, int) and pid != os.getpid() and pid_alive(pid) and is_all_watch(pid):
                    out("%s watch --all ends: a watch runs (pid %d); a watch started in a worktree of the repo "
                        "never takes its place" % (hhmm(), pid))     # watch-replace-check
                    return 0
            else:
                self.replace_older()
            self.print_unheard()
        status = self.load_status()
        self.saved = {k: v for k, v in (status.get("tasks") or {}).items() if isinstance(v, dict)}
        if isinstance(status.get("slots"), list):
            self.slots = [n for n in status["slots"] if isinstance(n, str)]
        signal.signal(signal.SIGTERM, self.on_term)
        out("%s watch --all: start (pid %d), every %s min" % (hhmm(), os.getpid(), fmt_num(self.interval_min)))
        self.prepare(True)
        urgent = any(t.urgent for t in self.tasks.values())
        self.sweep_time = now_text()
        self.write_status()
        self.owns = True
        n = 0
        idle_n, first, cap = 0, True, self.idle_cap()
        next_at = time.time() + self.iv
        while True:
            if not (urgent and first):
                time.sleep(max(0.0, next_at - time.time()))      # R8: a fixed cadence
            next_at = max(next_at + self.iv, time.time())
            n += 1
            first = False
            if self.follow:
                why = self.follow_ends()
                if why:
                    out("%s watch follower ends: %s" % (hhmm(), why))
                    self.note_unheard([], final=True)
                    return 0
            events = self.one_sweep()
            if self.follow:
                self.note_unheard(events)
            self.housekeep_round()
            if events and not self.follow:
                self.start_follower()
                return 0
            if self.idle_sweep():
                # watch-owner-wait: only the owner's waits are open: this sweep does not count toward --max,
                # the idle cap (watch_idle_cap_hours) does
                n -= 1
                idle_n += 1
                if idle_n >= cap and not self.hold_for_queue():
                    out("WATCH MAX all")
                    return 0
                continue
            idle_n = 0
            if n >= self.max and not self.hold_for_queue():     # a queued task keeps the sweep going (room-check-one-rule)
                out("WATCH MAX all")
                if self.follow:
                    self.note_unheard([], final=True)
                return 0

    def hold_for_queue(self):
        """True while any todo line (own or child repo) waits on the queue: the watch does not end at WATCH MAX, it keeps
        rechecking the room every sweep. One line says so, once. AGENT_WATCH_QUEUE_HOLD_SWEEPS (tests): the most extra sweeps."""
        try:
            if not self.queued_names():
                return False
        except Exception:
            return False
        self.held = getattr(self, "held", 0) + 1
        try:
            limit = int(os.environ.get("AGENT_WATCH_QUEUE_HOLD_SWEEPS") or 0)
        except ValueError:
            limit = 0
        if limit > 0 and self.held > limit:
            return False
        if self.held == 1:
            out("%s watch --all: a task waits on the queue, sweeping on past --max" % hhmm())
        return True

    def idle_cap(self):
        """Idle sweeps that end the watch: watch_idle_cap_hours in sweeps (AGENT_WATCH_IDLE_CAP_SWEEPS: tests)."""
        try:
            env = int(os.environ.get("AGENT_WATCH_IDLE_CAP_SWEEPS") or 0)
        except ValueError:
            env = 0
        if env > 0:
            return env
        import agent_conf
        hours = agent_conf.CONSTANTS["watch_idle_cap_hours"]
        return max(1, int(math.ceil(hours * 60 / max(1, self.interval_min))))

    def idle_sweep(self):
        """True when no task is watched and every open todo line has an open owner wait
        (waiting question|review|mock|hold since ...); a queue wait, a line with no wait or no line: False."""
        if any(t.watched for t in self.tasks.values()):
            return False
        opened = 0
        for line in [l for rctx in self.room_ctxs() for l in read_lines(rctx.file("agent_todo.txt"))]:
            parts = line.split(" | ")
            if not parts[0].strip() or parts[0].strip().startswith("#"):
                continue
            opened += 1
            fields = [f.strip() for f in parts[3:]]
            if not any(re.match(r"waiting (question|review|mock|hold) since ", f) for f in fields):
                return False
            # like the board (agent_board.py todo_row): a wait with a `who` is the owner's only when who is the owner
            who = [f[4:].strip().lower() for f in fields if f.startswith("who ")]
            if who and who[0] not in ("you", "owner", "\u4f60"):
                return False
        return opened > 0

    # ---- the follower (watch-tell W1, idea 52): the exit wakes the main manager; the board must not freeze until
    # the watch is started again

    def follow_max(self):
        """Sweeps of a follower: AGENT_WATCH_FOLLOW_MAX (default 20; 0 = no follower; tests set it)."""
        try:
            return int(os.environ.get("AGENT_WATCH_FOLLOW_MAX") or DEFAULT_MAX)
        except ValueError:
            return DEFAULT_MAX

    def follow_ends(self):
        """Why this follower must end now, or "": a newer watch took the status file (its pid is neither ours nor
        the parent's that started us), or the main manager's lock names no live pid."""
        gone = version_ends()
        if gone:
            return gone
        pid = self.load_status().get("pid")
        parent = os.environ.get("AGENT_WATCH_PARENT", "")
        if isinstance(pid, int) and pid != os.getpid() and str(pid) != parent:
            return "a newer watch runs (pid %d)" % pid
        lock = (read_text(os.path.join(self.ctx.gitdir, "agent_main.lock")) or "").split()
        if not lock or not lock[0].isdigit() or not pid_alive(int(lock[0])):
            return "the main manager is gone"
        return ""

    # ---- watch-lost-wake: an event that reached no live listener is itself an event

    def unheard_path(self):
        return os.path.join(self.ctx.gitdir, "agent_watch_unheard.txt")

    def note_unheard(self, events, final=False):
        """Follower: what it logs wakes nobody. A wake line still unheard after N min (or when the follower ends) goes
        to <git dir>/agent_watch_unheard.txt: the next session watch prints it at once, and the CEO board counts it."""
        try:
            held = getattr(self, "held", None)
            if held is None:
                held = self.held = []
            now = time.time()
            for line, _ev in events:
                held.append((now, line))
            due = [h for h in held if final or now - h[0] >= unheard_s()]
            if not due:
                return
            self.held = [h for h in held if h not in due]
            os.makedirs(self.ctx.gitdir, exist_ok=True)
            with open(self.unheard_path(), "a", encoding="utf-8") as fh:
                for at, line in due:
                    fh.write("%s | %s\n" % (datetime.datetime.fromtimestamp(at).strftime("%Y-%m-%d %H:%M"), line))
        except Exception:
            return

    def print_unheard(self):
        """Session watch start: the lines no watch heard, once, then the file is gone."""
        try:
            path = self.unheard_path()
            lines = [l for l in read_lines(path) if l.strip()]
            if not lines:
                return
            os.remove(path)
            out("UNHEARD %d: no watch was listening when these came (the follower only logged them):" % len(lines))
            for l in lines:
                out("  " + l)
        except Exception:
            return

    def start_follower(self):
        """The watch of the main manager (no AGENT_ROLE, a live main-manager lock) leaves one detached
        `agent_watch.py --all --follow` before it exits. It carries stages, stalls and the housekeep timer and logs its
        signals to <git dir>/agent_watch_follow.log; it never moves the reported position, so the next watch
        signals every line it only logged. A newer --all replaces it (R9). Never raises."""
        try:
            n = self.follow_max()
            if n <= 0 or os.environ.get("AGENT_ROLE"):
                return
            lock = (read_text(os.path.join(self.ctx.gitdir, "agent_main.lock")) or "").split()
            if not lock or not lock[0].isdigit() or not pid_alive(int(lock[0])):
                return
            env = dict(os.environ)
            env["AGENT_WATCH_INTERVAL_S"] = fmt_num(self.iv)
            env["AGENT_WATCH_PARENT"] = str(os.getpid())
            log = open(os.path.join(self.ctx.gitdir, "agent_watch_follow.log"), "a", encoding="utf-8")
            log.write("%s watch follower: started after a signal of pid %d\n" % (now_text(), os.getpid()))
            log.flush()
            subprocess.Popen([sys.executable, os.path.abspath(__file__), "--all", "--follow", "--max", str(n)],
                             stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=env, cwd=self.ctx.cwd,
                             start_new_session=True)
            log.close()
            out("%s watch: a follower keeps the board moving (log: %s); it wakes nobody, it never replaces this watch"
                % (hhmm(), log.name))
            out("NEXT: handle the signal, then start `agent-watch.sh --all` in the background again at once")
        except Exception:
            return

    # ---- housekeep timer (W8): the main manager's pass every housekeep_interval_min minutes

    def hk_interval(self):
        try:
            here = os.path.dirname(os.path.abspath(__file__))
            if here not in sys.path:
                sys.path.insert(0, here)
            import agent_conf
            return int(agent_conf.get("housekeep_interval_min"))
        except Exception:
            return 120

    def housekeep_round(self):
        """Runs agent-housekeep.sh --apply when it is due. Never raises, never ends the watch. Main manager only:
        no AGENT_ROLE, and the main-manager lock names a live pid (that pid is the CLAUDE_PID the pass checks)."""
        try:
            n = self.hk_interval()
            if n <= 0 or os.environ.get("AGENT_ROLE"):
                return
            lock = (read_text(os.path.join(self.ctx.gitdir, "agent_main.lock")) or "").split()
            if not lock or not lock[0].isdigit() or not pid_alive(int(lock[0])):
                return
            last = (read_text(os.path.join(self.ctx.gitdir, "agent_housekeep.last")) or "").split()
            if last and last[0].isdigit() and time.time() - int(last[0]) < n * 60:
                return
            script = os.path.join(HERE, "agent-housekeep.sh")
            if not os.access(script, os.X_OK):
                return
            env = dict(os.environ, CLAUDE_PID=lock[0], CLAUDE_PROJECT_DIR=self.ctx.main)
            env.pop("AGENT_ROLE", None)
            subprocess.run([script, "--apply"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, env=env, cwd=self.ctx.main, timeout=900)
        except Exception:
            return

    def on_term(self, signum, frame):
        """R9: a newer --all replaced this one (it wrote its pid into the status file first)."""
        pid = self.load_status().get("pid")
        if isinstance(pid, int) and pid != os.getpid() and pid_alive(pid) and is_all_watch(pid):
            if not self.follow and is_follower(pid):
                # watch-lost-wake: a detached follower wakes nobody, it never replaces a session watch
                out("%s watch: a stop from follower pid %d is ignored; this watch keeps running" % (hhmm(), pid))
                st = self.load_status()
                st["pid"] = os.getpid()
                self.dump_status(st)
                return
            out("WATCH REPLACED all: a newer watch runs (pid %d); do not restart" % pid)
            os._exit(0)
        os._exit(143)


def unheard_s():
    """N of watch-lost-wake in seconds: watch_unheard_min (5) minutes; AGENT_WATCH_UNHEARD_S wins (tests)."""
    try:
        return float(os.environ["AGENT_WATCH_UNHEARD_S"])
    except (KeyError, ValueError):
        pass
    try:
        import agent_conf
        return float(agent_conf.CONSTANTS["watch_unheard_min"]) * 60
    except Exception:
        return 300.0


def watch_args(pid):
    try:
        return subprocess.run(["ps", "-o", "args=", "-p", str(pid)], capture_output=True, text=True,
                              timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def is_follower(pid):
    """A detached `agent_watch.py --all --follow`: it logs, it wakes nobody."""
    return is_all_watch(pid) and "--follow" in watch_args(pid)


def version_key(text):
    try:
        return tuple(int(x) for x in text.split("."))
    except AttributeError:          # a version that is not text: the caller's ValueError path ("does not end")
        raise ValueError("bad version: %r" % (text,))


def version_ends():
    """watch-lost-wake: "" or why a follower of an older plugin version ends. It compares itself with the installed
    path in <plugins>/installed_plugins.json (auto-pipeline@auto-pipeline), never with the folders of the cache: an
    orphan newer folder ends nobody. Unreadable file or no entry: it does not end."""
    try:
        own = os.path.dirname(HERE)
        plugins = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(own))))
        with open(os.path.join(plugins, "installed_plugins.json"), encoding="utf-8") as fh:
            entries = json.load(fh)["plugins"]["auto-pipeline@auto-pipeline"]
        paths = [e["installPath"] for e in entries if isinstance(e, dict) and e.get("installPath")]
        vers = [e["version"] for e in entries if isinstance(e, dict) and e.get("installPath") and e.get("version")]
        if not paths or any(os.path.normpath(p) == os.path.normpath(own) for p in paths):
            return ""
        mine = os.path.basename(own)
        newest = max(vers, key=version_key)
        if version_key(newest) > version_key(mine):
            return "plugin updated: this follower is %s, installed %s" % (mine, newest)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return ""


def is_all_watch(pid):
    try:
        args = subprocess.run(["ps", "-o", "args=", "-p", str(pid)], capture_output=True, text=True,
                              timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return ("agent-watch" in args or "agent_watch" in args) and "--all" in args


def stall_held(t, screen, fp):
    """R4: an idle-prompt or login stall is held by (reason, file) only; a no-change stall also by the screen."""
    if fp != t.stall_fp:
        return False
    return t.stall_reason in ("idle prompt", "login expired", "blocked on prompt") or screen == t.stall_screen


def login_expired(lines):
    """R22, R22b: on a screen that is not busy, in the 10 lines above the input prompt line (the last line
    starting with a prompt, box chars ignored), else in the last 10 lines."""
    if any("esc to interrupt" in l for l in lines):
        return False
    region = lines[-10:]
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].lstrip(BOX_CHARS).startswith("\u276f"):
            region = lines[max(0, i - 10):i]
            break
    return any(w in l for l in region for w in LOGIN_TEXTS)


PROMPT_MENU = re.compile(r"^1\. Yes\b")
PROMPT_NO = re.compile(r"^\d\. No\b")
PROMPT_MARK = re.compile(r"^\u276f\s*\d\.\s")
HUMAN_ONLY = "tell the human: only a human answers a permission prompt (then add the missing allow rule or change the command)"
PROMPT_OWN = ("answer it yourself (you launched it): read the pane, check the command is within the task, log it "
              "(agent-file.sh state add), then send the choice by its option number (orca terminal send); wrong -> "
              "reject: tell the child to cancel and do it another way, with the reason; Orca refuses "
              "(agent_prompt_blocked) -> never fake a keypress, log PROMPT BLOCKED <pane>: <prompt> | "
              "agent_prompt_blocked | choice <c> | why <why> (the board then shows one owner step); cannot decide "
              "-> one owner question")


# the same for a Terminal window: the script types there, and nothing of Orca applies
PROMPT_WINDOW = ("answer it yourself (you launched it): read the pane, check the command is within the task, log it "
                 "(agent-file.sh state add), then send the choice by its option number (agent-runtime.sh type <handle> "
                 "<number>); wrong -> reject: tell the child to cancel and do it another way, with the reason; cannot "
                 "decide -> one owner question")


def prompt_advice(own):
    """manager-answers-prompts: the text after a blocked-on-prompt stall. own: the pane was launched by the main
    manager (it answers itself); else only a human answers."""
    if own and terminal_mode():
        return PROMPT_WINDOW
    return PROMPT_OWN if own else HUMAN_ONLY


def pane_is_managers(ctx, name):
    """True when the main manager launched the pane of this task (agent_watchfile.manager_launched); any doubt: False."""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        old = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            if here not in sys.path:
                sys.path.insert(0, here)
            import agent_watchfile
        finally:
            sys.dont_write_bytecode = old
        return agent_watchfile.manager_launched(read_lines(ctx.file("agent_worktree.txt")), name)
    except Exception:
        return False


def permission_prompt(lines):
    """prompt-trap: the pane shows a Claude Code permission prompt. Blank rows at the end are ignored, then the last 15
    lines must hold the selection marker on a numbered option (`❯ 1. Yes`, as login_expired anchors on ❯), the `1. Yes`
    option, and `Do you want to ...` or a `2. No` / `3. No` option. A chat list `⏺ 1. Yes ... 2. No` has no marker."""
    rows = [l.strip().lstrip(BOX_CHARS).rstrip(BOX_CHARS) for l in lines]
    while rows and not rows[-1]:
        rows.pop()
    tail = rows[-15:]
    if not any(PROMPT_MARK.match(l) for l in tail):
        return False
    plain = [re.sub(r"^\u276f\s*", "", l) for l in tail]
    if not any(PROMPT_MENU.match(l) for l in plain):
        return False
    return any("Do you want to" in l or PROMPT_NO.match(l) for l in plain)


def prompt_flag(lines, since, now):
    """"blocked on prompt for N min" when the pane shows a permission prompt, "" when it does not. since: the time
    the prompt was first seen (YYYY-MM-DD HH:MM, "" = now)."""
    if not permission_prompt(lines):
        return ""
    a, b = parse_time(since) or parse_time(now), parse_time(now)
    n = max(0, int((b - a).total_seconds() // 60)) if a and b else 0
    return "blocked on prompt for %d min" % n


def fmt_num(x):
    return str(int(x)) if float(x) == int(x) else str(x)


def quiet_limit():
    """watch_quiet_min (a setting, default 15; the board's "not confirmed" uses it too)."""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import agent_conf
        v = agent_conf.get("watch_quiet_min")
        return v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 240 else 15
    except Exception:
        return 15


def shells_running(screen):
    """B6, B7: something still runs in the background: `shell still running`, `<n> shells still running`,
    `Waiting for <n> background agent(s) to finish`, or an agents-panel row of a running subagent
    (`  ◯ <type>  <task>  2m 45s · ...`). The bare `⏺ main` row shows on idle panes too: not busy."""
    return ("shell still running" in screen
            or re.search(r"\b\d+ shells? still running", screen) is not None
            or re.search(r"(?m)\b[1-9]\d* (?:shells?|monitors?)\b", "\n".join(screen.split("\n")[-6:])) is not None
            or re.search(r"Waiting for \d+ background agents? to finish", screen) is not None
            or re.search(r"(?m)^ +[\u25ef\u25d0\u25d1\u25d2\u25d3\u2800-\u28ff] +\S.*\b\d+s\b", screen) is not None)


def is_idle_prompt(lines):
    """The idle prompt: no line with `esc to interrupt`, a line starting with a prompt (box chars ignored)."""
    if any("esc to interrupt" in l for l in lines):
        return False
    return any(l.lstrip(BOX_CHARS).startswith("\u276f") for l in lines)


def resolve_tm_cached(ctx, t, env):
    """The TM pane of a task: a LAUNCH record first, else the listed one (kept until it is gone). R3b: a pane
    reported LOST counts as gone; it is the answer only when nothing else is found."""
    ctx = ctx.for_repo(t.repo)
    if terminal_mode():     # a LOST window stays the newest: an older one is never reported after it
        return resolve_tm(ctx, t, env) or ""
    skip = t.gone | t.lost
    recs = [r for r in launch_records(ctx, t.name)
            if r["kind"] == "tm-pane" and r["env"] == (env or "") and r["pane"] and r["pane"] not in skip
            and record_live(r)]
    if recs:
        return recs[-1]["pane"]
    if t.listed_pane and t.listed_pane not in skip:
        return t.listed_pane
    t.listed_pane = resolve_tm(ctx, t, env, skip) or ""
    if t.listed_pane:
        return t.listed_pane
    if t.lost:
        return resolve_tm(ctx, t, env, t.gone) or ""
    return ""


def resolve_shell_cached(ctx, t, env, tm_handle):
    ctx = ctx.for_repo(t.repo)
    recs = [r for r in launch_records(ctx, t.name)
            if r["kind"] == "shell-pane" and r["env"] == env and r["pane"] and r["pane"] not in t.gone]
    if recs:
        return recs[-1]["pane"]
    if t.listed_shell and t.listed_shell not in t.gone:
        return t.listed_shell
    t.listed_shell = resolve_shell(ctx, t, env, tm_handle, t.gone) or ""
    return t.listed_shell


# ---------------------------------------------------------------- tell (rows D1-D8)

TELL_CHUNK = 300
TELL_HASH = re.compile(r"^TSIG ([0-9a-f]{64}) TEND$")
SIGNATURE = re.compile(r"^(\[[^\[\]\n]*\]) ")


def tell_signature(msg):
    """D1: (signature, text after it) or None. The signature is a bracket group of two words or more."""
    m = SIGNATURE.match(msg)
    if not m or len(m.group(1)[1:-1].split()) < 2 or not msg[m.end():].strip():
        return None
    return m.group(1), msg[m.end():]


def tell_block(sha, sig, when, body):
    lines = ["  " + l if l else "" for l in body.split("\n")]
    return "TELL %s %s | %s\n%s\nEND TELL %s\n\n" % (sha, sig, when, "\n".join(lines), sha)


def pane_gone(env, pane):
    """R15: the pane read says gone, or its status is not running."""
    r = term_read(env, pane)
    if not r.ok:
        return r.code in GONE_CODES
    status = (terminal_of(r) or {}).get("status")
    return status is not None and status != "running"


def tell_find_tm(ctx, target, env, skip=()):
    """T1: the TM pane handle or None. (1) a LAUNCH tm-pane record whose pane is still there, whatever its pid
    says; (2) resolve_tm (live-pid record, title, the one Claude pane); (3) the worktree's terminals (orphaned but
    connected ones count): a handle of a LAUNCH record, else the only terminal that is not a shell pane."""
    ctx = ctx.for_repo(target.repo)
    recs = [r for r in launch_records(ctx, target.name)
            if r["kind"] == "tm-pane" and r["env"] == (env or "") and r["pane"] and r["pane"] not in skip]
    for r in reversed(recs):
        if not pane_gone(env, r["pane"]):
            return r["pane"]
    if terminal_mode():     # no other source: resolve_tm would answer with a window just seen ended or gone
        return None
    pane = resolve_tm(ctx, target, env, skip=skip)
    if pane:
        return pane
    shells = {r["pane"] for r in launch_records(ctx, target.name) if r["kind"] == "shell-pane"}
    terms = [t for t in list_terminals(env, target.path) if t["handle"] not in skip and t["handle"] not in shells
             and "shell" not in str(t.get("title") or "").lower()]
    known = {r["pane"] for r in recs}
    for t in terms:
        if t["handle"] in known:
            return t["handle"]
    terms = [t for t in terms if looks_like_claude(env, t["handle"])]
    return terms[0]["handle"] if len(terms) == 1 else None


def looks_like_claude(env, handle):
    """T1: the pane is running and its screen shows the Claude Code input box (two lines of \u2500)."""
    r = term_read(env, handle)
    term = terminal_of(r) if r.ok else None
    if not term or term.get("status") not in (None, "running"):
        return False
    return sum(1 for l in tail_of(term) if "\u2500\u2500\u2500" in l) >= 2


def tell_locate(ctx, target):
    """T1: locate(), else the machine of a LAUNCH tm-pane record whose pane is there (its pid may be dead)."""
    ctx = ctx.for_repo(target.repo)
    env, why = locate(ctx, target)
    if env is not None or os.path.isdir(target.path):
        return env, why
    for r in reversed(launch_records(ctx, target.name)):
        if r["kind"] == "tm-pane" and r["env"] and r["pane"] and not pane_gone(r["env"], r["pane"]):
            return r["env"], None
    return env, why


def tell_where(ctx, task):
    """The Target of the task's todo `on <machine> <path>` field (set by `todo where`), else None. It is the task's
    current worktree: it wins over an older worktree line, status entry or LAUNCH record."""
    for rctx in [ctx] + [ctx.for_repo(p) for _n, p in child_repos(ctx)]:
        for line in read_lines(rctx.file("agent_todo.txt")):
            parts = line.split(" | ")
            if parts[0].strip() != task:
                continue
            for f in parts[3:]:
                if f.startswith("on "):
                    machine, _, path = f[3:].strip().partition(" ")
                    if machine.strip() and path.strip():
                        return Target(task, path.strip(), machine.strip(), rctx.main)
            return None
    return None


def tell_resolve(ctx, task):
    """D2: (path, env, pane, shell, "") or (None, ..., why). The status file first, else A3-A5 (T1: by handle)."""
    try:
        with open(ctx.status_path, "rb") as fh:
            data = json.loads(fh.read().decode("utf-8", "replace"))
    except (OSError, ValueError):
        data = {}
    entry = ((data.get("tasks") if isinstance(data, dict) else None) or {}).get(task)
    where = tell_where(ctx, task)
    if terminal_mode():
        entry = None            # the watch may not have seen a new window yet: the LAUNCH records are newer
    if where and isinstance(entry, dict) and (str(entry.get("path") or ""), str(entry.get("env") or "")) != (where.path, where.machine):
        entry = None                                    # an older place: `todo where` names the current worktree
    if isinstance(entry, dict) and entry.get("pane") and entry.get("path"):
        path, env, pane = str(entry["path"]), str(entry.get("env") or ""), str(entry["pane"])
        target = Target(task, path, env, next((t.repo for t in read_targets(ctx) if t.name == task), ctx.main))
        shell = str(entry.get("shell") or "")
        if pane_gone(env, pane):                        # R15: a gone or exited pane: A3-A5 once more
            target = next((t for t in read_targets(ctx) if t.name == task), target)
            env2, why = tell_locate(ctx, target)
            if env2 is None:
                return None, "", "", "", why
            if env2 != env:
                env, shell = env2, ""
            pane = tell_find_tm(ctx, target, env, skip=(pane,))
            if not pane:
                return None, "", "", "", "no task manager pane"
            path = target.path
    else:
        target = where or next((t for t in read_targets(ctx) if t.name == task), None)
        if target is None:
            return None, "", "", "", "no worktree line or open todo `on` line for it"
        path = target.path
        env, why = tell_locate(ctx, target)
        if env is None:
            return None, "", "", "", why
        pane, shell = tell_find_tm(ctx, target, env), ""
        if not pane:
            return None, "", "", "", "no task manager pane"
    if env and shell and pane_gone(env, shell):         # R15b: the same for the shell pane
        shell = resolve_shell(ctx, target, env, pane, skip=(shell,)) or ""
        if not shell:
            return None, "", "", "", no_shell_why(env, target)
    if env and not shell:
        shell = resolve_shell(ctx, target, env, pane) or ""
        if not shell:
            return None, "", "", "", no_shell_why(env, target)
    return path, env, pane, shell, ""


def tm_record_line(task, when=None):
    """The tm-pane LAUNCH record of the task, the line agent-roots.sh tm_record_write writes: a pane reopened with no
    AGENT_ROLE reads it in its own worktree (resume-keeps-name)."""
    return ("LAUNCH tm_%s: tm-pane | task %s | %s Task Manager | since %s | pid %d | by tell\n"
            % (task, task, task, (when or now_text())[:16], os.getpid()))


def tm_record_present(text, task):
    return ("LAUNCH " in text) and any(l.startswith("LAUNCH ") and (": tm-pane | task %s | " % task) in l
                                       for l in text.split("\n"))


def tell_write_local(path, block, record=None):
    """D5, D6: one append under the state lock, then the end of the file read back. True when it matches."""
    import agent_state
    data = block.encode("utf-8")
    f = os.path.join(path, "agent_state.txt")
    with agent_state.Lock(path):
        try:
            with open(f, "rb") as fh:
                old = fh.read()
        except OSError:
            old = b""
        prefix = b"\n" if old and not old.endswith(b"\n") else b""
        if record and not tm_record_present(old.decode("utf-8", "replace"), record[0]):
            prefix += record[1].encode("utf-8")
        with open(f, "ab") as fh:
            fh.write(prefix + data)
        try:
            with open(f, "rb") as fh:
                return fh.read()[-len(data):] == data
        except OSError:
            return False


def shell_send(env, shell, cmd):
    """Type cmd and Enter into a pane: a shell pane, or (tell) the task manager's own."""
    if is_window(shell):
        rc, _, err = resume_lib().terminal_runtime("type", shell, cmd)
        return Reply(not rc, err="terminal: %s" % err if rc else "")
    return orca(["terminal", "send"] + env_args(env) + ["--terminal", shell, "--text", cmd, "--enter", "--json"])


def tell_write_remote(env, shell, path, block, sha, gitdir=None, record=None):
    """D5, D6: base64 chunks into a temp file, one command decodes and appends, one command prints the
    sha256 of the block's length at the end of the file. All under the shell pane's lock (R16). (ok, why)."""
    with ShellLock(gitdir or ".", shell):
        return tell_write_remote_locked(env, shell, path, block, sha, record)


def tell_readback_reads():
    """Rule 3: how many reads (0.5 s apart) wait for the block's hash line: AGENT_TELL_READBACK_S seconds / 0.5, at least 1.
    Default 10 s = 20 reads; a bad value (not a finite number) = the default. Real use never sets it; tests shorten it."""
    # AGENT_TELL_READBACK_S: seconds of this wait (default 10); real use never sets it
    secs = 10.0
    try:
        v = float(os.environ.get("AGENT_TELL_READBACK_S") or 10)
        if v == v and v not in (float("inf"), float("-inf")):
            secs = v
    except ValueError:
        pass
    return max(1, int(secs / 0.5))


def tell_write_remote_locked(env, shell, path, block, sha, record=None):
    """The write itself (see tell_write_remote). The wait for the hash line is AGENT_TELL_READBACK_S seconds
    (default 10 = 20 reads 0.5 s apart; tell_readback_reads); the other waits stay."""
    import base64
    import hashlib
    data = block.encode("utf-8")
    b64 = base64.b64encode(data).decode("ascii")
    tmp = "/tmp/.agent_tell_%s.b64" % sha
    f = shlex.quote(path + "/agent_state.txt")
    for i in range(0, len(b64), TELL_CHUNK):
        r = shell_send(env, shell, "printf %%s %s %s %s" % (b64[i:i + TELL_CHUNK], ">" if i == 0 else ">>", tmp))
        if not r.ok:
            return False, "shell pane: " + r.err
    if record:    # once: the tm-pane record of the task, in the worktree's own file on that machine (its own short send)
        r = shell_send(env, shell, 'F=%s; if [ -d "$(dirname "$F")" ]; then grep -qF %s "$F" 2>/dev/null || '
                       '{ [ ! -s "$F" ] || [ -z "$(tail -c 1 "$F")" ] || echo >> "$F"; printf \'%%s\\n\' %s >> "$F"; }; fi'
                       % (f, shlex.quote("LAUNCH tm_%s: tm-pane" % record[0]), shlex.quote(record[1].rstrip("\n"))))
        if not r.ok:
            return False, "shell pane: " + r.err
    cmd = ('F=%s; if [ -d "$(dirname "$F")" ]; then [ ! -s "$F" ] || [ -z "$(tail -c 1 "$F")" ] || echo >> "$F"; '
           '{ base64 -d < %s 2>/dev/null || base64 -D < %s; } >> "$F"; fi; rm -f %s' % (f, tmp, tmp, tmp))
    r = shell_send(env, shell, cmd)
    if not r.ok:
        return False, "shell pane: " + r.err
    rd = term_read(env, shell)
    cursor = str((terminal_of(rd) or {}).get("latestCursor") or "") if rd.ok else ""
    if not cursor:
        return False, "no latestCursor in the shell pane read"
    r = shell_send(env, shell, 'echo TSIG $(tail -c %d %s | (sha256sum 2>/dev/null || shasum -a 256) | cut -c1-64) TEND'
                   % (len(data), f))
    if not r.ok:
        return False, "shell pane: " + r.err
    want = hashlib.sha256(data).hexdigest()
    seen_other = False
    for _ in range(tell_readback_reads()):
        a = term_read(env, shell, cursor)
        if not a.ok:
            return False, a.err
        for line in tail_of(terminal_of(a) or {}):
            m = TELL_HASH.match(line.replace("\r", "").strip())
            if m:
                if m.group(1) == want:
                    return True, ""
                seen_other = True
        time.sleep(0.5)
    return False, "hash differs" if seen_other else "no answer from the shell pane"


def input_box_range(lines):
    """(first, end) line indexes of the input box: the LAST prompt line (box chars ignored) that has a rule line
    right above it, up to the next rule line (a wrapped text has more lines); None when the screen has no box."""
    def rule(l):
        return l.strip().startswith("\u2500")
    for i in range(len(lines) - 1, 0, -1):
        if lines[i].lstrip(BOX_CHARS).startswith("\u276f") and rule(lines[i - 1]):
            j = i + 1
            while j < len(lines) and not rule(lines[j]):
                j += 1
            return i, j
    return None


def pointer_state(lines, sha):
    """`seen` (the pointer is on the screen outside the input box, or the screen has no box), `boxed` (it is only
    in the input box: typed, not sent) or `none`."""
    key = "TELL " + sha
    box = input_box_range(lines)
    outside = [l for k, l in enumerate(lines) if not box or not box[0] <= k < box[1]]
    if any(key in l for l in outside):
        return "seen"
    if box and any(key in l for l in lines[box[0]:box[1]]):
        return "boxed"
    return "none"


def pointer_read(env, pane, sha, cursor=None):
    r = term_read(env, pane, cursor or None)
    return pointer_state(tail_of(terminal_of(r) or {}), sha) if r.ok else "none"


def pointer_seen(env, pane, sha, cursor=None):
    return pointer_read(env, pane, sha, cursor) == "seen"




def tell_acked(ctx, env, shell, path, sha):
    """T2: True when a line `ACK <sha>` (that exact sha) follows the LAST `END TELL <sha>` in the task's
    agent_state.txt (local read; remote through its shell pane under the lock). Never a plain STAGE line."""
    if not env:
        text = read_text(os.path.join(path, "agent_state.txt")) or ""
        acked, seen = False, False
        for line in text.split("\n"):
            if line.strip() == "END TELL %s" % sha:
                acked, seen = False, True           # a newer block of the same message: older ACKs do not count
            elif seen and re.match(r"^ACK %s( |$)" % sha, line):
                acked = True
        return acked
    if not shell:
        return False
    f = shlex.quote(path + "/agent_state.txt")
    cmd = ("awk '/^END TELL %s$/{f=1;n=0;next} f&&/^ACK %s( |$)/{n++} END{print \"TACK \" n+0 \" TEND\"}' %s"
           % (sha, sha, f))
    with ShellLock(ctx.gitdir or ".", shell):
        rd = term_read(env, shell)
        cursor = str((terminal_of(rd) or {}).get("latestCursor") or "") if rd.ok else ""
        if not cursor or not shell_send(env, shell, cmd).ok:
            return False
        for _ in range(10):
            a = term_read(env, shell, cursor)
            if not a.ok:
                return False
            for line in tail_of(terminal_of(a) or {}):
                m = re.match(r"^TACK (\d+) TEND$", line.replace("\r", "").strip())
                if m:
                    return int(m.group(1)) > 0
            time.sleep(0.5)
    return False


def idle_screen_note(tail):
    """` | screen: <last 3 non-empty tail lines, each cut to 60 chars, joined with " / ">` (or "")."""
    rows = [l.strip()[:60] for l in tail if l.strip()][-3:]
    return " | screen: " + " / ".join(rows) if rows else ""


def tell_idle(env, pane, limit_s):
    """T2: wait up to limit_s for an idle pane: tui-idle answered AND the input prompt shows (no `esc to interrupt`).
    (True, "") or (False, why of the last try): `tui-idle not reached (<error>)`, `no prompt line` or
    `esc to interrupt shown`, then the screen note. A timeout is False; the caller never sends then."""
    if is_window(pane):
        return window_idle(pane, limit_s)
    deadline = time.time() + limit_s
    why = "tui-idle not reached"
    while True:
        ms = max(1000, min(30000, int((deadline - time.time()) * 1000)))
        w = orca(["terminal", "wait"] + env_args(env) + ["--terminal", pane, "--for", "tui-idle", "--timeout-ms",
                                                         str(ms), "--json"], timeout=ms / 1000.0 + 30)
        if w.ok:
            r = term_read(env, pane)
            if r.ok:
                tail = tail_of(terminal_of(r) or {})
                if is_idle_prompt(tail):
                    return True, ""
                busy = any("esc to interrupt" in l for l in tail)
                why = ("esc to interrupt shown" if busy else "no prompt line") + idle_screen_note(tail)
            else:
                why = "read failed (%s)" % (r.err or "no reason")
        else:
            why = "tui-idle not reached (%s)" % (w.err or w.code or "timeout")
        if time.time() >= deadline:
            return False, why
        time.sleep(0.3)


def env_seconds(name, default):
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return float(default)


def tell_deliver(ctx, env, pane, shell, path, sha, sig, echo_s):
    """T2: (ok, why). Two attempts: idle pane -> one send -> pointer on the screen or an ACK/STAGE line after the
    block. Before a send: the pointer already on the screen or an ACK/STAGE line = OK without a send."""
    idle_s = env_seconds("AGENT_TELL_IDLE_S", 60)
    ack_s = env_seconds("AGENT_TELL_ACK_S", 20)
    r = term_read(env, pane)
    cursor = str((terminal_of(r) or {}).get("latestCursor") or "") if r.ok else ""
    text = "%s TELL %s: read the TELL %s block at the end of agent_state.txt and act on it" % (sig, sha, sha)
    sent = 0
    idle_end = time.time() + idle_s                  # one total across both attempts
    waited = 0.0
    why = ""
    lost = ""                                        # a window whose session is no longer there
    for attempt in range(2):
        if cursor and pointer_seen(env, pane, sha):
            return True, ""
        if attempt and tell_acked(ctx, env, shell, path, sha):      # the first time the block is brand new
            return True, ""
        left = idle_end - time.time()
        if left <= 0:
            continue
        t0 = time.time()
        got, why = tell_idle(env, pane, left)
        waited += time.time() - t0
        if not got:
            continue
        if is_window(pane):     # asked again right before the type: the box of an ended session is a shell's input
            state = window_state(pane)
            if state == "unknown":
                why = "Terminal did not answer"
                continue
            if state != "live":
                lost = state
                break
        if not shell_send(env, pane, text).ok:
            continue
        sent += 1
        deadline = time.time() + echo_s
        resubmitted = False
        while True:
            if (cursor and pointer_seen(env, pane, sha, cursor)) or pointer_seen(env, pane, sha):
                return True, ""
            if time.time() >= deadline:
                if not resubmitted and pointer_read(env, pane, sha) == "boxed":
                    # typed but not sent (a long text stays in the input box): one more Return, then wait again
                    resubmitted = True
                    shell_send(env, pane, "")
                    deadline = time.time() + echo_s
                    continue
                break
            time.sleep(0.3)
        if tell_acked(ctx, env, shell, path, sha):
            return True, ""
    deadline = time.time() + ack_s
    while sent and time.time() < deadline:         # a screen miss is no false FAIL: wait for the receiver's line
        if tell_acked(ctx, env, shell, path, sha) or pointer_seen(env, pane, sha):
            return True, ""
        time.sleep(0.5)
    if not sent and lost:
        return False, "no pane (the session is %s) (block is in the file)" % lost
    if not sent:
        return False, "pane not idle after %ds%s (block is in the file)" % (
            int(round(waited)), " - " + why if why else "")
    if pointer_read(env, pane, sha) == "boxed":
        return False, "pointer unsent in the input box (block is in the file)"
    return False, "pointer not seen (block is in the file)"


def tell_main(argv):
    """tell <main repo> <now> <task> <msg>. Env (tests only): AGENT_TELL_ECHO_S = the wait for the pointer line in the
    pane, default 10 s; AGENT_TELL_IDLE_S = the wait for an idle pane, default 60 s; AGENT_TELL_ACK_S = the wait for
    the receiver's ACK/STAGE line after the last send, default 20 s; AGENT_TELL_READBACK_S = the wait for the block's
    hash line of a remote write, default 10 s (20 reads 0.5 s apart; a value of N seconds = N / 0.5 reads, at least 1;
    a bad value = the default). tell always prints TELL OK or TELL FAIL on stdout (T1)."""
    if len(argv) != 4:
        sys.stderr.write("usage: agent_watch.py tell <main repo> <now> <task> <msg>\n")
        return 2
    root, when, task, msg = argv
    parts = tell_signature(msg)
    if parts is None:
        sys.stderr.write("tell: the message must start with [<model> <effort>]\n")
        return 1
    import hashlib
    sha = hashlib.sha256(msg.encode("utf-8", "surrogateescape")).hexdigest()[:8]
    try:
        return tell_run(root, when, task, parts, sha)
    except Exception as e:                                  # never a silent exit
        out("TELL FAIL %s %s: %s: %s" % (task, sha, type(e).__name__, str(e).replace("\n", " ")[:200]))
        return 1


def tell_run(root, when, task, parts, sha):
    sig, body = parts
    ctx = Ctx(root)
    path, env, pane, shell, why = tell_resolve(ctx, task)
    if path is None:
        sys.stderr.write("tell: no pane for %s: %s\n" % (task, why))
        out("TELL FAIL %s %s: no pane (%s)" % (task, sha, why.split("; open one")[0]))
        return 1
    block = tell_block(sha, sig, (when or now_text())[:16], body)
    record = (task, tm_record_line(task, when))
    for _ in range(2):
        if env:
            ok, _why = tell_write_remote(env, shell, path, block, sha, ctx.gitdir, record)
        else:
            ok = tell_write_local(path, block, record)
        if ok:
            break
    else:
        out("TELL FAIL %s %s: file check" % (task, sha))
        return 1
    ok, why = tell_deliver(ctx, env, pane, shell, path, sha, sig, env_seconds("AGENT_TELL_ECHO_S", 10))
    if ok:
        out("TELL OK %s %s" % (task, sha))
        return 0
    if why.startswith("pointer not seen"):          # the line the main manager and the quiz rely on
        out("TELL FAIL %s %s: pointer not seen (block is in the file)" % (task, sha))
    else:
        out("TELL FAIL %s %s: %s" % (task, sha, why))
    return 1


def usage(msg=""):
    sys.stderr.write("usage: agent_watch.py --all [--interval-min 5] [--max <n>]\n")
    if msg:
        sys.stderr.write("agent_watch.py: %s\n" % msg)
    return 2


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    if argv and argv[0] == "tell":
        return tell_main(argv[1:])
    mode_all, minutes, max_sweeps, follow = False, 5.0, DEFAULT_MAX, False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--all":
            mode_all = True
            i += 1
        elif a == "--follow":
            follow = True
            i += 1
        elif a in ("--interval-min", "--max") and i + 1 < len(argv):
            try:
                if a == "--max":
                    max_sweeps = int(argv[i + 1])
                else:
                    minutes = float(argv[i + 1])
                    if not minutes > 0 or minutes == float("inf"):
                        raise ValueError
            except ValueError:
                return usage("%s must be a number%s" % (a, " above 0" if a == "--interval-min" else ""))
            i += 2
        else:
            return usage("unknown argument: %s" % a)
    if not mode_all:
        return usage("missing --all")
    iv = minutes * 60
    env_iv = os.environ.get("AGENT_WATCH_INTERVAL_S")
    if env_iv not in (None, ""):
        try:
            iv = float(env_iv)
            minutes = iv / 60
        except ValueError:
            pass
    ctx = Ctx()
    return Engine(ctx, iv, round(minutes, 3), max_sweeps, follow).run()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
