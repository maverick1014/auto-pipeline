"""transcript-retention examples: a verify whose transcript is gone refuses with one line naming the retention;
init warns when cleanupPeriodDays is below 2; the retention reader. (Audit window, promote and gate examples live in
test_permission_audit.py, test_agent_promote.py and test_agent_checks.py.)"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scripthelp import real_transcript  # noqa: E402


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="retention-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home")
        self.cfg = os.path.join(self.home, ".claude")
        os.makedirs(self.cfg)

    def settings(self, data):
        with open(os.path.join(self.cfg, "settings.json"), "w") as fh:
            json.dump(data, fh)

    def env(self):
        env = dict(os.environ, HOME=self.home, CLAUDE_CONFIG_DIR=self.cfg)
        env.pop("AGENT_RUNTIME", None)
        return env


class TestVerifyRefusal(Tmp):
    def verify(self):
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(repo, exist_ok=True)
        return subprocess.run([os.path.join(BIN, "agent-owner-order.sh"), "verify", "--repo", repo,
                               "--quote", "yes merge it and go live now"],
                              capture_output=True, text=True, env=self.env(), cwd=self.tmp)

    def test_missing_transcript_refuses_in_one_line_naming_the_retention(self):
        self.settings({"cleanupPeriodDays": 3})
        r = self.verify()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        lines = r.stdout.strip().splitlines()
        self.assertEqual(len(lines), 1, r.stdout)
        self.assertTrue(lines[0].startswith("OWNER ORDER not verified: no transcript for "), lines[0])
        self.assertIn("cleanupPeriodDays 3", lines[0])
        self.assertIn("idle more than 3 days", lines[0])

    def test_unset_retention_names_the_claude_default(self):
        r = self.verify()
        self.assertIn("cleanupPeriodDays 30", r.stdout)

    def test_transcript_without_the_words_is_not_found_and_names_it_too(self):
        self.settings({"cleanupPeriodDays": 2})
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(repo, exist_ok=True)
        proj = os.path.join(self.cfg, "projects", "".join(c if c.isalnum() else "-" for c in os.path.realpath(repo)))
        os.makedirs(proj)
        real_transcript(os.path.join(proj, "s1.jsonl"), [{}])
        r = self.verify()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len(r.stdout.strip().splitlines()), 1, r.stdout)
        self.assertIn("cleanupPeriodDays 2", r.stdout)


class TestNoDanglingSeparator(unittest.TestCase):
    def test_a_failing_retention_note_leaves_no_trailing_separator(self):
        sys.path.insert(0, BIN)
        import agent_owner_order as oo
        import agent_retention
        saved = agent_retention.line

        def boom(n=None):
            raise RuntimeError("x")
        agent_retention.line = boom
        try:
            text = oo.reason([], [], [], [], "/r", 24)                       # no folders: the "no transcript" line
            self.assertFalse(text.endswith("; ") or text.endswith(";"), text)
            text = oo.reason([], [], [], ["/f"], "/r", 24)                   # the "not found" line
            self.assertFalse(text.endswith(";") or text.endswith("; "), text)
        finally:
            agent_retention.line = saved


class TestRetentionReader(Tmp):
    def test_user_then_project_local_wins(self):
        sys.path.insert(0, BIN)
        import agent_retention
        old = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = self.cfg
        try:
            self.assertEqual(agent_retention.days(self.tmp), 30)
            self.settings({"cleanupPeriodDays": 7})
            self.assertEqual(agent_retention.days(self.tmp), 7)
            os.makedirs(os.path.join(self.tmp, ".claude"))
            local = os.path.join(self.tmp, ".claude", "settings.local.json")
            with open(local, "w") as fh:
                json.dump({"cleanupPeriodDays": 2}, fh)
            self.assertEqual(agent_retention.days(self.tmp), 2)
            self.settings({"cleanupPeriodDays": "x"})
            os.remove(local)
            self.assertEqual(agent_retention.days(self.tmp), 30)
        finally:
            if old is None:
                os.environ.pop("CLAUDE_CONFIG_DIR")
            else:
                os.environ["CLAUDE_CONFIG_DIR"] = old


class TestInitCleanup(Tmp):
    def init(self, *args):
        proj = os.path.join(self.tmp, "proj")
        os.makedirs(proj, exist_ok=True)
        subprocess.run(["git", "-C", proj, "init", "-q"], check=True, capture_output=True)
        return subprocess.run([os.path.join(BIN, "agent-init.sh"), "--user-settings", "yes", "--repo", proj, *args],
                              capture_output=True, text=True, env=self.env(), cwd=proj, stdin=subprocess.DEVNULL)

    def data(self):
        with open(os.path.join(self.cfg, "settings.json")) as fh:
            return json.load(fh)

    def test_init_warns_at_1_day(self):
        r = self.init("--cleanup-days", "1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("WARNING: cleanupPeriodDays is 1", r.stdout)
        self.assertEqual(self.data()["cleanupPeriodDays"], 1)

    def test_current_value_kept_by_default_and_warned_when_low(self):
        self.settings({"cleanupPeriodDays": 1, "other": True})
        r = self.init()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("WARNING: cleanupPeriodDays is 1", r.stdout)
        self.assertEqual(self.data()["cleanupPeriodDays"], 1)
        self.assertTrue(self.data()["other"])

    def test_unset_stays_unset_and_no_warning(self):
        r = self.init()
        self.assertNotIn("WARNING", r.stdout)
        self.assertNotIn("cleanupPeriodDays", self.data())

    def test_chosen_value_written_with_backup_and_diff(self):
        self.settings({"cleanupPeriodDays": 30})
        r = self.init("--cleanup-days", "7")
        self.assertEqual(self.data()["cleanupPeriodDays"], 7)
        self.assertIn("backup: ", r.stdout)
        self.assertIn('"cleanupPeriodDays": 7', r.stdout)
        self.assertNotIn("WARNING", r.stdout)

    def test_bad_value_refused_nothing_written(self):
        r = self.init("--cleanup-days", "abc")
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.cfg, "settings.json")))


if __name__ == "__main__":
    unittest.main()
