"""requirements/relay-verify.md, Tier OPEN: a CEO order is enough (no owner words, no transcript verify).

  agent-file.sh ceo-order "<what>" --by "<sender> [<model> <effort>]"
      the sender's header must meet the decider floor (Opus 5.5 or above, the opus alias, or any Fable; effort
      medium, high, xhigh or max). Pass: one line "by CEO order: <what> (<sender> <model> <effort>)" on stdout and
      in agent_state.txt, exit 0. Else exit 1, nothing written.
  agent-promote.sh --by-ceo "<sender> [<model> <effort>]" --means "<action>"
      in place of --owner-quote, ONLY in a plugin repo (.claude-plugin/plugin.json in the repo): plugin publish is
      OPEN. In any other repo: refused "a product publish is LOCKED: his own words are needed". No verify runs.
  The LOCKED commands (todo checks --remove, todo target production, todo add --target production, check OWNER SIGN)
  never take --by-ceo: refused with "LOCKED".
"""

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_agent_checks import ApprovalCase, only_own  # noqa: E402
from test_agent_promote import PromoteCase  # noqa: E402

CEO = "maverick-ai Manager [Opus 5.5 high]"
WHAT = "merge board-eta into ap-main-maverick"
NEVER = "#!/usr/bin/env bash\necho 'verify must not run' >> %s\necho 'OWNER ORDER not verified: x'\nexit 1\n"


@only_own
class TestCeoOrderLine(ApprovalCase):

    def order(self, what=WHAT, by=CEO):
        return self.af("ceo-order", what, "--by", by)

    def test_open_an_order_at_the_floor_is_logged(self):
        r = self.order()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        want = "by CEO order: %s (maverick-ai Manager Opus 5.5 high)" % WHAT
        self.assertEqual(r.stdout.strip(), want)
        self.assertTrue(self.state().strip().splitlines()[-1].startswith(want), self.state())

    def test_open_every_model_at_the_floor(self):
        for by in ("maverick-ai Manager [Fable 5.2 medium]", "maverick-ai Manager [opus xhigh]",
                   "maverick-ai Manager [Opus 5.6 max]", "maverick-ai Manager [claude-opus-5-5 high]"):
            with self.subTest(by=by):
                self.assertEqual(self.order(by=by).returncode, 0)

    def test_open_below_the_floor_is_refused_and_nothing_is_written(self):
        for by in ("maverick-ai Manager [Sonnet 5.5 high]", "maverick-ai Manager [Haiku 5.5 max]",
                   "maverick-ai Manager [Opus 5 high]", "maverick-ai Manager [Opus 5.5 low]",
                   "maverick-ai Manager", "[Opus 5.5 high]", ""):
            with self.subTest(by=by):
                before = self.state()
                r = self.order(by=by)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertEqual(self.state(), before)

    def test_open_below_the_floor_says_so(self):
        r = self.order(by="maverick-ai Manager [Sonnet 5.5 high]")
        self.assertIn("below the decider floor", r.stdout + r.stderr)

    def test_open_an_empty_or_multi_line_what_is_refused(self):
        for what in ("", "  ", "merge a\nand b"):
            with self.subTest(what=what):
                self.assertEqual(self.order(what=what).returncode, 1)


@only_own
class TestLockedNeverTakesCeo(ApprovalCase):

    def test_locked_commands_refuse_by_ceo(self):
        self.ok("todo", "checks", "t", "UI CHECK,OWNER SIGN")
        for args in (("todo", "checks", "t", "--remove", "UI CHECK", "--by-ceo", CEO, "--means", "leave out UI CHECK"),
                     ("todo", "target", "t", "production", "--by-ceo", CEO, "--means", "publish t to production"),
                     ("todo", "add", "p", "small", "publish it", "10", "--target", "production", "--by-ceo", CEO,
                      "--means", "publish p to production"),
                     ("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--evidence", "x", "--by-ceo", CEO,
                      "--means", "sign t")):
            with self.subTest(args=args[:2]):
                n = len(self.calls())
                r = self.af(*args)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn("LOCKED", r.stdout + r.stderr)
                self.assertEqual(len(self.calls()), n)


class TestPromoteByCeo(PromoteCase):

    def setUp(self):
        super().setUp()
        self.log = os.path.join(self.repo.base, "never.log")
        self.repo.write_bin_script("agent-owner-order.sh", NEVER % self.log)

    def plugin_repo(self):
        self.commit_wb({".claude-plugin/plugin.json": json.dumps({"name": "x", "version": "0.68.0"}) + "\n"},
                       "a plugin repo")

    def by_ceo(self, *extra):
        return self.pr("--by-ceo", CEO, "--means", "publish the plugin 0.68.0", *extra)

    def test_open_a_plugin_publish_by_ceo_order(self):
        self.plugin_repo()
        self.green()
        r = self.by_ceo()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("by CEO order: publish the plugin 0.68.0 (maverick-ai Manager Opus 5.5 high)", r.stdout)
        self.assertFalse(os.path.exists(self.log), "no verify runs for a CEO order")

    def test_locked_a_product_publish_needs_his_words(self):
        self.green()
        r = self.by_ceo()
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("a product publish is LOCKED: his own words are needed", r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.log))

    def test_by_ceo_and_owner_words_are_two_sources(self):
        self.plugin_repo()
        self.green()
        r = self.by_ceo("--owner-quote", "yes ship it to production")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_below_the_floor_is_refused(self):
        self.plugin_repo()
        self.green()
        r = self.pr("--by-ceo", "maverick-ai Manager [Sonnet 5.5 high]", "--means", "publish the plugin 0.68.0")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("below the decider floor", r.stdout + r.stderr)

    def test_by_ceo_needs_means(self):
        self.plugin_repo()
        self.green()
        r = self.pr("--by-ceo", CEO)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
