"""model-56: the 5.6 model picks and defaults, and the one-time upgrade of old plugin-shipped values.

Owner 2026-12-22: "for the opus now have 5.6 and sonnet also have 5.6 ... if its original setting is default setting
also help them update it". A stored value that is exactly an old plugin pick or default moves to the same effort on
the 5.6 model; a custom value is never touched; the decider floor stays Opus 5.5 or above.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin")
if BIN not in sys.path:
    sys.path.insert(0, BIN)

import agent_conf  # noqa: E402
import agent_model  # noqa: E402

PID = "auto-pipeline@auto-pipeline"


class Profile:
    def __init__(self):
        self.base = tempfile.mkdtemp(prefix="model_upgrade_")
        self.cfg = os.path.join(self.base, "cfg")
        os.makedirs(self.cfg)
        self.path = os.path.join(self.cfg, "settings.json")

    def close(self):
        shutil.rmtree(self.base, True)

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith("CLAUDE_PLUGIN_OPTION_") and k != "CLAUDE_CONFIG_DIR"}
        env["CLAUDE_CONFIG_DIR"] = self.cfg
        env["HOME"] = self.base
        env.update(extra)
        return env

    def store(self, options):
        data = {"model": "opus[1m]", "theme": "dark",
                "pluginConfigs": {"other@x": {"options": {"keep": "me"}}, PID: {"options": options}}}
        with open(self.path, "w") as fh:
            json.dump(data, fh)

    def data(self):
        with open(self.path) as fh:
            return json.load(fh)

    def options(self):
        return self.data()["pluginConfigs"][PID]["options"]

    def cli(self, *args, **extra):
        return subprocess.run([sys.executable, os.path.join(BIN, "agent_conf.py")] + list(args),
                              env=self.env(**extra), capture_output=True, text=True)


class TestModelUpgrade(unittest.TestCase):
    def setUp(self):
        self.p = Profile()
        self.addCleanup(self.p.close)

    def test_new_defaults_and_picks(self):
        self.assertEqual(agent_conf.MANAGER_PICKS, ["opus-5.6:high", "opus-5.6:xhigh"])
        self.assertEqual(agent_conf.HELPER_PICKS,
                         ["sonnet-5.6:medium", "sonnet-5.6:low", "sonnet-5.6:high", "opus-5.6:medium"])
        for key in ("main_manager", "task_manager", "reviewer_model"):
            self.assertEqual(agent_conf.BY_KEY[key]["default"], "opus-5.6:high", key)
        self.assertEqual(agent_conf.BY_KEY["helper_model"]["default"], "sonnet-5.6:medium")

    def test_nothing_stored_gives_the_new_default(self):
        r = self.p.cli("get", "main_manager")
        self.assertEqual(r.stdout, "opus-5.6:high\n")
        self.assertEqual(self.p.cli("get", "worker").stdout, "sonnet-5.6:medium\n")

    def test_old_pick_is_upgraded_with_one_line(self):
        self.p.store({"main_manager": "opus-5.5:xhigh", "language": "zh"})
        r = self.p.cli("upgrade-models")
        self.assertEqual(r.stdout, "SETTINGS: main_manager opus-5.5:xhigh -> opus-5.6:xhigh (old plugin default, upgraded)\n")
        self.assertEqual(self.p.options(), {"main_manager": "opus-5.6:xhigh", "language": "zh"})

    def test_helper_sonnet_is_upgraded(self):
        self.p.store({"helper_model": "sonnet-5:medium"})
        r = self.p.cli("upgrade-models")
        self.assertIn("helper_model sonnet-5:medium -> sonnet-5.6:medium (old plugin default, upgraded)", r.stdout)
        self.assertEqual(self.p.options()["helper_model"], "sonnet-5.6:medium")

    def test_every_old_value_maps_to_the_same_effort(self):
        for old, new in agent_conf.MODEL_UPGRADES.items():
            self.assertEqual(old.split(":")[1], new.split(":")[1])
            self.assertTrue(new.startswith(("opus-5.6:", "sonnet-5.6:")))
        self.assertEqual(sorted(agent_conf.MODEL_UPGRADES), sorted(
            ["opus-5.5:high", "opus-5.5:xhigh", "opus-5.5:medium", "sonnet-5:low", "sonnet-5:medium", "sonnet-5:high"]))

    def test_custom_values_are_never_touched(self):
        opts = {"main_manager": "fable-5.1:xhigh", "task_manager": "opus:max", "reviewer_model": "opus-5.5[1m]:xhigh",
                "helper_model": "sonnet-5.5:high", "worker": "opus-5.5[1m]:xhigh"}
        self.p.store(opts)
        before = open(self.p.path).read()
        r = self.p.cli("upgrade-models")
        self.assertEqual((r.stdout, r.returncode), ("", 0))
        self.assertEqual(open(self.p.path).read(), before)

    def test_sonnet_in_a_deciding_key_is_not_an_old_pick(self):
        self.p.store({"task_manager": "sonnet-5:high"})   # below the floor, never a plugin pick for this key
        before = open(self.p.path).read()
        self.assertEqual(self.p.cli("upgrade-models").stdout, "")
        self.assertEqual(open(self.p.path).read(), before)
        self.assertEqual(self.p.cli("get", "task_manager").stdout, "opus-5.6:high\n")

    def test_symlinked_settings_json_keeps_the_link(self):
        real = os.path.join(self.p.base, "real-settings.json")
        self.p.store({"main_manager": "opus-5.5:xhigh"})
        os.rename(self.p.path, real)
        os.symlink(real, self.p.path)
        r = self.p.cli("upgrade-models")
        self.assertIn("main_manager opus-5.5:xhigh -> opus-5.6:xhigh", r.stdout)
        self.assertTrue(os.path.islink(self.p.path))
        with open(real) as fh:
            self.assertEqual(json.load(fh)["pluginConfigs"][PID]["options"]["main_manager"], "opus-5.6:xhigh")

    def test_unwritable_content_never_raises_and_leaves_no_tmp(self):
        with open(self.p.path, "w") as fh:   # valid JSON with a lone surrogate: json.dump(ensure_ascii=False) cannot encode it
            fh.write('{"x": "\\ud800", "pluginConfigs": {"%s": {"options": {"main_manager": "opus-5.5:high"}}}}' % PID)
        before = open(self.p.path).read()
        lines = agent_conf.upgrade_models(self.p.env())
        self.assertEqual(len(lines), 1)
        self.assertIn("cannot be written", lines[0])
        self.assertEqual(open(self.p.path).read(), before)
        self.assertEqual(os.listdir(self.p.cfg), ["settings.json"])

    def test_second_run_changes_nothing(self):
        self.p.store({"main_manager": "opus-5.5:high", "task_manager": "opus-5.5:medium"})
        self.assertEqual(len(self.p.cli("upgrade-models").stdout.splitlines()), 2)
        after = open(self.p.path).read()
        r = self.p.cli("upgrade-models")
        self.assertEqual(r.stdout, "")
        self.assertEqual(open(self.p.path).read(), after)

    def test_other_content_is_kept(self):
        self.p.store({"reviewer_model": "opus-5.5:high", "max_sessions": 3})
        self.p.cli("upgrade-models")
        d = self.p.data()
        self.assertEqual((d["model"], d["theme"]), ("opus[1m]", "dark"))
        self.assertEqual(d["pluginConfigs"]["other@x"], {"options": {"keep": "me"}})
        self.assertEqual(d["pluginConfigs"][PID]["options"], {"reviewer_model": "opus-5.6:high", "max_sessions": 3})
        self.assertEqual([n for n in os.listdir(self.p.cfg) if n != "settings.json"], [])   # no temp file left

    def test_nothing_to_do_cases_are_silent(self):
        r = self.p.cli("upgrade-models")                      # no settings.json
        self.assertEqual((r.stdout, r.returncode), ("", 0))
        with open(self.p.path, "w") as fh:
            json.dump({"model": "x"}, fh)                     # no pluginConfigs entry
        self.assertEqual(self.p.cli("upgrade-models").stdout, "")

    def test_unreadable_json_gives_the_one_problem_line(self):
        with open(self.p.path, "w") as fh:
            fh.write("{ not json")
        r = self.p.cli("upgrade-models")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(len(r.stdout.splitlines()), 1)
        self.assertIn("cannot be read as JSON", r.stdout)
        self.assertEqual(open(self.p.path).read(), "{ not json")

    def test_session_start_runs_the_upgrade_once(self):
        self.p.store({"main_manager": "opus-5.5:high"})
        argv = [sys.executable, os.path.join(BIN, "agent_update.py"), "start", self.p.base,
                os.path.join(self.p.base, "st"), ROOT, "main_manager", "1", "", "language"]
        out = [subprocess.run(argv, env=self.p.env(), capture_output=True, text=True).stdout for _ in range(2)]
        line = "SETTINGS: main_manager opus-5.5:high -> opus-5.6:high (old plugin default, upgraded)\n"
        self.assertIn("@@AP:migrate@@\n" + line + "@@AP:set@@", out[0])
        self.assertNotIn("old plugin default", out[1])
        self.assertEqual(self.p.options(), {"main_manager": "opus-5.6:high"})

    def test_env_old_value_reads_as_new(self):
        r = self.p.cli("get", "task_manager", CLAUDE_PLUGIN_OPTION_TASK_MANAGER="opus-5.5:high")
        self.assertEqual(r.stdout, "opus-5.6:high\n")

    def test_stored_old_value_reads_as_new_before_the_upgrade_runs(self):
        self.p.store({"helper_model": "sonnet-5:high"})
        self.assertEqual(agent_conf.get("worker", self.p.env()), "sonnet-5.6:high")

    def test_root_old_value_reads_as_new_and_the_root_file_stays(self):
        mine = os.path.join(self.p.base, "claude-profiles", "aaaaaaaa", "home")
        dot = os.path.join(self.p.base, ".claude")
        for d in (mine, dot):
            os.makedirs(d)
        path = os.path.join(dot, "settings.json")
        with open(path, "w") as fh:
            json.dump({"pluginConfigs": {PID: {"options": {"main_manager": "opus-5.5:xhigh"}}}}, fh)
        with open(path) as fh:
            before = fh.read()
        env = self.p.env(CLAUDE_CONFIG_DIR=mine)
        self.assertEqual(agent_conf.get("main_manager", env), "opus-5.6:xhigh")
        with open(path) as fh:
            self.assertEqual(fh.read(), before)

    def test_floor_opus_56_passes_sonnet_56_fails(self):
        for model in ("opus-5.6", "claude-opus-5-6", "opus-5.6[1m]"):
            self.assertFalse(agent_model.below_floor(model), model)
        for model in ("sonnet-5.6", "claude-sonnet-5-6"):
            self.assertTrue(agent_model.below_floor(model), model)
        self.assertIsNone(agent_conf.validate_value("task_manager", "opus-5.6:high"))
        self.assertEqual(agent_conf.validate_value("task_manager", "sonnet-5.6:high"), agent_conf.FLOOR_MESSAGE)
        self.assertIn("Opus 5.5 or above", agent_conf.FLOOR_MESSAGE)

    def test_plugin_json_matches_settings(self):
        with open(os.path.join(ROOT, ".claude-plugin", "plugin.json")) as fh:
            self.assertEqual(json.load(fh)["userConfig"], agent_conf.user_config())

    def test_no_old_default_is_left_in_the_shipped_files(self):
        for rel in ("bin/agent-manager-open.sh", "bin/agent-resume.sh", "agents/reviewer.md",
                    "guide/agent-flow.html", "guide/agent-relations.html"):
            with open(os.path.join(ROOT, rel)) as fh:
                text = fh.read()
            self.assertNotIn("opus-5.5:high", text, rel)
            self.assertNotIn("Opus 5.5 high", text, rel)
            self.assertNotIn("Sonnet 5 medium", text, rel)


if __name__ == "__main__":
    unittest.main()
