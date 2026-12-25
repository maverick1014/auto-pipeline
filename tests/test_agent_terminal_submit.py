"""terminal-submit: `type` always submits (any length), tell and AUTO CLEAR count a pointer as delivered only
when it is no longer in the input box. Found by the end-to-end terminal test (DISPATCH-2/3, E4, E6, H2, CLEAR-1)."""

import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
BIN = os.path.join(os.path.dirname(HERE), "bin")
if BIN not in sys.path:
    sys.path.insert(0, BIN)

import agent_watch  # noqa: E402
from test_agent_runtime_terminal import TerminalCase  # noqa: E402
import test_agent_autoclear as ac  # noqa: E402

RULE = "─" * 60
SHA = "ab12cd34"
POINTER = "[Opus 5.5 high] TELL %s: read the TELL %s block at the end of agent_state.txt and act on it" % (SHA, SHA)


def screen(above, box):
    return list(above) + [RULE, "❯ " + box, RULE, "  bypass permissions on"]


class TestPointerState(unittest.TestCase):
    def test_the_sha_only_inside_the_input_box_is_not_seen(self):
        self.assertEqual(agent_watch.pointer_state(screen(["done"], POINTER), SHA), "boxed")

    def test_a_wrapped_box_is_still_the_box(self):
        lines = [RULE, "❯ " + POINTER[:40], "  " + POINTER[40:], RULE]
        self.assertEqual(agent_watch.pointer_state(lines, SHA), "boxed")

    def test_the_sha_in_the_transcript_and_an_empty_box_is_seen(self):
        above = ["❯ " + POINTER, "⏺ working"]
        self.assertEqual(agent_watch.pointer_state(screen(above, ""), SHA), "seen")

    def test_the_sha_nowhere_is_none(self):
        self.assertEqual(agent_watch.pointer_state(screen(["hello"], ""), SHA), "none")

    def test_a_screen_without_a_box_counts_a_line_as_seen(self):
        self.assertEqual(agent_watch.pointer_state(["TELL " + SHA], SHA), "seen")

    def test_pointer_seen_is_false_while_the_pointer_is_in_the_box(self):
        orig = agent_watch.term_read
        try:
            agent_watch.term_read = lambda env, pane, cursor=None: agent_watch.Reply(
                True, data={"result": {"terminal": {"tail": screen([], POINTER), "latestCursor": "1"}}})
            self.assertFalse(agent_watch.pointer_seen("", "p", SHA))
            agent_watch.term_read = lambda env, pane, cursor=None: agent_watch.Reply(
                True, data={"result": {"terminal": {"tail": ["TELL " + SHA] + screen([], ""), "latestCursor": "1"}}})
            self.assertTrue(agent_watch.pointer_seen("", "p", SHA))
        finally:
            agent_watch.term_read = orig


class TestTypeSubmits(TerminalCase):
    def test_a_200_char_text_gets_a_separate_return_step_after_the_text(self):
        text = "x" * 200
        script = self.osa("type", "42", "ttys001", text)
        lines = [l.strip() for l in script.splitlines()]
        first = [i for i, l in enumerate(lines) if l.startswith('do script "' + text)]
        self.assertEqual(len(first), 1, script)
        after = lines[first[0] + 1:]
        self.assertTrue(any(l.startswith("delay") for l in after), script)
        self.assertTrue(any(re.match(r'do script "" in tab 1 of window id 42', l) for l in after), script)
        self.assertIn('tty of tab 1 of window id 42 is "/dev/ttys001"', script)   # one script: the tab check stays

    def test_a_short_text_gets_the_same_submit_step(self):
        script = self.osa("type", "42", "ttys001", "hi")
        self.assertIn('do script "" in tab 1 of window id 42', script)


class TestAutoClearUnsent(ac.ClearCase):
    def setUp(self):
        super().setUp()
        self.repo.stub_tool("sleep", '#!/bin/bash\n[ "$1" = 30 ] && exec /bin/sleep 0.3\nexec /bin/sleep "$@"\n')

    def test_a_continue_text_still_in_the_box_gets_one_more_return_then_done(self):
        self.write_state(["ROLE: x", ""])
        # reads: step 1, 3, 5 ready are empty; the read after the continue text shows it unsent
        self.set_reads(ac.pane(), ac.pane(), ac.pane(), ac.pane(ac.CONT))
        self.assertOk(self.waiter())
        self.assertEqual(self.sends(), [ac.SAVE, "/clear", ac.CONT, ""])
        self.assertEqual(self.state_lines()[-1], "AUTO CLEAR done | %s" % ac.NOW)

    def test_a_continue_text_that_stays_unsent_is_a_failed_step_6_not_done(self):
        self.write_state(["ROLE: x", ""])
        self.set_reads(ac.pane(), ac.pane(), ac.pane(), ac.pane(ac.CONT), ac.pane(ac.CONT))
        self.waiter()
        self.assertRegex(self.state_lines()[-1], r"^AUTO CLEAR failed at step 6: unsent")
        self.assertNotIn("AUTO CLEAR done", "\n".join(self.state_lines()))


if __name__ == "__main__":
    unittest.main()
