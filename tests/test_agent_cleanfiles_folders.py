"""Tests of the doc_folders repo fact, the grouped summary, --group and the progress line of
agent-cleanup.sh --files (task cleanup-doc-folders, v4-plus feedback on 0.57.0). One short docstring per example.
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import BIN, ROOT
from test_agent_cleanfiles import FilesCase, WHY_DOC, NOW

SUMMARY_HEAD = "group | rows | why | size"


def conf(case, text):
    case.write("agent_repo.conf", "version=1\n" + text)


class TestDocFolders(FilesCase):

    def plant(self):
        for rel in ("changelog/a.md", "changelog/2026/b.md", "qa/x/c.md", "docs/guide/d.md",
                    "notes.md", "other/e.md"):
            self.write(rel)
        self.commit_all()

    def test_1_files_under_a_doc_folder_are_never_listed(self):
        """doc_folders=changelog,qa/ : changelog/** and qa/** are not rows, notes.md and other/e.md stay."""
        self.plant()
        conf(self, "doc_folders=changelog,qa/\n")
        self.commit_all()
        whats = set(self.by_what(self.dry()))
        self.assertEqual(whats, {"notes.md", "other/e.md", "docs/guide/d.md"})

    def test_2_a_glob_item_matches_like_a_glob(self):
        """doc_folders=docs/*, other : docs/guide/d.md and other/e.md are not rows."""
        self.plant()
        conf(self, "doc_folders=docs/*, other\n")
        self.commit_all()
        whats = set(self.by_what(self.dry()))
        self.assertEqual(whats, {"notes.md", "changelog/a.md", "changelog/2026/b.md", "qa/x/c.md"})

    def test_3_empty_or_unset_is_todays_behaviour(self):
        """No fact and an empty fact list every doc, the same rows."""
        self.plant()
        base = set(self.by_what(self.dry()))
        self.assertEqual(len(base), 6)
        conf(self, "doc_folders=\n")
        self.commit_all()
        self.assertEqual(set(self.by_what(self.dry())), base)

    def test_4_a_bad_item_leaves_only_itself_out(self):
        """An item with .. is dropped (one warning), the good item still works."""
        sys.path.insert(0, BIN)
        import agent_conf
        conf(self, "doc_folders=changelog,../x\n")
        facts, notes = agent_conf.repo_conf(self.repo.dir)
        self.assertEqual(facts["doc_folders"], "changelog")
        self.assertTrue(any("doc_folders" in n for n in notes), notes)

    def test_5_a_doc_outside_the_folders_is_still_listed_with_the_same_reason(self):
        """The fact only protects its folders: the docs rule is unchanged elsewhere."""
        self.plant()
        conf(self, "doc_folders=changelog\n")
        self.commit_all()
        rows = self.rows(self.dry())
        self.assertTrue(rows)
        self.assertTrue(all(v[2] == WHY_DOC for v in rows.values()))


class TestSummary(FilesCase):

    def plant(self, big=0):
        self.write("notes.md", "n" * 10)
        self.write("a/x.md", "a" * 2048)
        self.write("a/y.md", "a" * 2048)
        self.write("b/z.md")
        for i in range(big):
            self.write("big/f%03d.md" % i)
        self.commit_all()

    def test_1_the_summary_comes_first_one_row_per_top_folder(self):
        """Summary head, then one row per top folder (root files as (.)), then the rows."""
        self.plant()
        lines = self.lines(self.dry())
        at = lines.index(SUMMARY_HEAD)
        self.assertLess(at, lines.index("id | what | where | why | how removed"))
        groups = {}
        for line in lines[at + 1:]:
            if " | " not in line or line.startswith("id | "):
                break
            parts = line.split(" | ")
            groups[parts[0]] = parts[1:]
        self.assertEqual(set(groups), {"(.)", "a", "b"})
        self.assertEqual(groups["a"][0], "2")
        self.assertEqual(groups["a"][1], WHY_DOC)
        self.assertIn("4.0 KB", groups["a"][2])
        self.assertEqual(groups["(.)"][0], "1")

    def test_2_a_large_group_is_not_printed_row_by_row(self):
        """Over 50 rows: no row of big/, the summary row names --group big; small groups stay printed."""
        self.plant(big=51)
        out = self.dry()
        whats = self.by_what(out)
        self.assertFalse(any(w.startswith("big/") for w in whats), out)
        self.assertIn("a/x.md", whats)
        row = [l for l in self.lines(out) if l.startswith("big | ")][0]
        self.assertIn("51", row)
        self.assertIn("agent-cleanup.sh --files --group big", row)

    def test_3_fifty_rows_exactly_is_still_printed(self):
        """The limit is over 50, not 50."""
        self.plant(big=50)
        self.assertIn("big/f000.md", self.by_what(self.dry()))

    def test_4_group_prints_that_group_alone_with_the_same_ids(self):
        """--group big prints its 51 rows, nothing of other groups; the ids equal those of the full run."""
        self.plant(big=51)
        full = self.dry()
        out = self.assertOk(self.files("--group", "big"))
        whats = self.by_what(out)
        self.assertEqual(len(whats), 51)
        self.assertTrue(all(w.startswith("big/") for w in whats))
        self.assertEqual(self.id_of(out, "big/f000.md"), "D4")
        self.assertNotIn("a/x.md", out)
        self.assertNotIn("big/f000.md", full)

    def test_5_yes_all_never_removes_rows_in_hidden_groups(self):
        """--yes all removes printed rows only; the footer counts the hidden rows and names the group."""
        self.plant(big=51)
        out = self.dry()
        self.assertIn("51 rows in hidden groups not included (groups: big): "
                      "print one with --group <folder>, then pick its ids", out)
        self.assertOk(self.yes("all"))
        self.assertFalse(os.path.exists(self.p("a/x.md")))
        self.assertTrue(os.path.exists(self.p("big/f000.md")))
        self.assertTrue(os.path.exists(self.p("big/f050.md")))

    def test_6_a_hidden_row_can_still_be_picked_by_its_id(self):
        """After --group big, --yes with its id removes that file only."""
        self.plant(big=51)
        out = self.assertOk(self.files("--group", "big"))
        ident = self.id_of(out, "big/f001.md")
        self.assertOk(self.yes(ident))
        self.assertFalse(os.path.exists(self.p("big/f001.md")))
        self.assertTrue(os.path.exists(self.p("big/f002.md")))

    def test_7_group_without_rows_says_so(self):
        """--group nope prints one line, exit 0."""
        self.plant()
        out = self.assertOk(self.files("--group", "nope"))
        self.assertIn("no rows in group nope", out)

    def test_8_group_flag_argument_errors(self):
        """--group needs --files and a value, never goes with --yes, and the value is no flag."""
        for args in (["--group", "a"], ["--files", "--group"], ["--files", "--group", "-x"],
                     ["--files", "--group", "a", "--yes", "all"]):
            with self.subTest(args=args):
                res = self.repo.run("agent-cleanup.sh", *args, env={"AGENT_FAKE_NOW": NOW})
                self.assertEqual(res.returncode, 2, res.stdout + res.stderr)


class TestProgress(FilesCase):

    def plant(self, n=3):
        for i in range(n):
            self.write("d%d.md" % i)
            self.write("ref%d.py" % i, '"d0.md" "d1.md" "d2.md"\n')
        self.commit_all()

    def test_1_a_short_scan_prints_no_progress_line(self):
        """Default thresholds: nothing on stderr."""
        self.plant()
        res = self.files()
        self.assertOk(res)
        self.assertNotIn("scanning", res.stderr)

    def test_2_a_long_scan_prints_progress_on_stderr_only(self):
        """Step of 2 files: stderr gets 'clean-up: scanning ...' lines, stdout none."""
        self.plant()
        res = self.files(env={"AGENT_FAKE_NOW": NOW, "AGENT_CLEANUP_PROGRESS_FILES": "2"})
        self.assertOk(res)
        self.assertIn("clean-up: scanning", res.stderr)
        self.assertNotIn("scanning", res.stdout)

    def test_3_the_time_step_prints_too(self):
        """Time step 0 seconds: a line for a scan of any size."""
        self.plant()
        res = self.files(env={"AGENT_FAKE_NOW": NOW, "AGENT_CLEANUP_PROGRESS_S": "0"})
        self.assertOk(res)
        self.assertIn("clean-up: scanning", res.stderr)


class TestFactsAndDocs(unittest.TestCase):

    def test_constants(self):
        sys.path.insert(0, BIN)
        import agent_conf
        self.assertEqual(agent_conf.CONSTANTS["cleanup_group_rows"], 50)
        self.assertEqual(agent_conf.CONSTANTS["cleanup_progress_files"], 500)
        self.assertEqual(agent_conf.CONSTANTS["cleanup_progress_s"], 10)

    def read(self, *parts):
        with open(os.path.join(ROOT, *parts)) as fh:
            return fh.read()

    def test_rules_name_the_fact(self):
        self.assertIn("doc_folders", self.read("rules", "setup.md"))
        files = self.read("rules", "files.md")
        self.assertIn("doc_folders", files[files.index("R3. Docs"):files.index("R4. ")])


if __name__ == "__main__":
    unittest.main()
