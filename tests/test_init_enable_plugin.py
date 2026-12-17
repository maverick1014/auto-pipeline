"""init-enable-plugin (CEO dogfooding of 0.70.0). EXAMPLES TEST. Every test runs in a temp HOME and a temp repo:
no real settings file is ever read or written.

1. Install scope selected (user enabledPlugins entry false): init turns the plugin on in the repo, says so in one
   line; a start in a repo where it is off prints the exact fix command.
2. init writes one owned allow line for manager-answers-prompts; a re-run does not duplicate it.
3. Production DB access is detected by KEY NAMES in .env files (PROD/PRODUCTION with DATABASE, DB or URL), never by
   values; a terminal init asks once when nothing says so.
"""

import json
import os
import pty
import select
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(__file__))
from scripthelp import ScriptCase, ScriptRepo  # noqa: E402

KEY = "auto-pipeline@auto-pipeline"
FAKE_PROD_VALUE = "NEVERPRINT-marker.prod-host.invalid"   # a fake value, never printed
LINE_START = "Owner authorized (auto-pipeline init): the main manager, or the registered CEO"
ASK = "production DB? (y/N)"


class Case(ScriptCase):
    def setUp(self):
        self.repo = ScriptRepo(init_project=False)
        self.addCleanup(self.repo.cleanup)
        self.p = self.repo.dir
        self.repo.git_init(self.p)
        self.home = self.repo.fake_home()
        self.cfg = os.path.join(self.home, ".claude")
        os.makedirs(self.cfg, exist_ok=True)
        self.user = os.path.join(self.cfg, "settings.json")

    def set_user(self, data):
        with open(self.user, "w") as fh:
            json.dump(data, fh)

    def repo_settings_path(self):
        return os.path.join(self.p, ".claude", "settings.json")

    def repo_settings(self):
        if not os.path.exists(self.repo_settings_path()):
            return None
        with open(self.repo_settings_path()) as fh:
            return json.load(fh)

    def init(self, *args):
        return self.repo.run("agent-init.sh", "--no-measure", "--no-branch", *args, cwd=self.p)

    def put(self, rel, text):
        full = os.path.join(self.p, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as fh:
            fh.write(text)

    def conf_text(self):
        with open(os.path.join(self.p, "agent_repo.conf")) as fh:
            return fh.read()

    def conf_real_data(self):
        for line in self.conf_text().splitlines():
            if line.startswith("real_data="):
                return line.split("=", 1)[1]
        return None

    def prod_state(self):
        return self.repo.run_py("agent_repo_init", self.p, "--prod-state").stdout.strip()


class TestScopeSelected(Case):
    def test_fresh_repo_gets_the_plugin_turned_on(self):
        self.set_user({"enabledPlugins": {KEY: False}})
        out = self.assertOk(self.init())
        self.assertIs(self.repo_settings()["enabledPlugins"][KEY], True)
        self.assertIn("plugin enabled for this repo", out)
        with open(self.user) as fh:   # the user entry stays false
            self.assertIs(json.load(fh)["enabledPlugins"][KEY], False)

    def test_a_second_init_changes_nothing(self):
        self.set_user({"enabledPlugins": {KEY: False}})
        self.assertOk(self.init())
        with open(self.repo_settings_path()) as fh:
            before = fh.read()
        out = self.assertOk(self.init())
        with open(self.repo_settings_path()) as fh:
            self.assertEqual(fh.read(), before)
        self.assertNotIn("plugin enabled for this repo", out)

    def test_other_keys_of_the_repo_file_are_kept(self):
        self.set_user({"enabledPlugins": {KEY: False}})
        self.put(".claude/settings.json", json.dumps({"theme": "dark", "enabledPlugins": {"other@x": True}}))
        self.assertOk(self.init())
        data = self.repo_settings()
        self.assertEqual(data["theme"], "dark")
        self.assertIs(data["enabledPlugins"]["other@x"], True)
        self.assertIs(data["enabledPlugins"][KEY], True)

    def test_scope_all_writes_no_repo_file(self):
        self.set_user({"enabledPlugins": {KEY: True}})
        out = self.assertOk(self.init())
        self.assertIsNone(self.repo_settings())
        self.assertNotIn("plugin enabled for this repo", out)

    def test_no_user_file_writes_no_repo_file(self):
        self.assertOk(self.init())
        self.assertIsNone(self.repo_settings())

    def test_upgrade_turns_it_on_too(self):
        self.assertOk(self.init())
        self.set_user({"enabledPlugins": {KEY: False}})
        out = self.assertOk(self.repo.run("agent-init.sh", "--upgrade", "--no-measure", "--no-branch", self.p, cwd=self.p))
        self.assertIs(self.repo_settings()["enabledPlugins"][KEY], True)
        self.assertIn("plugin enabled for this repo", out)

    def test_a_local_off_is_said_not_overwritten(self):
        self.set_user({"enabledPlugins": {KEY: False}})
        self.put(".claude/settings.local.json", json.dumps({"enabledPlugins": {KEY: False}}))
        out = self.assertOk(self.init())
        self.assertIn("settings.local.json turns it off", out)
        self.assertNotIn("plugin enabled for this repo", out)
        self.assertIsNone(self.repo_settings())

    def test_start_names_the_fix_when_the_plugin_is_off(self):
        self.assertOk(self.init())
        self.set_user({"enabledPlugins": {KEY: False}})
        r = self.repo.run("agent-start.sh", env={"CLAUDE_PID": "999999"}, cwd=self.p)
        self.assertOk(r)
        self.assertIn("the plugin is off in this repo", r.stdout)
        self.assertIn("agent-init.sh --scope selected %s" % self.p, r.stdout)

    def test_start_is_quiet_when_the_plugin_is_on_in_the_repo(self):
        self.assertOk(self.init())
        self.set_user({"enabledPlugins": {KEY: False}})
        self.put(".claude/settings.json", json.dumps({"enabledPlugins": {KEY: True}}))
        r = self.repo.run("agent-start.sh", env={"CLAUDE_PID": "999999"}, cwd=self.p)
        self.assertNotIn("the plugin is off in this repo", r.stdout)


class TestManagerAllowLine(Case):
    def apply(self):
        return self.repo.run("agent-init.sh", "--user-settings", "yes", "--repo", self.p,
                             env={"AGENT_RUNTIME": "plain"}, cwd=self.p)

    def allow(self):
        with open(self.user) as fh:
            return json.load(fh)["autoMode"]["allow"]

    def lines(self):
        return [l for l in self.allow() if l.startswith(LINE_START)]

    def test_init_writes_the_line_once_and_a_rerun_does_not_duplicate(self):
        self.assertOk(self.apply())
        self.assertEqual(len(self.lines()), 1)
        self.assertOk(self.apply())
        self.assertEqual(len(self.lines()), 1)

    def test_the_line_is_narrow(self):
        self.assertOk(self.apply())
        text = self.lines()[0]
        for word in ("pane it launched", "orca terminal send", "permission-mode auto", "bypassPermissions",
                     "Never for a worker, deputy or subagent", "reading the pane", "within its task"):
            self.assertIn(word, text)

    def test_an_older_wording_is_replaced(self):
        self.set_user({"autoMode": {"allow": [LINE_START + " OLD"]}})
        self.assertOk(self.apply())
        self.assertFalse([l for l in self.allow() if l.endswith(" OLD")])
        self.assertEqual(len(self.lines()), 1)


class TestProdDbByKeyName(Case):
    def test_a_key_name_in_a_nested_env_triggers_detection_and_no_value_is_printed(self):
        self.put("apps/plus-api/.env", "PORT=3000\nDATABASE_URL_PROD=%s\n" % FAKE_PROD_VALUE)
        out = self.assertOk(self.init())
        self.assertEqual(self.conf_real_data(), "apps/plus-api/.env:DATABASE_URL_PROD")
        for text in (out, self.conf_text()):
            self.assertNotIn("NEVERPRINT", text)
            self.assertNotIn("prod-host.invalid", text)

    def test_root_env_db_prod_host(self):
        self.put(".env", "DB_HOST_PROD=10.0.0.5\n")
        self.assertOk(self.init())
        self.assertEqual(self.conf_real_data(), ".env:DB_HOST_PROD")

    def test_production_word_counts(self):
        self.put(".env.production", "PRODUCTION_DATABASE=x\n")
        self.assertOk(self.init())
        self.assertEqual(self.conf_real_data(), ".env.production:PRODUCTION_DATABASE")

    def test_dev_keys_and_values_that_say_prod_do_not_trigger(self):
        self.put(".env", "DATABASE_URL=postgres://prod-host/x\nDB_NAME=prod_like\nPROD_FLAG=1\nAPI_URL=prod\n")
        self.assertOk(self.init())
        self.assertEqual(self.conf_real_data(), "none")

    def test_an_example_file_and_node_modules_are_ignored(self):
        self.put(".env.example", "DATABASE_URL_PROD=\n")
        self.put("node_modules/x/.env", "DATABASE_URL_PROD=1\n")
        self.assertOk(self.init())
        self.assertEqual(self.conf_real_data(), "none")

    def test_a_conf_that_already_says_none_still_sees_the_key(self):
        self.assertOk(self.init())   # an older init left real_data=none
        self.assertEqual(self.conf_real_data(), "none")
        self.put("apps/plus-api/.env", "DATABASE_URL_PROD=%s\n" % FAKE_PROD_VALUE)
        self.assertEqual(self.prod_state(), "known")
        out = self.assertOk(self.repo.run("agent-init.sh", "--user-settings", "yes", "--repo", self.p,
                                          "--prod-db", "read", env={"AGENT_RUNTIME": "plain"}, cwd=self.p))
        self.assertIn("production DB access: yes", out)
        self.assertNotIn("NEVERPRINT", out)
        with open(self.user) as fh:
            self.assertTrue([l for l in json.load(fh)["autoMode"]["allow"] if "SELECT" in l])

    def test_whole_word_matching_only(self):
        self.put(".env", "PRODUCT_API_URL=x\nREPRODUCE_URL=y\nprod_api_url=z\n")
        self.assertOk(self.init())
        self.assertEqual(self.conf_real_data(), "none")
        self.put(".env", "DB_PROD_HOST=x\n")
        os.remove(os.path.join(self.p, "agent_repo.conf"))
        self.assertOk(self.init())
        self.assertEqual(self.conf_real_data(), ".env:DB_PROD_HOST")
        self.put(".env", "DATABASE_URL_PRODUCTION=x\n")
        os.remove(os.path.join(self.p, "agent_repo.conf"))
        self.assertOk(self.init())
        self.assertEqual(self.conf_real_data(), ".env:DATABASE_URL_PRODUCTION")

    def test_prod_db_read_is_no_longer_ignored(self):
        self.put(".env", "DATABASE_URL_PROD=%s\n" % FAKE_PROD_VALUE)
        self.assertOk(self.init())
        out = self.assertOk(self.repo.run("agent-init.sh", "--user-settings", "yes", "--repo", self.p,
                                          "--prod-db", "read", env={"AGENT_RUNTIME": "plain"}, cwd=self.p))
        self.assertIn("production DB access: yes", out)
        self.assertNotIn("NEVERPRINT", out)
        with open(self.user) as fh:
            self.assertTrue([l for l in json.load(fh)["autoMode"]["allow"] if "SELECT" in l])


class TestAskOnce(Case):
    def tty_init(self, answer):
        """Run a plain init under a pseudo terminal; answer the production DB question (if asked) and decline every
        other question. Returns the output text."""
        master, slave = pty.openpty()
        proc = subprocess.Popen([self.repo.script_path("agent-init.sh"), "--no-measure", "--no-branch", self.p],
                                cwd=self.p, env=self.repo._env({}), stdin=slave, stdout=slave, stderr=slave)
        os.close(slave)
        out = b""
        answered = 0
        deadline = time.time() + 90
        while time.time() < deadline:
            ready, _, _ = select.select([master], [], [], 0.5)
            if ready:
                try:
                    chunk = os.read(master, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                out += chunk
            if proc.poll() is not None and not ready:
                break
            if out.count(ASK.encode()) > answered:
                os.write(master, answer.encode() + b"\n")
                answered += 1
            elif out.rstrip().endswith((b"[no]:", b"(yes/no) [no]:")) and out.count(b"[no]:") > getattr(self, "_no", 0):
                self._no = out.count(b"[no]:")
                os.write(master, b"no\n")
        proc.wait(timeout=30)
        os.close(master)
        self._no = 0
        return out.decode(errors="replace")

    def test_no_terminal_means_no_question(self):
        self.assertNotIn(ASK, self.assertOk(self.init()))

    def test_a_detected_key_means_no_question(self):
        self.put(".env", "DATABASE_URL_PROD=x\n")
        self.assertNotIn(ASK, self.assertOk(self.init()))
        self.assertNotEqual(self.prod_state(), "unknown")

    def test_yes_sets_real_data_once(self):
        self.assertOk(self.init())
        self.assertEqual(self.prod_state(), "unknown")
        self.repo.run_py("agent_repo_init", self.p, "--prod-answer", "yes")
        self.assertEqual(self.prod_state(), "known")
        self.assertEqual(self.conf_text().count("real_data="), 1)
        self.assertEqual(self.conf_real_data(), "owner-said-yes")

    def test_outside_a_git_repo_the_marker_lives_under_claude(self):
        import tempfile
        d = tempfile.mkdtemp(dir=self.repo.base)
        self.assertEqual(self.repo.run_py("agent_repo_init", d, "--prod-state").stdout.strip(), "unknown")
        self.repo.run_py("agent_repo_init", d, "--prod-answer", "no")
        self.assertTrue(os.path.exists(os.path.join(d, ".claude", "agent_prod_db_asked")))
        self.assertEqual(self.repo.run_py("agent_repo_init", d, "--prod-state").stdout.strip(), "asked")

    def test_a_no_answer_is_remembered(self):
        self.assertOk(self.init())
        self.repo.run_py("agent_repo_init", self.p, "--prod-answer", "no")
        self.assertEqual(self.prod_state(), "asked")
        self.assertEqual(self.conf_real_data(), "none")

    def test_a_terminal_init_asks_exactly_once_over_two_runs(self):
        first = self.tty_init("n")
        self.assertEqual(first.count(ASK), 1, first)
        second = self.tty_init("n")
        self.assertEqual(second.count(ASK), 0, second)

    def test_a_terminal_yes_sets_the_fact(self):
        self.tty_init("y")
        self.assertEqual(self.conf_real_data(), "owner-said-yes")


if __name__ == "__main__":
    unittest.main()
