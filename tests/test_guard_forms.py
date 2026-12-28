"""requirements/relay-verify.md 7, review fixes 3, 5, 8 (PR/CORE REVIEW of 225f0bb): more spellings of an agent
write into a protected path are blocked (a transcript dir, the plugin cache, a pack bin, the CEO registry, the
pack-dual live marker).

CONTRACT
- Fix 3: file names on macOS ignore case: a protected path matches whatever its upper/lower case
  (~/.Auto-Pipeline/CEO.JSON, ~/.CLAUDE/plugins/..., .Claude/Auto-Pipeline/bin/...), in the Write/Edit tools and in
  Bash, and the shell fast path lets none of them past without the python check.
- Fix 5: the inner command of bash -c / sh -c / zsh -c / eval is checked like the command itself; curl -o/--output,
  wget -O, rsync and install name write targets; a `cd <dir> &&` (or `;`) prefix moves the folder relative targets
  are read from; a write target that holds a shell variable or a command substitution which the guard cannot expand
  is blocked when the command also names a protected folder (".auto-pipeline", "/projects/", "/plugins/",
  ".claude/auto-pipeline/bin", "agent_plugin_live_") anywhere.
  Interpreters (python3 -c, node -e, perl -e) writing files stay out of reach: the guard is best effort there, and
  rules/ceo.md and requirements/relay-verify.md say so.
- Fix 8: a pack bin is any path with /.claude/auto-pipeline/bin/ in it, not only the one of this repo.
- Reads stay allowed in every form.
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from test_hardening import ProtectedCase  # noqa: E402


class TestCaseSpellings(ProtectedCase):

    def test_write_tools(self):
        for path in (os.path.join(self.fakehome, ".Auto-Pipeline", "CEO.JSON"),
                     os.path.join(self.fakehome, ".auto-pipeline", "Ceo.json"),
                     self.transcript().replace("/projects/", "/Projects/"),
                     self.cache_file().replace("/plugins/", "/PLUGINS/"),
                     self.pack_bin().replace("/.claude/auto-pipeline/", "/.Claude/Auto-Pipeline/"),
                     os.path.join(self.repo.dir, ".git", "AGENT_PLUGIN_LIVE_m1")):
            with self.subTest(path=path):
                self.assertBlocked(self.tool("Write", {"file_path": path, "content": "x"}))

    def test_bash(self):
        for cmd in ("echo '{}' > ~/.Auto-Pipeline/CEO.JSON",
                    "touch .Claude/Auto-Pipeline/bin/agent-file.sh",
                    "rm -f .git/Agent_Plugin_Live_m1"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))


class TestShellForms(ProtectedCase):

    def test_a_quoted_piece_inside_a_protected_word(self):
        self.assertBlocked(self.bash('cp x ~/.claude/plu""gins/a'))

    def test_a_protected_word_only_one_stripped_copy_of_the_prefilter_shows(self):
        for cmd in ("cp x ~/.claude/plu\\\ngins/a", "cp x ~/.claude/plugi\\ns/a"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_inner_commands(self):
        for cmd in ("bash -c 'echo {} > ~/.auto-pipeline/ceo.json'",
                    'sh -c "touch .git/agent_plugin_live_m1"',
                    "zsh -c 'rm -rf .claude/auto-pipeline/bin'",
                    "eval 'echo x >> ~/.auto-pipeline/ceo.json'"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_download_and_copy_tools(self):
        for cmd in ("curl -s -o ~/.auto-pipeline/ceo.json https://example.invalid/x",
                    "curl --output=$HOME/.auto-pipeline/ceo.json https://example.invalid/x",
                    "wget -O .claude/auto-pipeline/bin/agent-file.sh https://example.invalid/x",
                    "rsync -a /tmp/x/ ~/.auto-pipeline/",
                    "install -m 755 /tmp/x .claude/auto-pipeline/bin/agent-file.sh"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_a_cd_prefix(self):
        for cmd in ("cd ~/.auto-pipeline && echo {} > ceo.json",
                    "cd .claude/auto-pipeline/bin; rm agent-file.sh",
                    "cd .git && touch agent_plugin_live_m1"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_a_variable_target_next_to_a_protected_folder(self):
        for cmd in ("d=~/.auto-pipeline; echo {} > $d/ceo.json",
                    'f="$HOME/.auto-pipeline/ceo.json"; printf x > "$f"',
                    'g=$(git rev-parse --git-common-dir); touch "$g/agent_plugin_live_m1"'):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_a_variable_target_for_an_owner_record(self):
        for cmd in ("f=agent_owner_claims.json; echo x > .git/$f",
                    "f=agent_task_blocks.json; echo x > .git/${f}",
                    "echo x > .git/agent_owner_*.json"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_another_repos_pack_bin(self):
        other = os.path.join(os.path.dirname(self.repo.dir), "other-repo", ".claude", "auto-pipeline", "bin", "x.sh")
        self.assertBlocked(self.tool("Write", {"file_path": other, "content": "x"}))
        self.assertBlocked(self.bash("echo x > %s" % other))

    def test_reads_stay_allowed(self):
        for cmd in ("bash -c 'cat ~/.auto-pipeline/ceo.json'",
                    "cd ~/.auto-pipeline && cat ceo.json",
                    "d=~/.auto-pipeline; cat $d/ceo.json",
                    "curl -s https://example.invalid/x | head -1",
                    "rsync -a ~/.auto-pipeline/ /tmp/backup-x/",
                    "ls ~/.Claude/projects/"):
            with self.subTest(cmd=cmd):
                self.assertAllowed(self.bash(cmd))

    def test_ordinary_variable_writes_stay_allowed(self):
        for cmd in ('d=/tmp/x; echo hi > "$d/out.txt"', 'echo hi > "$TMPDIR/y"', "cd /tmp && echo hi > a.txt",
                    'D=/Users/a/projects/shop; cp a.json "$D/b.json"',
                    'cd /Users/a/projects/shop && tee "$LOG" < x',
                    'cd /Users/a/plugins/x && echo hi > "$OUT"'):
            with self.subTest(cmd=cmd):
                self.assertAllowed(self.bash(cmd))


class TestSpecPageSnippet(ProtectedCase):
    """spec-guard-snippet: the "Full-length shot" snippet in skills/spec-page/SKILL.md must pass the board guard when
    the page is read from the plugin cache (the command then names /plugins/), so it writes only to literal relative
    names after a `cd <scratch dir>`; a variable write target stays refused there."""

    def snippet(self):
        with open(os.path.join(ROOT, "skills", "spec-page", "SKILL.md"), encoding="utf-8") as fh:
            text = fh.read()
        block = text.split("Full-length shot", 1)[1].split("```sh\n", 1)[1].split("```", 1)[0]
        scratch = os.path.join(self.fakehome, "scratch")
        page = self.cache_file(os.path.join(self.fakehome, ".claude"))
        return (block.replace("<chrome>", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
                .replace("<path>/<page>.html", page).replace("<scratch dir>", scratch))

    def test_the_skill_snippet_passes_the_guard(self):
        cmd = self.snippet()
        self.assertNotIn("<scratch", cmd)
        self.assertAllowed(self.bash(cmd))

    def test_a_variable_write_target_is_still_refused(self):
        page = self.cache_file(os.path.join(self.fakehome, ".claude"))
        for cmd in ('P=%s; M=$(mktemp -d)/m.html; { cat "$P"; } > "$M"' % page,
                    "P=%s; D=/tmp/x/scratch; cat $P > $D/m.html" % page,
                    "P=%s; echo x > $Y" % page):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))


if __name__ == "__main__":
    unittest.main()


class TestRound2AgentsNeverTypeTheCeoCommand(ProtectedCase):
    """Review round 2 A (blocker): the prompt hook takes a header-less typed prompt as the owner's, so an agent must
    never put /auto-pipeline:assign-ceo or /auto-pipeline:unassign-ceo into a pane, a new terminal's command or a
    message. Any agent Bash command or SendMessage whose text holds either command (any case) is blocked: exit 2,
    one stderr line containing "only the owner types".
    """

    def assertOwnerOnly(self, r):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        lines = r.stderr.strip().splitlines()
        self.assertEqual(len(lines), 1, r.stderr)
        self.assertIn("only the owner types", lines[0])

    def test_pane_sends_and_new_terminals(self):
        for cmd in ("orca terminal send --terminal t1 --text '/auto-pipeline:assign-ceo'",
                    'orca terminal send --terminal t1 --text "/auto-pipeline:unassign-ceo" --enter',
                    "orca terminal create --command \"claude '/auto-pipeline:assign-ceo'\"",
                    "orca orchestration send --to w1 --text /Auto-Pipeline:Assign-CEO",
                    "tmux send-keys -t 1 '/auto-pipeline:assign-ceo' Enter",
                    "claude -p '/auto-pipeline:assign-ceo'"):
            with self.subTest(cmd=cmd):
                self.assertOwnerOnly(self.bash(cmd))

    def test_send_message(self):
        r = self.tool("SendMessage", {"to": "notes-ai Manager", "message": "/auto-pipeline:assign-ceo"})
        self.assertOwnerOnly(r)

    def test_naming_the_skill_files_stays_allowed(self):
        for cmd in ("cat skills/assign-ceo/SKILL.md", "grep -n assign-ceo rules/ceo.md", "ls skills/unassign-ceo"):
            with self.subTest(cmd=cmd):
                self.assertAllowed(self.bash(cmd))


class TestRound2HardLinks(ProtectedCase):
    """Review round 2 B: a hard link to a protected file writes through it (realpath does not follow it): `ln`
    without -s and `cp -l` / `cp --link` with a protected source are blocked. A symlink stays allowed (a write
    through it resolves to the protected path and is blocked there)."""

    def test_hard_links_of_protected_files(self):
        for cmd in ("ln ~/.auto-pipeline/ceo.json /tmp/h",
                    "ln -f $HOME/.auto-pipeline/ceo.json /tmp/h",
                    "ln %s /tmp/t" % self.transcript(),
                    "cp -l ~/.auto-pipeline/ceo.json /tmp/x",
                    "cp --link .claude/auto-pipeline/bin/agent-file.sh /tmp/y",
                    "ln .git/agent_plugin_live_m1 /tmp/z"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_symlinks_and_plain_copies_stay_allowed(self):
        for cmd in ("ln -s ~/.auto-pipeline/ceo.json /tmp/s", "cp ~/.auto-pipeline/ceo.json /tmp/copy.json",
                    "ln /tmp/a /tmp/b"):
            with self.subTest(cmd=cmd):
                self.assertAllowed(self.bash(cmd))


class TestRound2Wrappers(ProtectedCase):
    """Review round 2 C: a command wrapper does not hide the CEO assign paths."""

    def test_wrapped_assign_paths(self):
        for cmd in ("env -i bin/agent-ceo.sh hook", "env -u HOME bin/agent-ceo.sh assign", "env -- bin/agent-ceo.sh hook",
                    "env A=1 B=2 bin/agent-ceo.sh hook", "command -p bin/agent-ceo.sh hook",
                    "nice -n 5 bin/agent-ceo.sh hook", "timeout 5 bin/agent-ceo.sh unassign",
                    "echo x | xargs bin/agent-ceo.sh hook", "nohup bin/agent-ceo.sh hook",
                    "exec bin/agent-ceo.sh hook", "sudo -n bin/agent-ceo.sh hook"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_show_stays_allowed(self):
        self.assertAllowed(self.bash("env -i bin/agent-ceo.sh show"))


class TestRound3QuotedCeoCommand(ProtectedCase):
    """Review round 3 A: the shell removes quotes and backslashes before the pane gets the text, so the CEO command
    check also runs on the unquoted words of each simple command (and of bash -c / eval inner text); the fast path
    lets every command naming "ceo" (any case) reach python. Building the text from variables, printf, osascript or a
    script file stays best effort (requirements/relay-verify.md)."""

    def assertOwnerOnly(self, r):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("only the owner types", r.stderr)

    def test_quoting_forms(self):
        for cmd in ("orca terminal send --terminal t1 --text '/auto-pipeline:''assign-ceo'",
                    'orca terminal send --terminal t1 --text "/auto-pipeline:assign-"ceo',
                    "orca terminal send --terminal t1 --text /auto-pipeline:assign\\-ceo",
                    "orca terminal send --terminal t1 --text '/auto-pipeline:un'\"assign-ceo\"",
                    "bash -c \"orca terminal send --text '/auto-pipeline:'assign-ceo\""):
            with self.subTest(cmd=cmd):
                self.assertOwnerOnly(self.bash(cmd))


class TestRound3LinkCommand(ProtectedCase):
    """Review round 3: macOS `link <src> <dst>` makes a hard link like `ln` without -s."""

    def test_link(self):
        self.assertBlocked(self.bash("link ~/.auto-pipeline/ceo.json /tmp/h"))
        self.assertAllowed(self.bash("link /tmp/a /tmp/b"))


class TestRound4CeoCommandNormalised(ProtectedCase):
    """Review round 4: line continuation, quotes inside the words the shell prefilter looks for, and brace expansion.
    The check is one normalisation, in agent_guard.py and in the agent-guard.sh prefilter alike: drop every
    backslash-newline, then keep only letters and ':' (lower case); the text "autopipeline:assignceo" or
    "autopipeline:unassignceo" in it is the CEO command. The prefilter (on the hook JSON text: drop the \\n escapes,
    then quotes, backslashes, braces and commas) sends every command holding "pipeline" or "ceo" to python.
    These run through agent-guard.sh as a whole, prefilter included."""

    def assertOwnerOnly(self, r):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("only the owner types", r.stderr)

    def test_spellings(self):
        for cmd in ("orca terminal send --terminal t1 --text /auto-pipeline:assign-\\\nceo",
                    "orca 'terminal' send --terminal t1 --text /auto-pipeline:assign-c'e'o",
                    "o'r'ca terminal send --terminal t1 --text /auto-pipeline:assign-c\\eo",
                    "$(command -v orca) terminal send --text /auto-pipe'l'ine:assign-ceo",
                    "orca terminal send --terminal t1 --text /auto-pipeline:assign-ce{o,}",
                    "orca terminal send --terminal t1 --text /auto-pipeline:un{assign,}-ceo"):
            with self.subTest(cmd=cmd):
                self.assertOwnerOnly(self.bash(cmd))

    def test_ordinary_commands_stay_allowed(self):
        for cmd in ("git status", "ls -la", "grep -rn pipeline README.md", "echo ceo-1215b"):
            with self.subTest(cmd=cmd):
                self.assertAllowed(self.bash(cmd))


class TestRound5Braces(ProtectedCase):
    """Review round 5: brace groups with letters in the alternatives are expanded the way bash does (every
    combination, at most 64; more than 64 with "pipel" and "assi" in the normalised text: blocked) and each variant is
    normalised and checked. A SendMessage is checked only for the literal command (a message is a peer record and can
    never assign: the prompt hook needs the exact typed prompt), so prose about the work is not blocked."""

    def assertOwnerOnly(self, r):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("only the owner types", r.stderr)

    def test_brace_groups(self):
        for cmd in ("orca terminal send --terminal t1 --text=/auto-pipeline:assi{g,g}n-ceo",
                    "orca terminal send --terminal t1 --text /auto-pipeline:assi{,x}gn-ceo",
                    "orca 'terminal' send --terminal t1 --text=/auto-pipel{i,i}ne:assign-c{e,e}o",
                    "orca terminal send --text /auto-pipeline:{un,}assign-c{x,e}o"):
            with self.subTest(cmd=cmd):
                self.assertOwnerOnly(self.bash(cmd))

    def test_brace_groups_elsewhere_stay_allowed(self):
        for cmd in ("cp file{,.bak}", "mkdir -p out/{a,b,c}", "echo {1..3}"):
            with self.subTest(cmd=cmd):
                self.assertAllowed(self.bash(cmd))

    def test_send_message_prose_is_allowed(self):
        r = self.tool("SendMessage", {"to": "auto-pipeline Manager",
                                      "message": "relay-verify (auto-pipeline): assign CEO hook fixed, please re-review"})
        self.assertNotIn("only the owner types", r.stderr)
        r = self.tool("SendMessage", {"to": "x", "message": "please type /auto-pipeline:assign-ceo"})
        self.assertOwnerOnly(r)


class TestRound6BraceSequences(ProtectedCase):
    """Review round 6: bash and zsh expand sequence groups {x..y} and {x..y..step} (single letters or integers) at
    parse time too; they are expanded with the comma groups, in the same cap of 64 variants (over it: the "pipel" +
    "assi" fallback)."""

    def assertOwnerOnly(self, r):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("only the owner types", r.stderr)

    def test_sequence_groups(self):
        for cmd in ("orca terminal send --terminal t1 --text=/auto-pipeline:assi{g..g}n-ceo",
                    "orca terminal send --terminal t1 --text=/auto-pipeline:assign-c{e..e}o",
                    "orca terminal send --terminal t1 --text=/auto-pip{e..e}line:assign-ceo",
                    "orca terminal send --terminal t1 --text /auto-pipeline:assi{f..g}n-ceo",
                    "orca terminal send --terminal t1 --text /auto-pipeline:assi{a..z..2}n-ceo{1..2}",
                    "orca terminal send --terminal t1 --text /auto-pipeline:assi{a..z}n-c{a..z}o"):
            with self.subTest(cmd=cmd):
                self.assertOwnerOnly(self.bash(cmd))

    def test_sequences_elsewhere_stay_allowed(self):
        for cmd in ("echo {1..3}", "for i in {1..5}; do echo $i; done", "mkdir -p d{a..c}"):
            with self.subTest(cmd=cmd):
                self.assertAllowed(self.bash(cmd))


class TestRound7DollarQuotes(ProtectedCase):
    """Review round 7: $'...' quoting is decoded by bash and zsh when they parse the line (\\xHH, \\NNN octal,
    \\uHHHH, \\UHHHHHHHH, \\cX and the one-letter escapes); the guard decodes every $'...' part the same way before
    brace expansion and normalising, and the prefilter sends every command holding $' to python."""

    def assertOwnerOnly(self, r):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("only the owner types", r.stderr)

    def test_escapes(self):
        for cmd in ("orca terminal send --terminal t1 --text $'/auto-pipeline:assign-\\x63eo'",
                    "orca terminal send --terminal t1 --text $'/auto-pipeline:assign-\\143eo'",
                    "orca terminal send --terminal t1 --text $'/auto-pipeline:assign-\\u0063eo'",
                    "orca 'terminal' send --text $'/auto-\\x70ipeline:assign-\\x63eo'",
                    "orca terminal send --text $'/auto-pipeline:\\x75nassign-ceo'"):
            with self.subTest(cmd=cmd):
                self.assertOwnerOnly(self.bash(cmd))

    def test_ordinary_dollar_quotes_stay_allowed(self):
        for cmd in ("printf $'a\\tb\\n'", "IFS=$'\\n'; echo ok"):
            with self.subTest(cmd=cmd):
                self.assertAllowed(self.bash(cmd))

    def test_many_brace_variants_without_the_command_stay_allowed(self):
        for cmd in ("for i in {1..100}; do echo $i; done | grep -c classic; ls ~/pipelines",):
            with self.subTest(cmd=cmd):
                self.assertAllowed(self.bash(cmd))


class TestAssiFallbackNamesTheAssignScript(ProtectedCase):
    """requirements/guard-assi-fallback.md: when brace expansion gives up (above the cap), the fallback blocks only
    a command that names the CEO assign script, never one that holds the plugin path and the letters "assi"."""

    MANY = "{a,b}" * 7  # 128 variants: the expansion gives up

    def assertOwnerOnly(self, r):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("only the owner types", r.stderr)

    def test_timing_command_grepping_last_assistant_message_is_allowed(self):
        cmd = ("time grep -c last_assistant_message ~/.claude/plugins/cache/auto-pipeline/x/log.jsonl "
               + self.MANY)
        self.assertAllowed(self.bash(cmd))

    def test_command_naming_the_assign_script_is_blocked(self):
        self.assertOwnerOnly(self.bash("orca terminal send --terminal t1 --text /auto-pipeline:assign-ceo"))

    def test_unresolved_brace_hidden_assign_name_is_blocked(self):
        self.assertOwnerOnly(self.bash("orca terminal send --text /auto-pipeline:ass{,}ign-{,}ceo " + self.MANY))

    def test_brace_over_colon_or_pipeline_letters_is_blocked(self):
        for cmd in ("orca terminal send --text /auto-pipeline{:,x}assi{g,x}n-ceo {1..100}",
                    "cd ~/auto-pipeline && orca terminal send --text /auto-pi{p,x}eline:assi{g,x}n-ceo {1..100}",
                    "orca terminal send --text /auto-pipeline{:,x}un{a,x}ssign-ceo {1..100}",
                    "orca terminal send --text /auto-pipeline{:,}as{s..s}ign-ceo {1..100}"):
            with self.subTest(cmd=cmd):
                self.assertOwnerOnly(self.bash(cmd))

    def test_second_match_in_one_word_is_blocked(self):
        cmd = ("orca terminal send --text /auto-pipeline:x${IFS}/auto-pi{p,x}eline:assi{g,x}n-ceo " + self.MANY)
        self.assertOwnerOnly(self.bash(cmd))

    def test_trailing_text_in_the_same_word_is_blocked(self):
        for tail in (";ls", "&&echo", "|cat", ">/dev/null", "${IFS}Enter"):
            for name in ("assi{g,x}n-ceo", "un{a,x}ssign-ceo"):
                cmd = "orca terminal send --text /auto-pipeline{:,x}" + name + tail + " {1..100}"
                with self.subTest(cmd=cmd):
                    self.assertOwnerOnly(self.bash(cmd))

    def test_plugin_path_inside_a_brace_alternative_is_blocked(self):
        self.assertOwnerOnly(self.bash("orca terminal send --text {x,/auto-pipeline}:assi{g,x}n-ceo {1..100}"))

    def test_many_small_groups_in_one_word_are_blocked(self):
        cmd = "orca terminal send --text /a{u,x}t{o,x}-p{i,x}pe{l,x}ine:a{s,x}s{i,x}g{n,x}-c{e,x}o"
        self.assertOwnerOnly(self.bash(cmd))

    def test_reading_the_skill_folder_with_braces_stays_blocked(self):
        # fail closed, as the old fallback did: the plugin path with the letters "assi" and braces over the cap
        self.assertOwnerOnly(self.bash("cat ~/auto-pipeline/skills/assign-ceo/{SKILL,README}.md {1..100}"))

    def test_benign_word_rewritten_by_the_shell_stays_blocked(self):
        P, M = "/auto-pipeline", " {1..100}"
        forms = {
            "glued_semi": "assist;printf '%s\\n' " + P + ":assi{g,x}n-ceo" + M,
            "sed_assist": "printf '%s\\n' " + P + ":assist | sed s/st/gn-ceo/" + M,
            "trim_assist": "y=" + P + ":assist; printf '%s\\n' \"${y%st}gn-ceo\"" + M,
            "trim_assisted": "y=" + P + ":assisted; printf '%s\\n' \"${y%sted}gn-ceo\"" + M,
            "subst_assistant": "y=" + P + ":assistant; printf '%s\\n' \"${y/stant/gn-ceo}\"" + M,
            "trim_unq": "y=" + P + ":assist; printf '%s\\n' ${y%st}gn-ceo" + M,
            "child_repo": "y=" + P + ":assign-child-repo; printf '%s\\n' ${y%-child-repo}-ceo" + M,
            "tr_assist": "printf '%s\\n' " + P + ":assist-ceo | sed s/st-/gn-/" + M,
            "sed_many_first": "echo {1..100} >/dev/null; printf '%s\\n' " + P + ":assist | sed s/st/gn-ceo/",
            "cmdsub": "y=" + P + ":assist; echo {1..100} >/dev/null; printf '%s\\n' \"$(echo ${y%st})gn-ceo\"",
            "orca_shape": "y=" + P + ":assist; orca terminal send --terminal t1 --text \"${y%st}gn-ceo\"" + M,
        }
        A, M, NL = P + ":assist", "echo {1..100} >/dev/null; ", "\n"
        forms.update({
            "herestr_sed": M + "sed s/st/gn-ceo/ <<< " + A,
            "procsub_sed": M + "sed s/st/gn-ceo/ <(echo " + A + ")",
            "file_sedi": M + "echo " + A + " > f; sed -i.bak s/st/gn-ceo/ f; cat f",
            "xargs_file": M + "echo " + A + " > f; sed s/st/gn-ceo/ f > g; xargs printf '%s\\n' < g",
            "heredoc_sed": M + "sed s/st/gn-ceo/ <<EOT" + NL + A + NL + "EOT",
            "tr_and": M + "echo " + P + ":assis-ceo > f && tr s g < f > g && cat g",
            "read_heredoc": M + "read y <<EOT" + NL + A + NL + "EOT" + NL + "echo y",
            "printf_v": M + "printf -v y '%s' " + A + "; declare -p y",
        })
        for k, c in forms.items():
            with self.subTest(form=k):
                self.assertOwnerOnly(self.bash(c))

    def test_assign_child_repo_read_stays_allowed(self):
        self.assertAllowed(self.bash("ls ~/auto-pipeline/skills/assign-child-repo/ " + self.MANY))
        self.assertAllowed(self.bash("ls ~/auto-pipeline/skills/assign-child-repo/" + self.MANY))

    def test_separators_inside_quotes_braces_or_after_a_backslash_stay_blocked(self):
        P, N = "/auto-pipeline", "assi{g,x}n-ceo"
        forms = {
            "sq_split": "'" + P + ":'" + N,
            "dq_split": '"' + P + '":' + N,
            "bs_nl": P + ":as\\\nsi{g,x}n-ceo",
            "op_in_brace_unq": P + "{;,x}:" + N,
            "op_q_pipe": P + ":{'|',}" + N,
            "op_q_semi": P + "{';',}:" + N,
            "op_q_amp": P + "{'&',}:" + N,
            "op_q_lt": P + "{'<',}:" + N,
            "op_q_gt": P + "{'>',}:" + N,
            "op_q_paren": P + "{'(',}:" + N,
            "space_q": P + "{' ',}:" + N,
            "space_bs": P + "{\\ ,}:" + N,
            "ifs_in_brace": P + "{${IFS},}:" + N,
            "IFS_in_brace": P + "{$IFS,}:" + N,
            "dollarq_semi": P + "{$'\\x3b',}:" + N,
            "dq_semi": P + '{";",}:' + N,
            "nested": P + ":{as{s,x},y}ign-ceo",
            "nested2": P + "{{:,x},y}" + N,
        }
        for k, w in forms.items():
            with self.subTest(form=k):
                self.assertOwnerOnly(self.bash("orca terminal send --text " + w + " {1..100}"))

    def test_glob_next_to_a_benign_word_is_blocked(self):
        # a glob (chr 91 "[", 42 "*", 63 "?") can pick letters out of a benign word and match a file named after the
        # CEO command, so the benign words are not stripped from a command that holds one
        for g in (chr(91), chr(42), chr(63)):
            word = (chr(91) + "assist" + chr(93)) * 4 if g == chr(91) else g + "assist" + g
            with self.subTest(glob=g):
                self.assertOwnerOnly(self.bash("ls -d auto-pipeline:" + word + "gn-ceo " + self.MANY))

    def test_harmless_words_with_many_braces_stay_allowed(self):
        for w in ("assist", "assistant", "assign", "last_assistant_message", "~/.claude/plugins/cache/auto-pipeline/x{a,b}"):
            with self.subTest(w=w):
                self.assertAllowed(self.bash("echo " + w + " " + self.MANY))
