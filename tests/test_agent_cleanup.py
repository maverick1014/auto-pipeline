"""Failing tests for the cleanup sweep. Written by the task manager first.

CONTRACT. bin/agent-cleanup.sh (bash entry, executable) + bin/agent_cleanup.py
(the logic, python3). One mechanical sweep, never an agent.

    agent-cleanup.sh              list: what --apply would do, then the kept
                                  table. Changes nothing (a git fetch is fine)
    agent-cleanup.sh --apply      remove the SAFE items, then the kept table
    agent-cleanup.sh --short      (with or without --apply) the hook form
    agent-cleanup.sh -h           usage (names --apply), exit 0
    anything else                 usage on stderr, exit 2

Main manager only. role_read (agent-roots.sh): spawned (AGENT_ROLE set),
second (human-direct Helper) and closed print one line on stderr with
"REFUSED" and "main manager only", exit 1, no orca call, no git change.
main and takeover run.

Own repo only: PROJECT_ROOT (roots_read) and the Orca rows of this repo.
Never another repo.

Base: origin/main after `git fetch --prune origin`. No origin remote or no
origin/main: worktrees and branches are not looked at at all (full mode says
"no origin/main", --short says nothing about it). Fetch fails or times out:
note "fetch failed, checked against the last known origin/main".

Runtime: bin/agent-runtime.sh runtime_kind. orca -> panes and paired
machines too. plain or cloud -> no orca call at all, and no worktree is ever
removed (why kept: "not orca"), branches still are.

Timeouts: AGENT_CLEANUP_TIMEOUT seconds (default 5) per orca call; git fetch
and git push 3x that. A call cut off kills its whole process group, so a hung
orca never hangs the sweep.

A local worktree (git worktree list, not the main checkout) is SAFE when all
hold, else it is KEPT with every failing reason, joined by ", ":
    runtime is orca                        else "not orca"
    on a branch                            else "no branch"
    no ps agent in state working or
      permission at that path              else "live agent"
    no agent_worktree.txt line for that
      path with status working or final,
      and no human-direct line             else "registered <status>" /
                                                "registered human-direct"
    `git status --porcelain` is empty      else "uncommitted changes"
    no commit missing from origin          else "unpushed"
    branch tip is an ancestor of
      origin/main                          else "unmerged"
    tip is not on origin/main's
      first-parent line (a new branch
      that never had a commit of its own)  else "no own commits"

--apply on a SAFE local worktree, in this order:
    orca terminal close --worktree path:<p> --all --json   (Orca-managed only)
    orca worktree rm --worktree path:<p> --json   Orca-managed (its path is a
        row of this repo in `orca worktree list --json`), never --force
    else git worktree remove <p>, never --force
    git branch -D <branch> (when it is still there)
    git push origin --delete <branch> (when origin has it; see branches)
    agent-file.sh worktree rm <p> (when agent_worktree.txt has its line)
    line: "removed: worktree <p> (branch <b>)"; list mode "would remove: ..."

Branches with no worktree (not main, not checked out anywhere):
    tip ancestor of origin/main -> delete local and origin copy
        "removed: branch <b> (<where>)", where = "local", "origin" or
        "local, origin"; list mode "would remove: ..."
    else -> KEPT, why "unmerged"
    An origin branch is never deleted while a paired machine is unreachable
    (KEPT, why names "unreachable") or while a paired machine has a worktree
    on it. main is never deleted.

Panes (orca only), this repo's terminals (worktreeId "<repoId>::<path>")
outside the main checkout:
    connected false -> "exited"; orphaned true and not connected -> "orphaned"
    (a connected pane is headless, never closed for that); worktree no
    longer there -> "worktree gone". A pane is kept while its worktree has an
    open agent_todo.txt line (by agent_worktree.txt, or the todo line's
    " | on <machine> <path>") or a running agent, unless the worktree is gone.
    orca terminal close --terminal <handle> --json
    line: "closed: pane <handle> in <path> (<why>)"; list "would close: ..."
    Never a pane of the main checkout, of another repo, or a live one.

Done panes (orca only, scope add 2 of show-todo, owner 2026-11-02): a pane of
this repo in a local worktree the sweep keeps (not the main checkout), where
every ps agent at that path is in state "done" (finished and idle; "idle",
"working", "permission" are not), is closed when its task is finished:
    task name   the agent_worktree.txt line's module (field 2) for that path,
                else the folder name
    finished    no open agent_todo.txt line of that name, and either
                agent_completed.txt has a line of that name (done or
                dropped), or the path has no agent_worktree.txt line and its
                branch tip is merged into origin/main and is not on
                origin/main's first-parent line (a new branch with no commit
                of its own is a task just started, never finished)
    line        "closed: pane <handle> in <path> (done, task finished)";
                list mode "would close: ..."
    not finished, or a human-direct line for that path -> kept row
                "pane <handle>" | "this machine" | "done pane, task <name> not
                finished" (human-direct: "done pane, human-direct") |
                a suggestion. Never closed: it may wait on a merge, a
                question or a decision.

Paired machines (orca only): `orca environment list --json` ->
result.environments[].name. Per machine, every call adds --environment
<name>: worktree list, worktree ps, terminal list. A machine that fails or
times out: line "<name> unreachable, not checked", skipped, exit stays 0.
Its rows of this repo: projectId equal to this repo's (the local list row of
PROJECT_ROOT). Its worktrees are checked like local ones from their row
(path, branch, head), except uncommitted changes, which cannot be seen from
here: such a worktree is always KEPT; when nothing else fails, why
"changes on <name> not checked from here", suggestion
"orca worktree rm --environment <name> --worktree path:<path>".
Its panes: same rules, the close call adds --environment <name>.

Panes of a worktree being removed are closed by its --all call and get no
line of their own. A paired machine's "worktree no longer there" = its path
is not a row of that machine's worktree list.

Pipeline processes (--apply only): runs
`<plugin>/bin/agent-resources.sh stop-leftovers` (never sourced) with
AGENT_RELIEF_REPO set to PROJECT_ROOT; prints each of its lines that starts
with "stopped " as it is, except a "stopped 0 ..." line (not printed, not
counted). "stopped <N> ..." counts N, any other "stopped ..." line counts 1.

agent-resources.sh stop-leftovers (new verb, run directly like relief): the
pipeline's own leftovers only, no human table, no RESOURCES line, no RAM/CPU
reading:
    "stopped <n> finished test watches": test watches
        (auto_pipeline_*/plugin/bin/agent-watch.sh --all) whose auto_pipeline_*
        folder no longer exists; a test still running keeps its loop
    then relief_kill_orphan_watches, limited to watches whose repo root is
        AGENT_RELIEF_REPO when that is set (another repo's monitor stays)
    AGENT_RELIEF_ONLY_UNDER scopes both, as for relief.

Full output:
    === cleanup ===
    removed / would remove / closed / would close / stopped lines
    "<name> unreachable, not checked" and other notes
    kept: <m>
    what | where | why kept | suggestion       (only when m > 0)
    <one row per KEPT item, 4 fields split by " | ">
        worktree rows: "worktree <path>", where "this machine" or <name>
        branch rows:   "branch <name>", where "local", "origin" or
                       "local, origin"
    Nothing removed, closed or stopped, nothing kept, no note:
    "=== cleanup ===" then "nothing to clean", nothing else.

--short (hooks): nothing removed, closed or stopped, nothing kept, no note ->
no output at all. Else:
    "CLEANUP: removed <n>, kept <m>."   (list mode: "would remove <n>")
    + " Table for the human: <plugin>/bin/agent-cleanup.sh" when m > 0
    then one "CLEANUP: <note>" line per note
    n = worktrees removed + branches removed + panes closed + processes
    stopped. A branch removed with its worktree is not counted again.

Wiring (main manager or takeover only; never compact, never clear):
    agent-start.sh    a session start runs --apply --short; its lines sit
                      before the state block, inside the 2000-byte cap; the
                      auto resume it starts gets AGENT_CLEANUP_DONE=1
    agent-resume.sh   runs --apply --short (--dry-run: --short, list mode)
                      before it reads agent_worktree.txt, unless
                      AGENT_CLEANUP_DONE=1; its lines print last
    agent-file.sh     todo done, when agent_todo.txt is then empty and
                      agent_worktree.txt has no working, final or
                      human-direct line: --apply --short after the TIME DATA
                      line. A failed sweep never fails todo done.
"""

import atexit
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import ROOT, ScriptCase, ScriptRepo
from scripthelp import pointer_part
from scripthelp import BIN  # noqa: E402
from sharedrepo import REPO_BASE, shared_fixture  # noqa: E402

HEADER = "what | where | why kept | suggestion"
REPO_ID = "repo-1"
PROJECT_ID = "github:owner/project"
OTHER_REPO_ID = "repo-2"


def git(path, *args, **kwargs):
    result = subprocess.run(["git", "-C", path] + list(args),
                            capture_output=True, text=True)
    if kwargs.get("check", True) and result.returncode != 0:
        raise AssertionError("git %s failed: %s" % (" ".join(args),
                                                     result.stderr))
    return result.stdout.strip()


# test-slim-3: every CleanupCase test starts from the same project: a bare origin, main
# pushed, an empty wts folder. One is built per test process and copied per test (the
# remote URL in .git/config rewritten); rebuilt when a minute old, like the seeded
# template of scripthelp, so the seed commit is never older than that.
# AGENT_TEST_NO_TEMPLATE=1 builds every one the old way.
_FIXTURE = {"repo": None, "made": 0.0}
FIXTURE_MAX_AGE = 60


def _drop_fixture():
    if _FIXTURE["repo"] is not None:
        _FIXTURE["repo"].cleanup()


atexit.register(_drop_fixture)


def _build_project(r):
    """Origin, main pushed, wts folder in a fresh ScriptRepo r (the old setUp)."""
    origin = os.path.join(r.base, "origin.git")
    subprocess.run(["git", "init", "-q", "--bare", origin],
                   check=True, capture_output=True)
    git(r.dir, "branch", "-M", "main")
    git(r.dir, "remote", "add", "origin", origin)
    git(r.dir, "push", "-q", "-u", "origin", "main")
    os.mkdir(os.path.join(r.base, "wts"))


def _fixture_repo():
    if _FIXTURE["repo"] is None or time.time() - _FIXTURE["made"] > FIXTURE_MAX_AGE:
        _drop_fixture()
        built = ScriptRepo()
        _build_project(built)
        _FIXTURE["repo"] = built
        _FIXTURE["head"] = git(built.dir, "rev-parse", "HEAD")
        _FIXTURE["made"] = time.time()
    return _FIXTURE["repo"]


def _project_from_fixture(r):
    """Put the built project (project, origin.git, wts) into the fresh ScriptRepo r."""
    src = _fixture_repo()
    shutil.rmtree(r.dir)
    for name in ("project", "origin.git", "wts"):
        shutil.copytree(os.path.join(src.base, name), os.path.join(r.base, name),
                        symlinks=True)
    config = os.path.join(r.dir, ".git", "config")
    with open(config, "rb") as fh:
        data = fh.read()
    with open(config, "wb") as fh:
        fh.write(data.replace(src.base.encode(), r.base.encode()))


_CLEANUP_MOD = {}


def real_shell(test):
    """This test keeps the real command line (agent-cleanup.sh): the usage, role and
    runtime-kind wiring of the wrapper, one test per verb and flag."""
    test.real_shell = True
    return test


class CleanupCase(ScriptCase):
    """A project with a bare origin, main pushed, Orca knowing the repo."""

    script = "agent-cleanup.sh"
    REAL_SHELL = False   # a class that keeps the real command line for every test

    def setUp(self):
        super().setUp()
        r = self.repo
        # a gh that answers "no open PR": the real one would fail here and keep every fresh branch
        self.gh = os.path.join(r.base, "gh-stub.sh")
        with open(self.gh, "w") as fh:
            fh.write("#!/bin/sh\nif [ -n \"$GH_PRS\" ] && echo \"$@\" | grep -q -- \"--head $GH_PRS \"; then echo '[{\"number\":1}]'; else echo '[]'; fi\n")
        os.chmod(self.gh, 0o755)
        old = os.environ.get("AGENT_CLEANUP_GH")
        os.environ["AGENT_CLEANUP_GH"] = self.gh
        self.addCleanup(lambda: os.environ.pop("AGENT_CLEANUP_GH", None) if old is None
                        else os.environ.__setitem__("AGENT_CLEANUP_GH", old))
        self.origin = os.path.join(r.base, "origin.git")
        self.wts = os.path.join(r.base, "wts")
        head = None
        if os.environ.get("AGENT_TEST_NO_TEMPLATE"):
            _build_project(r)
        else:
            _project_from_fixture(r)
            head = _FIXTURE["head"]    # the copy has the very same main
        self.list_rows = [self.list_row(r.dir, "main", main=True, head=head)]
        self.terminals = []
        self.save_orca()

    # ---- fixture ----

    def list_row(self, path, branch, main=False, head=None,
                 repo_id=REPO_ID, project_id=PROJECT_ID, host="local"):
        return {
            "id": "%s::%s" % (repo_id, path),
            "repoId": repo_id,
            "projectId": project_id,
            "hostId": host,
            "path": path,
            "branch": "refs/heads/%s" % branch if branch else None,
            "head": head or (git(path, "rev-parse", "HEAD")
                             if os.path.isdir(path) else "0" * 40),
            "isMainWorktree": main,
            "displayName": os.path.basename(path),
        }

    def term(self, handle, path, connected=True, orphaned=False,
             repo_id=REPO_ID, agent=None):
        row = {"handle": handle,
               "worktreeId": "%s::%s" % (repo_id, path),
               "worktreePath": path, "connected": connected,
               "orphaned": orphaned, "title": handle}
        if agent:
            row["agentIdentity"] = agent
        return row

    def save_orca(self):
        self.repo.set_orca_answer(
            "list.json", {"ok": True, "result": {"worktrees": self.list_rows}})
        self.repo.set_orca_answer(
            "terminals.json",
            {"ok": True, "result": {"terminals": self.terminals}})

    def commit_in(self, path, name):
        with open(os.path.join(path, name), "w") as fh:
            fh.write(name + "\n")
        git(path, "add", name)
        git(path, "commit", "-q", "-m", name)

    def worktree(self, name, commits=1, push=True, merge=False, orca=True,
                 dirty=False, unpushed=0):
        """A git worktree of the project on branch feat/<name>."""
        r = self.repo
        path = os.path.join(self.wts, name)
        branch = "feat/" + name
        git(r.dir, "worktree", "add", "-q", "-b", branch, path, "main")
        for i in range(commits):
            self.commit_in(path, "%s_%d.txt" % (name, i))
        if push:
            git(path, "push", "-q", "-u", "origin", branch)
        if merge:
            git(r.dir, "merge", "-q", "--no-ff", "-m", "Merge " + branch,
                branch)
            git(r.dir, "push", "-q", "origin", "main")
        for i in range(unpushed):
            self.commit_in(path, "%s_late_%d.txt" % (name, i))
        if dirty:
            with open(os.path.join(path, "notes.txt"), "w") as fh:
                fh.write("not committed\n")
        if orca:
            self.list_rows.append(self.list_row(path, branch))
            self.save_orca()
        return path, branch

    def merged_worktree(self, name="done", **kwargs):
        return self.worktree(name, merge=True, **kwargs)

    def branch_only(self, name, merge=True, push=True):
        """A branch with one commit and no worktree."""
        r = self.repo
        branch = "feat/" + name
        git(r.dir, "checkout", "-q", "-b", branch)
        self.commit_in(r.dir, name + ".txt")
        git(r.dir, "checkout", "-q", "main")
        if push:
            git(r.dir, "push", "-q", "origin", branch)
        if merge:
            git(r.dir, "merge", "-q", "--no-ff", "-m", "Merge " + branch,
                branch)
            if push:
                git(r.dir, "push", "-q", "origin", "main")
        return branch

    def has_local(self, branch):
        return bool(git(self.repo.dir, "branch", "--list", branch))

    def has_origin(self, branch):
        return bool(git(self.origin, "branch", "--list", branch))

    # ---- running ----

    def sweep(self, *args, **kwargs):
        if self.in_process(args, kwargs):
            return self.sweep_in_process(args, kwargs)
        return self.repo.run("agent-cleanup.sh", *args, **kwargs)

    # ---- the sweep in this process ----
    # test-slim-3: the Python sweep (agent_cleanup.main) runs here, with the roots, role
    # and runtime kind the wrapper would hand over. The wrapper keeps its own real starts
    # in the tests marked @real_shell, in the REAL_SHELL classes, and in every call that
    # has a role, a session pid, a lock, another folder or a flag besides --apply/--short.

    def in_process(self, args, kwargs):
        r = self.repo
        env = kwargs.get("env") or {}
        test = getattr(self, self._testMethodName)
        if (self.REAL_SHELL or getattr(test, "real_shell", False)
                or os.environ.get("AGENT_TEST_REAL_SHELL")
                or not set(args) <= {"--apply", "--short"}
                or set(kwargs) - {"env", "timeout"}
                or "AGENT_ROLE" in env or "CLAUDE_PID" in env or "AGENT_RUNTIME" in env
                or "HOME" in env or "PATH" in env or "CLAUDE_CODE_REMOTE" in env
                or r.home is not None or r.hidden):
            return False
        gitdir = os.path.join(r.dir, ".git")
        return not (os.path.exists(os.path.join(gitdir, "agent_main.lock"))
                    or os.path.exists(os.path.join(gitdir, "agent_main.closed")))

    def runtime_kind(self, env):
        """agent-runtime.sh kind: AGENT_RUNTIME, the runtime setting, else orca when the
        stub answers `orca worktree ps --json` (the same call, so the same log line)."""
        r = self.repo
        full = r._env(env)
        if full.get("AGENT_RUNTIME") in ("orca", "plain", "cloud"):
            return full["AGENT_RUNTIME"]
        try:
            with open(os.path.join(r.claude_dir(), "settings.json")) as fh:
                value = json.load(fh)["pluginConfigs"]["auto-pipeline@auto-pipeline"][
                    "options"].get("runtime")
        except (OSError, ValueError, KeyError):
            value = None
        if value in ("orca", "plain", "cloud"):
            return value
        orca = shutil.which("orca", path=full["PATH"])
        if not orca:
            return "plain"
        probe = subprocess.run([orca, "worktree", "ps", "--json"], env=full,
                               stdin=subprocess.DEVNULL, capture_output=True)
        return "orca" if probe.returncode == 0 else "plain"

    def sweep_in_process(self, args, kwargs):
        r = self.repo
        env = dict(kwargs.get("env") or {})
        mod = _CLEANUP_MOD.get("mod")
        if mod is None:
            import importlib.util
            spec = importlib.util.spec_from_file_location(
                "agent_cleanup__inproc", os.path.join(BIN, "agent_cleanup.py"))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _CLEANUP_MOD["mod"] = mod
        r.__dict__.setdefault("_py_modules", {})[
            os.path.join(r.plugin_bin, "agent_cleanup.py")] = mod
        argv = ["--root", r.dir, "--plugin", r.plugin,
                "--kind", self.runtime_kind(env)] + list(args)
        return r.run_py("agent_cleanup", *argv, env=env)

    def ok(self, *args, **kwargs):
        return self.assertOk(self.sweep(*args, **kwargs))

    def rows(self, out):
        lines = self.lines(out)
        if HEADER not in lines:
            return []
        rows = []
        for line in lines[lines.index(HEADER) + 1:]:
            if " | " not in line:
                break
            rows.append(line.split(" | "))
        return rows

    def row_for(self, out, what):
        for row in self.rows(out):
            if row[0] == what:
                return row
        self.fail("no kept row for %r in:\n%s" % (what, out))

    def orca_calls(self, verb):
        return [c for c in self.repo.calls() if c[:2] == verb]


# ---------------------------------------------------------------- usage


class TestUsage(CleanupCase):
    REAL_SHELL = True    # test-slim-3: usage, list mode and --apply through agent-cleanup.sh

    def test_help_names_apply(self):
        out = self.ok("-h")
        self.assertIn("--apply", out)

    def test_an_unknown_argument_is_refused(self):
        result = self.sweep("--force")
        self.assertEqual(result.returncode, 2)

    def test_list_mode_starts_with_the_header(self):
        out = self.ok()
        self.assertEqual(self.lines(out)[0], "=== cleanup ===")

    def test_nothing_at_all_says_so(self):
        out = self.ok("--apply")
        self.assertEqual([l for l in self.lines(out) if l],
                         ["=== cleanup ===", "nothing to clean"])


class TestMainManagerOnly(CleanupCase):
    REAL_SHELL = True    # test-slim-3: the role check is the wrapper's

    def setUp(self):
        super().setUp()
        self.path, self.branch = self.merged_worktree()
        self.repo.clear_calls()

    def assertRefused(self, result):
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("REFUSED", result.stderr)
        self.assertIn("main manager only", result.stderr)
        self.assertTrue(os.path.isdir(self.path))
        self.assertTrue(self.has_local(self.branch))
        self.assertTrue(self.has_origin(self.branch))
        self.assertEqual(self.repo.calls(), [])

    def test_a_task_manager_is_refused(self):
        self.assertRefused(self.sweep("--apply",
                                      env={"AGENT_ROLE": "task-manager"}))

    def test_a_worker_is_refused_even_in_list_mode(self):
        self.assertRefused(self.sweep(env={"AGENT_ROLE": "worker"}))

    def test_a_human_direct_helper_is_refused(self):
        # a live main manager (this test process) holds the lock
        with open(self.repo.path(".git", "agent_main.lock"), "w") as fh:
            fh.write("%d 2026-11-02 10:00 - -\n" % os.getpid())
        self.assertRefused(self.sweep("--apply",
                                      env={"CLAUDE_PID": "999999"}))

    def test_the_main_manager_runs(self):
        with open(self.repo.path(".git", "agent_main.lock"), "w") as fh:
            fh.write("%d 2026-11-02 10:00 - -\n" % os.getpid())
        self.ok("--apply", env={"CLAUDE_PID": str(os.getpid())})
        self.assertFalse(os.path.exists(self.path))


# ---------------------------------------------------------------- list mode


@shared_fixture(guard=REPO_BASE)   # test-slim-3: one set-up and one run for the class; the tests only read
class TestListChangesNothing(CleanupCase):
    def setUp(self):
        super().setUp()
        self.path, self.branch = self.merged_worktree()
        self.gone = self.branch_only("old")
        self.wip, _ = self.worktree("wip")
        self.terminals = [self.term("term_x", self.wip, connected=False)]
        self.save_orca()
        self.repo.clear_calls()
        self.out = self.ok()

    def test_it_says_what_it_would_remove(self):
        self.assertIn("would remove: worktree %s (branch %s)"
                      % (self.path, self.branch), self.lines(self.out))
        self.assertIn("would remove: branch %s (local, origin)" % self.gone,
                      self.lines(self.out))

    def test_it_says_what_it_would_close(self):
        self.assertIn("would close: pane term_x in %s (exited)" % self.wip,
                      self.lines(self.out))

    def test_everything_is_still_there(self):
        self.assertTrue(os.path.isdir(self.path))
        for branch in (self.branch, self.gone):
            self.assertTrue(self.has_local(branch))
            self.assertTrue(self.has_origin(branch))

    def test_no_orca_call_changes_anything(self):
        for call in self.repo.calls():
            self.assertNotIn(call[:2], (["worktree", "rm"],
                                        ["terminal", "close"]))


# ---------------------------------------------------------------- apply: safe


@shared_fixture(guard=REPO_BASE)   # test-slim-3: one set-up and one run for the class; the tests only read
class TestApplyRemovesAMergedWorktree(CleanupCase):
    def setUp(self):
        super().setUp()
        self.path, self.branch = self.merged_worktree()
        self.repo.set_worktree_lines([(self.path, "done", "idle"),
                                      ("/elsewhere", "other", "working")])
        self.repo.clear_calls()
        self.out = self.ok("--apply")

    def test_the_worktree_is_gone(self):
        self.assertFalse(os.path.exists(self.path))

    def test_orca_closed_its_panes_then_removed_it(self):
        calls = self.repo.calls()
        close = ["terminal", "close", "--worktree", "path:" + self.path,
                 "--all", "--json"]
        rm = ["worktree", "rm", "--worktree", "path:" + self.path, "--json"]
        self.assertIn(close, calls)
        self.assertIn(rm, calls)
        self.assertLess(calls.index(close), calls.index(rm))

    def test_never_forced(self):
        for call in self.repo.calls():
            self.assertNotIn("--force", call)

    def test_the_branch_is_gone_here_and_on_origin(self):
        self.assertFalse(self.has_local(self.branch))
        self.assertFalse(self.has_origin(self.branch))

    def test_its_worktree_line_is_dropped_the_other_stays(self):
        text = self.repo.read("agent_worktree.txt")
        self.assertNotIn(self.path, text)
        self.assertIn("/elsewhere | other | working", text)

    def test_it_says_so(self):
        self.assertIn("removed: worktree %s (branch %s)"
                      % (self.path, self.branch), self.lines(self.out))

    def test_main_is_untouched(self):
        self.assertTrue(self.has_local("main"))
        self.assertTrue(self.has_origin("main"))
        self.assertTrue(os.path.isdir(self.repo.dir))


class TestApplyPlainGitWorktree(CleanupCase):
    def test_a_worktree_orca_does_not_know_is_removed_with_git(self):
        path, branch = self.merged_worktree(orca=False)
        self.repo.clear_calls()
        self.ok("--apply")
        self.assertFalse(os.path.exists(path))
        self.assertFalse(self.has_local(branch))
        self.assertEqual(self.orca_calls(["worktree", "rm"]), [])
        self.assertNotIn(path, git(self.repo.dir, "worktree", "list"))

    def test_an_idle_or_done_agent_does_not_keep_it(self):
        path, _ = self.merged_worktree()
        self.repo.set_panes([{"path": path, "agents": ["done", "idle"]}])
        self.ok("--apply")
        self.assertFalse(os.path.exists(path))


# ---------------------------------------------------------------- apply: kept


class KeptCase(CleanupCase):
    def assertKept(self, path, branch, why):
        out = self.ok("--apply")
        self.assertTrue(os.path.isdir(path), "removed, should be kept")
        self.assertTrue(self.has_local(branch))
        row = self.row_for(out, "worktree " + path)
        self.assertEqual(row[1], "this machine")
        self.assertIn(why, row[2])
        self.assertTrue(row[3].strip(), "no suggestion")
        self.assertEqual(self.orca_calls(["worktree", "rm"]), [])
        return out


class TestKept(KeptCase):
    def test_unmerged(self):
        path, branch = self.worktree("wip")
        self.assertKept(path, branch, "unmerged")
        self.assertTrue(self.has_origin(branch))

    def test_uncommitted_changes(self):
        path, branch = self.merged_worktree(dirty=True)
        self.assertKept(path, branch, "uncommitted changes")
        self.assertTrue(os.path.exists(os.path.join(path, "notes.txt")))

    def test_unpushed(self):
        path, branch = self.merged_worktree(unpushed=1)
        self.assertKept(path, branch, "unpushed")

    def test_never_pushed_at_all(self):
        path, branch = self.worktree("local", push=False)
        self.assertKept(path, branch, "unpushed")

    def test_a_working_agent(self):
        path, branch = self.merged_worktree()
        self.repo.set_panes([{"path": path, "agents": ["working"]}])
        self.assertKept(path, branch, "live agent")

    def test_an_agent_waiting_for_permission(self):
        path, branch = self.merged_worktree()
        self.repo.set_panes([{"path": path, "agents": ["idle", "permission"]}])
        self.assertKept(path, branch, "live agent")

    def test_a_working_line(self):
        path, branch = self.merged_worktree()
        self.repo.set_worktree_lines([(path, "done", "working")])
        self.assertKept(path, branch, "registered working")

    def test_a_final_line(self):
        path, branch = self.merged_worktree()
        self.repo.set_worktree_lines([(path, "done", "final")])
        self.assertKept(path, branch, "registered final")

    def test_a_human_direct_line(self):
        path, branch = self.merged_worktree()
        with open(self.repo.path("agent_worktree.txt"), "w") as fh:
            fh.write("%s | task manager, human-direct | task: X | "
                     "since 2026-11-02 10:00\n" % path)
        self.assertKept(path, branch, "registered human-direct")

    def test_a_new_branch_with_no_commit_of_its_own(self):
        path, branch = self.worktree("fresh", commits=0)
        self.assertKept(path, branch, "no own commits")

    def test_a_detached_worktree(self):
        r = self.repo
        path = os.path.join(self.wts, "detached")
        git(r.dir, "worktree", "add", "-q", "--detach", path, "main")
        out = self.ok("--apply")
        self.assertTrue(os.path.isdir(path))
        self.assertIn("no branch", self.row_for(out, "worktree " + path)[2])

    def test_every_reason_is_named(self):
        path, branch = self.worktree("many", dirty=True, push=False)
        self.repo.set_panes([{"path": path, "agents": ["working"]}])
        out = self.assertKept(path, branch, "live agent")
        why = self.row_for(out, "worktree " + path)[2]
        for word in ("uncommitted changes", "unpushed", "unmerged"):
            self.assertIn(word, why)

    @real_shell
    def test_plain_mode_never_removes_a_worktree(self):
        self.repo.set_conf("runtime", "plain")
        path, branch = self.merged_worktree()
        self.repo.clear_calls()
        self.assertKept(path, branch, "not orca")
        self.assertEqual(self.repo.calls(), [])

    def test_the_main_checkout_is_never_a_row(self):
        self.merged_worktree()
        out = self.ok("--apply")
        self.assertNotIn("worktree " + self.repo.dir,
                         [row[0] for row in self.rows(out)])


@shared_fixture(guard=REPO_BASE)   # test-slim-3: one set-up and one run for the class; the tests only read
class TestTheTable(KeptCase):
    def setUp(self):
        super().setUp()
        self.wip, _ = self.worktree("wip")
        self.dirty, _ = self.merged_worktree("dirty", dirty=True)
        self.done, _ = self.merged_worktree("done")
        self.out = self.ok("--apply")

    def test_the_header(self):
        self.assertIn(HEADER, self.lines(self.out))

    def test_one_row_per_kept_item_four_fields(self):
        rows = self.rows(self.out)
        self.assertEqual(sorted(r[0] for r in rows),
                         sorted(["worktree " + self.wip,
                                 "worktree " + self.dirty]))
        for row in rows:
            self.assertEqual(len(row), 4, row)

    def test_the_kept_count(self):
        self.assertIn("kept: 2", self.lines(self.out))

    def test_the_removed_one_is_not_a_row(self):
        self.assertNotIn("worktree " + self.done,
                         [r[0] for r in self.rows(self.out)])


# ---------------------------------------------------------------- branches


class TestBranches(CleanupCase):
    def test_a_merged_branch_goes_here_and_on_origin(self):
        branch = self.branch_only("old")
        out = self.ok("--apply")
        self.assertFalse(self.has_local(branch))
        self.assertFalse(self.has_origin(branch))
        self.assertIn("removed: branch %s (local, origin)" % branch,
                      self.lines(out))

    def test_a_merged_local_only_branch(self):
        branch = self.branch_only("mine", push=False)
        # the branch was never pushed, its merge was
        git(self.repo.dir, "push", "-q", "origin", "main")
        out = self.ok("--apply")
        self.assertFalse(self.has_local(branch))
        self.assertIn("removed: branch %s (local)" % branch, self.lines(out))

    def test_a_merged_origin_only_branch(self):
        branch = self.branch_only("theirs")
        git(self.repo.dir, "branch", "-D", branch)
        out = self.ok("--apply")
        self.assertFalse(self.has_origin(branch))
        self.assertIn("removed: branch %s (origin)" % branch, self.lines(out))

    def test_an_unmerged_branch_is_kept(self):
        branch = self.branch_only("wip", merge=False)
        out = self.ok("--apply")
        self.assertTrue(self.has_local(branch))
        self.assertTrue(self.has_origin(branch))
        row = self.row_for(out, "branch " + branch)
        self.assertEqual(row[1], "local, origin")
        self.assertIn("unmerged", row[2])

    def test_main_is_never_deleted(self):
        self.branch_only("old")
        self.ok("--apply")
        self.assertTrue(self.has_local("main"))
        self.assertTrue(self.has_origin("main"))

    def test_plain_mode_still_removes_merged_branches(self):
        self.repo.set_conf("runtime", "plain")
        branch = self.branch_only("old")
        self.ok("--apply")
        self.assertFalse(self.has_local(branch))
        self.assertFalse(self.has_origin(branch))

    def test_no_origin_means_nothing_is_looked_at(self):
        git(self.repo.dir, "remote", "remove", "origin")
        branch = self.branch_only("old", push=False)
        path, _ = self.worktree("w", push=False)
        out = self.ok("--apply")
        self.assertTrue(self.has_local(branch))
        self.assertTrue(os.path.isdir(path))
        self.assertIn("no origin/main", out)
        self.assertEqual(self.ok("--apply", "--short"), "")


# ---------------------------------------------------------------- panes


class TestPanes(CleanupCase):
    def setUp(self):
        super().setUp()
        self.wip, _ = self.worktree("wip")
        self.gone = os.path.join(self.wts, "removed-long-ago")

    def run_with(self, terminals, *args):
        self.terminals = terminals
        self.save_orca()
        self.repo.clear_calls()
        return self.ok("--apply", *args)

    def closed(self):
        return [c[c.index("--terminal") + 1]
                for c in self.orca_calls(["terminal", "close"])
                if "--terminal" in c]

    def test_an_exited_pane_is_closed(self):
        out = self.run_with([self.term("t1", self.wip, connected=False)])
        self.assertEqual(self.closed(), ["t1"])
        self.assertIn(["terminal", "close", "--terminal", "t1", "--json"],
                      self.repo.calls())
        self.assertIn("closed: pane t1 in %s (exited)" % self.wip,
                      self.lines(out))

    def test_an_orphaned_disconnected_pane_of_a_done_task_is_closed(self):
        out = self.run_with([self.term("t2", self.wip, connected=False,
                                       orphaned=True)])
        self.assertEqual(self.closed(), ["t2"])
        self.assertIn("closed: pane t2 in %s (exited)" % self.wip,
                      self.lines(out))

    def test_a_connected_orphaned_pane_is_kept(self):
        # a pane made by `orca terminal create` from a script is headless: orphaned, but connected
        self.run_with([self.term("t2", self.wip, orphaned=True)])
        self.assertEqual(self.closed(), [])

    def test_a_pane_of_a_worktree_with_an_open_todo_line_is_kept(self):
        self.repo.set_worktree_lines([(self.wip, "wip", "idle")])
        with open(self.repo.path("agent_todo.txt"), "w") as fh:
            fh.write("wip | big | the work | est 60m | opened 2026-11-02 10:00 | by main\n")
        self.run_with([self.term("t2o", self.wip, connected=False, orphaned=True)])
        self.assertEqual(self.closed(), [])

    def test_a_pane_with_a_live_agent_is_kept(self):
        self.repo.set_panes([{"path": self.wip, "agents": ["working"]}])
        self.run_with([self.term("t2l", self.wip, connected=False, orphaned=True)])
        self.assertEqual(self.closed(), [])

    def test_a_pane_whose_worktree_is_gone_is_closed(self):
        out = self.run_with([self.term("t3", self.gone, agent="claude")])
        self.assertEqual(self.closed(), ["t3"])
        self.assertIn("closed: pane t3 in %s (worktree gone)" % self.gone,
                      self.lines(out))

    def test_a_live_pane_stays(self):
        self.run_with([self.term("t4", self.wip, agent="claude")])
        self.assertEqual(self.closed(), [])
        self.assertTrue(os.path.isdir(self.wip))

    def test_the_main_checkout_panes_are_never_touched(self):
        self.run_with([self.term("t5", self.repo.dir, connected=False),
                       self.term("t6", self.repo.dir, orphaned=True)])
        self.assertEqual(self.closed(), [])

    def test_another_repo_is_never_touched(self):
        self.run_with([self.term("t7", "/other/repo/wt", connected=False,
                                 repo_id=OTHER_REPO_ID),
                       self.term("t8", "/other/repo/gone",
                                 repo_id=OTHER_REPO_ID)])
        self.assertEqual(self.closed(), [])

    def test_plain_mode_has_no_panes(self):
        self.repo.set_conf("runtime", "plain")
        self.run_with([self.term("t9", self.wip, connected=False)])
        self.assertEqual(self.repo.calls(), [])


class TestDonePanes(CleanupCase):
    """A done pane is closed when its task is finished, else one kept row."""

    def setUp(self):
        super().setUp()
        self.path, self.branch = self.worktree("fin")   # pushed, not merged: kept

    def write(self, name, text):
        with open(self.repo.path(name), "w") as fh:
            fh.write(text)

    def finished(self, name="fin"):
        self.write("agent_completed.txt",
                   "2026-11-02 | %s | the login form | data repo=project type=script "
                   "lane=full mock=no est=60 work=50 wait=0 clock=70 bounces=0 workers=1 "
                   "files=2 lines=40 tests=5 adds=0\n" % name)

    def open_todo(self, name="fin"):
        self.write("agent_todo.txt", "%s | big | the login form | est 60m | "
                   "opened 2026-11-02 10:00 | by main\n" % name)

    def run_with(self, states, path=None, terminals=None, apply_=True):
        path = path or self.path
        self.repo.set_panes([{"path": path, "agents": states}])
        self.terminals = (terminals if terminals is not None
                          else [self.term("t1", path, agent="claude")])
        self.save_orca()
        self.repo.clear_calls()
        return self.ok("--apply") if apply_ else self.ok()

    def closed(self):
        return [c[c.index("--terminal") + 1]
                for c in self.orca_calls(["terminal", "close"])
                if "--terminal" in c]

    def test_a_done_pane_of_a_finished_task_is_closed(self):
        self.repo.set_worktree_lines([(self.path, "fin", "idle")])
        self.finished()
        out = self.run_with(["done"])
        self.assertEqual(self.closed(), ["t1"])
        self.assertIn(["terminal", "close", "--terminal", "t1", "--json"], self.repo.calls())
        self.assertIn("closed: pane t1 in %s (done, task finished)" % self.path,
                      self.lines(out))
        self.assertTrue(os.path.isdir(self.path), "the worktree itself stays (unmerged)")

    def test_a_dropped_task_is_finished_too(self):
        self.repo.set_worktree_lines([(self.path, "fin", "working")])
        self.write("agent_completed.txt", "2026-11-02 | fin | the login form | est 60m "
                   "actual - | dropped: the owner said no\n")
        self.run_with(["done"])
        self.assertEqual(self.closed(), ["t1"])

    def test_the_task_name_is_the_module_of_its_line(self):
        self.repo.set_worktree_lines([(self.path, "login-form", "idle")])
        self.finished("login-form")
        self.run_with(["done"])
        self.assertEqual(self.closed(), ["t1"])

    def test_a_done_pane_of_an_open_task_is_kept(self):
        self.repo.set_worktree_lines([(self.path, "fin", "final")])
        self.open_todo()
        out = self.run_with(["done"])
        self.assertEqual(self.closed(), [])
        row = self.row_for(out, "pane t1")
        self.assertEqual(row[1], "this machine")
        self.assertIn("done pane, task fin not finished", row[2])
        self.assertTrue(row[3].strip(), "no suggestion")

    def test_an_open_todo_line_wins_over_an_old_completed_one(self):
        self.repo.set_worktree_lines([(self.path, "fin", "working")])
        self.finished()
        self.open_todo()
        self.run_with(["done"])
        self.assertEqual(self.closed(), [])

    def test_no_line_and_not_merged_is_kept(self):
        # a task dispatched from another machine never has a line here: it may
        # wait on its merge
        out = self.run_with(["done"])
        self.assertEqual(self.closed(), [])
        self.assertIn("not finished", self.row_for(out, "pane t1")[2])

    def test_no_line_and_merged_is_finished(self):
        path, _ = self.merged_worktree("old", dirty=True)   # kept: uncommitted
        out = self.run_with(["done"], path=path)
        self.assertEqual(self.closed(), ["t1"])
        self.assertIn("closed: pane t1 in %s (done, task finished)" % path, self.lines(out))
        self.assertTrue(os.path.isdir(path))

    def test_no_line_and_no_own_commits_is_kept(self):
        # a task manager that has only just started: its tip is still main's
        path, _ = self.worktree("fresh", commits=0)
        out = self.run_with(["done"], path=path)
        self.assertEqual(self.closed(), [])
        self.assertIn("not finished", self.row_for(out, "pane t1")[2])

    def test_a_human_direct_session_is_kept(self):
        with open(self.repo.path("agent_worktree.txt"), "w") as fh:
            fh.write("%s | task manager, human-direct | task: Stock Lock Page | "
                     "since 2026-11-02 10:00\n" % self.path)
        self.finished()
        out = self.run_with(["done"])
        self.assertEqual(self.closed(), [])
        self.assertIn("done pane, human-direct", self.row_for(out, "pane t1")[2])

    def test_a_busy_or_idle_pane_is_never_closed(self):
        self.repo.set_worktree_lines([(self.path, "fin", "idle")])
        self.finished()
        for states in (["working"], ["permission"], ["done", "working"], ["idle"],
                       ["done", "permission"]):
            with self.subTest(states=states):
                out = self.run_with(states)
                self.assertEqual(self.closed(), [])
                self.assertNotIn("pane t1", [r[0] for r in self.rows(out)])

    def test_list_mode_only_says_it(self):
        self.repo.set_worktree_lines([(self.path, "fin", "idle")])
        self.finished()
        out = self.run_with(["done"], apply_=False)
        self.assertEqual(self.closed(), [])
        self.assertIn("would close: pane t1 in %s (done, task finished)" % self.path,
                      self.lines(out))

    def test_the_main_checkout_and_another_repo_are_never_touched(self):
        self.finished(os.path.basename(self.repo.dir))
        self.run_with(["done"], path=self.repo.dir,
                      terminals=[self.term("t5", self.repo.dir, agent="claude")])
        self.assertEqual(self.closed(), [])
        self.finished()
        self.run_with(["done"], terminals=[self.term("t7", self.path, agent="claude",
                                                     repo_id=OTHER_REPO_ID)])
        self.assertEqual(self.closed(), [])

    def test_a_removed_worktree_is_closed_once(self):
        path, _ = self.merged_worktree("gone")      # safe: removed with its panes
        self.repo.set_worktree_lines([(path, "gone", "idle")])
        self.finished("gone")
        self.run_with(["done"], path=path)
        self.assertFalse(os.path.exists(path))
        self.assertEqual(self.closed(), [])          # --worktree --all did it
        self.assertEqual(len(self.orca_calls(["terminal", "close"])), 1)


# ---------------------------------------------------------------- paired machines


class RemoteCase(CleanupCase):
    ENV = "pc2"
    REMOTE_MAIN = "/remote/auto/main"

    def setUp(self):
        super().setUp()
        self.repo.set_orca_answer(
            "envs.json", {"ok": True, "result": {"environments": [
                {"name": self.ENV}]}})
        self.remote_rows = [self.list_row(self.REMOTE_MAIN, "main", main=True,
                                          head="1" * 40, repo_id="r-remote")]
        self.remote_terms = []
        self.remote_ps = []
        self.save_remote()

    def save_remote(self):
        r = self.repo
        r.set_orca_answer("list.json", {"ok": True, "result": {
            "worktrees": self.remote_rows}}, env=self.ENV)
        r.set_orca_answer("terminals.json", {"ok": True, "result": {
            "terminals": self.remote_terms}}, env=self.ENV)
        rows = [{"path": p, "agents": [{"state": s, "agentType": "claude"}
                                       for s in states]}
                for p, states in self.remote_ps]
        r.set_orca_answer("ps.json", {"ok": True, "result": {
            "worktrees": rows}}, env=self.ENV)

    def remote_worktree(self, path, branch, head):
        self.remote_rows.append(self.list_row(path, branch, head=head,
                                              repo_id="r-remote"))
        self.save_remote()

    def merged_remote(self, name="rdone"):
        """A branch made and merged here, standing in for one made on pc2."""
        branch = self.branch_only(name)
        head = git(self.repo.dir, "rev-parse", branch)
        git(self.repo.dir, "branch", "-D", branch)
        path = "/remote/wts/" + name
        self.remote_worktree(path, branch, head)
        return path, branch


class TestRemote(RemoteCase):
    def test_every_remote_call_names_the_machine(self):
        self.ok("--apply")
        remote = [c for c in self.repo.calls() if "--environment" in c]
        verbs = sorted(" ".join(c[:2]) for c in remote)
        for verb in ("worktree list", "worktree ps", "terminal list"):
            self.assertIn(verb, verbs)
        for call in remote:
            self.assertEqual(call[call.index("--environment") + 1], self.ENV)

    def test_a_merged_remote_worktree_is_listed_never_removed(self):
        path, branch = self.merged_remote()
        out = self.ok("--apply")
        self.assertEqual(self.orca_calls(["worktree", "rm"]), [])
        row = self.row_for(out, "worktree " + path)
        self.assertEqual(row[1], self.ENV)
        self.assertIn("changes on %s not checked from here" % self.ENV, row[2])
        self.assertIn("orca worktree rm --environment %s --worktree path:%s"
                      % (self.ENV, path), row[3])

    def test_its_branch_stays_on_origin(self):
        _, branch = self.merged_remote()
        self.ok("--apply")
        self.assertTrue(self.has_origin(branch))

    def test_a_remote_pane_of_a_task_with_an_on_machine_todo_line_is_kept(self):
        path, _ = self.merged_remote("rtodo")
        self.remote_terms = [{"handle": "rt1", "connected": False, "orphaned": True,
                              "worktreeId": "r-remote::" + path, "worktreePath": path}]
        self.save_remote()
        close = ["terminal", "close", "--terminal", "rt1", "--json",
                 "--environment", self.ENV]

        def todo(machine):
            # the task name is not the folder name: only the " | on <machine> <path>" field can match
            with open(self.repo.path("agent_todo.txt"), "w") as fh:
                fh.write("rtask | big | the work | est 60m | opened 2026-11-02 10:00 | by main"
                         " | on %s %s\n" % (machine, path))
            self.repo.clear_calls()
            self.ok("--apply")
            return self.orca_calls(["terminal", "close"])

        self.assertEqual(todo("pc3"), [close], "another machine's line: closed")
        self.assertEqual(todo(self.ENV), [], "this machine's line: kept")

    def test_a_live_remote_agent(self):
        path, _ = self.merged_remote()
        self.remote_ps = [(path, ["working"])]
        self.save_remote()
        out = self.ok("--apply")
        self.assertIn("live agent", self.row_for(out, "worktree " + path)[2])

    def test_a_remote_head_origin_never_saw(self):
        path = "/remote/wts/secret"
        self.remote_worktree(path, "feat/secret", "ab" * 20)
        out = self.ok("--apply")
        self.assertIn("unpushed", self.row_for(out, "worktree " + path)[2])

    def test_another_repo_on_the_machine_is_ignored(self):
        self.remote_rows.append(self.list_row(
            "/remote/other/wt", "feat/x", head="2" * 40, repo_id="r-other",
            project_id="github:owner/other"))
        self.save_remote()
        out = self.ok("--apply")
        self.assertNotIn("/remote/other/wt", out)

    def test_an_exited_remote_pane_is_closed_there(self):
        path, _ = self.merged_remote()
        self.remote_terms = [self.term("rt1", path, connected=False,
                                       repo_id="r-remote"),
                             self.term("rt2", self.REMOTE_MAIN,
                                       connected=False, repo_id="r-remote")]
        self.save_remote()
        self.ok("--apply")
        closes = self.orca_calls(["terminal", "close"])
        self.assertEqual(len(closes), 1, closes)
        call = closes[0]
        self.assertEqual(call[call.index("--terminal") + 1], "rt1")
        self.assertEqual(call[call.index("--environment") + 1], self.ENV)


class TestUnreachable(RemoteCase):
    def test_down_is_one_line_and_the_rest_still_runs(self):
        self.repo.set_orca_env_state(self.ENV, "down")
        path, _ = self.merged_worktree()
        out = self.ok("--apply")
        self.assertIn("%s unreachable, not checked" % self.ENV,
                      self.lines(out))
        self.assertFalse(os.path.exists(path))

    def test_a_hang_never_hangs_the_sweep(self):
        self.repo.set_orca_env_state(self.ENV, "hang")
        started = time.time()
        # test-slim-3: a 1 s cut-off per orca call (test env: 3) against the stub's 60 s hang; the bound scales
        # with it (was 20 s at 3 s: about 6 cut calls; now 7 s at 1 s: still about 6)
        out = self.ok("--apply", timeout=40, env={"AGENT_CLEANUP_TIMEOUT": "1"})
        self.assertLess(time.time() - started, 7)
        self.assertIn("%s unreachable, not checked" % self.ENV,
                      self.lines(out))

    def test_an_origin_branch_waits_for_the_machine(self):
        self.repo.set_orca_env_state(self.ENV, "down")
        branch = self.branch_only("old")
        out = self.ok("--apply")
        self.assertFalse(self.has_local(branch))
        self.assertTrue(self.has_origin(branch))
        row = self.row_for(out, "branch " + branch)
        self.assertEqual(row[1], "origin")
        self.assertIn("unreachable", row[2])

    def test_short_form_line(self):
        self.repo.set_orca_env_state(self.ENV, "down")
        out = self.ok("--apply", "--short")
        self.assertIn("CLEANUP: %s unreachable, not checked" % self.ENV,
                      self.lines(out))


# ---------------------------------------------------------------- processes


FAKE_RESOURCES = """#!/usr/bin/env bash
echo "$* repo=${AGENT_RELIEF_REPO:-}" >> "%s"
[ "${1:-}" = stop-leftovers ] || exit 0
echo "stopped 2 finished test monitors"
echo "stopped 0 monitors of nothing"
echo "stopped monitor of project (no live main manager)"
"""


class TestProcesses(CleanupCase):
    def setUp(self):
        super().setUp()
        self.log = os.path.join(self.repo.base, "resources.log")
        self.repo.write_bin_script("agent-resources.sh",
                                   FAKE_RESOURCES % self.log)

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as fh:
            return [l.strip() for l in fh if l.strip()]

    def test_apply_stops_the_pipeline_leftovers_of_this_repo(self):
        out = self.ok("--apply")
        self.assertEqual(self.calls(),
                         ["stop-leftovers repo=%s" % self.repo.dir])
        self.assertIn("stopped 2 finished test monitors", self.lines(out))
        self.assertIn("stopped monitor of project (no live main manager)",
                      self.lines(out))
        self.assertNotIn("stopped 0 monitors of nothing", out)

    def test_they_count(self):
        out = self.ok("--apply", "--short")
        self.assertEqual(self.lines(out)[0], "CLEANUP: removed 3, kept 0.")

    def test_list_mode_stops_nothing(self):
        self.ok()
        self.assertEqual(self.calls(), [])


# ---------------------------------------------------------------- short form


class TestShort(CleanupCase):
    def test_nothing_to_do_prints_nothing(self):
        self.assertEqual(self.ok("--apply", "--short"), "")

    @real_shell
    def test_removed_only(self):
        self.merged_worktree()
        out = self.ok("--apply", "--short")
        self.assertEqual(self.lines(out), ["CLEANUP: removed 1, kept 0."])

    def test_removed_and_kept_points_at_the_table(self):
        self.merged_worktree()
        self.worktree("wip")
        out = self.ok("--apply", "--short")
        self.assertEqual(
            self.lines(out)[0],
            "CLEANUP: removed 1, kept 1. Table for the human: "
            "%s/bin/agent-cleanup.sh" % self.repo.plugin)

    def test_a_branch_removed_with_its_worktree_counts_once(self):
        self.merged_worktree()
        self.branch_only("old")
        out = self.ok("--apply", "--short")
        self.assertEqual(self.lines(out)[0], "CLEANUP: removed 2, kept 0.")

    @real_shell
    def test_list_mode_says_would(self):
        path, _ = self.merged_worktree()
        out = self.ok("--short")
        self.assertEqual(self.lines(out)[0],
                         "CLEANUP: would remove 1, kept 0.")
        self.assertTrue(os.path.isdir(path))


# ---------------------------------------------------------------- the relief verb


LOOP = """#!/usr/bin/env bash
trap 'exit 0' TERM
while true; do
  sleep 300 &
  wait $!
done
"""


def alive(proc):
    return proc.poll() is None


def wait_until(fn, timeout=8):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if fn():
            return True
        time.sleep(0.1)
    return fn()


class TestStopLeftovers(unittest.TestCase):
    """The real bin/agent-resources.sh, scoped to this test's own folder."""

    SCRIPT = os.path.join(ROOT, "bin", "agent-resources.sh")

    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="leftover_"))
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)

    def spawn(self, script, cwd=None):
        proc = subprocess.Popen(["bash", script, "--all"], cwd=cwd,
                                stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                                start_new_session=True)

        def reap():
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        self.addCleanup(reap)
        # running = its loop already has its `sleep` child, so bash has read
        # the script (a folder removed before that just makes bash fail)
        self.assertTrue(wait_until(lambda: alive(proc) and subprocess.run(
            ["pgrep", "-P", str(proc.pid)], capture_output=True).returncode == 0),
            "fake monitor loop never started")
        return proc

    def fake(self, *parts):
        path = os.path.join(self.base, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(LOOP)
        os.chmod(path, 0o755)
        return path

    def repo(self, name):
        path = os.path.join(self.base, name)
        os.makedirs(path)
        subprocess.run(["git", "init", "-q", path], check=True,
                       capture_output=True)
        return path

    def run_it(self, repo=""):
        with open(self.SCRIPT) as fh:
            if "AGENT_RELIEF_ONLY_UNDER" not in fh.read():
                self.fail("agent-resources.sh lost its scope guard")
        env = dict(os.environ, AGENT_FAKE_RAM="10", AGENT_FAKE_CPU="10",
                   AGENT_RELIEF_ONLY_UNDER=self.base, AGENT_RELIEF_REPO=repo)
        return subprocess.run([self.SCRIPT, "stop-leftovers"], env=env,
                              stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=60)

    def test_a_test_monitor_whose_folder_is_gone_is_stopped(self):
        script = self.fake("auto_pipeline_gone1", "plugin", "bin",
                           "agent-watch.sh")
        proc = self.spawn(script)
        shutil.rmtree(os.path.join(self.base, "auto_pipeline_gone1"))
        result = self.run_it()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("stopped 1 finished test watches", result.stdout)
        self.assertTrue(wait_until(lambda: not alive(proc)))

    def test_a_test_monitor_still_running_its_test_stays(self):
        script = self.fake("auto_pipeline_live1", "plugin", "bin",
                           "agent-watch.sh")
        proc = self.spawn(script)
        result = self.run_it()
        self.assertIn("stopped 0 finished test watches", result.stdout)
        time.sleep(0.3)
        self.assertTrue(alive(proc))

    def test_an_orphan_monitor_of_another_repo_stays(self):
        mine = self.repo("mine")
        other = self.repo("other")
        script = self.fake("tools", "agent-watch.sh")
        proc = self.spawn(script, cwd=other)
        self.run_it(repo=mine)
        time.sleep(0.3)
        self.assertTrue(alive(proc), "another repo's monitor was stopped")

    def test_an_orphan_monitor_of_this_repo_is_stopped(self):
        mine = self.repo("mine")
        script = self.fake("tools", "agent-watch.sh")
        proc = self.spawn(script, cwd=mine)
        result = self.run_it(repo=mine)
        self.assertIn("stopped watch of mine", result.stdout)
        self.assertTrue(wait_until(lambda: not alive(proc)))

    def test_no_table_and_no_resources_line(self):
        result = self.run_it()
        self.assertNotIn("PROCESS | MB", result.stdout)
        self.assertNotIn("RESOURCES:", result.stdout)


# ---------------------------------------------------------------- wiring: start


class TestStartWiring(CleanupCase):
    def start(self, **kwargs):
        # A live session pid, the way a real hook sees one. Without it the
        # role comes from the runner's process tree: under a runner with no
        # claude ancestor, agent-start.sh (which writes the lock) and its
        # child agent-cleanup.sh each fall back to their own $PPID, the child
        # reads itself as "second" and refuses, and no sweep runs. A test
        # that wants another pid passes its own CLAUDE_PID.
        env = dict(kwargs.pop("env", None) or {})
        env.setdefault("CLAUDE_PID", str(os.getpid()))
        return self.repo.run("agent-start.sh", env=env, **kwargs)

    def test_a_main_manager_start_sweeps(self):
        path, _ = self.merged_worktree()
        out = self.assertOk(self.start())
        self.assertFalse(os.path.exists(path))
        lines = self.lines(out)
        clean = [i for i, l in enumerate(lines)
                 if l.startswith("CLEANUP: removed 1")]
        self.assertEqual(len(clean), 1, out)
        rules = next(i for i, l in enumerate(lines) if l.startswith("RULES:"))
        self.assertLess(clean[0], rules)

    def test_it_comes_before_the_state_block(self):
        self.merged_worktree()
        with open(self.repo.path("agent_state.txt"), "w") as fh:
            fh.write("brief\n")
        lines = self.lines(self.assertOk(self.start()))
        clean = next(i for i, l in enumerate(lines) if l.startswith("CLEANUP:"))
        state = lines.index("agent_state.txt: 1 lines")
        self.assertLess(clean, state)

    def test_it_sweeps_once_even_with_auto_resume(self):
        self.merged_worktree()
        self.repo.set_conf("auto_resume", "yes")
        self.repo.clear_calls()
        self.assertOk(self.start())
        self.assertEqual(len(self.orca_calls(["environment", "list"])), 1)

    def test_a_spawned_agent_start_does_not(self):
        path, _ = self.merged_worktree()
        out = self.assertOk(self.start(env={"AGENT_ROLE": "task-manager"}))
        self.assertTrue(os.path.isdir(path))
        self.assertNotIn("CLEANUP:", out)

    def test_a_human_direct_start_does_not(self):
        path, _ = self.merged_worktree()
        with open(self.repo.path(".git", "agent_main.lock"), "w") as fh:
            fh.write("%d 2026-11-02 10:00 - -\n" % os.getpid())
        out = self.assertOk(self.start(env={"CLAUDE_PID": "999999"}))
        self.assertTrue(os.path.isdir(path))
        self.assertNotIn("CLEANUP:", out)

    def test_compact_and_clear_do_not(self):
        path, _ = self.merged_worktree()
        for source in ("compact", "clear"):
            with self.subTest(source=source):
                stdin = json.dumps({"cwd": self.repo.dir, "source": source,
                                    "session_id": "s-" + source})
                out = self.assertOk(self.start(stdin=stdin))
                self.assertTrue(os.path.isdir(path))
                self.assertNotIn("CLEANUP:", out)

    def test_nothing_to_clean_adds_no_line(self):
        out = self.assertOk(self.start())
        self.assertNotIn("CLEANUP:", out)

    def test_a_busy_start_still_fits_the_cap(self):
        self.repo.set_orca_answer(
            "envs.json", {"ok": True, "result": {"environments": [
                {"name": "pc2"}, {"name": "pc3"}]}})
        self.repo.set_orca_env_state("pc2", "down")
        self.repo.set_orca_env_state("pc3", "down")
        self.merged_worktree()
        self.worktree("wip")
        with open(self.repo.path("agent_state.txt"), "w") as fh:
            for i in range(60):
                fh.write("%02d %s\n" % (i, "x" * 400))
        with open(self.repo.path("agent_worktree.txt"), "w") as fh:
            for i in range(4):
                fh.write("/very/long/path/to/worktree/number_%d | module_%d | "
                         "working | since 2026-09-22 10:00\n" % (i, i))
        out = pointer_part(self.assertOk(self.start()))
        self.assertLessEqual(len(out.encode()), 2000,
                             "hook is %d bytes\n%s" % (len(out.encode()), out))
        self.assertIn("CLEANUP: pc2 unreachable, not checked", out)
        self.assertIn("CLEANUP: pc3 unreachable, not checked", out)
        # kept: the unmerged worktree, and the merged one's origin branch,
        # which waits until every paired machine answers
        self.assertIn("CLEANUP: removed 1, kept 2.", out)
        # the lines a start never drops to make room, however long the path
        lines = self.lines(out)
        for prefix in ("ROLE:", "PROJECT:", "RESOURCES:", "LANGUAGE:",
                       "PERMISSION:", "YOU:", "RULES:", "QUIZ:"):   # settings-configure: no AUTO UPDATE line
            self.assertTrue(any(l.startswith(prefix) for l in lines),
                            "%s line missing\n%s" % (prefix, out))
        # S8: the state file is at least pointed to: its pointer line, or its
        # header with the "truncated" marker. A bare header (no hint that
        # anything was left out) is not enough.
        self.assertTrue(
            "agent_state.txt: 60 lines, read it now (S8)" in lines
            or ("agent_state.txt: 60 lines" in lines
                and "  (truncated, read the file)" in lines),
            "agent_state.txt pointer missing\n%s" % out)
        # the worktree header keeps the real count; rows cut to fit end in
        # one "(<n> more ...)" line naming the file
        self.assertIn("agent_worktree.txt: 4 lines", lines)
        rows = [l for l in lines if l.startswith("  /very/long/path/to/worktree/")]
        if len(rows) < 4:
            more = [l for l in lines if l.startswith("  (%d more" % (4 - len(rows)))]
            self.assertEqual(len(more), 1, out)
            self.assertIn("agent_worktree.txt", more[0])
        # batch-fix: this repo still tracks its agent files, so the start names files move
        # (agent-files fix 1 A); that line sits after the worktree rows and is never cut with them
        self.assertTrue(any(l.startswith("AGENT FILES: ") and "files move" in l for l in lines), out)


class TestStartWiringLongPath(TestStartWiring):
    """Every start-wiring case again, under a long temp path (a Claude Code
    scratchpad is ~140 characters). The project and plugin paths are printed
    several times, so the 2000-byte cap must hold by cutting, not by luck."""

    LONG = 160

    def setUp(self):
        _fixture_repo()   # test-slim-3: built here, not under the long temp folder set below
        base = os.path.realpath(tempfile.gettempdir())
        pad = max(1, self.LONG - len(base) - 1)
        long_dir = os.path.join(base, "p" * pad)
        os.makedirs(long_dir, exist_ok=True)
        # runs after the repo's own cleanup (LIFO); left alone if not empty
        self.addCleanup(lambda: os.path.isdir(long_dir) and not os.listdir(long_dir)
                        and os.rmdir(long_dir))
        old = tempfile.tempdir
        tempfile.tempdir = long_dir
        try:
            super().setUp()
        finally:
            tempfile.tempdir = old
        self.assertGreaterEqual(len(self.repo.base), self.LONG)


# ---------------------------------------------------------------- wiring: resume


class TestResumeWiring(CleanupCase):
    def resume(self, *args, **kwargs):
        return self.repo.run("agent-resume.sh", *args, **kwargs)

    def test_a_main_manager_resume_sweeps_and_prints_it_last(self):
        path, _ = self.merged_worktree()
        self.repo.set_worktree_lines([(path, "done", "idle")])
        out = self.assertOk(self.resume())
        self.assertFalse(os.path.exists(path))
        lines = [l for l in self.lines(out) if l]
        self.assertEqual(lines[-1], "CLEANUP: removed 1, kept 0.")
        # swept before the table was read: the removed line is not a row
        self.assertNotIn(path + " | idle", out)

    def test_dry_run_removes_nothing(self):
        path, _ = self.merged_worktree()
        out = self.assertOk(self.resume("--dry-run"))
        self.assertTrue(os.path.isdir(path))
        self.assertIn("CLEANUP: would remove 1, kept 0.", self.lines(out))

    def test_already_swept_by_the_start(self):
        path, _ = self.merged_worktree()
        out = self.assertOk(self.resume(env={"AGENT_CLEANUP_DONE": "1"}))
        self.assertTrue(os.path.isdir(path))
        self.assertNotIn("CLEANUP:", out)

    def test_a_spawned_agent_does_not(self):
        path, _ = self.merged_worktree()
        self.assertOk(self.resume(env={"AGENT_ROLE": "task-manager"}))
        self.assertTrue(os.path.isdir(path))


# ---------------------------------------------------------------- wiring: todo done


class TestTodoDoneWiring(CleanupCase):
    def todo(self, *args, **kwargs):
        return self.repo.run("agent-file.sh", "todo", *args, **kwargs)

    def setUp(self):
        super().setUp()
        self.path, _ = self.merged_worktree()
        self.assertOk(self.todo("add", "done", "big", "the work", "30"))

    def test_the_last_task_closing_sweeps(self):
        out = self.assertOk(self.todo("done", "done"))
        self.assertFalse(os.path.exists(self.path))
        lines = self.lines(out)
        time_data = next(i for i, l in enumerate(lines)
                         if l.startswith("TIME DATA:"))
        clean = lines.index("CLEANUP: removed 1, kept 0.")
        self.assertLess(time_data, clean)

    def test_an_open_task_left_does_not(self):
        self.assertOk(self.todo("add", "next", "big", "more work", "30"))
        out = self.assertOk(self.todo("done", "done"))
        self.assertTrue(os.path.isdir(self.path))
        self.assertNotIn("CLEANUP:", out)

    def test_a_live_worktree_line_does_not(self):
        for status in ("working", "final"):
            with self.subTest(status=status):
                self.repo.set_worktree_lines([("/x/live", "x", status)])
                self.assertOk(self.todo("add", "done", "big", "w", "30"))
                out = self.assertOk(self.todo("done", "done"))
                self.assertTrue(os.path.isdir(self.path))
                self.assertNotIn("CLEANUP:", out)

    def test_an_idle_line_does_not_stop_it(self):
        self.repo.set_worktree_lines([(self.path, "done", "idle")])
        self.assertOk(self.todo("done", "done"))
        self.assertFalse(os.path.exists(self.path))

    def test_a_task_manager_closing_a_task_does_not(self):
        out = self.assertOk(self.todo("done", "done",
                                      env={"AGENT_ROLE": "task-manager"}))
        self.assertTrue(os.path.isdir(self.path))
        self.assertNotIn("CLEANUP:", out)

    def test_a_failed_sweep_never_fails_todo_done(self):
        self.repo.write_bin_script("agent-cleanup.sh",
                                   "#!/usr/bin/env bash\necho boom >&2\n"
                                   "exit 1\n")
        result = self.todo("done", "done")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("todo done: done", result.stdout)
        self.assertEqual(self.repo.read("agent_todo.txt").strip(), "")


class TestSquashMerged(CleanupCase):
    """A squash-merged branch is not an ancestor of main: a MERGED PR whose last commit is the tip, or an equal
    tree, makes it removable. Every protection still wins."""

    def stub(self, merged=None, oid="", mc=""):
        with open(self.gh, "w") as fh:
            fh.write("#!/bin/sh\n"
                     "case \"$*\" in\n"
                     "  *\"--state merged --head %s \"*) echo '[{\"number\":205,\"mergeCommit\":{\"oid\":\"%s\"}}]';;\n"
                     "  \"pr view 205 \"*) echo '{\"headRefOid\":\"%s\"}';;\n"
                     "  *) echo '[]';;\nesac\n" % (merged or "none", mc, oid))

    def squashed(self, name="trip", extra=True):
        """A pushed branch whose change reached main as a new commit (squash); main moved on after it."""
        d = self.repo.dir
        branch = "chore/" + name
        git(d, "checkout", "-q", "-b", branch)
        self.commit_in(d, name + ".txt")
        git(d, "push", "-q", "origin", branch)
        tip = git(d, "rev-parse", branch).strip()
        git(d, "checkout", "-q", "main")
        with open(os.path.join(d, name + ".txt"), "w") as fh:
            fh.write(name + ".txt\n")
        git(d, "add", name + ".txt")
        git(d, "commit", "-q", "-m", "squash " + name)    # the squash commit: same file, new commit
        self.squash_sha = git(d, "rev-parse", "HEAD").strip()
        if extra:
            self.commit_in(d, "later.txt")
        git(d, "push", "-q", "origin", "main")
        return branch, tip

    def test_a_squash_merged_branch_with_a_merged_pr_is_removed(self):
        branch, tip = self.squashed()
        self.stub(branch, tip, self.squash_sha)
        out = self.ok("--apply")
        self.assertFalse(self.has_origin(branch), out)
        self.assertIn("removed: branch %s" % branch, out)
        self.assertIn("merged (PR #205 squash)", out)

    def test_the_list_run_says_would_remove_with_the_reason(self):
        branch, tip = self.squashed()
        self.stub(branch, tip)
        out = self.ok()
        self.assertTrue(self.has_origin(branch), out)
        self.assertIn("would remove: branch %s" % branch, out)
        self.assertIn("merged (PR #205", out)

    def test_a_newer_commit_after_the_merged_pr_keeps_it(self):
        branch, tip = self.squashed()
        d = self.repo.dir
        git(d, "checkout", "-q", branch)
        self.commit_in(d, "after-merge.txt")   # a commit newer than the PR's last one
        git(d, "push", "-q", "origin", branch)
        git(d, "checkout", "-q", "main")
        self.stub(branch, tip)
        out = self.ok("--apply")
        self.assertTrue(self.has_origin(branch), out)
        self.assertNotIn("removed: branch %s" % branch, out)

    def test_a_local_copy_ahead_of_the_pr_keeps_it(self):
        branch, tip = self.squashed()
        d = self.repo.dir
        git(d, "checkout", "-q", branch)
        self.commit_in(d, "more.txt")
        git(d, "checkout", "-q", "main")
        self.stub(branch, tip)
        out = self.ok("--apply")
        self.assertTrue(self.has_origin(branch), out)
        self.assertTrue(self.has_local(branch), out)

    def test_a_protected_name_with_a_merged_pr_stays(self):
        d = self.repo.dir
        git(d, "checkout", "-q", "-b", "staging")
        self.commit_in(d, "st.txt")
        git(d, "push", "-q", "origin", "staging")
        tip = git(d, "rev-parse", "staging").strip()
        git(d, "checkout", "-q", "main")
        self.commit_in(d, "other.txt")
        git(d, "push", "-q", "origin", "main")
        self.stub("staging", tip)
        out = self.ok("--apply")
        self.assertTrue(self.has_origin("staging"), out)

    def test_an_open_pr_wins_over_a_merged_one(self):
        branch, tip = self.squashed()
        with open(self.gh, "w") as fh:
            fh.write("#!/bin/sh\n"
                     "case \"$*\" in\n"
                     "  *\"--head %s --state open\"*) echo '[{\"number\":9}]';;\n"
                     "  *\"--state merged --head %s \"*) echo '[{\"number\":205}]';;\n"
                     "  \"pr view 205 \"*) echo '{\"headRefOid\":\"%s\"}';;\n"
                     "  *) echo '[]';;\nesac\n" % (branch, branch, tip))
        out = self.ok("--apply")
        self.assertTrue(self.has_origin(branch), out)

    def test_without_gh_the_squash_merged_branch_stays(self):
        branch, tip = self.squashed()
        os.environ["AGENT_CLEANUP_GH"] = os.path.join(self.repo.base, "no-such-gh")
        out = self.ok("--apply")
        self.assertTrue(self.has_origin(branch), out)

    def test_a_failing_gh_keeps_it(self):
        branch, tip = self.squashed()
        with open(self.gh, "w") as fh:
            fh.write("#!/bin/sh\nexit 1\n")
        out = self.ok("--apply")
        self.assertTrue(self.has_origin(branch), out)

    def test_a_tree_equal_to_a_main_commit_is_removed_without_a_pr(self):
        # the squash commit is main~1: its tree is the branch tree, with main moved on after it
        branch, tip = self.squashed()    # gh answers: no PR at all
        out = self.ok("--apply")
        self.assertFalse(self.has_origin(branch), out)
        self.assertIn("tree equals a main commit", out)

    def test_a_different_tree_and_no_pr_stays(self):
        branch, tip = self.squashed()
        d = self.repo.dir
        git(d, "checkout", "-q", branch)
        self.commit_in(d, "extra.txt")
        git(d, "push", "-q", "origin", branch)
        git(d, "checkout", "-q", "main")
        out = self.ok("--apply")
        self.assertTrue(self.has_origin(branch), out)


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------- the rules


# ---------------------------------------------------------------- the quiz


class TestP7MergedIntoTheWorkingBranch(CleanupCase):
    def test_a_branch_merged_into_the_working_branch_is_swept(self):
        d = self.repo.dir
        git(d, "switch", "-q", "-c", "ap-main-t", "main")
        git(d, "push", "-q", "origin", "ap-main-t")
        git(d, "config", "--local", "auto-pipeline.workingbranch", "ap-main-t")
        git(d, "switch", "-q", "-c", "feat/x")
        self.commit_in(d, "x.txt")
        git(d, "push", "-q", "origin", "feat/x")
        git(d, "switch", "-q", "ap-main-t")
        git(d, "merge", "-q", "--no-ff", "-m", "Merge feat/x (W8)", "feat/x")
        git(d, "push", "-q", "origin", "ap-main-t")
        out = self.ok("--apply")
        self.assertIn("removed: branch feat/x (local, origin)", self.lines(out), out)
        self.assertNotIn("merge it into main", out)


class TestG1TheSweepKeepsProduction(CleanupCase):
    """Section 41 G1: a production branch named otherwise is merged back into the working branch: never swept."""

    def test_production_named_production_stays(self):
        d = self.repo.dir
        git(d, "switch", "-q", "-c", "production", "main")
        git(d, "push", "-q", "origin", "production")
        with open(os.path.join(d, "agent_repo.conf"), "a") as fh:
            fh.write("production_branch=production\n")
        git(d, "switch", "-q", "-c", "ap-main-t", "main")
        git(d, "push", "-q", "origin", "ap-main-t")
        git(d, "config", "--local", "auto-pipeline.workingbranch", "ap-main-t")
        out = self.ok("--apply")
        self.assertFalse([row for row in self.rows(out) if row[0].endswith(" production")], out)
        self.assertTrue(self.has_local("production"))
        self.assertTrue(self.has_origin("production"))


class TestProtectedBranches(CleanupCase):
    """A branch that looks merged is never deleted when it is a deploy branch, a task base, in a worktree, in a PR."""

    def same_as_main(self, name):
        d = self.repo.dir
        git(d, "branch", name, "main")
        git(d, "push", "-q", "origin", name)

    def conf(self, line):
        with open(os.path.join(self.repo.dir, "agent_repo.conf"), "a") as fh:
            fh.write(line + "\n")

    def check_stays(self, name, why=None):
        out = self.ok("--apply")
        self.assertTrue(self.has_local(name), out)
        self.assertTrue(self.has_origin(name), out)
        self.assertNotIn("removed: branch %s" % name, out)
        if why:
            self.assertIn("kept: %s (%s)" % (name, why), out)
        return out

    def test_production_at_main_commit_stays_when_production_is_main(self):
        self.same_as_main("production")
        self.check_stays("production", "deploy branch")

    def test_the_short_hook_form_stays_too(self):
        self.same_as_main("production")
        self.ok("--apply", "--short")
        self.assertTrue(self.has_origin("production"))

    def test_staging_stays(self):
        self.same_as_main("staging")
        self.check_stays("staging")

    def test_release_dash_and_slash_names_stay(self):
        self.same_as_main("release-1.2")
        self.same_as_main("deploy/eu")
        self.check_stays("release-1.2")
        self.check_stays("deploy/eu")

    def test_a_protect_branches_glob_stays(self):
        self.conf("protect_branches=live-*,hotfix/*")
        self.same_as_main("live-eu")
        self.same_as_main("hotfix/a")
        gone = self.branch_only("old")
        self.check_stays("live-eu", "protect_branches")
        self.check_stays("hotfix/a")
        self.assertFalse(self.has_origin(gone))

    def test_deploy_branch_fact_stays_even_when_equal_to_main(self):
        self.conf("deploy_branch=shipit")
        self.same_as_main("shipit")
        self.check_stays("shipit", "deploy branch")

    def test_deploy_branch_production_stays(self):
        self.conf("deploy_branch=production")
        self.same_as_main("production")
        self.check_stays("production")

    def test_a_branch_a_todo_line_names_as_base_stays(self):
        self.same_as_main("journal-base")
        with open(os.path.join(self.repo.dir, "agent_todo.txt"), "w") as fh:
            fh.write("stacked | small | x | base journal-base | est 5m\n")
        self.check_stays("journal-base", "base of an open task")

    def test_a_branch_an_open_task_is_stacked_on_stays(self):
        d = self.repo.dir
        base = self.branch_only("journal-unbalanced-flag")
        git(d, "switch", "-q", "-c", "stacked", base)
        self.commit_in(d, "s.txt")
        git(d, "push", "-q", "origin", "stacked")
        git(d, "switch", "-q", "main")
        with open(os.path.join(d, "agent_todo.txt"), "w") as fh:
            fh.write("stacked | small | x | est 5m\n")
        out = self.check_stays(base)
        self.assertIn("kept: %s (base of open task stacked)" % base, out)

    def test_a_branch_with_a_worktree_stays(self):
        d = self.repo.dir
        branch = self.branch_only("wt")
        wt = os.path.join(self.wts, "wt")
        git(d, "worktree", "add", "-q", wt, branch)
        with open(os.path.join(wt, "dirty.txt"), "w") as fh:
            fh.write("x")
        self.list_rows.append(self.list_row(wt, branch))
        self.save_orca()
        self.check_stays(branch)

    def test_a_branch_with_an_open_pr_stays(self):
        branch = self.branch_only("pr")
        os.environ["GH_PRS"] = branch
        self.addCleanup(os.environ.pop, "GH_PRS", None)
        self.check_stays(branch, "open PR")

    def test_without_gh_a_recent_branch_stays_and_it_is_said(self):
        branch = self.branch_only("fresh")
        os.environ["AGENT_CLEANUP_GH"] = os.path.join(self.repo.base, "no-such-gh")
        out = self.check_stays(branch)
        self.assertIn("gh unavailable", out)

    def test_production_eu_staging_2_and_capital_production_stay(self):
        for name in ("production-eu", "staging-2", "Production"):
            self.same_as_main(name)
        out = self.ok("--apply")
        for name in ("production-eu", "staging-2", "Production"):
            self.assertTrue(self.has_origin(name), (name, out))

    def test_an_origin_branch_on_the_main_line_stays_whatever_its_name(self):
        self.same_as_main("mirror-of-main")
        self.check_stays("mirror-of-main", "tip on main line")

    def test_a_no_ff_merged_feature_branch_is_deleted_a_fast_forward_one_stays(self):
        d = self.repo.dir
        gone = self.branch_only("noff")
        git(d, "switch", "-q", "-c", "feat/ff", "main")
        self.commit_in(d, "ff.txt")
        git(d, "push", "-q", "origin", "feat/ff")
        git(d, "switch", "-q", "main")
        git(d, "merge", "-q", "--ff-only", "feat/ff")
        git(d, "push", "-q", "origin", "main")
        self.ok("--apply")
        self.assertFalse(self.has_origin(gone))
        self.assertTrue(self.has_origin("feat/ff"))

    def dir_for(self, name):
        def make():
            path = os.path.join(self.repo.dir, name)
            if os.path.exists(path):
                os.remove(path)
            os.mkdir(path)
        return make

    def unreadable_case(self, what):
        branch = self.branch_only("merged-feat")
        what()
        out = self.ok("--apply")
        self.assertTrue(self.has_origin(branch), out)
        self.assertIn("unreadable: kept every origin branch", out)

    def test_an_unreadable_todo_file_keeps_every_origin_branch(self):
        self.unreadable_case(self.dir_for("agent_todo.txt"))

    def test_an_unreadable_repo_conf_keeps_every_origin_branch(self):
        self.unreadable_case(self.dir_for("agent_repo.conf"))

    def test_an_unreadable_origin_head_keeps_every_origin_branch(self):
        def spoil():
            path = os.path.join(self.repo.dir, ".git", "refs", "remotes", "origin")
            os.makedirs(path, exist_ok=True)
            with open(os.path.join(path, "HEAD"), "w") as fh:
                fh.write("garbage\n")
        self.unreadable_case(spoil)

    def test_a_branch_an_open_pr_targets_stays(self):
        branch = self.branch_only("stack-base")
        with open(self.gh, "w") as fh:
            fh.write("#!/bin/sh\nif echo \"$@\" | grep -q -- \"--base %s \"; then echo '[{\"number\":2}]'; else echo '[]'; fi\n" % branch)
        self.check_stays(branch, "base of an open PR")

    def test_a_merged_feature_branch_is_still_deleted(self):
        self.same_as_main("production")
        branch = self.branch_only("done")
        self.ok("--apply")
        self.assertFalse(self.has_origin(branch))
        self.assertTrue(self.has_origin("production"))


class TestG7AFreshWorktreeIsNotSwept(CleanupCase):
    def test_a_worktree_just_branched_from_the_working_branch_stays(self):
        d = self.repo.dir
        git(d, "switch", "-q", "-c", "ap-main-t", "main")
        self.commit_in(d, "wb.txt")
        git(d, "push", "-q", "origin", "ap-main-t")
        git(d, "config", "--local", "auto-pipeline.workingbranch", "ap-main-t")
        fresh = os.path.join(self.repo.base, "fresh")
        git(d, "worktree", "add", "-q", "-b", "feat/fresh", fresh, "ap-main-t")
        self.ok("--apply")
        self.assertTrue(os.path.isdir(fresh), "a worktree with no own commits is not a merged one")


class TestG11TheDefaultPrefixIsAlwaysKept(CleanupCase):
    def test_a_fixed_team_name_still_keeps_ap_main_branches(self):
        d = self.repo.dir
        self.repo.set_conf("working_branch", "team-main")
        git(d, "config", "--local", "auto-pipeline.workingbranch", "team-main")
        git(d, "branch", "ap-main-bob")                    # merged: its tip is in main
        git(d, "push", "-q", "origin", "ap-main-bob")
        out = self.ok("--apply")
        self.assertTrue(self.has_local("ap-main-bob"), out)
        self.assertTrue(self.has_origin("ap-main-bob"), out)


LIVE = os.getpid()


def dead_pid():
    p = subprocess.Popen(["true"])
    p.wait()
    return p.pid


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def ago_ms(minutes):
    return int(time.time() * 1000) - minutes * 60000


class SweepCase(CleanupCase):

    def state(self, folder, *lines):
        with open(os.path.join(folder, "agent_state.txt"), "a") as fh:
            fh.write("".join(l + "\n" for l in lines))

    def state_lines(self, folder):
        path = os.path.join(folder, "agent_state.txt")
        if not os.path.exists(path):
            return []
        with open(path) as fh:
            return fh.read().splitlines()

    def write_file(self, name, text):
        with open(self.repo.path(name), "w") as fh:
            fh.write(text)

    def launch(self, key, kind="tm-pane", task="t", pid=LIVE, pane=None, agent=None, worktree=None):
        line = "LAUNCH %s: %s | task %s | %s | since 2026-11-25 10:00 | pid %d | by main" % (
            key, kind, task, "%s Task Manager" % task if kind == "tm-pane" else "%s Worker 1: x" % task, pid)
        if agent:
            line += " | agent " + agent
        if pane:
            line += " | pane " + pane
        if worktree:
            line += " | worktree " + worktree
        return line


class TestLaunchPrune(SweepCase):

    def setUp(self):
        super().setUp()
        self.dead = dead_pid()
        self.state(self.repo.dir, "NOTE keep me",
                   self.launch("k_dead", kind="worker 1", pid=self.dead, agent="a1"),
                   self.launch("k_gone", pane="term_gone"),
                   self.launch("k_live", task="u", pane="term_live"),
                   self.launch("k_paneold", task="v", pid=self.dead, pane="term_v"))
        self.terminals = [self.term("term_live", self.repo.dir), self.term("term_v", self.repo.dir)]
        self.save_orca()

    def keys(self):
        return [l.split(":")[0][len("LAUNCH "):] for l in self.state_lines(self.repo.dir) if l.startswith("LAUNCH ")]

    def test_the_list_says_what_would_go_and_changes_nothing(self):
        before = self.state_lines(self.repo.dir)
        out = self.ok()
        lines = self.lines(out)
        self.assertIn("would prune LAUNCH k_dead (pid dead)", lines)
        self.assertIn("would prune LAUNCH k_gone (pane gone)", lines)
        self.assertFalse([l for l in lines if "k_live" in l or "k_paneold" in l], out)
        self.assertEqual(self.state_lines(self.repo.dir), before)

    def test_apply_prunes(self):
        out = self.ok("--apply")
        lines = self.lines(out)
        self.assertIn("pruned LAUNCH k_dead (pid dead)", lines)
        self.assertIn("pruned LAUNCH k_gone (pane gone)", lines)
        self.assertEqual(self.keys(), ["k_live", "k_paneold"])
        self.assertIn("NOTE keep me", self.state_lines(self.repo.dir))

    def test_launch_line_prune_a_record_of_an_open_task_stays_until_done(self):
        self.write_file("agent_todo.txt", "t | big | the t task | est 60m | level 4 | opened 2026-11-25 10:00 | by main\n")
        out = self.ok("--apply")
        self.assertNotIn("k_dead", out)
        self.assertEqual(self.keys(), ["k_dead", "k_gone", "k_live", "k_paneold"])
        self.write_file("agent_todo.txt", "")            # todo done: the line may go
        self.ok("--apply")
        self.assertEqual(self.keys(), ["k_live", "k_paneold"])

    def test_a_worktrees_own_records_too(self):
        path, _ = self.worktree("wip")
        self.state(path, self.launch("k_wdead", kind="worker 1", pid=dead_pid(), agent="a2"))
        self.ok("--apply")
        self.assertEqual([l for l in self.state_lines(path) if l.startswith("LAUNCH ")], [])

    def test_plain_mode_never_says_pane_gone(self):
        self.repo.set_conf("runtime", "plain")
        out = self.ok("--apply")
        self.assertIn("pruned LAUNCH k_dead (pid dead)", self.lines(out))
        self.assertNotIn("k_gone", out)


class TestNeverMainOrRelease(SweepCase):

    def test_release_and_main_are_never_rows(self):
        r = self.repo.dir
        git(r, "checkout", "-q", "--orphan", "release")
        git(r, "rm", "-rq", "--cached", ".")
        with open(os.path.join(r, "ship.txt"), "w") as fh:
            fh.write("ship\n")
        git(r, "add", "ship.txt")
        git(r, "commit", "-q", "-m", "release 0.1.0")
        git(r, "push", "-q", "origin", "release")
        git(r, "checkout", "-q", "-f", "main")
        out = self.ok("--apply")
        for row in self.rows(out):
            self.assertNotIn("release", row[0], row)
            self.assertNotIn("branch main", row[0], row)
        self.assertTrue(self.has_local("release"))
        self.assertTrue(self.has_origin("release"))


class TestLiveLaunchIsLiveAgent(KeptCase, SweepCase):

    def test_a_live_record_in_the_worktree(self):
        path, branch = self.merged_worktree(dirty=True)
        self.state(path, self.launch("k_w", kind="worker 1", task="done", agent="a1"))
        out = self.assertKept(path, branch, "live agent")
        row = self.row_for(out, "worktree " + path)
        self.assertTrue(row[2].startswith("live agent"), row)
        self.assertEqual(row[3], "wait for the agent to stop, then run the sweep again")

    def test_a_live_record_in_the_main_state_naming_the_worktree(self):
        path, branch = self.merged_worktree(dirty=True)
        self.state(self.repo.dir, self.launch("k_m", task="done", pane="term_x", worktree=path))
        self.terminals = [self.term("term_x", path)]
        self.save_orca()
        row = self.row_for(self.assertKept(path, branch, "live agent"), "worktree " + path)
        self.assertTrue(row[2].startswith("live agent"), row)

    def test_a_dead_record_is_no_live_agent(self):
        path, branch = self.merged_worktree(dirty=True)
        self.state(path, self.launch("k_w", kind="worker 1", task="done", pid=dead_pid(), agent="a1"))
        row = self.row_for(self.assertKept(path, branch, "uncommitted changes"), "worktree " + path)
        self.assertNotIn("live agent", row[2])


class TestUnusedPanes(SweepCase):

    def setUp(self):
        super().setUp()
        self.wip, _ = self.worktree("wip")          # unmerged: the folder stays, its panes are judged

    def pane(self, handle, path, minutes, preview="dana@host wip %", agent=None, title=None):
        row = self.term(handle, path, agent=agent)
        row.update({"title": title or ("Terminal 1" if not agent else "✳ wip Task Manager"),
                    "lastOutputAt": ago_ms(minutes), "preview": preview})
        return row

    def run_with(self, terminals, *args, env=None):
        self.terminals = terminals
        self.save_orca()
        self.repo.clear_calls()
        return self.ok(*args, env=env)

    def closed(self):
        return [c[c.index("--terminal") + 1] for c in self.orca_calls(["terminal", "close"]) if "--terminal" in c]

    def test_an_unused_shell_idle_40m_is_closed_and_named(self):
        out = self.run_with([self.pane("t_sh", self.wip, 40)], "--apply")
        self.assertEqual(self.closed(), ["t_sh"])
        self.assertIn("closed pane t_sh (Terminal 1) in %s: never got a prompt, idle 40m" % self.wip,
                      self.lines(out))

    def test_the_list_only_says_it(self):
        out = self.run_with([self.pane("t_sh", self.wip, 40)])
        self.assertEqual(self.closed(), [])
        self.assertIn("would close pane t_sh (Terminal 1) in %s: never got a prompt, idle 40m" % self.wip,
                      self.lines(out))

    def test_an_idle_claude_pane_with_no_record_is_listed_not_closed(self):
        # core review defect 12: no record is no proof it never got a prompt (a default task manager pane,
        # a human's own session): the sweep never closes a Claude pane, it lists it
        out = self.run_with([self.pane("t_c", self.wip, 45, preview="", agent="claude")], "--apply")
        self.assertEqual(self.closed(), [])
        row = self.row_for(out, "pane t_c")
        self.assertEqual(row[1], self.wip)
        self.assertEqual(row[2], "idle agent pane, no task record, idle 45m")
        self.assertEqual(row[3], "close it by hand if nobody uses it")

    def test_a_truncated_terminal_list_closes_and_prunes_nothing(self):
        # core review defect 13: a truncated list is no proof a pane is gone or unused
        self.state(self.repo.dir, self.launch("k_gone", pane="term_gone"))
        self.terminals = [self.pane("t_sh", self.wip, 40)]
        self.repo.set_orca_answer("terminals.json", {"ok": True, "result": {
            "terminals": self.terminals, "truncated": True, "totalCount": 9}})
        self.repo.clear_calls()
        out = self.ok("--apply")
        self.assertEqual(self.closed(), [])
        self.assertNotIn("k_gone", out)
        self.assertIn("k_gone", "\n".join(self.state_lines(self.repo.dir)))

    def test_panes_that_stay(self):
        self.state(self.repo.dir, self.launch("k_l", task="wip", pane="t_launched"))
        with open(self.repo.path(".git", "agent_main.lock"), "w") as fh:
            fh.write("%d 2026-11-25 10:00 s-main t_main\n" % LIVE)
        terms = [self.pane("t_used", self.wip, 40, preview="$ ls\nfile.txt\ndana@host wip %"),
                 self.pane("t_launched", self.wip, 40, preview="", agent="claude"),
                 self.pane("t_helper", self.wip, 40, preview="", agent="claude",
                           title="◑ project Helper - Wip"),
                 self.pane("t_recent", self.wip, 10),
                 self.pane("t_mainfolder", self.repo.dir, 90),
                 self.pane("t_main", self.wip, 90, preview="", agent="claude")]
        self.run_with(terms, "--apply", env={"CLAUDE_PID": str(LIVE)})     # this session holds the lock
        self.assertEqual(self.closed(), [])

    def test_the_constant(self):
        sys.path.insert(0, BIN)
        import agent_conf
        self.assertEqual(agent_conf.CONSTANTS["unused_pane_min"], 30)


class TestWorkingBranchStays(SweepCase):
    """Section 28 (2): the sweep never removes, and never lists, the working branch (setting Flow: Working
    branch), local or on origin, even when it holds no commit of its own."""

    def test_the_working_branch_is_never_a_row_and_never_removed(self):
        sys.path.insert(0, BIN)
        import agent_conf
        wb = "ap-main-t"   # section 34: per person; the fixture's git user.name is t
        git(self.repo.dir, "branch", wb)
        git(self.repo.dir, "push", "-q", "origin", wb)
        out = self.ok("--apply")
        self.assertFalse([row for row in self.rows(out) if wb in row[0]], out)
        self.assertTrue(self.has_local(wb))
        self.assertTrue(self.has_origin(wb))

    def test_another_persons_working_branch_is_never_touched(self):
        # section 34: it belongs to that person; merged and stale or not, the sweep leaves it and never lists it
        git(self.repo.dir, "branch", "ap-main-bob")
        git(self.repo.dir, "push", "-q", "origin", "ap-main-bob")
        out = self.ok("--apply")
        self.assertFalse([row for row in self.rows(out) if "ap-main-bob" in row[0]], out)
        self.assertTrue(self.has_local("ap-main-bob"))
        self.assertTrue(self.has_origin("ap-main-bob"))


class TestDataBranchStays(SweepCase):
    """checks-cleanup B8: the configured data branch has its own history; the sweep never lists nor removes it."""

    def push_data(self, name):
        git(self.repo.dir, "checkout", "-q", "--orphan", name)
        git(self.repo.dir, "rm", "-rfq", ".")
        with open(os.path.join(self.repo.dir, "agent_todo.txt"), "w") as fh:
            fh.write("x\n")
        git(self.repo.dir, "add", "agent_todo.txt")
        git(self.repo.dir, "commit", "-qm", "data")
        git(self.repo.dir, "push", "-q", "origin", name)
        git(self.repo.dir, "checkout", "-q", "-f", "main")

    def test_the_default_data_branch_is_never_a_row_and_never_removed(self):
        self.push_data("ap-data")
        out = self.ok("--apply")
        self.assertFalse([row for row in self.rows(out) if "ap-data" in row[0]], out)
        self.assertNotIn("ap-data", out)
        self.assertTrue(self.has_local("ap-data"))
        self.assertTrue(self.has_origin("ap-data"))

    def test_a_configured_data_branch_is_skipped_too(self):
        self.push_data("my-data")
        with open(os.path.join(self.repo.dir, "agent_repo.conf"), "a") as fh:
            fh.write("data_branch=my-data\n")
        out = self.ok("--apply")
        self.assertNotIn("my-data", out)
        self.assertTrue(self.has_origin("my-data"))

    def test_another_unmerged_branch_is_still_listed(self):
        self.push_data("ap-data")
        git(self.repo.dir, "checkout", "-q", "-b", "other")
        self.commit_in(self.repo.dir, "o.txt")    # a real change: an empty branch has main's tree
        git(self.repo.dir, "push", "-q", "origin", "other")
        git(self.repo.dir, "checkout", "-q", "-f", "main")
        out = self.ok()
        self.assertTrue([row for row in self.rows(out) if "other" in row[0]], out)
        self.assertNotIn("ap-data", out)


class TestRemoteListsToo(unittest.TestCase):
    """Re-check defect I: a paired machine's terminal list is checked for truncation like the local one."""

    def test_gather_machine_checks_the_list(self):
        src = read("bin", "agent_cleanup.py")
        body = src[src.index("    def gather_machine("):]
        body = body[:body.index("\n    def ", 10)]
        self.assertIn("list_complete(", body)


class TestLockedSubagentWorktree(CleanupCase):
    """promote-merge-cleanup: a fast-lane subagent's worktree is locked by git; --apply unlocks a clean, merged one
    before removing it, and never touches a dirty or unmerged one."""

    def lock(self, path):
        git(self.repo.dir, "worktree", "lock", path)

    def is_locked(self, path):
        return os.path.exists(os.path.join(
            git(path, "rev-parse", "--absolute-git-dir").strip(), "locked"))

    def test_a_locked_clean_merged_worktree_is_removed(self):
        path, branch = self.merged_worktree(orca=False)
        self.lock(path)
        self.ok("--apply")
        self.assertFalse(os.path.exists(path))
        self.assertFalse(self.has_local(branch))
        self.assertNotIn(path, git(self.repo.dir, "worktree", "list"))

    def test_a_locked_dirty_worktree_is_kept_and_stays_locked(self):
        path, branch = self.merged_worktree(orca=False, dirty=True)
        self.lock(path)
        self.ok("--apply")
        self.assertTrue(os.path.isdir(path))
        self.assertTrue(os.path.exists(os.path.join(path, "notes.txt")))
        self.assertTrue(self.is_locked(path))
        self.assertTrue(self.has_local(branch))

    def test_a_locked_unmerged_worktree_is_kept_and_stays_locked(self):
        path, branch = self.worktree("wip", orca=False)
        self.lock(path)
        self.ok("--apply")
        self.assertTrue(os.path.isdir(path))
        self.assertTrue(self.is_locked(path))
        self.assertTrue(self.has_local(branch))


class TestMergeAfterPromoteIsAScript(unittest.TestCase):
    """promote-merge-cleanup: after a production promote the todo line may be closed, so the board guard refuses a
    launched merge deputy (it names no open task). skills/merge step 4 ends a production task with scripts only."""

    def prod_part(self):
        text = read("skills", "merge", "SKILL.md")
        line = [l for l in text.splitlines() if l.startswith("4. ")][0]
        part = line[line.index("Target production:"):]
        return part[:part.index("Brief of the merge deputy")]

    def test_no_merge_deputy_is_launched_after_promote(self):
        prod = self.prod_part()
        self.assertNotIn("merge-deputy", prod)
        self.assertNotIn("a merge deputy does the rest", prod)

    def test_the_main_manager_closes_and_cleans_with_scripts(self):
        prod = self.prod_part()
        self.assertIn("todo done", prod)
        self.assertIn("--merge <merge hash>", prod)
        self.assertIn("agent-cleanup.sh --apply", prod)
