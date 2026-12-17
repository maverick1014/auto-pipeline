"""DIFF SCAN privacy part (public-repo-privacy-scan): private names never go into a public repo. Fake names only."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin")
if BIN not in sys.path:
    sys.path.insert(0, BIN)
import agent_privacy_scan as ps  # noqa: E402

SIBLING = "zork-sibling-app"
MEMORY = "zork-memory-note.md"


def git(d, *a):
    return subprocess.run(["git", "-C", d] + list(a), check=True, capture_output=True, text=True).stdout


class PrivacyCase(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="privscan_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "Users", "fakeowner")
        self.repo = os.path.join(self.home, "work", "thisrepo")
        os.makedirs(self.repo)
        os.makedirs(os.path.join(self.home, "work", SIBLING, ".git"))
        mem = os.path.join(self.home, ".claude", "projects", "p1", "memory")
        os.makedirs(mem)
        with open(os.path.join(mem, MEMORY), "w") as fh:
            fh.write("x\n")
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "t@t")
        git(self.repo, "config", "user.name", "t")
        git(self.repo, "remote", "add", "origin", "https://example.invalid/fake/thisrepo.git")
        bindir = os.path.join(self.tmp, "bin")
        os.makedirs(bindir)
        self.gh = os.path.join(bindir, "gh")
        self.set_gh("PUBLIC")
        self.env = dict(os.environ, HOME=self.home, AGENT_PRIVACY_GH=self.gh)
        self.env.pop("CLAUDE_CONFIG_DIR", None)

    def set_gh(self, vis):
        with open(self.gh, "w") as fh:
            fh.write("#!/bin/sh\necho '{\"visibility\":\"%s\"}'\n" % vis)
        os.chmod(self.gh, 0o755)

    def find(self, text, conf=None, env=None):
        added = {"doc.md": [(1, text)]}
        return ps.diff_findings(self.repo, self.repo, conf or {}, added, env or self.env)


class TestExamples(PrivacyCase):
    def test_a_sibling_repo_name_is_flagged_and_cut(self):
        got = self.find("see the %s repo for more" % SIBLING)
        self.assertEqual(got, ["privacy: doc.md:1 repo name zor…"])
        self.assertNotIn(SIBLING, "".join(got))

    def test_a_memory_file_name_is_flagged(self):
        self.assertEqual(self.find("notes live in %s" % MEMORY), ["privacy: doc.md:1 memory file zor…"])

    def test_a_home_path_outside_the_repo_is_flagged(self):
        got = self.find("run %s/elsewhere/tool.sh now" % self.home)
        self.assertEqual(got, ["privacy: doc.md:1 home path els…"])

    def test_a_home_path_inside_the_repo_passes(self):
        self.assertEqual(self.find("edit %s/bin/x.py" % self.repo), [])

    def test_settings_allow_line_and_status_line_are_flagged(self):
        self.assertEqual(len(self.find('    "Bash(git status:*)",')), 1)
        self.assertEqual(len(self.find('"status' + 'Line": {"type": "command", "command": "x"}')), 1)

    def test_ceo_repos_and_private_names_facts_are_flagged(self):
        conf = {"ceo_repos": "/nowhere/fake-ceo-one,/nowhere/fake-ceo-two", "private_names": "fake-secret-proj"}
        for word in ("fake-ceo-two", "fake-secret-proj"):
            self.assertEqual(len(self.find("about %s" % word, conf)), 1, word)

    def test_a_longer_word_around_the_name_is_not_a_hit(self):
        self.assertEqual(self.find("the %s-extra thing" % SIBLING), [])

    def test_a_private_origin_is_not_scanned(self):
        self.set_gh("PRIVATE")
        self.assertEqual(self.find("see %s" % SIBLING), [])

    def test_gh_missing_is_scanned(self):
        env = dict(self.env, AGENT_PRIVACY_GH=os.path.join(self.tmp, "no-such-gh"))
        self.assertEqual(len(self.find("see %s" % SIBLING, env=env)), 1)

    def test_gh_failing_is_scanned_and_not_cached(self):
        with open(self.gh, "w") as fh:
            fh.write("#!/bin/sh\nexit 1\n")
        self.assertEqual(len(self.find("see %s" % SIBLING)), 1)
        self.set_gh("PRIVATE")
        self.assertEqual(self.find("see %s" % SIBLING), [])

    def test_the_answer_is_cached_one_day(self):
        self.set_gh("PRIVATE")
        self.assertEqual(self.find("see %s" % SIBLING), [])
        env = dict(self.env, AGENT_PRIVACY_GH=os.path.join(self.tmp, "no-such-gh"))
        self.assertEqual(self.find("see %s" % SIBLING, env=env), [])
        self.assertTrue(ps.is_public(self.repo, env, now=10 ** 12))

    def test_no_origin_is_not_scanned(self):
        git(self.repo, "remote", "remove", "origin")
        self.assertEqual(self.find("see %s" % SIBLING), [])

    def test_privacy_allow_passes(self):
        self.assertEqual(self.find("see %s" % SIBLING, {"privacy_allow": "other, %s" % SIBLING.upper()}), [])
        self.assertEqual(self.find("in %s" % MEMORY, {"privacy_allow": MEMORY}), [])


class TestReviewItems(PrivacyCase):
    def test_1_a_permission_rule_with_a_home_path_is_flagged_unless_claude(self):
        self.assertEqual(len(self.find("allow `Bash(~/elsewhere/x)` first")), 1)
        self.assertEqual(len(self.find("allow `Read(%s/elsewhere/**)` first" % self.home)), 1)
        self.assertEqual(self.find("allow `Bash(~/.claude/plugins/cache/x/bin/tool.sh:*)` first"), [])

    def test_3_only_tilde_forms_of_claude_are_exempt(self):
        self.assertEqual(len(self.find("see %s/.claude/plugins/x" % self.home)), 1)
        self.assertEqual(self.find("see ~/.claude/plugins/x and $HOME/.claude/y"), [])

    def test_3_a_name_under_an_exempt_path_is_still_found(self):
        got = self.find("see ~/.claude/projects/-Users-fakeowner-%s/x" % SIBLING)
        self.assertEqual(len(got), 1, got)
        self.assertIn("repo name", got[0])

    def test_4_the_plugin_own_folders_pass_and_are_one_constant(self):
        for p in ("$HOME/.auto-pipeline/ceo.log", "~/.cache/agent-city/x", "$HOME/.cache/agent-city", "~/.local/bin/y"):
            self.assertEqual(self.find("see " + p), [], p)
        self.assertIn(".auto-pipeline", ps.OWN_FOLDERS)
        self.assertEqual(len(self.find("see ~/.cache/other-thing/x")), 1)
        self.assertEqual(len(self.find("see %s/.auto-pipeline/ceo.log" % self.home)), 1)
        self.assertEqual(len(self.find("see ~/.auto-pipelinex/y")), 1)
        self.assertEqual(len(self.find("see ~/.auto-pipeline/%s/y" % SIBLING)), 1)

    def test_2_every_name_in_a_printed_path_is_cut(self):
        os.makedirs(os.path.join(self.home, "work", "zork-second-app", ".git"))
        added = {"docs/%s/%s/n.md" % (SIBLING, "zork-second-app"): [(1, "see %s" % SIBLING)]}
        got = ps.diff_findings(self.repo, self.repo, {}, added, self.env)
        self.assertTrue(got)
        for line in got:
            self.assertNotIn("zork-sibling-app", line)
            self.assertNotIn("zork-second-app", line)
        self.assertTrue(any(":1 repo name" in l for l in got), got)

    def test_2_tilde_and_home_var_paths_outside_claude_are_flagged(self):
        self.assertEqual(self.find("run ~/elsewhere/tool.sh now"), ["privacy: doc.md:1 home path els…"])
        self.assertEqual(self.find("run $HOME/elsewhere/tool.sh now"), ["privacy: doc.md:1 home path els…"])
        self.assertEqual(self.find("run ${HOME}/elsewhere/tool.sh now"), ["privacy: doc.md:1 home path els…"])
        self.assertEqual(self.find("edit ~/work/thisrepo/bin/x.py"), [])

    def test_3_private_names_come_from_untracked_places(self):
        self.assertEqual(self.find("about fake-setting-one"), [])
        path = os.path.join(self.home, ".claude", "settings.json")   # the temp HOME, never the real settings
        with open(path, "w") as fh:
            json.dump({"pluginConfigs": {"auto-pipeline@auto-pipeline": {"options":
                       {"private_names": "fake-setting-one, fake-setting-two"}}}}, fh)
        self.assertEqual(len(self.find("about fake-setting-one")), 1)
        self.assertEqual(len(self.find("about fake-setting-two")), 1)

    def test_3_the_retired_files_are_not_read(self):
        with open(os.path.join(self.repo, "agent.conf"), "w") as fh:
            fh.write("private_names=fake-retired-one\n")
        user = os.path.join(self.tmp, "user.conf")
        with open(user, "w") as fh:
            fh.write("private_names=fake-retired-two\n")
        env = dict(self.env, AUTO_PIPELINE_USER_CONF=user)
        self.assertEqual(self.find("about fake-retired-one", env=env), [])
        self.assertEqual(self.find("about fake-retired-two", env=env), [])

    def test_3_names_in_the_tracked_repo_conf_still_work_and_warn_once(self):
        import contextlib
        import io
        ps._WARNED[:] = []
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(len(self.find("about fake-old-name", {"private_names": "fake-old-name"})), 1)
            self.assertEqual(len(self.find("about fake-old-name", {"private_names": "fake-old-name"})), 1)
        self.assertEqual(err.getvalue().count("private_names is in the tracked"), 1, err.getvalue())
        self.assertIn("plugin setting Private names", err.getvalue())

    def test_4_second_level_siblings_and_other_remotes_are_flagged(self):
        os.makedirs(os.path.join(self.home, "work", "group", "zork-deep-app", ".git"))
        self.assertEqual(len(self.find("see zork-deep-app")), 1)
        git(self.repo, "remote", "add", "upstream", "git@example.invalid:fake/zork-remote-app.git")
        self.assertEqual(len(self.find("see zork-remote-app")), 1)

    def test_5_a_three_char_name_is_masked(self):
        got = self.find("see abc now", {"private_names": "abc"})
        self.assertEqual(got, ["privacy: doc.md:1 repo name a…"])
        self.assertNotIn("abc", "".join(got))

    def test_6_a_new_file_path_is_scanned_and_cut(self):
        added = {"docs/%s/notes.md" % SIBLING: [(1, "clean text")]}
        got = ps.diff_findings(self.repo, self.repo, {}, added, self.env)
        self.assertEqual(len(got), 1, got)
        self.assertNotIn(SIBLING, got[0])
        self.assertIn("repo name", got[0])


class TestThroughAgentLevel(PrivacyCase):
    def level(self, text, conf=""):
        with open(os.path.join(self.repo, "agent_repo.conf"), "w") as fh:
            fh.write("version=1\n" + conf)
        with open(os.path.join(self.repo, "seed.txt"), "w") as fh:
            fh.write("seed\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        git(self.repo, "tag", "base")
        with open(os.path.join(self.repo, "doc.md"), "w") as fh:
            fh.write(text + "\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "doc")
        return subprocess.run([os.path.join(BIN, "agent-level.sh"), "check", "--base", "base"], cwd=self.repo,
                              env=self.env, capture_output=True, text=True, input="", timeout=90)

    def test_diff_scan_fails_on_a_finding_and_names_it(self):
        r = self.level("see %s" % SIBLING)
        self.assertIn("DIFF SCAN: 1 finding", r.stdout, r.stdout + r.stderr)
        self.assertIn("privacy: doc.md:1 repo name zor…", r.stdout)
        self.assertNotIn(SIBLING, r.stdout)

    def test_privacy_allow_fact_clears_it(self):
        r = self.level("see %s" % SIBLING, "privacy_allow=%s\n" % SIBLING)
        self.assertIn("DIFF SCAN: 0 findings", r.stdout, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
