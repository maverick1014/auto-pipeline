"""requirements/relay-verify.md, Tier LOCKED: the skip words get their own exact pointer.

agent-promote.sh ... --skip-full-run-quote "<words>" --skip-pointer "<abs transcript file>#<prompt id>"
  the skip verify gets --pointer <that> in place of --skip-time; --skip-pointer with --skip-time, without
  --skip-full-run-quote, or of a bad shape (relative path, no '#id', line break, " | ") is refused before any verify.
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_agent_promote as tp  # noqa: E402
import test_agent_promote_skip as tps  # noqa: E402   (module import: its classes are not collected here)

PUB = "yes ship it to production"
OK = "ok skip"
PTR = "/home/x/.claude/projects/-ceo/s1.jsonl#u-77"


class TestSkipPointer(tp.PromoteCase):

    red = tps.TestSkipFullRunQuote.red

    def setUp(self):
        super().setUp()
        self.log = os.path.join(self.repo.base, "verify.log")
        self.repo.write_bin_script("agent-owner-order.sh", """#!/usr/bin/env bash
printf '%%s\\n' "$@" >> %s; echo '-- end' >> %s
q=; while [ $# -gt 0 ]; do [ "$1" = --quote ] && q="$2"; shift; done
echo 'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-12-15 11:30'
case "$q" in *skip*) echo 'prompt: P-skip';; *) echo 'prompt: P-pub';; esac
""" % (self.log, self.log))

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as fh:
            return [p.rstrip("\n").split("\n") for p in fh.read().split("-- end\n") if p.strip()]

    def go(self, *extra):
        return self.pr("--owner-quote", PUB, "--means", "publish the working branch to production", *extra)

    def test_the_skip_verify_gets_the_pointer_in_place_of_a_time(self):
        self.red()
        r = self.go("--skip-full-run-quote", OK, "--skip-pointer", PTR)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        skip = [c for c in self.calls() if OK in c]
        self.assertTrue(skip, self.calls())
        args = skip[-1]
        self.assertEqual(args[args.index("--pointer") + 1], PTR)
        self.assertNotIn("--time", args)
        pub = [c for c in self.calls() if PUB in c][-1]
        self.assertNotIn(PTR, pub)

    def test_bad_uses_are_refused_before_any_verify(self):
        self.red()
        for extra in (("--skip-full-run-quote", OK, "--skip-pointer", PTR, "--skip-time", "2026-12-15 11:30"),
                      ("--skip-pointer", PTR),
                      ("--skip-full-run-quote", OK, "--skip-pointer", "rel/s1.jsonl#u-1"),
                      ("--skip-full-run-quote", OK, "--skip-pointer", "/a/s1.jsonl")):
            with self.subTest(extra=extra):
                n = len(self.calls())
                r = self.go(*extra)
                self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(len(self.calls()), n)
                self.assertNotEqual(self.git("rev-parse", "origin/main"), self.tip)


if __name__ == "__main__":
    unittest.main()
