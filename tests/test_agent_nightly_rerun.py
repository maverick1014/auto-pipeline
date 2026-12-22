"""fullrun-testonly-rerun: agent-nightly.sh --rerun after a red full run whose fix changed only test files.

Requirement: requirements/fullrun-testonly-rerun.md (the 18 examples). A real git repo, a real full run through
agent_nightly.py, a recording related_cmd; the connected machine is the Orca stub of test_agent_nightly_remote.
"""

import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from test_agent_nightly_remote import RemoteCase  # noqa: E402
from test_agent_room import NetCase, PASSING  # noqa: E402

FAILING = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.fail('red')\n"
TSX = "apps/plus/lib/utils/r19-01-hardcoded-english.test.tsx"
TSX_FAIL = TSX + " > R19-01 > case"


class RerunMixin:
    """Methods shared by the local and the connected-machine cases. self.git, self.put, self.nightly,
    self.status_file come from the case this is mixed into."""

    def prepare(self, raw=(), **conf):
        """Write agent_repo.conf: the base keys, a recording related_cmd, and CONF on top (a None value drops a key)."""
        self.rec = os.path.join(self.repo.base, "rec.log")
        path = os.path.join(self.repo.dir, "agent_repo.conf")
        with open(path) as fh:
            lines = [l for l in fh.read().splitlines()]
        keys = {"related_cmd": "python3 -c \"import sys;open('%s','a').write(chr(10).join(sys.argv[1:])+chr(10))\" {tests}"
                               % self.rec}
        keys.update(conf)
        lines = [l for l in lines if l.split("=", 1)[0] not in keys]
        lines += ["%s=%s" % (k, v) for k, v in keys.items() if v is not None] + list(raw)
        with open(path, "w") as fh:
            fh.write("\n".join(lines) + "\n")

    def commit(self, files, message="change", delete=()):
        self.put(files)
        for rel in delete:
            self.git("rm", "-q", rel)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message, "--allow-empty")
        return self.git("rev-parse", "HEAD")

    def red_full(self, files=None):
        """The commit R: tests/test_a.py is red; a full run on it. Returns R."""
        body = {"tests/test_a.py": FAILING}
        body.update(files or {})
        r_commit = self.commit(body, "R: a red test")
        self.nightly("--start", "--wait")
        st = self.status_file()
        self.assertEqual(st["result"], "red", st)
        self.assertEqual(st["commit"], r_commit)
        return r_commit

    def fix(self, extra=None, message="fix the test"):
        files = {"tests/test_a.py": PASSING}
        files.update(extra or {})
        return self.commit(files, message)

    def record(self, **fields):
        base = {"started": "2026-12-01 22:00", "finished": "2026-12-01 22:30", "result": "red",
                "failed": [], "last_green": "", "commit": self.git("rev-parse", "HEAD")}
        base.update(fields)
        with open(os.path.join(self.gitdir(), "agent_nightly.json"), "w") as fh:
            json.dump(base, fh)

    def raw_status(self):
        with open(os.path.join(self.gitdir(), "agent_nightly.json")) as fh:
            return fh.read()

    def ran(self):
        try:
            with open(self.rec) as fh:
                return fh.read().split()
        except OSError:
            return []

    def refused(self, part="", env=None):
        """--rerun starts nothing: one NIGHTLY: full run needed line (containing PART), exit 1, the record as it was."""
        before = self.raw_status()
        r = self.nightly("--rerun", "--wait", env=env)
        lines = [l for l in r.stdout.splitlines() if l.startswith("NIGHTLY: full run needed: ")]
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(len(lines), 1, r.stdout)
        self.assertIn(part, lines[0])
        self.assertEqual(self.raw_status(), before, "a refused --rerun touches nothing")
        self.assertEqual(self.ran(), [], "a refused --rerun runs nothing")
        return lines[0]

    def rerun(self, env=None):
        r = self.nightly("--rerun", "--wait", env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return self.status_file()

    def runner_files(self):
        tests = os.path.dirname(HERE + os.sep)
        out = {}
        for name in ("run2.py", "fasttools.py"):
            with open(os.path.join(HERE, name)) as fh:
                out["tests/" + name] = fh.read()
        return out

    # ---- the examples

    def test_1_green_rerun_runs_failed_changed_and_guard_files_and_counts_for_the_release(self):
        self.prepare(guard_tests="tests/test_x.py")
        r_commit = self.red_full()
        tip = self.fix()
        self.assertEqual(self.nightly("--release-ok").returncode, 1)
        st = self.rerun()
        self.assertEqual((st["kind"], st["result"], st["commit"], st["failed"]), ("rerun", "green", tip, []), st)
        self.assertEqual((st["base"], st["last_green"]), (r_commit, tip))
        self.assertEqual(st["tests"], ["tests/test_a.py", "tests/test_x.py"])
        self.assertEqual(len(st["base_failed"]), 1)
        self.assertIn("tests.test_a", st["base_failed"][0])
        self.assertTrue(st["base_finished"])
        self.assertEqual(st["why"], "only test files changed since the red full run on %s: tests/test_a.py" % r_commit[:7])
        self.assertEqual(self.ran(), ["tests/test_a.py", "tests/test_x.py"])
        rel = self.nightly("--release-ok")
        self.assertEqual(rel.returncode, 0, rel.stdout)
        self.assertEqual(rel.stdout.strip(),
                         "NIGHTLY: release ok: green on the commit released %s "
                         "(test-only re-run of 2 files after the red full run on %s)" % (tip[:7], r_commit[:7]))
        status = self.nightly("--status").stdout.splitlines()[0]
        self.assertRegex(status, r"^NIGHTLY: green %s \d{4}-\d\d-\d\d \d\d:\d\d.* \(re-run of 2 test files after the "
                                 r"red full run %s\)$" % (tip[:7], r_commit[:7]))
        weights = os.path.join(self.gitdir(), "agent_test_weights.json")
        self.assertNotIn("nightly", json.load(open(weights)) if os.path.exists(weights) else {},
                         "a re-run never writes the nightly weight")

    def test_1b_the_refusal_after_a_red_run_says_rerun_when_it_would_start(self):
        self.prepare()
        r_commit = self.red_full()
        self.fix()
        out = self.nightly("--release-ok").stdout
        self.assertIn("agent-nightly.sh --rerun (only test files and documents changed since the red full run on %s)" % r_commit[:7], out)
        self.commit({"bin/x.py": "x = 1\n"})
        out = self.nightly("--release-ok").stdout
        self.assertIn("agent-nightly.sh --start", out)
        self.assertNotIn("--rerun", out)

    def test_2_a_code_file_among_the_changes_needs_the_full_run(self):
        self.prepare()
        self.red_full()
        self.fix({"bin/x.py": "x = 1\n"})
        self.assertEqual(self.refused("bin/x.py is not a test file"),
                         "NIGHTLY: full run needed: bin/x.py is not a test file")
        out = self.nightly("--release-ok").stdout
        self.assertIn("agent-nightly.sh --start", out)
        self.assertNotIn("--rerun", out)

    def test_3_config_helpers_and_fixtures_need_the_full_run(self):
        self.prepare()
        r_commit = self.red_full({"tests/run2.py": "# runner\n", "conftest.py": "", "jest.config.js": "x\n",
                                  "tests/fixtures/a.json": "{}\n"})
        for rel in ("tests/run2.py", "conftest.py", "agent_repo.conf", "jest.config.js", "tests/fixtures/a.json"):
            with self.subTest(rel=rel):
                self.git("reset", "-q", "--hard", r_commit)
                self.fix({rel: "# changed\nreal_data=none\n" if rel == "agent_repo.conf" else "changed\n"})
                self.refused(rel)

    def test_4_a_failed_list_with_a_note_or_nothing_needs_the_full_run(self):
        self.prepare()
        r_commit = self.red_full()
        self.fix()
        for failed in (["full_cmd exit 1"], ["the connected machine: the run stopped half way, timed out after 9 s"],
                       ["full_setup_cmd failed, exit 3"], ["test_ok (tests.test_a.T.test_ok)", "... and 3 more failing rows"],
                       ["no room on the connected machine: x"], ["the connected machine ran abc, not def tests/test_a.py"],
                       ["full_cmd exit 1 tests/test_a.py"], [], ["something (that.maps.nowhere)"]):
            with self.subTest(failed=failed):
                self.record(commit=r_commit, failed=failed)
                self.refused()

    def test_5_a_failed_entry_that_names_a_test_file_maps_to_it(self):
        self.prepare()
        self.red_full({TSX: "x\n"})
        self.fix({TSX: "y\n"})
        self.record(commit=self.git("rev-parse", "HEAD~1"), failed=[TSX_FAIL])
        st = self.rerun()
        self.assertEqual((st["kind"], st["result"]), ("rerun", "green"), st)
        self.assertEqual(st["tests"], sorted(["tests/test_a.py", TSX]))
        self.assertEqual(self.ran(), sorted(["tests/test_a.py", TSX]))

    def test_5b_an_entry_naming_a_file_that_is_missing_or_no_test_file_needs_the_full_run(self):
        self.prepare()
        r_commit = self.red_full({"src/x.txt": "ok\n"})
        self.fix()
        for failed in (["apps/none.test.tsx > a > b"], ["src/x.txt > a > b"]):
            with self.subTest(failed=failed):
                self.record(commit=r_commit, failed=failed)
                self.refused(failed[0].split()[0])

    def test_6_a_deleted_or_renamed_test_file_needs_the_full_run(self):
        self.prepare()
        r_commit = self.red_full()
        self.git("reset", "-q", "--hard", r_commit)
        self.commit({"tests/test_a.py": PASSING}, delete=["tests/test_x.py"])
        self.refused("tests/test_x.py")
        self.git("reset", "-q", "--hard", r_commit)
        self.git("mv", "tests/test_x.py", "tests/test_y.py")
        self.commit({"tests/test_a.py": PASSING})
        self.refused("tests/test_")

    def test_7_a_path_with_shell_characters_never_reaches_a_shell(self):
        self.prepare()
        r_commit = self.red_full()
        for rel in ("tests/test_a b.py", "tests/test_b;c.py", "tests/test_b$(touch pwned).py", "-t/test_b.py"):
            with self.subTest(rel=rel):
                self.git("reset", "-q", "--hard", r_commit)
                self.fix({rel: PASSING})
                self.refused("not safe")
                self.assertFalse(os.path.exists(os.path.join(self.repo.dir, "pwned")))

    def test_7b_an_odd_path_that_names_a_changed_test_file_is_quoted_not_refused(self):
        self.prepare()
        self.red_full({"tests/test_b;c.py": "import test_a  # names test_a\n"})
        self.fix()
        st = self.rerun()
        self.assertEqual(st["tests"], ["tests/test_a.py", "tests/test_b;c.py"], st)
        self.assertEqual(self.ran(), st["tests"])
        self.assertFalse(os.path.exists(os.path.join(self.repo.dir, "c.py")))

    def test_8_a_red_rerun_is_red_and_the_chain_ends_at_the_full_run(self):
        self.prepare(related_cmd="python3 -m unittest {modules}")
        r_commit = self.red_full()
        self.fix({"tests/test_a.py": FAILING.replace("red", "still red")}, "a wrong fix")
        st = self.rerun()
        self.assertEqual((st["kind"], st["result"], st["base"]), ("rerun", "red", r_commit), st)
        self.assertTrue(any("tests.test_a" in f for f in st["failed"]), st)
        self.assertEqual(st["last_green"], "", "a red re-run keeps the old last_green")
        rel = self.nightly("--release-ok")
        self.assertEqual(rel.returncode, 1, rel.stdout)
        self.assertIn("is red", rel.stdout)
        self.refused("nothing")                        # the same commit again is no news
        tip = self.fix({"tests/test_b.py": PASSING}, "a second test-only commit")
        st = self.rerun()
        self.assertEqual((st["kind"], st["result"], st["commit"], st["base"]), ("rerun", "green", tip, r_commit), st)
        self.assertIn("tests/test_a.py", st["tests"])
        self.assertIn("tests/test_b.py", st["tests"])
        self.assertEqual(self.nightly("--release-ok").returncode, 0)

    def test_8b_a_code_commit_after_a_red_rerun_needs_the_full_run(self):
        self.prepare(related_cmd="python3 -m unittest {modules}")
        self.red_full()
        self.fix({"tests/test_a.py": FAILING.replace("red", "again")}, "a wrong fix")
        self.assertEqual(self.rerun()["result"], "red")
        self.commit({"tests/test_a.py": PASSING, "bin/x.py": "x = 1\n"})
        self.refused("bin/x.py")

    def test_9_a_green_full_run_is_never_followed_by_a_rerun(self):
        self.prepare()
        self.commit({"tests/test_a.py": PASSING}, "ok")
        self.nightly("--start", "--wait")
        self.assertEqual(self.status_file()["result"], "green")
        green = self.git("rev-parse", "HEAD")
        self.commit({"tests/test_b.py": PASSING})
        self.refused()
        self.record(commit=green, result="green", failed=["test_ok (tests.test_a.T.test_ok)"])   # even with a failed list
        self.refused()

    def test_10_a_rerun_never_stands_in_for_the_nights_full_run(self):
        self.prepare()
        self.auto("on")
        self.commit({"tests/test_a.py": FAILING})
        self.nightly("--start", "--wait", env={"AGENT_FAKE_NOW": "2026-11-24 22:30"})
        self.assertEqual(self.status_file()["result"], "red")
        self.fix()
        st = self.rerun(env={"AGENT_FAKE_NOW": "2026-11-25 22:30"})
        self.assertEqual((st["kind"], st["result"], st["finished"]), ("rerun", "green", "2026-11-25 22:30"), st)
        self.assertEqual(self.nightly("--due", env={"AGENT_FAKE_NOW": "2026-11-25 23:00"}).returncode, 0)
        self.assertEqual(self.nightly("--due", env={"AGENT_FAKE_NOW": "2026-11-24 23:30"}).returncode, 1,
                         "the night's full run itself still counts")

    def test_11_a_file_named_in_all_skip_ok_needs_the_full_run(self):
        self.prepare(all_skip_ok="test_a: heavy, runs only in the full run")
        self.red_full()
        self.fix()
        self.refused("tests/test_a.py")

    def test_11b_a_guard_test_or_a_changed_file_in_all_skip_ok_needs_the_full_run(self):
        self.prepare(all_skip_ok="test_x: heavy", guard_tests="tests/test_x.py")
        self.red_full()
        self.fix()
        self.refused("tests/test_x.py")
        self.prepare(all_skip_ok="test_b: heavy", guard_tests="")
        r_commit = self.red_full()
        self.fix({"tests/test_b.py": PASSING})
        self.refused("tests/test_b.py")

    def test_12_a_test_file_that_names_a_changed_test_file_joins_the_run(self):
        self.prepare()
        self.red_full({"tests/test_b.py": "import unittest\nfrom tests import test_a  # noqa\n\n\n"
                                          "class B(unittest.TestCase):\n    def test_b(self):\n        pass\n"})
        self.fix()
        st = self.rerun()
        self.assertEqual(st["tests"], ["tests/test_a.py", "tests/test_b.py"], st)
        self.assertEqual(self.ran(), ["tests/test_a.py", "tests/test_b.py"])

    def test_13_a_version_only_bump_after_the_test_fix_still_qualifies(self):
        self.prepare()
        self.red_full()
        self.fix()
        tip = self.commit({".claude-plugin/plugin.json": '{"name": "p", "version": "0.2.0"}\n'}, "bump 0.2.0")
        st = self.rerun()
        self.assertEqual((st["kind"], st["result"], st["commit"]), ("rerun", "green", tip), st)
        self.assertEqual(self.nightly("--release-ok").returncode, 0)

    def test_13b_another_plugin_json_change_needs_the_full_run(self):
        self.prepare()
        self.red_full()
        self.fix()
        self.commit({".claude-plugin/plugin.json": '{"name": "q", "version": "0.2.0"}\n'}, "rename")
        self.refused(".claude-plugin/plugin.json")

    def test_15_a_command_override_refuses_the_rerun(self):
        self.prepare()
        self.red_full()
        self.fix()
        self.refused("AGENT_NIGHTLY_CMD", env={"AGENT_NIGHTLY_CMD": "true"})

    def test_16_a_file_named_in_test_config_needs_the_full_run(self):
        self.prepare(test_config="apps/plus/vitest.setup.test.ts")
        r_commit = self.red_full({"apps/plus/vitest.setup.test.ts": "x\n"})
        self.fix({"apps/plus/vitest.setup.test.ts": "y\n"})
        self.refused("apps/plus/vitest.setup.test.ts")

    def test_17_a_full_run_records_the_failing_file_line_and_the_rerun_maps_it(self):
        self.prepare(full_cmd="echo 'FAIL: %s'; exit 1" % TSX_FAIL)
        r_commit = self.commit({TSX: "x\n", "tests/test_a.py": PASSING}, "R")
        self.nightly("--start", "--wait")
        st = self.status_file()
        self.assertEqual((st["result"], st["failed"]), ("red", [TSX_FAIL]), st)
        tip = self.commit({TSX: "fixed\n"}, "fix")
        st = self.rerun()
        self.assertEqual((st["kind"], st["result"], st["commit"]), ("rerun", "green", tip), st)
        self.assertEqual(st["base_failed"], [TSX_FAIL])
        self.assertEqual(st["tests"], [TSX])
        self.assertEqual(self.ran(), [TSX])

    def test_18_a_named_test_file_the_runner_skipped_makes_the_rerun_red(self):
        said = "skipped (no runner)"
        self.prepare(related_not_run=said, guard_tests="scripts/guard.sh",
                     related_cmd='echo "tests/test_a.py %s"; echo "scripts/guard.sh %s"; : {tests}' % (said, said))
        self.red_full({"scripts/guard.sh": "true\n"})
        self.fix()
        st = self.rerun()
        self.assertEqual((st["kind"], st["result"], st["failed"]), ("rerun", "red", ["not run: tests/test_a.py"]), st)
        self.assertEqual(self.nightly("--release-ok").returncode, 1)

    def test_18b_a_non_test_guard_path_alone_and_an_unset_fact_have_no_effect(self):
        said = "skipped (no runner)"
        self.prepare(related_not_run=said, guard_tests="scripts/guard.sh",
                     related_cmd='echo "scripts/guard.sh %s"; : {tests}' % said)
        r_commit = self.red_full({"scripts/guard.sh": "true\n"})
        self.fix()
        self.assertEqual(self.rerun()["result"], "green")
        self.git("reset", "-q", "--hard", r_commit)
        self.prepare(related_not_run=None, related_cmd='echo "tests/test_a.py %s"; : {tests}' % said, guard_tests="")
        r_commit = self.red_full()
        self.fix()
        self.assertEqual(self.rerun()["result"], "green", "related_not_run unset: no check")

    def test_1c_a_rerun_needs_related_cmd_at_the_tip(self):
        self.prepare(related_cmd=None)
        self.red_full()
        self.fix()
        self.refused("related_cmd")

    def test_1d_the_tip_must_descend_from_the_red_full_run(self):
        self.prepare()
        base = self.commit({}, "conf")
        self.red_full()
        self.git("reset", "-q", "--hard", base)
        self.commit({"tests/test_a.py": PASSING, "tests/test_c.py": PASSING})
        self.refused("ancestor")

    def test_1e_a_stopped_or_running_or_override_base_needs_the_full_run(self):
        self.prepare()
        r_commit = self.red_full()
        self.fix()
        for fields in ({"result": "stopped", "failed": []}, {"result": "override", "outcome": "red", "override": True,
                                                             "failed": ["test_ok (tests.test_a.T.test_ok)"]}):
            with self.subTest(fields=fields):
                self.record(commit=r_commit, **fields)
                self.refused()
        self.record(commit=r_commit, failed=["test_ok (tests.test_a.T.test_ok)"], override=True)
        self.refused()

    def test_1f_the_tip_equal_to_the_red_commit_needs_the_full_run(self):
        self.prepare()
        self.red_full()
        self.refused("nothing")


FULL_ONLY = ("import os\nimport unittest\n\n\nclass T(unittest.TestCase):\n    def test_plain(self):\n        pass\n\n"
             "    @unittest.skipUnless(os.environ.get('AGENT_FULL_RUN') == '1', 'full run only')\n"
             "    def test_full_only(self):\n        self.fail('%s')\n")


class ReviewOneMixin:
    """The examples 19-25 (decisions after CORE REVIEW 1)."""

    def test_19_a_test_that_scans_the_tree_joins_the_run(self):
        self.prepare(full_cmd="python3 -m unittest tests.test_a")
        self.red_full({"tests/test_scan.py": "import glob\nNAMES = glob.glob('tests/test_*.py')\n",
                       "tests/test_s[x];can.py": "import os\nNAMES = os.listdir('tests')\n",
                       "tests/test_plain.py": "x = 1\n"})
        self.fix()
        st = self.rerun()
        self.assertEqual(st["tests"], ["tests/test_a.py", "tests/test_s[x];can.py", "tests/test_scan.py"], st)
        self.assertEqual(self.ran(), st["tests"])

    def test_19b_scan_marks_is_a_repo_fact(self):
        self.prepare(scan_marks="MYSCAN,OTHER")
        self.red_full({"tests/test_scan.py": "# MYSCAN\n", "tests/test_g.py": "import glob\nglob.glob('x')\n"})
        self.fix()
        self.assertEqual(self.rerun()["tests"], ["tests/test_a.py", "tests/test_scan.py"])

    def test_20_a_full_run_only_test_inside_a_planned_file_runs_in_the_rerun(self):
        self.prepare(full_cmd="python3 tests/run2.py", related_cmd="python3 tests/run2.py {tests}",
                     rerun_cmd="python3 tests/run2.py --full-env {tests}")
        runner = self.runner_files()
        r_commit = self.red_full(dict(runner, **{"tests/test_a.py": FULL_ONLY % "red-1"}))
        st = self.status_file()
        self.assertTrue(any("test_full_only" in f for f in st["failed"]), st)
        self.fix({"tests/test_a.py": FULL_ONLY % "red-2"}, "a wrong fix")
        # red_full put FAILING first: write the real files over it
        st = self.rerun()
        self.assertEqual((st["kind"], st["result"]), ("rerun", "red"), st)
        self.assertTrue(any("test_full_only" in f for f in st["failed"]), st)

    def full_cmd_ends(self, code):
        self.prepare(full_cmd="echo 'FAIL: tests/test_a.py'; exit %d" % code)
        self.commit({"tests/test_a.py": PASSING}, "R")
        self.nightly("--start", "--wait")
        st = self.status_file()
        self.assertEqual(st["result"], "red", st)
        self.assertIn("tests/test_a.py", st["failed"])
        self.assertIn("full_cmd exit %d" % code, st["failed"], st)
        self.commit({"tests/test_a.py": PASSING + "\n# fix\n"}, "fix")
        self.refused("full_cmd exit %d" % code)

    def test_21_a_runner_that_died_after_one_name_needs_the_full_run_137(self):
        self.prepare()
        self.full_cmd_ends(137)

    def test_21b_a_runner_that_stopped_early_needs_the_full_run_2(self):
        self.prepare()
        self.full_cmd_ends(2)

    def test_21c_exit_1_with_names_is_no_note(self):
        self.prepare(full_cmd="echo 'FAIL: tests/test_a.py'; exit 1")
        self.commit({"tests/test_a.py": PASSING}, "R")
        self.nightly("--start", "--wait")
        self.assertEqual(self.status_file()["failed"], ["tests/test_a.py"])

    def test_22_the_run2_error_lines_name_the_file_and_the_process(self):
        lines = ["  ERROR: test_c.py (tests.test_c) COUNT MISMATCH: discovered 3, ran 2 in test_c",
                 "  ERROR: run2 process 2 exit 137 without a test result"]
        self.prepare(full_cmd="printf '%%s\\n' '%s' '%s'; exit 1" % tuple(lines))
        self.commit({"tests/test_c.py": PASSING}, "R")
        self.nightly("--start", "--wait")
        st = self.status_file()
        self.assertEqual(st["failed"], [l.strip()[len("ERROR: "):] for l in lines], st)
        self.commit({"tests/test_c.py": PASSING + "\n# fix\n"}, "fix")
        self.refused("run2 process 2")

    def test_23_a_guard_path_with_brackets_is_planned_and_quoted(self):
        guard = "apps/x/[module]/a.guard.test.ts"
        self.prepare(guard_tests=guard)
        self.red_full({guard: "x\n"})
        self.fix()
        st = self.rerun()
        self.assertEqual(st["tests"], sorted(["tests/test_a.py", guard]), st)
        self.assertEqual(self.ran(), st["tests"])

    def test_24_a_run2_test_id_maps_to_the_file_under_tests(self):
        self.prepare()
        r_commit = self.red_full()
        self.fix()
        self.record(commit=r_commit, failed=["test_ok (test_a.T.test_ok)"])
        st = self.rerun()
        self.assertEqual((st["result"], st["tests"]), ("green", ["tests/test_a.py"]), st)

    def test_25_every_test_config_line_counts_and_setup_or_mock_files_are_no_tests(self):
        self.prepare(raw=["test_config=apps/a.test.ts", "test_config=apps/b.test.ts"])
        r_commit = self.red_full({"apps/a.test.ts": "x\n", "apps/b.test.ts": "x\n"})
        for rel in ("apps/a.test.ts", "apps/b.test.ts"):
            with self.subTest(rel=rel):
                self.git("reset", "-q", "--hard", r_commit)
                self.fix({rel: "y\n"})
                self.refused(rel)
        for rel in ("src/setupTests.ts", "apps/plus/vitest.SETUP.test.ts", "apps/__mocks__/a.test.ts",
                    "apps/fixtures/a.test.ts", "apps/__snapshots__/a.test.js"):
            with self.subTest(rel=rel):
                self.git("reset", "-q", "--hard", r_commit)
                self.fix({rel: "y\n"})
                self.refused(rel)

    def test_27_hits_are_planned_by_name_even_when_they_look_like_setup_files(self):
        self.prepare()
        self.red_full({"tests/test_setup_scan.py": "import glob\nglob.glob('x')\n",
                       "tests/test_setup_names.py": "from tests import test_a  # noqa\n",
                       "src/__tests__/setup-wizard.test.ts": "fs.readdirSync('x')\n"})
        self.fix()
        st = self.rerun()
        self.assertEqual(st["tests"], ["src/__tests__/setup-wizard.test.ts", "tests/test_a.py",
                                       "tests/test_setup_names.py", "tests/test_setup_scan.py"], st)

    def test_28_more_scan_forms_are_planned_and_an_empty_scan_marks_is_the_default(self):
        self.prepare(scan_marks="", full_cmd="python3 -m unittest tests.test_a")
        self.red_full({"tests/test_g1.py": "x = globby(['a'])\n", "tests/test_g2.py": "execSync(`find x`)\n",
                       "tests/test_g3.py": "y = discover(a)\n", "tests/test_g4.py": "z = glob('a')\n",
                       "tests/test_none.py": "x = 1\n"})
        self.fix()
        st = self.rerun()
        self.assertEqual(st["tests"], ["tests/test_a.py", "tests/test_g1.py", "tests/test_g2.py", "tests/test_g3.py",
                                       "tests/test_g4.py"], st)

    def test_s9_a_rerun_record_without_base_finished_is_no_full_run_time(self):
        self.prepare()
        self.auto("on")
        self.record(kind="rerun", result="green", started="2026-11-25 22:10", finished="2026-11-25 22:30")
        self.assertEqual(self.nightly("--due", env={"AGENT_FAKE_NOW": "2026-11-25 23:00"}).returncode, 0)


READER = "import unittest\n\n\nclass R(unittest.TestCase):\n    def test_r(self):\n        self.assertTrue(%r)\n"


class DocsMixin:
    """rerun-docs (owner rule 2026-12-07): a changed documentation file never blocks the re-run; the tests that read it
    join the plan."""

    def test_d_a_test_fix_with_a_status_doc_and_a_changelog_starts_and_names_the_docs(self):
        self.prepare()
        r_commit = self.red_full({"PROJECT_STATUS.md": "a\n"})
        self.fix({"PROJECT_STATUS.md": "b\n", "changelog/x.md": "x\n", "docs/y.md": "y\n"})
        st = self.rerun()
        self.assertEqual((st["kind"], st["result"]), ("rerun", "green"), st)
        self.assertEqual(st["tests"], ["tests/test_a.py"])
        self.assertEqual(st["why"], "only test files and documentation changed since the red full run on %s: "
                                    "tests/test_a.py (docs: PROJECT_STATUS.md, changelog/x.md, docs/y.md)" % r_commit[:7])

    def test_d_many_docs_are_cut_after_three(self):
        self.prepare()
        self.red_full()
        self.fix({"d/%d.md" % i: "x\n" for i in range(5)})
        why = self.rerun()["why"]
        self.assertIn("(docs: d/0.md, d/1.md, d/2.md + 2 more)", why)

    def test_d_a_test_naming_a_changed_doc_by_path_or_basename_joins_the_plan(self):
        self.prepare()
        self.red_full({"docs/UI_STANDARDS.md": "a\n", "docs/A.md": "a\n",
                       "tests/test_p.py": READER % "docs/UI_STANDARDS.md",
                       "tests/test_q.py": READER % "UI_STANDARDS.md",
                       "tests/test_s.py": READER % "A.md"})
        self.fix({"docs/UI_STANDARDS.md": "b\n", "docs/A.md": "b\n"})
        st = self.rerun()
        # a short basename (A.md) is not searched alone: test_s names it by basename only
        self.assertEqual(st["tests"], ["tests/test_a.py", "tests/test_p.py", "tests/test_q.py"], st)

    def test_d_a_short_basename_is_found_by_its_path(self):
        self.prepare()
        self.red_full({"docs/A.md": "a\n", "tests/test_s.py": READER % "docs/A.md"})
        self.fix({"docs/A.md": "b\n"})
        self.assertEqual(self.rerun()["tests"], ["tests/test_a.py", "tests/test_s.py"])

    def test_d_only_a_doc_changed_and_no_test_reads_it_needs_the_full_run(self):
        self.prepare()
        self.red_full({"PROJECT_STATUS.md": "a\n"})
        self.commit({"PROJECT_STATUS.md": "b\n"})
        self.refused("no test file changed")

    def test_d_only_a_doc_changed_and_a_test_reads_it_starts_with_that_test(self):
        self.prepare()
        self.red_full({"docs/UI_STANDARDS.md": "a\n", "tests/test_p.py": READER % "docs/UI_STANDARDS.md"})
        self.commit({"docs/UI_STANDARDS.md": "b\n"})
        st = self.rerun()
        self.assertEqual(st["tests"], ["tests/test_a.py", "tests/test_p.py"], st)
        self.assertEqual(self.ran(), ["tests/test_a.py", "tests/test_p.py"])
        self.assertIn("documentation", st["why"])

    def test_d_a_deleted_doc_passes_too(self):
        self.prepare()
        self.red_full({"docs/old.md": "a\n"})
        self.commit({"tests/test_a.py": PASSING}, delete=("docs/old.md",))
        self.assertIn("docs/old.md", self.rerun()["why"])

    def test_d_a_txt_file_or_a_doc_in_a_test_folder_is_no_document(self):
        self.prepare()
        base = {"tests/data/out.txt": "a\n", "tests/fixtures/a.md": "a\n", "requirements.txt": "a\n",
                "CMakeLists.txt": "a\n", "qa/x/e2e/plan.md": "a\n"}
        r_commit = self.red_full(base)
        for rel in ("tests/data/out.txt", "tests/fixtures/a.md", "requirements.txt", "CMakeLists.txt"):
            with self.subTest(rel=rel):
                self.git("reset", "-q", "--hard", r_commit)
                self.fix({rel: "changed\n"})
                self.refused(rel + " is not a test file")

    def test_d_a_qa_md_under_an_e2e_folder_is_a_document(self):
        self.prepare()
        self.red_full({"qa/x/e2e/plan.md": "a\n"})
        self.fix({"qa/x/e2e/plan.md": "b\n"})
        self.assertIn("docs: qa/x/e2e/plan.md", self.rerun()["why"])

    def test_d_a_doc_read_by_a_test_after_a_red_rerun_starts_with_the_reader(self):
        self.prepare(related_cmd="python3 -m unittest {modules}")
        self.red_full({"docs/UI_STANDARDS.md": "a\n", "tests/test_p.py": READER % "docs/UI_STANDARDS.md"})
        self.fix({"tests/test_a.py": FAILING.replace("red", "still red")}, "a wrong fix")
        self.assertEqual(self.rerun()["result"], "red")
        self.commit({"docs/UI_STANDARDS.md": "b\n"})
        st = self.rerun()
        self.assertEqual(st["kind"], "rerun", st)
        self.assertIn("tests/test_p.py", st["tests"])

    def test_d_a_code_file_with_a_comment_only_change_still_needs_the_full_run(self):
        self.prepare()
        self.red_full({"bin/x.py": "x = 1\n"})
        self.fix({"bin/x.py": "x = 1  # a note\n"})
        self.assertEqual(self.refused("bin/x.py is not a test file"),
                         "NIGHTLY: full run needed: bin/x.py is not a test file")

    def test_d_a_doc_named_in_test_config_needs_the_full_run(self):
        self.prepare(test_config="docs/cfg.md")
        self.red_full({"docs/cfg.md": "a\n"})
        self.fix({"docs/cfg.md": "b\n", "PROJECT_STATUS.md": "x\n"})
        self.refused("docs/cfg.md")


class RerunSkipMixin:
    """rerun_skip: files the planner adds that match the globs are dropped; a failed or changed file never is."""

    E2E = "tests/x.e2e-spec.ts"
    NAMES = "// reads tests/test_a.py\n"

    def skipped_line(self, out):
        return [l for l in out.splitlines() if l.startswith("rerun: skipped by rerun_skip: ")]

    def test_s1_a_matching_added_file_is_dropped_and_one_line_says_so(self):
        self.prepare(rerun_skip="*.e2e-spec.ts")
        self.red_full({self.E2E: self.NAMES})
        self.fix()
        r = self.nightly("--rerun", "--wait")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.skipped_line(r.stdout), ["rerun: skipped by rerun_skip: 1 files (%s)" % self.E2E], r.stdout)
        self.assertEqual(self.status_file()["tests"], ["tests/test_a.py"])
        self.assertEqual(self.ran(), ["tests/test_a.py"])

    def test_s2_without_the_fact_the_file_stays_in_the_plan(self):
        self.prepare()
        self.red_full({self.E2E: self.NAMES})
        self.fix()
        r = self.nightly("--rerun", "--wait")
        self.assertEqual(self.skipped_line(r.stdout), [], r.stdout)
        self.assertEqual(self.status_file()["tests"], ["tests/test_a.py", self.E2E])

    def test_s3_the_failed_file_matching_is_refused(self):
        self.prepare(rerun_skip="tests/test_a.py")
        self.red_full()
        self.fix()
        self.refused("tests/test_a.py matches rerun_skip but must run")

    def test_s4_a_changed_test_file_matching_is_refused(self):
        self.prepare(rerun_skip="tests/test_b.py")
        self.red_full({"tests/test_b.py": "x = 1\n"})
        self.fix({"tests/test_b.py": "x = 2\n"})
        self.refused("tests/test_b.py matches rerun_skip but must run")

    def test_s5_two_globs_with_spaces_both_work(self):
        self.prepare(rerun_skip="*.e2e-spec.ts, tests/test_g*.py")
        self.red_full({self.E2E: self.NAMES, "tests/test_guard.py": "# reads test_a\n"})
        self.fix()
        r = self.nightly("--rerun", "--wait")
        self.assertEqual(self.skipped_line(r.stdout),
                         ["rerun: skipped by rerun_skip: 2 files (tests/test_guard.py, %s)" % self.E2E], r.stdout)
        self.assertEqual(self.status_file()["tests"], ["tests/test_a.py"])

    def test_s6_a_glob_matching_nothing_leaves_the_plan_and_prints_no_line(self):
        self.prepare(rerun_skip="*.nothing")
        self.red_full({self.E2E: self.NAMES})
        self.fix()
        r = self.nightly("--rerun", "--wait")
        self.assertEqual(self.skipped_line(r.stdout), [], r.stdout)
        self.assertEqual(self.status_file()["tests"], ["tests/test_a.py", self.E2E])


class TestRerunLocal(RerunSkipMixin, DocsMixin, ReviewOneMixin, RerunMixin, NetCase):
    """The re-run on this machine (no connected machine named)."""

    def setUp(self):
        super().setUp()
        self.git("config", "--local", "auto-pipeline.workingbranch", "ap-main-t")

    def nightly(self, *args, env=None):
        return self.repo.run("agent-nightly.sh", *args, env=env, timeout=120)

    def status_file(self):
        with open(os.path.join(self.gitdir(), "agent_nightly.json")) as fh:
            return json.load(fh)

    def test_a_background_rerun_refusal_is_printed_before_it_starts(self):
        self.prepare()
        self.red_full()
        self.commit({"bin/x.py": "x\n"})
        r = self.nightly("--rerun")
        self.assertEqual(r.returncode, 1)
        self.assertIn("NIGHTLY: full run needed: bin/x.py", r.stdout)

    def test_a_rerun_makes_no_selection_miss(self):
        self.prepare(related_cmd="python3 -m unittest {modules}")
        self.commit({"tests/test_a.py": PASSING}, "green base")
        self.nightly("--start", "--wait")
        self.assertEqual(self.status_file()["result"], "green")
        self.commit({"tests/test_a.py": FAILING}, "break")
        self.nightly("--start", "--wait")
        self.assertEqual(self.status_file()["result"], "red")
        self.fix({"tests/test_a.py": FAILING.replace("red", "again")}, "wrong fix")
        misses = os.path.join(self.gitdir(), "agent_selection_misses.txt")
        before = open(misses).read() if os.path.exists(misses) else ""
        self.assertEqual(self.rerun()["result"], "red")
        after = open(misses).read() if os.path.exists(misses) else ""
        self.assertEqual(before, after, "a re-run never records a selection miss")

    def test_failures_works_on_a_red_rerun(self):
        self.prepare(related_cmd="python3 -m unittest {modules}")
        self.red_full()
        self.fix({"tests/test_a.py": FAILING.replace("red", "again")}, "wrong fix")
        self.assertEqual(self.rerun()["result"], "red")
        out = self.nightly("--failures").stdout
        self.assertIn("tests.test_a", out)


class TestRerunRemote(ReviewOneMixin, RerunMixin, RemoteCase):
    """Example 14: the same on the connected machine (full_run_where=remote)."""

    def setUp(self):
        super().setUp()
        self.machine()

    def test_14_the_rerun_runs_on_the_connected_machine(self):
        self.prepare()
        self.red_full()
        tip = self.fix()
        st = self.rerun()
        self.assertEqual((st["kind"], st["result"], st["commit"], st["where"]), ("rerun", "green", tip,
                                                                                   "connected machine"), st)
        creates = [c for c in self.calls() if c[:2] == ["worktree", "create"]]
        self.assertIn(tip, creates[-1])
        self.assertEqual(self.ran(), ["tests/test_a.py"])
        self.assertEqual(self.left_over(), [])
        self.assertEqual(self.nightly("--release-ok").returncode, 0)

    def test_14b_a_different_commit_there_is_a_red_rerun(self):
        self.prepare()
        r_commit = self.red_full()
        tip = self.fix()
        self.flag("ran", r_commit)
        st = self.rerun()
        self.assertEqual((st["kind"], st["result"]), ("rerun", "red"), st)
        self.assertEqual(st["failed"], ["the connected machine ran %s, not %s" % (r_commit[:7], tip[:7])])
        self.assertEqual(self.nightly("--release-ok").returncode, 1)

    def test_17b_the_remote_full_run_keeps_the_file_line(self):
        self.prepare(full_cmd="echo 'FAIL: %s'; exit 1" % TSX_FAIL)
        self.commit({TSX: "x\n", "tests/test_a.py": PASSING}, "R")
        self.nightly("--start", "--wait")
        self.assertEqual(self.status_file()["failed"], [TSX_FAIL])
        self.commit({TSX: "fixed\n"}, "fix")
        st = self.rerun()
        self.assertEqual((st["kind"], st["result"], st["tests"]), ("rerun", "green", [TSX]), st)

    def test_29_a_planned_path_with_an_at_sign_is_compared_the_way_the_row_is_cleaned(self):
        said = "(no runner)"
        guard = "apps/@scope/x.test.ts"
        self.prepare(related_not_run=said, guard_tests=guard,
                     related_cmd='echo "%s %s"; : {tests}' % (guard, said))
        self.red_full({guard: "x\n"})
        self.fix()
        st = self.rerun()
        self.assertEqual((st["result"], st["failed"]), ("red", ["not run: " + guard]), st)

    def test_s5_more_than_200_not_run_rows_make_the_rerun_red(self):
        said = "skipped (no runner)"
        self.prepare(related_not_run=said,
                     related_cmd='for i in $(seq 250); do echo "row $i %s"; done; : {tests}' % said)
        self.red_full()
        self.fix()
        st = self.rerun()
        self.assertEqual((st["result"], st["failed"]), ("red", ["not run: too many lines"]), st)

    def test_18c_the_remote_rerun_reads_the_not_run_text(self):
        said = "skipped (no runner)"
        self.prepare(related_not_run=said, related_cmd='echo "tests/test_a.py %s"; : {tests}' % said)
        self.red_full()
        self.fix()
        st = self.rerun()
        self.assertEqual((st["result"], st["failed"]), ("red", ["not run: tests/test_a.py"]), st)


if __name__ == "__main__":
    unittest.main()
