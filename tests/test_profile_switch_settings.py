"""Personal settings follow an Orca profile switch (profile-switch-settings).

A new empty profile with an old sibling profile (or ~/.claude) that holds auto-pipeline personal settings:
the value is read from the old one, read only, with the source "profile <id8>" and one SETTINGS line.
Temp HOME and temp profile dirs only; never a real settings file.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin")
if BIN not in sys.path:
    sys.path.insert(0, BIN)

import agent_conf  # noqa: E402

PID = "auto-pipeline@auto-pipeline"
OLD = "aaaa1111-old-profile"
NEW = "bbbb2222-new-profile"


def put(home, options, age=0):
    os.makedirs(home, exist_ok=True)
    path = os.path.join(home, "settings.json")
    with open(path, "w") as fh:
        json.dump({"pluginConfigs": {PID: {"options": options}}}, fh)
    t = time.time() - age
    os.utime(path, (t, t))
    return path


class TestProfileSwitch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.home = os.path.join(self.tmp, "home")
        self.root = os.path.join(self.home, "Library", "Application Support", "orca", "claude-profiles")
        self.old = os.path.join(self.root, OLD, "home")
        self.new = os.path.join(self.root, NEW, "home")
        os.makedirs(self.new)
        self.env = {"HOME": self.home, "CLAUDE_CONFIG_DIR": self.new}

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_empty_new_profile_takes_the_old_value_with_its_source(self):
        put(self.old, {"full_run_machine": "maverick-pc2"})
        self.assertEqual(agent_conf.get("full_run_machine", self.env), "maverick-pc2")
        self.assertEqual(agent_conf.source("full_run_machine", self.env), "profile aaaa1111")
        lines = agent_conf.warnings(self.env)
        self.assertEqual(len(lines), 1)
        self.assertIn("personal settings carried from aaaa1111 (set them in /plugin Configure to keep them here): "
                      "full_run_machine", lines[0])

    def test_script_get_shows_the_source(self):
        put(self.old, {"full_run_machine": "maverick-pc2"})
        env = dict(os.environ, **self.env)
        env.pop("CLAUDE_PLUGIN_OPTION_FULL_RUN_MACHINE", None)
        out = subprocess.run([os.path.join(BIN, "agent-settings.sh"), "get", "full_run_machine"],
                             capture_output=True, text=True, env=env).stdout.strip()
        self.assertEqual(out, "maverick-pc2 (from profile aaaa1111)")

    def test_both_empty_default_and_no_line(self):
        self.assertEqual(agent_conf.source("full_run_machine", self.env), "default")
        self.assertEqual(agent_conf.get("full_run_machine", self.env), "")
        self.assertEqual(agent_conf.warnings(self.env), [])

    def test_current_profile_set_wins_and_no_line(self):
        put(self.old, {"full_run_machine": "maverick-pc2"})
        put(self.new, {"language": "zh"})
        self.assertEqual(agent_conf.source("full_run_machine", self.env), "default")
        self.assertEqual(agent_conf.get("language", self.env), "zh")
        lines = agent_conf.warnings(self.env)   # no carry line; the key it lacks is named as dropped, never silently
        self.assertEqual(len(lines), 1)
        self.assertNotIn("personal settings carried from", lines[0])
        self.assertIn("full_run_machine", lines[0])
        put(self.new, {"full_run_machine": "mine"})
        self.assertEqual(agent_conf.warnings(self.env), [])
        self.assertEqual(agent_conf.get("full_run_machine", self.env), "mine")
        self.assertEqual(agent_conf.source("full_run_machine", self.env), "Configure")

    def test_no_secret_key_is_carried(self):
        put(self.old, {"full_run_machine": "m", "api_token": "sekret", "github_secret": "x", "unknown_key": "y"})
        lines = agent_conf.warnings(self.env)
        self.assertEqual(len(lines), 1)
        for bad in ("api_token", "github_secret", "unknown_key", "sekret"):
            self.assertNotIn(bad, lines[0])
        self.assertEqual(agent_conf._carry_keys({"api_token": 1, "full_run_machine": 1, "my_password": 1}),
                         ["full_run_machine"])

    def test_newest_profile_wins_and_claude_dir_is_the_last_source(self):
        put(self.old, {"full_run_machine": "old"}, age=1000)
        put(os.path.join(self.root, "cccc3333-x", "home"), {"full_run_machine": "newer"}, age=10)
        self.assertEqual(agent_conf.get("full_run_machine", self.env), "newer")
        self.assertEqual(agent_conf.source("full_run_machine", self.env), "profile cccc3333")
        shutil.rmtree(os.path.join(self.root, OLD))
        shutil.rmtree(os.path.join(self.root, "cccc3333-x"))
        put(os.path.join(self.home, ".claude"), {"full_run_machine": "dot"})
        self.assertEqual(agent_conf.source("full_run_machine", self.env), "profile ~/.claude")

    def test_a_config_dir_outside_the_orca_profiles_reads_nothing_else(self):
        put(self.old, {"full_run_machine": "m"})
        put(os.path.join(self.home, ".claude"), {"full_run_machine": "dot"})
        env = {"HOME": self.home, "CLAUDE_CONFIG_DIR": os.path.join(self.tmp, "plain")}
        self.assertEqual(agent_conf.source("full_run_machine", env), "default")
        self.assertEqual(agent_conf.warnings(env), [])

    def test_approval_and_guard_settings_are_never_carried_and_named(self):
        put(self.old, {"full_run_machine": "m", "leader_transcript_folder": "/x", "todo_before_agent": False})
        self.assertEqual(agent_conf.source("leader_transcript_folder", self.env), "default")
        self.assertEqual(agent_conf.source("todo_before_agent", self.env), "default")
        self.assertTrue(agent_conf.get("todo_before_agent", self.env))
        lines = agent_conf.warnings(self.env)
        self.assertEqual(len(lines), 2)
        self.assertIn("carried from aaaa1111 (set them in /plugin Configure to keep them here): full_run_machine", lines[0])
        self.assertNotIn("leader", lines[0])
        self.assertEqual(lines[1], "SETTINGS: not carried from aaaa1111: set in Configure: "
                                   "leader_transcript_folder, todo_before_agent")

    def test_only_no_carry_keys_in_the_donor_still_names_them(self):
        put(self.old, {"leader_transcript_folder": "/x"})
        lines = agent_conf.warnings(self.env)
        self.assertEqual(lines, ["SETTINGS: not carried from aaaa1111: set in Configure: leader_transcript_folder"])

    def test_private_names_is_never_carried_and_is_named(self):
        put(self.old, {"private_names": "fake-name-one"})
        self.assertEqual(agent_conf.get("private_names", self.env), "")
        self.assertEqual(agent_conf.source("private_names", self.env), "default")
        self.assertEqual(agent_conf.warnings(self.env),
                         ["SETTINGS: not carried from aaaa1111: set in Configure: private_names"])
        self.assertNotIn("fake-name-one", "".join(agent_conf.warnings(self.env)))

    def test_private_names_is_named_as_dropped_when_this_profile_has_settings(self):
        put(self.old, {"private_names": "fake-name-one"})
        put(self.new, {"language": "zh"})
        lines = agent_conf.warnings(self.env)
        self.assertEqual(lines, ["SETTINGS: not carried from aaaa1111 (this profile has its own settings): "
                                 "set in Configure: private_names"])

    def test_keys_the_current_profile_lacks_are_named_as_dropped(self):
        put(self.old, {"language": "zh", "test_run_never_remote": "repo-a", "todo_before_agent": False})
        put(self.new, {"language": "ms"})
        lines = agent_conf.warnings(self.env)
        self.assertEqual(len(lines), 1)
        self.assertIn("not carried from aaaa1111", lines[0])
        self.assertIn("todo_before_agent, test_run_never_remote", lines[0])
        self.assertNotIn("language", lines[0])
        self.assertEqual(agent_conf.get("test_run_never_remote", self.env), "")
        self.assertEqual(agent_conf.get("language", self.env), "ms")

    def test_a_bad_donor_value_gives_the_default_and_is_not_named_carried(self):
        put(self.old, {"max_usage_percent": 999, "full_run_machine": "m"})
        self.assertEqual(agent_conf.source("max_usage_percent", self.env), "default")
        lines = agent_conf.warnings(self.env)
        self.assertEqual(len(lines), 1)
        self.assertNotIn("max_usage_percent", lines[0])

    def test_env_default_never_beats_a_donor_value_but_a_real_env_value_does(self):
        put(self.old, {"language": "zh"})
        self.env["CLAUDE_PLUGIN_OPTION_LANGUAGE"] = "en"   # the declared default, exported for a key never set
        self.assertEqual(agent_conf.get("language", self.env), "zh")
        self.assertEqual(agent_conf.source("language", self.env), "profile aaaa1111")
        self.env["CLAUDE_PLUGIN_OPTION_LANGUAGE"] = "ms"
        self.assertEqual(agent_conf.get("language", self.env), "ms")
        self.assertEqual(agent_conf.source("language", self.env), "env")

    def test_env_default_still_counts_when_there_is_no_donor(self):
        self.env["CLAUDE_PLUGIN_OPTION_LANGUAGE"] = "en"
        self.assertEqual(agent_conf.source("language", self.env), "env")

    def test_donor_is_never_written(self):
        path = put(self.old, {"full_run_machine": "m"})
        with open(path) as fh:
            before = fh.read()
        agent_conf.get("full_run_machine", self.env)
        agent_conf.warnings(self.env)
        with open(path) as fh:
            self.assertEqual(fh.read(), before)
        self.assertFalse(os.path.exists(os.path.join(self.new, "settings.json")))


    def test_dropped_line_skips_default_and_bad_values(self):
        put(self.old, {"language": "zh", "max_usage_percent": 999, "todo_before_agent": True,
                       "test_run_never_remote": "repo-a"})
        put(self.new, {"full_run_machine": "m"})
        lines = agent_conf.warnings(self.env)
        self.assertEqual(len(lines), 1)
        self.assertIn("language", lines[0])
        self.assertIn("test_run_never_remote", lines[0])
        self.assertNotIn("max_usage_percent", lines[0])
        self.assertNotIn("todo_before_agent", lines[0])

    def test_team_settings_are_never_carried(self):
        for key in ("task_take", "task_files", "data_branch"):
            self.assertIn(key, agent_conf.NO_CARRY)
        put(self.old, {"task_take": "anyone", "full_run_machine": "m"})
        self.assertEqual(agent_conf.source("task_take", self.env), "default")
        lines = agent_conf.warnings(self.env)
        self.assertEqual(lines[1], "SETTINGS: not carried from aaaa1111: set in Configure: task_take")


if __name__ == "__main__":
    unittest.main()
