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
        git(self.mgd, "worktree", "add", "-q", "-b", "feature-q", os.path.join(self.repo.base, "wt-q"))
        self.refused("git -C %s worktree remove --force %s/wt-q" % (self.mgd, self.repo.base))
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


# ------------------------------------------------------------------ round 3: the next bypass forms (PR REVIEW fail)

class TestWorktreeRemoveMove(BashCase):
    """MF-A: worktree remove / move go through the same check as a write: only a hub-* worktree may be removed or moved."""

    def other(self, branch="feature-y"):
        path = os.path.join(self.repo.base, "wt-" + branch)
        git(self.mgd, "worktree", "add", "-q", "-b", branch, path)
        return path

    def test_remove_of_a_non_hub_worktree_from_a_hub_worktree(self):
        other = self.other()
        r = self.bsh("git -C %s worktree remove --force %s" % (self.wt, other))
        self.assertBlocked(r, "hub-")

    def test_move_of_a_non_hub_worktree(self):
        other = self.other()
        r = self.bsh("git -C %s worktree move %s %s/moved" % (self.wt, other, self.repo.base))
        self.assertBlocked(r, "hub-")

    def test_remove_of_the_main_checkout(self):
        r = self.bsh("git -C %s worktree remove --force %s" % (self.wt, self.mgd))
        self.assertBlocked(r, "main checkout")

    def test_remove_of_a_hub_worktree_is_allowed_from_the_main_checkout(self):
        two = self.other("hub-two")
        self.assertAllowed(self.bsh("git -C %s worktree remove --force %s" % (self.mgd, two)))

    def test_remove_of_a_hub_worktree_from_another_hub_worktree(self):
        two = self.other("hub-two")
        self.assertAllowed(self.bsh("git -C %s worktree remove %s" % (self.wt, two)))

    def test_list_stays_allowed(self):
        self.assertAllowed(self.bsh("git -C %s worktree list" % self.wt))


class TestWritesThroughAVariable(BashCase):
    """MF-B: NAME=value and export NAME=value of the same command are resolved; an unresolved $ fails closed."""

    def test_assignment_then_redirect(self):
        self.assertBlocked(self.bsh("M=%s; echo x > $M/a.txt" % self.mgd), "main checkout")

    def test_export_and_and(self):
        self.assertBlocked(self.bsh("export M=%s && echo x > $M/a.txt" % self.mgd), "main checkout")

    def test_braces_and_cp(self):
        self.assertBlocked(self.bsh("M=%s && cp /etc/hosts ${M}/a.txt" % self.mgd), "main checkout")

    def test_a_git_path_through_a_variable_is_resolved(self):
        self.assertBlocked(self.bsh("M=%s; git -C $M commit -am x" % self.mgd), "main checkout")

    def test_a_variable_of_a_safe_folder_is_allowed(self):
        self.assertAllowed(self.bsh("H=%s; echo x > $H/n.txt" % self.hub))

    def test_unresolved_variable_target_fails_closed(self):
        self.assertBlocked(self.bsh("echo x > $NO_SUCH_VAR_X/a.txt"), "unresolved")

    def test_command_substitution_target_fails_closed(self):
        self.assertBlocked(self.bsh("echo x > $(pwd)/a.txt"), "unresolved")
        self.assertBlocked(self.bsh("echo x > `pwd`/a.txt"), "unresolved")

    def test_without_the_hub_nothing_changes(self):
        self.assertAllowed(self.bsh("echo x > $NO_SUCH_VAR_X/a.txt", env=False))


class TestMarkerTamper(BashCase):
    """MF-C: a session cannot un-mark itself or edit the hub's facts; the real hub manager may edit the facts."""

    def setUp(self):
        super().setUp()
        r = self.repo.run("agent-file.sh", "hub", "mark", self.wt, cwd=self.hub)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.gd = git(self.wt, "rev-parse", "--path-format=absolute", "--git-dir")

    def tm(self, command, cwd=None, extra=None):
        env = {"CLAUDE_PROJECT_DIR": self.wt}
        env.update(extra or {})
        return self.pre_bash(command, cwd=cwd or self.wt, extra_env=env, role="task-manager")

    def tm_edit(self, path, extra=None):
        env = {"CLAUDE_PROJECT_DIR": self.wt}
        env.update(extra or {})
        return self.hook({"hook_event_name": "PreToolUse", "tool_name": "Edit", "tool_input": {"file_path": path},
                          "tool_use_id": self.tid()}, cwd=self.wt, extra_env=env, role="task-manager")

    def test_rm_through_a_substitution(self):
        self.assertBlocked(self.tm('rm "$(git rev-parse --git-dir)/agent_hub"'), "unresolved")

    def test_rm_by_path(self):
        self.assertBlocked(self.tm("rm %s/agent_hub" % self.gd), "marker")

    def test_edit_of_the_marker(self):
        self.assertBlocked(self.tm_edit(os.path.join(self.gd, "agent_hub")), "marker")

    def test_the_hub_manager_never_removes_it_either(self):
        self.assertBlocked(self.bsh("rm %s/agent_hub" % self.gd), "marker")

    def test_edit_of_the_hub_conf(self):
        self.assertBlocked(self.tm_edit(os.path.join(self.hub, "agent_repo.conf")), "hub")

    def test_sed_in_place_of_the_hub_conf(self):
        self.assertBlocked(self.tm("sed -i s/mgd/x/ %s/agent_repo.conf" % self.hub), "hub")

    def test_edit_of_a_managed_conf_of_the_hub(self):
        self.assertBlocked(self.tm_edit(os.path.join(self.hub, "managed", "mgd.conf")), "hub")

    def test_ap_hub_only_session_is_refused_too(self):
        r = self.pre_bash("echo x >> %s/agent_repo.conf" % self.hub, cwd=self.repo.base,
                          extra_env={"CLAUDE_PROJECT_DIR": self.repo.base, "AP_HUB": self.hub})
        self.assertBlocked(r, "hub")

    def test_the_hub_manager_may_edit_its_conf(self):
        r = self.hook({"hook_event_name": "PreToolUse", "tool_name": "Edit",
                       "tool_input": {"file_path": os.path.join(self.hub, "agent_repo.conf")},
                       "tool_use_id": self.tid()}, cwd=self.hub, extra_env=self.env)
        self.assertAllowed(r)

    def terminal(self, command_text):
        cmd = 'orca terminal create --worktree path:%s --title "fix-x Task Manager" --command "%s"' % (self.wt, command_text)
        return self.pre_bash(cmd, cwd=self.hub, extra_env=self.env)

    def test_terminal_into_a_marked_worktree_needs_ap_hub(self):
        self.assertBlocked(self.terminal("AGENT_ROLE=task-manager claude"), "AP_HUB")

    def test_terminal_with_ap_hub_is_allowed(self):
        self.assertAllowed(self.terminal("AGENT_ROLE=task-manager AP_HUB=%s claude" % self.hub))


class TestPushToAManagedRepoFromElsewhere(BashCase):
    """A push whose remote is a managed repo (path, file:// URL, its origin URL, a remote name for either) is a push from it."""

    def test_by_path(self):
        self.assertBlocked(self.bsh("git push %s hub-fix-x:staging" % self.mgd), "push")

    def test_by_file_url(self):
        self.assertBlocked(self.bsh("git push file://%s hub-fix-x:staging" % self.mgd), "push")

    def test_by_origin_url(self):
        git(self.mgd, "remote", "add", "origin", "https://example.invalid/o/mgd.git")
        self.assertBlocked(self.bsh("git push https://example.invalid/o/mgd.git hub-fix-x:staging"), "push")

    def test_by_a_remote_name(self):
        git(self.hub, "remote", "add", "mg", self.mgd)
        self.assertBlocked(self.bsh("git push mg hub-fix-x:staging"), "push")

    def test_a_hub_destination_is_allowed(self):
        self.assertAllowed(self.bsh("git push %s hub-fix-x:hub-fix-x" % self.mgd))

    def test_another_repo_is_not_this_guard(self):
        other = os.path.join(self.repo.base, "elsewhere")
        os.mkdir(other)
        self.assertAllowed(self.bsh("git push %s main:main" % other))


class TestFetchRefspec(BashCase):
    def test_a_non_hub_local_destination_is_refused(self):
        self.assertBlocked(self.bsh("git -C %s fetch . hub-fix-x:feature" % self.wt), "fetch")
        self.assertBlocked(self.bsh("git -C %s fetch origin +main:main" % self.wt), "fetch")

    def test_hub_and_remote_tracking_destinations_are_allowed(self):
        self.assertAllowed(self.bsh("git -C %s fetch . hub-fix-x:hub-copy" % self.wt))
        self.assertAllowed(self.bsh("git -C %s fetch origin" % self.wt))
        self.assertAllowed(self.bsh("git -C %s fetch origin main:refs/remotes/origin/main" % self.wt))
        self.assertAllowed(self.bsh("git -C %s fetch origin main" % self.wt))


# ------------------------------------------------------------------ round 4: cd through variables, safe unresolved forms

class TestCdThroughVariables(BashCase):
    """MF-E: the folder of a cd is expanded like every other path; an unresolved one fails closed for git writes and promote."""

    def home(self):
        return {"HUB_TEST_BASE": self.repo.base}

    def test_same_command_variable(self):
        self.assertBlocked(self.bsh("M=%s; cd $M && git commit -am x" % self.mgd), "main checkout")

    def test_home_variable(self):
        self.assertBlocked(self.bsh("cd $HUB_TEST_BASE/mgd && git commit -am x", extra_env=self.home()), "main checkout")

    def test_unresolved_variable(self):
        self.assertBlocked(self.bsh("cd $NOPE_CD_VAR && git commit -am x"), "unresolved")

    def test_for_loop_cd(self):
        self.assertBlocked(self.bsh("for d in %s; do cd $d && git commit -am x; done" % self.mgd), "unresolved")

    def test_bash_c_with_its_own_assignment(self):
        self.assertBlocked(self.bsh("bash -c 'M=%s; cd $M && git commit -am x'" % self.mgd), "main checkout")

    def test_cd_through_a_substitution(self):
        self.assertBlocked(self.bsh('cd "$(pwd)/.." && git commit -am x'), "unresolved")

    def test_promote_after_a_cd_through_a_variable(self):
        self.assertBlocked(self.bsh("cd $HUB_TEST_BASE/mgd && agent-promote.sh --sync", extra_env=self.home()),
                           "never promotes or merges")

    def test_promote_after_an_unresolved_cd(self):
        self.assertBlocked(self.bsh("cd $NOPE_CD_VAR && agent-promote.sh --sync"), "never promotes or merges")

    def test_read_only_git_after_an_unresolved_cd_is_allowed(self):
        self.assertAllowed(self.bsh("cd $NOPE_CD_VAR && git status"))

    def test_the_hub_itself_through_a_variable_is_allowed(self):
        self.assertAllowed(self.bsh("H=%s; cd $H && git status" % self.hub))


class TestSafeUnresolvedForms(BashCase):
    """MF-F: ${VAR:-word}, a mktemp variable, a relative-glob loop variable and an unset $TMPDIR are safe targets."""

    def work(self, command):
        return self.bsh(command, cwd=self.wt)

    def test_default_word(self):
        self.assertAllowed(self.work("npm test > ${TMPDIR:-/tmp}/log 2>&1"))

    def test_mktemp_variable(self):
        self.assertAllowed(self.work('f=$(mktemp) && jq . a.json > "$f" && mv "$f" a.json'))

    def test_glob_loop_variable(self):
        self.assertAllowed(self.work('for f in *.py; do sed -i "" s/a/b/ "$f"; done'))

    def test_a_loop_over_other_folders_stays_closed(self):
        self.assertBlocked(self.work("for f in %s/*; do echo x > $f/a.txt; done" % self.mgd), "unresolved")

    def test_everything_else_unresolved_stays_closed(self):
        self.assertBlocked(self.work("echo x > $NO_SUCH_VAR_X/a.txt"), "unresolved")
        self.assertBlocked(self.work("echo x > ${NO_SUCH_VAR_X}/a.txt"), "unresolved")

    def test_default_word_that_is_a_managed_folder_is_still_checked(self):
        self.assertBlocked(self.work("echo x > ${NO_SUCH_VAR_X:-%s}/a.txt" % self.mgd), "main checkout")

    def test_unset_tmpdir_is_a_temp_dir(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("agent_guard__r4", os.path.join(self.repo.plugin_bin, "agent_guard.py"))
        mod = importlib.util.module_from_spec(spec)
        sys.path.insert(0, self.repo.plugin_bin)
        spec.loader.exec_module(mod)
        env = {k: v for k, v in os.environ.items() if k != "TMPDIR"}
        env["CLAUDE_PROJECT_DIR"] = self.hub
        from unittest import mock
        payload = {"tool_name": "Bash", "cwd": self.wt, "tool_input": {"command": "npm test > $TMPDIR/log"}}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertIsNone(mod.hub_write_block(payload))


class TestFindAndRmTamper(BashCase):
    """A marked session cannot delete the marker, a managed git dir or the hub through find, rm or mv."""

    def setUp(self):
        super().setUp()
        r = self.repo.run("agent-file.sh", "hub", "mark", self.wt, cwd=self.hub)
        self.assertEqual(r.returncode, 0, r.stderr)

    def tm(self, command, cwd=None):
        return self.pre_bash(command, cwd=cwd or self.wt, extra_env={"CLAUDE_PROJECT_DIR": self.wt},
                             role="task-manager")

    def test_find_delete_in_the_managed_git_dir(self):
        self.assertBlocked(self.tm("find %s/.git -name agent_hub -delete" % self.mgd), "hub")

    def test_find_exec_rm_over_the_managed_repo(self):
        self.assertBlocked(self.tm("find %s -name agent_hub -exec rm {} +" % self.mgd), "hub")

    def test_find_delete_from_an_ancestor_folder(self):
        self.assertBlocked(self.tm("find %s -name agent_hub -delete" % self.repo.base), "hub")

    def test_find_delete_in_the_own_worktree_is_allowed(self):
        self.assertAllowed(self.tm("find . -name '*.pyc' -delete"))

    def test_find_without_delete_is_allowed(self):
        self.assertAllowed(self.tm("find %s -name agent_hub" % self.mgd))

    def test_rm_of_the_hub_folder(self):
        self.assertBlocked(self.tm("rm -rf %s" % self.hub), "hub")

    def test_mv_of_the_hub_folder(self):
        self.assertBlocked(self.tm("mv %s %s-old" % (self.hub, self.hub)), "hub")

    def test_rm_of_the_hub_conf(self):
        self.assertBlocked(self.tm("rm %s/agent_repo.conf" % self.hub), "hub")

    def test_rm_of_a_file_in_the_own_worktree_is_allowed(self):
        self.assertAllowed(self.tm("rm -f %s/a.txt" % self.wt))


# ------------------------------------------------------------------ round 5: ${NAME:?}, pushd, mv into the hub

class TestRequiredVariableForm(BashCase):
    """${NAME:?} and ${NAME:?msg} resolve to the same-command variable or the environment, else fail closed: the form
    the base rm guard asks for must not be refused by the hub guard."""

    def work(self, command):
        return self.bsh(command, cwd=self.wt)

    def test_rm_with_the_required_form_in_the_own_worktree(self):
        self.assertAllowed(self.work('OUT=build; rm -rf "${OUT:?}/cache"'))

    def test_the_message_form(self):
        self.assertAllowed(self.work('OUT=build; rm -rf "${OUT:?out is not set}/cache"'))

    def test_mkdir_with_the_variable_set(self):
        self.assertAllowed(self.work('D=build; mkdir -p "${D:?}"'))

    def test_a_managed_folder_through_the_required_form_is_checked(self):
        self.assertBlocked(self.work('M=%s; echo x > "${M:?}/a"' % self.mgd), "main checkout")

    def test_an_unset_variable_fails_closed(self):
        self.assertBlocked(self.work('rm -rf "${NOPE_REQ_VAR:?}/x"'), "unresolved")

    def test_the_environment_value_is_used(self):
        r = self.bsh('echo x > "${HUB_REQ_BASE:?}/a"', cwd=self.wt, extra_env={"HUB_REQ_BASE": self.mgd})
        self.assertBlocked(r, "main checkout")


class TestPushd(BashCase):
    def test_pushd_into_the_main_checkout_then_a_git_write(self):
        self.assertBlocked(self.bsh("pushd %s && git commit -am x" % self.mgd), "main checkout")

    def test_pushd_through_an_unresolved_variable(self):
        self.assertBlocked(self.bsh("pushd $NOPE_PUSHD_VAR && git commit -am x"), "unresolved")

    def test_pushd_then_a_write_target(self):
        self.assertBlocked(self.bsh("pushd %s && echo x > a.txt" % self.mgd), "main checkout")

    def test_pushd_then_promote(self):
        self.assertBlocked(self.bsh("pushd %s && agent-promote.sh --sync" % self.mgd), "never promotes or merges")

    def test_pushd_into_the_hub_worktree_is_allowed(self):
        self.assertAllowed(self.bsh("pushd %s && git commit -am x" % self.wt))


class TestMvIntoTheHub(BashCase):
    def marked(self, command):
        r = self.repo.run("agent-file.sh", "hub", "mark", self.wt, cwd=self.hub)
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.pre_bash(command, cwd=self.wt, extra_env={"CLAUDE_PROJECT_DIR": self.wt}, role="task-manager")

    def test_a_file_moved_into_the_hub_folder_is_not_a_move_of_the_hub(self):
        self.assertAllowed(self.marked("mv a.txt %s" % self.hub))
        self.assertAllowed(self.marked("mv -t %s a.txt" % self.hub))

    def test_the_hub_folder_as_a_source_is_still_refused(self):
        r = self.marked("mv %s %s-old" % (self.hub, self.hub))
        self.assertBlocked(r, "hub folder")

    def test_the_hub_conf_as_a_source_is_still_refused(self):
        self.assertBlocked(self.marked("mv %s/agent_repo.conf x.conf" % self.hub), "hub")


# ------------------------------------------------------------------ round 6: popd and cd - move the base back

class TestDirectoryStack(BashCase):
    """pushd / popd / cd - keep a directory stack; an unknown earlier folder fails closed in a hub session."""

    def test_pushd_popd_then_a_git_write_from_the_main_checkout(self):
        self.assertBlocked(self.bsh("pushd /tmp; popd; git merge foo", cwd=self.mgd), "main checkout")

    def test_pushd_popd_then_a_redirect_from_the_main_checkout(self):
        self.assertBlocked(self.bsh("pushd /tmp && popd && echo x > a.txt", cwd=self.mgd), "main checkout")

    def test_cd_then_cd_dash_from_the_main_checkout(self):
        self.assertBlocked(self.bsh("cd /tmp; cd -; echo x > a.txt", cwd=self.mgd), "main checkout")

    def test_nested_pushd_popd(self):
        self.assertBlocked(self.bsh("pushd /tmp; pushd /var; popd; popd; echo x > a.txt", cwd=self.mgd),
                           "main checkout")

    def test_popd_returns_to_the_folder_before_the_pushd(self):
        self.assertBlocked(self.bsh("cd %s; pushd /tmp; popd; echo x > a.txt" % self.mgd, cwd=self.hub), "main checkout")

    def test_in_the_own_worktree_all_of_it_is_allowed(self):
        self.assertAllowed(self.bsh("pushd /tmp; popd; echo x > a.txt", cwd=self.wt))
        self.assertAllowed(self.bsh("cd /tmp; cd -; git commit -am x", cwd=self.wt))

    def test_popd_with_no_pushd_is_unresolved(self):
        self.assertBlocked(self.bsh("popd; echo x > a.txt", cwd=self.wt), "unresolved")
        self.assertBlocked(self.bsh("popd && git commit -am x", cwd=self.wt), "unresolved")

    def test_pushd_plus_n_and_pushd_n_are_unresolved(self):
        self.assertBlocked(self.bsh("pushd +1 && git commit -am x", cwd=self.wt), "unresolved")
        self.assertBlocked(self.bsh("pushd -n /tmp; git commit -am x", cwd=self.wt), "unresolved")

    def test_cd_dash_with_no_earlier_cd_is_unresolved(self):
        self.assertBlocked(self.bsh("cd - && git commit -am x", cwd=self.wt), "unresolved")

    def test_promote_after_an_unknown_base(self):
        self.assertBlocked(self.bsh("popd; agent-promote.sh --sync", cwd=self.wt), "never promotes or merges")

    def test_read_only_git_after_an_unknown_base_is_allowed(self):
        self.assertAllowed(self.bsh("popd; git status", cwd=self.wt))

    def test_outside_a_hub_the_base_is_not_a_question(self):
        self.assertAllowed(self.bsh("pushd /tmp; popd; echo x > a.txt", cwd=self.mgd, env=False))


class TestWriteTargetsOutsideAHub(BashCase):
    """bash_write_targets keeps today's reading when the earlier folder is unknown (the cwd), and follows the stack."""

    def targets(self, command, **kw):
        from test_agent_child_repo import load
        mod = load(self.repo.plugin_bin, "agent_guard")
        return mod.bash_write_targets(command, **kw)

    def test_popd_returns_to_the_start(self):
        self.assertEqual(self.targets("pushd /tmp/zz; popd; echo > x"), ["x"])

    def test_inside_the_pushd(self):
        self.assertEqual(self.targets("pushd /tmp/zz; echo > x"), ["/tmp/zz/x"])

    def test_cd_dash_returns(self):
        self.assertEqual(self.targets("cd /tmp/zz; cd -; echo > x"), ["x"])

    def test_unknown_folder_is_the_cwd_outside_a_hub(self):
        self.assertEqual(self.targets("popd; echo > x"), ["x"])
        self.assertEqual(self.targets("cd -; echo > x"), ["x"])
        self.assertEqual(self.targets("pushd +1; echo > x"), ["x"])

    def test_unknown_folder_is_unresolved_in_a_hub(self):
        self.assertEqual(self.targets("popd; echo > x", strict=True), ["$UNKNOWN_DIR/x"])


# ------------------------------------------------------------------ round 7: a subshell gives the base back

class TestSubshellBase(BashCase):
    """(...) and $(...) restore the folder, the stack and the previous folder at the closing parenthesis."""

    def test_cd_in_a_subshell_then_a_git_write(self):
        self.assertBlocked(self.bsh("(cd %s); git commit -am x" % self.wt, cwd=self.mgd), "main checkout")

    def test_cd_in_a_subshell_then_a_redirect(self):
        self.assertBlocked(self.bsh("(cd %s); echo x > a.txt" % self.wt, cwd=self.mgd), "main checkout")

    def test_subshell_and_then_a_merge(self):
        self.assertBlocked(self.bsh("(cd %s && make) && git merge foo" % self.wt, cwd=self.mgd), "main checkout")

    def test_the_npm_test_form(self):
        self.assertBlocked(self.bsh("(cd %s && npm test); git add -A && git commit -m x" % self.wt, cwd=self.mgd),
                           "main checkout")

    def test_pushd_in_a_subshell(self):
        self.assertBlocked(self.bsh("( pushd %s ); git commit -am x" % self.wt, cwd=self.mgd), "main checkout")

    def test_command_substitution_gives_the_base_back(self):
        self.assertBlocked(self.bsh("echo $(cd /tmp && pwd); echo x > a.txt", cwd=self.mgd), "main checkout")

    def test_inside_the_subshell_the_cd_still_counts(self):
        self.assertBlocked(self.bsh("(cd %s && git commit -am x)" % self.mgd, cwd=self.wt), "main checkout")

    def test_in_the_own_worktree_it_is_allowed(self):
        self.assertAllowed(self.bsh("(cd sub && make); git commit -am x", cwd=self.wt))

    def test_dirs_c_makes_the_stack_unknown(self):
        self.assertBlocked(self.bsh("pushd /tmp; dirs -c; popd; echo x > a.txt", cwd=self.wt), "unresolved")


class TestSubshellTargetsOutsideAHub(BashCase):
    def targets(self, command, **kw):
        from test_agent_child_repo import load
        return load(self.repo.plugin_bin, "agent_guard").bash_write_targets(command, **kw)

    def test_the_base_comes_back_after_the_parenthesis(self):
        self.assertEqual(self.targets("(cd /tmp/zz && echo > x); echo > y"), ["/tmp/zz/x", "y"])

    def test_without_a_subshell_it_stays(self):
        self.assertEqual(self.targets("cd /tmp/zz && echo > x; echo > y"), ["/tmp/zz/x", "/tmp/zz/y"])


if __name__ == "__main__":
    unittest.main()
