"""Tests of the /auto-pipeline:update skill and bin/agent-update.sh (EXAMPLES TEST of update-skill).

A stub `claude` sits first on PATH (it logs every call; what it does comes from files in its folder), the plugin
cache is a fake one under $CLAUDE_CONFIG_DIR, agent-reload.sh is a stub and `ps` is a stub. No test calls the real
`claude plugin` command, the real orca or a real pane.
"""

import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

CLAUDE_STUB = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$STUB_DIR/claude.log"
case "$1 $2" in
  "plugin marketplace")
    if [ -f "$STUB_DIR/market_fail" ]; then echo "network down: could not fetch" >&2; exit 1; fi
    exit 0;;
  "plugin update")
    if [ -f "$STUB_DIR/update_fail" ]; then echo "no such plugin" >&2; exit 1; fi
    if [ -f "$STUB_DIR/new_version" ]; then
      v=$(cat "$STUB_DIR/new_version")
      mkdir -p "$CLAUDE_CONFIG_DIR/plugins/cache/auto-pipeline/auto-pipeline/$v/bin"
      : > "$CLAUDE_CONFIG_DIR/plugins/cache/auto-pipeline/auto-pipeline/$v/bin/agent-start.sh"
    fi
    exit 0;;
esac
exit 0
"""

RELOAD_STUB = r"""#!/usr/bin/env bash
printf 'reload %s handle=%s\n' "$*" "${ORCA_TERMINAL_HANDLE:-}" >> "$STUB_DIR/reload.log"
if [ -z "${ORCA_TERMINAL_HANDLE:-}" ]; then echo "RELOAD: not in an Orca pane: type /reload-plugins"; exit 1; fi
echo "RELOAD: waiting for the next idle point"; exit 0
"""

PS_STUB = r"""#!/usr/bin/env bash
[ -f "$STUB_DIR/ps.out" ] && cat "$STUB_DIR/ps.out"
exit 0
"""


class UpdateCase(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="upd-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = os.path.join(self.tmp, "cfg")
        self.stub = os.path.join(self.tmp, "stub")
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.stub)
        cache = os.path.join(self.cfg, "plugins", "cache", "auto-pipeline", "auto-pipeline")
        self.old = os.path.join(cache, "0.1.0")
        os.makedirs(os.path.join(self.old, "bin"))
        for name in ("agent-update.sh", "agent-version.sh", "agent-roots.sh"):
            shutil.copy(os.path.join(ROOT, "bin", name), os.path.join(self.old, "bin", name))
        self.write(os.path.join(self.old, "bin", "agent-start.sh"), "")
        self.write(os.path.join(self.old, "bin", "agent-reload.sh"), RELOAD_STUB)
        self.write(os.path.join(self.stub, "claude"), CLAUDE_STUB)
        self.write(os.path.join(self.stub, "ps"), PS_STUB)
        self.write(os.path.join(self.stub, "new_version"), "0.2.0")
        os.makedirs(self.repo)
        git = ["git", "-C", self.repo]
        subprocess.run(git + ["init", "-q"], check=True)
        self.write(os.path.join(self.repo, "agent_todo.txt"), "")
        self.gitdir = os.path.join(self.repo, ".git")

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
        if orca:
            e["ORCA_TERMINAL_HANDLE"] = "term_me"
            self.write(os.path.join(self.stub, "orca"), "#!/usr/bin/env bash\nexit 0\n")
        e.update(env or {})
        return subprocess.run(["bash", os.path.join(self.old, "bin", "agent-update.sh")] + list(args),
                              cwd=self.repo, env=e, capture_output=True, text=True, timeout=60)

    def log(self, name):
        p = os.path.join(self.stub, name)
        return open(p).read() if os.path.exists(p) else ""


class TestUpdate(UpdateCase):

    def test_an_update_prints_old_and_new(self):
        r = self.run_update(orca=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("auto-pipeline 0.1.0 -> 0.2.0", r.stdout)
        self.assertEqual(self.log("claude.log").splitlines(),
                         ["plugin marketplace update auto-pipeline", "plugin update auto-pipeline@auto-pipeline"])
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
        self.assertNotIn("plugin update auto-pipeline@", self.log("claude.log"))
        self.assertNotIn("->", r.stdout)

    def test_a_failing_plugin_update_prints_its_cause(self):
        self.write(os.path.join(self.stub, "update_fail"), "x")
        r = self.run_update(orca=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("plugin update failed: no such plugin", r.stdout)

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

    def stale(self, sid, reload_text=None):
        self.write(os.path.join(self.gitdir, "agent_stale_%s" % sid), "0.1.5\n")
        if reload_text is not None:
            self.write(os.path.join(self.gitdir, "agent_stale_%s.reload" % sid), reload_text)

    def test_all_lists_a_stale_session_outside_orca(self):
        self.stale("sess-aaa")
        r = self.run_update("all")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("session sess-aaa", r.stdout)
        self.assertIn("type /reload-plugins", r.stdout)

    def test_all_reloads_an_orca_session_through_the_reload_script(self):
        self.stale("sess-bbb")
        self.write(os.path.join(self.stub, "ps.out"),
                   "claude CLAUDE_CODE_SESSION_ID=sess-bbb ORCA_TERMINAL_HANDLE=term_other HOME=/x\n")
        r = self.run_update("all", orca=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("session sess-bbb (Orca term_other): reload queued", r.stdout)
        self.assertIn("handle=term_other", self.log("reload.log"))

    def test_all_skips_a_session_whose_reload_was_sent(self):
        self.stale("sess-ccc", "0.2.0\n")
        r = self.run_update("all")
        self.assertNotIn("sess-ccc", r.stdout)
        self.assertIn("no other live session", r.stdout)

    def test_all_is_refused_for_a_spawned_agent(self):
        self.stale("sess-ddd")
        r = self.run_update("all", env={"AGENT_ROLE": "spawned"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("only the CEO or a main manager", r.stdout)
        self.assertNotIn("sess-ddd", r.stdout)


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
