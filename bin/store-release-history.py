#!/usr/bin/env python3
"""store-release-history.py - keep a repo's release history file current (python3, stdlib only).

The file is the repo fact store_release_history in agent_repo.conf (a path from the folder of that
file). The store skills run this after a store event is confirmed. It never commits or pushes.

  record --store play|ios --event upload|submit|publish|release|withdraw --version V --build B
         [--track T] [--note TEXT] [--changed TEXT] [--built YYYY-MM-DD] [--date YYYY-MM-DD]
  gate   --platform android|ios|both --latest V --min V --force true|false --why TEXT [--date ...]
  never  --version V --build B --why TEXT [--date ...]

Tables are found by their header row, never by heading text. Only the cells and rows a command names
change; every other line stays byte for byte. The write is a temp file and a rename.
Facts: STORE_CONF (else <git top>/agent_repo.conf); store_release_history, store_symbols_dir (default crash-symbols).
"""
import argparse
import datetime
import os
import re
import subprocess
import sys
import tempfile

PREFIX = "RELEASE HISTORY:"
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
NR = "not recorded"
SPLIT = re.compile(r"(?<!\\)\|")


class Stop(Exception):
    pass


def stop(msg):
    raise Stop(msg)


# ---- facts ------------------------------------------------------------------
def conf_path():
    p = os.environ.get("STORE_CONF")
    if p:
        return p
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip()
    except OSError:
        top = ""
    return os.path.join(top or os.getcwd(), "agent_repo.conf")


def fact(conf, key, default=""):
    val = ""
    try:
        with open(conf) as fh:
            for line in fh:
                m = re.match(r"^\s*" + re.escape(key) + r"\s*=(.*)$", line.rstrip("\n"))
                if m:
                    val = m.group(1).strip()
    except OSError:
        pass
    return val or default


# ---- dates ------------------------------------------------------------------
def parse_date(s):
    if not s:
        return datetime.date.today()
    try:
        return datetime.datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        stop("bad date '%s' (want YYYY-MM-DD)" % s)


def dm(d):
    return "%d %s" % (d.day, MON[d.month - 1])


def dmy(d):
    return "%s %d" % (dm(d), d.year)


# ---- table model ------------------------------------------------------------
def is_row(line):
    return line.lstrip().startswith("|")


def split_row(line):
    return SPLIT.split(line.rstrip("\n"))   # parts[0] is before the first bar; cell i is parts[i + 1]


def row_cells(line):
    p = split_row(line)
    return [c.strip() for c in p[1:-1]] if len(p) > 2 else []


def esc(value):
    """One cell's text: a newline is a space, a bar is escaped so the row keeps its cell count."""
    value = re.sub(r"\s*[\r\n]+\s*", " ", str(value))
    return re.sub(r"(?<!\\)\|", r"\\|", value)


def set_cell(line, idx, value):
    p = split_row(line)
    if idx + 1 > len(p) - 2:
        stop("a table row is shorter than its header: " + line.strip()[:60])
    p[idx + 1] = " %s " % esc(value)
    return "|".join(p)


def is_sep(line):
    c = row_cells(line)
    return bool(c) and all(re.fullmatch(r":?-{1,}:?", x) for x in c)


def find_tables(lines):
    """Every table: dict(start, header cells, rows = line indexes). A header row with no separator stops the run."""
    out = []
    i = 0
    while i < len(lines):
        if is_row(lines[i]):
            j = i
            while j < len(lines) and is_row(lines[j]):
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


KINDS = {
    "now": lambda h: len(h) >= 3 and h[0] == "" and h[1].lower().startswith("android") and h[2].lower().startswith("ios"),
    "releases": lambda h: len(h) >= 4 and h[0].lower().startswith("version") and any(x.lower().startswith("build commit") for x in h),
    "never": lambda h: len(h) >= 3 and h[0].lower() == "build" and h[-1].lower() == "why",
    "gate": lambda h: len(h) >= 5 and h[0].lower() == "date" and any(x.lower() == "latest" for x in h),
}

TEMPLATES = {
    "now": ("## Now ({date})", ["| | Android (Google Play) | iOS (App Store) |", "|---|---|---|",
                                 "| Live in the store | not recorded | not recorded |"]),
    "releases": ("## Releases", ["| Version (build) | Build commit | Built | Google Play | App Store | What changed |",
                                  "|---|---|---|---|---|---|"]),
    "never": ("### Builds that never reached a store", ["| Build | Commit | Why |", "|---|---|---|"]),
    "gate": ("## Version gate changes", ["| Date | Platform | Latest | Min | Force | Why |", "|---|---|---|---|---|---|"]),
}

HEAD = """# Release history

How to keep this file current: every fact comes from its source (the store console, the app's gate, the build's
BUILD_SHA.txt), written after the event is confirmed. A fact nobody recorded is written `not recorded`, never guessed.
Git keeps the history of each cell; a store cell shows the newest event.

"""


class Doc:
    def __init__(self, text, today):
        self.lines = text.split("\n")
        if self.lines and self.lines[-1] == "":
            self.lines.pop()
        self.today = today
        self.changes = []

    def table(self, kind, need=True):
        """(header index, header cells) of the first table of this kind, or None. Raises on an unparsable header."""
        for a, b in find_tables(self.lines):
            h = row_cells(self.lines[a])
            if KINDS[kind](h):
                if b - a < 2 or not is_sep(self.lines[a + 1]):
                    stop("cannot parse the %s table: its header row at line %d has no separator row" % (kind, a + 1))
                return a, h
        return None

    def check(self, kinds):
        for k in kinds:
            self.table(k)

    def ensure(self, kind):
        t = self.table(kind)
        if t:
            return t
        head, rows = TEMPLATES[kind]
        if self.lines and self.lines[-1].strip():
            self.lines.append("")
        self.lines.append(head.format(date=dmy(self.today)))
        self.lines.append("")
        start = len(self.lines)
        self.lines.extend(rows)
        self.changes.append("added the %s table" % kind)
        return start, row_cells(self.lines[start])

    def body_rows(self, kind):
        a, h = self.ensure(kind)
        j = a + 2
        while j < len(self.lines) and is_row(self.lines[j]):
            j += 1
        return a, h, list(range(a + 2, j))

    def col(self, h, name, required=True):
        for i, x in enumerate(h):
            if x.lower().startswith(name.lower()):
                return i
        if required:
            stop("a table header lacks the column '%s'" % name)
        return None

    def insert_top(self, kind, byname):
        a, h = self.ensure(kind)
        vals = []
        for x in h:
            v = ""
            for k, val in byname.items():
                if x.lower().startswith(k.lower()):
                    v = val
                    break
            vals.append(v)
        self.lines.insert(a + 2, "| " + " | ".join(esc(x) for x in vals) + " |")
        return a + 2

    def now_date(self):
        for i, l in enumerate(self.lines):
            if re.match(r"^##\s+Now\s*\(", l):
                new = re.sub(r"\(.*\)", "(%s)" % dmy(self.today), l, count=1)
                if new != l:
                    self.lines[i] = new
                return
        # no Now heading: a Now table added by the template carries its own date

    def text(self):
        return "\n".join(self.lines) + "\n"


def vb(v, b):
    return "%s (%s)" % (v, b)


def find_release_row(doc, h, rows, v, b):
    want = vb(v, b)
    for i in rows:
        c = row_cells(doc.lines[i])
        if c and c[0].replace("*", "").strip() == want:
            return i
    return None


# ---- commands ---------------------------------------------------------------
def build_commit(conf, v, b):
    sym = fact(conf, "store_symbols_dir", "crash-symbols")
    base = os.path.join(os.path.dirname(os.path.abspath(conf)), sym, "%s+%s" % (v, b))

    def rd(n):
        try:
            with open(os.path.join(base, n)) as fh:
                s = fh.read().strip()
            return s[:8] if s else ""
        except OSError:
            return ""
    a, i = rd("BUILD_SHA.txt"), rd("BUILD_SHA-ios.txt")
    if a and i and a != i:
        return "`%s` (Android), `%s` (iOS)" % (a, i)
    if a or i:
        return "`%s`" % (a or i)
    return NR


def built_date(conf, v, b):
    sym = fact(conf, "store_symbols_dir", "crash-symbols")
    root = os.path.dirname(os.path.abspath(conf))
    rel = os.path.join(sym, "%s+%s" % (v, b), "BUILD_SHA.txt")
    try:
        r = subprocess.run(["git", "log", "--diff-filter=A", "--format=%as", "-1", "--", rel], cwd=root,
                           capture_output=True, text=True)
        s = r.stdout.strip()
        return s if r.returncode == 0 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) else NR
    except OSError:
        return NR


def store_cell(store, event, track, d, note):
    if event == "upload":
        t = ("Uploaded to %s %s" % (track, dm(d))) if (store == "play" and track) else (
            "Uploaded %s" % dm(d) if store == "play" else "Delivered %s" % dm(d))
    elif event == "submit":
        t = "Submitted %s" % dm(d)
    elif event == "publish":
        t = "Published %s" % dm(d)
    elif event == "release":
        t = "Released %s" % dm(d)
    else:
        t = "**Never shipped.** Withdrawn from review %s" % dm(d)
    return t + (" (%s)" % note if note else "")


def do_record(doc, conf, a, d):
    v, b = a.version, a.build
    doc.check(["releases"])
    doc.check(["now"])
    ra, h, rows = doc.body_rows("releases")
    store_name = "Google Play" if a.store == "play" else "App Store"
    sc = doc.col(h, store_name)
    ci = doc.col(h, "Build commit")
    bi = doc.col(h, "Built")
    wi = doc.col(h, "What changed")
    r = find_release_row(doc, h, rows, v, b)
    cell = store_cell(a.store, a.event, a.track, d, a.note)
    if r is None:
        vals = []
        for i, x in enumerate(h):
            vals.append("")
        vals[0] = "**%s**" % vb(v, b)
        vals[ci] = build_commit(conf, v, b)
        vals[bi] = a.built or built_date(conf, v, b)
        for name in ("Google Play", "App Store"):
            k = doc.col(h, name, False)
            if k is not None:
                vals[k] = "not yet"
        vals[sc] = cell
        vals[wi] = a.changed or NR
        doc.lines.insert(ra + 2, "| " + " | ".join(esc(x) for x in vals) + " |")
        doc.changes.append("new row %s, %s %s" % (vb(v, b), store_name, a.event))
    else:
        line = doc.lines[r]
        line = set_cell(line, sc, cell)
        c = row_cells(line)
        sha = build_commit(conf, v, b)
        if sha != NR:
            line = set_cell(line, ci, sha)
        if a.built and c[bi] in ("", NR):
            line = set_cell(line, bi, a.built)
        if a.changed:
            line = set_cell(line, wi, a.changed)
        doc.lines[r] = line
        doc.changes.append("%s: %s cell %s" % (vb(v, b), store_name, a.event))
    if a.event in ("publish", "release"):
        na, nh, nrows = doc.body_rows("now")
        idx = doc.col(nh, "Android" if a.store == "play" else "iOS")
        word = "published" if a.event == "publish" else "released"
        target = None
        for i in nrows:
            c = row_cells(doc.lines[i])
            if c and c[0].lower() == "live in the store":
                target = i
                break
        if target is None:
            target = na + 2
            doc.lines.insert(target, "| Live in the store | " + " | ".join([NR] * (len(nh) - 1)) + " |")
        doc.lines[target] = set_cell(doc.lines[target], idx, "**%s**, %s %s" % (vb(v, b), word, dm(d)))
        doc.now_date()
        doc.changes.append("Now: live in the store")


def do_gate(doc, conf, a, d):
    doc.check(["gate", "now"])
    plat = a.platform
    ga, h, rows = doc.body_rows("gate")
    doc.insert_top("gate", {"Date": dmy(d), "Platform": plat, "Latest": a.latest, "Min": a.min,
                            "Force": a.force, "Why": a.why})
    doc.changes.append("gate row %s" % plat)
    t = doc.table("now")
    if t:
        na, nh = t
        j = na + 2
        while j < len(doc.lines) and is_row(doc.lines[j]):
            c = row_cells(doc.lines[j])
            if c and c[0].lower().endswith("latest / min / force"):
                val = "%s / %s / %s" % (a.latest, a.min, a.force)
                cols = {"android": [1], "ios": [2], "both": [1, 2]}[a.platform]
                for k in cols:
                    doc.lines[j] = set_cell(doc.lines[j], k, val)
                doc.changes.append("Now: gate row")
                doc.now_date()
            j += 1


def do_never(doc, conf, a, d):
    doc.check(["never"])
    na, h, rows = doc.body_rows("never")
    doc.insert_top("never", {"Build": vb(a.version, a.build), "Commit": build_commit(conf, a.version, a.build),
                             "Why": a.why})
    doc.changes.append("never-shipped row %s" % vb(a.version, a.build))


# ---- main -------------------------------------------------------------------
class Parser(argparse.ArgumentParser):
    def error(self, message):
        print("%s error: %s" % (PREFIX, message.splitlines()[0]))
        sys.exit(2)


def parser():
    p = Parser(prog="store-release-history.py", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd")
    sub.required = True
    r = sub.add_parser("record")
    r.add_argument("--store", required=True, choices=["play", "ios"])
    r.add_argument("--event", required=True, choices=["upload", "submit", "publish", "release", "withdraw"])
    r.add_argument("--version", required=True)
    r.add_argument("--build", required=True)
    for n in ("track", "note", "changed", "built", "date"):
        r.add_argument("--" + n, default="")
    g = sub.add_parser("gate")
    g.add_argument("--platform", required=True, choices=["android", "ios", "both"])
    g.add_argument("--latest", required=True)
    g.add_argument("--min", required=True)
    g.add_argument("--force", required=True, choices=["true", "false"])
    g.add_argument("--why", required=True)
    g.add_argument("--date", default="")
    n = sub.add_parser("never")
    n.add_argument("--version", required=True)
    n.add_argument("--build", required=True)
    n.add_argument("--why", required=True)
    n.add_argument("--date", default="")
    return p


def main(argv):
    a = parser().parse_args(argv)
    conf = conf_path()
    rel = fact(conf, "store_release_history")
    if not rel:
        print("%s skipped: store_release_history is not set in %s" % (PREFIX, conf))
        return 0
    try:
        d = parse_date(a.date)
        if getattr(a, "built", "") :
            parse_date(a.built)
        path = rel if os.path.isabs(rel) else os.path.join(os.path.dirname(os.path.abspath(conf)), rel)
        new_file = not os.path.exists(path)
        if new_file:
            text = HEAD
            for k in ("now", "releases", "never", "gate"):
                head, rows = TEMPLATES[k]
                text += head.format(date=dmy(d)) + "\n\n" + "\n".join(rows) + "\n\n"
            text = text.rstrip("\n") + "\n"
        else:
            try:
                with open(path) as fh:
                    text = fh.read()
            except (OSError, UnicodeDecodeError) as e:
                stop("cannot read %s: %s" % (rel, e))
        doc = Doc(text, d)
        {"record": do_record, "gate": do_gate, "never": do_never}[a.cmd](doc, conf, a, d)
        out = doc.text()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".hist-", dir=os.path.dirname(path) or ".")
        try:
            with os.fdopen(fd, "w") as fh:
                fh.write(out)
            if not new_file:
                os.chmod(tmp, os.stat(path).st_mode & 0o7777)
            os.replace(tmp, path)
        except OSError as e:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            stop("cannot write %s: %s" % (rel, e))
    except Stop as e:
        print("%s error: %s" % (PREFIX, e))
        return 2
    what = "; ".join(doc.changes) or "no change"
    print("%s %s: %s%s" % (PREFIX, rel, what, " (new file)" if new_file else ""))
    print("commit it with this step's push")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
