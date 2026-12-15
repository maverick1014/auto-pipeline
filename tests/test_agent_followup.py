"""Tests of the FOLLOW-UP lines of requirements/*.md: `todo done` warns, `todo followups` lists (follow-up-todo, owner rule 2026-12-15).

One class per feature. Older task contracts: git log -p of this file.
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import ScriptCase
from test_agent_file import QuietDone


class FollowCase(QuietDone, ScriptCase):
    script = "agent-file.sh"

    def doc(self, text, name="a.md"):
        os.makedirs(os.path.join(self.repo.dir, "requirements"), exist_ok=True)
        with open(os.path.join(self.repo.dir, "requirements", name), "w") as fh:
            fh.write(text)

    def add(self, name):
        self.assertOk(self.repo.run("agent-file.sh", "todo", "add", name, "small", "x", "5"))

    def done(self, name):
        return self.repo.run("agent-file.sh", "todo", "done", name)

    def followups(self):
        return self.repo.run("agent-file.sh", "todo", "followups")

    def warnings(self, out):
        return [x for x in out.splitlines() if x.startswith("WARNING follow-up")]


DOC = "# Plan\nphase 1 first\nFOLLOW-UP: b after a\n"


class TestFollowUpDone(FollowCase):

    def test_an_unqueued_follow_up_warns_at_the_gate(self):
        self.doc(DOC)
        self.add("a")
        res = self.done("a")
        self.assertEqual(res.returncode, 0)
        self.assertEqual(self.warnings(res.stdout), [
            "WARNING follow-up b (after a, requirements/a.md:3) has no todo line: todo add it and queue it"])

    def test_the_exit_code_stays_zero(self):
        self.doc(DOC)
        self.add("a")
        self.assertEqual(self.done("a").returncode, 0)

    def test_an_open_todo_line_of_the_follow_up_is_no_warning(self):
        self.doc(DOC)
        self.add("a")
        self.add("b")
        self.assertEqual(self.warnings(self.done("a").stdout), [])

    def test_a_completed_line_of_the_follow_up_is_no_warning(self):
        self.doc(DOC)
        self.add("b")
        self.add("a")
        self.assertOk(self.done("b"))
        self.assertEqual(self.warnings(self.done("a").stdout), [])

    def test_a_follow_up_gated_on_another_task_is_no_warning(self):
        self.doc("FOLLOW-UP: b after c\n")
        self.add("a")
        self.assertEqual(self.warnings(self.done("a").stdout), [])

    def test_no_requirements_folder_is_no_warning_and_no_error(self):
        self.add("a")
        res = self.done("a")
        self.assertEqual(res.returncode, 0)
        self.assertEqual(self.warnings(res.stdout + res.stderr), [])

    def test_only_the_line_form_matches(self):
        self.doc("```\nmore FOLLOW-UP: b after a\n```\n> quoted FOLLOW-UP: c after a\n"
                 "  - FOLLOW-UP: d after a\n* FOLLOW-UP: e after a\n")
        self.add("a")
        names = [w.split()[2] for w in self.warnings(self.done("a").stdout)]
        self.assertEqual(names, ["d", "e"])


class TestFollowUpForms(FollowCase):

    def test_the_backticked_form_warns(self):
        self.doc("- `FOLLOW-UP: b after a`\n")
        self.add("a")
        self.assertEqual(self.warnings(self.done("a").stdout), [
            "WARNING follow-up b (after a, requirements/a.md:1) has no todo line: todo add it and queue it"])

    def test_trailing_punctuation_and_backticks_are_stripped(self):
        self.doc("FOLLOW-UP: b. after a.\nFOLLOW-UP: c after a`\n")
        self.add("a")
        names = [w.split()[2] for w in self.warnings(self.done("a").stdout)]
        self.assertEqual(names, ["b", "c"])

    def test_a_follow_up_in_the_middle_of_prose_does_not_match(self):
        self.doc("write `FOLLOW-UP: b after a` for each step\n")
        self.add("a")
        self.assertEqual(self.warnings(self.done("a").stdout), [])

    def test_names_match_whole(self):
        self.doc("FOLLOW-UP: a after z\nFOLLOW-UP: ab after z\n")
        self.add("ab")
        self.add("xa")
        self.assertOk(self.done("xa"))
        out = self.followups().stdout.splitlines()
        self.assertEqual(len(out), 1)
        self.assertIn("follow-up a (after z", out[0])


class TestFollowUpList(FollowCase):

    def test_lists_only_the_unqueued_ones(self):
        self.doc("FOLLOW-UP: b after a\nFOLLOW-UP: c after a\nFOLLOW-UP: d after c\n")
        self.add("c")
        res = self.followups()
        self.assertEqual(res.returncode, 0)
        self.assertEqual(res.stdout.splitlines(), [
            "WARNING follow-up b (after a, requirements/a.md:1) has no todo line: todo add it and queue it",
            "WARNING follow-up d (after c, requirements/a.md:3) has no todo line: todo add it and queue it"])

    def test_none_says_so(self):
        res = self.followups()
        self.assertEqual(res.returncode, 0)
        self.assertEqual(res.stdout.strip(), "no unqueued follow-ups")

    def test_all_queued_says_so(self):
        self.doc("FOLLOW-UP: b after a\n")
        self.add("b")
        self.assertEqual(self.followups().stdout.strip(), "no unqueued follow-ups")


if __name__ == "__main__":
    unittest.main()
