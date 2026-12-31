"""A green release test run is stored for its tip and production commit and used by the next check
(requirements/release-proof-reuse.md). related_cmd is a script that logs one line per test process it starts."""

import contextlib
import io
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import test_agent_promote as tap  # noqa: E402

RECORD = "agent_release_proof.json"
GUARD = "guard_tests=tests/test_guard.py\n"


class ReleaseProofCase(tap.PromoteCase):
    review = tap.TestReleaseChangedTestsBar.review
    gate_pass = tap.TestReleaseChangedTestsBar.gate_pass
    make_task = tap.TestReleaseChangedTestsBarRound2.make_task
    lines_of = tap.TestReleaseChangedTestsBarRound2.lines_of

    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(os.environ, {"AGENT_RELEASE_FULL_RUN": "off"})
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("AGENT_FAKE_NOW", None)
        import agent_release_bar
        self.bar = agent_release_bar
        base = self.repo.base
        self.log = os.path.join(base, "related.log")
        self.red = os.path.join(base, "red")
        self.hook = os.path.join(base, "hook.sh")
        script = os.path.join(base, "related.sh")
        with open(script, "w") as fh:
            fh.write('#!/bin/sh\necho "$@" >> %s\nif [ -f %s ]; then sh %s; fi\n'
                     'if [ -f %s ] || grep -qs RED README.md; then exit 1; fi\nexit 0\n'
                     % (self.log, self.hook, self.hook, self.red))
        self.conf = "version=1\nrelated_cmd=sh %s {tests}\n" % script
        self.put(os.path.join(self.repo.plugin, ".claude-plugin", "plugin.json"), '{"version": "1.0.0"}\n')

    # ---- helpers

    def commit(self, files, msg="work", review=True):
        self.commit_wb(files, msg)
        if review:
            self.review()

    def release(self, extra="", files=None):
        """The fixture's gated task, then the conf and one direct code commit: the related tests are due."""
        self.gate_pass("feat-a")
        first = {"agent_repo.conf": self.conf + extra, "tests/test_guard.py": "x = 1\n",
                 "tests/test_readme.py": 'open("README.md")\n', "README.md": "hello\n"}
        first.update(files or {})
        self.commit_wb(first, "conf")
        self.commit({"src/b.py": "b = 1\n", "tests/test_b.py": "import b\n"}, "direct fix")

    def guards_release(self, guards="tests/test_guard.py"):
        """One gated task since base1 and the guard files GUARDS: only the guards are due. Returns the task head."""
        self.gate_pass("feat-a")
        self.commit_wb({"tests/test_guard.py": "x = 1\n", "tests/test_g2.py": "x = 2\n",
                        "agent_repo.conf": self.conf + "guard_tests=%s\n" % guards}, "conf")
        self.git("branch", "base1", self.wb)
        _, head = self.make_task("feat-m")
        return head

    def check(self, prod="main"):
        ok, line = self.bar.check(self.repo.dir, self.tip, prod)
        return ok, line

    def green(self, prod="main"):
        ok, line = self.check(prod)
        self.assertTrue(ok, line)
        return line

    def runs(self):
        return len(self.lines_of(self.log))

    def path(self):
        return os.path.join(self.repo.dir, ".git", RECORD)

    def record(self):
        if not os.path.isfile(self.path()):
            return None
        with open(self.path()) as fh:
            return json.load(fh)

    def assert_reused(self, line, tip=None):
        self.assertIn(", tests of %s reused (" % (tip or self.tip)[:7], line)

    def assert_runs_again(self, more=1, prod="main"):
        before = self.runs()
        line = self.green(prod)
        self.assertEqual(self.runs(), before + more, line)
        self.assertNotIn("reused", line)

    def at(self, stamp):
        os.environ["AGENT_FAKE_NOW"] = stamp

    def publish_one_prod_commit(self):
        sha = self.git("commit-tree", "main^{tree}", "-p", "main", "-m", "someone else published")
        self.git("push", "-q", "origin", sha + ":main")


class TestStoredRunUsed(ReleaseProofCase):
    def test_the_same_tip_and_production_starts_no_test_process(self):
        self.release()
        self.green()
        self.assertEqual(self.runs(), 1)
        line = self.green()
        self.assertEqual(self.runs(), 1, line)
        self.assert_reused(line)

    def test_release_ok_then_publish_is_one_test_run_in_all(self):
        self.release()
        self.git("fetch", "-q", "origin")
        r = self.repo.run("agent-nightly.sh", "--release-ok")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("reused", r.stdout)
        self.assertEqual(self.runs(), 1)
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_release_ok_in_a_linked_worktree_serves_the_publish_in_the_main_checkout(self):
        self.release()
        self.git("fetch", "-q", "origin")
        linked = os.path.join(self.repo.base, "linked")
        self.git("worktree", "add", "-q", "--detach", linked, self.tip)
        r = self.repo.run("agent-nightly.sh", "--release-ok", cwd=linked)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.runs(), 1)

    def test_an_uncommitted_edge_line_keeps_the_stored_run_and_a_committed_one_runs_only_the_guards(self):
        self.release(GUARD)
        self.green()
        first, stored = self.runs(), self.tip
        with open(os.path.join(self.repo.dir, "agent_repo.conf"), "a") as fh:
            fh.write("# a note\nedge=empty value\n")
        self.assert_reused(self.green())
        self.assertEqual(self.runs(), first)
        self.commit_wb({}, "edge line")
        self.assert_reused(self.green(), stored)
        self.assertEqual(self.lines_of(self.log)[first:], ["tests/test_guard.py"])

    def test_a_docs_only_commit_runs_only_the_guards_and_the_tests_that_read_it(self):
        self.release(GUARD)
        self.green()
        first, stored, rec = self.runs(), self.tip, self.record()
        self.commit({"README.md": "hello again\n"}, "docs")
        line = self.green()
        self.assert_reused(line, stored)
        self.assertEqual(self.lines_of(self.log)[first:], ["tests/test_readme.py", "tests/test_guard.py"])
        self.assertEqual(self.record(), rec)                 # a reuse never writes

    def test_a_docs_only_commit_that_no_test_reads_is_reused(self):
        self.release()
        self.green()
        stored = self.tip
        self.commit({"docs/note.md": "a note\n"}, "docs")
        self.assert_reused(self.green(), stored)
        self.assertEqual(self.runs(), 1)

    def test_a_record_with_related_tests_serves_a_release_where_only_the_guards_are_due(self):
        head = self.guards_release("tests/test_guard.py,tests/test_g2.py")
        self.gate_pass("feat-m", self.git("rev-parse", "base1"))        # not at the merged head: related due
        self.green("base1")
        first = self.runs()
        self.assertEqual(first, 2)
        self.gate_pass("feat-m", head)
        self.assert_reused(self.green("base1"))
        self.assertEqual(self.runs(), first)


class TestStoredRunNotUsed(ReleaseProofCase):
    def test_a_code_commit_runs(self):
        self.release()
        self.green()
        self.commit({"src/c.py": "c = 1\n", "tests/test_c.py": "import c\n"})
        self.assert_runs_again()

    def test_a_code_commit_and_its_revert_run(self):
        self.release()
        self.green()
        self.commit_wb({"src/c.py": "c = 1\n"}, "work")
        self.git("revert", "--no-edit", "HEAD")
        self.git("push", "-q", "origin", self.wb)
        self.tip = self.git("rev-parse", self.wb)
        self.review()
        self.assert_runs_again()

    def test_production_moved_on_runs(self):
        self.release()
        self.green()
        self.publish_one_prod_commit()
        self.assert_runs_again()

    def test_a_changed_related_cmd_or_an_added_guard_runs(self):
        self.release()
        self.green()
        self.put("agent_repo.conf", self.conf.replace("{tests}", "{tests} -v"))
        self.assert_runs_again()
        self.put("agent_repo.conf", self.conf.replace("{tests}", "{tests} -v") + GUARD)
        self.assert_runs_again(2)

    def test_a_guards_only_record_does_not_serve_related_tests(self):
        head = self.guards_release()
        self.gate_pass("feat-m", head)
        self.green("base1")
        self.assertEqual(self.runs(), 1)
        self.gate_pass("feat-m", self.git("rev-parse", "base1"))
        self.assert_runs_again(2, "base1")

    def test_a_record_older_than_a_day_or_from_the_future_runs(self):
        self.release()
        self.at("2026-11-20 10:00")
        self.green()
        self.at("2026-11-21 11:00")
        self.assert_runs_again()
        self.at("2026-11-20 10:00")
        self.assert_runs_again()

    def test_a_reuse_does_not_renew_the_age(self):
        self.release()
        self.at("2026-11-20 10:00")
        self.green()
        self.at("2026-11-21 06:00")
        self.assert_reused(self.green())
        self.assertEqual(self.record()["finished"], "2026-11-20 10:00")
        self.at("2026-11-21 11:00")
        self.assert_runs_again()

    def test_a_broken_record_runs(self):
        self.release()
        self.green()
        good = self.record()
        no_prod = dict(good)
        del no_prod["prod"]
        bad = {"empty": "", "list": "[]", "cut": json.dumps(good)[:40], "no prod": json.dumps(no_prod),
               "related is text": json.dumps(dict(good, related="true")),
               "guards is text": json.dumps(dict(good, guards="tests/test_guard.py")),
               "guard is a number": json.dumps(dict(good, guards=[1])),
               "tip is an option": json.dumps(dict(good, tip="--all")),
               "empty conf": json.dumps(dict(good, conf="")),
               "no time": json.dumps(dict(good, finished="yesterday"))}
        for name, text in bad.items():
            with self.subTest(name):
                self.put(self.path(), text)
                self.assert_runs_again()

    def test_a_sha_git_does_not_know_runs_and_is_not_refused(self):
        self.release()
        self.green()
        good = self.record()
        for key in ("tip", "prod"):
            with self.subTest(key):
                self.put(self.path(), json.dumps(dict(good, **{key: "a" * 40})))
                self.assert_runs_again()

    def test_a_new_plugin_runs_and_an_unknown_one_stores_nothing(self):
        import agent_update
        self.release()
        self.green()
        with mock.patch.object(agent_update, "installed_version", return_value="9.9.9"):
            self.assert_runs_again()
        with mock.patch.object(agent_update, "installed_version", return_value=None):
            self.assert_runs_again()
            self.assertIsNone(self.record())

    def test_a_tip_reset_to_an_older_commit_runs(self):
        self.release()
        self.commit({"src/c.py": "c = 1\n", "tests/test_c.py": "import c\n"})
        self.green()
        self.git("reset", "-q", "--hard", "HEAD~1")
        self.git("push", "-q", "-f", "origin", self.wb)
        self.tip = self.git("rev-parse", self.wb)
        self.review()
        self.assert_runs_again()

    def test_changed_dependencies_or_link_files_run_and_a_cache_write_does_not(self):
        self.release("full_link_files=local.env,cfg\n", {".gitignore": "node_modules\nlocal.env\ncfg\n"})
        self.put("node_modules/.package-lock.json", "{}\n")
        self.put("local.env", "A=1\n")
        self.put("cfg/x", "1\n")
        self.green()
        self.put("node_modules/.cache/x", "cache\n")
        self.assert_reused(self.green())
        for rel, body in (("node_modules/.package-lock.json", '{"a": 1}\n'), ("local.env", "A=2\n"),
                          ("cfg/x", "longer\n")):
            with self.subTest(rel):
                self.put(rel, body)
                self.assert_runs_again()


class TestStoredRunAndTheRestOfTheCheck(ReleaseProofCase):
    def test_a_related_fail_filed_after_the_run_refuses(self):
        self.release()
        self.green()
        r = self.af("check", "feat-a", "RELATED TESTS", "fail", "--by", "feat-a Deputy", "--evidence", "1 failed",
                    "--commit", self.tip)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        ok, line = self.check()
        self.assertFalse(ok, line)
        self.assertIn("failed at its merge", line)
        self.assertEqual(self.runs(), 1)

    def test_a_failed_batch_review_refuses_before_the_stored_run(self):
        self.release()
        self.green()
        self.review(verdict="fail")
        ok, line = self.check()
        self.assertFalse(ok, line)
        self.assertIn("BATCH REVIEW", line)
        self.assertEqual(self.runs(), 1)

    def test_a_red_run_is_not_stored_and_runs_again(self):
        self.release()
        self.put(self.red, "")
        for count in (1, 2):
            ok, line = self.check()
            self.assertFalse(ok, line)
            self.assertEqual(self.runs(), count)
        self.assertIsNone(self.record())

    def test_a_docs_only_commit_that_turns_a_test_red_refuses(self):
        self.release()
        self.green()
        self.commit({"README.md": "RED\n"}, "docs")
        ok, line = self.check()
        self.assertFalse(ok, line)
        self.assertIn("the related tests are red", line)
        self.assertIsNone(self.record())

    def test_a_small_run_that_cannot_be_planned_falls_back_to_the_whole_run(self):
        self.release()
        self.green()
        self.commit({"README.md": "more\n"}, "docs")
        real = self.bar.planned_cmds

        def refuse_small(wt, ref, *small):
            return ([], "no plan") if any(small) else real(wt, ref)
        with mock.patch.object(self.bar, "planned_cmds", refuse_small):
            line = self.green()
        self.assertNotIn("reused", line)
        self.assertEqual(self.runs(), 2)
        self.assertIn("tests/test_b.py", self.lines_of(self.log)[-1])
        self.assertEqual(self.record()["tip"], self.tip)

    def test_a_plan_with_no_related_line_means_none_due_only_in_the_small_run(self):
        none = "BLOCKS: PR REVIEW\n"
        heavy = none + "NET: RELATED TESTS (heavy, 9999 s, 1 MB): nightly\n"
        for text, small, refused in ((none, True, False), (none, False, True), (heavy, True, True), ("", True, False)):
            with self.subTest(text=text, small=small):
                res = subprocess.CompletedProcess([], 0, text, "")
                with mock.patch.object(self.bar.subprocess, "run", return_value=res):
                    cmds, why = self.bar.planned_cmds(self.repo.dir, "HEAD", small)
                self.assertEqual((cmds, bool(why)), ([], refused), why)

    def test_a_conf_changed_during_the_run_stores_nothing(self):
        self.release()
        self.put(self.hook, "echo related_scope=wide >> %s\n" % os.path.join(self.repo.dir, "agent_repo.conf"))
        self.green()
        self.assertEqual(self.runs(), 1)
        self.assertIsNone(self.record())

    def test_production_moved_during_the_run_is_planned_on_the_first_sha_and_not_stored(self):
        self.release()
        first = self.git("rev-parse", "origin/main")
        self.put(self.hook, "git -C %s update-ref refs/remotes/origin/main %s\n" % (self.repo.dir, self.tip + "~1"))
        with mock.patch.object(self.bar, "planned_cmds", wraps=self.bar.planned_cmds) as planned:
            self.green()
        self.assertEqual(planned.call_args[0][1], first)
        self.assertEqual(self.runs(), 1)
        self.assertIsNone(self.record())

    def test_a_killed_whole_run_leaves_no_record(self):
        self.release()
        self.at("2026-11-20 10:00")
        self.green()
        self.at("2026-11-21 11:00")
        with mock.patch.object(self.bar, "related_run", side_effect=KeyboardInterrupt):
            self.assertRaises(KeyboardInterrupt, self.check)
        self.at("2026-11-20 10:30")
        self.assert_runs_again()

    def test_a_record_that_cannot_be_written_warns_once_and_stays_green(self):
        self.release()
        os.mkdir(self.path())
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.green()
        self.assertEqual(self.runs(), 1)
        self.assertEqual(len(err.getvalue().splitlines()), 1, err.getvalue())
        self.assertIn("not stored", err.getvalue())

    def test_a_git_failure_while_comparing_the_stored_tip_refuses(self):
        self.release()
        self.green()
        stored = self.tip
        self.commit({"README.md": "more\n"}, "docs")
        real = self.bar.git

        def fail(root, *args, **kw):
            if args == ("merge-base", "--is-ancestor", stored, self.tip):
                raise self.bar.GitFailed("git could not compare two commits (test)")
            return real(root, *args, **kw)
        with mock.patch.object(self.bar, "git", fail):
            ok, line = self.check()
        self.assertFalse(ok, line)
        self.assertIn("compare two commits", line)
        self.assertEqual(self.runs(), 1)

    def test_a_changed_managed_conf_of_a_hub_repo_runs(self):
        hub = os.path.join(self.repo.base, "hub")
        managed = os.path.join(hub, "managed", "proj.conf")
        self.put(os.path.join(hub, "agent_repo.conf"), "managed_repos=proj:%s\n" % self.repo.dir)
        self.put(managed, self.conf)
        patch = mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": hub})
        patch.start()
        self.addCleanup(patch.stop)
        if os.path.exists(os.path.join(self.repo.dir, "agent_repo.conf")):
            self.git("rm", "-q", "-f", "agent_repo.conf")
        self.gate_pass("feat-a")
        self.commit({"src/b.py": "b = 1\n", "tests/test_b.py": "import b\n"}, "direct fix")
        self.green()
        self.assert_reused(self.green())
        self.assertEqual(self.runs(), 1)
        self.put(managed, self.conf.replace("{tests}", "{tests} -v"))
        self.assert_runs_again()


if __name__ == "__main__":
    unittest.main()
