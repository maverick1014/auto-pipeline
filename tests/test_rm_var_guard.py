"""rm-var-guard: an rm / rmdir on a variable path uses ${VAR:?} (rules/traps.md).
Claude Code stops on `rm -rf "$S/x"` (it cannot resolve the path, and an empty $S would
delete a parent). Marker for a reviewed exception: `# rm-guard: ok <why>`."""
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rmguard  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Examples(unittest.TestCase):
    def hits(self, line):
        return rmguard.scan_text(line + "\n")

    def test_flags_unguarded_variable_path(self):
        self.assertEqual(len(self.hits('rm -rf "$S/x"')), 1)

    def test_flags_each_form(self):
        for l in ('rm -r "$D"', 'rm -f "$f"', 'rmdir "$D/a"', 'x && rm -f "$f"',
                  'trap \'rm -f "$T"\' EXIT', 'if a; then rm -rf $T; fi', 'rm -f "$A" "${B:?}"'):
            self.assertEqual(len(self.hits(l)), 1, l)

    def test_flags_prefix_forms(self):
        for l in ('if rm -f "$a"; then :; fi', 'while rm -f "$a"; do :; done', 'until rm -f "$a"; do :; done',
                  'elif rm -f "$a"; then :', '! rm -f "$a"', 'command rm -f "$a"', 'sudo rm -rf "$a"',
                  'time rm -rf "$a"', 'ls | xargs rm -f "$a"', 'ls | xargs -0 rm -f "$a"', 'X=1 rm -f "$a"',
                  '/bin/rm -rf "$a"', '\\rm -rf "$a"'):
            self.assertEqual(len(self.hits(l)), 1, l)

    def test_flags_wrapper_tail_forms(self):
        for l in ('env rm "$X"', 'sudo -u root rm "$X"', 'nice rm "$X"', 'nice -n 10 rm "$X"', 'exec rm "$X"',
                  'env -u FOO rm "$X"', 'env A=1 rm "$X"', 'sudo -u root -g wheel rm -rf "$X"',
                  'exec -a name rm "$X"', 'nice -n 10 rm -rf "$X"', 'x && nice -n 5 rmdir "$X"'):
            self.assertEqual(len(self.hits(l)), 1, l)

    def test_wrapper_tail_guarded_forms_pass(self):
        for l in ('env rm "${X:?}"', 'sudo -u root rm "${X:?}"', 'nice -n 10 rm "${X:?}"', 'exec rm "${X:?}"',
                  'nice -n 10 rm /tmp/literal', 'env rm -f /tmp/a', 'exec rm "$X"  # rm-guard: ok X is mktemp',
                  'nice -n 10 echo "$X"', 'sudo -u root ls "$X"'):
            self.assertEqual(self.hits(l), [], l)

    def test_flags_continued_line(self):
        self.assertEqual(len(self.hits('rm -rf \\\n  "$S/x"')), 1)
        self.assertEqual(self.hits('rm -rf \\\n  "${S:?}/x"'), [])

    def test_marker_needs_a_reason(self):
        self.assertEqual(len(self.hits('rm -rf "$S/x"  # rm-guard: ok')), 1)
        self.assertEqual(len(self.hits('rm -rf "$S/x"  # rm-guard: ok   ')), 1)
        self.assertEqual(self.hits('rm -rf "$S/x"  # rm-guard: ok because S is mktemp'), [])

    def test_passes_guarded_literal_marker(self):
        for l in ('rm -rf "${S:?}/x"', 'rm -rf /tmp/literal', 'rm -f "${A:?}" "${B:?}.tmp.$$"',
                  'rm -rf "$S/x"  # rm-guard: ok S is a mktemp path set two lines up',
                  'echo "agent-file.sh worktree rm \\"$p\\""', 'park: add, list or rm (got: $sub)',
                  'rm -f -- "${F:?}"'):
            self.assertEqual(self.hits(l), [], l)

    def test_repo_has_no_unguarded_rm(self):
        bad = rmguard.scan_repo(ROOT)
        self.assertEqual(bad, [], "unguarded rm on a variable path (use ${VAR:?} or a marker):\n" + "\n".join(bad))


class Behaviour(unittest.TestCase):
    def pack_off_rm_line(self):
        with open(os.path.join(ROOT, "bin", "agent-pack-off.sh")) as fh:
            return [l.strip() for l in fh if "rm -f" in l and not l.lstrip().startswith("#")][0]

    def test_empty_var_refuses_instead_of_deleting(self):
        # the rm line of a touched script (agent-pack-off.sh) with an empty $m aborts, runs nothing after
        line = self.pack_off_rm_line()
        r = subprocess.run(["bash", "-c", 'm=""; p=1; pid_alive() { return 1; }; ' + line + "; echo ran"],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("ran", r.stdout)
        self.assertIn("m", r.stderr)

    def test_set_var_still_removes(self):
        line = self.pack_off_rm_line()
        with tempfile.TemporaryDirectory() as d:
            marker = os.path.join(d, "agent_plugin_live_1")
            open(marker, "w").close()
            r = subprocess.run(["bash", "-c", 'm="$1"; p=1; pid_alive() { return 1; }; ' + line + "; echo ran", "x", marker],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertFalse(os.path.exists(marker))


if __name__ == "__main__":
    unittest.main()
