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
        for rel in ("changelog/agent_a.md", "changelog/2026/agent_b.md", "qa/x/agent_c.md", "docs/guide/agent_d.md",
                    "agent_notes.md", "other/agent_e.md"):
            self.write(rel)
        self.commit_all()

    def test_1_files_under_a_doc_folder_are_never_listed(self):
        """doc_folders=changelog,qa/ : changelog/** and qa/** are not rows, notes.md and other/e.md stay."""
        self.plant()
        conf(self, "doc_folders=changelog,qa/\n")
        self.commit_all()
        whats = set(self.by_what(self.dry()))
        self.assertEqual(whats, {"agent_notes.md", "other/agent_e.md", "docs/guide/agent_d.md"})

    def test_2_a_glob_item_matches_like_a_glob(self):
        """doc_folders=docs/*, other : docs/guide/d.md and other/e.md are not rows."""
        self.plant()
        conf(self, "doc_folders=docs/*, other\n")
        self.commit_all()
        whats = set(self.by_what(self.dry()))
        self.assertEqual(whats, {"agent_notes.md", "changelog/agent_a.md", "changelog/2026/agent_b.md", "qa/x/agent_c.md"})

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
        self.write("agent_notes.md", "n" * 10)
        self.write("a/agent_x.md", "a" * 2048)
        self.write("a/agent_y.md", "a" * 2048)
        self.write("b/agent_z.md")
        for i in range(big):
            self.write("big/agent_f%03d.md" % i)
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
        self.assertIn("a/agent_x.md", whats)
        row = [l for l in self.lines(out) if l.startswith("big | ")][0]
        self.assertIn("51", row)
        self.assertIn("agent-cleanup.sh --files --group big", row)

    def test_3_fifty_rows_exactly_is_still_printed(self):
        """The limit is over 50, not 50."""
        self.plant(big=50)
        self.assertIn("big/agent_f000.md", self.by_what(self.dry()))

    def test_4_group_prints_that_group_alone_with_the_same_ids(self):
        """--group big prints its 51 rows, nothing of other groups; the ids equal those of the full run."""
        self.plant(big=51)
        full = self.dry()
        out = self.assertOk(self.files("--group", "big"))
        whats = self.by_what(out)
        self.assertEqual(len(whats), 51)
        self.assertTrue(all(w.startswith("big/") for w in whats))
        self.assertEqual(self.id_of(out, "big/agent_f000.md"), "D4")
        self.assertNotIn("a/agent_x.md", out)
        self.assertNotIn("big/agent_f000.md", full)

    def test_5_yes_all_never_removes_rows_in_hidden_groups(self):
        """--yes all removes printed rows only; the footer counts the hidden rows and names the group."""
        self.plant(big=51)
        out = self.dry()
        self.assertIn("51 rows in hidden groups not included (groups: big): "
                      "print one with --group <folder>, then pick its ids", out)
        self.assertOk(self.yes("all"))
        self.assertFalse(os.path.exists(self.p("a/agent_x.md")))
        self.assertTrue(os.path.exists(self.p("big/agent_f000.md")))
        self.assertTrue(os.path.exists(self.p("big/agent_f050.md")))

    def test_6_a_hidden_row_can_still_be_picked_by_its_id(self):
        """After --group big, --yes with its id removes that file only."""
        self.plant(big=51)
        out = self.assertOk(self.files("--group", "big"))
        ident = self.id_of(out, "big/agent_f001.md")
        self.assertOk(self.yes(ident))
        self.assertFalse(os.path.exists(self.p("big/agent_f001.md")))
        self.assertTrue(os.path.exists(self.p("big/agent_f002.md")))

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


class TestPrintedIds(FilesCase):
    """Fix order 1: ids and all refer only to the rows printed by the last run."""

    def plant(self):
        self.write("agent_notes.md")
        self.write("a/agent_x.md")
        self.write("b/agent_z.md")
        for i in range(51):
            self.write("big/agent_f%03d.md" % i)
        self.commit_all()

    def test_1_group_then_yes_all_touches_nothing_outside_the_group(self):
        """--group big, --yes all: a/x.md, b/z.md, notes.md stay; the 51 printed rows go."""
        self.plant()
        self.assertOk(self.files("--group", "big"))
        self.assertOk(self.yes("all"))
        for rel in ("a/agent_x.md", "b/agent_z.md", "agent_notes.md"):
            self.assertTrue(os.path.exists(self.p(rel)), rel)
        self.assertFalse(os.path.exists(self.p("big/agent_f000.md")))

    def test_2_an_id_of_the_earlier_full_list_after_a_group_run_is_refused(self):
        """Full run D1 = a/x.md, new a/a.md appears, --group big, --yes D1: refused, nothing removed."""
        self.plant()
        full = self.dry()
        ident = self.id_of(full, "a/agent_x.md")
        self.write("a/agent_a.md")
        self.assertOk(self.files("--group", "big"))
        res = self.yes(ident)
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("%s not shown in the last list: run --files or --files --group <folder> first" % ident,
                      res.stderr)
        self.assertTrue(os.path.exists(self.p("a/agent_x.md")))
        self.assertTrue(os.path.exists(self.p("a/agent_a.md")))

    def test_3_a_hidden_id_after_a_plain_run_is_refused(self):
        """Plain run hides big/; --yes D4 (a big row) is refused, the file stays."""
        self.plant()
        self.dry()
        res = self.yes("D4")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("D4 not shown in the last list", res.stderr)
        self.assertTrue(os.path.exists(self.p("big/agent_f000.md")))

    def test_4_the_table_and_its_printed_marker_are_one_write(self):
        """save_table writes both; a failed replace leaves the old table whole."""
        sys.path.insert(0, BIN)
        import agent_cleanfiles
        from unittest import mock
        ctx = agent_cleanfiles.Ctx(self.repo.dir, self.repo.plugin, self.gitdir, "plain")
        row = {"id": "D1", "kind": "D", "key": "agent_a.md"}
        agent_cleanfiles.save_table(ctx, [row], ["D1"])
        path = os.path.join(self.gitdir, "agent-cleanup-files.last")
        with open(path) as fh:
            old = fh.read()
        self.assertIn("# printed D1", old)
        with mock.patch("os.replace", side_effect=OSError("boom")):
            with self.assertRaises(agent_cleanfiles.Fail):
                agent_cleanfiles.save_table(ctx, [dict(row, id="D2", key="agent_b.md")], ["D2"])
        with open(path) as fh:
            self.assertEqual(fh.read(), old)

    def test_5_the_footer_says_what_all_and_ids_mean(self):
        """One line: ids and all refer only to the rows printed by this run."""
        self.plant()
        self.assertIn("ids and all refer only to the rows printed by this run", self.dry())

    def test_6_a_leading_dot_slash_in_doc_folders_is_stripped(self):
        """doc_folders=./a : a/x.md is not a row."""
        self.plant()
        conf(self, "doc_folders=./a\n")
        self.commit_all()
        self.assertNotIn("a/agent_x.md", self.by_what(self.dry()))


class TestProgress(FilesCase):

    def plant(self, n=3):
        for i in range(n):
            self.write("agent_d%d.md" % i)
            self.write("ref%d.py" % i, '"agent_d0.md" "agent_d1.md" "agent_d2.md"\n')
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
        self.assertIn("doc_folders", self.read("rules", "agent_setup.md"))
        files = self.read("rules", "agent_files.md")
        self.assertIn("doc_folders", files[files.index("R3. Docs"):files.index("R4. ")])


if __name__ == "__main__":
    unittest.main()
