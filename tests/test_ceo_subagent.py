"""Main manager DECISION 2026-12-15 on the review's open question: a subagent of the CEO session carries the CEO pid,
so its own SendMessage would count as the owner's words. The CEO sends owner-word orders itself; its subagents never
message other sessions, and the guard enforces it where the payload tells.

CONTRACT (agent_guard, PreToolUse, tool SendMessage)
- The payload marks a subagent call with "agent_id" (and "agent_type"); the main thread's payload has neither (the
  recorded shape below, as the guard already reads it in find_role).
- When $HOME/.auto-pipeline/ceo.json names a live CEO whose "session" equals the payload's session_id, a SendMessage
  from a subagent (agent_id set) is blocked: exit 2, one stderr line containing "CEO" and "subagent", e.g.
  "BLOCK: a subagent of the CEO chat never messages other sessions (its message would carry the CEO's words); the
  CEO sends it itself".
- Allowed: the CEO's main thread; a subagent of any other session; no registry; a dead CEO; another tool of a
  subagent in the CEO session.
- The registry is read only when the file exists (core light).
- rules/ceo.md says the rule in one line (the CEO sends owner-word orders itself; its subagents never message other
  sessions).
"""

import json
import os
import subprocess
import sys
import tempfile
import shutil
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from test_agent_guard import GuardCase  # noqa: E402

CEO_SID = "s-ceo"


def lstart(pid):
    return subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                          env=dict(os.environ, LC_ALL="C")).stdout.strip()   # review round 2 D: C locale


class CeoSubagentCase(GuardCase):

    def setUp(self):
        super().setUp()
        self.fakehome = tempfile.mkdtemp(prefix="ceo_sub_home_")
        self.addCleanup(shutil.rmtree, self.fakehome, True)
        self.ceo = subprocess.Popen(["sleep", "120"])
        self.addCleanup(self.ceo.kill)

    def register(self, pid=None, session=CEO_SID):
        pid = pid or self.ceo.pid
        path = os.path.join(self.fakehome, ".auto-pipeline", "ceo.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            json.dump({"repo": self.repo.dir, "session": session, "pid": pid, "pid_start": lstart(pid),
                       "machine": "h", "assigned": "2026-12-15 14:30"}, fh)

    def send(self, session=CEO_SID, sub=True, tool="SendMessage"):
        payload = {"hook_event_name": "PreToolUse", "session_id": session, "tool_name": tool,
                   "tool_input": {"to": "other-repo Manager", "message": "merge board-eta now"},
                   "tool_use_id": "toolu_c1"}
        if tool == "Bash":
            payload["tool_input"] = {"command": "ls"}
        if sub:
            payload.update({"agent_id": "a038d8ee18e4ea335", "agent_type": "general-purpose"})
        return self.hook(payload, extra_env={"HOME": self.fakehome})

    def assertCeoBlocked(self, r):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        lines = r.stderr.strip().splitlines()
        self.assertEqual(len(lines), 1, r.stderr)
        self.assertIn("CEO", lines[0])
        self.assertIn("subagent", lines[0])

    def assertNotCeoBlocked(self, r):
        self.assertNotIn("subagent of the CEO", r.stderr)


class TestCeoSubagentSendMessage(CeoSubagentCase):

    def test_a_subagent_of_the_ceo_session_is_blocked(self):
        self.register()
        self.assertCeoBlocked(self.send())

    def test_the_ceo_main_thread_is_not(self):
        self.register()
        self.assertNotCeoBlocked(self.send(sub=False))

    def test_a_subagent_of_another_session_is_not(self):
        self.register()
        self.assertNotCeoBlocked(self.send(session="s-other"))

    def test_no_registry_or_a_dead_ceo_is_not(self):
        self.assertNotCeoBlocked(self.send())
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        self.register(pid=dead.pid)
        self.assertNotCeoBlocked(self.send())

    def test_another_tool_of_that_subagent_is_not(self):
        self.register()
        self.assertNotCeoBlocked(self.send(tool="Bash"))


class TestCeoSubagentRule(unittest.TestCase):

    def test_the_rule_line(self):
        with open(os.path.join(ROOT, "rules", "ceo.md"), encoding="utf-8") as fh:
            lines = [l for l in fh.read().splitlines() if "subagents never message other sessions" in l]
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("sends owner-word orders itself", lines[0])


if __name__ == "__main__":
    unittest.main()
