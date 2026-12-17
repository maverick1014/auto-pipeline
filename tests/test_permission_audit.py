"""Examples for `agent-init.sh --permission-audit [--days N]` (requirements/init-user-settings.md part C).

Fixture transcripts carry each denial shape (classifier, human rejection, rm safety check,
chrome timeout) plus a non-denial, a symlinked projects dir, an old file and a secret.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin")
INIT = os.path.join(BIN, "agent-init.sh")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scripthelp import real_transcript  # noqa: E402
NOW = "2026-12-17T12:00:00Z"
FAKE_SK = "sk-" + "live0123456789abcdef"   # a made-up value, split so no scanner takes it for a key


def use(i, name, **inp):
    return {"type": "assistant", "timestamp": "2026-12-10T01:00:00Z", "cwd": "/w/repoA",
            "message": {"content": [{"type": "tool_use", "id": i, "name": name, "input": inp}]}}


def result(i, text, kind=None, pd=None, ts="2026-12-10T01:00:01Z", cwd="/w/repoA", err=True):
    r = {"type": "user", "timestamp": ts, "cwd": cwd,
         "message": {"content": [{"type": "tool_result", "tool_use_id": i, "content": text, "is_error": err}]}}
    if kind:
        r["toolDenialKind"] = kind
    if pd:
        r["permissionDecision"] = pd
    return r


CLS = "Permission for this action was denied by the Claude Code auto mode classifier. Reason: [%s]. If you have other tasks"
RM = "Permission for this command was denied by a built-in Claude Code safety check, not by the user."
HUMAN = "The user doesn't want to proceed with this tool use. The tool use was rejected"


def write(path, recs):
    real_transcript(path, recs)


class AuditCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="permaudit-")
        self.home = os.path.join(self.tmp, "home")
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.home)
        real = os.path.join(self.tmp, "real-projects")
        os.makedirs(os.path.join(self.cfg))
        os.symlink(real, os.path.join(self.cfg, "projects"))     # the symlinked projects dir
        os.symlink(real, os.path.join(self.tmp, "second-link"))
        recs = [
            use("p1", "Bash", command="git push origin main"),
            result("p1", CLS % "Unauthorized Access", "automode-blocked",
                   {"decision": "reject", "reasonType": "classifier", "classifierCategory": "unauthorized_access"}),
            use("p2", "Bash", command="git push origin dev"),
            result("p2", CLS % "Unauthorized Access", "automode-blocked", {"decision": "reject"}, ts="2026-12-12T01:00:00Z"),
            use("h1", "Edit", file_path="/w/repoA/x.py"),
            result("h1", HUMAN, "user-rejected", {"decision": "reject", "source": "user_reject"}),
            use("r1", "Bash", command='rm -rf "$BUILD/out"'),
            result("r1", RM, "permission-rule", {"decision": "reject", "reasonType": "safetyCheck", "circuitBreaker": "dangerousRemoval"}),
            use("c1", "mcp__claude-in-chrome__navigate", url="https://x.test"),
            result("c1", "The extension permission prompt timed out waiting for the user"),
            use("ok1", "Bash", command="ls"),
            result("ok1", "file list", err=False),
            use("ok2", "Bash", command="cat docs"),
            result("ok2", "text says: Permission for this action was denied (in a doc)", err=False),
            use("s1", "Bash", command="curl -H 'Authorization: Bearer abc123SECRETxyz' https://u:pw123@h.test --token=hunter2 API_KEY=" + FAKE_SK + " run"),
            result("s1", CLS % "Data Exfiltration", "automode-blocked", {"decision": "reject"}, cwd="/w/repoB/.claude/worktrees/agent-1"),
            use("m1", "Write", file_path="/Users/x/.claude/projects/-w-repoA/memory/MEMORY.md"),
            result("m1", CLS % "Destructive or Unwanted Actions", "automode-blocked", {"decision": "reject"}),
        ]
        write(os.path.join(real, "-w-repoA", "s1.jsonl"), recs)
        old = [use("o1", "Bash", command="git push old"),
               result("o1", CLS % "Unauthorized Access", "automode-blocked", {"decision": "reject"}, ts="2026-10-01T01:00:00Z")]
        write(os.path.join(real, "-w-repoA", "old.jsonl"), old)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_audit(self, *args, extra_roots=""):
        env = dict(os.environ, HOME=self.home, CLAUDE_CONFIG_DIR=self.cfg, AGENT_AUDIT_NOW=NOW,
                   AGENT_AUDIT_ROOTS=extra_roots, TZ="UTC")
        p = subprocess.run(["bash", INIT, "--permission-audit", *args], capture_output=True, text=True, env=env, cwd=self.tmp)
        return p.returncode, p.stdout, p.stderr


class TestAudit(AuditCase):
    def test_groups_and_counts(self):
        rc, out, err = self.run_audit()
        self.assertEqual(rc, 0, err)
        # 7 denials: 2 push (same group), human, rm, chrome, exfil, memory
        self.assertIn("7 denied tool calls in 6 groups", out)
        push = [l for l in out.splitlines() if "classifier: Unauthorized Access" in l][0]
        self.assertRegex(push, r"\b2\b.*Bash.*repoA.*2026-12-10.*2026-12-12")
        self.assertIn("human rejection", out)
        self.assertIn("rm safety check", out)
        self.assertIn("chrome prompt timeout", out)
        self.assertNotIn("file list", out)
        self.assertNotIn("in a doc", out)

    def test_repo_from_worktree_cwd(self):
        _, out, _ = self.run_audit()
        line = [l for l in out.splitlines() if "Data Exfiltration" in l][0]
        self.assertIn("repoB", line)
        self.assertNotIn("agent-1", line)

    def test_hints(self):
        _, out, _ = self.run_audit()
        self.assertIn("${VAR:?}", out)
        self.assertIn("autoMode.allow", out)
        self.assertIn("autoMode.environment", out)
        self.assertIn("agent-init.sh --memory-dir", out)
        self.assertIn("a human said no", out)
        hints = out.split("Fix hints:")[1].strip().splitlines()
        self.assertEqual(len(hints), 6)

    def test_day_cutoff(self):
        _, out, _ = self.run_audit()
        self.assertNotIn("git push old", out)
        self.assertNotIn("2026-10-01", out)
        rc, out2, _ = self.run_audit("--days", "400")
        self.assertIn("2026-10-01", out2)
        self.assertIn("8 denied tool calls", out2)
        rc, out3, _ = self.run_audit("--days", "2")
        self.assertIn("no denied tool calls", out3)

    def test_dedupe_through_symlinks(self):
        # the same real files reached by cfg/projects, a second link, and again as a root
        _, out, _ = self.run_audit(extra_roots=os.path.join(self.tmp, "second-link") + ":" + os.path.join(self.cfg, "projects"))
        self.assertIn("7 denied tool calls", out)
        self.assertIn("2 transcript files read", out)

    def test_redaction(self):
        _, out, _ = self.run_audit()
        for secret in ("abc123SECRETxyz", "hunter2", "pw123", FAKE_SK[3:]):
            self.assertNotIn(secret, out)
        self.assertIn("***", out)
        import re
        rows = [re.split(r"\d{4}-\d\d-\d\d  ", l)[-1] for l in out.splitlines() if re.search(r"\d{4}-\d\d-\d\d  ", l)]
        self.assertEqual(len(rows), 6)
        for ex in rows:
            self.assertLessEqual(len(ex), 60)

    def test_read_only(self):
        before = sorted((dp, f) for dp, _, fs in os.walk(self.tmp, followlinks=True) for f in fs)
        self.run_audit()
        after = sorted((dp, f) for dp, _, fs in os.walk(self.tmp, followlinks=True) for f in fs)
        self.assertEqual(before, after)

    def test_bad_days(self):
        rc, _, err = self.run_audit("--days", "x")
        self.assertEqual(rc, 2)
        self.assertIn("--days", err)

    def test_empty_config(self):
        shutil.rmtree(os.path.join(self.tmp, "real-projects"))
        rc, out, _ = self.run_audit()
        self.assertEqual(rc, 0)
        self.assertIn("no denied tool calls", out)


class TestChromeSafety(AuditCase):
    def test_browser_url_safety_check_is_not_the_rm_check(self):
        p = os.path.join(self.tmp, "real-projects", "-w-repoA", "c.jsonl")
        write(p, [use("n1", "mcp__claude-in-chrome__navigate", url="file:///a.html"),
                  result("n1", "Can't interact with browser-internal or unparseable URLs.", "permission-rule",
                         {"decision": "reject", "reasonType": "safetyCheck", "reasonCode": "safetyCheck"})])
        _, out, _ = self.run_audit()
        self.assertIn("8 denied tool calls", out)
        self.assertIn("built-in safety check", out)
        self.assertEqual(len([l for l in out.splitlines() if "rm safety check" in l]), 1)


class TestMore(AuditCase):
    def test_memory_rejection_gets_human_hint(self):
        write(os.path.join(self.tmp, "real-projects", "-w-repoA", "m.jsonl"),
              [use("q1", "Edit", file_path="/a/memory/x.md"),
               result("q1", HUMAN, "user-rejected", {"decision": "reject", "source": "user_reject"})])
        _, out, _ = self.run_audit()
        self.assertEqual(out.count("agent-init.sh --memory-dir"), 1)

    def test_stash_push_is_not_a_push_hint(self):
        import agent_permission_audit as a
        self.assertIn("classifier denial", a.hint("classifier: X", "Bash", "git stash push -m x"))
        self.assertIn("push denied", a.hint("classifier: X", "Bash", "git -C /r push origin"))

    def test_days_overflow(self):
        rc, _, err = self.run_audit("--days", "99999999999999")
        self.assertEqual(rc, 2)

    def test_walk_stays_inside_roots(self):
        outside = os.path.join(self.tmp, "outside")
        write(os.path.join(outside, "z.jsonl"), [use("z1", "Bash", command="x"), result("z1", CLS % "Other", "automode-blocked", {"decision": "reject"})])
        os.symlink(outside, os.path.join(self.tmp, "real-projects", "escape"))
        _, out, _ = self.run_audit()
        self.assertNotIn("classifier: Other", out)


sys.path.insert(0, BIN)


class TestRedactUnit(unittest.TestCase):
    def check(self, text, secret, keep=""):
        import agent_permission_audit as a
        out = a.redact(text, 300)
        self.assertNotIn(secret, out, text)
        if keep:
            self.assertIn(keep, out)

    def test_each_form(self):
        self.check("mysql -uroot -pHunter2pw db", "Hunter2pw", "-uroot")
        self.check("mysql -u root -p'Hun ter2' db", "ter2")
        self.check("curl -u admin:pw9x https://h", "pw9x", "admin")
        self.check("curl --user admin:pw9x https://h", "pw9x", "admin")
        self.check("curl -H 'X-Api-Key: k9k9k9' https://h", "k9k9k9")
        self.check("curl -H 'Authorization: Token tk8tk8' https://h", "tk8tk8")
        self.check("curl -H 'Cookie: session=cs7cs7; a=b' https://h", "cs7cs7")
        self.check('echo \'{"password":"pw 6x6"}\'', "6x6")
        self.check("redis-cli -a rd5rd5 ping", "rd5rd5")
        self.check("sshpass -p ss4ss4 ssh h", "ss4ss4")
        self.check("docker login -u me -p dk3dk3", "dk3dk3", "-u me")
        self.check("echo aB3dE6gH9jK2mN5pQ8sT1vW4yZ7b/C0eF3hJ6k", "C0eF3hJ6k")
        self.check("secret: ym2ym2", "ym2ym2")

    def test_entropy_forms(self):
        self.check("curl https://h.test/v1/keys/aB3dE6gH9jK2mN5pQ8sT1v/x", "aB3dE6gH9jK2mN5pQ8sT1v", "/v1/keys/")
        self.check("curl 'https://h/x?sig=v1.zQ9xW8eR7tY6uI5oP4aS3d&a=b'", "zQ9xW8eR7tY6uI5oP4aS3d", "&a=b")
        jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
        for part in jwt.split("."):
            self.check("curl " + jwt, part)
        sec = "Xx1Yy2Zz" + "3Aa4Bb5C" + "c6Dd7Ee8"
        hook = "/".join(["https:", "", "hooks.chat.example", "serv" + "ices", "T" + "0" * 8, "B" + "0" * 8, sec])
        self.check("curl " + hook, sec, "T" + "0" * 8)
        self.check("MYSQL_PWD=hunter2pw mysql db", "hunter2pw", "mysql db")
        self.check("curl -uadmin:pw9x h", "pw9x", "admin")
        self.check('mysql "-pHunter2pw" db', "Hunter2pw")
        self.check("app PW=abc9 run", "abc9")

    def test_grouped_tokens(self):
        u = "3f2b8c1e-9d4a-4b7f-8a65-1c2d3e4f5a6b"
        self.check("curl https://h.test/api/" + u + "/items", u, "https://h.test/api/")
        self.check("heroku auth:token " + u, u)
        self.check("curl 'https://h.test/x?token=" + u + "&a=b'", u, "h.test/x")
        for k in ("abcd1234-efgh5678-ijkl9012-mnop3456", "aB3dE6gH-9jK2mN5p-Q8sT1vW4-yZ7bC0eF", "ABCD-1234-EFGH-5678-IJKL-9012"):
            self.check("run --id " + k + " now", k, "now")

    def test_normal_text_stays(self):
        import agent_permission_audit as a
        for t in ["ls /Users/maverick/auto-pipeline/bin/agent-file.sh",
                  "git merge ideas-einvoice-1216 permission-audit",
                  "git show 8ccd315 and 8ccd3151a2bc",
                  "curl https://h.test/api/items 2026-12-17 ap-fix-login-2024-12-17 rm-guard-lint-tail",
                  "cd /Users/maverick/.claude/plugins/cache/auto-pipeline/0.68.12/bin",
                  "orca terminal close --environment maverick-pc2 --json"]:
            self.assertEqual(a.redact(t, 300), t)

    def test_fallback_reason_is_redacted(self):
        import agent_permission_audit as a
        r = a.classify({"toolDenialKind": "automode-blocked"}, "Reason: token=abc123def456", "Bash")
        self.assertNotIn("abc123def456", r)

    def test_cap_60(self):
        import agent_permission_audit as a
        self.assertLessEqual(len(a.redact("x" * 200)), 60)

    def test_truncates_and_squeezes(self):
        sys.path.insert(0, BIN)
        import agent_permission_audit as a
        s = a.redact("echo   hi\n" + "x " * 100)
        self.assertLessEqual(len(s), 60)
        self.assertTrue(s.endswith("..."))
        self.assertEqual(a.redact("PASSWORD=abc ls"), "PASSWORD=***  ls".replace("  ", " "))
        long_path = "/Users/maverick/.claude/plugins/cache/auto-pipeline/0.68.12/bin"
        self.assertEqual(a.redact(long_path, 200), long_path)
        self.assertIn("***", a.redact("x aB3dE6gH9jK2mN5pQ8sT1vW4yZ7bC0eF3hJ6kL9mNp"))


class TestSettingsLines(AuditCase):
    """dogfood-stale-settings-paths: read-only flags on allow and statusLine lines."""

    def put(self, data):
        self.cache = os.path.join(self.cfg, "plugins", "cache", "auto-pipeline", "auto-pipeline")
        for v in ("0.38.0", "0.70.0"):
            os.makedirs(os.path.join(self.cache, v, "bin"), exist_ok=True)
        path = os.path.join(self.cfg, "settings.json")
        with open(path, "w") as fh:
            json.dump(data, fh)
        with open(path) as fh:
            return fh.read()

    def test_flags_a_missing_and_an_old_version_folder(self):
        c = os.path.join(self.cfg, "plugins", "cache", "auto-pipeline", "auto-pipeline")
        text = self.put({
            "permissions": {"allow": ["Bash(%s/0.12.0/bin/agent-start.sh --release)" % c, "Bash(%s/*/bin/x.sh)" % c,
                                      "Bash(%s/0.70.0/bin/y.sh)" % c]},
            "statusLine": {"type": "command", "command": '"%s/0.38.0/bin/agent-statusline.sh"' % c}})
        rc, out, err = self.run_audit()
        self.assertEqual(rc, 0, err)
        self.assertIn("settings-lines: 3 lines to look at", out)
        self.assertIn("0.12.0", out)
        self.assertIn("no longer exists", out)
        self.assertIn("[statusLine]", out)
        self.assertIn("older than 0.70.0", out)
        self.assertIn("fix:", out)
        self.assertNotIn("x.sh", out)    # the wildcard line is not flagged
        self.assertIn("pinned: goes stale at the next update", out)   # y.sh: the current version, a softer note
        with open(os.path.join(self.cfg, "settings.json")) as fh:
            self.assertEqual(fh.read(), text, "read only")

    def test_repo_settings_local_and_a_path_with_a_space_and_a_current_pin(self):
        self.put({})
        spaced = os.path.join(self.tmp, "Application Support", "home", "plugins", "cache", "auto-pipeline", "auto-pipeline")
        os.makedirs(os.path.join(spaced, "0.70.0", "bin"))
        os.makedirs(os.path.join(spaced, "0.69.0", "bin"))
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(repo, ".claude"))
        subprocess.run(["git", "-C", repo, "init", "-q"], check=True)
        with open(os.path.join(repo, ".claude", "settings.local.json"), "w") as fh:
            json.dump({"permissions": {"allow": [
                "Bash(%s/0.56.0/bin/agent-start.sh --release)" % self.cache, "Bash(rm:*)",
                "Bash(%s/0.70.0/bin/agent-start.sh --take-over)" % spaced,
                "Bash(%s/0.69.0/bin/z.sh)" % spaced]}}, fh)
        env = dict(os.environ, HOME=self.home, CLAUDE_CONFIG_DIR=self.cfg, AGENT_AUDIT_NOW=NOW, AGENT_AUDIT_ROOTS="", TZ="UTC")
        p = subprocess.run(["bash", INIT, "--permission-audit"], capture_output=True, text=True, env=env, cwd=repo)
        out = p.stdout
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("settings.local.json", out)
        self.assertIn("0.56.0", out)
        self.assertIn("no longer exists", out)
        self.assertIn("Bash(rm:*)", out)
        self.assertIn("broad: consider narrowing", out)
        self.assertIn("pinned: goes stale at the next update", out)       # current version, with a space in the path
        self.assertIn("older than 0.70.0", out)                           # 0.69.0 in the spaced path (it exists there)
        self.assertIn("Application Support", out)

    def test_run_from_a_worktree_subfolder_reads_the_main_checkouts_settings(self):
        self.put({})
        main = os.path.join(self.tmp, "mainrepo")
        os.makedirs(os.path.join(main, ".claude"))
        git = lambda *a, cwd=main: subprocess.run(["git", "-C", cwd] + list(a), check=True, capture_output=True)
        git("init", "-q")
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x")
        with open(os.path.join(main, ".claude", "settings.local.json"), "w") as fh:
            json.dump({"permissions": {"allow": ["Bash(%s/0.56.0/bin/main-only.sh)" % self.cache]}}, fh)
        wt = os.path.join(self.tmp, "wt")
        git("worktree", "add", "-q", "-b", "wtb", wt)
        sub = os.path.join(wt, "deep", "er")
        os.makedirs(sub)
        env = dict(os.environ, HOME=self.home, CLAUDE_CONFIG_DIR=self.cfg, AGENT_AUDIT_NOW=NOW, AGENT_AUDIT_ROOTS="", TZ="UTC")
        p = subprocess.run(["bash", INIT, "--permission-audit"], capture_output=True, text=True, env=env, cwd=sub)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("main-only.sh", p.stdout)
        self.assertIn("no longer exists", p.stdout)

    def test_a_shell_prefixed_statusline_gets_the_version_reason(self):
        c = os.path.join(self.cfg, "plugins", "cache", "auto-pipeline", "auto-pipeline")
        self.put({"statusLine": {"type": "command", "command": "/bin/bash %s/0.38.0/bin/agent-statusline.sh" % c}})
        rc, out, err = self.run_audit()
        self.assertEqual(rc, 0, err)
        self.assertIn("older than 0.70.0", out)
        import agent_permission_audit as a
        m = a.PIN_RE.search("/bin/bash %s/0.38.0/bin/agent-statusline.sh" % c)
        self.assertEqual(m.group(1), c)

    def test_flags_a_broad_hand_line(self):
        self.put({"permissions": {"allow": ["Bash(rm:*)", "Bash(ls:*)"]}})
        rc, out, _ = self.run_audit()
        self.assertIn("Bash(rm:*)", out)
        self.assertIn("broad: consider narrowing", out)
        self.assertNotIn("Bash(ls:*)", out)

    def test_nothing_flagged_says_so_and_a_missing_file_prints_nothing(self):
        self.put({"permissions": {"allow": ["Bash(ls:*)"]}})
        _, out, _ = self.run_audit()
        self.assertIn("settings-lines: no stale or broad allow or statusLine lines", out)
        os.unlink(os.path.join(self.cfg, "settings.json"))
        _, out, _ = self.run_audit()
        self.assertNotIn("settings-lines", out)


if __name__ == "__main__":
    unittest.main()


class TestRetentionWindow(AuditCase):
    """transcript-retention: the default window is min(21, cleanupPeriodDays); the output says the days it covered."""

    def set_retention(self, days):
        with open(os.path.join(self.cfg, "settings.json"), "w") as fh:
            json.dump({"cleanupPeriodDays": days}, fh)

    def age(self, name, days):
        import calendar
        import time
        now = calendar.timegm(time.strptime(NOW, "%Y-%m-%dT%H:%M:%SZ"))
        path = os.path.join(self.tmp, "real-projects", "-w-repoA", name)
        os.utime(path, (now - days * 86400, now - days * 86400))

    def test_retention_3_gives_window_3_and_prints_the_covered_days(self):
        self.set_retention(3)
        self.age("s1.jsonl", 2)
        self.age("old.jsonl", 40)
        rc, out, err = self.run_audit()
        self.assertEqual(rc, 0, err)
        self.assertIn("last 3 days", out)
        self.assertIn("Covered: 3.0 days", out)          # the oldest transcript is older than the window: all 3 days covered

    def test_covered_days_stop_at_the_oldest_transcript(self):
        self.set_retention(30)
        self.age("s1.jsonl", 2)
        self.age("old.jsonl", 2)
        rc, out, err = self.run_audit()
        self.assertIn("last 21 days", out)               # min(21, 30)
        self.assertIn("Covered: 2.0 days", out)

    def test_days_flag_still_wins(self):
        self.set_retention(3)
        rc, out, err = self.run_audit("--days", "10")
        self.assertIn("last 10 days", out)
