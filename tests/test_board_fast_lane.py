"""board-fast-lane (requirements/board-fast-lane.md): the board shows a fast-lane task while its deputy works.
One test per example of the requirement; now = 2026-11-27 12:00."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import test_agent_guard as tg  # noqa: E402
import test_session_cleanup as ts  # noqa: E402

NOW = "2026-11-27 12:00"
DEPUTY = "auto-pipeline:fast-lane-deputy"
OPEN_LINE = "board-fast-lane | small | fix the board | est 40m | level 2 | opened 2026-11-27 11:30 | by main"


class TestFirstStage(tg.GuardCase):
    def setUp(self):
        super().setUp()
        self.make_main()

    def put(self, line=OPEN_LINE):
        with open(self.repo.path("agent_todo.txt"), "w") as fh:
            fh.write(line + "\n")

    def todo_line(self):
        return self.repo.read("agent_todo.txt").splitlines()[0]

    def test_example_1_deputy_launch_writes_started_and_the_first_stage(self):
        self.put()
        self.assertAllowed(self.pre_agent("board-fast-lane Deputy", DEPUTY, now=NOW))
        line = self.todo_line()
        self.assertIn("| started %s" % NOW, line)
        self.assertIn("| stage brief since %s" % NOW, line)

    def test_example_1_a_line_with_a_stage_is_not_touched(self):
        line = OPEN_LINE + " | started 2026-11-27 11:40 | stage tests since 2026-11-27 11:50"
        self.put(line)
        self.assertAllowed(self.pre_agent("board-fast-lane Deputy", DEPUTY, now=NOW))
        self.assertEqual(self.todo_line(), line)

    def test_example_1_a_worker_launch_does_not_stage(self):
        self.put()
        self.assertAllowed(self.pre_agent("board-fast-lane Worker 1: x", "auto-pipeline:worker", now=NOW))
        self.assertEqual(self.todo_line(), OPEN_LINE)


class TestGuardFollowUps(tg.GuardCase):
    """requirements/guard-followups.md B7, examples 7, 8, 9."""

    def setUp(self):
        super().setUp()
        self.make_main()
        self.put_todo("board-fast-lane")
        self.gd = subprocess.run(["git", "-C", self.repo.dir, "rev-parse", "--path-format=absolute",
                                  "--git-common-dir"], capture_output=True, text=True, check=True).stdout.strip()
        self.known = os.path.join(self.gd, "agent_known_agents.jsonl")

    def seed(self, rows):
        with open(self.known, "w") as fh:
            for r in rows:
                fh.write(json.dumps(r) + "\n")

    def rows(self):
        with open(self.known) as fh:
            return [json.loads(l) for l in fh if l.strip()]

    def launch(self, **kw):
        r = self.pre_agent("board-fast-lane Deputy", DEPUTY, now=NOW, **kw)
        self.post_agent(r.tid, "a9", desc="board-fast-lane Deputy", stype=DEPUTY, now=NOW, **kw)

    def agent(self, i, task):
        return {"agent": "x%d" % i, "task": task, "kind": "deputy", "title": "t", "type": DEPUTY}

    def test_example_7_the_known_agents_file_keeps_open_tasks_and_is_bounded(self):
        self.seed([self.agent(i, "gone-task") for i in range(230)] + [self.agent(1000, "board-fast-lane")])
        self.launch()
        got = self.rows()
        self.assertLessEqual(len(got), 200)
        self.assertEqual({r["task"] for r in got}, {"board-fast-lane"})
        self.assertIn("a9", [r["agent"] for r in got])

    def test_example_7_all_open_keeps_the_last_200(self):
        self.seed([self.agent(i, "board-fast-lane") for i in range(260)])
        self.launch()
        got = self.rows()
        self.assertEqual(len(got), 200)
        self.assertEqual(got[-1]["agent"], "a9")
        self.assertEqual(got[0]["agent"], "x61")

    def test_example_7_a_small_file_is_left_alone(self):
        self.seed([self.agent(i, "gone-task") for i in range(5)])
        self.launch()
        self.assertEqual(len(self.rows()), 6)

    def test_example_8_a_session_in_another_repo_stages_the_main_repo(self):
        other = tempfile.mkdtemp(prefix="other_repo_")
        self.addCleanup(shutil.rmtree, other, True)
        subprocess.run(["git", "init", "-q", other], check=True)
        with open(self.repo.path("agent_todo.txt"), "w") as fh:
            fh.write(OPEN_LINE + "\n")
        self.assertAllowed(self.pre_agent("board-fast-lane Deputy", DEPUTY, now=NOW,
                                          extra_env={"CLAUDE_PROJECT_DIR": other}))
        self.assertIn("| stage brief since %s" % NOW, self.repo.read("agent_todo.txt").splitlines()[0])

    def test_example_9_a_bad_known_record_warns_nothing(self):
        for bad in ({"agent": "b1", "title": "t", "type": DEPUTY, "kind": "deputy"},            # no task
                    {"agent": "b1", "task": "board-fast-lane", "title": "t", "type": 7, "kind": "deputy"},
                    {"agent": "b1", "task": ["x"], "title": "t", "type": DEPUTY, "kind": "deputy"}):
            self.seed([bad])
            r = self.hook({"hook_event_name": "PreToolUse", "tool_name": "SendMessage",
                           "tool_input": {"to": "b1", "message": "go"}, "tool_use_id": self.tid()}, now=NOW)
            self.assertEqual((r.returncode, r.stderr), (0, ""), bad)
            self.assertEqual(self.launches(), [])


class TestSendMessageIsALaunch(tg.GuardCase):
    def setUp(self):
        super().setUp()
        self.make_main()
        self.put_todo("board-fast-lane")

    def send(self, to, **kw):
        return self.hook({"hook_event_name": "PreToolUse", "tool_name": "SendMessage",
                          "tool_input": {"to": to, "message": "fix round"}, "tool_use_id": self.tid()},
                         now=NOW, **kw)

    def launch_and_stop(self):
        r = self.pre_agent("board-fast-lane Deputy", DEPUTY, now=NOW)
        self.post_agent(r.tid, "a1", desc="board-fast-lane Deputy", stype=DEPUTY, now=NOW)
        self.sub("SubagentStop", "a1", DEPUTY, now=NOW)
        self.assertEqual(self.launches(), [])

    def test_example_2_message_to_a_known_deputy_writes_a_record_stop_removes_it(self):
        self.launch_and_stop()
        self.assertAllowed(self.send("a1"))
        f = self.one_launch()
        self.assertEqual((f["kind"], f["task"], f["agent"], f["since"]), ("deputy", "board-fast-lane", "a1", NOW))
        self.assertTrue(self.status_of(self.rows(now=NOW), "board-fast-lane").endswith(" · 1 代理"))
        self.sub("SubagentStop", "a1", DEPUTY, now=NOW)
        self.assertEqual(self.launches(), [])

    def test_example_2_message_to_an_unknown_id_writes_nothing(self):
        self.launch_and_stop()
        self.assertAllowed(self.send("zz9"))
        self.assertEqual(self.launches(), [])

    def test_example_2_a_task_that_is_no_longer_open_writes_nothing(self):
        self.launch_and_stop()
        self.put_todo("other-task")
        self.assertAllowed(self.send("a1"))
        self.assertEqual(self.launches(), [])


class TestDeadHelperWithoutSession(ts.EndCase):
    def test_example_3_old_line_with_no_pid_and_no_session(self):
        old = "/x/wt | task manager, human-direct | task: (ask the human) | since 2026-11-26 09:00"
        fresh = "/y/wt | task manager, human-direct | task: (ask the human) | since 2026-11-27 11:00"
        live = ts.helper_line("/z/wt", "s1", pid=self.live_pid())
        self.set_lines([old, fresh, live])
        out = self.assertOk(self.end("--dead", env={"AGENT_FAKE_NOW": NOW}))
        self.assertEqual(self.lines(), [old, fresh, live])   # flagged, never removed
        self.assertIn("flag: human-direct line /x/wt: no pid, no session id, 27h old: close it with agent-file.sh worktree rm", out)


if __name__ == "__main__":
    unittest.main()
