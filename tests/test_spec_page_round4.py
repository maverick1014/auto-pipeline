"""Tests of spec-page round 4 (requirements/spec-page-round4.md, its 13 rows, the "Also open" line and the defaults).

    1    narrow tables: tabs.js fills td data-label from the th (is-stack, sp-ref); th / .sp-who / .sp-pill wrap under 640
    2    is-stack group row is a full-width row (the row carries the grey, not the cell)
    3    a wide table with tinted columns starts scrolled so the tinted columns are in view (tabs.js)
    4    the bar is not sticky on a phone while the mock controls show
    5    views.js drives .sp-seg / .sp-cases (pressed state, data-ver, data-scr screens, a mockchange event)
    6    reference cards: an empty cell is hidden, the label sits on the value's line, a code wraps anywhere
    7    find.js searches data-search words too
    8    colours: .sp-newtag visible in a new row, .sp-tkey diff/clear edges, .sp-step-who.is-blk/.is-info,
         .sp-need.is-wait, .sp-panel.is-neutral
    9    .sp-switch input rules beat page CSS of normal strength
    10   SKILL.md: the 3-segment store rule is for the Data type only
    11   samples use .sp-footer, .sp-panel.is-yes/.is-no/.is-neutral, .sp-blocknote and the parts
    12   SKILL.md check kit: stub ids match the samples, build.sh --stub, a 375 full-length recipe, 16384 px,
         --force-prefers-reduced-motion, the last tab lit
    13   SKILL.md names the missing parts
    also tabs.js centres once on load (no DOMContentLoaded line), brand-css.sh computes the brightness once,
         flow tiles keep the who-acts .sp-role, the questions page uses only sp-, sq- and is- classes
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
from test_spec_page_round2 import css_text, js_part, rules, skill_md, strip_comments  # noqa: E402
from test_spec_page_round3 import decls_of, media_blocks, used_classes  # noqa: E402

SKILL = os.path.join(ROOT, "skills", "spec-page")
BUILD = os.path.join(SKILL, "build.sh")
PARTS = os.path.join(SKILL, "parts")
SRC = os.path.join(SKILL, "examples", "src")
HARNESS = os.path.join(HERE, "spec_page_harness.js")
TABS_HARNESS = os.path.join(HERE, "spec_page_tabs_harness.js")
QUESTIONS_PAGE = os.path.join(ROOT, "bin", "agent-questions-page.html")
BODIES = ("new-feature", "improvement", "flow", "owner-questions", "test-checklist", "reference-list")
# page-made classes the samples used for a part's job (round 4 item 11 and the ideas)
PAGE_MADE = (r"im-panel-[\w-]+", r"nf-panel-[\w-]+", r"oq-note\b", r"fl-blk\b", r"nf-tw\b")


def read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def body(name):
    return read(os.path.join(SRC, name + ".body.html"))


def own_style(html):
    m = re.search(r"<style>(.*?)</style>", html, re.S)
    return m.group(1) if m else ""


def own_scripts(html):
    return "\n".join(re.findall(r"<script>(.*?)</script>", html, re.S))


def any_decl(decls, pattern):
    return any(re.search(pattern, d) for d in decls)


def build_and_run(test, body_html, parts, scenario, flags=()):
    tmp = tempfile.mkdtemp(prefix="spec-r4-")
    test.addCleanup(shutil.rmtree, tmp, True)
    b, out = os.path.join(tmp, "b.html"), os.path.join(tmp, "o.html")
    with open(b, "w", encoding="utf-8") as fh:
        fh.write(body_html)
    res = subprocess.run(["bash", BUILD] + list(flags) + ["R4 Test", b, out] + list(parts),
                         cwd=tmp, capture_output=True, text=True, timeout=60)
    test.assertEqual(res.returncode, 0, res.stderr)
    if scenario is None:
        return read(out)
    run = subprocess.run(["node", HARNESS, out, json.dumps(scenario)], capture_output=True, text=True, timeout=60)
    test.assertEqual(run.returncode, 0, run.stderr)
    test.assertNotIn("script error", run.stderr, run.stderr)
    return json.loads(run.stdout)


def tabs(test, scenario):
    res = subprocess.run(["node", TABS_HARNESS, os.path.join(PARTS, "tabs.js"), scenario],
                         capture_output=True, text=True, timeout=60)
    test.assertEqual(res.returncode, 0, res.stderr)
    return json.loads(res.stdout)


def specificity(sel):
    """(ids, classes + attributes + pseudo-classes, elements + pseudo-elements) of one selector; :not() counts its inside."""
    s = re.sub(r":(not|is|has)\(", " ", sel).replace(")", " ")
    s = re.sub(r"\[[^\]]*\]", " .attr ", s)
    ids = len(re.findall(r"#[\w-]+", s))
    pe = len(re.findall(r"::[\w-]+", s))
    s = re.sub(r"::[\w-]+", " ", s)
    cls = len(re.findall(r"\.[\w-]+", s)) + len(re.findall(r":[\w-]+", s))
    s = re.sub(r"[#.:][\w-]+", " ", s)
    el = len(re.findall(r"(?<![\w-])[a-zA-Z][\w-]*", s))
    return (ids, cls, el + pe)


# ---------------------------------------------------------------- 1
class TestTableLabels(unittest.TestCase):
    BODY = ('<main>'
            '<table class="sp-table is-stack" id="t1"><thead><tr><th>Option</th><th>What it does</th><th></th>'
            '<th class="is-num">Cost</th></tr></thead><tbody>'
            '<tr class="is-group"><td colspan="4">Group A</td></tr>'
            '<tr><td>A</td><td data-label="Effect">Fast</td><td>x</td><td class="is-num">3</td></tr>'
            '</tbody></table>'
            '<table class="sp-table sp-ref" id="t2"><thead><tr><th>Code</th><th> Name </th></tr></thead><tbody>'
            '<tr data-group="g"><td>BR-1</td><td>Rye</td></tr></tbody></table>'
            '<table class="sp-table" id="t3"><thead><tr><th>Plain</th></tr></thead><tbody><tr><td>p</td></tr></tbody></table>'
            '</main>\n')

    def labels(self):
        r = build_and_run(self, self.BODY, ["tabs"], {"probe": [
            {"sel": "#t1 tbody td", "attr": "data-label"}, {"sel": "#t2 tbody td", "attr": "data-label"},
            {"sel": "#t3 tbody td", "attr": "data-label"}]})
        return r["probe"]

    def test_stack_cells_get_the_label_of_their_column(self):
        # a page with no .sp-bar: the labels do not wait on the bar; the part runs at once (it sits after the body)
        t1 = self.labels()[0]
        self.assertEqual(t1[1], "Option")
        self.assertEqual(t1[4], "Cost")

    def test_a_hand_written_label_is_kept(self):
        self.assertEqual(self.labels()[0][2], "Effect")

    def test_no_label_for_a_spanning_cell_or_an_empty_header(self):
        t1 = self.labels()[0]
        self.assertIn(t1[0], (None, ""), "the group row's spanning cell gets no label")
        self.assertIn(t1[3], (None, ""), "a column with an empty th gets no label")

    def test_reference_cells_get_labels_trimmed(self):
        self.assertEqual(self.labels()[1], ["Code", "Name"])

    def test_a_plain_table_is_left_alone(self):
        self.assertEqual(self.labels()[2], [None])

    def test_headers_people_and_pills_wrap_under_640(self):
        m = media_blocks(css_text(), 640)
        for what in (r"th", r"\.sp-who", r"\.sp-pill"):
            with self.subTest(cell=what):
                d = decls_of(m, r"\.sp-table(:not\(\.is-wide\))?\s+" + what)
                self.assertTrue(any_decl(d, r"white-space:\s*normal"), ".sp-table %s: white-space: normal under 640 px" % what)

    def test_skill_md_says_the_part_fills_the_labels(self):
        text = skill_md()
        self.assertRegex(text, r"data-label[^\n]*\bth\b|\bth\b[^\n]*data-label", "SKILL.md: the label comes from the th")


# ---------------------------------------------------------------- 2
class TestStackGroupRow(unittest.TestCase):
    def test_group_row_is_a_full_width_row(self):
        m = media_blocks(css_text(), 640)
        row = decls_of(m, r"\.sp-table\.is-stack\s+tr\.is-group")
        self.assertTrue(any_decl(row, r"background:\s*var\(--surface-sunk\)"), "the stacked group row carries the grey")
        cell = decls_of(m, r"\.sp-table\.is-stack\s+tr\.is-group\s+td")
        self.assertTrue(any_decl(cell, r"background:\s*(none|transparent)"), "its cell draws no inset grey bar")


# ---------------------------------------------------------------- 3
class TestWideTableStart(unittest.TestCase):
    def test_tinted_columns_end_in_view(self):
        # wrap 375 wide, table 900; tinted 500-740: scrollLeft = 740 + 8 - 375
        self.assertAlmostEqual(tabs(self, "centre-table-fit")["tableLeft"], 373, delta=1)

    def test_a_tinted_block_wider_than_the_box_starts_at_its_left_edge(self):
        # tinted 300-900 is wider than the box: the first tinted column starts 8 px in (300 - 8)
        self.assertAlmostEqual(tabs(self, "centre-table-wide")["tableLeft"], 292, delta=1)

    def test_a_table_with_no_tint_stays_at_the_left(self):
        self.assertEqual(tabs(self, "centre-table-plain")["tableLeft"], 0)

    def test_skill_md_names_it(self):
        self.assertRegex(skill_md(), r"(?s)is-wide.{0,400}(th\.is-diff|tinted)|(th\.is-diff|tinted).{0,400}is-wide")


# ---------------------------------------------------------------- 4
class TestMockBarOnPhone(unittest.TestCase):
    def test_bar_is_not_sticky_while_the_mock_controls_show(self):
        found = False
        for sel, decl in rules(media_blocks(css_text(), 700)):
            if ".sp-bar:has(" in sel and "sp-mock-ctl" in sel and re.search(r"position:\s*(static|relative)", decl):
                found = True
        self.assertTrue(found, "under 640/700 px .sp-bar:has(.sp-mock-ctl:not([hidden])) is not sticky")


# ---------------------------------------------------------------- 5
class TestMockWiring(unittest.TestCase):
    BODY = ('<main>'
            '<div class="sp-bar"><div class="sp-views"><button type="button" data-view="discussion">D</button>'
            '<button type="button" data-view="mock">M</button></div>'
            '<nav class="sp-toc" data-view="discussion"><a href="#s1">S1</a></nav>'
            '<div class="sp-toc sp-mock-ctl" data-view="mock" hidden>'
            '<div class="sp-seg" id="g-scr"><button type="button" data-scr="1" aria-pressed="true">1</button>'
            '<button type="button" data-scr="2" aria-pressed="false">2</button></div>'
            '<div class="sp-seg" id="g-ver"><button type="button" data-ver="today" aria-pressed="false">Today</button>'
            '<button type="button" data-ver="proposed" aria-pressed="true">Proposed</button></div>'
            '<div class="sp-cases" id="g-case"><span>Try:</span><button type="button" data-case="a" aria-pressed="true">A</button>'
            '<button type="button" data-case="b" aria-pressed="false">B</button></div>'
            '</div></div>'
            '<div class="sp-view" id="v-discussion"><section id="s1">x</section></div>'
            '<div class="sp-view" id="v-mock" data-ver="proposed" hidden>'
            '<section class="sp-mscreen" id="ms-1" data-screen="1">one</section>'
            '<section class="sp-mscreen" id="ms-2" data-screen="2" hidden>two</section></div>'
            '</main>\n')
    PROBE = [{"sel": "#v-mock", "attr": "data-ver"}, {"sel": ".sp-mscreen", "attr": "hidden"},
             {"sel": "#g-ver button", "attr": "aria-pressed"}, {"sel": "#g-scr button", "attr": "aria-pressed"},
             {"sel": "#g-case button", "attr": "aria-pressed"}]

    def run_mock(self, actions):
        return build_and_run(self, self.BODY, ["tabs", "views"],
                             {"actions": actions, "probe": self.PROBE, "listen": ["mockchange"]})

    def test_today_proposed_sets_data_ver_on_the_mock_view(self):
        r = self.run_mock([{"click": '[data-ver="today"]'}])
        self.assertEqual(r["probe"][0], ["today"])
        self.assertEqual(r["probe"][2], ["true", "false"])

    def test_screen_switcher_shows_its_screen(self):
        r = self.run_mock([{"click": '[data-scr="2"]'}])
        self.assertEqual(r["probe"][1], [True, False])
        self.assertEqual(r["probe"][3], ["false", "true"])

    def test_cases_are_pressed_one_at_a_time(self):
        r = self.run_mock([{"click": '[data-case="b"]'}])
        self.assertEqual(r["probe"][4], ["false", "true"])
        self.assertEqual(r["probe"][2], ["false", "true"], "a case click leaves the other groups alone")

    def test_each_click_fires_mockchange_with_key_and_value(self):
        r = self.run_mock([{"click": '[data-ver="today"]'}, {"click": '[data-scr="2"]'}, {"click": '[data-case="b"]'}])
        self.assertEqual([e["detail"] for e in r["events"]],
                         [{"key": "ver", "value": "today"}, {"key": "scr", "value": "2"}, {"key": "case", "value": "b"}])

    def test_mock_samples_leave_the_wiring_to_the_part(self):
        for name in ("new-feature", "improvement"):
            with self.subTest(body=name):
                js = own_scripts(body(name))
                self.assertNotIn("mock-ctl", js, "%s wires the mock bar itself" % name)
                self.assertIn("mockchange", js, "%s listens for the part's mockchange" % name)

    def test_skill_md_names_the_wiring(self):
        text = skill_md()
        for needle in ("mockchange", "data-ver", "data-scr", "data-case"):
            self.assertIn(needle, text, needle)


# ---------------------------------------------------------------- 6
class TestReferenceCards(unittest.TestCase):
    def test_empty_cells_are_hidden_on_a_phone(self):
        m = media_blocks(css_text(), 640)
        for pat in (r"(table)?\.sp-ref\s+td:empty", r"\.sp-table\.is-stack\s+td:empty"):
            with self.subTest(sel=pat):
                self.assertTrue(any_decl(decls_of(m, pat), r"display:\s*none"), "%s { display: none } under 640" % pat)

    def test_label_sits_on_the_value_line(self):
        m = media_blocks(css_text(), 640)
        d = decls_of(m, r"table\.sp-ref\s+td\[data-label\]::before")
        self.assertTrue(d, "no reference card label rule under 640")
        self.assertFalse(any_decl(d, r"width:\s*100%"), "a full-width label pushes the value to the next line")
        self.assertFalse(any_decl(d, r"display:\s*block"), "a block label pushes the value to the next line")
        self.assertTrue(any_decl(d, r"display:\s*inline-block"), "the label stays an atomic box (round 3)")

    def test_a_code_wraps_anywhere_in_a_card(self):
        d = decls_of(media_blocks(css_text(), 640), r"table\.sp-ref\s+td\.is-code")
        self.assertTrue(any_decl(d, r"overflow-wrap:\s*anywhere"), "table.sp-ref td.is-code overflow-wrap: anywhere under 640")


# ---------------------------------------------------------------- 7
class TestFindHiddenWords(unittest.TestCase):
    BODY = ('<main><div class="sp-find"><input class="sp-search" type="search">'
            '<div class="sp-fchips"><button class="sp-fchip" data-group="all">All <b></b></button></div>'
            '<span class="sp-found"></span></div>'
            '<table class="sp-table sp-ref"><tbody>'
            '<tr id="r-rye" data-group="bread"><td>BR-103</td><td>Seeded rye</td></tr>'
            '<tr id="r-bun" data-group="bread" data-search="BN-OLD-7"><td>BR-120</td><td>Bun</td></tr>'
            '<tr id="r-tart" data-group="bread"><td data-search="legacy tartlet">CK-9</td><td>Tart</td></tr>'
            '</tbody></table></main>\n')

    def rows_for(self, q):
        return build_and_run(self, self.BODY, ["find"], {"actions": [{"input": ".sp-search", "value": q}]})["rows"]

    def test_row_data_search_matches(self):
        rows = self.rows_for("bn-old-7")
        self.assertFalse(rows["r-bun"], "a row's data-search word does not find it")
        self.assertTrue(rows["r-rye"])

    def test_cell_data_search_matches(self):
        rows = self.rows_for("legacy")
        self.assertFalse(rows["r-tart"], "a cell's data-search word does not find its row")
        self.assertTrue(rows["r-bun"])

    def test_skill_md_names_data_search(self):
        self.assertIn("data-search", skill_md())


# ---------------------------------------------------------------- 8
class TestColours(unittest.TestCase):
    def test_new_tag_is_visible_in_a_new_row(self):
        css = strip_comments(css_text())
        inside = decls_of(css, r"(table)?\.sp-ref\s+tr\.is-new\s+\.sp-newtag|tr\.is-new\s+\.sp-newtag")
        pool = inside or decls_of(css, r"\.sp-newtag")
        bgs = [m.group(1) for d in pool for m in re.finditer(r"background(?:-color)?:\s*([^;]+)", d)]
        self.assertTrue(bgs, ".sp-newtag has no background")
        self.assertNotIn("success-tint", bgs[-1], ".sp-newtag in a new row has the row's own green")

    def test_tkey_diff_and_clear_swatches_have_a_strong_edge(self):
        css = css_text()
        self.assertTrue(any_decl(decls_of(css, r"\.sp-tkey\s+i\.is-diff"), r"var\(--warning\)"), "diff swatch edge")
        self.assertTrue(any_decl(decls_of(css, r"\.sp-tkey\s+i\.is-clear"), r"var\(--success(-mark)?\)"), "clear swatch edge")

    def test_step_who_blocks_and_does_not_block(self):
        css = css_text()
        blk = decls_of(css, r"(\.sp-step\s+)?\.sp-step-who\.is-blk")
        free = decls_of(css, r"(\.sp-step\s+)?\.sp-step-who\.is-info")
        self.assertTrue(any_decl(blk, r"var\(--danger"), ".sp-step-who.is-blk (blocks) is red")
        self.assertTrue(any_decl(free, r"var\(--info"), ".sp-step-who.is-info (does not block) is blue")

    def test_need_has_a_wait_variant(self):
        self.assertTrue(any_decl(decls_of(css_text(), r"\.sp-need\.is-wait"), r"var\(--warning"), ".sp-need.is-wait")

    def test_neutral_panel(self):
        self.assertTrue(any_decl(decls_of(css_text(), r"\.sp-panel\.is-neutral"), r"background"), ".sp-panel.is-neutral")

    def test_block_note_part(self):
        self.assertTrue(any_decl(decls_of(css_text(), r"\.sp-blocknote"), r"var\(--block"), ".sp-blocknote")

    def test_skill_md_names_the_colours(self):
        text = skill_md()
        for needle in (".sp-step-who.is-blk", ".sp-step-who.is-info", ".sp-need.is-wait", ".sp-panel.is-neutral", ".sp-blocknote"):
            self.assertIn(needle, text, needle)


# ---------------------------------------------------------------- 9
class TestSwitchStrength(unittest.TestCase):
    def test_every_switch_input_rule_beats_a_page_class_and_element(self):
        found = 0
        for sel, _ in rules(css_text()):
            for s in sel.split(","):
                s = s.strip()
                if ".sp-switch" in s and re.search(r"\binput\b", s):
                    found += 1
                    with self.subTest(sel=s):
                        self.assertGreaterEqual(specificity(s)[1], 2, "%r loses to page CSS like .nf-app input" % s)
        self.assertGreater(found, 0)


# ---------------------------------------------------------------- 10
class TestStorePathRule(unittest.TestCase):
    def test_three_segments_is_said_for_the_data_type_only(self):
        lines = [ln for ln in skill_md().splitlines() if "3 segments" in ln]
        self.assertTrue(lines)
        for ln in lines:
            with self.subTest(line=ln[:80]):
                self.assertIn("Data", ln, "the 3-segment line does not say it is the Data type store")

    def test_plain_artifact_paths_are_named(self):
        text = skill_md()
        self.assertIn("decisions/<id>", text)
        self.assertIn("results/<id>", text)


# ---------------------------------------------------------------- 11
class TestSamplesUseTheParts(unittest.TestCase):
    def test_no_bare_footer(self):
        for name in BODIES:
            with self.subTest(body=name):
                self.assertIsNone(re.search(r"<footer(?![^>]*\bsp-footer\b)[^>]*>", body(name)), "%s: a footer without .sp-footer" % name)

    def test_no_page_made_class_for_a_part_job(self):
        for name in BODIES:
            html = body(name)
            for pat in PAGE_MADE:
                with self.subTest(body=name, cls=pat):
                    self.assertIsNone(re.search(r"(?<![\w-])\.?" + pat, html), "%s uses a page-made %s" % (name, pat))

    def test_no_own_panel_tints(self):
        for name in BODIES:
            for sel, decl in rules(own_style(body(name))):
                if "panel" in sel:
                    with self.subTest(body=name, sel=sel):
                        self.assertNotRegex(decl, r"--(success|danger)-tint|--surface-sunk", "%s tints its own panel" % name)

    def test_samples_use_the_tinted_and_neutral_panels(self):
        for name in ("new-feature", "improvement"):
            html = body(name)
            with self.subTest(body=name):
                self.assertRegex(html, r'class="sp-panel is-(yes|no)\b')
                self.assertRegex(html, r'class="sp-panel is-neutral\b')

    def test_owner_questions_uses_the_block_note(self):
        self.assertIn("sp-blocknote", body("owner-questions"))

    def test_new_feature_mock_table_is_wide(self):
        html = body("new-feature")
        self.assertNotRegex(own_style(html), r"min-width:\s*560px", "the page sets its own table min-width")
        self.assertRegex(html, r'class="sp-table is-wide\b|class="sp-table [^"]*\bis-wide\b', "the mock table uses .sp-table.is-wide")

    def test_flow_tiles_keep_who_acts_and_say_if_they_block(self):
        html = body("flow")
        tiles = re.findall(r'<a class="sp-step\b.*?</a>', html, re.S)
        self.assertTrue(tiles)
        for t in tiles:
            with self.subTest(tile=t[:60]):
                self.assertRegex(t, r'class="sp-role\b', "a flow tile lost its who-acts chip")
                self.assertRegex(t, r'class="sp-step-who is-(blk|info)"', "a flow tile's step-who has no blocks modifier")


class TestFixOrder1(unittest.TestCase):
    """PR REVIEW fix order 1 at 10bd1647."""

    def test_a_light_mock_keeps_its_tables_light(self):
        # a part table inside a fixed light mock (color-scheme: light) must not take the page's dark --surface box
        for name in BODIES:
            html = body(name)
            style = own_style(html)
            light = [sel.strip().lstrip(".") for sel, decl in rules(style)
                     if re.search(r"color-scheme:\s*light", decl) and re.fullmatch(r"\s*\.[\w-]+\s*", sel)]
            for cls in light:
                if not re.search(r'class="%s\b.*?sp-tablewrap' % re.escape(cls), html, re.S):
                    continue
                with self.subTest(body=name, mock=cls):
                    decls = [d for sel, d in rules(style)
                             if re.search(r"\.%s\b" % re.escape(cls), sel) and ".sp-tablewrap" in sel]
                    self.assertTrue(any_decl(decls, r"background(-color)?:\s*(var\(--a-[\w-]+\)|transparent|#[0-9a-fA-F]{3,6})"),
                                    "%s: .%s .sp-tablewrap keeps the page's --surface (dark in dark mode)" % (name, cls))
                    self.assertTrue(any_decl(decls, r"border(-color)?:[^;]*var\(--a-"),
                                    "%s: .%s .sp-tablewrap border should use the mock's own line colour" % (name, cls))

    def test_test_checklist_wait_chip_uses_the_part(self):
        html = body("test-checklist")
        self.assertIsNone(re.search(r"\btc-wait\b", html), "test-checklist still uses its own tc-wait class on an sp- part")
        self.assertRegex(html, r'class="sp-need is-wait"', "the Waits on chip should be .sp-need.is-wait")

    def test_wait_chip_wraps_in_the_part(self):
        self.assertTrue(any_decl(decls_of(css_text(), r"\.sp-need\.is-wait"), r"white-space:\s*normal"),
                        ".sp-need.is-wait should wrap (white-space: normal) in the part")


# ---------------------------------------------------------------- 12
class TestCheckKit4(unittest.TestCase):
    def test_stub_rows_match_the_samples(self):
        src = read(os.path.join(SKILL, "stub.js"))
        dec = re.search(r"decisions:\s*\{(.*?)\},\s*results:", src, re.S)
        res = re.search(r"results:\s*\{(.*?)\}\s*,?\s*\}", src, re.S)
        self.assertTrue(dec and res)
        dec_ids = set(re.findall(r"(\w+):\s*\{", dec.group(1)))
        res_ids = set(re.findall(r"(\w+):\s*\{", res.group(1)))
        manifest = read(os.path.join(SRC, "manifest.txt"))
        for line in manifest.splitlines():
            if line.startswith("#") or "|" not in line:
                continue
            name, _, parts = [x.strip() for x in line.split("|")]
            html = body(name)
            if "decisions" in parts.split():
                with self.subTest(sample=name, part="decisions"):
                    ids = set(re.findall(r'data-id="([^"]+)"', html))
                    self.assertTrue(dec_ids & ids, "%s: no stub decision row has one of its ids %s" % (name, sorted(ids)))
            if "tests" in parts.split():
                with self.subTest(sample=name, part="tests"):
                    ids = set(re.findall(r'data-t="([^"]+)"', html))
                    self.assertTrue(res_ids & ids, "%s: no stub result row has one of its ids" % name)

    def test_build_stub_flag_puts_the_stub_before_the_body(self):
        page = build_and_run(self, '<main id="r4-main">x</main>\n', ["tabs", "decisions"], None, flags=["--stub"])
        at = page.find("spec-page check stub")
        self.assertGreaterEqual(at, 0, "--stub did not insert stub.js")
        self.assertLess(at, page.find('<main id="r4-main">'), "the stub loads before the body and the parts")

    def test_build_without_the_flag_has_no_stub(self):
        page = build_and_run(self, '<main id="r4-main">x</main>\n', ["tabs", "decisions"], None)
        self.assertNotIn("spec-page check stub", page)

    def test_skill_md_check_section(self):
        text = skill_md()
        self.assertIn("--stub", text)
        self.assertIn("16384", text)
        self.assertIn("--force-prefers-reduced-motion", text)
        self.assertRegex(text, r"last (section )?tab", "SKILL.md: a full-height shot lights the last tab")
        blocks = re.findall(r"```(?:sh|bash)?\n(.*?)```", text, re.S)
        self.assertTrue(any("375" in b and "scrollHeight" in b and "--screenshot" in b for b in blocks),
                        "no copy-paste full-length recipe at 375 px")


# ---------------------------------------------------------------- 13
class TestPartsTableNames(unittest.TestCase):
    def test_skill_md_names_the_missing_parts(self):
        text = skill_md()
        for needle in (".sp-points.is-small", "td.is-code", ".is-key", ".is-num", ".sp-mono", ".sp-y", ".sp-x", ".sp-mockframe"):
            with self.subTest(name=needle):
                self.assertRegex(text, r"(?<![\w-])%s(?![\w-])" % re.escape(needle), needle)

    def test_skill_md_says_when_to_use_the_mock_frame(self):
        lines = [ln for ln in skill_md().splitlines() if "sp-mockframe" in ln]
        self.assertTrue(any(re.search(r"iframe|when|for a", ln, re.I) for ln in lines), "no word on when to use .sp-mockframe")


# ---------------------------------------------------------------- also (ideas and the "Also open" line)
class TestAlso(unittest.TestCase):
    def test_tabs_centres_once_on_load(self):
        tabs_js = js_part("tabs")
        self.assertIsNone(re.search(r"addEventListener\(\s*['\"]DOMContentLoaded['\"]\s*,\s*centre", tabs_js),
                          "the DOMContentLoaded centre line is still there")
        self.assertRegex(tabs_js, r"addEventListener\(\s*['\"]load['\"]")

    def test_brand_css_computes_the_brightness_once(self):
        src = read(os.path.join(SKILL, "brand-css.sh"))
        self.assertEqual(len(re.findall(r"r\s*\*\s*299", src)), 1, "brand-css.sh computes the brightness twice")
        self.assertRegex(src, r'\$\{?br\}?"?\s+-ge\s+150', "on_ink reuses br")

    def test_questions_page_classes_are_sp_sq_or_is(self):
        html = read(QUESTIONS_PAGE)
        names = set(used_classes(html))
        for sel, _ in rules(own_style(html)):
            names.update(re.findall(r"\.([a-zA-Z][\w-]*)", sel))
        for m in re.finditer(r'\bel\(\s*"[a-z0-9]+"\s*,\s*"([^"]*)"', html):
            names.update(m.group(1).split())
        for m in re.finditer(r'classList\.(?:add|remove|toggle)\(\s*"([^"]+)"', html):
            names.add(m.group(1))
        for m in re.finditer(r'className\s*=\s*"([^"]*)"', html):
            names.update(m.group(1).split())
        self.assertTrue(names)
        for c in sorted(names):
            with self.subTest(cls=c):
                self.assertRegex(c, r"^(sp|sq|is)-", "questions page class %r: a part's sp- name, the page's sq- prefix or is-" % c)

    def test_questions_page_uses_the_block_note(self):
        self.assertIn("sp-blocknote", read(QUESTIONS_PAGE))


if __name__ == "__main__":
    unittest.main()
