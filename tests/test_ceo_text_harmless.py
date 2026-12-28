"""guard-ceo-text-false-hit: the owner-only CEO command check lets through a Bash command that only searches for the
command text or writes it into a file, and refuses everything that could put it into a pane, a terminal, a message or
another program.

CONTRACT (examples from the spec review; TEXT stands for the owner's assign command)
- Let through: grep / egrep / fgrep / rg with allowed flags, a quoted heredoc on `cat` writing a file, `echo` into a
  regular file, an optional first `cd <folder>`, pipes into head and the like.
- Refused: every send, every other command head, redirects to a device, a fifo, a link to a device, .git or an agent
  file, and every parser trap that runs a second program.
- A crash inside the new check refuses, as before.
"""

import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "bin"))
from test_hardening import ProtectedCase  # noqa: E402
import agent_guard  # noqa: E402

# built from pieces, so that no command an agent runs on this file holds the text
NAME = "assign" + "-ceo"
TEXT = "/auto-pipeline:" + NAME
HEAD, TAIL = TEXT[:9], TEXT[9:]
SUB = "$" + "(orca x)"


class CeoTextCase(ProtectedCase):

    def setUp(self):
        super().setUp()
        self.dir = os.path.realpath(self.repo.dir)
        for sub in ("tests", "bin"):
            os.makedirs(os.path.join(self.dir, sub), exist_ok=True)
        os.mkfifo(os.path.join(self.dir, "fifo"))
        os.symlink("/dev/null", os.path.join(self.dir, "to_null"))
        os.symlink("/dev/tty", os.path.join(self.dir, "to_tty"))

    def fill(self, template):
        return (template.replace("TEXT", TEXT).replace("HEAD", HEAD).replace("TAIL", TAIL)
                .replace("SUB", SUB).replace("REPO", self.dir))


class TestLetThrough(CeoTextCase):

    CASES = (
        'grep -rn "TEXT" tests | head',
        "cd REPO && grep -rn 'TEXT' tests bin 2>/dev/null | head -20",
        "rg TEXT bin",
        "cat > tests/x.py <<'EOF'\nA = 'TEXT'\nEOF",
        "cat <<'EOF' > tests/x.py\nTEXT\nEOF\n",
        "cat > tests/x.py <<'EOF'\nA = 'TEXT' SUB `y` {a,b}\nEOF",
        "cat > tests/x.py <<'EOF'\nA = 'HEAD' 'TAIL'\nEOF",
        "cat > a.py <<'A'\nTEXT\nA\ncat > b.py <<'B'\nTEXT\nB\n",
        'echo "TEXT" >> notes.md',
        "egrep -n --include='*.py' --color=never 'a|TEXT' ./tests/*.py; ls -la",
        'fgrep -c -- "TEXT" notes.md 2>&1 | tail -5 || true',
        "cd REPO\nrg --no-heading -g '*.md' -e TEXT . | wc -l",
        "grep -n TEXT notes.md >/dev/null &&\n echo found",
    )

    def test_let_through(self):
        for template in self.CASES:
            with self.subTest(cmd=template):
                r = self.bash(self.fill(template))
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class TestRefused(CeoTextCase):

    SENDS = (
        'orca terminal send --text "TEXT"',
        'agent-runtime.sh type h "TEXT"',
        'agent-file.sh tell x "TEXT"',
        "tmux send-keys TEXT",
        "osascript -e 'tell TEXT'",
        "python3 - <<'EOF'\nTEXT\nEOF",
        "echo TEXT | pbcopy",
        'claude -p "TEXT"',
        "bash -c 'grep TEXT f'",
        "grep TEXT f; orca terminal send --text hi",
        'grep "$(orca terminal send --text TEXT)" f',
        "cat <<'EOF' | orca terminal send\nTEXT\nEOF",
        "echo TEXT & orca x",
        "echo TEXT |& orca x",
        "X=TEXT",
        "X=TEXT grep TEXT f",
        "./grep TEXT f",
        "/tmp/cat TEXT",
        "env grep TEXT f",
        "=orca TEXT",
        "eval echo TEXT",
        "git grep -n TEXT",
        "git log -S'TEXT' --oneline",
        "git commit -m 'docs: TEXT'",
        "git -C REPO commit -am 'TEXT'",
        "echo {TEXT,b}",
        "(echo TEXT)",
        "cat () { orca TEXT; }",
        "echo TEXT > >(orca x)",
    )

    TARGETS = (
        "echo TEXT > /dev/ttys003",
        "cd /dev && echo TEXT > ttys003",
        "cd /dev; echo TEXT > ttys003",
        "echo TEXT > /private/../dev/ttys003",
        "echo TEXT > fifo",
        "echo TEXT > to_null",
        "echo TEXT > to_tty",
        "echo TEXT >! /dev/ttys003",
        "echo TEXT >| f",
        "echo TEXT >&3",
        "echo TEXT 1<> f",
        "echo TEXT &> f",
        "echo TEXT 3> f",
        "echo TEXT 2>>f",
        "cat 2<<'EOF'\nTEXT\nEOF",
        "cd REPO/tests/.. && echo TEXT > f",
        "cat <<< 'TEXT'",
        "cat < f; echo TEXT",
        "cat > .git/hooks/pre-commit <<'EOF'\nTEXT\nEOF",
        "echo TEXT > .GIT/config",
        "echo TEXT > agent_state.txt",
        "echo TEXT > ~nobody",
        "echo TEXT > 'a*'",
        "echo TEXT > tests",
        "echo TEXT > ~/.auto-pipeline/ceo.json",
        "> f; echo TEXT",
        "cd /nonexist; echo TEXT > f",
        "cd REPO || echo TEXT > f",
        "echo x; cd REPO; echo TEXT > f",
    )

    TRAPS = (
        "printf '%n' 'a[SUB]' TEXT",
        "echo \"<<'X'\"\norca terminal send TEXT\nX",
        "# <<'X'\norca terminal send TEXT\nX",
        "cat > f <<'EOF'\n  EOF\ncat <<'X'\nEOF\norca terminal send TEXT\nX",
        "cat > f <<'EOF'\nx\\\nEOF\norca terminal send TEXT\nEOF",
        "cat > f <<'EOF'\nTEXT\nEOF\r\norca x\n",
        "rg {--pre,orca} TEXT",
        "rg --pre orca TEXT",
        'rg --p"re"=orca TEXT',
        "rg --hostname-bin=orca TEXT",
        "grep --filter=orca TEXT f",
        "grep --pager=orca TEXT f",
        "rg -z TEXT",
        "grep -f pats TEXT",
        "ls *(e:'orca x':) TEXT",
        "cat <<EOF\nTEXT SUB\nEOF",
        "cat <<EOF\nTEXT\nEOF",
        "cat <<'EOF'\nTEXT",
        "cat <<-'EOF'\nTEXT\nEOF",
        "grep TEXT <<'EOF'\nx\nEOF",
        "cat <<'A' <<'B'\nTEXT\nA\nB",
        "cat <<'EOF'; orca x\nTEXT\nEOF",
        "echo 'TEXT",
        'echo "TEXT',
        'echo "TEXT\\\n"',
        "echo TEXT \\\n| orca",
        "grep TEXT f\x0borca",
        "echo TEXT #x",
        "echo TEXT ;; echo",
        "echo TEXT &&",
    )

    def check(self, cases):
        for template in cases:
            with self.subTest(cmd=template):
                r = self.bash(self.fill(template))
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("only the owner types", r.stderr)

    def test_sends(self):
        self.check(self.SENDS)

    def test_targets(self):
        self.check(self.TARGETS)

    def test_parser_traps(self):
        self.check(self.TRAPS)


class TestTheNewCheck(unittest.TestCase):

    PAYLOAD = {"tool_name": "Bash", "tool_input": {"command": "grep -n '%s' notes.md" % TEXT}, "cwd": HERE}

    def test_a_search_passes(self):
        self.assertIsNone(agent_guard.ceo_command_block(self.PAYLOAD))

    def test_a_crash_refuses(self):
        with mock.patch.object(agent_guard, "ceo_text_harmless", side_effect=RuntimeError("x"), create=True):
            self.assertIn("only the owner types", agent_guard.ceo_command_block(self.PAYLOAD) or "")

    def test_a_send_message_is_not_asked(self):
        payload = {"tool_name": "SendMessage", "tool_input": {"to": "x", "message": "grep " + TEXT}, "cwd": HERE}
        self.assertIn("only the owner types", agent_guard.ceo_command_block(payload) or "")


class TestCasesEachRuleNeeds(CeoTextCase):
    """Fix order 1, item 4 and 2: one case for each rule that no other case holds."""

    CASES = (
        'echo "`orca x` TEXT"',
        "rg * TEXT",
        "'echo' TEXT",
        '"grep" TEXT f',
        "echo TEXT & echo a",
        "echo TEXT |& cat",
        "echo TEXT\r",
        "echo a\\ b TEXT",
    )

    NO_WORDS = (
        "echo TEXT |\n2>&1\necho a",
        "cat <<'EOF'\nTEXT\nEOF\n2>&1",
        "echo TEXT; 2>/dev/null",
        "echo TEXT\n2> /dev/null\n",
        "2>&1 | echo TEXT",
    )

    def assertOwnerOnly(self, cmd):
        r = self.bash(cmd)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("only the owner types", r.stderr)

    def test_one_case_per_rule(self):
        for template in self.CASES:
            with self.subTest(cmd=template):
                self.assertOwnerOnly(self.fill(template))

    def test_a_redirect_with_no_words(self):
        for template in self.NO_WORDS:
            with self.subTest(cmd=template):
                self.assertOwnerOnly(self.fill(template))

    def test_a_protected_absolute_path(self):
        self.assertOwnerOnly(self.fill("echo TEXT > ") + os.path.join(self.fakehome, ".auto-pipeline", "ceo.json"))

    def test_a_linked_parent_folder(self):
        os.symlink("/dev", os.path.join(self.dir, "devdir"))
        os.symlink(os.path.join(self.dir, ".git"), os.path.join(self.dir, "gitdir"))
        for template in ("echo TEXT > devdir/no_such_entry", "echo TEXT > gitdir/no_such_entry"):
            with self.subTest(cmd=template):
                self.assertOwnerOnly(self.fill(template))


class TestTargetRules(unittest.TestCase):

    def test_a_relative_target_without_a_folder(self):
        for cwd in (None, "", "tests"):
            with self.subTest(cwd=cwd):
                self.assertFalse(agent_guard.ceo_text_harmless("echo x > f", cwd))

    def test_proc_is_never_a_target(self):
        for path in ("/proc/1/fd/0", "//proc/self/fd/1", "/proc/no_such_entry", "/private/../proc/x"):
            with self.subTest(path=path):
                self.assertFalse(agent_guard.ceo_text_harmless("echo x > " + path, HERE))

    def test_an_existing_path_that_resolves_to_a_missing_name(self):
        # Linux: /proc/<pid>/fd/0 on a pipe resolves to "pipe:[123]", which does not exist
        folder = os.path.realpath(tempfile.mkdtemp(prefix="ceo_text_"))
        self.addCleanup(shutil.rmtree, folder, True)
        fifo = os.path.join(folder, "pipe")
        os.mkfifo(fifo)
        real = os.path.realpath
        with mock.patch.object(agent_guard.os.path, "realpath",
                               lambda p, *a, **k: fifo + ":[1]" if p == fifo else real(p, *a, **k)):
            self.assertFalse(agent_guard.ceo_text_harmless("echo x > " + fifo, folder))


class TestFastAtAnyLength(unittest.TestCase):
    """The hook has 5 s and a hook that times out lets the call through: a refusal is fast at any length."""

    SEND = "; orca terminal send --text '%s'" % TEXT
    DEEP = "a/" * 150000 + "f"
    BOUND = 1.0

    def timed(self, command):
        payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": HERE}
        start = time.monotonic()
        got = agent_guard.ceo_command_block(payload)
        return got, time.monotonic() - start

    def test_long_commands_are_refused_fast(self):
        for name, command in (("many redirects", "echo x" + " >f1" * 40000 + self.SEND),
                              ("many true >f;", "true >f1;" * 40000 + self.SEND[1:]),
                              ("one long word", "echo " + "a" * 600000 + self.SEND),
                              ("one long quoted word", "echo '" + "a" * 600000 + "'" + self.SEND),
                              ("deep target and a send", "echo x > " + self.DEEP + self.SEND),
                              ("deep target, allowed heads", "echo '%s' > %s" % (TEXT, self.DEEP))):
            with self.subTest(name):
                got, took = self.timed(command)
                self.assertIn("only the owner types", got or "")
                self.assertLess(took, self.BOUND)

    def test_a_large_heredoc_body_passes_fast(self):
        got, took = self.timed("cat > f <<'EOF'\n%s\n%sEOF\n" % (TEXT, ("x" * 99 + "\n") * 9000))
        self.assertIsNone(got)
        self.assertLess(took, self.BOUND)

    def test_the_two_limits(self):
        fits = "echo '%s' " % TEXT
        fits += "a" * (16 * 1024 - len(fits))
        self.assertTrue(agent_guard.ceo_text_harmless(fits, HERE))
        self.assertFalse(agent_guard.ceo_text_harmless(fits + "a", HERE))
        self.assertTrue(agent_guard.ceo_text_harmless("echo x" + " 2>&1" * 20, HERE))
        self.assertFalse(agent_guard.ceo_text_harmless("echo x" + " 2>&1" * 21, HERE))

    def test_no_target_is_looked_at_when_a_head_is_refused(self):
        with mock.patch.object(agent_guard, "_ceo_target_ok") as look:
            self.assertFalse(agent_guard.ceo_text_harmless("echo x > f; orca x", HERE))
        look.assert_not_called()


class TestTheWholeHookIsFast(CeoTextCase):
    """The shell prefilter runs before python: it too answers inside the hook's 5 s for a long command."""

    BOUND = 3.0     # the hook has 5 s; the shell's quote stripping alone took over 10 s on 4000 characters

    def test_a_long_command_without_orca(self):
        for name, command, code in (
                ("a send after a long word", "echo " + "a" * 4000 + "; tmux send-keys '%s'" % TEXT, 2),
                ("a long target", "echo '%s' > %s" % (TEXT, "a/" * 3000 + "f"), None),
                ("a large heredoc", "cat > f <<'EOF'\n'%s'\n%sEOF\n" % (TEXT, ("x" * 99 + "\n") * 9000), 0)):
            with self.subTest(name):
                start = time.monotonic()
                r = self.bash(command)
                took = time.monotonic() - start
                if code is not None:
                    self.assertEqual(r.returncode, code, r.stdout + r.stderr)
                self.assertLess(took, self.BOUND)


if __name__ == "__main__":
    unittest.main()
