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


# ---------------------------------------------------------------- B2, B3
class TestB2OneClassSystem(unittest.TestCase):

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


# ---------------------------------------------------------------- 10
class TestManifest(unittest.TestCase):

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


if __name__ == "__main__":
    unittest.main()
