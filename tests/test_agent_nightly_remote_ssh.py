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
    ALIAS = ENV                    # no Orca, so no address of the machine: the ssh host of the same name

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

    def test_a_fake_setsid_on_the_path_is_used_for_the_run(self):
        """The Linux branch: when `setsid` exists on the machine, the run is started through it."""
        log = os.path.join(self.repo.base, "setsid.log")
        self.repo.stub_tool("setsid", '#!/bin/sh\necho "setsid $*" >> %s\nexec "$@"\n' % log)
        r = self.nightly("--start", "--wait")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.status_file()["result"], "green", self.status_file())
        self.assertIn(".nightly-run.sh", open(log).read())
        self.assertEqual(self.ssh_worktrees(), [])

    def remove_through_stub(self, path):
        from unittest import mock
        import agent_remote
        stub = os.path.join(self.repo.bin, "ssh")
        with mock.patch.object(agent_remote, "alias", return_value=self.ALIAS), \
                mock.patch.object(agent_remote, "ssh_argv", lambda name, cmd="sh -s": [stub, "--", self.ALIAS, cmd]), \
                mock.patch.dict(os.environ, {"ORCA_STUB_DIR": self.repo.orca_dir}):
            return agent_remote.worktree_remove(ENV, path)

    def stale_worktree(self, pgid_of, name="stale-one"):
        folder = os.path.join(self.ssh_home(), ".claude", "agent-remote-worktrees", name)
        os.makedirs(folder)
        with open(os.path.join(folder, ".nightly-run.pgid"), "w") as fh:
            fh.write(str(pgid_of))
        return folder

    def alive(self, pid):
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    def test_a_stale_pgid_of_an_unrelated_live_group_is_never_killed(self):
        other = subprocess.Popen(["sleep", "100"], start_new_session=True)
        self.addCleanup(other.kill)
        folder = self.stale_worktree(other.pid)
        self.assertEqual(self.remove_through_stub(folder), "")
        self.assertFalse(os.path.exists(folder))
        self.assertIsNone(other.poll(), "an unrelated group was killed")

    def test_a_group_whose_leader_is_gone_is_killed_when_its_processes_run_under_the_worktree(self):
        folder = self.stale_worktree(0)
        leader = subprocess.Popen(["sh", "-c", "(sleep 100; : %s/mark) & echo $! > %s/child.pid; exit 0" % (folder, folder)],
                                  start_new_session=True)
        leader.wait()
        with open(os.path.join(folder, ".nightly-run.pgid"), "w") as fh:
            fh.write(str(leader.pid))
        child = int(open(os.path.join(folder, "child.pid")).read())
        self.assertTrue(self.alive(child))
        self.assertEqual(self.remove_through_stub(folder), "")
        import time
        end = time.time() + 5
        while self.alive(child) and time.time() < end:
            time.sleep(0.2)
        if self.alive(child):
            os.kill(child, 9)
            self.fail("the leftover run process of the worktree is still alive")

    def test_a_pgid_file_that_is_no_number_or_not_above_1_is_ignored(self):
        other = subprocess.Popen(["sleep", "100"])         # our own group: a "kill -1" or "kill 0" style group kill would hit it
        self.addCleanup(other.kill)
        for n, value in enumerate(("1", "0", "-5", "12x", "", "1 2")):
            folder = self.stale_worktree(value, name="stale-%d" % n)
            self.assertEqual(self.remove_through_stub(folder), "")
            self.assertFalse(os.path.exists(folder))
        self.assertIsNone(other.poll())

    PROCPS_PS = """#!/bin/sh
# a procps-like ps: -a lists only processes that have a terminal (the ssh run has none), x is not accepted there
for a in "$@"; do
  case "$a" in
    -A) exec /bin/ps "$@";;
  esac
done
for a in "$@"; do
  case "$a" in
    -ax|-xa) echo "error: unsupported option (BSD syntax mixed with -)" >&2; exit 1;;
    -a) exit 0;;
  esac
done
exec /bin/ps "$@"
"""

    def test_the_gone_leader_group_is_found_with_a_ps_that_lists_tty_less_processes_only_for_dash_A(self):
        from unittest import mock
        fake = os.path.join(self.repo.base, "fakeps")
        os.makedirs(fake)
        path = os.path.join(fake, "ps")
        with open(path, "w") as fh:
            fh.write(self.PROCPS_PS)
        os.chmod(path, 0o755)
        folder = self.stale_worktree(0)
        leader = subprocess.Popen(["sh", "-c", "(sleep 100; : %s/mark) & echo $! > %s/child.pid; exit 0" % (folder, folder)],
                                  start_new_session=True)
        leader.wait()
        with open(os.path.join(folder, ".nightly-run.pgid"), "w") as fh:
            fh.write(str(leader.pid))
        child = int(open(os.path.join(folder, "child.pid")).read())
        self.addCleanup(lambda: self.alive(child) and os.kill(child, 9))
        with mock.patch.dict(os.environ, {"PATH": fake + os.pathsep + os.environ["PATH"]}):
            self.assertEqual(self.remove_through_stub(folder), "")
        import time
        end = time.time() + 5
        while self.alive(child) and time.time() < end:
            time.sleep(0.2)
        self.assertFalse(self.alive(child), "the leftover run process was not found with ps -A")


class TestOrcaUp(SshNightly):
    def setUp(self):
        super().setUp()
        self.flag("address", self.ADDRESS)              # Orca and the ssh host (another name) name one machine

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

    def test_orca_down_a_host_at_another_address_is_not_used(self):
        self.machine_ssh()
        self.flag("address", "192.0.2.99")
        self.flag("down")
        r = self.nightly("--start", "--wait")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("not reachable", r.stdout)
        self.assertEqual(self.ssh_calls(), [])


class TestAForcedRoute(SshNightly):
    """settings-cleanup section 1: `ssh:<alias>` and `orca:<name>` in the machines setting."""

    def setUp(self):
        super().setUp()
        self.flag("address", self.ADDRESS)
        self.machine_ssh()

    def test_ssh_runs_over_ssh_also_when_orca_would_answer(self):
        self.repo.set_conf("extra_machines", "ssh:" + self.ALIAS)
        r = self.nightly("--start", "--wait")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.status_file()["result"], "green")
        self.assertTrue(self.ssh_calls())
        self.assertNotIn("worktree create", self.verbs())
        self.assertEqual(self.ssh_worktrees(), [])

    def test_orca_runs_through_the_environment_of_the_bare_name(self):
        self.repo.set_conf("extra_machines", "orca:" + ENV)
        r = self.nightly("--start", "--wait")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.status_file()["result"], "green")
        named = {c[c.index("--environment") + 1] for c in self.calls() if "--environment" in c}
        self.assertEqual(named, {ENV})
        self.assertEqual(self.left_over(), [])
        self.assertEqual(self.ssh_calls(), [])

    def test_orca_down_is_a_refusal_never_an_ssh_run(self):
        self.repo.set_conf("extra_machines", "orca:" + ENV)
        self.flag("down")
        r = self.nightly("--start", "--wait")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("not reachable", r.stdout)
        self.assertEqual(self.ssh_calls(), [])


if __name__ == "__main__":
    unittest.main()
