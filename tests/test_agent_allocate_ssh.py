"""remote-ssh-transport: agent-allocate.sh reaches an Extra machine through ssh when Orca does not answer.

Requirement: requirements/remote-ssh-transport.md (examples 1, 3 and 4). ssh is the stub of tests/sshstub.py.
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from sshstub import SshMixin  # noqa: E402
from test_agent_allocate import AllocateCase  # noqa: E402


class AllocateSsh(SshMixin, AllocateCase):
    def setUp(self):
        super().setUp()
        self.stub_ssh()
        self.names = (os.path.basename(self.repo.dir),)

    def machine_ssh(self, **kw):
        self.ssh_machine(links=self.names, **kw)
        self.install_room()


class TestAllocateOverSsh(AllocateSsh):
    def test_orca_absent_the_free_memory_is_read_over_ssh(self):
        self.repo.no_orca()
        self.machine_ssh()
        line = self.alloc("test")
        self.assertTrue(line.startswith("box-one "), line)
        self.assertIn("7000 MB free", line)
        self.assertTrue(self.ssh_calls(), "the room was read through ssh")
        self.assertTrue(all(c[0] == self.ALIAS for c in self.ssh_calls()))

    def test_orca_down_for_the_machine_falls_to_ssh(self):
        self.machine("box-one", free=100, down=True)          # the Orca environment is listed but does not answer
        self.machine_ssh()
        self.assertTrue(self.alloc("test").startswith("box-one "))

    def test_neither_answers_the_skip_note_names_both(self):
        self.repo.no_orca()
        self.machine_ssh()
        self.ssh_down()
        line = self.alloc("test")
        self.assertTrue(line.startswith("local "), line)
        self.assertRegex(line, r"box-one skipped: unreachable .*orca.*ssh %s" % self.ALIAS)

    def test_orca_up_ssh_is_never_called(self):
        self.machine("box-one", free=5000)
        self.machine_ssh()
        line = self.alloc("test")
        self.assertTrue(line.startswith("box-one "), line)
        self.assertIn("5000 MB free", line)
        self.assertEqual(self.ssh_calls(), [], "Orca answered: ssh stays unused")

    def test_an_ssh_machine_without_the_repo_is_skipped(self):
        self.repo.no_orca()
        self.ssh_machine()                                     # no link to the repo in its home
        self.install_room()
        line = self.alloc("test")
        self.assertTrue(line.startswith("local "), line)
        self.assertIn("no repo", line)


if __name__ == "__main__":
    unittest.main()
