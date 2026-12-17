"""pane-mode-cap: a new agent pane never gets a higher permission mode than the session that opens it.

CONTRACT
- agent-start.sh (SessionStart hook): hook stdin "permission_mode" + "session_id" (safe: letters, digits, _ -)
  both non-empty -> the mode, one word, in <git common dir>/agent_mode_<sid>. Else nothing written.
  Never an error, stdout unchanged.
- agent-settings.sh pane-mode: prints the owner's Permission mode setting, never capped at the opener's own
  mode (requirements/relay-verify.md 6, owner 2026-12-15: panes the CEO or a manager opens use his setting; the
  cap printed "auto (setting bypassPermissions, capped ...)" and opened auto panes). No stderr line.
  The own-mode file is still recorded (start, guard) and removed at session end.
- agent-file.sh session-end <sid> removes agent_mode_<sid>.
"""

import json
import shutil
import subprocess
import tempfile
import time
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import ScriptCase
import proccount as pc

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

    def test_a_the_setting_wins_over_a_lower_own_mode(self):
        # relay-verify 6: the cap bug (a bypassPermissions setting opened auto panes)
        r = self.pane("bypassPermissions", "auto")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "bypassPermissions")
        self.assertEqual(r.stderr, "")

    def test_b_equal_no_stderr(self):
        r = self.pane("bypassPermissions", "bypassPermissions")
        self.assertEqual(r.stdout.strip(), "bypassPermissions")
        self.assertEqual(r.stderr, "")

    def test_c_setting_above_default(self):
        r = self.pane("auto", "default")
        self.assertEqual((r.stdout.strip(), r.stderr), ("auto", ""))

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
        self.assertEqual(r.stdout.strip(), "bypassPermissions")    # relay-verify 6: the recorded mode no longer caps
        with open(os.path.join(self.repo.path(".git"), "agent_mode_e2e-1")) as fh:
            self.assertEqual(fh.read().strip(), "auto")             # the recording stays


def _git(*args, cwd=None):
    subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=x", *args], cwd=cwd, check=True,
                   capture_output=True)


class GuardModeEdges(ScriptCase):
    """fix order 2: dirs, layouts, subagents, rank word, resume, sweep."""
    script = "agent-guard.sh"

    def setUp(self):
        super().setUp()
        self.fx = tempfile.mkdtemp(prefix="pm-fx-")
        self.addCleanup(shutil.rmtree, self.fx, True)

    def payload(self, mode="plan", sid="ed-1", scwd=None, extra=None, command="true"):
        d = {"hook_event_name": "PreToolUse", "session_id": sid, "tool_name": "Bash",
             "tool_input": {"command": command}}
        if mode is not None:
            d["permission_mode"] = mode
        if scwd:
            d["cwd"] = scwd
        d.update(extra or {})
        return json.dumps(d)

    def run_guard(self, cwd, env=None, **kw):
        return self.repo.run("agent-guard.sh", cwd=cwd, stdin=self.payload(**kw), env=env, timeout=10)

    # MUST 1: no endless loop
    def test_relative_or_non_git_dirs_return_at_once(self):
        os.makedirs(os.path.join(self.fx, "proj", "sub"))
        for cdp in ("proj", ".", "proj/sub"):
            for cmd in ("true", "orca terminal list --json"):
                with self.subTest(dir=cdp, command=cmd):
                    t = time.time()
                    r = self.run_guard(self.fx, env={"CLAUDE_PROJECT_DIR": cdp}, command=cmd)
                    self.assertLess(time.time() - t, 3)
                    base = self.run_guard(self.fx, env={"CLAUDE_PROJECT_DIR": cdp}, command=cmd, mode=None)
                    self.assertEqual((r.returncode, r.stdout, r.stderr), (base.returncode, base.stdout, base.stderr))

    # MUST 2: main repo under a path with /worktrees/, linked worktree beside it
    def test_common_dir_through_commondir(self):
        main = os.path.join(self.fx, "worktrees", "mainrepo")
        wt = os.path.join(self.fx, "orcawt")
        os.makedirs(main)
        _git("init", "-q", cwd=main)
        _git("commit", "-q", "--allow-empty", "-m", "i", cwd=main)
        _git("worktree", "add", "-q", wt, cwd=main)
        self.run_guard(wt)
        self.assertEqual(open(os.path.join(main, ".git", "agent_mode_ed-1")).read().strip(), "plan")
        self.assertFalse(os.path.exists(os.path.join(self.fx, "agent_mode_ed-1")))

    def test_absolute_submodule_gitdir_without_commondir(self):
        gd = os.path.join(self.fx, "worktrees", "modules", "sm")
        proj = os.path.join(self.fx, "proj")
        os.makedirs(gd)
        os.makedirs(proj)
        with open(os.path.join(proj, ".git"), "w") as fh:
            fh.write("gitdir: %s\n" % gd)
        self.run_guard(proj)
        self.assertEqual(open(os.path.join(gd, "agent_mode_ed-1")).read().strip(), "plan")

    # s1: the stdin cwd comes first
    def test_stdin_cwd_beats_project_dir_and_pwd(self):
        a = os.path.join(self.fx, "a")
        b = os.path.join(self.fx, "b")
        for d in (a, b):
            os.makedirs(d)
            _git("init", "-q", cwd=d)
        self.run_guard(a, env={"CLAUDE_PROJECT_DIR": a}, scwd=b)
        self.assertTrue(os.path.exists(os.path.join(b, ".git", "agent_mode_ed-1")))
        self.assertFalse(os.path.exists(os.path.join(a, ".git", "agent_mode_ed-1")))

    # s2: a subagent's own event never overwrites the parent's file
    def test_agent_id_payload_is_skipped(self):
        gd = self.repo.path(".git")
        self.run_guard(self.repo.dir, mode="auto")
        self.run_guard(self.repo.dir, mode="plan", extra={"agent_id": "sub-1"})
        self.assertEqual(open(os.path.join(gd, "agent_mode_ed-1")).read().strip(), "auto")

    # s3: "manual" ranks like default
    def test_manual_ranks_with_default(self):
        self.repo.set_conf("permission_mode", "auto")
        with open(os.path.join(self.repo.path(".git"), "agent_mode_mn-1"), "w") as fh:
            fh.write("manual\n")
        r = self.repo.run("agent-settings.sh", "pane-mode", env={"CLAUDE_CODE_SESSION_ID": "mn-1"})
        self.assertEqual((r.stdout.strip(), r.stderr), ("auto", ""))   # relay-verify 6: no cap
        self.repo.set_conf("permission_mode", "plan")
        r = self.repo.run("agent-settings.sh", "pane-mode", env={"CLAUDE_CODE_SESSION_ID": "mn-1"})
        self.assertEqual((r.stdout.strip(), r.stderr), ("plan", ""))

    # s4 (relay-verify 6): resume launches with the setting, not the opener's lower own mode
    def test_resume_launches_with_the_setting(self):
        path = self.repo.make_worktree("alpha")
        self.repo.set_conf("permission_mode", "bypassPermissions")
        with open(os.path.join(self.repo.path(".git"), "agent_mode_rs-1"), "w") as fh:
            fh.write("auto\n")
        self.repo.set_worktree_lines([(path, "alpha", "working")])
        # resume-keeps-name (b58e4da): a relaunched pane is named from the record, here its open todo line
        with open(os.path.join(self.repo.dir, "agent_todo.txt"), "a") as fh:
            fh.write("%s | small | a task\n" % os.path.basename(path))
        self.repo.set_panes([])
        r = self.repo.run("agent-resume.sh", env={"CLAUDE_CODE_SESSION_ID": "rs-1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        calls = self.repo.create_calls()
        self.assertEqual(len(calls), 1, calls)
        command = calls[0][calls[0].index("--command") + 1]
        self.assertIn("--permission-mode bypassPermissions", command)
        self.assertNotIn("--permission-mode auto", command)

    # pane-mode-speed: the cap in agent-resume.sh starts no agent-settings.sh (nor bash/python3 for it)
    def test_resume_cap_starts_no_agent_settings_process(self):
        path = self.repo.make_worktree("alpha")
        self.repo.set_conf("permission_mode", "bypassPermissions")
        with open(os.path.join(self.repo.path(".git"), "agent_mode_rs-2"), "w") as fh:
            fh.write("auto\n")
        self.repo.set_worktree_lines([(path, "alpha", "working")])
        # resume-keeps-name (b58e4da): a relaunched pane is named from the record, here its open todo line
        with open(os.path.join(self.repo.dir, "agent_todo.txt"), "a") as fh:
            fh.write("%s | small | a task\n" % os.path.basename(path))
        self.repo.set_panes([])
        self.repo.stub_tool("pgrep", "#!/bin/bash\nexit 1\n")
        log = pc.count_starts(self.repo)
        pc.reset_starts(log)
        r = self.repo.run("agent-resume.sh", env={"CLAUDE_CODE_SESSION_ID": "rs-2"})
        self.assertEqual(r.returncode, 0, r.stderr)
        starts = pc.read_starts(log)
        self.assertEqual([s for s in starts if any("agent-settings" in a for a in s[1])], [], pc.summary(starts))
        calls = self.repo.create_calls()
        command = calls[0][calls[0].index("--command") + 1]
        self.assertIn("--permission-mode bypassPermissions", command)
        self.assertNotIn("--permission-mode auto", command)

    # s4: the 7-day sweep removes old agent_mode_*, keeps the current session's
    def test_sweep_removes_old_mode_files(self):
        gd = self.repo.path(".git")
        old = os.path.join(gd, "agent_mode_old-1")
        own = os.path.join(gd, "agent_mode_cur-1")
        for f in (old, own):
            with open(f, "w") as fh:
                fh.write("auto\n")
            os.utime(f, (time.time() - 8 * 86400,) * 2)
        self.assertOk(self.repo.run("agent-start.sh", env={"AGENT_ROLE": "task-manager"}, stdin=json.dumps(
            {"session_id": "cur-1", "source": "startup", "cwd": self.repo.cwd})))
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(own))

    # s4: with the setting equal to the session mode, the hook's stdout is the same with or without the field
    def test_g_stdout_identical_when_setting_is_auto(self):
        self.repo.set_conf("permission_mode", "auto")
        outs = []
        for sid, mode in (("so-1", "auto"), ("so-2", None)):
            d = {"session_id": sid, "source": "startup", "cwd": self.repo.cwd}
            if mode:
                d["permission_mode"] = mode
            r = self.repo.run("agent-start.sh", env={"AGENT_ROLE": "task-manager"}, stdin=json.dumps(d))
            self.assertEqual(r.returncode, 0, r.stderr)
            outs.append(r.stdout.replace("so-1", "SID").replace("so-2", "SID"))
        self.assertEqual(outs[0], outs[1])
