"""requirements/relay-verify.md 7, review fixes 3, 5, 8 (PR/CORE REVIEW of 225f0bb): more spellings of an agent
write into a protected path are blocked (a transcript dir, the plugin cache, a pack bin, the CEO registry, the
pack-dual live marker).

CONTRACT
- Fix 3: file names on macOS ignore case: a protected path matches whatever its upper/lower case
  (~/.Auto-Pipeline/CEO.JSON, ~/.CLAUDE/plugins/..., .Claude/Auto-Pipeline/bin/...), in the Write/Edit tools and in
  Bash, and the shell fast path lets none of them past without the python check.
- Fix 5: the inner command of bash -c / sh -c / zsh -c / eval is checked like the command itself; curl -o/--output,
  wget -O, rsync and install name write targets; a `cd <dir> &&` (or `;`) prefix moves the folder relative targets
  are read from; a write target that holds a shell variable or a command substitution which the guard cannot expand
  is blocked when the command also names a protected folder (".auto-pipeline", "/projects/", "/plugins/",
  ".claude/auto-pipeline/bin", "agent_plugin_live_") anywhere.
  Interpreters (python3 -c, node -e, perl -e) writing files stay out of reach: the guard is best effort there, and
  rules/ceo.md and requirements/relay-verify.md say so.
- Fix 8: a pack bin is any path with /.claude/auto-pipeline/bin/ in it, not only the one of this repo.
- Reads stay allowed in every form.
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from test_hardening import ProtectedCase  # noqa: E402


class TestCaseSpellings(ProtectedCase):

    def test_write_tools(self):
        for path in (os.path.join(self.fakehome, ".Auto-Pipeline", "CEO.JSON"),
                     os.path.join(self.fakehome, ".auto-pipeline", "Ceo.json"),
                     self.transcript().replace("/projects/", "/Projects/"),
                     self.cache_file().replace("/plugins/", "/PLUGINS/"),
                     self.pack_bin().replace("/.claude/auto-pipeline/", "/.Claude/Auto-Pipeline/"),
                     os.path.join(self.repo.dir, ".git", "AGENT_PLUGIN_LIVE_m1")):
            with self.subTest(path=path):
                self.assertBlocked(self.tool("Write", {"file_path": path, "content": "x"}))

    def test_bash(self):
        for cmd in ("echo '{}' > ~/.Auto-Pipeline/CEO.JSON",
                    "touch .Claude/Auto-Pipeline/bin/agent-file.sh",
                    "rm -f .git/Agent_Plugin_Live_m1"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))


class TestShellForms(ProtectedCase):

    def test_inner_commands(self):
        for cmd in ("bash -c 'echo {} > ~/.auto-pipeline/ceo.json'",
                    'sh -c "touch .git/agent_plugin_live_m1"',
                    "zsh -c 'rm -rf .claude/auto-pipeline/bin'",
                    "eval 'echo x >> ~/.auto-pipeline/ceo.json'"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_download_and_copy_tools(self):
        for cmd in ("curl -s -o ~/.auto-pipeline/ceo.json https://example.invalid/x",
                    "curl --output=$HOME/.auto-pipeline/ceo.json https://example.invalid/x",
                    "wget -O .claude/auto-pipeline/bin/agent-file.sh https://example.invalid/x",
                    "rsync -a /tmp/x/ ~/.auto-pipeline/",
                    "install -m 755 /tmp/x .claude/auto-pipeline/bin/agent-file.sh"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_a_cd_prefix(self):
        for cmd in ("cd ~/.auto-pipeline && echo {} > ceo.json",
                    "cd .claude/auto-pipeline/bin; rm agent-file.sh",
                    "cd .git && touch agent_plugin_live_m1"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_a_variable_target_next_to_a_protected_folder(self):
        for cmd in ("d=~/.auto-pipeline; echo {} > $d/ceo.json",
                    'f="$HOME/.auto-pipeline/ceo.json"; printf x > "$f"',
                    'g=$(git rev-parse --git-common-dir); touch "$g/agent_plugin_live_m1"'):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_another_repos_pack_bin(self):
        other = os.path.join(os.path.dirname(self.repo.dir), "other-repo", ".claude", "auto-pipeline", "bin", "x.sh")
        self.assertBlocked(self.tool("Write", {"file_path": other, "content": "x"}))
        self.assertBlocked(self.bash("echo x > %s" % other))

    def test_reads_stay_allowed(self):
        for cmd in ("bash -c 'cat ~/.auto-pipeline/ceo.json'",
                    "cd ~/.auto-pipeline && cat ceo.json",
                    "d=~/.auto-pipeline; cat $d/ceo.json",
                    "curl -s https://example.invalid/x | head -1",
                    "rsync -a ~/.auto-pipeline/ /tmp/backup-x/",
                    "ls ~/.Claude/projects/"):
            with self.subTest(cmd=cmd):
                self.assertAllowed(self.bash(cmd))

    def test_ordinary_variable_writes_stay_allowed(self):
        for cmd in ('d=/tmp/x; echo hi > "$d/out.txt"', 'echo hi > "$TMPDIR/y"', "cd /tmp && echo hi > a.txt"):
            with self.subTest(cmd=cmd):
                self.assertAllowed(self.bash(cmd))


class TestTheLimitIsWritten(unittest.TestCase):

    def test_ceo_rules_and_requirement_say_best_effort(self):
        for rel in (("rules", "ceo.md"), ("requirements", "relay-verify.md")):
            with open(os.path.join(ROOT, *rel), encoding="utf-8") as fh:
                text = fh.read()
            with self.subTest(file="/".join(rel)):
                self.assertIn("best effort", text)
                self.assertIn("interpreter", text)


if __name__ == "__main__":
    unittest.main()
