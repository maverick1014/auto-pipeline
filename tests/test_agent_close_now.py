"""close-now-keeps-data: close case, close now keeps the todo line's fields (todo next) and saves the
task manager's agent_state.txt before its worktree goes (state save).

One class per feature. Older task contracts: git log -p of this file.
"""

import glob
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import ScriptCase


class CloseNowKeepsFields(ScriptCase):
    script = "agent-file.sh"

    def line(self):
        return [l for l in self.repo.read("agent_todo.txt").splitlines() if l.startswith("about-page | ")][0]

    def open_line(self):
        r = self.repo.run("agent-file.sh", "todo", "add", "about-page", "big", "build it", "60",
                          "--guess", "45", "--why", "similar task", "--builder", "Opus 5.5")
        self.assertOk(r)
        self.assertOk(self.repo.run("agent-file.sh", "todo", "stage", "about-page", "verify"))
        self.assertOk(self.repo.run("agent-file.sh", "todo", "wait", "about-page", "on", "question", "a question"))

    def test_next_keeps_builder_guess_stage_and_wait(self):
        self.open_line()
        before = self.line()
        for field in ("guess 45m", "builder Opus 5.5", "waiting question since", "stage verify"):
            self.assertIn(field, before)
        r = self.repo.run("agent-file.sh", "todo", "next", "about-page", "unfinished; next: finish the form; branch about-page")
        self.assertOk(r)
        after = self.line()
        self.assertTrue(after.startswith("about-page | big | unfinished; next: finish the form; branch about-page | est 60m"), after)
        self.assertEqual(after.split(" | ", 3)[3], before.split(" | ", 3)[3])

    def test_next_refuses_a_missing_line_and_a_bad_text(self):
        self.assertNotEqual(self.repo.run("agent-file.sh", "todo", "next", "nobody", "x").returncode, 0)
        self.open_line()
        before = self.line()
        self.assertNotEqual(self.repo.run("agent-file.sh", "todo", "next", "about-page", "a | b").returncode, 0)
        self.assertNotEqual(self.repo.run("agent-file.sh", "todo", "next", "about-page", "").returncode, 0)
        self.assertEqual(self.line(), before)

    def test_next_refuses_a_design_line(self):
        self.assertOk(self.repo.run("agent-file.sh", "todo", "add", "about-page", "big", "d", "30", "--design"))
        self.assertNotEqual(self.repo.run("agent-file.sh", "todo", "next", "about-page", "x").returncode, 0)


class CloseNowSavesState(ScriptCase):
    script = "agent-file.sh"

    def worktree(self, text="REPORT about-page: click path /about\nTIME: est 60m, actual 40m, wait 5m\n"):
        wt = os.path.join(self.repo.base, "wt-about-page")
        os.makedirs(wt)
        with open(os.path.join(wt, "agent_state.txt"), "w") as fh:
            fh.write(text)
        return wt

    def archives(self):
        return sorted(glob.glob(self.repo.path("agent_state.about-page.*.txt")))

    def test_save_copies_the_state_into_the_main_repo_and_says_where(self):
        wt = self.worktree()
        r = self.repo.run("agent-file.sh", "state", "save", wt, "about-page")
        out = self.assertOk(r)
        files = self.archives()
        self.assertEqual(len(files), 1, out)
        with open(files[0]) as fh:
            self.assertIn("click path /about", fh.read())
        self.assertIn(os.path.basename(files[0]), out)
        self.assertTrue(os.path.exists(os.path.join(wt, "agent_state.txt")))

    def test_two_saves_never_overwrite_each_other(self):
        wt = self.worktree()
        self.assertOk(self.repo.run("agent-file.sh", "state", "save", wt, "about-page"))
        self.assertOk(self.repo.run("agent-file.sh", "state", "save", wt, "about-page"))
        self.assertEqual(len(self.archives()), 2)

    def test_no_state_file_is_said_not_failed(self):
        wt = os.path.join(self.repo.base, "empty-wt")
        os.makedirs(wt)
        out = self.assertOk(self.repo.run("agent-file.sh", "state", "save", wt, "about-page"))
        self.assertIn("no agent_state.txt", out)
        self.assertEqual(self.archives(), [])

    def test_save_refuses_a_bad_task_name(self):
        wt = self.worktree()
        self.assertNotEqual(self.repo.run("agent-file.sh", "state", "save", wt, "../x").returncode, 0)


class CloseGathersChecks(ScriptCase):
    """close-gathers-checks: state save also files the task's CHECK lines into the main agent_state.txt,
    so the gate on the pushed branch still sees the builder's blocks after the worktree is gone."""
    script = "agent-file.sh"
    BLOCKS = ("DIFF SCAN", "BUILD", "RELATED TESTS", "EXAMPLES TEST")

    def worktree(self):
        wt = os.path.join(self.repo.base, "wt-about-page")
        os.makedirs(wt)
        with open(os.path.join(wt, "agent_state.txt"), "w") as fh:
            for b in self.BLOCKS:
                fh.write("CHECK about-page %s: pass | by about-page Deputy | at abc123abc123 | ok | 2026-12-25 10:00\n" % b)
            fh.write("CHECK other-task BUILD: pass | by x | at abc123abc123 | ok | 2026-12-25 10:00\n")
        return wt

    def main_checks(self, task):
        path = self.repo.path("agent_state.txt")
        if not os.path.exists(path):
            return []
        with open(path) as fh:
            return [l for l in fh.read().splitlines() if l.startswith("CHECK %s " % task)]

    def test_save_files_the_four_builder_lines_and_says_so(self):
        wt = self.worktree()
        out = self.assertOk(self.repo.run("agent-file.sh", "state", "save", wt, "about-page"))
        lines = self.main_checks("about-page")
        self.assertEqual(len(lines), 4, lines)
        for b in self.BLOCKS:
            self.assertTrue(any(("CHECK about-page %s: pass" % b) in l for l in lines), b)
        self.assertIn("checks gather: about-page 4 lines", out)

    def test_save_twice_adds_no_duplicates(self):
        wt = self.worktree()
        self.assertOk(self.repo.run("agent-file.sh", "state", "save", wt, "about-page"))
        out = self.assertOk(self.repo.run("agent-file.sh", "state", "save", wt, "about-page"))
        self.assertEqual(len(self.main_checks("about-page")), 4)
        self.assertIn("checks gather: about-page 0 lines", out)

    def test_other_tasks_lines_are_not_copied(self):
        wt = self.worktree()
        self.assertOk(self.repo.run("agent-file.sh", "state", "save", wt, "about-page"))
        self.assertEqual(self.main_checks("other-task"), [])


if __name__ == "__main__":
    unittest.main()
