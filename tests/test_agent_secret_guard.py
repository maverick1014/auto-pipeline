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


NEW_REFUSED = [
    # 1 remote runs
    "ssh host cat /srv/app/.env", "ssh host 'grep KEY .env'", "ssh -p 2222 -i key user@host cat .env",
    "ssh -o StrictHostKeyChecking=no host 'cd /srv/app && cat .env'", "ssh host sudo cat /srv/app/.env",
    "docker exec web cat .env", "docker exec -it -u root web cat /app/.env", "docker exec -e A=1 web sh -c 'cat .env'",
    "docker compose exec web cat .env", "docker compose -f x.yml exec -T web head -3 .env",
    "docker-compose exec web cat .env.production", "podman exec web cat .secrets/db",
    "kubectl exec pod -- cat .env", "kubectl exec -n prod -c app pod -- grep KEY .env",
    "kubectl exec -it pod -- sh -c 'cat /app/.env'",
    # 2 wrapper options
    "sudo -u x cat .env", "sudo -u www-data -g grp cat .env", "sudo -n -E cat .env", "stdbuf -o0 cat .env",
    "stdbuf -oL -eL grep KEY .env", "nice -n 5 cat .env", "nice -5 cat .env", "timeout 10 cat .env",
    "timeout -s KILL 10 cat .env", "timeout --signal=KILL 10s cat .env", "env VAR=1 cat .env", "env -u X A=1 cat .env",
    "env -i cat .env", "sudo nice -n 5 timeout 10 cat .env", "ionice -c 3 cat .env", "time -p cat .env",
    # 3 jq and yq
    "jq . .secrets/db.json", "jq -r .password .secrets/db.json", "jq -r '.a' .env.json",
    "yq '.db.password' .secrets/x.yaml", "yq e . .secrets/x.yaml", "cat .secrets/a.json | jq .password",
    "jq --arg k v '.[$k]' .secrets/db.json",
    # 4 git
    "git show HEAD:.env", "git show main~2:config/.env.production", "git cat-file -p HEAD:.env",
    "git cat-file blob abc123:.env", "git diff .env", "git diff HEAD -- .env", "git diff --cached -- .env",
    "git -C /app diff -- .env", "git log -p -- .env", "git diff HEAD~1 HEAD -- .secrets/db.json", "git blame .env",
    "git grep KEY -- .env",
    # 8 case
    "cat .ENV", "cat .Env.Local", "head .SECRETS/db",
    # 9 the pattern is no file, but the file after it is
    "grep -e KEY .env", "grep --regexp=KEY .env", "grep -e .env .env",
]

NEW_ALLOWED = [
    "ssh host ls", "ssh host 'ls -la /srv/app'", "ssh -p 22 host cat /srv/app/README.md", "ssh host",
    "ssh host test -f /srv/app/.env", "ssh host 'cut -d= -f1 /srv/app/.env'", "ssh host grep -c KEY .env",
    "ssh host 'V=$(grep ^KEY= .env | cut -d= -f2-); psql \"$V\"'", "ssh host cat /srv/app/.env.example",
    "docker exec web ls", "docker exec -it web cat /app/.env.example", "docker compose exec web ls -a",
    "docker exec web sh -c 'cut -d= -f1 .env'", "kubectl exec pod -- ls", "kubectl exec pod -- cat /etc/hosts",
    "docker compose up -d", "docker ps", "kubectl get pods", "docker run --env-file .env app",
    "sudo -u www-data ls", "sudo -u www-data cat README.md", "stdbuf -o0 cat README.md", "nice -n 5 ls", "timeout 10 ls",
    "env VAR=1 ls", "sudo -u x cut -d= -f1 .env", "timeout 10 grep -c KEY .env", "sudo -u x test -f .env",
    "jq keys .secrets/db.json", "jq -r 'keys[]' .secrets/db.json", "jq 'keys_unsorted' .env.json",
    "jq length .env.json", "jq . package.json", "jq .env config.json", "cat package.json | jq .env",
    "yq -i '.a = 1' .secrets/x.yaml", "V=$(jq -r .password .secrets/db.json); psql \"$V\"",
    "jq . .secrets/db.json > /dev/null", "jq -e . .env.json >/dev/null",
    "git show HEAD:README.md", "git diff", "git diff --stat -- .env", "git diff --name-only -- .env",
    "git log --stat -- .env", "git log --oneline -- .env", "git cat-file -e HEAD:.env", "git cat-file -t HEAD:.env",
    "git grep -n '.env' src", "git grep -l KEY -- .env", "git status --short .env", "git show HEAD:.env.example",
    "git add .env.example",
    "cat .envrc", "grep -e .env README.md", "grep -e '.env' -e KEY README.md", "grep --regexp=.env README.md",
    "grep -n -e .env src/app.js", "grep -ie .secrets README.md",
]

RECURSIVE_REFUSED = [
    "grep -r KEY {root}", "grep -rn KEY {root}", "grep -R KEY {root}", "grep -ri KEY {root}",
    "grep --recursive KEY {root}", "grep -r -e KEY {root}", "egrep -r 'A|B' {root}",
    "grep -r --include='*' KEY {root}", "grep -r --exclude-dir=.git KEY {root}",
    "grep -r --exclude='*.log' KEY {root}", "grep -d recurse KEY {root}",
]
RECURSIVE_ALLOWED = [
    "grep -rl KEY {root}", "grep -rc KEY {root}", "grep -rq KEY {root}", "grep -rL KEY {root}",
    "grep -r --files-with-matches KEY {root}", "grep -r --exclude=.env --exclude-dir=.secrets KEY {root}",
    "grep -r --exclude-dir=.secrets --exclude=.env* KEY {root}",
    "grep -r --exclude='.env*' --exclude-dir .secrets KEY {root}",
    "grep -r --exclude '.env*' --exclude-dir='.sec*' KEY {root}",
    "grep -r --include='*.py' --exclude='.env*' --exclude-dir=.secrets KEY {root}",
]


class TestSecretGuard2(unittest.TestCase):
    """The should-fixes of the secret-print-guard review: remote runs, wrapper options, jq/yq, git, grep -r, case."""

    def test_each_new_refused_form(self):
        for cmd in NEW_REFUSED:
            with self.subTest(cmd=cmd):
                got = sg.secret_block(cmd)
                self.assertIsNotNone(got, cmd)
                self.assertNotIn("\n", got)
                self.assertTrue(got.startswith("secret guard: refused"), got)

    def test_each_new_allowed_form(self):
        for cmd in NEW_ALLOWED:
            with self.subTest(cmd=cmd):
                self.assertIsNone(sg.secret_block(cmd), cmd)

    def make_tree(self, with_env=False, with_secrets=False, with_variant=False, with_example=False):
        d = tempfile.mkdtemp(prefix="secret_guard_tree_")
        self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, "src"))
        with open(os.path.join(d, "src", "a.py"), "w") as fh:
            fh.write("KEY = 1\n")
        if with_env:
            with open(os.path.join(d, ".env"), "w") as fh:
                fh.write("KEY=%s\n" % FAKE)
        if with_variant:
            with open(os.path.join(d, ".ENV.local"), "w") as fh:
                fh.write("KEY=%s\n" % FAKE)
        if with_example:
            with open(os.path.join(d, ".env.example"), "w") as fh:
                fh.write("KEY=\n")
        if with_secrets:
            os.makedirs(os.path.join(d, ".secrets"))
            with open(os.path.join(d, ".secrets", "db.json"), "w") as fh:
                fh.write('{"k": "%s"}\n' % FAKE)
        return d

    def test_recursive_grep_on_a_root_with_an_env_file_is_refused(self):
        for kw in ({"with_env": True}, {"with_secrets": True}, {"with_variant": True}):
            d = self.make_tree(**kw)
            for tpl in RECURSIVE_REFUSED:
                with self.subTest(kw=kw, cmd=tpl):
                    got = sg.secret_block(tpl.format(root=d))
                    self.assertIsNotNone(got, tpl)
                    self.assertNotIn("\n", got)
                    self.assertNotIn(FAKE, got)

    def test_recursive_grep_with_the_flags_or_excludes_is_allowed(self):
        d = self.make_tree(with_env=True, with_secrets=True)
        for tpl in RECURSIVE_ALLOWED:
            with self.subTest(cmd=tpl):
                self.assertIsNone(sg.secret_block(tpl.format(root=d)), tpl)

    def test_an_exclude_or_include_that_skips_the_env_file_is_allowed(self):
        d = self.make_tree(with_env=True)
        v = self.make_tree(with_variant=True)
        self.assertIsNotNone(sg.secret_block("grep -r --exclude='.env*' KEY %s" % v))   # an exclude is case-sensitive
        self.assertIsNone(sg.secret_block("grep -r --exclude='.ENV*' KEY %s" % v))
        for tpl in ("grep -r --exclude='.env*' KEY {root}", "grep -r --exclude '.env*' KEY {root}",
                    "grep -r --exclude=.env --exclude='.ENV*' KEY {root}", "grep -r --include='*.py' KEY {root}",
                    "grep -rn --include=*.py --include=*.js KEY {root}"):
            with self.subTest(cmd=tpl):
                self.assertIsNone(sg.secret_block(tpl.format(root=d)), tpl)
        d2 = self.make_tree(with_secrets=True)
        for tpl in ("grep -r --exclude='.env*' KEY {root}", "grep -r --exclude-dir=.git KEY {root}"):
            with self.subTest(cmd=tpl):
                self.assertIsNotNone(sg.secret_block(tpl.format(root=d2)), tpl)   # a .secrets folder needs --exclude-dir

    def test_recursive_grep_on_a_clean_root_is_allowed(self):
        d = self.make_tree(with_example=True)
        for tpl in RECURSIVE_REFUSED + RECURSIVE_ALLOWED:
            with self.subTest(cmd=tpl):
                self.assertIsNone(sg.secret_block(tpl.format(root=d)), tpl)
        e = self.make_tree(with_env=True)
        self.assertIsNone(sg.secret_block("grep -r KEY %s/src" % e))   # the root is src: no .env in it

    def test_a_relative_root_uses_the_cwd(self):
        d = self.make_tree(with_env=True)
        self.assertIsNotNone(sg.secret_block("grep -r KEY .", cwd=d))
        self.assertIsNotNone(sg.secret_block("grep -r KEY", cwd=d))
        self.assertIsNotNone(sg.secret_block("cd %s && grep -rn KEY ." % d))
        self.assertIsNone(sg.secret_block("grep -r KEY src", cwd=d))
        self.assertIsNone(sg.secret_block("grep -r KEY .", cwd=os.path.join(d, "src")))
        self.assertIsNone(sg.secret_block("grep -rl KEY .", cwd=d))
        self.assertIsNone(sg.secret_block("grep -r --exclude='.env*' KEY .", cwd=d))
        self.assertIsNone(sg.secret_block("grep KEY app.js", cwd=d))

    def test_a_missing_root_is_no_error(self):
        self.assertIsNone(sg.secret_block("grep -r KEY /nonexistent_secret_guard_dir"))


class TestSecretGuard3(unittest.TestCase):
    """The should-fixes of the secret-guard-2 review. Fake .env files in a temp dir only."""

    def tree(self):
        d = tempfile.mkdtemp(prefix="secret_guard3_")
        self.addCleanup(shutil.rmtree, d, True)
        with open(os.path.join(d, ".env"), "w") as fh:
            fh.write("KEY=%s\n" % FAKE)
        os.makedirs(os.path.join(d, "src"))
        return d

    def warns(self, cmd, cwd=None):
        got = sg.secret_block(cmd, cwd)
        return got, list(sg.LAST_WARNS)

    def clean(self):
        d = tempfile.mkdtemp(prefix="secret_guard3_clean_")
        self.addCleanup(shutil.rmtree, d, True)
        return d

    # 1. a cd that cannot be resolved
    def test_1_unresolved_cd_with_a_plain_pattern_warns(self):
        d, c = self.tree(), self.clean()
        for cmd in ('cd "$DIR" && grep -r foo .', "cd $DIR; grep -rn foo", "cd %s/missing && grep -r foo ." % d,
                    "cd - && grep -r foo .", "cd $(pwd)/x && grep -r foo src"):
            with self.subTest(cmd=cmd):
                got, w = self.warns(cmd, c)
                self.assertIsNone(got, cmd)
                self.assertEqual(len(w), 1, w)
                self.assertIn("cd", w[0])
                self.assertIn("not checked", w[0])
                self.assertNotIn("\n", w[0])
                self.assertNotIn(FAKE, w[0])

    def test_1_unresolved_cd_with_a_secret_pattern_is_refused(self):
        c = self.clean()
        for cmd in ('cd "$X" && grep -rn PASSWORD .', 'cd "$(git rev-parse --show-toplevel)" && grep -rn PASSWORD .',
                    'cd "$X" && grep -rn -e foo -e api_token .', 'cd "$X" && grep -ri Secret',
                    'cd "$X" && grep -r DATABASE_URL .', 'cd "$X" && grep -r --exclude=.env KEY .',
                    'cd "$X" && grep -r --exclude-dir=.secrets KEY .'):
            with self.subTest(cmd=cmd):
                got, w = self.warns(cmd, c)
                self.assertIsNotNone(got, cmd)
                self.assertNotIn("\n", got)
                for way in ("-l", "--exclude='.env*'", "--exclude-dir=.secrets", "narrower root"):
                    self.assertIn(way, got)

    def test_1_both_ways_out_pass(self):
        c = self.clean()
        for cmd in ('cd "$X" && grep -rl PASSWORD .', 'cd "$X" && grep -rc PASSWORD .',
                    'cd "$X" && grep -rLq PASSWORD .',
                    "cd \"$X\" && grep -rn --exclude='.env*' --exclude-dir=.secrets PASSWORD ."):
            with self.subTest(cmd=cmd):
                got, w = self.warns(cmd, c)
                self.assertEqual((got, w), (None, []), cmd)      # silenced: the excludes are read, no WARN

    def test_1_session_cwd_with_an_env_file_is_checked_as_before(self):
        d = self.tree()
        for cmd in ('cd "$X" && grep -rn foo .', 'cd "$(git rev-parse --show-toplevel)" && grep -rn PASSWORD .'):
            self.assertIsNotNone(sg.secret_block(cmd, d), cmd)
        self.assertIsNone(sg.secret_block('cd "$X" && grep -rl foo .', d))

    def test_1_resolved_cd_and_quiet_or_absolute_greps_do_not_warn(self):
        d, c = self.tree(), self.clean()
        got, w = self.warns("cd %s && grep -r KEY ." % d, c)
        self.assertIsNotNone(got)                       # resolved: checked against the right folder, refused
        got, w = self.warns('cd "$DIR" && grep -rl foo .', c)
        self.assertEqual((got, w), (None, []))
        got, w = self.warns('cd "$DIR" && grep -r KEY %s/src' % d, c)
        self.assertEqual((got, w), (None, []))          # an absolute root is still checked
        got, w = self.warns('cd "$DIR" && grep -r KEY %s' % d, c)
        self.assertIsNotNone(got)
        got, w = self.warns('cd "$DIR"; cd %s/src && grep -r foo .' % d, c)
        self.assertEqual((got, w), (None, []))          # a later absolute cd clears the doubt
        got, w = self.warns('cd "$DIR"; cd src; grep -r foo .', c)
        self.assertEqual(len(w), 1, w)                  # a relative cd keeps the doubt
        got, w = self.warns("cd ~ && ls", d)
        self.assertEqual((got, w), (None, []))

    def test_1_tilde_is_resolved(self):
        home = self.tree()
        import unittest.mock as mock
        with mock.patch.dict(os.environ, {"HOME": home}):
            got, w = self.warns("cd ~ && grep -r KEY .", "/")
        self.assertIsNotNone(got)
        self.assertEqual(w, [])

    def test_1_warn_list_is_cleared_for_a_command_that_needs_no_check(self):
        c = self.clean()
        self.warns('cd "$X" && grep -r foo .', c)
        self.assertEqual(self.warns("ls")[1], [])

    # 2. a remote recursive grep: rule = a secret-looking pattern is refused, any other is allowed with a WARN
    def test_2_remote_recursive_grep_plain_pattern_warns(self):
        c = self.clean()
        for cmd in ("ssh host grep -r foo .", "ssh host 'cd /srv/app && grep -rn foo .'",
                    "docker exec web grep -r foo /app", "kubectl exec pod -- grep -r foo .",
                    "docker compose exec web grep -R foo ."):
            with self.subTest(cmd=cmd):
                got, w = self.warns(cmd, c)
                self.assertIsNone(got, cmd)
                self.assertEqual(len(w), 1, w)
                self.assertIn("remote", w[0])
                self.assertIn("not checked", w[0])

    def test_2_remote_recursive_grep_secret_pattern_is_refused_unless_a_way_out(self):
        c = self.clean()
        for cmd in ("ssh host 'cd /srv && grep -rn DB_PASSWORD .'", "docker exec web grep -r token /app",
                    "kubectl exec pod -- grep -R api_key ."):
            with self.subTest(cmd=cmd):
                got = sg.secret_block(cmd, c)
                self.assertIsNotNone(got, cmd)
                self.assertIn("--exclude='.env*'", got)
        for cmd in ("ssh host 'cd /srv && grep -rln DB_PASSWORD .'", "ssh host grep -rc PASSWORD .",
                    "ssh host \"grep -rn --exclude='.env*' --exclude-dir=.secrets PASSWORD .\""):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.warns(cmd, c), (None, []), cmd)

    def test_2_remote_quiet_grep_no_warn_and_remote_cd_keeps_local_cwd(self):
        d = self.tree()
        for cmd in ("ssh host grep -rl KEY .", "ssh host grep KEY app.log", "docker exec web ls"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.warns(cmd, d), (None, []))
        got, w = self.warns("ssh host 'cd /tmp' && grep -r KEY .", d)
        self.assertIsNotNone(got)                         # the local grep still sees the local cwd
        got, w = self.warns("ssh host cat /srv/.env", d)
        self.assertIsNotNone(got)                         # a remote cat of .env stays refused

    # 3. -e is quiet only for git cat-file
    def test_3_git_grep_dash_e_is_not_quiet(self):
        for cmd in ("git grep -e PAT -- .env", "git grep --no-index -e KEY .env", "git grep -e KEY .secrets/db",
                    "git show -e HEAD:.env", "git diff -e -- .env"):
            with self.subTest(cmd=cmd):
                got = sg.secret_block(cmd)
                self.assertIsNotNone(got, cmd)
                self.assertNotIn("\n", got)
        for cmd in ("git cat-file -e HEAD:.env", "git grep -e PAT -- src", "git grep -l -e PAT -- .env",
                    "git grep -c -e PAT -- .env"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(sg.secret_block(cmd), cmd)

    # 4. both WARN lines kept
    def test_4_secret_warn_is_kept_next_to_another_warn(self):
        import json as _json
        import unittest.mock as mock
        import agent_guard
        d = self.clean()
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "s1", "cwd": d,
                   "tool_input": {"command": 'cd "$DIR" && grep -r foo .'}, "tool_use_id": "toolu_g3"}
        got = agent_guard.run(_json.dumps(payload))
        self.assertEqual(got[0], "WARN", got)
        self.assertIn("secret guard", got[1])
        real = agent_guard.handle

        def other_warn(p):
            res = real(p)
            return ("WARN", "board guard: other check; allowed") if res[0] == "OK" else res
        with mock.patch.object(agent_guard, "handle", other_warn):
            got = agent_guard.run(_json.dumps(payload))
        self.assertEqual(got[0], "WARN", got)
        self.assertIn("secret guard", got[1])
        self.assertIn("board guard: other check", got[1])

    def test_4_a_broken_check_warn_is_kept_next_to_another_warn(self):
        import json as _json
        import unittest.mock as mock
        import agent_guard
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "s1",
                   "tool_input": {"command": "cat .env"}, "tool_use_id": "toolu_g4"}
        real = agent_guard.handle

        def other_warn(p):
            res = real(p)
            return ("WARN", "board guard: other check; allowed") if res[0] == "OK" else res
        with mock.patch.object(sg, "secret_block", side_effect=ValueError("x")):
            self.assertEqual(agent_guard.run(_json.dumps(payload))[0], "BLOCK")
        with mock.patch.object(sg, "secret_block", side_effect=ImportError("x")), \
                mock.patch.object(agent_guard, "handle", other_warn):
            got = agent_guard.run(_json.dumps(payload))
        self.assertIn("could not check", got[1])
        self.assertIn("board guard: other check", got[1])

    # 5. the refusal names the ways out
    def test_5_grep_r_refusal_names_the_ways_out(self):
        d = self.tree()
        got = sg.secret_block("grep -r KEY %s" % d)
        self.assertIsNotNone(got)
        self.assertNotIn("\n", got)
        for way in ("-l", "--exclude='.env*'", "--exclude-dir=.secrets", "narrower root"):
            self.assertIn(way, got)
        self.assertNotIn(FAKE, got)
        cat = sg.secret_block("cat .env")
        self.assertNotIn("--exclude", cat)               # a cat refusal keeps its own hint

    # 6. rg -r is replace
    def test_6_rg_dash_r_is_not_recursive(self):
        d = self.tree()
        for cmd in ("rg -r X KEY %s", "rg -r X -n KEY %s", "rg --replace X KEY %s"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.warns(cmd % d), (None, []))
        self.assertFalse(sg.grep_recursive(["-r", "X", "KEY"], "rg"))
        self.assertTrue(sg.grep_recursive(["-r", "KEY"], "grep"))
        self.assertIsNotNone(sg.secret_block("rg -r X KEY %s/.env" % d))   # a named secret file still refused
        self.assertIsNotNone(sg.secret_block("grep -r KEY %s" % d))


class TestSecretGuard2Hook(GuardCase):
    """Through agent-guard.sh: the fast path sends only .env/.secrets names and recursive greps to python."""

    def fake_python_run(self, command):
        d = tempfile.mkdtemp(prefix="secret_guard_fast_")
        self.addCleanup(shutil.rmtree, d, True)
        marker = os.path.join(d, "started")
        fake = os.path.join(d, "python3")
        with open(fake, "w") as fh:
            fh.write("#!/bin/sh\ntouch '%s'\ncat >/dev/null\necho OK\n" % marker)
        os.chmod(fake, 0o755)
        import json as _json
        payload = _json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "s1",
                               "tool_input": {"command": command}, "tool_use_id": self.tid()})
        env = dict(os.environ, PATH=d + os.pathsep + os.environ["PATH"])
        r = subprocess.run([os.path.join(ROOT, "bin", "agent-guard.sh")], input=payload, capture_output=True,
                           text=True, env=env, timeout=30, cwd=d)
        return os.path.exists(marker), r

    def test_python_starts_only_for_a_name_or_a_recursive_grep(self):
        for cmd in ("grep -r KEY src", "grep -rn KEY .", "grep -R KEY .", "grep --recursive KEY .",
                    "grep -d recurse K .", "egrep -ri KEY .", "cat .env", "ls .secrets", "cat .ENV"):
            with self.subTest(cmd=cmd):
                started, r = self.fake_python_run(cmd)
                self.assertTrue(started, cmd)
        for cmd in ("ls", "ssh host ls", "docker exec web ls", "sudo -u www-data ls", "grep KEY src/a.py",
                    "grep -c KEY a.txt", "grep -i KEY a.txt && ls -r", "grep --ignore-case KEY a.txt", "git diff",
                    "jq . package.json", "echo hi | grep -v x; ls -r", "nice -n 5 ls"):
            with self.subTest(cmd=cmd):
                started, r = self.fake_python_run(cmd)
                self.assertFalse(started, cmd)
                self.assertEqual(r.returncode, 0)

    def test_the_hook_refuses_the_new_forms_and_allows_the_clean_ones(self):
        for cmd in ("ssh host cat /srv/app/.env", "docker compose exec web cat .env", "sudo -u x cat .env",
                    "git show HEAD:.env", "jq . .secrets/a.json", "cat .ENV"):
            with self.subTest(cmd=cmd):
                r = self.pre_bash(cmd)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
                self.assertIn("secret guard", r.stderr)
        for cmd in ("ssh host ls", "sudo -u www-data ls", "grep -r KEY src", "grep -rl KEY ."):
            with self.subTest(cmd=cmd):
                r = self.pre_bash(cmd)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertNotIn("secret guard", r.stderr)

    def test_a_recursive_grep_in_the_hook_uses_the_payload_cwd(self):
        d = tempfile.mkdtemp(prefix="secret_guard_cwd_")
        self.addCleanup(shutil.rmtree, d, True)
        with open(os.path.join(d, ".env"), "w") as fh:
            fh.write("KEY=%s\n" % FAKE)
        r = self.pre_bash("grep -r KEY .", cwd=d)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertNotIn(FAKE, r.stdout + r.stderr)
        self.assertEqual(self.pre_bash("grep -rl KEY .", cwd=d).returncode, 0)


class TestNeverSilent(unittest.TestCase):
    """A guard exception prints one WARN line and then allows."""

    def run_with_broken_check(self, tool, tin):
        import json as _json
        import unittest.mock as mock
        import agent_guard
        payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tin, "session_id": "s1",
                   "tool_use_id": "toolu_x1", "cwd": ROOT}
        with mock.patch.object(sg, "secret_block", side_effect=ValueError("boom FAKE_NOT_A_SECRET")), \
                mock.patch.object(sg, "tool_block", side_effect=KeyError("boom FAKE_NOT_A_SECRET")):
            return agent_guard.run(_json.dumps(payload))

    def test_a_broken_bash_check_refuses(self):
        got = self.run_with_broken_check("Bash", {"command": "cat .env"})
        self.assertEqual(got[0], "BLOCK", got)
        self.assertEqual(got[1], "board guard: this command could not be checked (ValueError) and is refused; "
                                 "write it in a simpler form")
        self.assertNotIn(FAKE, got[1])

    def test_a_missing_guard_file_warns_and_allows(self):
        import json as _json
        import unittest.mock as mock
        import agent_guard
        with mock.patch.dict(sys.modules, {"agent_secret_guard": None}):
            got = agent_guard.run(_json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                               "session_id": "s1", "tool_input": {"command": "cat .env"},
                                               "tool_use_id": "toolu_x4", "cwd": ROOT}))
        self.assertEqual(got[0], "WARN", got)
        self.assertEqual(got[1], "secret guard: could not check (ModuleNotFoundError); allowed")

    def test_an_error_in_the_board_part_stays_allowed(self):
        import json as _json
        import unittest.mock as mock
        import agent_guard
        payload = _json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Agent", "session_id": "s1",
                               "tool_input": {"description": "d"}, "tool_use_id": "toolu_x5", "cwd": ROOT})
        with mock.patch.object(agent_guard, "make_context", side_effect=RuntimeError("x")):
            with self.assertRaises(RuntimeError):     # main() turns it into one WARN line
                agent_guard.run(payload)

    def test_a_bash_call_past_its_checks_is_not_refused_by_a_board_error(self):
        import io
        import json as _json
        import unittest.mock as mock
        import agent_guard
        payload = _json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "s1",
                               "tool_input": {"command": "git push"}, "tool_use_id": "toolu_x6", "cwd": ROOT})
        out = io.StringIO()
        with mock.patch.object(agent_guard, "make_context", side_effect=RuntimeError("x")) as ctx, \
                mock.patch.object(sys, "stdin", io.StringIO(payload)), mock.patch.object(sys, "stdout", out):
            agent_guard.main()
        self.assertTrue(ctx.called)
        self.assertEqual(out.getvalue().strip(), "WARN board guard: RuntimeError x; allowed")

    def test_a_broken_read_check_warns_and_allows(self):
        got = self.run_with_broken_check("Read", {"file_path": "/app/.env"})
        self.assertEqual(got[0], "WARN", got)
        self.assertEqual(got[1], "secret guard: could not check (KeyError); allowed")

    def test_a_working_check_leaves_no_warn(self):
        import json as _json
        import agent_guard
        got = agent_guard.run(_json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "s1",
                                           "tool_input": {"command": "cut -d= -f1 .env"}, "tool_use_id": "toolu_x2"}))
        self.assertEqual(got[0], "OK", got)

    def test_secret_block_raises_instead_of_hiding_an_error(self):
        import unittest.mock as mock
        with mock.patch.object(sg.Check, "run", side_effect=RuntimeError("x")):
            with self.assertRaises(RuntimeError):
                sg.secret_block("cat .env")

    def test_the_hook_refuses_a_broken_bash_check_with_one_line(self):
        d = tempfile.mkdtemp(prefix="secret_guard_warn_")
        self.addCleanup(shutil.rmtree, d, True)
        shim = os.path.join(d, "agent_secret_guard.py")
        with open(shim, "w") as fh:
            fh.write("def secret_block(c, cwd=None):\n    raise OSError('boom')\n\ndef tool_block(t, i):\n    return None\n")
        for name in ("agent_guard.py", "agent-guard.sh"):
            shutil.copy(os.path.join(ROOT, "bin", name), os.path.join(d, name))
        os.chmod(os.path.join(d, "agent-guard.sh"), 0o755)
        import json as _json
        payload = _json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "s1",
                               "tool_input": {"command": "cat .env"}, "tool_use_id": "toolu_x3"})
        r = subprocess.run([os.path.join(d, "agent-guard.sh")], input=payload, capture_output=True, text=True,
                           cwd=d, timeout=30)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(r.stderr.strip(), "board guard: this command could not be checked (OSError) and is refused; "
                                           "write it in a simpler form")


LONE = "\ud800"        # a lone surrogate


def nested(n, inner):
    return "echo $(" * n + inner + ")" * n


class TestOldLetThroughs(GuardCase):
    """guard-old-let-throughs, through the whole hook. The commands are data: never run."""

    def refused(self, r):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
        self.assertIn("guard", r.stderr)

    def clean(self, r):
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stderr.strip(), "")

    def test_a_typed_sub_word_is_plain_text(self):
        r = self.pre_bash("echo __SUB7__; cat .env")
        self.refused(r)
        self.assertIn("secret guard: refused `cat`", r.stderr)
        self.clean(self.pre_bash("echo __SUB7__; cut -d= -f1 .env"))

    def test_a_lone_surrogate_does_not_open_the_guard(self):
        for cmd in ("echo x > %s; cat .env" % LONE, "cat %s/.env" % LONE, "cp x ~/.claude/plugins/%s" % LONE):
            with self.subTest(cmd=ascii(cmd)):
                self.refused(self.pre_bash(cmd))
        self.clean(self.pre_bash("echo x > %s" % LONE))

    def test_a_lone_surrogate_is_checked_like_any_character(self):
        r = self.pre_bash("cat %s/.env" % LONE)
        self.refused(r)
        self.assertIn("secret guard: refused", r.stderr)        # the real check, not "could not be checked"
        self.clean(self.pre_bash("rm %s" % LONE))

    def test_a_locale_that_cannot_print_the_path_still_refuses(self):
        r = self.pre_bash("cat \u6587/.env", extra_env={"LC_ALL": "en_US.ISO8859-1"})
        self.refused(r)
        self.assertIn("secret guard", r.stderr)

    def gone_cwd(self, command):
        d = tempfile.mkdtemp(prefix="guard_gone_")
        self.addCleanup(shutil.rmtree, d, True)
        import json as _json
        payload = _json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "s1",
                               "tool_input": {"command": command}, "tool_use_id": self.tid(), "cwd": d})
        return subprocess.run(["bash", "-c", 'cd "$1" && rmdir "$1" && exec "$2"', "_", d,
                               os.path.join(ROOT, "bin", "agent-guard.sh")], input=payload, capture_output=True,
                              text=True, timeout=30, env=dict(os.environ, CLAUDE_CONFIG_DIR=self.cfg))

    def test_a_deleted_working_folder(self):
        r = self.gone_cwd("cat .env")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("secret guard: refused `cat`", r.stderr)
        r = self.gone_cwd("cut -d= -f1 .env")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("allowed", r.stderr)

    def test_nesting_deeper_than_the_limit_is_refused_only_near_a_secret(self):
        for n in (5, 6, 30):
            with self.subTest(n=n):
                self.refused(self.pre_bash(nested(n, "cat .env")))
        for n in (6, 30):
            with self.subTest(deep=n):
                self.assertIn("nested too deep", self.pre_bash(nested(n, "cat .env")).stderr)
        self.refused(self.pre_bash(nested(6, "date") + "; cut -d= -f1 .env"))     # accepted over-block
        self.clean(self.pre_bash(nested(30, "date")))
        self.clean(self.pre_bash(nested(5, "date") + "; cut -d= -f1 .env"))

    def test_a_backslash_newline_inside_the_secret_name(self):
        self.refused(self.pre_bash("cat .e\\\nnv"))

    def test_a_heredoc_line_ending_in_a_backslash_does_not_swallow_the_end_line(self):
        self.refused(self.pre_bash("cat > f <<'EOF'\na \\\nEOF\ncat .env"))

    def test_a_newline_after_an_escaped_backslash_or_a_comment_still_starts_a_command(self):
        with open(self.repo.path(".env"), "w") as fh:
            fh.write("KEY=%s\n" % FAKE)
        for cmd in ("echo a\\\\\ngrep -r KEY .", "# note\\\ngrep -r KEY ."):
            with self.subTest(cmd=cmd):
                r = self.pre_bash(cmd)
                self.refused(r)
                self.assertIn("secret guard: refused", r.stderr)

    def test_everyday_commands_stay_allowed(self):
        for cmd in ('git commit -m "a\nremove b"', 'echo "$TMPDIR/x"', "grep -E 'a\\.b' f"):
            with self.subTest(cmd=cmd):
                self.clean(self.pre_bash(cmd))


BARE_REFUSED = [
    # A: .env followed directly by an expansion
    "cat .env$SUFFIX", 'cat ".env${X}"', "cat .env$(echo .prod)", "cat .env`echo .prod`", "cat .env$1",
    "cat .env$@", "cat .env$*", "cat .env{,.prod}", 'cat ".env${X:-a/b}"', "cat .env${X:-${Y}/b}", "F=.env$X; cat $F",
    "cp .env$X /tmp/y; cat /tmp/y", "source .env$X; echo $KEY", "git show HEAD:.env$X",
    # C: the loop variable of `for`
    "for f in .env .env.local; do cat $f; done", 'for f in .env*; do echo "== $f"; grep DB_ "$f"; done',
    "for l in $(cat .env); do echo $l; done",
]
BARE_STILL_REFUSED = [
    "cat .env.$X", "cat .env.${X}", "cat .secrets/$D",
    # the loop words are read before the variable loses its old marks
    "V=$(cat .env); for V in $V; do echo $V; done", "F=.env; for F in $F; do cat $F; done",
]
BARE_ALLOWED = [
    "[ -f .env$X ] && echo yes", "cp .env.example .env$X", "for n in a b; do cp .env.$n /tmp/$n; done",
    "docker run --env-file .env.$STAGE web", "docker compose --env-file .env$STAGE up -d", "cut -d= -f1 .env$X",
    "V=$(grep '^KEY=' .env$X | cut -d= -f2-); psql \"$V\"", "cat .env.example", "git log -p --grep '\\.env$' -- src",
    # C
    'for f in .env*; do cut -d= -f1 "$f"; done',
    "for f in .env a; do cut -d= -f1 $f; done; for f in b; do head $f; done",
    "F=.env; for F in a b; do cat $F; done",
    # a substitution as the command word is a known limit; these must not become over-blocks
    "env $(cat .env | xargs) node server.js", "export $(grep -v '^#' .env | xargs) && node server.js",
    'eval "$(cat .env)"', "A=($(cat .env))", "A=(\n$(cat .env)\n)", "conf[db]=$(grep KEY .env | cut -d= -f2-)",
    "echo $(( $(grep PORT .env | cut -d= -f2) + 1 ))", "if (( $(grep PORT .env | cut -d= -f2) > 1 )); then :; fi",
    "[[ ( $(grep KEY .env) == x ) ]] && echo has", "sudo -u $(grep DB_USER .env | cut -d= -f2) psql",
    "$(which python) run.py --env .env", "$(cut -d= -f1 .env)",
]


# secret-guard-do-assign. @ is a value read into V
READ_K = "V=$(grep '^K=' .env | cut -d= -f2-)"
KEYWORD_REFUSED = [
    'for K in A B; do V=$(grep "^$K=" .env | cut -d= -f2-); echo "$K=$V"; done', "for i in a; do F=.env; cat $F; done",
    "for i in a; do @ && echo $V; done", "for i in a; do A=1 @; echo $V; done", "if true; then @; echo $V; fi",
    "if a; then :; else @; echo $V; fi", "if @; then echo $V; fi", "if a; then :; elif @; then echo $V; fi",
    "while @; do echo $V; done", "until @; do :; done; echo $V", "! @; echo $V", "{ @; echo $V; }",
    "f() { @; echo $V; }; f", "time -p @; echo $V", "for i in a; do { @; echo $V; }; done",
    "while IFS= read -r l; do V=$l; echo $V; done < .env",
    "case x in a) @; echo $V;; esac", "if true && @; then echo $V; fi",       # refused before this task too
]
KEYWORD_ALLOWED = [
    'for k in A; do @; psql "$V"; done', "for k in A; do @; echo ${#V}; done",
    'for k in A; do @; [ -n "$V" ] && echo "$k set"; done', 'for k in A; do @; printf %s "$V" | shasum; done',
    "if ! @; then echo missing; fi", "for d in a b; do E=$d/.env; [ -f $E ] || continue; cut -d= -f1 $E; done",
    # the assignment of a child, not of this shell
    "env @ node x; echo $V", "do sudo @ node x; echo $V", "time env @ node x; echo $V", "sudo time @ node x; echo $V",
    "/usr/bin/time @ node x; echo $V", "docker exec web @ node x; echo $V",
    # used on its own command: the shell expands $F before the assignment, so nothing is printed
    "for i in a; do F=.env cat $F; done",
]
DECLARE_REFUSED = [
    "f() { local @; echo $V; }; f", "f() { local V=$(cat .env); echo $V; }", "export F=.env; cat $F",
    "declare F=.env; cat $F", "declare -x @; echo $V", "typeset @; echo $V", "readonly F=.env; cat $F",
    "for i in a; do export F=.env; cat $F; done", "builtin export A=1 F=.env; cat $F",
]
DECLARE_ALLOWED = [
    "export @; node x.js", 'f() { local @; psql "$V"; }; f', "declare -a A", "export PATH=$PATH:/x",
    "readonly F=.env.example; cat $F", "local F=.env; cut -d= -f1 $F",
]


class TestKeywordAssign(unittest.TestCase):
    """secret-guard-do-assign: an assignment after a shell keyword, or by local, declare, typeset, readonly and
    export. The commands are data."""

    def check(self, rows, refused):
        for row in rows:
            cmd = row.replace("@", READ_K)
            with self.subTest(cmd=cmd):
                self.assertEqual(sg.secret_block(cmd) is not None, refused, cmd)

    def test_after_a_keyword_refused(self):
        self.check(KEYWORD_REFUSED, True)

    def test_after_a_keyword_allowed(self):
        self.check(KEYWORD_ALLOWED, False)

    def test_declaring_builtin_refused(self):
        self.check(DECLARE_REFUSED, True)

    def test_declaring_builtin_allowed(self):
        self.check(DECLARE_ALLOWED, False)


class TestKeywordAssignHook(GuardCase):

    def test_through_the_whole_hook(self):
        for cmd in ("for i in a; do F=.env; cat $F; done", "export F=.env; cat $F"):
            with self.subTest(cmd=cmd):
                r = self.pre_bash(cmd)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
                self.assertIn("secret guard", r.stderr)
        for cmd in ('for k in A; do @; psql "$V"; done', "export @; node x.js"):
            cmd = cmd.replace("@", READ_K)
            with self.subTest(cmd=cmd):
                r = self.pre_bash(cmd)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertNotIn("secret guard", r.stderr)


# a cd inside $( ) is a subshell: it must not move the root of a later recursive grep. @ is the substitution of READ_K
SUB_CD_REFUSED = [
    "if ROOT=$(cd clean && pwd) grep -rn API_KEY .; then :; fi",
    "{ D=$(cd clean && pwd) grep -r K .; }",
    'f() { local V=@ ROOT=$(cd clean && pwd); grep -rn API_KEY .; psql "$V"; }; f',
    "export V=@ ROOT=$(cd clean && pwd); grep -rn API_KEY .",
    "for i in a; do V=@ D=$(cd clean && pwd); grep -r K .; done",
]
# run from clean/ (no .env): the base refuses each through the cd inside $( ), which the guard must still follow
SUB_CD_TRACE_REFUSED = [
    'ROOT=$(cd "$X" && pwd); grep -rn password "$ROOT"',
    'ROOT=$(cd ../dirty && pwd); cd "$ROOT" && grep -rn K .',
    'ROOT=$(cd ../dirty && pwd); grep -rn K . "$ROOT"',
]


class TestSubstitutionKeepsCwd(GuardCase):
    """secret-guard-do-assign: the folder of a fake .env, with a clean/ folder that holds none. The commands are data."""

    def setUp(self):
        super().setUp()
        self.d = tempfile.mkdtemp(prefix="sub_cd_")
        self.addCleanup(shutil.rmtree, self.d, True)
        os.mkdir(os.path.join(self.d, "clean"))
        os.mkdir(os.path.join(self.d, "dirty"))
        for folder in (self.d, os.path.join(self.d, "dirty")):
            with open(os.path.join(folder, ".env"), "w") as fh:
                fh.write("K=%s\n" % FAKE)

    def test_a_cd_inside_a_substitution_is_not_ours(self):
        for row in SUB_CD_REFUSED:
            cmd = row.replace("@", READ_K[2:])
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(sg.secret_block(cmd, self.d), cmd)

    def test_the_cd_of_a_substitution_still_leaves_its_trace(self):
        for cmd in SUB_CD_TRACE_REFUSED:
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(sg.secret_block(cmd, os.path.join(self.d, "clean")), cmd)

    def test_a_late_mark_keeps_the_unresolved_cd(self):
        """The first $( ) reads .env, so only the late mark of D runs the second one: its cd must not clear the note."""
        clean = os.path.join(self.d, "clean")
        cmd = 'cd "$X"; for i in a; do V=%s D=$(cd %s && pwd); grep -rn password .; done' % (READ_K[2:], clean)
        self.assertIsNotNone(sg.secret_block(cmd, clean), cmd)

    def test_a_plain_cd_still_moves_the_root(self):
        self.assertIsNone(sg.secret_block("cd clean && grep -r K .", self.d))

    def test_through_the_whole_hook(self):
        r = self.pre_bash("{ D=$(cd clean && pwd) grep -r K .; }", cwd=self.d)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertNotIn(FAKE, r.stdout + r.stderr)
        r = self.pre_bash("cd clean && grep -r K .", cwd=self.d)
        self.assertEqual(r.returncode, 0, r.stderr)


class TestBareForms(unittest.TestCase):
    """secret-guard-bare-forms: .env followed by an expansion; the variable of a `for` loop. The commands are data."""

    def test_each_refused_form(self):
        for cmd in BARE_REFUSED + BARE_STILL_REFUSED:
            with self.subTest(cmd=cmd):
                got = sg.secret_block(cmd)
                self.assertIsNotNone(got, cmd)
                self.assertTrue(got.startswith("secret guard: refused"), got)

    def test_each_allowed_form(self):
        for cmd in BARE_ALLOWED:
            with self.subTest(cmd=cmd):
                self.assertIsNone(sg.secret_block(cmd), cmd)


class TestBareFormsHook(GuardCase):

    def test_through_the_whole_hook(self):
        for cmd in ("cat .env$SUFFIX", "for f in .env .env.local; do cat $f; done"):
            with self.subTest(cmd=cmd):
                r = self.pre_bash(cmd)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
                self.assertIn("secret guard", r.stderr)
        for cmd in ("cp .env.example .env$X", "cut -d= -f1 .env$X", 'for f in .env*; do cut -d= -f1 "$f"; done'):
            with self.subTest(cmd=cmd):
                r = self.pre_bash(cmd)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertNotIn("secret guard", r.stderr)

    def test_a_grep_word_split_by_a_backslash_newline_is_joined(self):
        with open(self.repo.path(".env"), "w") as fh:
            fh.write("KEY=%s\n" % FAKE)
        r = self.pre_bash("gr\\\nep -r KEY .", cwd=self.repo.dir)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("secret guard: refused", r.stderr)
        self.assertNotIn(FAKE, r.stdout + r.stderr)


class TestGateFiles(unittest.TestCase):

    def test_the_secret_guard_is_a_gate_file(self):
        import agent_checks
        self.assertIn("bin/agent_secret_guard.py", agent_checks.GATE_FILES)
        self.assertIn("bin/agent_guard.py", agent_checks.GATE_FILES)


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




SUBST_REFUSED = [
    "echo $(cat .env) > y", "echo $(cat .env) >> y", "echo `cat .env` > y", "echo \"$(cat .env)\" > y",
    "printf '%s' $(cat .env) > y", "echo $(cat .env) 2>&1 > y", "echo $(<.env) > y",
    "echo $(cat .env) | tee y", "echo $(cat .env) | cat", "echo $(cat .env) | tee -a y",
    "cat <<< $(cat .env) > y", "cat > y <<< $(cat .env)",
    "cat <<EOF\n$(cat .env)\nEOF", "cat > y <<EOF\n$(cat .env)\nEOF", "cat > y <<EOF\nkey: `cat .env`\nEOF",
    "cat <<-EOF\n\t$(cat .env)\nEOF", "tee y <<EOF\n$(cat .secrets/db)\nEOF",
]
SUBST_ALLOWED = [
    "echo $(date) > y", "X=$(git rev-parse HEAD)", "echo $(git rev-parse HEAD) > y", "echo `date` | tee y",
    "cat > y <<EOF\nnow: $(date)\nEOF", "cat <<'EOF'\n$(cat .env)\nEOF", "cat > y <<'EOF'\n`cat .env`\nEOF",
    "X=$(cat .env)", "V=$(grep '^KEY=' .env | cut -d= -f2-); psql \"$V\"", "cp .env /tmp/copy", "cat .env > y",
]


class TestSubstitutionReachesRedirect(unittest.TestCase):
    """secret-subst-redirect: a secret read inside $( ) or backticks is refused whatever follows it."""

    def test_each_refused_form(self):
        for cmd in SUBST_REFUSED:
            with self.subTest(cmd=cmd):
                got = sg.secret_block(cmd)
                self.assertIsNotNone(got, cmd)
                self.assertTrue(got.startswith("secret guard: refused"), got)

    def test_each_allowed_form(self):
        for cmd in SUBST_ALLOWED:
            with self.subTest(cmd=cmd):
                self.assertIsNone(sg.secret_block(cmd), cmd)


if __name__ == "__main__":
    unittest.main()
