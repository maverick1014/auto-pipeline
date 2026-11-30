"""tell-send (requirements/tell-send.md, B11): tell finds its pane by handle and judges by the ACK/STAGE line.

Run with the fake orca of tests/watchhelp.py (echo panes; echo/<h>/hook.sh runs after every send).
"""

import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from watchhelp import ENV, AllCase, dead_pid, sha8  # noqa: E402

NOW = "2026-11-30 09:30"
SIG = "[Opus 5.5 xhigh]"


class TellSendCase(AllCase):
    def tell(self, task, msg, env=None):
        run_env = {"AGENT_RUNTIME": "orca", "AGENT_FAKE_NOW": NOW, "AGENT_TELL_ECHO_S": "1",
                   "AGENT_TELL_IDLE_S": "2", "AGENT_TELL_ACK_S": "1"}
        run_env.update(env or {})
        return self.repo.run("agent-file.sh", "tell", task, msg, env=run_env, timeout=90, cwd=self.repo.dir)

    def sends_to(self, handle):
        return [c for c in self.terminal_calls("send") if self.opt(c, "--terminal") == handle]

    def ack_hook(self, handle, state_path, line_for):
        """After every send to the pane, append the receiver's line (line_for is the text) to its state file."""
        self.write(os.path.join(self.d, "echo", handle, "hook.sh"),
                   "printf '%%s\\n' %s >> '%s'\n" % ("'" + line_for + "'", state_path))


class TestTellFindsPane(TellSendCase):
    def test_1_a_launch_record_with_a_dead_pid_still_finds_its_live_pane(self):
        t = self.task("alpha", echo=True, git=True, launch=False)
        self.launch("tm-pane", "alpha", "term_alpha", pid=dead_pid())
        s = sha8(SIG + " hello")
        r = self.tell("alpha", SIG + " hello")
        self.assertOk(r)
        self.assertIn("TELL OK alpha %s" % s, r.stdout)
        self.assertEqual(len(self.sends_to("term_alpha")), 1)

    def test_2_an_untitled_orphaned_but_connected_pane_of_the_worktree_counts(self):
        t = self.task("alpha", echo=True, git=True, launch=False)
        self.terminals([{"handle": "term_alpha", "title": "", "worktreePath": t["path"],
                         "orphaned": True, "connected": True}])
        s = sha8(SIG + " hello")
        r = self.tell("alpha", SIG + " hello")
        self.assertOk(r)
        self.assertIn("TELL OK alpha %s" % s, r.stdout)
        self.assertEqual(len(self.sends_to("term_alpha")), 1)

    def test_3_a_disconnected_pane_is_no_pane_and_tell_still_prints_a_fail_line(self):
        t = self.task("alpha", echo=True, git=True, launch=False)
        self.terminals([{"handle": "term_alpha", "title": "", "worktreePath": t["path"],
                         "orphaned": True, "connected": False}])
        r = self.tell("alpha", SIG + " hello")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("tell: no pane for alpha: ", r.stderr)
        self.assertIn("TELL FAIL alpha %s: no pane" % sha8(SIG + " hello"), r.stdout)
        self.assertEqual(self.terminal_calls("send"), [])

    def test_3b_the_shell_pane_of_a_remote_task_is_not_taken_for_its_tm(self):
        # a remote task, no LAUNCH records at all, an untitled list: the TM is the only non-shell terminal
        t = self.task("rem", env=ENV, echo=True, launch=False)
        self.terminals([{"handle": t["pane"], "title": "", "worktreePath": t["path"], "orphaned": True,
                         "connected": True},
                        {"handle": t["shell"], "title": "rem shell", "worktreePath": t["path"]}], env=ENV)
        self.launch("shell-pane", "rem", t["shell"], ENV)
        self.launch("tm-pane", "rem", t["pane"], ENV, pid=dead_pid())
        r = self.tell("rem", SIG + " hello")
        self.assertOk(r)
        self.assertEqual(len(self.sends_to(t["pane"])), 1)


class TestTellIdle(TellSendCase):
    def test_4_a_pane_that_never_gets_idle_gets_no_pointer(self):
        t = self.task("alpha", echo=True, git=True)
        self.write(os.path.join(self.d, "pane", "term_alpha", "idle_timeout"), "")
        s = sha8(SIG + " hello")
        before = self.state_text("alpha")
        r = self.tell("alpha", SIG + " hello")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("TELL FAIL alpha %s: pane not idle" % s, r.stdout)
        self.assertIn("(block is in the file)", r.stdout)
        self.assertEqual(self.sends_to("term_alpha"), [])
        self.assertEqual(self.state_text("alpha").count("END TELL %s" % s), 1)
        self.assertTrue(self.state_text("alpha").startswith(before))

    def test_4b_the_idle_wait_is_one_total_across_both_attempts(self):
        self.task("alpha", echo=True, git=True)
        self.write(os.path.join(self.d, "pane", "term_alpha", "idle_timeout"), "")
        start = time.time()
        r = self.tell("alpha", SIG + " hello", env={"AGENT_TELL_IDLE_S": "3"})
        took = time.time() - start
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertLess(took, 5.5, took)
        self.assertRegex(r.stdout, r"pane not idle after [23]s")

    def test_5_a_busy_screen_gets_no_pointer(self):
        self.task("alpha", echo=True, git=True)
        self.write(os.path.join(self.d, "echo", "term_alpha", "buf"),
                   "⏺ Bash(sleep 100)\n✻ Working… (12s · esc to interrupt)\n")
        r = self.tell("alpha", SIG + " hello")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("pane not idle", r.stdout)
        self.assertEqual(self.sends_to("term_alpha"), [])


class TestTellAck(TellSendCase):
    """Delivery = the pointer on the screen OR a line `ACK <sha8>` (that sha) after the LAST `END TELL <sha8>`."""

    def test_6_a_screen_miss_with_ack_sha_after_the_block_is_ok_and_sent_once(self):
        t = self.task("alpha", echo=True, git=True)
        self.echo_pane("term_alpha", drop=2)
        s = sha8(SIG + " hello")
        self.ack_hook("term_alpha", t["state"], "ACK " + s)
        r = self.tell("alpha", SIG + " hello")
        self.assertOk(r)
        self.assertEqual(r.stdout.strip().splitlines()[-1], "TELL OK alpha %s" % s)
        self.assertEqual(len(self.sends_to("term_alpha")), 1)

    def test_7_an_unrelated_stage_line_is_not_delivery(self):
        t = self.task("alpha", echo=True, git=True)
        self.echo_pane("term_alpha", drop=2)
        self.ack_hook("term_alpha", t["state"], "STAGE alpha: tests | since 2026-11-30 09:31")
        r = self.tell("alpha", SIG + " hello")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("pointer not seen", r.stdout)

    def test_7a_an_ack_of_another_sha_is_not_delivery(self):
        t = self.task("alpha", echo=True, git=True)
        self.echo_pane("term_alpha", drop=2)
        self.ack_hook("term_alpha", t["state"], "ACK 00000000")
        r = self.tell("alpha", SIG + " hello")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("pointer not seen", r.stdout)

    def test_7b_a_remote_ack_sha_is_read_through_the_shell_pane(self):
        t = self.task("rem", env=ENV, echo=True)
        self.echo_pane(t["pane"], env=ENV, drop=2)
        s = sha8(SIG + " hello")
        self.ack_hook(t["pane"], t["real"] + "/agent_state.txt", "ACK " + s)
        r = self.tell("rem", SIG + " hello")
        self.assertOk(r)
        self.assertIn("TELL OK rem %s" % s, r.stdout)
        self.assertEqual(len(self.sends_to(t["pane"])), 1)

    def test_7c_a_remote_unrelated_stage_is_not_delivery(self):
        t = self.task("rem", env=ENV, echo=True)
        self.echo_pane(t["pane"], env=ENV, drop=2)
        self.ack_hook(t["pane"], t["real"] + "/agent_state.txt", "STAGE rem: tests | since 2026-11-30 09:31")
        r = self.tell("rem", SIG + " hello")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    def test_8_lost_twice_and_no_ack_is_a_real_fail(self):
        self.task("alpha", echo=True, git=True)
        self.echo_pane("term_alpha", drop=2)
        s = sha8(SIG + " hello")
        r = self.tell("alpha", SIG + " hello")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("TELL FAIL alpha %s: pointer not seen (block is in the file)" % s, r.stdout)
        self.assertEqual(len(self.sends_to("term_alpha")), 2)

    def test_9_an_older_ack_line_before_the_block_does_not_count(self):
        s = sha8(SIG + " hello")
        self.task("alpha", echo=True, git=True)
        self.append_state("alpha", "ACK " + s)
        self.echo_pane("term_alpha", drop=2)
        r = self.tell("alpha", SIG + " hello")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("pointer not seen", r.stdout)

    def test_10_the_same_message_told_twice_never_counts_the_first_ack(self):
        t = self.task("alpha", echo=True, git=True)
        s = sha8(SIG + " hello")
        self.assertOk(self.tell("alpha", SIG + " hello"))
        self.append_state("alpha", "ACK " + s, "STAGE alpha: tests | since 2026-11-30 09:31")
        # the second tell: the old pointer scrolled away, the pane is busy
        self.write(os.path.join(self.d, "echo", "term_alpha", "buf"),
                   "⏺ Bash(sleep 100)\n✻ Working… (12s · esc to interrupt)\n")
        self.repo.clear_calls()
        r = self.tell("alpha", SIG + " hello")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("TELL FAIL alpha %s" % s, r.stdout)
        self.assertEqual(self.sends_to("term_alpha"), [])

    def test_10b_the_same_message_told_twice_with_a_dropped_pointer_fails(self):
        t = self.task("alpha", echo=True, git=True)
        s = sha8(SIG + " hello")
        self.assertOk(self.tell("alpha", SIG + " hello"))
        self.append_state("alpha", "ACK " + s)
        self.echo_pane("term_alpha", drop=2)
        r = self.tell("alpha", SIG + " hello")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("TELL FAIL alpha %s: pointer not seen" % s, r.stdout)


class TestTellWrongPane(TellSendCase):
    def test_11_an_exited_only_terminal_is_no_pane(self):
        t = self.task("alpha", git=True, launch=False)
        self.write(os.path.join(self.d, "screens", "term_alpha", "exited_from"), "1")
        self.terminals([{"handle": "term_alpha", "title": "", "worktreePath": t["path"],
                         "orphaned": True, "connected": True}])
        r = self.tell("alpha", SIG + " hello")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("TELL FAIL alpha %s: no pane" % sha8(SIG + " hello"), r.stdout)
        self.assertNotIn("not idle", r.stdout)
        self.assertEqual(self.terminal_calls("send"), [])

    def test_12_a_running_terminal_that_is_not_claude_code_is_no_pane(self):
        t = self.task("alpha", echo=True, git=True, launch=False)
        self.write(os.path.join(self.d, "echo", "term_alpha", "buf"), "maverick@pc2 wt % ls\nREADME.md\n$ \n")
        self.terminals([{"handle": "term_alpha", "title": "", "worktreePath": t["path"],
                         "orphaned": True, "connected": True}])
        r = self.tell("alpha", SIG + " hello")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("TELL FAIL alpha %s: no pane" % sha8(SIG + " hello"), r.stdout)
        self.assertEqual(self.terminal_calls("send"), [])


if __name__ == "__main__":
    unittest.main()
