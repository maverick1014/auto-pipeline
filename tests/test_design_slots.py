"""bin/agent-design-slots.sh and the design.<slot> repo keys (requirements/phase-a-design-lane.md, Slots; examples 1, 2, 3, 9)."""
import os
import re
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "bin", "agent-design-slots.sh")
SLOTS = ["brief", "examples", "mock", "domain", "architect"]
SHIPPED = ["bin/agent-design-slots.sh", "skills/design-slots/SKILL.md"]


class SlotsCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = os.path.realpath(self._tmp.name)
        subprocess.run(["git", "init", "-q", self.dir], check=True)

    def conf(self, *lines):
        with open(os.path.join(self.dir, "agent_repo.conf"), "w") as fh:
            fh.write("\n".join(lines) + "\n")

    def read_conf(self):
        with open(os.path.join(self.dir, "agent_repo.conf")) as fh:
            return fh.read()

    def agent(self, name):
        d = os.path.join(self.dir, ".claude", "agents")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name + ".md"), "w") as fh:
            fh.write("---\nname: %s\ndescription: x\n---\nbody\n" % name)

    def run_s(self, *args):
        return subprocess.run([SCRIPT] + list(args), cwd=self.dir, capture_output=True, text=True, timeout=60)

    def rows(self, p):
        return [line.split("\t") for line in p.stdout.splitlines()]


class ResolveTest(SlotsCase):
    def test_example1_repo_agent_for_brief_defaults_elsewhere(self):
        self.conf("version=1", "design.brief=requirements-agent")
        self.agent("requirements-agent")
        p = self.run_s("resolve")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.rows(p), [
            ["brief", "requirements-agent", "repo"],
            ["examples", "design-examples", "plugin"],
            ["mock", "design-mock", "plugin"],
            ["domain", "", "none"],
            ["architect", "design-architect", "plugin"],
        ])

    def test_no_conf_all_defaults(self):
        p = self.run_s("resolve")
        self.assertEqual([r[0] for r in self.rows(p)], SLOTS)
        self.assertEqual([r[2] for r in self.rows(p)], ["plugin", "plugin", "plugin", "none", "plugin"])

    def test_empty_key_uses_default(self):
        self.conf("design.mock=", "design.domain=")
        rows = self.rows(self.run_s("resolve"))
        self.assertEqual(rows[2], ["mock", "design-mock", "plugin"])
        self.assertEqual(rows[3][2], "none")

    def test_domain_from_repo(self):
        self.conf("design.domain=tax-expert")
        self.agent("tax-expert")
        self.assertEqual(self.rows(self.run_s("resolve"))[3], ["domain", "tax-expert", "repo"])


class RefuseTest(SlotsCase):
    def test_example2_unknown_slot_refused_one_line_naming_5_slots(self):
        self.conf("design.reviewer=x")
        p = self.run_s("check")
        self.assertEqual(p.returncode, 1)
        lines = (p.stdout + p.stderr).strip().splitlines()
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("reviewer", lines[0])
        for s in SLOTS:
            self.assertIn(s, lines[0])

    def test_example3_missing_agent_file_refused_one_line_naming_file(self):
        self.conf("design.mock=ghost")
        p = self.run_s("check")
        self.assertEqual(p.returncode, 1)
        lines = (p.stdout + p.stderr).strip().splitlines()
        self.assertEqual(len(lines), 1, lines)
        self.assertIn(".claude/agents/ghost.md", lines[0])

    def test_check_passes_when_all_present(self):
        self.conf("design.brief=requirements-agent")
        self.agent("requirements-agent")
        p = self.run_s("check")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def raw_agent(self, name, text):
        d = os.path.join(self.dir, ".claude", "agents")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name + ".md"), "w") as fh:
            fh.write(text)

    def test_frontmatter_name_that_differs_from_the_file_is_refused(self):
        self.conf("design.mock=ux")
        self.raw_agent("ux", "---\nname: ux-mocker\ndescription: x\n---\nbody\n")
        for cmd in (("check",), ("resolve",)):
            p = self.run_s(*cmd)
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            lines = (p.stdout + p.stderr).strip().splitlines()
            self.assertEqual(len(lines), 1, lines)
            for want in ("ux.md", "ux-mocker", "ux"):
                self.assertIn(want, lines[0])

    def test_no_frontmatter_name_is_refused_in_one_line(self):
        self.conf("design.mock=ux")
        for body in ("---\ndescription: x\n---\nbody\n", "just a body\n"):
            self.raw_agent("ux", body)
            p = self.run_s("check")
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            lines = (p.stdout + p.stderr).strip().splitlines()
            self.assertEqual(len(lines), 1, lines)
            self.assertIn("ux.md", lines[0])

    def test_frontmatter_name_yaml_comment_and_indent(self):
        self.conf("design.mock=ux")
        for body in ("---\nname: ux # comment\n---\n", "---\n  name: ux\n---\n",
                     "---\nname: ux\n---\n", "---\nname: \"ux\" # c\n---\n"):
            self.raw_agent("ux", body)
            p = self.run_s("check")
            self.assertEqual(p.returncode, 0, (body, p.stdout + p.stderr))

    def test_frontmatter_name_hash_without_space_stays_in_the_value(self):
        self.conf("design.mock=ux")
        self.raw_agent("ux", "---\nname: ux#y\n---\n")
        p = self.run_s("check")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn('"ux#y"', p.stdout + p.stderr)

    def test_frontmatter_name_only_in_a_second_block_is_empty(self):
        self.conf("design.mock=ux")
        self.raw_agent("ux", "---\ndescription: x\n---\nname: ux\n---\nname: ux\n---\n")
        p = self.run_s("check")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("no name:", p.stdout + p.stderr)

    def test_matching_frontmatter_name_passes(self):
        self.conf("design.mock=ux")
        self.agent("ux")
        self.assertEqual(self.run_s("check").returncode, 0)

    def test_set_refuses_a_name_that_differs(self):
        self.raw_agent("ux", "---\nname: ux-mocker\n---\n")
        p = self.run_s("set", "mock", "ux")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "agent_repo.conf")))

    def test_check_passes_without_conf(self):
        self.assertEqual(self.run_s("check").returncode, 0)

    def test_agent_name_with_path_is_refused(self):
        self.conf("design.mock=../x")
        self.assertEqual(self.run_s("check").returncode, 1)


class ResolveRefuseTest(SlotsCase):
    def refused(self, line):
        self.conf(line)
        p = self.run_s("resolve")
        self.assertEqual(p.returncode, 1)
        out = (p.stdout + p.stderr).strip().splitlines()
        self.assertEqual(len(out), 1, out)
        self.assertNotIn("\t", out[0])

    def test_resolve_missing_file(self):
        self.refused("design.mock=ghost")

    def test_resolve_path_name(self):
        self.refused("design.brief=../../etc/passwd")

    def test_resolve_unknown_slot(self):
        self.refused("design.reviewer=x")


class SetTest(SlotsCase):
    def test_set_matches_indented_key(self):
        self.conf("version=1", "  design.brief=old")
        self.assertEqual(self.run_s("set", "brief", "").returncode, 0)
        self.assertEqual(self.rows(self.run_s("resolve"))[0], ["brief", "design-brief", "plugin"])
        self.assertEqual(self.read_conf(), "version=1\n")

    def test_set_matches_tab_before_equals(self):
        self.conf("version=1", "design.brief\t=old")
        self.agent("new")
        self.assertEqual(self.run_s("set", "brief", "new").returncode, 0)
        self.assertEqual(self.read_conf().count("design.brief"), 1)
        self.assertEqual(self.rows(self.run_s("resolve"))[0], ["brief", "new", "repo"])

    def test_set_without_agent_argument_is_usage_error(self):
        self.conf("design.mock=a1")
        self.agent("a1")
        p = self.run_s("set", "mock")
        self.assertEqual(p.returncode, 2)
        self.assertEqual(self.read_conf(), "design.mock=a1\n")

    def test_set_writes_key_and_keeps_rest(self):
        self.conf("# facts", "version=1", "core_paths=a/,b/", "edge=empty value")
        self.agent("requirements-agent")
        p = self.run_s("set", "brief", "requirements-agent")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.read_conf().splitlines(),
                         ["# facts", "version=1", "core_paths=a/,b/", "edge=empty value", "design.brief=requirements-agent"])

    def test_set_replaces_existing_key(self):
        self.conf("version=1", "design.brief=old", "edge=x")
        self.agent("new")
        self.assertEqual(self.run_s("set", "brief", "new").returncode, 0)
        self.assertEqual(self.read_conf().splitlines(), ["version=1", "design.brief=new", "edge=x"])

    def test_set_creates_conf_when_missing(self):
        self.agent("a1")
        self.assertEqual(self.run_s("set", "mock", "a1").returncode, 0)
        self.assertEqual(self.read_conf().splitlines(), ["design.mock=a1"])

    def test_set_unknown_slot_refused_conf_unchanged(self):
        self.conf("version=1")
        self.agent("a1")
        p = self.run_s("set", "reviewer", "a1")
        self.assertEqual(p.returncode, 1)
        self.assertEqual(len((p.stdout + p.stderr).strip().splitlines()), 1)
        for s in SLOTS:
            self.assertIn(s, p.stdout + p.stderr)
        self.assertEqual(self.read_conf(), "version=1\n")

    def test_set_missing_file_refused_conf_unchanged(self):
        self.conf("version=1")
        p = self.run_s("set", "mock", "ghost")
        self.assertEqual(p.returncode, 1)
        self.assertIn(".claude/agents/ghost.md", p.stdout + p.stderr)
        self.assertEqual(self.read_conf(), "version=1\n")

    def test_set_empty_clears_key(self):
        self.conf("version=1", "design.mock=a1")
        self.assertEqual(self.run_s("set", "mock", "").returncode, 0)
        self.assertEqual(self.read_conf(), "version=1\n")


class KeysErrorTest(SlotsCase):
    """design-keys failing: one stderr line, defaults stay (slots-error-line)."""

    def fixture(self, conf_py):
        b = os.path.join(self.dir, "fakebin")
        os.makedirs(b)
        for n in ("agent-design-slots.sh", "agent-roots.sh"):
            with open(os.path.join(ROOT, "bin", n)) as fh:
                body = fh.read()
            with open(os.path.join(b, n), "w") as fh:
                fh.write(body)
            os.chmod(os.path.join(b, n), 0o755)
        with open(os.path.join(b, "agent_conf.py"), "w") as fh:
            fh.write(conf_py)
        return os.path.join(b, "agent-design-slots.sh")

    def run_f(self, script, *args):
        return subprocess.run([script] + list(args), cwd=self.dir, capture_output=True, text=True, timeout=60)

    BROKEN = "import sys\nsys.stderr.write('boom: bad conf\\nsecond line\\n')\nsys.exit(3)\n"

    def test_failing_design_keys_one_error_line_and_defaults(self):
        script = self.fixture(self.BROKEN)
        p = self.run_f(script, "resolve")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([r.split("\t")[2] for r in p.stdout.splitlines()], ["plugin", "plugin", "plugin", "none", "plugin"])
        lines = p.stderr.splitlines()
        self.assertEqual(len(lines), 1, p.stderr)
        self.assertIn("exit 3", lines[0])
        self.assertIn("boom: bad conf", lines[0])
        self.assertNotIn("second line", lines[0])
        self.assertIn("using defaults", lines[0])

    def test_working_design_keys_no_stderr_same_output(self):
        script = self.fixture("print('brief\\tmy-agent')\n")
        self.agent("my-agent")
        p = self.run_f(script, "resolve")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stderr, "")
        self.assertEqual(p.stdout.splitlines()[0], "brief\tmy-agent\trepo")

    def test_check_reports_the_error_line(self):
        script = self.fixture(self.BROKEN)
        p = self.run_f(script, "check")
        self.assertIn("exit 3", p.stdout + p.stderr)
        self.assertEqual(len((p.stdout + p.stderr).splitlines()), 1)


class ShippedFilesTest(unittest.TestCase):
    def test_example9_no_private_value_in_new_files(self):
        for rel in SHIPPED + ["tests/test_design_slots.py"]:
            with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
                body = fh.read()
            self.assertIsNone(re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", body), rel)
            self.assertIsNone(re.search(r"\d{10,}", body), rel)
            if rel in SHIPPED:  # this file names the words it looks for
                for word in ("nia" "gawan", "shop-app", "office-app", "posp", "shiya" "wase", "maver" "ick"):
                    self.assertNotIn(word, body.lower(), rel)

    def test_skill_has_frontmatter_and_names_slots(self):
        with open(os.path.join(ROOT, "skills", "design-slots", "SKILL.md"), encoding="utf-8") as fh:
            body = fh.read()
        self.assertTrue(body.startswith("---\nname: design-slots\ndescription: "))
        for s in SLOTS:
            self.assertIn(s, body)
        self.assertIn("agent-design-slots.sh set", body)


if __name__ == "__main__":
    unittest.main()
