#!/usr/bin/env python3
"""agent_board.py - the table behind `agent-file.sh board` (/auto-pipeline:todo). Python 3.9, standard library only.

    agent_board.py --root <main repo> --state-dir <git toplevel of the cwd> --cwd <cwd>
                   --now "YYYY-MM-DD HH:MM" --lang <zh|en> --host <machine> [--self] [--watch <sec>]

Read only: it writes nothing. One file; the only siblings it imports are agent_watchfile.py (the watch status file, read only) and agent_conf.py (settings),
with bytecode writing off, so no __pycache__ is written.
Prints one GitHub markdown table (or one line "无" / "none"), then note lines.

Rows (whole repo): every line of agent_todo.txt; every human-direct line of agent_worktree.txt ("<repo> Helper");
the state lines (OWNER TODO, PARKED, WORKER) of the main repo's agent_state.txt and of every agent_worktree.txt
folder that is on this machine (a folder that is not here: a note line after the table).
Progress column: the "stage <stage>[ <i>/<m>] since <date>" field of a todo line (--self: else the "STAGE <name>:"
line of its own agent_state.txt) gives a bar by the fixed stage weights (agent_conf.CONSTANTS); the "beat <m>m <text>" field (todo beat, written by the watch from a
heartbeat) follows the bar. The parse, progress and done-by functions are plain module functions (a status
line can call them). --watch <sec>: redraw every <sec> seconds until Ctrl-C.
    agent_board.py --statusline    (stdin: Claude Code's session JSON) one line per todo task that runs with a stage
                                   (name, bar, stage, done by) or waits on the owner or on others; queue, hold and
                                   not started rows fold into "+N tasks"; at most 5 lines in all, or nothing;
                                   always exit 0 (bin/agent-statusline.sh runs it). Width known (terminal_width): a warning
                                   line if any, then every open task as a cell, top down, in up to 3 columns; when
                                   there are more tasks than room, the last cell says "+X tasks" ("+1 task")
                                   (statusline-wide)
Rows (--self): the session's own task (its todo line, else its "TODO LINE:" in its own agent_state.txt, else the
human-direct line of its folder, else one bare row) plus the state lines of its own agent_state.txt only.
"""

import argparse
import datetime
import json
import math
import os
import re
import signal
import subprocess
import sys
import time
import unicodedata
from fractions import Fraction

WATCH_WARN = {"zh": " · 未确认 %dm", "en": " · not confirmed %dm"}
WATCH_WARN_NO_N = {"zh": " · 未确认", "en": " · not confirmed"}
PROMPT_WARN = {"zh": " · 卡在权限提示 %d 分钟", "en": " · blocked on prompt %d min"}
ORPHAN_NOTE = {"zh": "看板可能不准：%s 有活动窗格但没有任务行", "en": "board may be wrong: %s has a live pane but no task line"}
WATCH_QUIET_DEFAULT = 15
# resume-reliable: a session that did not go on after a clear or a compaction, an auto clear that failed or was skipped
RESUME_MARK = {
    "zh": {"clear": " · 🔴 清屏后没恢复", "compact": " · 🔴 压缩后没恢复", "min": " %d 分钟",
           "failed": " · 🔴 自动清屏失败", "skipped": " · 自动清屏已跳过", "main": "主管理者"},
    "en": {"clear": " · 🔴 not resumed after clear", "compact": " · 🔴 not resumed after compact", "min": " %d min",
           "failed": " · 🔴 auto clear failed", "skipped": " · auto clear skipped", "main": "main manager"},
}
RESUME_TAIL = 200       # the lines of a state file looked at for the mark
RESUME_STATES = (("resume", re.compile(r"^QUESTION: RESUME FAILED after (clear|compact)\b")),
                 ("failed", re.compile(r"^AUTO CLEAR failed at step ")),
                 ("skipped", re.compile(r"^AUTO CLEAR skipped:")))
RESUME_END = ("AUTO CLEAR done", "RESUME OK")
RESUME_GUARD = ("AUTO CLEAR", "RESUME", "CONTEXT", "QUESTION: RESUME")     # never count as movement
LINE_DATE = re.compile(r"\| (\d{4}-\d{2}-\d{2} \d{2}:\d{2})\s*$")


def resume_state(lines):
    """(state, "clear" | "compact" | "", date text) of resume_open, else None."""
    found = resume_open(lines)
    return found[:3] if found else None


def resume_open(lines):
    """(state, "clear" | "compact" | "", date text, the line) of the newest of these lines the session has not moved
    past, else None. state: resume | failed | skipped. The watch (agent_watch.py) carries the line in its status file."""
    found = None
    for line in lines:
        line = line.strip()
        if not line:
            continue
        for state, pattern in RESUME_STATES:
            m = pattern.match(line)
            if m:
                date = LINE_DATE.search(line)
                found = (state, m.group(1) if state == "resume" else "", date.group(1) if date else "", line)
                break
        else:
            if line.startswith(RESUME_END) or not line.startswith(RESUME_GUARD):
                found = None
    return found


def load_watchfile():
    """The sibling module agent_watchfile (read only), None when it cannot be loaded. No bytecode is written."""
    here = os.path.dirname(os.path.abspath(__file__))
    old = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        if here not in sys.path:
            sys.path.insert(0, here)
        import agent_watchfile
        return agent_watchfile
    except Exception:
        return None
    finally:
        sys.dont_write_bytecode = old

def load_conf():
    """The sibling module agent_conf (the settings reader), None when it cannot be loaded. No bytecode is written."""
    here = os.path.dirname(os.path.abspath(__file__))
    old = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        if here not in sys.path:
            sys.path.insert(0, here)
        import agent_conf
        return agent_conf
    except Exception:
        return None
    finally:
        sys.dont_write_bytecode = old


def load_forecast():
    """The sibling module agent_forecast (the Monte Carlo end time), None when it cannot be loaded."""
    here = os.path.dirname(os.path.abspath(__file__))
    old = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        if here not in sys.path:
            sys.path.insert(0, here)
        import agent_forecast
        return agent_forecast
    except Exception:
        return None
    finally:
        sys.dont_write_bytecode = old


def load_child():
    """The sibling module agent_child (the parent-child facts), None when it cannot be loaded."""
    here = os.path.dirname(os.path.abspath(__file__))
    old = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        if here not in sys.path:
            sys.path.insert(0, here)
        import agent_child
        return agent_child
    except Exception:
        return None
    finally:
        sys.dont_write_bytecode = old


def conf_get(key, default):
    """One setting or constant from agent_conf; DEFAULT when agent_conf cannot be loaded or read."""
    try:
        mod = load_conf()
        return mod.get(key) if mod else default
    except Exception:
        return default


DATE = r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}"
FMT = "%Y-%m-%d %H:%M"
HELPER_ROLE = "task manager, human-direct"

HEAD = {
    "zh": ["任务", "内容", "状态", "进度", "位置", "检查", "估时", "已工作", "已等待", "预计完成"],
    "en": ["Task", "What", "Status", "Progress", "Where", "Checks", "Est", "Work", "Wait", "Done by"],
}
# the default board (board-simple): task, what, status with its progress, one Done by (the p50 time); --full has HEAD
HEAD_SHORT = {
    "zh": ["任务", "内容", "状态", "预计完成"],
    "en": ["Task", "What", "Status", "Done by"],
}
STATUS = {
    "zh": {"running": "进行中", "owner": "你的待办", "parked": "搁置的问题", "waiting": "等待", "hold": "暂缓",
           "queue": "排队", "notstarted": "未开始", "after": "在 %s 之后", "waited": "已等 %s", "you": "你",
           "fold": "+%d 个任务", "fold_one": "+%d 个任务", "idle": "闲置 %s", "design": "设计中",
           "s_you": "等你决定", "s_who": "等 %s", "s_queue": "排队 · %s"},
    "en": {"running": "running", "owner": "your to-do", "parked": "parked question", "waiting": "waiting",
           "hold": "hold", "queue": "queue", "notstarted": "not started", "after": "after %s",
           "waited": "waited %s", "you": "you", "fold": "+%d tasks", "fold_one": "+%d task", "idle": "idle %s", "design": "design",
           "s_you": "waiting on you", "s_who": "waiting on %s", "s_queue": "queued · %s"},
}
DEFAULT_WHAT = {
    "zh": {"mock": "确认样稿或规则表", "question": "回答问题", "review": "合并前签字"},
    "en": {"mock": "check mock or rules table", "question": "answer a question", "review": "sign off before merge"},
}
# sort groups: waiting on the owner, running, waiting on others, queue and not started, hold, OWNER TODO, parked
G_OWNER_WAIT, G_RUNNING, G_OTHER_WAIT, G_QUEUE, G_HOLD, G_OWNER_TODO, G_PARKED = 0, 1, 2, 3, 4, 5, 6
OWNER_KINDS = ("mock", "question", "review")
KNOWN_KINDS = OWNER_KINDS + ("hold", "queue")
OWNER_WHO = ("you", "owner", "你")
WHAT_MAX = 60
WAIT_WHAT_COLS = 40
LINE_WHAT_COLS = 24
STAGES = ["brief", "register", "mock", "tests", "workers", "verify", "push", "report", "e2e", "merge"]
BAR_CELLS = 10
CLEAR = "\033[H\033[2J"
FOOTER = {"zh": "每 %d 秒刷新 · Ctrl-C 停止", "en": "refresh every %ds · Ctrl-C stops"}
QUOTES = "\"'`“”‘’«»「」『』"


# ---------------------------------------------------------------- small helpers


def checks_cell(t):
    """The Checks cell of a todo line: its checks field, else an old "level <x>" line, else "-"."""
    if t["checks"]:
        return t["checks"]
    return "level " + t["level"] if t["level"] else "-"


def parse_time(text):
    try:
        return datetime.datetime.strptime(text.strip(), FMT)
    except (ValueError, AttributeError):
        return None


def minutes(a, b):
    """Whole minutes from a to b (b - a), never below 0; None when either is unknown."""
    if a is None or b is None:
        return None
    return max(0, int((b - a).total_seconds() // 60))


def fmt_min(n):
    if n is None:
        return "-"
    if n >= 1440:
        d, h = divmod(n // 60, 24)
        return "%dd %dh" % (d, h) if h else "%dd" % d
    if n >= 60:
        h, m = divmod(n, 60)
        return "%dh %dm" % (h, m) if m else "%dh" % h
    return "%dm" % n


def fmt_waited(lang, n):
    """The short waited time: zh 5分钟 / 2小时10分 / 3天20小时, en fmt_min."""
    if lang != "zh":
        return fmt_min(n)
    if n >= 1440:
        d, h = divmod(n // 60, 24)
        return "%d天%d小时" % (d, h) if h else "%d天" % d
    if n >= 60:
        h, m = divmod(n, 60)
        return "%d小时%d分" % (h, m) if m else "%d小时" % h
    return "%d分钟" % n


def collapse(text):
    return " ".join(str(text).split())


def char_width(ch):
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def display_width(text):
    return sum(char_width(c) for c in text)


def cut_cols(text, cols):
    """text (white space collapsed) cut to cols display columns: longer keeps at most cols-1 columns, then back to the
    last space when the next character is not a space, and "…"."""
    s = collapse(text)
    if display_width(s) <= cols:
        return s
    kept, used = "", 0
    for ch in s:
        if used + char_width(ch) > cols - 1:
            break
        kept, used = kept + ch, used + char_width(ch)
    if s[len(kept)] != " ":
        i = kept.rfind(" ")
        if i > 0:
            kept = kept[:i]
    return kept.rstrip() + "…"


def cut_what(text):
    s = collapse(text)
    if len(s) <= WHAT_MAX:
        return s
    limit = WHAT_MAX - 1
    kept = s[:limit]
    if s[limit] != " ":
        i = kept.rfind(" ")
        if i > 0:
            kept = kept[:i]
    return kept.rstrip() + "…"


def cell(text):
    return collapse(text).replace("|", "\\|") or "-"


def short_path(path, home):
    if home and home != "/" and (path == home or path.startswith(home.rstrip("/") + "/")):
        return "~" + path[len(home.rstrip("/")):]
    return path


def read_lines(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read().splitlines()
    except OSError:
        return []


# ---------------------------------------------------------------- stages, progress, done by (plain functions)


def read_weights(root=None):
    """{stage: whole number 0-100} from the fixed stage_* constants; a missing or bad one: weight 0."""
    weights = {}
    for stage in STAGES:
        v = conf_get("stage_" + stage, 0)
        weights[stage] = v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 100 else 0
    return weights


def read_eta_min_pct(root=None):
    """progress_eta_min_pct (whole number 0-100) from the fixed constants; bad: 0."""
    v = conf_get("progress_eta_min_pct", 0)
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 100 else 0


def parse_stage(text):
    """(stage, i, m) from "<stage>[ <i>/<m>]"; None when it is no known stage."""
    m = re.match(r"^(\w+)(?: (\d+)/(\d+))?$", text.strip())
    if not m or m.group(1) not in STAGES:
        return None
    if m.group(2) is None:
        return (m.group(1), None, None)
    if m.group(1) != "workers" or int(m.group(3)) < 1 or int(m.group(2)) > int(m.group(3)):
        return None
    return (m.group(1), int(m.group(2)), int(m.group(3)))


def stage_progress(weights, stage, est=None, since=None, now=None, waited=0, wsince=None):
    """Fraction 0..1 of the stage (stage = (name, i, m)), or None when the weights sum to 0 or no stage.

    Inside the stage it grows with time: share = est x weight / total minutes; t = minutes from since (a datetime)
    to now (an open wait, wsince, stops the clock) minus waited; the time part stops one percent point below the
    next stage's start. workers i/m: the larger of the slices and the time part."""
    if not stage:
        return None
    total = sum(weights.values())
    if total <= 0:
        return None
    name, i, m = stage
    before = sum(weights[s] for s in STAGES[:STAGES.index(name)])
    start = Fraction(before, total)
    end = start + Fraction(weights[name], total)
    p_t = start
    if est and weights[name] > 0 and since is not None and now is not None:
        stop = now
        if wsince is not None:
            stop = max(since, wsince)
        t = max(0, (minutes(since, stop) or 0) - (waited or 0))
        share = Fraction(est * weights[name], total)
        p_t = start + (end - start) * min(Fraction(1), Fraction(t) / share)
        cap = Fraction(math.ceil(end * 100) - 1, 100)
        p_t = max(start, min(p_t, cap))
    if name == "workers" and m:
        return max(start + (end - start) * Fraction(i, m), p_t)
    return p_t


def percent_of(p):
    return min(99, math.floor(p * 100))


def bar_text(p):
    """The progress cell: 10 cells of full and light blocks, a space, the percent right-aligned in 3, "%"."""
    pct = percent_of(p)
    full = pct // 10
    return "%s%s %3d%%" % ("█" * full, "░" * (BAR_CELLS - full), pct)


def clock_text(lang, now, when):
    clock = when.strftime("%H:%M")
    day = when.date()
    today = now.date()
    if day == today:
        return clock
    if day == today + datetime.timedelta(days=1):
        return ("明天 " + clock) if lang == "zh" else (clock + " tomorrow")
    stamp = when.strftime("%Y-%m-%d")
    return ("%s %s" % (stamp, clock)) if lang == "zh" else ("%s on %s" % (clock, stamp))


def done_by_ahead(est, work, p, min_pct=0):
    """Minutes from now to the done-by time of today's rule; None when there is none (no work, or over with no pace)."""
    if work is None:
        return None
    if est is not None and work < est:
        return est - work
    if p is not None and p > 0 and p * 100 >= min_pct:
        return math.ceil(Fraction(work) * (1 - p) / p)
    return None


def done_by_text(lang, now, est, work, p, min_pct=0):
    """Done by: est / work in minutes (None = unknown), p = Fraction of progress or None.

    Far enough = a stage, p > 0 and 100 p >= min_pct (progress_eta_min_pct)."""
    if work is None:
        return "-"
    ahead = done_by_ahead(est, work, p, min_pct)
    if ahead is not None:
        return clock_text(lang, now, now + datetime.timedelta(minutes=ahead))
    if est is None:
        return "-"
    return ("超出 " if lang == "zh" else "over by ") + fmt_min(work - est)


# ---------------------------------------------------------------- LAUNCH records (written by the guard hook)

AGENT_KINDS = ("deputy", "merge", "reviewer", "explore", "plan", "guide", "agent")
PANE_KINDS = ("tm-pane", "shell-pane", "pane", "helper-pane")
KIND_WORD = {
    "zh": {"worker": "工人", "deputy": "副手", "merge": "合并", "reviewer": "审查", "explore": "探查", "plan": "规划",
           "guide": "指南", "agent": "代理", "pane": "窗格"},
    "en": {"worker": "worker", "deputy": "deputy", "merge": "merge", "reviewer": "reviewer", "explore": "explore",
           "plan": "plan", "guide": "guide", "agent": "agent", "pane": "pane"},
}
LAUNCH_STALE_MIN = 2
IDLE_AFTER_MIN = 10          # a task added and not started for this long is idle (idle-task-flag)
IDLE_BACKLOG_MIN = 24 * 60   # a task not started and older than this is backlog, never idle
ORCA_TIMEOUT = 5


def parse_launch(line):
    """The record of one LAUNCH line as a dict, or None for a broken line."""
    try:
        if not line.startswith("LAUNCH "):
            return None
        key, sep, rest = line[7:].partition(": ")
        if not sep or not key.strip():
            return None
        parts = rest.split(" | ")
        if len(parts) < 6:
            return None
        kind = parts[0].strip()
        num = None
        m = re.match(r"worker (\d+)$", kind)
        if m:
            num, word = int(m.group(1)), "worker"
        elif kind == "worker":
            word = "worker"
        elif kind in AGENT_KINDS:
            word = kind
        elif kind in PANE_KINDS:
            word = "pane"
        else:
            return None
        if not parts[1].startswith("task ") or not parts[1][5:].strip():
            return None
        rec = {"key": key.strip(), "kind": kind, "word": word, "num": num, "is_pane": kind in PANE_KINDS,
               "task": parts[1][5:].strip(), "title": parts[2].strip() or "-"}
        for x in parts[3:]:
            k, _, v = x.strip().partition(" ")
            if k and k not in rec:
                rec.setdefault("f_" + k, v.strip())
        since = rec.get("f_since")
        if not since or not re.match(r"%s$" % DATE, since) or parse_time(since) is None:
            return None
        if not re.match(r"\d+$", rec.get("f_pid", "")) or not rec.get("f_by"):
            return None
        rec["since"], rec["pid"] = since, int(rec["f_pid"])
        rec["agent"], rec["pane"], rec["env"] = rec.get("f_agent"), rec.get("f_pane"), rec.get("f_env")
        return rec
    except Exception:
        return None


def pid_alive(pid):
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except (ProcessLookupError, OverflowError, ValueError, OSError):
        return False
    return True


def launch_records(folder):
    return [r for r in (parse_launch(l) for l in read_lines(os.path.join(folder, "agent_state.txt"))) if r]


def finished_tasks(root):
    """Task names in agent_completed.txt that are not open in agent_todo.txt (a task done after its agent's LAUNCH
    line was left behind). A reopened name stays visible."""
    def names(name, col):
        out = set()
        for line in read_lines(os.path.join(root, name)):
            f = line.split(" | ")
            if len(f) > col and f[col].strip():
                out.add(f[col].strip())
        return out
    return names("agent_completed.txt", 1) - names("agent_todo.txt", 0)


def launch_young(rec, now):
    age = minutes(parse_time(rec["since"]), now)
    return age is not None and age <= LAUNCH_STALE_MIN


def agent_visible(rec, now):
    """An agent-kind record: pid alive, and linked to an agent or at most 2 minutes old."""
    return pid_alive(rec["pid"]) and (bool(rec["agent"]) or launch_young(rec, now))


def terminal_handles(env):
    """The set of pane handles orca lists (for env, else the local one), None when orca cannot say."""
    cmd = ["orca", "terminal", "list", "--json"] + (["--environment", env] if env else [])
    try:
        out = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True,
                             timeout=ORCA_TIMEOUT, stdin=subprocess.DEVNULL)
        if out.returncode != 0:
            return None
        data = json.loads(out.stdout)
        res = data["result"]
        terms = res["terminals"]
        if not isinstance(terms, list) or res.get("truncated"):
            return None
        total = res.get("totalCount")
        if isinstance(total, int) and total > len(terms):
            return None
        scope = res.get("hostScope")
        if isinstance(scope, dict) and scope.get("omittedHostIds"):
            return None
        return {t.get("handle") for t in terms if isinstance(t, dict)}
    except Exception:
        return None


def pane_visible(rec, now, listed):
    """A pane-kind record: a dead pid does not hide it; no handle: 2 minutes; a handle: it must be in the orca
    list (listed(env) -> set or None; None = orca cannot answer fully: shown while the session pid lives)."""
    if not rec["pane"]:
        return launch_young(rec, now)
    handles = listed(rec["env"])
    if handles is None:
        return pid_alive(rec["pid"])
    return rec["pane"] in handles


# ---------------------------------------------------------------- the board


class Board:
    def __init__(self, args):
        self.root = os.path.normpath(args.root)
        self.state_dir = os.path.normpath(args.state_dir)
        self.cwd = args.cwd
        self.now = parse_time(args.now) or datetime.datetime.now().replace(second=0, microsecond=0)
        self.lang = "zh" if args.lang == "zh" else "en"
        self.host = args.host
        self.self_mode = args.self_mode
        self.with_children = False      # only the board table (build(children=True)) lists a child's rows
        self.full = bool(getattr(args, "full", False))
        self.extra = {}         # row seq -> {"pct", "slip", "done"}: what the default (short) board shows of a todo row
        self.home = os.path.expanduser("~")
        self.words = STATUS[self.lang]
        self.weights = read_weights(self.root)
        self.eta_min_pct = read_eta_min_pct(self.root)
        self.hist = None        # the clean history rows for the forecast, read once
        self.rows = []
        self.notes = []
        self.seq = 0
        self.plain = {}
        self.records = []       # (folder, record) of every LAUNCH line read
        self.hand_workers = {}  # label -> row of a hand WORKER line
        self.idle = {}          # task name -> idle minutes of each not started task that is idle
        self.todo_rows = {}     # task name -> its todo row (the agents under it show on it, never as rows)
        self.unconfirmed = 0    # target rows that got the "not confirmed" warning
        self.warned = {}        # task name -> minutes (None: unknown) of each "not confirmed" row
        self.blocked_since = {}  # prompt-answer-owner: task name -> when its prompt was first seen
        self.blocked = {}       # prompt-trap: task name -> minutes its pane has sat on a permission prompt
        self.unconfirmed_names = []  # and their task names
        self.states = {}        # real folder -> the lines of its agent_state.txt, read once
        self.stuck = {}         # task name -> (state, clear|compact, minutes or None) of each marked row
        self.resume_mark_of = {}  # task name -> the mark text of its row
        self.watch_setup()

    def deploy_note(self):
        """deploy-branch: one note line when the effective deploy branch differs from the prerelease branch and
        origin/<deploy> lacks commits of origin/<prerelease>: published, not deployed. Equal names: no git compare."""
        try:
            mod = load_conf()
            if mod is None:
                return
            pre, dep = mod.production_branch(self.root), mod.deploy_branch(self.root)
            if pre == dep:
                return
            def git(*a):
                return subprocess.run(["git", "-C", self.root] + list(a), stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, timeout=10).returncode
            if git("rev-parse", "--verify", "-q", "refs/remotes/origin/%s^{commit}" % pre) != 0:
                return
            if git("rev-parse", "--verify", "-q", "refs/remotes/origin/%s^{commit}" % dep) == 0 and \
                    git("merge-base", "--is-ancestor", "refs/remotes/origin/" + pre, "refs/remotes/origin/" + dep) == 0:
                return
            self.notes.append(("已发布到 %s，未部署：把 %s 合并到 %s" if self.lang == "zh" else
                               "published to %s, not deployed: merge %s into %s") % (pre, pre, dep))
        except Exception:
            return

    # -- the watch (F3-F7): the status file is only read, orca is never called

    def watch_setup(self):
        self.w_on = False        # warnings apply (a watch can run here)
        self.w_live = False
        self.w_names = set()     # names of the targets (A1)
        self.w_tasks = {}
        self.w_orphans = []
        self.w_quiet = WATCH_QUIET_DEFAULT
        self.w_target_count = 0
        wf = load_watchfile()
        if wf is None:
            return
        try:
            if wf.no_watch_runtime(self.root):
                return
            found = wf.targets(self.root)
            status = wf.read_status(self.root)
            self.w_live = wf.live(status, self.now)
            self.w_tasks = wf.tasks_of(status)
            self.w_names = set(t["name"] for t in found)
            self.w_target_count = len(found)
            if self.w_live:
                orphans = status.get("orphans")
                for o in orphans if isinstance(orphans, list) else []:
                    if isinstance(o, dict) and isinstance(o.get("path"), str) and o["path"]:
                        self.w_orphans.append(o["path"])
            v = conf_get("watch_quiet_min", WATCH_QUIET_DEFAULT)
            if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 240:
                self.w_quiet = v
            self.w_on = True
        except Exception:
            self.w_on = False

    def watch_warn(self, t, group):
        """The F3 warning for a todo row ("" for none)."""
        if not self.w_on or t["name"] not in self.w_names:
            return ""
        entry = self.w_tasks.get(t["name"])
        entry = entry if isinstance(entry, dict) else {}
        since = None
        for src in (entry.get("changed"), entry.get("confirmed"), t["started"], t["opened"]):
            since = parse_time(src) if isinstance(src, str) else None
            if since is not None:
                break
        n = minutes(since, self.now)
        stuck = ""
        if self.w_live and isinstance(entry.get("prompt"), str) and entry["prompt"]:
            p = minutes(parse_time(entry["prompt"]), self.now)
            if p is not None:
                self.blocked[t["name"]] = p
                self.blocked_since[t["name"]] = entry["prompt"]
                stuck = PROMPT_WARN[self.lang] % p
        if not self.w_live or entry.get("watched") is False:
            warn = True
        else:
            warn = group == G_RUNNING and n is not None and n >= self.w_quiet
        if not warn:
            return stuck
        self.unconfirmed += 1
        self.warned.setdefault(t["name"], n)
        self.unconfirmed_names.append(t["name"])
        return stuck + ((WATCH_WARN[self.lang] % n) if n is not None else WATCH_WARN_NO_N[self.lang])

    # -- resume-reliable

    def state_lines(self, folder):
        """The lines of <folder>/agent_state.txt, read once per board; None when there is no such file."""
        path = os.path.realpath(os.path.join(folder, "agent_state.txt"))
        if path not in self.states:
            self.states[path] = read_lines(path) if os.path.isfile(path) else None
        return self.states[path]

    def stuck_of(self, lines):
        """(state, clear|compact, minutes or None) of these state lines, or None."""
        found = resume_state(lines[-RESUME_TAIL:])
        if found is None:
            return None
        return found[0], found[1], minutes(parse_time(found[2]), self.now)

    def main_stuck(self):
        """stuck_of the main manager's own state file."""
        return self.stuck_of(self.state_lines(self.root) or [])

    def resume_mark(self, t, wt_lines, own_dir=None):
        """The mark of a todo row ("" for none): from the task's state file when it is on this machine, else from
        the watch status."""
        name = t["name"]
        folder = own_dir
        if not folder:
            found = [f for f in wt_lines if len(f) >= 2 and f[1] != HELPER_ROLE]
            folder = next((f[0] for f in found if f[1] == name), None) \
                or next((f[0] for f in found if os.path.basename(f[0].rstrip("/")) == name), None) or t["path"]
        lines = self.state_lines(folder) if folder else None
        if lines is None:
            entry = self.w_tasks.get(name)
            line = entry.get("resume") if isinstance(entry, dict) else None
            lines = [line] if isinstance(line, str) else []
        found = self.stuck_of(lines)
        if found is None:
            return ""
        self.stuck.setdefault(name, found)
        state, after, n = found
        words = RESUME_MARK[self.lang]
        if state != "resume":
            return words[state]
        return words[after] + ("" if n is None else words["min"] % n)

    # -- words

    def word(self, key):
        return self.words[key]

    def where_here(self, path):
        return "%s, %s" % (self.host, short_path(path, self.home))

    def where_path(self, path):
        """This machine and the path when the folder is here, else the path alone."""
        if os.path.isdir(path):
            return self.where_here(path)
        return short_path(path, self.home)

    def progress_of(self, t):
        wsince = parse_time(t["wsince"]) if t["wsince"] else None
        return stage_progress(self.weights, t["stage"], t["est"], parse_time(t["since"]) if t["since"] else None,
                              self.now, t["wis"], wsince)

    # -- the end time (agent_forecast): the board cell and `eta` use these two

    def history_rows(self):
        if self.hist is None:
            mod = load_forecast()
            try:
                self.hist = mod.history(self.root) if mod else []
            except Exception:
                self.hist = []
        return self.hist

    def forecast_of(self, t, work, p):
        """(p50, p85) minutes still to go of a running todo line, or None (no est, no work, too little history)."""
        mod = load_forecast()
        if mod is None or t["est"] is None or work is None:
            return None
        built_work = None
        for word in ("report", "e2e"):
            at = [m for w, m in t["slog"] if w == word]
            if at:
                built_work = at[0]
                break
        # requirements/board-eta.md: where the current fix round began (the first stage log entry after the last
        # report, e2e or merge entry) and the todo line's added minutes
        tails = [i for i, (w, _m) in enumerate(t["slog"]) if w in ("report", "e2e", "merge")]
        round_at = t["slog"][tails[-1] + 1][1] if tails and tails[-1] + 1 < len(t["slog"]) else None
        task = {"est": t["est"], "work": work, "stage": t["stage"], "p": None if p is None else float(p),
                "lane": "fast" if t["size"] == "small" else "full", "built_work": built_work,
                "round_at": round_at, "added": t["added"]}
        try:
            return mod.forecast(task, self.history_rows())
        except Exception:
            return None

    def slip_text(self, t, fc):
        """" · p50 +<X>m in <T>m" when the p50 moved later by more minutes than the time since it was asked."""
        if not t["p50"] :
            return ""
        was, asked = parse_time(t["p50"][0]), parse_time(t["p50"][1])
        if was is None or asked is None:
            return ""
        x = minutes(was, self.now + datetime.timedelta(minutes=fc[0]))
        span = minutes(asked, self.now)
        if x is None or span is None or x <= span:
            return ""
        return " · p50 +%dm in %dm" % (x, span)

    def work_of(self, t):
        """(work, wait): the work minutes as the board counts them, and the wait minutes (open wait included)."""
        opened = parse_time(t["opened"]) if t["opened"] else None
        started = parse_time(t["started"]) if t["started"] else None
        wsince = parse_time(t["wsince"]) if t["wsince"] else None
        wait = t["waited"]
        if wsince is not None:
            wait += minutes(wsince, self.now)
        if started is not None:
            return max(0, minutes(started, self.now) - (wait - t["swaited"])), wait
        clock = minutes(opened, self.now)
        return (None if clock is None else max(0, clock - wait)), wait

    # -- rows

    def add(self, group, when, task, what, status, where, est="-", work="-", wait="-", done="-", progress="-",
            info=None, level="-", plain=None, extra=None):
        """when: "YYYY-MM-DD HH:MM" or None (no date sorts last, file order)."""
        self.seq += 1
        key = (group, 0 if when else 1, when or "", self.seq)
        cells = [cell(task), cell(cut_what(what)), cell(status), progress.replace("|", "\\|"), cell(where), cell(level), cell(est),
                 cell(work), cell(wait), cell(done)]
        if plain is not None:
            self.plain[self.seq] = plain
        if extra:
            self.extra[self.seq] = extra
        self.rows.append((key, cells, info))

    # -- the todo lines

    def parse_todo(self, line):
        f = line.split(" | ")
        t = {"name": f[0].strip(), "size": f[1].strip() if len(f) > 1 else "", "what": f[2] if len(f) > 2 else "", "est": None,
             "opened": None, "wkind": None, "wsince": None, "wnote": "", "waited": 0,
             "machine": None, "path": None, "stage": None, "since": None, "wis": 0, "level": None, "checks": None,
             "who": None, "owner": None, "after": None, "wrun": None, "started": None, "swaited": 0, "beat": "", "slog": [], "p50": None, "added": None, "design": False, "repo": None}
        for x in f[3:]:
            if x.strip() == "design":      # phase-a-design-lane: the Design Helper works; "designed" ends it
                t["design"] = True
                continue
            m = re.match(r"est (\d+)m$", x)
            if m and t["est"] is None:
                t["est"] = int(m.group(1))
                continue
            m = re.match(r"opened (%s)" % DATE, x)
            if m and t["opened"] is None:
                t["opened"] = m.group(1)
                continue
            m = re.match(r"waiting (\S+) since (%s)(?:: (.*))?$" % DATE, x)
            if m and t["wkind"] is None:
                t["wkind"], t["wsince"], t["wnote"] = m.group(1), m.group(2), m.group(3) or ""
                continue
            m = re.match(r"stage log (.+)$", x)
            if m:
                for e in m.group(1).split(", "):
                    em = re.match(r"^(\w+)(?: \d+/\d+)? (\d+)$", e.strip())
                    if em:
                        t["slog"].append((em.group(1), int(em.group(2))))
                continue
            m = re.match(r"stage (\S+(?: \d+/\d+)?) since (%s)" % DATE, x)
            if m and t["stage"] is None:
                t["stage"] = parse_stage(m.group(1))
                t["since"] = m.group(2)
                continue
            m = re.match(r"who (.*)$", x)
            if m and t["who"] is None:
                if m.group(1).strip():
                    t["who"] = m.group(1).strip()
                continue
            m = re.match(r"owner (.+)$", x.strip())
            if m and t["owner"] is None:
                t["owner"] = m.group(1)
                continue
            m = re.match(r"after (.*)$", x)
            if m and t["after"] is None:
                if m.group(1).strip():
                    t["after"] = m.group(1).strip()
                continue
            m = re.match(r"wait run since (%s)$" % DATE, x.strip())
            if m and t["wrun"] is None and parse_time(m.group(1)):
                t["wrun"] = m.group(1)
                continue
            m = re.match(r"started (%s)(?: after (\d+)m waited)?$" % DATE, x.strip())
            if m and t["started"] is None and parse_time(m.group(1)):
                t["started"], t["swaited"] = m.group(1), int(m.group(2) or 0)
                continue
            m = re.match(r"repo (\S+)$", x.strip())
            if m and t["repo"] is None:       # hub-repo-mode: the managed repo this task is worked in
                t["repo"] = m.group(1)
                continue
            m = re.match(r"level (\d+|[A-D])$", x)
            if m and t["level"] is None:
                # a type letter; an old number reads as 0=A 1=B 2,3=C 4=D (R8)
                v = m.group(1)
                t["level"] = v if v.isalpha() else ("ABCCD" + "D" * 20)[int(v)]
                continue
            m = re.match(r"checks (.+)$", x)
            if m and t["checks"] is None:
                t["checks"] = ", ".join(c.strip() for c in m.group(1).split(",") if c.strip()) or None
                continue
            m = re.match(r"p50 (%s) at (%s)$" % (DATE, DATE), x.strip())
            if m and t["p50"] is None:
                t["p50"] = (m.group(1), m.group(2))
                continue
            m = re.match(r"beat (.+)$", x)
            if m and not t["beat"]:
                t["beat"] = m.group(1).strip()
                continue
            m = re.match(r"added (\d+)m$", x)
            if m and t["added"] is None:
                t["added"] = int(m.group(1))
                continue
            m = re.match(r"waited in stage (\d+)m$", x)
            if m:
                t["wis"] = int(m.group(1))
                continue
            m = re.match(r"waited (\d+)m$", x)
            if m:
                t["waited"] = int(m.group(1))
                continue
            m = re.match(r"on (\S+)(?: (.*))?$", x)
            if m and t["machine"] is None:
                t["machine"], t["path"] = m.group(1), (m.group(2) or "").strip()
        return t

    def worktree_where(self, task, wt_lines):
        for f in wt_lines:
            if len(f) >= 2 and f[1] != HELPER_ROLE and (f[1] == task or os.path.basename(f[0].rstrip("/")) == task):
                return self.where_path(f[0])
        return None

    def waited_minutes(self, t):
        """Minutes of the open wait run, None when its start is unknown (rule 5.0): from the open wait's since, or from opened when the closed waits
        fill all the time before it, else from the "wait run since" field."""
        s = parse_time(t["wsince"])
        opened = parse_time(t["opened"]) if t["opened"] else None
        start = s
        if opened is not None and s is not None and t["waited"] >= minutes(opened, s):
            start = opened
        elif t["wrun"]:
            start = parse_time(t["wrun"]) or s
        return minutes(start, self.now)

    def wait_text(self, t, kind, owner, cols):
        """The Status cell of a waiting or hold row; cols = display columns of the what part (None: no what part)."""
        w = self.words
        n = self.waited_minutes(t)
        note = collapse(t["wnote"])
        what = note or DEFAULT_WHAT[self.lang].get(kind, "")
        parts = []
        if t["who"] or kind in OWNER_KINDS:
            parts.append("%s %s" % (w["waiting"], w["you"] if owner else t["who"]))
        else:
            parts.append(w["hold"])
        if what and cols is not None:
            parts.append(cut_cols(what, cols))
        if n is not None:
            parts.append(w["waited"] % fmt_waited(self.lang, n))
        return " · ".join(parts)

    def idle_minutes(self, t):
        """Minutes a not started task (no stage, no wait) has sat idle, None when it is not idle: the minutes since it
        was added minus the waits it has closed are 10 or more and under 24 hours. No added time: never idle."""
        opened = parse_time(t["opened"]) if t["opened"] else None
        age = minutes(opened, self.now)
        if age is None:
            return None
        n = max(0, age - (t["waited"] or 0))      # the 24 hour cutoff counts these same minutes
        return n if IDLE_AFTER_MIN <= n < IDLE_BACKLOG_MIN else None

    def idle_mark(self, n):
        return " · " + self.word("idle") % fmt_waited(self.lang, n)

    def mark_idle(self):
        """The Status cell of a todo row still not started after the agents are folded in ends with the idle mark."""
        for task, n in self.idle.items():
            row = self.todo_rows.get(task)
            plain = cell(self.word("notstarted"))
            if row is None or row not in self.rows or not (row[1][2] == plain or row[1][2].startswith(plain + " · ")):
                continue
            cells = list(row[1])
            cells[2] = plain + self.idle_mark(n) + cells[2][len(plain):]      # before the not confirmed mark
            self.rows[self.rows.index(row)] = (row[0], cells, row[2])

    def short_wait(self, t, kind, owner):
        """The short board's Status of a wait, hold or queue row: only who is waited for (no what, no waited time)."""
        w = self.words
        if kind == "queue":
            task = self.queue_task(t)
            return w["s_queue"] % task if task else w["queue"]
        if owner:
            return w["s_you"]
        if t["who"]:
            return w["s_who"] % t["who"]
        return w["hold"]

    def queue_task(self, t):
        if t["after"]:
            return t["after"]
        m = re.match(r"after\s+(\S+)", collapse(t["wnote"]), re.IGNORECASE)
        return m.group(1).rstrip(",;:.") if m else ""

    def queue_reason(self, task, note):
        """The free note of a queue wait without what only says the after task again (board-wait-dedupe): a note
        starting "after <task>" keeps just what follows its first ";" or ","; a note naming the task elsewhere goes."""
        if not task or not note:
            return note
        if re.match(r"after\s+" + re.escape(task) + r"(?![\w-])", note, re.IGNORECASE):
            m = re.search(r"[;,]\s*(.*)$", note)
            return m.group(1).strip() if m else ""
        if re.search(r"(?<![\w-])" + re.escape(task) + r"(?![\w-])", note):
            return ""
        return note

    def queue_text(self, t):
        w = self.words
        task = t["after"]
        note = collapse(t["wnote"])
        if not task:
            m = re.match(r"after\s+(\S+)", note, re.IGNORECASE)
            task = m.group(1).rstrip(",;:.") if m else ""
            if m:
                note = ""      # read as the after task: not shown again
        note = self.queue_reason(task, note)
        return (w["queue"] + (" · " + w["after"] % task if task else "")
                + (" · " + cut_cols(note, WAIT_WHAT_COLS) if note else ""))

    def todo_row(self, t, wt_lines, own_dir=None):
        opened = parse_time(t["opened"]) if t["opened"] else None
        started = parse_time(t["started"]) if t["started"] else None
        wsince = parse_time(t["wsince"]) if t["wsince"] else None
        wait = t["waited"]
        if wsince is not None:
            wait += minutes(wsince, self.now)
        kind = t["wkind"] if t["wkind"] in KNOWN_KINDS else None
        who = t["who"]
        owner = bool(kind in OWNER_KINDS and not who) or bool(who and who.lower() in OWNER_WHO)
        info = None
        dash = False
        slip = ""
        est = fmt_min(t["est"])
        work, done, progress = "-", "-", "-"
        short = {}
        if kind == "queue":
            group, when, dash = G_QUEUE, t["wsince"], True
            status = self.queue_text(t)
            short["status"] = self.short_wait(t, kind, owner)
            info = {"type": "short", "name": t["name"], "text": status}
        elif kind:
            group = G_OWNER_WAIT if owner else (G_OTHER_WAIT if who else G_HOLD)
            when, dash = t["wsince"], True
            status = self.wait_text(t, kind, owner, WAIT_WHAT_COLS)
            short["status"] = self.short_wait(t, kind, owner)
            if group == G_OWNER_WAIT:
                info = {"type": "wait", "name": t["name"], "text": self.wait_text(t, kind, owner, LINE_WHAT_COLS)}
            elif group == G_OTHER_WAIT:
                info = {"type": "wait", "name": t["name"], "text": self.wait_text(t, kind, owner, None)}
            else:
                info = {"type": "short", "name": t["name"], "text": self.wait_text(t, kind, owner, None)}
        elif t["design"] and t["since"] is None:
            group, when = G_RUNNING, t["opened"]
            status = self.word("design")
            wait = None
            info = {"type": "plain", "name": t["name"], "text": status}
        elif t["since"] is None and started is None:
            group, when = G_QUEUE, t["opened"]
            status = self.word("notstarted")
            wait = None
            info = {"type": "short", "name": t["name"], "text": status}
            idle = self.idle_minutes(t)
            if idle is not None:
                info["idle"] = idle
                self.idle[t["name"]] = idle
        else:
            group, when = G_RUNNING, t["opened"]
            status = self.word("running")
            info = {"type": "plain", "name": t["name"], "text": status}
        if dash or wait is None:
            wait_cell = "-"
            if dash:
                est = "-"
        else:
            work = self.work_of(t)[0]
            p = self.progress_of(t)
            done = done_by_text(self.lang, self.now, t["est"], work, p, self.eta_min_pct)
            fc = self.forecast_of(t, work, p)
            if p is not None:
                short["pct"] = "%d%%" % percent_of(p)
            if fc is not None:
                slip = self.slip_text(t, fc)
                short["slip"] = slip
                short["done"] = clock_text(self.lang, self.now, self.now + datetime.timedelta(minutes=fc[0]))
                done = short["done"]      # ONE time, the p50 (owner 2026-12-24); the p85 stays inside the forecast
            work = fmt_min(work)
            wait_cell = fmt_min(wait)
            progress = "-" if p is None else bar_text(p)
            if p is not None:
                info = {"type": "run", "name": t["name"], "stage": t["stage"], "bar": progress, "done": done}
            if p is not None and t["beat"]:
                progress += " " + collapse(t["beat"])      # the last heartbeat: "<m>m <what runs now>"
        if info is not None:
            info["group"], info["notstarted"] = group, bool(t["since"] is None and started is None and not kind and not t["design"])
        mark = self.resume_mark(t, wt_lines, own_dir)
        self.resume_mark_of.setdefault(t["name"], mark)
        status += mark
        if mark and "status" in short:
            short["status"] += mark
        status += self.watch_warn(t, group)
        status += slip
        if t["machine"]:
            where = t["machine"] + (", " + short_path(t["path"], self.home) if t["path"] else "")
        else:
            where = "-" if kind == "queue" else self.worktree_where(t["name"], wt_lines)
            if where is None:
                where = self.where_here(own_dir) if own_dir else "-"
        label = ("[%s] " % t["repo"] if t["repo"] else "") + t["name"] + (" [%s]" % t["owner"] if t["owner"] else "")
        self.add(group, when, label, t["what"] or "-", status, where,
                 est=est, work=work, wait=wait_cell, done=done, progress=progress,
                 level=checks_cell(t), info=info, plain=t["name"], extra=short)
        self.todo_rows.setdefault(t["name"], self.rows[-1])

    def helper_row(self, f):
        what = "-"
        if len(f) > 2 and f[2].startswith("task:"):
            what = f[2][5:].strip() or "-"
        since = None
        if len(f) > 3:
            m = re.match(r"since (%s)" % DATE, f[3])
            since = m.group(1) if m else None
        task = "%s Helper" % os.path.basename(self.root)
        self.add(G_RUNNING, since, task, what, self.word("running"), self.where_path(f[0]),
                 info={"type": "helper", "name": task, "text": self.word("running") + ("" if what == "-" else " · " + what),
                       "group": G_RUNNING, "notstarted": False})

    # -- the state lines

    def state_rows(self, folder):
        """OWNER TODO, PARKED and WORKER lines of <folder>/agent_state.txt."""
        name = os.path.basename(folder.rstrip("/")) or folder
        where = self.where_here(folder)
        for line in self.state_lines(folder) or []:
            m = re.match(r"PARKED: (.*)$", line)
            if m:
                parts = m.group(1).split(" | ")
                since = None
                for x in parts[1:]:
                    mm = re.match(r"since (%s)" % DATE, x)
                    if mm:
                        since = mm.group(1)
                task = parts[1].strip() if len(parts) > 1 and not parts[1].startswith("since ") else name
                wait = fmt_min(minutes(parse_time(since), self.now)) if since else "-"
                self.add(G_PARKED, since, task or name, parts[0], self.word("parked"), where, wait=wait)
                continue
            m = re.match(r"WORKER (\d+): (.*)$", line)
            if m:
                parts = m.group(2).split(" | ")
                since = None
                for x in parts[1:]:
                    mm = re.match(r"since (%s)" % DATE, x)
                    if mm:
                        since = mm.group(1)
                label = ("%s 工人 %s" if self.lang == "zh" else "%s worker %s") % (name, int(m.group(1)))
                work = fmt_min(minutes(parse_time(since), self.now)) if since else "-"
                self.add(G_RUNNING, since, label, parts[0], self.word("running"), where, work=work)
                self.hand_workers[label] = self.rows[-1]
                continue
            rec = parse_launch(line)
            if rec:
                self.records.append((folder, rec))
                continue
            item = self.owner_item(line)
            if item:
                text, stamp = item
                wait = fmt_min(minutes(parse_time(stamp), self.now)) if stamp else "-"
                self.add(G_OWNER_TODO, stamp, "-", text, self.word("owner"), "-", wait=wait)

    @staticmethod
    def owner_item(line):
        """(item text, stamp or None) when the line holds the marker "OWNER TODO:", else None.

        Capitals and the colon, anywhere in the line, not right after a quote mark. Without the colon it is a
        mention. The item text is what follows the colon. A "YYYY-MM-DD[ HH:MM]" stamp at the start of the line
        (after spaces or a "-" / "*" bullet) is its date.
        """
        m = re.search(r"(?<![%s])OWNER TODO:(.*)$" % re.escape(QUOTES), line)
        if not m or not m.group(1).strip():
            return None
        stamp = None
        d = re.match(r"\s*(?:[-*]\s+)?(\d{4}-\d{2}-\d{2})(?: (\d{2}:\d{2}))?\s", line)
        if d:
            stamp = "%s %s" % (d.group(1), d.group(2) or "00:00")
        return m.group(1).strip(), stamp

    def own_stage(self, name):
        """(stage, since text or None) of the "STAGE <name>:" line of this folder's agent_state.txt, or None."""
        found = None
        for line in read_lines(os.path.join(self.state_dir, "agent_state.txt")):
            m = re.match(r"STAGE %s: (.*?)(?: \| since (%s))?\s*$" % (re.escape(name), DATE), line)
            if m:
                stage = parse_stage(m.group(1))
                found = (stage, m.group(2)) if stage else None
        return found

    def own_todo_line(self):
        found = None
        for line in read_lines(os.path.join(self.state_dir, "agent_state.txt")):
            m = re.match(r"\s*TODO LINE: (.*)$", line)
            if m:
                found = m.group(1)
        return found

    # -- the two views

    def whole_repo(self):
        wt_lines = [l.split(" | ") for l in read_lines(os.path.join(self.root, "agent_worktree.txt")) if l.strip()]
        for line in read_lines(os.path.join(self.root, "agent_todo.txt")):
            if not line.strip():
                continue
            t = self.parse_todo(line)
            if t["name"]:
                self.todo_row(t, wt_lines)
        for f in wt_lines:
            if len(f) >= 2 and f[1] == HELPER_ROLE:
                self.helper_row(f)
        seen = set()
        for folder in [self.root] + [f[0] for f in wt_lines if f and f[0]]:
            norm = os.path.normpath(folder)
            if not os.path.isdir(norm):
                if norm not in seen:
                    self.notes.append(("不在本机，未读：%s" if self.lang == "zh" else
                                       "not on this machine, not read: %s") % folder)
                seen.add(norm)
                continue
            real = os.path.realpath(norm)
            if real in seen:
                continue
            seen.add(real)
            self.state_rows(norm)
        if self.w_on and self.w_live:
            for path in self.w_orphans:
                self.notes.append(ORPHAN_NOTE[self.lang] % path)
        if self.with_children:
            self.child_rows()

    def child_rows(self):
        """child-repo: after its own rows, each child's open todo lines as `[<child>] <task>` rows. Rows only: they
        never enter todo_rows or idle (no agent folds into them, no other reader sees them)."""
        mod = load_child()
        try:
            kids = mod.children(self.root) if mod else []
        except Exception:
            kids = []
        for name, path in kids:
            try:
                if not os.path.isdir(path):
                    raise OSError(path)
                wt_lines = [l.split(" | ") for l in read_lines(os.path.join(path, "agent_worktree.txt")) if l.strip()]
                lines = read_lines(os.path.join(path, "agent_todo.txt"))
            except Exception:
                self.notes.append(("子仓库不可读，未列：%s" if self.lang == "zh" else
                                   "child repo not readable, not listed: %s") % name)
                continue
            for line in lines:
                if not line.strip():
                    continue
                t = self.parse_todo(line)
                if not t["name"]:
                    continue
                seen_todo, seen_idle = t["name"] in self.todo_rows, t["name"] in self.idle
                self.todo_row(t, wt_lines)
                if not seen_todo:
                    self.todo_rows.pop(t["name"], None)
                if not seen_idle:
                    self.idle.pop(t["name"], None)
                key, cells, info = self.rows[-1]
                label = "[%s] %s" % (name, t["name"] + (" [%s]" % t["owner"] if t["owner"] else ""))
                cells = list(cells)
                cells[0] = cell(label)
                self.plain[key[-1]] = "[%s] %s" % (name, t["name"])
                self.rows[-1] = (key, cells, None)

    def own_view(self):
        folder = self.state_dir
        name = os.path.basename(folder.rstrip("/")) or folder
        in_root = os.path.realpath(folder) == os.path.realpath(self.root)
        wt_lines = [l.split(" | ") for l in read_lines(os.path.join(self.root, "agent_worktree.txt")) if l.strip()]
        found = False
        for line in read_lines(os.path.join(self.root, "agent_todo.txt")):
            if not line.strip():
                continue
            t = self.parse_todo(line)
            if t["name"] == name:
                if t["stage"] is None:
                    t["stage"], t["since"] = self.own_stage(name) or (None, None)
                self.todo_row(t, wt_lines, own_dir=folder)
                found = True
                break
        if not found and not in_root:
            line = self.own_todo_line()
            if line:
                t = self.parse_todo(line)
                if t["name"]:
                    if t["stage"] is None:
                        t["stage"], t["since"] = self.own_stage(t["name"]) or (None, None)
                    self.todo_row(t, wt_lines, own_dir=folder)
                    found = True
        if not found:
            here = {os.path.realpath(folder), os.path.realpath(self.cwd)}
            for f in wt_lines:
                if len(f) >= 2 and f[1] == HELPER_ROLE and os.path.realpath(f[0]) in here:
                    self.helper_row(f)
                    found = True
                    break
        if not found:
            self.add(G_RUNNING, None, name, "-", self.word("running"), self.where_here(folder))
        if not in_root:
            self.state_rows(folder)

    # -- the LAUNCH records

    def add_launches(self):
        """The agents and panes under a task that has a todo row show on that row (fold_into), never as rows of
        their own. A live record whose task has no todo row keeps its own row, right under nothing. A hand WORKER
        row of the same label as a live record goes."""
        now = self.now
        cache = {}

        def listed(env):
            if env not in cache:
                cache[env] = terminal_handles(env)
            return cache[env]

        words = KIND_WORD[self.lang]
        kids = {}
        under = {}      # task -> [(since, folder)] of its live agents
        panes = {}      # the same for its live panes (someone works, but a pane is no agent: no count)
        finished = finished_tasks(self.root)
        for folder, rec in self.records:
            if rec["is_pane"]:
                if not pane_visible(rec, now, listed):
                    continue
            elif not agent_visible(rec, now) or rec["task"] in finished:
                continue
            label = "%s %s" % (rec["task"], words[rec["word"]])
            if rec["num"] is not None:
                label += " %d" % rec["num"]
            hand = self.hand_workers.get(label)
            if hand is not None and hand in self.rows:
                self.rows.remove(hand)
            if rec["task"] in self.todo_rows:
                (panes if rec["is_pane"] else under).setdefault(rec["task"], []).append((rec["since"], folder))
                continue
            work = fmt_min(minutes(parse_time(rec["since"]), now))
            cells = [cell(label), cell(cut_what(rec["title"])), cell(self.word("running")), "-",
                     cell(self.where_here(folder)), "-", "-", cell(work), "-", "-"]
            kids.setdefault(rec["task"], []).append((rec["since"], label, cells))
        counts = agent_counts([r for _, r in self.records], now, finished)
        for task in list(under) + [t for t in panes if t not in under]:
            self.fold_into(task, counts.get(task, 0), min(under.get(task) or panes[task]))
        for task, items in kids.items():
            for since, label, cells in sorted(items, key=lambda x: x[0]):
                self.seq += 1
                self.rows.append(((G_RUNNING, 0, since, self.seq), cells, None))

    def fold_into(self, task, n, oldest):
        """The todo row of task says its n live agents: " · N 代理" ends the status; a task not started (no wait)
        is running; an empty work cell gets the minutes since the oldest agent began, an empty place its place."""
        row = self.todo_rows[task]
        key, cells, info = row
        cells = list(cells)
        since, folder = oldest
        stuck = self.resume_mark_of.get(task, "")
        if cells[2] == cell(self.word("notstarted") + stuck):
            cells[2] = cell(self.word("running") + stuck)
            key = (G_RUNNING,) + key[1:]
        if n:
            mark = agent_mark(self.lang, n)
            cells[2] += mark
            self.extra.setdefault(key[-1], {})["mark"] = mark
        if cells[7] == "-":
            cells[7] = cell(fmt_min(minutes(parse_time(since), self.now)))
        if cells[4] == "-":
            cells[4] = cell(self.where_here(folder))
        self.rows[self.rows.index(row)] = (key, cells, info)

    # -- print

    def short_cells(self, seq, cells):
        """The 4 cells of the default board: task (no owner suffix), what, status with its percent (no p50 slip, no
        agent count), the one Done by time (p50, the median)."""
        ex = self.extra.get(seq, {})
        status = ex.get("status") or cells[2]
        for key in ("slip", "mark"):
            if ex.get(key):
                status = status.replace(ex[key], "", 1)
        word = cell(self.word("running"))
        if ex.get("pct") and status.startswith(word):
            status = word + " " + ex["pct"] + status[len(word):]
        task = cell(self.plain[seq]) if seq in self.plain else cells[0]
        return [task, cells[1], status, ex.get("done", cells[9])]

    def render(self):
        if not self.rows:
            out = ["无" if self.lang == "zh" else "none"]
            out += self.notes
            return "\n".join(out) + "\n"
        head = HEAD[self.lang] if self.full else HEAD_SHORT[self.lang]
        out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
        for key, cells, _info in sorted(self.rows, key=lambda r: r[0]):
            out.append("| " + " | ".join(cells if self.full else self.short_cells(key[-1], cells)) + " |")
        if self.notes:
            out.append("")
            out += self.notes
        return "\n".join(out) + "\n"


def build(args, now=None, records=True, deploy=True, children=False):
    """One fresh Board for these args (now: "YYYY-MM-DD HH:MM", else args.now). records=False: no LAUNCH rows (and
    no orca call). deploy=False: no deploy note (the statusline shows no notes, so it spends no git calls on it)."""
    if now is not None:
        args = argparse.Namespace(**dict(vars(args), now=now))
    board = Board(args)
    board.with_children = children and not args.self_mode
    if args.self_mode:
        board.own_view()
    else:
        board.whole_repo()
    if records:
        board.add_launches()
        board.mark_idle()
    if deploy:
        board.deploy_note()
    return board


def todo_line_of(root, name):
    """The parsed-ready todo line of a task (first field = name), None when there is none."""
    for line in read_lines(os.path.join(root, "agent_todo.txt")):
        if line.split(" | ")[0].strip() == name:
            return line
    return None


def work_mode(args, name):
    """--work-of <name>: prints the work minutes as the board counts them; prints nothing (exit 0) when unknown."""
    line = todo_line_of(os.path.normpath(args.root), name)
    if line is None:
        return 0
    board = Board(args)
    t = board.parse_todo(line)
    if t["since"] is None and t["started"] is None:
        return 0
    work = board.work_of(t)[0]
    if work is not None:
        print(work)
    return 0


def p50_mode(args, name):
    """--p50-of <name>: prints "YYYY-MM-DD HH:MM", the p50 clock of the line's forecast; nothing when there is none."""
    line = todo_line_of(os.path.normpath(args.root), name)
    if line is None:
        return 0
    board = Board(args)
    t = board.parse_todo(line)
    if t["since"] is None and t["started"] is None:
        return 0
    work = board.work_of(t)[0]
    fc = board.forecast_of(t, work, board.progress_of(t))
    if fc is not None:
        print((board.now + datetime.timedelta(minutes=fc[0])).strftime("%Y-%m-%d %H:%M"))
    return 0


def eta_mode(args, name, wait):
    """--eta <name> [--wait <m>]: the eta line from the same numbers as the "Done by" cell."""
    line = todo_line_of(os.path.normpath(args.root), name)
    if line is None:
        sys.stderr.write("no todo line named: %s\n" % name)
        return 1
    board = Board(args)
    now = board.now
    t = board.parse_todo(line)
    if t["est"] is None:
        sys.stderr.write("eta: no estimate on the todo line: %s\n" % name)
        return 1
    work = board.work_of(t)[0]
    if work is None:
        sys.stderr.write("eta: cannot count the work of %s (no opened or started time); use --step\n" % name)
        return 1
    p = board.progress_of(t)
    fc = board.forecast_of(t, work, p)
    if fc is None:
        left = done_by_ahead(t["est"], work, p, board.eta_min_pct)
        if left is None:
            sys.stderr.write("eta: %s is over its estimate and no pace is known; give --step <1-7> and --work-so-far\n" % name)
            return 1
    else:
        left = fc[0]

    def at(m):
        return clock_text("en", now, now + datetime.timedelta(minutes=m))

    msg = "about %d min of work left" % left
    if wait > 0:
        msg += " and %d min of waiting" % wait
    msg += ", done around " + at(left + wait)
    what = (t["what"] or "").lower()
    mock = "no mock" not in what and "mock" in what and (t["stage"] is None or t["stage"][0] in ("brief", "register", "mock"))
    if mock:
        who, when = "mock ready", at(-(-left * 3 // 7))
    else:
        who, when = "review", at(left + wait)
    print("%s; owner needed next: %s about %s" % (msg, who, when))
    return 0


def clock_now():
    """AGENT_FAKE_NOW when set, else the machine clock."""
    return os.environ.get("AGENT_FAKE_NOW") or datetime.datetime.now().strftime(FMT)


def watch(args, sec):
    def stop(signum, frame):
        raise SystemExit(0)
    signal.signal(signal.SIGINT, stop)
    try:
        while True:
            board = build(args, clock_now())
            sys.stdout.write(CLEAR + board.render() + FOOTER[board.lang] % sec + "\n")
            sys.stdout.flush()
            time.sleep(sec)
    except (BrokenPipeError, KeyboardInterrupt):
        pass
    return 0


def git_out(folder, *cmd):
    out = subprocess.run(["git", "-C", folder] + list(cmd), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         universal_newlines=True, timeout=5)
    return out.stdout if out.returncode == 0 else ""


WATCH_LINE = {
    "zh": {"off": "看板可能不准：看守未运行", "count": "看板可能不准：%d 个未确认", "orphan": "看板可能不准：有窗格无任务行", "resume": "🔴 会话未恢复：%s"},
    "en": {"off": "board may be wrong: watch not running", "count": "board may be wrong: %d not confirmed",
           "orphan": "board may be wrong: a pane has no task line",
           "resume": "🔴 not resumed: %s"},
}


def board_warnings(root, plugin, now):
    """The board's warnings as the WARN lines of `agent-file.sh next` and the warn hook: watch not running
    (alone: every target is then unconfirmed), else each not confirmed task in board order, then each idle task
    (idle_warnings, also when no watch runs), then each pane without a task line. A session not resumed or a failed
    auto clear (resume_warnings) is said with or without a watch, before the idle tasks. No orca call.
    [] for none."""
    args = argparse.Namespace(root=root, state_dir=root, cwd=root, now=now, lang="en", host="-", self_mode=False)
    board = build(args, records=False)
    idle = resume_warnings(board) + idle_warnings(board)
    if not board.w_on:
        return idle
    if not board.w_live:
        if not board.w_target_count:
            return idle
        return ["WARN watch not running -> start it now: %s/bin/agent-watch.sh --all (Bash run_in_background)"
                % plugin] + idle
    out, said = [], set()
    for key, cells, _info in sorted(board.rows, key=lambda r: r[0]):
        name = board.plain.get(key[3], cells[0])
        if name in board.warned and name not in said:
            said.add(name)
            n = board.warned[name]
            out.append("WARN not confirmed %s%s -> read its pane or its newest state line, then fix the record or "
                       "the agent" % (name, "" if n is None else " (%dm)" % n))
    for name, n in sorted(board.blocked.items(), key=lambda kv: (-kv[1], kv[0])):
        step = owner_step(board, name)
        if step is not None:
            if step:
                out.append(step)
            continue
        out.append("WARN blocked on prompt %s (%d min) -> %s" % (name, n, prompt_advice(board, name)))
    out += idle
    for path in board.w_orphans:
        out.append("WARN pane without a task line %s -> add the todo line or close the pane" % path)
    return out


PROMPT_SAID = "agent_prompt_said.json"   # in the git dir, like agent_watch.json (not an agent_*.txt file)
BLOCKED_LINE = re.compile(r"^PROMPT BLOCKED (.+?): .*?\| choice (\S+) \| why (.*?)(?: \| (\d{4}-\d\d-\d\d \d\d:\d\d))?$")


def owner_step(board, name):
    """prompt-answer-owner: Orca refused the parent's keypress (agent_prompt_blocked) and the parent logged its decision
    (PROMPT BLOCKED <pane>: ... | choice <c> | why <why>) at or after the prompt appeared. None = no such decision (the
    normal warning); "" = the owner step was already shown for this pane and prompt; else the one owner step line."""
    since = (board.blocked_since or {}).get(name, "")
    found = None
    for line in read_lines(os.path.join(board.root, "agent_state.txt")):
        m = BLOCKED_LINE.match(line.strip())
        if m and m.group(1) == name and (not since or (m.group(4) or "") >= since):
            found = m
    if found is None:
        return None
    key = "%s | %s" % (name, since)
    wf = load_watchfile()
    gd = wf.git_common_dir(board.root) if wf is not None else ""
    said = os.path.join(gd, PROMPT_SAID) if gd else ""
    keys = []
    try:
        with open(said, encoding="utf-8") as fh:
            keys = json.load(fh)
    except (OSError, ValueError):
        keys = []
    if not isinstance(keys, list):
        keys = []
    if key in keys:
        return ""
    if said:
        try:
            with open(said, "w", encoding="utf-8") as fh:
                json.dump(keys + [key], fh)
        except OSError:
            pass
    return "OWNER STEP press %s in %s: parent approved because %s" % (found.group(2), name, found.group(3))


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
PROMPT_HUMAN = ("tell the human: only a human answers a permission prompt (then add the missing allow rule or "
                "change the command)")


def prompt_advice(board, name):
    """manager-answers-prompts: a pane the main manager launched is answered by the manager itself; a pane a human
    opened (a human-direct Helper's task) still goes to the human. Unreadable files: the human."""
    try:
        wf = load_watchfile()
        lines = read_lines(os.path.join(board.root, "agent_worktree.txt"))
        if wf is not None and wf.manager_launched(lines, name):
            entry = board.w_tasks.get(name)
            pane = entry.get("pane") if isinstance(entry, dict) else None
            return PROMPT_WINDOW if isinstance(pane, str) and pane.startswith("terminal:") else PROMPT_OWN
    except Exception:
        pass
    return PROMPT_HUMAN


def idle_warnings(board):
    """One WARN line per idle task (not started 10 minutes or more, no live agent, no live task manager pane),
    the longest idle first. The hook that prints them repeats a set only when it changes (agent-board-warn.sh),
    the same limit as the not confirmed kind."""
    if not board.idle:
        return []
    recs = [r for _, r in board.records]
    busy = set(agent_counts(recs, board.now, finished_tasks(board.root))) | live_panes(recs)
    names = sorted((n for n in board.idle if n not in busy), key=lambda n: (-board.idle[n], n))
    return ['WARN idle %s (%dm) -> start it now, or record why it waits: agent-file.sh todo wait "%s" on queue '
            '--after <other task> | on hold "<why>"' % (n, board.idle[n], n) for n in names]


def resume_warnings(board):
    """resume-reliable: one WARN line per session not resumed or with a failed auto clear, the main manager first,
    then the longest first. A skipped auto clear is the row mark only. agent-board-warn.sh's repeat rule strips
    both minute forms, "(<n> min)" and "(<n>m)", so a set that differs only in its minutes is not said again."""
    out = []
    main = board.main_stuck()
    rows = sorted(board.stuck.items(), key=lambda kv: (-(kv[1][2] or 0), kv[0]))
    for name, found in ([(None, main)] if main else []) + rows:
        state, _after, n = found
        who = name or "main manager"
        if state == "resume":
            if name:
                step = ('read its pane, type "CLEARED: continue from agent_state.txt (S8)." into it, then answer the '
                        'question line: agent-file.sh tell "%s" "[<model> <effort>] <what you did>"' % name)
            else:
                step = ('continue from agent_state.txt (S8), then answer the question line: agent-file.sh state add '
                        '"ANSWER: <what you did>"')
            out.append("WARN not resumed %s%s -> %s" % (who, "" if n is None else " (%d min)" % n, step))
        elif state == "failed":
            if name:
                step = ('read its pane: not cleared -> have its progress saved and type /clear; cleared -> type '
                        '"CLEARED: continue from agent_state.txt (S8)."')
            else:
                step = "save your progress in agent_state.txt and tell the human to type /clear"
            out.append("WARN auto clear failed %s%s -> %s" % (who, "" if n is None else " (%dm)" % n, step))
    return out


def not_resumed_line(board):
    """The status line's first line when a task or the main manager is not resumed, "" for none."""
    main = board.main_stuck()
    names = [RESUME_MARK[board.lang]["main"]] if main and main[0] == "resume" else []
    names += sorted(n for n, found in board.stuck.items() if found[0] == "resume")
    return WATCH_LINE[board.lang]["resume"] % ", ".join(names) if names else ""


def watch_status_line(board):
    """F6: the warning first line of the status line, "" for none."""
    stuck = not_resumed_line(board)
    if stuck:
        return stuck
    if not board.w_on:
        return ""
    words = WATCH_LINE[board.lang]
    if not board.w_live:
        return words["off"] if board.w_target_count else ""
    if board.unconfirmed:
        return words["count"] % board.unconfirmed
    return words["orphan"] if board.w_orphans else ""


ZH_STAGE = {"brief": "简报", "register": "登记", "mock": "样稿", "tests": "写测试", "workers": "写代码",
            "verify": "验证", "push": "推送", "report": "报告", "e2e": "浏览器验收", "merge": "合并"}
NAME_COLS = 24
STATUS_LINES = 5


def fit(text, cols):
    """text padded with spaces to cols display columns; longer: its first cols-1 columns and "…"."""
    if display_width(text) <= cols:
        return text + " " * (cols - display_width(text))
    kept, used = "", 0
    for ch in text:
        if used + char_width(ch) > cols - 1:
            break
        kept, used = kept + ch, used + char_width(ch)
    return kept + "…" + " " * (cols - 1 - used)


MIN_CELL = 44       # display columns of the narrowest cell of the wide status line
SEP = " │ "
MAX_NAME = 24
WARN_NAMES = {"zh": "看板可能不准：未确认 %s", "en": "board may be wrong: not confirmed %s"}


def terminal_width(environ=None):
    """The terminal width in columns, or None when nothing can say. First hit wins: AGENT_STATUSLINE_WIDTH (0 or junk:
    unknown, no further guess), COLUMNS, the window size of /dev/tty, then of stdin, stdout and stderr. Claude Code's
    session JSON has no width field and runs the command with its output piped, so /dev/tty is the one that answers."""
    environ = os.environ if environ is None else environ
    if "AGENT_STATUSLINE_WIDTH" in environ:
        raw = environ["AGENT_STATUSLINE_WIDTH"]
        return int(raw) if raw.strip().isdigit() and int(raw) > 0 else None
    raw = environ.get("COLUMNS", "")
    if raw.strip().isdigit() and int(raw) > 0:
        return int(raw)
    fds, opened = [], None
    try:
        opened = os.open("/dev/tty", os.O_RDONLY | os.O_NOCTTY)
        fds.append(opened)
    except OSError:
        pass
    fds += [0, 1, 2]
    try:
        for fd in fds:
            try:
                cols = os.get_terminal_size(fd).columns
            except (OSError, ValueError):
                continue
            if cols > 0:
                return cols
    finally:
        if opened is not None:
            os.close(opened)
    return None


def status_rank(info):
    """Order of the wide status line: owner waits, running, waits on others, queued or held, not started."""
    if info["notstarted"]:
        return 4
    return {G_OWNER_WAIT: 0, G_RUNNING: 1, G_OTHER_WAIT: 2}.get(info["group"], 3)


def column_plan(width):
    """(columns, cell width) for a terminal width: 3 when three cells hold, else 2, else 1."""
    usable = max(width - 2, 1)
    for n in (3, 2):
        if usable >= n * MIN_CELL + (n - 1) * len(SEP):
            return n, (usable - (n - 1) * len(SEP)) // n
    return 1, usable


def agent_counts(records, now, finished):
    """{task: live agents}: the agent records (panes never count) whose pid lives and that are linked or young, of
    a task not finished. The one count of the status line and of the board's task rows."""
    counts = {}
    for r in records:
        if not r["is_pane"] and agent_visible(r, now) and r["task"] not in finished:
            counts[r["task"]] = counts.get(r["task"], 0) + 1
    return counts


def live_panes(records):
    """Tasks that have a pane record whose session pid lives (the status line never asks orca)."""
    return {r["task"] for r in records if r["is_pane"] and pid_alive(r["pid"])}


def read_running(board, records, main):
    """A not started task (no wait) with a live agent or a live task manager pane reads running in the status line
    too: only its text changes, never its place or rank."""
    busy = set(agent_counts(records, board.now, finished_tasks(main))) | live_panes(records)
    for _, _, info in board.rows:
        if info is not None and info["type"] == "short" and info["notstarted"]:
            if info["name"] in busy:
                info["text"] = board.word("running")
            elif info.get("idle") is not None:
                info["text"] += board.idle_mark(info["idle"])


def agent_mark(lang, n):
    """" · 2 代理" / " · 2 agents" (one: " · 1 agent")."""
    return " · " + ("%d 代理" % n if lang == "zh" else "%d agent%s" % (n, "" if n == 1 else "s"))


def pane_keepers(main, top, wt_folders, now):
    """Task names that have a live pane LAUNCH record (the pane of a human-direct session kept open under that task)."""
    names = set()
    for folder in [main, top] + list(wt_folders):
        if folder and os.path.isdir(folder):
            for r in launch_records(folder):
                if r["is_pane"] and pid_alive(r["pid"]):
                    names.add(r["task"])
    return names


def fold_text(lang, n):
    """The "+X tasks" cell or line: the tasks not shown, whatever their state."""
    return STATUS[lang]["fold_one" if n == 1 else "fold"] % n


def wide_layout(entries, head, room, width, lang):
    """The lines of the wide status line. entries: [(name, body)] in order; head: lines before the cells;
    room: lines left for cells; width: terminal columns; lang: the words of the "+X tasks" cell.
    Top down first, then left to right: a column holds up to room rows, the next column opens when it is full.
    More tasks than room x columns: the last cell (bottom of the last column) says how many are not shown."""
    cols = column_plan(width)[0]
    n = len(entries)
    rows = min(n, room)
    more = 0
    if n > room * cols:
        rows = room
        more = n - (rows * cols - 1)
        entries = entries[:rows * cols - 1]
    used = max(1, -(-len(entries) // rows)) if rows else 1
    if more:
        used = cols
    cell_w = (max(width - 2, 1) - (used - 1) * len(SEP)) // used
    name_w = max(4, min(MAX_NAME, max([display_width(e[0]) for e in entries] or [0]), cell_w // 2))
    grid = [entries[c * rows:(c + 1) * rows] for c in range(used)]
    out = []
    for r in range(rows):
        cells = []
        for c in range(used):
            if r < len(grid[c]):
                name, body = grid[c][r]
                text = fit(name, name_w) + "  " + body
                cells.append(fit(text, cell_w))
            elif more and r == rows - 1 and c == used - 1:
                cells.append(fit(fold_text(lang, more), cell_w))
        out.append(SEP.join(cells).rstrip())
    return out


def wide_status(board, args, main, top, own, width):
    """The wide status line: a warning line, then every open task as a cell, top down, up to 3 columns."""
    lang, zh = args.lang, args.lang == "zh"
    infos = [info for _, _, info in sorted(board.rows, key=lambda r: r[0]) if info is not None]
    infos = [i for _, i in sorted(enumerate(infos), key=lambda x: (status_rank(x[1]), x[0]))]
    wt = [l.split(" | ") for l in read_lines(os.path.join(main, "agent_worktree.txt")) if l.strip()]
    if not own and any(i["type"] == "helper" for i in infos):
        keep = pane_keepers(main, top, [f[0] for f in wt if f and f[0]], board.now)
        infos = [i for i in infos if not (i["type"] in ("plain", "short") and i["name"] in keep
                                          and (i["type"] == "plain" or i["notstarted"]))]
    counts = agent_counts(launch_records(top), board.now, finished_tasks(main))
    entries = []
    for i in infos:
        if i["type"] == "run":
            stage, k, m = i["stage"]
            word = ZH_STAGE[stage] if zh else stage
            if k is not None:
                word += " %d/%d" % (k, m)
            body = i["bar"][:BAR_CELLS] + " " + word + ("" if i["done"] == "-" else " · " + i["done"])
        else:
            body = i["text"]
        n = counts.get(i["name"], 0)
        if n:
            body += agent_mark(lang, n)
        entries.append((i["name"], body))
    words = STATUS[lang]
    head = []
    stuck = "" if own else not_resumed_line(board)
    if not own:
        if stuck:
            head.append(fit_cut(stuck, width))
        elif board.w_on and board.unconfirmed_names and board.w_live:
            head.append(fit_cut(WARN_NAMES[lang] % ", ".join(board.unconfirmed_names), width))
        else:
            warn = watch_status_line(board)
            if warn:
                head.append(warn)
    if not entries and not own and not stuck:
        return ""
    cells = wide_layout(entries, head, STATUS_LINES - len(head), width, lang)
    return "\n".join(head + cells)


def fit_cut(text, cols):
    """text cut to at most cols display columns, "…" at the cut."""
    return text if display_width(text) <= cols else fit(text, cols).rstrip()


def statusline_text(stdin_text, width=None):
    """The status line: todo rows only, the board's order: a run with a stage (name, bar, stage, done by), a wait on
    the owner or on others; queue, hold and not started rows fold into "+N tasks"; at most 5 lines in all;
    "" for none. width (columns, None or 0 = unknown): the wide layout of statusline-wide, up to 3 columns, every
    open task, top down, no count line."""
    folder = None
    try:
        data = json.loads(stdin_text)
        if isinstance(data, dict):
            ws = data.get("workspace")
            for v in ((ws or {}).get("current_dir") if isinstance(ws, dict) else None, data.get("cwd")):
                if isinstance(v, str) and v and os.path.isdir(v):
                    folder = v
                    break
    except ValueError:
        pass
    folder = folder or os.getcwd()
    top = git_out(folder, "rev-parse", "--show-toplevel").strip()
    main = next((l[9:] for l in git_out(folder, "worktree", "list", "--porcelain").splitlines()
                 if l.startswith("worktree ")), "")
    if not top or not main or not os.path.isfile(os.path.join(main, "agent_todo.txt")):
        return ""
    lang = "zh" if conf_get("language", "en") == "zh" else "en"
    own = os.path.realpath(top) != os.path.realpath(main)
    args = argparse.Namespace(root=main, state_dir=top, cwd=folder, now=clock_now(), lang=lang, host="-",
                              self_mode=own)
    board = build(args, records=False, deploy=False)
    read_running(board, launch_records(top), main)
    if width:
        return wide_status(board, args, main, top, own, width)
    zh = lang == "zh"
    lines = []
    for _, cells, info in sorted(board.rows, key=lambda r: r[0]):
        if info is None or info["type"] in ("plain", "helper"):
            continue
        if info["type"] in ("wait", "short"):
            lines.append((info["type"], info["name"], info["text"]))
        else:
            stage, i, m = info["stage"]
            word = ZH_STAGE[stage] if zh else stage
            if i is not None:
                word += " %d/%d" % (i, m)
            lines.append(("run", info["name"], word, info["bar"], info["done"]))
    warn = "" if own else watch_status_line(board)
    room = STATUS_LINES - (1 if warn else 0)
    cands = lines
    shown = cands if len(cands) <= room else cands[:room - 1]
    counts = agent_counts(launch_records(top), parse_time(args.now), finished_tasks(main))

    def tail(name):
        n = counts.get(name, 0)
        return agent_mark(lang, n) if n else ""

    wide = max([display_width(l[2]) for l in shown if l[0] == "run"] or [0])
    out = []
    for l in shown:
        if l[0] == "run":
            _, name, word, bar, done = l
            row = "  ".join([fit(name, NAME_COLS), bar, word + " " * (wide - display_width(word))])
            if done != "-":
                row += "  " + done
        else:
            row = fit(l[1], NAME_COLS) + "  " + l[2]
        out.append(row.rstrip() + tail(l[1]))
    rest = len(cands) - len(shown)
    if rest:
        out.append(fold_text(lang, rest))
    if warn:
        out.insert(0, warn)
    return "\n".join(out)


def statusline():
    try:
        try:
            text = "" if sys.stdin.isatty() else sys.stdin.read()
        except (OSError, ValueError):
            text = ""
        line = statusline_text(text, terminal_width())
        if line:
            sys.stdout.write(line + "\n")
    except Exception:
        pass
    return 0


def main():
    if "--statusline" in sys.argv[1:]:
        sys.exit(statusline())
    p = argparse.ArgumentParser(prog="agent_board.py")
    p.add_argument("--root", required=True)
    p.add_argument("--state-dir", required=True)
    p.add_argument("--cwd", required=True)
    p.add_argument("--now", required=True)
    p.add_argument("--lang", default="en")
    p.add_argument("--host", default="-")
    p.add_argument("--self", dest="self_mode", action="store_true")
    p.add_argument("--full", action="store_true")
    p.add_argument("--watch", type=int, default=None, metavar="SEC")
    p.add_argument("--eta", default=None, metavar="NAME")
    p.add_argument("--wait", type=int, default=0, metavar="MIN")
    p.add_argument("--work-of", default=None, metavar="NAME")
    p.add_argument("--p50-of", default=None, metavar="NAME")
    args = p.parse_args()
    if args.p50_of is not None:
        sys.exit(p50_mode(args, args.p50_of))
    if args.work_of is not None:
        sys.exit(work_mode(args, args.work_of))
    if args.eta is not None:
        sys.exit(eta_mode(args, args.eta, max(0, args.wait)))
    if args.watch is not None:
        if args.watch < 1:
            p.error("--watch takes a whole number of seconds from 1")
        sys.exit(watch(args, args.watch))
    sys.stdout.write(build(args, children=True).render())


if __name__ == "__main__":
    main()
