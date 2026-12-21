"""watch-lost-wake (CEO 2026-12-17): a detached follower never replaces a session watch, an old-version follower ends,
a wake nobody heard is itself an event, a delivered wake never fires twice."""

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

from test_agent_watch import AllCase  # noqa: E402


class LostWake(AllCase):
    def setUp(self):
        super().setUp()
        self.log = self.repo.path(".git", "agent_watch_follow.log")
        self.unheard = self.repo.path(".git", "agent_watch_unheard.txt")
        self.repo.set_conf("housekeep_interval_min", "0")
        self.procs = []
        self.addCleanup(self.cleanup)

    def cleanup(self):
        for p in self.procs:
            try:
                p.kill()
            except OSError:
                pass
            try:
                p.wait(timeout=30)              # reap it: no "subprocess still running" ResourceWarning
                if p.stdout:
                    p.stdout.close()
            except (OSError, subprocess.SubprocessError):
                pass
        try:
            pid = self.status().get("pid")
            if isinstance(pid, int) and pid != os.getpid():
                os.kill(pid, signal.SIGTERM)
        except (OSError, ValueError):
            pass

    def lock(self):
        self.write(self.repo.path(".git", "agent_main.lock"), "%d 2026-11-30 10:00 - -\n" % os.getpid())

    def append(self, name, line):
        with open(self.tasks[name]["state"], "a") as fh:
            fh.write(line + "\n")

    def append_main(self, line):
        with open(self.repo.path("agent_state.txt"), "a") as fh:
            fh.write(line + "\n")

    def session_watch(self, **env):
        run_env = self.repo._env(dict({"AGENT_RUNTIME": "orca", "AGENT_WATCH_INTERVAL_S": "0.3",
                                       "AGENT_WATCH_RETRY_S": "0", "AGENT_WATCH_FOLLOW_MAX": "0"}, **env))
        p = subprocess.Popen([os.path.join(self.repo.plugin_bin, "agent-watch.sh"), "--all", "--max", "60"],
                             cwd=self.repo.dir, env=run_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True)
        self.procs.append(p)
        return p

    def wait_status_pid(self, pid, secs=20):
        end = time.time() + secs
        while time.time() < end:
            try:
                if self.status().get("pid") == pid:
                    return
            except (OSError, ValueError):
                pass
            time.sleep(0.1)
        self.fail("the watch never took the status file")

    def stub_follower(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)", "agent_watch.py", "--all",
                              "--follow"])
        self.procs.append(p)
        # under load the child may still show the test runner's own command line (fork before exec): the watch
        # tells a follower by that command line, so wait until it shows the follower's
        self.wait_cmd(p.pid, "--follow")
        return p

    def wait_cmd(self, pid, text, secs=60):
        end = time.time() + secs
        while time.time() < end:
            args = subprocess.run(["ps", "-o", "args=", "-p", str(pid)], capture_output=True, text=True).stdout
            if text in args:
                return
            time.sleep(0.05)
        self.fail("process %d never showed %r in its command line" % (pid, text))

    def seed(self):
        self.write_status({"pid": os.getpid(), "started": "2026-11-30 10:00", "sweep": "2026-11-30 10:00",
                           "interval_min": 5, "tasks": {}, "orphans": [], "slots": []})

    def follower_run(self, env, extra=()):
        run_env = {"AGENT_RUNTIME": "orca", "AGENT_WATCH_PARENT": str(os.getpid())}
        run_env.update(env)
        return subprocess.run([sys.executable, os.path.join(self.repo.plugin_bin, "agent_watch.py"), "--all",
                               "--follow", "--max", "10"] + list(extra), cwd=self.repo.dir,
                              env=self.repo._env(run_env), capture_output=True, text=True, timeout=60)

    # ---- the CEO's sequence

    def test_restart_exit_on_the_existing_done_restart_no_exit_a_new_done_wakes(self):
        self.lock()
        self.task("alpha")
        self.on_task_read("alpha", {2: "DONE PASS alpha"})
        env = {"AGENT_WATCH_FOLLOW_MAX": "6", "AGENT_WATCH_INTERVAL_S": "0.2"}
        first = self.text(self.run_all(real=True, env=env))
        self.assertEqual(self.watch_lines(first), ["WATCH SIGNAL alpha: DONE PASS alpha"], first)
        self.assertIn("NEXT: handle the signal, then start `agent-watch.sh --all`", first)
        self.assertIn("it wakes nobody", first)
        try:
            os.kill(self.status().get("pid"), signal.SIGTERM)      # the manager kills its follower
        except OSError:
            pass                                                   # it already ended
        time.sleep(0.5)
        second = self.text(self.run_all(real=True, env={"AGENT_WATCH_FOLLOW_MAX": "0"}, max_sweeps="3"))
        self.assertEqual([l for l in self.watch_lines(second) if "SIGNAL" in l], [], second)
        self.assertIn("WATCH MAX all", second)
        self.append("alpha", "DONE PASS alpha again")
        third = self.text(self.run_all(real=True, env={"AGENT_WATCH_FOLLOW_MAX": "0"}))
        self.assertEqual(self.one_watch(third), "WATCH SIGNAL alpha: DONE PASS alpha again")

    def test_a_done_still_unhandled_after_n_is_reminded_once(self):
        self.task("alpha")
        self.todo("alpha")          # an open todo line, no stage e2e, no CHECK line: still unhandled
        self.on_task_read("alpha", {2: "DONE PASS alpha"})
        env = {"AGENT_WATCH_FOLLOW_MAX": "0", "AGENT_WATCH_UNHEARD_S": "1.5", "AGENT_WATCH_INTERVAL_S": "0.4"}
        self.run_all(real=True, env=env)                                  # the wake
        r = self.text(self.run_all(real=True, env=env, max_sweeps="12"))
        self.assertEqual(len([l for l in self.watch_lines(r) if l.startswith("WATCH REMIND alpha")]), 1, r)
        again = self.text(self.run_all(real=True, env=env, max_sweeps="8"))
        self.assertEqual([l for l in self.watch_lines(again) if "REMIND" in l or "SIGNAL" in l], [], again)

    def test_an_old_check_line_before_a_new_done_pass_still_reminds_once(self):
        self.task("alpha")
        self.todo("alpha")
        self.append_main("CHECK alpha BUILD: pass | by x | at abc123abc123 | old round | 2020-01-01 10:00")
        self.on_task_read("alpha", {2: "DONE PASS alpha"})
        env = {"AGENT_WATCH_FOLLOW_MAX": "0", "AGENT_WATCH_UNHEARD_S": "1.5", "AGENT_WATCH_INTERVAL_S": "0.4"}
        self.run_all(real=True, env=env)
        r = self.text(self.run_all(real=True, env=env, max_sweeps="12"))
        self.assertEqual(len([l for l in self.watch_lines(r) if l.startswith("WATCH REMIND alpha")]), 1, r)

    def test_a_check_line_dated_after_the_done_pass_is_handled_no_remind(self):
        self.task("alpha")
        self.todo("alpha")
        self.on_task_read("alpha", {2: "DONE PASS alpha"})
        env = {"AGENT_WATCH_FOLLOW_MAX": "0", "AGENT_WATCH_UNHEARD_S": "1.5", "AGENT_WATCH_INTERVAL_S": "0.4"}
        self.run_all(real=True, env=env)
        self.append_main("CHECK alpha BUILD: pass | by x | at abc123abc123 | new round | " + time.strftime("%Y-%m-%d %H:%M"))
        r = self.text(self.run_all(real=True, env=env, max_sweeps="12"))
        self.assertEqual([l for l in self.watch_lines(r) if "REMIND" in l], [], r)

    def test_version_key_of_a_non_text_version_is_a_value_error(self):
        sys.path.insert(0, os.path.join(HERE, "..", "bin"))
        import agent_watch
        self.assertEqual(agent_watch.version_key("0.70.1"), (0, 70, 1))
        with self.assertRaises(ValueError):
            agent_watch.version_key(70)

    def test_a_done_pass_whose_todo_line_reached_stage_e2e_is_not_reminded(self):
        self.task("alpha")
        self.todo("alpha")
        self.on_task_read("alpha", {2: "DONE PASS alpha"})
        env = {"AGENT_WATCH_FOLLOW_MAX": "0", "AGENT_WATCH_UNHEARD_S": "1.5", "AGENT_WATCH_INTERVAL_S": "0.4"}
        self.assertIn("WATCH SIGNAL alpha", self.text(self.run_all(real=True, env=env)))
        self.assertOk(self.repo.run("agent-file.sh", "todo", "stage", "alpha", "e2e"))
        r = self.text(self.run_all(real=True, env=env, max_sweeps="12"))
        self.assertEqual([l for l in self.watch_lines(r) if "REMIND" in l], [], r)

    def test_a_done_fail_still_unhandled_is_reminded(self):
        self.task("alpha")
        self.on_task_read("alpha", {2: "DONE FAIL: alpha broke"})
        env = {"AGENT_WATCH_FOLLOW_MAX": "0", "AGENT_WATCH_UNHEARD_S": "1.5", "AGENT_WATCH_INTERVAL_S": "0.4"}
        self.run_all(real=True, env=env)
        r = self.text(self.run_all(real=True, env=env, max_sweeps="12"))
        self.assertEqual(len([l for l in self.watch_lines(r) if l.startswith("WATCH REMIND alpha")]), 1, r)

    # ---- a follower never replaces a session watch

    def test_session_watch_and_follower_the_done_wakes_the_manager_not_replaced(self):
        self.task("alpha")
        watch = self.session_watch()
        self.wait_status_pid(watch.pid)
        stub = self.stub_follower()
        # an old-version follower takes the status file over and stops the watch, as 0.68.12 did
        st = self.status()
        st["pid"] = stub.pid
        self.write_status(st)
        os.kill(watch.pid, signal.SIGTERM)
        # the watch answers the stop by taking the status file back: wait for that, not a fixed second
        self.wait_status_pid(watch.pid, secs=60)
        self.assertIsNone(watch.poll(), "the watch must keep running")
        self.append("alpha", "DONE PASS alpha")
        text = watch.communicate(timeout=60)[0]
        self.assertIn("WATCH SIGNAL alpha: DONE PASS alpha", text)
        self.assertNotIn("REPLACED", text)

    def test_a_new_follower_ends_at_once_beside_a_session_watch(self):
        self.task("alpha")
        watch = self.session_watch()
        self.wait_status_pid(watch.pid)
        r = self.follower_run({}, ())
        self.assertEqual(r.returncode, 0)
        self.assertIn("a follower never takes its place", r.stdout)
        self.assertEqual(self.status().get("pid"), watch.pid)
        self.assertIsNone(watch.poll())

    def test_two_session_watches_the_newest_wins(self):
        self.task("alpha")
        old = self.session_watch()
        self.wait_status_pid(old.pid)
        new = self.session_watch()
        self.wait_status_pid(new.pid)
        text = old.communicate(timeout=30)[0]
        self.assertIn("WATCH REPLACED all: a newer watch runs (pid %d)" % new.pid, text)
        self.assertIsNone(new.poll())

    # ---- version

    def old_follower(self, installed):
        """A follower in plugins/cache/auto-pipeline/auto-pipeline/0.1.0 (a link to the test plugin); installed =
        the installed_plugins.json entries (None = no such file)."""
        plugins = self.repo.path("plugins")
        os.makedirs(os.path.join(plugins, "cache", "auto-pipeline", "auto-pipeline", "0.2.0"))
        os.symlink(self.repo.plugin, os.path.join(plugins, "cache", "auto-pipeline", "auto-pipeline", "0.1.0"))
        if installed is not None:
            base = os.path.join(plugins, "cache", "auto-pipeline", "auto-pipeline")
            ent = [{"scope": "user", "installPath": os.path.join(base, v), "version": v} for v in installed]
            self.write(os.path.join(plugins, "installed_plugins.json"),
                       json.dumps({"version": 2, "plugins": {"auto-pipeline@auto-pipeline": ent}}))
        self.seed()
        self.lock()
        return subprocess.run([sys.executable, os.path.join(plugins, "cache", "auto-pipeline", "auto-pipeline", "0.1.0",
                                                            "bin", "agent_watch.py"), "--all", "--follow", "--max", "2"],
                              cwd=self.repo.dir, env=self.repo._env({"AGENT_RUNTIME": "orca",
                                                                     "AGENT_WATCH_INTERVAL_S": "0.1",
                                                                     "AGENT_WATCH_PARENT": str(os.getpid())}),
                              capture_output=True, text=True, timeout=60)

    def test_an_old_version_follower_ends_on_start(self):
        r = self.old_follower(["0.2.0"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("watch follower ends: plugin updated: this follower is 0.1.0, installed 0.2.0", r.stdout)
        self.assertEqual(len([l for l in r.stdout.splitlines() if "ends" in l]), 1)

    def test_an_orphan_newer_cache_folder_ends_no_follower(self):
        r = self.old_follower(["0.1.0"])        # installed is this very copy; 0.2.0 is only a folder
        self.assertNotIn("plugin updated", r.stdout)
        self.assertIn("WATCH MAX all", r.stdout)

    def test_an_unreadable_installed_file_does_not_end_a_follower(self):
        r = self.old_follower(None)
        self.assertNotIn("plugin updated", r.stdout)
        self.assertIn("WATCH MAX all", r.stdout)

    # ---- unheard

    def test_a_done_no_listener_heard_is_printed_at_the_next_watch_start_and_seen_by_the_ceo(self):
        self.lock()
        self.task("alpha")
        self.seed()
        self.on_task_read("alpha", {2: "DONE PASS alpha"})
        r = self.follower_run({"AGENT_WATCH_INTERVAL_S": "0.3", "AGENT_WATCH_UNHEARD_S": "0.5"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(self.unheard) as fh:
            self.assertIn("WATCH SIGNAL alpha: DONE PASS alpha", fh.read())
        sys.path.insert(0, self.repo.plugin_bin)
        try:
            import agent_ceo
            self.assertEqual(agent_ceo.unheard_of(self.repo.path(".git")), 1)
        finally:
            sys.path.remove(self.repo.plugin_bin)
            sys.modules.pop("agent_ceo", None)
        nxt = self.text(self.run_all(real=True, env={"AGENT_WATCH_FOLLOW_MAX": "0"}))
        lines = self.lines(nxt)
        head = [i for i, l in enumerate(lines) if l.startswith("UNHEARD 1")]
        self.assertTrue(head, nxt)
        self.assertIn("WATCH SIGNAL alpha: DONE PASS alpha", lines[head[0] + 1])
        self.assertFalse(os.path.exists(self.unheard))


if __name__ == "__main__":
    unittest.main()
