"""Guard tests of the `terminal` runtime (requirements/terminal-parity.md, section A): a Terminal.app window that
agent-runtime.sh launches, types into or closes is a pane launch, a pane send and a pane close, as under orca.

Every call goes through agent-guard.sh, so its prefilter is tested too. No command here holds a word that starts
python for another reason (see re_words in agent-guard.sh)."""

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
import test_agent_guard as tg  # noqa: E402
import test_agent_hub_seat as th  # noqa: E402
from test_model_floor import OPUS, transcript  # noqa: E402

RT = "/p/bin/agent-runtime.sh"
HANDLE = "terminal:812:ttys004"
CLAUDE = '"AGENT_ROLE=task-manager claude --name x"'


def launch(task="about-page", path="/w/about-page", head=RT, tail=""):
    return '%s launch %s "%s Task Manager" %s%s' % (head, path, task, CLAUDE, tail)


class WindowCase(tg.GuardCase):
    def setUp(self):
        super().setUp()
        self.make_main()
        self.put_todo("about-page")

    def fresh(self):
        open(self.repo.path("agent_state.txt"), "w").close()

    def own_window(self, handle=HANDLE, kind="tm-pane", key="toolu_w1"):
        self.put_launch("LAUNCH %s: %s | task about-page | about-page Task Manager | since 2026-11-20 16:40 | "
                        "pid %d | by main | pane %s" % (key, kind, tg.LIVE, handle))

    def sub_bash(self, cmd):
        return self.hook({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_use_id": self.tid(),
                          "tool_input": {"command": cmd, "description": "x"},
                          "agent_id": "a038d8ee18e4ea335", "agent_type": "auto-pipeline:worker"})

    def assertRecorded(self, r, worktree="/w/about-page"):
        self.assertAllowed(r)
        f = self.one_launch()
        self.assertEqual((f["kind"], f["task"], f["title"], f["by"], f.get("worktree")),
                         ("tm-pane", "about-page", "about-page Task Manager", "main", worktree))


class TestWindowLaunch(WindowCase):
    def test_a_launch_is_recorded_and_shows_the_dispatch_pointer(self):
        r = self.pre_bash(launch())
        self.assertRecorded(r)
        self.assertEqual(json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"], tg.POINT_DISPATCH)

    def test_the_record_gets_the_handle_of_the_output(self):
        r = self.pre_bash(launch())
        self.assertAllowed(self.post_bash(launch(), r.tid, HANDLE + "\n"))
        self.assertEqual(self.one_launch()["pane"], HANDLE)

    def test_two_launches_in_one_call_get_their_handles_in_order(self):
        self.put_todo("about-page", "shop")
        cmd = launch() + "\n" + launch("shop", "/w/shop")
        r = self.pre_bash(cmd)
        self.assertAllowed(self.post_bash(cmd, r.tid, "terminal:7:ttys001\nterminal:8:ttys002\n"))
        got = {f["task"]: f["pane"] for f in map(self.fields, self.launches())}
        self.assertEqual(got, {"about-page": "terminal:7:ttys001", "shop": "terminal:8:ttys002"})

    def test_a_failed_launch_leaves_the_record_without_a_pane(self):
        r = self.pre_bash(launch())
        self.assertAllowed(self.post_bash(launch(), r.tid, "agent-runtime: launch failed\n"))
        self.assertNotIn("pane", self.one_launch())

    def test_a_task_that_is_not_open_is_blocked(self):
        self.assertBlocked(self.pre_bash(launch("ghost")), "ghost", "not an open todo task")
        self.assertEqual(self.launches(), [])

    def test_a_title_that_names_no_task_is_blocked(self):
        self.assertBlocked(self.pre_bash('%s launch /w/x "My window" "claude"' % RT), "names no open todo task")

    FORMS = {
        "redirections at the end": launch(tail=" 2>&1 </dev/null"),
        "redirection with a target word": launch(tail=" 2> /dev/null"),
        "redirection before the words": launch(head="%s" % RT).replace(" launch ", " launch 2>/dev/null ", 1),
        "tab launch": launch().replace(" launch ", " launch --tab ", 1),
        "quoted script path": launch(head='"%s"' % RT),
        "bash before the script": launch(head="bash " + RT),
        "bash with an option": launch(head="/bin/bash -x " + RT),
        "zsh before the script": launch(head="zsh " + RT),
        "a variable before the script": launch(head="AGENT_RUNTIME=terminal " + RT),
        "a variable before bash": launch(head="AGENT_RUNTIME=terminal bash " + RT),
        "inside a substitution": "H=$(%s)" % launch(),
        "the sourced form": ". %s; %s" % (RT, launch().replace(RT + " launch", "runtime_launch", 1)),
        "backslash-newline before the verb": launch().replace(" launch ", " \\\n  launch ", 1),
        "tab before the verb": launch().replace(" launch ", "\tlaunch ", 1),
        "redirection before the verb": launch().replace(" launch ", " 2>/dev/null launch ", 1),
        "quoted verb": launch().replace(" launch ", " 'launch' ", 1),
    }

    def test_every_form_of_a_launch_is_recorded(self):
        for name, cmd in self.FORMS.items():
            with self.subTest(name):
                self.fresh()
                self.assertRecorded(self.pre_bash(cmd))

    def test_every_form_of_a_launch_is_refused_for_a_task_that_is_not_open(self):
        for name, cmd in self.FORMS.items():
            with self.subTest(name):
                self.fresh()
                self.assertBlocked(self.pre_bash(cmd.replace("about-page", "ghost")), "ghost")
                self.assertEqual(self.launches(), [])

    def test_a_worktree_in_a_variable_is_expanded(self):
        self.assertRecorded(self.pre_bash("WT=/w/about-page; " + launch(path='"$WT"')))

    def test_a_home_path_is_expanded(self):
        r = self.pre_bash(launch(path=os.path.join("~", "about-page")), extra_env={"HOME": self.repo.base})
        self.assertRecorded(r, os.path.join(self.repo.base, "about-page"))

    def test_an_unknown_title_is_allowed(self):
        self.assertAllowed(self.pre_bash('%s launch /w/x "$T" "claude"' % RT))
        self.assertEqual(len(self.launches()), 1)

    def test_a_launch_cut_before_its_title_is_blocked(self):
        for cmd in ("%s launch /w/about-page" % RT, "%s launch" % RT,
                    '%s launch $(pwd)/w "about-page Task Manager" "claude"' % RT):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.pre_bash(cmd), "names no open todo task")

    def test_a_command_in_a_substitution_does_not_hide_the_task(self):
        self.assertBlocked(self.pre_bash('WT=/w/x; %s launch "$WT" "ghost Task Manager" $(cat cmd)' % RT), "ghost")

    def test_words_that_only_name_the_script_are_no_launch(self):
        for cmd in ('echo "agent-runtime.sh launch /w x y"', "grep launch bin/agent-runtime.sh",
                    '%s osa launch-window /w "My window" claude' % RT, "%s kind" % RT, "%s read 812" % RT):
            with self.subTest(cmd=cmd):
                r = self.pre_bash(cmd)
                self.assertEqual((r.returncode, r.stderr), (0, ""))
                self.assertEqual(self.launches(), [])

    def test_a_task_manager_launch_is_recorded_under_its_own_task(self):
        wt = self.task_worktree("about-page")
        self.worktree_lines((wt, "about-page", "working"))
        r = self.pre_bash(launch("ghost"), role="task-manager", cwd=wt)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        f = self.one_launch(wt)
        self.assertEqual((f["task"], f["by"]), ("about-page", "tm"))


class TestWindowIntoAHubWorktree(th.HubCase):
    def window(self, path, command, **env):
        return self.pre_bash('%s launch %s "fix-x Task Manager" "%s"' % (RT, path, command), cwd=self.hub,
                             extra_env=dict(self.env, **env))

    def setUp(self):
        super().setUp()
        gd = th.git(self.wt, "rev-parse", "--path-format=absolute", "--git-dir")
        gd = (gd if isinstance(gd, str) else gd.stdout).strip()
        with open(os.path.join(gd, "agent_hub"), "w") as fh:
            fh.write(self.hub + "\n")

    def test_it_needs_ap_hub_by_full_path_and_by_home_path(self):
        self.assertBlocked(self.window(self.wt, "AGENT_ROLE=task-manager claude"), "AP_HUB")
        home = os.path.dirname(self.wt)
        self.assertBlocked(self.window(os.path.join("~", os.path.basename(self.wt)), "AGENT_ROLE=task-manager claude", HOME=home),
                           "AP_HUB")

    def test_with_ap_hub_it_is_allowed(self):
        self.assertAllowed(self.window(self.wt, "AGENT_ROLE=task-manager AP_HUB=%s claude" % self.hub))


class TestWindowRecordEnds(WindowCase):
    def kept(self):
        return [self.fields(l)["pane"] for l in self.launches()]

    def close(self, cmd, post=True):
        self.fresh()
        self.own_window()
        self.own_window("terminal:81:ttys004", key="toolu_w2")
        r = self.pre_bash(cmd)
        self.assertAllowed(r)
        if post:
            self.assertAllowed(self.post_bash(cmd, r.tid, ""))
        return self.kept()

    def test_a_close_drops_the_record_of_that_window_only(self):
        for cmd in ("%s close %s" % (RT, HANDLE), "%s close 812" % RT, "bash %s close 812" % RT,
                    "%s close 2>/dev/null 812" % RT, "%s close 812 >/dev/null 2>&1" % RT,
                    ". %s; runtime_close 812" % RT):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.close(cmd), ["terminal:81:ttys004"])

    def test_a_close_that_failed_keeps_the_record(self):
        # a Bash call that exits non-zero has no PostToolUse
        self.assertEqual(self.close("%s close 812" % RT, post=False), [HANDLE, "terminal:81:ttys004"])

    def reserve(self, handle, **kw):
        self.fresh()
        cmd = "/p/bin/agent-room.sh reserve-pane --name about-page %s" % handle
        r = self.pre_bash(cmd, **kw)
        self.assertAllowed(r)
        self.assertAllowed(self.post_bash(cmd, r.tid, "", **kw))
        return [self.fields(l) for l in self.launches()]

    def test_a_reserved_window_is_the_managers_own(self):
        f = self.reserve(HANDLE)
        self.assertEqual([(x["key"], x["kind"], x["task"], x["by"], x["pane"]) for x in f],
                         [("reserve_" + HANDLE, "tm-pane", "about-page", "main", HANDLE)])

    def test_any_other_handle_with_a_colon_writes_no_record(self):
        for handle in ("terminal:812", "terminal:x:ttys004", "terminal:812:pts4", "terminal:812:ttys004:9",
                       "term:812:ttys004"):
            with self.subTest(handle=handle):
                self.assertEqual(self.reserve(handle), [])


class TestWindowPromptAnswer(WindowCase):
    """`agent-runtime.sh type` is the only send of the terminal runtime: the prompt-answer rule holds for it."""

    ANSWERS = ("type 812 ttys004 1", "type %s 1" % HANDLE, "type %s 1 >/dev/null" % HANDLE,
               'type "$H" 1 2> /dev/null', "type 2>/dev/null 812 ttys004 1", "type 812 ttys004 $(printf 1)",
               'type 812 ttys004 ""', 'type "$H" 1 0</dev/null', 'type "$H" 1 <<< x', 'type "$H" 1 <<EOF\nx\nEOF',
               "type 812 ttys004", "type %s" % HANDLE, "type 812 ttys004 yes")

    def test_a_subagent_never_answers(self):
        self.own_window()
        for a in self.ANSWERS:
            for head in (RT, "bash " + RT):
                with self.subTest(a=a, head=head):
                    self.assertBlocked(self.sub_bash("%s %s" % (head, a)), "permission prompt")
        self.assertBlocked(self.sub_bash(". %s; runtime_type 812 ttys004 1" % RT), "permission prompt")

    def test_nothing_between_the_script_and_the_verb_hides_an_answer(self):
        self.own_window()
        for a in ("2>/dev/null type 812 ttys004 1", ">/dev/null 2>&1 type %s 1" % HANDLE, '"type" 812 ttys004 1',
                  "'type' %s 1" % HANDLE, '2>/dev/null "type" 812 ttys004 1'):
            with self.subTest(a=a):
                self.assertBlocked(self.sub_bash("%s %s" % (RT, a)), "permission prompt")

    def test_a_third_word_does_not_hide_an_answer(self):
        self.own_window()
        for a in ('type "$H" 1 more', 'type 812 "$T" 1'):
            with self.subTest(a=a):
                self.assertBlocked(self.sub_bash("%s %s" % (RT, a)), "permission prompt")

    def test_a_task_manager_and_a_helper_never_answer(self):
        self.own_window()
        for kw in ({"role": "task-manager"}, {"pid": os.getppid()}):
            with self.subTest(kw=kw):
                self.assertBlocked(self.pre_bash("%s type 812 ttys004 1" % RT, **kw), "permission prompt")

    def test_the_main_manager_answers_a_window_it_launched(self):
        self.own_window()
        for a in ("type 812 ttys004 1", "type %s 1" % HANDLE):
            with self.subTest(a=a):
                r = self.pre_bash("%s %s" % (RT, a))
                self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_the_main_manager_is_warned_about_a_window_it_did_not_launch(self):
        r = self.pre_bash("%s type 812 ttys004 1" % RT)
        self.assertAllowed(r)
        self.assertIn("not launched by you", r.stderr)

    def test_a_window_with_the_same_id_and_another_tty_is_not_the_same(self):
        self.own_window("terminal:812:ttys009")
        self.assertIn("not launched by you", self.pre_bash("%s type 812 ttys004 1" % RT).stderr)

    def human_windows(self):
        def helper_pane():
            self.own_window(kind="helper-pane")

        def joined():
            with open(self.repo.path("agent_worktree.txt"), "w") as fh:
                fh.write("/w/beta | beta | working | since 2026-11-20 16:00 | pane %s | session s9\n" % HANDLE)
        return (helper_pane, joined)

    def test_the_window_of_a_helper_is_only_answered_by_a_human(self):
        for put in self.human_windows():
            with self.subTest(put.__name__):
                self.fresh()
                put()
                self.assertBlocked(self.pre_bash("%s type 812 ttys004 1" % RT), "only a human answers")

    def ceo(self, cmd):
        home = tempfile.mkdtemp(prefix="reg_home_")
        self.addCleanup(shutil.rmtree, home, True)
        os.makedirs(os.path.join(home, ".auto-pipeline"))
        with open(os.path.join(home, ".auto-pipeline", "ceo.json"), "w") as fh:
            json.dump({"pid": os.getpid(), "pid_start": ceo_reg.lstart(os.getpid()), "session": "s1"}, fh)
        return self.pre_bash(cmd, pid=os.getppid(),
                             extra_env={"HOME": home, "AGENT_FAKE_CLAUDE_PID": str(os.getpid())})

    def test_the_registered_ceo_answers_under_the_same_pane_rules(self):
        cmd = "%s type 812 ttys004 1" % RT
        r = self.ceo(cmd)
        self.assertAllowed(r)
        self.assertIn("not launched by you", r.stderr)
        self.own_window()
        self.assertEqual((self.ceo(cmd).returncode, self.ceo(cmd).stderr), (0, ""))
        self.fresh()
        self.own_window(kind="helper-pane")
        self.assertBlocked(self.ceo(cmd), "only a human answers")

    def test_ordinary_text_is_no_answer(self):
        for text in ('"/goal ship the page"', '"TELL ab12cd34: read the block"'):
            for a in ("812 ttys004", HANDLE):
                with self.subTest(text=text, a=a):
                    cmd = "%s type %s %s" % (RT, a, text)
                    self.assertEqual((self.pre_bash(cmd).returncode, self.pre_bash(cmd).stderr), (0, ""))
                    self.assertAllowed(self.pre_bash(cmd, role="task-manager"))

    def test_the_model_header_of_typed_text_is_checked(self):
        transcript(os.path.join(self.cfg, "t.jsonl"), OPUS)
        for a in ("812 ttys004", HANDLE):
            with self.subTest(a=a):
                r = self.pre_bash('%s type %s "[fable-5 high] go"' % (RT, a))
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn("is not your model", r.stderr)


class TestPrefilterQuotes(WindowCase):
    """Quotes or a backslash inside a word must not keep python from running (the prefilter matches the command
    with quotes and backslashes removed)."""

    def test_a_ghost_launch_with_quotes_in_a_word_is_blocked(self):
        for cmd in ('/p/bin/agent-runtime"".sh launch /w/x "ghost Task Manager" claude',
                    '/p/bin/agent-runtime.sh la""unch /w/x "ghost Task Manager" claude',
                    '/p/bin/agent-runtime.sh la\\unch /w/x "ghost Task Manager" claude',
                    '. /p/bin/agent-runtime.sh; runtime_la""unch /w/x "ghost Task Manager" claude',
                    '/p/bin/agent-runtime.sh lau\\nch /w/x "ghost Task Manager" claude',
                    '/p/bin/agent-ru\\ntime.sh launch /w/x "ghost Task Manager" claude',
                    '. /p/bin/agent-runtime.sh; runtime_lau\\nch /w/x "ghost Task Manager" claude',
                    'orca termi\\nal create --worktree path:/w/x --title "ghost Task Manager" --json',
                    'o""rca terminal create --worktree path:/w/x --title "ghost Task Manager" --json'):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.pre_bash(cmd), "ghost")

    def test_a_subagent_type_with_quotes_is_blocked(self):
        self.own_window()
        for cmd in ('/p/bin/agent-runtime"".sh type 812 ttys004 1', '%s ty""pe 812 ttys004 1' % RT):
            with self.subTest(cmd=cmd):
                r = self.sub_bash(cmd)
                self.assertEqual(r.returncode, 2, r.stderr)

    def python_runs(self, cmd):
        """True when agent-guard.sh starts python for cmd (a python3 stub on PATH leaves a marker)."""
        stub = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, stub, True)
        marker = os.path.join(stub, "ran")
        with open(os.path.join(stub, "python3"), "w") as fh:
            fh.write("#!/bin/sh\ncat >/dev/null\ntouch '%s'\n" % marker)
        os.chmod(os.path.join(stub, "python3"), 0o755)
        self.pre_bash(cmd, extra_env={"PATH": stub + os.pathsep + os.environ.get("PATH", "")})
        return os.path.exists(marker)

    def test_an_unrelated_command_still_skips_python(self):
        self.assertFalse(self.python_runs('echo "hello" && ls'))
        self.assertTrue(self.python_runs('o""rca terminal create --title x'))


class TestBareAgentName(tg.GuardCase):
    """A plugin agent named without the auto-pipeline: prefix gets the model and effort of its setting too, unless
    the repo or the user has an own agent of that name."""

    OPTS = {"CLAUDE_PLUGIN_OPTION_HELPER_MODEL": "sonnet-5.6:high",
            "CLAUDE_PLUGIN_OPTION_REVIEWER_MODEL": "opus-5.6:high"}

    def setUp(self):
        super().setUp()
        self.make_main()
        self.put_todo("t")

    def updated(self, stype, desc="t Merge", cwd=None, env=None):
        inp = {"description": desc, "prompt": "brief"}
        if stype is not None:
            inp["subagent_type"] = stype
        r = self.hook({"hook_event_name": "PreToolUse", "tool_name": "Agent", "tool_input": inp,
                       "tool_use_id": self.tid()}, cwd=cwd, extra_env=dict(self.OPTS, **(env or {})))
        self.assertAllowed(r)
        up = json.loads(r.stdout)["hookSpecificOutput"].get("updatedInput") if r.stdout.strip() else None
        return (up["model"], up["effort"]) if up else None

    def own_agent(self, root, name, text="---\nname: x\n---\nhi\n"):
        path = os.path.join(root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        return path

    def test_a_bare_plugin_name_gets_its_setting(self):
        self.assertEqual(self.updated("merge-deputy"), ("sonnet", "high"))
        self.assertEqual(self.updated("reviewer", "t Reviewer"), ("opus", "high"))

    def test_the_prefixed_name_is_always_the_plugins(self):
        self.own_agent(self.repo.dir, ".claude/agents/reviewer.md")
        self.assertEqual(self.updated("auto-pipeline:reviewer", "t Reviewer"), ("opus", "high"))

    def test_an_own_agent_of_that_name_is_untouched(self):
        wt = self.task_worktree("t")
        places = {
            "the main repo": (self.repo.dir, ".claude/agents/reviewer.md", None, None),
            "a subfolder": (self.repo.dir, ".claude/agents/team/reviewer.md", None, None),
            "the checkout": (wt, ".claude/agents/reviewer.md", wt, None),
            "the main repo, asked from the checkout": (self.repo.dir, ".claude/agents/reviewer.md", wt, None),
            "the project dir": (wt, ".claude/agents/reviewer.md", None, {"CLAUDE_PROJECT_DIR": wt}),
            "the user's Claude home": (self.cfg, "agents/reviewer.md", None, None),
        }
        for name, (root, rel, cwd, env) in places.items():
            with self.subTest(name):
                path = self.own_agent(root, rel)
                self.assertIsNone(self.updated("reviewer", "t Reviewer", cwd, env))
                os.remove(path)
                self.assertEqual(self.updated("reviewer", "t Reviewer", cwd, env), ("opus", "high"))

    def test_an_own_agent_is_known_by_its_name_line_too(self):
        self.own_agent(self.repo.dir, ".claude/agents/my-review.md", "---\ndescription: d\nname: reviewer\n---\nhi\n")
        self.assertIsNone(self.updated("reviewer", "t Reviewer"))
        self.assertEqual(self.updated("merge-deputy"), ("sonnet", "high"))

    def test_a_name_line_in_the_body_is_no_own_agent(self):
        self.own_agent(self.repo.dir, ".claude/agents/notes.md", "---\nname: notes\n---\nname: reviewer\n")
        self.assertEqual(self.updated("reviewer", "t Reviewer"), ("opus", "high"))

    def test_other_types_are_untouched(self):
        for stype in ("Explore", "general-purpose", "other-plugin:reviewer", "Reviewer", None):
            with self.subTest(stype=stype):
                self.assertIsNone(self.updated(stype, "t look"))


if __name__ == "__main__":
    unittest.main()
