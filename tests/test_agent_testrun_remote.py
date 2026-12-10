"""tests-to-pc2: a deputy's test run goes to the connected machine through Orca when it asks (--remote-ok).

Requirement: requirements/tests-to-pc2.md. Orca is the stub of test_agent_nightly_remote (a real git worktree, the
text sent to its terminal runs in bash). The state of the deputy is NOT committed: it reaches the machine as a temp
commit pushed to refs/agent-run/<...> of origin, and every exit path removes ref, worktree and terminal.
"""

import os
import shutil
import signal
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from test_agent_nightly_remote import ENV, RemoteCase  # noqa: E402


class TR(RemoteCase):
    def setUp(self):
        super().setUp()
        self.machine()
        self.lock = os.path.join(self.repo.base, "tsc-lock.d")
        self.put({"src/new.txt": "uncommitted\n"})          # NOT committed: the temp commit must carry it

    def tr(self, cmd, key="related", flags=("--remote-ok",), env=None, timeout=60):
        extra = {"AGENT_NIGHTLY_POLL_S": "0.1", "AGENT_TSC_LOCK": self.lock}
        extra.update(env or {})
        return self.repo.run("agent-test-run.sh", "--key", key, *flags, "--", *cmd, env=extra, timeout=timeout)

    def sh(self, text):
        return ["bash", "-c", text]

    def refs(self):
        return subprocess.run(["git", "-C", self.origin, "for-each-ref", "refs/agent-run/"], capture_output=True,
                              text=True).stdout.strip()

    def creates(self):
        return [c for c in self.calls() if c[:2] == ["worktree", "create"]]

    def assertLocal(self, r, why):
        lines = [l for l in r.stdout.splitlines() if "runs here" in l]
        self.assertEqual(len(lines), 1, r.stdout + r.stderr)
        self.assertIn(why, lines[0])
        self.assertEqual(self.refs(), "")
        self.assertEqual(self.left_over(), [])


class TestRemoteRun(TR):
    def test_uncommitted_file_runs_on_the_machine_and_everything_is_removed(self):
        r = self.tr(self.sh("cat src/new.txt; echo where=$PWD"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("uncommitted", r.stdout)
        self.assertIn("where=" + os.path.join(self.repo.orca_dir, "remote", ENV), r.stdout)
        self.assertNotIn("runs here", r.stdout)
        self.assertEqual(len(self.creates()), 1)
        self.assertNotIn(self.git("rev-parse", "HEAD"), self.creates()[0], "a temp commit, not HEAD")
        self.assertEqual(self.refs(), "", "the temp ref on origin is deleted")
        self.assertEqual(self.left_over(), [])
        self.assertEqual(self.verbs()[-1], "worktree rm")
        self.assertIn("src/new.txt", self.git("status", "--porcelain"), "the deputy's tree is untouched")

    def test_the_exit_code_and_output_come_back(self):
        r = self.tr(self.sh("for i in $(seq 1 30); do echo line$i; done; exit 4"))
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn("line30", r.stdout)
        self.assertNotIn("runs here", r.stdout)

    def test_weight_is_written_here_with_the_same_key(self):
        self.tr(self.sh("true"), key="rel2")
        with open(os.path.join(self.gitdir(), "agent_test_weights.json")) as fh:
            self.assertIn("rel2", fh.read())

    def test_without_remote_ok_nothing_goes_to_orca(self):
        r = self.tr(self.sh("echo here"), flags=())
        self.assertEqual((r.returncode, "here" in r.stdout), (0, True))
        self.assertEqual(self.calls(), [])

    def test_a_room_refusal_on_the_machine_runs_here_with_one_line(self):
        cmd = self.sh('case "$PWD" in *remote*) echo "ROOM: no: 1 MB in use"; exit 3;; esac; echo ran-local')
        r = self.tr(cmd)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ran-local", r.stdout)
        self.assertLocal(r, "no room on the machine " + ENV)


class TestStaysLocal(TR):
    def test_switch_off_in_the_repo(self):
        with open(os.path.join(self.repo.dir, "agent_repo.conf"), "a") as fh:
            fh.write("test_run_remote=off\n")
        r = self.tr(self.sh("echo here"))
        self.assertEqual(r.returncode, 0)
        self.assertLocal(r, "test_run_remote=off")
        self.assertEqual(self.creates(), [])

    def test_switch_off_for_one_call(self):
        r = self.tr(self.sh("echo here"), env={"AGENT_TEST_RUN_REMOTE": "0"})
        self.assertLocal(r, "AGENT_TEST_RUN_REMOTE=0")
        self.assertEqual(self.creates(), [])

    def test_local_only_flag_and_browser_e2e(self):
        r = self.tr(self.sh("echo here"), flags=("--remote-ok", "--local-only"))
        self.assertLocal(r, "local only")
        r = self.tr(["npx", "playwright", "--version"], key="e2e")
        self.assertLocal(r, "browser")
        self.assertEqual(self.creates(), [])

    def test_shiyawase_repo_never_goes_remote(self):
        new = os.path.join(self.repo.base, "shiyawase-web.git")
        os.rename(self.origin, new)
        self.git("remote", "set-url", "origin", new)
        self.origin = new
        r = self.tr(self.sh("echo here"))
        self.assertLocal(r, "Shiyawase")
        self.assertEqual(self.creates(), [])

    def test_no_machine_set(self):
        self.machine("")
        r = self.tr(self.sh("echo here"))
        self.assertLocal(r, "no full run machine set")

    def test_machine_not_reachable(self):
        self.flag("down")
        r = self.tr(self.sh("echo here"))
        self.assertLocal(r, "missed its check")

    def test_no_clone_on_the_machine(self):
        self.flag("create_fail")
        r = self.tr(self.sh("echo here"))
        self.assertEqual(r.returncode, 0)
        self.assertLocal(r, "no worktree on the machine")

    def test_push_of_the_temp_ref_denied_goes_local_and_never_routes_around(self):
        hook = os.path.join(self.origin, "hooks", "pre-receive")
        with open(hook, "w") as fh:
            fh.write("#!/bin/sh\nwhile read a b ref; do case $ref in refs/agent-run/*) echo denied >&2; exit 1;; "
                     "esac; done\n")
        os.chmod(hook, 0o755)
        r = self.tr(self.sh("echo here"))
        self.assertEqual(r.returncode, 0)
        self.assertLocal(r, "temp ref")
        self.assertEqual(self.creates(), [])


class TestCleanupAndSerial(TR):
    def test_a_stop_signal_removes_ref_worktree_and_terminal(self):
        self.flag("begin_only")
        p = self.repo.popen("agent-test-run.sh", "--key", "related", "--remote-ok", "--", "bash", "-c", "sleep 1",
                            env={"AGENT_NIGHTLY_POLL_S": "0.1", "AGENT_TSC_LOCK": self.lock})
        end = time.time() + 30
        while time.time() < end and "terminal send" not in self.verbs():
            time.sleep(0.1)
        time.sleep(1)
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=60)
        self.assertEqual(self.refs(), "")
        self.assertEqual(self.left_over(), [])
        self.assertIn("terminal close", self.verbs())

    def test_the_type_check_waits_for_a_live_lock_and_removes_its_own(self):
        os.makedirs(self.lock)
        with open(os.path.join(self.lock, "pid"), "w") as fh:
            fh.write(str(os.getpid()))
        p = self.repo.popen("agent-test-run.sh", "--key", "tsc", "--remote-ok", "--", "bash", "-c",
                            "echo typechecked", env={"AGENT_NIGHTLY_POLL_S": "0.1", "AGENT_TSC_LOCK": self.lock})
        time.sleep(5)
        self.assertIsNone(p.poll(), "waits while another type check holds the lock")
        shutil.rmtree(self.lock)
        out, err = p.communicate(timeout=90)
        self.assertEqual(p.returncode, 0, out + err)
        self.assertIn("typechecked", out)
        self.assertFalse(os.path.exists(self.lock), "the lock is released")

    def test_a_stale_lock_of_a_dead_pid_is_taken_over(self):
        os.makedirs(self.lock)
        dead = subprocess.Popen(["true"])
        dead.wait()
        with open(os.path.join(self.lock, "pid"), "w") as fh:
            fh.write(str(dead.pid))
        r = self.tr(self.sh("echo typechecked"), key="tsc")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("typechecked", r.stdout)
        self.assertFalse(os.path.exists(self.lock))


if __name__ == "__main__":
    unittest.main()
