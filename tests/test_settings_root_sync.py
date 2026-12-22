"""settings-root-sync: ~/.claude is the one shared root of the auto-pipeline settings.

Read order: root, else this profile's Configure, else env, else default; a profile value changed since the last sync
wins and is copied to the root at the session start. A key a profile lacks (a wipe) is read from the root and never
deleted or synced back as removed. Temp HOME and temp profile dirs only; never a real settings file.
"""

import json
import os
import fcntl
import shutil
import subprocess
import sys
import tempfile
import threading
import time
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
        self.clock = [time.time() + 10000.0]      # the plugin's "now": the first time it sees a changed value
        old = getattr(agent_conf, "_now", None)
        agent_conf._now = lambda: self.clock[0]
        self.addCleanup(setattr, agent_conf, "_now", old)

    def tick(self, secs=100.0):
        self.clock[0] += secs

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
        self.assertEqual(agent_conf.sync_root(self.env(A)),            # A still holds the old zh: not a change; told
                         ["SETTINGS: language changed to ms by profile bbbb2222 (was zh here)"])
        self.assertEqual(self.root_options()["language"], "ms")
        self.assertEqual(agent_conf.get("language", self.env(A)), "ms")

    def test_no_stamp_and_a_different_root_value_never_overwrites_the_root(self):
        self.put(self.dot, {"language": "zh"})
        self.put(self.pdir(A), {"language": "ms"})
        self.assertEqual(agent_conf.sync_root(self.env(A)),
                         ["SETTINGS: language in profile aaaa1111 is ms, root ~/.claude has zh (root kept)"])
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
                                                      "language_note": {"k": ["v"]},
                                                      "pluginConfigs": {"other@x": {"options": {"keep": "me"}}}})
        self.put(self.pdir(A), {"language": "zh"}, extra=extra)
        agent_conf.sync_root(self.env(A))
        self.put(self.pdir(A), {"language": "ms"}, extra=extra)
        before_profile = open(os.path.join(self.pdir(A), "settings.json")).read()
        agent_conf.sync_root(self.env(A))
        root = self.load(self.dot)
        self.assertEqual(root["model"], "opus[1m]")
        self.assertEqual(root["theme"], "dark")
        self.assertEqual(root["language_note"], {"k": ["v"]})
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
            self.assertRegex(lines[0], "cannot be written|locked")   # a read-only root dir cannot even hold the lock file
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


class TestRound2(Base):
    def test_a_plain_config_dir_never_reads_or_writes_the_root(self):
        self.put(self.dot, {"language": "zh", "full_run_machine": "root-pc"})
        plain = os.path.join(self.tmp, "no-claude-config")
        os.makedirs(plain)
        self.put(plain, {"full_run_machine": "mine"})
        env = {"HOME": self.home, "CLAUDE_CONFIG_DIR": plain, "PATH": os.environ.get("PATH", "")}
        self.assertEqual(agent_conf.get("full_run_machine", env), "mine")
        self.assertEqual(agent_conf.get("language", env), "en")
        self.assertEqual(agent_conf.source("language", env), "default")
        root_file = os.path.join(self.dot, "settings.json")
        before = open(root_file, "rb").read()
        self.assertEqual(agent_conf.sync_root(env), [])
        self.assertEqual(open(root_file, "rb").read(), before)
        self.assertEqual(sorted(os.listdir(self.dot)), ["settings.json"])
        self.assertEqual(sorted(os.listdir(plain)), ["settings.json"])

    def stamped(self, key, value, *names):
        self.put(self.dot, {key: value})
        for n in names:
            self.put(self.pdir(n), {key: value})
            agent_conf.sync_root(self.env(n))

    def test_2a_an_unrelated_rewrite_does_not_make_a_value_newer_and_the_loser_side_is_told(self):
        self.stamped("max_usage_percent", 50, A, B)
        self.put(self.pdir(A), {"max_usage_percent": 60})       # A sets 60, does not start
        self.tick()
        self.put(self.pdir(B), {"max_usage_percent": 70})       # B sets 70 and starts
        self.assertEqual(agent_conf.sync_root(self.env(B)),
                         ["SETTINGS: synced max_usage_percent from profile bbbb2222 to ~/.claude"])
        self.tick()
        self.put(self.pdir(A), {"max_usage_percent": 60, "language": "ms"})   # A's file rewritten, unrelated key
        self.tick()
        lines = agent_conf.sync_root(self.env(A))               # first seen now: the newest change, so it wins ...
        self.assertIn("SETTINGS: synced max_usage_percent from profile aaaa1111 to ~/.claude", lines)
        self.assertEqual(self.root_options()["max_usage_percent"], 60)
        self.tick()
        self.assertEqual(agent_conf.sync_root(self.env(B)),     # ... and B is told, never silent
                         ["SETTINGS: max_usage_percent changed to 60 by profile aaaa1111 (was 70 here)"])
        self.assertEqual(agent_conf.sync_root(self.env(B)), [])

    def two(self, name, **vals):
        self.put(self.pdir(name), vals)
        self.tick()

    def test_2b_a_whole_file_restore_from_an_older_copy_never_spreads(self):
        self.put(self.dot, {"max_usage_percent": 50, "language": "zh"})
        for n in (A, B):
            self.put(self.pdir(n), {"max_usage_percent": 50, "language": "zh"})
            agent_conf.sync_root(self.env(n))
        self.two(A, max_usage_percent=90, language="ms")          # two new values at once: a deliberate change
        self.assertEqual(sorted(agent_conf.sync_root(self.env(A))),
                         ["SETTINGS: synced language from profile aaaa1111 to ~/.claude",
                          "SETTINGS: synced max_usage_percent from profile aaaa1111 to ~/.claude"])
        self.two(A, max_usage_percent=50, language="zh")          # the file comes back from an older copy
        lines = agent_conf.sync_root(self.env(A))
        self.assertEqual(lines, [
            "SETTINGS: profile aaaa1111 looks restored from an older copy (2 keys went back at once): these values "
            "were NOT synced and this profile now uses the ~/.claude values (max_usage_percent=90, language=ms). "
            "To keep one of them, run: " + agent_conf._settings_script() + " take <key>"])
        self.assertEqual(self.root_options(), {"max_usage_percent": 90, "language": "ms"})
        self.assertEqual(agent_conf.get("max_usage_percent", self.env(A)), 90)
        self.assertEqual(agent_conf.get("language", self.env(B)), "ms")

    def test_no_restored_line_when_the_restored_values_equal_the_root(self):
        self.put(self.dot, {"max_usage_percent": 50, "language": "zh"})
        self.put(self.pdir(A), {"max_usage_percent": 50, "language": "zh"})
        agent_conf.sync_root(self.env(A))
        self.two(A, max_usage_percent=90, language="ms")
        agent_conf.sync_root(self.env(A))
        self.put(self.dot, {"max_usage_percent": 50, "language": "zh"})   # the root itself went back too
        self.two(A, max_usage_percent=50, language="zh")
        self.assertFalse(any("restored" in l or " in profile " in l for l in agent_conf.sync_root(self.env(A))))

    def test_after_a_restore_line_setting_one_key_again_syncs_it(self):
        self.put(self.dot, {"max_usage_percent": 50, "language": "zh"})
        self.put(self.pdir(A), {"max_usage_percent": 50, "language": "zh"})
        agent_conf.sync_root(self.env(A))
        self.two(A, max_usage_percent=90, language="ms")
        agent_conf.sync_root(self.env(A))
        self.two(A, max_usage_percent=50, language="zh")
        self.assertTrue(any("looks restored" in l for l in agent_conf.sync_root(self.env(A))))
        self.two(A, max_usage_percent=70, language="zh")
        self.assertEqual(agent_conf.sync_root(self.env(A)),
                         ["SETTINGS: synced max_usage_percent from profile aaaa1111 to ~/.claude"])
        self.assertEqual(self.root_options()["max_usage_percent"], 70)

    def held_profile(self):
        self.put(self.dot, {"max_usage_percent": 50, "language": "zh"})
        for n in (A, B):
            self.put(self.pdir(n), {"max_usage_percent": 50, "language": "zh"})
            agent_conf.sync_root(self.env(n))
        self.two(A, max_usage_percent=90, language="ms")
        agent_conf.sync_root(self.env(A))
        self.two(A, max_usage_percent=50, language="zh")
        agent_conf.sync_root(self.env(A))                      # held: the root keeps 90 / ms

    def test_take_syncs_a_held_value_to_the_root_and_a_second_profile_reads_it(self):
        self.held_profile()
        self.assertEqual(agent_conf.take_root(["language"], self.env(A)),
                         ["SETTINGS: language taken from profile aaaa1111 to ~/.claude"])
        self.assertEqual(self.root_options(), {"max_usage_percent": 90, "language": "zh"})
        self.assertEqual(agent_conf.get("language", self.env(B)), "zh")
        self.assertEqual(agent_conf.sync_root(self.env(A)), [])   # and it stays: no hold line again

    def test_take_refuses_a_secret_local_only_and_unknown_key(self):
        self.held_profile()
        for key in ("private_names", "leader_transcript_folder", "no_such_key", "api_token"):
            lines = agent_conf.take_root([key], self.env(A))
            self.assertIn("cannot be taken", lines[0])
        self.assertEqual(self.root_options(), {"max_usage_percent": 90, "language": "ms"})

    def test_a_restore_of_keys_the_root_lacks_is_told_too(self):
        self.held_profile_synced()
        root = self.load(self.dot)
        root["pluginConfigs"][PID]["options"] = {}               # the root lost both keys by a hand edit
        with open(os.path.join(self.dot, "settings.json"), "w") as fh:
            json.dump(root, fh)
        self.two(A, max_usage_percent=50, language="zh")          # the profile file goes back to older values
        lines = agent_conf.sync_root(self.env(A))
        self.assertEqual(lines, [
            "SETTINGS: profile aaaa1111 looks restored from an older copy: these values were NOT synced and stay in "
            "this profile only (max_usage_percent=50, language=zh). To share one, run: "
            + agent_conf._settings_script() + " take <key>"])
        self.assertEqual(agent_conf.take_root(["language"], self.env(A)),
                         ["SETTINGS: language taken from profile aaaa1111 to ~/.claude"])
        self.assertEqual(self.root_options(), {"language": "zh"})

    def held_profile_synced(self):
        self.put(self.dot, {"max_usage_percent": 50, "language": "zh"})
        self.put(self.pdir(A), {"max_usage_percent": 50, "language": "zh"})
        agent_conf.sync_root(self.env(A))
        self.two(A, max_usage_percent=90, language="ms")
        agent_conf.sync_root(self.env(A))

    def run_take(self, *args, name=A):
        env = dict(self.env(name))
        return subprocess.run(["bash", os.path.join(BIN, "agent-settings.sh"), "take"] + list(args), env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)

    def test_wrapper_take_syncs_two_keys_and_exits_0(self):
        self.held_profile()
        r = self.run_take("language,max_usage_percent")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(r.stdout.split("\n")[:-1]), [
            "SETTINGS: language taken from profile aaaa1111 to ~/.claude",
            "SETTINGS: max_usage_percent taken from profile aaaa1111 to ~/.claude"])
        self.assertEqual(self.root_options(), {"max_usage_percent": 50, "language": "zh"})

    def test_wrapper_take_with_no_or_two_arguments_is_usage_and_exit_2(self):
        self.held_profile()
        for args in ((), ("language", "max_usage_percent")):
            r = self.run_take(*args)
            self.assertEqual(r.returncode, 2)
            self.assertIn("agent-settings.sh", r.stderr)
        self.assertEqual(self.root_options(), {"max_usage_percent": 90, "language": "ms"})

    def test_wrapper_take_refuses_an_injection_shaped_or_secret_key_and_exits_non_zero(self):
        self.held_profile()
        mark = os.path.join(self.tmp, "ran")
        for arg in ("language;touch %s" % mark, "$(touch %s)" % mark, "`touch %s`" % mark, "api_token", "private_names"):
            r = self.run_take(arg)
            self.assertNotEqual(r.returncode, 0, arg)
            self.assertIn("cannot be taken", r.stdout)
        self.assertFalse(os.path.exists(mark))
        self.assertEqual(self.root_options(), {"max_usage_percent": 90, "language": "ms"})

    def test_take_with_no_valid_value_exits_non_zero_and_a_failed_times_write_is_told(self):
        self.held_profile()
        self.assertNotEqual(self.run_take("auto_update").returncode, 0)    # the profile holds no value for it
        side = os.path.join(self.dot, agent_conf.ROOT_TIMES_FILE)
        os.makedirs(side, exist_ok=True) if not os.path.exists(side) else None
        if os.path.isfile(side):
            os.remove(side)
            os.makedirs(side)                                              # the times file cannot be written
        lines = agent_conf.take_root(["language"], self.env(A))
        self.assertTrue(any("change times not recorded" in l for l in lines), lines)
        self.assertEqual(self.root_options()["language"], "zh")

    def test_a_restore_is_held_even_for_a_profile_that_never_held_the_old_values(self):
        self.put(self.dot, {"max_usage_percent": 50, "language": "zh"})
        self.put(self.pdir(A), {"max_usage_percent": 50, "language": "zh"})
        agent_conf.sync_root(self.env(A))
        self.put(self.pdir(B), {"max_usage_percent": 40, "language": "en"})
        agent_conf.sync_root(self.env(B))                         # unstamped and different: root kept, B acknowledged
        self.two(A, max_usage_percent=90, language="ms")
        agent_conf.sync_root(self.env(A))
        self.two(B, max_usage_percent=50, language="zh")          # B comes back holding what the root had before
        lines = agent_conf.sync_root(self.env(B))
        self.assertTrue(any("looks restored from an older copy (2 keys went back at once)" in l for l in lines))
        self.assertEqual(self.root_options(), {"max_usage_percent": 90, "language": "ms"})

    def test_a_two_key_change_where_one_value_is_new_syncs_both(self):
        self.put(self.dot, {"max_usage_percent": 50, "language": "zh"})
        self.put(self.pdir(A), {"max_usage_percent": 50, "language": "zh"})
        agent_conf.sync_root(self.env(A))
        self.two(A, max_usage_percent=90, language="ms")
        agent_conf.sync_root(self.env(A))
        self.two(A, max_usage_percent=50, language="en")          # 50 is an old value, "en" was never held
        self.assertEqual(sorted(agent_conf.sync_root(self.env(A))),
                         ["SETTINGS: synced language from profile aaaa1111 to ~/.claude",
                          "SETTINGS: synced max_usage_percent from profile aaaa1111 to ~/.claude"])
        self.assertEqual(self.root_options(), {"max_usage_percent": 50, "language": "en"})

    def test_a_yes_no_setting_can_go_back_and_forth(self):
        self.stamped("auto_update", True, A, B)
        for new in (False, True, False, True):
            self.put(self.pdir(A), {"auto_update": new})
            self.tick()
            self.assertEqual(agent_conf.sync_root(self.env(A)),
                             ["SETTINGS: synced auto_update from profile aaaa1111 to ~/.claude"])
            self.assertEqual(self.root_options()["auto_update"], new)
            self.assertEqual(agent_conf.get("auto_update", self.env(B)), new)

    def test_a_number_can_go_back_to_an_old_value(self):
        self.stamped("max_usage_percent", 80, A, B)
        for new in (90, 80, 90):
            self.put(self.pdir(A), {"max_usage_percent": new})
            self.tick()
            self.assertEqual(agent_conf.sync_root(self.env(A)),
                             ["SETTINGS: synced max_usage_percent from profile aaaa1111 to ~/.claude"])
            self.assertEqual(agent_conf.get("max_usage_percent", self.env(B)), new)

    def test_a_deliberate_new_value_still_syncs(self):
        self.stamped("max_usage_percent", 50, A, B)
        for new in (90, 80, 65):
            self.put(self.pdir(A), {"max_usage_percent": new})
            self.tick()
            self.assertEqual(agent_conf.sync_root(self.env(A)),
                             ["SETTINGS: synced max_usage_percent from profile aaaa1111 to ~/.claude"])
            self.assertEqual(self.root_options()["max_usage_percent"], new)

    def test_the_value_first_seen_later_wins_and_a_tie_keeps_the_root(self):
        self.stamped("language", "zh", A, B)
        self.put(self.pdir(A), {"language": "ms"})
        self.put(self.pdir(B), {"language": "en"})
        self.tick()
        self.assertEqual(agent_conf.sync_root(self.env(B)),
                         ["SETTINGS: synced language from profile bbbb2222 to ~/.claude"])
        lines = agent_conf.sync_root(self.env(A))               # the same first-seen time: a tie, the root stays
        self.assertEqual(lines, ["SETTINGS: language changed to en by profile bbbb2222 (was zh here)",
                                 "SETTINGS: language in profile aaaa1111 is ms, root ~/.claude has en (root kept)"])
        self.assertEqual(self.root_options()["language"], "en")

    def test_first_seen_is_kept_across_a_start_that_could_not_sync(self):
        self.stamped("language", "zh", A, B)
        self.put(self.pdir(A), {"language": "ms"})
        old = agent_conf.LOCK_WAIT_SEC
        agent_conf.LOCK_WAIT_SEC = 0.2
        fd = os.open(os.path.join(self.dot, agent_conf.ROOT_LOCK_FILE), os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            self.assertIn("locked", agent_conf.sync_root(self.env(A))[0])
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
            agent_conf.LOCK_WAIT_SEC = old
        self.tick(500)
        self.put(self.pdir(B), {"language": "en"})              # B changes later than A's value was first seen
        agent_conf.sync_root(self.env(B))
        self.tick(500)
        self.assertEqual(agent_conf.sync_root(self.env(A)),
                         ["SETTINGS: language changed to en by profile bbbb2222 (was zh here)",
                          "SETTINGS: language in profile aaaa1111 is ms, root ~/.claude has en (root kept)"])

    def test_a_newer_change_than_the_root_wins(self):
        self.stamped("language", "zh", A)
        self.put(self.pdir(A), {"language": "ms"})
        self.tick()
        self.assertEqual(agent_conf.sync_root(self.env(A)),
                         ["SETTINGS: synced language from profile aaaa1111 to ~/.claude"])
        self.assertEqual(self.root_options()["language"], "ms")

    def test_a_root_hand_edit_after_the_change_is_newer(self):
        self.stamped("language", "zh", A)
        self.put(self.pdir(A), {"language": "ms"})
        self.put(self.dot, {"language": "en"})
        later = self.clock[0] + 50
        os.utime(os.path.join(self.dot, "settings.json"), (later, later))
        lines = agent_conf.sync_root(self.env(A))
        self.assertIn("SETTINGS: language in profile aaaa1111 is ms, root ~/.claude has en (root kept)", lines)

    def test_a_profile_is_told_when_the_root_changes_by_hand(self):
        self.stamped("language", "zh", A)
        self.put(self.dot, {"language": "en"})
        self.tick()
        self.assertEqual(agent_conf.sync_root(self.env(A)),
                         ["SETTINGS: language changed to en in ~/.claude (was zh here)"])

    def test_an_unstamped_differing_value_is_said_once_and_the_root_kept(self):
        self.put(self.dot, {"language": "zh"})
        self.put(self.pdir(A), {"language": "ms"})
        self.assertEqual(agent_conf.sync_root(self.env(A)),
                         ["SETTINGS: language in profile aaaa1111 is ms, root ~/.claude has zh (root kept)"])
        self.assertEqual(self.root_options()["language"], "zh")
        self.assertEqual(agent_conf.sync_root(self.env(A)), [])

    def test_a_sidecar_that_cannot_be_written_says_so_in_one_line(self):
        self.stamped("language", "zh", A)
        os.mkdir(os.path.join(self.dot, agent_conf.ROOT_TIMES_FILE))     # a directory where the file must go
        self.put(self.pdir(A), {"language": "ms"})
        self.tick()
        lines = agent_conf.sync_root(self.env(A))
        self.assertEqual(lines[0], "SETTINGS: synced language from profile aaaa1111 to ~/.claude")
        self.assertEqual(len(lines), 2)
        self.assertIn("cannot be written", lines[1])
        self.assertIn(agent_conf.ROOT_TIMES_FILE, lines[1])
        self.assertEqual(self.root_options()["language"], "ms")

    def test_a_busy_lock_gives_one_line_and_keeps_everything(self):
        self.stamped("language", "zh", A)
        self.put(self.pdir(A), {"language": "ms"})
        self.tick()
        old = agent_conf.LOCK_WAIT_SEC
        agent_conf.LOCK_WAIT_SEC = 0.3
        fd = os.open(os.path.join(self.dot, agent_conf.ROOT_LOCK_FILE), os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            lines = agent_conf.sync_root(self.env(A))
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
            agent_conf.LOCK_WAIT_SEC = old
        self.assertEqual(len(lines), 1)
        self.assertIn("locked", lines[0])
        self.assertEqual(self.root_options()["language"], "zh")
        self.assertEqual(agent_conf.sync_root(self.env(A)),
                         ["SETTINGS: synced language from profile aaaa1111 to ~/.claude"])

    def test_two_profiles_starting_together_lose_no_update(self):
        self.put(self.dot, {"language": "zh"})
        self.put(self.pdir(A), {"language": "zh", "full_run_machine": "a-final"})
        self.put(self.pdir(B), {"language": "zh", "task_take": "anyone"})
        errs = []

        def run(name):
            try:
                agent_conf.sync_root(self.env(name))
            except Exception as exc:                            # pragma: no cover
                errs.append(exc)
        threads = [threading.Thread(target=run, args=(n,)) for n in (A, B)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errs, [])
        opts = self.root_options()
        self.assertEqual((opts.get("full_run_machine"), opts.get("task_take")), ("a-final", "anyone"))


if __name__ == "__main__":
    unittest.main()
