"""ceo-survives-resume: `claude --resume` of the CEO session re-binds the registry to the new pid.

CONTRACT (bin/agent-ceo.sh resume, the SessionStart hook with matcher "resume"; stdin the hook JSON)
- source "resume", payload session_id == the registered session, registered pid dead: pid and pid_start are re-bound
  (history list appended when the registry has one); one line "CEO re-bound after resume (same session <id8>)".
- Another session id, or any source but resume: silent, nothing written (the owner's assign is still needed).
- Registered pid alive (another process): refused, one line, nothing written.
- Words relayed by the re-bound CEO verify as before ("by: CEO order (owner words)").
- The session id is read from stdin only: an argument is refused, and the guard blocks an agent's call of `resume`.
"""
import json
import os
import signal
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
from test_agent_owner_order import ago  # noqa: E402
from test_ceo_words import BY, ORDER, CeoWordsCase, ceo_msg, lstart  # noqa: E402

SID = "s-ceo"
LONG_AGO = "2000-01-01 00:00"


class ResumeCase(CeoWordsCase):

    def setUp(self):
        super().setUp()
        self.old = self.dead_pid()
        self.new = self.pid                      # the resumed claude process (a live sleeper)

    def dead_pid(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        time.sleep(0.2)
        self.dead_start, pid = lstart(p.pid), p.pid
        os.kill(pid, signal.SIGKILL)
        p.wait()
        return pid

    def reg_dead(self, **over):
        self.register(pid=self.old, session=SID, pid_start=self.dead_start, **over)

    def reg(self):
        with open(os.path.join(self.home, ".auto-pipeline", "ceo.json")) as fh:
            return json.load(fh)

    def resume(self, sid=SID, source="resume", args=()):
        data = {"session_id": sid, "source": source, "hook_event_name": "SessionStart", "cwd": self.sender}
        return self.repo.run("agent-ceo.sh", "resume", *args, cwd=self.sender, stdin=json.dumps(data),
                             env=self.env({"CLAUDE_PID": self.new}))


class TestResume(ResumeCase):

    def test_same_session_dead_pid_is_re_bound_with_one_line(self):
        self.reg_dead()
        r = self.resume()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(), "CEO re-bound after resume (same session %s)" % SID[:8])
        d = self.reg()
        self.assertEqual((d["pid"], d["pid_start"]), (int(self.new), lstart(self.new)))
        self.assertEqual((d["session"], d["repo"]), (SID, "/Users/x/maverick-ai"))

    def test_the_history_gets_a_line_when_the_registry_has_one(self):
        self.reg_dead(history=["assigned"])
        self.resume()
        h = self.reg()["history"]
        self.assertEqual(h[0], "assigned")
        self.assertIn("re-bound after resume", h[1])

    def test_a_new_session_id_is_not_re_bound(self):
        self.reg_dead()
        before = self.reg()
        r = self.resume(sid="s-other")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, ""))
        self.assertEqual(self.reg(), before)

    def test_a_start_that_is_not_a_resume_is_not_re_bound(self):
        self.reg_dead()
        before = self.reg()
        for source in ("startup", "clear", "compact", None):
            with self.subTest(source=source):
                self.assertEqual(self.resume(source=source).stdout.strip(), "")
                self.assertEqual(self.reg(), before)

    def test_a_live_old_pid_is_refused(self):
        live = self.sleeper("other")
        self.register(pid=live, session=SID)
        before = self.reg()
        r = self.resume()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len(r.stdout.strip().splitlines()), 1)
        self.assertIn("still alive", r.stdout)
        self.assertEqual(self.reg(), before)

    def test_no_registry_is_silent(self):
        r = self.resume()
        self.assertEqual((r.returncode, r.stdout.strip()), (0, ""))
        self.assertFalse(os.path.exists(os.path.join(self.home, ".auto-pipeline", "ceo.json")))

    def test_a_forged_session_id_by_argument_is_refused(self):
        self.reg_dead()
        before = self.reg()
        for args in ((SID,), ("--session", SID)):
            with self.subTest(args=args):
                r = self.resume(sid="s-other", args=args)
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertEqual(self.reg(), before)

    def test_the_guard_blocks_an_agent_call_of_resume(self):
        import agent_guard
        self.assertTrue(agent_guard._assign_hit("agent-ceo.sh", ["resume"]))
        self.assertTrue(agent_guard._assign_hit("bash", ["/p/bin/agent-ceo.sh", "resume"]))
        self.assertTrue(agent_guard._wrapped_assign(["env", "X=1", "/p/bin/agent-ceo.sh", "resume"]))


class TestRelayedWordsAfterResume(ResumeCase):

    def test_words_of_the_re_bound_ceo_verify(self):
        self.reg_dead(assigned=LONG_AGO)
        self.resume()
        self.write([ceo_msg(ORDER, ago(0), self.new)])
        r = self.verify(ORDER)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(BY, self.out_lines(r))

    def test_words_of_the_old_pid_do_not_verify_after_the_re_bind(self):
        self.reg_dead(assigned=LONG_AGO)
        self.resume()
        self.write([ceo_msg(ORDER, ago(0), self.old)])
        r = self.verify(ORDER)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertNotIn(BY, r.stdout)

    def test_a_forged_resume_leaves_the_words_unverified(self):
        self.reg_dead(assigned=LONG_AGO)
        self.resume(sid="s-other")
        self.write([ceo_msg(ORDER, ago(0), self.new)])
        self.assertEqual(self.verify(ORDER).returncode, 1)


if __name__ == "__main__":
    unittest.main()
