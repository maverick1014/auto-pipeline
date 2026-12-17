"""Tests of time-split: wait minutes per reason and bounces per source (todo wait, check fail, gate, todo bounce, todo done, time)."""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import test_agent_file as taf  # noqa: E402  (the module only: its tests stay in their own module)

TODO_LINE = "x | small | the task | est 30m | opened 2026-11-20 10:00 | by u | owner user"
T0 = "2026-11-20 10:05"


class SplitCase(taf.DataCase):
    def setUp(self):
        super().setUp()
        self.write("agent_todo.txt", TODO_LINE + "\n")

    def wait(self, *args, now):
        return self.assertOk(self.af("todo", "wait", "x", *args, now=now))

    def done_line(self):
        return [l for l in self.completed_lines() if l.startswith("2026-11-20 | x |")][0]


class TestWaitSplit(SplitCase):
    def test_an_owner_wait_of_10_and_a_queue_wait_of_5_show_both(self):
        self.wait("on", "question", now="2026-11-20 10:10")
        self.wait("off", now="2026-11-20 10:20")
        self.wait("on", "queue", now="2026-11-20 10:20")
        self.wait("off", now="2026-11-20 10:25")
        self.assertIn(" | wsplit owner=10,queue=5", self.read("agent_todo.txt"))
        self.assertOk(self.af("todo", "done", "x", "--lane", "fast", "--type", "docs", now="2026-11-20 10:40"))
        line = self.done_line()
        self.assertIn(" wsplit=owner:10,queue:5 bsplit=- by=", line)
        out = self.assertOk(self.af("time"))
        self.assertRegex(out, r"wait owner\s+tasks\s+1\s+median\s+10\s+total\s+10")
        self.assertRegex(out, r"wait queue\s+tasks\s+1\s+median\s+5\s+total\s+5")

    def test_a_second_wait_of_one_reason_adds_up(self):
        for a, b in (("10:10", "10:14"), ("10:20", "10:23")):
            self.wait("on", "mock", now="2026-11-20 " + a)
            self.wait("off", now="2026-11-20 " + b)
        self.assertIn(" | wsplit owner=7", self.read("agent_todo.txt"))

    def test_a_wait_still_open_at_done_counts_and_the_rest_of_the_wait_is_other(self):
        self.wait("on", "hold", now="2026-11-20 10:10")
        self.assertOk(self.af("todo", "done", "x", "--wait", "30", "--lane", "fast", "--type", "docs", now="2026-11-20 10:20"))
        self.assertIn(" wsplit=hold:10,other:20 ", self.done_line())

    def test_room_is_a_wait_kind(self):
        self.wait("on", "room", now="2026-11-20 10:10")
        self.wait("off", now="2026-11-20 10:12")
        self.assertIn(" | wsplit room=2", self.read("agent_todo.txt"))

    def test_no_wait_is_a_known_zero(self):
        self.assertOk(self.af("todo", "done", "x", "--lane", "fast", "--type", "docs", now="2026-11-20 10:20"))
        self.assertIn(" wsplit=none bsplit=- by=", self.done_line())


class TestBounceSplit(SplitCase):
    def bounce(self, who):
        return self.assertOk(self.af("todo", "bounce", "x", "--by", who, now=T0))

    def test_a_reviewer_fail_and_a_gate_refusal_count_as_2_bounces_split_1_1(self):
        self.assertOk(self.af("check", "x", "PR REVIEW", "fail", "--by", "PR reviewer", "--evidence", "bug", now=T0))
        self.bounce("gate")
        self.assertIn(" | bsplit reviewer=1,gate=1", self.read("agent_todo.txt"))
        self.assertOk(self.af("todo", "done", "x", "--lane", "fast", "--type", "docs", now="2026-11-20 10:40"))
        self.assertIn(" bsplit=reviewer:1,gate:1 by=", self.done_line())
        self.assertIn(" bounces=- ", self.done_line())   # the typed total is the owner's; never raised from the lines
        out = self.assertOk(self.af("time"))
        self.assertIn("bounces 2: reviewer 1 (50%), gate 1 (50%)", out)

    def test_a_fail_by_the_main_manager_or_a_deputy_goes_to_its_source(self):
        self.assertOk(self.af("check", "x", "BUILD", "fail", "--by", "main manager", "--evidence", "red", now=T0))
        self.assertOk(self.af("check", "x", "BUILD", "fail", "--by", "check deputy", "--evidence", "red", now=T0))
        self.assertIn(" | bsplit manager=1,check=1", self.read("agent_todo.txt"))

    def test_a_builders_own_fail_is_no_bounce(self):
        for by in ("x Deputy", "x Task Manager", "x Worker 2"):
            self.assertOk(self.af("check", "x", "BUILD", "fail", "--by", by, "--evidence", "red", now=T0))
        self.assertNotIn("bsplit", self.read("agent_todo.txt"))

    def test_a_pass_is_no_bounce(self):
        self.assertOk(self.af("check", "x", "BUILD", "pass", "--by", "x Deputy", "--evidence", "ok", now=T0))
        self.assertNotIn("bsplit", self.read("agent_todo.txt"))

    def test_a_typed_total_above_the_record_leaves_unknown(self):
        self.bounce("fullrun")
        self.assertOk(self.af("todo", "done", "x", "--bounces", "3", "--lane", "fast", "--type", "docs", now="2026-11-20 10:40"))
        self.assertIn(" bsplit=fullrun:1,unknown:2 by=", self.done_line())
        self.assertIn(" bounces=3 ", self.done_line())

    def test_a_bad_source_or_task_is_refused(self):
        r = self.af("todo", "bounce", "x", "--by", "nobody", now=T0)
        self.assertEqual(r.returncode, 1)
        r = self.af("todo", "bounce", "nope", "--by", "gate", now=T0)
        self.assertEqual(r.returncode, 1)


class TestTimeSplitOutput(taf.DataCase):
    def test_old_records_count_as_unknown(self):
        self.completed(
            "2026-09-30 | old-one | a legacy line | est 180m actual 1240m",
            "2026-10-01 | no-split | an older data line | " + taf.block(lane="fast", est=10, work=5, wait=7, clock=12, bounces=2),
            "2026-10-01 | has-split | a new line | "
            + taf.block(lane="fast", est=10, work=5, wait=15, clock=20, bounces=2, wsplit="owner:10,queue:5", bsplit="reviewer:1,gate:1"),
            "2026-10-01 | big | a full line | " + taf.block(lane="full", est=60, work=50, wait=30, clock=90, bounces=0, wsplit="hold:30", bsplit="none"))
        out = self.assertOk(self.af("time"))
        self.assertIn("lane fast: 2 tasks, wait split known for 1, unknown for 1", out)
        self.assertRegex(out, r"wait unknown\s+tasks\s+1\s+median\s+7\s+total\s+7")
        self.assertIn("bounces 4: reviewer 1 (25%), gate 1 (25%), unknown 2 (50%)", out)
        self.assertIn("lane full: 1 tasks, wait split known for 1, unknown for 0", out)
        self.assertRegex(out, r"wait hold\s+tasks\s+1\s+median\s+30\s+total\s+30")

    def test_the_table_still_comes_first(self):
        self.completed("2026-10-01 | t | w | " + taf.block(lane="fast", est=10, work=5, wait=7, clock=12))
        out = self.assertOk(self.af("time"))
        self.assertEqual(out.splitlines()[0].split(), ["name", "est", "work", "wait", "clock", "ratio"])


if __name__ == "__main__":
    unittest.main()
