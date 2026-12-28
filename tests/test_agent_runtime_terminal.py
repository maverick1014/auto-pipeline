"""Tests of the `terminal` runtime kind (macOS Terminal.app) in bin/agent-runtime.sh.

osascript is never run here: the AppleScript is built as TEXT (verb `osa`) and the text is tested; the launch
tests put a stub named osascript first on PATH, which only logs what it was given.
"""

import json
import os
import re
import sys
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
BIN = os.path.join(HERE, "..", "bin")
if BIN not in sys.path:
    sys.path.insert(0, BIN)

from terminalhelp import APP, TABBED, Windows  # noqa: E402
from test_agent_runtime import RuntimeCase  # noqa: E402
import agent_conf  # noqa: E402

OSA_STUB = """#!/usr/bin/env bash
# logs each script it is given; answers from $OSA_ANSWERS (one line per call, in order)
printf '%s\\n----\\n' "$*" >> "$OSA_LOG"
n=$(grep -c '^----$' "$OSA_LOG")
sed -n "${n}p" "$OSA_ANSWERS" 2>/dev/null
exit 0
"""

RESERVED = ("before", "after")


class TerminalCase(RuntimeCase):
    def as_terminal_app(self, extra=None):
        env = {"TERM_PROGRAM": "Apple_Terminal", "AGENT_RUNTIME_OS": "Darwin"}
        env.update(extra or {})
        return env

    def osa(self, *args, **kw):
        return self.assertOk(self.runtime("osa", *args, **kw))

    def stub_osa(self, answers):
        self.osa_log = os.path.join(self.repo.base, "osa.log")
        self.osa_answers = os.path.join(self.repo.base, "osa.answers")
        open(self.osa_log, "w").close()
        with open(self.osa_answers, "w") as fh:
            fh.write("\n".join(answers) + "\n")
        self.repo.stub_tool("osascript", OSA_STUB)
        # a launch also looks at the app: never the real ps, open or defaults of the machine that runs the test
        self.repo.stub_tool("ps", "#!/usr/bin/env bash\necho '%s'\n" % TABBED)
        self.repo.stub_tool("open", "#!/usr/bin/env bash\nexit 1\n")
        self.repo.stub_tool("defaults", "#!/usr/bin/env bash\nexit 1\n")
        return {"OSA_LOG": self.osa_log, "OSA_ANSWERS": self.osa_answers,
                "AGENT_RUNTIME_LOCK": os.path.join(self.repo.base, "launch.lock"), "AGENT_RUNTIME_POLL_S": "0"}

    def stub_ps(self, lists, own=("ttys001",)):
        lists_f = os.path.join(self.repo.base, "ps.lists")
        self_f = os.path.join(self.repo.base, "ps.self")
        with open(lists_f, "w") as fh:
            fh.write("\n==\n".join(lists) + "\n")
        with open(self_f, "w") as fh:
            fh.write("\n".join(own) + "\n")
        for suffix in (".self", ".list"):
            path = os.path.join(self.repo.base, "ps.state" + suffix)
            if os.path.exists(path):
                os.remove(path)
        kill = self.repo.stub_tool("fakekill", KILL_STUB)
        self.repo.stub_tool("ps", PS_STUB)
        return {"PS_LISTS": lists_f, "PS_SELF": self_f, "PS_STATE": os.path.join(self.repo.base, "ps.state"),
                "AGENT_RUNTIME_KILL": kill, "AGENT_RUNTIME_POLL_S": "0"}

    def osa_calls(self):
        with open(self.osa_log) as fh:
            return [c for c in fh.read().split("----\n") if c.strip()]


class TestKindDetection(TerminalCase):
    def test_terminal_app_on_macos_without_orca_is_terminal(self):
        self.as_plain()
        self.assertEqual(self.kind(env=self.as_terminal_app()), "terminal")

    def test_a_live_orca_wins_over_terminal_app(self):
        self.assertEqual(self.kind(env=self.as_terminal_app()), "orca")

    def test_another_terminal_program_is_plain(self):
        self.as_plain()
        self.assertEqual(self.kind(env=self.as_terminal_app({"TERM_PROGRAM": "iTerm.app"})), "plain")

    def test_linux_is_plain_even_with_the_variable(self):
        self.as_plain()
        self.assertEqual(self.kind(env=self.as_terminal_app({"AGENT_RUNTIME_OS": "Linux"})), "plain")

    def test_the_setting_terminal_is_obeyed_anywhere(self):
        self.repo.set_conf("runtime", "terminal")
        self.assertEqual(self.kind(), "terminal")

    def test_the_pin_terminal_is_obeyed(self):
        self.assertEqual(self.kind(env={"AGENT_RUNTIME": "terminal"}), "terminal")

    def test_cloud_marker_still_wins_over_terminal_app(self):
        self.as_plain()
        self.assertEqual(self.kind(env=self.as_cloud(self.as_terminal_app())), "cloud")

    def test_the_setting_value_is_in_the_conf_list_and_plugin_json(self):
        self.assertIn("terminal", agent_conf.RUNTIME_VALUES)
        with open(os.path.join(HERE, "..", ".claude-plugin", "plugin.json")) as fh:
            opts = json.load(fh)["userConfig"]["runtime"]["options"]
        self.assertEqual(opts, agent_conf.RUNTIME_VALUES)


class TestScriptText(TerminalCase):
    def test_window_launch_makes_a_new_window_and_returns_its_id_and_tty(self):
        text = self.osa("launch-window", "/tmp/my wt", "TM alpha", "claude --name 'a b'")
        self.assertIn('tell application "Terminal"', text)
        self.assertIn("do script", text)
        self.assertNotIn(" in tab", text)
        self.assertNotIn("front window", text)          # the front window is not always the new one
        self.assertIn("tty of tab 1 of oneWindow", text)
        self.assertIn("tty of newTab", text)            # in the script that made the tab: it cannot change in between
        self.assertIn("cd /tmp/my\\\\ wt", text)       # printf %q of the path, then escaped for AppleScript
        self.assertIn("custom title", text)

    def test_the_command_is_quoted_for_applescript(self):
        text = self.osa("launch-window", "/tmp/wt", "T", 'echo "hi" \\ there')
        self.assertIn('echo \\"hi\\" \\\\ there', text)
        line = [l for l in text.splitlines() if "do script" in l][0]
        inner = line.split("do script ", 1)[1]
        self.assertTrue(inner.startswith('"') and inner.rstrip().endswith('"'))
        self.assertEqual(len(re.findall(r'(?<!\\)"', inner)), 2)

    def test_no_reserved_word_is_a_variable(self):
        for verb in (("launch-window", "/a", "t", "c"), ("ids",), ("quit-empty",), ("free-window",),
                     ("launch-in", "7", "ttys007", "t", "c"),
                     ("read", "7"), ("close", "7")):
            text = self.osa(*verb)
            for word in RESERVED:
                self.assertIsNone(re.search(r"\b(set|get)\s+%s\b|\b%s\s*(to|:)" % (word, word), text), (verb, word))

    def test_ids_lists_every_window_id(self):
        self.assertIn("id of every window", self.osa("ids"))

    def test_the_free_window_launch_checks_the_tty_in_the_script_that_types(self):
        text = self.osa("launch-in", "42", "ttys042", "T", "claude")
        self.assertIn("in tab 1 of window id 42", text)
        self.assertIn('"/dev/ttys042"', text)
        self.assertLess(text.index('"/dev/ttys042"'), text.index("do script"))
        self.assertNotIn("selected tab", text)

    def test_no_script_takes_the_keyboard_or_the_front(self):
        for verb in (("launch-window", "/a", "t", "c"), ("quit-empty",), ("free-window",),
                     ("launch-in", "7", "ttys007", "t", "c")):
            text = self.osa(*verb)
            for word in ("activate", "System Events", "keystroke", "frontmost"):
                self.assertNotIn(word, text, verb)

    def test_the_quit_checks_the_windows_in_the_same_script(self):
        text = self.osa("quit-empty")
        self.assertIn("if n is 0 then quit", text)
        self.assertLess(text.index("count of windows"), text.index("then quit"))

    def test_read_and_close(self):
        self.assertIn("contents of tab 1 of window id 42", self.osa("read", "42"))
        self.assertIn("close window id 42", self.osa("close", "42"))

    def test_a_window_id_that_is_not_a_number_is_refused(self):
        r = self.runtime("osa", "read", "42; do shell script")
        self.assertNotEqual(r.returncode, 0)


class TestLaunchReadClose(TerminalCase):
    def setUp(self):
        super(TestLaunchReadClose, self).setUp()
        self.repo.set_conf("runtime", "terminal")

    def test_default_launch_opens_one_window_and_prints_its_handle(self):
        env = self.stub_osa(["windows", "31 /dev/ttys904"])
        out = self.assertOk(self.runtime("launch", "/tmp/wt", "TM alpha", "claude", env=env))
        self.assertEqual(out, "terminal:31:ttys904\n")
        calls = self.osa_calls()
        self.assertEqual(len(calls), 2)
        self.assertIn("do script", calls[1])

    def test_a_launch_with_no_tty_in_its_answer_fails_and_names_the_window(self):
        for answer in ("31 missing value", "31", "31 /dev/pts4"):
            with self.subTest(answer=answer):
                r = self.runtime("launch", "/tmp/wt", "TM alpha", "claude", env=self.stub_osa(["windows", answer]))
                self.assertNotEqual(r.returncode, 0)
                self.assertEqual(r.stdout, "")
                self.assertIn("31", r.stderr)

    def test_read_prints_the_contents(self):
        env = self.stub_osa(["hello screen"])
        out = self.assertOk(self.runtime("read", "31", env=env))
        self.assertIn("hello screen", out)
        self.assertIn("window id 31", self.osa_calls()[0])

    def test_close_closes_that_window(self):
        env = self.stub_osa(["/dev/ttys012", "", "1"])
        env.update(self.stub_ps(["100 1 login\n101 100 -zsh"]))
        self.assertOk(self.runtime("close", "31", env=env))
        self.assertIn("close window id 31", self.osa_calls()[1])

    def test_launch_tab_is_one_usage_line_and_no_script(self):
        env = self.stub_osa(["x"])
        r = self.runtime("launch", "--tab", "/tmp/wt", "T", "claude", env=env)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(r.stdout, "")
        self.assertEqual(len(r.stderr.splitlines()), 1, r.stderr)
        self.assertIn("--tab", r.stderr)
        self.assertEqual(self.osa_calls(), [])

    def test_plain_still_cannot_launch(self):
        self.repo.set_conf("runtime", "plain")
        r = self.runtime("launch", "/tmp/wt", "T", "claude")
        self.assertNotEqual(r.returncode, 0)


class TestLaunchHandle(Windows, RuntimeCase):
    """The handle of a launch names the window that holds the new session's tty, never just the front one."""

    def setUp(self):
        super().setUp()
        self.stub_terminal()

    def launch_it(self):
        return self.runtime("launch", "/tmp/wt", "TM alpha", "claude", env=self.term_env)

    def mark(self, name, text=""):
        with open(os.path.join(self.term_dir, name), "w") as fh:
            fh.write(text)

    def test_another_window_in_front_still_gives_the_new_window(self):
        self.window()
        self.mark("front", "812")
        self.assertEqual(self.assertOk(self.launch_it()), "terminal:901:ttys901\n")

    def test_terminal_closed_before_with_its_own_default_window_in_front(self):
        self.window(wid=950, tty="ttys000", claude=False)    # the empty window Terminal opens by itself
        self.mark("front", "950")
        self.assertEqual(self.assertOk(self.launch_it()), "terminal:951:ttys951\n")

    def assertNoHandle(self, tty):
        r = self.launch_it()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(r.stdout, "")
        lines = r.stderr.splitlines()
        self.assertEqual(len(lines), 1, r.stderr)
        self.assertIn(tty, lines[0])
        self.assertIn("session is open", lines[0])

    def test_a_tty_in_no_window_is_one_line_and_no_handle(self):
        self.window()
        self.mark("front", "812")
        self.mark("no_window")
        self.assertNoHandle("ttys901")

    def test_a_tty_in_tab_2_of_a_window_is_no_handle(self):
        self.window()
        self.window(wid=813, tty="ttys905")
        self.mark("front", "813")
        self.mark("tab2", "813")
        self.assertNoHandle("ttys901")

    def test_the_search_is_retried_for_about_3_seconds_at_most(self):
        text = self.assertOk(self.runtime("osa", "launch-window", "/tmp/wt", "T", "claude"))
        tries = int(re.search(r"repeat (\d+) times", text).group(1))
        pause = float(re.search(r"delay ([0-9.]+)", text).group(1))
        self.assertGreater(tries, 1)
        self.assertTrue(2 <= tries * pause <= 4, (tries, pause))


class TestLaunchOneWindow(Windows, RuntimeCase):
    """The sessions are tabs of one window: how Terminal is started, and when it is left alone."""

    def setUp(self):
        super().setUp()
        self.stub_terminal()

    def mark(self, name, text=""):
        with open(os.path.join(self.term_dir, name), "w") as fh:
            fh.write(text)

    def launch_it(self, path="/tmp/wt", title="TM alpha"):
        return self.runtime("launch", path, title, "claude", env=self.term_env)

    def launched(self):
        r = self.launch_it()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def windows(self):
        return sorted(os.listdir(os.path.join(self.term_dir, "win")))

    def seen(self, start):
        return [c for c in self.script_log() if c.startswith(start)]

    def quits(self):
        with open(os.path.join(self.term_dir, "app")) as fh:
            return fh.read() == ""

    def assertStartedTabbed(self):
        self.assertEqual(self.seen("OPEN "), ["OPEN -g -a Terminal --args -AppleWindowTabbingMode always\n"])

    def assertOneNoteLine(self, r):
        lines = r.stderr.splitlines()
        self.assertEqual(len(lines), 1, r.stderr)
        self.assertIn("own window because Terminal was already open", lines[0])
        self.assertIn("defaults write com.apple.Terminal AppleWindowTabbingMode always", lines[0])
        self.assertIn("restart Terminal", lines[0])
        self.assertEqual([c for c in self.seen("DEFAULTS ") if not c.startswith("DEFAULTS read ")], [])

    def test_closed_starts_tabbed_and_uses_the_default_window(self):
        self.mark("app")
        r = self.launched()
        self.assertEqual(r.stdout, "terminal:700:ttys700\n")
        self.assertEqual(r.stderr, "")
        self.assertStartedTabbed()
        self.assertEqual(self.windows(), ["700"])
        self.assertIn("claude", self.got(700, "command"))
        self.assertEqual(self.got(700, "title"), "TM alpha")

    def test_closed_with_two_restored_windows_opens_a_new_one(self):
        self.mark("app")
        self.mark("restore", "2")
        r = self.launched()
        self.assertEqual(r.stdout, "terminal:901:ttys901\n")
        self.assertEqual(r.stderr, "")
        self.assertEqual(self.windows(), ["700", "701", "901"])
        for wid in (700, 701):
            self.assertEqual(self.got(wid, "command") + self.got(wid, "typed"), "")

    def test_a_default_window_that_runs_something_is_not_typed_into(self):
        self.mark("app")
        with open(os.path.join(self.bin_dir(), "open"), "a") as fh:
            fh.write("open(os.path.join(D, 'win', '700', 'ps'), 'a').write('4700003 4700002 vim\\n')\n")
        r = self.launched()
        self.assertEqual(r.stdout, "terminal:901:ttys901\n")
        self.assertEqual(self.got(700, "command"), "")

    def bin_dir(self):
        return self.repo.bin

    def test_running_without_a_window_is_quit_and_started_tabbed(self):
        self.mark("app", APP)
        r = self.launched()
        self.assertEqual(r.stdout, "terminal:700:ttys700\n")
        self.assertEqual(r.stderr, "")
        self.assertStartedTabbed()
        self.assertEqual(self.windows(), ["700"])

    def test_a_quit_that_does_not_end_it_still_launches(self):
        self.mark("app", APP)
        self.mark("quit_stuck")
        r = self.launched()
        self.assertEqual(r.stdout, "terminal:901:ttys901\n")
        self.assertEqual(self.seen("OPEN "), [])
        self.assertOneNoteLine(r)

    def humans_window(self, app=APP):
        self.mark("app", app)
        self.window(claude=False)

    def test_running_with_a_window_and_no_setting_says_one_line(self):
        self.humans_window()
        r = self.launched()
        self.assertEqual(r.stdout, "terminal:901:ttys901\n")
        self.assertOneNoteLine(r)
        self.assertEqual(self.seen("OPEN "), [])
        self.assertFalse(self.quits())
        self.assertEqual(self.got(812, "command") + self.got(812, "typed"), "")

    def test_the_saved_setting_always_says_nothing(self):
        for name in ("defaults_app", "defaults_global"):
            with self.subTest(name=name):
                self.humans_window()
                self.mark(name, "always")
                self.assertEqual(self.launched().stderr, "")
                os.remove(os.path.join(self.term_dir, name))

    def test_an_app_setting_wins_over_the_global_one(self):
        self.humans_window()
        self.mark("defaults_app", "manual")
        self.mark("defaults_global", "always")
        self.assertOneNoteLine(self.launched())

    def test_started_tabbed_before_says_nothing(self):
        self.humans_window(app=TABBED)
        r = self.launched()
        self.assertEqual(r.stderr, "")
        self.assertEqual(self.seen("OPEN "), [])

    def test_no_answer_in_time_still_launches(self):
        self.mark("app")
        self.mark("deaf")
        started = time.time()
        r = self.launched()
        self.assertLess(time.time() - started, 30)
        self.assertEqual(r.stdout, "terminal:901:ttys901\n")
        self.assertStartedTabbed()
        self.assertEqual(self.got(700, "command"), "")

    def test_an_open_that_fails_still_launches(self):
        self.mark("app")
        self.repo.stub_tool("open", "#!/usr/bin/env bash\nexit 1\n")
        self.assertEqual(self.launched().stdout, "terminal:901:ttys901\n")

    def test_two_launches_at_once_from_closed_get_two_sessions(self):
        self.mark("app")
        self.mark("slow", "0.5")
        got = []
        threads = [threading.Thread(target=lambda n=n: got.append(self.launch_it("/tmp/wt%d" % n, "TM %d" % n)))
                   for n in (1, 2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual([r.returncode for r in got], [0, 0], [r.stderr for r in got])
        self.assertEqual(sorted(r.stdout for r in got), ["terminal:700:ttys700\n", "terminal:901:ttys901\n"])
        for wid in (700, 901):
            self.assertEqual(self.got(wid, "command").count("claude"), 1, wid)
        self.assertStartedTabbed()


class TestRefusedIds(TerminalCase):
    def setUp(self):
        super(TestRefusedIds, self).setUp()
        self.repo.set_conf("runtime", "terminal")

    def test_close_and_read_of_a_bad_id_fail_and_never_call_osascript(self):
        env = self.stub_osa(["x"])
        for verb in ("close", "read"):
            r = self.runtime(verb, "abc", env=env)
            self.assertNotEqual(r.returncode, 0, verb)
        self.assertEqual(self.osa_calls(), [])

PS_STUB = """#!/usr/bin/env bash
# `ps -t TTY` answers the next block of $PS_LISTS (blocks split by a == line; the last block repeats);
# `ps -o tty= -p PID` answers the next line of $PS_SELF; `ps -o ppid= -p PID` answers 5.
case "$*" in
  *"-o tty="*)
    n=$(cat "$PS_STATE.self" 2>/dev/null || echo 0); n=$((n + 1)); echo "$n" > "$PS_STATE.self"
    l=$(sed -n "${n}p" "$PS_SELF"); [ -n "$l" ] || l=$(tail -n 1 "$PS_SELF"); echo "$l";;
  *"-o ppid="*) echo 5;;
  *"-t "*)
    n=$(cat "$PS_STATE.list" 2>/dev/null || echo 0); n=$((n + 1)); echo "$n" > "$PS_STATE.list"
    total=$(grep -c '^==$' "$PS_LISTS"); total=$((total + 1)); [ "$n" -le "$total" ] || n=$total
    awk -v want="$n" 'BEGIN{b=1} /^==$/ {b++; next} b==want {print}' "$PS_LISTS";;
esac
"""

KILL_STUB = """#!/usr/bin/env bash
echo "KILL $*" >> "$OSA_LOG"
"""


class TestClose(TerminalCase):
    def setUp(self):
        super(TestClose, self).setUp()
        self.repo.set_conf("runtime", "terminal")

    def test_close_ends_the_tty_verifies_it_then_closes_then_checks(self):
        env = self.stub_osa(["/dev/ttys012", "", "3, 4"])
        env.update(self.stub_ps(["100 1 login\n101 100 -zsh\n102 101 /bin/sleep", "100 1 login\n101 100 -zsh"]))
        self.assertOk(self.runtime("close", "7", env=env))
        calls = self.osa_calls()
        self.assertIn("tty of tab 1 of window id 7", calls[0])
        text = "".join(calls)
        self.assertIn("KILL -TERM 102", text)
        self.assertNotIn("-KILL", text)                     # the TERM did it
        self.assertLess(text.index("KILL -TERM 102"), text.index("close window id 7"))
        self.assertLess(text.index("close window id 7"), text.index("id of every window"))
        self.assertNotIn("101", text.split("KILL")[1].split("\n")[0])   # never the login or the tab shell

    def test_leftovers_get_kill_before_the_close(self):
        env = self.stub_osa(["/dev/ttys012", "", "3"])
        env.update(self.stub_ps(["100 1 login\n101 100 -zsh\n102 101 sleep"]))   # never clears
        self.assertOk(self.runtime("close", "7", env=env))
        text = "".join(self.osa_calls())
        self.assertIn("KILL -TERM 102", text)
        self.assertIn("KILL -KILL 102", text)
        self.assertLess(text.index("KILL -KILL 102"), text.index("close window id 7"))

    def test_nested_shells_on_the_tty_are_targets_only_the_tab_shell_is_spared(self):
        # login(100) -> zsh(101, the tab's shell) -> bash script(102) -> zsh tool shell(103) -> sleep(104)
        env = self.stub_osa(["/dev/ttys012", "", "3"])
        env.update(self.stub_ps(["100 1 login\n101 100 -zsh\n102 101 bash\n103 102 /bin/zsh\n104 103 sleep",
                                 "100 1 login\n101 100 -zsh"]))
        self.assertOk(self.runtime("close", "7", env=env))
        text = "".join(self.osa_calls())
        self.assertIn("KILL -TERM 102 103 104", text)
        self.assertNotIn("-TERM 100", text)
        self.assertNotIn("101", text.split("KILL -TERM")[1].split("\n")[0])

    def test_a_comm_path_with_spaces_is_one_name(self):
        env = self.stub_osa(["/dev/ttys012", "", "3"])
        env.update(self.stub_ps(["100 1 /usr/bin/login\n101 100 -zsh\n"
                                 "102 101 /Applications/My Tool.app/Contents/MacOS/My Tool\n"
                                 "103 101 /Users/x/My Dir/zsh",
                                 "100 1 /usr/bin/login\n101 100 -zsh"]))
        self.assertOk(self.runtime("close", "7", env=env))
        text = "".join(self.osa_calls())
        self.assertIn("KILL -TERM 102 103", text)    # a shell below the tab shell is a target, spaces or not
        self.assertNotIn("-TERM 100", text)

    def test_the_dev_prefix_is_stripped_for_ps(self):
        env = self.stub_osa(["/dev/ttys012", "", "3"])
        env.update(self.stub_ps(["100 1 login\n101 100 -zsh"]))
        self.assertOk(self.runtime("close", "7", env=env))   # no process: nothing killed
        self.assertNotIn("KILL", "".join(self.osa_calls()))

    def test_close_refuses_its_own_tty_and_kills_nothing(self):
        env = self.stub_osa(["/dev/ttys012"])
        env.update(self.stub_ps(["102 101 sleep"], own=["ttys012"]))
        r = self.runtime("close", "7", env=env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("this command runs in", r.stderr)
        self.assertNotIn("KILL", "".join(self.osa_calls()))
        self.assertEqual(len(self.osa_calls()), 1)

    def test_the_own_tty_is_found_through_the_parents(self):
        env = self.stub_osa(["/dev/ttys012"])
        env.update(self.stub_ps(["102 101 sleep"], own=["??", "??", "ttys012"]))
        r = self.runtime("close", "7", env=env)
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("KILL", "".join(self.osa_calls()))

    def test_close_fails_when_the_window_is_still_listed(self):
        env = self.stub_osa(["/dev/ttys012", "", "3, 7"])
        env.update(self.stub_ps(["100 1 login\n101 100 -zsh"]))
        r = self.runtime("close", "7", env=env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("still open", r.stderr)

    def test_a_close_error_with_the_id_gone_is_success(self):
        env = self.stub_osa(["x"])
        env.update(self.stub_ps(["100 1 login\n101 100 -zsh"]))
        self.repo.stub_tool("osascript", "#!/usr/bin/env bash\n"
                            "case \"$*\" in *'tty of tab'*) echo /dev/ttys012;; "
                            "*'close window'*) echo 'execution error (-10000)' >&2; exit 1;; "
                            "*) echo 3;; esac\n")
        self.assertOk(self.runtime("close", "7", env=env))

    def test_close_with_no_tty_kills_nothing(self):
        env = self.stub_osa(["missing value"])
        env.update(self.stub_ps(["102 101 sleep"]))
        r = self.runtime("close", "7", env=env)
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("KILL", "".join(self.osa_calls()))


class TestCleanupKind(TerminalCase):
    def test_auto_in_terminal_app_prints_the_by_hand_line(self):
        self.as_plain()
        r = self.repo.run("agent-cleanup.sh", env=self.as_terminal_app())
        self.assertIn("closed by hand", r.stdout + r.stderr)


class TestHandle(Windows, RuntimeCase):
    """read, type and close take the handle that launch prints; the fakes of tests/terminalhelp.py answer."""

    def setUp(self):
        super().setUp()
        self.stub_terminal()

    def rt(self, *args):
        return self.runtime(*args, env=self.term_env)

    def test_the_handle_of_a_launch_reads_types_and_closes_that_window(self):
        handle = self.assertOk(self.rt("launch", "/tmp/wt", "TM alpha", "claude")).strip()
        self.assertEqual(handle, self.new_windows()[0][0])
        wid = handle.split(":")[1]
        self.assertIn("Welcome to Claude Code", self.assertOk(self.rt("read", handle)))
        self.assertOk(self.rt("type", handle, "/goal ship it"))
        self.assertEqual(self.typed(wid), ["/goal ship it"])
        self.assertOk(self.rt("close", handle))
        self.assertEqual(self.new_windows(), [])

    def test_the_old_forms_with_a_window_id_still_work(self):
        self.window()
        self.assertIn("step 4", self.assertOk(self.rt("read", "812")))
        self.assertIn("step 4", self.assertOk(self.rt("read", "812", "ttys904")))
        self.assertOk(self.rt("type", "812", "ttys904", "hello"))
        self.assertEqual(self.typed(812), ["hello"])
        self.assertOk(self.rt("close", "812"))
        self.assertFalse(os.path.isdir(self.win(812)))

    def test_another_tab_in_that_window_is_neither_read_typed_into_nor_closed(self):
        self.window(tty="ttys977")
        for args in (("read",), ("type", "1"), ("close",)):
            with self.subTest(args[0]):
                r = self.rt(args[0], "terminal:812:ttys904", *args[1:])
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("1003", r.stderr)
        self.assertEqual(self.typed(812), [])
        self.assertTrue(os.path.isdir(self.win(812)))
        self.assertIn("claude", self.got(812, "ps"))
        self.assertNotIn("KILL", "".join(self.script_log()))

    def test_state_says_whether_a_session_still_runs_in_the_window(self):
        def path_name():
            self.window()
            self.put(812, "ps", "4812001 1 login\n4812002 4812001 -zsh\n4812003 4812002 /Users/x/.local/bin/claude\n")

        def closed():
            self.window()
            self.shut(812)

        def busy():
            self.window()
            self.put(812, "busy", "9")
        for want, put in (("live", self.window), ("live", path_name), ("ended", lambda: self.window(claude=False)),
                          ("gone", lambda: self.window(tty="ttys977")), ("gone", closed), ("unknown", busy)):
            with self.subTest(want=want, put=getattr(put, "__name__", "")):
                put()
                self.assertEqual(self.assertOk(self.rt("state", "terminal:812:ttys904")), want + "\n")

    def test_state_does_not_wait_for_a_terminal_that_hangs(self):
        self.window()
        self.put(812, "hang", "")
        t0 = time.time()
        self.assertEqual(self.assertOk(self.rt("state", "terminal:812:ttys904")), "unknown\n")
        self.assertLess(time.time() - t0, 20)

    def test_a_handle_in_another_form_is_refused_before_any_script_runs(self):
        for handle in ("terminal:812", "terminal:x:ttys904", "terminal:812:pts4", "terminal:812:ttys904:1",
                       "terminal:812:ttys904 of x"):
            for args in (("read",), ("type", "1"), ("close",), ("state",)):
                with self.subTest(handle=handle, verb=args[0]):
                    self.assertNotEqual(self.rt(args[0], handle, *args[1:]).returncode, 0)
        self.assertEqual(self.script_log(), [])


if __name__ == "__main__":
    unittest.main()
