"""requirements/never-rules-guards.md: four PreToolUse guards in agent_guard.py replace four "never" rule lines.
Each refusal says what to do instead. One refused and one allowed example per guard, from the requirement.

1. a direct write to an agent_*.txt (Write, Edit, Bash `>`, `>>`, tee, sed -i): refused; agent-file.sh: allowed
2. `git reset --hard` in the main checkout: refused; in a linked worktree: allowed
3. rm, rmdir or mv inside bash -c / sh -c / zsh -c: refused; as its own command: allowed
4. rm on a variable path not written ${VAR:?}: refused; ${VAR:?} form: allowed
"""
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_agent_guard import GuardCase  # noqa: E402


class NeverCase(GuardCase):
    def tool(self, name, inp, cwd=None):
        return self.hook({"hook_event_name": "PreToolUse", "tool_name": name, "tool_input": inp,
                          "tool_use_id": self.tid()}, cwd=cwd)

    def bash(self, command, cwd=None):
        return self.tool("Bash", {"command": command}, cwd=cwd)

    def refused(self, r, words):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        for w in words:
            self.assertIn(w, r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)

    def allowed(self, r):
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class AgentFileWrite(NeverCase):
    USE = ("bin/agent-file.sh",)

    def test_write_and_edit_refused(self):
        for tool in ("Write", "Edit"):
            r = self.tool(tool, {"file_path": self.repo.path("agent_state.txt"), "content": "x",
                                 "old_string": "a", "new_string": "b"})
            self.refused(r, self.USE)

    def test_write_other_file_allowed(self):
        self.allowed(self.tool("Write", {"file_path": self.repo.path("notes.txt"), "content": "x"}))

    def test_bash_forms_refused(self):
        for cmd in ("echo x >> agent_todo.txt", "echo x > agent_todo.txt", "echo x | tee agent_state.txt",
                    "echo x | tee -a ./agent_state.txt", "sed -i '' 's/a/b/' agent_todo.txt",
                    "bash -c 'echo x >> agent_todo.txt'", "cd sub && echo x > agent_checks.txt",
                    "echo x 2> agent_todo.txt"):
            with self.subTest(cmd=cmd):
                self.refused(self.bash(cmd), self.USE)

    def test_bash_reads_and_script_allowed(self):
        for cmd in ("cat agent_todo.txt", "grep x agent_todo.txt | head", "echo x > notes.txt",
                    'bin/agent-file.sh state add "x"',
                    "bin/agent-file.sh state block <<'EOF'\nREPORT > agent_todo.txt\nEOF",
                    'git commit -m "never > agent_todo.txt"', "diff agent_todo.txt agent_todo.txt.bak",
                    "cp agent_todo.txt /tmp/x.txt"):
            with self.subTest(cmd=cmd):
                self.allowed(self.bash(cmd))


class ResetHard(NeverCase):
    MSG = ("main checkout", "worktree", "git stash push -u -m")

    def test_main_checkout_refused(self):
        self.refused(self.bash("git reset --hard origin/x"), self.MSG)
        self.refused(self.bash("git fetch && git reset --hard HEAD~1"), self.MSG)
        self.refused(self.bash("git -C %s reset --hard" % self.repo.dir, cwd="/tmp"), self.MSG)

    def test_linked_worktree_allowed(self):
        wt = self.repo.path(".claude", "worktrees", "w")
        subprocess.run(["git", "-C", self.repo.dir, "worktree", "add", "-q", "-b", "w", wt], check=True,
                       capture_output=True)
        self.allowed(self.bash("git reset --hard HEAD", cwd=wt))
        self.refused(self.bash("git -C %s reset --hard" % self.repo.dir, cwd=wt), self.MSG)

    def test_other_git_allowed(self):
        for cmd in ("git reset --soft HEAD~1", "git reset HEAD file", "git status",
                    'git commit -m "no reset --hard"'):
            with self.subTest(cmd=cmd):
                self.allowed(self.bash(cmd))

    def test_not_a_repo_allowed(self):
        self.allowed(self.bash("git reset --hard", cwd="/"))


class ShellDashC(NeverCase):
    MSG = ("bash -c", "own command")

    def test_refused(self):
        for cmd in ('bash -c "rm -rf build"', "sh -c 'mv a b'", 'zsh -c "rmdir d"', 'bash -lc "x; rm f"',
                    "echo y && sh -c 'rm f'"):
            with self.subTest(cmd=cmd):
                self.refused(self.bash(cmd), self.MSG)

    def test_allowed(self):
        for cmd in ("rm -rf build", "mv a b", 'bash -c "echo hi"', "bash script.sh", 'sh -c "git mv a b"',
                    'echo "bash -c rm"'):
            with self.subTest(cmd=cmd):
                self.allowed(self.bash(cmd))


class RmVariable(NeverCase):
    MSG = ("${VAR:?}",)

    def test_refused(self):
        for cmd in ('rm -rf "$OUT/cache"', "rm -rf $D", 'rmdir "$D/a"', 'x && rm -f "$f"', 'rm -f "${A}/x"',
                    'rm -f "$A" "${B:?}"', 'for f in a b; do rm "$f"; done'):
            with self.subTest(cmd=cmd):
                self.refused(self.bash(cmd), self.MSG)

    def test_allowed(self):
        for cmd in ('rm -rf "${OUT:?}/cache"', "rm -rf build", 'rm -f "${A:?unset}" "${B:?}/x"', "rm -rf ./x",
                    'echo "$OUT"', 'rm -f "$x"  # rm-guard: ok reviewed'):
            with self.subTest(cmd=cmd):
                self.allowed(self.bash(cmd))


class OldLetThroughs(NeverCase):
    """guard-old-let-throughs: spellings the shell reads as rm, git reset --hard or an agent_*.txt write."""

    def test_refused(self):
        for cmd in ("cd x\nrm -rf $X", "cd x\n\trm -rf $X", "make && \\\nrm -rf $X", "make && \\\n   rm -rf $X",
                    "git status && \\\ngit reset --hard", 'git re""set --ha""rd',
                    "echo a | \\\n   tee agent_state.txt", "r\\m -rf $X", "r''m -rf $X",
                    'echo x > agent_st""ate.txt', 'bash -c "git reset \\\n--hard"'):
            with self.subTest(cmd=cmd):
                self.refused(self.bash(cmd), ("board guard",))

    def test_a_split_rm_after_a_newline(self):
        for cmd in ("cd x\nr\\m -rf $X", "cd x\nr''m -rf $X"):
            with self.subTest(cmd=cmd):
                self.refused(self.bash(cmd), ("board guard",))

    def test_words_only_one_stripped_copy_of_the_prefilter_shows(self):
        # the copy without the JSON \n joins a backslash-newline; the copy that keeps it reads \n as the letter n
        for cmd in ("r\\\nm -rf $X", "echo x > age\\nt_state.txt"):
            with self.subTest(cmd=cmd):
                self.refused(self.bash(cmd), ("board guard",))

    def test_allowed(self):
        for cmd in ('cd x\nrm -rf "${X:?}/a"', "make && \\\n   rm -rf build", 'git commit -m "a\nremove b"'):
            with self.subTest(cmd=cmd):
                self.allowed(self.bash(cmd))


if __name__ == "__main__":
    unittest.main()
