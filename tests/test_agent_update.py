"""Tests of bin/agent_update.py: auto update, plugin versions, the settings backup.

requirements/settings-configure.md. One class per feature. Older task contracts: git log -p of this file.
"""

import json
import os
import pty
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin")
for p in (HERE, BIN):
    if p not in sys.path:
        sys.path.insert(0, p)

import agent_conf  # noqa: E402
from scripthelp import ScriptCase  # noqa: E402
import agent_update  # noqa: E402

TAIL = (". Auto update on: installs by itself within 10 min, then Orca sessions reload themselves at their next idle point, elsewhere /reload-plugins. "
        "Off: claude plugin update auto-pipeline@auto-pipeline")


def update_mod():
    import agent_update
    return agent_update


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def write_json(path, data, raw=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(raw if raw is not None else json.dumps(data, indent=2))
    return path


def git(cwd, *args):
    subprocess.run(["git", "-C", cwd] + list(args), check=True, capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                            GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))


SETTINGS = {
    "model": "opus",
    "extraKnownMarketplaces": {
        "other": {"source": {"source": "github", "repo": "x/other"}},
        "auto-pipeline": {"source": {"source": "github", "repo": "maverick1014/auto-pipeline"}},
    },
    "enabledPlugins": {"auto-pipeline@auto-pipeline": True},
}
KNOWN = {
    "claude-plugins-official": {"source": {"source": "github", "repo": "anthropics/claude-plugins-official"},
                                "installLocation": "/x/official", "lastUpdated": "2026-11-04T07:04:39.737Z"},
    "auto-pipeline": {"source": {"source": "github", "repo": "maverick1014/auto-pipeline"},
                      "installLocation": "/x/auto-pipeline", "lastUpdated": "2026-11-04T01:32:15.992Z"},
}


class Tmp(unittest.TestCase):
    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="auto_update_"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.cdir = os.path.join(self.base, "home", ".claude")
        os.makedirs(self.cdir)
        self.user = os.path.join(self.base, "u", "auto-pipeline.conf")
        p = mock.patch.dict(os.environ, {"AUTO_PIPELINE_USER_CONF": self.user,
                                         "HOME": os.path.join(self.base, "home")})
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("CLAUDE_CONFIG_DIR", None)
        os.environ.pop("AUTO_PIPELINE_VERSION_URL", None)

    def settings_path(self):
        return os.path.join(self.cdir, "settings.json")

    def known_path(self):
        return os.path.join(self.cdir, "plugins", "known_marketplaces.json")

    def load(self, path):
        with open(path) as fh:
            return json.load(fh)


# ------------------------------------------------------------- 1: the key

class TestKey(Tmp):
    # settings-configure 2026-11-25: Auto update is a Configure boolean, default on
    def test_a_configure_setting_default_on(self):
        by = {x["key"]: x for x in agent_conf.SETTINGS}
        self.assertEqual((by["auto_update"]["type"], by["auto_update"]["default"]), ("boolean", True))
        self.assertIs(agent_conf.get("auto_update", {"HOME": os.path.join(self.base, "home")}), True)


# ------------------------------------------------------- 2: apply (native)

class TestApply(Tmp):
    def test_claude_dir(self):
        u = update_mod()
        self.assertEqual(u.MARKETPLACE, "auto-pipeline")
        self.assertEqual(u.claude_dir(), self.cdir)
        self.assertEqual(u.claude_dir({"CLAUDE_CONFIG_DIR": "/cfg", "HOME": "/h"}), "/cfg")
        self.assertEqual(u.claude_dir({"CLAUDE_CONFIG_DIR": "", "HOME": "/h"}), "/h/.claude")

    def test_both_files_get_it_and_nothing_else_changes(self):
        u = update_mod()
        s = write_json(self.settings_path(), SETTINGS)
        k = write_json(self.known_path(), KNOWN)
        s_before, k_before = open(s).read(), open(k).read()
        lines = u.apply_auto_update(False, self.cdir)
        self.assertIsInstance(lines, list)
        self.assertEqual(open(s + ".bak-auto-pipeline").read(), s_before)
        self.assertEqual(open(k + ".bak-auto-pipeline").read(), k_before)
        want_s = json.loads(json.dumps(SETTINGS))
        want_s["extraKnownMarketplaces"]["auto-pipeline"]["autoUpdate"] = False
        want_k = json.loads(json.dumps(KNOWN))
        want_k["auto-pipeline"]["autoUpdate"] = False
        self.assertEqual(self.load(s), want_s)
        self.assertEqual(self.load(k), want_k)
        self.assertEqual(list(self.load(s)), list(SETTINGS), "key order kept")
        self.assertEqual(list(self.load(k)), list(KNOWN))
        u.apply_auto_update(True, self.cdir)
        self.assertIs(self.load(s)["extraKnownMarketplaces"]["auto-pipeline"]["autoUpdate"], True)
        self.assertIs(self.load(k)["auto-pipeline"]["autoUpdate"], True)
        self.assertNotIn("autoUpdate", self.load(s)["extraKnownMarketplaces"]["other"])
        self.assertNotIn("autoUpdate", self.load(k)["claude-plugins-official"])

    def test_already_set_writes_nothing(self):
        u = update_mod()
        data = json.loads(json.dumps(KNOWN))
        data["auto-pipeline"]["autoUpdate"] = True
        k = write_json(self.known_path(), data, raw=json.dumps(data))
        before = os.stat(k).st_mtime_ns, open(k).read()
        time.sleep(0.01)
        u.apply_auto_update(True, self.cdir)
        self.assertEqual((os.stat(k).st_mtime_ns, open(k).read()), before)
        self.assertFalse(os.path.exists(k + ".bak-auto-pipeline"))

    def test_no_entry_or_broken_or_missing_is_untouched(self):
        u = update_mod()
        s = write_json(self.settings_path(), {"model": "opus"})
        k = write_json(self.known_path(), None, raw="{broken")
        u.apply_auto_update(False, self.cdir)
        self.assertEqual(self.load(s), {"model": "opus"})
        self.assertEqual(open(k).read(), "{broken")
        self.assertFalse(os.path.exists(s + ".bak-auto-pipeline"))
        self.assertFalse(os.path.exists(k + ".bak-auto-pipeline"))
        empty = os.path.join(self.base, "empty", ".claude")
        self.assertIsInstance(u.apply_auto_update(True, empty), list)
        self.assertFalse(os.path.exists(empty), "never creates a file or folder")

    def test_cli(self):
        write_json(self.known_path(), KNOWN)
        repo_settings = write_json(os.path.join(self.base, "repo", ".claude", "settings.json"), SETTINGS)
        before = open(repo_settings).read()
        r = subprocess.run([sys.executable, os.path.join(BIN, "agent_update.py"), "apply", "off"],
                           capture_output=True, text=True, env=dict(os.environ), timeout=30,
                           cwd=os.path.join(self.base, "repo"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIs(self.load(self.known_path())["auto-pipeline"]["autoUpdate"], False)
        self.assertEqual(open(repo_settings).read(), before, "a repo's .claude/settings.json is never touched")
        for bad in ([], ["maybe"], ["on", "off"]):
            with self.subTest(args=bad):
                r = subprocess.run([sys.executable, os.path.join(BIN, "agent_update.py"), "apply"] + bad,
                                   capture_output=True, text=True, env=dict(os.environ), timeout=30)
                self.assertEqual(r.returncode, 2)
                self.assertNotIn("Traceback", r.stderr)


# ---------------------------------------------------- 2: versions, notice

class TestVersions(Tmp):
    def plugin(self, version):
        root = os.path.join(self.base, "plugin")
        write_json(os.path.join(root, ".claude-plugin", "plugin.json"), {"name": "auto-pipeline", "version": version})
        return root

    def clone(self, version, subject="release %s: something new"):
        root = os.path.join(self.cdir, "plugins", "marketplaces", "auto-pipeline")
        os.makedirs(root, exist_ok=True)
        if not os.path.isdir(os.path.join(root, ".git")):
            git(root, "init", "-q")
        write_json(os.path.join(root, ".claude-plugin", "plugin.json"), {"name": "auto-pipeline", "version": version})
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", subject % version if "%s" in subject else subject)
        with open(os.path.join(root, "other.txt"), "a") as fh:
            fh.write("x\n")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "a later commit that is not the release")
        return root

    def cache(self, version, checked=None):
        u = update_mod()
        write_json(u.cache_path(), {"checked": checked if checked is not None else time.time(), "version": version})
        return u.cache_path()

    def test_parse_version(self):
        u = update_mod()
        self.assertEqual(u.parse_version("0.29.0"), (0, 29, 0))
        self.assertEqual(u.parse_version("1.2"), (1, 2))
        self.assertGreater(u.parse_version("0.10.0"), u.parse_version("0.9.0"))
        for bad in (None, "", "v1.2", "1.x", "abc"):
            with self.subTest(bad=bad):
                self.assertIsNone(u.parse_version(bad))

    def test_installed_and_clone(self):
        u = update_mod()
        self.assertEqual(u.installed_version(self.plugin("0.29.0")), "0.29.0")
        self.assertIsNone(u.installed_version(os.path.join(self.base, "nowhere")))
        self.assertEqual(u.clone_version(self.cdir), (None, None))
        self.clone("0.30.0")
        self.assertEqual(u.clone_version(self.cdir), ("0.30.0", "release 0.30.0: something new"))

    def test_cache_path_sits_next_to_the_user_file(self):
        self.assertEqual(update_mod().cache_path(), self.user + ".latest.json")

    def test_version_url(self):
        u = update_mod()
        self.assertIsNone(u.version_url(self.cdir, {}))
        write_json(self.known_path(), KNOWN)
        self.assertEqual(u.version_url(self.cdir, {}),
                         "https://raw.githubusercontent.com/maverick1014/auto-pipeline/HEAD/.claude-plugin/plugin.json")
        self.assertEqual(u.version_url(self.cdir, {"AUTO_PIPELINE_VERSION_URL": "file:///x"}), "file:///x")
        write_json(self.known_path(), {"auto-pipeline": {"source": {"source": "directory", "path": "/p"}}})
        self.assertIsNone(u.version_url(self.cdir, {}))

    def test_refresh_and_stale(self):
        u = update_mod()
        remote = write_json(os.path.join(self.base, "remote", "plugin.json"), {"version": "0.31.0"})
        cache = os.path.join(self.base, "c.json")
        self.assertTrue(u.stale(cache))
        u.refresh("file://" + remote, cache, now=1000)
        self.assertEqual(self.load(cache), {"checked": 1000, "version": "0.31.0"})
        self.assertFalse(u.stale(cache, now=1000 + 86399))
        self.assertTrue(u.stale(cache, now=1000 + 86400))
        u.refresh("file://" + os.path.join(self.base, "nope.json"), cache, now=2000)
        self.assertEqual(self.load(cache), {"checked": 2000, "version": None})
        u.refresh("http://127.0.0.1:9/plugin.json", cache, timeout=1, now=3000)
        self.assertEqual(self.load(cache), {"checked": 3000, "version": None})
        with open(cache, "w") as fh:
            fh.write("junk")
        self.assertTrue(u.stale(cache))

    def test_notice_from_the_clone(self):
        u = update_mod()
        self.clone("0.30.0")
        line = u.notice_line(self.plugin("0.29.0"), self.cdir, u.cache_path())
        self.assertEqual(line, "UPDATE: auto-pipeline 0.30.0 available (you run 0.29.0): "
                               "release 0.30.0: something new" + TAIL)

    def test_notice_from_the_cache_has_no_subject(self):
        u = update_mod()
        self.clone("0.30.0")
        self.cache("0.31.0")
        line = u.notice_line(self.plugin("0.29.0"), self.cdir, u.cache_path())
        self.assertEqual(line, "UPDATE: auto-pipeline 0.31.0 available (you run 0.29.0)" + TAIL)

    def test_numeric_compare(self):
        u = update_mod()
        self.cache("0.10.0")
        self.assertIsNotNone(u.notice_line(self.plugin("0.9.0"), self.cdir, u.cache_path()))
        self.assertIsNone(u.notice_line(self.plugin("0.10.0"), self.cdir, u.cache_path()))
        self.assertIsNone(u.notice_line(self.plugin("0.11.0"), self.cdir, u.cache_path()))

    def test_the_subject_is_cut(self):
        u = update_mod()
        self.clone("0.30.0", subject="release 0.30.0: " + "x" * 200)
        line = u.notice_line(self.plugin("0.29.0"), self.cdir, u.cache_path())
        subject = line.split("(you run 0.29.0): ", 1)[1][:-len(TAIL)]
        self.assertEqual(len(subject), 80)
        self.assertTrue(subject.endswith("..."))

    def test_nothing_known(self):
        u = update_mod()
        self.assertIsNone(u.notice_line(self.plugin("0.29.0"), self.cdir, u.cache_path()))
        self.cache(None)
        self.assertIsNone(u.notice_line(self.plugin("0.29.0"), self.cdir, u.cache_path()))
        self.assertIsNone(u.notice_line(os.path.join(self.base, "nowhere"), self.cdir, u.cache_path()))

    def cli(self, *args, env=None):
        e = dict(os.environ)
        e.update(env or {})
        t = time.time()
        r = subprocess.run([sys.executable, os.path.join(BIN, "agent_update.py")] + list(args),
                           capture_output=True, text=True, env=e, timeout=30)
        return r, time.time() - t

    def test_notice_cli_starts_a_refresh_and_never_waits(self):
        u = update_mod()
        remote = write_json(os.path.join(self.base, "remote", "plugin.json"), {"version": "0.32.0"})
        r, took = self.cli("notice", self.plugin("0.29.0"), env={"AUTO_PIPELINE_VERSION_URL": "file://" + remote})
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
        self.assertLess(took, 2.0)
        for _ in range(100):
            if os.path.exists(u.cache_path()) and self.load(u.cache_path()).get("version"):
                break
            time.sleep(0.05)
        self.assertEqual(self.load(u.cache_path())["version"], "0.32.0", "the detached refresh wrote the cache")
        r, _ = self.cli("notice", self.plugin("0.29.0"), env={"AUTO_PIPELINE_VERSION_URL": "file://" + remote})
        self.assertEqual(r.stdout, "UPDATE: auto-pipeline 0.32.0 available (you run 0.29.0)" + TAIL + "\n")

    def test_notice_cli_with_a_hanging_network(self):
        import socket
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        self.addCleanup(srv.close)
        url = "http://127.0.0.1:%d/plugin.json" % srv.getsockname()[1]
        r, took = self.cli("notice", self.plugin("0.29.0"), env={"AUTO_PIPELINE_VERSION_URL": url})
        self.assertEqual(r.returncode, 0)
        self.assertLess(took, 2.0, "the start never waits on the network")
        self.assertNotIn("Traceback", r.stderr)

    def test_fresh_cache_no_refresh(self):
        u = update_mod()
        self.cache("0.29.0", checked=time.time())
        remote = write_json(os.path.join(self.base, "remote", "plugin.json"), {"version": "0.40.0"})
        self.cli("notice", self.plugin("0.29.0"), env={"AUTO_PIPELINE_VERSION_URL": "file://" + remote})
        time.sleep(0.5)
        self.assertEqual(self.load(u.cache_path())["version"], "0.29.0", "checked less than a day ago")

    def test_refresh_cli(self):
        u = update_mod()
        remote = write_json(os.path.join(self.base, "remote", "plugin.json"), {"version": "0.33.0"})
        r, _ = self.cli("refresh", env={"AUTO_PIPELINE_VERSION_URL": "file://" + remote})
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.load(u.cache_path())["version"], "0.33.0")


# ------------------------------------- 3: the start applies the setting

class TestStartApplies(ScriptCase):
    """settings-configure: the main manager's start writes the Auto update setting onto the
    marketplace entries (agent_update.py apply), quietly; was agent-settings.sh --user."""
    script = "agent-start.sh"

    def test_off_then_on(self):
        home = self.repo.fake_home()
        s_ = write_json(os.path.join(home, ".claude", "settings.json"), SETTINGS)
        k = write_json(os.path.join(home, ".claude", "plugins", "known_marketplaces.json"), KNOWN)
        self.repo.set_conf("auto_update", False)
        out = self.assertOk(self.repo.run("agent-start.sh"))
        self.assertIs(json.load(open(s_))["extraKnownMarketplaces"]["auto-pipeline"]["autoUpdate"], False)
        self.assertIs(json.load(open(k))["auto-pipeline"]["autoUpdate"], False)
        self.assertNotIn("autoUpdate set", out)
        self.repo.set_conf("auto_update", True)
        self.assertOk(self.repo.run("agent-start.sh"))
        self.assertIs(json.load(open(k))["auto-pipeline"]["autoUpdate"], True)
        self.assertEqual(self.assertOk(self.repo.run("agent-settings.sh", "get", "auto_update")),
                         "on (from Configure)\n")

    def test_the_settings_script_never_writes_it(self):
        r = self.repo.run("agent-settings.sh", "--user", "auto_update", "off")
        self.assertEqual(r.returncode, 1)
        self.assertFalse(os.path.exists(self.repo.user_conf))


# ----------------------------------------------------------- 4: init

class TestInit(ScriptCase):
    """settings-configure: init asks nothing about auto update and has no --auto-update."""
    script = "agent-init.sh"

    def test_the_flag_is_gone(self):
        r = self.repo.run("agent-init.sh", "--auto-update", "off")
        self.assertEqual(r.returncode, 2)
        self.assertIn("/plugin -> Installed -> auto-pipeline -> Configure", r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.repo.user_conf))

    def test_no_question_and_no_user_file(self):
        r = self.repo.run("agent-init.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Auto update:", r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.repo.user_conf))

    def test_the_init_skill_asks_nothing(self):
        text = read("skills", "init", "SKILL.md")
        self.assertNotIn("--auto-update", text)


# ------------------------------------------------------- 5: start text

class TestStart(ScriptCase):
    script = "agent-start.sh"

    def start(self, env=None):
        return self.assertOk(self.repo.run("agent-start.sh", env=env))

    def lines(self, out, prefix):
        return [l for l in out.splitlines() if l.startswith(prefix)]

    def test_no_auto_update_question_line_any_more(self):
        # settings-configure: the setting has a default (on), nothing to ask
        self.assertEqual(self.lines(self.start(), "AUTO UPDATE:"), [])
        self.assertEqual(self.lines(self.start({"AGENT_ROLE": "task-manager"}), "AUTO UPDATE:"), [])

    def plugin_version(self, version):
        write_json(os.path.join(self.repo.plugin, ".claude-plugin", "plugin.json"),
                   {"name": "auto-pipeline", "version": version})

    def test_update_line(self):
        home = self.repo.fake_home()
        self.plugin_version("0.29.0")
        write_json(self.repo.user_conf + ".latest.json", {"checked": time.time(), "version": "0.30.0"})
        out = self.start()
        self.assertEqual(self.lines(out, "UPDATE:"),
                         ["UPDATE: auto-pipeline 0.30.0 available (you run 0.29.0)" + TAIL])
        self.assertTrue(home)

    def test_no_update_line_when_current(self):
        self.repo.fake_home()
        self.plugin_version("0.30.0")
        write_json(self.repo.user_conf + ".latest.json", {"checked": time.time(), "version": "0.30.0"})
        self.assertEqual(self.lines(self.start(), "UPDATE:"), [])

    def test_never_waits_on_the_network(self):
        import socket
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        self.addCleanup(srv.close)
        self.repo.fake_home()
        self.plugin_version("0.29.0")
        t = time.time()
        self.start({"AUTO_PIPELINE_VERSION_URL": "http://127.0.0.1:%d/p.json" % srv.getsockname()[1],
                    "AGENT_ROLE": "task-manager"})
        self.start({"AUTO_PIPELINE_VERSION_URL": "http://127.0.0.1:%d/p.json" % srv.getsockname()[1]})
        self.assertLess(time.time() - t, 20)


ENV = "AUTO_PIPELINE_USER_CONF"


class TmpCase(unittest.TestCase):
    """A temp folder, and a user file that is never the real ~/.claude one."""

    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="five_fixes_"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.user = os.path.join(self.base, "u", "auto-pipeline.conf")
        self.cfg = os.path.join(self.base, "cfg")
        patcher = mock.patch.dict(os.environ, {ENV: self.user, "CLAUDE_CONFIG_DIR": self.cfg})
        patcher.start()
        self.addCleanup(patcher.stop)

    def folder(self, name, conf):
        """settings-configure: CONF (old key=value text) goes into Configure (user level)."""
        from cityhelp import configure_text  # noqa: E402
        path = os.path.join(self.base, name)
        os.makedirs(path)
        configure_text(conf)
        return path

    def write_user(self, text):
        os.makedirs(os.path.dirname(self.user), exist_ok=True)
        with open(self.user, "w") as fh:
            fh.write(text)


def text(path):
    with open(path) as fh:
        return fh.read()


SETTINGS_ONLY_OURS = {
    "model": "opus",
    "extraKnownMarketplaces": {
        "auto-pipeline": {"source": {"source": "github", "repo": "maverick1014/auto-pipeline"}},
    },
}


KNOWN_ONLY_OURS = {"auto-pipeline": {"source": {"source": "github", "repo": "maverick1014/auto-pipeline"},
                           "installLocation": "/x/auto-pipeline"}}


BAK = ".bak-auto-pipeline"


class TestFirstBackupIsKept(TmpCase):
    def setUp(self):
        super().setUp()
        import agent_update
        self.u = agent_update
        self.cdir = os.path.join(self.base, "home", ".claude")
        self.s = self.write(os.path.join(self.cdir, "settings.json"), SETTINGS_ONLY_OURS)
        self.k = self.write(os.path.join(self.cdir, "plugins", "known_marketplaces.json"), KNOWN_ONLY_OURS)

    def write(self, path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(json.dumps(data, indent=4) + "\n")   # the user's own style, not ours
        return path

    def read(self, path):
        with open(path, "rb") as fh:
            return fh.read()

    def test_many_flips_keep_the_original(self):
        originals = {p: self.read(p) for p in (self.s, self.k)}
        for on in (False, True, False, True, False):
            self.u.apply_auto_update(on, self.cdir)
            for path, raw in originals.items():
                with self.subTest(flip=on, path=path):
                    self.assertEqual(self.read(path + BAK), raw, "the backup is the file before the first flip")
        self.assertIs(json.loads(self.read(self.s))["extraKnownMarketplaces"]["auto-pipeline"]["autoUpdate"], False)
        self.assertIs(json.loads(self.read(self.k))["auto-pipeline"]["autoUpdate"], False)

    def test_an_old_backup_is_never_overwritten(self):
        for path in (self.s, self.k):
            with open(path + BAK, "wb") as fh:
                fh.write(b"older backup\n")
        lines = self.u.apply_auto_update(False, self.cdir)
        for path in (self.s, self.k):
            with self.subTest(path=path):
                self.assertEqual(self.read(path + BAK), b"older backup\n")
        self.assertIs(json.loads(self.read(self.s))["extraKnownMarketplaces"]["auto-pipeline"]["autoUpdate"], False)
        self.assertTrue(any(self.s + BAK in line for line in lines), lines)

    def test_the_first_flip_still_writes_the_backup(self):
        raw = self.read(self.s)
        lines = self.u.apply_auto_update(False, self.cdir)
        self.assertEqual(self.read(self.s + BAK), raw)
        self.assertTrue(any("autoUpdate set to false" in l and self.s + BAK in l for l in lines), lines)


from test_agent_settings import Home, run_cli  # noqa: E402


class TestScopes(unittest.TestCase):
    def setUp(self):
        self.h = Home()
        self.repo = os.path.realpath(self.h.repo)
        self.wt = os.path.join(self.h.base, "wt")
        os.makedirs(self.wt)
        self.wt = os.path.realpath(self.wt)

    def tearDown(self):
        self.h.close()

    def sync(self, folders, **extra):
        return agent_update.sync_scopes(folders, self.h.env(**extra))

    def updates(self):
        return [c for c in self.h.calls() if c["args"][:2] == ["plugin", "update"]]

    def test_all_on_the_newest_no_lines_no_call(self):
        self.h.stamp()
        self.h.installed([{"scope": "user", "version": "0.44.0"},
                          {"scope": "project", "projectPath": self.repo, "version": "0.44.0"}])
        self.assertEqual(self.sync([self.repo]), [])
        self.assertEqual(self.h.calls(), [])

    def test_stale_project_scope_of_this_folder_is_updated_in_that_folder(self):
        self.h.stamp()
        self.h.installed([{"scope": "user", "version": "0.44.0"},
                          {"scope": "project", "projectPath": self.wt, "version": "0.43.0"}])
        out = self.sync([self.wt, self.repo])
        calls = self.updates()
        self.assertEqual(len(calls), 1, self.h.calls())
        self.assertEqual(calls[0]["args"], ["plugin", "update", "auto-pipeline@auto-pipeline", "--scope", "project"])
        self.assertEqual(os.path.realpath(calls[0]["cwd"]), self.wt)
        self.assertEqual(out, ["updated project %s: 0.43.0 -> 0.44.0, Orca sessions reload themselves at their next idle point; elsewhere type /reload-plugins" % self.wt])

    def test_stale_user_scope(self):
        self.h.stamp()
        self.h.installed([{"scope": "user", "version": "0.43.0"},
                          {"scope": "project", "projectPath": self.repo, "version": "0.44.0"}])
        out = self.sync([self.repo])
        self.assertEqual(self.updates()[0]["args"][-2:], ["--scope", "user"])
        self.assertEqual(out, ["updated user: 0.43.0 -> 0.44.0, Orca sessions reload themselves at their next idle point; elsewhere type /reload-plugins"])

    def test_versions_compare_as_numbers(self):
        self.h.stamp()
        self.h.installed([{"scope": "user", "version": "0.9.0"},
                          {"scope": "project", "projectPath": self.repo, "version": "0.10.0"}])
        self.sync([self.repo])
        self.assertEqual([c["args"][-1] for c in self.updates()], ["user"])

    def test_other_folders_and_other_plugins_are_never_touched(self):
        self.h.stamp()
        gone = os.path.join(self.h.base, "gone")
        self.h.installed([{"scope": "user", "version": "0.44.0"},
                          {"scope": "project", "projectPath": gone, "version": "0.26.0"},
                          {"scope": "project", "projectPath": "/somewhere/else", "version": "0.30.0"}])
        self.assertEqual(self.sync([self.repo, self.wt]), [])
        self.assertEqual(self.h.calls(), [])

    def test_local_scope(self):
        self.h.stamp()
        self.h.installed([{"scope": "user", "version": "0.44.0"},
                          {"scope": "local", "projectPath": self.repo, "version": "0.40.0"}])
        self.sync([self.repo])
        self.assertEqual(self.updates()[0]["args"][-2:], ["--scope", "local"])

    def test_a_failed_update_prints_the_exact_command(self):
        self.h.stamp()
        self.h.installed([{"scope": "user", "version": "0.44.0"},
                          {"scope": "project", "projectPath": self.wt, "version": "0.43.0"}])
        self.h.claude_mode("fail")
        out = self.sync([self.wt])
        self.assertEqual(len(out), 1, out)
        self.assertTrue(out[0].startswith("STALE SCOPE: project %s runs 0.43.0, newest 0.44.0" % self.wt), out)
        self.assertIn("boom", out[0])
        self.assertIn("cd %s && claude plugin update auto-pipeline@auto-pipeline --scope project" % self.wt, out[0])

    def test_auto_update_off_prints_the_command_and_runs_nothing(self):
        self.h.installed([{"scope": "user", "version": "0.43.0"},
                          {"scope": "project", "projectPath": "/somewhere/else", "version": "0.44.0"}])
        self.h.configure({"auto_update": False})
        out = self.sync([self.repo])
        self.assertEqual(self.h.calls(), [])
        self.assertEqual(len(out), 1, out)
        self.assertIn("STALE SCOPE: user", out[0])
        self.assertIn("claude plugin update auto-pipeline@auto-pipeline --scope user", out[0])

    def test_a_fresh_lock_means_another_start_is_updating(self):
        self.h.stamp()
        self.h.installed([{"scope": "user", "version": "0.43.0"},
                          {"scope": "project", "projectPath": "/somewhere/else", "version": "0.44.0"}])
        os.mkdir(os.path.join(self.h.cfg, "plugins", ".auto-pipeline-update.lock"))
        out = self.sync([self.repo])
        self.assertEqual(self.h.calls(), [])
        self.assertEqual(len(out), 1, out)
        self.assertIn("STALE SCOPE: 1 scope older than 0.44.0 (user); another session is updating", out[0])

    def test_an_old_lock_is_taken_over_and_removed_after(self):
        self.h.stamp()
        self.h.installed([{"scope": "user", "version": "0.43.0"},
                          {"scope": "project", "projectPath": "/somewhere/else", "version": "0.44.0"}])
        lock = os.path.join(self.h.cfg, "plugins", ".auto-pipeline-update.lock")
        os.mkdir(lock)
        old = time.time() - 3600
        os.utime(lock, (old, old))
        self.sync([self.repo])
        self.assertEqual(len(self.updates()), 1)
        self.assertFalse(os.path.exists(lock))

    def test_no_file_or_bad_file_no_lines_no_raise(self):
        self.h.stamp()
        self.assertEqual(self.sync([self.repo]), [])
        with open(os.path.join(self.h.cfg, "plugins", "installed_plugins.json"), "w") as fh:
            fh.write("[[")
        self.assertEqual(self.sync([self.repo]), [])
        self.assertEqual(self.h.calls(), [])

    def test_installed_plugins_json_is_never_written_here(self):
        self.h.claude_mode("noop")   # the stub claude moves entries like the real one; here only this module could write the file
        self.h.installed([{"scope": "user", "version": "0.43.0"},
                          {"scope": "project", "projectPath": self.repo, "version": "0.44.0"}])
        path = os.path.join(self.h.cfg, "plugins", "installed_plugins.json")
        before = open(path).read()
        self.sync([self.repo])
        self.assertEqual(open(path).read(), before)

    def test_cli(self):
        self.h.installed([{"scope": "user", "version": "0.43.0"},
                          {"scope": "project", "projectPath": self.repo, "version": "0.44.0"}])
        res = run_cli(["sync", self.repo], self.h.env(), script="agent_update.py")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("updated user", res.stdout)

    def test_a_newer_cache_folder_counts_as_newest(self):
        self.h.installed([{"scope": "user", "version": "0.44.0"}])
        folder = os.path.join(self.h.cfg, "plugins", "cache", "auto-pipeline", "auto-pipeline", "0.45.0")
        os.makedirs(os.path.join(folder, ".claude-plugin"))
        open(os.path.join(folder, ".claude-plugin", "plugin.json"), "w").write("{}")
        os.makedirs(os.path.join(self.h.cfg, "plugins", "cache", "auto-pipeline", "auto-pipeline", "0.99.0"))
        out = self.sync([self.repo])
        self.assertEqual(out, ["updated user: 0.44.0 -> 0.45.0, Orca sessions reload themselves at their next idle point; elsewhere type /reload-plugins"])


class TestStalledUpdate(unittest.TestCase):
    """auto-update-stalled (2026-12-17): releases 0.68.13 and 0.69.0 never reached the owner's machine. The cause: sync only
    compared the scopes with versions already on disk and never fetched; `claude plugin update` with a stale marketplace
    clone exits 0 and moves nothing, yet the line said "updated". Now: a throttled fetch, every installed scope, a re-read."""

    def setUp(self):
        self.h = Home()
        self.repo = os.path.realpath(self.h.repo)
        self.other = os.path.join(self.h.base, "other-repo")
        os.makedirs(self.other)
        self.other = os.path.realpath(self.other)
        self.lock = os.path.join(self.h.cfg, "plugins", ".auto-pipeline-update.lock")
        self.stamp_file = os.path.join(self.h.cfg, "plugins", ".auto-pipeline-update.stamp")

    def tearDown(self):
        self.h.close()

    def sync(self, folders=None, **extra):
        return agent_update.sync_scopes([self.repo] if folders is None else folders, self.h.env(**extra))

    def versions(self):
        with open(os.path.join(self.h.cfg, "plugins", "installed_plugins.json")) as fh:
            es = json.load(fh)["plugins"]["auto-pipeline@auto-pipeline"]
        return [(e["scope"], e.get("projectPath"), e["version"]) for e in es]

    def all_on(self, version):
        self.h.installed([{"scope": "user", "version": version},
                          {"scope": "project", "projectPath": self.repo, "version": version},
                          {"scope": "project", "projectPath": self.other, "version": version}])

    def test_a_release_no_scope_knows_yet_reaches_every_installed_scope(self):
        # the incident: every scope on 0.68.12, the remote has 0.69.0, nothing newer on disk
        self.all_on("0.68.12")
        self.h.offer("0.69.0")
        out = self.sync([self.repo])     # a session of ONE repo starts
        self.assertEqual(self.h.calls()[0]["args"], ["plugin", "marketplace", "update", "auto-pipeline"])
        self.assertEqual({v for _s, _p, v in self.versions()}, {"0.69.0"}, (self.versions(), out))
        self.assertEqual(len(out), 3, out)
        self.assertTrue(all(l.startswith("updated ") and "0.68.12 -> 0.69.0" in l for l in out), out)
        self.assertTrue(any(self.other in l for l in out), "the scope of a repo with no session now must be updated too")

    def test_an_update_that_exits_0_and_moves_nothing_is_reported_never_claimed(self):
        self.h.stamp()      # no fetch: the clone is stale, the cache has the newer version
        self.h.installed([{"scope": "user", "version": "0.44.0"},
                          {"scope": "project", "projectPath": self.repo, "version": "0.43.0"}])
        self.h.claude_mode("noop")
        out = self.sync([self.repo])
        self.assertEqual(len(out), 1, out)
        self.assertTrue(out[0].startswith("STALE SCOPE: project %s runs 0.43.0, newest 0.44.0" % self.repo), out)
        self.assertIn("exited 0 but the scope still runs 0.43.0", out[0])
        self.assertNotIn("updated", out[0])

    def test_the_fetch_is_throttled_by_a_stamp(self):
        self.all_on("0.69.0")
        self.sync()
        self.assertEqual([c["args"][:3] for c in self.h.calls()], [["plugin", "marketplace", "update"]])
        stamp = json.load(open(self.stamp_file))
        self.assertIsNone(stamp["error"])
        self.sync()
        self.sync()
        self.assertEqual(len(self.h.calls()), 1, "a second start inside the window must not fetch again")
        self.h.stamp(age=agent_update.FETCH_EVERY_SECONDS + 5)
        self.sync()
        self.assertEqual(len(self.h.calls()), 2, "after the window the next start fetches")

    def test_a_stamp_from_the_future_does_not_hold_the_fetch_back(self):
        self.all_on("0.69.0")
        self.h.stamp(age=-86400)      # the clock jumped: never "fresh for a day"
        self.sync()
        self.assertEqual(len(self.h.calls()), 1)
        open(self.stamp_file, "w").write("not json")
        self.sync()
        self.assertEqual(len(self.h.calls()), 2)

    def test_a_failed_fetch_is_one_line_and_repeats_in_the_window_without_a_new_call(self):
        self.all_on("0.69.0")
        self.h.claude_mode("fail")
        out = self.sync()
        self.assertEqual(len(out), 1, out)
        self.assertTrue(out[0].startswith("UPDATE FAILED: could not fetch the newest auto-pipeline (boom)"), out)
        self.assertIn("claude plugin marketplace update auto-pipeline", out[0])
        again = self.sync()
        self.assertEqual(again, out, "never silent while it keeps failing")
        self.assertEqual(len(self.h.calls()), 1)

    def test_no_claude_on_path_is_reported(self):
        self.all_on("0.69.0")
        out = self.sync(PATH="/nonexistent")
        self.assertEqual(len(out), 1, out)
        self.assertIn("claude was not found on PATH", out[0])

    def test_auto_update_off_never_fetches(self):
        self.all_on("0.69.0")
        self.h.configure({"auto_update": False})
        self.assertEqual(self.sync(), [])
        self.assertEqual(self.h.calls(), [])
        self.assertFalse(os.path.exists(self.stamp_file))

    def test_a_lock_dated_in_the_future_is_taken_over_and_named(self):
        self.h.stamp()
        self.h.installed([{"scope": "user", "version": "0.43.0"},
                          {"scope": "project", "projectPath": self.repo, "version": "0.44.0"}])
        os.mkdir(self.lock)
        future = time.time() + 86400
        os.utime(self.lock, (future, future))
        out = self.sync()
        self.assertEqual(len(out), 2, out)
        self.assertTrue(out[0].startswith("UPDATE LOCK: removed a stale update lock (dated in the future)"), out)
        self.assertTrue(out[1].startswith("updated user"), out)
        self.assertFalse(os.path.exists(self.lock))

    def test_an_old_lock_is_named_when_taken_over(self):
        self.h.stamp()
        self.h.installed([{"scope": "user", "version": "0.43.0"},
                          {"scope": "project", "projectPath": self.repo, "version": "0.44.0"}])
        os.mkdir(self.lock)
        old = time.time() - 7200
        os.utime(self.lock, (old, old))
        out = self.sync()
        self.assertTrue(out[0].startswith("UPDATE LOCK: removed a stale update lock (120 min old)"), out)

    def test_a_fresh_lock_holds_the_fetch_without_a_line(self):
        self.all_on("0.69.0")
        os.mkdir(self.lock)
        self.assertEqual(self.sync(), [])
        self.assertEqual(self.h.calls(), [])
        self.assertTrue(os.path.isdir(self.lock), "another session's lock is never removed")

    def test_the_start_makes_no_claude_call_it_only_spawns_the_worker(self):
        self.all_on("0.68.12")
        self.h.offer("0.69.0")
        with mock.patch.object(agent_update, "_spawn_worker", return_value=None) as spawn:
            out = self.sync(AUTO_PIPELINE_UPDATE_INLINE="0")
        self.assertEqual(self.h.calls(), [], "the start path never runs claude")
        self.assertEqual(spawn.call_count, 1)
        self.assertTrue(spawn.call_args[0][0], "a due window asks the worker to fetch")
        self.assertEqual(out, [])
        self.assertTrue(os.path.exists(self.stamp_file), "the window is claimed before the spawn")

    def test_the_real_detached_worker_installs_and_the_next_start_prints_it(self):
        self.all_on("0.68.12")
        self.h.offer("0.69.0")
        first = self.sync(AUTO_PIPELINE_UPDATE_INLINE="0")
        self.assertEqual(first, [])
        log = os.path.join(self.h.cfg, "plugins", ".auto-pipeline-update.log")
        for _ in range(100):
            if os.path.exists(log):
                break
            time.sleep(0.1)
        self.assertTrue(os.path.exists(log), "the worker left no log")
        self.assertEqual({v for _s, _p, v in self.versions()}, {"0.69.0"})
        out = self.sync(AUTO_PIPELINE_UPDATE_INLINE="0")
        self.assertEqual(len(out), 3, out)
        self.assertTrue(all(l.startswith("updated ") for l in out), out)
        self.assertEqual(self.sync(AUTO_PIPELINE_UPDATE_INLINE="0"), [], "an update line shows once")

    def test_a_failing_scope_is_not_retried_inside_the_window(self):
        self.h.installed([{"scope": "user", "version": "0.43.0"},
                          {"scope": "project", "projectPath": self.repo, "version": "0.44.0"}])
        self.h.stamp()
        self.h.claude_mode("noop")
        first = self.sync()
        self.assertEqual(len(first), 1, first)
        self.assertIn("exited 0 but the scope still runs", first[0])
        n = len(self.h.calls())
        self.assertEqual(n, 1)
        again = self.sync()
        self.sync()
        self.assertEqual(len(self.h.calls()), n, "no new claude call inside the window")
        self.assertEqual(again, first, "the failure stays visible, never silent")
        self.h.stamp(age=agent_update.FETCH_EVERY_SECONDS + 5, tried=True)
        self.sync()
        self.assertEqual([c["args"][:3] for c in self.h.calls()[n:]], [["plugin", "marketplace", "update"], ["plugin", "update", "auto-pipeline@auto-pipeline"]],
                         "after the window: a new fetch, then the retry")

    def test_a_stamp_that_cannot_be_written_is_shown_once_per_start(self):
        self.all_on("0.69.0")
        os.mkdir(self.stamp_file)      # a folder where the file belongs: the write fails
        for _ in range(2):
            out = self.sync()
            self.assertEqual(len(out), 1, out)
            self.assertTrue(out[0].startswith("update stamp not written: "), out)
        self.assertEqual(self.h.calls(), [], "no throttle, no worker")

    def test_lock_held_by_another_session_prints_one_summary_line(self):
        self.h.stamp()
        self.h.installed([{"scope": "user", "version": "0.40.0"},
                          {"scope": "project", "projectPath": self.repo, "version": "0.41.0"},
                          {"scope": "project", "projectPath": self.other, "version": "0.42.0"},
                          {"scope": "local", "projectPath": self.repo, "version": "0.45.0"}])
        os.mkdir(self.lock)
        out = self.sync()
        self.assertEqual(len(out), 1, out)
        self.assertIn("3 scopes older than 0.45.0", out[0])
        self.assertEqual(self.h.calls(), [])

    def test_a_crashed_worker_leaves_a_line_the_next_start_prints(self):
        self.all_on("0.69.0")
        with mock.patch.object(agent_update, "_run_fetch", side_effect=RuntimeError("boom")):
            out = self.sync()      # inline worker: the crash happens inside it
        self.assertEqual(out, ["UPDATE FAILED: update worker crashed: RuntimeError: boom"])
        self.assertFalse(os.path.exists(self.lock), "the lock is released after a crash")
        self.assertEqual(self.sync(), ["UPDATE FAILED: update worker crashed: RuntimeError: boom"], "shown until a later run replaces it")

    def test_a_worker_that_cannot_start_is_one_line(self):
        self.all_on("0.69.0")
        os.mkdir(os.path.join(self.h.cfg, "plugins", ".auto-pipeline-update.out"))      # the output file cannot be opened
        out = self.sync(AUTO_PIPELINE_UPDATE_INLINE="0")
        self.assertEqual(len(out), 1, out)
        self.assertTrue(out[0].startswith("UPDATE FAILED: could not start the update worker: "), out)
        self.assertEqual(self.h.calls(), [])

    def test_the_clone_version_counts_as_newest(self):
        self.all_on("0.68.12")
        self.h.stamp()
        clone = os.path.join(self.h.cfg, "plugins", "marketplaces", "auto-pipeline", ".claude-plugin")
        os.makedirs(clone)
        json.dump({"version": "0.69.0"}, open(os.path.join(clone, "plugin.json"), "w"))
        out = self.sync()
        self.assertEqual({v for _s, _p, v in self.versions()}, {"0.69.0"}, out)


if __name__ == "__main__":
    unittest.main()
