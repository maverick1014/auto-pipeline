"""Examples of manager-on-demand: an idle main manager with a live CEO closes itself, the CEO reopens it.

bin/agent-context.sh (idle part of the Stop hook), bin/agent_context.py (idle, hold /exit), bin/agent-reload.sh
(--text /exit), bin/agent-idle-close.sh, bin/agent-manager-open.sh (agent-ceo.sh open-manager).
Stub orca, temp repos, a temp $HOME with a live CEO registry; no real pane.
"""

import json
import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))

from test_agent_context import (ContextCase, QUIET_NO, SID, assistant, sa, FUTURE)  # noqa: E402
from test_agent_reload import RELOAD_STUB  # noqa: E402
import agent_ceo_registry as ceo_reg  # noqa: E402

CREATE_STUB = RELOAD_STUB.replace('''  *) echo '{"ok":true,"result":{}}';;''', '''  "terminal create")
    echo '{"ok":true,"result":{"terminal":{"handle":"term_new0001"}}}';;
  *) echo '{"ok":true,"result":{}}';;''')


class IdleCase(ContextCase):
    def setUp(self):
        super().setUp()
        self.me = os.getpid()
        self.home = self.repo.fake_home()
        self.lock = os.path.join(self.git, "agent_main.lock")
        self.with_lock()
        self.repo.set_repo_conf("ceo_repos", self.repo.dir)
        self.set_ceo(True)
        self.transcript(assistant(40000), sa(40000))       # far under the limit: only the idle rule can act
        self.write_state()
        with open(os.path.join(self.repo.dir, "agent_todo.txt"), "w"):
            pass

    def with_lock(self):
        with open(self.lock, "w") as fh:
            fh.write("%d 2026-12-17 10:00 %s -\n" % (self.me, SID))

    def set_ceo(self, live):
        folder = os.path.join(self.home, ".auto-pipeline")
        path = os.path.join(folder, "ceo.json")
        if not live:
            if os.path.exists(path):
                os.remove(path)
            return
        os.makedirs(folder, exist_ok=True)
        with open(path, "w") as fh:
            json.dump({"repo": self.repo.dir, "session": "ceo-sid", "pid": self.me,
                       "pid_start": ceo_reg.lstart(self.me)}, fh)

    def idle_stop(self, runtime="orca", **extra):
        extra.setdefault("HOME", self.home)
        extra.setdefault("CLAUDE_PID", str(self.me))
        return self.stop(runtime, **extra)

    def write_todo(self):
        with open(os.path.join(self.repo.dir, "agent_todo.txt"), "w") as fh:
            fh.write("task-a | S | something | 2026-12-17 10:00\n")

    def exits(self):
        return [c for c in self.sends() if "/exit" in c]

    def assert_nothing(self, runtime="orca", **extra):
        r = self.idle_stop(runtime, **extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.wait_sends(0), [])
        self.assertTrue(os.path.exists(self.lock), "the lock must stay")
        self.assertNotIn("MANAGER CLOSED", self.state_text())
        self.assertNotIn("IDLE", r.stdout)
        return r


class TestIdleClose(IdleCase):
    def test_1_idle_with_a_live_ceo_closes_once_writes_the_state_line_and_frees_the_lock(self):
        r = self.idle_stop()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("IDLE", r.stdout)
        sent = self.wait_sends(1)
        self.assertEqual(len(sent), 1)
        self.assertIn("/exit", sent[0])
        self.assertIn("MANAGER CLOSED idle: resume with", self.state_text())
        self.assertFalse(os.path.exists(self.lock), "the lock is released")
        self.idle_stop()                                    # a second Stop at once: queued once only
        self.assertEqual(len(self.wait_sends(1)), 1)

    def test_2_an_open_todo_line_nothing(self):
        self.write_todo()
        self.assert_nothing()

    def test_3_an_open_question_nothing(self):
        self.ask_open()
        self.assert_nothing()

    def test_4_a_running_agent_of_this_session_nothing(self):
        self.write_state("LAUNCH k1: deputy | task t1 | a deputy | since 2099-01-01 10:00 | pid %d | by main | agent a1" % self.me)
        self.assert_nothing()

    def test_5_a_worktree_line_nothing(self):
        with open(os.path.join(self.repo.dir, "agent_worktree.txt"), "w") as fh:
            fh.write("/w/t1 | task manager | working | 2026-12-17 10:00\n")
        self.assert_nothing()

    def test_6_a_recent_human_prompt_holds_the_waiter_and_closes_nothing(self):
        self.repo.write_bin_script("agent-owner-order.sh", QUIET_NO)
        self.idle_stop()
        time.sleep(4)
        self.assertEqual(self.sends(), [])
        self.assertTrue(os.path.exists(self.lock))
        self.assertNotIn("MANAGER CLOSED", self.state_text())
        with open(os.path.join(self.git, "agent_reload.log")) as fh:
            self.assertIn("held: a human typed within 30 minutes", fh.read())

    def test_7_no_ceo_nothing(self):
        self.set_ceo(False)
        self.assert_nothing()

    def test_8_a_ceo_that_does_not_list_the_repo_nothing(self):
        self.repo.set_repo_conf("ceo_repos", "/somewhere/else")
        self.assert_nothing()

    def test_9_setting_off_nothing(self):
        self.assert_nothing(CLAUDE_PLUGIN_OPTION_MANAGER_IDLE_CLOSE="false")

    def test_10_unwritten_state_asks_once_and_closes_nothing(self):
        self.transcript(assistant(40000))                   # no state add of this session
        r = self.idle_stop()
        self.assertEqual(json.loads(r.stdout)["decision"], "block")
        self.assertIn("Idle close", json.loads(r.stdout)["reason"])
        r2 = self.idle_stop()
        self.assertEqual(r2.stdout.strip(), "")
        self.assertEqual(self.wait_sends(0), [])
        self.assertTrue(os.path.exists(self.lock))

    def test_11_a_second_session_and_the_ceo_itself_nothing(self):
        r = self.idle_stop(CLAUDE_PID="999999")             # the lock is held by another pid: role second
        self.assertEqual(r.stdout.strip(), "")
        self.assertEqual(self.wait_sends(0), [])

    def test_12_plain_one_line_state_written_lock_released(self):
        r = self.idle_stop("plain")
        self.assertIn("Type /exit", json.loads(r.stdout)["systemMessage"])
        self.assertIn("MANAGER CLOSED idle", self.state_text())
        self.assertFalse(os.path.exists(self.lock))
        self.assertEqual(self.sends(), [])

    def test_13_work_that_opens_between_queue_and_send_stops_the_close(self):
        self.idle_stop(AGENT_RELOAD_SETTLE="3")
        self.write_todo()                                   # a task opened meanwhile
        time.sleep(6)
        self.assertEqual(self.sends(), [])
        self.assertTrue(os.path.exists(self.lock))
        self.assertNotIn("MANAGER CLOSED", self.state_text())
        with open(os.path.join(self.git, "agent_reload.log")) as fh:
            self.assertIn("a todo line is open", fh.read())

    def test_14_a_code_change_after_the_state_stops_the_close(self):
        self.idle_stop(AGENT_RELOAD_SETTLE="3")
        with open(self.tp, "a") as fh:
            fh.write(json.dumps(assistant(41000, ts=FUTURE, tools=[("Edit", {"file_path": "x"})])) + "\n")
        time.sleep(6)
        self.assertEqual(self.sends(), [])
        self.assertTrue(os.path.exists(self.lock))

    def test_15_the_start_after_the_close_takes_the_seat_and_resumes_from_the_state(self):
        self.idle_stop()
        self.wait_sends(1)
        self.assertFalse(os.path.exists(self.lock))
        r = self.repo.run("agent-start.sh", env={"CLAUDE_PID": str(os.getppid()), "HOME": self.home}, timeout=90)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ROLE: main manager", r.stdout)
        self.assertIn("MANAGER CLOSED idle: resume with", r.stdout)


class TestOpenManager(IdleCase):
    def setUp(self):
        super().setUp()
        self.repo.stub_tool("orca", CREATE_STUB)

    def open_manager(self, *args, runtime="orca"):
        env = {"AGENT_RUNTIME": runtime, "HOME": self.home, "CLAUDE_PID": str(self.me)}
        return self.repo.run("agent-ceo.sh", "open-manager", self.repo.dir, *args, env=env, timeout=60)

    def creates(self):
        return [c for c in self.repo.calls() if c[:2] == ["terminal", "create"]]

    def test_1_a_live_lock_is_refused_and_nothing_opens(self):
        r = self.open_manager()
        self.assertEqual(r.returncode, 1)
        self.assertIn("REFUSED", r.stdout)
        self.assertIn("live main manager", r.stdout)
        self.assertEqual(self.creates(), [])

    def test_2_no_lock_opens_a_pane_with_the_standard_launch_and_records_it(self):
        os.remove(self.lock)
        r = self.open_manager("--why", "answer Q1: yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("OPENED", r.stdout)
        made = self.creates()
        self.assertEqual(len(made), 1)
        joined = " ".join(made[0])
        self.assertIn("path:" + os.path.realpath(self.repo.dir), joined)
        self.assertIn("--model", joined)
        self.assertIn("--effort", joined)
        self.assertIn("--permission-mode", joined)
        self.assertIn("agent_state.txt", joined)
        self.assertIn("answer Q1: yes", joined)
        self.assertRegex(self.state_text(), r"LAUNCH manager_term_new0001: pane \| task main-manager \| .* Manager \| since .* \| pid %d \| by manager-open \| pane term_new0001" % self.me)

    def test_3_a_dead_lock_counts_as_no_lock(self):
        with open(self.lock, "w") as fh:
            fh.write("999999 2026-12-17 10:00 old -\n")
        r = self.open_manager()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(len(self.creates()), 1)

    def test_4_plain_opens_nothing_and_says_the_command(self):
        os.remove(self.lock)
        r = self.open_manager(runtime="plain")
        self.assertEqual(r.returncode, 1)
        self.assertIn("NOT OPENED", r.stdout)
        self.assertEqual(self.creates(), [])

    def test_5_a_folder_that_is_not_a_repo_is_refused(self):
        r = self.repo.run("agent-ceo.sh", "open-manager", "/nonexistent/x", env={"HOME": self.home})
        self.assertEqual(r.returncode, 1)
        self.assertIn("REFUSED", r.stdout)

    def test_6_a_reopened_pane_is_no_running_agent_of_the_idle_rule(self):
        os.remove(self.lock)
        self.open_manager()
        self.with_lock()
        r = self.idle_stop()
        self.assertEqual(len(self.wait_sends(1)), 1, r.stdout)


if __name__ == "__main__":
    unittest.main()
