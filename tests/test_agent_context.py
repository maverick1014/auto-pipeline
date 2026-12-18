"""Tests of the context guard (context-auto-clear): bin/agent-context.sh (Stop hook), bin/agent_context.py,
agent-reload.sh self --text, agent-file.sh context-stats and the todo done mark.

Stub transcripts (jsonl) and a stub orca (test_agent_reload.RELOAD_STUB); no real pane, no real transcript.
"""

import glob
import json
import os
import signal
import sys
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import ScriptCase, real_transcript  # noqa: E402
from test_agent_reload import RELOAD_STUB, KNOBS, EMPTY_BOX, tail_json, HANDLE  # noqa: E402

SID = "sess-ctx-1"
OLD = "2026-01-01T10:00:00.000Z"
FUTURE = "2099-01-01T10:00:00.000Z"
STATE_TS = "2098-01-01T10:00:00.000Z"   # after every mark written now, before FUTURE


def assistant(total, ts=OLD, tools=(), sidechain=False):
    """One assistant record whose usage sums to `total` tokens (split over the three counters)."""
    content = [{"type": "text", "text": "ok"}] + [
        {"type": "tool_use", "name": n, "input": i} for n, i in tools]
    return {"type": "assistant", "timestamp": ts, "isSidechain": sidechain,
            "message": {"role": "assistant", "content": content,
                        "usage": {"input_tokens": 10, "cache_read_input_tokens": total - 110,
                                  "cache_creation_input_tokens": 100, "output_tokens": 50}}}


def sa(total, ts=STATE_TS):
    """An assistant record that runs `agent-file.sh state add` (this session's own state write)."""
    return assistant(total, ts=ts, tools=[("Bash", {"command": "/p/bin/agent-file.sh state add \"progress\""})])


NO_GOAL = '[ "${1:-}" = goal-open ] && { echo none; exit 1; }\n'   # the stub reads no transcript: no open /goal
QUIET_YES = "#!/usr/bin/env bash\n" + NO_GOAL + "exit 0\n"
GOAL_OPEN = "#!/usr/bin/env bash\n[ \"${1:-}\" = goal-open ] && echo open\nexit 0\n"   # an open /goal, no human typed
QUIET_NO = "#!/usr/bin/env bash\n" + NO_GOAL + "echo 'typed 10:00'\nexit 1\n"


class ContextCase(ScriptCase):
    script = "agent-context.sh"

    def setUp(self):
        super().setUp()
        self.repo.stub_tool("orca", RELOAD_STUB)
        os.makedirs(self.repo.orca_dir, exist_ok=True)
        for name in ("read.json", "read_after.json"):
            with open(os.path.join(self.repo.orca_dir, name), "w") as fh:
                fh.write(tail_json(EMPTY_BOX))
        self.tp = os.path.join(self.repo.base, "transcript.jsonl")
        self.state = os.path.join(self.repo.dir, "agent_state.txt")
        self.git = os.path.join(self.repo.dir, ".git")
        self.addCleanup(self.kill_waiters)
        self.repo.write_bin_script("agent-owner-order.sh", QUIET_YES)   # no human typed lately

    def transcript(self, *recs):
        real_transcript(self.tp, recs, sid=SID)

    def write_state(self, line="progress | 2026-12-17 10:00"):
        with open(self.state, "a") as fh:
            fh.write(line + "\n")

    def close_mark(self):
        with open(os.path.join(self.git, "agent_context_closed_" + SID), "w"):
            pass

    def ask_open(self):
        with open(os.path.join(self.git, "agent_ask.txt"), "w") as fh:
            fh.write("Q1 | open | 2026-12-17 10:00 | which way?\n")

    def env(self, runtime="plain", **extra):
        env = dict(KNOBS, AGENT_RUNTIME=runtime, AGENT_CONTEXT_GAP_MIN="20")
        if runtime == "orca":
            env["ORCA_TERMINAL_HANDLE"] = HANDLE
        env.update(extra)
        return env

    def stop(self, runtime="plain", payload=None, **extra):
        data = {"session_id": SID, "transcript_path": self.tp, "cwd": self.repo.dir,
                "hook_event_name": "Stop"}
        data.update(payload or {})
        return self.repo.run("agent-context.sh", stdin=json.dumps(data), env=self.env(runtime, **extra), timeout=60)

    def sends(self):
        return [c for c in self.repo.calls() if c[:2] == ["terminal", "send"]]

    def wait_sends(self, n, secs=15):
        end = time.time() + secs
        while time.time() < end:
            if len(self.sends()) >= n:
                break
            time.sleep(0.1)
        time.sleep(0.4)   # a second send, if the bug existed, would land by now
        return self.sends()

    def kill_waiters(self):
        for pf in glob.glob(os.path.join(self.git, "agent_reload_*.pid")):
            try:
                with open(pf) as fh:
                    os.kill(int(fh.read().strip()), signal.SIGTERM)
            except (OSError, ValueError):
                pass

    def state_text(self):
        try:
            with open(self.state) as fh:
                return fh.read()
        except OSError:
            return ""


class TestExamples(ContextCase):
    def test_1_over_the_limit_state_written_compact_queued_once(self):
        self.transcript(assistant(200000), sa(200000))
        self.write_state()
        r = self.stop("orca")
        self.assertEqual(r.returncode, 0, r.stderr)
        sent = self.wait_sends(1)
        self.assertEqual(len(sent), 1)
        self.assertIn("/compact", sent[0])
        self.assertIn("CONTEXT /compact queued: 200000 tokens (limit 150000)", self.state_text())
        # a second Stop at once: the anti-loop holds, nothing more is queued
        self.stop("orca")
        self.assertEqual(len(self.wait_sends(1)), 1)

    def test_2_task_closed_clear_queued(self):
        self.transcript(assistant(40000), sa(40000))        # far under the limit
        self.write_state()
        self.close_mark()
        self.stop("orca")
        sent = self.wait_sends(1)
        self.assertEqual(len(sent), 1)
        self.assertIn("/clear", sent[0])
        self.assertNotIn("/compact", sent[0])
        self.assertIn("CONTEXT /clear queued", self.state_text())
        self.assertFalse(os.path.exists(os.path.join(self.git, "agent_context_closed_" + SID)))

    def test_3_closed_and_over_is_clear(self):
        self.transcript(assistant(300000), sa(300000))
        self.write_state()
        self.close_mark()
        self.stop("orca")
        self.assertIn("/clear", self.wait_sends(1)[0])

    def test_4_under_the_limit_nothing(self):
        self.transcript(assistant(149999), sa(149999))
        self.write_state()
        r = self.stop("orca")
        self.assertEqual(r.stdout.strip(), "")
        self.assertEqual(self.wait_sends(0), [])
        self.assertNotIn("CONTEXT", self.state_text())

    def test_5_open_unrecorded_question_nothing(self):
        self.transcript(assistant(300000), sa(300000))
        self.write_state()
        self.close_mark()
        self.ask_open()
        r = self.stop("orca")
        self.assertEqual(r.stdout.strip(), "")
        self.assertEqual(self.wait_sends(0), [])

    def test_6_subagent_nothing(self):
        self.transcript(assistant(300000), sa(300000))
        self.write_state()
        r = self.stop("orca", payload={"agent_id": "sub-1"})
        self.assertEqual(r.stdout.strip(), "")
        self.assertEqual(self.wait_sends(0), [])

    def test_7_worker_and_deputy_nothing_task_manager_acts(self):
        self.transcript(assistant(300000), sa(300000))
        self.write_state()
        for role in ("worker", "fast-lane-deputy", "merge-deputy"):
            r = self.stop("orca", AGENT_ROLE=role)
            self.assertEqual(r.stdout.strip(), "")
        self.assertEqual(self.wait_sends(0), [])
        self.stop("orca", AGENT_ROLE="task-manager")
        self.assertEqual(len(self.wait_sends(1)), 1)

    def test_8_anti_loop_then_again_after_the_gap(self):
        self.transcript(assistant(200000), sa(200000))
        self.write_state()
        self.stop("plain")
        r = self.stop("plain")
        self.assertEqual(r.stdout.strip(), "")        # inside the gap
        r = self.stop("plain", AGENT_CONTEXT_GAP_MIN="0")   # gap off: queued again
        self.assertIn("/compact", r.stdout)

    def test_9_plain_one_instruction_line(self):
        self.transcript(assistant(200000), sa(200000))
        self.write_state()
        r = self.stop("plain")
        self.assertEqual(len(r.stdout.strip().splitlines()), 1)
        self.assertIn("Type /compact", json.loads(r.stdout)["systemMessage"])
        self.assertEqual(self.repo.calls(), [])        # no pane touched
        self.close_mark()
        r = self.stop("plain", AGENT_CONTEXT_GAP_MIN="0")
        self.assertIn("Type /clear", json.loads(r.stdout)["systemMessage"])

    def test_10_unwritten_state_asks_once_and_queues_nothing(self):
        self.write_state()
        time.sleep(0.05)
        # the last code change is newer than the last state line
        self.transcript(assistant(200000, ts=FUTURE, tools=[("Edit", {"file_path": "x"})]))
        r = self.stop("orca")
        out = json.loads(r.stdout)
        self.assertEqual(out["decision"], "block")
        self.assertIn("state add", out["reason"])
        self.assertEqual(self.wait_sends(0), [])
        r = self.stop("orca")                           # asked once per gap
        self.assertEqual(r.stdout.strip(), "")
        self.assertEqual(self.wait_sends(0), [])

    def test_11_git_commit_is_a_code_change(self):
        self.write_state()
        self.transcript(assistant(200000, ts=FUTURE, tools=[("Bash", {"command": "git commit -m x"})]))
        self.assertEqual(json.loads(self.stop("plain").stdout)["decision"], "block")

    def test_12_a_stop_already_blocked_does_not_block_again(self):
        self.write_state()
        self.transcript(assistant(200000, ts=FUTURE, tools=[("Edit", {"file_path": "x"})]))
        r = self.stop("plain", payload={"stop_hook_active": True})
        self.assertEqual(r.stdout.strip(), "")

    def test_13_limit_zero_is_off(self):
        self.repo.set_conf("context_clear_at", "0")
        self.transcript(assistant(900000), sa(900000))
        self.write_state()
        self.close_mark()
        r = self.stop("orca")
        self.assertEqual(r.stdout.strip(), "")
        self.assertEqual(self.wait_sends(0), [])

    def test_14_sidechain_records_are_not_the_context(self):
        self.write_state()
        self.transcript(assistant(40000), assistant(900000, sidechain=True))
        r = self.stop("orca")
        self.assertEqual(r.stdout.strip(), "")

    def test_15_no_transcript_no_repo_no_noise(self):
        r = self.stop("orca", payload={"transcript_path": "/nonexistent/x.jsonl"})
        self.assertEqual((r.returncode, r.stdout.strip(), r.stderr.strip()), (0, "", ""))


class TestProofAndGates(ContextCase):
    def test_state_touched_by_another_writer_is_no_proof(self):
        # a merge, then the closed mark, then the shared state file touched by another writer, no state add
        self.transcript(assistant(40000, ts=OLD, tools=[("Bash", {"command": "git merge t1"})]))
        self.close_mark()
        self.write_state("LAUNCH k: reviewer | other writer | 2026-12-17 10:00")
        r = self.stop("orca")
        self.assertEqual(json.loads(r.stdout)["decision"], "block")
        self.assertEqual(self.wait_sends(0), [])
        self.assertTrue(os.path.exists(os.path.join(self.git, "agent_context_closed_" + SID)))   # not consumed

    def test_state_add_before_the_closed_mark_is_no_proof(self):
        self.transcript(assistant(40000), sa(40000, ts="2000-01-01T00:00:00Z"))
        self.close_mark()
        self.assertEqual(json.loads(self.stop("orca").stdout)["decision"], "block")

    def test_state_add_after_the_change_is_proof(self):
        self.transcript(assistant(200000, ts=OLD, tools=[("Edit", {"file_path": "x"})]), sa(200000))
        r = self.stop("orca")
        self.assertEqual(len(self.wait_sends(1)), 1)

    def test_second_session_nothing(self):
        self.transcript(assistant(300000), sa(300000))
        with open(os.path.join(self.git, "agent_main.lock"), "w") as fh:
            fh.write("%d 2026-12-17 10:00 other-sid -\n" % os.getpid())
        r = self.stop("orca", CLAUDE_PID="999999")
        self.assertEqual(r.stdout.strip(), "")
        self.assertEqual(self.wait_sends(0), [])

    def test_ceo_sees_the_questions_of_every_repo(self):
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
        import agent_context as ac
        import agent_ceo
        self.transcript(assistant(300000), sa(300000))
        with mock.patch.object(ac, "is_ceo", return_value=True), \
                mock.patch.object(ac, "limit", return_value=150000), \
                mock.patch.object(agent_ceo, "questions_data", return_value={"count": 1}):
            self.assertEqual(ac.decide(self.tp, SID, self.state, os.path.join(self.git, "none.txt"), self.git, False, "second", "/r"), "NONE")
            self.assertEqual(ac.hold(self.git, self.repo.dir, SID, "", "/r"), "an owner question is open")
        with mock.patch.object(ac, "is_ceo", return_value=True), \
                mock.patch.object(ac, "limit", return_value=150000), \
                mock.patch.object(agent_ceo, "questions_data", return_value={"count": 0}):
            self.assertTrue(ac.decide(self.tp, SID, self.state, os.path.join(self.git, "none.txt"), self.git, False, "second", "/r").startswith("QUEUE"))

    def test_waiter_gives_up_when_a_question_opens_before_the_send(self):
        self.transcript(assistant(200000), sa(200000))
        self.stop("orca", AGENT_RELOAD_SETTLE="3")          # queued, the waiter settles 3 s first
        self.ask_open()                                     # opened meanwhile, before its send
        time.sleep(6)
        self.assertEqual(self.sends(), [])
        with open(os.path.join(self.git, "agent_reload.log")) as fh:
            self.assertIn("an owner question is open", fh.read())

    def test_waiter_waits_for_the_human_quiet_rule(self):
        self.repo.write_bin_script("agent-owner-order.sh", QUIET_NO)
        self.transcript(assistant(200000), sa(200000))
        self.stop("orca")
        time.sleep(4)
        self.assertEqual(self.sends(), [])
        with open(os.path.join(self.git, "agent_reload.log")) as fh:
            self.assertIn("held: a human typed within 30 minutes", fh.read())

    def test_waiter_waits_while_an_agent_of_this_session_runs(self):
        line = ("LAUNCH k1: deputy | task t1 | a deputy | since 2099-01-01 10:00 | pid %d | by main | agent a1\n" % os.getpid())
        self.write_state(line.strip())
        self.transcript(assistant(200000), sa(200000))
        self.stop("orca", CLAUDE_PID=str(os.getpid()))
        time.sleep(4)
        self.assertEqual(self.sends(), [])
        with open(os.path.join(self.git, "agent_reload.log")) as fh:
            self.assertIn("still running", fh.read())


class TestRound3(ContextCase):
    def append(self, rec):
        real_transcript(self.tp, [rec], mode="a")

    def queued_clear(self):
        self.transcript(assistant(40000), sa(40000))
        self.close_mark()
        self.stop("orca", AGENT_RELOAD_SETTLE="3")      # queued; the waiter settles 3 s before its first check

    def log(self):
        with open(os.path.join(self.git, "agent_reload.log")) as fh:
            return fh.read()

    def test_a_code_change_between_queue_and_send_stops_the_clear(self):
        self.queued_clear()
        self.append(assistant(41000, ts=FUTURE, tools=[("Edit", {"file_path": "x"})]))
        time.sleep(6)
        self.assertEqual(self.sends(), [])
        self.assertIn("not sent: a code change", self.log())
        # the mark is back and the room is free: the next Stop decides again
        self.assertTrue(os.path.exists(os.path.join(self.git, "agent_context_closed_" + SID)))
        self.assertNotIn("last", json.load(open(os.path.join(self.git, "agent_context_%s.json" % SID))))

    def test_a_human_prompt_between_queue_and_send_stops_the_clear(self):
        self.queued_clear()
        self.append({"type": "user", "timestamp": FUTURE, "message": {"role": "user", "content": "one more thing"}})
        time.sleep(6)
        self.assertEqual(self.sends(), [])
        self.assertIn("not sent: a new human prompt", self.log())

    def test_an_open_goal_holds_the_clear(self):
        self.repo.write_bin_script("agent-owner-order.sh", GOAL_OPEN)
        self.queued_clear()
        time.sleep(7)
        self.assertEqual(self.sends(), [])
        self.assertIn("held: this chat has an open /goal", self.log())

    def test_an_open_goal_does_not_hold_a_compact(self):
        self.repo.write_bin_script("agent-owner-order.sh", GOAL_OPEN)
        self.transcript(assistant(200000), sa(200000))
        self.stop("orca")
        sent = self.wait_sends(1)
        self.assertEqual(len(sent), 1)
        self.assertIn("/compact", sent[0])

    def test_a_finished_background_task_does_not_stop_the_clear(self):
        self.queued_clear()
        self.append({"type": "user", "timestamp": FUTURE, "origin": {"kind": "task-notification"},
                     "message": {"role": "user", "content": "<task-notification>done</task-notification>"}})
        self.assertEqual(len(self.wait_sends(1, secs=15)), 1)

    def test_machine_records_are_not_a_human_prompt(self):
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
        import agent_context as ac

        def user(content, **extra):
            rec = {"type": "user", "timestamp": FUTURE, "message": {"role": "user", "content": content}}
            rec.update(extra)
            return rec
        machine = [
            user("x", origin={"kind": "task-notification"}),
            user("<task-notification>x</task-notification>"),
            user("<command-name>/foo</command-name>"),
            user([{"type": "text", "text": "<local-command-stdout>ok</local-command-stdout>"}]),
            user("[Orca: pane note]"),
            user([{"type": "tool_result", "tool_use_id": "t9", "content": "done"}]),
            user("meta", isMeta=True)]
        for rec in machine:
            with self.subTest(rec=rec):
                self.assertFalse(ac.is_human_prompt(rec))
                self.transcript(assistant(40000), sa(40000), rec)
                self.assertEqual(ac.hold(self.git, self.repo.dir, SID, "", "/r", self.tp, "0", "/clear"), "ok")
        self.assertTrue(ac.is_human_prompt(user("hello")))
        self.assertTrue(ac.is_human_prompt(user("hello", origin={"kind": "human"})))
        self.assertTrue(ac.is_human_prompt(user("<task-notification>x", origin={"kind": "human"})))

    def test_a_compact_is_not_stopped_by_new_work(self):
        self.transcript(assistant(200000), sa(200000))
        self.stop("orca", AGENT_RELOAD_SETTLE="2")
        self.append(assistant(201000, ts=FUTURE, tools=[("Edit", {"file_path": "x"})]))
        self.assertEqual(len(self.wait_sends(1, secs=15)), 1)

    def test_a_give_up_is_told_once_and_the_reload_marker_is_untouched(self):
        self.repo.write_bin_script("agent-owner-order.sh", QUIET_NO)
        self.transcript(assistant(200000), sa(200000))
        self.stop("orca")
        time.sleep(5)                                       # 2 tries, then the waiter gives up
        self.assertEqual(self.sends(), [])
        r = self.stop("orca")
        msg = json.loads(r.stdout)["systemMessage"]
        self.assertIn("CONTEXT: /compact not sent (held: a human typed", msg)
        self.assertIn("type /compact", msg)
        self.assertEqual(self.stop("orca").stdout.strip(), "")            # once
        self.assertEqual(glob.glob(os.path.join(self.git, "agent_stale_*")), [])

    def test_the_state_line_goes_to_the_sessions_own_folder(self):
        wt = os.path.join(self.repo.base, "wt-tm")
        import subprocess
        subprocess.run(["git", "-C", self.repo.dir, "worktree", "add", "-q", "-b", "wt-tm", wt], check=True, capture_output=True)
        self.transcript(assistant(200000), sa(200000))
        self.stop("plain", payload={"cwd": wt}, AGENT_ROLE="task-manager")
        with open(os.path.join(wt, "agent_state.txt")) as fh:
            self.assertIn("CONTEXT /compact queued", fh.read())
        self.assertNotIn("CONTEXT /compact queued", self.state_text())

    def test_an_errored_or_quoted_state_add_is_no_proof(self):
        for cmd, err in (("echo agent-file.sh state add x", False), ("grep 'agent-file.sh state add' notes", False),
                         ("/p/bin/agent-file.sh state add \"x\"", True)):
            with self.subTest(cmd=cmd):
                rec = assistant(200000, ts=STATE_TS, tools=[("Bash", {"command": cmd})])
                rec["message"]["content"][1]["id"] = "tu1"
                recs = [assistant(200000), rec]
                if err:
                    recs.append({"type": "user", "timestamp": STATE_TS, "message": {"role": "user", "content": [
                        {"type": "tool_result", "tool_use_id": "tu1", "is_error": True, "content": "refused"}]}})
                self.transcript(*recs)
                self.assertEqual(json.loads(self.stop("plain", AGENT_CONTEXT_GAP_MIN="0").stdout)["decision"], "block")

    def test_a_state_add_after_a_command_separator_counts(self):
        rec = assistant(200000, ts=STATE_TS, tools=[("Bash", {"command": "cd /x && \"/a b/bin/agent-file.sh\" state add \"p\""})])
        self.transcript(assistant(200000), rec)
        self.assertIn("Type /compact", json.loads(self.stop("plain").stdout)["systemMessage"])

    def test_a_separator_inside_quotes_is_no_command_position(self):
        for cmd in ('echo "x; agent-file.sh state add y"', "echo 'a && agent-file.sh state add y'",
                    'echo "a\nb | agent-file.sh state add y"'):
            with self.subTest(cmd=cmd):
                self.transcript(assistant(200000), assistant(200000, ts=STATE_TS, tools=[("Bash", {"command": cmd})]))
                self.assertEqual(json.loads(self.stop("plain", AGENT_CONTEXT_GAP_MIN="0").stdout)["decision"], "block")

    def test_a_note_with_newlines_and_control_characters_stays_valid_json(self):
        with open(os.path.join(self.git, "agent_context_%s.json" % SID), "w") as fh:
            json.dump({"failed": "held: a\nb\tc\x01 \"q\" \\ end"}, fh)
        self.transcript(assistant(40000))
        out = self.stop("plain").stdout
        self.assertEqual(len(out.strip().splitlines()), 1)
        self.assertIn("held: a", json.loads(out)["systemMessage"])

    def test_unreadable_checks_fail_closed(self):
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
        import agent_context as ac
        with mock.patch.dict(sys.modules, {"agent_board": None}):
            self.assertTrue(ac.running_agent(self.repo.dir, "123"))
        with mock.patch.dict(sys.modules, {"agent_ceo": None}):
            self.assertTrue(ac.ceo_open_question("/r"))
        self.assertEqual(ac.hold(self.git, self.repo.dir, SID, "", "/r", "/nonexistent/t.jsonl", "0", "/clear"),
                         "the transcript cannot be read")


class TestReloadText(ContextCase):
    script = "agent-reload.sh"

    def run_self(self, *args):
        self.transcript(assistant(40000), sa(40000))
        return self.repo.run("agent-reload.sh", "self", *args, env=self.env("orca", AGENT_CONTEXT_TRANSCRIPT=self.tp, AGENT_RELOAD_SID=SID), timeout=30)

    def test_text_clear_has_its_own_pid_file(self):
        self.run_self("--text", "/clear")
        self.run_self()   # the plain reload waiter does not clash
        self.assertEqual(len(self.wait_sends(2)), 2)
        texts = sorted(c[c.index("--text") + 1] for c in self.sends())
        self.assertEqual(texts, ["/clear", "/reload-plugins"])

    def test_unknown_text_is_refused(self):
        r = self.run_self("--text", "rm -rf")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(self.sends(), [])

    def test_no_pane_line_names_the_text(self):
        r = self.repo.run("agent-reload.sh", "self", "--text", "/compact", env={}, timeout=30)
        self.assertEqual(r.returncode, 1)
        self.assertIn("type /compact", r.stdout)


class TestStats(ContextCase):
    def test_average_over_the_last_n_calls(self):
        folder = os.path.join(self.repo.base, "projects", "p")
        os.makedirs(folder)
        recs = [assistant(100000, ts="2026-12-01T10:00:0%dZ" % i) for i in range(5)]
        recs += [assistant(300000, ts="2026-12-02T10:00:0%dZ" % i) for i in range(5)]
        recs.append(assistant(999999, ts="2026-12-03T10:00:00Z", sidechain=True))   # not counted
        real_transcript(os.path.join(folder, "a.jsonl"), recs)
        d = os.path.join(self.repo.base, "projects")
        r = self.repo.run("agent-file.sh", "context-stats", "--dir", d, env=self.env())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("10 calls", r.stdout)
        self.assertIn("average context per call: 200000 tokens", r.stdout)
        r = self.repo.run("agent-file.sh", "context-stats", "--dir", d, "--last", "5", env=self.env())
        self.assertIn("average context per call: 300000 tokens", r.stdout)
        self.assertIn("calls at or over the limit (150000): 5 (100%)", r.stdout)

    def test_a_message_id_counts_once_and_folders_filter(self):
        d = os.path.join(self.repo.base, "projects2")
        os.makedirs(os.path.join(d, "mgr"))
        os.makedirs(os.path.join(d, "x-worktrees-y"))
        a = assistant(100000, ts="2026-12-01T10:00:01Z")
        a["message"]["id"] = "msg-1"
        b = assistant(100000, ts="2026-12-01T10:00:02Z")      # a second content block of the same message
        b["message"]["id"] = "msg-1"
        c = assistant(300000, ts="2026-12-01T10:00:03Z")
        c["message"]["id"] = "msg-2"
        real_transcript(os.path.join(d, "mgr", "a.jsonl"), [a, b, c])
        w = assistant(900000, ts="2026-12-01T10:00:04Z")
        w["message"]["id"] = "msg-3"
        real_transcript(os.path.join(d, "x-worktrees-y", "b.jsonl"), [w])
        r = self.repo.run("agent-file.sh", "context-stats", "--dir", d, "--skip", "worktrees", env=self.env())
        self.assertIn("2 calls", r.stdout)
        self.assertIn("average context per call: 200000 tokens", r.stdout)
        r = self.repo.run("agent-file.sh", "context-stats", "--dir", d, "--match", "worktrees", env=self.env())
        self.assertIn("average context per call: 900000 tokens", r.stdout)

    def test_no_transcripts(self):
        r = self.repo.run("agent-file.sh", "context-stats", "--dir", os.path.join(self.repo.base, "none"), env=self.env())
        self.assertEqual(r.returncode, 0)
        self.assertIn("no calls found", r.stdout)

    def test_bad_option(self):
        r = self.repo.run("agent-file.sh", "context-stats", "--last", "x", env=self.env())
        self.assertEqual(r.returncode, 2)


class TestTodoDoneMark(ContextCase):
    script = "agent-file.sh"

    def test_todo_done_leaves_the_mark_for_this_session_only(self):
        r = self.repo.run("agent-file.sh", "todo", "add", "t1", "small", "x", "5", env=self.env())
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.repo.run("agent-file.sh", "todo", "done", "t1", "ok", env=self.env(CLAUDE_CODE_SESSION_ID=SID))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.git, "agent_context_closed_" + SID)))


if __name__ == "__main__":
    unittest.main()
