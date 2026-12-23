"""Tests of hub-repo-mode slice 5 (requirements/hub-repo-mode.md): the end of a hub task.

  end      agent-file.sh hub end "<task>": pushes hub-<task> of the managed repo named by the todo line and opens a PR to
           that repo's prerelease (staging) branch, else its default branch; never merges, the managed checkout is untouched
  refuse   no repo on the line, no branch, a failed push: one line, exit 1
  guard    a hub session never promotes or merges in a managed repo (agent-promote.sh, gh pr merge): one line
"""

import os
import stat
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import test_agent_guard as tg  # noqa: E402
from test_agent_child_repo import git, put_conf  # noqa: E402
from test_agent_hub_seat import HubCase  # noqa: E402


class EndCase(HubCase):
    def setUp(self):
        super().setUp()
        self.remote = os.path.join(self.repo.base, "mgd-origin.git")
        subprocess.run(["git", "init", "-q", "--bare", self.remote], check=True, capture_output=True)
        git(self.mgd, "remote", "add", "origin", self.remote)
        self.base_branch = git(self.mgd, "rev-parse", "--abbrev-ref", "HEAD")
        git(self.mgd, "push", "-q", "origin", self.base_branch)
        self.gh_log = os.path.join(self.repo.base, "gh.log")
        gh = os.path.join(self.repo.base, "fake-gh")
        with open(gh, "w") as fh:
            fh.write('#!/bin/sh\necho "$@" >> "%s"\necho https://example.invalid/pr/7\n' % self.gh_log)
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IXUSR)
        self.gh = gh
        self.run_af("todo", "repo", "fix-x", "mgd")

    def run_af(self, *args):
        return self.repo.run("agent-file.sh", *args, cwd=self.hub, env={"AGENT_HUB_GH": self.gh})

    def end(self, task="fix-x"):
        return self.run_af("hub", "end", task)

    def gh_calls(self):
        try:
            with open(self.gh_log) as fh:
                return fh.read().splitlines()
        except OSError:
            return []


class TestEnd(EndCase):
    def test_pushes_the_hub_branch_and_opens_the_pr(self):
        r = self.end()
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn("hub-fix-x", git(self.mgd, "ls-remote", "--heads", "origin"))
        calls = self.gh_calls()
        self.assertEqual(len(calls), 1)
        self.assertIn("pr create", calls[0])
        self.assertIn("--head hub-fix-x", calls[0])
        self.assertIn("--base %s" % self.base_branch, calls[0])
        self.assertIn("https://example.invalid/pr/7", r.stdout)

    def test_the_base_is_the_prerelease_branch_of_the_managed_repo(self):
        put_conf(self.mgd, "prerelease_branch=staging")
        self.end()
        self.assertIn("--base staging", self.gh_calls()[0])

    def test_nothing_is_merged_and_the_managed_checkout_is_untouched(self):
        head = git(self.mgd, "rev-parse", "HEAD")
        status = git(self.mgd, "status", "--porcelain")
        self.end()
        self.assertEqual(git(self.mgd, "rev-parse", "HEAD"), head)
        self.assertEqual(git(self.mgd, "status", "--porcelain"), status)
        self.assertFalse(any("pr merge" in c for c in self.gh_calls()))
        self.assertEqual(git(self.mgd, "ls-remote", "--heads", "origin", self.base_branch).split()[0], head)

    def test_a_line_without_a_repo_is_refused_in_one_line(self):
        r = self.end("ghost")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len((r.stderr or r.stdout).strip().splitlines()), 1)

    def test_a_task_not_marked_with_a_repo_is_refused(self):
        self.put_todo("fix-x", "plain")
        r = self.end("plain")
        self.assertEqual(r.returncode, 1)
        self.assertIn("repo", r.stderr + r.stdout)
        self.assertEqual(self.gh_calls(), [])

    def test_a_missing_branch_is_refused(self):
        git(self.mgd, "worktree", "remove", "--force", self.wt)
        git(self.mgd, "branch", "-D", "hub-fix-x")
        r = self.end()
        self.assertEqual(r.returncode, 1)
        self.assertIn("hub-fix-x", r.stderr + r.stdout)
        self.assertEqual(self.gh_calls(), [])

    def test_a_failed_push_is_one_line_and_no_pr(self):
        git(self.mgd, "remote", "set-url", "origin", os.path.join(self.repo.base, "nowhere.git"))
        r = self.end()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len((r.stderr or r.stdout).strip().splitlines()), 1)
        self.assertEqual(self.gh_calls(), [])


class TestGuardNoPromoteNoMerge(HubCase):
    def bash(self, command, cwd, env=True):
        return self.pre_bash(command, cwd=cwd, extra_env=self.env if env else None)

    def test_promote_in_a_managed_repo_is_refused(self):
        r = self.bash("agent-promote.sh --task fix-x --branch hub-fix-x", self.mgd)
        self.assertBlocked(r, "never promotes or merges")

    def test_promote_from_a_managed_worktree_is_refused(self):
        r = self.bash("/p/bin/agent-promote.sh --sync", self.wt)
        self.assertBlocked(r, "never promotes or merges")

    def test_gh_pr_merge_in_a_managed_worktree_is_refused(self):
        self.assertBlocked(self.bash("gh pr merge 7 --squash", self.wt), "never promotes or merges")

    def test_gh_pr_create_is_allowed(self):
        self.assertAllowed(self.bash("gh pr create --base main --head hub-fix-x", self.wt))

    def test_the_hub_own_promote_is_allowed(self):
        self.assertAllowed(self.bash("agent-promote.sh --sync", self.hub))

    def test_without_the_hub_nothing_changes(self):
        self.assertAllowed(self.bash("gh pr merge 7 --squash", self.wt, env=False))


class TestGuardMergeForms(HubCase):
    """MF4 (round 2): every spelling of a merge or a promote is refused in a hub session; the hub's own promote stays."""

    def bash(self, command, cwd=None):
        return self.pre_bash(command, cwd=cwd or self.hub, extra_env=self.env)

    def test_gh_pr_merge_with_global_flags(self):
        for cmd in ("gh -R o/r pr merge 7", "gh --repo o/r pr merge 7", "gh --repo=o/r pr merge 7",
                    "gh pr -R o/r merge 7", "gh pr merge --squash 7", "gh pr merge"):
            self.assertBlocked(self.bash(cmd), "never promotes or merges")

    def test_gh_pr_merge_from_the_hub_cwd_too(self):
        self.assertBlocked(self.bash("gh pr merge 7", cwd=self.hub), "never promotes or merges")

    def test_gh_api_merge_endpoints(self):
        self.assertBlocked(self.bash("gh api -X PUT repos/o/r/pulls/7/merge"), "never promotes or merges")
        self.assertBlocked(self.bash("gh api repos/o/r/merges -f base=main -f head=x"), "never promotes or merges")

    def test_other_gh_commands_are_allowed(self):
        self.assertAllowed(self.bash("gh api repos/o/r/pulls"))
        self.assertAllowed(self.bash("gh pr create --base main --head hub-fix-x"))
        self.assertAllowed(self.bash("gh pr view 7"))

    def test_promote_through_a_shell(self):
        for cmd in ("bash /p/bin/agent-promote.sh --sync", "sh /p/bin/agent-promote.sh --sync",
                    "zsh /p/agent-promote.sh --task x --branch y", "bash -c '/p/bin/agent-promote.sh --sync'"):
            self.assertBlocked(self.bash(cmd, cwd=self.mgd), "never promotes or merges")

    def test_the_hub_own_promote_through_a_shell_is_allowed(self):
        self.assertAllowed(self.bash("bash /p/bin/agent-promote.sh --sync", cwd=self.hub))


class TestEndOnePush(EndCase):
    """SF3: hub_end pushes once and reports that push's own stderr."""

    def test_one_push_and_its_stderr_in_the_refusal(self):
        from unittest import mock
        from test_agent_child_repo import load
        git(self.mgd, "remote", "set-url", "origin", os.path.join(self.repo.base, "nowhere.git"))
        c = load(self.repo.plugin_bin, "agent_child")
        calls, real = [], subprocess.run

        def spy(cmd, *a, **k):
            if isinstance(cmd, list) and "push" in cmd:
                calls.append(cmd)
            return real(cmd, *a, **k)
        msg = ""
        with mock.patch.object(c.subprocess, "run", spy):
            try:
                c.hub_end(self.hub, "fix-x")
            except c.Refuse as exc:
                msg = str(exc)
        self.assertEqual(len(calls), 1)
        self.assertIn("fatal", msg)


class TestXargsWrapper(HubCase):
    """MF-D: xargs (and its flags) in front of gh or agent-promote.sh changes nothing."""

    def bash(self, command, cwd=None):
        return self.pre_bash(command, cwd=cwd or self.hub, extra_env=self.env)

    def test_xargs_gh_pr_merge(self):
        for cmd in ("echo 7 | xargs gh pr merge", "echo 7 | xargs -n1 gh pr merge", "echo 7 | xargs -I{} gh pr merge {}",
                    "echo 7 | xargs -0 -r gh -R o/r pr merge", "echo 7 | xargs -P 2 -n 1 gh pr merge --squash"):
            self.assertBlocked(self.bash(cmd), "never promotes or merges")

    def test_xargs_promote(self):
        self.assertBlocked(self.bash("echo x | xargs /p/bin/agent-promote.sh --sync", cwd=self.mgd), "never promotes or merges")
        self.assertBlocked(self.bash("echo x | xargs bash /p/bin/agent-promote.sh --sync", cwd=self.mgd),
                           "never promotes or merges")

    def test_xargs_of_something_else_is_allowed(self):
        self.assertAllowed(self.bash("echo 7 | xargs -n1 echo"))
        self.assertAllowed(self.bash("echo 7 | xargs gh pr view"))


class TestWrappersAndShells(HubCase):
    """Round 4: timeout, nice, nohup, time, stdbuf in front, and an sh -c text behind xargs, are looked through."""

    def bash(self, command, cwd=None):
        return self.pre_bash(command, cwd=cwd or self.hub, extra_env=self.env)

    def test_prefix_wrappers(self):
        for cmd in ("timeout 5 gh pr merge 7", "timeout -s KILL 5 gh pr merge 7", "nice -n 5 gh pr merge 7",
                    "nohup gh pr merge 7", "time gh pr merge 7", "stdbuf -oL gh pr merge 7",
                    "nice timeout 5 gh pr merge 7"):
            self.assertBlocked(self.bash(cmd), "never promotes or merges")

    def test_prefix_wrappers_before_promote(self):
        self.assertBlocked(self.bash("timeout 10 bash /p/bin/agent-promote.sh --sync", cwd=self.mgd),
                           "never promotes or merges")
        self.assertBlocked(self.bash("nohup /p/bin/agent-promote.sh --sync", cwd=self.mgd), "never promotes or merges")

    def test_xargs_with_a_shell_text(self):
        self.assertBlocked(self.bash("echo 7 | xargs sh -c 'gh pr merge $0'"), "never promotes or merges")
        self.assertBlocked(self.bash("echo 7 | xargs -I{} bash -c 'gh pr merge {}'"), "never promotes or merges")

    def test_a_shell_text_with_a_git_write(self):
        self.assertBlocked(self.bash("echo 7 | xargs -n1 sh -c 'git -C %s commit -am x'" % self.mgd), "main checkout")

    def test_harmless_wrapped_commands_are_allowed(self):
        self.assertAllowed(self.bash("timeout 5 echo hi"))
        self.assertAllowed(self.bash("echo 7 | xargs sh -c 'echo $0'"))


if __name__ == "__main__":
    unittest.main()
