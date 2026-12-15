"""requirements/relay-verify.md F: a failed relayed verify -> the receiver sends the CEO one line (reason + pointer).

The approval commands print one RELAY REPAIR line when a relayed verify (--relayed-from) is refused; the CEO repairs
and re-relays; only the CEO asks the owner. A verify that is not relayed prints no such line.
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_agent_checks import ApprovalCase, only_own, read, sender_repo  # noqa: E402

REFUSED = ("#!/usr/bin/env bash\nprintf '%%s\\n' \"$@\" >> %s\necho '-- end'  >> %s\n"
           "echo 'OWNER ORDER not verified: the pointed record is a tool_result record, not a prompt he typed'\n"
           "exit 1\n")
PTR = "/home/x/.claude/projects/-sender/s1.jsonl#u-42"
HEAD = "RELAY REPAIR (send the CEO this one line): "


@only_own
class TestRelayRepair(ApprovalCase):

    def setUp(self):
        super().setUp()
        self.repo.write_bin_script("agent-owner-order.sh", REFUSED % (self.log, self.log))
        self.sender = sender_repo(self.repo.base)

    def repair_lines(self, result):
        return [l for l in (result.stdout + result.stderr).splitlines() if l.startswith("RELAY REPAIR")]

    def target(self, *extra):
        return self.af("todo", "target", "t", "production", "--owner-quote", "the footer one can go live",
                       "--means", "publish t to production", *extra)

    def test_f_a_refused_relay_prints_one_repair_line_with_reason_and_pointer(self):
        r = self.target("--relayed-from", self.sender, "--pointer", PTR)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        (line,) = self.repair_lines(r)
        self.assertTrue(line.startswith(HEAD), line)
        for part in ("reason: the pointed record is a tool_result record, not a prompt he typed",
                     "from: %s" % self.sender, "pointer: %s" % PTR, 'quote: "the footer one can go live"',
                     "action: publish t to production"):
            self.assertIn(part, line)
        self.assertEqual(line.count("\n"), 0)

    def test_f_the_old_form_says_there_is_no_pointer(self):
        r = self.target("--relayed-from", self.sender)
        (line,) = self.repair_lines(r)
        self.assertIn("pointer: none (old form)", line)

    def test_f_never_tells_anyone_to_type_it_again(self):
        r = self.target("--relayed-from", self.sender, "--pointer", PTR)
        text = (r.stdout + r.stderr).lower()
        for bad in ("another window", "type it again", "ask the owner", "ask him"):
            self.assertNotIn(bad, text)

    def test_f_every_approval_command_prints_it(self):
        self.ok("todo", "checks", "t", "UI CHECK,OWNER SIGN")
        for args in (("todo", "checks", "t", "--remove", "UI CHECK", "--owner-quote", "skip the ui check for t please",
                      "--means", "leave out UI CHECK for t"),
                     ("check", "t", "OWNER SIGN", "pass", "--by", "owner", "--owner-quote", "yes, the new roles are fine",
                      "--means", "sign the new roles of t"),
                     ("todo", "add", "p", "small", "publish it", "10", "--target", "production", "--owner-quote",
                      "merge the export fix to main after done", "--means", "publish p to production")):
            with self.subTest(args=args[:2]):
                r = self.af(*(args + ("--relayed-from", self.sender, "--pointer", PTR)))
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertEqual(len(self.repair_lines(r)), 1, r.stdout + r.stderr)

    def test_f_a_local_verify_prints_no_repair_line(self):
        r = self.target()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(self.repair_lines(r), [])


from test_agent_promote import PromoteCase  # noqa: E402


class TestRelayRepairPromote(PromoteCase):

    def test_f_a_refused_relayed_publish_prints_the_repair_line(self):
        log = os.path.join(self.repo.base, "verify.log")
        self.repo.write_bin_script("agent-owner-order.sh", REFUSED % (log, log))
        sender = sender_repo(self.repo.base)
        self.green()
        r = self.promote("--relayed-from", sender, "--pointer", PTR)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        lines = [l for l in (r.stdout + r.stderr).splitlines() if l.startswith("RELAY REPAIR")]
        self.assertEqual(len(lines), 1, r.stdout + r.stderr)
        self.assertIn("pointer: %s" % PTR, lines[0])
        self.assertIn("action: publish the working branch to production", lines[0])


class TestRelayRepairRule(unittest.TestCase):

    def test_f_the_rule_says_who_asks_the_owner(self):
        text = read("rules", "approval.md")
        lines = [l for l in text.splitlines() if "RELAY REPAIR" in l]
        self.assertTrue(lines, "rules/approval.md names the RELAY REPAIR line")
        joined = " ".join(lines)
        self.assertIn("CEO", joined)
        self.assertIn("only the CEO asks the owner", joined)
        self.assertIn("never", joined)


if __name__ == "__main__":
    unittest.main()
