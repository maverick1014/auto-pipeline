"""Static lint of a repo's rule docs (requirements/repo-rules.md, Checks item 1).

usage: agent-rules-lint.sh [--root <dir>] [--json] [--hints]

Scans CLAUDE.md, AGENTS.md, ARCHITECTURE.md, UI_STANDARD.md, CODING_STANDARDS.md,
GLOSSARY.md, docs/adr/*.md, .claude/rules/*.md and nested */CLAUDE.md, or exactly the globs of the repo fact `rule_docs` when set. One line per
finding, `<file>[:line]: <finding>`, repo-relative paths only. A `hint:` line shows only with --hints and never
changes the exit code. Exit 0 no findings, 1 findings, 2 usage.
"""
import glob
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agent_conf  # noqa: E402

USAGE = "usage: agent-rules-lint.sh [--root <dir>] [--json] [--hints]"
ROOT_DOCS = ["CLAUDE.md", "AGENTS.md", "ARCHITECTURE.md", "UI_STANDARD.md", "CODING_STANDARDS.md", "GLOSSARY.md"]
SKIP_DIRS = {"node_modules", ".git", "build", "dist", "vendor", "target", "out", ".next", "worktrees", "__pycache__", ".venv", "venv"}
# first path segments that are build output or scratch: a path under them may be generated, so never "stale"
GENERATED = {"dist", "build", "out", "target", "node_modules", "vendor", "coverage", "tmp", "temp", ".next", ".cache", "__pycache__"}
EXTS = set("""md txt json yaml yml toml ini cfg conf env lock js jsx mjs cjs ts tsx py rb go rs java kt swift dart php c h cpp hpp cs
sh bash zsh sql html htm css scss sass less svg png jpg jpeg gif ico webp pdf xml gradle plist proto graphql vue svelte mdx csv""".split())
DOT_OK = (".claude", ".github", ".env", ".git")
MAX_LINES = 200
ENFORCER = re.compile(r"\b(hooks?|lint\w*|tests?|CI|eslint|pre-commit|prettier|tsc|typecheck)\b|\bci\b", re.I)
RULE_WORD = re.compile(r"\b(always|never|must)\b", re.I)
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
TICK = re.compile(r"`([^`\n]+)`")
PLAIN_PATH = re.compile(r"^[A-Za-z0-9_.@\-/]+$")


def conf_facts(root):
    """The repo facts of agent_repo.conf, read through agent_conf (spaces around the key, last line wins)."""
    try:
        return agent_conf.repo_conf(root)[0]
    except Exception:
        return {}


def expand_docs(root, globs):
    """Repo-relative files matching the globs, in glob order, no repeats."""
    out, seen = [], set()
    for g in globs:
        for p in sorted(glob.glob(os.path.join(glob.escape(root), g), recursive=True)):
            if os.path.isfile(p) or os.path.islink(p):
                rel = os.path.relpath(p, root).replace(os.sep, "/")
                if rel not in seen:
                    seen.add(rel)
                    out.append(rel)
    return out


def rule_doc_globs(root):
    """The repo fact rule_docs as a list; [] = the default set."""
    return [g.strip() for g in conf_facts(root).get("rule_docs", "").split(",") if g.strip()]


def under_agents(doc):
    return "agents" in doc.split("/")[:-1]


def is_skill(doc):
    return re.match(r"^(\.claude/)?skills/[^/]+/SKILL\.md$", doc) is not None


def find_docs(root):
    globs = rule_doc_globs(root)
    if globs:
        return expand_docs(root, globs)
    found = [n for n in ROOT_DOCS if os.path.lexists(os.path.join(root, n))]
    for sub in ("docs/adr", ".claude/rules"):
        d = os.path.join(root, sub)
        if os.path.isdir(d):
            for n in sorted(os.listdir(d)):
                if n.endswith(".md") and os.path.isfile(os.path.join(d, n)):
                    found.append(sub + "/" + n)
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if d not in SKIP_DIRS and not os.path.islink(os.path.join(dp, d)))
        if dp != root and "CLAUDE.md" in fns:
            found.append(os.path.relpath(os.path.join(dp, "CLAUDE.md"), root).replace(os.sep, "/"))
    seen, out = set(), []
    for f in found:
        if f not in seen:
            seen.add(f)
            out.append(f)
    return out


def read_lines(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read().splitlines()
    except OSError:
        return []


def prose(lines):
    """(lineno, text) of the lines outside fenced code blocks."""
    out, fence = [], False
    for i, l in enumerate(lines, 1):
        if l.lstrip().startswith(("```", "~~~")):
            fence = not fence
            continue
        if not fence:
            out.append((i, l))
    return out


def links_to_claude(root, rel):
    p = os.path.join(root, rel)
    return os.path.islink(p) and os.path.realpath(p) == os.path.realpath(os.path.join(os.path.dirname(p), "CLAUDE.md"))


def exists_near(root, doc, rel):
    docdir = os.path.dirname(os.path.join(root, doc))
    return os.path.exists(os.path.join(root, rel)) or os.path.exists(os.path.join(docdir, rel))


def md_target(raw):
    """The .md path of a pointer, or '' when it is a URL, an anchor, a glob, a placeholder or not .md."""
    t = raw.split("#", 1)[0].split("?", 1)[0]
    if not t or re.match(r"^[a-z][a-z0-9+.\-]*:", t, re.I) or t.startswith(("/", "~", "<", "$")) or any(c in t for c in "*?{}"):
        return ""
    return t if t.lower().endswith(".md") else ""


_NAMES = {}


def has_file_named(root, name):
    """A file of this name anywhere in the repo (a bare `build.gradle` lives in a sub folder)."""
    if root not in _NAMES:
        names = set()
        for dp, dns, fns in os.walk(root):
            dns[:] = [d for d in dns if d not in SKIP_DIRS]
            names.update(fns)
        _NAMES[root] = names
    return name in _NAMES[root]


def stale_path(tok, root, doc):
    """The repo path of a backticked token when it looks like one and does not exist, else ''.

    Skipped on purpose (false-positive choices): anything with a space, URL, glob, <placeholder>, ${var},
    ~ or absolute path; a dotted name with no slash and no known file extension (console.log); a bare file name found anywhere in the repo; a word pair
    like and/or whose first folder does not exist; paths under build or scratch folders (dist/, tmp/ ...);
    .md files (pointer check); text inside fenced code blocks.
    """
    t = re.sub(r":\d+(-\d+)?$", "", tok.strip())
    if not t or not PLAIN_PATH.match(t) or t.startswith("-"):
        return ""
    if t.startswith("./"):
        t = t[2:]
    if t.startswith((".", "/")) and not t.startswith(DOT_OK):
        return ""
    if t.startswith("/") or not re.search(r"[A-Za-z]", t) or t.lower().endswith(".md"):
        return ""
    parts = [p for p in t.split("/") if p]
    if not parts or parts[0] in GENERATED:
        return ""
    base = parts[-1]
    has_ext = "." in base.strip(".") and base.rsplit(".", 1)[1].lower() in EXTS
    if "/" not in t and not has_ext:
        return ""
    if exists_near(root, doc, t.rstrip("/")):
        return ""
    if "/" not in t and has_file_named(root, t):
        return ""
    if not has_ext and not exists_near(root, doc, parts[0]):
        return ""
    return t


def sentences(lines):
    for i, l in prose(lines):
        s = l.strip()
        if not s or s.startswith("#") or s.startswith("|---"):
            continue
        s = re.sub(r"^(?:[-*+]\s+|\d+[.)]\s+|>\s*)+", "", s)
        s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
        for part in re.split(r"(?<=[.!?])\s+", s):
            yield i, part


def norm(s):
    return " ".join(re.findall(r"[a-z0-9]+", s.lower()))


def git_ignored(root, paths):
    """The subset of paths that git ignores (runtime files, build output): one batched call. Outside git: none."""
    if not paths:
        return set()
    try:
        r = subprocess.run(["git", "-C", root, "check-ignore", "--stdin", "-z"], input="\0".join(paths) + "\0",
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return set()
    return set(x for x in r.stdout.split("\0") if x) if r.returncode in (0, 1) else set()


def lint(root):
    F = []

    cand = []  # (finding, [paths it names, repo-relative]) for the git-ignore filter

    def add(file, line, kind, text):
        F.append({"file": file, "line": line or None, "kind": kind, "text": text})
        if kind in ("stale-path", "missing-pointer"):
            name = text.rsplit(": ", 1)[1]
            d = os.path.dirname(file)
            cand.append((F[-1], [name, os.path.normpath(os.path.join(d, name)).replace(os.sep, "/")]))

    seen_sent = {}
    for doc in find_docs(root):
        path = os.path.join(root, doc)
        lines = read_lines(path)
        is_link = os.path.islink(path)
        docdir = os.path.dirname(doc)

        if os.path.basename(doc) == "CLAUDE.md" and len(lines) > MAX_LINES:
            add(doc, 0, "too-long", "%d lines (max %d)" % (len(lines), MAX_LINES))

        if os.path.basename(doc) == "AGENTS.md" and os.path.lexists(os.path.join(root, docdir, "CLAUDE.md")):
            ok = links_to_claude(root, doc)
            if not ok and not is_link:
                real = [l for l in lines if l.strip()]
                ok = len(real) == 1 and "CLAUDE.md" in real[0]
            if not ok:
                add(doc, 0, "second-copy", "second copy of CLAUDE.md (make it a symlink or a one-line pointer)")
            if ok or is_link:
                continue

        if is_link:
            continue
        if not any(l.strip() and not l.lstrip().startswith("#") for _, l in prose(lines)):
            add(doc, 0, "empty-doc", "empty doc")
            continue

        for i, l in prose(lines):
            reported = set()
            for m in LINK.finditer(l):
                t = md_target(m.group(1))
                if t and not exists_near(root, doc, t) and t not in reported:
                    reported.add(t)
                    add(doc, i, "missing-pointer", "pointer to a missing file: " + t)
            for m in TICK.finditer(l):
                tok = m.group(1).strip()
                if re.match(r"^\.[A-Za-z0-9]+$", tok):
                    continue
                t = md_target(tok)
                if t:
                    if PLAIN_PATH.match(t) and not exists_near(root, doc, t) and t not in reported:
                        reported.add(t)
                        add(doc, i, "missing-pointer", "pointer to a missing file: " + t)
                    continue
                s = stale_path(tok, root, doc)
                if s and s not in reported:
                    reported.add(s)
                    add(doc, i, "stale-path", "stale path: " + s)

        if docdir == "docs/adr":
            pl = prose(lines)
            for k, (i, l) in enumerate(pl):
                m = re.match(r"^\W*status\b\W*(.*)$", l.strip(), re.I)
                hit = bool(m and re.search(r"supersed", m.group(1), re.I))
                if not hit and re.match(r"^#+\s*status\s*$", l.strip(), re.I):
                    rest = [x for x in pl[k + 1:] if x[1].strip()]
                    if rest and re.search(r"supersed", rest[0][1], re.I):
                        hit, i = True, rest[0][0]
                if hit:
                    add(doc, i, "superseded", "ADR superseded (delete it, git keeps the history)")
                    break

        for i, s in sentences(lines):
            n = norm(s)
            words = len(n.split())
            if words >= 8:
                prev = seen_sent.get(n)
                if prev is None:
                    seen_sent[n] = (doc, i)
                elif prev[0] != doc and not (under_agents(prev[0]) and under_agents(doc)) and not (is_skill(prev[0]) and is_skill(doc)):
                    add(doc, i, "said-twice", "said twice (also in %s:%d)" % prev)
            if words >= 4 and RULE_WORD.search(s) and not ENFORCER.search(s):
                add(doc, i, "hint", "must-always rule in prose only, no hook, lint, test or CI named: " + s.strip()[:100])
    ignored = git_ignored(root, sorted({p for _, ps in cand for p in ps}))
    if ignored:
        drop = [f for f, ps in cand if any(p in ignored for p in ps)]
        F = [f for f in F if not any(f is d for d in drop)]
    F.sort(key=lambda f: (f["file"], f["line"] or 0, f["kind"]))
    return F


def render(f):
    where = f["file"] + (":%d" % f["line"] if f["line"] else "")
    s = "%s: %s" % (where, f["text"])
    return "hint: " + s if f["kind"] == "hint" else s


def main(argv):
    root, as_json, hints, i = ".", False, False, 0
    while i < len(argv):
        a = argv[i]
        if a in ("-h", "--help"):
            print(USAGE)
            print("Lints the rule docs of the repo at <dir> (default: the current directory).")
            print("Exit 0 no findings, 1 findings, 2 usage. A hint: line never changes the exit code.")
            print("--hints adds the hint: lines (off by default).")
            print("--json prints the same findings as a JSON list of {file, line, kind, text}.")
            return 0
        if a == "--json":
            as_json = True
        elif a == "--hints":
            hints = True
        elif a == "--root" and i + 1 < len(argv):
            i += 1
            root = argv[i]
        else:
            print(USAGE)
            return 2
        i += 1
    if not os.path.isdir(root):
        print(USAGE)
        return 2
    F = lint(os.path.abspath(root))
    if not hints:
        F = [f for f in F if f["kind"] != "hint"]
    if as_json:
        print(json.dumps(F, indent=2))
    else:
        for f in F:
            print(render(f))
    return 1 if any(f["kind"] != "hint" for f in F) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
