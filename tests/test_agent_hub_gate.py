"""hub-gate (first real hub, a plain folder with a managed repo): `checks gate` and `hub end` on a hub card.

  launches  a reviewer launch the guard recorded in the hub's state dir (<hub>/.auto-pipeline) counts for PR REVIEW
  docs      a docs-only diff of the managed repo is read against the managed repo's staging branch; the evidence form
            "no related test: <why>" is accepted by `check` and by the gate only for a docs-only diff, never for code
  branch    the hub branch of task x is hub-x, of task hub-x it is hub-x too (never hub-hub-x)
"""

import json
import os
import stat
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import ScriptCase, ScriptRepo  # noqa: E402
from test_agent_child_repo import git, put_conf  # noqa: E402


def now():
    return time.strftime("%Y-%m-%d %H:%M")


class HubGate(ScriptCase):
    task = "x"

    @property
    def branch(self):
        return self.task if self.task.startswith("hub-") else "hub-" + self.task

    def setUp(self):
        self.repo = ScriptRepo(init_project=False)
        self.addCleanup(self.repo.cleanup)
        open(self.repo.orca_log, "w").close()
        self.repo.set_panes([])
        self.hub = os.path.join(self.repo.base, "hub")
        self.mgd = os.path.join(self.repo.base, "mgd")
        os.makedirs(self.hub)
        os.makedirs(self.mgd)
        for f in ("agent_todo.txt", "agent_completed.txt", "agent_ideas.txt", "agent_worktree.txt", "agent_state.txt"):
            open(os.path.join(self.hub, f), "w").close()
        put_conf(self.hub, "managed_repos=mgd:%s" % self.mgd)
        self.repo.git_init(self.mgd)
        self.origin = os.path.join(self.repo.base, "mgd-origin.git")
        subprocess.run(["git", "init", "-q", "--bare", self.origin], check=True, capture_output=True)
        git(self.mgd, "remote", "add", "origin", self.origin)
        self.write(self.mgd, {"app.js": "x()\n"})
        put_conf(self.mgd, "prerelease_branch=staging")     # the managed repo's staging branch is not its default branch
        git(self.mgd, "add", "app.js", "agent_repo.conf")
        git(self.mgd, "commit", "-q", "-m", "base")
        git(self.mgd, "branch", "staging")
        git(self.mgd, "push", "-q", "origin", "staging")
        self.default = git(self.mgd, "rev-parse", "--abbrev-ref", "HEAD")
        # the default branch moves on without staging: a base taken from the default branch sees this commit
        self.write(self.mgd, {"other.js": "o()\n"})
        git(self.mgd, "add", "other.js")
        git(self.mgd, "commit", "-q", "-m", "default moves")
        git(self.mgd, "push", "-q", "origin", self.default)
        self.wt = os.path.join(self.repo.base, "wt-%s" % self.task)
        git(self.mgd, "worktree", "add", "-q", "-b", self.branch, self.wt, "staging")
        self.af("todo", "add", self.task, "small", "a task", "10", "--checks", "PR REVIEW")
        self.af("todo", "repo", self.task, "mgd")

    def write(self, folder, files):
        for rel, body in files.items():
            full = os.path.join(folder, rel)
            os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
            with open(full, "w") as fh:
                fh.write(body)

    def af(self, *args, env=None):
        return self.repo.run("agent-file.sh", *args, cwd=self.hub, env=dict(env or {}))

    def change(self, files):
        self.write(self.wt, files)
        git(self.wt, "add", *files)
        git(self.wt, "commit", "-q", "-m", "change")
        git(self.wt, "push", "-q", "-u", "origin", "HEAD:%s" % self.branch)
        return git(self.wt, "rev-parse", "HEAD")

    def launched(self, kinds=("reviewer", "check-deputy")):
        """What the guard writes for the hub manager's launches: the hub's state dir, no git there."""
        d = os.path.join(self.hub, ".auto-pipeline")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "agent_launches.jsonl"), "a") as fh:
            for k in kinds:
                fh.write(json.dumps({"task": self.task, "type": k, "by": "main", "at": now()}) + "\n")

    def line(self, block, sha, evidence="ok", who="rev"):
        with open(os.path.join(self.hub, "agent_state.txt"), "a") as fh:
            fh.write("CHECK %s %s: pass | by %s | at %s | %s | %s\n" % (self.task, block, who, sha, evidence, now()))

    def gate(self, base=None):
        extra = ["--base", base] if base else []
        return self.af("checks", "gate", self.task, "--dir", self.wt, *extra)

    def fake_gh(self):
        gh = os.path.join(self.repo.base, "fake-gh")
        self.gh_log = os.path.join(self.repo.base, "gh.log")
        with open(gh, "w") as fh:
            fh.write('#!/bin/sh\necho "$@" >> "%s"\necho https://example.invalid/pr/7\n' % self.gh_log)
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IXUSR)
        return gh


class TestHubLaunchRecords(HubGate):
    def test_a_reviewer_recorded_in_the_hub_folder_counts(self):
        sha = self.change({"app.js": "y()\n"})
        for b in ("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW"):
            self.line(b, sha)
        self.launched()
        r = self.gate("origin/staging")             # the base is its own test below
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("GATE PASS %s" % self.task, r.stdout)

    def test_no_launch_record_still_refuses(self):
        sha = self.change({"app.js": "y()\n"})
        for b in ("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW"):
            self.line(b, sha)
        r = self.gate("origin/staging")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("PR REVIEW: no reviewer launched by the main manager", r.stdout)


class TestHubDocsOnly(HubGate):
    def test_a_docs_diff_is_read_against_the_staging_branch_and_needs_no_test_lines(self):
        sha = self.change({"docs/a.md": "x\n"})
        self.line("DIFF SCAN", sha)
        self.line("PR REVIEW", sha)
        self.launched()
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("docs-only change", r.stdout)

    def test_the_no_related_test_form_is_accepted_by_check(self):
        sha = self.change({"docs/a.md": "x\n"})
        r = self.af("check", self.task, "RELATED TESTS", "pass", "--by", "x Deputy", "--evidence", "no related test: docs only")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_bare_no_related_test_without_a_reason_is_still_refused(self):
        r = self.af("check", self.task, "RELATED TESTS", "pass", "--by", "x Deputy", "--evidence", "no related test")
        self.assertEqual(r.returncode, 1, r.stdout)

    def test_a_code_diff_does_not_accept_the_form(self):
        sha = self.change({"app.js": "y()\n"})
        for b in ("DIFF SCAN", "BUILD", "PR REVIEW"):
            self.line(b, sha)
        self.line("RELATED TESTS", sha, "no related test: docs only", who="x Deputy")
        self.launched()
        r = self.gate("origin/staging")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("RELATED TESTS: no related test claimed", r.stdout)


    def test_a_docs_diff_accepts_the_form_when_related_tests_are_asked(self):
        self.af("todo", "checks", self.task, "PR REVIEW, RELATED TESTS")
        sha = self.change({"docs/a.md": "x\n"})
        self.line("DIFF SCAN", sha)
        self.line("PR REVIEW", sha)
        self.line("RELATED TESTS", sha, "no related test: docs only", who="x Deputy")
        self.launched()
        r = self.gate("origin/staging")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("GATE PASS %s" % self.task, r.stdout)

    def test_a_docs_diff_asked_related_tests_still_needs_the_line_on_the_branch(self):
        self.af("todo", "checks", self.task, "PR REVIEW, RELATED TESTS")
        sha = self.change({"docs/a.md": "x\n"})
        self.line("DIFF SCAN", sha)
        self.line("PR REVIEW", sha)
        self.line("RELATED TESTS", "0" * 40, "no related test: docs only", who="x Deputy")
        self.launched()
        r = self.gate("origin/staging")
        self.assertEqual(r.returncode, 1, r.stdout)


class TestPlantedStateDir(HubGate):
    def test_a_git_root_does_not_read_a_planted_state_dir(self):
        self.repo.git_init(self.hub)             # a git hub: its records live in its git dir, not in .auto-pipeline
        sha = self.change({"app.js": "y()\n"})
        for b in ("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW"):
            self.line(b, sha)
        self.launched()
        r = self.gate("origin/staging")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("PR REVIEW: no reviewer launched by the main manager", r.stdout)


class TestHubBase(HubGate):
    def test_the_default_base_is_the_managed_repos_staging_branch(self):
        self.change({"docs/a.md": "x\n"})
        self.launched()
        r = self.gate()
        self.assertIn("gate: base origin/staging", r.stdout)

    def test_a_docs_diff_passes_with_the_default_base(self):
        sha = self.change({"docs/a.md": "x\n"})
        self.line("DIFF SCAN", sha)
        self.line("PR REVIEW", sha)
        self.launched()
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class TestBranchNameHubPrefix(HubGate):
    task = "hub-y"

    def test_a_task_named_hub_y_ends_on_branch_hub_y(self):
        self.change({"docs/a.md": "x\n"})
        r = self.af("hub", "end", "hub-y", env={"AGENT_HUB_GH": self.fake_gh()})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("hub-hub-y", open(self.gh_log).read() + r.stdout)
        self.assertIn("--head hub-y ", open(self.gh_log).read())


class TestBranchNamePlain(HubGate):
    task = "z"

    def test_a_task_named_z_ends_on_branch_hub_z(self):
        self.change({"docs/a.md": "x\n"})
        r = self.af("hub", "end", "z", env={"AGENT_HUB_GH": self.fake_gh()})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("--head hub-z ", open(self.gh_log).read())


if __name__ == "__main__":
    unittest.main()
