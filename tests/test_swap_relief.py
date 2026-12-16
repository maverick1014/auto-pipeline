"""swap-relief (owner via the CEO, 2026-12-16): idle build daemons stopped, a swap and memory-pressure gate in the
room check, a Claude session cap. ps, lsof, sysctl and memory_pressure are mocks (fake executables first on PATH)."""

import builtins
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import test_agent_room as tr  # noqa: E402  (the module only: its tests stay in their own module)
from scripthelp import BIN  # noqa: E402

if BIN not in sys.path:
    sys.path.insert(0, BIN)
import agent_daemons  # noqa: E402
import agent_health  # noqa: E402
import agent_nightly  # noqa: E402

GRADLE = "/usr/bin/java -Xmx512m -cp gradle-launcher.jar org.gradle.launcher.daemon.bootstrap.GradleDaemon 8.5"


class MockCase(unittest.TestCase):
    """A folder of fake tools; PATH starts with it for this process."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="swap_relief_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bin = os.path.join(self.tmp, "fakebin")
        os.makedirs(self.bin)
        old = os.environ.get("PATH", "")
        os.environ["PATH"] = self.bin + os.pathsep + old
        self.addCleanup(os.environ.__setitem__, "PATH", old)
        self.kids = []
        self.addCleanup(self.reap)

    def reap(self):
        for p in self.kids:
            try:
                p.kill()
                p.wait()
            except OSError:
                pass

    def tool(self, name, body):
        path = os.path.join(self.bin, name)
        with open(path, "w") as fh:
            fh.write("#!/bin/sh\n" + body + "\n")
        os.chmod(path, 0o755)

    def sleeper(self):
        p = subprocess.Popen(["sleep", "60"])
        self.kids.append(p)
        return p

    def alive(self, p):
        return p.poll() is None


T0 = "Tue Dec 16 10:00:00 2026"
T1 = "Tue Dec 16 11:30:00 2026"


class TestDaemonStop(MockCase):
    """A daemon is ours only when it was born during a run (registry), whatever its cwd is."""

    def setUp(self):
        super().setUp()
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        self.registry = os.path.join(self.repo, ".git", "agent_daemons.json")
        self.psfile = os.path.join(self.tmp, "ps.txt")
        self.tool("ps", 'cat "%s"' % self.psfile)
        self.ps([])
        self.ghome = os.path.join(self.tmp, "gradlehome")
        os.environ["AGENT_GRADLE_HOME"] = self.ghome
        self.addCleanup(os.environ.pop, "AGENT_GRADLE_HOME", None)
        self.cwds = os.path.join(self.tmp, "cwds")
        os.makedirs(self.cwds)
        self.tool("lsof", 'f="%s/$3"; [ -f "$f" ] && echo "n$(cat $f)"; exit 0' % self.cwds)

    def log(self, pid, folder, tail="}."):
        """The real Gradle layout: ~/.gradle/daemon/<ver>/daemon-<pid>.out.log; the line is
        `Received command: Build{id=..., currentDir=<dir>}.` (tail "}." ) or `...<dir>} with connection: ...`."""
        d = os.path.join(self.ghome, "daemon", "8.5")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "daemon-%d.out.log" % pid), "w") as fh:
            fh.write("Starting build in new daemon [memory: 512 MiB]\nStarting process 'Gradle build daemon'. "
                     "Working directory: /home/u/.gradle/daemon/8.5\n"
                     "Received command: Build{id=abc-123, currentDir=%s%s\n" % (folder, tail))

    def cwd(self, pid, folder):
        with open(os.path.join(self.cwds, str(pid)), "w") as fh:
            fh.write(folder)

    def ps(self, rows):
        """rows: [(pid, ppid, cpu, start, args[, pgid])]; a real daemon: ppid 1, no repo path anywhere in it."""
        out = ["1 0 1 0.0 %s /sbin/init" % T0]
        for r in rows:
            out.append("%d %d %d %s %s %s" % (r[0], r[1], r[5] if len(r) > 5 else r[0], r[2], r[3], r[4]))
        with open(self.psfile, "w") as fh:
            fh.write("\n".join(out) + "\n")

    def run_that_spawns(self, rows, folder=None, groups=None):
        """begin() with the current ps, then the rows appear (a run), then register_new(); groups: the run's pgids."""
        before = agent_daemons.begin()
        self.ps(rows)
        return agent_daemons.register_new(folder or self.repo, before, groups)

    def test_a_daemon_born_during_a_run_is_stopped(self):
        p = self.sleeper()
        self.log(p.pid, self.repo)
        self.run_that_spawns([(p.pid, 1, "0.1", T0, GRADLE)])
        lines = agent_daemons.stop_registered(self.repo)
        self.assertEqual(lines, ["stopped GradleDaemon pid %d (idle, from %s)" % (p.pid, self.repo)])
        p.wait(timeout=10)

    def test_the_same_daemon_not_born_in_a_run_is_kept(self):
        p = self.sleeper()
        self.ps([(p.pid, 1, "0.1", T0, GRADLE)])
        self.assertEqual(self.run_that_spawns([(p.pid, 1, "0.1", T0, GRADLE)]), [])
        self.assertEqual(agent_daemons.stop_registered(self.repo), [])
        self.assertTrue(self.alive(p))

    def test_a_reused_pid_with_another_start_time_is_kept(self):
        p = self.sleeper()
        self.log(p.pid, self.repo)
        self.run_that_spawns([(p.pid, 1, "0.1", T0, GRADLE)])
        self.ps([(p.pid, 1, "0.1", T1, GRADLE)])            # same pid, a new process
        self.assertEqual(agent_daemons.stop_registered(self.repo), [])
        self.assertTrue(self.alive(p))
        self.assertEqual(agent_daemons.load(self.registry), [])      # the stale entry is dropped

    def test_a_folder_with_no_git_stops_nothing(self):
        plain = os.path.join(self.tmp, "plain")
        os.makedirs(plain)
        p = self.sleeper()
        self.log(p.pid, plain)
        self.assertEqual(self.run_that_spawns([(p.pid, 1, "0.1", T0, GRADLE)], folder=plain), [])
        self.assertEqual(agent_daemons.stop_registered(plain), [])
        self.assertTrue(self.alive(p))
        self.assertFalse(os.path.exists(os.path.join(plain, "agent_daemons.json")))

    def test_the_owners_tsc_watch_that_is_not_registered_is_kept(self):
        mine, owner = self.sleeper(), self.sleeper()
        self.log(mine.pid, self.repo)
        self.ps([(owner.pid, 1, "0.0", T0, "node /home/me/app/node_modules/.bin/tsc --watch")])
        self.run_that_spawns([(owner.pid, 1, "0.0", T0, "node /home/me/app/node_modules/.bin/tsc --watch"),
                              (mine.pid, 1, "0.0", T1, GRADLE)])
        agent_daemons.stop_registered(self.repo)
        mine.wait(timeout=10)
        self.assertTrue(self.alive(owner))

    def test_a_busy_daemon_and_an_ide_child_are_kept(self):
        busy, ide = self.sleeper(), self.sleeper()
        self.log(busy.pid, self.repo)
        self.log(ide.pid, self.repo)
        self.run_that_spawns([(busy.pid, 1, "80.0", T0, GRADLE),
                              (7001, 1, "1.0", T0, "/Applications/IntelliJ IDEA.app/Contents/MacOS/idea"),
                              (ide.pid, 7001, "0.0", T0, GRADLE)])
        self.assertEqual(agent_daemons.stop_registered(self.repo), [])
        self.assertTrue(self.alive(busy) and self.alive(ide))

    def test_a_daemon_of_another_repo_born_in_the_window_is_kept(self):
        other, mine = self.sleeper(), self.sleeper()
        self.log(other.pid, os.path.join(self.tmp, "home-shiyawase"))
        self.log(mine.pid, self.repo)
        rows = self.run_that_spawns([(other.pid, 1, "0.0", T0, GRADLE), (mine.pid, 1, "0.0", T0, GRADLE)])
        self.assertEqual([r["pid"] for r in rows], [mine.pid])
        agent_daemons.stop_registered(self.repo)
        mine.wait(timeout=10)
        self.assertTrue(self.alive(other))

    def test_a_gradle_build_at_the_repo_root_is_stopped(self):
        p = self.sleeper()
        self.log(p.pid, self.repo)                               # currentDir=<repo>}.  : the folder is the root itself
        self.run_that_spawns([(p.pid, 1, "0.1", T0, GRADLE)])
        self.assertEqual(len(agent_daemons.stop_registered(self.repo)), 1)
        p.wait(timeout=10)

    def test_a_gradle_build_at_a_worktree_root_is_stopped(self):
        wt = os.path.join(self.tmp, "wt")
        subprocess.run(["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                        "--allow-empty", "-m", "x"], check=True)
        subprocess.run(["git", "-C", self.repo, "worktree", "add", "-q", "-b", "wtb", wt], check=True)
        p = self.sleeper()
        self.log(p.pid, wt)
        self.run_that_spawns([(p.pid, 1, "0.1", T0, GRADLE)])
        self.assertEqual(len(agent_daemons.stop_registered(self.repo)), 1)
        p.wait(timeout=10)

    def test_a_gradle_log_line_with_a_connection_tail_and_a_subfolder(self):
        a, b = self.sleeper(), self.sleeper()
        self.log(a.pid, self.repo, tail="} with connection: socket connection from /127.0.0.1:1 to /127.0.0.1:2.")
        self.log(b.pid, os.path.join(self.repo, "app"))
        self.assertEqual(len(self.run_that_spawns([(a.pid, 1, "0.0", T0, GRADLE), (b.pid, 1, "0.0", T0, GRADLE)])), 2)
        self.assertEqual(agent_daemons.gradle_dirs(a.pid), [self.repo])

    def test_a_gradle_build_elsewhere_with_the_same_tail_is_kept(self):
        p = self.sleeper()
        self.log(p.pid, os.path.join(self.tmp, "other"))
        self.assertEqual(self.run_that_spawns([(p.pid, 1, "0.1", T0, GRADLE)]), [])

    def test_jest_in_the_runs_session_is_stopped_and_a_tsc_watch_outside_it_kept(self):
        jest_run, jest_child, tsc_owner, jest_other = (self.sleeper() for _ in range(4))
        for q in (jest_run, jest_child, tsc_owner, jest_other):
            self.cwd(q.pid, self.repo)                           # every cwd is inside the repo: cwd alone is not a tie
        run = 9000                                               # the run's group (new session)
        jw = "node /x/node_modules/jest-worker/build/workers/processChild.js"
        rows = self.run_that_spawns([
            (jest_run.pid, 1, "0.0", T0, jw, run),                       # orphaned worker, still in the run's group
            (jest_child.pid, jest_run.pid, "0.0", T0, jw, jest_child.pid),   # own group, parent in the run's group
            (tsc_owner.pid, 5, "0.0", T0, "node /x/node_modules/.bin/tsc --watch", tsc_owner.pid),
            (jest_other.pid, 5, "0.0", T0, jw, jest_other.pid)], groups={run})
        self.assertEqual(sorted(r["pid"] for r in rows), sorted([jest_run.pid, jest_child.pid]))
        agent_daemons.stop_registered(self.repo)
        jest_run.wait(timeout=10)
        jest_child.wait(timeout=10)
        self.assertTrue(self.alive(tsc_owner) and self.alive(jest_other))

    def test_with_no_run_group_no_jest_or_tsc_is_registered(self):
        p = self.sleeper()
        self.cwd(p.pid, self.repo)
        self.assertEqual(self.run_that_spawns([(p.pid, 5, "0.0", T0, "node /x/.bin/tsc --watch")]), [])

    def test_a_kotlin_daemon_under_a_repo_gradle_is_stopped_under_a_foreign_one_kept(self):
        g_mine, g_other, k_mine, k_other = (self.sleeper() for _ in range(4))
        self.log(g_mine.pid, self.repo)
        self.log(g_other.pid, os.path.join(self.tmp, "elsewhere"))
        kotlin = "java org.jetbrains.kotlin.daemon.KotlinCompileDaemon --run"
        self.run_that_spawns([(g_mine.pid, 1, "0.0", T0, GRADLE), (g_other.pid, 1, "0.0", T0, GRADLE),
                              (k_mine.pid, g_mine.pid, "0.0", T0, kotlin),
                              (k_other.pid, g_other.pid, "0.0", T0, kotlin)])
        names = sorted(l.split(" pid ")[0] for l in agent_daemons.stop_registered(self.repo))
        self.assertEqual(names, ["stopped GradleDaemon", "stopped KotlinCompileDaemon"])
        g_mine.wait(timeout=10)
        k_mine.wait(timeout=10)
        self.assertTrue(self.alive(g_other) and self.alive(k_other))

    def test_a_failing_ps_registers_nothing(self):
        self.tool("ps", "exit 1")
        self.assertIsNone(agent_daemons.begin())
        p = self.sleeper()
        self.log(p.pid, self.repo)
        self.assertEqual(agent_daemons.register_new(self.repo, None), [])
        self.assertEqual(agent_daemons.stop_registered(self.repo), [])
        self.assertTrue(self.alive(p))

    def test_the_sweep_skips_while_a_live_job_of_this_repo_runs(self):
        p = self.sleeper()
        self.log(p.pid, self.repo)
        self.run_that_spawns([(p.pid, 1, "0.1", T0, GRADLE)])
        old = (agent_nightly.live_jobs, agent_nightly.repo_name)
        agent_nightly.live_jobs = lambda: [{"pid": 1, "kind": "test", "repo": "R"}]
        agent_nightly.repo_name = lambda: "R"
        self.addCleanup(lambda: (setattr(agent_nightly, "live_jobs", old[0]), setattr(agent_nightly, "repo_name", old[1])))
        agent_nightly.stop_daemons(self.repo)
        self.assertTrue(self.alive(p))
        agent_nightly.live_jobs = lambda: [{"pid": 1, "kind": "test", "repo": "OTHER"}]
        agent_nightly.stop_daemons(self.repo)
        p.wait(timeout=10)

    def test_stop_leftovers_prints_the_line(self):
        p = self.sleeper()
        self.log(p.pid, self.repo)
        self.run_that_spawns([(p.pid, 1, "0.0", T0, GRADLE)])
        env = dict(os.environ, AGENT_RELIEF_REPO=self.repo, AGENT_RESERVE_FILE=os.path.join(self.tmp, "r.json"))
        r = subprocess.run([os.path.join(BIN, "agent-resources.sh"), "stop-leftovers"], env=env, cwd=self.repo,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, universal_newlines=True, timeout=60)
        self.assertIn("stopped GradleDaemon pid %d (idle, from %s)" % (p.pid, self.repo), r.stdout)


class TestSwapGate(MockCase):

    def setUp(self):
        super().setUp()
        for k in ("AGENT_FAKE_RAM", "AGENT_FAKE_RAM_FILE", "AGENT_FAKE_SWAP", "AGENT_FAKE_PRESSURE"):
            old = os.environ.pop(k, None)
            if old is not None:
                self.addCleanup(os.environ.__setitem__, k, old)

    def darwin(self, swap_used, swap_total, level):
        old = sys.platform
        sys.platform = "darwin"
        self.addCleanup(setattr, sys, "platform", old)
        self.tool("sysctl", 'case "$2" in\n  vm.swapusage) echo "total = %.2fM  used = %.2fM  free = 1.00M  (encrypted)";;\n'
                            '  kern.memorystatus_vm_pressure_level) echo "%s";;\nesac' % (swap_total, swap_used, level))
        self.tool("memory_pressure", "exit 1")

    def test_swap_84_percent_says_no(self):
        self.darwin(7900, 9420, 1)
        self.assertEqual(agent_health.room_limits_line(cpu=50), "swap 84% of 9.2 GB (> 70%)")

    def test_swap_60_percent_is_ok(self):
        self.darwin(5650, 9420, 1)
        self.assertEqual(agent_health.room_limits_line(cpu=50), "")

    def test_pressure_warn_says_no(self):
        self.darwin(100, 9420, 2)
        self.assertEqual(agent_health.room_limits_line(cpu=50), "memory pressure warn")

    def test_pressure_critical_and_normal(self):
        self.darwin(100, 9420, 4)
        self.assertEqual(agent_health.pressure_level(), "critical")
        self.darwin(100, 9420, 1)
        self.assertEqual(agent_health.pressure_level(), "normal")

    def test_memory_pressure_command_is_the_fallback(self):
        self.darwin(100, 9420, "")
        self.tool("memory_pressure", "echo warn")
        self.assertEqual(agent_health.pressure_level(), "warn")

    def test_linux_reads_proc_meminfo_swap_and_skips_pressure(self):
        old = sys.platform
        sys.platform = "linux"
        self.addCleanup(setattr, sys, "platform", old)
        real_open = builtins.open
        info = "SwapTotal: 8388608 kB\nSwapFree: 1048576 kB\n"

        def fake_open(path, *a, **k):
            return io.StringIO(info) if path == "/proc/meminfo" else real_open(path, *a, **k)
        builtins.open = fake_open
        self.addCleanup(setattr, builtins, "open", real_open)
        self.assertEqual(agent_health.swap_pct(), 88)
        self.assertIsNone(agent_health.pressure_level())
        self.assertEqual(agent_health.room_limits_line(cpu=50), "swap 88% of 8.0 GB (> 70%)")


class TestRoomCheck(tr.RoomCase):
    script = "agent-room.sh"

    def setUp(self):
        super().setUp()
        for name in ("agent_health.py", "agent_daemons.py"):     # the plugin copy of a test holds only its COPY_BIN list
            shutil.copy2(os.path.join(BIN, name), os.path.join(self.repo.plugin_bin, name))

    def room(self, *args, **env):
        return self.repo.run("agent-room.sh", *args, env=self.env(**env))

    def test_swap_84_percent_refuses(self):
        r = self.room("check", "100", "--session", AGENT_FAKE_SWAP="7900/9420", AGENT_FAKE_CPU_IDLE="80")
        self.assertEqual((r.returncode, r.stdout.strip()), (1, "ROOM: no: swap 84% of 9.2 GB (> 70%)"))

    def test_swap_60_percent_is_ok(self):
        r = self.room("check", "100", AGENT_FAKE_SWAP="5650/9420", AGENT_FAKE_CPU_IDLE="80")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "ROOM: ok"))

    def test_pressure_warn_refuses(self):
        r = self.room("check", "100", "--session", AGENT_FAKE_PRESSURE="warn")
        self.assertEqual((r.returncode, r.stdout.strip()), (1, "ROOM: no: memory pressure warn"))

    def test_pressure_normal_is_ok(self):
        r = self.room("check", "100", AGENT_FAKE_PRESSURE="normal")
        self.assertEqual(r.returncode, 0, r.stdout)

    HOT = dict(AGENT_FAKE_SWAP="7250/9420", AGENT_FAKE_PRESSURE="warn", AGENT_FAKE_CPU_IDLE="80")   # swap 77%

    def test_a_plain_test_run_at_swap_77_and_pressure_warn_runs(self):
        r = self.repo.run("agent-test-run.sh", "--key", "k", "--", "true", env=self.env(**self.HOT), timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_pane_at_the_same_reading_is_refused(self):
        r = self.room("reserve-pane", "--pending", "k1", "300", **self.HOT)
        self.assertEqual(r.returncode, 1)
        self.assertIn("ROOM: no: swap 77% of 9.2 GB (> 70%); memory pressure warn", r.stdout)
        r = self.room("check", "100", "--session", **self.HOT)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(self.room("check", "100", **self.HOT).returncode, 0)     # a plain check keeps rule 2

    def test_a_nightly_start_at_the_same_reading_is_refused(self):
        self.git("config", "--local", "auto-pipeline.workingbranch", "ap-main-t")
        r = self.repo.run("agent-nightly.sh", "--start", "--wait", env=self.env(**self.HOT), timeout=120)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("ROOM: no: swap 77%", r.stdout + r.stderr)

    def test_the_dispatch_launch_check_names_the_session_flag(self):
        with open(os.path.join(tr.HERE, "..", "skills", "dispatch", "SKILL.md")) as fh:
            self.assertIn("agent-room.sh check <pane MB> --session", fh.read())

    def test_the_resume_reason_is_the_room_line(self):
        with open(os.path.join(tr.HERE, "..", "bin", "agent-resume.sh")) as fh:
            text = fh.read()
        self.assertIn("ROOM: no: ", text)
        self.assertIn("another agent took it first", text)

    def test_the_cap_is_reached_gives_no(self):
        r = self.room("reserve-pane", "--pending", "k1", "300", total="8192", AGENT_FAKE_SESSIONS="4")
        self.assertEqual((r.returncode, r.stdout.strip()), (1, "ROOM: no: 4 Claude sessions running (cap 4)"))
        self.assertEqual(self.jobs(), [])

    def test_below_the_cap_gives_ok(self):
        r = self.room("reserve-pane", "--pending", "k1", "300", total="8192", AGENT_FAKE_SESSIONS="3")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(len(self.jobs()), 1)

    def test_check_with_session_flag_counts_the_cap_and_plain_check_does_not(self):
        r = self.room("check", "100", "--session", total="8192", AGENT_FAKE_SESSIONS="5")
        self.assertEqual((r.returncode, r.stdout.strip()), (1, "ROOM: no: 5 Claude sessions running (cap 4)"))
        self.assertEqual(self.room("check", "100", total="8192", AGENT_FAKE_SESSIONS="5").returncode, 0)

    def test_pane_reservations_count_as_sessions(self):
        for i in range(4):
            self.assertEqual(self.room("reserve-pane", "h%d" % i, "300", total="8192").returncode, 0)
        r = self.room("reserve-pane", "--pending", "k9", "300", total="8192")
        self.assertEqual((r.returncode, r.stdout.strip()), (1, "ROOM: no: 4 Claude sessions running (cap 4)"))

    def test_a_bigger_machine_has_the_cap_8(self):
        r = self.room("reserve-pane", "--pending", "k1", "300", total="16384", AGENT_FAKE_SESSIONS="8")
        self.assertEqual((r.returncode, r.stdout.strip()), (1, "ROOM: no: 8 Claude sessions running (cap 8)"))
        r = self.room("reserve-pane", "--pending", "k2", "300", total="16384", AGENT_FAKE_SESSIONS="7")
        self.assertEqual(r.returncode, 0, r.stdout)


class TestMaxSessionsSetting(unittest.TestCase):

    def with_total(self, mb):
        old = os.environ.get("AGENT_FAKE_RAM_TOTAL_MB")
        os.environ["AGENT_FAKE_RAM_TOTAL_MB"] = str(mb)
        self.addCleanup(lambda: os.environ.pop("AGENT_FAKE_RAM_TOTAL_MB") if old is None
                        else os.environ.__setitem__("AGENT_FAKE_RAM_TOTAL_MB", old))
        return agent_nightly.max_sessions()

    def test_default_depends_on_ram(self):
        self.assertEqual(self.with_total(8192), 4)
        self.assertEqual(self.with_total(4096), 4)
        self.assertEqual(self.with_total(16384), 8)

    def test_the_setting_exists_with_default_0(self):
        import agent_conf
        item = agent_conf.BY_KEY["max_sessions"]
        self.assertEqual((item["default"], item["min"], item["max"]), (0, 0, 64))

    def test_a_set_value_wins(self):
        import agent_conf
        real = agent_conf.get
        agent_conf.get = lambda key, env=None: 6 if key == "max_sessions" else real(key, env)
        self.addCleanup(setattr, agent_conf, "get", real)
        self.assertEqual(self.with_total(8192), 6)


if __name__ == "__main__":
    unittest.main()
