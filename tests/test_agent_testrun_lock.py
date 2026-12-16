"""prompt-trap: agent-test-run.sh --lock <name>, a named machine lock (workers never hand-build locks)."""

import os
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from test_agent_room import RoomCase  # noqa: E402


class TestNamedLock(RoomCase):
    script = "agent-test-run.sh"

    def setUp(self):
        super().setUp()
        self.locks = os.path.join(self.repo.base, "locks")

    def lenv(self, **extra):
        return self.env(AGENT_LOCK_DIR=self.locks, **extra)

    def folder(self, name="heavy"):
        return os.path.join(self.locks, name + ".lock.d")

    def start(self, name, *cmd, **extra):
        return self.repo.popen("agent-test-run.sh", "--key", "related", "--lock", name, "--", *cmd,
                               env=self.lenv(**extra))

    def test_two_runs_with_one_lock_never_overlap(self):
        log = os.path.join(self.repo.base, "order.txt")
        body = ("import time,sys\nopen(%r,'a').write('in %%s\\n' %% sys.argv[1])\ntime.sleep(2)\n"
                "open(%r,'a').write('out %%s\\n' %% sys.argv[1])\n" % (log, log))
        a = self.start("heavy", sys.executable, "-c", body, "a", AGENT_TEST_RUN_WAIT_S="60")
        time.sleep(1)
        b = self.start("heavy", sys.executable, "-c", body, "b", AGENT_TEST_RUN_WAIT_S="60")
        a.communicate(timeout=60)
        b.communicate(timeout=60)
        self.assertEqual((a.returncode, b.returncode), (0, 0))
        with open(log) as fh:
            lines = fh.read().split("\n")[:-1]
        self.assertEqual(lines, ["in a", "out a", "in b", "out b"])

    def test_the_owner_line_shows_and_the_lock_goes(self):
        p = self.start("heavy", "sleep", "3")
        time.sleep(1.5)
        owner = os.path.join(self.folder(), "owner")
        self.assertTrue(os.path.exists(owner))
        with open(owner) as fh:
            self.assertEqual(fh.read().split()[0], str(p.pid))
        p.communicate(timeout=30)
        self.assertEqual(p.returncode, 0)
        self.assertFalse(os.path.exists(self.folder()))

    def test_the_lock_goes_when_the_command_fails(self):
        r = self.repo.run("agent-test-run.sh", "--key", "related", "--lock", "heavy", "--", "false", env=self.lenv())
        self.assertEqual(r.returncode, 1)
        self.assertFalse(os.path.exists(self.folder()))

    def test_a_dead_owner_is_taken_over(self):
        os.makedirs(self.folder())
        dead = subprocess.Popen(["true"])
        dead.wait()
        with open(os.path.join(self.folder(), "owner"), "w") as fh:
            fh.write("%d old\n" % dead.pid)
        r = self.repo.run("agent-test-run.sh", "--key", "related", "--lock", "heavy", "--", "echo", "took-over",
                          env=self.lenv(), timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("took-over", r.stdout)
        self.assertFalse(os.path.exists(self.folder()))

    def test_a_live_owner_times_out_with_exit_3_and_is_left_alone(self):
        os.makedirs(self.folder())
        with open(os.path.join(self.folder(), "owner"), "w") as fh:
            fh.write("%d me\n" % os.getpid())
        r = self.repo.run("agent-test-run.sh", "--key", "related", "--lock", "heavy", "--", "echo", "nope",
                          env=self.lenv(AGENT_TEST_RUN_WAIT_S="1"), timeout=60)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertNotIn("nope", r.stdout)
        self.assertTrue(os.path.exists(self.folder()))

    def test_an_empty_or_over_long_name_is_refused_not_run_unlocked(self):
        for name in ("", "a" * 65):
            r = self.repo.run("agent-test-run.sh", "--key", "related", "--lock", name, "--", "echo", "ran",
                              env=self.lenv())
            self.assertEqual(r.returncode, 2, name)
            self.assertNotIn("ran", r.stdout)

    def test_a_lock_dir_that_cannot_be_made_refuses_the_run(self):
        blocker = os.path.join(self.repo.base, "afile")
        with open(blocker, "w") as fh:
            fh.write("x")
        r = self.repo.run("agent-test-run.sh", "--key", "related", "--lock", "heavy", "--", "echo", "ran",
                          env=self.env(AGENT_LOCK_DIR=os.path.join(blocker, "sub")), timeout=60)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertNotIn("ran\n", r.stdout)

    def test_a_bad_name_is_refused(self):
        r = self.repo.run("agent-test-run.sh", "--key", "related", "--lock", "../x", "--", "true", env=self.lenv())
        self.assertEqual(r.returncode, 2)
        self.assertIn("usage", r.stderr)


if __name__ == "__main__":
    unittest.main()
