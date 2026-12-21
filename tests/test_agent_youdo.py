"""you-need-to-do (rules/human.md H3, rules/output.md): the fixed section for actions only the human can do. `agent-file.sh youdo`
prints it; the Stop hook (agent-decide-hook.sh) checks its heading, its place before the decide section, and that a reply
that asks the human to do something puts that ask under it. Heading and placement check only: no store. zh and en twins."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from test_agent_decide import DO, HEAD, NONE, QA, QB, QC, HookCase  # noqa: E402

ACT = {"zh": ["**TD1.** 在终端输入这一行：", "   ! agent-ceo.sh register"], "en": ["**TD1.** In the terminal, type this line:", "   ! agent-ceo.sh register"]}


class TestYouDo(HookCase):
    def body(self, *parts):
        return "## Result\nAll passed.\n\n" + "\n".join(parts) + "\n"

    def test_both_sections_pass_with_a_question_open(self):
        self.ask(QA)
        self.assertEqual(self.stop(self.reply(*self.decide()[1:])), "")

    def test_both_sections_pass_with_nothing_open(self):
        self.assertEqual(self.stop(self.reply("1. an old question")), "")

    def test_none_word_passes(self):
        text = self.body(DO[self.lang], NONE[self.lang], "", HEAD[self.lang], NONE[self.lang])
        self.assertEqual(self.stop(text), "")

    def test_a_report_missing_the_section_is_flagged_once(self):
        text = self.body(HEAD[self.lang], NONE[self.lang])
        self.assertBlocked(self.stop(text), DO[self.lang], "agent-file.sh youdo")
        self.assertEqual(self.stop(text), "")

    def test_missing_section_is_flagged_with_an_open_question_too(self):
        self.ask(QA)
        self.assertBlocked(self.stop(self.reply(*self.decide()[1:], do="")), DO[self.lang])

    def test_the_wrong_heading_is_flagged(self):
        for bad in ("## 你要做", "## Actions", "## You need to act"):
            text = self.body(bad, NONE[self.lang], "", HEAD[self.lang], NONE[self.lang])
            self.assertBlocked(self.stop(text), DO[self.lang])

    def test_a_variant_heading_is_flagged_as_wrong(self):
        other = {"zh": "## 你需要做", "en": "## You have to do"}[self.lang]
        text = self.body(other, NONE[self.lang], "", HEAD[self.lang], NONE[self.lang])
        self.assertBlocked(self.stop(text), "wrong heading", DO[self.lang])

    def test_a_bang_line_outside_the_section_is_flagged(self):
        text = self.body("Run this:", "! agent-ceo.sh register", "", DO[self.lang], NONE[self.lang], "", HEAD[self.lang], NONE[self.lang])
        self.assertBlocked(self.stop(text), "outside", DO[self.lang])

    def test_a_click_or_paste_ask_outside_the_section_is_flagged(self):
        ask = {"zh": "请你点击窗口里的 Yes。", "en": "Please click Yes in the window."}[self.lang]
        text = self.body(ask, "", DO[self.lang], NONE[self.lang], "", HEAD[self.lang], NONE[self.lang])
        self.assertBlocked(self.stop(text), "outside")

    def clean_report(self, *lines):
        return self.body(*lines, "", DO[self.lang], NONE[self.lang], "", HEAD[self.lang], NONE[self.lang])

    def test_report_text_that_is_not_an_ask_is_not_flagged(self):
        for line in ("1. Click Save", "- Type check passes", "> ! agent-ceo.sh register", "```\ntype Props = { a: string }\n```",
                     "~~~\n! rm -rf build\n~~~", "登录页面已修好, 您的输入已保存.", "1. 点击保存", "- 输入框已加校验", "you can click Save to test", "用户申请登录后可见", "受邀请登录的用户可见"):
            self.assertEqual(self.stop(self.clean_report(line)), "", line)

    def test_a_to_do_heading_is_not_the_section_heading(self):
        text = self.body("## To do", "- write docs", "", HEAD[self.lang], NONE[self.lang])
        self.assertBlocked(self.stop(text), DO[self.lang])

    def test_real_asks_outside_the_section_are_flagged(self):
        for line in ("Please click Yes in the window.", "You need to paste the token.", "请你点击窗口里的 Yes。", "你需要输入这一行。", "! agent-ceo.sh register"):
            self.assertBlocked(self.stop(self.clean_report(line)), "outside")

    def test_an_action_under_the_section_passes(self):
        text = self.body(DO[self.lang], *ACT[self.lang], "", HEAD[self.lang], NONE[self.lang])
        self.assertEqual(self.stop(text), "")

    def test_the_decide_section_before_the_do_section_is_flagged(self):
        text = self.body(HEAD[self.lang], NONE[self.lang], "", DO[self.lang], NONE[self.lang])
        self.assertBlocked(self.stop(text), "order")

    def test_a_short_chat_reply_is_silent(self):
        self.assertEqual(self.stop("Done. Short answer."), "")

    def test_a_task_manager_is_never_flagged(self):
        self.assertEqual(self.stop(self.body(HEAD[self.lang], NONE[self.lang]), main=False), "")

    def test_a_stop_after_a_block_is_never_blocked_again(self):
        self.assertEqual(self.stop(self.body(HEAD[self.lang], NONE[self.lang]), active=True), "")

    def test_youdo_prints_the_heading_and_none(self):
        self.assertEqual(self.af("youdo").stdout.splitlines(), [DO[self.lang], NONE[self.lang]])

    def test_youdo_prints_given_items_with_the_td_prefix(self):
        out = self.af("youdo", "Terminal: ! agent-ceo.sh register", "Click Yes").stdout.splitlines()
        self.assertEqual(out, [DO[self.lang], "**TD1.** Terminal: ! agent-ceo.sh register", "**TD2.** Click Yes"])

    def test_youdo_and_decide_share_no_number(self):
        for q in (QA, QB, QC):
            self.ask(q)
        do = self.af("youdo", "Click Yes", "Paste the token").stdout.splitlines()[1:]
        dec = self.af("decide").stdout.splitlines()[1:]
        do_nums = {l.split(".")[0].strip("*") for l in do}
        dec_nums = {l.split(".")[0].strip("*") for l in dec if l[:1].isdigit() or l.startswith("**")}
        self.assertEqual(do_nums, {"TD1", "TD2"})
        self.assertTrue({"1", "2", "3"} <= dec_nums, dec_nums)
        self.assertFalse(do_nums & dec_nums)

    def test_a_hand_written_a_numbered_section_passes(self):
        text = self.body(DO[self.lang], "**TD1.** Click Yes in the window.", "**TD2.** Paste the token.", "", HEAD[self.lang], NONE[self.lang])
        self.assertEqual(self.stop(text), "")
        text = self.body(DO[self.lang], "A1. Click Yes in the window.", "- A2. Paste the token.", "", HEAD[self.lang], NONE[self.lang])
        self.assertEqual(self.stop(text), "")

    def test_a_numbered_section_with_an_open_question_passes(self):
        self.ask(QA)
        self.assertEqual(self.stop(self.reply(*self.decide()[1:], do=self.af("youdo", "Click Yes", "Paste it").stdout + "\n")), "")

    def test_youdo_comes_before_decide_in_the_printed_pair(self):
        self.ask(QA)
        both = self.af("youdo").stdout + self.af("decide").stdout
        self.assertLess(both.index(DO[self.lang]), both.index(HEAD[self.lang]))
        self.assertEqual(self.stop("## Result\nAll passed.\n\n" + both), "")


class TestYouDoZh(TestYouDo):
    lang = "zh"
