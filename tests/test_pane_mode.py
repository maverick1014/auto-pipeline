"""pane-mode-cap: a new agent pane never gets a higher permission mode than the session that opens it.

CONTRACT
- agent-start.sh (SessionStart hook): hook stdin "permission_mode" + "session_id" (safe: letters, digits, _ -)
  both non-empty -> the mode, one word, in <git common dir>/agent_mode_<sid>. Else nothing written.
  Never an error, stdout unchanged.
- agent-settings.sh pane-mode: prints the Permission mode setting capped at this session's own mode
  (file agent_mode_<$CLAUDE_CODE_SESSION_ID>). Rank: plan < default < acceptEdits < auto < bypassPermissions.
  Capped -> stderr "pane mode: <own> (setting <setting>, capped at this session's mode)".
  Own mode missing, no session id, or not in the rank (dontAsk) -> the setting, as today.
- agent-file.sh session-end <sid> removes agent_mode_<sid>.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import ScriptCase

SID = "pm-sid-1"


class PaneModeCase(ScriptCase):
    script = "agent-settings.sh"

    def own(self, mode, sid=SID):
        with open(os.path.join(self.repo.path(".git"), "agent_mode_%s" % sid), "w") as fh:
            fh.write(mode + "\n")

    def pane(self, setting, own=None, sid=SID, env_sid=True):
        self.repo.set_conf("permission_mode", setting)
        if own is not None:
            self.own(own, sid)
        env = {"CLAUDE_CODE_SESSION_ID": sid} if env_sid else {}
        return self.repo.run("agent-settings.sh", "pane-mode", env=env)

    def test_a_capped_at_auto(self):
        r = self.pane("bypassPermissions", "auto")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "auto")
        self.assertEqual(r.stderr.strip(),
                         "pane mode: auto (setting bypassPermissions, capped at this session's mode)")

    def test_b_equal_no_stderr(self):
        r = self.pane("bypassPermissions", "bypassPermissions")
        self.assertEqual(r.stdout.strip(), "bypassPermissions")
        self.assertEqual(r.stderr, "")

    def test_c_setting_above_default(self):
        r = self.pane("auto", "default")
        self.assertEqual(r.stdout.strip(), "default")
        self.assertIn("capped", r.stderr)

    def test_d_setting_below_own(self):
        r = self.pane("acceptEdits", "bypassPermissions")
        self.assertEqual(r.stdout.strip(), "acceptEdits")
        self.assertEqual(r.stderr, "")

    def test_e_no_file_or_no_session_id(self):
        r = self.pane("bypassPermissions")
        self.assertEqual((r.stdout.strip(), r.stderr), ("bypassPermissions", ""))
        r = self.pane("bypassPermissions", "auto", env_sid=False)
        self.assertEqual((r.stdout.strip(), r.stderr), ("bypassPermissions", ""))

    def test_f_own_mode_not_in_the_rank(self):
        r = self.pane("bypassPermissions", "dontAsk")
        self.assertEqual((r.stdout.strip(), r.stderr), ("bypassPermissions", ""))


class HookWritesMode(ScriptCase):
    script = "agent-start.sh"

    def start(self, payload):
        return self.assertOk(self.repo.run("agent-start.sh", stdin=json.dumps(payload),
                                           env={"AGENT_ROLE": "task-manager"}))

    def path(self, sid):
        return os.path.join(self.repo.path(".git"), "agent_mode_%s" % sid)

    def test_g_hook_writes_the_file(self):
        out = self.start({"session_id": "hk-1", "source": "startup", "cwd": self.repo.cwd,
                          "permission_mode": "auto"})
        with open(self.path("hk-1")) as fh:
            self.assertEqual(fh.read().strip(), "auto")
        self.assertNotIn("agent_mode", out)   # the file is silent: no path, no word on stdout

    def test_g_empty_mode_or_bad_sid_writes_nothing(self):
        self.start({"session_id": "hk-2", "source": "startup", "cwd": self.repo.cwd, "permission_mode": ""})
        self.assertFalse(os.path.exists(self.path("hk-2")))
        self.start({"session_id": "a/../b", "source": "startup", "cwd": self.repo.cwd, "permission_mode": "auto"})
        left = [n for n in os.listdir(self.repo.path(".git")) if n.startswith("agent_mode_")]
        self.assertEqual(left, [])


class SessionEndRemovesMode(ScriptCase):
    script = "agent-file.sh"

    def test_h_session_end_removes_it(self):
        gd = self.repo.path(".git")
        for sid in ("se-1", "se-2"):
            with open(os.path.join(gd, "agent_mode_%s" % sid), "w") as fh:
                fh.write("auto\n")
        r = self.repo.run("agent-file.sh", "session-end", "se-1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(os.path.join(gd, "agent_mode_se-1")))
        self.assertTrue(os.path.exists(os.path.join(gd, "agent_mode_se-2")))


class GuardRecordsMode(ScriptCase):
    """The SessionStart stdin has no permission_mode in practice; the PreToolUse hook (agent-guard.sh) does."""
    script = "agent-guard.sh"

    def payload(self, mode="auto", sid="gd-1", command="true"):
        d = {"hook_event_name": "PreToolUse", "session_id": sid, "tool_name": "Bash",
             "tool_input": {"command": command}}
        if mode is not None:
            d["permission_mode"] = mode
        return json.dumps(d)

    def guard(self, **kw):
        return self.repo.run("agent-guard.sh", stdin=self.payload(**kw))

    def path(self, sid="gd-1"):
        return os.path.join(self.repo.path(".git"), "agent_mode_%s" % sid)

    def read(self, sid="gd-1"):
        with open(self.path(sid)) as fh:
            return fh.read().strip()

    def test_k_writes_the_file(self):
        r = self.guard()
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        self.assertEqual(self.read(), "auto")

    def test_l_same_mode_not_rewritten(self):
        self.guard()
        os.utime(self.path(), (1000000000, 1000000000))
        self.guard()
        self.assertEqual(int(os.stat(self.path()).st_mtime), 1000000000)

    def test_m_new_mode_rewritten(self):
        self.guard(mode="auto")
        r = self.guard(mode="default")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        self.assertEqual(self.read(), "default")

    def test_n_no_mode_no_write_and_bad_sid(self):
        r = self.guard(mode=None)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        self.assertFalse(os.path.exists(self.path()))
        self.guard(sid="a.b")
        self.guard(sid="-x")
        left = [n for n in os.listdir(self.repo.path(".git")) if n.startswith("agent_mode_")]
        self.assertEqual(left, [])

    def test_o_python_path_same(self):
        # a Bash call that reaches the python part (orca terminal) records too, and decides as before
        r = self.guard(command="orca terminal list --json")
        self.assertIn(r.returncode, (0, 2))
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(self.read(), "auto")

    def test_p_end_to_end(self):
        self.repo.set_conf("permission_mode", "bypassPermissions")
        self.guard(mode="auto", sid="e2e-1")
        r = self.repo.run("agent-settings.sh", "pane-mode", env={"CLAUDE_CODE_SESSION_ID": "e2e-1"})
        self.assertEqual(r.stdout.strip(), "auto")
