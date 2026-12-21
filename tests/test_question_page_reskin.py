"""The question page wears the spec-page owner-questions look (task question-page-reskin).

Examples: the page carries the spec-page tokens (light and dark), frame and components, copied from the parts and
never typed twice; brand_color from agent_repo.conf reaches the page; the data slot is still filled; the page's own
rules set no width a 375 px phone cannot hold.
"""

import json
import os
import re
import shutil
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import ROOT
from test_agent_questions import PageCase, page_data

PARTS = os.path.join(ROOT, "skills", "spec-page", "parts")
OWN = "/* The owner-questions look of skills/spec-page"


def part(name):
    with open(os.path.join(PARTS, name), encoding="utf-8") as fh:
        return fh.read()


class TestQuestionPageLook(PageCase):
    def setUp(self):
        super().setUp()
        self.park_many(3)

    def brand(self, value):
        with open(os.path.join(self.repo.dir, "agent_repo.conf"), "a", encoding="utf-8") as fh:
            fh.write("\nbrand_color=%s\n" % value)

    def test_the_spec_page_parts_are_inside_the_page(self):
        _, html, _ = self.write_page()
        for name in ("tokens.css", "frame.css", "components.css"):
            with self.subTest(part=name):
                self.assertIn(part(name), html)
        self.assertIn(part("head.html").strip(), html)

    def test_tokens_light_and_dark(self):
        _, html, _ = self.write_page()
        self.assertIn(':root, [data-theme="light"] {', html)
        self.assertIn('[data-theme="dark"] {', html)
        self.assertIn("@media (prefers-color-scheme: dark)", html)
        self.assertIn(":root:not([data-theme=\"light\"])", html)
        self.assertIn("--brand: #2563eb;", html)      # the standard blue
        self.assertIn("--brand: #3b82f6;", html)      # its dark twin
        self.assertNotIn("/* brand_color */", html)

    def test_brand_color_reaches_the_page(self):
        self.brand("#cc3300")
        _, html, _ = self.write_page()
        self.assertIn("/* brand_color */", html)
        self.assertIn("--brand: #cc3300;", html)
        self.assertIn('[data-theme="dark"] { --brand-ink', html)

    def test_a_bad_brand_color_keeps_the_standard_blue(self):
        self.brand("blue")
        _, html, _ = self.write_page()
        self.assertNotIn("/* brand_color */", html)

    def test_the_cloud_pack_layout_finds_the_parts(self):
        # cloud pack: bin at <repo>/.claude/auto-pipeline/bin, skills at <repo>/.claude/skills
        shutil.move(os.path.join(self.repo.plugin, "skills"), os.path.join(self.repo.base, "skills"))
        self.assertFalse(os.path.exists(os.path.join(self.repo.plugin, "skills")))
        _, html, _ = self.write_page()
        self.assertIn(part("tokens.css"), html)
        self.assertNotIn("__SP_", html)

    def test_the_data_slot_is_filled_and_no_slot_is_left(self):
        _, html, _ = self.write_page()
        self.assertNotIn("__SQ_DATA__", html)
        self.assertNotIn("__SP_", html)
        self.assertEqual(len(json.loads(page_data(html))["questions"]), 3)

    def test_the_page_uses_the_frame_classes(self):
        _, html, _ = self.write_page()
        for needle in ('<header class="sp-head">', 'class="sp-bar"', 'class="sp-type sq-type"', 'class="sp-tag"', "<main"):
            with self.subTest(needle=needle):
                self.assertIn(needle, html)

    def test_no_own_rule_sets_a_width_a_phone_cannot_hold(self):
        _, html, _ = self.write_page()
        own = html[html.index(OWN):html.index("</style>")]
        for m in re.finditer(r"(?<![-\w])(?:min-)?width\s*:\s*(\d+)px", own):
            self.assertLessEqual(int(m.group(1)), 375, m.group(0))
        self.assertIn("@media (max-width: 520px)", own)
        self.assertRegex(html, r'<meta name="viewport" content="width=device-width,initial-scale=1')
        self.assertIn("minmax(0, 1fr)", own)          # grid columns may shrink, so long text wraps


if __name__ == "__main__":
    unittest.main()
