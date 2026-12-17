"""manager-answers-prompts (requirements/init-user-settings.md part B): the main manager or the registered CEO
answers the permission prompt of a pane it launched itself; any other pane still goes to the human; workers,
deputies and subagents never answer for others; the dispatch text names the permission modes."""

import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
BIN = os.path.join(os.path.dirname(HERE), "bin")
if BIN not in sys.path:
    sys.path.insert(0, BIN)
import agent_ceo_registry as ceo_reg  # noqa: E402
import agent_watch  # noqa: E402
import agent_watchfile  # noqa: E402
import test_agent_board as tb  # noqa: E402
import test_agent_guard as tg  # noqa: E402

ROOT = os.path.dirname(HERE)
OWN_WARN = ("WARN blocked on prompt alpha (40 min) -> answer it yourself (you launched it): read the pane, check "
            "the command is within the task, log it (agent-file.sh state add), then send the choice")
FOREIGN_WARN = "WARN blocked on prompt alpha (40 min) -> tell the human: only a human answers a permission prompt"


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


class TestWarnWording(tb.WatchBoardCase):
    lang = "en"

    def warns(self):
        e = tb.task_entry(self.alpha, changed="2026-11-02 14:58", confirmed="2026-11-02 14:58")
        e["prompt"] = "2026-11-02 14:20"
        self.watch(tasks={"alpha": e})
        import agent_board
        return [l for l in agent_board.board_warnings(self.repo.dir, "/p", tb.NOW) if "blocked on prompt" in l]

    def test_a_pane_the_manager_launched_says_answer_it_yourself(self):
        warn = self.warns()
        self.assertEqual(len(warn), 1, warn)
        self.assertTrue(warn[0].startswith(OWN_WARN), warn[0])
        self.assertNotIn("tell the human", warn[0])

    def test_a_human_direct_helper_pane_says_tell_the_human(self):
        with open(self.repo.path("agent_worktree.txt"), "a") as fh:
            fh.write("%s | task manager, human-direct | task: Alpha | since 2026-11-02 14:00 | pid 1 | host h "
                     "| session s9\n" % self.repo.dir)
        warn = self.warns()
        self.assertEqual(len(warn), 1, warn)
        self.assertTrue(warn[0].startswith(FOREIGN_WARN), warn[0])
        self.assertNotIn("answer it yourself", warn[0])

    def test_a_helper_joined_line_with_a_session_is_not_the_managers(self):
        with open(self.repo.path("agent_worktree.txt"), "w") as fh:
            fh.write("%s | alpha | working | since 2026-11-02 14:00 | pane term_x | session s9\n" % self.alpha)
        self.assertTrue(self.warns()[0].startswith(FOREIGN_WARN))


class TestWatchWording(unittest.TestCase):
    def test_own_and_foreign_stall_text(self):
        own = agent_watch.prompt_advice(True)
        self.assertIn("answer it yourself (you launched it)", own)
        self.assertNotIn("only a human", own)
        foreign = agent_watch.prompt_advice(False)
        self.assertIn("tell the human: only a human answers a permission prompt", foreign)
        self.assertEqual(foreign, agent_watch.HUMAN_ONLY)

    def test_who_launched_it(self):
        mine = ["/w/alpha | alpha | working | since 2026-11-02 14:00"]
        helper = mine + ["/r | task manager, human-direct | task: Alpha Task | since x | pid 1 | session s"]
        joined = ["/w/alpha | alpha | working | since x | pane term_1 | session s9"]
        f = agent_watchfile.manager_launched
        self.assertTrue(f(mine, "alpha"))
        self.assertFalse(f(helper, "alpha-task"))
        self.assertTrue(f(helper, "alpha"))
        self.assertFalse(f(joined, "alpha"))


class TestGuardPromptAnswers(tg.GuardCase):
    SEND1 = "orca terminal send --terminal term_own --text 1 --enter"

    def setUp(self):
        super().setUp()
        self.make_main()
        self.put_todo("alpha")
        self.put_launch("LAUNCH toolu_p1: tm-pane | task alpha | alpha Task Manager | since 2026-11-20 16:40 | "
                        "pid %d | by main | pane term_own" % tg.LIVE)

    def sub_bash(self, cmd, agent_type="auto-pipeline:worker"):
        return self.hook({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_use_id": "t1",
                          "tool_input": {"command": cmd, "description": "x"},
                          "agent_id": "a038d8ee18e4ea335", "agent_type": agent_type})

    def test_a_deputy_sending_1_to_another_pane_is_refused(self):
        r = self.sub_bash(self.SEND1, "auto-pipeline:fast-lane-deputy")
        self.assertBlocked(r, "permission prompt")

    def test_a_subagent_of_any_kind_is_refused_for_every_choice(self):
        for text in ("1", "2", "yes", "No", "$'\\x1b[B'"):
            cmd = "orca terminal send --terminal term_own --text %s --enter" % text
            self.assertBlocked(self.sub_bash(cmd), "permission prompt")

    def test_a_task_manager_is_refused(self):
        self.assertBlocked(self.pre_bash(self.SEND1, role="task-manager"), "permission prompt")

    def test_the_main_manager_may_answer_its_own_launched_pane(self):
        r = self.pre_bash(self.SEND1)
        self.assertAllowed(r)
        self.assertEqual(r.stderr.strip(), "")
        self.assertAllowed(self.pre_bash("orca terminal send --terminal term_own --text $'\\x1b[B' --enter"))

    def test_the_main_manager_answering_an_unknown_pane_is_warned_to_tell_the_human(self):
        r = self.pre_bash("orca terminal send --terminal term_other --text 1 --enter")
        self.assertAllowed(r)
        self.assertIn("not launched by you", r.stderr)

    def test_ordinary_text_to_a_pane_is_never_touched(self):
        for kw in ({}, {"role": "task-manager"}):
            self.assertAllowed(self.pre_bash('orca terminal send --terminal term_own --text "TELL ab12: read" '
                                             '--enter', **kw))
        self.assertAllowed(self.sub_bash('orca terminal send --terminal term_own --text "continue" --enter'))

    FORMS = {
        "enter only": "orca terminal send --terminal term_own --enter",
        "CR text": "orca terminal send --terminal term_own --text $'\\r'",
        "1 and newline": 'orca terminal send --terminal term_own --text "1\\n"',
        "1x no enter": "orca terminal send --terminal term_own --text 1x",
        "blank with enter": "orca terminal send --terminal term_own --text '  ' --enter",
        "y first": "orca terminal send --terminal term_own --text yes",
        "arrow": "orca terminal send --terminal term_own --text $'\\x1b[A' --enter",
        "retry request": "orca terminal send --terminal term_own --retry-request",
    }

    def test_every_form_of_an_answer_is_refused_for_a_subagent(self):
        for name, cmd in self.FORMS.items():
            with self.subTest(name):
                self.assertBlocked(self.sub_bash(cmd), "permission prompt")

    def test_every_form_of_an_answer_is_refused_for_a_task_manager_and_a_helper(self):
        for name, cmd in self.FORMS.items():
            with self.subTest(name):
                self.assertBlocked(self.pre_bash(cmd, role="task-manager"), "permission prompt")
                self.assertBlocked(self.pre_bash(cmd, pid=os.getppid()), "permission prompt")

    def test_a_subagent_is_refused_even_where_the_guard_has_no_context(self):
        bare = tempfile.mkdtemp(prefix="no_repo_")
        self.addCleanup(shutil.rmtree, bare, True)
        r = self.hook({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_use_id": "t9",
                       "tool_input": {"command": self.SEND1, "description": "x"}, "agent_id": "a1",
                       "agent_type": "auto-pipeline:worker"}, cwd=bare)
        self.assertBlocked(r, "permission prompt")

    def test_the_main_manager_may_send_every_form_to_its_own_pane(self):
        for name, cmd in self.FORMS.items():
            with self.subTest(name):
                r = self.pre_bash(cmd)
                self.assertAllowed(r)
                self.assertEqual(r.stderr.strip(), "")

    def test_the_default_worktree_create_pane_stays_own_after_its_reservation_is_gone(self):
        # dispatch step 7 uses the default pane: reserve-pane --name writes a durable LAUNCH record (PostToolUse);
        # the reservation itself is dropped at the pane's first measure, the pane stays the manager's own
        res = os.path.join(self.cfg, "reserve.json")
        with open(res, "w") as fh:
            json.dump({"jobs": [{"kind": "pane", "handle": "term_dflt", "what": "pane term_dflt"}]}, fh)
        cmd = "agent-room.sh reserve-pane --name alpha term_dflt"
        self.assertAllowed(self.pre_bash(cmd, tid="toolu_res"))
        self.assertAllowed(self.post_bash(cmd, "toolu_res", ""))
        rec = [l for l in self.launches() if "term_dflt" in l]
        self.assertEqual(len(rec), 1, self.launches())
        f = self.fields(rec[0])
        self.assertEqual((f["kind"], f["task"], f["by"], f["pane"]), ("tm-pane", "alpha", "main", "term_dflt"))
        os.remove(res)          # the reservation is gone
        r = self.pre_bash("orca terminal send --terminal term_dflt --text 1 --enter")
        self.assertAllowed(r)
        self.assertEqual(r.stderr.strip(), "")

    def test_no_record_from_a_reserve_by_another_role(self):
        cmd = "agent-room.sh reserve-pane --name alpha term_dflt"
        self.assertAllowed(self.post_bash(cmd, "toolu_res2", "", role="task-manager"))
        self.assertEqual([l for l in self.launches() if "term_dflt" in l], [])

    def test_the_pane_field_of_a_task_line_is_not_proof_of_launch(self):
        with open(self.repo.path("agent_worktree.txt"), "w") as fh:
            fh.write("/w/alpha | alpha | working | since 2026-11-20 16:00 | pane term_wt\n")
        r = self.pre_bash("orca terminal send --terminal term_wt --text 2 --enter")
        self.assertAllowed(r)
        self.assertIn("not launched by you", r.stderr)

    def test_a_helper_pane_is_refused_for_the_main_manager_too(self):
        with open(self.repo.path("agent_worktree.txt"), "w") as fh:
            fh.write("/w/beta | beta | working | since 2026-11-20 16:00 | pane term_h | session s9\n")
        self.assertBlocked(self.pre_bash("orca terminal send --terminal term_h --text 1 --enter"), "Helper")
        self.put_launch("LAUNCH toolu_p2: helper-pane | task alpha | alpha Helper | since 2026-11-20 16:40 | "
                        "pid %d | by main | pane term_hp" % tg.LIVE)
        self.assertBlocked(self.pre_bash("orca terminal send --terminal term_hp --text 1 --enter"), "Helper")

    def test_an_unknown_pane_is_only_warned(self):
        r = self.pre_bash("orca terminal send --terminal term_nobody --enter")
        self.assertAllowed(r)
        self.assertIn("not launched by you", r.stderr)

    def test_the_registered_ceo_may_answer(self):
        home = tempfile.mkdtemp(prefix="ceo_home_")
        self.addCleanup(shutil.rmtree, home, True)
        os.makedirs(os.path.join(home, ".auto-pipeline"))
        with open(os.path.join(home, ".auto-pipeline", "ceo.json"), "w") as fh:
            json.dump({"pid": os.getpid(), "pid_start": ceo_reg.lstart(os.getpid()), "session": "s1"}, fh)
        # a session that is not the main lock holder, and is the live CEO of this machine
        r = self.pre_bash(self.SEND1, pid=os.getppid(), extra_env={"HOME": home, "AGENT_FAKE_CLAUDE_PID": str(os.getpid())})
        self.assertAllowed(r)


class TestRuleText(unittest.TestCase):
    def test_dispatch_names_the_modes(self):
        t = read("skills", "dispatch", "SKILL.md")
        self.assertIn("--permission-mode", t)
        self.assertIn("bypassPermissions", t)
        self.assertIn("answer", t.lower())

    def test_rules_say_it(self):
        w = read("rules", "watch.md")
        self.assertIn("answer it yourself (you launched it)", w)
        self.assertNotIn("only a human answers a permission prompt, never an agent", w)
        self.assertIn("agent-file.sh state add", w)
        r = read("rules", "roles.md")
        self.assertIn("never approve for others", r)
        self.assertIn("orca terminal send", r)
        self.assertIn("agent-file.sh state add", read("rules", "ceo.md"))


if __name__ == "__main__":
    unittest.main()
