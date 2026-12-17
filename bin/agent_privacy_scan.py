#!/usr/bin/env python3
"""agent_privacy_scan: DIFF SCAN part that keeps private names out of a PUBLIC repo (public-repo-privacy-scan).

On a public origin the added lines of a diff are scanned for four kinds of private text:
  repo name    the folder names of the ceo_repos entries, the git folders next to this repo (two levels), the names of
               the other git remotes, the private_names fact (read from the untracked agent.conf or the user file, never
               published; a private_names in the tracked agent_repo.conf is still used, with one warning)
  memory file  the *.md names under any .../memory/ folder of the Claude config dirs
  home path    a path under the owner's home (/Users/<name>/..., ~/..., $HOME/...) that lies outside this repo, a permission
               rule like Bash(...) too; only ~/ and $HOME/ paths into OWN_FOLDERS (the plugin's own dot-folders) pass
  settings     a line that looks like a copied allow rule or a statusLine command of a settings.json
One finding per hit: "privacy: <file>:<line> <category> <word cut to 3 chars>...". The report never prints a whole name
(a name of 3 characters shows 1). A new file's path is scanned too (line 0; the name is cut inside the printed path).
The repo fact privacy_allow=<words> (comma list) lets a word pass.

Public or not: `gh repo view --json visibility`, cached one day in the git dir. gh missing or failing = public (fail closed).
A repo with no origin remote is never scanned: nothing can be pushed from it to a public place.
"""
import json
import os
import re
import subprocess
import sys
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


_WARNED = []


def _conf_values(path, key):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                if "=" in line and not line.lstrip().startswith("#"):
                    k, v = line.split("=", 1)
                    if k.strip() == key:
                        return _split(v)
    except OSError:
        pass
    return []


def private_names(top, main_root, conf, env):
    """The private_names fact from untracked places: agent.conf next to the repo, the user file. A value in the
    tracked agent_repo.conf (conf) is still used, with one warning per run."""
    names = []
    for root in {top, main_root}:
        names += _conf_values(os.path.join(root, "agent.conf"), "private_names")
    home = env.get("HOME") or os.path.expanduser("~")
    user = env.get("AUTO_PIPELINE_USER_CONF") or os.path.join(home, ".claude", "auto-pipeline.conf")
    names += _conf_values(user, "private_names")
    old = _split(conf.get("private_names", ""))
    if old and not _WARNED:
        _WARNED.append(1)
        sys.stderr.write("privacy: private_names is in the tracked agent_repo.conf, which publishes the names; move it "
                         "to agent.conf (git-ignored) or the user file\n")
    return names + old


def _git_dirs(parent, depth):
    """Names of the folders with a .git below PARENT, up to DEPTH levels."""
    out = []
    try:
        for entry in os.listdir(parent):
            path = os.path.join(parent, entry)
            if os.path.exists(os.path.join(path, ".git")):
                out.append(entry)
            elif depth > 1 and os.path.isdir(path) and not entry.startswith("."):
                out += _git_dirs(path, depth - 1)
    except OSError:
        pass
    return out


def other_remotes(top, env):
    """Repo names from the URLs of every git remote but origin."""
    rc, out = _run(["git", "remote", "-v"], top, env)
    names = set()
    for line in out.splitlines() if rc == 0 else []:
        parts = line.split()
        if len(parts) >= 2 and parts[0] != "origin":
            base = re.split(r"[/:]", parts[1].rstrip("/"))[-1]
            names.add(base[:-4] if base.endswith(".git") else base)
    return names


def repo_names(top, main_root, conf, env=None):
    """The names of the owner's other repos: ceo_repos folders, git folders next to this repo (two levels),
    other remotes, the private_names fact."""
    env = dict(os.environ if env is None else env)
    own = {os.path.basename(os.path.realpath(p)).lower() for p in (top, main_root)}
    names = set(private_names(top, main_root, conf, env))
    for p in _split(conf.get("ceo_repos", "")):
        names.add(os.path.basename(p.rstrip("/")))
    names.update(_git_dirs(os.path.dirname(os.path.realpath(main_root)), 2))
    names.update(other_remotes(top, env))
    return {n for n in names if len(n) >= 3 and n.lower() not in own}


# The plugin's own dot-folders under home (from what the tracked files use): ~/ and $HOME/ paths into them pass.
OWN_FOLDERS = (".claude", ".auto-pipeline", ".cache/agent-city", ".local/bin", ".gradle", ".config/google-chrome",
               ".config/microsoft-edge", ".zshrc")


def own_folder(rest):
    """True when REST (the part after ~ or $HOME) lies in one of OWN_FOLDERS."""
    return any(rest == "/" + f or rest.startswith("/" + f + "/") for f in OWN_FOLDERS)


def needle(text):
    return re.compile(r"(?<![A-Za-z0-9_])" + re.escape(text) + r"(?![A-Za-z0-9_-])", re.I)


def cut(word):
    """The first 3 characters; a word of 3 or fewer is masked more (never printed whole)."""
    return word[:min(3, max(1, len(word) - 2))] + "…"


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
    repos = repo_names(top, main_root, conf, env)
    mems = {m for m in memory_files(env) if m.lower() not in GENERIC and m.lower() not in tracked and len(m) >= 5}
    probes = [("repo name", n, needle(n)) for n in sorted(repos)] + [("memory file", m, needle(m)) for m in sorted(mems)]
    home = (env.get("HOME") or os.path.expanduser("~")).rstrip("/")
    inside = [os.path.realpath(p).rstrip("/") + "/" for p in (top, main_root)]
    tail = r"(/[^\s\"'`)>\]]*)"
    home_rx = re.compile(r"(?:" + (re.escape(home) + "|" if home and home != "/" else "") + r"(?<![\w$~])~|\$\{?HOME\}?)" + tail)
    findings = []
    for path in sorted(added):
        if not added[path]:
            continue
        shown = path
        for cat, word, rx in probes:     # every private name inside a printed path is cut, not only the first
            shown = rx.sub(cut(word), shown)
        for cat, word, rx in probes:     # a new file's path is scanned too
            if rx.search(path) and word.lower() not in allow:
                findings.append("privacy: %s:0 %s %s" % (shown, cat, cut(word)))
        for no, text in added[path]:
            hits = []
            for cat, word, rx in probes:
                if rx.search(text):
                    hits.append((cat, word))
            for m in home_rx.finditer(text):
                rest = m.group(1)
                lead = m.group(0)[:len(m.group(0)) - len(rest)]
                if lead.startswith(("~", "$")) and own_folder(rest):
                    continue                  # the plugin's own dot-folder (tilde forms only); names are still probed
                full = (home + rest) if lead.startswith(("~", "$")) else m.group(0)
                real = os.path.realpath(full).rstrip("/") + "/"
                if any(real.startswith(i) for i in inside):
                    continue
                hits.append(("home path", rest.lstrip("/") or "/"))
            for cat, label, rx in SETTINGS_RULES:
                if rx.search(text):
                    hits.append((cat, label))
            for cat, word in hits:
                if word.lower() in allow:
                    continue
                findings.append("privacy: %s:%d %s %s" % (shown, no, cat, cut(word)))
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
