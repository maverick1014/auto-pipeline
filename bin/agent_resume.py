#!/usr/bin/env python3
"""agent_resume.py - did the session go on after an auto clear or a compaction? (resume-reliable)
Python 3.9, standard library only. The logic behind agent-resume-check.sh and the one builder of the continue text.

    agent_resume.py run <handle> <session id> --after clear|compact [--spawned] [--cont] [--why TEXT]
                    --state <agent_state.txt> --gitdir <git dir> --root <main repo> --plugin <plugin root>
                    [--pidfile <file>]
    agent_resume.py text [--spawned] --plugin <plugin root>        prints the continue text

run: with --cont it first waits for an idle pane with an empty input box and types the continue text. Then it samples the
pane and agent_state.txt every AGENT_RESUME_SAMPLE_S (30) for AGENT_RESUME_WINDOW_S (300). Resumed: a running turn next
to the input box or a running background agent (a background shell or monitor alone is not), new screen text above the
box or a new state line; a main manager (no --spawned) also needs a live watch. Not resumed: the continue text once more
(only into an empty box of an idle pane) and a second window; then ONE line
"QUESTION: RESUME FAILED after <kind>: <reason> | <date>" and one macOS notification. A session that waits (a report, an
open question) is never pushed; an open owner question of a main manager counts only when the session moved after the
clear (it went on and asked): a session with no activity since the clear is pushed and, still idle, reported.
A human who typed within clear_quiet_min minutes (agent-owner-order.sh human-quiet; unknown = quiet, 0 = off) is not
interrupted: before the second send it types and writes nothing and keeps sampling until quiet. Not with --cont, whose
caller gates.
While the auto clear waiter of this session is alive (<git dir>/agent_autoclear_<sid> names a running agent-autoclear.sh)
the check types nothing, --cont too. Before the second send, after the human wait, it samples for one more window:
movement is resumed, a waiter that ends leaves the send to the check, one still alive is RESUME FAILED.
After that line it looks once per window, AGENT_RESUME_LATE_LOOKS times (288, 0 = none), and types nothing: a session
that moves gets "ANSWER: RESUME OK after <kind>", so the question does not stay open. It stops silently when the question
was answered (ANSWER:, ACK, TELL), a later question of the session is open, or the pid file names another process.
A handle "terminal:<window id>:<tty>" is a Terminal.app window: agent-runtime.sh read|type <id> <tty>, no orca call; one
without a valid tty is refused (exit 2). Another tab in front there is an unreadable pane ("tab changed"). Such a window stays
open as a shell when its session ends: with AGENT_SESSION_PID set and that process gone, nothing is typed or written.
It ends by itself when the git dir is gone. AGENT_RESUME_OFF=1: does nothing.
"""

import argparse
import collections
import json
import math
import os
import re
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

MARK = "\u276f"
RULE = "\u2500"
NOT_MOVEMENT = ("AUTO CLEAR", "RESUME", "CONTEXT", "QUESTION: RESUME", "ANSWER: RESUME")
TERMINAL_HANDLE = re.compile(r"terminal:([0-9]+):(ttys[0-9]+)")
STILL_WAITING = "the auto clear is still waiting"
# a background AGENT still works (the two agent forms of agent_watch.shells_running; a shell or monitor is not one)
AGENT_RUNNING = (re.compile(r"Waiting for \d+ background agents? to finish"),
                 re.compile(r"(?m)^ +[\u25ef\u25d0\u25d1\u25d2\u25d3\u2800-\u28ff] +\S.*\b\d+s\b"))


# ---------------------------------------------------------------- the continue text

def _version(text):
    parts = str(text).strip().split(".")
    if not all(p.isdigit() for p in parts):
        return None
    nums = [int(p) for p in parts]
    while nums and nums[-1] == 0:
        nums.pop()
    return tuple(nums)


def _running_version(plugin):
    """The version of the running copy: its folder name, else its plugin.json; None when neither says."""
    found = _version(os.path.basename(os.path.normpath(plugin)))
    if found is not None:
        return found
    try:
        with open(os.path.join(plugin, ".claude-plugin", "plugin.json"), encoding="utf-8") as fh:
            return _version(json.load(fh).get("version", ""))
    except (OSError, ValueError, AttributeError):
        return None


def current_root(plugin):
    """The newest installed plugin root (agent-version.sh newest) when newer than the running copy, else `plugin`."""
    try:
        out = subprocess.run([os.path.join(plugin, "bin", "agent-version.sh"), "newest"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return plugin
    newest, _, root = out.stdout.strip().partition("\t")
    found = _version(newest)
    if found is None or not root:
        return plugin
    running = _running_version(plugin)
    return root if running is None or found > running else plugin


def continue_text(plugin, spawned):
    text = "CLEARED: continue from agent_state.txt (S8)."
    if not spawned:
        # watch-rearm: a main manager's watch from before the clear cannot wake the new context reliably
        text += (" Hard step: restart the watch now with Bash run_in_background: %s/bin/agent-watch.sh --all "
                 "(never start it with &)." % current_root(plugin))
    return text


# ---------------------------------------------------------------- movement

def split_screen(screen):
    """(the lines above the input box, the box and everything under it). No box: all of it is above."""
    last = None
    for i, line in enumerate(screen):
        if line.startswith(MARK):
            last = i
    if last is None or last == 0 or not screen[last - 1].startswith(RULE):
        return list(screen), []
    return screen[:last - 1], screen[last - 1:]


def _plain(line):
    return " ".join(line.strip().lstrip(MARK + ">").split())


def new_screen_lines(before, after, echo=""):
    """Lines above the box that were not there before. `echo` = a text we typed: its own lines are no movement."""
    old = collections.Counter(_plain(l) for l in split_screen(before)[0])
    now = collections.Counter(_plain(l) for l in split_screen(after)[0])
    typed = " ".join(echo.split())
    return [l for l in (now - old) if l and not (typed and l in typed)]


def new_state_lines(before, after):
    added = collections.Counter(after) - collections.Counter(before)
    return [l for l in added if l.strip() and not l.startswith(NOT_MOVEMENT)]


def moved(before, after, echo=""):
    """True for new screen text above the input box, or a new state line that is not the guards' own."""
    return bool(new_screen_lines(before["screen"], after["screen"], echo)
                or new_state_lines(before["state"], after["state"]))


def turn_running(screen):
    above, below = split_screen(screen)
    # only next to the box: the words "esc to interrupt" further up are talk, not a running turn
    near = [l for l in above if l.strip()][-5:] + below
    return any("esc to interrupt" in l for l in near)


def busy(screen):
    """The session goes on: a running turn, or a running background agent."""
    if not screen:
        return False
    text = "\n".join(screen)
    return turn_running(screen) or any(form.search(text) for form in AGENT_RUNNING)


def question_stands(lines, question=None):
    """True while a RESUME FAILED question (`question`, else the newest one) may still be answered by us: it is there,
    no ANSWER:, ACK or TELL follows it, and the session asked nothing of its own since (our ANSWER would close that)."""
    import agent_watch
    found = None
    for i, line in enumerate(lines):
        if line == question if question else line.startswith("QUESTION: RESUME FAILED"):
            found = i
    if found is None:
        return False
    for line in lines[found + 1:]:
        if agent_watch.ANSWER.match(line) or agent_watch.TELL_LINE.match(line):
            return False
        if agent_watch.OPEN_WAKE.match(line) and "QUESTION: RESUME" not in line:
            return False
    return True


# ---------------------------------------------------------------- pane, state, clock

def _number(name, default, floor):
    try:
        value = float(os.environ.get(name, ""))
    except ValueError:
        return default
    return value if math.isfinite(value) and value >= floor else default


def now_text():
    return os.environ.get("AGENT_FAKE_NOW") or time.strftime("%Y-%m-%d %H:%M")


def one_line(text):
    return " ".join(str(text).replace("|", "/").split())[:200]


def orca(*args, timeout=60):
    """(rc, the parsed JSON answer or None, raw text)."""
    try:
        out = subprocess.run(["orca"] + list(args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, universal_newlines=True, errors="replace", timeout=timeout)
    except (OSError, subprocess.SubprocessError) as err:
        return 1, None, type(err).__name__
    try:
        data = json.loads(out.stdout)
    except ValueError:
        data = None
    return out.returncode, data if isinstance(data, dict) else None, out.stdout


def terminal_runtime(*args):
    """(rc, stdout, the last error line) of agent-runtime.sh for a Terminal.app window."""
    try:
        out = subprocess.run([os.path.join(HERE, "agent-runtime.sh")] + list(args), stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
                             errors="replace", timeout=60, env=dict(os.environ, AGENT_RUNTIME="terminal"))
    except (OSError, subprocess.SubprocessError) as err:
        return 1, "", type(err).__name__
    if "(1003)" in out.stderr:     # mapped here: the cut below would lose the words behind osascript's own prefix
        return out.returncode or 1, "", "tab changed"
    errors = out.stderr.strip().splitlines()
    return out.returncode, out.stdout, one_line(errors[-1] if errors else "exit %d" % out.returncode)[:60]


def error_code(data, raw):
    err = data.get("error") if data else None
    code = err.get("code") if isinstance(err, dict) else err
    if not code:
        code = (raw.strip().splitlines() or ["error"])[0]
    return one_line(code)[:60]


class Pane:
    """One read of the pane: screen lines, or the code of why it could not be read."""

    def __init__(self, handle):
        window = TERMINAL_HANDLE.fullmatch(handle)
        if window:
            self.read_window(*window.groups())
            return
        rc, data, raw = orca("terminal", "read", "--terminal", handle, "--screen", "--json")
        self.screen, self.term, self.error = None, {}, ""
        try:
            term = data["result"]["terminal"]
            tail = term["tail"]
            if isinstance(tail, str):
                tail = tail.split("\n")
            if rc or data.get("ok") is False or not isinstance(tail, list):
                raise ValueError
            self.screen, self.term = [str(l) for l in tail], term
        except (KeyError, TypeError, ValueError):
            self.error = error_code(data, raw)

    def read_window(self, window, tty):
        """Plain text lines: the screen, with no draft field."""
        rc, out, error = terminal_runtime("read", window, tty)
        self.screen, self.term, self.error = None, {"source": "screen"}, ""
        if rc:
            self.error = error
            return
        lines = out.split("\n")
        while lines and not lines[-1].strip():
            lines.pop()
        self.screen = lines

    def blocked(self):
        """Why nothing may be typed: "" only for an idle pane with an empty input box (the rule of agent-reload.sh)."""
        if self.screen is None:
            return "the pane cannot be read: %s" % self.error
        if turn_running(self.screen):     # a background shell alone leaves the prompt free to type into
            return "the pane is busy"
        if self.term.get("source") != "screen":
            return "the pane cannot be read: no screen text"
        if self.term.get("draft") not in (None, ""):
            return "the input box is not empty"
        marks = [i for i, l in enumerate(self.screen) if l.startswith(MARK)]
        if not marks:
            return "no input box"
        i = marks[-1]
        if (i == 0 or i + 1 >= len(self.screen) or not self.screen[i - 1].startswith(RULE)
                or not self.screen[i + 1].startswith(RULE) or self.screen[i][1:].replace("\u00a0", " ").strip()):
            return "the input box is not empty"
        return ""


class Check:
    def __init__(self, opts):
        self.o = opts
        self.window = _number("AGENT_RESUME_WINDOW_S", 300.0, 0.0)
        self.sample = max(0.05, _number("AGENT_RESUME_SAMPLE_S", 30.0, 0.0))
        self.late_looks = int(_number("AGENT_RESUME_LATE_LOOKS", 288, 0.0))
        self.base_state = None     # the state lines when the check started (the clear is just behind them)
        self.went_on = False       # a sample saw the session move (a running turn, new screen text, a new state line)
        self.failed = None     # (the question line, screen, state, the text we typed) once the check failed

    def sleep(self):
        time.sleep(self.sample)
        if not os.path.isdir(self.o.gitdir):
            sys.exit(0)

    def state(self):
        try:
            with open(self.o.state, encoding="utf-8", errors="replace") as fh:
                return fh.read().splitlines()
        except OSError:
            return []

    def add(self, text):
        """One dated line, never glued onto an unfinished last line (the add() of agent-autoclear.sh); returns it."""
        line = "%s | %s" % (text, now_text())
        if not os.path.isdir(self.o.gitdir):
            return line
        try:
            with open(self.o.state, "a+b") as fh:
                fh.seek(0, os.SEEK_END)
                lead = b""
                if fh.tell():
                    fh.seek(-1, os.SEEK_END)
                    lead = b"" if fh.read(1) == b"\n" else b"\n"
                fh.write(lead + (line + "\n").encode("utf-8", "replace"))
        except OSError as err:
            sys.stderr.write("resume check: cannot write %s: %s\n" % (self.o.state, err))
        return line

    def waits(self):
        """True for a session that waits for someone: a report or a question; for a main manager also an open owner
        question, but only when the session went on since the clear (it moved, then asked): an open owner question does
        not excuse a session that never came back. Its own RESUME FAILED line is no such question."""
        import agent_watch
        lines = [l for l in self.state() if "QUESTION: RESUME" not in l[:80]]
        if agent_watch.scan_state("\n".join(lines) + "\n")[3] > 0:
            return True
        if self.o.spawned or not self.moved_since_start():
            return False
        import agent_context
        return bool(agent_context.question_open(os.path.join(self.o.gitdir, "agent_ask.txt"), self.o.sid, self.o.root))

    def moved_since_start(self):
        """True once the session moved after the check started: a sample saw it, or a new state line is there."""
        return self.went_on or (self.base_state is not None and bool(new_state_lines(self.base_state, self.state())))

    def watch_live(self):
        if self.o.spawned:
            return True
        import agent_watchfile
        return agent_watchfile.live(agent_watchfile.read_status(self.o.root))

    def end_if_ended(self):
        """A Terminal.app window whose session process is gone: end silently (a shell would run what we type)."""
        if self.ended():
            sys.exit(0)

    def ended(self):
        pid = os.environ.get("AGENT_SESSION_PID", "").strip()
        if not TERMINAL_HANDLE.fullmatch(self.o.handle) or not pid.isdigit() or int(pid) <= 0:
            return False
        import agent_watchfile
        return not agent_watchfile.pid_alive(int(pid))

    def human_typed(self):
        """True only when the transcript says a human typed within clear_quiet_min minutes."""
        def run(*args):
            return subprocess.run(list(args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, universal_newlines=True, timeout=60)
        try:
            value = run(sys.executable, os.path.join(HERE, "agent_conf.py"), "get", "clear_quiet_min").stdout
            value = value.split(" (from ")[0].strip()
            minutes = int(value) if value.isdigit() else 30
            if minutes <= 0:
                return False
            return run(os.path.join(HERE, "agent-owner-order.sh"), "human-quiet", "--session", self.o.sid,
                       "--minutes", str(minutes), "--repo", self.o.root).returncode == 1
        except (OSError, subprocess.SubprocessError):
            return False

    def waiter_alive(self):
        """The auto clear waiter of this session runs: its pid lives and is agent-autoclear.sh, not a reused pid."""
        try:
            with open(os.path.join(self.o.gitdir, "agent_autoclear_%s" % self.o.sid)) as fh:
                pid = fh.read().split()[0]
            if not pid.isdigit() or int(pid) <= 0:
                return False
            out = subprocess.run(["ps", "-o", "args=", "-p", pid], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, universal_newlines=True, errors="replace", timeout=10)
        except (OSError, IndexError, subprocess.SubprocessError):
            return False
        return "agent-autoclear.sh" in out.stdout

    def look(self, before, echo):
        """One sample against `before`: (the pane, did the session move)."""
        pane = Pane(self.o.handle)
        state = self.state()
        if pane.screen is None:
            seen = bool(new_state_lines(before["state"], state))
        else:
            if before["screen"] is None:
                before["screen"] = pane.screen
            seen = busy(pane.screen) or moved(before, {"screen": pane.screen, "state": state}, echo)
        self.went_on = self.went_on or seen
        return pane, seen

    def before_resend(self, before, echo, pane):
        """Wait for a quiet human, then for a live auto clear: (resumed, the last pane read, why nothing is typed)."""
        resumed, pane = self.hold_for_human(before, echo, pane)
        if resumed or not self.waiter_alive():
            return resumed, pane, ""
        end = time.monotonic() + self.window
        while True:
            self.sleep()
            alive = self.waiter_alive()     # before the look: a sample after its end is still judged
            pane, seen = self.look(before, echo)
            if seen and self.watch_live():
                return True, pane, ""
            if not alive:
                resumed, pane = self.hold_for_human(before, echo, pane)
                return resumed, pane, ""
            if self.waits():
                return False, pane, ""
            if time.monotonic() >= end:
                return False, pane, STILL_WAITING

    def hold_for_human(self, before, echo, pane):
        """While a human typed lately: type nothing, keep sampling. (resumed, the last pane read)."""
        while self.human_typed():
            self.sleep()
            pane, seen = self.look(before, echo)
            if seen and self.watch_live():
                return True, pane
            if self.waits():
                break
        return False, pane

    def send(self, text):
        """"" when the text went out, else why not."""
        self.end_if_ended()
        if self.waiter_alive():     # one of us types, and it is the waiter
            return STILL_WAITING
        window = TERMINAL_HANDLE.fullmatch(self.o.handle)
        if window:     # no idle wait there: the caller saw no running turn and an empty box
            rc, _, error = terminal_runtime("type", window.group(1), window.group(2), text)
            return "the continue text could not be sent: %s" % error if rc else ""
        rc, data, raw = orca("terminal", "wait", "--terminal", self.o.handle, "--for", "tui-idle",
                             "--timeout-ms", "10000", "--json", timeout=30)
        wait = ((data or {}).get("result") or {}).get("wait") or {}
        if rc or (data or {}).get("ok") is False or wait.get("satisfied") is False:
            return "the pane is not idle: %s" % error_code(data, raw)
        rc, data, raw = orca("terminal", "send", "--terminal", self.o.handle, "--text", text, "--enter", "--json")
        if rc or (data or {}).get("ok") is False:
            return "the continue text could not be sent: %s" % error_code(data, raw)
        return ""

    def fail(self, reason, screen, echo):
        if not os.path.isdir(self.o.gitdir):
            return
        self.end_if_ended()
        if not self.watch_live():
            reason += ", the watch is not running"
        if self.o.why:
            reason += "; the auto clear failed: %s" % self.o.why
        reason = one_line(reason)
        line = self.add("QUESTION: RESUME FAILED after %s: %s" % (self.o.after, reason))
        self.failed = (line, screen, self.state(), echo)
        note = "RESUME FAILED after %s: %s" % (self.o.after, reason)
        note = note.replace("\\", "\\\\").replace('"', '\\"')
        try:
            subprocess.run(["osascript", "-e", 'display notification "%s" with title "auto-pipeline"' % note],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
        except (OSError, subprocess.SubprocessError):
            pass

    def watch(self, before, echo=""):
        """One window of samples against `before`: (resumed, the last pane read)."""
        end = time.monotonic() + self.window
        seen = False
        while True:
            self.sleep()
            pane, now = self.look(before, echo)
            seen = seen or now
            if seen and self.watch_live():
                return True, pane
            if time.monotonic() >= end:
                return False, pane

    def type_cont(self, state):
        """--cont: wait for the idle, empty box and type. Returns the baseline and the text, or None when done."""
        end = time.monotonic() + 2 * self.window
        while True:
            self.sleep()
            if self.waits():
                return None
            pane = Pane(self.o.handle)
            why = pane.blocked() or (STILL_WAITING if self.waiter_alive() else "")
            if not why:
                text = continue_text(self.o.plugin, self.o.spawned)
                why = self.send(text)
                if not why:
                    return {"screen": pane.screen, "state": state}, text
            if time.monotonic() >= end:
                # a pane that is still working went on without the text
                if not (why == "the pane is busy" and self.watch_live()):
                    self.fail("the continue text was not typed: %s" % why, pane.screen, "")
                return None

    def run(self):
        state = self.state()     # before anything else: a line written from here on is movement
        self.base_state = state
        if self.o.cont:
            typed = self.type_cont(state)
            if typed is None:
                return
            before, echo = typed
        else:
            # let the pane settle: the notices of the compaction itself are no movement
            self.sleep()
            pane = Pane(self.o.handle)
            before, echo = {"screen": pane.screen, "state": state}, ""
            if pane.screen is not None and busy(pane.screen) and self.watch_live():
                self.answer()
                return
        resumed, pane = self.watch(before, echo)
        held = ""
        if not resumed and not self.o.cont and not self.waits():
            resumed, pane, held = self.before_resend(before, echo, pane)
        if resumed:
            self.answer()
            return
        if self.waits():
            return
        none = "no movement in %s" % ("%g min" % (self.window / 60) if self.window >= 60 else "%g s" % self.window)
        why = held or pane.blocked()
        if not why:
            text = continue_text(self.o.plugin, self.o.spawned)
            state = self.state()
            why = self.send(text)
        if why:
            self.fail(why, pane.screen, echo)
            return
        self.add("RESUME RESENT after %s" % self.o.after)
        resumed, last = self.watch({"screen": pane.screen, "state": state}, text)
        if resumed:
            if not self.answer():
                self.add("RESUME OK after %s" % self.o.after)
        elif not self.waits():
            self.fail(none, last.screen or pane.screen, text)

    def answer(self):
        """The session went on: close an earlier check's RESUME FAILED question that is still open."""
        if not question_stands(self.state()):
            return False
        self.add("ANSWER: RESUME OK after %s" % self.o.after)
        return True

    def pid_words(self):
        """The words of the pid file: [pid] or [pid, "late"]."""
        try:
            with open(self.o.pidfile) as fh:
                return fh.read().split()
        except OSError:
            return []

    def mine(self):
        return not self.o.pidfile or self.pid_words()[:1] == [str(os.getpid())]

    def late(self):
        """After the question: look once per window, never type, until the session moves or the question is settled."""
        question, screen, state, echo = self.failed
        if not self.late_looks or not self.mine():
            return
        if self.o.pidfile:     # a new start of any kind replaces a check in this phase
            try:
                with open(self.o.pidfile, "w") as fh:
                    fh.write("%d late\n" % os.getpid())
            except OSError:
                return
        seen = False
        for _ in range(self.late_looks):
            end = time.monotonic() + max(self.window, self.sample)
            while time.monotonic() < end:
                self.sleep()
                if not self.mine() or self.ended():
                    return
            pane = Pane(self.o.handle)
            now = self.state()
            if not question_stands(now, question):
                return
            if pane.screen is None:
                seen = seen or bool(new_state_lines(state, now))
            else:
                if screen is None:
                    screen = pane.screen
                seen = seen or busy(pane.screen) or moved({"screen": screen, "state": state},
                                                          {"screen": pane.screen, "state": now}, echo)
            if seen and self.watch_live():
                self.add("ANSWER: RESUME OK after %s" % self.o.after)
                return


def main(argv):
    ap = argparse.ArgumentParser(prog="agent_resume.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("text")
    t.add_argument("--spawned", action="store_true")
    t.add_argument("--plugin", required=True)
    r = sub.add_parser("run")
    r.add_argument("handle")
    r.add_argument("sid")
    r.add_argument("--after", required=True, choices=("clear", "compact"))
    r.add_argument("--spawned", action="store_true")
    r.add_argument("--cont", action="store_true")
    r.add_argument("--why", default="")
    for name in ("--state", "--gitdir", "--root", "--plugin"):
        r.add_argument(name, required=True)
    r.add_argument("--pidfile", default="")
    opts = ap.parse_args(argv)
    if opts.cmd == "text":
        print(continue_text(opts.plugin, opts.spawned))
        return 0
    if opts.handle.startswith("terminal:") and not TERMINAL_HANDLE.fullmatch(opts.handle):
        sys.stderr.write("resume check: a Terminal handle is terminal:<window id>:<tty>: %s\n" % opts.handle)
        return 2
    if os.environ.get("AGENT_RESUME_OFF") == "1":
        return 0
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    signal.signal(signal.SIGHUP, lambda *_: sys.exit(129))
    check = Check(opts)
    try:
        check.run()
        if check.failed:
            check.late()
    finally:
        if opts.pidfile and check.mine():
            try:
                os.remove(opts.pidfile)
            except OSError:
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
