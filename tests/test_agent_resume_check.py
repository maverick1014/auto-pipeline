"""The resume check after an auto clear or a compaction: bin/agent-resume-check.sh, bin/agent_resume.py, its three
callers (agent-autoclear.sh, agent-reload.sh, the compaction hook of agent-start.sh), its marks on the board, and the
Terminal.app route.

Stub orca, stub osascript, a temp HOME and a temp git dir; no real pane, no real window, no real watch status file.
"""

import json
import os
import subprocess
import sys
import time
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
BIN = os.path.join(os.path.dirname(HERE), "bin")
if BIN not in sys.path:
    sys.path.insert(0, BIN)

import test_agent_autoclear as ac  # noqa: E402
import test_agent_board as tb  # noqa: E402
import test_agent_context as tc  # noqa: E402

NOW, HANDLE, SAVE, CONT = ac.NOW, ac.HANDLE, ac.SAVE, ac.CONT
RULE = "─" * 60
FAST = {"AGENT_RESUME_OFF": "", "AGENT_RESUME_WINDOW_S": "1", "AGENT_RESUME_SAMPLE_S": "0.2",
        "AGENT_RESUME_LATE_LOOKS": "0"}
FOOTER = "  ⏵⏵ bypass permissions on (shift+tab to cycle)"
WINDOW = "terminal:77:ttys012"     # the window id and the tty of the session in its tab 1
BUSY = ("⏺ Reading agent_state.txt", "✻ Working… (3s · esc to interrupt)")


def screen(top=("⏺ Done.",), box="", footer=FOOTER):
    """A pane read: the text above the input box, the box, the status line under it."""
    tail = list(top) + ["", RULE, "❯" + (" " + box if box else ""), RULE, footer]
    return {"ok": True, "result": {"terminal": {"handle": HANDLE, "status": "running", "source": "screen",
                                                "tail": tail}}}


class CheckCase(ac.ClearCase):
    script = "agent-resume-check.sh"

    def setUp(self):
        super().setUp()
        self.osa_log = os.path.join(self.repo.base, "osa.log")
        self.repo.stub_tool("osascript", '#!/bin/bash\nprintf "%%s\\n" "$*" >> "%s"\nexit 0\n' % self.osa_log)
        self.set_read_default(screen())
        self.write_state(["ROLE: x", "progress saved | 2026-11-20 11:58"])

    def check(self, *more, spawned=True, after="clear", env=None):
        args = [HANDLE, "s1", "--after", after] + (["--spawned"] if spawned else []) + list(more)
        full = dict(FAST, AGENT_FAKE_NOW=NOW)
        full.update(env or {})
        return self.assertOk(self.repo.run("agent-resume-check.sh", "run", *args, env=full, timeout=60))

    def on_send(self, data):
        """The pane shows `data` once anything was typed into it."""
        self.stub_file("after.json", data)
        self.stub_file("send_hook.sh", 'cp "$ORCA_STUB_DIR/after.json" "$ORCA_STUB_DIR/read_default.json"\n')

    def osa(self):
        if not os.path.exists(self.osa_log):
            return ""
        with open(self.osa_log) as fh:
            return fh.read()

    def lines_of(self, word):
        return [l for l in self.state_lines() if word in l]


class TestMovement(CheckCase):
    def test_a_busy_pane_is_resumed_and_nothing_is_said(self):
        before = self.state_lines()
        self.set_reads(screen())
        self.set_read_default(screen(BUSY))
        self.check()
        self.assertEqual(self.sends(), [])
        self.assertEqual(self.state_lines(), before)
        self.assertEqual(self.osa(), "")

    def test_new_text_above_the_box_is_movement(self):
        self.set_reads(screen())
        self.set_read_default(screen(("⏺ Done.", "⏺ I read the state file, next is step 4.")))
        self.check()
        self.assertEqual(self.sends(), [])

    def test_a_new_state_line_is_movement(self):
        env = dict(FAST, AGENT_FAKE_NOW=NOW, AGENT_RESUME_WINDOW_S="4")
        proc = self.repo.popen("agent-resume-check.sh", "run", HANDLE, "s1", "--after", "clear", "--spawned", env=env)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        self.assertTrue(self.wait_for(lambda: "read" in self.verbs(), 10))
        with open(self.state_path, "a") as fh:
            fh.write("STEP 4: workers started | 2026-11-20 12:01\n")
        proc.wait(timeout=30)
        self.assertEqual(self.sends(), [])
        self.assertEqual(self.lines_of("RESUME"), [])

    def test_a_ticking_status_line_is_no_movement(self):
        self.set_reads(*[screen(footer="  alpha 40%% 12:%02d" % i) for i in range(1, 40)])
        self.on_send(screen(BUSY))
        self.stub_file("send_hook.sh", 'rm -f "$ORCA_STUB_DIR"/read[0-9]*.json\n'
                                       'cp "$ORCA_STUB_DIR/after.json" "$ORCA_STUB_DIR/read_default.json"\n')
        self.check()
        self.assertEqual(self.sends(), [CONT])

    def test_the_guards_own_lines_are_no_movement(self):
        import agent_resume
        base = {"screen": ["a"], "state": ["x"]}
        for line in ("AUTO CLEAR done | d", "RESUME RESENT after clear | d", "CONTEXT /compact queued: 9 tokens | d"):
            self.assertFalse(agent_resume.moved(base, {"screen": ["a"], "state": ["x", line]}), line)
        self.assertTrue(agent_resume.moved(base, {"screen": ["a"], "state": ["x", "STEP 5"]}))


class TestResend(CheckCase):
    def test_no_movement_sends_the_continue_text_once_more(self):
        self.on_send(screen(BUSY))
        self.check()
        self.assertEqual(self.sends(), [CONT])
        self.assertEqual(self.lines_of("RESUME RESENT"), ["RESUME RESENT after clear | %s" % NOW])
        self.assertEqual(self.lines_of("RESUME FAILED"), [])
        self.assertEqual(self.osa(), "")

    def test_still_nothing_is_a_question_and_an_owner_notice(self):
        self.check(after="compact")
        self.assertEqual(self.sends(), [CONT], "one re-send, never two")
        failed = self.lines_of("RESUME FAILED")
        self.assertEqual(len(failed), 1, self.state_lines())
        self.assertTrue(failed[0].startswith("QUESTION: RESUME FAILED after compact: "), failed[0])
        self.assertTrue(failed[0].endswith(" | " + NOW), failed[0])
        self.assertEqual(self.osa().count("display notification"), 1, self.osa())

    def test_a_failed_notice_never_hides_the_question_line(self):
        self.repo.stub_tool("osascript", "#!/bin/bash\nexit 1\n")
        self.check()
        self.assertEqual(len(self.lines_of("QUESTION: RESUME FAILED")), 1)

    def test_text_in_the_box_is_never_typed_over(self):
        self.set_read_default(screen(box="wait, one more"))
        self.check()
        self.assertEqual(self.sends(), [])
        self.assertEqual(len(self.lines_of("QUESTION: RESUME FAILED")), 1)

    def test_a_human_who_just_typed_is_not_interrupted(self):
        # the owner reads an answer in a session that was compacted meanwhile: no text of ours until the quiet setting
        self.goal_t.write([ac.oo.owner("let me read this", ac.ago(10))])
        env = dict(FAST, AGENT_FAKE_NOW=NOW, CLAUDE_CONFIG_DIR=self.goal_t.cfg, TZ="UTC")
        proc = self.repo.popen("agent-resume-check.sh", "run", HANDLE, "s1", "--after", "compact", "--spawned", env=env)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        time.sleep(4)
        self.assertEqual(self.sends(), [])
        self.assertEqual(self.lines_of("RESUME"), [])
        self.goal_t.write([ac.oo.owner("let me read this", ac.ago(40))])
        self.assertTrue(self.wait_for(lambda: self.sends() == [CONT], 20), self.sends())
        proc.wait(timeout=30)

    def test_a_gone_pane_is_told_with_its_code(self):
        self.set_read_default({"ok": False, "error": {"code": "terminal_not_found"}})
        self.check()
        self.assertEqual(self.sends(), [])
        self.assertIn("terminal_not_found", self.lines_of("QUESTION: RESUME FAILED")[0])


class TestALateMovement(CheckCase):
    def test_it_answers_the_question_so_the_mark_and_the_wait_end(self):
        # an open QUESTION: line also stops the watch from calling a stall: it must not stay after the session went on
        env = dict(FAST, AGENT_FAKE_NOW=NOW, AGENT_RESUME_LATE_LOOKS="30")
        proc = self.repo.popen("agent-resume-check.sh", "run", HANDLE, "s1", "--after", "clear", "--spawned", env=env)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        self.assertTrue(self.wait_for(lambda: self.lines_of("RESUME FAILED"), 20), self.state_lines())
        self.set_read_default(screen(BUSY))
        proc.wait(timeout=30)
        self.assertEqual(self.state_lines()[-1], "ANSWER: RESUME OK after clear | %s" % NOW)
        self.assertEqual(self.sends(), [CONT], "looking on never types")


    def test_a_new_compaction_replaces_a_check_that_only_looks_on(self):
        env = dict(FAST, AGENT_FAKE_NOW=NOW, AGENT_RESUME_LATE_LOOKS="60")
        pidfile = self.repo.path(".git", "agent_resume_%s.pid" % HANDLE)

        def start():
            self.assertOk(self.repo.run("agent-resume-check.sh", "start", HANDLE, "s1", "--after", "compact",
                                        "--spawned", env=env))
            with open(pidfile) as fh:
                pid = int(fh.read())
            self.addCleanup(self.end, pid)
            return pid

        first = start()
        self.assertTrue(self.wait_for(lambda: self.lines_of("RESUME FAILED"), 20), self.state_lines())
        self.assertTrue(self.wait_for(lambda: start() != first, 10), "the old check kept the pane")
        self.assertTrue(self.wait_for(lambda: not self.lives(first), 10), "two checks look at one pane")
        self.assertTrue(self.wait_for(lambda: len(self.sends()) == 2, 20), self.sends())

    @staticmethod
    def lives(pid):
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    def end(self, pid):
        if self.lives(pid):
            os.kill(pid, 15)


class TestASessionThatWaitsIsNotPushed(CheckCase):
    def quiet(self, *lines):
        self.write_state(["ROLE: x"] + list(lines))
        before = self.state_lines()
        self.check()
        self.assertEqual(self.sends(), [], lines)
        self.assertEqual(self.state_lines(), before, lines)

    def test_an_open_question(self):
        self.quiet("QUESTION: which port? | 2026-11-20 11:50")

    def test_a_reported_task(self):
        self.quiet("=== REPORT ===", "DONE PASS goal-x")

    def test_a_running_background_agent(self):
        self.set_read_default(screen(("⏺ Waiting for 2 background agents to finish",)))
        self.quiet("STEP 4: workers | 2026-11-20 11:50")

    def test_a_background_shell_alone_does_not_hide_a_stuck_session(self):
        # a main manager's watch is always such a shell
        shell = "⏺ Done. 1 shell still running"
        self.set_read_default(screen((shell,)))
        self.on_send(screen((shell,) + BUSY))
        self.check()
        self.assertEqual(self.sends(), [CONT])

    def test_an_answered_question_is_work_again(self):
        self.write_state(["QUESTION: which port? | d", "ANSWER: 80 | d"])
        self.on_send(screen(BUSY))
        self.check()
        self.assertEqual(self.sends(), [CONT])


class TestAnOpenOwnerQuestionExcusesOnlyASessionThatWentOn(CheckCase):
    """resume-check-open-question: the main manager's open owner question (agent_ask.txt) is no excuse for a session
    that did not resume after the clear."""

    def ask_open(self):
        with open(self.repo.path(".git", "agent_ask.txt"), "w") as fh:
            fh.write("Q1 | open | 2026-11-20 10:00 | which way?\n")

    def test_no_activity_since_the_clear_is_pushed_and_reported(self):
        self.ask_open()
        self.check(spawned=False)
        self.assertEqual(len(self.sends()), 1, self.sends())
        self.assertIn("CLEARED: continue from agent_state.txt", self.sends()[0])
        self.assertEqual(len(self.lines_of("QUESTION: RESUME FAILED")), 1, self.state_lines())
        self.assertEqual(self.osa().count("display notification"), 1, self.osa())

    def test_a_session_that_wrote_state_and_then_asked_is_left_waiting(self):
        self.ask_open()
        env = dict(FAST, AGENT_FAKE_NOW=NOW, AGENT_RESUME_WINDOW_S="4")
        proc = self.repo.popen("agent-resume-check.sh", "run", HANDLE, "s1", "--after", "clear", env=env)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        self.assertTrue(self.wait_for(lambda: "read" in self.verbs(), 10))
        with open(self.state_path, "a") as fh:
            fh.write("STEP 4: asked the owner which way | 2026-11-20 12:01\n")
        proc.wait(timeout=30)
        self.assertEqual(self.sends(), [])
        self.assertEqual(self.lines_of("RESUME"), [])
        self.assertEqual(self.osa(), "")


class TestTheMainManagersWatch(CheckCase):
    def status(self, pid):
        with open(self.repo.path(".git", "agent_watch.json"), "w") as fh:
            json.dump({"pid": pid, "sweep": NOW, "interval_min": 5, "tasks": {}}, fh)

    def test_moving_with_a_live_watch_is_resumed(self):
        self.status(os.getpid())
        self.set_reads(screen())
        self.set_read_default(screen(BUSY))
        self.check(spawned=False)
        self.assertEqual(self.sends(), [])

    def test_moving_without_a_watch_gets_the_restart_step(self):
        self.status(999999)
        self.set_reads(screen())
        self.set_read_default(screen(("⏺ Done.", "⏺ Hello.")))
        self.check(spawned=False)
        self.assertEqual(len(self.sends()), 1, self.sends())
        self.assertIn("agent-watch.sh --all", self.sends()[0])
        self.assertIn("the watch is not running", self.lines_of("QUESTION: RESUME FAILED")[0])


class TestTheThreeRoutes(CheckCase):
    def test_after_the_auto_clear(self):
        self.pause()
        self.assertOk(self.repo.run("agent-autoclear.sh", HANDLE, "s1", "--spawned",
                                    env=dict(FAST, AGENT_FAKE_NOW=NOW, AGENT_RESUME_WINDOW_S="4"), timeout=60))
        self.assertTrue(self.wait_for(lambda: self.lines_of("RESUME FAILED"), 40), self.state_lines())
        self.assertEqual(self.sends(), [SAVE, "/clear", CONT, CONT])

    def test_a_cleared_session_whose_box_never_empties_is_told(self):
        # the waiter waits on for the empty box, the cleared session has no continue text yet
        self.pause()
        self.stub_file("after.json", screen(box="Try a question"))
        self.stub_file("send_hook.sh", '[ "$1" = /clear ] && cp "$ORCA_STUB_DIR/after.json" '
                                       '"$ORCA_STUB_DIR/read_default.json"\nexit 0\n')
        proc = self.repo.popen("agent-autoclear.sh", HANDLE, "s1", "--spawned", env=dict(FAST, AGENT_FAKE_NOW=NOW))
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        self.assertTrue(self.wait_for(lambda: self.lines_of("RESUME FAILED after clear"), 30), self.state_lines())
        self.assertEqual(self.sends(), [SAVE, "/clear"])
        proc.terminate()
        proc.wait(timeout=20)

    def test_after_a_failed_auto_clear(self):
        self.pause()
        self.stub_file("send_fail", {"ok": False, "error": {"code": "send_refused"}})
        self.repo.run("agent-autoclear.sh", HANDLE, "s1", "--spawned", env=dict(FAST, AGENT_FAKE_NOW=NOW), timeout=60)
        self.assertTrue(self.wait_for(lambda: self.lines_of("RESUME FAILED"), 20), self.state_lines())
        self.assertIn("send_refused", self.lines_of("RESUME FAILED")[0])

    def test_the_first_compaction_is_checked_too(self):
        # 2026-12-24: a task manager was compacted while idle and sat there until a human typed
        t0 = time.time()
        self.assertOk(self.hook("compact", env=dict(FAST, AGENT_FAKE_NOW=NOW)))
        self.assertLess(time.time() - t0, 10, "the hook must not wait for the check")
        self.assertTrue(self.wait_for(lambda: self.lines_of("RESUME FAILED"), 20), self.state_lines())
        self.assertEqual(self.sends(), [CONT])

    def test_a_later_compaction_with_an_open_goal_is_checked_too(self):
        # the clear is skipped under an open /goal (owner rule), the session must not sit there unseen
        self.pause()
        self.goal_t.write([ac.goal_cmd(ac.ago(50)), ac.goal_status(False, ac.ago(49))])
        env = dict(FAST, AGENT_FAKE_NOW=NOW, CLAUDE_CONFIG_DIR=self.goal_t.cfg)
        self.assertOk(self.hook("compact", env=dict(env, AGENT_RESUME_OFF="1")))
        self.assertOk(self.hook("compact", env=env))
        self.assertTrue(self.wait_for(lambda: self.lines_of("RESUME FAILED"), 20), self.state_lines())
        self.assertEqual(len(self.lines_of("AUTO CLEAR skipped: this chat has an open /goal")), 1)
        self.assertEqual(self.sends(), [CONT])

    def test_one_check_per_pane(self):
        env = dict(FAST, AGENT_FAKE_NOW=NOW, AGENT_RESUME_WINDOW_S="3")
        for _ in range(2):
            self.assertOk(self.repo.run("agent-resume-check.sh", "start", HANDLE, "s1", "--after", "compact",
                                        "--spawned", env=env))
        self.assertTrue(self.wait_for(lambda: self.lines_of("RESUME FAILED"), 30), self.state_lines())
        time.sleep(1)
        self.assertEqual(self.sends(), [CONT])

    def test_a_plain_session_and_a_worker_get_no_check(self):
        self.assertOk(self.hook("compact", runtime="plain", handle=None, env=dict(FAST)))
        self.assertOk(self.hook("compact", sid="w1", env=dict(FAST, AGENT_ROLE="worker")))
        time.sleep(2.5)
        self.assertEqual(self.sends(), [])

    def pause(self):
        self.repo.stub_tool("sleep", '#!/bin/bash\n[ "$1" = 30 ] && exec /bin/sleep 0.05\nexec /bin/sleep "$@"\n')


class TestBesideALiveAutoClear(CheckCase):
    """The auto clear waiter and the check can wait for the same quiet moment: only one of them types."""

    def setUp(self):
        super().setUp()
        path = os.path.join(self.repo.base, "agent-autoclear.sh")
        with open(path, "w") as fh:
            fh.write("while :; do /bin/sleep 0.2; done\n")
        self.waiter_proc = subprocess.Popen(["/bin/bash", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.end_waiter)
        with open(self.pid_file(), "w") as fh:
            fh.write("%d\n" % self.waiter_proc.pid)

    def end_waiter(self):
        if self.waiter_proc.poll() is None:
            self.waiter_proc.kill()
        self.waiter_proc.wait()
        if os.path.exists(self.pid_file()):
            os.remove(self.pid_file())

    def start_check(self):
        env = dict(FAST, AGENT_FAKE_NOW=NOW, AGENT_RESUME_WINDOW_S="3")
        proc = self.repo.popen("agent-resume-check.sh", "run", HANDLE, "s1", "--after", "compact", "--spawned", env=env)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        time.sleep(4.5)      # past the first window, inside the second
        self.assertEqual(self.sends(), [], "the waiter types, not the check")
        self.assertEqual(self.lines_of("RESUME"), [])
        return proc

    def test_the_waiters_own_save_turn_is_movement(self):
        proc = self.start_check()
        self.set_read_default(screen(BUSY))
        proc.wait(timeout=30)
        self.assertEqual(self.sends(), [])
        self.assertEqual(self.lines_of("RESUME"), [])

    def test_a_waiter_that_ends_without_a_clear_leaves_it_to_the_check(self):
        self.start_check()
        self.end_waiter()
        self.assertTrue(self.wait_for(lambda: self.sends() == [CONT], 20), self.state_lines())

    def test_a_waiter_that_never_gets_on_is_told(self):
        proc = self.start_check()
        proc.wait(timeout=30)
        self.assertEqual(self.sends(), [])
        self.assertEqual(len(self.lines_of("QUESTION: RESUME FAILED after compact")), 1, self.state_lines())


class TestTheContextGuardRoute(tc.ContextCase):
    def test_a_typed_compact_is_followed_by_the_continue_text(self):
        self.transcript(tc.sa(200000))
        self.write_state()
        self.stop("orca", AGENT_ROLE="task-manager", **FAST)
        texts = [c[c.index("--text") + 1] for c in self.wait_sends(2)]
        self.assertEqual(texts[:2], ["/compact", CONT])


class TestTheCurrentPluginRoot(ac.TestWaiterWaitsForTheHuman):
    """An upgrade between the clear and the continue text: the text names the new root."""

    def install(self, version):
        d = os.path.join(self.t.cfg, "plugins", "cache", "auto-pipeline", "auto-pipeline", version, "bin")
        # agent-version.sh counts a folder as installed only when it holds bin/agent-start.sh
        return 'mkdir -p "%s"; touch "%s/agent-watch.sh" "%s/agent-start.sh"\n' % (d, d, d), d

    def test_the_continue_text_names_the_newest_root(self):
        self.t.write([ac.oo.owner("ok go", ac.ago(40))])
        make, folder = self.install("99.0.0")
        self.stub_file("send_hook.sh", '[ "$1" = /clear ] && { %s }\nexit 0\n' % make.replace("\n", "; "))
        self.assertOk(self.repo.run("agent-autoclear.sh", HANDLE, "s1", env=self.env(), timeout=60))
        self.assertIn(folder + "/agent-watch.sh --all", self.sends()[2])


for _name in [n for n in dir(ac.TestWaiterWaitsForTheHuman) if n.startswith("test_")]:
    setattr(TestTheCurrentPluginRoot, _name, None)     # only the new test runs here


class TestTheBoard(tb.WatchBoardCase):
    lang = "en"
    FAILED = "QUESTION: RESUME FAILED after clear: no movement in 5 min | 2026-11-02 14:40"

    def state(self, *lines, folder=None):
        with open(os.path.join(folder or self.alpha, "agent_state.txt"), "w") as fh:
            fh.write("".join(l + "\n" for l in lines))

    def entry(self, **kw):
        e = tb.task_entry(self.alpha, changed="2026-11-02 14:58", confirmed="2026-11-02 14:58")
        e.update(kw)
        self.watch(tasks={"alpha": e})

    def warns(self):
        import agent_board
        return agent_board.board_warnings(self.repo.dir, "/p", tb.NOW)

    def test_a_session_that_did_not_resume_is_red(self):
        self.entry()
        self.state("STEP 3", self.FAILED)
        self.assertIn("🔴 not resumed after clear 20 min", self.status_of())
        self.assertTrue([l for l in self.warns() if l.startswith("WARN not resumed alpha (20 min) -> ")], self.warns())

    def test_the_warn_hook_says_it_once_not_every_minute(self):
        self.entry()
        self.state("STEP 3", self.FAILED)
        with open(self.repo.path(".git", "agent_main.lock"), "w") as fh:
            fh.write("%s 2026-11-02 13:00 s1 term_m\n" % tb.MAIN_PID)
        stdin = json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "s1", "cwd": self.repo.dir,
                            "prompt": "go on"})
        said = []
        for now in ("2026-11-02 15:00", "2026-11-02 15:02"):
            r = self.repo.run("agent-board-warn.sh", stdin=stdin,
                              env={"AGENT_FAKE_NOW": now, "AGENT_FAKE_HOST": tb.HOST, "CLAUDE_PID": tb.MAIN_PID})
            said.append(self.assertOk(r))
        self.assertIn("WARN not resumed alpha (20 min)", said[0])
        self.assertEqual(said[1], "", "only the minutes changed")

    def test_a_failed_and_a_skipped_clear_are_shown(self):
        self.entry()
        self.state("AUTO CLEAR failed at step 1: terminal_not_found | 2026-11-02 14:40")
        self.assertIn("🔴 auto clear failed", self.status_of())
        self.state("AUTO CLEAR skipped: this chat has an open /goal | 2026-11-02 14:40")
        self.assertIn("auto clear skipped", self.status_of())

    def test_the_mark_goes_when_the_session_moves(self):
        self.entry()
        for line in (self.FAILED, "AUTO CLEAR failed at step 1: x | 2026-11-02 14:40",
                     "AUTO CLEAR skipped: x | 2026-11-02 14:40"):
            self.state(line, "STEP 4: workers | 2026-11-02 14:50")
            self.assertNotIn("clear", self.status_of(), line)

    def test_a_task_on_another_machine_is_red_through_the_watch(self):
        self.entry(resume=self.FAILED)
        self.assertIn("🔴 not resumed after clear 20 min", self.status_of())
        self.entry(resume="")
        self.assertNotIn("not resumed", self.status_of())

    def test_a_failed_clear_on_another_machine_is_red_through_the_watch(self):
        self.entry(resume="AUTO CLEAR failed at step 3: tab_changed | 2026-11-02 14:40")
        self.assertIn("🔴 auto clear failed", self.status_of())

    def test_a_skipped_clear_on_another_machine_is_plain_not_red(self):
        self.entry(resume="AUTO CLEAR skipped: no pane to type into, type /clear by hand | 2026-11-02 14:40")
        status = self.status_of()
        self.assertIn("auto clear skipped", status)
        self.assertNotIn("🔴", status)

    def test_an_old_status_file_without_the_field_has_no_mark(self):
        e = tb.task_entry(self.alpha, changed="2026-11-02 14:58", confirmed="2026-11-02 14:58")
        self.assertNotIn("resume", e)
        self.watch(tasks={"alpha": e})
        self.assertNotIn("clear", self.status_of())
        self.assertNotIn("not resumed", self.status_of())

    def test_the_main_managers_own_failure_is_a_warning(self):
        self.entry()
        self.state(self.FAILED, folder=self.repo.dir)
        self.assertTrue([l for l in self.warns() if l.startswith("WARN not resumed main manager (20 min) -> ")],
                        self.warns())


class TestTheWatchCarriesIt(unittest.TestCase):
    LINE = "QUESTION: RESUME FAILED after compact: no movement in 5 min | 2026-11-02 14:40"

    def test_only_an_open_resume_failure_is_kept(self):
        import agent_watch
        self.assertEqual(agent_watch.resume_flag(self.LINE, 1), self.LINE)
        self.assertEqual(agent_watch.resume_flag(self.LINE, 0), "", "answered")
        self.assertEqual(agent_watch.resume_flag("QUESTION: which port?", 1), "")

    def test_the_status_file_holds_it(self):
        import tempfile
        import agent_watch
        with tempfile.TemporaryDirectory() as d:
            ctx = types.SimpleNamespace(gitdir=d, status_path=os.path.join(d, "w.json"))
            engine = agent_watch.Engine(ctx, 1, 1, 1)
            task = agent_watch.Task(agent_watch.Target("alpha", "/x"))
            task.resume = self.LINE
            engine.tasks = {"alpha": task}
            engine.write_status()
            with open(ctx.status_path) as fh:
                self.assertEqual(json.load(fh)["tasks"]["alpha"]["resume"], self.LINE)


class TestTerminalApp(CheckCase):
    """The Terminal.app route by its script text and a stub osascript; a live window is a manual check."""

    def setUp(self):
        super().setUp()
        self.shown = os.path.join(self.repo.base, "window.txt")
        with open(self.shown, "w") as fh:
            fh.write("\n".join(screen()["result"]["terminal"]["tail"]))
        # the stub is a Terminal whose tab 1 of window 77 sits on the tty in tty.txt: a script that names another tty
        # gets AppleScript's error, one that names none is carried out, as the real one would be
        self.tty = os.path.join(self.repo.base, "tty.txt")
        self.moves = os.path.join(self.repo.base, "moves")      # exists: the tab is dragged away after the next text
        self.tab_is("ttys012")
        self.repo.stub_tool("osascript", """#!/bin/bash
now=$(cat "%s")
case "$*" in
  *"repeat with"*) echo 77; exit 0;;
  *"/dev/"*) case "$*" in *"/dev/$now\\""*) ;; *) echo "0:0: execution error: tab changed (1003)" >&2; exit 1;; esac;;
esac
printf "%%s\\n" "$*" >> "%s"
case "$*" in
  *"contents of"*) cat "%s";;
  *"do script"*) [ ! -f "%s" ] || echo ttys099 > "%s";;
esac
exit 0
""" % (self.tty, self.osa_log, self.shown, self.moves, self.tty))
        self.repo.stub_tool("sleep", '#!/bin/bash\n[ "$1" = 30 ] && exec /bin/sleep 0.05\nexec /bin/sleep "$@"\n')

    def tab_is(self, tty):
        with open(self.tty, "w") as fh:
            fh.write(tty + "\n")

    def typed(self):
        # the bare Return step (do script "") that type adds is no text
        return [l for l in self.osa().splitlines() if "do script" in l and 'do script ""' not in l]

    def clear(self):
        return self.repo.run("agent-autoclear.sh", WINDOW, "s1", "--spawned",
                             env={"AGENT_FAKE_NOW": NOW, "AGENT_RUNTIME": "terminal"}, timeout=60)

    def test_one_script_checks_the_tab_and_types(self):
        # one osascript call: no moment between the check and the text
        out = self.assertOk(self.repo.run("agent-runtime.sh", "osa", "type", "77", "ttys012", 'say "hi"'))
        self.assertIn('tty of tab 1 of window id 77 is "/dev/ttys012"', out)
        self.assertIn('do script "say \\"hi\\"" in tab 1 of window id 77', out)
        out = self.assertOk(self.repo.run("agent-runtime.sh", "osa", "read", "77", "ttys012"))
        self.assertIn('tty of tab 1 of window id 77 is "/dev/ttys012"', out)
        for bad in (("77; x", "ttys012", "hi"), ("77", 'ttys0" & x', "hi"), ("77", "", "hi"), ("77", "hi")):
            self.assertNotEqual(self.repo.run("agent-runtime.sh", "osa", "type", *bad).returncode, 0, bad)

    def test_a_moved_tab_gets_no_text_from_the_auto_clear(self):
        self.tab_is("ttys099")
        self.clear()
        self.assertEqual(self.typed(), [])
        self.assertEqual(self.state_lines()[-1], "AUTO CLEAR failed at step 1: tab_changed | %s" % NOW)

    def test_a_tab_dragged_away_after_the_save_prompt_is_never_cleared(self):
        open(self.moves, "w").close()
        self.clear()
        self.assertEqual(len(self.typed()), 1, self.osa())
        self.assertIn(SAVE, self.typed()[0])
        # type reads the box back with the tty check, so the moved tab is seen at the save prompt (step 2), not a step later
        self.assertEqual(self.state_lines()[-1], "AUTO CLEAR failed at step 2: tab_changed | %s" % NOW)

    def test_a_text_that_stays_in_the_box_is_failed_as_unsent_not_osascript_failed(self):
        import test_agent_terminal_submit as ts
        boxed = os.path.join(self.repo.base, "boxed.txt")
        with open(boxed, "w") as fh:
            fh.write("\n".join(ts.screen(["done"], SAVE)))
        # once a text script ran, the window shows that text in the input box for good
        self.repo.stub_tool("osascript", """#!/bin/bash
printf "%%s\\n" "$*" >> "%s"
case "$*" in
  *"repeat with"*) echo 77; exit 0;;
  *"contents of"*) if [ -f "%s.typed" ]; then cat "%s"; else cat "%s"; fi;;
  *"do script \\"AUTO"*) touch "%s.typed";;
esac
exit 0
""" % (self.osa_log, boxed, boxed, self.shown, boxed))
        self.clear()
        self.assertEqual(self.state_lines()[-1], "AUTO CLEAR failed at step 2: unsent | %s" % NOW)

    def test_a_moved_tab_gets_no_text_from_the_resume_check(self):
        self.tab_is("ttys099")
        self.assertOk(self.repo.run("agent-resume-check.sh", "run", WINDOW, "s1", "--after", "compact", "--spawned",
                                    env=dict(FAST, AGENT_FAKE_NOW=NOW), timeout=60))
        self.assertEqual(self.typed(), [])
        self.assertIn("tab changed", self.lines_of("QUESTION: RESUME FAILED")[0])

    def test_a_window_handle_without_its_tty_is_refused(self):
        r = self.repo.run("agent-autoclear.sh", "terminal:77", "s1", "--spawned",
                          env={"AGENT_FAKE_NOW": NOW, "AGENT_RUNTIME": "terminal"}, timeout=60)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.repo.run("agent-resume-check.sh", "run", "terminal:77", "s1", "--after", "compact", "--spawned",
                      env=dict(FAST, AGENT_FAKE_NOW=NOW), timeout=60)
        self.assertEqual(self.typed(), [])
        self.assertEqual(self.calls(), [], "no orca call for a window handle")

    def test_the_three_texts_reach_the_window(self):
        self.assertOk(self.clear())
        typed = self.typed()
        self.assertEqual(len(typed), 3, typed)
        for line, text in zip(typed, (SAVE, "/clear", CONT)):
            self.assertIn(text, line)
            self.assertIn("window id 77", line)
        self.assertEqual(self.state_lines()[-1], "AUTO CLEAR done | %s" % NOW)
        self.assertEqual(self.calls(), [], "no orca call")

    def test_text_in_the_box_is_never_typed_over(self):
        with open(self.shown, "w") as fh:
            fh.write("\n".join(screen(box="hello")["result"]["terminal"]["tail"]))
        proc = self.repo.popen("agent-autoclear.sh", WINDOW, "s1", "--spawned",
                               env={"AGENT_FAKE_NOW": NOW, "AGENT_RUNTIME": "terminal"})
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        self.assertTrue(self.wait_for(lambda: self.lines_of("input box not empty"), 15), self.state_lines())
        self.assertEqual(self.typed(), [])
        proc.terminate()
        proc.wait(timeout=20)

    def test_the_window_is_found_by_the_tty_of_its_first_tab(self):
        out = self.assertOk(self.repo.run("agent-runtime.sh", "osa", "window-of", "ttys012"))
        self.assertIn("tty of tab 1 of", out)
        self.assertIn("/dev/ttys012", out)
        self.assertNotEqual(self.repo.run("agent-runtime.sh", "osa", "window-of", 'x" & y').returncode, 0)

    def test_the_resume_check_reads_and_types_in_that_window(self):
        self.assertOk(self.repo.run("agent-resume-check.sh", "run", WINDOW, "s1", "--after", "compact",
                                    "--spawned", env=dict(FAST, AGENT_FAKE_NOW=NOW), timeout=60))
        self.assertEqual(len(self.typed()), 1, self.osa())
        self.assertIn(CONT, self.typed()[0])
        self.assertIn("window id 77", self.typed()[0])
        self.assertEqual(len(self.lines_of("QUESTION: RESUME FAILED after compact")), 1)
        self.assertEqual(self.calls(), [], "no orca call")

    def test_a_terminal_window_is_cleared_while_orca_runs_too(self):
        # Orca answers on this Mac, but this session sits in Terminal.app: no Orca pane handle
        self.repo.stub_tool("ps", '#!/bin/bash\ncase "$*" in *tty=*) echo ttys012;; *) exec /bin/ps "$@";; esac\n')
        env = {"TERM_PROGRAM": "Apple_Terminal", "AGENT_RUNTIME_OS": "Darwin", "AGENT_FAKE_NOW": NOW}
        self.assertOk(self.hook("compact", runtime=None, handle=None, env=env))
        out = self.assertOk(self.hook("compact", runtime=None, handle=None, env=env))
        self.assertIn(ac.LIMIT_PANE % 2, out.splitlines())
        self.assertTrue(self.wait_for(lambda: any(SAVE in l and "window id 77" in l for l in self.typed()), 20),
                        self.osa())
        self.assertEqual(self.lines_of("AUTO CLEAR skipped"), [])

    def test_nothing_is_typed_into_the_shell_of_an_ended_session(self):
        env = {"AGENT_FAKE_NOW": NOW, "AGENT_RUNTIME": "terminal", "AGENT_SESSION_PID": "999999"}
        self.repo.run("agent-autoclear.sh", WINDOW, "s1", "--spawned", env=env, timeout=60)
        self.assertEqual(self.typed(), [])
        self.assertEqual(self.state_lines()[-1], "AUTO CLEAR failed at step 1: session_ended | %s" % NOW)
        self.assertOk(self.repo.run("agent-resume-check.sh", "run", WINDOW, "s1", "--after", "compact",
                                    "--spawned", env=dict(FAST, **env), timeout=60))
        self.assertEqual(self.typed(), [])

    def test_no_window_leaves_a_hint_for_the_board(self):
        for _ in range(2):
            self.assertOk(self.hook("compact", runtime="plain", handle=None))
        self.assertEqual(len(self.lines_of("AUTO CLEAR skipped: no pane to type into, type /clear by hand")), 1,
                         self.state_lines())


if __name__ == "__main__":
    unittest.main()
