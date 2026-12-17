"""self-audit-2026-12-17: each function removed as dead code (zero callers) has no reference left in the repo.
A name listed here must never come back without a caller; add a caller and drop the name from REMOVED."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SELF = os.path.abspath(__file__)
VCS = "." + "git"

REMOVED = {
    "bin/agent_conf.py": ["_split_items"],
    "bin/agent_level.py": ["pkg_roots"],
    "bin/agent_model.py": ["read_seen"],
    "bin/agent_owner_order.py": ["canonical_line", "question_stands"],
    "bin/agent-start.sh": ["line_bytes", "text_bytes"],
}


def repo_files():
    for folder, dirs, names in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d != VCS and d != "__pycache__"]
        for name in names:
            path = os.path.join(folder, name)
            if path != SELF and os.path.isfile(path) and os.path.getsize(path) < 3000000:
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
