"""Tests of bin/agent-resume.sh: relaunch rules, the launch command, the agent cap, plain and cloud.

One class per feature. Older task contracts: git log -p of this file.
"""

import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import ScriptCase
import shlex
import shutil
import stat
import subprocess


from sharedrepo import REPO_BASE, shared_fixture  # noqa: E402
import time  # noqa: E402
import test_agent_room as trm  # noqa: E402


def no_sweep(repo):
    """test-slim-3: agent-resume.sh sweeps (agent-cleanup.sh --apply --short, ~0.3 s) before it reads the worktree
    lines unless AGENT_CLEANUP_DONE=1 (what the start hook hands it). None of these tests is about the sweep (its
    wiring is tests/test_agent_cleanup.py), so every resume run here starts with that variable set."""
    real = repo.run

    def run(script, *args, **kwargs):
        if script == "agent-resume.sh":
            env = dict(kwargs.get("env") or {})
            env.setdefault("AGENT_CLEANUP_DONE", "1")
            kwargs["env"] = env
        return real(script, *args, **kwargs)

    repo.run = run
    return repo


class ResumeCase(ScriptCase):
    script = "agent-resume.sh"

    def setUp(self):
        super().setUp()
        no_sweep(self.repo)
        real = self.repo.set_worktree_lines
        repo = self.repo

        def set_lines(lines):
            """A relaunched pane is named from the record: every worktree here also has its open todo line."""
            real(lines)
            with open(os.path.join(repo.dir, "agent_todo.txt"), "a") as fh:
                for row in lines:
                    fh.write("%s | small | a task\n" % os.path.basename(row[0]))

        repo.set_worktree_lines = set_lines

    def resume(self, *args, **kwargs):
        return self.repo.run("agent-resume.sh", *args, **kwargs)

    def rows(self, out):
        """The table rows, as (path, status, relaunched) tuples."""
        found, rows = False, []
        for line in out.splitlines():
            line = line.rstrip()
            if line.startswith("worktree | status | relaunched"):
                found = True
                continue
            if not found or not line:
                continue
            if " | " not in line:
                break
            parts = [p.strip() for p in line.split(" | ")]
            rows.append(tuple(parts[:3]))
        return rows

    def relaunched_for(self, out, path):
        for row in self.rows(out):
            if row[0] == path:
                return row[2]
        self.fail("no table row for %s in:\n%s" % (path, out))


@shared_fixture(guard=REPO_BASE, remember_repo=True)   # one repo, each resume call once; the tests only read
class TestResourcesLine(ResumeCase):
    def test_resources_line_comes_first(self):
        out = self.assertOk(self.resume("--dry-run"))
        first = [l for l in out.splitlines() if l.strip()][0]
        self.assertTrue(first.startswith("RESOURCES:"), first)
        self.assertIn("RAM", first)
        self.assertIn("CPU", first)
        self.assertIn("cap", first)

    def test_resources_line_says_ok_when_under_the_cap(self):
        out = self.assertOk(self.resume("--dry-run",
                                        env={"AGENT_FAKE_RAM": "10",
                                             "AGENT_FAKE_CPU": "20"}))
        self.assertIn("RESOURCES: RAM 10% CPU 20% (cap 80%) -> OK", out)

    def test_resources_line_says_over_cap(self):
        out = self.assertOk(self.resume("--dry-run",
                                        env={"AGENT_FAKE_RAM": "95",
                                             "AGENT_FAKE_CPU": "20"}))
        self.assertIn("-> OVER CAP", out)


class TestRelaunch(ResumeCase):
    def test_relaunches_a_working_line_with_no_live_pane(self):
        path = self.repo.make_worktree("alpha")
        self.repo.set_worktree_lines([(path, "alpha", "working")])
        self.repo.set_panes([{"path": path, "agents": []}])
        out = self.assertOk(self.resume())
        self.assertEqual(self.relaunched_for(out, path), "yes")
        self.assertEqual(len(self.repo.create_calls()), 1)

    def test_relaunches_a_final_line_too(self):
        path = self.repo.make_worktree("beta")
        self.repo.set_worktree_lines([(path, "beta", "final")])
        self.repo.set_panes([])
        out = self.assertOk(self.resume())
        self.assertEqual(self.relaunched_for(out, path), "yes")
        self.assertEqual(len(self.repo.create_calls()), 1)

    def test_a_pane_in_any_state_counts_as_live(self):
        for state in ("working", "done", "permission"):
            with self.subTest(state=state):
                self.repo.clear_calls()
                path = self.repo.make_worktree("s_" + state)
                self.repo.set_worktree_lines([(path, "s_" + state, "working")])
                self.repo.set_panes([{"path": path, "agents": [state]}])
                out = self.assertOk(self.resume())
                self.assertEqual(self.relaunched_for(out, path), "no, pane is live")
                self.assertEqual(self.repo.create_calls(), [])

    def test_does_not_relaunch_an_idle_line(self):
        path = self.repo.make_worktree("delta")
        self.repo.set_worktree_lines([(path, "delta", "idle")])
        self.repo.set_panes([])
        out = self.assertOk(self.resume())
        self.assertEqual(self.relaunched_for(out, path), "no, status is idle")
        self.assertEqual(self.repo.create_calls(), [])

    def test_does_not_relaunch_when_the_path_is_gone(self):
        path = os.path.join(self.repo.dir, "wt_gone")
        self.repo.set_worktree_lines([(path, "gone", "working")])
        self.repo.set_panes([])
        out = self.assertOk(self.resume())
        self.assertEqual(self.relaunched_for(out, path), "no, path is gone")
        self.assertEqual(self.repo.create_calls(), [])

    def test_relaunches_only_the_lines_that_need_it(self):
        live = self.repo.make_worktree("live")
        dead = self.repo.make_worktree("dead")
        idle = self.repo.make_worktree("idle")
        self.repo.set_worktree_lines([
            (live, "live", "working"),
            (dead, "dead", "working"),
            (idle, "idle", "idle"),
        ])
        self.repo.set_panes([{"path": live, "agents": ["working"]}])
        out = self.assertOk(self.resume())
        calls = self.repo.create_calls()
        self.assertEqual(len(calls), 1)
        self.assertIn("path:" + dead, " ".join(calls[0]))
        self.assertEqual(self.relaunched_for(out, live), "no, pane is live")
        self.assertEqual(self.relaunched_for(out, dead), "yes")
        self.assertEqual(self.relaunched_for(out, idle), "no, status is idle")

    def test_launches_nothing_when_over_the_cap(self):
        path = self.repo.make_worktree("capped")
        self.repo.set_worktree_lines([(path, "capped", "working")])
        self.repo.set_panes([])
        out = self.assertOk(self.resume(env={"AGENT_FAKE_RAM": "95"}))
        self.assertEqual(self.relaunched_for(out, path), "no, over cap")
        self.assertEqual(self.repo.create_calls(), [])


class TestResumeKeepsName(ResumeCase):
    """resume-keeps-name: a relaunched task manager pane is "<task> Task Manager" with AGENT_ROLE=task-manager,
    taken from the record (todo line or tm-pane LAUNCH record), never "<repo> Manager" or "<repo> Helper"."""

    def command_for(self, name, todo=True, launch=False):
        path = self.repo.make_worktree(name)
        self.repo.set_worktree_lines([(path, "mod", "working")])
        task = os.path.basename(path)
        if not todo:
            with open(os.path.join(self.repo.dir, "agent_todo.txt"), "w") as fh:
                fh.write("")
        if launch:
            with open(os.path.join(path, "agent_state.txt"), "a") as fh:
                fh.write("LAUNCH %s: tm-pane | task %s | TM | since 2026-12-17 16:00 | pid 1 | by test\n" % (task, task))
        self.repo.set_panes([])
        out = self.assertOk(self.resume())
        return path, task, out

    def test_a_local_pane_carries_the_task_name_and_role(self):
        path, task, out = self.command_for("pos-fetch")
        calls = self.repo.create_calls()
        self.assertEqual(len(calls), 1, calls)
        command = calls[0][calls[0].index("--command") + 1]
        words = shlex.split(command)
        self.assertEqual(words[0], "AGENT_ROLE=task-manager")
        self.assertEqual(flag(words, "--name"), "%s Task Manager" % task)
        self.assertNotIn("Manager'", command.replace("Task Manager'", ""))

    def test_a_launch_record_alone_gives_the_name(self):
        path, task, out = self.command_for("pos-sync", todo=False, launch=True)
        self.assertEqual(self.relaunched_for(out, path), "yes")
        command = self.repo.create_calls()[0]
        self.assertIn("--name '%s Task Manager'" % task, command[command.index("--command") + 1])

    def test_the_launch_writes_the_record_into_the_worktree(self):
        path, task, out = self.command_for("pos-rec")
        text = open(os.path.join(path, "agent_state.txt")).read()
        self.assertIn("LAUNCH tm_%s: tm-pane | task %s | " % (task, task), text)

    def test_a_dry_run_writes_nothing(self):
        path = self.repo.make_worktree("pos-dry")
        self.repo.set_worktree_lines([(path, "mod", "working")])
        self.repo.set_panes([])
        self.assertOk(self.resume("--dry-run"))
        self.assertFalse(os.path.exists(os.path.join(path, "agent_state.txt")))

    def test_no_record_is_refused_with_one_line(self):
        path, task, out = self.command_for("pos-none", todo=False)
        self.assertEqual(self.relaunched_for(out, path), "no, no task name")
        self.assertEqual(self.repo.create_calls(), [])
        lines = [l for l in out.splitlines() if l.startswith("refused ")]
        self.assertEqual(len(lines), 1, out)
        self.assertIn(task, lines[0])
        self.assertIn("no task name", lines[0])


class TestLaunchCommand(ResumeCase):
    # settings-configure: the Task manager model setting must meet the decider floor
    # (Opus 5.5+ or Fable, effort medium+); a value below it reads as the default opus-5.5:high
    def launch_args(self, task_manager="opus-5.5:xhigh", permission_mode="auto",
                    module="alpha"):
        path = self.repo.make_worktree(module)
        self.repo.set_conf("task_manager", task_manager)
        self.repo.set_conf("permission_mode", permission_mode)
        self.repo.set_conf("max_sessions", 64)    # swap-relief: the launches of one test pile up pane reservations
        self.repo.set_worktree_lines([(path, module, "working")])
        self.repo.set_panes([])
        self.assertOk(self.resume())
        calls = self.repo.create_calls()
        self.assertEqual(len(calls), 1, calls)
        return path, calls[0]

    def test_a_refused_room_names_the_room_line(self):
        # swap-relief: the reason is the line of the room check (here the session cap), not "another agent took it first"
        path = self.repo.make_worktree("capped-room")
        self.repo.set_conf("max_sessions", 1)
        self.repo.set_worktree_lines([(path, "capped-room", "working")])
        self.repo.set_panes([])
        self.assertEqual(self.repo.run("agent-room.sh", "reserve-pane", "h1", "300").returncode, 0)
        out = self.assertOk(self.resume())
        self.assertIn("no room (1 Claude sessions running (cap 1)), not relaunching %s" % path, out)
        self.assertEqual(self.repo.create_calls(), [])

    def test_full_argument_list(self):
        path, args = self.launch_args()
        self.assertEqual(args, [
            "terminal", "create",
            "--worktree", "path:" + path,
            "--title", "TM alpha",
            "--command",
            "AGENT_ROLE=task-manager claude --name 'wt_alpha Task Manager' --model opus --effort xhigh "
            "--permission-mode auto",
            "--json",
        ])

    def test_title_uses_the_module_name(self):
        _, args = self.launch_args(module="pos-app")
        self.assertIn("TM pos-app", args)

    def test_model_comes_from_the_setting(self):
        for value, expected in (
            ("opus-5.5:xhigh", "opus"),
            ("fable-5.1:xhigh", "fable"),
            ("sonnet-5:medium", "opus"),     # below the floor: the default opus-5.5:high
        ):
            with self.subTest(value=value):
                self.repo.clear_calls()
                _, args = self.launch_args(task_manager=value,
                                           module="m" + value.replace(":", "-").replace(".", "-"))
                command = args[args.index("--command") + 1]
                self.assertIn("--model %s " % expected, command + " ")

    def test_a_model_below_the_floor_falls_back_to_the_default(self):
        self.repo.clear_calls()
        _, args = self.launch_args(task_manager="mystery-7:high", module="mm")
        command = args[args.index("--command") + 1]
        self.assertIn("--model opus --effort high", command)
        self.assertNotIn("mystery-7", command)

    def test_effort_comes_from_the_setting(self):
        for value, expected in (
            ("opus-5.5:xhigh", "xhigh"),
            ("opus-5.5:medium", "medium"),
            ("opus-5.5:low", "high"),        # below the floor: the default
            ("fable-5.1:high", "high"),
            ("opus-5.5:max", "max"),
        ):
            with self.subTest(value=value):
                self.repo.clear_calls()
                _, args = self.launch_args(task_manager=value,
                                           module="e" + value.replace(":", "-").replace(".", "-"))
                command = args[args.index("--command") + 1]
                self.assertIn("--effort %s " % expected, command + " ")

    def test_permission_mode_comes_from_agent_conf(self):
        self.repo.clear_calls()
        _, args = self.launch_args(permission_mode="acceptEdits", module="pm")
        command = args[args.index("--command") + 1]
        self.assertIn("--permission-mode acceptEdits", command)

    def test_bypass_mode_reaches_the_relaunched_terminal(self):
        """bypass-mode (owner, 2026-11-04): a resumed task manager opens in
        permission_mode, bypassPermissions too."""
        self.repo.clear_calls()
        _, args = self.launch_args(permission_mode="bypassPermissions", module="bp")
        command = args[args.index("--command") + 1]
        self.assertIn("--permission-mode bypassPermissions", command)
        self.assertNotIn("plan", command)


class TestDryRun(ResumeCase):
    def test_dry_run_still_shows_the_reasons(self):
        live = self.repo.make_worktree("live")
        idle = self.repo.make_worktree("idle")
        self.repo.set_worktree_lines([(live, "live", "working"),
                                      (idle, "idle", "idle")])
        self.repo.set_panes([{"path": live, "agents": ["working"]}])
        out = self.assertOk(self.resume("--dry-run"))
        self.assertEqual(self.relaunched_for(out, live), "no, pane is live")
        self.assertEqual(self.relaunched_for(out, idle), "no, status is idle")


class _TestTableFixture:
    def fixture(self):
        pass


@shared_fixture(guard=REPO_BASE, remember_repo=True)   # one repo, each resume call once
class TestTable(_TestTableFixture, ResumeCase):
    """One fixture for the class: these tests only read (tests/sharedrepo.py)."""

    def setUp(self):
        super().setUp()
        self.fixture()

    def test_table_header(self):
        out = self.assertOk(self.resume("--dry-run"))
        self.assertIn("=== resume ===", out)
        self.assertIn("worktree | status | relaunched", out)

    def test_empty_worktree_file_says_so(self):
        out = self.assertOk(self.resume("--dry-run"))
        self.assertIn("(no live worktrees)", out)
        self.assertEqual(self.rows(out), [])

    def test_counts_are_zero_when_the_files_are_empty(self):
        out = self.assertOk(self.resume("--dry-run"))
        self.assertRegex(out, r"todo: \d+ open")
        self.assertIn("ideas: 0 waiting", out)


class TestTableWrites(_TestTableFixture, ResumeCase):
    """The tests of TestTable that write: one repo each."""

    def setUp(self):
        super().setUp()
        self.fixture()

    def test_rows_keep_file_order(self):
        first = self.repo.make_worktree("one")
        second = self.repo.make_worktree("two")
        self.repo.set_worktree_lines([(first, "one", "idle"),
                                      (second, "two", "idle")])
        out = self.assertOk(self.resume("--dry-run"))
        self.assertEqual([r[0] for r in self.rows(out)], [first, second])

    def test_row_shows_the_status_from_the_file(self):
        path = self.repo.make_worktree("alpha")
        self.repo.set_worktree_lines([(path, "alpha", "final")])
        self.repo.set_panes([{"path": path, "agents": ["working"]}])
        out = self.assertOk(self.resume("--dry-run"))
        self.assertEqual(self.rows(out)[0][1], "final")

    def test_counts_todo_and_ideas(self):
        with open(self.repo.path("agent_todo.txt"), "w") as fh:
            fh.write("a | small | x\nb | big | y\n")
        with open(self.repo.path("agent_ideas.txt"), "w") as fh:
            fh.write("idea one\nidea two\nidea three\n")
        out = self.assertOk(self.resume("--dry-run"))
        self.assertIn("todo: 2 open", out)
        self.assertIn("ideas: 3 waiting", out)


class TestRoomForPanes(ResumeCase):
    """Owner 2026-11-25 (check-blocks section 25, F): no count cap. A pane is relaunched while
    memory in use + the live reservations + the panes this run already planned + one pane's need
    fits under the Max memory % limit. A pane needs its measured MB (weights key "pane"), 550 MB
    while it was never measured. Done, idle and main-manager panes are no count problem any more."""

    def setup_room(self, dead, pane_mb=2000):
        if pane_mb is not None:
            gd = subprocess.run(["git", "-C", self.repo.dir, "rev-parse", "--path-format=absolute",
                                 "--git-common-dir"], capture_output=True, text=True, check=True).stdout.strip()
            with open(os.path.join(gd, "agent_test_weights.json"), "w") as fh:
                json.dump({"pane": "0 s %d MB" % pane_mb}, fh)
        paths = [self.repo.make_worktree("dead%d" % i) for i in range(dead)]
        self.repo.set_worktree_lines([(p, "dead%d" % i, "working") for i, p in enumerate(paths)])
        self.repo.set_panes([{"path": p, "agents": []} for p in paths]
                            + [{"path": "/elsewhere/%d" % i, "agents": ["working"]} for i in range(6)])
        return paths

    def env(self, ram="40", total="10000"):
        return {"AGENT_FAKE_RAM": ram, "AGENT_FAKE_RAM_TOTAL_MB": total,
                "AGENT_RESERVE_FILE": os.path.join(self.repo.base, "reserve.json")}

    def test_relaunches_while_memory_has_room(self):
        paths = self.setup_room(dead=3)                     # 4000 + 2000 + 2000 <= 8000; a third is over
        out = self.assertOk(self.resume(env=self.env()))
        self.assertEqual(len(self.repo.create_calls()), 2, out)
        self.assertEqual(self.relaunched_for(out, paths[0]), "yes")
        self.assertEqual(self.relaunched_for(out, paths[1]), "yes")
        self.assertEqual(self.relaunched_for(out, paths[2]), "no, no room")
        self.assertIn("no room (8000 MB + 2000 MB > 8000 MB), not relaunching %s" % paths[2], out)

    def test_many_live_agents_are_no_count_problem(self):
        paths = self.setup_room(dead=1)                     # six working panes elsewhere: no cap any more
        out = self.assertOk(self.resume(env=self.env()))
        self.assertEqual(self.relaunched_for(out, paths[0]), "yes")
        self.assertNotIn("cap reached", out)

    def test_an_unmeasured_pane_needs_550_mb(self):
        paths = self.setup_room(dead=1, pane_mb=None)
        out = self.assertOk(self.resume(env=self.env(ram="75")))   # 7500 + 550 > 8000
        self.assertEqual(self.relaunched_for(out, paths[0]), "no, no room")
        self.assertIn("no room (7500 MB + 550 MB > 8000 MB), not relaunching %s" % paths[0], out)

    def test_dry_run_plans_by_the_same_rule(self):
        paths = self.setup_room(dead=3)
        out = self.assertOk(self.resume("--dry-run", env=self.env()))
        self.assertEqual(self.repo.create_calls(), [])
        self.assertEqual([self.relaunched_for(out, p) for p in paths], ["would", "would", "no, no room"])

    def test_the_resource_guard_is_checked_first(self):
        paths = self.setup_room(dead=1)
        out = self.assertOk(self.resume(env=self.env(ram="95")))
        self.assertEqual(self.relaunched_for(out, paths[0]), "no, over cap")

    def test_a_live_pane_is_skipped_for_that_reason(self):
        path = self.repo.make_worktree("alive")
        self.repo.set_worktree_lines([(path, "alive", "working")])
        self.repo.set_panes([{"path": path, "agents": ["working"]}])
        out = self.assertOk(self.resume(env=self.env()))
        self.assertEqual(self.relaunched_for(out, path), "no, pane is live")

    def test_the_no_room_lines_come_after_the_table(self):
        self.setup_room(dead=3)
        out = self.assertOk(self.resume(env=self.env()))
        self.assertLess(out.index("worktree | status | relaunched"), out.index("no room ("))
        self.assertLess(out.index("no room ("), out.index("todo:"))


class TestOrcaDown(ResumeCase):
    """Orca is not always running.

    This is the FAULT path, and it only exists when agent.conf pins
    runtime=orca: the human said Orca is the runtime, so Orca being down is a
    fault and gets said out loud. On `auto` the same machine is simply not an
    Orca machine, which is the normal plain path, not a fault -- see
    TestOrcaDownOnAuto below.
    """

    def setUp(self):
        super(TestOrcaDown, self).setUp()
        self.repo.set_conf("runtime", "orca")

    def test_orca_down_still_exits_zero(self):
        path = self.repo.make_worktree("alpha")
        self.repo.set_worktree_lines([(path, "alpha", "working")])
        self.repo.stub_orca_down()
        out = self.assertOk(self.resume())
        self.assertIn("orca is not answering", out)

    def test_orca_down_relaunches_nothing(self):
        path = self.repo.make_worktree("alpha")
        self.repo.set_worktree_lines([(path, "alpha", "working")])
        self.repo.stub_orca_down()
        out = self.assertOk(self.resume())
        self.assertEqual(self.relaunched_for(out, path), "no, orca is down")
        self.assertEqual(self.repo.create_calls(), [])

    def test_orca_down_still_prints_the_counts(self):
        self.repo.stub_orca_down()
        out = self.assertOk(self.resume())
        self.assertIn("todo: 0 open", out)
        self.assertIn("ideas: 0 waiting", out)


@shared_fixture(guard=REPO_BASE, remember_repo=True)   # one repo, each resume call once; the tests only read
class TestOrcaDownOnAuto(ResumeCase):
    """orca on PATH but not answering, with no runtime pinned, is plain."""

    def setUp(self):
        super(TestOrcaDownOnAuto, self).setUp()
        self.repo.set_conf("runtime", "auto")
        self.repo.stub_orca_down()
        self.path = self.repo.make_worktree("alpha")
        self.repo.set_worktree_lines([(self.path, "alpha", "working")])

    def test_it_is_plain_mode_not_a_fault(self):
        self.assertEqual(
            self.relaunched_for(self.assertOk(self.resume()), self.path),
            "no, plain mode")

    def test_it_does_not_blame_orca(self):
        self.assertNotIn("orca is not answering", self.assertOk(self.resume()))

class TestStdinIsSafe(ResumeCase):
    def test_a_launch_that_reads_stdin_does_not_eat_the_worktree_file(self):
        """The orca call sits inside a `while read` loop. It must not steal its input."""
        paths = [self.repo.make_worktree("m%d" % i) for i in range(3)]
        self.repo.set_worktree_lines([(p, "m%d" % i, "working")
                                      for i, p in enumerate(paths)])
        self.repo.set_panes([])
        self.repo.stub_orca_reads_stdin()
        out = self.assertOk(self.resume())
        self.assertEqual(len(self.repo.create_calls()), 3,
                         "the launch swallowed agent_worktree.txt:\n" + out)
        for path in paths:
            self.assertEqual(self.relaunched_for(out, path), "yes")


class TestRunsFromItsOwnDirectory(ResumeCase):
    """The main repo does not carry a copy of the scripts. A worktree does."""

    def test_works_when_the_main_repo_has_no_scripts(self):
        worktree = self.repo.detach_scripts_to_worktree()
        self.assertFalse(os.path.exists(os.path.join(self.repo.dir,
                                                     "agent-resources.sh")))
        out = self.assertOk(self.resume("--dry-run"))
        self.assertIn("RESOURCES:", out)
        self.assertIn("=== resume ===", out)
        self.assertTrue(worktree)

class TestCountsAlwaysPrint(ResumeCase):
    def test_counts_print_after_a_real_start(self):
        with open(self.repo.path("agent_todo.txt"), "w") as fh:
            fh.write("a | small | x\n")
        out = self.assertOk(self.resume())
        self.assertIn("todo: 1 open", out)
        self.assertIn("ideas: 0 waiting", out)


@shared_fixture(guard=REPO_BASE, remember_repo=True)   # one repo, each resume call once; the tests only read
class TestUsage(ResumeCase):
    def test_help_exits_zero(self):
        result = self.repo.run("agent-resume.sh", "-h")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("agent-resume.sh", result.stdout)

    def test_unknown_argument_exits_two(self):
        result = self.repo.run("agent-resume.sh", "--wat")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_runs_from_any_directory(self):
        out = self.assertOk(self.repo.run("agent-resume.sh", "--dry-run",
                                          cwd=self.repo.bin))
        self.assertIn("=== resume ===", out)


class PlainCase(ResumeCase):
    """No terminals. Two worktrees that would be relaunched under Orca."""

    KIND = "plain"

    def setUp(self):
        super(PlainCase, self).setUp()
        self.repo.set_conf("runtime", self.KIND)
        self.alpha = self.repo.make_worktree("alpha")
        self.beta = self.repo.make_worktree("beta")
        self.repo.set_worktree_lines([
            (self.alpha, "alpha", "working"),
            (self.beta, "beta", "idle"),
        ])

    def out(self):
        return self.assertOk(self.resume())


@shared_fixture(guard=REPO_BASE, remember_repo=True)   # one repo, each resume call once; the tests only read
class TestPlainRelaunchesNothing(PlainCase):
    def test_the_working_row_names_the_mode(self):
        self.assertEqual(self.relaunched_for(self.out(), self.alpha),
                         "no, %s mode" % self.KIND)

    def test_no_row_ever_says_yes(self):
        for row in self.rows(self.out()):
            with self.subTest(row=row):
                self.assertNotEqual(row[2], "yes")

    def test_it_calls_orca_never(self):
        self.out()
        self.assertEqual(self.repo.calls(), [])

    def test_it_never_blames_orca(self):
        self.assertNotIn("orca is not answering", self.out())

    def test_the_table_still_lists_every_line(self):
        rows = self.rows(self.out())
        self.assertEqual([row[0] for row in rows], [self.alpha, self.beta])

    def test_it_says_what_needs_starting_by_hand(self):
        out = self.out()
        after = out[out.index(self.beta):]
        self.assertIn(self.alpha, after,
                      "no line telling the reader what to start")

    def test_it_does_not_ask_for_an_idle_worktree_to_be_started(self):
        out = self.out()
        after = out[out.index("| idle |"):]
        self.assertNotIn(self.beta, after.replace("| idle |", "", 1))

    def test_the_counts_still_print(self):
        out = self.out()
        self.assertRegex(out, r"todo: \d+ open")
        self.assertIn("ideas: 0 waiting", out)

    def test_the_resources_line_still_comes_first(self):
        self.assertTrue(self.lines(self.out())[0].startswith("RESOURCES:"))


@shared_fixture(guard=REPO_BASE, remember_repo=True)   # one repo, each resume call once; the tests only read
class TestNoMonitorAnyMore(PlainCase):
    """bin/agent-monitor.sh is gone (2026-11-24): resume prints no monitor line and starts no loop."""

    def test_no_monitor_line(self):
        self.assertNotIn("monitor:", self.out())

    def test_no_pid_file_appears(self):
        self.out()
        self.assertFalse(os.path.exists(os.path.join(
            self.repo.dir, ".git", "agent_monitor.pid")))


class TestCloudIsTheSameShape(PlainCase):
    KIND = "cloud"

    def setUp(self):
        super(TestCloudIsTheSameShape, self).setUp()
        self.repo.set_conf("runtime", "cloud")

    def test_the_row_names_the_cloud(self):
        self.assertEqual(self.relaunched_for(self.out(), self.alpha),
                         "no, cloud mode")

    def test_the_remote_marker_alone_is_enough(self):
        self.repo.set_conf("runtime", "auto")
        out = self.assertOk(self.resume(env={"CLAUDE_CODE_REMOTE": "true"}))
        self.assertEqual(self.relaunched_for(out, self.alpha), "no, cloud mode")


class TestAutoStillPicksOrca(ResumeCase):
    def test_a_machine_with_orca_relaunches_as_before(self):
        self.repo.set_conf("runtime", "auto")
        path = self.repo.make_worktree("alpha")
        self.repo.set_worktree_lines([(path, "alpha", "working")])
        self.repo.set_panes([])
        self.assertEqual(self.relaunched_for(self.assertOk(self.resume()), path),
                         "yes")

    def test_a_machine_without_orca_falls_back_to_plain(self):
        self.repo.set_conf("runtime", "auto")
        self.repo.no_orca()
        path = self.repo.make_worktree("alpha")
        self.repo.set_worktree_lines([(path, "alpha", "working")])
        self.assertEqual(self.relaunched_for(self.assertOk(self.resume()), path),
                         "no, plain mode")


class _TestAConfWrittenBeforeRuntimeExistedFixture:
    """An agent.conf from an older release has no `runtime` line at all.

    Unset must read as auto, everywhere. These scripts run under `set -u`, so
    a bare $runtime would kill the whole run instead of defaulting.
    """
    def fixture(self):
        self.repo.unset_conf("runtime")
        self.path = self.repo.make_worktree("alpha")
        self.repo.set_worktree_lines([(self.path, "alpha", "working")])
        self.repo.set_panes([])


@shared_fixture(guard=REPO_BASE, remember_repo=True)   # one repo, each resume call once
class TestAConfWrittenBeforeRuntimeExisted(_TestAConfWrittenBeforeRuntimeExistedFixture, ResumeCase):
    """One fixture for the class: these tests only read (tests/sharedrepo.py)."""

    def setUp(self):
        super().setUp()
        self.fixture()

    def test_it_says_nothing_about_an_unbound_variable(self):
        result = self.resume()
        self.assertNotIn("unbound", result.stderr.lower())

    def test_it_still_relaunches_through_orca(self):
        self.assertEqual(
            self.relaunched_for(self.assertOk(self.resume()), self.path), "yes")


class TestAConfWrittenBeforeRuntimeExistedWrites(_TestAConfWrittenBeforeRuntimeExistedFixture, ResumeCase):
    """The tests of TestAConfWrittenBeforeRuntimeExisted that write: one repo each."""

    def setUp(self):
        super().setUp()
        self.fixture()

    def test_it_falls_back_to_plain_with_no_orca(self):
        self.repo.no_orca()
        self.assertEqual(
            self.relaunched_for(self.assertOk(self.resume()), self.path),
            "no, plain mode")


class TestResumeRefusesDefault(ResumeCase):
    script = "agent-resume.sh"

    def command(self):
        path = self.repo.make_worktree("alpha")
        self.repo.set_worktree_lines([(path, "alpha", "working")])
        self.repo.set_panes([])
        self.assertOk(self.repo.run("agent-resume.sh"))
        calls = self.repo.create_calls()
        self.assertEqual(len(calls), 1, calls)
        return calls[0][calls[0].index("--command") + 1]

    def test_default_relaunches_in_the_setting_default(self):
        self.repo.set_conf("permission_mode", "default")
        command = self.command()
        self.assertTrue(command.endswith("--permission-mode bypassPermissions"), command)
        self.assertNotIn("default", command)

    def test_dont_ask_reaches_the_relaunch(self):
        self.repo.set_conf("permission_mode", "dontAsk")
        self.assertTrue(self.command().endswith("--permission-mode dontAsk"))


ZSH = shutil.which("zsh")


def flag(words, name):
    return words[words.index(name) + 1] if name in words else None


class ZshRun:
    """Run a launch line in a real zsh (no rc files) with a fake `claude` first
    on PATH that prints each argument on its own line, then ROLE=$AGENT_ROLE."""

    def __init__(self, base):
        self.bin = os.path.join(base, "fakebin")
        os.makedirs(self.bin, exist_ok=True)
        exe = os.path.join(self.bin, "claude")
        with open(exe, "w") as fh:
            fh.write('#!/bin/sh\nfor a in "$@"; do printf "%s\\n" "$a"; done\nprintf "ROLE=%s\\n" "$AGENT_ROLE"\n')
        os.chmod(exe, os.stat(exe).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    def __call__(self, line):
        env = dict(os.environ)
        env["PATH"] = self.bin + os.pathsep + env.get("PATH", "")
        env.pop("AGENT_ROLE", None)
        done = subprocess.run([ZSH, "-f", "-c", line], capture_output=True, text=True, env=env,
                              timeout=30, stdin=subprocess.DEVNULL)
        return done.returncode, done.stdout.splitlines(), done.stderr


class TestResumeLineRunsInZsh(ResumeCase):
    script = "agent-resume.sh"

    def command(self, task_manager, module="alpha"):
        self.repo.clear_calls()
        path = self.repo.make_worktree(module)
        self.repo.set_conf("task_manager", task_manager)
        self.repo.set_conf("permission_mode", "auto")
        self.repo.set_worktree_lines([(path, module, "working")])
        self.repo.set_panes([])
        self.assertOk(self.repo.run("agent-resume.sh"))
        calls = self.repo.create_calls()
        self.assertEqual(len(calls), 1, calls)
        return calls[0][calls[0].index("--command") + 1]

    def test_the_words_keep_the_suffix(self):
        for spec, want, module in (("opus-5.5[1m]:xhigh", "opus[1m]", "a1"),
                                   ("claude-opus-5-5[1m]:high", "claude-opus-5-5[1m]", "a2")):
            with self.subTest(spec=spec):
                words = shlex.split(self.command(spec, module))
                self.assertEqual(flag(words, "--model"), want)
                self.assertEqual(flag(words, "--effort"), spec.rsplit(":", 1)[1])

    @unittest.skipUnless(ZSH, "no zsh on PATH")
    def test_zsh_runs_the_line_without_a_glob_error(self):
        run = ZshRun(self.repo.path())
        for spec, want, effort, module in (("opus-5.5[1m]:xhigh", "opus[1m]", "xhigh", "z1"),
                                           ("claude-opus-5-5[1m]:high", "claude-opus-5-5[1m]", "high", "z2"),
                                           ("fable-5.1[1m]:max", "fable[1m]", "max", "z3")):
            with self.subTest(spec=spec):
                code, out, err = run(self.command(spec, module))
                self.assertNotIn("no matches found", err)
                self.assertEqual((code, out), (0, ["--name", "wt_%s Task Manager" % module, "--model", want, "--effort", effort,
                                                   "--permission-mode", "auto", "ROLE=task-manager"]), err)

    def test_a_plain_model_word_stays_bare(self):
        command = self.command("opus-5.5:xhigh", "p1")
        self.assertEqual(command, "AGENT_ROLE=task-manager claude --name 'wt_p1 Task Manager' --model opus --effort xhigh --permission-mode auto")


class TestResumePermission(ResumeCase):
    script = "agent-resume.sh"

    def command(self):
        path = self.repo.make_worktree("alpha")
        self.repo.set_worktree_lines([(path, "alpha", "working")])
        self.repo.set_panes([])
        self.assertOk(self.repo.run("agent-resume.sh"))
        calls = self.repo.create_calls()
        self.assertEqual(len(calls), 1, calls)
        return calls[0][calls[0].index("--command") + 1]

    def test_the_setting(self):
        self.repo.set_conf("permission_mode", "acceptEdits")
        self.assertTrue(self.command().endswith("--permission-mode acceptEdits"))

    def test_an_old_user_file_decides_nothing(self):
        self.repo.set_user_conf("permission_mode=plan\n")
        self.assertTrue(self.command().endswith("--permission-mode bypassPermissions"))

    def test_nothing_set_is_bypass(self):
        self.assertTrue(self.command().endswith("--permission-mode bypassPermissions"))


ROOT = os.path.dirname(HERE)


def only_own(cls):
    """A subclass of a test class with tests: keep only the tests written in the subclass itself."""
    own = set(vars(cls))
    for name in dir(cls):
        if name.startswith("test") and name not in own:
            setattr(cls, name, None)
    return cls


def read(*parts):
    with open(os.path.join(ROOT, *parts)) as fh:
        return fh.read()


class TestC7PaneReservation(trm.Room):
    def test_reserve_pane_until_measured(self):
        self.assertEqual(self.room("reserve-pane", "term_x", "550").returncode, 0)
        self.assertIn("term_x", self.room("list").stdout)
        self.assertEqual(self.room("check", "3500").returncode, 1)       # 4000 + 550 + 3500 > 8000
        p = self.sleeper()
        self.room("measure-pane", str(p.pid), ORCA_TERMINAL_HANDLE="term_x")
        self.assertNotIn("term_x", self.room("list").stdout)

    def test_an_old_pane_reservation_expires(self):
        self.write_jobs([{"handle": "term_old", "mb": 3000, "kind": "pane", "by": "launch",
                          "started": time.time() - 16 * 60, "since": "x"}])
        self.assertEqual(self.room("check", "3500").returncode, 0)

    def test_resume_and_dispatch_reserve_their_panes(self):
        self.assertIn("reserve-pane", read("bin", "agent-resume.sh"))
        self.assertIn("agent-room.sh reserve-pane", read("skills", "dispatch", "SKILL.md"))


@only_own
class TestC12MemoryUnknown(TestRoomForPanes):
    def test_memory_unknown_relaunches_nothing(self):
        paths = self.setup_room(dead=1)
        out = self.assertOk(self.resume(env=self.env(ram="-1")))
        self.assertEqual(self.relaunched_for(out, paths[0]), "no, no room")
        self.assertIn("no room (memory unknown), not relaunching %s" % paths[0], out)
        self.assertEqual(self.repo.create_calls(), [])


@only_own
class TestC17ResumeReserves(TestRoomForPanes):
    def test_a_relaunched_pane_is_reserved_by_its_handle(self):
        paths = self.setup_room(dead=1)
        out = self.assertOk(self.resume(env=self.env()))
        self.assertEqual(self.relaunched_for(out, paths[0]), "yes")
        path = self.env()["AGENT_RESERVE_FILE"]
        jobs = json.load(open(path)).get("jobs", []) if os.path.exists(path) else []
        # section 48 C24: reserved before the create; named by its handle when the create answer gives one
        # (this stub's answer has none, so it keeps its pending key)
        self.assertTrue([j for j in jobs if j.get("kind") == "pane" and (j.get("handle") or j.get("key"))], jobs)


class TestC24ReserveBeforeCreate(trm.Room):
    def test_pending_then_named(self):
        self.assertEqual(self.room("reserve-pane", "--pending", "k1", "550").returncode, 0)
        self.assertIn("k1", self.room("list").stdout)
        self.assertEqual(self.room("reserve-pane", "--name", "k1", "term_a").returncode, 0)
        out = self.room("list").stdout
        self.assertIn("term_a", out)
        self.assertNotIn("k1", out)

    def test_no_room_before_the_create(self):
        r = self.room("reserve-pane", "--pending", "k2", "550", ram="95")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertNotIn("k2", self.room("list").stdout)

    def test_a_failed_create_releases_it(self):
        self.room("reserve-pane", "--pending", "k3", "550")
        self.assertEqual(self.room("release-pane", "k3").returncode, 0)
        self.assertNotIn("k3", self.room("list").stdout)

    def test_resume_and_dispatch_reserve_before_the_create(self):
        resume = read("bin", "agent-resume.sh")
        self.assertLess(resume.index("reserve-pane --pending"), resume.index("terminal create"))
        self.assertIn("reserve-pane --name", resume)
        d = read("skills", "dispatch", "SKILL.md")
        self.assertLess(d.index("reserve-pane --pending"), d.index("orca terminal create"))


class TestC25RemotePanes(unittest.TestCase):
    def test_texts(self):
        self.assertIn("a pane on another machine is not reserved in the local list", read("skills", "dispatch", "SKILL.md"))
        resume = read("bin", "agent-resume.sh")
        i = resume.index("reserve-pane --pending")
        self.assertRegex(resume[max(0, i - 400):i], r"(env|machine)")


if __name__ == "__main__":
    unittest.main()
