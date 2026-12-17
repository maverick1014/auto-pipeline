"""requirements/relay-verify.md 1, 4, 5: the start and the rules of the optional CEO.

CONTRACT
- The CEO reading line ("READ NOW (CEO): rules/ceo.md, then <the main manager's list>") comes only for the main
  manager session that is the live registered CEO ($HOME/.auto-pipeline/ceo.json: its session == this session id,
  its pid alive with the same start time). The old repo fact role=ceo alone no longer gives it.
- A main manager start in a repo that still has role=ceo and is not the registered CEO prints one line in the start
  part: "CEO: this repo still has the old role=ceo fact; to make this chat the CEO, the owner types
  /auto-pipeline:assign-ceo here".
- The registered CEO session whose process is gone (a restart) prints: "CEO: this chat was the CEO and its process is
  gone; the owner types /auto-pipeline:assign-ceo here to take it up again".
- No registry and no role=ceo fact: the start text is byte-identical to before (no CEO word in it).
- rules/ceo.md: read when this chat is the registered CEO; owner-word orders go only as cross-session messages
  (SendMessage), never typed into a pane; before a locked-tier item the CEO asks the owner in its own chat (production
  customer data, money, any delete of data or accounts, skipped checks, a product publish to production or a store);
  no grant, no --relayed-from relay of his words.
- rules/approval.md: one pointer line for receivers ("/auto-pipeline:assign-ceo", "rules/ceo.md", "by: CEO order").
- The start's quiz text no longer says the pane mode is capped.
"""

import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from test_agent_start import READ_MAIN, RULES_BLOCK_CAP, RulesCase, as_if_path  # noqa: E402

READ_CEO = READ_MAIN.replace("READ NOW (main manager): ", "READ NOW (CEO): rules/ceo.md, then ")
MIGRATE = ("CEO: this repo still has the old role=ceo fact; to make this chat the CEO, the owner types "
           "/auto-pipeline:assign-ceo here")
GONE = ("CEO: this chat was the CEO and its process is gone; the owner types /auto-pipeline:assign-ceo here to "
        "take it up again")


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def lstart(pid):
    return subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                          env=dict(os.environ, LC_ALL="C")).stdout.strip()   # review round 2 D: C locale


class CeoStartCase(RulesCase):

    def setUp(self):
        super().setUp()
        self.home = self.repo.fake_home()
        self.holder = subprocess.Popen(["sleep", "120"])
        self.addCleanup(self.holder.kill)

    def register(self, sid, pid=None, **over):
        pid = pid or self.holder.pid
        d = {"repo": self.repo.dir, "session": sid, "pid": pid, "pid_start": lstart(pid), "machine": "h",
             "assigned": "2026-12-15 14:30"}
        d.update(over)
        path = os.path.join(self.home, ".auto-pipeline", "ceo.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            json.dump(d, fh)

    def rules(self, source="startup", sid="s-rules", env=None):
        # the registered CEO process is the caller's claude pid unless a test says another (the env CLAUDE_PID is never trusted)
        return super().rules(source, sid, dict({"AGENT_FAKE_CLAUDE_PID": str(self.holder.pid)}, **(env or {})))

    def start_hook(self, source="startup", sid="s-rules", env=None):
        return super().start_hook(source, sid, dict({"AGENT_FAKE_CLAUDE_PID": str(self.holder.pid)}, **(env or {})))

    def conf(self, text):
        with open(self.repo.path("agent_repo.conf"), "w") as fh:
            fh.write(text)

    def last(self, out):
        return out.rstrip("\n").splitlines()[-1]


class TestCeoReadingLine(CeoStartCase):

    def test_the_registered_live_ceo_session_gets_the_ceo_line(self):
        self.register("s-ceo")
        self.assertEqual(self.last(self.rules(sid="s-ceo")), READ_CEO)

    def test_another_session_of_the_same_repo_does_not(self):
        self.register("s-ceo")
        self.assertEqual(self.last(self.rules(sid="s-other")), READ_MAIN)

    def test_the_old_fact_alone_does_not(self):
        self.conf("version=1\nrole=ceo\n")
        self.assertEqual(self.last(self.rules(sid="s-fact")), READ_MAIN)

    def test_a_ceo_whose_process_is_gone_does_not(self):
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        self.register("s-ceo", pid=dead.pid)
        self.assertEqual(self.last(self.rules(sid="s-ceo")), READ_MAIN)

    def test_the_ceo_block_stays_under_the_cap(self):
        """moved from test_agent_start.TestCeoRole (the old role=ceo fact no longer gives the line)."""
        for source in ("startup", "compact"):
            with self.subTest(source=source):
                self.register("s-ceo-" + source)
                out = self.rules(source, sid="s-ceo-" + source)
                self.assertEqual(self.last(out), READ_CEO)
                self.assertLessEqual(as_if_path(out, self.repo.plugin), RULES_BLOCK_CAP)

    def test_a_task_manager_never_does(self):
        self.register("s-ceo")
        out = self.rules(sid="s-ceo", env={"AGENT_ROLE": "task-manager"})
        self.assertTrue(self.last(out).startswith("READ NOW (task manager): "), self.last(out))


class TestCeoStartLines(CeoStartCase):

    def test_the_old_fact_prints_the_migrate_line(self):
        self.conf("version=1\nrole=ceo\n")
        out = self.start_hook(sid="s-mig")
        self.assertIn(MIGRATE, out.splitlines())

    def test_the_registered_ceo_does_not_get_the_migrate_line(self):
        self.conf("version=1\nrole=ceo\n")
        self.register("s-ceo")
        self.assertNotIn(MIGRATE, self.start_hook(sid="s-ceo").splitlines())

    def test_a_gone_ceo_session_is_told_how_to_take_it_up(self):
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        self.register("s-ceo", pid=dead.pid)
        self.assertIn(GONE, self.start_hook(sid="s-ceo").splitlines())

    def test_a_parallel_process_of_the_ceo_session_is_told_it_is_not_the_ceo(self):
        self.register("s-ceo")
        other = subprocess.Popen(["sleep", "120"])
        self.addCleanup(other.kill)
        env = {"AGENT_FAKE_CLAUDE_PID": str(other.pid)}
        out = self.start_hook(sid="s-ceo", env=env).splitlines()
        shared = "this session shares the CEO session id but is not the registered CEO process"
        self.assertEqual(out.count(shared), 1, out)
        self.assertFalse([l for l in out if l.startswith("CEO WATCH")], out)
        self.assertEqual(self.last(self.rules(sid="s-ceo", env=env)), READ_MAIN)
        self.assertNotIn(shared, self.start_hook(sid="s-ceo").splitlines())      # the real CEO is not told

    def test_no_ceo_no_word_of_it(self):
        out = self.start_hook(sid="s-plain") + self.rules(sid="s-plain2")
        self.assertNotIn("CEO", out)
        self.assertNotIn("assign-ceo", out)


class TestCeoRuleText(unittest.TestCase):

    def setUp(self):
        self.ceo = read("rules", "ceo.md")

    def test_read_when_is_the_registered_ceo(self):
        head = self.ceo.splitlines()[1]
        self.assertTrue(head.startswith("Read when:"), head)
        self.assertIn("/auto-pipeline:assign-ceo", head)
        self.assertNotIn("role=ceo", head)

    def test_orders_go_as_cross_session_messages(self):
        lines = [l for l in self.ceo.splitlines() if "SendMessage" in l]
        self.assertTrue(any("never" in l and "pane" in l for l in lines), lines)

    def test_the_locked_items_are_asked_in_the_ceo_chat_first(self):
        line = [l for l in self.ceo.splitlines() if "production customer data" in l]
        self.assertEqual(len(line), 1, line)
        for item in ("money", "delete of data or accounts", "skipped checks",
                     "product publish to production or a store", "asks the owner in its own chat"):
            self.assertIn(item, line[0])

    def test_no_grant_and_no_relayed_from(self):
        low = self.ceo.lower()
        self.assertNotIn("grant", low)
        self.assertNotIn("--relayed-from", self.ceo)

    def test_approval_points_receivers_at_it(self):
        lines = [l for l in read("rules", "approval.md").splitlines() if "assign-ceo" in l]
        self.assertEqual(len(lines), 1, lines)
        for part in ("rules/ceo.md", "by: CEO order"):
            self.assertIn(part, lines[0])

    def test_no_old_ceo_wiring_left(self):
        """review fix 6: the CEO is the registered chat; its words come as an attested cross-session message."""
        for rel in (("rules", "cross-repo.md"), ("rules", "map.md"), ("GLOSSARY.md",), ("rules", "ceo.md")):
            text = read(*rel)
            with self.subTest(file="/".join(rel)):
                self.assertNotIn("role=ceo", text)
                ceo_lines = [l for l in text.splitlines() if "CEO" in l]
                self.assertFalse([l for l in ceo_lines if "--relayed-from" in l], ceo_lines)
        for rel in (("rules", "cross-repo.md"), ("GLOSSARY.md",)):
            with self.subTest(names_the_registry="/".join(rel)):
                self.assertIn("/auto-pipeline:assign-ceo", read(*rel))

    def test_the_quiz_text_has_no_cap(self):
        self.assertNotIn("capped at the mode of the session", read("bin", "agent-start.sh"))


if __name__ == "__main__":
    unittest.main()
