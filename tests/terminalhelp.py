"""Fake Terminal.app for the tests of the `terminal` runtime: stubs named osascript and ps, first on PATH.

No real window is ever opened, read, typed into or closed. The state is a folder per window, $TERM_STUB_DIR/win/<id>/:

    tty             the tty of tab 1 ("ttys904"); another name than the caller asks for = the tab changed (error 1003)
    ps              the processes on that tty, "<pid> <ppid> <comm>" lines; the row "claude" is the session
    above, box      a live screen: the text above the input box, and what stands in the box
    1..n            instead of above/box: read k prints frame min(k, n)
    reads           how many reads there were; ended_from: from that read on the claude row is gone from ps
    busy            that many calls answer "AppleEvent timed out" first
    hang            Terminal does not answer: a script with its own time limit gets error -1712, any other one waits
    drop            that many typed texts do not show on the screen
    typed           every typed text, one per line
    hook.sh         bash, run after each typed text
    command, title  what the launch gave to the window

A launch is answered as its script asks: "id of front window" gets the id in $TERM_STUB_DIR/front (else the new
window), a search by tty gets the window whose tab 1 has the new tty, else "none". $TERM_STUB_DIR/no_window: the new
session shows up in no window; tab2 (a window id): it is tab 2 of that window, so no tab 1 has its tty.

The app itself: $TERM_STUB_DIR/app holds Terminal's command line as `ps -o command=` shows it; empty = Terminal is closed;
no file = running, started with the tabbing argument, never quit (the default of the tests that do not care). Stubs
`open` (starts a closed Terminal: one default window with only a login shell, or $TERM_STUB_DIR/restore of them) and
`defaults` (files defaults_app and defaults_global; none = not set). $TERM_STUB_DIR/deaf: the started Terminal answers
no question about its windows; quit_stuck: a quit does not end it; slow: seconds that question takes.

A folder that is not there is a closed window (error -1728). launch_fail in $TERM_STUB_DIR: every launch fails.
ps answers for these ttys and pids only; every other question goes to the real ps. The fake pids are above the
highest real pid, and AGENT_RUNTIME_KILL is a stub too, so nothing real can be ended."""

import os
import shutil

APP = "/System/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal"
TABBED = APP + " -AppleWindowTabbingMode always"

OPEN = r'''#!/usr/bin/env python3
import fcntl, os, sys
D = os.environ["TERM_STUB_DIR"]
lock = open(os.path.join(D, "app.lock"), "w")
fcntl.flock(lock, fcntl.LOCK_EX)
with open(os.path.join(D, "log"), "a") as fh:
    fh.write("OPEN " + " ".join(sys.argv[1:]) + "\n----\n")
app = os.path.join(D, "app")
if os.path.exists(app) and not open(app).read():
    args = sys.argv[sys.argv.index("--args") + 1:] if "--args" in sys.argv else []
    with open(app, "w") as fh:
        fh.write(" ".join(["%s"] + args))
    restore = os.path.join(D, "restore")
    for n in range(int(open(restore).read()) if os.path.exists(restore) else 1):
        wid = str(700 + n)
        folder = os.path.join(D, "win", wid)
        os.makedirs(folder)
        for name, text in (("tty", "ttys" + wid), ("above", ""),
                           ("ps", "4%%s001 1 login\n4%%s002 4%%s001 -zsh\n" %% ((wid,) * 3))):
            with open(os.path.join(folder, name), "w") as fh:
                fh.write(text)
''' % APP

DEFAULTS = r'''#!/usr/bin/env python3
import os, sys
D = os.environ["TERM_STUB_DIR"]
with open(os.path.join(D, "log"), "a") as fh:
    fh.write("DEFAULTS " + " ".join(sys.argv[1:]) + "\n----\n")
if sys.argv[1] != "read":
    sys.exit(2)
path = os.path.join(D, "defaults_global" if sys.argv[2] == "-g" else "defaults_app")
if not os.path.exists(path):
    sys.exit(1)
print(open(path).read())
'''

OSASCRIPT = r'''#!/usr/bin/env python3
import fcntl, os, re, subprocess, sys, time
D = os.environ["TERM_STUB_DIR"]
W = os.path.join(D, "win")
a = sys.argv[1:]
text = "\n".join(a[i + 1] for i in range(len(a) - 1) if a[i] == "-e")
with open(os.path.join(D, "log"), "a") as fh:
    fh.write(text + "\n----\n")


def fail(msg):
    sys.stderr.write("0:0: execution error: %s\n" % msg)
    sys.exit(1)


def rd(path, default=""):
    try:
        with open(path) as fh:
            return fh.read()
    except OSError:
        return default


def wr(path, value, mode="w"):
    with open(path, mode) as fh:
        fh.write(value)


def count(path):
    n = int(rd(path).strip() or 0)
    if n > 0:
        wr(path, str(n - 1))
    return n > 0


def literal(m):
    return re.sub(r"\\(.)", r"\1", m.group(1))


def screen(folder):
    n = int(rd(os.path.join(folder, "reads")).strip() or 0) + 1
    wr(os.path.join(folder, "reads"), str(n))
    if n >= int(rd(os.path.join(folder, "ended_from")).strip() or 10 ** 9):
        rows = [l for l in rd(os.path.join(folder, "ps")).splitlines() if not l.endswith(" claude")]
        wr(os.path.join(folder, "ps"), "".join(l + "\n" for l in rows))
    frames = sorted(int(x) for x in os.listdir(folder) if x.isdigit())
    if frames:
        return rd(os.path.join(folder, str(min(n, frames[-1]))))
    rule = "\u2500" * 60
    return "%s\n%s\n\u276f %s\n%s\n  bypass permissions on\n" % (
        rd(os.path.join(folder, "above")), rule, rd(os.path.join(folder, "box")), rule)


app = os.path.join(D, "app")
if "count of tabs of window 1" in text:
    time.sleep(float(rd(os.path.join(D, "slow")) or 0))
lock = open(os.path.join(D, "app.lock"), "w")
fcntl.flock(lock, fcntl.LOCK_EX)
ids = sorted((x for x in os.listdir(W)), key=int)
if "then quit" in text:
    if os.path.exists(app) and not ids:
        if not os.path.exists(os.path.join(D, "quit_stuck")):
            wr(app, "")
        print("0")
    else:
        print(len(ids) or 1)
    sys.exit(0)
if "count of tabs of window 1" in text:
    if os.path.exists(os.path.join(D, "deaf")):
        fail("Terminal got an error: AppleEvent timed out. (-1712)")
    if len(ids) == 1:
        print("%s /dev/%s" % (ids[0], rd(os.path.join(W, ids[0], "tty")).strip()))
    else:
        print("windows %d" % len(ids))
    sys.exit(0)
if "set newTab to do script" in text and " in tab " in text:
    wid = re.search(r"window id (\d+)", text).group(1)
    folder = os.path.join(W, wid)
    want = re.search(r'"/dev/(ttys\d+)"', text).group(1)
    if rd(os.path.join(folder, "tty")).strip() != want:
        fail("tab changed (1003)")
    typed = re.search(r'do script "((?:[^"\\]|\\.)*)"', text)
    title = re.search(r'custom title of \w+ to "((?:[^"\\]|\\.)*)"', text)
    wr(os.path.join(folder, "command"), literal(typed), "a")
    wr(os.path.join(folder, "title"), literal(title) if title else "")
    wr(os.path.join(folder, "ps"), "4%s003 4%s002 claude\n" % (wid, wid), "a")
    print("%s /dev/%s" % (wid, want))
    sys.exit(0)
if "id of every window" in text:
    print(", ".join(ids))
    sys.exit(0)
if "repeat with" in text and "do script" not in text:
    tty = re.search(r'"/dev/(ttys\d+)"', text)
    for i in ids:
        if tty and rd(os.path.join(W, i, "tty")).strip() == tty.group(1):
            print(i)
            break
    sys.exit(0)
typed = re.search(r'do script "((?:[^"\\]|\\.)*)"', text)
if typed and " in tab " not in text:
    if os.path.exists(os.path.join(D, "launch_fail")):
        fail("Terminal got an error: the window did not open. (-10000)")
    new = str(max([900] + [int(i) for i in ids]) + 1)
    front = rd(os.path.join(D, "front")).strip()
    lost = os.path.exists(os.path.join(D, "no_window")) or os.path.exists(os.path.join(D, "tab2"))
    if lost:
        print("%s /dev/ttys%s" % (front or new, new) if "id of front window" in text else "none /dev/ttys" + new)
        sys.exit(0)
    folder = os.path.join(W, new)
    os.makedirs(folder)
    title = re.search(r'custom title of \w+ to "((?:[^"\\]|\\.)*)"', text)
    wr(os.path.join(folder, "command"), literal(typed))
    wr(os.path.join(folder, "title"), literal(title) if title else "")
    wr(os.path.join(folder, "tty"), "ttys" + new)
    wr(os.path.join(folder, "ps"), "4%s001 1 login\n4%s002 4%s001 -zsh\n4%s003 4%s002 claude\n" % ((new,) * 5))
    wr(os.path.join(folder, "above"), "Welcome to Claude Code")
    if "id of front window" in text:
        found = front or new
    elif "tty of tab 1 of oneWindow" in text:
        found = next((i for i in ids + [new] if rd(os.path.join(W, i, "tty")).strip() == "ttys" + new), "none")
    else:
        found = "none"
    print("%s /dev/ttys%s" % (found, new))
    sys.exit(0)
win = re.search(r"window id (\d+)", text)
if not win:
    print("ok")
    sys.exit(0)
folder = os.path.join(W, win.group(1))
if not os.path.isdir(folder):
    fail("Terminal got an error: Can\u2019t get window id %s. (-1728)" % win.group(1))
if count(os.path.join(folder, "busy")):
    fail("Terminal got an error: AppleEvent timed out. (-1712)")
if os.path.exists(os.path.join(folder, "hang")):
    if "with timeout of" not in text:
        time.sleep(30)
    fail("Terminal got an error: AppleEvent timed out. (-1712)")
have = rd(os.path.join(folder, "tty")).strip()
want = re.search(r'is "/dev/(ttys\d+)"', text)
if want and want.group(1) != have:
    fail("tab changed (1003)")
if typed:
    said = literal(typed)
    wr(os.path.join(folder, "typed"), said + "\n", "a")
    if not count(os.path.join(folder, "drop")):
        cut = ["\u276f " + said[:58]] + ["  " + said[k:k + 58] for k in range(58, len(said), 58)]
        wr(os.path.join(folder, "above"), "\n" + "\n".join(cut) + "\n", "a")
    if os.path.exists(os.path.join(folder, "hook.sh")):
        subprocess.run(["bash", os.path.join(folder, "hook.sh")], stdin=subprocess.DEVNULL)
    print("tab 1 of window id " + win.group(1))
elif "contents of" in text:
    sys.stdout.write(screen(folder))
elif "close window" in text:
    os.rename(folder, os.path.join(D, "closed_" + win.group(1)))
elif "tty of" in text:
    print("/dev/" + have)
else:
    print("ok")
'''

PS_TEXT = r'''#!/usr/bin/env python3
import os, sys
W = os.path.join(os.environ["TERM_STUB_DIR"], "win")
a = sys.argv[1:]
rows = []
for i in os.listdir(W):
    tty = open(os.path.join(W, i, "tty")).read().strip()
    path = os.path.join(W, i, "ps")
    for line in (open(path).read().splitlines() if os.path.exists(path) else []):
        pid, ppid, comm = line.split(None, 2)
        rows.append({"pid": pid, "ppid": ppid, "comm": comm, "tty": tty, "command": comm, "args": comm, "stat": "S",
                     "state": "S", "ucomm": os.path.basename(comm)})


def values(flag):
    got = []
    for k, w in enumerate(a):
        if w == flag and k + 1 < len(a):
            got += a[k + 1].replace(",", " ").split()
        elif w.startswith(flag) and len(w) > 2 and flag in ("-t", "-p"):
            got += w[2:].replace(",", " ").split()
    return got


ttys = [t.replace("/dev/", "") for t in values("-t")]
pids = values("-p")
if a[-1:] == ["command="] and not ttys and not pids:
    app = os.path.join(os.environ["TERM_STUB_DIR"], "app")
    print("/bin/zsh -l")
    line = open(app).read() if os.path.exists(app) else "%s"
    if line:
        print(line)
    sys.exit(0)
cols = [c for k, w in enumerate(a[:-1]) if w.startswith("-") and w.endswith("o") for c in a[k + 1].split(",")]
every = any(w.startswith("-") and not w.startswith("--") and ("A" in w or "a" in w or "e" in w) for w in a if w != "-e")
if ttys:
    rows = [r for r in rows if r["tty"] in ttys]
elif pids and any(r["pid"] in pids for r in rows):
    rows = [r for r in rows if r["pid"] in pids]
elif not (every and any(c.startswith("tty") for c in cols)):
    os.execv("/bin/ps", ["ps"] + a)
names = [c.split("=")[0] for c in cols] or ["pid", "tty", "comm"]
if not all(c.endswith("=") for c in cols) or not cols:
    print(" ".join(n.upper() for n in names))
for r in rows:
    print(" ".join(r.get(n, "-") for n in names))
sys.exit(0 if rows else 1)
'''

PS = PS_TEXT.replace('else "%s"', 'else "%s"' % TABBED)

KILL = r'''#!/usr/bin/env python3
import os, sys
D = os.environ["TERM_STUB_DIR"]
gone = set(sys.argv[2:])
with open(os.path.join(D, "log"), "a") as fh:
    fh.write("KILL " + " ".join(sys.argv[1:]) + "\n----\n")
for i in os.listdir(os.path.join(D, "win")):
    path = os.path.join(D, "win", i, "ps")
    if os.path.exists(path):
        rows = [l for l in open(path).read().splitlines() if l.split()[0] not in gone]
        with open(path, "w") as fh:
            fh.write("".join(r + "\n" for r in rows))
'''


class Windows:
    """Mixed into a ScriptCase: fake Terminal windows. Call stub_terminal() in setUp."""

    def stub_terminal(self):
        self.term_dir = os.path.join(self.repo.base, "terminal_app")
        os.makedirs(os.path.join(self.term_dir, "win"))
        self.repo.stub_tool("osascript", OSASCRIPT)
        self.repo.stub_tool("ps", PS)
        kill = self.repo.stub_tool("fakekill", KILL)
        self.repo.stub_tool("open", OPEN)
        self.repo.stub_tool("defaults", DEFAULTS)
        self.term_env = {"AGENT_RUNTIME_LOCK": os.path.join(self.term_dir, "launch.lock"), "TERM_STUB_DIR": self.term_dir, "AGENT_RUNTIME": "terminal", "AGENT_RUNTIME_KILL": kill,
                         "AGENT_RUNTIME_POLL_S": "0"}

    def win(self, wid, *name):
        return os.path.join(self.term_dir, "win", str(wid), *name)

    def put(self, wid, name, text):
        with open(self.win(wid, name), "w") as fh:
            fh.write(text)

    def got(self, wid, name):
        path = self.win(wid, name)
        if not os.path.exists(path):
            return ""
        with open(path) as fh:
            return fh.read()

    def window(self, wid=812, tty="ttys904", frames=None, claude=True):
        """A window; returns its handle. frames: lists of lines, one per read. claude=False: only a shell is left."""
        os.makedirs(self.win(wid), exist_ok=True)
        self.put(wid, "tty", tty)
        rows = "4%s001 1 login\n4%s002 4%s001 -zsh\n" % (wid, wid, wid)
        self.put(wid, "ps", rows + ("4%s003 4%s002 claude\n" % (wid, wid) if claude else ""))
        self.put(wid, "above", "\u23fa Working on step 4.\n")
        for i, lines in enumerate(frames or [], 1):
            self.put(wid, str(i), "\n".join(lines) + "\n")
        return "terminal:%s:%s" % (wid, tty)

    def shut(self, wid):
        shutil.rmtree(self.win(wid))

    def typed(self, wid):
        return self.got(wid, "typed").splitlines()

    def new_windows(self):
        """The windows a launch made: [(handle, title, command)]."""
        out = []
        for wid in sorted(os.listdir(os.path.join(self.term_dir, "win")), key=int):
            if os.path.exists(self.win(wid, "command")):
                out.append(("terminal:%s:%s" % (wid, self.got(wid, "tty")), self.got(wid, "title"),
                            self.got(wid, "command")))
        return out

    def script_log(self):
        path = os.path.join(self.term_dir, "log")
        if not os.path.exists(path):
            return []
        with open(path) as fh:
            return [c for c in fh.read().split("----\n") if c.strip()]
