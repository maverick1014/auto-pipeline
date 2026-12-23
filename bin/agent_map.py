#!/usr/bin/env python3
"""agent_map.py - the work behind `agent-file.sh map`: one row per bin/ script and per skill, with its one-line job.

The job is the first line of the script's own header (top comment of a shell script, docstring of a python one),
without the leading "<name> -" part, and the `description:` of a skill's SKILL.md. A script with no header prints
"(no header)". Rows: `bin/<file>  <job>`, `skills/<name>  <job>`. Python 3.9, standard library only. Read only.
"""
import ast
import os
import re
import sys

NONE = "(no header)"
MAXLEN = 150


def _first_sentence(text):
    """The text up to its first sentence end that is outside brackets (at least 20 characters in)."""
    depth = 0
    for i, c in enumerate(text):
        if c in "([":
            depth += 1
        elif c in ")]":
            depth = max(0, depth - 1)
        elif c in ".?!" and depth == 0 and i >= 20 and (i + 1 == len(text) or text[i + 1] == " "):
            return text[:i + 1]
    return text


def _clean(text, name):
    text = re.sub(r"\s+", " ", text).strip()
    stem = os.path.splitext(name)[0].replace("_", "-")
    m = re.match(r"^(?:\./)?([\w./-]+?)(?:\.(?:sh|py))?(?: <[^>]*>| \[[^\]]*\])*\s*(?:—|--|-|:)\s+", text)
    if m and (m.group(1).replace("_", "-") == stem or m.group(1).startswith(("agent", "store"))):
        text = text[m.end():]
    text = _first_sentence(text)
    return text[:1].upper() + text[1:] if text else text


def _shell(lines):
    """The first comment paragraph under the shebang, joined; a code line before any comment: no header."""
    out = []
    for l in lines[1:] if lines and lines[0].startswith("#!") else lines:
        s = l.strip()
        if not s.startswith("#"):
            if s or out:
                break
            continue
        s = s.lstrip("#").strip()
        if not s or re.fullmatch(r"[=\-#*_ ]+", s):
            if out:
                break
            continue
        out.append(s)
        if len(" ".join(out)) > 400:
            break
    return " ".join(out)


def _python(text):
    try:
        doc = ast.get_docstring(ast.parse(text))
    except (SyntaxError, ValueError):
        doc = None
    if not doc:
        return ""
    para = doc.strip().split("\n\n")[0]
    return para


def job_of(path):
    name = os.path.basename(path)
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read() if name.endswith(".py") else fh.read(6000)
    except OSError:
        return NONE
    raw = _python(text) if name.endswith(".py") else _shell(text.splitlines())
    job = _clean(raw, name) if raw else ""
    if len(job) < 8:
        return NONE
    return job if len(job) <= MAXLEN else job[:MAXLEN - 1].rstrip() + "…"


def skill_job(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = fh.read(4000).splitlines()
    except OSError:
        return NONE
    if not lines or lines[0].strip() != "---":
        return NONE
    for l in lines[1:]:
        if l.strip() == "---":
            break
        if l.startswith("description:"):
            d = l.split(":", 1)[1].strip().strip("\"'")
            d = _first_sentence(re.sub(r"\s+", " ", d))
            if d:
                return d if len(d) <= MAXLEN else d[:MAXLEN - 1].rstrip() + "…"
    return NONE


def is_entry(f):
    return f.endswith((".sh", ".py")) or f == "agent-city-shim"


def rows(plugin):
    out = []
    b = os.path.join(plugin, "bin")
    for f in sorted(os.listdir(b)):
        if is_entry(f) and os.path.isfile(os.path.join(b, f)):
            out.append(("bin/" + f, job_of(os.path.join(b, f))))
    s = os.path.join(plugin, "skills")
    if os.path.isdir(s):
        for d in sorted(os.listdir(s)):
            p = os.path.join(s, d, "SKILL.md")
            if os.path.isfile(p):
                out.append(("skills/" + d, skill_job(p)))
    return out


def main(argv):
    plugin = argv[1] if len(argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    rs = rows(plugin)
    w = max(len(n) for n, _ in rs)
    for n, j in rs:
        print("%-*s  %s" % (w, n, j))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
