"""agent_level.fill quotes every path and module: the run: text is run by a shell (release bar), and a Next.js
route-group folder "(settings)" or a "[id]" folder is a shell syntax error unquoted."""

import shlex
import subprocess
import sys
import unittest

from scripthelp import BIN

sys.path.insert(0, BIN)
import agent_level  # noqa: E402

ODD = ["apps/a/(settings)/x.test.tsx", "apps/b/[id]/y.test.tsx"]


class TestFillQuotes(unittest.TestCase):
    def test_odd_paths_are_valid_shell_and_round_trip(self):
        out = agent_level.fill("npx vitest run {tests}", ODD)
        subprocess.run(["bash", "-n", "-c", out], check=True)
        self.assertEqual(shlex.split(out), ["npx", "vitest", "run"] + ODD)

    def test_no_slot_appends_quoted_paths(self):
        out = agent_level.fill("npx vitest run", ODD)
        subprocess.run(["bash", "-n", "-c", out], check=True)
        self.assertEqual(shlex.split(out), ["npx", "vitest", "run"] + ODD)

    def test_plain_path_stays_unquoted(self):
        self.assertEqual(agent_level.fill("python3 tests/run.py {tests}", ["tests/test_a.py"]),
                         "python3 tests/run.py tests/test_a.py")
        self.assertEqual(agent_level.fill("pytest", ["tests/test_a.py"]), "pytest tests/test_a.py")

    def test_modules_slot_quotes_too(self):
        out = agent_level.fill("python3 -m unittest {modules}", ["tests/test_a.py", "tests/a b/test_c.py::K"])
        subprocess.run(["bash", "-n", "-c", out], check=True)
        self.assertEqual(shlex.split(out), ["python3", "-m", "unittest", "tests.test_a", "tests.a b.test_c.K"])
        self.assertEqual(agent_level.fill("python3 -m unittest {modules}", ["tests/test_a.py"]),
                         "python3 -m unittest tests.test_a")


if __name__ == "__main__":
    unittest.main()
