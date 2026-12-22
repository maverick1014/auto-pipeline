"""audit-small-gaps: three agent-level.sh check gaps found by an owner audit.

  (a) real_data=none in agent_repo.conf, but a read-only prod source is detected now: one line names it (name only)
  (b) code changed and agent_repo.conf has no group.<module>= line: one MODULE TESTS note says it cannot plan
  (d) __pycache__ and *.pyc are never a rule file (nor any file of the check)
The child-repo gap (c) is in test_agent_child_repo.py (TestAssign).
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import test_agent_level as tl  # noqa: E402

LEAK_MARK = "value-that-must-never-print"
ENV = "DATABASE_URL_PROD=%s\n" % LEAK_MARK


class TestAuditGaps(tl.BlocksCase):

    def read(self, rel):
        with open(os.path.join(self.repo.dir, rel)) as fh:
            return fh.read()

    def test_a_none_but_a_source_now_found_prints_one_line_name_only(self):
        self.base({"src/a.py": "x = 1\n"}, "version=1\nreal_data=none\n")
        self.put({"apps/plus-api/.env": ENV, "src/a.py": "x = 2\n"})
        r = self.check()
        lines = [l for l in r.stdout.splitlines() if l.startswith("REAL DATA:")]
        self.assertEqual(len(lines), 1, r.stdout)
        self.assertIn("apps/plus-api/.env:DATABASE_URL_PROD", lines[0])
        self.assertIn("set real_data=", lines[0])
        self.assertNotIn(LEAK_MARK, r.stdout + r.stderr)

    def test_a_conf_is_never_rewritten(self):
        self.base({"src/a.py": "x = 1\n"}, "version=1\nreal_data=none\n")
        self.put({"apps/plus-api/.env": ENV, "src/a.py": "x = 2\n"})
        self.check()
        self.assertEqual(self.read("agent_repo.conf"), "version=1\nreal_data=none\n")

    def test_a_none_and_nothing_found_prints_no_line(self):
        r = self.run_case({"src/a.py": "x = 1\n"}, {"src/a.py": "x = 2\n"}, "version=1\nreal_data=none\n")
        self.assertNotIn("REAL DATA:", r.stdout)

    def test_a_a_value_set_prints_no_line(self):
        self.base({"src/a.py": "x = 1\n"}, "version=1\nreal_data=.secrets/x_readonly\n")
        self.put({"apps/plus-api/.env": ENV, "src/a.py": "x = 2\n"})
        self.assertNotIn("REAL DATA:", self.check().stdout)

    def test_b_code_change_without_groups_notes_it_once(self):
        r = self.run_case({"src/a.py": "x = 1\n"}, {"src/a.py": "x = 2\n"}, "version=1\n")
        notes = [l for l in r.stdout.splitlines() if l.startswith("MODULE TESTS: no group lines")]
        self.assertEqual(notes, ["MODULE TESTS: no group lines in agent_repo.conf, cannot plan"], r.stdout)

    def test_b_no_note_with_groups(self):
        r = self.run_case({"src/a.py": "x = 1\n", "tests/t.py": "pass\n"}, {"src/a.py": "x = 2\n"},
                          "version=1\ngroup.core=python3 -m unittest\n")
        self.assertNotIn("no group lines", r.stdout)

    def test_b_no_note_without_a_code_change(self):
        r = self.run_case({"README.md": "a\n"}, {"README.md": "b\n"}, "version=1\n")
        self.assertNotIn("no group lines", r.stdout)

    def test_d_pycache_is_never_a_rule_file(self):
        pyc = ".claude/skills/s/__pycache__/m.cpython-312.pyc"
        r = self.run_case({"src/a.py": "x = 1\n", pyc: b"\x00\x01"}, {pyc: b"\x00\x02", "src/a.py": "x = 2\n"})
        self.assertNotEqual(self.files(r).get(pyc, ("", ""))[0], "rule", r.stdout)
        self.assertNotIn("rule file", r.stdout)

    def test_d_untracked_pyc_is_skipped(self):
        r = self.run_case({"src/a.py": "x = 1\n"},
                          {".claude/skills/s/__pycache__/m.cpython-312.pyc": b"\x00\x01",
                           ".claude/skills/s/old.pyc": b"\x00\x02", "src/a.py": "x = 2\n"})
        self.assertEqual(sorted(self.files(r)), ["src/a.py"], r.stdout)

    def test_d_tracked_pycache_source_is_still_scanned(self):
        key = "AKIA" + "QWERTYUIOPASDFGH"
        r = self.run_case({"pkg/__pycache__/real.py": "x = 1\n"}, {"pkg/__pycache__/real.py": "k = '%s'\n" % key})
        self.assertIn("pkg/__pycache__/real.py", self.files(r), r.stdout)
        self.assertNotIn("DIFF SCAN: 0 findings", r.stdout)
