"""Tests of skills/spec-page (requirements/spec-page.md, the Examples table).

    keep-out      the whole shipped skill folder holds no word of the source
                  company (names, product names, colours, its UI rule book);
                  the frame css holds no screen style of that company (.m-*, .t-*)
    build         build.sh "<Title>" body.html out.html <part>... writes one page:
                  title, head, tokens + frame + component css, the body, then the
                  named scripts in the given order; an unknown part is refused,
                  named, and no page is written
    brand colour  repo fact brand_color in agent_repo.conf of the git repo the
                  build runs in: unset = the standard token blue, a hex = the
                  page's accent token (the last --brand in the page), a bad value
                  = one warning line naming the key, standard blue
    samples       one per type; six on the shared frame, rebuilt from
                  examples/src/<name>.body.html by the line in
                  examples/src/manifest.txt they are byte-equal to the shipped page;
                  the analysis report is a Data layout folder (index.html + CSV)
    skill text    SKILL.md keeps the owner-approved rules; the design and question
                  skills and the design-mock agent point to spec-page; README lists
                  the command
    decisions.js  with a stub window.claude whose profile has no name, the answer
                  line shows the date only, never "Someone" (node stub DOM:
                  tests/spec_page_harness.js)
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from scripthelp import ROOT  # noqa: E402

SKILL = os.path.join(ROOT, "skills", "spec-page")
BUILD = os.path.join(SKILL, "build.sh")
PARTS = os.path.join(SKILL, "parts")
EXAMPLES = os.path.join(SKILL, "examples")
HARNESS = os.path.join(HERE, "spec_page_harness.js")

STANDARD_BLUE = "#2563eb"
BRAND_MARK = "/* brand_color */"
FRAME_TYPES = ("new-feature", "improvement", "flow", "owner-questions", "test-checklist", "reference-list")
TYPE_PARTS = {"new-feature": ("tabs", "views", "decisions"), "improvement": ("tabs", "views", "decisions"),
              "flow": ("tabs",), "owner-questions": ("tabs", "decisions"), "test-checklist": ("tabs", "tests"),
              "reference-list": ("tabs",)}

# the source company's words (requirements/spec-page.md Examples, plus the brief's keep-out list)
KEEP_OUT = [r"niagawan", r"\bv3\b", r"v4[\s_-]*plus", r"pospro", r"#0072ae", r"#00aeff", r"#5cc4ff",
            r"maverick", r"bryant", r"docs/ui_standards\.md", r"ui_standards", r"\bu-25\b",
            r"rules-draft", r"lastchange"]


def read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def skill_files():
    out = []
    for top, _dirs, files in os.walk(SKILL):
        for name in files:
            out.append(os.path.join(top, name))
    return sorted(out)


def first_line(path):
    for line in read(path).splitlines():
        if line.strip():
            return line
    return ""


class BuildCase(unittest.TestCase):
    """Runs build.sh by its absolute path from a throwaway folder (no git repo unless made one)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="spec-page-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.body = os.path.join(self.tmp, "body.html")
        with open(self.body, "w", encoding="utf-8") as fh:
            fh.write('<style>.op-x { color: red; }</style>\n<main id="op-body">Order label body</main>\n')
        self.out = os.path.join(self.tmp, "out.html")

    def build(self, *parts, title="Order Label Tests", cwd=None):
        return subprocess.run(["bash", BUILD, title, self.body, self.out] + list(parts),
                              cwd=cwd or self.tmp, capture_output=True, text=True, timeout=60)

    def git_repo(self, conf=None):
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(repo, "sub"))
        subprocess.run(["git", "init", "-q", repo], check=True, capture_output=True)
        if conf is not None:
            with open(os.path.join(repo, "agent_repo.conf"), "w", encoding="utf-8") as fh:
                fh.write(conf)
        return os.path.join(repo, "sub")


class TestKeepOut(unittest.TestCase):
    def test_skill_folder_exists(self):
        self.assertTrue(os.path.isfile(os.path.join(SKILL, "SKILL.md")))
        self.assertTrue(os.path.isfile(BUILD))

    def test_no_source_company_word_in_the_whole_skill_folder(self):
        hits = []
        for path in skill_files():
            try:
                text = read(path)
            except UnicodeDecodeError:
                continue
            for n, line in enumerate(text.splitlines(), 1):
                for pat in KEEP_OUT:
                    if re.search(pat, line, re.I):
                        hits.append("%s:%d: %s" % (os.path.relpath(path, ROOT), n, pat))
        self.assertEqual(hits, [])

    def test_frame_css_has_no_screen_styles_of_the_source_company(self):
        for name in os.listdir(PARTS):
            if not name.endswith(".css"):
                continue
            text = read(os.path.join(PARTS, name))
            self.assertIsNone(re.search(r"(^|[\s,}])\.(m|t)-[a-z]", text, re.M), name)


class TestBuild(BuildCase):
    def test_one_page_with_title_head_css_body_and_the_named_scripts_in_order(self):
        res = self.build("tabs", "tests")
        self.assertEqual(res.returncode, 0, res.stderr)
        page = read(self.out)
        self.assertIn("<title>Order Label Tests</title>", page)
        marks = [("<title>Order Label Tests</title>", "title"),
                 (first_line(os.path.join(PARTS, "head.html")), "head"),
                 (first_line(os.path.join(PARTS, "tokens.css")), "tokens css"),
                 (first_line(os.path.join(PARTS, "frame.css")), "frame css"),
                 (first_line(os.path.join(PARTS, "components.css")), "components css"),
                 ('<main id="op-body">Order label body</main>', "body"),
                 (first_line(os.path.join(PARTS, "tabs.js")), "tabs.js"),
                 (first_line(os.path.join(PARTS, "tests.js")), "tests.js")]
        at = []
        for mark, what in marks:
            self.assertTrue(mark, what)
            self.assertIn(mark, page, what)
        # each mark after the one before (scripts may repeat a first line such as <script>: search on from the last)
        pos = -1
        for mark, what in marks:
            nxt = page.find(mark, pos + 1)
            self.assertGreater(nxt, pos, "%s out of order" % what)
            pos = nxt
            at.append(what)
        self.assertEqual(len(at), len(marks))

    def test_scripts_not_named_are_left_out(self):
        res = self.build("tabs")
        self.assertEqual(res.returncode, 0, res.stderr)
        page = read(self.out)
        for part in ("decisions", "tests", "views"):
            body = read(os.path.join(PARTS, part + ".js"))
            self.assertNotIn(body.strip(), page, part)

    def test_every_script_part_exists(self):
        for part in ("tabs", "views", "decisions", "tests", "components"):
            self.assertTrue(os.path.isfile(os.path.join(PARTS, part + ".js")), part)

    def test_unknown_part_is_refused_and_named(self):
        res = self.build("tabs", "sparkles")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("sparkles", res.stderr)
        self.assertFalse(os.path.exists(self.out))

    def test_missing_body_is_refused(self):
        os.remove(self.body)
        res = self.build("tabs")
        self.assertNotEqual(res.returncode, 0)
        self.assertFalse(os.path.exists(self.out))


class TestBrandColour(BuildCase):
    def last_brand(self, page):
        found = re.findall(r"--brand\s*:\s*([^;}\s]+)", page)
        return found[-1].lower() if found else ""

    def test_unset_outside_a_repo_uses_the_standard_blue(self):
        res = self.build("tabs")
        self.assertEqual(res.returncode, 0, res.stderr)
        page = read(self.out)
        self.assertIn("--brand: " + STANDARD_BLUE, page)
        self.assertNotIn(BRAND_MARK, page)

    def test_unset_in_a_repo_without_the_key_uses_the_standard_blue(self):
        cwd = self.git_repo("version=1\nui_standard=UI_STANDARD.md\n")
        res = self.build("tabs", cwd=cwd)
        self.assertEqual(res.returncode, 0, res.stderr)
        page = read(self.out)
        self.assertIn("--brand: " + STANDARD_BLUE, page)
        self.assertNotIn(BRAND_MARK, page)

    def test_set_hex_is_the_accent_token_in_both_themes(self):
        cwd = self.git_repo("version=1\nbrand_color=#1A7F5A\n")
        res = self.build("tabs", cwd=cwd)
        self.assertEqual(res.returncode, 0, res.stderr)
        page = read(self.out)
        self.assertIn(BRAND_MARK, page)
        self.assertEqual(self.last_brand(page), "#1a7f5a")
        # the override comes after the dark theme tokens, so it wins in dark too
        self.assertGreater(page.find(BRAND_MARK), page.rfind('[data-theme="dark"]', 0, page.find(BRAND_MARK) + 1))

    def test_last_value_of_a_repeated_key_wins(self):
        cwd = self.git_repo("version=1\nbrand_color=#111111\nbrand_color=#C2410C\n")
        res = self.build("tabs", cwd=cwd)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.last_brand(read(self.out)), "#c2410c")

    def test_bad_value_warns_and_keeps_the_standard_blue(self):
        cwd = self.git_repo("version=1\nbrand_color=blue; } body { display:none\n")
        res = self.build("tabs", cwd=cwd)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("brand_color", res.stderr)
        page = read(self.out)
        self.assertNotIn(BRAND_MARK, page)
        self.assertNotIn("display:none", page)
        self.assertIn("--brand: " + STANDARD_BLUE, page)


class TestSamples(unittest.TestCase):
    def manifest(self):
        rows = {}
        for line in read(os.path.join(EXAMPLES, "src", "manifest.txt")).splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            name, title, parts = [x.strip() for x in line.split("|")]
            rows[name] = (title, parts.split())
        return rows

    def test_manifest_lists_the_six_frame_types(self):
        self.assertEqual(sorted(self.manifest()), sorted(FRAME_TYPES))

    def test_each_frame_sample_uses_the_frame_and_its_type_scripts(self):
        rows = self.manifest()
        frame = first_line(os.path.join(PARTS, "frame.css"))
        for name in FRAME_TYPES:
            page = read(os.path.join(EXAMPLES, name + ".html"))
            self.assertIn(frame, page, name)
            title, parts = rows[name]
            self.assertTrue(2 <= len(title.split()) <= 4, "%s: title %r" % (name, title))
            self.assertIn("<title>%s</title>" % title, page, name)
            for part in TYPE_PARTS[name]:
                self.assertIn(part, parts, "%s needs %s" % (name, part))

    def test_each_frame_sample_is_the_build_of_its_body(self):
        rows = self.manifest()
        tmp = tempfile.mkdtemp(prefix="spec-page-ex-")
        self.addCleanup(shutil.rmtree, tmp, True)
        for name in FRAME_TYPES:
            title, parts = rows[name]
            out = os.path.join(tmp, name + ".html")
            body = os.path.join(EXAMPLES, "src", name + ".body.html")
            res = subprocess.run(["bash", BUILD, title, body, out] + parts, cwd=tmp,
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(read(out), read(os.path.join(EXAMPLES, name + ".html")),
                             "%s.html is not the build of its body: rebuild it" % name)

    def test_decision_pages_carry_decision_cards(self):
        for name in ("new-feature", "improvement", "owner-questions"):
            self.assertRegex(read(os.path.join(EXAMPLES, name + ".html")), r'class="dec[ "][^>]*data-id=|data-id="[^"]+"[^>]*class="dec[ "]', name)

    def test_test_checklist_has_no_facts_row_and_no_decisions(self):
        page = read(os.path.join(EXAMPLES, "src", "test-checklist.body.html"))
        self.assertNotIn('id="decisions"', page)

    def test_analysis_report_is_a_data_layout_with_csv_sources(self):
        folder = os.path.join(EXAMPLES, "analysis")
        index = os.path.join(folder, "index.html")
        self.assertTrue(os.path.isfile(index))
        csvs = {f[:-4] for f in os.listdir(folder) if f.endswith(".csv")}
        self.assertTrue(csvs)
        page = read(index)
        self.assertNotIn(first_line(os.path.join(PARTS, "frame.css")), page)
        sources = set(re.findall(r'data-source="([^"]+)"', page)) - {"decisions"}
        self.assertTrue(sources)
        self.assertEqual(sources - csvs, set(), "data-source without a CSV file")
        for name in csvs:
            rows = read(os.path.join(folder, name + ".csv")).strip().splitlines()
            self.assertGreaterEqual(len(rows), 2, name)

    def test_no_page_says_someone(self):
        for path in skill_files():
            if path.endswith((".html", ".js")):
                text = read(path)
                for m in re.finditer(r"['\"`>]\s*Someone\b", text):
                    self.fail("%s shows 'Someone'" % os.path.relpath(path, ROOT))


class TestSkillText(unittest.TestCase):
    def test_skill_md_frontmatter(self):
        text = read(os.path.join(SKILL, "SKILL.md"))
        self.assertTrue(text.startswith("---\nname: spec-page\ndescription: "))

    def test_skill_md_keeps_the_owner_approved_rules(self):
        text = read(os.path.join(SKILL, "SKILL.md")).lower()
        for phrase in ("visual first", "points, not paragraphs", "real data only", "real reference",
                       "open question", "what we need from you", "a approve", "b change", "c on hold",
                       "d reject", '"profile"', "someone", "real device", "data", "private",
                       "brand_color", "ui_standard", "build.sh"):
            self.assertIn(phrase, text, phrase)

    def test_skill_md_names_every_type_and_its_sample(self):
        text = read(os.path.join(SKILL, "SKILL.md"))
        for name in FRAME_TYPES:
            self.assertIn("examples/%s.html" % name, text)
        self.assertIn("examples/analysis/", text)

    def test_design_and_question_skills_point_to_spec_page(self):
        for parts in (("skills", "design-lane", "SKILL.md"), ("skills", "design-plan", "SKILL.md"),
                      ("skills", "question", "SKILL.md"), ("agents", "design-mock.md")):
            self.assertIn("spec-page", read(os.path.join(ROOT, *parts)), "/".join(parts))

    def test_readme_lists_the_command(self):
        self.assertIn("`/auto-pipeline:spec-page`", read(os.path.join(ROOT, "README.md")))


class TestDecisionsScript(BuildCase):
    BODY = ('<main><section id="decisions"><p><span id="dec-prog"></span><span id="dec-bar"></span></p>'
            '<p id="dec-msg"></p>'
            '<div class="dec" data-id="d1"><span class="dec-n">1</span><span class="pill dec-status"></span></div>'
            '</section></main>\n')

    def run_page(self, profiles):
        with open(self.body, "w", encoding="utf-8") as fh:
            fh.write(self.BODY)
        res = self.build("decisions")
        self.assertEqual(res.returncode, 0, res.stderr)
        scenario = {"docs": {"d1": {"choice": "approve", "note": "", "by": "u1", "at": "2026-12-21T09:30:00.000Z"}},
                    "me": "u2", "profiles": profiles}
        run = subprocess.run(["node", HARNESS, self.out, json.dumps(scenario)],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_no_profile_name_shows_the_date_only(self):
        r = self.run_page({"u1": {}})
        by = r["by"]["d1"]
        self.assertTrue(by, r)
        self.assertNotIn("someone", by.lower())
        self.assertNotIn(" by ", by)
        self.assertRegex(by, r"\d")
        self.assertEqual(r["status"]["d1"], "Approved")

    def test_a_profile_name_is_shown(self):
        r = self.run_page({"u1": {"name": "Dana Reyes"}})
        self.assertIn("Dana Reyes", r["by"]["d1"])


if __name__ == "__main__":
    unittest.main()
