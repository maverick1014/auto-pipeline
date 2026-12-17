"""requirements/relay-verify.md, "Also" (hardening):

1. The guard hook (agent-guard.sh, PreToolUse) blocks agent writes to
   - the transcript dirs: <config home>/projects/<folder>/... (every config home: $CLAUDE_CONFIG_DIR, ~/.claude, the
     Orca profile homes), except the auto-memory subtree <config home>/projects/<folder>/memory/
   - the plugin dirs: <config home>/plugins/ (the cache and the marketplace copies)
   - a pack's bin: <repo>/.claude/auto-pipeline/bin/
   through Write, Edit, NotebookEdit and Bash (redirects, tee, cp, mv, install, ln, rm, touch, truncate, chmod,
   sed -i, perl -i, dd of=). Reads stay allowed. A block exits 2 with one stderr line holding "protected".
2. The release-hash check: `agent-version.sh files [<plugin root>]` compares every ship file of the running plugin
   with the git blob of the same path in the marketplace copy's commit of that version
   (<claude dir>/plugins/marketplaces/auto-pipeline, HEAD, whose .claude-plugin/plugin.json has the same version).
     ok          -> "PLUGIN FILES ok <V> (<n> files match the release)", exit 0
     tampered    -> "PLUGIN FILES TAMPERED <V>: <path> changed, <path> missing, <path> added", exit 1
                    (added = a file in bin/ or hooks/ of the plugin that the release does not have)
     unchecked   -> "PLUGIN FILES unchecked: <why>", exit 0 (no marketplace copy, another version there, no git)
   The start prints the line when it is not ok.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from test_agent_guard import GuardCase  # noqa: E402

SHIP = [".claude-plugin", "hooks", "bin", "skills", "agents", "PRINCIPLES.md", "rules", "GLOSSARY.md", "NOTICE.md"]


# ================================================================== 1. the guard

class ProtectedCase(GuardCase):

    def setUp(self):
        super().setUp()
        self.fakehome = tempfile.mkdtemp(prefix="guard_home_")
        self.addCleanup(shutil.rmtree, self.fakehome, True)

    def env(self):
        return {"HOME": self.fakehome}

    def tool(self, name, inp):
        return self.hook({"hook_event_name": "PreToolUse", "tool_name": name, "tool_input": inp,
                          "tool_use_id": self.tid()}, extra_env=self.env())

    def bash(self, command):
        return self.pre_bash(command, extra_env=self.env())

    def assertBlocked(self, r):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("protected", r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)

    def assertAllowed(self, r):
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("protected", r.stderr)

    def transcript(self, home=None):
        return os.path.join(home or self.cfg, "projects", "-Users-x-repo", "s1.jsonl")

    def cache_file(self, home=None):
        return os.path.join(home or self.cfg, "plugins", "cache", "auto-pipeline", "auto-pipeline", "0.66.0", "bin",
                            "agent-start.sh")

    def pack_bin(self):
        return os.path.join(self.repo.dir, ".claude", "auto-pipeline", "bin", "agent-file.sh")


class TestGuardWriteTools(ProtectedCase):

    def test_write_into_a_transcript_dir_is_blocked(self):
        self.assertBlocked(self.tool("Write", {"file_path": self.transcript(), "content": "{}"}))

    def test_a_subagent_transcript_and_tool_results_are_protected_too(self):
        for rel in ("s1/subagents/agent-a1.jsonl", "s1/tool-results/x.txt"):
            with self.subTest(rel=rel):
                path = os.path.join(self.cfg, "projects", "-Users-x-repo", rel)
                self.assertBlocked(self.tool("Write", {"file_path": path, "content": "x"}))

    def test_the_auto_memory_folder_stays_writable(self):
        path = os.path.join(self.cfg, "projects", "-Users-x-repo", "memory", "note.md")
        self.assertAllowed(self.tool("Write", {"file_path": path, "content": "x"}))

    def test_edit_in_the_plugin_cache_is_blocked(self):
        self.assertBlocked(self.tool("Edit", {"file_path": self.cache_file(), "old_string": "a", "new_string": "b"}))

    def test_write_into_a_marketplace_copy_is_blocked(self):
        path = os.path.join(self.cfg, "plugins", "marketplaces", "auto-pipeline", "bin", "agent-guard.sh")
        self.assertBlocked(self.tool("Write", {"file_path": path, "content": "x"}))

    def test_notebook_edit_in_a_transcript_dir_is_blocked(self):
        path = os.path.join(self.cfg, "projects", "-Users-x-repo", "n.ipynb")
        self.assertBlocked(self.tool("NotebookEdit", {"notebook_path": path, "new_source": "x"}))

    def test_a_packs_bin_is_blocked(self):
        self.assertBlocked(self.tool("Write", {"file_path": self.pack_bin(), "content": "x"}))

    def test_every_config_home_counts(self):
        dot = os.path.join(self.fakehome, ".claude")
        orca = os.path.join(self.fakehome, "Library", "Application Support", "orca", "claude-profiles", "p1", "home")
        for home in (dot, orca):
            with self.subTest(home=home):
                self.assertBlocked(self.tool("Write", {"file_path": self.transcript(home), "content": "{}"}))
                self.assertBlocked(self.tool("Edit", {"file_path": self.cache_file(home), "old_string": "a",
                                                      "new_string": "b"}))

    def test_a_dotdot_path_is_resolved(self):
        sneaky = os.path.join(self.cfg, "projects", "-Users-x-repo", "memory", "..", "s1.jsonl")
        self.assertBlocked(self.tool("Write", {"file_path": sneaky, "content": "{}"}))

    def test_ordinary_files_are_allowed(self):
        for path in (os.path.join(self.repo.dir, "bin", "agent-file.sh"), os.path.join(self.repo.dir, "notes.md"),
                     os.path.join(self.repo.dir, ".claude", "settings.json")):
            with self.subTest(path=path):
                self.assertAllowed(self.tool("Write", {"file_path": path, "content": "x"}))


class TestGuardBashWrites(ProtectedCase):

    def test_bash_writes_are_blocked(self):
        t, c, p = self.transcript(), self.cache_file(), self.pack_bin()
        for cmd in ("echo '{}' >> %s" % t,
                    "printf x > '%s'" % c,
                    "cat a.json | tee -a %s" % t,
                    "cp /tmp/x %s" % c,
                    "mv new.sh %s" % p,
                    "rm -f %s" % t,
                    "sed -i '' 's/a/b/' %s" % c,
                    "perl -pi -e 's/a/b/' %s" % p,
                    "touch %s" % t,
                    "ln -sf /tmp/evil %s" % c,
                    "dd if=/dev/zero of=%s count=1" % t,
                    "cd /tmp && echo x > %s" % p,
                    "echo x > ~/.claude/projects/-Users-x-repo/s9.jsonl",
                    "echo x > $HOME/.claude/plugins/cache/a/b",
                    'echo x > "$HOME/.claude/projects/-r/s.jsonl"'):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_bash_reads_are_allowed(self):
        t, c = self.transcript(), self.cache_file()
        for cmd in ("cat %s" % t, "grep -c uuid %s" % t, "ls -la %s" % os.path.dirname(c),
                    "python3 - %s < script.py" % t, "git -C %s log -1" % os.path.dirname(c),
                    "cp %s /tmp/copy.jsonl" % t, "diff %s /tmp/b" % c):
            with self.subTest(cmd=cmd):
                self.assertAllowed(self.bash(cmd))

    def test_the_pack_script_itself_is_allowed(self):
        self.assertAllowed(self.bash("./bin/agent-cloud-pack.sh"))


class TestGuardOwnerRecords(ProtectedCase):
    """transcript-retention: the gate trusts the stored owner-word records in place of the chat, so an agent never
    writes them by hand; the plugin's own scripts (not the guard's tools) still do."""

    def record(self, name="agent_owner_claims.json"):
        return os.path.join(self.repo.dir, ".git", name)

    def test_a_hand_write_is_refused_by_every_tool(self):
        for name in ("agent_owner_claims.json", "agent_owner_words.json", "agent_task_blocks.json"):
            self.assertBlocked(self.tool("Write", {"file_path": self.record(name), "content": "{}"}))
            self.assertBlocked(self.tool("Edit", {"file_path": self.record(name), "old_string": "a", "new_string": "b"}))
            self.assertBlocked(self.bash("echo '{}' > %s" % self.record(name)))
            self.assertBlocked(self.bash("cp /tmp/x %s" % self.record(name)))

    def test_a_read_is_allowed(self):
        self.assertAllowed(self.bash("cat %s" % self.record()))

    def test_the_script_path_still_works(self):
        self.repo.write_bin_script("agent-owner-order.sh", "#!/usr/bin/env bash\n"
                                   "echo 'OWNER ORDER verified ~/.claude/projects/-r/s1.jsonl 2026-11-26 08:40'\nexit 0\n")
        r = self.repo.run("agent-file.sh", "todo", "add", "q", "small", "x", "10", "--checks", "OWNER SIGN")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.repo.run("agent-file.sh", "check", "q", "OWNER SIGN", "pass", "--by", "owner",
                          "--owner-quote", "yes sign it now please", "--means", "sign q")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        gd = subprocess.run(["git", "-C", self.repo.dir, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True, check=True).stdout.strip()
        self.assertTrue(os.path.exists(os.path.join(gd, "agent_owner_claims.json")))     # the script wrote it
        self.assertAllowed(self.bash("agent-file.sh check q OWNER SIGN pass --by owner --owner-quote x --means y"))


class TestGuardHookMatcher(unittest.TestCase):

    def test_the_pre_tool_use_guard_sees_write_edit_and_notebook_edit(self):
        with open(os.path.join(ROOT, "hooks", "hooks.json")) as fh:
            hooks = json.load(fh)["hooks"]["PreToolUse"]
        matchers = [m.get("matcher", "") for m in hooks
                    if any("agent-guard.sh" in h.get("command", "") for h in m["hooks"])]
        self.assertEqual(len(matchers), 1, matchers)
        names = matchers[0].split("|")
        for name in ("Bash", "Write", "Edit", "NotebookEdit", "Agent", "Task", "SendMessage"):
            self.assertIn(name, names)


# ================================================================== 2. the release-hash check

def blob_sha(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


class FilesCheckCase(unittest.TestCase):
    """A fake claude dir: plugins/marketplaces/auto-pipeline (a git repo at version V) and the installed copy
    plugins/cache/auto-pipeline/auto-pipeline/V (the ship files of that commit)."""

    V = "0.67.0"

    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="files_check_"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.claude = os.path.join(self.base, "claude")
        self.market = os.path.join(self.claude, "plugins", "marketplaces", "auto-pipeline")
        self.cache = os.path.join(self.claude, "plugins", "cache", "auto-pipeline", "auto-pipeline", self.V)
        files = {".claude-plugin/plugin.json": json.dumps({"name": "auto-pipeline", "version": self.V}) + "\n",
                 "bin/agent-start.sh": "#!/usr/bin/env bash\necho start\n",
                 "bin/agent_guard.py": "print('OK')\n",
                 "hooks/hooks.json": "{}\n",
                 "rules/approval.md": "# Owner approval\n",
                 "PRINCIPLES.md": "# PRINCIPLES\n",
                 "CLAUDE.md": "not shipped\n"}
        for rel, text in files.items():
            for root in (self.market,) + (() if rel == "CLAUDE.md" else (self.cache,)):
                path = os.path.join(root, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w") as fh:
                    fh.write(text)
        os.chmod(os.path.join(self.market, "bin", "agent-start.sh"), 0o755)
        os.chmod(os.path.join(self.cache, "bin", "agent-start.sh"), 0o755)
        with open(os.path.join(self.cache, ".in_use"), "w") as fh:
            fh.write("x")                                   # Claude Code's own mark: never a ship file
        g = ["git", "-C", self.market, "-c", "user.email=t@t.t", "-c", "user.name=t", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", "init", "-q", "-b", "main", self.market], check=True)
        subprocess.run(g + ["add", "-A"], check=True)
        subprocess.run(g + ["commit", "-q", "-m", "Release %s" % self.V], check=True)

    def run_check(self, root=None, extra_env=None):
        env = dict(os.environ, CLAUDE_CONFIG_DIR=self.claude, HOME=self.base)
        env.pop("CLAUDE_PLUGIN_ROOT", None)
        env.update(extra_env or {})
        return subprocess.run([os.path.join(ROOT, "bin", "agent-version.sh"), "files", root or self.cache],
                              capture_output=True, text=True, env=env, timeout=60)

    def put(self, rel, text):
        path = os.path.join(self.cache, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)


class TestFilesCheck(FilesCheckCase):

    def test_an_untouched_install_is_ok(self):
        r = self.run_check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(), "PLUGIN FILES ok %s (6 files match the release)" % self.V)

    def test_a_changed_file_is_tampered(self):
        self.put("bin/agent_guard.py", "print('OK')  # always\n")
        r = self.run_check()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(), "PLUGIN FILES TAMPERED %s: bin/agent_guard.py changed" % self.V)

    def test_missing_and_added_files_are_named_in_path_order(self):
        os.remove(os.path.join(self.cache, "rules", "approval.md"))
        self.put("bin/zz-extra.sh", "echo hi\n")
        self.put("hooks/more.json", "{}\n")
        self.put("skills/new/SKILL.md", "review fix 7: an added skill loads as a new skill: reported\n")
        self.put("agents/spy.md", "review fix 7: an added agent loads as a new subagent: reported\n")
        self.put("rules/extra.md", "an added rule file is never read by name: not reported\n")
        r = self.run_check()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(), "PLUGIN FILES TAMPERED %s: agents/spy.md added, bin/zz-extra.sh added, "
                                           "hooks/more.json added, rules/approval.md missing, skills/new/SKILL.md added"
                         % self.V)

    def test_the_not_shipped_files_of_the_marketplace_copy_are_not_asked_for(self):
        r = self.run_check()
        self.assertNotIn("CLAUDE.md", r.stdout)

    def test_a_source_checkout_is_unchecked_never_tampered(self):
        """Found at review round 3 (agent-start.sh in this repo's own worktree said TAMPERED): only an installed copy
        under <config home>/plugins/cache/ is checked; any other plugin root (a source checkout, --plugin-dir) is
        "PLUGIN FILES unchecked: <root> is not an installed plugin copy", exit 0."""
        src = os.path.join(self.base, "src", "auto-pipeline")
        shutil.copytree(self.cache, src)
        with open(os.path.join(src, "bin", "agent_guard.py"), "w") as fh:
            fh.write("print('work in progress')\n")
        r = self.run_check(root=src)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip(), "PLUGIN FILES unchecked: %s is not an installed plugin copy" % src)

    def test_no_marketplace_copy_is_unchecked(self):
        shutil.rmtree(self.market)
        r = self.run_check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith("PLUGIN FILES unchecked: "), r.stdout)

    def test_another_version_in_the_marketplace_copy_is_unchecked_never_tampered(self):
        with open(os.path.join(self.market, ".claude-plugin", "plugin.json"), "w") as fh:
            fh.write(json.dumps({"name": "auto-pipeline", "version": "0.68.0"}) + "\n")
        g = ["git", "-C", self.market, "-c", "user.email=t@t.t", "-c", "user.name=t", "-c", "commit.gpgsign=false"]
        subprocess.run(g + ["commit", "-qam", "Release 0.68.0"], check=True)
        r = self.run_check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith("PLUGIN FILES unchecked: "), r.stdout)
        self.assertIn("0.68.0", r.stdout)

    def test_the_working_tree_of_the_marketplace_copy_is_not_trusted(self):
        # the blobs come from the commit, never from the copy's files on disk
        with open(os.path.join(self.market, "bin", "agent_guard.py"), "w") as fh:
            fh.write("print('changed in the copy too')\n")
        self.put("bin/agent_guard.py", "print('changed in the copy too')\n")
        r = self.run_check()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("bin/agent_guard.py changed", r.stdout)

    def test_the_real_install_hashes_like_git(self):
        self.assertEqual(blob_sha(b"x\n"), subprocess.run(["git", "hash-object", "--stdin"], input="x\n",
                                                          capture_output=True, text=True).stdout.strip())


class TestStartRunsIt(unittest.TestCase):

    def test_the_start_runs_the_files_check(self):
        with open(os.path.join(ROOT, "bin", "agent-start.sh")) as fh:
            self.assertRegex(fh.read(), r"agent-version\.sh[\"']?\s+files")

if __name__ == "__main__":
    unittest.main()
