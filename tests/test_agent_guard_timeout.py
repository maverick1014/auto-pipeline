"""guard-long-command-timeout: a PreToolUse hook that runs out of time lets the call through, so the guard must never
get there: a check that is too slow is refused by its own timer, and the checks that were slow are fixed.

CONTRACT (examples from the spec review; "send" is a terminal send of the owner's CEO assign command, "disguised"
has a brace group inside the word, so the exact search misses it)
- Long commands keep today's verdict, and fast (CPU time of the hook's children).
- A check that does not end is refused (exit 2) with the "too long to check" line; a check that only waits is not.
- Any other python failure stays "allowed".
- A short command does not start python, however long the tool's output is.
"""

import json
import multiprocessing
import os
import random
import re
import resource
import shutil
import signal
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "bin"))
from test_hardening import ProtectedCase  # noqa: E402
import test_agent_cloud_pack as cp  # noqa: E402
import agent_guard  # noqa: E402
import agent_secret_guard  # noqa: E402

# built from pieces, so that no command an agent runs on this file holds the text
NAME = "assign" + "-ceo"
TEXT = "/auto-pipeline:" + NAME
SEND = "orca terminal " + "send --terminal t1 --text "
PLAIN_SEND = SEND + TEXT
DISGUISED_SEND = SEND + TEXT.replace("ass", "a{s,x}s")
FILLER = "{x,y}" * 7 + "as" * 500
OWNER_LINE = "only the owner types"
SECRET_LINE = "secret guard:"
SLOW_LINE = ("board guard: this call takes too long to check; put long text in a file with the Write tool and run "
             "a short command")


class TimedCase(ProtectedCase):

    def timed(self, fn):
        a = resource.getrusage(resource.RUSAGE_CHILDREN)
        r = fn()
        b = resource.getrusage(resource.RUSAGE_CHILDREN)
        r.cpu = b.ru_utime + b.ru_stime - a.ru_utime - a.ru_stime
        return r

    def check(self, command, line, under):
        r = self.timed(lambda: self.bash(command))
        self.assertEqual(r.returncode, 2, r.stderr[:300])
        self.assertIn(line, r.stderr)
        self.assertLess(r.cpu, under)

    def passes(self, r):
        self.assertEqual(r.returncode, 0, r.stderr[:300])
        self.assertNotIn(SLOW_LINE, r.stderr)


class TestLongCommands(TimedCase):

    def test_brace_filler_and_disguised_send(self):
        self.check("echo " + FILLER + "; " + DISGUISED_SEND, OWNER_LINE, 1.0)

    def test_brace_filler_and_secret_print(self):
        self.check("echo " + FILLER + "; cat .env", SECRET_LINE, 1.0)

    def test_16000_open_braces_and_disguised_send(self):
        self.check("echo " + "{" * 16000 + "; " + DISGUISED_SEND, OWNER_LINE, 1.5)

    def test_200000_open_braces_and_disguised_send(self):
        self.check("echo " + "{" * 200000 + "; " + DISGUISED_SEND, OWNER_LINE, 4.0)

    def test_16000_open_braces_and_secret_print(self):
        self.check("echo " + "{" * 16000 + "; cat .env", SECRET_LINE, 1.5)

    def test_900kb_blank_line_heredoc_and_send(self):
        command = "cat > f <<'EOF'\n" + "\n" * 900000 + "EOF\n" + PLAIN_SEND
        r = self.bash(command)
        self.assertEqual(r.returncode, 2, r.stderr[:300])     # the owner-only line or the timer: never through
        self.assertTrue(OWNER_LINE in r.stderr or SLOW_LINE in r.stderr, r.stderr[:300])

    def test_harmless_900kb_heredoc_passes(self):
        self.passes(self.bash("cat > f <<'EOF'\n" + "abc def\n" * 112500 + "EOF"))


class TestLongNumbers(TimedCase):
    """int() raises on a number of over 4300 digits: an ordinary python failure, so the whole call was allowed."""

    BIG = "7" * 5000
    GROUPS = ("{1..%s}" % BIG, "{%s..1}" % BIG, "{1..3..%s}" % BIG, "{-%s..1}" % BIG, "{a..c..%s}" % BIG)

    def test_a_long_number_next_to_a_disguised_send(self):
        for group in self.GROUPS:
            with self.subTest(group=group[:12]):
                self.check("echo " + group + "; " + DISGUISED_SEND, OWNER_LINE, 1.0)

    def test_a_harmless_command_with_long_numbers_stays_allowed(self):
        for command in ["echo " + g for g in self.GROUPS] + ["echo " + " ".join(self.GROUPS)]:
            with self.subTest(command=command[:20]):
                r = self.bash(command)
                self.passes(r)
                self.assertNotIn("failed", r.stderr)
                self.assertNotIn("Error", r.stderr)

    def test_over_18_digits_is_over_the_cap(self):
        long = "1" * 19
        for inner in ("1..%s" % long, "%s..%s" % (long, long), "1..3..%s" % long, "-%s..1" % long,
                      "a..c..%s" % long):
            with self.subTest(inner=inner):
                self.assertIs(agent_guard._seq_items(inner, 64), False)

    def test_18_digits_or_fewer_are_as_before(self):
        most = "9" * 18
        self.assertIs(agent_guard._seq_items("1.." + most, 64), False)
        self.assertEqual(agent_guard._seq_items("%s..%s" % (most, most), 64), [most])
        self.assertEqual(agent_guard._seq_items("-%s..-%s" % (most, most), 64), ["-" + most])
        self.assertEqual(agent_guard._seq_items("1..3..%s" % ("0" * 17 + "1"), 64), ["1", "2", "3"])
        self.assertIsNone(agent_guard._seq_items("a..%s" % ("1" * 19), 64))


class TestGrepLongPattern(TimedCase):

    def grep(self, pattern, path):
        return self.tool("Grep", {"pattern": pattern, "path": path, "output_mode": "content"})

    def test_long_pattern_on_the_env_file_is_refused(self):
        for n in (4000, 100000):
            with self.subTest(n=n):
                r = self.timed(lambda: self.grep("a" * n, ".env"))
                self.assertEqual(r.returncode, 2, r.stderr[:300])
                self.assertIn(SECRET_LINE, r.stderr)
                self.assertLess(r.cpu, 1.5)

    def test_long_pattern_elsewhere_passes(self):
        for n in (4000, 100000):
            with self.subTest(n=n):
                r = self.timed(lambda: self.grep("a" * n, "."))
                self.passes(r)
                self.assertLess(r.cpu, 1.5)

    def test_a_pattern_that_names_env_passes(self):
        self.passes(self.grep(".env", "."))


class TestTimer(TimedCase):

    def stalled(self, how, command, event="PreToolUse", testing="1"):
        env = dict(self.env(), AGENT_GUARD_TEST_STALL=how, AGENT_TESTING=testing)
        return self.hook({"hook_event_name": event, "tool_name": "Bash", "tool_input": {"command": command},
                          "tool_use_id": self.tid()}, extra_env=env)

    SHORT = "git push"
    LONG = "git push " + "a" * 5000

    def test_an_endless_check_is_refused(self):
        for command in (self.SHORT, self.LONG):
            with self.subTest(n=len(command)):
                r = self.stalled("loop", command)
                self.assertEqual(r.returncode, 2, r.stderr[:300])
                self.assertEqual(r.stderr.strip(), SLOW_LINE)
                self.assertEqual(r.stdout, "")

    def test_a_short_command_that_only_waits_is_allowed(self):
        self.passes(self.stalled("sleep", self.SHORT))

    def test_a_long_command_that_only_waits_is_refused(self):
        r = self.stalled("sleep", self.LONG)
        self.assertEqual(r.returncode, 2, r.stderr[:300])
        self.assertIn(SLOW_LINE, r.stderr)

    def test_a_long_grep_that_only_waits_is_refused(self):
        env = dict(self.env(), AGENT_GUARD_TEST_STALL="sleep", AGENT_TESTING="1")
        r = self.hook({"hook_event_name": "PreToolUse", "tool_name": "Grep",
                       "tool_input": {"pattern": ".env" * 1500, "path": "."}, "tool_use_id": self.tid()},
                      extra_env=env)
        self.assertEqual(r.returncode, 2, r.stderr[:300])
        self.assertIn(SLOW_LINE, r.stderr)

    def test_the_seam_needs_agent_testing(self):
        self.passes(self.stalled("loop", self.SHORT, testing="0"))

    def test_no_timer_on_post_tool_use(self):
        self.passes(self.stalled("sleep", self.LONG, event="PostToolUse"))


class PathCase(TimedCase):
    """A hook run with its own PATH, so with a python of the test's choice."""

    def path_dir(self, python=None):
        d = tempfile.mkdtemp(prefix="guard_path_")
        self.addCleanup(shutil.rmtree, d, True)
        for tool in ("bash", "dirname"):
            os.symlink(shutil.which(tool), os.path.join(d, tool))
        if python is not None:
            with open(os.path.join(d, "python3"), "w") as fh:
                fh.write(python)
            os.chmod(os.path.join(d, "python3"), 0o755)
        return d

    def run_with(self, path, payload):
        return self.hook(payload, extra_env=dict(self.env(), PATH=path))


class TestOtherFailuresStayAllowed(PathCase):

    def test_python_that_exits_3_or_is_missing(self):
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "git push"}}
        for name, python in (("exits 3", "#!/bin/sh\nexit 3\n"), ("missing", None)):
            with self.subTest(name):
                r = self.run_with(self.path_dir(python), payload)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("failed", r.stderr)

    def test_long_output_of_a_short_command_starts_no_python(self):
        mark = os.path.join(self.fakehome, "python-ran")
        path = self.path_dir("#!/bin/sh\n: > '%s'\nexit 3\n" % mark)
        r = self.run_with(path, {"hook_event_name": "PostToolUse", "tool_name": "Bash",
                                 "tool_input": {"command": "ls"}, "tool_response": {"stdout": "x" * 30000}})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(mark))


class TestLongDescription(PathCase):
    """PreToolUse measures the whole payload, as before: a short command with a long description goes to python,
    which catches words the shell prefilter misses. Only PostToolUse measures the command alone."""

    DESC = "d" * 900
    FAKE = '"hook_event_name":"PostToolUse"'
    # built from pieces, so that no command an agent runs on this file holds them
    COMMANDS = (
        ("plugin dir", 'echo x > ~/.claude/plu""gins/x'),
        ("transcript", "tee ~/.claude/proj" + "\\" + "ects/p/a.jsonl"),
        ("rm variable", 'r""m -rf $X/y'),
        ("owner send", "$@".join(("o", "rca terminal send --terminal t1 --text /auto-pipe", "line:as", "sign-c", "eo"))),
    )

    def pre(self, command, description, **extra):
        return self.tool("Bash", dict({"command": command, "description": description}, **extra))

    def refused(self, r):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_long_description_does_not_hide_the_command(self):
        for name, command in self.COMMANDS:
            with self.subTest(name):
                self.refused(self.pre(command, self.DESC))

    def test_the_event_cannot_be_faked(self):
        for name, command in self.COMMANDS:
            with self.subTest(name, where="command"):
                self.refused(self.pre(command + " # " + self.FAKE + " " + self.DESC, "x"))
            with self.subTest(name, where="description"):
                self.refused(self.pre(command, self.FAKE + " " + self.DESC))
            with self.subTest(name, where="a key of the tool input"):
                self.refused(self.pre(command, self.DESC, hook_event_name="PostToolUse"))

    def test_an_unknown_or_missing_event_measures_the_payload(self):
        for event in ("Other", None):
            with self.subTest(event=event):
                mark = os.path.join(self.fakehome, "ran-%s" % event)
                payload = {"tool_name": "Bash", "tool_input": {"command": "ls", "description": "d" * 1200}}
                if event:
                    payload["hook_event_name"] = event
                self.run_with(self.path_dir("#!/bin/sh\n: > '%s'\nexit 3\n" % mark), payload)
                self.assertTrue(os.path.exists(mark))


class TestTimersOff(unittest.TestCase):

    def test_both_timers_are_off_when_make_context_is_called(self):
        seen = []

        def context(payload):
            seen.append((signal.getitimer(signal.ITIMER_PROF)[0], signal.getitimer(signal.ITIMER_REAL)[0]))

        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": ROOT,
                   "tool_input": {"command": "git push " + "a" * 5000}}
        with mock.patch.object(agent_guard, "make_context", context):
            agent_guard.run(json.dumps(payload))
        self.assertEqual(seen, [(0.0, 0.0)])


class TestHookLimit(unittest.TestCase):

    def test_the_pre_tool_use_guard_has_10_s(self):
        with open(os.path.join(ROOT, "hooks", "hooks.json")) as fh:
            hooks = json.load(fh)["hooks"]["PreToolUse"]
        limits = [h.get("timeout") for m in hooks for h in m["hooks"] if "agent-guard.sh" in h["command"]]
        self.assertEqual(limits, [10])


class TestPackFollows(cp.PackCase):

    def test_update_raises_the_limit_of_an_older_pack(self):
        self.assertEqual(self.pack().returncode, 0)
        path = self.t(".claude", "settings.json")
        with open(path) as fh:
            data = json.load(fh)

        def guards(d):
            return [h for e in d["hooks"]["PreToolUse"] for h in e["hooks"] if "agent-guard.sh" in h["command"]]
        for hook in guards(data):
            hook["timeout"] = 5
        with open(path, "w") as fh:
            json.dump(data, fh)
        self.assertEqual(self.pack("--update").returncode, 0)
        with open(path) as fh:
            self.assertEqual([h["timeout"] for h in guards(json.load(fh))], [10])


class TestLinearParts(unittest.TestCase):
    """The slow parts, in process: CPU time."""

    def cpu(self, fn, under, want=None):
        """fn() ends within `under` CPU seconds and gives `want[0]` (not checked without want): in a forked child that
        the CPU timer ends, so a slow function is a failure and never a test that hangs."""
        def child():
            signal.signal(signal.SIGPROF, signal.SIG_DFL)
            signal.setitimer(signal.ITIMER_PROF, under)
            got = fn()
            if want is not None and got != want[0]:
                raise AssertionError("a wrong answer")
        p = multiprocessing.get_context("fork").Process(target=child)
        p.start()
        p.join()
        self.assertNotEqual(p.exitcode, -signal.SIGPROF, "over %s s CPU" % under)
        self.assertEqual(p.exitcode, 0)

    def test_brace_variants_over_the_cap(self):
        self.cpu(lambda: agent_guard._brace_variants("{a,b}" * 13000) is None, 0.5, [True])

    def test_brace_variants_of_unmatched_braces(self):
        text = "{" * 100000
        self.cpu(lambda: agent_guard._brace_variants(text), 0.5, [[text]])

    def test_fallback_letters_in_order(self):
        word = "{x,y}" * 7 + "as" * 3000
        self.cpu(lambda: agent_guard._ceo_fallback_hit(word), 0.5, [False])

    def test_fallback_nested_groups(self):
        word = "{x,y}" * 7 + "{" * 20000 + "}" * 20000
        self.cpu(lambda: agent_guard._ceo_fallback_hit(word), 0.5)

    def test_fallback_many_words(self):
        text = ("{x,y}" * 7 + " ") * 400
        self.cpu(lambda: agent_guard._ceo_fallback_hit(text), 1.5)

    def test_recursive_grep_search(self):
        self.cpu(lambda: agent_secret_guard.secret_block("grep " * 13000) is None, 0.5, [True])

    def test_many_secret_words_in_a_script_command(self):
        self.cpu(lambda: agent_secret_guard.secret_block("jq " + "cat .env " * 1800), 1.5)


# ------------------------------------------------------------------ old against new (copies of the old code)

def old_brace_variants(text, cap=64):
    todo, out = [text], []
    while todo:
        t = todo.pop()
        done = True
        for i, ch in enumerate(t):
            if ch != "{":
                continue
            depth, cuts, j = 0, [], i
            while j < len(t):
                if t[j] == "{":
                    depth += 1
                elif t[j] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                elif t[j] == "," and depth == 1:
                    cuts.append(j)
                j += 1
            if j >= len(t):
                continue
            if cuts:
                pts = [i] + cuts + [j]
                alts = [t[pts[k] + 1:pts[k + 1]] for k in range(len(pts) - 1)]
            else:
                alts = agent_guard._seq_items(t[i + 1:j], cap)
                if alts is False:
                    return None
                if alts is None:
                    continue
            for alt in alts:
                todo.append(t[:i] + alt + t[j + 1:])
            done = False
            break
        if done:
            out.append(t)
        if len(out) + len(todo) > cap:
            return None
    return out


def old_fallback_hit(text):
    for w in agent_guard._RE_WORD_SPLIT.split(text):
        if not w:
            continue
        variants = old_brace_variants(w)
        if variants is None:
            low = agent_guard._strip_benign(w, text).lower()
            if re.search("a.*?s.*?s.*?i.*?g.*?n.*?c.*?e.*?o", re.sub(r"[^a-z]", "", low)):
                return True
            while True:
                low2 = re.sub(r"\{[^{}]*\}", "*", low)
                if low2 == low:
                    break
                low = low2
            if re.search(r"\*?".join("(?:%s|\\*)" % c for c in "assignceo"), re.sub(r"[^a-z*]", "", low)):
                return True
        elif any("autopipeline:assignceo" in n or "autopipeline:unassignceo" in n
                 for n in map(agent_guard._ceo_norm, variants)):
            return True
    return False


OLD_GREP_REC = re.compile(r"\b[ef]?grep\b[^|;&]*?\s-(?:-recursive|-dereference-recursive|-directories=recurse|"
                          r"[A-Za-z]*[rR]|d\s*recurse)")


def strings(seed, pieces, count, longest):
    rnd = random.Random(seed)
    for _ in range(count):
        yield "".join(rnd.choice(pieces) for _ in range(rnd.randint(1, longest)))


class TestSameAnswers(unittest.TestCase):

    def test_brace_variants(self):
        pieces = ["{", "{", "}", "}", ",", ",", "a", "b", "1", "..", " ", "{1..3}", "{a..e}", "{1..99}", "{a,b}"]
        for s in strings(1, pieces, 3000, 24):
            self.assertEqual(agent_guard._brace_variants(s), old_brace_variants(s), repr(s))

    def test_fallback_hit(self):
        over = "{x,y}" * 7
        pieces = [over, over, "a", "s", "i", "g", "n", "c", "e", "o", "ss", "gnceo", "{", "}", ",", "{a..z}", "*", " ",
                  ";", "auto-pipeline:", "assist", "grep "]
        hits = 0
        for s in strings(2, pieces, 1500, 30):
            old = old_fallback_hit(s)
            hits += old
            self.assertEqual(agent_guard._ceo_fallback_hit(s), old, repr(s))
        self.assertGreater(hits, 20)

    def test_recursive_grep(self):
        pieces = ["grep", "egrep", " ", " ", "-r", "-", "n", "|", ";", "&", "-d recurse", "--recursive", "x", "\n",
                  "-R", "_", " -in"]
        hits = 0
        for s in strings(3, pieces, 3000, 14):
            old = bool(OLD_GREP_REC.search(s))
            hits += old
            self.assertEqual(agent_secret_guard.grep_rec(s), old, repr(s))
        self.assertGreater(hits, 50)


if __name__ == "__main__":
    unittest.main()
