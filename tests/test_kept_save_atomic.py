"""kept_save is atomic (kept-save-atomic), failing tests first.

kept_save (bin/agent-file.sh) keeps the old kept copy as <file>.before-<time>[-n]. Two runs that end in the same second,
or a parallel run that refreshes the kept copy between the check and the copy, must not lose or fake a pre-edit copy:
  1  two saves that pick the same .before-<time> name keep BOTH copies (the second gets a -2, -3 ... suffix).
  2  a kept copy that changed after the recorded cksum was taken is not saved as the pre-edit copy (no .before- file).
  3  a normal save still leaves one .before- copy with the old content, no temp file stays.
The function is cut out of the script and run in bash with cp/ln stubbed to play the other run.
"""

import glob
import os
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "bin", "agent-file.sh")

DRIVER = r'''
eval "$(sed -n '/^kept_save() {/,/^}/p' "$SCRIPT")"
ROOT=/work; KEPT_DIR=$1; mode=$2; shift 2
date() { echo 20260101-120000; }
case $mode in
  clash)   # another run takes the name first: any cp/ln that ends on an unused .before- name finds it taken
    race() { local last=${!#}; case $last in *.before-*) [ -e "$KEPT_DIR/raced" ] || { : > "$KEPT_DIR/raced"; echo OTHER > "$last"; };; esac; }
    cp() { race "$@"; command cp "$@"; }
    ln() { race "$@"; command ln "$@"; }
    mv() { race "$@"; command mv "$@"; } ;;
  refresh) # another run refreshes the kept copy while this one copies it
    cp() { case $1 in "$KEPT_DIR"/agent_todo.txt) echo REFRESHED > "$1";; esac; command cp "$@"; } ;;
esac
kept_save agent_todo.txt "$@"
'''


class TestKeptSaveAtomic(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.kept = os.path.join(self.tmp.name, "kept")
        os.mkdir(self.kept)
        self.k = os.path.join(self.kept, "agent_todo.txt")
        with open(self.k, "w") as f:
            f.write("PRE-EDIT\n")

    def run_save(self, mode, *args):
        env = dict(os.environ, SCRIPT=SCRIPT)
        return subprocess.run(["bash", "-c", DRIVER, "x", self.kept, mode, *args],
                              capture_output=True, text=True, env=env)

    def cksum(self):
        out = subprocess.run("cksum < " + self.k, shell=True, capture_output=True, text=True).stdout
        return out.replace(" ", "").strip()

    def copies(self):
        res = {}
        for p in sorted(glob.glob(os.path.join(self.kept, "agent_todo.txt.before-*"))):
            with open(p) as f:
                res[os.path.basename(p)] = f.read()
        return res

    def test_same_name_in_the_same_second_keeps_both(self):
        r = self.run_save("clash", self.cksum())
        self.assertEqual(r.returncode, 0, r.stderr)
        got = self.copies()
        self.assertEqual(sorted(got.values()), ["OTHER\n", "PRE-EDIT\n"], got)

    def test_a_kept_copy_changed_during_the_save_is_not_saved(self):
        r = self.run_save("refresh", self.cksum())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("REFRESHED\n", self.copies().values(), self.copies())
        self.assertEqual(self.copies(), {})

    def test_a_normal_save_keeps_the_old_copy_and_no_temp(self):
        r = self.run_save("plain", self.cksum())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(list(self.copies().values()), ["PRE-EDIT\n"])
        self.assertEqual(sorted(os.listdir(self.kept)),
                         ["agent_todo.txt", "agent_todo.txt.before-20260101-120000"])
        self.assertIn("agent_todo.txt.before-20260101-120000", r.stderr)


if __name__ == "__main__":
    unittest.main()
