"""dogfood-trial-memory-retire and dogfood-ceo-plugin-version-check: the rule text (owner 2026-12-17, 2026-12-15)."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as fh:
        return fh.read()


class TestRulesText(unittest.TestCase):
    def test_checks_carries_the_batch_end_rule(self):
        t = read("rules", "checks.md")
        self.assertIn("one full run at batch end", t)
        self.assertIn("2026-12-17", t)
        self.assertNotIn("owner 1A 2026-11-25", t)

    def test_merge_step_9_carries_it(self):
        t = [l for l in read("skills", "merge", "SKILL.md").splitlines() if l.startswith("9. Batch")][0]
        self.assertIn("owner 2026-12-17", t)
        self.assertIn("one full run at batch end", t)

    def test_no_trial_text_left(self):
        for f in (("rules", "checks.md"), ("rules", "tests.md"), ("skills", "merge", "SKILL.md")):
            self.assertNotRegex(read(*f), r"(?i)trial: related tests only|until he ends the trial")

    def test_ceo_checks_the_plugin_version_before_first_contact(self):
        t = read("rules", "ceo.md")
        line = [l for l in t.splitlines() if "same plugin version" in l]
        self.assertEqual(len(line), 1)
        self.assertIn("before first contact", line[0].lower())
        self.assertIn("2026-12-15", line[0])
        self.assertIn("agent-version.sh running", line[0])
        with open(os.path.join(ROOT, "bin", "agent-version.sh"), encoding="utf-8") as fh:
            self.assertRegex(fh.read(), r"(?m)^\s*running\)")   # the named command exists


if __name__ == "__main__":
    unittest.main()
