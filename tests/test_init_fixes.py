"""init-fixes: three faults the end-to-end terminal test found.

EXAMPLES TEST, written before the code. Every test runs on a temp HOME and a temp repo; the real
~/.claude/settings.json is never read or written.

1. init for a new repo keeps the (init) environment entries of earlier repos (merge, never drop, no duplicate).
2. init ignores .claude/worktrees/ in a fresh repo.
3. an empty core_paths= in agent_repo.conf gives no "not valid" warning.
"""

import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin"))
from scripthelp import ScriptCase, ScriptRepo  # noqa: E402


class InitFixes(ScriptCase):
    def setUp(self):
        self.repo = ScriptRepo(init_project=False)
        self.addCleanup(self.repo.cleanup)
        self.project = self.repo.dir
        self.repo.git_init(self.project)
        subprocess.run(["git", "-C", self.project, "remote", "add", "origin", "git@github.com:org-c/repo-c.git"],
                       check=True, capture_output=True)
        self.home = self.repo.fake_home()
        self.cfg = os.path.join(self.home, ".claude")
        os.makedirs(self.cfg, exist_ok=True)
        self.path = os.path.join(self.cfg, "settings.json")

    def env_lines(self):
        with open(self.path) as fh:
            return json.load(fh)["autoMode"]["environment"]

    def seed(self):
        data = {"theme": "dark", "autoMode": {"environment": [
            "$defaults", "my own line",
            "### auto-pipeline init",
            "**Source control (init)**: GitHub. Trusted orgs: `org-a`, `org-b`. Trusted repos: `org-a/repo-a`, `org-b/repo-b`. "
            "Pushing to these remotes is normal daily work; other orgs and users and public gists or pastes are outside the trust boundary.",
            "**Local repos (init)**: /work/repo-a, /work/repo-b, plus their .claude/worktrees.",
            "**Machines (init)**: this machine, and the connected Orca environment `pc2` (reached only through orca --environment). All are the owner's own machines.",
        ]}}
        with open(self.path, "w") as fh:
            fh.write(json.dumps(data, indent=2) + "\n")

    def init(self):
        return self.repo.run("agent-init.sh", "--user-settings", "yes", "--repo", self.project,
                             env={"AGENT_RUNTIME": "plain"}, cwd=self.project)

    def test_earlier_repos_kept(self):
        self.seed()
        self.assertEqual(self.init().returncode, 0)
        text = "\n".join(self.env_lines())
        for need in ("org-a", "org-b", "org-c", "org-a/repo-a", "org-b/repo-b", "org-c/repo-c",
                     "/work/repo-a", "/work/repo-b", self.project, "`pc2`", "my own line"):
            self.assertIn(need, text)
        with open(self.path) as fh:
            self.assertEqual(json.load(fh)["theme"], "dark")

    def test_twice_no_duplicate(self):
        self.seed()
        self.init()
        first = self.env_lines()
        self.init()
        self.assertEqual(self.env_lines(), first)
        src = [l for l in first if l.startswith("**Source control (init)**")][0]
        self.assertEqual(src.count("`org-c/repo-c`"), 1)
        self.assertEqual(src.count("`org-a`"), 1)

    def test_worktrees_ignored(self):
        r = self.repo.run("agent-init.sh", "--no-measure", "--no-branch", self.project, cwd=self.project)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(os.path.join(self.project, ".gitignore")) as fh:
            self.assertIn(".claude/worktrees/", fh.read().splitlines())

    def test_empty_core_paths_no_warning(self):
        import agent_conf
        with open(os.path.join(self.project, "agent_repo.conf"), "w") as fh:
            fh.write("version=1\ncore_paths=\n")
        conf, notes = agent_conf.repo_conf(self.project)
        self.assertEqual([n for n in notes if "core_paths" in n], [], notes)


if __name__ == "__main__":
    unittest.main()
