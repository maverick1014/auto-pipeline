"""The watch and `agent-file.sh tell` in the `terminal` runtime (requirements/terminal-parity.md, section C): task
managers in Terminal.app windows. The windows are the fakes of tests/terminalhelp.py; orca is a stub that must never
be called here."""

import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
BIN = os.path.join(os.path.dirname(HERE), "bin")
if BIN not in sys.path:
    sys.path.insert(0, BIN)

import agent_board  # noqa: E402
import agent_watch  # noqa: E402
import agent_watchfile  # noqa: E402
import test_agent_board as tb  # noqa: E402
from terminalhelp import Windows  # noqa: E402
from watchhelp import ENV, STILL, AllCase, dead_pid, idle, moving, sha8  # noqa: E402

SIG = "[Opus 5.5 xhigh]"


class WindowCase(Windows, AllCase):
    def setUp(self):
        super().setUp()
        self.stub_terminal()

    def tm(self, name="alpha", wid=812, tty="ttys904", pid=None, **kw):
        """A task whose task manager runs in a Terminal window; returns the task."""
        handle = self.window(wid, tty, **kw)
        t = self.task(name, launch=False, git=True, pane=handle)
        self.launch("tm-pane", name, handle, pid=pid)
        return t

    def sweep(self, n="6", env=None):
        run_env = dict(self.term_env, AGENT_WATCH_FOLLOW_MAX="0")
        run_env.update(env or {})
        text = self.text(self.run_all(max_sweeps=n, env=run_env))
        self.assertEqual(self.repo.calls(), [], "orca was called")
        self.assertEqual([self.typed(w) for w in os.listdir(os.path.join(self.term_dir, "win")) if self.typed(w)], [])
        return text


class TestWatchRunsInWindows(WindowCase):
    def test_a_question_wakes(self):
        self.tm(frames=moving())
        self.sweep("1")
        self.append_state("alpha", "QUESTION: port?")
        self.assertEqual(self.one_watch(self.sweep()), "WATCH SIGNAL alpha: QUESTION: port?")
        self.assertEqual(self.status()["tasks"]["alpha"]["pane"], "terminal:812:ttys904")

    def test_the_setting_terminal_runs_the_watch_too(self):
        self.repo.set_conf("runtime", "terminal")
        self.tm(frames=moving())
        env = {k: v for k, v in self.term_env.items() if k != "AGENT_RUNTIME"}
        env["AGENT_WATCH_INTERVAL_S"] = "0"
        r = self.repo.run("agent-watch.sh", "--all", "--max", "1", env=env, cwd=self.repo.dir)
        self.assertOk(r)
        self.assertIn("alpha ok", self.text(r))

    def test_the_stage_is_carried_into_the_todo_line(self):
        self.todo("alpha")
        self.tm(frames=moving())
        self.append_state("alpha", "STAGE alpha: tests | since 2026-11-25 09:00")
        self.sweep("2")
        self.assertIn(" | stage tests since ", self.todo_line("alpha"))

    def test_a_screen_that_does_not_change_is_a_stall(self):
        self.tm(frames=[STILL])
        self.assertEqual(self.one_watch(self.sweep("10")), "WATCH STALL alpha: no change")

    def test_an_idle_prompt_is_a_stall(self):
        self.tm(frames=[idle(i) for i in range(1, 12)])
        self.assertEqual(self.one_watch(self.sweep("10")), "WATCH STALL alpha: idle prompt")

    def assertLost(self, text, why):
        watch = self.one_watch(text)
        self.assertTrue(watch.startswith("WATCH LOST alpha: pane exited ("), watch)
        self.assertIn(why, watch)
        line = self.after(text, watch)[0]
        self.assertTrue(line.startswith("  relaunch alpha: "), line)
        self.assertRegex(line, r"agent-runtime\.sh launch .*claude --resume 'alpha Task Manager'")
        self.assertIn(self.tasks["alpha"]["path"], line)
        self.assertNotIn("orca", line)

    def test_a_session_that_ended_is_lost_though_its_window_is_open(self):
        self.todo("alpha")
        self.tm(frames=moving())
        self.put(812, "ended_from", "2")
        self.assertLost(self.sweep(), "ended")

    def test_a_window_that_is_gone_is_lost(self):
        for name in ("closed", "another tab"):
            with self.subTest(name):
                self.setUp()
                self.todo("alpha")
                self.tm(frames=moving())
                self.sweep("1")
                if name == "closed":
                    self.shut(812)
                else:
                    self.put(812, "tty", "ttys977")
                self.assertLost(self.sweep(), "gone")

    def test_a_busy_terminal_is_a_failed_read_not_a_loss(self):
        self.tm(frames=moving())
        self.put(812, "busy", "2")
        text = self.sweep("5")
        self.assertEqual(self.one_watch(text), "WATCH MAX all")
        self.assertIn("alpha fail ", text)

    def test_the_newest_launch_record_names_the_window(self):
        self.tm(frames=moving())
        self.launch("tm-pane", "alpha", self.window(813, "ttys913", frames=moving()), since="2026-11-25 09:00")
        self.sweep("1")
        self.assertEqual(self.status()["tasks"]["alpha"]["pane"], "terminal:813:ttys913")
        self.shut(812)
        self.assertEqual(self.one_watch(self.sweep("3")), "WATCH MAX all")

    def test_a_live_window_counts_though_its_launcher_is_gone(self):
        self.tm(frames=moving(), pid=dead_pid())
        self.assertIn("alpha ok", self.sweep("1"))

    def test_a_task_with_no_window_is_not_watched(self):
        self.task("alpha", launch=False)
        self.sweep("2")
        st = self.status()["tasks"]["alpha"]
        self.assertEqual((st["watched"], st["why"]), (False, "no task manager pane"))

    def test_a_task_on_another_machine_is_not_watched(self):
        self.todo("far", ENV, "/remote/far")
        self.sweep("2")
        self.assertFalse(self.status()["tasks"]["far"]["watched"])


class TestWhereAWatchRuns(tb.WatchBoardCase):
    """The board warns "no watch" only where a watch can run: orca and terminal, not plain or cloud."""

    def no_watch(self, setting="auto", orca=None, **env):
        with mock.patch.dict(os.environ, env), mock.patch.object(agent_watchfile, "conf_value", return_value=setting), \
                mock.patch.object(agent_watchfile.shutil, "which", return_value=orca):
            for k in ("AGENT_RUNTIME", "CLAUDE_CODE_REMOTE", "TERM_PROGRAM"):
                if k not in env:
                    os.environ.pop(k, None)
            return agent_watchfile.no_watch_runtime(self.repo.dir)

    def test_a_watch_runs_in_terminal_mode(self):
        app = {"TERM_PROGRAM": "Apple_Terminal", "AGENT_RUNTIME_OS": "Darwin"}
        self.assertFalse(self.no_watch(AGENT_RUNTIME="terminal"))
        self.assertFalse(self.no_watch("terminal"))
        self.assertFalse(self.no_watch(**app))
        self.assertTrue(self.no_watch(AGENT_RUNTIME_OS="Linux", TERM_PROGRAM="Apple_Terminal"))
        self.assertTrue(self.no_watch(TERM_PROGRAM="vscode", AGENT_RUNTIME_OS="Darwin"))
        self.assertTrue(self.no_watch("plain", **app))
        self.assertTrue(self.no_watch(CLAUDE_CODE_REMOTE="true", **app))

    def test_the_board_warns_in_terminal_mode_as_under_orca(self):
        under_orca = self.status_of()
        self.repo.set_conf("runtime", "terminal")
        self.repo.no_orca()
        self.assertEqual(self.status_of(), under_orca)
        self.assertNotEqual(under_orca, self.st("running"))


class TestPromptAdviceForAWindow(tb.WatchBoardCase):
    """A Terminal window has no orca: the advice on its permission prompt names the script that types there."""
    lang = "en"
    HANDLE = "terminal:812:ttys904"

    def assertWindowAdvice(self, text):
        self.assertIn("answer it yourself", text)
        self.assertIn("agent-runtime.sh type", text)
        self.assertNotIn("orca", text.lower())
        self.assertNotIn("agent_prompt_blocked", text)

    def test_the_board_warning(self):
        for pane, window in ((self.HANDLE, True), ("term_x", False)):
            with self.subTest(pane=pane):
                e = tb.task_entry(self.alpha, changed="2026-11-02 14:58", confirmed="2026-11-02 14:58", pane=pane)
                e["prompt"] = "2026-11-02 14:20"
                self.watch(tasks={"alpha": e})
                warn = [l for l in agent_board.board_warnings(self.repo.dir, "/p", tb.NOW) if "blocked on prompt" in l]
                self.assertEqual(len(warn), 1, warn)
                if window:
                    self.assertWindowAdvice(warn[0])
                else:
                    self.assertIn("orca terminal send", warn[0])

    def test_the_watch_signal(self):
        with mock.patch.object(agent_watch, "terminal_mode", return_value=True):
            self.assertWindowAdvice(agent_watch.prompt_advice(True))
        with mock.patch.object(agent_watch, "terminal_mode", return_value=False):
            self.assertIn("orca terminal send", agent_watch.prompt_advice(True))


class TestTellAWindow(WindowCase):
    def tell(self, msg=SIG + " hello", ok=True):
        r = self.repo.run("agent-file.sh", "tell", "alpha", msg, timeout=90, cwd=self.repo.dir,
                          env=dict(self.term_env, AGENT_FAKE_NOW="2026-11-30 09:30", AGENT_TELL_ECHO_S="1",
                                   AGENT_TELL_IDLE_S="2", AGENT_TELL_ACK_S="1"))
        self.assertEqual(r.returncode, 0 if ok else 1, r.stdout + r.stderr)
        self.assertEqual(self.repo.calls(), [], "orca was called")
        return r.stdout

    def pointer(self, msg=SIG + " hello"):
        s = sha8(msg)
        return "%s TELL %s: read the TELL %s block at the end of agent_state.txt and act on it" % (SIG, s, s)

    def test_the_block_is_filed_and_the_pointer_is_typed_once(self):
        self.tm()
        self.assertIn("TELL OK alpha %s" % sha8(SIG + " hello"), self.tell())
        self.assertEqual(self.typed(812), [self.pointer()])
        self.assertIn("END TELL %s" % sha8(SIG + " hello"), self.state_text("alpha"))

    def test_only_the_newest_window_of_the_task_gets_it(self):
        self.tm()
        self.launch("tm-pane", "alpha", self.window(813, "ttys913"), since="2026-11-25 09:00")
        self.tell()
        self.assertEqual((self.typed(812), self.typed(813)), ([], [self.pointer()]))

    def not_idle(self):
        out = self.tell(ok=False)
        self.assertIn("pane not idle", out)
        self.assertIn("(block is in the file)", out)
        self.assertEqual(self.typed(812), [])
        self.assertEqual(self.state_text("alpha").count("END TELL %s" % sha8(SIG + " hello")), 1)

    def test_a_running_turn_gets_no_pointer(self):
        self.tm()
        self.put(812, "above", "\u23fa Bash(sleep 100)\n\u273b Working\u2026 (12s \u00b7 esc to interrupt)\n")
        self.not_idle()

    def test_a_box_with_text_in_it_gets_no_pointer(self):
        self.tm()
        self.put(812, "box", "half a sentence of the human")
        self.not_idle()

    def test_a_dialog_with_no_input_box_gets_no_pointer(self):
        self.tm(frames=[["Do you want to proceed?", "\u276f 1. Yes", "  2. No"]])
        self.not_idle()

    def no_pane(self):
        self.assertIn("TELL FAIL alpha %s: no pane" % sha8(SIG + " hello"), self.tell(ok=False))
        self.assertEqual(self.typed(812), [])

    def test_a_window_whose_session_ended_is_no_pane(self):
        # the last screen of the session still shows an input box: text typed there would run in the shell
        self.tm(claude=False)
        self.no_pane()

    def test_a_closed_window_is_no_pane(self):
        self.tm()
        self.shut(812)
        self.no_pane()

    def test_a_window_with_another_tab_in_front_is_no_pane(self):
        self.tm()
        self.put(812, "tty", "ttys977")
        self.no_pane()

    def test_a_session_that_ends_after_the_look_gets_nothing_typed(self):
        self.tm()
        self.put(812, "ended_from", "1")
        self.tell(ok=False)
        self.assertEqual(self.typed(812), [])

    def test_a_pointer_not_on_the_screen_counts_by_its_ack(self):
        t = self.tm()
        self.put(812, "drop", "2")
        self.put(812, "hook.sh", "echo 'ACK %s' >> '%s'\n" % (sha8(SIG + " hello"), t["state"]))
        self.assertIn("TELL OK alpha", self.tell())
        self.assertEqual(len(self.typed(812)), 1)

    def test_a_pointer_that_never_shows_is_a_fail(self):
        self.tm()
        self.put(812, "drop", "9")
        self.assertIn("pointer not seen (block is in the file)", self.tell(ok=False))


if __name__ == "__main__":
    unittest.main()
