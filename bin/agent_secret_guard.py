#!/usr/bin/env python3
"""agent_secret_guard.py: secrets are never printed (PRINCIPLES.md R2; rules/files.md).

Two parts, one file:
  secret_block(command)   the PreToolUse Bash check agent_guard.py calls: a one-line refusal text when the command's
                          stdout (or stderr) would carry the content of .env, .env.* (not .env.example, .env.sample,
                          .env.template) or .secrets/*, else None.
  env-copy <src> <dst> [--set KEY=VALUE]... [--unset KEY]...
                          the helper behind bin/agent-secret.sh: copies an env file with changed keys, prints only
                          "env-copy: <dst> written, N keys changed" (key names, never a value), mode 600.

The check follows the data, not the command name: a stage that reads a secret file (or a value read from one) makes its
output "tainted"; a stage that keeps only names (cut -d= -f1, grep -o '^[A-Z_]*=', sed 's/=.*//', awk -F= '{print $1}',
grep -c/-l/-L/-q, wc) or swallows it (psql, curl: any command that is no printer) clears it; the command is refused only
when tainted output reaches the tool output (not redirected to a file or /dev/null, not captured into a variable).
A value read into a variable and used without echo/printf is allowed. A file written from tainted output, or a copy of a
secret file (cp, mv, ln, tee, > file), is secret too in the rest of the same command.

Remote runs are checked as commands too: ssh host cat .env, docker/podman exec, docker compose exec, kubectl exec -- cat
.env. A recursive grep (-r, -R) without -l -c -q is refused when its root holds a .env file or a .secrets folder (one
level, a stat) and no --exclude / --exclude-dir covers it. git show REV:.env, git cat-file -p, git diff/log -p on a
secret path, jq and yq on a secret file are refused too.

A recursive grep inside ssh / docker / kubectl exec is allowed with a WARN (its root is not on this disk; a remote cd
does not move the local cwd). A cd that cannot be resolved ($VAR, `cd -`, a missing folder) before a relative recursive
grep gives a WARN too. rg -r means replace, so it is no recursive grep.

Known limit: the check reads the command text only. A script file that prints a secret (python3 dump.py, bash x.sh), a
path built at run time, interpreter code that hides the file name (node -p "require('dotenv').config()...", python -c
with a computed path), `docker compose config` (it prints the resolved env_file values), a plain `git diff` that names
no path, rg/ag/ack with --hidden, and a recursive grep whose root is a deeper folder are not seen.

Known limits (values): a substitution that reads a secret as the command word is not refused (`$(cat .env)`, most
likely by a typed space in `V= $(grep ...)`: the shell prints the value in its "command not found" error); `V=$(..);
$V` (the shape the hint teaches, and the only way to run a program named in .env); eval or sh -c of a bare value; a
value with spaces in `. .env`, eval or `env $(..)` (a piece is run as a command); an error of export, ls, cd or `.` on a
value argument; a redirect target built from a value; `( $(cat .env) )`; an array printed after `A=($(cat .env))`;
`$(cat .env)=1`.

Known limits (names): `${F:-.env}`; `.secrets$X/`; .env followed by $? $# $$ $! $-; `set -x` / `bash -x` before a secret
read; `find -name '.env*' | xargs cat`; `ls .env* | while read f; do cat $f; done`; a `for` clears the old marks (value
and path) of its variable also when it never runs (a skipped branch, a function not called) or runs in a nested shell
(sh -c, `( )`, `$( )`, a pipeline, `&`); `V+=..`, `A[0]=..`; an assignment or `local` that is the first command of
`function f { .. }` without (), or comes after `coproc`; a cd inside a leading assignment's $( ) moves the folder the
guard looks at (`D=$(cd clean && pwd); grep -r K .`); `R="$X"; grep -rn password "$R"` is not followed; after a comment
or an escaped backslash at a line end, a recursive grep whose own word is split by a backslash-newline is not looked at.

Accepted over-blocks: `X=.example; cat .env$X`; `echo "${V:+set}"` of a value (use `[ -n "$V" ] && echo set`); printing
the names cut from the lines of `while read l; do ..; done < .env` (use cut -d= -f1); a later plain assignment does not
clear a mark.
"""

import fnmatch
import os
import re
import sys
import tempfile

EXEMPT = (".env.example", ".env.sample", ".env.template")
HINT = ("read the value into a variable: V=$(grep '^KEY=' .env | cut -d= -f2-) and use \"$V\" without echo; names only: "
        "cut -d= -f1; a changed copy: agent-secret.sh env-copy <src> <dst> --set KEY=VALUE")

READERS = {"cat", "tac", "head", "tail", "less", "more", "bat", "batcat", "nl", "xxd", "od", "hexdump", "strings",
           "base64", "rev", "fold", "pr", "column", "paste", "sort", "uniq", "tr", "tee", "diff", "sdiff", "comm",
           "cut", "sed", "gsed", "awk", "gawk", "mawk", "nawk", "grep", "egrep", "fgrep", "zgrep", "rg", "ag", "ack",
           "colordiff", "expand", "unexpand", "split", "csplit", "shuf", "look", "join", "jq", "yq", "gojq"}
GREPS = {"grep", "egrep", "fgrep", "zgrep", "rg", "ag", "ack"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
WRAPPERS = {"sudo", "time", "nohup", "command", "builtin", "exec", "nice", "stdbuf", "doas", "timeout", "!", "if", "then",
            "else", "elif", "do", "while", "until", "{", "}", "ionice", "setsid", "unbuffer"}
# shell grammar: an assignment after these words is one of this shell (after env, sudo ... it is the child's)
KEYWORDS = {"do", "then", "else", "elif", "if", "while", "until", "!", "{", "time"}
# builtins whose NAME=VALUE words are assignments of this shell
DECLARERS = {"local", "declare", "typeset", "readonly", "export"}
# wrapper options that take a value: (short letters, long names); the count of positional words the wrapper takes
WRAP_OPTS = {"sudo": ("ugChpDRTUrtc", {"user", "group", "host", "prompt", "chdir", "chroot", "role", "type",
                                       "command-timeout", "other-user", "close-from"}, 0),
             "doas": ("uC", set(), 0), "stdbuf": ("ioe", {"input", "output", "error"}, 0),
             "nice": ("n", {"adjustment"}, 0), "ionice": ("cnptP", {"class", "classdata", "pid", "pgid", "uid"}, 0),
             "timeout": ("sk", {"signal", "kill-after"}, 1), "env": ("uCS", {"unset", "chdir", "split-string"}, 0),
             "exec": ("a", set(), 0), "setsid": ("", set(), 0)}
SSH_VAL = "BbcDEeFIiJLlmOopQRSWw"
REMOTE_EXEC = {"docker", "podman", "nerdctl", "docker-compose", "podman-compose", "kubectl", "oc"}
EXEC_VAL = "euwncf"
EXEC_LONG = {"env", "user", "workdir", "env-file", "detach-keys", "index", "namespace", "container", "filename",
             "kubeconfig", "context", "pod-running-timeout"}
GIT_PRINT = {"show", "cat-file", "diff", "log", "blame", "annotate", "diff-tree", "diff-index", "format-patch", "grep",
             "whatchanged", "difftool"}
GIT_QUIET = {"--name-only", "--name-status", "--stat", "--numstat", "--shortstat", "--summary", "--quiet", "-q",
             "--check", "-t", "-s", "--batch-check"}          # -e is quiet only for cat-file (git grep -e is a pattern)
RE_SECRET_PAT = re.compile(r"pass|secret|token|key|database_url|dsn|credential|private", re.I)
LAST_WARNS = []         # the WARN lines of the last secret_block call (the caller prints them, never silent)
WAY_OUT = ("a recursive grep prints the .env/.secrets values it finds: add -l (names only), or "
           "--exclude='.env*' --exclude-dir=.secrets, or use a narrower root (src, app)")
RE_GREP_WORD = re.compile(r"\b[ef]?grep\b")
RE_REC_FLAG = re.compile(r"\s-(?:-recursive|-dereference-recursive|-directories=recurse|[A-Za-z]*[rR]|d\s*recurse)")
RE_JQ_NAMES = re.compile(r"(?:\.\s*\|\s*)?(?:keys|keys_unsorted)(?:\[\])?|length|has\([^()]*\)|"
                         r"to_entries\[\]\s*\|\s*\.key|(?:\.\s*\|\s*)?keys\s*\|\s*\.\[\]")
INTERP = {"python", "python3", "node", "ruby", "perl", "php", "lua", "deno", "bun"}
VISIBLE_DEV = ("/dev/stdout", "/dev/stderr", "/dev/tty", "/proc/self/fd/1", "/proc/self/fd/2", "/dev/fd/1", "/dev/fd/2")
RE_SUB = re.compile(r"__SUB(\d+)__")
RE_ENV_PART = re.compile(r"\.env(?:\$[a-z0-9_{@*]|__sub\d+__|\{)")   # lower case: .env$X .env${X} .env$(..) .env{,.prod}
RE_ASSIGN = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.S)
RE_VAR = re.compile(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)")
RE_INTERP_FILE = re.compile(r"(?<![\w.])\.env(?:\.[\w.-]*)?(?![\w])|\.secrets/")
RE_INTERP_PRINT = re.compile(r"print|puts|console|echo|say\b|\.read|readFile|file_get_contents|cat\b")
# a pattern that can only match a name: ^[A-Z_]*=  ^[A-Za-z_][A-Za-z0-9_]*=  ^[^=]*  ^\([A-Z_]*\)=
RE_NAME_PAT = re.compile(r"\^?(?:\\?\(?\[(?:\^=|[A-Za-z0-9_\-:]+)\][*+]?\\?\)?)+=?")
RE_SED_NAME = (re.compile(r"s(.)=\.\*\$?\1\1[gp]*"),
               re.compile(r"s(.)\^?\\?\(\[?\^?[A-Za-z0-9_=\-]*\]?[*+]\\?\)=\.\*\$?\1\\1\1[gp]*"),
               re.compile(r"s(.)\^?\(\[?\^?[A-Za-z0-9_=\-]*\]?[*+]\)=\.\*\$?\1\\1\1[gp]*"))


class Stop(Exception):
    pass


class TooDeep(Exception):
    pass


def is_secret_path(p):
    """True when the path names .env, .env.* (not the example kinds) or anything under .secrets/."""
    if not p or len(p) > 400:
        return False
    parts = [x for x in p.replace("\\", "/").lower().split("/") if x not in ("", ".")]
    if not parts:
        return False
    if ".secrets" in parts:
        return True
    base = parts[-1]
    if base in EXEMPT:
        return False
    if base == ".env" or base.startswith(".env.") or RE_ENV_PART.match(base):
        return True
    if base.startswith(".") and any(ch in base for ch in "*?[") and \
            any(fnmatch.fnmatchcase(c, base) for c in (".env", ".env.local", ".env.production")):
        return True
    return "{" in p and bool(RE_ENV_PART.match(last_part_outside_braces(p).lower()))


def last_part_outside_braces(p):
    """The last path part, where a "/" inside ${ } or a brace list splits nothing: .env${X:-a/b} is one part."""
    depth, part = 0, []
    for c in p:
        if c == "{":
            depth += 1
        elif c == "}" and depth:
            depth -= 1
        if c not in "/\\":
            part.append(c)
        elif not depth:
            part = []
    return "".join(part)


# ------------------------------------------------------------------ the text parse

def cut_heredocs(s):
    if "<<" not in s:
        return s
    lines = s.split("\n")
    out, i = [], 0
    rx = re.compile(r"<<(-?)[ \t]*(?:'([^'\n]*)'|\"([^\"\n]*)\"|([A-Za-z_][A-Za-z0-9_]*))")
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        pend = []
        for m in rx.finditer(line):
            if line[max(0, m.start() - 1):m.start()] == "<":
                continue
            pend.append((m.group(1) == "-", next(g for g in m.groups()[1:] if g is not None),
                         m.group(4) is not None, m.span()))
        lifts = []
        for strip, delim, expands, span in pend:
            body = []
            while i < len(lines):
                row = lines[i].rstrip("\r")
                i += 1
                if (row.lstrip("\t") if strip else row) == delim:
                    break
                body.append(row)
            text = " ".join(body)
            if expands and ("$(" in text or "`" in text):
                lifts.append((span, text))          # an unquoted heredoc body expands $( ) and `...` like a here-string
        for (a, b), text in reversed(lifts):
            line = line[:a] + '<<< "' + re.sub(r'["\\]', " ", text) + '"' + line[b:]
        out[-1] = line
    return "\n".join(out)


RE_ASSIGN_BEFORE = re.compile(r"(?:^|[\s;&|(])(?:(?:export|local|declare|readonly|typeset)\s+(?:-\w+\s+)*)?"
                              r"([A-Za-z_][A-Za-z0-9_]*)=\"?$")


def lift_subs(s, subs):
    """Replace $( ... ) and `...` by __SUB<n>__ words; subs gets (inner text, assigned var or None)."""
    out, i, n = [], 0, len(s)
    sq = dq = False
    while i < n:
        c = s[i]
        if c == "\\" and not sq:
            out.append(s[i:i + 2])
            i += 2
            continue
        if sq:
            out.append(c)
            if c == "'":
                sq = False
            i += 1
            continue
        if c == "'" and not dq:
            sq = True
            out.append(c)
            i += 1
            continue
        if c == '"':
            dq = not dq
            out.append(c)
            i += 1
            continue
        if (c == "$" and s[i + 1:i + 2] == "(") or c == "`":
            if c == "`":
                j = i + 1
                while j < n and s[j] != "`":
                    j += 2 if s[j] == "\\" else 1
                inner, end = s[i + 1:j], j + 1
            else:
                depth, j, q1, q2 = 1, i + 2, False, False
                while j < n and depth:
                    d = s[j]
                    if d == "\\":
                        j += 2
                        continue
                    if q1:
                        q1 = d != "'"
                    elif q2:
                        q2 = d != '"'
                    elif d == "'":
                        q1 = True
                    elif d == '"':
                        q2 = True
                    elif d == "(":
                        depth += 1
                    elif d == ")":
                        depth -= 1
                    j += 1
                inner, end = s[i + 2:j - 1], j
            m = RE_ASSIGN_BEFORE.search("".join(out)[-120:])
            subs.append((inner, m.group(1) if m else None))
            out.append("__SUB%d__" % (len(subs) - 1))
            i = end
            continue
        out.append(c)
        i += 1
    return "".join(out)


def parse(s):
    """Pipelines of a (sub-lifted) text: [[stage, ...], ...]; stage = {"w": [word], "r": [(op, target)]}."""
    pipes, stages = [], []
    st = {"w": [], "r": []}
    cur = [None]
    pend = [None]
    i, n = 0, len(s)

    def endword():
        if cur[0] is None:
            return
        w = cur[0]
        cur[0] = None
        if pend[0]:
            st["r"].append((pend[0], w))
            pend[0] = None
        else:
            st["w"].append(w)

    def endstage():
        nonlocal st
        endword()
        pend[0] = None
        if st["w"] or st["r"]:
            stages.append(st)
        st = {"w": [], "r": []}

    def endpipe():
        nonlocal stages
        endstage()
        if stages:
            pipes.append(stages)
        stages = []

    while i < n:
        c = s[i]
        if c == "\\":
            if i + 1 < n and s[i + 1] != "\n":
                cur[0] = (cur[0] or "") + s[i + 1]
            i += 2
            continue
        if c == "'":
            j = s.find("'", i + 1)
            j = n if j < 0 else j
            cur[0] = (cur[0] or "") + s[i + 1:j]
            i = j + 1
            continue
        if c == '"':
            j, buf = i + 1, []
            while j < n and s[j] != '"':
                if s[j] == "\\" and j + 1 < n and s[j + 1] in '"\\$`\n':
                    if s[j + 1] != "\n":
                        buf.append(s[j + 1])
                    j += 2
                    continue
                buf.append(s[j])
                j += 1
            cur[0] = (cur[0] or "") + "".join(buf)
            i = j + 1
            continue
        if c in " \t\r":
            endword()
            i += 1
            continue
        if c == "\n" or c == ";":
            endpipe()
            i += 1
            continue
        if c == "#" and cur[0] is None:
            j = s.find("\n", i)
            i = n if j < 0 else j
            continue
        if c in "()":
            endpipe()
            i += 1
            continue
        if c == "|":
            if s[i + 1:i + 2] == "|":
                endpipe()
                i += 2
            else:
                endstage()
                i += 2 if s[i + 1:i + 2] == "&" else 1
            continue
        if c == "&":
            if s[i + 1:i + 2] == ">":
                endword()
                op = "&>>" if s[i + 2:i + 3] == ">" else "&>"
                pend[0] = op
                i += len(op)
                continue
            endpipe()
            i += 2 if s[i + 1:i + 2] == "&" else 1
            continue
        if c in "<>":
            fd = ""
            if cur[0] is not None and cur[0].isdigit():
                fd = cur[0] if cur[0] != "1" else ""
                cur[0] = None
            else:
                endword()
            op = c
            i += 1
            if c == "<" and s[i:i + 1] == "(":
                continue                      # process substitution: the ( ends the stage
            while i < n and s[i] in "<>&|" and len(op) < 3 and not (s[i] == "&" and op[-1] == "&"):
                op += s[i]
                i += 1
            pend[0] = fd + op
            continue
        cur[0] = (cur[0] or "") + c
        i += 1
    endpipe()
    return pipes


# ------------------------------------------------------------------ what a command prints

def positionals(args, with_value):
    """(options, positional words) of args; with_value are the short option letters that take a value."""
    opts, pos = [], []
    k = 0
    while k < len(args):
        a = args[k]
        if a == "--":
            pos.extend(args[k + 1:])
            break
        if a.startswith("--") and len(a) > 2:
            opts.append(a)
        elif a.startswith("-") and len(a) > 1 and not a[1].isdigit():
            opts.append(a)
            for idx, ch in enumerate(a[1:], 1):
                if ch in with_value:
                    if idx == len(a) - 1:
                        k += 1
                        if k < len(args):
                            opts.append("=" + args[k])
                    break
        else:
            pos.append(a)
        k += 1
    return opts, pos


def has_flag(opts, letters, longs):
    for o in opts:
        if o.startswith("--"):
            if o.split("=")[0] in longs:
                return True
        elif o.startswith("-") and not o.startswith("="):
            if any(ch in letters for ch in o[1:]):
                return True
    return False


def grep_taint(cmd, args):
    opts, pos = positionals(args, "efmABCdD")
    if has_flag(opts, "clLq", ("--count", "--files-with-matches", "--files-without-match", "--quiet", "--silent")):
        return False
    pat = None
    ek = list(args)
    for idx, a in enumerate(ek):
        if a == "-e" and idx + 1 < len(ek):
            pat = ek[idx + 1]
        elif a.startswith("--regexp="):
            pat = a.split("=", 1)[1]
    if pat is None and pos:
        pat = pos[0]
    if has_flag(opts, "o", ("--only-matching",)) and pat is not None and RE_NAME_PAT.fullmatch(pat):
        return False
    return True


def grep_filters(args):
    """(args without --exclude/--include/--exclude-dir options, [exclude globs], [exclude-dir globs], [include globs])."""
    out, ex, exd, inc = [], [], [], []
    k = 0
    while k < len(args):
        a = args[k]
        name, val = (a.split("=", 1) + [None])[:2] if a.startswith("--") else (a, None)
        if name in ("--exclude", "--exclude-dir", "--include", "--include-dir", "--exclude-from"):
            if val is None:
                k += 1
                val = args[k] if k < len(args) else ""
            if name == "--exclude":
                ex.append(val)
            elif name == "--exclude-dir":
                exd.append(val)
            elif name == "--include":
                inc.append(val)
            k += 1
            continue
        out.append(a)
        k += 1
    return out, ex, exd, inc


def pattern_indexes(args):
    """Indexes of the words that are grep patterns given by -e / --regexp (so no files)."""
    idx = set()
    for k, a in enumerate(args):
        if a == "--":
            break
        if a == "--regexp":
            idx.add(k + 1)
        elif a.startswith("--regexp="):
            idx.add(k)
        elif a.startswith("-") and not a.startswith("--") and len(a) > 1:
            for j, ch in enumerate(a[1:], 1):
                if ch == "e":
                    idx.add(k + 1 if j == len(a) - 1 else k)
                    break
                if ch in "fmABCdD":
                    break
    return idx


def grep_recursive(args, cmd="grep"):
    """True when the grep options ask for a recursive search (-r -R --recursive -d recurse). rg -r means replace."""
    if cmd == "rg":
        return False
    for k, a in enumerate(args):
        if a == "--":
            return False
        if a in ("--recursive", "--dereference-recursive", "--directories=recurse"):
            return True
        if a == "-d" and k + 1 < len(args) and args[k + 1] == "recurse":
            return True
        if a.startswith("-") and not a.startswith("--") and len(a) > 1:
            for ch in a[1:]:
                if ch in "rR":
                    return True
                if ch in "efmABCdD":
                    break
    return False


def jq_clean(args):
    """jq/yq args without the options that take a separate value (--arg k v ...)."""
    out, k = [], 0
    while k < len(args):
        a = args[k]
        if a in ("--arg", "--argjson", "--slurpfile", "--rawfile"):
            k += 3
            continue
        if a in ("--indent", "--input-format", "--output-format"):
            k += 2
            continue
        out.append(a)
        k += 1
    return out


def jq_taint(cmd, args):
    args = jq_clean(args)
    opts, pos = positionals(args, "")
    if cmd == "yq" and has_flag(opts, "i", ("--inplace",)):
        return False
    if cmd == "yq" and len(pos) > 1 and pos[0] in ("e", "eval", "eval-all", "ea"):
        pos = pos[1:]
    if any(a in ("-f", "--from-file") for a in args):
        return True
    if pos and RE_JQ_NAMES.fullmatch(pos[0].strip()):
        return False
    return True


def cut_taint(args):
    opts, pos = positionals(args, "dfcb")
    delim = fields = None
    for idx, a in enumerate(args):
        if a.startswith("-d") and len(a) > 2:
            delim = a[2:]
        elif a == "-d" and idx + 1 < len(args):
            delim = args[idx + 1]
        elif a.startswith("--delimiter="):
            delim = a.split("=", 1)[1]
        elif a.startswith("-f") and len(a) > 2:
            fields = a[2:]
        elif a == "-f" and idx + 1 < len(args):
            fields = args[idx + 1]
        elif a.startswith("--fields="):
            fields = a.split("=", 1)[1]
    return not (delim == "=" and fields == "1")


def sed_taint(args):
    opts, pos = positionals(args, "efl")
    if any(o == "--in-place" or o.startswith("--in-place=") or (re.match(r"^-[A-Za-z]*i", o) and not o.startswith("--"))
           for o in opts):
        return False
    scripts = []
    for idx, a in enumerate(args):
        if a == "-e" and idx + 1 < len(args):
            scripts.append(args[idx + 1])
        elif a.startswith("--expression="):
            scripts.append(a.split("=", 1)[1])
    if not scripts and pos:
        scripts = [pos[0]]
    if scripts and all(any(rx.fullmatch(x.strip()) for rx in RE_SED_NAME) for x in scripts):
        return False
    return True


def awk_taint(args):
    opts, pos = positionals(args, "Fvf")
    if any(a == "-f" or (a.startswith("-f") and len(a) > 2) for a in args):
        return True
    script = pos[0] if pos else ""
    eq = any(a == "-F=" or a == "-F'='" or a == "--field-separator==" for a in args) or \
        any(a == "-F" and idx + 1 < len(args) and args[idx + 1] == "=" for idx, a in enumerate(args)) or \
        bool(re.search(r"FS\s*=\s*\"=\"", script))
    if not eq:
        return True
    fields = re.findall(r"\$\s*(\w+|\()", script)
    if not fields or any(f != "1" for f in fields):
        return True
    if re.search(r"print\s*(?:[;}]|$)|printf\s*(?:[;}]|$)", script):
        return True
    return False


def reader_taint(cmd, args):
    if cmd in GREPS:
        return grep_taint(cmd, args)
    if cmd == "cut":
        return cut_taint(args)
    if cmd in ("jq", "yq", "gojq"):
        return jq_taint(cmd, args)
    if cmd in ("sed", "gsed"):
        return sed_taint(args)
    if cmd in ("awk", "gawk", "mawk", "nawk"):
        return awk_taint(args)
    if cmd in ("diff", "sdiff", "colordiff") and any(a in ("-q", "--brief") for a in args):
        return False
    return True


def skip_wrapper(b, w):
    """w starts with a wrapper word (sudo, nice, timeout, env ...): the words after it and its options."""
    letters, longs, npos = WRAP_OPTS.get(b, ("", set(), 0))
    i = 1
    while i < len(w):
        a = w[i]
        if a == "--":
            i += 1
            break
        if a.startswith("--") and len(a) > 2:
            i += 1
            if "=" not in a and a[2:] in longs:
                i += 1
            continue
        if a.startswith("-") and len(a) > 1:
            i += 1
            for j, ch in enumerate(a[1:], 1):
                if ch in letters:
                    if j == len(a) - 1:
                        i += 1
                    break
            continue
        break
    return w[min(i + npos, len(w)):]


def remote_words(cmd, args):
    """The command a remote run carries: ssh host CMD, docker/podman/kubectl exec ... CMD; None for any other command."""
    if cmd == "ssh":
        k = 0
        while k < len(args):
            a = args[k]
            if a == "--":
                k += 1
                break
            if a.startswith("-") and len(a) > 1:
                k += 1
                for j, ch in enumerate(a[1:], 1):
                    if ch in SSH_VAL:
                        if j == len(a) - 1:
                            k += 1
                        break
                continue
            break
        return args[k + 1:]                    # args[k] is the host
    if cmd in REMOTE_EXEC:
        if "exec" not in args:
            return None
        after = args[args.index("exec") + 1:]
        if "--" in after:
            return after[after.index("--") + 1:]
        k = 0
        while k < len(after):
            a = after[k]
            if a.startswith("--") and len(a) > 2:
                k += 1 if "=" in a or a[2:] not in EXEC_LONG else 2
            elif a.startswith("-") and len(a) > 1:
                k += 1
                for j, ch in enumerate(a[1:], 1):
                    if ch in EXEC_VAL:
                        if j == len(a) - 1:
                            k += 1
                        break
            else:
                break
        return after[k + 1:]                   # after[k] is the container, pod or service
    return None


def grep_rec(text):
    """A grep word and after it a recursive flag, inside one part of the line (split at | ; &). Only the first grep
    word of a part is looked from: a search from every grep word takes too long on a long line."""
    for part in re.split(r"[|;&]", text):
        m = RE_GREP_WORD.search(part)
        if m and RE_REC_FLAG.search(part, m.end()):
            return True
    return False


class Check:
    def __init__(self, cwd):
        self.subs = []
        self.memo = {}
        self.tvars = set()      # variables holding a secret value
        self.pvars = set()      # variables holding a secret path
        self.tfiles = set()     # files that now hold a secret value
        self.sourced = False
        self.read_all = False
        self.src = ""
        self.rec = False
        self.cmd = ""
        self.depth = 0
        self.steps = 0
        self.cwd = cwd
        self.cwd_note = None    # set when a cd could not be resolved: relative roots are then not checked
        self.remote = False     # inside ssh / docker exec / kubectl exec
        self.warns = []

    def warn(self, text):
        if text not in self.warns:
            self.warns.append(text)

    # -- words
    def secret_word(self, w):
        for cand in (w, w.split("=", 1)[1] if w.startswith("--") and "=" in w else None):
            if not cand:
                continue
            if is_secret_path(cand):
                self.src = cand
                return True
            if os.path.normpath(cand) in self.tfiles:
                self.src = cand
                return True
            for m in RE_VAR.finditer(cand):
                if m.group(1) in self.pvars:
                    self.src = cand
                    return True
        return False

    def word_taint(self, w):
        for m in RE_SUB.finditer(w):
            if self.sub_taint(int(m.group(1))):
                return True
        for m in RE_VAR.finditer(w):
            if m.group(1) in self.tvars:
                return True
        if self.sourced and "$" in w:
            return True
        return False

    def sub_only_taint(self, w):
        """True when a $( ) or `...` inside the word w reads a secret (a variable is not looked at)."""
        return any(self.sub_taint(int(m.group(1))) for m in RE_SUB.finditer(w))

    def sub_taint(self, i):
        if i >= len(self.subs):
            return False            # the text __SUB9__ typed in the command itself
        if i not in self.memo:
            self.memo[i] = False
            self.memo[i] = self.run(self.subs[i][0], False)
        return self.memo[i]

    # -- a text
    def run(self, text, visible):
        self.depth += 1
        if self.depth > 6:
            self.depth -= 1
            raise TooDeep()
        try:
            text = lift_subs(cut_heredocs(text), self.subs)
            pipes = parse(text)
            if any(st["w"] and st["w"][0] == "done" and any(op == "<" and self.secret_word(t) for op, t in st["r"])
                   for p in pipes for st in p):
                self.read_all = True
            result = False
            for p in pipes:
                carry = False
                for idx, st in enumerate(p):
                    carry = self.stage(st, carry, idx == len(p) - 1)
                if carry:
                    if visible:
                        raise Stop()
                    result = True
            return result
        finally:
            self.depth -= 1

    def stage(self, st, stdin_t, last):
        self.steps += 1
        words = list(st["w"])
        k = 0
        while k < len(words):
            m = RE_ASSIGN.match(words[k])
            if not m:
                break
            self.assign(m)
            k += 1
        assigns = words[:k]
        words = words[k:]
        for op, t in st["r"]:
            if op in ("<",) and self.secret_word(t):
                stdin_t = True
            elif op == "<<<" and self.word_taint(t):
                stdin_t = True
        late = []
        out = self.command(words, assigns, stdin_t, st["r"], late)
        by_sub = any(self.sub_only_taint(x) for x in words) or \
            any(op == "<<<" and self.sub_only_taint(t) for op, t in st["r"])
        # marked only now, so the command itself is judged without them; a $( ) first run here moves no folder
        saved = (self.cwd, self.cwd_note)
        for m in late:
            self.assign(m)
        self.cwd, self.cwd_note = saved
        # where does stdout go
        dest = None
        for op, t in st["r"]:
            if op in (">", ">>", ">|", "&>", "&>>"):
                dest = t
            elif op in (">&",) and not t.isdigit():
                dest = t
            elif op == ">&" and t in ("1", "2"):
                dest = "/dev/stdout"
        if dest is not None:
            if dest in VISIBLE_DEV:
                return out
            if out and by_sub:
                # a value read inside $( ) or `...` and written by the command: refused like a printed one
                raise Stop()
            if out:
                self.tfiles.add(os.path.normpath(dest))
            return False
        return out

    def assign(self, m):
        """NAME=VALUE of this shell: NAME takes the marks of VALUE."""
        if self.secret_word(m.group(2)):
            self.pvars.add(m.group(1))
        if self.word_taint(m.group(2)):
            self.tvars.add(m.group(1))

    def command(self, words, assigns, stdin_t, redirs, late=None):
        """late: a list that takes the assignments of this shell (after keywords only, or by a declaring builtin), for
        stage() to mark; None (docker exec, kubectl exec) collects nothing."""
        w = list(words)
        here = late is not None        # only shell keywords so far
        while w:
            b = os.path.basename(w[0])
            m = RE_ASSIGN.match(w[0])
            if m:
                if here:
                    late.append(m)
                assigns.append(w.pop(0))
                continue
            here = here and w[0] in KEYWORDS
            if b in WRAPPERS or b == "env":
                w = skip_wrapper(b, w)
                if b == "env":
                    while w and RE_ASSIGN.match(w[0]):
                        assigns.append(w.pop(0))
                    if not w:
                        return self.bare("env")
                continue
            break
        if not w:
            if any(op == "<" and self.secret_word(t) for op, t in redirs):
                return True        # $(<.env)
            return False
        cmd = os.path.basename(w[0])
        args = w[1:]
        self.cmd = cmd
        if cmd in DECLARERS and late is not None:
            late.extend(filter(None, map(RE_ASSIGN.match, args)))
        if cmd == "for" and len(args) > 2 and args[1] == "in":
            self.loop_var(args[0], args[2:])
            return False
        if cmd == "cd":
            if self.remote:
                return False
            target = args[-1] if args else "~"
            d = None
            if not (any(c in target for c in "$`") or "__SUB" in target or target == "-"):
                d = os.path.normpath(os.path.join(self.cwd, os.path.expanduser(target)))
            if d and os.path.isdir(d):
                if self.cwd_note and not (os.path.isabs(target) or target.startswith("~")):
                    pass                    # a relative cd from an unknown folder stays unknown
                else:
                    self.cwd, self.cwd_note = d, None
            else:
                self.cwd_note = "cd %s" % target[:40].replace("\n", " ")
            return False
        remote = remote_words(cmd, args)
        if remote is not None:
            saved = (self.cwd, self.cwd_note, self.remote)
            self.remote = True              # a remote cd never moves the local cwd; a remote root is not on this disk
            try:
                if cmd == "ssh":
                    return self.run(" ".join(remote), False) if remote else False
                return self.command(remote, [], False, []) if remote else False
            finally:
                self.cwd, self.cwd_note, self.remote = saved
        if cmd == "git":
            return self.git(args)
        if cmd in ("source", ".") and args:
            if any(self.secret_word(a) for a in args) or any(self.word_taint(a) for a in args):
                self.sourced = True
            return False
        if cmd in ("eval", "export") and any(self.word_taint(a) for a in args):
            self.sourced = True
        if cmd == "eval":
            return self.run(" ".join(args), False)
        if cmd in SHELLS and "-c" in args:
            j = args.index("-c")
            if j + 1 < len(args):
                return self.run(args[j + 1], False)
            return False
        if cmd in ("printenv", "set", "export", "declare", "typeset", "compgen"):
            if not self.sourced:
                return False
            if cmd == "printenv" or not [a for a in args if a not in ("-p", "-x", "-a", "-g", "-r")]:
                return True
            return False
        if cmd in ("echo", "printf", "print"):
            return any(self.word_taint(a) for a in args)
        if cmd == "read":
            names = [a for a in args if not a.startswith("-")]
            if stdin_t or self.read_all:
                if any(a.startswith("IFS==") for a in assigns) and names:
                    names = names[1:]
                self.tvars.update(names)
            return False
        if cmd in ("cp", "mv", "ln", "install", "rsync"):
            pos = [a for a in args if not a.startswith("-")]
            if len(pos) >= 2 and any(self.secret_word(a) or self.word_taint(a) for a in pos[:-1]):
                dst = pos[-1]
                if dst in VISIBLE_DEV or dst == "-":
                    return True
                self.tfiles.add(os.path.normpath(dst))
                for a in pos[:-1]:
                    self.tfiles.add(os.path.normpath(os.path.join(dst, os.path.basename(a))))
            return False
        if cmd == "find":
            if any(self.secret_word(a) for a in args):
                for j, a in enumerate(args):
                    if a in ("-exec", "-execdir", "-ok", "-okdir") and j + 1 < len(args):
                        inner = args[j + 1:]
                        c2 = os.path.basename(inner[0])
                        if c2 in READERS and reader_taint(c2, inner[1:]):
                            return True
            return False
        if cmd == "xargs":
            if not stdin_t:
                return False
            skip, rest = False, []
            for a in args:
                if skip:
                    skip = False
                elif a in ("-I", "-n", "-P", "-L", "-d", "-s", "-E"):
                    skip = True
                elif not a.startswith("-"):
                    rest.append(a)
            return not rest or os.path.basename(rest[0]) in ("echo", "printf", "cat", "head", "tail")
        if cmd in INTERP:
            joined = "\n".join(args)
            if RE_INTERP_FILE.search(joined) and RE_INTERP_PRINT.search(joined) and \
                    any(a.startswith("-") and a.lstrip("-")[:1] in ("c", "e", "n", "p", "r") for a in args):
                m = RE_INTERP_FILE.search(joined)
                self.src = m.group(0)
                return True
            return False
        if cmd in READERS:
            ex = exd = inc = ()
            if cmd in GREPS:
                args, ex, exd, inc = grep_filters(args)
            srcs = self.file_words(cmd, args)
            if cmd in GREPS and grep_recursive(args, cmd) and grep_taint(cmd, args):
                if self.remote:
                    if self.root_unknown(args, ex, exd, inc, "a remote recursive grep",
                                         "remote recursive grep (-r) root not checked (not on this disk)"):
                        return True
                elif self.recursive_root(args, ex, exd, inc):
                    self.rec = True
                    return True
                elif self.cwd_note and any(not os.path.isabs(r) for r in self.grep_roots(args)):
                    if self.root_unknown(args, ex, exd, inc, "a recursive grep after `%s`" % self.cwd_note,
                                         "`%s` could not be resolved, so the relative recursive grep root was not "
                                         "checked" % self.cwd_note):
                        return True
            if not srcs and not stdin_t and not any(self.word_taint(a) for a in args if a.startswith("__SUB")):
                return False
            out = reader_taint(cmd, args)
            if cmd == "tee":
                if stdin_t:
                    for a in args:
                        if not a.startswith("-"):
                            self.tfiles.add(os.path.normpath(a))
                return stdin_t
            return out
        return False

    def loop_var(self, name, words):
        """`for name in words`: name loses its old marks and takes those of the words."""
        path = any([self.secret_word(w) for w in words])        # read first: a word may hold $name itself
        value = any([self.word_taint(w) for w in words])
        for marks, on in ((self.pvars, path), (self.tvars, value)):
            marks.discard(name)
            if on:
                marks.add(name)

    def file_words(self, cmd, args):
        """The words of a reader's args that name a secret file; a grep pattern or a sed/awk/jq script is no file."""
        pat = pattern_indexes(args) if cmd in GREPS else set()
        srcs = [a for k, a in enumerate(args) if k not in pat and self.secret_word(a)]
        if cmd in GREPS or cmd in ("sed", "gsed", "awk", "gawk", "mawk", "nawk", "jq", "yq", "gojq"):
            script = self.script_word(cmd, args)       # once per command, not once per word
            srcs = [a for a in srcs if a != script]
        return srcs

    def grep_roots(self, args):
        pat = pattern_indexes(args)
        pos = positionals(args, "efmABCdD")[1]
        if pat:
            pos = [a for k, a in enumerate(args) if k not in pat and not a.startswith("-")]
        elif pos:
            pos = pos[1:]
        return pos or ["."]

    def root_unknown(self, args, ex, exd, inc, what, why):
        """A recursive grep whose root cannot be checked (unresolved cd, remote): refused when the pattern looks like a
        secret key name and the excludes do not cover both .env* and .secrets; else a WARN naming the limit."""
        env_covered = any(fnmatch.fnmatchcase(".env", g) and fnmatch.fnmatchcase(".env.local", g) for g in ex) or \
            bool(inc and not any(fnmatch.fnmatchcase(".env", g) for g in inc))
        if env_covered and any(fnmatch.fnmatchcase(".secrets", g) for g in exd):
            return False
        pats = [args[k].split("=", 1)[1] if args[k].startswith("--regexp=") else args[k]
                for k in sorted(pattern_indexes(args)) if k < len(args)]
        if not pats:
            pos = positionals(args, "efmABCdD")[1]
            pats = pos[:1]
        if any(RE_SECRET_PAT.search(x) for x in pats):
            self.src, self.rec = what, True
            return True
        self.warn("secret guard: %s; it may print a .env or .secrets value; use -l, --exclude='.env*' "
                  "--exclude-dir=.secrets, or an absolute local root" % why)
        return False

    def recursive_root(self, args, ex, exd, inc):
        """A recursive grep whose root holds a .env file or a .secrets folder that no --exclude covers."""
        for r in self.grep_roots(args):
            top = r if os.path.isabs(r) else os.path.join(self.cwd, r)
            if not os.path.isdir(top):
                continue
            try:
                with os.scandir(top) as it:
                    for n, e in enumerate(it):
                        if n > 20000:
                            break
                        name = e.name
                        if name.lower() == ".secrets" and e.is_dir():
                            if not any(fnmatch.fnmatchcase(name, g) for g in exd):
                                self.src = os.path.join(r, name)
                                return True
                        elif is_secret_path(name) and not e.is_dir():
                            if any(fnmatch.fnmatchcase(name, g) for g in ex):
                                continue
                            if inc and not any(fnmatch.fnmatchcase(name, g) for g in inc):
                                continue
                            self.src = os.path.join(r, name)
                            return True
            except OSError:
                continue
        return False

    def git(self, args):
        """git show / cat-file / diff / log / blame / grep that names a secret path (also REV:path): true when it prints."""
        a = list(args)
        while a and a[0].startswith("-"):
            a = a[2:] if a[0] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else a[1:]
        if not a or a[0] not in GIT_PRINT:
            return False
        sub, rest = a[0], a[1:]
        if any(x in GIT_QUIET for x in rest) or (sub == "cat-file" and "-e" in rest):
            return False
        if sub in ("log", "whatchanged") and not any(
                x in ("-p", "-u", "-c", "--cc", "--patch", "--patch-with-stat", "--patch-with-raw") or x.startswith("-L")
                or (x.startswith("-p") and not x.startswith("--")) for x in rest):
            return False                      # a log without a patch prints commit lines, no file content
        words = rest
        if sub == "grep":
            if not grep_taint("grep", rest):
                return False
            skip = pattern_indexes(rest)
            if not skip:
                pos = positionals(rest, "efmABCdD")[1]
                if pos:
                    skip = {rest.index(pos[0])}
            words = [x for k, x in enumerate(rest) if k not in skip]
        for x in words:
            if x.startswith("-") and not x.startswith("--"):
                continue
            if self.secret_word(x):
                return True
            if ":" in x and self.secret_word(x.split(":", 1)[1]):
                return True
        return False

    def script_word(self, cmd, args):
        """The word that is the pattern of a grep or the script of a sed or awk (no file), else None."""
        letters = "efmABCdD" if cmd in GREPS else ("Fvf" if cmd.endswith("awk") else "efl")
        jq = cmd in ("jq", "yq", "gojq")
        if jq:
            args = jq_clean(args)
            letters = ""
        opts, pos = positionals(args, letters)
        if cmd == "yq" and len(pos) > 1 and pos[0] in ("e", "eval", "eval-all", "ea"):
            pos = pos[1:]
        has_e = not jq and any(x in ("-e", "-f") or x.startswith(("--expression", "--regexp", "--file")) for x in args)
        return pos[0] if pos and not has_e else None

    def bare(self, cmd):
        return self.sourced


def secret_block(command, cwd=None):
    """A one-line refusal text, or None. An unexpected error is raised: the caller (agent_guard.handle) refuses
    the call."""
    del LAST_WARNS[:]
    # backslash-newline is joined for this name check only: in the whole command it would swallow a heredoc's end line
    flat = re.sub(r"[\"'\\]", "", command.replace("\\\n", "")).lower()
    # the grep is looked for without the join too: after an escaped backslash or a comment, a newline ends the command
    if (".env" not in flat and ".secrets" not in flat and not grep_rec(flat)
            and not grep_rec(re.sub(r"[\"'\\]", "", command).lower())):
        return None
    ck = Check(str(cwd) if cwd and os.path.isabs(str(cwd)) else os.getcwd())
    try:
        ck.run(command, True)
    except TooDeep:
        return ("secret guard: refused: the command is nested too deep to check and names a secret file or a "
                "recursive grep; split it into short commands")
    except Stop:
        what = ck.src or "a value read from a secret file"
        return "secret guard: refused `%s` on %s: it would print a secret value into the tool output; %s" % (
            ck.cmd[:30], what[:80].replace("\n", " "), WAY_OUT if ck.rec else HINT)
    LAST_WARNS.extend(ck.warns)
    return None


def tool_block(tool, tin):
    """The Read and Grep tools: a refusal line when they would print a secret file's content, else None."""
    if not isinstance(tin, dict):
        return None
    if tool == "Read":
        path = str(tin.get("file_path") or "")
        if is_secret_path(path):
            return ("secret guard: refused Read of %s: it would print the whole secret file into the tool output; %s"
                    % (path[:80].replace("\n", " "), HINT))
        return None
    if tool == "Grep":
        if tin.get("output_mode") != "content":
            return None                     # files_with_matches (the default) and count print no value
        path = str(tin.get("path") or "")
        glob = str(tin.get("glob") or "")
        pieces = [x for x in re.split(r"[{},]", glob) if x]
        if is_secret_path(path) or any(is_secret_path(x) for x in pieces):
            return ("secret guard: refused Grep (content) on %s: it would print secret values into the tool output; "
                    "use output_mode files_with_matches or count; %s" % ((path or glob)[:80].replace("\n", " "), HINT))
    return None


# ------------------------------------------------------------------ env-copy

KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def env_copy(argv):
    """env-copy <src> <dst> [--set KEY=VALUE]... [--unset KEY]...; prints key names only."""
    pos, sets, unsets = [], [], []
    k = 0
    while k < len(argv):
        a = argv[k]
        if a in ("--set", "--unset"):
            if k + 1 >= len(argv):
                print("env-copy: %s needs a value" % a, file=sys.stderr)
                return 2
            (sets if a == "--set" else unsets).append(argv[k + 1])
            k += 2
            continue
        pos.append(a)
        k += 1
    if len(pos) != 2:
        print("usage: agent-secret.sh env-copy <src> <dst> [--set KEY=VALUE]... [--unset KEY]...", file=sys.stderr)
        return 2
    src, dst = pos
    pairs = []
    for s in sets:
        if "=" not in s or not KEY_RE.match(s.split("=", 1)[0]):
            print("env-copy: --set needs KEY=VALUE with a plain key name", file=sys.stderr)
            return 2
        pairs.append(tuple(s.split("=", 1)))
    for u in unsets:
        if not KEY_RE.match(u):
            print("env-copy: --unset needs a plain key name", file=sys.stderr)
            return 2
    if os.path.exists(dst) and os.path.exists(src) and os.path.samefile(src, dst):
        print("env-copy: <src> and <dst> are the same file", file=sys.stderr)
        return 2
    try:
        with open(src, "r", encoding="utf-8", errors="surrogateescape") as fh:
            lines = fh.read().split("\n")
    except OSError as e:
        print("env-copy: cannot read <src> (%s)" % (e.strerror or "error"), file=sys.stderr)
        return 1
    trail = lines and lines[-1] == ""
    if trail:
        lines.pop()
    changed = set()
    setmap = dict(pairs)
    done = set()
    out = []
    for line in lines:
        m = re.match(r"^(\s*(?:export\s+)?)([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
        key = m.group(2) if m else None
        if key in unsets:
            changed.add(key)
            continue
        if key in setmap:
            if key not in done:
                out.append("%s%s=%s" % (m.group(1), key, setmap[key]))
                done.add(key)
                changed.add(key)
            continue
        out.append(line)
    for key, val in pairs:
        if key not in done:
            out.append("%s=%s" % (key, val))
            done.add(key)
            changed.add(key)
    d = os.path.dirname(os.path.abspath(dst))
    try:
        fd, tmp = tempfile.mkstemp(prefix=".env-copy-", dir=d)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape") as fh:
                fh.write("\n".join(out) + ("\n" if out else ""))
            os.replace(tmp, dst)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    except OSError as e:
        print("env-copy: cannot write <dst> (%s)" % (e.strerror or "error"), file=sys.stderr)
        return 1
    print("env-copy: %s written, %d keys changed" % (dst, len(changed)))
    return 0


def main(argv):
    if argv and argv[0] == "env-copy":
        return env_copy(argv[1:])
    print("usage: agent-secret.sh env-copy <src> <dst> [--set KEY=VALUE]... [--unset KEY]...", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
