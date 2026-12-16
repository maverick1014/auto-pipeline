"""decide-list (requirements/decide-list.md): `agent-file.sh ask|decide|answer|drop` and the Stop hook
agent-decide-hook.sh. The examples table of the requirement, the hook's no-loop rule and the role filter.
Every example runs in zh and en."""
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import ScriptCase  # noqa: E402

NOW = "2026-12-16 10:00"
MAIN_PID = "424242"
HEAD = {"zh": "## 要你决定", "en": "## To decide"}
NONE = {"zh": "无", "en": "none"}
QA, QB, QC = "Merge PR 12 (stock lock page) to main", "Delete branch old-ui (unused)", "Publish 0.70 (new release)"


class DecideCase(ScriptCase):
    script = "agent-file.sh"
    lang = "en"

    def setUp(self):
        super().setUp()
        self.repo.fake_home()       # never the machine's real CEO registry (before set_conf: settings live in the home)
        self.repo.set_conf("language", self.lang)
        self.env = {"AGENT_FAKE_NOW": NOW}

    def af(self, *args, ok=True):
        r = self.repo.run("agent-file.sh", *args, env=self.env)
        if ok:
            self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def ask(self, text, rec="ok"):
        return self.af("ask", text, "--rec", rec).stdout.strip()

    def decide(self):
        return self.af("decide").stdout.splitlines()


class TestAskDecide(DecideCase):
    def test_numbers_are_kept_and_never_reused(self):
        self.assertEqual(self.ask(QA), "1")
        self.assertEqual(self.ask(QB), "2")
        self.af("answer", "1", "ok go")
        self.assertEqual(self.ask(QC), "3")
        out = self.decide()
        self.assertEqual(out[0], HEAD[self.lang])
        self.assertEqual(len(out), 3)
        self.assertTrue(out[1].startswith("2. " + QB), out)
        self.assertTrue(out[2].startswith("3. " + QC), out)
        self.assertNotIn("1.", "\n".join(out))
        self.assertNotIn("Q", "\n".join(out[1:]).replace(QB, "").replace(QC, ""))

    def test_all_answered_then_the_next_is_not_one_again(self):
        self.ask(QA)
        self.af("answer", "Q1", "ok")
        self.assertEqual(self.decide(), [HEAD[self.lang], NONE[self.lang]])
        self.assertEqual(self.ask(QB), "2")

    def test_nothing_open(self):
        self.assertEqual(self.decide(), [HEAD[self.lang], NONE[self.lang]])

    def test_the_recommendation_is_printed(self):
        self.ask(QA, "ok")
        self.assertIn("ok", self.decide()[1])

    def test_drop_closes_and_the_number_stays_used(self):
        self.ask(QA)
        self.af("drop", "1", "he said forget it")
        self.assertEqual(self.decide()[1], NONE[self.lang])
        self.assertEqual(self.ask(QB), "2")

    def test_answer_or_drop_of_a_closed_or_missing_question_is_refused(self):
        self.ask(QA)
        self.af("answer", "1", "ok")
        self.assertNotEqual(self.af("answer", "1", "again", ok=False).returncode, 0)
        self.assertNotEqual(self.af("drop", "9", "x", ok=False).returncode, 0)
        self.assertNotEqual(self.af("ask", QB, ok=False).returncode, 0, "ask needs --rec")

    def test_the_same_open_question_is_not_filed_twice(self):
        self.ask(QA)
        self.assertEqual(self.ask(QA), "1 (already open)")
        self.assertEqual(len([l for l in self.decide() if l[:1].isdigit()]), 1)


class TestAskLock(DecideCase):
    def test_parallel_asks_get_distinct_numbers_and_lose_no_line(self):
        script = self.repo.script_path("agent-file.sh")
        env = self.repo._env(dict(self.env))
        procs = [subprocess.Popen([script, "ask", "question %d" % i, "--rec", "ok"], cwd=self.repo.cwd, env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for i in range(8)]
        got = sorted(p.communicate()[0].strip() for p in procs)
        self.assertEqual(got, sorted(str(i) for i in range(1, 9)))
        self.assertEqual(len([l for l in self.decide() if l[:1].isdigit()]), 8)

    def test_questions_lists_the_open_asked_rows(self):
        self.ask(QA)
        self.ask(QB)
        self.af("answer", "1", "ok")
        out = self.af("questions").stdout
        self.assertIn("2. " + QB, out)
        self.assertNotIn(QA, out)
        self.assertNotIn("2.", self.af("questions", "--json").stdout)


class TestAskDecideZh(TestAskDecide):
    lang = "zh"


class HookCase(DecideCase):
    def setUp(self):
        super().setUp()
        with open(self.repo.path(".git", "agent_main.lock"), "w") as fh:
            fh.write("%s 2026-12-16 09:00 s1 term_m\n" % MAIN_PID)
        self.n = 0

    def transcript(self, text):
        self.n += 1
        path = os.path.join(self.repo.base, "t%d.jsonl" % self.n)
        recs = [{"type": "user", "message": {"role": "user", "content": "hi"}},
                {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}]
        with open(path, "w") as fh:
            fh.write("\n".join(json.dumps(r) for r in recs) + "\n")
        return path

    def stop(self, text, main=True, active=False, sid="s1", agent=False, message=False):
        env = dict(self.env)
        env.update({"CLAUDE_PID": MAIN_PID} if main else {"CLAUDE_PID": "999999", "AGENT_ROLE": "task-manager"})
        payload = {"hook_event_name": "Stop", "session_id": sid, "cwd": self.repo.dir,
                   "transcript_path": self.transcript(text), "stop_hook_active": active}
        if agent:
            payload["agent_id"] = "a1"
        if message:     # the Stop payload carries the last reply; the transcript is then not needed
            payload["last_assistant_message"] = text
            payload["transcript_path"] = os.path.join(self.repo.base, "missing.jsonl")
        r = self.repo.run("agent-decide-hook.sh", stdin=json.dumps(payload), env=env)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return r.stdout

    def reply(self, *items, head=None):
        return "Done.\n\n%s\n%s\n" % (head or HEAD[self.lang], "\n".join(items))

    def assertBlocked(self, out, *words):
        data = json.loads(out)
        self.assertEqual(data["decision"], "block")
        self.assertNotIn("\n", data["reason"])
        for w in words:
            self.assertIn(w, data["reason"])


class TestStopHook(HookCase):
    def two_open(self):
        self.ask(QA)
        self.ask(QB)
        self.ask(QC)
        self.af("answer", "1", "ok")          # Q2 and Q3 open

    def test_a_good_reply_is_silent(self):
        self.two_open()
        self.assertEqual(self.stop(self.reply(*self.decide()[1:])), "")

    def test_a_wrong_heading_is_flagged(self):
        self.two_open()
        out = self.stop(self.reply(*self.decide()[1:], head="## 需要你决定"))
        self.assertBlocked(out, "heading")

    def test_the_other_heading_forms_are_flagged(self):
        self.two_open()
        self.assertBlocked(self.stop(self.reply(*self.decide()[1:], head="## 待你决定")), "heading")

    def test_a_missing_open_question_is_flagged(self):
        self.two_open()
        self.assertBlocked(self.stop(self.reply(self.decide()[2])), "open question 2 is missing")

    def test_a_number_that_is_not_its_own_is_flagged(self):
        self.two_open()
        out = self.stop(self.reply("1. %s (ok)" % QB, "Q3. %s (ok)" % QC))
        self.assertBlocked(out)
        self.assertTrue("number" in json.loads(out)["reason"] or "own" in json.loads(out)["reason"])

    def test_plain_numbers_are_accepted_and_the_old_q_form_too(self):
        self.two_open()
        self.assertEqual(self.stop(self.reply("2. %s (ok)" % QB, "3. %s (ok)" % QC)), "")
        self.assertEqual(self.stop(self.reply("Q2. %s (ok)" % QB, "Q3. %s (ok)" % QC)), "")

    def test_a_closed_number_is_flagged_plain(self):
        self.two_open()
        out = self.stop(self.reply("1. %s (ok)" % QB, "3. %s (ok)" % QC))
        self.assertBlocked(out, "number 1 is not an open question's own number (open: 2, 3)")

    def test_no_decide_section_and_nothing_open_is_silent(self):
        self.assertEqual(self.stop("Done. Nothing more."), "")
        self.assertEqual(self.stop(self.reply("1. an old question")), "")

    def test_a_short_chat_reply_with_open_questions_is_silent(self):
        self.two_open()
        self.assertEqual(self.stop("Done. Short answer."), "")

    def test_a_report_with_a_heading_and_no_decide_section_is_flagged_once(self):
        self.two_open()
        text = "## Result\nAll passed.\n"
        out = self.stop(text)
        self.assertBlocked(out, "open questions 2, 3 are missing", "agent-file.sh decide")
        self.assertEqual(self.stop(text), "")

    def test_a_long_reply_with_no_decide_section_is_flagged(self):
        self.two_open()
        self.assertBlocked(self.stop("\n".join("line %d" % i for i in range(12))), "open questions 2, 3 are missing")
        self.assertEqual(self.stop("\n".join("line %d" % i for i in range(9))), "")

    def test_one_open_question_reads_in_the_singular(self):
        self.ask(QA)
        out = self.stop("## Result\nAll passed.\n")
        self.assertBlocked(out, "open question 1 is missing")
        self.assertNotIn("questions", json.loads(out)["reason"])

    def test_the_store_is_the_one_of_the_payload_cwd_not_the_process_cwd(self):
        self.two_open()
        env = dict(self.env, CLAUDE_PID=MAIN_PID)
        env.pop("CLAUDE_PROJECT_DIR", None)
        payload = {"session_id": "s1", "cwd": self.repo.dir, "last_assistant_message": "## Result\nAll passed.\n"}
        r = self.repo.run("agent-decide-hook.sh", stdin=json.dumps(payload), env=env, cwd=self.repo.base)
        self.assertBlocked(r.stdout, "open questions 2, 3 are missing")

    def test_the_payload_last_assistant_message_is_used_first(self):
        self.two_open()
        self.assertBlocked(self.stop(self.reply(self.decide()[2]), message=True), "open question 2 is missing")
        self.assertEqual(self.stop(self.reply(*self.decide()[1:]), message=True), "")

    def test_only_the_decide_heading_forms_start_a_section(self):
        self.two_open()
        text = "## 已决定\n1. done thing\n2. other\n"
        self.assertBlocked(self.stop(text), "open questions 2, 3 are missing")
        self.assertBlocked(self.stop("## Decisions\n1. x\n", message=True), "open questions 2, 3 are missing")

    def test_indented_sub_steps_are_not_foreign_numbers(self):
        self.two_open()
        items = self.decide()[1:]
        text = self.reply(items[0], "   1. look at the page", "   2. press ok", items[1])
        self.assertEqual(self.stop(text), "")

    def test_nothing_open_never_starts_python(self):
        shim = os.path.join(self.repo.base, "shim")
        os.makedirs(shim)
        marker = os.path.join(self.repo.base, "python-ran")
        with open(os.path.join(shim, "python3"), "w") as fh:
            fh.write("#!/bin/sh\ntouch '%s'\nexit 0\n" % marker)
        os.chmod(os.path.join(shim, "python3"), 0o755)
        env = dict(self.env, CLAUDE_PID=MAIN_PID, PATH=shim + os.pathsep + os.environ["PATH"])
        r = self.repo.run("agent-decide-hook.sh", stdin=json.dumps({"session_id": "s1", "cwd": self.repo.dir}), env=env)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        self.assertFalse(os.path.exists(marker))

    def test_the_same_reply_is_never_blocked_twice(self):
        self.two_open()
        bad = self.reply(self.decide()[2])
        self.assertBlocked(self.stop(bad), "open question 2 is missing")
        self.assertEqual(self.stop(bad), "")

    def test_a_stop_after_a_block_is_never_blocked_again(self):
        self.two_open()
        self.assertEqual(self.stop(self.reply(self.decide()[2]), active=True), "")

    def test_a_task_manager_is_never_flagged(self):
        self.two_open()
        self.assertEqual(self.stop(self.reply(self.decide()[2]), main=False), "")

    def test_a_subagent_is_never_flagged(self):
        self.two_open()
        self.assertEqual(self.stop(self.reply(self.decide()[2]), agent=True), "")

    def test_a_second_session_is_not_flagged(self):
        self.two_open()
        env = dict(self.env, CLAUDE_PID="777777")
        payload = {"session_id": "s9", "cwd": self.repo.dir, "transcript_path": self.transcript(self.reply(self.decide()[2]))}
        r = self.repo.run("agent-decide-hook.sh", stdin=json.dumps(payload), env=env)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_the_registered_ceo_session_is_flagged(self):
        self.two_open()
        full = self.decide()      # read before the CEO is registered: the CEO's own window shows the full list
        home = self.repo.fake_home()
        os.makedirs(os.path.join(home, ".auto-pipeline"))
        pid = os.getpid()
        lstart = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                                env=dict(os.environ, LC_ALL="C", LC_TIME="C")).stdout.strip()
        with open(os.path.join(home, ".auto-pipeline", "ceo.json"), "w") as fh:
            json.dump({"repo": self.repo.dir, "session": "ceo1", "pid": pid, "pid_start": lstart}, fh)
        env = dict(self.env, CLAUDE_PID="777777")
        payload = {"session_id": "ceo1", "cwd": self.repo.dir, "transcript_path": self.transcript(self.reply(full[2]))}
        r = self.repo.run("agent-decide-hook.sh", stdin=json.dumps(payload), env=env)
        self.assertBlocked(r.stdout, "open question 2 is missing")

    def test_the_hook_is_in_hooks_json_for_stop(self):
        root = os.path.dirname(HERE)
        with open(os.path.join(root, "hooks", "hooks.json")) as fh:
            stop = json.load(fh)["hooks"]["Stop"]
        cmds = [h["command"] for g in stop for h in g["hooks"]]
        self.assertTrue([c for c in cmds if "agent-decide-hook.sh" in c], cmds)


class TestStopHookZh(TestStopHook):
    lang = "zh"


class ViaCeoMixin:
    """With a live CEO and a caller that is not the CEO, the owner's questions go through the CEO."""

    def register_ceo(self):
        home = self.repo.fake_home()
        os.makedirs(os.path.join(home, ".auto-pipeline"), exist_ok=True)
        pid = os.getpid()
        lstart = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                                env=dict(os.environ, LC_ALL="C", LC_TIME="C")).stdout.strip()
        with open(os.path.join(home, ".auto-pipeline", "ceo.json"), "w") as fh:
            json.dump({"repo": "/x/niagawan-ceo", "session": "ceo1", "pid": pid, "pid_start": lstart}, fh)
        return pid

    def as_repo(self):
        self.env = dict(self.env, CLAUDE_PID="777777")

    def as_ceo(self, pid):
        self.env = dict(self.env, CLAUDE_PID=str(pid))


class TestViaCeo(ViaCeoMixin, DecideCase):
    def test_live_ceo_ask_prints_the_forward_line_and_keeps_the_number(self):
        self.as_repo()
        self.register_ceo()
        out = self.af("ask", QA, "--rec", "ok").stdout.splitlines()
        self.assertEqual(out[0], "1")
        self.assertEqual(out[1], "ASK VIA CEO: send to niagawan-ceo CEO: [%s] Q1 %s (Recommended: ok)"
                         % (os.path.basename(self.repo.dir), QA))
        self.assertEqual(self.af("ask", QB, "--rec", "ok").stdout.splitlines()[0], "2")
        self.assertIn("Q1 | open", open(self.repo.path(".git", "agent_ask.txt")).read())

    def test_a_registered_but_dead_ceo_falls_back_to_the_human(self):
        self.as_repo()
        self.register_ceo()
        path = os.path.join(self.repo.fake_home(), ".auto-pipeline", "ceo.json")
        with open(path) as fh:
            data = json.load(fh)
        data["pid_start"] = "Mon Jan  1 00:00:00 2001"      # the pid is alive but is not the CEO's process any more
        with open(path, "w") as fh:
            json.dump(data, fh)
        self.assertEqual(self.af("ask", QA, "--rec", "ok").stdout.strip(), "1")
        self.assertIn(QA, "\n".join(self.decide()))
        self.assertNotIn("asked via CEO", "\n".join(self.decide()))
        data["pid"] = 999999
        with open(path, "w") as fh:
            json.dump(data, fh)
        self.assertEqual(self.af("ask", QB, "--rec", "ok").stdout.strip(), "2")

    def test_no_ceo_is_today_s_behaviour(self):
        self.as_repo()
        self.assertEqual(self.af("ask", QA, "--rec", "ok").stdout.strip(), "1")
        self.assertEqual(self.decide(), [HEAD[self.lang], "1. %s (%s: ok)" % (QA, "建议" if self.lang == "zh" else "recommended")])

    def test_the_ceo_itself_gets_no_forward_line_and_the_full_list(self):
        pid = self.register_ceo()
        self.as_ceo(pid)
        self.assertEqual(self.af("ask", QA, "--rec", "ok").stdout.strip(), "1")
        self.assertIn(QA, "\n".join(self.decide()))
        self.assertNotIn("asked via CEO", "\n".join(self.decide()))

    def test_decide_with_a_ceo_says_asked_via_ceo(self):
        self.as_repo()
        self.register_ceo()
        self.ask(QA)
        self.ask(QB)
        self.assertEqual(self.decide(), [HEAD[self.lang], "(asked via CEO: Q1, Q2)"])
        self.af("answer", "1", "ok")
        self.af("answer", "2", "ok")
        self.assertEqual(self.decide(), [HEAD[self.lang], NONE[self.lang]])

    def test_answer_via_ceo_is_recorded(self):
        self.as_repo()
        self.register_ceo()
        self.ask(QA)
        self.assertEqual(self.af("answer", "1", "yes merge", "--via-ceo").stdout.strip(), "1 answered")
        self.assertIn("| answer (via CEO): yes merge", open(self.repo.path(".git", "agent_ask.txt")).read())
        self.assertNotEqual(self.af("answer", "1", "again", "--via-ceo", ok=False).returncode, 0)
        self.assertNotEqual(self.af("drop", "1", "x", "--via-ceo", ok=False).returncode, 0)


class TestViaCeoZh(TestViaCeo):
    lang = "zh"


class TestViaCeoHook(ViaCeoMixin, HookCase):
    def test_the_stop_hook_accepts_the_asked_via_ceo_form(self):
        self.register_ceo()
        self.as_repo()
        self.ask(QA)
        self.ask(QB)
        self.assertEqual(self.stop(self.reply("(asked via CEO: Q1, Q2)")), "")

    def test_the_stop_hook_flags_a_missing_number_in_the_form(self):
        self.register_ceo()
        self.as_repo()
        self.ask(QA)
        self.ask(QB)
        self.assertBlocked(self.stop(self.reply("(asked via CEO: Q1)")), "open question 2 is missing")


class TestViaCeoHookZh(TestViaCeoHook):
    lang = "zh"


if __name__ == "__main__":
    unittest.main()
