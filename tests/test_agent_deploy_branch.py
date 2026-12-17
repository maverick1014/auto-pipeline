"""deploy-branch (requirements/deploy-branch.md): prerelease_branch and deploy_branch, one test per example row."""

import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(os.path.dirname(HERE), "bin")
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if BIN not in sys.path:
    sys.path.insert(0, BIN)
from test_agent_promote import PromoteCase  # noqa: E402
import agent_conf  # noqa: E402


def sh(d, *a):
    return subprocess.run(["git", "-C", d] + list(a), check=True, capture_output=True, text=True).stdout.strip()


class TestConfNames(unittest.TestCase):
    """Rows 1, 2, 7, 8: the two names from agent_repo.conf, else origin/HEAD."""

    def repo(self, head="main", conf=""):
        d = tempfile.mkdtemp(prefix="deploybr_")
        self.addCleanup(subprocess.run, ["rm", "-rf", d])
        sh(d, "init", "-q", "-b", head)
        sh(d, "config", "user.email", "t@t")
        sh(d, "config", "user.name", "t")
        sh(d, "commit", "-q", "--allow-empty", "-m", "base")
        sh(d, "update-ref", "refs/remotes/origin/" + head, "HEAD")
        sh(d, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/" + head)
        if conf:
            with open(os.path.join(d, "agent_repo.conf"), "w") as fh:
                fh.write(conf)
        return d

    def names(self, d):
        return agent_conf.prerelease_branch(d), agent_conf.deploy_branch(d)

    def test_none_set_origin_head_main(self):
        self.assertEqual(self.names(self.repo("main")), ("main", "main"))

    def test_none_set_origin_head_master(self):
        self.assertEqual(self.names(self.repo("master")), ("master", "master"))

    def test_default_branch_hits_git_once_per_repo(self):
        """Speed: production_branch and deploy_branch together resolve the default branch with one set of git calls."""
        d = self.repo("main")
        calls = []
        real = subprocess.run

        def counting(cmd, *a, **k):
            calls.append(list(cmd))
            return real(cmd, *a, **k)
        agent_conf.subprocess.run = counting
        try:
            self.assertEqual(self.names(d), ("main", "main"))
            self.assertEqual(self.names(d), ("main", "main"))
        finally:
            agent_conf.subprocess.run = real
        heads = [c for c in calls if "refs/remotes/origin/HEAD" in c]
        self.assertEqual(len(heads), 1, calls)

    def test_both_set(self):
        d = self.repo("main", "prerelease_branch=main\ndeploy_branch=production\n")
        self.assertEqual(self.names(d), ("main", "production"))

    def test_old_key_only_means_both(self):
        self.assertEqual(self.names(self.repo("main", "production_branch=main\n")), ("main", "main"))
        self.assertEqual(self.names(self.repo("main", "production_branch=prod\n")), ("prod", "prod"))

    def test_old_key_stays_the_one_function(self):
        d = self.repo("main", "prerelease_branch=pre\n")
        self.assertEqual(agent_conf.production_branch(d), "pre")
        d = self.repo("main", "production_branch=old\nprerelease_branch=new\n")
        self.assertEqual(agent_conf.production_branch(d), "new")

    def test_only_deploy_set_prerelease_is_the_default(self):
        self.assertEqual(self.names(self.repo("main", "deploy_branch=production\n")), ("main", "production"))

    def test_only_prerelease_set_deploy_is_the_default_branch(self):
        self.assertEqual(self.names(self.repo("main", "prerelease_branch=next\n")), ("next", "main"))

    def test_an_invalid_name_is_left_out_with_a_note(self):
        d = self.repo("main", "prerelease_branch=a b\ndeploy_branch=-x\n")
        self.assertEqual(self.names(d), ("main", "main"))
        notes = agent_conf.repo_conf(d)[1]
        self.assertEqual(len([n for n in notes if "not a valid branch name" in n]), 2, notes)

    def test_a_repeated_key_keeps_the_first_line(self):
        d = self.repo("main", "prerelease_branch=one\nprerelease_branch=two\ndeploy_branch=x\ndeploy_branch=y\n")
        self.assertEqual(self.names(d), ("one", "x"))

    def test_prerelease_branch_is_an_unsafe_conf_key(self):
        import agent_level
        self.assertFalse(agent_level.conf_key_safe("prerelease_branch"))

    def test_the_deploy_line(self):
        self.assertEqual(agent_conf.deploy_line("main", "main"), "published to main (= deployed)")
        self.assertEqual(agent_conf.deploy_line("main", "production"),
                         "published to main, not deployed: merge main into production")

    def test_the_settings_script_shows_both(self):
        d = self.repo("main", "prerelease_branch=main\ndeploy_branch=production\n")
        r = subprocess.run([os.path.join(BIN, "agent-settings.sh"), "branches", d], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("prerelease_branch  main", r.stdout)
        self.assertIn("deploy_branch      production", r.stdout)


class TestBoardNote(unittest.TestCase):
    """The board says published, not deployed, while the deploy branch is behind the prerelease branch."""

    def board(self, d):
        r = subprocess.run([sys.executable, os.path.join(BIN, "agent_board.py"), "--root", d, "--state-dir", d,
                            "--cwd", d, "--now", "2026-12-17 10:00"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="deploybr_board_")
        self.addCleanup(subprocess.run, ["rm", "-rf", self.d])
        origin = os.path.join(self.d, "origin.git")
        self.w = os.path.join(self.d, "w")
        subprocess.run(["git", "init", "-q", "--bare", origin], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", self.w], check=True)
        for k, v in (("user.email", "t@t"), ("user.name", "t")):
            sh(self.w, "config", k, v)
        sh(self.w, "remote", "add", "origin", origin)
        sh(self.w, "commit", "-q", "--allow-empty", "-m", "base")
        sh(self.w, "push", "-q", "origin", "main:main", "main:production")

    def conf(self, text):
        with open(os.path.join(self.w, "agent_repo.conf"), "w") as fh:
            fh.write(text)

    def test_deploy_behind_says_not_deployed(self):
        self.conf("prerelease_branch=main\ndeploy_branch=production\n")
        self.assertNotIn("not deployed", self.board(self.w))
        sh(self.w, "commit", "-q", "--allow-empty", "-m", "published")
        sh(self.w, "push", "-q", "origin", "main")
        self.assertIn("published to main, not deployed: merge main into production", self.board(self.w))
        sh(self.w, "push", "-q", "origin", "main:production")
        self.assertNotIn("not deployed", self.board(self.w))

    def test_the_default_deploy_branch_counts_too(self):
        """prerelease_branch=main, deploy_branch not set, origin/HEAD = production: the effective deploy branch differs."""
        sh(self.w, "update-ref", "refs/remotes/origin/production", "HEAD")
        sh(self.w, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/production")
        self.conf("prerelease_branch=main\n")
        sh(self.w, "commit", "-q", "--allow-empty", "-m", "published")
        sh(self.w, "push", "-q", "origin", "main")
        sh(self.w, "fetch", "-q", "origin")
        self.assertIn("published to main, not deployed: merge main into production", self.board(self.w))

    def test_same_branch_or_nothing_set_says_nothing(self):
        sh(self.w, "commit", "-q", "--allow-empty", "-m", "published")
        sh(self.w, "push", "-q", "origin", "main")
        self.assertNotIn("not deployed", self.board(self.w))
        self.conf("prerelease_branch=main\ndeploy_branch=main\n")
        self.assertNotIn("not deployed", self.board(self.w))


class TestTextsNameThePrereleaseBranch(unittest.TestCase):
    def read(self, *parts):
        with open(os.path.join(os.path.dirname(HERE), *parts)) as fh:
            return fh.read()

    def test_the_merge_brief_takes_the_prerelease_branch_from_the_branches_line(self):
        text = self.read("skills", "merge", "SKILL.md")
        self.assertIn("agent-settings.sh branches`, never the deploy branch", text)
        self.assertNotIn("production branch: <production_branch of agent_repo.conf", text)
        self.assertIn("never the deploy branch", self.read("agents", "merge-deputy.md"))


class TestShareWarnsOnTheDeployBranch(unittest.TestCase):
    def test_the_data_branch_warning_compares_with_the_deploy_branch(self):
        import agent_share
        d = tempfile.mkdtemp(prefix="deploybr_share_")
        self.addCleanup(subprocess.run, ["rm", "-rf", d])
        sh(d, "init", "-q", "-b", "main")
        with open(os.path.join(d, "agent_repo.conf"), "w") as fh:
            fh.write("prerelease_branch=main\ndeploy_branch=production\n")
        self.assertEqual(agent_share.production_branch(d), "main")
        self.assertEqual(agent_share.deploy_branch(d), "production")


class DeployCase(PromoteCase):
    def conf(self, text):
        self.commit_wb({"agent_repo.conf": text}, "repo conf")      # committed: a branch switch keeps it

    def make_production(self):
        self.git("push", "-q", "origin", "main:refs/heads/production")

    def branch_from_main(self, name):
        self.git("switch", "-q", "-c", name, "origin/main")
        self.put("src/total.py", "t = 1\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "work on " + name)
        self.git("push", "-q", "-u", "origin", name)
        self.git("switch", "-q", self.wb)
        return name

    def deploy(self, *extra):
        return self.pr("--deploy", "--owner-quote", "yes deploy main to production",
                       "--means", "deploy main to production", *extra)

    def origin_sha(self, ref):
        self.git("fetch", "-q", "origin")
        return self.git("rev-parse", "origin/" + ref)


class TestPublishLine(DeployCase):
    def test_none_set_says_published_and_deployed(self):
        self.green()
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.origin_sha("main"), self.tip)
        self.assertIn("published to main (= deployed)", r.stdout.splitlines())

    def test_both_main_says_the_same(self):
        self.conf("prerelease_branch=main\ndeploy_branch=main\n")
        self.green()
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("published to main (= deployed)", r.stdout.splitlines())

    def test_differing_says_not_deployed(self):
        self.make_production()
        before = self.origin_sha("production")
        self.conf("prerelease_branch=main\ndeploy_branch=production\n")
        self.green()
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.origin_sha("main"), self.tip)
        self.assertEqual(self.origin_sha("production"), before, "a publish never touches the deploy branch")
        self.assertIn("published to main, not deployed: merge main into production", r.stdout.splitlines())

    def test_old_key_only_works_as_both(self):
        self.conf("production_branch=main\n")
        self.green()
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("published to main (= deployed)", r.stdout.splitlines())


class TestTargetIsTheDeployBranch(DeployCase):
    def test_a_task_targeting_the_deploy_branch_is_refused(self):
        self.make_production()
        self.conf("prerelease_branch=main\ndeploy_branch=production\n")
        b = self.branch_from_main("feat-d")
        before = (self.origin_sha("main"), self.origin_sha("production"))
        r = self.pr("--task", b, "--branch", b, "--target", "production")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("refused: tasks never merge into the deploy branch (production); target the prerelease "
                      "branch (main)", r.stdout)
        self.assertEqual((self.origin_sha("main"), self.origin_sha("production")), before)

    def test_a_task_targeting_another_branch_is_refused(self):
        self.conf("prerelease_branch=main\ndeploy_branch=production\n")
        b = self.branch_from_main("feat-e")
        r = self.pr("--task", b, "--branch", b, "--target", "elsewhere")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("refused: the target is the prerelease branch (main), not elsewhere", r.stdout)

    def test_the_prerelease_target_is_fine(self):
        self.conf("prerelease_branch=main\ndeploy_branch=production\n")
        b = self.branch_from_main("feat-f")
        self.ready_direct(b, b)
        r = self.pr("--task", b, "--branch", b, "--target", "main")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("published to main, not deployed: merge main into production", r.stdout.splitlines())


class TestDeploy(DeployCase):
    def setUp(self):
        super().setUp()
        self.make_production()
        self.conf("prerelease_branch=main\ndeploy_branch=production\n")

    def test_a_verified_yes_fast_forwards_production(self):
        self.green()
        self.assertEqual(self.promote().returncode, 0)
        main = self.origin_sha("main")
        r = self.deploy()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.origin_sha("production"), main)
        self.assertIn("deployed: main -> production (%s)" % main[:7], r.stdout.splitlines())

    def test_a_diverged_production_gets_a_merge_commit_never_a_force(self):
        self.green()
        self.assertEqual(self.promote().returncode, 0)
        self.git("switch", "-q", "-c", "hot", "origin/production")
        self.put("hotfix.txt", "h\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "hotfix on production")
        self.git("push", "-q", "origin", "hot:production")
        old = self.origin_sha("production")
        self.git("switch", "-q", self.wb)
        r = self.deploy()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        new = self.origin_sha("production")
        self.assertNotEqual(new, old)
        parents = self.git("rev-list", "--parents", "-n", "1", new).split()[1:]
        self.assertEqual(sorted(parents), sorted([old, self.origin_sha("main")]))
        self.assertEqual(subprocess.run(["git", "-C", self.repo.dir, "merge-base", "--is-ancestor", old, new]).returncode, 0)

    def test_no_yes_is_refused_in_one_line(self):
        self.green()
        self.assertEqual(self.promote().returncode, 0)
        before = self.origin_sha("production")
        r = self.pr("--deploy")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(r.stdout.strip().splitlines(),
                         ["refused: deploy needs the owner's verified yes: --owner-quote \"<words>\" --means \"<action>\""])
        self.assertEqual(self.origin_sha("production"), before)

    def test_words_that_do_not_verify_are_refused(self):
        self.green()
        self.assertEqual(self.promote().returncode, 0)
        before = self.origin_sha("production")
        self.verified(False)
        r = self.deploy()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("refused: the owner's words were not verified", r.stdout)
        self.assertEqual(self.origin_sha("production"), before)

    def test_already_deployed_changes_nothing(self):
        r = self.deploy()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("nothing to deploy: production already has main", r.stdout)

    def test_the_same_branch_has_nothing_to_deploy(self):
        self.conf("prerelease_branch=main\ndeploy_branch=main\n")
        r = self.deploy()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("nothing to deploy: main is both the prerelease and the deploy branch", r.stdout)

    def test_the_same_branch_needs_no_words(self):
        self.conf("prerelease_branch=main\ndeploy_branch=main\n")
        r = self.pr("--deploy")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("nothing to deploy: main is both the prerelease and the deploy branch", r.stdout)

    def test_deploy_takes_no_sync(self):
        r = self.pr("--deploy", "--sync")
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
