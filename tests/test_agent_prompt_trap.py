"""prompt-trap: a manager pane stuck on a Claude Code permission prompt is flagged by the watch and the boards."""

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
import test_agent_board as tb  # noqa: E402  (the module only: its tests stay in their own module)

PROMPT = [
    "⏺ Write(feedback_owner_questions_via_ceo.md)",
    "╭──────────────────────────────────────────╮",
    "│ Do you want to create feedback_owner_questions_via_ceo.md? │",
    "│ ❯ 1. Yes                                  │",
    "│   2. Yes, allow all edits during this session │",
    "│   3. No, and tell Claude what to do differently │",
    "╰──────────────────────────────────────────╯",
]
MENU = ["  Do you want to proceed?", "  ❯ 1. Yes", "    2. No"]
CHAT_LIST = ["⏺ Options:", "  ⏺ 1. Yes, ship it", "  ⏺ 2. No, wait", "", "❯ "]
NORMAL = ["⏺ Bash(python3 -m unittest tests.test_x)", "  ⎿  Ran 4 tests in 0.1s", "",
          "✻ Working… (10s · esc to interrupt)", "❯ "]
PROSE = ["⏺ I asked: Do you want to proceed with the plan? Waiting for the owner.", "", "❯ "]


class TestPromptText(unittest.TestCase):
    def test_a_permission_prompt_is_seen(self):
        for lines in (PROMPT, MENU):
            self.assertTrue(agent_watch.permission_prompt(lines), lines)

    def test_a_normal_pane_or_prose_is_not(self):
        for lines in (NORMAL, PROSE, CHAT_LIST, []):
            self.assertFalse(agent_watch.permission_prompt(lines), lines)

    def test_a_real_prompt_with_20_blank_rows_below_is_still_seen(self):
        self.assertTrue(agent_watch.permission_prompt(PROMPT + [""] * 20))
        self.assertTrue(agent_watch.permission_prompt(MENU + ["   "] * 20))

    def test_the_flag_has_its_minutes(self):
        self.assertEqual(agent_watch.prompt_flag(PROMPT, "2026-12-16 10:00", "2026-12-16 11:05"),
                         "blocked on prompt for 65 min")
        self.assertEqual(agent_watch.prompt_flag(NORMAL, "2026-12-16 10:00", "2026-12-16 11:05"), "")


class TestBoardFlag(tb.WatchBoardCase):
    lang = "en"

    def entry(self, **kw):
        e = tb.task_entry(self.alpha, changed="2026-11-02 14:58", confirmed="2026-11-02 14:58")
        e.update(kw)
        return {"alpha": e}

    def test_a_blocked_pane_reads_blocked_on_prompt_with_minutes(self):
        self.watch(tasks=self.entry(prompt="2026-11-02 14:20"))
        self.assertIn("blocked on prompt 40 min", self.status_of())

    def test_a_pane_without_the_flag_does_not(self):
        self.watch(tasks=self.entry())
        self.assertNotIn("blocked on prompt", self.status_of())

    def test_the_board_warn_line_names_it(self):
        self.watch(tasks=self.entry(prompt="2026-11-02 14:20"))
        import agent_board
        lines = agent_board.board_warnings(self.repo.dir, "/p", tb.NOW)
        warn = [l for l in lines if l.startswith("WARN blocked on prompt alpha (40 min)")]
        self.assertTrue(warn, lines)
        # alpha is a task manager the main manager dispatched: it answers itself (manager-answers-prompts)
        self.assertIn("answer it yourself (you launched it): read the pane, check the command is within the task, "
                      "log it (agent-file.sh state add), then send the choice", warn[0])
        self.assertNotIn("only a human answers", warn[0])


if __name__ == "__main__":
    unittest.main()
