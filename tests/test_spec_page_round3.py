"""Tests of spec-page round 3 (requirements/spec-page-round3.md, the Examples table and the logged defaults).

    1    SpecUI.flow marks the main column (data-sp-main-x on its svg); tabs.js centre() scrolls to it
    2    .sp-table has no min-width, .sp-table.is-wide keeps 560; is-stack named for every type
    3    under 640 px .sp-ref rows stack as cards with labels, .sp-find is not sticky
    4    Try-a-case buttons wrap inside the mock bar
    5    no "None needed": the Resources section only when there is one
    6    part gaps: .sp-head.is-noline, .sp-tkey swatches, .sp-numc, .sp-step-who, .sp-panel.is-yes/.is-no
    7    names: .sp-role/.sp-r-* chips, .sp-need, one legend system, viewchange, #sp-dec-msg inside .sp-dec-top;
         every sp- class of the samples and the questions page is styled by a part and named in SKILL.md;
         no page-made class for a part's job
    8a   .sp-table .is-num matches only td
    8c   .sp-switch on = brand; .sp-switch.is-change on = change red
    8d   a removed row's explanation (.sp-why, .sp-moved) is not struck
    8e   the test areas share column widths (fixed table layout)
    8f   find.js: the moved-to link shows its hidden target and scrolls to it; a hint when only removed rows
         match, with a way to show them; a "New on <date>" toggle (data-toggle="new") (harness: tests/spec_page_harness.js)
    8g   stub.js ships; SKILL.md names it, a full-length screenshot and the cloud-pack path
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
from test_spec_page_round2 import (classes_in, css_text, js_part, rules, selectors, skill_md,  # noqa: E402
                                   strip_comments, styled_classes)

SKILL = os.path.join(ROOT, "skills", "spec-page")
BUILD = os.path.join(SKILL, "build.sh")
PARTS = os.path.join(SKILL, "parts")
SRC = os.path.join(SKILL, "examples", "src")
HARNESS = os.path.join(HERE, "spec_page_harness.js")
TABS_HARNESS = os.path.join(HERE, "spec_page_tabs_harness.js")
QUESTIONS_PAGE = os.path.join(ROOT, "bin", "agent-questions-page.html")
BODIES = ("new-feature", "improvement", "flow", "owner-questions", "test-checklist", "reference-list")
# page-made classes the samples used for a part's job (round 3 item 7, item 6)
PAGE_MADE = (r"oq-chip", r"oq-(slots|cakes|lost|pay|roll)\b", r"rl-grp", r"rl-g-[a-z]+", r"tc-key", r"tc-k-[a-z]+",
             r"fl-no\b", r"fl-who\b", r"rl-num\b")


def read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def body(name):
    return read(os.path.join(SRC, name + ".body.html"))


def media_blocks(css, maxw):
    """The text of every @media (max-width: <= maxw px) block (one nesting level)."""
    out = []
    css = strip_comments(css)
    for m in re.finditer(r"@media[^{]*max-width:\s*(\d+)px[^{]*\{", css):
        if int(m.group(1)) > maxw or int(m.group(1)) < 600:
            continue
        depth, i = 1, m.end()
        while i < len(css) and depth:
            depth += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
        out.append(css[m.end():i - 1])
    return "\n".join(out)


def decls_of(css, pattern):
    """Declarations of every rule whose selector list has a selector matching pattern (full match)."""
    out = []
    for sel, decl in rules(css):
        if any(re.fullmatch(pattern, s.strip()) for s in sel.split(",")):
            out.append(decl)
    return out


def used_classes(html):
    out = set()
    for m in re.finditer(r'class="([^"]*)"', html):
        if "${" in m.group(1):
            continue
        out.update(m.group(1).split())
    return out


# ---------------------------------------------------------------- 1
class TestFlowMainColumn(unittest.TestCase):
    def tabs(self, scenario):
        res = subprocess.run(["node", TABS_HARNESS, os.path.join(PARTS, "tabs.js"), scenario],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def test_specui_flow_marks_the_main_column_on_its_svg(self):
        self.assertIn("data-sp-main-x", js_part("components"))

    def test_centre_scrolls_the_main_column_into_view(self):
        # box 375 wide, svg drawn 1200 wide, main column at x=300: scrollLeft = 300 - 375/2
        self.assertAlmostEqual(self.tabs("centre-main")["scrollLeft"], 112.5, delta=1)

    def test_centre_without_a_main_column_centres_the_drawing(self):
        self.assertAlmostEqual(self.tabs("centre-plain")["scrollLeft"], 412.5, delta=1)

    def test_skill_md_names_the_main_column(self):
        self.assertIn("data-sp-main-x", skill_md())


# ---------------------------------------------------------------- 2
class TestNarrowTables(unittest.TestCase):
    def test_sp_table_has_no_min_width_but_is_wide(self):
        for sel, decl in rules(css_text()):
            if "min-width" not in decl or not re.search(r"min-width:\s*[1-9]", decl):
                continue
            for s in sel.split(","):
                s = s.strip()
                last = re.split(r"[\s>+~]+", s)[-1]
                if re.search(r"\.sp-table\b", last):
                    with self.subTest(sel=s):
                        self.assertIn(".is-wide", last, "%r gives a .sp-table a min-width: only .sp-table.is-wide" % s)
        wide = decls_of(css_text(), r"(\.sp-tablewrap\s+)?\.sp-table\.is-wide")
        self.assertTrue(any(re.search(r"min-width:\s*560px", d) for d in wide), "no .sp-table.is-wide { min-width: 560px }")

    def test_skill_md_names_is_wide_and_is_stack_for_every_type(self):
        lines = [l for l in skill_md().splitlines() if "is-wide" in l and "is-stack" in l]
        self.assertTrue(lines, "one SKILL.md line names both .is-wide and .is-stack (the table rule for every type)")


# ---------------------------------------------------------------- 3
class TestReferenceOnPhone(unittest.TestCase):
    def test_ref_rows_stack_with_labels_under_640(self):
        phone = media_blocks(css_text(), 640)
        self.assertRegex(phone, r"\.sp-ref\b[^{]*\{[^}]*display:\s*(block|grid|flex)", "no card layout for .sp-ref rows under 640")
        self.assertRegex(phone, r"\.sp-ref\s+td\[data-label\]::before[^{]*\{[^}]*attr\(data-label\)|"
                                r"\.sp-ref\s+td\[data-label\]::before\s*,[^{]*\{[^}]*attr\(data-label\)|"
                                r"[^{]*\.sp-ref\s+td\[data-label\]::before[^{]*\{[^}]*attr\(data-label\)",
                         "a .sp-ref cell does not show its label under 640")

    def test_find_bar_is_not_sticky_under_640(self):
        phone = media_blocks(css_text(), 640)
        self.assertRegex(phone, r"\.sp-find\s*\{[^}]*position:\s*static")

    def test_reference_sample_cells_carry_labels(self):
        html = body("reference-list")
        table = re.search(r'<table class="[^"]*\bsp-ref\b.*?</table>', html, re.S)
        self.assertTrue(table)
        for row in re.findall(r"<tr[^>]*data-group[^>]*>(.*?)</tr>", table.group(0), re.S):
            for td in re.findall(r"<td\b[^>]*>", row):
                self.assertIn("data-label=", td, "a reference row cell without data-label: %s" % td)


# ---------------------------------------------------------------- 4
class TestTryACase(unittest.TestCase):
    def test_cases_wrap_inside_the_bar(self):
        css = css_text()
        for sel, decl in rules(css):
            if re.search(r"\.sp-cases\b", sel):
                self.assertNotRegex(decl, r"flex-wrap:\s*nowrap", "%r keeps Try-a-case on one line" % sel)
        self.assertTrue(any(re.search(r"flex-wrap:\s*wrap", d) for d in decls_of(css, r"\.sp-cases")))


# ---------------------------------------------------------------- 5
class TestResources(unittest.TestCase):
    def test_no_none_needed(self):
        self.assertNotIn("none needed", skill_md().lower())
        for name in BODIES:
            self.assertNotIn("none needed", body(name).lower(), name)

    def test_skill_md_says_resources_only_when_there_is_one(self):
        line = [l for l in skill_md().splitlines() if "Resources needed" in l]
        self.assertTrue(line)
        self.assertTrue(any(re.search(r"only (when|if)", l) for l in line), "say the Resources section is there only when there is one")


# ---------------------------------------------------------------- 6
class TestPartGaps(unittest.TestCase):
    def test_header_line_can_be_turned_off(self):
        d = decls_of(css_text(), r"\.sp-head\.is-noline")
        self.assertTrue(any(re.search(r"border-bottom:\s*(0|none)", x) for x in d), "no .sp-head.is-noline rule")
        self.assertRegex(body("test-checklist"), r'class="sp-head is-noline"')

    def test_tkey_has_result_swatches(self):
        css = css_text()
        for r in ("pass", "fail", "blk", "not"):
            self.assertTrue(decls_of(css, r"\.sp-tkey\s+i\.is-%s" % r), ".sp-tkey i.is-%s" % r)

    def test_not_run_swatch_is_visible(self):
        # task manager's 375 px look: the Not run swatch was pale on the pale canvas; it needs a strong edge or fill
        d = decls_of(css_text(), r"\.sp-tkey\s+i\.is-not")
        self.assertTrue(any(re.search(r"var\(--(line-strong|ink-muted|ink-faint|ink)\)", x) for x in d),
                        ".sp-tkey i.is-not uses a strong edge or fill (--line-strong / --ink-muted)")

    def test_number_circle_and_tinted_panels(self):
        css = css_text()
        self.assertTrue(any("border-radius: 50%" in d for d in decls_of(css, r"\.sp-numc")), ".sp-numc circle")
        for k, tint in (("yes", "success"), ("no", "danger")):
            d = decls_of(css, r"\.sp-panel\.is-%s" % k)
            self.assertTrue(any(re.search(r"background:\s*var\(--%s-tint\)" % tint, x) for x in d), ".sp-panel.is-%s" % k)

    def test_skill_md_names_the_new_parts(self):
        text = skill_md()
        for needle in (".sp-head.is-noline", ".sp-tkey", "is-pass", "is-fail", "is-blk", "is-not", ".sp-numc",
                       ".sp-step-who", ".sp-panel.is-yes", ".is-no", ".sp-need", "viewchange", ".sp-role", ".sp-r-"):
            self.assertIn(needle, text, needle)


# ---------------------------------------------------------------- 7
class TestOneNameSystem(unittest.TestCase):
    def test_one_legend_system(self):
        self.assertNotIn("sp-role-legend", css_text())
        self.assertNotIn("sp-role-legend", skill_md())
        for name in BODIES:
            self.assertNotIn("sp-role-legend", body(name), name)
        self.assertNotIn("sp-role-legend", read(QUESTIONS_PAGE))

    def test_no_page_made_class_for_a_part_job(self):
        for name in BODIES:
            html = body(name)
            for pat in PAGE_MADE:
                with self.subTest(body=name, cls=pat):
                    self.assertIsNone(re.search(r"(?<![\w-])\.?" + pat, html), "%s uses a page-made %s" % (name, pat))

    def test_every_sp_class_of_the_samples_and_questions_page_is_styled_and_named(self):
        styled = styled_classes()
        text = skill_md()
        pages = {n: body(n) for n in BODIES}
        pages["questions page"] = read(QUESTIONS_PAGE)
        for name, html in pages.items():
            for c in sorted(used_classes(html)):
                if not c.startswith("sp-"):
                    continue
                with self.subTest(page=name, cls=c):
                    self.assertIn(c, styled, "%s uses .%s: no part styles it" % (name, c))
                    self.assertRegex(text, r"(?<![\w-])\.?%s(?![\w-])" % re.escape(c), "%s uses .%s: SKILL.md does not name it" % (name, c))

    def test_dec_msg_sits_inside_dec_top(self):
        for name in BODIES:
            html = body(name)
            if 'id="sp-dec-msg"' not in html:
                continue
            with self.subTest(body=name):
                self.assertRegex(html, r'<div class="sp-dec-top">(?:(?!</div>).)*id="sp-dec-msg"', "#sp-dec-msg outside .sp-dec-top")


# ---------------------------------------------------------------- 8a-8e
class TestSmaller(unittest.TestCase):
    def test_is_num_matches_only_td(self):
        for s in selectors(css_text()):
            if "is-num" in s and "sp-table" in s:
                with self.subTest(sel=s):
                    # a number header may be aligned (th.is-num, fix order d0bff594); a bare .is-num hits text cells
                    self.assertRegex(s, r"\b(td|th)\.is-num\b", "%r also hits text cells" % s)

    def test_switch_on_is_brand_and_change_red_only_for_show_changes(self):
        css = css_text()
        on = decls_of(css, r"\.sp-switch\s+input:checked")
        self.assertTrue(any("var(--brand)" in d for d in on), ".sp-switch input:checked uses --brand")
        self.assertFalse(any("var(--change)" in d for d in on), "plain .sp-switch on is not change red")
        ch = decls_of(css, r"\.sp-switch\.is-change\s+input:checked")
        self.assertTrue(any("var(--change)" in d for d in ch), ".sp-switch.is-change input:checked uses --change")
        self.assertIn("is-change", js_part("views"), "views.js marks the Show changes switch")

    def test_removed_row_explanation_not_struck(self):
        css = strip_comments(css_text())
        # the explanation is span.sp-why made inline-block (TestRemovedRowExplanation), not a cell left out
        moved = decls_of(css, r"\.sp-ref\s+tr\.is-removed\s+\.sp-moved|\.sp-moved")
        self.assertTrue(any(re.search(r"display:\s*inline-block", d) and re.search(r"text-decoration:\s*none", d) for d in moved),
                        ".sp-moved sits in a struck cell: inline-block + text-decoration: none keeps it unstruck")

    def test_test_areas_share_column_widths(self):
        found = [d for sel, d in rules(css_text()) if "sp-tests" in sel and re.search(r"table-layout:\s*fixed", d)]
        self.assertTrue(found, "the test tables use a fixed layout so every area has the same columns")


# ---------------------------------------------------------------- 8f
class TestFindScript(unittest.TestCase):
    BODY = ('<main><div class="sp-find"><input class="sp-search" type="search">'
            '<div class="sp-fchips"><button class="sp-fchip" data-group="all">All <b></b></button>'
            '<button class="sp-fchip" data-group="bread">Bread <b></b></button>'
            '<button class="sp-fchip" data-group="cake">Cakes <b></b></button><span class="sp-fsep"></span>'
            '<button class="sp-fchip is-toggle" data-toggle="new">New on 14 Dec <b></b></button>'
            '<button class="sp-fchip is-toggle" data-toggle="removed">Show removed <b></b></button></div>'
            '<span class="sp-found"></span></div>'
            '<table class="sp-table sp-ref"><tbody>'
            '<tr id="r-rye" data-group="bread"><td>BR-103</td><td>Seeded rye</td></tr>'
            '<tr id="r-spelt" class="is-new" data-group="bread"><td>BR-110</td><td>Spelt loaf</td></tr>'
            '<tr id="r-sponge" data-group="cake"><td>CK-301</td><td>Sponge</td></tr>'
            '<tr id="r-old" class="is-removed" data-group="bread"><td>BR-109</td><td>Rye roll small '
            '<span class="sp-moved">now <a href="#r-rye">BR-103</a></span></td></tr>'
            '</tbody></table></main>\n')

    def run_find(self, actions):
        tmp = tempfile.mkdtemp(prefix="spec-find3-")
        self.addCleanup(shutil.rmtree, tmp, True)
        b, out = os.path.join(tmp, "b.html"), os.path.join(tmp, "o.html")
        with open(b, "w", encoding="utf-8") as fh:
            fh.write(self.BODY)
        res = subprocess.run(["bash", BUILD, "Find Test", b, out, "find"], cwd=tmp, capture_output=True, text=True, timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        run = subprocess.run(["node", HARNESS, out, json.dumps({"actions": actions})], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_moved_to_link_shows_its_hidden_target_and_scrolls_to_it(self):
        # removed rows on, search hides the target row, then the moved-to link is clicked
        r = self.run_find([{"click": '.sp-fchip[data-toggle="removed"]'}, {"input": ".sp-search", "value": "roll small"},
                           {"click": ".sp-moved a"}])
        self.assertFalse(r["rows"]["r-rye"], "the target row is still hidden")
        self.assertIn("r-rye", r["scrolled"], "the page did not scroll to the target row")

    def test_search_matching_only_removed_rows_shows_a_hint(self):
        r = self.run_find([{"input": ".sp-search", "value": "roll small"}])
        self.assertTrue(r["hint"], "no .sp-fhint element")
        self.assertFalse(r["hint"]["hidden"], "hint hidden")
        self.assertIn("only in removed", r["hint"]["text"].lower())

    def test_the_hint_offers_to_show_the_removed_rows(self):
        r = self.run_find([{"input": ".sp-search", "value": "roll small"}, {"click": ".sp-fhint button"}])
        self.assertFalse(r["rows"]["r-old"], "the matching removed row is still hidden")

    def test_no_hint_when_live_rows_match(self):
        r = self.run_find([{"input": ".sp-search", "value": "rye"}])
        self.assertTrue(r["hint"] is None or r["hint"]["hidden"] or "only in removed" not in r["hint"]["text"].lower())

    def test_new_toggle_filters_to_new_rows(self):
        r = self.run_find([{"click": '.sp-fchip[data-toggle="new"]'}])
        self.assertFalse(r["rows"]["r-spelt"])
        self.assertTrue(r["rows"]["r-rye"])
        self.assertTrue(r["rows"]["r-sponge"])

    def test_skill_md_names_the_new_find_pieces(self):
        text = skill_md()
        for needle in ('data-toggle="new"', ".sp-fhint", ".sp-why"):
            self.assertIn(needle, text, needle)


# ---------------------------------------------------------------- 8g
class TestCheckKit(unittest.TestCase):
    def test_stub_js_ships(self):
        path = os.path.join(SKILL, "stub.js")
        self.assertTrue(os.path.isfile(path), "skills/spec-page/stub.js")
        src = read(path)
        for needle in ("window.claude", "use", "db", "user", "profiles", "onSnapshot", "collection", "doc"):
            self.assertIn(needle, src, needle)

    def test_stub_js_feeds_a_decision_page(self):
        # the stub alone, loaded before the decisions part, makes the page show an answered card
        tmp = tempfile.mkdtemp(prefix="spec-stub-")
        self.addCleanup(shutil.rmtree, tmp, True)
        out = os.path.join(tmp, "o.js")
        script = ("global.window = global; " + read(os.path.join(SKILL, "stub.js")) +
                  "\n;(async () => { const db = await window.claude.use('db'); const u = await window.claude.use('user');"
                  " let n = 0; db.collection('decisions').onSnapshot(s => { n += s.docChanges().length; });"
                  " await new Promise(r => setTimeout(r, 50)); const id = await u.id();"
                  " process.stdout.write(JSON.stringify({rows: n, id: typeof id})); })();")
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(script)
        res = subprocess.run(["node", out], capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        r = json.loads(res.stdout)
        self.assertGreaterEqual(r["rows"], 1, "the stub returns sample rows")
        self.assertEqual(r["id"], "string")

    def test_skill_md_names_stub_full_length_shot_and_cloud_pack_path(self):
        text = skill_md()
        self.assertIn("stub.js", text)
        self.assertRegex(text.lower(), r"full[- ]length")
        self.assertIn(".claude/skills/spec-page", text)


# ---------------------------------------------------------------- PR REVIEW fix order d0bff594
class TestNumberColumns(unittest.TestCase):
    def test_number_header_right_without_mono(self):
        css = css_text()
        d = decls_of(css, r"\.sp-table\s+th\.is-num")
        self.assertTrue(any(re.search(r"text-align:\s*right", x) for x in d), ".sp-table th.is-num right-aligned")
        for x in decls_of(css, r"(\.sp-table\s+)?(th)?\.is-num"):
            if "td" in x:
                continue
            self.assertNotIn("font-mono", x, "a header .is-num rule sets the mono font")
        self.assertFalse(any("font-mono" in x for x in d), "th.is-num is not mono")

    def test_number_cell_mono_right(self):
        d = decls_of(css_text(), r"\.sp-table\s+td\.is-num")
        self.assertTrue(any("font-mono" in x for x in d), "td.is-num mono")
        self.assertTrue(any(re.search(r"text-align:\s*right", x) for x in d), "td.is-num right-aligned")

    def test_number_cells_left_in_phone_cards(self):
        m = media_blocks(css_text(), 640)
        for pat in (r"\.sp-table\.is-stack\s+td\.is-num", r"table\.sp-ref\s+td\.is-num"):
            with self.subTest(sel=pat):
                d = decls_of(m, pat)
                self.assertTrue(any(re.search(r"text-align:\s*left", x) for x in d), "%s left under 640 px" % pat)

    def test_reference_sample_uses_is_num(self):
        html = body("reference-list")
        self.assertNotIn("rl-num", html)
        self.assertRegex(html, r'<th class="is-num">Price</th>')
        self.assertGreaterEqual(len(re.findall(r'<td class="is-num"', html)), 10)


class TestFullLengthShotCommand(unittest.TestCase):
    def test_skill_md_has_one_copy_paste_full_length_command(self):
        text = skill_md()
        blocks = re.findall(r"```[a-z]*\n(.*?)```", text, re.S)
        hits = [b for b in blocks if "scrollHeight" in b and "--headless" in b and "--screenshot" in b
                and re.search(r"--window-size=\d+,\$\{?\w+", b)]
        self.assertTrue(hits, "a fenced command that measures scrollHeight, then screenshots at that height")
        self.assertNotRegex(text, r"or open it once and note it")
        # fix order 753a315d: measure after load (flow / chart parts draw on DOMContentLoaded, fonts later)
        self.assertTrue(any(re.search(r"addEventListener\(\s*['\"]load['\"]|onload", b) for b in hits),
                        "the block measures the height after the load event")
        self.assertTrue(any('C="<chrome>"' in b for b in hits), 'the Chrome path is a C="<chrome>" placeholder')


class TestRemovedRowExplanation(unittest.TestCase):
    def test_css_keeps_the_explanation_unstruck(self):
        d = decls_of(css_text(), r"\.sp-ref\s+tr\.is-removed\s+(span)?\.sp-why")
        self.assertTrue(any(re.search(r"display:\s*inline-block", x) for x in d), "inline-block, so line-through does not pass in")
        self.assertTrue(any(re.search(r"text-decoration:\s*none", x) for x in d))
        self.assertNotIn("td:not(.sp-why)", css_text())

    def test_reference_sample_shows_an_explained_removed_row(self):
        rows = re.findall(r'<tr[^>]*class="[^"]*is-removed[^"]*"[^>]*>(.*?)</tr>', body("reference-list"), re.S)
        self.assertTrue(any(re.search(r'<span class="sp-why">[^<]{3,}', r) for r in rows),
                        "a removed row carries span.sp-why with text")

    def test_skill_md_names_the_element(self):
        text = skill_md()
        self.assertIn("span.sp-why", text)
        self.assertNotIn("explanation cell `.sp-why`", text)


# ---------------------------------------------------------------- UI CHECK fix order 08d8f9d9
class TestMockControlsOnPhone(unittest.TestCase):
    def test_mock_bar_wraps(self):
        d = decls_of(css_text(), r"(\.sp-toc)?\.sp-mock-ctl")
        self.assertTrue(any(re.search(r"flex-wrap:\s*wrap", x) for x in d), ".sp-mock-ctl flex-wrap: wrap")

    def test_try_a_case_takes_its_own_row_under_640(self):
        d = decls_of(media_blocks(css_text(), 640), r"(\.sp-mock-ctl\s+)?\.sp-cases")
        self.assertTrue(any(re.search(r"flex(-basis)?:[^;]*\b100%|width:\s*100%", x) for x in d),
                        ".sp-cases takes a full row under 640 px")


class TestRemovedCardLabels(unittest.TestCase):
    def test_card_labels_of_removed_rows_are_not_struck(self):
        # line-through passes into a ::before that is block or inline; only an atomic box (inline-block,
        # float, absolute) or a cell that is not struck keeps the label clean
        m = media_blocks(css_text(), 640)
        d = decls_of(m, r"(table)?\.sp-ref(\s+tr\.is-removed)?\s+td(\[data-label\])?::before")
        atomic = any(re.search(r"display:\s*inline-block|float:\s*(left|right)|position:\s*absolute", x) for x in d)
        self.assertTrue(atomic, "the reference card label is an atomic box (e.g. inline-block, width 100%%), so the strike does not pass in")

    def test_card_values_wrap_under_their_label(self):
        # fix order 5ee850dc: an inline-block label in a nowrap cell keeps the value on the label's line and clips it
        m = media_blocks(css_text(), 640)
        for pat in (r"table\.sp-ref\s+td\.is-code", r"table\.sp-ref\s+td\.is-num", r"\.sp-table\.is-stack\s+td\.is-num"):
            with self.subTest(sel=pat):
                d = decls_of(m, pat)
                self.assertTrue(any(re.search(r"white-space:\s*normal", x) for x in d), "%s white-space: normal under 640 px" % pat)


if __name__ == "__main__":
    unittest.main()
