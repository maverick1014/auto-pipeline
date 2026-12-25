"""agent-resume.sh in the `terminal` runtime (requirements/terminal-parity.md, section B): a task manager whose window
is lost comes back in a new Terminal window. The windows are the fakes of tests/terminalhelp.py."""

import os
import shlex
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from terminalhelp import Windows  # noqa: E402
from test_agent_resume import ResumeCase  # noqa: E402


class WindowResumeCase(Windows, ResumeCase):
    def setUp(self):
        super().setUp()
        self.stub_terminal()
        self.repo.set_conf("runtime", "terminal")
        self.repo.set_conf("max_sessions", 64)
        self.path = self.repo.make_worktree("alpha")
        self.task = os.path.basename(self.path)
        self.repo.set_worktree_lines([(self.path, "alpha", "working")])

    def resumed(self, *args, env=None):
        """What the table says for the worktree."""
        self.out = self.assertOk(self.resume(*args, env=dict(self.term_env, **(env or {}))))
        self.assertEqual(self.repo.create_calls(), [], "orca was called")
        self.assertNotIn("by hand", self.out)
        self.assertNotIn("Agent tool", self.out)
        return self.relaunched_for(self.out, self.path)

    def record(self, handle):
        with open(self.repo.path("agent_state.txt"), "a") as fh:
            fh.write("LAUNCH toolu_1: tm-pane | task %s | %s Task Manager | since 2026-12-17 16:00 | pid 1 | by main | "
                     "pane %s\n" % (self.task, self.task, handle))

    def reservations(self):
        return self.repo.run("agent-room.sh", "list", env=self.term_env).stdout


class TestWindowRelaunch(WindowResumeCase):
    def test_a_lost_task_manager_comes_back_in_a_new_window(self):
        self.repo.set_conf("task_manager", "opus-5.6:xhigh")
        self.repo.set_conf("permission_mode", "acceptEdits")
        self.assertEqual(self.resumed(), "yes")
        made = self.new_windows()
        self.assertEqual(len(made), 1)
        folder, _, command = made[0][2].partition(" && ")
        self.assertEqual(shlex.split(folder), ["cd", self.path])
        words = shlex.split(command)
        self.assertEqual(words[:4], ["AGENT_ROLE=task-manager", "claude", "--resume", self.task + " Task Manager"])
        for flag, value in (("--model", "opus"), ("--effort", "xhigh"), ("--permission-mode", "acceptEdits")):
            self.assertEqual(words[words.index(flag) + 1], value)

    def test_the_new_window_is_reserved_and_known_at_the_next_resume(self):
        self.assertEqual(self.resumed(), "yes")
        handle = self.new_windows()[0][0]
        self.assertIn(handle, self.reservations())
        self.assertEqual(self.resumed(), "no, pane is live")
        self.assertEqual(len(self.new_windows()), 1)

    def test_the_watch_and_the_guard_find_the_new_window_as_the_managers(self):
        self.resumed()
        handle = self.new_windows()[0][0]
        with open(self.repo.path("agent_state.txt")) as fh:
            line = [l for l in fh.read().splitlines() if l.startswith("LAUNCH ") and ("| pane " + handle) in l]
        self.assertEqual(len(line), 1)
        self.assertIn(": tm-pane | task %s | %s Task Manager | since " % (self.task, self.task), line[0])
        self.assertIn(" | by main | ", line[0])

    def test_a_window_that_cannot_be_recorded_is_named(self):
        state = self.repo.path("agent_state.txt")
        open(state, "a").close()
        os.chmod(state, 0o444)
        self.addCleanup(os.chmod, state, 0o644)
        self.assertEqual(self.resumed(), "yes")
        warn = [l for l in self.out.splitlines() if l.startswith("WARN ")]
        self.assertEqual(len(warn), 1, self.out)
        self.assertIn(self.new_windows()[0][0], warn[0])
        self.assertIn(self.path, warn[0])

    def test_a_live_window_is_left_alone(self):
        self.record(self.window())
        self.assertEqual(self.resumed(), "no, pane is live")
        self.assertEqual(self.new_windows(), [])

    def test_a_window_with_no_session_left_is_relaunched(self):
        def ended():
            self.window(claude=False)

        def closed():
            self.window()
            self.shut(812)

        def other_tab():
            self.window(tty="ttys977")
        for lose in (ended, closed, other_tab):
            with self.subTest(lose.__name__):
                self.setUp()
                self.record("terminal:812:ttys904")
                lose()
                self.assertEqual(self.resumed(), "yes")
                self.assertEqual(len(self.new_windows()), 1)

    def test_a_terminal_that_does_not_answer_gets_no_second_window(self):
        self.record(self.window())
        self.put(812, "busy", "9")
        self.assertEqual(self.resumed(), "no, Terminal is not answering")
        self.assertEqual(self.new_windows(), [])

    def test_the_newest_record_decides(self):
        self.record("terminal:811:ttys911")
        self.record(self.window())
        self.assertEqual(self.resumed(), "no, pane is live")

    def test_a_dry_run_says_would_and_opens_nothing(self):
        self.assertEqual(self.resumed("--dry-run"), "would")
        self.assertEqual(self.new_windows(), [])

    def test_a_failed_launch_says_so_and_gives_the_reservation_back(self):
        open(os.path.join(self.term_dir, "launch_fail"), "w").close()
        self.assertEqual(self.resumed(), "no, launch failed")
        self.assertNotIn("resume-", self.reservations())

    def test_the_checks_of_the_orca_branch_hold(self):
        self.assertEqual(self.resumed(env={"AGENT_FAKE_RAM": "95"}), "no, over cap")
        self.assertEqual(self.resumed(env={"AGENT_FAKE_RAM": "79", "AGENT_FAKE_RAM_TOTAL_MB": "10000"}), "no, no room")
        open(self.repo.path("agent_todo.txt"), "w").close()
        self.assertEqual(self.resumed(), "no, no task name")
        self.assertEqual(self.new_windows(), [])

    def test_an_idle_line_and_a_missing_folder_are_not_relaunched(self):
        for path, status, want in ((self.path, "idle", "no, status is idle"),
                                   (self.path + "_gone", "working", "no, path is gone")):
            with self.subTest(want):
                self.repo.set_worktree_lines([(path, "alpha", status)])
                self.path = path
                self.assertEqual(self.resumed(), want)

    def test_the_watch_line_is_printed(self):
        self.resumed()
        self.assertIn("agent-watch.sh --all", self.out)


if __name__ == "__main__":
    unittest.main()
