"""Tests of bin/agent-disk-clean.sh (weekly laptop disk cleanup) and the `ceo board` line.

Every test runs the script with a fake HOME in a temp dir and fake xcrun, brew, launchctl,
pgrep and pkill first on PATH. Nothing here touches a real cache or the real launchd."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, "bin", "agent-disk-clean.sh")

FAKE_XCRUN = """#!%(py)s
import json, os, sys
d = os.environ["FAKE_DIR"]
def load(n, default):
    try:
        return json.load(open(os.path.join(d, n)))
    except Exception:
        return default
a = sys.argv[1:]
open(os.path.join(d, "calls.log"), "a").write("xcrun " + " ".join(a) + "\\n")
if a[:3] == ["--sdk", "iphonesimulator", "--show-sdk-version"]:
    print(open(os.path.join(d, "sdk")).read().strip())
elif a[:3] == ["simctl", "runtime", "list"]:
    print(json.dumps(load("runtimes.json", {})))
elif a[:3] == ["simctl", "list", "devices"]:
    print(json.dumps({"devices": load("devices.json", {})}))
elif a[:3] == ["simctl", "runtime", "delete"]:
    rts = load("runtimes.json", {})
    rts.pop(a[3], None)
    for other in load("drops.json", {}).get(a[3], []):
        rts.pop(other, None)
    json.dump(rts, open(os.path.join(d, "runtimes.json"), "w"))
elif a[:3] == ["simctl", "delete", "unavailable"]:
    pass
else:
    sys.exit(2)
"""

FAKE_BREW = """#!/bin/sh
echo "brew $*" >> "$FAKE_DIR/calls.log"
echo "==> This operation would free approximately 1.5GB of disk space."
"""

FAKE_LAUNCHCTL = """#!/bin/sh
echo "launchctl $*" >> "$FAKE_DIR/calls.log"
"""

# $FAKE_DIR/running: one process-name pattern per line that "runs"
FAKE_PGREP = """#!/bin/sh
echo "pgrep $*" >> "$FAKE_DIR/calls.log"
[ -f "$FAKE_DIR/running" ] || exit 1
while [ $# -gt 0 ]; do
  case "$1" in -*) ;; *) pat=$1;; esac
  shift
done
while read -r line; do
  case "$pat" in *"$line"*) exit 0;; esac
done < "$FAKE_DIR/running"
exit 1
"""

FAKE_PKILL = """#!/bin/sh
echo "pkill $*" >> "$FAKE_DIR/calls.log"
"""


def runtime(uid, version, size=4 * 10 ** 9):
    return {"identifier": uid, "version": version, "sizeBytes": size, "state": "Ready",
            "platformIdentifier": "com.apple.platform.iphonesimulator",
            "runtimeIdentifier": "com.apple.CoreSimulator.SimRuntime.iOS-" + version.replace(".", "-")}


class DiskCase(unittest.TestCase):
    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="disk_clean_"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.home = os.path.join(self.base, "home")
        self.fake = os.path.join(self.base, "fake")
        self.bin = os.path.join(self.base, "fakebin")
        for d in (self.home, self.fake, self.bin, os.path.join(self.home, ".claude")):
            os.makedirs(d)
        for name, body in (("xcrun", FAKE_XCRUN % {"py": sys.executable}), ("brew", FAKE_BREW),
                           ("launchctl", FAKE_LAUNCHCTL), ("pgrep", FAKE_PGREP), ("pkill", FAKE_PKILL)):
            p = os.path.join(self.bin, name)
            with open(p, "w") as fh:
                fh.write(body)
            os.chmod(p, 0o755)
        self.log = os.path.join(self.home, ".claude", "agent-disk-clean.jsonl")
        self.write("sdk", "27.2\n")

    def write(self, name, text):
        with open(os.path.join(self.fake, name), "w") as fh:
            fh.write(text)

    def set_runtimes(self, *rts, devices=None, drops=None):
        self.write("runtimes.json", json.dumps({r["identifier"]: r for r in rts}))
        self.write("devices.json", json.dumps(devices or {}))
        self.write("drops.json", json.dumps(drops or {}))

    def running(self, *names):
        self.write("running", "\n".join(names) + "\n")

    def run_script(self, *args, extra=None):
        env = {"HOME": self.home, "FAKE_DIR": self.fake, "AGENT_DISK_CLEAN_OS": "Darwin",
               "PATH": "%s:%s:/usr/bin:/bin" % (self.bin, os.path.dirname(sys.executable))}
        env.update(extra or {})
        return subprocess.run(["bash", SCRIPT, *args], env=env, capture_output=True, text=True, timeout=60)

    def calls(self):
        try:
            with open(os.path.join(self.fake, "calls.log")) as fh:
                return fh.read().splitlines()
        except OSError:
            return []

    def entries(self):
        with open(self.log) as fh:
            return [json.loads(l) for l in fh if l.strip()]

    def mk(self, *parts, size=1000):
        path = os.path.join(self.home, *parts)
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, "blob"), "wb") as fh:
            fh.write(b"x" * size)
        return path

    def three_runtimes(self):
        # A used by a device, B matches the Xcode SDK (27.2), C unused
        a, b, c = runtime("AAAA", "17.5"), runtime("BBBB", "27.2"), runtime("CCCC", "26.1")
        self.set_runtimes(a, b, c, devices={a["runtimeIdentifier"]: [{"udid": "u1", "name": "iPhone"}]})
        return a, b, c


class TestRuntimes(DiskCase):
    def test_a_run_deletes_only_the_unused_runtime(self):
        self.three_runtimes()
        res = self.run_script("--run")
        self.assertEqual(res.returncode, 0, res.stderr)
        deletes = [c for c in self.calls() if c.startswith("xcrun simctl runtime delete")]
        self.assertEqual(deletes, ["xcrun simctl runtime delete CCCC"])
        self.assertIn("xcrun simctl delete unavailable", self.calls())
        last = self.entries()[-1]
        self.assertEqual(last["kind"], "run")
        self.assertEqual(last["errors"], [])
        self.assertIn("freed_gb", last)

    def test_dry_run_lists_only_the_unused_one_and_deletes_nothing(self):
        self.three_runtimes()
        for args in ((), ("--dry-run",)):
            res = self.run_script(*args)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("CCCC", res.stdout)
            self.assertNotIn("AAAA", res.stdout)
            self.assertNotIn("BBBB", res.stdout)
            self.assertIn("total", res.stdout.lower())
        self.assertEqual([c for c in self.calls() if "delete" in c], [])
        self.assertEqual([e["kind"] for e in self.entries()], ["dry-run", "dry-run"])

    def test_a_vanished_runtime_stops_the_run(self):
        a, b, c = self.three_runtimes()
        d = runtime("DDDD", "27.9")
        self.set_runtimes(a, b, c, d, drops={"CCCC": ["DDDD"]},
                          devices={a["runtimeIdentifier"]: [{"udid": "u1"}], d["runtimeIdentifier"]: [{"udid": "u2"}]})
        self.mk(".gradle", "caches", "8.7")
        self.mk("Library", "Caches", "org.swift.swiftpm")
        res = self.run_script("--run")
        self.assertNotEqual(res.returncode, 0)
        last = self.entries()[-1]
        self.assertEqual(last["kind"], "run")
        self.assertTrue(any("DDDD" in e for e in last["errors"]), last)
        self.assertTrue(os.path.isdir(os.path.join(self.home, ".gradle", "caches", "8.7")))
        self.assertTrue(os.path.isdir(os.path.join(self.home, "Library", "Caches", "org.swift.swiftpm")))
        self.assertEqual([c for c in self.calls() if c.startswith("brew")], [])
        self.assertNotIn("xcrun simctl delete unavailable", self.calls())

    def test_a_vanish_between_two_deletes_stops_the_run(self):
        a, c1, c2, d = runtime("AAAA", "17.5"), runtime("C1", "26.1"), runtime("C2", "26.0"), runtime("DDDD", "27.9")
        self.set_runtimes(a, c1, c2, d, devices={a["runtimeIdentifier"]: [{"u": 1}], d["runtimeIdentifier"]: [{"u": 2}]})
        real = os.path.join(self.bin, "xcrun")
        os.rename(real, real + ".real")
        with open(real, "w") as fh:   # DDDD goes at the second list after the first delete (between the deletes)
            fh.write("#!%s\n" % sys.executable + """import json, os, subprocess, sys
d = os.environ["FAKE_DIR"]
a = sys.argv[1:]
n = os.path.join(d, "since")
if a[:3] == ["simctl", "runtime", "delete"] and a[3] == "C1":
    open(n, "w").write("0")
elif a[:3] == ["simctl", "runtime", "list"] and os.path.exists(n):
    k = int(open(n).read()) + 1
    open(n, "w").write(str(k))
    if k == 2:
        p = os.path.join(d, "runtimes.json")
        rts = json.load(open(p))
        rts.pop("DDDD", None)
        json.dump(rts, open(p, "w"))
sys.exit(subprocess.call([sys.argv[0] + ".real"] + a))
""")
        os.chmod(real, 0o755)
        self.mk("Library", "Caches", "org.swift.swiftpm")
        res = self.run_script("--run")
        self.assertNotEqual(res.returncode, 0)
        last = self.entries()[-1]
        self.assertTrue(any("DDDD" in e for e in last["errors"]), last)
        self.assertTrue(os.path.isdir(os.path.join(self.home, "Library", "Caches", "org.swift.swiftpm")))
        self.assertNotIn("xcrun simctl delete unavailable", self.calls())

    def test_xcode_running_skips_the_runtime_part_only(self):
        self.three_runtimes()
        self.running("Xcode")
        self.mk("Library", "Caches", "org.swift.swiftpm")
        res = self.run_script("--run")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual([c for c in self.calls() if "delete" in c], [])
        last = self.entries()[-1]
        self.assertTrue(any(s["part"] == "simulator" and "Xcode" in s["reason"] for s in last["skipped"]), last)
        self.assertFalse(os.path.exists(os.path.join(self.home, "Library", "Caches", "org.swift.swiftpm")))


class TestGradleAndOthers(DiskCase):
    def gradle_tree(self):
        for name in ("8.7", "build-cache-1", "modules-2", "jars-9"):
            self.mk(".gradle", "caches", name)

    def test_a_running_build_skips_gradle_with_a_reason(self):
        self.gradle_tree()
        self.running("GradleWrapperMain")
        res = self.run_script("--run")
        self.assertEqual(res.returncode, 0, res.stderr)
        for name in ("8.7", "build-cache-1"):
            self.assertTrue(os.path.isdir(os.path.join(self.home, ".gradle", "caches", name)))
        last = self.entries()[-1]
        self.assertTrue(any(s["part"] == "gradle" and s["reason"] for s in last["skipped"]), last)
        self.assertEqual([c for c in self.calls() if c.startswith("pkill")], [])

    def test_no_build_deletes_version_dirs_and_build_cache_only(self):
        self.gradle_tree()
        res = self.run_script("--run")
        self.assertEqual(res.returncode, 0, res.stderr)
        caches = os.path.join(self.home, ".gradle", "caches")
        self.assertEqual(sorted(os.listdir(caches)), ["jars-9", "modules-2"])
        self.assertEqual([c for c in self.calls() if c.startswith("pkill")], [])   # a daemon is never killed

    def pgrep_script(self, body):
        p = os.path.join(self.bin, "pgrep")
        with open(p, "w") as fh:
            fh.write('#!/bin/sh\necho "pgrep $*" >> "$FAKE_DIR/calls.log"\n' + body)
        os.chmod(p, 0o755)

    def kept(self, name="8.7"):
        return os.path.isdir(os.path.join(self.home, ".gradle", "caches", name))

    def assert_gradle_skipped(self):
        self.assertTrue(self.kept() and self.kept("build-cache-1"))
        last = self.entries()[-1]
        self.assertTrue(any(s["part"] == "gradle" and s["reason"] for s in last["skipped"]), last)
        self.assertEqual([c for c in self.calls() if c.startswith("pkill")], [])

    def test_a_daemon_alone_may_be_busy_so_gradle_is_skipped(self):
        self.gradle_tree()
        self.running("GradleDaemon")   # an IDE-driven build: a daemon, no client
        self.assertEqual(self.run_script("--run").returncode, 0)
        self.assert_gradle_skipped()

    def test_an_ide_running_skips_gradle(self):
        self.gradle_tree()
        self.running("Android Studio")
        self.run_script("--run")
        self.assert_gradle_skipped()

    def test_a_pgrep_error_counts_as_busy_for_gradle_and_xcode(self):
        self.gradle_tree()
        self.three_runtimes()
        self.pgrep_script("exit 3\n")
        self.run_script("--run")
        self.assert_gradle_skipped()
        last = self.entries()[-1]
        self.assertTrue(any(s["part"] == "simulator" for s in last["skipped"]), last)
        self.assertEqual([c for c in self.calls() if "delete" in c], [])

    def test_a_daemon_that_appears_before_the_delete_stops_it(self):
        self.gradle_tree()
        self.pgrep_script('''case "$*" in *GradleDaemon*)
  if [ -f "$FAKE_DIR/seen" ]; then exit 0; fi
  touch "$FAKE_DIR/seen"; exit 1;; esac
exit 1
''')
        self.run_script("--run")
        self.assert_gradle_skipped()

    def test_swiftpm_and_brew(self):
        self.mk("Library", "Caches", "org.swift.swiftpm")
        other = self.mk("Library", "Caches", "com.other.app")
        res = self.run_script("--run")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.home, "Library", "Caches", "org.swift.swiftpm")))
        self.assertTrue(os.path.isdir(other))
        self.assertIn("brew cleanup -s", self.calls())

    def test_dry_run_deletes_nothing_and_runs_no_brew_cleanup(self):
        self.gradle_tree()
        self.mk("Library", "Caches", "org.swift.swiftpm")
        res = self.run_script("--dry-run")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("8.7", res.stdout)
        self.assertIn("swiftpm", res.stdout)
        self.assertTrue(os.path.isdir(os.path.join(self.home, ".gradle", "caches", "8.7")))
        self.assertIn("brew cleanup -s -n", self.calls())
        self.assertNotIn("brew cleanup -s", self.calls())

    def test_no_brew_is_skipped_with_a_reason(self):
        os.remove(os.path.join(self.bin, "brew"))
        res = self.run_script("--run")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(any(s["part"] == "brew" for s in self.entries()[-1]["skipped"]))

    def test_other_os_prints_one_line_and_exits_0(self):
        res = self.run_script("--run", extra={"AGENT_DISK_CLEAN_OS": "Linux"})
        self.assertEqual(res.returncode, 0)
        self.assertEqual(len(res.stdout.strip().splitlines()), 1)
        self.assertEqual(self.calls(), [])


class TestNeverPaths(DiskCase):
    def refused(self, target):
        link = os.path.join(self.home, ".gradle", "caches", "8.7")
        os.makedirs(os.path.dirname(link), exist_ok=True)
        os.symlink(target, link)
        res = self.run_script("--run")
        self.assertTrue(os.path.exists(os.path.join(target, "keep")), "never path was deleted")
        last = self.entries()[-1]
        self.assertTrue(any("refus" in e for e in last["errors"]), last)
        self.assertEqual(res.returncode, 1)

    def test_symlink_into_flutter_cache_is_refused(self):
        target = self.mk(".cache", "cf-build-flutter")
        open(os.path.join(target, "keep"), "w").close()
        self.refused(target)

    def test_symlink_into_dot_claude_is_refused(self):
        target = os.path.join(self.home, ".claude", "projects")
        os.makedirs(target)
        open(os.path.join(target, "keep"), "w").close()
        self.refused(target)

    def test_a_symlinked_never_path_protects_its_target(self):
        sys.path.insert(0, os.path.join(ROOT, "bin"))
        import agent_disk_clean as dc
        real = os.path.join(self.base, "elsewhere", "flutter")
        os.makedirs(os.path.join(real, "bin"))
        os.makedirs(os.path.join(self.home, "development"))
        os.symlink(real, os.path.join(self.home, "development", "flutter"))
        self.assertTrue(dc.denied(os.path.join(real, "bin"), self.home))
        self.assertTrue(dc.denied(os.path.join(self.home, "development", "flutter", "bin"), self.home))

    def test_deny_check_covers_every_never_path(self):
        sys.path.insert(0, os.path.join(ROOT, "bin"))
        import agent_disk_clean as dc
        home = self.home
        for rel in (".claude", ".claude/projects/x", "Library/Developer/Xcode/Archives/a.xcarchive",
                    "Library/Application Support/Google/Chrome/Default", ".cache/cf-build-flutter/x",
                    "development/flutter/bin", "work/app/build/out", "Library/Android/sdk/ndk/25.1"):
            self.assertTrue(dc.denied(os.path.join(home, rel), home), rel)
        repo = os.path.join(home, "work", "repo")
        os.makedirs(os.path.join(repo, ".git"))
        os.makedirs(os.path.join(repo, "src"))
        self.assertTrue(dc.denied(os.path.join(repo, "src"), home))
        self.assertTrue(dc.denied(home + "/.cache", home))   # holds a never path
        self.assertFalse(dc.denied(os.path.join(home, ".gradle", "caches", "8.7"), home))
        self.assertFalse(dc.denied(os.path.join(home, "Library", "Caches", "org.swift.swiftpm"), home))


class TestInstall(DiskCase):
    def plist(self):
        return os.path.join(self.home, "Library", "LaunchAgents", "com.autopipeline.disk-clean.plist")

    def test_install_twice_one_plist_weekly_pointing_at_the_stable_copy(self):
        import plistlib
        for _ in range(2):
            res = self.run_script("--install")
            self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(os.listdir(os.path.dirname(self.plist())), ["com.autopipeline.disk-clean.plist"])
        with open(self.plist(), "rb") as fh:
            data = plistlib.load(fh)
        self.assertEqual(data["StartCalendarInterval"], {"Weekday": 0, "Hour": 3, "Minute": 0})
        stable = data["ProgramArguments"][0]
        self.assertTrue(stable.startswith(os.path.join(self.home, ".local", "bin")), stable)
        self.assertTrue(os.access(stable, os.X_OK))
        self.assertIn("--run", data["ProgramArguments"])
        self.assertTrue(os.path.exists(os.path.join(self.home, ".local", "bin", "agent_disk_clean.py")))
        self.assertTrue([c for c in self.calls() if c.startswith("launchctl bootstrap")])
        self.assertIn("installed", self.run_script("--status").stdout)

    def test_uninstall_removes_the_plist_and_the_copy(self):
        self.run_script("--install")
        res = self.run_script("--uninstall")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertFalse(os.path.exists(self.plist()))
        self.assertFalse(os.path.exists(os.path.join(self.home, ".local", "bin", "agent-disk-clean.sh")))
        self.assertTrue([c for c in self.calls() if c.startswith("launchctl bootout")])
        self.assertIn("not installed", self.run_script("--status").stdout)

    def test_status_prints_the_last_run_line(self):
        self.assertIn("disk clean: never run", self.run_script("--status").stdout)
        self.three_runtimes()
        self.run_script("--run")
        self.assertRegex(self.run_script("--status").stdout, r"disk clean: \d{4}-\d\d-\d\d freed [\d.]+ GB")


from test_agent_ceo import CeoCase   # noqa: E402


class TestCeoBoardLine(CeoCase):
    def test_board_line(self):
        log = os.path.join(self.repo.base, "disk.jsonl")
        env = {"AGENT_DISK_CLEAN_LOG": log}
        self.assertIn("disk clean: never run", self.ceo("board", env=env).stdout)
        with open(log, "w") as fh:
            fh.write(json.dumps({"time": "2026-12-14 03:00", "kind": "run", "freed_gb": 12.34, "errors": []}) + "\n")
            fh.write(json.dumps({"time": "2026-12-15 04:00", "kind": "dry-run", "freed_gb": 0, "errors": []}) + "\n")
        self.assertIn("disk clean: 2026-12-14 freed 12.3 GB", self.ceo("board", env=env).stdout)
        before = self.digest(self.repo.base)
        self.ceo("board", env=env)
        self.assertEqual(before, self.digest(self.repo.base))   # read only
        with open(log, "a") as fh:
            fh.write(json.dumps({"time": "2026-12-16 03:00", "kind": "run", "freed_gb": 1.0,
                                 "errors": ["runtime vanished: DDDD"]}) + "\n")
        self.assertIn("disk clean: 2026-12-16 failed: runtime vanished: DDDD", self.ceo("board", env=env).stdout)
        data = json.loads(self.ceo("board", "--json", env=env).stdout)
        self.assertTrue(data["disk_clean"].startswith("disk clean: 2026-12-16 failed"))


if __name__ == "__main__":
    unittest.main()
