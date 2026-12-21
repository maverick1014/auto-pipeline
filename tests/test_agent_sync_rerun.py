"""release-sync-rerun: clean merges of production into the working branch need no new full run.

Requirement: requirements/release-sync-rerun.md, "Owner rule after the outcome" (examples 1-15, named test_<n>_...).
Real git repos with an origin and a production branch (main); the nightly runs for real (agent-nightly.sh).
Examples 1 (publish part) and 6 use the promote fixture (agent-promote.sh).
"""

import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from test_agent_room import NetCase, PASSING  # noqa: E402
import test_agent_promote as tp  # noqa: E402

LOG = "docs/AUTO_SYNC_LOG.md"
PKG_BODY = {"version": "1.0.0", "dependencies": {}, "scripts": {"lint": "python3 qa/pkgcheck.py"}}


def pkg(**over):
    body = dict(PKG_BODY)
    body.update(over)
    return json.dumps(body) + "\n"


PKG = pkg()
FULL_SH = "python3 -m unittest discover -s tests -t .\npython3 qa/check_all.py\n"
ALPHA = "".join("line %d\n" % i for i in range(1, 21))
ALPHA_TEST = "import unittest\n\nNAME = 'alpha'\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(NAME)\n"
GUARD_TEST = "import unittest\n\nMARK = '.md'\n\n\nclass G(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(MARK)\n"
SCAN_TEST = ("import glob\nimport unittest\n\n\nclass S(unittest.TestCase):\n    def test_ok(self):\n"
             "        self.assertTrue(glob.glob('*') is not None)\n")
SCAN_MD_TEST = ("import glob\nimport unittest\n\nMARK = '.md'\n\n\nclass S(unittest.TestCase):\n    def test_ok(self):\n"
                "        self.assertTrue(glob.glob('*') is not None)\n")
RECORD = ("python3 -c \"import sys;open('%s','a').write(chr(10).join(sys.argv[1:])+chr(10))\" {tests}")


class SyncCase(NetCase):
    def setUp(self):
        super().setUp()
        self.log = os.path.join(self.repo.base, "rec.log")
        self.n = 0
        self.prepare()                    # on production: files both sides may change are there before the branch is cut
        self.commit({"src/alpha.py": ALPHA, "tests/test_alpha.py": ALPHA_TEST, "package.json": PKG,
                     "tests/fixtures/f.md": "f\n", "scripts/full.sh": FULL_SH, "qa/check_all.py": "import sys\n", "qa/pkgcheck.py": "import sys\n",
                     "apps/x/package.json": '{"name": "x", "version": "1.0.0"}\n',
                     "PROJECT_STATUS.md": "head\nl1\nl2\nl3\n", "notes.txt": "n1\nn2\nn3\n",
                     "a.bin": "base\0\n"}, "shared files")
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", "-b", "ap-main-t")
        self.git("config", "--local", "auto-pipeline.workingbranch", "ap-main-t")

    # ---- helpers
    def prepare(self, extra=(), **conf):
        keys = {"full_cmd": "python3 -m unittest discover -s tests -t .", "related_cmd": RECORD % self.log}
        keys.update(conf)
        lines = ["version=1"] + ["%s=%s" % (k, v) for k, v in keys.items() if v is not None] + list(extra)
        self.put({"agent_repo.conf": "\n".join(lines) + "\n"})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "conf")

    def commit(self, files, message="change", delete=()):
        self.put(files)
        for rel in delete:
            self.git("rm", "-q", rel)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message, "--allow-empty")
        return self.git("rev-parse", "HEAD")

    def nightly(self, *args, env=None):
        return self.repo.run("agent-nightly.sh", *args, env=env, timeout=120)

    def status_file(self):
        with open(os.path.join(self.gitdir(), "agent_nightly.json")) as fh:
            return json.load(fh)

    def raw_status(self):
        with open(os.path.join(self.gitdir(), "agent_nightly.json")) as fh:
            return fh.read()

    def ran(self):
        try:
            with open(self.log) as fh:
                return fh.read().split()
        except OSError:
            return []

    def green_full(self, files=None, **conf):
        """Commit FILES, a green full run on it; returns G."""
        self.commit(files or {"src/alpha.py": ALPHA, "tests/test_alpha.py": ALPHA_TEST}, "G")
        self.nightly("--start", "--wait")
        st = self.status_file()
        self.assertEqual((st["result"], st.get("kind")), ("green", None), st)
        return st["commit"]

    def prod(self, files, delete=()):
        """One commit on production (origin/main), cut from its tip; back on the working branch."""
        self.n += 1
        self.git("switch", "-q", "-c", "prodwork%d" % self.n, "origin/main")
        self.put(files)
        for rel in delete:
            self.git("rm", "-q", rel)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "production %d" % self.n)
        self.git("push", "-q", "origin", "HEAD:main")
        self.git("switch", "-q", "ap-main-t")

    def sync(self):
        self.git("merge", "-q", "--no-edit", "origin/main")
        return self.git("rev-parse", "HEAD")

    def release(self):
        return self.nightly("--release-ok")

    def not_ok(self, part):
        """--release-ok refuses (exit 1): one `NIGHTLY: release not ok:` line holding PART and the --start fix."""
        r = self.nightly("--release-ok")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith("NIGHTLY: release not ok: "), r.stdout)
        self.assertIn(part, r.stdout)
        self.assertIn("agent-nightly.sh --start", r.stdout)
        self.assertNotIn("--rerun", r.stdout)
        self.assertEqual(self.ran(), [])
        return r.stdout

    def ok(self, g, merges, files):
        r = self.nightly("--release-ok")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(), "NIGHTLY: release ok: green on %s; since then only clean merges of production "
                                           "(%d merges, %d files)" % (g[:7], merges, files))
        self.assertEqual(self.ran(), [], "nothing runs")

    def hand_merge(self, files):
        """Merge origin/main, whatever it says; FILES are written as the resolution (an evil merge when none conflicts)."""
        subprocess.run(["git", "-C", self.repo.dir, "merge", "-q", "--no-commit", "--no-ff", "origin/main"],
                       capture_output=True)
        self.put(files)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "merge production by hand")
        return self.git("rev-parse", "HEAD")


    # ---- the examples
    def test_1_a_clean_merge_of_production_code_and_tests_needs_no_run(self):
        g = self.green_full()
        self.prod({"src/Button.tsx": "export const B = 1\n", "src/Button.test.tsx": "test('b', () => {})\n"})
        self.sync()
        self.ok(g, 1, 2)

    def test_2_package_json_and_the_lockfile_merge_cleanly_without_a_run(self):
        g = self.green_full()
        self.prod({"package.json": pkg(dependencies={"x": "1"}), "package-lock.json": "{}\n"})
        self.sync()
        self.ok(g, 1, 2)

    def test_3_both_sides_changed_a_file_in_different_places_and_git_merges_it(self):
        self.green_full({"src/alpha.py": ALPHA, "tests/test_alpha.py": ALPHA_TEST})
        self.commit({"src/alpha.py": ALPHA.replace("line 1\n", "line 1 wb\n")}, "wb edit")
        self.nightly("--start", "--wait")
        g = self.status_file()["commit"]
        self.prod({"src/alpha.py": ALPHA.replace("line 20", "line 20 prod")})
        self.sync()
        self.assertEqual(self.git("show", "HEAD:src/alpha.py").count("wb"), 1)
        self.ok(g, 1, 1)

    def conflict_on_alpha(self):
        self.green_full()
        self.commit({"src/alpha.py": ALPHA.replace("line 5\n", "line 5 wb\n")}, "wb edit")
        self.nightly("--start", "--wait")
        g = self.status_file()["commit"]
        self.prod({"src/alpha.py": ALPHA.replace("line 5\n", "line 5 prod\n")})
        return g

    def test_4_a_conflict_in_code_resolved_by_hand_is_refused(self):
        self.conflict_on_alpha()
        merge = self.hand_merge({"src/alpha.py": ALPHA.replace("line 5\n", "line 5 both\n")})
        out = self.not_ok("merge %s changed src/alpha.py beyond a clean merge (a conflict outside documents)" % merge[:7])
        self.assertIn(": run ", out)

    def test_5_a_conflict_only_in_a_document_resolved_by_hand_passes(self):
        g = self.green_full()
        self.commit({"PROJECT_STATUS.md": "head\nl1\nl2 wb\nl3\n"}, "wb status")
        self.nightly("--start", "--wait")
        g = self.status_file()["commit"]
        self.prod({"PROJECT_STATUS.md": "head\nl1\nl2 prod\nl3\n", "src/p5.py": "p = 1\n"})   # code: no docs-only shortcut
        self.hand_merge({"PROJECT_STATUS.md": "head\nl1\nwhatever I like\nl3\n"})
        self.ok(g, 1, 2)

    def test_6_hand_edit_in_a_non_document_file_neither_side_made_is_refused(self):
        self.green_full()
        self.prod({"src/alpha.py": ALPHA.replace("line 20", "line 20 prod")})
        merge = self.hand_merge({"src/y.ts": "by hand\n"})
        self.not_ok("merge %s changed src/y.ts beyond a clean merge" % merge[:7])

    def test_6b_a_changed_merge_result_in_a_file_both_sides_changed_is_refused(self):
        self.green_full()
        self.prod({"src/alpha.py": ALPHA.replace("line 20", "line 20 prod")})
        merge = self.hand_merge({"src/alpha.py": ALPHA.replace("line 20", "line 20 prod").replace("line 1\n", "line 1 hand\n")})
        self.not_ok("merge %s changed src/alpha.py beyond a clean merge" % merge[:7])

    def test_7_an_evil_merge_in_a_new_file_is_refused(self):
        self.green_full()
        self.prod({"src/alpha.py": ALPHA.replace("line 20", "line 20 prod")})
        merge = self.hand_merge({"src/y.ts": "evil\n"})
        self.not_ok("src/y.ts")

    def test_8_a_merge_that_dropped_a_production_change_is_refused(self):
        self.green_full()
        self.prod({"src/z.ts": "z\n"})
        self.git("merge", "-q", "-s", "ours", "--no-edit", "origin/main")
        merge = self.git("rev-parse", "HEAD")
        self.not_ok("merge %s changed src/z.ts beyond a clean merge" % merge[:7])

    def test_9_a_plain_commit_after_g_is_refused(self):
        self.green_full()
        plain = self.commit({"src/x9.py": "hand = 1\n"})
        out = self.not_ok("the last nightly ran on")
        self.assertIn(plain[:7], out)

    def test_10_a_second_parent_not_in_production_is_refused(self):
        self.green_full()
        self.git("switch", "-q", "-c", "q", "origin/main")
        self.put({"src/q.py": "q = 1\n"})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "not in production")
        self.git("switch", "-q", "ap-main-t")
        self.git("merge", "-q", "--no-edit", "q")
        self.not_ok("the last nightly ran on")

    def test_10b_two_merge_bases_are_refused(self):
        self.commit({"wb-a.txt": "a\n"}, "a1")
        a1 = self.git("rev-parse", "HEAD")
        self.green_full()                       # after a1: origin/main is already in, so the start's sync is a no-op
        self.prod({"prod-b.txt": "b\n"})
        self.git("merge", "-q", "--no-edit", "origin/main")
        self.git("switch", "-q", "-c", "pm", "origin/main")
        self.git("merge", "-q", "--no-edit", a1)
        self.git("push", "-q", "origin", "HEAD:main")
        self.git("switch", "-q", "ap-main-t")
        self.git("merge", "-q", "--no-edit", "origin/main")
        self.assertEqual(len(self.git("merge-base", "--all", "HEAD^1", "HEAD^2").split()), 2)
        self.not_ok("the last nightly ran on")            # the refusal prints no why; the guard itself is asserted below
        res = subprocess.run([sys.executable, "-c", "import sys, agent_nightly as n; print(n.sync_step(sys.argv[1], sys.argv[2], 'main'))",
                              self.repo.dir, self.git("rev-parse", "HEAD")], cwd=self.repo.plugin_bin, capture_output=True, text=True)
        self.assertIn("has 2 merge bases", res.stdout, res.stdout + res.stderr)

    def test_11_a_version_only_bump_between_g_and_the_sync_is_a_chain_step(self):
        g = self.green_full()
        self.commit({".claude-plugin/plugin.json": '{"name": "p", "version": "0.1.1"}\n'}, "bump")
        self.prod({"src/new.py": "x = 1\n"})
        self.sync()
        self.ok(g, 1, 2)

    def test_12_a_green_test_only_rerun_then_a_clean_sync_passes(self):
        self.commit({"tests/test_red.py": "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_r(self):\n"
                                           "        self.fail('red')\n"})
        self.nightly("--start", "--wait")
        self.assertEqual(self.status_file()["result"], "red")
        self.commit({"tests/test_red.py": PASSING}, "fix the test")
        r = self.nightly("--rerun", "--wait")
        self.assertEqual(r.returncode, 0, r.stdout)
        st = self.status_file()
        self.assertEqual((st["kind"], st["result"]), ("rerun", "green"), st)
        self.ran_clear()
        self.prod({"src/new.py": "x = 1\n"})
        self.sync()
        self.ok(st["commit"], 1, 1)

    def ran_clear(self):
        if os.path.exists(self.log):
            os.remove(self.log)

    def test_13_a_red_last_record_is_as_today(self):
        self.commit({"tests/test_red.py": "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_r(self):\n"
                                           "        self.fail('red')\n"})
        self.nightly("--start", "--wait")
        self.assertEqual(self.status_file()["result"], "red")
        self.prod({"docs/a.md": "a\n"})
        self.sync()
        r = self.nightly("--release-ok")
        self.assertEqual(r.returncode, 1)
        self.assertIn("agent-nightly.sh --start", r.stdout)
        self.assertNotIn("--rerun", r.stdout)

    def test_14_a_text_document_changed_on_both_sides_passes_and_a_binary_does_not(self):
        self.green_full()
        self.commit({"notes.txt": "n1\nn2 wb\nn3\n"}, "wb notes")
        self.nightly("--start", "--wait")
        g = self.status_file()["commit"]
        self.prod({"notes.txt": "n1\nn2 prod\nn3\n", "src/p14.py": "p = 1\n"})   # code: no docs-only shortcut
        self.hand_merge({"notes.txt": "n1\nboth\nn3\n"})
        self.ok(g, 1, 2)

    def test_14b_a_binary_file_changed_on_both_sides_is_refused(self):
        self.green_full()
        self.commit({"a.bin": "wb\0\n"}, "wb bin")
        self.nightly("--start", "--wait")
        self.prod({"a.bin": "prod\0\n"})
        merge = self.hand_merge({"a.bin": "wb\0\n"})
        self.not_ok("merge %s changed a.bin beyond a clean merge" % merge[:7])

    def test_16_a_branch_named_production_is_not_the_production_branch(self):
        """prod=main; a deploy branch literally named production exists. `--sync` merges origin/main only: the green run holds."""
        g = self.green_full()
        self.git("switch", "-q", "-c", "production", "origin/main")
        self.put({"deploy.txt": "deployed\n"})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "deploy branch")
        self.git("push", "-q", "origin", "HEAD:production")
        self.git("switch", "-q", "ap-main-t")
        self.prod({"src/Button.tsx": "export const B = 1\n", "docs/AUTO_SYNC_LOG.md": "run\n"})
        r = self.repo.run("agent-promote.sh", "--sync")
        self.assertIn("sync: main merged into ap-main-t", r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.repo.dir, "deploy.txt")))
        self.ok(g, 1, 2)

    def test_15_two_clean_syncs_after_g_pass_with_n_2(self):
        g = self.green_full()
        self.prod({"docs/a.md": "a\n"})
        self.sync()
        self.prod({"src/alpha.py": ALPHA.replace("line 20", "line 20 prod")})
        self.sync()
        self.ok(g, 2, 2)



class UnionCase(tp.PromoteCase):
    """Examples 15-17 and the publish part of example 1."""

    STATUS = "head\nl1\nl2\nl3\n"

    def seed(self, union):
        conf = "version=1\n" + ("sync_union=%s\n" % union if union is not None else "")
        self.commit_wb({"agent_repo.conf": conf, "PROJECT_STATUS.md": self.STATUS, "src/x.py": "x = 1\n"}, "status")

    def prod(self, files):
        self.git("switch", "-q", "-c", "other%d" % len(files), "origin/main")
        for rel, body in files.items():
            self.put(rel, body)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "production")
        self.git("push", "-q", "origin", "HEAD:main")
        self.git("switch", "-q", self.wb)

    def wb_change(self, files):
        self.commit_wb(files, "working change")

    def test_1_the_publish_goes_through_after_a_clean_production_merge(self):
        self.green()
        self.prod({"src/Button.tsx": "export const B = 1\n", "src/Button.test.tsx": "test('b')\n"})
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("sync: main merged into %s" % self.wb, r.stdout)
        self.assertNotIn("refused", r.stdout)
        self.git("fetch", "-q", "origin")
        self.assertEqual(self.git("rev-parse", "origin/main"), self.git("rev-parse", self.wb))

    def test_15_a_conflict_only_in_a_sync_union_file_keeps_both_sides(self):
        self.seed("PROJECT_STATUS.md")
        self.wb_change({"PROJECT_STATUS.md": self.STATUS.replace("l2", "l2 wb")})
        self.green()
        g = self.tip
        self.prod({"PROJECT_STATUS.md": self.STATUS.replace("l2", "l2 prod"), "src/p.py": "p = 1\n"})   # code: no docs-only shortcut
        r = self.pr("--sync")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        short = self.git("rev-parse", "--short=7", "HEAD")
        self.assertEqual(r.stdout.strip(), "sync: main merged into %s (%s; union of PROJECT_STATUS.md)" % (self.wb, short))
        with open(os.path.join(self.repo.dir, "PROJECT_STATUS.md")) as fh:
            self.assertEqual(fh.read(), "head\nl1\nl2 wb\nl2 prod\nl3\n")
        self.git("fetch", "-q", "origin")
        self.assertEqual(self.git("rev-parse", "origin/" + self.wb), self.git("rev-parse", "HEAD"))
        self.assertEqual(self.git("status", "--short"), "")
        self.assertEqual(len(self.git("rev-list", "--parents", "-n1", "HEAD").split()), 3)
        rel = self.repo.run("agent-nightly.sh", "--release-ok")
        self.assertEqual(rel.returncode, 0, rel.stdout)
        self.assertIn("only clean merges of production (1 merges, 2 files)", rel.stdout)

    def test_s2_a_failing_pre_commit_hook_does_not_stop_the_union_merge(self):
        self.seed("PROJECT_STATUS.md")
        self.wb_change({"PROJECT_STATUS.md": self.STATUS.replace("l2", "l2 wb")})
        self.prod({"PROJECT_STATUS.md": self.STATUS.replace("l2", "l2 prod")})
        hook = os.path.join(self.repo.dir, ".git", "hooks", "pre-commit")
        os.makedirs(os.path.dirname(hook), exist_ok=True)
        with open(hook, "w") as fh:
            fh.write("#!/bin/sh\nexit 1\n")
        os.chmod(hook, 0o755)
        r = self.pr("--sync")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("union of PROJECT_STATUS.md", r.stdout)

    def test_15b_a_union_merge_is_no_sync_step_without_the_fact(self):
        self.seed("PROJECT_STATUS.md")
        self.wb_change({"PROJECT_STATUS.md": self.STATUS.replace("l2", "l2 wb")})
        self.green()
        self.prod({"PROJECT_STATUS.md": self.STATUS.replace("l2", "l2 prod"), "src/p.py": "p = 1\n"})
        self.assertEqual(self.pr("--sync").returncode, 0)
        self.commit_wb({"agent_repo.conf": "version=1\n", "src/q.py": "q = 1\n"}, "drop the fact")   # a plain code commit: chain broken
        self.assertEqual(self.repo.run("agent-nightly.sh", "--release-ok").returncode, 1)

    def test_16_a_conflict_in_another_file_too_waits_and_pushes_nothing(self):
        self.seed("PROJECT_STATUS.md")
        self.wb_change({"PROJECT_STATUS.md": self.STATUS.replace("l2", "l2 wb"), "src/x.py": "x = 2\n"})
        head = self.tip
        self.prod({"PROJECT_STATUS.md": self.STATUS.replace("l2", "l2 prod"), "src/x.py": "x = 3\n"})
        r = self.pr("--sync")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertTrue(r.stdout.strip().startswith("sync waits: "), r.stdout)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(self.git("status", "--short"), "")
        self.git("fetch", "-q", "origin")
        self.assertEqual(self.git("rev-parse", "origin/" + self.wb), head)

    def no_union(self, union):
        self.seed(union)
        self.wb_change({"PROJECT_STATUS.md": self.STATUS.replace("l2", "l2 wb")})
        head = self.tip
        self.prod({"PROJECT_STATUS.md": self.STATUS.replace("l2", "l2 prod")})
        r = self.pr("--sync")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertTrue(r.stdout.strip().startswith("sync waits: "), r.stdout)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)

    def test_17_an_empty_sync_union_keeps_the_old_behaviour(self):
        self.no_union("")

    def test_17c_a_missing_sync_union_keeps_the_old_behaviour(self):
        self.no_union(None)

    def test_17b_a_binary_conflict_in_a_union_file_waits(self):
        self.seed("*.bin")
        self.wb_change({"a.bin": "wb\0\n"})
        head = self.tip
        self.prod({"a.bin": "prod\0\n"})
        r = self.pr("--sync")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)


if __name__ == "__main__":
    unittest.main()
