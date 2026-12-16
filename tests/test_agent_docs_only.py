"""docs-only-gate (owner 2026-12-16): a change of documents and agent files needs no test run and no full run."""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
import agent_level  # noqa: E402
import test_agent_nightly as tn  # noqa: E402
import test_agent_promote as tp  # noqa: E402


class TestPathList(unittest.TestCase):
    def test_documents_and_agent_files(self):
        for p in ("README.md", "docs/a/b.html", "guide/x.png", "requirements/x.md", "mock/page.html", "notes.txt",
                  "x.rst", "agent_repo.conf", "agent_todo.txt", "agent_state.json", ".gitignore", "LICENSE",
                  "LICENSE-MIT", "NOTICE.txt", "AGENTS.md", "RELEASES.md"):
            self.assertTrue(agent_level.is_docs_only_path(p), p)

    def test_not_documents(self):
        for p in (".claude/settings.json", ".claude/settings.local.json", "hooks/hooks.json", "bin/x.py", "bin/readme.md",
                  "skills/a/SKILL.md", "rules/branches.md", "agents/a.md", "src/a.py", "package.json",
                  "tests/data/x.md", "tests/notes.txt", "x.conf", ".claude-plugin/plugin.json"):
            self.assertFalse(agent_level.is_docs_only_path(p), p)

    def test_empty_is_not_docs_only(self):
        self.assertFalse(agent_level.docs_only([]))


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
        r = self.ok({"RELEASING.md": "x\n", "agent_repo.conf": "version=1\n", ".gitignore": "x\n"})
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
            r = self.af("check", task, block, "pass", "--by", task + " Reviewer", "--evidence", "ok", "--commit", sha)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_task_of_a_docs_only_branch_merges_with_no_full_run_and_no_test_block(self):
        b = self.branch({"RELEASES.md": "x\n", "agent_repo.conf": "version=1\n", ".gitignore": "x\n"})
        self.ready("feat-d", b)                     # no green full run, only PR REVIEW and DIFF SCAN passed
        r = self.pr("--task", "feat-d", "--branch", b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Merge feat-d (W8)", self.git("log", "-1", "--format=%s", "origin/main"))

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
