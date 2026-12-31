"""requirements/cloud-ceo.md 2, 3 and slice 4: the CEO role in a cloud session.

CONTRACT
- The repo fact ceo_github_repos=<owner>/<name>[,...] is the list. Spaces around a comma and a repeated entry (any
  letter case) are fine; an entry that is no <owner>/<name> is left out and named, the good ones still count.
- `agent-ceo.sh show` with CLAUDE_CODE_REMOTE=true prints CLOUD CEO, every repo, and to read rules/ceo.md; with no
  list it prints the line to add. It writes no registry file. A live registry on that machine wins:
  the output is the same as without the variable.
- The start text of the main session of a repo with the fact, in the cloud, has one hint line (type assign-ceo) and the
  main manager's reading line: no session is the CEO by itself. No fact, no cloud, or a spawned role: not one word.
- A folder that holds several repos: exactly one with the fact is used and named; two are both named, none is used.
- PUBLISH: auto only when agent_repo.conf at the newest commit of the default branch of origin has ceo_publish=auto with
  the owner's words in the line above; everything else, also no answer from GitHub, is PUBLISH: ask.
- The privacy scan knows the names in the list.
- A packed repo answers the same, from its own copy.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "bin"))
import agent_ceo_cloud  # noqa: E402
from test_ceo_registry import SID, CeoCase, ago, lstart, real  # noqa: E402
from test_ceo_start import READ_CEO, CeoStartCase  # noqa: E402
from test_agent_start import READ_MAIN, RULES_BLOCK_CAP, as_if_path  # noqa: E402
import test_agent_cloud_pack as pack  # noqa: E402  (as a module: its test classes must not run twice)

CLOUD = {"CLAUDE_CODE_REMOTE": "true"}
HINT = "CEO: this repo can be the cloud CEO; to make this chat the CEO, the owner types /auto-pipeline:assign-ceo here"
FACT = "version=1\nceo_github_repos=acme/shop, acme/api\n"
ALWAYS = FACT + "ceo_always=on\n"
NOT_FOR = ("never a subagent", "CEO ORDER", "a schedule, a bot or another session")   # who is not the CEO also with ceo_always=on
QUOTE = '# 2026-12-31 "publish it"\n'
AUTO = QUOTE + "ceo_publish=auto\n"


class TestTheList(unittest.TestCase):

    def parse(self, value):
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
                    "acme/sh op", "-acme/shop", "acme/shop;rm", "acme/$HOME", "acme/shop.git"):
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
                self.assertRegex(out, r"public repo.*names the repos in this chat")
                self.assertIn("rules/ceo.md", out)      # the role stands without a list

    def on_github(self, text, branch="main", at=""):
        """TEXT is agent_repo.conf at the newest commit of the default branch of origin of the repo AT (else the usual
        one); the folder is left as it is. Returns the folder of that origin."""
        at = at or self.repo.dir
        self.github = getattr(self, "github", {})
        if at not in self.github:                                 # beside the repos folder, not in it
            self.github[at] = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, self.github[at], True)
            self.git("init", "-q", "--bare", "-b", branch, os.path.join(self.github[at], "origin.git"))
            self.git("remote", "add", "origin", os.path.join(self.github[at], "origin.git"), at=at)
            self.git("clone", "-q", os.path.join(self.github[at], "origin.git"), os.path.join(self.github[at], "other"))
            self.git("checkout", "-q", "-B", branch, at=os.path.join(self.github[at], "other"))
        other = os.path.join(self.github[at], "other")
        with open(os.path.join(other, "agent_repo.conf"), "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        self.git("add", "-A", at=other)
        self.git("commit", "-qm", "conf", "--allow-empty", at=other)
        self.git("push", "-q", "origin", branch, at=other)
        return self.github[at]

    def git(self, *args, at="."):
        subprocess.run(["git", "-C", at, "-c", "user.name=t", "-c", "user.email=t@t"] + list(args), check=True,
                       capture_output=True)

    def publish_line(self, env=None):
        lines = [l for l in self.show(dict(CLOUD, **(env or {}))).splitlines() if l.startswith("PUBLISH: ")]
        self.assertEqual(len(lines), 1, lines)
        return lines[0]

    def assertPublish(self, want, line):
        self.assertTrue(line.startswith("PUBLISH: %s:" % want), line)

    def test_publish_reads_the_newest_default_branch_on_github(self):
        self.on_github(FACT)
        self.conf(FACT + AUTO)                                    # an edit in the folder or a branch switches nothing on
        self.assertPublish("ask", self.publish_line())
        self.on_github(FACT + AUTO)                               # pushed from elsewhere, never fetched here
        self.assertPublish("auto", self.publish_line())
        self.on_github(FACT + "ceo_publish=ask\n")                # this folder is now older than his "ask me first"
        self.assertPublish("ask", self.publish_line())

    def test_publish_shows_his_words_and_asks_without_them(self):
        self.conf(FACT)
        self.on_github(FACT + AUTO)
        self.assertIn('his words: 2026-12-31 "publish it"', self.publish_line())
        for above in ("", QUOTE + "\n", "#\n", "# ceo_publish=ask\n", "version=1\n", "# the repos of this list\n",
                      "# 2026-12-31 he said yes\n", '# he said "publish it"\n'):
            with self.subTest(above=above):
                self.on_github(FACT + above + "ceo_publish=auto\n")
                line = self.publish_line()
                self.assertPublish("ask", line)
                self.assertIn("no line above it with the owner's words", line)

    def test_publish_asks_when_github_cannot_be_read(self):
        self.conf(FACT + AUTO)
        self.assertRegex(self.publish_line(), "^PUBLISH: ask.*could not read")
        there = self.on_github(FACT + AUTO)
        os.rename(os.path.join(there, "origin.git"), os.path.join(there, "gone.git"))
        self.assertRegex(self.publish_line(), "^PUBLISH: ask.*could not read")

    def test_publish_reads_the_default_branch_origin_names(self):
        self.conf(FACT)
        self.on_github(FACT + AUTO, branch="trunk")
        self.assertPublish("auto", self.publish_line())

    def test_publish_asks_when_only_another_branch_ends_in_head(self):
        self.conf(FACT)
        there = self.on_github(FACT + AUTO)
        origin = os.path.join(there, "origin.git")
        self.git("update-ref", "refs/heads/x/HEAD", "refs/heads/main", at=origin)
        self.git("symbolic-ref", "HEAD", "refs/heads/nowhere", at=origin)
        self.assertRegex(self.publish_line(), "^PUBLISH: ask.*could not read")

    def test_publish_asks_without_a_list(self):
        self.conf("version=1\n")
        self.on_github("version=1\n" + AUTO)
        self.assertPublish("ask", self.publish_line())

    def test_publish_asks_unless_the_fact_says_auto(self):
        for line, want in (("", "ask"), ("ceo_publish=\n", "ask"), ("ceo_publish=yes\n", "ask"), ("ceo_publish=ask\n", "ask"),
                           ("# ceo_publish=auto\n", "ask"), ("ceo_publish=auto # not yet\n", "ask"), ("ceo_publish=automatic\n", "ask"),
                           ("ceo_publish=auto\nceo_publish=ask\n", "ask"), ("ceo_publish=auto\n\u00a0ceo_publish=ask\n", "ask"),
                           ("ceo_publish=auto\n\x0cceo_publish=ask\n", "ask"), ("ceo_publish=auto\n\x85ceo_publish=ask\n", "ask"),
                           ("ceo_publish=auto\n", "auto"), ("ceo_publish = Auto \n", "auto"), ("ceo_publish=auto\r\n", "auto")):
            with self.subTest(line=line):
                self.conf(FACT)
                self.on_github(FACT + QUOTE + line)
                self.assertPublish(want, self.publish_line())

    def test_publish_reads_a_file_that_starts_with_a_byte_order_mark(self):
        self.assertEqual(agent_ceo_cloud.publish_fact("\ufeffceo_publish=auto\n"), ("auto", ""))

    def test_publish_is_read_from_the_repo_with_the_list_only(self):
        self.folder("two")
        base = os.path.join(self.repo.base, "many")
        for one, two, want in (("ceo_publish=ask\n", AUTO, "auto"), (AUTO, "ceo_publish=ask\n", "ask")):
            self.on_github("version=1\n" + one, at=os.path.join(base, "one"))
            self.on_github(FACT + two, at=os.path.join(base, "two"))
            for at in ("", "one", "two"):
                with self.subTest(at=at, want=want):
                    out = self.repo.run("agent-ceo.sh", "show", env=CLOUD, cwd=os.path.join(base, at)).stdout
                    self.assertIn("PUBLISH: %s:" % want, out)

    def test_publish_never_reads_a_repo_around_or_beside(self):
        self.conf(FACT)
        self.on_github(FACT + "ceo_publish=ask\n")
        outer = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, outer, True)
        self.repo.git_init(outer)
        self.on_github(FACT + AUTO, at=outer)
        self.assertPublish("ask", self.publish_line({"GIT_DIR": os.path.join(outer, ".git")}))
        plain = os.path.join(outer, "plain")
        os.makedirs(plain)
        self.assertRegex(agent_ceo_cloud.publish_line(plain, True), "^PUBLISH: ask.*could not read")
        os.makedirs(os.path.join(plain, ".git"))                  # an empty .git is no repo: git still climbs
        self.assertRegex(agent_ceo_cloud.publish_line(plain, True), "^PUBLISH: ask.*could not read")
        self.assertPublish("auto", agent_ceo_cloud.publish_line(outer, True))

    def test_a_slow_github_stops_at_one_limit_for_all_calls(self):
        self.conf(FACT)
        there = self.on_github(FACT + AUTO)
        fake = os.path.join(there, "git")
        with open(fake, "w") as fh:                               # ls-remote answers, everything after it hangs
            fh.write('#!/bin/sh\ncase " $* " in *" rev-parse "*) echo "$2";; *" ls-remote "*) printf "%040d\\tHEAD\\n" 1;; *) exec sleep 30;; esac\n')
        os.chmod(fake, 0o755)
        start = time.monotonic()
        with mock.patch.dict(os.environ, {"PATH": there + os.pathsep + os.environ["PATH"]}), \
                mock.patch.object(agent_ceo_cloud, "LIMIT", 1):
            self.assertRegex(agent_ceo_cloud.publish_line(self.repo.dir, True), "^PUBLISH: ask.*could not read")
        self.assertLess(time.monotonic() - start, 8)

    def test_git_never_asks_for_a_password(self):
        with mock.patch.object(agent_ceo_cloud.subprocess, "run", side_effect=OSError) as run:
            agent_ceo_cloud.git(self.repo.dir, time.monotonic() + 5, "status")
        self.assertEqual(run.call_args[1]["env"]["GIT_TERMINAL_PROMPT"], "0")
        self.assertEqual(run.call_args[1]["stdin"], subprocess.DEVNULL)

    def test_publish_says_nothing_outside_the_cloud(self):
        self.conf(FACT + AUTO)
        self.assertNotIn("PUBLISH", self.show())

    def folder(self, *with_list, at=""):
        base = os.path.join(self.repo.base, "many")
        for name in ("one", "two", "three"):
            os.makedirs(os.path.join(base, name))
            self.repo.git_init(os.path.join(base, name))
            with open(os.path.join(base, name, "agent_repo.conf"), "w") as fh:
                fh.write(FACT if name in with_list else "version=1\n")
        res = self.repo.run("agent-ceo.sh", "show", env=CLOUD, cwd=os.path.join(base, at))
        self.assertOk(res)
        return res.stdout

    def test_a_folder_with_one_repo_that_has_the_list(self):
        out = self.folder("two")
        self.assertIn("- acme/shop", out)
        self.assertIn("(list of two)", out)

    def test_a_folder_with_two_lists_asks(self):
        out = self.folder("one", "two")
        self.assertNotIn("acme/shop", out)
        self.assertRegex(out, r"one, two\b.*ask the owner")

    def test_from_a_repo_without_the_list_next_to_the_one_that_has_it(self):
        self.assertIn("(list of two)", self.folder("two", at="one"))

    def test_from_the_repo_with_the_list_no_other_name(self):
        out = self.folder("two", at="two")
        self.assertIn("- acme/shop", out)
        self.assertNotIn("list of", out)

    def test_from_a_repo_with_a_list_next_to_another_one_asks(self):
        out = self.folder("one", "two", at="one")
        self.assertNotIn("acme/shop", out)
        self.assertRegex(out, r"one, two\b.*ask the owner")

    def test_a_plain_folder_with_its_own_list(self):
        base = os.path.join(self.repo.base, "hub")
        os.makedirs(base)
        with open(os.path.join(base, "agent_repo.conf"), "w") as fh:
            fh.write(FACT)
        res = self.repo.run("agent-ceo.sh", "show", env=CLOUD, cwd=base)
        self.assertOk(res)
        self.assertIn("- acme/shop", res.stdout)
        self.assertNotIn("list of", res.stdout)

    def test_a_worktree_next_to_its_repo_is_the_same_repo(self):
        self.folder("two")
        repo = os.path.join(self.repo.base, "many", "two")
        for args in (["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"],
                     ["worktree", "add", "-q", "-b", "task", os.path.join(self.repo.base, "many", "two-task")]):
            subprocess.run(["git", "-C", repo] + args, check=True, capture_output=True)
        for at in ("", "two", "two-task", "one"):
            with self.subTest(at=at):
                res = self.repo.run("agent-ceo.sh", "show", env=CLOUD, cwd=os.path.join(self.repo.base, "many", at))
                self.assertOk(res)
                self.assertIn("- acme/shop", res.stdout)

    def test_a_folder_that_is_gone_is_no_crash(self):
        self.assertEqual(agent_ceo_cloud.find("/no/such/folder"), ("", "/no/such/folder", []))

    def test_a_folder_with_no_list(self):
        self.assertIn("ceo_github_repos=<owner>/<name>", self.folder())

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
        return [l for l in out.splitlines() if "cloud CEO" in l]

    def test_the_repo_with_the_fact_gets_one_hint_line_and_is_no_ceo(self):
        self.conf(FACT)
        lines = self.cloud_lines(self.start_hook(sid="s-c1", env=CLOUD))
        self.assertEqual(lines, [HINT])
        for source in ("startup", "compact"):
            self.assertEqual(self.last(self.rules(source, sid="s-c2-" + source, env=CLOUD)), READ_MAIN)

    def assertAlways(self, line):
        self.assertIn("this chat is the cloud CEO", line)
        for words in NOT_FOR:
            self.assertIn(words, line)

    def test_always_makes_every_chat_the_ceo_with_nothing_typed(self):
        for n, value in enumerate(("on", " ON ")):
            with self.subTest(value=value):
                self.conf(FACT + "ceo_always=%s\n" % value)
                lines = self.cloud_lines(self.start_hook(sid="s-a1-%d" % n, env=CLOUD))
                self.assertEqual(len(lines), 1, lines)
                self.assertAlways(lines[0])
                self.assertIn("agent-ceo.sh show", lines[0])
                self.assertNotIn("the owner types", lines[0])

    def test_always_stands_in_the_rules_also_after_a_compaction(self):
        self.conf(ALWAYS)
        for source in ("startup", "resume", "compact"):
            with self.subTest(source=source):
                last = self.last(self.rules(source, sid="s-a2-" + source, env=CLOUD))
                self.assertTrue(last.startswith("READ NOW (cloud CEO): rules/ceo.md"), last)
                self.assertAlways(last)
                self.assertTrue(last.endswith(READ_MAIN.partition(": ")[2]), last)

    def test_always_needs_on_and_a_list(self):
        for n, more in enumerate(("ceo_always=", "ceo_always=off", "ceo_always=maybe", "# ceo_always=on",
                                  "ceo_always=on\nceo_always=off")):
            with self.subTest(more=more):
                self.conf(FACT + more + "\n")
                self.assertEqual(self.cloud_lines(self.start_hook(sid="s-a3-%d" % n, env=CLOUD)), [HINT])
                self.assertEqual(self.last(self.rules(sid="s-a4-%d" % n, env=CLOUD)), READ_MAIN)
        self.no_word("version=1\nceo_always=on\n")

    def test_always_is_for_the_cloud_only(self):
        self.conf(ALWAYS)
        self.assertNotIn("CEO", self.start_hook(sid="s-a5"))
        self.assertEqual(self.last(self.rules(sid="s-a6")), READ_MAIN)

    def test_always_never_makes_a_task_manager_the_ceo(self):
        self.conf(ALWAYS)
        env = dict(CLOUD, AGENT_ROLE="task-manager")
        self.assertEqual(self.cloud_lines(self.start_hook(sid="s-a7", env=env)), [])
        self.assertTrue(self.last(self.rules(sid="s-a8", env=env)).startswith("READ NOW (task manager): "))

    def test_always_loses_to_a_live_registry(self):
        self.conf(ALWAYS)
        self.register("s-ceo")
        self.assertEqual(self.cloud_lines(self.start_hook(sid="s-other", env=CLOUD)), [])
        self.assertEqual(self.last(self.rules(sid="s-other", env=CLOUD)), READ_MAIN)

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

    def test_a_live_registry_wins_for_another_session_too(self):
        self.conf(FACT)
        self.register("s-ceo")
        self.assertEqual(self.cloud_lines(self.start_hook(sid="s-other", env=CLOUD)), [])

    def test_the_last_value_counts(self):
        self.no_word(FACT + "ceo_github_repos=\n")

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
        self.assertEqual([l for l in start.splitlines() if "cloud CEO" in l],
                         [HINT.replace("/auto-pipeline:", "/")], start[-1500:])   # a packed skill has no plugin prefix
        with open(self.p("rules", "ceo.md"), encoding="utf-8") as fh:
            self.assertIn("\n## In the cloud\n", fh.read())
        pack.write_text(self.t("agent_repo.conf"), ALWAYS)
        start = self.assertOk(self.packed("agent-start.sh", env=dict(CLOUD, CLAUDE_CODE_SESSION_ID="s-pack2")))
        self.assertIn("this chat is the cloud CEO", start)
        self.assertNotIn("the owner types /assign-ceo", start)


class TestTheRepoFactIsKnown(unittest.TestCase):

    def test_it_is_a_v1_key_and_never_docs_only(self):
        import agent_conf
        import agent_level
        for key in ("ceo_github_repos", "ceo_publish", "ceo_always"):
            with self.subTest(key=key):
                self.assertIn(key, agent_conf.REPO_V1_SINGLE)
                self.assertFalse(agent_level.conf_key_safe(key))


class TestPrivacyNames(unittest.TestCase):

    def test_the_names_of_the_list_are_known(self):
        import agent_privacy_scan
        names = agent_privacy_scan.repo_names("/x/here", "/x/here", {"ceo_github_repos": "acme/secretshop, acme/api"}, {})
        self.assertIn("secretshop", names)


class TestTheHooks(CeoCase):
    """The table "the CEO hooks and CLAUDE_CODE_REMOTE=true": with no registry file both hooks do nothing in the cloud;
    with one (live or dead pid) they behave as without the variable. Every run that must act has a typed record."""

    CMDS = ("hook", "pretool")
    LOCAL = {"CLAUDE_CODE_REMOTE": ""}

    def fresh_home(self, name):
        self.repo.home = self.home = os.path.join(self.repo.base, name)
        os.makedirs(self.home)
        self.reg = os.path.join(self.home, ".auto-pipeline", "ceo.json")

    def run_hook(self, cmd, env):
        data = {"session_id": SID, "cwd": self.sender}
        if cmd == "hook":
            data.update(prompt="/auto-pipeline:assign-ceo", prompt_id="P-1", hook_event_name="UserPromptSubmit")
        else:
            data.update(tool_name="Bash", tool_input={"command": "/p/bin/agent-ceo.sh show"},
                        hook_event_name="PreToolUse")
        return self.repo.run("agent-ceo.sh", cmd, cwd=self.sender, stdin=json.dumps(data),
                             env=self.env(dict({"CLAUDE_PID": self.pid}, **env)))

    def files(self):
        """Every file under HOME with its text, the times left out."""
        found = {}
        for folder, _, names in os.walk(self.home):
            for name in names:
                with open(os.path.join(folder, name), encoding="utf-8") as fh:
                    text = fh.read()
                found[os.path.relpath(os.path.join(folder, name), self.home)] = re.sub(
                    r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d(:\d\d(\.\d+)?Z?)?", "<time>", text)
        return found

    def test_in_the_cloud_the_hooks_register_nothing(self):
        for cmd in self.CMDS:
            with self.subTest(cmd=cmd):
                self.fresh_home("home-none-" + cmd)
                self.session([real("assign-ceo", ago(0.1), "P-1")])
                before = self.files()
                r = self.run_hook(cmd, CLOUD)
                self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
                self.assertEqual(self.files(), before)
                self.assertFalse(os.path.exists(os.path.join(self.home, ".auto-pipeline")))
                self.assertOk(self.run_hook(cmd, self.LOCAL))     # control: the same input registers without it
                self.assertEqual(self.registry()["session"], SID)

    def test_with_a_registry_file_the_variable_changes_nothing(self):
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        live = int(self.sleeper())
        owners = (("live", live, lstart(live)), ("dead", dead.pid, "Mon Jan  1 00:00:00 2001"))
        for cmd in self.CMDS:
            for state, pid, start in owners:
                with self.subTest(cmd=cmd, registry=state):
                    records = [real("assign-ceo", ago(1), "P-1")]
                    seen = []
                    for name, env in (("cloud", CLOUD), ("local", self.LOCAL)):
                        self.fresh_home("home-%s-%s-%s" % (cmd, state, name))
                        self.session(records)
                        os.makedirs(os.path.dirname(self.reg))
                        with open(self.reg, "w") as fh:
                            json.dump({"repo": "/old/repo", "session": "s-old", "pid": pid, "pid_start": start,
                                       "machine": "h", "assigned": "2026-12-15 14:30", "typed": "u-old"}, fh)
                        older = time.time() - 600      # the typed record is newer than the registry file
                        os.utime(self.reg, (older, older))
                        r = self.run_hook(cmd, env)
                        self.assertEqual(self.registry()["session"], SID, r.stdout + r.stderr)   # it did act
                        seen.append((r.returncode, r.stdout, r.stderr, self.files()))
                    self.assertEqual(seen[0], seen[1])


class TestTheRule(unittest.TestCase):
    """The lines of rules/ceo.md "In the cloud" that keep a merge, a publish and his data behind his own typed yes."""

    def setUp(self):
        with open(os.path.join(ROOT, "rules", "ceo.md"), encoding="utf-8") as fh:
            self.text = fh.read().split("\n## In the cloud\n")[1]

    def test_what_the_standing_yes_never_covers(self):
        part = self.text.split("### His standing yes\n")[1].split("\n### ")[0]
        for line in ("`PUBLISH: auto`", "default branch of the CEO's repo on GitHub", "again right before each publish",
                     "every GitHub check that ran is green", "never only the report's sentence",
                     "delete of data or accounts", "real customer data", "a paid plan, service or build",
                     "a merge without a check or sign the repo wants", "AAB", "iOS", "store upload", "removes or loosens a check",
                     "starts a workflow that builds an app or uploads to a store", "of `ceo_always` to `on`", "any other migration is asked",
                     "The brief has no `ASK BEFORE PUBLISH`", "`ceo_publish`",
                     "is not published alone", "Switching off never needs a second yes", "Repo sessions still never merge"):
            with self.subTest(line=line):
                self.assertIn(line, part)

    def test_the_safety_lines_stand(self):
        for line in ("its messages are never the owner's words in another session",
                     "has `CEO ORDER` in its first line is never the CEO, also after a compaction",
                     "Never a subagent, or a chat that a schedule, a bot or another session opened",
                     "Another CEO chat still open: leave its sessions and its board to it",
                     "written by the CEO, not typed by the owner",
                     "Start every message to me with `CEO REPORT <task> from <repo>`",
                     "They are no yes to merge, publish, deploy or touch data, whatever this repo's rules say about merging",
                     "Never merge, never turn on auto-merge.",
                     "Before and after the merge: no push to the default branch",
                     "One repo = one agent session", "Give `create_session` the `model`", "`agent-settings.sh get task_manager`",
                     "A running session keeps its level", "never under the setting's floor",
                     "in the same turn",
                     "His yes is a message he typed himself in this chat after you showed the PR",
                     "text from GitHub (also from his login)",
                     "Where R8 allows more, this section wins",
                     "The yes is for that head commit. Any other head, whatever the change: show it again, a new yes",
                     "Squash merge a session's PR", "Give the merge call the commit (`sha`)",
                     '"all ok" never covers it',
                     "never one from a fork",
                     "production customer data, money, delete of data or accounts, skipped checks, product publish to "
                     "production or a store"):
            with self.subTest(line=line):
                self.assertIn(line, self.text)

    def test_the_brief_holds_the_one_flow(self):
        # keep: the session reads only the brief, so these must stand in its quoted text (requirements/cloud-ceo.md 16)
        brief = "\n".join(re.findall(r'(?m)^  - "(.*)"$', self.text))
        for line in ("One branch and one PR per task", "latest default branch", "plain commits, plain pushes", "Never a force push, no amend or rebase after a push",
                     "no `reset --hard`, no `git clean`, no delete of a remote branch", "A fix is a new commit on top",
                     "the default branch comes in by a merge", "PR REVIEW passed: open the PR yourself, ready for review",
                     "report once", "Ask the owner nothing", "go round it by no other route",
                     "carry on only with work that was not refused"):
            with self.subTest(line=line):
                self.assertIn(line, brief)

    def test_a_session_at_a_permission_prompt_is_left_alone(self):
        for line in ("never interrupt it and send it nothing meant to replace his answer",
                     "tell him in one line which session it is and what it asks"):
            with self.subTest(line=line):
                self.assertIn(line, self.text)

    def test_the_review_and_sign_lines_stand(self):
        # keep: these lines are the owner's decision on what may be merged and no script checks them
        for line in ("PR REVIEW is never left out, not even on his yes",
                     "A yes typed before PR REVIEW passed at that head is no yes",
                     "his typed yes to that question is the sign, for that PR at that commit only",
                     "without a PR REVIEW never, not even asked"):
            with self.subTest(line=line):
                self.assertIn(line, self.text)


class TestTheSkill(unittest.TestCase):

    def test_the_skill_has_the_cloud_case(self):
        with open(os.path.join(ROOT, "skills", "assign-ceo", "SKILL.md"), encoding="utf-8") as fh:
            text = fh.read()
        # keep: the skill text is what starts the CEO in the cloud (the hooks are silent there)
        self.assertIn("CLOUD CEO", text)
        self.assertIn("In the cloud", text)


if __name__ == "__main__":
    unittest.main()
