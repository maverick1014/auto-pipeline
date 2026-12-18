"""Examples of manager-on-demand: an idle main manager with a live CEO closes itself, the CEO reopens it.

bin/agent-context.sh (idle part of the Stop hook), bin/agent_context.py (idle, hold /exit), bin/agent-reload.sh
(--text /exit), bin/agent-idle-close.sh, bin/agent-manager-open.sh (agent-ceo.sh open-manager).
Stub orca, temp repos, a temp $HOME with a live CEO registry; no real pane.
"""

import json
import os
import signal
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
from scripthelp import real_transcript  # noqa: E402

from test_agent_context import (ContextCase, QUIET_NO, SID, assistant, sa, FUTURE)  # noqa: E402
from test_agent_reload import RELOAD_STUB  # noqa: E402
import agent_ceo_registry as ceo_reg  # noqa: E402

CREATE_STUB = RELOAD_STUB.replace('''  *) echo '{"ok":true,"result":{}}';;''', '''  "terminal create")
    echo '{"ok":true,"result":{"terminal":{"handle":"term_new0001"}}}';;
  *) echo '{"ok":true,"result":{}}';;''')


# the stub orca of a session that ends on /exit: a send of any text kills the pid named in $ORCA_STUB_DIR/killpid
EXIT_STUB = RELOAD_STUB.replace('    touch "$d/sent"', '    touch "$d/sent"\n    [ -f "$d/killpid" ] && kill "$(cat "$d/killpid")" 2>/dev/null')

QUIET_LOG = "#!/usr/bin/env bash\n[ \"${1:-}\" = goal-open ] && exit 1\necho \"$@\" >> \"$0.log\"\nexit 0\n"


def orphan_sleeper():
    """A `sleep` that no one waits for (reparented to init, so a kill leaves no zombie): the pid of a fake session."""
    out = subprocess.run(["bash", "-c", "sleep 600 >/dev/null 2>&1 </dev/null & echo $!"], capture_output=True, text=True)
    return int(out.stdout.strip())


class IdleCase(ContextCase):
    def setUp(self):
        super().setUp()
        self.repo.stub_tool("orca", EXIT_STUB)
        self.me = orphan_sleeper()      # the session pid: the lock holder, CLAUDE_PID
        self.addCleanup(self.kill_session)
        with open(os.path.join(self.repo.orca_dir, "killpid"), "w") as fh:
            fh.write(str(self.me))
        self.home = self.repo.fake_home()
        self.lock = os.path.join(self.git, "agent_main.lock")
        self.with_lock()
        self.repo.set_repo_conf("ceo_repos", self.repo.dir)
        self.set_ceo(True)
        self.transcript(assistant(40000), sa(40000))       # far under the limit: only the idle rule can act
        self.write_state()
        with open(os.path.join(self.repo.dir, "agent_todo.txt"), "w"):
            pass

    def kill_session(self):
        try:
            os.kill(self.me, signal.SIGKILL)
        except OSError:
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
            json.dump({"repo": self.repo.dir, "session": "ceo-sid", "pid": os.getpid(),
                       "pid_start": ceo_reg.lstart(os.getpid())}, fh)

    def idle_stop(self, runtime="orca", **extra):
        extra.setdefault("HOME", self.home)
        extra.setdefault("CLAUDE_PID", str(self.me))
        extra.setdefault("AGENT_IDLE_EXIT_WAIT", "3")
        return self.stop(runtime, **extra)

    def wait_closed(self, secs=15):
        end = time.time() + secs
        while time.time() < end and "MANAGER CLOSE" not in self.state_text():
            time.sleep(0.2)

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
        self.wait_closed()
        self.assertIn("MANAGER CLOSED idle: resume with", self.state_text())
        self.assertFalse(os.path.exists(self.lock), "the lock is released")
        self.assertNotIn("CLOSE cancelled", self.state_text())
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

    def test_12_plain_a_hint_only_no_state_line_no_release(self):
        r = self.idle_stop("plain")
        msg = json.loads(r.stdout)["systemMessage"]
        self.assertIn("type /exit when done", msg)
        self.assertNotIn("MANAGER CLOSED", self.state_text())
        self.assertTrue(os.path.exists(self.lock), "plain releases nothing: the dead pid frees the seat")
        self.assertEqual(self.sends(), [])

    def test_12b_plain_no_hint_while_a_human_typed_lately(self):
        self.repo.write_bin_script("agent-owner-order.sh", QUIET_NO)
        r = self.idle_stop("plain")
        self.assertEqual(r.stdout.strip(), "")
        self.assertTrue(os.path.exists(self.lock))

    def test_16_the_quiet_floor_is_ten_minutes_even_when_the_setting_is_zero(self):
        self.repo.write_bin_script("agent-owner-order.sh", QUIET_LOG)
        self.repo.set_conf("clear_quiet_min", "0")
        self.idle_stop()
        self.wait_sends(1)
        self.wait_closed()
        with open(os.path.join(self.repo.plugin_bin, "agent-owner-order.sh.log")) as fh:
            self.assertIn("--minutes 10", fh.read())

    def test_17_a_session_just_started_is_not_quiet(self):
        young = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 60))
        self.transcript(assistant(40000, ts=young), sa(40000))
        self.idle_stop()
        time.sleep(4)
        self.assertEqual(self.sends(), [])
        self.assertTrue(os.path.exists(self.lock))
        with open(os.path.join(self.git, "agent_reload.log")) as fh:
            self.assertIn("started less than 10 minutes ago", fh.read())

    def test_19_a_real_shaped_transcript_closes_and_one_without_any_timestamp_fails_closed(self):
        with open(self.tp) as fh:
            first = [json.loads(l)["type"] for l in fh.readlines()[:5]]
        self.assertEqual(first, ["custom-title", "agent-name", "mode", "session-owner", "file-history-snapshot"])
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
        import agent_context as ac
        self.assertEqual(ac.session_young(self.tp, 10), "")
        # odd transcript: one record with no timestamp at all, to prove the reader fails closed
        with open(self.tp, "w") as fh:
            fh.write(json.dumps({"type": "mode", "mode": "auto"}) + "\n")
        self.assertEqual(ac.session_young(self.tp, 10), "the session start cannot be read")

    def test_20_a_seat_taken_by_a_new_holder_is_closed_not_cancelled(self):
        self.idle_stop(AGENT_RELOAD_SETTLE="3")
        with open(self.lock, "w") as fh:
            fh.write("%d 2026-12-17 10:05 other-sid -\n" % os.getpid())     # a new live holder took the seat meanwhile
        self.wait_closed(20)
        self.assertIn("MANAGER CLOSED (seat already taken by %d)" % os.getpid(), self.state_text())
        self.assertNotIn("cancelled", self.state_text())

    def test_18_a_session_that_does_not_end_after_exit_cancels_the_close(self):
        os.remove(os.path.join(self.repo.orca_dir, "killpid"))
        self.idle_stop()
        self.wait_sends(1)
        self.wait_closed()
        self.assertIn("MANAGER CLOSE cancelled", self.state_text())
        self.assertNotIn("MANAGER CLOSED", self.state_text())
        self.assertTrue(os.path.exists(self.lock), "a live session keeps its seat")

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
        real_transcript(self.tp, [assistant(41000, ts=FUTURE, tools=[("Edit", {"file_path": "x"})])], mode="a")
        time.sleep(6)
        self.assertEqual(self.sends(), [])
        self.assertTrue(os.path.exists(self.lock))

    def test_15_the_start_after_the_close_takes_the_seat_and_resumes_from_the_state(self):
        self.idle_stop()
        self.wait_sends(1)
        self.wait_closed()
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

    def test_7_two_calls_in_a_row_one_launch_then_refused(self):
        os.remove(self.lock)
        self.assertEqual(self.open_manager().returncode, 0)
        r = self.open_manager()
        self.assertEqual(r.returncode, 1)
        self.assertIn("already opening", r.stdout)
        self.assertEqual(len(self.creates()), 1)

    def test_8_the_start_that_takes_the_lock_ends_the_claim(self):
        os.remove(self.lock)
        self.open_manager()
        self.assertTrue(os.path.isdir(os.path.join(self.git, "agent_main.opening")))
        r = self.repo.run("agent-start.sh", env={"CLAUDE_PID": str(os.getppid()), "HOME": self.home}, timeout=90)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.git, "agent_main.opening")))

    def test_9_a_stale_claim_is_taken_over_and_a_failed_launch_frees_it(self):
        os.remove(self.lock)
        self.assertEqual(self.open_manager().returncode, 0)
        os.makedirs(os.path.join(self.repo.orca_dir), exist_ok=True)
        r = self.repo.run("agent-ceo.sh", "open-manager", self.repo.dir,
                          env={"AGENT_RUNTIME": "orca", "HOME": self.home, "CLAUDE_PID": str(self.me), "AGENT_OPEN_TTL": "0"}, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(len(self.creates()), 2)

    def test_10_a_launch_that_did_not_happen_leaves_no_claim(self):
        os.remove(self.lock)
        plain = self.open_manager(runtime="plain")
        self.assertEqual(plain.returncode, 1)
        self.assertIn("NOT OPENED", plain.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.git, "agent_main.opening")))
        self.assertEqual(self.open_manager().returncode, 0)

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
