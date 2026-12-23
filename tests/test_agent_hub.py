"""Tests of hub-repo-mode slice 1 (requirements/hub-repo-mode.md): the managed_repos= fact and agent_child.managed(root).

  valid      a list of existing absolute paths parses to [(name, path)]
  missing    a path that does not exist is left out, one warning
  self       the hub itself listed is refused, one warning
  none       no fact gives []
  bad        relative path, duplicate name, no colon: left out with a warning, never raises
  conf       agent_conf knows the key
"""

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
import agent_child  # noqa: E402
import agent_conf  # noqa: E402


class ManagedCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = os.path.realpath(self.tmp.name)
        self.hub = os.path.join(base, "hub")
        self.a = os.path.join(base, "a")
        self.b = os.path.join(base, "b")
        for d in (self.hub, self.a, self.b):
            os.makedirs(d)

    def conf(self, line):
        with open(os.path.join(self.hub, "agent_repo.conf"), "w", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def managed(self):
        err = io.StringIO()
        with redirect_stderr(err):
            out = agent_child.managed(self.hub)
        return out, [x for x in err.getvalue().splitlines() if x.strip()]

    def test_valid_list(self):
        self.conf("managed_repos=one:%s,two:%s" % (self.a, self.b))
        self.assertEqual(self.managed(), ([("one", self.a), ("two", self.b)], []))

    def test_missing_path_left_out_with_warning(self):
        self.conf("managed_repos=one:%s,gone:%s" % (self.a, os.path.join(self.a, "nope")))
        out, warns = self.managed()
        self.assertEqual(out, [("one", self.a)])
        self.assertEqual(len(warns), 1)
        self.assertIn("gone", warns[0])

    def test_hub_itself_refused(self):
        self.conf("managed_repos=me:%s,one:%s" % (self.hub, self.a))
        out, warns = self.managed()
        self.assertEqual(out, [("one", self.a)])
        self.assertEqual(len(warns), 1)
        self.assertIn("me", warns[0])

    def test_no_fact_gives_empty(self):
        self.assertEqual(self.managed(), ([], []))
        self.conf("version=1")
        self.assertEqual(self.managed(), ([], []))

    def test_relative_duplicate_and_malformed_left_out(self):
        self.conf("managed_repos=one:%s,one:%s,rel:sub/dir,junk,two:%s" % (self.a, self.b, self.b))
        out, warns = self.managed()
        self.assertEqual(out, [("one", self.a), ("two", self.b)])
        self.assertEqual(len(warns), 3)

    def test_conf_knows_key(self):
        self.assertIn("managed_repos", agent_conf.REPO_V1_SINGLE)


if __name__ == "__main__":
    unittest.main()
