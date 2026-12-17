"""ceo-question-store (owner Q1 = B, relayed by the CEO 2026-12-17): the repo's own question store stays the one source;
the live CEO's `agent-file.sh decide` lists every ceo_repos repo's open owner questions too, `ceo answer` files the owner's
verified words back and wakes the repo's manager, and nothing is lost.

EXAMPLES (one per rule), each with temp HOME and temp repos, never the real CEO registry:
- two repos with open questions -> the CEO decide lists both, tagged [repo], with a stable id, evidence and pointer
- ceo answer with verified words -> filed in the repo, plus a CEO ANSWER wake line in its agent_state.txt
- the manager is closed -> the answer waits; the next start prints "ANSWERED while you were away: Qn ..." once
- unverified words -> refused, nothing written
- an answer to a stale id (closed, or asked again) -> refused with one line
- no CEO -> nothing changes (decide is the repo's own list; no shown file)
(the UNSHOWN watch event: tests/test_ceo_watch.py, class Unshown)
"""

import datetime
import json
import os
import re
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import ScriptCase, real_transcript  # noqa: E402
from test_ceo_subagent import CeoSubagentCase, CEO_SID  # noqa: E402

NOW = "2026-12-17 10:05"
STAMP = "202612171005"
WORDS = "Use the blue option for the login page please"
OWN_Q = "Which release train for the CEO repo"


def utc_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class StoreCase(ScriptCase):
    script = "agent-file.sh"

    def setUp(self):
        super().setUp()
        self.home = self.repo.fake_home()      # never the machine's real CEO registry
        self.repo.set_conf("language", "en")
        self.env = {"AGENT_FAKE_NOW": NOW, "CLAUDE_PID": "777777"}
        self.alpha = self.other("alpha")
        self.beta = self.other("beta")
        self.repo.set_repo_conf("ceo_repos", ",".join([self.alpha, self.beta]))

    def other(self, name):
        path = self.repo.make_project(name)
        self.repo.git_init(path)
        for name in ("agent_todo.txt", "agent_completed.txt", "agent_ideas.txt", "agent_worktree.txt"):
            open(os.path.join(path, name), "a").close()         # a set-up repo, so its start runs
        return os.path.realpath(path)

    def register_ceo(self, session="ceo1"):
        os.makedirs(os.path.join(self.home, ".auto-pipeline"), exist_ok=True)
        pid = os.getpid()
        lstart = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                                env=dict(os.environ, LC_ALL="C", LC_TIME="C")).stdout.strip()
        with open(os.path.join(self.home, ".auto-pipeline", "ceo.json"), "w") as fh:
            json.dump({"repo": self.repo.dir, "session": session, "pid": pid, "pid_start": lstart}, fh)
        return pid

    def as_ceo(self):
        self.env = dict(self.env, CLAUDE_PID=str(self.register_ceo()))

    def run_in(self, path, *args, env=None):
        return self.repo.run("agent-file.sh", *args, cwd=path, env=dict(self.env, **(env or {})))

    def ask_in(self, path, text, *extra):
        r = self.run_in(path, "ask", text, "--rec", "A", *extra, env={"CLAUDE_PID": "777777"})
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip().splitlines()[0]

    def ceo(self, *args):
        return self.repo.run("agent-file.sh", "ceo", *args, env=self.env)

    def decide(self):
        r = self.repo.run("agent-file.sh", "decide", env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.splitlines()

    def owner_said(self, words):
        """The owner's typed prompt in the CEO session's transcript (what `verify --repo <CEO cwd>` reads)."""
        folder = re.sub(r"[^A-Za-z0-9]", "-", self.repo.dir)
        d = os.path.join(self.home, ".claude", "projects", folder)
        os.makedirs(d, exist_ok=True)
        rec = {"parentUuid": None, "isSidechain": False, "type": "user", "uuid": "u-1", "timestamp": utc_iso(),
               "userType": "external", "sessionId": "s1", "version": "2.1.331",
               "message": {"role": "user", "content": words}, "origin": {"kind": "human"},
               "promptSource": "typed", "turnOrigin": "human"}
        real_transcript(os.path.join(d, "s1.jsonl"), [rec], mode="a")

    def mark_shown(self, *ids):
        os.makedirs(os.path.join(self.home, ".auto-pipeline"), exist_ok=True)
        with open(os.path.join(self.home, ".auto-pipeline", "ceo_shown.json"), "w") as fh:
            json.dump(dict((i, 1) for i in ids), fh)

    def store(self, path):
        with open(os.path.join(path, ".git", "agent_ask.txt")) as fh:
            return fh.read()

    def state(self, path):
        try:
            with open(os.path.join(path, "agent_state.txt")) as fh:
                return fh.read()
        except OSError:
            return ""


class TestDecideListsEveryRepo(StoreCase):
    def test_two_repos_with_open_questions_are_listed_tagged(self):
        self.ask_in(self.alpha, "Keep the old API for v1 clients", "--opt", "A. keep it", "--opt", "B. drop it",
                    "--why", "clients still use it", "--ev", "bin/api.py@abc1234")
        self.ask_in(self.beta, "Rename the export column")
        self.as_ceo()
        self.assertEqual(self.ask_in_ceo(OWN_Q), "1")
        out = self.decide()
        text = "\n".join(out)
        self.assertEqual(out[0], "## To decide")
        self.assertTrue(out[1].startswith("**1.** " + OWN_Q), out)          # the CEO's own question first
        self.assertIn("**[alpha] 1.** Keep the old API for v1 clients", text)
        self.assertIn("**[beta] 1.** Rename the export column", text)
        self.assertIn("id: alpha:1@%s" % STAMP, text)
        self.assertIn("id: beta:1@%s" % STAMP, text)
        self.assertIn("evidence: bin/api.py@abc1234", text)                   # an evidence the CEO can show
        self.assertIn("evidence: none given; see the store | store: %s/.git/agent_ask.txt Q1" % self.beta, text)   # else a pointer
        i = out.index("**[alpha] 1.** Keep the old API for v1 clients  ")
        self.assertEqual(out[i + 2:i + 4], ["   A. keep it  ", "   B. drop it  "])   # options on indented lines
        self.assertEqual(out[i + 4], "Recommendation: A, because clients still use it  ")   # recommendation last
        # printing is not showing: only a CEO reply that carries the `[repo] n.` items records them (TestShownMeansShown)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".auto-pipeline", "ceo_shown.json")))

    def ask_in_ceo(self, text):
        r = self.repo.run("agent-file.sh", "ask", text, "--rec", "A", env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip().splitlines()[0]

    def test_ceo_questions_read_side_holds_the_ask_rows(self):
        self.ask_in(self.alpha, "Keep the old API for v1 clients", "--ev", "bin/api.py@abc1234")
        data = json.loads(self.ceo("questions", "--json").stdout)
        mine = [q for q in data["questions"] if q.get("kind") == "ask"]
        self.assertEqual([q["id"] for q in mine], ["alpha:1@" + STAMP])
        self.assertEqual(mine[0]["evidence"], "bin/api.py@abc1234")

    def test_no_ceo_nothing_changes(self):
        self.ask_in(self.alpha, "Keep the old API for v1 clients")
        r = self.run_in(self.alpha, "decide")
        self.assertEqual(r.stdout.splitlines()[:2], ["## To decide", "**1.** Keep the old API for v1 clients  "])
        self.assertNotIn("[alpha]", r.stdout)
        self.assertEqual(self.decide(), ["## To decide", "none"])             # the CEO repo's own list stays empty
        self.assertFalse(os.path.exists(os.path.join(self.home, ".auto-pipeline", "ceo_shown.json")))

    def test_a_repo_session_with_a_live_ceo_never_gets_the_other_repos(self):
        self.ask_in(self.beta, "Rename the export column")
        self.register_ceo()                                # the CEO is live, the caller (pid 777777) is not it
        out = "\n".join(self.decide())
        self.assertNotIn("Rename the export column", out)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".auto-pipeline", "ceo_shown.json")))


class TestCeoAnswer(StoreCase):
    def setUp(self):
        super().setUp()
        self.ask_in(self.alpha, "Keep the old API for v1 clients", "--opt", "A. keep it", "--opt", "B. drop it")
        self.as_ceo()
        self.qid = "alpha:1@" + STAMP

    def answer(self, ref=None, words=WORDS, repo="alpha"):
        return self.ceo("answer", repo, ref or self.qid, words)

    def test_verified_words_are_filed_and_wake_the_repo(self):
        self.owner_said(WORDS)
        r = self.answer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ANSWER FILED: alpha Q1 (%s)" % self.qid, r.stdout)
        row = [l for l in self.store(self.alpha).splitlines() if l.startswith("Q1 | ")][0]
        self.assertIn("| answered |", row)
        self.assertIn("| answer (via CEO): " + WORDS, row)
        wake = [l for l in self.state(self.alpha).splitlines() if l.startswith("CEO ANSWER ")]
        self.assertEqual(len(wake), 1, self.state(self.alpha))
        self.assertIn(self.qid, wake[0])
        self.assertIn(WORDS, wake[0])
        self.assertIn("manager closed", r.stdout)                              # no lock: the answer waits in the store
        self.assertEqual(self.decide()[1:], ["none"])                          # the question is closed, not listed again

    def test_the_bare_number_works_only_for_a_question_that_was_shown(self):
        self.owner_said(WORDS)
        r = self.answer(ref="1")                                  # never carried by a CEO reply: refused
        self.assertEqual(r.returncode, 1)
        self.assertIn("never shown to the owner", r.stderr)
        self.assertIn(self.qid, r.stderr)                          # the refusal names the id to use
        self.assertNotIn("answered", self.store(self.alpha))
        self.mark_shown(self.qid)
        self.assertEqual(self.answer(ref="1").returncode, 0)


    def test_unverified_words_are_refused_and_nothing_is_written(self):
        before = self.store(self.alpha)
        r = self.answer(words="Go with option A because it is cheaper")     # the owner never typed this
        self.assertEqual(r.returncode, 1)
        self.assertIn("not the owner's words", r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
        self.assertEqual(self.store(self.alpha), before)
        self.assertEqual(self.state(self.alpha), "")

    def test_words_typed_by_an_agent_message_are_refused(self):
        # the same words only as an assistant text in the CEO transcript: not his
        folder = re.sub(r"[^A-Za-z0-9]", "-", self.repo.dir)
        d = os.path.join(self.home, ".claude", "projects", folder)
        os.makedirs(d, exist_ok=True)
        rec = {"parentUuid": None, "isSidechain": False, "type": "assistant", "uuid": "a-1", "timestamp": utc_iso(),
               "sessionId": "s1", "message": {"role": "assistant", "content": [{"type": "text", "text": WORDS}]}}
        peer = {"parentUuid": None, "isSidechain": False, "type": "user", "uuid": "u-2", "timestamp": utc_iso(),
                "userType": "external", "sessionId": "s1", "version": "2.1.331",
                "message": {"role": "user", "content": WORDS}, "origin": {"kind": "peer"}, "promptSource": "sdk"}
        real_transcript(os.path.join(d, "s1.jsonl"), [rec, peer])               # a user-type record that another agent sent
        self.assertEqual(self.answer().returncode, 1)
        self.assertNotIn("answered", self.store(self.alpha))
        self.assertEqual(self.state(self.alpha), "")                            # no wake line either

    def test_a_stale_id_is_refused(self):
        self.owner_said(WORDS)
        self.run_in(self.alpha, "answer", "1", "ok go", env={"CLAUDE_PID": "777777"})      # closed in the repo meanwhile
        r = self.answer()
        self.assertEqual(r.returncode, 1)
        self.assertIn("already answered", r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
        # asked again: a new question under the same number, another created stamp
        self.run_in(self.alpha, "ask", "Keep the old API for v2 clients", "--rec", "A",
                    env={"CLAUDE_PID": "777777", "AGENT_FAKE_NOW": "2026-12-17 11:30"})
        r = self.answer()
        self.assertEqual(r.returncode, 1)
        self.assertIn("asked again or changed", r.stderr)
        self.assertNotIn("answer (via CEO)", self.store(self.alpha))
        self.assertEqual(self.state(self.alpha), "")
        self.assertEqual(self.answer(ref="alpha:1@202612171130").returncode, 0)          # the fresh id works

    def test_a_question_asked_again_in_the_same_minute_gets_another_id(self):
        self.owner_said(WORDS)
        self.run_in(self.alpha, "answer", "1", "ok go", env={"CLAUDE_PID": "777777"})
        self.ask_in(self.alpha, "Keep the old API for v1 clients")           # same text, same minute, a new set
        ids = [q["id"] for q in json.loads(self.ceo("questions", "--json").stdout)["questions"] if q.get("kind") == "ask"]
        self.assertEqual(len(ids), 1, ids)
        self.assertNotEqual(ids[0], self.qid)
        self.assertEqual(ids[0], "alpha:1@%s-2" % STAMP)
        r = self.answer()                                                     # the old id: refused, nothing filed
        self.assertEqual(r.returncode, 1)
        self.assertIn("asked again or changed", r.stderr)
        self.assertEqual(self.answer(ref=ids[0]).returncode, 0)

    def test_the_alive_manager_gets_a_required_pointer(self):
        self.owner_said(WORDS)
        with open(os.path.join(self.alpha, ".git", "agent_main.lock"), "w") as fh:
            fh.write("%d 2026-12-17 09:00 - -\n" % os.getpid())              # a live pid: the manager is alive
        r = self.answer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('SEND NOW: SendMessage to "alpha Manager": CEO answered Q1 (%s): read agent-file.sh questions' % self.qid,
                      r.stdout)
        self.assertNotIn("its watch / next turn sees", r.stdout)
        self.assertNotIn("manager closed", r.stdout)
        self.assertIn("| answer (via CEO): " + WORDS, self.store(self.alpha))     # filed either way: no dependence on the message
        # the woken manager runs the named command and sees the words (the row is closed, so only told() can show it) once
        mgr = {"CLAUDE_PID": str(os.getpid())}                                  # the lock holder: the main manager
        q = self.run_in(self.alpha, "questions", env=mgr)
        self.assertEqual(q.returncode, 0, q.stderr)
        self.assertIn("ANSWERED while you were away: Q1", q.stdout)
        self.assertIn(WORDS, q.stdout)
        self.assertNotIn("ANSWERED while you were away", self.run_in(self.alpha, "questions", env=mgr).stdout)
        start = self.repo.run("agent-start.sh", cwd=self.alpha, env=dict(self.env, CLAUDE_PID=str(os.getpid())),
                              stdin=json.dumps({"cwd": self.alpha, "source": "startup"}))
        self.assertNotIn("ANSWERED while you were away", start.stdout)

    def test_a_bare_number_is_pinned_to_the_row_that_was_checked(self):
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
        import agent_decide
        store = os.path.join(self.alpha, ".git", "agent_ask.txt")
        old = agent_decide.row_stamp(agent_decide.open_rows(store)[0])
        self.run_in(self.alpha, "answer", "1", "ok go", env={"CLAUDE_PID": "777777"})      # a new set starts during verify
        self.run_in(self.alpha, "ask", "Keep the old API for v2 clients", "--rec", "A", env={"CLAUDE_PID": "777777"})
        with self.assertRaises(agent_decide.Refuse):
            agent_decide.answer_ceo(store, NOW, 1, old, WORDS)
        self.assertNotIn("answer (via CEO)", open(store).read())

    def test_only_the_live_ceo_files_an_answer(self):
        self.owner_said(WORDS)
        self.env = dict(self.env, CLAUDE_PID="777777")
        r = self.answer()
        self.assertEqual(r.returncode, 1)
        self.assertIn("only the live registered CEO", r.stderr)
        self.assertNotIn("answered", self.store(self.alpha))

    def test_an_unknown_repo_is_refused(self):
        self.owner_said(WORDS)
        r = self.answer(repo="gamma", ref="1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("no repo gamma", r.stderr)


class TestShownMeansShown(StoreCase):
    """A question is shown only when a CEO reply carries its `[repo] n.` item (the CEO Stop hook), not when a command printed it."""

    def setUp(self):
        super().setUp()
        self.ask_in(self.alpha, "Keep the old API for v1 clients")
        self.as_ceo()
        self.qid = "alpha:1@" + STAMP

    def stop(self, reply):
        payload = {"session_id": "ceo1", "cwd": self.repo.dir, "last_assistant_message": reply}
        r = self.repo.run("agent-decide-hook.sh", stdin=json.dumps(payload), env=dict(self.env, CLAUDE_PID="777777"))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def shown(self):
        try:
            with open(os.path.join(self.home, ".auto-pipeline", "ceo_shown.json")) as fh:
                return json.load(fh)
        except OSError:
            return {}

    def test_a_reply_without_the_repo_item_is_blocked_and_shows_nothing(self):
        out = self.stop("## Result\nAll passed.\n")
        self.assertIn('"decision": "block"', out)
        self.assertIn("[alpha] 1", out)
        self.assertEqual(self.shown(), {})

    def test_a_reply_that_carries_the_item_passes_and_marks_it_shown(self):
        text = "## Result\nAll passed.\n\n## You need to do\nnone\n\n" + "\n".join(self.decide())
        self.assertEqual(self.stop(text), "")
        self.assertEqual(sorted(self.shown()), [self.qid])
        self.assertEqual(self.decide()[0], "## To decide")


class TestAnswerWaitsForTheNextStart(StoreCase):
    def start_alpha(self):
        r = self.repo.run("agent-start.sh", cwd=self.alpha,
                          env=dict(self.env, CLAUDE_PID=str(os.getpid())),
                          stdin=json.dumps({"cwd": self.alpha, "source": "startup"}))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_a_closed_manager_finds_the_answer_at_its_next_start_once(self):
        self.ask_in(self.alpha, "Keep the old API for v1 clients")
        self.ask_in(self.alpha, "Drop the legacy flag")
        self.as_ceo()
        self.owner_said(WORDS)
        r = self.ceo("answer", "alpha", "alpha:2@" + STAMP, WORDS)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("manager closed", r.stdout)
        out = self.start_alpha()
        lines = [l for l in out.splitlines() if l.startswith("ANSWERED while you were away:")]
        self.assertEqual(len(lines), 1, out)
        self.assertIn("Q2 Drop the legacy flag -> " + WORDS, lines[0])
        self.assertIn("ceo-seen", self.store(self.alpha))
        self.assertNotIn("ANSWERED while you were away", self.start_alpha())              # told once


class TestCeoQuestionStore2(StoreCase):
    def test_shown_ids_of_closed_questions_are_pruned(self):
        self.ask_in(self.alpha, "Keep the old API for v1 clients")
        self.as_ceo()
        self.mark_shown("alpha:1@" + STAMP, "alpha:9@200001010000")
        payload = {"session_id": "ceo1", "cwd": self.repo.dir, "last_assistant_message": "ok"}
        self.repo.run("agent-decide-hook.sh", stdin=json.dumps(payload), env=dict(self.env, CLAUDE_PID="777777"))
        with open(os.path.join(self.home, ".auto-pipeline", "ceo_shown.json")) as fh:
            self.assertEqual(sorted(json.load(fh)), ["alpha:1@" + STAMP])

    def answered_rows(self, n):
        for i in range(n):
            self.ask_in(self.alpha, "Question number %d for the owner" % (i + 1))
        self.as_ceo()
        for i in range(n):
            self.owner_said(WORDS)
            r = self.ceo("answer", "alpha", "alpha:%d@%s" % (i + 1, STAMP), WORDS)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_the_more_line_names_a_command_that_lists_the_rest(self):
        self.answered_rows(5)
        r = self.run_in(self.alpha, "questions", env={"CLAUDE_PID": "777777"})
        self.assertEqual(len([l for l in r.stdout.splitlines() if l.startswith("ANSWERED while")]), 3, r.stdout)
        self.assertIn("(+2 more answers waiting: agent-file.sh questions told)", r.stdout)
        r = self.run_in(self.alpha, "questions", "told", env={"CLAUDE_PID": "777777"})
        self.assertEqual(len([l for l in r.stdout.splitlines() if l.startswith("ANSWERED while")]), 2, r.stdout)
        self.assertNotIn("more answers", r.stdout)

    def test_self_and_worker_lists_do_not_take_the_answers(self):
        self.answered_rows(1)
        for args, env in ((("questions", "--self"), {}), (("questions",), {"AGENT_ROLE": "worker"})):
            r = self.run_in(self.alpha, *args, env=dict(env, CLAUDE_PID="777777"))
            self.assertNotIn("ANSWERED while", r.stdout, args)
            self.assertNotIn("ceo-seen", self.store(self.alpha))
        r = self.run_in(self.alpha, "questions", env={"CLAUDE_PID": "777777"})
        self.assertIn("ANSWERED while", r.stdout)

    def test_a_helper_beside_a_live_main_manager_does_not_take_the_answers(self):
        self.answered_rows(1)
        with open(os.path.join(self.alpha, ".git", "agent_main.lock"), "w") as fh:
            fh.write("%d 2026-12-17 10:00 - -\n" % os.getpid())          # another live session holds the main lock
        for args in (("questions",), ("questions", "told")):
            r = self.run_in(self.alpha, *args, env={"CLAUDE_PID": "777777"})
            self.assertNotIn("ANSWERED while", r.stdout, args)
        self.assertNotIn("ceo-seen", self.store(self.alpha))


class TestGuardOnCeoAnswer(CeoSubagentCase):
    """Only the live CEO chat's main thread may run `agent-file.sh ceo answer`: the guard reads the harness payload's session,
    never the process env (a repo agent can set CLAUDE_PID or CLAUDE_CODE_SESSION_ID itself)."""

    CMD = '/x/bin/agent-file.sh ceo answer alpha alpha:1@202612171005 "Use the blue option for the login page please"'

    def call(self, session, sub=False, command=None, env=None):
        payload = {"hook_event_name": "PreToolUse", "session_id": session, "tool_name": "Bash",
                   "tool_input": {"command": command or self.CMD}, "tool_use_id": "toolu_a1"}
        if sub:
            payload.update({"agent_id": "a1", "agent_type": "general-purpose"})
        extra = {"HOME": self.fakehome}
        if session == CEO_SID:
            extra["AGENT_FAKE_CLAUDE_PID"] = str(self.ceo.pid)       # the CEO's own claude process
        extra.update(env or {})
        return self.hook(payload, extra_env=extra)

    def test_a_repo_agent_with_a_spoofed_env_is_refused(self):
        self.register()
        r = self.call("s-repo-agent", env={"CLAUDE_CODE_SESSION_ID": CEO_SID, "CLAUDE_PID": str(self.ceo.pid)})
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("live registered CEO", r.stderr)

    def test_no_registry_is_refused(self):
        r = self.call(CEO_SID)
        self.assertEqual(r.returncode, 2, r.stderr)

    def test_a_subagent_of_the_ceo_session_is_refused(self):
        self.register()
        self.assertEqual(self.call(CEO_SID, sub=True).returncode, 2)

    def test_the_ceo_main_thread_is_let_through(self):
        self.register()
        r = self.call(CEO_SID)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_other_ceo_commands_are_not_touched(self):
        self.register()
        r = self.call("s-repo-agent", command="/x/bin/agent-file.sh ceo questions --json")
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
