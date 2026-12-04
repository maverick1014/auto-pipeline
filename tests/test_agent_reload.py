"""Tests of bin/agent-reload.sh: a session types /reload-plugins into its own Orca pane (auto-reload-plugins).

A stub `orca` sits first on PATH (it logs every call; answers come from files in the stub folder), the
handle is a fake one, and every waiter ends inside its test. No test reaches the real orca or a real pane.
"""

import glob
import json
import os
import signal
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import ScriptCase  # noqa: E402

HANDLE = "term_fake0000"
RULE = "─" * 40
NAME_RULE = "─" * 20 + " auto-pipeline Manager ─"
BAR = "❯"

# Answers from files in $ORCA_STUB_DIR: wait_fail, wait_sleep (seconds), read.json, read_after.json (after a send).
RELOAD_STUB = r"""#!/usr/bin/env bash
{ printf 'CALL'; for a in "$@"; do printf '\t%s' "$a"; done; printf '\n'; } >> "$ORCA_STUB_LOG"
d="$ORCA_STUB_DIR"
case "${1:-} ${2:-}" in
  "terminal wait")
    [ -f "$d/wait_sleep" ] && sleep "$(cat "$d/wait_sleep")"
    if [ -f "$d/wait_fail" ]; then echo '{"ok":false,"error":{"code":"timeout"}}'; exit 1; fi
    if [ -f "$d/wait_unsat" ]; then echo '{"ok":true,"result":{"wait":{"satisfied":false}}}'; exit 0; fi
    echo '{"ok":true,"result":{"wait":{"satisfied":true}}}';;
  "terminal read")
    f="$d/read.json"; [ -f "$d/sent" ] && [ -f "$d/read_after.json" ] && f="$d/read_after.json"
    cat "$f";;
  "terminal send")
    touch "$d/sent"
    echo '{"ok":true,"result":{"send":{"accepted":true}}}';;
  *) echo '{"ok":true,"result":{}}';;
esac
"""

KNOBS = {"AGENT_RELOAD_TRIES": "2", "AGENT_RELOAD_SLEEP": "0.2", "AGENT_RELOAD_CONFIRM_SLEEP": "0",
         "AGENT_RELOAD_WAIT_MS": "5000", "AGENT_RELOAD_SETTLE": "0"}


def tail_json(lines, **extra):
    term = {"tail": lines, "source": "screen"}
    term.update(extra)
    term = {k: v for k, v in term.items() if v is not None}   # source=None: the key is missing
    return json.dumps({"ok": True, "result": {"terminal": term}})


EMPTY_BOX = ["  some output", NAME_RULE, BAR, RULE, "  ⏵⏵ auto mode on"]
TYPED_BOX = ["  some output", NAME_RULE, BAR + " hello", RULE, "  ⏵⏵ auto mode on"]
DIALOG = ["  Do you want to run this?", BAR + " 1. Yes", "  2. No", "  Esc to cancel"]
RELOADED = ["  " + BAR + " /reload-plugins", "  ⎿  Reloaded: 3 plugins · 12 skills"]


class ReloadCase(ScriptCase):
    script = "agent-reload.sh"

    def setUp(self):
        super().setUp()
        self.repo.stub_tool("orca", RELOAD_STUB)
        os.makedirs(self.repo.orca_dir, exist_ok=True)
        self.set_read(EMPTY_BOX)
        self.set_after(RELOADED)
        self.addCleanup(self.kill_waiters)

    # stub answers
    def stub_file(self, name, text):
        with open(os.path.join(self.repo.orca_dir, name), "w") as fh:
            fh.write(text)

    def set_read(self, lines, **extra):
        self.stub_file("read.json", tail_json(lines, **extra))

    def fail_marker(self, sid="s-1"):
        path = self.repo.path(".git", "agent_stale_%s.reload" % sid)
        if not os.path.exists(path):
            return None
        with open(path) as fh:
            return fh.read().splitlines()

    def set_after(self, lines):
        self.stub_file("read_after.json", tail_json(lines))

    def env(self, **extra):
        env = dict(KNOBS, ORCA_TERMINAL_HANDLE=HANDLE)
        env.update(extra)
        return env

    def reload(self, *args, env=None):
        return self.repo.run("agent-reload.sh", *args, env=self.env() if env is None else env, timeout=30)

    def pidfiles(self):
        return glob.glob(self.repo.path(".git", "agent_reload_*.pid"))

    def kill_waiters(self):
        for pf in self.pidfiles():
            try:
                with open(pf) as fh:
                    os.kill(int(fh.read().strip()), signal.SIGTERM)
            except (OSError, ValueError):
                pass

    def wait_ended(self, secs=15):
        end = time.time() + secs
        while time.time() < end:
            if not self.pidfiles():
                return
            time.sleep(0.1)
        self.fail("the waiter did not end in %s s" % secs)

    def log(self):
        path = self.repo.path(".git", "agent_reload.log")
        if not os.path.exists(path):
            return ""
        with open(path) as fh:
            return fh.read()

    def kinds(self):
        return [" ".join(c[:2]) for c in self.repo.calls()]

    def sends(self):
        return [c for c in self.repo.calls() if c[:2] == ["terminal", "send"]]


class TestSelf(ReloadCase):
    def test_1_no_handle(self):
        r = self.reload("self", env={})
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.strip(), "RELOAD: not in an Orca pane: type /reload-plugins")
        self.assertEqual(self.repo.calls(), [])
        self.assertEqual(self.pidfiles(), [])

    def test_1b_no_orca_command(self):
        self.repo.no_orca()
        r = self.reload("self")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.strip(), "RELOAD: not in an Orca pane: type /reload-plugins")
        self.assertEqual(self.pidfiles(), [])

    def test_2_empty_box_gets_one_send(self):
        r = self.reload("self")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.wait_ended()
        sends = self.sends()
        self.assertEqual(len(sends), 1, self.repo.calls())
        self.assertIn("--enter", sends[0])
        self.assertEqual(sends[0][sends[0].index("--text") + 1], "/reload-plugins")
        self.assertEqual(sends[0][sends[0].index("--terminal") + 1], HANDLE)
        self.assertEqual(self.kinds()[0], "terminal wait")
        self.assertTrue(self.log().strip().endswith(" sent"), self.log())
        self.assertEqual(self.log().count("\n"), 1, self.log())

    def test_2b_sent_not_confirmed(self):
        self.set_after(["  nothing here"])
        self.reload("self")
        self.wait_ended()
        self.assertEqual(len(self.sends()), 1)
        self.assertTrue(self.log().strip().endswith(" sent, not confirmed"), self.log())

    def test_3_typed_text_is_never_overwritten(self):
        self.set_read(TYPED_BOX)
        self.reload("self", env=self.env(AGENT_RELOAD_TRIES="1"))
        self.wait_ended()
        self.assertEqual(self.sends(), [])
        self.assertIn("input box not empty", self.log())

    def test_4_permission_dialog_gets_no_send(self):
        self.set_read(DIALOG)
        self.reload("self", env=self.env(AGENT_RELOAD_TRIES="1"))
        self.wait_ended()
        self.assertEqual(self.sends(), [])
        self.assertIn("input box not empty", self.log())

    def test_4b_an_unreadable_tail_fails_closed(self):
        for text in ("not json", '{"ok":true,"result":{}}', tail_json([])):
            with self.subTest(text=text):
                self.stub_file("read.json", text)
                self.reload("self", env=self.env(AGENT_RELOAD_TRIES="1"))
                self.wait_ended()
                self.assertEqual(self.sends(), [])

    def test_4c_a_box_without_the_rules_is_not_empty(self):
        self.set_read(["  output", BAR, "  more"])
        self.reload("self", env=self.env(AGENT_RELOAD_TRIES="1"))
        self.wait_ended()
        self.assertEqual(self.sends(), [])

    def test_4d_the_box_frees_up_on_a_later_try(self):
        self.set_read(TYPED_BOX)
        self.reload("self", env=self.env(AGENT_RELOAD_TRIES="40", AGENT_RELOAD_SLEEP="0.3"))
        time.sleep(1.0)
        self.assertEqual(self.sends(), [])
        self.set_read(EMPTY_BOX)
        self.wait_ended()
        self.assertEqual(len(self.sends()), 1)

    def run_once(self, **extra):
        self.reload("self", env=self.env(AGENT_RELOAD_TRIES="1", AGENT_RELOAD_SID="s-1", **extra))
        self.wait_ended()

    def test_3b_a_draft_in_the_composer_is_never_overwritten(self):
        # real Orca: the typed text is in draft, the tail shows a lone mark
        self.set_read(EMPTY_BOX, draft="hello", source="screen")
        self.run_once()
        self.assertEqual(self.sends(), [])
        self.assertEqual(self.fail_marker(), ["fail", "input box not empty"])

    def test_3c_an_empty_or_missing_draft_is_an_empty_box(self):
        for extra in ({"draft": ""}, {"source": "screen"}, {}):
            with self.subTest(extra=extra):
                self.set_read(EMPTY_BOX, **extra)
                try:
                    os.remove(os.path.join(self.repo.orca_dir, "sent"))
                except OSError:
                    pass
                before = len(self.sends())
                self.run_once()
                self.assertEqual(len(self.sends()), before + 1)

    def test_3c2_a_missing_source_or_a_odd_draft_sends_nothing(self):
        for extra in ({"source": None}, {"draft": "  "}, {"draft": {"x": 1}}, {"draft": 0}):
            with self.subTest(extra=extra):
                self.set_read(EMPTY_BOX, **extra)
                self.run_once()
                self.assertEqual(self.sends(), [])

    def test_3c3_a_missing_source_is_unreadable(self):
        self.set_read(EMPTY_BOX, source=None)
        self.run_once()
        self.assertEqual(self.fail_marker(), ["fail", "pane unreadable"])

    def test_3d_a_stream_read_is_not_the_screen(self):
        self.set_read(EMPTY_BOX, source="stream")
        self.run_once()
        self.assertEqual(self.sends(), [])
        self.assertEqual(self.fail_marker(), ["fail", "pane unreadable"])
        self.set_read(EMPTY_BOX, source="screen-unavailable")
        self.run_once()
        self.assertEqual(self.sends(), [])

    def test_3e_the_read_asks_for_the_screen(self):
        self.run_once()
        reads = [c for c in self.repo.calls() if c[:2] == ["terminal", "read"]]
        self.assertTrue(reads)
        for c in reads:
            self.assertIn("--screen", c)

    def test_3f_not_satisfied_is_not_idle(self):
        self.stub_file("wait_unsat", "1")
        self.run_once()
        self.assertEqual(self.sends(), [])
        self.assertEqual(self.kinds().count("terminal read"), 0)
        self.assertEqual(self.fail_marker(), ["fail", "pane not idle"])

    def test_3g_give_up_reason_follows_the_last_state(self):
        self.set_read(["  no box here"])
        self.run_once()
        self.assertEqual(self.fail_marker(), ["fail", "no input box"])

    def test_3h_a_stopped_waiter_leaves_a_mark(self):
        self.stub_file("wait_sleep", "5")
        self.reload("self", env=self.env(AGENT_RELOAD_SID="s-1"))
        with open(self.pidfiles()[0]) as fh:
            pid = int(fh.read().strip())
        time.sleep(0.6)
        os.kill(pid, signal.SIGTERM)
        end = time.time() + 10
        while time.time() < end and self.fail_marker() is None:
            time.sleep(0.1)
        self.assertEqual(self.fail_marker(), ["fail", "waiter stopped"])
        self.assertEqual(self.sends(), [])

    def test_3h2_a_stop_after_the_send_keeps_the_sent_marker(self):
        self.reload("self", env=self.env(AGENT_RELOAD_SID="s-1", AGENT_RELOAD_CONFIRM_SLEEP="3"))
        end = time.time() + 10
        while time.time() < end and not self.sends():
            time.sleep(0.05)
        self.assertEqual(len(self.sends()), 1)
        with open(self.pidfiles()[0]) as fh:
            os.kill(int(fh.read().strip()), signal.SIGTERM)
        self.wait_ended()
        self.assertNotEqual((self.fail_marker() or ["none"])[0], "fail")

    def test_3h3_the_hand_over_without_an_owner_leaves_a_mark(self):
        env = self.env(AGENT_RELOAD_SID="s-1", AGENT_RELOAD_GITDIR=self.repo.path(".git"))
        r = self.repo.run("agent-reload.sh", "run", HANDLE, env=env, timeout=30)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.fail_marker(), ["fail", "waiter could not start"])
        self.assertEqual(self.repo.calls(), [])

    def test_3h4_the_settle_default_waits_before_the_first_wait(self):
        env = self.env()
        del env["AGENT_RELOAD_SETTLE"]
        self.reload("self", env=env)
        time.sleep(1.5)
        self.assertEqual(self.repo.calls(), [])

    def test_3h5_a_failed_pid_write_leaves_no_stopped_mark(self):
        os.makedirs(self.repo.path(".git", "agent_reload_%s.pid" % HANDLE))
        self.reload("self", env=self.env(AGENT_RELOAD_SID="s-1"))
        time.sleep(0.8)
        self.assertIsNone(self.fail_marker())

    def test_3i_a_pid_file_that_cannot_be_written_exits_1(self):
        os.makedirs(self.repo.path(".git", "agent_reload_%s.pid" % HANDLE))
        r = self.reload("self")
        self.assertEqual(r.returncode, 1)
        self.assertIn("could not write the pid file", r.stdout)
        time.sleep(0.5)
        self.assertEqual(self.sends(), [])

    def test_3j_the_log_stays_short(self):
        with open(self.repo.path(".git", "agent_reload.log"), "w") as fh:
            for i in range(250):
                fh.write("2026-01-01 00:00:00 old line %d\n" % i)
        self.reload("self")
        self.wait_ended()
        lines = self.log().splitlines()
        self.assertLess(len(lines), 110)
        self.assertIn("old line 249", self.log())
        self.assertNotIn("old line 100\n", self.log())

    def test_5_a_second_self_starts_nothing(self):
        self.stub_file("wait_sleep", "4")
        self.assertEqual(self.reload("self").returncode, 0)
        r = self.reload("self")
        self.assertEqual(r.stdout.strip(), "RELOAD: already waiting")
        self.assertEqual(r.returncode, 0)
        time.sleep(0.5)
        self.assertEqual(self.kinds().count("terminal wait"), 1, self.repo.calls())
        self.assertEqual(len(self.pidfiles()), 1)

    def test_5b_a_dead_pid_file_does_not_block(self):
        self.reload("self")
        self.wait_ended()
        os.remove(os.path.join(self.repo.orca_dir, "sent"))   # the stub pane shows the empty box again
        pf = self.repo.path(".git", "agent_reload_%s.pid" % HANDLE)
        with open(pf, "w") as fh:
            fh.write("999999\n")
        r = self.reload("self")
        self.assertEqual(r.returncode, 0)
        self.wait_ended()
        self.assertEqual(len(self.sends()), 2)

    def test_6_a_failed_wait_sends_nothing(self):
        self.stub_file("wait_fail", "1")
        self.reload("self")
        self.wait_ended()
        self.assertEqual(self.sends(), [])
        self.assertEqual(self.kinds().count("terminal read"), 0)
        lines = self.log().strip().splitlines()
        self.assertEqual(len(lines), 1, self.log())
        self.assertIn("wait failed", lines[0])

    def test_7_self_returns_at_once(self):
        self.stub_file("wait_sleep", "3")
        t = time.time()
        r = self.reload("self")
        self.assertLess(time.time() - t, 2.5)
        self.assertEqual(r.returncode, 0)

    def test_8_no_longer_stale_is_not_sent(self):
        r = self.reload("self", env=self.env(AGENT_RELOAD_ONLY_IF_STALE="1"))
        self.assertEqual(r.returncode, 0)
        self.wait_ended()
        self.assertEqual(self.sends(), [])
        self.assertIn("no longer stale", self.log())

    def test_9_bash_3_2_clean(self):
        path = os.path.join(ROOT, "bin", "agent-reload.sh")
        r = subprocess.run(["/bin/bash", "-n", path], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(path) as fh:
            body = fh.read()
        self.assertTrue(body.startswith("#!/usr/bin/env bash") or body.startswith("#!/bin/bash"))
        for bad in ("declare -A", "mapfile", "readarray", ",,}", "^^}"):
            self.assertNotIn(bad, body)

    def test_usage(self):
        r = self.reload("nonsense")
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
