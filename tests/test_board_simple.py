"""Examples test of board-simple: the default `agent-file.sh board` has 4 columns (owner 2026-12-16: "too messy and too
many info ... task name, content, status = progress together, estimate done time ... 1 time only").

  default: Task | What | Status | Done by  (zh: 任务 | 内容 | 状态 | 预计完成)
    Status = the status word and, when the progress is known, its percent ("running 66%"); no "p50 +Xm in Ym" text.
    Done by = ONE time, the p50 (median) one; another day: with its date; no estimate: "-".
    Task = the name only (the " [owner]" suffix stays in --full).
  --full: today's 10 columns, unchanged.
"""

import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import test_agent_board as tb  # noqa: E402
import test_agent_forecast as tf  # noqa: E402

FULL_EN = ["Task", "What", "Status", "Progress", "Where", "Checks", "Est", "Work", "Wait", "Done by"]
FULL_ZH = ["任务", "内容", "状态", "进度", "位置", "检查", "估时", "已工作", "已等待", "预计完成"]


class SimpleCase(tf.BoardForecastCase):
    lang = "en"

    def short(self, *args, now=tb.NOW):
        return self.af("board", *args, now=now, short=True).stdout

    def short_rows(self, *args, now=tb.NOW):
        return self.short_table(self.short(*args, now=now))

    def short_table(self, out):
        lines = [l for l in out.splitlines() if l.startswith("|")]
        self.assertEqual(tb.cells(lines[0]), tb.HEAD_SHORT_OF[self.lang])
        return [dict(zip(["Task", "What", "Status", "Done by"], tb.cells(l))) for l in lines[2:]]

    def header(self, out):
        return [c.strip() for c in out.splitlines()[0].strip("|").split("|")]

    def pct(self):
        """The percent of the --full Progress cell of task x (the bar's own number)."""
        return re.search(r"(\d+)%", self.row(self.rows(now=tb.NOW), task="x")["Progress"]).group(1) + "%"

    def history_and_run(self):
        self.history(tf.history_lines())
        self.put("x | big | the login form | est 60m | opened 2026-11-02 14:00 | by main | owner t"
                 " | started 2026-11-02 14:10 | stage verify since 2026-11-02 14:50")


class TestShortBoard(SimpleCase):

    def test_the_header_has_exactly_4_columns(self):
        self.history_and_run()
        self.assertEqual(self.header(self.short()), ["Task", "What", "Status", "Done by"])

    def test_a_running_task_shows_its_percent_in_the_status(self):
        self.history_and_run()
        r = self.row(self.short_rows(), task="x")
        self.assertEqual(r["Status"], "running " + self.pct())

    def test_done_by_is_one_time_the_p50_one(self):
        self.history_and_run()
        m = tf.CELL2.match(self.row(self.rows(now=tb.NOW), task="x")["Done by"])   # --full: the same one time
        self.assertIsNotNone(m)
        got = self.row(self.short_rows(), task="x")["Done by"]
        self.assertEqual(got, m.group(1))
        self.assertNotIn("/", got)

    def test_the_slip_text_is_not_in_the_status(self):
        self.history_and_run()
        self.put("x | big | the login form | est 60m | opened 2026-11-02 14:00 | by main"
                 " | started 2026-11-02 14:10 | stage verify since 2026-11-02 14:50 | p50 2026-11-02 15:00 at 2026-11-02 14:50")
        full = self.row(self.rows(now=tb.NOW), task="x")["Status"]
        self.assertIn("p50 +", full)
        self.assertEqual(self.row(self.short_rows(), task="x")["Status"], "running " + self.pct())

    def test_no_estimate_shows_a_dash(self):
        self.put("y | big | no estimate yet | opened 2026-11-02 14:55")
        r = self.row(self.short_rows(), task="y")
        self.assertEqual((r["Status"], r["Done by"]), ("not started", "-"))

    def test_the_owner_suffix_is_only_in_full(self):
        self.history_and_run()
        self.assertEqual(self.row(self.rows(now=tb.NOW), task="x")["Task"], "x [t]")
        self.assertEqual(self.row(self.short_rows(), task="x")["Task"], "x")

    def test_a_time_on_another_day_has_its_date(self):
        self.put("z | big | late job | est 60m | opened 2026-11-02 14:00 | by main | started 2026-11-02 14:00"
                 " | stage brief since 2026-11-02 14:00")
        got = self.row(self.short_rows(now="2026-11-02 23:30"), task="z")["Done by"]
        self.assertTrue(got.endswith("tomorrow") or re.search(r"\d{4}-\d{2}-\d{2}", got) or got.startswith("over"), got)

    def test_a_wait_keeps_its_reason(self):
        self.put("w | big | needs you | est 60m | opened 2026-11-02 14:00 | by main | started 2026-11-02 14:00"
                 " | waiting mock since 2026-11-02 14:30")
        r = self.row(self.short_rows(), task="w")
        self.assertEqual(r["Status"], "waiting on you")
        self.assertEqual(r["Done by"], "-")

    WAITS = {
        "owner": "waiting mock since 2026-11-02 14:30",
        "question": "waiting question since 2026-11-02 14:30: which colour",
        "review": "waiting review since 2026-11-02 14:30 | who you",
        "other": "waiting review since 2026-11-02 14:30: owner final review of 23 DROP lines | who main-mgr",
        "hold": "waiting hold since 2026-11-02 14:30: later",
        "queue": "waiting queue since 2026-11-02 14:30 | after other-task",
    }

    def wait_status(self, key, lang_full=False):
        self.put("w | big | the what | est 60m | opened 2026-11-02 14:00 | by main | started 2026-11-02 14:00"
                 " | " + self.WAITS[key])
        if lang_full:
            return self.row(self.rows(now=tb.NOW), task="w")["Status"]
        return self.row(self.short_rows(), task="w")["Status"]

    def test_short_wait_texts(self):
        want = self.SHORT_WAIT
        for key in ("owner", "question", "review", "other", "hold", "queue"):
            self.assertEqual(self.wait_status(key), want[key], key)

    def test_full_keeps_the_long_wait_text(self):
        st = self.wait_status("other", lang_full=True)
        self.assertIn(self.FULL_WORD, st)
        self.assertIn("main-mgr", st)
        self.assertIn("owner final review", st)
        self.assertIn(self.WAITED, st)

    SHORT_WAIT = {"owner": "waiting on you", "question": "waiting on you", "review": "waiting on you",
                  "other": "waiting on main-mgr", "hold": "hold", "queue": "queued · other-task"}
    FULL_WORD = "waiting"
    WAITED = "waited"

    def test_no_progress_columns_and_no_where(self):
        self.history_and_run()
        out = self.short()
        self.assertNotIn("█", out)
        self.assertNotIn(tb.HOST, out)


class TestFullBoard(SimpleCase):

    def test_full_has_todays_10_columns(self):
        self.history_and_run()
        out = self.af("board", "--full", short=True).stdout
        self.assertEqual(self.header(out), FULL_EN)
        self.assertTrue(tf.CELL2.match(self.row(self.table(out), task="x")["Done by"]))

    def test_full_with_self(self):
        self.history_and_run()
        out = self.af("board", "--self", "--full", short=True).stdout
        self.assertEqual(self.header(out), FULL_EN)


class TestShortBoardZh(SimpleCase):
    lang = "zh"

    def test_zh_header_and_status(self):
        self.history_and_run()
        out = self.short()
        self.assertEqual(self.header(out), ["任务", "内容", "状态", "预计完成"])
        self.assertEqual(self.row(self.short_table(out), task="x")["Status"], "进行中 " + self.pct())

    SHORT_WAIT = {"owner": "等你决定", "question": "等你决定", "review": "等你决定",
                  "other": "等 main-mgr", "hold": "暂缓", "queue": "排队 · other-task"}
    FULL_WORD = "等待"
    WAITED = "已等"

    def test_zh_full_header(self):
        self.history_and_run()
        out = self.af("board", "--full", short=True).stdout
        self.assertEqual(self.header(out), FULL_ZH)

    def test_the_shell_prints_the_same_as_the_in_process_board(self):
        self.history_and_run()
        real = self.af("board", real=True, short=True)
        fast = self.af("board", short=True)
        self.assertEqual(real.stdout, fast.stdout)
        self.assertEqual(self.header(real.stdout), ["任务", "内容", "状态", "预计完成"])


QUEUE_ROWS = [  # (task, the todo wait note, after task, en cell, zh cell): the owner's 2026-12-24 status line board
    ("settings-cleanup", "after helper-model-apply merge; no room", "helper-model-apply",
     "queue · after helper-model-apply · no room", "排队 · 在 helper-model-apply 之后 · no room"),
    ("resume-reliable", "after settings-cleanup (owner: A)", "settings-cleanup",
     "queue · after settings-cleanup", "排队 · 在 settings-cleanup 之后"),
    ("full-flow-terminal-test", "after resume-reliable (all fixes first)", "resume-reliable",
     "queue · after resume-reliable", "排队 · 在 resume-reliable 之后"),
    ("a-task", "waits for the big one", "other-task",
     "queue · after other-task · waits for the big one", "排队 · 在 other-task 之后 · waits for the big one"),
    ("b-task", "wait for other-task to land", "other-task",
     "queue · after other-task", "排队 · 在 other-task 之后"),
]


class QueueRepeatCase(SimpleCase):
    """board-wait-dedupe: a queue wait shows the after task once; the note stays only when it adds a reason."""

    def test_the_queue_cell_does_not_repeat_the_after_task(self):
        for task, note, after, en, zh in QUEUE_ROWS:
            self.put("%s | big | w | est 60m | opened 2026-11-02 14:00 | by main | started 2026-11-02 14:00"
                     " | waiting queue since 2026-11-02 14:30: %s | after %s" % (task, note, after))
            got = self.row(self.rows(now=tb.NOW), task=task)["Status"]
            self.assertEqual(got, zh if self.lang == "zh" else en, task)
            self.assertEqual(got.count(after), 1, task)


class QueueRepeatCaseZh(QueueRepeatCase):
    lang = "zh"


if __name__ == "__main__":
    unittest.main()
