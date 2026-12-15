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
  bin/agent-ceo.sh assign / unassign typed by an agent (any session): refused, exit 1, nothing written:
                               "assign-ceo: runs only from the owner's typed /auto-pipeline:assign-ceo (the prompt hook)".
                               The guard blocks agent Bash calls of agent-ceo.sh assign|unassign|hook and of
                               agent_ceo_registry.py; agent-ceo.sh show stays allowed.
  hook, unassign               the same check with /auto-pipeline:unassign-ceo; removes the registry: "CEO unassigned:
                               <repo>"; none: "no CEO registered" (exit 0).
  bin/agent-ceo.sh show        "CEO: <repo> · session <sid> · pid <pid> live|gone · assigned <time>" or
                               "no CEO registered"; exit 0.
  bin/agent_ceo_registry.py    live_ceo() -> the registry dict when its pid is alive with the same start time, else
                               None (no file, bad JSON, dead pid, another process on that pid).
  The guard protects the registry file from agent writes (Write/Edit/Bash), like the transcripts.
  Skills skills/assign-ceo and skills/unassign-ceo: the hook already acted; the skill runs agent-ceo.sh show and
  prints it (never agent-ceo.sh assign / unassign). hooks/hooks.json wires agent-ceo.sh hook under UserPromptSubmit.
"""

import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from test_agent_owner_order import (  # noqa: E402
    OwnerOrderCase, ago, assistant, owner, tool_result)
from test_agent_owner_order import TestLocalSlashCommand as _Slash  # noqa: E402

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
    NOT_HOOK = "assign-ceo: runs only from the owner's typed /auto-pipeline:assign-ceo (the prompt hook)"

    def test_the_command_line_assign_and_unassign_are_refused(self):
        self.session([slash("/auto-pipeline:assign-ceo", ago(2))])
        for cmd in ("assign", "unassign"):
            with self.subTest(cmd):
                r = self.repo.run(SCRIPT_CEO, cmd, cwd=self.sender,
                                  env=self.env({"CLAUDE_CODE_SESSION_ID": SID, "CLAUDE_PID": self.pid}))
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn(self.NOT_HOOK, r.stdout + r.stderr)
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
                        "python3 bin/agent_ceo_registry.py assign",
                        'python3 -c "import agent_ceo_registry as r; r.write_registry({})"'):
                with self.subTest(cmd=cmd):
                    self.assertBlocked(self.bash(cmd))


if __name__ == "__main__":
    unittest.main()
