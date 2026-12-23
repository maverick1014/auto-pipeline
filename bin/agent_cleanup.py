#!/usr/bin/env python3
"""agent_cleanup.py - the logic of bin/agent-cleanup.sh (python3 stdlib only).

Run by the bash entry, never by hand:

    agent_cleanup.py --root <PROJECT_ROOT> --plugin <PLUGIN_ROOT>
                     --kind orca|plain|cloud|auto [--apply] [--short]

One mechanical sweep: finished worktrees and branches, dead panes, done panes
of finished tasks (every agent there in state "done", the task closed or its
branch merged; else one kept row), leftover pipeline processes. Every
external call goes through run(): its own process
group, no stdin, a timeout, and a kill of the whole group when cut off. A
failed call is a result, never an exception out of this file.
"""

import fnmatch
import json
import os
import re
import signal
import subprocess
import sys
import time

BUSY = ("working", "permission")
# One list of branches that are never removed, here or on origin (the CEO bug: origin/production sat at main's
# commit, counted as merged, was deleted, and a host built the server from it). Names, then fnmatch patterns.
SQUASH_TREE_COMMITS = 200    # first-parent commits of main checked for an equal tree
PROTECTED = ("main", "master", "production", "prod", "staging", "stage", "release", "deploy", "gh-pages", "develop")
PROTECTED_PATTERNS = ("release-*", "release/*", "deploy-*", "deploy/*", "ap-main-*",
                      "production*", "prod-*", "prod/*", "staging*", "stage-*")   # matched without case
GH_PR_RECENT_DAYS = 7
UNUSED_PANE_MIN = 30

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
try:
    import agent_guard as G          # the LAUNCH record parse, the lock and the rewrite of the guard
except Exception:                    # a sweep never fails for it
    G = None
try:
    import agent_conf
    UNUSED_PANE_MIN = agent_conf.CONSTANTS.get("unused_pane_min", UNUSED_PANE_MIN)
except Exception:
    pass


# ---------------------------------------------------------------- calls


class Res(object):
    """What one external call gave back."""

    def __init__(self, rc=None, out="", err="", timed_out=False):
        self.rc = rc
        self.out = out
        self.err = err
        self.timed_out = timed_out

    @property
    def ok(self):
        return self.rc == 0 and not self.timed_out


def _dec(data):
    if isinstance(data, bytes):
        return data.decode("utf-8", "replace")
    return data or ""


def _kill(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        try:
            proc.kill()
        except OSError:
            pass


def run(argv, cwd=None, timeout=5.0, env=None):
    """Run argv in its own session; wait `timeout` seconds; never raise."""
    try:
        proc = subprocess.Popen(argv, cwd=cwd, env=env,
                                stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE,
                                start_new_session=True)
    except Exception as exc:  # missing program, bad cwd, ...
        return Res(None, "", str(exc))
    try:
        out, err = proc.communicate(timeout=timeout)
        return Res(proc.returncode, _dec(out), _dec(err))
    except subprocess.TimeoutExpired:
        _kill(proc)
        try:
            out, err = proc.communicate(timeout=2)
        except Exception:
            out = err = b""
            for pipe in (proc.stdout, proc.stderr):
                try:
                    pipe.close()
                except Exception:
                    pass
        return Res(None, _dec(out), _dec(err), True)
    except Exception as exc:
        _kill(proc)
        return Res(None, "", str(exc))


# ---------------------------------------------------------------- helpers


def real(path):
    return os.path.realpath(path) if path else ""


def list_complete(data):
    """False when an orca terminal list may be truncated or malformed: then it is unknown."""
    res = data.get("result") if isinstance(data, dict) else None
    if not isinstance(res, dict):
        return False
    terms = res.get("terminals")
    if not isinstance(terms, list) or res.get("truncated"):
        return False
    total = res.get("totalCount")
    if isinstance(total, int) and not isinstance(total, bool) and total > len(terms):
        return False
    return True


def items(data, key):
    """result.<key> of an orca answer, as a list of dicts (else empty)."""
    res = data.get("result") if isinstance(data, dict) else None
    val = res.get(key) if isinstance(res, dict) else None
    if not isinstance(val, list):
        return []
    return [x for x in val if isinstance(x, dict)]


def strip_heads(ref):
    if ref and ref.startswith("refs/heads/"):
        return ref[len("refs/heads/"):]
    return ref or None


def parse_worktrees(text):
    rows = []
    cur = None
    for line in text.splitlines():
        if line.startswith("worktree "):
            cur = {"path": line[len("worktree "):], "head": "", "branch": None,
                   "prunable": False}
            rows.append(cur)
        elif cur is None:
            continue
        elif line.startswith("HEAD "):
            cur["head"] = line[len("HEAD "):].strip()
        elif line.startswith("branch "):
            cur["branch"] = strip_heads(line[len("branch "):].strip())
        elif line.startswith("prunable"):
            cur["prunable"] = True
    return rows


SUGGEST = (
    ("not orca", "remove it by hand when the work is done"),
    ("no branch", "check out a branch in it, or remove it by hand"),
    ("live agent", "wait for the agent to stop, then run the sweep again"),
    ("registered", "finish the task, then agent-file.sh worktree rm <path>"),
    ("uncommitted changes", "commit or discard the changes"),
    ("unpushed", "push the branch"),
    ("unmerged", "merge it into the working branch, or remove it by hand"),
    ("no own commits", "commit work on it, or remove it by hand"),
    ("orca unreachable", "start Orca, then run the sweep again"),
    ("folder missing", "git worktree prune"),
    ("remove failed", "remove it by hand: git worktree remove <path>"),
    ("check failed", "run the sweep again"),
)


def suggestion(reasons, path):
    first = reasons[0] if reasons else ""
    for key, text in SUGGEST:
        if first.startswith(key):
            return text.replace("<path>", path)
    return "look at it by hand"


# ---------------------------------------------------------------- the sweep


class Sweep(object):
    def __init__(self, root, plugin, kind, apply_, short):
        self.root = root
        self._wb = None
        self._prod = None
        self._head = None
        self._globs = None
        self._bad = None
        self._deploy = ""
        self._tasks = None
        self._ups = None
        self._data = None
        self.plugin = plugin
        self.kind = kind
        self.apply = apply_
        self.short = short
        try:
            t = float(os.environ.get("AGENT_CLEANUP_TIMEOUT") or 5)
        except ValueError:
            t = 5.0
        self.t = t if t > 0 else 5.0
        self.env = dict(os.environ, GIT_TERMINAL_PROMPT="0")

        self.lines = []      # removed / closed / stopped lines
        self.notes = []      # (text, quiet_in_short)
        self.kept = []       # (what, where, why, suggestion)
        self.n = 0           # removed + closed + stopped (would, in list mode)

        self.base_ok = False
        self.wts = []        # git worktree list rows, [0] is the main checkout
        self.wts_ok = False
        self.removed_paths = set()
        self.close_tried = set()   # (machine, handle) of every pane close tried
        self.origin_refs = {}    # branch name -> tip, refs/remotes/origin
        self.local_refs = {}     # branch name -> tip, refs/heads
        self._trees = None       # trees of the main line (squash check)
        self.merged = set()      # full refnames reachable from origin/main
        self.first_parent = None
        self.registered_lines = []

        self.list_ok = False
        self.ps_ok = False
        self.repo_id = None
        self.project_id = None
        self.managed = set()     # real paths of this repo's orca worktrees
        self.local_rows = []
        self.ps = {}
        self.terminals = []
        self.term_ok = False
        self.env_list_ok = True
        self.launch_recs = []    # (folder, gitdir, record dict) of every LAUNCH record
        self.launch_ok = False
        self.machines = []       # reachable paired machines
        self.unreachable = []

    # ---- calls

    def git(self, *args, **kw):
        t = self.t * (3 if kw.get("long") else 1)
        return run(["git"] + list(args), cwd=self.root, timeout=t,
                   env=self.env)

    def orca(self, args, machine=None):
        argv = ["orca"] + list(args)
        if machine:
            argv += ["--environment", machine]
        res = run(argv, cwd=self.root, timeout=self.t, env=self.env)
        data = None
        if res.out.strip():
            try:
                data = json.loads(res.out)
            except ValueError:
                data = None
        good = res.ok and not (isinstance(data, dict)
                               and data.get("ok") is False)
        return good, data

    def orca_read(self, args, machine=None):
        """The parsed answer of a read call, or None when it failed."""
        good, data = self.orca(args, machine)
        if not good or not isinstance(data, dict):
            return None
        return data

    def orca_act(self, args, machine=None):
        return self.orca(args, machine)[0]

    # ---- notes and rows

    def note(self, text, quiet=False):
        self.notes.append((text, quiet))

    def keep(self, what, where, why, sug):
        self.kept.append((what, where, why, sug))

    # ---- the working branch (C47)

    def leave_alone(self, branch):
        """True for a branch the sweep never lists nor deletes: main/release, the stored working branch, and any
        branch that starts with the setting's prefix before <name> (default ap-main-), local or origin."""
        if not branch:
            return False
        if self.name_reason(branch):
            return True
        if branch == self.data_branch():
            return True
        if self._wb is None:
            wb, prefix = "", "ap-main-"
            try:
                wb = agent_conf.working_branch(self.root) or ""
                setting = str(agent_conf.get("working_branch")).strip()
                if "<name>" in setting:
                    prefix = setting.split("<name>")[0]
                elif setting:
                    prefix = ""
            except Exception:
                pass
            self._wb = (wb, prefix)
        wb, prefix = self._wb
        # the default prefix is kept whatever this clone's setting is: another person's ap-main-<name> stays
        return branch == wb or branch.startswith("ap-main-") or bool(prefix and branch.startswith(prefix))

    def name_reason(self, branch):
        """Why a branch is never removed by its name alone (the list, the repo's production branch, what origin/HEAD
        points to, the repo fact protect_branches), else ''."""
        if branch.lower() == self.production().lower():
            return "production branch"
        low = branch.lower()
        if low in PROTECTED or any(fnmatch.fnmatchcase(low, g) for g in PROTECTED_PATTERNS):
            return "deploy branch"
        if self._head is None:
            res = self.git("symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD")
            self._head = res.out.strip()[len("origin/"):] if res.ok and res.out.startswith("origin/") else ""
        if self._head and branch == self._head:
            return "origin/HEAD"
        if self._globs is None:
            self._globs = []
            try:
                conf = agent_conf.repo_conf(self.root)[0]
                if conf.get("deploy_branch"):
                    self._deploy = conf["deploy_branch"].strip()
                self._globs = [g.strip() for g in str(conf.get("protect_branches", "")).split(",") if g.strip()]
            except Exception:
                pass
        if self._deploy and low == self._deploy.lower():
            return "deploy branch"
        if any(fnmatch.fnmatchcase(low, g.lower()) for g in self._globs):
            return "protect_branches"
        return ""

    def unreadable(self):
        """The inputs of the protection that could not be read (a missing file is fine, an unreadable one is not).
        Any of them: every origin branch is kept this run."""
        if self._bad is None:
            bad = []
            for name in ("agent_repo.conf", "agent_todo.txt"):
                path = os.path.join(self.root, name)
                if os.path.exists(path):
                    try:
                        with open(path, "rb") as fh:
                            fh.read()
                    except OSError:
                        bad.append(name)
            try:
                if not agent_conf.production_branch(self.root):
                    bad.append("production branch")
            except Exception:
                bad.append("production branch")
            res = self.git("symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD")
            if res.timed_out or res.rc not in (0, 1):
                bad.append("origin/HEAD")
            try:
                agent_conf.repo_conf(self.root)
            except Exception:
                bad.append("agent_repo.conf")
            if self.first_parent_set() is False:
                bad.append("origin/main history")
            self._bad = bad
            for what in bad:
                self.note("cleanup: %s unreadable: kept every origin branch" % what)
        return self._bad

    def open_tasks(self):
        """(branch names a todo line says are open task branches, branch names a todo line names as base)."""
        if self._tasks is None:
            own, bases = set(), set()
            for f in self.read_fields("agent_todo.txt"):
                if not f or not f[0]:
                    continue
                own.add(f[0])
                for item in f[1:]:
                    m = re.match(r"^(base|branch)\s+(\S+)$", item)
                    if m:
                        (bases if m.group(1) == "base" else own).add(m.group(2))
            self._tasks = (own, bases)
        return self._tasks

    def stacked_on(self, branch, tip):
        """Why an open task builds on this branch (a base field, its upstream, or the merge-base), else ''."""
        own, bases = self.open_tasks()
        if branch in bases:
            return "base of an open task"
        if branch in own:
            return "open task branch"
        if self._ups is None:
            self._ups = {}
            res = self.git("for-each-ref", "--format=%(refname:short) %(upstream:short)", "refs/heads")
            for line in res.out.splitlines() if res.ok else []:
                parts = line.split()
                if len(parts) == 2 and parts[1].startswith("origin/"):
                    self._ups[parts[0]] = parts[1][len("origin/"):]
        bases_ref = ["refs/remotes/origin/main"]
        wbr = self.wb_ref()
        if wbr:
            bases_ref.append(wbr)
        for t in sorted(own):
            if t == branch:
                continue
            if self._ups.get(t) == branch and t != branch:
                return "upstream of open task %s" % t
            for tref in ("refs/heads/" + t, "refs/remotes/origin/" + t):
                if not self.git("rev-parse", "--verify", "-q", tref).ok:
                    continue
                for b in bases_ref:
                    mb = self.git("merge-base", tref, b)
                    if mb.ok and tip and mb.out.strip() == tip:
                        return "base of open task %s" % t
        return ""

    def pr_reason(self, branch, copies, tip):
        """An open PR keeps the branch. gh missing or not signed in: kept when pushed in the last 7 days."""
        if "origin" not in copies:
            return ""
        gh = os.environ.get("AGENT_CLEANUP_GH") or "gh"
        answered = True
        for flag in ("--head", "--base"):    # --base: a stacked PR targets this branch
            res = run([gh, "pr", "list", flag, branch, "--state", "open", "--json", "number"],
                      cwd=self.root, timeout=self.t * 3, env=self.env)
            try:
                if not res.ok:
                    raise ValueError("gh failed")
                if json.loads(res.out or "[]"):
                    return "open PR" if flag == "--head" else "base of an open PR"
            except ValueError:
                answered = False
                break
        if answered:
            return ""
        t = self.git("log", "-1", "--format=%ct", "refs/remotes/origin/" + branch)
        try:
            age = time.time() - float(t.out.strip())
        except ValueError:
            return "gh unavailable, tip age unknown"
        if age < GH_PR_RECENT_DAYS * 86400:
            self.note("gh unavailable: branches pushed in the last %d days are kept" % GH_PR_RECENT_DAYS, quiet=True)
            return "gh unavailable, pushed in the last %d days" % GH_PR_RECENT_DAYS
        return ""

    def keep_reason(self, branch, copies, worktree=True):
        """Why a branch about to be removed stays, else ''. When in doubt it stays."""
        why = self.name_reason(branch)
        if why:
            return why
        if "origin" in copies and self.unreadable():
            return "inputs unreadable"
        tip = self.origin_refs.get(branch) or self.local_refs.get(branch)
        why = self.stacked_on(branch, tip)
        if why:
            return why
        if "origin" in copies:
            fp = self.first_parent_set()
            if fp and self.origin_refs.get(branch) in fp:
                return "tip on main line"
        if worktree and any(w.get("branch") == branch for w in self.wts):
            return "worktree"
        for machine in self.machines:
            if branch in machine["branches"]:
                return "worktree on %s" % machine["name"]
        return self.pr_reason(branch, copies, tip)

    def data_branch(self):
        """The configured data branch (agent_conf data_branch, default ap-data): it has its own history, never
        merged nor removed."""
        if self._data is None:
            self._data = "ap-data"
            try:
                import agent_share
                self._data = agent_share.branch(self.root) or "ap-data"
            except Exception:
                pass
        return self._data

    def production(self):
        """The production branch (G1, F13): the one function agent_conf.production_branch."""
        if self._prod is None:
            try:
                self._prod = agent_conf.production_branch(self.root) or "main"
            except Exception:
                self._prod = "main"
        return self._prod

    def wb_ref(self):
        """refs/remotes/origin/<stored working branch> when it exists, else ''."""
        self.leave_alone("x")
        wb = self._wb[0]
        if wb and self.git("rev-parse", "--verify", "-q", "refs/remotes/origin/%s^{commit}" % wb).ok:
            return "refs/remotes/origin/" + wb
        return ""

    def in_base(self, head):
        """The commit is in origin/main or in origin/<working branch>."""
        if self.git("merge-base", "--is-ancestor", head, "refs/remotes/origin/main").ok:
            return True
        wbr = self.wb_ref()
        return bool(wbr) and self.git("merge-base", "--is-ancestor", head, wbr).ok

    # ---- the base

    def base(self):
        if not self.git("remote", "get-url", "origin").ok:
            self.note("no origin/main: worktrees and branches not checked",
                      quiet=True)
            return
        fetched = self.git("fetch", "--prune", "origin", long=True)
        tip = self.git("rev-parse", "--verify", "-q",
                       "refs/remotes/origin/main^{commit}")
        if not tip.ok:
            self.note("no origin/main: worktrees and branches not checked",
                      quiet=True)
            return
        if not fetched.ok:
            self.note("fetch failed, checked against the last known "
                      "origin/main")
        self.base_ok = True

        refs = self.git("for-each-ref",
                        "--format=%(refname) %(objectname)",
                        "refs/heads", "refs/remotes/origin")
        if refs.ok:
            for line in refs.out.splitlines():
                parts = line.split()
                if len(parts) != 2:
                    continue
                name, sha = parts
                if name.startswith("refs/heads/"):
                    self.local_refs[name[len("refs/heads/"):]] = sha
                elif name.startswith("refs/remotes/origin/"):
                    short = name[len("refs/remotes/origin/"):]
                    if short != "HEAD":
                        self.origin_refs[short] = sha
        merged = self.git("for-each-ref", "--format=%(refname)",
                          "--merged=refs/remotes/origin/main",
                          "refs/heads", "refs/remotes/origin")
        if merged.ok:
            self.merged = set(merged.out.split())
            wbr = self.wb_ref()
            if wbr:
                more = self.git("for-each-ref", "--format=%(refname)", "--merged=" + wbr,
                                "refs/heads", "refs/remotes/origin")
                if more.ok:
                    self.merged |= set(more.out.split())
        else:
            self.base_ok = False
            self.note("branch check failed: worktrees and branches not "
                      "checked")

    def first_parent_set(self):
        if self.first_parent is None:
            res = self.git("rev-list", "--first-parent",
                           "refs/remotes/origin/main", long=True)
            self.first_parent = set(res.out.split()) if res.ok else False
            wbr = self.wb_ref()
            if wbr and self.first_parent is not False:
                more = self.git("rev-list", "--first-parent", wbr, long=True)
                if more.ok:
                    self.first_parent |= set(more.out.split())
        return self.first_parent

    def main_line_trees(self):
        """The trees of the last SQUASH_TREE_COMMITS first-parent commits of origin/main and the working branch;
        False when they cannot be read."""
        if self._trees is None:
            refs = ["refs/remotes/origin/main"]
            wbr = self.wb_ref()
            if wbr:
                refs.append(wbr)
            trees = set()
            for ref in refs:
                res = self.git("log", "--first-parent", "-n", str(SQUASH_TREE_COMMITS), "--format=%T", ref, long=True)
                if not res.ok:
                    trees = False
                    break
                trees |= set(res.out.split())
            self._trees = trees
        return self._trees

    def squash_reason(self, branch, copies):
        """Why a branch that is not an ancestor of main counts as merged anyway (squash or rebase merge), else ''.
        (a) gh shows a MERGED PR whose last commit is the branch tip; (b) the tip's tree is the tree of a recent
        commit on the first-parent line of origin/main or the working branch. Any doubt: ''."""
        tips = []
        if "local" in copies:
            tips.append(self.local_refs.get(branch))
        if "origin" in copies:
            tips.append(self.origin_refs.get(branch))
        if not tips or not all(tips):
            return ""
        gh = os.environ.get("AGENT_CLEANUP_GH") or "gh"
        res = run([gh, "pr", "list", "--state", "merged", "--head", branch, "--json", "number,mergeCommit"],
                  cwd=self.root, timeout=self.t * 3, env=self.env)
        try:
            if not res.ok:
                raise ValueError("gh failed")
            prs = json.loads(res.out or "[]")
            prs = sorted((p for p in prs if isinstance(p, dict) and isinstance(p.get("number"), int)),
                         key=lambda p: -p["number"])
        except (ValueError, TypeError):
            prs = []
        for pr in prs:
            view = run([gh, "pr", "view", str(pr["number"]), "--json", "headRefOid"],
                       cwd=self.root, timeout=self.t * 3, env=self.env)
            try:
                oid = json.loads(view.out)["headRefOid"] if view.ok else ""
            except (ValueError, TypeError, KeyError):
                oid = ""
            if oid and all(t == oid for t in tips):
                mc = pr.get("mergeCommit")
                mc = mc.get("oid") if isinstance(mc, dict) else ""
                kind = "merged"
                if mc:
                    par = self.git("rev-list", "--parents", "-n", "1", mc)
                    if par.ok and len(par.out.split()) == 2:
                        kind = "squash"
                return "merged (PR #%d %s)" % (pr["number"], kind)
        trees = self.main_line_trees()
        if trees:
            for tip in tips:
                t = self.git("rev-parse", "--verify", "-q", tip + "^{tree}")
                if not t.ok or t.out.strip() not in trees:
                    return ""
            return "merged (tree equals a main commit)"
        return ""

    # ---- gathering

    def gather_git(self):
        res = self.git("worktree", "list", "--porcelain")
        if res.ok:
            self.wts = parse_worktrees(res.out)
            self.wts_ok = bool(self.wts)
        path = os.path.join(self.root, "agent_worktree.txt")
        try:
            with open(path) as fh:
                self.registered_lines = [l.rstrip("\n") for l in fh]
        except (OSError, UnicodeDecodeError):
            self.registered_lines = []

    def gather_orca(self):
        if self.kind != "orca":
            return
        lst = self.orca_read(["worktree", "list", "--json"])
        ps = self.orca_read(["worktree", "ps", "--json"])
        terms = self.orca_read(["terminal", "list", "--json"])
        self.list_ok = lst is not None
        self.ps_ok = ps is not None
        self.term_ok = terms is not None and list_complete(terms)
        if lst is None:
            self.note("orca not answering: worktrees and panes not checked")
        root = real(self.root)
        self.local_rows = items(lst, "worktrees")
        for row in self.local_rows:
            if real(row.get("path")) == root:
                self.repo_id = row.get("repoId")
                self.project_id = row.get("projectId")
        for row in self.local_rows:
            if (self.repo_id and row.get("repoId") == self.repo_id
                    and not row.get("isMainWorktree")
                    and real(row.get("path")) != root):
                self.managed.add(real(row.get("path")))
        self.ps = self.states(ps, True)
        self.terminals = items(terms, "terminals")

        envs = self.orca_read(["environment", "list", "--json"])
        if envs is None:
            self.env_list_ok = False
            return
        for env in items(envs, "environments"):
            name = env.get("name")
            if name:
                self.gather_machine(str(name))

    @staticmethod
    def states(data, local):
        out = {}
        for row in items(data, "worktrees"):
            path = row.get("path")
            if not path:
                continue
            key = real(path) if local else os.path.normpath(path)
            for agent in row.get("agents") or []:
                state = agent.get("state") if isinstance(agent, dict) else agent
                out.setdefault(key, []).append(str(state))
        return out

    def gather_machine(self, name):
        lst = self.orca_read(["worktree", "list", "--json"], name)
        ps = self.orca_read(["worktree", "ps", "--json"], name) \
            if lst is not None else None
        terms = self.orca_read(["terminal", "list", "--json"], name) \
            if ps is not None else None
        if lst is None or ps is None or terms is None:
            self.unreachable.append(name)
            self.note("%s unreachable, not checked" % name)
            return
        rows = []
        repo_ids = set()
        for row in items(lst, "worktrees"):
            if (self.project_id
                    and row.get("projectId") == self.project_id):
                rows.append(row)
                if row.get("repoId"):
                    repo_ids.add(row.get("repoId"))
        self.machines.append({
            "name": name,
            "rows": rows,
            "repo_ids": repo_ids,
            "paths": set(os.path.normpath(r.get("path") or "") for r in rows),
            "mains": set(os.path.normpath(r.get("path") or "") for r in rows
                         if r.get("isMainWorktree")),
            "ps": self.states(ps, False),
            "term_ok": list_complete(terms),
            "terminals": items(terms, "terminals"),
            "branches": set(strip_heads(r.get("branch")) for r in rows
                            if r.get("branch")),
        })

    # ---- the reasons a worktree is kept

    def registered(self, path):
        """(reasons, literal first fields) of this path's agent_worktree.txt
        lines."""
        reasons = []
        literals = []
        want = real(path)
        for line in self.registered_lines:
            parts = line.split(" | ")
            if not parts or not parts[0] or real(parts[0]) != want:
                continue
            if parts[0] not in literals:
                literals.append(parts[0])
            second = parts[1] if len(parts) > 1 else ""
            status = parts[2].strip() if len(parts) > 2 else ""
            why = None
            if "human-direct" in second:
                why = "registered human-direct"
            elif status in ("working", "final"):
                why = "registered " + status
            if why and why not in reasons:
                reasons.append(why)
        return reasons, literals

    def git_reasons(self, head, branch, status_path=None):
        """unpushed / unmerged / no own commits for a tip, from the base."""
        reasons = []
        known = bool(head) and self.git("cat-file", "-e",
                                        head + "^{commit}").ok
        if status_path is not None:
            st = self.git("-C", status_path, "status", "--porcelain")
            if not st.ok:
                reasons.append("check failed")
            elif st.out.strip():
                reasons.append("uncommitted changes")
        if not known:
            reasons.append("unpushed")
            reasons.append("unmerged")
            return reasons
        count = self.git("rev-list", "--count", head, "--not",
                         "--remotes=origin")
        if not count.ok or not count.out.strip().isdigit() \
                or int(count.out.strip()) > 0:
            reasons.append("unpushed")
        if not self.in_base(head):
            reasons.append("unmerged")
        else:
            fp = self.first_parent_set()
            if fp is False:
                reasons.append("check failed")
            elif head in fp:
                reasons.append("no own commits")
        return reasons

    def local_reasons(self, row):
        path = row["path"]
        branch = row.get("branch")
        reasons = []
        if self.kind != "orca":
            reasons.append("not orca")
        if not branch:
            reasons.append("no branch")
        if self.kind == "orca":
            if not (self.list_ok and self.ps_ok):
                reasons.append("orca unreachable")
            elif any(s in BUSY for s in self.ps.get(real(path), [])):
                reasons.append("live agent")
        reasons.extend(self.registered(path)[0])
        reasons.extend(self.git_reasons(row.get("head"), branch, path))
        if "live agent" not in reasons and self.launch_live(path):
            reasons.insert(0, "live agent")
        return reasons

    # ---- origin branches wait for the paired machines

    def origin_hold(self, branch):
        if self.kind != "orca":
            return None
        why = []
        if not self.env_list_ok:
            why.append("paired machines unreachable")
        for name in self.unreachable:
            why.append("%s unreachable" % name)
        for machine in self.machines:
            if branch in machine["branches"]:
                why.append("worktree on %s" % machine["name"])
        return ", ".join(why) or None

    @staticmethod
    def hold_suggestion(hold):
        if "unreachable" in hold:
            return "run the sweep again when the machine answers"
        return "remove its worktree on the machine, then run the sweep again"

    # ---- worktrees

    def do_worktrees(self):
        if not (self.base_ok and self.wts_ok):
            return
        for row in self.wts[1:]:
            path = row["path"]
            if self.leave_alone(row.get("branch")):
                continue
            if not os.path.isdir(path):
                self.keep("worktree " + path, "this machine", "folder missing",
                          suggestion(["folder missing"], path))
                continue
            reasons = self.local_reasons(row)
            if reasons:
                self.keep("worktree " + path, "this machine",
                          ", ".join(reasons), suggestion(reasons, path))
                continue
            self.safe_worktree(row)

    def safe_worktree(self, row):
        path = row["path"]
        branch = row["branch"]
        managed = self.kind == "orca" and real(path) in self.managed
        if not self.apply:
            self.lines.append("would remove: worktree %s (branch %s)"
                              % (path, branch))
            self.n += 1
            self.removed_paths.add(real(path))
            self.branch_after(branch, False)
            return
        if managed:
            self.orca_act(["terminal", "close", "--worktree", "path:" + path,
                           "--all", "--json"])
            self.removed_paths.add(real(path))
            done = self.orca_act(["worktree", "rm", "--worktree",
                                  "path:" + path, "--json"])
        else:
            # A fast-lane subagent's worktree is locked by git. This worktree is already SAFE (clean, pushed,
            # merged, no live agent), so the lock is only the harness's: unlock it, then remove it. Never --force.
            self.git("worktree", "unlock", path)   # not locked: git says so, nothing changes
            done = self.git("worktree", "remove", path).ok
        if not done:
            self.keep("worktree " + path, "this machine", "remove failed",
                      suggestion(["remove failed"], path))
            return
        self.removed_paths.add(real(path))
        self.lines.append("removed: worktree %s (branch %s)" % (path, branch))
        self.n += 1
        self.branch_after(branch, True)
        literals = self.registered(path)[1]
        for literal in literals:
            run([os.path.join(self.plugin, "bin", "agent-file.sh"),
                 "worktree", "rm", literal], cwd=self.root,
                timeout=self.t, env=self.env)

    def branch_after(self, branch, apply_):
        """The branch of a removed worktree: local copy, then origin's."""
        has_origin = branch in self.origin_refs
        why = self.keep_reason(branch, ["origin"] if has_origin else ["local"], worktree=False)
        if why:
            self.note("kept: %s (%s)" % (branch, why), quiet=True)
            return
        hold = self.origin_hold(branch) if has_origin else None
        if apply_:
            # Orca's worktree rm may have dropped a merged branch already:
            # a branch that is gone is not a failure.
            still_there = self.git("show-ref", "--verify", "--quiet",
                                   "refs/heads/" + branch).ok
            if still_there and not self.git("branch", "-D", branch).ok:
                self.keep("branch " + branch, "local", "delete failed",
                          "git branch -D " + branch)
            if has_origin and not hold:
                if not self.git("push", "origin", "--delete", branch,
                                long=True).ok:
                    self.keep("branch " + branch, "origin", "push failed",
                              "git push origin --delete " + branch)
        if hold:
            self.keep("branch " + branch, "origin", hold,
                      self.hold_suggestion(hold))

    # ---- paired machines' worktrees: listed, never removed

    def do_remote_worktrees(self):
        if not self.base_ok:
            return
        for machine in self.machines:
            name = machine["name"]
            for row in machine["rows"]:
                if row.get("isMainWorktree"):
                    continue
                path = row.get("path") or ""
                if not path:
                    continue
                branch = strip_heads(row.get("branch"))
                if self.leave_alone(branch):
                    continue
                reasons = []
                if not branch:
                    reasons.append("no branch")
                states = machine["ps"].get(os.path.normpath(path), [])
                if any(s in BUSY for s in states):
                    reasons.append("live agent")
                reasons.extend(self.registered(path)[0])
                reasons.extend(self.git_reasons(row.get("head"), branch))
                if not reasons:
                    reasons = ["changes on %s not checked from here" % name]
                self.keep("worktree " + path, name, ", ".join(reasons),
                          "orca worktree rm --environment %s --worktree "
                          "path:%s" % (name, path))

    # ---- branches without a worktree

    def kept_note(self, name, why):
        self.note("kept: %s (%s)" % (name, why), quiet=True)

    def do_branches(self):
        if not self.base_ok:
            return
        checked = set(w["branch"] for w in self.wts if w.get("branch"))
        names = (set(self.local_refs) | set(self.origin_refs)) - checked
        for name in sorted(names):
            if self.leave_alone(name):
                if self.name_reason(name) and name != "main" and not name.startswith("ap-main-"):
                    self.kept_note(name, self.name_reason(name))
                continue
            copies = []
            if name in self.local_refs:
                copies.append("local")
            if name in self.origin_refs:
                copies.append("origin")
            refs = []
            if "local" in copies:
                refs.append("refs/heads/" + name)
            if "origin" in copies:
                refs.append("refs/remotes/origin/" + name)
            squashed = ""
            if not all(ref in self.merged for ref in refs):
                # protections first: a squash-merged branch only counts after they all say no
                if not self.keep_reason(name, copies, worktree=False):
                    squashed = self.squash_reason(name, copies)
                if not squashed:
                    self.keep("branch " + name, ", ".join(copies), "unmerged",
                              "merge it into the working branch, or remove it by hand")
                    continue
            why = self.keep_reason(name, copies, worktree=False)
            if why:
                self.kept_note(name, why)
                continue
            hold = self.origin_hold(name) if "origin" in copies else None
            plan = [c for c in copies if not (c == "origin" and hold)]
            done = []
            for copy in plan:
                if not self.apply:
                    done.append(copy)
                    continue
                if copy == "local":
                    ok = self.git("branch", "-D", name).ok
                else:
                    ok = self.git("push", "origin", "--delete", name,
                                  long=True).ok
                if ok:
                    done.append(copy)
                else:
                    self.keep("branch " + name, copy, "delete failed",
                              "git branch -D " + name if copy == "local"
                              else "git push origin --delete " + name)
            if done:
                self.lines.append("%s: branch %s (%s)%s"
                                  % ("removed" if self.apply
                                     else "would remove", name,
                                     ", ".join(done),
                                     " - " + squashed if squashed else ""))
                self.n += 1
            if hold:
                self.keep("branch " + name, "origin", hold,
                          self.hold_suggestion(hold))

    # ---- panes

    def close_pane(self, handle, path, why, machine=None):
        where = machine or "this machine"
        self.close_tried.add((machine or "", handle))
        if not self.apply:
            self.lines.append("would close: pane %s in %s (%s)"
                              % (handle, path, why))
            self.n += 1
            return
        if self.orca_act(["terminal", "close", "--terminal", handle,
                          "--json"], machine):
            self.lines.append("closed: pane %s in %s (%s)"
                              % (handle, path, why))
            self.n += 1
        else:
            cmd = "orca terminal close --terminal " + handle
            if machine:
                cmd += " --environment " + machine
            self.keep("pane " + handle, where, "close failed", cmd)

    @staticmethod
    def pane_why(term, gone):
        if term.get("connected") is False:
            return "exited"
        # a pane made by `orca terminal create` from a script is headless: Orca calls it
        # orphaned while it is connected. A connected pane is never closed for that.
        if term.get("orphaned") is True and term.get("connected") is not True:
            return "orphaned"
        if gone:
            return "worktree gone"
        return None

    def pane_in_use(self, path, states, machine=None):
        """A live agent runs in the worktree, or its task has an open
        agent_todo.txt line: its panes are not closed. The task is found by
        the agent_worktree.txt line of the path, or by the todo line's
        " | on <machine> <path>" field."""
        if any(st != "done" for st in states):
            return True
        name, human, _ = self.path_lines(path)
        want = os.path.normpath(path)
        for f in self.read_fields("agent_todo.txt"):
            if f[0] == name:
                return True
            for field in f[1:]:
                parts = field.split(None, 2)
                if (len(parts) == 3 and parts[0] == "on"
                        and (machine is None or parts[1] == machine)
                        and os.path.normpath(parts[2]) == want):
                    return True
        return False

    def do_panes(self):
        if self.kind != "orca" or not self.term_ok or not self.repo_id:
            return
        root = real(self.root)
        known = None
        if self.wts_ok:
            known = set(real(w["path"]) for w in self.wts)
            known.update(real(r.get("path")) for r in self.local_rows
                         if r.get("repoId") == self.repo_id)
        prefix = self.repo_id + "::"
        for term in self.terminals:
            wid = str(term.get("worktreeId") or "")
            handle = term.get("handle")
            if not handle or not wid.startswith(prefix):
                continue
            path = term.get("worktreePath") or wid[len(prefix):]
            if real(path) == root or real(path) in self.removed_paths:
                continue
            gone = known is not None and (real(path) not in known
                                          or not os.path.isdir(path))
            why = self.pane_why(term, gone)
            if why and (gone or not self.pane_in_use(
                    path, self.ps.get(real(path), []))):
                self.close_pane(str(handle), path, why)

    # ---- done panes: a finished agent idle in a worktree the sweep kept

    def read_fields(self, name):
        """The lines of one project file, each split on " | " (else empty)."""
        try:
            with open(os.path.join(self.root, name)) as fh:
                text = fh.read()
        except (OSError, UnicodeDecodeError):
            return []
        return [[f.strip() for f in line.split(" | ")]
                for line in text.splitlines() if line.strip()]

    def path_lines(self, path):
        """(task name, human-direct, has a line) of this path's
        agent_worktree.txt lines; the name is field 2 of the first line that
        has one, else the folder name."""
        want = real(path)
        name = None
        human = False
        found = False
        for line in self.registered_lines:
            parts = [f.strip() for f in line.split(" | ")]
            if not parts[0] or real(parts[0]) != want:
                continue
            found = True
            second = parts[1] if len(parts) > 1 else ""
            if "human-direct" in second:
                human = True
            elif name is None and second:
                name = second
        return (name or os.path.basename(path.rstrip("/")), human, found)

    def task_finished(self, name, row, has_line):
        """No open agent_todo.txt line of that name, and a completed or
        dropped line of that name, or (no agent_worktree.txt line for the
        path) the branch tip merged into origin/main and not on its
        first-parent line (a branch with no commit of its own is a task just
        started)."""
        for fields in self.read_fields("agent_todo.txt"):
            if fields[0] == name:
                return False
        for fields in self.read_fields("agent_completed.txt"):
            if len(fields) > 1 and fields[1] == name:
                return True
        if has_line or not self.base_ok or not row.get("head"):
            return False
        if not self.in_base(row["head"]):
            return False
        fp = self.first_parent_set()
        return fp is not False and row["head"] not in fp

    def do_done_panes(self):
        if (self.kind != "orca" or not self.term_ok or not self.ps_ok
                or not self.repo_id or not self.wts_ok):
            return
        root = real(self.root)
        prefix = self.repo_id + "::"
        for row in self.wts[1:]:
            path = row["path"]
            key = real(path)
            if key == root or key in self.removed_paths \
                    or not os.path.isdir(path):
                continue
            states = self.ps.get(key, [])
            if not states or any(st != "done" for st in states):
                continue
            panes = []
            for term in self.terminals:
                wid = str(term.get("worktreeId") or "")
                handle = term.get("handle")
                if not handle or not wid.startswith(prefix):
                    continue
                at = term.get("worktreePath") or wid[len(prefix):]
                if real(at) == key and ("", str(handle)) not in self.close_tried:
                    panes.append(str(handle))
            if not panes:
                continue
            name, human, has_line = self.path_lines(path)
            if not human and self.task_finished(name, row, has_line):
                for handle in panes:
                    self.close_pane(handle, path, "done, task finished")
                continue
            for handle in panes:
                if human:
                    self.keep("pane " + handle, "this machine",
                              "done pane, human-direct",
                              "close it by hand when the human is done")
                else:
                    self.keep("pane " + handle, "this machine",
                              "done pane, task %s not finished" % name,
                              "finish or drop the task, or close it by hand: "
                              "orca terminal close --terminal " + handle)

    def do_remote_panes(self):
        for machine in self.machines:
            name = machine["name"]
            if not machine.get("term_ok"):
                continue
            for term in machine["terminals"]:
                wid = str(term.get("worktreeId") or "")
                handle = term.get("handle")
                repo = wid.split("::", 1)[0]
                if (not handle or "::" not in wid
                        or repo not in machine["repo_ids"]):
                    continue
                path = os.path.normpath(
                    term.get("worktreePath") or wid.split("::", 1)[1])
                if path in machine["mains"]:
                    continue
                gone = path not in machine["paths"]
                why = self.pane_why(term, gone)
                if why and (gone or not self.pane_in_use(
                        path, machine["ps"].get(path, []), name)):
                    self.close_pane(str(handle), path, why, name)

    # ---- LAUNCH records: read, live, prune

    def listed_panes(self, env=None):
        """The pane handles orca lists (this machine, or the paired machine ENV), or None when unknown."""
        if self.kind != "orca":
            return None
        if env:
            for m in self.machines:
                if m["name"] == env:
                    if not m.get("term_ok"):
                        return None
                    return set(str(t.get("handle")) for t in m["terminals"] if t.get("handle"))
            return None
        if not self.term_ok:
            return None
        return set(str(t.get("handle")) for t in self.terminals if t.get("handle"))

    def gitdir_of(self, folder):
        res = self.git("-C", folder, "rev-parse", "--path-format=absolute", "--git-dir")
        out = res.out.strip().split("\n")[0] if res.ok else ""
        return out or None

    def read_launches(self):
        if G is None:
            return
        folders = [self.root]
        for w in self.wts[1:]:
            if os.path.isdir(w["path"]) and w["path"] not in folders:
                folders.append(w["path"])
        for folder in folders:
            path = os.path.join(folder, "agent_state.txt")
            if not os.path.isfile(path):
                continue
            gd = self.gitdir_of(folder)
            try:
                lines = G.read_lines(path)
            except (OSError, UnicodeDecodeError):
                continue
            for line in lines:
                d = G.parse_launch(line)
                if d is not None:
                    self.launch_recs.append((folder, gd, d))
        self.launch_ok = True

    def launch_why(self, d):
        """"pid dead", "pane gone" or None for a record that stays."""
        pid = d.get("pid", "")
        dead = pid.isdigit() and not G.alive(int(pid))
        pane = d.get("pane", "")
        if d.get("kind") in G.PANE_KINDS or pane:
            if pane:
                listed = self.listed_panes(d.get("env"))
                if listed is not None and pane not in listed:
                    return "pane gone"
                if d.get("kind") in G.PANE_KINDS:
                    return None            # a pane outlives its session: stays while listed
            elif d.get("kind") in G.PANE_KINDS:
                return None
        if dead:
            return "pid dead"
        return None

    def launch_live(self, path):
        want = real(path)
        for folder, _gd, d in self.launch_recs:
            mine = real(folder) == want
            named = d.get("worktree") and real(d["worktree"]) == want
            if not (mine or named):
                continue
            pid = d.get("pid", "")
            if pid.isdigit() and G.alive(int(pid)) and self.launch_why(d) is None:
                return True
        return False

    def open_task_names(self):
        """Names on agent_todo.txt of the main folder (a line there is an open task)."""
        try:
            return set(f[0].strip() for f in self.read_fields("agent_todo.txt") if f and f[0].strip())
        except Exception:
            return set()

    def do_launch_prune(self):
        if G is None or not self.launch_ok:
            return
        plan = {}      # folder -> (gitdir, {key: why})
        opens = self.open_task_names()
        for folder, gd, d in self.launch_recs:
            if d.get("task") in opens:
                continue       # launch-line-prune: a record of an open task stays, whatever its kind or pid
            why = self.launch_why(d)
            if why:
                plan.setdefault(folder, (gd, {}))[1][d["key"]] = why
        for folder, (gd, keys) in plan.items():
            if self.apply:
                done = self.prune_in(folder, gd, keys)
            else:
                done = dict(keys)
            for key, why in done.items():
                self.lines.append("%s LAUNCH %s (%s)" % ("pruned" if self.apply else "would prune", key, why))
                self.n += 1

    def prune_in(self, folder, gitdir, keys):
        """Remove the records KEYS from the folder's agent_state.txt under the guard's lock; the other lines stay
        byte for byte. Returns the keys it removed."""
        path = os.path.join(folder, "agent_state.txt")
        removed = {}

        def compute(lines):
            out, removed_now = [], {}
            for line in lines:
                d = G.parse_launch(line)
                if d is not None and d["key"] in keys and d["key"] not in removed_now:
                    removed_now[d["key"]] = keys[d["key"]]
                    continue
                out.append(line)
            removed.clear()
            removed.update(removed_now)
            return out if removed_now else None

        try:
            with G.StateLock(gitdir or os.path.join(folder, ".git")):
                G.rewrite({"gitdir": gitdir or folder}, path, compute)
        except G.Busy:
            self.note("state file of %s busy: LAUNCH records not pruned there" % folder)
            return {}
        except Exception:
            self.note("state file of %s changed: LAUNCH records not pruned there" % folder)
            return {}
        return removed

    # ---- unused panes: never got a prompt, idle over unused_pane_min

    def main_pane_handles(self):
        out = set()
        for d in (os.path.join(self.root, ".git"), self.gitdir_of(self.root) or ""):
            try:
                with open(os.path.join(d, "agent_main.lock"), encoding="utf-8", errors="replace") as fh:
                    out.update(fh.read().split())
            except OSError:
                pass
        return out

    @staticmethod
    def only_prompts(preview):
        for line in str(preview or "").splitlines():
            t = line.strip()
            if not t:
                continue
            if t.endswith(("%", "$", "#")) or t.startswith("Last login:"):
                continue
            return False
        return True

    def do_unused_panes(self):
        if (self.kind != "orca" or not self.term_ok or not self.repo_id or not self.wts_ok):
            return
        import time
        root = real(self.root)
        prefix = self.repo_id + "::"
        wt_paths = set(real(w["path"]) for w in self.wts[1:] if os.path.isdir(w["path"]))
        launched = set(d.get("pane") for _f, _g, d in self.launch_recs if d.get("pane"))
        mains = self.main_pane_handles()
        now_ms = time.time() * 1000
        for term in self.terminals:
            wid = str(term.get("worktreeId") or "")
            handle = term.get("handle")
            if not handle or not wid.startswith(prefix):
                continue
            handle = str(handle)
            path = term.get("worktreePath") or wid[len(prefix):]
            key = real(path)
            if key == root or key in self.removed_paths or key not in wt_paths:
                continue
            if ("", handle) in self.close_tried or handle in mains:
                continue
            title = str(term.get("title") or "")
            if "Helper" in title:
                continue
            last = term.get("lastOutputAt")
            if not isinstance(last, (int, float)) or isinstance(last, bool):
                continue
            idle = int((now_ms - last) // 60000)
            if idle <= UNUSED_PANE_MIN:
                continue
            if term.get("agentIdentity"):
                if handle not in launched:
                    self.keep("pane " + handle, path,
                              "idle agent pane, no task record, idle %dm" % idle,
                              "close it by hand if nobody uses it")
                continue
            if not self.only_prompts(term.get("preview")):
                continue
            self.close_tried.add(("", handle))
            tail = "%s (%s) in %s: never got a prompt, idle %dm" % (handle, title, path, idle)
            if not self.apply:
                self.lines.append("would close pane " + tail)
                self.n += 1
            elif self.orca_act(["terminal", "close", "--terminal", handle, "--json"]):
                self.lines.append("closed pane " + tail)
                self.n += 1
            else:
                self.keep("pane " + handle, "this machine", "close failed",
                          "orca terminal close --terminal " + handle)

    # ---- processes

    def do_processes(self):
        if not self.apply:
            return
        script = os.path.join(self.plugin, "bin", "agent-resources.sh")
        env = dict(self.env, AGENT_RELIEF_REPO=self.root)
        res = run([script, "stop-leftovers"], cwd=self.root,
                  timeout=self.t * 3, env=env)
        for line in res.out.splitlines():
            line = line.rstrip()
            if not line.startswith("stopped "):
                continue
            m = re.match(r"stopped (\d+)(\s|$)", line)
            if m:
                count = int(m.group(1))
                if count == 0:
                    continue
            else:
                count = 1
            self.lines.append(line)
            self.n += count

    # ---- the whole sweep

    def sweep(self):
        self.gather_git()
        self.base()
        self.gather_orca()
        self.read_launches()
        self.do_worktrees()
        self.do_remote_worktrees()
        self.do_branches()
        self.do_panes()
        self.do_done_panes()
        self.do_remote_panes()
        self.do_unused_panes()
        self.do_launch_prune()
        self.do_processes()

    # ---- output

    def render(self):
        out = []
        m = len(self.kept)
        if self.short:
            loud = [t for t, quiet in self.notes if not quiet]
            if self.n == 0 and m == 0 and not loud:
                return out
            line = "CLEANUP: %s %d, kept %d." % (
                "removed" if self.apply else "would remove", self.n, m)
            if m:
                line += " Table for the human: %s/bin/agent-cleanup.sh" \
                    % self.plugin
            out.append(line)
            for text in loud:
                out.append("CLEANUP: " + text)
            return out
        out.append("=== cleanup ===")
        if not self.lines and not self.notes and m == 0:
            out.append("nothing to clean")
            return out
        out.extend(self.lines)
        for text, _quiet in self.notes:
            out.append(text)
        out.append("kept: %d" % m)
        if m:
            out.append("what | where | why kept | suggestion")
            for row in self.kept:
                out.append(" | ".join(row))
        return out


def resolve_kind(plugin):
    """--kind auto: the runtime kind by the rule of bin/agent-runtime.sh (AGENT_RUNTIME, then the runtime
    setting, then CLAUDE_CODE_REMOTE, then the orca probe), worked out here so the caller spends no
    python3 start on the setting. Only the probe is a call (agent-runtime.sh probe: it polls and cuts off
    at 3 seconds, one retry)."""
    pinned = ("orca", "terminal", "plain", "cloud")
    value = os.environ.get("AGENT_RUNTIME", "")
    if value in pinned:
        return value
    try:
        value = agent_conf.text(agent_conf.get("runtime"))
    except Exception:
        value = ""
    if value in pinned:
        return value
    if os.environ.get("CLAUDE_CODE_REMOTE", "") == "true":
        return "cloud"
    res = run([os.path.join(plugin, "bin", "agent-runtime.sh"), "probe"], timeout=30)
    if res.out.strip() == "orca":
        return "orca"
    # same rule as agent-runtime.sh runtime_kind: no orca, macOS, Terminal.app -> terminal
    osname = os.environ.get("AGENT_RUNTIME_OS") or os.uname()[0]
    if osname == "Darwin" and os.environ.get("TERM_PROGRAM", "") == "Apple_Terminal":
        return "terminal"
    return "plain"


def main(argv):
    root = plugin = kind = ""
    apply_ = short = False
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--root" and i + 1 < len(argv):
            root = argv[i + 1]
            i += 1
        elif arg == "--plugin" and i + 1 < len(argv):
            plugin = argv[i + 1]
            i += 1
        elif arg == "--kind" and i + 1 < len(argv):
            kind = argv[i + 1]
            i += 1
        elif arg == "--apply":
            apply_ = True
        elif arg == "--short":
            short = True
        else:
            sys.stderr.write("agent_cleanup.py: run bin/agent-cleanup.sh\n")
            return 2
        i += 1
    if not root or not plugin:
        sys.stderr.write("agent_cleanup.py: run bin/agent-cleanup.sh\n")
        return 2
    if kind == "auto":
        kind = resolve_kind(plugin)
    sweep = Sweep(root, plugin, kind or "plain", apply_, short)
    try:
        sweep.sweep()
    except Exception as exc:  # a sweep never fails its caller
        sweep.note("internal error (%s)" % type(exc).__name__)
    for line in sweep.render():
        sys.stdout.write(line + "\n")
    if kind == "terminal" and not short:
        sys.stdout.write("terminal mode: Terminal windows are closed by hand (bin/agent-runtime.sh close <window id>)\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
