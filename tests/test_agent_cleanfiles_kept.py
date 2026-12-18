"""Tests of the repo-declared doc set in agent-cleanup.sh --files (task cleanup-keeps-repo-docs, shop-app data-loss
report 2026-12-17): kept_docs, the paths CLAUDE.md names, the should-fix idea. One short docstring per example.
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from test_agent_cleanfiles import FilesCase

FOLDERS = ("accounting", "bugs", "architecture", "changelog", "docs", "context", "qa")
TOP = ("DEVELOPER_GUIDE.md", "HANDOVER.md", "SYSTEM_ARCHITECTURE.md")
CLAUDE = """# Repo
Read `docs/UI_STANDARDS.md` first. Update a `changelog/{date}-{module}.md` before every push.
Then `SYSTEM_ARCHITECTURE.md`, `context/` and the [handover](HANDOVER.md).
The accounting/ rules, the bugs/ records and architecture/ are required. See DEVELOPER_GUIDE.md and `qa`.
"""


class TestKeptDocs(FilesCase):

    def plant(self, claude=CLAUDE):
        for f in FOLDERS:
            for i in range(3):
                self.write("%s/sub/n%d.md" % (f, i))
        for t in TOP:
            self.write(t)
        if claude is not None:
            self.write("CLAUDE.md", claude)
        with open(os.path.join(self.gitdir, "info", "exclude"), "a") as fh:
            fh.write("agent_state.*.txt\n")
        self.write("agent_state.2026-11-01-101500.txt", "old\n")
        self.commit_all()

    def test_1_documents_named_by_claude_md_are_never_rows(self):
        """shop-app layout + a CLAUDE.md naming them: no D row, a kept (repo rule) line with a count."""
        self.plant()
        out = self.dry()
        whats = self.by_what(out)
        self.assertEqual([w for w, (i, _) in whats.items() if i.startswith("D")], [])
        kept = self.kept(out)
        self.assertEqual(kept["accounting/ (3 docs)"], "kept (repo rule)")
        self.assertEqual(kept["bugs/ (3 docs)"], "kept (repo rule)")
        self.assertEqual(kept["HANDOVER.md (1 docs)"], "kept (repo rule)")

    def test_1b_hidden_groups_hold_no_repo_doc(self):
        """2994 hidden lines (shop-app): 60 docs per folder never make a hidden group or any row (owner order 2026-12-17)."""
        for f in ("architecture", "changelog", "context", "docs", "qa"):
            for i in range(60):
                self.write("%s/n%03d.md" % (f, i))
        self.commit_all()
        out = self.dry()
        self.assertNotIn("hidden groups", out)
        self.assertEqual(self.rows(out), {})
        self.assertIn("300 repo docs not written by the plugin", out)

    def test_2_a_plugin_leftover_is_still_offered(self):
        """An old agent_state copy is still a row beside the kept repo docs."""
        self.plant()
        self.assertIn("agent_state.2026-11-01-101500.txt", self.by_what(self.dry()))

    def test_3_kept_docs_alone_works(self):
        """No CLAUDE.md: kept_docs=accounting,bugs,HANDOVER.md,qa/* keeps those; the rest is counted, not offered (owner order 2026-12-17)."""
        self.plant(claude=None)
        self.write("agent_repo.conf", "version=1\nkept_docs=accounting,bugs,HANDOVER.md,qa/*\n")
        self.commit_all()
        out = self.dry()
        docs = [w for w, (i, _) in self.by_what(out).items() if i.startswith("D")]
        self.assertFalse([w for w in docs if w.startswith(("accounting/", "bugs/", "qa/", "HANDOVER"))], docs)
        self.assertEqual(docs, [])   # owner order 2026-12-17: the rest is counted, never offered
        self.assertNotIn("architecture/sub/n0.md", self.by_what(out))
        self.assertTrue([k for k in self.kept(out) if k.endswith("repo docs not written by the plugin")])
        self.assertEqual(self.kept(out)["accounting/ (3 docs)"], "kept (repo rule)")

    def test_3b_agent_dash_business_doc_is_never_offered(self):
        """agent-commission.md is a business doc: only the agent_ prefix is the plugin's. agent_notes.md is still a row."""
        self.write("agent-commission.md")
        self.write("docs/agent-fees.md")
        self.write("agent_notes.md")
        self.commit_all()
        out = self.dry()
        docs = [w for w, (i, _) in self.by_what(out).items() if i.startswith("D")]
        self.assertEqual(docs, ["agent_notes.md"])
        self.assertIn("2 repo docs not written by the plugin", self.kept(out) and " ".join(self.kept(out)))

    def test_3c_an_old_table_with_a_repo_doc_row_is_refused(self):
        """A table saved by the old version with a D row for a repo doc: --yes D1 and --yes all are REFUSED, nothing removed."""
        self.write("accounting/rules.md")
        self.write("agent_notes.md")
        self.commit_all()
        self.dry()
        path = os.path.join(self.gitdir, "agent-cleanup-files.last")
        with open(path, "w") as fh:
            fh.write("# agent-cleanup-files.last 2026-12-01 10:00\nD1\tD\taccounting/rules.md\n# printed D1\n")
        for args in ("D1", "all"):
            with self.subTest(args=args):
                before, head = self.snapshot(), self.head()
                res = self.yes(args)
                self.assertEqual(res.returncode, 1)
                self.assertIn("REFUSED", res.stdout + res.stderr)
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(self.head(), head)
                self.assertTrue(os.path.exists(self.p("accounting/rules.md")))

    def test_4_without_kept_docs_the_line_to_add_is_printed(self):
        """The note carries kept_docs= with the detected folders."""
        self.plant()
        out = self.dry()
        line = [l for l in self.lines(out) if "kept_docs=" in l]
        self.assertEqual(len(line), 1, out)
        for f in ("accounting", "bugs", "architecture", "HANDOVER.md"):
            self.assertIn(f, line[0])

    def test_5_with_kept_docs_no_line_is_printed(self):
        """kept_docs set: the note is not printed again."""
        self.plant()
        self.write("agent_repo.conf", "version=1\nkept_docs=accounting\n")
        self.commit_all()
        self.assertNotIn("kept_docs=", self.dry())

    def test_6_a_should_fix_idea_of_a_done_task_is_a_note_not_a_row(self):
        """An idea 'should-fix' naming a done task stays; a note says open should-fix."""
        self.set_file("agent_ideas.txt", [
            "city-ux: should-fix the rail overflow | 2026-11-01 10:00 | by main",
            "city-ux: make the rail wider | 2026-11-01 10:00 | by main"])
        self.set_file("agent_completed.txt", ["2026-11-10 | city-ux | rail | est 30m actual 40m"])
        out = self.dry()
        rows = {v[1]: v for i, v in self.rows(out).items() if i.startswith("I")}
        self.assertEqual(list(rows), ["agent_ideas.txt line 2"])
        self.assertIn("note: open should-fix: idea 1", out)

    def test_7_a_later_merge_that_fixes_it_frees_the_idea(self):
        """A done line of that task saying fix makes the should-fix idea a row again."""
        self.set_file("agent_ideas.txt", ["city-ux: should-fix the rail | 2026-11-01 10:00 | by main"])
        self.set_file("agent_completed.txt", ["2026-11-10 | city-ux | fix the rail overflow | est 30m"])
        rows = [v[1] for i, v in self.rows(self.dry()).items() if i.startswith("I")]
        self.assertEqual(rows, ["agent_ideas.txt line 1"])


if __name__ == "__main__":
    unittest.main()
