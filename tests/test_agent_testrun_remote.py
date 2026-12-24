"""tests-to-pc2: a deputy's test run goes to the connected machine through Orca when it asks (--remote-ok).

Requirement: requirements/tests-to-pc2.md. Orca is the stub of test_agent_nightly_remote (a real git worktree, the
text sent to its terminal runs in bash). The state of the deputy is NOT committed: it reaches the machine as a temp
commit pushed to refs/agent-run/<...> of origin, and every exit path removes ref, worktree and terminal.
"""

import os
import re
import shutil
import signal
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from test_agent_nightly_remote import ENV, RemoteCase  # noqa: E402


FAKE_G = """#!/bin/sh
[ "$1" = --key ] || { echo "usage: no --key" >&2; exit 2; }
K=$2; shift 2
[ "$1" = -- ] || { echo "usage: agent-test-run.sh --key <key> -- <command...>" >&2; exit 2; }
shift
[ -z "$FAKE_G_WEIGHT" ] || printf '{"%s": "30 s 400 MB"}' "$K" > "$(git rev-parse --git-common-dir)/agent_test_weights.json"
[ -z "$FAKE_G_LOG" ] || echo "G $0 key=$K wait=$AGENT_TEST_RUN_WAIT_S :: $*" >> "$FAKE_G_LOG"
exec "$@"
"""


class TR(RemoteCase):
    def setUp(self):
        super().setUp()
        self.machine()
        self.lock = os.path.join(self.repo.base, "tsc-lock.d")
        self.put({"src/new.txt": "uncommitted\n"})          # NOT committed: the temp commit must carry it
        self.fake_g()
        self.home = os.path.join(self.repo.base, "empty-home")
        self.cfg = os.path.join(self.repo.base, "cfg-home")
        os.makedirs(self.home, exist_ok=True)

    def fake_g(self):
        """The machine's wrapper, with the real argument shape (--key K -- cmd...); it logs its calls to $FAKE_G_LOG."""
        self.put({"bin/agent-test-run.sh": FAKE_G})
        os.chmod(os.path.join(self.repo.dir, "bin", "agent-test-run.sh"), 0o755)

    def penv(self, **extra):
        """The environment of a run: an empty HOME (no installed plugin on the 'machine' unless a test puts one there)."""
        env = {"AGENT_NIGHTLY_POLL_S": "0.1", "AGENT_TSC_LOCK": self.lock, "MACHINE_HOME": self.home}
        env.update(extra)
        return env

    def install_g(self, version, config=False, body=None):
        """An installed copy of the wrapper (plugins/cache/<marketplace>/auto-pipeline/<version>/bin) on the machine."""
        base = os.path.join(self.cfg if config else os.path.join(self.home, ".claude"), "plugins", "cache", "mk",
                            "auto-pipeline", version, "bin")
        os.makedirs(base, exist_ok=True)
        path = os.path.join(base, "agent-test-run.sh")
        with open(path, "w") as fh:
            fh.write(body or FAKE_G)
        os.chmod(path, 0o755)
        return path

    def tr(self, cmd, key="related", flags=("--remote-ok",), env=None, timeout=60):
        extra = self.penv()
        extra.update(env or {})
        return self.repo.run("agent-test-run.sh", "--key", key, *flags, "--", *cmd, env=extra, timeout=timeout)

    def sh(self, text):
        return ["bash", "-c", text]

    def refs(self):
        return subprocess.run(["git", "-C", self.origin, "for-each-ref", "refs/agent-run/"], capture_output=True,
                              text=True).stdout.strip()

    def creates(self):
        return [c for c in self.calls() if c[:2] == ["worktree", "create"]]

    def assertLocal(self, r, why):
        lines = [l for l in r.stdout.splitlines() if "runs here" in l]
        self.assertEqual(len(lines), 1, r.stdout + r.stderr)
        self.assertIn(why, lines[0])
        self.assertEqual(self.refs(), "")
        self.assertEqual(self.left_over(), [])


class TestRemoteRun(TR):
    def test_uncommitted_file_runs_on_the_machine_and_everything_is_removed(self):
        r = self.tr(self.sh("cat src/new.txt; echo where=$PWD"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("uncommitted", r.stdout)
        self.assertIn("where=" + os.path.join(self.repo.orca_dir, "remote", ENV), r.stdout)
        self.assertNotIn("runs here", r.stdout)
        self.assertEqual(len(self.creates()), 1)
        self.assertNotIn(self.git("rev-parse", "HEAD"), self.creates()[0], "a temp commit, not HEAD")
        self.assertEqual(self.refs(), "", "the temp ref on origin is deleted")
        self.assertEqual(self.left_over(), [])
        self.assertEqual(self.verbs()[-1], "worktree rm")
        self.assertIn("src/new.txt", self.git("status", "--porcelain"), "the deputy's tree is untouched")

    def test_the_exit_code_and_output_come_back(self):
        r = self.tr(self.sh("for i in $(seq 1 30); do echo line$i; done; exit 4"))
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn("line30", r.stdout)
        self.assertNotIn("runs here", r.stdout)

    def test_weight_is_written_here_with_the_same_key(self):
        self.tr(self.sh("true"), key="rel2", env={"FAKE_G_WEIGHT": "1"})
        with open(os.path.join(self.gitdir(), "agent_test_weights.json")) as fh:
            self.assertIn("30 s 400 MB", fh.read())

    def test_without_remote_ok_nothing_goes_to_orca(self):
        r = self.tr(self.sh("echo here"), flags=())
        self.assertEqual((r.returncode, "here" in r.stdout), (0, True))
        self.assertEqual(self.calls(), [])

    def test_a_room_refusal_on_the_machine_runs_here_with_one_line(self):
        cmd = self.sh('case "$PWD" in *remote*) echo "ROOM: no: 1 MB in use"; exit 3;; esac; echo ran-local')
        r = self.tr(cmd)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ran-local", r.stdout)
        self.assertLocal(r, "no room on the machine " + ENV)


NOROOM = 'case "$PWD" in *remote*) echo "ROOM: no: CPU idle 3%% (< 20%%)"; exit 3;; esac; echo ran-local; %s'


class TestRemoteOnly(TR):
    """--remote-only: wait for room on the connected machine, never run here, refuse after --remote-wait minutes."""

    def only(self, cmd, flags=("--remote-only", "--remote-wait", "0.2"), env=None):
        return self.tr(cmd, flags=flags, env=dict({"AGENT_TEST_RUN_REMOTE_REFRESH_S": "0.5"}, **(env or {})))

    def test_no_room_waits_says_why_then_refuses_and_never_runs_here(self):
        r = self.only(self.sh(NOROOM % "true"))
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("ran-local", r.stdout)
        self.assertNotIn("runs here", r.stdout)
        self.assertIn("remote-only: waiting for room on %s: " % ENV, r.stdout)
        self.assertIn("CPU idle 3% (< 20%)", r.stdout, "the machine's reason is shown")
        self.assertRegex(r.stdout, r"remote-only: refused: no room on %s after " % ENV)
        self.assertGreater(len(self.creates()), 1, "it polled the machine more than once")
        self.assertEqual(self.refs(), "")
        self.assertEqual(self.left_over(), [])

    def test_room_after_a_wait_runs_on_the_machine(self):
        flag = os.path.join(self.repo.base, "room-now")
        cmd = self.sh('case "$PWD" in *remote*) [ -e %s ] || { touch %s; echo "ROOM: no: x"; exit 3; };; esac; '
                      'echo where=$PWD' % (flag, flag))
        r = self.only(cmd, flags=("--remote-only", "--remote-wait", "1"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("where=" + os.path.join(self.repo.orca_dir, "remote", ENV), r.stdout)
        self.assertEqual(r.stdout.count("remote-only: waiting for room"), 1)
        self.assertNotIn("runs here", r.stdout)

    def test_with_room_it_runs_remote_at_once(self):
        r = self.only(self.sh("echo where=$PWD; exit 4"))
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertNotIn("waiting", r.stdout)

    def test_any_other_reason_to_stay_here_is_a_refusal_not_a_local_run(self):
        r = self.only(self.sh("echo ran-local"), env={"AGENT_TEST_RUN_REMOTE": "0"})
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("ran-local", r.stdout)
        self.assertIn("remote-only: refused: AGENT_TEST_RUN_REMOTE=0", r.stdout)
        self.assertEqual(self.creates(), [])

    def test_local_only_with_remote_only_is_a_usage_error(self):
        r = self.only(self.sh("echo ran-local"), flags=("--remote-only", "--local-only"))
        self.assertEqual(r.returncode, 2)
        self.assertNotIn("ran-local", r.stdout)

    def test_the_old_fallback_says_why_with_the_machine_reason(self):
        r = self.tr(self.sh(NOROOM % "true"))
        self.assertIn("ran-local", r.stdout)
        self.assertIn("runs here: no room on the machine %s" % ENV, r.stdout)
        self.assertIn("CPU idle 3% (< 20%)", r.stdout)


OLD_G = FAKE_G.replace('[ "$1" = --key ] || {',
                       'case "$*" in *--lock*) echo "usage: agent-test-run.sh --key <key> -- <command...>" >&2; exit 2;; esac\n'
                       '[ "$1" = --key ] || {', 1)


class TestOldWrapperLock(TR):
    """prompt-trap: a machine whose installed wrapper does not know --lock says so in one line."""

    def setUp(self):
        super().setUp()
        self.put({"bin/agent-test-run.sh": OLD_G})
        os.chmod(os.path.join(self.repo.dir, "bin", "agent-test-run.sh"), 0o755)
        self.locks = os.path.join(self.repo.base, "locks")

    def test_remote_ok_says_it_and_runs_here_with_the_lock_taken_here(self):
        r = self.tr(self.sh("echo ran-local-$PWD"), env={"AGENT_LOCK_DIR": self.locks},
                    flags=("--remote-ok", "--lock", "heavy"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("runs here: remote wrapper too old for --lock: update the plugin on %s" % ENV, r.stdout)
        self.assertIn("ran-local-", r.stdout)
        self.assertEqual(os.listdir(self.locks) if os.path.isdir(self.locks) else [], [])

    def test_remote_only_refuses_with_the_same_line_and_runs_nothing(self):
        r = self.tr(self.sh("echo ran-local"), env={"AGENT_LOCK_DIR": self.locks},
                    flags=("--remote-only", "--lock", "heavy"))
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn("remote-only: refused: remote wrapper too old for --lock: update the plugin on %s" % ENV, r.stdout)
        self.assertNotIn("ran-local", r.stdout)


class TestStaysLocal(TR):
    def test_switch_off_in_the_repo(self):
        with open(os.path.join(self.repo.dir, "agent_repo.conf"), "a") as fh:
            fh.write("test_run_remote=off\n")
        r = self.tr(self.sh("echo here"))
        self.assertEqual(r.returncode, 0)
        self.assertLocal(r, "test_run_remote=off")
        self.assertEqual(self.creates(), [])

    def test_switch_off_for_one_call(self):
        r = self.tr(self.sh("echo here"), env={"AGENT_TEST_RUN_REMOTE": "0"})
        self.assertLocal(r, "AGENT_TEST_RUN_REMOTE=0")
        self.assertEqual(self.creates(), [])

    def test_local_only_flag_and_browser_e2e(self):
        r = self.tr(self.sh("echo here"), flags=("--remote-ok", "--local-only"))
        self.assertLocal(r, "local only")
        r = self.tr(["npx", "playwright", "--version"], key="e2e")
        self.assertLocal(r, "browser")
        self.assertEqual(self.creates(), [])

    def test_a_repo_in_the_never_send_setting_stays_here(self):
        self.repo.set_conf("test_run_never_remote", "other-repo, " + os.path.basename(self.repo.dir))
        r = self.tr(self.sh("echo here"))
        self.assertLocal(r, "never send")
        self.assertEqual(self.creates(), [])

    def test_no_personal_names_in_plugin_code_rules_or_header(self):
        root = os.path.dirname(HERE)
        for rel in ("bin/agent_nightly.py", "bin/agent-test-run.sh", "rules/resources.md", "agents/fast-lane-deputy.md",
                    "agents/worker.md", "requirements/tests-to-pc2.md"):
            with open(os.path.join(root, rel)) as fh:
                self.assertNotIn("shiy" + "awase", fh.read().lower(), rel)

    def test_reviewers_do_not_pass_remote_ok(self):
        root = os.path.dirname(HERE)
        with open(os.path.join(root, "agents", "reviewer.md")) as fh:
            self.assertNotIn("--remote-ok", fh.read())
        with open(os.path.join(root, "rules", "resources.md")) as fh:
            self.assertNotIn("or reviewer", fh.read())

    def test_no_machine_set(self):
        self.machine("")
        r = self.tr(self.sh("echo here"))
        self.assertLocal(r, "no other remote machines set")

    def test_machine_not_reachable(self):
        self.flag("down")
        r = self.tr(self.sh("echo here"))
        self.assertLocal(r, "missed its check")

    def test_no_clone_on_the_machine(self):
        self.flag("create_fail")
        r = self.tr(self.sh("echo here"))
        self.assertEqual(r.returncode, 0)
        self.assertLocal(r, "no worktree on the machine")

    def test_push_of_the_temp_ref_denied_goes_local_and_never_routes_around(self):
        hook = os.path.join(self.origin, "hooks", "pre-receive")
        with open(hook, "w") as fh:
            fh.write("#!/bin/sh\nwhile read a b ref; do case $ref in refs/agent-run/*) echo denied >&2; exit 1;; "
                     "esac; done\n")
        os.chmod(hook, 0o755)
        r = self.tr(self.sh("echo here"))
        self.assertEqual(r.returncode, 0)
        self.assertLocal(r, "temp ref")
        self.assertEqual(self.creates(), [])


class TestCleanupAndSerial(TR):
    def test_a_stop_signal_removes_ref_worktree_and_terminal(self):
        self.flag("begin_only")
        p = self.repo.popen("agent-test-run.sh", "--key", "related", "--remote-ok", "--", "bash", "-c", "sleep 1",
                            env=self.penv())
        end = time.time() + 30
        while time.time() < end and "terminal send" not in self.verbs():
            time.sleep(0.1)
        time.sleep(1)
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=60)
        self.assertEqual(self.refs(), "")
        self.assertEqual(self.left_over(), [])
        self.assertIn("terminal close", self.verbs())

    def test_the_type_check_waits_for_a_live_lock_and_removes_its_own(self):
        os.makedirs(self.lock)
        with open(os.path.join(self.lock, "pid"), "w") as fh:
            fh.write(str(os.getpid()))
        p = self.repo.popen("agent-test-run.sh", "--key", "tsc", "--remote-ok", "--", "bash", "-c",
                            "echo typechecked", env=self.penv())
        time.sleep(5)
        self.assertIsNone(p.poll(), "waits while another type check holds the lock")
        shutil.rmtree(self.lock)
        out, err = p.communicate(timeout=90)
        self.assertEqual(p.returncode, 0, out + err)
        self.assertIn("typechecked", out)
        self.assertFalse(os.path.exists(self.lock), "the lock is released")

    def test_a_stale_lock_of_a_dead_pid_is_taken_over(self):
        os.makedirs(self.lock)
        dead = subprocess.Popen(["true"])
        dead.wait()
        with open(os.path.join(self.lock, "pid"), "w") as fh:
            fh.write(str(dead.pid))
        r = self.tr(self.sh("echo typechecked"), key="tsc")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("typechecked", r.stdout)
        self.assertFalse(os.path.exists(self.lock))


class TestReviewBlockers(TR):
    def log(self):
        path = os.path.join(self.repo.base, "g.log")
        return path, (open(path).read() if os.path.exists(path) else "")

    def test_b1_a_key_with_shell_text_never_reaches_the_machine_and_the_exit_stays_true(self):
        r = self.tr(self.sh("echo TEST-FAILED; exit 1"), key="tsc || true")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertLocal(r, "key")
        self.assertEqual(self.creates(), [])

    def test_b1_the_key_is_quoted_in_the_remote_script(self):
        import agent_nightly
        text = agent_nightly.remote_script("T", "x; touch /tmp/pwn", "Zg==")
        self.assertIn("--key 'x; touch /tmp/pwn' --", text)

    def test_b2_an_untracked_env_file_is_never_pushed(self):
        self.put({".env": "API_KEY=s3cr3t-probe\n"})
        r = self.tr(self.sh("echo here"))
        self.assertEqual(r.returncode, 0)
        self.assertLocal(r, ".env would be pushed")
        self.assertEqual(self.creates(), [])
        blob = subprocess.run(["git", "hash-object", "--stdin"], input="API_KEY=s3cr3t-probe\n", text=True,
                              capture_output=True).stdout.strip()
        got = subprocess.run(["git", "-C", self.origin, "cat-file", "-e", blob], capture_output=True)
        self.assertNotEqual(got.returncode, 0, "the secret is not in origin")

    def test_b3_a_failed_fetch_on_the_machine_runs_here_within_seconds(self):
        self.git("config", "remote.origin.pushurl", self.origin)
        self.git("config", "remote.origin.url", os.path.join(self.repo.base, "no-such-origin.git"))
        t = time.time()
        r = self.tr(self.sh("echo ran-local"), env={"AGENT_NIGHTLY_REMOTE_TIMEOUT_S": "300"}, timeout=120)
        self.assertLess(time.time() - t, 60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ran-local", r.stdout)
        self.assertLocal(r, "could not fetch the temp ref")

    def test_b4_the_setup_command_runs_through_the_gate_too(self):
        with open(os.path.join(self.repo.dir, "agent_repo.conf"), "a") as fh:
            fh.write("full_setup_cmd=echo setup-ran\n")
        path, _ = self.log()
        r = self.tr(self.sh("echo main-ran"), env={"FAKE_G_LOG": path})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        _, text = self.log()
        self.assertIn("key=setup", text)
        self.assertIn("main-ran", text)

    def test_d1_the_machines_room_wait_is_short(self):
        path, _ = self.log()
        self.tr(self.sh("true"), env={"FAKE_G_LOG": path})
        self.assertIn("wait=60 ::", self.log()[1])
        os.remove(path)
        self.tr(self.sh("true"), env={"FAKE_G_LOG": path, "AGENT_TEST_RUN_REMOTE_WAIT_S": "7"})
        self.assertIn("wait=7 ::", self.log()[1])

    def test_d3_the_push_is_announced_before_it_happens(self):
        r = self.tr(self.sh("true"))
        line = [l for l in r.stdout.splitlines() if "sending to" in l]
        self.assertEqual(len(line), 1, r.stdout)
        self.assertIn(ENV + " via temp ref refs/agent-run/", line[0])
        self.assertIn("deleted after", line[0])

    def test_s5_a_cut_output_says_how_many_lines_are_not_shown(self):
        r = self.tr(self.sh("for i in $(seq 1 400); do echo row$i; done"))
        self.assertIn("row400", r.stdout)
        self.assertNotIn("row100\n", r.stdout)
        self.assertIn("first 250 lines not shown", r.stdout)

    def test_s6_no_wrapper_on_the_machine_runs_here_with_one_line(self):
        os.remove(os.path.join(self.repo.dir, "bin", "agent-test-run.sh"))
        r = self.tr(self.sh("echo ran-local"), env={"MACHINE_HOME": self.home})
        self.assertIn("ran-local", r.stdout)
        self.assertLocal(r, "wrapper")

    def test_s2_the_fallback_on_this_machine_takes_the_same_type_check_lock(self):
        self.machine("")
        os.makedirs(self.lock)
        with open(os.path.join(self.lock, "pid"), "w") as fh:
            fh.write(str(os.getpid()))
        p = self.repo.popen("agent-test-run.sh", "--key", "tsc", "--remote-ok", "--", "bash", "-c", "echo local-tsc",
                            env=self.penv())
        time.sleep(4)
        self.assertIsNone(p.poll(), "waits for the lock held by another type check")
        shutil.rmtree(self.lock)
        out, err = p.communicate(timeout=60)
        self.assertEqual(p.returncode, 0, out + err)
        self.assertIn("local-tsc", out)
        self.assertFalse(os.path.exists(self.lock))

    def test_s1_two_waiters_on_a_dead_lock_never_run_together(self):
        os.makedirs(self.lock)
        dead = subprocess.Popen(["true"])
        dead.wait()
        with open(os.path.join(self.lock, "pid"), "w") as fh:
            fh.write(str(dead.pid))
        mark = os.path.join(self.repo.base, "marks")
        body = "echo start >> %s; sleep 2; echo end >> %s" % (mark, mark)
        ps = [self.repo.popen("agent-test-run.sh", "--key", "tsc", "--remote-ok", "--", "bash", "-c", body,
                              env=self.penv()) for _ in range(2)]
        for p in ps:
            p.communicate(timeout=120)
        with open(mark) as fh:
            self.assertEqual(fh.read().split(), ["start", "end", "start", "end"])

    def test_s3_the_leftover_note_names_the_next_test_run(self):
        import agent_nightly
        old = agent_nightly.orca_call
        agent_nightly.orca_call = lambda *a, **k: (None, "boom")
        try:
            self.assertIn("next test run", agent_nightly.remote_cleanup("e", "/x", None, "the next test run"))
            self.assertIn("next --start", agent_nightly.remote_cleanup("e", "/x", None))
        finally:
            agent_nightly.orca_call = old


BROKEN_G = """#!/bin/sh
shift 2; shift
"$@"
exit 0
"""


class TestRound2(TR):
    def logpath(self):
        return os.path.join(self.repo.base, "g.log")

    def log(self):
        return open(self.logpath()).read() if os.path.exists(self.logpath()) else ""

    def test_w1_the_installed_wrapper_gates_not_the_trees_own_copy(self):
        self.put({"bin/agent-test-run.sh": BROKEN_G})
        os.chmod(os.path.join(self.repo.dir, "bin", "agent-test-run.sh"), 0o755)
        self.install_g("0.1.0")
        r = self.tr(self.sh("echo TEST-FAILED; exit 1"), env={"FAKE_G_LOG": self.logpath()})
        self.assertEqual(r.returncode, 1, "a broken copy in the deputy's tree must not report a pass: " + r.stdout)
        self.assertIn("0.1.0/bin/agent-test-run.sh", r.stdout, "the wrapper path that gated the run is printed")
        self.assertIn("0.1.0", self.log())

    def test_w1_the_newest_installed_version_wins_and_the_config_dir_comes_first(self):
        self.install_g("0.9.0")
        self.install_g("0.10.0")
        r = self.tr(self.sh("true"), env={"FAKE_G_LOG": self.logpath()})
        self.assertIn("0.10.0/bin", self.log(), r.stdout)
        os.remove(self.logpath())
        self.install_g("0.2.0", config=True)
        self.tr(self.sh("true"), env={"FAKE_G_LOG": self.logpath(), "MACHINE_CONFIG_DIR": self.cfg})
        self.assertIn("cfg-home", self.log())

    def test_w1_no_installed_wrapper_uses_the_tree_copy_and_says_so(self):
        r = self.tr(self.sh("echo ok"), env={"FAKE_G_LOG": self.logpath()})
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("no installed wrapper on the machine", r.stdout)
        self.assertIn("bin/agent-test-run.sh", self.log())

    def test_w2_a_non_ascii_secret_name_is_found(self):
        self.put({"cért.pem": "x\n"})
        r = self.tr(self.sh("echo here"))
        self.assertLocal(r, "cért.pem would be pushed")
        os.remove(os.path.join(self.repo.dir, "cért.pem"))
        self.put({".secrets/tokén": "x\n"})
        r = self.tr(self.sh("echo here"))
        self.assertLocal(r, "would be pushed")

    def test_wider_secret_file_rule(self):
        import agent_level
        for path in ("keys/id_ed25519", "keys/id_ecdsa.pub", "id_dsa", "certs/server.key", "a/b.p12", "x.pfx",
                     "conf/credentials.json", ".ENV", "apps/.Env.local", "a/.secrets/x", "c.pem", "id_rsa_deploy"):
            self.assertTrue(agent_level.secret_file(path), path)
        for path in ("src/keyboard.py", "docs/env.md", "monkey.txt", "credentials.md", "src/id_card.py"):
            self.assertFalse(agent_level.secret_file(path), path)

    def test_never_list_entries_are_normalised(self):
        name = os.path.basename(self.repo.dir)
        for entry in (name.upper(), name + "/", self.repo.dir, "~/x/../" + name):
            self.repo.set_conf("test_run_never_remote", entry)
            r = self.tr(self.sh("echo here"))
            if entry in (name + "/", self.repo.dir):
                self.assertTrue(any("has a '/'" in l for l in r.stdout.splitlines()), (entry, r.stdout))
            if entry != "~/x/../" + name:
                self.assertLocal(r, "never send")

    def test_s_c_a_lock_is_created_whole_and_only_its_owner_removes_it(self):
        body = "echo 424242 > %s/pid" % self.lock
        r = self.tr(self.sh(body), key="tsc")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertTrue(os.path.exists(self.lock), "a lock that holds another pid is not removed by this run")
        import agent_nightly
        text = agent_nightly.remote_script("T", "tsc", "Zg==", serial=True)
        self.assertLess(text.index("echo $$ >\"$LT/pid\""), text.index('mv "$LT" "$LK"'))


if __name__ == "__main__":
    unittest.main()
