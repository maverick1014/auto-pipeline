"""requirements/relay-verify.md: the rule text of the two tiers (rules/approval.md) and the start text.

The rule text names: the section "W19 (two tiers)" in rules/approval.md with an OPEN line and a LOCKED line, the
OPEN list and the LOCKED list as the requirement has them, "unsure -> LOCKED", the CEO chat as the only place to ask
him, the exact pointer of the relay line, the `ceo-order` command and `--by-ceo`, `--pointer` / `--skip-pointer`.
No Lark, no standing grant.
"""

import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def section(text, head):
    """The lines from HEAD to the next line that starts a new rule head ("Xn (" at column 0) or the end."""
    lines = text.splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith(head))
    out = [lines[start]]
    for l in lines[start + 1:]:
        if re.match(r"^[A-Z]+\d+ \(", l):
            break
        out.append(l)
    return "\n".join(out)


class TestTwoTiersRule(unittest.TestCase):

    def setUp(self):
        self.text = read("rules", "approval.md")
        self.tiers = section(self.text, "W19 (two tiers)")

    def line(self, start):
        hits = [l for l in self.tiers.splitlines() if l.lstrip("- ").startswith(start)]
        self.assertEqual(len(hits), 1, "one line starting %r in W19" % start)
        return hits[0]

    def test_the_open_line_lists_the_open_actions(self):
        line = self.line("OPEN")
        for item in ("mock", "merge into a repo's working branch", "plugin publish", "plugin or pack update",
                     "close or drop stale tasks", "dispatch", "relaunch managers", "decider floor", "by CEO order"):
            self.assertIn(item, line)

    def test_the_locked_line_lists_the_locked_actions(self):
        line = self.line("LOCKED")
        for item in ("production customer data", "money", "delete of data or accounts", "skipped checks",
                     "product publish to production or to a store", "unsure -> LOCKED"):
            self.assertIn(item, line)

    def test_his_words_are_asked_only_in_the_ceo_chat(self):
        self.assertIn("only in the CEO chat", self.tiers)

    def test_the_commands_are_named(self):
        for cmd in ("agent-file.sh ceo-order", "--by-ceo", "--pointer", "--skip-pointer"):
            self.assertIn(cmd, self.tiers)

    def test_the_plugin_publish_is_open_but_a_product_publish_is_not(self):
        self.assertIn(".claude-plugin/plugin.json", self.tiers)

    def test_the_approval_rule_head_says_the_working_branch_publish_of_a_plugin_is_open(self):
        r8 = section(self.text, "R8 (owner approval)")
        first = [l for l in r8.splitlines() if l.startswith("- Approval rule:")][0]
        self.assertIn("W19", first)

    def test_no_lark_and_no_grant(self):
        low = self.text.lower()
        self.assertNotIn("lark", low)
        self.assertNotIn("standing grant", low)

    def test_the_read_when_line_names_a_ceo_order(self):
        self.assertIn("CEO order", self.text.splitlines()[1])


class TestPrinciplesPoint(unittest.TestCase):

    def test_principles_read_when_names_the_tiers(self):
        text = read("PRINCIPLES.md")
        hits = [l for l in text.splitlines() if "rules/approval.md" in l]
        self.assertTrue(any("CEO order" in l for l in hits), hits)


if __name__ == "__main__":
    unittest.main()
