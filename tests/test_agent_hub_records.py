"""Tests of hub-repo-mode slice 4 (requirements/hub-repo-mode.md): the hub's records.

  todo repo   agent-file.sh todo repo "<task>" <managed name> puts " | repo <name>" on the hub's todo line; a name that
              is not in managed_repos= is refused in one line; nothing is written in the managed repo
  board       the hub board row of that task reads "[<name>] <task>"; the managed repo's own todo is never read
  watch       a hub worktree line whose path is in the managed repo is a target of the hub (repo = the hub); the managed
              repo's agent_worktree.txt and agent_todo.txt are never read

Where the task's agent_state.txt lives (decided here): in the worktree it is worked in (untracked, the STATE_DIR rule of
agent-roots.sh), the hub keeps the todo, completed and time records.
"""

import hashlib
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import test_agent_board as tb  # noqa: E402
from test_agent_child_repo import load, put_conf  # noqa: E402
from test_agent_guard import todo  # noqa: E402


def digest(root):
    out = {}
    for f in sorted(os.listdir(root)):
        p = os.path.join(root, f)
        if os.path.isfile(p):
            with open(p, "rb") as fh:
                out[f] = hashlib.sha1(fh.read()).hexdigest()
    return out


class RecordsCase(tb.BoardCase):
    def setUp(self):
        super().setUp()
        self.hub = self.repo.dir
        self.mgd = os.path.join(self.repo.base, "mgd")
        os.mkdir(self.mgd)
        for f in ("agent_todo.txt", "agent_completed.txt", "agent_ideas.txt", "agent_worktree.txt"):
            open(os.path.join(self.mgd, f), "w").close()
        with open(os.path.join(self.mgd, "agent_todo.txt"), "w") as fh:
            fh.write(todo("decoy-task") + "\n")
        self.repo.git_init(self.mgd)
        put_conf(self.hub, "managed_repos=mgd:%s" % self.mgd)
        with open(os.path.join(self.hub, "agent_todo.txt"), "w") as fh:
            fh.write(todo("fix-x") + "\n")
        self.before = digest(self.mgd)

    def todo_text(self):
        with open(os.path.join(self.hub, "agent_todo.txt")) as fh:
            return fh.read()

    def mark(self, name="fix-x", repo="mgd"):
        return self.repo.run("agent-file.sh", "todo", "repo", name, repo, cwd=self.hub)


class TestTodoRepo(RecordsCase):
    def test_the_line_names_the_repo(self):
        r = self.mark()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(" | repo mgd", self.todo_text())
        self.assertEqual(digest(self.mgd), self.before)

    def test_again_replaces_in_place(self):
        self.mark()
        self.mark()
        self.assertEqual(self.todo_text().count(" | repo mgd"), 1)

    def test_a_name_that_is_not_managed_is_refused_in_one_line(self):
        r = self.mark(repo="other")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(len(r.stderr.strip().splitlines() or r.stdout.strip().splitlines()), 1)
        self.assertNotIn("repo other", self.todo_text())

    def test_an_unknown_todo_is_refused(self):
        self.assertNotEqual(self.mark(name="ghost").returncode, 0)


class TestBoardRepoField(RecordsCase):
    def test_hub_row_is_marked_with_the_repo(self):
        self.mark()
        out = self.af("board").stdout
        self.assertIn("[mgd] fix-x", out)

    def test_the_managed_todo_is_never_listed(self):
        self.mark()
        self.assertNotIn("decoy-task", self.af("board").stdout)
        self.assertEqual(digest(self.mgd), self.before)


class TestWatchRepoField(RecordsCase):
    def targets(self):
        w = load(self.repo.plugin_bin, "agent_watch")
        env = {k: v for k, v in os.environ.items() if not k.startswith("AP_ROOTS_") and k != "CLAUDE_PROJECT_DIR"}
        with mock.patch.dict(os.environ, env, clear=True):
            return w.read_targets(w.Ctx(self.hub))

    def test_a_worktree_of_the_managed_repo_is_a_hub_target(self):
        wt = os.path.join(self.repo.base, "wt-fix-x")
        os.mkdir(wt)
        self.repo.set_worktree_lines([(wt, "fix-x", "working")])
        self.mark()
        ts = [t for t in self.targets() if t.name == "fix-x"]
        self.assertEqual(len(ts), 1)
        self.assertEqual(os.path.realpath(ts[0].repo), os.path.realpath(self.hub))
        self.assertEqual(ts[0].repo_name, "mgd")

    def test_the_managed_files_are_not_read(self):
        wt = os.path.join(self.repo.base, "wt-decoy")
        os.mkdir(wt)
        with open(os.path.join(self.mgd, "agent_worktree.txt"), "w") as fh:
            fh.write("%s | decoy-task | working | since 2026-12-21 10:00\n" % wt)
        self.assertEqual([t for t in self.targets() if t.name == "decoy-task"], [])


if __name__ == "__main__":
    unittest.main()
