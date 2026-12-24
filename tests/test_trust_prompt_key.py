"""The folder trust prompt is answered with Down + Return (ESC[B), never `1` (Claude Code 2.1.x menu is unnumbered)."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOWN = "\\x1b[B"


def text(*parts):
    with open(os.path.join(ROOT, *parts)) as fh:
        return fh.read()


class TrustPromptKey(unittest.TestCase):
    def line(self, word):
        lines = [l for l in text("skills", "dispatch", "SKILL.md").splitlines() if "trust prompt" in l and word in l]
        self.assertEqual(len(lines), 1)
        return lines[0]

    def test_orca_answer_is_down_plus_enter(self):
        self.assertIn("--text $'%s' --enter" % DOWN, self.line("orca terminal send"))

    def test_terminal_runtime_answer_is_down(self):
        self.assertIn("agent-runtime.sh type <handle> $'%s'" % DOWN, self.line("agent-runtime.sh type"))

    def test_terminal_never_types_1(self):
        self.assertNotIn('type <handle> "1"', self.line("agent-runtime.sh type"))

    def test_no_text_answers_the_trust_prompt_with_1(self):
        bad = re.compile(r"trust[^\n]{0,80}(answer|send|press|type)[^\n]{0,40}`?\b1\b`?(?! does nothing)", re.I)
        for sub in ("skills", "rules", "agents"):
            for dp, _, fs in os.walk(os.path.join(ROOT, sub)):
                for f in fs:
                    if f.endswith(".md"):
                        for n, l in enumerate(open(os.path.join(dp, f)), 1):
                            if bad.search(l.replace("`1` does nothing", "")):
                                self.fail("%s:%d answers the trust prompt with 1" % (f, n))


if __name__ == "__main__":
    unittest.main()
