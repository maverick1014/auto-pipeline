"""deputy-start: `agent-file.sh deputy-start "<task>" [--base <ref>]` is the deputy's first command
(agents/fast-lane-deputy.md). Nothing in the plugin reads the empty `<task>: start` commit; the harness removes a
worktree with no change, so the commit keeps it. A real deputy skipped it (full-flow row D3), so a script makes it.
Also the brief's base line wins: a harness worktree that sits on main (an ancestor of the base, no own commit, clean)
is moved to the base; one that holds own commits and lacks the base is reported, never moved."""

import os
import subprocess
import unittest

from test_agent_files import FilesCase, git


class DeputyStartCase(FilesCase):
    def setUp(self):
        super().setUp()
        self.origin = self.dir + "-origin.git"
        subprocess.run(["git", "init", "-q", "--bare", self.origin], check=True)
        git(self.dir, "remote", "add", "origin", self.origin)
        self.main = git(self.dir, "rev-parse", "--abbrev-ref", "HEAD").strip()
        git(self.dir, "push", "-q", "origin", "HEAD:main")
        # the working branch is one commit ahead of main
        git(self.dir, "switch", "-q", "-c", "work")
        git(self.dir, "commit", "-q", "--allow-empty", "-m", "work tip")
        git(self.dir, "push", "-q", "origin", "work")
        git(self.dir, "fetch", "-q", "origin")

    def deputy_branch(self, start):
        git(self.dir, "switch", "-q", "-C", "deputy", start)

    def subjects(self, rng):
        return git(self.dir, "log", "--format=%s", rng).split("\n")[:-1]

    def test_missing_start_commit_is_added(self):
        self.deputy_branch("origin/work")
        git(self.dir, "commit", "-q", "--allow-empty", "-m", "the work")
        r = self.af("deputy-start", "calc-sub", "--base", "origin/work")
        self.assertIn("START COMMIT calc-sub: added", r.stdout)
        self.assertEqual(self.subjects("origin/work..HEAD"), ["calc-sub: start", "the work"])

    def test_present_start_commit_is_unchanged(self):
        self.deputy_branch("origin/work")
        git(self.dir, "commit", "-q", "--allow-empty", "-m", "calc-sub: start")
        before = git(self.dir, "rev-parse", "HEAD")
        r = self.af("deputy-start", "calc-sub", "--base", "origin/work")
        self.assertIn("START COMMIT calc-sub: present", r.stdout)
        self.assertEqual(git(self.dir, "rev-parse", "HEAD"), before)

    def test_worktree_on_main_moves_to_the_base(self):
        self.deputy_branch("origin/main")
        r = self.af("deputy-start", "calc-sub", "--base", "origin/work")
        self.assertIn("BASE calc-sub: moved to origin/work", r.stdout)
        self.assertEqual(git(self.dir, "rev-parse", "HEAD~1"), git(self.dir, "rev-parse", "origin/work"))
        self.assertEqual(self.subjects("origin/work..HEAD"), ["calc-sub: start"])

    def test_own_commits_without_the_base_are_reported_not_moved(self):
        self.deputy_branch("origin/main")
        git(self.dir, "commit", "-q", "--allow-empty", "-m", "the work")
        r = self.af("deputy-start", "calc-sub", "--base", "origin/work")
        self.assertIn("BASE MISSING calc-sub", r.stdout)
        self.assertEqual(self.subjects("origin/main..HEAD"), ["calc-sub: start", "the work"])

    def test_no_base_given_only_the_commit(self):
        self.deputy_branch("origin/work")
        r = self.af("deputy-start", "calc-sub")
        self.assertIn("START COMMIT calc-sub: added", r.stdout)

    def test_unknown_base_is_refused(self):
        self.deputy_branch("origin/work")
        r = self.af("deputy-start", "calc-sub", "--base", "origin/nope", ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no such base", r.stderr)


if __name__ == "__main__":
    unittest.main()
