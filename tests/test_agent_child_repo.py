"""Tests of child-repo (requirements/child-repo.md): a parent repo's manager runs a child repo directly.

The examples of the requirement doc, one class per behaviour:
  facts      both sides name each other (child_repos= in the parent, parent_repo= in the child), else a refusal names the
             missing side; agent_conf reads the two keys
  seat       the child's own live lock wins; with none, the parent's live lock pid is the child's main manager
             (agent_guard.find_role, agent-roots.sh role_read)
  guard      a launch from the parent session whose task is only on a child board is allowed and checked there;
             refused while the child has its own live seat
  board      the parent's board and watch list the child's open lines and worktrees, marked [<child>]
  promote    a parent promote is refused while a child exists, unless --paired "<child>: <plan>" (or "none (<why>)");
             after the publish one CHILD TASK line per child
  assign     bin/agent-child-repo.sh <name> / --remove <name> and its refusals
  rules      the cross-repo rule and the skill
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import importlib.util  # noqa: E402
import json  # noqa: E402
import subprocess  # noqa: E402
from unittest import mock  # noqa: E402

from scripthelp import ScriptCase  # noqa: E402
import test_agent_board as tb  # noqa: E402
import test_agent_guard as tg  # noqa: E402
import test_agent_promote as tp  # noqa: E402

ROOT = os.path.dirname(HERE)
LIVE = os.getpid()
CHILD = "kid"


def git(path, *args):
    return subprocess.run(["git", "-C", path] + list(args), check=True, capture_output=True, text=True).stdout.strip()


def put_conf(root, *lines, mode="a"):
    with open(os.path.join(root, "agent_repo.conf"), mode) as fh:
        fh.write("".join(l + "\n" for l in lines))


def read_conf(root):
    try:
        with open(os.path.join(root, "agent_repo.conf")) as fh:
            return fh.read()
    except OSError:
        return ""


def gitdir(root):
    return git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")


def put_lock(root, pid):
    with open(os.path.join(gitdir(root), "agent_main.lock"), "w") as fh:
        fh.write("%d 2026-12-21 10:00 s-%d term_%d\n" % (pid, pid, pid))


def other_live_pid():
    """A live pid that is not this test's: the parent of this process."""
    return os.getppid()


def load(plugin_bin, name):
    """bin/<name>.py of the test's plugin copy, loaded fresh."""
    if plugin_bin not in sys.path:
        sys.path.insert(0, plugin_bin)
    spec = importlib.util.spec_from_file_location("%s__child_%x" % (name, id(plugin_bin)),
                                                  os.path.join(plugin_bin, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def todo_line(name):
    return ("%s | big | the %s task | est 60m | level 4 | opened 2026-11-20 16:00 | by main"
            " | started 2026-11-20 16:00 | stage workers since 2026-11-20 16:30" % (name, name))


class Pair:
    """A parent (the ScriptRepo project) and a child git repo beside it, <base>/kid."""

    def __init__(self, repo, name=CHILD, both=True, parent_side=True, child_side=True):
        self.repo = repo
        self.parent = repo.dir
        self.child = os.path.join(repo.base, name)
        self.name = name
        if not os.path.isdir(self.child):
            os.mkdir(self.child)
            for f in ("agent_todo.txt", "agent_completed.txt", "agent_ideas.txt", "agent_worktree.txt"):
                open(os.path.join(self.child, f), "w").close()
            repo.git_init(self.child)
        if both or parent_side:
            put_conf(self.parent, "child_repos=%s:%s" % (name, self.child))
        if both or child_side:
            put_conf(self.child, "parent_repo=%s" % self.parent)

    def child_todo(self, *names):
        with open(os.path.join(self.child, "agent_todo.txt"), "w") as fh:
            fh.write("".join(todo_line(n) + "\n" for n in names))


# ------------------------------------------------------------------ facts

class TestFacts(ScriptCase):
    """Facts: Parent child_repos=<name>:<abs path>[,...]; Child parent_repo=<abs path>; both sides must name each other."""

    def mod(self):
        return load(self.repo.plugin_bin, "agent_child")

    def test_both_sides_make_a_pair(self):
        p = Pair(self.repo)
        m = self.mod()
        self.assertEqual(m.children(p.parent), [(CHILD, p.child)])
        self.assertEqual(m.parent_of(p.child), p.parent)
        self.assertEqual(m.problems(p.parent), [])
        self.assertEqual(m.problems(p.child), [])

    def test_two_children_in_file_order(self):
        Pair(self.repo)
        p2 = Pair(self.repo, name="kid2", both=False, parent_side=False, child_side=True)
        with open(os.path.join(self.repo.dir, "agent_repo.conf"), "w") as fh:
            fh.write("child_repos=%s:%s,kid2:%s\n" % (CHILD, os.path.join(self.repo.base, CHILD), p2.child))
        self.assertEqual([n for n, _ in self.mod().children(self.repo.dir)], [CHILD, "kid2"])

    def test_parent_only_claim_is_no_pair_and_names_the_child_side(self):
        p = Pair(self.repo, both=False, parent_side=True, child_side=False)
        m = self.mod()
        self.assertEqual(m.children(p.parent), [])
        self.assertEqual(m.parent_of(p.child), "")
        probs = m.problems(p.parent)
        self.assertEqual(len(probs), 1, probs)
        self.assertIn(os.path.join(p.child, "agent_repo.conf"), probs[0])
        self.assertIn("parent_repo", probs[0])

    def test_child_only_claim_is_no_pair_and_names_the_parent_side(self):
        p = Pair(self.repo, both=False, parent_side=False, child_side=True)
        m = self.mod()
        self.assertEqual(m.parent_of(p.child), "")
        self.assertEqual(m.children(p.parent), [])
        probs = m.problems(p.child)
        self.assertEqual(len(probs), 1, probs)
        self.assertIn(os.path.join(p.parent, "agent_repo.conf"), probs[0])
        self.assertIn("child_repos", probs[0])

    def test_no_facts_no_pair_no_problem(self):
        m = self.mod()
        self.assertEqual(m.children(self.repo.dir), [])
        self.assertEqual(m.parent_of(self.repo.dir), "")
        self.assertEqual(m.problems(self.repo.dir), [])

    def test_agent_conf_reads_both_keys(self):
        p = Pair(self.repo)
        conf = load(self.repo.plugin_bin, "agent_conf")
        found, notes = conf.repo_conf(p.parent)
        self.assertEqual(found.get("child_repos"), "%s:%s" % (CHILD, p.child), notes)
        found, notes = conf.repo_conf(p.child)
        self.assertEqual(found.get("parent_repo"), p.parent, notes)


# ------------------------------------------------------------------ seat

class TestSeat(tg.GuardCase):
    """Behaviour 1: the child's own live lock wins; with none, the parent's live lock pid is the child's main manager.
    Seen through the guard (find_role): a main manager's launch of a writing agent that names no open task is
    refused; any other role's is allowed."""

    def setUp(self):
        super().setUp()
        self.pair = Pair(self.repo)
        put_lock(self.pair.parent, LIVE)                    # the parent manager is this session

    def launch_in_child(self, pid=LIVE):
        return self.pre_agent("look around and fix things", stype="general-purpose", pid=pid, cwd=self.pair.child)

    def test_no_child_lock_parent_pid_is_main_in_the_child(self):
        self.assertBlocked(self.launch_in_child(), "names no open todo task")

    def test_dead_child_lock_parent_pid_is_main_in_the_child(self):
        put_lock(self.pair.child, tg.dead_pid())
        self.assertBlocked(self.launch_in_child(), "names no open todo task")

    def test_live_child_seat_wins(self):
        put_lock(self.pair.child, other_live_pid())
        self.assertAllowed(self.launch_in_child())

    def test_the_child_seat_holder_is_main_in_the_child(self):
        put_lock(self.pair.child, other_live_pid())
        self.assertBlocked(self.launch_in_child(pid=other_live_pid()), "names no open todo task")

    def test_one_sided_claim_gives_no_seat(self):
        put_conf(self.pair.child, "", mode="w")             # the child no longer names its parent
        self.assertAllowed(self.launch_in_child())

    def test_dead_parent_lock_gives_no_seat(self):
        put_lock(self.pair.parent, tg.dead_pid())
        self.assertAllowed(self.launch_in_child())

    def role_in(self, folder, pid):
        cmd = '. "%s/agent-roots.sh"; roots_read "$1"; role_read; echo "ROLE=$role"' % self.repo.plugin_bin
        env = dict(os.environ, CLAUDE_PID=str(pid))
        env.pop("AGENT_ROLE", None)
        env.pop("CLAUDE_PROJECT_DIR", None)
        r = subprocess.run(["bash", "-c", cmd, "_", folder], cwd=folder, env=env, capture_output=True, text=True,
                           timeout=30)
        return [l for l in r.stdout.splitlines() if l.startswith("ROLE=")][-1:]

    def test_role_read_dead_child_lock_parent_pid_is_main(self):
        put_lock(self.pair.child, tg.dead_pid())
        self.assertEqual(self.role_in(self.pair.child, LIVE), ["ROLE=main"])

    def test_role_read_dead_child_lock_other_pid_is_still_takeover(self):
        put_lock(self.pair.child, tg.dead_pid())
        self.assertEqual(self.role_in(self.pair.child, other_live_pid()), ["ROLE=takeover"])

    def test_role_read_live_child_seat_wins_over_the_parent(self):
        put_lock(self.pair.child, other_live_pid())
        self.assertEqual(self.role_in(self.pair.child, LIVE), ["ROLE=second"])


# ------------------------------------------------------------------ guard

class TestGuardChildBoard(tg.GuardCase):
    """Behaviour 3: a launch from the parent session whose task is not on the parent board is looked up on each child
    board; found -> allowed and checked against that board."""

    def setUp(self):
        super().setUp()
        self.pair = Pair(self.repo)
        self.put_todo("home-task")
        self.pair.child_todo("kid-task")
        self.make_main()

    def test_deputy_for_a_child_task_is_allowed(self):
        self.assertAllowed(self.pre_agent("kid-task Deputy", stype="auto-pipeline:fast-lane-deputy"))

    def test_worker_for_a_task_on_no_board_is_still_refused(self):
        self.assertBlocked(self.pre_agent("ghost-task Worker 1: x"), "not an open todo task")

    def test_task_manager_pane_for_a_child_task_is_allowed(self):
        cmd = ('orca terminal create --worktree path:%s/wt --title "kid-task Task Manager" '
               '--command "AGENT_ROLE=task-manager claude"' % self.pair.child)
        self.assertAllowed(self.pre_bash(cmd))

    def test_worktree_for_a_child_task_is_allowed(self):
        cmd = ("orca worktree create --name kid-task --branch kid-task --repo path:%s --base-branch main --json"
               % self.pair.child)
        self.assertAllowed(self.pre_bash(cmd))

    def test_one_sided_child_is_not_looked_up(self):
        put_conf(self.pair.child, "", mode="w")
        self.assertBlocked(self.pre_agent("kid-task Deputy", stype="auto-pipeline:fast-lane-deputy"),
                           "not an open todo task")

    def test_live_child_seat_refuses_and_names_it(self):
        pid = other_live_pid()
        put_lock(self.pair.child, pid)
        r = self.pre_agent("kid-task Deputy", stype="auto-pipeline:fast-lane-deputy")
        self.assertBlocked(r, CHILD, str(pid))


# ------------------------------------------------------------------ board and watch

class TestBoardListsChild(tb.BoardCase):
    """Behaviour 4: the parent's board also lists the child's open lines, each row marked [<child>]."""

    def setUp(self):
        super().setUp()
        self.pair = Pair(self.repo)
        self.pair.child_todo("kid-task")

    def test_parent_board_has_the_child_row_marked(self):
        out = self.af("board").stdout
        self.assertIn("[%s] kid-task" % CHILD, out)

    def test_child_board_is_unchanged(self):
        out = self.af("board", cwd=self.pair.child).stdout
        self.assertIn("kid-task", out)
        self.assertNotIn("[%s]" % CHILD, out)

    def test_one_sided_child_is_not_listed(self):
        put_conf(self.pair.child, "", mode="w")
        self.assertNotIn("kid-task", self.af("board").stdout)


class TestWatchTargetsChild(ScriptCase):
    """Behaviour 4: the parent's watch also reads the child's worktrees; each target knows its own repo."""

    def setUp(self):
        super().setUp()
        self.pair = Pair(self.repo)
        self.wt = os.path.join(self.repo.base, "wt_kid_task")
        os.mkdir(self.wt)
        with open(os.path.join(self.pair.child, "agent_worktree.txt"), "w") as fh:
            fh.write("%s | kid-task | working | since 2026-12-21 10:00\n" % self.wt)
        self.pair.child_todo("kid-task")

    def targets(self, cwd):
        w = load(self.repo.plugin_bin, "agent_watch")
        env = {k: v for k, v in os.environ.items() if not k.startswith("AP_ROOTS_") and k != "CLAUDE_PROJECT_DIR"}
        with mock.patch.dict(os.environ, env, clear=True):
            return w.read_targets(w.Ctx(cwd))

    def test_parent_watch_has_the_child_worktree_with_its_repo(self):
        ts = [t for t in self.targets(self.pair.parent) if t.name == "kid-task"]
        self.assertEqual(len(ts), 1)
        self.assertEqual(os.path.realpath(ts[0].path), os.path.realpath(self.wt))
        self.assertEqual(os.path.realpath(ts[0].repo), os.path.realpath(self.pair.child))

    def test_own_targets_carry_the_own_repo(self):
        own = os.path.join(self.repo.base, "wt_home")
        os.mkdir(own)
        self.repo.set_worktree_lines([(own, "home-task", "working")])
        ts = {t.name: t for t in self.targets(self.pair.parent)}
        self.assertEqual(os.path.realpath(ts["home-task"].repo), os.path.realpath(self.pair.parent))

    def test_one_sided_child_is_not_watched(self):
        put_conf(self.pair.child, "", mode="w")
        self.assertEqual([t for t in self.targets(self.pair.parent) if t.name == "kid-task"], [])


class TestWatchRoomChild(ScriptCase):
    """Behaviour 4, the room-wide readers: open-todo wake, queue-slot wake, idle sweep and orphan scan also read
    every child repo's files; a repo without children reads only its own."""

    def setUp(self):
        super().setUp()
        self.w = load(self.repo.plugin_bin, "agent_watch")

    def engine(self, cwd):
        env = {k: v for k, v in os.environ.items() if not k.startswith("AP_ROOTS_") and k != "CLAUDE_PROJECT_DIR"}
        with mock.patch.dict(os.environ, env, clear=True):
            ctx = self.w.Ctx(cwd)
        return self.w.Engine(ctx, 0, 1, 1)

    def put(self, root, text):
        with open(os.path.join(root, "agent_todo.txt"), "w") as fh:
            fh.write(text)

    def test_todo_names_include_the_child_line(self):
        p = Pair(self.repo)
        self.put(p.parent, todo_line("home-task") + "\n")
        p.child_todo("kid-task")
        self.assertEqual(sorted(self.engine(p.parent).todo_names()), ["home-task", "kid-task"])

    def test_queued_child_line_wakes_the_parent_watch(self):
        p = Pair(self.repo)
        self.put(p.child, todo_line("kid-task") + " | waiting queue\n")
        eng = self.engine(p.parent)
        self.assertEqual(eng.queued_names(), ["kid-task"])
        calls = []

        def fake_run(cmd, **kw):
            if cmd[0] == "git":
                return real(cmd, **kw)
            calls.append(kw.get("cwd"))
            return subprocess.CompletedProcess(cmd, 0, "START kid-task | x\n", "")
        events = []
        real = subprocess.run
        with mock.patch.object(self.w.subprocess, "run", fake_run):
            eng.check_slots(events)
        self.assertEqual([e[0] for e in events], ["WATCH ROOM kid-task: can start (run agent-file.sh next)"])
        self.assertEqual([os.path.realpath(c) for c in calls], [os.path.realpath(p.child)])

    def test_idle_sweep_waits_for_a_child_line_without_an_owner_wait(self):
        p = Pair(self.repo)
        self.put(p.parent, todo_line("home-task") + " | waiting review since 2026-12-21 10:00\n")
        eng = self.engine(p.parent)
        self.assertTrue(eng.idle_sweep())
        p.child_todo("kid-task")                      # a child line with no wait: the room is not idle
        self.assertFalse(eng.idle_sweep())

    def test_idle_sweep_counts_a_child_owner_wait(self):
        p = Pair(self.repo)
        self.put(p.child, todo_line("kid-task") + " | waiting review since 2026-12-21 10:00\n")
        self.assertTrue(self.engine(p.parent).idle_sweep())

    def test_child_orphan_is_found_and_a_child_task_pane_is_not(self):
        p = Pair(self.repo)
        orph = os.path.join(p.child, "wt_orphan")
        known = os.path.join(p.child, "wt_known")
        os.mkdir(orph)
        os.mkdir(known)
        with open(os.path.join(p.child, "agent_worktree.txt"), "w") as fh:
            fh.write("%s | kid-task | working | since 2026-12-21 10:00\n" % known)
        terms = [{"worktreePath": orph, "title": "o", "handle": "h1", "agentIdentity": "claude", "worktreeId": "z::1"},
                 {"worktreePath": known, "title": "k", "handle": "h2", "agentIdentity": "claude", "worktreeId": "z::2"},
                 {"worktreePath": p.child, "title": "m", "handle": "h3", "agentIdentity": "claude", "worktreeId": "z::3"}]
        eng = self.engine(p.parent)
        eng.repo_id = "none"
        reply = self.w.Reply(True, {"result": {"terminals": terms}})
        with mock.patch.object(self.w, "orca", lambda *a, **k: reply), \
                mock.patch.object(self.w.Ctx, "git_worktrees", lambda s: [s.main, orph, known] if s.main == p.child else [s.main]):
            eng.scan_orphans()
        self.assertEqual([o["path"] for o in eng.orphans], [orph])

    def test_no_children_reads_only_own_files(self):
        self.put(self.repo.dir, todo_line("home-task") + " | waiting queue\n")
        eng = self.engine(self.repo.dir)
        self.assertEqual(list(eng.todo_names()), ["home-task"])
        self.assertEqual(eng.queued_names(), ["home-task"])
        self.assertFalse(eng.idle_sweep())


# ------------------------------------------------------------------ promote

class TestPromotePaired(tp.PromoteCase):
    """Behaviour 5: a parent promote is refused while a child exists, unless --paired names each child's plan."""

    def setUp(self):
        super().setUp()
        self.pair = Pair(self.repo)
        self.commit_wb({}, "child_repos fact")              # the parent conf is committed, the tree is clean

    def test_publish_without_paired_is_refused_and_names_the_child(self):
        self.green()
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("--paired", r.stdout + r.stderr)
        self.assertIn(CHILD, r.stdout + r.stderr)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip, "nothing moved")

    def test_publish_with_a_plan_goes_and_prints_the_child_task(self):
        self.green()
        r = self.promote("--paired", "%s: re-vendor deploy of the new schema" % CHILD)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)
        line = [l for l in r.stdout.splitlines() if l.startswith("CHILD TASK %s:" % CHILD)]
        self.assertEqual(len(line), 1, r.stdout)
        self.assertIn("re-vendor deploy of the new schema", line[0])
        self.assertIn(self.pair.child, line[0])

    def test_publish_with_none_goes_and_says_none(self):
        self.green()
        r = self.promote("--paired", "%s: none (no schema change)" % CHILD)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("CHILD TASK %s: none (no schema change)" % CHILD, r.stdout.splitlines())

    def test_none_without_a_reason_is_refused(self):
        self.green()
        r = self.promote("--paired", "%s: none" % CHILD)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_paired_naming_another_repo_is_refused(self):
        self.green()
        r = self.promote("--paired", "stranger: re-vendor")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(CHILD, r.stdout + r.stderr)

    def test_one_sided_child_refuses_and_names_the_missing_side(self):
        put_conf(self.pair.child, "", mode="w")
        self.green()
        r = self.promote("--paired", "%s: re-vendor" % CHILD)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("parent_repo", r.stdout + r.stderr)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_direct_path_without_paired_is_refused(self):
        self.git("switch", "-q", "-c", "feat-p", "main")
        self.put("src/total.py", "t = 1\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "work on feat-p")
        self.git("push", "-q", "-u", "origin", "feat-p")
        self.git("switch", "-q", self.wb)
        self.ready_direct("feat-p", "feat-p")
        before = self.git("rev-parse", "origin/main")
        r = self.pr("--task", "feat-p", "--branch", "feat-p")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("--paired", r.stdout + r.stderr)
        self.git("fetch", "-q", "origin")
        self.assertEqual(self.git("rev-parse", "origin/main"), before)


class TestPromoteNoChild(tp.PromoteCase):

    def test_a_repo_without_children_needs_no_paired(self):
        self.green()
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse([l for l in r.stdout.splitlines() if l.startswith("CHILD TASK")])


# ------------------------------------------------------------------ assign

class TestAssign(ScriptCase):
    """Behaviour 7: bin/agent-child-repo.sh <name> run in the parent finds the child (sibling folder, then orca repo
    list), writes both facts, commits each agent_repo.conf on its repo's working branch, prints both lines."""

    script = "agent-child-repo.sh"

    def setUp(self):
        super().setUp()
        self.parent = self.repo.dir
        self.ready(self.parent)

    def ready(self, root):
        """A set-up repo: agent_repo.conf committed, the checkout on its stored working branch."""
        if not os.path.isdir(os.path.join(root, ".git")):
            os.makedirs(root, exist_ok=True)
            for f in ("agent_todo.txt", "agent_completed.txt", "agent_ideas.txt", "agent_worktree.txt"):
                open(os.path.join(root, f), "w").close()
            self.repo.git_init(root)
        put_conf(root, "# repo facts", mode="w")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "conf")
        git(root, "switch", "-q", "-c", "ap-main-t")
        git(root, "config", "--local", "auto-pipeline.workingbranch", "ap-main-t")
        return root

    def child(self, where=None, name=CHILD):
        return self.ready(where or os.path.join(self.repo.base, name))

    def run_assign(self, *args):
        return self.repo.run("agent-child-repo.sh", *args, cwd=self.parent)

    def last_commit_files(self, root):
        return git(root, "show", "--name-only", "--format=", "HEAD").split()

    def test_sibling_child_is_assigned_both_sides_committed(self):
        kid = self.child()
        r = self.run_assign(CHILD)
        self.assertOk(r)
        self.assertIn("child_repos=%s:%s" % (CHILD, kid), read_conf(self.parent))
        self.assertIn("parent_repo=%s" % self.parent, read_conf(kid))
        for root in (self.parent, kid):
            self.assertEqual(self.last_commit_files(root), ["agent_repo.conf"])
            self.assertEqual(git(root, "rev-parse", "--abbrev-ref", "HEAD"), "ap-main-t")
            self.assertEqual(git(root, "status", "--short"), "")
        self.assertIn("child_repos=%s:%s" % (CHILD, kid), r.stdout)
        self.assertIn("parent_repo=%s" % self.parent, r.stdout)

    def test_assign_says_which_child_facts_are_empty(self):   # audit-small-gaps (c)
        kid = self.child()
        put_conf(kid, "core_paths=a.py", "build_cmd=make", mode="a")
        git(kid, "commit", "-q", "-am", "some facts")
        r = self.run_assign(CHILD)
        self.assertOk(r)
        line = [l for l in r.stdout.splitlines() if l.startswith("child facts empty")]
        self.assertEqual(len(line), 1, r.stdout)
        for key in ("related_cmd", "api_paths"):
            self.assertIn(key, line[0])
        self.assertNotIn("build_cmd", line[0])
        self.assertIn("main manager", line[0])
        self.assertIn("core_paths", line[0])   # one entry only

    def test_assign_no_empty_line_when_the_child_facts_are_full(self):
        kid = self.child()
        put_conf(kid, "core_paths=a.py,b.py", "build_cmd=make", "related_cmd=t {tests}", "api_paths=api/**")
        git(kid, "commit", "-q", "-am", "facts")
        r = self.run_assign(CHILD)
        self.assertOk(r)
        self.assertNotIn("child facts empty", r.stdout)

    def test_child_found_by_orca_repo_list(self):
        far = self.child(where=os.path.join(self.repo.base, "far", "away", CHILD))
        self.repo.set_orca_answer("repos.json", {"ok": True, "result": {"repos": [{"path": far}]}})
        self.assertOk(self.run_assign(CHILD))
        self.assertIn("child_repos=%s:%s" % (CHILD, far), read_conf(self.parent))

    def test_a_missing_repo_is_refused(self):
        r = self.run_assign("nowhere")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("nowhere", r.stdout + r.stderr)
        self.assertNotIn("child_repos", read_conf(self.parent))

    def test_a_child_of_another_parent_is_refused(self):
        kid = self.child()
        put_conf(kid, "parent_repo=/somewhere/else")
        git(kid, "commit", "-q", "-am", "other parent")
        r = self.run_assign(CHILD)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("/somewhere/else", r.stdout + r.stderr)
        self.assertNotIn("child_repos", read_conf(self.parent))

    def test_a_child_with_children_is_refused(self):
        kid = self.child()
        put_conf(kid, "child_repos=grandkid:/x/grandkid")
        git(kid, "commit", "-q", "-am", "has a child")
        r = self.run_assign(CHILD)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertNotIn("child_repos", read_conf(self.parent))
        self.assertNotIn("parent_repo", read_conf(kid))

    def test_a_parent_that_is_a_child_is_refused(self):
        self.child()
        put_conf(self.parent, "parent_repo=/top/repo")
        git(self.parent, "commit", "-q", "-am", "is a child")
        r = self.run_assign(CHILD)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    def test_a_dirty_conf_is_refused_and_nothing_changes(self):
        kid = self.child()
        put_conf(kid, "build_cmd=make")                     # not committed
        r = self.run_assign(CHILD)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("agent_repo.conf", r.stdout + r.stderr)
        self.assertNotIn("child_repos", read_conf(self.parent))
        self.assertNotIn("parent_repo", read_conf(kid))

    def test_a_repo_off_its_working_branch_is_refused(self):
        kid = self.child()
        git(kid, "switch", "-q", "-c", "elsewhere")
        r = self.run_assign(CHILD)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("ap-main-t", r.stdout + r.stderr)
        self.assertNotIn("child_repos", read_conf(self.parent))

    def test_assign_twice_is_no_second_line(self):
        self.child()
        self.assertOk(self.run_assign(CHILD))
        self.run_assign(CHILD)
        self.assertEqual(read_conf(self.parent).count("%s:" % CHILD), 1)

    def test_remove_undoes_both_sides(self):
        kid = self.child()
        self.assertOk(self.run_assign(CHILD))
        r = self.run_assign("--remove", CHILD)
        self.assertOk(r)
        self.assertNotIn(CHILD + ":", read_conf(self.parent))
        self.assertNotIn("parent_repo", read_conf(kid))
        for root in (self.parent, kid):
            self.assertEqual(self.last_commit_files(root), ["agent_repo.conf"])
            self.assertEqual(git(root, "status", "--short"), "")

    def test_remove_keeps_the_other_children(self):
        self.child()
        self.child(name="kid2")
        self.assertOk(self.run_assign(CHILD))
        self.assertOk(self.run_assign("kid2"))
        self.assertOk(self.run_assign("--remove", CHILD))
        conf = read_conf(self.parent)
        self.assertIn("kid2:", conf)
        self.assertNotIn(CHILD + ":", conf.replace("kid2:", ""))

    def test_remove_of_a_repo_that_is_no_child_is_refused(self):
        self.child()
        r = self.run_assign("--remove", CHILD)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    # ---- hardening: one side at a time, a failure restores what this run wrote

    def block_commits(self, root):
        hook = os.path.join(gitdir(root), "hooks", "pre-commit")
        os.makedirs(os.path.dirname(hook), exist_ok=True)
        with open(hook, "w") as fh:
            fh.write("#!/bin/sh\nexit 1\n")
        os.chmod(hook, 0o755)

    def assert_one_refusal(self, r, side):
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        lines = [l for l in (r.stdout + r.stderr).splitlines() if l.strip()]
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("%s side" % side, lines[0])

    def test_failed_parent_commit_leaves_both_confs_clean(self):
        kid = self.child()
        self.block_commits(self.parent)
        before = (git(self.parent, "rev-parse", "HEAD"), git(kid, "rev-parse", "HEAD"))
        r = self.run_assign(CHILD)
        self.assert_one_refusal(r, "parent")
        for root in (self.parent, kid):
            self.assertEqual(git(root, "status", "--short"), "")
            self.assertNotIn("_repo", read_conf(root))
        self.assertEqual(before, (git(self.parent, "rev-parse", "HEAD"), git(kid, "rev-parse", "HEAD")))

    def test_failed_child_commit_undoes_the_parent_commit(self):
        kid = self.child()
        self.block_commits(kid)
        before = git(self.parent, "rev-parse", "HEAD")
        r = self.run_assign(CHILD)
        self.assert_one_refusal(r, "child")
        for root in (self.parent, kid):
            self.assertEqual(git(root, "status", "--short"), "")
            self.assertNotIn("_repo", read_conf(root))
        self.assertEqual(git(self.parent, "rev-parse", "HEAD"), before)

    def test_failed_remove_keeps_both_sides_as_they_were(self):
        kid = self.child()
        self.assertOk(self.run_assign(CHILD))
        self.block_commits(kid)
        heads = (git(self.parent, "rev-parse", "HEAD"), git(kid, "rev-parse", "HEAD"))
        r = self.run_assign("--remove", CHILD)
        self.assert_one_refusal(r, "child")
        self.assertIn("child_repos=", read_conf(self.parent))
        self.assertIn("parent_repo=", read_conf(kid))
        for root in (self.parent, kid):
            self.assertEqual(git(root, "status", "--short"), "")
        self.assertEqual(heads, (git(self.parent, "rev-parse", "HEAD"), git(kid, "rev-parse", "HEAD")))


# ------------------------------------------------------------------ rules and skill

class TestRulesAndSkill(unittest.TestCase):
    """Behaviour 6 and 7: the rule text and the skill behind the script."""

    def read(self, *parts):
        with open(os.path.join(ROOT, *parts)) as fh:
            return fh.read()

    def test_cross_repo_rule_says_a_child_is_not_another_repo(self):
        text = self.read("rules", "cross-repo.md")
        self.assertIn("child", text.lower())
        self.assertIn("assign-child-repo", text)

    def test_skill_runs_the_script(self):
        text = self.read("skills", "assign-child-repo", "SKILL.md")
        self.assertIn("name: assign-child-repo", text)
        self.assertIn("agent-child-repo.sh", text)
        self.assertIn("--remove", text)

    def test_conf_keys_are_registered(self):
        text = self.read("bin", "agent_conf.py")
        self.assertIn('"child_repos"', text)
        self.assertIn('"parent_repo"', text)


# ------------------------------------------------------------------ start in a child

class TestStartInChild(tg.GuardCase):
    """agent-start run in a child by the parent's live pid does not write that pid into the child's lock."""

    def setUp(self):
        super().setUp()
        self.pair = Pair(self.repo)
        put_lock(self.pair.parent, LIVE)

    def start_in_child(self, pid):
        return self.repo.run("agent-start.sh", cwd=self.pair.child, env={"CLAUDE_PID": str(pid)})

    def lock_path(self):
        return os.path.join(gitdir(self.pair.child), "agent_main.lock")

    def test_parent_pid_with_no_child_lock_writes_none(self):
        r = self.start_in_child(LIVE)
        self.assertIn("ROLE: main manager", r.stdout)
        self.assertFalse(os.path.exists(self.lock_path()))

    def test_parent_pid_with_dead_child_lock_leaves_it_unchanged(self):
        put_lock(self.pair.child, tg.dead_pid())
        with open(self.lock_path()) as fh:
            before = fh.read()
        r = self.start_in_child(LIVE)
        self.assertIn("ROLE: main manager", r.stdout)
        with open(self.lock_path()) as fh:
            self.assertEqual(fh.read(), before)

    def test_a_normal_child_session_takes_the_seat(self):
        pid = other_live_pid()
        r = self.start_in_child(pid)
        self.assertIn("ROLE: main manager", r.stdout)
        with open(self.lock_path()) as fh:
            self.assertEqual(fh.read().split()[0], str(pid))


if __name__ == "__main__":
    unittest.main()
