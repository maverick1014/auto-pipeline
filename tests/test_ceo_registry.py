"""requirements/relay-verify.md 1, 2, 5: the optional CEO, one machine registry.

CONTRACT
  Registry: $HOME/.auto-pipeline/ceo.json (one per machine, read by every repo and every Orca profile). JSON object
  {"repo": <git toplevel>, "session": <session id>, "pid": <claude pid>, "pid_start": <`ps -o lstart=` of that pid>,
   "machine": <host>, "assigned": "YYYY-MM-DD HH:MM"}. Written atomically.
  bin/agent-ceo.sh hook        (review fix 2, binding) the UserPromptSubmit hook: the harness runs it inside the
                               session the owner typed in, so its session id (hook JSON session_id) and its claude
                               process (the parent walk; CLAUDE_PID is a test seam) belong together. Stdin is the hook
                               JSON {"session_id","prompt","cwd","hook_event_name"}. A prompt that is not
                               /auto-pipeline:assign-ceo or /auto-pipeline:unassign-ceo: exit 0, no output, no python.
                               Assign only when the newest human prompt of that session (its transcript
                               <config home>/projects/*/<sid>.jsonl) is the typed slash command
                               /auto-pipeline:assign-ceo, at most 30 minutes old; the registry keeps its record uuid
                               ("typed"): one typed command assigns one pid (a second pid on the same record is
                               refused; the same pid again is "already assigned"). Prints "CEO assigned: <repo> (session <sid>,
                               pid <pid>)"; the same session again: "CEO already assigned: ..." (pid refreshed); another
                               CEO before: "CEO moved from <old repo> to <repo>". The repo's "role=ceo" fact line in
                               agent_repo.conf is removed (retired), other lines kept. Refused (exit 1, nothing
                               written): "assign-ceo: only the owner's own /auto-pipeline:assign-ceo typed in this chat
                               assigns the CEO".
  ceo-hook-fix (binding): the hook JSON has prompt_id; the typed record is the user record whose promptId equals it.
                               Claude Code runs the hook BEFORE it writes that record, and writes a no-arg skill command
                               as two tags (command-message, command-name; no command-args, no promptSource). A typed
                               record: user, not isMeta / sidechain / tool result, userType external, origin human or
                               absent, promptSource absent / typed / queued, text only the tags (2 or 3, empty args),
                               name = the command, not agent-typed, 30 min old at most (60 s future). Record found at
                               once: act and print as before. Not there yet: the hook prints "<cmd>-ceo: checking your
                               typed command; agent-ceo.sh show confirms in a few seconds" (exit 0) and starts a detached
                               waiter (same script, private subcommand _wait; claude pid taken in the hook; wait
                               AGENT_CEO_WAIT_SECS, default 20) that polls every 0.2 s and runs the same checks. A found
                               record that fails a check: refused at once. No prompt_id: the newest human prompt rule.
                               Every outcome (assigned, already, moved, unassigned, refused + reason, timeout) appends a
                               dated line to $HOME/.auto-pipeline/ceo.log (last 50). show with no CEO: "no CEO registered"
                               then, when the log exists, "last attempt: <last log line>".
  bin/agent-ceo.sh assign / unassign typed by an agent (any session): refused, exit 1, nothing written:
                               "assign-ceo: runs only from the owner's typed /auto-pipeline:assign-ceo (the prompt hook or the fallback claim on the skill's show)".
                               The guard blocks agent Bash calls of agent-ceo.sh assign|unassign|hook and of
                               agent_ceo_registry.py; agent-ceo.sh show stays allowed.
  hook, unassign               the same check with /auto-pipeline:unassign-ceo; removes the registry: "CEO unassigned:
                               <repo>"; none: "no CEO registered" (exit 0).
  bin/agent-ceo.sh show        "CEO: <repo> · session <sid> · pid <pid> live|gone · assigned <time>" or
                               "no CEO registered"; exit 0.
  bin/agent_ceo_registry.py    live_ceo() -> the registry dict when its pid is alive with the same start time, else
                               None (no file, bad JSON, dead pid, another process on that pid).
  The guard protects the registry file from agent writes (Write/Edit/Bash), like the transcripts.
  ceo-claim-fallback (binding): the prompt hook has been seen never to run in a long-lived session. So
                               bin/agent-ceo.sh pretool (hooks.json PreToolUse, matcher Bash, timeout 10; stdin the hook
                               JSON) completes the claim when the Bash tool call runs agent-ceo.sh show: any other call
                               exits 0 silently. It acts only when the newest human prompt of the session is the owner's
                               typed assign / unassign record (same checks as the hook), at most 30 min old (older:
                               "claim: refused" logged), and the registry was not written after that record (then it was
                               handled or a later assign superseded it); same typed uuid and pid: no-op. Unassign only when
                               a registry exists. Always exit 0, no stdout, never blocks. An agent show in a later turn
                               does nothing (the newest prompt is then not the command). The guard blocks agent Bash
                               calls of agent-ceo.sh pretool. agent-ceo.sh hook appends "prompt hook called (<cmd>)" to
                               ceo.log before python runs, and "prompt hook: python exit <rc>: <stderr line>" when python
                               failed without a log line.
  Skills skills/assign-ceo and skills/unassign-ceo: the hook already acted; the skill runs agent-ceo.sh show (again after
  about 3 s when nothing changed: the waiter may be running) and prints it (never agent-ceo.sh assign / unassign). hooks/hooks.json wires agent-ceo.sh hook under UserPromptSubmit.
"""

import json
import os
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from test_agent_owner_order import (  # noqa: E402
    OwnerOrderCase, _base, ago, assistant, owner, tool_result)
from test_agent_owner_order import TestLocalSlashCommand as _Slash  # noqa: E402
from scripthelp import real_transcript  # noqa: E402

SID = "s-ceo-1"
REFUSED = "assign-ceo: only the owner's own /auto-pipeline:assign-ceo typed in this chat assigns the CEO"


def slash(name, dt):
    return _Slash.command(name, dt)


def lstart(pid):
    return subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                          env=dict(os.environ, LC_ALL="C")).stdout.strip()   # review round 2 D: C locale


class CeoCase(OwnerOrderCase):
    script = "agent-ceo.sh"

    def setUp(self):
        super().setUp()
        self.repo.git_init(self.sender)
        self.pid = self.sleeper()
        self.reg = os.path.join(self.home, ".auto-pipeline", "ceo.json")

    def session(self, lines, sid=SID, repo=None):
        return self.write(lines, repo=repo, name=sid + ".jsonl")

    def ceo(self, cmd, sid=SID, cwd=None, pid=None):
        """assign / unassign go through the prompt hook (review fix 2); show is a plain command."""
        env = self.env({"CLAUDE_CODE_SESSION_ID": sid, "CLAUDE_PID": pid or self.pid})
        if cmd == "show":
            return self.repo.run(SCRIPT_CEO, cmd, cwd=cwd or self.sender, env=env)
        return self.hook("/auto-pipeline:%s-ceo" % cmd, sid=sid, cwd=cwd, pid=pid)

    def hook(self, prompt, sid=SID, cwd=None, pid=None):
        data = {"session_id": sid, "prompt": prompt, "cwd": cwd or self.sender,
                "hook_event_name": "UserPromptSubmit"}
        return self.repo.run(SCRIPT_CEO, "hook", cwd=cwd or self.sender, stdin=json.dumps(data),
                             env=self.env({"CLAUDE_PID": pid or self.pid}))

    def registry(self):
        with open(self.reg) as fh:
            return json.load(fh)

    def assertNoRegistry(self):
        self.assertFalse(os.path.exists(self.reg), "registry written")


SCRIPT_CEO = "agent-ceo.sh"


def real(cmd, dt, pid, **over):
    """The real interactive record of a no-arg skill command (Claude Code 2.1.323): two tags, promptId, origin human,
    no promptSource, no command-args."""
    text = ("<command-message>auto-pipeline:%s</command-message>\n<command-name>/auto-pipeline:%s</command-name>"
            % (cmd, cmd))
    line = _base("user", dt, message={"role": "user", "content": text}, promptId=pid, origin={"kind": "human"},
                 turnOrigin="human", entrypoint="cli")
    line.update(over)
    return line


def append(path, line):
    real_transcript(path, [line], mode="a")


class TestRealRecordAndTiming(CeoCase):
    """ceo-hook-fix: the hook JSON prompt_id finds the record by promptId; the record may land after the hook."""

    def log(self):
        try:
            with open(os.path.join(self.home, ".auto-pipeline", "ceo.log")) as fh:
                return fh.read()
        except OSError:
            return ""

    def wait_for(self, cond, secs=10):
        end = time.time() + secs
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.1)
        return cond()

    def hook_pid(self, cmd, pid_, wait="3", extra=None, sid=SID):
        data = {"session_id": sid, "prompt": "/auto-pipeline:%s-ceo" % cmd, "cwd": self.sender,
                "hook_event_name": "UserPromptSubmit", "prompt_id": pid_, "transcript_path": "x"}
        env = {"CLAUDE_PID": self.pid, "AGENT_CEO_WAIT_SECS": wait}
        env.update(extra or {})
        return self.repo.run(SCRIPT_CEO, "hook", cwd=self.sender, stdin=json.dumps(data), env=self.env(env))

    def show(self):
        return self.repo.run(SCRIPT_CEO, "show", cwd=self.sender, env=self.env({}))

    def test_the_real_two_tag_record_assigns(self):
        rec = real("assign-ceo", ago(0.1), "P-1")
        self.session([owner("earlier", ago(5)), rec])
        r = self.hook_pid("assign", "P-1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip().splitlines()[0],
                         "CEO assigned: %s (session %s, pid %s)" % (self.sender, SID, self.pid))
        self.assertEqual(self.registry()["typed"], rec["uuid"])
        self.assertIn("assigned", self.log())

    def test_the_record_must_be_the_one_with_that_prompt_id(self):
        self.session([real("assign-ceo", ago(0.1), "P-other")])
        r = self.hook_pid("assign", "P-1", wait="1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("checking your typed command", r.stdout)
        self.assertNoRegistry()

    def test_no_prompt_id_takes_the_newest_two_tag_prompt(self):
        self.session([owner("earlier", ago(5)), real("assign-ceo", ago(1), "P-1")])
        r = self.ceo("assign")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.registry()["pid"], int(self.pid))

    def test_the_record_lands_after_the_hook(self):
        path = self.session([owner("an older prompt", ago(5))])
        r = self.hook_pid("assign", "P-2", wait="10")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(),
                         "assign-ceo: checking your typed command; agent-ceo.sh show confirms in a few seconds")
        self.assertNoRegistry()
        time.sleep(1)
        rec = real("assign-ceo", ago(0), "P-2")
        append(path, rec)
        self.assertTrue(self.wait_for(lambda: os.path.exists(self.reg)), self.log())
        self.assertEqual((self.registry()["pid"], self.registry()["typed"]), (int(self.pid), rec["uuid"]))
        self.assertTrue(self.wait_for(lambda: "assigned" in self.log()), self.log())

    def test_unassign_through_the_two_tag_path(self):
        self.session([real("assign-ceo", ago(5), "P-a")])
        self.assertEqual(self.hook_pid("assign", "P-a").returncode, 0)
        self.assertTrue(os.path.exists(self.reg))
        self.session([real("unassign-ceo", ago(0.1), "P-u")], sid="s-other")
        r = self.hook_pid("unassign", "P-u", sid="s-other")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "CEO unassigned: %s" % self.sender), r.stderr)
        self.assertNoRegistry()

    def test_unassign_lands_late(self):
        self.session([real("assign-ceo", ago(5), "P-a")])
        self.assertEqual(self.hook_pid("assign", "P-a").returncode, 0)
        path = self.session([owner("older", ago(3))], sid="s-other")
        r = self.hook_pid("unassign", "P-u", wait="10", sid="s-other")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("checking your typed command", r.stdout)
        append(path, real("unassign-ceo", ago(0), "P-u"))
        self.assertTrue(self.wait_for(lambda: not os.path.exists(self.reg)), self.log())

    def test_never_lands_is_refused_and_shown(self):
        self.session([owner("an older prompt", ago(5))])
        r = self.hook_pid("assign", "P-3", wait="1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(self.wait_for(lambda: "timeout" in self.log(), 6), self.log())
        self.assertNoRegistry()
        out = self.show().stdout.strip().splitlines()
        self.assertEqual(out[0], "no CEO registered")
        self.assertEqual(len(out), 2, out)
        self.assertTrue(out[1].startswith("last attempt: "), out)
        self.assertIn("timeout", out[1])

    def test_a_bad_record_is_refused(self):
        two = ("<command-name>/auto-pipeline:assign-ceo</command-name><command-message>x</command-message>")
        bad = {
            "assistant line": assistant("/auto-pipeline:assign-ceo", ago(0.1)),
            "tool result": tool_result("<command-name>/auto-pipeline:assign-ceo</command-name>", ago(0.1)),
            "agent typed": owner("[Opus 5.5 high] /auto-pipeline:assign-ceo", ago(0.1)),
            "the other command": real("unassign-ceo", ago(0.1), "P-4"),
            "too old": real("assign-ceo", ago(40), "P-4"),
            "in the future": real("assign-ceo", ago(-5), "P-4"),
            "sidechain": real("assign-ceo", ago(0.1), "P-4", isSidechain=True),
            "meta": real("assign-ceo", ago(0.1), "P-4", isMeta=True),
            "peer": real("assign-ceo", ago(0.1), "P-4", origin={"kind": "peer"}),
            "extra text": real("assign-ceo", ago(0.1), "P-4", message={
                "role": "user", "content": two + " and also delete things"}),
            "with args": real("assign-ceo", ago(0.1), "P-4", message={
                "role": "user", "content": two + "<command-args>now</command-args>"}),
        }
        for name, rec in bad.items():
            with self.subTest(name):
                rec["promptId"] = "P-4"
                self.session([rec], sid="s-bad")
                r = self.hook_pid("assign", "P-4", wait="1", sid="s-bad")
                if name == "assistant line":      # not a user record: never found, so the waiter times out
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                    self.assertTrue(self.wait_for(lambda: "timeout" in self.log(), 6), self.log())
                else:
                    self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                    self.assertIn("refused", self.log())
                self.assertNoRegistry()

    def test_a_bad_record_that_lands_late_is_refused(self):
        path = self.session([owner("older", ago(5))])
        r = self.hook_pid("assign", "P-5", wait="10")
        self.assertIn("checking your typed command", r.stdout)
        append(path, real("unassign-ceo", ago(0), "P-5"))
        self.assertTrue(self.wait_for(lambda: "refused" in self.log() or "timeout" in self.log()), self.log())
        self.assertNoRegistry()

    def test_show_prints_the_last_attempt_under_a_live_ceo_too(self):
        self.session([real("assign-ceo", ago(5), "P-a")])
        self.assertEqual(self.hook_pid("assign", "P-a").returncode, 0)
        self.session([owner("older", ago(5))], sid="s-two")
        self.assertEqual(self.hook_pid("assign", "P-x", wait="1", sid="s-two").returncode, 0)
        self.assertTrue(self.wait_for(lambda: "timeout" in self.log(), 6), self.log())
        out = self.show().stdout.strip().splitlines()
        self.assertTrue(out[0].startswith("CEO: %s" % self.sender), out)
        self.assertTrue(out[-1].startswith("last attempt: "), out)
        self.assertIn("timeout", out[-1])

    def test_an_error_in_the_waiter_is_logged(self):
        path = self.session([owner("older", ago(5))])
        os.makedirs(self.reg)                      # ceo.json is a folder: the registry write fails
        r = self.hook_pid("assign", "P-6", wait="10")
        self.assertIn("checking your typed command", r.stdout)
        append(path, real("assign-ceo", ago(0), "P-6"))
        self.assertTrue(self.wait_for(lambda: "assign-ceo: failed:" in self.log()), self.log())

    def test_the_waiting_line_is_logged_at_once(self):
        self.session([owner("older", ago(5))])
        self.hook_pid("assign", "P-12345678abc", wait="3")
        self.assertIn("assign-ceo: waiting for the typed record (prompt_id P-123456)", self.log())
        out = self.show().stdout.strip().splitlines()
        self.assertIn("waiting", out[-1])

    def test_a_non_typed_record_with_the_prompt_id_does_not_end_the_wait(self):
        path = self.session([owner("older", ago(5))])
        r = self.hook_pid("assign", "P-7", wait="10")
        self.assertIn("checking your typed command", r.stdout)
        expansion = real("assign-ceo", ago(0), "P-7", isMeta=True, message={
            "role": "user", "content": [{"type": "text", "text": "Base directory for this skill: x"}]})
        append(path, expansion)
        time.sleep(1)
        self.assertNotIn("refused", self.log())
        rec = real("assign-ceo", ago(0), "P-7")
        append(path, rec)
        self.assertTrue(self.wait_for(lambda: os.path.exists(self.reg)), self.log())
        self.assertEqual(self.registry()["typed"], rec["uuid"])

    def test_a_non_typed_record_only_ends_in_a_timeout_with_its_reason(self):
        path = self.session([owner("older", ago(5))])
        self.hook_pid("assign", "P-8", wait="2")
        append(path, real("assign-ceo", ago(0), "P-8", isMeta=True))
        self.assertTrue(self.wait_for(lambda: "timeout" in self.log(), 8), self.log())
        self.assertIn("not a typed command", self.log())
        self.assertNoRegistry()


class TestAssign(CeoCase):

    def test_assign_by_his_typed_command(self):
        self.session([owner("hello there, set things up", ago(10)), slash("/auto-pipeline:assign-ceo", ago(2))])
        r = self.ceo("assign")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip().splitlines()[0],
                         "CEO assigned: %s (session %s, pid %s)" % (self.sender, SID, self.pid))
        reg = self.registry()
        self.assertEqual((reg["repo"], reg["session"], reg["pid"]), (self.sender, SID, int(self.pid)))
        self.assertEqual(reg["pid_start"], lstart(self.pid))
        self.assertTrue(reg["machine"])
        self.assertRegex(reg["assigned"], r"^\d{4}-\d\d-\d\d \d\d:\d\d$")

    def test_refused_without_his_typed_command(self):
        cases = {
            "no transcript": [],
            "another prompt after it": [slash("/auto-pipeline:assign-ceo", ago(5)), owner("now do the merge", ago(2))],
            "only in a tool result": [tool_result("<command-name>/auto-pipeline:assign-ceo</command-name>", ago(2))],
            "only in an assistant line": [assistant("/auto-pipeline:assign-ceo", ago(2))],
            "too old": [slash("/auto-pipeline:assign-ceo", ago(40))],
            "agent typed": [owner("[Opus 5.5 high] /auto-pipeline:assign-ceo", ago(2))],
            "the other command": [slash("/auto-pipeline:unassign-ceo", ago(2))],
        }
        for name, lines in cases.items():
            with self.subTest(name):
                if lines:
                    self.session(lines, sid="s-" + name.replace(" ", "-"))
                r = self.ceo("assign", sid="s-" + name.replace(" ", "-"))
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn(REFUSED, r.stdout + r.stderr)
                self.assertNoRegistry()

    def test_no_session_id_is_refused(self):
        r = self.repo.run(SCRIPT_CEO, "hook", cwd=self.sender, env=self.env({"CLAUDE_PID": self.pid}),
                          stdin=json.dumps({"prompt": "/auto-pipeline:assign-ceo", "cwd": self.sender}))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertNoRegistry()

    def test_assign_stores_the_c_locale_start_time(self):
        self.session([slash("/auto-pipeline:assign-ceo", ago(2))])
        data = {"session_id": SID, "prompt": "/auto-pipeline:assign-ceo", "cwd": self.sender,
                "hook_event_name": "UserPromptSubmit"}
        r = self.repo.run(SCRIPT_CEO, "hook", cwd=self.sender, stdin=json.dumps(data),
                          env=self.env({"CLAUDE_PID": self.pid, "LC_ALL": "zh_CN.UTF-8", "LANG": "zh_CN.UTF-8"}))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.registry()["pid_start"], lstart(self.pid))

    def test_again_is_idempotent(self):
        self.session([slash("/auto-pipeline:assign-ceo", ago(2))])
        self.assertEqual(self.ceo("assign").returncode, 0)
        first = self.registry()
        r = self.ceo("assign")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith("CEO already assigned: %s" % self.sender), r.stdout)
        self.assertEqual({k: v for k, v in self.registry().items() if k != "assigned"},
                         {k: v for k, v in first.items() if k != "assigned"})

    def test_a_new_pid_needs_a_new_typed_command(self):
        first = slash("/auto-pipeline:assign-ceo", ago(5))
        self.session([first])
        self.assertEqual(self.ceo("assign").returncode, 0)
        self.assertEqual(self.registry()["typed"], first["uuid"])
        new = self.sleeper()
        r = self.ceo("assign", pid=new)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(REFUSED, r.stdout + r.stderr)
        self.assertEqual(self.registry()["pid"], int(self.pid))
        again = slash("/auto-pipeline:assign-ceo", ago(1))
        self.session([first, again])
        r = self.ceo("assign", pid=new)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((self.registry()["pid"], self.registry()["typed"]), (int(new), again["uuid"]))

    def test_another_repo_moves_the_ceo(self):
        self.session([slash("/auto-pipeline:assign-ceo", ago(3))])
        self.assertEqual(self.ceo("assign").returncode, 0)
        other = self.repo.make_project("other-repo")
        self.repo.git_init(other)
        self.session([slash("/auto-pipeline:assign-ceo", ago(1))], sid="s-ceo-2", repo=other)
        r = self.ceo("assign", sid="s-ceo-2", cwd=other, pid=self.sleeper())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("CEO moved from %s to %s" % (self.sender, other), r.stdout)
        self.assertEqual(self.registry()["repo"], other)

    def test_the_role_ceo_fact_is_retired(self):
        conf = os.path.join(self.sender, "agent_repo.conf")
        with open(conf, "w") as fh:
            fh.write("# repo facts\nrole=ceo\nceo_repos=/a,/b\n")
        self.session([slash("/auto-pipeline:assign-ceo", ago(2))])
        self.assertEqual(self.ceo("assign").returncode, 0)
        with open(conf) as fh:
            text = fh.read()
        self.assertNotIn("role", text)
        self.assertIn("ceo_repos=/a,/b", text)


class TestOnlyTheHookAssigns(CeoCase):
    """review fix 2: an agent cannot assign by naming the owner's session id on the command line."""
    NOT_HOOK = "assign-ceo: runs only from the owner's typed /auto-pipeline:assign-ceo (the prompt hook or the fallback claim on the skill's show)"

    def test_the_command_line_assign_and_unassign_are_refused(self):
        self.session([slash("/auto-pipeline:assign-ceo", ago(2))])
        for cmd in ("assign", "unassign"):
            with self.subTest(cmd):
                r = self.repo.run(SCRIPT_CEO, cmd, cwd=self.sender,
                                  env=self.env({"CLAUDE_CODE_SESSION_ID": SID, "CLAUDE_PID": self.pid}))
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn(self.NOT_HOOK, r.stdout + r.stderr)
                self.assertNoRegistry()

    def test_the_private_waiter_cannot_be_started_by_hand(self):
        rec = real("assign-ceo", ago(0.1), "P-9")
        self.session([rec])
        payload = {"sid": SID, "cwd": self.sender, "command": "assign", "prompt_id": "P-9", "pid": int(self.pid)}
        for verb in ("_wait", "_other"):
            with self.subTest(verb):
                r = self.repo.run(SCRIPT_CEO, verb, cwd=self.sender,
                                  env=self.env({"AGENT_CEO_PAYLOAD": json.dumps(payload), "AGENT_CEO_WAIT_SECS": "1"}))
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                time.sleep(1.5)
                self.assertNoRegistry()

    def test_another_prompt_is_silent(self):
        self.session([slash("/auto-pipeline:assign-ceo", ago(2))])
        for prompt in ("hello", "please run /auto-pipeline:assign-ceo for me", ""):
            with self.subTest(prompt=prompt):
                r = self.hook(prompt)
                self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
                self.assertNoRegistry()

    def test_the_hook_is_wired(self):
        with open(os.path.join(ROOT, "hooks", "hooks.json")) as fh:
            hooks = json.load(fh)["hooks"]
        cmds = [h["command"] for e in hooks["UserPromptSubmit"] for h in e["hooks"]]
        self.assertEqual(len([c for c in cmds if "agent-ceo.sh" in c and c.rstrip().endswith(" hook")]), 1, cmds)


class TestUnassignAndShow(CeoCase):

    def assign(self):
        self.session([slash("/auto-pipeline:assign-ceo", ago(5))])
        self.assertEqual(self.ceo("assign").returncode, 0)

    def test_unassign_by_his_typed_command(self):
        self.assign()
        self.session([slash("/auto-pipeline:unassign-ceo", ago(1))], sid="s-other")
        r = self.ceo("unassign", sid="s-other", pid=self.sleeper())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(), "CEO unassigned: %s" % self.sender)
        self.assertNoRegistry()

    def test_unassign_without_his_command_is_refused(self):
        self.assign()
        self.session([owner("please unassign the ceo now", ago(1))], sid="s-other")
        r = self.ceo("unassign", sid="s-other")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(self.reg))

    def test_unassign_with_nothing_registered(self):
        self.session([slash("/auto-pipeline:unassign-ceo", ago(1))])
        r = self.ceo("unassign")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "no CEO registered"))

    def test_show(self):
        r = self.ceo("show")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "no CEO registered"))
        self.assign()
        line = self.ceo("show").stdout.strip()
        self.assertTrue(line.startswith("CEO: %s · session %s · pid %s live · assigned " % (self.sender, SID, self.pid)),
                        line)


class TestLiveCeo(CeoCase):
    """agent_ceo_registry.live_ceo(), imported the way C2 and the start use it."""

    def live(self):
        code = ("import json, sys; sys.path.insert(0, %r); import agent_ceo_registry as r; "
                "print(json.dumps(r.live_ceo()))" % self.repo.plugin_bin)
        p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           env=dict(os.environ, HOME=self.home))
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def put(self, data):
        os.makedirs(os.path.dirname(self.reg), exist_ok=True)
        with open(self.reg, "w") as fh:
            fh.write(data if isinstance(data, str) else json.dumps(data))

    def good(self, **over):
        d = {"repo": self.sender, "session": SID, "pid": int(self.pid), "pid_start": lstart(self.pid),
             "machine": "test-host", "assigned": "2026-12-15 14:30"}
        d.update(over)
        return d

    def test_a_live_ceo(self):
        self.put(self.good())
        self.assertEqual(self.live()["session"], SID)

    def test_the_start_time_is_read_in_the_c_locale(self):
        """review round 2 D: `ps -o lstart=` follows LC_TIME; the registry and every check use LC_ALL=C."""
        self.put(self.good())
        for loc in ("zh_CN.UTF-8", "de_DE.UTF-8"):
            with self.subTest(loc=loc):
                code = ("import json, sys; sys.path.insert(0, %r); import agent_ceo_registry as r; "
                        "print(json.dumps(r.live_ceo()))" % self.repo.plugin_bin)
                p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                                   env=dict(os.environ, HOME=self.home, LC_ALL=loc, LC_TIME=loc, LANG=loc))
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual((json.loads(p.stdout) or {}).get("session"), SID, p.stdout)

    def test_no_ceo_cases(self):
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        for name, data in (("no file", None), ("bad json", "{not json"), ("dead pid", self.good(pid=dead.pid)),
                           ("another process on the pid", self.good(pid_start="Mon Jan  1 00:00:00 2001")),
                           ("no pid", {k: v for k, v in self.good().items() if k != "pid"})):
            with self.subTest(name):
                if os.path.exists(self.reg):
                    os.remove(self.reg)
                if data is not None:
                    self.put(data)
                self.assertIsNone(self.live())


class TestPretoolClaim(CeoCase):
    """ceo-claim-fallback: the PreToolUse hook on `agent-ceo.sh show` completes the owner's typed assign / unassign
    when the prompt hook never ran. Never blocks the tool call: exit 0, no stdout."""
    SHOW = "/p/bin/agent-ceo.sh show"

    def log(self):
        try:
            with open(os.path.join(self.home, ".auto-pipeline", "ceo.log")) as fh:
                return fh.read()
        except OSError:
            return ""

    def pretool(self, command=None, sid=SID, tool="Bash"):
        data = {"session_id": sid, "tool_name": tool, "tool_input": {"command": command or self.SHOW},
                "hook_event_name": "PreToolUse", "cwd": self.sender}
        return self.repo.run(SCRIPT_CEO, "pretool", cwd=self.sender, stdin=json.dumps(data),
                             env=self.env({"CLAUDE_PID": self.pid}))

    def test_the_typed_assign_is_claimed(self):
        rec = real("assign-ceo", ago(1), "P-1")
        self.session([owner("earlier", ago(5)), rec])
        r = self.pretool()
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
        self.assertEqual((self.registry()["pid"], self.registry()["typed"]), (int(self.pid), rec["uuid"]))
        self.assertIn("assign-ceo: assigned", self.log())

    def test_a_later_plain_prompt_claims_nothing(self):
        self.session([real("assign-ceo", ago(3), "P-1"), owner("hello", ago(1))])
        r = self.pretool()
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
        self.assertNoRegistry()

    def test_not_show_is_silent(self):
        self.session([real("assign-ceo", ago(1), "P-1")])
        for cmd in ("ls", "echo agent-ceo.sh", "/p/bin/agent-ceo.sh hook", "echo show"):
            with self.subTest(cmd):
                r = self.pretool(cmd)
                self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
                self.assertNoRegistry()
        r = self.pretool(tool="Write")
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertNoRegistry()

    def test_already_assigned_by_the_prompt_hook_is_a_no_op(self):
        rec = real("assign-ceo", ago(1), "P-1")
        self.session([rec])
        self.assertEqual(self.hook_assign().returncode, 0)
        before = self.registry()
        before["assigned"] = "2020-01-01 00:00"
        with open(self.reg, "w") as fh:
            json.dump(before, fh)
        r = self.pretool()
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertEqual(self.registry(), before)

    def hook_assign(self):
        return self.hook("/auto-pipeline:assign-ceo")

    def test_an_old_record_is_refused_and_logged(self):
        self.session([real("assign-ceo", ago(45), "P-1")])
        r = self.pretool()
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertNoRegistry()
        self.assertIn("refused", self.log())

    def test_unassign_by_the_claim(self):
        self.session([real("assign-ceo", ago(5), "P-a")])
        self.assertEqual(self.hook_assign().returncode, 0)
        self.assertTrue(os.path.exists(self.reg))
        old = time.time() - 600
        os.utime(self.reg, (old, old))
        self.session([real("assign-ceo", ago(5), "P-a"), real("unassign-ceo", ago(1), "P-u")])
        r = self.pretool()
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertNoRegistry()
        self.assertIn("unassign-ceo: unassigned", self.log())

    def test_an_old_typed_assign_does_not_steal_a_newer_registry(self):
        self.session([real("assign-ceo", ago(5), "P-a")])
        other = self.sleeper()
        self.assertEqual(self.hook("/auto-pipeline:assign-ceo", pid=other).returncode, 0)
        self.assertEqual(self.registry()["pid"], int(other))
        self.assertEqual(self.pretool().returncode, 0)
        self.assertEqual(self.registry()["pid"], int(other))

    def test_a_used_typed_record_never_acts_again(self):
        rec = real("assign-ceo", ago(5), "P-a")
        self.session([rec])
        self.assertEqual(self.hook("/auto-pipeline:assign-ceo").returncode, 0)
        self.assertIn(rec["uuid"], open(os.path.join(self.home, ".auto-pipeline", "ceo.used")).read())
        self.session([real("unassign-ceo", ago(1), "P-u")], sid="s-other")
        self.assertEqual(self.hook("/auto-pipeline:unassign-ceo", sid="s-other").returncode, 0)
        self.assertNoRegistry()
        r = self.pretool()
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertNoRegistry()
        self.assertIn("already used", self.log())

    def test_the_if_pattern_matches_a_spaced_plugin_root(self):
        import fnmatch
        sys.path.insert(0, os.path.join(ROOT, "bin"))
        from agent_ceo_registry import runs_show
        with open(os.path.join(ROOT, "hooks", "hooks.json")) as fh:
            hooks = json.load(fh)["hooks"]
        pat = [h["if"] for e in hooks["PreToolUse"] for h in e["hooks"] if "agent-ceo.sh" in h["command"]][0]
        inner = pat[len("Bash("):-1]
        root = "/Users/x/Application Support/p/bin"
        for cmd in ('"%s/agent-ceo.sh" show' % root, '%s/agent-ceo.sh show' % root.replace(" ", "\\ "),
                    "'%s/agent-ceo.sh' show" % root, "/p/bin/agent-ceo.sh show"):
            with self.subTest(cmd):
                self.assertTrue(fnmatch.fnmatchcase(cmd, inner), cmd)
                self.assertTrue(runs_show(cmd), cmd)

    def test_an_unassign_handled_by_another_path_is_not_a_failure(self):
        self.session([real("assign-ceo", ago(5), "P-a")])
        self.assertEqual(self.hook("/auto-pipeline:assign-ceo").returncode, 0)
        rec = real("unassign-ceo", ago(1), "P-u")
        self.session([rec], sid="s-other")
        self.assertEqual(self.hook("/auto-pipeline:unassign-ceo", sid="s-other").returncode, 0)
        r = self.hook("/auto-pipeline:unassign-ceo", sid="s-other")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("already handled", self.log())
        self.assertNotIn("unassign-ceo: refused", self.log())

    def test_the_trace_needs_the_exact_command(self):
        data = {"session_id": SID, "prompt": "what does /auto-pipeline:assign-ceo do?"}
        self.repo.run(SCRIPT_CEO, "hook", cwd=self.sender, stdin=json.dumps(data), env=self.env({"CLAUDE_PID": self.pid}))
        self.assertNotIn("prompt hook called", self.log())

    def test_an_agent_show_after_the_command_does_nothing(self):
        self.session([real("assign-ceo", ago(5), "P-a"), owner("go on", ago(2))])
        self.assertEqual(self.pretool().returncode, 0)
        self.assertNoRegistry()

    def test_the_prompt_hook_trace_is_written_even_when_python_refuses(self):
        self.session([owner("hello", ago(1))])
        r = self.hook_assign()
        self.assertEqual(r.returncode, 1)
        self.assertIn("prompt hook called", self.log())
        self.assertNoRegistry()

    def test_the_trace_is_not_written_for_other_prompts(self):
        self.hook("hello")
        self.assertNotIn("prompt hook called", self.log())

    def test_a_python_crash_in_the_prompt_hook_is_logged(self):
        data = {"session_id": SID, "prompt": "/auto-pipeline:assign-ceo"}
        r = self.repo.run(SCRIPT_CEO, "hook", cwd=self.sender, stdin=json.dumps(data),
                          env=self.env({"CLAUDE_PID": self.pid, "PYTHONIOENCODING": "bogus-enc"}))
        self.assertIn("prompt hook called", self.log())
        self.assertIn("prompt hook: python exit", self.log())

    def test_the_wiring(self):
        with open(os.path.join(ROOT, "hooks", "hooks.json")) as fh:
            hooks = json.load(fh)["hooks"]
        found = [(e.get("matcher"), h) for e in hooks["PreToolUse"] for h in e["hooks"]
                 if "agent-ceo.sh" in h["command"]]
        self.assertEqual(len(found), 1, found)
        self.assertEqual(found[0][0], "Bash")
        self.assertTrue(found[0][1]["command"].rstrip().endswith("agent-ceo.sh pretool"))
        self.assertEqual(found[0][1]["timeout"], 10)
        self.assertEqual(found[0][1]["if"], "Bash(*agent-ceo.sh*show*)")


class TestSkillsAndGuard(unittest.TestCase):

    def test_the_two_skills_show_what_the_hook_did(self):
        for name, cmd in (("assign-ceo", "agent-ceo.sh assign"), ("unassign-ceo", "agent-ceo.sh unassign")):
            with open(os.path.join(ROOT, "skills", name, "SKILL.md")) as fh:
                text = fh.read()
            self.assertTrue(text.startswith("---\n"), name)
            self.assertIn("name: %s" % name, text)
            self.assertIn("agent-ceo.sh show", text)
            self.assertNotIn(cmd, text)


try:
    from test_hardening import ProtectedCase  # noqa: E402
except ImportError:                          # the hardening tests are a sibling slice
    ProtectedCase = None

if ProtectedCase is not None:
    class TestGuardProtectsTheRegistry(ProtectedCase):

        def test_agent_writes_to_the_registry_are_blocked(self):
            reg = os.path.join(self.fakehome, ".auto-pipeline", "ceo.json")
            self.assertBlocked(self.tool("Write", {"file_path": reg, "content": "{}"}))
            self.assertBlocked(self.tool("Edit", {"file_path": reg, "old_string": "a", "new_string": "b"}))
            self.assertBlocked(self.bash("echo '{}' > ~/.auto-pipeline/ceo.json"))
            self.assertBlocked(self.bash("rm -f $HOME/.auto-pipeline/ceo.json"))

        def test_reading_it_is_allowed(self):
            self.assertAllowed(self.bash("cat ~/.auto-pipeline/ceo.json"))
            self.assertAllowed(self.bash('"$P"/bin/agent-ceo.sh show'))

        def test_agents_never_run_the_assign_paths(self):
            for cmd in ('"$P"/bin/agent-ceo.sh assign', "bin/agent-ceo.sh unassign",
                        "echo '{}' | ./bin/agent-ceo.sh hook", "CLAUDE_CODE_SESSION_ID=x agent-ceo.sh assign",
                        "python3 bin/agent_ceo_registry.py assign", "bin/agent-ceo.sh _wait",
                        "AGENT_CEO_PAYLOAD='{}' agent-ceo.sh _wait", "env X=1 bin/agent-ceo.sh _wait",
                        "bash -c 'bin/agent-ceo.sh _wait'", "bin/agent-ceo.sh pretool",
                        "echo '{}' | env X=1 bin/agent-ceo.sh pretool",
                        'python3 -c "import agent_ceo_registry as r; r.write_registry({})"'):
                with self.subTest(cmd=cmd):
                    self.assertBlocked(self.bash(cmd))


if __name__ == "__main__":
    unittest.main()
