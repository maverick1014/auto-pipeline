"""self-audit-2026-12-17: each function removed as dead code (zero callers) has no reference left in the repo.
A name listed here must never come back without a caller; add a caller and drop the name from REMOVED.
Only tracked files are read (the list of tracked files at ROOT), so worktrees and untracked files never count."""
import os
import re
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SELF = os.path.abspath(__file__)
AUDIT = os.path.join(ROOT, "requirements", "self-audit-2026-12-17.md")  # the audit names them on purpose

REMOVED = {
    "bin/agent_conf.py": ["_split_items"],
    "bin/agent_level.py": ["pkg_roots"],
    "bin/agent_model.py": ["read_seen"],
    "bin/agent_owner_order.py": ["canonical_line", "question_stands"],
    "bin/agent-start.sh": ["line_bytes", "text_bytes"],
}


def repo_files():
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    for rel in out.decode("utf-8", "replace").split("\0"):
        path = os.path.join(ROOT, rel)
        if rel and path not in (SELF, AUDIT) and os.path.isfile(path) and not os.path.islink(path) \
                and os.path.getsize(path) < 3000000:
            yield path


class DeadCodeRemoved(unittest.TestCase):
    def test_no_reference_left(self):
        texts = []
        for path in repo_files():
            try:
                with open(path, encoding="utf-8", errors="ignore") as fh:
                    texts.append((path, fh.read()))
            except OSError:
                pass
        left = []
        for home, names in REMOVED.items():
            for name in names:
                pat = re.compile(r"\b" + re.escape(name) + r"\b")
                for path, text in texts:
                    if pat.search(text):
                        left.append("%s: %s still in %s" % (home, name, os.path.relpath(path, ROOT)))
        self.assertEqual(left, [])

    def test_removed_homes_exist(self):
        for home in REMOVED:
            self.assertTrue(os.path.exists(os.path.join(ROOT, home)), home)


if __name__ == "__main__":
    unittest.main()
