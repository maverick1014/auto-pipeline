"""init-user-settings, part A (requirements/init-user-settings.md).

EXAMPLES TEST, written before the code. Every test runs on a temp HOME: the real
~/.claude/settings.json is never read or written.

    bin/agent-init.sh --user-settings yes|no|ask [--repo <path>]... [--prod-db create,read|none] [<dir>]

yes: back up settings.json (timestamped), merge only, print a diff of what changed.
no: write nothing, print the block. Invalid JSON: refused, exit 1.
"""

import glob
import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
from scripthelp import ScriptCase, ScriptRepo  # noqa: E402

def slurp(path):
    with open(path) as fh:
        return fh.read()


REMOTE = "git@github.com:acme-co/widgets.git"
SENSITIVE = "SELECT"


class UserSettingsCase(ScriptCase):
    def setUp(self):
        self.repo = ScriptRepo(init_project=False)
        self.addCleanup(self.repo.cleanup)
        self.project = self.repo.dir
        self.repo.git_init(self.project)
        subprocess.run(["git", "-C", self.project, "remote", "add", "origin", REMOTE], check=True, capture_output=True)
        self.home = self.repo.fake_home()
        self.cfg = os.path.join(self.home, ".claude")
        os.makedirs(self.cfg, exist_ok=True)
        self.path = os.path.join(self.cfg, "settings.json")

    def write(self, data=None, raw=None):
        with open(self.path, "w") as fh:
            fh.write(raw if raw is not None else json.dumps(data, indent=2) + "\n")

    def load(self):
        with open(self.path) as fh:
            return json.load(fh)

    def backups(self):
        return sorted(glob.glob(self.path + ".bak-*"))

    def init(self, mode, *args, runtime="plain"):
        return self.repo.run("agent-init.sh", "--user-settings", mode, "--repo", self.project, *args,
                             env={"AGENT_RUNTIME": runtime}, cwd=self.project)

    def allow_lines(self, data=None):
        data = data if data is not None else self.load()
        return data.get("autoMode", {}).get("allow", [])

    def with_prod_db(self):
        # the existing repo fact: real_data in agent_repo.conf
        os.makedirs(os.path.join(self.project, ".secrets"), exist_ok=True)
        with open(os.path.join(self.project, "agent_repo.conf"), "w") as fh:
            fh.write("real_data=.secrets/db_readonly.env\n")


class TestYesNo(UserSettingsCase):
    def test_yes_writes_and_backs_up(self):
        self.write({"theme": "dark", "permissions": {"defaultMode": "plan", "allow": ["Bash(ls)"]}})
        before = slurp(self.path)
        out = self.assertOk(self.init("yes"))
        data = self.load()
        self.assertIs(data["skipDangerousModePermissionPrompt"], True)
        self.assertEqual(data["permissions"]["defaultMode"], "auto")
        env = "\n".join(data["autoMode"]["environment"])
        self.assertIn("acme-co/widgets", env)
        self.assertIn(os.path.realpath(self.project), env)
        self.assertIn("Sensitive remote targets", env)
        allow = "\n".join(self.allow_lines())
        for word in ("ap-*", "pull request", "--admin", "worktree", "subagent"):
            self.assertIn(word, allow)
        # one timestamped backup holding the old bytes
        self.assertEqual(len(self.backups()), 1)
        self.assertEqual(slurp(self.backups()[0]), before)
        # the diff names what changed and shows no unchanged key
        self.assertIn("defaultMode", out)
        self.assertIn("skipDangerousModePermissionPrompt", out)
        self.assertNotIn('"theme"', out)

    def test_no_writes_nothing_and_prints_the_block(self):
        self.write({"theme": "dark"})
        before = slurp(self.path)
        out = self.assertOk(self.init("no"))
        self.assertEqual(slurp(self.path), before)
        self.assertEqual(self.backups(), [])
        self.assertIn("skipDangerousModePermissionPrompt", out)
        self.assertIn("autoMode", out)
        self.assertIn("nothing written", out.lower())

    def test_no_with_no_file_creates_none(self):
        self.assertOk(self.init("no"))
        self.assertFalse(os.path.exists(self.path))

    def test_a_missing_file_is_created_without_backup(self):
        self.assertOk(self.init("yes"))
        self.assertTrue(os.path.exists(self.path))
        self.assertEqual(self.backups(), [])

    def test_invalid_json_is_refused(self):
        self.write(raw="{not json")
        res = self.init("yes")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("not valid JSON", res.stderr)
        self.assertEqual(slurp(self.path), "{not json")
        self.assertEqual(self.backups(), [])

    def test_a_wrong_shape_is_refused(self):
        self.write({"autoMode": []})
        res = self.init("yes")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(self.load(), {"autoMode": []})

    def test_other_keys_are_kept(self):
        other = {"theme": "dark", "hooks": {"Stop": [{"x": 1}]}, "pluginConfigs": {"a@b": {"options": {"k": "v"}}},
                 "permissions": {"deny": ["Bash(rm *)"], "allow": ["Bash(ls)"]},
                 "autoMode": {"allow": ["$defaults", "my own rule"], "environment": ["my env line"], "soft_deny": ["mine"]}}
        self.write(other)
        self.assertOk(self.init("yes"))
        data = self.load()
        for key in ("theme", "hooks", "pluginConfigs"):
            self.assertEqual(data[key], other[key])
        self.assertEqual(data["permissions"]["deny"], ["Bash(rm *)"])
        self.assertIn("Bash(ls)", data["permissions"]["allow"])
        self.assertIn("my own rule", data["autoMode"]["allow"])
        self.assertIn("my env line", data["autoMode"]["environment"])
        self.assertIn("mine", data["autoMode"]["soft_deny"])
        self.assertEqual(data["autoMode"]["allow"][0], "$defaults")


class TestIdempotent(UserSettingsCase):
    def test_a_second_run_changes_nothing(self):
        self.write({"theme": "dark"})
        self.assertOk(self.init("yes"))
        first = slurp(self.path)
        out = self.assertOk(self.init("yes"))
        self.assertEqual(slurp(self.path), first)
        self.assertEqual(len(self.backups()), 1, "the second run backs nothing up")
        self.assertIn("nothing changed", out.lower())
        data = self.load()
        for lst in (data["autoMode"]["allow"], data["autoMode"]["environment"], data["autoMode"]["soft_deny"]):
            self.assertEqual(len(lst), len(set(lst)))

    def test_a_second_run_with_other_repos_replaces_the_managed_lines_only(self):
        self.write({"autoMode": {"environment": ["my env line"]}})
        self.assertOk(self.init("yes"))
        other = os.path.join(self.repo.base, "other")
        self.repo.git_init(other)
        subprocess.run(["git", "-C", other, "remote", "add", "origin", "https://github.com/zeta/gadget.git"], check=True, capture_output=True)
        self.assertOk(self.repo.run("agent-init.sh", "--user-settings", "yes", "--repo", other,
                                    env={"AGENT_RUNTIME": "plain"}, cwd=self.project))
        env = "\n".join(self.load()["autoMode"]["environment"])
        self.assertIn("zeta/gadget", env)
        self.assertNotIn("acme-co/widgets", env)
        self.assertIn("my env line", env)


class TestOwnedLines(UserSettingsCase):
    def test_an_older_wording_is_replaced_not_duplicated(self):
        self.write({"autoMode": {"allow": ["$defaults", "mine", "Owner authorized (auto-pipeline init): an OLD wording of a pipeline line",
                                           "Owner authorized (auto-pipeline init, production database): old UPDATE wording"],
                                 "soft_deny": ["Owner rule (auto-pipeline init): old deny wording", "mine too"]}})
        self.assertOk(self.init("yes"))
        data = self.load()["autoMode"]
        for lst in (data["allow"], data["soft_deny"]):
            self.assertFalse([l for l in lst if "old" in l.lower() and "wording" in l], lst)
        self.assertIn("mine", data["allow"])
        self.assertIn("mine too", data["soft_deny"])
        self.assertEqual(len([l for l in data["allow"] if l.startswith("Owner authorized (auto-pipeline init)")]), 4)
        self.assertEqual(len([l for l in data["soft_deny"] if l.startswith("Owner rule (auto-pipeline init)")]), 2)

    def test_the_file_mode_is_kept(self):
        self.write({})
        os.chmod(self.path, 0o600)
        self.assertOk(self.init("yes"))
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)

    def test_no_access_says_the_db_lines_stay(self):
        self.write({"autoMode": {"allow": ["Owner authorized (auto-pipeline init, production database): SELECT old"]}})
        out = self.assertOk(self.init("yes", "--prod-db", "read"))
        self.assertIn("DB lines left as they are (1)", out)


class TestOrca(UserSettingsCase):
    def real_projects(self):
        real = os.path.join(self.repo.base, "real-claude", "projects")
        os.makedirs(real, exist_ok=True)
        return os.path.realpath(real)

    def test_a_symlinked_projects_dir_on_orca_adds_the_memory_rules(self):
        real = self.real_projects()
        os.symlink(real, os.path.join(self.cfg, "projects"))
        self.assertOk(self.init("yes", "--machines", "pc2,laptop", runtime="orca"))
        data = self.load()
        self.assertIn(real, data["permissions"]["additionalDirectories"])
        allow = data["permissions"]["allow"]
        for verb in ("Edit", "Write"):
            self.assertIn("%s(/%s/*/memory/**)" % (verb, real), allow)
            self.assertIn("%s(/%s/*/memory/**)" % (verb, os.path.join(self.cfg, "projects")), allow)
            self.assertTrue(all("%s(//" % verb in a for a in allow if a.startswith(verb + "(") and "memory" in a))
        env = "\n".join(data["autoMode"]["environment"])
        self.assertIn("pc2", env)

    def test_a_real_projects_dir_on_orca_adds_none(self):
        os.makedirs(os.path.join(self.cfg, "projects"))
        self.assertOk(self.init("yes", runtime="orca"))
        data = self.load()
        self.assertNotIn("additionalDirectories", data["permissions"])
        self.assertEqual([a for a in data["permissions"].get("allow", []) if "memory" in a], [])

    def test_plain_and_cloud_skip_the_orca_parts_even_with_a_symlink(self):
        os.symlink(self.real_projects(), os.path.join(self.cfg, "projects"))
        for runtime in ("plain", "cloud"):
            with self.subTest(runtime=runtime):
                self.assertOk(self.init("yes", runtime=runtime))
                data = self.load()
                self.assertNotIn("additionalDirectories", data["permissions"])
                self.assertEqual([a for a in data["permissions"].get("allow", []) if "memory" in a], [])

    def test_the_orca_rules_are_not_duplicated(self):
        os.symlink(self.real_projects(), os.path.join(self.cfg, "projects"))
        self.assertOk(self.init("yes", runtime="orca"))
        first = slurp(self.path)
        self.assertOk(self.init("yes", runtime="orca"))
        self.assertEqual(slurp(self.path), first)


class TestProdDb(UserSettingsCase):
    VERBS = {"read": "SELECT", "create": "INSERT", "update": "UPDATE", "delete": "DELETE"}

    def crud_lines(self):
        return [l for l in self.allow_lines() if "production database" in l]

    def test_ticked_verbs_give_exactly_those_lines(self):
        self.with_prod_db()
        self.assertOk(self.init("yes", "--prod-db", "read,update"))
        lines = self.crud_lines()
        self.assertEqual(len(lines), 2, lines)
        text = "\n".join(lines)
        self.assertIn("SELECT", text)
        self.assertIn("SHOW", text)
        self.assertIn("EXPLAIN", text)
        self.assertIn("UPDATE", text)
        self.assertNotIn("INSERT", text)
        self.assertNotIn("DELETE", text)

    def test_all_four_give_four_lines(self):
        self.with_prod_db()
        self.assertOk(self.init("yes", "--prod-db", "create,read,update,delete"))
        self.assertEqual(len(self.crud_lines()), 4)

    def test_none_ticked_gives_no_line(self):
        self.with_prod_db()
        self.assertOk(self.init("yes", "--prod-db", "none"))
        self.assertEqual(self.crud_lines(), [])
        # the default, nothing asked: also none
        self.assertOk(self.init("yes"))
        self.assertEqual(self.crud_lines(), [])

    def test_unticking_removes_the_line(self):
        self.with_prod_db()
        self.assertOk(self.init("yes", "--prod-db", "read,delete"))
        self.assertOk(self.init("yes", "--prod-db", "read"))
        lines = self.crud_lines()
        self.assertEqual(len(lines), 1)
        self.assertIn("SELECT", lines[0])

    def test_without_production_db_access_nothing_is_allowed_or_asked(self):
        out = self.assertOk(self.init("yes", "--prod-db", "read,delete"))
        self.assertEqual(self.crud_lines(), [])
        self.assertIn("no production DB access", out)

    def test_the_fact_used_is_named(self):
        self.with_prod_db()
        out = self.assertOk(self.init("yes", "--prod-db", "read"))
        self.assertIn("real_data", out)

    def test_ddl_and_dumps_are_never_allowed(self):
        self.with_prod_db()
        self.assertOk(self.init("yes", "--prod-db", "create,read,update,delete"))
        data = self.load()
        for line in self.allow_lines(data):
            for bad in ("ALTER", "DROP", "TRUNCATE", "dump"):
                self.assertNotIn(bad, line)
        soft = "\n".join(data["autoMode"]["soft_deny"])
        for word in ("ALTER", "DROP", "TRUNCATE", "dump"):
            self.assertIn(word, soft)

    def test_a_bad_verb_is_refused(self):
        self.with_prod_db()
        res = self.init("yes", "--prod-db", "read,drop")
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertFalse(os.path.exists(self.path))

    def test_no_credential_is_printed(self):
        self.with_prod_db()
        with open(os.path.join(self.project, ".secrets", "db_readonly.env"), "w") as fh:
            fh.write("PASSWORD=hunter2-secret\n")
        out = self.assertOk(self.init("yes", "--prod-db", "read"))
        self.assertNotIn("hunter2", out)
        self.assertNotIn("hunter2", slurp(self.path))


class TestShow(UserSettingsCase):
    def show(self):
        return self.assertOk(self.repo.run("agent-settings.sh", "prod-db", self.project, env={"AGENT_RUNTIME": "plain"}, cwd=self.project))

    def test_not_shown_without_production_db_access(self):
        out = self.show()
        self.assertIn("not shown", out)
        self.assertIn("real_data", out)

    def test_shown_with_access_and_reads_the_ticks(self):
        self.with_prod_db()
        out = self.show()
        self.assertIn("[ ] Read", out)
        self.assertIn("none ticked", out)
        self.assertOk(self.init("yes", "--prod-db", "read,delete"))
        out = self.show()
        self.assertIn("[x] Read", out)
        self.assertIn("[x] Delete", out)
        self.assertIn("[ ] Create", out)
        self.assertIn("[ ] Update", out)


class TestAsk(UserSettingsCase):
    def test_a_terminal_run_asks_once_and_a_no_writes_nothing(self):
        import pty
        master, slave = pty.openpty()
        try:
            proc = subprocess.Popen([self.repo.script_path("agent-init.sh"), "--user-settings", "ask", "--repo", self.project],
                                    cwd=self.project, env=self.repo._env({"AGENT_RUNTIME": "plain"}), stdin=slave,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            os.close(slave)
            slave = None
            os.write(master, b"no\n")
            out, err = proc.communicate(timeout=60)
        finally:
            if slave is not None:
                os.close(slave)
            os.close(master)
        self.assertEqual(proc.returncode, 0, out + err)
        self.assertFalse(os.path.exists(self.path))
        self.assertIn("autoMode", out)

    def test_ask_without_a_terminal_is_a_no(self):
        out = self.assertOk(self.init("ask"))
        self.assertFalse(os.path.exists(self.path))
        self.assertIn("nothing written", out.lower())


if __name__ == "__main__":
    unittest.main()
