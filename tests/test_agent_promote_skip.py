"""outdated-no-block: agent-promote.sh --skip-full-run-quote "<words>": when --release-ok is not ok, his verified
words (a separate prompt, checked by the same owner-order verify) let one publish go without the full run."""

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import test_agent_promote as tp  # noqa: E402

SKIP = "skip the full run, publish now"


class TestSkipFullRunQuote(tp.PromoteCase):

    def red(self):
        gd = self.git("rev-parse", "--path-format=absolute", "--git-common-dir")
        with open(os.path.join(gd, "agent_nightly.json"), "w") as fh:
            json.dump({"started": "2026-12-15 10:00", "commit": self.tip, "finished": "2026-12-15 10:20",
                       "result": "red", "failed": ["tests/test_real_break.py"], "last_green": ""}, fh)

    def verifier(self, bad=()):
        """Verifies every quote but the ones named in BAD (the words the owner never said)."""
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\nq=\nwhile [ $# -gt 0 ]; do "
                                   "[ \"$1\" = --quote ] && q=\"$2\"; shift; done\n"
                                   + "".join("[ \"$q\" = '%s' ] && { echo 'not found'; exit 1; }\n" % b for b in bad)
                                   + "case \"$q\" in *full*) echo 'OWNER ORDER verified ~/.claude/projects/-r/s2.jsonl 2026-12-15 11:05';;"
                                     " *) echo 'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-12-15 11:01';; esac\n")

    def test_7_verified_skip_words_publish_a_red_run_and_print_the_line(self):
        self.red()
        self.verifier()
        r = self.promote("--skip-full-run-quote", SKIP)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)
        lines = r.stdout.splitlines()
        self.assertTrue(any(l.startswith('OWNER WORDS publish ') for l in lines), lines)
        self.assertIn('OWNER WORDS skip full run: "%s" (typed 2026-12-15 11:05)' % SKIP, lines)

    def test_7b_unverified_skip_words_are_refused_as_today(self):
        self.red()
        self.verifier(bad=(SKIP,))
        r = self.promote("--skip-full-run-quote", SKIP)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)
        self.assertNotIn("OWNER WORDS skip full run", r.stdout)

    def test_7c_no_flag_on_a_red_run_is_refused_as_today(self):
        self.red()
        self.verifier()
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)
        self.assertIn("refused:", r.stdout)

    def test_7d_the_same_words_as_the_publish_quote_are_one_prompt_and_refused(self):
        self.red()
        self.verifier()
        r = self.pr("--owner-quote", "yes ship it to production", "--means", "publish the working branch to production",
                    "--skip-full-run-quote", "yes ship it to production")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_7e_a_green_run_needs_no_skip_words_and_prints_no_skip_line(self):
        self.green()
        self.verifier(bad=(SKIP,))
        r = self.promote("--skip-full-run-quote", SKIP)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("OWNER WORDS skip full run", r.stdout)

    def commit_red(self):
        self.commit_wb({"src/b.py": "b = 1\n"}, "Merge feat-b (W8)")
        self.red()

    def test_14_the_skip_is_for_one_commit_only(self):
        self.red()
        self.verifier()
        self.assertEqual(self.promote("--skip-full-run-quote", SKIP).returncode, 0)
        tip_a = self.tip
        self.commit_red()
        self.assertNotEqual(self.tip, tip_a)
        r = self.promote("--skip-full-run-quote", SKIP)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(self.git("rev-parse", "origin/main"), tip_a, "main did not move")
        self.assertIn("already used", r.stdout)

    def prompt_stub(self):
        """One owner prompt p1 with two numbered lines; the publish words and the skip words are lines 1 and 2."""
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\nq=; qs=\n"
            "while [ $# -gt 0 ]; do [ \"$1\" = --quote ] && q=\"$2\"; [ \"$1\" = --question ] && qs=\"$2\"; shift; done\n"
            "echo 'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-12-15 11:01'\necho 'prompt: p1'\n"
            "case \"$qs\" in *skip*) echo 'canonical: 2. skip the full run?'; echo 'item: 2';; "
            "'') ;; *) echo 'canonical: 1. publish?'; echo 'item: 1';; esac\n")

    def test_15_another_numbered_line_of_one_prompt_carries_the_skip_with_skip_question(self):
        self.red()
        self.prompt_stub()
        r = self.pr("--owner-quote", "1 yes 2 yes", "--question", "1. publish?", "--means", "publish the working branch to production",
                    "--skip-full-run-quote", "1 yes 2 yes", "--skip-question", "2. skip the full run?")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("OWNER WORDS skip full run:", r.stdout)

    def test_15b_the_same_prompt_without_skip_question_is_refused(self):
        self.red()
        self.prompt_stub()
        r = self.pr("--owner-quote", "yes publish", "--question", "1. publish?", "--means", "publish the working branch to production",
                    "--skip-full-run-quote", "and yes skip it")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_15c_the_same_line_twice_is_refused_even_with_skip_question(self):
        self.red()
        self.prompt_stub()
        r = self.pr("--owner-quote", "yes publish", "--question", "1. publish?", "--means", "publish the working branch to production",
                    "--skip-full-run-quote", "yes", "--skip-question", "1. publish?")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_7f_the_flag_is_not_for_the_direct_path(self):
        r = self.pr("--task", "t", "--branch", "b", "--skip-full-run-quote", SKIP)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
