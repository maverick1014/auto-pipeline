"""design-cancel-block: `agent-file.sh design cancel` and `agent-file.sh state block`.

a  design cancel on a design line: one commit with design/<task>/x.md and mock/<task>-mock.html, the DESIGN CANCELLED
   line, the todo line moved to agent_completed.txt as dropped with the reason
b  no design field: refused, no file or git change
c  nothing to stage: no commit, sha = HEAD, still the line and the drop
d  push fails (no remote): one line, exit 0, the commit stays
e  state block of 3 lines: 3 lines + one blank line, the date on the first only
f  empty stdin: refused
g  a line starting with "CHECK ": refused, file unchanged
h  the watch treats DESIGN CANCELLED as a signal
"""

import os
import shutil
import stat
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import test_agent_board as tb  # noqa: E402
import test_agent_watch as tw  # noqa: E402
from scripthelp import ROOT  # noqa: E402


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


class CancelCase(tb.BoardCase):
    lang = "en"

    def git(self, *args):
        out = subprocess.run(["git", "-C", self.work] + list(args), capture_output=True, text=True)
        return out.stdout.strip()

    def setUp(self):
        super().setUp()
        self.work = self.repo.dir
        path = os.path.join(self.repo.dir, ".git", "info", "exclude")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as fh:
            fh.write("design/\nagent_*.txt\n")

    def drafts(self, task="dl"):
        os.makedirs(os.path.join(self.work, "design", task))
        os.makedirs(os.path.join(self.work, "mock"), exist_ok=True)
        with open(os.path.join(self.work, "design", task, "x.md"), "w") as fh:
            fh.write("draft\n")
        with open(os.path.join(self.work, "mock", task + "-mock.html"), "w") as fh:
            fh.write("<html></html>\n")

    def completed(self):
        return self.repo.read("agent_completed.txt") or ""


class TestDesignCancel(CancelCase):
    def setUp(self):
        super().setUp()
        self.work = os.path.join(self.repo.base, "wt-dl")     # the task's linked worktree, its own branch
        subprocess.run(["git", "-C", self.repo.dir, "worktree", "add", "-q", "-b", "dl", self.work],
                       check=True, capture_output=True)

    def cancel(self, *args, ok=True):
        return self.af("design", "cancel", *args, cwd=self.work, ok=ok)

    def wstate(self):
        return self.state_text(folder=self.work)

    def test_a_commit_state_line_and_drop(self):
        self.af("todo", "add", "dl", "big", "a design task", "40", "--design")
        self.drafts()
        before = self.git("rev-parse", "HEAD")
        self.cancel("dl", "owner said no")
        files = self.git("show", "--name-only", "--format=%s", "HEAD").splitlines()
        self.assertEqual(files[0], "design cancelled: dl")
        self.assertEqual(sorted(f for f in files[1:] if f),["design/dl/x.md", "mock/dl-mock.html"])
        self.assertNotEqual(self.git("rev-parse", "HEAD"), before)
        sha = self.git("rev-parse", "--short=12", "HEAD")
        self.assertRegex(self.wstate(), r"DESIGN CANCELLED dl at %s: owner said no \| " % sha)
        self.assertIsNone(self.todo_line("dl"))
        done = [l for l in self.completed().splitlines() if " | dl | " in l][0]
        self.assertIn("dropped: design cancelled: owner said no; drafts ", done)
        self.assertIn("@" + sha, done)

    def test_b_no_design_field_is_refused_and_nothing_changes(self):
        self.af("todo", "add", "dl", "big", "a plain task", "40")
        self.drafts()
        before, todo = self.git("rev-parse", "HEAD"), self.repo.read("agent_todo.txt")
        state, status = self.wstate(), self.git("status", "--short")
        result = self.cancel("dl", "no", ok=False)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.git("rev-parse", "HEAD"), before)
        self.assertEqual(self.repo.read("agent_todo.txt"), todo)
        self.assertEqual(self.wstate(), state)
        self.assertEqual(self.git("status", "--short"), status)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")
        self.assertNotIn("dl", self.completed())

    def test_c_nothing_to_stage_no_commit_but_line_and_drop(self):
        self.af("todo", "add", "dl", "big", "a design task", "40", "--design")
        head = self.git("rev-parse", "HEAD")
        self.cancel("dl", "changed his mind")
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertIn("DESIGN CANCELLED dl at %s: changed his mind" % head[:12], self.wstate())
        self.assertIsNone(self.todo_line("dl"))
        self.assertIn("dropped: design cancelled: changed his mind", self.completed())

    def test_d_push_failure_is_one_line_and_the_commit_stays(self):
        self.af("todo", "add", "dl", "big", "a design task", "40", "--design")
        self.drafts()
        result = self.cancel("dl", "no")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.git("log", "-1", "--format=%s"), "design cancelled: dl")
        pushes = [l for l in (result.stdout + result.stderr).splitlines() if "push" in l.lower()]
        self.assertEqual(len(pushes), 1, pushes)
        self.assertIsNone(self.todo_line("dl"))

    def test_i_the_main_checkout_is_refused_and_nothing_changes(self):
        self.af("todo", "add", "dl", "big", "a design task", "40", "--design")
        self.work = self.repo.dir
        self.drafts("dl")
        remote = os.path.join(self.repo.base, "remote.git")
        subprocess.run(["git", "init", "-q", "--bare", remote], check=True, capture_output=True)
        self.git("remote", "add", "origin", remote)
        head, todo, state = self.git("rev-parse", "HEAD"), self.repo.read("agent_todo.txt"), self.state_text()
        result = self.af("design", "cancel", "dl", "no", ok=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("worktree", result.stderr + result.stdout)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")
        self.assertEqual(self.repo.read("agent_todo.txt"), todo)
        self.assertEqual(self.state_text(), state)
        self.assertEqual(self.completed(), "")
        self.assertEqual(os.listdir(os.path.join(remote, "refs", "heads")), [])

    def test_j_a_detached_head_is_refused_and_nothing_changes(self):
        self.af("todo", "add", "dl", "big", "a design task", "40", "--design")
        self.git("checkout", "-q", "--detach")
        self.drafts("dl")
        head, todo, state = self.git("rev-parse", "HEAD"), self.repo.read("agent_todo.txt"), self.wstate()
        result = self.cancel("dl", "no", ok=False)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")
        self.assertEqual(self.repo.read("agent_todo.txt"), todo)
        self.assertEqual(self.wstate(), state)

    def only(self, which):
        self.af("todo", "add", "dl", "big", "a design task", "40", "--design")
        self.drafts()
        if which == "design":
            os.remove(os.path.join(self.work, "mock", "dl-mock.html"))
        else:
            os.remove(os.path.join(self.work, "design", "dl", "x.md"))
        result = self.cancel("dl", "no")
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")
        self.assertEqual(self.git("log", "-1", "--format=%s"), "design cancelled: dl")
        self.assertIsNone(self.todo_line("dl"))
        self.assertIn("DESIGN CANCELLED dl at", self.wstate())
        return self.git("show", "--name-only", "--format=", "HEAD").split()

    def test_k_design_drafts_alone_are_committed(self):
        self.assertEqual(self.only("design"), ["design/dl/x.md"])

    def test_l_a_mock_alone_is_committed(self):
        self.assertEqual(self.only("mock"), ["mock/dl-mock.html"])

    def test_m_another_tasks_worktree_is_refused_and_nothing_changes(self):
        self.af("todo", "add", "dl", "big", "a design task", "40", "--design")
        remote = os.path.join(self.repo.base, "remote.git")
        subprocess.run(["git", "init", "-q", "--bare", remote], check=True, capture_output=True)
        self.git("remote", "add", "origin", remote)
        other = os.path.join(self.repo.base, "wt-other")
        subprocess.run(["git", "-C", self.repo.dir, "worktree", "add", "-q", "-b", "other", other],
                       check=True, capture_output=True)
        self.work = other
        self.drafts("dl")
        head, todo, state = self.git("rev-parse", "HEAD"), self.repo.read("agent_todo.txt"), self.state_text(folder=other)
        result = self.af("design", "cancel", "dl", "no", cwd=other, ok=False)
        self.assertEqual(result.returncode, 1)
        out = result.stderr + result.stdout
        self.assertIn("dl", out)
        self.assertIn("other", out)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")
        self.assertEqual(self.repo.read("agent_todo.txt"), todo)
        self.assertEqual(self.state_text(folder=other), state)
        self.assertEqual(os.listdir(os.path.join(remote, "refs", "heads")), [])

    def test_m_the_todo_where_path_also_names_the_folder(self):
        self.af("todo", "add", "dl", "big", "a design task", "40", "--design")
        other = os.path.join(self.repo.base, "wt-other")
        subprocess.run(["git", "-C", self.repo.dir, "worktree", "add", "-q", "-b", "other", other],
                       check=True, capture_output=True)
        self.af("todo", "where", "dl", "laptop", other)
        self.work = other
        self.af("design", "cancel", "dl", "no", cwd=other)
        self.assertIsNone(self.todo_line("dl"))

    def test_n_the_mock_is_staged_from_a_subfolder(self):
        self.af("todo", "add", "dl", "big", "a design task", "40", "--design")
        self.drafts()
        sub = os.path.join(self.work, "sub")
        os.makedirs(os.path.join(sub, "mock"))      # a look-alike under the cwd: an unquoted glob would expand to it
        with open(os.path.join(sub, "mock", "dl-other.html"), "w") as fh:
            fh.write("other\n")
        self.af("design", "cancel", "dl", "no", cwd=sub)
        self.assertIn("mock/dl-mock.html", self.git("show", "--name-only", "--format=", "HEAD").split())

    def test_p_an_empty_staged_list_commits_nothing_else(self):
        self.af("todo", "add", "dl", "big", "a design task", "40", "--design")
        self.drafts()
        with open(os.path.join(self.work, "other.txt"), "w") as fh:
            fh.write("unrelated\n")
        self.git("add", "other.txt")
        stubs = os.path.join(self.repo.base, "gitstub")
        os.makedirs(stubs)
        stub = os.path.join(stubs, "git")
        with open(stub, "w") as fh:     # `diff --name-only` prints nothing (a race), the rest is the real git
            fh.write('#!/bin/bash\ncase " $* " in *" diff "*" --name-only "*) exit 0;; esac\nexec %s "$@"\n' % shutil.which("git"))
        os.chmod(stub, os.stat(stub).st_mode | stat.S_IXUSR)
        head, todo = self.git("rev-parse", "HEAD"), self.repo.read("agent_todo.txt")
        result = self.repo.run("agent-file.sh", "design", "cancel", "dl", "no", cwd=self.work,
                               env={"AGENT_FAKE_NOW": tb.NOW, "AGENT_FAKE_HOST": tb.HOST,
                                    "PATH": stubs + os.pathsep + os.environ["PATH"]})
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(self.git("ls-tree", "-r", "--name-only", "HEAD").count("other.txt"), 0)
        self.assertEqual(self.repo.read("agent_todo.txt"), todo)

    def test_o_a_bad_name_is_refused_before_any_git_add(self):
        with open(os.path.join(self.repo.dir, "agent_todo.txt"), "a") as fh:
            fh.write(".. | big | x | est 5m | opened 2026-11-20 08:00 | by main | design\n")
        self.drafts()
        result = self.cancel("..", "no", ok=False)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")
        self.assertEqual(self.completed(), "")

    def test_usage_names_cancel(self):
        result = self.af("design", "nope", ok=False)
        self.assertIn("design done|cancel", result.stderr + result.stdout)

    def test_a_reason_is_needed(self):
        self.af("todo", "add", "dl", "big", "a design task", "40", "--design")
        result = self.cancel("dl", ok=False)
        self.assertEqual(result.returncode, 1)
        self.assertIsNotNone(self.todo_line("dl"))


class TestStateBlock(CancelCase):
    NOW_TAG = "2026-11-20 12:00"

    def block(self, text, ok=True):
        result = self.repo.run("agent-file.sh", "state", "block", stdin=text, env={"AGENT_FAKE_NOW": self.NOW_TAG})
        if ok:
            self.assertOk(result)
        return result

    def test_e_three_lines_one_blank_line_date_on_the_first(self):
        self.block("=== REPORT x\n  line two\n  line three\n")
        self.assertEqual(self.state_text(), "=== REPORT x | %s\n  line two\n  line three\n\n" % self.NOW_TAG)

    def test_e_two_blocks_are_separated_by_one_blank_line(self):
        self.block("a\nb\n")
        self.block("c\n")
        self.assertEqual(self.state_text(), "a | %s\nb\n\nc | %s\n\n" % (self.NOW_TAG, self.NOW_TAG))

    def test_f_empty_stdin_is_refused(self):
        for text in ("", "\n\n"):
            result = self.block(text, ok=False)
            self.assertEqual(result.returncode, 1)
        self.assertEqual(self.state_text(), "")

    def test_g_a_check_line_is_refused_file_unchanged(self):
        self.block("keep\n")
        before = self.state_text()
        result = self.block("fine\nCHECK dl BUILD: pass\n", ok=False)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.state_text(), before)

    def test_a_blank_line_inside_is_refused(self):
        result = self.block("a\n\nb\n", ok=False)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.state_text(), "")


class TestWatchSignal(tw.WatchCase):
    def test_h_a_design_cancelled_line_wakes_the_watch(self):
        line = "DESIGN CANCELLED feat at abcdef123456: owner said no"
        self.screens(self.moving())
        self.append_on_read(2, line)
        text = self.out(self.watch())
        self.assertEqual(self.watch_line(text), "WATCH SIGNAL feat: " + line)

    def test_h_the_watch_patterns_name_it(self):
        self.assertIn("DESIGN CANCELLED", read("bin", "agent-watch.sh"))
        self.assertIn("DESIGN CANCELLED", read("bin", "agent_watch.py"))


class TestText(unittest.TestCase):
    def test_design_cancelled_stands_next_to_design_done(self):
        for parts in (("skills", "dispatch", "SKILL.md"), ("bin", "agent-start.sh"), ("GLOSSARY.md",), ("rules", "roles.md")):
            self.assertIn("DESIGN CANCELLED", read(*parts), parts)

    def test_principles_names_state_block(self):
        line = [l for l in read("PRINCIPLES.md").splitlines() if l.startswith("- A state line:")][0]
        self.assertIn("agent-file.sh state block", line)

    def test_design_lane_skill_has_the_cancel_step(self):
        self.assertIn('design cancel "<task>"', read("skills", "design-lane", "SKILL.md"))

    def test_dispatch_2c_handles_design_cancelled(self):
        c = [l for l in read("skills", "dispatch", "SKILL.md").splitlines() if l.startswith("2c. ")][0]
        self.assertIn("DESIGN CANCELLED", c)


if __name__ == "__main__":
    unittest.main()
