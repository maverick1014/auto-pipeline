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

    def test_a_second_run_with_other_repos_adds_to_the_managed_lines_only(self):
        self.write({"autoMode": {"environment": ["my env line"]}})
        self.assertOk(self.init("yes"))
        other = os.path.join(self.repo.base, "other")
        self.repo.git_init(other)
        subprocess.run(["git", "-C", other, "remote", "add", "origin", "https://github.com/zeta/gadget.git"], check=True, capture_output=True)
        self.assertOk(self.repo.run("agent-init.sh", "--user-settings", "yes", "--repo", other,
                                    env={"AGENT_RUNTIME": "plain"}, cwd=self.project))
        env = "\n".join(self.load()["autoMode"]["environment"])
        self.assertIn("zeta/gadget", env)
        self.assertIn("acme-co/widgets", env)   # init-fixes: an earlier repo is kept, never dropped
        self.assertEqual(env.count("`zeta/gadget`"), 1)
        self.assertIn("my env line", env)


class TestSeatLines(UserSettingsCase):
    """The plugin-cache read is an owned line; one narrow seat line with the three W10 cases (seat-rule-exception)."""

    def seat_lines(self):
        return [l for l in self.allow_lines() if "--take-over" in l or "--release" in l]

    def test_init_writes_the_cache_line_once_and_no_seat_line(self):
        self.write({"theme": "dark"})
        self.assertOk(self.init("yes"))
        self.assertOk(self.init("yes"))
        lines = self.allow_lines()
        self.assertEqual(len(self.seat_lines()), 1, "one narrow seat line, never two")
        cache = [l for l in lines if "<config dir>/plugins/cache/auto-pipeline/" in l and "reading" in l]
        self.assertEqual(len(cache), 1)
        self.assertTrue(cache[0].startswith("Owner authorized (auto-pipeline init"))
        self.assertNotIn("~/.claude", cache[0])
        self.assertEqual(len(lines), len(set(lines)))

    def test_the_seat_line_names_three_cases_and_the_exclusions(self):
        self.assertOk(self.init("yes"))
        line = self.seat_lines()[0]
        self.assertTrue(line.startswith("Owner authorized (auto-pipeline init): "))
        for words in ("owner asks", "dead pid", "duplicate copy", "same session"):
            with self.subTest(words=words):
                self.assertIn(words, line)
        for words in ("worker", "deputy", "subagent", "task manager", "Helper"):
            with self.subTest(words=words):
                self.assertIn(words, line)
        for wide in ("must free", "must take", "its own repo seat"):
            self.assertNotIn(wide, line, "the 2026-12-17 CORE REVIEW fail: no judgement case")
        self.assertIn("live holder", line)

    def test_init_on_upgrade_writes_the_seat_line(self):
        self.write({"theme": "dark"})
        self.assertOk(self.init("yes"))
        self.write({"autoMode": {"allow": ["mine"]}})
        self.assertOk(self.init("yes"))
        self.assertEqual(len(self.seat_lines()), 1)
        self.assertIn("mine", self.allow_lines())

    def test_the_merge_line_already_covers_gh_pr_merge(self):
        self.assertOk(self.init("yes"))
        merge = [l for l in self.allow_lines() if "gh pr merge" in l]
        self.assertEqual(len(merge), 1, "no second gh pr merge line")

    def test_an_older_seat_line_of_ours_is_replaced(self):
        self.write({"autoMode": {"allow": ["Owner authorized (auto-pipeline init): old seat words agent-start.sh --take-over"]}})
        self.assertOk(self.init("yes"))
        self.assertEqual(len(self.seat_lines()), 1)
        self.assertFalse([l for l in self.allow_lines() if "old seat words" in l])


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
        self.assertEqual(len([l for l in data["allow"] if l.startswith("Owner authorized (auto-pipeline init)")]), 7)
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

    def test_a_symlinked_projects_dir_on_orca_adds_no_memory_rules(self):
        # memory-symlink-dir: the CEO's probe proved Edit/Write allow rules and additionalDirectories do not stop the
        # symlink prompt; the fix is autoMemoryDirectory in the repo (tests/test_agent_memory_dir.py). Removed here.
        real = self.real_projects()
        os.symlink(real, os.path.join(self.cfg, "projects"))
        self.assertOk(self.init("yes", "--machines", "pc2,laptop", runtime="orca"))
        data = self.load()
        self.assertNotIn("additionalDirectories", data["permissions"])
        self.assertEqual([a for a in data["permissions"].get("allow", []) if "memory" in a], [])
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


LAUNCHER = "auto-pipeline-statusline.sh"
BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin")


class StatusLineBase(UserSettingsCase):
    """Shared helpers of the status line tests; no tests of its own, so a subclass never re-runs another's."""

    def launcher(self):
        return os.path.join(self.cfg, LAUNCHER)

    def stale(self, ver="0.38.0"):
        return '"%s/plugins/cache/auto-pipeline/auto-pipeline/%s/bin/agent-statusline.sh"' % (self.cfg, ver)

    def install(self, ver):
        d = os.path.join(self.cfg, "plugins", "cache", "auto-pipeline", "auto-pipeline", ver, "bin")
        os.makedirs(d, exist_ok=True)
        f = os.path.join(d, "agent-statusline.sh")
        with open(f, "w") as fh:
            fh.write("#!/bin/sh\ncat >/dev/null\necho v%s\n" % ver)
        os.chmod(f, 0o755)

    def reapply(self):
        with open(os.path.join(self.cfg, "auto-pipeline-user-settings.json"), "w") as fh:
            fh.write('{"yes": true, "asked": []}\n')
        return subprocess.run([sys.executable, os.path.join(BIN, "agent_user_settings.py"), "reapply",
                               "--config-dir", self.cfg, "--repo", self.project],
                              capture_output=True, text=True, cwd=self.project)

    def on(self, root=None, mode="on"):
        root = root or os.path.join(self.cfg, "plugins", "cache", "auto-pipeline", "auto-pipeline", "0.70.0")
        return subprocess.run([sys.executable, os.path.join(BIN, "agent_update.py"), "statusline", mode, root],
                              capture_output=True, text=True,
                              env=dict(os.environ, CLAUDE_CONFIG_DIR=self.cfg, HOME=self.home))


class TestStatusLinePath(StatusLineBase):
    """statusline-path: the status line command must not hold a plugin version."""

    def test_a_stale_pinned_path_is_repaired_by_init_with_a_backup(self):
        self.write({"statusLine": {"type": "command", "command": self.stale(), "refreshInterval": 60}})
        out = self.assertOk(self.init("yes"))
        sl = self.load()["statusLine"]
        self.assertEqual(sl["command"], '"%s"' % self.launcher())
        self.assertEqual(sl["refreshInterval"], 60)
        self.assertNotIn("0.38.0", json.dumps(sl))
        self.assertTrue(os.access(self.launcher(), os.X_OK))
        self.assertEqual(len(self.backups()), 1)
        self.assertIn(LAUNCHER, out)   # the printed diff shows the new command

    def test_a_stale_pinned_path_is_repaired_on_upgrade(self):
        self.write({"statusLine": {"type": "command", "command": self.stale()}})
        r = self.reapply()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.load()["statusLine"]["command"], '"%s"' % self.launcher())
        self.assertIn("statusLine", r.stdout)
        self.assertEqual(len(self.backups()), 1)

    def test_a_status_line_that_is_not_ours_is_left_alone(self):
        sl = {"type": "command", "command": "/usr/local/bin/my-line.sh"}
        self.write({"statusLine": sl})
        self.assertOk(self.init("yes"))
        self.assertEqual(self.load()["statusLine"], sl)
        self.assertFalse(os.path.exists(self.launcher()))
        # a path in the plugin cache of another plugin: also not ours
        other = {"type": "command", "command": "/x/plugins/cache/other/other/1.0/bin/line.sh"}
        self.write({"statusLine": other})
        self.reapply()
        self.assertEqual(self.load()["statusLine"], other)

    def test_a_pinned_path_that_still_exists_is_left_alone(self):
        self.install("0.70.0")
        cmd = self.stale("0.70.0")
        self.write({"statusLine": {"type": "command", "command": cmd}})
        self.assertOk(self.init("yes"))
        self.assertEqual(self.load()["statusLine"]["command"], cmd)

    def test_no_status_line_stays_none(self):
        self.write({"theme": "dark"})
        self.assertOk(self.init("yes"))
        self.assertNotIn("statusLine", self.load())

    def test_a_second_run_changes_nothing(self):
        self.write({"statusLine": {"type": "command", "command": self.stale()}})
        self.assertOk(self.init("yes"))
        first, nb = slurp(self.path), len(self.backups())
        launcher = slurp(self.launcher())
        out = self.assertOk(self.init("yes"))
        self.assertIn("nothing changed", out)
        r = self.reapply()
        self.assertEqual(r.stdout.strip(), "")
        self.assertEqual(slurp(self.path), first)
        self.assertEqual(slurp(self.launcher()), launcher)
        self.assertEqual(len(self.backups()), nb)

    def test_the_launcher_runs_the_newest_version(self):
        self.write({"statusLine": {"type": "command", "command": self.stale()}})
        self.assertOk(self.init("yes"))
        for v in ("0.9.0", "0.70.0", "0.100.0", "0.38.0"):
            self.install(v)
        r = subprocess.run([self.launcher()], input="{}", capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "v0.100.0"))

    def test_the_launcher_skips_a_newest_folder_without_the_script(self):
        self.write({"statusLine": {"type": "command", "command": self.stale()}})
        self.assertOk(self.init("yes"))
        self.install("0.70.0")
        os.makedirs(os.path.join(self.cfg, "plugins", "cache", "auto-pipeline", "auto-pipeline", "0.71.0"))
        r = subprocess.run([self.launcher()], input="{}", capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "v0.70.0")

    def test_the_launcher_with_no_plugin_prints_nothing_and_exits_0(self):
        self.write({"statusLine": {"type": "command", "command": self.stale()}})
        self.assertOk(self.init("yes"))
        r = subprocess.run([self.launcher()], input="{}", capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_statusline_on_writes_the_launcher_command(self):
        root = os.path.join(self.cfg, "plugins", "cache", "auto-pipeline", "auto-pipeline", "0.70.0")
        self.install("0.70.0")
        self.write({"theme": "dark"})
        r = subprocess.run([sys.executable, os.path.join(BIN, "agent_update.py"), "statusline", "on", root],
                           capture_output=True, text=True,
                           env=dict(os.environ, CLAUDE_CONFIG_DIR=self.cfg, HOME=self.home))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.load()["statusLine"]["command"], '"%s"' % self.launcher())
        self.assertTrue(os.access(self.launcher(), os.X_OK))

class TestStatusLinePolish(StatusLineBase):
    """statusline-polish: the review's should-fixes."""

    def test_another_plugins_missing_script_is_never_touched(self):
        other = '"%s/plugins/cache/other-co/other/1.0.0/bin/agent-statusline.sh"' % self.cfg
        self.write({"statusLine": {"type": "command", "command": other}})
        r = self.reapply()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.load()["statusLine"]["command"], other)

    def test_a_foreign_launcher_file_stops_on_and_is_never_pointed_at(self):
        with open(self.launcher(), "w") as fh:
            fh.write("#!/bin/sh\necho mine\n")
        self.install("0.70.0")
        self.write({"theme": "dark"})
        r = self.on()
        self.assertEqual(r.returncode, 1)
        self.assertIn("not changed: %s exists and is not ours" % self.launcher(), r.stderr)
        self.assertNotIn("statusLine", self.load())
        self.assertEqual(slurp(self.launcher()), "#!/bin/sh\necho mine\n")

    def test_another_plugins_statusline_script_is_not_ours(self):
        other = {"type": "command", "command": '"/x/plugins/cache/other-co/other/1.0.0/bin/agent-statusline.sh"'}
        self.write({"statusLine": other})
        for mode in ("on", "off", "refresh"):
            self.on(mode=mode)
            self.assertEqual(self.load()["statusLine"], other, mode)

    def test_the_settings_write_uses_a_unique_temp_name(self):
        self.install("0.70.0")
        self.write({"theme": "dark"})
        os.makedirs(self.path + ".tmp")   # the old fixed name would fail on this
        r = self.on()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("statusLine", self.load())
        # init and reapply too
        os.rmdir(self.path + ".tmp")
        os.makedirs(self.path + ".tmp")
        self.write({"statusLine": {"type": "command", "command": self.stale()}})
        self.assertOk(self.init("yes"))
        self.assertEqual(self.load()["statusLine"]["command"], '"%s"' % self.launcher())

    def test_a_read_only_config_dir_is_one_line_for_init_and_reapply(self):
        self.write({"statusLine": {"type": "command", "command": self.stale()}})
        with open(os.path.join(self.cfg, "auto-pipeline-user-settings.json"), "w") as fh:
            fh.write('{"yes": true, "asked": []}\n')
        os.chmod(self.cfg, 0o555)
        self.addCleanup(os.chmod, self.cfg, 0o755)
        if os.access(self.cfg, os.W_OK):
            self.skipTest("running as a user that ignores directory modes")
        r = self.init("yes")
        self.assertNotIn("Traceback", r.stderr + r.stdout, r.stderr + r.stdout)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len([ln for ln in r.stderr.splitlines() if ln.strip()]), 1, r.stderr)
        r = subprocess.run([sys.executable, os.path.join(BIN, "agent_user_settings.py"), "reapply",
                            "--config-dir", self.cfg, "--repo", self.project],
                           capture_output=True, text=True, cwd=self.project)
        self.assertNotIn("Traceback", r.stderr + r.stdout)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_start_prints_one_notice_line_when_the_refresh_fails(self):
        self.install("0.70.0")
        root = os.path.join(self.cfg, "plugins", "cache", "auto-pipeline", "auto-pipeline", "0.70.0")
        self.write({"statusLine": {"type": "command", "command": self.stale()}})
        with open(self.launcher(), "w") as fh:
            fh.write("#!/bin/sh\necho mine\n")
        state = os.path.join(self.home, "state")
        os.makedirs(state, exist_ok=True)
        r = subprocess.run([sys.executable, os.path.join(BIN, "agent_update.py"), "start", self.project, state, root,
                            "k", "1", "n", ""], capture_output=True, text=True, cwd=self.project,
                           env=dict(os.environ, CLAUDE_CONFIG_DIR=self.cfg, HOME=self.home))
        notice = r.stdout.split("@@AP:notice@@\n", 1)[1].split("@@AP:", 1)[0]
        self.assertIn("status line refresh", notice)
        self.assertIn("not ours", notice)

    def test_our_old_launcher_is_overwritten_and_no_tmp_is_left(self):
        with open(self.launcher(), "w") as fh:
            fh.write("#!/bin/sh\n# auto-pipeline-statusline.sh: written by auto-pipeline (old)\nexit 0\n")
        self.install("0.70.0")
        self.assertEqual(self.on().returncode, 0)
        self.assertIn("exec", slurp(self.launcher()))
        self.assertEqual([f for f in os.listdir(self.cfg) if f.endswith(".tmp")], [])

    def test_a_fixed_tmp_name_in_the_way_is_not_used(self):
        os.makedirs(self.launcher() + ".tmp")   # the old fixed name would fail on this
        self.install("0.70.0")
        r = self.on()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("exec", slurp(self.launcher()))

    def test_statusline_on_recreates_a_deleted_launcher_when_already_set(self):
        self.install("0.70.0")
        self.write({"theme": "dark"})
        self.assertEqual(self.on().returncode, 0)
        os.remove(self.launcher())
        r = self.on()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.access(self.launcher(), os.X_OK))

    def test_an_unwritable_launcher_is_one_line_not_a_traceback(self):
        self.install("0.70.0")
        self.write({"theme": "dark"})
        os.chmod(self.cfg, 0o555)
        self.addCleanup(os.chmod, self.cfg, 0o755)
        if os.access(self.cfg, os.W_OK):
            self.skipTest("running as a user that ignores directory modes")
        r = self.on()
        self.assertNotIn("Traceback", r.stderr + r.stdout)
        self.assertEqual(r.returncode, 1)
        os.chmod(self.cfg, 0o755)
        self.write({"statusLine": {"type": "command", "command": '"%s"' % self.launcher()}})
        self.assertEqual(self.reapply().returncode, 0)   # settings now complete: the next reapply writes none
        os.remove(self.launcher())
        os.chmod(self.cfg, 0o555)
        r = subprocess.run([sys.executable, os.path.join(BIN, "agent_user_settings.py"), "reapply",
                            "--config-dir", self.cfg, "--repo", self.project],
                           capture_output=True, text=True, cwd=self.project)
        self.assertNotIn("Traceback", r.stderr + r.stdout)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
