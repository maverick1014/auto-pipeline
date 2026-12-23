#!/usr/bin/env python3
"""agent_permission_audit.py: the permission audit of `agent-init.sh --permission-audit [--days N]`: which commands asked for a yes.

Read only. Scans the Claude Code transcripts (CLAUDE_CONFIG_DIR/projects, default
~/.claude/projects, plus the Orca profile dirs <orca>/claude-profiles/*/home/projects)
for denied tool calls of the last N days (default min(21, cleanupPeriodDays of the effective settings), see
agent_retention.py; Claude Code deletes older transcripts), groups them by reason, tool
and repo, and prints a table with one fix hint per group. Writes nothing.

Record shapes (found in real transcripts, 2026-12):
  A user record whose message.content has a tool_result block (is_error true) and the
  top-level field `toolDenialKind`:
    automode-blocked    the auto-mode classifier said no; text "...denied by the Claude
                        Code auto mode classifier. Reason: [Category]." Also top-level
                        permissionDecision {reasonType: classifier, classifierCategory}.
    user-rejected       a human rejection; toolUseResult "User rejected tool use" or text
                        "The user doesn't want to proceed with this tool use".
    permission-rule     with permissionDecision.reasonType safetyCheck (circuitBreaker
                        dangerousRemoval) = the built-in rm check: "denied by a built-in
                        Claude Code safety check" / "could not be checked". Hook and
                        other permission-rule denials are not audited.
  The tool call is the earlier assistant record's tool_use block with the same id
  (name, input.command / file_path).
  Chrome / extension prompt timeout: an is_error tool_result of a chrome tool whose text
  says it timed out. No real record was found; this one is a text match.

Env: CLAUDE_CONFIG_DIR, AGENT_AUDIT_NOW (ISO time, for tests), AGENT_AUDIT_ROOTS
(extra projects dirs, colon separated).
"""
import datetime
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DEFAULT_DAYS = 21
CMD_MAX = 60
MARKERS = ("toolDenialKind", "built-in Claude Code safety check", "could not be checked",
           "imed out", "doesn't want to proceed")

_Q = r"""(?:"[^"]*"|'[^']*'|\S+)"""
_SECRET_PATS = [
    # Authorization: whatever the scheme, to the closing quote or the end
    (re.compile(r"(?i)(authorization['\"]?\s*[:=]\s*)[^'\"]+"), r"\1***"),
    # any header whose name says key/token/secret/auth/cookie/session; Cookie: always
    (re.compile(r"(?i)((?:-H|--header)[ =]*['\"]?\s*[\w-]*(?:key|token|secret|auth|cookie|session)[\w-]*\s*:\s*)[^'\"]+"), r"\1***"),
    (re.compile(r"(?i)((?:set-)?cookie\s*:\s*)[^'\"]+"), r"\1***"),
    (re.compile(r"(?i)\bbearer\s+\S+"), "Bearer ***"),
    # mysql family: -pSECRET (attached) ; sshpass / docker / podman login: -p SECRET ; redis-cli -a SECRET
    (re.compile(r"(?i)(\b(?:mysql|mysqldump|mysqladmin|mariadb|mariadb-dump)\b[^|;&\n]*?\s[\"']?)-p(?=\S)(?:\"[^\"]*\"|'[^']*'|\S+)"), r"\1-p***"),
    (re.compile(r"(?i)(\b(?:sshpass|(?:docker|podman)\s+login)\b[^|;&\n]*?\s[\"']?)-p\s*(?:\"[^\"]*\"|'[^']*'|\S+)"), r"\1-p ***"),
    (re.compile(r"(?i)(\bredis-cli\b[^|;&\n]*?\s[\"']?)-a\s+(?:\"[^\"]*\"|'[^']*'|\S+)"), r"\1-a ***"),
    # curl -u / --user user:pass keeps the user
    (re.compile(r"(?<!\S)((?:-u|--user)(?:\s*|=)['\"]?[^\s:'\"]+):[^\s'\"]*"), r"\1:***"),
    (re.compile(r"(?i)(--?(?:password|passwd|token|secret|api-?key|auth)[= ])\S+"), r"\1***"),
    # KEY=value, JSON "password":"x", YAML token: x
    (re.compile(r"""(?i)(["']?[\w-]*(?:password|passwd|pass|pwd|pw|token|secret|key|auth|cred)[\w-]*["']?\s*[:=]\s*)("[^"]*"|'[^']*'|[^\s,}'"]+)"""), r"\1***"),
    (re.compile(r"://[^/\s:@]+:[^/\s@]+@"), "://***@"),
    (re.compile(r"\b(?:sk|pk|ghp|gho|ghs|github_pat|xox[bpas]|AKIA|AIza)[-_A-Za-z0-9]{12,}"), "***"),
    (re.compile(r"\b[A-Fa-f0-9]{32,}\b"), "***"),
    # base64-ish, / and + included; a path (starts after a /, or has a . _ - break) stays
    (re.compile(r"(?<![\w/.+-])(?=[A-Za-z0-9+/]*\d)(?=[A-Za-z0-9+/]*[A-Za-z])[A-Za-z0-9][A-Za-z0-9+/]{31,}={0,2}"), "***"),
]


_SEG = re.compile(r"[A-Za-z0-9_+=-]+")
_UUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


def _entropy_mask(text):
    """Mask token-like segments: split on anything outside [A-Za-z0-9_+=-]; a segment is
    a secret when a piece (split on - and _) of 16+ chars mixes letters and digits, or the
    whole segment is 24+ chars of the base64 alphabet. Words, paths, branch names and short
    ids (8ccd315) stay."""
    def seg(m):
        t = m.group(0)
        if len(t) >= 24 and re.fullmatch(r"[A-Za-z0-9+=]+", t):
            return "***"
        if _UUID.search(t):
            return "***"
        parts = re.split(r"[-_]", t)
        for i in range(len(parts) - 3):
            grp = parts[i:i + 4]
            if len({len(g) for g in grp}) == 1 and 4 <= len(grp[0]) <= 8 and all(g.isalnum() and g.isascii() for g in grp):
                j = "".join(grp)
                if re.search(r"[A-Za-z]", j) and re.search(r"\d", j):
                    return "***"
        for piece in parts:
            if len(piece) >= 16 and re.search(r"[A-Za-z]", piece) and re.search(r"\d", piece):
                return "***"
        return t
    return _SEG.sub(seg, text)


def redact(text, limit=CMD_MAX):
    text = " ".join(str(text).split())
    for pat, rep in _SECRET_PATS:
        text = pat.sub(rep, text)
    text = _entropy_mask(text)
    if len(text) > limit:
        text = text[: limit - 3] + "..."
    return text


def _now():
    raw = os.environ.get("AGENT_AUDIT_NOW")
    if raw:
        return _parse_ts(raw)
    return datetime.datetime.now(datetime.timezone.utc)


def _parse_ts(s):
    try:
        d = datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=datetime.timezone.utc)
    return d


def roots():
    cfg = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    found = [os.path.join(cfg, "projects")]
    found.append(os.path.join(os.path.expanduser("~"), ".claude", "projects"))
    orca = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "orca", "claude-profiles")
    found += sorted(glob.glob(os.path.join(orca, "*", "home", "projects")))
    for extra in (os.environ.get("AGENT_AUDIT_ROOTS") or "").split(":"):
        if extra:
            found.append(extra)
    out, seen = [], set()
    for r in found:
        if os.path.isdir(r):
            real = os.path.realpath(r)
            if real not in seen:
                seen.add(real)
                out.append(r)
    return out


def transcript_files(root_list, cutoff_epoch, oldest=None):
    """Yield each .jsonl once (by realpath), following symlinks, newer than the cutoff."""
    seen_files, seen_dirs = set(), set()
    real_roots = [os.path.realpath(r) for r in root_list]

    def inside(real):
        return any(real == r or real.startswith(r.rstrip(os.sep) + os.sep) for r in real_roots)

    for root in root_list:
        for dirpath, dirnames, filenames in os.walk(root, followlinks=True):
            real = os.path.realpath(dirpath)
            if real in seen_dirs or not inside(real):
                dirnames[:] = []
                continue
            seen_dirs.add(real)
            for name in filenames:
                if not name.endswith(".jsonl"):
                    continue
                path = os.path.realpath(os.path.join(dirpath, name))
                if path in seen_files or not inside(path):
                    continue
                seen_files.add(path)
                try:
                    mtime = os.stat(path).st_mtime
                except OSError:
                    continue
                if oldest is not None and (oldest[0] is None or mtime < oldest[0]):
                    oldest[0] = mtime
                if mtime < cutoff_epoch:
                    continue
                yield path


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
    return ""


def _repo(cwd, fallback):
    if cwd:
        cwd = cwd.replace("\\", "/")
        cwd = cwd.split("/.claude/worktrees/")[0].split("/.orca/")[0]
        base = os.path.basename(cwd.rstrip("/"))
        if base:
            return base
    return fallback or "?"


def classify(rec, text, tool):
    """Return the reason label of a denial, or None."""
    kind = rec.get("toolDenialKind")
    pd = rec.get("permissionDecision")
    pd = pd if isinstance(pd, dict) else {}
    if kind == "automode-blocked":
        m = re.search(r"Reason: \[([^\]]+)\]", text) or re.search(r"Reason: ([^.\n]{1,60})", text)
        cat = redact(m.group(1).strip(), 60) if m else str(pd.get("classifierCategory") or "unspecified").replace("_", " ")
        return "classifier: " + cat
    if kind == "user-rejected":
        if pd.get("source") == "user_reject" or pd.get("source") is None:
            return "human rejection"
        return "approval needed (nobody to ask)"
    rm_text = "built-in Claude Code safety check" in text or "could not be checked" in text
    if kind == "permission-rule" and pd.get("reasonType") == "safetyCheck":
        if pd.get("circuitBreaker") == "dangerousRemoval" or rm_text:
            return "rm safety check"
        return "built-in safety check"
    if rm_text and tool in ("Bash", "?"):
        return "rm safety check"
    if "chrome" in tool.lower() and re.search(r"timed out|timeout", text, re.I) and \
            re.search(r"permission|prompt|approv|extension", text, re.I):
        return "chrome prompt timeout"
    return None


def hint(reason, tool, example_cmd):
    cmd = example_cmd or ""
    low = cmd.lower()
    if reason == "rm safety check":
        if "$" in cmd:
            return "rm on a variable path: write rm -rf \"${VAR:?}/x\" so an empty VAR fails instead of widening"
        return "rm target is a system, home or workspace dir or cannot be resolved: use an explicit, narrower path"
    if reason == "human rejection":
        return "a human said no: if it was wrong, add a permissions.allow rule; otherwise nothing to fix"
    if reason.startswith("approval needed"):
        return "needs approval and nobody could answer: add a permissions.allow rule or run in a mode that can decide"
    if "/memory/" in low or "claude/projects" in low:
        return "memory dir prompt: run `agent-init.sh --memory-dir <repo or worktree>` (writes autoMemoryDirectory), then start a new session"
    if reason.startswith("classifier"):
        if re.search(r"\bgit\s+(?:-\S+\s+(?:\S+\s+)?)*push\b", low):
            return "push denied by the classifier: add an autoMode.allow line for it, or fix autoMode.environment (name the repo and remote as trusted)"
        return "classifier denial: add an autoMode.allow line for this action, or describe the context in autoMode.environment"
    if reason == "chrome prompt timeout":
        return "Chrome extension prompt not answered in time: allow the site in the extension, or answer the prompt sooner"
    if reason == "built-in safety check":
        return "built-in safety check (not a setting): change the call, for example a page URL instead of a local file or browser-internal URL"
    return "check the permission settings for this tool"


def _example(name, inp):
    if not isinstance(inp, dict):
        return ""
    for k in ("command", "file_path", "path", "url", "pattern", "description", "action"):
        if inp.get(k):
            return str(inp[k])
    return ""


def scan_file(path, cutoff, now, groups):
    """Stream one transcript; add its denials to groups."""
    cands = []
    try:
        with open(path, "r", errors="replace") as fh:
            for line in fh:
                if any(m in line for m in MARKERS) and '"tool_result"' in line:
                    cands.append(line)
    except OSError:
        return
    if not cands:
        return
    recs = []
    need = set()
    for line in cands:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        msg = rec.get("message")
        content = msg.get("content") if isinstance(msg, dict) else None
        if not isinstance(content, list):
            continue
        for b in content:
            if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error"):
                recs.append((rec, b))
                need.add(b.get("tool_use_id"))
    if not recs:
        return
    uses = {}
    with open(path, "r", errors="replace") as fh:
        for line in fh:
            if '"tool_use"' not in line:
                continue
            if not any(i and i in line for i in need):
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            msg = rec.get("message")
            content = msg.get("content") if isinstance(msg, dict) else None
            for b in content if isinstance(content, list) else []:
                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("id") in need:
                    uses[b["id"]] = (b.get("name") or "?", _example(b.get("name"), b.get("input")))
    fallback = os.path.basename(os.path.dirname(path))
    for rec, b in recs:
        ts = _parse_ts(rec.get("timestamp"))
        if ts is None or ts < cutoff or ts > now + datetime.timedelta(days=1):
            continue
        tool, cmd = uses.get(b.get("tool_use_id"), (rec.get("toolName") or "?", ""))
        text = _text(b.get("content"))
        reason = classify(rec, text, tool)
        if reason is None:
            continue
        repo = _repo(rec.get("cwd"), fallback)
        g = groups.setdefault((reason, tool, repo), {"n": 0, "first": ts, "last": ts, "cmd": cmd})
        g["n"] += 1
        if ts < g["first"]:
            g["first"] = ts
        if ts >= g["last"]:
            g["last"] = ts
            if cmd:
                g["cmd"] = cmd


def audit(days=DEFAULT_DAYS, root_list=None):
    now = _now()
    cutoff = now - datetime.timedelta(days=days)
    groups = {}
    nfiles = 0
    oldest = [None]
    for path in transcript_files(root_list if root_list is not None else roots(), cutoff.timestamp(), oldest):
        nfiles += 1
        scan_file(path, cutoff, now, groups)
    audit.covered = 0.0 if oldest[0] is None else min(float(days), max(0.0, (now.timestamp() - oldest[0]) / 86400.0))
    audit.oldest = oldest[0]
    return groups, nfiles


def covered_line(days):
    cov = getattr(audit, "covered", None)
    if cov is None:
        return ""
    old = getattr(audit, "oldest", None)
    if old is None:
        return "Covered: 0 days (no transcript found)."
    when = datetime.datetime.fromtimestamp(old).strftime("%Y-%m-%d %H:%M")
    return "Covered: %.1f days (oldest transcript found %s, to now; window %d)." % (cov, when, days)


def render(groups, days, nfiles):
    text = _render(groups, days, nfiles)
    extra = covered_line(days)
    if not extra:
        return text
    first, _, rest = text.partition("\n")
    return first + "\n" + extra + "\n" + rest


def _render(groups, days, nfiles):
    lines = []
    rows = sorted(groups.items(), key=lambda kv: (-kv[1]["n"], kv[0]))
    if not rows:
        lines.append("permission-audit: no denied tool calls in the last %d days (%d transcript files read)." % (days, nfiles))
        return "\n".join(lines) + "\n"
    lines.append("permission-audit: %d denied tool calls in %d groups, last %d days (%d transcript files read)."
                 % (sum(g["n"] for _, g in rows), len(rows), days, nfiles))
    head = ["#", "count", "reason", "tool", "repo", "first", "last", "example"]
    table = []
    for i, ((reason, tool, repo), g) in enumerate(rows, 1):
        table.append([str(i), str(g["n"]), reason, tool, repo, g["first"].astimezone().strftime("%Y-%m-%d"),
                      g["last"].astimezone().strftime("%Y-%m-%d"), redact(g["cmd"]) or "-"])
    widths = [max(len(head[c]), *(len(r[c]) for r in table)) for c in range(len(head) - 1)]
    fmt = lambda r: "  ".join(r[c].ljust(widths[c]) for c in range(len(head) - 1)) + "  " + r[-1]
    lines.append(fmt(head))
    lines += [fmt(r) for r in table]
    lines.append("")
    lines.append("Fix hints:")
    for i, ((reason, tool, repo), g) in enumerate(rows, 1):
        lines.append("  %d. %s" % (i, hint(reason, tool, g["cmd"])))
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ settings lines (read only)

# spaces allowed inside the path, but a path starts at the line start, after a space, a quote or "(", and a space
# followed by "/" ends it (so "/bin/bash /path/.../bin/x.sh" pins the second path, not "/bin/bash /path")
PIN_RE = re.compile(r"(?:^|(?<=[\s\"'(]))((?:~|/)(?:(?!\s/)[^\"'()*&;|])*?/plugins/cache/auto-pipeline/auto-pipeline)/(\d+(?:\.\d+)*)(?=/)")
BROAD_RE = re.compile(r"^(?:Bash\((?:rm|sudo|chmod|chown|dd|mv|kill|pkill)(?::\*|\s*\*)?\)|Bash\(\*\)|Bash)$")


def _vkey(v):
    return tuple(int(x) for x in v.split("."))


def _repo_settings():
    """The current repo's .claude/settings.json and settings.local.json, and the main checkout's when it differs."""
    import subprocess
    tops = []
    cwd = os.getcwd()
    tops.append(cwd)
    try:
        r = subprocess.run(["git", "-C", cwd, "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-common-dir"], capture_output=True, text=True, timeout=10)
        lines = r.stdout.split("\n") if r.returncode == 0 else []
        if len(lines) >= 2 and lines[0]:
            tops = [lines[0]]
            common = lines[1] if os.path.isabs(lines[1]) else os.path.join(lines[0], lines[1])
            main = os.path.dirname(os.path.realpath(common))
            if os.path.realpath(main) != os.path.realpath(lines[0]):
                tops.append(main)
    except (OSError, ValueError):
        pass
    return [os.path.join(t, ".claude", n) for t in tops for n in ("settings.local.json", "settings.json")]


def settings_files():
    cfg = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    found = [os.path.join(cfg, "settings.json"), os.path.join(os.path.expanduser("~"), ".claude", "settings.json")]
    orca = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "orca", "claude-profiles")
    found += sorted(glob.glob(os.path.join(orca, "*", "home", "settings.json")))
    found += _repo_settings()
    out, seen = [], set()
    for f in found:
        if os.path.isfile(f):
            real = os.path.realpath(f)
            if real not in seen:
                seen.add(real)
                out.append(f)
    return out


def _version_problem(text):
    """None, or a short reason, when TEXT pins an auto-pipeline cache version folder that is gone or is not the newest."""
    soft = None
    for m in PIN_RE.finditer(text):
        folder, ver = m.group(1), m.group(2)
        if folder.startswith("~"):
            folder = os.path.expanduser("~") + folder[1:]
        if not os.path.isdir(folder + "/" + ver):
            return "pins %s, which no longer exists" % ver
        try:
            newest = max((d for d in os.listdir(folder) if re.fullmatch(r"\d+(?:\.\d+)*", d)), key=_vkey)
        except (OSError, ValueError):
            continue
        if _vkey(ver) < _vkey(newest):
            return "pins %s, older than %s installed" % (ver, newest)
        soft = "pinned: goes stale at the next update (pins %s)" % ver
    return soft


def settings_findings(files=None):
    """[(file, where, line, reason, fix)] for allow and statusLine lines. Never writes. Names only."""
    out = []
    for f in (settings_files() if files is None else files):
        try:
            with open(f, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        perms = data.get("permissions") if isinstance(data.get("permissions"), dict) else {}
        items = [("permissions.allow", l) for l in (perms.get("allow") or []) if isinstance(l, str)]
        sl = data.get("statusLine")
        if isinstance(sl, dict) and isinstance(sl.get("command"), str):
            items.append(("statusLine", sl["command"]))
        for where, line in items:
            reason = _version_problem(line)
            if reason and reason.startswith("pinned:"):
                out.append((f, where, line, reason, "run agent-init.sh --user-settings yes (version-free launcher)" if where == "statusLine" else "use * in place of the version (…/auto-pipeline/*/bin/…)"))
            elif reason:
                fix = ("run agent-init.sh --user-settings yes (rewrites the status line to the version-free launcher)"
                       if where == "statusLine" else "replace the version in the line with * (…/auto-pipeline/*/bin/…) or delete the line")
                out.append((f, where, line, reason, fix))
            elif where == "permissions.allow" and BROAD_RE.match(line.strip()):
                out.append((f, where, line, "broad: consider narrowing", "narrow it to the exact command or path you need"))
    return out


def render_settings(files=None):
    files = settings_files() if files is None else files
    if not files:
        return ""
    found = settings_findings(files)
    if not found:
        return "settings-lines: no stale or broad allow or statusLine lines (%d settings file%s read).\n" % (len(files), "" if len(files) == 1 else "s")
    lines = ["settings-lines: %d line%s to look at (read only, nothing written):" % (len(found), "" if len(found) == 1 else "s")]
    for f, where, line, reason, fix in found:
        lines.append("  %s [%s] %s -- %s" % (f, where, redact(line, 120), reason))
        lines.append("    fix: %s" % fix)
    return "\n".join(lines) + "\n"


def default_days():
    sys.dont_write_bytecode = True          # read only: no .pyc, not even under a temp HOME
    import agent_retention
    return max(1, min(DEFAULT_DAYS, agent_retention.days()))


def main(argv):
    days = None
    args = list(argv)
    while args:
        a = args.pop(0)
        if a == "--days" and args:
            val = args.pop(0)
        elif a.startswith("--days="):
            val = a.split("=", 1)[1]
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
        else:
            sys.stderr.write("agent-init.sh --permission-audit: unknown argument %s\n" % a)
            return 2
        try:
            days = int(val)
            if days < 1 or days > 36500:
                raise ValueError
        except ValueError:
            sys.stderr.write("agent-init.sh --permission-audit: --days needs a whole number from 1 to 36500\n")
            return 2
    if days is None:
        days = default_days()
    try:
        os.nice(10)
    except (OSError, AttributeError):
        pass
    try:
        groups, nfiles = audit(days)
    except OverflowError:
        sys.stderr.write("agent-init.sh --permission-audit: --days is too large\n")
        return 2
    sys.stdout.write(render_settings() + render(groups, days, nfiles))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
