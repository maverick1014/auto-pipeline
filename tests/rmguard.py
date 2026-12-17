"""Scanner for the rm-var-guard lint: an rm / rmdir on a variable path must use ${VAR:?}."""
import glob
import os
import re

MARK = re.compile(r"#\s*rm-guard:\s*ok\s+\S")  # a reason is required
# rm / rmdir as a command word: line start, after ; & | ( { ! ` ' ", after a keyword or wrapper
# (then do else if while until elif command sudo time xargs env nice exec nohup ionice, with its
# flags; a flag may take a value: sudo -u root, nice -n 10, env -u X, and x=1 words), after an
# x=1 env prefix; also /bin/rm and \rm
_WRAP = r"(?:then|do|else|if|while|until|elif|command|sudo|time|xargs|env|nice|exec|nohup|ionice)"
_OPT = r"(?:(?:-\S+|\w+=\S*)\s+(?:(?!rmdir?\b)[\w./:,+@]+\s+)?)*"  # flags, each maybe with a value
CMD = re.compile(
    r"""(?:^|[;&|(){!`'"]|\b""" + _WRAP + r"""\s+""" + _OPT + r"""|\b\w+=\S*\s+)\s*(?:\\|/\S*/)?(rm|rmdir)\s+([^;&|)`\n]*)""")
GOOD = re.compile(r"\$\{[A-Za-z_][A-Za-z_0-9]*:\?[^}]*\}")


def _bad_arg(args):
    args = GOOD.sub("", args).replace("$$", "")
    return "$" in args


def scan_text(text):
    """Return [(lineno, line)] of unguarded rm on a variable path."""
    out = []
    raw = text.splitlines()
    joined, i = [], 0
    while i < len(raw):  # a line ending in a backslash continues on the next one
        start, line = i + 1, raw[i]
        while line.endswith("\\") and i + 1 < len(raw):
            i += 1
            line = line[:-1] + " " + raw[i].strip()
        joined.append((start, line))
        i += 1
    for n, line in joined:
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
