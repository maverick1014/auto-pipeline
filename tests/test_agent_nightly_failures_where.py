"""nightly-failures-local: the --failures rerun runs where the full run runs (full_run_where, Extra machines).

Examples (red <sha>: N failed on the base): where=remote -> every merge is rerun on the connected machine (the Orca
stub), never here; where=local -> runs here; a refused where -> one line, nothing run; the wall-time cap stops it.
The red run is made here (where=local); the where is then switched before --failures.
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from test_agent_nightly_remote import RemoteCase, ENV  # noqa: E402

CFG = ("import os, unittest\n\n\nclass C(unittest.TestCase):\n    def test_cfg(self):\n"
       "        name = 'co' + 'nf.txt'\n        with open(os.path.join('src', name)) as fh:\n"
       "            self.assertEqual(fh.read().strip(), 'on')\n")


class TestFailuresWhere(RemoteCase):

    def setUp(self):
        super().setUp()
        self.rec = os.path.join(self.repo.base, "rec.log")
        self.where("local")
        self.put({"tests/test_cfg.py": CFG, "src/conf.txt": "on\n"})
        conf = os.path.join(self.repo.dir, "agent_repo.conf")
        with open(conf) as fh:
            lines = [l for l in fh.read().splitlines() if not l.startswith("related_cmd")]
        lines.append("related_cmd=python3 -c \"import os;open('%s','a').write(os.getcwd()+chr(10))\" && "
                     "python3 -m unittest {modules}" % self.rec)
        with open(conf, "w") as fh:
            fh.write("\n".join(lines) + "\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "cfg")
        self.nightly("--start", "--wait")
        self.assertEqual(self.status_file()["result"], "green")
        self.merge("feat-a", {"docs/a.md": "a\n"}, "Merge feat-a (W8)")
        self.merge("feat-c", {"src/conf.txt": "off\n"}, "Merge feat-c (W8)")
        self.merge("feat-y", {"docs/b.md": "y\n"}, "Merge feat-y (W8)")
        self.nightly("--start", "--wait")
        self.assertEqual(self.status_file()["result"], "red")
        if os.path.exists(self.rec):                        # the red run's own misses rerun ran here (where=local)
            os.remove(self.rec)
        open(self.repo.orca_log, "w").close()

    def merge(self, branch, files, subject):                # onto the working branch, not main
        self.git("checkout", "-q", "-b", branch)
        self.put(files)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "work on " + branch)
        self.git("checkout", "-q", "ap-main-t")
        self.git("merge", "-q", "--no-ff", "-m", subject, branch)

    def cwds(self):
        try:
            with open(self.rec) as fh:
                return fh.read().splitlines()
        except OSError:
            return []

    def row(self, out):
        rows = [l for l in out.splitlines() if "test_cfg" in l]
        self.assertEqual(len(rows), 1, out)
        return rows[0]

    def test_remote_full_run_sends_the_rerun_to_that_machine(self):
        self.where("remote")
        self.machine()
        r = self.nightly("--failures")
        self.assertIn("Merge feat-c (W8)", self.row(r.stdout), r.stdout + r.stderr)
        self.assertIn("failures rerun starts on the connected machine %s" % ENV, r.stdout)
        cwds = self.cwds()
        self.assertEqual(len(cwds), 2, cwds)                # feat-a (green), feat-c (red): stops there
        self.assertTrue(all("/remote/%s/wts/" % ENV in c for c in cwds), cwds)
        self.assertEqual(self.left_over(), [])
        self.assertEqual(len([c for c in self.calls() if c[:2] == ["worktree", "create"]]), 2)

    def test_local_full_run_keeps_the_rerun_here(self):
        r = self.nightly("--failures")
        self.assertIn("Merge feat-c (W8)", self.row(r.stdout), r.stdout + r.stderr)
        self.assertIn("failures rerun starts here", r.stdout)
        cwds = self.cwds()
        self.assertEqual(len(cwds), 2, cwds)
        self.assertTrue(all("agent_nightly_wt_failures" in c for c in cwds), cwds)
        self.assertEqual(self.calls(), [], "no connected machine is asked")

    def test_refused_where_prints_one_line_and_runs_nothing(self):
        self.where("remote")                                # no machine named
        r = self.nightly("--failures")
        refusals = [l for l in r.stdout.splitlines() if "refused" in l]
        self.assertEqual(len(refusals), 1, r.stdout)
        self.assertIn("full_run_where=remote", refusals[0])
        self.assertEqual(self.cwds(), [], "nothing ran here")
        self.assertEqual(self.calls(), [])
        self.assertIn("unknown", self.row(r.stdout))        # never the newest merge as a guess

    def test_the_wall_time_cap_stops_the_rerun(self):
        r = self.nightly("--failures", env={"AGENT_NIGHTLY_RERUN_S": "0"})
        self.assertEqual(self.cwds(), [], "the cap was spent before the first merge")
        self.assertIn("unknown", self.row(r.stdout))


if __name__ == "__main__":
    unittest.main()
