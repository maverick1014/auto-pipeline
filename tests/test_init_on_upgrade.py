"""init-on-upgrade: an already set-up repo gets the new init settings after a plugin update.

agent-start.sh compares the running plugin version with the one this repo was last set up with
(<git dir>/agent_init_version). Newer: it runs `agent-init.sh --upgrade` (the one entry point of the repo-level
init steps, so every new step joins by itself): merge only, a backup of the touched files, one printed line per
change, then the new version is recorded. Equal: one file read and a compare, no process start.
User level (~/.claude/settings.json): re-applied by itself only after a remembered yes; a new choice (the
production DB ticks) is asked once, never silently applied.

Every test runs in a temp HOME and a temp repo; no real settings file is touched.
"""

import glob
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import ScriptCase  # noqa: E402
import proccount as pc  # noqa: E402
from test_script_speed import Counts  # noqa: E402

NOBODY = "999999"
NEW = "9.9.0"
OLD_CONF = "version=1\nbuild_cmd=make my-own-build\n"
REMOTE = "git@github.com:acme-co/widgets.git"
STATE_NAME = "auto-pipeline-user-settings.json"


class UpgradeCase(ScriptCase):
    def setUp(self):
        super().setUp()
        self.home = self.repo.fake_home()
        self.cfg = os.path.join(self.home, ".claude")
        os.makedirs(self.cfg, exist_ok=True)
        self.settings = os.path.join(self.cfg, "settings.json")
        self.state = os.path.join(self.cfg, STATE_NAME)
        self.gitdir = self.repo.path(".git")
        self.vfile = os.path.join(self.gitdir, "agent_init_version")
        subprocess.run(["git", "-C", self.repo.dir, "remote", "add", "origin", REMOTE],
                       capture_output=True)
        os.makedirs(self.repo.plugin_path(".claude-plugin"), exist_ok=True)
        self.set_plugin_version(NEW)
        # a repo that init set up before: every file there, then an old conf and no record
        r = self.repo.run("agent-init.sh", "--no-measure", "--no-branch", self.repo.dir, cwd=self.repo.dir)
        self.assertOk(r)
        self.write_conf(OLD_CONF)

    def set_plugin_version(self, ver):
        with open(self.repo.plugin_path(".claude-plugin", "plugin.json"), "w") as fh:
            fh.write('{\n  "name": "auto-pipeline",\n  "version": "%s"\n}\n' % ver)

    def write_conf(self, text):
        with open(self.repo.path("agent_repo.conf"), "w") as fh:
            fh.write(text)

    def conf(self):
        with open(self.repo.path("agent_repo.conf")) as fh:
            return fh.read()

    def record(self, ver):
        with open(self.vfile, "w") as fh:
            fh.write(ver + "\n")

    def recorded(self):
        with open(self.vfile) as fh:
            return fh.read().strip()

    def start(self):
        r = self.repo.run("agent-start.sh", env={"CLAUDE_PID": NOBODY}, cwd=self.repo.dir)
        self.assertOk(r)
        return r.stdout

    def write_settings(self, data):
        with open(self.settings, "w") as fh:
            json.dump(data, fh, indent=2)

    def load_settings(self):
        with open(self.settings) as fh:
            return json.load(fh)

    def remember_yes(self):
        with open(self.state, "w") as fh:
            json.dump({"yes": True}, fh)

    def backups(self):
        return sorted(glob.glob(self.settings + ".bak-*"))

    def with_prod_db(self):
        os.makedirs(self.repo.path(".secrets"), exist_ok=True)
        self.write_conf(OLD_CONF + "real_data=.secrets/db_readonly.env\n")

    def ask_text(self):
        path = os.path.join(self.gitdir, "agent_ask.txt")
        if not os.path.exists(path):
            return ""
        with open(path) as fh:
            return fh.read()


class TestRepoUpgrade(UpgradeCase):
    def test_old_repo_gets_new_keys_and_values_stay(self):
        out = self.start()
        conf = self.conf()
        self.assertIn("build_cmd=make my-own-build", conf)          # a value already set stays
        self.assertNotIn("build_cmd=\n", conf)
        self.assertIn("guard_tests=", conf)                         # a missing key is added
        self.assertEqual(self.recorded(), NEW)
        changes = [l for l in out.splitlines() if "init on upgrade" in l]
        self.assertTrue(any("agent_repo.conf: added" in l and "guard_tests" in l for l in changes), out)
        self.assertTrue(any("backup" in l for l in changes), out)

    def test_a_backup_of_the_old_file_is_made(self):
        self.start()
        found = glob.glob(os.path.join(self.gitdir, "agent_init_backup", "*", "agent_repo.conf"))
        self.assertEqual(len(found), 1, found)
        with open(found[0]) as fh:
            self.assertEqual(fh.read(), OLD_CONF)

    def test_no_record_at_all_counts_as_old(self):
        self.assertFalse(os.path.exists(self.vfile))
        self.start()
        self.assertEqual(self.recorded(), NEW)

    def test_a_newer_record_is_left_alone(self):
        self.record("99.0.0")
        out = self.start()
        self.assertNotIn("init on upgrade", out)
        self.assertEqual(self.conf(), OLD_CONF)
        self.assertEqual(self.recorded(), "99.0.0")

    def test_the_older_record_is_compared_by_number_not_text(self):
        self.record("9.10.0")      # text-wise smaller than 9.9.0, number-wise newer
        out = self.start()
        self.assertNotIn("init on upgrade", out)

    def test_a_second_start_does_nothing(self):
        self.start()
        after_first = self.conf()
        out = self.start()
        self.assertNotIn("init on upgrade", out)
        self.assertEqual(self.conf(), after_first)
        self.assertEqual(len(glob.glob(os.path.join(self.gitdir, "agent_init_backup", "*"))), 1)

    def test_a_plugin_without_a_version_does_nothing(self):
        os.remove(self.repo.plugin_path(".claude-plugin", "plugin.json"))
        out = self.start()
        self.assertNotIn("init on upgrade", out)
        self.assertEqual(self.conf(), OLD_CONF)
        self.assertFalse(os.path.exists(self.vfile))

    def test_a_symlinked_projects_dir_gets_the_memory_dir_and_a_second_start_nothing(self):
        real = os.path.join(self.repo.base, "real-projects")
        os.makedirs(real)
        os.symlink(real, os.path.join(self.cfg, "projects"))
        target = self.repo.path(".claude", "settings.local.json")
        out = self.start()
        with open(target) as fh:
            value = json.load(fh)["autoMemoryDirectory"]
        self.assertTrue(value.endswith("/memory"), value)
        self.assertTrue(any("init on upgrade" in l and "memory dir: wrote" in l for l in out.splitlines()), out)
        with open(target) as fh:
            first = fh.read()
        self.record("0.0.1")                      # a later update: the value is already there
        out = self.start()
        self.assertNotIn("memory dir", out)
        with open(target) as fh:
            self.assertEqual(fh.read(), first)

    # ---- AGENTS.md: the upgrade never touches one that is there ----
    def read_bytes(self, path):
        with open(path, "rb") as fh:
            return fh.read()

    def test_a_symlinked_agents_md_and_claude_md_stay_byte_for_byte(self):
        agents, claude = self.repo.path("AGENTS.md"), self.repo.path("CLAUDE.md")
        os.remove(agents)
        with open(claude, "w") as fh:
            fh.write("Run ./bin/agent-start.sh first. Follow its output.\n")
        os.symlink("CLAUDE.md", agents)
        before = self.read_bytes(claude)
        for ver in ("9.9.0", "9.9.1"):          # two upgrades, the plugin path of a version differs
            self.set_plugin_version(ver)
            self.start()
        self.assertEqual(self.read_bytes(claude), before)
        self.assertTrue(os.path.islink(agents))
        self.assertEqual(self.read_bytes(agents), before)

    def test_an_old_generated_line_is_refreshed_in_place_and_user_lines_are_kept(self):
        agents = self.repo.path("AGENTS.md")
        with open(agents, "w") as fh:
            fh.write("Notes\nRun /old/versions/0.1.0/bin/agent-start.sh first. No work until the quiz says PASS.\nmore\n")
        self.write_conf(OLD_CONF)
        if os.path.exists(self.vfile):
            os.remove(self.vfile)
        self.start()
        lines = open(agents).read().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertEqual((lines[0], lines[2]), ("Notes", "more"))
        self.assertNotIn("0.1.0", lines[1])
        self.assertTrue(lines[1].endswith("bin/agent-start.sh first. No work until the quiz says PASS."))

    def test_an_existing_agents_md_with_any_start_line_is_never_touched(self):
        agents = self.repo.path("AGENTS.md")
        for text in ("Notes\nRun ./bin/agent-start.sh first. Follow its output.\nmore\n",
                     "my own words only\n"):
            with self.subTest(text=text):
                with open(agents, "w") as fh:
                    fh.write(text)
                self.write_conf(OLD_CONF)
                if os.path.exists(self.vfile):
                    os.remove(self.vfile)
                self.start()
                self.assertEqual(self.read_bytes(agents), text.encode())

    def test_a_missing_agents_md_is_created(self):
        os.remove(self.repo.path("AGENTS.md"))
        self.start()
        self.assertIn("bin/agent-start.sh first", open(self.repo.path("AGENTS.md")).read())

    # ---- who may run it ----
    def test_a_linked_worktree_start_writes_nothing(self):
        wt = os.path.join(self.repo.base, "linked_wt")
        subprocess.run(["git", "-C", self.repo.dir, "worktree", "add", "-q", "-b", "wt-x", wt],
                       check=True, capture_output=True)
        r = self.repo.run("agent-start.sh", env={"CLAUDE_PID": NOBODY}, cwd=wt)
        self.assertOk(r)
        self.assertNotIn("init on upgrade", r.stdout)
        self.assertEqual(self.conf(), OLD_CONF)
        self.assertFalse(os.path.exists(self.vfile))

    def test_a_second_session_writes_nothing(self):
        live = subprocess.Popen(["sleep", "120"])
        self.addCleanup(live.wait)
        self.addCleanup(live.kill)
        with open(os.path.join(self.gitdir, "agent_main.lock"), "w") as fh:
            fh.write("%d 2026-11-27 08:00 sid-other -\n" % live.pid)
        out = self.start()
        self.assertIn("task manager, human-direct", out)
        self.assertNotIn("init on upgrade", out)
        self.assertEqual(self.conf(), OLD_CONF)
        self.assertFalse(os.path.exists(self.vfile))

    def test_a_closed_session_writes_nothing(self):
        with open(os.path.join(self.gitdir, "agent_main.closed"), "w") as fh:
            fh.write("%s release 2026-12-01 10:00\n" % NOBODY)
        out = self.start()
        self.assertNotIn("init on upgrade", out)
        self.assertEqual(self.conf(), OLD_CONF)
        self.assertFalse(os.path.exists(self.vfile))

    # ---- failures and change lines ----
    def test_a_failed_conf_step_is_not_recorded_so_the_next_start_retries(self):
        self.repo.write_bin_script("agent_repo_init.py", "import sys\nsys.exit(1)\n")
        out = self.start()
        self.assertIn("scan failed", out)
        self.assertIn("init on upgrade failed", out)
        self.assertFalse(os.path.exists(self.vfile))

    def test_a_gitignore_change_prints_its_own_line(self):
        path = self.repo.path(".gitignore")
        with open(path) as fh:
            kept = [l for l in fh.read().splitlines() if l != "agent_monitor.txt"]
        with open(path, "w") as fh:
            fh.write("\n".join(kept) + "\n")
        out = self.start()
        self.assertTrue(any("init on upgrade" in l and ".gitignore" in l for l in out.splitlines()), out)

    def test_two_upgrades_in_one_second_keep_two_backups(self):
        for _ in range(2):
            self.write_conf(OLD_CONF)
            r = self.repo.run("agent-init.sh", "--upgrade", "--no-measure", "--no-branch", self.repo.dir, cwd=self.repo.dir)
            self.assertOk(r)
        self.assertEqual(len(glob.glob(os.path.join(self.gitdir, "agent_init_backup", "*"))), 2)

    def test_the_upgrade_entry_is_one_command(self):
        r = self.repo.run("agent-init.sh", "--upgrade", "--no-measure", "--no-branch", self.repo.dir, cwd=self.repo.dir)
        self.assertOk(r)
        self.assertRegex(r.stdout, r"agent_repo.conf: added .*guard_tests")
        self.assertNotIn("kept:", r.stdout)                         # only changes are printed
        self.assertNotIn("permissions", r.stdout)                   # no paste blocks
        with open(self.state, "w") as fh:                           # declined: no user-level hint either
            json.dump({"yes": False}, fh)
        r2 = self.repo.run("agent-init.sh", "--upgrade", "--no-measure", "--no-branch", self.repo.dir, cwd=self.repo.dir)
        self.assertOk(r2)
        self.assertEqual(r2.stdout.strip(), "")                     # nothing due, nothing printed


class TestNoExtraProcesses(Counts, UpgradeCase):
    def setUp(self):
        super().setUp()
        self.count_on()

    def test_the_noop_path_starts_no_extra_process(self):
        # baseline: the plugin has no version, so the hook is off
        os.remove(self.repo.plugin_path(".claude-plugin", "plugin.json"))
        r, base = self.counted("agent-start.sh", env={"CLAUDE_PID": NOBODY}, cwd=self.repo.dir)
        self.assertOk(r)
        # a version that is already recorded: one read and a compare
        self.set_plugin_version(NEW)
        self.record(NEW)
        r, noop = self.counted("agent-start.sh", env={"CLAUDE_PID": NOBODY}, cwd=self.repo.dir)
        self.assertOk(r)
        self.assertNotIn("init on upgrade", r.stdout)
        self.assertLessEqual(len(noop), len(base), "no-op path started more processes\n%s\n--\n%s"
                             % (pc.summary(base), pc.summary(noop)))


class TestUserLevel(UpgradeCase):
    def test_no_remembered_yes_writes_nothing(self):
        before = {"theme": "dark"}
        self.write_settings(before)
        self.start()
        self.assertEqual(self.load_settings(), before)
        self.assertEqual(self.backups(), [])

    def test_a_remembered_yes_reapplies_merge_only(self):
        self.write_settings({"theme": "dark", "permissions": {"defaultMode": "acceptEdits"}})
        self.remember_yes()
        out = self.start()
        data = self.load_settings()
        self.assertEqual(data["theme"], "dark")
        self.assertEqual(data["permissions"]["defaultMode"], "acceptEdits")   # a value already set stays
        self.assertTrue(data["autoMode"]["allow"])                             # a new key is merged in
        self.assertEqual(len(self.backups()), 1)
        self.assertTrue(any("init on upgrade" in l and "user settings" in l for l in out.splitlines()), out)

    def test_the_yes_is_remembered_by_the_user_settings_step(self):
        r = self.repo.run("agent-init.sh", "--user-settings", "yes", "--repo", self.repo.dir,
                          env={"AGENT_RUNTIME": "plain"}, cwd=self.repo.dir)
        self.assertOk(r)
        with open(self.state) as fh:
            self.assertTrue(json.load(fh)["yes"])
        r = self.repo.run("agent-init.sh", "--user-settings", "no", "--repo", self.repo.dir,
                          env={"AGENT_RUNTIME": "plain"}, cwd=self.repo.dir)
        self.assertOk(r)
        with open(self.state) as fh:
            self.assertFalse(json.load(fh)["yes"])

    def test_a_new_choice_is_asked_once_and_not_applied(self):
        self.with_prod_db()
        self.write_settings({"theme": "dark"})
        self.remember_yes()
        out = self.start()
        self.assertTrue(any("init on upgrade" in l and "production" in l for l in out.splitlines()), out)
        self.assertEqual(self.ask_text().count("New user setting"), 1, self.ask_text())
        allow = self.load_settings()["autoMode"]["allow"]
        self.assertFalse(any("production database" in l and "INSERT" in l for l in allow))   # no tick applied
        # the next plugin update: the same choice is not asked again
        self.set_plugin_version("9.9.1")
        out = self.start()
        self.assertEqual(self.ask_text().count("New user setting"), 1, self.ask_text())
        self.assertFalse(any("production" in l and "init on upgrade" in l for l in out.splitlines()), out)

    def test_a_choice_already_made_is_not_asked(self):
        self.with_prod_db()
        r = self.repo.run("agent-init.sh", "--user-settings", "yes", "--repo", self.repo.dir,
                          "--prod-db", "none", env={"AGENT_RUNTIME": "plain"}, cwd=self.repo.dir)
        self.assertOk(r)
        self.start()
        self.assertEqual(self.ask_text().count("New user setting"), 0)

    def test_no_saved_yes_gets_one_line_and_a_declined_one_gets_none(self):
        out = self.start()
        self.assertIn("user-level settings are not kept up to date: run agent-init.sh --user-settings yes once", out)
        with open(self.state, "w") as fh:
            json.dump({"yes": False}, fh)
        self.record("0.0.1")
        out = self.start()
        self.assertNotIn("not kept up to date", out)

    def test_a_question_that_could_not_be_filed_is_not_marked_asked(self):
        self.with_prod_db()
        self.remember_yes()
        self.repo.write_bin_script("agent-file.sh", "#!/usr/bin/env bash\nexit 1\n")
        out = self.start()
        self.assertIn("could not be filed", out)
        with open(self.state) as fh:
            self.assertEqual(json.load(fh).get("asked", []), [])

    def test_no_yes_no_question(self):
        self.with_prod_db()
        self.start()
        self.assertEqual(self.ask_text().count("New user setting"), 0)


class TestTrackedFilesAfterUpgrade(UpgradeCase):
    """init-on-upgrade never leaves a silent dirty tree: a tracked file it changed is committed (clean tree before,
    on the working branch) or named with the exact commit command (any other case). Never pushes, never commits
    anything but the paths init wrote."""

    def git(self, *args):
        r = subprocess.run(["git", "-C", self.repo.dir] + list(args), capture_output=True, text=True)
        return r.stdout.rstrip("\n")

    def track_all_without_autopipeline_line(self):
        self.start()                       # the conf is up to date: only the .gitignore line is left to add
        gi = self.repo.path(".gitignore")
        with open(gi) as fh:
            keep = [l for l in fh.read().splitlines() if l != ".auto-pipeline/"]
        with open(gi, "w") as fh:
            fh.write("\n".join(keep) + "\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "tracked state")
        self.record("0.0.1")
        self.git("switch", "-q", "-c", "work-x")
        self.git("config", "--local", "auto-pipeline.workingbranch", "work-x")
        self.assertEqual(self.git("status", "--porcelain"), "")

    def lines_of(self, out):
        return [l for l in out.splitlines() if "init on upgrade" in l and "commit" in l]

    def short(self, out):
        return "\n".join(l for l in out.splitlines() if "init on upgrade" in l)

    def test_clean_tree_on_the_working_branch_gets_one_init_commit(self):
        self.track_all_without_autopipeline_line()
        head = self.git("rev-parse", "HEAD")
        out = self.start()
        self.assertEqual(self.git("status", "--porcelain"), "", self.short(out))
        self.assertNotEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(self.git("log", "-1", "--format=%s"), "auto-pipeline init on upgrade: .gitignore")
        self.assertEqual(self.git("show", "--name-only", "--format=", "HEAD"), ".gitignore")
        self.assertEqual(len(self.lines_of(out)), 1, self.short(out))
        self.assertIn(".gitignore", self.lines_of(out)[0])

    def test_dirty_tree_before_only_the_line_and_no_commit(self):
        self.track_all_without_autopipeline_line()
        with open(self.repo.path("seed.txt"), "a") as fh:
            fh.write("mine\n")
        head = self.git("rev-parse", "HEAD")
        out = self.start()
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        status = self.git("status", "--porcelain")
        self.assertIn(" M .gitignore", status)
        self.assertIn(" M seed.txt", status)
        line = self.lines_of(out)
        self.assertEqual(len(line), 1, self.short(out))
        self.assertIn(".gitignore", line[0])
        self.assertNotIn("seed.txt", line[0])
        self.assertIn("git add -- .gitignore", line[0])
        self.assertIn("git commit -m", line[0])

    def test_not_the_working_branch_only_the_line(self):
        self.track_all_without_autopipeline_line()
        self.git("switch", "-q", "-c", "feature-x")  # not the stored working branch
        head = self.git("rev-parse", "HEAD")
        out = self.start()
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(len(self.lines_of(out)), 1, self.short(out))
        self.assertIn(" M .gitignore", self.git("status", "--porcelain"))

    def test_no_change_to_a_tracked_file_prints_no_commit_line(self):
        self.start()
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "tracked state")
        self.record("0.0.1")
        head = self.git("rev-parse", "HEAD")
        out = self.start()
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(self.lines_of(out), [], self.short(out))

    def test_no_stored_working_branch_only_the_line(self):
        self.track_all_without_autopipeline_line()
        self.git("config", "--local", "--unset", "auto-pipeline.workingbranch")
        head = self.git("rev-parse", "HEAD")
        out = self.start()
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(len(self.lines_of(out)), 1, self.short(out))

    def report(self, before, state):
        """Call tracked_report of agent-init.sh alone (the clean-tree window cannot be hit by a real start)."""
        script = ('ROOT="$1"; PLUGIN_ROOT="$2"; eval "$(sed -n "/^tracked_snap()/,/^# init-on-upgrade/p" "$2/bin/agent-init.sh")"; '
                  'tracked_report "$3" "$4"')
        r = subprocess.run(["bash", "-c", script, "x", self.repo.dir, self.repo.plugin, before, state],
                           capture_output=True, text=True)
        return r.stdout + r.stderr

    def test_a_user_file_modified_in_the_window_blocks_the_commit(self):
        self.track_all_without_autopipeline_line()
        with open(self.repo.path("seed.txt"), "a") as fh:       # a user edit after the clean check
            fh.write("edit\n")
        with open(self.repo.path(".gitignore"), "a") as fh:     # and a file init wrote
            fh.write("# init\n")
        head = self.git("rev-parse", "HEAD")
        out = self.report("", "clean")
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertIn("not committed", out)

    def test_a_path_with_a_quote_is_quoted_in_the_line(self):
        self.track_all_without_autopipeline_line()
        name = "it's.txt"
        with open(self.repo.path(name), "w") as fh:
            fh.write("a\n")
        self.git("add", "--", name)
        self.git("commit", "-q", "-m", "q")
        with open(self.repo.path(name), "a") as fh:
            fh.write("b\n")
        out = self.report("", "dirty")
        self.assertIn("not committed", out)
        self.assertIn("it\\'s.txt", out)
        self.assertTrue(self.git("status", "--porcelain").startswith(" M"))

    def test_gpgsign_true_only_the_line(self):
        self.track_all_without_autopipeline_line()
        self.git("config", "--local", "commit.gpgsign", "true")
        head = self.git("rev-parse", "HEAD")
        out = self.start()
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(len(self.lines_of(out)), 1, self.short(out))
        self.assertIn("not committed", out)

    def test_untracked_changes_need_no_line(self):
        out = self.start()          # nothing committed: every init file is untracked or ignored
        self.assertEqual(self.lines_of(out), [], self.short(out))


if __name__ == "__main__":
    unittest.main()
