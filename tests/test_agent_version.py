"""Tests of bin/agent-version.sh: the stale plugin check, its hook, the retrain guard.

One class per feature. Older task contracts: git log -p of this file.
"""

import json
import os
import shutil
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import ScriptCase  # noqa: E402
from test_agent_estimate import EstimateCase, steady, NOW, version, TRAIN_ENV  # noqa: E402

CACHE_REL = (".claude", "plugins", "cache", "auto-pipeline", "auto-pipeline")
KEY = "auto-pipeline@auto-pipeline"
HOOK_COMMAND = '"${CLAUDE_PLUGIN_ROOT}"/bin/agent-version.sh hook'


class Versions:
    """Put the test's plugin copy into a version folder, with neighbours."""

    def cache_dir(self, config_dir=None):
        if config_dir:
            return os.path.join(config_dir, *CACHE_REL[1:])
        return os.path.join(self.repo.fake_home(), *CACHE_REL)

    def add_version(self, cache, name, with_start=True):
        folder = os.path.join(cache, name)
        os.makedirs(os.path.join(folder, "bin"), exist_ok=True)
        if with_start:
            with open(os.path.join(folder, "bin", "agent-start.sh"), "w") as fh:
                fh.write("#!/usr/bin/env bash\nexit 0\n")
            os.chmod(os.path.join(folder, "bin", "agent-start.sh"), 0o755)
        return folder

    def run_from(self, folder):
        """The plugin copy moves to `folder` (its name is the running version)."""
        os.makedirs(os.path.dirname(folder), exist_ok=True)
        shutil.move(self.repo.plugin, folder)
        self.repo.plugin = folder
        self.repo.plugin_bin = os.path.join(folder, "bin")
        return folder

    def stale_setup(self, running="0.34.1", newest="0.35.0", config_dir=None):
        cache = self.cache_dir(config_dir)
        os.makedirs(cache, exist_ok=True)
        self.run_from(os.path.join(cache, running))
        if newest and newest != running:
            self.add_version(cache, newest)
        return cache

    def ver(self, *args, env=None, stdin=None, cwd=None):
        return self.repo.run("agent-version.sh", *args, env=env or {},
                             stdin=stdin, cwd=cwd)


# ------------------------------------------------------------ 1: the check

class TestRunningDevCheckout(Versions, ScriptCase):
    """version-dev-checkout: `running` from a dev checkout (claude --plugin-dir) prints its plugin.json version."""
    script = "agent-version.sh"

    def dev_root(self, version="9.9.9", git=True):
        d = self.repo.plugin
        os.makedirs(os.path.join(d, ".claude-plugin"), exist_ok=True)
        with open(os.path.join(d, ".claude-plugin", "plugin.json"), "w") as fh:
            json.dump({"name": "auto-pipeline", "version": version}, fh)
        if git:
            env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
            for a in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "x"]):
                subprocess.run(["git", "-C", d] + a, env=env, check=True, capture_output=True)
        return d

    def test_a_dev_checkout_prints_its_version_with_a_marker(self):
        d = self.dev_root()
        sha = subprocess.run(["git", "-C", d, "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
        out = self.assertOk(self.ver("running"))
        self.assertTrue(out.startswith("9.9.9 (dev checkout "), out)
        self.assertIn(os.path.realpath(d), out)
        self.assertIn("@" + sha, out)

    def test_a_dev_checkout_without_git_still_prints(self):
        self.dev_root(git=False)
        out = self.assertOk(self.ver("running"))
        self.assertTrue(out.startswith("9.9.9 (dev checkout "), out)

    def test_a_cache_path_is_unchanged(self):
        self.stale_setup("0.34.1", None)
        self.assertEqual(self.assertOk(self.ver("running")), "0.34.1\n")

    def test_no_plugin_json_says_so_with_exit_1(self):
        r = self.ver("running")
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("no plugin version found", r.stderr)


class TestCheck(Versions, ScriptCase):
    script = "agent-version.sh"

    def test_older_than_installed_is_stale(self):
        cache = self.stale_setup("0.34.1", "0.35.0")
        r = self.ver("check")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "0.34.1\t0.35.0\t%s/0.35.0\n" % cache)

    def test_running_and_newest(self):
        cache = self.stale_setup("0.34.1", "0.35.0")
        self.assertEqual(self.assertOk(self.ver("running")), "0.34.1\n")
        self.assertEqual(self.assertOk(self.ver("newest")), "0.35.0\t%s/0.35.0\n" % cache)

    def test_the_newest_is_current(self):
        cache = self.stale_setup("0.35.0", None)
        self.add_version(cache, "0.34.1")
        self.add_version(cache, "0.26.1")
        r = self.ver("check")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (1, "", ""))

    def test_numeric_compare(self):
        cache = self.stale_setup("0.34.9", "0.34.10")
        r = self.ver("check")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "0.34.9\t0.34.10\t%s/0.34.10\n" % cache)

    def test_a_sha_folder_and_a_half_folder_never_count(self):
        cache = self.stale_setup("0.34.1", None)
        self.add_version(cache, "6a95022a8f9b")
        self.add_version(cache, "0.99.0", with_start=False)
        self.add_version(cache, "0.34.0")
        r = self.ver("check")
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertEqual(self.assertOk(self.ver("newest")), "0.34.1\t%s/0.34.1\n" % cache)

    def test_a_running_copy_outside_the_cache(self):
        cache = self.cache_dir()
        self.add_version(cache, "0.35.0")
        self.run_from(os.path.join(self.repo.base, "e2e", "0.34.9"))
        r = self.ver("check")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "0.34.9\t0.35.0\t%s/0.35.0\n" % cache)

    def test_a_running_copy_newer_than_the_cache(self):
        cache = self.cache_dir()
        self.add_version(cache, "0.35.0")
        self.run_from(os.path.join(self.repo.base, "e2e", "0.36.0"))
        r = self.ver("check")
        self.assertEqual((r.returncode, r.stdout), (1, ""))

    def test_a_repo_copy_is_never_stale(self):
        # the plugin folder of the fixture is named "plugin", like a repo bin/ copy
        self.add_version(self.cache_dir(), "0.35.0")
        r = self.ver("check")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (1, "", ""))
        r = self.ver("running")   # no plugin.json there: say so, never print empty (version-dev-checkout)
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("no plugin version found", r.stderr)

    def test_a_cloud_pack_is_never_stale(self):
        self.add_version(self.cache_dir(), "0.35.0")
        self.run_from(os.path.join(self.repo.dir, ".claude", "auto-pipeline"))
        r = self.ver("check")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (1, "", ""))

    def test_no_cache_folder_is_silent(self):
        self.run_from(os.path.join(self.repo.base, "e2e", "0.34.1"))
        r = self.ver("check")   # no fake home: CLAUDE_CONFIG_DIR points nowhere
        self.assertEqual((r.returncode, r.stdout, r.stderr), (1, "", ""))
        self.assertEqual(self.assertOk(self.ver("newest")), "")

    def test_claude_config_dir_wins(self):
        conf = os.path.join(self.repo.base, "conf")
        cache = self.stale_setup("0.34.1", "0.35.0", config_dir=conf)
        r = self.ver("check", env={"CLAUDE_CONFIG_DIR": conf})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "0.34.1\t0.35.0\t%s/0.35.0\n" % cache)

    def test_a_bad_argument(self):
        for args in ((), ("nope",)):
            with self.subTest(args=args):
                r = self.ver(*args)
                self.assertEqual(r.returncode, 2)
                self.assertIn("usage", r.stderr.lower())
                self.assertEqual(r.stdout, "")


# ------------------------------------------------------------ 2: the hook

class TestHook(Versions, ScriptCase):
    script = "agent-version.sh"

    def payload(self, sid="s-1", cwd=None, prompt="hello"):
        data = {"transcript_path": "/tmp/none.jsonl", "cwd": cwd or self.repo.cwd,
                "permission_mode": "auto", "hook_event_name": "UserPromptSubmit",
                "prompt": prompt}
        if sid is not None:
            data["session_id"] = sid
        return json.dumps(data)

    def hook(self, stdin, env=None, cwd=None):
        r = self.ver("hook", stdin=stdin, env=env, cwd=cwd)
        self.assertOk(r)
        self.assertEqual(r.stderr, "", r.stderr)
        return r.stdout

    def line(self, cache, sid="s-1", running="0.34.1", newest="0.35.0"):
        tail = "(no restart; only if this line comes back: claude --resume %s)." % sid if sid else "(no restart; only if this line comes back: claude --resume)."
        return ("STALE PLUGIN: this session runs %s, %s is installed. Call %s/%s/bin/... for "
                "every script and in every subagent brief. Type /reload-plugins at the next "
                "quiet point %s Rule: rules/traps.md (W16).\n" % (running, newest, cache, newest, tail))

    def test_stale_prints_one_line(self):
        cache = self.stale_setup()
        self.assertEqual(self.hook(self.payload()), self.line(cache))

    def test_once_per_session(self):
        cache = self.stale_setup()
        self.assertEqual(self.hook(self.payload()), self.line(cache))
        self.assertEqual(self.hook(self.payload(prompt="again")), "")
        self.assertEqual(self.hook(self.payload(prompt="and again")), "")

    def test_another_session_is_told(self):
        cache = self.stale_setup()
        self.hook(self.payload("s-1"))
        self.assertEqual(self.hook(self.payload("s-2")), self.line(cache, "s-2"))

    def test_a_newer_install_is_told_again(self):
        cache = self.stale_setup()
        self.hook(self.payload())
        self.add_version(cache, "0.36.0")
        self.assertEqual(self.hook(self.payload()), self.line(cache, newest="0.36.0"))
        self.assertEqual(self.hook(self.payload()), "")

    def test_the_marker_lives_in_the_git_dir(self):
        self.stale_setup()
        before = subprocess.run(["git", "-C", self.repo.dir, "status", "--porcelain"],
                                capture_output=True, text=True).stdout
        self.hook(self.payload())
        marker = self.repo.path(".git", "agent_stale_s-1")
        self.assertTrue(os.path.isfile(marker), "no marker at %s" % marker)
        with open(marker) as fh:
            self.assertEqual(fh.read().strip(), "0.35.0")
        after = subprocess.run(["git", "-C", self.repo.dir, "status", "--porcelain"],
                               capture_output=True, text=True).stdout
        self.assertEqual(after, before)

    def test_a_worktree_finds_the_project(self):
        cache = self.stale_setup()
        wt = self.repo.detach_scripts_to_worktree()
        self.assertEqual(self.hook(self.payload(cwd=wt), cwd=wt), self.line(cache))

    def test_session_id_from_the_environment(self):
        cache = self.stale_setup()
        out = self.hook(self.payload(sid=None), env={"CLAUDE_CODE_SESSION_ID": "s-env"})
        self.assertEqual(out, self.line(cache, "s-env"))
        self.assertEqual(self.hook(self.payload(sid=None), env={"CLAUDE_CODE_SESSION_ID": "s-env"}), "")

    def test_no_session_id_at_all(self):
        cache = self.stale_setup()
        self.assertEqual(self.hook(self.payload(sid=None)), self.line(cache, None))
        leftovers = [n for n in os.listdir(self.repo.path(".git")) if n.startswith("agent_stale_")]
        self.assertEqual(leftovers, [])

    def test_bad_stdin_never_breaks(self):
        cache = self.stale_setup()
        for stdin in ("", "not json", "{"):
            with self.subTest(stdin=stdin):
                out = self.hook(stdin)
                self.assertIn(out, ("", self.line(cache, None)))

    def test_a_repo_not_set_up_is_silent(self):
        self.stale_setup()
        os.remove(self.repo.path("agent_todo.txt"))   # settings-configure: the set-up mark
        self.assertEqual(self.hook(self.payload()), "")

    def test_current_is_silent_and_cheap(self):
        cache = self.stale_setup("0.35.0", None)
        self.add_version(cache, "0.34.1")
        log = os.path.join(self.repo.base, "python.log")
        self.repo.stub_tool("python3", "#!/usr/bin/env bash\necho called >> %s\nexit 1\n" % log)
        t = time.time()
        out = self.hook(self.payload())
        self.assertLess(time.time() - t, 2.0)
        self.assertEqual(out, "")
        self.assertFalse(os.path.exists(log), "python3 was started on the not-stale path")
        leftovers = [n for n in os.listdir(self.repo.path(".git")) if n.startswith("agent_stale_")]
        self.assertEqual(leftovers, [])

    def test_a_repo_copy_is_silent(self):
        self.add_version(self.cache_dir(), "0.35.0")
        self.assertEqual(self.hook(self.payload()), "")


# ------------------------------------------------------------ 4: the auto reload (auto-reload-plugins)

class TestAutoReload(Versions, ScriptCase):
    """The hook starts agent-reload.sh self in an Orca pane; the stub orca never reaches a real pane."""
    script = "agent-version.sh"
    HANDLE = "term_fake0001"

    def setUp(self):
        super().setUp()
        from test_agent_reload import RELOAD_STUB, EMPTY_BOX, RELOADED, tail_json
        self.repo.stub_tool("orca", RELOAD_STUB)
        os.makedirs(self.repo.orca_dir, exist_ok=True)
        for name, lines in (("read.json", EMPTY_BOX), ("read_after.json", RELOADED)):
            with open(os.path.join(self.repo.orca_dir, name), "w") as fh:
                fh.write(tail_json(lines))
        self.addCleanup(self.kill_waiters)

    def pidfiles(self):
        import glob
        return glob.glob(self.repo.path(".git", "agent_reload_*.pid"))

    def kill_waiters(self):
        import signal
        for pf in self.pidfiles():
            try:
                with open(pf) as fh:
                    os.kill(int(fh.read().strip()), signal.SIGTERM)
            except (OSError, ValueError):
                pass

    def wait_ended(self, secs=15):
        end = time.time() + secs
        while time.time() < end:
            if not self.pidfiles():
                return
            time.sleep(0.1)
        self.fail("the waiter did not end")

    def env(self, **extra):
        env = {"ORCA_TERMINAL_HANDLE": self.HANDLE, "AGENT_RELOAD_TRIES": "2", "AGENT_RELOAD_SLEEP": "0.2",
               "AGENT_RELOAD_CONFIRM_SLEEP": "0", "AGENT_RELOAD_WAIT_MS": "5000", "AGENT_RELOAD_SETTLE": "0"}
        env.update(extra)
        return env

    def payload(self, sid="s-1", prompt="hello"):
        return json.dumps({"session_id": sid, "cwd": self.repo.cwd, "prompt": prompt,
                           "hook_event_name": "UserPromptSubmit"})

    def hook(self, sid="s-1", env=None):
        t = time.time()
        r = self.ver("hook", stdin=self.payload(sid), env=self.env() if env is None else env)
        self.assertOk(r)
        self.assertEqual(r.stderr, "")
        self.assertLess(time.time() - t, 3.0)
        return r.stdout

    def kinds(self):
        return [" ".join(c[:2]) for c in self.repo.calls()]

    def marker(self, sid="s-1"):
        return self.repo.path(".git", "agent_stale_%s.reload" % sid)

    def wait_marker(self, secs=15):
        end = time.time() + secs
        while time.time() < end:
            if os.path.exists(self.marker()):
                return
            time.sleep(0.1)
        self.fail("no reload marker")

    def test_7_stale_in_orca_says_it_reloads_itself_and_starts_the_waiter(self):
        cache = self.stale_setup()
        out = self.hook()
        self.assertEqual(out, (
            "STALE PLUGIN: this session runs 0.34.1, 0.35.0 is installed. Call %s/0.35.0/bin/... for every "
            "script and in every subagent brief. This session reloads itself at the next idle point: type "
            "nothing, no restart. Rule: rules/traps.md (W16).\n" % cache))
        self.wait_ended()
        self.assertEqual(self.kinds().count("terminal wait"), 1, self.repo.calls())
        self.assertEqual(self.kinds().count("terminal send"), 1, self.repo.calls())

    def test_7b_outside_orca_the_human_types_it(self):
        self.stale_setup()
        out = self.hook(env={})
        self.assertIn("Type /reload-plugins at the next quiet point", out)
        self.assertNotIn("reloads itself", out)
        self.assertEqual(self.repo.calls(), [])

    def test_7c_not_stale_starts_nothing(self):
        cache = self.stale_setup("0.35.0", None)
        self.add_version(cache, "0.34.1")
        self.assertEqual(self.hook(), "")
        self.assertEqual(self.repo.calls(), [])
        self.assertEqual(self.pidfiles(), [])

    def test_7d_the_same_version_starts_one_waiter_only(self):
        self.stale_setup()
        self.hook()
        self.wait_ended()
        self.hook()
        self.hook()
        self.assertEqual(self.kinds().count("terminal wait"), 1, self.repo.calls())

    def test_8_a_reload_that_did_not_take_is_told_once(self):
        self.stale_setup()
        self.hook()
        self.wait_marker()
        self.wait_ended()
        with open(self.marker()) as fh:
            self.assertEqual(fh.read().split()[0], "0.35.0")
        self.assertEqual(self.hook(), "STALE PLUGIN: the auto reload to 0.35.0 did not take: restart with "
                                      "claude --resume s-1. Rule: rules/traps.md (W16).\n")
        self.assertEqual(self.hook(), "")
        self.assertEqual(self.hook(), "")

    def did_not_run(self, reason):
        return ("STALE PLUGIN: the auto reload to 0.35.0 did not run (%s): type /reload-plugins at the next "
                "quiet point. Rule: rules/traps.md (W16).\n" % reason)

    def test_8d_a_failed_wait_is_told_once(self):
        with open(os.path.join(self.repo.orca_dir, "wait_fail"), "w") as fh:
            fh.write("1")
        self.stale_setup()
        self.hook()
        self.wait_ended()
        calls = len(self.repo.calls())
        self.assertEqual(self.hook(), self.did_not_run("orca wait failed: timeout"))
        self.assertEqual(self.hook(), "")
        self.assertEqual(self.hook(), "")
        self.assertEqual(len(self.repo.calls()), calls, "no new waiter")

    def test_8e_giving_up_is_told_once(self):
        from test_agent_reload import TYPED_BOX, tail_json
        with open(os.path.join(self.repo.orca_dir, "read.json"), "w") as fh:
            fh.write(tail_json(TYPED_BOX))
        self.stale_setup()
        self.hook(env=self.env(AGENT_RELOAD_TRIES="1"))
        self.wait_ended()
        self.assertEqual(self.hook(), self.did_not_run("input box not empty"))
        self.assertEqual(self.hook(), "")

    def test_8f_no_longer_stale_is_not_a_failure(self):
        self.stale_setup()
        self.hook()
        self.wait_ended()
        self.assertFalse(os.path.exists(self.marker()) and open(self.marker()).read().startswith("fail"))

    def test_8c_a_newer_install_starts_over(self):
        cache = self.stale_setup()
        self.hook()
        self.wait_marker()
        self.wait_ended()
        self.add_version(cache, "0.36.0")
        out = self.hook()
        self.assertIn("0.36.0 is installed", out)
        self.assertIn("reloads itself", out)
        self.assertFalse(os.path.exists(self.marker()) and "0.35.0" in open(self.marker()).read())
        self.wait_ended()


# ------------------------------------------------------------ 3: start text

class TestStartText(Versions, ScriptCase):
    script = "agent-start.sh"

    def installed(self, entries, raw=None):
        folder = os.path.join(self.repo.fake_home(), ".claude", "plugins")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "installed_plugins.json"), "w") as fh:
            if raw is not None:
                fh.write(raw)
            else:
                json.dump({"version": 2, "plugins": {KEY: entries}}, fh, indent=2)

    def entry(self, scope, ver, path=None):
        e = {"scope": scope, "version": ver,
             "installPath": "/x/cache/auto-pipeline/auto-pipeline/%s" % ver}
        if path:
            e["projectPath"] = path
        return e

    def start(self, env=None, cwd=None):
        return self.assertOk(self.repo.run("agent-start.sh", env=env or {}, cwd=cwd))

    # settings-configure / plugin-scope-sync (owner 3A 2026-11-25): the start now runs
    # `claude plugin update` for a stale scope of this folder (agent_update.py sync), every
    # role; the claude stub of the test fixture logs the call. Was: an OLD PLUGIN line.
    def sync_lines(self, out):
        return [l for l in out.splitlines() if l.startswith(("updated ", "STALE SCOPE:", "OLD PLUGIN:"))]

    def updates(self):
        return [c for c in self.repo.claude_calls() if c["args"][:2] == ["plugin", "update"]]

    def setUp(self):
        super().setUp()
        # the running plugin is the newest installed: a cache folder with its plugin.json
        self.cache = self.stale_setup("0.35.0", None)
        os.makedirs(os.path.join(self.repo.plugin, ".claude-plugin"), exist_ok=True)
        with open(os.path.join(self.repo.plugin, ".claude-plugin", "plugin.json"), "w") as fh:
            json.dump({"name": "auto-pipeline", "version": "0.35.0"}, fh)

    def test_an_old_project_scope(self):
        self.installed([self.entry("project", "0.32.0", self.repo.dir),
                        self.entry("user", "0.35.0")])
        self.assertEqual(self.sync_lines(self.start()),
                         ["updated project %s: 0.32.0 -> 0.35.0, Orca sessions reload themselves at their next idle point; elsewhere type /reload-plugins" % self.repo.dir])
        self.assertEqual([c["args"][-1] for c in self.updates()], ["project"])

    def test_an_old_user_scope(self):
        self.installed([self.entry("user", "0.34.1")])
        self.assertEqual(self.sync_lines(self.start()), ["updated user: 0.34.1 -> 0.35.0, Orca sessions reload themselves at their next idle point; elsewhere type /reload-plugins"])

    def test_both_old(self):
        self.installed([self.entry("user", "0.34.1"),
                        self.entry("project", "0.32.0", self.repo.dir)])
        self.assertEqual(sorted(self.sync_lines(self.start())),
                         sorted(["updated user: 0.34.1 -> 0.35.0, Orca sessions reload themselves at their next idle point; elsewhere type /reload-plugins",
                                 "updated project %s: 0.32.0 -> 0.35.0, Orca sessions reload themselves at their next idle point; elsewhere type /reload-plugins" % self.repo.dir]))

    def test_a_local_scope(self):
        self.installed([self.entry("local", "0.31.0", self.repo.dir)])
        self.assertEqual(self.sync_lines(self.start()),
                         ["updated local %s: 0.31.0 -> 0.35.0, Orca sessions reload themselves at their next idle point; elsewhere type /reload-plugins" % self.repo.dir])

    def test_a_worktree_entry_counts_from_inside_it(self):
        wt = self.repo.detach_scripts_to_worktree()
        self.installed([self.entry("project", "0.29.0", wt)])
        self.assertEqual(self.sync_lines(self.start(cwd=wt)),
                         ["updated project %s: 0.29.0 -> 0.35.0, Orca sessions reload themselves at their next idle point; elsewhere type /reload-plugins" % os.path.realpath(wt)])

    def test_current_entries_and_a_gone_folder_say_nothing(self):
        gone = os.path.join(self.repo.base, "gone-folder")
        self.installed([self.entry("project", "0.32.0", gone),
                        self.entry("project", "0.35.0", self.repo.dir),
                        self.entry("user", "0.35.0")])
        self.assertEqual(self.sync_lines(self.start()), [])
        self.assertEqual(self.updates(), [])

    def test_the_scope_of_another_repo_is_updated_too(self):
        # auto-update-stalled: a release reaches EVERY installed scope, not only the repo whose session starts
        other = self.repo.make_project("other")
        self.installed([self.entry("project", "0.32.0", other),
                        self.entry("user", "0.35.0")])
        self.assertEqual(self.sync_lines(self.start()),
                         ["updated project %s: 0.32.0 -> 0.35.0, Orca sessions reload themselves at their next idle point; elsewhere type /reload-plugins" % os.path.realpath(other)])
        self.assertEqual(os.path.realpath(self.updates()[0]["cwd"]), os.path.realpath(other))

    def test_a_broken_or_missing_file_says_nothing(self):
        self.assertEqual(self.sync_lines(self.start()), [])
        self.installed(None, raw="{not json")
        self.assertEqual(self.sync_lines(self.start()), [])

    def test_a_spawned_agent_syncs_its_own_folder_too(self):
        self.installed([self.entry("project", "0.32.0", self.repo.dir)])
        out = self.start({"AGENT_ROLE": "task-manager"})
        self.assertEqual(self.sync_lines(out),
                         ["updated project %s: 0.32.0 -> 0.35.0, Orca sessions reload themselves at their next idle point; elsewhere type /reload-plugins" % self.repo.dir])

    def test_the_scopes_cli_is_gone(self):
        r = self.ver("scopes", self.repo.dir)
        self.assertNotEqual(r.returncode, 0)


# ------------------------------------------------------------ 4: old-writer guard

class TestRetrainGuard(Versions, EstimateCase):
    script = "agent-file.sh"

    SKIP = "retrain skipped: 0.34.1 is older than installed 0.35.0"

    def setUp(self):
        super().setUp()
        if not os.path.exists(os.path.join(ROOT, "bin", "agent-version.sh")):
            self.fail("bin/agent-version.sh does not exist yet. Write it.")

    def todo(self, name="t-new"):
        self.write("agent_todo.txt", "%s | big | one shell script | est 50m | opened 2026-10-05 15:00 | by main\n" % name)

    def done(self, name="t-new"):
        return self.assertOk(self.af("todo", "done", name, "--work", "25", "--wait", "0",
                                     "--lane", "full", "--mock", "no", "--type", "script"))

    def test_retrain_is_skipped_when_stale(self):
        self.stale_setup()
        self.completed(steady(30))
        for args in ((), ("--force",)):
            with self.subTest(args=args):
                out = self.assertOk(self.af("retrain", *args))
                self.assertEqual(self.lines(out), [self.SKIP])
                self.assertIsNone(self.model_text())

    def test_an_existing_model_is_untouched(self):
        self.stale_setup()
        self.completed(steady(40))
        self.model(versions=[version()])
        before = self.model_text()
        out = self.assertOk(self.af("retrain", "--force"))
        self.assertEqual(self.lines(out), [self.SKIP])
        self.assertEqual(self.model_text(), before)

    def git_dir(self, *parts):
        return os.path.join(self.repo.dir, ".git", *parts)

    def test_todo_done_still_works_and_trains_nothing(self):
        # estimate-runner-cheap: todo done only appends the record; the guard lives in the daily training
        self.stale_setup()
        self.completed(steady(29))
        self.todo()
        out = self.done()
        self.assertIn("todo done: t-new", out)
        self.assertNotIn("retrain", out)
        self.assertEqual(self.verdicts(out), [])
        self.assertFalse(os.path.exists(self.git_dir("agent_estimate.log")))
        self.assertIsNone(self.model_text())
        self.assertIn(" | t-new | ", self.repo.read("agent_completed.txt"))
        self.assertEqual(self.repo.read("agent_todo.txt").strip(), "")

    def test_the_daily_training_prints_the_skip(self):
        self.stale_setup()
        self.completed(steady(30))
        out = self.assertOk(self.repo.run("agent-file.sh", "estimate-train", "--force",
                                          env=dict(TRAIN_ENV, AGENT_FAKE_NOW=NOW)))
        self.assertIn(self.SKIP, self.lines(out))
        self.assertEqual(self.verdicts(out), [])
        self.assertIsNone(self.model_text())

    def test_the_newest_still_retrains(self):
        self.stale_setup("0.35.0", None)
        self.add_version(self.cache_dir(), "0.34.1")
        self.completed(steady(30))
        out = self.assertOk(self.af("retrain"))
        self.assertNotIn("retrain skipped", out)
        self.assertEqual(self.model_json()["current"], 1)

    def test_a_repo_copy_still_retrains(self):
        self.add_version(self.cache_dir(), "0.35.0")
        self.completed(steady(30))
        out = self.assertOk(self.af("retrain"))
        self.assertNotIn("retrain skipped", out)
        self.assertEqual(self.model_json()["current"], 1)

    def test_no_version_script_still_retrains(self):
        self.stale_setup()
        os.remove(os.path.join(self.repo.plugin_bin, "agent-version.sh"))
        self.completed(steady(30))
        out = self.assertOk(self.af("retrain"))
        self.assertNotIn("retrain skipped", out)
        self.assertEqual(self.model_json()["current"], 1)


# ------------------------------------------------------------ 5: rule, docs, release


if __name__ == "__main__":
    unittest.main()
