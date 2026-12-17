"""secret-print-guard: a Bash command that would print the content of .env, .env.* or .secrets/* is refused; the
key-name-only forms, counts, existence tests, a value read into a variable and the example files stay allowed;
bin/agent-secret.sh env-copy copies an env file with changed keys and prints no value.

CONTRACT (brief of 2026-12-17; the owner's DB password was printed into tool output at least 3 times)
- Refused: cat head tail less more bat; sed with p or -n..p, or sed without -i writing to stdout; awk that prints;
  grep/rg without -c -l -L -q (also -o and -h with a value); cp or mv then cat the copy in the same command;
  source/. of the file followed by env, printenv, set, echo $VAR; diff of two env files; xxd od strings.
- Allowed: cut -d= -f1, grep -o '^[A-Z_]*=', sed 's/=.*//', awk -F= '{print $1}', grep -c/-l/-q, test -f, ls, wc -l,
  V=$(grep '^KEY=' .env | cut -d= -f2-); psql "$V". The check: the command's stdout does not carry the value.
- The refusal is one line: what was refused and the fix hint. It never holds a value.
- env-copy prints only "env-copy: <dst> written, N keys changed", keeps mode 600.
- .env.example, .env.sample, .env.template are allowed.
Only fake values (FAKE_NOT_A_SECRET) are used; no real .env or .secrets file is read.
"""

import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "bin"))
import agent_secret_guard as sg  # noqa: E402
from test_agent_guard import GuardCase  # noqa: E402

FAKE = "FAKE_NOT_A_SECRET"

REFUSED = [
    "cat .env", "cat ./.env", "cat /app/.env", "cat .env.production", "cat .env.local .env", "cat .secrets/db",
    "cat .secrets/*", "head -n 3 .env", "tail -5 .env.staging", "less .env", "more .env", "bat .env",
    "sed -n 1p .env", "sed -n '/^DB/p' .env", "sed 's/a/b/' .env", "sed -e p .env", "sed -n -e '2,3p' .env",
    "awk '{print}' .env", "awk '{print $2}' .env", "awk -F= '{print $2}' .env", "awk '/KEY/' .env",
    "grep KEY .env", "grep -n KEY .env", "grep -r KEY .secrets", "rg KEY .env", "grep -o 'KEY=.*' .env",
    "grep -h KEY .env", "grep -h -e KEY .env", "grep -v '^#' .env", "egrep 'A|B' .env.prod",
    "cp .env /tmp/copy && cat /tmp/copy", "cp .env x; head x", "mv .env.local y; cat y",
    "cp .env /tmp/d/ && cat /tmp/d/.env", "cp .env /dev/stdout",
    "source .env; env", "set -a; . .env; set +a; printenv", "source .env && echo $DB_PASSWORD", ". .env; set",
    "source .env; echo \"$KEY\"", "source .env; printenv KEY",
    "diff .env .env.bak", "diff .env.prod .env.staging", "xxd .env", "od -c .env", "strings .env", "base64 .env",
    "cut -d= -f2 .env", "cut -d= -f2- .env", "cut -c1-30 .env", "tr a b < .env", "cat < .env",
    "cat <<< \"$(cat .env)\"",
    "echo $(cat .env)", "echo \"$(grep '^KEY=' .env)\"", "V=$(grep '^KEY=' .env | cut -d= -f2-); echo \"$V\"",
    "V=$(cat .env); printf '%s' \"$V\"", "grep KEY .env | tr a-z A-Z", "cat .env | head -3", "cat .env 1>&2",
    "cat .env >&2", "cat .env | tee /dev/stderr", "grep KEY .env > /tmp/o; cat /tmp/o",
    "cat .env | tee /tmp/z | wc -l; cat /tmp/z",
    "cd /app && cat .env", "bash -c 'cat .env'", "sh -c \"head .env\"", "eval 'cat .env'", "sudo cat .env",
    "F=.env; cat $F", "F=.env; cat \"${F}\"", "find . -name .env -exec cat {} \\;",
    "find / -name '.env*' -exec head {} +",
    "python3 -c \"print(open('.env').read())\"",
    "node -e \"console.log(require('fs').readFileSync('.env','utf8'))\"",
    "while read l; do echo \"$l\"; done < .env", "xargs echo < .env", "cat .env.*", "cat .env*", "sort .env", "nl .env",
    "FAKE=1 cat .env", "echo hi; cat .env", "cat .env && echo done", "true || cat .env", "(cat .env)", "{ cat .env; }",
    "cat $(echo x) .env", "grep -c KEY .env; cat .env", "cat .secrets/prod.json | head -2", "tail -f .env",
    "sed -n 'p' .env | cut -d= -f2", "read V < .env; echo $V", "V=$(<.env); echo $V", "echo $(<.env)",
]

ALLOWED = [
    "cut -d= -f1 .env", "cut -d '=' -f 1 .env", "cut -d= -f1 .env.production | sort", "grep -o '^[A-Z_]*=' .env",
    "grep -o '^[A-Za-z_][A-Za-z0-9_]*=' .env", "grep -v '^#' .env | cut -d= -f1", "sed 's/=.*//' .env",
    "sed -E 's/=.*$//' .env", "sed 's/=.*//' .env | sort", "awk -F= '{print $1}' .env",
    "awk -F'=' '{print $1}' .env | sort",
    "grep -c KEY .env", "grep -l KEY .env", "grep -q KEY .env && echo present", "grep -L KEY .env .env.local",
    "grep -qc KEY .env", "grep --count KEY .env", "grep --quiet KEY .env", "rg -c KEY .env", "rg -l KEY .secrets",
    "test -f .env && echo yes", "[ -f .env ] && echo yes", "[[ -s .env ]] || echo empty", "ls .env",
    "ls -la .env .secrets/", "ls .secrets", "wc -l .env", "wc -l < .env", "stat -f %Lp .env", "chmod 600 .env",
    "md5sum .env",
    "V=$(grep '^KEY=' .env | cut -d= -f2-); psql \"$V\" -c 'select 1'",
    "V=$(grep '^KEY=' .env | cut -d= -f2-)\ncurl -H \"Authorization: $V\" https://example.test",
    "DB=$(cut -d= -f2- .env); psql \"$DB\"",
    "psql \"$(grep '^KEY=' .env | cut -d= -f2-)\" -c 'select 1'",
    "export DB=$(grep '^DB=' .env | cut -d= -f2-); node app.js",
    "set -a; source .env; set +a; psql \"$DATABASE_URL\" -c 'select 1'", "source .env && node app.js",
    "source .env; env | cut -d= -f1", "source .env; printenv | grep -c KEY", ". .env; test -n \"$KEY\" && echo set",
    "cat .env.example", "cat ./.env.sample", "head .env.template", "diff .env.example .env.sample",
    "grep KEY .env.example", "sed -n 1p .env.example", "cat /app/.env.example",
    "cp .env /tmp/copy", "cp .env .env.bak", "mv .env.local .env.old", "cp .env /tmp/copy && chmod 600 /tmp/copy",
    "cp .env /tmp/copy && sed -i 's/a/b/' /tmp/copy", "sed -i 's/a/b/' .env", "sed -i.bak 's/a/b/' .env",
    "sed --in-place 's/a/b/' .env", "cat .env > /dev/null", "cat .env >/dev/null 2>&1",
    "grep KEY .env > /tmp/o; wc -l /tmp/o",
    "cat .env | wc -l", "cat .env | wc -c", "cat .env | grep -c KEY", "cat .env | cut -d= -f1",
    "grep KEY .env | cut -d= -f1",
    "cat .env | psql", "echo 'KEY=1' > .env", "echo FAKE=1 >> .env", "printf 'a=1\\n' > .env.local",
    "cat > .env <<EOF\nA=1\nEOF",
    "cat <<'EOF' > .env.test\nKEY=FAKE_NOT_A_SECRET\nEOF", "touch .env", "rm .env.bak", "git check-ignore .env",
    "git add .env.example", "git status --short .env", "echo \"copy .env.example to .env\"", "echo .env",
    "echo 'cat .env'",
    "cat .envrc", "cat package.json", "grep -r process.env src", "grep process.env app.js", "grep '.env' README.md",
    "grep -n .env README.md", "sed -n 1p README.md", "cat src/env.ts", "node -e 'console.log(process.env.HOME)'",
    "python3 -c 'import os; print(os.environ[\"HOME\"])'", "env", "printenv HOME", "echo $HOME", "set", "ls",
    "agent-secret.sh env-copy .env /tmp/x --set A=1", "bin/agent-secret.sh env-copy .env.example .env --unset A",
    "docker run --env-file .env app", "node --env-file=.env app.js", "dotenv -e .env -- node app.js",
    "echo hi; test -f .env", "cd /app && ls -a | grep -c env", "find . -name .env", "find . -name '.env*' -print",
    "find . -name .env -exec ls -l {} \\;", "find . -name .env -exec wc -l {} \\;", "bash -c 'test -f .env'",
    "bash -c 'cut -d= -f1 .env'", "diff -q .env .env.bak", "xargs -n1 echo < README.md", "tail -f app.log",
    "awk -F= '{print $1}' .env | sort | uniq -c", "V=$(cut -d= -f2- .env); [ -n \"$V\" ] && echo set",
    "V=$(grep '^KEY=' .env | cut -d= -f2-); test -n \"$V\" && echo yes",
    "while IFS== read -r k v; do echo \"$k\"; done < .env",
]


class TestRefused(unittest.TestCase):

    def test_each_refused_form(self):
        for cmd in REFUSED:
            with self.subTest(cmd=cmd):
                got = sg.secret_block(cmd)
                self.assertIsNotNone(got, cmd)
                self.assertNotIn("\n", got)
                self.assertTrue(got.startswith("secret guard: refused"), got)
                self.assertIn("env-copy", got)      # the fix hint names the helper
                self.assertIn("$V", got)            # and the variable form
                self.assertNotIn(FAKE, got)

    def test_each_allowed_form(self):
        for cmd in ALLOWED:
            with self.subTest(cmd=cmd):
                self.assertIsNone(sg.secret_block(cmd), cmd)

    def test_the_refusal_never_holds_a_value(self):
        got = sg.secret_block("grep -h 'DB_PASSWORD=%s' .env" % FAKE)
        self.assertIsNotNone(got)
        self.assertNotIn(FAKE, got)
        self.assertNotIn("DB_PASSWORD", got)

    def test_a_fake_env_in_a_temp_dir(self):
        d = tempfile.mkdtemp(prefix="secret_guard_")
        self.addCleanup(shutil.rmtree, d, True)
        env = os.path.join(d, ".env")
        with open(env, "w") as fh:
            fh.write("DB_PASSWORD=%s\n" % FAKE)
        self.assertIsNotNone(sg.secret_block("cat %s" % env))
        self.assertIsNone(sg.secret_block("cut -d= -f1 %s" % env))
        self.assertIsNone(sg.secret_block("cat %s.example" % env))

    def test_path_rules(self):
        for p in (".env", "a/.env", ".env.local", ".env.production", ".secrets/x", "/r/.secrets/a/b",
                  ".env.example.local", ".secrets"):
            self.assertTrue(sg.is_secret_path(p), p)
        for p in (".env.example", "a/.env.sample", ".env.template", ".envrc", "env", "process.env",
                  "src/.environment", "x.env", ""):
            self.assertFalse(sg.is_secret_path(p), p)


class TestReadAndGrepTools(unittest.TestCase):

    def test_read_of_a_secret_file_is_refused(self):
        for path in ("/app/.env", ".env", "/app/.env.production", "/app/.secrets/db.json"):
            with self.subTest(path=path):
                got = sg.tool_block("Read", {"file_path": path})
                self.assertIsNotNone(got)
                self.assertNotIn("\n", got)
                self.assertIn("env-copy", got)

    def test_read_of_other_files_is_allowed(self):
        for path in ("/app/.env.example", "/app/.env.sample", "/app/.env.template", "/app/src/env.ts", "/app/.envrc",
                     "/app/README.md"):
            with self.subTest(path=path):
                self.assertIsNone(sg.tool_block("Read", {"file_path": path}))

    def test_grep_content_on_a_secret_path_or_glob_is_refused(self):
        for tin in ({"pattern": "KEY", "path": "/app/.env", "output_mode": "content"},
                    {"pattern": "KEY", "path": "/app/.secrets", "output_mode": "content"},
                    {"pattern": "KEY", "path": "/app/.secrets/x.json", "output_mode": "content"},
                    {"pattern": "KEY", "path": "/app", "glob": ".env*", "output_mode": "content"},
                    {"pattern": "KEY", "glob": "**/.env", "output_mode": "content"},
                    {"pattern": "KEY", "glob": "{.env,.env.local}", "output_mode": "content"}):
            with self.subTest(tin=tin):
                got = sg.tool_block("Grep", tin)
                self.assertIsNotNone(got)
                self.assertNotIn("\n", got)

    def test_grep_counts_file_lists_and_ordinary_paths_are_allowed(self):
        for tin in ({"pattern": "KEY", "path": "/app/.env", "output_mode": "files_with_matches"},
                    {"pattern": "KEY", "path": "/app/.env", "output_mode": "count"},
                    {"pattern": "KEY", "path": "/app/.env"},
                    {"pattern": "KEY", "path": "/app/.env.example", "output_mode": "content"},
                    {"pattern": "KEY", "path": "/app/src", "output_mode": "content"},
                    {"pattern": "KEY", "path": "/app", "glob": "*.py", "output_mode": "content"},
                    {"pattern": "KEY", "path": "/app", "output_mode": "content"}):   # limit: a folder with a .env
            with self.subTest(tin=tin):
                self.assertIsNone(sg.tool_block("Grep", tin))


class TestToolHook(GuardCase):

    def tool(self, name, tin):
        return self.hook({"hook_event_name": "PreToolUse", "tool_name": name, "tool_input": tin,
                          "tool_use_id": self.tid()})

    def test_read_and_grep_in_the_hook(self):
        for name, tin in (("Read", {"file_path": "/app/.env"}), ("Read", {"file_path": "/app/.secrets/a"}),
                          ("Grep", {"pattern": "K", "path": "/app/.env", "output_mode": "content"})):
            with self.subTest(name=name, tin=tin):
                r = self.tool(name, tin)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
                self.assertIn("secret guard", r.stderr)
        for name, tin in (("Read", {"file_path": "/app/.env.example"}), ("Read", {"file_path": "/app/a.py"}),
                          ("Grep", {"pattern": "K", "path": "/app/.env", "output_mode": "count"}),
                          ("Grep", {"pattern": "K", "path": "/app", "output_mode": "content"})):
            with self.subTest(name=name, tin=tin):
                r = self.tool(name, tin)
                self.assertEqual(r.returncode, 0, r.stderr)

    def test_hooks_json_matches_read_and_grep_for_the_guard(self):
        import json
        with open(os.path.join(ROOT, "hooks", "hooks.json")) as fh:
            hooks = json.load(fh)["hooks"]["PreToolUse"]
        ms = [h["matcher"] for h in hooks if any("agent-guard.sh" in x["command"] for x in h["hooks"])]
        self.assertTrue(any("Read" in m.split("|") and "Grep" in m.split("|") for m in ms), ms)


class TestHook(GuardCase):
    """Through agent-guard.sh: exit 2 with one line on stderr; commands that do not name a secret file stay fast."""

    def test_refused_in_the_hook(self):
        for cmd in ("cat .env", "grep KEY .env.production", "sed -n 1p .secrets/db", "head -1 .env | tr a b"):
            with self.subTest(cmd=cmd):
                r = self.pre_bash(cmd)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
                self.assertIn("secret guard", r.stderr)

    def test_allowed_in_the_hook(self):
        for cmd in ("cut -d= -f1 .env", "grep -c KEY .env", "cat .env.example", "ls",
                    "V=$(grep '^K=' .env | cut -d= -f2-); psql \"$V\""):
            with self.subTest(cmd=cmd):
                r = self.pre_bash(cmd)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertNotIn("secret guard", r.stderr)

    def test_a_quoted_spelling_does_not_slip_past_the_shell_fast_path(self):
        for cmd in ("cat '.e''nv'", 'cat ".en"v', "cat .e\\nv"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.pre_bash(cmd).returncode, 2)

    def test_a_subagent_is_checked_too(self):
        r = self.hook({"hook_event_name": "PreToolUse", "tool_name": "Bash", "agent_id": "a1",
                       "tool_input": {"command": "cat .env"}, "tool_use_id": self.tid()})
        self.assertEqual(r.returncode, 2, r.stderr)


class TestEnvCopy(unittest.TestCase):

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="env_copy_")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.src = os.path.join(self.d, "src.env")
        self.dst = os.path.join(self.d, "dst.env")
        with open(self.src, "w") as fh:
            fh.write("# comment\nA=1\nexport B=2\nDB_URL=%s\n\nC=3\n" % FAKE)
        os.chmod(self.src, 0o644)

    def run_helper(self, *args):
        return subprocess.run([os.path.join(ROOT, "bin", "agent-secret.sh"), "env-copy", *args],
                              capture_output=True, text=True, timeout=30)

    def read(self):
        with open(self.dst) as fh:
            return fh.read()

    def test_set_and_unset_print_names_only_and_keep_mode_600(self):
        r = self.run_helper(self.src, self.dst, "--set", "DB_URL=postgres://x/%s_new" % FAKE, "--set", "NEW=v",
                            "--unset", "A")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "env-copy: %s written, 3 keys changed" % self.dst)
        self.assertNotIn(FAKE, r.stdout + r.stderr)
        self.assertEqual(stat.S_IMODE(os.stat(self.dst).st_mode), 0o600)
        body = self.read()
        self.assertIn("DB_URL=postgres://x/%s_new\n" % FAKE, body)
        self.assertIn("NEW=v\n", body)
        self.assertIn("export B=2\n", body)
        self.assertIn("# comment\n", body)
        self.assertNotIn("A=1", body)
        self.assertEqual(body.count("DB_URL="), 1)

    def test_a_plain_copy_changes_no_key(self):
        r = self.run_helper(self.src, self.dst)
        self.assertEqual(r.stdout.strip(), "env-copy: %s written, 0 keys changed" % self.dst)
        with open(self.src) as a:
            self.assertEqual(a.read(), self.read())
        self.assertEqual(stat.S_IMODE(os.stat(self.dst).st_mode), 0o600)

    def test_an_existing_dst_is_replaced_and_mode_stays_600(self):
        with open(self.dst, "w") as fh:
            fh.write("OLD=1\n")
        os.chmod(self.dst, 0o644)
        self.run_helper(self.src, self.dst, "--set", "C=9")
        self.assertEqual(stat.S_IMODE(os.stat(self.dst).st_mode), 0o600)
        self.assertNotIn("OLD", self.read())

    def test_errors_say_no_value(self):
        for args in ((self.src, self.src), (os.path.join(self.d, "nope"), self.dst),
                     (self.src, self.dst, "--set", "novalue"),
                     (self.src, self.dst, "--set", "1BAD=%s" % FAKE), (self.src,)):
            with self.subTest(args=args):
                r = self.run_helper(*args)
                self.assertNotEqual(r.returncode, 0)
                self.assertNotIn(FAKE, r.stdout + r.stderr)

    def test_the_guard_lets_the_helper_run(self):
        self.assertIsNone(sg.secret_block("bin/agent-secret.sh env-copy .env /tmp/x --set A=%s" % FAKE))


if __name__ == "__main__":
    unittest.main()
