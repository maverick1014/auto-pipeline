"""Tests of the /auto-pipeline:update skill and bin/agent-update.sh (EXAMPLES TEST of update-skill).

A stub `claude` sits first on PATH (it logs every call; what it does comes from files in its folder), the plugin
cache is a fake one under $CLAUDE_CONFIG_DIR, agent-reload.sh is a stub and `ps` is a stub. No test calls the real
`claude plugin` command, the real orca or a real pane.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

CLAUDE_STUB = r"""#!/usr/bin/env bash
printf '%s | %s\n' "$*" "$(pwd -P)" >> "$STUB_DIR/claude.log"
case "$1 $2" in
  "plugin marketplace")
    if [ -f "$STUB_DIR/market_fail" ]; then echo "network down: could not fetch" >&2; exit 1; fi
    exit 0;;
  "plugin update")
    if [ -f "$STUB_DIR/update_fail" ]; then echo "no such plugin" >&2; exit 1; fi
    if [ -f "$STUB_DIR/new_version" ]; then
      v=$(cat "$STUB_DIR/new_version")
      c="$CLAUDE_CONFIG_DIR/plugins/cache/auto-pipeline/auto-pipeline/$v"
      mkdir -p "$c/bin"; : > "$c/bin/agent-start.sh"
      python3 - "$CLAUDE_CONFIG_DIR/plugins/installed_plugins.json" "$v" "$5" "$(pwd -P)" <<'PY'
import json, os, sys
f, v, scope, cwd = sys.argv[1:5]
d = json.load(open(f))
for e in d["plugins"]["auto-pipeline@auto-pipeline"]:
    if e["scope"] == scope and (scope == "user" or os.path.realpath(e["projectPath"]) == cwd):
        e["version"] = v
json.dump(d, open(f, "w"))
PY
    fi
    exit 0;;
esac
exit 0
"""

RELOAD_STUB = r"""#!/usr/bin/env bash
printf 'reload %s handle=%s sid=%s\n' "$*" "${ORCA_TERMINAL_HANDLE:-}" "${AGENT_RELOAD_SID:-}" >> "$STUB_DIR/reload.log"
if [ -z "${ORCA_TERMINAL_HANDLE:-}" ]; then echo "RELOAD: not in an Orca pane: type /reload-plugins"; exit 1; fi
echo "RELOAD: waiting for the next idle point"; exit 0
"""

PS_STUB = r"""#!/usr/bin/env bash
# BSD ps: -u <uid> together with eww is refused. Answers come from files in $STUB_DIR:
#   lstart_<pid> (the start time of a live pid; no file = the real ps: a gone pid), env_<pid> (that pid's own
#   environment row), ps.out (the rows of the full scan `ps eww -x`), ps_fail (the full scan fails)
for a in "$@"; do
  if [ "$a" = "-u" ]; then echo "ps: illegal option combination: -u with eww" >&2; exit 1; fi
done
pid=""; prev=""; for a in "$@"; do [ "$prev" = "-p" ] && pid=$a; prev=$a; done
case "$*" in
  *lstart=*) if [ -f "$STUB_DIR/lstart_$pid" ]; then
               # the file holds the UTC time; without TZ=UTC the stub answers in local time (+08), like a real ps
               if [ "${TZ:-}" = UTC ]; then cat "$STUB_DIR/lstart_$pid"; else echo "Thu Dec 17 13:59:52 2026"; fi; exit 0; fi
             exec /bin/ps "$@";;
  *"-p "*) [ -f "$STUB_DIR/env_$pid" ] && cat "$STUB_DIR/env_$pid"; exit 0;;
esac
[ -f "$STUB_DIR/ps_fail" ] && { echo "ps: boom" >&2; exit 1; }
[ -f "$STUB_DIR/ps.out" ] && cat "$STUB_DIR/ps.out"
echo "999 /bin/ps eww -x -o pid=,args= CLAUDE_CODE_SESSION_ID=sess-psself ORCA_TERMINAL_HANDLE=term_psself"
exit 0
"""


class UpdateCase(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="upd-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = os.path.join(self.tmp, "cfg")
        self.stub = os.path.join(self.tmp, "stub")
        self.repo = os.path.realpath(os.path.join(self.tmp, "repo"))
        os.makedirs(self.stub)
        cache = os.path.join(self.cfg, "plugins", "cache", "auto-pipeline", "auto-pipeline")
        self.old = os.path.join(cache, "0.1.0")
        os.makedirs(os.path.join(self.old, "bin"))
        for name in ("agent-update.sh", "agent-version.sh", "agent-roots.sh", "agent_update.py", "agent_conf.py", "agent_ceo_registry.py",
                     "agent_owner_order.py", "agent_ceo.py"):
            shutil.copy(os.path.join(ROOT, "bin", name), os.path.join(self.old, "bin", name))
        self.write(os.path.join(self.old, "bin", "agent-start.sh"), "")
        self.write(os.path.join(self.old, "bin", "agent-reload.sh"), RELOAD_STUB)
        self.write(os.path.join(self.stub, "claude"), CLAUDE_STUB)
        self.write(os.path.join(self.stub, "ps"), PS_STUB)
        self.write(os.path.join(self.stub, "new_version"), "0.2.0")
        os.makedirs(self.repo)
        self.installed([{"scope": "user", "version": "0.1.0"}])
        git = ["git", "-C", self.repo]
        subprocess.run(git + ["init", "-q"], check=True)
        self.write(os.path.join(self.repo, "agent_todo.txt"), "")
        self.gitdir = os.path.join(self.repo, ".git")

    def installed(self, entries):
        os.makedirs(os.path.join(self.cfg, "plugins"), exist_ok=True)
        with open(os.path.join(self.cfg, "plugins", "installed_plugins.json"), "w") as fh:
            json.dump({"version": 2, "plugins": {"auto-pipeline@auto-pipeline": entries}}, fh)

    def write(self, path, text):
        with open(path, "w") as fh:
            fh.write(text)
        if not text.startswith("#!"):
            return
        os.chmod(path, 0o755)

    def run_update(self, *args, orca=False, env=None):
        e = dict(os.environ)
        for k in ("ORCA_TERMINAL_HANDLE", "AGENT_ROLE", "CLAUDE_CODE_SESSION_ID", "CLAUDE_PROJECT_DIR"):
            e.pop(k, None)
        e.update(CLAUDE_CONFIG_DIR=self.cfg, STUB_DIR=self.stub, HOME=self.tmp,
                 PATH=self.stub + os.pathsep + e["PATH"])
        # the caller's claude pid: the seam, honoured only under AGENT_TESTING=1 with a registry under the temp folder (be_ceo)
        e.update(AGENT_TESTING="1", AGENT_FAKE_CLAUDE_PID=str(os.getpid()))
        if orca:
            e["ORCA_TERMINAL_HANDLE"] = "term_me"
            self.write(os.path.join(self.stub, "orca"), "#!/usr/bin/env bash\nexit 0\n")
        e.update(env or {})
        sid = e.get("CLAUDE_CODE_SESSION_ID", "")
        if "all" in args and sid and sid not in self.no_own_file and not self.has_file(sid):
            self.session(9500 + len(os.listdir(os.path.join(self.cfg, "sessions"))) if os.path.isdir(os.path.join(self.cfg, "sessions")) else 9500,
                         sid, child=False)
        return subprocess.run(["bash", os.path.join(self.old, "bin", "agent-update.sh")] + list(args),
                              cwd=self.repo, env=e, capture_output=True, text=True, timeout=60)

    no_own_file = ()

    def has_file(self, sid):
        d = os.path.join(self.cfg, "sessions")
        if not os.path.isdir(d):
            return False
        for n in os.listdir(d):
            try:
                with open(os.path.join(d, n)) as fh:
                    if json.load(fh).get("sessionId") == sid:
                        return True
            except Exception:
                pass
        return False

    def log(self, name):
        p = os.path.join(self.stub, name)
        if not os.path.exists(p):
            return ""
        with open(p) as fh:
            return fh.read()


class TestUpdate(UpdateCase):

    def test_an_update_prints_old_and_new(self):
        r = self.run_update(orca=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("auto-pipeline 0.1.0 -> 0.2.0", r.stdout)
        self.assertEqual(self.log("claude.log").splitlines(),
                         ["plugin marketplace update auto-pipeline | " + os.path.realpath(self.repo),
                          "plugin update auto-pipeline@auto-pipeline --scope user | " + os.path.realpath(self.repo)])
        self.assertIn("reload self handle=term_me", self.log("reload.log"))
        self.assertIn("init-on-upgrade", r.stdout)

    def test_already_newest_is_said_once(self):
        os.remove(os.path.join(self.stub, "new_version"))
        r = self.run_update(orca=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.count("already newest 0.1.0"), 1)
        self.assertNotIn("->", r.stdout)
        self.assertEqual(self.log("reload.log"), "")

    def test_a_failing_marketplace_update_prints_its_cause(self):
        self.write(os.path.join(self.stub, "market_fail"), "x")
        r = self.run_update(orca=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("marketplace update failed: network down: could not fetch", r.stdout)
        self.assertNotIn("plugin update", self.log("claude.log"))
        self.assertNotIn("->", r.stdout)

    def test_a_failing_plugin_update_prints_its_cause(self):
        self.write(os.path.join(self.stub, "update_fail"), "x")
        r = self.run_update(orca=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("plugin update failed: scope user: failed: no such plugin", r.stdout)

    def test_outside_orca_prints_the_reload_step(self):
        r = self.run_update()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("auto-pipeline 0.1.0 -> 0.2.0", r.stdout)
        self.assertIn("not in Orca: type /reload-plugins", r.stdout)

    def test_no_claude_cli_is_said(self):
        os.remove(os.path.join(self.stub, "claude"))
        r = self.run_update(env={"PATH": "/usr/bin:/bin"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("claude CLI not found", r.stdout)

    def test_a_bad_argument_is_usage(self):
        r = self.run_update("nope")
        self.assertEqual(r.returncode, 2)


class TestUpdateAll(UpdateCase):

    START = "Thu Dec 17 05:59:52 2026"

    def session(self, pid, sid, handle="", cwd=None, version="0.1.0", child=True, live=True, proc_start=None):
        """A Claude session as Claude Code records it: sessions/<pid>.json, the pid's start time, its own env row,
        and (child=True) a child process row that carries the plugin version."""
        os.makedirs(os.path.join(self.cfg, "sessions"), exist_ok=True)
        with open(os.path.join(self.cfg, "sessions", "%d.json" % pid), "w") as fh:
            json.dump({"pid": pid, "sessionId": sid, "cwd": cwd or self.repo,
                       "procStart": proc_start or self.START}, fh)
        if live:
            self.write(os.path.join(self.stub, "lstart_%d" % pid), self.START + "\n")
        row = "%d claude ORCA_TERMINAL_HANDLE=%s" % (pid, handle) if handle else "%d claude" % pid
        self.write(os.path.join(self.stub, "env_%d" % pid), row + "\n")
        if child:
            self.child_row(pid + 1, sid, version)

    def child_row(self, pid, sid, version="0.1.0"):
        row = "%d bash CLAUDE_CODE_SESSION_ID=%s" % (pid, sid)
        if version:
            row += " CLAUDE_PLUGIN_ROOT=%s/plugins/cache/auto-pipeline/auto-pipeline/%s" % (self.cfg, version)
        with open(os.path.join(self.stub, "ps.out"), "a") as fh:
            fh.write(row + "\n")

    def be_ceo(self, sid):
        sys.path.insert(0, os.path.join(ROOT, "bin"))
        import agent_ceo_registry as reg
        os.makedirs(os.path.join(self.tmp, ".auto-pipeline"), exist_ok=True)
        with open(os.path.join(self.tmp, ".auto-pipeline", "ceo.json"), "w") as fh:
            json.dump({"repo": "x", "session": sid, "pid": os.getpid(), "pid_start": reg.lstart(os.getpid())}, fh)

    def test_all_lists_a_live_old_session_outside_orca(self):
        self.session(4001, "sess-aaa")
        r = self.run_update("all")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("session sess-aaa (running 0.1.0): no Orca pane found for it: in that session type /reload-plugins", r.stdout)

    def test_a_live_session_with_no_child_rows_is_found_from_its_file(self):
        self.session(4003, "sess-quiet", child=False)
        r = self.run_update("all")
        self.assertIn("session sess-quiet (version unknown)", r.stdout)

    def test_all_reloads_an_orca_session_with_its_own_handle_and_sid(self):
        self.session(4005, "sess-bbb", "term_other")
        r = self.run_update("all", orca=True, env={"CLAUDE_CODE_SESSION_ID": "sess-me"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("session sess-bbb (running 0.1.0), Orca term_other: reload queued", r.stdout)
        self.assertIn("handle=term_other sid=sess-bbb", self.log("reload.log"))

    def test_an_orphan_row_whose_claude_pid_is_gone_is_ignored(self):
        self.session(4007, "sess-gone", live=False)          # file and child row remain, the pid is gone
        self.child_row(4010, "sess-orphan")                  # a daemon row with no file at all
        self.session(4095, "sess-me", child=False)
        r = self.run_update("all", env={"CLAUDE_CODE_SESSION_ID": "sess-me"})
        self.assertNotIn("sess-gone", r.stdout)
        self.assertNotIn("sess-orphan", r.stdout)
        self.assertIn("no other live session of this repo is on an old version", r.stdout)

    def test_no_session_file_for_this_session_is_named_and_nothing_left_is_not_said(self):
        self.no_own_file = ("sess-lone",)
        self.session(4096, "sess-other")
        r = self.run_update("all", env={"CLAUDE_CODE_SESSION_ID": "sess-lone"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("all: not fully checked: no session file found for this session (sessions dir?)", r.stdout)
        self.assertNotIn("no other live session", r.stdout)

    def test_no_session_file_at_all_is_named(self):
        r = self.run_update("all")
        self.assertEqual(r.returncode, 1)
        self.assertIn("no session file found for this session (sessions dir?)", r.stdout)
        self.assertNotIn("no other live session", r.stdout)

    def test_a_ps_that_prints_local_time_still_matches_a_utc_procstart(self):
        self.session(4090, "sess-utc")                       # the stub prints +08 unless ps runs with TZ=UTC
        r = self.run_update("all")
        self.assertIn("session sess-utc (running 0.1.0)", r.stdout)

    def test_files_but_no_live_match_is_named_and_nothing_left_is_not_said(self):
        self.session(4091, "sess-x", proc_start="Wed Dec 16 01:00:00 2026")
        self.session(4093, "sess-y", live=False)
        r = self.run_update("all")
        self.assertEqual(r.returncode, 1)
        self.assertIn("all: not fully checked: no session file matched a live pid (time compare?)", r.stdout)
        self.assertNotIn("no other live session", r.stdout)

    def test_a_reused_pid_is_ignored(self):
        self.session(4095, "sess-me", child=False)
        self.session(4011, "sess-old", proc_start="Wed Dec 16 01:00:00 2026")
        r = self.run_update("all", env={"CLAUDE_CODE_SESSION_ID": "sess-me"})
        self.assertNotIn("sess-old", r.stdout)
        self.assertIn("no other live session", r.stdout)

    def test_an_unreadable_sessions_file_is_named_and_nothing_left_is_not_said(self):
        os.makedirs(os.path.join(self.cfg, "sessions"))
        with open(os.path.join(self.cfg, "sessions", "4020.json"), "w") as fh:
            fh.write("{not json")
        r = self.run_update("all")
        self.assertEqual(r.returncode, 1)
        self.assertIn("4020.json unreadable", r.stdout)
        self.assertNotIn("no other live session", r.stdout)

    def test_a_failing_ps_scan_counts_versions_as_unknown_and_names_the_cause(self):
        self.session(4030, "sess-v", child=False)
        self.write(os.path.join(self.stub, "ps_fail"), "x")
        r = self.run_update("all")
        self.assertEqual(r.returncode, 1)
        self.assertIn("ps failed: ps: boom", r.stdout)
        self.assertIn("session sess-v (version unknown)", r.stdout)
        self.assertNotIn("no other live session", r.stdout)

    def test_ps_is_called_the_bsd_way_and_its_own_rows_are_skipped(self):
        self.session(4040, "sess-bbb")
        r = self.run_update("all", env={"CLAUDE_CODE_SESSION_ID": "sess-me"})
        self.assertNotIn("psself", r.stdout)
        self.assertNotIn("illegal option", r.stdout)
        self.assertIn("sess-bbb", r.stdout)

    def test_all_skips_a_live_session_on_the_new_version_and_a_dead_mark(self):
        self.write(os.path.join(self.gitdir, "agent_stale_sess-dead"), "0.1.5\n")
        self.session(4050, "sess-new", version="0.2.0")
        r = self.run_update("all")
        self.assertNotIn("sess-new", r.stdout)
        self.assertNotIn("sess-dead", r.stdout)
        self.assertIn("no other live session of this repo is on an old version", r.stdout)

    def test_all_skips_the_own_session_and_the_own_handle(self):
        self.session(4060, "sess-mine")
        self.session(4062, "sess-twin", "term_me")
        r = self.run_update("all", orca=True, env={"CLAUDE_CODE_SESSION_ID": "sess-mine"})
        self.assertNotIn("session sess-mine", r.stdout)
        self.assertNotIn("sess-twin", r.stdout)

    def test_a_manager_sees_only_its_repo_and_the_ceo_sees_the_machine(self):
        self.session(4070, "sess-in")
        self.session(4072, "sess-out", cwd=os.path.join(self.tmp, "elsewhere"))
        r = self.run_update("all", env={"CLAUDE_CODE_SESSION_ID": "sess-me"})
        self.assertIn("sess-in", r.stdout)
        self.assertNotIn("sess-out", r.stdout)
        self.be_ceo("sess-me")
        r = self.run_update("all", env={"CLAUDE_CODE_SESSION_ID": "sess-me"})
        self.assertIn("sess-in", r.stdout)
        self.assertIn("sess-out", r.stdout)

    def test_the_ceo_updates_the_scopes_of_its_ceo_repos_only(self):
        listed = os.path.realpath(os.path.join(self.tmp, "listed-repo"))
        unlisted = os.path.realpath(os.path.join(self.tmp, "unlisted-repo"))
        os.makedirs(listed)
        os.makedirs(unlisted)
        self.write(os.path.join(self.repo, "agent_repo.conf"), "ceo_repos=%s\n" % listed)
        self.installed([{"scope": "user", "version": "0.1.0"},
                        {"scope": "project", "version": "0.1.0", "projectPath": self.repo},
                        {"scope": "project", "version": "0.1.0", "projectPath": listed},
                        {"scope": "project", "version": "0.1.0", "projectPath": unlisted}])
        r = self.run_update("all")                       # not the CEO: its own repo only
        self.assertIn("scope project %s: 0.1.0 -> 0.2.0" % self.repo, r.stdout)
        self.assertNotIn("listed-repo", r.stdout)
        self.installed([{"scope": "user", "version": "0.1.0"},
                        {"scope": "project", "version": "0.1.0", "projectPath": listed},
                        {"scope": "project", "version": "0.1.0", "projectPath": unlisted}])
        self.be_ceo("sess-me")
        r = self.run_update("all", env={"CLAUDE_CODE_SESSION_ID": "sess-me"})
        self.assertIn("scope project %s: 0.1.0 -> 0.2.0" % listed, r.stdout)
        self.assertNotIn("unlisted-repo", r.stdout)

    def test_a_role_refusal_comes_before_any_update_or_reload(self):
        self.session(4080, "sess-ddd", "term_x")
        r = self.run_update("all", orca=True, env={"AGENT_ROLE": "spawned"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("only the CEO or a main manager", r.stdout)
        self.assertEqual(self.log("claude.log"), "")
        self.assertEqual(self.log("reload.log"), "")


class TestUpdateText(unittest.TestCase):

    def read(self, *parts):
        with open(os.path.join(ROOT, *parts)) as fh:
            return fh.read()

    def test_the_skill_is_human_only_like_assign_ceo(self):
        s = self.read("skills", "update", "SKILL.md")
        self.assertTrue(s.startswith("---\nname: update\n"))
        self.assertIn("Run only when the human types /auto-pipeline:update himself.", s)
        self.assertIn("bin/agent-update.sh", s)
        self.assertTrue(os.access(os.path.join(ROOT, "bin", "agent-update.sh"), os.X_OK))

    def test_the_skill_is_named_in_the_rules_and_readme(self):
        for parts in (("rules", "map.md"), ("rules", "setup.md"), ("README.md",)):
            self.assertIn("/auto-pipeline:update", self.read(*parts), parts)
        self.assertIn("agent-update.sh", self.read("rules", "map.md"))


if __name__ == "__main__":
    unittest.main()
