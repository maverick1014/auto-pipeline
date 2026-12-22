"""gate-two-repo: one task whose branch (same name) lives in a parent repo AND its child repo, every CHECK line in the
parent's agent_state.txt. Per block the gate takes the newest line whose commit is on the gated branch; a line at the
other repo's commit never hides it. A fail on the branch still wins over an older pass. The brief blocks of the
parent's todo line (EXAMPLES TEST, FLOW CHECK, UI CHECK, REAL DATA COUNT) apply to a child gate only when the child's
own diff plans them (rules/checks.md)."""

import os
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import test_agent_checks as tc  # noqa: E402

BLOCKS = ("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW")


class TwoRepo(tc.GateBase):

    def setUp(self):
        super().setUp()
        self.t0 = time.time() + 30 * 60            # the gate runs 33 minutes from now; every line is dated after the launch and none in the future
        self.child = os.path.join(self.repo.base, "kid")
        child_origin = os.path.join(self.repo.base, "kid-origin.git")
        subprocess.run(["git", "init", "-q", "--bare", child_origin], check=True, capture_output=True)
        os.makedirs(self.child)
        self.git("init", "-q", cwd=self.child)
        self.git("config", "user.email", "t@t.t", cwd=self.child)
        self.git("config", "user.name", "t", cwd=self.child)
        self.write({"app.js": "x()\n"}, self.child)
        self.git("add", "app.js", cwd=self.child)
        self.git("commit", "-q", "-m", "base", cwd=self.child)
        self.git("tag", "base", cwd=self.child)
        self.git("remote", "add", "origin", child_origin, cwd=self.child)
        self.git("checkout", "-q", "-b", "feat", cwd=self.child)
        self.git("push", "-q", "-u", "origin", "feat", cwd=self.child)
        self.commit_push({"app.js": "kid()\n"}, cwd=self.child)
        self.p = self.git("rev-parse", "HEAD").strip()
        self.c = self.git("rev-parse", "HEAD", cwd=self.child).strip()

    def when(self, minutes):
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(self.t0 + 60 * (minutes - 5)))

    def put(self, block, verdict, sha, minutes, who="tm"):
        with open(os.path.join(self.repo.dir, "agent_state.txt"), "a") as fh:
            fh.write("CHECK t %s: %s | by %s | at %s | ok | %s\n" % (block, verdict, who, sha, self.when(minutes)))

    def all_pass(self, sha, minutes):
        for b in BLOCKS:
            self.put(b, "pass", sha, minutes)

    def run_gate(self, dirpath):
        return self.gate(dirpath=dirpath, env={"AGENT_FAKE_NOW": time.strftime("%Y-%m-%d %H:%M", time.localtime(self.t0 + 60 * 3))})

    def passes_gate(self, dirpath):
        r = self.run_gate(dirpath)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines()[-1], "GATE PASS t")

    def blocks_gate(self, dirpath, text):
        r = self.run_gate(dirpath)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(text, r.stdout)
        return r


class TestTwoRepoGate(TwoRepo):

    def test_each_gate_passes_with_its_own_lines_when_the_other_repo_lines_are_newer(self):
        self.all_pass(self.p, 1)
        self.all_pass(self.c, 2)
        self.passes_gate(self.repo.dir)                # the child's lines are the newest: the parent still passes
        self.all_pass(self.p, 3)
        self.passes_gate(self.child)                   # now the parent's: the child still passes

    def test_a_newer_fail_on_the_branch_still_blocks(self):
        self.all_pass(self.p, 1)
        self.put("BUILD", "fail", self.p, 2)
        self.all_pass(self.c, 3)
        self.blocks_gate(self.repo.dir, "BUILD: fail (by tm)")

    def test_the_other_repos_fail_blocks_only_that_repo(self):
        self.all_pass(self.p, 1)
        self.all_pass(self.c, 2)
        self.put("BUILD", "fail", self.c, 3)
        self.passes_gate(self.repo.dir)
        self.blocks_gate(self.child, "BUILD: fail (by tm)")

    def test_an_older_pass_does_not_hide_a_newer_fail_at_a_known_commit_off_the_branch(self):
        self.all_pass(self.p, 1)
        self.git("checkout", "-q", "--detach")
        self.git("commit", "-q", "--allow-empty", "-m", "side")     # a commit of this repo ...
        side = self.git("rev-parse", "HEAD").strip()
        self.git("checkout", "-q", "feat")                          # ... that is not on the branch
        self.put("BUILD", "fail", side, 2)
        self.blocks_gate(self.repo.dir, "BUILD: fail (by tm)")

    def test_a_block_with_only_the_other_repos_line_is_still_refused(self):
        for b in ("DIFF SCAN", "RELATED TESTS", "PR REVIEW"):
            self.put(b, "pass", self.p, 1)
        self.put("BUILD", "pass", self.c, 2)
        self.blocks_gate(self.repo.dir, "BUILD: the pass was at")

    def test_brief_blocks_of_the_parent_line_apply_to_a_child_gate_only_when_its_diff_plans_them(self):
        self.ok("todo", "checks", "t", "EXAMPLES TEST")
        self.all_pass(self.p, 1)
        self.all_pass(self.c, 2)
        self.blocks_gate(self.repo.dir, "EXAMPLES TEST: missing")   # the parent's own gate keeps the brief block
        self.passes_gate(self.child)
        self.assertIn("child repo gate: EXAMPLES TEST", self.run_gate(self.child).stdout)

    def test_a_child_only_task_keeps_every_brief_block(self):
        self.ok("todo", "checks", "t", "EXAMPLES TEST")
        self.git("checkout", "-q", "-b", "kid-only", cwd=self.child)       # the parent has no branch of this name
        self.git("push", "-q", "-u", "origin", "kid-only", cwd=self.child)
        self.all_pass(self.c, 1)
        self.blocks_gate(self.child, "EXAMPLES TEST: missing")


if __name__ == "__main__":
    unittest.main()
