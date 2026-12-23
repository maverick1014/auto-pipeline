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


# ------------------------------------------------------------------ round 2: the bypass forms (PR REVIEW fail)

class BashCase(HubCase):
    def bsh(self, command, cwd=None, env=True, extra_env=None):
        e = dict(self.env) if env else {}
        e.update(extra_env or {})
        return self.pre_bash(command, cwd=cwd or self.hub, extra_env=e or None)


class TestBashWritesInManaged(BashCase):
    """MF1: a Bash file write into the managed main checkout is refused like an Edit."""

    def test_redirect(self):
        self.assertBlocked(self.bsh("echo x > %s/a.txt" % self.mgd), "main checkout")

    def test_append_redirect(self):
        self.assertBlocked(self.bsh("echo x >> %s/seed.txt" % self.mgd), "main checkout")

    def test_cp(self):
        self.assertBlocked(self.bsh("cp /etc/hosts %s/a.txt" % self.mgd), "main checkout")

    def test_tee(self):
        self.assertBlocked(self.bsh("echo x | tee %s/a.txt" % self.mgd), "main checkout")

    def test_sed_in_place(self):
        self.assertBlocked(self.bsh("sed -i s/a/b/ %s/seed.txt" % self.mgd), "main checkout")

    def test_relative_redirect_from_the_main_checkout(self):
        self.assertBlocked(self.bsh("echo x > a.txt", cwd=self.mgd), "main checkout")

    def test_the_git_dir_is_not_writable(self):
        self.assertBlocked(self.bsh("echo x >> %s/.git/config" % self.mgd), "git dir")

    def test_a_hub_branch_worktree_is_writable(self):
        self.assertAllowed(self.bsh("echo x > %s/a.txt" % self.wt))

    def test_the_hub_itself_is_writable(self):
        self.assertAllowed(self.bsh("echo x > %s/notes.txt" % self.hub))

    def test_without_the_hub_nothing_changes(self):
        self.assertAllowed(self.bsh("echo x > %s/a.txt" % self.mgd, env=False))


class TestGitDirForms(BashCase):
    """MF2: --git-dir / --work-tree (both spellings) and GIT_DIR / GIT_WORK_TREE are read; an unresolved $VAR fails closed."""

    def test_equals_form(self):
        self.assertBlocked(self.bsh("git --git-dir=%s/.git --work-tree=%s commit -am x" % (self.mgd, self.mgd)),
                           "main checkout")

    def test_separate_words(self):
        self.assertBlocked(self.bsh("git --git-dir %s/.git --work-tree %s commit -am x" % (self.mgd, self.mgd)),
                           "main checkout")

    def test_git_dir_alone(self):
        self.assertBlocked(self.bsh("git --git-dir=%s/.git commit -am x" % self.mgd), "main checkout")

    def test_env_prefix(self):
        self.assertBlocked(self.bsh("GIT_DIR=%s/.git GIT_WORK_TREE=%s git commit -am x" % (self.mgd, self.mgd)),
                           "main checkout")

    def test_env_command_prefix(self):
        self.assertBlocked(self.bsh("env GIT_DIR=%s/.git git commit -am x" % self.mgd), "main checkout")

    def test_unresolved_variable_fails_closed(self):
        self.assertBlocked(self.bsh("git -C $NO_SUCH_MGD_VAR/x commit -am x"), "unresolved")

    def test_unresolved_variable_in_git_dir_fails_closed(self):
        self.assertBlocked(self.bsh("git --git-dir=$NO_SUCH_MGD_VAR commit -am x"), "unresolved")

    def test_a_read_only_command_with_a_variable_is_allowed(self):
        self.assertAllowed(self.bsh("git -C $NO_SUCH_MGD_VAR/x status"))

    def test_a_status_with_git_dir_is_allowed(self):
        self.assertAllowed(self.bsh("git --git-dir=%s/.git status" % self.mgd))


class TestGitRefCommands(BashCase):
    """MF3: ref and config writers are guarded; their read-only forms and the hub's own worktree add stay."""

    def refused(self, command, cwd=None, words=("hub-", "main checkout")):
        r = self.bsh(command, cwd=cwd)
        self.assertEqual(r.returncode, 2, (command, r.stderr))
        self.assertTrue(any(w in r.stderr for w in words), r.stderr)

    def test_branch_delete_of_a_non_hub_branch(self):
        self.refused("git -C %s branch -D main" % self.wt)

    def test_branch_create_in_the_main_checkout(self):
        self.refused("git -C %s branch feature" % self.mgd)

    def test_branch_of_a_hub_name_in_a_hub_worktree_is_allowed(self):
        self.assertAllowed(self.bsh("git -C %s branch hub-y" % self.wt))

    def test_branch_list_forms_are_allowed(self):
        self.assertAllowed(self.bsh("git -C %s branch" % self.mgd))
        self.assertAllowed(self.bsh("git -C %s branch --list 'hub-*'" % self.mgd))

    def test_update_ref(self):
        self.refused("git -C %s update-ref refs/heads/main HEAD" % self.wt)

    def test_symbolic_ref(self):
        self.refused("git -C %s symbolic-ref HEAD refs/heads/main" % self.wt)

    def test_tag_write_and_tag_list(self):
        self.refused("git -C %s tag v1" % self.wt)
        self.assertAllowed(self.bsh("git -C %s tag" % self.mgd))

    def test_worktree_remove_but_not_list_or_add(self):
        self.refused("git -C %s worktree remove --force %s" % (self.mgd, self.wt))
        self.assertAllowed(self.bsh("git -C %s worktree list" % self.mgd))
        self.assertAllowed(self.bsh("git -C %s worktree add -b hub-z %s/wt-z" % (self.mgd, self.repo.base)))

    def test_config_write_in_the_main_checkout_but_get_is_allowed(self):
        self.refused("git -C %s config core.fileMode false" % self.mgd)
        self.assertAllowed(self.bsh("git -C %s config --get user.name" % self.mgd))

    def test_notes_gc_prune(self):
        self.refused("git -C %s notes add -m x" % self.mgd)
        self.refused("git -C %s gc" % self.mgd)
        self.refused("git -C %s prune" % self.mgd)

    def test_checkout_new_non_hub_branch_in_a_hub_worktree(self):      # SF2
        self.refused("git -C %s checkout -b feature" % self.wt)
        self.refused("git -C %s switch -c feature" % self.wt)

    def test_checkout_new_hub_branch_is_allowed(self):
        self.assertAllowed(self.bsh("git -C %s checkout -b hub-b" % self.wt))


class TestGitPush(BashCase):
    def refused(self, command, cwd=None):
        r = self.bsh(command, cwd=cwd or self.wt)
        self.assertEqual(r.returncode, 2, (command, r.stderr))
        self.assertIn("push", r.stderr)

    def test_to_a_non_hub_ref(self):
        self.refused("git push origin hub-fix-x:main")

    def test_plus_and_force_to_a_non_hub_ref(self):
        self.refused("git push origin +main")
        self.refused("git push -f origin hub-fix-x:main")
        self.refused("git push --force origin main")

    def test_delete_of_a_non_hub_ref(self):
        self.refused("git push origin :main")
        self.refused("git push origin --delete main")

    def test_no_refspec_all_mirror_tags(self):
        self.refused("git push")
        self.refused("git push origin")
        self.refused("git push --all origin")
        self.refused("git push --mirror origin")
        self.refused("git push --tags origin")

    def test_from_the_main_checkout_and_with_c(self):
        self.refused("git -C %s push origin hub-fix-x:main" % self.mgd, cwd=self.hub)

    def test_hub_refs_are_allowed(self):
        self.assertAllowed(self.bsh("git push origin hub-fix-x", cwd=self.wt))
        self.assertAllowed(self.bsh("git push -u origin hub-fix-x:hub-fix-x", cwd=self.wt))
        self.assertAllowed(self.bsh("git push -f origin hub-fix-x", cwd=self.wt))
        self.assertAllowed(self.bsh("git push origin HEAD", cwd=self.wt))
        self.assertAllowed(self.bsh("git -C %s push origin hub-fix-x" % self.mgd, cwd=self.hub))

    def test_the_hub_own_push_is_not_this_guard(self):
        self.assertAllowed(self.bsh("git push origin main", cwd=self.hub))


class TestFromSessionsOfTheTask(BashCase):
    """MF5: the task manager, workers and deputies of a hub task run with CLAUDE_PROJECT_DIR = the managed worktree.
    The hub marks that worktree (a file in its git dir) and dispatch exports AP_HUB; both make it a hub session."""

    def mark(self, wt=None):
        return self.repo.run("agent-file.sh", "hub", "mark", wt or self.wt, cwd=self.hub)

    def task_manager(self, command, cwd=None, extra=None):
        env = {"CLAUDE_PROJECT_DIR": self.wt}
        env.update(extra or {})
        return self.pre_bash(command, cwd=cwd or self.wt, extra_env=env, role="task-manager")

    def test_mark_writes_the_file_in_the_worktree_git_dir(self):
        r = self.mark()
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        gd = git(self.wt, "rev-parse", "--path-format=absolute", "--git-dir")
        with open(os.path.join(gd, "agent_hub")) as fh:
            self.assertEqual(os.path.realpath(fh.read().strip()), os.path.realpath(self.hub))
        self.assertEqual(git(self.mgd, "status", "--porcelain"), "")

    def test_mark_refuses_the_main_checkout_in_one_line(self):
        r = self.repo.run("agent-file.sh", "hub", "mark", self.mgd, cwd=self.hub)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len((r.stderr or r.stdout).strip().splitlines()), 1)

    def test_marked_task_manager_cannot_write_the_main_checkout(self):
        self.mark()
        self.assertBlocked(self.task_manager("echo x > %s/a.txt" % self.mgd), "main checkout")

    def test_marked_task_manager_cannot_merge(self):
        self.mark()
        self.assertBlocked(self.task_manager("git -C %s merge hub-fix-x" % self.mgd), "main checkout")
        self.assertBlocked(self.task_manager("gh pr merge 7"), "never promotes or merges")

    def test_marked_task_manager_cannot_push_a_non_hub_ref(self):
        self.mark()
        self.assertBlocked(self.task_manager("git push origin hub-fix-x:main"), "push")

    def test_marked_task_manager_works_in_its_worktree(self):
        self.mark()
        self.assertAllowed(self.task_manager("echo x > %s/a.txt" % self.wt))
        self.assertAllowed(self.task_manager("git push origin hub-fix-x"))

    def test_an_unmarked_session_is_free_as_before(self):
        self.assertAllowed(self.task_manager("echo x > %s/a.txt" % self.mgd))

    def test_ap_hub_alone_is_the_second_signal(self):
        self.assertBlocked(self.task_manager("echo x > %s/a.txt" % self.mgd, extra={"AP_HUB": self.hub}),
                           "main checkout")

    def test_a_marker_naming_a_hub_that_does_not_list_the_repo_counts_for_nothing(self):
        self.mark()
        put_conf(self.hub, "managed_repos=", mode="w")
        self.assertAllowed(self.task_manager("echo x > %s/a.txt" % self.mgd))

    def test_worktree_create_in_the_hub_marks_the_new_worktree(self):
        wt2 = os.path.join(self.repo.base, "wt-two")
        git(self.mgd, "worktree", "add", "-q", "-b", "hub-two", wt2)
        self.put_todo("fix-x", "two")
        cmd = ("orca worktree create --name hub-two --branch hub-two --repo path:%s --base-branch main --json" % self.mgd)
        r = self.pre_bash(cmd, cwd=self.hub, extra_env=self.env)
        self.assertAllowed(r)
        r = self.post_bash(cmd, r.tid, stdout='{"worktree": {"path": "%s"}}' % wt2, cwd=self.hub,
                           extra_env=self.env)
        self.assertAllowed(r)
        gd = git(wt2, "rev-parse", "--path-format=absolute", "--git-dir")
        self.assertTrue(os.path.isfile(os.path.join(gd, "agent_hub")))


class TestWorktreeRepoForms(BashCase):
    """SF1: --repo <name or id> in a hub session enforces the hub- name too."""

    def create(self, name, repo):
        cmd = "orca worktree create --name %s --branch %s --repo %s --base-branch main --json" % (name, name, repo)
        return self.pre_bash(cmd, cwd=self.hub, extra_env=self.env)

    def test_a_repo_name_needs_hub_prefix(self):
        self.assertBlocked(self.create("fix-x", "mgd"), "hub-")

    def test_a_repo_id_needs_hub_prefix(self):
        self.assertBlocked(self.create("fix-x", "id:1234"), "hub-")

    def test_a_repo_name_with_the_hub_name_is_allowed(self):
        self.assertAllowed(self.create("hub-fix-x", "mgd"))

    def test_the_hub_own_path_keeps_plain_names(self):
        self.assertAllowed(self.create("fix-x", "path:%s" % self.hub))


class TestHubInitInsideAnotherRepo(BashCase):
    def test_a_plain_hub_inside_a_git_repo_is_refused(self):
        d = os.path.join(self.mgd, "sub-hub")
        r = self.repo.run("agent-init.sh", "--hub", "x:%s" % self.hub, d, cwd=self.repo.base)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len((r.stderr or r.stdout).strip().splitlines()), 1)
        self.assertFalse(os.path.exists(os.path.join(d, "agent_repo.conf")))


if __name__ == "__main__":
    unittest.main()
