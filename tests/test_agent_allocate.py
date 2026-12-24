"""machine-pool slice 1: bin/agent-allocate.sh, the queue waiter (requirements/machine-pool.md, the examples table).

Orca and the room rule are stubs. State of the stub orca: $ORCA_STUB_DIR/pool/<env>/ with
  repos (one repo path a line), room.json ({"rc","free","cores","ram_mb","disk_gb","reason"}), down (flag: unreachable),
  address ("<the preferred endpoint's host>,<an old endpoint's host>").
The stub room (AGENT_ALLOCATE_ROOM) answers `check` and `numbers` for THIS machine from $ORCA_STUB_DIR/pool/local.json.
"""

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
from scripthelp import ScriptCase  # noqa: E402

ORCA = r'''#!/usr/bin/env python3
import base64, json, os, re, sys
args = sys.argv[1:]
D = os.path.join(os.environ["ORCA_STUB_DIR"], "pool")
with open(os.environ["ORCA_STUB_LOG"], "a") as fh:
    fh.write("CALL" + "".join("\t" + a for a in args) + "\n")


def opt(name):
    for i, a in enumerate(args[:-1]):
        if a == name:
            return args[i + 1]


def out(result):
    print(json.dumps({"ok": True, "result": result}))
    sys.exit(0)


env = opt("--environment")
verb = " ".join(args[:2])
if os.environ.get("ALLOC_STUB_SLEEP"):
    import time
    time.sleep(float(os.environ["ALLOC_STUB_SLEEP"]))
if env and os.path.exists(os.path.join(D, env, "list_fail")) and verb == "terminal list":
    sys.stderr.write("orca: list failed\n")
    sys.exit(1)
if env and os.path.exists(os.path.join(D, env, "close_fail")) and verb == "terminal close":
    sys.stderr.write("orca: close failed\n")
    sys.exit(1)
if verb == "environment list":
    if os.path.exists(os.path.join(D, "no_list")):
        sys.stderr.write("orca: not running\n")
        sys.exit(1)
    rows = []
    for n in [n for n in sorted(os.listdir(D)) if os.path.isdir(os.path.join(D, n))]:
        rows.append({"id": "id-" + n, "name": n, "endpoints": []})
        if os.path.exists(os.path.join(D, n, "address")):
            now, old = open(os.path.join(D, n, "address")).read().split(",")
            rows[-1]["preferredEndpointId"] = "now"
            rows[-1]["endpoints"] = [{"id": "old", "kind": "websocket", "endpoint": "ws://%s:6768" % old},
                                     {"id": "now", "kind": "websocket", "endpoint": "ws://%s:6768" % now}]
    out({"environments": rows})
if env and os.path.exists(os.path.join(D, env, "down")):
    sys.stderr.write("orca: environment %s is not reachable\n" % env)
    sys.exit(1)
if verb == "repo list":
    with open(os.path.join(D, env, "repos")) as fh:
        paths = [l.strip() for l in fh if l.strip()]
    out({"repos": [{"path": p, "displayName": os.path.basename(p)} for p in paths]})
if verb == "terminal list":
    rows = [{"handle": "other-run", "title": "ap-allocate-probe-someoneelse"}]
    mine = os.path.join(D, env, "left_title")
    if os.path.exists(mine):
        rows.append({"handle": "left-over", "title": open(mine).read()})
    out({"terminals": rows})
if verb == "terminal create":
    if os.path.exists(os.path.join(D, env, "create_fail")):
        open(os.path.join(D, env, "left_title"), "w").write(opt("--title"))
        sys.stderr.write("orca: create timed out\n")
        sys.exit(1)
    cmd = opt("--command")
    b64 = re.search(r"echo (\S+) \| base64 -d", cmd).group(1)
    token = re.search(r"APALLOC (\w+)", base64.b64decode(b64).decode()).group(1)
    with open(os.path.join(D, env, "token"), "w") as fh:
        fh.write(token)
    out({"terminal": {"handle": "h-" + env}})
if verb == "terminal read":
    r = json.load(open(os.path.join(D, env, "room.json")))
    token = open(os.path.join(D, env, "token")).read()
    line = "APALLOC %s %d %d %d %d %d %s" % (token, r["rc"], r["free"], r["cores"], r["ram_mb"], r["disk_gb"], r["reason"])
    out({"terminal": {"tail": ["$ echo sent", line, "$ "]}})
out({})
'''

ROOM = r'''#!/usr/bin/env python3
import json, os, sys
with open(os.environ["ALLOC_ROOM_LOG"], "a") as fh:
    fh.write(" ".join(sys.argv[1:]) + "\n")
r = json.load(open(os.path.join(os.environ["ORCA_STUB_DIR"], "pool", "local.json")))
if sys.argv[1] == "check":
    print(r["reason"])
    sys.exit(r["rc"])
print("%d 0 %d 550" % (r["limit"] - r["free"], r["limit"]))
'''


class AllocateCase(ScriptCase):
    script = "agent-allocate.sh"

    def setUp(self):
        super().setUp()
        self.repo.fake_home()                     # never the real ~/.ssh/config or ~/.claude
        self.repo.stub_tool("orca", ORCA)
        self.pool = os.path.join(self.repo.orca_dir, "pool")
        os.makedirs(self.pool)
        self.room_log = os.path.join(self.repo.base, "room.log")
        open(self.room_log, "w").close()
        self.room = self.repo.stub_tool("stub-room", ROOM)
        self.local(1000)

    def local(self, free, ok=True):
        with open(os.path.join(self.pool, "local.json"), "w") as fh:
            json.dump({"rc": 0 if ok else 1, "free": free, "limit": 6000,
                       "reason": "ROOM: ok" if ok else "ROOM: no: full"}, fh)

    def machine(self, name, free=0, ok=True, has_repo=True, down=False, cores=8, ram_mb=8192, address=None,
                old_address="192.0.2.250"):
        folder = os.path.join(self.pool, name)
        os.makedirs(folder)
        with open(os.path.join(folder, "repos"), "w") as fh:
            fh.write(("%s\n" % self.repo.dir if has_repo else "/elsewhere/other-repo\n"))
        with open(os.path.join(folder, "room.json"), "w") as fh:
            json.dump({"rc": 0 if ok else 1, "free": free, "cores": cores, "ram_mb": ram_mb, "disk_gb": 100,
                       "reason": "ROOM:_ok" if ok else "ROOM:_no:_full"}, fh)
        if address:
            with open(os.path.join(folder, "address"), "w") as fh:
                fh.write("%s,%s" % (address, old_address))
        if down:
            open(os.path.join(folder, "down"), "w").close()

    def machines(self, *names):
        self.repo.set_conf("extra_machines", ",".join(names))

    def env(self):
        return {"AGENT_ALLOCATE_ROOM": self.room, "ALLOC_ROOM_LOG": self.room_log, "AGENT_ALLOCATE_POLL_S": "0.01", "AGENT_ALLOCATE_PROBE_S": "1"}

    def alloc(self, *args):
        res = self.repo.run("agent-allocate.sh", *args, "--repo", self.repo.dir, env=self.env())
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        lines = res.stdout.splitlines()
        self.assertEqual(len(lines), 1, res.stdout)
        return lines[0]

    def orca_calls(self):
        with open(self.repo.orca_log) as fh:
            return [l for l in fh if l.startswith("CALL")]

    def room_calls(self):
        with open(self.room_log) as fh:
            return fh.read().splitlines()


class TestExamples(AllocateCase):
    def test_zero_machines_is_local_with_no_remote_call(self):
        line = self.alloc("test")
        self.assertTrue(line.startswith("local "), line)
        self.assertEqual(self.orca_calls(), [])
        self.assertEqual(self.room_calls(), [])

    def test_the_machine_with_the_most_room_that_holds_the_repo_wins(self):
        self.machine("box-one", free=2000)
        self.machine("box-two", free=5000)
        self.machines("box-one", "box-two")
        line = self.alloc("test")
        self.assertTrue(line.startswith("box-two "), line)

    def test_a_machine_without_the_repo_is_skipped_for_the_next_best(self):
        self.machine("box-one", free=2000)
        self.machine("box-two", free=5000, has_repo=False)
        self.machines("box-one", "box-two")
        line = self.alloc("test")
        self.assertTrue(line.startswith("box-one "), line)
        self.assertIn("box-two", line)
        self.assertIn("repo", line)

    def test_this_machine_wins_when_it_has_the_most_room(self):
        self.local(5500)
        self.machine("box-one", free=2000)
        self.machines("box-one")
        self.assertTrue(self.alloc("test").startswith("local "))

    def test_no_room_anywhere_is_queue(self):
        self.local(0, ok=False)
        self.machine("box-one", ok=False)
        self.machine("box-two", ok=False)
        self.machines("box-one", "box-two")
        line = self.alloc("test")
        self.assertTrue(line.startswith("queue "), line)

    def test_a_down_machine_is_skipped_and_the_reason_said(self):
        self.machine("box-one", free=9000, down=True)
        self.machines("box-one")
        line = self.alloc("test")
        self.assertTrue(line.startswith("local "), line)
        self.assertIn("box-one", line)

    def test_e2e_never_goes_remote(self):
        self.machine("box-one", free=9000)
        self.machines("box-one")
        line = self.alloc("e2e")
        self.assertTrue(line.startswith("local "), line)
        self.assertEqual(self.orca_calls(), [])

    def test_a_job_pinned_to_local_never_goes_remote(self):
        self.machine("box-one", free=9000)
        self.machines("box-one")
        self.assertTrue(self.alloc("local").startswith("local "))
        self.assertEqual(self.orca_calls(), [])

    def test_a_never_remote_repo_stays_local(self):
        self.machine("box-one", free=9000)
        self.machines("box-one")
        self.repo.set_conf("test_run_never_remote", os.path.basename(self.repo.dir))
        line = self.alloc("test")
        self.assertTrue(line.startswith("local "), line)
        self.assertEqual(self.orca_calls(), [])

    def test_the_old_full_run_machine_is_not_read_any_more(self):
        self.machine("box-one", free=9000)
        self.repo._settings(lambda options: options.__setitem__("full_run_machine", "box-one"))   # a leftover value
        line = self.alloc("test")
        self.assertTrue(line.startswith("local "), line)

    def test_the_mb_goes_to_the_room_rule(self):
        self.alloc("test", "--mb", "900")
        self.assertEqual(self.room_calls(), [])           # 0 machines: no room call at all
        self.machine("box-one", free=9000)
        self.machines("box-one")
        self.alloc("test", "--mb", "900")
        self.assertIn("check 900", self.room_calls())

    def test_no_repo_inside_a_never_remote_repo_is_local(self):
        self.machine("box-one", free=9000)
        self.machines("box-one")
        self.repo.set_conf("test_run_never_remote", os.path.basename(self.repo.dir))
        res = self.repo.run("agent-allocate.sh", "task", env=self.env())      # cwd = the repo
        self.assertTrue(res.stdout.startswith("local "), res.stdout + res.stderr)
        self.assertEqual(self.orca_calls(), [])

    def test_no_repo_inside_a_repo_uses_it(self):
        self.machine("box-one", free=9000)
        self.machines("box-one")
        res = self.repo.run("agent-allocate.sh", "task", env=self.env())
        self.assertTrue(res.stdout.startswith("box-one "), res.stdout + res.stderr)

    def test_no_repo_outside_any_repo_is_local(self):
        self.machine("box-one", free=9000)
        self.machines("box-one")
        outside = os.path.join(self.repo.base, "nowhere")
        os.makedirs(outside)
        res = self.repo.run("agent-allocate.sh", "task", env=self.env(), cwd=outside)
        self.assertTrue(res.stdout.startswith("local "), res.stdout + res.stderr)
        self.assertEqual(self.orca_calls(), [])

    def test_e2e_words_in_the_kind_are_local_in_any_case(self):
        self.machine("box-one", free=9000)
        self.machines("box-one")
        for kind in ("E2E", "playwright", "Cypress-run"):
            self.assertTrue(self.alloc(kind).startswith("local "), kind)
        self.assertEqual(self.orca_calls(), [])

    def test_a_failed_probe_skips_the_machine(self):
        self.machine("box-one", free=9000)
        os.remove(os.path.join(self.pool, "box-one", "room.json"))     # the stub then fails on read
        self.machines("box-one")
        line = self.alloc("test")
        self.assertTrue(line.startswith("local "), line)
        self.assertIn("box-one", line)

    def test_an_exception_inside_one_machine_is_a_skip(self):
        import agent_allocate
        real = agent_allocate.one_machine_try

        def boom(*a):
            raise RuntimeError("boom")
        agent_allocate.one_machine_try = boom
        try:
            env, res = agent_allocate.one_machine("box-x", set(), "unknown")
        finally:
            agent_allocate.one_machine_try = real
        self.assertEqual(env, "box-x")
        self.assertIn("boom", res["skip"])


class TestBudget(AllocateCase):
    def run_alloc(self, extra_env, *args):
        env = self.env()
        env.update(extra_env)
        return self.repo.run("agent-allocate.sh", *args, "--repo", self.repo.dir, env=env)

    def test_slow_machines_stay_under_the_budget_and_the_answer_is_printed(self):
        import time
        self.machine("box-one", free=9000)
        self.machine("box-two", free=9000)
        self.machines("box-one", "box-two")
        began = time.time()
        res = self.run_alloc({"ALLOC_STUB_SLEEP": "3", "AGENT_ALLOCATE_MACHINE_S": "8"}, "test")
        self.assertLess(time.time() - began, 40)
        lines = res.stdout.splitlines()
        self.assertEqual(len(lines), 1, res.stdout + res.stderr)
        self.assertTrue(lines[0].startswith("local "), lines[0])
        self.assertIn("box-one", lines[0])
        self.assertIn("box-two", lines[0])

    def test_a_timed_out_create_closes_only_this_runs_left_over_probe(self):
        self.machine("box-one", free=9000)
        open(os.path.join(self.pool, "box-one", "create_fail"), "w").close()
        self.machines("box-one")
        res = self.run_alloc({}, "test")
        self.assertTrue(res.stdout.startswith("local "), res.stdout + res.stderr)
        closed = [c for c in self.orca_calls() if "terminal\tclose" in c]
        self.assertEqual(len(closed), 1, closed)
        self.assertIn("left-over", closed[0])
        self.assertNotIn("other-run", closed[0])

    def test_a_failed_terminal_list_prints_one_line(self):
        self.machine("box-one", free=9000)
        for flag in ("create_fail", "list_fail"):
            open(os.path.join(self.pool, "box-one", flag), "w").close()
        self.machines("box-one")
        res = self.run_alloc({}, "test")
        self.assertTrue(res.stdout.startswith("local "), res.stdout)
        self.assertEqual(len([l for l in res.stderr.splitlines() if "could not list the terminals" in l]), 1, res.stderr)

    def test_a_failed_close_prints_one_line_and_the_answer_stays(self):
        self.machine("box-one", free=9000)
        open(os.path.join(self.pool, "box-one", "close_fail"), "w").close()
        self.machines("box-one")
        res = self.run_alloc({}, "test")
        self.assertTrue(res.stdout.startswith("box-one "), res.stdout + res.stderr)
        self.assertIn("could not close the probe terminal", res.stderr)


class TestList(AllocateCase):
    def test_list_shows_name_repos_and_size(self):
        self.machine("box-one", free=9000, cores=8, ram_mb=8192)
        self.machine("box-two", down=True)
        self.machines("box-one", "box-two")
        res = self.repo.run("agent-allocate.sh", "--list", env=self.env())
        self.assertEqual(res.returncode, 0, res.stderr)
        lines = res.stdout.splitlines()
        one = [l for l in lines if l.startswith("box-one")]
        self.assertEqual(len(one), 1, res.stdout)
        self.assertIn(os.path.basename(self.repo.dir), one[0])
        self.assertIn("8 cores", one[0])
        self.assertIn("8 GB", one[0])
        two = [l for l in lines if l.startswith("box-two")]
        self.assertIn("unreachable", two[0])
        self.assertTrue(lines[0].startswith("local"), lines)

    def test_list_with_no_machines_is_one_local_line_and_no_orca_call(self):
        res = self.repo.run("agent-allocate.sh", "--list", env=self.env())
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(len(res.stdout.splitlines()), 1, res.stdout)
        self.assertEqual(self.orca_calls(), [])


class TestSetting(unittest.TestCase):
    def test_default_and_empty_list(self):
        import agent_conf
        self.assertEqual(agent_conf.BY_KEY["extra_machines"]["default"], "")
        import tempfile
        with tempfile.TemporaryDirectory() as home:          # a bare temp HOME: never this machine's settings
            env = {"HOME": home, "CLAUDE_CONFIG_DIR": os.path.join(home, ".claude")}
            self.assertEqual(agent_conf.extra_machines(env), [])


class TestSafetyNet(unittest.TestCase):
    """machine-pool review: main() exceptions reach finish(); the result waits share one deadline."""

    def test_an_exception_in_main_still_reaches_finish(self):
        import agent_allocate as aa
        from unittest import mock
        left = []
        with mock.patch.object(aa, "main", side_effect=RuntimeError("boom")):
            aa.run(["test"], leave=left.append)
        self.assertEqual(left, [1])

    def test_a_system_exit_keeps_its_code_and_reaches_finish(self):
        import agent_allocate as aa
        from unittest import mock
        left = []
        stop = SystemExit

        def bail(argv):
            raise stop(2)

        with mock.patch.object(aa, "main", side_effect=bail):
            aa.run(["test"], leave=left.append)
        self.assertEqual(left, [2])

    def test_result_waits_share_one_deadline(self):
        import time
        import agent_allocate as aa
        from unittest import mock

        def slow(*a, **k):
            time.sleep(4)
            return "x", {"skip": "late"}

        env = {"AGENT_ALLOCATE_MACHINE_S": "1", "AGENT_ALLOCATE_GRACE_S": "0"}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(aa.agent_conf, "extra_machines", return_value=["m1", "m2", "m3"]), \
                mock.patch.object(aa, "one_machine", side_effect=slow), \
                mock.patch.object(aa, "probe_local", side_effect=lambda *a, **k: slow()[1]), \
                mock.patch.object(aa, "never_remote", return_value=False):
            t0 = time.time()
            aa.allocate("test", "/tmp", "100")
            took = time.time() - t0
        self.assertLess(took, 2.5, took)


class TestKindWords(unittest.TestCase):
    """allocate() with an extra machine set: an e2e kind word stays local, other kinds go on (no E2E_WORDS crash)."""

    def _run(self, kind):
        import agent_allocate as aa
        from unittest import mock
        with mock.patch.object(aa.agent_conf, "extra_machines", return_value=["m1"]), \
                mock.patch.object(aa, "one_machine", return_value=("m1", {"skip": "no room: test"})), \
                mock.patch.object(aa, "probe_local", return_value={"ok": True, "why": "", "free": 500, "cores": 8, "ram_mb": 8000}), \
                mock.patch.object(aa, "never_remote", return_value=False):
            return aa.allocate(kind, "/tmp", "100")

    def test_pane_goes_on_to_the_normal_path(self):
        self.assertNotIn("never go to another machine", self._run("pane"))

    def test_e2e_words_stay_local(self):
        for kind in ("e2e", "playwright", "browser-e2e", "Cypress", "chrome"):
            self.assertIn("never go to another machine", self._run(kind), kind)


if __name__ == "__main__":
    unittest.main()
