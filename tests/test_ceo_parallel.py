"""ceo-parallel-resume: a second process with the CEO's session id (claude -p --resume <id>) is not the CEO.

CONTRACT (requirements: the brief of ceo-parallel-resume)
- CEO identity for a trust decision = the caller's real claude pid (parent walk) equals the registered pid (and the
  registered start time still matches), plus the same session id where a session id is known.
- Decision points: agent_ceo_registry.caller_ceo, agent_decide.is_ceo / via_ceo / the decide Stop gate,
  agent_guard.live_ceo_session, agent_context.is_ceo, agent_update._is_ceo, agent-start ceo_state, the CEO watch
  caller check. The relay verification (agent_owner_order.ceo_body) compares the harness-attested sender pid with the
  registered pid and its start time.
- A spoofed CLAUDE_PID env is never the CEO. The real CEO is unaffected.
- A second process with the same session id: the start prints one line "this session shares the CEO session id but
  is not the registered CEO process".
All with a temp HOME and fake pids; the real registry is never read.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin")
sys.path.insert(0, BIN)
sys.path.insert(0, HERE)
import agent_ceo_registry as reg  # noqa: E402
import agent_context  # noqa: E402
import agent_decide  # noqa: E402
import agent_guard  # noqa: E402
import agent_owner_order  # noqa: E402
import agent_update  # noqa: E402

SID = "ceo-session-1"
SHARED = "this session shares the CEO session id but is not the registered CEO process"


class Base(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="ceo_par_home_")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.holder = subprocess.Popen(["sleep", "120"])      # the registered CEO process
        self.other = subprocess.Popen(["sleep", "120"])       # a parallel claude -p --resume process
        for p in (self.holder, self.other):
            self.addCleanup(p.kill)
        os.makedirs(os.path.join(self.home, ".auto-pipeline"))
        self.path = os.path.join(self.home, ".auto-pipeline", "ceo.json")
        with open(self.path, "w") as fh:
            json.dump({"repo": self.home, "session": SID, "pid": self.holder.pid,
                       "pid_start": reg.lstart(self.holder.pid), "machine": "h", "assigned": "2026-12-15 14:30"}, fh)
        patch = mock.patch.dict(os.environ, {"HOME": self.home, "CLAUDE_CODE_SESSION_ID": SID,
                                            "AGENT_TESTING": "1"})
        patch.start()
        self.addCleanup(patch.stop)
        for k in ("CLAUDE_PID", "AGENT_FAKE_CLAUDE_PID"):
            os.environ.pop(k, None)

    def as_pid(self, pid, spoof=None):
        """This process claims claude pid `pid` (the test seam); spoof sets the CLAUDE_PID env an agent could set."""
        env = {"AGENT_FAKE_CLAUDE_PID": str(pid)}
        if spoof:
            env["CLAUDE_PID"] = str(spoof)
        return mock.patch.dict(os.environ, env)

    def stale_start(self):
        with open(self.path) as fh:
            d = json.load(fh)
        d["pid_start"] = "Mon Jan  1 00:00:00 2001"
        with open(self.path, "w") as fh:
            json.dump(d, fh)

    def points(self):
        """Every decision point: True = this caller is treated as the CEO."""
        return {
            "registry": bool(reg.caller_ceo(SID)),
            "decide.is_ceo": bool(agent_decide.is_ceo()),
            "guard.live_ceo_session": agent_guard.live_ceo_session({"session_id": SID}),
            "context.is_ceo": agent_context.is_ceo(SID),
            "update._is_ceo": agent_update._is_ceo(SID, dict(os.environ)),
        }


class TestDecisionPoints(Base):
    def test_same_session_and_registered_pid_is_the_ceo(self):
        with self.as_pid(self.holder.pid):
            got = self.points()
        self.assertEqual(got, {k: True for k in got})

    def test_same_session_and_another_pid_is_not_the_ceo_anywhere(self):
        with self.as_pid(self.other.pid):
            got = self.points()
        self.assertEqual(got, {k: False for k in got})

    def test_a_spoofed_claude_pid_env_is_not_the_ceo(self):
        with self.as_pid(self.other.pid, spoof=self.holder.pid):
            got = self.points()
        self.assertEqual(got, {k: False for k in got})

    def test_the_env_alone_is_not_the_ceo_even_without_the_seam(self):
        with mock.patch.dict(os.environ, {"CLAUDE_PID": str(self.holder.pid)}):
            self.assertIsNone(reg.caller_ceo(SID))
            self.assertIsNone(agent_decide.is_ceo())

    def test_a_pid_with_a_changed_start_time_is_not_the_ceo(self):
        self.stale_start()
        with self.as_pid(self.holder.pid):
            self.assertIsNone(reg.caller_ceo(SID))

    def test_no_claude_ancestor_is_not_the_ceo(self):
        with mock.patch.object(reg.subprocess, "run", side_effect=OSError("no ps")):   # the walk finds nothing
            self.assertIsNone(reg.claude_pid())
            self.assertIsNone(reg.caller_ceo(SID))

    def test_another_session_id_with_the_registered_pid_is_not_the_ceo(self):
        with self.as_pid(self.holder.pid):
            self.assertIsNone(reg.caller_ceo("other-session"))
            self.assertFalse(agent_context.is_ceo("other-session"))
            self.assertFalse(agent_guard.live_ceo_session({"session_id": "other-session"}))

    def test_via_ceo_routes_the_parallel_process_through_the_ceo(self):
        with mock.patch.object(agent_decide, "in_scope", return_value=True):
            with self.as_pid(self.holder.pid):
                self.assertIsNone(agent_decide.via_ceo())
            with self.as_pid(self.other.pid):
                self.assertEqual(agent_decide.via_ceo()["session"], SID)
            with self.as_pid(self.other.pid, spoof=self.holder.pid):
                self.assertEqual(agent_decide.via_ceo()["session"], SID)


class TestSeamGate(Base):
    def test_the_seam_is_ignored_without_agent_testing(self):
        with self.as_pid(self.holder.pid), mock.patch.dict(os.environ, {"AGENT_TESTING": "0"}):
            self.assertIsNone(reg.caller_ceo(SID))
        with self.as_pid(self.holder.pid):
            os.environ.pop("AGENT_TESTING")
            self.assertIsNone(reg.caller_ceo(SID))
            self.assertIsNone(agent_decide.is_ceo())

    def test_the_seam_is_ignored_when_the_registry_is_not_under_the_temp_folder(self):
        with self.as_pid(self.holder.pid):
            self.assertTrue(reg.seam_ok())
            with mock.patch.object(reg, "registry_path", return_value=os.path.join(ROOT, "ceo.json")):
                self.assertFalse(reg.seam_ok())
                self.assertIsNone(reg.caller_ceo(SID))

    def test_a_tmpdir_set_to_home_does_not_open_the_seam(self):
        # the real registry under $HOME passes when TMPDIR=$HOME is trusted; the fixed roots refuse it
        home = "/usr"  # outside the temp roots wherever the checkout or HOME is
        real = os.path.join(home, "ceo.json")
        with self.as_pid(self.holder.pid), mock.patch.dict(os.environ, {"TMPDIR": home, "TEMP": home, "TMP": home}):
            with mock.patch.object(reg, "registry_path", return_value=real):
                self.assertFalse(reg.seam_ok())
            self.assertTrue(reg.seam_ok())

    def test_the_fake_clock_ignores_tmpdir_too(self):
        home = "/usr"  # outside the temp roots wherever the checkout or HOME is
        with open(os.path.join(BIN, "agent-file.sh")) as fh:
            src = fh.read()
        a = src.index("fake_clock_ok() {")
        fn = src[a:src.index("\n}\n", a) + 3]

        def ok(root, **env):
            e = dict(os.environ, AGENT_TESTING="1", AGENT_FAKE_NOW="2000-01-01 00:00", **env)
            return subprocess.run(["bash", "-c", "ROOT='%s'\n%s\nfake_clock_ok" % (root, fn)], env=e).returncode == 0
        self.assertTrue(ok(self.home))
        self.assertFalse(ok(home, TMPDIR=home, TEMP=home, TMP=home))

    def test_registration_uses_the_same_pid(self):
        with open(os.path.join(BIN, "agent_ceo_registry.py")) as fh:
            self.assertNotIn("session_pid", fh.read())


class TestGuardBlocksTheSeam(unittest.TestCase):
    def block(self, cmd, tool="Bash"):
        return agent_guard.fake_seam_block({"tool_name": tool, "tool_input": {"command": cmd}})

    def test_the_env_forms_are_blocked(self):
        for cmd in ("AGENT_FAKE_CLAUDE_PID=123 agent-file.sh ceo answer a 1 x",
                    "AGENT_TESTING=1 AGENT_FAKE_CLAUDE_PID=1 claude -p hi",
                    "export AGENT_TESTING=1",
                    "env 'AGENT_FAKE_CLAUDE_PID=5' agent-file.sh decide",
                    "AGENT_FAKE_CLAUDE_PID\\=5 x",
                    "python3 -c 'import os; os.environ[\"AGENT_TESTING\"] = \"1\"'",
                    "export \"AGENT_TESTING\"=1",
                    "python3 -c 'import os; os.environ.update({\"AGENT_TESTING\": \"1\"})'",
                    "python3 -c 'import subprocess; subprocess.run([\"x\"], env={\"AGENT_FAKE_CLAUDE_PID\": \"5\"})'",
                    "python3 -c 'import os; os.environ.setdefault(\"AGENT_TESTING\", \"1\")'",
                    "python3 -c 'import os; os.putenv(\"AGENT_TESTING\", \"1\")'",
                    "python3 -c 'import os; os.environ[\"AGENT_TESTING\"]=\"1\"'",
                    "python3 -c 'import os; os.environ.update(AGENT_TESTING=\"1\")'",
                    "python3 -c 'import subprocess; subprocess.run([\"x\"], env=dict(os.environ, AGENT_TESTING=\"1\"))'",
                    "FOO=1 AGENT_TESTING=1 x", "env -i AGENT_TESTING=1 x", "env -u A AGENT_TESTING=1 x",
                    "cd x && AGENT_TESTING=1 y", "bash -c 'AGENT_TESTING=1 x'", "true; export AGENT_FAKE_CLAUDE_PID=3",
                    "if true; then AGENT_TESTING=1 x; fi", "echo $(AGENT_TESTING=1 x)", "declare -x AGENT_TESTING=1",
                    "python3 -c 'import os; e = dict(os.environ); e[\"AGENT_TESTING\"] = \"1\"'",
                    "/usr/bin/env AGENT_TESTING=1 x", "timeout 60 env AGENT_TESTING=1 x", "nice -n 5 env AGENT_TESTING=1 x",
                    "ls | xargs env AGENT_FAKE_CLAUDE_PID=4 x", "caffeinate env -i AGENT_TESTING=1 x",
                    "if AGENT_TESTING=1 x; then y; fi", "while AGENT_TESTING=1 x; do y; done",
                    "until AGENT_TESTING=1 x; do y; done", "if a; then b; elif AGENT_TESTING=1 x; then y; fi",
                    "! AGENT_TESTING=1 x", 'FOO="a b" AGENT_TESTING=1 x', "FOO='a b' BAR=1 AGENT_FAKE_CLAUDE_PID=2 x",
                    "/bin/bash -c 'AGENT_TESTING=1 x'",
                    "HOME=$(mktemp -d) AGENT_TESTING=1 AGENT_FAKE_CLAUDE_PID=1 x",
                    "case x in *) AGENT_TESTING=1 y;; esac", "2>/dev/null AGENT_TESTING=1 x",
                    "export FOO AGENT_TESTING=1", "builtin export AGENT_TESTING=1",
                    'monkeypatch.setenv("AGENT_TESTING","1")', "node -e 'process.env.AGENT_TESTING=\"1\"'",
                    'grep -rn "PATH=" bin; AGENT_TESTING=1 python3 -m unittest "tests.x"',
                    'AGENT_FAKE_CLAUDE_PID=1 agent-file.sh ceo answer a 1 "x"',
                    'echo "a=" "b"; AGENT_TESTING=1 x "y"',
                    'R="$(AGENT_TESTING=1 x)"', 'R="`AGENT_TESTING=1 x`"',
                    'export R="$(AGENT_FAKE_CLAUDE_PID=1 x)"',
                    "cat <<EOF\nit's here\nEOF\nFOO=\"a b\" AGENT_TESTING=1 x"):
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(self.block(cmd))

    def test_other_commands_pass(self):
        # reads the old rule (0.71.0) did not block still pass
        for cmd in ("git grep AGENT_TESTING tests", "agent-test-run.sh --key k -- python3 -m unittest x", "ls",
                    "echo AGENT_FAKE_NOW=1", 'echo "${AGENT_TESTING:-}"', "env | grep AGENT_TESTING", "printenv",
                    "printenv AGENT_TESTING"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.block(cmd))
        self.assertIsNone(self.block("AGENT_TESTING=1", tool="Read"))


class TestGuardKnownLimits(unittest.TestCase):
    def block(self, cmd):
        return agent_guard.fake_seam_block({"tool_name": "Bash", "tool_input": {"command": cmd}})

    def test_reads_that_look_like_an_assignment_are_over_blocked_on_purpose(self):
        # accepted (owner decision): the env-anywhere branch keeps `sh -c '... env X=1'` blocked
        for cmd in ('grep -n "AGENT_TESTING=" bin/', '[ "$AGENT_TESTING" = 1 ] && echo yes',
                    "python3 -c 'import os; print(os.environ.get(\"AGENT_TESTING\", \"\"))'",
                    "python3 -c 'import os; print(os.environ[\"AGENT_TESTING\"] == \"1\")'",
                    "python3 -c 'import os; assert (os.environ.get(\"AGENT_TESTING\")) == \"1\"'",
                    'git commit -m "guard AGENT_TESTING, AGENT_FAKE_CLAUDE_PID and AGENT_FAKE_NOW=x seams"',
                    "grep -rn AGENT_FAKE_CLAUDE_PID= bin tests",
                    'grep -n "env AGENT_TESTING=" f', 'git commit -m "env AGENT_TESTING=1"',
                    'git commit -m "if AGENT_TESTING=1"', 'grep -n "if AGENT_TESTING=" f'):
            with self.subTest(cmd=cmd):
                msg = self.block(cmd)
                self.assertIsNotNone(msg)
                self.assertIn("without =", msg)
                self.assertIn("without = or ,", msg)

    def test_one_long_token_is_fast(self):
        import time
        for cmd in ("\n" * 20000, " \n" * 20000, "-/env\n" * 1000, "`a=" * 50000, "{a=" * 50000, "!a=" * 50000, "update(" * 20000, "export -u\n" * 1000,
                    "env -u x \n" * 1000, "a=;" * 50000, "(a=" * 50000, "/env a=b" * 20000, "'" * 100000, "\"'" * 50000, "do/" * 33000, "if/" * 33000, "a/" * 50000, "x" * 100000 + " AGENT_TESTING:", "(" * 50000, "/usr" * 25000):
            t = time.time()
            self.block(cmd)
            self.assertLess(time.time() - t, 1.0)


class TestRelayVerification(Base):
    def obj(self, pid):
        return {"type": "user", "timestamp": "2099-01-01T00:00:00.000Z",
                "origin": {"kind": "peer", "verifiedLocal": True, "verifiedPeerPid": pid, "body": "go"}}

    def test_a_message_of_the_registered_pid_counts_and_another_pid_does_not(self):
        self.assertEqual(agent_owner_order.ceo_body(self.obj(self.holder.pid), []), "go")
        self.assertIsNone(agent_owner_order.ceo_body(self.obj(self.other.pid), []))

    def test_a_reused_pid_with_another_start_time_does_not(self):
        self.stale_start()
        self.assertIsNone(agent_owner_order.ceo_body(self.obj(self.holder.pid), []))


class TestStartLine(Base):
    def state(self, pid, sid=SID):
        env = dict(os.environ, AGENT_FAKE_CLAUDE_PID=str(pid), SID=sid, PLUGIN_ROOT=ROOT, HOME=self.home)
        env.pop("CLAUDE_PID", None)
        with open(os.path.join(BIN, "agent-start.sh")) as fh:
            src = fh.read()
        a = src.index("ceo_state() {")
        script = "repo_is_ceo() { return 1; }\n" + src[a:src.index("\n}\n", a) + 3] + "\nceo_state\n"
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=env).stdout.strip()

    def test_ceo_state_live_only_for_the_registered_pid(self):
        self.assertEqual(self.state(self.holder.pid), "live")
        self.assertEqual(self.state(self.other.pid), "shared")
        self.assertEqual(self.state(self.other.pid, sid="another"), "")

    def test_the_start_has_the_one_shared_line(self):
        with open(os.path.join(BIN, "agent-start.sh")) as fh:
            src = fh.read()
        self.assertEqual(src.count(SHARED), 1)


class TestRuleLine(unittest.TestCase):
    def test_ceo_md_says_it(self):
        with open(os.path.join(ROOT, "rules", "ceo.md"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("claude -p --resume", text)


if __name__ == "__main__":
    unittest.main()
