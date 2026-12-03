"""release-sync-rerun: a sync of production into the working branch needs no new full run.

Requirement: requirements/release-sync-rerun.md (the 18 examples, named test_<n>_...). Real git repos with an origin
and a production branch (main); the nightly runs for real (agent-nightly.sh), related_cmd records the files it got.
Examples 1 (publish part), 15, 16 and 17 use the promote fixture (agent-promote.sh).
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
                     "apps/x/package.json": '{"name": "x", "version": "1.0.0"}\n'}, "shared files")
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

    def fix_text(self, g, what="--rerun"):
        return "agent-nightly.sh " + what

    def release(self):
        return self.nightly("--release-ok")

    def refused(self, part=""):
        before = self.raw_status()
        r = self.nightly("--rerun", "--wait")
        lines = [l for l in r.stdout.splitlines() if l.startswith("NIGHTLY: full run needed: ")]
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(len(lines), 1, r.stdout)
        self.assertIn(part, lines[0])
        self.assertEqual(self.raw_status(), before)
        self.assertEqual(self.ran(), [])
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1, "no worktree is left")
        return lines[0]

    def rerun(self):
        r = self.nightly("--rerun", "--wait")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return self.status_file()

    # ---- the examples
    def test_1_production_docs_no_test_reads_need_no_run(self):
        g = self.green_full()
        self.prod({LOG: "a\nb\n"})
        self.sync()
        before = self.raw_status()
        r = self.release()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(r.stdout.strip(), "NIGHTLY: release ok: green on %s; since then only production docs no test "
                                           "reads (%s)" % (g[:7], LOG))
        self.assertEqual(self.raw_status(), before, "nothing is written")
        self.assertEqual(self.ran(), [])

    def test_1b_more_than_three_docs_are_counted(self):
        g = self.green_full()
        self.prod({"docs/%s.md" % c: c for c in "abcde"})
        self.sync()
        r = self.release()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("(docs/a.md, docs/b.md, docs/c.md + 2 more)", r.stdout)

    def test_2_a_test_that_holds_the_docs_path_gets_the_rerun(self):
        g = self.green_full({"src/alpha.py": ALPHA, "tests/test_alpha.py": ALPHA_TEST,
                             "tests/test_log.py": PASSING + "\nPATH = '%s'\n" % LOG})
        self.prod({LOG: "a\n"})
        self.sync()
        r = self.release()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("agent-nightly.sh --rerun (production merged in since the green run on %s)" % g[:7], r.stdout)
        st = self.rerun()
        self.assertEqual((st["kind"], st["trigger"], st["result"], st["tests"]),
                         ("rerun", "sync", "green", ["tests/test_log.py"]), st)
        self.assertEqual(self.ran(), ["tests/test_log.py"])

    def test_3_a_guard_test_that_holds_md_is_planned(self):
        self.prepare(guard_tests="tests/test_g.py")
        g = self.green_full({"tests/test_g.py": GUARD_TEST, "tests/test_alpha.py": ALPHA_TEST})
        self.prod({LOG: "a\n"})
        self.sync()
        self.assertEqual(self.release().returncode, 1)
        st = self.rerun()
        self.assertEqual((st["tests"], st["base"], st["base_failed"]), (["tests/test_g.py"], g, []), st)

    def test_3b_a_tree_scanning_test_that_holds_md_is_planned_and_one_without_is_not(self):
        g = self.green_full({"tests/test_scan.py": SCAN_MD_TEST, "tests/test_scan2.py": SCAN_TEST})
        self.prod({LOG: "a\n"})
        self.sync()
        st = self.rerun()
        self.assertEqual(st["tests"], ["tests/test_scan.py"], st)

    def test_4_production_code_runs_the_picker_guard_and_scan_tests(self):
        self.prepare(guard_tests="tests/test_g.py")
        g = self.green_full({"src/alpha.py": ALPHA, "tests/test_alpha.py": ALPHA_TEST, "tests/test_g.py": PASSING,
                             "tests/test_scan.py": SCAN_TEST})
        self.prod({"src/alpha.py": ALPHA.replace("line 20", "line 20 prod")})
        tip = self.sync()
        r = self.release()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("run ", r.stdout)
        self.assertIn("agent-nightly.sh --rerun (production merged in since the green run on %s)" % g[:7], r.stdout)
        st = self.rerun()
        want = ["tests/test_alpha.py", "tests/test_g.py", "tests/test_scan.py"]
        self.assertEqual((st["kind"], st["trigger"], st["result"], st["commit"], st["tests"]),
                         ("rerun", "sync", "green", tip, want), st)
        self.assertEqual((st["base"], st["base_failed"], st["last_green"]), (g, [], tip))
        self.assertTrue(st["base_finished"])
        self.assertEqual(st["why"], "production merged in since the green run on %s: src/alpha.py" % g[:7])
        self.assertEqual(self.ran(), want)
        rel = self.release()
        self.assertEqual(rel.returncode, 0, rel.stdout)
        self.assertEqual(rel.stdout.strip(), "NIGHTLY: release ok: green on the commit released %s (sync re-run of 3 "
                                             "files after the green run on %s)" % (tip[:7], g[:7]))
        status = self.nightly("--status").stdout.splitlines()[0]
        self.assertTrue(status.endswith("(sync re-run of 3 files after the green run %s)" % g[:7]), status)

    def test_5_a_clean_merge_of_both_sides_is_a_sync_step(self):
        alpha_wb = ALPHA.replace("line 1\n", "line 1 wb\n")
        g = self.green_full({"src/alpha.py": ALPHA, "tests/test_alpha.py": ALPHA_TEST})
        # the working branch changed the file elsewhere before the green run: redo G on a changed file
        self.commit({"src/alpha.py": alpha_wb}, "wb edit")
        self.nightly("--start", "--wait")
        g = self.status_file()["commit"]
        self.prod({"src/alpha.py": ALPHA.replace("line 20", "line 20 prod")})
        self.sync()
        self.assertEqual(self.git("show", "HEAD:src/alpha.py").count("wb"), 1)
        st = self.rerun()
        self.assertEqual((st["result"], st["tests"]), ("green", ["tests/test_alpha.py"]), st)

    def test_6_a_hand_edit_in_the_sync_merge_needs_the_full_run(self):
        self.green_full()
        self.prod({"src/alpha.py": ALPHA.replace("line 20", "line 20 prod")})
        self.git("merge", "-q", "--no-commit", "--no-ff", "origin/main")
        self.put({"src/b.py": "by hand\n"})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "merge production by hand")
        merge = self.git("rev-parse", "HEAD")
        line = self.refused("src/b.py")
        self.assertIn(merge[:7], line)

    def test_6b_a_changed_merge_result_and_a_path_only_the_working_branch_changed(self):
        self.green_full()
        self.prod({"src/alpha.py": ALPHA.replace("line 20", "line 20 prod")})
        self.git("merge", "-q", "--no-commit", "--no-ff", "origin/main")
        self.put({"src/alpha.py": ALPHA.replace("line 20", "line 20 prod").replace("line 1\n", "line 1 hand\n")})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "merge production by hand")
        merge = self.git("rev-parse", "HEAD")
        line = self.refused("src/alpha.py")
        self.assertIn(merge[:7], line)

    def needs_full_run(self, path, body=None):
        self.green_full({"src/alpha.py": ALPHA, "tests/test_alpha.py": ALPHA_TEST, "package.json": PKG})
        if body is None:
            with open(os.path.join(self.repo.dir, path)) as fh:
                body = fh.read() + "# production\n"
        self.prod({path: body})
        self.sync()
        self.refused(path)
        r = self.release()
        self.assertEqual(r.returncode, 1)
        self.assertIn("--start", r.stdout)
        self.assertNotIn("--rerun", r.stdout)

    def test_7_a_lockfile_needs_the_full_run(self):
        self.needs_full_run("package-lock.json", "{}\n")

    def test_7b_ci_config_needs_the_full_run(self):
        self.needs_full_run(".github/workflows/ci.yml", "on: push\n")

    def test_7c_agent_repo_conf_needs_the_full_run(self):
        self.needs_full_run("agent_repo.conf")

    def test_7d_package_json_dependencies_need_the_full_run(self):
        self.needs_full_run("package.json", pkg(dependencies={"x": "1"}))

    def test_8_a_plain_commit_after_g_needs_the_full_run(self):
        self.green_full()
        plain = self.commit({"docs/x.md": "hand\n"})
        self.refused(plain[:7])

    def test_9_a_second_parent_not_reachable_from_production_needs_the_full_run(self):
        self.green_full()
        self.git("switch", "-q", "-c", "q", "origin/main")
        self.put({"docs/q.md": "q\n"})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "not in production")
        self.git("switch", "-q", "ap-main-t")
        self.git("merge", "-q", "--no-edit", "q")
        self.refused("origin/main")

    def test_10_two_merge_bases_need_the_full_run(self):
        self.commit({"wb-a.txt": "a\n"}, "a1")
        a1 = self.git("rev-parse", "HEAD")
        self.prod({"prod-b.txt": "b\n"})
        self.git("merge", "-q", "--no-edit", "origin/main")                    # M1
        self.git("switch", "-q", "-c", "pm", "origin/main")
        self.git("merge", "-q", "--no-edit", a1)                               # M2 on production
        self.git("push", "-q", "origin", "HEAD:main")
        self.git("switch", "-q", "ap-main-t")
        self.green_full()
        self.git("merge", "-q", "--no-edit", "origin/main")
        self.assertEqual(len(self.git("merge-base", "--all", "HEAD^1", "HEAD^2").split()), 2)
        self.refused("merge base")

    def test_11_two_syncs_after_g_need_one_rerun_for_every_file(self):
        g = self.green_full()
        self.prod({"docs/a.md": "a\n"})
        self.sync()
        self.prod({"src/alpha.py": ALPHA.replace("line 20", "line 20 prod")})
        self.sync()
        st = self.rerun()
        self.assertEqual(st["why"], "production merged in since the green run on %s: docs/a.md, src/alpha.py" % g[:7], st)
        self.assertEqual(st["tests"], ["tests/test_alpha.py"])

    def test_12_a_red_full_run_then_a_sync_needs_the_full_run(self):
        self.commit({"tests/test_red.py": "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_r(self):\n"
                                           "        self.fail('red')\n"})
        self.nightly("--start", "--wait")
        self.assertEqual(self.status_file()["result"], "red")
        self.prod({"docs/a.md": "a\n"})
        self.sync()
        self.refused()
        r = self.release()
        self.assertEqual(r.returncode, 1)
        self.assertIn("agent-nightly.sh --start", r.stdout)
        self.assertNotIn("--rerun", r.stdout)

    def test_13_a_red_sync_rerun_says_start(self):
        guard = "import unittest, os\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n" \
                "        self.assertNotIn('BAD', open(os.path.join('src', 'alpha.py')).read())\n"
        self.prepare(related_cmd="python3 -m unittest {modules}")
        self.green_full({"src/alpha.py": ALPHA, "tests/test_alpha.py": guard})
        self.prod({"src/alpha.py": ALPHA.replace("line 20", "BAD")})
        self.sync()
        st = self.rerun()
        self.assertEqual((st["kind"], st["trigger"], st["result"]), ("rerun", "sync", "red"), st)
        r = self.release()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("agent-nightly.sh --start", r.stdout)
        self.assertNotIn("--rerun", r.stdout)
        again = self.nightly("--rerun", "--wait")
        self.assertEqual(again.returncode, 1)
        self.assertIn("NIGHTLY: full run needed: ", again.stdout)

    def test_14_a_md_under_fixtures_is_not_docs_only(self):
        self.prepare(guard_tests="tests/test_g.py")
        g = self.green_full({"tests/test_g.py": PASSING})
        self.prod({"tests/fixtures/f.md": "changed\n"})
        self.sync()
        r = self.release()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("--rerun", r.stdout)
        st = self.rerun()
        self.assertEqual((st["kind"], st["tests"]), ("rerun", ["tests/test_g.py"]), st)

    def test_18_a_production_code_file_no_test_names_needs_the_full_run(self):
        self.green_full()
        self.prod({"src/orphan.py": "x = 1\n"})
        self.sync()
        self.refused("src/orphan.py")
        r = self.release()
        self.assertEqual(r.returncode, 1)
        self.assertIn("--start", r.stdout)


    # ---- examples 19-26 (decisions after CORE REVIEW 1)
    def test_19_a_test_that_builds_the_doc_path_or_holds_its_base_name_is_planned(self):
        reader = ("import os, unittest\nNAMES = ['AUTO_SYNC_LOG']\n\n\nclass T(unittest.TestCase):\n"
                  "    def test_no_secret(self):\n        for n in NAMES:\n"
                  "            p = os.path.join('docs', n + '.md')\n            if os.path.exists(p):\n"
                  "                self.assertNotIn('SECRET', open(p).read())\n")
        self.green_full({"tests/test_docs.py": reader})
        self.prod({LOG: "deploy 1\n"})
        self.sync()
        r = self.release()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("--rerun", r.stdout)
        self.assertEqual(self.rerun()["tests"], ["tests/test_docs.py"])

    def test_19b_a_base_name_in_a_path_split_in_parts_is_planned(self):
        reader = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.assertTrue(('skills', 'merge', 'SKILL.md'))\n"
        self.green_full({"tests/test_skill.py": reader})
        self.prod({"skills/merge/SKILL.md": "b\n"})
        self.sync()
        self.assertEqual(self.release().returncode, 1)
        self.assertEqual(self.rerun()["tests"], ["tests/test_skill.py"])

    def test_20_a_file_named_in_full_cmd_needs_the_full_run(self):
        self.prepare(full_cmd="sh scripts/full.sh")
        self.green_full()
        self.prod({"scripts/full.sh": FULL_SH + "echo more\n"})
        self.sync()
        self.refused("scripts/full.sh")
        r = self.release()
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("--rerun", r.stdout)

    def test_21_package_json_other_than_its_version_needs_the_full_run(self):
        self.green_full()
        self.prod({"package.json": pkg(scripts={"x": "y"})})
        self.sync()
        self.refused("package.json")

    def test_21b_a_version_only_package_json_change_stays_allowed(self):
        self.prepare(guard_tests="tests/test_g.py")
        self.green_full({"tests/test_g.py": PASSING})
        self.prod({"package.json": pkg(version="1.0.1")})
        self.sync()
        st = self.rerun()
        self.assertEqual((st["result"], st["tests"]), ("green", ["tests/test_g.py"]), st)

    def needs_full_new(self, path, body="x\n", files=None, why=""):
        """A guard test exists, so "no test is planned" can never be the reason: WHY is the rule's own text."""
        self.prepare(guard_tests="tests/test_g.py")
        self.green_full(files or {"tests/test_g.py": PASSING})
        self.prod({path: body})
        self.sync()
        self.assertIn(why, self.refused(path))

    def test_22_test_config_runner_and_helper_files_need_the_full_run(self):
        self.needs_full_new("src/setupTests.ts", why="setup file")

    def test_22b_tsconfig_needs_the_full_run(self):
        self.needs_full_new("tsconfig.json", "{}\n", why="config file")

    def test_22c_a_helper_inside_tests_needs_the_full_run(self):
        self.needs_full_new("tests/helpers.py", why="helper")

    def test_22d_an_env_test_file_and_a_vite_config_need_the_full_run(self):
        self.needs_full_new(".env.test", why="dotfile")

    def test_22e_a_vite_config_needs_the_full_run(self):
        self.needs_full_new("vite.config.ts", why="config file")

    def test_23_a_short_or_index_stem_needs_the_full_run(self):
        self.needs_full_new("src/db.py", "x = 1\n", why="too short")

    def test_23b_index_needs_the_full_run(self):
        self.needs_full_new("src/index.ts", "x\n", why="too short")

    def test_24_schema_and_migration_files_need_the_full_run(self):
        self.needs_full_new("db/migrations/001.sql", "select 1;\n", why="schema or migration")

    def test_24b_a_prisma_file_needs_the_full_run(self):
        self.needs_full_new("db/model.prisma", "model A {}\n", why="schema or migration")

    def test_25_a_merge_that_dropped_a_production_change_is_no_sync_step(self):
        self.green_full()
        self.prod({"src/alpha.py": ALPHA.replace("line 20", "line 20 prod")})
        self.git("merge", "-q", "-s", "ours", "--no-edit", "origin/main")
        merge = self.git("rev-parse", "HEAD")
        self.assertIn(merge[:7], self.refused("src/alpha.py"))

    def test_26_a_version_bump_between_g_and_the_sync_is_a_chain_step(self):
        g = self.green_full()
        self.commit({".claude-plugin/plugin.json": '{"name": "p", "version": "0.1.1"}\n'}, "bump")
        self.prod({LOG: "a\n"})
        self.sync()
        r = self.release()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("only production docs no test reads (%s)" % LOG, r.stdout)

    def test_s3_no_rerun_text_while_the_command_is_overridden(self):
        self.green_full()
        self.prod({"src/alpha.py": ALPHA.replace("line 20", "line 20 prod")})
        self.sync()
        r = self.nightly("--release-ok", env={"AGENT_NIGHTLY_CMD": "true"})
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("--rerun", r.stdout)

    def test_s1_a_refusal_made_before_the_picker_leaves_no_worktree_even_with_a_missing_related_cmd(self):
        self.prepare(related_cmd=None)
        self.green_full()
        self.prod({"src/alpha.py": ALPHA.replace("line 20", "line 20 prod")})
        self.sync()
        self.refused("related_cmd")

    def test_s5_a_left_plan_tree_of_a_dead_process_is_removed(self):
        import subprocess as sp
        self.green_full()
        self.prod({"src/alpha.py": ALPHA.replace("line 20", "line 20 prod")})
        self.sync()
        self.nightly("--release-ok")
        import hashlib, tempfile
        key = hashlib.sha1(os.path.realpath(self.gitdir()).encode()).hexdigest()[:8]
        stale = os.path.join(tempfile.gettempdir(), "agent_nightly_wt_plan_999999_%s" % key)
        sp.run(["git", "-C", self.repo.dir, "worktree", "add", "-q", "--detach", stale, "HEAD"], check=True)
        self.addCleanup(lambda: sp.run(["git", "-C", self.repo.dir, "worktree", "remove", "--force", stale],
                                       capture_output=True))
        self.rerun()
        self.assertFalse(os.path.exists(stale))
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)


    # ---- examples 27-31 (decisions after CORE REVIEW 2)
    def test_27_a_short_doc_stem_plans_every_test_that_holds_md(self):
        reader = ("import os, unittest\nNAMES = ['api']\n\n\nclass T(unittest.TestCase):\n    def test_x(self):\n"
                  "        for n in NAMES:\n            p = os.path.join('docs', n + '.md')\n"
                  "            if os.path.exists(p):\n                self.assertNotIn('SECRET', open(p).read())\n")
        self.green_full({"tests/test_api.py": reader})
        self.prod({"docs/api.md": "x\n"})
        self.sync()
        r = self.release()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("--rerun", r.stdout)
        self.assertEqual(self.rerun()["tests"], ["tests/test_api.py"])

    def test_28_a_file_in_the_runner_closure_needs_the_full_run(self):
        self.prepare(full_cmd="sh scripts/full.sh")
        self.green_full()
        self.prod({"scripts/steps/lint-step.sh": "echo lint\n"})
        self.sync()
        self.refused("scripts/steps/lint-step.sh")

    def test_28b_a_file_named_inside_the_full_script_needs_the_full_run(self):
        self.prepare(full_cmd="sh scripts/full.sh", guard_tests="tests/test_g.py")
        self.green_full({"tests/test_g.py": PASSING})
        self.prod({"qa/check_all.py": "import sys\nprint('more')\n"})
        self.sync()
        self.assertIn("named by", self.refused("qa/check_all.py"))

    def test_28c_a_file_named_in_a_package_json_script_needs_the_full_run(self):
        self.prepare(guard_tests="tests/test_g.py")
        self.green_full({"tests/test_g.py": PASSING})
        self.prod({"qa/pkgcheck.py": "import sys\nprint('more')\n"})
        self.sync()
        self.assertIn("named by", self.refused("qa/pkgcheck.py"))

    def test_29_dotfiles_config_names_data_and_unknown_files_need_the_full_run(self):
        self.needs_full_new(".eslintrc.json", "{}\n", why="dotfile")

    def test_29b_eslint_config_js(self):
        self.needs_full_new("eslint.config.js", "module.exports = []\n", why="config file")

    def test_29c_jest_preset_js(self):
        self.needs_full_new("jest.preset.js", "module.exports = {}\n", why="config file")

    def test_29d_a_locale_json(self):
        self.needs_full_new("locales/en.json", "{}\n", why="not code")

    def test_29e_a_file_with_no_extension(self):
        self.needs_full_new("Dockerfile", "FROM x\n", why="not code")

    def test_30_alembic_versions(self):
        self.needs_full_new("alembic/versions/0002_x.py", "x = 1\n", why="schema or migration")

    def test_30b_a_migrate_folder(self):
        self.needs_full_new("db/migrate/1_x.rb", "x\n", why="schema or migration")

    def test_30c_a_schema_file(self):
        self.needs_full_new("src/db/schema.ts", "x\n", why="schema or migration")

    def test_31_a_doc_named_setup_stays_a_doc(self):
        g = self.green_full()
        self.prod({"docs/setup.md": "x\n"})
        self.sync()
        r = self.release()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("only production docs no test reads (docs/setup.md)", r.stdout)

    def test_31b_a_version_only_package_json_in_a_folder_stays_allowed(self):
        self.prepare(guard_tests="tests/test_g.py")
        self.green_full({"tests/test_g.py": PASSING})
        self.prod({"apps/x/package.json": '{"name": "x", "version": "1.0.1"}\n'})
        self.sync()
        st = self.rerun()
        self.assertEqual((st["result"], st["tests"]), ("green", ["tests/test_g.py"]), st)

    def test_s3b_the_override_does_not_stop_the_docs_no_run_accept(self):
        self.green_full()
        self.prod({LOG: "a\n"})
        self.sync()
        r = self.nightly("--release-ok", env={"AGENT_NIGHTLY_CMD": "true"})
        self.assertEqual(r.returncode, 0, r.stdout)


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

    def test_1_the_publish_goes_through_after_production_docs(self):
        self.green()
        self.prod({"docs/AUTO_SYNC_LOG.md": "log\n"})
        r = self.promote()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("sync: main merged into %s" % self.wb, r.stdout)
        self.assertNotIn("refused", r.stdout)
        self.git("fetch", "-q", "origin")
        self.assertEqual(self.git("rev-parse", "origin/main"), self.git("rev-parse", self.wb))

    def test_1b_the_publish_after_production_code_says_rerun(self):
        self.green()
        self.prod({"src/zzz.py": "x = 1\n"})
        r = self.promote()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("sync: main merged into %s" % self.wb, r.stdout)
        self.assertIn("agent-nightly.sh --start", r.stdout)

    def test_15_a_conflict_only_in_a_sync_union_file_keeps_both_sides(self):
        self.seed("PROJECT_STATUS.md")
        self.wb_change({"PROJECT_STATUS.md": self.STATUS.replace("l2", "l2 wb")})
        self.green()
        g = self.tip
        self.prod({"PROJECT_STATUS.md": self.STATUS.replace("l2", "l2 prod")})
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
        self.assertIn("since then only production docs no test reads (PROJECT_STATUS.md)", rel.stdout)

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
        self.prod({"PROJECT_STATUS.md": self.STATUS.replace("l2", "l2 prod")})
        self.assertEqual(self.pr("--sync").returncode, 0)
        self.commit_wb({"agent_repo.conf": "version=1\n"}, "drop the fact")        # a plain commit: chain broken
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
