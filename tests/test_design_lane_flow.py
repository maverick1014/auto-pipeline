"""design-lane-flow (requirements/phase-a-design-lane.md, examples 6, 7, 8, 9). One class per example.

6  `todo add ... --design`: the board shows stage design until `design done`; a `DESIGN DONE <task>` state line
   wakes agent-watch.sh like DONE PASS.
7  skills/design-lane/SKILL.md: frontmatter, the 5 slots, the order, mock first, the numbered list, near-clone in
   the same repo only, never the Workflow tool, the output file.
8  The task manager brief for a task with a locked design: no mock step, the approved mock is the UI CHECK reference.
9  Every new shipped file holds no private value.
"""

import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import test_agent_board as tb  # noqa: E402
import test_agent_watch as tw  # noqa: E402
from scripthelp import ROOT  # noqa: E402

SLOTS = ("brief", "examples", "mock", "domain", "architect")
NEW_FILES = ["skills/design-lane/SKILL.md"] + ["agents/design-%s.md" % s for s in ("brief", "examples", "mock", "architect")]


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def section(text, start, end=None):
    i = text.index(start)
    j = text.index(end, i + len(start)) if end else len(text)
    return text[i:j]


class TestExample6TodoAndBoard(tb.BoardCase):
    lang = "en"

    def test_todo_add_design_stores_the_flag(self):
        self.af("todo", "add", "dl", "big", "a design task", "40", "--design")
        self.assertIn(" | design", self.todo_line("dl"))

    def test_no_flag_no_field(self):
        self.af("todo", "add", "dl", "big", "a plain task", "40")
        self.assertNotIn("design", self.todo_line("dl").split(" | ", 3)[3])

    def test_the_board_shows_stage_design_until_design_done(self):
        self.af("todo", "add", "dl", "big", "a design task", "40", "--design")
        self.assertEqual(self.row(self.rows(), task="dl")["Status"], "design")
        self.af("design", "done", "dl")
        self.assertNotEqual(self.row(self.rows(), task="dl")["Status"], "design")
        self.assertIn("DESIGN DONE dl", self.state_text())

    def test_design_done_needs_a_design_task(self):
        self.af("todo", "add", "dl", "big", "a plain task", "40")
        result = self.af("design", "done", "dl", ok=False)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("DESIGN DONE", self.state_text())


class TestExample6BoardChinese(tb.BoardCase):
    lang = "zh"

    def test_the_what_field_called_design_is_not_the_flag(self):
        self.af("todo", "add", "xx", "big", "design", "40")
        result = self.af("design", "done", "xx", ok=False)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("DESIGN DONE", self.state_text())

    def test_the_chinese_board_names_the_stage(self):
        self.af("todo", "add", "dl", "big", "a design task", "40", "--design")
        self.assertEqual(self.row(self.rows(), task="dl")["Status"], "设计中")


class TestExample6WatchWake(tw.WatchCase):
    def test_a_design_done_line_wakes_the_watch_like_done_pass(self):
        line = "DESIGN DONE feat"
        self.screens(self.moving())
        self.append_on_read(2, line)
        text = self.out(self.watch())
        self.assertEqual(self.watch_line(text), "WATCH SIGNAL feat: " + line)

    def test_an_old_design_done_line_does_not_fire(self):
        self.append_state("DESIGN DONE feat")
        self.screens([tw.STILL])
        text = self.out(self.watch())
        self.assertNotIn("WATCH SIGNAL", text)


class TestExample7Skill(unittest.TestCase):
    def setUp(self):
        self.text = read("skills", "design-lane", "SKILL.md")

    def test_frontmatter(self):
        m = re.match(r"---\nname: design-lane\ndescription: (.+)\n---\n", self.text)
        self.assertTrue(m, self.text[:200])

    def test_names_the_five_slots(self):
        for slot in SLOTS:
            self.assertIn("`%s`" % slot, self.text)

    def test_the_order(self):
        order = [self.text.index(w) for w in ("D1", "D2", "D3", "Gate")]
        self.assertEqual(order, sorted(order))

    def test_mock_first_and_the_numbered_list(self):
        low = self.text.lower()
        self.assertIn("mock first", low)
        self.assertIn("numbered", low)
        self.assertIn("recommendation", low)
        self.assertIn("rules/questions.md", self.text)

    def test_near_clone_same_repo_only(self):
        self.assertRegex(self.text, r"(?i)near-clone")
        self.assertRegex(self.text, r"(?i)this repo only|same repo only|never another repo")

    def test_never_the_workflow_tool(self):
        self.assertRegex(self.text, r"(?i)never the (claude code )?workflow tool")

    def test_one_message_wave_and_the_output(self):
        self.assertRegex(self.text, r"(?i)one message")
        self.assertIn("requirements/<task>.md", self.text)
        self.assertIn("DESIGN DONE", self.text)
        self.assertIn("Artifact", self.text)

    def test_stays_short(self):
        self.assertLessEqual(len(self.text.splitlines()), 60)

    def test_default_agents_exist_and_domain_has_none(self):
        for slot in ("brief", "examples", "mock", "architect"):
            text = read("agents", "design-%s.md" % slot)
            self.assertTrue(re.match(r"---\nname: design-%s\ndescription: .+\n(?:.*\n)*?tools: .+\n" % slot, text), slot)
            self.assertNotIn("Agent", re.search(r"^tools: (.*)$", text, re.M).group(1).split(", "))
            self.assertRegex(text, r"(?is)\nNever\n.*start agents")
        self.assertFalse(os.path.exists(os.path.join(ROOT, "agents", "design-domain.md")))

    def test_the_resolver_defaults_exist(self):
        for slot in ("brief", "examples", "mock", "architect"):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, "agents", "design-%s.md" % slot)), slot)

    def test_a_bad_resolver_result_stops_the_lane(self):
        self.assertRegex(self.text, r"(?s)Exit 1.*stop the lane")

    def test_the_mock_agent_has_chrome(self):
        text = read("agents", "design-mock.md")
        tools = re.search(r"^tools: (.*)$", text, re.M).group(1)
        for tool in ("mcp__claude-in-chrome__navigate", "mcp__claude-in-chrome__computer", "mcp__claude-in-chrome__javascript_tool"):
            self.assertIn(tool, tools)
        self.assertNotIn("resize_window", tools)
        self.assertRegex(text, r"(?i)desktop")
        self.assertRegex(text, r"(?i)phone")


class TestFixOrder1(unittest.TestCase):
    def test_dispatch_2c_places_the_task_manager_by_steps_6_and_7(self):
        text = read("skills", "dispatch", "SKILL.md")
        c = [l for l in text.splitlines() if l.startswith("2c. ")][0]
        for want in ("steps 6 and 7", "origin/<task>", "todo where", "WATCH STALL", "Task Manager"):
            self.assertIn(want, c)
        self.assertNotIn("in the same worktree", c)

    def test_the_skill_keeps_drafts_out_of_git_and_stages_by_path(self):
        text = read("skills", "design-lane", "SKILL.md")
        self.assertIn("info/exclude", text)
        self.assertIn("mock/<task>-", text)
        self.assertRegex(text, r"(?i)remove `?design/<task>/")

    def test_the_start_text_tells_a_design_helper_to_report_into_the_state_file(self):
        text = read("bin", "agent-start.sh")
        self.assertIn("design-helper", text)
        self.assertIn("design done", text)

    def test_exclude_path_works_in_a_linked_worktree(self):
        self.assertIn("rev-parse --git-common-dir", read("skills", "design-lane", "SKILL.md"))

    def test_dispatch_names_the_fetch_and_the_reviewer_blocks(self):
        text = read("skills", "dispatch", "SKILL.md")
        self.assertIn('design fetch "<task>"', text)
        self.assertIn("Orca's create does not fetch", text)
        self.assertIn("a CORE REVIEW, SECURITY or CONTRACT CHECK", text)

    def test_roles_says_the_laptop(self):
        line = [l for l in read("rules", "roles.md").splitlines() if l.startswith("- Design Helper")][0]
        self.assertIn("the laptop", line)
        self.assertNotIn("machine with Chrome", line)

    def test_the_mock_agent_asks_for_no_png_file(self):
        self.assertNotIn(".png", read("agents", "design-mock.md"))


class TestHardening(tb.BoardCase):
    lang = "en"

    def test_2c_says_the_todo_line_exists_so_skip_todo_add(self):
        text = read("skills", "dispatch", "SKILL.md")
        c = [l for l in text.splitlines() if l.startswith("2c. ")][0]
        self.assertRegex(c, r"(?i)already exists.*skip `todo add`.*`todo where`")

    def test_todo_add_on_an_open_design_line_is_refused_and_keeps_the_line(self):
        self.af("todo", "add", "dl", "big", "a design task", "40", "--design")
        self.af("todo", "where", "dl", "laptop", "/tmp/dl")
        before = self.todo_line("dl")
        self.af("design", "done", "dl")
        done = self.todo_line("dl")
        self.assertIn(" | designed", done)
        r = self.af("todo", "add", "dl", "big", "a design task", "40", ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.todo_line("dl"), done)
        self.assertIn("/tmp/dl", done)
        r = self.af("todo", "add", "dl", "big", "again", "40", "--design", ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertNotEqual(before, done)


    def git_files(self):
        out = {}
        for n in ("agent_task_blocks.json", "agent_owner_claims.json", "agent_owner_words.json"):
            path = os.path.join(self.repo.dir, ".git", n)
            out[n] = open(path, "rb").read() if os.path.exists(path) else None
        return out

    def test_a_re_add_before_design_done_is_refused_and_design_done_still_works(self):
        self.af("todo", "add", "e1", "big", "design task", "40", "--design")
        self.af("todo", "where", "e1", "laptop", "/tmp/e1")
        before = self.todo_line("e1")
        r = self.af("todo", "add", "e1", "big", "design task", "40", ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.todo_line("e1"), before)
        self.af("design", "done", "e1")
        self.assertIn("DESIGN DONE e1", self.state_text())

    def test_a_refused_re_add_writes_nothing(self):
        self.af("todo", "add", "e2", "big", "design task", "40", "--design")
        before_line, before_files = self.todo_line("e2"), self.git_files()
        r = self.af("todo", "add", "e2", "big", "design task", "40", "--checks", "PR REVIEW,CORE REVIEW",
                    "--target", "production", "--owner-quote", "ship it", "--means", "publish", ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.todo_line("e2"), before_line)
        self.assertEqual(self.git_files(), before_files)


class TestExample8TaskManagerBrief(unittest.TestCase):
    def setUp(self):
        self.text = read("skills", "dispatch", "SKILL.md")
        self.brief = section(self.text, "## Task manager brief")

    def test_the_brief_has_a_design_line(self):
        self.assertRegex(self.brief, r"(?m)^DESIGN: ")

    def test_a_locked_design_with_an_approved_mock_has_no_mock_step(self):
        step = [l for l in self.brief.splitlines() if l.startswith(" 2 mock")][0]
        self.assertRegex(step, r"locked design")
        self.assertRegex(step, r"(?i)no mock step|skip")

    def test_the_approved_mock_is_the_ui_check_reference(self):
        design = [l for l in self.brief.splitlines() if l.startswith("DESIGN: ")][0]
        self.assertIn("UI CHECK", design)
        self.assertIn("failing tests", design)

    def test_dispatch_opens_the_design_helper(self):
        self.assertIn("--design", self.text)
        self.assertIn("Design Helper", self.text)
        self.assertIn("DESIGN DONE", self.text)

    def test_the_rules_name_the_lane(self):
        self.assertIn("design lane", read("rules", "routing.md").lower())
        self.assertIn("Design Helper", read("rules", "roles.md"))
        self.assertIn("design", read("rules", "ui.md").lower())
        self.assertIn("design-lane", read("rules", "map.md"))


class TestExample9NoPrivateValues(unittest.TestCase):
    BAD = [r"[A-Za-z0-9._-]+@[A-Za-z0-9-]+\.[a-z]{2,}", r"\d{10,}",
           r"(?i)nia" r"gawan", r"(?i)\bv[34]\b", r"(?i)v[34]-(plus|office)", r"(?i)\bpos (lite|pro)\b", r"(?i)shiya" r"wase"]

    def test_new_files_exist(self):
        for rel in NEW_FILES:
            self.assertTrue(os.path.exists(os.path.join(ROOT, rel)), rel)

    def test_no_private_value_in_a_new_shipped_file(self):
        for rel in NEW_FILES:
            text = read(*rel.split("/"))
            for pat in self.BAD:
                self.assertIsNone(re.search(pat, text), "%s holds %s" % (rel, pat))


if __name__ == "__main__":
    unittest.main()
