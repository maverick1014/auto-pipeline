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

GRADLE = "/usr/bin/java -Xmx512m -cp gradle.jar org.gradle.launcher.daemon.bootstrap.GradleDaemon 8.5"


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


class TestDaemonStop(MockCase):

    def setUp(self):
        super().setUp()
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        self.foreign_dir = os.path.join(self.tmp, "other")
        os.makedirs(self.foreign_dir)

    def mock(self, rows, cwds):
        """rows: [(pid, ppid, cpu, args)]; cwds: {pid: folder}"""
        text = "\n".join("%d %d %s %s" % r for r in rows)
        self.tool("ps", "cat <<'EOF'\n%s\nEOF" % text)
        cases = "\n".join("  %d) echo 'n%s';;" % (pid, cwd) for pid, cwd in cwds.items())
        self.tool("lsof", 'case "$3" in\n%s\n  *) ;;\nesac' % cases)

    def test_a_repo_daemon_is_stopped_and_a_foreign_one_kept(self):
        mine, foreign = self.sleeper(), self.sleeper()
        self.mock([(mine.pid, 1, "0.1", GRADLE), (foreign.pid, 1, "0.1", GRADLE)],
                  {mine.pid: self.repo, foreign.pid: self.foreign_dir})
        lines = agent_daemons.stop_idle(self.repo)
        self.assertEqual(lines, ["stopped GradleDaemon pid %d (idle, from %s)" % (mine.pid, self.repo)])
        mine.wait(timeout=10)
        self.assertTrue(self.alive(foreign))

    def test_a_worktree_of_the_repo_counts_as_the_repo(self):
        subprocess.run(["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                        "--allow-empty", "-m", "x"], check=True)
        wt = os.path.join(self.tmp, "wt")
        subprocess.run(["git", "-C", self.repo, "worktree", "add", "-q", wt, "-b", "w"], check=True)
        p = self.sleeper()
        self.mock([(p.pid, 1, "0.0", "java org.jetbrains.kotlin.daemon.KotlinCompileDaemon --run")], {p.pid: wt})
        lines = agent_daemons.stop_idle(self.repo)
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("stopped KotlinCompileDaemon pid %d (idle, from " % p.pid, lines[0])
        p.wait(timeout=10)

    def test_a_busy_daemon_and_an_ide_child_are_kept(self):
        busy, ide = self.sleeper(), self.sleeper()
        self.mock([(busy.pid, 1, "80.0", GRADLE),
                   (7001, 1, "1.0", "/Applications/IntelliJ IDEA.app/Contents/MacOS/idea"),
                   (ide.pid, 7001, "0.0", GRADLE)],
                  {busy.pid: self.repo, ide.pid: self.repo})
        self.assertEqual(agent_daemons.stop_idle(self.repo), [])
        self.assertTrue(self.alive(busy) and self.alive(ide))

    def test_the_other_build_tools_and_the_command_line_match(self):
        tsc, jest, dart = self.sleeper(), self.sleeper(), self.sleeper()
        self.mock([(tsc.pid, 1, "0.0", "node %s/node_modules/.bin/tsc --watch" % self.repo),
                   (jest.pid, 1, "0.0", "node %s/node_modules/jest-worker/build/workers/processChild.js" % self.repo),
                   (dart.pid, 1, "0.0", "dart analysis_server.dart.snapshot --lsp")],
                  {tsc.pid: self.foreign_dir, jest.pid: self.foreign_dir, dart.pid: self.repo})
        names = sorted(l.split(" pid ")[0][len("stopped "):] for l in agent_daemons.stop_idle(self.repo))
        self.assertEqual(names, ["dart analysis server", "jest worker", "tsc --watch"])

    def test_nothing_to_stop_prints_nothing(self):
        self.mock([], {})
        self.assertEqual(agent_daemons.stop_idle(self.repo), [])

    def test_stop_leftovers_prints_the_line(self):
        mine = self.sleeper()
        self.mock([(mine.pid, 1, "0.0", GRADLE)], {mine.pid: self.repo})
        env = dict(os.environ, AGENT_RELIEF_REPO=self.repo)
        r = subprocess.run([os.path.join(BIN, "agent-resources.sh"), "stop-leftovers"], env=env, cwd=self.repo,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, universal_newlines=True, timeout=60)
        self.assertIn("stopped GradleDaemon pid %d (idle, from %s)" % (mine.pid, self.repo), r.stdout)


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
        r = self.room("check", "100", AGENT_FAKE_SWAP="7900/9420", AGENT_FAKE_CPU_IDLE="80")
        self.assertEqual((r.returncode, r.stdout.strip()), (1, "ROOM: no: swap 84% of 9.2 GB (> 70%)"))

    def test_swap_60_percent_is_ok(self):
        r = self.room("check", "100", AGENT_FAKE_SWAP="5650/9420", AGENT_FAKE_CPU_IDLE="80")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "ROOM: ok"))

    def test_pressure_warn_refuses(self):
        r = self.room("check", "100", AGENT_FAKE_PRESSURE="warn")
        self.assertEqual((r.returncode, r.stdout.strip()), (1, "ROOM: no: memory pressure warn"))

    def test_pressure_normal_is_ok(self):
        r = self.room("check", "100", AGENT_FAKE_PRESSURE="normal")
        self.assertEqual(r.returncode, 0, r.stdout)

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
