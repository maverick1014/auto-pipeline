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
        """A verifier that prints prompt:/canonical:/item: lines: the publish words and the skip words may be two
        numbered lines of ONE prompt p1 (words containing "SAME"), else the skip words are their own prompt p2."""
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\nq=; qs=\n"
            "while [ $# -gt 0 ]; do [ \"$1\" = --quote ] && q=\"$2\"; [ \"$1\" = --question ] && qs=\"$2\"; shift; done\n"
            "echo 'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-12-15 11:01'\n"
            "case \"$q\" in *SAME*) echo 'prompt: p1';; *skip*) echo 'prompt: p2';; *) echo 'prompt: p1';; esac\n"
            "case \"$q\" in *skip*) echo 'canonical: 2. skip the full run?'; echo 'item: 2';; "
            "*) [ -n \"$qs\" ] && { echo 'canonical: 1. publish?'; echo 'item: 1'; };; esac\nexit 0\n")

    def test_15_skip_words_from_the_publish_prompt_are_refused_whatever_the_line(self):
        self.red()
        self.prompt_stub()
        for skip, extra in (("SAME skip the full run", ()), ("SAME 2. yes", ()),
                            ("SAME skip the full run", ("--skip-question", "2. skip the full run?")),
                            ("SAME skip the full run", ("--skip-time", "2026-12-15 11:01"))):
            with self.subTest(skip=skip, extra=extra):
                r = self.pr("--owner-quote", "SAME publish", "--question", "1. publish?",
                            "--means", "publish the working branch to production", "--skip-full-run-quote", skip, *extra)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)
                self.assertIn("same owner prompt", r.stdout)

    def test_15b_its_own_prompt_goes_and_a_second_tip_is_refused_with_any_extra_flag(self):
        self.red()
        self.prompt_stub()
        words = "yes publish"
        r = self.pr("--owner-quote", words, "--question", "1. publish?", "--means", "publish the working branch to production",
                    "--skip-full-run-quote", "skip it")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        tip_a = self.tip
        self.commit_red()
        for extra in ((), ("--question", "2. skip the full run?"), ("--time", "2026-12-15 11:01"),
                      ("--skip-question", "2. skip the full run?"), ("--skip-time", "2026-12-15 11:01")):
            with self.subTest(extra=extra):
                r = self.pr("--owner-quote", words, "--question", "1. publish?", "--means", "publish the working branch to production",
                            "--skip-full-run-quote", "skip it", *extra)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertEqual(self.git("rev-parse", "origin/main"), tip_a, "main did not move")

    def test_15c_skip_question_alone_is_accepted_and_an_unknown_skip_flag_is_not(self):
        self.red()
        self.verifier()
        r = self.promote("--skip-full-run-quote", SKIP, "--skip-question", "2. skip?")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.promote("--skip-full-run-quote", SKIP, "--skip-nope", "x")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_7f_the_flag_is_not_for_the_direct_path(self):
        r = self.pr("--task", "t", "--branch", "b", "--skip-full-run-quote", SKIP)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


class TestSkipOwnTimeQuestionSource(tp.PromoteCase):
    """skip-quote-time: --skip-time, --skip-question, --skip-relayed-from belong to the skip words alone."""

    red = TestSkipFullRunQuote.red

    def state(self):
        path = os.path.join(self.repo.dir, "agent_state.txt")
        return open(path, encoding="utf-8").read() if os.path.exists(path) else ""

    PUB = "yes ship it to production"
    OK = "ok skip"

    def stub(self, pub_repo="", skip_repo=""):
        """Publish words: prompt P1 (11:01). Skip words "ok skip": in two prompts, 10:00 (P3) and 11:30 (P2), and
        in P1 at 11:01; without --time they are ambiguous. "2. ok" is ambiguous without --question."""
        self.repo.write_bin_script("agent-owner-order.sh", """#!/usr/bin/env bash
q=; t=; qs=; repo=
while [ $# -gt 0 ]; do case "$1" in --quote) q="$2";; --time) t="$2";; --question) qs="$2";; --repo) repo="$2";; esac; shift; done
case "$q" in
  '%(pub)s') [ -z "%(pr)s" ] || [ "$repo" = "%(pr)s" ] || { echo 'wrong repo'; exit 1; }
     echo 'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-12-15 11:01'; echo 'prompt: P1';;
  '%(ok)s'|'2. ok') [ -z "%(sr)s" ] || [ "$repo" = "%(sr)s" ] || { echo 'wrong repo'; exit 1; }
     if [ "$q" = '2. ok' ]; then [ -n "$qs" ] || { echo 'ambiguous'; exit 1; }; echo 'prompt: P2'; echo 'item: 2'
        echo 'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-12-15 11:30'; exit 0; fi
     case "$t" in
       "") echo 'ambiguous: two prompts'; exit 1;;
       "2026-12-15 11:30") p=P2;; "2026-12-15 10:00") p=P3;; "2026-12-15 11:01") p=P1;; *) echo 'not found'; exit 1;;
     esac
     echo "OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl $t"; echo "prompt: $p";;
  *) echo 'not found'; exit 1;;
esac
""" % {"pub": self.PUB, "ok": self.OK, "pr": pub_repo, "sr": skip_repo})

    def go(self, *extra):
        return self.pr("--owner-quote", self.PUB, "--means", "publish the working branch to production", *extra)

    def test_a_skip_time_picks_the_prompt_and_without_it_the_words_are_ambiguous(self):
        self.red()
        self.stub()
        r = self.go("--skip-full-run-quote", self.OK)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("ambiguous", r.stdout)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)
        r = self.go("--skip-full-run-quote", self.OK, "--skip-time", "2026-12-15 11:30")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)
        self.assertIn('OWNER WORDS skip full run: "%s" (typed 2026-12-15 11:30)' % self.OK, r.stdout)

    def test_b_publish_local_and_skip_relayed_from_the_ceo_folder(self):
        import test_agent_checks as _tcr
        ceo = _tcr.sender_repo(self.repo.base)
        self.red()
        self.stub(pub_repo=self.repo.dir, skip_repo=ceo)
        r = self.go("--skip-full-run-quote", self.OK, "--skip-relayed-from", ceo, "--skip-time", "2026-12-15 11:30",
                    "--skip-question", "2. skip?")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)
        self.assertIn("OWNER WORDS skip full run", r.stdout)

    def test_f_the_stored_skip_line_names_its_source_and_question(self):
        import test_agent_checks as _tcr
        ceo = _tcr.sender_repo(self.repo.base)
        self.red()
        self.stub(pub_repo=self.repo.dir, skip_repo=ceo)
        r = self.go("--skip-full-run-quote", self.OK, "--skip-relayed-from", ceo, "--skip-time", "2026-12-15 11:30",
                    "--skip-question", "2. skip?")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        want = 'OWNER WORDS skip full run: "%s" (typed 2026-12-15 11:30) | question: "2. skip?" | relayed from %s' % (self.OK, ceo)
        self.assertIn(want, r.stdout.splitlines())
        self.assertIn(want, self.state())

    def test_b2_a_bad_skip_relayed_folder_is_refused(self):
        self.red()
        self.stub()
        for bad in ("relative/dir", self.repo.base):
            r = self.go("--skip-full-run-quote", self.OK, "--skip-relayed-from", bad, "--skip-time", "2026-12-15 11:30")
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_c_both_relayed_pass_on_different_prompts_and_refuse_the_same_prompt(self):
        import test_agent_checks as _tcr
        x = _tcr.sender_repo(self.repo.base)
        self.red()
        self.stub(pub_repo=x, skip_repo=x)
        same = self.go("--relayed-from", x, "--skip-full-run-quote", self.OK, "--skip-relayed-from", x,
                       "--skip-time", "2026-12-15 11:01")
        self.assertEqual(same.returncode, 1, same.stdout + same.stderr)
        self.assertIn("same owner prompt", same.stdout)
        self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)
        r = self.go("--relayed-from", x, "--skip-full-run-quote", self.OK, "--skip-relayed-from", x,
                    "--skip-time", "2026-12-15 11:30")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_d_skip_question_narrows_a_short_answer(self):
        self.red()
        self.stub()
        r = self.go("--skip-full-run-quote", "2. ok")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        r = self.go("--skip-full-run-quote", "2. ok", "--skip-question", "2. skip the full run?")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git("rev-parse", "origin/main"), self.tip)

    def test_e_skip_flags_without_skip_words_are_refused(self):
        self.red()
        self.stub()
        for flag, v in (("--skip-time", "2026-12-15 11:30"), ("--skip-question", "2. x"), ("--skip-relayed-from", "/x")):
            r = self.go(flag, v)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("--skip-full-run-quote", r.stdout)


if __name__ == "__main__":
    unittest.main()
