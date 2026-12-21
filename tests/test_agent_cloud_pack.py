"""Tests of bin/agent-cloud-pack.sh: what the pack lays into a repo, settings merge, update, output.

requirements/plugin-slim.md. One class per feature. Older task contracts: git log -p of this file.
"""

import atexit
import hashlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from scripthelp import ROOT, ScriptCase  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

SCRIPT = os.path.join(ROOT, "bin", "agent-cloud-pack.sh")

PACK = os.path.join(".claude", "auto-pipeline")
# pack-dual: every packed hook command starts with the stand-down check (exit 0 = the plugin is active)
OFF = 'bash "$CLAUDE_PROJECT_DIR"/.claude/auto-pipeline/bin/agent-pack-off.sh || '
HOOK_CMD = OFF + 'bash "$CLAUDE_PROJECT_DIR"/.claude/auto-pipeline/bin/agent-start.sh'
# md-slim-principles (answer bd1ecc18): the rules block is a second SessionStart entry, right after the start part
RULES_CMD = HOOK_CMD + " --rules"
NAME_CMD = OFF + 'bash "$CLAUDE_PROJECT_DIR"/.claude/auto-pipeline/bin/agent-name.sh'
# helper-task-title (owner, 2026-10-28): the Helper's task title, on every prompt
PROMPT_NAME_CMD = OFF + 'bash "$CLAUDE_PROJECT_DIR"/.claude/auto-pipeline/bin/agent-name.sh --prompt'

# The city is local only: the pack ships no city hook and no sender.
POINTER = ("Run .claude/auto-pipeline/bin/agent-start.sh first. "
           "Follow its output. No work until the quiz says PASS.")
AGENTS_LINE = ("Run .claude/auto-pipeline/bin/agent-start.sh first. "
               "No work until the quiz says PASS.")
PYCACHE_LINE = ".claude/auto-pipeline/bin/__pycache__/"
ONE_SENTENCE = ("git clone https://github.com/maverick1014/auto-pipeline /tmp/ap"
                " && /tmp/ap/bin/agent-cloud-pack.sh .")   # settings-configure: no --language

PACKED_SKILLS = ["dispatch", "merge"]
NOT_PACKED_SKILLS = ["init", "cloud-pack"]
AGENT_FILES = ["fast-lane-deputy.md", "interior-designer.md", "merge-deputy.md", "worker.md"]
SHELL_SCRIPTS = ["agent-start.sh", "agent-file.sh", "agent-settings.sh",
                 "agent-resume.sh", "agent-init.sh",
                 "agent-runtime.sh", "agent-cloud-pack.sh"]
TASK_FILES = ["agent_todo.txt", "agent_completed.txt", "agent_ideas.txt",
              "agent_worktree.txt"]
ALLOW_RULES = [
    "Bash(git push origin --delete *)",
    "Bash(git branch -d *)",
    "Bash(git worktree remove *)",
    "Bash(git worktree prune)",
    "Bash(orca worktree rm *)",
    "Bash(orca terminal close *)",
]

SOURCE_PARTS = ["bin", "skills", "agents", "hooks", ".claude-plugin",
                "PRINCIPLES.md", "rules", "GLOSSARY.md", "NOTICE.md"]

USER_SETTINGS = {
    "model": "opus",
    "env": {"FOO": "bar"},
    "permissions": {"allow": ["Bash(ls *)"], "deny": ["Bash(rm -rf *)"]},
    "hooks": {
        "PreToolUse": [{"matcher": "Bash", "hooks": [
            {"type": "command", "command": "echo pre"}]}],
        "SessionStart": [{"hooks": [
            {"type": "command", "command": "echo mine"}]}],
    },
}
USER_CLAUDE_MD = "# My repo\nBe nice.\n"


def transform(text):
    return (text.replace("${CLAUDE_PLUGIN_ROOT}", ".claude/auto-pipeline")
                .replace("/auto-pipeline:", "/"))


def read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def read_text(path):
    with open(path) as fh:
        return fh.read()


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)


def conf_dict(path):
    out = {}
    for line in read_text(path).splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip()
    return out


def snapshot(root):
    """Every file and folder under root, with bytes and mode. .git and
    __pycache__ are left out."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames
                             if d not in (".git", "__pycache__"))
        for name in dirnames:
            out[os.path.relpath(os.path.join(dirpath, name), root) + "/"] = "dir"
        for name in filenames:
            full = os.path.join(dirpath, name)
            out[os.path.relpath(full, root)] = (
                read_bytes(full), stat.S_IMODE(os.lstat(full).st_mode))
    return out


def git(path, *args):
    return subprocess.run(["git", "-C", path] + list(args), check=True,
                          capture_output=True, text=True).stdout


def git_init(path):
    subprocess.run(["git", "init", "-q", path], check=True, capture_output=True)
    git(path, "config", "user.email", "t@t.t")
    git(path, "config", "user.name", "t")
    write_text(os.path.join(path, "seed.txt"), "x\n")
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "seed")


def session_start_commands(settings):
    out = []
    for entry in settings.get("hooks", {}).get("SessionStart", []):
        for hook in entry.get("hooks", []):
            out.append(hook.get("command", ""))
    return out


_PACK_MEMO = {}
_BASE_MARK = "\0BASE\0"


def _tree_key(root, skip_git=False):
    """One hash of every folder, file name, mode and byte under root."""
    digest = hashlib.sha1()
    for dirpath, dirnames, filenames in os.walk(root):
        if skip_git and dirpath == root:
            dirnames[:] = [d for d in dirnames if d != ".git"]
        dirnames.sort()
        digest.update(b"D" + os.path.relpath(dirpath, root).encode() + b"\0")
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            mode = os.lstat(full).st_mode
            data = os.readlink(full).encode() if stat.S_ISLNK(mode) else read_bytes(full)
            digest.update(b"F%s\0%o\0%d\0" % (name.encode(), stat.S_IMODE(mode), len(data)))
            digest.update(data)
    return digest.hexdigest()


def _outside_key(base, target):
    """_tree_key of the temp folder without the repo (source copy, home)."""
    digest = hashlib.sha1()
    for dirpath, dirnames, filenames in os.walk(base):
        if dirpath == base:
            dirnames[:] = [d for d in dirnames if os.path.join(base, d) != target]
        dirnames.sort()
        digest.update(b"D" + os.path.relpath(dirpath, base).encode() + b"\0")
        for name in sorted(filenames):
            data = read_bytes(os.path.join(dirpath, name))
            digest.update(name.encode() + b"\0" + data)
    return digest.hexdigest()


def _capture(root):
    """(folders, {path: (bytes, mode)}) of root without .git; None when there is a symlink."""
    dirs, files = [], {}
    for dirpath, dirnames, filenames in os.walk(root):
        if dirpath == root:
            dirnames[:] = [d for d in dirnames if d != ".git"]
        for name in dirnames:
            full = os.path.join(dirpath, name)
            if os.path.islink(full):
                return None
            dirs.append(os.path.relpath(full, root))
        for name in filenames:
            full = os.path.join(dirpath, name)
            if os.path.islink(full):
                return None
            files[os.path.relpath(full, root)] = (read_bytes(full), stat.S_IMODE(os.lstat(full).st_mode))
    return dirs, files


def _lay_down(root, dirs, files):
    for name in os.listdir(root):
        if name != ".git":
            full = os.path.join(root, name)
            if os.path.isdir(full) and not os.path.islink(full):
                shutil.rmtree(full)
            else:
                os.remove(full)
    for rel in dirs:
        os.makedirs(os.path.join(root, rel), exist_ok=True)
    for rel, (data, mode) in files.items():
        full = os.path.join(root, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as fh:
            fh.write(data)
        os.chmod(full, mode)


from sharedrepo import shared_fixture  # noqa: E402


class PackCase(unittest.TestCase):
    """A throwaway copy of this plugin as the source, and a throwaway repo
    that already has settings of its own and a CLAUDE.md."""

    def setUp(self):
        if not os.path.exists(SCRIPT):
            self.fail("bin/agent-cloud-pack.sh does not exist yet. Write it.")
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="cloud_pack_"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.home = os.path.join(self.base, "home")
        os.makedirs(self.home)
        self.src = self.make_source()
        self.target = os.path.join(self.base, "target")
        os.makedirs(self.target)
        git_init(self.target)
        write_text(self.t(".claude", "settings.json"),
                   json.dumps(USER_SETTINGS, indent=2) + "\n")
        write_text(self.t("CLAUDE.md"), USER_CLAUDE_MD)

    # ---- fixture ----

    def make_source(self):
        src = os.path.join(self.base, "src")
        os.makedirs(src)
        for part in SOURCE_PARTS:
            full = os.path.join(ROOT, part)
            if os.path.isdir(full):
                shutil.copytree(full, os.path.join(src, part),
                                ignore=shutil.ignore_patterns("__pycache__",
                                                              "*.pyc"))
            elif os.path.exists(full):
                shutil.copy2(full, os.path.join(src, part))
        return src

    def source_version(self):
        with open(os.path.join(self.src, ".claude-plugin", "plugin.json")) as fh:
            return json.load(fh)["version"]

    def set_source_version(self, version):
        path = os.path.join(self.src, ".claude-plugin", "plugin.json")
        with open(path) as fh:
            data = json.load(fh)
        data["version"] = version
        with open(path, "w") as fh:
            json.dump(data, fh, indent=2)

    def s(self, *parts):
        return os.path.join(self.src, *parts)

    def t(self, *parts):
        return os.path.join(self.target, *parts)

    def p(self, *parts):
        return os.path.join(self.target, PACK, *parts)

    def env(self, extra=None):
        env = dict(os.environ)
        for key in list(env):
            if key.startswith("CLAUDE_PLUGIN_OPTION_"):
                env.pop(key)
        for key in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT", "AGENT_ROLE",
                    "CLAUDE_CODE_REMOTE", "AGENT_RUNTIME",
                    "AGENT_START_DEDUPE_SEC", "PYTHONDONTWRITEBYTECODE",
                    "CLAUDE_CONFIG_DIR"):
            env.pop(key, None)
        env["HOME"] = self.home
        # a cloud VM has no user settings: the packed scripts read an empty
        # config dir, never this machine's own (its pluginConfigs set language)
        env["CLAUDE_CONFIG_DIR"] = os.path.join(self.base, "no-claude-config")
        env["AGENT_FAKE_RAM"] = "10"
        env["AGENT_FAKE_CPU"] = "10"
        env.update(extra or {})
        return env

    # ---- running ----

    def pack(self, *args, target=None, cwd=None):
        """Run the pack. A run on this repo (default target and folder) is made
        for real once per process for each distinct start state (source files,
        repo files, arguments); a later test that starts from the same state
        gets the same files and the same output laid down again (_PACK_MEMO)."""
        plain = target is None and cwd is None
        target = self.target if target is None else target
        argv = [self.s("bin", "agent-cloud-pack.sh")]
        if target != "":
            argv.append(target)
        if not plain:
            return self._pack_run(argv + list(args), cwd)
        key = (_tree_key(self.src), _tree_key(self.target, skip_git=True), tuple(args))
        hit = _PACK_MEMO.get(key)
        if hit is not None:
            _lay_down(self.target, hit["dirs"], hit["files"])
            return subprocess.CompletedProcess(
                argv + list(args), hit["code"],
                hit["stdout"].replace(_BASE_MARK, self.base),
                hit["stderr"].replace(_BASE_MARK, self.base))
        outside = _outside_key(self.base, self.target)
        git_dir = _tree_key(self.t(".git"))
        result = self._pack_run(argv + list(args), cwd)
        after = _capture(self.target)
        # a run that wrote anywhere else (source, home, .git), or left this
        # temp folder's name in a file, is not replayed: every test runs it
        if (after is not None and _outside_key(self.base, self.target) == outside
                and _tree_key(self.t(".git")) == git_dir
                and _tree_key(self.src) == key[0]
                and not any(self.base.encode() in data for data, _ in after[1].values())):
            _PACK_MEMO[key] = {
                "dirs": after[0], "files": after[1], "code": result.returncode,
                "stdout": result.stdout.replace(self.base, _BASE_MARK),
                "stderr": result.stderr.replace(self.base, _BASE_MARK)}
        return result

    def _pack_run(self, argv, cwd):
        return subprocess.run(argv, cwd=cwd or self.base,
                              env=self.env(), capture_output=True, text=True,
                              input="", timeout=120)

    def packed(self, script, *args, env=None, cwd=None, stdin=""):
        return subprocess.run([self.p("bin", script)] + list(args),
                              cwd=cwd or self.target, env=self.env(env),
                              capture_output=True, text=True, input=stdin,
                              timeout=90)

    def assertOk(self, result):
        self.assertEqual(
            result.returncode, 0,
            "exit %d\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (result.returncode, result.stdout, result.stderr))
        return result.stdout

    def settings(self):
        with open(self.t(".claude", "settings.json")) as fh:
            return json.load(fh)


# ---------------------------------------------------------------------------


@shared_fixture(guard="base")   # one pack for the class; the tests only read it
class TestEveryFileLands(PackCase):
    def setUp(self):
        super().setUp()
        self.src_before = snapshot(self.src)
        self.out = self.assertOk(self.pack())

    def src_bin_files(self):
        return sorted(n for n in os.listdir(self.s("bin"))
                      if os.path.isfile(self.s("bin", n)))

    def test_bin_is_copied_whole(self):
        for name in self.src_bin_files():
            with self.subTest(name=name):
                self.assertTrue(os.path.isfile(self.p("bin", name)),
                                "%s/bin/%s is missing" % (PACK, name))
                self.assertEqual(read_bytes(self.p("bin", name)),
                                 read_bytes(self.s("bin", name)))

    def test_bin_keeps_every_mode(self):
        for name in self.src_bin_files():
            with self.subTest(name=name):
                self.assertEqual(
                    stat.S_IMODE(os.stat(self.p("bin", name)).st_mode),
                    stat.S_IMODE(os.stat(self.s("bin", name)).st_mode))

    def test_the_shell_scripts_are_executable(self):
        for name in SHELL_SCRIPTS:
            with self.subTest(name=name):
                self.assertTrue(os.access(self.p("bin", name), os.X_OK))

    def test_nothing_else_is_in_the_packed_bin(self):
        packed = sorted(n for n in os.listdir(self.p("bin"))
                        if n != "__pycache__")
        self.assertEqual(packed, self.src_bin_files())

    def test_principles_is_copied(self):
        self.assertEqual(read_bytes(self.p("PRINCIPLES.md")),
                         read_bytes(self.s("PRINCIPLES.md")))

    def test_the_rule_files_glossary_and_notice_are_copied(self):
        # md-slim-principles A 1, section 4: the pack carries rules/checks.md, GLOSSARY.md, NOTICE.md
        for parts in (("rules", "checks.md"), ("GLOSSARY.md",), ("NOTICE.md",)):
            with self.subTest(parts=parts):
                self.assertEqual(read_bytes(self.p(*parts)), read_bytes(self.s(*parts)))
        self.assertEqual(sorted(os.listdir(self.p("rules"))), sorted(os.listdir(self.s("rules"))))

    def test_the_version_marker_is_the_source_version(self):
        self.assertEqual(read_text(self.p("VERSION")),
                         self.source_version() + "\n")

    def test_the_skills_land_as_project_skills(self):
        for name in PACKED_SKILLS:
            with self.subTest(name=name):
                self.assertEqual(
                    read_text(self.t(".claude", "skills", name, "SKILL.md")),
                    transform(read_text(self.s("skills", name, "SKILL.md"))))

    def test_init_and_cloud_pack_are_not_packed(self):
        for name in NOT_PACKED_SKILLS:
            with self.subTest(name=name):
                self.assertFalse(os.path.exists(
                    self.t(".claude", "skills", name)))

    def test_the_agents_land(self):
        for name in AGENT_FILES:
            with self.subTest(name=name):
                self.assertEqual(
                    read_text(self.t(".claude", "agents", name)),
                    transform(read_text(self.s("agents", name))))

    def test_no_plugin_root_variable_is_left(self):
        for folder in ("skills", "agents"):
            for dirpath, _, names in os.walk(self.t(".claude", folder)):
                for name in names:
                    with self.subTest(file=os.path.join(dirpath, name)):
                        text = read_text(os.path.join(dirpath, name))
                        self.assertNotIn("CLAUDE_PLUGIN_ROOT", text)

    def test_packed_text_points_into_the_pack(self):
        text = read_text(self.t(".claude", "skills", "dispatch", "SKILL.md"))
        self.assertIn(".claude/auto-pipeline/bin/agent-file.sh", text)

    def test_nothing_lands_where_it_must_not(self):
        self.assertFalse(os.path.exists(self.t(".auto-pipeline")),
                         ".auto-pipeline/ is the no-git state fallback")
        self.assertFalse(os.path.exists(self.t("bin")))
        self.assertFalse(os.path.exists(self.t("PRINCIPLES.md")))
        self.assertFalse(os.path.exists(self.t(".claude", "auto-pipeline",
                                               "skills")))

    def test_the_source_is_never_written(self):
        self.assertEqual(snapshot(self.src), self.src_before)

    def test_the_task_files_are_made(self):
        self.assertFalse(os.path.exists(self.t("agent.conf")))
        for name in TASK_FILES + ["AGENTS.md"]:
            with self.subTest(name=name):
                self.assertTrue(os.path.isfile(self.t(name)))
        self.assertTrue(os.path.isdir(self.t(".secrets")))

    def test_agents_md_names_the_pack_by_relative_path(self):
        text = read_text(self.t("AGENTS.md"))
        self.assertIn(AGENTS_LINE, text)
        self.assertNotIn(self.target, text)

    def test_gitignore_keeps_pycache_out_once(self):
        lines = read_text(self.t(".gitignore")).splitlines()
        self.assertEqual(lines.count(PYCACHE_LINE), 1)
        self.assertIn(".secrets/", lines)


class TestSettingsMerge(PackCase):
    def test_every_existing_key_is_kept(self):
        self.assertOk(self.pack())
        data = self.settings()
        self.assertEqual(data["model"], "opus")
        self.assertEqual(data["env"], {"FOO": "bar"})
        self.assertEqual(data["permissions"]["deny"], ["Bash(rm -rf *)"])
        user_pre = USER_SETTINGS["hooks"]["PreToolUse"]
        self.assertEqual(data["hooks"]["PreToolUse"][:len(user_pre)], user_pre,
                         "the user's own hooks stay first, unchanged")

    def test_exactly_the_two_start_entries_in_order(self):
        self.assertOk(self.pack())
        cmds = session_start_commands(self.settings())
        self.assertEqual([c for c in cmds if "agent-start.sh" in c], [HOOK_CMD, RULES_CMD])

    def test_an_older_pack_gets_the_rules_entry_right_after_the_start(self):
        data = json.loads(json.dumps(USER_SETTINGS))
        data["hooks"]["SessionStart"].append({"hooks": [{"type": "command", "command": HOOK_CMD}]})
        data["hooks"]["SessionStart"].append({"hooks": [{"type": "command", "command": NAME_CMD, "timeout": 5}]})
        write_text(self.t(".claude", "settings.json"), json.dumps(data))
        self.assertOk(self.pack())
        cmds = session_start_commands(self.settings())
        mine = [c for c in cmds if ".claude/auto-pipeline/bin/" in c]
        self.assertEqual(mine, [HOOK_CMD, RULES_CMD, NAME_CMD])
        self.assertOk(self.pack())
        self.assertEqual(session_start_commands(self.settings()), cmds, "a rerun adds nothing")

    def test_the_users_own_session_start_hook_is_kept(self):
        self.assertOk(self.pack())
        self.assertIn("echo mine", session_start_commands(self.settings()))

    def test_the_rules_come_after_the_users_own(self):
        self.assertOk(self.pack())
        allow = self.settings()["permissions"]["allow"]
        self.assertEqual(allow, ["Bash(ls *)"] + ALLOW_RULES)

    def test_a_rule_already_there_is_not_added_twice(self):
        data = json.loads(json.dumps(USER_SETTINGS))
        data["permissions"]["allow"].append("Bash(git branch -d *)")
        write_text(self.t(".claude", "settings.json"), json.dumps(data))
        self.assertOk(self.pack())
        allow = self.settings()["permissions"]["allow"]
        self.assertEqual(allow.count("Bash(git branch -d *)"), 1)
        for rule in ALLOW_RULES:
            with self.subTest(rule=rule):
                self.assertIn(rule, allow)

    def test_a_hook_already_there_in_another_form_is_not_added_again(self):
        data = json.loads(json.dumps(USER_SETTINGS))
        data["hooks"]["SessionStart"].append({"hooks": [{
            "type": "command",
            "command": '"$CLAUDE_PROJECT_DIR/.claude/auto-pipeline/bin/agent-start.sh"'}]})
        write_text(self.t(".claude", "settings.json"), json.dumps(data))
        self.assertOk(self.pack())
        cmds = session_start_commands(self.settings())
        self.assertEqual(len([c for c in cmds if "agent-start.sh" in c and "--rules" not in c]), 1)
        self.assertEqual(len([c for c in cmds if "agent-start.sh --rules" in c]), 1)

    def test_a_repo_with_no_settings_gets_one(self):
        os.remove(self.t(".claude", "settings.json"))
        self.assertOk(self.pack())
        data = self.settings()
        self.assertEqual(session_start_commands(data), [HOOK_CMD, RULES_CMD, NAME_CMD])
        self.assertEqual(data["permissions"]["allow"], ALLOW_RULES)

    def test_the_pack_has_no_city_hook(self):
        os.remove(self.t(".claude", "settings.json"))
        self.assertOk(self.pack())
        self.assertNotIn("agent-city", json.dumps(self.settings()))

    def test_broken_settings_stop_the_pack_and_nothing_is_written(self):
        write_text(self.t(".claude", "settings.json"), "{not json")
        before = snapshot(self.target)
        result = self.pack()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("settings.json", result.stdout + result.stderr)
        self.assertEqual(snapshot(self.target), before)


class TestCloseCaseAndNameHooks(PackCase):
    WANTED = (("SessionStart", "agent-name.sh"),
              ("UserPromptSubmit", "agent-close-case.sh"))

    def count(self, event, script):
        marker = ".claude/auto-pipeline/bin/" + script
        return sum(marker in h.get("command", "")
                   for e in self.settings().get("hooks", {}).get(event, [])
                   for h in e.get("hooks", []))

    def test_a_fresh_pack_has_both_hooks(self):
        self.assertOk(self.pack())
        for event, script in self.WANTED:
            with self.subTest(script=script):
                self.assertEqual(self.count(event, script), 1)
                self.assertTrue(os.path.exists(self.t(".claude", "auto-pipeline", "bin", script)))
        self.assertIn(OFF + 'bash "$CLAUDE_PROJECT_DIR"/.claude/auto-pipeline/bin/agent-close-case.sh',
                      json.dumps(self.settings()).replace("\\\"", '"'))
        packed = json.dumps(self.settings()["hooks"])
        for gone in ("agent-show-todo.sh", "agent-show-question.sh"):
            self.assertNotIn(gone, packed)
        for name in ("agent_questions.py", "agent-questions-page.html"):
            with self.subTest(name=name):
                self.assertTrue(os.path.exists(self.t(".claude", "auto-pipeline", "bin", name)))

    def test_a_second_run_and_an_update_add_no_duplicate(self):
        self.assertOk(self.pack())
        self.assertOk(self.pack())
        self.assertOk(self.pack("--update"))
        for event, script in self.WANTED:
            with self.subTest(script=script):
                self.assertEqual(self.count(event, script), 1)

    def test_update_adds_them_to_an_older_pack(self):
        self.assertOk(self.pack())
        data = self.settings()
        for event, _ in self.WANTED:
            data["hooks"][event] = [e for e in data["hooks"].get(event, [])
                                    if not any("agent-name.sh" in h.get("command", "") or
                                               "agent-close-case.sh" in h.get("command", "")
                                               for h in e.get("hooks", []))]
        write_text(self.t(".claude", "settings.json"), json.dumps(data, indent=2) + "\n")
        self.assertEqual(self.count("UserPromptSubmit", "agent-close-case.sh"), 0)
        self.assertOk(self.pack("--update"))
        for event, script in self.WANTED:
            with self.subTest(script=script):
                self.assertEqual(self.count(event, script), 1)
        for entry in USER_SETTINGS["hooks"]["SessionStart"]:
            self.assertIn(entry, self.settings()["hooks"]["SessionStart"])


class TestHelperTaskHook(PackCase):
    """The UserPromptSubmit name hook (agent-name.sh --prompt) is packed too."""

    def prompt_hooks(self):
        return [h for e in self.settings().get("hooks", {}).get("UserPromptSubmit", [])
                for h in e.get("hooks", []) if "agent-name.sh" in h.get("command", "")]

    def test_a_fresh_pack_has_it_once(self):
        self.assertOk(self.pack())
        self.assertEqual(self.prompt_hooks(),
                         [{"type": "command", "command": PROMPT_NAME_CMD, "timeout": 5}])
        start = [h for e in self.settings()["hooks"]["SessionStart"]
                 for h in e.get("hooks", []) if "agent-name.sh" in h.get("command", "")]
        self.assertEqual([h["command"] for h in start], [NAME_CMD])

    def test_a_second_run_and_an_update_add_no_duplicate(self):
        self.assertOk(self.pack())
        self.assertOk(self.pack())
        self.assertOk(self.pack("--update"))
        self.assertEqual(len(self.prompt_hooks()), 1)

    def test_update_adds_it_to_an_older_pack(self):
        self.assertOk(self.pack())
        data = self.settings()
        data["hooks"]["UserPromptSubmit"] = [
            e for e in data["hooks"]["UserPromptSubmit"]
            if "agent-name.sh" not in json.dumps(e)]
        write_text(self.t(".claude", "settings.json"), json.dumps(data, indent=2) + "\n")
        self.assertEqual(self.prompt_hooks(), [])
        self.assertOk(self.pack("--update"))
        self.assertEqual(len(self.prompt_hooks()), 1)
        self.assertIn("agent-close-case.sh", json.dumps(self.settings()["hooks"]["UserPromptSubmit"]))

    def test_the_packed_hook_titles_a_helper(self):
        self.assertOk(self.pack())
        lock = subprocess.run(["git", "-C", self.target, "rev-parse", "--path-format=absolute",
                               "--git-common-dir"], capture_output=True, text=True,
                              check=True).stdout.strip()
        write_text(os.path.join(lock, "agent_main.lock"), "%d 2026-10-28 10:00\n" % os.getpid())
        sid = "55555555-eeee-4eee-8eee-000000000005"
        env = {"CLAUDE_PID": "999999", "CLAUDE_CODE_SESSION_ID": sid,
               "ORCA_TERMINAL_HANDLE": "", "CLAUDE_PROJECT_DIR": self.target}
        self.assertOk(self.packed("agent-file.sh", "helper-task", "SST Calculation", env=env))
        stdin = json.dumps({"session_id": sid, "transcript_path": "/tmp/n.jsonl",
                            "cwd": self.target, "permission_mode": "auto",
                            "hook_event_name": "UserPromptSubmit", "prompt": "next"})
        result = subprocess.run(["bash", "-c", PROMPT_NAME_CMD], cwd=self.target,
                                env=self.env(env), capture_output=True, text=True,
                                input=stdin, timeout=60)
        self.assertEqual((result.returncode, result.stderr), (0, ""), result.stdout)
        self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"],
                         {"hookEventName": "UserPromptSubmit",
                          "sessionTitle": "target Helper - SST Calculation"})


class TestClaudeMd(PackCase):
    def test_the_pointer_is_appended_after_the_users_text(self):
        self.assertOk(self.pack())
        self.assertEqual(read_text(self.t("CLAUDE.md")),
                         USER_CLAUDE_MD + POINTER + "\n")

    def test_a_missing_claude_md_is_created_with_the_pointer(self):
        os.remove(self.t("CLAUDE.md"))
        self.assertOk(self.pack())
        self.assertEqual(read_text(self.t("CLAUDE.md")), POINTER + "\n")

    def test_no_final_newline_still_gives_the_pointer_its_own_line(self):
        write_text(self.t("CLAUDE.md"), "Be nice.")
        self.assertOk(self.pack())
        self.assertEqual(read_text(self.t("CLAUDE.md")),
                         "Be nice.\n" + POINTER + "\n")

    def test_a_claude_md_that_has_the_line_is_kept(self):
        text = "top\n" + POINTER + "\nbottom\n"
        write_text(self.t("CLAUDE.md"), text)
        self.assertOk(self.pack())
        self.assertEqual(read_text(self.t("CLAUDE.md")), text)


class TestIdempotent(PackCase):
    def test_a_second_run_changes_not_one_byte(self):
        self.assertOk(self.pack())
        before = snapshot(self.target)
        self.assertOk(self.pack())
        self.assertEqual(snapshot(self.target), before)

    def test_an_older_pack_is_left_alone_without_update(self):
        self.assertOk(self.pack())
        before = snapshot(self.target)
        self.set_source_version("9.9.9")
        with open(self.s("bin", "agent-start.sh"), "a") as fh:
            fh.write("# newer\n")
        out = self.assertOk(self.pack())
        self.assertEqual(snapshot(self.target), before)
        self.assertIn("--update", out)


@shared_fixture(guard="base")   # one pack, edits and --update for the class
class TestUpdate(PackCase):
    def setUp(self):
        super().setUp()
        # a script that the next source version drops
        write_text(self.s("bin", "agent-old.sh"), "#!/usr/bin/env bash\n")
        os.chmod(self.s("bin", "agent-old.sh"), 0o755)
        self.assertOk(self.pack())

        # the human keeps working in the repo
        write_text(self.t("agent_todo.txt"), "a task\n")
        with open(self.t("CLAUDE.md"), "a") as fh:
            fh.write("More.\n")
        data = self.settings()
        data["theme"] = "dark"
        write_text(self.t(".claude", "settings.json"),
                   json.dumps(data, indent=2) + "\n")
        write_text(self.t(".claude", "skills", "mine", "SKILL.md"),
                   "---\nname: mine\ndescription: mine\n---\nmine\n")
        write_text(self.t(".claude", "agents", "mine.md"), "mine\n")
        self.user_files = {name: read_bytes(self.t(name)) for name in (
            "agent_todo.txt", "CLAUDE.md", "AGENTS.md",
            ".gitignore", os.path.join(".claude", "settings.json"),
            os.path.join(".claude", "skills", "mine", "SKILL.md"),
            os.path.join(".claude", "agents", "mine.md"))}

        # a newer source
        self.set_source_version("9.9.9")
        os.remove(self.s("bin", "agent-old.sh"))
        write_text(self.s("bin", "agent-new.sh"), "#!/usr/bin/env bash\n")
        os.chmod(self.s("bin", "agent-new.sh"), 0o755)
        os.remove(self.s("rules", "ui.md"))
        write_text(self.s("rules", "new.md"), "# New\nRead when: x.\n")
        for parts in (("bin", "agent-start.sh"), ("PRINCIPLES.md",),
                      ("skills", "dispatch", "SKILL.md"),
                      ("agents", "worker.md"), ("rules", "checks.md"), ("GLOSSARY.md",), ("NOTICE.md",)):
            with open(self.s(*parts), "a") as fh:
                fh.write("\n# newer ${CLAUDE_PLUGIN_ROOT}/bin/x\n")

        self.out = self.assertOk(self.pack("--update"))

    def test_bin_is_refreshed(self):
        self.assertEqual(read_bytes(self.p("bin", "agent-start.sh")),
                         read_bytes(self.s("bin", "agent-start.sh")))

    def test_a_new_script_arrives_executable(self):
        self.assertTrue(os.access(self.p("bin", "agent-new.sh"), os.X_OK))

    def test_a_script_the_source_dropped_is_gone(self):
        self.assertFalse(os.path.exists(self.p("bin", "agent-old.sh")))

    def test_principles_is_refreshed(self):
        self.assertEqual(read_bytes(self.p("PRINCIPLES.md")),
                         read_bytes(self.s("PRINCIPLES.md")))

    def test_the_rule_files_are_refreshed(self):
        for parts in (("rules", "checks.md"), ("GLOSSARY.md",), ("NOTICE.md",), ("rules", "new.md")):
            with self.subTest(parts=parts):
                self.assertEqual(read_bytes(self.p(*parts)), read_bytes(self.s(*parts)))
        self.assertFalse(os.path.exists(self.p("rules", "ui.md")), "a rule file the source dropped is gone")

    def test_skills_and_agents_are_refreshed(self):
        self.assertEqual(
            read_text(self.t(".claude", "skills", "dispatch", "SKILL.md")),
            transform(read_text(self.s("skills", "dispatch", "SKILL.md"))))
        self.assertEqual(
            read_text(self.t(".claude", "agents", "worker.md")),
            transform(read_text(self.s("agents", "worker.md"))))

    def test_the_version_marker_moves(self):
        self.assertEqual(read_text(self.p("VERSION")), "9.9.9\n")

    def test_the_users_files_are_untouched(self):
        for name, before in self.user_files.items():
            with self.subTest(name=name):
                self.assertEqual(read_bytes(self.t(name)), before)

    def test_a_second_update_changes_nothing(self):
        before = snapshot(self.target)
        self.assertOk(self.pack("--update"))
        self.assertEqual(snapshot(self.target), before)


class TestSkillFolders(PackCase):
    """cloud-pack-spec-page: a skill with more than SKILL.md packs its whole folder."""

    def skill(self, *parts):
        return self.t(".claude", "skills", *parts)

    def test_spec_page_packs_whole_with_executable_build(self):
        self.assertOk(self.pack())
        build = self.skill("spec-page", "build.sh")
        self.assertTrue(os.path.isfile(build))
        self.assertTrue(os.access(build, os.X_OK))
        for parts in (("parts", "tokens.css"), ("examples", "new-feature.html"),
                      ("examples", "src", "manifest.txt"),
                      ("examples", "analysis", "index.html")):
            with self.subTest(parts=parts):
                self.assertEqual(read_bytes(self.skill("spec-page", *parts)),
                                 read_bytes(self.s("skills", "spec-page", *parts)))

    def test_a_skill_with_only_skill_md_packs_as_before(self):
        self.assertOk(self.pack())
        self.assertEqual(os.listdir(self.skill("dispatch")), ["SKILL.md"])

    def test_update_refreshes_a_part_and_keeps_the_users_skill(self):
        self.assertOk(self.pack())
        write_text(self.skill("mine", "SKILL.md"), "mine\n")
        write_text(self.skill("mine", "extra.txt"), "mine too\n")
        with open(self.s("skills", "spec-page", "parts", "tokens.css"), "a") as fh:
            fh.write("/* newer */\n")
        self.set_source_version("9.9.9")
        self.assertOk(self.pack("--update"))
        self.assertEqual(read_bytes(self.skill("spec-page", "parts", "tokens.css")),
                         read_bytes(self.s("skills", "spec-page", "parts", "tokens.css")))
        self.assertTrue(os.access(self.skill("spec-page", "build.sh"), os.X_OK))
        self.assertEqual(read_text(self.skill("mine", "extra.txt")), "mine too\n")
        self.assertEqual(read_text(self.skill("mine", "SKILL.md")), "mine\n")

    def test_init_and_cloud_pack_still_skipped(self):
        self.assertOk(self.pack())
        for name in NOT_PACKED_SKILLS:
            self.assertFalse(os.path.exists(self.skill(name)))


class TestRunsFromThePack(PackCase):
    def setUp(self):
        super().setUp()
        self.assertOk(self.pack())
        self.pack_root = os.path.join(self.target, PACK)

    def test_agent_start_prints_role_roots_rules_and_quiz(self):
        out = self.assertOk(self.packed(
            "agent-start.sh",
            env={"CLAUDE_PROJECT_DIR": self.target,
                 "AGENT_ROLE": "task-manager"}))
        self.assertIn("ROLE:", out)
        self.assertIn("PROJECT: %s | PLUGIN: %s"
                      % (self.target, self.pack_root), out)
        self.assertIn("RULES: the core (PRINCIPLES.md) and your reading list come in the rules block; "
                      "no rules block: run %s/bin/agent-start.sh --rules (S8)." % self.pack_root, out)
        self.assertIn("PATHS: rules/*.md, GLOSSARY.md and NOTICE.md are under %s/" % self.pack_root, out)
        self.assertIn("QUIZ: run %s/bin/agent-start.sh --quiz, then --answer."
                      % self.pack_root, out)
        self.assertIn("LANGUAGE: en", out)   # settings-configure: the default in a cloud pack
        self.assertNotIn("not set up", out)

    def test_the_settings_hook_runs_as_written(self):
        cmd = [c for c in session_start_commands(self.settings())
               if "agent-start.sh" in c][0]
        result = subprocess.run(
            ["bash", "-c", cmd], cwd=self.base,
            env=self.env({"CLAUDE_PROJECT_DIR": self.target,
                          "AGENT_ROLE": "task-manager"}),
            input=json.dumps({"cwd": self.target, "session_id": "pack-1",
                              "source": "startup"}),
            capture_output=True, text=True, timeout=90)
        out = self.assertOk(result)
        self.assertIn("PLUGIN: %s" % self.pack_root, out)
        self.assertIn("QUIZ:", out)

    def test_the_quiz_runs_from_the_pack(self):
        out = self.assertOk(self.packed("agent-start.sh", "--quiz"))
        self.assertIn("Q32.", out)

    def test_the_settings_script_runs_from_the_pack(self):
        # settings-configure: it only shows; a cloud session has no plugin, so the defaults
        out = self.assertOk(self.packed("agent-settings.sh"))
        self.assertIn("Language", out)
        self.assertIn("change: /plugin -> Installed -> auto-pipeline -> Configure", out)

    def test_the_file_script_runs_from_the_pack(self):
        self.assertOk(self.packed("agent-file.sh", "idea", "add", "packed"))
        self.assertIn("packed", read_text(self.t("agent_ideas.txt")))

    def test_the_runtime_script_runs_from_the_pack(self):
        out = self.assertOk(self.packed("agent-runtime.sh", "kind",
                                        env={"AGENT_RUNTIME": "plain"}))
        self.assertEqual(out.strip(), "plain")

    def test_pycache_never_shows_in_git_status(self):
        self.assertOk(self.packed("agent-settings.sh", "get", "language"))
        status = git(self.target, "status", "--porcelain",
                     "--untracked-files=all")
        self.assertNotIn("__pycache__", status)


@shared_fixture(guard="base", remember=("pack",))   # one pack run per argument list
class TestTheOutput(PackCase):
    def test_the_sentence_has_no_settings(self):
        out = self.assertOk(self.pack())
        self.assertIn(ONE_SENTENCE, out)
        self.assertNotIn("--language", out)

    def test_language_is_gone(self):
        # settings-configure 2026-11-25: a cloud session runs the defaults
        result = self.pack("--language", "zh")
        self.assertEqual(result.returncode, 2)
        self.assertIn("/plugin -> Installed -> auto-pipeline -> Configure", result.stdout + result.stderr)
        self.assertFalse(os.path.exists(self.t("agent.conf")))

    def test_it_reminds_about_the_github_app(self):
        out = self.assertOk(self.pack())
        self.assertIn("Claude GitHub App", out)

    def test_it_never_asks_the_human_to_paste_what_it_already_merged(self):
        out = self.assertOk(self.pack())
        self.assertNotIn("Paste that permission block", out)
        self.assertNotIn("a human must paste it", out)

    def test_it_still_passes_on_the_cloud_browser_hint(self):
        out = self.assertOk(self.pack())
        self.assertIn("agent-runtime.sh browser prints none", out)

    def test_each_file_line_names_the_real_repo_path(self):
        out = self.assertOk(self.pack())
        self.assertIn("created: .claude/auto-pipeline/bin/agent-start.sh", out)
        self.assertIn("created: .claude/auto-pipeline/PRINCIPLES.md", out)
        self.assertIn("created: .claude/auto-pipeline/rules/checks.md", out)
        self.assertIn("created: .claude/auto-pipeline/GLOSSARY.md", out)
        self.assertIn("created: .claude/auto-pipeline/NOTICE.md", out)
        self.assertIn("created: .claude/skills/dispatch/SKILL.md", out)
        self.assertIn("created: .claude/agents/worker.md", out)

    def test_it_says_to_commit_and_push(self):
        lowered = self.assertOk(self.pack()).lower()
        self.assertIn("commit", lowered)
        self.assertIn("push", lowered)


class TestUsage(PackCase):
    def test_help_exits_zero_and_writes_nothing(self):
        before = snapshot(self.target)
        result = subprocess.run([self.s("bin", "agent-cloud-pack.sh"), "-h"],
                                cwd=self.target, env=self.env(),
                                capture_output=True, text=True, input="")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--update", result.stdout)
        self.assertEqual(snapshot(self.target), before)

    def test_no_repo_path_exits_two(self):
        before = snapshot(self.target)
        result = self.pack(target="", cwd=self.target)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(snapshot(self.target), before)

    def test_a_missing_directory_exits_two(self):
        result = self.pack(target=os.path.join(self.base, "nope"))
        self.assertEqual(result.returncode, 2)
        self.assertFalse(os.path.exists(os.path.join(self.base, "nope")))

    def test_an_unknown_flag_exits_two(self):
        before = snapshot(self.target)
        result = self.pack("--bogus")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(snapshot(self.target), before)

    def test_a_subdirectory_packs_the_repo_root(self):
        os.makedirs(self.t("sub"))
        self.assertOk(self.pack(target=self.t("sub")))
        self.assertTrue(os.path.isfile(self.p("bin", "agent-start.sh")))
        self.assertFalse(os.path.exists(self.t("sub", ".claude")))


class TestFailsLoudly(PackCase):
    """A step that fails mid-way stops the pack with a non-zero exit, and the
    success footer (the one-sentence install) is never printed after it."""

    def test_a_failing_init_step_stops_the_pack(self):
        os.makedirs(self.t("AGENTS.md"))   # agent-init.sh cannot write its line
        result = self.pack()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(ONE_SENTENCE, result.stdout)
        self.assertIn("agent-init.sh", result.stdout + result.stderr)

    def test_a_failing_settings_merge_stops_the_pack(self):
        write_text(self.t(".claude", "settings.json"), '{"hooks": ["x"]}\n')
        result = self.pack()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(ONE_SENTENCE, result.stdout)
        self.assertIn("settings.json", result.stdout + result.stderr)


_ONE_SENTENCE = {}


class TestOneSentenceInstall(PackCase):
    """The acceptance test: a plain clone of this repo, one line, done."""

    def setUp(self):
        super().setUp()
        kept = _ONE_SENTENCE.get("run")
        if kept is not None:
            # the clone and the one-line install ran for real in the first test of
            # the process; this test gets the repo it left, and the same answer
            shutil.rmtree(self.target)
            shutil.copytree(os.path.join(kept["dir"], "target"), self.target, symlinks=True)
            self.result = subprocess.CompletedProcess(
                kept["args"], kept["code"],
                kept["stdout"].replace(_BASE_MARK, self.base),
                kept["stderr"].replace(_BASE_MARK, self.base))
            return
        self.stage = os.path.join(self.base, "stage")
        os.makedirs(self.stage)
        listed = subprocess.run(
            ["git", "-C", ROOT, "ls-files", "-co", "--exclude-standard"],
            check=True, capture_output=True, text=True).stdout.splitlines()
        for rel in listed:
            full = os.path.join(ROOT, rel)
            if not os.path.isfile(full) or "__pycache__" in rel:
                continue
            dest = os.path.join(self.stage, rel)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(full, dest)
        subprocess.run(["git", "init", "-q", self.stage], check=True,
                       capture_output=True)
        git(self.stage, "config", "user.email", "t@t.t")
        git(self.stage, "config", "user.name", "t")
        git(self.stage, "add", "-A")
        git(self.stage, "commit", "-q", "-m", "stage")
        ap = os.path.join(self.base, "ap")
        line = "git clone -q %s %s && %s/bin/agent-cloud-pack.sh ." % (
            self.stage, ap, ap)
        self.result = subprocess.run(["bash", "-c", line], cwd=self.target,
                                     env=self.env(), capture_output=True,
                                     text=True, input="", timeout=180)
        keep = tempfile.mkdtemp(prefix="cloud_pack_one_")
        atexit.register(shutil.rmtree, keep, True)
        try:
            shutil.copytree(self.target, os.path.join(keep, "target"), symlinks=True)
        except BaseException:
            shutil.rmtree(keep, True)    # a failed copy leaves no folder (machine-health rule 4)
            raise
        _ONE_SENTENCE["run"] = {
            "dir": keep, "args": self.result.args, "code": self.result.returncode,
            "stdout": self.result.stdout.replace(self.base, _BASE_MARK),
            "stderr": self.result.stderr.replace(self.base, _BASE_MARK)}

    def test_it_sets_the_repo_up(self):
        self.assertOk(self.result)
        self.assertTrue(os.access(self.p("bin", "agent-start.sh"), os.X_OK))
        self.assertTrue(os.path.isfile(self.p("PRINCIPLES.md")))
        self.assertTrue(os.path.isfile(
            self.t(".claude", "skills", "dispatch", "SKILL.md")))
        self.assertTrue(os.path.isfile(self.t(".claude", "agents", "worker.md")))
        self.assertFalse(os.path.exists(self.t("agent.conf")))
        self.assertIn(POINTER, read_text(self.t("CLAUDE.md")))
        cmds = session_start_commands(self.settings())
        self.assertEqual([c for c in cmds if "agent-start.sh" in c], [HOOK_CMD, RULES_CMD])

    def test_the_packed_hook_then_runs(self):
        self.assertOk(self.result)
        result = subprocess.run(
            ["bash", "-c", HOOK_CMD], cwd=self.base,
            env=self.env({"CLAUDE_PROJECT_DIR": self.target,
                          "AGENT_ROLE": "task-manager"}),
            input="", capture_output=True, text=True, timeout=90)
        out = self.assertOk(result)
        self.assertIn("PLUGIN: %s" % os.path.join(self.target, PACK), out)
        self.assertIn("QUIZ:", out)


class TestLinkedWorktree(PackCase):
    """--update run on a linked worktree writes only inside that worktree."""

    def setUp(self):
        super().setUp()
        self.assertOk(self.pack())
        git(self.target, "add", "-A")
        git(self.target, "commit", "-q", "-m", "packed")
        self.wt = os.path.join(self.base, "wt")
        git(self.target, "worktree", "add", "-q", "-b", "side", self.wt)

    def test_update_in_a_worktree_leaves_the_main_checkout_alone(self):
        before = snapshot(self.target)
        self.assertOk(self.pack("--update", target=self.wt, cwd=self.wt))
        self.assertEqual(snapshot(self.target), before)
        self.assertTrue(os.path.exists(os.path.join(self.wt, "AGENTS.md")))

    def test_update_from_the_main_cwd_with_a_worktree_target(self):
        before = snapshot(self.target)
        self.assertOk(self.pack("--update", target=self.wt, cwd=self.target))
        self.assertEqual(snapshot(self.target), before)

    def test_no_file_in_the_worktree_holds_an_absolute_path(self):
        self.assertOk(self.pack("--update", target=self.wt, cwd=self.wt))
        for rel in ("AGENTS.md", "CLAUDE.md", ".gitignore", "agent_repo.conf"):
            full = os.path.join(self.wt, rel)
            if os.path.exists(full):
                text = read_text(full)
                for bad in (self.base, "/Users/", "/private/"):
                    self.assertNotIn(bad, text, rel)


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


class TestCloudPackSettings(ScriptCase):
    script = "agent-cloud-pack.sh"

    def test_the_pack_holds_no_settings_file(self):
        text = read("bin", "agent-cloud-pack.sh")
        self.assertNotIn("agent.conf", text)
        self.assertNotIn("CLAUDE_PLUGIN_OPTION_", text)


class TestGuardHooks(PackCase):
    """pack-guard-hook: every agent-guard.sh entry of hooks/hooks.json is wired
    into the project settings at the packed path, so a packed repo writes
    agent_launches.jsonl and the merge gate finds the reviewer's launch."""

    GUARD = ".claude/auto-pipeline/bin/agent-guard.sh"
    CMD = OFF + 'bash "$CLAUDE_PROJECT_DIR"/' + GUARD

    def wanted(self):
        """[(event, matcher, timeout)] of the source hooks.json, never a hand copy."""
        with open(self.s("hooks", "hooks.json")) as fh:
            data = json.load(fh)
        return [(event, entry.get("matcher"), hook.get("timeout"))
                for event, entries in data["hooks"].items() for entry in entries
                for hook in entry.get("hooks", []) if "agent-guard.sh" in hook.get("command", "")]

    def have(self):
        return sorted(((event, entry.get("matcher"), hook.get("timeout"), hook["command"])
                       for event, entries in self.settings().get("hooks", {}).items()
                       for entry in entries for hook in entry.get("hooks", [])
                       if "agent-guard.sh" in hook.get("command", "")),
                      key=lambda t: (t[0], str(t[1])))

    def expected(self):
        return sorted(((e, m, t, self.CMD) for e, m, t in self.wanted()),
                      key=lambda t: (t[0], str(t[1])))

    def test_a_pack_wires_every_guard_entry(self):
        self.assertTrue(self.wanted())
        self.assertOk(self.pack())
        self.assertEqual(self.have(), self.expected())

    def test_update_adds_them_once_to_an_older_pack(self):
        self.assertOk(self.pack())
        data = self.settings()
        for event in list(data["hooks"]):
            data["hooks"][event] = [e for e in data["hooks"][event]
                                    if "agent-guard.sh" not in json.dumps(e)]
        write_text(self.t(".claude", "settings.json"), json.dumps(data, indent=2) + "\n")
        self.assertEqual(self.have(), [])
        self.assertOk(self.pack("--update"))
        self.assertEqual(self.have(), self.expected())
        self.assertOk(self.pack("--update"))
        self.assertEqual(self.have(), self.expected())

    def test_the_packed_guard_writes_the_launch_record(self):
        self.assertOk(self.pack())
        write_text(self.t("agent_todo.txt"),
                   "t | big | the t task | est 60m | level 4 | opened 2026-11-20 16:00 | by main"
                   " | started 2026-11-20 16:00 | stage workers since 2026-11-20 16:30\n")
        payload = {"session_id": "s1", "cwd": self.target, "permission_mode": "bypassPermissions",
                   "hook_event_name": "PreToolUse", "tool_name": "Agent", "tool_use_id": "toolu_01",
                   "tool_input": {"description": "t Review", "prompt": "brief",
                                  "subagent_type": "auto-pipeline:reviewer",
                                  "run_in_background": True}}
        result = self.packed("agent-guard.sh", env={"AGENT_ROLE": "task-manager",
                                                    "CLAUDE_PROJECT_DIR": self.target,
                                                    "CLAUDE_PID": str(os.getpid()),
                                                    "AGENT_FAKE_NOW": "2026-11-20 16:50"},
                             stdin=json.dumps(payload))
        self.assertEqual(result.returncode, 0, result.stderr)
        common = subprocess.run(["git", "-C", self.target, "rev-parse", "--path-format=absolute",
                                 "--git-common-dir"], capture_output=True, text=True,
                                check=True).stdout.strip()
        with open(os.path.join(common, "agent_launches.jsonl")) as fh:
            recs = [json.loads(l) for l in fh if l.strip()]
        self.assertEqual([(r["task"], r["type"]) for r in recs], [("t", "reviewer")])


class TestPackDual(PackCase):
    """pack-dual (owner, 2026-12-15): the laptop runs the plugin, cloud runs the pack, never both.
    Every packed hook command stands down only on proof that the plugin's own hooks run in the session
    (the marker its start writes for this claude pid); anything unproven runs the pack."""

    def go_live(self, pid=None):
        """What the plugin's own agent-start.sh writes at SessionStart for this claude pid."""
        write_text(os.path.join(self.common(), "agent_plugin_live_%d" % (pid or os.getpid())), "")


    def hook_commands(self):
        return [h["command"] for entries in self.settings()["hooks"].values()
                for e in entries for h in e.get("hooks", [])
                if ".claude/auto-pipeline/bin/" in h.get("command", "")]

    def common(self):
        return subprocess.run(["git", "-C", self.target, "rev-parse", "--path-format=absolute",
                               "--git-common-dir"], capture_output=True, text=True,
                              check=True).stdout.strip()

    def todo(self):
        write_text(self.t("agent_todo.txt"),
                   "t | big | the t task | est 60m | level 4 | opened 2026-11-20 16:00 | by main"
                   " | started 2026-11-20 16:00 | stage workers since 2026-11-20 16:30\n")

    def payload(self):
        return json.dumps({"session_id": "s1", "cwd": self.target, "permission_mode": "bypassPermissions",
                           "hook_event_name": "PreToolUse", "tool_name": "Agent", "tool_use_id": "toolu_01",
                           "tool_input": {"description": "t Review", "prompt": "brief",
                                          "subagent_type": "auto-pipeline:reviewer",
                                          "run_in_background": True}})

    def run_hook(self, cmd, extra=None):
        env = {"AGENT_ROLE": "task-manager", "CLAUDE_PROJECT_DIR": self.target,
               "CLAUDE_PID": str(os.getpid()), "AGENT_FAKE_NOW": "2026-11-20 16:50"}
        env.update(extra or {})
        return subprocess.run(["bash", "-c", cmd], cwd=self.target, env=self.env(env),
                              capture_output=True, text=True, input=self.payload(), timeout=90)

    def launches(self):
        path = os.path.join(self.common(), "agent_launches.jsonl")
        if not os.path.exists(path):
            return []
        with open(path) as fh:
            return [json.loads(l) for l in fh if l.strip()]

    def dead_pid(self):
        proc = subprocess.Popen(["true"])
        proc.wait()
        return proc.pid

    def guard_cmd(self):
        return [c for c in self.hook_commands() if "agent-guard.sh" in c][0]

    def runs_the_pack(self, extra=None):
        self.todo()
        self.assertEqual(self.run_hook(self.guard_cmd(), extra).returncode, 0)
        self.assertEqual([(r["task"], r["type"]) for r in self.launches()], [("t", "reviewer")])

    def test_a_with_the_plugin_live_every_packed_hook_stands_down(self):
        self.assertOk(self.pack())
        self.go_live()
        self.todo()
        cmds = self.hook_commands()
        self.assertGreaterEqual(len(cmds), 7)
        before = (_tree_key(self.target), _tree_key(self.common()))
        for cmd in cmds:
            with self.subTest(cmd=cmd):
                self.assertTrue(cmd.startswith(OFF), cmd)
                result = self.run_hook(cmd)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.assertEqual((_tree_key(self.target), _tree_key(self.common())), before)
        self.assertEqual(self.launches(), [])

    def test_a_the_plugins_own_start_writes_the_proof_that_stands_the_pack_down(self):
        self.assertOk(self.pack())
        self.todo()
        self.assertEqual(self.run_hook(self.guard_cmd()).returncode, 0)
        self.assertEqual(len(self.launches()), 1)          # no proof yet: the pack ran
        self.assertOk(self.run_start({"CLAUDE_PID": str(os.getpid())}))
        self.assertTrue(os.path.exists(os.path.join(self.common(), "agent_plugin_live_%d" % os.getpid())))
        self.assertEqual(self.run_hook(self.guard_cmd()).returncode, 0)
        self.assertEqual(len(self.launches()), 1)          # stood down: no second record

    def test_a_the_packed_start_never_writes_the_proof(self):
        self.assertOk(self.pack())
        self.assertOk(self.packed("agent-start.sh", env={"CLAUDE_PROJECT_DIR": self.target,
                                                         "CLAUDE_PID": str(os.getpid())}))
        self.assertFalse(os.path.exists(os.path.join(self.common(), "agent_plugin_live_%d" % os.getpid())))

    def test_b_with_no_plugin_the_packed_hooks_run_and_a_launch_is_recorded_once(self):
        self.assertOk(self.pack())
        self.runs_the_pack()

    def test_b_enabled_in_the_project_settings_but_not_loaded_runs_the_pack(self):
        self.assertOk(self.pack())
        data = self.settings()
        data["enabledPlugins"] = {"auto-pipeline@auto-pipeline": True}
        write_text(self.t(".claude", "settings.json"), json.dumps(data, indent=2) + "\n")
        self.runs_the_pack()

    def test_b_user_true_and_project_false_runs_the_pack(self):
        self.assertOk(self.pack())
        cfg = os.path.join(self.base, "cfg")
        write_text(os.path.join(cfg, "settings.json"),
                   json.dumps({"enabledPlugins": {"auto-pipeline@x": True}}))
        data = self.settings()
        data["enabledPlugins"] = {"auto-pipeline@x": False}
        write_text(self.t(".claude", "settings.json"), json.dumps(data) + "\n")
        self.runs_the_pack({"CLAUDE_CONFIG_DIR": cfg})

    def test_b_project_true_and_local_false_runs_the_pack(self):
        self.assertOk(self.pack())
        data = self.settings()
        data["enabledPlugins"] = {"auto-pipeline@x": True}
        write_text(self.t(".claude", "settings.json"), json.dumps(data) + "\n")
        write_text(self.t(".claude", "settings.local.json"),
                   json.dumps({"enabledPlugins": {"auto-pipeline@x": False}}))
        self.runs_the_pack()

    def test_b_a_matching_key_outside_enabled_plugins_runs_the_pack(self):
        self.assertOk(self.pack())
        data = self.settings()
        data["env"] = {"auto-pipeline@x": True}
        data["extraKnownMarketplaces"] = {"auto-pipeline@x": True}
        write_text(self.t(".claude", "settings.json"), json.dumps(data) + "\n")
        self.runs_the_pack()

    def test_b_a_stale_marker_of_a_dead_pid_runs_the_pack_and_is_cleaned(self):
        self.assertOk(self.pack())
        dead = self.dead_pid()
        self.go_live(dead)
        self.runs_the_pack({"CLAUDE_PID": str(dead)})
        self.assertFalse(os.path.exists(os.path.join(self.common(), "agent_plugin_live_%d" % dead)))

    def test_b_a_marker_of_another_live_session_runs_the_pack(self):
        self.assertOk(self.pack())
        self.go_live(os.getppid())
        self.runs_the_pack()

    def test_b_a_cloud_session_runs_the_pack_even_with_a_marker(self):
        self.assertOk(self.pack())
        self.go_live()
        self.runs_the_pack({"CLAUDE_CODE_REMOTE": "true"})

    def test_c_an_older_pack_shows_one_stale_pack_line(self):
        self.assertOk(self.pack())
        self.set_source_version("999.0.0")
        out = self.assertOk(self.run_start())
        lines = [l for l in out.splitlines() if l.startswith("STALE PACK")]
        self.assertEqual(len(lines), 1, out)
        self.assertIn("%s/bin/agent-cloud-pack.sh %s --update" % (self.src, self.target), lines[0])

    def test_c_equal_versions_or_a_newer_pack_show_no_line(self):
        self.assertOk(self.pack())
        self.assertNotIn("STALE PACK", self.assertOk(self.run_start()))
        self.set_source_version("0.0.1")
        self.assertNotIn("STALE PACK", self.assertOk(self.run_start()))

    def run_start(self, extra=None):
        return subprocess.run([self.s("bin", "agent-start.sh")], cwd=self.target,
                              env=self.env(dict({"CLAUDE_PROJECT_DIR": self.target}, **(extra or {}))),
                              capture_output=True, text=True, input="", timeout=120)

    def guard_entries(self):
        return sorted((event, e.get("matcher")) for event, entries in self.settings()["hooks"].items()
                      for e in entries if "agent-guard.sh" in json.dumps(e))

    def test_d_a_changed_matcher_leaves_no_twin_after_update(self):
        self.assertOk(self.pack())
        path = self.s("hooks", "hooks.json")
        text = read_text(path)
        new = '"Agent|Task|Bash|SendMessage|Write|Edit|NotebookEdit|Read|Grep"'   # relay-verify: the guard sees writes too
        self.assertIn(new, text)
        write_text(path, text.replace(new, '"Agent|Task|Bash"'))
        self.assertOk(self.pack("--update"))
        entries = self.guard_entries()
        self.assertIn(("PreToolUse", "Agent|Task|Bash"), entries)
        self.assertNotIn(("PreToolUse", "Agent|Task|Bash|SendMessage|Write|Edit|NotebookEdit|Read|Grep"), entries)
        self.assertEqual(len(entries), len(set(entries)))
        self.assertOk(self.pack("--update"))
        self.assertEqual(self.guard_entries(), entries)

    def test_d_the_users_own_hook_with_the_same_matcher_is_kept(self):
        self.assertOk(self.pack())
        path = self.s("hooks", "hooks.json")
        write_text(path, read_text(path).replace('"Agent|Task|Bash|SendMessage|Write|Edit|NotebookEdit|Read|Grep"', '"Agent|Task|Bash"'))
        self.assertOk(self.pack("--update"))
        self.assertIn({"matcher": "Bash", "hooks": [{"type": "command", "command": "echo pre"}]},
                      self.settings()["hooks"]["PreToolUse"])

    def test_a_users_own_hook_under_the_pack_bin_is_never_prefixed(self):
        self.assertOk(self.pack())
        mine = 'bash "$CLAUDE_PROJECT_DIR"/.claude/auto-pipeline/bin/my-own.sh'
        data = self.settings()
        data["hooks"]["Stop"] = [{"hooks": [{"type": "command", "command": mine}]}]
        write_text(self.t(".claude", "settings.json"), json.dumps(data, indent=2) + "\n")
        self.assertOk(self.pack("--update"))
        self.assertIn(mine, json.dumps(self.settings()["hooks"]["Stop"]).replace("\\\"", '"'))
        self.assertNotIn("agent-pack-off", json.dumps(self.settings()["hooks"]["Stop"]))

    def test_d_an_event_list_the_cleanup_emptied_is_dropped(self):
        self.assertOk(self.pack())
        data = self.settings()
        data["hooks"]["SubagentStop"] = [{"hooks": [{"type": "command", "command": OFF + 'bash "$CLAUDE_PROJECT_DIR"/' + TestGuardHooks.GUARD}]}]
        data["hooks"]["Notification"] = []
        write_text(self.t(".claude", "settings.json"), json.dumps(data, indent=2) + "\n")
        path = self.s("hooks", "hooks.json")
        hooks = json.loads(read_text(path))
        hooks["hooks"].pop("SubagentStop", None)
        write_text(path, json.dumps(hooks))
        self.assertOk(self.pack("--update"))
        self.assertNotIn("SubagentStop", self.settings()["hooks"])

    def test_update_puts_the_stand_down_on_an_older_pack_once(self):
        self.assertOk(self.pack())
        data = self.settings()
        for entries in data["hooks"].values():
            for e in entries:
                for h in e.get("hooks", []):
                    h["command"] = h["command"].replace(OFF, "")
        write_text(self.t(".claude", "settings.json"), json.dumps(data, indent=2) + "\n")
        self.assertOk(self.pack("--update"))
        self.assertOk(self.pack("--update"))
        for cmd in self.hook_commands():
            self.assertEqual(cmd.count("agent-pack-off.sh"), 1, cmd)
            self.assertTrue(cmd.startswith(OFF), cmd)
        self.assertIn("echo mine", session_start_commands(self.settings()))

    def test_the_header_and_the_rule_line_name_the_stand_down(self):
        head = subprocess.run([SCRIPT, "-h"], capture_output=True, text=True).stdout
        self.assertIn("agent-guard", head)
        self.assertIn("stands down", head)
        self.assertIn("stands down", read_text(os.path.join(ROOT, "rules", "setup.md")))


if __name__ == "__main__":
    unittest.main()
