#!/usr/bin/env python3
"""agent_privacy_scan: DIFF SCAN part that keeps private names out of a PUBLIC repo (public-repo-privacy-scan).

On a public origin the added lines of a diff are scanned for four kinds of private text:
  repo name    the folder names of the ceo_repos entries, the git folders next to this repo, the private_names fact
  memory file  the *.md names under any .../memory/ folder of the Claude config dirs
  home path    an absolute path under the owner's home that lies outside this repo
  settings     a line that looks like a copied allow rule or a statusLine command of a settings.json
One finding per hit: "privacy: <file>:<line> <category> <word cut to 3 chars>...". The report never prints a whole name.
The repo fact privacy_allow=<words> (comma list) lets a word pass.

Public or not: `gh repo view --json visibility`, cached one day in the git dir. gh missing or failing = public (fail closed).
A repo with no origin remote is never scanned: nothing can be pushed from it to a public place.
"""
import json
import os
import re
import subprocess
import time

CACHE_NAME = "agent_privacy_visibility.json"
CACHE_SECONDS = 86400
GENERIC = {"memory.md", "readme.md", "claude.md", "agents.md", "index.md", "todo.md"}

SETTINGS_RULES = (
    ("settings", "allow line", re.compile(
        r'^\s*"(?:Bash|Read|Edit|Write|MultiEdit|WebFetch|WebSearch|Glob|Grep|NotebookEdit|mcp__[\w.-]+)(?:\([^"]*\))?"\s*,?\s*$')),
    ("settings", "statusLine", re.compile(r'"statusLine"\s*:')),
    ("settings", "allow list", re.compile(r'"(?:allow|deny)"\s*:\s*\[')),
)


def _run(cmd, cwd, env, timeout=20):
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except Exception:
        return 127, ""


def has_origin(top, env=None):
    rc, out = _run(["git", "remote", "get-url", "origin"], top, env)
    return rc == 0 and bool(out.strip())


def _cache_path(top, env):
    rc, out = _run(["git", "rev-parse", "--git-common-dir"], top, env)
    if rc != 0 or not out.strip():
        return None
    d = out.strip()
    return os.path.join(d if os.path.isabs(d) else os.path.join(top, d), CACHE_NAME)


def is_public(top, env=None, now=None):
    """True when the origin is public, or when that cannot be told (fail closed)."""
    env = dict(os.environ if env is None else env)
    now = time.time() if now is None else now
    path = _cache_path(top, env)
    if path:
        try:
            with open(path, "r", encoding="utf-8") as fh:
                got = json.load(fh)
            if 0 <= now - float(got["ts"]) < CACHE_SECONDS and isinstance(got["public"], bool):
                return got["public"]
        except Exception:
            pass
    rc, out = _run([env.get("AGENT_PRIVACY_GH") or "gh", "repo", "view", "--json", "visibility"], top, env)
    if rc != 0:
        return True
    try:
        public = str(json.loads(out)["visibility"]).upper() == "PUBLIC"
    except Exception:
        return True
    if path:
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"ts": now, "public": public}, fh)
        except Exception:
            pass
    return public


def config_dirs(env):
    home = env.get("HOME") or os.path.expanduser("~")
    out = []
    for d in (env.get("CLAUDE_CONFIG_DIR"), os.path.join(home, ".claude")):
        if d and d not in out and os.path.isdir(d):
            out.append(d)
    return out


def memory_files(env, depth=5):
    """The *.md file names under any folder called memory below the config dirs."""
    names = set()
    for base in config_dirs(env):
        base_depth = base.rstrip("/").count("/")
        for dirpath, dirs, files in os.walk(base):
            if dirpath.count("/") - base_depth >= depth:
                dirs[:] = []
            dirs[:] = [d for d in dirs if d not in ("plugins", "node_modules", ".git")]
            if os.path.basename(dirpath) == "memory":
                names.update(f for f in files if f.endswith(".md"))
    return names


def _split(value):
    return [i.strip() for i in (value or "").split(",") if i.strip()]


def repo_names(top, main_root, conf):
    """The names of the owner's other repos: ceo_repos folders, git folders next to this repo, the private_names fact."""
    own = {os.path.basename(os.path.realpath(p)).lower() for p in (top, main_root)}
    names = set(_split(conf.get("private_names", "")))
    for p in _split(conf.get("ceo_repos", "")):
        names.add(os.path.basename(p.rstrip("/")))
    parent = os.path.dirname(os.path.realpath(main_root))
    try:
        for entry in os.listdir(parent):
            if os.path.exists(os.path.join(parent, entry, ".git")):
                names.add(entry)
    except OSError:
        pass
    return {n for n in names if len(n) >= 3 and n.lower() not in own}


def needle(text):
    return re.compile(r"(?<![A-Za-z0-9_-])" + re.escape(text) + r"(?![A-Za-z0-9_-])", re.I)


def cut(word):
    return word[:3] + "…"


def scan(top, main_root, conf, added, env=None):
    """Findings for {path: [(line no, text)]} of added lines. Names are looked up only when a line is there."""
    env = dict(os.environ if env is None else env)
    if not any(added.values()):
        return []
    allow = {w.lower() for w in _split(conf.get("privacy_allow", ""))}
    tracked = set()
    rc, out = _run(["git", "ls-files"], top, env)
    if rc == 0:
        tracked = {os.path.basename(p).lower() for p in out.splitlines()}
    repos = repo_names(top, main_root, conf)
    mems = {m for m in memory_files(env) if m.lower() not in GENERIC and m.lower() not in tracked and len(m) >= 5}
    probes = [("repo name", n, needle(n)) for n in sorted(repos)] + [("memory file", m, needle(m)) for m in sorted(mems)]
    home = (env.get("HOME") or os.path.expanduser("~")).rstrip("/")
    inside = [os.path.realpath(p).rstrip("/") + "/" for p in (top, main_root)]
    home_rx = re.compile(re.escape(home) + r"(/[^\s\"'`)>\]]*)") if home and home != "/" else None
    findings = []
    for path in sorted(added):
        for no, text in added[path]:
            hits = []
            for cat, word, rx in probes:
                if rx.search(text):
                    hits.append((cat, word))
            if home_rx:
                for m in home_rx.finditer(text):
                    full = home + m.group(1)
                    real = os.path.realpath(full).rstrip("/") + "/"
                    if any(real.startswith(i) for i in inside):
                        continue
                    hits.append(("home path", m.group(1).lstrip("/") or "/"))
            for cat, label, rx in SETTINGS_RULES:
                if rx.search(text):
                    hits.append((cat, label))
            for cat, word in hits:
                if word.lower() in allow:
                    continue
                findings.append("privacy: %s:%d %s %s" % (path, no, cat, cut(word)))
    return findings


def diff_findings(top, main_root, conf, added, env=None):
    """The entry point of DIFF SCAN: [] for a private or origin-less repo, else scan()."""
    try:
        if not any(added.values()) or not has_origin(top, env):
            return []
        if not is_public(top, env):
            return []
        return scan(top, main_root, conf, added, env)
    except Exception as exc:    # never break DIFF SCAN itself, but never pass silently
        return ["privacy: scan failed (%s)" % type(exc).__name__]
