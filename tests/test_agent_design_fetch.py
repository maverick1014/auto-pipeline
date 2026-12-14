"""Tests of `agent-file.sh design fetch`: the design-lane hand-over to a task manager's machine (fetch the pushed
task branch there, clear a leftover local branch, print the `orca worktree create` line).

A fake orca (the "machine" is this computer) and a local git origin; no real orca, no real machine.
"""

import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import test_agent_checks as T  # noqa: E402


def git(cwd, *args):
    r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(args),
                       cwd=cwd, capture_output=True, text=True)
    assert r.returncode == 0, (args, r.stdout, r.stderr)
    return r.stdout.strip()


class TestDesignFetch(T.Case):

    def setUp(self):
        super().setUp()
        b = self.repo.base
        self.fake = os.path.join(b, "fake_orca")
        os.makedirs(self.fake)
        with open(os.path.join(self.fake, "orca"), "w") as fh:
            fh.write(T.FAKE_ORCA)
        os.chmod(os.path.join(self.fake, "orca"), 0o755)
        self.env = {"PATH": self.fake + os.pathsep + os.environ["PATH"], "FAKE_ORCA_DIR": self.fake,
                    "AGENT_PULL_WAIT_S": "20"}
        self.origin = os.path.join(b, "origin.git")
        seed = os.path.join(b, "seed")
        os.makedirs(self.origin)
        os.makedirs(seed)
        git(self.origin, "init", "-q", "--bare", "-b", "main")
        git(seed, "init", "-q", "-b", "main")
        git(seed, "commit", "-q", "--allow-empty", "-m", "base")
        git(seed, "remote", "add", "origin", self.origin)
        git(seed, "push", "-q", "origin", "main")
        self.seed = seed
        self.machine = os.path.join(b, "machine repo")
        git(b, "clone", "-q", self.origin, self.machine)

    def push_task(self, name="t"):
        git(self.seed, "switch", "-q", "-c", name)
        git(self.seed, "commit", "-q", "--allow-empty", "-m", "design")
        git(self.seed, "push", "-q", "origin", name)

    def branches(self):
        return git(self.machine, "branch", "--format=%(refname:short)").split()

    def fetch(self, remote=False, task="t"):
        args = ["design", "fetch", task, "--dir", self.machine]
        if remote:
            args += ["--environment", "pc2"]
        return self.af(*args, env=self.env)

    def one_line_refusal(self, r, words):
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
        self.assertIn(words, r.stderr)
        self.assertEqual(r.stdout.strip(), "")

    def test_branch_only_on_origin_is_fetched_and_the_create_line_printed(self):
        self.push_task()
        r = self.fetch()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(git(self.machine, "rev-parse", "origin/t"), git(self.seed, "rev-parse", "t"))
        self.assertNotIn("t", self.branches())
        last = r.stdout.strip().splitlines()[-1]
        self.assertEqual(last, "orca worktree create --name t --branch t --repo 'path:%s' --base-branch origin/t "
                               "--no-parent --json" % self.machine)

    def test_the_same_through_orca_on_another_machine(self):
        self.push_task()
        r = self.fetch(remote=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(git(self.machine, "rev-parse", "origin/t"), git(self.seed, "rev-parse", "t"))
        last = r.stdout.strip().splitlines()[-1]
        self.assertTrue(last.startswith("orca worktree create --environment pc2 --name t --branch t "), last)
        calls = open(os.path.join(self.fake, "log")).read()
        self.assertIn("terminal close", calls)

    def test_a_leftover_local_branch_equal_to_origin_is_deleted(self):
        self.push_task()
        git(self.machine, "fetch", "-q", "origin")
        for remote in (False, True):
            git(self.machine, "branch", "t", "origin/t")
            r = self.fetch(remote=remote)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertNotIn("t", self.branches())
            self.assertIn("local branch t deleted", r.stdout)

    def test_a_leftover_local_branch_behind_origin_is_deleted(self):
        self.push_task()
        git(self.machine, "fetch", "-q", "origin")
        git(self.machine, "branch", "t", "origin/main")
        r = self.fetch()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("t", self.branches())

    def test_a_local_branch_with_commits_not_on_origin_is_refused(self):
        self.push_task()
        git(self.machine, "fetch", "-q", "origin")
        git(self.machine, "branch", "t", "origin/t")
        git(self.machine, "switch", "-q", "t")
        git(self.machine, "commit", "-q", "--allow-empty", "-m", "mine")
        git(self.machine, "switch", "-q", "main")
        before = git(self.machine, "rev-parse", "t")
        for remote in (False, True):
            self.one_line_refusal(self.fetch(remote=remote), "commits not on origin/t")
            self.assertEqual(git(self.machine, "rev-parse", "t"), before)

    def test_a_local_branch_checked_out_in_a_worktree_is_refused(self):
        self.push_task()
        git(self.machine, "fetch", "-q", "origin")
        git(self.machine, "branch", "t", "origin/t")
        wt = os.path.join(self.repo.base, "wt")
        git(self.machine, "worktree", "add", "-q", wt, "t")
        self.one_line_refusal(self.fetch(), "checked out")
        self.assertIn("t", self.branches())

    def test_origin_without_the_task_branch_is_refused(self):
        for remote in (False, True):
            self.one_line_refusal(self.fetch(remote=remote), "origin has no branch t")

    def test_a_tag_named_like_the_task_does_not_hide_unpushed_work(self):
        self.push_task()
        git(self.machine, "fetch", "-q", "origin")
        git(self.machine, "branch", "t", "origin/t")
        git(self.machine, "tag", "t", "origin/t")
        git(self.machine, "switch", "-q", "t")
        git(self.machine, "commit", "-q", "--allow-empty", "-m", "mine")
        git(self.machine, "switch", "-q", "main")
        before = git(self.machine, "rev-parse", "refs/heads/t")
        for remote in (False, True):
            self.one_line_refusal(self.fetch(remote=remote), "commits not on origin/t")
            self.assertEqual(git(self.machine, "rev-parse", "refs/heads/t"), before)

    def test_the_script_answers_the_same_under_zsh(self):
        import shutil
        if not shutil.which("zsh"):
            self.skipTest("zsh is not installed")
        import agent_checks
        self.push_task()
        script = agent_checks.design_fetch_script("t", self.machine, "ab12")
        for shell in (["sh", "-c"], ["zsh", "-f", "-c"]):
            r = subprocess.run(shell + [script], capture_output=True, text=True)
            self.assertEqual(r.stdout.strip(), "DFab12 FETCHED", (shell, r.stdout, r.stderr))
        git(self.machine, "branch", "t", "origin/t")
        r = subprocess.run(["zsh", "-f", "-c", script], capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "DFab12 DELETED", r.stdout + r.stderr)

    def test_bad_arguments(self):
        r = self.af("design", "fetch", "bad name!", "--dir", self.machine, env=self.env)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        r = self.af("design", "fetch", "t", "--dir", self.machine, "--environment", "nope", env=self.env)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)


if __name__ == "__main__":
    unittest.main()
