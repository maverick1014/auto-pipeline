"""Tests of outdated-no-block: agent-nightly.sh --outdated labels a failed entry of the last red run as an
out-of-date test; a red run whose every failed entry is labeled does not block --release-ok."""

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from test_agent_room import NetCase  # noqa: E402


class OutdatedCase(NetCase):
    script = "agent-nightly.sh"
    E1 = "tests/test_old_a.py"
    E2 = "tests/test_old_b.py"

    def setUp(self):
        super().setUp()
        self.git("config", "--local", "auto-pipeline.workingbranch", "ap-main-t")
        self.put({"tests/test_old_a.py": "x = 1\n", "tests/test_old_b.py": "x = 2\n",
                  "requirements/feat-a.md": "line one\nline two\nline three\n",
                  "agent_todo.txt": "fix-old-a | small | fix test a | 10\nfix-old-b | small | fix test b | 10\n"})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "requirements and todo")
        self.sha = self.git("rev-parse", "HEAD")

    def nightly(self, *args, env=None):
        return self.repo.run("agent-nightly.sh", *args, env=env, timeout=120)

    def status_file(self):
        with open(self.status_path()) as fh:
            return json.load(fh)

    def status_path(self):
        return os.path.join(self.gitdir(), "agent_nightly.json")

    def red(self, failed, commit=None):
        with open(self.status_path(), "w") as fh:
            json.dump({"started": "2026-12-15 10:00", "commit": commit or self.git("rev-parse", "HEAD"),
                       "finished": "2026-12-15 10:20", "result": "red", "failed": failed, "last_green": ""}, fh)

    def label(self, entry, cite=None, todo="fix-old-a"):
        return self.nightly("--outdated", entry, "--cite", cite or self.sha, "--todo", todo)

    def refused(self, r, word):
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        text = (r.stdout + r.stderr).strip()
        self.assertEqual(len(text.splitlines()), 1, text)
        self.assertIn(word, text)
        self.assertNotIn("outdated", self.status_file(), "nothing stored")


class TestOutdatedNoBlock(OutdatedCase):

    def test_1_every_failed_entry_labeled_is_release_ok(self):
        self.red([self.E1, self.E2])
        self.assertEqual(self.label(self.E1).returncode, 0)
        self.assertEqual(self.label(self.E2, "requirements/feat-a.md:2", "fix-old-b").returncode, 0)
        r = self.nightly("--release-ok")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(),
                         "NIGHTLY: release ok: red only by out-of-date tests on %s (2: %s -> todo fix-old-a; %s -> todo fix-old-b); "
                         "fix them after the release" % (self.sha[:7], self.E1, self.E2))

    def test_2_one_of_two_labeled_is_not_ok_and_names_the_unlabeled(self):
        self.red([self.E1, self.E2])
        self.assertEqual(self.label(self.E1).returncode, 0)
        r = self.nightly("--release-ok")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("release not ok", r.stdout)
        self.assertIn(self.E2, r.stdout)
        self.assertIn("not labeled", r.stdout)

    def test_3_a_note_is_never_labeled_and_blocks(self):
        for note in ("full_cmd exit 1", "related_cmd exit 2", "run2 process 2 exit 137 without a test result",
                     "COUNT MISMATCH: discovered 3, ran 2 in test_c"):
            with self.subTest(note=note):
                self.red([self.E1, note])
                self.assertEqual(self.label(self.E1).returncode, 0)
                r = self.label(note)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertEqual(len((r.stdout + r.stderr).strip().splitlines()), 1)
                self.assertIn("note", r.stdout + r.stderr)
                self.assertNotIn(note, self.status_file().get("outdated", {}))
                r = self.nightly("--release-ok")
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn(note, r.stdout)

    def test_4_label_refusals_store_nothing(self):
        self.red([self.E1])
        self.refused(self.label("tests/test_unknown.py"), "not in the failed list")
        self.refused(self.label(self.E1, "deadbeef" * 5), "cite")
        self.refused(self.label(self.E1, "requirements/nope.md:1"), "cite")
        self.refused(self.label(self.E1, "requirements/feat-a.md:9"), "cite")
        self.refused(self.label(self.E1, "requirements/feat-a.md:0"), "cite")
        self.refused(self.label(self.E1, "../etc/passwd:1"), "cite")
        self.refused(self.label(self.E1, todo="no-such-task"), "todo")
        st = self.status_file()
        st["result"], st["failed"] = "green", []
        with open(self.status_path(), "w") as fh:
            json.dump(st, fh)
        self.refused(self.label(self.E1), "not red")

    def test_4b_no_run_at_all_is_refused(self):
        r = self.label(self.E1)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len((r.stdout + r.stderr).strip().splitlines()), 1)

    def test_5_a_code_commit_after_the_labeled_run_keeps_todays_rules(self):
        self.red([self.E1])
        self.assertEqual(self.label(self.E1).returncode, 0)
        self.assertEqual(self.nightly("--release-ok").returncode, 0)
        self.put({"src/x.py": "x = 1\n"})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "more code")
        r = self.nightly("--release-ok")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertNotIn("release ok", r.stdout)

    def test_5b_a_version_bump_tip_still_counts(self):
        self.red([self.E1])
        self.assertEqual(self.label(self.E1).returncode, 0)
        self.put({".claude-plugin/plugin.json": '{"name": "p", "version": "0.2.0"}\n'})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "bump 0.2.0")
        r = self.nightly("--release-ok")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("red only by out-of-date tests on %s" % self.sha[:7], r.stdout)

    def test_6_failures_shows_the_label(self):
        self.red([self.E1, self.E2])
        self.assertEqual(self.label(self.E1).returncode, 0)
        rows = self.nightly("--failures").stdout.splitlines()
        row1 = [l for l in rows if l.startswith(self.E1)][0]
        row2 = [l for l in rows if l.startswith(self.E2)][0]
        self.assertIn("out of date (cite %s, todo fix-old-a)" % self.sha, row1)
        self.assertNotIn("out of date", row2)

    def test_8_labeling_again_replaces_the_label(self):
        self.red([self.E1])
        self.assertEqual(self.label(self.E1).returncode, 0)
        self.assertEqual(self.label(self.E1, "requirements/feat-a.md:3", "fix-old-b").returncode, 0)
        out = self.nightly("--failures").stdout
        self.assertIn("out of date (cite requirements/feat-a.md:3, todo fix-old-b)", out)
        self.assertNotIn("todo fix-old-a", out)
        self.assertIn("-> todo fix-old-b", self.nightly("--release-ok").stdout)

    def test_9_a_row_that_is_no_failed_test_is_never_labeled(self):
        for row in ("not run: tests/test_old_a.py", "not run: too many lines", "the machine could not fetch the temp ref",
                    "the connected machine ran abc1234, not def5678", "some wrapper error"):
            with self.subTest(row=row):
                self.red([row])
                r = self.label(row)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertEqual(len((r.stdout + r.stderr).strip().splitlines()), 1)
                self.assertNotIn("outdated", self.status_file())
                self.assertEqual(self.nightly("--release-ok").returncode, 1)

    def test_9b_a_test_path_that_is_not_in_the_commit_is_refused(self):
        self.red(["tests/test_gone.py"])
        self.refused(self.label("tests/test_gone.py"), "no test file")

    def test_9c_a_run2_id_maps_to_its_file(self):
        self.red(["test_x (test_old_a.T.test_x)", "tests/test_old_b.py::test_y"])
        self.assertEqual(self.label("test_x (test_old_a.T.test_x)").returncode, 0)
        self.assertEqual(self.label("tests/test_old_b.py::test_y", todo="fix-old-b").returncode, 0)
        self.assertEqual(self.nightly("--release-ok").returncode, 0)

    def test_10_a_red_run_with_no_failed_entry_is_not_ok(self):
        self.red([])
        self.assertEqual(self.nightly("--release-ok").returncode, 1)

    def test_11_a_red_rerun_record_needs_labels_for_its_own_failed_list_only(self):
        with open(self.status_path(), "w") as fh:
            json.dump({"started": "2026-12-15 10:00", "commit": self.git("rev-parse", "HEAD"), "finished": "2026-12-15 10:20",
                       "result": "red", "failed": [self.E1], "last_green": "", "kind": "rerun", "base": "a" * 40,
                       "tests": [self.E1, self.E2]}, fh)
        self.assertEqual(self.label(self.E1).returncode, 0)
        r = self.nightly("--release-ok")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("(1: %s -> todo fix-old-a)" % self.E1, r.stdout)

    def test_12_an_override_record_is_refused(self):
        with open(self.status_path(), "w") as fh:
            json.dump({"started": "x", "commit": self.sha, "finished": "x", "result": "override", "outcome": "red",
                       "override": True, "failed": [self.E1], "last_green": ""}, fh)
        r = self.label(self.E1)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertNotIn("outdated", self.status_file())

    def test_13_a_run_holding_the_lock_blocks_the_label(self):
        import fcntl
        self.red([self.E1])
        with open(os.path.join(self.gitdir(), "agent_nightly.lock"), "a") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.refused(self.label(self.E1), "run is going on")

    def test_a_new_run_drops_the_labels(self):
        self.red([self.E1])
        self.assertEqual(self.label(self.E1).returncode, 0)
        self.assertIn("outdated", self.status_file())
        self.nightly("--start", "--wait")
        self.assertNotIn("outdated", self.status_file())


if __name__ == "__main__":
    unittest.main()
