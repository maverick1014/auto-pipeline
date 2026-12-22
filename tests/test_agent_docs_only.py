"""docs-only-gate (owner 2026-12-16): a change of documents and agent files needs no test run and no full run."""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
OKF = "ok " + os.path.join(HERE, "test_agent_checks.py")      # evidence that names a test file that exists
if HERE not in sys.path:
    sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
import agent_level  # noqa: E402
import test_agent_nightly as tn  # noqa: E402
import test_agent_promote as tp  # noqa: E402


class TestPathList(unittest.TestCase):
    def test_documents_and_agent_files(self):
        for p in ("README.md", "docs/a/b.html", "guide/x.png", "requirements/x.md", "mock/page.html",
                  "x.rst", "agent_repo.conf", "agent_todo.txt", "agent_state.json", ".gitignore", "LICENSE",
                  "LICENSE-MIT", "NOTICE.txt", "RELEASES.md", "RELEASING.md", "docs/a.png", "src/README.md", "pkg/CHANGELOG.md"):
            self.assertTrue(agent_level.is_docs_only_path(p), p)

    def test_not_documents(self):
        for p in (".claude/settings.json", ".claude/settings.local.json", "hooks/hooks.json", "bin/x.py", "bin/readme.md",
                  "skills/a/SKILL.md", "rules/branches.md", "agents/a.md", "src/a.py", "package.json",
                  "tests/data/x.md", "tests/notes.txt", "notes.txt", "x.conf", ".claude-plugin/plugin.json",
                  "requirements.txt", "requirements-dev.txt", "requirements/base.txt", "CMakeLists.txt", "public/robots.txt",
                  "src/locales/en.txt", "docs/conf.py", "docs/package.json", "mock/server.js", "mock/x.sh", "guide/x.py",
                  "src/agent_tools.json", "tests/fixtures/agent_state.json", "tests/agent_todo.txt", "LICENSE.py",
                  "src/prompts/system.md", "constraints.txt", "src/NOTICE", "dev-requirements.txt", "runtime.txt", "src/a.rst",
                  "PRINCIPLES.md", "GLOSSARY.md", "CLAUDE.md", "AGENTS.md", "sub/AGENTS.md", "docs/agent_repo.conf"):
            self.assertFalse(agent_level.is_docs_only_path(p), p)

    def test_empty_is_not_docs_only(self):
        self.assertFalse(agent_level.docs_only([]))


class TestDiffs(tn.NetCase):
    def commit(self, files):
        self.put(files)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "change")

    def only(self):
        return agent_level.diff_docs_only(self.repo.dir, "origin/main...HEAD")

    def test_a_rename_of_source_into_docs_is_not_docs_only(self):
        self.commit({"src/total.py": "t = 1\n"})
        self.git("push", "-q", "origin", "main")
        os.makedirs(os.path.join(self.repo.dir, "docs"))
        self.git("mv", "src/total.py", "docs/total.md")
        self.git("commit", "-q", "-m", "move")
        self.assertFalse(self.only())

    def test_conf_edge_line_is_docs_only(self):
        self.commit({"agent_repo.conf": self.git("show", "HEAD:agent_repo.conf") + "\nedge=a new edge\n"})
        self.assertTrue(self.only())

    def conf_with(self, extra):
        base = self.git("show", "HEAD:agent_repo.conf") if self.git("ls-tree", "--name-only", "HEAD", "agent_repo.conf") else ""
        base += "" if base.endswith("\n") or not base else "\n"
        self.commit({"agent_repo.conf": base + extra})
        return self.only()

    def test_conf_80ad8225_diff_is_docs_only(self):          # pos-app-next: a full run command and nightly off
        self.assertTrue(self.conf_with(
            "# Full run (CEO order 2026-12-16; owner 12-15: nightly off everywhere except shop-app, full runs on demand allowed)\n"
            "full_cmd = cd app && FULL_SUITE=1 flutter test -j 4\nnightly_auto = off\n"))

    def test_conf_skip_key_is_not_docs_only(self):
        self.assertFalse(self.conf_with("all_skip_ok = tests/test_a.py: slow\n"))

    def test_conf_not_db_paths_is_not_docs_only(self):
        self.assertFalse(self.conf_with("not_db_paths = src/migration/**\n"))

    def test_conf_db_copy_is_not_docs_only(self):            # one key per test: a fresh repo, so no earlier line stays in the diff
        self.assertFalse(self.conf_with("db_copy = PROD_DATABASE_URL\n"))

    def test_conf_db_runbook_is_not_docs_only(self):
        self.assertFalse(self.conf_with("db_runbook = docs/other.md\n"))

    def test_conf_unsafe_keys_are_not_docs_only(self):
        for key in ("production_branch", "prerelease_branch", "ceo_repos", "approval_x", "leader_x", "my_skip_x", "core_paths", "api_paths",
                    "test_run_remote", "full_run_where", "sync_union", "scan_marks", "protect_branches", "deploy_branch",
                    "related_not_run", "ui_standard"):
            self.assertFalse(agent_level.conf_key_safe(key), key)
        for key in ("full_cmd", "related_cmd", "rerun_cmd", "full_setup_cmd", "nightly_auto", "edge", "build_seconds", "weight.x", "group.x"):
            self.assertTrue(agent_level.conf_key_safe(key), key)

    def test_conf_run_key_change_is_noted(self):
        self.commit({"agent_repo.conf": "version=1\nfull_cmd=old run\n"})
        self.git("push", "-q", "origin", "main")
        self.commit({"agent_repo.conf": "version=1\nfull_cmd=new run\ngroup.m=t\nnightly_auto=off\n"})
        self.assertEqual(agent_level.conf_run_key_notes(self.repo.dir, "origin/main...HEAD"),
                         ["NOTE: run key full_cmd changed: old run -> new run", "NOTE: run key group.m changed: (none) -> t"])

    def test_conf_comment_only_is_docs_only(self):
        self.assertTrue(self.conf_with("# just a note\n"))

    def test_conf_removed_unsafe_line_is_not_docs_only(self):
        self.commit({"agent_repo.conf": "version=1\nall_skip_ok=x: y\n"})
        self.git("push", "-q", "origin", "main")
        self.commit({"agent_repo.conf": "version=1\n"})
        self.assertFalse(self.only())

    def test_conf_run_key_is_docs_only(self):                  # a run command is configuration (conf-docs-only)
        self.commit({"agent_repo.conf": "version=1\nfull_cmd=true\nrelated_cmd=python3 -m unittest {modules}\n"})
        self.assertTrue(self.only())


class TestReleaseOk(tn.NetCase):
    script = "agent-nightly.sh"

    def setUp(self):
        super().setUp()
        self.git("config", "--local", "auto-pipeline.workingbranch", "ap-main-t")

    def ok(self, files):
        self.put(files)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "change")
        return self.repo.run("agent-nightly.sh", "--release-ok", timeout=120)

    def test_markdown_only_passes_with_no_full_run(self):
        r = self.ok({"RELEASES.md": "x\n"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("release ok: docs-only change (no full run needed)", r.stdout)

    def test_markdown_agent_conf_and_gitignore_pass(self):
        r = self.ok({"RELEASING.md": "x\n", "agent_repo.conf": self.git("show", "HEAD:agent_repo.conf") + "\nedge=x\n",
                      ".gitignore": "x\n"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("docs-only change", r.stdout)

    def test_claude_settings_is_not_docs(self):
        r = self.ok({"RELEASING.md": "x\n", ".claude/settings.json": "{}\n"})
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertNotIn("docs-only", r.stdout)

    def test_code_is_not_docs(self):
        r = self.ok({"RELEASING.md": "x\n", "bin/x.py": "x = 1\n"})
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertNotIn("docs-only", r.stdout)

    def test_docs_after_a_green_run_of_older_code(self):
        self.repo.run("agent-nightly.sh", "--start", "--wait", timeout=120)
        r = self.ok({"docs/a.md": "x\n"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("docs-only change", r.stdout)

    def test_code_after_the_green_run_then_docs_is_not_docs_only(self):
        self.repo.run("agent-nightly.sh", "--start", "--wait", timeout=120)
        self.put({"src/new.py": "x = 1\n"})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "code")
        r = self.ok({"docs/a.md": "x\n"})
        self.assertEqual(r.returncode, 1, r.stdout)


class TestPromoteDocsOnly(tp.PromoteCase):
    def branch(self, files, name="feat-d"):
        self.git("switch", "-q", "-c", name, "main")
        for rel, body in files.items():
            self.put(rel, body)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "work on " + name)
        self.git("push", "-q", "-u", "origin", name)
        self.git("switch", "-q", self.wb)
        return name

    def ready(self, task, branch):
        r = self.todo_add_production(task, "%s can go live straight after done" % task, "publish %s to production" % task)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        import test_agent_checks as tcr
        tcr.main_launched(self.repo.dir, task)
        self.git("fetch", "-q", "origin")
        sha = self.git("rev-parse", "origin/" + branch)
        for block in ("PR REVIEW", "DIFF SCAN"):         # the blocks a document change still needs
            r = self.af("check", task, block, "pass", "--by", task + " Reviewer", "--evidence", OKF, "--commit", sha)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_task_of_a_docs_only_branch_merges_with_no_full_run_and_no_test_block(self):
        b = self.branch({"RELEASES.md": "x\n", "agent_repo.conf": "version=1\n", ".gitignore": "x\n"})
        self.ready("feat-d", b)                     # no green full run, only PR REVIEW and DIFF SCAN passed
        r = self.pr("--task", "feat-d", "--branch", b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Merge feat-d (W8)", self.git("log", "-1", "--format=%s", "origin/main"))

    POSAPPCONF = ("# Full run (CEO order 2026-12-16; owner 12-15: nightly off everywhere except shop-app, full runs on demand allowed)\n"
              "full_cmd = cd app && FULL_SUITE=1 flutter test -j 4\nnightly_auto = off\n")

    def test_task_of_the_80ad8225_conf_diff_merges_with_no_test_block(self):
        b = self.branch({"agent_repo.conf": "version=1\n" + self.POSAPPCONF})
        self.ready("feat-d", b)
        wt = os.path.join(self.repo.base, "gate-wt")
        self.git("worktree", "add", "-q", "--detach", wt, "origin/" + b)
        g = self.af("checks", "gate", "feat-d", "--dir", wt, "--base", "origin/main")
        self.assertIn("NOTE: run key full_cmd changed: (none) -> cd app && FULL_SUITE=1 flutter test -j 4", g.stdout)
        r = self.pr("--task", "feat-d", "--branch", b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_publish_of_the_80ad8225_conf_diff_needs_no_nightly(self):
        self.git("push", "-q", "origin", self.wb + ":main")          # production already has the code: only the conf differs
        self.commit_wb({"agent_repo.conf": "version=1\n" + self.POSAPPCONF}, "full run command")     # no finished nightly
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("docs-only change (no full run needed)", r.stdout)
        self.assertIn("NOTE: run key full_cmd changed: (none) -> cd app && FULL_SUITE=1 flutter test -j 4", r.stdout)
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_publish_of_an_all_skip_ok_conf_diff_still_needs_a_nightly(self):
        self.git("push", "-q", "origin", self.wb + ":main")
        self.commit_wb({"agent_repo.conf": "version=1\nall_skip_ok = tests/test_a.py: slow\n"}, "skip")
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertNotIn("docs-only", r.stdout)

    def test_a_block_asked_by_name_stays_for_a_docs_only_gate(self):
        b = self.branch({"RELEASES.md": "x\n"})
        self.ready("feat-d", b)
        wt = os.path.join(self.repo.base, "gate-wt")
        self.git("worktree", "add", "-q", "--detach", wt, "origin/" + b)
        r = self.af("checks", "gate", "feat-d", "--dir", wt, "--base", "origin/main", "--checks", "EXAMPLES TEST")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("EXAMPLES TEST: missing", r.stdout)
        self.assertNotIn("RELATED TESTS", r.stdout)

    def test_task_with_code_still_asks_for_the_test_blocks(self):
        b = self.branch({"RELEASES.md": "x\n", "src/total.py": "t = 1\n"})
        self.ready("feat-d", b)
        r = self.pr("--task", "feat-d", "--branch", b)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("RELATED TESTS", r.stdout)

    def test_publish_of_docs_since_a_green_run_needs_no_new_run(self):
        self.green()                                # green on the code; then only a document changes
        self.commit_wb({"RELEASES.md": "x\n"}, "docs")
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)


if __name__ == "__main__":
    unittest.main()
