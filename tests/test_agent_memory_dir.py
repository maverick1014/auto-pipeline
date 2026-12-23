"""memory-symlink-dir (EXAMPLES TEST). Every test runs on temp dirs: never a real settings file, never a real repo's
.claude/settings.local.json, never the real ~/.claude (the one read-only look at the real project slugs only lists names).

Under Orca <config dir>/projects is a symlink; the fix is autoMemoryDirectory (the real path of the MAIN repo's
memory dir) in the repo's git-ignored .claude/settings.local.json.
"""

import glob
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))
from scripthelp import ScriptCase, ScriptRepo, BIN  # noqa: E402

sys.path.insert(0, BIN)
import agent_memory_dir as amd  # noqa: E402

MOD = os.path.join(BIN, "agent_memory_dir.py")


def git(path, *args):
    return subprocess.run(["git", "-C", path] + list(args), capture_output=True, text=True, check=True).stdout


class MemDirCase(ScriptCase):
    def setUp(self):
        self.repo = ScriptRepo(init_project=False)
        self.addCleanup(self.repo.cleanup)
        self.project = os.path.realpath(self.repo.dir)
        self.repo.git_init(self.project)
        self.cfg = os.path.join(self.repo.base, "profile")           # the fake CLAUDE_CONFIG_DIR
        os.makedirs(self.cfg)
        os.makedirs(os.path.join(self.repo.base, "real-projects"))
        self.real = os.path.realpath(os.path.join(self.repo.base, "real-projects"))
        self.settings = os.path.join(self.project, ".claude", "settings.local.json")
        # the machine's own global ignore list (it may already name settings.local.json) must not decide these tests
        empty = os.path.join(self.repo.base, "no-global-config")
        os.makedirs(empty)
        patch = mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "XDG_CONFIG_HOME": empty, "HOME": empty})
        patch.start()
        self.addCleanup(patch.stop)

    def link(self):
        os.symlink(self.real, os.path.join(self.cfg, "projects"))

    def run_mod(self, *args, repo=None):
        return subprocess.run([sys.executable, MOD, "apply", "--repo", repo or self.project, "--config-dir", self.cfg] + list(args),
                              capture_output=True, text=True)

    def load(self, path=None):
        with open(path or self.settings) as fh:
            return json.load(fh)

    def want(self, main=None):
        return os.path.join(self.real, amd.slug(main or self.project), "memory")


class TestWrite(MemDirCase):
    def test_a_symlinked_projects_dir_writes_the_key_with_the_real_path(self):
        self.link()
        res = self.run_mod()
        self.assertEqual(res.returncode, 0, res.stderr)
        value = self.load()["autoMemoryDirectory"]
        self.assertEqual(value, self.want())
        self.assertTrue(value.startswith(self.real + os.sep))          # the real path, never through the link
        self.assertNotIn(os.path.join(self.cfg, "projects"), value)
        self.assertTrue(value.endswith("/memory"))

    def test_a_plain_projects_dir_writes_nothing(self):
        os.makedirs(os.path.join(self.cfg, "projects"))
        res = self.run_mod()
        self.assertEqual(res.returncode, 0)
        self.assertFalse(os.path.exists(self.settings))
        self.assertFalse(os.path.exists(os.path.join(self.project, ".gitignore")))
        self.assertIn("nothing", res.stdout)

    def test_no_projects_dir_at_all_writes_nothing(self):
        self.assertEqual(self.run_mod().returncode, 0)
        self.assertFalse(os.path.exists(self.settings))

    def test_other_keys_are_kept_and_the_file_is_backed_up(self):
        self.link()
        os.makedirs(os.path.dirname(self.settings))
        with open(self.settings, "w") as fh:
            json.dump({"permissions": {"allow": ["Bash(ls)"]}, "theme": "dark"}, fh)
        old = open(self.settings).read()
        res = self.run_mod()
        self.assertEqual(res.returncode, 0, res.stderr)
        data = self.load()
        self.assertEqual(data["theme"], "dark")
        self.assertEqual(data["permissions"], {"allow": ["Bash(ls)"]})
        self.assertEqual(data["autoMemoryDirectory"], self.want())
        baks = glob.glob(self.settings + ".bak-*")
        self.assertEqual(len(baks), 1)
        self.assertEqual(open(baks[0]).read(), old)

    def test_invalid_json_is_refused_and_left_alone(self):
        self.link()
        os.makedirs(os.path.dirname(self.settings))
        with open(self.settings, "w") as fh:
            fh.write("{not json")
        res = self.run_mod()
        self.assertEqual(res.returncode, 1)
        self.assertIn("not valid JSON", res.stderr)
        self.assertEqual(open(self.settings).read(), "{not json")
        self.assertEqual(glob.glob(self.settings + ".bak-*"), [])

    def test_a_non_object_is_refused(self):
        self.link()
        os.makedirs(os.path.dirname(self.settings))
        with open(self.settings, "w") as fh:
            fh.write("[1]")
        self.assertEqual(self.run_mod().returncode, 1)
        self.assertEqual(open(self.settings).read(), "[1]")

    def test_a_second_run_changes_nothing_and_makes_no_backup(self):
        self.link()
        self.run_mod()
        first = open(self.settings).read()
        ignore = open(os.path.join(self.project, ".gitignore")).read()
        res = self.run_mod()
        self.assertIn("unchanged", res.stdout)
        self.assertEqual(open(self.settings).read(), first)
        self.assertEqual(open(os.path.join(self.project, ".gitignore")).read(), ignore)
        self.assertEqual(glob.glob(self.settings + ".bak-*"), [])

    def test_a_stale_value_is_replaced(self):
        self.link()
        os.makedirs(os.path.dirname(self.settings))
        with open(self.settings, "w") as fh:
            json.dump({"autoMemoryDirectory": "/old/place"}, fh)
        self.run_mod()
        self.assertEqual(self.load()["autoMemoryDirectory"], self.want())
        self.assertEqual(len(glob.glob(self.settings + ".bak-*")), 1)


class TestIgnore(MemDirCase):
    def test_gitignore_is_ensured_and_said(self):
        self.link()
        res = self.run_mod()
        self.assertIn(".gitignore", res.stdout)
        lines = open(os.path.join(self.project, ".gitignore")).read().splitlines()
        self.assertIn(".claude/settings.local.json", lines)
        self.assertEqual(git(self.project, "status", "--porcelain", "--untracked-files=all", "--", ".claude").strip(), "")

    def test_an_existing_gitignore_keeps_its_lines_and_gets_no_duplicate(self):
        self.link()
        with open(os.path.join(self.project, ".gitignore"), "w") as fh:
            fh.write("node_modules/\n.claude/settings.local.json\n")
        self.run_mod()
        self.run_mod()
        lines = open(os.path.join(self.project, ".gitignore")).read().splitlines()
        self.assertEqual(lines.count(".claude/settings.local.json"), 1)
        self.assertIn("node_modules/", lines)

    def test_a_backup_file_is_ignored_too(self):
        self.link()
        os.makedirs(os.path.dirname(self.settings))
        with open(self.settings, "w") as fh:
            fh.write("{}")
        self.run_mod()
        self.assertEqual(git(self.project, "status", "--porcelain", "--untracked-files=all", "--", ".claude").strip(), "")


class TestWorktree(MemDirCase):
    def worktree(self, name="wt"):
        wt = os.path.join(self.repo.base, name)
        git(self.project, "worktree", "add", "-q", "-b", name, wt)
        return os.path.realpath(wt)

    def test_a_new_worktree_gets_the_main_repos_memory_dir(self):
        self.link()
        wt = self.worktree()
        res = self.run_mod(repo=wt)
        self.assertEqual(res.returncode, 0, res.stderr)
        data = self.load(os.path.join(wt, ".claude", "settings.local.json"))
        self.assertEqual(data["autoMemoryDirectory"], self.want())            # main's slug, not the worktree's
        self.assertNotEqual(self.want(), os.path.join(self.real, amd.slug(wt), "memory"))
        self.assertEqual(git(wt, "status", "--porcelain", "--untracked-files=all").strip(), "")   # ignored, tree clean

    def test_a_worktree_run_leaves_the_tracked_gitignore_alone(self):
        self.link()
        wt = self.worktree()
        self.run_mod(repo=wt)
        self.assertFalse(os.path.exists(os.path.join(self.project, ".gitignore")))   # .git/info/exclude took it
        self.assertFalse(os.path.exists(os.path.join(wt, ".gitignore")))
        self.assertIn("settings.local.json", open(os.path.join(self.project, ".git", "info", "exclude")).read())

    def test_claude_code_isolation_worktree_under_dot_claude_worktrees_gets_it(self):
        self.link()
        wt = os.path.join(self.project, ".claude", "worktrees", "agent-1")
        os.makedirs(os.path.dirname(wt))
        git(self.project, "worktree", "add", "-q", "-b", "agent-1", wt)
        wt = os.path.realpath(wt)
        self.assertEqual(self.run_mod("--worktrees-only", repo=wt).returncode, 0)
        self.assertEqual(self.load(os.path.join(wt, ".claude", "settings.local.json"))["autoMemoryDirectory"], self.want())

    def test_worktrees_only_leaves_the_main_checkout_alone(self):
        self.link()
        self.assertEqual(self.run_mod("--worktrees-only").returncode, 0)
        self.assertFalse(os.path.exists(self.settings))

    def test_main_and_common_given_by_the_caller_need_no_git_lookup(self):
        self.link()
        wt = self.worktree("known")
        res = self.run_mod("--main", self.project, "--common", os.path.join(self.project, ".git"), repo=wt)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.load(os.path.join(wt, ".claude", "settings.local.json"))["autoMemoryDirectory"], self.want())

    def test_init_memory_dir_flag_does_the_worktree(self):
        self.link()
        wt = self.worktree("flag")
        res = self.repo.run("agent-init.sh", "--memory-dir", wt, env={"CLAUDE_CONFIG_DIR": self.cfg}, cwd=self.project)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.load(os.path.join(wt, ".claude", "settings.local.json"))["autoMemoryDirectory"], self.want())

    def test_init_memory_dir_writes_the_tm_record_only_when_dispatch_says_so(self):
        # resume-keeps-name: dispatch passes --task-manager; a human's plain --memory-dir in a linked worktree writes none
        self.link()
        env = {"CLAUDE_CONFIG_DIR": self.cfg}
        plain = self.worktree("plain-wt")
        res = self.repo.run("agent-init.sh", "--memory-dir", plain, env=env, cwd=self.project)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertFalse(os.path.exists(os.path.join(plain, "agent_state.txt")))
        wt = self.worktree("tm-rec")
        res = self.repo.run("agent-init.sh", "--memory-dir", "--task-manager", wt, env=env, cwd=self.project)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        text = open(os.path.join(wt, "agent_state.txt")).read()
        self.assertIn("LAUNCH tm_tm-rec: tm-pane | task tm-rec | tm-rec Task Manager | since ", text)
        self.repo.run("agent-init.sh", "--memory-dir", "--task-manager", wt, env=env, cwd=self.project)
        self.assertEqual(open(os.path.join(wt, "agent_state.txt")).read(), text)          # once
        res = self.repo.run("agent-init.sh", "--memory-dir", "--task-manager", self.project, env=env, cwd=self.project)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.project, "agent_state.txt")))   # the main repo: none

    def test_the_two_places_that_start_worktrees_call_it(self):
        text = open(os.path.join(BIN, "agent-start.sh")).read()
        self.assertIn('agent_memory_dir.py" apply --repo "$STATE_DIR" --main "$PROJECT_ROOT" --common "$PROJECT_GITDIR"', text)
        self.assertGreater(text.index("memory-symlink-dir:"), text.index("# ---- normal start ----"))   # only the default start path
        self.assertIn("agent-init.sh --memory-dir", open(os.path.join(BIN, "..", "skills", "dispatch", "SKILL.md")).read())


class TestInit(MemDirCase):
    def test_a_plain_init_writes_it_for_the_repo_under_a_symlink(self):
        self.link()
        res = self.repo.run("agent-init.sh", "--no-measure", "--no-branch", env={"CLAUDE_CONFIG_DIR": self.cfg}, cwd=self.project)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.load()["autoMemoryDirectory"], self.want())
        self.assertIn("memory dir: wrote", res.stdout)

    def test_a_plain_init_without_a_symlink_writes_none(self):
        os.makedirs(os.path.join(self.cfg, "projects"))
        res = self.repo.run("agent-init.sh", "--no-measure", "--no-branch", env={"CLAUDE_CONFIG_DIR": self.cfg}, cwd=self.project)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertFalse(os.path.exists(self.settings))


class TestSlug(unittest.TestCase):
    def test_slug_rule(self):
        # the real names seen in ~/.claude/projects: "/" and "." both become "-"
        self.assertEqual(amd.slug("/Users/dev/.orca/bots/lark"), "-Users-dev--orca-bots-lark")
        self.assertEqual(amd.slug("/Users/dev/auto-pipeline"), "-Users-dev-auto-pipeline")
        self.assertEqual(amd.slug("/a/b_c d"), "-a-b-c-d")

    def test_slug_matches_a_real_project_dir_read_only(self):
        proj = os.path.join(os.path.expanduser("~"), ".claude", "projects")
        if not os.path.isdir(proj):
            self.skipTest("no ~/.claude/projects here")
        names = os.listdir(proj)
        known = [r for r in ("/Users/dev/auto-pipeline", "/Users/dev/.orca/bots/lark") if amd.slug(r) in names]
        if not known:
            self.skipTest("none of the known repos has a project dir on this machine")
        self.assertTrue(known)


if __name__ == "__main__":
    unittest.main()
