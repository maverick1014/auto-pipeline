"""requirements/cloud-ceo.md 2, 3 and slice 4: the CEO role in a cloud session.

CONTRACT
- The repo fact ceo_github_repos=<owner>/<name>[,...] is the list. Spaces around a comma and a repeated entry (any
  letter case) are fine; an entry that is no <owner>/<name> is left out and named, the good ones still count.
- `agent-ceo.sh show` with CLAUDE_CODE_REMOTE=true prints CLOUD CEO, every repo, and to read rules/ceo.md; with no
  list it prints the line to add. It writes nothing under $HOME/.auto-pipeline. A live registry on that machine wins:
  the output is the same as without the variable.
- The start text of the main session of a repo with the fact, in the cloud, has one CLOUD CEO line and the CEO reading
  line. No fact, no cloud, or a spawned role: not one word about it.
- A packed repo answers the same, from its own copy.
"""

import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "bin"))
from test_ceo_start import READ_CEO, CeoStartCase  # noqa: E402
from test_agent_start import READ_MAIN, RULES_BLOCK_CAP, as_if_path  # noqa: E402
import test_agent_cloud_pack as pack  # noqa: E402  (as a module: its test classes must not run twice)

CLOUD = {"CLAUDE_CODE_REMOTE": "true"}
FACT = "version=1\nceo_github_repos=acme/shop, acme/api\n"


class TestTheList(unittest.TestCase):

    def parse(self, value):
        import agent_ceo_cloud
        return agent_ceo_cloud.parse(value)

    def test_good_entries_in_order(self):
        self.assertEqual(self.parse("acme/shop,acme/api.js,a-b/c_d"), (["acme/shop", "acme/api.js", "a-b/c_d"], []))

    def test_spaces_empty_items_and_repeats(self):
        self.assertEqual(self.parse(" acme/shop , ,ACME/Shop,acme/api,"), (["acme/shop", "acme/api"], []))

    def test_empty(self):
        for value in ("", "  ", ",", None):
            with self.subTest(value=value):
                self.assertEqual(self.parse(value), ([], []))

    def test_a_bad_entry_is_named_and_the_good_ones_stay(self):
        for bad in ("/home/x/shop", "shop", "https://github.com/acme/shop", "acme/shop/x", "acme/", "/shop", "acme/..",
                    "acme/sh op", "-acme/shop", "acme/shop;rm", "acme/$HOME"):
            with self.subTest(bad=bad):
                self.assertEqual(self.parse("acme/api," + bad), (["acme/api"], [bad]))


class TestShow(CeoStartCase):

    def show(self, env=None):
        full = {"AGENT_FAKE_CLAUDE_PID": str(self.holder.pid)}
        full.update(env or {})
        res = self.repo.run("agent-ceo.sh", "show", env=full)
        self.assertOk(res)
        return res.stdout

    def registry_files(self):
        folder = os.path.join(self.home, ".auto-pipeline")
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

    def test_the_list_is_printed_and_nothing_is_written(self):
        self.conf(FACT)
        before = self.registry_files()
        out = self.show(CLOUD)
        self.assertTrue(out.startswith("CLOUD CEO"), out)
        self.assertIn("acme/shop", out)
        self.assertIn("acme/api", out)
        self.assertIn("rules/ceo.md", out)
        self.assertNotIn("no CEO registered", out)
        self.assertEqual(self.registry_files(), before)

    def test_a_bad_entry_is_named(self):
        self.conf("version=1\nceo_github_repos=acme/shop,/home/x/api\n")
        out = self.show(CLOUD)
        self.assertIn("acme/shop", out)
        self.assertRegex(out, r"(?m)^left out: /home/x/api\b.*<owner>/<name>")

    def test_no_list_says_what_to_add(self):
        for text in ("version=1\n", "version=1\nceo_github_repos=\n", "version=1\nceo_github_repos=shop\n"):
            with self.subTest(text=text):
                self.conf(text)
                out = self.show(CLOUD)
                self.assertIn("ceo_github_repos=<owner>/<name>", out)
                self.assertIn("agent_repo.conf", out)

    def test_outside_the_cloud_nothing_changes(self):
        self.conf(FACT)
        for env in ({}, {"CLAUDE_CODE_REMOTE": ""}, {"CLAUDE_CODE_REMOTE": "false"}):
            with self.subTest(env=env):
                self.assertTrue(self.show(env).startswith("no CEO registered"))

    def test_a_live_registry_wins(self):
        self.conf(FACT)
        self.register("s-ceo")
        plain = self.show()
        self.assertTrue(plain.startswith("CEO: "), plain)
        self.assertEqual(self.show(CLOUD), plain)

    def test_a_dead_registry_does_not_hide_the_cloud_role(self):
        self.conf(FACT)
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        self.register("s-ceo", pid=dead.pid)
        self.assertTrue(self.show(CLOUD).startswith("CLOUD CEO"))


class TestStart(CeoStartCase):

    def cloud_lines(self, out):
        return [l for l in out.splitlines() if l.startswith("CLOUD CEO")]

    def test_the_repo_with_the_fact_is_the_ceo_from_the_first_line(self):
        self.conf(FACT)
        lines = self.cloud_lines(self.start_hook(sid="s-c1", env=CLOUD))
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("2 repos", lines[0])
        self.assertIn("rules/ceo.md", lines[0])
        self.assertEqual(self.last(self.rules(sid="s-c2", env=CLOUD)), READ_CEO)

    def under_the_cap(self, source):
        self.conf(FACT)
        out = self.rules(source, sid="s-cap-" + source, env=CLOUD)
        self.assertEqual(self.last(out), READ_CEO)
        self.assertLessEqual(as_if_path(out, self.repo.plugin), RULES_BLOCK_CAP)

    def test_the_reading_block_stays_under_the_cap(self):
        self.under_the_cap("startup")

    def test_the_reading_block_after_a_compaction_too(self):
        self.under_the_cap("compact")

    def no_word(self, text):
        self.conf(text)
        self.assertNotIn("CEO", self.start_hook(sid="s-n1", env=CLOUD))
        self.assertEqual(self.last(self.rules(sid="s-n2", env=CLOUD)), READ_MAIN)

    def test_no_fact_no_word_of_it(self):
        self.no_word("version=1\n")

    def test_an_empty_fact_no_word_of_it(self):
        self.no_word("version=1\nceo_github_repos=\n")

    def test_a_commented_fact_no_word_of_it(self):
        self.no_word("version=1\n# ceo_github_repos=acme/shop\n")

    def test_not_in_the_cloud_no_word_of_it(self):
        self.conf(FACT)
        self.assertNotIn("CEO", self.start_hook(sid="s-l1"))
        self.assertEqual(self.last(self.rules(sid="s-l2")), READ_MAIN)

    def test_a_task_manager_never_is(self):
        self.conf(FACT)
        env = dict(CLOUD, AGENT_ROLE="task-manager")
        self.assertEqual(self.cloud_lines(self.start_hook(sid="s-t1", env=env)), [])
        self.assertTrue(self.last(self.rules(sid="s-t2", env=env)).startswith("READ NOW (task manager): "))

    def test_a_live_registry_wins(self):
        self.conf(FACT)
        self.register("s-ceo")
        out = self.start_hook(sid="s-ceo", env=CLOUD)
        self.assertEqual(self.cloud_lines(out), [])
        self.assertTrue([l for l in out.splitlines() if l.startswith("CEO WATCH")], out)


class TestAPackedRepo(pack.PackCase):

    def test_a_packed_repo_answers_from_its_own_copy(self):
        self.assertOk(self.pack())
        pack.write_text(self.t("agent_repo.conf"), FACT)
        out = self.assertOk(self.packed("agent-ceo.sh", "show", env=CLOUD))
        self.assertTrue(out.startswith("CLOUD CEO"), out)
        self.assertIn("- acme/api", out)
        start = self.assertOk(self.packed("agent-start.sh", env=dict(CLOUD, CLAUDE_CODE_SESSION_ID="s-pack")))
        self.assertEqual(len([l for l in start.splitlines() if l.startswith("CLOUD CEO")]), 1, start[-1500:])
        self.assertTrue(os.path.exists(self.p("rules", "ceo.md")))


class TestTheRepoFactIsKnown(unittest.TestCase):

    def test_it_is_a_v1_key_and_never_docs_only(self):
        import agent_conf
        import agent_level
        self.assertIn("ceo_github_repos", agent_conf.REPO_V1_SINGLE)
        self.assertFalse(agent_level.conf_key_safe("ceo_github_repos"))


class TestTheSkill(unittest.TestCase):

    def test_the_skill_has_the_cloud_case(self):
        with open(os.path.join(ROOT, "skills", "assign-ceo", "SKILL.md"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("CLOUD CEO", text)
        self.assertIn("In the cloud", text)


if __name__ == "__main__":
    unittest.main()
