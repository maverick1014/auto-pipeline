"""Tests of Rule text pins: PRINCIPLES.md, skills, agents, hooks.json, README. Each class pins one
rule or skill for one feature; a pin lives in one place only.

One class per feature. Older task contracts: git log -p of this file.
"""

import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from scripthelp import ROOT  # noqa: E402
from scripthelp import ROOT
import subprocess
import shutil
import stat
import tempfile
from scripthelp import BIN  # noqa: E402


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def section(text, start, end):
    """The text from the line starting with `start` up to the line starting with `end`."""
    lines = text.splitlines()
    begin = next(i for i, line in enumerate(lines) if line.startswith(start))
    stop = next(i for i in range(begin + 1, len(lines)) if lines[i].startswith(end))
    return "\n".join(lines[begin:stop])


def part(text, start, end=None):
    """md-slim-principles: the text from `start` up to `end`; no end = up to the end of the file
    (a rule that now stands last in its own rules/ file)."""
    begin = text.index(start)
    if end is None:
        return text[begin:]
    return text[begin:text.index(end, begin + len(start))]


NAME_COMMAND = '"${CLAUDE_PLUGIN_ROOT}"/bin/agent-name.sh'


NAME_ENTRY = {"hooks": [{"type": "command", "command": NAME_COMMAND, "timeout": 5}]}


PROMPT_COMMAND = '"${CLAUDE_PLUGIN_ROOT}"/bin/agent-name.sh --prompt'


PROMPT_ENTRY = {"hooks": [{"type": "command", "command": PROMPT_COMMAND, "timeout": 5}]}


class TestHooksJsonNameHook(unittest.TestCase):

    def test_session_start_runs_both_hooks(self):
        # the city starts by /auto-pipeline:city: no SessionStart entry for it
        # md-slim-principles: SessionStart is [agent-start.sh, agent-start.sh --rules, agent-name.sh]
        entries = json.loads(read("hooks", "hooks.json"))["hooks"]["SessionStart"]
        self.assertEqual(len(entries), 3, entries)
        self.assertIn("/bin/agent-start.sh", json.dumps(entries[0]))
        self.assertNotIn("--rules", json.dumps(entries[0]))
        self.assertIn("/bin/agent-start.sh --rules", json.dumps(entries[1]))
        self.assertEqual(entries[2], NAME_ENTRY)

    def test_the_script_can_run(self):
        path = os.path.join(ROOT, "bin", "agent-name.sh")
        self.assertTrue(os.access(path, os.X_OK), "bin/agent-name.sh has no execute bit")


class TestPromptHookJson(unittest.TestCase):

    def test_user_prompt_submit_runs_the_prompt_hook_once(self):
        entries = json.loads(read("hooks", "hooks.json"))["hooks"]["UserPromptSubmit"]
        self.assertEqual(entries.count(PROMPT_ENTRY), 1, entries)
        self.assertIn("agent-close-case.sh", json.dumps(entries))

    def test_no_other_event_runs_the_prompt_mode(self):
        for event, entries in json.loads(read("hooks", "hooks.json"))["hooks"].items():
            if event != "UserPromptSubmit":
                with self.subTest(event=event):
                    self.assertNotIn("--prompt", json.dumps(entries))


# md-slim-principles: rules/close-case.md W13 "Report to the upper level" is the reword of old line 369
# decided by the main manager 2026-11-26 (report.md decision 2); approved text, 316 characters. Every other
# W13 line keeps the 200 cap.


class TestSettingsTexts(unittest.TestCase):

    # test_r8_is_main_s_text (R8 frozen as on main 85b99de) is gone: the owner approved check-blocks on
    # 2026-11-25, R8 is "Check blocks" now (TestPrinciplesR8 pins it)


    def test_plugin_version_is_bumped(self):
        with open(os.path.join(ROOT, ".claude-plugin", "plugin.json")) as fh:
            version = json.load(fh)["version"]
        self.assertGreater(tuple(int(x) for x in version.split(".")), (0, 44, 0))


ZSH = shutil.which("zsh")


class ZshRun:
    """Run a launch line in a real zsh (no rc files) with a fake `claude` first
    on PATH that prints each argument on its own line, then ROLE=$AGENT_ROLE."""

    def __init__(self, base):
        self.bin = os.path.join(base, "fakebin")
        os.makedirs(self.bin, exist_ok=True)
        exe = os.path.join(self.bin, "claude")
        with open(exe, "w") as fh:
            fh.write('#!/bin/sh\nfor a in "$@"; do printf "%s\\n" "$a"; done\nprintf "ROLE=%s\\n" "$AGENT_ROLE"\n')
        os.chmod(exe, os.stat(exe).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    def __call__(self, line):
        env = dict(os.environ)
        env["PATH"] = self.bin + os.pathsep + env.get("PATH", "")
        env.pop("AGENT_ROLE", None)
        done = subprocess.run([ZSH, "-f", "-c", line], capture_output=True, text=True, env=env,
                              timeout=30, stdin=subprocess.DEVNULL)
        return done.returncode, done.stdout.splitlines(), done.stderr


class TestTypedLaunchLines(unittest.TestCase):
    def dispatch(self):
        return read("skills", "dispatch", "SKILL.md")


    def test_the_dispatch_model_comes_from_cli_model(self):
        text = self.dispatch()
        self.assertIn("cli-model", text, "<model> is what agent_conf.py cli-model prints, not the raw conf name")

    def cli_model_command(self):
        """The one backticked `... agent_conf.py cli-model ...` command of the dispatch skill."""
        found = re.findall(r"`([^`]*agent_conf\.py cli-model[^`]*)`", self.dispatch())
        self.assertEqual(len(found), 1, found)
        return found[0]

    @unittest.skipUnless(ZSH, "no zsh on PATH")
    def test_the_dispatch_cli_model_command_runs_in_zsh(self):
        """Bounce 1: agent_conf.py has no exec bit and no shebang (needs python3),
        and an unquoted opus-5.5[1m]:xhigh is a zsh glob."""
        command = self.cli_model_command().replace("<task_manager value>", "opus-5.5[1m]:xhigh")
        self.assertNotIn("<", command, command)
        env = dict(os.environ, CLAUDE_PLUGIN_ROOT=ROOT)
        done = subprocess.run([ZSH, "-f", "-c", command], capture_output=True, text=True, env=env,
                              timeout=30, stdin=subprocess.DEVNULL)
        self.assertEqual((done.returncode, done.stdout), (0, "opus[1m]\n"), done.stderr)

    @unittest.skipUnless(ZSH, "no zsh on PATH")
    def test_the_dispatch_launch_line_runs_in_zsh(self):
        """The typed --command, its placeholders filled the way the skill says, runs in zsh."""
        line = [l for l in self.dispatch().splitlines() if "orca terminal create" in l and "claude" in l][0]
        inner = re.search(r'--command "([^"]*)"', line).group(1)
        filled = (inner.replace("<name>", "demo").replace("<model>", "opus[1m]")
                  .replace("<effort>", "xhigh").replace("<mode>", "auto"))
        self.assertNotIn("<", filled, filled)
        base = os.path.realpath(tempfile.mkdtemp(prefix="model_suffix_"))
        self.addCleanup(shutil.rmtree, base, True)
        code, out, err = ZshRun(base)(filled)
        self.assertNotIn("no matches found", err)
        self.assertEqual((code, out), (0, ["--name", "demo Task Manager", "--model", "opus[1m]", "--effort", "xhigh",
                                           "--permission-mode", "auto", "ROLE=task-manager"]), err)

    def test_no_unquoted_model_placeholder_anywhere(self):
        files = [os.path.join(ROOT, "PRINCIPLES.md"), os.path.join(ROOT, "README.md"),
                 os.path.join(ROOT, "GLOSSARY.md")]
        for folder in ("rules", "skills", "agents"):   # md-slim-principles: the rule text moved into rules/
            for top, _dirs, names in os.walk(os.path.join(ROOT, folder)):
                files += [os.path.join(top, n) for n in names if n.endswith(".md")]
        for path in files:
            if not os.path.exists(path):
                continue
            with open(path, encoding="utf-8") as fh:
                for number, line in enumerate(fh, 1):
                    for match in re.finditer(r"--model[ =](\S+)", line):
                        word = match.group(1)
                        if word.startswith("<") or word.startswith("$"):
                            with self.subTest(file=os.path.relpath(path, ROOT), line=number):
                                self.fail("unquoted model word %r: write --model '%s'" % (word, word))


def text(path):
    with open(path) as fh:
        return fh.read()


class TestRuleAndReleaseVersion(unittest.TestCase):


    def test_the_script_is_executable(self):
        self.assertTrue(os.access(os.path.join(ROOT, "bin", "agent-version.sh"), os.X_OK))


def rule(text, code, nxt):
    """The text of one rule, from its code ("W8.") to the next marker."""
    start = text.index(code)
    return text[start:text.index(nxt, start)]


class PrinciplesCase(unittest.TestCase):
    def setUp(self):
        # md-slim-principles: section E is rules/output.md now (E1-E4); its every-step lines are in the core
        self.text = read("rules", "output.md")
        self.core = read("PRINCIPLES.md")
        self.e = part(self.text, "E1. ").rstrip() + "\n"
        self.low = self.e.lower()

    def has(self, *phrases, where=None):
        block = (where if where is not None else self.e).lower()
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase.lower(), block)


class TestGeneric(PrinciplesCase):
    def test_no_owner_or_machine_names_anywhere(self):
        # md-slim-principles: "anywhere" in the old file = the core, every rules/ file, the glossary, the notice
        texts = [self.core, read("GLOSSARY.md"), read("NOTICE.md")] + [
            read("rules", name) for name in sorted(os.listdir(os.path.join(ROOT, "rules")))]
        for word in ("Maver" "ick", "maver" "ick-pc2", "this laptop"):
            for text in texts:
                with self.subTest(word=word):
                    self.assertNotIn(word, text)


MERGE = ("skills", "merge", "SKILL.md")


CHECK = ("agents", "check-deputy.md")


class TestS8ModelsBySetting(unittest.TestCase):

    def test_the_setting_names_the_check_deputy(self):
        sys.path.insert(0, os.path.join(ROOT, "bin"))
        import agent_conf
        desc = [s for s in agent_conf.SETTINGS if s["key"] == "helper_model"][0]
        self.assertIn("every deputy (fast lane, merge, check, design)", json.dumps(desc))
        with open(os.path.join(ROOT, ".claude-plugin", "plugin.json")) as fh:
            self.assertIn("every deputy (fast lane, merge, check, design)", json.load(fh)["userConfig"]["helper_model"]["description"])


def text_between_after_start(text, start, end):
    begin = text.index(start)
    return text[begin:text.index(end, begin + len(start))]


def table_rows():
    r = subprocess.run([sys.executable, os.path.join(BIN, "agent_blocks.py"), "table"],
                       capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise AssertionError("agent_blocks.py table failed: %s" % r.stderr)
    return r.stdout.splitlines()


LEVEL_WORDS = re.compile(r"(?i)(\brisk types?\b|\btype [A-D]\b|\b[A-D] = (?:text|ui|logic|danger)\b|--level\b|"
                         r"\btodo level\b|--declared\b|\bRAISE\b|REQUIRED TYPE|\blevel [0-4]\b|\(R8 check)")


class TestPrinciplesR8(unittest.TestCase):

    def r8(self):
        # md-slim-principles: R8 is rules/checks.md; its other parts: approval.md, branches.md, tests.md
        return part(read("rules", "checks.md"), "R8. Check blocks")


    def test_r8_holds_the_one_table_exactly(self):
        rows = table_rows()
        lines = self.r8().splitlines()
        i = lines.index(rows[0])
        self.assertEqual(lines[i:i + len(rows)], rows)

    def test_the_table_is_in_principles_only_once(self):
        # md-slim-principles: the table lives in rules/checks.md, nowhere else
        self.assertEqual(read("rules", "checks.md").count(table_rows()[0]), 1)
        self.assertEqual(read("PRINCIPLES.md").count(table_rows()[0]), 0)


class TestPrinciplesOtherRules(unittest.TestCase):

    def text(self):
        return read("PRINCIPLES.md")

    def rule(self, start, end):
        return text_between_after_start(self.text(), start, end)

    def test_no_level_words_left_in_the_rules(self):
        body = self.text().split("## Notice")[0]
        self.assertEqual(LEVEL_WORDS.findall(body), [])
        for name in sorted(os.listdir(os.path.join(ROOT, "rules"))):   # md-slim-principles: the rules moved to rules/
            with self.subTest(file=name):
                self.assertEqual(LEVEL_WORDS.findall(read("rules", name)), [])


class TestThisRepo(unittest.TestCase):

    def conf(self):
        out = {}
        for line in read("agent_repo.conf").splitlines():
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out.setdefault(k, v)
        return out

    def test_version_1_with_the_test_commands(self):
        c = self.conf()
        self.assertEqual(c["version"], "1")
        # release-check-loosen: related tests go through the parallel runner, as every brief runs them
        self.assertEqual(c["related_cmd"], "python3 tests/run2.py {tests}")
        self.assertEqual(c["full_cmd"], "python3 tests/run2.py")   # approval-design F: 7.6 min, not 47
        # FIX ORDER 1 R5: the full run is heavy by a seeded weight, so MODULE TESTS of a deps change goes to the net
        sys.path.insert(0, os.path.join(ROOT, "bin"))
        import agent_level
        m = agent_level.WEIGHT_RE.match(c.get("weight.full", ""))
        self.assertTrue(m, c.get("weight.full"))
        self.assertTrue(agent_level.is_heavy((int(m.group(1)), int(m.group(2)))))
        self.assertTrue(c["build_cmd"].startswith("python3 -m compileall -q"))
        # test-slim-2: the plugin layout pins (TestPluginFolders, TestPluginManifest, ...) live in test_rules_text.py
        self.assertIn("tests/test_rules_text.py", c["guard_tests"].split(","))


class TestMemoryGate(unittest.TestCase):
    """Owner 2026-11-25 (TELL 076c1faf, section 24): no slots; a memory gate with a per-machine reservation
    list; CPU soft; jobs go to a connected machine first; what is sent away is cleaned up there."""

    def text(self):
        return read("PRINCIPLES.md")


    def test_plugin_json_has_no_slot_setting(self):
        import json
        with open(os.path.join(ROOT, ".claude-plugin", "plugin.json")) as fh:
            conf = json.load(fh)["userConfig"]
        self.assertNotIn("heavy_test_slots", conf)
        self.assertNotIn("max_agents", conf)


class TestReviewer(unittest.TestCase):
    """Owner 2A 2026-11-25 (TELL 173d8a8b): "Models: Reviewer (model:effort)" (default opus-5.6:high) runs the PR REVIEW
    of every task and the CORE REVIEW; R1 states the fixed sequence."""

    def test_the_setting(self):
        sys.path.insert(0, BIN)
        import agent_conf
        by = {x["key"]: x for x in agent_conf.SETTINGS}
        self.assertEqual((by["reviewer_model"]["title"], by["reviewer_model"]["default"]),
                         ("Models: Reviewer (model:effort)", "opus-5.6:high"))
        self.assertTrue(agent_conf.validate_value("reviewer_model", "sonnet-5:high"), "a reviewer decides: floor")
        self.assertIsNone(agent_conf.validate_value("reviewer_model", "opus-5.5:high"))


# Scripts a human or a hook runs. These must carry the execute bit.
SHELL_SCRIPTS = [
    "agent-start.sh",
    "agent-file.sh",
    "agent-settings.sh",
    "agent-resume.sh",
    "agent-init.sh",
    "agent-runtime.sh",
    "agent-cloud-pack.sh",
    "agent-city.sh",
    "agent-city-hook.sh",
    "agent-name.sh",
    "agent-cleanup.sh",
    "agent-watch.sh",
    "agent-statusline.sh",   # progress-bar: the Claude Code status line
    "agent-housekeep.sh",    # housekeep-2h: the pass the watch loop runs
    "agent-version.sh",      # stale-plugin-guard: running vs installed, UserPromptSubmit hook
    "agent-level.sh",        # test-levels: the risk level a diff needs
    "agent-release.sh",      # plugin-slim: builds the release branch users install
]


# Sourced only, never run. agent-runtime.sh is in the list above instead,
# because it is both: sourced by its callers and run by a skill.
SOURCED_ONLY = [
    "agent-roots.sh",
    "agent-resources.sh",
]


BIN_FILES = SHELL_SCRIPTS + SOURCED_ONLY + ["agent_conf.py",
                                            "agent_city.py", "agent-city.html",
                                            "agent_estimate.py",
                                            "agent_cleanup.py",
                                            "agent_housekeep.py",
                                            "agent_level.py",
                                            "agent_release.py"]


AGENT_FILES = ["fast-lane-deputy.md", "interior-designer.md", "merge-deputy.md", "worker.md"]


SKILL_DIRS = ["dispatch", "merge", "init", "cloud-pack", "city", "close-case", "clean-up"]


def load_json(*parts):
    return json.loads(read(*parts))


class TestBin(unittest.TestCase):
    def test_every_script_moved_into_bin(self):
        for name in BIN_FILES:
            with self.subTest(name=name):
                self.assertTrue(os.path.exists(os.path.join(ROOT, "bin", name)),
                                "bin/%s is missing" % name)

    def test_the_shell_scripts_are_executable(self):
        for name in SHELL_SCRIPTS:
            with self.subTest(name=name):
                self.assertTrue(os.access(os.path.join(ROOT, "bin", name), os.X_OK),
                                "bin/%s is not executable" % name)


    def test_nothing_is_left_at_the_root(self):
        left = [n for n in os.listdir(ROOT)
                if n.startswith("agent-") and n.endswith(".sh")]
        self.assertEqual(left, [], "these should have moved into bin/")

    def test_agent_conf_py_is_not_at_the_root(self):
        self.assertFalse(os.path.exists(os.path.join(ROOT, "agent_conf.py")))


class TestPluginFolders(unittest.TestCase):
    def test_agents_moved(self):
        for name in AGENT_FILES:
            with self.subTest(name=name):
                self.assertTrue(os.path.exists(os.path.join(ROOT, "agents", name)),
                                "agents/%s is missing" % name)

    def test_skills_moved_and_init_added(self):
        for name in SKILL_DIRS:
            with self.subTest(name=name):
                self.assertTrue(
                    os.path.exists(os.path.join(ROOT, "skills", name, "SKILL.md")),
                    "skills/%s/SKILL.md is missing" % name)

    def test_the_old_claude_folders_are_gone(self):
        for old in (".claude/agents", ".claude/skills"):
            with self.subTest(old=old):
                self.assertFalse(os.path.exists(os.path.join(ROOT, old)),
                                 "%s should have moved" % old)

    def test_principles_and_readme_stay_at_the_root(self):
        for name in ("PRINCIPLES.md", "README.md"):
            with self.subTest(name=name):
                self.assertTrue(os.path.exists(os.path.join(ROOT, name)))


class TestCityHooks(unittest.TestCase):
    """The agent city listens to these events, all through one guarded command.

    With the city off, the guard is one `test -f` in the shell Claude Code
    starts anyway, so the hook script itself never runs.
    """

    COMMAND = ('[ -f "${AGENT_CITY_DIR:-$HOME/.cache/agent-city}/on" ] && '
               '"${CLAUDE_PLUGIN_ROOT}/bin/agent-city-hook.sh"; exit 0')
    EVENTS = ["PreToolUse", "PostToolUse", "PermissionRequest", "PermissionDenied",
              "SubagentStart", "SubagentStop", "Notification", "UserPromptSubmit",
              "Stop", "SessionEnd"]

    def hooks(self):
        """The city's entries only: the close-case hook
        (UserPromptSubmit, not the city's, tests/test_agent_close_case.py) and the naming hook
        (SessionStart, tests/test_agent_name.py) are left out."""
        hooks = load_json("hooks", "hooks.json")["hooks"]
        return {event: [e for e in entries
                        if "agent-close-case.sh" not in json.dumps(e)
                        and "agent-name.sh" not in json.dumps(e)
                        and "agent-keyword.sh" not in json.dumps(e)
                        # stale-plugin-guard: UserPromptSubmit, tests/test_agent_version.py
                        and "agent-version.sh" not in json.dumps(e)
                        # board-trust: the launch guard, tests/test_agent_guard.py
                        and "agent-guard.sh" not in json.dumps(e)
                        # check-blocks: the board warning hook, tests/test_agent_board.py
                        and "agent-board-warn.sh" not in json.dumps(e)
                        # session-cleanup: the SessionEnd cleanup hook, tests/test_session_cleanup.py
                        and "agent-session-end.sh" not in json.dumps(e)
                        # model-floor: the model change hook, tests/test_model_floor.py
                        and "agent_model.py" not in json.dumps(e)
                        # relay-verify: the CEO assign prompt hook, tests/test_ceo_registry.py
                        and "agent-ceo.sh" not in json.dumps(e)
                        # decide-list: the Stop hook of the owner's question list, tests/test_agent_decide.py
                        and "agent-decide-hook.sh" not in json.dumps(e)
                        # context-auto-clear: the Stop hook of the context guard, tests/test_agent_context.py
                        and "agent-context.sh" not in json.dumps(e)]
                for event, entries in hooks.items()}

    # Interaction (tests/test_agent_city_interact.py): PermissionRequest also
    # runs the ask hook, which waits for the owner or the governor while the
    # terminal dialog stays usable; Stop also runs the governor watcher, in the
    # background, waking the governor session (no AGENT_ROLE) with exit 2.
    ASK_COMMAND = ('[ -f "${AGENT_CITY_DIR:-$HOME/.cache/agent-city}/on" ] && '
                   'python3 "${CLAUDE_PLUGIN_ROOT}/bin/agent_city.py" ask; exit 0')
    GOV_COMMAND = ('[ -z "${AGENT_ROLE:-}" ] && [ -f "${AGENT_CITY_DIR:-$HOME/.cache/agent-city}/on" ] && '
                   'exec python3 "${CLAUDE_PLUGIN_ROOT}/bin/agent_city.py" gov-watch; exit 0')
    # Talking (tests/test_agent_city_chat.py, owner 2026-09-27): the prompt
    # and each turn's last text go to chat.jsonl (say); a session with
    # AGENT_ROLE waits for the owner's message in the background (chat-watch).
    SAY_COMMAND = ('[ -f "${AGENT_CITY_DIR:-$HOME/.cache/agent-city}/on" ] && '
                   'python3 "${CLAUDE_PLUGIN_ROOT}/bin/agent_city.py" say; exit 0')
    CHAT_COMMAND = ('[ -n "${AGENT_ROLE:-}" ] && [ -f "${AGENT_CITY_DIR:-$HOME/.cache/agent-city}/on" ] && '
                    'exec python3 "${CLAUDE_PLUGIN_ROOT}/bin/agent_city.py" chat-watch; exit 0')
    SAY = {"hooks": [{"type": "command", "command": SAY_COMMAND, "timeout": 5}]}
    EXTRA = {
        "PermissionRequest": [{"hooks": [{"type": "command", "command": ASK_COMMAND, "timeout": 3660}]}],
        "Stop": [SAY,
                 {"hooks": [{"type": "command", "command": GOV_COMMAND, "async": True, "asyncRewake": True}]},
                 {"hooks": [{"type": "command", "command": CHAT_COMMAND, "async": True, "asyncRewake": True}]}],
        "UserPromptSubmit": [SAY],
        "SubagentStop": [SAY],
    }


    def test_the_off_path_of_the_new_commands_starts_nothing(self):
        base = tempfile.mkdtemp(prefix="layout_city_")
        self.addCleanup(shutil.rmtree, base, True)
        env = dict(os.environ, AGENT_CITY_DIR=os.path.join(base, "city"),
                   CLAUDE_PLUGIN_ROOT=os.path.join(base, "no-plugin"), HOME=base)
        env.pop("AGENT_ROLE", None)
        role_env = dict(env, AGENT_ROLE="task-manager")
        for command, e in ((self.ASK_COMMAND, env), (self.GOV_COMMAND, env), (self.SAY_COMMAND, env),
                           (self.CHAT_COMMAND, env), (self.CHAT_COMMAND, role_env)):
            with self.subTest(command=command, role=e.get("AGENT_ROLE", "")):
                result = subprocess.run(["sh", "-c", command], input=b"{}", env=e,
                                        capture_output=True, timeout=20)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))


class TestPrinciplesRuntimeShape(unittest.TestCase):
    """W5 and W7 stop assuming Orca and a second terminal."""

    def rule(self, path, name, nxt=None):
        return part(read(*path), name, nxt)


    def test_no_new_doc_file_was_added(self):
        """R3 allows requirement, test and main idea docs. Nothing else."""
        # md-slim-principles: GLOSSARY.md and NOTICE.md are the owner-approved root docs next to rules/
        allowed = {"PRINCIPLES.md", "README.md", "CLAUDE.md", "AGENTS.md", "GLOSSARY.md", "NOTICE.md"}
        found = {n for n in os.listdir(ROOT) if n.endswith(".md")}
        self.assertEqual(found - allowed, set())


# md-slim-principles: the rules/ file of each code this helper cuts (codes.md); one file per code


class TestA11ToA18Texts(unittest.TestCase):


    def test_a14_the_reviewer_model_mapping(self):
        self.assertIn("agent_conf.py cli-model", read(*MERGE))


    def test_a16_no_diff_read(self):
        sys.path.insert(0, os.path.join(ROOT, "bin"))
        import agent_checks
        self.assertNotIn("DIFF READ", agent_checks.BUILDER_BLOCKS)


class TestP8LostTwin(unittest.TestCase):
    """The twin of a removed levels test, test_this_repo_has_its_file (removed with the levels)."""

    def test_this_repo_has_its_file(self):
        tracked = subprocess.run(["git", "-C", ROOT, "ls-files", "agent_repo.conf"], capture_output=True,
                                 text=True).stdout.strip()
        self.assertEqual(tracked, "agent_repo.conf")
        core = [l for l in read("agent_repo.conf").splitlines() if l.startswith("core_paths=")][0]
        for p in ("hooks/", ".claude-plugin/", "bin/agent_conf.py", "bin/agent_owner_order.py"):
            self.assertIn(p, core.split("=", 1)[1].split(","))


def rule_body_lines(text, head):
    lines = text.splitlines()
    i = next(n for n, l in enumerate(lines) if l.startswith(head))
    out = []
    for l in lines[i + 1:]:
        if l.startswith("## ") or re.match(r"^[A-Z]\d+\. ", l):
            break
        if l.strip():
            out.append(l)
    return out


class TestS6SkillRename(unittest.TestCase):
    """FIX ORDER 2 S6 (TELL 7e677c4d, owner 2026-11-26 "test-slim and md-slim rename abit to slim-test-case to
    slim-markdown"): the two skills carry their new names everywhere; task names in history stay."""

    NEW = {"slim-testcase": "test-slim", "slim-markdown": "md-slim"}

    def test_s6_the_folders_and_frontmatter(self):
        for new, old in self.NEW.items():
            with self.subTest(skill=new):
                self.assertFalse(os.path.exists(os.path.join(ROOT, "skills", old)), old)
                text = read("skills", new, "SKILL.md")
                self.assertIn("\nname: %s\n" % new, "\n" + text)
                self.assertIn("\n# /%s" % new, text)
                self.assertNotIn("/auto-pipeline:%s" % old, text)


    def test_s6_no_old_skill_name_is_left(self):
        pat = re.compile(r"auto-pipeline:(test-slim|md-slim)\b|skills/(test-slim|md-slim)\b|\b(test-slim|md-slim) skill\b")
        files = subprocess.run(["git", "-C", ROOT, "ls-files"], capture_output=True, text=True, check=True).stdout.split()
        hits = []
        for f in files:
            if not f.endswith((".md", ".py", ".sh", ".json")) or f.startswith("requirements/") \
                    or f == "tests/test_rules_text.py" or not os.path.exists(os.path.join(ROOT, f)):
                continue
            for n, line in enumerate(read(f).splitlines(), 1):
                if pat.search(line):
                    hits.append("%s:%d" % (f, n))
        self.assertEqual(hits, [])


class TestUserGuide(unittest.TestCase):
    """user-guide (owner 2026-11-30): guide/ holds the pages for users; the skill ships the same English page."""

    def test_the_skill_reference_is_the_guide_page(self):
        self.assertEqual(read("guide", "agent-flow.html"), read("skills", "flow-diagram", "reference.html"))


class TestSecurityContractText(unittest.TestCase):
    """phase-a-design-lane (Checks; examples 4, 5, 9): SECURITY and CONTRACT CHECK in the table, the reviewer,
    the two repo facts. Public repo: no private value in the new text."""

    FILES = (("agents", "reviewer.md"), ("rules", "checks.md"), ("rules", "setup.md"), ("bin", "agent_blocks.py"))


    def test_the_table_in_the_rule_is_the_table_of_the_tool(self):
        out = subprocess.run([sys.executable, os.path.join(BIN, "agent_blocks.py"), "table"], capture_output=True,
                             text=True, check=True).stdout.splitlines()
        text = read("rules", "checks.md")
        for row in out:
            self.assertIn(row, text)


    def test_the_conf_reader_takes_the_two_facts_as_globs(self):
        sys.path.insert(0, BIN)
        import agent_conf
        d = tempfile.mkdtemp(prefix="apui_")
        self.addCleanup(shutil.rmtree, d, True)
        with open(os.path.join(d, "agent_repo.conf"), "w") as fh:
            fh.write("api_paths=apps/api/**,services/**\nui_paths=apps/web/**\n")
        found, notes = agent_conf.repo_conf(d)
        self.assertEqual(found["api_paths"], "apps/api/**,services/**")
        self.assertEqual(found["ui_paths"], "apps/web/**")
        self.assertEqual(notes, [])
        with open(os.path.join(d, "agent_repo.conf"), "w") as fh:
            fh.write("api_paths=a b**{\n")
        found, notes = agent_conf.repo_conf(d)
        self.assertEqual(found.get("api_paths", ""), "")
        self.assertEqual(len(notes), 1)

    def test_no_private_value_in_the_changed_text(self):
        for parts in self.FILES:
            text = read(*parts)
            with self.subTest(file="/".join(parts)):
                self.assertIsNone(re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text.replace("noreply@anthropic.com", "")))
                self.assertIsNone(re.search(r"(?<![\w.-])\d{10,}(?![\w.-])", text))


class TestHandbackIsTheReport(unittest.TestCase):
    """handback-report: a subagent once ended with the hand-back "placeholder"; every agent file says it must be the report."""

    LINE = "Your final message (the hand-back) is the full report itself, never a placeholder or a pointer to it."
    EXEMPT = ("interior-designer.md",)   # a chat with the owner, no hand-back

    def test_every_agent_file_has_the_line(self):
        names = sorted(n for n in os.listdir(os.path.join(ROOT, "agents")) if n.endswith(".md"))
        self.assertGreaterEqual(len(names), 9)
        for name in names:
            if name in self.EXEMPT:
                continue
            with self.subTest(agent=name):
                self.assertIn(self.LINE, read("agents", name))



class TestBrowserPickTwoChromes(unittest.TestCase):
    """Several Chromes connected to one account: the browser-driving agents can list and select."""

    def tools(self, name):
        m = re.search(r"^tools:(.*)$", read("agents", name + ".md"), re.M)
        return m.group(1)

    def test_check_deputy_and_design_mock_have_list_and_select(self):
        for name in ("check-deputy", "design-mock"):
            t = self.tools(name)
            self.assertIn("mcp__claude-in-chrome__list_connected_browsers", t, name)
            self.assertIn("mcp__claude-in-chrome__select_browser", t, name)

    def test_ui_rule_names_the_case(self):
        ui = read("rules", "ui.md")
        self.assertIn("BROWSER PICK NEEDED:", ui)
        self.assertIn("browser:", ui)
        self.assertIn("list_connected_browsers", ui)

    def test_never_picks_by_own_judgement(self):
        ui = read("rules", "ui.md")
        self.assertIn("never picks", ui)  # keep: owner asked to pin that the deputy never picks a browser itself
        self.assertIn("browser: <deviceId>", ui)  # keep: owner asked to pin that the deputy never picks a browser itself
        self.assertIn("BROWSER PICK NEEDED: <name (deviceId)", ui)  # keep: owner asked to pin that the deputy never picks a browser itself
        self.assertIn("AskUserQuestion", ui)  # keep: owner asked to pin that the deputy never picks a browser itself
        self.assertNotIn("the one on this machine", ui)  # keep: owner asked to pin that the deputy never picks a browser itself


class TestDoneReportTimeLine(unittest.TestCase):
    """done-report-time-line: the two texts read at a done report name the TIME line of rules/time.md."""

    def test_merge_step_5_and_the_report_rule_name_the_time_line(self):
        step = part(read("skills", "merge", "SKILL.md"), "5. On `MERGE PASS`", "6. On `MERGE FAIL`")
        for pin in ("TIME: est <n>m, actual <n>m, wait <n>m", "rules/time.md", "agent_completed.txt",
                    "`est=`", "`work=`", "`wait=`"):
            self.assertIn(pin, step)  # keep: the brief asked to pin that both report texts name the TIME line
        report = part(read("rules", "human.md"), "## H3. Report")
        self.assertIn("TIME line", report)  # keep: the brief asked to pin that both report texts name the TIME line
        self.assertIn("rules/time.md", report)  # keep: the brief asked to pin that both report texts name the TIME line
