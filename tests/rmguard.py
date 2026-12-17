"""Scanner for the rm-var-guard lint: an rm / rmdir on a variable path must use ${VAR:?}."""
import glob
import os
import re

MARK = re.compile(r"#\s*rm-guard:\s*ok\b")
# rm / rmdir as a command word: line start, after ; & | ( { ` ' " or then/do/else
CMD = re.compile(r"""(?:^|[;&|(){`'"]|\b(?:then|do|else)\b)\s*(rm|rmdir)\s+([^;&|)`\n]*)""")
GOOD = re.compile(r"\$\{[A-Za-z_][A-Za-z_0-9]*:\?[^}]*\}")


def _bad_arg(args):
    args = GOOD.sub("", args).replace("$$", "")
    return "$" in args


def scan_text(text):
    """Return [(lineno, line)] of unguarded rm on a variable path."""
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        if MARK.search(line):
            continue
        for m in CMD.finditer(line):
            if _bad_arg(m.group(2)):
                out.append((n, line.strip()))
                break
    return out


def scan_repo(root):
    files = sorted(glob.glob(os.path.join(root, "bin", "*.sh")))
    for sub in ("skills", "rules"):
        for dp, _, fn in os.walk(os.path.join(root, sub)):
            files += sorted(os.path.join(dp, f) for f in fn if f.endswith(".md"))
    bad = []
    for f in files:
        with open(f, errors="replace") as fh:
            for n, line in scan_text(fh.read()):
                bad.append("%s:%d: %s" % (os.path.relpath(f, root), n, line))
    return bad
