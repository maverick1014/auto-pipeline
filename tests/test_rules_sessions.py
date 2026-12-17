"""Tests of the rule-doc load map and the transcript audit (requirements/repo-rules.md, examples 8 and 9).

  hook   bin/agent-rules-loaded.sh   InstructionsLoaded: one line per load in <git common dir>/agent_instructions_loaded.log
  loads  bin/agent-rules-sessions.sh loads [--root <dir>]
  audit  bin/agent-rules-sessions.sh sessions [--last N] [--root <dir>]

Fixtures are small hand-made JSONL files in a temp dir; CLAUDE_CONFIG_DIR points the script at them,
never at the real ~/.claude. The reports hold counts, short session ids and repo-relative paths only.
"""

import json
import os
import re
import shutil
import sys
import subprocess
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from scripthelp import real_transcript  # noqa: E402
BIN = os.path.join(os.path.dirname(HERE), "bin")
HOOK = os.path.join(BIN, "agent-rules-loaded.sh")
TOOL = os.path.join(BIN, "agent-rules-sessions.sh")
LOG = "agent_instructions_loaded.log"
SECRET_PROMPT = "please refactor the zebra module"


def run(script, args=(), stdin="", cwd=None, env=None):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(["/bin/bash", script] + list(args), input=stdin.encode(), cwd=cwd, env=e,
                          capture_output=True, timeout=60)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="rules_sessions_"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.repo = os.path.join(self.base, "repo")
        os.makedirs(self.repo)
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        self.cfg = os.path.join(self.base, "claude-config")
        os.makedirs(os.path.join(self.cfg, "projects"))
        self.env = {"CLAUDE_CONFIG_DIR": self.cfg}

    def folder(self):
        return self.repo.replace("/", "-").replace(".", "-")

    def write(self, rel, text="x\n"):
        path = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)

    def log_path(self):
        return os.path.join(self.repo, ".git", LOG)

    def payload(self, **kw):
        d = {"hook_event_name": "InstructionsLoaded", "session_id": "sess-1111", "cwd": self.repo,
             "file_path": os.path.join(self.repo, "CLAUDE.md"), "memory_type": "Project",
             "load_reason": "session_start"}
        d.update(kw)
        return json.dumps(d)

    def log_lines(self):
        if not os.path.exists(self.log_path()):
            return []
        with open(self.log_path()) as fh:
            return fh.read().splitlines()

    def transcript(self, sid, records, folder=None, cwd=None):
        """records: list of (kind, rel path, iso time); kind is edit, write, read, multi or bash (then the second item is the command). A prompt line comes first."""
        d = os.path.join(self.cfg, "projects", folder or self.folder())
        os.makedirs(d, exist_ok=True)
        cwd = cwd or self.repo
        lines = [{"type": "user", "cwd": cwd, "sessionId": sid, "timestamp": "2026-12-01T09:00:00Z",
                  "message": {"role": "user", "content": SECRET_PROMPT}}]
        names = {"edit": "Edit", "write": "Write", "read": "Read", "multi": "MultiEdit", "bash": "Bash"}
        for i, (kind, rel, ts) in enumerate(records):
            lines.append({"type": "assistant", "cwd": cwd, "sessionId": sid, "timestamp": ts,
                          "message": {"role": "assistant", "content": [
                              {"type": "tool_use", "id": "t%d" % i, "name": names[kind],
                               "input": {"command": rel} if kind == "bash"
                               else {"file_path": os.path.join(cwd, rel)}}]}})
        real_transcript(os.path.join(d, sid + ".jsonl"), lines, sid=sid)

    def log_load(self, sid, rel, reason="session_start", ts="2026-12-01T09:00:01Z", mtype="Project", trig="-"):
        with open(self.log_path(), "a") as fh:
            fh.write("\t".join([ts, sid, rel, mtype, reason, trig]) + "\n")


class TestHook(Fixture):
    """Example 9, the hook half."""

    def test_a_payload_writes_one_line_and_exits_0(self):
        r = run(HOOK, stdin=self.payload(), cwd=self.repo)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""))
        lines = self.log_lines()
        self.assertEqual(len(lines), 1, lines)
        f = lines[0].split("\t")
        self.assertEqual(f[1:], ["sess-1111", "CLAUDE.md", "Project", "session_start", "-"])
        self.assertRegex(f[0], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_a_file_outside_the_repo_is_written_as_outside(self):
        run(HOOK, stdin=self.payload(file_path="/somewhere/else/CLAUDE.md"), cwd=self.repo)
        self.assertEqual(self.log_lines()[0].split("\t")[2], "outside")
        self.assertNotIn("somewhere", self.log_lines()[0])

    def test_the_trigger_file_is_repo_relative(self):
        run(HOOK, stdin=self.payload(load_reason="path_glob_match",
                                     file_path=os.path.join(self.repo, ".claude/rules/ui.md"),
                                     trigger_file_path=os.path.join(self.repo, "apps/web/x.tsx")), cwd=self.repo)
        f = self.log_lines()[0].split("\t")
        self.assertEqual((f[2], f[4], f[5]), (".claude/rules/ui.md", "path_glob_match", "apps/web/x.tsx"))

    def test_bad_json_empty_input_and_no_repo_exit_0_silently(self):
        bare = os.path.join(self.base, "bare")
        os.makedirs(bare)
        cases = [("not json{", self.repo), ("", self.repo), ("[1,2]", self.repo), ("null", self.repo),
                 (self.payload(cwd=bare), bare), (json.dumps({"cwd": 5, "file_path": 7}), self.repo)]
        for stdin, cwd in cases:
            with self.subTest(stdin=stdin[:20]):
                r = run(HOOK, stdin=stdin, cwd=cwd)
                self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""))
        self.assertEqual(self.log_lines(), [])
        self.assertEqual(os.listdir(bare), [])

    def test_no_python_exits_0_silently(self):
        empty = os.path.join(self.base, "emptybin")
        os.makedirs(empty)
        r = run(HOOK, stdin=self.payload(), cwd=self.repo, env={"PATH": empty})
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""))

    def test_a_worktree_logs_into_the_common_git_dir(self):
        subprocess.run(["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                        "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        wt = os.path.join(self.base, "wt")
        subprocess.run(["git", "-C", self.repo, "worktree", "add", "-q", "-b", "b2", wt], check=True)
        run(HOOK, stdin=self.payload(cwd=wt, file_path=os.path.join(wt, "CLAUDE.md")), cwd=wt)
        self.assertEqual(len(self.log_lines()), 1)
        self.assertEqual(self.log_lines()[0].split("\t")[2], "CLAUDE.md")

    def test_the_log_stays_bounded(self):
        with open(self.log_path(), "w") as fh:
            fh.write("".join("2026-12-01T00:00:00Z\ts\tCLAUDE.md\tProject\tsession_start\t-\n" for _ in range(6000)))
        run(HOOK, stdin=self.payload(session_id="last-one"), cwd=self.repo)
        lines = self.log_lines()
        self.assertEqual(len(lines), 5000)
        self.assertIn("last-one", lines[-1])

    def test_hooks_json_runs_it_for_instructions_loaded(self):
        with open(os.path.join(os.path.dirname(HERE), "hooks", "hooks.json")) as fh:
            entries = json.load(fh)["hooks"]["InstructionsLoaded"]
        cmds = [h["command"] for e in entries for h in e["hooks"]]
        self.assertEqual(len(cmds), 1, cmds)
        self.assertIn("${CLAUDE_PLUGIN_ROOT}", cmds[0])
        self.assertTrue(cmds[0].replace('"', "").endswith("/bin/agent-rules-loaded.sh"), cmds[0])
        self.assertLessEqual(entries[0]["hooks"][0].get("timeout", 600), 5)


class TestLoads(Fixture):
    """Example 9, the loads half."""

    def test_no_log_says_the_hook_has_not_logged(self):
        r = run(TOOL, ["loads", "--root", self.repo])
        self.assertEqual(r.returncode, 0)
        out = r.stdout.decode()
        self.assertEqual(len(out.strip().splitlines()), 1, out)
        self.assertIn("has not logged yet", out)

    def test_counts_reasons_and_never_loaded(self):
        for rel in ("CLAUDE.md", "ARCHITECTURE.md", "UI_STANDARD.md", "docs/adr/0001-x.md", ".claude/rules/a.md",
                    "apps/web/CLAUDE.md"):
            self.write(rel)
        self.log_load("s1", "CLAUDE.md", "session_start")
        self.log_load("s2", "CLAUDE.md", "session_start")
        self.log_load("s2", "CLAUDE.md", "compact")
        self.log_load("s2", "apps/web/CLAUDE.md", "nested_traversal", trig="apps/web/x.tsx")
        self.log_load("s2", "outside", "session_start")
        out = run(TOOL, ["loads", "--root", self.repo]).stdout.decode()
        line = next(l for l in out.splitlines() if l.startswith("CLAUDE.md"))
        self.assertIn("3 loads", line)
        self.assertIn("session_start 2", line)
        self.assertIn("compact 1", line)
        nested = next(l for l in out.splitlines() if l.startswith("apps/web/CLAUDE.md"))
        self.assertIn("1 load", nested)
        self.assertIn("nested_traversal 1", nested)
        for rel in ("ARCHITECTURE.md", "UI_STANDARD.md", "docs/adr/0001-x.md", ".claude/rules/a.md"):
            l = next(l for l in out.splitlines() if l.startswith(rel))
            self.assertIn("never loaded", l)
        self.assertNotIn("GLOSSARY.md", out)   # a doc that does not exist is not listed
        self.assertNotIn(self.base, out)

    def test_root_defaults_to_the_repo_of_the_cwd(self):
        self.write("CLAUDE.md")
        self.log_load("s1", "CLAUDE.md")
        out = run(TOOL, ["loads"], cwd=self.repo).stdout.decode()
        self.assertIn("1 load", out)


class TestSessions(Fixture):
    """Example 8."""

    def conf(self):
        self.write("agent_repo.conf", "version=1\nui_paths=apps/web/**\n")
        self.write("UI_STANDARD.md", "# UI\n")

    def audit(self, *extra):
        r = run(TOOL, ["sessions", "--root", self.repo] + list(extra), env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.decode()

    def ui_line(self, out):
        return next(l for l in out.splitlines() if l.startswith("UI_STANDARD.md"))

    def test_fixture_1_an_edit_before_any_read_or_load_counts_1(self):
        self.conf()
        self.transcript("aaaaaaaa-1111", [("edit", "apps/web/x.tsx", "2026-12-01T09:05:00Z")])
        out = self.audit()
        line = self.ui_line(out)
        self.assertIn("1 of 1", line)
        self.assertIn("UI edit without the standard", line)
        self.assertIn("aaaaaaaa", line)
        self.assertNotIn("aaaaaaaa-1111", out)    # short ids only
        self.assertIn("read is not obeyed: check 4 grades the result", out)

    def test_fixture_2_read_first_counts_0(self):
        self.conf()
        self.transcript("bbbbbbbb-2222", [("read", "UI_STANDARD.md", "2026-12-01T09:04:00Z"),
                                          ("edit", "apps/web/x.tsx", "2026-12-01T09:05:00Z")])
        self.assertIn("0 of 1", self.ui_line(self.audit()))

    def test_a_load_record_before_the_edit_counts_0_and_after_counts_1(self):
        self.conf()
        self.transcript("cccccccc-3333", [("edit", "apps/web/x.tsx", "2026-12-01T09:05:00Z")])
        self.transcript("dddddddd-4444", [("edit", "apps/web/x.tsx", "2026-12-01T09:05:00Z")])
        self.log_load("cccccccc-3333", "UI_STANDARD.md", "path_glob_match", ts="2026-12-01T09:04:00Z")
        self.log_load("dddddddd-4444", "UI_STANDARD.md", "path_glob_match", ts="2026-12-01T09:06:00Z")
        line = self.ui_line(self.audit())
        self.assertIn("1 of 2", line)
        self.assertIn("dddddddd", line)
        self.assertNotIn("cccccccc", line)

    def test_an_edit_outside_ui_paths_is_not_in_scope(self):
        self.conf()
        self.transcript("eeeeeeee-5555", [("edit", "server/api.ts", "2026-12-01T09:05:00Z")])
        self.assertIn("0 of 1", self.ui_line(self.audit()))

    def test_architecture_scope_is_any_code_edit(self):
        self.write("ARCHITECTURE.md", "# A\n")
        self.transcript("ffffffff-6666", [("write", "server/api.ts", "2026-12-01T09:05:00Z")])
        self.transcript("99999999-7777", [("write", "notes.md", "2026-12-01T09:05:00Z")])
        line = next(l for l in self.audit().splitlines() if l.startswith("ARCHITECTURE.md"))
        self.assertIn("1 of 2", line)
        self.assertIn("ffffffff", line)

    def test_multiedit_counts_as_an_edit(self):
        self.conf()
        self.transcript("12121212-0000", [("multi", "apps/web/x.tsx", "2026-12-01T09:05:00Z")])
        self.assertIn("1 of 1", self.ui_line(self.audit()))

    def test_no_prompt_text_and_no_home_path_in_the_output(self):
        self.conf()
        self.transcript("aaaaaaaa-1111", [("edit", "apps/web/x.tsx", "2026-12-01T09:05:00Z")])
        for args in ((), ("--last", "5")):
            out = self.audit(*args)
            self.assertNotIn("zebra", out)
            self.assertNotIn(self.base, out)
            self.assertNotIn(os.path.expanduser("~"), out)
            self.assertNotIn(self.cfg, out)
        self.assertIn("apps/web/x.tsx", out)

    def test_last_n_takes_the_newest_sessions(self):
        self.conf()
        for i in range(3):
            sid = "%08d-0000" % i
            self.transcript(sid, [("edit", "apps/web/x.tsx", "2026-12-01T09:05:00Z")])
            p = os.path.join(self.cfg, "projects", self.folder(), sid + ".jsonl")
            os.utime(p, (1000000 + i * 100, 1000000 + i * 100))
        line = self.ui_line(self.audit("--last", "2"))
        self.assertIn("2 of 2", line)
        self.assertNotIn("00000000", line)

    def test_the_folder_is_found_by_the_cwd_when_the_name_rule_is_wrong(self):
        self.conf()
        self.transcript("abababab-1111", [("edit", "apps/web/x.tsx", "2026-12-01T09:05:00Z")], folder="odd-name")
        other = os.path.join(self.cfg, "projects", "elsewhere")
        os.makedirs(other)
        real_transcript(os.path.join(other, "zzzzzzzz-9.jsonl"), [{"type": "user", "cwd": "/not/this/repo"}])
        self.assertIn("1 of 1", self.ui_line(self.audit()))

    def test_no_transcripts_is_one_line_exit_0(self):
        self.conf()
        self.assertIn("no session transcripts", self.audit())

    def test_bad_lines_in_a_transcript_are_skipped(self):
        self.conf()
        self.transcript("cdcdcdcd-1", [("edit", "apps/web/x.tsx", "2026-12-01T09:05:00Z")])
        p = os.path.join(self.cfg, "projects", self.folder(), "cdcdcdcd-1.jsonl")
        # odd transcript: corrupt and empty lines after real records
        with open(p, "a") as fh:
            fh.write("{broken\n\n[1]\n")
        self.assertIn("1 of 1", self.ui_line(self.audit()))

    def test_a_load_in_the_same_second_as_the_edit_counts_as_before(self):
        self.conf()
        self.transcript("a1a1a1a1-1", [("edit", "apps/web/x.tsx", "2026-12-01T09:05:00.100Z")])
        self.transcript("b2b2b2b2-2", [("edit", "apps/web/x.tsx", "2026-12-01T09:05:00.100Z")])
        self.log_load("a1a1a1a1-1", "UI_STANDARD.md", "path_glob_match", ts="2026-12-01T09:05:00Z")   # tie: before
        self.log_load("b2b2b2b2-2", "UI_STANDARD.md", "path_glob_match", ts="2026-12-01T09:05:01Z")   # next second: after
        line = self.ui_line(self.audit())
        self.assertIn("1 of 2", line)
        self.assertIn("b2b2b2b2", line)
        self.assertNotIn("a1a1a1a1", line)

    def test_a_folder_shared_by_two_repo_names_keeps_only_this_repos_files(self):
        dotted = os.path.join(self.base, "w", "my.repo")
        dashed = os.path.join(self.base, "w", "my-repo")
        for d in (dotted, dashed):
            os.makedirs(d)
        with open(os.path.join(dotted, "UI_STANDARD.md"), "w") as fh:
            fh.write("# UI\n")
        with open(os.path.join(dotted, "agent_repo.conf"), "w") as fh:
            fh.write("ui_paths=apps/web/**\n")
        subprocess.run(["git", "init", "-q", dotted], check=True)
        folder = re.sub(r"[^A-Za-z0-9]", "-", dotted)
        self.assertEqual(folder, re.sub(r"[^A-Za-z0-9]", "-", dashed))
        self.transcript("c3c3c3c3-1", [("edit", "apps/web/x.tsx", "2026-12-01T09:05:00Z")], folder=folder, cwd=dotted)
        for i in range(3):
            self.transcript("d4d4d4d4-%d" % i, [("edit", "apps/web/x.tsx", "2026-12-01T09:05:00Z")], folder=folder, cwd=dashed)
        r = run(TOOL, ["sessions", "--root", dotted], env=self.env)
        out = r.stdout.decode()
        self.assertIn("1 of 1", self.ui_line(out))
        self.assertNotIn("d4d4d4d4", out)

    def test_an_adr_area_counts_edits_before_the_adr_was_read(self):
        self.write("docs/adr/0001-api.md", "# 1\n\nArea: `apps/api/**`\n\nUse REST.\n")
        self.write("docs/adr/0002-none.md", "# 2\n\nNo area named.\n")
        self.transcript("e5e5e5e5-1", [("edit", "apps/api/a.ts", "2026-12-01T09:05:00Z")])
        self.transcript("f6f6f6f6-2", [("read", "docs/adr/0001-api.md", "2026-12-01T09:04:00Z"),
                                       ("edit", "apps/api/a.ts", "2026-12-01T09:05:00Z")])
        self.transcript("a7a7a7a7-3", [("edit", "other/b.ts", "2026-12-01T09:05:00Z")])
        out = self.audit()
        line = next(l for l in out.splitlines() if l.startswith("docs/adr/0001-api.md"))
        self.assertIn("1 of 3", line)
        self.assertIn("e5e5e5e5", line)
        self.assertNotIn("f6f6f6f6", line)
        self.assertNotIn("0002-none", "\n".join(l for l in out.splitlines() if l.startswith("docs/adr/0002") and "1 of" in l))


class TestTune(Fixture):
    """repo-rules-tune: scope facts read through agent_conf, not-audited lines, the silent-hook warning."""

    def audit(self):
        r = run(TOOL, ["sessions", "--root", self.repo], env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.decode()

    def edit_session(self):
        self.transcript("a1a1a1a1-1", [("edit", "apps/web/x.tsx", "2026-12-01T09:05:00Z")])

    def test_a_empty_ui_paths_says_not_audited(self):
        self.write("agent_repo.conf", "version=1\nui_paths=\n")
        self.write("UI_STANDARD.md", "# UI\n")
        self.edit_session()
        out = self.audit()
        self.assertIn("UI_STANDARD.md: not audited (ui_paths is empty in agent_repo.conf)", out)
        self.assertNotIn("0 of", out)

    def test_a2_no_ui_paths_line_at_all_says_not_audited(self):
        self.write("UI_STANDARD.md", "# UI\n")
        self.edit_session()
        out = self.audit()
        self.assertIn("UI_STANDARD.md: not audited (ui_paths is empty in agent_repo.conf)", out)

    def test_b_ui_paths_with_spaces_is_read(self):
        self.write("agent_repo.conf", "version=1\nui_paths = apps/web/**\n")
        self.write("UI_STANDARD.md", "# UI\n")
        self.edit_session()
        out = self.audit()
        self.assertIn("UI_STANDARD.md: 1 of 1", out)
        self.assertNotIn("not audited", out)

    def test_b2_the_last_ui_paths_line_wins(self):
        self.write("agent_repo.conf", "version=1\nui_paths=other/**\nui_paths = apps/web/**\n")
        self.write("UI_STANDARD.md", "# UI\n")
        self.edit_session()
        self.assertIn("UI_STANDARD.md: 1 of 1", self.audit())

    def test_c_an_adr_with_no_area_says_not_audited(self):
        self.write("docs/adr/x.md", "# X\n\nNo area named.\n")
        self.edit_session()
        out = self.audit()
        self.assertIn("docs/adr/x.md: not audited (no Area: path)", out)
        self.assertNotIn("docs/adr/x.md: 0 of", out)

    def test_e_ui_standard_names_the_ui_scope_doc(self):
        self.write("agent_repo.conf", "version=1\nui_paths=apps/web/**\nui_standard=docs/UI_STANDARDS.md\n")
        self.write("docs/UI_STANDARDS.md", "# UI\n")
        self.edit_session()
        out = self.audit()
        self.assertIn("docs/UI_STANDARDS.md: 1 of 1", out)

    def test_e2_ui_standard_set_but_default_file_ignored(self):
        self.write("agent_repo.conf", "version=1\nui_paths=apps/web/**\nui_standard=docs/UI_STANDARDS.md\n")
        self.write("UI_STANDARD.md", "# UI\n")
        self.edit_session()
        self.assertNotIn("UI_STANDARD.md: 1 of", self.audit().replace("docs/UI_STANDARDS.md", ""))

    def test_d_loads_with_rule_docs_lists_only_those(self):
        self.write("CLAUDE.md")
        self.write("ARCHITECTURE.md")
        self.write("rules/a.md")
        self.write("agent_repo.conf", "version=1\nrule_docs=rules/*.md\n")
        self.log_load("s1", "rules/a.md")
        out = run(TOOL, ["loads", "--root", self.repo], env=self.env).stdout.decode()
        self.assertIn("rules/a.md  1 load", out)
        self.assertNotIn("CLAUDE.md", out)
        self.assertNotIn("ARCHITECTURE.md", out)

    WARN = "hook set but no load logged in 7 days: check the hook"

    def hooks(self, root):
        self.write(os.path.relpath(os.path.join(root, "hooks", "hooks.json"), self.repo),
                   json.dumps({"hooks": {"InstructionsLoaded": [{"hooks": [{"type": "command", "command": "x"}]}]}}))

    def loads(self, plugin):
        env = dict(self.env, CLAUDE_PLUGIN_ROOT=plugin)
        return run(TOOL, ["loads", "--root", self.repo], env=env).stdout.decode()

    def test_h_old_log_and_hook_set_in_the_plugin_warns(self):
        self.write("CLAUDE.md")
        plugin = os.path.join(self.base, "plugin")
        self.hooks(plugin)
        self.log_load("s1", "CLAUDE.md", ts="2020-01-01T00:00:00Z")
        out = self.loads(plugin)
        self.assertEqual(out.splitlines().count(self.WARN), 1, out)

    def test_h2_hook_set_in_this_repo_warns(self):
        self.write("CLAUDE.md")
        self.hooks(self.repo)
        self.log_load("s1", "CLAUDE.md", ts="2020-01-01T00:00:00Z")
        self.assertIn(self.WARN, self.loads(os.path.join(self.base, "nowhere")))

    def test_h3_a_fresh_log_line_does_not_warn(self):
        self.write("CLAUDE.md")
        plugin = os.path.join(self.base, "plugin")
        self.hooks(plugin)
        self.log_load("s1", "CLAUDE.md", ts=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        self.assertNotIn(self.WARN, self.loads(plugin))

    def test_h4_no_hook_entry_anywhere_does_not_warn(self):
        self.write("CLAUDE.md")
        self.log_load("s1", "CLAUDE.md", ts="2020-01-01T00:00:00Z")
        self.assertNotIn(self.WARN, self.loads(os.path.join(self.base, "nowhere")))


class TestBashReads(Fixture):
    """A Bash read of a scoped doc counts as a read (heuristic)."""

    conf = TestSessions.conf
    audit = TestSessions.audit
    ui_line = TestSessions.ui_line

    def bash_then_edit(self, cmd):
        self.conf()
        self.transcript("b1b1b1b1-1", [("bash", cmd, "2026-12-01T09:04:00Z"),
                                       ("edit", "apps/web/x.tsx", "2026-12-01T09:05:00Z")])
        return self.audit()

    def test_a_cat_of_the_doc_counts_as_a_read(self):
        out = self.bash_then_edit("cat UI_STANDARD.md")
        self.assertIn("0 of 1", self.ui_line(out))
        self.assertIn("reads 1", out)

    def test_a_sed_head_pipe_naming_the_doc_by_its_path_counts(self):
        self.write("docs/UI_STANDARD.md", "# UI\n")
        out = self.bash_then_edit("sed -n 1,40p docs/UI_STANDARD.md | head")
        self.assertIn("0 of 1", self.ui_line(out))

    def test_an_append_into_the_doc_is_not_a_read(self):
        self.assertIn("1 of 1", self.ui_line(self.bash_then_edit("echo x >> UI_STANDARD.md")))

    def test_a_read_of_another_file_is_not_a_read(self):
        self.assertIn("1 of 1", self.ui_line(self.bash_then_edit("grep -n foo apps/web/x.tsx")))

    def test_write_only_forms_are_not_reads(self):
        for cmd in ("cat a.txt > UI_STANDARD.md", "sed -i s/a/b/ UI_STANDARD.md", "echo x | tee UI_STANDARD.md"):
            self.assertIn("1 of 1", self.ui_line(self.bash_then_edit(cmd)), cmd)

    def test_a_read_after_an_and_and_counts(self):
        self.assertIn("0 of 1", self.ui_line(self.bash_then_edit("cd /tmp && grep -c x ./UI_STANDARD.md")))

    def test_the_output_says_it_is_a_heuristic(self):
        self.assertIn("heuristic", self.bash_then_edit("ls"))

    def test_the_usage_names_the_adr_scope(self):
        out = run(TOOL, ["--help"]).stdout.decode()
        self.assertIn("ADR", out)


class TestHelp(Fixture):
    def test_help_prints_usage_and_exits_0(self):
        for flag in ("--help", "-h"):
            r = run(TOOL, [flag])
            self.assertEqual(r.returncode, 0)
            out = r.stdout.decode()
            self.assertIn("loads", out)
            self.assertIn("sessions", out)
        r = run(HOOK, ["--help"], stdin="")
        self.assertEqual((r.returncode, r.stderr), (0, b""))

    def test_a_bad_command_exits_2(self):
        self.assertEqual(run(TOOL, ["nope"]).returncode, 2)


if __name__ == "__main__":
    unittest.main()
