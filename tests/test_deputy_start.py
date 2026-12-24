"""deputy-start: `agent-file.sh deputy-start "<task>" [--base <ref>]` is the deputy's first command
(agents/fast-lane-deputy.md). Nothing in the plugin reads the empty `<task>: start` commit; the harness removes a
worktree with no change, so the commit keeps it. A real deputy skipped it (full-flow row D3), so a script makes it.
Also the brief's base line wins: a harness worktree that sits on main (an ancestor of the base, no own commit, clean)
is moved to the base by a fast-forward; one that holds own commits and lacks the base, or whose untracked files the
move would overwrite, is reported, never moved. The main checkout is refused. The start commit is searched in
<base>..HEAD when a base is given."""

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
        git(self.dir, "push", "-q", "origin", "HEAD:main")
        # the working branch is one commit ahead of main
        git(self.dir, "switch", "-q", "-c", "work")
        git(self.dir, "commit", "-q", "--allow-empty", "-m", "work tip")
        git(self.dir, "push", "-q", "origin", "work")
        git(self.dir, "fetch", "-q", "origin")
        # the deputy's own linked worktree
        self.wt = self.dir + "-wt"
        git(self.dir, "worktree", "add", "-q", "-b", "deputy", self.wt, "origin/work")

    def deputy_branch(self, start):
        git(self.wt, "switch", "-q", "-C", "deputy", start)

    def subjects(self, rng):
        return git(self.wt, "log", "--format=%s", rng).split("\n")[:-1]

    def ds(self, *args, **kw):
        return self.af("deputy-start", "calc-sub", *args, cwd=kw.pop("cwd", self.wt), **kw)

    def test_missing_start_commit_is_added(self):
        self.deputy_branch("origin/work")
        git(self.wt, "commit", "-q", "--allow-empty", "-m", "the work")
        r = self.ds("--base", "origin/work")
        self.assertIn("START COMMIT calc-sub: added", r.stdout)
        self.assertEqual(self.subjects("origin/work..HEAD"), ["calc-sub: start", "the work"])

    def test_present_start_commit_is_unchanged(self):
        self.deputy_branch("origin/work")
        git(self.wt, "commit", "-q", "--allow-empty", "-m", "calc-sub: start")
        before = git(self.wt, "rev-parse", "HEAD")
        r = self.ds("--base", "origin/work")
        self.assertIn("START COMMIT calc-sub: present", r.stdout)
        self.assertEqual(git(self.wt, "rev-parse", "HEAD"), before)

    def test_worktree_on_main_moves_to_the_base(self):
        self.deputy_branch("origin/main")
        r = self.ds("--base", "origin/work")
        self.assertIn("BASE calc-sub: moved to origin/work", r.stdout)
        self.assertEqual(git(self.wt, "rev-parse", "HEAD~1"), git(self.wt, "rev-parse", "origin/work"))
        self.assertEqual(self.subjects("origin/work..HEAD"), ["calc-sub: start"])

    def test_own_commits_without_the_base_are_reported_not_moved(self):
        self.deputy_branch("origin/main")
        git(self.wt, "commit", "-q", "--allow-empty", "-m", "the work")
        r = self.ds("--base", "origin/work")
        self.assertIn("BASE MISSING calc-sub", r.stdout)
        self.assertEqual(self.subjects("origin/main..HEAD"), ["calc-sub: start", "the work"])

    def test_no_base_given_only_the_commit(self):
        self.deputy_branch("origin/work")
        r = self.ds()
        self.assertIn("START COMMIT calc-sub: added", r.stdout)

    def test_unknown_base_is_refused(self):
        self.deputy_branch("origin/work")
        r = self.ds("--base", "origin/nope", ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no such base", r.stderr)

    def test_untracked_file_at_a_path_the_base_tracks_is_kept(self):
        git(self.dir, "switch", "-q", "-c", "tmp")
        with open(os.path.join(self.dir, "f.txt"), "w") as fh:
            fh.write("BASE-VERSION")
        git(self.dir, "add", "f.txt")
        git(self.dir, "commit", "-q", "-m", "base adds f.txt")
        git(self.dir, "push", "-q", "origin", "tmp:work2")
        git(self.dir, "fetch", "-q", "origin")
        self.deputy_branch("origin/main")
        mine = os.path.join(self.wt, "f.txt")
        with open(mine, "w") as fh:
            fh.write("MY-UNTRACKED-WORK")
        before = git(self.wt, "rev-parse", "HEAD").strip()
        r = self.ds("--base", "origin/work2")
        self.assertIn("BASE MISSING calc-sub", r.stdout)
        self.assertNotIn("moved", r.stdout)
        with open(mine) as fh:
            self.assertEqual(fh.read(), "MY-UNTRACKED-WORK")
        self.assertEqual(git(self.wt, "rev-parse", "HEAD~1").strip(), before)

    def test_main_checkout_is_refused(self):
        r = self.ds(ok=False, cwd=self.dir)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("main checkout", r.stderr)

    def test_start_commit_already_in_the_base_is_not_present(self):
        # an old "calc-sub: start" that the base also holds is not this branch's own
        self.deputy_branch("origin/main")
        git(self.wt, "commit", "-q", "--allow-empty", "-m", "calc-sub: start")
        git(self.wt, "push", "-q", "origin", "HEAD:old")
        git(self.wt, "commit", "-q", "--allow-empty", "-m", "base moves on")
        git(self.wt, "push", "-q", "origin", "HEAD:newbase")
        git(self.wt, "fetch", "-q", "origin")
        self.deputy_branch("origin/old")
        git(self.wt, "commit", "-q", "--allow-empty", "-m", "the work")
        r = self.ds("--base", "origin/newbase")
        self.assertIn("BASE MISSING calc-sub", r.stdout)
        self.assertIn("START COMMIT calc-sub: added", r.stdout)


if __name__ == "__main__":
    unittest.main()
