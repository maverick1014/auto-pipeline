"""resume-keeps-name: the guard never prunes a worktree's own task manager record (tm_<folder>), whatever this
machine's todo says (a pc2 clone lacks the laptop's task); other old records without agent and pane still go."""

import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
import agent_guard as g  # noqa: E402

OLD = "2026-12-17 10:00"
NOW = "2026-12-17 16:30"


def rec(key, task, kind="tm-pane"):
    return "LAUNCH %s: %s | task %s | %s Task Manager | since %s | pid 999999 | by tell\n" % (key, kind, task, task, OLD)


class TestTmRecordPrune(unittest.TestCase):
    def setUp(self):
        self.main = tempfile.mkdtemp()
        self.wt = os.path.join(tempfile.mkdtemp(), "pos-sync")
        os.makedirs(self.wt)
        with open(os.path.join(self.main, "agent_todo.txt"), "w") as fh:
            fh.write("someone-else | small | not this task\n")
        self.ctx = {"main": self.main, "folder": self.wt, "now": NOW, "keep": 24, "gitdir": self.main}

    def test_the_own_record_survives_a_prune_with_the_task_missing_from_the_todo(self):
        line = rec("tm_pos-sync", "pos-sync")
        self.assertEqual(g.prune([line], self.ctx), [line])

    def test_it_survives_add_record_of_another_line(self):
        path = os.path.join(self.wt, "agent_state.txt")
        with open(path, "w") as fh:
            fh.write(rec("tm_pos-sync", "pos-sync"))
        other = "LAUNCH reserve_h9: tm-pane | task other | T | since %s | pid %d | by x | agent a1\n" % (NOW, os.getpid())
        g.add_record(self.ctx, other)
        text = open(path).read()
        self.assertIn("LAUNCH tm_pos-sync: tm-pane", text)
        self.assertIn("reserve_h9", text)

    def test_another_tasks_old_record_without_agent_or_pane_still_goes(self):
        line = rec("tm_other", "other")
        self.assertEqual(g.prune([line], self.ctx), [])

    def test_a_record_of_this_folders_task_under_another_key_is_not_special(self):
        line = rec("x_pos-sync", "pos-sync")
        self.assertEqual(g.prune([line], self.ctx), [])


if __name__ == "__main__":
    unittest.main()
