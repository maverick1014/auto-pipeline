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
[ -z "$FAKE_G_LOG" ] || echo "G key=$K wait=$AGENT_TEST_RUN_WAIT_S :: $*" >> "$FAKE_G_LOG"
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
        os.makedirs(self.home, exist_ok=True)

    def fake_g(self):
        """The machine's wrapper, with the real argument shape (--key K -- cmd...); it logs its calls to $FAKE_G_LOG."""
        self.put({"bin/agent-test-run.sh": FAKE_G})
        os.chmod(os.path.join(self.repo.dir, "bin", "agent-test-run.sh"), 0o755)

    def tr(self, cmd, key="related", flags=("--remote-ok",), env=None, timeout=60):
        extra = {"AGENT_NIGHTLY_POLL_S": "0.1", "AGENT_TSC_LOCK": self.lock}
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
        self.assertLocal(r, "no full run machine set")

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
                            env={"AGENT_NIGHTLY_POLL_S": "0.1", "AGENT_TSC_LOCK": self.lock})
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
                            "echo typechecked", env={"AGENT_NIGHTLY_POLL_S": "0.1", "AGENT_TSC_LOCK": self.lock})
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
        r = self.tr(self.sh("echo ran-local"), env={"HOME": self.home})
        self.assertIn("ran-local", r.stdout)
        self.assertLocal(r, "wrapper")

    def test_s2_the_fallback_on_this_machine_takes_the_same_type_check_lock(self):
        self.machine("")
        os.makedirs(self.lock)
        with open(os.path.join(self.lock, "pid"), "w") as fh:
            fh.write(str(os.getpid()))
        p = self.repo.popen("agent-test-run.sh", "--key", "tsc", "--remote-ok", "--", "bash", "-c", "echo local-tsc",
                            env={"AGENT_TSC_LOCK": self.lock})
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
                              env={"AGENT_NIGHTLY_POLL_S": "0.1", "AGENT_TSC_LOCK": self.lock}) for _ in range(2)]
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


if __name__ == "__main__":
    unittest.main()
