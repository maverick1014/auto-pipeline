"""remote-ssh-transport: the full run of a repo on an Extra machine reached through ssh (Orca absent or down).

Requirement: requirements/remote-ssh-transport.md (examples 2, 3 and 4). ssh is the stub of tests/sshstub.py; the
real remote script runs in a real git worktree made on the 'machine' (its home folder).
"""

import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
from sshstub import SshMixin  # noqa: E402
from test_agent_nightly_remote import ENV, RemoteCase  # noqa: E402


class SshNightly(SshMixin, RemoteCase):
    def setUp(self):
        super().setUp()
        self.stub_ssh()

    def machine_ssh(self):
        import agent_nightly
        self.ssh_machine(name=ENV, links=(agent_nightly.repo_label(self.repo.dir),))


class TestOrcaAbsent(SshNightly):
    def setUp(self):
        super().setUp()
        self.repo.no_orca()
        self.machine_ssh()

    def test_the_remote_run_over_ssh_records_the_commit(self):
        head = self.git("rev-parse", "HEAD")
        r = self.nightly("--start", "--wait")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        st = self.status_file()
        self.assertEqual((st["result"], st["commit"], st["failed"]), ("green", head, []))
        self.assertEqual(st.get("where"), "connected machine")
        self.assertTrue(self.ssh_calls())
        self.assertEqual(self.ssh_worktrees(), [], "the remote worktree is removed")
        self.assertEqual(self.nightly("--release-ok").returncode, 0)

    def test_a_red_run_names_the_failing_test(self):
        self.put({"src/x.txt": "broken\n"})
        self.git("commit", "-qam", "break")
        r = self.nightly("--start", "--wait")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        st = self.status_file()
        self.assertEqual(st["result"], "red")
        self.assertIn("test_x_txt", st["failed"][0])
        self.assertEqual(self.nightly("--release-ok").returncode, 1)
        self.assertEqual(self.ssh_worktrees(), [])

    def test_neither_orca_nor_ssh_is_one_refusal_line_naming_both(self):
        self.ssh_down()
        r = self.nightly("--start", "--wait")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        lines = [l for l in r.stdout.splitlines() if l.strip()]
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("not reachable", lines[0])
        self.assertIn("orca", lines[0].lower())
        self.assertIn("ssh " + self.ALIAS, lines[0])
        self.assertFalse(os.path.exists(os.path.join(self.gitdir(), "agent_nightly.json")), "no local run")

    def test_either_with_neither_answering_runs_here_and_says_why(self):
        self.where("either")
        self.ssh_down()
        r = self.nightly("--start", "--wait")
        self.assertEqual(self.status_file()["result"], "green")
        self.assertNotIn("where", self.status_file())
        said = [l for l in r.stdout.splitlines() if "runs here" in l]
        self.assertEqual(len(said), 1, r.stdout)
        self.assertIn("ssh " + self.ALIAS, said[0])

    def test_a_worktree_a_killed_run_left_is_removed_by_the_next_start(self):
        import agent_nightly
        name = agent_nightly.remote_name(self.repo.dir, self.git("rev-parse", "HEAD"))
        stale = os.path.join(self.ssh_home(), ".claude", "agent-remote-worktrees", name)
        os.makedirs(os.path.dirname(stale), exist_ok=True)
        subprocess.run(["git", "-C", self.repo.dir, "worktree", "add", "--detach", stale, "HEAD"], check=True,
                       capture_output=True)
        r = self.nightly("--start", "--wait")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.status_file()["result"], "green", (self.status_file(), self.ssh_calls()))
        self.assertEqual(self.ssh_worktrees(), [])

    def test_a_timeout_leaves_no_suite_process_on_the_machine(self):
        """The ssh client is killed at the limit; the suite on the machine must die with its whole process group."""
        pidfile = os.path.join(self.repo.base, "suite.pid")
        cmd = "echo $$ > %s; exec sleep 300" % pidfile
        r = self.nightly("--start", "--wait", env={"AGENT_NIGHTLY_REMOTE_TIMEOUT_S": "3", "AGENT_NIGHTLY_CMD": cmd})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(self.status_file()["failed"][0], r"timed out")
        self.assertTrue(os.path.exists(pidfile), "the suite started on the machine")
        pid = int(open(pidfile).read().strip())
        import signal
        import time
        end = time.time() + 10
        alive = True
        while alive and time.time() < end:
            try:
                os.kill(pid, 0)
                time.sleep(0.2)
            except OSError:
                alive = False
        if alive:
            os.kill(pid, signal.SIGKILL)
        self.assertFalse(alive, "the suite process %d is still running after the cleanup" % pid)
        self.assertEqual(self.ssh_worktrees(), [])

    def test_the_ssh_argument_list_ends_options_before_the_alias(self):
        import agent_remote
        from unittest import mock
        with mock.patch.object(agent_remote, "alias", return_value=self.ALIAS):
            argv = agent_remote.ssh_argv(ENV)
        self.assertEqual(argv[argv.index("--") + 1], self.ALIAS)


class TestOrcaUp(SshNightly):
    def test_orca_answers_ssh_is_never_called(self):
        self.machine_ssh()
        head = self.git("rev-parse", "HEAD")
        r = self.nightly("--start", "--wait")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.status_file()["commit"], head)
        self.assertIn("worktree create", self.verbs())
        self.assertEqual(self.ssh_calls(), [], "Orca first: ssh stays unused")

    def test_orca_down_ssh_up_runs_over_ssh(self):
        self.machine_ssh()
        self.flag("down")
        r = self.nightly("--start", "--wait")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.status_file()["result"], "green")
        self.assertNotIn("worktree create", self.verbs())
        self.assertTrue(self.ssh_calls())


if __name__ == "__main__":
    unittest.main()
