"""requirements/relay-verify.md 7 (hardening), TELL b7167b35 (from the pack-dual review): the guard also blocks agent
writes to pack-dual's stand-down marker <git common dir>/agent_plugin_live_* (a packed agent could touch it to switch
off the packed guard where the plugin is not loaded). Any write target whose file name starts with
"agent_plugin_live_" is blocked, whatever folder or shell form names it; reading it stays allowed.
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_hardening import ProtectedCase  # noqa: E402


class TestGuardBlocksTheLiveMarker(ProtectedCase):

    def marker(self):
        return os.path.join(self.repo.dir, ".git", "agent_plugin_live_m1")

    def test_write_tools(self):
        self.assertBlocked(self.tool("Write", {"file_path": self.marker(), "content": "x"}))
        self.assertBlocked(self.tool("Edit", {"file_path": self.marker(), "old_string": "a", "new_string": "b"}))

    def test_bash_writes(self):
        for cmd in ("touch .git/agent_plugin_live_m1",
                    "touch %s" % self.marker(),
                    'echo 1 > "$(git rev-parse --git-common-dir)/agent_plugin_live_m1"',
                    "printf x >> ../main/.git/agent_plugin_live_abc",
                    "cp /dev/null .git/agent_plugin_live_x",
                    "rm -f .git/agent_plugin_live_m1"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_reads_are_allowed(self):
        for cmd in ("ls .git/agent_plugin_live_*", "cat .git/agent_plugin_live_m1",
                    "test -f .git/agent_plugin_live_m1 && echo live"):
            with self.subTest(cmd=cmd):
                self.assertAllowed(self.bash(cmd))


if __name__ == "__main__":
    unittest.main()
