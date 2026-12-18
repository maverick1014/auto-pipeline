"""Tests of the store release history (requirement store-release-history, examples 1-12).

Nothing here opens a browser or a store. Every value is invented.
"""

import difflib
import glob
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
HIST = os.path.join(ROOT, "bin", "store-release-history.py")
PLAY = os.path.join(ROOT, "bin", "store-play-release.sh")
IOS = os.path.join(ROOT, "bin", "store-ios-upload.sh")
REL = "notes/history.md"
D = "2026-12-09"
DD = "9 Dec"
SHA_A = "abcdef1234567890abcdef1234567890abcdef12"
SHA_I = "99887766aabbccdd99887766aabbccdd99887766"


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


class H(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="hist-test-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.conf = os.path.join(self.dir, "agent_repo.conf")
        self.file = os.path.join(self.dir, REL)

    def write_conf(self, history=True, extra=""):
        with open(self.conf, "w") as fh:
            fh.write("version=1\n")
            if history:
                fh.write("store_release_history = %s\n" % REL)
            fh.write(extra)

    def env(self, extra=None):
        e = {k: v for k, v in os.environ.items() if not k.startswith(("PLAY_", "IOS_", "STORE_"))}
        e["STORE_CONF"] = self.conf
        e.update(extra or {})
        return e

    def run_hist(self, *args):
        return subprocess.run([sys.executable, HIST] + list(args), cwd=self.dir, env=self.env(),
                              capture_output=True, text=True, timeout=60)

    def rec(self, *args):
        return self.run_hist("record", "--date", D, *args)

    def sha(self, v, b, text, name="BUILD_SHA.txt"):
        d = os.path.join(self.dir, "crash-symbols", "%s+%s" % (v, b))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name), "w") as fh:
            fh.write(text + "\n")

    def text(self):
        with open(self.file) as fh:
            return fh.read()

    def row(self, prefix):
        for l in self.text().splitlines():
            if l.startswith(prefix):
                return l
        self.fail("no row %r in\n%s" % (prefix, self.text()))

    def upload_play(self, extra=()):
        r = self.rec("--store", "play", "--event", "upload", "--track", "internal", "--version", "1.2.0",
                     "--build", "7", *extra)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r


class Ex1Unset(H):
    def test_skipped_line_no_file(self):
        self.write_conf(history=False)
        r = self.rec("--store", "play", "--event", "upload", "--version", "1.2.0", "--build", "7")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("RELEASE HISTORY: skipped: store_release_history is not set in " + self.conf, r.stdout)
        self.assertFalse(os.path.exists(self.file))

    def test_gate_and_never_skip_too(self):
        self.write_conf(history=False)
        for a in (["gate", "--platform", "both", "--latest", "1", "--min", "1", "--force", "false", "--why", "w"],
                  ["never", "--version", "1", "--build", "1", "--why", "w"]):
            r = self.run_hist(*a)
            self.assertEqual(r.returncode, 0)
            self.assertIn("RELEASE HISTORY: skipped:", r.stdout)


class Ex2NewFile(H):
    def test_template_and_top_row(self):
        self.write_conf()
        self.sha("1.2.0", "7", SHA_A)
        r = self.upload_play(["--changed", "X", "--built", "2026-12-08"])
        self.assertIn("RELEASE HISTORY: " + REL, r.stdout)
        self.assertIn("commit it with this step's push", r.stdout)
        t = self.text()
        for h in ("# Release history", "## Now (9 Dec 2026)", "| | Android (Google Play) | iOS (App Store) |",
                  "Live in the store", "## Releases",
                  "| Version (build) | Build commit | Built | Google Play | App Store | What changed |",
                  "### Builds that never reached a store", "| Build | Commit | Why |", "## Version gate changes",
                  "| Date | Platform | Latest | Min | Force | Why |", "not recorded"):
            self.assertIn(h, t)
        self.assertIn("| **1.2.0 (7)** | `abcdef12` | 2026-12-08 | Uploaded to internal %s | not yet | X |" % DD,
                      t)

    def test_default_date_is_today(self):
        self.write_conf()
        r = self.run_hist("record", "--store", "play", "--event", "upload", "--version", "1.2.0", "--build", "7")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(self.text(), r"## Now \(\d{1,2} [A-Z][a-z]{2} \d{4}\)")

    def test_no_company_value_in_template(self):
        self.write_conf()
        self.upload_play()
        low = self.text().lower()
        for w in ("nia" "gawan", "pos-app", "sdn bhd", "http"):
            self.assertNotIn(w, low)


class Ex3NoFiles(H):
    def test_not_recorded(self):
        self.write_conf()
        self.upload_play()
        c = cells(self.row("| **1.2.0 (7)**"))
        self.assertEqual(c[1], "not recorded")
        self.assertEqual(c[5], "not recorded")


class Ex4Publish(H):
    def test_only_play_cell_and_now(self):
        self.write_conf()
        self.upload_play(["--changed", "X", "--built", "2026-12-08"])
        before = self.row("| **1.2.0 (7)**").split("|")
        r = self.run_hist("record", "--date", "2026-12-10", "--store", "play", "--event", "publish",
                          "--version", "1.2.0", "--build", "7")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        after = self.row("| **1.2.0 (7)**").split("|")
        diff = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
        self.assertEqual(len(before), len(after))
        self.assertEqual(diff, [4])
        self.assertIn("Published 10 Dec", after[4])
        self.assertIn("## Now (10 Dec 2026)", self.text())
        live = self.row("| Live in the store")
        self.assertIn("**1.2.0 (7)**, published 10 Dec", live.split("|")[2])
        self.assertNotIn("1.2.0", live.split("|")[3])


class Ex5IosRelease(H):
    def test_note_and_now(self):
        self.write_conf()
        self.upload_play()
        r = self.rec("--store", "ios", "--event", "release", "--version", "1.2.0", "--build", "7",
                     "--note", "manual release")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(cells(self.row("| **1.2.0 (7)**"))[4], "Released %s (manual release)" % DD)
        self.assertIn("**1.2.0 (7)**, released " + DD, self.row("| Live in the store").split("|")[3])

    def test_ios_upload_is_delivered(self):
        self.write_conf()
        self.rec("--store", "ios", "--event", "upload", "--version", "1.2.0", "--build", "7")
        self.assertIn("Delivered " + DD, self.row("| **1.2.0 (7)**"))


class Ex6BothShas(H):
    def test_commit_cell_names_both(self):
        self.write_conf()
        self.sha("1.2.0", "7", SHA_A)
        self.sha("1.2.0", "7", SHA_I, "BUILD_SHA-ios.txt")
        self.upload_play()
        self.assertIn("`abcdef12` (Android), `99887766` (iOS)", self.row("| **1.2.0 (7)**"))

    def test_same_sha_is_one(self):
        self.write_conf()
        self.sha("1.2.0", "7", SHA_A)
        self.sha("1.2.0", "7", SHA_A, "BUILD_SHA-ios.txt")
        self.upload_play()
        self.assertNotIn("(iOS)", self.row("| **1.2.0 (7)**"))


class Ex7Withdraw(H):
    def test_withdraw(self):
        self.write_conf()
        self.upload_play()
        self.rec("--store", "ios", "--event", "withdraw", "--version", "1.2.0", "--build", "7")
        self.assertIn("**Never shipped.** Withdrawn from review " + DD, self.row("| **1.2.0 (7)**"))


class Ex8Gate(H):
    def test_gate_row_and_now_row(self):
        self.write_conf()
        self.upload_play()
        t = self.text().replace("| Live in the store |",
                                "| Version gate latest / min / force | - | - |\n| Live in the store |")
        with open(self.file, "w") as fh:
            fh.write(t)
        r = self.run_hist("gate", "--date", D, "--platform", "both", "--latest", "1.2.0", "--min", "1.1.0",
                          "--force", "false", "--why", "W")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("| 9 Dec 2026 | both | 1.2.0 | 1.1.0 | false | W |", self.text())
        self.assertEqual(cells(self.row("| Version gate latest"))[1:], ["1.2.0 / 1.1.0 / false"] * 2)

    def test_no_now_row_untouched(self):
        self.write_conf()
        self.upload_play()
        before = self.text()
        self.run_hist("gate", "--date", D, "--platform", "android", "--latest", "1.2.0", "--min", "1.1.0",
                      "--force", "true", "--why", "W")
        d = [l for l in difflib.unified_diff(before.splitlines(), self.text().splitlines(), lineterm="")
             if l.startswith(("+", "-")) and not l.startswith(("+++", "---"))]
        self.assertTrue(any("| android | 1.2.0 | 1.1.0 | true | W |" in l for l in d), d)
        self.assertFalse(any("Live in the store" in l for l in d), d)


class Ex9Never(H):
    def test_never_row(self):
        self.write_conf()
        self.sha("1.2.0", "6", SHA_A)
        r = self.run_hist("never", "--version", "1.2.0", "--build", "6", "--why", "held")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("| 1.2.0 (6) | `abcdef12` | held |", self.text())


FIXTURE = """# Release log

Made by hand.

## Now (1 Jan 2026)

| | Android (Google Play) | iOS (App Store) |
|---|---|---|
| Live in the store | **1.0.2 (13 / 12)**, published 1 Jan | **1.0.2 (12)**, released 1 Jan |
| Extra row | keep | keep |
| Gate latest / min / force | 1.0.1 / 1.0.0 / false | 1.0.1 / 1.0.0 / false |

## Releases

| Version (build) | Build commit | Built | Google Play | App Store | What changed |
|---|---|---|---|---|---|
| **1.0.2 (13 / 12)** | `11112222` | 2025-12-30 | Published 1 Jan | Released 1 Jan | Fixes |
| **1.0.1 (11)** | `33334444` | 2025-12-01 | Published 2 Dec | Released 2 Dec | Older |

### Builds that never reached a store

| Build | Commit | Why |
|---|---|---|
| 1.0.0 (9) | `55556666` | test |

## `app_gate` changes

| Date | Platform | Latest | Min | Force | Why |
|---|---|---|---|---|---|
| 2 Dec 2025 | Android + iOS | 1.0.1 | 1.0.0 | false | first |
"""


class Ex10Fixture(H):
    def test_diff_only_touched(self):
        self.write_conf()
        os.makedirs(os.path.dirname(self.file))
        with open(self.file, "w") as fh:
            fh.write(FIXTURE)
        r = self.rec("--store", "play", "--event", "upload", "--track", "internal", "--version", "1.1.0",
                     "--build", "20", "--changed", "New")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.rec("--store", "ios", "--event", "release", "--version", "1.0.2", "--build", "13 / 12")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.run_hist("gate", "--date", D, "--platform", "android", "--latest", "1.1.0", "--min", "1.0.2",
                          "--force", "false", "--why", "Z")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        new = self.text().splitlines()
        d = [l for l in difflib.unified_diff(FIXTURE.splitlines(), new, lineterm="", n=0)
             if l[:1] in "+-" and not l.startswith(("+++", "---"))]
        removed = [l for l in d if l.startswith("-")]
        added = [l for l in d if l.startswith("+")]
        # removed: Now heading, Now live row, Now gate row, the 1.0.2 row
        self.assertEqual(len(removed), 4, d)
        # added: the same four rewritten, the 1.1.0 row, the gate row
        self.assertEqual(len(added), 6, d)
        self.assertIn("## `app_gate` changes", new)
        self.assertIn("| Extra row | keep | keep |", new)
        self.assertTrue(any(l.startswith(
            "| **1.0.2 (13 / 12)** | `11112222` | 2025-12-30 | Published 1 Jan | Released 9 Dec |") for l in new))
        self.assertTrue(any("| android | 1.1.0 | 1.0.2 | false | Z |" in l for l in new))
        gate = [l for l in new if l.startswith("| Gate latest")][0]
        self.assertEqual(cells(gate)[1:], ["1.1.0 / 1.0.2 / false", "1.0.1 / 1.0.0 / false"])


class FixBarsInValues(H):
    def test_bar_and_newline_keep_the_row(self):
        self.write_conf()
        self.upload_play(["--changed", "Fix A | Fix B\nmore"])
        row = self.row("| **1.2.0 (7)**")
        self.assertEqual(len(re.split(r"(?<!\\)\|", row)), 8)
        self.assertIn("Fix A \\| Fix B more", row)
        r = self.rec("--store", "play", "--event", "publish", "--version", "1.2.0", "--build", "7",
                     "--note", "a|b")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        row = self.row("| **1.2.0 (7)**")
        self.assertEqual(len(re.split(r"(?<!\\)\|", row)), 8)
        self.assertIn("Fix A \\| Fix B more", row)
        self.assertIn("(a\\|b)", row)


class Ex10bBadInput(H):
    def one_line(self, r):
        self.assertEqual(len([l for l in (r.stdout + r.stderr).splitlines() if l.strip()]), 1,
                         r.stdout + r.stderr)

    def test_bad_args_write_nothing_one_line(self):
        self.write_conf()
        r = self.rec("--store", "web", "--event", "upload", "--version", "1", "--build", "1")
        self.assertNotEqual(r.returncode, 0)
        self.one_line(r)
        self.assertFalse(os.path.exists(self.file))

    def test_unparsable_header_stops_before_write(self):
        self.write_conf()
        os.makedirs(os.path.dirname(self.file))
        bad = ("## Releases\n\n| Version (build) | Build commit | Built | Google Play | App Store | What changed |\n"
               "no separator\n")
        with open(self.file, "w") as fh:
            fh.write(bad)
        r = self.rec("--store", "play", "--event", "upload", "--version", "1", "--build", "1")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.text(), bad)
        self.one_line(r)

    def test_bad_date(self):
        self.write_conf()
        r = self.run_hist("record", "--date", "9-12-2026", "--store", "play", "--event", "upload",
                          "--version", "1", "--build", "1")
        self.assertNotEqual(r.returncode, 0)


class Ex11Scripts(H):
    PLAY_FACTS = ("store_android_package = com.example.app\nstore_play_dev_id = 111\nstore_play_app_id = 222\n"
                  "store_play_account = dev@example.test\n")
    IOS_FACTS = "store_ios_bundle = com.example.app\nstore_ios_apple_id = 333\nstore_ios_team = TEAMX\n"

    def run_sh(self, args, extra=None):
        return subprocess.run(["/bin/bash"] + args, cwd=self.dir, env=self.env(extra), capture_output=True,
                              text=True, timeout=60)

    def ipa(self, plist=True):
        d = os.path.join(self.dir, "build", "ios", "ipa")
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, "a.ipa")
        if plist:
            with zipfile.ZipFile(p, "w") as z:
                z.writestr("Payload/App.app/Info.plist", plistlib.dumps(
                    {"CFBundleIdentifier": "com.example.app", "CFBundleShortVersionString": "2.3.4",
                     "CFBundleVersion": "56"}))
        else:
            with open(p, "w") as fh:
                fh.write("x")

    def hist_lines(self, r):
        return [l for l in r.stdout.splitlines() if l.startswith("RELEASE HISTORY:")]

    def test_play_set(self):
        self.write_conf(extra=self.PLAY_FACTS)
        r = self.run_sh([PLAY, "--dry-run", "x.aab", "beta"])
        self.assertEqual(r.returncode, 0, r.stderr)
        ls = self.hist_lines(r)
        self.assertEqual(len(ls), 1, r.stdout)
        self.assertIn("store-release-history.py", ls[0])
        self.assertIn("record --store play --event upload --track beta --version <v> --build <b>", ls[0])
        self.assertTrue(r.stdout.rstrip().endswith(ls[0].rstrip()))

    def test_play_release_name_fills(self):
        self.write_conf(extra=self.PLAY_FACTS)
        r = self.run_sh([PLAY, "--dry-run", "x.aab"], {"PLAY_RELEASE_NAME": "7 (1.2.0)"})
        self.assertIn("--version 1.2.0 --build 7", self.hist_lines(r)[0])

    def test_play_unset(self):
        self.write_conf(history=False, extra=self.PLAY_FACTS)
        r = self.run_sh([PLAY, "--dry-run", "x.aab"])
        self.assertEqual(self.hist_lines(r),
                         ["RELEASE HISTORY: skipped: store_release_history is not set in " + self.conf])

    def test_ios_set_reads_ipa(self):
        self.write_conf(extra=self.IOS_FACTS)
        self.ipa()
        r = self.run_sh([IOS, "--dry-run"])
        self.assertEqual(r.returncode, 0, r.stderr)
        ls = self.hist_lines(r)
        self.assertEqual(len(ls), 1, r.stdout)
        self.assertIn("record --store ios --event upload --version 2.3.4 --build 56", ls[0])

    def test_ios_unreadable_ipa_placeholders(self):
        self.write_conf(extra=self.IOS_FACTS)
        self.ipa(plist=False)
        r = self.run_sh([IOS, "--dry-run"])
        self.assertIn("--version <v> --build <b>", self.hist_lines(r)[0])

    def test_ios_unset(self):
        self.write_conf(history=False, extra=self.IOS_FACTS)
        self.ipa()
        r = self.run_sh([IOS, "--dry-run"])
        self.assertEqual(self.hist_lines(r),
                         ["RELEASE HISTORY: skipped: store_release_history is not set in " + self.conf])

    def test_failed_run_prints_none(self):
        self.write_conf(extra=self.IOS_FACTS)
        r = self.run_sh([IOS, "--dry-run"])
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.hist_lines(r), [])


class Ex12Docs(unittest.TestCase):
    def read(self, *p):
        with open(os.path.join(ROOT, *p)) as fh:
            return fh.read()

    def test_skills(self):
        for n in ("release-playstore", "release-appstore"):
            t = self.read("skills", n, "SKILL.md")
            self.assertIn("## Release history", t)
            self.assertIn("store_release_history", t)
            self.assertIn("store-release-history.py", t)
            for w in ("record", "gate", "never", "not recorded"):
                self.assertIn(w, t)

    def test_rules(self):
        self.assertIn("store_release_history", self.read("rules", "setup.md"))
        self.assertIn("bin/store-release-history.py", self.read("rules", "map.md"))

    def test_script_is_covered_by_the_no_company_glob(self):
        names = [os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "bin", "store-*"))]
        self.assertIn("store-release-history.py", names)
        with open(HIST) as fh:
            low = fh.read().lower()
        for w in ("nia" "gawan", "pos-app", "sdn bhd"):
            self.assertNotIn(w, low)
        self.assertIsNone(re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", low))


if __name__ == "__main__":
    unittest.main()
