"""Tests of hub-repo-mode slice 8 (requirements/hub-repo-mode.md): a hub that is a plain folder (no git).

  state_dir   agent_child.state_dir(root): the git common dir, else <root>/.auto-pipeline; lock_pid reads it
  walk-up     agent-roots.sh: a start folder git does not know climbs to the folder whose agent_repo.conf has managed_repos=
  start       agent-start.sh in a plain hub takes the seat (lock in .auto-pipeline), a second session sees it live, the
              board reads and writes, --release frees it; no git command fails, no working branch step, no git init
  files       the agent files stay in the folder (place tree); `files move` refuses in one line
  init        agent-init.sh --hub <name:path,...> [<dir>] writes the managed_repos fact and the agent files, no git
"""

import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import test_agent_guard as tg  # noqa: E402
from scripthelp import ScriptCase, ScriptRepo  # noqa: E402
from test_agent_child_repo import load, put_conf, put_lock  # noqa: E402

LIVE = os.getpid()
OTHER = os.getppid()


class PlainHub(ScriptCase):
    def setUp(self):
        self.repo = ScriptRepo(init_project=False)
        self.addCleanup(self.repo.cleanup)
        open(self.repo.orca_log, "w").close()
        self.repo.set_panes([])
        self.hub = os.path.join(self.repo.base, "hub")
        os.makedirs(self.hub)
        self.mgd = os.path.join(self.repo.base, "mgd")
        os.makedirs(self.mgd)
        for f in ("agent_todo.txt", "agent_completed.txt", "agent_ideas.txt", "agent_worktree.txt"):
            open(os.path.join(self.hub, f), "w").close()
        put_conf(self.hub, "managed_repos=mgd:%s" % self.mgd)
        self.lock = os.path.join(self.hub, ".auto-pipeline", "agent_main.lock")

    def start(self, *args, pid=LIVE, cwd=None, **kw):
        env = {"CLAUDE_PID": str(pid), "CLAUDE_CODE_SESSION_ID": "s-%d" % pid}
        env.update(kw.pop("env", {}))
        stdin = json.dumps({"cwd": cwd or self.hub, "source": "startup", "session_id": "s-%d" % pid})
        return self.repo.run("agent-start.sh", *args, cwd=cwd or self.hub, env=env, stdin=stdin, **kw)

    def no_git_noise(self, r):
        text = r.stdout + r.stderr
        self.assertNotIn("not a git repository", text)
        self.assertNotIn("fatal:", text)
        self.assertNotIn("Traceback", text)


class TestStateDir(PlainHub):
    def test_state_dir_without_git(self):
        c = load(self.repo.plugin_bin, "agent_child")
        self.assertEqual(c.state_dir(self.hub), os.path.join(self.hub, ".auto-pipeline"))

    def test_lock_pid_reads_it(self):
        c = load(self.repo.plugin_bin, "agent_child")
        os.makedirs(os.path.dirname(self.lock))
        with open(self.lock, "w") as fh:
            fh.write("%d 2026-12-23 10:00 s-x term\n" % OTHER)
        self.assertEqual(c.lock_pid(self.hub), OTHER)

    def test_state_dir_in_a_git_repo_is_the_common_dir(self):
        c = load(self.repo.plugin_bin, "agent_child")
        self.repo.git_init(self.mgd)
        self.assertEqual(os.path.realpath(c.state_dir(self.mgd)), os.path.realpath(os.path.join(self.mgd, ".git")))


class TestPlainStart(PlainHub):
    def test_start_takes_the_seat_without_git(self):
        r = self.start()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.no_git_noise(r)
        self.assertTrue(os.path.isfile(self.lock), r.stdout)
        self.assertEqual(open(self.lock).read().split()[0], str(LIVE))
        self.assertIn("PROJECT: %s" % self.hub, r.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.hub, ".git")))

    def test_start_from_a_folder_inside_the_hub_finds_the_hub(self):
        sub = os.path.join(self.hub, "notes")
        os.makedirs(sub)
        r = self.start(cwd=sub)
        self.assertIn("PROJECT: %s" % self.hub, r.stdout)
        self.assertTrue(os.path.isfile(self.lock))

    def test_a_second_session_sees_the_live_seat(self):
        self.start()
        r = self.start(pid=OTHER)
        self.no_git_noise(r)
        self.assertIn("pid %d" % LIVE, r.stdout)
        self.assertEqual(open(self.lock).read().split()[0], str(LIVE))

    def test_no_working_branch_step(self):
        r = self.start()
        self.assertNotIn("WORKING BRANCH", r.stdout)
        self.assertNotIn("working branch:", r.stdout)

    def test_release_frees_the_seat(self):
        self.start()
        r = self.start("--release")
        self.no_git_noise(r)
        self.assertFalse(os.path.isfile(self.lock) and open(self.lock).read().split()[:1] == [str(LIVE)], r.stdout)

    def test_board_reads_and_writes(self):
        self.start()
        env = {"CLAUDE_PID": str(LIVE)}
        r = self.repo.run("agent-file.sh", "todo", "add", "plain-task", "small", "do it", "10", cwd=self.hub, env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.no_git_noise(r)
        r = self.repo.run("agent-file.sh", "board", cwd=self.hub, env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("plain-task", r.stdout)
        self.no_git_noise(r)


class TestPlainFiles(PlainHub):
    def test_files_show_says_tree(self):
        r = self.repo.run("agent-file.sh", "files", "show", cwd=self.hub)
        self.assertIn("place=tree", r.stdout + r.stderr)

    def test_files_move_refuses_in_one_line(self):
        r = self.repo.run("agent-file.sh", "files", "move", cwd=self.hub)
        self.assertEqual(r.returncode, 1)
        text = (r.stderr or r.stdout).strip()
        self.assertEqual(len(text.splitlines()), 1, text)
        self.assertIn("no git", text)


class TestInitHub(PlainHub):
    def fresh(self):
        d = os.path.join(self.repo.base, "newhub")
        return d

    def test_init_hub_writes_the_fact_and_the_files(self):
        d = self.fresh()
        r = self.repo.run("agent-init.sh", "--hub", "mgd:%s" % self.mgd, d, cwd=self.repo.base)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(os.path.join(d, "agent_repo.conf")) as fh:
            self.assertIn("managed_repos=mgd:%s" % self.mgd, fh.read())
        for f in ("agent_todo.txt", "agent_completed.txt", "agent_ideas.txt", "agent_worktree.txt"):
            self.assertTrue(os.path.isfile(os.path.join(d, f)), f)
        self.assertFalse(os.path.exists(os.path.join(d, ".git")))

    def test_init_hub_twice_changes_nothing(self):
        d = self.fresh()
        self.repo.run("agent-init.sh", "--hub", "mgd:%s" % self.mgd, d, cwd=self.repo.base)
        with open(os.path.join(d, "agent_repo.conf")) as fh:
            first = fh.read()
        self.repo.run("agent-init.sh", "--hub", "mgd:%s" % self.mgd, d, cwd=self.repo.base)
        with open(os.path.join(d, "agent_repo.conf")) as fh:
            self.assertEqual(fh.read(), first)

    def test_a_bad_entry_is_refused_and_nothing_is_written(self):
        d = self.fresh()
        r = self.repo.run("agent-init.sh", "--hub", "mgd:%s/nope" % self.mgd, d, cwd=self.repo.base)
        self.assertEqual(r.returncode, 1)
        self.assertFalse(os.path.exists(os.path.join(d, "agent_repo.conf")))


class TestPlainGuard(tg.GuardCase):
    """The guard works in a plain-folder hub: its lock is in .auto-pipeline, its board is the folder's."""

    def setUp(self):
        super().setUp()
        self.plain = os.path.join(self.repo.base, "plainhub")
        os.makedirs(os.path.join(self.plain, ".auto-pipeline"))
        for f in ("agent_todo.txt", "agent_completed.txt", "agent_ideas.txt", "agent_worktree.txt"):
            open(os.path.join(self.plain, f), "w").close()
        put_conf(self.plain, "managed_repos=")
        with open(os.path.join(self.plain, "agent_todo.txt"), "w") as fh:
            fh.write(tg.todo("fix-x") + "\n")
        with open(os.path.join(self.plain, ".auto-pipeline", "agent_main.lock"), "w") as fh:
            fh.write("%d 2026-11-20 16:00 s-main term_main\n" % LIVE)

    def test_main_in_a_plain_hub_is_checked_against_its_board(self):
        self.assertBlocked(self.pre_agent("ghost Worker 1: x", cwd=self.plain), "not an open todo task")

    def test_its_open_task_is_allowed(self):
        self.assertAllowed(self.pre_agent("fix-x Deputy", stype="auto-pipeline:fast-lane-deputy", cwd=self.plain))

    def test_another_session_is_not_main_there(self):
        self.assertAllowed(self.pre_agent("ghost Worker 1: x", cwd=self.plain, pid=OTHER))


class TestPlainHubManagedWorktree(TestPlainGuard):
    """A plain-folder hub session in a worktree of a managed repo is the hub's main manager (guard and roots)."""

    def setUp(self):
        super().setUp()
        self.mgd = os.path.join(self.repo.base, "mgd2")
        os.mkdir(self.mgd)
        for f in ("agent_todo.txt", "agent_completed.txt", "agent_ideas.txt", "agent_worktree.txt"):
            open(os.path.join(self.mgd, f), "w").close()
        self.repo.git_init(self.mgd)
        put_conf(self.plain, "managed_repos=mgd2:%s" % self.mgd, mode="w")
        self.wt = os.path.join(self.repo.base, "wt-plain")
        subprocess.run(["git", "-C", self.mgd, "worktree", "add", "-q", "-b", "hub-fix-x", self.wt], check=True,
                       capture_output=True)

    def test_main_in_a_plain_hub_is_checked_against_its_board(self):
        pass

    def test_its_open_task_is_allowed(self):
        pass

    def test_another_session_is_not_main_there(self):
        pass

    def test_worktree_session_is_main_of_the_plain_hub(self):
        r = self.pre_agent("ghost Worker 1: x", cwd=self.wt, extra_env={"CLAUDE_PROJECT_DIR": self.plain})
        self.assertBlocked(r, "not an open todo task")

    def test_roots_role_in_the_worktree_is_main(self):
        put_lock(self.mgd, OTHER)
        cmd = '. "%s/agent-roots.sh"; roots_read "$1"; role_read; echo "ROLE=$role"' % self.repo.plugin_bin
        env = dict(os.environ, CLAUDE_PID=str(LIVE), CLAUDE_PROJECT_DIR=self.plain)
        env.pop("AGENT_ROLE", None)
        r = subprocess.run(["bash", "-c", cmd, "_", self.wt], cwd=self.wt, env=env, capture_output=True, text=True,
                           timeout=30)
        self.assertIn("ROLE=main", r.stdout)


if __name__ == "__main__":
    unittest.main()
