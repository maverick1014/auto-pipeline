"""remote-ssh-transport: a deputy's test run (--remote-ok) goes to the Extra machine through ssh when Orca does not answer.

Requirement: requirements/remote-ssh-transport.md. ssh is the stub of tests/sshstub.py.
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
from sshstub import SshMixin  # noqa: E402
from test_agent_nightly_remote import ENV  # noqa: E402
from test_agent_testrun_remote import TR  # noqa: E402


class TestRunOverSsh(SshMixin, TR):
    ALIAS = ENV                    # no Orca, so no address of the machine: the ssh host of the same name

    def setUp(self):
        super().setUp()
        import agent_nightly
        self.stub_ssh()
        self.repo.no_orca()
        self.ssh_machine(name=ENV, links=(agent_nightly.repo_label(self.repo.dir),))

    def test_the_tree_runs_on_the_machine_over_ssh_and_everything_is_removed(self):
        r = self.tr(self.sh("cat src/new.txt; echo where=$PWD"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("uncommitted", r.stdout)
        self.assertIn("where=" + os.path.join(self.ssh_home(), ".claude", "agent-remote-worktrees"), r.stdout)
        self.assertNotIn("runs here", r.stdout)
        self.assertEqual(self.refs(), "", "the temp ref on origin is deleted")
        self.assertEqual(self.ssh_worktrees(), [])

    def test_the_exit_code_comes_back(self):
        r = self.tr(self.sh("echo line1; exit 4"))
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn("line1", r.stdout)

    def test_neither_answers_runs_here_with_one_line_naming_both(self):
        self.ssh_down()
        r = self.tr(self.sh("echo ran-local"))
        self.assertIn("ran-local", r.stdout)
        self.assertLocal(r, "missed its check")
        self.assertIn("ssh " + self.ALIAS, r.stdout)

    def test_remote_only_neither_answers_is_refused(self):
        self.ssh_down()
        r = self.tr(self.sh("echo ran-local"), flags=("--remote-only", "--remote-wait", "0.2"))
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertNotIn("ran-local", r.stdout)
        self.assertIn("ssh " + self.ALIAS, r.stdout)


if __name__ == "__main__":
    unittest.main()
