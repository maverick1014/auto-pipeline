"""child-todo-done-merge: `todo done <task> --merge <hash>` run from the parent finds the hash in the parent first,
then in each both-sided child repo; files/lines are counted in the repo that holds the hash. A hash in no declared
repo is refused with the old text."""

import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import test_agent_file as taf  # noqa: E402
import test_agent_child_repo as tcr  # noqa: E402


def cgit(path, *args):
    return subprocess.run(["git", "-C", path] + list(args), check=True, capture_output=True, text=True).stdout.strip()


def merge_in(path):
    """A feature branch of 3 files / 7 lines merged with --no-ff in the repo at PATH. Returns the merge hash."""
    main = cgit(path, "rev-parse", "--abbrev-ref", "HEAD")
    cgit(path, "checkout", "-q", "-b", "feat")
    for name, text in (("a.txt", "1\n2\n3\n"), ("b.txt", "1\n2\n"), ("seed.txt", "y\n")):
        with open(os.path.join(path, name), "w") as fh:
            fh.write(text)
    cgit(path, "add", "a.txt", "b.txt", "seed.txt")
    cgit(path, "commit", "-q", "-m", "feat work")
    cgit(path, "checkout", "-q", main)
    with open(os.path.join(path, "c.txt"), "w") as fh:
        fh.write("moved on\n")
    cgit(path, "add", "c.txt")
    cgit(path, "commit", "-q", "-m", "moves on")
    cgit(path, "merge", "-q", "--no-ff", "feat", "-m", "Merge feat (W8)")
    return cgit(path, "rev-parse", "HEAD")


class TestChildMerge(taf.DataCase):

    def setUp(self):
        super().setUp()
        self.pair = tcr.Pair(self.repo)
        self.todo(taf.T1)

    def counts(self):
        f = self.completed_lines()[0].split()
        return " ".join(w for w in f if w.startswith(("files=", "lines=")))

    def counts(self):
        f = self.completed_lines()[0].split()
        return " ".join(w for w in f if w.startswith(("files=", "lines=")))

    def test_a_hash_that_only_the_child_holds_is_counted_there(self):
        commit = merge_in(self.pair.child)
        out = self.assertOk(self.af("todo", "done", "t1", "--merge", commit))
        self.assertNotIn("not counted", out)
        self.assertEqual(self.counts(), "files=3 lines=7")
        self.assertNotIn("t1 | big", self.read("agent_todo.txt"))

    def test_a_short_child_hash_works(self):
        commit = merge_in(self.pair.child)[:10]
        self.assertOk(self.af("todo", "done", "t1", "--merge", commit))
        self.assertEqual(self.counts(), "files=3 lines=7")

    def test_a_hash_the_parent_holds_still_counts_in_the_parent(self):
        self.git("checkout", "-q", "-b", "feat")
        self.write("p.txt", "1\n2\n")
        self.git("add", "p.txt")
        self.git("commit", "-q", "-m", "p")
        self.git("checkout", "-q", "-")
        commit = self.merge_feat()
        merge_in(self.pair.child)
        self.assertOk(self.af("todo", "done", "t1", "--merge", commit))
        self.assertEqual(self.counts(), "files=1 lines=2")

    def test_an_unknown_hash_is_refused(self):
        merge_in(self.pair.child)
        self.assertRefused(self.af("todo", "done", "t1", "--merge", "deadbeef00"), "--merge", "git does not know")
        self.assertIn("t1 | big", self.read("agent_todo.txt"))
        self.assertEqual(self.completed_lines(), [])

    def test_a_hash_in_an_undeclared_repo_is_refused(self):
        other = tempfile.mkdtemp(prefix="other-")
        self.addCleanup(__import__("shutil").rmtree, other, True)
        self.repo.git_init(other)
        commit = merge_in(other)
        self.assertRefused(self.af("todo", "done", "t1", "--merge", commit), "--merge", "git does not know")
        self.assertIn("t1 | big", self.read("agent_todo.txt"))

    def test_a_one_sided_child_is_not_searched(self):
        p = tcr.Pair(self.repo, name="solo", both=False, parent_side=True, child_side=False)
        commit = merge_in(p.child)
        self.assertRefused(self.af("todo", "done", "t1", "--merge", commit), "--merge", "git does not know")


if __name__ == "__main__":
    unittest.main()
