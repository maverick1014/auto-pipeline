"""The rule-doc load map and the transcript audit (requirements/repo-rules.md, checks 2 and 3).

  log                 the InstructionsLoaded hook (bin/agent-rules-loaded.sh): stdin JSON -> one line in
                      <git common dir>/agent_instructions_loaded.log. Fail-open: prints nothing, exits 0.
  loads [--root D]    each rule doc of the repo with its load count and reasons; `never loaded` when none.
  sessions [--last N] [--root D]
                      this repo's session transcripts: per scoped doc, the sessions that edited in scope
                      before the doc was read or loaded.

Log line (tab separated): time, session id, repo-relative file_path (`outside` for a file outside the repo),
memory_type, load_reason, repo-relative trigger_file_path (`-` when none).

Privacy: reports hold counts, short session ids and repo-relative paths only. Never prompt text, never a
user name, never a home path. Transcripts are read from $CLAUDE_CONFIG_DIR (else ~/.claude)/projects.
"""

import calendar
import fnmatch
import json
import os
import re
import shlex
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agent_rules_lint  # noqa: E402

LOG_NAME = "agent_instructions_loaded.log"
LOG_KEEP = 5000          # lines kept
LOG_SLACK = 500          # trim only when this much over, so a trim is rare
EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
ROOT_DOCS = ("CLAUDE.md", "AGENTS.md", "ARCHITECTURE.md", "UI_STANDARD.md", "CODING_STANDARDS.md", "GLOSSARY.md")
SKIP_DIRS = {".git", "node_modules", ".claude", "vendor", "dist", "build", ".venv", "venv", "__pycache__",
             ".next", "target", "Pods"}
READ_CMDS = {"cat", "sed", "head", "tail", "less", "more", "grep", "egrep", "rg", "awk", "bat", "nl", "wc", "view"}
CODE_EXT = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".sh", ".bash", ".zsh", ".go", ".rs", ".java",
            ".kt", ".swift", ".dart", ".rb", ".php", ".c", ".cc", ".cpp", ".h", ".hpp", ".cs", ".vue", ".svelte",
            ".css", ".scss", ".html", ".sql", ".m", ".mm", ".scala", ".lua", ".ex", ".exs"}


# ------------------------------------------------------------------ paths

def find_repo(start):
    """(worktree top, git common dir) for a directory, or (None, None). No git process: walks up to .git."""
    d = os.path.abspath(start)
    while True:
        g = os.path.join(d, ".git")
        if os.path.isdir(g):
            return d, g
        if os.path.isfile(g):
            try:
                with open(g) as fh:
                    first = fh.readline().strip()
                if first.startswith("gitdir:"):
                    gd = first[7:].strip()
                    if not os.path.isabs(gd):
                        gd = os.path.join(d, gd)
                    gd = os.path.normpath(gd)
                    cd = os.path.join(gd, "commondir")
                    if os.path.isfile(cd):
                        with open(cd) as fh:
                            c = fh.readline().strip()
                        return d, os.path.normpath(c if os.path.isabs(c) else os.path.join(gd, c))
                    return d, gd
            except OSError:
                return None, None
            return None, None
        parent = os.path.dirname(d)
        if parent == d:
            return None, None
        d = parent


def rel_to(top, path):
    """Repo-relative form of an absolute path, or None when it lies outside."""
    if not isinstance(path, str) or not path:
        return None
    p = os.path.normpath(path)
    t = top.rstrip("/")
    if p == t or not p.startswith(t + "/"):
        return None
    return p[len(t) + 1:]


def clean(s):
    return re.sub(r"[\t\r\n]", " ", s) if isinstance(s, str) and s else "-"


# ------------------------------------------------------------------ hook

def cmd_log():
    if sys.stdin.isatty():
        return
    data = json.loads(sys.stdin.read() or "null")
    if not isinstance(data, dict):
        return
    cwd = data.get("cwd")
    top, gitdir = find_repo(cwd if isinstance(cwd, str) and cwd else os.getcwd())
    if not top:
        return
    fp = data.get("file_path")
    if not isinstance(fp, str) or not fp:
        return          # nothing to log
    trig = data.get("trigger_file_path")
    rel = rel_to(top, fp) if isinstance(fp, str) and fp else None
    trel = rel_to(top, trig) if isinstance(trig, str) and trig else None
    sid = data.get("session_id")
    sid = sid if isinstance(sid, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", sid) else "-"
    line = "\t".join([time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), sid, clean(rel or "outside"),
                      clean(data.get("memory_type")), clean(data.get("load_reason")), clean(trel)]) + "\n"
    log = os.path.join(gitdir, LOG_NAME)
    fd = os.open(log, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, line.encode("utf-8", "replace"))
    finally:
        os.close(fd)
    try:
        if os.path.getsize(log) > 250000:      # cheap: only look inside a file that can be too long
            with open(log, "rb") as fh:
                lines = fh.read().splitlines(True)
            if len(lines) > LOG_KEEP + LOG_SLACK:
                tmp = log + ".tmp%d" % os.getpid()
                with open(tmp, "wb") as fh:
                    fh.write(b"".join(lines[-LOG_KEEP:]))
                os.replace(tmp, log)
    except OSError:
        pass


# ------------------------------------------------------------------ shared readers

def read_log(gitdir):
    """List of dicts from the load log; [] when there is none."""
    path = os.path.join(gitdir, LOG_NAME)
    out = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                f = raw.rstrip("\n").split("\t")
                if len(f) >= 5:
                    out.append({"time": f[0], "sid": f[1], "file": f[2], "mtype": f[3], "reason": f[4],
                                "trigger": f[5] if len(f) > 5 else "-"})
    except OSError:
        return None
    return out


def rule_docs(root):
    """Repo-relative rule docs that exist: exactly the repo fact `rule_docs` when set, else the default set."""
    globs = agent_rules_lint.rule_doc_globs(root)
    if globs:
        return agent_rules_lint.expand_docs(root, globs)
    return default_rule_docs(root)


def default_rule_docs(root):
    """The default set, in a stable order."""
    found = [d for d in ROOT_DOCS if os.path.isfile(os.path.join(root, d))]
    for sub in ("docs/adr", ".claude/rules"):
        p = os.path.join(root, sub)
        if os.path.isdir(p):
            for n in sorted(os.listdir(p)):
                if n.endswith(".md") and os.path.isfile(os.path.join(p, n)):
                    found.append(sub + "/" + n)
    nested = []
    for dirpath, dirnames, files in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        if dirpath != root and "CLAUDE.md" in files:
            nested.append(os.path.relpath(os.path.join(dirpath, "CLAUDE.md"), root))
    return found + sorted(nested)


def ui_globs(root):
    """ui_paths of agent_repo.conf, read the way the gate reads it (agent_conf: spaces around the key, last line wins)."""
    v = agent_rules_lint.conf_facts(root).get("ui_paths", "")
    return [g.strip() for g in v.split(",") if g.strip()]


def ui_standard(root):
    """The UI standard doc: the repo fact ui_standard, default UI_STANDARD.md."""
    return agent_rules_lint.conf_facts(root).get("ui_standard", "").strip() or "UI_STANDARD.md"


def adr_area(root, adr):
    """The repo paths an ADR names in backticks (globs allowed): its area. A token has a / or a glob character."""
    try:
        with open(os.path.join(root, adr), encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return []
    return [t for t in re.findall(r"`([^`\s]+)`", text) if ("/" in t or "*" in t) and not t.startswith("/")]


def glob_match(glob, path):
    parts = path.split("/")
    if "/" not in glob:
        return any(fnmatch.fnmatchcase(p, glob) for p in parts)
    pat = glob.rstrip("/")
    return any(fnmatch.fnmatchcase("/".join(parts[:i]), pat) for i in range(1, len(parts) + 1))


def parse_args(args):
    last, root = 20, None
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--last" and i + 1 < len(args):
            try:
                last = max(1, int(args[i + 1]))
            except ValueError:
                raise SystemExit(usage_err("--last needs a number"))
            i += 2
        elif a == "--root" and i + 1 < len(args):
            root = args[i + 1]
            i += 2
        else:
            raise SystemExit(usage_err("unknown argument: %s" % a))
    return last, root


def usage_err(msg):
    sys.stderr.write("agent-rules-sessions.sh: %s\n" % msg)
    return 2


def resolve_root(root):
    top, gitdir = find_repo(root or os.getcwd())
    if not top:
        sys.stderr.write("agent-rules-sessions.sh: not inside a git repo\n")
        raise SystemExit(2)
    return top, gitdir


# ------------------------------------------------------------------ loads

SILENT_DAYS = 7


def hook_set(plugin_root):
    try:
        with open(os.path.join(plugin_root, "hooks", "hooks.json"), encoding="utf-8") as fh:
            h = json.load(fh).get("hooks")
        return isinstance(h, dict) and bool(h.get("InstructionsLoaded"))
    except (OSError, ValueError, AttributeError):
        return False


def silent_hook_warning(root, entries):
    """One line when hooks.json of the installed plugin or of this repo has InstructionsLoaded but no log line is
    newer than 7 days; else ''."""
    plugin = os.environ.get("CLAUDE_PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if not (hook_set(plugin) or hook_set(root)):
        return ""
    limit = time.time() - SILENT_DAYS * 86400
    for e in entries:
        try:
            if calendar.timegm(time.strptime(e["time"], "%Y-%m-%dT%H:%M:%SZ")) >= limit:
                return ""
        except ValueError:
            continue
    return "hook set but no load logged in %d days: check the hook" % SILENT_DAYS


def cmd_loads(args):
    _, root_arg = parse_args(args)
    root, gitdir = resolve_root(root_arg)
    entries = read_log(gitdir)
    if not entries:
        print("no load log yet: the InstructionsLoaded hook has not logged yet in this repo")
        return 0
    warn = silent_hook_warning(root, entries)
    by_file = {}
    for e in entries:
        by_file.setdefault(e["file"], []).append(e)
    docs = rule_docs(root)
    if not docs:
        print("no rule docs in this repo")
        if warn:
            print(warn)
        return 0
    for d in docs:
        es = by_file.get(d)
        if not es:
            print("%s  never loaded" % d)
            continue
        reasons = {}
        for e in es:
            reasons[e["reason"]] = reasons.get(e["reason"], 0) + 1
        text = ", ".join("%s %d" % (r, reasons[r]) for r in sorted(reasons))
        print("%s  %d load%s in %d session%s: %s" % (d, len(es), "" if len(es) == 1 else "s",
              len({e["sid"] for e in es}), "" if len({e["sid"] for e in es}) == 1 else "s", text))
    if warn:
        print(warn)
    return 0


# ------------------------------------------------------------------ sessions

def config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def first_cwd(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for i, raw in enumerate(fh):
                if i > 60:
                    break
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(d, dict) and isinstance(d.get("cwd"), str):
                    return d["cwd"]
    except OSError:
        pass
    return None


def under(path, root):
    return path == root or path.startswith(root.rstrip("/") + "/")


def transcripts(root):
    """Transcript files of this repo (its worktrees too), newest first. Folder by name rule, else by cwd."""
    proj = os.path.join(config_dir(), "projects")
    try:
        folders = sorted(os.listdir(proj))
    except OSError:
        return []
    enc = re.sub(r"[^A-Za-z0-9]", "-", root)
    out = []
    for f in folders:
        d = os.path.join(proj, f)
        try:
            files = [os.path.join(d, n) for n in os.listdir(d) if n.endswith(".jsonl")]
        except OSError:
            continue
        if not files:
            continue
        for p in files:
            c = first_cwd(p)     # every file is checked: two repo names can encode to one folder name
            if (c is None and f == enc) or (c and under(c, root)):
                out.append(p)
    out.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return out


def session_rel(root, path):
    """Repo-relative path of a tool call's file, also for a worktree of this repo; None when outside."""
    r = rel_to(root, path)
    if r is None:
        return None
    m = re.match(r"\.claude/worktrees/[^/]+/(.*)$", r)
    return m.group(1) if m else r


def bash_reads(command, docs):
    """Docs a Bash command reads (heuristic). A segment (split at | && || ;) is a read when its command is read-like
    and an argument names the doc (repo path, absolute path or plain file name: same file name). A doc that is only
    a redirect target (> >>), or in a sed -i, is not read; tee is not a read-like command."""
    try:
        lex = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        toks = list(lex)
    except ValueError:
        toks = command.split()
    segs, cur = [], []
    for t in toks:
        if t and set(t) <= set("|&;"):
            segs.append(cur)
            cur = []
        else:
            cur.append(t)
    segs.append(cur)
    found = set()
    for seg in segs:
        i = 0
        while i < len(seg) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", seg[i]):
            i += 1       # leading VAR=value
        if i >= len(seg) or os.path.basename(seg[i]) not in READ_CMDS:
            continue
        cmd, args = os.path.basename(seg[i]), seg[i + 1:]
        if cmd == "sed" and any(a == "--in-place" or a.startswith("--in-place=") or
                                (re.fullmatch(r"-[A-Za-z]*i.*", a)) for a in args if a.startswith("-")):
            continue
        targets, k = [], 0
        while k < len(args):
            a = args[k]
            if a and a[0] in "<>" or re.match(r"\d[<>]", a):
                body = a.lstrip("0123456789").lstrip("<>&")
                if a.lstrip("0123456789")[0] == ">":
                    k += 1 if body else 2      # a write target: not an argument that is read
                    continue
                if body:
                    targets.append("<" + body)
                    k += 1
                    continue
            targets.append(a)
            k += 1
        for a in targets:
            if a.startswith("<"):
                a = a[1:]
            for d in docs:
                if os.path.basename(a) == os.path.basename(d) and a not in ("", "-"):
                    found.add(d)
    return found


def parse_session(root, path, docs=()):
    """{'events': [(kind, rel, ts)], 'cwd'}; kind is edit or read. Prompt text is never kept."""
    events = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(d, dict):
                    continue
                msg = d.get("message")
                content = msg.get("content") if isinstance(msg, dict) else None
                if not isinstance(content, list):
                    continue
                ts = d.get("timestamp") if isinstance(d.get("timestamp"), str) else ""
                for c in content:
                    if not isinstance(c, dict) or c.get("type") != "tool_use":
                        continue
                    inp = c.get("input")
                    if c.get("name") == "Bash" and isinstance(inp, dict) and isinstance(inp.get("command"), str):
                        for d in sorted(bash_reads(inp["command"], docs)):
                            events.append(("read", d, ts))
                        continue
                    fp = inp.get("file_path") if isinstance(inp, dict) else None
                    if c.get("name") == "NotebookEdit" and isinstance(inp, dict):
                        fp = inp.get("notebook_path")
                    rel = session_rel(root, fp)
                    if rel is None:
                        continue
                    if c.get("name") in EDIT_TOOLS:
                        events.append(("edit", rel, ts))
                    elif c.get("name") == "Read":
                        events.append(("read", rel, ts))
    except OSError:
        pass
    return events


def is_code(rel):
    return os.path.splitext(rel)[1].lower() in CODE_EXT


def cmd_sessions(args):
    last, root_arg = parse_args(args)
    root, gitdir = resolve_root(root_arg)
    files = transcripts(root)[:last]
    if not files:
        print("no session transcripts found for this repo")
        return 0
    entries = read_log(gitdir) or []
    loads = {}
    for e in entries:
        loads.setdefault((e["sid"], e["file"]), []).append(e["time"])
    uig = ui_globs(root)
    scopes = []     # (doc, label, scope test)
    notes = []      # (doc, why) a scoped doc that cannot be audited: one line, no "0 of N"
    uidoc = ui_standard(root)
    if os.path.isfile(os.path.join(root, uidoc)):
        if uig:
            scopes.append((uidoc, "UI edit without the standard",
                           lambda rel: any(glob_match(g, rel) for g in uig)))
        else:
            notes.append((uidoc, "ui_paths is empty in agent_repo.conf"))
    elif agent_rules_lint.conf_facts(root).get("ui_standard", "").strip():
        notes.append((uidoc, "WARNING: the file named by ui_standard in agent_repo.conf does not exist"))
    if os.path.isfile(os.path.join(root, "ARCHITECTURE.md")):
        scopes.append(("ARCHITECTURE.md", "code edit without the map", is_code))
    for adr in sorted(d for d in default_rule_docs(root) if d.startswith("docs/adr/")):
        areas = adr_area(root, adr)
        if areas:
            scopes.append((adr, "ADR area edit without the ADR",
                           lambda rel, areas=areas: any(glob_match(g, rel) for g in areas)))
        else:
            notes.append((adr, "no Area: path"))
    print("sessions audited: %d (newest, max %d)" % (len(files), last))
    counts = {s[0]: [] for s in scopes}
    first_edit = {s[0]: {} for s in scopes}
    for p in files:
        sid = os.path.splitext(os.path.basename(p))[0]
        short = sid[:8]
        events = parse_session(root, p, [sc[0] for sc in scopes])
        edits = [e for e in events if e[0] == "edit"]
        reads = [e for e in events if e[0] == "read"]
        sess_loads = sum(len(v) for (s, _f), v in loads.items() if s == sid)
        print("  %s  edits %d, reads %d, loads logged %d" % (short, len(edits), len(reads), sess_loads))
        for doc, _label, in_scope in scopes:
            hit = None
            for i, (kind, rel, ts) in enumerate(events):
                if kind != "edit" or not in_scope(rel):
                    continue
                seen = any(k == "read" and r == doc for k, r, _t in events[:i])
                if not seen:
                    seen = any((t[:19] <= ts[:19]) if (t and ts) else True for t in loads.get((sid, doc), []))   # whole seconds, a tie is before
                if not seen:
                    hit = rel
                break
            if hit is not None:
                counts[doc].append(short)
                first_edit[doc][short] = hit
    for doc, label, _ in scopes:
        shorts = counts[doc]
        line = "%s: %d of %d sessions edited in scope before the doc was read or loaded (%s)" % (
            doc, len(shorts), len(files), label)
        if shorts:
            line += ": " + ", ".join("%s (%s)" % (s, first_edit[doc][s]) for s in shorts)
        print(line)
    for doc, why in notes:
        print("%s: not audited (%s)" % (doc, why))
    if not scopes and not notes:
        print("no scoped doc (%s, ARCHITECTURE.md) in this repo" % uidoc)
    print("read is not obeyed: check 4 grades the result")
    print("heuristic: a Bash cat/sed/head/tail/less/more/grep/egrep/rg/awk/bat/nl/wc/view naming a scoped doc counts as a read")
    return 0


def main(argv):
    if len(argv) < 2:
        return usage_err("a command is needed: loads or sessions")
    cmd = argv[1]
    if cmd == "log":
        try:
            cmd_log()
        except BaseException:      # fail-open: a hook never breaks a session
            pass
        return 0
    if cmd == "loads":
        return cmd_loads(argv[2:])
    if cmd == "sessions":
        return cmd_sessions(argv[2:])
    return usage_err("unknown command: %s" % cmd)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except BrokenPipeError:
        sys.exit(0)
