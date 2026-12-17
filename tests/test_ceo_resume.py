"""ceo-survives-resume (final design): a resume NEVER re-binds the CEO by itself; it prints a hint.

Why: an agent can launch `claude --resume <id>` in many ways (by name, by --continue, through Orca, reparented to
tmux, with a spoofed CLAUDE_PID); only the owner's own typed assign record proves his words.

CONTRACT
- agent-start.sh on a SessionStart with source resume, the session id equal to the registered CEO session, the
  registered pid dead: one hint line (start part and rules block) telling the owner to type the assign command once. The
  registry file is not changed. The slash text is built from parts in the script.
- A resume of any other session, or a startup of the CEO session, prints no such hint; no registry: nothing.
- The guard blocks a Bash command that names ceo.json or the registered session id together with a claude launch
  (claude --resume / -r, claude -p, any claude word) or `orca terminal create`; a plain grep of agent-start.sh for
  "resume" is allowed.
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
from test_ceo_words import CeoWordsCase, lstart  # noqa: E402

SID = "s-ceo-resume-1234"
HINT = "CEO: this session was resumed and its CEO process is gone; the owner types /auto-pipeline:assign-ceo once here to re-bind it"


class ResumeCase(CeoWordsCase):

    def setUp(self):
        super().setUp()
        self.old = self.dead_pid()

    def dead_pid(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        time.sleep(0.2)
        self.dead_start, pid = lstart(p.pid), p.pid
        os.kill(pid, signal.SIGKILL)
        p.wait()
        return pid

    def reg_dead(self, **over):
        self.register(pid=self.old, session=SID, pid_start=self.dead_start, **over)

    def reg_path(self):
        return os.path.join(self.home, ".auto-pipeline", "ceo.json")

    def raw(self):
        with open(self.reg_path(), "rb") as fh:
            return fh.read()

    def start(self, *args, sid=SID, source="resume"):
        hook = json.dumps({"cwd": self.repo.dir, "session_id": sid, "source": source})
        return self.repo.run("agent-start.sh", *args, stdin=hook,
                             env={"CLAUDE_PID": self.pid, "CLAUDE_CODE_SESSION_ID": sid})


class TestResumeHint(ResumeCase):

    def test_a_resume_of_the_ceo_session_prints_the_hint_and_writes_nothing(self):
        self.reg_dead()
        before = self.raw()
        for args in ((), ("--rules",)):
            with self.subTest(args=args):
                r = self.start(*args)
                self.assertIn(HINT, r.stdout)
                self.assertEqual(r.stdout.count("CEO: this session was resumed"), 1)
        self.assertEqual(self.raw(), before)
        self.assertNotIn("CEO WATCH", self.start().stdout)

    def test_a_resume_of_another_session_prints_nothing(self):
        self.reg_dead()
        before = self.raw()
        r = self.start(sid="s-other-session-9999")
        self.assertNotIn("resumed", r.stdout)
        self.assertNotIn("assign-ceo", r.stdout)
        self.assertEqual(self.raw(), before)

    def test_a_startup_of_the_ceo_session_has_no_resume_hint(self):
        self.reg_dead()
        self.assertNotIn("this session was resumed", self.start(source="startup").stdout)

    def test_no_registry_prints_nothing(self):
        r = self.start()
        self.assertNotIn("CEO", r.stdout)
        self.assertFalse(os.path.exists(self.reg_path()))

    def test_a_live_ceo_session_resume_has_no_hint(self):
        self.register(session=SID)
        self.assertNotIn("this session was resumed", self.start().stdout)


class TestGuardBlocksAgentLaunch(ResumeCase):
    """The guard reads the registry of its HOME; the tests point HOME at the fake one."""

    def blocked(self, command):
        import agent_guard
        old = os.environ.get("HOME")
        os.environ["HOME"] = self.home
        try:
            return agent_guard.ceo_resume_block(command)
        finally:
            os.environ["HOME"] = old

    def test_the_command_forms_are_blocked(self):
        self.reg_dead()
        for cmd in ("claude -p --resume %s 'hi'" % SID,
                    "cd /tmp && claude -r %s" % SID,
                    "claude --resume $(jq -r .session ~/.auto-pipeline/ceo.json)",
                    "orca terminal create --command \"claude --resume %s\"" % SID,
                    "orca terminal create --command 'cat ~/.auto-pipeline/ceo.json'",
                    "cat ~/.auto-pipeline/ceo.json; claude -p hi"):
            with self.subTest(cmd=cmd):
                self.assertTrue(self.blocked(cmd), cmd)

    def test_ordinary_commands_stay_allowed(self):
        self.reg_dead()
        for cmd in ("claude --resume other-session-id-1234", "orca terminal create --command 'claude'",
                    "cat ~/.auto-pipeline/ceo.json", "ls", "bin/agent-ceo.sh show",
                    "grep -n resume bin/agent-start.sh", "echo '{\"source\":\"resume\"}' | bin/agent-start.sh"):
            with self.subTest(cmd=cmd):
                self.assertFalse(self.blocked(cmd), cmd)


if __name__ == "__main__":
    unittest.main()
