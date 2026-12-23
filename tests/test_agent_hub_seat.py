"""Tests of hub-repo-mode slice 3 (requirements/hub-repo-mode.md): the guard and the roots role.

The hub is the ScriptRepo project; a managed repo <base>/mgd lists nothing back. A session whose CLAUDE_PROJECT_DIR is
the hub, working in a worktree of the managed repo:
  seat      is the hub's main manager (guard find_role, agent-roots.sh role_read), even while the managed repo's own
            manager is live; never takes the managed repo's seat; another session's hub lock or an unlisted repo = no
  board     its launches are checked against the hub board, a worktree of the managed repo must be hub-<task>
  write     it never writes in the managed repo's main checkout; in a worktree only on a branch hub-<task>
  non-hub   the same session without the hub (or a hub that does not list the repo) is the old free role, nothing new
"""

import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import test_agent_guard as tg  # noqa: E402
from test_agent_child_repo import git, put_conf, put_lock, other_live_pid, todo_line  # noqa: E402

LIVE = os.getpid()


class HubCase(tg.GuardCase):
    def setUp(self):
        super().setUp()
        self.hub = self.repo.dir
        self.mgd = os.path.join(self.repo.base, "mgd")
        os.mkdir(self.mgd)
        for f in ("agent_todo.txt", "agent_completed.txt", "agent_ideas.txt", "agent_worktree.txt"):
            open(os.path.join(self.mgd, f), "w").close()
        self.repo.git_init(self.mgd)
        put_conf(self.hub, "managed_repos=mgd:%s" % self.mgd)
        self.put_todo("fix-x")
        self.make_main()                                   # this session holds the hub seat
        put_lock(self.mgd, other_live_pid())                # the managed repo's own manager is live
        self.wt = os.path.join(self.repo.base, "wt-fix-x")
        git(self.mgd, "worktree", "add", "-q", "-b", "hub-fix-x", self.wt)
        self.env = {"CLAUDE_PROJECT_DIR": self.hub}

    def launch(self, desc="ghost Worker 1: x", env=True, **kw):
        kw.setdefault("cwd", self.wt)
        return self.pre_agent(desc, extra_env=self.env if env else None, **kw)

    def edit(self, path, cwd=None, env=True, tool="Edit"):
        key = "file_path"
        return self.hook({"hook_event_name": "PreToolUse", "tool_name": tool,
                          "tool_input": {key: path}, "tool_use_id": self.tid()},
                         cwd=cwd or self.wt, extra_env=self.env if env else None)


class TestHubSeat(HubCase):
    def test_hub_session_in_a_managed_worktree_is_main(self):
        self.assertBlocked(self.launch(), "not an open todo task")

    def test_its_hub_task_is_allowed_though_the_managed_seat_is_live(self):
        self.assertAllowed(self.launch("fix-x Deputy", stype="auto-pipeline:fast-lane-deputy"))

    def test_without_the_hub_it_is_the_old_free_role(self):
        self.assertAllowed(self.launch(env=False))

    def test_another_session_on_the_hub_seat_wins(self):
        self.make_main(pid=other_live_pid())
        self.assertAllowed(self.launch())

    def test_an_unlisted_repo_is_not_managed(self):
        put_conf(self.hub, "managed_repos=", mode="w")
        self.assertAllowed(self.launch())

    def test_a_missing_path_is_not_managed(self):
        put_conf(self.hub, "managed_repos=mgd:%s/nowhere" % self.repo.base, mode="w")
        self.assertAllowed(self.launch())

    def test_the_managed_seat_is_never_written(self):
        gd = os.path.join(git(self.mgd, "rev-parse", "--path-format=absolute", "--git-common-dir"), "agent_main.lock")
        before = open(gd).read()
        self.launch("fix-x Deputy", stype="auto-pipeline:fast-lane-deputy")
        self.assertEqual(open(gd).read(), before)

    def role_in(self, folder, pid, project_dir):
        cmd = '. "%s/agent-roots.sh"; roots_read "$1"; role_read; echo "ROLE=$role"' % self.repo.plugin_bin
        env = dict(os.environ, CLAUDE_PID=str(pid))
        env.pop("AGENT_ROLE", None)
        if project_dir:
            env["CLAUDE_PROJECT_DIR"] = project_dir
        else:
            env.pop("CLAUDE_PROJECT_DIR", None)
        r = subprocess.run(["bash", "-c", cmd, "_", folder], cwd=folder, env=env, capture_output=True, text=True,
                           timeout=30)
        return [l for l in r.stdout.splitlines() if l.startswith("ROLE=")][-1:]

    def test_roots_hub_session_in_a_managed_worktree_is_main(self):
        self.assertEqual(self.role_in(self.wt, LIVE, self.hub), ["ROLE=main"])

    def test_roots_without_the_hub_the_managed_seat_is_second(self):
        self.assertEqual(self.role_in(self.wt, LIVE, None), ["ROLE=second"])

    def test_roots_another_hub_holder_is_not_main(self):
        self.make_main(pid=other_live_pid())
        self.assertNotEqual(self.role_in(self.wt, LIVE, self.hub), ["ROLE=main"])


class TestHubWorktrees(HubCase):
    def create(self, name, repo=None):
        cmd = ("orca worktree create --name %s --branch %s --repo path:%s --base-branch main --json"
               % (name, name, repo or self.mgd))
        return self.pre_bash(cmd, cwd=self.hub, extra_env=self.env)

    def test_hub_branch_name_of_an_open_task_is_allowed(self):
        self.assertAllowed(self.create("hub-fix-x"))

    def test_a_plain_task_name_in_a_managed_repo_is_refused(self):
        self.assertBlocked(self.create("fix-x"), "hub-")

    def test_hub_name_of_a_task_not_open_is_refused(self):
        self.assertBlocked(self.create("hub-ghost"), "not an open todo task")

    def test_the_hub_own_worktrees_keep_their_plain_names(self):
        self.assertAllowed(self.create("fix-x", repo=self.hub))


class TestHubWrites(HubCase):
    def test_no_write_in_the_managed_main_checkout(self):
        self.assertBlocked(self.edit(os.path.join(self.mgd, "a.txt"), cwd=self.mgd), "main checkout")

    def test_write_in_a_hub_branch_worktree_is_allowed(self):
        self.assertAllowed(self.edit(os.path.join(self.wt, "a.txt")))

    def test_write_in_a_worktree_on_another_branch_is_refused(self):
        other = os.path.join(self.repo.base, "wt-other")
        git(self.mgd, "worktree", "add", "-q", "-b", "feature-y", other)
        self.assertBlocked(self.edit(os.path.join(other, "a.txt"), cwd=other), "hub-")

    def test_write_in_the_hub_itself_is_allowed(self):
        self.assertAllowed(self.edit(os.path.join(self.hub, "a.txt"), cwd=self.hub))

    def test_without_the_hub_a_managed_main_checkout_write_is_not_this_guard(self):
        self.assertAllowed(self.edit(os.path.join(self.mgd, "a.txt"), cwd=self.mgd, env=False))

    def test_bash_commit_in_the_managed_main_checkout_is_refused(self):
        r = self.hook({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_use_id": self.tid(),
                       "tool_input": {"command": "git -C %s commit -am x" % self.mgd}}, cwd=self.hub,
                      extra_env=self.env)
        self.assertBlocked(r, "main checkout")

    def test_bash_status_in_the_managed_main_checkout_is_allowed(self):
        r = self.hook({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_use_id": self.tid(),
                       "tool_input": {"command": "git -C %s status" % self.mgd}}, cwd=self.hub,
                      extra_env=self.env)
        self.assertAllowed(r)


if __name__ == "__main__":
    unittest.main()
