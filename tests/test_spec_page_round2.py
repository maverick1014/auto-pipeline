"""Tests of spec-page round 2 (requirements/spec-page-round2.md, the Examples table and the class contract).

    B1   the analysis sample saves decisions to a 3-segment collection; SKILL.md writes out the Data datasets
    B2   one class system: every class or id a js part uses is styled by a part's css and named in SKILL.md
    B3   tests.js result classes each have a rule in the css parts
    4    with a brand colour, every brand-coloured text in dark is >= 4.5:1 on the canvas and on the ask tint
    5-9  the css parts use only sp- classes (is- modifiers inside them), no .sp wrapper, no bare table rules
    7    one change marker, the Show changes toggle built into views.js
    10   manifest.txt lines name existing body files; the parts listed are the parts the body uses
    11   the helpers the rules require are in the parts and used once in the matching sample
    12   SpecUI.flow: centred, a waiting style
    13   SKILL.md check section: why headless, how to render 375 px, the taken class names
    14   build output mode 0644; .sp-role on one line; 8 role colours; a rule for a page with no resources
    bodies  every class in a sample body is a part class, the body's own prefix, or defined in its own <style>
"""

import json
import os
import re
import shutil
import stat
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
BRAND_CSS = os.path.join(SKILL, "brand-css.sh")
PARTS = os.path.join(SKILL, "parts")
EXAMPLES = os.path.join(SKILL, "examples")
SRC = os.path.join(EXAMPLES, "src")
HARNESS = os.path.join(HERE, "spec_page_harness.js")
CSS_PARTS = ("tokens.css", "frame.css", "components.css")
JS_PARTS = ("tabs", "views", "decisions", "tests", "find", "components")
BODY_PREFIX = {"new-feature": "nf-", "improvement": "im-", "flow": "fl-", "owner-questions": "oq-",
               "reference-list": "rl-", "test-checklist": "tc-"}
BASE_ELEMENTS = {"*", "html", "body", "main", "section", "h1", "h2", "h3", "p", "a", "code", "pre", "img", "svg",
                 "video", "iframe", ":root", ":focus-visible"}
OLD_FRAME = ("bar", "toc", "views", "view", "dec", "choice", "facts", "head", "tbl", "pill", "pts", "eyebrow",
             "sec-head", "new-mark", "newtag", "tests", "rbtn", "rnote", "tfilter", "area", "chips", "type", "tag",
             "lede", "ask", "panel", "next", "res", "mock", "seg", "sw-lbl")


def read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def skill_md():
    return read(os.path.join(SKILL, "SKILL.md"))


def css_text():
    return "\n".join(read(os.path.join(PARTS, n)) for n in CSS_PARTS)


def strip_comments(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def selectors(css):
    """Every complex selector of every rule (at-rule preludes skipped), comments removed."""
    out = []
    css = strip_comments(css)
    for m in re.finditer(r"([^{}]+)\{", css):
        pre = m.group(1).strip()
        if not pre or pre.startswith("@"):
            continue
        for s in pre.split(","):
            s = s.strip()
            if s and not re.match(r"^(from|to|\d+%)$", s):
                out.append(s)
    return out


def rules(css):
    """(selector text, declarations) pairs; nested @media blocks are flattened."""
    css = strip_comments(css)
    out = []
    for m in re.finditer(r"([^{}@]+)\{([^{}]*)\}", css):
        out.append((m.group(1).strip(), m.group(2)))
    return out


def classes_in(sel):
    return re.findall(r"\.(-?[_a-zA-Z][\w-]*)", re.sub(r"\[[^\]]*\]|\([^)]*\)", "", sel))


def styled_classes():
    out = set()
    for s in selectors(css_text()):
        out.update(classes_in(s))
    return out


def js_part(name):
    return read(os.path.join(PARTS, name + ".js"))


def js_names(src):
    """Classes and ids a js part uses: selectors in query calls, getElementById, className, classList,
    class="..." inside template strings."""
    cls, ids = set(), set()
    for m in re.finditer(r"(?:querySelector(?:All)?|closest|matches)\(\s*(['\"`])(.*?)\1", src):
        sel = m.group(2)
        cls.update(classes_in(sel))
        ids.update(re.findall(r"#([\w-]+)", sel))
    for m in re.finditer(r"getElementById\(\s*(['\"`])([^'\"`]+)\1\s*\)", src):
        ids.add(m.group(2))
    for m in re.finditer(r"className\s*=\s*(['\"`])([^'\"`$]*)\1", src):
        cls.update(m.group(2).split())
    for m in re.finditer(r"classList\.(?:add|remove|toggle|contains)\(\s*(['\"`])([\w-]+)\1", src):
        cls.add(m.group(2))
    for m in re.finditer(r"class=\"([^\"$]*)\"", src):
        cls.update(m.group(1).split())
    for m in re.finditer(r"'class':\s*'([^']*)'", src):
        cls.update(m.group(1).split())
    return cls, ids


def manifest():
    rows = {}
    for line in read(os.path.join(SRC, "manifest.txt")).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        name, title, parts = [x.strip() for x in line.split("|")]
        rows[name] = (title, parts.split())
    return rows


def hexrgb(h):
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def mix(a, pa, b):
    """color-mix(in srgb, a pa%, b): per channel in the sRGB space."""
    return [round(x * pa / 100.0 + y * (100 - pa) / 100.0) for x, y in zip(a, b)]


def lum(rgb):
    def ch(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


# ---------------------------------------------------------------- B1
class TestB1AnalysisStore(unittest.TestCase):
    def test_decisions_save_to_a_three_segment_collection(self):
        page = read(os.path.join(EXAMPLES, "analysis", "index.html"))
        paths = re.findall(r"db\.doc\(\s*'([^']*)'\s*\+", page)
        self.assertTrue(paths, "no db.doc('<collection>/' + id) write in the analysis sample")
        for p in paths:
            segs = [s for s in p.split("/") if s]
            self.assertEqual(len(segs), 3, "%r: a collection path needs 3 segments, e.g. data/team/decisions/" % p)

    def test_skill_md_writes_out_the_data_datasets_and_the_store_path(self):
        text = skill_md()
        for needle in ("dash/meta", "datasets/headline", "datasets/reasons", "datasets/decisions",
                       "data/team/decisions", "kind"):
            self.assertIn(needle, text, needle)


# ---------------------------------------------------------------- B2, B3
class TestB2OneClassSystem(unittest.TestCase):
    def test_skill_md_says_the_decision_progress_sits_in_sp_dec_top(self):
        # #sp-dec-msg and #sp-dec-prog are styled only inside .sp-dec-top
        line = [l for l in skill_md().splitlines() if "#sp-dec-msg" in l]
        self.assertTrue(line)
        self.assertTrue(any(re.search(r"inside\s+`?\.sp-dec-top", l) for l in line), "say #sp-dec-msg / #sp-dec-prog sit inside .sp-dec-top")

    def test_every_js_part_exists(self):
        for name in JS_PARTS:
            self.assertTrue(os.path.isfile(os.path.join(PARTS, name + ".js")), name)

    def test_every_class_a_js_part_uses_is_sp_or_is_and_styled_by_a_part(self):
        styled = styled_classes()
        for name in JS_PARTS:
            cls, _ = js_names(js_part(name))
            for c in sorted(cls):
                with self.subTest(part=name, cls=c):
                    self.assertTrue(c.startswith(("sp-", "is-")), "%s.js uses an unprefixed class %r" % (name, c))
                    self.assertIn(c, styled, "%s.js uses %r, no css part styles it" % (name, c))

    def test_every_class_and_id_a_js_part_uses_is_named_in_skill_md(self):
        text = skill_md()
        for name in JS_PARTS:
            if name == "components":
                continue  # SpecUI draws its own pieces; SKILL.md names the helpers
            cls, ids = js_names(js_part(name))
            for c in sorted(cls):
                if c.startswith("is-"):
                    continue
                with self.subTest(part=name, cls=c):
                    self.assertRegex(text, r"(?<![\w-])\.?%s(?![\w-])" % re.escape(c), "%s.js class %r not in SKILL.md" % (name, c))
            for i in sorted(ids):
                with self.subTest(part=name, id=i):
                    self.assertTrue(i.startswith("sp-"), "%s.js reads id %r: ids start with sp-" % (name, i))
                    self.assertIn("#" + i, text, "%s.js id %r not in SKILL.md" % (name, i))

    def test_no_js_part_builds_a_class_or_id_from_pieces(self):
        for name in JS_PARTS:
            src = js_part(name)
            with self.subTest(part=name):
                self.assertIsNone(re.search(r"getElementById\(\s*['\"][^'\"]*['\"]\s*\+", src), "id built from pieces")
                self.assertIsNone(re.search(r"className\s*=\s*['\"][\w-]+-['\"]\s*\+", src), "class built from pieces")

    def test_the_old_frame_names_are_gone_from_the_parts(self):
        styled = styled_classes()
        for old in OLD_FRAME:
            with self.subTest(cls=old):
                self.assertNotIn(old, styled)
        for name in JS_PARTS:
            cls, ids = js_names(js_part(name))
            for old in OLD_FRAME:
                self.assertNotIn(old, cls, "%s.js still uses .%s" % (name, old))
            for old in ("dec-prog", "dec-bar", "dec-msg", "k-pend", "k-block", "t-msg"):
                self.assertNotIn(old, ids, "%s.js still reads #%s" % (name, old))


class TestB3TestRows(unittest.TestCase):
    def test_tests_js_result_classes_each_have_a_rule(self):
        styled = styled_classes()
        cls, _ = js_names(js_part("tests"))
        for c in ("sp-tests", "sp-rbtn", "sp-rnote", "sp-area-bar", "sp-tfilter"):
            self.assertIn(c, cls | styled, c)
            self.assertIn(c, styled, c)
        css = strip_comments(css_text())
        for r in ("pass", "fail", "blk"):
            self.assertRegex(css, r"\.sp-tests\s+tr\.is-%s\b" % r, "row class is-%s" % r)
            self.assertRegex(css, r"\.sp-area-bar\s+i\.is-%s\b" % r, "bar piece is-%s" % r)
            self.assertRegex(css, r"\.sp-choice\[aria-pressed=\"true\"\]\[data-choice=\"%s\"\]|\[data-choice=\"%s\"\]\[aria-pressed=\"true\"\]" % (r, r),
                             "pressed button %s" % r)
        self.assertRegex(css, r"td\.is-when\b")
        # the not-run dash is muted: tests.js gives it the class the css styles
        self.assertIn("'sp-none'", js_part("tests"))
        self.assertIn("sp-none", styled)
        js = js_part("tests")
        self.assertNotIn("'r-' +", js)
        self.assertNotIn("data-r", js.replace("data-rr", ""))


# ---------------------------------------------------------------- 4
class TestDarkBrandText(unittest.TestCase):
    DARK_CANVAS = "#0f141b"

    def brand_dark(self, brand):
        tmp = tempfile.mkdtemp(prefix="spec-brand-")
        self.addCleanup(shutil.rmtree, tmp, True)
        subprocess.run(["git", "init", "-q", tmp], check=True, capture_output=True)
        with open(os.path.join(tmp, "agent_repo.conf"), "w", encoding="utf-8") as fh:
            fh.write("brand_color=%s\n" % brand)
        out = subprocess.run(["bash", BRAND_CSS, tmp], capture_output=True, text=True, timeout=30).stdout
        line = [l for l in out.splitlines() if l.startswith(':root:not(#sp-brand)[data-theme="dark"]')]
        self.assertTrue(line, out)
        return line[0]

    def resolve(self, decl, brand):
        """A dark token: a hex, or color-mix(in srgb, <brand|hex> N%, <hex>)."""
        decl = decl.strip()
        m = re.match(r"color-mix\(in srgb,\s*(#[0-9a-fA-F]{3,6})\s+(\d+)%,\s*(#[0-9a-fA-F]{3,6})\)", decl)
        if m:
            return mix(hexrgb(m.group(1)), int(m.group(2)), hexrgb(m.group(3)))
        self.assertRegex(decl, r"^#[0-9a-fA-F]{3,6}$")
        return hexrgb(decl)

    def test_text_never_uses_the_raw_brand_token(self):
        for sel, decl in rules(css_text()):
            for m in re.finditer(r"(?<![-\w])(color|fill)\s*:\s*var\(--brand\)", decl):
                self.fail("%s uses --brand as text (%s): use --brand-ink" % (sel, m.group(0)))

    def test_dark_brand_ink_reads_on_the_canvas_and_on_the_ask_tint(self):
        # the review found very dark brands under 4.5:1 (#000000, #000080, #0b0b45); the corners of the RGB cube too
        for brand in ("#1d4ed8", "#0f766e", "#2563eb", "#7c3aed", "#b45309", "#111827", "#000000", "#000080",
                      "#0b0b45", "#000040", "#100000", "#001000", "#202020", "#400040", "#004000", "#800000",
                      "#ff0000", "#00ff00", "#0000ff", "#ffff00", "#00ffff", "#ff00ff", "#ffffff", "#808080"):
            with self.subTest(brand=brand):
                line = self.brand_dark(brand)
                toks = dict(re.findall(r"--([\w-]+):\s*([^;]+);", line))
                ink = self.resolve(toks["brand-ink"], brand)
                tint = self.resolve(toks["brand-tint"], brand)
                canvas = hexrgb(self.DARK_CANVAS)
                self.assertGreaterEqual(contrast(ink, canvas), 4.5, "on canvas")
                self.assertGreaterEqual(contrast(ink, tint), 4.5, "on the ask tint")


# ---------------------------------------------------------------- 5, 6, 8, 9
class TestCssPrefix(unittest.TestCase):
    def test_every_class_in_the_css_parts_is_sp_or_is(self):
        for name in CSS_PARTS:
            for s in selectors(read(os.path.join(PARTS, name))):
                for c in classes_in(s):
                    with self.subTest(part=name, sel=s):
                        self.assertTrue(c.startswith(("sp-", "is-")), "%s: unprefixed class .%s in %r" % (name, c, s))

    def test_no_sp_wrapper_class(self):
        for s in selectors(css_text()):
            self.assertNotIn("sp", classes_in(s), "rule needs a .sp parent: %r" % s)

    def test_every_selector_has_an_sp_class_or_is_a_base_element(self):
        for s in selectors(css_text()):
            if any(c.startswith("sp-") for c in classes_in(s)):
                continue
            if "#sp-brand" in s or "[data-theme" in s:
                continue
            bare = re.sub(r"::?[\w-]+(\([^)]*\))?", "", s).strip()
            parts = [p for p in re.split(r"[\s>+~]+", bare) if p]
            with self.subTest(sel=s):
                self.assertTrue(all(p in BASE_ELEMENTS or p == "" for p in parts) or s in BASE_ELEMENTS,
                                "%r is neither an sp- rule nor a page-base element rule" % s)

    def test_typography_helpers_are_prefixed(self):
        tokens = strip_comments(read(os.path.join(PARTS, "tokens.css")))
        for old in ("body", "small", "label", "code"):
            self.assertIsNone(re.search(r"(^|\s|,)\.%s\s*[{,]" % old, tokens), ".%s" % old)
        for new in ("body", "small", "label", "code"):
            self.assertIn(".sp-text-%s" % new, tokens)

    def test_mock_switch_and_chart_piece_do_not_share_a_name(self):
        css = strip_comments(css_text())
        self.assertNotRegex(css, r"\.sp-hbar\s+\.sp-seg\b")
        self.assertIn(".sp-hbar-seg", css)
        self.assertNotIn("'sp-seg'", js_part("components"))

    def test_tables_draw_one_line_between_rows(self):
        for sel, decl in rules(css_text()):
            last = re.split(r"[\s>+~]+", sel.split(",")[-1].strip())[-1]
            if re.match(r"^(td|th|tr|table)(:|$)", last) and not classes_in(sel):
                self.fail("bare table rule %r: style tables through .sp-table only" % sel)
        tops = [s for s, d in rules(css_text()) if re.search(r"\btd\b", s) and "border-top" in d and "sp-table" in s]
        bottoms = [s for s, d in rules(css_text()) if re.search(r"\btd\b", s) and "border-bottom" in d and "sp-table" in s]
        self.assertFalse(tops and bottoms, "sp-table td has a top and a bottom border: %r %r" % (tops, bottoms))


# ---------------------------------------------------------------- 7
class TestChangeMarker(unittest.TestCase):
    def test_one_marker_rounded_red_dotted_with_its_label(self):
        found = False
        for sel, decl in rules(css_text()):
            if re.fullmatch(r"\.sp-change", sel.strip()):
                found = True
                self.assertIn("dotted", decl)
                self.assertIn("var(--change)", decl)
                self.assertIn("radius", decl)
        self.assertTrue(found)
        css = strip_comments(css_text())
        self.assertRegex(css, r"\.sp-change::after\s*\{[^}]*attr\(data-change\)")
        self.assertRegex(css, r"html\.is-plain \.sp-change")
        self.assertNotIn("new-mark", css)
        self.assertNotIn("newtag", re.sub(r"sp-newtag", "", css))

    def test_views_js_owns_the_show_changes_toggle(self):
        js = js_part("views")
        self.assertIn("data-sp-show-changes", js)
        self.assertIn("is-plain", js)


# ---------------------------------------------------------------- 10
class TestManifest(unittest.TestCase):
    def test_header_names_the_body_files(self):
        text = read(os.path.join(SRC, "manifest.txt"))
        self.assertNotRegex(text, r"src/<name>\.html")
        self.assertIn(".body.html", text)

    def test_each_line_names_an_existing_body_and_the_parts_it_uses(self):
        for name, (title, parts) in manifest().items():
            body_path = os.path.join(SRC, name + ".body.html")
            with self.subTest(name=name):
                self.assertTrue(os.path.isfile(body_path), body_path)
                body = read(body_path)
                self.assertEqual("components" in parts, "SpecUI." in body, "components iff SpecUI is used")
                self.assertEqual("views" in parts, "sp-views" in body, "views iff page tabs")
                self.assertEqual("decisions" in parts, bool(re.search(r"sp-dec\b[^\"]*\"[^>]*data-id=|data-id=\"[^\"]+\"[^>]*class=\"sp-dec\b", body)),
                                 "decisions iff decision cards")
                self.assertEqual("tests" in parts, "sp-tests" in body, "tests iff a test table")
                self.assertEqual("find" in parts, "sp-find" in body, "find iff a find bar")
                self.assertEqual(parts[0], "tabs")


# ---------------------------------------------------------------- 11
class TestRequiredHelpers(unittest.TestCase):
    def test_build_accepts_the_find_part(self):
        tmp = tempfile.mkdtemp(prefix="spec-find-")
        self.addCleanup(shutil.rmtree, tmp, True)
        body = os.path.join(tmp, "b.html")
        with open(body, "w", encoding="utf-8") as fh:
            fh.write("<main></main>\n")
        res = subprocess.run(["bash", BUILD, "Find Part Test", body, os.path.join(tmp, "o.html"), "tabs", "find"],
                             cwd=tmp, capture_output=True, text=True, timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_find_part_drives_the_find_bar(self):
        js = js_part("find")
        for needle in ("sp-find", "sp-search", "sp-fchip", "sp-found", "sp-ref", "is-removed", "data-toggle", "data-group"):
            self.assertIn(needle, js, needle)
        css = strip_comments(css_text())
        self.assertRegex(css, r"\.sp-find\s*\{[^}]*position:\s*sticky[^}]*top:\s*var\(--sp-bar-h")
        self.assertIn("--sp-bar-h", js_part("tabs"))

    def test_new_rows_are_green_and_before_now_cells_exist(self):
        css = strip_comments(css_text())
        self.assertRegex(css, r"\.sp-ref\s+tr\.is-new\s+td\s*\{[^}]*background:\s*var\(--success-tint\)")
        self.assertRegex(css, r"td\.is-before\s*\{[^}]*line-through")
        self.assertIn("td.is-now", css)

    def test_option_table_stacks_to_cards_on_a_phone(self):
        css = strip_comments(css_text())
        m = re.search(r"@media\s*\(max-width:\s*(\d+)px\)\s*\{[^@]*?\.sp-table\.is-stack", css)
        self.assertTrue(m, "no phone rule for .sp-table.is-stack")
        self.assertRegex(css, r"\.sp-table\.is-stack\s+td\[data-label\]::before\s*\{[^}]*attr\(data-label\)")

    def test_test_filter_keys(self):
        js = js_part("tests")
        for k in ("all", "not", "fail", "noneed"):
            self.assertRegex(js, r"['\"]%s['\"]" % k, k)
        body = read(os.path.join(SRC, "test-checklist.body.html"))
        for k in ("all", "not", "fail", "noneed"):
            self.assertIn('data-f="%s"' % k, body)

    def test_each_helper_is_used_in_its_sample(self):
        oq = read(os.path.join(SRC, "owner-questions.body.html"))
        self.assertIn("data-sp-glance=", oq)
        self.assertIn("sp-table is-stack", oq)
        rl = read(os.path.join(SRC, "reference-list.body.html"))
        for needle in ("sp-find", "sp-search", "is-before", "is-now", "is-new"):
            self.assertIn(needle, rl, needle)
        tc = read(os.path.join(SRC, "test-checklist.body.html"))
        self.assertIn("sp-tfilter", tc)
        for name in ("new-feature", "improvement"):
            body = read(os.path.join(SRC, name + ".body.html"))
            self.assertIn("data-sp-show-changes", body, name)
            self.assertIn("sp-change", body, name)

    def test_samples_carry_no_own_script_for_a_part_helper(self):
        rl = read(os.path.join(SRC, "reference-list.body.html"))
        self.assertNotRegex(rl, r"addEventListener\(\s*['\"]input['\"]", "the find bar search is the find part's job")
        for name in ("new-feature", "improvement"):
            body = read(os.path.join(SRC, name + ".body.html"))
            self.assertNotRegex(body, r"is-plain", "%s: the Show changes toggle is views.js's job" % name)


class TestGlanceAnswer(unittest.TestCase):
    """decisions.js writes the live answer into [data-sp-glance=<id>] (harness: tests/spec_page_harness.js)."""

    BODY = ('<main><table><tr><td data-sp-glance="d1">x</td><td data-sp-glance="d2">x</td></tr></table>'
            '<section id="decisions"><div class="sp-dec-top"><span id="sp-dec-prog"></span>'
            '<div class="sp-dec-bar"><i id="sp-dec-bar"></i></div></div><p id="sp-dec-msg"></p>'
            '<div class="sp-dec" data-id="d1"><div class="sp-dec-head"><span class="sp-dec-n">1</span><h3>One</h3>'
            '<span class="sp-pill sp-dec-status"></span></div></div>'
            '<div class="sp-dec" data-id="d2"><div class="sp-dec-head"><span class="sp-dec-n">2</span><h3>Two</h3>'
            '<span class="sp-pill sp-dec-status"></span></div></div>'
            '</section></main>\n')

    def test_the_live_answer_reaches_at_a_glance(self):
        tmp = tempfile.mkdtemp(prefix="spec-glance-")
        self.addCleanup(shutil.rmtree, tmp, True)
        body, out = os.path.join(tmp, "b.html"), os.path.join(tmp, "o.html")
        with open(body, "w", encoding="utf-8") as fh:
            fh.write(self.BODY)
        res = subprocess.run(["bash", BUILD, "Glance Test", body, out, "decisions"], cwd=tmp,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        scenario = {"docs": {"d1": {"choice": "approve", "note": "Fine by me", "by": "u1", "at": "2026-12-21T09:30:00.000Z"}},
                    "me": "u2", "profiles": {}}
        run = subprocess.run(["node", HARNESS, out, json.dumps(scenario)], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        r = json.loads(run.stdout)
        self.assertIn("Approved", r["glance"]["d1"])
        self.assertIn("Fine by me", r["glance"]["d1"])
        self.assertEqual(r["glance"]["d2"].strip(), "—")


# ---------------------------------------------------------------- 12
class TestFlowDiagram(unittest.TestCase):
    def test_a_flow_drawn_after_load_starts_centred(self):
        # SpecUI.flow draws on DOMContentLoaded, after tabs.js ran its centre(): centre again on 'load' (round 4: one late
        # centre is enough; 'load' always comes after every DOMContentLoaded drawing), or flow centres itself
        tabs, comp = js_part("tabs"), js_part("components")
        tabs_late = re.search(r"addEventListener\(\s*['\"]load['\"]\s*,\s*centre", tabs)
        flow_self = re.search(r"scrollLeft\s*=", comp)
        self.assertTrue(tabs_late or flow_self, "nothing centres a flow drawn after tabs.js ran")


    def test_waiting_style_and_centred(self):
        css = strip_comments(css_text())
        self.assertRegex(css, r"\.sp-dg-box\.is-wait\s*\{[^}]*stroke-dasharray")
        self.assertRegex(css, r"\.sp-dg-edge\.is-wait\s*\{[^}]*stroke-dasharray")
        self.assertRegex(css, r"\.sp-diagram svg\s*\{[^}]*margin:[^;}]*auto")
        js = js_part("components")
        self.assertIn("is-wait", js)
        self.assertRegex(js, r"kind\s*===\s*'wait'|'wait'\s*===\s*\w+\.kind")


# ---------------------------------------------------------------- 13
class TestCheckSection(unittest.TestCase):
    def test_skill_md_says_why_headless_and_how_to_render_375(self):
        text = skill_md()
        low = text.lower()
        self.assertIn("cannot load claude.ai", low)
        self.assertIn("--headless", text)
        self.assertIn("iframe", low)
        self.assertIn("375", text)
        self.assertRegex(text, r"--window-size")
        self.assertIn("taken class names", low)


# ---------------------------------------------------------------- 14
class TestMinor(unittest.TestCase):
    def test_build_output_is_0644(self):
        tmp = tempfile.mkdtemp(prefix="spec-mode-")
        self.addCleanup(shutil.rmtree, tmp, True)
        body, out = os.path.join(tmp, "b.html"), os.path.join(tmp, "o.html")
        with open(body, "w", encoding="utf-8") as fh:
            fh.write("<main></main>\n")
        old = os.umask(0o022)
        try:
            res = subprocess.run(["bash", BUILD, "Mode Test", body, out, "tabs"], cwd=tmp,
                                 capture_output=True, text=True, timeout=60)
        finally:
            os.umask(old)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(stat.S_IMODE(os.stat(out).st_mode), 0o644)

    def test_role_tag_stays_on_one_line(self):
        for sel, decl in rules(css_text()):
            if sel.strip() == ".sp-role":
                self.assertIn("white-space: nowrap", decl)
                return
        self.fail("no .sp-role rule")

    def test_eight_role_colours_in_light_and_dark(self):
        tokens = strip_comments(read(os.path.join(PARTS, "tokens.css")))
        blocks = re.findall(r"\{([^{}]*--role-[^{}]*)\}", tokens)
        self.assertGreaterEqual(len(blocks), 2, "role colours in a light and a dark block")
        for b in blocks:
            names = set(re.findall(r"--role-([a-z]+):", b))
            tints = set(re.findall(r"--role-([a-z]+)-tint:", b))
            self.assertGreaterEqual(len(names), 8, names)
            self.assertEqual(names, tints)
        styled = styled_classes()
        for n in set(re.findall(r"--role-([a-z]+):", blocks[0])):
            self.assertIn("sp-r-" + n, styled, n)

    def test_every_role_colour_has_a_specui_role(self):
        # SpecUI.flow / sequence map an unknown role to blue silently: every --role-<name> needs a ROLE entry
        tokens = strip_comments(read(os.path.join(PARTS, "tokens.css")))
        names = set(re.findall(r"--role-([a-z]+):", tokens))
        m = re.search(r"var ROLE = \{([^}]*)\}", js_part("components"))
        self.assertTrue(m, "no ROLE map in components.js")
        role = dict(re.findall(r"(\w+):\s*'([\w-]+)'", m.group(1)))
        for n in sorted(names):
            with self.subTest(role=n):
                self.assertEqual(role.get(n), "role-" + n)
        text = skill_md()
        for n in sorted(names):
            self.assertIn(n, text, "SKILL.md does not name the role colour %s" % n)

    def test_skill_md_has_a_rule_for_a_page_with_no_resources(self):
        # round 3 item 5: the approved rule wins, the section is there only when there is a resource
        self.assertRegex(skill_md(), r"Resources needed[^\n]*only (when|if)")

    def test_cases_label_has_a_gap(self):
        for sel, decl in rules(css_text()):
            if re.fullmatch(r"\.sp-cases", sel.strip()):
                self.assertRegex(decl, r"gap:")
                return
        self.fail("no .sp-cases rule")


# ---------------------------------------------------------------- bodies
class TestBodies(unittest.TestCase):
    def own_style(self, body):
        return "\n".join(re.findall(r"<style>(.*?)</style>", body, flags=re.S))

    def test_every_class_in_a_body_is_a_part_class_its_prefix_or_its_own(self):
        styled = styled_classes()
        for name, prefix in BODY_PREFIX.items():
            body = read(os.path.join(SRC, name + ".body.html"))
            own = set()
            for s in selectors(self.own_style(body)):
                own.update(classes_in(s))
            used = set()
            for m in re.finditer(r'class="([^"]*)"', body):
                if "${" in m.group(1):
                    continue
                used.update(m.group(1).split())
            for c in sorted(used):
                with self.subTest(body=name, cls=c):
                    ok = c in styled or c.startswith(prefix) or (c in own and c.startswith(prefix))
                    self.assertTrue(ok, "%s uses .%s: not a part class and not its own %s* class" % (name, c, prefix))

    def test_a_body_style_never_restyles_a_part_class_with_an_old_name(self):
        for name in BODY_PREFIX:
            body = read(os.path.join(SRC, name + ".body.html"))
            for s in selectors(self.own_style(body)):
                for c in classes_in(s):
                    with self.subTest(body=name, sel=s):
                        self.assertNotIn(c, OLD_FRAME, "%s own style uses the old frame class .%s" % (name, c))

    def test_questions_page_uses_the_part_names(self):
        page = read(os.path.join(ROOT, "bin", "agent-questions-page.html"))
        for needle in ('class="sp-head"', 'class="sp-bar"', "sp-type", "sp-tag", "sp-lede", "sp-chips"):
            self.assertIn(needle, page, needle)
        for old in ('class="head"', 'class="bar"', 'class="tag"', 'class="lede"', 'class="chips"'):
            self.assertNotIn(old, page, old)


if __name__ == "__main__":
    unittest.main()
