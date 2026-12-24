"""settings-cleanup section 2: a removed setting that is still stored never breaks a start; it is said once, by name.

Requirement: requirements/settings-cleanup.md ("ignore unknown keys, say once"). Two places can still hold one: the
stored Configure values of this profile, and the repo's agent_repo.conf (the retired sharing facts and name list). The
line names the keys, never a value: a removed setting held private names. The two removed machine settings are said by
their own move line (tests/test_agent_machines.py, tests/test_agent_settings.py).
"""

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
import agent_conf  # noqa: E402
from scripthelp import ScriptCase  # noqa: E402
from test_agent_settings import Home, run_cli  # noqa: E402

STORED = {"todo_before_agent": False, "private_names": "fake-secret-name", "task_files": "ideas,todo",
          "leader_transcript_folder": "~/fake-folder", "language": "zh"}
GONE = ("leader_transcript_folder", "private_names", "task_files", "todo_before_agent")


class GoneCase(unittest.TestCase):
    def setUp(self):
        self.h = Home()
        self.addCleanup(self.h.close)

    def migrate(self):
        res = run_cli(["migrate", self.h.repo], self.h.env())
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout.splitlines()

    def repo_conf(self, text):
        with open(os.path.join(self.h.repo, "agent_repo.conf"), "w") as fh:
            fh.write(text)


class TestStoredInConfigure(GoneCase):
    def test_one_line_names_them_once_and_never_a_value(self):
        self.h.configure(STORED)
        out = self.migrate()
        self.assertEqual(len(out), 1, out)
        for key in GONE:
            self.assertIn(key, out[0])
        for word in ("language", "fake-secret-name", "fake-folder", "ideas,todo"):
            self.assertNotIn(word, out[0])
        self.assertEqual(self.migrate(), [])
        self.assertEqual(self.h.calls(), [], "nothing is written into Configure for it")

    def test_a_key_that_shows_up_later_is_said_alone(self):
        self.h.configure({"task_take": "anyone"})
        self.assertEqual(len(self.migrate()), 1)
        self.h.configure({"task_take": "anyone", "data_branch": "fake-branch"})
        out = self.migrate()
        self.assertEqual(len(out), 1, out)
        self.assertIn("data_branch", out[0])
        self.assertNotIn("task_take", out[0])
        self.assertEqual(self.migrate(), [])

    def test_the_moved_machine_settings_have_their_own_line_only(self):
        self.h.configure({"full_run_machine": "box-one", "extra_machines": "box-two"})
        out = self.migrate()
        self.assertEqual(len(out), 1, out)
        self.assertIn("Full run machine (old)", out[0])
        self.assertEqual(self.migrate(), [])

    def test_known_settings_say_nothing(self):
        self.h.configure({s["key"]: s["default"] for s in agent_conf.SETTINGS})
        self.assertEqual(self.migrate(), [])

    def test_the_other_values_are_read_and_the_table_shows_no_gone_row(self):
        self.h.configure(STORED)
        env = self.h.env()
        self.assertEqual(agent_conf.get("language", env), "zh")
        self.assertEqual(agent_conf.warnings(env), [])
        shown = run_cli(["show"], env)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertEqual(len([l for l in shown.stdout.splitlines() if l.startswith("|")]) - 2, len(agent_conf.SETTINGS))
        self.assertNotIn("fake-secret-name", shown.stdout)


class TestLeftInTheRepoFile(GoneCase):
    def test_one_line_per_repo_names_the_lines_nothing_reads(self):
        self.repo_conf("version=1\ntask_files = ideas,todo\nprivate_names=fake-secret-name\n# data_branch=x\ntask_place=data\n")
        out = self.migrate()
        self.assertEqual(len(out), 1, out)
        for word in ("agent_repo.conf", "task_files", "private_names"):
            self.assertIn(word, out[0])
        for word in ("data_branch", "task_place", "version", "fake-secret-name"):
            self.assertNotIn(word, out[0])
        self.assertEqual(self.migrate(), [])
        before = self.h.repo
        self.h.repo = os.path.join(self.h.base, "repo-two")
        os.makedirs(self.h.repo)
        self.repo_conf("task_take=anyone\n")
        self.assertEqual(len(self.migrate()), 1, "another repo has its own line")
        self.h.repo = before
        self.assertEqual(self.migrate(), [])

    def test_a_repo_file_without_them_says_nothing(self):
        self.repo_conf("version=1\ntask_place=tree\nprivacy_allow=x\nsome_repo_fact=1\n")
        self.assertEqual(self.migrate(), [])


class TestTheStart(ScriptCase):
    script = "agent-start.sh"

    def test_a_start_with_every_removed_key_stored_goes_through_and_says_it_once(self):
        self.repo._settings(lambda o: o.update(dict(STORED, task_take="anyone", data_branch="x", language="en")))
        for n in (1, 0):
            res = self.repo.run("agent-start.sh", env={"AGENT_ROLE": "task-manager"})
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertNotIn("Traceback", res.stdout + res.stderr)
            self.assertNotIn("fake-secret-name", res.stdout + res.stderr)
            self.assertEqual(len([l for l in res.stdout.splitlines() if "todo_before_agent" in l]), n, res.stdout)


if __name__ == "__main__":
    unittest.main()
