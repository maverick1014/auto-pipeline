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

from scripthelp import ScriptCase, real_transcript  # noqa: E402

NOW = "2026-12-16 10:00"
MAIN_PID = "424242"
HEAD = {"zh": "## 要你决定", "en": "## To decide"}
NONE = {"zh": "无", "en": "none"}
DO = {"zh": "## 需要你做", "en": "## You need to do"}
QA, QB, QC = "Merge PR 12 (stock lock page) to main", "Delete branch old-ui (unused)", "Publish 0.70 (new release)"


class DecideCase(ScriptCase):
    script = "agent-file.sh"
    lang = "en"

    def setUp(self):
        super().setUp()
        self.repo.fake_home()       # never the machine's real CEO registry (before set_conf: settings live in the home)
        self.repo.set_conf("language", self.lang)
        self.env = {"AGENT_FAKE_NOW": NOW, "AGENT_ASK_LANG_OFF": "1"}   # old fixtures are English; the language tests below turn it off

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
        self.assertEqual(len(out), 5)       # heading, then question and recommendation of each
        self.assertTrue(out[1].startswith("**2.** " + QB), out)
        self.assertTrue(out[3].startswith("**3.** " + QC), out)
        self.assertNotIn("**1.**", "\n".join(out))
        self.assertNotIn("Q", "\n".join(out[1:]).replace(QB, "").replace(QC, ""))

    def test_all_answered_then_the_next_starts_at_one_again(self):
        self.ask(QA)
        self.af("answer", "Q1", "ok")
        self.assertEqual(self.decide(), [HEAD[self.lang], NONE[self.lang]])
        self.assertEqual(self.ask(QB), "1")
        self.assertTrue(self.decide()[1].startswith("**1.** " + QB), self.decide())

    def store(self):
        with open(self.repo.path(".git", "agent_ask.txt")) as fh:
            return fh.read().splitlines()

    def test_the_old_set_stays_in_history_under_its_own_set_id(self):
        self.ask(QA)
        self.af("answer", "1", "ok")
        self.env["AGENT_FAKE_NOW"] = "2026-12-16 11:30"
        self.assertEqual(self.ask(QB), "1")
        rows = self.store()
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[0].startswith("Q1 | answered | " + NOW + " | " + QA + " | rec ok | set 2026-12-16-1000"), rows)
        self.assertTrue(rows[1].endswith("| rec ok | set 2026-12-16-1130"), rows)

    def test_a_set_id_is_unique_even_in_the_same_minute(self):
        self.ask(QA)
        self.af("answer", "1", "ok")
        self.ask(QB)
        sets = [l.split(" | ")[5] for l in self.store()]
        self.assertEqual(len(set(sets)), 2, sets)

    def test_b_open_keeps_the_count_going(self):
        self.assertEqual(self.ask(QA), "1")
        self.assertEqual(self.ask(QB), "2")
        self.af("answer", "1", "ok")
        self.assertEqual(self.ask(QC), "3")

    def test_answer_acts_on_the_open_question_of_the_current_set_only(self):
        self.ask(QA)
        self.af("answer", "1", "old")
        self.ask(QB)                                   # Q1 again, in a new set
        self.af("answer", "1", "new")
        rows = self.store()
        self.assertIn("answer: old", rows[0])
        self.assertNotIn("answer: new", rows[0])
        self.assertIn("answer: new", rows[1])
        r = self.af("answer", "1", "again", ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("already answered", r.stderr)

    def test_the_via_field_stays_right_after_rec(self):
        self.ask(QA)
        line = self.store()[0]
        self.assertEqual(line.split(" | ")[:5], ["Q1", "open", NOW, QA, "rec ok"])

    def test_open_questions_print_in_ascending_number_order(self):
        # auto-update-stalled: decide lists by number even when the store file holds them out of order
        for q in (QA, QB, QC):
            self.ask(q)
        path = self.repo.path(".git", "agent_ask.txt")
        lines = open(path).read().splitlines()
        open(path, "w").write("\n".join([lines[2], lines[0], lines[1]]) + "\n")
        out = self.decide()
        self.assertEqual([l.split(".")[0].strip("*") for l in out[1:] if l.startswith("**")], ["1", "2", "3"], out)

    def test_nothing_open(self):
        self.assertEqual(self.decide(), [HEAD[self.lang], NONE[self.lang]])

    def test_the_recommendation_is_printed(self):
        self.ask(QA, "ok")
        self.assertIn("ok", self.decide()[-1])

    def test_drop_closes_and_nothing_open_resets_to_one(self):
        self.ask(QA)
        self.af("drop", "1", "he said forget it")
        self.assertEqual(self.decide()[1], NONE[self.lang])
        self.assertEqual(self.ask(QB), "1")

    def test_answer_or_drop_of_a_closed_or_missing_question_is_refused(self):
        self.ask(QA)
        self.af("answer", "1", "ok")
        self.assertNotEqual(self.af("answer", "1", "again", ok=False).returncode, 0)
        self.assertNotEqual(self.af("drop", "9", "x", ok=False).returncode, 0)
        self.assertNotEqual(self.af("ask", QB, ok=False).returncode, 0, "ask needs --rec")

    def test_the_same_open_question_is_not_filed_twice(self):
        self.ask(QA)
        self.assertEqual(self.ask(QA), "1 (already open)")
        self.assertEqual(len([l for l in self.decide() if l.startswith("**")]), 1)


class TestAskLock(DecideCase):
    def test_parallel_asks_get_distinct_numbers_and_lose_no_line(self):
        script = self.repo.script_path("agent-file.sh")
        env = self.repo._env(dict(self.env))
        procs = [subprocess.Popen([script, "ask", "question %d" % i, "--rec", "ok"], cwd=self.repo.cwd, env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for i in range(8)]
        got = sorted(p.communicate()[0].strip() for p in procs)
        self.assertEqual(got, sorted(str(i) for i in range(1, 9)))
        self.assertEqual(len([l for l in self.decide() if l.startswith("**")]), 8)

    def test_questions_lists_the_open_asked_rows(self):
        self.ask(QA)
        self.ask(QB)
        self.af("answer", "1", "ok")
        out = self.af("questions").stdout
        self.assertIn("**2.** " + QB, out)
        self.assertNotIn(QA, out)
        self.assertNotIn("**2.**", self.af("questions", "--json").stdout)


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
        return real_transcript(path, recs)

    def stop(self, text, main=True, active=False, sid="s1", agent=False, message=False, claude_pid=None):
        env = dict(self.env)
        env.update({"CLAUDE_PID": MAIN_PID} if main else {"CLAUDE_PID": "999999", "AGENT_ROLE": "task-manager"})
        if claude_pid:
            env["AGENT_FAKE_CLAUDE_PID"] = str(claude_pid)      # the caller is this process (the registered CEO)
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

    def reply(self, *items, head=None, do="default"):
        # the you-need-to-do section comes first, the decide section last (rules/human.md H3)
        first = "%s\n%s\n\n" % (DO[self.lang], NONE[self.lang]) if do == "default" else do
        return "Done.\n\n%s%s\n%s\n" % (first, head or HEAD[self.lang], "\n".join(items))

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

    def test_a_reset_set_is_checked_by_its_own_numbers(self):
        self.ask(QA)
        self.af("answer", "1", "ok")
        self.ask(QB)                                   # Q1 of the new set
        self.assertEqual(self.stop(self.reply(*self.decide()[1:])), "")
        self.assertBlocked(self.stop(self.reply("2. " + QB)), "number 2")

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
        text = self.reply(items[0], "   1. look at the page", "   2. press ok", *items[1:])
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

    def test_a_non_main_session_with_a_reply_and_no_ceo_never_starts_python(self):
        shim = os.path.join(self.repo.base, "shim2")
        os.makedirs(shim)
        marker = os.path.join(self.repo.base, "python-ran2")
        with open(os.path.join(shim, "python3"), "w") as fh:
            fh.write("#!/bin/sh\ntouch '%s'\nexit 0\n" % marker)
        os.chmod(os.path.join(shim, "python3"), 0o755)
        env = dict(self.env, CLAUDE_PID="777777", PATH=shim + os.pathsep + os.environ["PATH"])
        payload = {"session_id": "s9", "cwd": self.repo.dir, "last_assistant_message": "## Result\nAll passed.\n"}
        r = self.repo.run("agent-decide-hook.sh", stdin=json.dumps(payload), env=env)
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
        env = dict(self.env, CLAUDE_PID=str(pid))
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

    def register_ceo(self, repo=None, session="ceo1"):
        home = self.repo.fake_home()
        self.repo.set_repo_conf("ceo_repos", self.repo.dir)      # this repo is in the CEO's scope (the CEO repo's conf)
        os.makedirs(os.path.join(home, ".auto-pipeline"), exist_ok=True)
        pid = os.getpid()
        lstart = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                                env=dict(os.environ, LC_ALL="C", LC_TIME="C")).stdout.strip()
        with open(os.path.join(home, ".auto-pipeline", "ceo.json"), "w") as fh:
            json.dump({"repo": repo or self.repo.dir, "session": session, "pid": pid, "pid_start": lstart}, fh)
        return pid

    def ceo_repo(self, conf=None):
        """A separate git repo that holds the CEO's agent_repo.conf (conf text; a folder = an unreadable conf)."""
        path = os.path.join(self.repo.base, "ceorepo")
        subprocess.run(["git", "init", "-q", path], check=True, capture_output=True)
        c = os.path.join(path, "agent_repo.conf")
        if conf == "unreadable":
            os.makedirs(c, exist_ok=True)
        elif conf is not None:
            with open(c, "w") as fh:
                fh.write(conf)
        return path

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
        self.assertEqual(out[1], "ASK VIA CEO: send to %s Manager (session ceo1; agent-ceo.sh show): [%s] Q1 %s (Recommended: ok)"
                         % (os.path.basename(self.repo.dir), os.path.basename(self.repo.dir), QA))
        self.assertIn("| via ceo1", open(self.repo.path(".git", "agent_ask.txt")).read())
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

    def test_the_name_is_the_main_worktree_folder_even_from_a_worktree_registry(self):
        self.as_repo()
        wt = os.path.join(self.repo.base, "ceo-wt")
        subprocess.run(["git", "-C", self.repo.dir, "worktree", "add", "-q", "-b", "ceo-b", wt], check=True,
                       capture_output=True)
        self.register_ceo(repo=wt)
        line = self.af("ask", QA, "--rec", "ok").stdout.splitlines()[1]
        self.assertTrue(line.startswith("ASK VIA CEO: send to %s Manager (session ceo1; agent-ceo.sh show): "
                                        % os.path.basename(self.repo.dir)), line)

    def test_a_question_filed_before_the_ceo_was_registered_is_resent_not_hidden(self):
        self.as_repo()
        self.ask(QA)                                   # no CEO yet
        self.register_ceo()
        out = self.decide()
        self.assertEqual(out[0], HEAD[self.lang])
        self.assertEqual(len(out), 2)
        self.assertTrue(out[1].startswith("ASK VIA CEO: send to "), out)
        self.assertIn("Q1 %s" % QA, out[1])
        self.assertEqual(self.decide(), [HEAD[self.lang], "(asked via CEO: Q1)"])   # now sent

    def test_a_question_sent_to_another_ceo_is_resent(self):
        self.as_repo()
        self.register_ceo(session="ceoA")
        self.ask(QA)
        self.assertEqual(self.decide(), [HEAD[self.lang], "(asked via CEO: Q1)"])
        self.register_ceo(session="ceoB")              # CEO A is gone, B is live
        out = self.decide()
        self.assertEqual(len(out), 2)
        self.assertIn("(session ceoB;", out[1])
        self.assertIn("| via ceoB", open(self.repo.path(".git", "agent_ask.txt")).read())

    def scoped(self, conf):
        self.as_repo()
        self.register_ceo(repo=self.ceo_repo(conf))
        return self.af("ask", QA, "--rec", "ok").stdout.splitlines()

    def test_a_listed_repo_with_a_live_ceo_forwards(self):
        out = self.scoped("ceo_repos=/nowhere/else,%s\n" % self.repo.dir)
        self.assertEqual(len(out), 2)
        self.assertTrue(out[1].startswith("ASK VIA CEO: send to ceorepo Manager (session ceo1;"), out)

    def test_an_unlisted_repo_with_a_live_ceo_asks_the_human(self):
        self.assertEqual(self.scoped("ceo_repos=/nowhere/else\n"), ["1"])
        self.assertIn(QA, "\n".join(self.decide()))
        self.assertNotIn("asked via CEO", "\n".join(self.decide()))

    def test_a_worktree_of_a_listed_repo_counts_as_that_repo(self):
        wt = os.path.join(self.repo.base, "listed-wt")
        subprocess.run(["git", "-C", self.repo.dir, "worktree", "add", "-q", "-b", "lst-b", wt], check=True,
                       capture_output=True)
        out = self.scoped("ceo_repos=%s\n" % wt)          # the list names a worktree of this repo
        self.assertEqual(len(out), 2, out)
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
        import agent_decide
        old = os.environ.get("AGENT_ASK_ROOT")
        os.environ["AGENT_ASK_ROOT"] = wt                   # and the caller side: it runs from the worktree
        try:
            conf = os.path.join(self.repo.base, "ceorepo", "agent_repo.conf")
            with open(conf, "w") as fh:
                fh.write("ceo_repos=%s\n" % self.repo.dir)
            self.assertTrue(agent_decide.in_scope({"repo": os.path.join(self.repo.base, "ceorepo")}))
        finally:
            if old is None:
                os.environ.pop("AGENT_ASK_ROOT", None)
            else:
                os.environ["AGENT_ASK_ROOT"] = old

    def test_an_unset_or_empty_ceo_repos_routes_nothing(self):
        self.assertEqual(self.scoped(None), ["1"])
        self.assertEqual(len(self.scoped("ceo_repos=\n")), 1)      # same question, still open: no forward line

    def test_a_question_starting_with_via_keeps_its_text_and_rec(self):
        self.as_repo()
        self.register_ceo()
        q = "via DHL or FedEx for the parcel?"
        out = self.af("ask", q, "--rec", "DHL").stdout.splitlines()
        self.assertEqual(out[0], "1")
        self.assertIn("Q1 %s (Recommended: DHL)" % q, out[1])
        self.assertIn("| %s | rec DHL | via ceo1" % q, open(self.repo.path(".git", "agent_ask.txt")).read())
        self.assertEqual(self.decide(), [HEAD[self.lang], "(asked via CEO: Q1)"])

    def test_an_unreadable_conf_asks_the_human(self):
        self.assertEqual(self.scoped("unreadable"), ["1"])

    def test_no_ceo_is_today_s_behaviour(self):
        self.as_repo()
        self.assertEqual(self.af("ask", QA, "--rec", "ok").stdout.strip(), "1")
        self.assertEqual([l.rstrip() for l in self.decide()],
                         [HEAD[self.lang], "**1.** " + QA, "建议：ok" if self.lang == "zh" else "Recommendation: ok"])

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


    def two_sent(self):
        self.register_ceo()
        self.as_repo()
        self.ask(QA)
        self.ask(QB)
        return self.reply("(asked via CEO: Q1, Q2)")

    def test_the_form_for_an_unlisted_repo_is_blocked(self):
        text = self.two_sent()
        self.register_ceo(repo=self.ceo_repo("ceo_repos=/nowhere/else\n"))
        self.assertBlocked(self.stop(text), "open question 1 is missing")

    def test_the_form_with_no_ceo_is_blocked(self):
        text = self.two_sent()
        os.remove(os.path.join(self.repo.fake_home(), ".auto-pipeline", "ceo.json"))
        self.assertBlocked(self.stop(text), "open question 1 is missing")

    def test_the_form_with_a_dead_ceo_is_blocked(self):
        text = self.two_sent()
        path = os.path.join(self.repo.fake_home(), ".auto-pipeline", "ceo.json")
        data = json.load(open(path))
        data["pid_start"] = "Mon Jan  1 00:00:00 2001"
        json.dump(data, open(path, "w"))
        self.assertBlocked(self.stop(text), "open question 1 is missing")

    def test_the_form_in_the_ceo_s_own_session_is_blocked(self):
        text = self.two_sent()
        self.assertBlocked(self.stop(text, sid="ceo1", claude_pid=os.getpid()), "open question 1 is missing")

    def test_the_form_for_a_question_sent_to_another_ceo_is_blocked(self):
        text = self.two_sent()
        self.register_ceo(session="ceoB")
        self.assertBlocked(self.stop(text), "open question 1 is missing")


class TestViaCeoHookZh(TestViaCeoHook):
    lang = "zh"


class TestDecideViaCeoHook(ViaCeoMixin, HookCase):
    """decide-via-ceo-hook: with a live CEO an owner question shown in the window must have been sent to the CEO."""

    def unsent(self):
        self.ask(QA)
        self.ask(QB)
        self.register_ceo()
        self.as_repo()
        return self.reply("1. %s" % QA, "2. %s" % QB)

    def test_an_item_not_sent_to_the_live_ceo_is_blocked_once(self):
        text = self.unsent()
        out = self.stop(text)
        self.assertBlocked(out, "item 1 was not sent to the CEO", "agent-file.sh ask", "SendMessage",
                           "ASK VIA CEO", "(asked via CEO: Qn)")
        self.assertEqual(self.stop(text), "")

    def test_an_item_sent_to_the_ceo_passes(self):
        self.register_ceo()
        self.as_repo()
        self.ask(QA)
        self.ask(QB)
        self.assertEqual(self.stop(self.reply("1. %s" % QA, "2. %s" % QB)), "")
        self.assertEqual(self.stop(self.reply("(asked via CEO: Q1, Q2)")), "")

    def test_no_ceo_is_as_before(self):
        self.ask(QA)
        self.as_repo()
        self.assertEqual(self.stop(self.reply("1. %s" % QA)), "")

    def test_a_dead_ceo_is_as_before(self):
        text = self.unsent()
        path = os.path.join(self.repo.fake_home(), ".auto-pipeline", "ceo.json")
        data = json.load(open(path))
        data["pid_start"] = "Mon Jan  1 00:00:00 2001"
        json.dump(data, open(path, "w"))
        self.assertEqual(self.stop(text), "")

    def test_the_ceo_s_own_session_passes(self):
        text = self.unsent()
        self.assertEqual(self.stop(text, sid="ceo1", claude_pid=os.getpid()), "")

    def test_a_none_section_adds_nothing(self):
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
        import agent_decide
        text = self.reply(NONE[self.lang])
        self.assertEqual(agent_decide.ceo_route([], text, "ceo1"), [])
        self.assertEqual(agent_decide.ceo_route([], "x\n" + self.reply("1. %s" % QA), None), [])

    def test_an_item_matching_an_answered_question_is_flagged(self):
        self.ask(QA)
        self.af("answer", "1", "yes merge")
        self.register_ceo()
        self.as_repo()
        self.ask(QB)
        self.assertBlocked(self.stop(self.reply("1. %s" % QB, "2. %s?" % QA.upper())), "already answered: yes merge")

    def test_a_claude_md_edit_item_goes_to_the_ceo_as_ceo_edit(self):
        t = {"zh": "把 dogfood 规则添加到 CLAUDE.md", "en": "add the dogfood rule to CLAUDE.md"}[self.lang]
        self.ask(t)
        self.register_ceo()
        self.as_repo()
        self.assertBlocked(self.stop(self.reply("1. %s" % t)), "send it to the CEO as CEO-EDIT")

    def test_a_sent_item_that_only_names_settings_json_passes(self):
        self.register_ceo()
        self.as_repo()
        t = {"zh": "合并 PR #12 (修复 settings.json 解析)?", "en": "Merge PR #12 (fixes settings.json parsing)?"}[self.lang]
        self.ask(t)
        self.assertEqual(self.stop(self.reply("1. %s" % t)), "")

    def test_an_unsent_item_that_only_names_claude_md_gets_the_not_sent_reason(self):
        t = {"zh": "合并 PR #13 (CLAUDE.md 排版修复)?", "en": "Merge PR #13 (CLAUDE.md typo fix)?"}[self.lang]
        self.ask(t)
        self.register_ceo()
        self.as_repo()
        out = self.stop(self.reply("1. %s" % t))
        self.assertBlocked(out, "item 1 was not sent to the CEO")
        self.assertNotIn("CEO-EDIT", out)

    def test_a_short_answered_question_never_matches(self):
        self.ask("ok?")
        self.af("answer", "1", "yes")
        self.ask(QB)
        self.register_ceo()
        self.as_repo()
        out = self.stop(self.reply("1. %s is ok? fine" % QB))
        self.assertBlocked(out, "item 1 was not sent to the CEO")
        self.assertNotIn("already answered", out)

    def test_an_unsent_item_in_a_repo_outside_the_ceo_scope_passes(self):
        text = self.unsent()
        self.register_ceo(repo=self.ceo_repo("ceo_repos=/nowhere/else\n"))
        self.assertEqual(self.stop(text), "")

    def test_a_settings_edit_item_with_no_ceo_is_unchanged(self):
        self.ask("Allow Bash in settings.json")
        self.as_repo()
        self.assertEqual(self.stop(self.reply("1. Allow Bash in settings.json")), "")


    def test_an_empty_store_with_a_live_ceo_still_checks_the_window_item(self):
        self.register_ceo()
        self.as_repo()
        rec = {"zh": "建议", "en": "recommended"}[self.lang]
        text = self.reply("1. X? (%s: ok)" % rec)
        self.assertBlocked(self.stop(text), "item 1 was not sent to the CEO", "agent-file.sh ask")
        self.assertEqual(self.stop(text), "")

    def test_an_empty_store_with_no_ceo_passes(self):
        self.as_repo()
        self.assertEqual(self.stop(self.reply("1. X? (recommended: ok)")), "")


class TestDecideViaCeoHookZh(TestDecideViaCeoHook):
    lang = "zh"


class TestDecideFormat(HookCase):
    """decide-format (owner 2026-12-17): the question on its own line, each option on its own indented line, the
    recommendation with its reason as the last line, numbers Markdown cannot renumber."""
    OPTS = ("A. Merge now", "B. Wait for review")

    def ask_opts(self, q=QA, rec="A", why="the tests pass"):
        r = self.af("ask", q, "--opt", self.OPTS[0], "--opt", self.OPTS[1], "--rec", rec, "--why", why)
        return r.stdout.strip()

    def rec_line(self, choice="A", why="the tests pass"):
        if self.lang == "zh":
            return "建议：%s，因为 %s" % (choice, why)
        return "Recommendation: %s, because %s" % (choice, why)

    def test_options_are_indented_and_the_recommendation_is_last(self):
        self.ask_opts()
        out = [l.rstrip() for l in self.decide()]
        self.assertEqual(out, [HEAD[self.lang], "**1.** " + QA, "   " + self.OPTS[0], "   " + self.OPTS[1], self.rec_line()])

    def test_an_option_without_a_letter_gets_one(self):
        self.af("ask", QA, "--opt", "Merge now", "--opt", "Wait", "--rec", "A", "--why", "ok")
        out = [l.rstrip() for l in self.decide()]
        self.assertEqual(out[2:4], ["   A. Merge now", "   B. Wait"])

    def test_the_recommendation_has_a_hard_break_before_the_next_question(self):
        self.ask_opts()
        self.ask_opts(QB)
        out = self.decide()
        self.assertEqual(out[4], self.rec_line() + "  ")     # question 1's recommendation: two-space hard break
        self.assertEqual(out[5][:6], "**2.**")
        self.assertNotIn("", out)                            # no blank line: it would end an owner_order item span
        self.assertEqual(out[-1], self.rec_line())           # the last line needs none

    def test_the_hard_break_keeps_the_owner_order_item_spans(self):
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
        import agent_owner_order
        self.ask_opts()
        self.ask_opts(QB)
        _lines, items, _owners = agent_owner_order.message_layout("\n".join(self.decide()[1:]))
        self.assertEqual([int(n) for n, _t in items], [1, 2])

    def test_a_numbered_option_never_makes_a_second_item_one(self):
        self.af("ask", QA, "--opt", "1. Merge", "--opt", "2) Wait", "--rec", "A", "--why", "ok")
        out = [l.rstrip() for l in self.decide()]
        self.assertEqual(out[2:4], ["   A. Merge", "   B. Wait"])

    def test_i_think_and_a_full_rewrite_are_no_labels(self):
        self.af("ask", QA, "--opt", "I think we merge", "--opt", "a full rewrite", "--rec", "A", "--why", "ok")
        out = [l.rstrip() for l in self.decide()]
        self.assertEqual(out[2:4], ["   A. I think we merge", "   B. a full rewrite"])

    def test_a_real_label_is_kept(self):
        self.af("ask", QA, "--opt", "A) Merge", "--opt", "B: Wait", "--rec", "A", "--why", "ok")
        out = [l.rstrip() for l in self.decide()]
        self.assertEqual(out[2:4], ["   A) Merge", "   B: Wait"])

    def test_no_options_keeps_the_short_form_with_the_recommendation_last(self):
        self.af("ask", QA, "--rec", "ok", "--why", "it is safe")
        out = [l.rstrip() for l in self.decide()]
        self.assertEqual(out, [HEAD[self.lang], "**1.** " + QA, self.rec_line("ok", "it is safe")])

    def test_the_old_single_text_form_still_works(self):
        self.assertEqual(self.ask(QA, "ok"), "1")
        out = [l.rstrip() for l in self.decide()]
        self.assertEqual(out, [HEAD[self.lang], "**1.** " + QA, "建议：ok" if self.lang == "zh" else "Recommendation: ok"])
        self.assertEqual(self.store_line()[:5], ["Q1", "open", NOW, QA, "rec ok"])

    def store_line(self):
        with open(self.repo.path(".git", "agent_ask.txt")) as fh:
            return fh.read().splitlines()[0].split(" | ")

    def test_a_gap_prints_bold_numbers_so_markdown_cannot_renumber(self):
        for i in range(1, 8):
            self.ask("Question number %d to the owner" % i)
        for n in ("4", "5", "6"):
            self.af("answer", n, "ok")
        for n in ("1", "2", "3"):
            self.af("answer", n, "ok")
        out = self.decide()
        self.assertEqual(out[1][:6], "**7.**")
        self.assertEqual(self.stop(self.reply(*out[1:])), "")

    def test_the_stop_hook_accepts_the_new_shape(self):
        self.ask_opts()
        self.ask_opts(QB)
        self.assertEqual(self.stop(self.reply(*self.decide()[1:])), "")

    def test_the_stop_hook_still_flags_a_missing_question_in_the_new_shape(self):
        self.ask_opts()
        self.ask_opts(QB)
        out = self.decide()
        self.assertBlocked(self.stop(self.reply(*out[1:5])), "open question 2 is missing")

    def test_the_forward_line_to_the_ceo_carries_options_and_reason(self):
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
        import agent_decide
        line = agent_decide.fwd_line({"session": "c1", "repo": self.repo.dir}, 3, "Q?", "A", "it is safe", ["A. x", "B. y"])
        self.assertIn("Q3 Q? Options: A. x; B. y (Recommended: A, because it is safe)", line)


class TestDecideFormatZh(TestDecideFormat):
    lang = "zh"


if __name__ == "__main__":
    unittest.main()


class AskLanguage(HookCase):
    """decide-lang (owner 2026-12-18): ask files the question and --rec in the Language setting."""
    lang = "zh"

    def setUp(self):
        super().setUp()
        self.env = {"AGENT_FAKE_NOW": NOW}      # the check is on

    def test_zh_and_english_only_is_refused(self):
        r = self.af("ask", QA, "--rec", "ok", ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("write the question in Chinese", r.stderr)
        self.assertEqual(self.decide(), [HEAD["zh"], NONE["zh"]])

    def test_zh_tw_is_treated_as_zh(self):
        self.repo.set_conf("language", "zh-tw")
        r = self.af("ask", QA, "--rec", "ok", ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("Chinese (中文)", r.stderr)
        self.assertEqual(self.af("ask", "合併 PR 12 到 main?", "--rec", "同意", ok=False).returncode, 0)

    def test_ja_and_english_is_refused_and_names_japanese(self):
        self.repo.set_conf("language", "ja")
        r = self.af("ask", QA, "--rec", "ok", ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("write the question in Japanese (日本語); code, paths and identifiers stay English", r.stderr)

    def test_ja_and_japanese_is_filed(self):
        self.repo.set_conf("language", "ja")
        r = self.af("ask", "PR 12 を main にマージしますか?", "--rec", "はい", ok=False)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_ko_hangul_is_filed_and_english_refused(self):
        self.repo.set_conf("language", "ko")
        self.assertEqual(self.af("ask", "PR 12 를 main 에 병합할까요?", "--rec", "예", ok=False).returncode, 0)
        r = self.af("ask", QB, "--rec", "ok", ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("Korean (한국어)", r.stderr)

    def test_ru_and_latin_is_refused(self):
        self.repo.set_conf("language", "ru")
        r = self.af("ask", QA, "--rec", "ok", ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("Russian (Русский)", r.stderr)

    def test_a_latin_script_language_is_never_checked(self):
        self.repo.set_conf("language", "ms")
        self.assertEqual(self.af("ask", QA, "--rec", "ok", ok=False).returncode, 0)

    def test_an_exported_ask_lang_does_not_lift_the_setting(self):
        self.env = {"AGENT_FAKE_NOW": NOW, "AGENT_ASK_LANG": "en"}
        self.repo.set_conf("language", "zh")
        r = self.af("ask", QA, "--rec", "ok", ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("write the question in Chinese", r.stderr)

    def test_every_script_in_the_table_checks_its_own_range(self):
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
        import agent_decide
        want = "be mk kk ky mn tg ps ckb sd ug sa mai bn as pa gu or ta te kn ml si my km lo ka hy am".split()
        self.assertEqual([c for c in want if c not in agent_decide.SCRIPT], [])
        for code, (rx, name, native) in agent_decide.SCRIPT.items():
            first = next(chr(c) for c in range(0x80, 0x30000) if rx.match(chr(c)))
            agent_decide.in_language(code, first + " ok", first)                      # in its script: filed
            with self.assertRaises(agent_decide.Refuse, msg=code) as cm:
                agent_decide.in_language(code, QA, QA)
            self.assertIn("write the question in %s (%s)" % (name, native), str(cm.exception))

    def test_a_latn_code_and_a_latin_language_are_never_checked(self):
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
        import agent_decide
        for code in ("sr-Latn", "sr_latn", "zh-Latn", "ru-LATN", "ms", "en", "id", "vi", "fr", ""):
            agent_decide.in_language(code, QA, QA)
        with self.assertRaises(agent_decide.Refuse):
            agent_decide.in_language("ZH_tw", QA, QA)                                 # case and _ do not hide it

    def test_the_escape_env_without_the_test_seam_does_not_open_the_rule(self):
        self.env = {"AGENT_FAKE_NOW": NOW, "AGENT_ASK_LANG_OFF": "1", "AGENT_TESTING": ""}
        r = self.af("ask", QA, "--rec", "ok", ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("write the question in Chinese", r.stderr)

    def test_zh_and_an_english_rec_is_refused(self):
        r = self.af("ask", "合并 PR 12 到 main?", "--rec", "ok", ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("--rec", r.stderr)

    def test_zh_and_chinese_is_filed_and_decide_prints_it_in_chinese(self):
        q = "合并 PR 12 (stock lock page) 到 main?"
        self.assertEqual(self.af("ask", q, "--rec", "同意").stdout.strip(), "1")
        self.assertEqual(self.decide(), [HEAD["zh"], "**1.** " + q + "  ", "建议：同意"])

    def test_en_and_english_is_filed_as_before(self):
        self.repo.set_conf("language", "en")
        self.assertEqual(self.af("ask", QA, "--rec", "ok").stdout.strip(), "1")
        self.assertEqual(self.decide(), [HEAD["en"], "**1.** " + QA + "  ", "Recommendation: ok"])

    def test_the_stop_hook_passes_the_chinese_section_and_a_hand_translated_one(self):
        q = "合并 PR 12 到 main?"
        self.af("ask", q, "--rec", "同意")
        out = self.decide()
        self.assertEqual(self.stop("Done.\n\n%s\n无\n\n%s\n" % (DO["zh"], "\n".join(out))), "")
        hand = [out[0], "**1.** 要不要把 PR 12 合并到 main?", "建议：同意"]
        self.assertEqual(self.stop("Done.\n\n%s\n无\n\n%s\n" % (DO["zh"], "\n".join(hand))), "")
