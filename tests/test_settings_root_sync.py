"""settings-root-sync: ~/.claude is the one shared root of the auto-pipeline settings.

Read order: root, else this profile's Configure, else env, else default; a profile value changed since the last sync
wins and is copied to the root at the session start. A key a profile lacks (a wipe) is read from the root and never
deleted or synced back as removed. Temp HOME and temp profile dirs only; never a real settings file.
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

PID = "auto-pipeline@auto-pipeline"
A = "aaaa1111-profile-a"
B = "bbbb2222-profile-b"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="root_sync_")
        self.home = os.path.join(self.tmp, "home")
        self.dot = os.path.join(self.home, ".claude")
        self.profiles = os.path.join(self.home, "Library", "Application Support", "orca", "claude-profiles")
        os.makedirs(self.dot)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def pdir(self, name):
        d = os.path.join(self.profiles, name, "home")
        os.makedirs(d, exist_ok=True)
        return d

    def env(self, name=A):
        return {"HOME": self.home, "CLAUDE_CONFIG_DIR": self.pdir(name), "PATH": os.environ.get("PATH", "")}

    def put(self, d, options, extra=None):
        data = dict(extra or {})
        data["pluginConfigs"] = dict(data.get("pluginConfigs") or {})
        data["pluginConfigs"][PID] = {"options": options}
        path = os.path.join(d, "settings.json")
        with open(path, "w") as fh:
            json.dump(data, fh)
        return path

    def load(self, d):
        with open(os.path.join(d, "settings.json")) as fh:
            return json.load(fh)

    def root_options(self):
        return self.load(self.dot)["pluginConfigs"][PID]["options"]


class TestRootRead(Base):
    def test_root_value_is_read_in_a_profile_with_no_options(self):
        self.put(self.dot, {"full_run_machine": "build-pc", "language": "zh"})
        env = self.env()
        self.assertEqual(agent_conf.get("full_run_machine", env), "build-pc")
        self.assertEqual(agent_conf.source("full_run_machine", env), "~/.claude")
        self.assertEqual(agent_conf.get("language", env), "zh")

    def test_root_beats_the_profile_value_when_the_profile_did_not_change_it(self):
        self.put(self.dot, {"language": "zh"})
        self.put(self.pdir(A), {"language": "ms"})
        env = self.env()
        agent_conf.sync_root(env)                      # first pass: root has it, differs, no stamp: root wins, stamp set
        self.assertEqual(agent_conf.get("language", env), "zh")
        self.assertEqual(self.root_options()["language"], "zh")

    def test_profile_value_is_used_when_the_root_lacks_the_key(self):
        self.put(self.dot, {"language": "zh"})
        self.put(self.pdir(A), {"full_run_machine": "mine"})
        self.assertEqual(agent_conf.get("full_run_machine", self.env()), "mine")
        self.assertEqual(agent_conf.source("full_run_machine", self.env()), "Configure")

    def test_a_bad_root_value_falls_back_to_the_profile_then_default(self):
        self.put(self.dot, {"max_usage_percent": 999})
        self.assertEqual(agent_conf.source("max_usage_percent", self.env()), "default")
        self.put(self.pdir(A), {"max_usage_percent": 70})
        self.assertEqual(agent_conf.get("max_usage_percent", self.env()), 70)

    def test_root_beats_the_env_and_the_env_beats_the_default(self):
        self.put(self.dot, {"language": "zh"})
        env = self.env()
        env["CLAUDE_PLUGIN_OPTION_LANGUAGE"] = "ms"
        self.assertEqual(agent_conf.get("language", env), "zh")
        self.assertEqual(agent_conf.get("full_run_machine", dict(env, CLAUDE_PLUGIN_OPTION_FULL_RUN_MACHINE="pc")), "pc")
        self.assertEqual(agent_conf.source("full_run_machine", dict(env, CLAUDE_PLUGIN_OPTION_FULL_RUN_MACHINE="pc")), "env")

    def test_secret_like_and_local_only_keys_are_never_read_from_the_root(self):
        self.put(self.dot, {"api_token": "sekret", "private_names": "fake-name", "leader_transcript_folder": "/x",
                            "language": "zh"})
        env = self.env()
        self.assertEqual(agent_conf.get("private_names", env), "")
        self.assertEqual(agent_conf.get("leader_transcript_folder", env), "")
        self.assertEqual(agent_conf.get("language", env), "zh")
        self.assertNotIn("sekret", "".join(agent_conf.warnings(env)))

    def test_the_old_donor_sibling_profile_is_not_read_any_more(self):
        self.put(self.pdir(B), {"full_run_machine": "other-profile"})
        self.assertEqual(agent_conf.source("full_run_machine", self.env()), "default")
        self.assertEqual(agent_conf.warnings(self.env()), [])
        self.assertFalse(hasattr(agent_conf, "_donor"))

    def test_terminal_without_a_config_dir_is_the_root_itself(self):
        self.put(self.dot, {"language": "zh"})
        env = {"HOME": self.home, "PATH": os.environ.get("PATH", "")}
        self.assertEqual(agent_conf.get("language", env), "zh")
        self.assertEqual(agent_conf.source("language", env), "Configure")
        self.assertEqual(agent_conf.sync_root(env), [])
        self.assertEqual(sorted(os.listdir(self.dot)), ["settings.json"])
        env["CLAUDE_CONFIG_DIR"] = self.dot            # the same dir spelled out
        self.assertEqual(agent_conf.sync_root(env), [])


class TestSync(Base):
    def test_a_profile_configure_change_is_synced_to_root_and_seen_by_a_second_profile(self):
        self.put(self.dot, {"language": "zh"})
        a = self.put(self.pdir(A), {"language": "zh"})
        self.assertEqual(agent_conf.sync_root(self.env(A)), [])        # in step: stamp only
        self.put(self.pdir(A), {"language": "ms", "main_manager": "opus-5.6:xhigh"})
        lines = agent_conf.sync_root(self.env(A))
        self.assertEqual(sorted(lines), ["SETTINGS: synced language from profile aaaa1111 to ~/.claude",
                                         "SETTINGS: synced main_manager from profile aaaa1111 to ~/.claude"])
        self.assertEqual(self.root_options(), {"language": "ms", "main_manager": "opus-5.6:xhigh"})
        self.put(self.pdir(B), {})
        self.assertEqual(agent_conf.get("language", self.env(B)), "ms")
        self.assertEqual(agent_conf.get("main_manager", self.env(B)), "opus-5.6:xhigh")
        self.assertEqual(agent_conf.sync_root(self.env(A)), [])        # nothing more to say the second time
        self.assertTrue(os.path.exists(a))

    def test_a_pending_profile_change_wins_the_read_before_the_sync(self):
        self.put(self.dot, {"language": "zh"})
        self.put(self.pdir(A), {"language": "zh"})
        agent_conf.sync_root(self.env(A))
        self.put(self.pdir(A), {"language": "ms"})
        self.assertEqual(agent_conf.get("language", self.env(A)), "ms")
        self.assertEqual(agent_conf.source("language", self.env(A)), "Configure")
        self.assertEqual(self.root_options()["language"], "zh")        # a read never writes

    def test_a_key_only_in_the_profile_is_seeded_into_the_root(self):
        self.put(self.dot, {"language": "zh"})
        self.put(self.pdir(A), {"language": "zh", "task_take": "anyone"})
        lines = agent_conf.sync_root(self.env(A))
        self.assertEqual(lines, ["SETTINGS: synced task_take from profile aaaa1111 to ~/.claude"])
        self.assertEqual(self.root_options(), {"language": "zh", "task_take": "anyone"})

    def test_a_stale_profile_value_does_not_overwrite_a_newer_root_value(self):
        self.put(self.dot, {"language": "zh"})
        self.put(self.pdir(A), {"language": "zh"})
        self.put(self.pdir(B), {"language": "zh"})
        agent_conf.sync_root(self.env(A))
        agent_conf.sync_root(self.env(B))
        self.put(self.pdir(B), {"language": "ms"})                     # B changes it
        agent_conf.sync_root(self.env(B))
        self.assertEqual(self.root_options()["language"], "ms")
        self.assertEqual(agent_conf.sync_root(self.env(A)), [])        # A still holds the old zh: stale, not newer
        self.assertEqual(self.root_options()["language"], "ms")
        self.assertEqual(agent_conf.get("language", self.env(A)), "ms")

    def test_no_stamp_and_a_different_root_value_never_overwrites_the_root(self):
        self.put(self.dot, {"language": "zh"})
        self.put(self.pdir(A), {"language": "ms"})
        self.assertEqual(agent_conf.sync_root(self.env(A)), [])
        self.assertEqual(self.root_options()["language"], "zh")

    def test_missing_profile_keys_are_read_from_root_and_never_deleted(self):
        full = {"language": "zh", "main_manager": "opus-5.6:xhigh", "task_take": "anyone",
                "todo_before_agent": False, "full_run_machine": "pc2"}
        self.put(self.dot, dict(full))
        self.put(self.pdir(A), dict(full))
        agent_conf.sync_root(self.env(A))
        self.put(self.pdir(A), {"language": "zh"})                     # the wipe
        env = self.env(A)
        self.assertEqual(agent_conf.sync_root(env), [])
        self.assertEqual(self.root_options(), full)                    # root keeps every key
        self.assertEqual(agent_conf.get("todo_before_agent", env), False)
        self.assertEqual(agent_conf.get("full_run_machine", env), "pc2")
        self.assertEqual(agent_conf.get("task_take", env), "anyone")
        self.assertEqual(agent_conf.get("main_manager", env), "opus-5.6:xhigh")
        self.assertEqual(self.load(self.pdir(A))["pluginConfigs"][PID]["options"], {"language": "zh"})   # profile untouched

    def test_non_plugin_keys_of_both_files_are_untouched(self):
        extra = {"model": "opus[1m]", "theme": "dark", "pluginConfigs": {"other@x": {"options": {"keep": "me"}}}}
        self.put(self.dot, {"language": "zh"}, extra={"model": "opus[1m]", "theme": "dark",
                                                      "permissions": {"allow": ["Bash(ls)"]},
                                                      "pluginConfigs": {"other@x": {"options": {"keep": "me"}}}})
        self.put(self.pdir(A), {"language": "zh"}, extra=extra)
        agent_conf.sync_root(self.env(A))
        self.put(self.pdir(A), {"language": "ms"}, extra=extra)
        before_profile = open(os.path.join(self.pdir(A), "settings.json")).read()
        agent_conf.sync_root(self.env(A))
        root = self.load(self.dot)
        self.assertEqual(root["model"], "opus[1m]")
        self.assertEqual(root["theme"], "dark")
        self.assertEqual(root["permissions"], {"allow": ["Bash(ls)"]})
        self.assertEqual(root["pluginConfigs"]["other@x"], {"options": {"keep": "me"}})
        self.assertEqual(root["pluginConfigs"][PID]["options"], {"language": "ms"})
        self.assertEqual(open(os.path.join(self.pdir(A), "settings.json")).read(), before_profile)   # profile never written

    def test_secret_and_local_only_keys_are_never_synced(self):
        self.put(self.dot, {"language": "zh"})
        self.put(self.pdir(A), {"language": "zh", "private_names": "fake-name", "leader_transcript_folder": "/x",
                                "api_token": "sekret", "not_a_setting": 1})
        self.assertEqual(agent_conf.sync_root(self.env(A)), [])
        self.assertEqual(self.root_options(), {"language": "zh"})

    def test_an_invalid_profile_value_is_not_synced(self):
        self.put(self.dot, {"language": "zh"})
        self.put(self.pdir(A), {"language": "zh"})
        agent_conf.sync_root(self.env(A))
        self.put(self.pdir(A), {"language": "zh", "max_usage_percent": 999})
        self.assertEqual(agent_conf.sync_root(self.env(A)), [])
        self.assertNotIn("max_usage_percent", self.root_options())

    def test_a_symlinked_root_file_keeps_its_link(self):
        real = os.path.join(self.tmp, "real-root.json")
        with open(real, "w") as fh:
            json.dump({"theme": "dark", "pluginConfigs": {PID: {"options": {"language": "zh"}}}}, fh)
        os.symlink(real, os.path.join(self.dot, "settings.json"))
        self.put(self.pdir(A), {"language": "zh"})
        agent_conf.sync_root(self.env(A))
        self.put(self.pdir(A), {"language": "ms"})
        lines = agent_conf.sync_root(self.env(A))
        self.assertEqual(lines, ["SETTINGS: synced language from profile aaaa1111 to ~/.claude"])
        self.assertTrue(os.path.islink(os.path.join(self.dot, "settings.json")))
        with open(real) as fh:
            data = json.load(fh)
        self.assertEqual(data["pluginConfigs"][PID]["options"]["language"], "ms")
        self.assertEqual(data["theme"], "dark")
        self.assertEqual(sorted(os.listdir(self.tmp)), ["home", "real-root.json"])

    def test_unreadable_json_never_raises_and_writes_nothing(self):
        self.put(self.pdir(A), {"language": "zh"})
        agent_conf.sync_root(self.env(A))
        self.put(self.pdir(A), {"language": "ms"})
        root_path = os.path.join(self.dot, "settings.json")
        with open(root_path, "w") as fh:
            fh.write("{not json")
        self.assertEqual(agent_conf.sync_root(self.env(A)), [])
        self.assertEqual(open(root_path).read(), "{not json")
        self.assertEqual(agent_conf.get("language", self.env(A)), "ms")   # the profile still reads
        with open(os.path.join(self.pdir(A), "settings.json"), "w") as fh:
            fh.write("[1,2")
        self.assertEqual(agent_conf.sync_root(self.env(A)), [])
        self.assertEqual(agent_conf.get("language", self.env(A)), "en")
        with open(os.path.join(self.pdir(A), "auto-pipeline-sync.json"), "w") as fh:
            fh.write("garbage")
        self.assertEqual(agent_conf.sync_root(self.env(A)), [])

    def test_an_unwritable_root_never_raises_and_keeps_the_stamp_for_the_next_try(self):
        self.put(self.dot, {"language": "zh"})
        self.put(self.pdir(A), {"language": "zh"})
        agent_conf.sync_root(self.env(A))
        self.put(self.pdir(A), {"language": "ms"})
        os.chmod(self.dot, 0o500)
        try:
            lines = agent_conf.sync_root(self.env(A))
        finally:
            os.chmod(self.dot, 0o700)
        if os.geteuid() != 0:
            self.assertEqual(len(lines), 1)
            self.assertIn("cannot be written", lines[0])
            self.assertEqual(self.root_options()["language"], "zh")
            self.assertEqual(agent_conf.sync_root(self.env(A)),
                             ["SETTINGS: synced language from profile aaaa1111 to ~/.claude"])

    def test_the_cli_and_the_session_start_run_the_sync(self):
        self.put(self.dot, {"language": "zh"})
        self.put(self.pdir(A), {"language": "zh"})
        env = dict(os.environ, **self.env(A))
        env.pop("AUTO_PIPELINE_USER_CONF", None)
        r = subprocess.run([sys.executable, os.path.join(BIN, "agent_conf.py"), "sync-root"],
                           env=env, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertTrue(os.path.exists(os.path.join(self.pdir(A), "auto-pipeline-sync.json")))
        with open(os.path.join(ROOT, "bin", "agent_update.py")) as fh:
            self.assertIn("sync_root", fh.read())


if __name__ == "__main__":
    unittest.main()
