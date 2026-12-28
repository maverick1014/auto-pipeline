#!/usr/bin/env python3
"""agent_checks.py - the check-block commands of bin/agent-file.sh (python3 stdlib only).

Run by agent-file.sh, never by hand:

    agent_checks.py <project root> <state dir> <now> <command> [args...]

  project root  the main repo: agent_todo.txt
  state dir     the git toplevel of the cwd: agent_state.txt, agent_repo.conf
  now           "YYYY-MM-DD HH:MM"

Commands: norm, todo-checks, todo-builder, todo-est, check, gate, next, after-list, edge-add, plan-add-owner,
task-end-after (the two merged runs of todo add / todo done: one python3 start instead of several).
A refusal is one line on stderr and exit 1 (nothing written); a usage error is exit 2.
Rules: requirements/check-blocks.md, section 9 C3 and section 11.
"""

import contextlib
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

FALLBACK = ["DIFF SCAN", "BUILD", "RELATED TESTS", "GUARD TESTS", "DB CHECK", "DATA CHECK", "FULL SUITE",
            "CORE REVIEW", "SECURITY", "CONTRACT CHECK", "DIFF READ", "EXAMPLES TEST", "FLOW CHECK", "UI CHECK", "REAL DATA COUNT"]
SIGN = "OWNER SIGN"
BATCH_REVIEW = "BATCH REVIEW"      # direct-lane-small: a result line kept under a fixed key, never planned, read by the release bar
BUILDER_BLOCKS = ("PR REVIEW", "CORE REVIEW", "SECURITY", "CONTRACT CHECK", "FLOW CHECK", "UI CHECK")
NO_WB_NOTE = "note: no working branch stored in this clone: give --base origin/<working branch> (the brief names it)"
NO_RELATED = re.compile(r"\s*no related tests?\s*:\s*\S", re.I)   # hub-gate: the evidence form of a RELATED TESTS pass with no test to run (a docs-only change; the gate refuses it for code)
DATE_RE = r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}"


class Refuse(Exception):
    def __init__(self, msg, code=1):
        Exception.__init__(self, msg)
        self.code = code


def block_names():
    try:
        import agent_blocks
        names = [b["name"] for b in agent_blocks.BLOCKS]
        if names:
            return names
    except Exception:
        pass
    return list(FALLBACK)


def order_key(name):
    names = block_names() + [SIGN]
    return names.index(name) if name in names else len(names)


def net_names():
    """The net blocks (NIGHTLY RUN, RELEASE RUN, RELEASE SMOKE): a result can be recorded with `check`, but they
    are no gate blocks and never planned (block_names stays the plan table)."""
    try:
        import agent_blocks
        return [b["name"] for b in agent_blocks.NET]
    except Exception:
        return ["NIGHTLY RUN", "RELEASE RUN", "RELEASE SMOKE"]


def parse_list(text, allow_sign=False):
    """A comma list of block names -> the names in table order, once. Refuses an unknown one."""
    names = block_names() + ([SIGN] if allow_sign else [])
    out = []
    for raw in text.split(","):
        b = raw.strip()
        if not b:
            continue
        if b not in names:
            raise Refuse("unknown block: %s (the blocks: %s)" % (b, ", ".join(names)))
        if b not in out:
            out.append(b)
    if not out:
        raise Refuse("no block named")
    return sorted(out, key=order_key)


def bad_text(s):
    return " | " in s or "\n" in s or "\r" in s


# ---------------------------------------------------------------- the todo file

LOCK_WAIT = 30.0        # seconds a writer waits for a file_lock before it refuses


@contextlib.contextmanager
def file_lock(root, name):
    """claims-race-fix: an exclusive flock on <git common dir>/<name>.lock around a read-modify-write, so two of
    these Python writers meet one after the other (no shared temp file, no stale write-back). It covers the Python
    writers only: the shell writers of agent_todo.txt do not take it (a follow-up task). The wait is
    bounded (LOCK_WAIT, polling LOCK_NB); then a one-line Refuse names the lock file. Never nest it on the same name
    in one process: a second flock on a new open file would wait on the first and end in that refusal.
    No git dir: no lock."""
    gd = common_dir(root)
    if not gd:
        yield
        return
    import fcntl
    path = os.path.join(gd, name + ".lock")
    with open(path, "a") as lock:
        end = time.time() + LOCK_WAIT
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() >= end:
                    raise Refuse("the lock %s is held by another writer for over %d s; nothing written, "
                                 "try again" % (path, LOCK_WAIT))
                time.sleep(0.02)
        yield


class Todo(object):
    def __init__(self, root):
        self.root = root
        self.path = os.path.join(root, "agent_todo.txt")
        self.load()

    def load(self):
        try:
            with open(self.path, encoding="utf-8", errors="surrogateescape") as fh:
                self.lines = fh.read().split("\n")
        except IOError:
            self.lines = []
        if self.lines and self.lines[-1] == "":
            self.lines.pop()

    def index(self, name):
        for i, l in enumerate(self.lines):
            if l.split(" | ")[0] == name:
                return i
        return -1

    def fields(self, name):
        i = self.index(name)
        return None if i < 0 else self.lines[i].split(" | ")

    def set(self, name, fields):
        with file_lock(self.root, "agent_todo"):        # read again under the lock: another writer may have written
            self.load()
            at = self.index(name)
            if at < 0:                  # another writer dropped the line since our read: never write over another one
                raise Refuse("todo line %s was removed meanwhile; nothing written" % name)
            self.lines[at] = " | ".join(fields)
            tmp = "%s.tmp.%d" % (self.path, os.getpid())
            with open(tmp, "w", encoding="utf-8", errors="surrogateescape") as fh:
                fh.write("\n".join(self.lines) + "\n")
            os.replace(tmp, self.path)

    def open_lines(self):
        return [l.split(" | ") for l in self.lines if l.strip()]


def field_of(fields, prefix):
    for f in fields[3:]:
        if f.startswith(prefix + " ") and not (prefix == "stage" and f.startswith("stage log ")):
            return f[len(prefix) + 1:]
    return None


def field_index(fields, prefix):
    for i in range(3, len(fields)):
        if fields[i].startswith(prefix + " ") and not (prefix == "stage" and fields[i].startswith("stage log ")):
            return i
    return -1


def anchor(fields):
    """The index after which a new checks/scope/builder field goes: the last of est, guess, level (else the what)."""
    at = 2
    for i in range(3, len(fields)):
        if re.match(r"(est|est0|added|guess) \d+m$|why .+|level ([0-9]+|[A-D])$", fields[i]):
            at = i
    return at


def need_line(todo, name):
    f = todo.fields(name)
    if f is None:
        raise Refuse("no todo line named: %s" % name)
    return f


# ---------------------------------------------------------------- per-clone records (git common dir)

_COMMON = {}


def hinted_gitdir(path):
    """The git common dir the calling script already asked git for (agent-roots.sh exports AP_ROOTS_*), when PATH is the
    same folder it asked about or the main worktree: the same answer, one git start less. None: ask git."""
    try:
        gd = os.environ.get("AP_ROOTS_GITDIR")
        if not gd or not os.path.isabs(gd):
            return None
        here = os.path.realpath(path)
        for key in ("AP_ROOTS_CWD", "AP_ROOTS_ROOT", "AP_ROOTS_STATE"):
            v = os.environ.get(key)
            if v and os.path.realpath(v) == here:
                return gd
    except Exception:
        pass
    return None


def common_dir(root):
    if root in _COMMON:
        return _COMMON[root]
    out = hinted_gitdir(root)
    if out is None:
        try:
            r = subprocess.run(["git", "-C", root, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30)
            out = r.stdout.decode(errors="replace").strip()
            out = out if r.returncode == 0 and out else None
        except (OSError, subprocess.SubprocessError):
            out = None
    _COMMON[root] = out
    return out


def load_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (IOError, ValueError):
        return {}


def save_json(path, data):
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
    os.replace(tmp, path)


def block_record(root):
    gd = common_dir(root)
    return (os.path.join(gd, "agent_task_blocks.json") if gd else None)


def record_blocks(root, task, added=(), removed=()):
    """F11: blocks are only added. agent_task_blocks.json keeps per task the blocks ever planned and the
    verified removals; a block added again is no longer removed. -> (blocks, removed) now."""
    if not added and not removed:     # a read: no lock file is made or touched
        return _record_blocks(root, task, added, removed)
    with file_lock(root, "agent_task_blocks"):
        return _record_blocks(root, task, added, removed)


def _record_blocks(root, task, added, removed):
    path = block_record(root)
    data = load_json(path) if path else {}
    rec = data.get(task) if isinstance(data.get(task), dict) else {}
    blocks = [b for b in rec.get("blocks", []) if isinstance(b, str)]
    gone = [b for b in rec.get("removed", []) if isinstance(b, str)]
    for b in added:
        if b not in blocks:
            blocks.append(b)
        if b in gone:
            gone.remove(b)
    for b in removed:
        if b not in gone:
            gone.append(b)
    blocks = sorted(blocks, key=order_key)
    if path and (added or removed):
        data[task] = {"blocks": blocks, "removed": gone}
        try:
            save_json(path, data)
        except OSError:
            pass
    return blocks, gone


# ---------------------------------------------------------------- commands

def cmd_norm(a):
    if len(a) != 1:
        raise Refuse("norm: one list", 2)
    print(", ".join(parse_list(a[0], True)))


CEO_LINE = "by: CEO order (owner words)"
CEO_NOTE = "by CEO order (owner words)"


def verify_owner(ctx, quote, when, prefix, question=None, repo=None, session=None):
    """Run agent-owner-order.sh verify with the main repo's absolute path; refuse unless it exits 0.
    Returns the typed minute of the prompt (first stdout line `OWNER ORDER verified <file> <date time>`), else ""."""
    cmd = [os.path.join(HERE, "agent-owner-order.sh"), "verify", "--repo",
           repo or os.path.abspath(ctx["root"]), "--quote", quote]
    if when:
        cmd += ["--time", when]
    if question:
        cmd += ["--question", question]
    if session:
        cmd += ["--session", session]
    cmd += ["--with-id", "1"]
    verify_owner.prompt = ""
    verify_owner.canon = ""
    verify_owner.item = ""
    verify_owner.by_ceo = False
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True, stdin=subprocess.DEVNULL)
        code, out = p.returncode, p.stdout
    except OSError as e:
        code, out = 127, str(e)
    if code != 0:
        why = " ".join(out.split()) or "exit %d" % code
        raise Refuse("%s%s" % (prefix, why[:300]))
    ids = [l[8:].strip() for l in out.split("\n") if l.startswith("prompt: ")]
    verify_owner.prompt = ids[0] if ids else ""
    canon = [l[11:].strip() for l in out.split("\n") if l.startswith("canonical: ")]
    verify_owner.canon = canon[0] if canon else ""
    item = [l[6:].strip() for l in out.split("\n") if l.startswith("item: ")]
    verify_owner.item = item[0] if item else ""
    verify_owner.by_ceo = CEO_LINE in out.split("\n")
    first = out.split("\n", 1)[0]
    m = re.match(r"OWNER ORDER verified .+ (\d{4}-\d\d-\d\d \d\d:\d\d)\s*$", first)
    return m.group(1) if m else ""


def _block_action(command, block):
    """The two actions one prompt may cover together (owner "1a", 2026-12-01): the DATA CHECK removal and the OWNER SIGN pass."""
    if command == "todo checks" and block == "DATA CHECK":
        return "remove DATA CHECK"
    if command == "check OWNER SIGN":
        return "sign"
    return None


# owner-yes-multiblock: the multi-block path is an allow list that fails closed. In the question stem (the item before its first
# option marker "A." / "A)") a removal verb must be followed by ONE list holding this block and every block already removed,
# joined only by , and & / 和 、 and nothing but an optional "for <task>" and the question mark after it.
REMOVE_VERBS = r"(?:REMOVE|SKIP|DROP|LEAVE OUT|\u53bb\u6389|\u8df3\u8fc7|\u4e0d\u8dd1)"
LIST_SEP = r"(?:\s*(?:,|&|/|\u548c|\u3001)\s*|\s+AND\s+)"
STEM_LEAD = r"\s*(?:\d+[.)]\s*)?(?:(?:PLEASE|SHOULD WE|SHALL WE|CAN WE|WE)\s+)*"
STEM_TAIL = r"(?:\s+(?:FOR|OF|ON)\s+[\w-]+)?\s*[?\uff1f.\u3002]?\s*"
OPTION_MARK = re.compile(r"(?<![A-Za-z0-9])[A-D](?:\.|\)|\uff0e)")
BLOCK_NAMES = tuple(FALLBACK) + ("PR REVIEW", "OWNER SIGN", "SIGN")


def _removal_list(question, blocks):
    """True when the stem of the question is a removal verb and ONE plain list that holds every block of BLOCKS."""
    q = " ".join((question or "").replace("\u2019", "'").split()).upper()
    m = OPTION_MARK.search(q)
    stem = q[:m.start()] if m else q
    names = sorted(set(BLOCK_NAMES) | set(b.upper() for b in blocks), key=len, reverse=True)
    one = "(?:%s)" % "|".join(re.escape(n) for n in names)
    if m and re.search(r"(?<![A-Z0-9])" + one + r"(?![A-Z0-9])", q[m.start():]):
        return False         # an option that names a block can narrow the yes: fail closed
    found = re.fullmatch(STEM_LEAD + r"(?<![A-Z])" + REMOVE_VERBS + r"(?![A-Z])\s*(" + one + "(?:" + LIST_SEP + one + ")*)" + STEM_TAIL, stem)
    if not found:
        return False
    listed = set(re.findall(one, found.group(1)))
    return all(b.upper() in listed for b in blocks)


def _names_block(question, block):
    """True when the question holds the block name as a whole word (A-Z and digits around it do not count)."""
    q = " ".join((question or "").split()).upper()
    return re.search(r"(?<![A-Z0-9])%s(?![A-Z0-9])" % re.escape(block.upper()), q) is not None


def _block_pair_ok(norm, question, held, value, command):
    """True when the question (the canonical assistant line) names this block and every claim held is a removal of a block it names,
    same task (owner-yes-multiblock); or names both DATA CHECK and OWNER SIGN as words, every claim held is one of the two
    actions for the same task, and this one is the other action."""
    q = norm(question or "").upper()

    def named(w):
        return _names_block(q, w)
    # owner-yes-multiblock: one question naming several blocks: each named block is removed by its own call, same task
    if command == "todo checks" and value["block"] and all(
            c.get("command") == "todo checks" and c.get("block") and norm(c.get("task")) == value["task"] for c in held) \
            and _removal_list(q, [value["block"]] + [norm(c["block"]) for c in held]):
        return True
    if not all(named(w) for w in ("DATA CHECK", "OWNER SIGN")):
        return False
    mine = _block_action(command, value["block"])
    if mine is None:
        return False
    seen = [_block_action(c.get("command"), c.get("block")) for c in held]
    return None not in seen and mine not in seen and all(norm(c.get("task")) == value["task"] for c in held)


def _scope_ok(norm, held, value, command, batch):
    """approval-scope rules 2 and 3: True when an earlier claim of this quote covers this one. Only a claim with no block and
    not an OWNER SIGN may use this, and only such claims count: block actions stay exact."""
    if value["block"] or command == "check OWNER SIGN":
        return False
    plain = [c for c in held if not c.get("block") and c.get("command") != "check OWNER SIGN"]
    task = value["task"]
    if task != "-" and any(norm(c.get("task")) == task for c in plain):
        return True                                           # the same task: any command, any means
    if batch and any(norm(c.get("batch") or "") == batch for c in plain):
        return True                                           # the same batch, another task
    if task == "-" and command == "promote":                  # publish names its tasks in --means ("publish <task>...")
        words = norm(value["means"])      # the word publish, then the task name as a whole word
        return any(norm(c.get("task")) not in ("", "-") and
                   re.search(r"(?<![\w-])publish\s+%s(?![\w-])" % re.escape(norm(c.get("task"))), words, re.I) for c in plain)
    return False


def claim_approval(ctx, prefix, command, task, quote, typed, means, question=None, block=None, dry=False, batch=None):
    """approval-verify A1-A3: after a verify that accepts, tie the owner prompt to this one action.
    Key: the prompt record verify matched (verify_owner.prompt, session and time or uuid; when verify gave none,
    the quote and typed minute stand in) plus the normalised question. Value: (command, task, means, block).
    The same value again is allowed; another is refused with one line naming the first use. dry: check only, write
    nothing. The load and save run under a file lock.
    approval-scope: one yes covers what his words mean. A quote already claimed for task T may be claimed again for T by any
    command and means (a publish claim with no task, task "-", counts when its means names a task held); for another task only
    when this claim and an earlier one carry the same batch name. A block action (DATA CHECK removal, OWNER SIGN) stays exact."""
    gd = common_dir(ctx["root"])
    if not gd:
        return
    import agent_owner_order as oo
    norm = oo.normalise
    pid = getattr(verify_owner, "prompt", "") or ""
    who = ("record " + pid) if pid else "%s @ %s" % (norm(quote), typed or "-")
    canon = getattr(verify_owner, "canon", "") or ""     # owner-order-multi: no --question, the verify found item N itself
    if question and not canon:                     # never fall back to the passed text (approval-tail)
        raise Refuse("%sthe verify named no assistant line for the question; nothing written" % prefix)
    line = norm(canon)                             # the matched assistant line, not the passed text
    item = getattr(verify_owner, "item", "") or ""
    key = "%s\n%s" % (who, ("item " + item) if item else line)       # one claim per numbered question (approval-tail)
    legacy = "%s\n%s" % (who, norm(question or ""))   # records stored before approval-tail stay readable
    value = {"command": command, "task": norm(task) or "-", "means": norm(means), "block": norm(block or "")}
    batch = norm(batch or "")
    path = os.path.join(gd, "agent_owner_claims.json")
    import fcntl
    with open(path + ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = {}
        if os.path.exists(path):         # a damaged file is never read as {} and written over: fail closed
            try:
                with open(path, encoding="utf-8") as fh:
                    data = json.load(fh)
                if not isinstance(data, dict):
                    raise ValueError("not an object")
            except (OSError, ValueError):
                raise Refuse("%sthe claim record %s is damaged; nothing written; agents may not write this file, so the OWNER repairs or removes it" % (prefix, path))
        held = []
        for k in (key, legacy) if legacy != key else (key,):
            raw = data.get(k)
            if isinstance(raw, dict) and isinstance(raw.get("claims"), list):
                held += [c for c in raw["claims"] if isinstance(c, dict)]
            elif isinstance(raw, dict):
                held.append(raw)                              # the old shape: one dict per key
        mine = data.get(key)
        own = ([c for c in mine["claims"] if isinstance(c, dict)] if isinstance(mine, dict) and isinstance(mine.get("claims"), list)
               else [mine] if isinstance(mine, dict) else [])    # only this key's own claims are rewritten into it
        for first in held:
            if all(norm(first.get(k)) == value[k] for k in ("command", "task", "means", "block")):
                return
        if held and not _scope_ok(norm, held, value, command, batch):
            first = held[0]
            if not _block_pair_ok(norm, line, held, value, command):
                what = first.get("task", "-") + (" " + first["block"] if first.get("block") else "")
                raise Refuse("%sthis owner prompt (typed %s) was already used for %s on %s (means: %s) at %s; "
                             "he must say a new yes, with its own question, for this one" % (
                                 prefix, typed or "-", first.get("command", "?"), what,
                                 first.get("means", "?"), first.get("at", "?")))
        if dry:
            return
        value["at"] = ctx["now"]
        if command == "check OWNER SIGN":           # transcript-retention: kept so the gate can believe the sign with no transcript
            value["quote"], value["typed"] = norm(quote), typed or ""
        if batch:
            value["batch"] = batch
        if canon:
            value["canonical"] = line                      # shown with the words; never part of the key
        data[key] = {"claims": own + [value]} if own else value
        save_json(path, data)


def approval_values(cmd, quote, means, question):
    """The common approval options (section 53 A3): --owner-quote Q --means M [--question X]. -> (Q, M, X)."""
    quote, means = (quote or "").strip(), (means or "").strip()
    question = (question or "").strip() if question is not None else None
    if not quote:
        raise Refuse("%s: --owner-quote needs the owner's words" % cmd)
    if not means:
        raise Refuse("%s: --means \"<the action his words approve>\" is needed with --owner-quote" % cmd)
    # a line break in the owner's words becomes one space (verify reads them with whitespace folded)
    quote = re.sub(r"[ \t]*(?:\r\n|[\r\n\v\f\x85  ])\s*", " ", quote)
    for name, v in (("--owner-quote", quote), ("--means", means), ("--question", question)):
        if v is None:
            continue
        if "\n" in v or "\r" in v or " | " in v:
            raise Refuse("%s: %s must not hold a line break or \" | \"" % (cmd, name))
    if question is not None and not question:
        raise Refuse("%s: --question must not be empty" % cmd)
    return quote, means, question


def relay_value(cmd, folder):
    """--relayed-from <abs folder> (R3): the repo where the owner typed the words. -> the folder or None."""
    if folder is None:
        return None
    folder = folder.strip()
    if not folder or not os.path.isabs(folder):
        raise Refuse("%s: --relayed-from wants an absolute folder (got: %s)" % (cmd, folder or "nothing"))
    if "\n" in folder or "\r" in folder or " | " in folder:
        raise Refuse("%s: --relayed-from must not hold a line break or \" | \"" % cmd)
    why = relay_repo_refusal(folder)
    if why:
        raise Refuse("%s: %s" % (cmd, why))
    return folder


def relay_repo_refusal(folder):
    """S3: the folder must be a git repo whose main manager lock exists or existed (agent_main.lock or
    agent_main.closed in its git common dir). -> a refusal text or None."""
    try:
        r = subprocess.run(["git", "-C", folder, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True,
                           stdin=subprocess.DEVNULL, timeout=30)
        gd = r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        gd = ""
    if gd and any(os.path.exists(os.path.join(gd, m)) for m in ("agent_main.lock", "agent_main.closed")):
        return None
    return ("--relayed-from is not a repo with a main manager (no agent_main.lock or agent_main.closed "
            "in its git dir): %s" % folder)


def store_words(ctx, task, kind, block, quote, means, question, typed, when, relayed=None):
    gd = common_dir(ctx["root"])
    if not gd:
        return
    path = os.path.join(gd, "agent_owner_words.json")
    with file_lock(ctx["root"], "agent_owner_words"):
        _store_words(path, ctx, task, kind, block, quote, means, question, typed, when, relayed)


def _store_words(path, ctx, task, kind, block, quote, means, question, typed, when, relayed):
    data = load_json(path)
    ent = data.get(task)
    if not isinstance(ent, dict) or "quote" in ent:     # an old flat record is not kept
        ent = {}
    rec = {"quote": quote, "means": means, "typed": typed, "time": when or ctx["now"], "verified": True}
    if question:
        rec["question"] = question
    if relayed:
        rec["relayed_from"] = relayed
    if getattr(verify_owner, "by_ceo", False):
        rec["by_ceo"] = True
    if kind == "publish":
        ent["publish"] = rec
    else:
        skip = ent.get("skip") if isinstance(ent.get("skip"), dict) else {}
        skip[block] = rec
        ent["skip"] = skip
    data[task] = ent
    save_json(path, data)


def cmd_owner_words(ctx, a):
    """owner-words <task> <quote> [<time> [<means> [<question>]]]: verify the owner's words at once; stored only
    when verified, with what the main manager read from them (F1, section 53)."""
    if len(a) < 2 or not a[0].strip() or not a[1].strip():
        raise Refuse("todo add: --target production needs --owner-quote \"<the owner's words>\" --means \"<the action>\" [--question \"<q>\"] [--time <t>]")
    task, when = a[0], (a[2] if len(a) > 2 else "")
    quote, means, question = approval_values("todo add", a[1], a[3] if len(a) > 3 else "",
                                             a[4] if len(a) > 4 and a[4] != "" else None)
    relayed = a[5] if len(a) > 5 and a[5] != "" else None
    relayed = relay_value("todo add", relayed)
    typed = verify_owner(ctx, quote, when or None, "todo add: owner words not verified, nothing written: ", question,
                         relayed)
    question = question or verify_owner.canon or None     # owner-order-multi: the item text the verify found
    claim_approval(ctx, "todo add: ", "todo add", task, quote, typed, means, question,
                   batch=a[6] if len(a) > 6 and a[6] != "" else None)
    store_words(ctx, task, "publish", None, quote, means, question, typed, when, relayed)


def cmd_todo_target(ctx, a):
    """todo target <task> production --owner-quote Q --means M [--question X] [--time T] [--relayed-from <folder>]:
    the owner's yes after the task was added (FIX ORDER 1 R2). Same checks and record as todo add --target production."""
    if len(a) < 2 or not a[0].strip():
        raise Refuse("todo target: usage: todo target \"<task>\" production --owner-quote \"<words>\" --means \"<action>\" "
                     "[--question \"<q>\"] [--time <t>] [--relayed-from <folder>]")
    name, target, rest = a[0], a[1], a[2:]
    todo = Todo(ctx["root"])
    f = need_line(todo, name)
    if target != "production":
        raise Refuse("todo target: only production is set this way (got: %s)" % target)
    opts, i = {}, 0
    while i < len(rest):
        if rest[i] in ("--owner-quote", "--means", "--question", "--time", "--relayed-from", "--batch") and i + 1 < len(rest):
            if rest[i] in opts:
                raise Refuse("todo target: %s given twice" % rest[i])
            opts[rest[i]] = rest[i + 1]
            i += 2
        else:
            raise Refuse("todo target: unknown or incomplete option: %s" % rest[i])
    if not opts.get("--owner-quote", "").strip():
        raise Refuse("todo target: production needs --owner-quote \"<the owner's words>\" and --means")
    quote, means, question = approval_values("todo target", opts.get("--owner-quote"), opts.get("--means"),
                                             opts.get("--question"))
    line_batch = field_of(f, "batch")
    if opts.get("--batch") and line_batch and opts["--batch"].strip() != line_batch.strip():
        raise Refuse("todo target: --batch %s is not the batch of the todo line (%s)" % (opts["--batch"], line_batch))
    when = opts.get("--time")
    relayed = relay_value("todo target", opts.get("--relayed-from"))
    typed = verify_owner(ctx, quote, when, "todo target: owner words not verified, nothing written: ", question,
                         relayed)
    question = question or verify_owner.canon or None
    claim_approval(ctx, "todo target: ", "todo target", name, quote, typed, means, question,
                   batch=opts.get("--batch") or line_batch)
    if opts.get("--batch") and not line_batch:
        if " | " in opts["--batch"] or "\n" in opts["--batch"]:
            raise Refuse("todo target: the --batch value must not hold \" | \" or a line break")
        f.insert(3, "batch " + opts["--batch"].strip())
    at = field_index(f, "target")
    if at >= 0:
        f[at] = "target production"
    else:
        pos = anchor(f) + 1
        for p in ("checks", "scope", "builder"):
            j = field_index(f, p)
            if j >= 0:
                pos = max(pos, j + 1)
        f.insert(pos, "target production")
    store_words(ctx, name, "publish", None, quote, means, question, typed, when, relayed)
    todo.set(name, f)
    print("todo target: %s -> production" % name)
    import agent_conf
    prod = agent_conf.production_branch(ctx["root"])
    wb = agent_conf.working_branch(ctx["root"])
    print("next: a new fast-lane deputy makes a new branch from origin/%s with the task's own commits "
          "(git cherry-pick of git rev-list --reverse --no-merges origin/%s..origin/<branch>), every planned "
          "block runs again at its head, then agent-promote.sh --task %s --branch <new branch>"
          % (prod, wb or "<working branch>", name))


def cmd_task_end(ctx, a):
    """task-end done|drop <task> (G2, G4): the removals and the stored owner words end with the task instance;
    the brief blocks ever planned end at done only (a drop and a new add keep them, F11)."""
    kind, task = a[0], a[1]
    with file_lock(ctx["root"], "agent_task_blocks"), file_lock(ctx["root"], "agent_owner_words"):
        path = block_record(ctx["root"])
        if path:
            data = load_json(path)
            if task in data:
                if kind == "done":
                    del data[task]
                elif isinstance(data[task], dict):
                    data[task]["removed"] = []
                save_json(path, data)
        gd = common_dir(ctx["root"])
        if gd:
            wpath = os.path.join(gd, "agent_owner_words.json")
            words = load_json(wpath)
            if task in words:
                del words[task]
                save_json(wpath, words)


def cmd_plan_add(ctx, a):
    """plan-add <task> <checks>: the checks of a new todo line: the given ones plus the brief blocks this task
    name ever had, minus its verified removals (F11). Prints the list."""
    task = a[0]
    given = parse_list(a[1], True) if len(a) > 1 and a[1].strip() else []
    blocks, gone = record_blocks(ctx["root"], task, added=given)
    print(", ".join(b for b in blocks if b not in gone))


def owner_name(pwd):
    """The name todo add / todo done write as owner / by: agent_conf.user_name(pwd), "user" when anything fails."""
    try:
        import agent_conf
        who = str(agent_conf.user_name(pwd))
        who.encode(sys.stdout.encoding or "utf-8")
        return who or "user"
    except Exception:
        return "user"


def cmd_plan_add_owner(ctx, a):
    """plan-add-owner <task> <checks> <pwd> <norm>: the lines of plan-add and then the owner name. norm is 1 when
    <checks> still has to be normalised first (todo add --checks): a refusal there is the one of `norm`."""
    task, checks, pwd = a[0], a[1], a[2]
    if len(a) > 3 and a[3] == "1":
        checks = ", ".join(parse_list(checks, True))
    cmd_plan_add(ctx, [task, checks])
    print(owner_name(pwd))


def cmd_task_end_after(ctx, a):
    """task-end-after <task> <trim 0|1>: `task-end done <task>`, then `after-list <task>`, then (trim 1 and nobody was
    waiting after it) `agent_state.py ... trim --auto`; one process for the three. stdout: what task-end printed,
    a line \\x01A, the names after-list printed, a line \\x01T when the trim ran and then what it printed. The
    errors of each step go to stderr as the separate calls did."""
    import io
    import contextlib
    task, trim = a[0], len(a) > 1 and a[1] == "1"
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            cmd_task_end(ctx, ["done", task])
    except Refuse as e:
        sys.stderr.write(" ".join(str(e).split()) + "\n")
    except Exception:
        import traceback
        traceback.print_exc()
    out = buf.getvalue() + "\x01A\n"
    names = []
    try:
        nb = io.StringIO()
        with contextlib.redirect_stdout(nb):
            cmd_after_list(ctx, [task])
        names = [n for n in nb.getvalue().split("\n") if n]
    except Exception:
        names = []
    out += "".join(n + "\n" for n in names)
    if trim and not names:
        out += "\x01T\n"
        sb = io.StringIO()
        try:
            import agent_state
            with contextlib.redirect_stdout(sb):
                agent_state.main(["agent_state.py", ctx["root"], ctx["state"], ctx["now"], "trim", "--auto"])
        except Exception:
            import traceback
            traceback.print_exc()
        out += sb.getvalue()
    sys.stdout.write(out)


def cmd_todo_checks(ctx, a):
    if not a or not a[0].strip():
        raise Refuse("todo checks: needs a todo name")
    name, rest = a[0], a[1:]
    todo = Todo(ctx["root"])
    f = need_line(todo, name)
    cur = field_of(f, "checks")
    old = [x.strip() for x in cur.split(",")] if cur else []
    if rest and rest[0] == "--remove":
        opts, i = {}, 0
        while i < len(rest):
            if rest[i] in ("--remove", "--owner-quote", "--means", "--question", "--time", "--relayed-from") and i + 1 < len(rest):
                if rest[i] in opts:
                    raise Refuse("todo checks: %s given twice" % rest[i])
                opts[rest[i]] = rest[i + 1]
                i += 2
            else:
                raise Refuse("todo checks: unknown or incomplete option: %s" % rest[i])
        block = parse_list(opts["--remove"], True)
        if len(block) != 1:
            raise Refuse("todo checks: --remove takes one block")
        block = block[0]
        if not opts.get("--owner-quote", "").strip():
            raise Refuse("todo checks: --remove needs --owner-quote with the owner's words and --means")
        quote, means, question = approval_values("todo checks", opts.get("--owner-quote"), opts.get("--means"),
                                                 opts.get("--question"))
        if block in (SIGN, "PR REVIEW"):
            raise Refuse("todo checks: %s is never removed" % block)
        relayed = relay_value("todo checks", opts.get("--relayed-from"))
        typed = verify_owner(ctx, quote, opts.get("--time"), "todo checks: owner order not verified, nothing changed: ",
                             question, relayed)
        question = question or verify_owner.canon or None
        if verify_owner.canon and not _names_block(verify_owner.canon, block):    # owner 2026-12-22: the yes must name the block
            raise Refuse("todo checks: the question must name the block %s (e.g. \"Remove %s (what it is)?\"); nothing changed"
                         % (block, block))
        claim_approval(ctx, "todo checks: ", "todo checks", name, quote, typed, means, question, block)
        new = [b for b in old if b != block]
        at = field_index(f, "checks")
        removed = "removed %s %s" % (block, ctx["now"])
        if at >= 0:
            f[at:at + 1] = (["checks " + ", ".join(new)] if new else []) + [removed]
        else:       # a tool block (the diff plans it): only the removal is recorded
            f.insert(anchor(f) + 1, removed)
        record_blocks(ctx["root"], name, removed=[block])
        store_words(ctx, name, "skip", block, quote, means, question, typed, opts.get("--time"), relayed)
        print("todo checks: %s %s -> %s (removed %s)" % (name, ", ".join(old) or "-", ", ".join(new) or "-", block))
        todo.set(name, f)
        return
    if len(rest) != 1:
        raise Refuse("todo checks: usage: todo checks \"<name>\" <BLOCK>[,<BLOCK>] | --remove <BLOCK> --owner-quote \"<words>\" --means \"<action>\"")
    add = parse_list(rest[0], True)
    record_blocks(ctx["root"], name, added=add)
    new = sorted(set(old) | set(add), key=order_key)
    field = "checks " + ", ".join(new)
    at = field_index(f, "checks")
    if at >= 0:
        f[at] = field
    else:
        f.insert(anchor(f) + 1, field)
    todo.set(name, f)
    print("todo checks: %s %s -> %s" % (name, ", ".join(old) or "-", ", ".join(new)))


def set_field(f, prefix, value):
    at = field_index(f, prefix)
    field = "%s %s" % (prefix, value)
    if at >= 0:
        f[at] = field
    else:
        pos = anchor(f) + 1
        for p in ("checks", "scope"):   # keep the order checks, scope, builder
            j = field_index(f, p)
            if j >= 0 and prefix != p and (prefix, p) in (("scope", "checks"), ("builder", "scope"), ("builder", "checks")):
                pos = max(pos, j + 1)
        f.insert(pos, field)


def cmd_todo_builder(ctx, a):
    if len(a) != 2:
        raise Refuse("todo builder: usage: todo builder \"<name>\" <who>")
    name, who = a
    if not who.strip() or bad_text(who):
        raise Refuse("todo builder: the name is empty or holds \" | \" or a line break")
    todo = Todo(ctx["root"])
    f = need_line(todo, name)
    set_field(f, "builder", who.strip())
    todo.set(name, f)
    print("todo builder: %s -> %s" % (name, who.strip()))


def cmd_todo_est(ctx, a):
    if len(a) < 2:
        raise Refuse("todo est: usage: todo est \"<name>\" <minutes> [--guess <m>]")
    name, mins, rest = a[0], a[1], a[2:]
    guess = None
    if rest:
        if len(rest) != 2 or rest[0] != "--guess":
            raise Refuse("todo est: only --guess <m> may follow")
        guess = rest[1]
        if not (guess.isdigit() and len(guess) <= 9 and int(guess) >= 1):
            raise Refuse("todo est: --guess wants a whole number, 1 or more (got: %s)" % guess)
    todo = Todo(ctx["root"])
    f = need_line(todo, name)
    add = mins.startswith("+")
    body = mins[1:] if add else mins
    if not (body.isdigit() and len(body) <= 9 and int(body) >= 1):
        raise Refuse("todo est: the minutes are a whole number, 1 or more (got: %s)" % mins)
    mins = str(int(body))
    old = field_of(f, "est")
    if add:     # added work: +<minutes> on top of the estimate now (guess stays)
        m = re.match(r"(\d+)m$", old or "")
        mins = str((int(m.group(1)) if m else 0) + int(mins))
    at = field_index(f, "est")
    if at >= 0:
        f[at] = "est %sm" % mins
    else:
        f.insert(3, "est %sm" % mins)
        at = 3
    # est0 keeps the first estimate, added the sum of every +<m> (right after est)
    e0 = field_index(f, "est0")
    if e0 < 0 and old:
        f.insert(at + 1, "est0 %s" % old)
        e0 = at + 1
    if add:
        ad = field_index(f, "added")
        if ad >= 0:
            m = re.match(r"added (\d+)m$", f[ad])
            f[ad] = "added %dm" % ((int(m.group(1)) if m else 0) + int(body))
        else:
            f.insert((e0 if e0 >= 0 else at) + 1, "added %dm" % int(body))
    if guess is not None:
        g = field_index(f, "guess")
        if g >= 0:
            f[g] = "guess %sm" % int(guess)
        else:
            top = max(at, field_index(f, "est0"), field_index(f, "added"))
            f.insert(top + 1, "guess %sm" % int(guess))
    todo.set(name, f)
    print("todo est: %s %s -> %sm" % (name, old or "-", mins))


def commit_of(folder, given=None):
    """F3: the commit a check saw, 12 hex digits: --commit <sha>, else HEAD of the folder the check runs in."""
    out = git_line(folder, "rev-parse", "--verify", "-q", "%s^{commit}" % (given or "HEAD"))
    if not out:
        if given:
            raise Refuse("check: %s is not a commit of this repo" % given)
        return ""
    return out[:12]


BOUNCE_SOURCES = ("manager", "reviewer", "check", "gate", "fullrun")


def bounce_source(by):
    """time-split: who sent the task back, from the --by role of a fail check line."""
    low = by.lower()
    if "manager" in low:
        return "manager"
    if "review" in low:
        return "reviewer"
    return "check"


def builders_own(task, by, f):
    """time-split: a fail line of the builder itself (its Deputy, Task Manager, Worker, or the --builder name) is no bounce."""
    w, t = by.strip().lower(), task.lower()
    bs = set(x.strip().lower() for x in (field_of(f, "builder") or "").split(",") if x.strip())
    return w in bs or any(w.startswith(t + x) for x in (" task manager", " deputy", " worker"))


def record_bounce(root, task, source, head="", by=None):
    """time-split: add 1 to the source in the todo line's " | bsplit" field, at most once per source and head commit
    (" | bheads <source>@<sha>,..."); False when nothing was added (no todo line, a repeat at the head, the builder's own line)."""
    todo = Todo(root)
    f = todo.fields(task)
    if f is None:
        return False
    if by is not None and builders_own(task, by, f):
        return False
    hi = field_index(f, "bheads")
    seen = f[hi][len("bheads "):].split(",") if hi >= 0 else []
    key = "%s@%s" % (source, head)
    if head and key in seen:
        return False
    if head:
        seen = [x for x in seen if not x.startswith(source + "@")] + [key]
        if hi >= 0:
            f[hi] = "bheads " + ",".join(seen)
        else:
            f.append("bheads " + ",".join(seen))
    at = field_index(f, "bsplit")
    counts = {}
    if at >= 0:
        for pair in f[at][len("bsplit "):].split(","):
            k, _, v = pair.partition("=")
            if k and v.isdigit():
                counts[k] = counts.get(k, 0) + int(v)
    counts[source] = counts.get(source, 0) + 1
    text = "bsplit " + ",".join("%s=%d" % (k, counts[k]) for k in BOUNCE_SOURCES if counts.get(k))
    if at >= 0:
        f[at] = text
    else:
        f.append(text)
    todo.set(task, f)
    return True


def try_bounce(root, task, source, head="", by=None):
    """The hooks (check fail, gate refusal): a write error never changes the result; one stderr line says it."""
    try:
        record_bounce(root, task, source, head, by)
    except Exception as e:
        sys.stderr.write("note: bounce not recorded for %s: %s\n" % (task, " ".join(str(e).split())))


def cmd_todo_bounce(ctx, a):
    if len(a) != 3 or a[1] != "--by":
        raise Refuse("todo bounce: usage: todo bounce \"<task>\" --by <%s>" % "|".join(BOUNCE_SOURCES))
    task, source = a[0], a[2]
    if source not in BOUNCE_SOURCES:
        raise Refuse("todo bounce: --by is one of: %s (got: %s)" % (" ".join(BOUNCE_SOURCES), source))
    need_line(Todo(ctx["root"]), task)
    record_bounce(ctx["root"], task, source)
    print("todo bounce: %s (by %s)" % (task, source))


PATHLIKE = re.compile(r"^(?:~?/)?(?:[\w.@+-]+/)*[\w.@+-]+\.[A-Za-z][A-Za-z0-9]{0,4}$")
TEST_BASE = re.compile(r"(?i)^test_[\w.@+-]*\.\w+$|_test\.\w+$|\.(?:test|spec)\.\w+$")
TEST_DIRS = ("tests", "test", "__tests__")
RUNNERS = ("run2.py", "conftest.py", "__init__.py")
NOT_CODE = ("md", "txt", "log", "out", "json", "csv", "rst", "html")
TEST_MODULE = re.compile(r"(?i)^test_\w+$|^\w+_test$")
DOTTED = re.compile(r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+$")


def is_test_path(path):
    """A path is a test file by its own name: test_*.x, *_test.x, *.test.x, *.spec.x, or inside a tests/, test/ or __tests__/
    folder; a doc or data extension (md, txt, ...) never is. rules/tests.md, agent-test-run.sh, spec-page.md are not."""
    parts = path.split("/")
    if parts[-1].rsplit(".", 1)[-1].lower() in NOT_CODE:
        return False
    if parts[-1] in RUNNERS:
        return False
    return bool(TEST_BASE.search(parts[-1])) or any(d in TEST_DIRS for d in parts[:-1])


def test_name_paths(word):
    """(name as typed, the paths it can mean, explicit) for a word shaped like a test file name, else None. explicit = a
    path with a folder (a typo there is refused); a bare file name, a run2 module name and a dotted name (module.Class,
    tests.test_x) are soft: when they name no real file they are ignored as plain words. name:line and pytest node ids
    (file::Class::test) lose their tail."""
    w = word.strip("()[]{}\"'`,;").rstrip(":.")
    w = re.sub(r"::.*$", "", w)
    w = re.sub(r"(?::\d+)+$", "", w)
    if PATHLIKE.match(w):
        if not is_test_path(w) and not TEST_BASE.search(w):
            return None
        if "/" in w:
            return (w, [w], True) if is_test_path(w) else None
        return (w, [w, "tests/" + w], False) if TEST_BASE.search(w) and w.rsplit(".", 1)[-1].lower() not in NOT_CODE else None
    if TEST_MODULE.match(w):
        return w, ["tests/%s.py" % w, "test/%s.py" % w, "%s.py" % w], False
    if DOTTED.match(w):
        parts = w.split(".")
        if any(re.match(r"(?i)^tests?$|^test_|_test$", part) for part in parts):
            paths = ["/".join(parts[:n]) + ".py" for n in range(len(parts), 0, -1)]
            return w, paths + ["tests/" + x for x in paths if not x.startswith("tests/")], False
    return None


def test_files(text, folders):
    """(found, missing): the test file names in a text, in order, once each; found = the file exists (absolute, home-relative,
    or under one of the folders), missing = an explicit path that is a test file by its name but does not exist. Soft names
    (method names, module.Class, plain words) that name no real file are ignored."""
    found, missing, seen = [], [], set()
    for word in re.split(r"[\s,;|]+", text):
        got = test_name_paths(word)
        if not got or got[0] in seen:
            continue
        seen.add(got[0])
        name, paths, explicit = got
        ok = False
        for path in paths:
            path = os.path.expanduser(path)
            if os.path.isfile(path) if os.path.isabs(path) else any(os.path.isfile(os.path.join(f, path)) for f in folders if f):
                ok = True
                break
        if ok:
            found.append(name)
        elif explicit:
            missing.append(name)
    return found, missing


def test_file_names(text, folders=()):
    """The existing test file names in a text (test_files)."""
    return test_files(text, list(folders))[0]


def tests_file_names(path, folders=()):
    """The names listed in a --tests-file, or a refusal text."""
    try:
        with open(os.path.expanduser(path), errors="replace") as fh:
            found, missing = test_files(fh.read(), folders)
    except OSError:
        return None, "check: --tests-file %s cannot be read" % path
    if missing:
        return None, "check: --tests-file %s names test files that do not exist: %s" % (path, " ".join(missing))
    if not found:
        return None, "check: --tests-file %s names no test file" % path
    return found, ""


RED_LEAD = r"(?:^|[\s(,;|\"'\[])"
RED_CAND = re.compile(r"(?i)" + RED_LEAD + r"red(?:-run)?(?:\s+at)?[\s:]+([^\s\"'\])]+)")
NO_RED = re.compile(r"(?i)" + RED_LEAD + r"no-red:(.*)")


def red_token_ok(folder, tok):
    """A red token is a real commit of this repo (7-40 hex) or an existing file (absolute, ~/, ./, ../ or relative to the folder)."""
    tok = tok.rstrip(":,;.")
    if re.fullmatch(r"[0-9a-fA-F]{7,40}", tok) and git_line(folder, "rev-parse", "--verify", "-q", tok.lower() + "^{commit}"):
        return True
    path = os.path.expanduser(tok)
    return os.path.isfile(path if os.path.isabs(path) else os.path.join(folder, path))


def red_proof_missing(folder, block, verdict, evidence):
    """examples-red-proof: an EXAMPLES TEST pass names a red run (red <sha> of this repo, red-run <path> of a file that
    exists) or says no-red: <why> (5 non-space characters). Filed lines are never re-checked."""
    if block != "EXAMPLES TEST" or verdict != "pass":
        return None
    if any(red_token_ok(folder, m.group(1)) for m in RED_CAND.finditer(evidence)):
        return None
    for m in NO_RED.finditer(evidence):
        if len(re.sub(r"\s", "", m.group(1).rstrip("\"')]"))) >= 5:
            return None
    return ("check: an EXAMPLES TEST pass needs proof of a red run in --evidence: \"red <sha>: N failed\" "
            "(a commit of this repo where the new tests failed) or \"red-run <path>\" (an existing saved result file); "
            "a guard test that was already green: \"no-red: <why>\"")


def cmd_check(ctx, a):
    if len(a) < 3:
        raise Refuse("check: usage: check \"<task>\" \"<BLOCK>\" pass|fail --by <who> --evidence \"<text>\"")
    task, block, verdict, rest = a[0], a[1], a[2], a[3:]
    if not task.strip() or bad_text(task):
        raise Refuse("check: the task name is empty or holds \" | \" or a line break")
    if block not in block_names() + [SIGN, BATCH_REVIEW] + net_names():
        raise Refuse("check: unknown block: %s" % block)
    if verdict not in ("pass", "fail"):
        raise Refuse("check: the result is pass or fail (got: %s)" % verdict)
    opts, i = {}, 0
    while i < len(rest):
        if rest[i] in ("--by", "--evidence", "--owner-quote", "--means", "--question", "--time", "--commit", "--relayed-from", "--tests-file") and i + 1 < len(rest):
            opts[rest[i]] = rest[i + 1]
            i += 2
        else:
            raise Refuse("check: unknown or incomplete option: %s" % rest[i])
    related = block == "RELATED TESTS" and verdict == "pass"
    if "--tests-file" in opts and not related:
        raise Refuse("check: --tests-file belongs to a RELATED TESTS pass only")
    if related and NO_RELATED.match(opts.get("--evidence", "")) and "--tests-file" not in opts:
        pass              # hub-gate: "no related test: <why>"; the gate takes it for a docs-only change only, never for code
    elif related:       # related-tests-names: the line names the test files that ran, in the evidence or in a list file
        listed = opts.get("--tests-file")
        folders = [ctx["state"], ctx["root"], os.getcwd()]
        if listed:
            _, why = tests_file_names(listed, folders)
            if why:
                raise Refuse(why)
            opts["--evidence"] = (opts.get("--evidence", "").strip() + " | " if opts.get("--evidence", "").strip() else "") \
                + "tests list: " + listed
        elif test_files(opts.get("--evidence", ""), folders)[1]:
            raise Refuse("check: a RELATED TESTS pass names test files that do not exist: %s"
                         % " ".join(test_files(opts.get("--evidence", ""), folders)[1]))
        elif not test_files(opts.get("--evidence", ""), folders)[0]:
            raise Refuse("check: a RELATED TESTS pass names the test files that ran: put their names in --evidence "
                         "(agent-test-run.sh prints a TEST FILES line to paste) or give --tests-file <list file>; a count alone is refused")
    sign_pass = block == SIGN and verdict == "pass"
    if sign_pass:
        if not opts.get("--owner-quote", "").strip():
            raise Refuse("check: an OWNER SIGN pass needs --owner-quote \"<the owner's words>\" and --means")
        q, m, x = approval_values("check", opts.get("--owner-quote"), opts.get("--means"), opts.get("--question"))
        relayed = relay_value("check", opts.get("--relayed-from"))
        opts["--evidence"] = "owner order verified: %s | means: %s%s%s | typed: %s" % (
            q, m, " | question: " + x if x else "", " | relayed from: " + relayed if relayed else "", "@TYPED@")
    elif "--time" in opts:
        raise Refuse("check: --time belongs to an OWNER SIGN pass only")
    elif "--owner-quote" in opts:
        raise Refuse("check: --owner-quote belongs to an OWNER SIGN pass only")
    elif "--means" in opts or "--question" in opts or "--relayed-from" in opts:
        raise Refuse("check: --means, --question and --relayed-from belong to an OWNER SIGN pass only")
    for k in ("--by", "--evidence"):
        v = opts.get(k, "")
        if not v.strip():
            raise Refuse("check: %s is needed" % k)
        if "\n" in v or "\r" in v:
            raise Refuse("check: %s must not hold a line break" % k)
    if " | " in opts["--by"]:
        raise Refuse("check: --by must not hold \" | \"")
    miss = red_proof_missing(ctx["state"], block, verdict, opts["--evidence"])
    if miss:
        raise Refuse(miss)
    sha = commit_of(ctx["state"], opts.get("--commit"))      # a bad --commit refuses before the claim is made
    if sign_pass:
        typed = verify_owner(ctx, opts["--owner-quote"].strip(), opts.get("--time"),
                             "check: owner order not verified, nothing written: ", (opts.get("--question") or "").strip() or None,
                             relay_value("check", opts.get("--relayed-from")))
        if not x and verify_owner.canon and " | " not in verify_owner.canon:          # owner-order-multi: the evidence shows the item text the verify found
            x = verify_owner.canon
            opts["--evidence"] = opts["--evidence"].replace(" | typed: @TYPED@", " | question: %s | typed: @TYPED@" % x)
        claim_approval(ctx, "check: ", "check OWNER SIGN", task, q, typed, m, x)     # claim first: a refusal writes nothing
        opts["--evidence"] = opts["--evidence"].replace("@TYPED@", typed or "-")
        if getattr(verify_owner, "by_ceo", False):
            opts["--evidence"] += " | " + CEO_NOTE
    import agent_state
    at = " | at %s" % sha if sha else ""
    text = "CHECK %s %s: %s | by %s%s | %s" % (task, block, verdict, opts["--by"].strip(), at, opts["--evidence"].strip())
    saved = sys.stdout
    sys.stdout = open(os.devnull, "w")
    try:
        agent_state.add(ctx["state"], ctx["now"], [text], True)
    except Exception as e:
        sys.stdout = saved
        raise Refuse("check: %s" % e)
    finally:
        sys.stdout = saved
    if verdict == "fail":        # time-split: a fail line is a bounce by the role it names, once per source and head
        try_bounce(ctx["root"], task, bounce_source(opts["--by"]), sha, opts["--by"])
    print("check: %s %s %s (by %s)" % (task, block, verdict, opts["--by"].strip()))


# -- gate

def read_results(paths, task, since="", until="", where=None):
    """block -> (verdict, who, evidence, at, date): the newest CHECK line of the task wins (the date at the end
    of the line; same minute: a fail wins; then the later file in paths, then the later line). A line dated
    before the day `since` (the todo line's opened date) is ignored only when it names no commit (or is the owner's
    sign); a line with `at <sha>` is judged by the git history in the gate. A line dated after `until` is ignored.
    gate-two-repo: `where(sha)` -> "on" (a commit of the gated branch) | "known" (a commit of this repo, not of the
    branch) | "unknown" (no commit here: the line of another repo of the same task). A line on the branch, a line with
    no commit, and a fail at a known commit beat the other lines of the block (a pass off the branch, any line at an
    unknown commit); those only stand when the block has nothing else, so the gate still says why it refuses."""
    best, off = {}, {}
    for n, path in enumerate(paths):
        read_results_file(path, task, best, n, since, until, where, off)
    out = dict((b, v[4:]) for b, v in off.items())
    out.update((b, v[4:]) for b, v in best.items())
    return out


def read_results_file(path, task, best, n=0, since="", until="", where=None, off=None):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().split("\n")
    except IOError:
        return best
    head = "CHECK %s " % task
    names = block_names() + [SIGN, BATCH_REVIEW] + net_names()
    for i, l in enumerate(lines):
        l = l.lstrip()                      # a REPORT carries its CHECK lines indented
        if not l.startswith(head):
            continue
        rest = l[len(head):]
        m = re.match(r"(.+?): (pass|fail) \| by (.*)$", rest)
        if m and m.group(1) in names:
            parts = m.group(3).split(" | ")
            who = parts[0].strip()
            at = ""
            if len(parts) >= 3 and re.match(r"at [0-9a-f]{7,40}$", parts[1].strip()):
                at = parts[1].strip()[3:]
                parts = [parts[0]] + parts[2:]
            if len(parts) >= 3:
                ev, date = " | ".join(parts[1:-1]), parts[-1].strip()
            else:
                ev, date = " | ".join(parts[1:]), ""
            # G9: a line before this task instance opened is ignored by time only when it names no commit (or is the
            # owner's sign); a line with `at <sha>` is judged by the git history in the gate (on_branch, at_head), so a
            # restart or a re-opened todo line keeps the valid checks of the same code (owner 2026-11-27)
            if since and date and date < since and (not at or m.group(1) == SIGN):
                continue
            if until and date > until:      # G6: a line dated in the future is ignored
                continue
            key = (date, m.group(2) == "fail", n, i)
            into = best
            if where is not None and off is not None and at:
                w = where(at)
                if w != "on" and not (w == "known" and m.group(2) == "fail"):
                    into = off
            old = into.get(m.group(1))
            if old is None or key >= old[:4]:
                into[m.group(1)] = key + (m.group(2), who, ev.strip(), at, date)
    return best


def cmd_gather(ctx, a):
    if not a or not a[0].strip():
        raise Refuse("checks gather: usage: checks gather \"<task>\" --dir <path>", 2)
    task, rest = a[0], a[1:]
    if len(rest) != 2 or rest[0] != "--dir":
        raise Refuse("checks gather: usage: checks gather \"<task>\" --dir <path>", 2)
    print("checks gather: %s %d lines" % (task, gather_lines(ctx, task, rest[1])))


def gather_lines(ctx, task, folder):
    """Append the task's CHECK lines of <folder>/agent_state.txt to the main repo's (lines there are skipped)."""
    try:
        with open(os.path.join(folder, "agent_state.txt"), encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except IOError:
        text = ""
    return file_lines(ctx, task, text)


def file_lines(ctx, task, text):
    """The one filing path of gather and pull: the task's CHECK lines of <text>, those not yet in the main
    repo's agent_state.txt appended. Returns how many were appended."""
    dst = os.path.join(ctx["root"], "agent_state.txt")
    head = "CHECK %s " % task
    mine = [l for l in text.split("\n") if l.startswith(head)]
    try:
        with open(dst, encoding="utf-8", errors="replace") as fh:
            have = set(fh.read().split("\n"))
    except IOError:
        have = set()
    new = []
    for l in mine:
        if l not in have and l not in new:
            new.append(l)
    if new:
        with open(dst, "a", encoding="utf-8") as fh:
            try:
                if os.path.getsize(dst) > 0:
                    with open(dst, "rb") as rb:
                        rb.seek(-1, 2)
                        if rb.read(1) != b"\n":
                            fh.write("\n")
            except OSError:
                pass
            fh.write("\n".join(new) + "\n")
    return len(new)


def sh_quote(v):
    return "'" + str(v).replace("'", "'\\''") + "'"


def orca_json(args, timeout=60):
    """(ok, result dict or error text) of one `orca ... --json` call."""
    try:
        p = subprocess.run(["orca"] + args + ["--json"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, universal_newlines=True, timeout=timeout)
    except OSError:
        raise Refuse("checks pull: orca was not found on this machine")
    except subprocess.SubprocessError:
        return False, "orca did not answer in %d s" % timeout
    try:
        d = json.loads(p.stdout)
    except ValueError:
        d = None
    if p.returncode != 0 or not isinstance(d, dict) or d.get("ok") is False:
        err = (d or {}).get("error") if isinstance(d, dict) else None
        why = (err.get("message") or err.get("code")) if isinstance(err, dict) else err
        return False, " ".join(str(why or p.stderr or "exit %d" % p.returncode).split())[:200]
    res = d.get("result")
    return True, res if isinstance(res, dict) else {}


def remote_state_text(env, folder, task):
    """The task's CHECK lines of <folder>/agent_state.txt on the connected machine <env>, read through orca (a
    shell terminal in that folder; never ssh). Refuses with one line."""
    import base64
    import uuid
    ok, res = orca_json(["environment", "list"], 30)
    names = [str(r.get("name")) for r in (res.get("environments") or []) if isinstance(r, dict)] if ok else []
    if env not in names:
        raise Refuse("checks pull: no such machine: %s" % env)
    ok, res = orca_json(["terminal", "create", "--environment", env, "--worktree", "path:" + folder], 60)
    term = res.get("terminal") if ok else None
    handle = ((term.get("handle") if isinstance(term, dict) else None) or res.get("handle")) if ok else None
    if not handle:
        raise Refuse("checks pull: %s: cannot open a shell in %s (%s)" % (env, folder, res if not ok else "no handle"))
    tok = uuid.uuid4().hex[:8]
    # the file is cut into lines the way Python's open() does (\r\n and a lone \r end a line: tr), a NUL anywhere
    # refuses the pull, only the candidate lines of the task travel
    cmd = ("export LC_ALL=C; T=%s; P=PULL; F=%s/agent_state.txt; "
           "if [ ! -r \"$F\" ]; then echo \"$P $T NOFILE\"; "
           "elif [ \"$(tr -d '\\000' <\"$F\" | wc -c)\" -ne \"$(wc -c <\"$F\")\" ]; then echo \"$P $T NUL\"; "
           "else tr '\\r' '\\n' <\"$F\" | LC_ALL=C PT=%s awk 'index($0,ENVIRON[\"PT\"])==1' "
           "| base64 | tr -d '\\n' | fold -w 56 | awk -v t=$T -v p=$P '{print p\" \"t\" \"NR\" \"$0}END{print p\" \"t\" END \"NR}'; fi"
           ) % (tok, sh_quote(folder.rstrip("/") or "/"), sh_quote("CHECK %s " % task))
    chunks, total, nofile, nul = {}, None, False, False
    try:
        ok, res = orca_json(["terminal", "send", "--environment", env, "--terminal", handle, "--text", cmd, "--enter"], 60)
        if not ok:
            raise Refuse("checks pull: %s: the machine did not take the command (%s)" % (env, res))
        try:
            wait = float(os.environ.get("AGENT_PULL_WAIT_S") or 60)
        except ValueError:
            wait = 60.0
        end = time.time() + wait
        while True:
            ok, res = orca_json(["terminal", "read", "--environment", env, "--terminal", handle, "--limit", "3000"], 60)
            term = res.get("terminal") if ok else None
            tail = term.get("tail") if isinstance(term, dict) else None
            for line in tail if isinstance(tail, list) else []:
                line = str(line).strip()
                m = re.match(r"PULL %s (\d+) ([A-Za-z0-9+/=]+)$" % tok, line)
                if m:
                    chunks[int(m.group(1))] = m.group(2)
                    continue
                m = re.match(r"PULL %s END (\d+)$" % tok, line)
                if m:
                    total = int(m.group(1))
                elif line == "PULL %s NOFILE" % tok:
                    nofile = True
                elif line == "PULL %s NUL" % tok:
                    nul = True
            if nofile or nul or total is not None:
                break
            if time.time() >= end:
                raise Refuse("checks pull: %s: no answer in %d s" % (env, wait))
            time.sleep(0.5)
    finally:
        orca_json(["terminal", "close", "--environment", env, "--terminal", handle], 30)
    if nofile:
        raise Refuse("checks pull: %s: no agent_state.txt in %s" % (env, folder))
    if nul:
        raise Refuse("checks pull: NUL byte in %s/agent_state.txt on %s, not pulled" % (folder, env))
    bad = "checks pull: %s: incomplete answer, try again" % env
    if sorted(chunks) != list(range(1, total + 1)) or any(len(chunks[i]) != 56 for i in range(1, total)):
        raise Refuse(bad)
    try:
        raw = base64.b64decode("".join(chunks[i] for i in range(1, total + 1)), validate=True)
    except ValueError:
        raise Refuse(bad)
    text = raw.decode("utf-8", "replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def cmd_pull(ctx, a):
    use = "checks pull: usage: checks pull \"<task>\" --environment <machine> --dir <path on that machine>"
    if not a or not a[0].strip() or len(a) != 5:
        raise Refuse(use, 2)
    task, rest = a[0], a[1:]
    opts = dict(zip(rest[0::2], rest[1::2]))
    if set(opts) != {"--environment", "--dir"} or not opts["--environment"] or not opts["--dir"]:
        raise Refuse(use, 2)
    import agent_guard
    if not re.fullmatch(agent_guard.NAME, task):
        raise Refuse("checks pull: the task name %r does not match %s" % (task, agent_guard.NAME))
    if any(not 0x20 <= ord(c) <= 0x7e for c in opts["--dir"]):
        raise Refuse("checks pull: --dir holds a character that is not printable ASCII")
    text = remote_state_text(opts["--environment"], opts["--dir"], task)
    if not any(l.startswith("CHECK %s " % task) for l in text.split("\n")):
        raise Refuse("checks pull: %s: no CHECK lines for %s in %s/agent_state.txt" % (opts["--environment"], task, opts["--dir"]))
    print("checks pull: %s %d lines" % (task, file_lines(ctx, task, text)))


DESIGN_FETCH_WORDS = {
    "NOFOLDER": "no such folder %(dir)s",
    "NOORIGIN": "cannot reach origin",
    "NOBRANCH": "origin has no branch %(t)s",
    "CHECKEDOUT": "local branch %(t)s is checked out in a worktree, not deleted",
    "REVLIST": "cannot compare local branch %(t)s with origin/%(t)s, not deleted",
    "AHEAD": "local branch %(t)s has commits not on origin/%(t)s, not deleted",
}


def design_fetch_script(task, folder, tok):
    """The shell text that does the work on the machine (here, or in an orca terminal there); it prints one line
    `DF<tok> <CODE>`."""
    t = sh_quote(task)
    return ("export LC_ALL=C; K=DF%s; T=%s; "
            "if ! cd %s 2>/dev/null; then echo \"${K} NOFOLDER\"; "
            "elif git ls-remote --exit-code --heads origin \"refs/heads/${T}\" >/dev/null 2>&1; [ $? -eq 2 ]; then echo \"${K} NOBRANCH\"; "
            "elif ! git fetch -q origin \"+refs/heads/${T}:refs/remotes/origin/${T}\" >/dev/null 2>&1; then echo \"${K} NOORIGIN\"; "
            "elif ! git show-ref -q --verify \"refs/heads/${T}\"; then echo \"${K} FETCHED\"; "
            "elif git worktree list --porcelain | grep -qx \"branch refs/heads/${T}\"; then echo \"${K} CHECKEDOUT\"; "
            "elif ! N=$(git rev-list \"refs/remotes/origin/${T}..refs/heads/${T}\" 2>/dev/null); then echo \"${K} REVLIST\"; "
            "elif [ -n \"${N}\" ]; then echo \"${K} AHEAD\"; "
            "elif git branch -D \"${T}\" >/dev/null 2>&1; then echo \"${K} DELETED\"; "
            "else echo \"${K} AHEAD\"; fi") % (tok, t, sh_quote(folder))


def design_fetch_run(env, folder, task, tok):
    """The code word of design_fetch_script, run here (env empty) or on the connected machine <env> through orca."""
    script = design_fetch_script(task, folder, tok)
    if not env:
        r = subprocess.run(["sh", "-c", script], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, universal_newlines=True)
        lines = r.stdout.split("\n")
    else:
        ok, res = orca_json(["environment", "list"], 30)
        names = [str(r.get("name")) for r in (res.get("environments") or []) if isinstance(r, dict)] if ok else []
        if env not in names:
            raise Refuse("design fetch: no such machine: %s" % env)
        ok, res = orca_json(["terminal", "create", "--environment", env, "--worktree", "path:" + folder], 60)
        term = res.get("terminal") if ok else None
        handle = ((term.get("handle") if isinstance(term, dict) else None) or res.get("handle")) if ok else None
        if not handle:
            raise Refuse("design fetch: %s: cannot open a shell in %s (%s)" % (env, folder, res if not ok else "no handle"))
        lines = []
        try:
            ok, res = orca_json(["terminal", "send", "--environment", env, "--terminal", handle, "--text", "sh -c " + sh_quote(script), "--enter"], 60)
            if not ok:
                raise Refuse("design fetch: %s: the machine did not take the command (%s)" % (env, res))
            try:
                wait = float(os.environ.get("AGENT_PULL_WAIT_S") or 60)
            except ValueError:
                wait = 60.0
            end = time.time() + wait
            while True:
                ok, res = orca_json(["terminal", "read", "--environment", env, "--terminal", handle, "--limit", "3000"], 60)
                term = res.get("terminal") if ok else None
                tail = term.get("tail") if isinstance(term, dict) else None
                lines = [str(x).strip() for x in tail] if isinstance(tail, list) else []
                if any(re.match(r"DF%s [A-Z]+$" % tok, l) for l in lines):
                    break
                if time.time() >= end:
                    raise Refuse("design fetch: %s: no answer in %d s" % (env, wait))
                time.sleep(0.5)
        finally:
            orca_json(["terminal", "close", "--environment", env, "--terminal", handle], 30)
    for l in lines:
        m = re.match(r"DF%s ([A-Z]+)$" % tok, l.strip())
        if m:
            return m.group(1)
    raise Refuse("design fetch: no answer from the shell")


def cmd_design_fetch(ctx, a):
    use = "design fetch: usage: design fetch \"<task>\" [--environment <machine> --dir <main repo path on that machine>]"
    if not a or not a[0].strip():
        raise Refuse(use, 2)
    task, rest = a[0], a[1:]
    opts = dict(zip(rest[0::2], rest[1::2]))
    if len(rest) % 2 or not set(opts) <= {"--environment", "--dir"} or len(opts) != len(rest) // 2:
        raise Refuse(use, 2)
    env = opts.get("--environment", "")
    if env and not opts.get("--dir"):
        raise Refuse("design fetch: --environment needs --dir (the main repo path on that machine)", 2)
    folder = opts.get("--dir") or ctx["root"]
    import agent_guard
    import uuid
    if not re.fullmatch(agent_guard.NAME, task):
        raise Refuse("design fetch: the task name %r does not match %s" % (task, agent_guard.NAME))
    if any(not 0x20 <= ord(c) <= 0x7e for c in folder):
        raise Refuse("design fetch: --dir holds a character that is not printable ASCII")
    code = design_fetch_run(env, folder, task, uuid.uuid4().hex[:8])
    if code in DESIGN_FETCH_WORDS:
        raise Refuse("design fetch: %s: %s" % (task, DESIGN_FETCH_WORDS[code] % {"t": task, "dir": folder}))
    where = " on %s" % env if env else ""
    print("design fetch: %s fetched%s%s" % (task, where, ", local branch %s deleted" % task if code == "DELETED" else ""))
    print("orca worktree create%s --name %s --branch %s --repo %s --base-branch origin/%s --no-parent --json"
          % (" --environment " + env if env else "", task, task, sh_quote("path:" + folder), task))


def launch_builders(path, task):
    out = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().split("\n")
    except IOError:
        return out
    for l in lines:
        if not l.startswith("LAUNCH "):
            continue
        head, sep, rest = l[7:].partition(": ")
        parts = rest.split(" | ")
        if not sep or len(parts) < 3:
            continue
        kind = parts[0]
        t = parts[1][5:] if parts[1].startswith("task ") else parts[1]
        if t == task and (re.match(r"worker \d+$", kind) or kind in ("tm-pane", "deputy")):
            out.append(parts[2].strip())
    return out


def tool_blocks(dirpath, base):
    """(blocks, sign) of `agent-level.sh check --base <base> --json` run in dirpath."""
    script = os.path.join(HERE, "agent-level.sh")
    try:
        env = dict(os.environ)
        env.pop("CLAUDE_PROJECT_DIR", None)   # --dir decides, not a hook's or the watch's folder
        p = subprocess.run([script, "check", "--base", base, "--json"], cwd=dirpath, env=env, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, universal_newlines=True, stdin=subprocess.DEVNULL)
    except OSError as e:
        raise Refuse("checks gate: cannot run agent-level.sh: %s" % e, 2)
    if p.returncode != 0:
        why = " ".join(p.stderr.split()) or "exit %d" % p.returncode
        raise Refuse("checks gate: agent-level.sh check failed: %s" % why[:300], 2)
    try:
        d = json.loads(p.stdout)
        blocks = [b for b in d.get("blocks", [])]
        sign = d.get("sign") or []
        return blocks, bool(sign)
    except ValueError:
        pass
    for l in p.stdout.splitlines():   # the text form, when --json is not there yet
        if l.startswith("BLOCKS: "):
            blocks = [b.strip() for b in l[8:].split(",") if b.strip()]
            return blocks, SIGN in blocks
    raise Refuse("checks gate: agent-level.sh printed no BLOCKS", 2)


def git_out(d, *args):
    p = subprocess.run(["git", "-C", d] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       universal_newlines=True, stdin=subprocess.DEVNULL)
    return p.returncode, p.stdout


def tree_refusal(d):
    """A refusal text when d holds changes (tracked, or untracked and not ignored) other than agent_*.txt files."""
    code, out = git_out(d, "status", "--porcelain", "-z", "-uall")
    if code != 0:
        raise Refuse("checks gate: git status failed in %s" % d, 2)
    parts = out.split("\0")
    i = 0
    while i < len(parts):
        e = parts[i]
        i += 1
        if len(e) < 4:
            continue
        paths = [e[3:]]
        if e[0] in "RC" and i < len(parts):   # a rename lists the old path next
            paths.append(parts[i])
            i += 1
        for pth in paths:
            base = os.path.basename(pth)
            if not (base.startswith("agent_") and base.endswith(".txt")):
                return "uncommitted changes in %s (commit and push them, or drop them)" % d
    return None


def upstream_of(d):
    """(upstream name, upstream sha, HEAD sha), or None when the branch has no upstream."""
    code, name = git_out(d, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if code != 0:
        return None
    c1, up = git_out(d, "rev-parse", "@{u}")
    c2, head = git_out(d, "rev-parse", "HEAD")
    if c1 != 0 or c2 != 0:
        return None
    return name.strip(), up.strip(), head.strip()


def parse_sign(evidence):
    """owner order verified: <Q> | means: <M>[ | question: <X>] | typed: <minute or -> -> (Q, M, X, typed) or None."""
    pre = "owner order verified: "
    if not evidence.startswith(pre):
        return None
    parts = evidence[len(pre):].split(" | ")
    quote, means, question, typed, relayed, leader = parts[0].strip(), None, None, "", None, None
    by_ceo = False
    for p in parts[1:]:
        if p.strip() == CEO_NOTE:
            by_ceo = True
        if p.startswith("means: "):
            means = p[7:].strip()
        elif p.startswith("question: "):
            question = p[10:].strip()
        elif p.startswith("relayed from: "):
            relayed = p[14:].strip()
        elif p.startswith("relayed by Leader: "):
            leader = p[19:].strip()
        elif p.startswith("typed: "):
            typed = p[7:].strip()
    if not quote or not means:
        return None
    return quote, means, question or None, "" if typed == "-" else typed, relayed or None, leader or None, by_ceo


def stored_sign_claim(ctx, task, quote, means, typed):
    """transcript-retention: the claim the plugin stored when it verified this OWNER SIGN (agent_owner_claims.json, in
    the git common dir). It carries the quote and the typed minute, so the gate never needs the transcript days later
    (Claude Code deletes transcripts after cleanupPeriodDays). Records stored before the quote was kept do not match."""
    gd = common_dir(ctx["root"])
    data = load_json(os.path.join(gd, "agent_owner_claims.json")) if gd else {}
    import agent_owner_order as oo
    norm = oo.normalise
    for raw in (data.values() if isinstance(data, dict) else ()):
        held = raw.get("claims") if isinstance(raw, dict) and isinstance(raw.get("claims"), list) else [raw]
        for c in held:
            if (isinstance(c, dict) and c.get("command") == "check OWNER SIGN" and c.get("block") == ""
                    and c.get("task") == norm(task) and c.get("means") == norm(means)
                    and c.get("quote") == norm(quote) and (c.get("typed") or "") == (typed or "")):
                return True
    return False


def sign_believed(ctx, evidence, task=None):
    """An OWNER SIGN pass counts only with the means in its evidence and either the claim the plugin stored when it
    verified the quote (transcript-retention: no transcript needed) or, for an older record, the quote that verify
    accepts again now, at the typed minute and with the question (section 53 A7)."""
    got = parse_sign(evidence)
    if not got:
        return False
    quote, _, question, typed, relayed, leader = got[:6]
    if leader:
        return False                  # it came through the removed Leader relay: no approval, stored claim or not
    if task and stored_sign_claim(ctx, task, quote, got[1], typed):
        return True
    ok_time = re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d$", typed)
    try:
        verify_owner(ctx, quote, typed if ok_time else None, "", question, relayed)
    except Refuse:
        return False
    return True


def relayed_removals(ctx, task):
    """The blocks whose stored removal came through the removed Leader relay: such a removal does not count."""
    gd = common_dir(ctx["root"])
    ent = load_json(os.path.join(gd, "agent_owner_words.json")).get(task) if gd else None
    skip = ent.get("skip") if isinstance(ent, dict) else None
    if not isinstance(skip, dict):
        return set()
    return set(b for b, rec in skip.items() if isinstance(rec, dict) and rec.get("relayed_by_leader"))


def print_owner_words(ctx, task, d, opts, f):
    """A8: one OWNER WORDS line per stored approval of the task, before any GATE line."""
    def line(label, quote, typed, means, question, relayed=None, leader=None, by_ceo=False):
        text = 'OWNER WORDS %s: "%s" (typed %s) read as: %s' % (label, quote, typed or "-", means)
        if question:
            text += ' | question: "%s"' % question
        if relayed:
            text += ' | relayed from %s' % relayed
        if leader:
            text += ' | relayed by Leader: %s' % leader
        if by_ceo:
            text += " | " + CEO_NOTE
        print(text)
    gd = common_dir(ctx["root"])
    ent = load_json(os.path.join(gd, "agent_owner_words.json")).get(task) if gd else None
    if isinstance(ent, dict):
        rec = ent.get("publish")
        if isinstance(rec, dict) and rec.get("quote") and rec.get("means"):
            line("publish", rec["quote"], rec.get("typed"), rec["means"], rec.get("question"), rec.get("relayed_from"), rec.get("relayed_by_leader"), bool(rec.get("by_ceo")))
        skip = ent.get("skip") if isinstance(ent.get("skip"), dict) else {}
        for block in sorted(skip, key=order_key):
            rec = skip[block]
            if isinstance(rec, dict) and rec.get("quote") and rec.get("means"):
                line("skip " + block, rec["quote"], rec.get("typed"), rec["means"], rec.get("question"), rec.get("relayed_from"), rec.get("relayed_by_leader"), bool(rec.get("by_ceo")))
    paths = [os.path.join(d, "agent_state.txt"), os.path.join(ctx["root"], "agent_state.txt")]
    if opts.get("--results"):
        paths.append(opts["--results"])
    opened = (field_of(f, "opened") or "") if f is not None else ""
    r = read_results(paths, task, opened, soon(ctx["now"])).get(SIGN)
    got = parse_sign(r[2]) if r and r[0] == "pass" else None
    if got:
        line(SIGN, got[0], got[3], got[1], got[2], got[4], got[5], got[6])


def git_line(d, *args):
    try:
        r = subprocess.run(["git", "-C", d] + list(args), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           timeout=30)
        return r.stdout.decode(errors="replace").strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def production_branch(root):
    """One function for everyone: agent_conf.production_branch (F13)."""
    import agent_conf
    return agent_conf.production_branch(root)


def main_checkout_branch(d):
    """The branch the main checkout (first worktree of d's repo) is on; "" when detached or unreadable."""
    for l in git_line(d, "worktree", "list", "--porcelain").splitlines():
        if l.startswith("branch refs/heads/"):
            return l[len("branch refs/heads/"):]
        if l == "" or l in ("detached", "bare"):
            break
    return ""


def hub_managed(root, d):
    """hub-repo-mode: (name, main checkout) of the managed repo of the hub ROOT that the folder D belongs to, else None.
    A root with no managed_repos= (every non-hub repo) is always None."""
    try:
        import agent_child
        want = common_dir(d)
        if not want:
            return None
        for name, path in agent_child.managed(root, warn=False):
            have = common_dir(path)
            if have and os.path.realpath(have) == os.path.realpath(want):
                return name, path
    except Exception:
        pass
    return None


def state_dir_of(root):
    """Where the guard keeps the per-clone records of ROOT: the git common dir, else (a plain-folder hub, no git)
    <root>/.auto-pipeline, as agent_child.state_dir. None when neither exists."""
    gd = common_dir(root)
    if gd:
        return gd
    alt = os.path.join(root, ".auto-pipeline")
    return alt if os.path.isdir(alt) else None


def default_base(root, d, f):
    """origin/<production> for a todo line with `target production`, else origin/<working branch>; when
    that does not exist, origin/<production>. A hub task (D is a worktree of a managed repo): origin/<the managed
    repo's staging branch>, where `hub end` opens its PR."""
    hm = hub_managed(root, d)
    if hm:
        import agent_conf
        return "origin/" + agent_conf.production_branch(hm[1])
    prod = "origin/" + production_branch(root)
    if f is not None and "target production" in [x.strip() for x in f]:
        return prod
    try:
        import agent_conf
        wb = agent_conf.working_branch(d)        # reads the stored name only (F10)
    except Exception:
        wb = None
    if not wb:
        print(NO_WB_NOTE)
        return prod
    main_on = main_checkout_branch(d)
    if main_on and main_on == prod[len("origin/"):]:
        print("base: %s (main checkout is on %s, not switched to %s yet)" % (prod, main_on, wb))
        return prod
    if git_line(d, "rev-parse", "--verify", "-q", "refs/remotes/origin/%s^{commit}" % wb):
        return "origin/" + wb
    return prod


HEAD_BLOCKS = ("PR REVIEW", "CORE REVIEW", "SECURITY", "CONTRACT CHECK", "FLOW CHECK", "UI CHECK", "OWNER SIGN", "DB CHECK", "DATA CHECK")
LAUNCH_KIND = {"PR REVIEW": ("reviewer", "reviewer"), "SECURITY": ("reviewer", "reviewer"),
               "CONTRACT CHECK": ("reviewer", "reviewer"), "FLOW CHECK": ("check-deputy", "check deputy"),
               "UI CHECK": ("check-deputy", "check deputy"), "CORE REVIEW": ("reviewer", "reviewer")}


def read_launches(gd, task):
    """The guard's records of this task: [(type, by, at, blocks)] from <git common dir>/agent_launches.jsonl; blocks
    empty (an old record, or no clear name in the description) = it counts for every block."""
    out = []
    if not gd:
        return out
    try:
        with open(os.path.join(gd, "agent_launches.jsonl"), encoding="utf-8", errors="replace") as fh:
            for l in fh:
                try:
                    o = json.loads(l)
                except ValueError:
                    continue
                if isinstance(o, dict) and o.get("task") == task:
                    named = o.get("blocks")
                    named = tuple(b for b in named if isinstance(b, str) and b in LAUNCH_KIND) \
                        if isinstance(named, list) else ()
                    out.append((str(o.get("type", "")), str(o.get("by", "")), str(o.get("at", "")), named))
    except IOError:
        pass
    return out


CHILD_GATE_DROPS = {"EXAMPLES TEST", "FLOW CHECK", "UI CHECK", "REAL DATA COUNT"}   # gate-two-repo
FAST_LANE_SKIPS = ("FLOW CHECK", "UI CHECK")


def is_fast_lane(builders):
    """fast-lane-simple: a task built by a `<task> Deputy` and by no task manager is a fast-lane task."""
    low = [b.lower() for b in builders]
    return any(b.endswith(" deputy") for b in low) and not any("task manager" in b for b in low)


# gate-self-check rule 1: the code behind `checks gate`, the guard and promote
GATE_FILES = ("bin/agent_checks.py", "bin/agent-file.sh", "bin/agent_guard.py", "bin/agent-guard.sh", "bin/agent_secret_guard.py",
              "bin/agent_promote.py", "bin/agent-promote.sh", "bin/agent_level.py", "bin/agent-level.sh",
              "bin/agent-owner-order.sh", "bin/agent_owner_order.py", "bin/agent_blocks.py", "bin/agent_model.py", "hooks/hooks.json")


def main_built_blocks():
    """gate-self-check rule 4: every block but OWNER SIGN, from the block table (a new block is covered)."""
    try:
        import agent_blocks
        names = list(agent_blocks.NAMES)
    except Exception:
        names = block_names()  # the table does not import: the fallback list, so DB CHECK and the data blocks stay refused
    return (set(names) | set(BUILDER_BLOCKS) | {"DIFF SCAN", "BUILD", "RELATED TESTS", "GUARD TESTS", "EXAMPLES TEST"}) - {SIGN}


DOCS_ONLY_SKIPS = {"BUILD", "RELATED TESTS", "MODULE TESTS", "GUARD TESTS", "EXAMPLES TEST", "FULL SUITE"}


def docs_only_diff(d, base):
    """docs-only-gate: every path of base...HEAD (a rename counts both paths) is a document or an agent file (the list
    is agent_level's), and agent_repo.conf changes only safe keys."""
    if not git_line(d, "rev-parse", "--verify", "-q", "%s^{commit}" % base):
        return False
    import agent_level
    return agent_level.diff_docs_only(d, "%s...HEAD" % base)


def gate_change_files(d, base, head):
    """gate-self-check rule 1: the files of base..head that are the gate, the guard or promote."""
    if not head or not git_line(d, "rev-parse", "--verify", "-q", "%s^{commit}" % base):
        return []
    names = git_line(d, "diff", "--name-only", "%s...%s" % (base, head)).splitlines()
    return [n for n in names if n.strip() in GATE_FILES]


def by_main_manager(who):
    """The main manager signs as `main`, `manager` or `<repo> Manager`; a task manager is not it."""
    w = who.strip().lower()
    return w in ("main", "manager") or (w.endswith(" manager") and not w.endswith("task manager"))


def launched(launches, kind, date, block=None):
    """A record of this kind by the main manager exists and the pass is dated at or after the newest. With a block:
    only the records that name it, or name none. Give a block only for one in HEAD_BLOCKS: its pass is also held to
    the head, so an older launch can never carry a pass of old code. BATCH REVIEW is no head block: call without a
    block."""
    ats = [at for (t, by, at, named) in launches
           if t == kind and by == "main" and (block is None or not named or block in named)]
    return bool(ats) and bool(date) and date >= max(ats)


def clean_merge(d, shas):
    """G3: a two-parent merge is clean when its tree equals `git merge-tree --write-tree <p1> <p2>`."""
    if len(shas) != 3:
        return False
    try:
        r = subprocess.run(["git", "-C", d, "merge-tree", "--write-tree", shas[1], shas[2]],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return False
    lines = r.stdout.decode(errors="replace").split("\n")
    return r.returncode == 0 and bool(lines[0]) and lines[0].strip() == git_line(d, "rev-parse", shas[0] + "^{tree}")


def on_branch(d, at, head, own):
    """G9: the commit of a pass is the head being merged or one of the branch's own commits (base..head)."""
    full = git_line(d, "rev-parse", "--verify", "-q", "%s^{commit}" % at)
    return bool(full) and (full == head or full in own)


def parent_has_branch(root, d, opts):
    """gate-two-repo: the parent repo has a branch of this task (the gated branch's name, local or origin)."""
    names = [opts.get("--branch"), git_line(d, "rev-parse", "--abbrev-ref", "HEAD")]
    for n in names:
        if not n or n == "HEAD":
            continue
        for ref in ("refs/heads/%s" % n, "refs/remotes/origin/%s" % n):
            if git_line(root, "rev-parse", "--verify", "-q", ref):
                return True
    return False


_PLACE = {}


def commit_place(d, at, head, own):
    """gate-two-repo: "on" when `at` is the head or a commit of the branch, "known" when this repo has it, else "unknown"."""
    key = (d, at, head)
    if key not in _PLACE:
        full = git_line(d, "rev-parse", "--verify", "-q", "%s^{commit}" % at)
        _PLACE[key] = "unknown" if not full else ("on" if full == head or full in own else "known")
    return _PLACE[key]


def sign_delta(d, signed, head):
    """Owner 2026-12-10: (file count, hits) of signed..head, a hit = a file of a sign kind (agent_level.delta_sign_hits).
    None when the commit is no ancestor of the head or git or the classifier fails (the head rule then stands)."""
    full = git_line(d, "rev-parse", "--verify", "-q", "%s^{commit}" % signed)
    if not full or not head:
        return None
    try:
        if subprocess.run(["git", "-C", d, "merge-base", "--is-ancestor", full, head],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30).returncode != 0:
            return None
        import agent_level
        return agent_level.delta_sign_hits(d, full, head)
    except Exception:
        return None


def own_commits(d, head, base):
    """G9: the full shas of base..head (this branch's own commits)."""
    return set(git_line(d, "rev-list", "%s..%s" % (base, head)).split())


def at_head(d, at, head, base):
    """F3: the commit a pass saw is the head being merged, or every commit after it is a merge whose other
    parents are in the base and which is clean (G3). -> None when fine, else (reason, commit)."""
    full = git_line(d, "rev-parse", "--verify", "-q", "%s^{commit}" % at)
    if not full or not head:
        return ("stale", "")
    if full == head:
        return None
    stale = ("stale", "")
    try:
        if subprocess.run(["git", "-C", d, "merge-base", "--is-ancestor", full, head],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30).returncode != 0:
            return stale
    except (OSError, subprocess.SubprocessError):
        return stale
    if not git_line(d, "rev-parse", "--verify", "-q", "%s^{commit}" % base):
        return stale
    rows = git_line(d, "rev-list", "--parents", "%s..%s" % (full, head), "--not", base).splitlines()
    for row in rows:
        shas = row.split()
        if len(shas) < 3:
            return stale
        for p in shas[2:]:
            try:
                if subprocess.run(["git", "-C", d, "merge-base", "--is-ancestor", p, base],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  timeout=30).returncode != 0:
                    return stale
            except (OSError, subprocess.SubprocessError):
                return stale
        if not clean_merge(d, shas):
            return ("changed", shas[0][:12])
    return None


def patch_id(d, spec):
    """`git patch-id --verbatim` of `git diff <spec>`; "" when the diff is empty or git fails."""
    try:
        diff = subprocess.run(["git", "-C", d, "diff", "--no-ext-diff", "--no-textconv", spec], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60)
        if diff.returncode != 0 or not diff.stdout.strip():
            return ""
        r = subprocess.run(["git", "-C", d, "patch-id", "--verbatim"], input=diff.stdout, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return ""
    words = r.stdout.decode(errors="replace").split()
    return words[0] if r.returncode == 0 and words else ""


def only_base_merged(d, old, head, base):
    """Owner 2026-12-16 (sign-carry-merge): a pass at `old` carries to `head` when every commit in old..head that is
    not in the base is a merge whose other parents are commits of the base (the task brought in nothing of its own)
    and the task's own diff (`git diff base...old` against `base...head`) has the same stable patch-id. -> the full sha
    of old, or None."""
    full = git_line(d, "rev-parse", "--verify", "-q", "%s^{commit}" % old)
    if not full or not head or full == head or not git_line(d, "rev-parse", "--verify", "-q", "%s^{commit}" % base):
        return None
    try:
        if subprocess.run(["git", "-C", d, "merge-base", "--is-ancestor", full, head],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30).returncode != 0:
            return None
        rows = git_line(d, "rev-list", "--parents", "%s..%s" % (full, head), "--not", base).splitlines()
        if not rows:
            return None
        for row in rows:
            shas = row.split()
            if len(shas) < 3:
                return None
            for p in shas[2:]:
                if subprocess.run(["git", "-C", d, "merge-base", "--is-ancestor", p, base],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30).returncode != 0:
                    return None
    except (OSError, subprocess.SubprocessError):
        return None
    a = patch_id(d, "%s...%s" % (base, full))
    return full if a and a == patch_id(d, "%s...%s" % (base, head)) else None


def guard_pass_old(d, at, head, base):
    """guard-tests-stale-and-walkers: the rule files and listed guard files because of which the GUARD TESTS pass at `at`
    does not stand for `head` (all of the task's when git cannot compare them), else []. It stands when only the base was merged in, or when `at` with the base of `head`
    merged in holds these files as `head` does (a moved line counts, the base's own changes do not). A conflict in
    another file does not count; a rule or guard file that conflicts there is named, however it was resolved. A git
    without `merge-tree --write-tree` (before 2.38), an error or a timeout: it does not stand."""
    if at_head(d, at, head, base) is None:
        return []
    import agent_conf
    import agent_level
    listed = [g.strip() for g in agent_conf.repo_conf(agent_level.main_root(d))[0].get("guard_tests", "").split(",")]

    def out(*args, ok=(0,)):
        r = subprocess.run(["git", "-C", d] + list(args), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60)
        if r.returncode not in ok:
            raise subprocess.SubprocessError("git %s: exit %d" % (args[0], r.returncode))
        return r.stdout.decode(errors="surrogateescape")

    def held(paths):
        return {n for n in paths if n and (agent_level.is_rule(n) or n in listed)}
    try:
        names = set()
        for spec in ("%s...%s" % (base, at), "%s...%s" % (base, head)):
            names |= set(out("diff", "--no-renames", "--name-only", "-z", spec).split("\0"))
    except (OSError, subprocess.SubprocessError):
        return ["git could not list the changed files"]
    names = sorted(held(names))
    if not names:
        return []
    try:
        # exit 1 = conflicts: the tree id, then the conflicted paths ("<path>~<side>" when a folder is in the way)
        tree, *torn = out("merge-tree", "--write-tree", "--no-messages", "--name-only", "-z", at,
                          out("merge-base", base, head).strip(), ok=(0, 1)).split("\0")
        differ = out("diff", "--no-renames", "--name-only", "-z", tree, head, "--", *[":(top,literal)" + n for n in names])
    except (OSError, subprocess.SubprocessError):
        return names
    return sorted({n for n in differ.split("\0") if n} | held(p for t in torn for p in (t, t.rsplit("~", 1)[0])))


def soon(now):
    """The latest line date the gate believes: one minute after now."""
    try:
        import calendar
        t = calendar.timegm(time.strptime(now, "%Y-%m-%d %H:%M")) + 60
        return time.strftime("%Y-%m-%d %H:%M", time.gmtime(t))
    except ValueError:
        return ""


def shared_commits_line(ctx, f, d, branch):
    """S4a: a production task whose HEAD carries commits of the working branch (the test of agent_promote.direct)."""
    if f is None or "target production" not in [x.strip() for x in f]:
        return ""
    import agent_conf
    wb = agent_conf.working_branch(ctx["root"])
    if not wb:
        return ""
    prod = agent_conf.production_branch(ctx["root"])
    rc, o = git_out(d, "rev-list", "HEAD", "^origin/" + prod)
    if rc != 0:
        return ""
    own = set(o.split())
    rc, o = git_out(d, "rev-list", "refs/heads/" + wb, "^origin/" + prod)
    if rc != 0 or not own & set(o.split()):
        return ""
    name = branch or git_line(d, "rev-parse", "--abbrev-ref", "HEAD")
    return "%s carries commits of %s that are not in %s: branch it from %s" % (name, wb, prod, prod)


def announce_gate_diff(task, d, base):
    """Never silent: one start line (base, head, commits, files) and a warning over gate_big_diff_commits."""
    import agent_conf
    head = git_line(d, "rev-parse", "HEAD")
    n = git_line(d, "rev-list", "--count", base + "..HEAD")
    files = len([x for x in git_line(d, "diff", "--name-only", base + "...HEAD").splitlines() if x])
    n = int(n) if n.isdigit() else 0
    print("gate: base %s, head %s, %d commit%s, %d file%s changed"
          % (base, head[:12], n, "" if n == 1 else "s", files, "" if files == 1 else "s"))
    big = int(agent_conf.CONSTANTS["gate_big_diff_commits"])
    if n > big:
        print("GATE WARNING %s: base %s is %d commits from this head (over %d): check the base or pass --base"
              % (task, base, n, big))


GATE_REWORK = []


def cmd_gate(ctx, a):
    del GATE_REWORK[:]
    try:
        _cmd_gate(ctx, a)
    except SystemExit as e:
        if e.code == 1 and a and GATE_REWORK:   # time-split: a refusal for a failed check sends the task back
            d = a[a.index("--dir") + 1] if "--dir" in a[:-1] else ctx["root"]
            try_bounce(ctx["root"], a[0], "gate", git_line(d, "rev-parse", "HEAD")[:12])
        raise


def _cmd_gate(ctx, a):
    if not a:
        raise Refuse("checks gate: usage: checks gate \"<task>\" --dir <path> [--base <ref>] [--branch <b>] [--results <file>] [--checks \"<list>\"]", 2)
    task, rest = a[0], a[1:]
    opts, i = {}, 0
    while i < len(rest):
        if rest[i] in ("--dir", "--base", "--results", "--checks", "--branch") and i + 1 < len(rest):
            opts[rest[i]] = rest[i + 1]
            i += 2
        else:
            raise Refuse("checks gate: unknown or incomplete option: %s" % rest[i], 2)
    print_owner_words(ctx, task, opts.get("--dir", ""), opts, Todo(ctx["root"]).fields(task))
    if "--dir" not in opts:
        raise Refuse("checks gate: --dir <path> is needed", 2)
    d = opts["--dir"]
    if not os.path.isdir(d):
        raise Refuse("checks gate: no such folder: %s" % d, 2)
    if opts.get("--branch"):
        want = git_line(d, "rev-parse", "--verify", "-q", "refs/remotes/origin/%s^{commit}" % opts["--branch"])
        if not want or want != git_line(d, "rev-parse", "HEAD"):
            print("GATE REFUSED %s: --dir is not on origin/%s" % (task, opts["--branch"]))
            sys.exit(1)
    f = Todo(ctx["root"]).fields(task)
    base = opts.get("--base") or default_base(ctx["root"], d, f)
    planned = set()
    builders = []
    notes = []
    if f is not None:
        c = field_of(f, "checks")
        if c:
            planned |= set(x.strip() for x in c.split(",") if x.strip())
        b = field_of(f, "builder")
        if b:
            builders += [x.strip() for x in b.split(",") if x.strip()]
    elif "--checks" not in opts:
        raise Refuse("checks gate: no todo line named %s here and no --checks" % task, 2)
    asked = set(planned)                 # asked by name in the brief (the todo line's checks)
    why = tree_refusal(d)
    if why:
        print("GATE REFUSED %s: %s" % (task, why))
        sys.exit(1)
    up = upstream_of(d)
    if up is None:
        print("note: no upstream: the gate plans this local HEAD")
    elif up[1] != up[2]:
        print("GATE REFUSED %s: HEAD is not its pushed branch %s" % (task, up[0]))
        sys.exit(1)
    announce_gate_diff(task, d, base)
    tools, sign = tool_blocks(d, base)
    path_sign = bool(sign) or SIGN in tools      # a path of the diff plans OWNER SIGN
    brief_sign = SIGN in planned                 # the todo line (the brief) planned it
    planned |= set(t for t in tools if t != SIGN)
    if sign or SIGN in tools:
        planned.add(SIGN)
    # F11: the brief blocks this task ever had come back; the verified removals are subtracted
    rec_blocks, gone = record_blocks(ctx["root"], task)
    planned |= set(rec_blocks)
    relayed = relayed_removals(ctx, task)
    gone = [b for b in gone if b not in relayed]
    planned -= set(gone)
    if "--checks" in opts:
        planned |= set(parse_list(opts["--checks"], True))
        asked |= set(parse_list(opts["--checks"], True))
    asked |= set(rec_blocks) - set(gone)
    brief_sign = brief_sign or SIGN in set(rec_blocks) - set(gone) \
        or ("--checks" in opts and SIGN in set(parse_list(opts["--checks"], True)))
    # gate-two-repo: the gate of a child repo's branch takes a brief block of the parent's todo line only when the child's
    # own diff plans it (agent-level) or the caller asks it by --checks, and only when the parent has its own branch of the task; the parent's
    # gate and a child-only task keep them all
    cd_, rd_ = common_dir(d), common_dir(ctx["root"])
    if cd_ and rd_ and os.path.realpath(cd_) != os.path.realpath(rd_) and parent_has_branch(ctx["root"], d, opts):
        explicit = set(parse_list(opts["--checks"], True)) if "--checks" in opts else set()
        drop = (CHILD_GATE_DROPS & planned) - set(tools) - explicit
        if drop:
            planned -= drop
            asked -= drop
            notes.append("note: child repo gate: %s from the parent's brief not asked: the child diff plans no such block"
                         % ", ".join(sorted(drop)))
    docs_only = docs_only_diff(d, base)
    if docs_only:          # docs-only-gate (owner 2026-12-16): no test run for a document change
        planned -= DOCS_ONLY_SKIPS - asked      # only what the paths planned; a block asked by name stays
        notes.append("note: docs-only change: no test or build block asked")
        import agent_level
        notes.extend(agent_level.conf_run_key_notes(d, "%s...HEAD" % base))
    plan = sorted(planned, key=order_key)
    paths = [os.path.join(d, "agent_state.txt"), os.path.join(ctx["root"], "agent_state.txt")]
    if opts.get("--results"):
        paths.append(opts["--results"])
    if os.path.realpath(d) != os.path.realpath(ctx["root"]):
        gather_lines(ctx, task, d)      # A10: promote's own gate finds the lines of a task with no worktree line
    opened = (field_of(f, "opened") or "") if f is not None else ""
    head = git_line(d, "rev-parse", "HEAD")
    own = own_commits(d, head, base)
    res = read_results(paths, task, opened, soon(ctx["now"]), lambda at: commit_place(d, at, head, own))
    if "GUARD TESTS" not in gone and "GUARD TESTS" not in plan and res.get("GUARD TESTS", ("",))[0] == "fail":
        plan = sorted(plan + ["GUARD TESTS"], key=order_key)     # a filed fail refuses, planned or not
    # child-gate-launches: a task of a child repo is launched by the parent's main manager, whose guard records live in
    # the root's git dir: read the --dir repo's records and the root's (once each), no third repo
    launches = []
    for gd in dict.fromkeys(g for g in (common_dir(d), state_dir_of(ctx["root"])) if g):
        launches += [x for x in read_launches(gd, task) if (not opened or x[2] >= opened) and x not in launches]
    for p in (os.path.join(d, "agent_state.txt"), os.path.join(ctx["root"], "agent_state.txt")):
        builders += launch_builders(p, task)
    lowb = set(b.lower() for b in builders)
    gate_files = gate_change_files(d, base, head)
    if gate_files:
        notes.append("note: a gate change (%s): full lane, PR REVIEW and CORE REVIEW from a launched reviewer"
                     % ", ".join(gate_files))
        if "CORE REVIEW" not in plan:
            plan = sorted(plan + ["CORE REVIEW"], key=order_key)
    # rule 3: fast lane at the gate only when the guard saw the main manager launch a fast-lane deputy for the task
    # launch-line-prune: the guard's durable record (agent_launches.jsonl) of a fast-lane deputy launched by the main
    # manager names the builder too, so a LAUNCH line lost from agent_state.txt cannot flip the lane
    deputy_by_record = ["%s Deputy" % task] if any(t == "fast-lane-deputy" and by == "main" for (t, by, at, _) in launches) \
        else []
    fast = is_fast_lane(builders + deputy_by_record) and not gate_files \
        and any(t == "fast-lane-deputy" and by == "main" for (t, by, at, _) in launches)
    main_built = any(by_main_manager(b) for b in builders)
    if fast:
        plan = [b for b in plan if b not in FAST_LANE_SKIPS]

    def is_builder(who):
        w = who.lower()
        t = task.lower()
        return w in lowb or w.startswith(t + " task manager") or w.startswith(t + " deputy") \
            or w.startswith(t + " worker")
    lines, refused = [], []
    for b in plan:
        r = res.get(b)
        if r is None:
            lines.append("%s: missing" % b)
            refused.append("%s missing" % b)
        elif r[0] == "fail":
            lines.append("%s: fail (by %s)" % (b, r[1]))
            refused.append("%s fail" % b)
        elif b == SIGN and not sign_believed(ctx, r[2], task):
            lines.append("%s: pass not verified, not accepted" % b)
            refused.append("%s not verified" % b)
        elif b == "RELATED TESTS" and NO_RELATED.match(r[2] or "") and not docs_only:
            lines.append("RELATED TESTS: no related test claimed, but the diff has code: run the related tests, not accepted")
            refused.append("RELATED TESTS no related test claimed for a code diff")
        elif b in BUILDER_BLOCKS and is_builder(r[1]):
            lines.append("%s: pass by the builder (%s), not accepted" % (b, r[1]))
            refused.append("%s by the builder" % b)
        elif main_built and b in main_built_blocks() and by_main_manager(r[1]):
            lines.append("%s: pass by the builder (%s), not accepted" % (b, r[1]))
            refused.append("%s by the builder" % b)
        elif gate_files and b in ("PR REVIEW", "CORE REVIEW", "SECURITY", "CONTRACT CHECK") \
                and (by_main_manager(r[1])
                     or not launched(launches, "reviewer", r[4], b if b in HEAD_BLOCKS else None)):
            lines.append("%s: a gate change needs a launched reviewer" % b)
            refused.append("%s needs a launched reviewer (gate change)" % b)
        elif b in LAUNCH_KIND and by_main_manager(r[1]) and not (fast and b == "PR REVIEW"):
            lines.append("%s: pass by the main manager (%s), not accepted: a launched %s files it"
                         % (b, r[1], LAUNCH_KIND[b][1]))
            refused.append("%s by the main manager" % b)
        elif b in LAUNCH_KIND and not launched(launches, LAUNCH_KIND[b][0], r[4], b) \
                and not (fast and b == "PR REVIEW" and by_main_manager(r[1])):
            lines.append("%s: no %s launched by the main manager for %s, not accepted" % (b, LAUNCH_KIND[b][1], task))
            refused.append("%s not launched by the main manager" % b)
        elif not r[3]:
            lines.append("%s: pass with no commit, not accepted" % b)
            refused.append("%s no commit" % b)
        elif not on_branch(d, r[3], head, own):
            if b in HEAD_BLOCKS:
                lines.append("%s: pass at %s, not a commit of this branch (head %s), not accepted" % (b, r[3], head[:12]))
            else:
                lines.append("%s: the pass was at %s, not a commit of this branch, not accepted" % (b, r[3]))
            refused.append("%s not on this branch" % b)
        elif b == "GUARD TESTS" and (later := guard_pass_old(d, r[3], head, base)):
            lines.append("GUARD TESTS: pass at %s, a rule or guard file changed after it (%s): run them again"
                         % (r[3], ", ".join(later[:3])))
            refused.append("GUARD TESTS older than a rule file change")
        elif b == SIGN and only_base_merged(d, r[3], head, base):
            lines.append("OWNER SIGN carried from %s (only base merged, own diff same)" % r[3][:8])
        elif b in HEAD_BLOCKS and at_head(d, r[3], head, base) is not None:
            why = at_head(d, r[3], head, base)
            moved = sign_delta(d, r[3], head) if b == SIGN and path_sign and not brief_sign else None
            if moved is not None and not moved[1]:
                full = git_line(d, "rev-parse", "--verify", "-q", "%s^{commit}" % r[3])
                lines.append("%s: pass (by %s) at %s, delta %d files, none in its paths" % (b, r[1], full[:12], moved[0]))
            elif why[0] == "changed":
                lines.append("%s: the merge after the review changed code (%s): review the new head" % (b, why[1]))
                refused.append("%s merge changed code" % b)
            else:
                note = ""
                if b == SIGN and (brief_sign or not path_sign):
                    note = " (sign planned by the brief, not by paths: head rule)"
                elif b == SIGN and moved is None:
                    note = " (delta not readable: head rule)"
                elif b == SIGN:
                    note = " (delta touches %s)" % "; ".join(
                        "%s: %s" % (k, ", ".join(v[:3])) for k, v in moved[1])
                lines.append("%s: pass at %s, not at the head %s, not accepted%s" % (b, r[3], head[:12], note))
                refused.append("%s not at the head" % b)
        else:
            lines.append("%s: pass (by %s)" % (b, r[1]))
            if b in BUILDER_BLOCKS and not lowb:
                notes.append("note: builder unknown: %s by %s accepted" % (b, r[1]))
    if not own and git_line(d, "rev-parse", "--verify", "-q", "%s^{commit}" % base):
        notes.append("nothing to publish: %s has no commit on top of %s"
                     % (opts.get("--branch") or git_line(d, "rev-parse", "--abbrev-ref", "HEAD"), base))
        refused.append("nothing to publish")
    shared_line = shared_commits_line(ctx, f, d, opts.get("--branch"))
    if shared_line:
        notes.append(shared_line)
        refused.append("commits of the working branch")
    for l in lines + notes:
        print(l)
    if refused:
        print("GATE REFUSED %s: %s" % (task, ", ".join(refused)))
        # time-split: a bounce only for what the gate finds itself; a failed check line is counted at its source
        if any(r.endswith((" not at the head", " merge changed code", " by the builder", " not verified")) for r in refused):
            GATE_REWORK.append(1)
        sys.exit(1)
    print("GATE PASS %s" % task)


# -- next

def scope_of(f):
    s = field_of(f, "scope")
    return [x.strip() for x in s.split(",") if x.strip()] if s else []


def next_warns(ctx):
    """One WARN line per board warning (the board's own rules, agent_board.board_warnings)."""
    try:
        import agent_board
        plugin = os.path.dirname(HERE)
        for line in agent_board.board_warnings(ctx["root"], plugin, ctx["now"]):
            print(line)
    except Exception:
        pass


ALLOC_TTL_S = 900          # the other remote machines are probed (a probe terminal opens there) at most once per 15 minutes


def alloc_cache_path(ctx):
    d = common_dir(ctx["root"])
    return os.path.join(d, "agent-next-allocate.txt") if d else None


def alloc_cache_read(ctx):
    """The allocator's last answer line when it is younger than the TTL (AGENT_NEXT_ALLOCATE_TTL_S), else None."""
    path = alloc_cache_path(ctx)
    try:
        ttl = float(os.environ.get("AGENT_NEXT_ALLOCATE_TTL_S", ALLOC_TTL_S))
        with open(path) as fh:
            stamp, _, line = fh.read().rstrip("\n").partition(" ")
        if line and 0 <= time.time() - float(stamp) < ttl:
            return line
    except (OSError, TypeError, ValueError):
        pass
    return None


def alloc_cache_write(ctx, line):
    path = alloc_cache_path(ctx)
    try:
        with open(path, "w") as fh:
            fh.write("%d %s\n" % (time.time(), line))
    except (OSError, TypeError):
        pass


def admit_pane(ctx, pane):
    """The one room rule for a queued task (room-check-one-rule): (where, why). where = "" (this machine), another
    remote machine's name, or None (nobody has room; why says what each refused). Local goes through `agent-room.sh check <MB>
    --session`, the admission a new pane meets (memory, swap, memory pressure, CPU idle, Claude sessions); when it
    refuses and other remote machines exist, `agent-allocate.sh pane --repo <root> --mb <MB>` picks one. No thresholds here."""
    room_cmd = os.environ.get("AGENT_ALLOCATE_ROOM") or os.path.join(HERE, "agent-room.sh")
    alloc_cmd = os.environ.get("AGENT_NEXT_ALLOCATE") or os.path.join(HERE, "agent-allocate.sh")
    try:
        r = subprocess.run([room_cmd, "check", str(pane), "--session"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, universal_newlines=True, timeout=60, cwd=ctx["root"])
        line = (r.stdout.strip().splitlines() or ["no answer"])[-1]
        if r.returncode == 0:
            return "", ""
    except (OSError, subprocess.SubprocessError) as exc:
        line = "the room rule gave no answer (%s)" % exc.__class__.__name__
    why = "this machine " + (line[len("ROOM: no: "):] if line.startswith("ROOM: no: ") else line)
    try:
        import agent_conf
        machines = agent_conf.extra_machines()
    except Exception:
        machines = []
    if not machines:
        return None, why
    got = alloc_cache_read(ctx)
    if got is None:
        try:
            r = subprocess.run([alloc_cmd, "pane", "--repo", ctx["root"], "--mb", str(pane)], stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True, timeout=150,
                               cwd=ctx["root"])
            got = (r.stdout.strip().splitlines() or [""])[0]
            if r.returncode != 0:
                got = ""
        except (OSError, subprocess.SubprocessError) as exc:
            return None, "%s; the allocator gave no answer (%s)" % (why, exc.__class__.__name__)
        if got:
            alloc_cache_write(ctx, got)
    word, _, rest = got.partition(" ")
    if word and word not in ("local", "queue"):
        return word, ""
    if word == "queue":
        rest = rest.replace("no machine has room (", "", 1).rstrip(")")
        # the allocator names this machine too ("local no room: ..."); keep the shorter first form once
        notes = [n for n in rest.split("; ") if n and not n.startswith("local ")]
        return None, "; ".join([why] + notes)
    return None, "%s; %s" % (why, rest or "the allocator gave no answer")


def cmd_next(ctx, a):
    next_lines(ctx, a)
    next_warns(ctx)


def next_lines(ctx, a):
    if len(a) == 1 and a[0] == "unknown":
        print("NEXT: 0 can start: RAM unknown")
        return
    if len(a) != 5:
        raise Refuse("next: internal: <used MB> <reserved MB> <limit MB> <pane MB> <limit %>", 2)
    used, reserved, limit, pane, pct = [int(x) for x in a]
    todo = Todo(ctx["root"])
    rows = [f for f in todo.open_lines() if len(f) >= 3]
    names_open = set(f[0] for f in rows)
    running = []     # open lines with a stage and no open wait
    cands = []
    for f in rows:
        stage = field_of(f, "stage") is not None
        waiting = field_of(f, "waiting")
        if stage:
            if waiting is None:
                running.append(f)
            continue
        if waiting is not None:
            if not waiting.startswith("queue "):
                continue
        cands.append(f)
    # the memory rule (section 25): in use + reserved + the panes planned here + one pane <= the limit
    room = limit - used - reserved
    free = max(0, room) // pane if pane > 0 else 0
    if free == 0:
        print("NEXT: 0 can start: no room: %d MB in use + %d MB reserved + %d MB for a pane > %d MB"
              % (used, reserved, pane, limit))
        return
    starts, waits = [], []
    where, why = "", ""
    if any(not (field_of(f, "waiting") is not None and field_of(f, "after") and field_of(f, "after") in names_open)
           for f in cands):
        where, why = admit_pane(ctx, pane)       # one admission for the sweep: the same rule a new pane meets
    for f in cands:
        name = f[0]
        w = field_of(f, "waiting")
        after = field_of(f, "after")
        if w is not None and after and after in names_open:
            waits.append("WAIT %s: after %s still open" % (name, after))
            continue
        sc = scope_of(f)
        if where is None:
            waits.append("WAIT %s: %s" % (name, why))
            continue
        if len(starts) >= free:
            waits.append("WAIT %s: no room for another pane" % name)
            continue
        if starts:      # the admission covered ONE pane: the others wait for the next room check
            waits.append("WAIT %s: one start per room check (next sweep)" % name)
            continue
        est = field_of(f, "est")
        line = "START %s | est %s | %s" % (name, est or "-", f[2])
        if not sc:
            line += " | scope unknown: judge"
        if where:
            line += " | on %s" % where
        starts.append(line)
    print("NEXT: %d can start (room %d MB under the %d%% limit)" % (len(starts), room, pct))
    for l in starts + waits:
        print(l)


def cmd_after_list(ctx, a):
    """The open lines with a queue wait whose after is a[0]."""
    for f in Todo(ctx["root"]).open_lines():
        w = field_of(f, "waiting")
        if w is not None and w.startswith("queue ") and field_of(f, "after") == a[0]:
            print(f[0])


def cmd_edge_add(ctx, a):
    if len(a) != 1 or not a[0].strip():
        raise Refuse("edge add: needs one text in quotes")
    text = a[0].strip()
    if "\n" in text or "\r" in text:
        raise Refuse("edge add: the text must not hold a line break")
    path = os.path.join(ctx["state"], "agent_repo.conf")
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as fh:
            old = fh.read()
    except IOError:
        old = ""
    line = "edge=" + text
    if line in old.split("\n"):
        print("edge add: already listed")
        return
    if old and not old.endswith("\n"):
        old += "\n"
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", errors="surrogateescape") as fh:
        fh.write(old + line + "\n")
    os.replace(tmp, path)
    print("edge add: %s" % text)


def cmd_model_ok(ctx, a):
    """model ok --owner-quote Q --means M [--question X] [--time T]: the owner says the main manager's model change
    is intended (requirements/model-floor.md). His words are verified; the record is for the model and effort now."""
    opts, i = {}, 0
    while i < len(a):
        if a[i] in ("--owner-quote", "--means", "--question", "--time") and i + 1 < len(a) and a[i] not in opts:
            opts[a[i]] = a[i + 1]
            i += 2
        else:
            raise Refuse("model ok: usage: model ok --owner-quote \"<his words>\" --means \"<what he confirmed>\" "
                         "[--question \"<q>\"] [--time <t>]")
    quote, means, question = approval_values("model ok", opts.get("--owner-quote"), opts.get("--means"),
                                             opts.get("--question"))
    import agent_model
    sid = agent_model.safe_sid(os.environ.get("CLAUDE_CODE_SESSION_ID", ""))
    if not sid:
        raise Refuse("model ok: your session id is not known (CLAUDE_CODE_SESSION_ID); nothing written")
    gd = common_dir(ctx["root"])
    if not gd:
        raise Refuse("model ok: not a git repo; nothing written")
    info = agent_model.read_seen_info(agent_model.seen_path(gd, sid))
    cur = info.get("model")
    if cur is None:
        raise Refuse("model ok: your model is not known yet (the hook has not seen it); nothing written")
    typed = verify_owner(ctx, quote, opts.get("--time"), "model ok: owner words not verified, nothing written: ",
                         question)
    question = question or verify_owner.canon or None
    changed = info.get("changed")
    if changed and (not typed or typed < changed):
        raise Refuse("model ok: the owner's words were typed %s, older than the model change seen at %s: ask him "
                     "again after the change (--time picks the prompt); nothing written" % (typed or "at an unknown time", changed))
    claim_approval(ctx, "model ok: ", "model ok", "-", quote, typed, means, question)
    agent_model.record_ok(gd, sid, cur, quote, means, question, typed)
    print("MODEL OK %s" % cur)


def cmd_seat_takeover(ctx, a):
    """seat takeover --holder <pid> --owner-quote Q --means M [--question X] [--time T]: the owner asked, in THIS session, to
    move the seat of a live main manager (rules/roles.md W10). His words are verified in this session's own transcript, claimed
    once per holder (one sentence moves the seat once), and one line is kept in agent_seat_takeover.log. Run by agent-start.sh."""
    opts, i = {}, 0
    while i < len(a):
        if a[i] in ("--holder", "--owner-quote", "--means", "--question", "--time") and i + 1 < len(a) and a[i] not in opts:
            opts[a[i]] = a[i + 1]
            i += 2
        else:
            raise Refuse("seat takeover: usage: seat takeover --holder <pid> --owner-quote \"<his words>\" --means \"<action>\" "
                         "[--question \"<q>\"] [--time <t>]")
    holder = (opts.get("--holder") or "").strip()
    if not re.fullmatch(r"\d+", holder):
        raise Refuse("seat takeover: --holder <pid> is needed")
    quote, means, question = approval_values("seat takeover", opts.get("--owner-quote"), opts.get("--means"),
                                             opts.get("--question"))
    import agent_model
    sid = agent_model.safe_sid(os.environ.get("CLAUDE_CODE_SESSION_ID", ""))
    if not sid:
        raise Refuse("seat takeover: your session id is not known (CLAUDE_CODE_SESSION_ID); the owner's words must be in this session; nothing written")
    gd = common_dir(ctx["root"])
    if not gd:
        raise Refuse("seat takeover: not a git repo; nothing written")
    typed = verify_owner(ctx, quote, opts.get("--time"), "owner words not verified, the seat stays: ", question, session=sid)
    question = question or verify_owner.canon or None
    claim_approval(ctx, "seat takeover: ", "take-over", "seat-%s" % holder, quote, typed, means, question)
    with open(os.path.join(gd, "agent_seat_takeover.log"), "a", encoding="utf-8") as fh:
        fh.write("%s take-over of live pid %s, session %s, owner words typed %s: \"%s\" means \"%s\"\n" % (
            ctx["now"], holder, sid, typed or "-", " ".join(quote.split()), " ".join(means.split())))
    print("SEAT TAKEOVER ok: owner words verified in this session, logged")


def cmd_name_ok(ctx, a):
    """name-ok <name>: the task name must fully match agent_guard.NAME (the pattern of task names in Agent
    descriptions and pane titles), else one line on stderr with the suggested slug, exit 1, nothing written."""
    if len(a) != 1:
        raise Refuse("name-ok: usage: name-ok <name>")
    import agent_guard
    name = a[0]
    if re.fullmatch(agent_guard.NAME, name):
        return
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    raise Refuse("todo add: the name %r does not match the task-name pattern %s (the guard would refuse its agents); use %s"
                 % (name, agent_guard.NAME, repr(slug) if slug else "a name that starts with a letter or digit"))


def cmd_model_check(ctx, a):
    """model check <model> [<effort>]: exit 0 and MODEL OK <model> while the owner's record stands for the model
    (the effort is not compared: no source of it is session-true)."""
    if len(a) not in (1, 2):
        raise Refuse("model check: usage: model check <model> [<effort>]")
    import agent_model
    if not agent_model.holds(common_dir(ctx["root"]) or "", a[0]):
        raise Refuse("model check: no MODEL OK of the owner for [%s]: do not act on it, report" % " ".join(a))
    print("MODEL OK %s" % " ".join(a))


def main(argv):
    if len(argv) < 5:
        sys.stderr.write("agent_checks.py: internal use only\n")
        return 2
    ctx = {"root": argv[1], "state": argv[2], "now": argv[3]}
    cmd, a = argv[4], argv[5:]
    try:
        if cmd == "norm":
            cmd_norm(a)
        elif cmd == "todo-checks":
            cmd_todo_checks(ctx, a)
        elif cmd == "owner-words":
            cmd_owner_words(ctx, a)
        elif cmd == "model-ok":
            cmd_model_ok(ctx, a)
        elif cmd == "seat-takeover":
            cmd_seat_takeover(ctx, a)
        elif cmd == "name-ok":
            cmd_name_ok(ctx, a)
        elif cmd == "model-check":
            cmd_model_check(ctx, a)
        elif cmd == "todo-target":
            cmd_todo_target(ctx, a)
        elif cmd == "task-end":
            cmd_task_end(ctx, a)
        elif cmd == "plan-add":
            cmd_plan_add(ctx, a)
        elif cmd == "plan-add-owner":
            cmd_plan_add_owner(ctx, a)
        elif cmd == "task-end-after":
            cmd_task_end_after(ctx, a)
        elif cmd == "todo-builder":
            cmd_todo_builder(ctx, a)
        elif cmd == "todo-est":
            cmd_todo_est(ctx, a)
        elif cmd == "todo-bounce":
            cmd_todo_bounce(ctx, a)
        elif cmd == "check":
            cmd_check(ctx, a)
        elif cmd == "gather":
            cmd_gather(ctx, a)
        elif cmd == "pull":
            cmd_pull(ctx, a)
        elif cmd == "design-fetch":
            cmd_design_fetch(ctx, a)
        elif cmd == "gate":
            cmd_gate(ctx, a)
        elif cmd == "next":
            cmd_next(ctx, a)
        elif cmd == "after-list":
            cmd_after_list(ctx, a)
        elif cmd == "edge-add":
            cmd_edge_add(ctx, a)
        else:
            raise Refuse("unknown command: %s" % cmd, 2)
    except Refuse as e:
        sys.stderr.write(" ".join(str(e).split()) + "\n")
        return e.code
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
