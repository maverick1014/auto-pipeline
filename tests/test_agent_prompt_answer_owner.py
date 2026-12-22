"""prompt-answer-owner: the parent decides a child pane's prompt (reject with reason, approve, log, escalate); where
Orca refuses the keypress (agent_prompt_blocked) the board shows ONE owner step with the decision, once."""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
BIN = os.path.join(os.path.dirname(HERE), "bin")
if BIN not in sys.path:
    sys.path.insert(0, BIN)
import agent_watch  # noqa: E402
import test_agent_board as tb  # noqa: E402

ROOT = os.path.dirname(HERE)


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


class TestBoardOwnerStep(tb.WatchBoardCase):
    lang = "en"
    STEP = "OWNER STEP press 1 in alpha: parent approved because the command only reads the repo"

    def warns(self):
        e = tb.task_entry(self.alpha, changed="2026-11-02 14:58", confirmed="2026-11-02 14:58")
        e["prompt"] = "2026-11-02 14:20"
        self.watch(tasks={"alpha": e})
        import agent_board
        return [l for l in agent_board.board_warnings(self.repo.dir, "/p", tb.NOW)
                if "alpha" in l and ("prompt" in l.lower() or "OWNER STEP" in l)]

    def blocked_line(self, when="2026-11-02 14:30"):
        with open(self.repo.path("agent_state.txt"), "a") as fh:
            fh.write("PROMPT BLOCKED alpha: Do you want to proceed? | agent_prompt_blocked | choice 1 | why the "
                     "command only reads the repo | %s\n" % when)

    def test_blocked_prompt_names_the_owner_step_once(self):
        self.blocked_line()
        first = self.warns()
        self.assertEqual(len(first), 1, first)
        self.assertIn(self.STEP, first[0])
        self.assertNotIn("answer it yourself", first[0])
        self.assertEqual(self.warns(), [], "the same pane+prompt is not repeated on the next turn")
        self.assertFalse(os.path.exists(self.repo.path("agent_prompt_said.txt")))
        self.assertTrue(os.path.exists(self.repo.path(".git", "agent_prompt_said.json")))

    def test_a_decision_older_than_the_prompt_is_not_used(self):
        self.blocked_line(when="2026-11-02 14:00")
        w = self.warns()
        self.assertEqual(len(w), 1, w)
        self.assertNotIn("OWNER STEP", w[0])
        self.assertIn("answer it yourself (you launched it)", w[0])

    def test_no_decision_yet_the_warning_asks_for_one(self):
        w = self.warns()
        self.assertIn("reject", w[0])
        self.assertIn("agent_prompt_blocked", w[0])


class TestWatchWording(unittest.TestCase):
    def test_stall_text_has_the_steps(self):
        own = agent_watch.prompt_advice(True)
        self.assertIn("answer it yourself (you launched it)", own)
        self.assertIn("reject", own)
        self.assertIn("agent_prompt_blocked", own)


class TestRuleText(unittest.TestCase):
    def test_w15_has_the_steps(self):
        w = read("rules", "watch.md")
        for need in ("Permission mode", "reject", "with the reason", "PROMPT ANSWER", "agent_prompt_blocked",
                     "PROMPT BLOCKED", "OWNER STEP", "never fake a person's keypress",
                     "cannot decide", "one owner question"):
            self.assertIn(need, w, need)

    def test_ceo_text_matches(self):
        c = read("rules", "ceo.md")
        self.assertIn("reject", c)
        self.assertIn("agent_prompt_blocked", c)
        self.assertIn("never fake a person's keypress", c)


if __name__ == "__main__":
    unittest.main()
