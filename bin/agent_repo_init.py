#!/usr/bin/env python3
"""agent_repo_init.py: write or complete agent_repo.conf (v1) in a project root.

    agent_repo_init.py <root> [--no-measure] [--no-branch] [--cap <percent>] [--resources <agent-resources.sh>]

Called by agent-init.sh. Scans the tracked files (git ls-files) and the NAMES in .secrets/
(never their contents). Missing file: writes version 1 with every key, the edge= lines that
fit and the last 20 "# fix:" subjects. Present file: adds only the missing keys at the end,
never changes a value that is set, never adds edge= or "# fix:" lines. One stdout line per
thing done. Python 3.9, stdlib only. See requirements/check-blocks.md section 3, C4, and the
"C4 measure" line of section 11.
"""

import math
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HEADER = ("# agent_repo.conf: this repo's own facts (check-blocks). Written by agent-init.sh, "
          "kept up to date by agents; a human may edit it, never has to.")
KEYS = ["version", "core_paths", "guard_tests", "build_cmd", "related_cmd", "full_cmd", "test_config",
        "data_scripts", "real_data"]
MEASURED = ["build_seconds", "build_mb", "guard_seconds"]
CODE_EXT = (".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".dart", ".rb", ".java", ".kt",
            ".php", ".cs", ".swift", ".rs", ".sql", ".vue", ".svelte", ".sh")
TEST_DIRS = ("tests", "test", "__tests__", "spec", "specs", "e2e")
TEST_FILE = re.compile(r"(^test_.*\.py$)|(_test\.(py|go|dart|rb)$)|(\.(test|spec)\.[cm]?[jt]sx?$)|(_spec\.rb$)")
GUARD = re.compile(r"os\.walk|\.rglob\(|glob[^\n]*\*\*|git['\",\s]+ls-files|readdirSync[^\n]*recursive")
CORE_NAMES = {"auth", "permission", "permissions", "acl", "role", "roles", "money", "payment", "payments",
              "billing", "ledger", "journal", "invoice", "invoices", "migrations"}
EDGES = [
    ("empty value", None),
    ("more than one page", re.compile(r"paginat|page_?size|per_?page|next_?page|\boffset\b|\blimit\b|cursor", re.I)),
    ("deleted rows", re.compile(r"deleted_?at|is_?deleted|soft.?delete|paranoid", re.I)),
    ("invalid input", None),
    ("day boundary in local time", re.compile(
        r"timezone|\btz\b|tzinfo|zoneinfo|pytz|utcOffset|toLocale|Intl\.DateTimeFormat|dayjs|moment|date-fns"
        r"|new Date\(|Asia/|America/|Europe/|Africa/|Australia/", re.I)),
    ("double submit", re.compile(r"onsubmit|<form\b|type=.submit|\.submit\(|handlesubmit", re.I)),
    ("large size", re.compile(r"export_\w|export[A-Z]\w|csv|xlsx|upload|download|bulk", re.I)),
]


def run(args, cwd, timeout=60):
    try:
        r = subprocess.run(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout)
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def tracked(root):
    out = run(["git", "ls-files", "-z"], root)
    return sorted(p for p in out.split("\0") if p and os.path.isfile(os.path.join(root, p)))


def read(root, rel, limit=200000):
    try:
        with open(os.path.join(root, rel), "rb") as fh:
            return fh.read(limit).decode("utf-8", "replace")
    except OSError:
        return ""


def is_test(path):
    parts = path.split("/")
    return any(p in TEST_DIRS for p in parts[:-1]) or bool(TEST_FILE.search(parts[-1]))


def py_module(path):
    return path[:-3].replace("/", ".")


def read_json(root, rel):
    import json
    try:
        data = json.loads(read(root, rel, 2000000))
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def detect_commands(root, files):
    """-> (build_cmd, related_cmd, full_cmd)"""
    names = set(files)
    has = lambda n: n in names  # noqa: E731
    if has("pubspec.yaml") and "flutter" in read(root, "pubspec.yaml"):
        return "flutter analyze", "flutter test -j 2 {tests}", "flutter test -j 2"
    if has("go.mod"):
        return "go vet ./...", "go test ./...", "go test ./..."
    if has("package.json"):
        pkg = read_json(root, "package.json")
        scripts = pkg.get("scripts") if isinstance(pkg.get("scripts"), dict) else {}
        deps = {}
        for k in ("dependencies", "devDependencies"):
            if isinstance(pkg.get(k), dict):
                deps.update(pkg[k])
        test_script = str(scripts.get("test", ""))
        build = []
        if "lint" in scripts:
            build.append("npm run lint")
        if "typecheck" in scripts:
            build.append("npm run typecheck")
        elif has("tsconfig.json"):
            build.append("npx tsc --noEmit")
        related = full = ""
        if "vitest" in deps or "vitest" in test_script:
            related, full = "npx vitest run {tests}", "npx vitest run"
        elif "jest" in deps or "jest" in test_script:
            related, full = "npx jest --maxWorkers=2 {tests}", "npx jest --maxWorkers=2"
        elif test_script:
            full = "npm test"
        if build or related or full:
            return " && ".join(build), related, full
    pys = [f for f in files if f.endswith(".py")]
    if pys:
        dirs = set()
        for f in pys:
            top = f.split("/")[0]
            if "/" in f and not top.startswith(".") and top not in ("node_modules", "venv", "env"):
                dirs.add(top)
            elif "/" not in f:
                dirs.add(f)
        build = "python3 -m compileall -q " + " ".join(sorted(dirs))
        pytest = any(has(n) for n in ("pytest.ini", "conftest.py", "tests/conftest.py"))
        for n in ("pyproject.toml", "setup.cfg", "tox.ini", "requirements.txt", "requirements-dev.txt"):
            if not pytest and has(n) and "pytest" in read(root, n):
                pytest = True
        if not pytest:
            pytest = any(re.search(r"^\s*(import|from)\s+pytest\b", read(root, f), re.M)
                         for f in pys if is_test(f))
        if pytest:
            return build, "python3 -m pytest {tests}", "python3 -m pytest"
        if any(f.startswith("tests/") for f in pys):
            full = "python3 -m unittest discover -s tests -t ."
        else:
            full = "python3 -m unittest discover"
        return build, "python3 -m unittest {modules}", full
    return "", "", ""


def detect_guards(root, files):
    out = []
    for f in files:
        if is_test(f) and f.endswith(CODE_EXT) and GUARD.search(read(root, f)):
            out.append(f)
    return sorted(out)


def detect_core(files):
    out = []
    for f in files:
        if is_test(f):
            continue
        parts = f.split("/")
        for i, part in enumerate(parts):
            last = i == len(parts) - 1
            stem = os.path.splitext(part)[0] if last else part
            if stem.lower() in CORE_NAMES:
                glob = f if last else "/".join(parts[:i + 1]) + "/"
                if re.search(r"\s", glob):
                    break
                if not any(glob.startswith(g) for g in out if g.endswith("/")):
                    out = [g for g in out if not (g.startswith(glob) and glob.endswith("/"))]
                    if glob not in out:
                        out.append(glob)
                break
    return sorted(out)[:30]


def detect_edges(root, files):
    code = [f for f in files if f.endswith(CODE_EXT) and not is_test(f)][:3000]
    texts = None
    out = []
    for name, rx in EDGES:
        if rx is None:
            out.append(name)
            continue
        if texts is None:
            texts = [read(root, f) for f in code]
        if any(rx.search(t) for t in texts):
            out.append(name)
    return out


PROD_KEY_RX = re.compile(r"^\s*(?:export\s+)?([A-Za-z0-9_.\-]+)\s*[=:]")


def is_prod_db_key(name):
    """PROD or PRODUCTION as a whole part of the key name (split at _ . -) together with a DATABASE, DB or URL part.
    PRODUCT_API_URL and REPRODUCE_URL do not count."""
    parts = [x.upper() for x in re.split(r"[_.\-]", name) if x]
    return any(x in ("PROD", "PRODUCTION") for x in parts) and any(x in ("DATABASE", "DB", "URL") for x in parts)


ENV_SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "vendor", "dist", "build", ".next", "__pycache__"}
ENV_SAMPLE_RX = re.compile(r"example|sample|template|dist$", re.I)


def env_prod_key(path):
    """The first KEY NAME in an .env file that holds PROD or PRODUCTION together with DATABASE, DB or URL, else "".
    Only the text before the = is looked at: a value is never kept, returned or printed."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for n, line in enumerate(fh):
                if n > 2000:
                    break
                m = PROD_KEY_RX.match(line)
                if m and is_prod_db_key(m.group(1)):
                    return m.group(1)
    except OSError:
        pass
    return ""


def detect_real_data(root):
    d = os.path.join(root, ".secrets")
    try:
        names = sorted(os.listdir(d))
    except OSError:
        names = []
    for n in names:
        if os.path.isfile(os.path.join(d, n)) and re.search(r"readonly|read_only|_ro(?![a-z0-9])", n, re.I):
            return ".secrets/" + n
    # .env files (root and up to 3 levels down): by KEY NAME only, e.g. DATABASE_URL_PROD, DB_PROD_HOST
    base = os.path.abspath(root)
    for cur, dirs, files in os.walk(base):
        depth = cur[len(base):].count(os.sep)
        dirs[:] = sorted(x for x in dirs if x not in ENV_SKIP_DIRS and not (x.startswith(".") and x != ".secrets")) if depth < 3 else []
        for f in sorted(files):
            if f == ".env" or (f.startswith(".env.") and not ENV_SAMPLE_RX.search(f)):
                key = env_prod_key(os.path.join(cur, f))
                if key:
                    return "%s:%s" % (os.path.relpath(os.path.join(cur, f), base), key)
    return "none"


PROD_ASKED = "agent_prod_db_asked"


def prod_marker(root):
    """The ask marker: in the git dir, else (not a git repo) under <root>/.claude/."""
    gd = git_ok(root, "rev-parse", "--git-common-dir").strip()
    if gd:
        gd = gd if os.path.isabs(gd) else os.path.join(root, gd)
        return os.path.join(gd, PROD_ASKED)
    return os.path.join(root, ".claude", PROD_ASKED)


def prod_state(root):
    """known | asked | unknown: unknown = nothing detected, no real_data set and the owner not yet asked."""
    path = os.path.join(root, "agent_repo.conf")
    try:
        with open(path) as fh:
            for line in fh:
                m = re.match(r"^\s*real_data\s*=\s*(.*?)\s*$", line)
                if m and m.group(1) not in ("", "none"):
                    return "known"
    except OSError:
        pass
    if detect_real_data(root) != "none":
        return "known"
    if os.path.exists(prod_marker(root)):
        return "asked"
    return "unknown"


def prod_answer(root, yes):
    """Record the owner's answer once (a marker in the git dir) and, on yes, set real_data in agent_repo.conf."""
    marker = prod_marker(root)
    try:
        os.makedirs(os.path.dirname(marker), exist_ok=True)
        with open(marker, "w") as fh:
            fh.write("yes\n" if yes else "no\n")
    except OSError:
        pass
    if not yes:
        return
    path = os.path.join(root, "agent_repo.conf")
    try:
        with open(path) as fh:
            lines = fh.read().splitlines()
    except OSError:
        lines = []
    out, done = [], False
    for line in lines:
        if re.match(r"^\s*real_data\s*=", line):
            if not done:
                out.append("real_data=owner-said-yes")
                done = True
            continue
        out.append(line)
    if not done:
        out.append("real_data=owner-said-yes")
    with open(path, "w") as fh:
        fh.write("\n".join(out) + "\n")


def git_ok(root, *args):
    return run(["git", "-C", root] + list(args), root)


def first_line(raw):
    lines = raw.decode(errors="replace").strip().splitlines() if isinstance(raw, bytes) else str(raw).strip().splitlines()
    return lines[0].strip() if lines else "unknown"


def push_reason(raw, name):
    """Why a push was refused, in words: a rejected push, else git's error:/fatal: line, else its first line."""
    text = raw.decode(errors="replace") if isinstance(raw, bytes) else str(raw)
    low = text.lower()
    if "rejected" in low or "non-fast-forward" in low or "fetch first" in low:
        return ("the remote has commits this clone does not have (fetch and merge origin/%s first)" % name)
    for line in text.splitlines():
        if line.strip().startswith(("error:", "fatal:")):
            return line.strip()
    return first_line(text)


def ensure_working_branch(root, conf_text, out):
    """Create, when missing, the working branch (per person, agent_conf.working_branch) from the production
    branch and push it when origin exists. A new repo (agent_repo.conf and agent_todo.txt not tracked) is switched to it; a repo
    that already uses the plugin gets the start's WORKING BRANCH line instead. No worktree."""
    try:
        import agent_conf
        name = agent_conf.working_branch(root, derive=True)
    except Exception:
        return
    prod = agent_conf.production_branch(root)
    ref = "refs/heads/" + name
    created = False
    if git_ok(root, "rev-parse", "--verify", "-q", ref).strip():
        out.append("working branch: kept %s" % name)
    elif git_ok(root, "rev-parse", "--verify", "-q", "refs/remotes/origin/" + name).strip():
        r = subprocess.run(["git", "-C", root, "branch", "--track", name, "origin/" + name],
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if r.returncode != 0 and not git_ok(root, "rev-parse", "--verify", "-q", ref).strip():
            out.append("working branch: not created: %s" % first_line(r.stderr))
            return
        out.append("working branch: tracking origin/%s" % name)
    else:
        base = prod if git_ok(root, "rev-parse", "--verify", "-q", "refs/heads/" + prod).strip() else \
            ("origin/" + prod if git_ok(root, "rev-parse", "--verify", "-q", "refs/remotes/origin/" + prod).strip() else "")
        if not base:
            return
        r = subprocess.run(["git", "-C", root, "branch", name, base], stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE)
        if r.returncode != 0 and not git_ok(root, "rev-parse", "--verify", "-q", ref).strip():
            out.append("working branch: not created: %s" % first_line(r.stderr))
            return
        created = True
        out.append("working branch: created %s from %s" % (name, prod))
    cur = git_ok(root, "symbolic-ref", "--short", "-q", "HEAD").strip()
    # F4: a repo that already uses the plugin has agent_repo.conf or agent_todo.txt tracked (never a local file)
    new_repo = not git_ok(root, "ls-files", "--", "agent_repo.conf", "agent_todo.txt").strip()
    if cur == name:
        out.append("checkout: on %s" % name)
    elif new_repo:
        r = subprocess.run(["git", "-C", root, "switch", "-q", name], stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE)
        if r.returncode == 0:
            out.append("checkout: switched to %s" % name)
        else:
            out.append("checkout: not switched to %s (git refused: %s)" % (name, first_line(r.stderr)))
    else:
        tail = ("switch the main checkout to %s at a quiet point (no uncommitted work, no merge running): "
                "git switch %s" % (name, name))
        out.append("WORKING BRANCH: " + ("created %s from %s; " % (name, prod) if created else "") + tail)
    if git_ok(root, "remote", "get-url", "origin").strip():
        p = subprocess.run(["git", "-C", root, "push", "-q", "-u", "origin", name],
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if p.returncode != 0:
            out.append("working branch: not pushed: %s" % push_reason(p.stderr, name))


def fix_subjects(root):
    out = run(["git", "log", "--format=%s", "-n", "2000"], root)
    subs = [s.strip() for s in out.splitlines() if re.match(r"(fix|bug|hotfix)\b", s.strip(), re.I)]
    return subs[:20]


def parse(text):
    """-> dict of the keys present (last value wins)."""
    have = {}
    for line in text.splitlines():
        if line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        have[k.strip()] = v
    return have


def over_cap(resources, cap):
    """-> a 'RAM 95% over the 80% cap' string, or ''."""
    if not resources or not os.path.exists(resources):
        return ""
    script = '. "$1"; RAM_USED=$(ram_used); CPU_USED=$(cpu_used); echo "$RAM_USED $CPU_USED"'
    try:
        r = subprocess.run(["bash", "-c", script, "bash", resources], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=60)
        ram, cpu = [int(x) for x in r.stdout.decode().split()[:2]]
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""
    if ram > cap:
        return "RAM %d%% over the %d%% cap" % (ram, cap)
    if cpu > cap:
        return "CPU %d%% over the %d%% cap" % (cpu, cap)
    return ""


def timed(cmd, root, cap_s):
    """Run cmd once. -> (seconds, max_mb or None, hit_cap)"""
    tfile = tempfile.mktemp(prefix="agent-repo-time-")
    wrapped = ["sh", "-c", cmd]
    flag = "-l" if sys.platform == "darwin" else "-v"
    if os.path.exists("/usr/bin/time"):
        wrapped = ["/usr/bin/time", flag, "-o", tfile, "sh", "-c", cmd]
    start = time.time()
    hit = False
    proc = subprocess.Popen(wrapped, cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        proc.wait(timeout=cap_s)
    except subprocess.TimeoutExpired:
        hit = True
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        proc.wait()
    secs = time.time() - start
    mb = None
    if not hit:
        try:
            with open(tfile) as fh:
                text = fh.read()
            m = re.search(r"(\d+)\s+maximum resident set size", text)
            if m:
                mb = int(m.group(1)) / 1048576.0
            else:
                m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", text)
                if m:
                    mb = int(m.group(1)) / 1024.0
        except OSError:
            pass
    try:
        os.unlink(tfile)
    except OSError:
        pass
    return secs, (max(1, int(round(mb))) if mb is not None else None), hit


def module_cmd(related, guards):
    guards = [g.strip() for g in guards]        # the command goes to sh -c: each path and module is one quoted word
    mods = " ".join(shlex.quote(py_module(g) if g.endswith(".py") else g) for g in guards)
    return related.replace("{modules}", mods).replace("{tests}", " ".join(shlex.quote(g) for g in guards))


def measure(root, have, no_measure, cap, resources, cap_s, out):
    """-> list of lines to add (keys not in have). Prints its own stdout lines into out."""
    need_build = bool(have.get("build_cmd", "").strip()) and "build_seconds" not in have
    need_mb = bool(have.get("build_cmd", "").strip()) and "build_mb" not in have and "build_seconds" not in have
    guards = [g for g in have.get("guard_tests", "").split(",") if g.strip()]
    need_guard = bool(guards) and bool(have.get("related_cmd", "").strip()) and "guard_seconds" not in have
    if no_measure or not (need_build or need_guard):
        return []
    why = over_cap(resources, cap)
    if why:
        out.append("agent_repo.conf: not measured: " + why)
        return []
    lines = []
    if need_build:
        secs, mb, hit = timed(have["build_cmd"], root, cap_s)
        if hit:
            lines += ["# heavy: hit the %d s cap" % cap_s, "build_seconds=%d" % cap_s]
            out.append("agent_repo.conf: measured build %d s (hit the cap)" % cap_s)
        else:
            n = int(math.ceil(secs))
            lines.append("build_seconds=%d" % n)
            if mb is not None and need_mb:
                lines.append("build_mb=%d" % mb)
            out.append("agent_repo.conf: measured build %d s" % n)
    if need_guard:
        secs, _mb, hit = timed(module_cmd(have["related_cmd"], guards), root, cap_s)
        if hit:
            lines += ["# heavy: hit the %d s cap" % cap_s, "guard_seconds=%d" % cap_s]
            out.append("agent_repo.conf: measured guard %d s (hit the cap)" % cap_s)
        else:
            n = int(math.ceil(secs))
            lines.append("guard_seconds=%d" % n)
            out.append("agent_repo.conf: measured guard %d s" % n)
    return lines


def main(argv):
    if not argv:
        sys.stderr.write("usage: agent_repo_init.py <root> [--no-measure] [--cap <pct>] [--resources <file>]\n")
        return 2
    root = argv[0]
    if "--prod-state" in argv:
        print(prod_state(root))
        return 0
    if "--prod-answer" in argv:
        prod_answer(root, argv[argv.index("--prod-answer") + 1:][:1] == ["yes"])
        return 0
    no_measure = "--no-measure" in argv
    cap, resources = 80, ""
    if "--cap" in argv:
        try:
            cap = int(argv[argv.index("--cap") + 1])
        except (IndexError, ValueError):
            pass
    if "--resources" in argv:
        try:
            resources = argv[argv.index("--resources") + 1]
        except IndexError:
            pass
    try:
        cap_s = int(os.environ.get("AGENT_INIT_MEASURE_CAP_S", "120"))
    except ValueError:
        cap_s = 120
    cap_s = max(cap_s, 1)

    path = os.path.join(root, "agent_repo.conf")
    exists = os.path.exists(path)
    old = ""
    if exists:
        with open(path) as fh:
            old = fh.read()
    have = parse(old)

    files = tracked(root)
    build, related, full = detect_commands(root, files)
    guards = detect_guards(root, files)
    values = {
        "version": "1",
        "core_paths": ",".join(detect_core(files)),
        "guard_tests": ",".join(guards),
        "build_cmd": build,
        "related_cmd": related,
        "full_cmd": full,
        "test_config": "",
        "data_scripts": "",
        "real_data": detect_real_data(root),
    }
    # one scan serves both: the keys the file lacks, then the measure of the keys it still lacks
    added = [k for k in KEYS if k not in have]
    merged = dict(have)
    for k in added:
        merged[k] = values[k]
    out = []
    extra = measure(root, merged, no_measure, cap, resources, cap_s, out)
    key_lines = ["%s=%s" % (k, values[k]) for k in added]

    if not exists:
        lines = [HEADER] + key_lines + extra
        lines += ["edge=" + e for e in detect_edges(root, files)]
        lines += ["# fix: " + s for s in fix_subjects(root)]
        with open(path, "w") as fh:
            fh.write("\n".join(lines) + "\n")
        out.insert(0, "agent_repo.conf: written (version 1)")
    else:
        add_lines = key_lines + extra
        if add_lines:
            with open(path, "a") as fh:
                if old and not old.endswith("\n"):
                    fh.write("\n")
                fh.write("\n".join(add_lines) + "\n")
        for k in added:
            out.append("agent_repo.conf: added " + k)
        for l in extra:
            if not l.startswith("#"):
                out.append("agent_repo.conf: added " + l.split("=", 1)[0])
        if not add_lines:
            out.append("agent_repo.conf: kept")
    try:
        with open(path) as fh:
            if "--no-branch" not in argv:
                ensure_working_branch(root, fh.read(), out)
    except Exception:
        pass
    for line in out:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
