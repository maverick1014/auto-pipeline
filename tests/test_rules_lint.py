"""bin/agent-rules-lint.sh (requirements/repo-rules.md, Checks item 1; examples 1-7)."""
import json
import os
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "bin", "agent-rules-lint.sh")

CLEAN_CLAUDE = "# Repo\n\nRun `make test` before a commit.\nSee `ARCHITECTURE.md` for the code map.\n"
CLEAN_ARCH = "# Architecture\n\nThe api talks to the store through one module.\n"


class LintCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = os.path.realpath(self._tmp.name)

    def write(self, rel, text):
        path = os.path.join(self.dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)

    def clean(self):
        self.write("CLAUDE.md", CLEAN_CLAUDE)
        self.write("ARCHITECTURE.md", CLEAN_ARCH)

    def lint(self, *args):
        return subprocess.run([SCRIPT, *args], cwd=self.dir, capture_output=True, text=True, timeout=60)

    def findings(self, r):
        return [l for l in r.stdout.splitlines() if l.strip() and not l.startswith("hint:")]


class Examples(LintCase):
    def test_1_claude_md_over_200_lines(self):
        self.write("CLAUDE.md", "# Repo\n" + "".join("Line %d is here.\n" % i for i in range(249)))
        r = self.lint()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(self.findings(r), ["CLAUDE.md: 250 lines (max 200)"])

    def test_1b_exactly_200_lines_is_fine(self):
        self.write("CLAUDE.md", "# Repo\n" + "".join("Line %d is here.\n" % i for i in range(199)))
        self.assertEqual(self.findings(self.lint()), [])

    def test_2_pointer_to_missing_file(self):
        self.clean()
        self.write("CLAUDE.md", CLEAN_CLAUDE + "Read [the guide](docs/missing.md) first.\n")
        r = self.lint()
        self.assertEqual(r.returncode, 1)
        self.assertIn("CLAUDE.md:5: pointer to a missing file: docs/missing.md", r.stdout)

    def test_2b_backticked_md_pointer_and_existing_ones_ok(self):
        self.clean()
        self.write("docs/there.md", "# There\n\nSome real content lives here.\n")
        self.write("CLAUDE.md", CLEAN_CLAUDE + "Also `docs/gone.md` and `docs/there.md` and [x](https://example.com/a.md) and [y](#top).\n")
        out = self.lint().stdout
        self.assertIn("pointer to a missing file: docs/gone.md", out)
        self.assertNotIn("there.md", out)
        self.assertNotIn("example.com", out)
        self.assertNotIn("stale path: docs/gone.md", out)

    def test_3_agents_md_second_copy_vs_symlink_vs_pointer(self):
        self.clean()
        self.write("AGENTS.md", "# Agents\n\nA different set of words about the build.\nAnd a second line of them.\n")
        r = self.lint()
        self.assertEqual(r.returncode, 1)
        self.assertIn("AGENTS.md: second copy of CLAUDE.md", r.stdout)
        os.remove(os.path.join(self.dir, "AGENTS.md"))
        os.symlink("CLAUDE.md", os.path.join(self.dir, "AGENTS.md"))
        r = self.lint()
        self.assertEqual((r.returncode, self.findings(r)), (0, []), r.stdout)
        os.remove(os.path.join(self.dir, "AGENTS.md"))
        self.write("AGENTS.md", "See CLAUDE.md for the rules.\n")
        r = self.lint()
        self.assertEqual((r.returncode, self.findings(r)), (0, []), r.stdout)

    def test_3b_agents_md_alone_is_not_a_copy(self):
        self.write("AGENTS.md", "# Agents\n\nBuild with make.\nTest with make test.\n")
        self.assertEqual(self.findings(self.lint()), [])

    def test_4_empty_doc(self):
        self.clean()
        self.write("GLOSSARY.md", "# Glossary\n\n## Terms\n\n")
        r = self.lint()
        self.assertEqual(r.returncode, 1)
        self.assertIn("GLOSSARY.md: empty doc", r.stdout)

    def test_5_stale_path(self):
        self.clean()
        self.write("CLAUDE.md", CLEAN_CLAUDE + "The entry is `src/old.ts`.\n")
        r = self.lint()
        self.assertEqual(r.returncode, 1)
        self.assertIn("CLAUDE.md:5: stale path: src/old.ts", r.stdout)

    def test_5b_stale_path_false_positives_are_skipped(self):
        self.clean()
        os.makedirs(os.path.join(self.dir, "src"))
        self.write("src/real.ts", "x\n")
        self.write("CLAUDE.md", CLEAN_CLAUDE + "\n".join([
            "Fine: `src/real.ts` and `src/real.ts:12`.",
            "Skipped: `https://x.io/a/b.js`, `src/*.ts`, `src/?.ts`, `<dir>/file.ts`, `${HOME}/a.sh`,",
            "`~/.claude/x.json`, `/etc/hosts`, `and/or`, `console.log`, `make test`, `--flag`, `dist/out.js`.",
            "```",
            "`src/in-a-block.ts`",
            "```",
        ]) + "\n")
        r = self.lint()
        self.assertEqual((r.returncode, self.findings(r)), (0, []), r.stdout)

    def test_5d_bare_file_name_found_in_a_sub_folder_is_fine(self):
        self.clean()
        self.write("apps/api/build.gradle", "x\n")
        self.write("CLAUDE.md", CLEAN_CLAUDE + "Edit `build.gradle` and `missing.gradle`.\n")
        out = self.lint().stdout
        self.assertIn("stale path: missing.gradle", out)
        self.assertNotIn("stale path: build.gradle", out)

    def test_5e_git_ignored_path_is_not_stale(self):
        self.clean()
        subprocess.run(["git", "init", "-q", self.dir], check=True)
        self.write(".gitignore", "agent_*.txt\n")
        self.write("CLAUDE.md", CLEAN_CLAUDE + "State is in `agent_state.txt` and `src/old.ts`.\n")
        out = self.lint().stdout
        self.assertNotIn("agent_state.txt", out)
        self.assertIn("stale path: src/old.ts", out)

    def test_5c_missing_file_in_existing_dir_is_stale(self):
        self.clean()
        os.makedirs(os.path.join(self.dir, "src"))
        self.write("CLAUDE.md", CLEAN_CLAUDE + "See `src/gone/`.\n")
        self.assertIn("stale path: src/gone/", self.lint().stdout)

    def test_6_same_rule_in_two_docs(self):
        self.clean()
        rule = "Every handler must validate its input before it touches the database."
        self.write("CLAUDE.md", CLEAN_CLAUDE + rule + "\n")
        self.write("ARCHITECTURE.md", CLEAN_ARCH + "- " + rule.lower().replace(".", "") + "\n")
        r = self.lint()
        self.assertEqual(r.returncode, 1)
        self.assertIn("said twice", r.stdout)
        self.assertIn("CLAUDE.md:5", r.stdout)

    def test_6b_short_sentence_twice_is_fine(self):
        self.clean()
        self.write("CLAUDE.md", CLEAN_CLAUDE + "Keep it small.\n")
        self.write("ARCHITECTURE.md", CLEAN_ARCH + "Keep it small.\n")
        self.assertEqual(self.findings(self.lint()), [])

    def test_6c_same_sentence_twice_in_one_doc_is_fine(self):
        self.clean()
        rule = "Every handler must validate its input before it touches the database."
        self.write("CLAUDE.md", CLEAN_CLAUDE + rule + "\n" + rule + "\n")
        self.assertNotIn("said twice", self.lint().stdout)

    def test_7_clean_repo_and_json(self):
        self.clean()
        r = self.lint()
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        r = self.lint("--json")
        self.assertEqual((r.returncode, json.loads(r.stdout)), (0, []))

    def test_7b_json_matches_text(self):
        self.clean()
        self.write("CLAUDE.md", CLEAN_CLAUDE + "The entry is `src/old.ts`.\n")
        self.write("docs/adr/0001-x.md", "# 1. X\n\nStatus: Superseded by 0002\n\nWe chose a thing.\n")
        text = self.lint()
        js = self.lint("--json")
        self.assertEqual(text.returncode, 1)
        self.assertEqual(js.returncode, 1)
        data = json.loads(js.stdout)
        self.assertEqual({k for d in data for k in d}, {"file", "line", "kind", "text"})
        kinds = sorted(d["kind"] for d in data)
        self.assertEqual(kinds, ["stale-path", "superseded"])
        for d in data:
            self.assertIn(d["file"], text.stdout)
            self.assertIn(d["text"], text.stdout)
        self.assertIn("docs/adr/0001-x.md:3: ADR superseded", text.stdout)

    def test_adr_not_superseded_is_fine(self):
        self.clean()
        self.write("docs/adr/0001-x.md", "# 1. X\n\n## Status\n\nAccepted\n\nWe chose a thing.\n")
        self.assertEqual(self.findings(self.lint()), [])

    def test_adr_status_heading_form(self):
        self.clean()
        self.write("docs/adr/0001-x.md", "# 1. X\n\n## Status\n\nSuperseded by 0002.\n\nWe chose a thing.\n")
        self.assertIn("ADR superseded", self.lint().stdout)

    def test_nested_claude_md_and_skipped_dirs(self):
        self.clean()
        self.write("apps/web/CLAUDE.md", "# Web\n\n## Nothing\n")
        self.write("node_modules/pkg/CLAUDE.md", "# x\n")
        self.write(".claude/rules/r.md", "# R\n")
        out = self.lint().stdout
        self.assertIn("apps/web/CLAUDE.md: empty doc", out)
        self.assertIn(".claude/rules/r.md: empty doc", out)
        self.assertNotIn("node_modules", out)

    def test_hint_does_not_change_exit(self):
        self.clean()
        self.write("CLAUDE.md", CLEAN_CLAUDE + "You must always format the code by hand.\nNever push without the lint hook.\n")
        r = self.lint("--hints")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("hint: CLAUDE.md:5:", r.stdout)
        self.assertNotIn("CLAUDE.md:6", r.stdout)
        js = json.loads(self.lint("--json", "--hints").stdout)
        self.assertEqual([d["kind"] for d in js], ["hint"])

    def test_root_option_and_usage(self):
        self.clean()
        r = subprocess.run([SCRIPT, "--root", self.dir], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertEqual(self.lint("--bogus").returncode, 2)
        self.assertEqual(self.lint("--root", os.path.join(self.dir, "nope")).returncode, 2)
        h = self.lint("--help")
        self.assertEqual(h.returncode, 0)
        self.assertIn("usage: agent-rules-lint.sh", h.stdout)

    def test_no_absolute_or_home_path_in_output(self):
        self.write("CLAUDE.md", "# R\n\nSee [a](docs/none.md) and `src/old.ts` and `${HOME}/x`.\n")
        self.write("AGENTS.md", "# A\n\nOther words entirely.\nMore of them here.\n")
        self.write("GLOSSARY.md", "# G\n")
        self.write("docs/adr/0001-a.md", "Status: superseded\n")
        for args in ((), ("--json",)):
            out = self.lint(*args).stdout
            self.assertTrue(out)
            self.assertNotIn(self.dir, out)
            self.assertNotIn(os.path.expanduser("~"), out)
            self.assertNotIn("/private/", out)


class Tune(LintCase):
    """repo-rules-tune: rule_docs, hints only with --hints, agent files may share a line."""

    RULE = "Every handler must validate its input before it touches the database."

    def test_d_rule_docs_set_scans_only_those_files(self):
        self.clean()
        self.write("CLAUDE.md", CLEAN_CLAUDE + "The entry is `src/old.ts`.\n")
        self.write("ARCHITECTURE.md", CLEAN_ARCH + "The entry is `src/older.ts`.\n")
        self.write("rules/a.md", "# A\n\nThe entry is `src/oldest.ts`.\n")
        self.write("agent_repo.conf", "version=1\nrule_docs = rules/*.md\n")
        out = self.lint().stdout
        self.assertIn("rules/a.md:3: stale path: src/oldest.ts", out)
        self.assertNotIn("CLAUDE.md", out)
        self.assertNotIn("ARCHITECTURE.md", out)

    def test_d2_rule_docs_empty_uses_the_default_set(self):
        self.clean()
        self.write("CLAUDE.md", CLEAN_CLAUDE + "The entry is `src/old.ts`.\n")
        self.write("agent_repo.conf", "version=1\nrule_docs=\n")
        self.assertIn("CLAUDE.md:5: stale path: src/old.ts", self.lint().stdout)

    def test_f_no_hint_line_without_hints_flag(self):
        self.clean()
        self.write("CLAUDE.md", CLEAN_CLAUDE + "You must always format the code by hand.\n")
        r = self.lint()
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertEqual(json.loads(self.lint("--json").stdout), [])
        r = self.lint("--hints")
        self.assertEqual(r.returncode, 0)
        self.assertIn("hint: CLAUDE.md:5:", r.stdout)
        self.assertEqual([d["kind"] for d in json.loads(self.lint("--json", "--hints").stdout)], ["hint"])

    def test_g_a_shared_line_in_two_agent_files_is_fine(self):
        self.clean()
        self.write("agents/a.md", "# A\n\n" + self.RULE + "\n")
        self.write("agents/b.md", "# B\n\n" + self.RULE + "\n")
        self.write(".claude/agents/c.md", "# C\n\n" + self.RULE + "\n")
        self.write("agent_repo.conf", "version=1\nrule_docs=agents/*.md,.claude/agents/*.md\n")
        self.assertNotIn("said twice", self.lint().stdout)

    def test_g2_a_pair_in_different_folders_is_still_said_twice(self):
        self.clean()
        self.write("agents/a.md", "# A\n\n" + self.RULE + "\n")
        self.write("rules/b.md", "# B\n\n" + self.RULE + "\n")
        self.write("agent_repo.conf", "version=1\nrule_docs=agents/*.md,rules/*.md\n")
        self.assertIn("said twice", self.lint().stdout)

    def test_h_an_extension_alone_is_not_a_pointer(self):
        self.clean()
        self.write("rules/a.md", "# A\n\nEvery doc ends in `.md` or `.py` here.\n")
        self.write("agent_repo.conf", "version=1\nrule_docs=rules/*.md\n")
        r = self.lint()
        self.assertNotIn("missing file", r.stdout)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_i_a_shared_line_in_two_skill_files_is_fine(self):
        self.clean()
        self.write("skills/a/SKILL.md", "# A\n\n" + self.RULE + "\n")
        self.write("skills/b/SKILL.md", "# B\n\n" + self.RULE + "\n")
        self.write(".claude/skills/c/SKILL.md", "# C\n\n" + self.RULE + "\n")
        self.write("agent_repo.conf", "version=1\nrule_docs=skills/*/SKILL.md,.claude/skills/*/SKILL.md\n")
        self.assertNotIn("said twice", self.lint().stdout)

    def test_j_a_skill_and_a_rule_file_are_still_said_twice(self):
        self.clean()
        self.write("skills/a/SKILL.md", "# A\n\n" + self.RULE + "\n")
        self.write("rules/b.md", "# B\n\n" + self.RULE + "\n")
        self.write("agent_repo.conf", "version=1\nrule_docs=skills/*/SKILL.md,rules/*.md\n")
        self.assertIn("said twice", self.lint().stdout)


if __name__ == "__main__":
    unittest.main()
