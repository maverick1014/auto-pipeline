"""Tests of hub-repo-mode slice 6 (requirements/hub-repo-mode.md): the facts of a managed repo.

The gate facts (agent_conf.repo_conf: build_cmd, related_cmd, ...; the prerelease branch) of a managed repo come from its
own agent_repo.conf; with none, from <hub>/managed/<name>.conf. Only for a session of the hub (CLAUDE_PROJECT_DIR is the
hub); any other session reads the repo's own file only, as before.
"""

import os
import subprocess
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import ScriptCase  # noqa: E402
from test_agent_child_repo import git, load, put_conf  # noqa: E402


class FactsCase(ScriptCase):
    def setUp(self):
        super().setUp()
        self.hub = self.repo.dir
        self.mgd = os.path.join(self.repo.base, "mgd")
        os.mkdir(self.mgd)
        self.repo.git_init(self.mgd)
        put_conf(self.hub, "managed_repos=mgd:%s" % self.mgd)
        os.makedirs(os.path.join(self.hub, "managed"))
        with open(os.path.join(self.hub, "managed", "mgd.conf"), "w") as fh:
            fh.write("build_cmd=hub-build\nrelated_cmd=hub-related\nprerelease_branch=staging\n")
        self.wt = os.path.join(self.repo.base, "wt-mgd")
        git(self.mgd, "worktree", "add", "-q", "-b", "hub-t", self.wt)
        self.conf = load(self.repo.plugin_bin, "agent_conf")

    def facts(self, root, hub=True):
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        if hub:
            env["CLAUDE_PROJECT_DIR"] = self.hub
        with mock.patch.dict(os.environ, env, clear=True):
            return self.conf.repo_conf(root)[0]

    def branch(self, root, hub=True):
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        if hub:
            env["CLAUDE_PROJECT_DIR"] = self.hub
        with mock.patch.dict(os.environ, env, clear=True):
            return self.conf.production_branch(root)


class TestManagedFacts(FactsCase):
    def test_no_own_conf_reads_the_hub_file(self):
        f = self.facts(self.mgd)
        self.assertEqual((f.get("build_cmd"), f.get("related_cmd")), ("hub-build", "hub-related"))

    def test_a_worktree_of_the_managed_repo_reads_it_too(self):
        self.assertEqual(self.facts(self.wt).get("build_cmd"), "hub-build")

    def test_the_own_conf_wins(self):
        put_conf(self.mgd, "build_cmd=own-build")
        self.assertEqual(self.facts(self.mgd).get("build_cmd"), "own-build")
        self.assertIsNone(self.facts(self.mgd).get("related_cmd"))     # no mixing of the two files

    def test_the_prerelease_branch_comes_from_the_hub_file_too(self):
        self.assertEqual(self.branch(self.mgd), "staging")

    def test_without_the_hub_the_repo_has_no_facts(self):
        self.assertIsNone(self.facts(self.mgd, hub=False).get("build_cmd"))

    def test_an_unlisted_repo_gets_nothing(self):
        put_conf(self.hub, "managed_repos=", mode="w")
        self.assertIsNone(self.facts(self.mgd).get("build_cmd"))

    def test_no_hub_file_no_facts_and_no_error(self):
        os.remove(os.path.join(self.hub, "managed", "mgd.conf"))
        self.assertIsNone(self.facts(self.mgd).get("build_cmd"))


if __name__ == "__main__":
    unittest.main()
