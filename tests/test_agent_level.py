"""Tests of agent-level, one class per feature."""

import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import os  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402


HERE = os.path.dirname(os.path.abspath(__file__))


from scripthelp import ROOT, BIN  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
from scripthelp import ScriptCase  # noqa: E402
from scripthelp import ScriptRepo  # noqa: E402


class TestF10StringLiterals(unittest.TestCase):
    def level(self, files_before, files_after):
        d = tempfile.mkdtemp(prefix="f10_")
        self.addCleanup(subprocess.run, ["rm", "-rf", d])
        g = lambda *a: subprocess.run(["git", "-C", d] + list(a), check=True, capture_output=True, text=True).stdout
        g("init", "-q")
        g("config", "user.email", "t@t")
        g("config", "user.name", "t")
        for rel, body in files_before.items():
            os.makedirs(os.path.dirname(os.path.join(d, rel)) or d, exist_ok=True)
            with open(os.path.join(d, rel), "w") as fh:
                fh.write(body)
        g("add", "-A")
        g("commit", "-q", "-m", "base")
        g("tag", "base")
        for rel, body in files_after.items():
            with open(os.path.join(d, rel), "w") as fh:
                fh.write(body)
        r = run_level(self, ["check", "--base", "base"], d, dict(os.environ))
        return [l for l in r.stdout.splitlines() if l.startswith("FILE ")]

    def test_sql_role_and_url_strings_are_code(self):
        cases = [("app.py", 'QUERY = "SELECT * FROM users"\n', 'QUERY = "DELETE FROM users"\n'),
                 ("auth.js", "const ROLE = 'admin';\n", "const ROLE = 'guest';\n"),
                 ("api.py", 'URL = "https://api.example.com/v1"\n', 'URL = "https://evil.example.net/v1"\n')]
        for rel, before, after in cases:
            with self.subTest(file=rel):
                lines = self.level({rel: before}, {rel: after})
                self.assertTrue(lines and lines[0].startswith("FILE %s: code" % rel), lines)

    def test_a_comment_stays_text(self):
        lines = self.level({"app.py": "# list the users\nx = 1\n"}, {"app.py": "# list every user\nx = 1\n"})
        self.assertTrue(lines and lines[0].startswith("FILE app.py: text"), lines)


class TestG7(TestF10StringLiterals):
    test_sql_role_and_url_strings_are_code = None
    test_a_comment_stays_text = None

    def test_expressions_in_markup_and_config_values_are_code(self):
        cases = [("src/Admin.tsx", "export const A = (u) => u.role === 'admin' ? <p>x</p> : null;\n",
                  "export const A = (u) => u.role === 'guest' ? <p>x</p> : null;\n"),
                 ("src/Btn.vue", "<template><b @click=\"go('home')\">Go</b></template>\n",
                  "<template><b @click=\"go('admin')\">Go</b></template>\n"),
                 ("config/app.yml", "role: \"admin\"\n", "role: \"guest\"\n"),
                 ("config/app.json", '{"role": "admin"}\n', '{"role": "guest"}\n')]
        for rel, before, after in cases:
            with self.subTest(file=rel):
                lines = self.level({rel: before}, {rel: after})
                self.assertTrue(lines and lines[0].startswith("FILE %s: " % rel) and ": text" not in lines[0]
                                and ": style" not in lines[0], lines)

    def test_text_between_tags_and_locale_values_stay_text(self):
        for rel, before, after in (("src/Home.tsx", "export const H = () => <h1>Welcome</h1>;\n",
                                    "export const H = () => <h1>Welcome back</h1>;\n"),
                                   ("src/locales/en.json", '{"title": "Report"}\n', '{"title": "Monthly report"}\n')):
            with self.subTest(file=rel):
                lines = self.level({rel: before}, {rel: after})
                self.assertTrue(lines and ": text" in lines[0], lines)


class TestG12LocaleFiles(TestF10StringLiterals):
    test_sql_role_and_url_strings_are_code = None
    test_a_comment_stays_text = None

    def test_a_two_letter_config_stem_is_code(self):
        lines = self.level({"config/db.json": '{"host": "prod-db"}\n'}, {"config/db.json": '{"host": "staging-db"}\n'})
        self.assertTrue(lines and ": text" not in lines[0], lines)

    def test_real_locale_files_stay_text(self):
        for rel in ("src/locales/en.json", "lang/fr.json", "web/zh-CN.json"):
            with self.subTest(file=rel):
                lines = self.level({rel: '{"title": "Report"}\n'}, {rel: '{"title": "Monthly report"}\n'})
                self.assertTrue(lines and ": text" in lines[0], lines)


# owner 1A 2026-11-25 (requirement section 15): FULL SUITE is gone, MODULE TESTS is the largest per-task check
# section 21 (owner, 2026-11-25): the PR-style review heads the table and is the main check of every task
TOOL = ["PR REVIEW", "DIFF SCAN", "BUILD", "RELATED TESTS", "MODULE TESTS", "GUARD TESTS", "DB CHECK",
        "DATA CHECK", "CORE REVIEW", "SECURITY", "CONTRACT CHECK"]


BRIEF = ["EXAMPLES TEST", "FLOW CHECK", "UI CHECK", "REAL DATA COUNT"]


FILE_LINE = re.compile(r"^FILE (\S+): (\S+) \((.*)\)$")


def blocks_module():
    sys.path.insert(0, BIN)
    import importlib
    import agent_blocks  # noqa: F401
    return importlib.reload(agent_blocks)


# test-slim-3: a level test gets a normal ScriptRepo (a link to the template's plugin was tried: it saved about
# 6 s for the file, but the template is rebuilt every minute and a link to it can dangle)
LevelRepo = ScriptRepo


class LevelBase(ScriptCase):
    def setUp(self):
        if self.script and not os.path.exists(os.path.join(BIN, self.script)):
            self.fail("bin/%s does not exist yet. Write it." % self.script)
        self.repo = LevelRepo()
        self.addCleanup(self.repo.cleanup)


class BlocksCase(LevelBase):
    script = "agent-level.sh"

    def git(self, *args, cwd=None):
        return subprocess.run(["git", "-C", cwd or self.repo.dir] + list(args), check=True,
                              capture_output=True, text=True).stdout.strip()

    def put(self, files, cwd=None):
        for rel, body in files.items():
            full = os.path.join(cwd or self.repo.dir, rel)
            if body is None:
                os.remove(full)
                continue
            os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
            with open(full, "wb" if isinstance(body, bytes) else "w") as fh:
                fh.write(body)

    def repo_conf(self, text):
        self.put({"agent_repo.conf": text})

    def base(self, files=None, conf=None):
        if conf is not None:
            self.repo_conf(conf)
        self.put(files or {})
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "base")
        self.git("tag", "-f", "base")

    def check(self, *extra):
        r = run_level(self, ["check", "--base", "base"] + list(extra), self.repo.cwd, self.repo._env(None))
        self.assertEqual(r.returncode, 0, "exit %d\n%s\n%s" % (r.returncode, r.stdout, r.stderr))
        return r

    def blocks(self, r):
        first = r.stdout.splitlines()[0]
        self.assertTrue(first.startswith("BLOCKS: "), r.stdout)
        return first[len("BLOCKS: "):].split(", ")

    def files(self, r):
        out = {}
        for line in r.stdout.splitlines():
            m = FILE_LINE.match(line)
            if m:
                out[m.group(1)] = (m.group(2), m.group(3))
        return out

    def detail(self, r, block):
        for line in r.stdout.splitlines():
            if line.startswith(block + ": "):
                return line[len(block) + 2:]
        self.fail("no %s line in:\n%s" % (block, r.stdout))

    def not_triggered(self, r):
        for line in r.stdout.splitlines():
            if line.startswith("NOT TRIGGERED: "):
                return line[len("NOT TRIGGERED: "):].split(", ")
        return []

    def run_case(self, before, after, conf=None, extra=()):
        self.base(before, conf)
        self.put(after)
        return self.check(*extra)


CONF_JS = ("guard_tests=tests/tree.test.js\n"
           "build_cmd=npm run lint && npx tsc --noEmit\n"
           "related_cmd=npx jest --maxWorkers=2 {tests}\n"
           "full_cmd=npx jest --maxWorkers=2\n")


class TestTheTable(unittest.TestCase):

    def setUp(self):
        if not os.path.exists(os.path.join(BIN, "agent_blocks.py")):
            self.fail("bin/agent_blocks.py does not exist yet. Write it.")
        self.mod = blocks_module()

    def test_thirteen_blocks_in_table_order(self):
        self.assertEqual([b["name"] for b in self.mod.BLOCKS], TOOL + BRIEF)

    def test_who_picks_each_block(self):
        picked = {b["name"]: b["picked"] for b in self.mod.BLOCKS}
        self.assertEqual({n for n, p in picked.items() if p == "tool"}, set(TOOL))
        self.assertEqual({n for n, p in picked.items() if p == "brief"}, set(BRIEF))

    def test_every_row_has_trigger_runs_and_sign(self):
        for b in self.mod.BLOCKS:
            with self.subTest(block=b["name"]):
                self.assertEqual(set(b), {"name", "picked", "trigger", "runs", "sign"})
                for key in ("trigger", "runs", "sign"):
                    self.assertTrue(b[key].strip(), key)
                self.assertNotIn("|", b["trigger"] + b["runs"] + b["sign"])

    def test_who_signs(self):
        sign = {b["name"]: b["sign"] for b in self.mod.BLOCKS}
        self.assertEqual(sign["DATA CHECK"], "yes")
        self.assertEqual(sign["MODULE TESTS"], "a dependency, lockfile, CI or test-config change")
        self.assertIn("changes or removes data or columns", sign["DB CHECK"])
        self.assertIn("permission", sign["CORE REVIEW"])
        for name in ("PR REVIEW", "DIFF SCAN", "BUILD", "RELATED TESTS", "GUARD TESTS") + tuple(BRIEF):
            self.assertEqual(sign[name], "no", name)

    def test_triggers_say_what_the_requirement_says(self):
        trig = {b["name"]: b["trigger"] for b in self.mod.BLOCKS}
        self.assertEqual(trig["DIFF SCAN"], "every task")
        self.assertEqual(trig["PR REVIEW"], "every task")
        runs = {b["name"]: b["runs"] for b in self.mod.BLOCKS}
        for phrase in ("did not build it", "reads the diff against the approved requirement", "nothing else",
                       "edge list", "no check deleted", "no secret", "diff size"):
            self.assertIn(phrase, runs["PR REVIEW"])
        self.assertNotIn("runs the real thing", runs["PR REVIEW"])
        self.assertEqual(trig["FLOW CHECK"], "what a user does changes")
        self.assertTrue(trig["UI CHECK"].startswith("what a user sees changes"))
        for name in ("FLOW CHECK", "UI CHECK"):
            self.assertIn("15-minute time box", runs[name])
            self.assertIn("ideas file", runs[name])
        self.assertIn("LIGHT", runs["RELATED TESTS"])
        self.assertIn("release run or the nightly", runs["RELATED TESTS"])
        self.assertIn("release run or the nightly", runs["MODULE TESTS"])
        self.assertEqual(trig["BUILD"], "code changed")
        self.assertEqual(trig["RELATED TESTS"], "code, text or rule files changed")
        self.assertEqual(trig["GUARD TESTS"], "code or text changed")
        self.assertEqual(trig["DB CHECK"], "a migration or schema file is in the diff")
        self.assertEqual(trig["DATA CHECK"], "a script that changes live data")
        self.assertEqual(trig["MODULE TESTS"],
                         "code used by other modules changed, or dependencies, lockfile, CI or test config changed")
        self.assertNotIn("API change", {b["name"]: b["runs"] for b in self.mod.BLOCKS}["RELATED TESTS"])
        self.assertNotIn("FULL SUITE", [b["name"] for b in self.mod.BLOCKS])
        self.assertIn("core path", trig["CORE REVIEW"])
        self.assertIn("posting rule", trig["CORE REVIEW"])

    def test_the_net_is_outside_tasks(self):
        self.assertEqual([n["name"] for n in self.mod.NET], ["NIGHTLY RUN", "RELEASE RUN", "RELEASE SMOKE"])
        release = {n["name"]: n["runs"] for n in self.mod.NET}["RELEASE RUN"]
        for phrase in ("full suite once on the working branch", "new fixer agent", "never back to the builder",
                       "waits until it is green"):
            self.assertIn(phrase, release)   # owner 1A 2026-11-25 (section 17)
        for n in self.mod.NET:
            self.assertTrue(n["runs"].strip())

    def run_cli(self, *args):
        return subprocess.run([sys.executable, os.path.join(BIN, "agent_blocks.py")] + list(args),
                              capture_output=True, text=True, timeout=30)

    def test_names_cli(self):
        r = self.run_cli("names")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), TOOL + BRIEF)

    def test_table_cli_prints_one_markdown_row_per_block(self):
        r = self.run_cli("table")
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.splitlines()
        self.assertEqual(lines[0], "| Block | Picked | Trigger | What runs | Owner signs |")
        self.assertRegex(lines[1], r"^\|(-+\|){5}$")
        self.assertEqual(len(lines), 2 + 15)
        for b, line in zip(self.mod.BLOCKS, lines[2:]):
            self.assertEqual(line, "| %s | %s | %s | %s | %s |"
                             % (b["name"], b["picked"], b["trigger"], b["runs"], b["sign"]))

    def test_usage_error(self):
        r = self.run_cli("nope")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "")
        self.assertEqual(len(r.stderr.strip().splitlines()), 1)


class TestOutputShape(BlocksCase):

    def test_no_changes(self):
        self.base({"src/a.js": "x()\n"})
        r = self.check()
        self.assertEqual(r.stdout.splitlines()[0], "BLOCKS: PR REVIEW, DIFF SCAN")
        self.assertIn("no changes", r.stdout.splitlines())

    def test_line_order(self):
        r = self.run_case({"src/a.js": "x()\n", "tests/a.test.js": "require('../src/a')\n"},
                          {"src/a.js": "y()\n"}, conf=CONF_JS)
        lines = r.stdout.splitlines()
        self.assertTrue(lines[0].startswith("BLOCKS: "))
        self.assertTrue(lines[1].startswith("FILE "), r.stdout)
        tags = [l.split(":")[0] for l in lines]
        self.assertLess(tags.index("DIFF SCAN"), tags.index("NOT TRIGGERED"))
        self.assertEqual(lines[-1], "BRIEF PICKS: EXAMPLES TEST, FLOW CHECK, UI CHECK, REAL DATA COUNT "
                                    "(dispatch picks them from the brief)")

    def test_blocks_are_in_table_order_and_brief_blocks_never_in_it(self):
        r = self.run_case({"src/a.js": "x()\n", "tests/a.test.js": "require('../src/a')\n",
                           "package-lock.json": '{"a": 1}\n'},
                          {"src/a.js": "y()\n", "package-lock.json": '{"a": 2}\n'}, conf=CONF_JS)
        got = self.blocks(r)
        names = [b for b in got if b != "OWNER SIGN"]
        self.assertEqual(names, [b for b in TOOL if b in names])
        for b in BRIEF:
            self.assertNotIn(b, got)
        self.assertEqual(got[-1], "OWNER SIGN")

    def test_not_triggered_lists_the_rest_of_the_tool_blocks(self):
        r = self.run_case({"docs/a.md": "x\n"}, {"docs/a.md": "y\n"})
        got, rest = self.blocks(r), self.not_triggered(r)
        self.assertEqual(sorted(got + rest), sorted(TOOL))

    def test_declared_is_ignored_with_one_note(self):
        self.base({"src/a.js": "x()\n"})
        self.put({"src/a.js": "y()\n"})
        r = self.check("--declared", "A")
        self.assertIn("note: --declared is ignored: levels are gone, blocks only", r.stdout.splitlines())
        self.assertNotIn("RAISE", r.stdout)
        self.assertNotIn("REQUIRED TYPE", r.stdout)

    def test_no_level_words_in_the_output(self):
        r = self.run_case({"src/a.js": "x()\n", "src/b.css": "a{}\n"},
                          {"src/a.js": "y()\n", "src/b.css": "b{}\n"})
        for word in ("REQUIRED TYPE", "PART ", "RAISE", "built-in D", "level"):
            self.assertNotIn(word, r.stdout)

    def test_usage_errors_exit_2(self):
        self.base({"src/a.js": "x\n"})
        for args in (["check"], ["check", "--base"], ["check", "--base", "no-such-ref"],
                     ["lower", "--base", "base"], []):
            with self.subTest(args=args):
                r = self.repo.run("agent-level.sh", *args)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertEqual(r.stdout, "")
                self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)

    def test_json(self):
        r = self.run_case({"src/a.js": "x()\n"}, {"src/a.js": "y()\n"}, extra=("--json",))
        data = json.loads(r.stdout)
        self.assertIn("BUILD", data["blocks"])
        self.assertEqual(data["files"]["src/a.js"]["kinds"], ["code"])
        for key in ("blocks", "sign", "files", "findings", "related", "guard"):
            self.assertIn(key, data)


class TestKinds(BlocksCase):

    def kind(self, before, after, path, conf=None):
        r = self.run_case(before, after, conf)
        got = self.files(r)
        self.assertIn(path, got, r.stdout)
        return got[path]

    def kinds_of(self, cases):
        """cases: (path, before, after); one project and one check for all of them (test-slim-3). A file's kind comes
        from that file alone, and every path stays where it is (root-anchored rules), so each has the line it had in
        a project of its own: path -> (kind, reason)."""
        self.base({path: before for path, before, _ in cases})
        self.put({path: after for path, _, after in cases})
        got = self.files(self.check())
        for path, _, _ in cases:
            self.assertIn(path, got, got)
        return got

    def test_code(self):
        self.assertEqual(self.kind({"src/a.py": "x = 1\n"}, {"src/a.py": "x = 2 + y\n"}, "src/a.py")[0], "code")

    def test_a_string_value_in_code_is_code(self):   # check-blocks section 44 F10: a string literal in a code file is code
        k, why = self.kind({"src/a.js": 'const t = "Hello";\n'}, {"src/a.js": 'const t = "Hello there";\n'},
                           "src/a.js")
        self.assertEqual(k, "code")

    def test_comment_only_is_text(self):
        k, why = self.kind({"app/run.py": "# a\nrun()\n"}, {"app/run.py": "# b\nrun()\n"}, "app/run.py")
        self.assertEqual((k, why), ("text", "comment only"))

    def test_docs_are_text(self):
        self.assertEqual(self.kind({"docs/a.md": "x\n"}, {"docs/a.md": "y\n"}, "docs/a.md"), ("text", "text file"))

    def test_rule_files(self):
        paths = ("PRINCIPLES.md", "CLAUDE.md", "AGENTS.md", "skills/merge/SKILL.md", "agents/worker.md",
                 ".claude/skills/x/SKILL.md", ".claude/agents/w.md",
                 # md-slim-principles A 1: the rule files beside the core are rule text too
                 "rules/checks.md", "GLOSSARY.md")
        got = self.kinds_of([(path, "- a\n", "- b\n") for path in paths])
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(got[path][0], "rule")

    def tearDown_repo(self):
        self.repo.cleanup()
        self.repo = LevelRepo()
        self.addCleanup(self.repo.cleanup)

    def test_style(self):
        self.assertEqual(self.kind({"src/a.css": "a{}\n"}, {"src/a.css": "b{}\n"}, "src/a.css"), ("style", "style file"))

    def test_a_colour_value_in_code_is_style(self):
        k, why = self.kind({"src/B.jsx": '<Badge color="#1e88e5" />\n'}, {"src/B.jsx": '<Badge color="#43a047" />\n'},
                           "src/B.jsx")
        self.assertEqual(k, "style")
        self.assertIn("colour change", why)

    def test_a_markup_change_is_code(self):
        k, _ = self.kind({"src/P.jsx": "<Banner text={t} />\n"}, {"src/P.jsx": "{toast(t)}\n"}, "src/P.jsx")
        self.assertEqual(k, "code")

    def test_asset(self):
        self.assertEqual(self.kind({"img/a.png": b"\x89PNG1"}, {"img/a.png": b"\x89PNG2"}, "img/a.png")[0], "asset")

    def test_deps(self):
        cases = (("package-lock.json", '{"a":1}\n', '{"a":2}\n'),
                 ("yarn.lock", "a\n", "b\n"),
                 ("requirements.txt", "flask==2.0\n", "flask==2.1\n"),
                 ("pubspec.yaml", "a: 1\n", "a: 2\n"),
                 ("package.json", '{"dependencies": {"a": "1"}}\n',
                  '{"dependencies": {"a": "2"}}\n'))
        got = self.kinds_of(cases)
        for path, before, after in cases:
            with self.subTest(path=path):
                k, why = got[path]
                self.assertEqual(k, "deps")
                self.assertTrue(why.startswith("built-in: "), why)

    def test_package_json_scripts_only_is_code(self):
        k, _ = self.kind({"package.json": '{"scripts": {"a": "x"}}\n'}, {"package.json": '{"scripts": {"a": "y"}}\n'},
                         "package.json")
        self.assertEqual(k, "code")

    def test_ci_and_test_config(self):
        paths = (".github/workflows/ci.yml", ".gitlab-ci.yml", "jest.config.js", "pytest.ini", "tox.ini",
                 "conftest.py", "vitest.config.ts", "playwright.config.ts", "Jenkinsfile")
        got = self.kinds_of([(path, "a: 1\n", "a: 2\n") for path in paths])
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(got[path][0], "ci")

    def test_test_config_globs_of_the_repo_file(self):
        k, _ = self.kind({"tests/setup_env.py": "A = 1\n"}, {"tests/setup_env.py": "A = 2\n"}, "tests/setup_env.py",
                         conf="test_config=tests/setup_env.py\n")
        self.assertEqual(k, "ci")

    def test_migration_code_file_is_migration_and_code(self):
        k, _ = self.kind({"db/migrations/0001_a.py": "ops = []\n"},
                         {"db/migrations/0001_a.py": "ops = [AddField('note')]\n"}, "db/migrations/0001_a.py")
        self.assertEqual(k, "migration+code")

    def test_sql_in_a_migration_folder(self):
        k, _ = self.kind({}, {"db/migrations/0002.sql": "ALTER TABLE o ADD COLUMN n text;\n"}, "db/migrations/0002.sql")
        self.assertEqual(set(k.split("+")), {"migration", "schema"})

    def test_schema(self):
        self.assertEqual(self.kind({"prisma/schema.prisma": "model A {}\n"},
                                   {"prisma/schema.prisma": "model A { id Int }\n"}, "prisma/schema.prisma")[0],
                         "schema")

    def test_data_script_by_folder_and_write_sql(self):
        k, _ = self.kind({}, {"scripts/fix_balances.py": 'cur.execute("UPDATE accounts SET balance = 0 WHERE id = 5")\n'},
                         "scripts/fix_balances.py")
        self.assertEqual(k, "data-script")

    def test_a_script_that_only_reads_is_code(self):
        k, _ = self.kind({}, {"scripts/count.py": 'cur.execute("SELECT count(*) FROM accounts")\n'},
                         "scripts/count.py")
        self.assertEqual(k, "code")

    def test_data_scripts_globs_of_the_repo_file(self):
        k, _ = self.kind({}, {"ops/repair.rb": "Account.where(x: 1).update_all(y: 2)\n"}, "ops/repair.rb",
                         conf="data_scripts=ops/**\n")
        self.assertEqual(k, "data-script")

    def test_data_script_comment_only_edit_is_text(self):   # level-data-comments
        conf = "data_scripts=apps/plus-api/scripts/**\n" + CONF_JS
        path = "apps/plus-api/scripts/fix.ts"
        k, why = self.kind({path: "// a\nrun(1);\n"}, {path: "// b\nrun(1);\n"}, path, conf=conf)
        self.assertEqual((k, why), ("text", "comment only (data_scripts apps/plus-api/scripts/**)"))

    def test_data_script_whitespace_only_edit_is_text(self):
        conf = "data_scripts=apps/plus-api/scripts/**\n" + CONF_JS
        path = "apps/plus-api/scripts/fix.ts"
        k, why = self.kind({path: "run(1);\n"}, {path: "run(1);\n\n"}, path, conf=conf)
        self.assertEqual(k, "text")
        self.assertIn("whitespace only", why)

    def test_data_script_code_edit_stays_data_script(self):
        conf = "data_scripts=apps/plus-api/scripts/**\n" + CONF_JS
        path = "apps/plus-api/scripts/fix.ts"
        k, _ = self.kind({path: "// a\nrun(1);\n"}, {path: "// a\nrun(2);\n"}, path, conf=conf)
        self.assertEqual(k, "data-script")

    def test_new_data_script_stays_data_script(self):
        conf = "data_scripts=apps/plus-api/scripts/**\n" + CONF_JS
        path = "apps/plus-api/scripts/new.ts"
        k, _ = self.kind({}, {path: "// only a comment\n"}, path, conf=conf)
        self.assertEqual(k, "data-script")

    def test_data_script_edits_that_change_what_runs_stay_data_script(self):   # level-data-comments CORE REVIEW
        self.repo_conf("data_scripts=ops/**\n" + CONF_JS)
        cases = {
            "backslash space": ("ops/a.sh", b"fix_rows \\\n  --dry-run\n", b"fix_rows \\ \n  --dry-run\n"),
            "CRLF": ("ops/b.sh", b"DRY=1\nrun\n", b"DRY=1\r\nrun\r\n"),
            "NBSP": ("ops/c.sh", b"DRY=1\nrun\n", "DRY=1 \nrun\n".encode()),
            "template string": ("ops/d.ts", b"const q = `SELECT 1\nFROM t`;\n", b"const q = `SELECT 1 \nFROM t`;\n"),
            "heredoc blank line": ("ops/e.sh", b"cat <<EOF\na\nb\nEOF\n", b"cat <<EOF\na\n\nb\nEOF\n"),
            "trailing space": ("ops/f.ts", b"run(1);\n", b"run(1); \n"),
        }
        got = self.kinds_of([(path, before, after) for path, before, after in cases.values()])
        for name, (path, _, _) in cases.items():
            with self.subTest(name):
                self.assertEqual(got[path][0], "data-script", got[path])

    def test_data_script_hash_glued_to_a_word_is_not_a_comment(self):   # CORE REVIEW 2: bash reads `)# x` as a word
        self.repo_conf("data_scripts=ops/**\n" + CONF_JS)
        cases = [("ops/x1.sh", "echo $(true)# x\n", "echo $(true)# y\n"),
                 ("ops/x2.sh", "echo $(true)## x\n", "echo $(true)## y\n"),
                 ("ops/x3.sh", "cat <(echo a)# x\n", "cat <(echo a)# y\n")]
        got = self.kinds_of(cases)
        for path, _, _ in cases:
            with self.subTest(path):
                self.assertEqual(got[path][0], "data-script", got[path])

    def test_data_script_indented_whole_line_comment_is_text(self):
        self.repo_conf("data_scripts=ops/**\n" + CONF_JS)
        cases = [("ops/w1.ts", "function f() {\n  run(1);\n}\n", "function f() {\n  // note\n  run(1);\n}\n"),
                 ("ops/w2.ts", "function f() {\n  // a\n  run(1);\n}\n", "function f() {\n  // b\n  run(1);\n}\n"),
                 ("ops/w3.py", "def f():\n    # note\n    run()\n", "def f():\n    run()\n")]
        got = self.kinds_of(cases)
        for path, _, _ in cases:
            with self.subTest(path):
                self.assertEqual(got[path][0], "text", got[path])

    def test_data_script_comment_line_inside_arithmetic_stays_data_script(self):   # CORE REVIEW 3
        self.repo_conf("data_scripts=ops/**\n" + CONF_JS)
        cases = [("ops/y1.sh", "(( x = 1 +\n  2 ))\n", "(( x = 1 +\n  # c\n  2 ))\n"),
                 ("ops/y2.sh", "for (( i = 0;\n  i < 2; i++ )); do :; done\n",
                  "for (( i = 0;\n  # c\n  i < 2; i++ )); do :; done\n"),
                 ("ops/y3.sh", "(( x = 1 +\n  2 ))\n", "(( x = 1 +\n# c\n  2 ))\n"),
                 ("ops/y4.sh", "y=$(( 1 +\n  2 ))\n", "y=$(( 1 +\n  # c\n  2 ))\n")]
        got = self.kinds_of(cases)
        for path, _, _ in cases:
            with self.subTest(path):
                self.assertEqual(got[path][0], "data-script", got[path])

    def test_data_script_comment_edit_in_yaml_or_jsx_stays_data_script(self):
        self.repo_conf("data_scripts=ops/**\n" + CONF_JS)
        cases = [("ops/z1.yaml", "k: |\n  a\n  b\n", "k: |\n  a\n  # c\n  b\n"),
                 ("ops/z2.yml", "# a\nk: 1\n", "# b\nk: 1\n"),
                 ("ops/z3.tsx", "const a = <p>\n  hi\n</p>;\n", "const a = <p>\n  // note\n  hi\n</p>;\n"),
                 ("ops/z4.jsx", "// a\nrun();\n", "// b\nrun();\n")]
        got = self.kinds_of(cases)
        for path, _, _ in cases:
            with self.subTest(path):
                self.assertEqual(got[path][0], "data-script", got[path])

    def test_data_script_one_long_line_of_comments_is_linear(self):
        import time
        self.repo_conf("data_scripts=ops/**\n" + CONF_JS)
        before = "a(); /* c */ " * 8000 + "\n"
        after = before.replace("/* c */", "/* d */", 1)
        self.base({"ops/big.ts": before})
        self.put({"ops/big.ts": after})
        began = time.time()
        got = self.files(self.check())
        self.assertEqual(got["ops/big.ts"][0], "text")
        self.assertLess(time.time() - began, 12)

    def test_data_script_shell_comment_edits_stay_data_script(self):   # FIX ORDER 4: no shortcut for shell
        self.repo_conf("data_scripts=ops/**\n" + CONF_JS)
        cases = [("ops/s1.sh", "f() {\n    # note\n    run\n}\n", "f() {\n    run\n}\n"),
                 ("ops/s2.sh", "# a\nrun\n", "# b\nrun\n"),
                 ("ops/s3.bash", "# a\nrun\n", "# b\nrun\n"),
                 ("ops/s4.sh", "x=$[ 1 +\n  2 ]\n", "x=$[ 1 +\n  # c\n  2 ]\n"),
                 ("ops/s5.sh", "a[1+\n  1]=5\n", "a[1+\n  # c\n  1]=5\n")]
        got = self.kinds_of(cases)
        for path, _, _ in cases:
            with self.subTest(path):
                self.assertEqual(got[path][0], "data-script", got[path])

    def test_data_script_trailing_comment_removed_stays_data_script(self):
        self.repo_conf("data_scripts=ops/**\n" + CONF_JS)
        got = self.kinds_of([("ops/t1.ts", "run(1); // a\n", "run(1);\n")])
        self.assertEqual(got["ops/t1.ts"][0], "data-script")

    def test_data_script_blank_line_between_statements_is_text(self):
        self.repo_conf("data_scripts=ops/**\n" + CONF_JS)
        got = self.kinds_of([("ops/g.ts", "a();\nb();\n", "a();\n\nb();\n")])
        self.assertEqual(got["ops/g.ts"][0], "text")

    def test_data_script_exec_bit_change_stays_data_script(self):
        self.base({"ops/h.sh": "# a\nrun\n"}, conf="data_scripts=ops/**\n" + CONF_JS)
        self.put({"ops/h.sh": "# b\nrun\n"})
        os.chmod(os.path.join(self.repo.dir, "ops/h.sh"), 0o755)
        self.assertEqual(self.files(self.check())["ops/h.sh"][0], "data-script")

    def test_data_script_the_lexer_is_unsure_of_stays_data_script(self):
        self.base({"ops/i.ts": "// a\nrun(`x\n"}, conf="data_scripts=ops/**\n" + CONF_JS)
        self.put({"ops/i.ts": "// b\nrun(`x\n"})
        self.assertEqual(self.files(self.check())["ops/i.ts"][0], "data-script")

    def test_core_path_mark(self):
        k, _ = self.kind({"src/auth/login.py": "x = 1\n"}, {"src/auth/login.py": "x = 2\n"}, "src/auth/login.py",
                         conf="core_paths=src/auth/**\n")
        self.assertEqual(k, "code+core")

    def test_old_level_paths_still_read_as_core(self):
        k, _ = self.kind({"money/calc.py": "x = 1\n"}, {"money/calc.py": "x = 2\n"}, "money/calc.py",
                         conf="level3_paths=money/\n")
        self.assertEqual(k, "code+core")


class TestTriggers(BlocksCase):

    def test_build_on_code_and_style_only(self):
        for files, build in ((({"src/a.js": "x()\n"}, {"src/a.js": "y()\n"}), True),
                             (({"src/a.css": "a{}\n"}, {"src/a.css": "b{}\n"}), True),
                             (({"docs/a.md": "x\n"}, {"docs/a.md": "y\n"}), False),
                             # section 44 F10: a string literal in a code file is code, so it is built
                             (({"src/a.js": 'f("Hello")\n'}, {"src/a.js": 'f("Hello you")\n'}), True),
                             (({"img/a.png": b"\x89PNG1"}, {"img/a.png": b"\x89PNG2"}), False)):
            with self.subTest(files=files[1]):
                TestKinds.tearDown_repo(self)
                r = self.run_case(*files)
                self.assertEqual("BUILD" in self.blocks(r), build, r.stdout)

    def test_build_line_names_the_files_and_the_command(self):
        r = self.run_case({"src/a.js": "x()\n"}, {"src/a.js": "y()\n"}, conf=CONF_JS)
        self.assertEqual(self.detail(r, "BUILD"), "src/a.js | run: npm run lint && npx tsc --noEmit")

    def test_build_line_without_a_build_cmd(self):
        r = self.run_case({"src/a.js": "x()\n"}, {"src/a.js": "y()\n"})
        self.assertIn("no build_cmd in agent_repo.conf", self.detail(r, "BUILD"))

    def test_guard_on_code_text_or_rule_when_listed(self):
        r = self.run_case({"docs/a.md": "x\n", "tests/tree.test.js": "walk()\n"}, {"docs/a.md": "y\n"}, conf=CONF_JS)
        self.assertIn("GUARD TESTS", self.blocks(r))
        self.assertEqual(self.detail(r, "GUARD TESTS"),
                         "tests/tree.test.js | run: npx jest --maxWorkers=2 tests/tree.test.js")

    def test_guard_none_listed_is_said_and_not_triggered(self):
        r = self.run_case({"src/a.js": "x()\n"}, {"src/a.js": "y()\n"})
        self.assertNotIn("GUARD TESTS", self.blocks(r))
        self.assertIn("GUARD TESTS: none listed in agent_repo.conf (init writes them)", r.stdout.splitlines())

    def test_an_asset_alone_runs_only_the_diff_scan(self):
        r = self.run_case({"img/a.png": b"\x89PNG1"}, {"img/a.png": b"\x89PNG2"}, conf=CONF_JS)
        self.assertEqual(self.blocks(r), ["PR REVIEW", "DIFF SCAN"])

    def test_ci_config_is_every_module_and_owner_sign(self):
        r = self.run_case({".github/workflows/ci.yml": "a: 1\n"}, {".github/workflows/ci.yml": "a: 2\n"}, conf=CONF_JS)
        got = self.blocks(r)
        self.assertIn("MODULE TESTS", got)
        self.assertIn("OWNER SIGN", got)
        self.assertEqual(self.detail(r, "MODULE TESTS"),
                         "every module (.github/workflows/ci.yml) | run: npx jest --maxWorkers=2")

    def test_every_module_runs_each_group_when_the_repo_has_groups(self):
        conf = CONF_JS + "group.src/a=npm run test:a\ngroup.src/b=npm run test:b\n"
        r = self.run_case({"yarn.lock": "a\n"}, {"yarn.lock": "b\n"}, conf=conf)
        self.assertEqual(self.detail(r, "MODULE TESTS"),
                         "every module (yarn.lock) | run: npm run test:a ; npm run test:b")
        self.assertIn("MODULE TESTS (yarn.lock)", self.detail(r, "OWNER SIGN"))

    def test_core_review(self):
        r = self.run_case({"src/auth/login.py": "x = 1\n"}, {"src/auth/login.py": "x = 2\n"},
                          conf="core_paths=src/auth/**\n")
        self.assertIn("CORE REVIEW", self.blocks(r))
        self.assertEqual(self.detail(r, "CORE REVIEW"), "src/auth/login.py")
        self.assertNotIn("OWNER SIGN", self.blocks(r))


class TestSecurityContract(BlocksCase):
    """phase-a-design-lane example 4: api_paths plans SECURITY; api_paths and ui_paths in one diff also plan
    CONTRACT CHECK; empty facts plan neither."""

    CONF = "api_paths=apps/api/**\nui_paths=apps/web/**\n"
    API = ({"apps/api/users.ts": "a()\n"}, {"apps/api/users.ts": "b()\n"})
    WEB = ({"apps/web/page.ts": "a()\n"}, {"apps/web/page.ts": "b()\n"})

    def case(self, *parts, conf=None):
        before, after = {}, {}
        for b, a in parts:
            before.update(b)
            after.update(a)
        return self.run_case(before, after, conf=self.CONF if conf is None else conf)

    def test_api_only_plans_security_not_contract_check(self):
        got = self.blocks(self.case(self.API))
        self.assertIn("SECURITY", got)
        self.assertNotIn("CONTRACT CHECK", got)

    def test_api_and_ui_plan_both(self):
        r = self.case(self.API, self.WEB)
        got = self.blocks(r)
        self.assertIn("SECURITY", got)
        self.assertIn("CONTRACT CHECK", got)
        self.assertEqual(self.detail(r, "SECURITY"), "apps/api/users.ts")
        self.assertEqual(self.detail(r, "CONTRACT CHECK"), "apps/api/users.ts, apps/web/page.ts")

    def test_ui_only_plans_neither(self):
        got = self.blocks(self.case(self.WEB))
        self.assertNotIn("SECURITY", got)
        self.assertNotIn("CONTRACT CHECK", got)

    def test_empty_or_missing_facts_plan_neither(self):
        for conf in ("", "api_paths=\nui_paths=\n"):
            with self.subTest(conf=conf):
                TestKinds.tearDown_repo(self)
                got = self.blocks(self.case(self.API, self.WEB, conf=conf or "x=1\n"))
                self.assertNotIn("SECURITY", got)
                self.assertNotIn("CONTRACT CHECK", got)

    def test_ui_paths_alone_in_the_facts_plan_neither(self):
        got = self.blocks(self.case(self.API, self.WEB, conf="ui_paths=apps/web/**\n"))
        self.assertNotIn("SECURITY", got)
        self.assertNotIn("CONTRACT CHECK", got)

    # ---- child-contract-check: contract_paths names the surface shared with a parent or child repo
    def twin(self, conf_here, conf_other):
        """A counterpart folder with its own agent_repo.conf; {OTHER} in conf_here is its path, {HERE} in conf_other ours."""
        other = tempfile.mkdtemp(prefix="twin_")
        self.addCleanup(subprocess.run, ["rm", "-rf", other])
        here = os.path.realpath(self.repo.dir)
        other = os.path.realpath(other)
        with open(os.path.join(other, "agent_repo.conf"), "w") as fh:
            fh.write(conf_other.replace("{HERE}", here))
        return other, conf_here.replace("{OTHER}", other)

    CHILD_FILE = ({"src/fix_job.ts": "a()\n"}, {"src/fix_job.ts": "b()\n"})
    OTHER_FILE = ({"src/misc.ts": "a()\n"}, {"src/misc.ts": "b()\n"})

    def test_contract_path_plans_contract_check_and_prints_the_child(self):
        other, conf = self.twin("contract_paths=src/fix_*.ts\nchild_repos=mig:{OTHER}\n",
                                "parent_repo={HERE}\ncontract_paths=server/result/**,server/job.ts\n")
        r = self.case(self.CHILD_FILE, conf=conf)
        self.assertIn("CONTRACT CHECK", self.blocks(r))
        self.assertEqual(self.detail(r, "CONTRACT CHECK"), "src/fix_job.ts")
        self.assertNotIn("SECURITY", self.blocks(r))
        self.assertIn("  counterpart child mig %s: contract_paths server/result/**,server/job.ts" % other, r.stdout)

    def test_contract_path_prints_the_parent_on_the_child_side(self):
        other, conf = self.twin("contract_paths=src/fix_*.ts\nparent_repo={OTHER}\n",
                                "child_repos=mig:{HERE}\ncontract_paths=apps/api/job/**\n")
        r = self.case(self.CHILD_FILE, conf=conf)
        self.assertIn("CONTRACT CHECK", self.blocks(r))
        self.assertIn("  counterpart parent %s: contract_paths apps/api/job/**" % other, r.stdout)

    def test_diff_outside_the_contract_paths_plans_nothing(self):
        other, conf = self.twin("contract_paths=src/fix_*.ts\nchild_repos=mig:{OTHER}\n",
                                "parent_repo={HERE}\ncontract_paths=server/**\n")
        r = self.case(self.OTHER_FILE, conf=conf)
        self.assertNotIn("CONTRACT CHECK", self.blocks(r))
        self.assertNotIn("counterpart", r.stdout)

    def test_no_contract_fact_keeps_the_old_trigger_and_prints_no_counterpart(self):
        r = self.case(self.CHILD_FILE)
        self.assertNotIn("CONTRACT CHECK", self.blocks(r))
        TestKinds.tearDown_repo(self)
        r2 = self.case(self.API, self.WEB)
        self.assertIn("CONTRACT CHECK", self.blocks(r2))
        self.assertNotIn("counterpart", r2.stdout)

    def test_contract_path_without_a_counterpart_says_so(self):
        r = self.case(self.CHILD_FILE, conf="contract_paths=src/fix_*.ts\n")
        self.assertIn("CONTRACT CHECK", self.blocks(r))
        self.assertIn("  counterpart: none assigned", r.stdout)

    def test_the_blocks_are_tool_blocks_in_table_order_and_listed_when_not_triggered(self):
        r = self.case(self.WEB)
        self.assertIn("SECURITY", self.not_triggered(r))
        self.assertIn("CONTRACT CHECK", self.not_triggered(r))
        names = self.blocks(self.case(self.API, self.WEB))
        self.assertLess(names.index("CORE REVIEW") if "CORE REVIEW" in names else -1, names.index("SECURITY"))

    def test_the_planned_names_come_from_the_block_table(self):
        import agent_blocks
        self.assertEqual(agent_blocks.NAMES.index("SECURITY") + 1, agent_blocks.NAMES.index("CONTRACT CHECK"))
        self.assertIn("SECURITY", agent_blocks.TOOL_NAMES)
        self.assertIn("CONTRACT CHECK", agent_blocks.TOOL_NAMES)


class TestTextOnly(BlocksCase):
    """text-only-no-reviewer: an API change of user text only plans neither SECURITY nor CONTRACT CHECK (rows Y and N
    of the edge table). Any doubt: planned as before."""

    CONF = ("api_paths=apps/api/**\nui_paths=apps/web/**\ncore_paths=apps/api/auth/\n"
            "contract_paths=apps/api/shared/**,pkg/shared/**\ndata_scripts=apps/api/fix/**\n")
    A = "Order page: pick the other shelf"
    B = "Order page: pick the shelf the box went to, if there is one"
    SRC = "export const x = [\n  { n: 1, name: 'Box', action: '%s', kinds: ['K_ONE'] },\n];\n"
    API = "apps/api/issues.ts"

    def pairs(self, old, new, ext=".ts"):
        return level_module().text_changes(old, new, ext)

    @staticmethod
    def obj(value, key="title", q="'"):
        return "const a = { n: 1, %s: %s%s%s };\n" % (key, q, value, q)

    # ---- straight on the two sources
    def test_user_text_is_told(self):
        a, b = self.A, self.B
        two = "const a = [{ title: '%s' }, { hint: '%s' }];\n"
        quoted = "Don't close the box before the count"
        for name, old, new, want in (
                ("Y1 base case", self.SRC % a, self.SRC % b, [(a, b)]),
                ("Y3 two texts in one file", two % (a, "Press the key to go on"), two % (b, "Press the key to stop here"),
                 [(a, b), ("Press the key to go on", "Press the key to stop here")]),
                ("Y4 double quotes and an apostrophe", self.obj(a, q='"'), self.obj(quoted, q='"'), [(a, quoted)]),
                ("Y5 title, last property", self.obj(a), self.obj(b), [(a, b)])):
            with self.subTest(name):
                self.assertEqual(self.pairs(old, new), want)

    def test_everything_else_is_not_text_only(self):
        a, b, obj = self.A, self.B, self.obj
        both = lambda fmt: (fmt % a, fmt % b)
        value = lambda old, new, key="title": (obj(old, key), obj(new, key))
        rows = [
            ("N1 a version", value("4.1.80", "4.1.81")),
            ("N2 a number", ("const a = { n: 1 };\n", "const a = { n: 2 };\n")),
            ("N3 text and code", (obj(a) + "f(1);\n", obj(b) + "f(2);\n")),
            ("N13 the old text a second time", (obj(a) + obj(a, "hint"), obj(b) + obj(a, "hint"))),
            ("the new text already elsewhere in the file", (obj(a) + obj(b, "hint"), obj(b) + obj(b, "hint"))),
            ("the old text escaped elsewhere in the file",
             (obj("Press the \"Send\" key to go") + 'f("Press the \\"Send\\" key to go");\n',
              obj(b) + 'f("Press the \\"Send\\" key to go");\n')),
            ("N14 name", value(a, b, "name")),
            ("N15 message", value(a, b, "message")),
            ("N16 an exception argument", both("throw new Bad('%s');\n")),
            ("N17 compared", both("if (x === '%s') f();\n")),
            ("N18 case", both("switch (x) { case '%s': f(); }\n")),
            ("N19 an enum word", value("in_progress", "is_done")),
            ("N20 two words", value("Old box", "New box")),
            ("N21 three words", value("Pick old box", "Pick new box")),
            ("N22 a lower case start", value("pick the other shelf now", "pick the new shelf now")),
            ("N23 braces", value("Hello {name} your box is here", "Hello you your box is here")),
            ("N24 percent", value("Box %s is on the shelf", "The box is on the shelf")),
            ("N25 brackets", value("Box [name] is on the shelf", "The box is on the shelf")),
            ("N26 colon name", value("Box :name is on the shelf", "The box is on the shelf")),
            ("N27 a tag", value(a, "Pick the <b>other</b> shelf of the two")),
            ("N28 a url", value(a, "Read it at https://example.com/a before you go")),
            ("N29 a domain", value(a, "Read it at example.com before you go")),
            ("N30 SQL", value("Select id from the users", "Select name from the users")),
            ("N31 a date format", value("DD MMM YYYY HH:mm", "DD MMM YY HH:mm", "format")),
            ("N32 CSS classes", value("flex items-center gap-2 mt-4 px-2", "flex items-start gap-2 mt-4 px-2")),
            ("N33 backticks", both("const a = { title: `%s` };\n")),
            ("N34 a template value", ("const a = { title: `Box ${n} is on the shelf` };\n",
                                      "const a = { title: `The box ${n} is on the shelf` };\n")),
            ("N35 concatenation", both("const a = { title: '%s' + more };\n")),
            ("N36 a method on the literal", both("const a = { title: '%s'.length };\n")),
            ("N37 a two line template", both("const a = { title: `%s\nmore` };\n")),
            ("N38 an escape", value(a, "Pick the box\\nfrom the other shelf")),
            ("N39 a comment only", both("// %s\nf();\n")),
            ("N40 text and a comment", (obj(a) + "// one\n", obj(b) + "// two\n")),
            ("N41 the word prompt", (obj(a) + "ask(prompt);\n", obj(b) + "ask(prompt);\n")),
            ("the word prompt only in the old text", value("Answer the prompt on the screen", b)),
            ("N48 a quoted key", both("const a = { 'title': '%s' };\n")),
            ("N49 the lexer is unsure", both("const a = { title: '%s' };\nconst b = 'open\n")),
            ("N50 re-wrapped", (obj(a), "const a = {\n  n: 1,\n  title: '%s',\n};\n" % b)),
            ("N51 a log call", both("log.warn('%s');\n")),
            ("N52 a translate call", both("const a = { title: t('%s') };\n")),
            ("N53 a type union", both("type T = { title: '%s' | 'x' };\n")),
            ("N54 a bidi control character", value(a, "Pick the other \u202eshelf of the two")),
            ("N55 empty", value(a, "")),
            ("N61 as const", both("const a = { title: '%s' as const, n: 1 };\n")),
            ("N62 one good and one bad", (obj(a) + obj(a.upper(), "name"), obj(b) + obj(b, "name"))),
        ]
        for name, (old, new) in rows:
            with self.subTest(name):
                self.assertNotEqual(old, new)
                self.assertEqual(self.pairs(old, new), [])

    def test_other_languages_are_not_read(self):
        for name, ext, fmt in (("N43 JSX text", ".tsx", "export const H = () => <h1>%s</h1>;\n"),
                               ("N44 locale JSON", ".json", '{"title": "%s"}\n'),
                               ("N45 Python", ".py", 'a = {"title": "%s"}\n'),
                               ("N46 Dart", ".dart", "final a = {title: '%s'};\n"),
                               ("N47 SQL file", ".sql", "SELECT '%s';\n")):
            with self.subTest(name):
                self.assertEqual(self.pairs(fmt % self.A, fmt % self.B, ext), [])

    def test_a_file_that_talks_to_the_database_is_never_text_only(self):
        a, b = self.A, self.B
        owner, member = "Owner of the whole company", "Member of the whole company"
        upsert = ("export const f = (db, tenantId) => db.customer.upsert({\n  where: { tenantId, label: '%s' },\n"
                  "  create: { tenantId, label: '%s' },\n  update: {},\n});\n")
        for name, old, new in (
                ("a where filter", "db.role.findFirst({ where: { tenantId, title: '%s' } });\n" % owner,
                 "db.role.findFirst({ where: { tenantId, title: '%s' } });\n" % member),
                ("upsert, both copies", upsert % (a, a), upsert % (b, b)),
                ("a flat count", "await db.count({ label: '%s' });\n" % a, "await db.count({ label: '%s' });\n" % b),
                ("a stored value", "db.page.create({ data: { title: '%s' } });\n" % a,
                 "db.page.create({ data: { title: '%s' } });\n" % b),
                ("a where key alone", "const q = { where : { title: '%s' } };\n" % a,
                 "const q = { where : { title: '%s' } };\n" % b)):
            with self.subTest(name):
                self.assertEqual(self.pairs(old, new), [])

    def test_every_spelling_of_a_database_call_counts(self):
        src = "%s\nconst a = { title: '%s' };\n"
        for name, call in (("type arguments", "db.query<Row>(sql);"),
                           ("nested type arguments", "repo.find<Array<Row>>(q);"),
                           ("type arguments not read simply", "repo.find<{ a: (x) => void }>(q);"),
                           ("an optional object", "repo?.find(q);"),
                           ("an optional call", "repo.find?.(q);"),
                           ("a line break before the bracket", "repo.find\n  (q);"),
                           ("a line break before the name", "repo.\n  find(q);"),
                           ("a shorthand where", "run({ where });"),
                           ("a shorthand where first", "run({ where, take: 1 });"),
                           ("a shorthand where last", "run({ take: 1, where });")):
            with self.subTest(name):
                self.assertEqual(self.pairs(src % (call, self.A), src % (call, self.B)), [])

    def test_a_literal_in_the_arguments_of_a_call_is_never_text_only(self):
        obj = "{ label: '%s' }"
        for name, fmt in (("a where call", "qb.where(%s);" % obj),
                          ("a helper", "byLabel(%s);" % obj),
                          ("new", "const r = new Row(%s);" % obj),
                          ("a frozen list", "const L = Object.freeze([%s]);" % obj),
                          ("an arrow body in a call", "run(() => { return %s; });" % obj),
                          ("a generic call", "make<Row>(%s);" % obj),
                          ("an optional call", "go?.(%s);" % obj),
                          ("a bracket call", "db['count'](%s);" % obj),
                          ("a tagged template", "tag`a ${%s} b`;" % obj),
                          ("a decorator that is no API doc", "@Can(%s)\nclass X {}" % obj),
                          ("an API doc decorator inside a call", "wrap(@ApiOperation(%s) class {});" % obj),
                          ("a bracket in a regex", "f(/\\)/, %s);" % obj),
                          ("a bracket in a regex class", "f(/[)]/, %s);" % obj),
                          ("unbalanced brackets", "const a = [%s;" % obj)):
            with self.subTest(name):
                self.assertEqual(self.pairs((fmt + "\n") % self.A, (fmt + "\n") % self.B), [])

    def test_a_literal_outside_any_call_is_light(self):
        for name, fmt in (("an API doc decorator", "class X {\n  @ApiOperation({ summary: '%s' })\n  f() {}\n}\n"),
                          ("a constants object after a finished call", "boot(svc, (x) => [x]);\nconst a = { label: '%s' };\n"),
                          ("after a template", "const u = `a ${b(c)} d`;\nconst a = { label: '%s' };\n")):
            with self.subTest(name):
                self.assertEqual(self.pairs(fmt % self.A, fmt % self.B), [(self.A, self.B)])

    def test_a_database_word_in_a_comment_or_a_string_does_not_count(self):
        src = "// where: db.count( the box\nf('where: db.create(');\nconst a = { title: '%s' };\n"
        self.assertEqual(self.pairs(src % self.A, src % self.B), [(self.A, self.B)])

    def test_a_failed_search_keeps_the_plan(self):
        mod = level_module()
        self.base({self.API: self.SRC % self.A}, self.CONF)
        self.put({self.API: self.SRC % self.B})
        repo = mock.Mock(top=self.repo.dir, mb=self.git("rev-parse", "base"))
        real = mod.git

        def told(grep):
            def fake(top, *args, **kw):
                if args[0] != "grep":
                    return real(top, *args, **kw)
                if isinstance(grep, Exception):
                    raise grep
                return subprocess.CompletedProcess(args, grep[0], b"", grep[1])
            with mock.patch.object(mod, "git", fake):
                return mod.text_only(repo, self.API, "M", "code")

        self.assertEqual(told((1, b"")), [(self.A, self.B)])
        for name, grep in (("an error code", (128, b"")), ("a file it could not read", (1, b"error: 'a': denied\n")),
                           ("too long to run", OSError(7, "Argument list too long"))):
            with self.subTest(name):
                self.assertEqual(told(grep), [])

    # ---- the files of a repo: the plan
    def plan(self, base=None, after=None, path=None, do=None):
        """The plan of the base case (API file, text A to B) plus `base` files and `after` changes."""
        path = path or self.API
        TestKinds.tearDown_repo(self)
        files = {path: self.SRC % self.A}
        files.update(base or {})
        self.base(files, self.CONF)
        changes = {path: self.SRC % self.B}
        changes.update(after or {})
        self.put(changes)
        if do:
            do(os.path.join(self.repo.dir, path))
        return self.check()

    def light(self, r):
        got = self.blocks(r)
        self.assertNotIn("SECURITY", got, r.stdout)
        self.assertNotIn("CONTRACT CHECK", got, r.stdout)
        self.assertIn("\nTEXT ONLY: ", r.stdout)

    def planned(self, r, contract=False):
        got = self.blocks(r)
        self.assertIn("SECURITY", got, r.stdout)
        self.assertEqual("CONTRACT CHECK" in got, contract, r.stdout)
        self.assertNotIn("TEXT ONLY", r.stdout)

    def test_the_plan_of_a_text_change_prints_the_texts(self):
        r = self.plan()
        self.light(r)
        self.assertIn("\nTEXT ONLY: %s: SECURITY not planned for user text; PR REVIEW reads it:\n"
                      "  - %s\n  + %s\n" % (self.API, self.A, self.B), r.stdout)
        got = self.blocks(r)
        for block in ("PR REVIEW", "DIFF SCAN", "BUILD"):
            self.assertIn(block, got)

    def test_the_note_names_only_the_blocks_it_dropped(self):
        note = "\nTEXT ONLY: %s: %%s not planned for user text;" % self.API
        code = ("f(1);\n", "f(2);\n")
        for name, path, dropped, stays in (
                ("a UI change too", "apps/web/page.ts", "SECURITY and CONTRACT CHECK", None),
                ("a contract file too", "pkg/shared/t.ts", "SECURITY", "CONTRACT CHECK"),
                ("a contract spec of the API", "apps/api/shared/t.spec.ts", "SECURITY", "CONTRACT CHECK"),
                ("a core file too", "apps/api/auth/t.spec.ts", "SECURITY", "CORE REVIEW")):
            with self.subTest(name):
                r = self.plan({path: code[0]}, {path: code[1]})
                self.assertIn(note % dropped, r.stdout)
                if stays:
                    self.assertIn(stays, self.blocks(r))

    def test_light_with_what_comes_with_a_text_change(self):
        spec = "expect('%s');\n"
        version = "export const VERSION = '%s';\n"
        ui_test = "apps/web/page.test.ts"
        for name, base, after in (
                ("Y2 its spec, a changelog, a document",
                 {"apps/api/issues.spec.ts": spec % self.A},
                 {"apps/api/issues.spec.ts": spec % self.B, "changelog/a.md": "one\n", "docs/n.md": "two\n"}),
                ("Y6 a UI version constant", {"apps/web/version.ts": version % "1.0.0"},
                 {"apps/web/version.ts": version % "1.0.1"}),
                ("Y7 UI code", {"apps/web/version.ts": "f(1);\n"}, {"apps/web/version.ts": "f(2);\n"}),
                ("Y8 the old text in a UI test, changed with it", {ui_test: spec % self.A}, {ui_test: spec % self.B}),
                ("Y9 the old text in a document", {"docs/n.md": "%s\n" % self.A}, {})):
            with self.subTest(name):
                self.light(self.plan(base, after))

    def test_the_same_text_in_another_file_keeps_the_plan(self):
        compare = "if (a === '%s') f();\n"
        web = "apps/web/page.ts"
        low = "if (a.toLowerCase() === '%s') f();\n" % self.A.lower()
        for name, base, after, contract in (
                ("N10 a UI compare the diff does not touch", {web: compare % self.A}, {}, False),
                ("N11 the diff adds a compare of the new text", {web: "f();\n"}, {web: compare % self.B}, True),
                ("N12 in lower case", {web: low}, {}, False),
                ("N63 the diff removes a compare of the old text", {web: compare % self.A}, {web: "f();\n"}, True),
                ("an untracked file holds the new text", {}, {"tools/new.sh": "grep '%s' log\n" % self.B}, False),
                ("escaped in a UI file", {web: "f('Don\\'t close the box before the count');\n",
                                          self.API: 'const a = { title: "%s" };\n' % self.A},
                 {self.API: 'const a = { title: "Don\'t close the box before the count" };\n'}, False)):
            with self.subTest(name):
                self.planned(self.plan(base, after), contract)

    def test_another_api_change_keeps_the_plan(self):
        r = self.plan({"apps/api/users.ts": "a()\n"}, {"apps/api/users.ts": "b()\n"})
        self.planned(r)
        self.assertEqual(self.detail(r, "SECURITY"), "%s, apps/api/users.ts" % self.API)        # N4
        for name, rel in (("N56 blood-test.ts", "apps/api/blood-test.ts"), ("N64 LabTest.ts", "apps/api/LabTest.ts"),
                          ("N65 test/run.ts", "apps/api/test/run.ts"), ("N57 a README", "apps/api/README.md")):
            with self.subTest(name):
                self.planned(self.plan({rel: "a()\n"}, {rel: "b()\n"}))
        with self.subTest("N8 only a spec of the API"):
            spec = {"apps/api/issues.spec.ts": "a()\n"}
            self.planned(self.run_case_fresh(spec, {"apps/api/issues.spec.ts": "b()\n"}))

    def run_case_fresh(self, before, after):
        TestKinds.tearDown_repo(self)
        return self.run_case(before, after, conf=self.CONF)

    def test_files_that_are_never_text_only(self):
        for name, path, block in (("N5 core", "apps/api/auth/a.ts", "CORE REVIEW"),
                                  ("N7 data script", "apps/api/fix/a.ts", "DATA CHECK"),
                                  ("N42 a seed file", "apps/api/coa-seed.ts", None),
                                  ("a prompt folder", "apps/api/prompts/a.ts", None)):
            with self.subTest(name):
                r = self.plan(path=path)
                self.planned(r)
                if block:
                    self.assertIn(block, self.blocks(r))
        with self.subTest("N6 a contract path"):
            self.planned(self.plan(path="apps/api/shared/a.ts"), contract=True)
        with self.subTest("N9 a new file"):
            self.planned(self.run_case_fresh({}, {self.API: self.SRC % self.B}))

    def test_a_mode_link_or_name_change_keeps_the_plan(self):
        def link(full):
            os.rename(full, full + ".real.ts")
            os.symlink(os.path.basename(full) + ".real.ts", full)

        with self.subTest("N58 exec bit"):
            self.planned(self.plan(do=lambda full: os.chmod(full, 0o755)))
        with self.subTest("N59 became a link"):
            self.planned(self.plan(do=link))
        with self.subTest("N60 renamed"):
            self.planned(self.plan(do=lambda full: os.rename(full, full[:-3] + "2.ts")))


class TestBudget(BlocksCase):
    """Kick-off answer 6: a measured BUILD or GUARD TESTS over the 60 s budget is heavy:
    not a task block, it runs in the nightly or pre-release net; unmeasured runs per task."""

    FILES = ({"src/a.js": "x()\n", "tests/tree.test.js": "walk()\n"}, {"src/a.js": "y()\n"})

    def test_budget_is_a_fixed_constant_of_60_seconds(self):
        sys.path.insert(0, BIN)
        import agent_conf
        self.assertEqual(agent_conf.CONSTANTS["check_budget_s"], 60)

    def test_under_the_budget_runs_per_task(self):
        r = self.run_case(*self.FILES, conf=CONF_JS + "build_seconds=59\nguard_seconds=60\n")
        self.assertIn("BUILD", self.blocks(r))
        self.assertIn("GUARD TESTS", self.blocks(r))

    def test_a_heavy_build_goes_to_the_net(self):
        r = self.run_case(*self.FILES, conf=CONF_JS + "build_seconds=95\n")
        self.assertNotIn("BUILD", self.blocks(r))
        self.assertIn("NET: BUILD (heavy, 95 s over the 60 s budget): nightly or pre-release, "
                      "queued like a heavy test", r.stdout.splitlines())
        self.assertNotIn("BUILD", self.not_triggered(r))

    def test_a_heavy_guard_set_goes_to_the_net(self):
        r = self.run_case(*self.FILES, conf=CONF_JS + "guard_seconds=300\n")
        self.assertNotIn("GUARD TESTS", self.blocks(r))
        self.assertIn("NET: GUARD TESTS (heavy, 300 s over the 60 s budget): nightly or pre-release",
                      r.stdout.splitlines())

    def test_unmeasured_runs_per_task(self):
        r = self.run_case(*self.FILES, conf=CONF_JS)
        self.assertIn("BUILD", self.blocks(r))
        self.assertIn("GUARD TESTS", self.blocks(r))

    def test_json_names_the_net(self):
        r = self.run_case(*self.FILES, conf=CONF_JS + "build_seconds=95\n", extra=("--json",))
        self.assertEqual(json.loads(r.stdout)["net"], ["BUILD"])


class TestLightOnly(BlocksCase):
    """Owner principle (sections 19 and 21): a task runs only LIGHT related and module tests (measured); a heavy one
    goes to the release run or the nightly and never blocks a merge. Unmeasured: runs per task."""

    def weights(self, data):
        gd = subprocess.run(["git", "-C", self.repo.dir, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True, check=True).stdout.strip()
        with open(os.path.join(gd, "agent_test_weights.json"), "w") as fh:
            json.dump(data, fh)

    def test_the_pr_review_line(self):
        r = self.run_case({"src/a.js": "x()\n"}, {"src/a.js": "y()\n"})
        self.assertEqual(self.blocks(r)[0], "PR REVIEW")
        self.assertEqual(self.detail(r, "PR REVIEW"),
                         "an agent that did not build it reads the diff against the approved requirement")

    def test_heavy_related_tests_go_to_the_net(self):
        self.weights({"related": "300 s 2048 MB"})
        r = self.run_case({"src/a.js": "x()\n", "tests/a.test.js": "require('../src/a')\n"},
                          {"src/a.js": "y()\n"}, conf=CONF_JS + "related_scope=wide\n")  # fix-round-tests: the stored weight is a wide-mode fact
        self.assertNotIn("RELATED TESTS", self.blocks(r))
        self.assertIn("NET: RELATED TESTS (heavy, 300 s, 2048 MB): the release run or the nightly",
                      r.stdout.splitlines())

    def test_light_related_tests_run_per_task(self):
        self.weights({"related": "20 s 300 MB"})
        r = self.run_case({"src/a.js": "x()\n", "tests/a.test.js": "require('../src/a')\n"},
                          {"src/a.js": "y()\n"}, conf=CONF_JS)
        self.assertIn("RELATED TESTS", self.blocks(r))

    def test_a_heavy_module_group_goes_to_the_net_and_the_sign_stays(self):
        self.weights({"full": "900 s 3000 MB"})
        r = self.run_case({"yarn.lock": "a\n"}, {"yarn.lock": "b\n"}, conf=CONF_JS)
        self.assertNotIn("MODULE TESTS", self.blocks(r))
        self.assertIn("OWNER SIGN", self.blocks(r))
        self.assertIn("NET: MODULE TESTS (heavy, 900 s, 3000 MB): the release run or the nightly",
                      r.stdout.splitlines())

    def test_the_verify_box_is_a_constant(self):
        sys.path.insert(0, BIN)
        import agent_conf
        self.assertEqual(agent_conf.CONSTANTS["verify_box_min"], 15)


class TestRelated(BlocksCase):

    def test_tests_that_import_or_name_the_file(self):
        r = self.run_case({"src/orders.js": "x()\n",
                           "tests/orders.test.js": "const o = require('../src/orders')\n",
                           "tests/users.test.js": "const u = require('../src/users')\n"},
                          {"src/orders.js": "y()\n"}, conf=CONF_JS)
        self.assertEqual(self.detail(r, "RELATED TESTS"),
                         "tests/orders.test.js | run: npx jest --maxWorkers=2 tests/orders.test.js")

    def test_a_changed_test_file_is_related_to_itself(self):
        r = self.run_case({"tests/a.test.js": "it('a')\n"}, {"tests/a.test.js": "it('a', f)\n"}, conf=CONF_JS)
        self.assertTrue(self.detail(r, "RELATED TESTS").startswith("tests/a.test.js | run: "))

    def test_modules_slot_for_unittest(self):
        r = self.run_case({"bin/tool.py": "x = 1\n", "tests/test_tool.py": "import tool\n"},
                          {"bin/tool.py": "x = 2\n"}, conf="related_cmd=python3 -m unittest {modules}\n")
        self.assertEqual(self.detail(r, "RELATED TESTS"),
                         "tests/test_tool.py | run: python3 -m unittest tests.test_tool")

    def test_none_found(self):
        r = self.run_case({"src/lonely.js": "x()\n"}, {"src/lonely.js": "y()\n"}, conf=CONF_JS)
        self.assertEqual(self.detail(r, "RELATED TESTS"), "none found | run: -")

    def test_a_short_stem_is_not_a_name(self):
        r = self.run_case({"src/ab.js": "x()\n", "tests/x.test.js": "const ab = 1\n"},
                          {"src/ab.js": "y()\n"}, conf=CONF_JS)
        self.assertEqual(self.detail(r, "RELATED TESTS"), "none found | run: -")

    # level-doc-related: a changed doc is named by its path or file name in a string, not in a comment, not by a bare word
    def _doc_case(self, tests, doc="docs/testing.md"):
        files = {doc: "a\n"}
        files.update(tests)
        return self.run_case(files, {doc: "b\n"}, conf="related_cmd=python3 -m unittest {modules}\n")

    def test_a_doc_named_only_in_a_comment_selects_no_test(self):
        r = self._doc_case({"tests/test_a.py": "# see docs/testing.md\nx = 1\n",
                            "tests/b.test.js": "// docs/testing.md\nit('b')\n"})
        self.assertEqual(self.detail(r, "RELATED TESTS"), "none found | run: -")

    def test_a_doc_named_in_a_string_selects_the_test(self):
        r = self._doc_case({"tests/test_a.py": "# note\nopen('docs/testing.md')\n",
                            "tests/test_c.py": "x = 1\n"})
        self.assertEqual(self.detail(r, "RELATED TESTS"), "tests/test_a.py | run: python3 -m unittest tests.test_a")

    def test_a_doc_is_not_named_by_its_bare_word(self):
        r = self._doc_case({"tests/test_a.py": "def test_testing():\n    x = 'testing'\n"})
        self.assertEqual(self.detail(r, "RELATED TESTS"), "none found | run: -")

    def test_a_doc_file_name_in_a_string_selects_the_test(self):
        r = self._doc_case({"tests/test_a.py": "name = \"README.md\"\n"}, doc="README.md")
        self.assertEqual(self.detail(r, "RELATED TESTS"), "tests/test_a.py | run: python3 -m unittest tests.test_a")

    def test_a_code_file_takes_a_sibling_bare_stem_but_not_a_comment_elsewhere(self):
        # related-tests-breadth: a bare word or comment plans a test only from the file's own folder
        r = self.run_case({"src/orders.js": "x()\n", "tests/a.test.js": "// orders\n", "src/b.test.js": "// orders\n"},
                          {"src/orders.js": "y()\n"}, conf=CONF_JS)
        self.assertEqual(self.detail(r, "RELATED TESTS").split(" | ")[0], "src/b.test.js")

    def test_a_rule_file_takes_the_tests_that_name_the_changed_section(self):
        before = "# P\n\nW3. TDD\n- a\n\nW4. Tests\n- run the touched tests\n\nW5. UI\n- c\n"
        after = before.replace("- run the touched tests", "- run the related tests")
        r = self.run_case({"PRINCIPLES.md": before,
                           "tests/test_w4.py": "assert 'W4' in text\n",
                           "tests/test_w5.py": "assert 'W5' in text\n"},
                          {"PRINCIPLES.md": after}, conf="related_cmd=python3 -m unittest {modules}\nrelated_scope=wide\n")  # fix-round-tests: wide mode
        self.assertEqual(self.detail(r, "RELATED TESTS"), "tests/test_w4.py | run: python3 -m unittest tests.test_w4")
        self.assertNotIn("BUILD", self.blocks(r))

    def test_a_rule_file_change_takes_the_tests_that_name_its_section(self):
        # md-slim-principles: rules/<file>.md sections are found like the core's
        before = "# Tests\nRead when: x.\n\nW3. TDD\n- a\n\nW4. Tests\n- run the touched tests\n"
        after = before.replace("- run the touched tests", "- run the related tests")
        r = self.run_case({"rules/tests.md": before,
                           "tests/test_w4.py": "assert 'W4' in text\n",
                           "tests/test_w3.py": "assert 'W3' in text\n"},
                          {"rules/tests.md": after}, conf="related_cmd=python3 -m unittest {modules}\nrelated_scope=wide\n")  # fix-round-tests: wide mode
        self.assertEqual(self.detail(r, "RELATED TESTS"), "tests/test_w4.py | run: python3 -m unittest tests.test_w4")

    # flaky-tests B12 (agent_ideas 2026-11-27): ask-test changed the task manager quiz and its RELATED TESTS did not
    # list tests/test_script_speed.py, which pins the quiz size; the pin must not depend on the test naming the script
    QUIZ_SH = ("#!/bin/bash\nSALT=x\nN=2\nQFILES=( _\n  \"PRINCIPLES.md\" \"rules/human.md\" )\n"
               "quiz_body() {\n  cat <<'QUIZ'\nQ1. One.\n  A. a\nQ2. Two.\n  A. b\nQUIZ\n}\nother() {\n  echo hi\n}\n")
    SPEED = {"tests/test_script_speed.py": "assert 'answer all 2 before any work' in out\n",
             "tests/test_other.py": "assert 1\n"}
    PYCONF = "related_cmd=python3 -m unittest {modules}\n"

    def speed_case(self, new_sh):
        files = dict(self.SPEED)
        files["bin/agent-start.sh"] = self.QUIZ_SH
        return self.run_case(files, {"bin/agent-start.sh": new_sh}, conf=self.PYCONF)

    def test_a_quiz_text_change_lists_test_script_speed(self):
        r = self.speed_case(self.QUIZ_SH.replace("Q2. Two.", "Q2. Two, changed."))
        self.assertEqual(self.detail(r, "RELATED TESTS"),
                         "tests/test_script_speed.py | run: python3 -m unittest tests.test_script_speed")

    def test_a_new_question_or_count_change_lists_test_script_speed(self):
        for new_sh in (self.QUIZ_SH.replace("N=2", "N=3"),
                       self.QUIZ_SH.replace("Q2. Two.\n  A. b\n", "Q2. Two.\n  A. b\nQ3. Three.\n  A. c\n"),
                       self.QUIZ_SH.replace('"rules/human.md" )', '"rules/human.md" "rules/files.md" )')):
            with self.subTest(new_sh=new_sh[-80:]):
                self.repo.cleanup()
                self.setUp()
                r = self.speed_case(new_sh)
                self.assertIn("tests/test_script_speed.py", self.detail(r, "RELATED TESTS"))

    def test_a_change_outside_the_quiz_does_not_list_it(self):
        r = self.speed_case(self.QUIZ_SH.replace("echo hi", "echo bye"))
        self.assertEqual(self.detail(r, "RELATED TESTS"), "none found | run: -")

    def test_style_only_change_takes_the_components_own_tests(self):
        r = self.run_case({"src/components/Button.css": ".b{color:red}\n",
                           "src/components/Button.test.jsx": "render(<Button />)\n",
                           "src/pages/Home.test.jsx": "render(<Home><Button /></Home>)\n"},
                          {"src/components/Button.css": ".b{color:blue}\n"}, conf=CONF_JS)
        self.assertTrue(self.detail(r, "RELATED TESTS").startswith("src/components/Button.test.jsx | run: "),
                        r.stdout)
        self.assertNotIn("Home.test.jsx", self.detail(r, "RELATED TESTS"))

    def test_a_text_change_takes_the_tests_that_name_the_string(self):
        r = self.run_case({"src/locales/en.json": '{"save": "Save draft"}\n',
                           "tests/labels.test.js": "expect(label).toBe('Save draft')\n",
                           "tests/other.test.js": "expect(1).toBe(1)\n"},
                          {"src/locales/en.json": '{"save": "Save as draft"}\n'}, conf=CONF_JS)
        self.assertEqual(self.files(r)["src/locales/en.json"][0], "text")
        self.assertTrue(self.detail(r, "RELATED TESTS").startswith("tests/labels.test.js | run: "), r.stdout)
        self.assertNotIn("other.test.js", self.detail(r, "RELATED TESTS"))

    def test_integration_groups_of_the_importing_modules(self):
        conf = CONF_JS + ("group.src/orders=npm run test:orders\n"
                          "group.src/users=npm run test:users\n"
                          "group.src/billing=npm run test:billing\n")
        r = self.run_case({"src/lib/validate.js": "module.exports = v\n",
                           "src/orders/form.js": "const v = require('../lib/validate')\n",
                           "src/users/form.js": "import { v } from '../lib/validate'\n",
                           "src/billing/pay.js": "pay()\n",
                           "src/lib/validate.test.js": "require('./validate')\n"},
                          {"src/lib/validate.js": "module.exports = v2\n"}, conf=conf)
        # section 15: the importing modules' groups are MODULE TESTS now, no sign for a code change
        self.assertIn("MODULE TESTS", self.blocks(r))
        self.assertEqual(self.detail(r, "MODULE TESTS"),
                         "src/orders, src/users | run: npm run test:orders ; npm run test:users")
        self.assertNotIn("OWNER SIGN", self.blocks(r))
        self.assertFalse([l for l in r.stdout.splitlines() if l.startswith("group ")], r.stdout)

    def test_no_groups_for_a_style_change(self):
        conf = CONF_JS + "group.src/pages=npm run test:pages\n"
        r = self.run_case({"src/components/Button.css": ".b{}\n",
                           "src/pages/Home.jsx": "import './../components/Button.css'\n"},
                          {"src/components/Button.css": ".c{}\n"}, conf=conf)
        self.assertNotIn("MODULE TESTS", self.blocks(r))


class TestRelatedBreadth(BlocksCase):
    """related-tests-breadth (#183): a monorepo diff plans the tests of its own package that reference the file, never the
    other apps' tests by a bare word; guards follow the changed packages; a registry file is no test config."""

    CONF = ("related_cmd=npx vitest run {tests}\n"
            "guard_tests=apps/plus/a.guard.test.ts,apps/plus-api/b.guard.test.ts,scripts/s.test.mjs\n")
    PKGS = {"package.json": '{"name": "root", "private": true}\n',
            "apps/plus/package.json": '{"name": "plus", "dependencies": {"@v4/shared": "workspace:*"}}\n',
            "apps/plus-api/package.json": '{"name": "plus-api"}\n',
            "packages/shared/package.json": '{"name": "@v4/shared"}\n',
            "apps/plus/a.guard.test.ts": "walk()\n", "apps/plus-api/b.guard.test.ts": "walk()\n",
            "scripts/s.test.mjs": "walk()\n"}

    def case(self, files, after, conf=None):
        before = dict(self.PKGS)
        before.update(files)
        return self.run_case(before, after, conf=self.CONF if conf is None else conf)

    def related(self, r):
        d = self.detail(r, "RELATED TESTS").split(" | ")[0]
        return set() if d == "none found" else set(d.split(", "))

    def guards(self, r):
        return set(self.detail(r, "GUARD TESTS").split(" | ")[0].split(", "))

    def test_a_web_change_plans_the_web_tests_that_import_it_and_no_api_spec(self):
        # the signature-order-layout case: types.ts, imported by a relative path, by an alias, mocked by an alias
        r = self.case({"apps/plus/components/dt/types.ts": "export type A = 1\n",
                       "apps/plus/components/dt/rel.test.tsx": 'import type { A } from "./types"\n',
                       "apps/plus/app/alias.test.tsx": 'import type { A } from "@/components/dt/types"\n',
                       "apps/plus/app/mock.test.tsx": 'vi.mock("@/components/dt/types", () => ({}))\n',
                       "apps/plus/app/bare.test.tsx": "// the types we use\nconst types = []\n",
                       "apps/plus-api/src/m/a.spec.ts": 'import { types } from "../types"\nconst types2 = "types"\n',
                       "apps/plus-api/src/m/b.spec.ts": "// types\nconst types = 1\n"},
                      {"apps/plus/components/dt/types.ts": "export type A = 2\n"})
        self.assertEqual(self.related(r), {"apps/plus/components/dt/rel.test.tsx", "apps/plus/app/alias.test.tsx",
                                           "apps/plus/app/mock.test.tsx"})

    def test_an_alias_import_is_the_only_link(self):
        r = self.case({"apps/plus/components/dt/signature-roles.ts": "export const R = 1\n",
                       "apps/plus/app/only-alias.test.tsx": 'vi.mock("@/components/dt/signature-roles")\n'},
                      {"apps/plus/components/dt/signature-roles.ts": "export const R = 2\n"})
        self.assertEqual(self.related(r), {"apps/plus/app/only-alias.test.tsx"})

    def test_a_locale_json_plans_its_own_package_tests_only(self):
        r = self.case({"apps/plus/locales/en/document-template.json": '{"title": "Template"}\n',
                       "apps/plus/app/t.test.tsx": 'useTranslation("document-template")\n',
                       "apps/plus/app/u.test.tsx": "const x = 1\n",
                       "apps/plus-api/src/m/a.spec.ts": "const n = 'document-template'\nit('Template')\n"},
                      {"apps/plus/locales/en/document-template.json": '{"title": "Template two"}\n'})
        self.assertEqual(self.related(r), {"apps/plus/app/t.test.tsx"})

    def test_a_plain_stem_in_prose_plans_nothing_but_an_import_or_a_sibling_does(self):
        r = self.case({"apps/plus-api/src/db2/template.ts": "export const t = 1\n",
                       "apps/plus-api/src/other/prose.spec.ts": "it('renders a template', () => {})\n",
                       "apps/plus-api/src/other/imp.spec.ts": 'import { t } from "../db2/template"\n',
                       "apps/plus-api/src/db2/sib.spec.ts": "it('uses template', () => {})\n",
                       "apps/plus/app/web.test.tsx": "it('a template', () => {})\n"},
                      {"apps/plus-api/src/db2/template.ts": "export const t = 2\n"})
        self.assertEqual(self.related(r), {"apps/plus-api/src/other/imp.spec.ts", "apps/plus-api/src/db2/sib.spec.ts"})

    def test_a_workspace_package_change_plans_the_tests_of_the_apps_that_import_it(self):
        r = self.case({"packages/shared/src/money.ts": "export const m = 1\n",
                       "apps/plus/app/m.test.tsx": 'import { m } from "@v4/shared/money"\n',
                       "apps/plus/app/bare.test.tsx": "const money = 1\n",
                       "apps/plus-api/src/x.spec.ts": 'import { m } from "@v4/shared/money"\n'},
                      {"packages/shared/src/money.ts": "export const m = 2\n"})
        # plus declares the dependency, plus-api does not: the import of the package name links both; a bare word does not
        self.assertEqual(self.related(r), {"apps/plus/app/m.test.tsx", "apps/plus-api/src/x.spec.ts"})

    def test_a_doc_plans_only_the_tests_that_read_it(self):
        r = self.case({"PROJECT_STATUS.md": "a\n", "changelog/2026-12-03-sig.md": "a\n",
                       "scripts/read.test.mjs": 'readFileSync("PROJECT_STATUS.md")\n',
                       "apps/plus-api/src/p.spec.ts": "it('PROJECT_STATUS stays', () => {})\n",
                       "apps/plus/app/c.test.tsx": '// PROJECT_STATUS.md\nit("x")\n'},
                      {"PROJECT_STATUS.md": "b\n", "changelog/2026-12-03-sig.md": "b\n"})
        self.assertEqual(self.related(r), {"scripts/read.test.mjs"})

    def test_a_generic_doc_name_needs_its_full_path(self):
        r = self.case({"docs/README.md": "a\n",
                       "scripts/r.test.mjs": 'readFileSync("README.md")\n',
                       "scripts/d.test.mjs": 'readFileSync("docs/README.md")\n'},
                      {"docs/README.md": "b\n"})
        self.assertEqual(self.related(r), {"scripts/d.test.mjs"})

    def test_guards_follow_the_changed_package(self):
        r = self.case({"apps/plus-api/src/m/x.ts": "export const x = 1\n"},
                      {"apps/plus-api/src/m/x.ts": "export const x = 2\n"})
        self.assertEqual(self.guards(r), {"apps/plus-api/b.guard.test.ts", "scripts/s.test.mjs"})

    def test_guards_of_a_package_that_depends_on_the_changed_one_run(self):
        r = self.case({"packages/shared/src/money.ts": "export const m = 1\n"},
                      {"packages/shared/src/money.ts": "export const m = 2\n"})
        self.assertEqual(self.guards(r), {"apps/plus/a.guard.test.ts", "scripts/s.test.mjs"})

    def test_a_root_doc_lists_only_the_repo_wide_guards(self):
        r = self.case({"PROJECT_STATUS.md": "a\n"}, {"PROJECT_STATUS.md": "b\n"})
        self.assertEqual(self.guards(r), {"scripts/s.test.mjs"})

    def test_a_repo_without_package_markers_lists_every_guard(self):
        r = self.run_case({"bin/tool.py": "x = 1\n"}, {"bin/tool.py": "x = 2\n"},
                          conf="guard_tests=tests/g1.py,tests/g2.py\nrelated_cmd=python3 -m unittest {modules}\nrelated_scope=wide\n")  # fix-round-tests: wide mode
        self.assertEqual(self.guards(r), {"tests/g1.py", "tests/g2.py"})

    REG = "apps/plus-api/test/integration/spec-groups.json"

    def test_a_test_config_file_still_means_every_module_and_a_sign(self):
        conf = self.CONF + "test_config=apps/plus-api/test/integration/*.json\n"
        r = self.case({self.REG: "{}\n"}, {self.REG: '{"a": 1}\n'}, conf=conf)
        self.assertIn("OWNER SIGN", self.blocks(r))
        self.assertEqual(self.files(r)[self.REG][0], "ci")

    def test_a_registry_file_is_no_test_config_and_needs_no_sign(self):
        conf = self.CONF + "test_config=apps/plus-api/test/integration/*.json\nregistry_files=%s\n" % self.REG
        r = self.case({self.REG: "{}\n",
                       "apps/plus-api/test/integration/reg.guard.test.ts": 'read("%s")\n' % self.REG},
                      {self.REG: '{"a": 1}\n'}, conf=conf)
        self.assertEqual(self.files(r)[self.REG][0], "code")
        self.assertNotIn("OWNER SIGN", self.blocks(r))
        self.assertNotIn("MODULE TESTS", self.blocks(r))
        self.assertIn("apps/plus-api/test/integration/reg.guard.test.ts", self.related(r))

    def test_a_registry_file_is_no_delta_sign_hit(self):
        d = tempfile.mkdtemp(prefix="reg_delta_")
        self.addCleanup(subprocess.run, ["rm", "-rf", d])
        g = lambda *a: subprocess.run(["git", "-C", d] + list(a), check=True, capture_output=True, text=True).stdout
        g("init", "-q")
        g("config", "user.email", "t@t")
        g("config", "user.name", "t")
        os.makedirs(os.path.join(d, "t"))
        for rel, body in (("agent_repo.conf", "test_config=t/*.json\nregistry_files=t/reg.json\n"),
                          ("t/reg.json", "{}\n"), ("t/other.json", "{}\n")):
            with open(os.path.join(d, rel), "w") as fh:
                fh.write(body)
        g("add", "-A")
        g("commit", "-q", "-m", "signed")
        since = g("rev-parse", "HEAD").strip()
        for rel in ("t/reg.json", "t/other.json"):
            with open(os.path.join(d, rel), "w") as fh:
                fh.write('{"a": 1}\n')
        g("add", "-A")
        g("commit", "-q", "-m", "delta")
        sys.path.insert(0, BIN)
        import agent_level
        self.assertEqual(agent_level.delta_sign_hits(d, since, "HEAD")[1], [("MODULE TESTS", ["t/other.json"])])


class TestRelatedBreadthFix1(BlocksCase):
    """Fix order 1 of related-tests-breadth: narrow only where no link can exist; any doubt plans the test.
    One example per fixture shape of the reviewer (A..R)."""

    VITEST = "related_cmd=npx vitest run {tests}\n"
    PY = "related_cmd=pytest {tests}\n"
    ROOT = {"package.json": '{"name": "acme-v4", "private": true}\n'}

    def plan(self, before, after, conf=None, root=True):
        files = dict(self.ROOT) if root else {}
        files.update(before)
        r = self.run_case(files, after, conf=conf or self.VITEST)
        d = self.detail(r, "RELATED TESTS").split(" | ")[0]
        self.last = r
        return set() if d == "none found" else set(d.split(", "))

    def test_a_locale_file_named_package_json_is_no_package(self):
        # A: apps/plus/locales/en/package.json is a translation namespace; the locale change still plans its importers
        conf = self.VITEST + "guard_tests=apps/plus/locales/g.guard.test.ts\n"
        got = self.plan({"apps/plus/package.json": '{"name": "plus"}\n',
                         "apps/plus/locales/en/package.json": '{"page_title": "Package"}\n',
                         "apps/plus/locales/en/document-template.json": '{"title": "Template"}\n',
                         "apps/plus/locales/g.guard.test.ts": "walk()\n",
                         "apps/plus/app/t.test.tsx": 'import en from "@/locales/en/document-template.json"\n',
                         "apps/plus/app/u.test.tsx": 'useTranslation("document-template")\n'},
                        {"apps/plus/locales/en/document-template.json": '{"title": "Template two"}\n'}, conf=conf)
        self.assertEqual(got, {"apps/plus/app/t.test.tsx", "apps/plus/app/u.test.tsx"})
        self.assertIn("apps/plus/locales/g.guard.test.ts", self.detail(self.last, "GUARD TESTS"))

    def test_a_package_json_without_name_deps_or_workspaces_is_no_marker(self):
        got = self.plan({"apps/plus/locales/en/package.json": '{"page_title": "Package"}\n',
                         "apps/plus/locales/en/money.json": '{"a": "b"}\n',
                         "apps/plus/app/t.test.tsx": 'import en from "@/locales/en/money.json"\n'},
                        {"apps/plus/locales/en/money.json": '{"a": "c"}\n'})
        self.assertEqual(got, {"apps/plus/app/t.test.tsx"})

    def test_b_python_patch_by_a_dotted_path(self):
        got = self.plan({"pyproject.toml": "[project]\nname='app'\n", "app/services/money.py": "def charge():\n    return 1\n",
                         "tests/test_orders.py": '@patch("app.services.money.charge")\ndef test_x(m):\n    pass\n'},
                        {"app/services/money.py": "def charge():\n    return 2\n"}, conf=self.PY)
        self.assertEqual(got, {"tests/test_orders.py"})

    def test_r_python_import_module_by_a_dotted_path(self):
        got = self.plan({"app/services/money.py": "def charge():\n    return 1\n",
                         "tests/test_plugins.py": 'mod = importlib.import_module("app.services.money")\n'},
                        {"app/services/money.py": "def charge():\n    return 2\n"}, conf=self.PY)
        self.assertEqual(got, {"tests/test_plugins.py"})

    def test_c_python_multiline_parenthesised_import(self):
        got = self.plan({"pyproject.toml": "[project]\nname='app'\n", "app/services/money.py": "def charge():\n    return 1\n",
                         "tests/test_billing.py": "from app.services import (\n    money,\n    tax,\n)\n",
                         "tests/test_other.py": "x = 1\n"},
                        {"app/services/money.py": "def charge():\n    return 2\n"}, conf=self.PY)
        self.assertEqual(got, {"tests/test_billing.py"})

    def test_d_ts_multiline_import_through_a_barrel(self):
        got = self.plan({"apps/plus/package.json": '{"name": "plus"}\n',
                         "apps/plus/components/ui/PriceTag.tsx": "export const PriceTag = () => null\n",
                         "apps/plus/components/ui/index.ts": "export * from './PriceTag'\n",
                         "apps/plus/app/total.test.tsx": "import {\n  PriceTag,\n  Total,\n} from '@/components/ui'\n"},
                        {"apps/plus/components/ui/PriceTag.tsx": "export const PriceTag = () => 1\n"})
        self.assertEqual(got, {"apps/plus/app/total.test.tsx"})

    def test_j_a_folder_import_resolves_to_its_index(self):
        got = self.plan({"apps/plus/package.json": '{"name": "plus"}\n', "apps/plus/lib/money/index.ts": "export const m = 1\n",
                         "apps/plus/app/m.test.tsx": 'import { m } from "@/lib/money"\n'},
                        {"apps/plus/lib/money/index.ts": "export const m = 2\n"})
        self.assertEqual(got, {"apps/plus/app/m.test.tsx"})

    def test_e_dart_package_import_across_pubspecs(self):
        got = self.plan({"packages/core/pubspec.yaml": "name: core\n", "packages/core/lib/src/money.dart": "int add() => 1;\n",
                         "apps/pos/pubspec.yaml": "name: pos\ndependencies:\n  core:\n    path: ../../packages/core\n",
                         "apps/pos/test/checkout_test.dart": "import 'package:core/src/money.dart';\n",
                         "apps/other/pubspec.yaml": "name: other\n",
                         "apps/other/test/x_test.dart": "import 'package:core/src/money.dart';\n"},
                        {"packages/core/lib/src/money.dart": "int add() => 2;\n"}, conf="related_cmd=flutter test {tests}\n", root=False)
        self.assertEqual(got, {"apps/pos/test/checkout_test.dart", "apps/other/test/x_test.dart"})   # the name alone links

    def test_f_python_two_pyprojects(self):
        got = self.plan({"packages/core/pyproject.toml": "[project]\nname='core'\n",
                         "packages/core/src/core/money.py": "def add():\n    return 1\n",
                         "packages/app/pyproject.toml": "[project]\nname='app'\ndependencies=['core']\n",
                         "packages/app/tests/test_x.py": "from core.money import add\n"},
                        {"packages/core/src/core/money.py": "def add():\n    return 2\n"}, conf=self.PY, root=False)
        self.assertEqual(got, {"packages/app/tests/test_x.py"})

    def test_l_cargo_workspace_crates(self):
        got = self.plan({"Cargo.toml": "[workspace]\nmembers=['crates/*']\n",
                         "crates/core/Cargo.toml": "[package]\nname='core_lib'\n",
                         "crates/core/src/money.rs": "pub fn add() -> i32 { 1 }\n",
                         "crates/app/Cargo.toml": "[package]\nname='app'\n[dependencies]\ncore_lib={path='../core'}\n",
                         "crates/app/tests/money_test.rs": "use core_lib::money::add;\n"},
                        {"crates/core/src/money.rs": "pub fn add() -> i32 { 2 }\n"}, conf="related_cmd=cargo test\n", root=False)
        self.assertEqual(got, {"crates/app/tests/money_test.rs"})

    def test_go_module_import_across_modules(self):
        got = self.plan({"core/go.mod": "module example.com/core\n", "core/money.go": "package core\n",
                         "app/go.mod": "module example.com/app\nrequire example.com/core v1.0.0\n",
                         "app/pay_test.go": 'import "example.com/core/pay"\n',
                         "lone/go.mod": "module example.com/lone\n", "lone/x_test.go": 'import "example.com/core/pay"\n'},
                        {"core/money.go": "package core\nvar A = 1\n"}, conf="related_cmd=go test\n", root=False)
        self.assertEqual(got, {"app/pay_test.go", "lone/x_test.go"})

    def test_importing_a_package_by_name_links_without_a_declared_dependency(self):
        # one unrelated sibling package per marker type: its test imports the changed package by name, no dependency declared
        cases = [
            ("npm", {"packages/shared/package.json": '{"name": "@v4/shared"}\n', "packages/shared/src/money.ts": "export const m = 1\n",
                     "apps/a/package.json": '{"name": "a"}\n', "apps/a/m.test.ts": 'import { m } from "@v4/shared/money"\n',
                     "apps/b/package.json": '{"name": "b"}\n', "apps/b/n.test.ts": 'import { x } from "@v4/other"\n'},
             "packages/shared/src/money.ts", "export const m = 2\n", self.VITEST, "apps/a/m.test.ts", "apps/b/n.test.ts"),
            ("pubspec", {"packages/core/pubspec.yaml": "name: core\n", "packages/core/lib/money.dart": "int a() => 1;\n",
                         "apps/a/pubspec.yaml": "name: a\n", "apps/a/test/m_test.dart": "import 'package:core/money.dart';\n",
                         "apps/b/pubspec.yaml": "name: b\n", "apps/b/test/n_test.dart": "import 'package:coreutils/x.dart';\n"},
             "packages/core/lib/money.dart", "int a() => 2;\n", "related_cmd=flutter test {tests}\n",
             "apps/a/test/m_test.dart", "apps/b/test/n_test.dart"),
            ("pyproject", {"packages/core/pyproject.toml": "[project]\nname='core-lib'\n", "packages/core/src/core_lib/money.py": "A = 1\n",
                           "packages/a/pyproject.toml": "[project]\nname='a'\n", "packages/a/tests/test_m.py": "from core_lib.money import A\n",
                           "packages/b/pyproject.toml": "[project]\nname='b'\n", "packages/b/tests/test_n.py": "from other import A\n"},
             "packages/core/src/core_lib/money.py", "A = 2\n", self.PY, "packages/a/tests/test_m.py", "packages/b/tests/test_n.py"),
            ("cargo", {"crates/core/Cargo.toml": "[package]\nname='core-lib'\n", "crates/core/src/money.rs": "pub fn a() {}\n",
                       "crates/a/Cargo.toml": "[package]\nname='a'\n", "crates/a/tests/m_test.rs": "use core_lib::money::a;\n",
                       "crates/b/Cargo.toml": "[package]\nname='b'\n", "crates/b/tests/n_test.rs": "use other::x;\n"},
             "crates/core/src/money.rs", "pub fn a() { }\n", "related_cmd=cargo test\n",
             "crates/a/tests/m_test.rs", "crates/b/tests/n_test.rs"),
            ("go", {"core/go.mod": "module example.com/core\n", "core/money.go": "package core\n",
                    "a/go.mod": "module example.com/a\n", "a/m_test.go": 'import "example.com/core/pay"\n',
                    "b/go.mod": "module example.com/b\n", "b/n_test.go": 'import "example.com/corelike/pay"\n'},
             "core/money.go", "package core\nvar A = 1\n", "related_cmd=go test\n", "a/m_test.go", "b/n_test.go"),
        ]
        for kind, files, changed, new_body, conf, hit, miss in cases:
            with self.subTest(kind=kind):
                self.repo.cleanup()
                self.setUp()
                got = self.plan(files, {changed: new_body}, conf=conf, root=False)
                self.assertIn(hit, got)
                self.assertNotIn(miss, got)

    def test_h_a_dependency_declared_in_the_root_manifest_only(self):
        got = self.plan({"package.json": '{"name": "acme-v4", "private": true, "dependencies": {"@v4/shared": "workspace:*"}}\n',
                         "packages/shared/package.json": '{"name": "@v4/shared"}\n',
                         "packages/shared/src/money.ts": "export const m = 1\n",
                         "apps/plus/package.json": '{"name": "plus"}\n',
                         "apps/plus/app/m.test.tsx": 'import { m } from "@v4/shared/money"\n'},
                        {"packages/shared/src/money.ts": "export const m = 2\n"}, root=False)
        self.assertEqual(got, {"apps/plus/app/m.test.tsx"})

    def test_i_a_root_test_imports_app_code_by_a_relative_path(self):
        got = self.plan({"apps/plus/package.json": '{"name": "plus"}\n', "apps/plus/lib/money.ts": "export const m = 1\n",
                         "e2e/checkout.spec.ts": 'import { m } from "../apps/plus/lib/money"\n'},
                        {"apps/plus/lib/money.ts": "export const m = 2\n"})
        self.assertEqual(got, {"e2e/checkout.spec.ts"})

    def test_o_an_app_folder_without_a_manifest_links_to_a_package(self):
        got = self.plan({"packages/shared/package.json": '{"name": "@org/shared"}\n',
                         "packages/shared/src/money.ts": "export const m = 1\n",
                         "apps/web/src/m.test.ts": 'import { m } from "@org/shared/money"\n',
                         "apps/web/src/n.test.ts": "const x = 1\n"},
                        {"packages/shared/src/money.ts": "export const m = 2\n"})
        self.assertEqual(got, {"apps/web/src/m.test.ts"})

    def test_g_a_tsconfig_path_alias_to_a_package_that_is_no_dependency(self):
        got = self.plan({"packages/shared/package.json": '{"name": "@v4/shared"}\n',
                         "packages/shared/src/money.ts": "export const m = 1\n",
                         "apps/plus/package.json": '{"name": "plus"}\n',
                         "apps/plus/tsconfig.json": '{"compilerOptions": {"paths": {"@shared/*": ["../../packages/shared/src/*"]}}}\n',
                         "apps/plus/app/m.test.tsx": 'import { m } from "@shared/money"\n'},
                        {"packages/shared/src/money.ts": "export const m = 2\n"})
        self.assertEqual(got, {"apps/plus/app/m.test.tsx"})

    def test_k_a_transitive_dependency_keeps_the_guard_of_the_top_package(self):
        conf = self.VITEST + "guard_tests=apps/plus/a.guard.test.ts\n"
        self.plan({"packages/shared/package.json": '{"name": "@v4/shared"}\n',
                   "packages/shared/src/money.ts": "export const m = 1\n",
                   "packages/ui/package.json": '{"name": "@v4/ui", "dependencies": {"@v4/shared": "workspace:*"}}\n',
                   "apps/plus/package.json": '{"name": "plus", "dependencies": {"@v4/ui": "workspace:*"}}\n',
                   "apps/plus/a.guard.test.ts": "walk()\n"},
                  {"packages/shared/src/money.ts": "export const m = 2\n"}, conf=conf)
        self.assertIn("apps/plus/a.guard.test.ts", self.detail(self.last, "GUARD TESTS"))

    def test_p1_registry_files_never_silences_ci_migration_or_data_script(self):
        conf = (self.VITEST + "data_scripts=api/scripts/**\nregistry_files=*.yml, api/**\n")
        self.plan({".github/workflows/ci.yml": "on: push\n",
                   "api/src/database/migrations/1700-drop.ts": "export const up = 'DROP TABLE a'\n",
                   "api/scripts/fix.ts": "export const q = 'x'\n"},
                  {".github/workflows/ci.yml": "on: [push, pull_request]\n",
                   "api/src/database/migrations/1700-drop.ts": "export const up = 'DROP TABLE b'\n",
                   "api/scripts/fix.ts": "export const q = 'DELETE FROM a'\n"}, conf=conf)
        kinds = self.files(self.last)
        self.assertEqual(kinds[".github/workflows/ci.yml"][0], "ci")
        self.assertIn("migration", kinds["api/src/database/migrations/1700-drop.ts"][0])
        self.assertEqual(kinds["api/scripts/fix.ts"][0], "data-script")
        self.assertIn("OWNER SIGN", self.blocks(self.last))

    def test_a_full_path_without_extension_counts_as_the_full_path(self):
        got = self.plan({"apps/plus/package.json": '{"name": "plus"}\n', "apps/plus/lib/types.ts": "export type A = 1\n",
                         "apps/plus/app/x.test.ts": 'const p = join(root, "apps/plus/lib/types")\n'},
                        {"apps/plus/lib/types.ts": "export type A = 2\n"})
        self.assertEqual(got, {"apps/plus/app/x.test.ts"})


class TestRelatedBreadthFix2(TestRelatedBreadthFix1):
    """Fix order 2: across packages any reference that names a non-generic stem counts; a generic stem needs a real link
    (a relative path resolved, an alias resolved, the package name); a tsconfig is read as JSONC."""

    def pkg(self, name, **extra):
        d = {"name": name}
        d.update(extra)
        return json.dumps(d) + "\n"

    NEXT_TS = ('{\n  // paths\n  "compilerOptions": {\n    "baseUrl": ".",\n    "paths": {\n      "@/*": ["./*"],\n'
               '      "@shared/*": ["../../packages/shared/src/*"],\n    },\n  },\n'
               '  "include": ["next-env.d.ts", "**/*.ts", "**/*.tsx"], /* x */\n  "exclude": ["node_modules"]\n}\n')

    def test_s1_a_test_beside_index_imports_dot_index(self):
        got = self.plan({"apps/plus/package.json": self.pkg("plus"), "apps/plus/lib/money/index.ts": "export const add = 1\n",
                         "apps/plus/lib/money/index.test.ts": "import { add } from './index'\n"},
                        {"apps/plus/lib/money/index.ts": "export const add = 2\n"})
        self.assertEqual(got, {"apps/plus/lib/money/index.test.ts"})

    def test_s1b_a_test_in_tests_dir_imports_dotdot_index(self):
        got = self.plan({"apps/plus/package.json": self.pkg("plus"), "apps/plus/lib/money/index.ts": "export const add = 1\n",
                         "apps/plus/lib/money/__tests__/add.test.ts": "import { add } from '../index'\n"},
                        {"apps/plus/lib/money/index.ts": "export const add = 2\n"})
        self.assertEqual(got, {"apps/plus/lib/money/__tests__/add.test.ts"})

    def alias_case(self, tsconfig):
        return self.plan({"packages/shared/package.json": self.pkg("@v4/shared"),
                          "packages/shared/src/money.ts": "export const m = 1\n",
                          "apps/plus/package.json": self.pkg("plus"), "apps/plus/tsconfig.json": tsconfig,
                          "apps/plus/app/m.test.tsx": 'import { m } from "@shared/money"\n',
                          "packages/shared/src/types.ts": "export type T = 1\n",
                          "apps/plus/app/t.test.tsx": 'import type { T } from "@shared/types"\n'},
                         {"packages/shared/src/types.ts": "export type T = 2\n"})

    def test_s2_a_real_nextjs_tsconfig_with_comments_and_trailing_commas(self):
        # "@/*" and "**/*.ts" hold /* and */ inside strings; a generic stem (types) needs the alias to link
        self.assertEqual(self.alias_case(self.NEXT_TS), {"apps/plus/app/t.test.tsx"})

    def test_s3_trailing_commas_and_inline_comments(self):
        ts = '{"compilerOptions": {\n "strict": true, // keep\n "paths": {"@shared/*": ["../../packages/shared/src/*"],},},}\n'
        self.assertEqual(self.alias_case(ts), {"apps/plus/app/t.test.tsx"})

    def test_a_tsconfig_that_cannot_be_read_is_said(self):
        self.alias_case("{ not json")
        self.assertIn("tsconfig", self.last.stdout)

    def test_s6_a_generic_stem_is_linked_by_a_resolved_relative_path_across_apps(self):
        got = self.plan({"apps/plus/package.json": self.pkg("plus"), "apps/plus/lib/types.ts": "export type T = 1\n",
                         "apps/plus-api/package.json": self.pkg("plus-api"),
                         "apps/plus-api/src/x.spec.ts": 'import type { T } from "../../plus/lib/types"\n',
                         "apps/plus-api/src/y.spec.ts": 'import type { T } from "../types"\n'},
                        {"apps/plus/lib/types.ts": "export type T = 2\n"})
        self.assertEqual(got, {"apps/plus-api/src/x.spec.ts"})

    def test_a_non_generic_stem_named_by_an_import_links_across_packages(self):
        # the design change: no config needed (jest/vite aliases ...) for a stem that names the file
        got = self.plan({"packages/shared/package.json": self.pkg("@v4/shared"), "packages/shared/src/money.js": "exports.m = 1\n",
                         "apps/web/package.json": self.pkg("web"),
                         "apps/web/src/m.test.js": "const { m } = require('@shared/money')\n",
                         "apps/web/src/n.test.js": "// money is nice\nconst money = 1\n"},
                        {"packages/shared/src/money.js": "exports.m = 2\n"})
        self.assertEqual(got, {"apps/web/src/m.test.js"})

    def test_s4_a_python_distribution_name_differs_from_the_module(self):
        got = self.plan({"packages/core/pyproject.toml": "[project]\nname='acme-core'\n",
                         "packages/core/src/core/__init__.py": "",
                         "packages/core/src/core/money.py": "def add():\n    return 1\n",
                         "packages/app/pyproject.toml": "[project]\nname='acme-app'\n",
                         "packages/app/tests/test_x.py": "import core\nprint(core.money.add())\n"},
                        {"packages/core/src/core/money.py": "def add():\n    return 2\n"}, conf=self.PY, root=False)
        self.assertEqual(got, {"packages/app/tests/test_x.py"})

    def test_a_cargo_lib_name_links_a_crate(self):
        got = self.plan({"crates/core/Cargo.toml": "[package]\nname='acme-core'\n[lib]\nname='corelib'\n",
                         "crates/core/src/calc.rs": "pub fn add() {}\n",
                         "crates/app/Cargo.toml": "[package]\nname='app'\n",
                         "crates/app/tests/x_test.rs": "use corelib::add;\n"},
                        {"crates/core/src/calc.rs": "pub fn add() { }\n"}, conf="related_cmd=cargo test\n", root=False)
        self.assertEqual(got, {"crates/app/tests/x_test.rs"})

    def test_s5_changed_strings_reach_the_tests_of_the_app_around_a_nested_package(self):
        conf = self.VITEST + "guard_tests=apps/plus/locales/g.guard.test.ts\n"
        got = self.plan({"apps/plus/package.json": self.pkg("plus"),
                         "apps/plus/locales/en/package.json": '{"name": "Name", "page_title": "Package"}\n',
                         "apps/plus/locales/en/document-template.json": '{"title": "Template"}\n',
                         "apps/plus/locales/g.guard.test.ts": "walk()\n",
                         "apps/plus/app/t.test.tsx": 'import en from "@/locales/en/document-template.json"\n',
                         "apps/plus/app/s.test.tsx": 'screen.getByText("Template")\n'},
                        {"apps/plus/locales/en/document-template.json": '{"title": "Template two"}\n'}, conf=conf)
        self.assertEqual(got, {"apps/plus/app/t.test.tsx", "apps/plus/app/s.test.tsx"})
        self.assertIn("apps/plus/locales/g.guard.test.ts", self.detail(self.last, "GUARD TESTS"))

    def test_s9_a_guard_of_a_package_that_imports_another_by_name_without_a_dependency(self):
        conf = self.VITEST + "guard_tests=apps/plus/a.guard.test.ts\n"
        self.plan({"packages/shared/package.json": self.pkg("@v4/shared"), "packages/shared/src/money.ts": "export const m = 1\n",
                   "apps/plus/package.json": self.pkg("plus"), "apps/plus/lib/price.ts": 'import { m } from "@v4/shared/money"\n',
                   "apps/plus/a.guard.test.ts": "walk()\n", "apps/b/package.json": self.pkg("b"),
                   "apps/b/b.guard.test.ts": "walk()\n"},
                  {"packages/shared/src/money.ts": "export const m = 2\n"}, conf=self.VITEST + "guard_tests=apps/plus/a.guard.test.ts,apps/b/b.guard.test.ts\n")
        detail = self.detail(self.last, "GUARD TESTS")
        self.assertIn("apps/plus/a.guard.test.ts", detail)
        self.assertNotIn("apps/b/b.guard.test.ts", detail)

    V4_TS = ('{\n  "compilerOptions": {\n    "paths": {"@/*": ["./*"]}\n  },\n'
             '  "include": ["next-env.d.ts","**/*.ts","**/*.tsx",".next/types/**/*.ts",".next/dev/types/**/*.ts","**/*.mts"],\n'
             '  "exclude": ["node_modules"]\n}\n')

    def test_the_real_v4_plus_tsconfig_resolves_its_alias(self):
        got = self.plan({"apps/plus/package.json": self.pkg("plus"), "apps/plus/tsconfig.json": self.V4_TS,
                         "apps/plus/lib/utils/types.ts": "export type T = 1\n",
                         "apps/plus/app/t.test.tsx": 'import type { T } from "@/lib/utils/types"\n',
                         "apps/plus/app/u.test.tsx": 'import type { T } from "@/lib/other/types"\n'},
                        {"apps/plus/lib/utils/types.ts": "export type T = 2\n"})
        self.assertIn("apps/plus/app/t.test.tsx", got)    # (a generic stem inside the package: any import by path may link)

    def test_v4_plus_api_aliases_from_tsconfig_paths(self):
        ts = '{"compilerOptions": {"baseUrl": "./", "paths": {"@common/*": ["src/common/*"], "@modules/*": ["src/modules/*"]}}}\n'
        got = self.plan({"apps/plus-api/package.json": self.pkg("plus-api"), "apps/plus-api/tsconfig.json": ts,
                         "apps/plus-api/src/common/types.ts": "export type T = 1\n",
                         "apps/plus-api/src/modules/x/x.spec.ts": 'import type { T } from "@common/types"\n',
                         "apps/plus-api/src/modules/y/y.spec.ts": 'import type { T } from "../y/types"\n'},
                        {"apps/plus-api/src/common/types.ts": "export type T = 2\n"})
        self.assertIn("apps/plus-api/src/modules/x/x.spec.ts", got)

    def test_a_guard_that_reads_the_other_apps_file_by_a_built_path_is_planned(self):
        # a quoted string that is the file name with its extension (or ends with /<name>) is a file-read edge, also for a
        # generic stem and across packages; a mention only in a comment is not
        got = self.plan({"apps/plus/package.json": self.pkg("plus"), "apps/plus-api/package.json": self.pkg("plus-api"),
                         "apps/plus/lib/utils/country.ts": "export const c = 1\n",
                         "apps/plus/locales/en/common.json": '{"a": "b"}\n',
                         "apps/plus-api/src/a.spec.ts": "const p = path.join(__dirname, '..', '..', 'plus', 'lib', 'utils', 'country.ts')\n",
                         "apps/plus-api/src/b.spec.ts": "const p = `${root}/apps/plus/lib/utils/country.ts`\n",
                         "apps/plus-api/src/c.spec.ts": "// reads apps/plus/lib/utils/country.ts\nit('x')\n",
                         "apps/plus-api/src/d.spec.ts": "const p = join(base, 'common.json')\n"},
                        {"apps/plus/lib/utils/country.ts": "export const c = 2\n",
                         "apps/plus/locales/en/common.json": '{"a": "c"}\n'})
        self.assertEqual(got, {"apps/plus-api/src/a.spec.ts", "apps/plus-api/src/b.spec.ts", "apps/plus-api/src/d.spec.ts"})

    def test_s10_python_init_is_imported_by_its_folder(self):
        got = self.plan({"app/services/money/__init__.py": "def charge():\n    return 1\n",
                         "tests/test_x.py": "from app.services.money import charge\n"},
                        {"app/services/money/__init__.py": "def charge():\n    return 2\n"}, conf=self.PY)
        self.assertEqual(got, {"tests/test_x.py"})


class TestRelatedBreadthNoTomllib(TestRelatedBreadthFix2):
    """The same tests with tomllib forced missing (python 3.9 has none). The fallback reads more than a parser, never less:
    more names and dependencies mean more tests planned."""

    def setUp(self):
        super().setUp()
        saved = os.environ.get("AGENT_LEVEL_NO_TOMLLIB")
        os.environ["AGENT_LEVEL_NO_TOMLLIB"] = "1"
        self.addCleanup(lambda: os.environ.pop("AGENT_LEVEL_NO_TOMLLIB", None) if saved is None
                        else os.environ.__setitem__("AGENT_LEVEL_NO_TOMLLIB", saved))

    GUARD_CONF = "related_cmd=cargo test\nguard_tests=crates/web/tests/g_test.rs\n"

    def guard_plan(self, ui_manifest, shared="shared"):
        before = {"crates/shared/Cargo.toml": "[package]\nname='%s'\n" % shared,
                  "crates/shared/src/lib.rs": "pub fn add() -> i32 { 1 }\n",
                  "crates/ui/Cargo.toml": ui_manifest, "crates/ui/src/lib.rs": "pub use shared::add;\n",
                  "crates/web/Cargo.toml": "[package]\nname='web'\n[dependencies]\nui={path='../ui'}\n",
                  "crates/web/src/main.rs": "use ui::add;\n", "crates/web/tests/g_test.rs": "walk()\n"}
        self.plan(before, {"crates/shared/src/lib.rs": "pub fn add() -> i32 { 2 }\n"}, conf=self.GUARD_CONF, root=False)
        return self.detail(self.last, "GUARD TESTS")

    def test_a_guard_of_a_crate_that_depends_on_the_changed_one_through_another(self):
        self.assertIn("g_test.rs", self.guard_plan("[package]\nname='ui'\n[dependencies]\nshared={path='../shared'}\n"))

    def test_a_bracket_in_a_string_does_not_hide_the_dependencies(self):
        ui = "[package]\nname='ui'\ndescription = \"UI kit [beta\"\n[dependencies]\nshared={path='../shared'}\n"
        self.assertIn("g_test.rs", self.guard_plan(ui))
        ui = "[package]\nname='ui'\ndescription = \"\"\"a { b\n\"\"\"\n[dependencies]\nshared={path='../shared'}\n"
        self.assertIn("g_test.rs", self.guard_plan(ui))
        ui = "[package]\nname='ui'\n['dependencies']\nshared={path='../shared'}\n"
        self.assertIn("g_test.rs", self.guard_plan(ui))

    def test_a_pyproject_with_a_bracket_in_a_string_still_links_by_name(self):
        got = self.plan({"packages/core/pyproject.toml": "[project]\nname='acme-core'\ndescription='a [b'\n",
                         "packages/core/src/core/money.py": "def add():\n    return 1\n",
                         "packages/app/pyproject.toml": "[project]\nname='acme-app'\n",
                         "packages/app/tests/test_x.py": "from acme_core.money import add\n"},
                        {"packages/core/src/core/money.py": "def add():\n    return 2\n"}, conf=self.PY, root=False)
        self.assertEqual(got, {"packages/app/tests/test_x.py"})

    def test_an_invalid_manifest_still_plans_the_cargo_lib_test(self):
        got = self.plan({"crates/core/Cargo.toml": "[package]\nname='acme-core'\nx = [1 } ]\n[lib]\nname='corelib'\n",
                         "crates/core/src/calc.rs": "pub fn add() {}\n",
                         "crates/app/Cargo.toml": "[package]\nname='app'\n",
                         "crates/app/tests/x_test.rs": "use corelib::add;\n"},
                        {"crates/core/src/calc.rs": "pub fn add() { }\n"}, conf="related_cmd=cargo test\n", root=False)
        self.assertEqual(got, {"crates/app/tests/x_test.rs"})

    def test_a_manifest_that_stalled_a_reader_returns_at_once(self):
        texts = ['[package]\nname = "x"\nkeywords = ["\\\\", "}"]\n[dependencies]\nserde = "1"\n',
                 '[package]\nname = "x"\nx = [1 } ]\n']
        code = ("import sys, agent_level as a\nt = sys.argv[1]\n"
                "for b in ('Cargo.toml', 'pyproject.toml'):\n a.extra_names(b, t); a.parse_manifest(b, t)\n")
        for t in texts:
            r = subprocess.run([sys.executable, "-c", code, t], cwd=BIN, timeout=10, capture_output=True,
                               env=dict(os.environ, AGENT_LEVEL_NO_TOMLLIB="1", PYTHONPATH=BIN))
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_dependency_table_or_dotted_key_with_a_dash_name_links_the_guard(self):
        for ui in ("[package]\nname='ui'\n[dependencies.acme-shared]\npath='../shared'\n",
                   "[package]\nname='ui'\n[dependencies]\nacme-shared.path='../shared'\n"):
            self.assertIn("g_test.rs", self.guard_plan(ui, shared="acme-shared"))

    def test_poetry_packages_over_several_lines_with_a_from_folder_link_the_module(self):
        got = self.plan({"packages/core/pyproject.toml": "[tool.poetry]\nname = 'acme-core'\npackages = [\n    { include = 'corepkg', from = 'lib' },\n]\n",
                         "packages/core/lib/corepkg/money.py": "def add():\n    return 1\n",
                         "packages/app/pyproject.toml": "[project]\nname='acme-app'\n",
                         "packages/app/tests/test_x.py": "from corepkg.money import add\n"},
                        {"packages/core/lib/corepkg/money.py": "def add():\n    return 2\n"}, conf=self.PY, root=False)
        self.assertEqual(got, {"packages/app/tests/test_x.py"})

    def test_setuptools_packages_over_several_lines_link_the_module(self):
        got = self.plan({"packages/core/pyproject.toml": "[project]\nname = 'acme-core'\n[tool.setuptools]\npackages = [\n    'corepkg.sub',\n    'other',\n]\n",
                         "packages/core/corepkg/money.py": "def add():\n    return 1\n",
                         "packages/app/pyproject.toml": "[project]\nname='acme-app'\n",
                         "packages/app/tests/test_x.py": "from corepkg.money import add\n"},
                        {"packages/core/corepkg/money.py": "def add():\n    return 2\n"}, conf=self.PY, root=False)
        self.assertEqual(got, {"packages/app/tests/test_x.py"})

    FIXTURES = {
        'swallow_bracket_in_string': '[package]\nname = "foo"\ndescription = "Matches [ in text"\n[dependencies]\nserde = "1"\n',
        'swallow_brace_in_string': '[package]\nname = "foo"\ndescription = "a { b"\n[dependencies]\nserde = "1"\n',
        'multiline_string_header_inside': '[package]\ndescription = """\nUsage:\n[lib]\n"""\nname = "mycrate"\n[dependencies]\nserde = "1"\n',
        'multiline_array_string_close_bracket': '[workspace]\nmembers = [\n "a]",\n "b",\n]\n[dependencies]\nserde = "1"\n',
        'escaped_backslash_value': '[package]\nname = "a\\\\"\n[dependencies]\nserde = "1"\n',
        'escaped_quote_name': '[package]\nname = "a\\"b"\n',
        'multiline_basic_with_bracket_first_line': '[package]\nname = "x"\ndescription = """see [docs\nmore\n"""\n[dependencies]\nserde = "1"\n',
        'pyproject_filterwarnings': '[project]\nname = "p"\ndependencies = ["requests"]\n[tool.pytest.ini_options]\nfilterwarnings = ["ignore:.*\\\\[x:DeprecationWarning"]\n[tool.poetry.dependencies]\nhttpx = "*"\n',
        'pyproject_deps_after_regex': '[tool.black]\nexclude = "^/(\\\\.git|build)[/"\n[project]\nname = "p"\ndependencies = ["requests", "attrs"]\n',
        'literal_multiline_black': "[tool.black]\nexclude = '''\n/(\n  \\.eggs\n  | build\n)/\n'''\n[project]\nname = 'p'\ndependencies = ['requests']\n",
        'empty_value_string': '[package]\nname = ""\n[dependencies]\nserde = "1"\n',
        'invalid_missing_value': '[package]\nname = "x"\nversion =\n[dependencies]\nserde = "1"\n',
        'crlf': '[package]\r\nname = "x"\r\n[lib]\r\nname = "y"\r\n[dependencies]\r\nserde = "1"\r\n',
        'header_spaces': '[ package ]\nname = "x"\n[ target . "cfg(target_os = \\"linux\\")" . dependencies ]\nlibc = "0.2"\n',
        'dotted_dep': '[package]\nname = "x"\n[dependencies]\nserde.workspace = true\nfoo.path = "../foo"\nbar = { workspace = true, features = ["a", "b"] }\n',
        'inline_nested': '[dependencies]\na = { version = "1", features = [ "x" , "y" ], optional = true }\nb = {path="../b",package="bee"}\n',
        'multiline_inline_in_array': '[tool.poetry]\nname = "p"\npackages = [\n  { include = "pk", from = "src" },\n  { include = "other/sub" },\n]\n',
        'bin_before_package': '[[bin]]\nname = "tool"\npath = "src/main.rs"\n[package]\nname = "real"\n',
        'unicode_key': '[dependencies]\n"serde-json" = "1"\n\'lit\' = "2"\n',
        'array_tables_deps': '[[target.x.dependencies]]\n',
        'trailing_ws_header': '[package]   \nname="x"\n[dependencies]  # deps\nserde="1"\n',
        'tab_indented': '[package]\n\tname = "x"\n[dependencies]\n\tserde = "1"\n',
        'hang_valid': '[package]\nname = "x"\nkeywords = ["\\\\", "}"]\n[dependencies]\nserde = "1"\n',
        'hang_invalid': '[package]\nname = "x"\nx = [1 } ]\n[dependencies]\nserde = "1"\n',
        'dep_table_header': '[package]\nname = "app"\n[dependencies.shared]\npath = "../shared"\n[dev-dependencies.tokio]\nversion = "1"\n',
        'dep_dotted_workspace': '[package]\nname = "app"\n[dependencies]\nshared.workspace = true\nother.path = "../other"\n',
        'target_dep_table': "[package]\nname = 'app'\n[target.'cfg(unix)'.dependencies.libc]\nversion = '0.2'\n",
        'quoted_name_key': '[package]\n"name" = "acme"\n',
        'triple_quoted_name': '[package]\nname = """acme"""\n',
        'poetry_multiline_packages': "[tool.poetry]\nname = 'p'\npackages = [\n    { include = 'pk' },\n    { include = 'other/sub', from = 'src' },\n]\n",
        'setuptools_multiline_packages': "[project]\nname = 'p'\n[tool.setuptools]\npackages = [\n    'alpha.beta',\n    'gamma',\n]\n",
        'poetry_dotted_dep': "[tool.poetry]\nname = 'p'\n[tool.poetry.dependencies]\nacme.path = '../acme'\n",
        'project_optional': "[project]\nname = 'p'\ndependencies = ['requests[socks]>=2', 'acme.core']\n[project.optional-dependencies]\ndev = ['pytest']\n",
        'inline_package_table': "package = { name = 'inl' }\n[dependencies]\nserde = '1'\n",
    }

    def test_the_fallback_is_never_narrower_than_tomllib(self):
        try:
            import tomllib  # noqa: F401
        except ImportError:
            self.skipTest("no tomllib here: nothing to compare with")
        sys.path.insert(0, BIN)
        import agent_level

        def kept(base, text):
            got = agent_level.parse_manifest(base, text)
            if got is None:
                return None
            names = [got[0]] if got[0] else []
            return ({agent_level.norm_name(n) for n in names + list(agent_level.extra_names(base, text)) if isinstance(n, str)},
                    {agent_level.norm_name(d) for d in got[1]})
        narrower = []
        for key, text in self.FIXTURES.items():
            for base in ("Cargo.toml", "pyproject.toml"):
                os.environ.pop("AGENT_LEVEL_NO_TOMLLIB", None)
                parsed = kept(base, text)
                os.environ["AGENT_LEVEL_NO_TOMLLIB"] = "1"
                plain = kept(base, text)
                if parsed is not None and plain is not None and (parsed[0] - plain[0] or parsed[1] - plain[1]):
                    narrower.append((key, base, sorted(parsed[0] - plain[0]), sorted(parsed[1] - plain[1])))
        self.assertEqual(narrower, [])


class TestRelatedBreadthFix3(BlocksCase):
    """Fix order 3: a test or guard that walks a folder or globs files that hold the changed file is linked (F1); a bare
    quoted package name is a link only in an import context (W1)."""

    VITEST = "related_cmd=npx vitest run {tests}\n"
    APPS = {"package.json": '{"name": "acme-v4", "private": true}\n',
            "apps/plus/package.json": '{"name": "plus"}\n', "apps/plus-api/package.json": '{"name": "plus-api"}\n',
            "apps/plus-api/src/modules/sales/sales.service.ts": "throw new ApiError('sales.not_found')\n"}
    CHANGE = {"apps/plus-api/src/modules/sales/sales.service.ts": "throw new ApiError('sales.gone')\n"}
    WALK = "const keys = walk(%s).flatMap(f => readFileSync(f, 'utf8').match(/ApiError/g))\n"
    GUARD_CONF = VITEST + "guard_tests=apps/plus/locales/api-error.guard.test.ts\n"

    def plan(self, before, after, conf=None):
        files = dict(self.APPS)
        files.update(before)
        r = self.run_case(files, after, conf=conf or self.VITEST)
        self.last = r
        d = self.detail(r, "RELATED TESTS").split(" | ")[0]
        return set() if d == "none found" else set(d.split(", "))

    def guard_case(self, expr):
        self.plan({"apps/plus/locales/api-error.guard.test.ts": self.WALK % expr}, self.CHANGE, conf=self.GUARD_CONF)
        return self.detail(self.last, "GUARD TESTS")

    def test_v1_a_guard_walks_the_api_source_by_a_relative_folder(self):
        self.assertIn("api-error.guard.test.ts", self.guard_case("join(__dirname, '../../plus-api/src')"))

    def test_v2_a_guard_walks_the_api_source_by_path_segments(self):
        self.assertIn("api-error.guard.test.ts", self.guard_case("join(ROOT, 'apps', 'plus-api', 'src')"))

    def test_v3_a_guard_walks_the_api_source_by_a_repo_root_path(self):
        self.assertIn("api-error.guard.test.ts", self.guard_case("join(ROOT, 'apps/plus-api/src')"))

    def test_real_v4_plus_path_shapes_built_from_segments(self):
        for expr in ("join(__dirname, '..', '..', '..', '..', '..', 'plus-api', 'src')", "join(PLUS, '..', 'plus-api', 'src')",
                     "path.resolve(PLUS_ROOT, '../plus-api/src')", "path.join(APPS, 'plus-api', 'src')",
                     "path.join(APPS, 'plus-api')", "path.join(APPS_DIR, 'plus-api', 'src', 'modules')"):
            with self.subTest(expr=expr):
                self.repo.cleanup()
                self.setUp()
                self.assertIn("api-error.guard.test.ts", self.guard_case(expr))

    def test_a_segment_tail_of_one_common_word_is_no_link(self):
        for expr in ("join(ROOT, 'src')", "join(ROOT, 'apps')", "join(ROOT, '..', 'modules')", "'plus-api'"):
            with self.subTest(expr=expr):
                self.repo.cleanup()
                self.setUp()
                self.assertNotIn("api-error.guard.test.ts", self.guard_case(expr))

    def test_a_guard_that_walks_its_own_package_root_stays_linked_to_the_package(self):
        self.plan({"apps/plus/lib/x.ts": "export const x = 1\n",
                   "apps/plus/locales/api-error.guard.test.ts": self.WALK % "join(__dirname, '..')"},
                  {"apps/plus/lib/x.ts": "export const x = 2\n"}, conf=self.GUARD_CONF)
        self.assertIn("api-error.guard.test.ts", self.detail(self.last, "GUARD TESTS"))

    def test_v4b_a_test_walks_the_api_source_and_names_the_file_only_in_a_comment(self):
        got = self.plan({"apps/plus/locales/api-error.test.ts":
                         "// keys come from apps/plus-api/src/modules/sales/sales.service.ts\n"
                         "const files = walk(join(ROOT, 'apps/plus-api/src'))\n"}, self.CHANGE)
        self.assertEqual(got, {"apps/plus/locales/api-error.test.ts"})

    def test_v5_a_test_walks_the_api_source_with_no_comment(self):
        got = self.plan({"apps/plus/locales/api-error.test.ts": "const files = walk(join(ROOT, 'apps/plus-api/src'))\n"}, self.CHANGE)
        self.assertEqual(got, {"apps/plus/locales/api-error.test.ts"})

    def test_a_walk_of_the_bare_repo_root_or_a_folder_above_the_package_is_no_link(self):
        got = self.plan({"apps/plus/locales/a.test.ts": "const files = walk(join(ROOT, 'apps'))\n",
                         "apps/plus/locales/b.test.ts": "const files = walk(ROOT)\nconst g = glob('**/*.ts')\n"}, self.CHANGE)
        self.assertEqual(got, set())

    def test_w2_a_glob_read_links_a_generic_file_in_the_package(self):
        got = self.plan({"apps/plus/lib/types.ts": "export type A = 1\n",
                         "apps/plus/lib/exports.test.ts": "// checks apps/plus/lib/types.ts\nfor (const f of globSync('lib/*.ts')) check(f)\n",
                         "apps/plus/lib/other.test.ts": "for (const f of globSync('lib/*.tsx')) check(f)\n"},
                        {"apps/plus/lib/types.ts": "export type A = 2\n"})
        self.assertEqual(got, {"apps/plus/lib/exports.test.ts"})

    def test_w1_a_short_package_name_quoted_as_a_value_is_no_link(self):
        got = self.plan({"apps/plus/lib/x.ts": "export const x = 1\n",
                         "apps/plus-api/src/billing/plan.spec.ts": "expect(sub.plan).toBe('plus')\n",
                         "apps/plus-api/src/billing/tier.spec.ts": 'const tiers = ["lite", "plus"]\n',
                         "apps/plus-api/src/billing/imp.spec.ts": "import { x } from 'plus'\n",
                         "apps/plus-api/src/billing/sub.spec.ts": "const x = require('plus/lib/x')\n"},
                        {"apps/plus/lib/x.ts": "export const x = 2\n"})
        self.assertEqual(got, {"apps/plus-api/src/billing/imp.spec.ts", "apps/plus-api/src/billing/sub.spec.ts"})

    def test_a_package_name_in_a_comment_is_no_link(self):
        got = self.plan({"apps/plus/lib/y.ts": "export const y = 1\n",
                         "apps/plus-api/src/c.spec.ts": "// import y from 'plus/lib/other'\nit('x')\n"},
                        {"apps/plus/lib/y.ts": "export const y = 2\n"})
        self.assertEqual(got, set())


class TestRelatedBreadthFix4(TestRelatedBreadthFix3):
    """Fix order 4: balanced call arguments (H1), a tail across packages must name the changed package (H2), no empty paths
    and a glob whose * stays in one folder (H3), integration and e2e specs are test files."""

    def test_h1_nested_calls_inside_the_join_arguments(self):
        for expr in ("path.join(process.cwd(), '..', 'plus-api', 'src')",
                     "join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'plus-api', 'src')",
                     "join(\n  __dirname,\n  '..',\n  'plus-api',\n  'src',\n)"):
            with self.subTest(expr=expr):
                self.repo.cleanup()
                self.setUp()
                self.assertIn("api-error.guard.test.ts", self.guard_case(expr))

    def breadth(self, tests, changed, new_body):
        files = {"apps/plus/package.json": '{"name": "plus"}\n', "apps/plus-api/package.json": '{"name": "plus-api"}\n'}
        files.update(tests)
        files[changed] = "export const a = 1\n"
        return self.plan(files, {changed: new_body})

    def test_h2_a_url_tail_links_no_test_of_another_app(self):
        T = {"apps/plus-api/test/sales-invoice.spec.ts": "await request(app).get('/sales/invoice')\n",
             "apps/plus/app/dashboard/nav.test.tsx": "expect(link).toHaveAttribute('href', '/sales/invoice')\n"}
        got = self.breadth(T, "apps/plus/app/sales/invoice/_components/form.tsx", "export const a = 2\n")
        self.assertEqual(got, {"apps/plus/app/dashboard/nav.test.tsx"})     # the same package keeps its tails
        got = self.breadth(T, "apps/plus-api/src/modules/sales/invoice/invoice.service.ts", "export const a = 2\n")
        self.assertEqual(got, {"apps/plus-api/test/sales-invoice.spec.ts"})

    def test_h2_a_folder_import_of_another_app_is_no_link(self):
        got = self.breadth({"apps/plus/app/x/folder-import.test.ts": "import { a } from '../../src/common'\n"},
                           "apps/plus-api/src/common/util/x.ts", "export const a = 2\n")
        self.assertEqual(got, set())

    def test_h3_an_empty_path_and_a_folderless_glob_link_no_test(self):
        got = self.breadth({"apps/plus/app/util/join.test.ts": "expect(parts.join('/')).toBe('a/b')\n",
                            "apps/plus/app/util/glob.test.ts": "expect(matches('*.tsx')).toBe(true)\n"},
                           "apps/plus/components/other/thing.tsx", "export const a = 2\n")
        self.assertEqual(got, set())

    def test_a_glob_star_does_not_cross_a_folder_but_double_star_does(self):
        got = self.breadth({"apps/plus/lib/one.test.ts": "globSync('lib/*.ts')\n",
                            "apps/plus/lib/two.test.ts": "globSync('lib/*.tsx')\n",
                            "apps/plus/lib/three.test.ts": "globSync('lib/**/*.ts')\n",
                            "apps/plus/lib/four.test.ts": "globSync('*.ts')\n"},
                           "apps/plus/lib/deep/x.ts", "export const a = 2\n")
        self.assertEqual(got, {"apps/plus/lib/three.test.ts"})

    def test_integration_and_e2e_specs_are_test_files(self):
        got = self.plan({"apps/plus-api/package.json": '{"name": "plus-api"}\n',
                         "apps/plus-api/src/m/pay.service.ts": "export const pay = 1\n",
                         "apps/plus-api/test/integration/pay.integration-spec.ts": "import { pay } from '../../src/m/pay.service'\n",
                         "apps/plus-api/test/pay.e2e-spec.ts": "import { pay } from '../src/m/pay.service'\n",
                         "apps/plus-api/test/pay.e2e.ts": "import { pay } from '../src/m/pay.service'\n"},
                        {"apps/plus-api/src/m/pay.service.ts": "export const pay = 2\n"})
        self.assertEqual(got, {"apps/plus-api/test/integration/pay.integration-spec.ts", "apps/plus-api/test/pay.e2e-spec.ts",
                               "apps/plus-api/test/pay.e2e.ts"})

    def test_a_changed_integration_spec_is_in_related_tests(self):
        got = self.plan({"apps/plus-api/test/integration/pay.integration-spec.ts": "it('a')\n"},
                        {"apps/plus-api/test/integration/pay.integration-spec.ts": "it('b')\n"})
        self.assertEqual(got, {"apps/plus-api/test/integration/pay.integration-spec.ts"})


class TestRelatedBreadthFix5(TestRelatedBreadthFix3):
    """Fix order 5: only x.<word>-spec.ext and x.e2e.ext are extra test names; labels.it.ts, openapi-spec.ts and
    vitest.e2e.config.ts stay source files."""

    def test_t1_an_italian_locale_module_is_a_source_file(self):
        got = self.plan({"apps/plus/lib/i18n/labels.it.ts": "export default { save: 'Salva' }\n",
                         "apps/plus/app/labels.test.ts": "import it from '@/lib/i18n/labels.it'\n"},
                        {"apps/plus/lib/i18n/labels.it.ts": "export default { save: 'Salvare' }\n"})
        self.assertEqual(got, {"apps/plus/app/labels.test.ts"})

    def test_t2_an_openapi_spec_source_is_a_source_file(self):
        got = self.plan({"apps/plus-api/src/docs/openapi-spec.ts": "export const doc = { openapi: '3.0.0' }\n",
                         "apps/plus-api/src/docs/docs.spec.ts": "import { doc } from './openapi-spec'\n"},
                        {"apps/plus-api/src/docs/openapi-spec.ts": "export const doc = { openapi: '3.1.0' }\n"})
        self.assertEqual(got, {"apps/plus-api/src/docs/docs.spec.ts"})

    def test_t3_an_e2e_config_file_is_no_test(self):
        got = self.plan({"apps/plus/vitest.e2e.config.ts": "export default { test: { include: ['e2e/**'] } }\n",
                         "apps/plus/e2e/a.spec.ts": "it('a', () => {})\n"},
                        {"apps/plus/vitest.e2e.config.ts": "export default { test: { include: ['e2e/**/*.ts'] } }\n"})
        self.assertNotIn("apps/plus/vitest.e2e.config.ts", got)

    def test_t4_a_changed_integration_spec_stays_a_test(self):
        got = self.plan({"apps/plus-api/test/integration/a.integration-spec.ts": "it('a', () => {})\n"},
                        {"apps/plus-api/test/integration/a.integration-spec.ts": "it('a2', () => {})\n"})
        self.assertEqual(got, {"apps/plus-api/test/integration/a.integration-spec.ts"})


class TestDb(BlocksCase):

    def test_adds_only_no_sign(self):
        r = self.run_case({"db/migrations/0001.sql": "CREATE TABLE o (id int);\n"},
                          {"db/migrations/0002.sql": "ALTER TABLE o ADD COLUMN note text;\n"})
        got = self.blocks(r)
        self.assertIn("DB CHECK", got)
        self.assertNotIn("OWNER SIGN", got)
        self.assertNotIn("MODULE TESTS", got)
        self.assertEqual(self.detail(r, "DB CHECK"), "db/migrations/0002.sql | owner signs: no (adds only)")

    def test_update_or_drop_signs(self):
        for body in ("UPDATE o SET note = '' WHERE note IS NULL;\n", "ALTER TABLE o DROP COLUMN old;\n",
                     "DELETE FROM o WHERE id = 1;\n", "class M: operations = [RemoveField('o', 'x')]\n",
                     "def change\n  remove_column :o, :x\nend\n"):
            with self.subTest(body=body):
                TestKinds.tearDown_repo(self)
                r = self.run_case({"db/migrations/0001.sql": "CREATE TABLE o (id int);\n"},
                                  {"db/migrations/0002.sql": body})
                self.assertIn("OWNER SIGN", self.blocks(r))
                self.assertTrue(self.detail(r, "DB CHECK").startswith("db/migrations/0002.sql | owner signs: yes ("))
                self.assertIn("DB CHECK (db/migrations/0002.sql)", self.detail(r, "OWNER SIGN"))

    def test_a_removed_line_in_a_schema_signs(self):
        r = self.run_case({"prisma/schema.prisma": "model A {\n  id Int\n  old String\n}\n"},
                          {"prisma/schema.prisma": "model A {\n  id Int\n}\n"})
        self.assertIn("OWNER SIGN", self.blocks(r))


class TestDiffScan(BlocksCase):

    def findings(self, r):
        lines = r.stdout.splitlines()
        i = next(k for k, l in enumerate(lines) if l.startswith("DIFF SCAN: "))
        n = int(re.match(r"DIFF SCAN: (\d+) findings?$", lines[i]).group(1))
        got = [l.strip() for l in lines[i + 1:i + 1 + n]]
        for l in lines[i + 1:i + 1 + n]:
            self.assertTrue(l.startswith("  "), l)
        return got

    def test_clean(self):
        r = self.run_case({"src/a.js": "x()\n"}, {"src/a.js": "y()\n"})
        self.assertEqual(self.findings(r), [])

    def test_outside_scope(self):
        r = self.run_case({"src/a.js": "x()\n", "lib/b.js": "x()\n"}, {"src/a.js": "y()\n", "lib/b.js": "y()\n"},
                          extra=("--scope", "src/**"))
        self.assertEqual(self.findings(r), ["outside scope: lib/b.js"])

    def test_no_scope_no_scope_finding(self):
        r = self.run_case({"lib/b.js": "x()\n"}, {"lib/b.js": "y()\n"})
        self.assertNotIn("outside scope", r.stdout)

    def test_deleted_and_removed_tests(self):
        r = self.run_case({"tests/test_a.py": "def test_one():\n    pass\n\ndef test_two():\n    pass\n",
                           "tests/test_b.py": "def test_b():\n    pass\n"},
                          {"tests/test_a.py": "def test_one():\n    pass\n", "tests/test_b.py": None})
        got = self.findings(r)
        self.assertIn("deleted test: tests/test_b.py", got)
        self.assertIn("removed test: tests/test_a.py: test_two", got)

    def test_skipped_tests(self):
        r = self.run_case({"tests/test_a.py": "def test_one():\n    pass\n", "src/a.test.js": "it('a', f)\n"},
                          {"tests/test_a.py": "@unittest.skip('later')\ndef test_one():\n    pass\n",
                           "src/a.test.js": "it.skip('a', f)\n"})
        got = self.findings(r)
        self.assertIn("skipped test: tests/test_a.py:1", got)
        self.assertIn("skipped test: src/a.test.js:1", got)

    def test_secrets_never_print_the_value(self):
        key = "AKIA" + "ABCDEFGHIJKLMNOP"
        r = self.run_case({"src/a.py": "x = 1\n"},
                          {"src/a.py": 'x = 1\naws = "%s"\n' % key, ".env": "TOKEN=abc\n"})
        got = self.findings(r)
        self.assertTrue(any(g.startswith("secret: src/a.py:2 ") for g in got), got)
        self.assertIn("secret file: .env", got)
        self.assertNotIn(key, r.stdout)

    def test_markers_inside_strings_or_comments_are_no_findings(self):
        # the scanner's own pattern table and a test's fixture text are data, not leftovers
        r = self.run_case({"bin/scan.py": "X = 1\n", "tests/test_x.py": "A = 1\n"},
                          {"bin/scan.py": 'X = 1\nMARKERS = ("console.log(", "debugger", "breakpoint()")\n'
                                          "# never leave a breakpoint() in\n",
                           "tests/test_x.py": "A = 1\nFIXTURE = \"it.skip('a', f)\"\n"})
        self.assertEqual(self.findings(r), [])

    def test_debug_leftovers_not_in_tests(self):
        r = self.run_case({"src/a.js": "x()\n", "src/a.test.js": "it('a')\n", "app/b.py": "x = 1\n"},
                          {"src/a.js": "x()\nconsole.log(x)\ndebugger\n", "src/a.test.js": "it('a')\nconsole.log(1)\n",
                           "app/b.py": "x = 1\nbreakpoint()\n"})
        got = self.findings(r)
        self.assertIn("debug leftover: src/a.js:2 console.log(", got)
        self.assertIn("debug leftover: src/a.js:3 debugger", got)
        self.assertIn("debug leftover: app/b.py:2 breakpoint()", got)
        self.assertFalse(any("a.test.js" in g for g in got), got)


    def rubbish(self, path, added):
        r = self.run_case({path: "X = 1\n"}, {path: "X = 1\n" + added})
        return [g for g in self.findings(r) if g.startswith(("word-check test", "count pin"))]

    def flags(self, path, lines, want):
        """want = [(index in lines, 'word-check test' | 'count pin')]; the file has one line before the added ones."""
        got = self.rubbish(path, "\n".join(lines) + "\n")
        self.assertEqual(got, ["%s: %s:%d" % (k, path, i + 2) for i, k in want])

    def test_a_py_word_check_is_flagged(self):
        self.flags("tests/test_a.py", [
            "def test_a(self):", '    self.assertIn("never", read("PRINCIPLES.md"))',
            '    text = read("rules/tests.md")', "    self.assertIn('x', text)"],
            [(1, "word-check test"), (3, "word-check test")])

    def test_a_py_count_pin_on_a_doc_or_a_table_is_flagged(self):
        self.flags("tests/test_a.py", [
            "def test_a(self):", '    text = read("rules/tests.md")',
            '    self.assertEqual(len(re.findall(r"^- ", text, re.M)), 12)', "    assert len(RULES) == 7",
            '    self.assertEqual(text.count("- "), 42)', "    self.assertEqual(len(text.splitlines()), 120)",
            '    self.assertEqual(len(mod.TABLE), 42, "msg")', "    self.assertEqual(42, len(RULES))"],
            [(2, "count pin"), (3, "count pin"), (4, "count pin"), (5, "count pin"), (6, "count pin"),
             (7, "count pin")])

    def test_a_js_contain_on_a_md_is_flagged(self):
        self.flags("src/doc.test.js", [
            "const md = fs.readFileSync('README.md', 'utf8');",
            "it('a', () => { expect(md).toContain('never'); });",
            "const lines = md.split('\\n');", "it('b', () => { expect(lines.length).toBe(17); });"],
            [(1, "word-check test"), (3, "count pin")])

    def test_a_dart_contains_on_a_doc_is_flagged(self):
        self.flags("test/doc_test.dart", [
            "final doc = File('docs/guide.md').readAsStringSync();",
            "void main() { test('a', () { expect(doc, contains('never')); }); }",
            "final lines = doc.split('\\n');",
            "void m2() { test('b', () { expect(lines.length, 5); }); }",
            "void m3() { test('c', () { expect(doc.contains('x'), isTrue); }); }"],
            [(1, "word-check test"), (3, "count pin"), (4, "word-check test")])

    def test_misses_the_review_found_are_flagged(self):
        self.flags("tests/test_a.py", [
            "def setUp(self):", '    self.text = read("PRINCIPLES.md")', "",
            "def test_a(self):", '    self.assertIn(PHRASE, self.text)',
            '    self.assertRegex(self.text, r"never")', '    assert "never" in self.text',
            '    self.assertTrue("never" in self.text)'],
            [(4, "word-check test"), (5, "word-check test"), (6, "word-check test"), (7, "word-check test")])
        self.flags("tests/test_a.py", [
            'DOC = ROOT / "PRINCIPLES.md"', "", "def test_a(self):", '    self.assertIn("never", DOC.read_text())',
            '    with open("PRINCIPLES.md") as f:', "        text = f.read()", '    self.assertIn("never", text)'],
            [(3, "word-check test"), (6, "word-check test")])
        self.flags("src/doc.test.ts", ["import md from '../README.md?raw';", "it('a', () => expect(md).toContain('x'));"],
                   [(1, "word-check test")])

    def test_self_read_of_a_doc_is_flagged(self):
        self.flags("tests/test_a.py", [
            "def test_a(self):", '    self.assertIn("doc_folders", self.read("rules", "setup.md"))',
            '    text = self.read("rules", "setup.md")', '    self.assertIn("x", text)',
            '    self.assertIn("y", self.read_doc("README.md"))', '    self.assertIn("z", self.read("PRINCIPLES.md"))'],
            [(1, "word-check test"), (3, "word-check test"), (4, "word-check test"), (5, "word-check test")])
        self.flags("tests/test_a.py", ["def test_a(self):", '    self.assertIn("doc_folders", self.read("rules", "setup"))'],
                   [(1, "word-check test")])

    def test_a_keep_reason_clears_the_flag(self):
        self.flags("tests/test_a.py", [
            'text = read("rules/tests.md")', "# keep: the gate parses this phrase", 'self.assertIn("x", text)',
            "self.assertEqual(len(RULES), 42)  # keep: the table size is the contract"], [])
        self.flags("src/doc.test.js", ["const md = fs.readFileSync('README.md');",
                                       "expect(md).toContain('x'); // keep: the loader reads this"], [])

    def test_a_behaviour_assert_is_not_flagged(self):
        self.flags("tests/test_a.py", ["def test_a(self):", "    out = run_gate()", '    self.assertIn("GATE PASS", out)',
                                       "    self.assertEqual(len(out), 1)"], [])

    def test_a_bare_rules_skills_agents_word_is_no_doc(self):
        py, ts, dart = "tests/test_a.py", "tests/a.test.ts", "test/a_test.dart"
        cases = [
            (py, ["def test_a(self):", '    data = load_fixture("agents")', '    self.assertIn("alice", data)']),
            (py, ["def test_a(self):", '    self.assertIn("approve", load_permissions(role, "agents"))']),
            (ts, ["it('a', () => {", "  const d = loadFixture('agents')", "  expect(d).toContain('alice')", "})"]),
            (ts, ["it('a', () => {", "  expect(readConfig('rules')).toContain('x')", "})"]),
            (dart, ["test('a', () {", "  final j = loadJson('rules');", "  expect(j, contains('x'));", "});"]),
        ]
        for path, lines in cases:
            with self.subTest(lines=lines):
                self.assertEqual(self.rubbish(path, "\n".join(lines) + "\n"), [])

    def test_a_bare_word_with_a_path_part_after_it_is_still_a_doc(self):
        self.flags("tests/test_a.py", [
            "def test_a(self):", '    self.assertIn("x", read("rules", "setup.md"))',
            '    t = self.read("skills", "init", "SKILL.md")', '    self.assertIn("y", t)'],
            [(1, "word-check test"), (3, "word-check test")])

    def test_load_of_a_doc_name_is_a_read_whatever_follows(self):
        self.flags("tests/test_a.py", [
            "def test_a(self):", '    t = load_text("PRINCIPLES.md", enc)', '    self.assertIn("never", t)'],
            [(2, "word-check test")])

    def test_load_with_a_doc_path_built_from_parts_is_a_read(self):
        self.flags("tests/test_a.py", [
            "def test_a(self):", '    t = load_text(ROOT, "rules/" + name)', '    self.assertIn("never", t)'],
            [(2, "word-check test")])
        self.flags("tests/a.test.ts", [
            "it('a', () => {", "  const t = loadText(dir, 'docs/guide.md' + suffix);", "  expect(t).toContain('x');", "});"],
            [(2, "word-check test")])
        self.flags("tests/a.test.ts", [
            "it('a', () => {", "  const t = loadText(dir, `rules/${name}`);", "  expect(t).toContain('x');", "});"],
            [(2, "word-check test")])

    def test_a_bare_word_in_a_path_join_is_still_a_doc(self):
        self.flags("tests/test_a.py", [
            'RULES = os.path.join(ROOT, "rules")', "def test_a(self):",
            "    text = open(os.path.join(RULES, name)).read()", '    self.assertIn("never", text)'],
            [(3, "word-check test")])
        self.flags("tests/a.test.ts", [
            "const RULES = join(__dirname, '..', 'rules');", "it('a', () => {",
            "  const t = readFileSync(join(RULES, f), 'utf8');", "  expect(t).toContain('x');", "});"],
            [(3, "word-check test")])
        self.flags("tests/test_a.py", [
            'RULES = ROOT.joinpath("rules")', "def test_a(self):",
            "    text = (RULES / name).read_text()", '    self.assertIn("never", text)'],
            [(3, "word-check test")])
        self.flags("tests/test_a.py", [
            'RULES = os.path.join(os.path.dirname(__file__), "..", "rules")', "def test_a(self):",
            "    text = open(os.path.join(RULES, name)).read()", '    self.assertIn("never", text)'],
            [(3, "word-check test")])
        self.flags("tests/a.test.ts", [
            "const RULES = path.resolve(__dirname, '..', 'rules');", "it('a', () => {",
            "  const t = readFileSync(path.join(RULES, f), 'utf8');", "  expect(t).toContain('x');", "});"],
            [(3, "word-check test")])

    def test_load_of_a_template_name_is_a_render(self):
        py = "tests/test_a.py"
        for first in ("index.html", "mail.hbs", "page.j2"):
            with self.subTest(first=first):
                got = self.rubbish(py, "\n".join(["def test_a(self):", '    t = load_template("%s", ctx)' % first,
                                                  '    self.assertIn("Hi", t)']) + "\n")
                self.assertEqual(got, [])

    def test_real_behaviour_asserts_are_not_flagged(self):
        py = "tests/test_a.py"
        cases = [
            (py, ["def test_a(self):", '    out = subprocess.run(["bin/x"], capture_output=True, text=True).stdout',
                  '    self.assertIn("GATE PASS", out)']),
            (py, ["def test_a(self):", '    r = client.get("/api/x")', '    self.assertIn("id", r.json())']),
            (py, ["def test_a(self):", '    out = run_gate(["--file", "agent_state.md"])', '    self.assertIn("PASS", out)']),
            (py, ["def test_a(self):", '    self.write("notes.md", "x")', "    out = load_notes(self.tmp)",
                  '    self.assertIn("x", out)']),
            (py, ["def test_a(self):", '    html = render("index.html")', '    self.assertIn("<h1>Hi</h1>", html)']),
            (py, ["def test_a(self):", "    files = export(self.tmp)", "    self.assertEqual(len(files), 2)"]),
            (py, ["def test_a(self):", "    rows = fetch_rows(db)", "    self.assertEqual(len(rows), 3)"]),
            (py, ["def test_a(self):", "    lines = out.splitlines()", "    self.assertEqual(len(lines), 2)"]),
            (py, ["def test_a(self):", "    entries = ledger.post(inv)", "    assert len(entries) == 2"]),
            (py, ["def test_a(self):", "    line_items = invoice.lines", "    self.assertEqual(len(line_items), 3)"]),
            (py, ["def test_a(self):", "    profiles = list_profiles()", "    self.assertEqual(len(profiles), 3)"]),
            (py, ["def test_doc(self):", '    text = read("README.md")', '    self.assertEqual(text, "x")', "",
                  "def test_cli(self):", '    text = run_cli("status")', '    self.assertIn("GATE PASS", text)']),
            (py, ["def test_a(self):", '    r = self.run_case({"docs/a.md": "already done"})',
                  '    self.assertIn("DIFF SCAN", r.stdout)']),
            (py, ["def test_a(self):", '    payload = {"path": "docs/a.md"}', "    out = post(payload)",
                  '    self.assertIn("ok", out)']),
            (py, ["def test_parse(self):", '    md = open("fixtures/in.md").read()', "    html = to_html(md)",
                  '    self.assertIn("<h1>", html)']),
            (py, ["def test_parse(self):", '    md = open("fixtures/in.md").read()', '    self.assertIn("<h1>", to_html(md))']),
            (py, ["def test_cli(self):", '    r = self.run_cli(["--doc", "README.md"], payload=1)',
                  '    self.assertIn("GATE PASS", r.stdout)', "", "def test_other(self):", "    out = gate()",
                  '    self.assertIn("DONE", out)']),
            (py, ["def test_a(self):", '    text = read("README.md")', "    text = run_cli(text)",
                  '    self.assertIn("GATE PASS", text)']),
            ("src/a.test.tsx", ["render(<App/>);", "expect(screen.getByText('Welcome')).toBeInTheDocument();",
                                "expect(container.innerHTML).toContain('Welcome');"]),
            ("src/a.test.ts", ["const res = await request(app).get('/api/x');", "expect(res.text).toContain('ok');"]),
            ("src/a.test.ts", ["const html = await page.content(); // loads index.html",
                               "expect(html).toContain('Welcome');"]),
            ("src/a.test.ts", ["await page.goto('http://localhost/index.html');",
                               "expect(await page.content()).toContain('Welcome');"]),
            ("src/a.test.ts", ["const r = await upload({ file: 'notes.md', thread: 1 });",
                               "expect(r.body).toContain('saved');"]),
            ("src/a.test.ts", ["const files = await upload(['a.png','b.png']);", "expect(files).toHaveLength(2);"]),
            ("src/a.test.ts", ["const lineItems = buildInvoice(x).lines;", "expect(lineItems.length).toBe(3);"]),
            ("test/w_test.dart", ["await tester.pumpWidget(App());", "expect(find.text('Welcome'), findsOneWidget);"]),
            ("test/w_test.dart", ["final files = await exportAll();", "expect(files.length, 2);"]),
            ("test/w_test.dart", ["final f = File('test/fixtures/sample.html').readAsStringSync();",
                                  "final parsed = parse(f);", "expect(parsed.title, contains('Sample'));"]),
            (py, ["def test_parse(self):", '    md = open("fixtures/in.md").read()', "    self.assertEqual(len(parse(md)), 3)"]),
            (py, ["def test_parse(self):", '    md = open("fixtures/in.md").read()',
                  "    self.assertEqual(len(to_html(md).splitlines()), 4)"]),
            ("src/a.test.ts", ["const md = readFileSync('test/fixtures/sample.md', 'utf8');",
                               "it('h', () => { expect(parse(md).headings).toHaveLength(3); });"]),
            ("test/w_test.dart", ["final md = File('test/fixtures/sample.md').readAsStringSync();",
                                  "void m() { test('h', () { expect(parseMarkdown(md).length, 3); }); }"]),
            (py, ["def test_a(self):", '    self.assertOk(self.run_tool(self.workdir))',
                  '    text = open(os.path.join(self.workdir, "AGENTS.md")).read()', '    self.assertIn("x", text)']),
            (py, ["def test_a(self):", '    out = os.path.join(workDir, "page.html")', "    page = open(out).read()",
                  '    self.assertIn("x", page)']),
            (py, ["def test_a(self):", '    tpl = open("app/templates/invoice.html").read()', "    out = render(tpl)",
                  '    self.assertIn("INV-1", out)']),
            (py, ["def test_a(self):", '    snippet = open("tests/fixtures/email_body.html").read()',
                  "    self.assertIn(snippet, render_email(inv))"]),
            (py, ["def test_a(self):", '    snippet = open("tests/fixtures/email_body.html").read()',
                  "    self.assertIn(snippet, out)"]),
            (py, ["class A(T):", "    def setUp(self):", '        self.text = read("README.md")', "",
                  "class B(T):", "    def test_b(self):", '        self.assertIn("x", self.text)']),
            ("src/a.test.ts", ["it('t', async () => {", "  const html = await templateService.load('invoice.html', data);",
                               "  expect(html).toContain('INV-1');", "});"]),
        ]
        for path, lines in cases:
            with self.subTest(lines=lines):
                self.flags(path, lines, [])

    def test_a_fixture_string_and_a_moved_line_are_not_flagged(self):
        self.flags("tests/test_a.py", ['FIX = "self.assertEqual(len(RULES), 42)"'], [])
        r = self.run_case({"tests/test_a.py": "self.assertEqual(len(RULES), 42)\nY = 1\n"},
                          {"tests/test_a.py": "Y = 1\nself.assertEqual(len(RULES), 42)\n"})
        self.assertFalse([g for g in self.findings(r) if g.startswith("count pin")])


class TestReviewDbSign(BlocksCase):
    """Defect 8: unsure = sign. A migration signs unless it only adds."""

    def sign_of(self, path, body):
        TestKinds.tearDown_repo(self)
        r = self.run_case({"seed.txt": "x\n"}, {path: body})
        self.assertIn("DB CHECK", self.blocks(r), r.stdout)
        return "OWNER SIGN" in self.blocks(r)

    def test_removals_and_changes_sign(self):
        for path, body in (
                ("db/migrate/20261125_a.js", "await queryInterface.removeColumn('users', 'email')\n"),
                ("db/migrate/20261125_b.js", "await queryInterface.changeColumn('users', 'email', {})\n"),
                ("db/migrate/20261125_c.js", "await queryInterface.bulkDelete('users', null, {})\n"),
                ("database/migrations/2026_11_25_d.php", "Schema::dropIfExists('users');\n"),
                ("priv/repo/migrations/20261125_e.exs", "alter table(:users) do\n  remove :email\nend\n"),
                ("db/migrate/20261125_f.rb", "def change\n  remove_reference :orders, :user\nend\n"),
                ("db/migrate/20261125_g.rb", "def change\n  remove_timestamps :orders\nend\n"),
                ("migrations/20261125_h.js", "db.users.updateMany({}, {$set: {a: 1}})\n"),
                ("Migrations/20261125_DropEmail.cs", "migrationBuilder.DropColumn(name: \"Email\", table: \"Users\");\n")):
            with self.subTest(path=path):
                self.assertTrue(self.sign_of(path, body))

    def test_adds_only_do_not_sign(self):
        for path, body in (
                ("db/migrations/0002.sql", "ALTER TABLE o ADD COLUMN note text;\nCREATE INDEX o_note ON o (note);\n"),
                ("db/migrate/20261125_add_note.rb",
                 "class AddNote < ActiveRecord::Migration[7.0]\n  def change\n    add_column :orders, :note, :string\n"
                 "  end\nend\n"),
                ("app/migrations/0002_note.py",
                 "from django.db import migrations, models\n\nclass Migration(migrations.Migration):\n"
                 "    dependencies = [('app', '0001')]\n    operations = [\n"
                 "        migrations.AddField(model_name='order', name='note', field=models.TextField(null=True)),\n"
                 "    ]\n")):
            with self.subTest(path=path):
                self.assertFalse(self.sign_of(path, body))


class TestReviewDbSignAdds(TestReviewDbSign):
    """Re-check defect H: the owner signs only when a migration changes or removes data or columns.
    Comments are skipped first, down()/downgrade()/Down() bodies are ignored, common add forms are adds."""

    def test_generated_add_migrations_do_not_sign(self):
        for path, body in (
                ("prisma/migrations/20261125_add_email/migration.sql",
                 '-- AlterTable\nALTER TABLE "User" ADD COLUMN "email" TEXT;\n'),
                ("src/migrations/1700000000000-AddEmail.ts",
                 "export class AddEmail1700000000000 implements MigrationInterface {\n"
                 "    public async up(queryRunner: QueryRunner): Promise<void> {\n"
                 '        await queryRunner.query(`ALTER TABLE "user" ADD "email" character varying`);\n'
                 "    }\n"
                 "    public async down(queryRunner: QueryRunner): Promise<void> {\n"
                 '        await queryRunner.query(`ALTER TABLE "user" DROP COLUMN "email"`);\n'
                 "    }\n}\n"),
                ("app/migrations/0003_email.py",
                 "from django.db import migrations, models\n\n\nclass Migration(migrations.Migration):\n\n"
                 "    dependencies = [\n        ('app', '0002'),\n    ]\n\n    operations = [\n"
                 "        migrations.AddField(\n            model_name='user',\n            name='email',\n"
                 "            field=models.EmailField(blank=True, max_length=254),\n        ),\n    ]\n"),
                ("db/migrations/20261125_email.js",
                 "exports.up = function(knex) {\n  return knex.schema.alterTable('users', function(table) {\n"
                 "    table.string('email');\n  });\n};\n\nexports.down = function(knex) {\n"
                 "  return knex.schema.alterTable('users', function(table) {\n    table.dropColumn('email');\n"
                 "  });\n};\n"),
                ("Migrations/20261125_AddEmail.cs",
                 "public partial class AddEmail : Migration\n{\n    protected override void Up(MigrationBuilder migrationBuilder)\n"
                 "    {\n        migrationBuilder.AddColumn<string>(\n            name: \"Email\",\n"
                 "            table: \"Users\",\n            nullable: true);\n    }\n\n"
                 "    protected override void Down(MigrationBuilder migrationBuilder)\n    {\n"
                 "        migrationBuilder.DropColumn(\n            name: \"Email\",\n            table: \"Users\");\n"
                 "    }\n}\n")):
            with self.subTest(path=path):
                self.assertFalse(self.sign_of(path, body))

    def test_a_prisma_schema_field_add_does_not_sign(self):
        TestKinds.tearDown_repo(self)
        r = self.run_case({"prisma/schema.prisma": "model User {\n  id Int @id\n}\n"},
                          {"prisma/schema.prisma": "model User {\n  id Int @id\n  email String?\n}\n"})
        self.assertIn("DB CHECK", self.blocks(r))
        self.assertNotIn("OWNER SIGN", self.blocks(r))

    def test_a_drop_in_up_still_signs(self):
        body = ("exports.up = function(knex) {\n  return knex.schema.alterTable('users', function(table) {\n"
                "    table.dropColumn('email');\n  });\n};\n")
        self.assertTrue(self.sign_of("db/migrations/20261125_drop.js", body))


class TestReviewDodges(BlocksCase):
    """Defects 9 and 10: dependency lists, a capitalised Migrations folder, data scripts."""

    def kind(self, before, after, path, conf=None):
        TestKinds.tearDown_repo(self)
        r = self.run_case(before, after, conf)
        return self.files(r)[path][0], r

    def test_more_dependency_lists(self):
        for path in ("requirements/prod.txt", "composer.json", "setup.py", "setup.cfg"):
            with self.subTest(path=path):
                k, r = self.kind({path: "a==1\n"}, {path: "a==2\n"}, path)
                self.assertEqual(k, "deps")
                self.assertIn("OWNER SIGN", self.blocks(r))

    def test_a_capitalised_migrations_folder(self):
        k, r = self.kind({"seed.txt": "x\n"}, {"Migrations/20261125_AddNote.cs": "migrationBuilder.AddColumn();\n"},
                         "Migrations/20261125_AddNote.cs")
        self.assertIn("migration", k.split("+"))
        self.assertIn("DB CHECK", self.blocks(r))

    def test_multi_line_sql_in_a_script(self):
        body = 'cur.execute("""\n    UPDATE accounts\n    SET balance = 0\n    WHERE id = 5\n""")\n'
        k, r = self.kind({"seed.txt": "x\n"}, {"scripts/fix_balance.py": body}, "scripts/fix_balance.py")
        self.assertEqual(k, "data-script")
        self.assertIn("OWNER SIGN", self.blocks(r))

    def test_orm_bulk_writes_in_task_folders(self):
        for path, body in (("lib/tasks/fix.rake", "Account.where(x: 1).update_all(balance: 0)\n"),
                           ("tools/clean.js", "await db.collection('a').deleteMany({})\n"),
                           ("app/management/commands/fix.py", "Order.objects.filter(a=1).delete()\n")):
            with self.subTest(path=path):
                k, _ = self.kind({"seed.txt": "x\n"}, {path: body}, path)
                self.assertEqual(k, "data-script")

    def test_a_dict_update_is_no_data_script(self):
        k, _ = self.kind({"seed.txt": "x\n"}, {"scripts/report.py": "rows.update({'a': 1})\nprint(rows)\n"},
                         "scripts/report.py")
        self.assertEqual(k, "code")


class TestReviewCorePaths(BlocksCase):
    """Defect 11: one bad core_paths item must not drop the others (fail closed)."""

    def test_the_good_items_stay(self):
        r = self.run_case({"src/auth/login.py": "x = 1\n"}, {"src/auth/login.py": "x = 2\n"},
                          conf="core_paths=src/auth/,Payment Service/\n")
        self.assertIn("CORE REVIEW", self.blocks(r))
        self.assertIn("Payment Service/", r.stderr)


class TestThisRepoCorePaths(BlocksCase):
    """core-paths-start-scripts (rules/checks.md, the launched reviewer): this repo's real core_paths plans CORE
    REVIEW for the start, publish and delete scripts, and every entry names a tracked file."""

    def core(self):
        with open(os.path.join(ROOT, "agent_repo.conf")) as fh:
            return [l.strip() for l in fh if l.startswith("core_paths=")][0]

    def test_the_real_core_paths_plan_core_review(self):
        hit = [".claude/settings.json", "bin/agent-init.sh", "bin/agent-promote.sh", "bin/agent-start.sh",
               "bin/agent_cleanup.py", "bin/agent_nightly.py"]
        paths = hit + ["bin/agent_city.py", "guide/page.md"]
        r = self.run_case(dict((p, "x = 1\n") for p in paths), dict((p, "x = 2\n") for p in paths),
                          conf=self.core() + "\n")
        self.assertEqual(self.detail(r, "CORE REVIEW"), ", ".join(hit))

    def test_every_hook_script_is_a_core_path(self):
        sys.path.insert(0, BIN)
        import agent_level
        with open(os.path.join(ROOT, "hooks", "hooks.json")) as fh:
            hooks = json.load(fh)["hooks"]
        scripts = set()
        for entries in hooks.values():
            for entry in entries:
                for hook in entry["hooks"]:
                    scripts.update(re.findall(r"bin/[\w.-]+\.(?:sh|py)", hook["command"].replace('"', "")))
        self.assertIn("bin/agent-start.sh", scripts)
        # the city's display, left out by the main manager (the ask part of agent_city.py is a later split)
        display = {"bin/agent-city-hook.sh", "bin/agent_city.py"}
        globs = agent_level.split_globs(self.core().split("=", 1)[1])
        self.assertEqual(sorted(s for s in scripts - display if agent_level.first_glob(globs, s) is None), [])

    def test_every_entry_matches_a_tracked_file(self):
        sys.path.insert(0, BIN)
        import agent_level
        tracked = subprocess.run(["git", "-C", ROOT, "ls-files"], capture_output=True, text=True,
                                 check=True).stdout.splitlines()
        globs = agent_level.split_globs(self.core().split("=", 1)[1])
        self.assertEqual([g for g in globs if not any(agent_level.glob_match(g, p) for p in tracked)], [])


class TestAcceptanceExamples(BlocksCase):
    """Section 5 of the requirement. The trigger table wins: a row's Blocks are a subset
    of what the tool prints (DIFF SCAN and GUARD run whenever they trigger), its Not run
    column is never printed."""

    def assert_case(self, r, need, never):
        got = self.blocks(r)
        for b in need:
            self.assertIn(b, got, r.stdout)
        for b in never:
            self.assertNotIn(b, got, r.stdout)
        for b in BRIEF:
            self.assertNotIn(b, got)

    def test_banner_to_toast_on_one_page(self):
        r = self.run_case({"src/pages/Orders.jsx": "<div>\n  <Banner text={saved} />\n</div>\n",
                           "src/pages/Orders.test.jsx": "render(<Orders />)\n",
                           "src/pages/Users.test.jsx": "render(<Users />)\n"},
                          {"src/pages/Orders.jsx": "<div>\n  {toast(saved)}\n</div>\n"}, conf=CONF_JS)
        self.assert_case(r, ["DIFF SCAN", "BUILD", "RELATED TESTS"], ["MODULE TESTS", "DB CHECK", "OWNER SIGN"])
        self.assertTrue(self.detail(r, "RELATED TESTS").startswith("src/pages/Orders.test.jsx | run: "))

    def test_style_change_of_a_shared_component(self):
        r = self.run_case({"src/components/Card.css": ".card{padding:4px}\n",
                           "src/components/Card.test.jsx": "render(<Card />)\n",
                           "src/pages/Home.test.jsx": "render(<Card />)\n"},
                          {"src/components/Card.css": ".card{padding:8px}\n"}, conf=CONF_JS)
        self.assert_case(r, ["DIFF SCAN", "BUILD", "RELATED TESTS"], ["MODULE TESTS", "OWNER SIGN"])
        self.assertNotIn("Home.test.jsx", self.detail(r, "RELATED TESTS"))

    def test_wording_in_locale_values(self):
        r = self.run_case({"src/locales/en.json": '{"title": "Monthly report"}\n',
                           "tests/tree.test.js": "walk()\n",
                           "tests/report.test.js": "expect(t).toBe('Monthly report')\n"},
                          {"src/locales/en.json": '{"title": "Report of the month"}\n'}, conf=CONF_JS)
        self.assert_case(r, ["DIFF SCAN", "RELATED TESTS", "GUARD TESTS"], ["BUILD", "MODULE TESTS"])

    def test_new_export_column_one_feature(self):
        r = self.run_case({"src/export/csv.js": "cols = ['a']\n",
                           "src/export/csv.test.js": "require('./csv')\n"},
                          {"src/export/csv.js": "cols = ['a', 'b']\nrow.b = total(x)\n"}, conf=CONF_JS)
        self.assert_case(r, ["BUILD", "RELATED TESTS"], ["MODULE TESTS", "OWNER SIGN"])

    def test_a_shared_validator_changes(self):
        conf = CONF_JS + "group.src/orders=npm run test:orders\n"
        r = self.run_case({"src/lib/validator.js": "max = 10\n",
                           "src/lib/validator.test.js": "require('./validator')\n",
                           "src/orders/form.js": "require('../lib/validator')\n"},
                          {"src/lib/validator.js": "max = 20\n"}, conf=conf)
        self.assert_case(r, ["BUILD", "RELATED TESTS", "MODULE TESTS"], ["OWNER SIGN"])
        self.assertEqual(self.detail(r, "MODULE TESTS"), "src/orders | run: npm run test:orders")

    def test_migration_that_only_adds_a_column(self):
        r = self.run_case({}, {"db/migrations/0002.sql": "ALTER TABLE o ADD COLUMN note text;\n"}, conf=CONF_JS)
        self.assert_case(r, ["DB CHECK"], ["OWNER SIGN", "MODULE TESTS"])

    def test_migration_with_update_or_drop(self):
        r = self.run_case({}, {"db/migrations/0003.sql": "UPDATE o SET a = 1;\nALTER TABLE o DROP COLUMN b;\n"},
                          conf=CONF_JS)
        self.assert_case(r, ["DB CHECK", "OWNER SIGN"], [])

    def test_script_that_fixes_live_data(self):
        r = self.run_case({}, {"scripts/fix_totals.py": 'db.execute("UPDATE invoices SET total = 0 WHERE id = 7")\n'},
                          conf=CONF_JS)
        self.assert_case(r, ["DATA CHECK", "OWNER SIGN"], ["RELATED TESTS", "GUARD TESTS"])

    def test_data_script_comment_edit_plans_no_data_check_or_sign(self):   # level-data-comments
        conf = "data_scripts=apps/plus-api/scripts/**\n" + CONF_JS
        path = "apps/plus-api/scripts/fix.ts"
        r = self.run_case({path: "// a\nrun(1);\n"}, {path: "// b\nrun(1);\n"}, conf=conf)
        self.assert_case(r, [], ["DATA CHECK", "OWNER SIGN"])
        r = self.run_case({path: "// a\nrun(1);\n"}, {path: "// a\nrun(2);\n"}, conf=conf)
        self.assert_case(r, ["DATA CHECK", "OWNER SIGN"], [])
        r = self.run_case({}, {"apps/plus-api/scripts/new.ts": "// c\n"}, conf=conf)
        self.assert_case(r, ["DATA CHECK"], [])

    def test_a_new_validation_limit_is_a_brief_pick(self):
        r = self.run_case({"src/a.js": "x()\n"}, {"src/a.js": "y()\n"})
        self.assertIn("REAL DATA COUNT", r.stdout.splitlines()[-1])

    def test_rule_text_in_principles(self):
        before = "# P\n\nR8. Blocks\n- a rule\n"
        r = self.run_case({"PRINCIPLES.md": before, "tests/tree.test.js": "walk()\n",
                           "tests/r8.test.js": "has('R8')\n"},
                          {"PRINCIPLES.md": before.replace("a rule", "a better rule")}, conf=CONF_JS + "related_scope=wide\n")  # fix-round-tests: section-code scan is the wide mode
        self.assert_case(r, ["RELATED TESTS", "GUARD TESTS"], ["MODULE TESTS", "BUILD"])
        self.assertTrue(self.detail(r, "RELATED TESTS").startswith("tests/r8.test.js | run: "))

    def test_banner_to_toast_stays_a_five_minute_task_on_the_budget(self):
        # kick-off answer 6: BUILD and GUARD TESTS run per task only under the 60 s budget
        files = ({"src/pages/Orders.jsx": "<Banner text={saved} />\n", "tests/tree.test.js": "walk()\n",
                  "src/pages/Orders.test.jsx": "render(<Orders />)\n"},
                 {"src/pages/Orders.jsx": "{toast(saved)}\n"})
        r = self.run_case(*files, conf=CONF_JS + "build_seconds=20\nguard_seconds=30\n")
        self.assert_case(r, ["DIFF SCAN", "BUILD", "RELATED TESTS", "GUARD TESTS"], ["MODULE TESTS"])
        self.assertFalse(any(l.startswith("NET: ") for l in r.stdout.splitlines()), r.stdout)

    def test_dependency_bump(self):
        r = self.run_case({"package.json": '{"dependencies": {"left-pad": "1.0.0"}}\n'},
                          {"package.json": '{"dependencies": {"left-pad": "1.3.0"}}\n'}, conf=CONF_JS)
        self.assert_case(r, ["MODULE TESTS", "OWNER SIGN"], [])
        self.assertIn("MODULE TESTS (package.json)", self.detail(r, "OWNER SIGN"))


def old_letter(kinds, why):
    """A kind (and its reason) read as the old letter, for the shape tests only."""
    k = set(kinds.split("+")) - {"core"}
    if k & {"deps", "migration", "schema", "ci", "data-script"}:
        return "D"
    if "code" in k:
        return "B" if "component file" in why else "C"
    if "style" in k:
        return "B" if why == "style file" or "new prop value" in why else "A"
    if "asset" in k:
        return "B"
    return "A"


def core_paths_of(stdout):
    """The files the tool marks as core (kind ends with +core)."""
    out = set()
    for line in stdout.splitlines():
        m = FILE_LINE.match(line)
        if m and "core" in m.group(2).split("+"):
            out.add(m.group(1))
    return out


class LevelCase(LevelBase):
    script = "agent-level.sh"

    def git(self, *args, cwd=None):
        return subprocess.run(["git", "-C", cwd or self.repo.dir] + list(args), check=True,
                              capture_output=True, text=True).stdout.strip()

    def put(self, files, cwd=None):
        """files: path -> text (str), bytes, or None (delete)."""
        for rel, body in files.items():
            full = os.path.join(cwd or self.repo.dir, rel)
            if body is None:
                os.remove(full)
                continue
            os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
            mode = "wb" if isinstance(body, bytes) else "w"
            with open(full, mode) as fh:
                fh.write(body)

    def commit(self, msg="change", cwd=None):
        self.git("add", "-A", cwd=cwd)
        self.git("commit", "-q", "--allow-empty", "-m", msg, cwd=cwd)

    def base(self, files=None, conf=None):
        """The base commit, tagged "base". conf: agent.conf keys, set before it."""
        for key, value in (conf or {}).items():
            self.repo.set_conf(key, value)
        self.put(files or {})
        self.commit("base")
        self.git("tag", "-f", "base")

    def check(self, *extra, cwd=None, base="base"):
        args = ["check"] + (["--base", base] if base else []) + list(extra)
        return run_level(self, args, cwd or self.repo.cwd, self.repo._env(None))

    def ok(self, *extra, **kw):
        r = self.check(*extra, **kw)
        self.assertEqual(r.returncode, 0, "exit %d\n%s\n%s" % (r.returncode, r.stdout, r.stderr))
        return r

    def tearDown_repo(self):
        # a fresh project for the next subTest
        self.repo.cleanup()
        from scripthelp import ScriptRepo
        self.repo = LevelRepo()
        self.addCleanup(self.repo.cleanup)

    def required(self, r):
        """The old letters of all files, joined like the old REQUIRED TYPE (A when none)."""
        first = r.stdout.splitlines()[0] if r.stdout else ""
        self.assertTrue(first.startswith("BLOCKS: "), r.stdout + r.stderr)
        return "+".join(sorted({v[0] for v in self.files(r).values()}) or ["A"])

    def files(self, r):
        """path -> (old letter, reason) of the FILE lines."""
        out = {}
        for line in r.stdout.splitlines()[1:]:
            m = FILE_LINE.match(line)
            if m:
                out[m.group(1)] = (old_letter(m.group(2), m.group(3)), m.group(3))
        return out

    def one(self, files_before, files_after, path, conf=None, extra=()):
        """Base, change, check: (required level, level of path, reason of path)."""
        self.base(files_before, conf)
        self.put(files_after)
        r = self.ok(*extra)
        got = self.files(r)
        self.assertIn(path, got, r.stdout)
        return self.required(r), got[path][0], got[path][1]


class TestTheScript(LevelCase):

    def test_both_files_exist_and_the_shell_one_runs(self):
        self.assertTrue(os.access(os.path.join(BIN, "agent-level.sh"), os.X_OK))
        self.assertTrue(os.path.exists(os.path.join(BIN, "agent_level.py")))

    def test_no_changes(self):
        self.base({"src/app.js": 'const a = "x";\n'})
        r = self.ok()
        self.assertEqual(r.stdout.splitlines()[0], "BLOCKS: PR REVIEW, DIFF SCAN")
        self.assertIn("no changes", r.stdout.splitlines())
        self.assertEqual(self.files(r), {})

    def test_one_line_per_file_sorted_after_the_type(self):
        self.base({"b/two.js": 'x("a");\n', "a/one.md": "hello\n", "c/s.css": "a{}\n"})
        self.put({"b/two.js": 'x("b");\n', "a/one.md": "hello you\n", "c/s.css": "b{}\n"})
        r = self.ok()
        lines = r.stdout.splitlines()
        self.assertEqual(self.required(r), "A+B+C")      # section 44 F10: x("a") -> x("b") in a .js file is code
        paths = [FILE_LINE.match(l).group(1) for l in lines[1:] if FILE_LINE.match(l)]
        self.assertEqual(paths, ["a/one.md", "b/two.js", "c/s.css"])

    def test_usage_errors_exit_2_with_one_stderr_line(self):
        self.base({"src/app.js": "x\n"})
        for args in (["check"], ["check", "--base"], ["check", "--base", "no-such-ref"],
                     ["check", "--base", "base", "--declared"],
                     ["lower", "--base", "base"], []):
            with self.subTest(args=args):
                r = self.repo.run("agent-level.sh", *args)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertEqual(r.stdout, "")
                self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)


class TestLevelZero(LevelCase):

    def test_a_string_literal(self):
        need, lvl, why = self.one({"src/app.js": 'const title = "Hello";\n'},
                                  {"src/app.js": 'const title = "Hello there";\n'}, "src/app.js")
        self.assertEqual((need, lvl), ("C", "C"))   # check-blocks section 44 F10: a string literal in a code file is code

    def test_a_single_quoted_string_in_python(self):
        need, lvl, why = self.one({"app/views.py": "def f():\n    flash('Saved')\n"},
                                  {"app/views.py": "def f():\n    flash('Stored, thanks')\n"},
                                  "app/views.py")
        self.assertEqual((need, lvl), ("C", "C"))   # check-blocks section 44 F10: a string literal in a code file is code

    def test_markup_text_between_tags(self):
        need, lvl, why = self.one({"src/Home.jsx": "export const Home = () => (\n  <h1>Welcome</h1>\n);\n"},
                                  {"src/Home.jsx": "export const Home = () => (\n  <h1>Welcome back</h1>\n);\n"},
                                  "src/Home.jsx")
        self.assertEqual((need, lvl), ("A", "A"))
        self.assertIn("text change", why)

    def test_a_text_attribute(self):
        need, lvl, why = self.one({"src/Logo.jsx": '<img src={logo} alt="Logo" />\n'},
                                  {"src/Logo.jsx": '<img src={logo} alt="Company logo" />\n'},
                                  "src/Logo.jsx")
        self.assertEqual((need, lvl), ("A", "A"))
        self.assertIn("text change", why)

    def test_a_hex_colour_in_a_string(self):
        need, lvl, why = self.one({"src/Badge.jsx": 'const tint = "#1e88e5";\n'},
                                  {"src/Badge.jsx": 'const tint = "#43a047";\n'}, "src/Badge.jsx")
        self.assertEqual((need, lvl), ("A", "A"))
        self.assertIn("colour change", why)

    def test_a_colour_attribute_is_a_colour_not_a_prop(self):
        need, lvl, why = self.one({"src/Badge.jsx": '<Badge color="#1e88e5" />\n'},
                                  {"src/Badge.jsx": '<Badge color="#43a047" />\n'}, "src/Badge.jsx")
        self.assertEqual((need, lvl), ("A", "A"))
        self.assertIn("colour change", why)

    def test_a_dart_colour(self):
        need, lvl, why = self.one({"lib/badge.dart": "final c = Container(color: Color(0xFF1E88E5));\n"},
                                  {"lib/badge.dart": "final c = Container(color: Color(0xFF43A047));\n"},
                                  "lib/badge.dart")
        self.assertEqual((need, lvl), ("A", "A"))
        self.assertIn("colour change", why)

    def test_a_flutter_named_colour(self):
        need, lvl, why = self.one({"lib/badge.dart": "final c = Container(color: Colors.blue);\n"},
                                  {"lib/badge.dart": "final c = Container(color: Colors.green[700]);\n"},
                                  "lib/badge.dart")
        self.assertEqual((need, lvl), ("A", "A"))
        self.assertIn("colour change", why)

    def test_rgb_and_rgba(self):
        need, lvl, why = self.one({"src/chart.js": "ctx.fillStyle = 'rgb(30, 136, 229)';\n"},
                                  {"src/chart.js": "ctx.fillStyle = 'rgba(67, 160, 71, 0.8)';\n"},
                                  "src/chart.js")
        self.assertEqual((need, lvl), ("A", "A"))
        self.assertIn("colour change", why)

    def test_a_prop_value_already_used_in_the_repo(self):
        need, lvl, why = self.one(
            {"src/Save.jsx": '<Button variant="primary">Save</Button>\n',
             "src/Cancel.jsx": '<Button variant="secondary">Cancel</Button>\n'},
            {"src/Save.jsx": '<Button variant="secondary">Save</Button>\n'}, "src/Save.jsx")
        self.assertEqual((need, lvl), ("A", "A"))
        self.assertIn("existing prop value", why)

    def test_a_prop_value_in_braces_already_used(self):
        need, lvl, why = self.one({"src/A.jsx": "<Gap size={3} />\n", "src/B.jsx": "<Gap size={2} />\n"},
                                  {"src/B.jsx": "<Gap size={3} />\n"}, "src/B.jsx")
        self.assertEqual((need, lvl), ("A", "A"))
        self.assertIn("existing prop value", why)

    def test_a_line_move_in_markup_asks_for_responsive(self):
        before = "<nav>\n  <Home />\n  <About />\n  <Contact />\n</nav>\n"
        after = "<nav>\n  <About />\n  <Contact />\n  <Home />\n</nav>\n"
        need, lvl, why = self.one({"src/Nav.jsx": before}, {"src/Nav.jsx": after}, "src/Nav.jsx")
        self.assertEqual((need, lvl), ("A", "A"))
        self.assertIn("line move", why)
        self.assertIn("manager: check responsive", why)

    def test_a_line_move_in_dart(self):
        before = "Column(children: [\n  title,\n  body,\n]);\n"
        after = "Column(children: [\n  body,\n  title,\n]);\n"
        need, lvl, why = self.one({"lib/page.dart": before}, {"lib/page.dart": after}, "lib/page.dart")
        self.assertEqual((need, lvl), ("A", "A"))
        self.assertIn("manager: check responsive", why)

    def test_several_shapes_in_one_file(self):
        before = ('<h1>Welcome</h1>\n' + "".join("<p>line %d</p>\n" % i for i in range(12))
                  + '<Badge color="#1e88e5" />\n')
        after = ('<h1>Welcome back</h1>\n' + "".join("<p>line %d</p>\n" % i for i in range(12))
                 + '<Badge color="#43a047" />\n')
        need, lvl, why = self.one({"src/Home.jsx": before}, {"src/Home.jsx": after}, "src/Home.jsx")
        self.assertEqual((need, lvl), ("A", "A"))
        self.assertIn("text change", why)
        self.assertIn("colour change", why)

    def test_a_text_file(self):
        need, lvl, why = self.one({"docs/guide.md": "# Guide\n\nRun it.\n"},
                                  {"docs/guide.md": "# Guide\n\nRun it twice.\n\nMore text.\n"},
                                  "docs/guide.md")
        self.assertEqual((need, lvl), ("A", "A"))
        self.assertIn("text file", why)

    def test_a_new_text_file(self):
        need, lvl, why = self.one({"docs/guide.md": "x\n"}, {"docs/faq.txt": "Q and A\n"}, "docs/faq.txt")
        self.assertEqual((need, lvl), ("A", "A"))


class TestLevelOne(LevelCase):

    def test_a_css_change(self):
        need, lvl, why = self.one({"src/card.css": ".card { padding: 4px; }\n"},
                                  {"src/card.css": ".card { padding: 8px; }\n"}, "src/card.css")
        self.assertEqual((need, lvl), ("B", "B"))
        self.assertIn("style file", why)

    def test_a_colour_in_a_css_file_is_still_a_style_file(self):
        need, lvl, why = self.one({"src/card.css": ".card { color: #ffffff; }\n"},
                                  {"src/card.css": ".card { color: #000000; }\n"}, "src/card.css")
        self.assertEqual((need, lvl), ("B", "B"))
        self.assertIn("style file", why)

    def test_a_new_scss_file(self):
        need, lvl, why = self.one({"src/app.js": "x\n"}, {"src/theme.scss": "$primary: #fff;\n"},
                                  "src/theme.scss")
        self.assertEqual((need, lvl), ("B", "B"))
        self.assertIn("style file", why)

    def test_an_asset(self):
        need, lvl, why = self.one({"assets/logo.png": b"\x89PNG\r\n\x1a\n\x00\x01"},
                                  {"assets/logo.png": b"\x89PNG\r\n\x1a\n\x00\x02\x03"},
                                  "assets/logo.png")
        self.assertEqual((need, lvl), ("B", "B"))
        self.assertIn("asset file", why)

    def test_a_prop_value_not_used_anywhere(self):
        need, lvl, why = self.one(
            {"src/Save.jsx": '<Button variant="primary">Save</Button>\n',
             "src/Cancel.jsx": '<Button variant="secondary">Cancel</Button>\n'},
            {"src/Save.jsx": '<Button variant="ghost">Save</Button>\n'}, "src/Save.jsx")
        self.assertEqual((need, lvl), ("B", "B"))
        self.assertIn("new prop value", why)


class TestLevelTwo(LevelCase):

    def code(self, before, after, path="src/app.js"):
        need, lvl, why = self.one({path: before}, {path: after}, path)
        self.assertEqual((need, lvl), ("C", "C"), why)
        return why

    def test_a_logic_change(self):
        self.assertIn("code change", self.code("const n = a + 1;\n", "const n = a + 2;\n"))

    def test_a_string_next_to_new_code(self):
        self.code('const title = "Hello";\n', 'const title = "Hello" + name;\n')

    def test_an_interpolated_string(self):
        self.code("const t = `Hi ${name}`;\n", "const t = `Hi ${user.name}`;\n")

    def test_a_dart_interpolation(self):
        self.code("final t = 'Hi $name';\n", "final t = 'Hi $user';\n", path="lib/t.dart")

    def test_an_f_string(self):
        self.code('t = f"Hi {name}"\n', 't = f"Hi {user}"\n', path="app/t.py")

    def test_an_import_path(self):
        self.code('import x from "./a";\n', 'import x from "./b";\n')

    def test_a_require_path(self):
        self.code('const x = require("./a");\n', 'const x = require("./b");\n')

    def test_an_added_line(self):
        self.code('const a = "x";\n', 'const a = "x";\nconsole.log("y");\n')

    def test_a_removed_line(self):
        self.code('const a = "x";\nconsole.log("y");\n', 'const a = "x";\n')

    def test_a_statement_move_in_python(self):
        self.code("a = load()\nb = save()\nc = done()\n", "b = save()\na = load()\nc = done()\n",
                  path="app/run.py")

    def test_a_comparison_in_a_python_file_is_code(self):
        self.code("ok = a > b and c < d\n", "ok = a > b and c < e\n", path="app/x.py")

    def test_a_new_code_file(self):
        need, lvl, why = self.one({"src/app.js": "x\n"}, {"src/util.js": "export const u = 1;\n"},
                                  "src/util.js")
        self.assertEqual((need, lvl), ("C", "C"))
        self.assertIn("new file", why)

    def test_a_deleted_code_file(self):
        need, lvl, why = self.one({"src/app.js": "x\n", "src/old.js": "y\n"}, {"src/old.js": None},
                                  "src/old.js")
        self.assertEqual((need, lvl), ("C", "C"))
        self.assertIn("deleted file", why)

    def test_package_json_scripts_only(self):
        before = json.dumps({"name": "a", "scripts": {"t": "jest"}, "dependencies": {"x": "1.0.0"}}, indent=2)
        after = json.dumps({"name": "a", "scripts": {"t": "jest -i"}, "dependencies": {"x": "1.0.0"}}, indent=2)
        need, lvl, _ = self.one({"package.json": before + "\n"}, {"package.json": after + "\n"},
                                "package.json")
        self.assertEqual((need, lvl), ("C", "C"))


class TestBuiltInLevelFour(LevelCase):

    def danger(self, path, before, after, kind):
        need, lvl, why = self.one({path: before} if before is not None else {"seed2.txt": "x\n"},
                                  {path: after}, path)
        self.assertEqual((need, lvl), ("D", "D"), why)
        self.assertIn("built-in: %s" % kind, why)

    def danger_all(self, paths, before, after, kind):
        """danger() for several paths in one project and one check (test-slim-3): each file has its own FILE line
        and every path here is level D, so the required level of the whole diff is D as well."""
        self.base({path: before for path in paths})
        self.put({path: after for path in paths})
        r = self.ok()
        need, got = self.required(r), self.files(r)
        for path in paths:
            with self.subTest(path=path):
                self.assertIn(path, got, r.stdout)
                lvl, why = got[path]
                self.assertEqual((need, lvl), ("D", "D"), why)
                self.assertIn("built-in: %s" % kind, why)

    def test_lockfiles(self):
        self.danger_all(("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "app/pubspec.lock",
                         "ios/Podfile.lock", "go.sum", "Cargo.lock"), "a\n", "b\n", "lockfile")

    def test_package_json_dependencies(self):
        for key in ("dependencies", "devDependencies", "peerDependencies", "overrides"):
            with self.subTest(key=key):
                before = json.dumps({"name": "a", key: {"x": "1.0.0"}}, indent=2) + "\n"
                after = json.dumps({"name": "a", key: {"x": "1.1.0"}}, indent=2) + "\n"
                self.danger("package.json", before, after, "package.json deps")
                self.tearDown_repo()

    def test_a_new_package_json(self):
        self.danger("web/package.json", None, json.dumps({"dependencies": {"x": "1"}}) + "\n",
                    "package.json deps")

    def test_pubspec(self):
        self.danger("pubspec.yaml", "name: app\n", "name: app\ndependencies:\n  http: ^1.0.0\n", "pubspec")

    def test_dependency_lists(self):
        self.danger_all(("requirements.txt", "requirements-dev.txt", "go.mod", "Gemfile", "pyproject.toml"),
                        "a\n", "b\n", "dependency list")

    def test_migrations(self):
        self.danger_all(("db/migrations/001_init.py", "db/migrate/20240101_add.rb",
                         "supabase/migration/20240101_x.ts", "alembic/versions/abc.py"), "a = 1\n", "a = 2\n", "migration")

    def test_schema_files(self):
        self.danger_all(("prisma/schema.prisma", "db/schema.rb", "src/user.schema.json", "db/seed.sql"),
                        "a\n", "b\n", "schema")


class TestRepoPaths(LevelCase):
    """check-blocks: a core path (core_paths, old level3_paths and level4_paths of the committed
    agent_repo.conf at the main repo root, read from a worktree too) marks the file "+core" and
    triggers CORE REVIEW; the kind stays what the content gives. No file or no key: no core marks."""

    def test_a_core_path_keeps_the_kind_of_its_content(self):
        for key in ("level3_paths", "level4_paths", "core_paths"):
            with self.subTest(key=key):
                need, typ, why = self.one({"src/money/total.js": "a()\n"}, {"src/money/total.js": "b()\n"},
                                          "src/money/total.js", conf={key: "src/money/,lib/ledger/"})
                self.assertEqual((need, typ), ("C", "C"))
                self.assertNotIn("paths", why)
                self.tearDown_repo()

    def test_the_core_mark_names_the_file_only(self):
        self.base({"src/money/total.js": "a()\n", "src/other.js": "a()\n"}, {"level4_paths": "src/money/"})
        self.put({"src/money/total.js": "b()\n", "src/other.js": "b()\n"})
        r = self.ok()
        self.assertEqual(core_paths_of(r.stdout), {"src/money/total.js"})
        self.assertIn("CORE REVIEW: src/money/total.js", r.stdout.splitlines())

    def test_principles_wording_stays_rule_text_on_the_list(self):
        self.base({"PRINCIPLES.md": "- old rule\n"}, {"level3_paths": "PRINCIPLES.md,skills/"})
        self.put({"PRINCIPLES.md": "- new rule words\n"})
        r = self.ok()
        self.assertEqual(self.files(r)["PRINCIPLES.md"][0], "A")
        self.assertEqual(core_paths_of(r.stdout), {"PRINCIPLES.md"})

    def test_no_repo_file_no_core_marks(self):
        self.base({"yarn.lock": "a\n", "skills/a/SKILL.md": "x\n"})
        self.put({"yarn.lock": "b\n", "skills/a/SKILL.md": "y\n"})
        r = self.ok()
        got = self.files(r)
        self.assertEqual(got["yarn.lock"][0], "D")
        self.assertEqual(got["skills/a/SKILL.md"][0], "A")
        self.assertEqual(core_paths_of(r.stdout), set())

    def test_globs_match(self):
        conf = {"level3_paths": "api/,src/*/ledger", "level4_paths": "*.money.ts"}
        self.base({"api/v1/h.py": "a = 1\n", "src/api/h.py": "a = 1\n", "src/a/ledger/x.ts": "a\n",
                   "deep/b.money.ts": "a\n"}, conf)
        self.put({"api/v1/h.py": "a = 2\n", "src/api/h.py": "a = 2\n", "src/a/ledger/x.ts": "b\n",
                  "deep/b.money.ts": "b\n"})
        self.assertEqual(core_paths_of(self.ok().stdout), {"api/v1/h.py", "src/a/ledger/x.ts", "deep/b.money.ts"})

    def test_a_bad_value_is_left_out_and_said(self):
        self.base({"skills/a/SKILL.md": "x\n"}, {"level3_paths": "/etc/,src/", "level4_paths": "skills/"})
        self.put({"skills/a/SKILL.md": "y\n"})
        r = self.ok()
        self.assertEqual(core_paths_of(r.stdout), {"skills/a/SKILL.md"})
        self.assertIn("level3_paths", r.stderr)
        self.assertIn("agent_repo.conf", r.stderr)

    def test_an_old_agent_conf_is_not_read(self):
        self.base({"src/money/total.js": "a = 1\n"})
        self.repo.set_old_conf("level3_paths=src/money/\nlevel4_paths=src/money/\n")
        self.put({"src/money/total.js": "a = 2\n"})
        r = self.ok()
        self.assertEqual(self.files(r)["src/money/total.js"][0], "C")
        self.assertEqual(core_paths_of(r.stdout), set())

    def test_a_worktree_reads_the_main_repos_file(self):
        self.base({"src/money/total.js": "a = 1\n"})
        wt = os.path.join(self.repo.base, "wt_levels")
        self.git("worktree", "add", "-q", "-b", "feat", wt, "base")
        self.repo.set_conf("level4_paths", "src/money/")     # the main copy only, not committed
        self.put({"src/money/total.js": "a = 2\n"}, cwd=wt)
        self.assertEqual(core_paths_of(self.ok(cwd=wt).stdout), {"src/money/total.js"})

    def test_danger_paths_in_configure_is_ignored(self):
        self.base({"src/money/total.js": "a = 1\n"})
        self.repo._settings(lambda o: o.__setitem__("danger_paths", "src/money/"))
        self.put({"src/money/total.js": "a = 2\n"})
        self.assertEqual(core_paths_of(self.ok().stdout), set())


class TestDiffScope(LevelCase):

    def test_a_committed_change_on_the_branch_counts(self):
        self.base({"src/a.js": "a = 1\n"})
        self.put({"src/a.js": "a = 2\n"})
        self.commit()
        self.assertEqual(self.required(self.ok()), "C")

    def test_changes_that_came_in_on_the_base_do_not_count(self):
        self.base({"src/a.md": "hi\n", "yarn.lock": "a\n"})
        main = self.git("symbolic-ref", "--short", "HEAD")
        self.git("checkout", "-q", "-b", "feat")
        self.put({"src/a.md": "hi there\n"})
        self.commit("feat")
        self.git("checkout", "-q", main)
        self.put({"yarn.lock": "b\n"})
        self.commit("main moves on")
        self.git("checkout", "-q", "feat")
        r = self.ok(base=main)
        self.assertEqual(self.required(r), "A", r.stdout)
        self.assertEqual(list(self.files(r)), ["src/a.md"])

    def test_an_untracked_file_counts(self):
        self.base({"src/a.js": "x\n"})
        self.put({"src/new.js": "export const n = 1;\n"})
        got = self.files(self.ok())
        self.assertEqual(got["src/new.js"][0], "C")

    def test_an_ignored_file_does_not_count(self):
        self.base({".gitignore": "build/\n", "src/a.js": "x\n"})
        self.put({"build/out.js": "y\n"})
        r = self.ok()
        self.assertEqual(self.required(r), "A")
        self.assertEqual(self.files(r), {})


class TestTypesPerPart(LevelCase):
    """A kind per file; a component file change is code, its reason "component file" (old letter B)."""

    def test_a_component_file_is_b(self):
        cases = (
                ("src/Banner.tsx", "export const A = () => <b>hi</b>;\n",
                 "export const A = () => { const n = items.length; return <div>{n}</div>; };\n"),
                ("src/Card.vue", "<template><p>a</p></template>\n", "<template><p v-if=\"ok\">b</p></template>\n"),
                ("src/Nav.jsx", "const a = 1;\n", "const a = compute(1);\n"))
        # test-slim-3: one project and one check for the three files; each has its own FILE line, all B
        self.base({path: before for path, before, _ in cases})
        self.put({path: after for path, _, after in cases})
        r = self.ok()
        need, got = self.required(r), self.files(r)
        for path, before, after in cases:
            with self.subTest(path=path):
                self.assertIn(path, got, r.stdout)
                typ, why = got[path]
                self.assertEqual((need, typ), ("B", "B"), why)
                self.assertIn("component file", why)

    def test_a_new_and_a_deleted_component_file_are_b(self):
        need, typ, why = self.one({"src/A.tsx": "x\n", "src/Old.tsx": "y\n"},
                                  {"src/New.tsx": "export const N = 1;\n", "src/Old.tsx": None}, "src/New.tsx")
        self.assertEqual((need, typ), ("B", "B"))
        self.assertIn("new component file", why)

    def test_a_component_file_in_a_danger_path_keeps_its_own_type(self):
        # owner 2A 2026-11-25: Danger paths is a hint, never a forced type
        need, typ, why = self.one({"src/money/Total.tsx": "const a = 1;\n"},
                                  {"src/money/Total.tsx": "const a = 2;\n"}, "src/money/Total.tsx",
                                  conf={"level4_paths": "src/money/"})
        self.assertNotEqual(typ, "D", why)

    def test_a_mixed_diff_is_per_part(self):
        self.base({"src/Banner.tsx": "export const A = () => <b>hi</b>;\n", "src/calc.py": "def f(a):\n    return a + 1\n",
                   "docs/a.md": "x\n", "yarn.lock": "a\n"})
        self.put({"src/Banner.tsx": "export const A = () => <div>{n}</div>;\n", "src/calc.py": "def f(a):\n    return a * 2\n",
                  "docs/a.md": "y\n", "yarn.lock": "b\n"})
        r = self.ok()
        self.assertEqual(self.required(r), "A+B+C+D")
        got = self.files(r)
        self.assertEqual({k: v[0] for k, v in got.items()},
                         {"docs/a.md": "A", "src/Banner.tsx": "B", "src/calc.py": "C", "yarn.lock": "D"})

    def test_a_core_path_marks_that_file_only(self):
        self.base({"db/seed.js": "x()\n", "docs/a.md": "x\n"}, {"level4_paths": "db/"})
        self.put({"db/seed.js": "y()\n", "docs/a.md": "y\n"})
        r = self.ok()
        self.assertEqual(self.required(r), "A+C")
        self.assertEqual(core_paths_of(r.stdout), {"db/seed.js"})

    def test_logic_outside_a_danger_path_is_c(self):
        need, typ, why = self.one({"src/money/total.js": "a()\n"}, {"src/money/total.js": "b()\n"},
                                  "src/money/total.js", conf={"level3_paths": ""})
        self.assertEqual((need, typ), ("C", "C"))


CO = "comment only"


WS = "whitespace only"


CODE = ("C", "code change")


COMPONENT = ("B", "component file")   # a UI component file is B at most, never C (R8)


COMPONENT_EXT = (".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte")


_LEVEL_MOD = []


def level_module():
    """bin/agent_level.py as a module, loaded once."""
    if not _LEVEL_MOD:
        import importlib.util
        spec = importlib.util.spec_from_file_location("agent_level__shape", os.path.join(BIN, "agent_level.py"))
        mod = importlib.util.module_from_spec(spec)
        sys.path.insert(0, BIN)
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.path.remove(BIN)
        _LEVEL_MOD.append(mod)
    return _LEVEL_MOD[0]


_REAL_SEEN = set()


def run_level(case, args, cwd, env, script_dir=None):
    """agent-level.sh <args> run from cwd: a CompletedProcess.

    test-slim: agent-level.sh is roots + `exec python3 agent_level.py <cwd> <args>`; most tests only
    need the output of the Python part, and the process starts are most of their time. So the Python
    module runs in this process, with the environment and folder a script start gets. The first
    check of each test class (and every check when AGENT_TEST_LEVEL_REAL=1) still starts the real
    agent-level.sh, and the tests of the wrapper itself (arguments, exit codes) call repo.run."""
    key = type(case).__name__
    if os.environ.get("AGENT_TEST_LEVEL_REAL") or key not in _REAL_SEEN:
        _REAL_SEEN.add(key)
        return subprocess.run([os.path.join(BIN, "agent-level.sh")] + list(args), cwd=cwd, env=env,
                              capture_output=True, text=True, input="", timeout=90)
    import contextlib
    import io
    import traceback
    from unittest import mock
    mod = level_module()
    out, err = io.StringIO(), io.StringIO()
    here = os.getcwd()
    code = 0
    # test-slim-3: one check reads the project with the same git command more than once (a fifth of its git
    # starts); agent_level.py only reads (diff, show, ls-tree, ls-files, rev-parse, merge-base, grep) and the
    # project does not change while it runs, so within one check the same command gives the same answer.
    seen = {}
    real_git = mod.git

    def git_once(top, *args, **kw):
        key = (top, args, kw.get("check", True))
        if key not in seen:
            seen[key] = real_git(top, *args, **kw)
        return seen[key]

    with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(mod, "git", git_once), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        os.chdir(cwd)
        try:
            code = mod.run([os.path.realpath(cwd)] + list(args)) or 0
        except mod.Stop as exc:
            sys.stderr.write("agent-level: %s\n" % str(exc).replace("\n", " "))
            code = 2
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
        except Exception:
            traceback.print_exc()
            code = 1
        finally:
            os.chdir(here)
    return subprocess.CompletedProcess(["agent-level.sh"] + list(args), code, out.getvalue(), err.getvalue())


def prefix_keeps_kind(path):
    """True when c0/<path> gets the kind <path> gets: every path predicate of agent_level.py
    that decides a FILE line agrees on both, and the path has no space (FILE lines split on it)."""
    if re.search(r"\s", path):
        return False
    m = level_module()
    probes = (m.builtin_kind, m.is_ci, m.is_rule, m.in_task_folder, m.is_locale_file)
    return all(f(path) == f("c0/" + path) for f in probes)


class ShapeCase(LevelCase):

    def fresh(self):
        """A new project for the next subTest."""
        self.repo.cleanup()
        self.repo = LevelRepo()
        self.addCleanup(self.repo.cleanup)

    def got(self, path, before, after, conf=None, others=None):
        """(level, reason) of path after base -> change."""
        files = dict(others or {})
        files[path] = before
        self.base(files, conf)
        self.put({path: after})
        r = self.ok()
        lines = self.files(r)
        self.assertIn(path, lines, r.stdout)
        return lines[path]

    def each(self, want, cases):
        """want: (level, reason); cases: (path, before, after).

        test-slim: the cases of one test share one project, one base commit and one `check`:
        case i lives at c<i>/<path>. agent_level.py gives each changed file its FILE line from
        that file alone (run(): kinds[path] = repo.kinds(path, ...)), so a case has the line it
        had in a project of its own, as long as the c<i>/ prefix cannot change its kind. A path
        rule anchored at the repo root (skills/, agents/, .claude/, .github/, gradle/...) or a
        path with a space could: such a case runs alone in a fresh project, as before.
        AGENT_TEST_SHAPE_ONE_BY_ONE=1 runs every case in a fresh project, as before."""
        cases = list(cases)

        def exp_of(path):
            return COMPONENT if want == CODE and path.endswith(COMPONENT_EXT) else want

        one_by_one = bool(os.environ.get("AGENT_TEST_SHAPE_ONE_BY_ONE"))
        batch = [] if one_by_one else [c for c in cases if prefix_keeps_kind(c[0])]
        alone = [c for c in cases if one_by_one or not prefix_keeps_kind(c[0])]
        started = False
        if batch:
            where = ["c%d/%s" % (i, c[0]) for i, c in enumerate(batch)]
            self.base({w: c[1] for w, c in zip(where, batch)})
            self.put({w: c[2] for w, c in zip(where, batch)})
            r = self.ok()
            lines = self.files(r)
            started = True
            for w, (path, before, after) in zip(where, batch):
                with self.subTest(path=path, before=before[:60], after=after[:60]):
                    self.assertIn(w, lines, r.stdout)
                    self.assertEqual(lines[w], exp_of(path))
        for path, before, after in alone:
            with self.subTest(path=path, before=before[:60], after=after[:60]):
                if started:
                    self.fresh()
                started = True
                self.assertEqual(self.got(path, before, after), exp_of(path))

    def swap(self, want, path, plain, directives, head="", tail=""):
        """Each directive in place of the plain comment: head + plain + tail -> head + d + tail."""
        self.each(want, [(path, head + plain + "\n" + tail, head + d + "\n" + tail) for d in directives])


C2_WORDS = [
    "type:", "noqa", "nolint", "pylint:", "pyright:", "mypy:", "pragma", "isort:", "fmt:", "ruff:",
    "flake8:", "nosec", "cython:", "coding:", "coding=", "vim:", "vi:", "ex:", "shellcheck",
    "yamllint", "yaml-language-server", "renovate:", "eslint", "global ", "globals ", "exported ",
    "prettier-ignore", "istanbul", "c8 ", "v8 ", "biome-ignore", "deno-", "tslint:", "jshint",
    "jscs:", "swiftlint:", "ignore:", "ignore_for_file:", "go:", "+build", "<reference", "<amd-",
    "clang-format", "noinspection", "checkstyle:", "$", "webpack", "ko ", "/ko", "build:",
    "endbuild", "inject:", "endinject", "htmlmin:", "[if", "[endif", "<![endif",
]


C3_WORDS = ["noqa", "nolint", "pragma", "type: ignore", "eslint-", "@ts-", "-*-", "coding:", "coding=",
            "prettier-ignore", "fallthrough", "fall through", "falls through", "fallthru"]


SLASH_EXT = [".js", ".mjs", ".cjs", ".jsx", ".ts", ".mts", ".cts", ".tsx", ".dart", ".java", ".kt",
             ".kts", ".swift", ".go", ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh"]


SLASH_DIRECTIVES = [
    ("src/a.ts", "// @ts-ignore"), ("src/a.ts", "// @ts-expect-error"),
    ("src/a.js", "// eslint-disable-next-line no-x"), ("src/a.js", "/* eslint-env node */"),
    ("src/a.js", "/* global x */"), ("src/a.js", "// prettier-ignore"),
    ("src/a.js", "/* istanbul ignore next */"), ("src/a.go", "//go:build linux"),
    ("src/a.go", "//nolint"), ("src/a.go", "// +build linux"), ("src/a.js", "/*#__PURE__*/"),
    ("src/a.js", "//# sourceMappingURL=a.map"), ("src/a.ts", '/// <reference types="node" />'),
    ("lib/a.dart", "// ignore: unused"), ("lib/a.dart", "// ignore_for_file: x"),
    ("lib/a.dart", "// @dart=2.9"), ("src/a.cpp", "// NOLINT"), ("src/a.cpp", "// clang-format off"),
    ("src/a.c", "/* falls through */"), ("src/A.java", "// noinspection X"),
    ("src/A.java", "// CHECKSTYLE:OFF"), ("src/A.java", "// $NON-NLS-1$"),
    ("src/a.js", "/** @type {Foo} */"), ("src/a.js", "/**\n * Sum.\n * @param x\n */"),
    ("src/a.swift", "// swiftlint:disable x"), ("src/a.js", "// Copyright 2026 Acme"),
    ("src/a.js", "/*! keep */"), ("src/a.js", '/* webpackChunkName: "x" */'),
    ("src/a.js", "// @flow"), ("src/a.jsx", "/** @jsx h */"),
]


MARKUP_DIRECTIVES = [
    "<!--[if IE]><p>x</p><![endif]-->", '<!--#include file="a"-->', "<!--more-->",
    "<!-- ko if: x -->", "<!-- /ko -->", "<!-- build:js a.js -->", "<!-- endbuild -->",
    "<!-- inject:js -->", "<!-- endinject -->", "<!-- htmlmin:ignore -->",
    "<!-- prettier-ignore -->", "<!-- Copyright 2026 Acme -->",
]


class TestHashShape(ShapeCase):

    def test_r1_a_whole_line_comment_in_each_hash_family(self):
        self.each(("A", CO), [
            ("bin/run.sh", "#!/bin/bash\n# retry twice\nrun\n", "#!/bin/bash\n# retry three times\nrun\n"),
            ("bin/run.bash", "# retry twice\nrun\n", "# retry three times\nrun\n"),
            ("bin/run.zsh", "# retry twice\nrun\n", "# retry three times\nrun\n"),
            ("app/run.py", "# retry twice\nrun()\n", "# retry three times\nrun()\n"),
            ("ci/build.yml", "steps:\n  # build it\n  - make\n", "steps:\n  # build it twice\n  - make\n"),
            ("ci/build.yaml", "steps:\n  # build it\n  - make\n", "steps:\n  # build it twice\n  - make\n"),
            ("etc/app.conf", "# port of the app\nport=80\n", "# the port of the app\nport=80\n"),
        ])

    def test_r2_a_comment_line_added_or_a_block_removed(self):
        self.each(("A", CO), [
            ("app/run.py", "def f():\n    run()\n", "def f():\n    # keep the order: R5\n    run()\n"),
            ("app/run.py", "# one\n# two\n# three\nrun()\n", "run()\n"),
            ("bin/run.sh", "run\n", "run\n# done\n"),
            ("ci/a.yml", "a: 1\nb: 2\n", "a: 1\n# the b part\nb: 2\n"),
        ])

    def test_r3_a_trailing_comment_with_the_same_code(self):
        self.each(("A", CO), [
            ("app/run.py", "n = 3  # tries\n", "n = 3  # max tries\n"),
            ("app/run.py", "n = 3  # tries\n", "n = 3 # max tries\n"),
            ("app/run.py", "n = 3  # don't\n", "n = 3  # do not\n"),
            ("bin/run.sh", "run --fast  # quick\n", "run --fast  # quickest\n"),
            ("bin/run.sh", "run  # don't\n", "run  # do not\n"),
            ("ci/a.yml", "port: 80 # http\n", "port: 80 # plain http\n"),
            ("app/run.py", "f(\n    a,  # first\n    b,\n)\n", "f(\n    a,  # the first\n    b,\n)\n"),
        ])

    def test_r4_blank_lines_only(self):
        self.each(("A", WS), [
            ("app/run.py", "def a():\n    pass\ndef b():\n    pass\n",
             "def a():\n    pass\n\n\ndef b():\n    pass\n"),
            ("bin/run.sh", "a\nb\n", "a\n\nb\n"),
            ("etc/app.conf", "a=1\nb=2\n", "a=1\n\nb=2\n"),
        ])

    def test_a_comment_and_a_blank_line_say_comment_only(self):
        self.each(("A", CO), [("app/run.py", "# a\nrun()\n", "# b\n\nrun()\n")])

    def test_r9_comment_and_code_on_one_line(self):
        self.each(CODE, [
            ("app/run.py", "n = 3  # tries\n", "n = 4  # max tries\n"),
            ("bin/run.sh", "run 1  # a\n", "run 2  # b\n"),
        ])

    def test_r10_code_commented_out_or_back(self):
        self.each(CODE, [
            ("app/run.py", "run()\nstop()\n", "# run()\nstop()\n"),
            ("app/run.py", "# run()\nstop()\n", "run()\nstop()\n"),
            ("bin/run.sh", "run\nstop\n", "# run\nstop\n"),
        ])

    def test_r11_no_mixing_with_another_shape_in_v1(self):
        self.each(CODE, [("app/views.py", '# say hi\nflash("Hi")\n', '# greet\nflash("Hello")\n')])

    def test_r25_code_spacing_changes_too(self):
        self.each(CODE, [("app/run.py", "x=1  # a\n", "x = 1  # b\n")])

    def test_r26_trailing_white_space_only(self):
        self.each(("A", WS), [("app/run.py", "run()  \n", "run()\n")])

    def test_conf_a_hash_after_code_is_code(self):
        self.each(CODE, [("etc/app.conf", "port=80 # http\n", "port=80 # https\n")])

    def test_conf_an_indented_comment_line(self):
        self.each(("A", CO), [("etc/app.conf", "[a]\n  # note\n  x=1\n", "[a]\n  # note 2\n  x=1\n")])

    def test_sh_a_hash_inside_a_word_is_code(self):
        self.each(CODE, [
            ("bin/run.sh", "echo ${#a} b\n", "echo ${#a} c\n"),
            ("bin/run.sh", "echo a#b\n", "echo a#c\n"),
            ("bin/run.sh", "test $# -gt 1\n", "test $# -gt 2\n"),
        ])

    def test_yaml_a_hash_without_a_space_before_is_code(self):
        self.each(CODE, [("ci/a.yml", "url: http://x/#frag\n", "url: http://x/#top\n")])


class TestHashStrings(ShapeCase):

    def test_r12_py_a_hash_line_inside_a_multi_line_string(self):
        self.each(CODE, [
            ("app/help.py", 'HELP = """\nUsage:\n# step 1\n"""\n', 'HELP = """\nUsage:\n# step 2\n"""\n'),
            ("app/help.py", "HELP = '''\n# step 1\n'''\n", "HELP = '''\n# step 2\n'''\n"),
        ])

    def test_py_a_blank_line_inside_a_multi_line_string(self):
        self.each(CODE, [("app/help.py", 'X = """a\n\nb"""\n', 'X = """a\nb"""\n')])

    def test_r13_a_hash_inside_a_one_line_string(self):
        self.each(CODE, [   # check-blocks section 44 F10: a string literal in a code file is code
            ("app/a.py", 's = "# a"\n', 's = "# b"\n'),
            ("bin/a.sh", 'echo "# a"\n', 'echo "# b"\n'),
        ])

    def test_r13_a_hash_inside_an_f_string(self):
        self.each(CODE, [("app/a.py", 't = f"{n} # a"\n', 't = f"{n} # b"\n')])

    def test_r14_docstrings_are_strings(self):
        self.each(("A", "text change"), [("app/a.py", 'def f():\n    """Old."""\n', 'def f():\n    """New."""\n')])
        self.fresh()
        self.each(CODE, [("app/a.py", 'def f():\n    """Old.\n\n    More.\n    """\n',
                          'def f():\n    """Old.\n\n    Much more.\n    """\n')])

    def test_r12_sh_heredoc_bodies_are_strings(self):
        self.each(CODE, [
            ("bin/a.sh", "cat <<EOF\n# step 1\nEOF\n", "cat <<EOF\n# step 2\nEOF\n"),
            ("bin/a.sh", "cat <<-EOF\n\t# step 1\n\tEOF\n", "cat <<-EOF\n\t# step 2\n\tEOF\n"),
            ("bin/a.sh", "cat <<'EOF'\n# step 1\nEOF\n", "cat <<'EOF'\n# step 2\nEOF\n"),
            ("bin/a.sh", 'cat <<"EOF"\n# step 1\nEOF\n', 'cat <<"EOF"\n# step 2\nEOF\n'),
            ("bin/a.sh", "cat <<\\EOF\n# step 1\nEOF\n", "cat <<\\EOF\n# step 2\nEOF\n"),
            ("bin/a.sh", "cat << EOF\n# step 1\nEOF\n", "cat << EOF\n# step 2\nEOF\n"),
            ("bin/a.sh", "python3 - <<'PY'\nx = 1  # step 1\nPY\n", "python3 - <<'PY'\nx = 1  # step 2\nPY\n"),
            ("bin/a.sh", "cat <<EOF\na\n\nb\nEOF\n", "cat <<EOF\na\nb\nEOF\n"),
        ])

    def test_sh_a_comment_after_the_heredoc_end(self):
        self.each(("A", CO), [
            ("bin/a.sh", "cat <<EOF\nhi\nEOF\n# after\n", "cat <<EOF\nhi\nEOF\n# later\n"),
            ("bin/a.sh", "cat <<-EOF\n\thi\n\tEOF\n# after\n", "cat <<-EOF\n\thi\n\tEOF\n# later\n"),
        ])

    def test_sh_a_here_string_is_no_heredoc(self):
        self.each(("A", CO), [("bin/a.sh", 'cat <<< "x"\n# note\n', 'cat <<< "x"\n# note 2\n')])

    def test_sh_quotes(self):
        # an escaped " inside "..." does not end it: the # is in the string (today: text change)
        self.each(CODE, [("bin/a.sh", 'echo "a \\" # b"\n', 'echo "a \\" # c"\n')])   # check-blocks section 44 F10: a string literal in a code file is code
        self.fresh()
        self.each(("A", CO), [
            # no escapes in '...': the string is a\ and the comment follows
            ("bin/a.sh", "echo 'a\\' # note\n", "echo 'a\\' # note 2\n"),
            # $'...' has escapes: the string is a'b
            ("bin/a.sh", "echo $'a\\'b' # note\n", "echo $'a\\'b' # note 2\n"),
            ("bin/a.sh", "x=`date` # now\n", "x=`date` # today\n"),
        ])
        self.fresh()
        self.each(CODE, [("bin/a.sh", 'echo "a\n# not a comment\nb"\n', 'echo "a\n# not one\nb"\n')])

    def test_r12_yaml_block_scalar_bodies_are_strings(self):
        self.each(CODE, [
            ("ci/a.yml", "run: |\n  echo hi\n  # step 1\nname: x\n", "run: |\n  echo hi\n  # step 2\nname: x\n"),
            ("ci/a.yml", "steps:\n  - >-\n    echo a\n    # step 1\n", "steps:\n  - >-\n    echo a\n    # step 2\n"),
            ("ci/a.yml", "run: |+\n  # step 1\n", "run: |+\n  # step 2\n"),
            ("ci/a.yml", "run: |\n  a\n\n  b\nx: 1\n", "run: |\n  a\n  b\nx: 1\n"),
        ])

    def test_yaml_after_the_block_a_comment_is_a_comment(self):
        self.each(("A", CO), [
            ("ci/a.yml", "run: |\n  echo hi\n# after\nname: x\n", "run: |\n  echo hi\n# later\nname: x\n"),
            ("ci/a.yml", "run: | # the script\n  echo a\n", "run: | # script\n  echo a\n"),
        ])

    def test_yaml_quoted_values(self):
        self.each(CODE, [("ci/a.yml", 'msg: "a\n  # b\n  c"\n', 'msg: "a\n  # d\n  c"\n')])
        self.fresh()
        self.each(CODE, [   # check-blocks section 47 G7: a changed value in a config file is code
            ("ci/a.yml", 'a: ["x # y", 1]\n', 'a: ["x # z", 1]\n'),
            ("ci/a.yml", "b: 'x # y'\n", "b: 'x # z'\n"),
            # the apostrophe in a plain value opens no string, so the next quote still does
            ("ci/a.yml", "a: it's here\nb: 'x # y'\n", "a: it's here\nb: 'x # z'\n"),
        ])

    def test_yaml_an_apostrophe_inside_a_plain_value(self):
        self.each(("A", CO), [("ci/a.yml", "a: it's here\n# note\nb: 1\n", "a: it's here\n# note 2\nb: 1\n")])


class TestHashDirectives(ShapeCase):

    def test_r15_c1_tight_comments(self):
        self.each(CODE, [
            ("bin/a.sh", "#!/bin/sh\nrun\n", "#!/bin/bash\nrun\n"),
            ("bin/a.sh", "run\n# plain note\n", "run\n#SBATCH --time=1\n"),
            ("bin/a.zsh", "run\n# plain note\n", "run\n#compdef git\n"),
            ("ci/a.yml", "a: 1\n# plain note\n", "a: 1\n#cloud-config\n"),
            ("app/a.py", "run()\n# plain note\n", "run()\n#print(x)\n"),
            ("etc/a.conf", "x=1\n# plain note\n", "x=1\n#x=2\n"),
        ])

    def test_r15_a_directive_added_edited_or_moved(self):
        self.each(CODE, [
            ("app/a.py", "x = f()\n", "x = f()  # noqa: E501\n"),
            ("app/a.py", "x = f()  # noqa: E501\n", "x = f()  # noqa: E302\n"),
            ("app/a.py", "a = 1  # type: int\nb = 2\n", "a = 1\nb = 2  # type: int\n"),
            ("app/a.py", "x = f()  # noqa: E501\n", "x = f()\n"),
        ])

    def test_c1_not_tight_comments_are_plain(self):
        self.each(("A", CO), [
            ("app/a.py", "## Part 2\nrun()\n", "## Part 3\nrun()\n"),
            ("bin/a.sh", "#----\nrun\n", "#====\nrun\n"),
            ("bin/a.sh", "#~~~\nrun\n", "#~~~~~\nrun\n"),
            ("app/a.py", "#\nrun()\n", "# note\nrun()\n"),
        ])

    def test_c2_tool_words_at_the_head(self):
        self.swap(CODE, "app/a.py", "# plain note", ["# %s x" % w for w in C2_WORDS], head="run()\n")

    def test_c2_any_case(self):
        self.swap(CODE, "app/a.py", "# plain note",
                  ["# NOQA", "# Pylint: disable=x", "# SHELLCHECK disable=SC1", "# Type: ignore"], head="run()\n")

    def test_c3_words_anywhere(self):
        self.swap(CODE, "app/a.py", "n = f()  # long", ["n = f()  # long, %s x" % w for w in C3_WORDS])

    def test_c4_an_at_word(self):
        self.swap(CODE, "app/a.py", "# note", ["# see @alice", "# @package _global_"], tail="run()\n")
        self.fresh()
        self.each(("A", CO), [("app/a.py", "# mail a@b.io\nrun()\n", "# mail c@d.io\nrun()\n")])

    def test_r16_c5_license(self):
        self.each(CODE, [
            ("app/a.py", "# Copyright 2025 Acme\nrun()\n", "# Copyright 2026 Acme\nrun()\n"),
            ("bin/a.sh", "# SPDX-License-Identifier: MIT\nrun\n", "# SPDX-License-Identifier: Apache-2.0\nrun\n"),
            ("app/a.py", "# Licensed under MIT\nrun()\n", "# Licenced under MIT\nrun()\n"),
            ("app/a.py", "# \u00a9 2025 Acme\nrun()\n", "# \u00a9 2026 Acme\nrun()\n"),
            ("app/a.py", "# note\nrun()\n", "# copyright Acme\nrun()\n"),
        ])


class TestHashGuards(ShapeCase):

    def test_r17_a_comment_or_blank_line_after_a_continued_line(self):
        self.each(CODE, [
            ("bin/a.sh", "docker run \\\n  img\n", "docker run \\\n  # -v a:b\n  img\n"),
            ("bin/a.sh", "a \\\n  b\n", "a \\\n\n  b\n"),
            ("bin/a.sh", "a \\\n# note\n  b\n", "a \\\n  b\n"),
            ("app/a.py", "x = 1 + \\\n    2\n", "x = 1 + \\\n# c\n    2\n"),
        ])

    def test_r18_a_comment_ending_in_a_backslash(self):
        self.each(CODE, [
            ("bin/a.sh", "# see C:\\\nrun\n", "# see D:\\\nrun\n"),
            ("app/a.py", "# a\nrun()\n", "# a \\\nrun()\n"),
        ])

    def test_r19_the_lexer_is_unsure(self):
        self.each(CODE, [
            ("bin/a.sh", "echo 'a\n# note\n", "echo 'a\n# note 2\n"),
            ("bin/a.sh", "cat <<EOF\n# note\n", "cat <<EOF\n# note 2\n"),
            ("app/a.py", 'x = """a\n# note\n', 'x = """a\n# note 2\n'),
            ("ci/a.yml", 'a: "x\n# note\n', 'a: "x\n# note 2\n'),
        ])


class TestScope(ShapeCase):

    def test_the_file_line_and_the_level(self):
        self.base({"app/run.py": "# a\nrun()\n"})
        self.put({"app/run.py": "# b\nrun()\n"})
        r = self.ok()
        lines = r.stdout.splitlines()
        # check-blocks: a comment-only change is text: no BUILD, the related tests still run
        self.assertIn("FILE app/run.py: text (comment only)", lines)
        self.assertNotIn("BUILD", lines[0])
        self.assertIn("RELATED TESTS", lines[0])

    def test_a_comment_only_file_next_to_a_style_file(self):
        self.base({"app/run.py": "# a\nrun()\n", "web/a.css": "a{}\n"})
        self.put({"app/run.py": "# b\nrun()\n", "web/a.css": "b{}\n"})
        r = self.ok()
        self.assertEqual(self.required(r), "A+B")
        self.assertEqual(self.files(r), {"app/run.py": ("A", CO), "web/a.css": ("B", "style file")})

    def test_r21_path_levels_stay(self):
        self.assertEqual(self.got("requirements.txt", "# pinned\nflask==2.0\n", "# pinned for py3.9\nflask==2.0\n"),
                         ("D", "built-in: dependency list"))
        self.fresh()
        self.assertEqual(self.got("db/seed.sql", "-- a\nselect 1;\n", "-- b\nselect 1;\n"), ("D", "built-in: schema"))
        self.fresh()
        # owner 2A 2026-11-25: Danger paths is a hint, a comment-only change stays A there
        self.assertEqual(self.got("src/money/calc.py", "# a\nrun()\n", "# b\nrun()\n",
                                  conf={"level3_paths": "src/money/"}), ("A", "comment only"))

    def test_r22_new_deleted_and_binary_files(self):
        self.base({"app/a.py": "x\n"})
        self.put({"bin/new.sh": "# only a comment\n"})
        self.assertEqual(self.files(self.ok())["bin/new.sh"], ("C", "new file"))
        self.fresh()
        self.base({"app/a.py": "x\n", "bin/old.sh": "# only a comment\n"})
        self.put({"bin/old.sh": None})
        self.assertEqual(self.files(self.ok())["bin/old.sh"], ("C", "deleted file"))
        self.fresh()
        self.assertEqual(self.got("app/b.py", b"\x00# a\n", b"\x00# b\n"), ("C", "binary file"))

    def test_r23_style_and_text_files_as_now(self):
        self.assertEqual(self.got("web/a.css", "/* a */\n.a{}\n", "/* b */\n.a{}\n"), ("B", "style file"))
        self.fresh()
        self.assertEqual(self.got("docs/a.md", "<!-- a -->\nHi\n", "<!-- b -->\nHi\n"), ("A", "text file"))

    def test_r24_extensions_not_in_v1(self):
        paths = ["lib/a.rb", "web/a.php", "conf/a.toml", "conf/a.ini", "conf/a.cfg", "app/a.pyi",
                 "Makefile", "Dockerfile", "bin/foo"]
        self.each(CODE, [(p, "# a\nrun\n", "# b\nrun\n") for p in paths] + [
            ("src/App.vue", "<!-- a -->\n<p>x</p>\n", "<!-- b -->\n<p>x</p>\n"),
            ("src/App.svelte", "<!-- a -->\n<p>x</p>\n", "<!-- b -->\n<p>x</p>\n"),
            ("src/a.rs", "// a\nrun();\n", "// b\nrun();\n"),
        ])

    def test_r24_a_symlink(self):
        self.base({"bin/t1.sh": "run\n"})
        os.symlink("t1.sh", self.repo.path("bin/link.sh"))
        self.commit("link")
        self.git("tag", "-f", "base")
        self.put({"bin/t2.sh": "t1.sh  # x\n"})
        os.remove(self.repo.path("bin/link.sh"))
        os.symlink("t2.sh", self.repo.path("bin/link.sh"))
        self.assertEqual(self.files(self.ok())["bin/link.sh"], CODE)

    def test_r24_a_symlink_that_became_a_file(self):
        self.base({"bin/t1.sh": "run\n"})
        os.symlink("t1.sh", self.repo.path("bin/link.sh"))
        self.commit("link")
        self.git("tag", "-f", "base")
        os.remove(self.repo.path("bin/link.sh"))
        self.put({"bin/link.sh": "t1.sh  # x\n"})
        self.assertEqual(self.files(self.ok())["bin/link.sh"], CODE)


class TestSlashShape(ShapeCase):

    def test_r1_a_whole_line_comment_in_each_extension(self):
        self.each(("A", CO), [("src/a" + e, "// retry twice\nrun();\n", "// retry three times\nrun();\n")
                            for e in SLASH_EXT])

    def test_r3_a_trailing_comment(self):
        self.each(("A", CO), [
            ("src/a.js", "run(); // fast\n", "run(); // faster\n"),
            ("src/a.js", "run();\t// fast\n", "run();\t// faster\n"),
        ])

    def test_slash_slash_right_after_code_is_code(self):
        self.each(CODE, [("src/a.js", "run();// fast\n", "run();// faster\n")])

    def test_r5_a_block_comment_over_lines(self):
        self.each(("A", CO), [
            ("src/a.js", "/* a\n * b\n */\nrun();\n", "/* a\n * c\n */\nrun();\n"),
            ("src/a.c", "int a; /* a\n b */\n", "int a; /* a\n c */\n"),
        ])

    def test_an_inline_block_comment(self):
        self.each(("A", CO), [("src/a.js", "f(1/* a */);\n", "f(1/* bb */);\n")])

    def test_an_inline_block_comment_counts_as_one_space(self):
        self.each(CODE, [("src/a.js", "x = a/**/b;\n", "x = ab;\n")])

    def test_r6_a_jsx_comment(self):
        before = "export const A = () => (\n  <div>\n    {/* old */}\n    <p>Hi</p>\n  </div>\n);\n"
        self.each(("A", CO), [("src/A.tsx", before, before.replace("old", "new")),
                            ("src/A.jsx", before, before.replace("old", "new"))])

    def test_r4_blank_lines_only(self):
        self.each(("A", WS), [("src/a.js", "a();\nb();\n", "a();\n\nb();\n")])

    def test_moved_comment_lines_are_comment_only_not_a_line_move(self):
        self.each(("A", CO), [("lib/a.dart", "// a\n// b\nrun();\n", "// b\n// a\nrun();\n")])

    def test_r9_r10_code(self):
        self.each(CODE, [
            ("src/a.js", "run(1); // a\n", "run(2); // b\n"),
            ("src/a.js", "run();\n", "// run();\n"),
            ("src/a.go", "// run()\nstop()\n", "run()\nstop()\n"),
        ])

    def test_a_hash_line_is_code_in_slash_files(self):
        self.each(("A", CO), [
            ("src/a.c", "#define N 1 // n\n", "#define N 1 // count\n"),
            ("src/a.js", "#!/usr/bin/env node\n// a\nrun();\n", "#!/usr/bin/env node\n// b\nrun();\n"),
        ])

    def test_block_comments_do_not_nest(self):
        self.each(CODE, [("src/a.swift", "/* a /* b */ c */\nrun()\n", "/* a /* b */ d */\nrun()\n")])


class TestSlashStrings(ShapeCase):

    def test_r12_a_template_literal_line(self):
        self.each(CODE, [
            ("src/a.js", "const t = `\n// step 1\n`;\n", "const t = `\n// step 2\n`;\n"),
            ("src/a.ts", "const t = `\n/* step 1 */\n`;\n", "const t = `\n/* step 2 */\n`;\n"),
            ("src/a.js", "const t = `a ${f(`b`)} c\n// x\n`;\n", "const t = `a ${f(`b`)} c\n// y\n`;\n"),
            ("src/a.js", "const t = `a\n\nb`;\n", "const t = `a\nb`;\n"),
        ])

    def test_after_a_template_a_comment_is_a_comment(self):
        self.each(("A", CO), [
            ("src/a.js", "const t = `a ${b} c`; // note\n", "const t = `a ${b} c`; // note 2\n"),
            ("src/a.js", 'const t = `a ${"`"} b`; // note\n', 'const t = `a ${"`"} b`; // note 2\n'),
        ])

    def test_go_raw_strings(self):
        self.each(CODE, [("src/a.go", "var s = `\n// x\n`\n", "var s = `\n// y\n`\n")])
        self.fresh()
        self.each(("A", CO), [("src/a.go", "var s = `a\\` // note\n", "var s = `a\\` // note 2\n")])

    def test_triple_quoted_strings(self):
        self.each(CODE, [
            ("src/A.java", 'String s = """\n  // x\n  """;\n', 'String s = """\n  // y\n  """;\n'),
            ("src/a.kt", 'val s = """\n// x\n"""\n', 'val s = """\n// y\n"""\n'),
            ("src/a.kts", 'val s = """\n// x\n"""\n', 'val s = """\n// y\n"""\n'),
            ("src/a.swift", 'let s = """\n// x\n"""\n', 'let s = """\n// y\n"""\n'),
            ("lib/a.dart", "var s = '''\n// x\n''';\n", "var s = '''\n// y\n''';\n"),
            ("lib/a.dart", 'var s = """\n// x\n""";\n', 'var s = """\n// y\n""";\n'),
        ])

    def test_kotlin_triple_quotes_have_no_escapes(self):
        self.each(("A", CO), [("src/a.kt", 'val s = """a\\""" // note\n', 'val s = """a\\""" // note 2\n')])

    def test_one_line_strings_hide_comment_markers(self):
        self.each(CODE, [("src/a.js", 'const u = "a // b";\n', 'const u = "a // c";\n')])   # check-blocks section 44 F10: a string literal in a code file is code
        self.fresh()
        self.each(CODE, [
            ("src/a.js", "const u = 'a /* b';\nrun(1);\nconst v = '*/';\n",
             "const u = 'a /* b';\nrun(2);\nconst v = '*/';\n"),
            ("src/a.js", 'const s = "a \\" // b"; run();\n', 'const s = "a \\" // b"; go();\n'),
        ])

    def test_a_char_literal(self):
        self.each(("A", CO), [("src/a.c", "char q = '\"'; // note\n", "char q = '\"'; // note 2\n")])

    def test_slash_slash_after_a_colon_is_code(self):
        self.each(CODE, [("src/A.jsx", "<p>See https://a.io/{p}</p>\n", "<p>See https://a.io/{q}</p>\n")])

    def test_r17_a_comment_line_inside_a_continued_macro(self):
        self.each(CODE, [("src/a.c", "#define X \\\n  a\n", "#define X \\\n  // c\n  a\n")])

    def test_r18_a_comment_ending_in_a_backslash(self):
        self.each(CODE, [
            ("src/a.c", "// see C:\\\nrun();\n", "// see D:\\\nrun();\n"),
            ("src/a.c", "// note\nrun();\n", "// note \\\nrun();\n"),
        ])

    def test_r19_the_lexer_is_unsure(self):
        self.each(CODE, [
            ("src/A.jsx", "export const A = () => <p>Don't stop</p>; // note\n",
             "export const A = () => <p>Don't stop</p>; // note 2\n"),
            ("src/a.js", "/* a\nrun();\n", "/* b\nrun();\n"),
            ("src/a.js", "const t = `a\n// x\n", "const t = `a\n// y\n"),
        ])

    def test_r20_cgo(self):
        self.each(CODE, [("src/a.go", 'package main\n\n// #include <stdio.h>\nimport "C"\n',
                          'package main\n\n// #include <stdlib.h>\nimport "C"\n')])
        self.fresh()
        self.each(("A", CO), [("src/a.go", 'package main\n\n// a note\nimport "fmt"\n',
                             'package main\n\n// a longer note\nimport "fmt"\n')])


class TestSlashDirectives(ShapeCase):

    def test_c1_to_c5_in_slash_files(self):
        self.each(CODE, [(p, "run();\n// plain note\n", "run();\n%s\n" % d) for p, d in SLASH_DIRECTIVES])

    def test_a_directive_edited(self):
        self.each(CODE, [("src/a.js", "// eslint-disable-next-line a\nrun();\n",
                          "// eslint-disable-next-line b\nrun();\n")])

    def test_plain_slash_comments(self):
        self.each(("A", CO), [
            ("lib/a.dart", "/// doc\nrun();\n", "/// docs\nrun();\n"),
            ("src/a.js", "/** doc */\nrun();\n", "/** docs */\nrun();\n"),
            ("src/a.js", "//----\nrun();\n", "//====\nrun();\n"),
            ("src/a.js", "////\nrun();\n", "//////\nrun();\n"),
            ("src/a.js", "// mail a@b.io\nrun();\n", "// mail c@d.io\nrun();\n"),
        ])


class TestMarkup(ShapeCase):

    def test_r7_html_and_xml_comments(self):
        self.each(("A", CO), [
            ("web/a.html", "<!-- old -->\n<p>Hi</p>\n", "<!-- new -->\n<p>Hi</p>\n"),
            ("web/a.htm", "<!-- old -->\n<p>Hi</p>\n", "<!-- new -->\n<p>Hi</p>\n"),
            ("res/a.xml", "<a>\n  <!-- x -->\n  <b/>\n</a>\n", "<a>\n  <!-- y -->\n  <b/>\n</a>\n"),
            ("web/a.html", "<!--\n a\n-->\n<p>Hi</p>\n", "<!--\n b\n-->\n<p>Hi</p>\n"),
            ("web/a.html", "<p>a<!-- x -->b</p>\n", "<p>a<!-- y -->b</p>\n"),
            ("web/a.html", "<p>1 > 0</p>\n<!-- a -->\n", "<p>1 > 0</p>\n<!-- b -->\n"),
            ("web/a.html", "<p>Don't</p>\n<!-- a -->\n", "<p>Don't</p>\n<!-- b -->\n"),
            ("web/a.html", "<script>run();</script>\n<!-- a -->\n", "<script>run();</script>\n<!-- b -->\n"),
        ])

    def test_r4_blank_lines_only(self):
        self.each(("A", WS), [("web/a.html", "<p>a</p>\n<p>b</p>\n", "<p>a</p>\n\n<p>b</p>\n")])

    def test_an_attribute_value_is_no_comment(self):
        # a text attribute: today's level is a text change, never "comment only"
        self.each(("A", "text change"), [("web/a.html", '<a title="<!-- x -->">t</a>\n', '<a title="<!-- y -->">t</a>\n')])

    def test_script_style_and_cdata_bodies_are_code(self):
        self.each(CODE, [
            ("web/a.html", "<script>\n// a\nrun();\n</script>\n", "<script>\n// b\nrun();\n</script>\n"),
            ("web/a.html", "<script>\n<!-- a -->\nrun();\n</script>\n", "<script>\n<!-- b -->\nrun();\n</script>\n"),
            ("web/a.html", '<script type="module">\n<!-- a -->\n</script>\n',
             '<script type="module">\n<!-- b -->\n</script>\n'),
            ("web/a.html", "<SCRIPT>\n<!-- a -->\n</SCRIPT>\n", "<SCRIPT>\n<!-- b -->\n</SCRIPT>\n"),
            ("web/a.html", "<style>\n<!-- a -->\n</style>\n", "<style>\n<!-- b -->\n</style>\n"),
            ("res/a.xml", "<a><![CDATA[\n<!-- x -->\n]]></a>\n", "<a><![CDATA[\n<!-- y -->\n]]></a>\n"),
        ])

    def test_markup_directives(self):
        self.each(CODE, [("web/a.html", "<p>x</p>\n<!-- plain note -->\n", "<p>x</p>\n%s\n" % d)
                         for d in MARKUP_DIRECTIVES])

    def test_a_comment_open_at_the_end(self):
        self.each(CODE, [("web/a.html", "<!-- a\n<p>x</p>\n", "<!-- b\n<p>x</p>\n")])


class TestReviewCore(ShapeCase):

    def test_f1_sh_nested_quotes_and_parameter_expansions(self):
        self.each(CODE, [
            ("bin/a.sh", 'echo "$(printf "%s" "a # b")"; echo ok\n', 'echo "$(printf "%s" "a # b")"; rm -rf ~/tmp\n'),
            ("bin/a.sh", "cd ${DIR:-/srv #old}\nls\n", "cd ${DIR:-/srv #new}\nls\n"),
            ("bin/a.sh", 'v=${x:-a # }; echo "$v"\nls\n', 'v=${x:-a # }; rm -rf "$v"\nls\n'),
            ("bin/a.sh", 'echo "$(printf "%s" "a # b")"\n', 'echo "$(printf "%s" "a # c")"\n'),
            ("bin/a.sh", "echo a\\ #b\nls\n", "echo a\\ #c\nls\n"),
            ("bin/a.sh", "echo a\\;# b\nls\n", "echo a\\;# c\nls\n"),
            ("bin/a.sh", "echo a\\|# b\nls\n", "echo a\\|# c\nls\n"),
        ])
        self.fresh()
        # the hidden part is string text in a code file: code (section 44 F10), never "comment only"
        self.each(CODE, [
            ("bin/a.sh", "x=1;# don't\necho 'a' # c\necho \"it's # here\"\n",
             "x=1;# don't\necho 'a' # c\necho \"it's # there\"\n"),
        ])

    def test_f1_sh_a_hash_after_an_operator_is_a_comment(self):
        self.each(("A", CO), [("bin/a.sh", "x=1;# don't\nrun\n", "x=1;# do not\nrun\n")])

    def test_f2_the_first_lines_keep_their_place(self):
        self.each(CODE, [
            ("bin/a.sh", "#!/bin/bash\necho hi\n", "# helper script\n#!/bin/bash\necho hi\n"),
            ("bin/a.sh", "#!/bin/bash\necho hi\n", "\n#!/bin/bash\necho hi\n"),
            ("app/a.py", "# -*- coding: latin-1 -*-\ns = 'x'\n", "# a\n# b\n# -*- coding: latin-1 -*-\ns = 'x'\n"),
            ("app/a.py", "#!/usr/bin/env python\n# -*- coding: latin-1 -*-\nrun()\n",
             "#!/usr/bin/env python\n# note\n# -*- coding: latin-1 -*-\nrun()\n"),
            ("res/a.xml", '<?xml version="1.0"?>\n<root/>\n', '<!-- note -->\n<?xml version="1.0"?>\n<root/>\n'),
            ("ci/a.yml", "#cloud-config\nruncmd: []\n", "# note\n#cloud-config\nruncmd: []\n"),
        ])

    def test_f2_a_comment_after_the_shebang_is_fine(self):
        self.each(("A", CO), [
            ("bin/a.sh", "#!/bin/bash\necho hi\n", "#!/bin/bash\n# say hi\necho hi\n"),
            ("bin/a.sh", "# tool a\nrun\n", "# tool b\nrun\n"),
        ])

    def test_f3_yaml_tags_and_anchors_before_a_block(self):
        self.each(CODE, [
            ("ci/a.yml", 'Code: !Sub |\n  print("total # of items"); x = 1\n',
             'Code: !Sub |\n  print("total # of items"); x = 2\n'),
            ("ci/a.yml", 'base: &script |\n  echo "a # b"; x=1\n', 'base: &script |\n  echo "a # b"; x=2\n'),
            ("ci/a.yml", 'base: !!str &s |\n  echo "a # b"; x=1\n', 'base: !!str &s |\n  echo "a # b"; x=2\n'),
        ])

    def test_f3_yaml_tags_and_anchors_before_a_quote(self):
        self.each(CODE, [   # check-blocks section 47 G7: a changed value in a config file is code
            ("ci/a.yml", 'msg: !!str "a # b"\n', 'msg: !!str "a # c"\n'),
            ("ci/a.yml", 'msg: &m "a # b"\n', 'msg: &m "a # c"\n'),
        ])

    def test_f4_template_code_in_a_comment(self):
        self.each(CODE, [
            ("ci/a.yml", "spec:\n  # keep\n  replicas: 3\n", 'spec:\n  # keep {{- "" -}}\n  replicas: 3\n'),
            ("ci/a.yml", 'data:\n  # note\n  a: "1"\n', 'data:\n  # {{ .Values.extra }}\n  a: "1"\n'),
            ("web/a.html", "<body>\n<!-- build: {{ build_id }} -->\n</body>\n",
             "<body>\n<!-- build: {{ request.user.password }} -->\n</body>\n"),
            ("web/a.html", "<body>\n<!-- note -->\n</body>\n",
             '<body>\n<!-- {% include "admin_tools.html" %} -->\n</body>\n'),
            ("web/a.html", "<body>\n<!-- note -->\n</body>\n", "<body>\n<!-- {# x #} -->\n</body>\n"),
            ("web/a.html", "<body>\n<!-- note -->\n</body>\n", "<body>\n<!-- <%= user.secret %> -->\n</body>\n"),
            ("bin/a.sh", "# note\nrun\n", "# uses ${HOME}\nrun\n"),
        ])

    def test_f5_pep723_inline_dependencies(self):
        before = '# /// script\n# dependencies = [\n#   "requests<3",\n# ]\n# ///\nimport requests\n'
        # today's level: the old pair rule sees a quoted string change (L0 text change), never "comment only"
        self.each(("A", "text change"), [("app/a.py", before, before.replace("requests<3", "requests-evil"))])

    def test_f6_a_line_break_inside_a_comment(self):
        self.each(CODE, [
            ("app/a.py", "n = 1\n# note\nprint(n)\n", "n = 1\n# note\rn = 2\nprint(n)\n"),
            ("ci/a.yml", "a: 1\n# note\n", "a: 1\n# note\rb: 2\n"),
            ("ci/a.yml", "a: 1\n# note\n", "a: 1\n# note\x85b: 2\n"),
            ("src/a.js", "let n = 1;\n// note\nexport { n };\n", "let n = 1;\n// note\rn = 2;\nexport { n };\n"),
            ("src/a.js", "let n = 1;\n// note\nexport { n };\n", "let n = 1;\n// note\u2028n = 2;\nexport { n };\n"),
            ("src/a.js", "let n = 1;\n// note\nexport { n };\n", "let n = 1;\n// note\u2029n = 2;\nexport { n };\n"),
            ("src/a.c", "int n = 1;\n// note\n", "int n = 1;\n// note\rint m = 2;\n"),
        ])

    def test_f7_a_block_comment_keeps_its_line_breaks(self):
        self.each(CODE, [("src/a.js", "function f(x) {\n  return x;\n}\n", "function f(x) {\n  return/*\n*/x;\n}\n")])

    def test_f11_yaml_blank_lines_stay(self):
        self.each(CODE, [
            ("ci/a.yml", "description: first part\n  second part\n", "description: first part\n\n  second part\n"),
            ("ci/a.yml", "a: 1\nb: 2\n", "a: 1\n\nb: 2\n"),
        ])

    def test_f11_yaml_comment_lines_still_go(self):
        self.each(("A", CO), [("ci/a.yml", "a: 1\n# x\nb: 2\n", "a: 1\nb: 2\n")])

    def test_f12_the_line_after_a_whole_line_directive(self):
        self.each(CODE, [
            ("src/a.js", "// eslint-disable-next-line no-eval\neval(x);\n",
             "// eslint-disable-next-line no-eval\n// why we eval\neval(x);\n"),
            ("app/a.py", "# pylint: disable-next=eval-used\neval(x)\n",
             "# pylint: disable-next=eval-used\n# why\neval(x)\n"),
            ("src/a.js", "/* istanbul ignore next */\nf();\n", "/* istanbul ignore next */\n\nf();\n"),
            ("src/a.go", "//go:build linux\n\npackage x\n", "//go:build linux\npackage x\n"),
        ])

    def test_f12_other_comments_near_a_directive_are_fine(self):
        self.each(("A", CO), [
            ("src/a.js", '// @flow\n\nimport x from "y";\n// a\n', '// @flow\n\nimport x from "y";\n// b\n'),
            ("bin/a.sh", "# Copyright 2026 Acme\n# plain note\nrun\n", "# Copyright 2026 Acme\n# plain note 2\nrun\n"),
            ("src/a.go", "//go:build linux\n\npackage x\n// a\n", "//go:build linux\n\npackage x\n// b\n"),
            ("app/a.py", "# -*- coding: utf-8 -*-\n# a\nrun()\n", "# -*- coding: utf-8 -*-\n# b\nrun()\n"),
        ])

    def test_f12_swift_tools_version(self):
        self.each(CODE, [("Package.swift", "// swift-tools-version:5.5\nimport PackageDescription\n",
                          "// swift-tools-version:5.9\nimport PackageDescription\n")])

    def test_f13_an_exec_bit_change(self):
        self.base({"bin/hook.sh": "echo hi\n# a\n"})
        self.put({"bin/hook.sh": "echo hi\n# b\n"})
        os.chmod(self.repo.path("bin/hook.sh"), 0o755)
        self.assertEqual(self.files(self.ok())["bin/hook.sh"], CODE)

    def test_f14_bytes_that_are_not_utf8(self):
        self.each(CODE, [("bin/a.sh", b"# a\nrm -f caf\xe9\n", b"# b\nrm -f caf\xe8\n"),
                         ("app/a.py", b"# a\ns = 'caf\xe9'\n", b"# b\ns = 'caf\xe8'\n")])

    def test_f15_a_moved_comment_is_comment_only(self):
        self.each(("A", CO), [("app/a.py", "x = 1\n# keep sorted\ny = 2\nz = 3\n", "x = 1\ny = 2\n# keep sorted\nz = 3\n")])


class TestReviewSlash(ShapeCase):

    def test_f6_java_unicode_escapes(self):
        self.each(CODE, [
            ("src/A.java", "class A { static int n() {\n  // note\n  return 1;\n} }\n",
             "class A { static int n() {\n  // note \\u000a if (true) return 2;\n  return 1;\n} }\n"),
            ("src/A.java", 'String s = "\\u0022"; // a\n', 'String s = "\\u0022"; // b\n'),
        ])

    def test_f8_raw_strings_swift_and_cpp(self):
        self.each(CODE, [
            ("src/a.swift", 'let s = #"say " // b"#; run(1)\n', 'let s = #"say " // b"#; run(2)\n'),
            ("src/a.cpp", 'auto s = R"(say " // b)"; run(1);\n', 'auto s = R"(say " // b)"; run(2);\n'),
            ("src/a.cc", 'auto s = u8R"x(a " // b)x"; run(1);\n', 'auto s = u8R"x(a " // b)x"; run(2);\n'),
        ])

    def test_f8_dart_raw_strings(self):
        self.each(CODE, [
            ("lib/a.dart", "f(r'C:\\', 'x // y'); run(1);\n", "f(r'C:\\', 'x // y'); run(2);\n"),
            ("lib/a.dart", 'var s = r"""\n// x\n""";\n', 'var s = r"""\n// y\n""";\n'),
        ])
        self.fresh()
        self.each(("A", CO), [("lib/a.dart", "f(r'C:\\'); // a\n", "f(r'C:\\'); // b\n")])

    def test_f10_jsx_text_with_comment_markers(self):
        before = ("export const Help = () => (\n  <div>\n    <p>Block comments start with /* and</p>\n"
                  "    <button onClick={save}>Go</button>\n    <p>end with */ in JS.</p>\n  </div>\n);\n")
        self.each(CODE, [("src/Help.js", before, before.replace("save", "wipeAll"))])
        self.fresh()
        # .jsx/.tsx are markup files: today's level for a changed {handler} is the old prop rule (L1)
        self.each(("B", "new prop value"), [
            ("src/Help.jsx", before, before.replace("save", "wipeAll")),
            ("src/Help.tsx", "const A = () => <p>a // b</p>;<Btn onClick={save} />\n",
             "const A = () => <p>a // b</p>;<Btn onClick={wipeAll} />\n"),
        ])

    def test_f12_go_example_output(self):
        self.each(CODE, [
            ("src/x_test.go", 'package x\nimport "fmt"\nfunc Example() {\n\tfmt.Println("hi")\n\t// Output: hi\n}\n',
             'package x\nimport "fmt"\nfunc Example() {\n\tfmt.Println("hi")\n\t// Output: bye\n}\n'),
            ("src/x_test.go", 'package x\nfunc Example() {\n\tf()\n\t// Output:\n\t// hi\n}\n',
             'package x\nfunc Example() {\n\tf()\n\t// Output:\n\t// bye\n}\n'),
            ("src/x_test.go", 'package x\nfunc Example() {\n\tf()\n\t// Unordered output:\n\t// a\n}\n',
             'package x\nfunc Example() {\n\tf()\n\t// Unordered output:\n\t// b\n}\n'),
        ])


class TestReviewMarkup(ShapeCase):

    def test_f9_other_comment_endings(self):
        self.each(CODE, [
            ("web/a.html", "<p>a</p>\n<!-- a --!>\n<!-- b -->\n",
             "<p>a</p>\n<!-- a --!>\n<script>steal()</script>\n<!-- b -->\n"),
            ("web/a.html", "<p>a</p>\n<!--->\n<!-- end -->\n",
             '<p>a</p>\n<!--->\n<script src="https://x.example/e.js"></script>\n<!-- end -->\n'),
            ("web/a.html", "<p>a</p>\n<!-->\n<!-- end -->\n",
             "<p>a</p>\n<!-->\n<script>steal()</script>\n<!-- end -->\n"),
        ])

    def test_f9_raw_text_elements(self):
        cases = [("web/a.html", "<textarea><!-- </textarea> --></textarea>\n",
                  "<textarea><!-- </textarea><script>steal()</script> --></textarea>\n")]
        for tag in ("textarea", "title", "noscript", "xmp", "iframe", "noembed", "noframes", "TITLE"):
            cases.append(("web/a.html", "<%s><!-- a --></%s>\n" % (tag, tag), "<%s><!-- b --></%s>\n" % (tag, tag)))
        cases.append(("web/a.html", "<plaintext><!-- a -->\n", "<plaintext><!-- b -->\n"))
        self.each(CODE, cases)

    def test_f9_after_a_raw_text_element(self):
        self.each(("A", CO), [("web/a.html", "<textarea>x</textarea>\n<!-- a -->\n", "<textarea>x</textarea>\n<!-- b -->\n")])


class TestReview2Core(ShapeCase):

    def test_g1_an_apostrophe_inside_a_quoted_parameter_expansion(self):
        before = 'echo "${greet:-it\'s}"\n# don\'t panic\nf() { :; }\necho "a # b"; run 1\n'
        self.each(CODE, [("bin/a.sh", before, before.replace("run 1", "rm -rf ~/x")),
                         ("bin/a.zsh", before, before.replace("run 1", "rm -rf ~/x"))])

    def test_g4_a_yaml_tag_right_after_a_flow_bracket(self):
        self.each(CODE, [("ci/a.yml", 'k: [!!str "a # b", 1]\n', 'k: [!!str "a # b", 2]\n'),
                         ("ci/a.yml", 'k: {a: &x "a # b", b: 1}\n', 'k: {a: &x "a # b", b: 2}\n')])

    def test_g5_php_in_an_html_comment(self):
        self.each(CODE, [("web/a.html", "<body>\n<!-- note -->\n</body>\n", "<body>\n<!-- <?php echo 1; ?> -->\n</body>\n")])


class TestReview2Slash(ShapeCase):

    def test_g2_a_js_comment_holding_a_brace(self):
        self.each(CODE, [
            ("src/A.jsx", "export const A = () => (\n  <p>\n    Home // {page.title}\n  </p>\n);\n",
             "export const A = () => (\n  <p>\n    Home // {deleteAll()}\n  </p>\n);\n"),
            ("src/A.jsx", "export const A = () => <p>a /* {save()} */ b</p>;\n",
             "export const A = () => <p>a /* {wipe()} */ b</p>;\n"),
        ])

    def test_g3_a_comment_after_a_lone_slash_on_its_line(self):
        self.each(CODE, [
            ("src/a.js", 'x.split(/"/).join(" // "); run(1);\n', 'x.split(/"/).join(" // "); run(2);\n'),
            ("src/a.js", 'x.split(/"/).join(" /* "); run(1); /* x */\n', 'x.split(/"/).join(" /* "); run(2); /* x */\n'),
            ("src/a.ts", 'x.split(/"/).join(" // "); run(1);\n', 'x.split(/"/).join(" // "); run(2);\n'),
            ("src/a.swift", 'let r = #/"/#; let s = " // "; run(1)\n', 'let r = #/"/#; let s = " // "; run(2)\n'),
            # the safe side: a division before a trailing comment also falls back
            ("src/a.js", "a = b / c; // note\n", "a = b / c; // note 2\n"),
        ])

    def test_g3_other_slash_files_keep_a_comment_after_a_division(self):
        self.each(("A", CO), [("src/a.go", "a := b / c // note\n", "a := b / c // note 2\n"),
                            ("src/a.js", "// a / b\nrun();\n", "// a / c\nrun();\n")])


class TestReview3(ShapeCase):

    def test_h1_a_yaml_quote_after_a_flow_char_open_at_the_line_end(self):
        self.each(CODE, [
            ("ci/a.yml", 'msg: see [!x "a # note\nk: ["b # c", 1]\n', 'msg: see [!x "a # note\nk: ["b # c", 2]\n'),
            ("ci/a.yml", 'msg: see, "a # note\nk: ["b # c", 1]\n', 'msg: see, "a # note\nk: ["b # c", 2]\n'),
        ])

    def test_h1_a_closed_flow_quote_still_works(self):
        self.each(("A", CO), [("ci/a.yml", 'k: ["b # c", 1] # x\n', 'k: ["b # c", 1] # y\n')])

    def test_h2_a_lone_slash_then_a_string_that_runs_past_the_line(self):
        self.each(CODE, [
            ("src/a.js", "const parts = s.split(/`/);\nconst t = `a // b`; run(1);\n",
             "const parts = s.split(/`/);\nconst t = `a // b`; run(2);\n"),
            ("src/a.ts", "const parts = s.split(/`/);\nconst t = `a // b`; run(1);\n",
             "const parts = s.split(/`/);\nconst t = `a // b`; run(2);\n"),
        ])

    def test_h2_a_template_after_a_division_on_another_line_is_fine(self):
        self.each(("A", CO), [("src/a.js", "const h = w / 2;\nconst t = `a\nb`; // x\n", "const h = w / 2;\nconst t = `a\nb`; // y\n")])


class TestDeltaSignHits(unittest.TestCase):
    """Owner 2026-12-10: the files changed since a signed commit are judged by the same rules that plan an OWNER SIGN."""

    def repo_with(self, files):
        d = tempfile.mkdtemp(prefix="sign_delta_")
        self.addCleanup(subprocess.run, ["rm", "-rf", d])
        self.g = lambda *a: subprocess.run(["git", "-C", d] + list(a), check=True, capture_output=True, text=True).stdout
        self.g("init", "-q")
        self.g("config", "user.email", "t@t")
        self.g("config", "user.name", "t")
        self.d = d
        self.put(files, "signed")
        return self.g("rev-parse", "HEAD").strip()

    def put(self, files, msg):
        for rel, body in files.items():
            os.makedirs(os.path.dirname(os.path.join(self.d, rel)) or self.d, exist_ok=True)
            if body is None:
                self.g("rm", "-q", rel)
            else:
                with open(os.path.join(self.d, rel), "w") as fh:
                    fh.write(body)
        self.g("add", "-A")
        self.g("commit", "-q", "-m", msg)

    def hits(self, since):
        sys.path.insert(0, BIN)
        import agent_level
        return agent_level.delta_sign_hits(self.d, since, "HEAD")[1]

    def test_plain_code_and_text_plan_no_sign(self):
        s = self.repo_with({"app.js": "a()\n", "package-lock.json": "{}\n"})
        self.put({"app.js": "b()\n", "notes.md": "x\n"}, "delta")
        self.assertEqual(self.hits(s), [])

    def test_a_lockfile_deleted_plans_module_tests(self):
        s = self.repo_with({"app.js": "a()\n", "package-lock.json": "{}\n"})
        self.put({"package-lock.json": None}, "revert")
        self.assertEqual(self.hits(s), [("MODULE TESTS", ["package-lock.json"])])

    def test_a_removed_migration_line_plans_db_check(self):
        s = self.repo_with({"db/migrations/001.sql": "create table a (id int);\nselect 1;\n"})
        self.put({"db/migrations/001.sql": "create table a (id int);\n"}, "delta")
        self.assertEqual([h[0] for h in self.hits(s)], ["DB CHECK"])

    def test_a_bad_ref_raises(self):
        self.repo_with({"app.js": "a()\n"})
        sys.path.insert(0, BIN)
        import agent_level
        with self.assertRaises(agent_level.Stop):
            agent_level.delta_sign_hits(self.d, "0" * 40, "HEAD")

    def test_p2_an_add_only_edit_of_a_signed_migration_is_a_hit(self):
        s = self.repo_with({"db/migrations/001.sql": "drop table a;\n"})
        self.put({"db/migrations/001.sql": "drop table a;\ncreate table b (id int);\n"}, "delta")
        self.assertEqual(self.hits(s), [("DB CHECK", ["db/migrations/001.sql"])])

    def test_p3_a_scripts_only_edit_of_package_json_is_a_hit(self):
        s = self.repo_with({"package.json": '{"dependencies": {"a": "1"}, "scripts": {}}\n'})
        self.put({"package.json": '{"dependencies": {"a": "1"}, "scripts": {"x": "y"}}\n'}, "delta")
        self.assertEqual(self.hits(s), [("MODULE TESTS", ["package.json"])])

    def test_p7_a_widened_where_of_a_signed_data_script_is_a_hit(self):
        s = self.repo_with({"scripts/fix.py": 'q = "UPDATE accounts SET balance = 0 WHERE id < 100"\n'})
        self.put({"scripts/fix.py": 'q = "UPDATE accounts SET balance = 0 WHERE id < 100000"\n'}, "delta")
        self.assertEqual(self.hits(s), [("DATA CHECK", ["scripts/fix.py"])])

    def test_a_comment_only_edit_of_a_data_scripts_file_is_a_hit(self):
        s = self.repo_with({"agent_repo.conf": "data_scripts=ops/**\n", "ops/a.py": "# one\nrun()\n"})
        self.put({"ops/a.py": "# two\nrun()\n"}, "delta")
        self.assertEqual(self.hits(s), [("DATA CHECK", ["ops/a.py"])])

    def test_a_deleted_data_script_is_a_hit(self):
        s = self.repo_with({"scripts/fix.py": 'q = "DELETE FROM a"\n'})
        self.put({"scripts/fix.py": None}, "delta")
        self.assertEqual(self.hits(s), [("DATA CHECK", ["scripts/fix.py"])])

    def test_converter_code_under_a_migration_folder_is_no_db_hit(self):
        s = self.repo_with({"src/migration/a.ts": "a()\n"})
        self.put({"src/migration/a.ts": "b()\n"}, "delta")
        self.assertEqual(self.hits(s), [])

    def test_not_db_paths_keeps_a_migration_named_file_out_of_the_hits(self):
        s = self.repo_with({"agent_repo.conf": "not_db_paths=src/migration/**\n", "src/migration/0001_x.sql": "select 1;\n"})
        self.put({"src/migration/0001_x.sql": "select 2;\n"}, "delta")
        self.assertEqual(self.hits(s), [])


class TestMigrationDirKind(BlocksCase):
    """migration-dir-kind: a file under a migration folder is a DB migration only when it looks like one."""

    def kinds_after(self, paths, conf=None):
        self.base({"seed.txt": "x\n"}, conf)
        self.put(dict((p, "export const a = 1\n") for p in paths))
        r = self.check()
        got = self.files(r)
        for p in paths:
            self.assertIn(p, got, r.stdout)
        return dict((p, got[p][0]) for p in paths), r

    def test_real_migration_files_and_plain_code(self):
        paths = ["src/migration/convert.ts", "src/migrate/helper.js", "database/migrations/2024_01_01_000000_create_users_table.php",
                 "app/migrations/0001_initial.py", "db/migrate/20240101_add_x.rb", "db/migrate/add_x.rb",
                 "migrations/V1__init.sql", "alembic/versions/abc123_x.py", "alembic/env.py"]
        got, _ = self.kinds_after(paths)
        for p in ("src/migration/convert.ts", "src/migrate/helper.js", "alembic/env.py"):
            self.assertNotIn("migration", got[p].split("+"), p)
        for p in paths[2:8]:
            self.assertIn("migration", got[p].split("+"), p)

    def test_a_diff_of_converter_code_plans_no_db_check_or_sign(self):
        _, r = self.kinds_after(["src/migration/convert.ts", "src/migration/map.ts"])
        self.assertNotIn("DB CHECK", self.blocks(r))
        self.assertNotIn("OWNER SIGN", self.blocks(r))

    def test_not_db_paths_wins_over_the_name(self):
        got, r = self.kinds_after(["src/migration/0001_x.sql", "db/migrations/0001_x.sql"], conf="not_db_paths=src/migration/**\n")
        self.assertNotIn("migration", got["src/migration/0001_x.sql"].split("+"))
        self.assertIn("migration", got["db/migrations/0001_x.sql"].split("+"))

    def test_not_db_paths_alone_plans_no_db_check(self):
        _, r = self.kinds_after(["src/migration/0001_x.sql"], conf="not_db_paths=src/migration/**\n")
        self.assertNotIn("DB CHECK", self.blocks(r))

    def test_more_migration_names_and_files_beside_them(self):
        paths = ["src/Migrations/Version20240101120000.php", "orm/migrations/Migration20240101120000.ts",
                 "db/migration/R__views.sql", "db/migration/R__seed.txt",
                 "db/migrations/meta/_journal.json", "prisma/migrations/migration_lock.toml",
                 "Data/Migrations/AppDbContextModelSnapshot.cs", "app/migrate/helper.ts", "app/migrate/meta/other.json"]
        got, _ = self.kinds_after(paths)
        for p in paths[:7]:
            self.assertIn("migration", got[p].split("+"), p)
        for p in paths[7:]:
            self.assertNotIn("migration", got[p].split("+"), p)

    def test_not_db_paths_says_why(self):
        self.base({"seed.txt": "x\n"}, "not_db_paths=src/migration/**\n")
        self.put({"src/migration/0001_x.sql": "select 1;\n"})
        self.assertEqual(self.files(self.check())["src/migration/0001_x.sql"][1], "not_db_paths src/migration/**")

    def wildcard_first_part_is_refused(self, glob):
        self.base({"seed.txt": "x\n"}, "not_db_paths=%s\n" % glob)
        self.put({"db/migrations/0001_x.sql": "select 1;\n"})
        r = self.check()
        self.assertIn("migration", self.files(r)["db/migrations/0001_x.sql"][0].split("+"), glob)
        self.assertIn("DB CHECK", self.blocks(r), glob)

    def test_wildcard_first_part_star_slash_is_refused(self):
        self.wildcard_first_part_is_refused("*/")

    def test_wildcard_first_part_double_star_slash_is_refused(self):
        self.wildcard_first_part_is_refused("**/")

    def test_wildcard_first_part_star_slash_star_is_refused(self):
        self.wildcard_first_part_is_refused("*/*")

    def test_wildcard_first_part_double_star_sql_is_refused(self):
        self.wildcard_first_part_is_refused("**/*.sql")

    def test_wildcard_first_part_double_star_migrations_is_refused(self):
        self.wildcard_first_part_is_refused("**/migrations/**")

    def test_not_db_paths_keeps_the_data_scripts_reason(self):
        self.base({"seed.txt": "x\n"}, "data_scripts=src/migration/seed_*.ts\nnot_db_paths=src/migration/**\n")
        self.put({"src/migration/seed_users.ts": "q = 'DELETE FROM a'\n"})
        r = self.check()
        kinds, why = self.files(r)["src/migration/seed_users.ts"]
        self.assertEqual(kinds, "data-script")
        self.assertEqual(why, "data_scripts src/migration/seed_*.ts; not_db_paths src/migration/**")
        self.assertIn("DATA CHECK", self.blocks(r))

    def test_a_good_not_db_paths_item_with_inner_wildcard_still_works(self):
        self.base({"seed.txt": "x\n"}, "not_db_paths=apps/web/public/migrations/**\n")
        self.put({"apps/web/public/migrations/0001_x.sql": "select 1;\n"})
        self.assertEqual(self.files(self.check())["apps/web/public/migrations/0001_x.sql"][1], "not_db_paths apps/web/public/migrations/**")

    def test_not_db_paths_mixed_list_keeps_the_good_items(self):
        sys.path.insert(0, BIN)
        import agent_conf
        d = tempfile.mkdtemp(prefix="notdb_")
        self.addCleanup(subprocess.run, ["rm", "-rf", d])
        with open(os.path.join(d, "agent_repo.conf"), "w") as fh:
            fh.write("not_db_paths=**/migrations/**,apps/web/public/migrations/**,*/*,src/migration/**\n")
        found, notes = agent_conf.repo_conf(d)
        self.assertEqual(found["not_db_paths"], "apps/web/public/migrations/**,src/migration/**")
        self.assertEqual(len([n for n in notes if "not_db_paths item" in n]), 2, notes)

    def test_a_too_broad_not_db_paths_is_refused(self):
        self.base({"seed.txt": "x\n"}, "not_db_paths=**\n")
        self.put({"db/migrations/0001_x.sql": "select 1;\n"})
        self.assertIn("migration", self.files(self.check())["db/migrations/0001_x.sql"][0].split("+"))
        sys.path.insert(0, BIN)
        import agent_conf
        d = tempfile.mkdtemp(prefix="notdb_")
        self.addCleanup(subprocess.run, ["rm", "-rf", d])
        for glob in ("*", "**", "**/*", "migration", "*/", "*/*", "**/*.sql", "**/migrations/**", "?db/**", "[a]b/**"):
            with open(os.path.join(d, "agent_repo.conf"), "w") as fh:
                fh.write("not_db_paths=%s,src/migration/**\n" % glob)
            found, notes = agent_conf.repo_conf(d)
            self.assertEqual(found["not_db_paths"], "src/migration/**", glob)
            self.assertTrue(any(n.startswith("SETTINGS: not_db_paths item '%s'" % glob) for n in notes), notes)


class TestReviewDocs(BlocksCase):
    """review-rule-docs: the repo fact review_docs maps paths to the rule docs a reviewer opens; `check` prints one
    REVIEW DOCS line; a missing ui_standard file gives one warning line."""

    CONF = ("api_paths=apps/api/**\nui_paths=apps/web/**\n"
            "review_docs=apps/api/money/**:docs/MONEY.md,accounting/;ui_paths:docs/UI_STANDARDS.md\n")

    def lines(self, r, head):
        return [l for l in r.stdout.splitlines() if l.startswith(head)]

    def test_the_fact_parses_and_a_bad_entry_is_left_out_with_a_note(self):
        sys.path.insert(0, BIN)
        import agent_conf
        d = tempfile.mkdtemp(prefix="rdocs_")
        self.addCleanup(subprocess.run, ["rm", "-rf", d])
        with open(os.path.join(d, "agent_repo.conf"), "w") as fh:
            fh.write("review_docs=a/**:x.md;nocolon\n")
        found, notes = agent_conf.repo_conf(d)
        self.assertEqual(found["review_docs"], "a/**:x.md")
        self.assertTrue(any("review_docs" in n and "nocolon" in n for n in notes), notes)

    def test_a_diff_touching_a_mapped_path_prints_the_docs(self):
        r = self.run_case({"apps/api/money/pay.ts": "a()\n", "apps/api/other.ts": "a()\n"},
                          {"apps/api/money/pay.ts": "b()\n"}, conf=self.CONF)
        self.assertEqual(self.lines(r, "REVIEW DOCS: "), ["REVIEW DOCS: docs/MONEY.md, accounting/"])

    def test_a_fact_name_key_uses_that_fact_and_docs_join_in_entry_order(self):
        r = self.run_case({"apps/api/money/pay.ts": "a()\n", "apps/web/p.ts": "a()\n"},
                          {"apps/api/money/pay.ts": "b()\n", "apps/web/p.ts": "b()\n"}, conf=self.CONF)
        self.assertEqual(self.lines(r, "REVIEW DOCS: "),
                         ["REVIEW DOCS: docs/MONEY.md, accounting/, docs/UI_STANDARDS.md"])

    def test_a_diff_touching_no_mapped_path_prints_no_line(self):
        r = self.run_case({"apps/api/other.ts": "a()\n"}, {"apps/api/other.ts": "b()\n"}, conf=self.CONF)
        self.assertEqual(self.lines(r, "REVIEW DOCS"), [])

    def test_no_fact_no_line_no_error(self):
        r = self.run_case({"apps/api/money/pay.ts": "a()\n"}, {"apps/api/money/pay.ts": "b()\n"},
                          conf="api_paths=apps/api/**\n")
        self.assertEqual(self.lines(r, "REVIEW DOCS"), [])
        self.assertNotIn("review_docs", r.stdout)

    def test_a_set_ui_standard_with_a_missing_file_gives_one_warning(self):
        r = self.run_case({"apps/web/p.ts": "a()\n"}, {"apps/web/p.ts": "b()\n"},
                          conf=self.CONF + "ui_standard=docs/UI_STANDARDS.md\n")
        self.assertEqual(len(self.lines(r, "WARNING: ui_standard")), 1, r.stdout)

    def test_an_unset_ui_standard_with_no_file_prints_nothing(self):
        r = self.run_case({"apps/web/p.ts": "a()\n"}, {"apps/web/p.ts": "b()\n"}, conf=self.CONF)
        self.assertEqual(self.lines(r, "WARNING: ui_standard") + self.lines(r, "ui_standard not set"), [])

    def test_an_unset_ui_standard_with_a_docs_file_prints_one_hint(self):
        r = self.run_case({"apps/web/p.ts": "a()\n", "docs/UI_STANDARDS.md": "# ui\n"},
                          {"apps/web/p.ts": "b()\n"}, conf=self.CONF)
        self.assertEqual(self.lines(r, "ui_standard not set"),
                         ["ui_standard not set; docs/UI_STANDARDS.md found: set ui_standard=docs/UI_STANDARDS.md"])
        self.assertEqual(self.lines(r, "WARNING: ui_standard"), [])

    def test_unsafe_doc_items_are_left_out_with_a_note_and_a_doc_named_twice_prints_once(self):
        sys.path.insert(0, BIN)
        import agent_conf
        import agent_level
        d = tempfile.mkdtemp(prefix="rdocs_")
        self.addCleanup(subprocess.run, ["rm", "-rf", d])
        with open(os.path.join(d, "agent_repo.conf"), "w") as fh:
            fh.write("review_docs=src/**:../../etc/passwd,/Users/x/.ssh/id_rsa,.secrets/token,docs/.secrets/x,a.md,a.md\n")
        found, notes = agent_conf.repo_conf(d)
        self.assertEqual(found["review_docs"], "src/**:a.md,a.md")
        for bad in ("../../etc/passwd", "/Users/x/.ssh/id_rsa", ".secrets/token", "docs/.secrets/x"):
            self.assertIn("SETTINGS: review_docs doc '%s' left out (outside the repo or secret)" % bad, notes)
        raw = {"review_docs": "src/**:../../etc/passwd,/abs.md,.secrets/t,a.md,a.md,b.md"}
        self.assertEqual(agent_level.review_docs_for(raw, {"src/x.ts": "M"}), ["a.md", "b.md"])

    def test_an_existing_ui_standard_file_gives_no_warning_and_a_docs_path_works(self):
        r = self.run_case({"apps/web/p.ts": "a()\n", "docs/UI_STANDARDS.md": "# ui\n"},
                          {"apps/web/p.ts": "b()\n"}, conf=self.CONF + "ui_standard=docs/UI_STANDARDS.md\n")
        self.assertEqual(self.lines(r, "WARNING: ui_standard"), [])


class TestDbCopyFacts(BlocksCase):
    """db-check-copy: the repo facts db_copy and db_runbook name the copy and the runbook DB CHECK uses."""

    MIG = ({"db/migrations/0001.sql": "CREATE TABLE o (id int);\n"},
           {"db/migrations/0002.sql": "ALTER TABLE o ADD COLUMN note text;\n"})

    def lines(self, r):
        return [l for l in r.stdout.splitlines() if l.startswith("DB CHECK: ")]

    def conf_of(self, text):
        sys.path.insert(0, BIN)
        import agent_conf
        d = tempfile.mkdtemp(prefix="dbcopy_")
        self.addCleanup(subprocess.run, ["rm", "-rf", d])
        with open(os.path.join(d, "agent_repo.conf"), "w") as fh:
            fh.write(text)
        return agent_conf.repo_conf(d)

    def test_facts_parse(self):
        conf, notes = self.conf_of("db_copy=STAGING_DATABASE_URL\ndb_runbook=docs/PROD_MIGRATION_RUNBOOK.md\n")
        self.assertEqual((conf.get("db_copy"), conf.get("db_runbook")),
                         ("STAGING_DATABASE_URL", "docs/PROD_MIGRATION_RUNBOOK.md"))
        self.assertEqual(notes, [])

    def test_a_connection_string_is_refused_never_echoed(self):
        conf, notes = self.conf_of("db_copy=postgres://user:hunter2@host/db\n")
        self.assertNotIn("db_copy", conf)
        self.assertTrue(notes)
        self.assertNotIn("hunter2", "\n".join(notes))

    def test_migration_diff_prints_copy_and_runbook(self):
        r = self.run_case(*self.MIG, conf="db_copy=STAGING_DATABASE_URL\ndb_runbook=docs/PROD_MIGRATION_RUNBOOK.md\n")
        self.assertIn("DB CHECK: copy STAGING_DATABASE_URL, runbook docs/PROD_MIGRATION_RUNBOOK.md", self.lines(r))

    def test_unset_prints_the_no_fact_line(self):
        r = self.run_case(*self.MIG, conf="")
        self.assertIn("DB CHECK: no db_copy fact; ask the main manager, never invent a copy", self.lines(r))

    def test_no_migration_no_line(self):
        r = self.run_case({"a.txt": "x\n"}, {"a.txt": "y\n"}, conf="db_copy=STAGING\n")
        self.assertEqual(self.lines(r), [])

    def test_no_secret_value_in_output(self):
        secret = "hunter2" + "-value"
        r = self.run_case(*self.MIG, conf="db_copy=postgres://u:%s@h/d\n" % secret)
        self.assertNotIn(secret, r.stdout + r.stderr)


class TestRelatedClasses(unittest.TestCase):
    """fix-round-tests: the default selection is class level (owner 2026-12-22): the classes a task added or changed, the
    classes that call the changed code, the contract classes; a touched rule file runs the python guard files whole
    (guard-tests-stale-and-walkers). related_scope=wide turns it off."""

    CONF = ("related_cmd=python3 tests/run2.py {tests}\nguard_tests=tests/test_rules_text.py,tests/test_rules_structure.py\n"
            "rule_docs=PRINCIPLES.md,GLOSSARY.md,rules/*.md,agents/*.md,skills/*/SKILL.md\n")
    BASE = {
        "bin/agent_y.py": "def compute():\n    return 1\n\n\ndef other():\n    return 1\n\n\nTEST_NAME = 1\n",
        "bin/agent_lvl.py": "def run():\n    return 1\n",
        "tests/test_agent_lvl.py": "import agent_lvl\n\n\nclass TestLvl(object):\n    def test_a(self):\n        pass\n",
        "tests/test_agent_caller.py": "import agent_y\n\n\nclass TestCaller(object):\n    def test_a(self):\n        agent_y.other()\n",
        "bin/agent_blocks.py": "BLOCKS = 1\n",
        "bin/agent-file.sh": "#!/bin/sh\ncase \"$1\" in\n    check)\n        echo one;;\n    todo)\n        echo two;;\nesac\n",
        "tests/test_agent_y.py": ("import agent_y\n\n\nclass TestCompute(object):\n    def test_a(self):\n        agent_y.compute()\n\n\n"
                                 "class TestOther(object):\n    def test_b(self):\n        pass\n\n\n"
                                 "class TestOtherSub(TestOther):\n    pass\n"),
        "tests/test_agent_shell.py": ("import unittest\n\n\n"
                                      "class TestCheck(unittest.TestCase):\n    def test_a(self):\n        run('agent-file.sh', 'check', 'a')\n\n\n"
                                      "class TestTodo(unittest.TestCase):\n    def test_b(self):\n        run('agent-file.sh', 'todo', 'a')\n"),
        "tests/test_agent_namer.py": "# mentions agent_y.py and compute only in passing\nimport agent_z\ncompute = 1\n",
        "tests/test_rules_text.py": ("from x import read\n\n\nclass TestR8Table(object):\n    def test_a(self):\n        read('rules', 'checks.md')\n"
                                     "        read('bin', 'agent_blocks.py')\n\n\n"
                                     "class TestTestsRule(object):\n    def test_b(self):\n        read('rules', 'tests.md')\n\n\n"
                                     "class TestUnrelated(object):\n    def test_c(self):\n        read('rules', 'approval.md')\n"),
        "tests/test_rules_structure.py": "class TestS(object):\n    def test_a(self):\n        x = 'PRINCIPLES.md'\n",
        "tests/test_agent_lonely.py": "import agent_lonely\n\n\nclass TestLonely(object):\n    def test_a(self):\n        pass\n",
        "bin/agent_lonely.py": "X = 1\n",
        "rules/checks.md": "R8. Check blocks\n- a\n",
        "rules/tests.md": "W4. tests\n- a\n",
    }

    def run_change(self, changes, conf=None):
        d = tempfile.mkdtemp(prefix="rc_")
        self.addCleanup(subprocess.run, ["rm", "-rf", d])
        g = lambda *a: subprocess.run(["git", "-C", d] + list(a), check=True, capture_output=True, text=True).stdout
        g("init", "-q")
        g("config", "user.email", "t@t")
        g("config", "user.name", "t")
        files = dict(self.BASE)
        files["agent_repo.conf"] = self.CONF if conf is None else conf
        for rel, body in files.items():
            os.makedirs(os.path.dirname(os.path.join(d, rel)) or d, exist_ok=True)
            with open(os.path.join(d, rel), "w") as fh:
                fh.write(body)
        g("add", "-A")
        g("commit", "-q", "-m", "base")
        g("tag", "base")
        for rel, body in changes.items():
            with open(os.path.join(d, rel), "w") as fh:
                fh.write(body)
        r = run_level(self, ["check", "--base", "base"], d, dict(os.environ))
        out = {}
        for line in r.stdout.splitlines():
            for name in ("RELATED TESTS", "GUARD TESTS"):
                if line.startswith(name + ":"):
                    out[name] = line.split(":", 1)[1].split("| run:")[0].replace(",", " ").split()
                    if out[name][:2] == ["none", "found"]:
                        out[name] = []
        return out

    HELPER = {
        "tests/scripthelp.py": "import unittest\n\n\nclass ScriptCase(unittest.TestCase):\n    pass\n",
        "tests/test_agent_helper.py": (
            "from scripthelp import ScriptCase\n\n\nclass RootsCase(ScriptCase):\n    pass\n\n\n"
            "class _NotSetUpCase(RootsCase):\n    def setUp(self):\n        self.x = 1\n\n\n"
            "class TestReal(_NotSetUpCase):\n    def test_a(self):\n        pass\n\n\n"
            "class TestInherits(TestReal):\n    pass\n"),
        "tests/test_agent_mixin.py": (
            "import unittest\n\n\nclass _Fixture:\n    x = 1\n\n    def helper(self):\n        pass\n\n\n"
            "class TestWithMixin(_Fixture, unittest.TestCase):\n    def test_a(self):\n        pass\n"),
        "tests/test_agent_boardx.py": "import unittest\n\n\nclass BoardCase(unittest.TestCase):\n    def helper(self):\n        pass\n",
        "tests/test_agent_inputs.py": (
            "import unittest\nimport test_agent_boardx as tb\n\n\n"
            "class InputCase(tb.BoardCase):\n    def setUp(self):\n        self.x = 1\n\n\n"
            "class TestInput(InputCase):\n    def test_a(self):\n        pass\n"),
        "tests/test_agent_decor.py": (
            "import unittest\n\n\ndef only_own(cls):\n    own = set(vars(cls))\n    for n in dir(cls):\n"
            "        if n.startswith('test') and n not in own:\n            setattr(cls, n, None)\n    return cls\n\n\n"
            "class TestGate(unittest.TestCase):\n    def test_a(self):\n        pass\n\n\n"
            "@only_own\nclass Gate(TestGate):\n    def setUp(self):\n        self.x = 1\n\n\n"
            "class TestG1(Gate):\n    def test_b(self):\n        pass\n"),
    }

    # the shapes of a class that has tests no source reading finds (reviewer rounds 2 and 3)
    SHAPES = (
        "import unittest\n\n\n"
        "class TestS1(unittest.TestCase):\n    x = 1\n\n\ndef _fn(self):\n    pass\n\n\nTestS1.test_x = _fn\n\n\n"
        "def add(cls):\n    setattr(cls, 'test_y', _fn)\n\n\n"
        "class TestS2(unittest.TestCase):\n    x = 1\n\n\nadd(TestS2)\n\n\n"
        "def gen(cls):\n    setattr(cls, 'test_z', _fn)\n    delattr(cls, 'old') if hasattr(cls, 'old') else None\n    return cls\n\n\n"
        "@gen\nclass TestS3(unittest.TestCase):\n    x = 1\n\n\n"
        "class Meta(type):\n    def __new__(m, name, bases, ns):\n        ns['test_m'] = _fn\n        return super().__new__(m, name, bases, ns)\n\n\n"
        "class TestS4(unittest.TestCase, metaclass=Meta):\n    x = 1\n\n\n"
        "class TestS5(unittest.TestCase):\n    x = 1\n    for _n in ('a', 'b'):\n        locals()['test_' + _n] = _fn\n\n\n"
        "class Base(unittest.TestCase):\n    def __init_subclass__(cls, **kw):\n        super().__init_subclass__(**kw)\n"
        "        setattr(cls, 'test_k', _fn)\n\n\n"
        "class TestS6(Base):\n    x = 1\n\n\n"
        "class TestS7(unittest.TestCase):\n    x = 1\n    if x:\n        def test_n(self):\n            pass\n")

    def test_a_test_file_is_lexed_once_per_run_and_the_plan_is_the_same(self):
        # release-plan-timeout: changed files x test files re-lexed the same test files; a release of 338 files timed out
        from unittest import mock
        names = ("alpha", "beta", "gamma")
        shared = "// ../src/alpha ../src/beta ../src/gamma are named in this comment only\ntest('s', () => {})\n"
        self.BASE = dict(self.BASE, **dict(("src/%s.js" % n, "export const %s = 1\n" % n) for n in names))
        self.BASE.update({"tests/shared.test.js": shared,
                          "tests/all.test.js": "".join("import '../src/%s'\n" % n for n in names)})
        conf = "related_cmd=npx jest {tests}\n"
        changes = dict(("src/%s.js" % n, "export const %s = 2\n" % n) for n in names)
        want = ["tests/all.test.js"]
        self.assertEqual(self.run_change(changes, conf=conf).get("RELATED TESTS"), want)
        lexer, own = level_module().COMMENT_FAMILIES[".js"]
        seen = []

        def counting(text):
            seen.append(text)
            return lexer(text)
        with mock.patch.dict(level_module().COMMENT_FAMILIES, {".js": (counting, own)}):
            out = self.run_change(changes, conf=conf)
        self.assertEqual(out.get("RELATED TESTS"), want)
        self.assertEqual(seen.count(shared), 1)

    def test_a_changed_helper_base_class_is_never_selected_only_its_test_subclasses(self):
        # live 0.72.6: _NotSetUpCase / _PlainCase (no test_ method, own or inherited) came back as "0 tests ran" = red
        self.BASE = dict(self.BASE, **self.HELPER)
        body = self.HELPER["tests/test_agent_helper.py"].replace("self.x = 1", "self.x = 2")
        out = self.run_change({"tests/test_agent_helper.py": body})
        self.assertEqual(out.get("RELATED TESTS"), ["tests/test_agent_helper.py::TestInherits", "tests/test_agent_helper.py::TestReal"], out)

    def test_a_pytest_repo_keeps_every_class_the_count_filter_is_for_unittest_only(self):
        # round 6: in pytest a plain "class TestFoo:" with a test_ method holds a test
        src = "class TestFoo:\n    x = 1\n\n    def test_a(self):\n        pass\n"
        self.BASE = dict(self.BASE, **{"tests/test_pyt.py": src})
        conf = self.CONF.replace("related_cmd=python3 tests/run2.py {tests}", "related_cmd=python3 -m pytest {tests}")
        self.assertIn("pytest", conf)
        out = self.run_change({"tests/test_pyt.py": src.replace("x = 1", "x = 2")}, conf=conf)
        self.assertEqual(out.get("RELATED TESTS"), ["tests/test_pyt.py::TestFoo"], out)

    def test_a_plain_mixin_class_is_never_selected_only_its_test_subclass(self):
        # round 5: a class that is no TestCase ("_TestPluginRootFixture"): run2 says "returned ... not a test" = 0 tests ran
        self.BASE = dict(self.BASE, **self.HELPER)
        body = self.HELPER["tests/test_agent_mixin.py"].replace("x = 1", "x = 2")
        out = self.run_change({"tests/test_agent_mixin.py": body})
        self.assertEqual(out.get("RELATED TESTS"), ["tests/test_agent_mixin.py::TestWithMixin"], out)

    def test_a_helper_with_a_module_attribute_base_is_never_selected(self):
        # round 3: InputCase(tb.BoardCase), "import test_agent_board as tb": the loader counts 0 tests
        self.BASE = dict(self.BASE, **self.HELPER)
        body = self.HELPER["tests/test_agent_inputs.py"].replace("self.x = 1", "self.x = 2")
        out = self.run_change({"tests/test_agent_inputs.py": body})
        self.assertEqual(out.get("RELATED TESTS"), ["tests/test_agent_inputs.py::TestInput"], out)

    def test_a_class_whose_tests_need_a_module_on_pythonpath_is_still_selected(self):
        # round 4: run2 runs with PYTHONPATH = the tests folder + the inherited one and no -I; the count must see the same
        extra = tempfile.mkdtemp(prefix="pp_")
        self.addCleanup(subprocess.run, ["rm", "-rf", extra])
        with open(os.path.join(extra, "optdep_zz.py"), "w") as fh:
            fh.write("ON = True\n")
        old = os.environ.get("PYTHONPATH")
        os.environ["PYTHONPATH"] = extra + (os.pathsep + old if old else "")
        self.addCleanup(lambda: os.environ.__setitem__("PYTHONPATH", old) if old is not None else os.environ.pop("PYTHONPATH", None))
        src = ("import unittest\ntry:\n    import optdep_zz\n    ON = optdep_zz.ON\nexcept ImportError:\n    ON = False\n\n\n"
               "class TestOpt(unittest.TestCase):\n    x = 1\n\n\ndef _fn(self):\n    pass\n\n\nif ON:\n    TestOpt.test_a = _fn\n")
        self.BASE = dict(self.BASE, **{"tests/test_agent_opt.py": src})
        out = self.run_change({"tests/test_agent_opt.py": src.replace("x = 1", "x = 2")})
        self.assertEqual(out.get("RELATED TESTS"), ["tests/test_agent_opt.py::TestOpt"], out)

    def test_a_class_blanked_by_a_decorator_is_not_selected_its_subclass_is(self):
        self.BASE = dict(self.BASE, **self.HELPER)
        body = self.HELPER["tests/test_agent_decor.py"].replace("self.x = 1", "self.x = 2")
        out = self.run_change({"tests/test_agent_decor.py": body})
        self.assertEqual(out.get("RELATED TESTS"), ["tests/test_agent_decor.py::TestG1"], out)

    def test_a_class_with_inherited_tests_in_the_same_file_stays_selected(self):
        self.BASE = dict(self.BASE, **self.HELPER)
        body = self.HELPER["tests/test_agent_helper.py"].replace("class TestInherits(TestReal):\n    pass", "class TestInherits(TestReal):\n    x = 1")
        out = self.run_change({"tests/test_agent_helper.py": body})
        self.assertEqual(out.get("RELATED TESTS"), ["tests/test_agent_helper.py::TestInherits"], out)

    def test_a_class_that_gets_its_tests_in_an_odd_way_is_kept(self):
        self.BASE = dict(self.BASE, **{"tests/test_agent_shapes.py": self.SHAPES})
        out = self.run_change({"tests/test_agent_shapes.py": self.SHAPES.replace("x = 1", "x = 2")})
        got = out.get("RELATED TESTS", [])
        for n in range(1, 8):
            with self.subTest(shape=n):
                self.assertIn("tests/test_agent_shapes.py::TestS%d" % n, got, out)

    def test_a_class_with_tests_is_kept_and_a_class_without_is_dropped_in_every_test_file_of_this_repo(self):
        # the guard, both directions: for every unittest class of the repo's own tests/, the selection keeps it
        # exactly when the loader counts a test in it (no fail-open, no empty class kept)
        import glob as _glob
        import importlib
        import unittest as _u
        import agent_level
        top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        me = os.path.basename(__file__)
        files = sorted(os.path.relpath(f, top) for f in _glob.glob(os.path.join(top, "tests", "test_*.py"))
                       if os.path.basename(f) != me)
        wrong = []
        for f in files:
            try:
                mod = importlib.import_module(os.path.basename(f)[:-3])
            except BaseException:
                continue
            real = {}
            with open(os.path.join(top, f), encoding="utf-8", errors="replace") as fh:
                classes = agent_level.py_classes(fh.read())
            for c in classes:
                obj = getattr(mod, c["name"], None)
                if isinstance(obj, type):
                    real[c["name"]] = _u.TestLoader().loadTestsFromTestCase(obj).countTestCases() if issubclass(obj, _u.TestCase) else 0
            kept = agent_level.runnable_classes(top, f, sorted(real))
            for name, n in real.items():
                if (n > 0) != (name in kept):
                    wrong.append((f, name, n, name in kept))
        self.assertEqual(wrong, [])

    def test_a_changed_function_selects_only_the_classes_that_call_it(self):
        out = self.run_change({"bin/agent_y.py": self.BASE["bin/agent_y.py"].replace("compute():\n    return 1", "compute():\n    return 2")})
        self.assertEqual(out.get("RELATED TESTS"), ["tests/test_agent_y.py::TestCompute"], out)
        self.assertEqual(out.get("GUARD TESTS", []), [], out)

    def test_a_changed_test_class_selects_it_and_its_subclasses_only(self):
        body = self.BASE["tests/test_agent_y.py"].replace("def test_b(self):\n        pass", "def test_b(self):\n        assert 1")
        out = self.run_change({"tests/test_agent_y.py": body})
        self.assertEqual(out.get("RELATED TESTS"), ["tests/test_agent_y.py::TestOther", "tests/test_agent_y.py::TestOtherSub"], out)

    def test_a_change_outside_every_class_selects_the_whole_test_file(self):
        out = self.run_change({"tests/test_agent_y.py": "import os\n" + self.BASE["tests/test_agent_y.py"]})
        self.assertEqual(out.get("RELATED TESTS"), ["tests/test_agent_y.py"], out)

    def test_a_changed_shell_subcommand_selects_only_the_classes_that_run_it(self):
        out = self.run_change({"bin/agent-file.sh": self.BASE["bin/agent-file.sh"].replace("echo one", "echo uno")})
        self.assertEqual(out.get("RELATED TESTS"), ["tests/test_agent_shell.py::TestCheck"], out)

    def test_a_rules_touch_runs_the_listed_guard_files_whole(self):
        out = self.run_change({"rules/tests.md": "W4. tests\n- b\n"})
        self.assertEqual(out.get("GUARD TESTS"), ["tests/test_rules_structure.py", "tests/test_rules_text.py"], out)

    def test_a_blocks_or_checks_change_selects_only_the_r8_table_classes(self):
        for rel, body in (("bin/agent_blocks.py", "BLOCKS = 2\n"), ("rules/checks.md", "R8. Check blocks\n- b\n")):
            with self.subTest(file=rel):
                out = self.run_change({rel: body})
                both = (out.get("RELATED TESTS", []) + out.get("GUARD TESTS", []))
                self.assertIn("tests/test_rules_text.py::TestR8Table", both, out)
                self.assertNotIn("tests/test_rules_text.py::TestUnrelated", both, out)

    def test_a_code_file_with_no_class_hit_runs_its_own_test_file(self):
        out = self.run_change({"bin/agent_lonely.py": "X = 2\n"})
        self.assertEqual(out.get("RELATED TESTS"), ["tests/test_agent_lonely.py"], out)

    def test_a_touched_test_of_another_file_does_not_hide_the_own_test_of_a_code_file(self):
        body = self.BASE["tests/test_agent_y.py"].replace("def test_b(self):\n        pass", "def test_b(self):\n        assert 1")
        out = self.run_change({"bin/agent_lonely.py": "X = 2\n", "tests/test_agent_y.py": body})
        self.assertIn("tests/test_agent_lonely.py", out.get("RELATED TESTS", []), out)
        self.assertIn("tests/test_agent_y.py::TestOther", out.get("RELATED TESTS", []), out)

    def test_a_function_without_a_caller_runs_its_own_test_file_beside_an_unrelated_new_class(self):
        # the reviewer's probe F: run() in agent_lvl.py (a skipped name) and a new class in another test file
        out = self.run_change({"bin/agent_lvl.py": "def run():\n    return 2\n",
                               "tests/test_agent_namer.py": self.BASE["tests/test_agent_namer.py"] + "\n\nclass TestNew(object):\n    def test_n(self):\n        pass\n"})
        self.assertIn("tests/test_agent_lvl.py", out.get("RELATED TESTS", []), out)

    def test_a_module_level_line_after_a_function_is_not_that_functions_change(self):
        out = self.run_change({"bin/agent_y.py": self.BASE["bin/agent_y.py"].replace("TEST_NAME = 1", "TEST_NAME = 2")})
        self.assertEqual(out.get("RELATED TESTS"), ["tests/test_agent_y.py"], out)

    def test_no_wildcard_in_the_selection(self):
        out = self.run_change({"bin/agent_y.py": self.BASE["bin/agent_y.py"].replace("other():\n    return 1", "other():\n    return 3")})
        self.assertFalse(any("*" in t for t in out.get("RELATED TESTS", [])), out)

    def test_related_scope_wide_turns_the_class_level_off(self):
        out = self.run_change({"tests/test_agent_y.py": self.BASE["tests/test_agent_y.py"].replace("pass\n\n\nclass TestOtherSub", "pass  # x\n\n\nclass TestOtherSub")},
                              conf=self.CONF + "related_scope=wide\n")
        self.assertEqual(out.get("RELATED TESTS"), ["tests/test_agent_y.py"], out)


class TestTestGroupWhenPathsChange(unittest.TestCase):
    """city-tests-when-needed: test_group_<name>=<test files> : <paths> in agent_repo.conf. The group's test files are left
    out of the related tests when the diff touches none of its paths; touching one runs them as today."""

    CITY = ("import agent_city\n\n\nclass TestCity(object):\n    def test_a(self):\n"
            "        run('agent-file.sh', 'check')\n        read('hooks/hooks.json')\n")
    BASE = {
        "bin/agent_city.py": "X = 1\n",
        "bin/agent-file.sh": "#!/bin/sh\necho one\n",
        "hooks/hooks.json": "{\"a\": 1}\n",
        "tests/test_agent_city_page.py": CITY,
        "tests/test_agent_shell.py": "class TestShell(object):\n    def test_a(self):\n        run('agent-file.sh', 'check')\n",
    }
    CONF = ("related_cmd=python3 tests/run2.py {tests}\n"
            "test_group_city=tests/test_agent_city_*.py : bin/agent_city.py, hooks/hooks.json, skills/city\n")
    run_change = TestRelatedClasses.run_change

    def pick(self, changes, conf=None):
        return self.run_change(changes, conf=self.CONF if conf is None else conf).get("RELATED TESTS", [])

    def test_a_diff_outside_the_paths_selects_no_city_test(self):
        out = self.pick({"bin/agent-file.sh": "#!/bin/sh\necho two\n"})
        self.assertIn("tests/test_agent_shell.py", out)
        self.assertFalse([t for t in out if "city" in t], out)

    def test_a_diff_of_the_city_module_selects_the_city_tests(self):
        out = self.pick({"bin/agent_city.py": "X = 2\n"})
        self.assertTrue([t for t in out if "test_agent_city_page" in t], out)

    def test_a_diff_of_hooks_json_selects_the_city_tests(self):
        out = self.pick({"hooks/hooks.json": "{\"a\": 2}\n"})
        self.assertTrue([t for t in out if "test_agent_city_page" in t], out)

    def test_a_repo_with_no_such_fact_selects_as_today(self):
        out = self.pick({"bin/agent-file.sh": "#!/bin/sh\necho two\n"}, conf="related_cmd=python3 tests/run2.py {tests}\n")
        self.assertTrue([t for t in out if "test_agent_city_page" in t], out)
