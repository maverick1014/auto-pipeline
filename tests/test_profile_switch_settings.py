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
        self.assertEqual(agent_conf.warnings(self.env), [])
        put(self.new, {"full_run_machine": "mine"})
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

    def test_donor_is_never_written(self):
        path = put(self.old, {"full_run_machine": "m"})
        with open(path) as fh:
            before = fh.read()
        agent_conf.get("full_run_machine", self.env)
        agent_conf.warnings(self.env)
        with open(path) as fh:
            self.assertEqual(fh.read(), before)
        self.assertFalse(os.path.exists(os.path.join(self.new, "settings.json")))


if __name__ == "__main__":
    unittest.main()
