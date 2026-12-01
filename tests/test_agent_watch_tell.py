"""watch-tell (requirements/watch-tell.md, slice 1 = B10): the watch keeps a follower after a signal, answered
lines stay quiet, a second DONE PASS wakes, a live pane keeps a task located after a main-manager restart."""

import os
import signal
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from test_agent_watch import AllCase  # noqa: E402
from watchhelp import ENV, STILL, dead_pid, sh_quote  # noqa: E402
import subprocess  # noqa: E402


def two(*lines):
    return "\n".join(lines)


class TestAnsweredLinesStayQuiet(AllCase):
    """W2 (idea 53)"""

    def append_together(self, name, *lines):
        self.on_task_read(name, {2: two(*lines)})

    def test_a_mock_ready_answered_by_a_mock_yes_ack_is_not_signalled(self):
        self.task("alpha")
        self.append_together("alpha", "MOCK READY alpha: mock/a.html", "ACK alpha: mock yes, going on")
        self.assertEqual(self.one_watch(self.text(self.run_all())), "WATCH MAX all")

    def test_a_question_answered_by_an_answer_line_is_not_signalled(self):
        self.task("alpha")
        self.append_together("alpha", "QUESTION: port?", "ANSWER: 8080 | 2026-11-30 10:00")
        self.assertEqual(self.one_watch(self.text(self.run_all())), "WATCH MAX all")

    def test_a_restart_does_not_signal_an_answered_line_but_a_new_done_pass_does(self):
        t = self.task("alpha")
        self.append_state("alpha", "MOCK READY alpha: mock/a.html", "mock yes alpha | 2026-11-30 10:00")
        self.write_status({"pid": 0, "started": "x", "sweep": "x", "interval_min": 5, "orphans": [], "slots": [],
                           "tasks": {"alpha": {"path": t["path"], "env": "", "pane": t["pane"], "shell": "",
                                               "watched": True, "why": "", "signals": 0, "last": "",
                                               "confirmed": "", "changed": "", "stall": "", "lost": []}}})
        self.on_task_read("alpha", {3: "DONE PASS alpha"})
        text = self.text(self.run_all())
        self.assertEqual(self.one_watch(text), "WATCH SIGNAL alpha: DONE PASS alpha")

    def test_an_unanswered_mock_ready_still_signals(self):
        self.task("alpha")
        self.on_task_read("alpha", {2: "MOCK READY alpha: mock/a.html"})
        self.assertEqual(self.one_watch(self.text(self.run_all())),
                         "WATCH SIGNAL alpha: MOCK READY alpha: mock/a.html")

    def test_a_done_pass_followed_by_an_ack_is_still_signalled(self):
        self.task("alpha")
        self.append_together("alpha", "DONE PASS alpha", "ACK alpha: ok")
        self.assertEqual(self.one_watch(self.text(self.run_all())), "WATCH SIGNAL alpha: DONE PASS alpha")

    def test_a_remote_answered_mock_ready_is_not_signalled(self):
        self.task("alpha", env=ENV)
        self.append_together("alpha", "MOCK READY alpha: mock/a.html", "ANSWER: mock yes | 2026-11-30 10:00")
        self.assertEqual(self.one_watch(self.text(self.run_all(max_sweeps="4"))), "WATCH MAX all")

    def test_a_remote_unanswered_mock_ready_signals(self):
        self.task("alpha", env=ENV)
        self.on_task_read("alpha", {2: "MOCK READY alpha: mock/a.html"})
        self.assertEqual(self.one_watch(self.text(self.run_all(max_sweeps="4"))),
                         "WATCH SIGNAL alpha: MOCK READY alpha: mock/a.html")


class TestASecondDonePass(AllCase):
    """W3 (idea 32): after a fix order, the stage already e2e"""

    def second_round(self, second_line):
        self.todo("alpha")
        self.task("alpha")
        self.assertOk(self.repo.run("agent-file.sh", "todo", "stage", "alpha", "e2e"))
        self.on_task_read("alpha", {2: "DONE PASS alpha"})
        first = self.text(self.run_all())
        self.assertEqual(self.one_watch(first), "WATCH SIGNAL alpha: DONE PASS alpha")
        self.append_state("alpha", "TELL 1234abcd [Opus 5.5 xhigh] | 2026-11-30 10:00", "  fix it",
                          "END TELL 1234abcd", "ACK alpha: fixing")
        self.reset_reads("term_alpha")
        self.on_task_read("alpha", {2: second_line})
        return self.text(self.run_all())

    def test_a_stamped_second_done_pass_is_signalled(self):
        line = "[2026-11-30 11:00] DONE PASS alpha"
        self.assertEqual(self.one_watch(self.second_round(line)), "WATCH SIGNAL alpha: " + line)

    def test_a_plain_second_done_pass_is_signalled(self):
        self.assertEqual(self.one_watch(self.second_round("DONE PASS alpha")), "WATCH SIGNAL alpha: DONE PASS alpha")


class TestALivePaneKeepsTheTask(AllCase):
    """W4 (idea 11): the launcher pid is dead, the pane lives"""

    def test_a_dead_launcher_with_a_live_pane_is_still_watched_local(self):
        self.task("alpha", launch=False)
        self.launch("tm-pane", "alpha", "term_alpha", pid=dead_pid())
        self.on_task_read("alpha", {5: "DONE PASS alpha"})
        text = self.text(self.run_all())
        self.assertNotIn("not watched", text)
        self.assertEqual(self.one_watch(text), "WATCH SIGNAL alpha: DONE PASS alpha")

    def test_a_dead_launcher_with_a_live_pane_is_still_watched_remote(self):
        self.task("alpha", env=ENV, launch=False)
        self.launch("tm-pane", "alpha", "term_alpha", env=ENV, pid=dead_pid())
        self.launch("shell-pane", "alpha", "sh_alpha", env=ENV, pid=dead_pid())
        self.on_task_read("alpha", {5: "DONE PASS alpha"})
        text = self.text(self.run_all(max_sweeps="6"))
        self.assertNotIn("not watched", text)
        self.assertEqual(self.one_watch(text), "WATCH SIGNAL alpha: DONE PASS alpha")

    def test_a_dead_launcher_with_a_gone_pane_is_not_a_task_manager(self):
        self.task("alpha", env=ENV, launch=False)
        self.launch("tm-pane", "alpha", "term_gone", env=ENV, pid=dead_pid())
        text = self.text(self.run_all(max_sweeps="2", ok=False))
        self.assertIn("alpha not watched: ", text)


class TestRemoteEarlierLinesStillWake(AllCase):
    """fix order 2: with several new wake lines on the remote path, only a lone answered line stays quiet"""

    def test_a_remote_done_before_an_answered_question_is_signalled(self):
        self.task("alpha", env=ENV)
        self.on_task_read("alpha", {2: two("DONE FAIL alpha: red", "QUESTION: port?", "ANSWER: 8080 | 2026-11-30 10:00")})
        text = self.text(self.run_all(max_sweeps="4"))
        self.assertTrue(self.watch_lines(text), text)
        self.assertIn("WATCH SIGNAL alpha: ", self.one_watch(text))
        self.assertIn("+1 earlier new wake line: read agent_state.txt", text)


class TestTheFollower(AllCase):
    """W1 (idea 52): the watch of the main manager leaves a follower that keeps the board moving"""

    def setUp(self):
        super().setUp()
        self.log = self.repo.path(".git", "agent_watch_follow.log")
        self.repo.set_conf("housekeep_interval_min", "0")      # a live lock would run the real housekeep pass
        self.addCleanup(self.kill_follower)

    def kill_follower(self):
        try:
            pid = self.status().get("pid")
        except (OSError, ValueError):
            return
        if isinstance(pid, int) and pid != os.getpid():
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass

    def lock(self):
        self.write(self.repo.path(".git", "agent_main.lock"), "%d 2026-11-30 10:00 - -\n" % os.getpid())

    def wait_log(self, word, secs=40):
        end = time.time() + secs
        text = ""
        while time.time() < end:
            if os.path.exists(self.log):
                with open(self.log) as fh:
                    text = fh.read()
                if word in text:
                    return text
            time.sleep(0.2)
        self.fail("no %r in the follower log: %r" % (word, text))

    def test_no_follower_without_the_main_manager_lock(self):
        self.task("alpha")
        self.on_task_read("alpha", {2: "DONE PASS alpha"})
        self.run_all(real=True, env={"AGENT_WATCH_FOLLOW_MAX": "2"})
        time.sleep(1)
        self.assertFalse(os.path.exists(self.log))

    def test_a_signal_leaves_a_follower_that_logs_later_lines_and_the_next_watch_still_signals_them(self):
        self.lock()
        self.task("alpha")
        self.on_task_read("alpha", {2: "DONE PASS alpha", 5: "DONE PASS alpha second"})
        env = {"AGENT_WATCH_FOLLOW_MAX": "6", "AGENT_WATCH_INTERVAL_S": "0.2"}
        first = self.text(self.run_all(real=True, env=env))
        self.assertEqual(self.one_watch(first), "WATCH SIGNAL alpha: DONE PASS alpha")
        log = self.wait_log("WATCH MAX all")
        self.assertEqual(log.count("WATCH SIGNAL alpha: DONE PASS alpha second"), 1, log)   # once, not repeated
        self.assertEqual(self.status()["tasks"]["alpha"]["signals"], 1)         # the reported position stays
        second = self.text(self.run_all(real=True, env={"AGENT_WATCH_FOLLOW_MAX": "0"}))
        self.assertEqual(self.one_watch(second), "WATCH SIGNAL alpha: DONE PASS alpha second")   # never missed

    def follower(self, **env):
        run_env = {"AGENT_WATCH_INTERVAL_S": "0.2"}
        run_env.update(env)
        return subprocess.run([sys.executable, os.path.join(self.repo.plugin_bin, "agent_watch.py"), "--all",
                               "--follow", "--max", "12"], cwd=self.repo.dir, env=self.repo._env(run_env),
                              capture_output=True, text=True, timeout=60)

    def test_a_lost_only_the_follower_logged_is_signalled_by_the_next_watch(self):
        self.lock()
        self.task("alpha")
        self.on_task_read("alpha", {2: "DONE PASS alpha"})
        self.exited("term_alpha", from_read=6)
        env = {"AGENT_WATCH_FOLLOW_MAX": "8", "AGENT_WATCH_INTERVAL_S": "0.2"}
        self.run_all(real=True, env=env)
        log = self.wait_log("WATCH MAX all")
        self.assertIn("WATCH LOST alpha", log)
        self.assertEqual(self.status()["tasks"]["alpha"]["lost"], [])
        self.reset_reads("term_alpha")
        self.exited("term_alpha", from_read=1)
        second = self.text(self.run_all(real=True, env={"AGENT_WATCH_FOLLOW_MAX": "0"}))
        self.assertTrue([l for l in self.watch_lines(second) if l.startswith("WATCH LOST alpha")], second)

    def seed_status(self, flag):
        """A status file the follower may write to (its pid is this test's), with the reporting watch's saved flag."""
        task = {} if flag is None else {"no_tm_lost": flag}
        self.write_status({"pid": os.getpid(), "started": "2026-11-30 10:00", "sweep": "2026-11-30 10:00",
                           "interval_min": 5, "tasks": {"alpha": task} if task else {}, "orphans": [], "slots": []})

    def run_follower(self):
        r = self.follower(AGENT_WATCH_PARENT=str(os.getpid()), AGENT_RUNTIME="orca")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def next_watch_lost(self):
        text = self.text(self.run_all(real=True, env={"AGENT_WATCH_FOLLOW_MAX": "0"}, max_sweeps="3"))
        return [l for l in self.watch_lines(text) if l.startswith("WATCH LOST alpha")], text

    def test_a_no_tm_pane_loss_only_the_follower_saw_is_signalled_by_the_next_watch(self):
        self.lock()
        self.task("alpha", launch=False)
        self.todo("alpha")
        self.seed_status(None)
        self.assertIn("WATCH LOST alpha: no task manager pane", self.run_follower())
        self.assertFalse(self.status()["tasks"]["alpha"].get("no_tm_lost"))
        lost, text = self.next_watch_lost()
        self.assertEqual(lost, ["WATCH LOST alpha: no task manager pane"], text)

    def test_a_no_tm_pane_loss_reported_then_back_and_lost_again_in_the_follower_is_signalled_again(self):
        self.lock()
        self.task("alpha")
        self.todo("alpha")
        self.seed_status(True)          # the reporting watch said the first loss
        state = self.repo.path("agent_state.txt")
        self.hook("term_alpha", '[ "$1" = "3" ] && { sed -i.bak "/^LAUNCH/d" %s; rm -rf "$(dirname "$0")"; }\n'
                  % sh_quote(state))
        log = self.run_follower()
        self.assertIn("WATCH LOST alpha: no task manager pane", log)
        self.assertFalse(self.status()["tasks"]["alpha"].get("no_tm_lost"))
        lost, text = self.next_watch_lost()
        self.assertEqual(lost, ["WATCH LOST alpha: no task manager pane"], text)

    def test_a_no_tm_pane_loss_already_reported_and_still_lost_in_the_follower_stays_quiet_in_the_next_watch(self):
        self.lock()
        self.task("alpha", launch=False)
        self.todo("alpha")
        self.seed_status(True)
        self.assertNotIn("WATCH LOST alpha", self.run_follower())
        self.assertTrue(self.status()["tasks"]["alpha"]["no_tm_lost"])
        lost, text = self.next_watch_lost()
        self.assertEqual(lost, [], text)

    def test_a_stall_only_the_follower_logged_is_signalled_by_the_next_watch(self):
        self.lock()
        self.task("alpha", frames=[STILL])
        self.on_task_read("alpha", {2: two("DONE PASS alpha", "TELL 1234abcd [Opus 5.5 xhigh] | 2026-11-30 10:00")})
        env = {"AGENT_WATCH_FOLLOW_MAX": "8", "AGENT_WATCH_INTERVAL_S": "0.2"}
        self.run_all(real=True, env=env)
        log = self.wait_log("WATCH MAX all")
        self.assertIn("WATCH STALL alpha", log)
        self.assertEqual(self.status()["tasks"]["alpha"]["stall"], "")
        second = self.text(self.run_all(real=True, env={"AGENT_WATCH_FOLLOW_MAX": "0"}, max_sweeps="8"))
        self.assertTrue([l for l in self.watch_lines(second) if l.startswith("WATCH STALL alpha")], second)

    def test_a_follower_ends_when_a_newer_watch_took_the_status_file(self):
        self.lock()
        self.task("alpha")
        body = ('[ "$1" = "3" ] && python3 -c "import json;p=%r;d=json.load(open(p));d[\'pid\']=%d;'
                'json.dump(d,open(p,\'w\'))"\n' % (self.status_path, os.getpid()))
        self.hook("term_alpha", body)
        r = self.follower()
        self.assertNotIn("WATCH MAX all", r.stdout + r.stderr)
        self.assertIn("follower ends", r.stdout)

    def test_a_follower_ends_when_the_main_manager_is_gone(self):
        self.write(self.repo.path(".git", "agent_main.lock"), "%d 2026-11-30 10:00 - -\n" % dead_pid())
        self.task("alpha")
        r = self.follower()
        self.assertNotIn("WATCH MAX all", r.stdout + r.stderr)
        self.assertIn("follower ends", r.stdout)


if __name__ == "__main__":
    unittest.main()
