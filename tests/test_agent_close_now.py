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

from scripthelp import ScriptCase, ROOT


def read(*parts):
    with open(os.path.join(ROOT, *parts)) as fh:
        return fh.read()


class CloseNowKeepsFields(ScriptCase):
    script = "agent-file.sh"

    def line(self):
        return [l for l in self.repo.read("agent_todo.txt").splitlines() if l.startswith("about-page | ")][0]

    def open_line(self):
        r = self.repo.run("agent-file.sh", "todo", "add", "about-page", "big", "build it", "60",
                          "--guess", "45", "--why", "similar task", "--builder", "Opus 5.5")
        self.assertOk(r)
        self.assertOk(self.repo.run("agent-file.sh", "todo", "stage", "about-page", "build"))
        self.assertOk(self.repo.run("agent-file.sh", "todo", "wait", "about-page", "on", "owner", "a question"))

    def test_next_keeps_builder_guess_stage_and_wait(self):
        self.open_line()
        before = self.line()
        for field in ("guess 45m", "builder Opus 5.5", "waiting owner since", "stage build"):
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

    def test_clean_does_not_prune_a_task_archive(self):
        # --clean prunes only the dated copies and the trim files: the name carries the task
        text = read("bin", "agent-start.sh")
        self.assertIn("agent_state.[0-9][0-9][0-9][0-9]-", text)


class CloseNowTexts(unittest.TestCase):
    def test_close_case_names_both_steps(self):
        text = read("skills", "close-case", "SKILL.md")
        self.assertIn("state save", text)
        self.assertIn("todo next", text)
        self.assertNotIn("todo add \"<name>\" big", text)

    def test_merge_deputy_saves_an_unfinished_state(self):
        self.assertIn("state save", read("agents", "merge-deputy.md"))

    def test_rule_names_the_saved_state(self):
        self.assertIn("state save", read("rules", "close-case.md"))


if __name__ == "__main__":
    unittest.main()
