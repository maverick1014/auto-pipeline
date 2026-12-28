#!/usr/bin/env python3
"""agent_level.py - the check blocks a diff triggers (R8, requirements/check-blocks.md C2). Python 3.9, stdlib only.

Started by agent-level.sh:  agent_level.py <cwd> check --base <ref> [--scope "<globs>"] [--json] [--declared <x>]
The names and the order of the blocks come from agent_blocks.py (the one table).
"""

import fnmatch
import glob
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tokenize

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agent_blocks  # noqa: E402
import agent_conf  # noqa: E402
import agent_privacy_scan  # noqa: E402


class Stop(Exception):
    """Usage or setup error: one stderr line, exit 2."""


# ------------------------------------------------------------------ git

def git(top, *args, **kw):
    cmd = ["git", "-C", top] + list(args)
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if kw.get("check", True) and proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        raise Stop("git %s failed: %s" % (args[0], err[0] if err else "exit %d" % proc.returncode))
    return proc


def text_of(raw):
    return raw.decode("utf-8", "replace")


# ------------------------------------------------------------------ the path rules

LOCK_NAMES = ("package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "bun.lockb", "go.sum")
PUBSPEC_NAMES = ("pubspec.yaml", "pubspec.yml")
DEP_NAMES = ("go.mod", "Gemfile", "Podfile", "Pipfile", "Cargo.toml", "pyproject.toml",
             "build.gradle", "build.gradle.kts", "pom.xml", "composer.json", "setup.py", "setup.cfg",
             "mix.exs", "build.sbt", "packages.config", "Directory.Packages.props")
DEP_GLOBS = ("*.gemspec", "*.csproj")
MIGRATION_DIRS = ("migrations", "migration", "migrate", "alembic")
DEP_KEYS = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies",
            "bundleDependencies", "bundledDependencies", "overrides", "resolutions")
STYLE_EXT = (".css", ".scss", ".sass", ".less", ".styl", ".pcss")
ASSET_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".bmp", ".ico", ".svg",
             ".woff", ".woff2", ".ttf", ".otf", ".eot")
TEXT_EXT = (".md", ".markdown", ".txt", ".rst", ".adoc")
MARKUP_EXT = (".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte")
MOVE_EXT = MARKUP_EXT + (".dart",)
TEXT_ATTRS = ("alt", "title", "placeholder", "label", "aria-label")


def ext_of(path):
    return os.path.splitext(path)[1].lower()


# docs-only-gate (owner 2026-12-16): the ONE list of paths whose change needs no test run. A change set is docs-only
# when every changed path is a document or an agent file. agent_nightly (rerun_doc, --release-ok), agent_promote
# and the gate (agent_checks) all read it here.
DOC_EXT = (".md", ".markdown", ".rst", ".adoc")       # the re-run's documents; not .txt: requirements.txt, test data
NOT_DOC_DIRS = ("tests", "test", "__tests__", "spec", "fixtures", "__fixtures__", "__snapshots__", "__mocks__",
                "testdata", "test_data")
DOCS_ONLY_EXT = (".md", ".markdown", ".rst", ".adoc")               # a text document by its extension (placement below)
DOCS_ONLY_DIRS = ("docs", "guide", "requirements", "mock")         # first folders: only document, page and image files
DOCS_DIR_EXT = (".md", ".markdown", ".rst", ".adoc", ".html", ".htm", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")
DOCS_ONLY_PREFIX = ("LICENSE", "LICENCE", "NOTICE")                # exact name, or with a document extension
# folders that are behaviour, never docs: hooks and permissions, scripts, the plugin's rules, skills and agents
NOT_DOCS_ONLY_DIRS = (".claude", ".claude-plugin", "hooks", "bin", "skills", "rules", "agents")
# agent_repo.conf is configuration: docs-only unless the diff touches a key that skips, narrows or redirects checks or
# approvals (conf-docs-only). A key is unsafe when it is one of CONF_UNSAFE_KEYS, contains a CONF_UNSAFE_PART, or starts
# with a CONF_UNSAFE_PREFIX. Run commands (full_cmd, related_cmd, build_cmd), nightly_auto, edge, display and time keys are safe.
CONF_UNSAFE_KEYS = ("all_skip_ok", "not_db_paths", "production_branch", "prerelease_branch", "core_paths", "level3_paths", "level4_paths",
                    "guard_tests", "api_paths", "ui_paths", "contract_paths", "rule_docs", "registry_files", "test_config", "data_scripts",
                    "test_run_remote", "test_run_never_remote", "full_run_where", "release_full_run", "ceo_repos",
                    "related_scope", "sync_union", "scan_marks", "protect_branches", "deploy_branch", "db_copy", "db_runbook", "related_not_run", "ui_standard", "review_docs")
CONF_UNSAFE_PARTS = ("skip",)
CONF_UNSAFE_PREFIX = ("ceo_", "approval", "leader", "test_group_")


def conf_key_safe(key):
    key = key.strip()
    return not (key in CONF_UNSAFE_KEYS or key.startswith(CONF_UNSAFE_PREFIX) or any(p in key for p in CONF_UNSAFE_PARTS))


def is_docs_only_path(path):
    """True when PATH is a document or an agent file (the docs-only list above): .md/.rst/.adoc at the top, in docs/
    guide/ requirements/ mock/ (documents, pages, images only), or README / CHANGELOG anywhere; agent_*.txt|json and
    agent_repo.conf at the top; LICENSE* and NOTICE* (no extension: top only); .gitignore. Never: .txt otherwise,
    .claude/, hooks/, bin/, skills/, rules/, agents/, the rule files (PRINCIPLES.md, GLOSSARY.md, CLAUDE.md, AGENTS.md),
    a .md inside a code folder (product text), code, dependency, build or config files."""
    parts = [p for p in path.split("/") if p]
    if not parts or parts[0] in NOT_DOCS_ONLY_DIRS or any(p in NOT_DOC_DIRS for p in parts[:-1]):
        return False
    name, ext, top = parts[-1], ext_of(parts[-1]), len(parts) == 1
    if name in RULE_NAMES:
        return False
    if name == ".gitignore":
        return True
    if top and (name == "agent_repo.conf" or (name.startswith("agent_") and name.endswith((".txt", ".json")))):
        return True
    if name.upper().startswith(DOCS_ONLY_PREFIX) and (ext in (".md", ".markdown", ".txt", ".rst") or (ext == "" and top)):
        return True
    if parts[0] in DOCS_ONLY_DIRS and not top:
        return ext in DOCS_DIR_EXT
    # a text document: at the top, in a doc folder (above), or README / CHANGELOG anywhere; inside a code folder it is
    # product text (a runtime prompt) and needs tests. .txt is never a document here (constraints.txt is a dependency list).
    return ext in DOCS_ONLY_EXT and (top or os.path.splitext(name)[0].upper() in ("README", "CHANGELOG"))


def docs_only(paths):
    """True when PATHS is not empty and every path is docs-only."""
    paths = list(paths)
    return bool(paths) and all(is_docs_only_path(p) for p in paths)


MIGRATION_NAME = re.compile(r"^(\d+([_.\-]|$)|V\d+(\.\d+)*__|R__|(Version|Migration)\d{8,})", re.IGNORECASE)
# 0001_x, 20240101_x, 2024_01_01_x, 1700-x, V1__x, R__x (Flyway), Version20240101120000 (Doctrine), Migration2024... (MikroORM)


def is_migration_file(path, dirs):
    """True when a file under a migration folder looks like a real migration: .sql, a number or timestamp prefix
    (Django, Laravel, Flyway, Knex, EF), a .rb in a migrate folder, or anything under <folder>/versions (Alembic).
    Plain code of a folder that only has the name (src/migration/convert.ts) is not."""
    name = os.path.basename(path)
    low = [d.lower() for d in dirs]
    if ext_of(name) == ".sql" or MIGRATION_NAME.match(name):
        return True
    if name == "migration_lock.toml" or name.endswith("ModelSnapshot.cs") or (name == "_journal.json" and low[-1:] == ["meta"]):
        return True   # beside the migrations: Prisma lock, EF snapshot, Drizzle journal
    if ext_of(name) == ".rb" and "migrate" in low:
        return True
    return any(low[i] in MIGRATION_DIRS and low[i + 1] == "versions" for i in range(len(low) - 1))


def builtin_kind(path, not_db=()):
    """(kind, label) of a built-in path, or None (package.json is judged apart).
    not_db: globs (repo fact not_db_paths) of paths that are never a migration or a schema."""
    name = os.path.basename(path)
    if name in LOCK_NAMES or name.endswith(".lock"):
        return "deps", "lockfile"
    if name in PUBSPEC_NAMES:
        return "deps", "pubspec"
    dirs = path.split("/")[:-1]
    if ((name.startswith("requirements") and name.endswith(".txt")) or name in DEP_NAMES
            or any(fnmatch.fnmatchcase(name, g) for g in DEP_GLOBS)
            or (name.endswith(".txt") and any(d.lower() == "requirements" for d in dirs))
            or path == "gradle/libs.versions.toml" or path.endswith("/gradle/libs.versions.toml")):
        return "deps", "dependency list"
    if first_glob(not_db, path) is not None:
        return None
    if any(part.lower() in MIGRATION_DIRS for part in dirs) and is_migration_file(path, dirs):
        return "migration", "migration"
    if is_schema_name(name):
        return "schema", "schema"
    return None


def is_schema_name(name):
    return (fnmatch.fnmatchcase(name, "schema.*") or fnmatch.fnmatchcase(name, "*.schema.*")
            or name.endswith(".prisma") or name.endswith(".sql"))


def glob_match(glob, path):
    parts = path.split("/")
    if "/" not in glob:
        return any(fnmatch.fnmatchcase(p, glob) for p in parts)
    pat = glob.rstrip("/")
    for i in range(1, len(parts) + 1):
        if fnmatch.fnmatchcase("/".join(parts[:i]), pat):
            return True
    return False


def first_glob(globs, path):
    for glob in globs:
        if glob_match(glob, path):
            return glob
    return None


def review_docs_for(conf, changed):
    """The docs of the repo fact review_docs for the changed paths, in entry order, no repeats. An entry is
    <globs>:<docs>; a globs item that is the name of a glob fact (api_paths, ui_paths, core_paths, rule_docs) means that fact's globs."""
    docs = []
    for entry in conf.get("review_docs", "").split(";"):
        head, _, tail = entry.partition(":")
        globs = []
        for item in split_globs(head):
            globs += split_globs(conf.get(item, "")) if item in ("api_paths", "ui_paths", "core_paths", "rule_docs") else [item]
        if any(first_glob(globs, p) is not None for p in changed):
            for d in [x.strip() for x in tail.split(",") if x.strip()]:
                if d not in docs and agent_conf.review_doc_ok(d):
                    docs.append(d)
    return docs


def counterpart_lines(root):
    """Lines naming the other side of a parent-child pair and its contract_paths, so the reviewer reads both sides.
    Never raises."""
    try:
        import agent_child
        pairs = [("child " + n, p) for n, p in agent_child.children(root)]
        parent = agent_child.parent_of(root)
        if parent:
            pairs.append(("parent", parent))
        out = []
        for who, path in pairs:
            globs = agent_child.values(path).get("contract_paths", "").strip()
            out.append("  counterpart %s %s: %s" % (who, path, "contract_paths " + globs if globs else "no contract_paths declared"))
        return out or ["  counterpart: none assigned"]
    except Exception:
        return ["  counterpart: none assigned"]


def split_globs(value):
    if value.strip() == "":
        return []
    return [item.strip() for item in value.split(",")]


# ------------------------------------------------------------------ package.json

def deps_of(blob):
    """The dependency sections of a package.json text, or None when unreadable."""
    try:
        data = json.loads(blob)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    return dict((k, data.get(k)) for k in DEP_KEYS if k in data)


def package_deps_changed(top, mb, path, status):
    if status in ("A", "D"):
        return True
    old = git(top, "show", "%s:%s" % (mb, path), check=False)
    if old.returncode != 0:
        return True
    try:
        with open(os.path.join(top, path), "rb") as fh:
            new = fh.read()
    except OSError:
        return True
    a, b = deps_of(text_of(old.stdout)), deps_of(text_of(new))
    if a is None or b is None:
        return True
    return a != b


# ------------------------------------------------------------------ the L0 shapes

COLOUR = re.compile(
    r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})(?![0-9A-Za-z_])"
    r"|\b(?:rgba?|hsla?)\([^()]*\)"
    r"|\bColor\(0x[0-9a-fA-F]{8}\)"
    r"|\bColors\.[A-Za-z]+(?:\[\d+\]|\.shade\d+)?")
IMPORT_LINE = re.compile(r"^\s*(?:import\b|from\b|export\b.*\bfrom\b|#include|@import|use\b)")
MARKUP_TEXT = re.compile(r">([^<>{}()=&|]*)<")
ATTR = re.compile(r"(?<![\w:.\-@$])([A-Za-z_@:][\w:.\-@]*)=(?=[\"'{])")
F_PREFIX = re.compile(r"(?<![\w])[rRbBuU]?[fF][rRbBuU]?$")

TOK = "\x00"


CONFIG_EXT = (".yml", ".yaml", ".json", ".toml")


TEXT_ATTR_VALUE = re.compile(r"(?<![\w:.\-@$])(" + "|".join(TEXT_ATTRS) + r")=(?:\"[^\"]*\"|'[^']*')")
LOCALE_PARTS = ("locales", "locale", "i18n", "translations", "lang")
LANGS = ("en", "de", "fr", "es", "it", "pt", "nl", "sv", "da", "no", "fi", "pl", "cs", "ru", "uk", "tr", "ar",
         "he", "hi", "th", "vi", "id", "ms", "ja", "ko", "zh")
LOCALE_NAME = re.compile(r"^(?:%s)(?:[-_][A-Za-z]{2,4})?$" % "|".join(LANGS))


def is_locale_file(path):
    parts = path.replace("\\", "/").lower().split("/")
    if any(p in LOCALE_PARTS for p in parts[:-1]):
        return True
    return bool(LOCALE_NAME.match(os.path.splitext(os.path.basename(path))[0]))


def strict_of(path, ext, markup):
    """G7: do changed literals count as code in this file?"""
    if ext in CONFIG_EXT:
        return not is_locale_file(path)
    return True


def bound_attr(attr):
    """G7: an attribute that holds an expression: @click, :prop, v-x, or name={...}."""
    m = re.match(r"^([^=]+)=(.)", attr, re.S)
    if not m:
        return False
    if m.group(1)[0] in "@:" or m.group(1).startswith("v-"):
        return True
    return m.group(2) == "{" and bool(re.search(r"[\"'`]", attr))  # name={...} holding a string literal


def is_import(line):
    return bool(IMPORT_LINE.match(line)) or "require(" in line or "import(" in line


def mask_text(line):
    """Markup text between > and the next <: (masked line, [texts])."""
    texts = []

    def sub(m):
        if m.group(1).strip() == "":
            return m.group(0)
        texts.append(m.group(1))
        return ">" + TOK + "T" + TOK + "<"
    return MARKUP_TEXT.sub(sub, line), texts


def mask_attrs(line):
    """Attributes name="v" name='v' name={v}, but not the text ones: None when unbalanced."""
    out, attrs, pos = [], [], 0
    while True:
        m = ATTR.search(line, pos)
        if not m:
            out.append(line[pos:])
            break
        name = m.group(1)
        start = m.end()
        if name in TEXT_ATTRS and line[start] in "\"'":
            out.append(line[pos:start])
            pos = start
            continue
        if line[start] in "\"'":
            close = line.find(line[start], start + 1)
            if close < 0:
                return None
            end = close + 1
        else:
            depth, end = 0, start
            while end < len(line):
                if line[end] == "{":
                    depth += 1
                elif line[end] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                end += 1
            if depth != 0 or end >= len(line):
                return None
            end += 1
        out.append(line[pos:m.start()])
        out.append(TOK + "A:" + name + TOK)
        attrs.append(line[m.start():end])
        pos = end
    return "".join(out), attrs


def mask_strings(line):
    """String literals: (masked, [contents]) or None for an unclosed quote or an interpolation."""
    out, strs, i = [], [], 0
    while i < len(line):
        ch = line[i]
        if ch not in "\"'`":
            out.append(ch)
            i += 1
            continue
        j = i + 1
        while j < len(line) and line[j] != ch:
            j += 2 if line[j] == "\\" else 1
        if j >= len(line):
            return None
        body = line[i + 1:j]
        if "${" in body or re.search(r"\$[A-Za-z]", body):
            return None
        if "{" in body and F_PREFIX.search(line[:i]):
            return None
        strs.append(body)
        out.append(ch + TOK + "S" + TOK + ch)
        i = j + 1
    return "".join(out), strs


def analyse(line, markup):
    """Mask one line: (masked, cols, texts, attrs, strs) or None when it is code."""
    if is_import(line):
        return None
    cols = COLOUR.findall(line)
    work = COLOUR.sub(TOK + "C" + TOK, line)
    texts, attrs = [], []
    if markup:
        work, texts = mask_text(work)
        res = mask_attrs(work)
        if res is None:
            return None
        work, attrs = res
    if markup:  # text attributes (alt, title ...) are shown text: keep them out of the string literals
        def shown(m):
            texts.append(m.group(0))
            return m.group(1) + "=" + TOK + "W" + TOK
        work = TEXT_ATTR_VALUE.sub(shown, work)
    res = mask_strings(work)
    if res is None:
        return None
    work, strs = res
    return work, cols, texts, attrs, strs


class Checker(object):
    def __init__(self, top, mb):
        self.top, self.mb, self.seen = top, mb, {}

    def used_at_base(self, attr):
        """Is this exact attribute text in a tracked file at the merge base?"""
        variants = [attr]
        m = re.match(r"^([^=]+)=([\"'])(.*)\2$", attr, re.S)
        if m and m.group(2) not in m.group(3):
            other = "'" if m.group(2) == '"' else '"'
            variants.append("%s=%s%s%s" % (m.group(1), other, m.group(3), other))
        for text in variants:
            if text not in self.seen:
                proc = git(self.top, "grep", "-F", "-q", "-e", text, self.mb, check=False)
                self.seen[text] = proc.returncode == 0
            if self.seen[text]:
                return True
        return False

    def pair(self, old, new, markup, found, strict=False):
        """Compare one removed/added pair; add reasons to found. False when it is code."""
        a, b = analyse(old, markup), analyse(new, markup)
        if a is None or b is None or a[0] != b[0]:
            return False
        if a[1] != b[1]:
            found.add("colour change")
        if a[2] != b[2]:
            found.add("text change")
        if a[4] != b[4]:
            # F10: in a code file a changed quoted string is code; text only on a comment line or in a docstring
            comment = old.lstrip().startswith(("#", "//"))and new.lstrip().startswith(("#", "//"))
            doc = any(t in l for l in (old, new) for t in ('"""', "\'\'\'"))
            if strict and not comment and not doc:
                return False
            found.add("text change")
        for x, y in zip(a[3], b[3]):
            if x != y:
                if TOK in x or TOK in y or COLOUR.search(y):
                    return False
                if strict and (bound_attr(x) or bound_attr(y)):
                    return False
                found.add("existing prop value" if self.used_at_base(y) else "new prop value")
        return True

    def code(self, path, hunks):
        """(kinds, reason) of a modified code file from its -U0 hunks."""
        ext = ext_of(path)
        markup = ext in MARKUP_EXT
        if not hunks:
            return "code", "code change"
        if os.path.basename(path) == "package.json":
            return "code", "code change"
        removed = [r for h in hunks for r in h[0]]
        added = [a for h in hunks for a in h[1]]
        if (ext in MOVE_EXT and removed and sorted(removed) == sorted(added) and any(h[0] != h[1] for h in hunks)):
            return "style", "line move (manager: check responsive)"
        found = set()
        for rem, add in hunks:
            if not rem or not add or len(rem) != len(add):
                return "code", "code change"
            for old, new in zip(rem, add):
                if not self.pair(old, new, markup, found, strict_of(path, ext, markup)):
                    return "code", "code change"
        order = ["text change", "colour change", "existing prop value", "new prop value"]
        reasons = [r for r in order if r in found]
        if not reasons:
            return "text", "whitespace only"
        kinds = []
        if "text change" in found:
            kinds.append("text")
        if found - {"text change"}:
            kinds.append("style")
        return "+".join(kinds), ", ".join(reasons)

    def comment_shape(self, path):
        """"comment only", "whitespace only" or None: do old and new differ in comments or blanks only?"""
        family = COMMENT_FAMILIES.get(ext_of(path))
        if family is None:
            return None
        lexer, own = family
        full = os.path.join(self.top, path)
        if os.path.islink(full):
            return None
        tree = git(self.top, "ls-tree", self.mb, "--", path, check=False)
        mode = text_of(tree.stdout).split(" ", 1)[0]
        if tree.returncode != 0 or not mode or mode == "120000":
            return None
        try:
            if bool(int(mode, 8) & 0o111) != bool(os.stat(full).st_mode & 0o111):
                return None
        except (OSError, ValueError):
            return None
        old = git(self.top, "show", "%s:%s" % (self.mb, path), check=False)
        if old.returncode != 0:
            return None
        try:
            with open(full, "rb") as fh:
                new = fh.read()
        except OSError:
            return None
        try:
            a, b = old.stdout.decode("utf-8"), new.decode("utf-8")
        except UnicodeDecodeError:
            return None
        if a == b:
            return None
        views, edges = [], []
        for text in (a, b):
            segs = lexer(text)
            edge = {}
            view = (code_view(segs, own, ext_of(path) in (".yaml", ".yml"), edge)
                    if segs is not None else None)
            if view is None:
                return None
            views.append(view)
            edges.append(edge)
        if views[0][0] != views[1][0]:
            return None
        e1, e2 = edges
        if e1["l1"] != e2["l1"] and (e1["l1s"] or e2["l1s"]):
            return None
        if e1["l2"] != e2["l2"] and (e1["l2d"] or e2["l2d"]):
            return None
        return "comment only" if views[0][1] != views[1][1] else "whitespace only"

    def data_comment_shape(self, path):
        """comment_shape for a data script, stricter (level-data-comments): only comment text and whole blank lines
        outside strings and heredocs may differ. Trailing whitespace, CR and NBSP in code or strings count."""
        if ext_of(path) not in DATA_COMMENT_EXT:
            return None
        shape = self.comment_shape(path)
        if not shape:
            return None
        lexer = COMMENT_FAMILIES[ext_of(path)][0]
        old = git(self.top, "show", "%s:%s" % (self.mb, path), check=False)
        try:
            with open(os.path.join(self.top, path), "rb") as fh:
                texts = (old.stdout.decode("utf-8"), fh.read().decode("utf-8"))
        except (OSError, UnicodeDecodeError):
            return None
        views = []
        for text in texts:
            segs = lexer(text)
            if segs is None:
                return None
            chars = []                       # (char, in a string); a comment keeps its newlines only
            line_start, ws_only = 0, True    # of the current line: where it starts, only spaces and tabs so far
            for kind, seg in segs:
                if kind == "comment":
                    if ws_only:
                        del chars[line_start:]     # a whole-line comment: indent and comment go, as a blank line
                    elif chars[-1][0] not in " \t":
                        return None                # `)# x`: bash reads the # as part of the word
                    seg, in_str = "".join(c for c in seg if c == "\n"), False
                else:
                    in_str = kind == "str"
                for c in seg:
                    chars.append((c, in_str))
                    if c == "\n":
                        line_start, ws_only = len(chars), True
                    elif not (c in " \t" and not in_str):
                        ws_only = False
            lines, cur, has_str = [], [], False
            for c, in_str in chars:
                if c == "\n":
                    lines.append(("".join(cur), has_str or in_str))
                    cur, has_str = [], False
                else:
                    cur.append(c)
                    has_str = has_str or in_str
            lines.append(("".join(cur), has_str))
            views.append([ln for ln, strish in lines if ln != "" or strish])
        return shape if views[0] == views[1] else None

    def hunks(self, path):
        """(hunks, binary) from git diff -U0 against the merge base."""
        proc = git(self.top, "diff", "--no-renames", "--no-color", "--no-ext-diff", "-U0",
                   self.mb, "--", path)
        hunks, cur, binary = [], None, False
        for line in text_of(proc.stdout).split("\n"):
            if cur is None:
                if line.startswith("Binary files") or line.startswith("GIT binary patch"):
                    binary = True
                if line.startswith("@@"):
                    cur = ([], [])
                    hunks.append(cur)
                continue
            if line.startswith("@@"):
                cur = ([], [])
                hunks.append(cur)
            elif line.startswith("-"):
                cur[0].append(line[1:].rstrip())
            elif line.startswith("+"):
                cur[1].append(line[1:].rstrip())
        return hunks, binary


# ------------------------------------------------------------------ comment-only shape
# A lexer: lex_x(text) -> [(kind, text)] with kind "code", "str" or "comment" (joined = the input),
# or None when unsure. COMMENT_FAMILIES maps an extension to (lexer, own marker chars).

class Segs(object):
    """Builds the segment list of a text from (kind, start, end) spans in order."""

    def __init__(self, text):
        self.text, self.out, self.pos = text, [], 0

    def add(self, kind, start, end):
        if start > self.pos:
            self.out.append(("code", self.text[self.pos:start]))
        if end > start:
            self.out.append((kind, self.text[start:end]))
        self.pos = max(self.pos, end)

    def done(self):
        if self.pos < len(self.text):
            self.out.append(("code", self.text[self.pos:]))
        return self.out


PEP723 = re.compile(r"^[ \t]*#[ \t]*///[ \t]*[A-Za-z0-9-]+", re.M)


def lex_py(text):
    if PEP723.search(text):
        return None
    starts, pos = [], 0
    for piece in text.split("\n"):
        starts.append(pos)
        pos += len(piece) + 1

    def off(rc):
        return starts[rc[0] - 1] + rc[1] if 0 < rc[0] <= len(starts) else len(text)

    fstart, fend = getattr(tokenize, "FSTRING_START", None), getattr(tokenize, "FSTRING_END", None)
    segs, depth, begin = Segs(text), 0, 0
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            kind = tok.type
            if kind == tokenize.ERRORTOKEN:
                return None
            if fstart is not None and kind == fstart:
                if depth == 0:
                    begin = off(tok.start)
                depth += 1
            elif fend is not None and kind == fend:
                depth -= 1
                if depth == 0:
                    segs.add("str", begin, off(tok.end))
            elif depth > 0:
                continue
            elif kind == tokenize.COMMENT:
                segs.add("comment", off(tok.start), off(tok.end))
            elif kind == tokenize.STRING:
                segs.add("str", off(tok.start), off(tok.end))
    except (tokenize.TokenError, SyntaxError, ValueError):
        return None
    return segs.done()


def escaped_end(text, k, quote):
    """Index of the closing quote from k on (backslash escapes), or -1."""
    n = len(text)
    while k < n:
        if text[k] == "\\":
            k += 2
        elif text[k] == quote:
            return k
        else:
            k += 1
    return -1


def sh_dq_end(text, k, quote):
    """Index of the closing quote (" or `) from k on; $(...), ${...} and quotes nest. -1 if open."""
    n = len(text)
    while k < n:
        c = text[k]
        if c == "\\":
            k += 2
            continue
        if c == quote:
            return k
        j = k
        if c == "$" and text[k + 1:k + 2] == "(":
            j = sh_skip(text, k + 2, ")")
        elif c == "$" and text[k + 1:k + 2] == "{":
            j = sh_skip(text, k + 2, "}", quote == '"')
        elif c == "`" and quote == '"':
            j = sh_dq_end(text, k + 1, "`")
        elif quote == "`" and c == "'":
            j = text.find("'", k + 1)
        elif quote == "`" and c == '"':
            j = sh_dq_end(text, k + 1, '"')
        elif quote == "`" and c == "$" and text[k + 1:k + 2] == "'":
            j = escaped_end(text, k + 2, "'")
        if j < 0:
            return -1
        k = j + 1 if j != k else k + 1
    return -1


def sh_skip(text, k, closer, in_dq=False):
    """Index of the closer that ends a $(...) or ${...} body started before k, or -1.

    in_dq: a ${...} inside "...": a quote ' there is read differently by sh and bash, so -1."""
    n, depth = len(text), 1
    while k < n:
        c = text[k]
        j = k
        if c == "\\":
            k += 2
            continue
        if in_dq and closer == "}" and (c == "'" or (c == "$" and text[k + 1:k + 2] == "'")):
            return -1
        if c == "'":
            j = text.find("'", k + 1)
        elif c == '"' or c == "`":
            j = sh_dq_end(text, k + 1, c)
        elif c == "$" and text[k + 1:k + 2] == "'":
            j = escaped_end(text, k + 2, "'")
        elif c == "$" and text[k + 1:k + 2] == "(":
            j = sh_skip(text, k + 2, ")")
        elif c == "$" and text[k + 1:k + 2] == "{":
            j = sh_skip(text, k + 2, "}", in_dq and closer == "}")
        elif closer == ")" and c == "(":
            depth += 1
        elif c == closer:
            depth -= 1
            if depth == 0:
                return k
        if j < 0:
            return -1
        k = j + 1 if j != k else k + 1
    return -1


def lex_zsh(text):
    return lex_sh(text, True)


def lex_sh(text, zsh=False):
    n, segs, i, pend, esc = len(text), Segs(text), 0, [], -1
    starters = ";&|)<>" if zsh else ";&|()<>"
    while i < n:
        c = text[i]
        if c == "\\":
            esc = i + 1
            i += 2
        elif c == "'":
            j = text.find("'", i + 1)
            if j < 0:
                return None
            segs.add("str", i, j + 1)
            i = j + 1
        elif c in "\"`" or (c == "$" and text.startswith("$'", i)):
            j = escaped_end(text, i + 2, "'") if c == "$" else sh_dq_end(text, i + 1, c)
            if j < 0:
                return None
            segs.add("str", i, j + 1)
            i = j + 1
        elif c == "$" and text.startswith("${", i):
            j = sh_skip(text, i + 2, "}")
            if j < 0:
                return None
            segs.add("str", i, j + 1)
            i = j + 1
        elif c == "$" and text.startswith("$((", i):
            j = sh_skip(text, i + 2, ")")
            if j < 0:
                return None
            segs.add("str", i, j + 1)
            i = j + 1
        elif c == "#" and (i == 0 or text[i - 1] == "\n" or (text[i - 1] in " \t" + starters and i - 1 != esc)):
            e = text.find("\n", i)
            e = n if e < 0 else e
            segs.add("comment", i, e)
            i = e
        elif c == "<" and text.startswith("<<", i):
            if text.startswith("<<<", i):
                i += 3
                continue
            j, strip = i + 2, False
            if j < n and text[j] == "-":
                strip, j = True, j + 1
            while j < n and text[j] in " \t":
                j += 1
            if j >= n:
                return None
            if text[j] in "'\"":
                e = text.find(text[j], j + 1)
                if e < 0:
                    return None
                word, j = text[j + 1:e], e + 1
            else:
                if text[j] == "\\":
                    j += 1
                k = j
                while k < n and text[k] not in " \t\r\n;&|<>()":
                    k += 1
                word, j = text[j:k], k
            if word == "":
                return None
            pend.append((word, strip))
            i = j
        elif c == "\n" and pend:
            p = i + 1
            for word, strip in pend:
                while True:
                    if p >= n:
                        return None
                    e = text.find("\n", p)
                    e = n if e < 0 else e
                    line = text[p:e]
                    p = e + 1
                    if (line.lstrip("\t") if strip else line) == word:
                        break
            p = min(p, n)
            segs.add("str", i, p)
            i, pend = p, []
        else:
            i += 1
    if pend:
        return None
    return segs.done()


YAML_BLOCK = re.compile(r"(?:^[ \t]*|[:\-?][ \t]+)(?:[!&][^ \t]*[ \t]+)*[|>][1-9+\-]{0,2}$")


def yaml_value_start(text, pos, base, ls):
    """Does a value start at pos? 2 after a flow char [ { , (that string must close on its line)."""
    k, ws = pos - 1, False
    while True:
        while k >= base and text[k] in " \t":
            k, ws = k - 1, True
        if k < base:
            return base == ls
        r = k
        while r >= base and text[r] not in " \t":
            r -= 1
        t = r + 1
        while t <= k and text[t] in "[{,":
            t += 1
        if ws and t <= k and text[t] in "!&":
            k, ws = (t - 1 if t > r + 1 else r), False
            continue
        break
    ch = text[k]
    if ch in "[{,":
        return 2
    if ch == ":":
        return ws
    if ch in "-?":
        return ws and (k == base or text[k - 1] in " \t")
    return False


def yaml_string_end(text, pos):
    """Index after the closing quote of the string opened at pos, or -1."""
    n, k = len(text), pos + 1
    if text[pos] == '"':
        j = escaped_end(text, k, '"')
        return j + 1 if j >= 0 else -1
    while k < n:
        if text[k] == "'":
            if text[k + 1:k + 2] == "'":
                k += 2
                continue
            return k + 1
        k += 1
    return -1


def lex_yaml(text):
    n, segs, i = len(text), Segs(text), 0
    while i < n:
        ls = i
        le = text.find("\n", i)
        le = n if le < 0 else le
        base, pos, code_end = ls, ls, None
        while pos < le:
            c = text[pos]
            if c == "#" and (pos == ls or text[pos - 1] in " \t"):
                segs.add("comment", pos, le)
                code_end = pos
                break
            start = yaml_value_start(text, pos, base, ls) if c in "'\"" else False
            if start:
                end = yaml_string_end(text, pos)
                if end < 0 or (start == 2 and "\n" in text[pos:end]):
                    return None
                segs.add("str", pos, end)
                pos = base = end
                ls = text.rfind("\n", 0, pos) + 1
                le = text.find("\n", pos)
                le = n if le < 0 else le
                continue
            pos += 1
        if code_end is None:
            code_end = le
        nxt = le + 1
        if le < n and YAML_BLOCK.search(text[base:code_end].rstrip()):
            head = text[ls:le]
            indent = len(head) - len(head.lstrip(" \t"))
            p = nxt
            while p < n:
                e = text.find("\n", p)
                e = n if e < 0 else e
                ln = text[p:e]
                if ln.strip() != "" and len(ln) - len(ln.lstrip(" \t")) <= indent:
                    break
                p = e + 1
            p = min(p, n)
            if p > nxt:
                segs.add("str", le, p)
            nxt = max(nxt, p)
        i = nxt
    return segs.done()


def lex_conf(text):
    segs, pos = Segs(text), 0
    for line in text.split("\n"):
        st = len(line) - len(line.lstrip(" \t"))
        if line[st:st + 1] == "#":
            segs.add("comment", pos + st, pos + len(line))
        pos += len(line) + 1
    return segs.done()


SLASH_JS = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".mts", ".cts", ".tsx")
SLASH_EXT = SLASH_JS + (".dart", ".java", ".kt", ".kts", ".swift", ".go", ".c", ".h", ".cc", ".cpp",
                        ".cxx", ".hpp", ".hh")
GO_IMPORT_C = re.compile(r'^[ \t]*import[ \t]*"C"', re.M)
GO_GROUP = re.compile(r"^[ \t]*import[ \t]*\(", re.M)
GO_GROUP_C = re.compile(r'^[ \t]*(?:[\w.]+[ \t]+)?"C"', re.M)


JAVA_UNICODE = re.compile(r"\\u+[0-9a-fA-F]{4}")
SWIFT_RAW = re.compile(r'#"')
CPP_RAW = re.compile(r'(?<![A-Za-z0-9_$])(?:u8|u|U|L)?R"')
GO_OUTPUT = re.compile(r"//[ \t]*(?:unordered[ \t]+)?output:", re.I)


class Unsure(Exception):
    pass


def go_imports_c(text):
    if GO_IMPORT_C.search(text):
        return True
    for m in GO_GROUP.finditer(text):
        end = re.compile(r"\n[ \t]*\)").search(text, m.end())
        if GO_GROUP_C.search(text[m.end():end.start() if end else len(text)]):
            return True
    return False


def slash_triple_end(text, k, quote, esc):
    """Index of the closing triple quote from k on, or -1."""
    if not esc:
        return text.find(quote * 3, k)
    n = len(text)
    while k < n:
        if text[k] == "\\":
            k += 2
        elif text.startswith(quote * 3, k):
            return k
        else:
            k += 1
    return -1


def lex_slash(text, ext):
    if ext == ".go" and go_imports_c(text):
        return None
    if ext == ".java" and JAVA_UNICODE.search(text):
        return None
    if ext == ".swift" and SWIFT_RAW.search(text):
        return None
    if ext in (".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh") and CPP_RAW.search(text):
        return None
    if ext == ".go" and GO_OUTPUT.search(text):
        return None
    n, segs = len(text), Segs(text)
    js, go = ext in SLASH_JS, ext == ".go"
    triple_dq = ext in (".java", ".swift", ".dart", ".kt", ".kts")
    triple_sq = ext == ".dart"
    esc3 = ext not in (".kt", ".kts")

    lone = [-1]
    guard = js or ext == ".swift"

    def unsure_comment(i, e):
        body = text[i:e]
        if js and ("</" in body or "/>" in body or "{" in body or "}" in body):
            raise Unsure()
        if guard and lone[0] >= text.rfind("\n", 0, i) + 1 and lone[0] >= 0:
            raise Unsure()

    def lone_on_line(i):
        return guard and lone[0] >= 0 and lone[0] >= text.rfind("\n", 0, i) + 1

    def scan(i, expr):
        depth = 0
        while i < n:
            c = text[i]
            if c == "/":
                if text.startswith("/*", i):
                    e = text.find("*/", i + 2)
                    if e < 0:
                        raise Unsure()
                    unsure_comment(i, e + 2)
                    segs.add("comment", i, e + 2)
                    i = e + 2
                elif text.startswith("//", i) and (i == 0 or text[i - 1] in " \t\n"):
                    e = text.find("\n", i)
                    e = n if e < 0 else e
                    unsure_comment(i, e)
                    segs.add("comment", i, e)
                    i = e
                else:
                    if text[i + 1:i + 2] not in ("/", "*") and text[i - 1:i] not in ("/", "*"):
                        lone[0] = i
                    i += 1
            elif (c == "r" and ext == ".dart" and text[i + 1:i + 2] in ("'", '"') and
                  (i == 0 or not (text[i - 1].isalnum() or text[i - 1] in "_$"))):
                q = text[i + 1]
                if text.startswith(q * 3, i + 1):
                    e = text.find(q * 3, i + 4)
                else:
                    e = text.find(q, i + 2)
                    nl = text.find("\n", i + 2)
                    if 0 <= nl < e:
                        e = -1
                if e < 0:
                    raise Unsure()
                e += 3 if text.startswith(q * 3, i + 1) else 1
                segs.add("str", i, e)
                i = e
            elif c in "\"'":
                if text.startswith(c * 3, i) and (triple_dq if c == '"' else triple_sq):
                    e = slash_triple_end(text, i + 3, c, esc3)
                    if e < 0:
                        raise Unsure()
                    if lone_on_line(i) and "\n" in text[i:e + 3]:
                        raise Unsure()
                    segs.add("str", i, e + 3)
                    i = e + 3
                else:
                    j = i + 1
                    while True:
                        if j >= n or text[j] == "\n":
                            raise Unsure()
                        if text[j] == "\\":
                            j += 2
                        elif text[j] == c:
                            break
                        else:
                            j += 1
                    segs.add("str", i, j + 1)
                    i = j + 1
            elif c == "`" and js:
                s, k, was_lone = i, i + 1, lone_on_line(i)
                while True:
                    if k >= n:
                        raise Unsure()
                    if text[k] == "\\":
                        k += 2
                    elif text[k] == "`":
                        if was_lone and "\n" in text[i:k + 1]:
                            raise Unsure()
                        segs.add("str", s, k + 1)
                        i = k + 1
                        break
                    elif text.startswith("${", k):
                        segs.add("str", s, k + 2)
                        s = scan(k + 2, True)
                        k = s + 1
                    else:
                        k += 1
            elif c == "`" and go:
                e = text.find("`", i + 1)
                if e < 0:
                    raise Unsure()
                segs.add("str", i, e + 1)
                i = e + 1
            elif expr and c == "{":
                depth += 1
                i += 1
            elif expr and c == "}":
                if depth == 0:
                    return i
                depth -= 1
                i += 1
            else:
                i += 1
        if expr:
            raise Unsure()
        return n

    try:
        scan(0, False)
    except Unsure:
        return None
    return segs.done()


MARKUP_RAW = re.compile(r"<(script|style|textarea|title|noscript|xmp|iframe|noembed|noframes|plaintext)(?![\w:.\-])", re.I)


def lex_markup(text):
    n, segs, i = len(text), Segs(text), 0
    while i < n:
        i = text.find("<", i)
        if i < 0:
            break
        if text.startswith("<!--", i):
            if text.startswith("<!-->", i):
                e = i + 5
            elif text.startswith("<!--->", i):
                e = i + 6
            else:
                ends = [x for x in (text.find("-->", i + 4), text.find("--!>", i + 4)) if x >= 0]
                if not ends:
                    return None
                m = min(ends)
                e = m + (3 if text.startswith("-->", m) else 4)
            segs.add("comment", i, e)
            i = e
        elif text.startswith("<![CDATA[", i):
            e = text.find("]]>", i + 9)
            if e < 0:
                return None
            segs.add("str", i, e + 3)
            i = e + 3
        elif i + 1 < n and (text[i + 1].isalpha() or text[i + 1] in "/!?"):
            j = i + 1
            while True:
                if j >= n:
                    return None
                c = text[j]
                if c in "\"'":
                    e = text.find(c, j + 1)
                    if e < 0:
                        return None
                    segs.add("str", j, e + 1)
                    j = e + 1
                elif c == ">":
                    break
                else:
                    j += 1
            raw = MARKUP_RAW.match(text, i)
            i = j + 1
            if raw and raw.group(1).lower() == "plaintext":
                break
            if raw:
                e = text.lower().find("</" + raw.group(1).lower(), i)
                if e < 0:
                    return None
                i = e
        else:
            i += 1
    return segs.done()


# level-data-comments, data path: the file types whose runtime ignores a comment line by line (not YAML, JSX, TSX,
# and not shell: its lexing is too irregular, a # line inside $[ ], (( )) or a subscript is an error in bash)
DATA_COMMENT_EXT = (".js", ".cjs", ".mjs", ".ts", ".py")

COMMENT_FAMILIES = {}
for _ext in SLASH_EXT:
    COMMENT_FAMILIES[_ext] = ((lambda t, e=_ext: lex_slash(t, e)), "/*")
for _ext in (".html", ".htm", ".xml"):
    COMMENT_FAMILIES[_ext] = (lex_markup, "-")
for _ext in (".py", ".sh", ".bash", ".zsh", ".yaml", ".yml", ".conf"):
    COMMENT_FAMILIES[_ext] = ({".py": lex_py, ".yaml": lex_yaml, ".yml": lex_yaml, ".conf": lex_conf,
                               ".zsh": lex_zsh}.get(_ext, lex_sh), "#")


# ---- directives (table C)

C2_WORDS = (
    "type:", "noqa", "nolint", "pylint:", "pyright:", "mypy:", "pragma", "isort:", "fmt:", "ruff:",
    "flake8:", "nosec", "cython:", "coding:", "coding=", "vim:", "vi:", "ex:", "shellcheck",
    "yamllint", "yaml-language-server", "renovate:", "eslint", "global ", "globals ", "exported ",
    "prettier-ignore", "istanbul", "c8 ", "v8 ", "biome-ignore", "deno-", "tslint:", "jshint",
    "jscs:", "swiftlint:", "ignore:", "ignore_for_file:", "go:", "+build", "<reference", "<amd-",
    "clang-format", "noinspection", "checkstyle:", "$", "webpack", "ko ", "/ko", "build:",
    "endbuild", "inject:", "endinject", "htmlmin:", "[if", "[endif", "<![endif", "swift-tools-version")
C3_WORDS = ("noqa", "nolint", "pragma", "type: ignore", "eslint-", "@ts-", "-*-", "coding:", "coding=",
            "prettier-ignore", "fallthrough", "fall through", "falls through", "fallthru")
C4_AT = re.compile(r"(?:^|[\s*])@[^\W\d_]")
C5_WORDS = ("licen", "copyright", "©", "spdx")
TEMPLATE_MARKS = ("{{", "{%", "{#", "<%", "${", "<?")
HEAD_STRIP = "#/*-" + " \t\r\n\f\v"


def comment_body(comment):
    if comment.startswith("<!--"):
        body = comment[4:]
        return body[:-3] if body.endswith("-->") else body
    if comment.startswith("/*"):
        body = comment[2:]
        return body[:-2] if body.endswith("*/") and len(comment) >= 4 else body
    if comment.startswith("//"):
        return comment[2:]
    if comment.startswith("#"):
        return comment[1:]
    return comment


def is_directive(comment, own):
    """Table C rules C1-C5: does this comment stay in the code view?"""
    body = comment_body(comment)
    if any(w in comment for w in TEMPLATE_MARKS):
        return True
    if body and not body[0].isspace() and body[0] not in own and body[0] not in "=-~":
        return True
    low = body.lower()
    head = low.lstrip(HEAD_STRIP)
    if any(head.startswith(w) for w in C2_WORDS):
        return True
    if any(w in low for w in C3_WORDS):
        return True
    if C4_AT.search(body):
        return True
    return any(w in low for w in C5_WORDS)


def sticky_ok(text, own, first):
    """May the line after this whole-line directive comment be pinned (f12)?"""
    low = comment_body(text).lower()
    head = low.lstrip(HEAD_STRIP)
    if first and text.startswith("#!"):
        return False
    if any(w in low for w in C5_WORDS) or "coding:" in low or "coding=" in low or "-*-" in low:
        return False
    return not head.startswith(("vim:", "vi:", "ex:"))


ODD_BREAKS = re.compile("[\u0085\u2028\u2029]|\r(?!\n)")


def code_view(segments, own, keep_blank=False, edge=None):
    """(lines, plain_comments), or None when a guard (17, 18, f6) says today's level.

    plain_comments: (code-view lines before it, text). edge (a dict) gets the first lines for f2."""
    otext = "".join(t for _, t in segments)
    # pass 1: kinds per original character, the sticky lines (f12)
    okind, info, sticky, off, ln = [], [], set(), 0, 0
    for kind, text in segments:
        if kind == "comment":
            if text.rstrip().endswith("\\"):
                return None
            for m in ODD_BREAKS.finditer(text):
                if m.group() == "\r" and otext[off + m.end():off + m.end() + 1] == "\n":
                    continue
                return None
            direct = is_directive(text, own)
            okind.append(("m" if direct else "p") * len(text))
            if direct and sticky_ok(text, own, ln == 0):
                end = off + len(text)
                nl = otext.find("\n", end)
                rest = otext[end:len(otext) if nl < 0 else nl]
                if rest.strip() == "" and otext[otext.rfind("\n", 0, off) + 1:off].strip() == "":
                    sticky.add(ln + text.count("\n") + 1)
        else:
            direct = False
            okind.append(("s" if kind == "str" else "c") * len(text))
        info.append((kind, text, direct, ln))
        off += len(text)
        ln += text.count("\n")
    okind = "".join(okind)
    olines = otext.split("\n")
    # guard 17: a comment or blank line right after a code line ending in a backslash
    pos, cont = 0, False
    for line in olines:
        ks = okind[pos:pos + len(line)]
        if cont:
            blank = all(k in "mp" or (k == "c" and ch.isspace()) for ch, k in zip(line, ks))
            if blank and not (line == "" and okind[pos:pos + 1] == "s"):
                return None
        cont = "".join(ch for ch, k in zip(line, ks) if k == "c").rstrip().endswith("\\")
        pos += len(line) + 1
    if edge is not None:
        ks = okind[:len(olines[0])]
        edge["l1s"] = "m" in ks or olines[0].lstrip().lower().startswith(("<?", "<!doctype"))
        second = olines[1] if len(olines) > 1 else ""
        start = len(olines[0]) + 1
        edge["l2d"] = "m" in okind[start:start + len(second)]
    # pass 2: the code text, a plain comment gone but its line breaks kept (f7)
    out, kinds, plain = [], [], []
    for kind, text, direct, ln in info:
        if kind == "comment" and not direct and ln not in sticky:
            breaks = text.count("\n")
            out.append("\n" * breaks if breaks else " ")
            kinds.append("c" * max(breaks, 1))
            plain.append((ln, text))
        else:
            out.append(text)
            kinds.append(("s" if kind == "str" else "c") * len(text))
    text, kinds = "".join(out), "".join(kinds)
    pieces = text.split("\n")
    if edge is not None:
        edge["l1"] = pieces[0].rstrip()
        edge["l2"] = pieces[1].rstrip() if len(pieces) > 1 else ""
    lines, before, pos = [], [], 0
    for idx, line in enumerate(pieces):
        before.append(len(lines))
        last = idx == len(pieces) - 1
        inside = pos > 0 and pos < len(kinds) and kinds[pos - 1] == "s" and kinds[pos] == "s"
        if last and line == "":
            pass
        elif idx in sticky or inside:
            lines.append(line)
        elif line.strip() != "":
            lines.append(line.rstrip())
        elif keep_blank and idx < len(olines) and olines[idx].strip() == "":
            lines.append("")
        pos += len(line) + 1
    return lines, [(before[min(ln, len(before) - 1)], t) for ln, t in plain]




# ------------------------------------------------------------------ the kind of a file

CODE_EXT = SLASH_EXT + (".py", ".rb", ".php", ".sh", ".bash", ".zsh", ".cs", ".rs", ".scala", ".ex", ".exs",
                        ".lua", ".pl", ".vue", ".svelte", ".m", ".mm")
CI_NAMES = (".gitlab-ci.yml", ".travis.yml", "Jenkinsfile", "azure-pipelines.yml", "bitbucket-pipelines.yml",
            "pytest.ini", "tox.ini", "conftest.py", "dart_test.yaml")
CI_GLOBS = ("jest.config.*", "vitest.config.*", "karma.conf.*", "playwright.config.*", "cypress.config.*",
            ".mocharc*", "phpunit.xml*")
SCRIPT_DIRS = ("scripts", "script", "oneoff", "datafix", "data-fix", "backfill", "tools")
SCRIPT_PATHS = ("management/commands/", "lib/tasks/", "db/scripts/")
DATA_WRITE = re.compile(r"\bUPDATE\b[^;]{0,200}?\bSET\b|\bDELETE\s+FROM\b|\bINSERT\s+INTO\b|\bTRUNCATE\b", re.I)
ORM_WRITE = re.compile(r"\b(?:update_all|delete_all|destroy_all|bulk_update|bulk_delete|deleteMany|updateMany"
                       r"|insertMany)\b|\.objects\b[\s\S]{0,300}?\)\s*\.(?:delete|update)\(")


def in_task_folder(path):
    if any(part in SCRIPT_DIRS for part in path.split("/")[:-1]):
        return True
    padded = "/" + path
    return any(("/" + frag) in padded for frag in SCRIPT_PATHS)
RULE_NAMES = ("PRINCIPLES.md", "GLOSSARY.md", "CLAUDE.md", "AGENTS.md")
HEADING = re.compile(r"^([A-Z]\d+)\. ")


def is_ci(path):
    name = os.path.basename(path)
    if name in CI_NAMES or any(fnmatch.fnmatchcase(name, g) for g in CI_GLOBS):
        return True
    parts = path.split("/")
    return (parts[0] == ".github" and len(parts) > 2 and parts[1] == "workflows") or \
        (parts[0] == ".circleci" and len(parts) > 1)


def real_data_now(top):
    """The name (never a value) detect_real_data finds now, else "". Never raises."""
    try:
        import agent_repo_init
        found = agent_repo_init.detect_real_data(main_root(top))
        return "" if found == "none" else found
    except Exception:
        return ""


def is_build_output(path):
    """__pycache__ folders and *.pyc files: Python build output, never a file of the check (audit-small-gaps d)."""
    return "__pycache__" in path.split("/") or path.endswith((".pyc", ".pyo"))


def is_rule(path):
    if is_build_output(path):
        return False
    if os.path.basename(path) in RULE_NAMES:
        return True
    parts = path.split("/")
    if parts[0] == "rules" and len(parts) == 2 and parts[1].endswith(".md"):
        return True
    if parts[0] == "skills" and len(parts) > 1:
        return True
    if parts[0] == "agents" and len(parts) == 2 and parts[1].endswith(".md"):
        return True
    return parts[0] == ".claude" and len(parts) > 2 and parts[1] in ("skills", "agents")


class Repo(object):
    """Facts of one run: the repo file, the working-tree files, the changed lines of each file."""

    def __init__(self, top, mb, conf):
        self.top, self.mb, self.conf = top, mb, conf
        self.chk = Checker(top, mb)
        self._changes, self._content, self._files = {}, {}, None
        self._manifests, self._lines, self._specs, self._aliases = None, {}, {}, None
        self.warns, self._imports, self._paths = [], {}, {}

    # related-tests-breadth: a package is the nearest folder above a file that holds a real package manifest
    def manifests(self):
        """{folder: {"names": [(marker file, package name)], "deps": set of names}} of every folder with a manifest."""
        if self._manifests is None:
            out = {}
            for p in self.files():
                base = os.path.basename(p)
                if base not in PKG_MARKERS:
                    continue
                got = parse_manifest(base, self.content(p) or "")
                if got is None:
                    continue
                d = out.setdefault(os.path.dirname(p), {"names": [], "deps": set()})
                if got[0]:
                    d["names"].append((base, got[0]))
                d["deps"] |= got[1]
                for extra in extra_names(base, self.content(p) or ""):
                    d["names"].append((base, extra))
                if base == "pyproject.toml":    # the import names: folders with an __init__.py under the package or its src/
                    here = os.path.dirname(p)
                    for q in self.files():
                        if os.path.basename(q) == "__init__.py":
                            mod = os.path.dirname(q)
                            if os.path.dirname(mod) in (here, (here + "/src") if here else "src"):
                                d["names"].append((base, os.path.basename(mod)))
            self._manifests = out
        return self._manifests

    def package_of(self, path):
        d, roots = os.path.dirname(path), self.manifests()
        while d:
            if d in roots:
                return d
            d = os.path.dirname(d)
        return ""

    def inherited_deps(self, pkg):
        """The normalised dependency names of a package and of every manifest folder above it (a workspace root's deps
        count for every member)."""
        out, d, m = set(), pkg, self.manifests()
        while True:
            if d in m:
                out |= set(norm_name(x) for x in m[d]["deps"])
            if not d:
                return out
            d = os.path.dirname(d)

    def depends(self, pkg, other):
        """True when package `pkg` (or a manifest above it) lists the name of package `other` as a dependency."""
        names = [norm_name(n) for _, n in self.manifests().get(other, {"names": []})["names"]]
        return pkg != other and any(n in self.inherited_deps(pkg) for n in names)

    def depends_deep(self, pkg, other):
        """depends(), through other packages in between (web -> ui -> shared)."""
        seen, todo = {other}, [other]
        while todo:
            cur = todo.pop()
            for r in set(self.manifests()) | {""}:
                if r not in seen and self.depends(r, cur):
                    if r == pkg:
                        return True
                    seen.add(r)
                    todo.append(r)
        return False

    @staticmethod
    def near(a, b):
        """Two package folders are the same or one holds the other (the root holds everything): a link can exist."""
        return a == b or a == "" or b == "" or a.startswith(b + "/") or b.startswith(a + "/")

    def link_pattern(self, pkg):
        """A regex of how code of another package names this package (by the marker kind), or None."""
        parts = []
        for marker, name in self.manifests().get(pkg, {"names": []})["names"]:
            e = re.escape(name)
            if marker in ("package.json", "go.mod"):
                # name/... anywhere in a string; the bare name only as an import, require or mock argument (not a value)
                parts.append("[\"'`]" + e + "/")
                parts.append("\\b(?:from|import|require|mock|doMock|requireActual)\\s*\\(?\\s*[\"'`]" + e + "[\"'`]")
            elif marker == "pubspec.yaml":
                parts.append("package:" + e + "/")
            else:   # python and rust names: - . _ are one letter
                v = "[-_.]".join(re.escape(x) for x in re.split(r"[-_.]", name))
                parts.append("(?:\\b(?:from|import|use)\\s+|[\"'`])" + v + "(?![\\w-])")
                parts.append("(?<![\\w])" + v + "::")
        return re.compile("|".join(parts)) if parts else None

    def aliases(self):
        """[(base folder, prefix, suffix, has star, targets)] of the tsconfig/jsconfig `paths` of the repo. A config that
        cannot be read is said in self.warns (one line), never silently skipped."""
        if self._aliases is None:
            out = []
            for p in self.files():
                base = os.path.basename(p)
                if base not in ("tsconfig.json", "jsconfig.json") and not re.match(r"^tsconfig\..*\.json$", base):
                    continue
                try:
                    data = jsonc_loads(self.content(p) or "")
                except Exception:
                    self.warns.append("note: %s could not be read as JSON with comments: its path aliases are not used" % p)
                    continue
                co = data.get("compilerOptions") if isinstance(data, dict) else None
                paths = co.get("paths") if isinstance(co, dict) else None
                if not isinstance(paths, dict):
                    continue
                root = os.path.normpath(os.path.join(os.path.dirname(p), co.get("baseUrl") or "."))
                for pat, targets in paths.items():
                    targets = [targets] if isinstance(targets, str) else targets
                    pre, star, suf = pat.partition("*")
                    out.append((root, pre, suf, bool(star), [t for t in (targets or []) if isinstance(t, str)]))
            self._aliases = out
        return self._aliases

    def alias_paths(self, path):
        """The repo paths a test's import strings resolve to: a ./ or ../ path against the test's folder, a tsconfig alias
        against its paths (each also without its extension)."""
        if path not in self._specs:
            out, als, here = set(), self.aliases(), os.path.dirname(path)

            def add(p):
                out.add(p)
                root, ext = os.path.splitext(p)
                if ext in CODE_EXT + MARKUP_EXT + (".json",):
                    out.add(root)
            for spec in set(SPEC.findall(self.content(path) or "")):
                if spec.startswith("."):
                    add(os.path.normpath(os.path.join(here, spec)))
                for root, pre, suf, star, targets in als:
                    if star:
                        if not (len(spec) >= len(pre) + len(suf) and spec.startswith(pre) and spec.endswith(suf)):
                            continue
                        rest = spec[len(pre):len(spec) - len(suf)]
                    elif spec == pre:
                        rest = ""
                    else:
                        continue
                    for t in targets:
                        add(os.path.normpath(os.path.join(root, t.replace("*", rest) if star else t)))
            self._specs[path] = out
        return self._specs[path]

    def path_cands(self, test):
        """(tails, exacts) of the quoted paths in the code of a test (comments left out): the literal segments of each
        join/resolve call or path string with . .. and empty parts dropped, joined; and the paths as written."""
        if test not in self._paths:
            body = body_without_comments(self, test)
            tails, exacts = set(), set()

            def clean(x):
                return re.sub(r"\$\{[^}]*\}", "", x).strip()
            for args in call_args(body):
                lits = [clean(x) for x in QUOTED.findall(args)]
                lits = [x for x in lits if x]
                if lits:
                    joined = "/".join(x.strip("/") for x in lits)
                    if joined.strip("/"):       # (an empty or separator-only path would stand for the package root)
                        exacts.add(joined)
                    parts = [q for x in lits for q in x.split("/") if q not in ("", ".", "..")]
                    if parts:
                        tails.add("/".join(parts))
            for spec in SPEC.findall(body):
                x = clean(spec)
                if x and " " not in x:
                    exacts.add(x.lstrip("/") if x.startswith("/") else x)
                    parts = [q for q in x.split("/") if q not in ("", ".", "..")]
                    if len(parts) >= 2:
                        tails.add("/".join(parts))
            self._paths[test] = (tails, exacts)
        return self._paths[test]

    def reads(self, test, path):
        """True when the test names a folder, a glob or a path by its segments that holds (or is) the changed file."""
        tails, exacts = self.path_cands(test)
        if not tails and not exacts:
            return False
        pkg = self.package_of(path)
        if not self.near(self.package_of(test), pkg):
            # another app: a tail counts only when it names the changed package's own folder (plus-api/src, plus/app)
            tails = set(t for t in tails if os.path.basename(pkg) in t.split("/"))
        parts = path.split("/")
        prefixes = ["/".join(parts[:i]) for i in range(1, len(parts) + 1)]
        bases = set(os.path.basename(d) for d in self.manifests() if d)
        for tail in tails:
            if "*" in tail or "?" in tail:
                continue
            if tail.count("/") == 0 and tail not in bases:
                continue
            if any(q == tail or q.endswith("/" + tail) for q in prefixes):
                return True
        for base in set([os.path.dirname(test), self.package_of(test), ""]):
            for cand in exacts:
                r = os.path.normpath(os.path.join(base, cand))
                if r in (".", "") or r.startswith(".."):
                    continue
                if re.search(r"[*?\[]", r):
                    literal = re.split(r"[*?\[]", r, 1)[0]
                    prefix = literal.rsplit("/", 1)[0] if "/" in literal else ""
                    if prefix and (not pkg or prefix == pkg or prefix.startswith(pkg + "/")) and glob_regex(r).match(path):
                        return True
                elif path.startswith(r + "/") and (not pkg or r == pkg or r.startswith(pkg + "/")) \
                        and (r.count("/") >= 1 or r in self.manifests()):
                    return True     # (a folder of one part that is no package, like bin or src, names too little)
        return False

    def imports_pkg(self, pkg, other):
        """True when a source file of package `pkg` names package `other` by its name (an import, declared or not)."""
        key = (pkg, other)
        if key not in self._imports:
            link, hit = self.link_pattern(other), False
            if link is not None:
                for f in self.files():
                    if (not pkg or f.startswith(pkg + "/")) and ext_of(f) in CODE_EXT + MARKUP_EXT \
                            and self.package_of(f) == pkg and link.search(self.content(f) or ""):
                        hit = True
                        break
            self._imports[key] = hit
        return self._imports[key]

    def import_lines(self, path):
        """The lines of the file that belong to an import statement, a multi-line one up to its closing ) or }."""
        if path not in self._lines:
            out, depth, left = [], 0, 0
            for line in (self.content(path) or "").split("\n"):
                if depth > 0 and left > 0:
                    out.append(line)
                    left -= 1
                    depth += sum(line.count(c) for c in "({[") - sum(line.count(c) for c in ")}]")
                elif IMPORT_LINE.match(line):
                    out.append(line)
                    depth = sum(line.count(c) for c in "({[") - sum(line.count(c) for c in ")}]")
                    left = 300
            self._lines[path] = out
        return self._lines[path]

    def globs(self, key):
        items = split_globs(self.conf.get(key, ""))
        if key == "not_db_paths":   # same refusal as agent_conf: a wildcard in the first path part would hide every migration
            for i in items:
                msg = "SETTINGS: not_db_paths item '%s' is too broad (no folder or a wildcard in its first path part), left out" % i
                if i and agent_conf.not_db_too_broad(i) and msg not in self.warns:
                    self.warns.append(msg)
            items = [i for i in items if not agent_conf.not_db_too_broad(i)]
        return items

    def content(self, path):
        if path not in self._content:
            try:
                with open(os.path.join(self.top, path), "rb") as fh:
                    raw = fh.read()
                self._content[path] = None if b"\0" in raw[:4096] else text_of(raw)
            except OSError:
                self._content[path] = None
        return self._content[path]

    def old_content(self, path):
        proc = git(self.top, "show", "%s:%s" % (self.mb, path), check=False)
        return text_of(proc.stdout) if proc.returncode == 0 and b"\0" not in proc.stdout[:4096] else None

    def files(self):
        """Every file of the working tree (tracked and untracked, not ignored) that still exists."""
        if self._files is None:
            names = set()
            for args in (("ls-files", "-z"), ("ls-files", "--others", "--exclude-standard", "-z")):
                for item in git(self.top, *args).stdout.split(b"\0"):
                    item = text_of(item)
                    if item and os.path.isfile(os.path.join(self.top, item)):
                        names.add(item)
            self._files = sorted(names)
        return self._files

    def changes(self, path, status):
        """([(old line no, text)], [(new line no, text)]) of the file against the merge base."""
        key = (path, status)
        if key in self._changes:
            return self._changes[key]
        removed, added = [], []
        if status == "A":
            body = self.content(path)
            added = [(n + 1, t) for n, t in enumerate((body or "").split("\n")[:-1] if body and body.endswith("\n")
                                                      else (body or "").split("\n"))] if body else []
        else:
            proc = git(self.top, "diff", "--no-renames", "--no-color", "--no-ext-diff", "-U0", self.mb, "--", path)
            old_no = new_no = 0
            for line in text_of(proc.stdout).split("\n"):
                m = re.match(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
                if m:
                    old_no, new_no = int(m.group(1)), int(m.group(3))
                    continue
                if old_no == 0 and new_no == 0:
                    continue
                if line.startswith("-"):
                    removed.append((old_no, line[1:]))
                    old_no += 1
                elif line.startswith("+"):
                    added.append((new_no, line[1:]))
                    new_no += 1
        self._changes[key] = (removed, added)
        return removed, added

    def kinds(self, path, status):
        """(kinds joined by +, reason) of one changed file."""
        kinds, why = self._kinds(path, status)
        reg = first_glob(self.globs("registry_files"), path)
        if reg is not None and first_glob(self.globs("test_config"), path) is not None and kinds in ("code", "text", "style"):
            kinds, why = "code", "registry_files %s" % reg   # (only a test_config match becomes code; CI, DB and data stay)
        nd = first_glob(self.globs("not_db_paths"), path)
        if nd is not None and (is_schema_name(os.path.basename(path)) or any(d.lower() in MIGRATION_DIRS for d in path.split("/")[:-1])):
            why = ("%s; not_db_paths %s" % (why, nd)) if kinds == "data-script" else "not_db_paths %s" % nd   # said, so a wrong glob shows; the data_scripts reason stays
        if first_glob(self.globs("core_paths"), path) is not None:
            kinds += "+core"
        return kinds, why

    def _kinds(self, path, status):
        name, ext = os.path.basename(path), ext_of(path)
        if name == "package.json":
            if package_deps_changed(self.top, self.mb, path, status):
                return "deps", "built-in: package.json deps"
        else:
            built = builtin_kind(path, self.globs("not_db_paths"))
            if built and built[0] == "deps":
                return "deps", "built-in: %s" % built[1]
        glob = first_glob(self.globs("test_config"), path)
        reg = first_glob(self.globs("registry_files"), path)
        if glob is not None and reg is None:
            return "ci", "test_config %s" % glob
        if is_ci(path):
            return "ci", "built-in: ci"
        built = builtin_kind(path, self.globs("not_db_paths"))
        if built and built[0] == "migration":
            kinds = ["migration"]
            if is_schema_name(name):
                kinds.append("schema")
            if ext in CODE_EXT:
                kinds.append("code")
            return "+".join(kinds), "built-in: migration"
        if built:
            return built[0], "built-in: %s" % built[1]
        glob = first_glob(self.globs("data_scripts"), path)
        if glob is not None:
            if status == "M":   # level-data-comments: a comment or whitespace only edit is no data change
                shape = self.chk.data_comment_shape(path)
                if shape:
                    return "text", "%s (data_scripts %s)" % (shape, glob)
            return "data-script", "data_scripts %s" % glob
        if (ext not in TEXT_EXT and ext not in ASSET_EXT and status != "D"
                and in_task_folder(path)):
            added_text = "\n".join(t for _, t in self.changes(path, status)[1])
            if DATA_WRITE.search(added_text) or ORM_WRITE.search(added_text):
                return "data-script", "built-in: data-script"
        if is_rule(path):
            return "rule", "rule file"
        if ext in TEXT_EXT:
            return "text", "text file"
        if is_docs_only_path(path) and os.path.basename(path) != "agent_repo.conf":   # docs-only-gate: an agent file or an ignore list is text, not code
            return "text", "docs-only path"
        if ext in STYLE_EXT:
            return "style", "style file"
        if ext in ASSET_EXT:
            return "asset", "asset file"
        if ext in MARKUP_EXT:
            return self.component(path, status)
        if status == "A":
            return "code", "new file"
        if status == "D":
            return "code", "deleted file"
        hunks, binary = self.chk.hunks(path)
        if binary:
            return "code", "binary file"
        shape = self.chk.comment_shape(path)
        if shape:
            return "text", shape
        return self.chk.code(path, hunks)

    def component(self, path, status):
        if status == "A":
            return "code", "new component file"
        if status == "D":
            return "code", "deleted component file"
        hunks, binary = self.chk.hunks(path)
        if not binary:
            shape = self.chk.comment_shape(path)
            if shape:
                return "text", shape
            kinds, why = self.chk.code(path, hunks)
            if kinds != "code":
                return kinds, why
        return "code", "component file"


# ------------------------------------------------------------------ DIFF SCAN

TEST_DIRS = ("tests", "test", "__tests__", "spec", "e2e")
TEST_NAME = re.compile(r"^(test_.*|.*_test\..*|.*\.test\..*|.*\.spec\..*|.*Tests?\.[A-Za-z]+|.*_spec\..*|.*\.[A-Za-z0-9]+-spec\.[^.]+|.*\.e2e\.[^.]+)$")
SKIP_MARKS = ("unittest.skip", "skipTest(", "pytest.mark.skip", "xit(", "it.skip(", "describe.skip(",
              "test.skip(", "xdescribe(", "@Disabled")
SKIP_TRUE = re.compile(r"\bskip:\s*true\b")
DEBUG_MARKS = (("console.log(", re.compile(r"console\.log\(")), ("debugger", re.compile(r"\bdebugger\b")),
               ("breakpoint()", re.compile(r"\bbreakpoint\(\)")), ("pdb.set_trace", re.compile(r"pdb\.set_trace")),
               ("binding.pry", re.compile(r"binding\.pry")), ("var_dump(", re.compile(r"\bvar_dump\(")))
SECRETS = (("aws access key", re.compile(r"\bA(?:KIA|SIA)[0-9A-Z]{16}\b")),
           ("private key", re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----")),
           ("github token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
           ("slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
           ("google api key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
           ("api key", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}")),
           ("hardcoded credential", re.compile(
               r"""(?i)\b(?:password|passwd|secret|token|api[_-]?key|private[_-]?key)\w*["']?\s*[:=]\s*["'][^"'\s]{8,}["']""")))
TEST_DEF = (re.compile(r"^\s*(?:async\s+)?def\s+(test\w*)\s*\("),
            re.compile(r"""\b(?:it|test|describe)(?:\.\w+)?\s*\(\s*(['"`])(.+?)\1"""))


def is_test_file(path):
    return bool(TEST_NAME.match(os.path.basename(path))) and ext_of(path) in CODE_EXT


def in_test_place(path):
    return is_test_file(path) or any(part in TEST_DIRS for part in path.split("/")[:-1])


def secret_file(path):
    name = os.path.basename(path).lower()
    return (name.startswith(".env") or path.startswith(".secrets/") or "/.secrets/" in path
            or name.endswith((".pem", ".key", ".p12", ".pfx")) or name == "credentials.json"
            or name.startswith(("id_rsa", "id_ed25519", "id_ecdsa", "id_dsa")))


def test_names(lines):
    names = set()
    for _, text in lines:
        m = TEST_DEF[0].match(text)
        if m:
            names.add(m.group(1))
            continue
        m = TEST_DEF[1].search(text)
        if m:
            names.add(m.group(2))
    return names


def code_lines(repo, path):
    """{line no: the line with strings and comments blanked} of the file, or None without a lexer."""
    family = COMMENT_FAMILIES.get(ext_of(path))
    if family is None:
        return None
    body = repo.content(path)
    if not body:
        return None
    try:
        segs = family[0](body)
    except Exception:
        return None
    if segs is None:
        return None
    text = "".join(t if k == "code" else re.sub(r"[^\n]", " ", t) for k, t in segs)
    if len(text) != len(body):
        return None
    return dict((n + 1, t) for n, t in enumerate(text.split("\n")))


def body_without_comments(repo, path):
    """The file text with comment segments blanked and strings kept; the raw text without a lexer. Cached on the repo:
    a plan asks for the same test file once per changed file."""
    cache = repo.__dict__.setdefault("_bare", {})
    if path not in cache:
        cache[path] = bare_text(repo, path)
    return cache[path]


def bare_text(repo, path):
    body = repo.content(path) or ""
    family = COMMENT_FAMILIES.get(ext_of(path))
    if family is None or not body:
        return body
    try:
        segs = family[0](body)
    except Exception:
        return body
    if segs is None:
        return body
    text = "".join(re.sub(r"[^\n]", " ", t) if k == "comment" else t for k, t in segs)
    return text if len(text) == len(body) else body


# test-purge-standard slice 2: rubbish tests (a word-check of a doc text, a count pin of a doc or a table) in the added
# lines of a test file. A doc is tied to the assert by a read in the same test function (or in setUp / at module level);
# a result made from the doc (to_html(md)) is not the doc.
RUBBISH_EXT = (".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".dart")
DOC_NAME = re.compile(r"""["'`][^"'`\n]*(?:\.(?:md|html?)\b|SKILL|\b(?:rules|skills|agents)/)[^"'`\n]*["'`]|["'](?:rules|skills|agents)["']""")
BARE_WORD = re.compile(r"""^["'](?:rules|skills|agents)["']$""")
LOADER_NAME = re.compile(r"^(?:load|read|get|fetch|open)\w*$")
PATH_CALL = re.compile(r"^(?:join\w*|resolve|Path|normalize\w*)$", re.I)


def enclosing_call(text, i):
    """The name of the call whose '(' encloses text[i] (walking back, counting nesting and skipping quoted text), or ''."""
    depth, k, quote = 0, i - 1, None
    while k >= 0:
        c = text[k]
        if quote:
            if c == quote and (k == 0 or text[k - 1] != "\\"):
                quote = None
        elif c in "\"'`":
            quote = c
        elif c in ")]}":
            depth += 1
        elif c in "([{":
            if depth == 0:
                if c != "(":
                    return ""
                m = re.search(r"([\w.]+)\s*$", text[:k])
                return m.group(1) if m else ""
            depth -= 1
        k -= 1
    return ""


def doc_name_in(text):
    """A doc name in TEXT: DOC_NAME, except a bare rules / skills / agents word that is the last argument of a load / read /
    get / fetch / open call that is no path call (load_fixture("agents") reads a fixture, not the rules folder)."""
    for m in DOC_NAME.finditer(text):
        if not BARE_WORD.match(m.group()):
            return True
        if not re.match(r"\s*\)", text[m.end():]):
            return True
        name = enclosing_call(text, m.start()).split(".")[-1]
        if not (LOADER_NAME.match(name) and not PATH_CALL.match(name)):
            return True
    return False
TEMPLATE_NAME = re.compile(r"\.(?:html?|hbs|handlebars|j2|jinja2?|tmpl|mustache|ejs|pug)\b")
READ_CALL = re.compile(r"\b(?:read\w*|open|load\w*)\s*\(|\.read_text\(|readFileSync|readAsString|\bFile\(|\?raw")
ASSIGN = re.compile(r"^\s*(?:(?:final|const|var|let|late|String|export)\s+)*((?:self\.)?\w+)\s*=(?!=)\s*(.*?);?\s*$")
IMPORT_RAW = re.compile(r"^\s*import\s+(\w+)\s+from\s+[\"'][^\"']*\?raw[\"']")
WITH_AS = re.compile(r"\bas\s+(\w+)\s*:")
TEXT_OF = r"(?:\.(?:read|readlines|lower|upper|strip|splitlines|split|decode)\([^()]*\))*"
PY_SETUP = re.compile(r"^(\s*)(?:async\s+)?def\s+(\w+)")
JS_SETUP = re.compile(r"^\s*(?:beforeEach|beforeAll|setUp|setUpAll|describe|group)\b")
JS_TEST = re.compile(r"^\s*(?:it|test|testWidgets)\b")
CONTAINS_MARK = re.compile(
    r"\bassert(?:Not)?(?:In|Regex|Contains|RegexpMatches)\(|\bassert(?:True|False)\(\s*[^()]*?\bin\b|\bassert\s+.*\bin\b"
    r"|\.(?:toContain|toMatch|toInclude|toContainEqual|includes|contains|startsWith|endsWith)\(|\bcontains\(|\bmatches\(")
ASSERT_WORD = re.compile(r"assert|expect")
KEEP = re.compile(r"(?:#|//)\s*keep:\s*\S")
INT = re.compile(r"\d+")
UPPER_TABLE = re.compile(r"^(?:\w+\.)*[A-Z][A-Z0-9_]+$")


def split_args(text, i):
    """([top-level arguments], index after the closing paren) of the call whose '(' is text[i]; None if unbalanced."""
    depth, args, start, quote, k = 0, [], i + 1, None, i
    while k < len(text):
        c = text[k]
        if quote:
            if c == "\\":
                k += 1
            elif c == quote:
                quote = None
        elif c in "\"'`":
            quote = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth == 0:
                args.append(text[start:k])
                return args, k + 1
        elif c == "," and depth == 1:
            args.append(text[start:k])
            start = k + 1
        k += 1
    return None


def named(text, name):
    return re.search(r"(?<![\w.])%s(?!\w)" % re.escape(name), text) is not None


PRODUCED = re.compile(r"\bself\.(?:tmp\w*|project|repo|target|dir|out\w*|work\w*|t)\b"
                      r"|\b(?:tmp|temp)(?:_\w*|dir\w*|file\w*)?\b|\btempfile\b|\b(?:work_?dir|out_?dir|output_?dir|sandbox|cwd)\b",
                      re.I)


def is_read(line, tags):
    if PRODUCED.search(line) or any(k == "prod" and named(line, n) for n, k in tags.items()):
        return False   # a file the test's own sandbox made (the tool's output) is behaviour, not a doc
    m = re.search(r"\bload\w*\(\s*([^(),]*)(?:,[^()]*)?,\s*(?:(?<!\$)\{|\w+=|[A-Za-z_]\w*\s*\))", line)
    if m and not (doc_name_in(m.group(1)) and not TEMPLATE_NAME.search(m.group(1))):
        return False   # load_template(name, data) renders; it does not read. A doc name first (.md) is a read.
    return bool(READ_CALL.search(line)) and (doc_name_in(line)
                                             or any(k == "path" and named(line, n) for n, k in tags.items()))


def doc_value(rhs, tags):
    """'text' when the right side reads a doc or is a doc text, 'path' when it names a doc, else None."""
    if is_read(rhs, tags):
        return "text"
    if re.match(r"^(\S+?)%s$" % TEXT_OF, rhs.strip()):
        base = re.match(r"^(\S+?)(?:\.(?:read|readlines|lower|upper|strip|splitlines|split|decode)\([^()]*\))*$", rhs.strip())
        if base and tags.get(base.group(1)) == "text":
            return "text"
    if PRODUCED.search(rhs) or any(k == "prod" and named(rhs, n) for n, k in tags.items()):
        return "prod"
    if doc_name_in(rhs):
        return "path"
    return None


def doc_tags(rows, wanted):
    """{line no: {name: 'text' | 'path'}} just before each wanted line, by test function."""
    shared, local, mode, def_indent, snap, module = {}, {}, "shared", None, {}, {}
    for n, row in enumerate(rows, 1):
        strip = row.strip()
        if strip and not strip.startswith(("#", "//")):
            indent = len(row) - len(row.lstrip())
            m = PY_SETUP.match(row)
            if re.match(r"^\s*class\s+\w+", row):
                shared, local, mode, def_indent = dict(module), {}, "shared", None
            elif m:
                shared_def = m.group(2).lower().startswith("setup")
                mode, def_indent = ("shared" if shared_def else "local"), len(m.group(1))
                if not shared_def:
                    local = {}
            elif JS_TEST.match(row):
                mode, local, def_indent = "local", {}, indent
            elif JS_SETUP.match(row):
                mode, local, def_indent = "shared", {}, None
            elif def_indent is not None and indent <= def_indent and not strip.startswith(("@", ")", "]", "}")):
                mode, def_indent = "shared", None
        shared.update(module)
        view = dict(shared)
        view.update(local)
        if n in wanted:
            snap[n] = dict((k, v) for k, v in view.items() if v)
        if not strip or strip.startswith(("#", "//")):
            continue
        target = shared if mode == "shared" else local
        if mode == "shared" and indent == 0:
            target = module
            shared.update(module)
        m = IMPORT_RAW.match(row)
        if m:
            target[m.group(1)] = "text"
            continue
        if "with " in row or "async with" in row:
            m = WITH_AS.search(row)
            if m and is_read(row, view):
                target[m.group(1)] = "text"
                continue
        m = ASSIGN.match(row)
        if m and not ASSERT_WORD.search(row.split("=")[0]):
            target[m.group(1)] = doc_value(m.group(2), view)
    return snap


def enclosing_call(code, pos):
    """The name of the call whose argument list holds code[pos], '' when none."""
    depth = 0
    for k in range(pos - 1, -1, -1):
        c = code[k]
        if c in ")]}":
            depth += 1
        elif c in "([{":
            if depth == 0:
                m = re.search(r"([\w.]*)\s*$", code[:k])
                return m.group(1).split(".")[-1] if c == "(" and m else ""
            depth -= 1
    return ""


ASSERT_CALL = re.compile(r"^(?:assert\w*|expect|require|ok)$")


def doc_subject(text, code, tags):
    """True when the line holds a doc itself as the subject of its assert: an inline read, or a tagged text name that is a
    direct argument of the assert call (a result made from it, to_html(md), is not the doc)."""
    if is_read(text, tags):
        return True
    for name, kind in tags.items():
        if kind != "text":
            continue
        for m in re.finditer(r"(?<![\w.])%s(?!\w)" % re.escape(name), code):
            before = code[:m.start()].rstrip()
            after = code[m.end():].lstrip()
            if after.startswith(".") and not re.match(r"\.(?:lower|upper|strip|includes|contains|startsWith|endsWith)\b", after):
                continue
            call = enclosing_call(code, m.start())
            if ASSERT_CALL.match(call):
                if call in ("assertIn", "assertNotIn"):
                    ok = before.endswith(",")   # only the container (2nd argument) is the doc, not the needle
                else:
                    ok = before.endswith(("(", ","))
                if ok:
                    return True
            if re.search(r"\bin$", before) and (not call or ASSERT_CALL.match(call)):
                return True
    return False


TEXT_OPS = r"(?:\.(?:split|splitlines|strip|lower|upper|readlines|read|trim|decode|toString)\([^()]*\)|\.lines)*"


def is_doc_expr(thing, tags):
    """The doc itself or the doc through text operations; a doc passed into any other call is a result, not the doc."""
    thing = thing.strip()
    if re.match(r"^[\w.]*\b(?:read\w*|open|load\w*|File|Path)\b", thing) and is_read(thing, tags):
        return True
    for name, kind in tags.items():
        if kind == "text" and re.match(r"^%s%s$" % (re.escape(name), TEXT_OPS), thing):
            return True
    m = re.match(r"^re\.(?:findall|finditer|split)\(", thing)
    if m:
        got = split_args(thing, m.end() - 1)
        return bool(got) and any(is_doc_expr(a, tags) for a in got[0])
    return False


def doc_counted(thing, tags, table_ok=True):
    thing = thing.strip()
    return is_doc_expr(thing, tags) or bool(table_ok and UPPER_TABLE.match(thing))


def counted_thing(subject, whole):
    """The thing a count expression counts, or None."""
    subject = subject.strip()
    if whole:
        return subject
    m = re.match(r"^len\((.*)\)$", subject, re.S)
    if m:
        return m.group(1)
    m = re.match(r"^(.*)\.count\(.*\)$", subject, re.S)
    if m:
        return m.group(1)
    m = re.match(r"^(.*)\.(?:length|count|size)$", subject, re.S)
    return m.group(1) if m else None


def count_pins(line, tags):
    """True when the line asserts a literal number against a count of a doc, a doc read or an UPPER_CASE table."""
    found = []
    for m in re.finditer(r"\b(assert(?:Equals?|Count\w*)|expect)\(", line):
        got = split_args(line, m.end() - 1)
        if not got:
            continue
        args, end = got
        args = [a.strip() for a in args]
        if m.group(1) == "expect":
            rest = line[end:]
            t = re.match(r"\s*\.(toBe|toEqual|toStrictEqual|toHaveLength)\(\s*(\d+)\s*\)", rest)
            if t:
                found.append((args[0], t.group(1) == "toHaveLength"))
            elif len(args) >= 2:
                d = re.fullmatch(r"(?:equals\(\s*)?(\d+)\s*\)?|hasLength\(\s*\d+\s*\)", args[1])
                if d:
                    found.append((args[0], args[1].startswith("hasLength")))
        elif len(args) >= 2:
            if INT.fullmatch(args[1]):
                found.append((args[0], False))
            elif INT.fullmatch(args[0]):
                found.append((args[1], False))
    m = re.match(r"^\s*assert\s+(.+?)\s*==\s*(\d+)\s*(?:,.*)?$", line) or re.match(r"^\s*assert\s+(\d+)\s*==\s*(.+?)\s*$", line)
    if m:
        a, b = m.group(1), m.group(2)
        found.append((b if INT.fullmatch(a) else a, False))
    for subject, whole in found:
        thing = counted_thing(subject, whole)
        if thing is not None and doc_counted(thing, tags, not re.search(r"\.count\(", subject)):
            return True
    return False


def rubbish_tests(repo, path, status, removed, added):
    """['word-check test: path:no' / 'count pin: path:no'] of the added lines of one test file."""
    if status == "D" or ext_of(path) not in RUBBISH_EXT or not in_test_place(path) or not added:
        return []
    masked = code_lines(repo, path) or {}
    rows = (repo.content(path) or "").split("\n")
    moved = set(t.strip() for _, t in removed)
    tags = doc_tags(rows, set(no for no, _ in added))
    out = []
    for no, text in added:
        if text.strip() in moved or not text.strip():
            continue
        code = masked.get(no, text)
        if not ASSERT_WORD.search(code):
            continue
        before = rows[no - 2] if 2 <= no <= len(rows) + 1 else ""
        if KEEP.search(text) or KEEP.search(before):
            continue
        here = tags.get(no, {})
        if count_pins(text, here):
            out.append("count pin: %s:%d" % (path, no))
        elif CONTAINS_MARK.search(text) and doc_subject(text, code, here):
            out.append("word-check test: %s:%d" % (path, no))
    return out


def diff_scan(repo, changed, kinds, scope):
    out = []
    for path in sorted(changed):
        status = changed[path]
        if scope and first_glob(scope, path) is None:
            out.append("outside scope: %s" % path)
        removed, added = repo.changes(path, status)
        if is_test_file(path):
            if status == "D":
                out.append("deleted test: %s" % path)
            else:
                gone = test_names(removed) - test_names(added)
                for name in sorted(gone):
                    out.append("removed test: %s: %s" % (path, name))
            out.extend(rubbish_tests(repo, path, status, removed, added))
            masked = code_lines(repo, path) if status != "D" else None
            for no, text in added:
                text = (masked or {}).get(no, text)
                if any(m in text for m in SKIP_MARKS) or SKIP_TRUE.search(text):
                    out.append("skipped test: %s:%d" % (path, no))
        if status != "D" and secret_file(path):
            out.append("secret file: %s" % path)
        if status != "D":
            for no, text in added:
                for kind, rx in SECRETS:
                    if rx.search(text):
                        out.append("secret: %s:%d %s" % (path, no, kind))
                        break
        if status != "D" and not in_test_place(path) and "code" in kinds[path][0].split("+"):
            masked = code_lines(repo, path)
            for no, text in added:
                text = (masked or {}).get(no, text)
                for mark, rx in DEBUG_MARKS:
                    if rx.search(text):
                        out.append("debug leftover: %s:%d %s" % (path, no, mark))
    return out


# ------------------------------------------------------------------ text only (text-only-no-reviewer)
# An API file whose change is user text only does not plan SECURITY or CONTRACT CHECK. Any doubt: planned as before.

TEXT_KEYS = ("action", "caption", "description", "footer", "heading", "help", "helperText", "hint", "label",
             "placeholder", "subtitle", "summary", "title", "tooltip")
TEXT_KEY = re.compile(r"[{,]\s*(?:%s):[ \t]*$" % "|".join(TEXT_KEYS))      # in the code right before the literal
TEXT_WORD = re.compile(r"[(\"\u201c\u2018]*[^\W_]+(?:[-/'\u2019][^\W_]+)*[)\"\u201d\u2019]*[.,;:!?\u2026]*[)\"\u201d\u2019]*")
TEXT_SIGNS = ("&", "-", "\u2013", "\u2014", "\u203a", "\u2192")
TEXT_SQL = re.compile(r"(?:select|insert|update|delete|create|alter|drop|truncate|with|grant|revoke|merge|replace)\b"
                      r".*\b(?:from|into|set|table|index|to|as|on|view|column)\b", re.I)
TEXT_AI = re.compile(r"prompt|llm|openai|anthropic|gemini|claude|gpt|input_?schema|seed", re.I)  # behaviour or data
JS_TEST = re.compile(r"\.(?:[a-z0-9]+-)?(?:spec|test)\.[cm]?[jt]sx?$")     # stricter than in_test_place: names only
TEXT_DB = re.compile(r"\bwhere\s*:|[{,]\s*where\s*(?=[,}])"          # in code: the file talks to the database
                     r"|\.\s*(?:find\w*|count|upsert|update\w*|insert\w*|save|create\w*|delete\w*|remove|query|exist\w*)"
                     r"\s*(?:\(|<|\?\.\s*\()")                                  # <: type arguments, not read further
BRACKET = re.compile(r"[()\[\]{}]")
BRACKET_PAIR = {")": "(", "]": "[", "}": "{"}
API_DECORATOR = re.compile(r"@Api\w*\s*$")              # @ApiOperation({ summary: ... }): API docs, the one call allowed


def in_call(segs, i):
    """True when segment I may sit in the arguments of a call (any open round bracket or template hole), also on
    any doubt about the brackets."""
    stack, holes, inside = [], 0, False
    for n, (kind, text) in enumerate(segs):
        if n == i:
            inside = holes > 0 or ("(", False) in stack
        if kind == "str" and text[:1] in "}`":                  # a template piece (a tag makes it a call)
            holes += text.endswith("${") - text.startswith("}")
        if kind != "code":
            continue
        if re.search(r"\\[()\[\]{}]", text):                      # a regex: its brackets cannot be counted
            return True
        for m in BRACKET.finditer(text):
            c = m.group()
            if c not in BRACKET_PAIR:
                stack.append((c, c == "(" and bool(API_DECORATOR.search(text[:m.start()]))))
            elif not stack or stack.pop()[0] != BRACKET_PAIR[c]:
                return True
    return inside or bool(stack) or holes != 0


def is_user_text(lit):
    """A quoted literal that reads as a sentence: a capital first, 4 words or more, plain words and punctuation only."""
    body = lit[1:-1]
    words = body.split(" ")
    return (lit[0] in "\"'" and body[:1].isupper() and not TEXT_SQL.match(body)
            and all(w in TEXT_SIGNS or TEXT_WORD.fullmatch(w) for w in words)
            and sum(1 for w in words if len(re.sub(r"[\W\d_]", "", w)) > 1) >= 4)


def written_forms(text):
    """TEXT as a source may hold it: as it is, or with a quote escaped."""
    return set((text, text.replace("'", "\\'"), text.replace('"', '\\"')))


def text_changes(old, new, ext):
    """[(old, new)] when the two sources differ only in user text at a text key; else [] (also: no lexer, unsure)."""
    if ext not in SLASH_JS or TEXT_AI.search(old) or TEXT_AI.search(new):
        return []
    a, b = lex_slash(old, ext), lex_slash(new, ext)
    if a is None or b is None or len(a) != len(b):
        return []
    if any(TEXT_DB.search(" ".join(t for k, t in segs if k == "code")) for segs in (a, b)):
        return []
    pairs, rest = [], []
    for i, (x, y) in enumerate(zip(a, b)):
        if x == y:
            rest.append(x[1])
            continue
        if not (x[0] == y[0] == "str" and 0 < i < len(a) - 1 and a[i - 1][0] == a[i + 1][0] == "code"
                and TEXT_KEY.search(a[i - 1][1]) and a[i + 1][1].lstrip()[:1] in (",", "}")
                and is_user_text(x[1]) and is_user_text(y[1]) and not in_call(a, i)):
            return []
        pairs.append((x[1][1:-1], y[1][1:-1]))
    rest = "\0".join(rest).lower()
    return [] if any(f.lower() in rest for p in pairs for t in p for f in written_forms(t)) else pairs


def text_only(repo, path, status, kind):
    """The [(old, new)] texts of an API file whose change is user text only and is found in no other file; else []."""
    full = os.path.join(repo.top, path)
    if status != "M" or kind != "code" or TEXT_AI.search(path) or os.path.islink(full):
        return []                                               # core, data, migration, ci ...: planned as before
    if git(repo.top, "diff", "--summary", "--no-renames", repo.mb, "--", path).stdout.strip():
        return []                                               # a mode or type change
    try:
        with open(full, "rb") as fh:
            new = fh.read().decode("utf-8")
        old = git(repo.top, "show", "%s:%s" % (repo.mb, path)).stdout.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    pairs = text_changes(old, new, ext_of(path))
    if not pairs:
        return []
    wanted = []
    for form in sorted(set(f for p in pairs for t in p for f in written_forms(t))):
        wanted += ["-e", form]
    grep = ["grep", "-l", "-z", "-i", "-F"] + wanted
    # the work tree, and the base: a compare that this diff removes counts too
    for args, prefix in ((grep[:1] + ["--untracked"] + grep[1:] + ["--", "."], ""),
                         (grep + [repo.mb, "--", "."], repo.mb + ":")):
        try:
            hit = git(repo.top, *args, check=False)
        except OSError:                                         # too long to run
            return []
        if hit.returncode not in (0, 1) or hit.stderr.strip():  # failed, or a file it could not read
            return []
        files = [text_of(f)[len(prefix):] for f in hit.stdout.split(b"\0") if f]
        if any(f != path and ext_of(f) not in DOC_EXT and not in_test_place(f) for f in files):
            return []                                           # the same text elsewhere: it may be compared
    return pairs


# ------------------------------------------------------------------ RELATED TESTS and groups

def needle(text):
    return re.compile(r"(?<![A-Za-z0-9_])" + re.escape(text) + r"(?![A-Za-z0-9_])")


def name_needles(path):
    name = os.path.basename(path)
    stem = os.path.splitext(name)[0]
    out = [needle(path), needle(name)]
    if len(stem) >= 4:
        out.append(needle(stem))
    return out


def section_codes(repo, path, status):
    """The section codes (R8, W4 ...) of the headings above each changed line of a rule file."""
    codes = set()

    def nearest(lines, no):
        for i in range(min(no, len(lines)) - 1, -1, -1):
            m = HEADING.match(lines[i])
            if m:
                return m.group(1)
        return None

    new = repo.content(path) if status != "D" else None
    old = repo.old_content(path) if status != "A" else None
    if status in ("A", "D"):
        for body in (new, old):
            for line in (body or "").split("\n"):
                m = HEADING.match(line)
                if m:
                    codes.add(m.group(1))
        return codes
    removed, added = repo.changes(path, status)
    for lines, items, body in ((new, added, new), (old, removed, old)):
        if body is None:
            continue
        rows = body.split("\n")
        for no, _ in items:
            code = nearest(rows, no)
            if code:
                codes.add(code)
    return codes


def changed_strings(repo, path, status):
    """Quoted or markup texts of 4 chars or more that differ between old and new lines of a file."""
    removed, added = repo.changes(path, status)

    def strings(items):
        got = set()
        for _, text in items:
            for m in re.finditer(r"\"((?:[^\"\\]|\\.)*)\"|'((?:[^'\\]|\\.)*)'|`([^`]*)`", text):
                got.add(m.group(1) or m.group(2) or m.group(3) or "")
            for m in MARKUP_TEXT.finditer(text):
                got.add(m.group(1).strip())
        return set(s for s in got if len(s) >= 4)
    a, b = strings(removed), strings(added)
    return sorted(a ^ b)


def fill(cmd, tests):
    """The related_cmd with {tests} and {modules} filled; the paths are added when it has no slot."""
    paths = " ".join(shlex.quote(t) for t in tests)     # a run: text goes to a shell: (group) and [id] folders

    def dotted(t):
        f, _, c = t.partition("::")
        return os.path.splitext(f)[0].replace("/", ".") + ("." + c if c else "")
    modules = " ".join(shlex.quote(dotted(t)) for t in tests)
    if "{tests}" not in cmd and "{modules}" not in cmd:
        return (cmd + " " + paths).strip()
    return cmd.replace("{tests}", paths).replace("{modules}", modules)


# flaky-tests B12: tests that pin a script's quiz size by its text, not by naming the script (ask-test, 2026-11-27)
QUIZ_PINS = (("agent-start.sh", "tests/test_script_speed.py"),)
QUIZ_LINE = re.compile(r"^(?:N=\d+|KEY=|SALT=|QFILES=|MAIN_READS=|TASK_READS=|SECOND_READS=)")


def quiz_lines(body):
    """The 1-based line numbers of a script's quiz: its N, KEY, SALT, QFILES and *_READS lines, the QFILES list
    and the quiz_body heredoc (the questions and answers)."""
    rows, out, mode = (body or "").split("\n"), set(), None
    for no, line in enumerate(rows, 1):
        if mode == "heredoc":
            out.add(no)
            if line.strip() == "QUIZ":
                mode = None
            continue
        if mode == "list":
            out.add(no)
            if line.rstrip().endswith(")"):
                mode = None
            continue
        if line.startswith("QFILES=("):
            out.add(no)
            mode = None if line.rstrip().endswith(")") else "list"
        elif QUIZ_LINE.match(line):
            out.add(no)
            if line.startswith("KEY=(") and not line.rstrip().endswith(")"):
                mode = "list"
        elif re.match(r"^\s*cat\s+<<'QUIZ'\s*$", line):
            out.add(no)
            mode = "heredoc"
    return out


def quiz_pins(repo, changed, tests):
    """The pinned tests of a changed script whose quiz lines changed (the test names no script)."""
    found = set()
    for path, status in changed.items():
        for script, pinned in QUIZ_PINS:
            if os.path.basename(path) != script or pinned not in tests:
                continue
            removed, added = repo.changes(path, status)
            new = quiz_lines(repo.content(path)) if status != "D" else set()
            old = quiz_lines(repo.old_content(path)) if status != "A" else set()
            if any(n in old for n, _ in removed) or any(n in new for n, _ in added):
                found.add(pinned)
    return found


PKG_MARKERS = ("package.json", "pubspec.yaml", "go.mod", "pyproject.toml", "Cargo.toml")
# a stem that names no file in particular: only an import, mock or quoted path of the file itself plans a test
GENERIC_STEMS = ("types", "type", "index", "utils", "util", "helpers", "constants", "config", "common", "main", "mod",
                 "base", "shared", "lib", "default", "data", "model", "models", "schema")
GENERIC_DOCS = ("readme", "index", "changelog", "todo", "notes", "license", "contributing")
FOLDER_STEMS = ("index", "__init__", "mod")     # a file that stands for its folder: imported by the folder's name
CALL_START = re.compile(r"\b(?:join|resolve|joinPath|joinpath)\(")


def call_args(body):
    """The argument text of every join/resolve call, up to its matching close paren (nested calls and quotes read)."""
    for m in CALL_START.finditer(body):
        depth, i, quote = 1, m.end(), None
        while i < len(body) and depth > 0:
            c = body[i]
            if quote:
                if c == "\\":
                    i += 1
                elif c == quote:
                    quote = None
            elif c in "\"'`":
                quote = c
            elif c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
            i += 1
        yield body[m.end():i - 1] if depth == 0 else body[m.end():i]


def glob_regex(pattern):
    """A glob as a regex: * and ? stay inside one folder, ** crosses folders."""
    out, i = [], 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
            continue
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
            continue
        out.append("[^/]*" if c == "*" else "[^/]" if c == "?" else re.escape(c))
        i += 1
    return re.compile("".join(out) + r"\Z")
QUOTED = re.compile("[\"'`]([^\"'`\n]*)[\"'`]")
SPEC = re.compile("[\"'`]([^\"'`\n\\\\]{2,200})[\"'`]")


def norm_name(name):
    return re.sub(r"[-_.]", "_", name.lower())


def jsonc_loads(text):
    """JSON with comments and trailing commas, as tsc reads a tsconfig: comments only outside strings."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            k = i + 1
            while k < n and text[k] != '"':
                k += 2 if text[k] == "\\" else 1
            out.append(text[i:k + 1])
            i = k + 1
        elif c == "/" and text[i + 1:i + 2] == "/":
            while i < n and text[i] != "\n":
                i += 1
        elif c == "/" and text[i + 1:i + 2] == "*":
            k = text.find("*/", i + 2)
            i = n if k < 0 else k + 2
        elif c in "}]":
            while out and not out[-1].strip():
                out.pop()
            if out and out[-1] == ",":
                out.pop()
            out.append(c)
            i += 1
        else:
            out.append(c)
            i += 1
    return json.loads("".join(out))


def extra_names(base, text):
    """More names a manifest's package is imported by: a Cargo [lib] name, poetry and setuptools packages."""
    if base not in ("pyproject.toml", "Cargo.toml"):
        return []
    data = toml_load(text)
    if data is None:
        return fallback_names(text)
    out = []
    try:
        if base == "Cargo.toml":
            lib = (data or {}).get("lib") or {}
            if isinstance(lib.get("name"), str):
                out.append(lib["name"])
        else:
            tool = (data or {}).get("tool") or {}
            for item in (tool.get("poetry") or {}).get("packages") or []:
                if isinstance(item, dict) and isinstance(item.get("include"), str):
                    out.append(item["include"].split("/")[0])
            pk = (tool.get("setuptools") or {}).get("packages")
            if isinstance(pk, list):
                out += [x.split(".")[0] for x in pk if isinstance(x, str)]
    except Exception:
        pass
    return out


def toml_load(text):
    """The data of a TOML text, or None: no tomllib (python before 3.11; AGENT_LEVEL_NO_TOMLLIB forces it, for the tests)
    or a text it cannot read. The callers then use fallback_names (never narrower than the parsed data)."""
    try:
        if os.environ.get("AGENT_LEVEL_NO_TOMLLIB"):
            return None
        import tomllib
        return tomllib.loads(text)
    except Exception:
        return None


def fallback_names(text):
    """Without a TOML parser: every `name = "x"` value anywhere (package, lib, project, poetry names; the key may be quoted,
    the value in 1-3 quotes), every `include = "x"` value anywhere in a line, and every quoted value of a `packages = [ ... ]`
    list up to its closing bracket (over several lines), as possible package or module names. Plain patterns and one find,
    no loops that can stall. More names than a parser finds is fine (more tests planned), fewer is not."""
    out = []
    quoted = r"(\"{1,3}|\'{1,3})((?:[^\"\'\n\\]|\\.)+)\1"      # (an escape such as \" or \\ stays inside the value)
    for pattern in (r"\bname[\"\']?[ \t]*=[ \t]*" + quoted, r"\binclude[\"\']?[ \t]*=[ \t]*" + quoted):
        out += [m.group(2) for m in re.finditer(pattern, text)]
    for m in re.finditer(r"\bpackages[\"\']?[ \t]*=[ \t]*\[", text):
        end = text.find("]", m.end())
        chunk = text[m.end():end if end >= 0 else m.end() + 4000][:4000]
        out += [x.group(2) for x in re.finditer(quoted, chunk)]
    more = []
    for v in out:
        v = re.sub(r"\\(.)", r"\1", v)
        more += [v, v.replace("\\", "/").split("/")[0], v.split(".")[0]]
    return out + more


def parse_manifest(base, text):
    """(name or None, set of dependency names) of a package manifest, or None when the file is no manifest (a package.json
    that is a translation file, a list of strings ...: it needs a string name, a dependency section or workspaces)."""
    try:
        if base == "package.json":
            data = json.loads(text)
            if not isinstance(data, dict):
                return None
            name = data.get("name") if isinstance(data.get("name"), str) else None
            deps = set()
            for key in DEP_KEYS:
                if isinstance(data.get(key), dict):
                    deps |= set(data[key])
            if name is None and not deps and not any(k in data for k in DEP_KEYS) and "workspaces" not in data:
                return None
            return name, deps
        if base == "pubspec.yaml":
            m = re.search(r"^name:\s*['\"]?([\w.\-]+)", text, re.M)
            deps, sect = set(), False
            for line in text.split("\n"):
                if re.match(r"^\S", line):
                    sect = bool(re.match(r"^(?:dependencies|dev_dependencies|dependency_overrides):", line))
                elif sect:
                    d = re.match(r"^ {1,4}([\w.\-]+):", line)
                    if d:
                        deps.add(d.group(1))
            return (m.group(1) if m else None), deps
        if base == "go.mod":
            m = re.search(r"^module\s+(\S+)", text, re.M)
            deps = set(re.findall(r"^\s*(?:require\s+|replace\s+)?([\w.\-/~]+\.[\w.\-/~]+)\s+v?[\w.\-+/]+", text, re.M))
            return (m.group(1) if m else None), deps
        data = toml_load(text)
        if data is None:    # no parser: the name by a pattern, every word as a possible dependency (fail open)
            m = re.search(r"^name\s*=\s*['\"]([^'\"]+)", text, re.M)
            words = set(re.findall(r"[A-Za-z0-9_.\-]+", text))
            return (m.group(1) if m else None), words | {x for w in words for x in w.split(".") if x}
        deps = set()
        if base == "pyproject.toml":
            proj = data.get("project") if isinstance(data.get("project"), dict) else {}
            poetry = ((data.get("tool") or {}).get("poetry")) or {}
            name = proj.get("name") or poetry.get("name")
            lists = list(proj.get("dependencies") or [])
            for group in (proj.get("optional-dependencies") or {}).values():
                lists += list(group)
            for item in lists:
                m = re.match(r"[A-Za-z0-9_.\-]+", str(item))
                if m:
                    deps.add(m.group(0))
            for sect in ("dependencies", "dev-dependencies"):
                deps |= set(poetry.get(sect) or {})
            for group in (poetry.get("group") or {}).values():
                deps |= set((group or {}).get("dependencies") or {})
            return name, deps
        pkg = data.get("package") if isinstance(data.get("package"), dict) else {}     # Cargo.toml
        tables = [data] + [t for t in (data.get("target") or {}).values() if isinstance(t, dict)]
        for t in tables:
            for sect in ("dependencies", "dev-dependencies", "build-dependencies"):
                for k, v in (t.get(sect) or {}).items():
                    deps.add(k)
                    if isinstance(v, dict) and isinstance(v.get("package"), str):
                        deps.add(v["package"])
        return pkg.get("name"), deps
    except Exception:
        return (None, set()) if base != "package.json" else None


def quoted_ref(stem):
    """A quoted path or name of the stem: "./types", '@/a/types', "types.ts", "template", "app.services.money.charge"
    (a dot may stand before the stem inside a quoted string); not words inside a sentence."""
    e = re.escape(stem)
    end = "(?:\\.\\w|/|[\"'`])"
    return re.compile("[\"'`/]" + e + end + "|[\"'`][^\"'`\n]*[./]" + e + end)


def references(repo, test, stem, import_re, quoted):
    """True when the test imports, mocks or quotes the stem (alias imports included: the path ends in the stem)."""
    body = repo.content(test) or ""
    inline = re.compile(r"(?:\\n|\b)(?:import|from)\s+(?:[\w.]*\.)?" + re.escape(stem) + r"(?![\w-])")
    if quoted.search(body) or inline.search(body):
        code = body_without_comments(repo, test)    # (a path or name in a comment is no link)
        if quoted.search(code) or inline.search(code):
            return True     # (the inline form is an import line written inside a string, as a test of a script does)
    return any(import_re.search(l) for l in repo.import_lines(test))


def beside(test, path):
    """A test in the folder of the file, or in a tests folder right under it."""
    d, td = os.path.dirname(path), os.path.dirname(test)
    return td == d or td in [d + "/" + n if d else n for n in ("tests", "test", "__tests__", "spec")]


# fix-round-tests (owner 2026-12-22): the default selection is CLASS level, the same for every repo (related_scope=wide turns
# it off). A task runs the test classes it added or changed (from the diff hunks, with their subclasses), the classes that
# CALL the changed code (a changed function name or a quoted changed shell subcommand, in a test file that also names the
# file), the contract classes of agent_blocks.py / the check-block table, and the guard (rules) classes that name a touched
# rule file (GUARD TESTS itself runs the python guard files whole then, guard_items). A code file with none of these falls back to its own test file, then to the old name scan. An entry is
# "<test file>::<Class>", or the whole file when a change is outside every class. Cross-breaks are caught by the release run.
SHELL_LABEL = re.compile(r"^ {0,4}([A-Za-z][\w|-]*)\)")
PY_DEF = re.compile(r"^(\s*)(?:async\s+)?def\s+(\w+)")
CLASS_HEAD = re.compile(r"^class\s+(\w+)\s*(?:\(([^)]*)\))?\s*:")
LINKED_SKIP_NAMES = ("main", "run", "test", "setUp", "tearDown")


def is_linked(repo):
    return str(repo.conf.get("related_scope", "")).strip() != "wide"


def py_classes(body):
    """[{name, bases, start, end, text}] of the top-level classes of a python file (1-based, end inclusive)."""
    rows = (body or "").split("\n")
    out, open_ = [], None
    for i, line in enumerate(rows, 1):
        m = CLASS_HEAD.match(line)
        if m or (open_ is not None and line and re.match(r"[A-Za-z_@]", line)):
            if open_ is not None:
                open_["end"] = i - 1
                open_["text"] = "\n".join(r for r in rows[open_["start"] - 1:i - 1] if not r.lstrip().startswith("#"))
                open_ = None
        if m:
            open_ = {"name": m.group(1), "start": i, "end": len(rows), "text": "",
                     "bases": [b.strip().split(".")[-1] for b in (m.group(2) or "").split(",") if b.strip()]}
            out.append(open_)
    if open_ is not None:
        open_["text"] = "\n".join(r for r in rows[open_["start"] - 1:] if not r.lstrip().startswith("#"))
    return out


def class_at(classes, no):
    for c in classes:
        if c["start"] <= no <= c["end"]:
            return c
    return None


def with_subclasses(classes, names):
    names = set(names)
    grew = True
    while grew:
        grew = False
        for c in classes:
            if c["name"] not in names and names & set(c["bases"]):
                names.add(c["name"])
                grew = True
    return names


def changed_classes(repo, path, status):
    """(set of class names, whole): the classes of a test file that hold a changed line; whole when a line outside every
    class changed, the file is new, or it is no python file."""
    if ext_of(path) != ".py" or status in ("A", "D"):
        return set(), True
    new = py_classes(repo.content(path))
    old = py_classes(repo.old_content(path))
    removed, added = repo.changes(path, status)
    names, whole = set(), False
    for classes, items in ((new, added), (old, removed)):
        for no, text in items:
            if not text.strip() or text.lstrip().startswith("#"):
                continue
            c = class_at(classes, no)
            if c is None:
                whole = True
            else:
                names.add(c["name"])
    return with_subclasses(new, names & set(c["name"] for c in new)), whole


def changed_names(repo, path, status):
    """The function names (python) or subcommand labels (shell) that hold a changed line of PATH."""
    removed, added = repo.changes(path, status)
    shell = ext_of(path) == ".sh"
    names = set()
    for body, items in ((repo.content(path) if status != "D" else None, added),
                        (repo.old_content(path) if status != "A" else None, removed)):
        rows = (body or "").split("\n")
        for no, text in items:
            for i in range(min(no, len(rows)) - 1, -1, -1):
                m = (SHELL_LABEL if shell else PY_DEF).match(rows[i])
                if not m:
                    if not shell and rows[i] and not rows[i][0].isspace() and not rows[i].startswith(("#", ")", "]", "}")):
                        break   # a module-level line that is no def: it belongs to no function above it
                    continue
                if shell:
                    names.update(x for x in m.group(1).split("|") if len(x) >= 3)
                    break
                names.add(m.group(2))
                if not m.group(1):
                    break
    return sorted(n for n in names if len(n) >= 4 and not n.startswith("__") and n not in LINKED_SKIP_NAMES)


def caller_classes(repo, tests, path, status):
    """{test file: set of classes} that name the changed function (python) or run the changed subcommand (shell), in a
    test file that also names the changed file."""
    name = os.path.basename(path)
    stem = os.path.splitext(name)[0]
    mod = [needle(name), needle(stem), needle(stem.replace("-", "_"))]
    subs = changed_names(repo, path, status)
    out = {}
    if not subs:
        return out
    for t in tests:
        if ext_of(t) != ".py" or not any(m.search(body_without_comments(repo, t)) for m in mod):
            continue
        for c in py_classes(repo.content(t)):
            if ext_of(path) == ".sh":
                hit = any(re.search("[\"'`]%s[\"'`]|%s\\s+%s\\b" % (re.escape(sub), re.escape(name), re.escape(sub)), c["text"])
                          for sub in subs)
            else:
                hit = any(re.search(r"(?<![A-Za-z0-9_])" + re.escape(sub) + r"\s*\(", c["text"]) for sub in subs)
            if hit:
                out.setdefault(t, set()).add(c["name"])
    return out


def classes_naming(repo, files, needles):
    """{test file: set of classes} whose text matches one of the needles."""
    out = {}
    for t in files:
        if ext_of(t) != ".py":
            continue
        body = repo.content(t) or ""
        if not any(n.search(body) for n in needles):
            continue
        for c in py_classes(body):
            if any(n.search(c["text"]) for n in needles):
                out.setdefault(t, set()).add(c["name"])
    return out


def contract_classes(repo, tests, path):
    """agent_blocks.py and the check-block rule are compared by classes that name one of them, in a file naming both."""
    if os.path.basename(path) not in ("agent_blocks.py", "checks.md"):
        return {}
    both = [t for t in tests if needle("agent_blocks").search(repo.content(t) or "") and "checks.md" in (repo.content(t) or "")]
    return classes_naming(repo, both, [needle("agent_blocks"), needle("checks.md")])


def add_classes(whole, cls, more):
    for t, names in more.items():
        if t not in whole:
            cls.setdefault(t, set()).update(names)


COUNT_SCRIPT = r"""
import json, os, sys, unittest
top, rel = sys.argv[1], sys.argv[2]
folder = os.path.dirname(os.path.join(top, rel))
sys.path.insert(0, os.getcwd())     # (the cwd is the folder above the tests, set by the caller) as tests/run2.py and `python -m unittest` have it
mod = os.path.splitext(os.path.basename(rel))[0]
out = {}
try:
    module = __import__(mod)
    for name in sys.argv[3:]:
        try:
            obj = getattr(module, name, None)
            if isinstance(obj, type) and not issubclass(obj, unittest.TestCase):
                out[name] = 0    # a plain class (a mixin): run2 by name says "not a test" = 0 tests ran
                continue
            out[name] = unittest.defaultTestLoader.loadTestsFromName(mod + "." + name).countTestCases()
        except BaseException:
            out[name] = None
except BaseException:
    pass
sys.stdout.write("\n@@COUNTS@@" + json.dumps(out) + "\n")
"""
COUNT_TIMEOUT = 20


def loader_counts(top, path, names):
    """{class name: tests the unittest loader finds in it} for the classes NAMES of the test file PATH, from a short python3
    subprocess that imports the file the way tests/run2.py does. A class it could not count (the import failed, it is no
    unittest class, the run timed out) has no entry: the caller keeps it."""
    try:
        folder = os.path.dirname(os.path.join(top, path))
        env = dict(os.environ)    # as tests/run2.py unittest_env: PYTHONPATH = the tests folder + the inherited one
        env["PYTHONPATH"] = os.pathsep.join([folder] + [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p])
        env.pop("AGENT_FULL_RUN", None)     # a run of named files has no AGENT_FULL_RUN
        done = subprocess.run([sys.executable, "-c", COUNT_SCRIPT, top, path] + list(names), cwd=os.path.dirname(folder), env=env,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              universal_newlines=True, timeout=COUNT_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return {}
    for line in reversed((done.stdout or "").splitlines()):
        if line.startswith("@@COUNTS@@"):
            try:
                return {k: v for k, v in json.loads(line[len("@@COUNTS@@"):]).items() if isinstance(v, int)}
            except ValueError:
                return {}
    return {}


def runnable_classes(top, path, names):
    """The subset of NAMES the loader finds at least one test in, or could not count (fail safe: run2 then says as today)."""
    counts = loader_counts(top, path, sorted(names))
    return {n for n in names if counts.get(n, 1) > 0}


def runnable_by_file(repo, cls):
    """{test file: kept class names}: one loader run per test file, in parallel, the answers cached on the repo."""
    cache = repo.__dict__.setdefault("_runnable", {})
    todo = [(t, frozenset(n)) for t, n in cls.items() if (t, frozenset(n)) not in cache]
    if todo:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=6) as pool:
            for key, kept in zip(todo, pool.map(lambda k: runnable_classes(repo.top, k[0], k[1]), todo)):
                cache[key] = kept
    return {t: cache[(t, frozenset(n))] for t, n in cls.items()}


def runs_unittest(repo):
    """True when the repo's related test command runs on unittest (tests/run2.py or python3 -m unittest), never pytest: the
    count filter is the loader's own, so it is applied only where that loader runs the tests. Unknown command: False."""
    cmd = str(repo.conf.get("related_cmd", ""))
    return "pytest" not in cmd and bool(re.search(r"run2\.py|-m\s+unittest\b", cmd))


def entries(whole, cls, repo=None):
    """The sorted entries: a whole file, or <file>::<Class> for a file that is not whole. With the repo, a class the unittest
    loader finds no test in (a helper base: the runner says "0 tests ran" for it, red) is left out; its test subclasses stay."""
    out = set(whole)
    left = {t: names for t, names in cls.items() if t not in whole}
    kept = runnable_by_file(repo, left) if repo is not None and runs_unittest(repo) else left
    for t, names in left.items():
        out.update("%s::%s" % (t, n) for n in names if n in kept[t])
    return sorted(out)


def guard_items(repo, listed, changed, kinds):
    """The guard (rules) test entries: with a rule file touched, every listed python guard file whole (a guard that walks
    the folder names no file); else the classes that read a changed code file (read("bin", "x")), nothing when no guard
    reads one. Guards in other languages: the package pick (guards_of)."""
    work = [p for p in changed if set(kinds[p][0].split("+")) & {"code", "style", "text", "rule"} and p not in listed]
    cls = {}
    other = [g for g in listed if ext_of(g) != ".py"]
    if other:   # a guard that is no python file keeps the package rules (guards_of); only python guards go class by class
        cls_files = set(guards_of(repo, other, changed, kinds))
    else:
        cls_files = set()
    if any("rule" in kinds[p][0].split("+") for p in work):
        return entries(cls_files | set(g for g in listed if ext_of(g) == ".py"), {}, repo)
    for g in listed:
        if ext_of(g) != ".py":
            continue
        for c in py_classes(repo.content(g)):
            for p in work:
                name = os.path.basename(p)
                if re.search(r"(?:read|join)\([^)\n]*[\"']%s[\"']" % re.escape(name), c["text"]):
                    cls.setdefault(g, set()).add(c["name"])
    return entries(cls_files, cls, repo)


def related_tests(repo, changed, kinds):
    tests = [p for p in repo.files() if is_test_file(p)]
    linked = is_linked(repo)
    found, cls = set(), {}
    for path in changed:
        ks = set(kinds[path][0].split("+"))
        if changed[path] != "D" and is_test_file(path) and ks & {"code", "style", "text"}:
            if not linked:
                found.add(path)
                continue
            names, whole = changed_classes(repo, path, changed[path])
            if whole:
                found.add(path)
            elif names:
                cls.setdefault(path, set()).update(names)
    task_has_tests = bool(found or cls)
    for path in sorted(changed):
        status = changed[path]
        ks = set(kinds[path][0].split("+")) - {"core"}
        if not ks & {"code", "style", "text", "rule"} or is_test_file(path):
            continue
        if linked and ext_of(path) in (".py", ".sh") and "rule" not in ks:
            hit = caller_classes(repo, tests, path, status)
            more = contract_classes(repo, tests, path)
            add_classes(found, cls, hit)
            add_classes(found, cls, more)
            stem = os.path.splitext(os.path.basename(path))[0].replace("-", "_")
            own = [t for t in tests if os.path.basename(t) == "test_%s.py" % stem]
            # a touched test covers this file only when it is its own test file or names the file
            mod = [needle(os.path.basename(path)), needle(os.path.splitext(os.path.basename(path))[0]), needle(stem)]
            covered = any(os.path.basename(t) == "test_%s.py" % stem or any(m.search(body_without_comments(repo, t)) for m in mod)
                          for t in set(found) | set(cls))
            if hit or more or covered:
                continue
            if own:
                found.update(own)
                continue
        if "rule" in ks:
            if linked:
                add_classes(found, cls, classes_naming(repo, tests, [needle(path)]))
                add_classes(found, cls, contract_classes(repo, tests, path))
                continue
            codes = sorted(section_codes(repo, path, status))
            needles = [needle(path)] + [needle(c) for c in codes]
            for t in tests:
                body = repo.content(t) or ""
                if any(n.search(body) for n in needles):
                    found.add(t)
            continue
        if ks == {"style"}:
            stem = os.path.splitext(os.path.basename(path))[0]
            for t in tests:
                if stem and stem in os.path.basename(t):
                    found.add(t)
            continue
        name = os.path.basename(path)
        stem = os.path.splitext(name)[0]
        pkg = repo.package_of(path)
        if ext_of(path) in TEXT_EXT:
            # a doc is read by a test: its path (or a file name that is not generic) inside a quoted string of the code
            names = [path] if stem.lower() in GENERIC_DOCS else [path, name]
            reads = [re.compile("[\"'`][^\"'`\n]*?" + needle(n).pattern) for n in names]
            for t in tests:
                body = body_without_comments(repo, t)
                if any(r.search(body) for r in reads):
                    found.add(t)
            continue
        strings = changed_strings(repo, path, status) if "text" in ks else []
        # a file that stands for its folder (index.ts, __init__.py) is imported by the folder's name
        estem = os.path.basename(os.path.dirname(path)) if stem in FOLDER_STEMS and os.path.dirname(path) else stem
        generic = estem.lower() in GENERIC_STEMS or is_locale_file(path)
        noext = os.path.splitext(path)[0]
        fulls = [needle(path), needle(noext)] + ([needle(os.path.dirname(path))] if estem != stem else [])
        resolved = set([noext, path] + ([os.path.dirname(path)] if estem != stem else []))
        file_name = needle(name)
        file_read = re.compile("[\"'`/]" + re.escape(name) + "[\"'`]")    # a quoted file name: read by a test (fs)
        bare = needle(estem) if len(estem) >= 4 and not generic else None
        folder = [estem] + ([estem + "/" + stem] if estem != stem else [])

        def pats(names):
            return [(x, quoted_ref(x), re.compile("(?<![A-Za-z0-9_-])" + re.escape(x) + "(?![A-Za-z0-9_-])")) for x in names]
        pats_any, pats_near = pats(folder), pats(folder + ([stem] if estem != stem else []))
        link = repo.link_pattern(pkg)
        for t in tests:
            if t in found:
                continue        # already a whole-file entry: another reason changes nothing
            body = repo.content(t) or ""
            if resolved & repo.alias_paths(t):
                found.add(t)
                continue
            if any(f.search(body) for f in fulls) and any(f.search(body_without_comments(repo, t)) for f in fulls):
                found.add(t)    # (a path named only in a comment is no link)
                continue
            if name in body and file_read.search(body_without_comments(repo, t)):
                found.add(t)
                continue
            if repo.reads(t, path):
                found.add(t)
                continue
            tpkg = repo.package_of(t)
            if tpkg != pkg and link is not None and link.search(body) and link.search(body_without_comments(repo, t)):
                found.add(t)
            elif repo.near(tpkg, pkg):
                if (not generic and file_name.search(body)) or any(s in body for s in strings) \
                        or any(references(repo, t, x, wre, q) for x, q, wre in pats_near):
                    found.add(t)
                elif bare is not None and beside(t, path) and bare.search(body):
                    found.add(t)
            elif not generic and any(references(repo, t, x, wre, q) for x, q, wre in pats_any):
                found.add(t)
    found |= quiz_pins(repo, changed, tests)
    return entries(found, cls, repo) if linked else sorted(found)


def guards_of(repo, listed, changed, kinds):
    """The guard tests to run: a guard of a package only when a changed file is in that package, in one that holds it or
    that it holds, or in one it depends on (through others too); a guard outside any package (the repo root) always.
    A root file that is code or style puts every guard back."""
    work = [p for p in changed if set(kinds[p][0].split("+")) & {"code", "style", "text", "rule"}]
    pkgs = set(repo.package_of(p) for p in work)
    if "" in set(repo.package_of(p) for p in work if set(kinds[p][0].split("+")) & {"code", "style"}):
        return listed
    out = []
    for g in listed:
        gp = repo.package_of(g)
        if gp == "" or any(repo.reads(g, p) for p in work) or any(repo.near(gp, c) or repo.depends_deep(gp, c) or repo.imports_pkg(gp, c) for c in pkgs if c):
            out.append(g)
    return out


def groups_for(repo, changed, kinds):
    """[(module, cmd)] of the group.<module> keys whose folder holds a file that names a changed code file."""
    out = []
    code_files = [p for p in sorted(changed) if "code" in kinds[p][0].split("+")]
    if not code_files:
        return out
    for module, cmd in repo.conf.get("groups", []):
        prefix = module.rstrip("/") + "/"
        members = [p for p in repo.files() if p.startswith(prefix) and ext_of(p) in CODE_EXT + MARKUP_EXT]
        hit = False
        for path in code_files:
            needles = name_needles(path)
            for m in members:
                if m == path:
                    continue
                body = repo.content(m) or ""
                if any(n.search(body) for n in needles):
                    hit = True
                    break
            if hit:
                break
        if hit:
            out.append((module, cmd))
    return out


# ------------------------------------------------------------------ DB CHECK sign

DB_DANGER = re.compile(
    r"\b(?:UPDATE|DELETE|DROP|TRUNCATE|RENAME|MODIFY)\b|\bALTER\s+COLUMN\b|\b(?:remove|drop|rename|delete)_\w+"
    r"|(?-i:\b(?:remove|drop|rename|delete|bulk|change|alter|update)[A-Z]\w*|\b(?:Remove|Drop|Rename|Delete|Alter)[A-Z]\w*)"
    r"|\bchange_column|\bRunSQL|\bRunPython|\bop\.(?:drop|alter)_|\bupdate_all|\bremove\b", re.I)
DB_ADD = re.compile(
    r"\bCREATE\s+(?:UNIQUE\s+)?(?:TABLE|INDEX)\b|\bADD\s+COLUMN\b|\b(?:add_column|add_index|create_table|"
    r"op\.add_column|op\.create_table|addColumn|createTable|AddField|CreateModel|AddIndex|AddColumn|CreateTable)\b")
DB_CREATE = re.compile(r"\bCREATE\s+TABLE\b|\b(?:create_table|createTable|CreateTable|CreateModel)\b", re.I)
DB_BOILER = re.compile(
    r"^(?:--.*|#.*|//.*|/\*.*|\*.*|\*/|<\?php|['\"]use strict['\"];?|[\]\[(){},;]+|\}\)?;?|end|"
    r"(?:export\s+|abstract\s+|public\s+|partial\s+)*class\b.*|(?:public\s+|protected\s+|override\s+)*"
    r"(?:async\s+)?(?:def|function|void)\s+\w*\(?.*|(?:import|from|require|use|using|package|namespace)\b.*|"
    r"(?:const\s+|let\s+|var\s+)?\w*(?:dependencies|operations|initial)\s*=\s*[\[(]?.*|"
    r"(?:module\.)?exports\.\w+\s*=.*|module\.exports\s*=.*|(?:async\s+)?(?:up|down)\s*\(.*|"
    r"(?:public\s+)?(?:override\s+)?void\s+Up\(.*|(?:public\s+|protected\s+|async\s+)*(?:up|down)\s*\(.*|"
    r"migrationBuilder\.\w*(?:Create|Add)\w*\(.*|\(?['\"][\w.-]+['\"],?\s*['\"]?[\w.-]*['\"]?\)?,?)$", re.I)


DB_DOWN = re.compile(r"\b(?:down|Down)\s*\(|\bdef\s+(?:downgrade|down)\b|\bexports\.down\b")
DB_ALTER_ADD = re.compile(r"\bALTER\s+TABLE\b.*\bADD\b(?!\s+(?:CONSTRAINT|PRIMARY|FOREIGN|UNIQUE|CHECK)\b)", re.I)
DB_KNEX_ADD = re.compile(r"\b(?:alterTable|createTable)\s*\(|^table\.\w+\(")
DB_PRISMA_LINE = re.compile(r"^(?:(?:model|enum|type|view)\s+\w+\s*\{|\w+\s+[\w.]+(?:\[\]|\?)?(?:\s+@.*)?|@@?\w+.*|\w+|\w+\s*=.*)$")


def db_code_lines(added):
    """The added lines (raw) without comment lines, block comments and down/downgrade bodies."""
    out = []
    in_block = False
    skip = None   # ("indent", n) or ("brace", depth, opened)
    for _, raw in added:
        line = raw.rstrip()
        if in_block:
            if "*/" not in line:
                continue
            line = line.split("*/", 1)[1]
            in_block = False
        stripped = line.strip()
        if stripped.startswith("/*"):
            if "*/" not in stripped:
                in_block = True
                continue
            stripped = stripped.split("*/", 1)[1].strip()
            line = stripped
        if not stripped or stripped.startswith(("--", "#", "//")):
            continue
        if skip is not None:
            if skip[0] == "indent":
                if len(line) - len(line.lstrip()) > skip[1]:
                    continue
                skip = None
            else:
                depth, opened = skip[1] + line.count("{") - line.count("}"), skip[2] or "{" in line
                skip = ("brace", depth, opened) if not (opened and depth <= 0) else None
                continue
        if DB_DOWN.search(stripped):
            if re.match(r"def\s", stripped):
                skip = ("indent", len(line) - len(line.lstrip()))
            else:
                depth = stripped.count("{") - stripped.count("}")
                opened = "{" in stripped
                if not (opened and depth <= 0):
                    skip = ("brace", depth, opened)
            continue
        out.append(stripped)
    return out


def db_sign(repo, path, status):
    """Why this migration or schema file needs the owner's sign, or None (adds only). Unsure = sign."""
    removed, added = repo.changes(path, status)
    if any(t.strip() for _, t in removed):
        return "removed line in %s" % path
    prisma = path.lower().endswith(".prisma")
    in_create = False
    pdepth = 0
    for line in db_code_lines(added):
        m = DB_DANGER.search(re.sub(r"\balterTable\b", "alter_table_ok", line)) or re.search(r"\.alter\(", line)
        if m:
            w = m.group(0)
            return "%s in %s" % (w.upper() if w.isalpha() else w, path)
        if pdepth > 0:
            pdepth += line.count("(") - line.count(")")
            continue
        if in_create:
            if re.match(r"^(?:\)|end\b|\}|\]).*", line) and not line.startswith("),"):
                in_create = False
            continue
        if DB_ADD.search(line) or DB_ALTER_ADD.search(line) or DB_KNEX_ADD.search(line):
            depth = line.count("(") - line.count(")")
            if depth > 0 and not re.search(r"\bdo\s*\|\w+\|\s*$", line):
                pdepth = depth
            elif DB_CREATE.search(line) and not re.search(r"\)\s*;?\s*$", line) or re.search(r"\bdo\s*\|\w+\|\s*$", line):
                in_create = True
            continue
        if DB_BOILER.match(line):
            continue
        if prisma and DB_PRISMA_LINE.match(line):
            continue
        return "unrecognised line in %s (not an add: the owner decides)" % path
    return None


def delta_sign_hits(cwd, since, head="HEAD"):
    """(files changed since..head, [(sign block, [paths])]). A delta file is a hit when it is of a sign kind by NAME or
    PLACE, whatever the delta's own content (owner 2026-12-10: a later touch of a signed file means a new sign): a migration
    or schema file, a data_scripts match, a dependency or lock file, package.json, CI or test_config, and a file in a task
    folder whose whole content at `since` or at `head` writes data. Deleting one is a hit. Raises Stop on a git error."""
    proc = git(cwd, "rev-parse", "--show-toplevel", check=False)
    if proc.returncode != 0:
        raise Stop("not in a git repo: %s" % cwd)
    top = text_of(proc.stdout).strip()
    for ref in (since, head):
        if git(top, "rev-parse", "--verify", "--quiet", ref + "^{commit}", check=False).returncode != 0:
            raise Stop("git does not know the ref: %s" % ref)
    conf, _ = agent_conf.repo_conf(main_root(top))
    proc = git(top, "diff", "--no-renames", "--name-only", "-z", since, head, check=False)
    if proc.returncode != 0:
        raise Stop("git diff failed")
    files = sorted(set(text_of(x) for x in proc.stdout.split(b"\0") if x))
    repo = Repo(top, since, conf)
    tests, datas, regs = repo.globs("test_config"), repo.globs("data_scripts"), repo.globs("registry_files")
    not_db = repo.globs("not_db_paths")

    def writes_data(path):
        for ref in (since, head):
            out = git(top, "show", "%s:%s" % (ref, path), check=False)
            if out.returncode == 0 and b"\0" not in out.stdout[:4096]:
                body = text_of(out.stdout)
                if DATA_WRITE.search(body) or ORM_WRITE.search(body):
                    return True
        return False
    hit = {"DB CHECK": [], "DATA CHECK": [], "MODULE TESTS": []}
    for path in files:
        name, ext = os.path.basename(path), ext_of(path)
        built = builtin_kind(path, not_db)
        if name == "package.json" or (built and built[0] in ("deps", "migration", "schema")):
            hit["MODULE TESTS" if name == "package.json" or built[0] == "deps" else "DB CHECK"].append(path)
        elif (first_glob(tests, path) is not None and first_glob(regs, path) is None) or is_ci(path):
            hit["MODULE TESTS"].append(path)
        elif first_glob(datas, path) is not None:
            hit["DATA CHECK"].append(path)
        elif ext not in TEXT_EXT and ext not in ASSET_EXT and in_task_folder(path) and writes_data(path):
            hit["DATA CHECK"].append(path)
    return len(files), [(k, hit[k]) for k in ("DB CHECK", "DATA CHECK", "MODULE TESTS") if hit[k]]


# ------------------------------------------------------------------ main

USAGE = 'usage: agent-level.sh check --base <ref> [--scope "<globs>"] [--json] [--declared <x>]'
BRIEF_LINE = "BRIEF PICKS: %s (dispatch picks them from the brief)" % ", ".join(agent_blocks.BRIEF_NAMES)
PR_REVIEW_LINE = "an agent that did not build it reads the diff against the approved requirement"
WEIGHT_RE = re.compile(r"^\s*(\d+)\s*s\s+(\d+)\s*MB\s*$")
NET_TESTS = "the release run or the nightly"
NO_BUILD = "syntax or type check of the touched app (no build_cmd in agent_repo.conf)"


def parse(argv):
    if not argv or argv[0] != "check":
        raise Stop(USAGE)
    base, scope, as_json, declared, i = None, [], False, False, 1
    while i < len(argv):
        opt = argv[i]
        if opt == "--json":
            as_json = True
            i += 1
            continue
        if opt not in ("--base", "--declared", "--scope"):
            raise Stop("unknown argument: %s" % opt)
        if i + 1 >= len(argv):
            raise Stop("%s needs a value" % opt)
        value = argv[i + 1]
        if opt == "--base":
            if not value:
                raise Stop("--base needs a ref")
            base = value
        elif opt == "--scope":
            scope = split_globs(value)
            if any(not g for g in scope):
                raise Stop("--scope: empty item in the globs")
        else:
            declared = True
        i += 2
    if base is None:
        raise Stop("--base <ref> is required")
    return base, scope, as_json, declared


def main_root(top):
    """The main repo root: the parent of the common git dir (a worktree gives its main repo)."""
    proc = git(top, "rev-parse", "--path-format=absolute", "--git-common-dir", check=False)
    common = text_of(proc.stdout).strip()
    if proc.returncode == 0 and common.endswith("/.git"):
        return common[:-len("/.git")]
    return top


def measured_weights(top):
    """{key: "<s> s <mb> MB"} from agent_test_weights.json in the git common dir. Never raises."""
    proc = git(top, "rev-parse", "--path-format=absolute", "--git-common-dir", check=False)
    common = text_of(proc.stdout).strip()
    if proc.returncode != 0 or not common:
        return {}
    try:
        with open(os.path.join(common, "agent_test_weights.json"), "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def weight_of(key, measured, conf):
    """(seconds, mb) of a test key: the measured json first, then the repo file's weight.<key> seed.
    None when unmeasured."""
    for raw in (measured.get(key), (conf.get("weights") or {}).get(key)):
        m = WEIGHT_RE.match(raw) if isinstance(raw, str) else None
        if m:
            return int(m.group(1)), int(m.group(2))
    return None


def is_heavy(weight):
    return weight is not None and (weight[0] >= agent_conf.CONSTANTS["light_test_s"]
                                   or weight[1] >= agent_conf.CONSTANTS["light_test_mb"])


def seconds(conf, key):
    try:
        return int(conf.get(key, "").strip())
    except ValueError:
        return None


def run(argv):
    if len(argv) < 1:
        raise Stop("usage: agent_level.py <cwd> check --base <ref> [--scope \"<globs>\"] [--json] [--declared <x>]")
    cwd = argv[0]
    base, scope, as_json, declared = parse(argv[1:])

    proc = subprocess.run(["git", "-C", cwd, "rev-parse", "--show-toplevel"],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        raise Stop("not in a git repo: %s" % cwd)
    top = text_of(proc.stdout).strip()
    conf, warns = agent_conf.repo_conf(main_root(top))
    for line in warns:
        sys.stderr.write(line + "\n")
    ok = git(top, "rev-parse", "--verify", "--quiet", base + "^{commit}", check=False)
    if ok.returncode != 0:
        raise Stop("git does not know the ref: %s" % base)
    mb = text_of(git(top, "merge-base", base, "HEAD").stdout).strip()

    changed = {}
    raw = git(top, "diff", "--no-renames", "--name-status", "-z", mb).stdout.split(b"\0")
    i = 0
    while i + 1 < len(raw):
        status, path = text_of(raw[i])[:1], text_of(raw[i + 1])
        changed[path] = "A" if status == "A" else ("D" if status == "D" else "M")
        i += 2
    for item in git(top, "ls-files", "--others", "--exclude-standard", "-z").stdout.split(b"\0"):
        path = text_of(item)
        if path and not path.endswith("/") and path not in changed and not is_build_output(path):
            changed[path] = "A"

    repo = Repo(top, mb, conf)
    kinds = {}
    for path in sorted(changed):
        kinds[path] = repo.kinds(path, changed[path])
    has = {}
    for path, (ks, _) in kinds.items():
        for k in ks.split("+"):
            has.setdefault(k, []).append(path)

    def of(*names):
        return sorted(set(p for n in names for p in has.get(n, [])))

    budget = agent_conf.CONSTANTS["check_budget_s"]
    guard_listed = [g.strip() for g in conf.get("guard_tests", "").split(",") if g.strip()]
    related_cmd = conf.get("related_cmd", "")
    triggered = {}      # block -> detail text (after "<BLOCK>: ")
    extra = {}          # block -> lines after its detail
    notes, heavy = [], []
    if declared:
        notes.append("note: --declared is ignored: levels are gone, blocks only")
    if not changed:
        notes.append("no changes")

    measured = measured_weights(top)
    net = []            # (block, weight, what) light-only: a heavy one goes to the release run or the nightly

    triggered["PR REVIEW"] = PR_REVIEW_LINE
    findings = diff_scan(repo, changed, kinds, scope)
    findings += agent_privacy_scan.diff_findings(
        top, main_root(top), conf,
        dict((p, repo.changes(p, st)[1]) for p, st in sorted(changed.items()) if st != "D"))
    triggered["DIFF SCAN"] = "%d findings" % len(findings)

    built = of("code", "style")
    if built:
        n = seconds(conf, "build_seconds")
        if n is not None and n > budget:
            heavy.append(("BUILD", n, "nightly or pre-release, queued like a heavy test"))
        else:
            triggered["BUILD"] = "%s | run: %s" % (", ".join(built), conf.get("build_cmd") or NO_BUILD)

    related, groups = [], []
    if of("code", "style", "text", "rule"):
        related = related_tests(repo, changed, kinds)
        out = agent_conf.groups_left_out(conf, changed)   # city-tests-when-needed: a group whose paths the diff does not touch
        related = [t for t in related if not agent_conf.paths_hit(out, t.split("::")[0])]
        w = None if is_linked(repo) else weight_of("related", measured, conf)   # a linked set is small by design; the old key measured a wide set
        if is_heavy(w):
            net.append(("RELATED TESTS", w, ""))
        elif related:
            run_cmd = fill(related_cmd, related) if related_cmd else "-"
            triggered["RELATED TESTS"] = "%s | run: %s" % (", ".join(related), run_cmd)
        else:
            triggered["RELATED TESTS"] = "none found | run: -"
        groups = groups_for(repo, changed, kinds)
        notes.extend(repo.warns)

    if of("code") and not conf.get("groups") and not of("deps", "ci"):
        notes.append("MODULE TESTS: no group lines in agent_repo.conf, cannot plan")   # audit-small-gaps b
    if str(conf.get("real_data", "")).strip() == "none":
        found = real_data_now(top)
        if found:
            notes.append("REAL DATA: a read-only source is now found (%s); set real_data=%s in agent_repo.conf" % (found, found))
    guard = []
    lost = [g for g in guard_listed if not os.path.isfile(os.path.join(top, g))]
    if lost and of("code", "style", "text", "rule"):
        notes.append("WARNING: guard_tests in agent_repo.conf lists files that do not exist: %s" % ", ".join(lost))
        guard_listed = [g for g in guard_listed if g not in lost] or guard_listed   # none left: planned as before, its run is red
    if of("code", "style", "text", "rule"):
        if not guard_listed:
            notes.append("GUARD TESTS: none listed in agent_repo.conf (init writes them)")
        else:
            n = seconds(conf, "guard_seconds")
            if n is not None and n > budget:
                heavy.append(("GUARD TESTS", n, "nightly or pre-release"))
            else:
                guard = guard_items(repo, guard_listed, changed, kinds) if is_linked(repo) else guards_of(repo, guard_listed, changed, kinds)
                if of("rule") and not is_linked(repo):     # related_scope=wide: the python guards too, whatever their package
                    guard = sorted(set(guard) | set(g for g in guard_listed if ext_of(g) == ".py"))
                if not guard and of("rule"):
                    guard = guard_listed       # only guards of other languages, none in a touched package
                run_cmd = fill(related_cmd, guard) if related_cmd else "-"
                if is_linked(repo):
                    related = [r for r in related if r not in guard]
                    if related:
                        triggered["RELATED TESTS"] = "%s | run: %s" % (", ".join(related), fill(related_cmd, related) if related_cmd else "-")
                    elif "RELATED TESTS" in triggered and "none found" not in triggered["RELATED TESTS"]:
                        triggered["RELATED TESTS"] = "none found | run: -"
                if guard:
                    triggered["GUARD TESTS"] = "%s | run: %s" % (", ".join(guard), run_cmd)
                else:       # nothing to run = not planned: the gate reads the same BLOCKS
                    notes.append("GUARD TESTS: none found (no rule file touched and no guard test reads a changed file) | run: -")

    signs = []
    db = of("migration", "schema")
    if db:
        whys = [(p, db_sign(repo, p, changed[p])) for p in db]
        yes = [(p, w) for p, w in whys if w]
        if yes:
            triggered["DB CHECK"] = "%s | owner signs: yes (%s)" % (", ".join(db), "; ".join(w for _, w in yes))
            signs.append(("DB CHECK", [p for p, _ in yes]))
        else:
            triggered["DB CHECK"] = "%s | owner signs: no (adds only)" % ", ".join(db)
        if conf.get("db_copy"):
            extra.setdefault("DB CHECK", []).append("DB CHECK: copy %s%s" % (
                conf["db_copy"], ", runbook " + conf["db_runbook"] if conf.get("db_runbook") else ""))
        else:
            extra.setdefault("DB CHECK", []).append("DB CHECK: no db_copy fact; ask the main manager, never invent a copy")
    if of("data-script"):
        triggered["DATA CHECK"] = ", ".join(of("data-script"))
        signs.append(("DATA CHECK", of("data-script")))
    if of("deps", "ci"):
        files = of("deps", "ci")
        every = [cmd for _, cmd in conf.get("groups", [])] or [conf.get("full_cmd") or "-"]
        w = weight_of("full", measured, conf)
        if is_heavy(w):
            net.append(("MODULE TESTS", w, ""))
        else:
            triggered["MODULE TESTS"] = "every module (%s) | run: %s" % (", ".join(files), " ; ".join(every))
        signs.append(("MODULE TESTS", files))
    elif groups:
        light = []
        for m, c in groups:
            w = weight_of("group." + m, measured, conf)
            if is_heavy(w):
                net.append(("MODULE TESTS", w, m))
            else:
                light.append((m, c))
        if light:
            triggered["MODULE TESTS"] = "%s | run: %s" % (", ".join(m for m, _ in light),
                                                         " ; ".join(c for _, c in light))
    if of("core"):
        triggered["CORE REVIEW"] = ", ".join(of("core"))
    api_globs, ui_globs = split_globs(conf.get("api_paths", "")), split_globs(conf.get("ui_paths", ""))
    api = sorted(p for p in changed if first_glob(api_globs, p) is not None)
    ui = sorted(p for p in changed if first_glob(ui_globs, p) is not None)
    contract_globs = split_globs(conf.get("contract_paths", ""))
    contract = sorted(p for p in changed if first_glob(contract_globs, p) is not None)
    texts = [(p, [] if p in contract else text_only(repo, p, changed[p], kinds[p][0]))
             for p in api if not JS_TEST.search(p)]
    if texts and all(t for _, t in texts):      # text-only-no-reviewer: as if the diff did not touch the API
        dropped = "SECURITY and CONTRACT CHECK" if ui and not contract else "SECURITY"
        notes.append("TEXT ONLY: %s: %s not planned for user text; PR REVIEW reads it:"
                     % (", ".join(p for p, _ in texts), dropped))
        notes += ["  - %s\n  + %s" % pair for _, t in texts for pair in t]
        api = []
    if api:
        triggered["SECURITY"] = ", ".join(api)
        if ui:
            triggered["CONTRACT CHECK"] = ", ".join(sorted(set(api + ui)))
    rdocs = review_docs_for(conf, changed)
    if ui:
        uidoc = conf.get("ui_standard", "").strip()
        if uidoc and not os.path.isfile(os.path.join(top, uidoc)):
            notes.append("WARNING: ui_standard file %s does not exist (repo fact ui_standard); the UI diff is read against no standard" % uidoc)
        elif not uidoc and not os.path.isfile(os.path.join(top, "UI_STANDARD.md")):
            found = sorted(f for f in glob.glob(os.path.join(top, "docs", "*UI_STANDARD*.md")) if os.path.isfile(f))
            if found:
                rel = "docs/" + os.path.basename(found[0])
                notes.append("ui_standard not set; %s found: set ui_standard=%s" % (rel, rel))
    if contract:   # the surface shared with a parent or child repo (child-contract-check)
        triggered["CONTRACT CHECK"] = ", ".join(sorted(set(contract + (api + ui if api and ui else []))))
        extra["CONTRACT CHECK"] = counterpart_lines(main_root(top))
    if signs:
        order = agent_blocks.NAMES
        signs.sort(key=lambda s: order.index(s[0]))
        triggered["OWNER SIGN"] = "; ".join("%s (%s)" % (b, ", ".join(f)) for b, f in signs)

    blocks = [n for n in agent_blocks.TOOL_NAMES if n in triggered]
    heavy_names = [h[0] for h in heavy] + [n[0] for n in net]
    rest = [n for n in agent_blocks.TOOL_NAMES if n not in triggered and n not in heavy_names]

    if as_json:
        data = {"blocks": blocks, "sign": ["%s (%s)" % (b, ", ".join(f)) for b, f in signs],
                "files": dict((p, {"kinds": kinds[p][0].split("+"), "reason": kinds[p][1]}) for p in sorted(kinds)),
                "review_docs": rdocs, "findings": findings, "related": related, "guard": guard, "net": heavy_names}
        sys.stdout.write(json.dumps(data, indent=2) + "\n")
        return 0

    out = ["BLOCKS: %s" % ", ".join(blocks + (["OWNER SIGN"] if signs else []))]
    for path in sorted(kinds):
        out.append("FILE %s: %s (%s)" % (path, kinds[path][0], kinds[path][1]))
    for name in agent_blocks.TOOL_NAMES:
        if name in triggered:
            out.append("%s: %s" % (name, triggered[name]))
            if name == "DIFF SCAN":
                out += ["  " + f for f in findings]
            out += extra.get(name, [])
    if "OWNER SIGN" in triggered:
        out.append("OWNER SIGN: %s" % triggered["OWNER SIGN"])
    out += notes
    if rdocs:
        out.append("REVIEW DOCS: %s" % ", ".join(rdocs))
    if rest:
        out.append("NOT TRIGGERED: %s" % ", ".join(rest))
    for name, n, how in heavy:
        out.append("NET: %s (heavy, %d s over the %d s budget): %s" % (name, n, budget, how))
    for name, (sec, mb), what in net:
        out.append("NET: %s (heavy, %d s, %d MB): %s%s" % (name, sec, mb, NET_TESTS, ": " + what if what else ""))
    out.append(BRIEF_LINE)
    sys.stdout.write("\n".join(out) + "\n")
    return 0


def main():
    try:
        return run(sys.argv[1:])
    except Stop as err:
        sys.stderr.write("agent-level: %s\n" % str(err).replace("\n", " "))
        return 2


CONF_RUN_KEYS = ("full_cmd", "related_cmd", "rerun_cmd", "full_setup_cmd", "build_cmd")


def conf_run_key_notes(top, rng):
    """One line per run key (CONF_RUN_KEYS, group.*) that the diff RNG changes in agent_repo.conf: nothing runs for a
    docs-only change, but the change is shown. Never raises."""
    try:
        res = subprocess.run(["git", "-C", top, "diff", "--no-renames", "-U0", rng, "--", "agent_repo.conf"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             universal_newlines=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return []
    if res.returncode != 0:
        return []
    old, new, order = {}, {}, []
    for line in res.stdout.splitlines():
        if line[:1] not in "+-" or line.startswith(("+++", "---")):
            continue
        body = line[1:].strip()
        if not body or body.startswith("#") or "=" not in body:
            continue
        key, value = (x.strip() for x in body.split("=", 1))
        if not (key in CONF_RUN_KEYS or key.startswith("group.")):
            continue
        if key not in order:
            order.append(key)
        (old if line[0] == "-" else new)[key] = value
    return ["NOTE: run key %s changed: %s -> %s" % (k, old.get(k, "(none)"), new.get(k, "(none)")) for k in order]


def conf_diff_safe(top, rng):
    """True when the diff RNG (a git range) changes agent_repo.conf only on keys that are not CONF_UNSAFE_KEYS (or comments)."""
    try:
        res = subprocess.run(["git", "-C", top, "diff", "--no-renames", "-U0", rng, "--", "agent_repo.conf"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             universal_newlines=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return False
    if res.returncode != 0:
        return False
    for line in res.stdout.splitlines():
        if line[:1] not in "+-" or line.startswith(("+++", "---")):
            continue
        body = line[1:].strip()
        if not body or body.startswith("#"):
            continue
        if "=" not in body or not conf_key_safe(body.split("=", 1)[0].strip()):
            return False            # an unsafe key, or a line that is no key = value (unknown: not docs-only)
    return True


def diff_docs_only(top, rng):
    """True when the git range RNG (A..B or A...B) changes only docs-only paths (renames count both paths) and, when
    agent_repo.conf is among them, only its safe keys."""
    try:
        res = subprocess.run(["git", "-C", top, "diff", "--no-renames", "--name-only", "-z", rng],
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             universal_newlines=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return False
    names = [n for n in res.stdout.split("\0") if n]
    if res.returncode != 0 or not docs_only(names):
        return False
    return "agent_repo.conf" not in names or conf_diff_safe(top, rng)


if __name__ == "__main__":
    sys.exit(main())

