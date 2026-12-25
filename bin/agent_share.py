#!/usr/bin/env python3
"""agent_share.py: where the agent files live, and how the history goes to git (requirements/agent-files.md).

CLI: agent_share.py <project root> <cmd> ...
  show                       files: place=<ap-data|tree>, then one line per agent file
  commit "<message>"         the history files that differ from the tip of ap-data go into one commit on it, then push
  sync                       fetch origin ap-data, 3-way merge into the working copies, commit, push
  set task_place <data|tree> [--no-commit]
  ignore                     the five .gitignore lines by the place (data: present, tree: absent)
  move                       take the agent files out of the code branch, put the history on ap-data
  restore <file> [<saved name> | --list]    a kept copy becomes the working copy
  name                       the git user name of the project root ("" when none)
  place                      "data ap-data" or "tree"

The one fact, in agent_repo.conf ("key=value", "key = value" reads the same):
  task_place = data (default) | tree                     tree: the files stay in the code tree (the cloud pack)
Place data: agent_completed.txt and agent_estimate.txt are in git, on the branch ap-data; the todo, the ideas and the
worktree list are local, always. Python 3.9, stdlib only. Git's own words never reach the output.
"""

import datetime
import os
import re
import shutil
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import agent_conf  # noqa: E402

AGENT_FILES = ("agent_todo.txt", "agent_ideas.txt", "agent_worktree.txt", "agent_completed.txt",
               "agent_estimate.txt")
HISTORY_FILES = ("agent_completed.txt", "agent_estimate.txt")     # in git, on DATA_BRANCH
CONF = "agent_repo.conf"
TASK_PLACE_VALUES = ("data", "tree")
FALLBACK = "auto-pipeline"
MOVED = re.compile(r"\[rejected\].*\((?:non-fast-forward|fetch first)\)|^hint: .*fetch first", re.M)
ROUNDS = 4
DATA_BRANCH = "ap-data"
LOCAL_REF = "refs/heads/" + DATA_BRANCH
REMOTE_REF = "refs/remotes/origin/" + DATA_BRANCH


def timeout_s():
    """The one network timeout: share_net_timeout_s; AGENT_SHARE_TIMEOUT overrides it only under AGENT_TESTING=1."""
    value = agent_conf.CONSTANTS.get("share_net_timeout_s", 15)
    if os.environ.get("AGENT_TESTING") == "1":
        try:
            value = int(os.environ.get("AGENT_SHARE_TIMEOUT", value))
        except ValueError:
            pass
    return max(1, int(value))


# ------------------------------------------------------------------ git


class Res:
    def __init__(self, rc, out, err):
        self.rc, self.out, self.err = rc, out, err

    @property
    def ok(self):
        return self.rc == 0


def base_env():
    env = dict(os.environ)
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_OBJECT_DIRECTORY",
                "GIT_COMMON_DIR"):
        env.pop(key, None)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["LC_ALL"] = "C"
    return env


_IDENT = {}


def ident_env(root):
    """The environment for a command that makes a commit: a fallback identity when the clone has none."""
    env = base_env()
    if root not in _IDENT:
        name = run(root, "config", "user.name").out.strip()
        email = run(root, "config", "user.email").out.strip()
        extra = {}
        if not name:
            extra["GIT_AUTHOR_NAME"] = extra["GIT_COMMITTER_NAME"] = FALLBACK
        if not email:
            extra["GIT_AUTHOR_EMAIL"] = extra["GIT_COMMITTER_EMAIL"] = FALLBACK + "@localhost"
        _IDENT[root] = extra
    env.update(_IDENT[root])
    return env


def run(root, *args, input=None, timeout=None, env=None):
    """git -C root args -> Res (text out). rc 124 on a timeout."""
    try:
        r = subprocess.run(["git", "-C", root] + list(args), input=input, capture_output=True,
                           env=env or base_env(), timeout=timeout)
    except subprocess.TimeoutExpired:
        return Res(124, "", "timed out")
    except OSError as exc:
        return Res(127, "", str(exc))
    return Res(r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace"))


LOCAL_TIMEOUT_S = 120   # a local git call (show, hash-object) never touches the network: a hang guard, not a speed limit


def run_bytes(root, *args, input=None, env=None):
    """A LOCAL git call (bytes out, None on failure). It has its own generous deadline, never timeout_s() (network)."""
    try:
        r = subprocess.run(["git", "-C", root] + list(args), input=input, capture_output=True,
                           env=env or base_env(), timeout=LOCAL_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        say("ap-data: local git %s did not finish in %d s; nothing was written by it" % (args[0], LOCAL_TIMEOUT_S))
        return None
    except OSError as exc:
        say("ap-data: local git %s could not run: %s" % (args[0], exc))
        return None
    return r.stdout if r.returncode == 0 else None


OFFLINE_FILE = "agent_share_offline"
NO_ANSWER = ("could not read from remote", "unable to access", "could not resolve host", "connection refused",
             "connection timed out", "network is unreachable", "does not appear to be a git repository",
             "operation timed out")
_NET = {"down": False, "said": False}


def offline_path(root):
    return os.path.join(common_dir(root), OFFLINE_FILE)


def hhmm(epoch):
    return datetime.datetime.fromtimestamp(epoch).strftime("%H:%M")


def no_answer(r):
    """True when the remote gave no answer (a timeout, or git could not reach it). A refusal is an answer."""
    low = r.err.lower()
    if r.rc == 124 or any(w in low for w in NO_ANSWER):
        return True
    return r.rc == 128 and "couldn't find remote ref" not in low


def net(root, *args, env=None, mult=1):
    """A network git call: its own process group (killed whole on the timeout), one timeout, and the offline rules:
    no call after a no-answer in this command, none while the marker is younger than share_offline_min. The
    result has .offline (no answer, or skipped for it)."""
    skipped = Res(125, "", "network skipped")
    skipped.offline = True
    if _NET["down"]:
        return skipped
    marker = offline_path(root)
    minutes = agent_conf.CONSTANTS.get("share_offline_min", 5)
    try:
        stamp_t = os.stat(marker).st_mtime
    except OSError:
        stamp_t = None
    if stamp_t is not None and datetime.datetime.now().timestamp() - stamp_t < minutes * 60:
        _NET["down"] = True
        if not _NET["said"]:
            _NET["said"] = True
            say("ap-data: origin did not answer at %s; the network is skipped until %s, the commits wait"
                % (hhmm(stamp_t), hhmm(stamp_t + minutes * 60)))
        return skipped
    limit = timeout_s() * mult
    try:
        p = subprocess.Popen(["git", "-C", root] + list(args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, env=env or base_env(), start_new_session=True)
    except OSError as exc:
        r = Res(127, "", str(exc))
        r.offline = False
        return r
    try:
        out, err = p.communicate(timeout=limit)
        r = Res(p.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"))
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            p.communicate(timeout=3)
        except (subprocess.TimeoutExpired, OSError, ValueError):
            pass
        r = Res(124, "", "timed out")
    r.offline = no_answer(r) if not r.ok else False
    if r.offline:
        _NET["down"] = True
        why = "timed out after %ds" % limit if r.rc == 124 else (first_line(r.err) or "no answer")
        try:
            with open(marker, "w") as fh:
                fh.write("%s\n" % hhmm(datetime.datetime.now().timestamp()))
            os.utime(marker, None)
        except OSError:
            pass
        if not _NET["said"]:
            _NET["said"] = True
            say("ap-data: no answer from origin (%s); the network is skipped for %d minutes, the commits wait"
                % (why, minutes))
    else:
        try:
            os.remove(marker)
        except OSError:
            pass
    return r


def first_line(text):
    for line in (text or "").splitlines():
        line = line.strip()
        if line:
            return line[:120]
    return ""


def say(text):
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def is_repo(root):
    return os.path.isdir(root) and run(root, "rev-parse", "--git-dir").ok


def has_origin(root):
    return run(root, "remote", "get-url", "origin").ok


def tip(root, ref=LOCAL_REF):
    r = run(root, "rev-parse", "-q", "--verify", ref + "^{commit}")
    return r.out.strip() if r.ok else ""


def ancestor(root, a, b):
    return run(root, "merge-base", "--is-ancestor", a, b).ok


def tree_entries(root, commit):
    """name -> blob sha of a flat tree."""
    out = {}
    if not commit:
        return out
    r = run(root, "ls-tree", "-z", commit)
    for rec in r.out.split("\0"):
        if not rec or "\t" not in rec:
            continue
        meta, name = rec.split("\t", 1)
        parts = meta.split()
        if len(parts) == 3 and parts[1] == "blob":
            out[name] = parts[2]
    return out


def blob(root, commit, name):
    """The text of a file on a commit, None when it is not there."""
    if not commit:
        return None
    data = run_bytes(root, "show", "%s:%s" % (commit, name))
    return None if data is None else data.decode("utf-8", "surrogateescape")


# ------------------------------------------------------------------ facts


def read_conf(root):
    out = {}
    try:
        with open(os.path.join(root, CONF), encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                out[key.strip()] = value.strip()
    except OSError:
        pass
    return out


def place(root):
    """Where the history goes: ("data", ap-data) or ("tree", None). The one place that says it. A folder with no git
    (a plain-folder hub, hub-repo-mode) has no ap-data: always the tree."""
    if not os.path.exists(os.path.join(root, ".git")) or read_conf(root).get("task_place") == "tree":
        return ("tree", None)
    return ("data", DATA_BRANCH)


_MOVED = {}
IGNORE_MARK = "agent_completed.txt"


def moved(root):
    """True for a moved repo: the exact line agent_completed.txt in .gitignore (read first, cheap) and no agent file
    tracked in the main checkout. A repo that still tracks one behaves as before the data branch existed."""
    if root not in _MOVED:
        text = read_file(root, ".gitignore")
        ok = bool(text) and IGNORE_MARK in text.split("\n") and is_repo(root)
        if ok:
            ok = not run(root, "ls-files", "--", *AGENT_FILES).out.strip()
        _MOVED[root] = ok
    return _MOVED[root]


def active(root):
    return place(root)[0] == "data" and is_repo(root) and moved(root)


# ------------------------------------------------------------------ the kept copies


def kept_dir(root):
    return os.path.join(common_dir(root), "agent-files-kept")


def keep(root, *names):
    """Copy the working copies NAMES (default: the five) to <git common dir>/agent-files-kept/<file> in a moved
    repo. A file that is not there is skipped."""
    try:
        if not moved(root):
            return
        target = kept_dir(root)
        for n in names or AGENT_FILES:
            src = os.path.join(root, n)
            if os.path.isfile(src):
                os.makedirs(target, exist_ok=True)
                tmp = os.path.join(target, "%s.tmp.%d" % (n, os.getpid()))
                shutil.copyfile(src, tmp)
                os.replace(tmp, os.path.join(target, n))
    except OSError:
        pass


def saved_copies(root, name):
    """The saved copies of NAME as (mtime, file name, path), newest first."""
    out = []
    try:
        for n in os.listdir(kept_dir(root)):
            p = os.path.join(kept_dir(root), n)
            if n.startswith(name + ".before-") and os.path.isfile(p):
                out.append((os.path.getmtime(p), n, p))
    except OSError:
        pass
    return sorted(out, reverse=True)


def cmd_restore(root, name, arg=None):
    """A saved copy of NAME (the newest by default, or the one named, or --list) becomes the working copy and the
    kept copy; the current working copy is saved first as a new saved copy (never swept); committed like a write."""
    if name not in AGENT_FILES:
        sys.stderr.write("files restore: %s is not one of the agent files\n" % name)
        return 1
    if not moved(root):
        sys.stderr.write("files restore: this repo is not moved, there are no kept copies\n")
        return 1
    saved = saved_copies(root, name)
    if arg == "--list":
        for _, n, p in saved:
            try:
                with open(p, "rb") as f:
                    lines = len(f.read().splitlines())
            except OSError:
                lines = 0
            say("%s %d lines" % (n, lines))
        return 0
    if arg is not None:
        base = os.path.basename(arg)
        if os.path.dirname(arg) and os.path.realpath(os.path.dirname(arg)) != os.path.realpath(kept_dir(root)):
            base = ""
        hit = [x for x in saved if x[1] == base]
        if not hit:
            sys.stderr.write("files restore: no saved copy %s of %s\n" % (arg, name))
            return 1
        path = hit[0][2]
    elif saved:
        path = saved[0][2]
    else:
        sys.stderr.write("files restore: no saved copy of %s\n" % name)
        return 1
    work = os.path.join(root, name)
    new = None
    try:
        if os.path.isfile(work):
            os.makedirs(kept_dir(root), exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            new = os.path.join(kept_dir(root), "%s.before-%s" % (name, stamp))
            i = 0
            while os.path.exists(new):
                i += 1
                new = os.path.join(kept_dir(root), "%s.before-%s-%d" % (name, stamp, i))
            shutil.copy2(work, new)
        tmp = os.path.join(root, "%s.tmp.%d" % (name, os.getpid()))
        shutil.copyfile(path, tmp)
        os.replace(tmp, work)
    except OSError as e:
        sys.stderr.write("files restore: %s\n" % e)
        return 1
    keep(root, name)
    if new:
        say("restored %s from %s; the copy before it is saved as %s (undo: agent-file.sh files restore %s %s)"
            % (name, path, new, name, os.path.basename(new)))
    else:
        say("restored %s from %s; there was no working copy, nothing saved" % (name, path))
    try:
        commit(root, "files restore " + name)
    except Exception:
        pass
    return 0


# ------------------------------------------------------------------ files


def read_file(root, rel):
    try:
        with open(os.path.join(root, rel), encoding="utf-8", errors="surrogateescape", newline="") as fh:
            return fh.read()
    except OSError:
        return None


def write_file(path, text):
    tmp = "%s.tmp.%d" % (path, os.getpid())
    try:
        with open(tmp, "w", encoding="utf-8", errors="surrogateescape", newline="") as fh:
            fh.write(text)
        try:
            os.chmod(tmp, os.stat(path).st_mode & 0o7777)
        except OSError:
            pass
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def put_blob(root, text):
    out = run_bytes(root, "hash-object", "-w", "--no-filters", "--stdin", input=text.encode("utf-8", "surrogateescape"))
    return out.decode().strip() if out else ""


def make_commit(root, entries, parents, message):
    lines = "".join("100644 blob %s\t%s\n" % (sha, n) for n, sha in sorted(entries.items()))
    env = ident_env(root)
    t = run(root, "mktree", input=lines.encode("utf-8"), env=env)
    if not t.ok:
        return ""
    args = ["commit-tree", t.out.strip(), "-m", message]
    for p in parents:
        args += ["-p", p]
    c = run(root, *args, env=env)
    return c.out.strip() if c.ok else ""


def move_ref(root, new, old):
    return run(root, "update-ref", LOCAL_REF, new, old or "0" * 40).ok


# ------------------------------------------------------------------ the commit


def commit_core(root, message):
    """The history working copies that differ from the local tip go into one new commit. True when made."""
    local = tip(root)
    ents = tree_entries(root, local)
    new, changed = dict(ents), False
    for n in HISTORY_FILES:
        text = read_file(root, n)
        if text is None or (text == "" and n not in ents):
            continue
        sha = put_blob(root, text)
        if sha and ents.get(n) != sha:
            new[n] = sha
            changed = True
    if not changed:
        return False
    made = make_commit(root, new, [local] if local else [], message)
    return bool(made) and move_ref(root, made, local)


def why_text(r):
    line = first_line(r.err) or first_line(r.out) or "push failed"
    low = line.lower()
    if "identity" in low or "user.name" in low or "user.email" in low:
        line = "push failed"
    return line


def remote_moved(root):
    """Fetch origin's data branch and compare: True when its tip holds something the local tip lacks."""
    if not fetch(root):
        return False
    remote, local = tip(root, REMOTE_REF), tip(root)
    return bool(remote) and remote != local and not ancestor(root, remote, local)


def publish(root):
    """Push ap-data. A push that failed while a fetch shows the remote moved (git's words alone are not the test):
    sync, push again. Any other failure: one line. True when the push went through."""
    if not has_origin(root) or not tip(root):
        return True
    for turn in range(ROUNDS):
        r = net(root, "push", "-q", "origin", "%s:%s" % (LOCAL_REF, LOCAL_REF))
        if r.ok:
            return True
        if r.offline:
            return False
        if turn < ROUNDS - 1 and (remote_moved(root) or MOVED.search(r.err)):
            sync_core(root, "sync")
            continue
        say("%s: not pushed (%s); the next write pushes it" % (DATA_BRANCH, why_text(r)))
        return False
    return False


def commit(root, message):
    if active(root) and commit_core(root, message):
        publish(root)


# ------------------------------------------------------------------ the merge


def lines_of(text):
    return [l for l in (text or "").split("\n") if l != ""]


def join_lines(lines):
    return "".join(l + "\n" for l in lines)


def union_merge(base, ours, theirs):
    b, o, t = lines_of(base), lines_of(ours), lines_of(theirs)
    gone = (set(b) - set(o)) | (set(b) - set(t))
    seen = set(o)
    out = [l for l in o if l not in (set(b) - set(t))]
    for l in t:
        if l not in seen and l not in gone and l not in set(b):
            out.append(l)
            seen.add(l)
    return join_lines(out)


def merge_file(file_name, base, ours, theirs):
    base, ours, theirs = base or "", ours or "", theirs or ""
    if file_name == "agent_estimate.txt":
        return ours or theirs
    if ours == theirs or theirs == base:
        return ours
    if ours == base:
        return theirs
    return union_merge(base, ours, theirs)


def fetch(root):
    if not has_origin(root):
        return False
    return net(root, "fetch", "-q", "origin", "+%s:%s" % (LOCAL_REF, REMOTE_REF)).ok


def sync_core(root, message):
    """Fetch, merge into the working copies, commit. Returns True when new finished-task lines came in."""
    if not active(root):
        return False
    fetch(root)
    local, remote = tip(root), tip(root, REMOTE_REF)
    ents_l, ents_r = tree_entries(root, local), tree_entries(root, remote)
    base = ""
    if local and remote:
        if local == remote or ancestor(root, local, remote):
            base = local
        elif ancestor(root, remote, local):
            base = remote
        else:
            mb = run(root, "merge-base", local, remote)
            base = mb.out.strip() if mb.ok else ""
    new = dict(ents_r)
    new.update(ents_l)
    # an entry this version does not write (an older plugin still shares it): the remote's counts, also its removal,
    # unless only we differ from the merge base (a commit of the older version that was never pushed)
    ents_b = tree_entries(root, base)
    for n in set(new) - set(HISTORY_FILES):
        ours, theirs, before = ents_l.get(n), ents_r.get(n), ents_b.get(n)
        sha = ours if theirs == before and ours != before else theirs
        if sha:
            new[n] = sha
        else:
            del new[n]
    new_done = False
    for n in HISTORY_FILES:
        work = read_file(root, n)
        r_text, b_text = blob(root, remote, n), blob(root, base, n)
        result = merge_file(n, b_text, work, r_text)
        if result != (work or "") and not (work is None and result == ""):
            write_file(os.path.join(root, n), result)
            keep(root, n)
            if n == "agent_completed.txt" and set(lines_of(result)) - set(lines_of(work)):
                new_done = True
        if result != "" or n in new:
            sha = put_blob(root, result)
            if sha:
                new[n] = sha
    if remote and (not local or ancestor(root, local, remote)):
        if new == ents_r:
            if local != remote:
                move_ref(root, remote, local)
        else:
            made = make_commit(root, new, [remote], message)
            if made:
                move_ref(root, made, local)
    elif remote and ancestor(root, remote, local):
        if new != ents_l:
            made = make_commit(root, new, [local], message)
            if made:
                move_ref(root, made, local)
    elif remote:
        made = make_commit(root, new, [local, remote], message)
        if made:
            move_ref(root, made, local)
    elif local:
        if new != ents_l:
            made = make_commit(root, new, [local], message)
            if made:
                move_ref(root, made, local)
    elif new:
        made = make_commit(root, new, [], message)
        if made:
            move_ref(root, made, "")
    return new_done


def sync(root, message="files sync"):
    if not active(root):
        return
    sync_core(root, message)
    local = tip(root)
    if local and has_origin(root) and local != tip(root, REMOTE_REF):
        publish(root)


# ------------------------------------------------------------------ show, ignore, set


def cmd_show(root):
    kind, branch = place(root)
    say("files: place=%s" % (branch or "tree"))
    if kind == "data":
        shared = HISTORY_FILES
    elif os.path.exists(os.path.join(root, ".git")):
        shared = tuple(n for n in AGENT_FILES if n != "agent_worktree.txt")     # they stay in the code tree
    else:
        shared = ()
    for n in AGENT_FILES:
        say("%s: %s" % (n, "in git" if n in shared else "local"))
    return 0


def ignore(root):
    """The five agent-file lines of .gitignore by the place. True when the file changed."""
    path = os.path.join(root, ".gitignore")
    text = read_file(root, ".gitignore")
    kind = place(root)[0]
    if text is None:
        if kind == "tree":
            return False
        text = ""
    items = text.split("\n")
    if items and items[-1] == "":
        items.pop()
    if kind == "data":
        missing = [n for n in AGENT_FILES if n not in items]
        if not missing:
            return False
        items += missing
    else:
        kept = [l for l in items if l not in AGENT_FILES]
        if len(kept) == len(items):
            return False
        items = kept
    write_file(path, join_lines(items) if items else "")
    return True


def put_fact(root, key, value):
    """The line in agent_repo.conf: replaced in place, else appended. True when the file changed."""
    path = os.path.join(root, CONF)
    old = read_file(root, CONF)
    pat = re.compile(r"^\s*%s\s*=.*$" % re.escape(key))
    new_line = "%s=%s" % (key, value)
    if old is None:
        text = new_line + "\n"
    else:
        parts = old.split("\n")
        hit = [i for i, l in enumerate(parts) if pat.match(l)]
        if hit:
            if parts[hit[0]] == new_line and len(hit) == 1:
                return False
            parts[hit[0]] = new_line
            for i in reversed(hit[1:]):
                del parts[i]
            text = "\n".join(parts)
        else:
            text = old + ("" if old == "" or old.endswith("\n") else "\n") + new_line + "\n"
    write_file(path, text)
    return True


def commit_conf(root, message):
    """One code-branch commit of agent_repo.conf; the repo's own hooks run. False (and one line) when refused."""
    if not is_repo(root):
        return True
    if not run(root, "status", "--porcelain", "--", CONF).out.strip():
        return True
    run(root, "add", "--", CONF)
    r = run(root, "commit", "-q", "--only", "-m", message, "--", CONF, env=ident_env(root))
    if not r.ok:
        run(root, "reset", "-q", "--", CONF)
        say("%s: not committed (%s)" % (CONF, why_text(r)))
        return False
    return True


def restore_conf(root, old):
    """Put agent_repo.conf back as it was (a commit was refused)."""
    path = os.path.join(root, CONF)
    if old is None:
        try:
            os.remove(path)
        except OSError:
            pass
    else:
        write_file(path, old)


def cmd_set(root, args):
    flags = [a for a in args if a.startswith("--")]
    rest = [a for a in args if not a.startswith("--")]
    if len(rest) != 2 or any(f != "--no-commit" for f in flags):
        sys.stderr.write("files set: usage: files set task_place <data|tree> [--no-commit]\n")
        return 1
    key, value = rest
    if key != "task_place" or value not in TASK_PLACE_VALUES:
        sys.stderr.write("files set: %s cannot be %s (only task_place: data, tree)\n" % (key, value))
        return 1
    old = read_file(root, CONF)
    put_fact(root, key, value)
    if not flags and not commit_conf(root, "agent-files: %s=%s" % (key, value)):
        restore_conf(root, old)
        return 1
    say("files set: %s=%s" % (key, value))
    return 0


# ------------------------------------------------------------------ move


def in_main_checkout(root):
    top = run(os.getcwd(), "rev-parse", "--show-toplevel").out.strip()
    return bool(top) and os.path.realpath(top) == os.path.realpath(root)


def tracked(root, n):
    return bool(run(root, "ls-files", "--", n).out.strip())


def common_dir(root):
    return run(root, "rev-parse", "--path-format=absolute", "--git-common-dir").out.strip()


def stamp():
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def read_bytes(path):
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return None


def move(root):
    if not os.path.exists(os.path.join(root, ".git")):
        sys.stderr.write("files move: no git in %s (a plain folder): the agent files stay in the folder\n" % root)
        return 1
    if place(root)[0] == "tree":
        say("files move: the task files stay in the code tree (task_place=tree), nothing moves")
        return 0
    if not is_repo(root):
        sys.stderr.write("files move: %s is not a git repository\n" % root)
        return 1
    if not in_main_checkout(root):
        sys.stderr.write("files move: run it in the main checkout (%s)\n" % root)
        return 1
    if os.path.exists(os.path.join(run(root, "rev-parse", "--path-format=absolute", "--git-dir").out.strip(), "MERGE_HEAD")):
        sys.stderr.write("files move: a merge is in progress; nothing moved\n")
        return 1
    staged = [p for p in run(root, "diff", "--cached", "--name-only", "--no-renames", "-z").out.split("\0")
              if p and p not in AGENT_FILES]
    if staged:
        sys.stderr.write("files move: the index has staged changes (%s); commit or unstage them first, nothing moved\n"
                         % staged[0])
        return 1
    kept_dir = os.path.join(common_dir(root), "agent-files-kept")
    was_moved = moved(root)
    ts = stamp()
    changed = set()
    pulled = False

    # (1) the code branch's upstream is ahead: keep the content, pull, put the content back
    up = run(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}")
    if up.ok:
        net(root, "fetch", "-q")
        ahead = run(root, "rev-list", "--count", "HEAD..@{upstream}").out.strip()
        if ahead.isdigit() and int(ahead) > 0:
            memory = {}
            for n in AGENT_FILES:
                data = read_bytes(os.path.join(root, n))
                if data is not None:
                    memory[n] = data
                    os.makedirs(kept_dir, exist_ok=True)
                    with open(os.path.join(kept_dir, "%s.%s-pull" % (n, ts)), "wb") as fh:
                        fh.write(data)
            for n in memory:
                if tracked(root, n):
                    run(root, "checkout", "HEAD", "--", n)
            r = net(root, "pull", "--no-rebase", "--no-edit", "-q", mult=3, env=ident_env(root))
            for n, data in memory.items():
                with open(os.path.join(root, n), "wb") as fh:
                    fh.write(data)
            if not r.ok:
                sys.stderr.write("files move: pull failed: %s\n" % (first_line(r.err) or first_line(r.out) or "git refused"))
                return 1
            pulled = True

    # (2) every tracked agent file leaves the code branch, content kept
    for n in AGENT_FILES:
        if not tracked(root, n):
            continue
        path = os.path.join(root, n)
        if os.path.isfile(path):
            os.makedirs(kept_dir, exist_ok=True)
            shutil.copy2(path, os.path.join(kept_dir, "%s.%s" % (n, ts)))
        run(root, "rm", "--cached", "-q", "-f", "--", n)
        changed.add(n)
    old_ignore = read_file(root, ".gitignore")
    ignored_changed = ignore(root)
    _MOVED.pop(root, None)
    if ignored_changed:
        run(root, "add", "--", ".gitignore")
    committed = False
    if run(root, "diff", "--cached", "--quiet").rc == 1:
        r = run(root, "commit", "-q", "-m", "agent-files: the agent files leave the code branch",
                env=ident_env(root))
        if not r.ok:
            # the repo's own hook refused: the move is not done, the index and .gitignore are put back
            run(root, "reset", "-q", "--", ".gitignore", *AGENT_FILES)
            if old_ignore is None:
                try:
                    os.remove(os.path.join(root, ".gitignore"))
                except OSError:
                    pass
            elif ignored_changed:
                write_file(os.path.join(root, ".gitignore"), old_ignore)
            _MOVED.pop(root, None)
            sys.stderr.write("files move: commit failed: %s\n" % why_text(r))
            return 1
        committed = True

    # (3) the history onto ap-data, synced with origin's, created when missing, pushed
    before = tree_entries(root, tip(root))
    sync(root, "files move")
    after = tree_entries(root, tip(root))
    for n in HISTORY_FILES:
        if before.get(n) != after.get(n):
            changed.add(n)

    for n in (AGENT_FILES if not was_moved else sorted(changed)):
        keep(root, n)
    for n in AGENT_FILES:
        state = "in git" if n in HISTORY_FILES else "local"
        if n in HISTORY_FILES and n not in after and not os.path.exists(os.path.join(root, n)):
            say("%s: missing" % n)
        elif n in changed:
            if n in HISTORY_FILES:
                say("%s: in git (on %s)" % (n, DATA_BRANCH))
            else:
                say("%s: local (out of the code branch; a copy is in agent-files-kept)" % n)
        else:
            say("%s: %s (already)" % (n, state))
    if changed or pulled or ignored_changed or committed:
        say("files move: done")
    else:
        say("files move: nothing changed")
    return 0


# ------------------------------------------------------------------ main


def main(argv):
    if len(argv) < 2:
        sys.stderr.write("usage: agent_share.py <project root> show|commit|sync|set|ignore|move|restore|name|place ...\n")
        return 2
    root, cmd, rest = os.path.realpath(argv[0]), argv[1], argv[2:]
    if cmd == "show":
        return cmd_show(root)
    if cmd == "commit":
        commit(root, rest[0] if rest else "agent-files")
        return 0
    if cmd == "sync":
        sync(root)
        return 0
    if cmd == "set":
        return cmd_set(root, rest)
    if cmd == "ignore":
        ignore(root)
        return 0
    if cmd == "move":
        return move(root)
    if cmd == "restore":
        return cmd_restore(root, rest[0], rest[1] if len(rest) == 2 else None) if len(rest) in (1, 2) else 2
    if cmd == "name":
        say(agent_conf.user_name(root))
        return 0
    if cmd == "place":
        kind, branch = place(root)
        say("%s %s" % (kind, branch) if branch else kind)
        return 0
    sys.stderr.write("agent_share.py: unknown command %s\n" % cmd)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except BrokenPipeError:
        sys.exit(1)
