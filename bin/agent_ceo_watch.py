#!/usr/bin/env python3
"""agent_ceo_watch.py - the CEO watch: a plain background loop, no LLM call per check. Python 3.9, standard library.

    agent-ceo-watch.sh [--once]

The CEO runs it with Bash run_in_background; it wakes the CEO only by EXITING on the first new event, with one line
per event. After handling the event the CEO runs it again. Every sweep (setting ceo_watch_min, default 5, 0 = off):
one `orca terminal list` plus one `orca terminal read --screen` per pane of the ceo_repos repos (read in parallel,
all inside this one process), the agent files (agent_state.txt, agent_todo.txt, <git dir>/agent_ask.txt) and the
manager locks. READ ONLY: it never sends to a pane and never writes into a repo. Its only file is the seen-file
$HOME/.auto-pipeline/ceo_watch_seen.json.

Events (EVENT <repo> <pane handle> <kind>: <what was seen>)
    PROMPT      a permission prompt or a question is waiting in a pane
    QUESTION    the repo's open question store (<git dir>/agent_ask.txt) has an open row not seen before
    UNSHOWN     an open question older than ceo_question_unshown_min (30) minutes that no CEO reply ever carried as its
                `[repo] n.` item (ceo_shown.json, written by the CEO Stop hook): the owner has not been shown it; run
                agent-file.sh decide and paste it. Fires again, at most once per 60 min, while it is still not shown
    MANAGER     the main manager's lock names a dead pid, or its pane dropped to the shell
    NO-REPORT   a helper pane dropped to the shell (or exited) and its agent_state.txt has no DONE / report line
    SILENT      a pane with open work printed nothing for more than ceo_watch_silent_min minutes
    ORCA        orca terminal list failed

Dedupe: the seen-file holds one entry per event kind and pane (QUESTION: per row), with a signature of what was
seen; an event fires again only when the signature changes, or after it cleared and came back.
The lock file ~/.auto-pipeline/ceo_watch.lock holds the CEO identity of the running watch (session, pid, pid start): one watch per CEO; it stops within a slice (10 s) when the CEO changes, and a run for a new CEO waits for that and takes the lock.
Exit 0 always. No live CEO, or ceo_watch_min = 0: one line and exit at once. --once: one sweep (tests), no sleep.
"""

import concurrent.futures
import hashlib
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import agent_conf                    # noqa: E402
import agent_ceo                     # noqa: E402
import agent_ceo_registry as reg     # noqa: E402

PROMPT = re.compile(r"Do you want|^\s*[❯>]?\s*1\. Yes|\(y/n\)|\[y/N\]|\[Y/n\]|Esc to cancel|Enter to confirm")
SHELL_END = re.compile(r"[%$#]\s*$")
TUI = ("❯", "⏵", "? for shortcuts", "esc to interrupt", "ctrl+o", "bypass permissions", "auto mode")
WAKE = re.compile(r"^(\[[^\]]*\] )?(DONE (PASS|FAIL)|DESIGN DONE|DESIGN CANCELLED|CLOSE CASE)")
OPEN_Q = re.compile(r"^Q(\d+) \| open \| ")
PARALLEL = 8
UNSHOWN_AGAIN_MIN = 60
KEEP_LINES = 25
NEAR_BOTTOM = 12
MAX_LINES = 20
PANE_KINDS = ("PROMPT", "NO-REPORT", "SILENT", "MANAGER")


def seen_path():
    return os.path.join(os.path.expanduser("~"), ".auto-pipeline", "ceo_watch_seen.json")


def load_seen():
    try:
        with open(seen_path(), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_seen(data):
    path = seen_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, sort_keys=True)
        os.replace(tmp, path)
    except OSError:
        pass


def lock_path():
    return os.path.join(os.path.expanduser("~"), ".auto-pipeline", "ceo_watch.lock")


def ident(info):
    """Who a watch belongs to: the registered CEO's session, pid and pid start."""
    return {"session": info.get("session"), "pid": info.get("pid"), "pid_start": info.get("pid_start")}


def lock_owner():
    try:
        with open(lock_path(), encoding="utf-8") as fh:
            data = json.loads(fh.read())
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def take_lock(mine, wait_s):
    """(lock file, "") when this run holds the lock (its CEO identity written into it);
    (None, "same") when a watch of this same CEO holds it; (None, "other") when another one still holds it after WAIT_S.
    A watch of another or dead CEO exits within one slice, so this run waits for it and then takes over."""
    import fcntl
    try:
        os.makedirs(os.path.dirname(lock_path()), exist_ok=True)
        fh = open(lock_path(), "a+")
    except OSError:
        return open(os.devnull, "w"), ""         # cannot lock: run anyway, never block the watch
    end = time.time() + wait_s
    while True:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fh.seek(0)
            fh.truncate()
            fh.write(json.dumps(mine))
            fh.flush()
            return fh, ""
        except BlockingIOError:
            if lock_owner() == mine:
                fh.close()
                return None, "same"
            if time.time() >= end:
                fh.close()
                return None, "other"
            time.sleep(0.2)


def slice_s():
    try:
        return float(os.environ.get("AGENT_CEO_WATCH_SLICE_S", "10"))
    except ValueError:
        return 10.0


def sig(*parts):
    return hashlib.md5("\x1f".join(parts).encode("utf-8", "replace")).hexdigest()[:12]


def one_line(text, cap=160):
    return " ".join(str(text).split())[:cap]


def lines_of(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read().splitlines()
    except OSError:
        return []


def orca_json(*args):
    """The parsed JSON of one orca call, or (None, why)."""
    try:
        run = subprocess.run(["orca"] + list(args) + ["--json"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             universal_newlines=True, timeout=30)
        data = json.loads(run.stdout)
        if isinstance(data, dict) and data.get("ok") is not False and isinstance(data.get("result"), dict):
            return data["result"], ""
        err = data.get("error") if isinstance(data, dict) else None
        return None, one_line((err or {}).get("message") if isinstance(err, dict) else err or run.stderr or "no result", 120)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return None, one_line(exc.__class__.__name__ + " " + str(exc), 120)


def worktrees_of(repo):
    """The repo's worktree paths (real), the repo first. One git call; a failure leaves the repo alone."""
    out = [repo]
    try:
        run = subprocess.run(["git", "-C", repo, "worktree", "list", "--porcelain"], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, universal_newlines=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return out
    for line in run.stdout.splitlines() if run.returncode == 0 else []:
        if line.startswith("worktree "):
            p = os.path.realpath(line[9:].strip())
            if p not in out:
                out.append(p)
    return out


def gitdir_of(repo):
    dot = os.path.join(repo, ".git")
    if os.path.isdir(dot):
        return dot
    import agent_watchfile as wf
    return wf.git_common_dir(repo)


def tail_of(res):
    t = ((res or {}).get("terminal") or {})
    tail = t.get("tail") if isinstance(t.get("tail"), list) else []
    return [str(x) for x in tail if str(x).strip()][-KEEP_LINES:], t.get("status") or ""


def at_shell(tail, status):
    """The pane's program is gone: exited, or the last line is a shell prompt and no claude screen above it."""
    if status == "exited":
        return True
    if not tail or not SHELL_END.search(tail[-1].rstrip()):
        return False
    return not any(m in l for l in tail[-8:] for m in TUI)


def prompt_seen(tail):
    """A prompt only counts near the bottom of the screen; its signature is the match window, never the lines
    below it (a statusline or spinner that changes must not make the same prompt a new event)."""
    low = max(0, len(tail) - NEAR_BOTTOM)
    for i in range(len(tail) - 1, low - 1, -1):
        if PROMPT.search(tail[i]):
            ctx = tail[max(0, i - 3):i + 4]
            return one_line(" / ".join(x.strip() for x in ctx if x.strip()), 160), sig(*ctx)
    return None


def helper_open(path):
    """A helper's worktree has an agent_state.txt with no DONE / report line (no file: nothing to report)."""
    lines = lines_of(os.path.join(path, "agent_state.txt"))
    return bool(lines) and not any(WAKE.match(l) for l in lines)


def manager_open(repo):
    return any(l.strip() and not l.lstrip().startswith("#") and " | waiting " not in l
               for l in lines_of(os.path.join(repo, "agent_todo.txt")))


def question_events(repo, name, active, ceo_session):
    gd = gitdir_of(repo)
    for line in lines_of(os.path.join(gd, "agent_ask.txt")) if gd else []:
        if not OPEN_Q.match(line):
            continue
        f = line.split(" | ")
        text = f[3] if len(f) > 3 else ""
        sets = [x[4:] for x in f[5:] if x.startswith("set ")]
        if ceo_session and ceo_session in [x[4:] for x in f[5:] if x.startswith("via ")]:
            continue            # already sent to the live CEO
        key = "QUESTION|%s|%s|%s" % (repo, sets[0] if sets else "", sig(f[0], text))
        active[key] = (sig(text), "-", name, "QUESTION", "%s asked the owner: %s" % (f[0], one_line(text, 140)))


def unshown_events(repo, name, active, now_s):
    """ceo-question-store: an open `ask` row older than ceo_question_unshown_min that a CEO decide never printed."""
    limit = agent_conf.get("ceo_question_unshown_min")
    try:
        rows = agent_ceo.ask_of(name, repo)
    except Exception:
        return
    shown = agent_ceo.shown_ids()
    seen = load_seen()
    for q in rows:
        try:
            made = time.mktime(time.strptime(q["created"], "%Y-%m-%d %H:%M"))
        except (ValueError, OverflowError):
            continue
        age = (now_s - made) / 60.0
        if age > limit and q["id"] not in shown:
            key = "UNSHOWN|%s|%s" % (repo, q["id"])
            before = str(seen.get(key) or "")
            head, _sep, fired = before.partition("#")
            # the signature carries the time it last fired: the same signature = no event; it changes only after 60 min,
            # so a question that is still not shown comes back at most once per 60 min
            if head == q["id"] and fired.isdigit() and now_s - int(fired) < UNSHOWN_AGAIN_MIN * 60:
                signature = before
            else:
                signature = "%s#%d" % (q["id"], int(now_s))
            active[key] = (signature, "-", name, "UNSHOWN",
                "Q%d open %d min and never shown to the owner (run agent-file.sh decide): %s" % (q["num"], age, one_line(q["title"], 120)))


def manager_dead_event(repo, name, active):
    gd = gitdir_of(repo)
    lock = os.path.join(gd, "agent_main.lock") if gd else ""
    if lock and agent_ceo.manager_of(gd) == "dead":
        word = (lines_of(lock) or [""])[0].split()
        pid = word[0] if word else "?"
        active["MANAGER|%s|lock" % repo] = (pid, "-", name, "MANAGER", "main manager is dead (lock pid %s)" % pid)


def pane_events(t, repo, main_path, tail, status, now_ms, silent_min, active):
    handle, title = t.get("handle") or "?", t.get("title") or "?"
    name = os.path.basename(repo)
    wt = os.path.realpath(t.get("worktreePath") or "")
    is_manager = wt == main_path and "Manager" in title
    hit = prompt_seen(tail)
    if hit:
        active["PROMPT|%s|%s" % (repo, handle)] = (hit[1], handle, name, "PROMPT", "%s: %s" % (title, hit[0]))
    if at_shell(tail, status):
        shown = one_line(tail[-1] if tail else "exited", 80)
        if is_manager:
            active["MANAGER|%s|%s" % (repo, handle)] = (sig(shown), handle, name, "MANAGER",
                                                       "%s dropped to the shell: %s" % (title, shown))
        elif wt != main_path and helper_open(wt):
            active["NO-REPORT|%s|%s" % (repo, handle)] = (sig(shown), handle, name, "NO-REPORT",
                                                         "%s finished with no report in agent_state.txt: %s" % (title, shown))
        return
    last = t.get("lastOutputAt")
    if isinstance(last, (int, float)) and not hit and (now_ms - last) / 60000.0 > silent_min:
        work = manager_open(repo) if is_manager else (wt != main_path and helper_open(wt))
        if work:
            active["SILENT|%s|%s" % (repo, handle)] = (str(int(last)), handle, name, "SILENT",
                                                      "%s silent %d min with open work" % (title, (now_ms - last) / 60000))


def sweep(root, own_handle, silent_min, now_ms, ceo_session=""):
    """(active, unknown): active = {key: (signature, handle, repo name, kind, what)} of what is wrong right now;
    unknown = None, or "all" (orca list failed) or the set of handles whose read failed: their earlier keys carry on.
    One orca list, parallel reads; the file checks (questions, dead lock) always run."""
    active, unknown = {}, set()
    repos = [(n, p) for n, p, ok in agent_ceo.repo_paths(root) if ok]
    listing, why = orca_json("terminal", "list")
    if listing is None:
        active["ORCA|list"] = (why, "-", "-", "ORCA", "orca terminal list failed: " + why)
        unknown = "all"
    else:
        owner = {}                               # real worktree path -> repo path
        for _name, repo in repos:
            for w in worktrees_of(repo):
                owner.setdefault(w, repo)
        panes = []
        for t in listing.get("terminals") or []:
            if not isinstance(t, dict) or not t.get("handle") or t.get("handle") == own_handle:
                continue
            repo = owner.get(os.path.realpath(t.get("worktreePath") or ""))
            if repo:
                panes.append((t, repo))
        with concurrent.futures.ThreadPoolExecutor(max_workers=PARALLEL) as pool:
            reads = list(pool.map(lambda tr: orca_json("terminal", "read", "--terminal", tr[0]["handle"], "--screen"), panes))
        for (t, repo), (res, _why) in zip(panes, reads):
            if res is None:
                unknown.add(t["handle"])
                continue
            tail, status = tail_of(res)
            pane_events(t, repo, repo, tail, status, now_ms, silent_min, active)
    for name, repo in repos:
        question_events(repo, name, active, ceo_session)
        unshown_events(repo, name, active, now_ms / 1000.0)
        manager_dead_event(repo, name, active)
    return active, unknown


def carried(seen, unknown):
    """The earlier pane keys of panes that could not be read this sweep."""
    out = {}
    for key, value in seen.items():
        parts = key.split("|")
        if parts[0] in PANE_KINDS and len(parts) == 3 and parts[2] != "lock" and (unknown == "all" or parts[2] in unknown):
            out[key] = value
    return out


def fresh_events(active, seen):
    """(lines for the events that are new or changed, the new seen dict: only what is active now)."""
    out, new = [], {}
    for key in sorted(active):
        signature, handle, name, kind, what = active[key]
        new[key] = signature
        if seen.get(key) != signature:
            out.append("EVENT %s %s %s: %s" % (name, handle, kind, one_line(what, 200)))
    return out, new


def run_line():
    return os.path.join(HERE, "agent-ceo-watch.sh")


def main(argv):
    once = "--once" in argv
    first = reg.live_ceo()
    if not first:
        print("ceo-watch: no live CEO registered, not watching")
        return 0
    mine = ident(first)
    caller = reg.session_pid()                   # the caller's claude pid; None = not found, then the registry decides
    if caller is not None and str(caller) != str(first.get("pid")):
        print("ceo-watch: this chat is not the registered CEO; the watch does not start")
        return 0
    try:
        wait_s = float(os.environ.get("AGENT_CEO_WATCH_TAKEOVER_S", "30"))
    except ValueError:
        wait_s = 30.0
    lock, why = take_lock(mine, wait_s)
    if lock is None:
        if why == "same":
            print("ceo-watch: a watch is already running for you (this CEO), nothing to start")
        else:
            print("ceo-watch: another watch holds the lock (%s) and did not stop, this run exits; run it again in a minute" % lock_path())
        return 0
    own = os.environ.get("ORCA_TERMINAL_HANDLE", "")
    while True:
        minutes = agent_conf.get("ceo_watch_min")
        if not minutes:
            print("ceo-watch: off (setting ceo_watch_min = 0)")
            return 0
        info = reg.live_ceo()
        if not info or ident(info) != mine:
            print("ceo-watch: the CEO is gone or changed, this watch stops")
            return 0
        root = info.get("repo") or os.getcwd()
        active, unknown = sweep(root, own, agent_conf.get("ceo_watch_silent_min"), time.time() * 1000,
                                info.get("session") or "")
        seen = load_seen()
        events, new = fresh_events(active, seen)
        if unknown:
            for key, value in carried(seen, unknown).items():
                new.setdefault(key, value)
        save_seen(new)
        if events:
            if len(events) > MAX_LINES:
                events = events[:MAX_LINES] + ["+%d more events (recorded as seen, not listed)" % (len(events) - MAX_LINES)]
            print("\n".join(events))
            print("NEXT: handle these, then run again with Bash run_in_background: %s" % run_line())
            return 0
        if once:
            print("ceo-watch: no new event")
            return 0
        end = time.time() + float(minutes) * 60
        while time.time() < end:                 # sleep in slices: a changed CEO stops this watch within one slice
            time.sleep(min(slice_s(), max(0.0, end - time.time())))
            now = reg.live_ceo()
            if not now or ident(now) != mine:
                break


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
