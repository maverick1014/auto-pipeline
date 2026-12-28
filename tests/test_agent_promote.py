"""Tests of agent-promote, one class per feature."""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
OKF = "ok " + os.path.join(HERE, "test_agent_checks.py")      # evidence that names a test file that exists
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
from scripthelp import ScriptCase  # noqa: E402
import atexit  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
from unittest import mock  # noqa: E402
import test_agent_checks as tcr  # noqa: E402


HERE = os.path.dirname(os.path.abspath(__file__))


# tests that keep the real agent-file.sh command line for check / checks gate (one per verb and exit path;
# the gate also runs for real inside every agent-promote.sh --task run)
REAL_SHELL = {
    "TestW1PromoteSeesTheTasksLines.test_lines_in_the_task_worktree_pass_the_direct_gate",
    "TestA10FastLaneProduction.test_the_main_managers_gate_brings_the_lines_promote_needs",
    "TestS4GateSaysIt.test_s4_the_gate_refuses_a_branch_cut_from_the_working_branch",
}
# tests that keep the real agent-promote.sh command line for each way it runs and each exit code
# (publish 0 and 1, the direct path 0 and 1, sync); a run with an env of its own, or in a repo that
# has a release build (its output goes to the runner's own stdout), is always real
PROMOTE_REAL = {
    "TestPromote.test_green_and_verified_goes_to_production",
    "TestPromote.test_not_verified_is_refused",
    "TestSync.test_sync_merges_production_in_and_pushes",
    "TestF1DirectPath.test_the_stored_words",
    "TestDirectToProduction.test_a_conflict_is_refused_and_cleaned_up",
}


class PromoteCase(ScriptCase):
    script = "agent-promote.sh"

    # test-slim: the Python of agent-promote.sh (a bare exec of agent_promote.py) runs in this process
    def pr(self, *args, **kw):
        key = "%s.%s" % (type(self).__name__, self._testMethodName)
        if (key in PROMOTE_REAL or kw.get("env") or set(kw) - {"env", "cwd"}
                or os.path.exists(os.path.join(self.repo.dir, "bin", "agent-release.sh"))):
            return self.repo.run("agent-promote.sh", *args, **kw)
        return self.promote_in_process(args, kw)

    def promote_in_process(self, args, kw):
        """agent_promote.main with this repo's own plugin modules: what it imports (agent_conf, agent_nightly,
        agent_state, agent_checks) is loaded from this test's plugin copy, never from another test's folder,
        and the process's modules and sys.path are put back afterwards (as the watch tests do)."""
        mine = lambda k: k.startswith("agent_") and "__inproc_" not in k
        saved = {k: sys.modules.pop(k) for k in [k for k in sys.modules if mine(k)]}
        before_path = list(sys.path)
        sys.path.insert(0, self.repo.plugin_bin)
        try:
            return self.repo.run_py("agent_promote", *args, **kw)
        finally:
            sys.path[:] = before_path
            for k in [k for k in sys.modules if mine(k)]:
                sys.modules.pop(k, None)
            sys.modules.update(saved)

    # test-slim: check and checks gate/gather are Python (agent_checks.py): run in this process with the roots
    # and clock agent-file.sh hands over; the tests named in REAL_SHELL keep the real command line.
    def af(self, *args, **kw):
        cmd = None
        if args[:1] == ("check",):
            cmd, rest = "check", args[1:]
        elif args[:2] in (("checks", "gate"), ("checks", "gather")):
            cmd, rest = args[1], args[2:]
        env = kw.get("env") or {}
        key = "%s.%s" % (type(self).__name__, self._testMethodName)
        if cmd is None or key in REAL_SHELL or env or set(kw) - {"cwd"}:
            return self.repo.run("agent-file.sh", *args, **kw)
        merged = self.repo._env(env)
        cwd = kw.get("cwd") or self.repo.cwd
        start = os.path.realpath(merged.get("CLAUDE_PROJECT_DIR") or cwd)
        roots = self.__dict__.setdefault("_roots", {})          # the main folder and top of a folder stay as they are
        if start not in roots:
            lst = subprocess.run(["git", "-C", start, "worktree", "list", "--porcelain"], capture_output=True,
                                 text=True).stdout.splitlines()
            top = subprocess.run(["git", "-C", start, "rev-parse", "--show-toplevel"], capture_output=True,
                                 text=True).stdout.strip() or start
            roots[start] = (([l.split(" ", 1)[1] for l in lst if l.startswith("worktree ")] or [start])[0], top)
        root, top = roots[start]
        now = merged.get("AGENT_FAKE_NOW") or time.strftime("%Y-%m-%d %H:%M")
        tcr.TestGate.share_level_runs(self)
        return self.repo.run_py("agent_checks", "agent_checks.py", root, top, now, cmd, *rest, env=env, cwd=cwd)

    def git(self, *args, cwd=None):
        return subprocess.run(["git", "-C", cwd or self.repo.dir] + list(args), check=True, capture_output=True,
                              text=True).stdout.strip()

    def put(self, rel, body, cwd=None):
        full = os.path.join(cwd or self.repo.dir, rel)
        os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
        with open(full, "w") as fh:
            fh.write(body)

    # test-slim: the set-up below (origin, working branch, one merge commit, "verified") is built once per
    # process and a test gets a copy; the origin path is the one absolute path in it (set again).
    # Rebuilt after a minute, like the seeded template, so no commit in it is older.
    _SNAP = {}

    def setUp(self):
        super().setUp()
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
        self.wb = "ap-main-t"   # section 34: per person; the fixture's git user.name is t
        self.origin = os.path.join(self.repo.base, "origin.git")
        snap = self._SNAP.get("dir")
        if snap and time.time() - self._SNAP["made"] < 60 and not os.environ.get("AGENT_TEST_NO_TEMPLATE"):
            shutil.rmtree(self.repo.dir)
            shutil.copytree(os.path.join(snap, "project"), self.repo.dir, symlinks=True)
            shutil.copytree(os.path.join(snap, "origin.git"), self.origin, symlinks=True)
            shutil.copy2(os.path.join(snap, "agent-owner-order.sh"),
                         os.path.join(self.repo.plugin_bin, "agent-owner-order.sh"))
            self.git("remote", "set-url", "origin", self.origin)
            self.tip = self._SNAP["tip"]
            return
        self.git("branch", "-M", "main")
        subprocess.run(["git", "init", "-q", "--bare", self.origin], check=True, capture_output=True)
        self.git("remote", "add", "origin", self.origin)
        self.git("push", "-q", "-u", "origin", "main")
        self.git("switch", "-q", "-c", self.wb)                 # section 29: the main checkout is on it
        self.git("config", "--local", "auto-pipeline.workingbranch", self.wb)   # stored by init (section 37 F10)
        self.commit_wb({"src/a.py": "x = 2\n"}, "Merge feat-a (W8)")
        self.verified(True)
        if not os.environ.get("AGENT_TEST_NO_TEMPLATE"):
            if self._SNAP.get("dir"):
                shutil.rmtree(self._SNAP["dir"], ignore_errors=True)
            snap = tempfile.mkdtemp(prefix="promote_fixture_")
            atexit.register(shutil.rmtree, snap, True)
            shutil.copytree(self.repo.dir, os.path.join(snap, "project"), symlinks=True)
            shutil.copytree(self.origin, os.path.join(snap, "origin.git"), symlinks=True)
            shutil.copy2(os.path.join(self.repo.plugin_bin, "agent-owner-order.sh"), snap)
            self._SNAP.update(dir=snap, made=time.time(), tip=self.tip)

    def commit_wb(self, files, msg):
        for rel, body in files.items():
            self.put(rel, body)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg)
        self.git("push", "-q", "-u", "origin", self.wb)
        self.tip = self.git("rev-parse", self.wb)

    def verified(self, ok):
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\necho %s\nexit %d\n"
                                   % ("'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-11-26 08:40'" if ok
                                      else "'not found'", 0 if ok else 1))

    def green(self, commit=None, result="green"):
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir")
        with open(os.path.join(gd, "agent_nightly.json"), "w") as fh:
            json.dump({"started": "2026-11-25 15:00", "commit": commit or self.tip, "finished": "2026-11-25 15:20",
                       "result": result, "failed": []}, fh)

    def release_stub(self):
        log = os.path.join(self.repo.base, "release.log")
        self.put("bin/agent-release.sh", "#!/usr/bin/env bash\nprintf '%%s\\n' \"$@\" > %s\n" % log)
        os.chmod(os.path.join(self.repo.dir, "bin", "agent-release.sh"), 0o755)   # executable in the commit
        self.commit_wb({}, "release build")
        return log

    # test-slim: `todo add --target production` (the owner's words verified and stored) is real the first time per
    # process for a given shape; the next run in the very same start state (empty todo file, no stored words, the
    # same verifier stub, the same arguments but the task name) replays what the first one wrote: the todo line
    # and the stored words, with the minute of now. The tests of todo add itself call the real command.
    _ADD = {}

    def todo_add_production(self, task, quote, means):
        d = self.repo.dir
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir")
        todo, words = os.path.join(d, "agent_todo.txt"), os.path.join(gd, "agent_owner_words.json")
        with open(os.path.join(self.repo.plugin_bin, "agent-owner-order.sh")) as fh:
            stub = fh.read()
        with open(todo) as fh:
            todo_before = fh.read()
        nm = lambda text: text.replace(task, "\0TASK\0")
        fresh = todo_before == "" and not os.path.exists(words) and self.git("status", "--short") == ""
        key = (nm(quote), nm(means), stub, os.environ.get("AGENT_TEST_NO_TEMPLATE"))
        now = time.strftime("%Y-%m-%d %H:%M")
        rec = self._ADD.get(key)
        if rec and task not in (rec["todo"] + rec["words"]).replace("\0TASK\0", "").replace("\0NOW\0", "") \
                and fresh:
            with open(todo, "w") as fh:
                fh.write(rec["todo"].replace("\0TASK\0", task).replace("\0NOW\0", now))
            with open(words, "w") as fh:
                fh.write(rec["words"].replace("\0TASK\0", task).replace("\0NOW\0", now))
            return subprocess.CompletedProcess([], 0, rec["stdout"].replace("\0TASK\0", task), "")
        r = self.repo.run("agent-file.sh", "todo", "add", task, "small", "publish " + task, "10",
                          "--target", "production", "--owner-quote", quote, "--means", means)
        if r.returncode == 0 and fresh and key not in self._ADD:
            with open(todo) as fh:
                todo_after = fh.read()
            with open(words) as fh:
                words_after = fh.read()
            import re
            m = re.search(r"opened (\d{4}-\d\d-\d\d \d\d:\d\d)", todo_after)
            if m and todo_after.count(m.group(1)) == 1 and words_after.count(m.group(1)) <= 1 and r.stderr == "" \
                    and self.git("status", "--short").split() == ["M", "agent_todo.txt"]:
                self._ADD[key] = {"todo": nm(todo_after).replace(m.group(1), "\0NOW\0"),
                                  "words": nm(words_after).replace(m.group(1), "\0NOW\0"),
                                  "stdout": nm(r.stdout)}
        return r

    def ready_direct(self, task, branch, quote=None):
        """Section 44 F1: dispatch stores the owner's words with the target; the main manager's reviewer passed."""
        import time as _t
        sys.path.insert(0, HERE)
        import test_agent_checks as _tcr
        quote = quote or "%s can go live straight after done" % task          # approval-design: his own words
        r = self.todo_add_production(task, quote, "publish %s to production" % task)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        _tcr.main_launched(self.repo.dir, task)                      # G8: within the task instance (now)
        self.git("fetch", "-q", "origin")
        sha = self.git("rev-parse", "origin/" + branch)
        for block in ("PR REVIEW", "DIFF SCAN", "BUILD", "RELATED TESTS", "MODULE TESTS", "GUARD TESTS",
                      "CORE REVIEW", "EXAMPLES TEST"):
            r = self.af("check", task, block, "pass", "--by", task + " Reviewer",
                              "--evidence", "red %s: 1 failed" % sha if block == "EXAMPLES TEST" else OKF, "--commit", sha)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def promote(self, *extra):
        return self.pr("--owner-quote", "yes ship it to production",
                             "--means", "publish the working branch to production", *extra)


class TestApprovalReusePromote(PromoteCase):
    """approval-verify A3/A4: a quote verified for one action is not taken for another."""

    def test_the_same_quote_for_another_means_is_refused_and_the_same_means_is_not(self):
        self.green()
        self.assertEqual(self.promote().returncode, 0)
        self.assertEqual(self.promote().returncode, 0, "the same quote, task and means again")
        r = self.pr("--owner-quote", "yes ship it to production", "--means", "something else entirely")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("refused: this owner prompt (typed 2026-11-26 08:40) was already used for promote on - "
                      "(means: publish the working branch to production)", r.stdout)

    def test_the_first_use_goes_on(self):
        self.green()
        self.assertEqual(self.promote().returncode, 0)

    LINE = "2. Skip DATA CHECK for t? Recommendation: yes"

    def canon_stub(self):
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\n"
            "echo 'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-11-26 08:40'\n"
            "echo 'prompt: p1'\necho 'canonical: %s'\n" % self.LINE)

    def test_approval_tail_two_texts_of_one_line_are_one_key_in_either_order(self):
        # approval-tail: publish reads canonical: like prompt:, so the bare question and the whole line are one key
        for first, second in (("2. Skip DATA CHECK for t?", self.LINE), (self.LINE, "2. Skip DATA CHECK for t?")):
            with self.subTest(first=first):
                self.canon_stub()
                self.green()
                r = self.pr("--owner-quote", "ok", "--question", first, "--means", "publish the working branch to production")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                r = self.pr("--owner-quote", "ok", "--question", second, "--means", "something else entirely")
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn("was already used for promote", r.stdout)
                gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir")
                os.remove(os.path.join(gd, "agent_owner_claims.json"))


class TestPromote(PromoteCase):

    def test_green_and_verified_goes_to_production(self):
        self.green()
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)
        self.assertEqual(self.git("rev-parse", "main"), self.tip, "the local production ref follows")
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "HEAD"), self.wb, "the checkout stays on it")
        self.assertIn("promote: main -> %s (Merge feat-a (W8))" % self.tip[:7], r.stdout.splitlines())
        self.assertIn("release: no release build in this repo", r.stdout.splitlines())

    def test_the_release_build_runs_right_after(self):
        log = self.release_stub()
        self.green()
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(log) as fh:
            self.assertEqual(fh.read().split(), ["--push"])
        self.assertIn("release: ran bin/agent-release.sh --push", r.stdout.splitlines())

    def test_not_verified_is_refused(self):
        self.green()
        self.verified(False)
        r = self.promote()
        self.assertEqual(r.returncode, 1)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_not_green_is_refused(self):
        for st in (dict(result="red"), dict(commit="0" * 40)):
            with self.subTest(st=st):
                self.green(**st)
                r = self.promote()
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_production_must_be_an_ancestor(self):
        self.green()
        self.git("switch", "-q", "-c", "hot", "main")
        self.put("hotfix.txt", "x\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "a fix on production not merged back")
        self.git("push", "-q", "origin", "hot:main")
        self.git("switch", "-q", self.wb)
        r = self.promote()
        # release-sync-rerun (owner rule): the sync merges production in cleanly; the publish asks --release-ok, which
        # accepts clean merges of production since the green run, and publishes in the same call
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("sync: main merged into", r.stdout)
        self.git("fetch", "-q", "origin")
        self.assertEqual(self.git("rev-parse", "origin/main"), self.git("rev-parse", self.wb))

    def test_production_not_merged_back_with_a_code_conflict_waits(self):
        self.green()
        self.git("switch", "-q", "-c", "hot", "main")
        self.put("src/a.py", "x = 3\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "a fix on production in the file the working branch changed too")
        self.git("push", "-q", "origin", "hot:main")
        self.git("switch", "-q", self.wb)
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("sync waits", r.stdout)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.git("rev-parse", self.wb))

    def test_production_branch_from_the_repo_file(self):
        self.git("push", "-q", "origin", "main:refs/heads/prod")
        self.put("agent_repo.conf", "production_branch=prod\n")
        self.green()
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git("rev-parse", "origin/prod"), self.tip)


class TestDirectToProduction(PromoteCase):
    """Section 30 (a, c, e): a request that says publish or merge to main: the task branch goes straight into
    production through a short-lived worktree; the main checkout stays on the working branch; production is
    merged back into the working branch at once."""

    def task_branch(self, files, name="feat-p"):
        self.git("switch", "-q", "-c", name, "main")
        for rel, body in files.items():
            self.put(rel, body)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "work on " + name)
        self.git("push", "-q", "-u", "origin", name)
        self.git("switch", "-q", self.wb)
        return name

    def worktree_paths(self):
        return [l.split()[1] for l in self.git("worktree", "list", "--porcelain").splitlines()
                if l.startswith("worktree ")]

    def direct(self, branch, *extra):
        self.ready_direct("feat-p", branch)                          # section 44 F1: words come from the task
        return self.pr("--task", "feat-p", "--branch", branch, *extra)

    def test_straight_into_production_then_merged_back(self):
        b = self.task_branch({"src/total.py": "t = 1\n"})
        before_wt = self.worktree_paths()
        r = self.direct(b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.git("fetch", "-q", "origin")
        self.assertIn("Merge feat-p (W8)", self.git("log", "-1", "--format=%s", "origin/main"))
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "HEAD"), self.wb, "the checkout never switched")
        self.assertEqual(self.worktree_paths(), before_wt, "the short-lived worktree is gone")
        self.assertEqual(subprocess.run(["git", "-C", self.repo.dir, "merge-base", "--is-ancestor", "origin/main",
                                         self.wb]).returncode, 0, "production merged back into the working branch")
        lines = r.stdout.splitlines()
        self.assertTrue(any(l.startswith("promote: feat-p -> main (") for l in lines), lines)
        self.assertIn("merged back: main -> %s" % self.wb, lines)

    def test_the_release_build_runs_after_a_direct_merge(self):
        log = self.release_stub()
        self.git("push", "-q", "origin", "%s:main" % self.wb)        # production has the build too
        b = self.task_branch({"src/total.py": "t = 1\n"})
        r = self.direct(b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(log) as fh:
            self.assertEqual(fh.read().split(), ["--push"])

    # promote-auto-bump (requirements/approval-scope.md rule 8): the plugin repo's version is bumped by promote itself
    def plugin_repo(self, version="1.2.3"):
        """Production and the working branch have the release build and plugin.json; origin/release is at version."""
        log = os.path.join(self.repo.base, "release.log")
        self.put("bin/agent-release.sh", "#!/usr/bin/env bash\ngrep -o '\"version\": *\"[0-9.]*\"' "
                 ".claude-plugin/plugin.json > %s\n" % log)
        os.chmod(os.path.join(self.repo.dir, "bin", "agent-release.sh"), 0o755)
        self.put(".claude-plugin/plugin.json", '{\n  "name": "x",\n  "version": "%s"\n}\n' % version)
        self.commit_wb({}, "plugin")
        self.git("push", "-q", "origin", "%s:main" % self.wb)
        self.git("push", "-q", "origin", "%s:release" % self.wb)
        self.git("branch", "-f", "main", self.wb)                    # task branches start from production
        return log

    def prod_version(self):
        self.git("fetch", "-q", "origin")
        return json.loads(self.git("show", "origin/main:.claude-plugin/plugin.json"))["version"]

    def test_plugin_repo_branch_not_raised_is_bumped_then_released_and_merged_back(self):
        log = self.plugin_repo()
        b = self.task_branch({"src/total.py": "t = 1\n"})
        r = self.direct(b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("promote: bumped version 1.2.3 -> 1.2.4", r.stdout.splitlines())
        self.assertEqual(self.prod_version(), "1.2.4")
        self.assertIn("Release 1.2.4: version bump only", self.git("log", "-1", "--format=%s", "origin/main"))
        with open(log) as fh:
            self.assertIn("1.2.4", fh.read())
        self.assertIn("merged back: main -> %s" % self.wb, r.stdout.splitlines())
        self.assertEqual(subprocess.run(["git", "-C", self.repo.dir, "merge-base", "--is-ancestor", "origin/main",
                                         self.wb]).returncode, 0)

    def bumped_shape(self, old, want):
        self.plugin_repo(old)
        b = self.task_branch({"src/total.py": "t = 1\n"})
        r = self.direct(b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("promote: bumped version %s -> %s" % (old, want), r.stdout.splitlines())
        self.assertEqual(self.prod_version(), want)

    def test_bump_handles_x_y(self):
        self.bumped_shape("1.2", "1.3")

    def test_bump_handles_x_y_z_w(self):
        self.bumped_shape("1.2.3.4", "1.2.3.5")

    def test_bump_that_gives_invalid_json_is_refused_before_the_push(self):
        self.plugin_repo()
        # a trailing comma: the merged plugin.json is not JSON
        b = self.task_branch({".claude-plugin/plugin.json": '{\n  "name": "x",\n  "version": "1.2.3",\n}\n'})
        before = self.git("rev-parse", "origin/main")
        r = self.direct(b)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("refused: no readable top-level version", r.stdout)
        self.assertEqual(self.git("rev-parse", "origin/main"), before)

    def test_bump_that_gives_the_wrong_version_is_refused_before_the_push(self):
        self.plugin_repo()
        # a nested "version" comes first: the regex bumps it, the top-level version stays
        b = self.task_branch({".claude-plugin/plugin.json":
                              '{\n  "deps": {"version": "1.2.3"},\n  "version": "1.2.3"\n}\n'})
        before = self.git("rev-parse", "origin/main")
        r = self.direct(b)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("refused: the version bump gives 1.2.3, not 1.2.4", r.stdout)
        self.assertEqual(self.git("rev-parse", "origin/main"), before)

    def test_nested_higher_version_before_the_top_level_does_not_skip_the_bump(self):
        self.plugin_repo()
        b = self.task_branch({".claude-plugin/plugin.json":
                              '{\n  "deps": {"version": "9.9.9"},\n  "version": "1.2.3"\n}\n'})
        before = self.git("rev-parse", "origin/main")
        r = self.direct(b)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)       # refused: the regex bump hits the nested key
        self.assertIn("refused: the version bump gives 1.2.3, not 1.2.4", r.stdout)
        self.assertEqual(self.git("rev-parse", "origin/main"), before)

    def test_unreadable_top_level_version_is_refused_before_the_push(self):
        self.plugin_repo()
        b = self.task_branch({".claude-plugin/plugin.json": '{\n  "name": "x"\n}\n'})
        before = self.git("rev-parse", "origin/main")
        r = self.direct(b)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("refused: no readable top-level version", r.stdout)
        self.assertEqual(self.git("rev-parse", "origin/main"), before)

    def test_plugin_repo_branch_already_raised_is_not_bumped(self):
        self.plugin_repo()
        b = self.task_branch({".claude-plugin/plugin.json": '{\n  "name": "x",\n  "version": "1.3.0"\n}\n'})
        r = self.direct(b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("bumped version", r.stdout)
        self.assertEqual(self.prod_version(), "1.3.0")

    def test_repo_without_release_build_is_not_bumped(self):
        self.put(".claude-plugin/plugin.json", '{"version": "1.2.3"}\n')
        self.commit_wb({}, "plugin only")
        self.git("push", "-q", "origin", "%s:main" % self.wb)
        b = self.task_branch({"src/total.py": "t = 1\n"})
        r = self.direct(b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("bumped version", r.stdout)
        self.assertEqual(self.prod_version(), "1.2.3")

    def test_not_verified_is_refused_and_nothing_moves(self):
        # section 44 F1: the words are verified when the target is set; unverified -> no production task at all
        self.verified(False)
        b = self.task_branch({"src/total.py": "t = 1\n"})
        before = self.git("rev-parse", "origin/main")
        r = self.repo.run("agent-file.sh", "todo", "add", "feat-p", "small", "x", "10", "--target", "production",
                          "--owner-quote", "feat-p can go live after done", "--means", "publish feat-p to production")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(self.repo.run("agent-promote.sh", "--task", "feat-p", "--branch", b).returncode, 1)
        self.assertEqual(self.git("rev-parse", "origin/main"), before)

    def test_a_conflict_is_refused_and_cleaned_up(self):
        self.git("switch", "-q", "-c", "c1", "main")
        self.put("src/a.py", "conflict one\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "c1")
        self.git("push", "-q", "origin", "c1:main")
        self.git("switch", "-q", self.wb)
        b = self.task_branch({"src/a.py": "conflict two\n"}, name="feat-c")
        b = "feat-c"
        before = self.git("rev-parse", "origin/main")
        before_wt = self.worktree_paths()
        self.ready_direct("feat-c", b)
        r = self.pr("--task", "feat-c", "--branch", b)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.git("fetch", "-q", "origin")
        self.assertEqual(self.git("rev-parse", "origin/main"), before)
        self.assertEqual(self.worktree_paths(), before_wt)


class TestPublishBump(PromoteCase):
    """promote-full-bump: the full publish in the plugin repo bumps the patch version like --task does."""

    def plugin_wb(self, version="1.2.3", release="1.2.3"):
        """The working branch has the release build and plugin.json at version; origin/release is at release."""
        log = os.path.join(self.repo.base, "release.log")
        self.put("bin/agent-release.sh", "#!/usr/bin/env bash\ngrep -o '\"version\": *\"[0-9.]*\"' "
                 ".claude-plugin/plugin.json > %s\n" % log)
        os.chmod(os.path.join(self.repo.dir, "bin", "agent-release.sh"), 0o755)
        self.put(".claude-plugin/plugin.json", '{\n  "name": "x",\n  "version": "%s"\n}\n' % release)
        self.commit_wb({}, "plugin")
        self.git("push", "-q", "origin", "%s:release" % self.wb)
        if version != release:
            self.put(".claude-plugin/plugin.json", '{\n  "name": "x",\n  "version": "%s"\n}\n' % version)
            self.commit_wb({}, "raise")
        self.green()
        return log

    def version_of(self, ref):
        return json.loads(self.git("show", "%s:.claude-plugin/plugin.json" % ref))["version"]

    def test_tip_not_above_release_is_bumped_on_both_branches_then_released(self):
        log = self.plugin_wb()
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("promote: bumped version 1.2.3 -> 1.2.4", r.stdout.splitlines())
        self.git("fetch", "-q", "origin")
        bump = self.git("rev-parse", "origin/main")
        self.assertNotEqual(bump, self.tip)
        self.assertEqual(self.git("log", "-1", "--format=%s", bump), "Release 1.2.4: version bump only")
        self.assertEqual(self.git("rev-parse", "origin/" + self.wb), bump)
        self.assertEqual(self.git("rev-parse", self.wb), bump)
        self.assertEqual(self.version_of("origin/main"), "1.2.4")
        with open(log) as fh:
            self.assertIn("1.2.4", fh.read())

    def test_tip_already_above_release_is_not_bumped(self):
        self.plugin_wb(version="1.3.0", release="1.2.3")
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("bumped version", r.stdout)
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)
        self.assertEqual(self.version_of("origin/main"), "1.3.0")

    def test_repo_without_release_build_is_not_bumped(self):
        self.put(".claude-plugin/plugin.json", '{"version": "1.2.3"}\n')
        self.commit_wb({}, "plugin only")
        self.green()
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("bumped version", r.stdout)
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_failed_bump_is_refused_and_nothing_is_pushed(self):
        self.plugin_wb()
        self.put(".claude-plugin/plugin.json", '{"name": "x"}\n')
        self.commit_wb({}, "no version")
        self.green()
        before = self.git("rev-parse", "origin/main")
        r = self.promote()
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("refused: no readable top-level version", r.stdout)
        self.assertEqual(self.git("rev-parse", "origin/main"), before)
        self.assertEqual(self.git("rev-parse", "origin/" + self.wb), self.tip)


class TestSync(PromoteCase):
    """Section 34: production is merged into the working branch at the start of a batch and before a publish."""

    def production_moves(self):
        self.git("switch", "-q", "-c", "other", "main")
        self.put("other.txt", "someone else published\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "another person's publish")
        self.git("push", "-q", "origin", "other:main")
        self.git("switch", "-q", self.wb)

    def test_sync_merges_production_in_and_pushes(self):
        self.production_moves()
        r = self.pr("--sync")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.splitlines()[0].startswith("sync: main merged into %s (" % self.wb), r.stdout)
        self.git("fetch", "-q", "origin")
        self.assertEqual(subprocess.run(["git", "-C", self.repo.dir, "merge-base", "--is-ancestor", "origin/main",
                                         "origin/" + self.wb]).returncode, 0)
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "HEAD"), self.wb)

    def test_sync_when_already_in(self):
        r = self.pr("--sync")
        self.assertEqual(r.stdout.strip(), "sync: %s already has main" % self.wb)

    def test_sync_waits_on_a_dirty_checkout(self):
        self.production_changes("src/a.py", "x = 3\n")     # the merge changes the file that is dirty
        self.put("src/a.py", "half done\n")
        r = self.pr("--sync")
        self.assertTrue(r.stdout.strip().startswith("sync waits: "), r.stdout)
        with open(os.path.join(self.repo.dir, "src", "a.py")) as fh:
            self.assertEqual(fh.read(), "half done\n")

    def production_changes(self, rel, body):
        self.git("switch", "-q", "-c", "other-" + rel.replace("/", "-"), "main")
        self.put(rel, body)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "another person's publish")
        self.git("push", "-q", "origin", "HEAD:main")
        self.git("switch", "-q", self.wb)

    def test_sync_merges_when_the_dirty_path_is_not_in_the_merge(self):
        self.production_moves()                               # changes other.txt only
        self.put("src/a.py", "half done\n")                   # a tracked edit the merge does not touch
        r = self.pr("--sync")
        self.assertTrue(r.stdout.startswith("sync: main merged into %s (" % self.wb), r.stdout)
        with open(os.path.join(self.repo.dir, "src", "a.py")) as fh:
            self.assertEqual(fh.read(), "half done\n")        # git kept it
        self.git("fetch", "-q", "origin")
        self.assertEqual(self.git("rev-parse", "origin/" + self.wb), self.git("rev-parse", "HEAD"))

    def test_sync_waits_naming_a_dirty_path_the_merge_changes(self):
        self.production_changes("src/a.py", "x = 3\n")
        self.put("src/a.py", "half done\n")
        r = self.pr("--sync")
        self.assertTrue(r.stdout.startswith("sync waits: "), r.stdout)
        self.assertIn("src/a.py", r.stdout)
        with open(os.path.join(self.repo.dir, "src", "a.py")) as fh:
            self.assertEqual(fh.read(), "half done\n")

    def test_the_publish_refusal_names_the_remote_branch_and_the_sync_command(self):
        self.production_changes("src/a.py", "x = 3\n")
        self.put("src/a.py", "half done\n")
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("refused: origin/main is not in %s: run agent-promote.sh --sync" % self.wb, r.stdout)
        self.assertIn("src/a.py", r.stdout)                    # the sync's reason is on the same line
        self.assertNotIn("merge production back", r.stdout)

    def test_a_publish_syncs_first(self):
        self.production_moves()
        self.green()                                   # green on the old tip: after the sync it is not the tip
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout)     # release-sync-rerun: the clean merge needs no new run
        self.assertIn("sync: main merged into %s" % self.wb, r.stdout)


class TestG4PublishWords(PromoteCase):
    def test_words_without_a_means_are_refused(self):
        # approval-design (section 53 A3): the main manager writes what it read from his words
        r = self.repo.run("agent-file.sh", "todo", "add", "p", "small", "x", "10", "--target", "production",
                          "--owner-quote", "p can go straight to production after done")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("--means", r.stdout + r.stderr)
        self.assertNotIn("type exactly", r.stdout + r.stderr)

    def test_stored_words_end_with_their_task(self):
        r = self.repo.run("agent-file.sh", "todo", "add", "p", "small", "x", "10", "--target", "production",
                          "--owner-quote", "p can go straight to production after done", "--means", "publish p to production")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.repo.run("agent-file.sh", "todo", "done", "p", "--work", "5", "--type", "script", "--lane", "fast")
        with open(os.path.join(self.repo.dir, "agent_todo.txt"), "a") as fh:        # by hand, the same name
            fh.write("p | small | x | est 10m | opened 2026-11-25 10:00 | target production\n")
        self.git("switch", "-q", "-c", "p", "origin/main")
        self.put("p.txt", "p\n")
        self.git("add", "p.txt")                                  # the hand line stays local
        self.git("commit", "-q", "-m", "p")
        self.git("push", "-q", "-u", "origin", "p")
        self.git("switch", "-q", self.wb)
        r = self.pr("--task", "p", "--branch", "p")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("no owner words stored for p", r.stdout + r.stderr)


ROOT = os.path.dirname(HERE)


BIN = os.path.join(ROOT, "bin")


def read(*parts):
    with open(os.path.join(ROOT, *parts)) as fh:
        return fh.read()


def minute(delta_s=0):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() + delta_s))


class TestF1DirectPath(PromoteCase):
    def branch_from_main(self, name):
        self.git("switch", "-q", "-c", name, "origin/main")
        self.put("src/total.py", "t = 1\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "work on " + name)
        self.git("push", "-q", "-u", "origin", name)
        self.git("switch", "-q", self.wb)
        return name

    def test_a_quote_at_promote_is_refused(self):
        b = self.branch_from_main("feat-q")
        r = self.pr("--task", b, "--branch", b, "--owner-quote", "please fix the footer typo")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("the owner's words come from the task (todo add --target production --owner-quote), "
                      "not from promote", r.stdout + r.stderr)

    def test_not_a_production_task_is_refused(self):
        b = self.branch_from_main("feat-w")
        self.repo.run("agent-file.sh", "todo", "add", b, "small", "x", "10")
        before = self.git("rev-parse", "origin/main")
        r = self.pr("--task", b, "--branch", b)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("%s is not a production task (todo add --target production)" % b, r.stdout + r.stderr)
        self.git("fetch", "-q", "origin")
        self.assertEqual(self.git("rev-parse", "origin/main"), before)

    def test_target_production_needs_verified_words(self):
        r = self.repo.run("agent-file.sh", "todo", "add", "feat-v", "small", "x", "10", "--target", "production")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.verified(False)
        r = self.repo.run("agent-file.sh", "todo", "add", "feat-v", "small", "x", "10", "--target", "production",
                          "--owner-quote", "feat-v can go live after done", "--means", "publish feat-v to production")
        self.assertEqual(r.returncode, 1, r.stdout)
        with open(os.path.join(self.repo.dir, "agent_todo.txt")) as fh:
            self.assertNotIn("feat-v", fh.read())

    def test_no_stored_words_is_refused(self):
        b = self.branch_from_main("feat-s")
        with open(os.path.join(self.repo.dir, "agent_todo.txt"), "a") as fh:
            fh.write("%s | small | x | est 10m | opened %s | target production\n" % (b, minute(-600)))
        r = self.pr("--task", b, "--branch", b)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("no owner words stored for %s" % b, r.stdout + r.stderr)

    def test_the_gate_runs_first(self):
        b = self.branch_from_main("feat-g")
        r = self.repo.run("agent-file.sh", "todo", "add", b, "small", "x", "10", "--target", "production",
                          "--owner-quote", "%s can go live after done" % b, "--means", "publish %s to production" % b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        before = self.git("rev-parse", "origin/main")
        r = self.pr("--task", b, "--branch", b)     # no reviewer, no check lines
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("GATE REFUSED", r.stdout)
        self.git("fetch", "-q", "origin")
        self.assertEqual(self.git("rev-parse", "origin/main"), before)

    def test_the_stored_words(self):
        b = self.branch_from_main("feat-k")
        self.ready_direct(b, b)
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir")
        with open(os.path.join(gd, "agent_owner_words.json")) as fh:
            rec = json.load(fh)[b]["publish"]
        self.assertEqual(rec["quote"], "%s can go live straight after done" % b)
        self.assertEqual(rec["means"], "publish %s to production" % b)
        r = self.pr("--task", b, "--branch", b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # approval-design (section 53 A8): promote prints the stored pair
        self.assertIn('OWNER WORDS publish: "%s can go live straight after done" (typed 2026-11-26 08:40) read as: '
                      'publish %s to production' % (b, b), r.stdout.splitlines())

    def test_promote_with_a_stored_quote_needs_no_transcript(self):
        # transcript-retention: Claude Code deleted the chat (cleanupPeriodDays); the stored record is enough
        b = self.branch_from_main("feat-r")
        self.ready_direct(b, b)
        self.verified(False)                 # any re-read of the transcript would now refuse
        r = self.pr("--task", b, "--branch", b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_an_old_record_without_means_is_refused(self):
        b = self.branch_from_main("feat-o")
        self.ready_direct(b, b)
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir")
        with open(os.path.join(gd, "agent_owner_words.json"), "w") as fh:
            json.dump({b: {"quote": "yes, publish %s to production" % b, "time": "2026-11-25 10:00", "verified": True}}, fh)
        before = self.git("rev-parse", "origin/main")
        r = self.pr("--task", b, "--branch", b)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("no owner words stored for %s" % b, r.stdout + r.stderr)
        self.git("fetch", "-q", "origin")
        self.assertEqual(self.git("rev-parse", "origin/main"), before)

    def test_a_stored_yes_that_came_through_the_removed_relay_is_refused(self):
        b = self.branch_from_main("feat-l")
        self.ready_direct(b, b)
        path = os.path.join(self.git("rev-parse", "--path-format=absolute", "--git-common-dir"), "agent_owner_words.json")
        with open(path) as fh:
            data = json.load(fh)
        data[b]["publish"]["relayed_by_leader"] = "/bot/chat/s1.jsonl"
        with open(path, "w") as fh:
            json.dump(data, fh)
        with open(path) as fh:
            stored = fh.read()
        before = self.git("rev-parse", "origin/main")
        r = self.pr("--task", b, "--branch", b)
        self.assertEqual(r.returncode, 1, r.stdout)
        out = r.stdout.splitlines()
        self.assertIn('OWNER WORDS publish: "%s can go live straight after done" (typed 2026-11-26 08:40) read as: publish '
                      '%s to production | relayed by Leader: /bot/chat/s1.jsonl' % (b, b), out)
        self.assertTrue(any(l.startswith("refused:") and "todo target %s production --owner-quote" % b in l for l in out),
                        r.stdout)
        self.assertNotIn("GATE REFUSED", r.stdout)
        self.git("fetch", "-q", "origin")
        self.assertEqual(self.git("rev-parse", "origin/main"), before)
        with open(path) as fh:
            self.assertEqual(fh.read(), stored)
        r = self.af("todo", "target", b, "production", "--owner-quote", "yes put %s live now please" % b,
                    "--means", "publish %s to production" % b)          # his new yes replaces the record
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.pr("--task", b, "--branch", b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_means_and_question_at_promote_task_are_refused(self):
        b = self.branch_from_main("feat-m")
        for extra in (("--means", "publish it"), ("--question", "1. publish? A. yes")):
            with self.subTest(extra=extra):
                r = self.pr("--task", b, "--branch", b, *extra)
                self.assertNotEqual(r.returncode, 0, r.stdout)


class TestF7AgentFilesNeverBlock(PromoteCase):
    def test_sync_with_a_modified_agent_todo(self):
        self.assertIn("agent_todo.txt", self.git("ls-files"))
        self.git("switch", "-q", "-c", "other", "main")
        self.put("other.txt", "someone else published\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "another person's publish")
        self.git("push", "-q", "origin", "other:main")
        self.git("switch", "-q", self.wb)
        with open(os.path.join(self.repo.dir, "agent_todo.txt"), "a") as fh:
            fh.write("x | small | x | est 5m\n")                             # " M agent_todo.txt"
        r = self.pr("--sync")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.splitlines()[0].startswith("sync: main merged into %s (" % self.wb), r.stdout)


class TestF8PushTheCheckedSha(PromoteCase):
    def test_a_tip_moved_after_the_check_is_not_pushed(self):
        self.green()
        checked = self.tip
        site = tempfile.mkdtemp(prefix="f8_")
        self.addCleanup(subprocess.run, ["rm", "-rf", site])
        with open(os.path.join(site, "sitecustomize.py"), "w") as fh:
            fh.write("import os, subprocess, sys\n"
                     "sys.path.insert(0, os.environ['F8_BIN'])\n"
                     "import agent_nightly\n"
                     "_ok = agent_nightly.release_ok\n"
                     "def _moved(cwd, *a, **k):\n"
                     "    rc = _ok(cwd, *a, **k)\n"
                     "    subprocess.run(['git', '-C', os.environ['F8_REPO'], 'commit', '-q', '--allow-empty', '-m',\n"
                     "                    'moved after the check'], check=True)\n"
                     "    return rc\n"
                     "agent_nightly.release_ok = _moved\n")
        r = self.pr("--owner-quote", "yes ship it to production",
                          "--means", "publish the working branch to production",
                          env={"PYTHONPATH": site, "F8_BIN": os.path.join(self.repo.plugin, "bin"),
                               "F8_REPO": self.repo.dir})
        self.git("fetch", "-q", "origin")
        self.assertEqual(self.git("rev-parse", "origin/main"), checked, r.stdout + r.stderr)


class TestF9ReleaseFromThePublishedCommit(PromoteCase):
    def test_the_release_runs_at_the_published_commit_outside_the_checkout(self):
        log = os.path.join(self.repo.base, "where.log")
        self.put("bin/agent-release.sh", "#!/usr/bin/env bash\n{ pwd -P; git rev-parse HEAD; } > %s\n" % log)
        os.chmod(os.path.join(self.repo.dir, "bin", "agent-release.sh"), 0o755)
        self.commit_wb({}, "release build")
        self.green()
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(log) as fh:
            where, head = fh.read().split()
        self.assertEqual(head, self.tip)
        self.assertNotEqual(where, os.path.realpath(self.repo.dir))


class TestF12OnlyItsOwnMerge(PromoteCase):
    def test_a_merge_in_progress_is_left_alone(self):
        self.git("switch", "-q", "-c", "side", "main")
        self.put("src/a.py", "side\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "side")
        self.git("switch", "-q", "-c", "other", "main")              # production moves: sync has work to do
        self.put("other.txt", "someone else published\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "another person's publish")
        self.git("push", "-q", "origin", "other:main")
        self.git("switch", "-q", self.wb)
        subprocess.run(["git", "-C", self.repo.dir, "merge", "side"], capture_output=True)   # conflicts: in progress
        gd = self.git("rev-parse", "--git-dir")
        merge_head = os.path.join(self.repo.dir, gd, "MERGE_HEAD") if not os.path.isabs(gd) else os.path.join(gd, "MERGE_HEAD")
        self.assertTrue(os.path.exists(merge_head))
        r = self.pr("--sync")
        self.assertIn("a merge is in progress in", r.stdout)
        self.assertIn("(not started by this run)", r.stdout)
        self.assertTrue(os.path.exists(merge_head), "someone else's merge was aborted")


class TestF14StaleWorktrees(PromoteCase):
    def test_a_dead_runs_worktree_is_pruned(self):
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir")
        stale = os.path.join(gd, "agent_promote_wt_999999")
        self.git("worktree", "add", "-q", "--detach", stale, "main")
        self.pr("--sync")
        self.assertFalse(os.path.exists(stale))


class TestF13OneProductionBranch(unittest.TestCase):
    def test_a_master_repo(self):
        d = tempfile.mkdtemp(prefix="f13_")
        self.addCleanup(subprocess.run, ["rm", "-rf", d])
        g = lambda *a: subprocess.run(["git", "-C", d] + list(a), check=True, capture_output=True, text=True).stdout
        g("init", "-q", "-b", "master")
        g("config", "user.email", "t@t")
        g("config", "user.name", "t")
        g("commit", "-q", "--allow-empty", "-m", "base")
        g("switch", "-q", "-c", "ap-main-t")
        sys.path.insert(0, BIN)
        import agent_conf
        self.assertEqual(agent_conf.production_branch(d), "master")


class TestW1PromoteSeesTheTasksLines(PromoteCase):
    """Found by the walk: the deputy's and reviewer's lines live in the task's worktree, not in the main repo."""

    def test_lines_in_the_task_worktree_pass_the_direct_gate(self):
        import time as _t
        self.git("fetch", "-q", "origin")
        wt = os.path.join(self.repo.base, "wt_p1")
        self.git("worktree", "add", "-q", "-b", "p1", wt, "origin/main")
        with open(os.path.join(wt, "fix.txt"), "w") as fh:
            fh.write("fix\n")
        subprocess.run(["git", "-C", wt, "add", "-A"], check=True)
        subprocess.run(["git", "-C", wt, "commit", "-q", "-m", "urgent fix"], check=True)
        subprocess.run(["git", "-C", wt, "push", "-q", "-u", "origin", "p1"], check=True, capture_output=True)
        r = self.repo.run("agent-file.sh", "todo", "add", "p1", "small", "publish p1", "10", "--target", "production",
                          "--owner-quote", "p1 can go live after done", "--means", "publish p1 to production")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(os.path.join(self.repo.dir, "agent_worktree.txt"), "a") as fh:
            fh.write("%s | p1 | final | since %s\n" % (wt, _t.strftime("%Y-%m-%d %H:%M")))
        tcr.main_launched(self.repo.dir, "p1")                       # G8: within the task instance (now)
        head = subprocess.run(["git", "-C", wt, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        for block in ("PR REVIEW", "DIFF SCAN", "BUILD", "RELATED TESTS", "MODULE TESTS", "GUARD TESTS", "CORE REVIEW",
                      "EXAMPLES TEST"):
            r = self.af("check", "p1", block, "pass", "--by", "p1 Review", "--evidence", "red %s: 1 failed" % head if block == "EXAMPLES TEST" else OKF,
                              "--commit", head, cwd=wt)                     # written in the task's worktree
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.pr("--task", "p1", "--branch", "p1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_results_file_for_a_remote_task(self):
        self.assertIn("--results <file>", read("bin", "agent-promote.sh").split("\nset ")[0])
        prod = [l for l in read("skills", "merge", "SKILL.md").splitlines() if "agent-promote.sh --task" in l][0]
        self.assertIn("--results", prod)


class TestA10FastLaneProduction(PromoteCase):
    """A fast-lane deputy works in an Agent worktree that has no agent_worktree.txt line."""

    def test_the_main_managers_gate_brings_the_lines_promote_needs(self):
        self.git("fetch", "-q", "origin")
        wt = os.path.join(self.repo.base, "agent_wt")
        self.git("worktree", "add", "-q", "-b", "u1", wt, "origin/main")
        with open(os.path.join(wt, "fix.txt"), "w") as fh:
            fh.write("urgent\n")
        subprocess.run(["git", "-C", wt, "add", "-A"], check=True)
        subprocess.run(["git", "-C", wt, "commit", "-q", "-m", "urgent fix"], check=True)
        subprocess.run(["git", "-C", wt, "push", "-q", "-u", "origin", "u1"], check=True, capture_output=True)
        r = self.repo.run("agent-file.sh", "todo", "add", "u1", "small", "urgent fix", "10", "--target", "production",
                          "--owner-quote", "the urgent fix can go live after done", "--means", "publish u1 to production")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        head = subprocess.run(["git", "-C", wt, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        for block in ("DIFF SCAN", "BUILD", "RELATED TESTS", "MODULE TESTS", "GUARD TESTS", "EXAMPLES TEST"):
            self.af("check", "u1", block, "pass", "--by", "u1 Deputy", "--evidence", "red %s: 1 failed" % head if block == "EXAMPLES TEST" else OKF,
                          "--commit", head, cwd=wt)                     # the deputy's lines, in its worktree
        tcr.main_launched(self.repo.dir, "u1")
        for block in ("PR REVIEW", "CORE REVIEW"):
            self.af("check", "u1", block, "pass", "--by", "u1 Review", "--evidence", OKF,
                          "--commit", head)                              # the reviewer, from the main checkout
        r = self.af("checks", "gate", "u1", "--dir", wt, "--branch", "u1",
                          "--base", "origin/main")                       # /merge step 4
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.pr("--task", "u1", "--branch", "u1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_the_demo_has_the_third_walk(self):
        self.assertIn("walk 3: an urgent small production task", read("tests", "check_blocks_demo.sh"))


class TestG10PublishWords(PromoteCase):
    """approval-design (section 53): the tool reads no meaning. It verifies his words and stores them with what the
    main manager read; whether "publish it next week" is a yes now is the main manager's reading (the R8 cases)."""

    def add(self, words, *extra):
        return self.repo.run("agent-file.sh", "todo", "add", "p", "small", "x", "10", "--target", "production",
                             "--owner-quote", words, *extra)

    def test_no_means_is_refused_whatever_the_words(self):
        for words in ("2. need to publish direct after done", "这个功能做完直接发布到正式环境", "fix the total and publish it"):
            with self.subTest(words=words):
                r = self.add(words)
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn("--means", r.stdout + r.stderr)

    def test_natural_words_with_the_means_are_stored(self):
        for words in ("2. need to publish direct after done", "这个功能做完直接发布到正式环境", "after done direct merge"):
            with self.subTest(words=words):
                r = self.add(words, "--means", "publish p to production")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.repo.run("agent-file.sh", "todo", "drop", "p", "next word")

    def test_the_sentence_helpers_are_gone(self):
        for name in ("publish_sentence", "skip_sentence", "approval_key"):
            with self.subTest(name=name):
                self.assertNotIn("def %s(" % name, read("bin", "agent_conf.py"))


class TestApprovalPublish(PromoteCase):
    """Section 53 A3, A8: the working branch publish takes --means and prints the pair."""

    def test_no_means_is_refused_and_nothing_moves(self):
        self.green()
        r = self.pr("--owner-quote", "yes ship it to production")
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertIn("--means", r.stdout + r.stderr)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_the_pair_is_printed(self):
        self.green()
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('OWNER WORDS publish %s: "yes ship it to production" (typed 2026-11-26 08:40) read as: '
                      'publish the working branch to production' % self.wb, r.stdout.splitlines())

    def test_a_short_answer_goes_to_verify_with_its_question(self):
        log = os.path.join(self.repo.base, "verify.log")
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\nprintf '%%s\\n' \"$@\" > %s\n"
                                   "echo 'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-11-26 08:40'\n"
                                   "echo 'canonical: 1. Publish the working branch now? A. yes B. wait'\n" % log)
        self.green()
        q = "1. Publish the working branch now? A. yes B. wait"
        r = self.pr("--owner-quote", "1A", "--question", q,
                          "--means", "publish the working branch to production")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(log) as fh:
            args = fh.read().split("\n")
        self.assertEqual(args[args.index("--question") + 1], q)
        self.assertIn('| question: "%s"' % q, r.stdout)

    def test_owner_order_multi_no_question_shows_the_item_text(self):
        """"2. ok" with no --question: verify finds item 2; the OWNER WORDS line shows its text."""
        item = "2. Publish the working branch now? A. yes B. wait"
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\n"
                                   "echo 'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-11-26 08:40'\n"
                                   "echo 'prompt: p9'\necho 'canonical: %s'\necho 'item: 2'\n" % item)
        self.green()
        r = self.pr("--owner-quote", "2. ok", "--means", "publish the working branch to production")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('| question: "%s"' % item, r.stdout)


class TestPublishRecord(PromoteCase):
    """FIX ORDER 1 R4 (TELL cdacc0c5): the words that moved production stay on record in agent_state.txt."""

    def state(self):
        path = os.path.join(self.repo.dir, "agent_state.txt")
        return open(path, encoding="utf-8").read() if os.path.exists(path) else ""

    def test_r4_the_working_branch_publish_is_stored(self):
        self.green()
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        want = ('OWNER WORDS publish %s -> main %s: "yes ship it to production" (typed 2026-11-26 08:40) read as: '
                'publish the working branch to production | ' % (self.wb, self.tip[:7]))
        self.assertTrue(any(l.startswith(want) for l in self.state().splitlines()), self.state())

    def test_r4_a_refused_publish_stores_nothing(self):
        self.green(result="red")
        self.assertEqual(self.promote().returncode, 1)
        self.assertNotIn("OWNER WORDS", self.state())

    def test_r4_a_direct_publish_is_stored_too(self):
        # the task's own record ends at todo done; this line stays
        b = TestF1DirectPath.branch_from_main(self, "feat-r")
        self.ready_direct(b, b)
        r = self.pr("--task", b, "--branch", b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.git("fetch", "-q", "origin")
        sha = self.git("rev-parse", "origin/main")[:7]
        want = 'OWNER WORDS publish %s -> main %s: "%s can go live straight after done" (typed 2026-11-26 08:40) ' \
               'read as: publish %s to production | ' % (b, sha, b, b)
        self.assertTrue(any(l.startswith(want) for l in self.state().splitlines()), self.state())

    def test_r3_a_relayed_publish_is_verified_in_the_sender_repo(self):
        log = os.path.join(self.repo.base, "verify.log")
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\nprintf '%%s\\n' \"$@\" > %s\n"
                                   "echo 'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-11-26 08:40'\n" % log)
        sys.path.insert(0, HERE)
        import test_agent_checks as _tcr
        sender = _tcr.sender_repo(self.repo.base)          # FIX ORDER 2 S3: a repo with a main manager lock
        self.green()
        r = self.promote("--relayed-from", sender)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(log) as fh:
            args = fh.read().split("\n")
        self.assertEqual(args[args.index("--repo") + 1], sender)
        self.assertIn("| relayed from %s" % sender, r.stdout)


class TestS4GateSaysIt(PromoteCase):
    """FIX ORDER 2 S4: after todo target, a branch that still carries working-branch commits is refused by the gate
    with the same line promote prints."""

    def test_s4_the_gate_refuses_a_branch_cut_from_the_working_branch(self):
        self.git("switch", "-q", "-c", "feat-l", self.wb)
        self.put("src/footer.py", "f = 2\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "fix the footer")
        self.git("push", "-q", "-u", "origin", "feat-l")
        self.git("switch", "-q", self.wb)
        self.ready_direct("feat-l", "feat-l")
        wt = os.path.join(self.repo.base, "wt-feat-l")
        self.git("worktree", "add", "-q", wt, "feat-l")
        r = self.af("checks", "gate", "feat-l", "--dir", wt, "--branch", "feat-l", "--base", "origin/main")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("feat-l carries commits of %s that are not in main" % self.wb, r.stdout)
        self.assertNotIn("GATE PASS", r.stdout)

    def test_s4_a_branch_from_production_still_passes(self):
        b = TestF1DirectPath.branch_from_main(self, "feat-n")
        self.ready_direct(b, b)
        wt = os.path.join(self.repo.base, "wt-feat-n")
        self.git("worktree", "add", "-q", wt, b)
        r = self.af("checks", "gate", b, "--dir", wt, "--branch", b, "--base", "origin/main")
        self.assertNotIn("carries commits of", r.stdout)


class TestT5NothingToPublish(PromoteCase):
    """TELL 60aacfae T5: a branch with no commit of its own on top of production publishes nothing, so the gate and
    promote refuse it (a cherry-pick that failed silently must not look published)."""

    def empty_branch(self, name):
        self.git("fetch", "-q", "origin")
        self.git("branch", "-q", name, "origin/main")
        self.git("push", "-q", "-u", "origin", name)
        return name

    def state(self):
        path = os.path.join(self.repo.dir, "agent_state.txt")
        return open(path, encoding="utf-8").read() if os.path.exists(path) else ""

    def test_t5_promote_refuses_and_stores_nothing(self):
        b = self.empty_branch("feat-e")
        self.ready_direct(b, b)
        before = self.git("rev-parse", "origin/main")
        r = self.pr("--task", b, "--branch", b)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("nothing to publish: feat-e has no commit on top of main", r.stdout + r.stderr)
        self.assertNotIn("promote: feat-e -> main", r.stdout)
        self.assertNotIn("OWNER WORDS publish feat-e ->", self.state())
        self.git("fetch", "-q", "origin")
        self.assertEqual(self.git("rev-parse", "origin/main"), before)

    def test_t5_the_gate_refuses_it_too(self):
        b = self.empty_branch("feat-f")
        self.ready_direct(b, b)
        wt = os.path.join(self.repo.base, "wt-feat-f")
        self.git("worktree", "add", "-q", wt, b)
        r = self.af("checks", "gate", b, "--dir", wt, "--branch", b, "--base", "origin/main")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("nothing to publish: feat-f has no commit on top of", r.stdout)
        self.assertNotIn("GATE PASS", r.stdout)


class TestG15Gather(PromoteCase):
    def test_a_missing_worktree_is_named(self):
        self.git("fetch", "-q", "origin")
        self.git("switch", "-q", "-c", "g1", "origin/main")
        self.put("g.txt", "g\n")
        self.git("add", "g.txt")
        self.git("commit", "-q", "-m", "g1")
        self.git("push", "-q", "-u", "origin", "g1")
        self.git("switch", "-q", self.wb)
        self.ready_direct("g1", "g1")
        with open(os.path.join(self.repo.dir, "agent_worktree.txt"), "a") as fh:
            fh.write("/no/such/folder | g1 | final | since 2026-11-25 19:00\n")
        r = self.pr("--task", "g1", "--branch", "g1")
        self.assertIn("gather: skipped /no/such/folder: missing", r.stdout)


class TestP1P2P3P6Promote(PromoteCase):
    def task_from(self, base, name="feat-p", body="t = 1\n"):
        self.git("switch", "-q", "-c", name, base)
        self.put("src/total.py", body)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "work on " + name)
        self.git("push", "-q", "-u", "origin", name)
        self.git("switch", "-q", self.wb)
        return name

    def direct(self, branch):
        self.ready_direct(branch, branch)                            # section 44 F1
        return self.pr("--task", branch, "--branch", branch)

    def test_p1_the_release_runs_on_a_production_commit(self):
        # like agent-release.sh: it refuses a commit that is not on the local production branch
        log = os.path.join(self.repo.base, "release.log")
        self.put("bin/agent-release.sh", "#!/usr/bin/env bash\ngit merge-base --is-ancestor HEAD refs/heads/main "
                 "|| { echo 'not on main: release only from main'; exit 1; }\necho ok > %s\n" % log)
        os.chmod(os.path.join(self.repo.dir, "bin", "agent-release.sh"), 0o755)
        self.commit_wb({}, "release build")
        self.git("push", "-q", "origin", "%s:main" % self.wb)
        b = self.task_from("origin/main")
        r = self.direct(b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(log), r.stdout)

    def test_p2_unpublished_working_branch_commits_are_refused(self):
        b = self.task_from(self.wb, name="feat-u")        # branched from the working branch by mistake
        before = self.git("rev-parse", "origin/main")
        r = self.direct(b)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("feat-u carries commits of %s that are not in main: branch it from main" % self.wb, r.stdout)
        self.git("fetch", "-q", "origin")
        self.assertEqual(self.git("rev-parse", "origin/main"), before)

    def test_p2_the_urgent_deputy_starts_from_production(self):
        for f in (read("agents", "fast-lane-deputy.md"), read("skills", "dispatch", "SKILL.md")):
            self.assertIn("git switch -c <branch> origin/<production branch>", f)

    def test_p3_local_production_only_fast_forwards(self):
        self.git("switch", "-q", "main")
        self.put("stuck.txt", "a merge that never got pushed\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "local only")
        stuck = self.git("rev-parse", "HEAD")
        self.git("switch", "-q", self.wb)
        self.green()
        r = self.promote()
        self.assertEqual(subprocess.run(["git", "-C", self.repo.dir, "merge-base", "--is-ancestor", stuck, "main"]
                                        ).returncode, 0, "local main never moves backward")
        self.assertIn("local main not moved: not a fast-forward", r.stdout)

    def test_p6_another_promote_worktree_stays(self):
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir")
        other = os.path.join(gd, "agent_promote_wt")
        self.git("worktree", "add", "-q", "--detach", other, "main")
        b = self.task_from("origin/main")
        r = self.direct(b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.isdir(other), "a promote never removes a worktree it did not make")


class TestG6ReleaseWhileProductionIsCheckedOut(PromoteCase):
    def test_the_release_says_why_it_did_not_run(self):
        log = os.path.join(self.repo.base, "release.log")
        self.put("bin/agent-release.sh", "#!/usr/bin/env bash\necho ran > %s\n" % log)
        os.chmod(os.path.join(self.repo.dir, "bin", "agent-release.sh"), 0o755)
        self.commit_wb({}, "release build")
        self.git("push", "-q", "origin", "%s:main" % self.wb)
        self.git("switch", "-q", "main")                         # not switched yet (section 33)
        self.git("merge", "-q", "--ff-only", "origin/main")
        self.git("switch", "-q", "-c", "feat-r", "origin/main")
        self.put("src/r.py", "r = 1\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "urgent")
        self.git("push", "-q", "-u", "origin", "feat-r")
        self.git("switch", "-q", "main")
        self.ready_direct("feat-r", "feat-r")                        # section 44 F1
        r = self.pr("--task", "feat-r", "--branch", "feat-r")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertFalse(os.path.exists(log))
        self.assertIn("release: not run: local main is checked out in %s; switch that checkout to the working branch "
                      "(section 33 of requirements/check-blocks.md), then run bin/agent-release.sh --push" % os.path.realpath(self.repo.dir),
                      [l.replace(self.repo.dir, os.path.realpath(self.repo.dir)) for l in r.stdout.splitlines()])


class TestReleaseChangedTestsBar(PromoteCase):
    """release-changed-tests-bar: release_full_run=off (default): the publish needs the related tests of what changed
    since the last release, no full run; =on: the nightly bar as before."""

    LINE = "release: no full run (release_full_run=off): %s"

    def setUp(self):
        super().setUp()
        from unittest import mock
        patch = mock.patch.dict(os.environ, {"AGENT_RELEASE_FULL_RUN": "off"})    # the fixtures default to on (scripthelp)
        patch.start()
        self.addCleanup(patch.stop)

    def test_unset_is_off_and_the_fact_wins_over_the_test_default(self):
        import agent_release_bar
        from unittest import mock
        d = self.repo.dir
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AGENT_RELEASE_FULL_RUN", None)
            self.assertFalse(agent_release_bar.full_run_on(d))
            for value, want in (("on", True), ("off", False), ("", False), ("maybe", True)):
                self.put("agent_repo.conf", "version=1\nrelease_full_run=%s\n" % value)
                self.assertEqual(agent_release_bar.full_run_on(d), want, value)
            os.environ["AGENT_RELEASE_FULL_RUN"] = "on"
            self.put("agent_repo.conf", "version=1\nrelease_full_run=off\n")
            self.assertFalse(agent_release_bar.full_run_on(d))

    def review(self, sha=None, verdict="pass", by="reviewer", launch=True):
        """A BATCH REVIEW line; by default a reviewer launched by the main manager for task batch is on record."""
        if launch:
            tcr.main_launched(self.repo.dir, "batch")
        r = self.af("check", "batch", "BATCH REVIEW", verdict, "--by", by, "--evidence", OKF,
                    "--commit", sha or self.tip)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def promote(self, *extra):
        """These cases are about the related run: the BATCH REVIEW of the tip is filed first (TestBatchReview tests it)."""
        self.review()
        return super().promote(*extra)

    def gate_pass(self, task, sha=None):
        r = self.af("check", task, "RELATED TESTS", "pass", "--by", task + " Deputy", "--evidence", OKF,
                    "--commit", sha or self.tip)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def related_stub(self, rc=0):
        """A related_cmd outside the repo that logs its arguments; returns (the log path, the conf text)."""
        log = os.path.join(self.repo.base, "related.log")
        script = os.path.join(self.repo.base, "related.sh")
        with open(script, "w") as fh:
            fh.write("#!/bin/sh\necho \"$@\" >> %s\nexit %d\n" % (log, rc))
        return log, "version=1\nrelated_cmd=sh %s {tests}\n" % script

    def direct_code(self, conf):
        self.commit_wb({"agent_repo.conf": conf}, "conf")
        self.commit_wb({"src/b.py": "b = 1\n", "tests/test_b.py": "import b\n"}, "direct fix")

    def test_off_all_tasks_gated_publishes_without_a_nightly(self):
        self.gate_pass("feat-a")
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(self.LINE % "1 tasks with related tests green", r.stdout.splitlines())
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_off_a_task_whose_related_tests_failed_is_refused(self):
        r = self.af("check", "feat-a", "RELATED TESTS", "fail", "--by", "feat-a Deputy", "--evidence", "1 failed",
                    "--commit", self.tip)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_off_an_untested_direct_code_commit_runs_the_related_tests_once(self):
        log, conf = self.related_stub()
        self.gate_pass("feat-a")
        self.direct_code(conf)
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(self.LINE % "1 tasks with related tests green, 1 direct commits tested", r.stdout.splitlines())
        with open(log) as fh:
            self.assertEqual(len(fh.read().splitlines()), 1)
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_off_a_red_related_run_of_a_direct_commit_refuses(self):
        log, conf = self.related_stub(rc=1)
        self.gate_pass("feat-a")
        self.direct_code(conf)
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("refused", r.stdout)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_off_a_docs_only_direct_commit_runs_nothing(self):
        log, conf = self.related_stub()
        self.gate_pass("feat-a")
        self.commit_wb({"agent_repo.conf": conf}, "conf")
        self.commit_wb({"README.md": "hello\n"}, "docs")
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(self.LINE % "1 tasks with related tests green", r.stdout.splitlines())
        self.assertFalse(os.path.exists(log))

    def test_on_needs_the_nightly_as_before(self):
        self.commit_wb({"agent_repo.conf": "version=1\nrelease_full_run=on\n"}, "conf")
        self.gate_pass("feat-a")
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("the last nightly is not green", r.stdout)
        self.green()
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("release: no full run", r.stdout)

    def test_release_ok_off_says_the_same(self):
        self.gate_pass("feat-a")
        self.git("fetch", "-q", "origin")
        r = self.repo.run("agent-nightly.sh", "--release-ok")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(self.LINE % "1 tasks with related tests green", r.stdout.splitlines())


class TestReleaseChangedTestsBarRound2(TestReleaseChangedTestsBar):
    """Round 2 of the review: merges, the pass at the merged head, the plan's lines, the guard tests, fail closed."""

    test_unset_is_off_and_the_fact_wins_over_the_test_default = None
    test_off_all_tasks_gated_publishes_without_a_nightly = None
    test_off_a_task_whose_related_tests_failed_is_refused = None
    test_off_an_untested_direct_code_commit_runs_the_related_tests_once = None
    test_off_a_red_related_run_of_a_direct_commit_refuses = None
    test_off_a_docs_only_direct_commit_runs_nothing = None
    test_on_needs_the_nightly_as_before = None
    test_release_ok_off_says_the_same = None

    def make_task(self, name, commits=1):
        """A branch off the working branch with code and a test, merged --no-ff as "Merge <name> (W8)".
        Returns (the sha of its first commit, its head)."""
        mod = name.replace("-", "_")
        self.git("switch", "-q", "-c", name, self.wb)
        shas = []
        for i in range(commits):
            self.put("src/%s.py" % mod, "v = %d\n" % i)
            self.put("tests/test_%s.py" % mod, "import %s\n" % mod)
            self.git("add", "-A")
            self.git("commit", "-q", "-m", "work %d" % i)
            shas.append(self.git("rev-parse", "HEAD"))
        self.git("switch", "-q", self.wb)
        self.git("merge", "-q", "--no-ff", name, "-m", "Merge %s (W8)" % name)
        self.git("push", "-q", "origin", self.wb)
        self.tip = self.git("rev-parse", self.wb)
        return shas[0], shas[-1]

    def lines_of(self, log):
        if not os.path.exists(log):
            return []
        with open(log) as fh:
            return fh.read().splitlines()

    def leftovers(self):
        import glob
        import agent_nightly
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir")
        found = glob.glob(os.path.join(gd, "agent_release_wt_*"))
        found += glob.glob(agent_nightly.scratch_path(gd, "agent_release_wt_*"))     # this repo's hash only
        return found, self.git("worktree", "list").count("\n")

    def base_gated(self):
        """The fixture's own task (feat-a) gated at its merge commit, and the stub related_cmd committed."""
        log, conf = self.related_stub()
        self.gate_pass("feat-a")
        self.commit_wb({"agent_repo.conf": conf}, "conf")
        return log

    def test_a_real_w8_merge_with_the_pass_at_the_task_head_runs_nothing(self):
        log = self.base_gated()
        _, head = self.make_task("feat-m")
        self.gate_pass("feat-m", head)
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(self.LINE % "2 tasks with related tests green", r.stdout.splitlines())
        self.assertEqual(self.lines_of(log), [])

    def test_a_pass_at_an_older_sha_of_the_task_runs_the_related_tests_once(self):
        log = self.base_gated()
        first, head = self.make_task("feat-m", commits=2)
        self.gate_pass("feat-m", first)
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.lines_of(log)), 1)

    def test_a_pass_with_no_commit_runs_the_related_tests_once(self):
        log = self.base_gated()
        self.make_task("feat-m")
        with open(os.path.join(self.repo.dir, "agent_state.txt"), "a") as fh:      # a line that names no commit
            fh.write("CHECK feat-m RELATED TESTS: pass | by feat-m Deputy | %s | 2026-11-25 10:00\n" % OKF)
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.lines_of(log)), 1)

    def test_a_merge_of_a_non_production_branch_is_a_direct_commit(self):
        log = self.base_gated()
        self.git("switch", "-q", "-c", "side", self.wb)
        self.put("src/s.py", "s = 1\n")
        self.put("tests/test_s.py", "import s\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "side work")
        self.git("switch", "-q", self.wb)
        self.git("merge", "-q", "--no-ff", "side", "-m", "Merge branch side")
        self.git("push", "-q", "origin", self.wb)
        self.tip = self.git("rev-parse", self.wb)
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(self.LINE % "1 tasks with related tests green, 1 direct commits tested", r.stdout.splitlines())
        self.assertEqual(len(self.lines_of(log)), 1)

    def test_a_sync_merge_of_production_is_no_direct_commit(self):
        log = self.base_gated()
        self.git("switch", "-q", "-c", "hot", "main")
        self.put("hotfix.txt", "x\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "someone else published")
        self.git("push", "-q", "origin", "hot:main")
        self.git("switch", "-q", self.wb)
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("sync: main merged into", r.stdout)
        self.assertEqual(self.lines_of(log), [])

    def test_a_version_bump_commit_that_changes_code_is_a_direct_commit(self):
        log = self.base_gated()
        self.commit_wb({"src/b.py": "b = 1\n", "tests/test_b.py": "import b\n"}, "Release 1.0.1: version bump only")
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.lines_of(log)), 1)

    def test_a_heavy_related_plan_is_refused(self):
        log, conf = self.related_stub()
        self.gate_pass("feat-a")
        self.direct_code(conf + "related_scope=wide\nweight.related=9999 s 9999 MB\n")
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("RELATED TESTS", r.stdout)
        self.assertEqual(self.lines_of(log), [])

    def test_a_heavy_guard_plan_is_refused(self):
        log, conf = self.related_stub()
        self.gate_pass("feat-a")
        self.put("tests/test_guard.py", "x = 1\n")
        self.direct_code(conf + "guard_tests=tests/test_guard.py\nguard_seconds=99999\n")
        self.commit_wb({"PRINCIPLES.md": "a rule\n"}, "rule edit")
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("GUARD TESTS", r.stdout)
        self.assertEqual(self.lines_of(log), [])

    def test_a_plan_with_no_related_line_is_refused(self):
        import agent_release_bar
        self.base_gated()
        self.git("branch", "base1", self.wb)                    # the range is then the asset commit alone
        self.commit_wb({"assets/pic.png": "png\n"}, "asset change")
        self.review()
        ok, line = agent_release_bar.check(self.repo.dir, self.tip, "base1")
        self.assertFalse(ok, line)
        self.assertIn("no RELATED TESTS", line)

    def test_a_direct_rule_file_edit_runs_the_guard_tests_too(self):
        log, conf = self.related_stub()
        self.gate_pass("feat-a")
        self.put("tests/test_guard.py", "x = 1\n")
        self.direct_code(conf + "guard_tests=tests/test_guard.py\n")
        self.commit_wb({"PRINCIPLES.md": "a rule\n"}, "rule edit")
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(any("test_guard" in l for l in self.lines_of(log)), self.lines_of(log))

    def test_a_task_guard_fail_blocks(self):
        self.gate_pass("feat-a")
        r = self.af("check", "feat-a", "GUARD TESTS", "fail", "--by", "feat-a Deputy", "--evidence", "1 failed",
                    "--commit", self.tip)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout)

    def test_no_production_ref_is_refused(self):
        import agent_release_bar
        ok, line = agent_release_bar.check(self.repo.dir, self.tip, "nope")
        self.assertFalse(ok)
        self.assertIn("release not ok", line)

    def test_the_temp_worktree_is_gone_after_a_green_and_a_red_run(self):
        import agent_release_bar
        self.gate_pass("feat-a")
        for rc in (0, 1):
            log, conf = self.related_stub(rc=rc)
            if rc == 0:
                self.commit_wb({"agent_repo.conf": conf}, "conf")    # the stub script is rewritten each time
            self.commit_wb({"src/b%d.py" % rc: "b = 1\n", "tests/test_b%d.py" % rc: "import b%d\n" % rc}, "direct %d" % rc)
            self.git("fetch", "-q", "origin")
            self.review()
            ok, line = agent_release_bar.check(self.repo.dir, self.tip, "main")
            self.assertEqual(ok, rc == 0, line)
            self.assertEqual(self.leftovers(), ([], 0))

    def test_a_misspelt_value_warns_once_and_counts_as_on(self):
        self.gate_pass("feat-a")
        self.commit_wb({"agent_repo.conf": "version=1\nrelease_full_run=onn\n"}, "conf")
        r = self.repo.run("agent-nightly.sh", "--release-ok")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        warns = [l for l in r.stderr.splitlines() if l.startswith("SETTINGS:") and "release_full_run" in l]
        self.assertEqual(len(warns), 1, r.stderr)
        self.assertNotIn("release: no full run", r.stdout)

    # guard-tests-stale-and-walkers: the listed guard files run whole on the release tip, tasks-only releases too

    def guard_release(self, rc=0, guards="tests/test_guard.py", extra="", change=None):
        """A release since base1 (the conf and the guard are already in it): one gated task, or `change` alone."""
        import agent_release_bar
        log, conf = self.related_stub(rc=rc)
        self.gate_pass("feat-a")
        self.commit_wb({"tests/test_guard.py": "x = 1\n",
                        "agent_repo.conf": conf + "guard_tests=%s\n%s" % (guards, extra)}, "conf")
        self.git("branch", "base1", self.wb)
        if change:
            self.commit_wb(change, "docs")
        else:
            _, head = self.make_task("feat-m")
            self.gate_pass("feat-m", head)
        ok, line = agent_release_bar.check(self.repo.dir, self.tip, "base1")
        return ok, line, self.lines_of(log)

    def test_a_tasks_only_release_with_red_guards_is_refused(self):
        ok, line, ran = self.guard_release(rc=1)
        self.assertFalse(ok, line)
        self.assertIn("the guard tests are red", line)
        self.assertEqual(ran, ["tests/test_guard.py"])

    def test_a_tasks_only_release_runs_the_guards_once(self):
        ok, line, ran = self.guard_release()
        self.assertTrue(ok, line)
        self.assertTrue(line.endswith("1 tasks with related tests green, guard tests green"), line)
        self.assertEqual(ran, ["tests/test_guard.py"])

    def test_heavy_guards_are_not_run_and_the_line_says_so(self):
        ok, line, ran = self.guard_release(extra="guard_seconds=99999\n")
        self.assertTrue(ok, line)
        self.assertTrue(line.endswith("; guard tests not run: heavy (guard_seconds=99999)"), line)
        self.assertEqual(ran, [])

    def test_guards_with_no_related_cmd_are_not_run_and_the_line_says_so(self):
        ok, line, ran = self.guard_release(extra="related_cmd=\n")
        self.assertTrue(ok, line)
        self.assertTrue(line.endswith("; guard tests not run: related_cmd is not set"), line)

    def test_a_docs_only_release_runs_no_guard(self):
        ok, line, ran = self.guard_release(change={"README.md": "hello\n"})
        self.assertTrue(ok, line)
        self.assertNotIn("guard", line)
        self.assertEqual(ran, [])

    def test_a_guard_missing_at_the_tip_is_named_and_the_others_run(self):
        ok, line, ran = self.guard_release(guards="tests/test_guard.py,tests/test_gone.py")
        self.assertTrue(ok, line)
        self.assertTrue(line.endswith(", guard tests green; guard files not at the tip, left out: tests/test_gone.py"), line)
        self.assertEqual(ran, ["tests/test_guard.py"])

    def test_on_runs_no_guard_in_the_release_check(self):
        log, conf = self.related_stub()
        self.put("tests/test_guard.py", "x = 1\n")
        self.commit_wb({"agent_repo.conf": conf + "guard_tests=tests/test_guard.py\nrelease_full_run=on\n"}, "conf")
        self.green()
        r = self.repo.run("agent-nightly.sh", "--release-ok")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.lines_of(log), [])

    # release-bar-deps: the related run sees the git-ignored dependency folders of the main checkout

    DEPS = ("node_modules/dep.txt", "apps/x/node_modules/dep.txt")

    def deps_repo(self, script, extra_conf="", ignore="node_modules\n", deps=DEPS):
        """A direct commit whose related_cmd runs SCRIPT; DEPS are git-ignored files of the main checkout."""
        path = os.path.join(self.repo.base, "deps.sh")
        with open(path, "w") as fh:
            fh.write("#!/bin/sh\n" + script)
        self.gate_pass("feat-a")
        self.commit_wb({".gitignore": ignore}, "ignore")
        self.direct_code("version=1\nrelated_cmd=sh %s {tests}\n%s" % (path, extra_conf))
        for rel in deps:
            self.put(rel, "dep\n")

    NEEDS_DEPS = "test -f node_modules/dep.txt && test -f apps/x/node_modules/dep.txt\n"

    def assert_kept_and_clean(self, files=DEPS):
        for rel in files:
            with open(os.path.join(self.repo.dir, rel)) as fh:
                self.assertEqual(fh.read(), "dep\n", rel)
        self.assertEqual(self.leftovers(), ([], 0))

    def test_deps_the_related_run_reaches_the_dependency_folders(self):
        self.deps_repo(self.NEEDS_DEPS)
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)
        self.assert_kept_and_clean()

    def test_deps_a_red_run_keeps_the_main_folders_too(self):
        self.deps_repo(self.NEEDS_DEPS + "echo 'FAIL reached'\nexit 1\n")
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("FAIL reached", r.stdout)
        self.assert_kept_and_clean()

    def test_deps_full_link_files_are_reachable(self):
        self.deps_repo("test -f local.env\n", "full_link_files=local.env gone.env\n", "local.env\n", ("local.env",))
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("gone.env is not in the main checkout", r.stderr)
        self.assert_kept_and_clean(("local.env",))

    def test_deps_a_skipped_link_file_is_named_in_a_red_reason(self):
        self.deps_repo("exit 1\n", "full_link_files=gone.env\n", deps=())
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("gone.env is not in the main checkout", r.stdout)

    def test_deps_no_dependency_folder_is_still_refused(self):
        self.deps_repo(self.NEEDS_DEPS, deps=())
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_deps_linked_only_after_the_plan(self):
        import agent_release_bar
        from unittest import mock
        self.deps_repo(self.NEEDS_DEPS, ignore="node_modules/\n")     # a symlink is not matched by it
        self.git("fetch", "-q", "origin")
        real, seen = subprocess.run, []

        def spy(args, *a, **kw):
            res = real(args, *a, **kw)
            if isinstance(args, list) and any(str(x).endswith("agent_level.py") for x in args):
                wt = args[2]
                seen.append((os.path.lexists(os.path.join(wt, "node_modules")), "node_modules" in res.stdout))
            return res
        with mock.patch.object(agent_release_bar.subprocess, "run", spy):
            got = agent_release_bar.related_run(self.repo.dir, self.tip, "refs/remotes/origin/main")
        self.assertEqual(got, (True, ""))
        self.assertEqual(seen, [(False, False)])

    def test_deps_the_worktree_is_not_under_the_git_folder(self):
        import fnmatch
        import agent_nightly
        seen = os.path.join(self.repo.base, "cwd.txt")
        self.deps_repo("pwd -P > %s\n" % seen, deps=())
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(seen) as fh:
            cwd = fh.read().strip()
        self.assertNotIn("/.git/", cwd)           # jest ignores every such path: a red run would read as green
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir")
        where = os.path.realpath(agent_nightly.scratch_path(gd, "agent_release_wt_*"))
        self.assertTrue(fnmatch.fnmatch(cwd, where), (cwd, where))     # leftovers() looks where the run was
        self.assertEqual(self.leftovers(), ([], 0))

    def test_deps_a_leftover_folder_does_not_block_the_run(self):
        import shutil
        import agent_nightly
        import agent_release_bar
        self.deps_repo("exit 0\n", deps=())
        self.git("fetch", "-q", "origin")
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir")
        old = agent_nightly.scratch_path(gd, "agent_release_wt_%d" % os.getpid())     # a killed run with this pid
        os.makedirs(old, exist_ok=True)
        self.addCleanup(shutil.rmtree, old, True)
        with open(os.path.join(old, "junk"), "w") as fh:
            fh.write("x\n")
        got = agent_release_bar.related_run(self.repo.dir, self.tip, "refs/remotes/origin/main")
        self.assertEqual(got, (True, ""))
        self.assertEqual(self.leftovers(), ([], 0))

    def refused_output(self, script):
        self.deps_repo(script + "exit 1\n", deps=())
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        lines = [l for l in r.stdout.splitlines() if "the related tests are red (exit 1)" in l]
        self.assertEqual(len(lines), 1, r.stdout)
        return lines[0]

    OKS = "echo OK\necho OK\necho OK\n"

    def test_deps_the_refusal_names_an_early_fail_line(self):
        line = self.refused_output("echo 'FAIL src/early.test.ts'\n" + self.OKS)
        self.assertIn("FAIL src/early.test.ts", line)

    def test_deps_colour_codes_and_the_cap(self):
        script = "printf '  \\033[1m\\033[31m\\342\\227\\217 \\033[39msuite name\\033[0m\\n'\n"
        script += "".join("echo \"Cannot find module 'm%d'\"\n" % i for i in range(7))
        line = self.refused_output(script + self.OKS)
        self.assertIn("\u25cf suite name", line)
        self.assertNotIn("\x1b", line)
        self.assertIn("'m3'", line)
        self.assertNotIn("'m4'", line)
        self.assertIn("(+3 more)", line)

    def test_deps_no_known_line_keeps_the_last_three(self):
        line = self.refused_output("echo one\necho two\necho three\necho four\n")
        self.assertIn("two / three / four", line)
        self.assertNotIn("one /", line)

    # release-plan-timeout: the plan run that is too slow or cannot start refuses the release in one line
    def plan_ready(self):
        log = self.base_gated()
        self.commit_wb({"src/b.py": "b = 1\n", "tests/test_b.py": "import b\n"}, "direct fix")
        self.git("fetch", "-q", "origin")
        self.review()
        return log

    def check_with_plan_raising(self, exc):
        """agent_release_bar.check with only the agent_level.py run raising exc(argv)."""
        import subprocess
        from unittest import mock
        import agent_release_bar as bar
        real = subprocess.run

        def spy(args, *a, **kw):
            if isinstance(args, list) and any(str(x).endswith("agent_level.py") for x in args):
                raise exc(args)
            return real(args, *a, **kw)
        with mock.patch.object(bar.subprocess, "run", spy):
            return bar.check(self.repo.dir, self.tip, "main")

    def test_a_timed_out_plan_refuses_and_its_partial_output_is_never_used(self):
        import subprocess
        import agent_release_bar as bar
        log = self.plan_ready()
        for said in (None, "RELATED TESTS: none found | run: -\n"):
            with self.subTest(output=said):
                ok, line = self.check_with_plan_raising(lambda a: subprocess.TimeoutExpired(a, 600, output=said))
                self.assertFalse(ok, line)
                self.assertEqual(line, (
                    "NIGHTLY: release not ok: the test plan of this release took over 600 s; set release_full_run=on in "
                    "agent_repo.conf and run %s/agent-nightly.sh --start, a green full run takes its place (%s)"
                    % (bar.HERE, self.tip[:7])))
                self.assertEqual(self.lines_of(log), [])
                self.assertEqual(self.leftovers(), ([], 0))

    def test_a_plan_that_cannot_start_refuses_in_one_line(self):
        log = self.plan_ready()
        ok, line = self.check_with_plan_raising(lambda a: OSError(35, "Resource temporarily unavailable"))
        self.assertFalse(ok, line)
        self.assertEqual(line, "NIGHTLY: release not ok: the test plan of this release did not run: [Errno 35] Resource "
                               "temporarily unavailable; run the check again (%s)" % self.tip[:7])
        self.assertEqual(self.lines_of(log), [])
        self.assertEqual(self.leftovers(), ([], 0))

    def edit_plugin(self, name, old, new):
        path = os.path.join(self.repo.plugin_bin, name)
        with open(path) as fh:
            text = fh.read()
        self.assertIn(old, text, name)
        with open(path, "w") as fh:
            fh.write(text.replace(old, new, 1))

    def real_slow_plan(self):
        """A direct commit, and in this test's plugin copy a plan run that sleeps past a cut limit."""
        self.plan_ready()
        with open(os.path.join(self.repo.plugin_bin, "agent_release_bar.py")) as fh:
            named = "PLAN_LIMIT_S = 600" in fh.read()
        if named:                                   # the else is the code before this task, for the red run
            self.edit_plugin("agent_release_bar.py", "PLAN_LIMIT_S = 600", "PLAN_LIMIT_S = 2")
        else:
            self.edit_plugin("agent_release_bar.py", "timeout=300", "timeout=2")
        self.edit_plugin("agent_level.py", "def main():\n    try:",
                         "def main():\n    __import__('time').sleep(30)\n    try:")
        self.verified(True)

    def test_a_real_slow_plan_release_ok_says_one_line(self):
        self.real_slow_plan()
        r = self.repo.run("agent-nightly.sh", "--release-ok")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(len(r.stdout.strip().splitlines()), 1, r.stdout)
        self.assertIn("NIGHTLY: release not ok: the test plan of this release took over 2 s", r.stdout)
        self.assertEqual(self.leftovers(), ([], 0))

    def test_a_real_slow_plan_the_publish_is_refused(self):
        self.real_slow_plan()
        before = self.git("rev-parse", "origin/main")
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("NIGHTLY: release not ok", r.stdout)
        self.assertIn("refused:", r.stdout)
        self.assertEqual(self.git("rev-parse", "origin/main"), before)

    def test_a_real_slow_plan_the_skip_words_still_publish(self):
        self.real_slow_plan()
        r = self.promote("--skip-full-run-quote", "skip the full run")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_the_way_out_release_full_run_on_and_a_green_full_run(self):
        self.plan_ready()
        with open(os.path.join(self.repo.dir, "agent_repo.conf"), "a") as fh:
            fh.write("release_full_run=on\n")          # not committed: the BATCH REVIEW of the tip stays valid
        self.green()
        r = self.repo.run("agent-nightly.sh", "--release-ok")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = PromoteCase.promote(self)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)


class TestBatchReview(TestReleaseChangedTestsBar):
    """direct-lane-small: direct commits since the last release need a BATCH REVIEW pass at or after the newest."""

    test_unset_is_off_and_the_fact_wins_over_the_test_default = None
    test_off_all_tasks_gated_publishes_without_a_nightly = None
    test_off_a_task_whose_related_tests_failed_is_refused = None
    test_off_an_untested_direct_code_commit_runs_the_related_tests_once = None
    test_off_a_red_related_run_of_a_direct_commit_refuses = None
    test_off_a_docs_only_direct_commit_runs_nothing = None
    test_on_needs_the_nightly_as_before = None
    test_release_ok_off_says_the_same = None

    promote = PromoteCase.promote

    def setUp(self):
        super().setUp()
        self.repo.auto_batch_review = False       # these cases file their own reviews

    LAUNCH = "; launch it with description `batch Reviewer: BATCH REVIEW`, agent type auto-pipeline:reviewer"

    def test_the_refusal_line_ends_with_the_launch_form(self):
        log, conf = self.related_stub()
        self.gate_pass("feat-a")
        self.direct_code(conf)
        self.git("fetch", "-q", "origin")
        for full_run, extra in (("off", ""), ("on", "release_full_run=on\n")):
            with self.subTest(release_full_run=full_run):
                if extra:
                    self.commit_wb({"agent_repo.conf": conf + extra}, "full run bar")
                    self.git("fetch", "-q", "origin")
                r = self.repo.run("agent-nightly.sh", "--release-ok")
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                lines = [l for l in r.stdout.splitlines() if "BATCH REVIEW" in l]
                self.assertEqual(len(lines), 1, r.stdout)
                self.assertIn("direct commits need a BATCH REVIEW (task batch): no BATCH REVIEW pass (", lines[0])
                self.assertTrue(lines[0].endswith(")" + self.LAUNCH), lines[0])

    def test_direct_commits_with_no_review_are_refused_and_named(self):
        log, conf = self.related_stub()
        self.gate_pass("feat-a")
        self.direct_code(conf)
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("BATCH REVIEW", r.stdout)
        self.assertIn(self.tip[:7], r.stdout)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_a_batch_review_by_the_main_manager_is_refused(self):
        log, conf = self.related_stub()
        self.gate_pass("feat-a")
        self.direct_code(conf)
        for who in ("main", "manager"):
            with self.subTest(by=who):
                self.review(by=who)
                r = self.promote()
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn("the BATCH REVIEW pass is by the main manager", r.stdout)
                self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_a_review_at_the_newest_direct_commit_allows_the_publish(self):
        log, conf = self.related_stub()
        self.gate_pass("feat-a")
        self.direct_code(conf)
        self.review()
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_a_direct_commit_after_the_review_is_refused(self):
        log, conf = self.related_stub()
        self.gate_pass("feat-a")
        self.direct_code(conf)
        self.review()
        self.commit_wb({"src/c.py": "c = 1\n", "tests/test_c.py": "import c\n"}, "direct two")
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("BATCH REVIEW", r.stdout)
        self.assertIn(self.tip[:7], r.stdout)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_a_pass_with_no_launch_record_is_refused(self):
        log, conf = self.related_stub()
        self.gate_pass("feat-a")
        self.direct_code(conf)
        self.review(launch=False)
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("BATCH REVIEW", r.stdout)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_a_pass_by_the_main_manager_is_refused(self):
        log, conf = self.related_stub()
        self.gate_pass("feat-a")
        self.direct_code(conf)
        self.review(by="main")
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("BATCH REVIEW", r.stdout)

    def test_a_fail_newer_than_the_pass_is_refused(self):
        log, conf = self.related_stub()
        self.gate_pass("feat-a")
        self.direct_code(conf)
        self.review()
        self.review(verdict="fail")
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("BATCH REVIEW", r.stdout)

    def test_a_review_at_a_rebased_commit_is_refused(self):
        log, conf = self.related_stub()
        self.gate_pass("feat-a")
        self.direct_code(conf)
        self.review()
        self.git("commit", "-q", "--amend", "-m", "direct fix reworded")
        self.git("push", "-q", "-f", "origin", self.wb)
        self.tip = self.git("rev-parse", self.wb)
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("BATCH REVIEW", r.stdout)

    def test_with_release_full_run_on_direct_commits_still_need_the_review(self):
        log, conf = self.related_stub()
        self.gate_pass("feat-a")
        self.direct_code(conf + "release_full_run=on\n")
        self.git("fetch", "-q", "origin")
        from unittest import mock
        with mock.patch.dict(os.environ, {"AGENT_RELEASE_FULL_RUN": "on"}):
            r = self.repo.run("agent-nightly.sh", "--release-ok")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("BATCH REVIEW", r.stdout)


class TestReleaseBarGitFailure(TestReleaseChangedTestsBarRound2):
    """release-bar-git-failure: a git call that fails or times out never lets a release through."""

    locals().update({n: None for n in dir(TestReleaseChangedTestsBarRound2) if n.startswith("test_")})

    NO_ANSWER = "NIGHTLY: release not ok: git could not %s ("

    def failing(self, match, how="exit", nth=None):
        """Every git command (only the NTH ones when given) for which match(argv) is true fails: exit 128, or it
        hangs and its time limit is cut short. Popen is patched: subprocess.run and Popen both go through it."""
        real, hits = subprocess.Popen, []

        class Fail(real):
            cut = False

            def __init__(self, args, *a, **kw):
                if isinstance(args, list) and args[:1] == ["git"] and match(args):
                    hits.append(args)
                    if nth is None or len(hits) in nth:
                        self.cut = how == "timeout"
                        args = ["sleep", "30"] if self.cut else ["sh", "-c", "echo 'fatal: boom' >&2; exit 128"]
                super().__init__(args, *a, **kw)

            def communicate(self, input=None, timeout=None):
                return super().communicate(input, 0.2 if self.cut and timeout else timeout)
        return mock.patch.object(subprocess, "Popen", Fail)

    def bar(self, match=None, prod="main", how="exit", nth=None):
        import agent_release_bar
        with self.failing(match or (lambda a: False), how, nth):
            return agent_release_bar.check(self.repo.dir, self.tip, prod)

    def release_ok(self, match, how="exit", nth=None):
        """(exit code, output) of agent-nightly.sh --release-ok, run here so that git can be made to fail."""
        import agent_conf
        import agent_nightly
        agent_conf._DEFAULT_BRANCH_MEMO.clear()
        out = io.StringIO()
        with self.failing(match, how, nth), contextlib.redirect_stdout(out):
            rc = agent_nightly.release_ok(self.repo.dir)
        return rc, out.getvalue()

    def assert_refused(self, got, what, *more):
        ok, line = got
        self.assertFalse(ok, line)
        self.assertEqual(len(line.splitlines()), 1, line)
        self.assertTrue(line.startswith(self.NO_ANSWER % what), line)
        for text in more:
            self.assertIn(text, line)

    def untested_direct(self):
        self.commit_wb({"src/z.py": "z = 1\n"}, "untested direct")
        self.git("fetch", "-q", "origin")

    def on_path(self):
        """release_full_run=on, a green full run, an unreviewed direct commit."""
        self.commit_wb({"agent_repo.conf": "version=1\nrelease_full_run=on\n"}, "conf")
        self.commit_wb({"src/b.py": "b = 1\n"}, "direct fix")
        self.green()
        self.git("fetch", "-q", "origin")

    def sync_merge(self):
        self.base_gated()
        self.git("switch", "-q", "-c", "hot", "main")
        self.put("hotfix.txt", "x\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "hot")
        self.git("push", "-q", "origin", "hot:main")
        self.git("switch", "-q", self.wb)
        self.git("fetch", "-q", "origin")
        self.git("merge", "-q", "--no-ff", "origin/main", "-m", "sync")
        self.tip = self.git("rev-parse", "HEAD")

    def test_01_the_log_times_out(self):
        self.untested_direct()
        self.assert_refused(self.bar(lambda a: "log" in a, how="timeout"),
                            "list the commits since the last release", "(it took over 120 s); run the check again")

    def test_02_the_log_exits_128(self):
        self.untested_direct()
        self.assert_refused(self.bar(lambda a: "log" in a), "list the commits since the last release",
                            "(exit 128: fatal: boom); run the check again")

    def test_03_only_the_log_of_the_batch_review_fails(self):
        self.base_gated()
        self.commit_wb({"src/b.py": "b = 1\n", "tests/test_b.py": "import b\n"}, "direct fix")
        self.git("fetch", "-q", "origin")
        self.assert_refused(self.bar(lambda a: "log" in a, nth=[2]), "list the commits since the last release")

    def test_04_full_run_on_the_log_fails(self):
        self.on_path()
        rc, out = self.release_ok(lambda a: "log" in a and "--first-parent" in a)
        self.assertEqual(rc, 1, out)
        self.assertIn(self.NO_ANSWER % "list the commits since the last release", out)

    def test_05_full_run_on_both_reads_of_the_production_branch_fail(self):
        self.on_path()
        rc, out = self.release_ok(lambda a: a[-1].endswith("/main^{commit}"))
        self.assertEqual(rc, 1, out)
        self.assertIn(self.NO_ANSWER % "read the repo", out)

    def test_06_a_local_production_branch_ahead_never_stands_in_for_an_unread_one(self):
        self.untested_direct()
        self.git("update-ref", "refs/heads/main", self.tip)
        self.assert_refused(self.bar(lambda a: a[-1] == "refs/remotes/origin/main^{commit}"), "read the repo")

    def test_07_two_failed_lookups_are_not_an_equal_commit(self):
        log = self.base_gated()
        first, head = self.make_task("feat-m", commits=2)
        self.gate_pass("feat-m", first)
        self.git("fetch", "-q", "origin")
        end = "^{commit}"
        got = self.bar(lambda a: a[-1].endswith(end) and any(s.startswith(a[-1][:-len(end)]) for s in (first, head)))
        self.assert_refused(got, "read the repo")
        self.assertEqual(self.lines_of(log), [])

    def test_08_an_unread_working_branch_is_never_judged_as_head(self):
        self.untested_direct()
        self.git("switch", "-q", "--detach", "main")
        rc, out = self.release_ok(lambda a: a[-1] == "refs/heads/%s^{commit}" % self.wb)
        self.assertEqual(rc, 1, out)
        self.assertIn(self.NO_ANSWER % "read the tip of the working branch", out)

    def test_08b_the_nightly_does_not_start_on_an_unread_working_branch(self):
        import agent_nightly
        self.git("switch", "-q", "--detach", "main")
        out = io.StringIO()
        with mock.patch.object(agent_nightly, "full_cmd", lambda root: "true"), \
                mock.patch.object(agent_nightly, "plan", lambda root: ("local", "")), \
                mock.patch.object(agent_nightly, "wait_room", lambda *a, **kw: (False, "no room")), \
                mock.patch.object(agent_nightly, "wait_idle", lambda me: None), \
                mock.patch.object(agent_nightly.signal, "signal", lambda *a: None), \
                self.failing(lambda a: a[-1] == "refs/heads/%s^{commit}" % self.wb), contextlib.redirect_stdout(out):
            rc = agent_nightly.do_run(self.repo.dir)
        self.assertEqual(rc, 1, out.getvalue())
        self.assertIn("git could not read the tip of the working branch", out.getvalue())
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir")
        self.assertIsNone(agent_nightly.read_status(gd))

    def guard_release(self, listed):
        """A release of one gated task since base1, with the guard files LISTED; returns the log of related_cmd."""
        log, conf = self.related_stub()
        self.gate_pass("feat-a")
        self.commit_wb({"tests/test_guard.py": "x = 1\n", "tests/test_g2.py": "x = 2\n",
                        "agent_repo.conf": conf + "guard_tests=%s\n" % listed}, "conf")
        self.git("branch", "base1", self.wb)
        _, head = self.make_task("feat-m")
        self.gate_pass("feat-m", head)
        return log

    def test_09_an_unread_file_list_of_the_tip_leaves_no_guard_out(self):
        log = self.guard_release("tests/test_guard.py,tests/test_g2.py")
        got = self.bar(lambda a: "cat-file" in a or "ls-tree" in a, prod="base1")
        self.assert_refused(got, "list the files at the tip")
        self.assertEqual(self.lines_of(log), [])

    def test_10_a_timed_out_worktree_add_leaves_nothing(self):
        import time
        import agent_nightly
        self.base_gated()
        self.commit_wb({"src/b.py": "b = 1\n", "tests/test_b.py": "import b\n", ".gitattributes": "*.slow filter=slow\n",
                        "a.slow": "x\n"}, "direct")
        self.review()
        self.git("config", "filter.slow.smudge", "sleep 3; cat")
        self.git("config", "filter.slow.required", "true")
        self.git("fetch", "-q", "origin")
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir")
        self.addCleanup(shutil.rmtree, agent_nightly.scratch_path(gd, "agent_release_wt_%d" % os.getpid()), True)
        real = subprocess.Popen

        class Short(real):
            def communicate(self, input=None, timeout=None):
                add = "worktree" in self.args and "add" in self.args
                return super().communicate(input, 1 if add and timeout else timeout)
        import agent_release_bar
        with mock.patch.object(subprocess, "Popen", Short):
            got = agent_release_bar.check(self.repo.dir, self.tip, "main")
        self.assert_refused(got, "make the worktree to run the tests in", "(it took over 120 s)")
        self.assertEqual(self.leftovers(), ([], 0))
        time.sleep(3.5)                                  # no surviving checkout writes into the folder later
        self.assertEqual(self.leftovers(), ([], 0))

    def test_10b_a_locked_leftover_worktree_is_dropped_too(self):
        import agent_nightly
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir")
        wt = agent_nightly.scratch_path(gd, "agent_release_wt_%d" % os.getpid())     # as a killed add leaves it
        self.addCleanup(shutil.rmtree, wt, True)
        self.git("worktree", "add", "-q", "--detach", wt, self.tip)
        self.git("worktree", "lock", wt)
        agent_nightly.drop_scratch(self.repo.dir, wt)
        self.assertEqual(self.leftovers(), ([], 0))

    def bytes_run(self, script):
        self.deps_repo(script, deps=())
        self.git("fetch", "-q", "origin")
        self.review()
        return self.bar()

    def test_11_a_red_run_that_prints_no_utf8_is_refused(self):
        ok, line = self.bytes_run("printf 'FAIL caf\\351\\n'\nexit 1\n")
        self.assertFalse(ok, line)
        self.assertIn("the related tests are red (exit 1): FAIL ", line)
        self.assertEqual(self.leftovers(), ([], 0))

    def test_12_a_green_run_that_prints_no_utf8_is_ok(self):
        ok, line = self.bytes_run("printf 'caf\\351\\n'\n")
        self.assertTrue(ok, line)
        self.assertEqual(self.leftovers(), ([], 0))

    def test_13_an_unanswered_ancestor_question_is_named(self):
        self.sync_merge()
        for how in ("exit", "timeout"):
            with self.subTest(how):
                self.assert_refused(self.bar(lambda a: "--is-ancestor" in a, how=how), "compare two commits")

    def test_16_an_empty_range_is_ok(self):
        ok, line = self.bar(prod=self.wb)
        self.assertTrue(ok, line)
        self.assertIn("0 tasks with related tests green", line)

    def test_17_a_pass_at_a_commit_that_is_gone_runs_the_related_tests_once(self):
        log = self.base_gated()
        self.make_task("feat-m")
        self.git("fetch", "-q", "origin")
        with open(os.path.join(self.repo.dir, "agent_state.txt"), "a") as fh:
            fh.write("CHECK feat-m RELATED TESTS: pass | by feat-m Deputy | at deadbeefdeadbeef | %s | "
                     "2026-11-25 10:00\n" % OKF)
        ok, line = self.bar()
        self.assertTrue(ok, line)
        self.assertEqual(len(self.lines_of(log)), 1)

    def test_18_no_production_branch_on_origin_uses_the_local_one(self):
        self.base_gated()
        self.git("branch", "base1", self.wb)
        self.commit_wb({"src/b.py": "b = 1\n", "tests/test_b.py": "import b\n"}, "direct fix")
        self.review()
        ok, line = self.bar(prod="base1")
        self.assertTrue(ok, line)
        self.assertIn("1 direct commits tested", line)

    def test_20_a_docs_only_commit_whose_diff_fails_counts_as_direct(self):
        self.base_gated()
        self.commit_wb({"README.md": "hello\n"}, "docs")
        self.git("fetch", "-q", "origin")
        ok, line = self.bar(lambda a: "diff" in a)
        self.assertFalse(ok, line)
        self.assertIn("direct commits need a BATCH REVIEW", line)

    def test_22_a_guard_listed_with_a_dot_slash_is_found(self):
        log = self.guard_release("tests/test_guard.py,./tests/test_g2.py")
        ok, line = self.bar(prod="base1")
        self.assertTrue(ok, line)
        self.assertNotIn("left out", line)
        self.assertIn("test_g2.py", self.lines_of(log)[0])

    def test_23_a_stored_working_branch_that_is_not_there_is_head(self):
        import agent_nightly
        self.git("config", "--local", "auto-pipeline.workingbranch", "gone-branch")
        self.assertEqual(agent_nightly.tip_of(self.repo.dir), self.git("rev-parse", "HEAD"))

    CONFIG_READ = staticmethod(lambda a: "auto-pipeline.workingbranch" in a and "--get" in a)

    def head_on_production(self):
        self.untested_direct()
        self.git("switch", "-q", "--detach", "main")

    def assert_release_refused(self, match, what, how="exit"):
        rc, out = self.release_ok(match, how)
        self.assertEqual(rc, 1, out)
        self.assertIn(self.NO_ANSWER % what, out)

    def test_24_an_unread_stored_working_branch_is_never_judged_as_head(self):
        self.head_on_production()
        for how in ("exit", "timeout"):
            with self.subTest(how):
                self.assert_release_refused(self.CONFIG_READ, "read the tip of the working branch", how)

    def test_25_a_publish_with_one_failed_read_of_the_working_branch_pushes_nothing(self):
        self.repo.auto_batch_review = False
        self.head_on_production()
        before = self.git("ls-remote", "origin", "refs/heads/main")
        for nth in (1, 2):
            with self.subTest(read=nth):
                with self.failing(self.CONFIG_READ, nth=[nth]):
                    r = PromoteCase.promote(self)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertEqual(self.git("ls-remote", "origin", "refs/heads/main"), before)

    def break_ref(self, ref):
        with open(os.path.join(self.repo.dir, ".git", ref), "w"):
            pass

    def test_26_an_empty_ref_file_of_origins_production_branch_is_not_an_absent_branch(self):
        self.untested_direct()
        self.git("update-ref", "refs/heads/main", self.tip)
        self.break_ref("refs/remotes/origin/main")
        self.assert_refused(self.bar(), "read the repo")

    def test_27_an_empty_ref_file_of_the_working_branch_is_not_head(self):
        self.head_on_production()
        self.break_ref("refs/heads/" + self.wb)
        rc, out = self.release_ok(lambda a: False)
        self.assertEqual(rc, 1, out)
        self.assertIn(self.NO_ANSWER % "read the tip of the working branch", out)

    def test_28_an_unread_production_branch_is_no_docs_only_line(self):
        self.commit_wb({"agent_repo.conf": "version=1\nrelease_full_run=on\n"}, "conf")
        self.review()
        self.make_task("feat-m")
        self.git("update-ref", "refs/heads/main", self.tip)
        self.commit_wb({"README.md": "hello\n"}, "docs")
        self.git("fetch", "-q", "origin")
        rc, out = self.release_ok(lambda a: a[-1] == "refs/remotes/origin/main^{commit}", nth=[2])
        self.assertEqual(rc, 1, out)
        self.assertNotIn("docs-only", out)

    def test_29_an_unread_default_branch_is_not_main(self):
        self.untested_direct()
        self.git("push", "-q", "origin", "main:prod")
        self.git("fetch", "-q", "origin")
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/prod")
        self.git("push", "-q", "origin", self.tip + ":main")
        self.git("fetch", "-q", "origin")
        self.assert_release_refused(lambda a: "symbolic-ref" in a and a[-1] == "refs/remotes/origin/HEAD",
                                    "read the repo")

    def test_30_nothing_stored_is_head_and_no_origin_head_is_as_before(self):
        import agent_nightly
        self.gate_pass("feat-a")
        self.git("fetch", "-q", "origin")
        rc, out = self.release_ok(lambda a: False)
        self.assertEqual(rc, 0, out)
        self.git("config", "--local", "--unset", "auto-pipeline.workingbranch")
        self.assertEqual(agent_nightly.tip_of(self.repo.dir), self.git("rev-parse", "HEAD"))
        rc, out = self.release_ok(lambda a: False)
        self.assertEqual(rc, 0, out)
