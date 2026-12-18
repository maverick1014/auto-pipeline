"""Tests of the store release skills and scripts (requirement store-release-skill, examples 1-7).

Nothing here opens a browser or a store: the scripts run only with --dry-run or stop before any tool.
One class per example. Older contracts: git log -p of this file.
"""

import glob
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PLAY = os.path.join(ROOT, "bin", "store-play-release.sh")
IOS = os.path.join(ROOT, "bin", "store-ios-upload.sh")
K16 = os.path.join(ROOT, "bin", "store-check-16kb.py")
SKILLS = [os.path.join(ROOT, "skills", n, "SKILL.md") for n in ("release-playstore", "release-appstore")]

PLAY_FACTS = {
    "store_android_package": "com.example.app",
    "store_play_dev_id": "111",
    "store_play_app_id": "222",
    "store_play_account": "dev@example.test",
}
IOS_FACTS = {"store_ios_bundle": "com.example.app", "store_ios_apple_id": "333", "store_ios_team": "TEAMX"}


def shipped_files():
    out = []
    for pat in ("skills/release-*/*", "bin/store-*"):
        out += [p for p in glob.glob(os.path.join(ROOT, pat)) if os.path.isfile(p)]
    return out


class Work(unittest.TestCase):
    """A temp app folder with its own agent_repo.conf (STORE_CONF) and no git."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="store-test-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.conf = os.path.join(self.dir, "agent_repo.conf")

    def write_conf(self, facts, extra=""):
        with open(self.conf, "w") as fh:
            fh.write("version=1\n")
            for k, v in facts.items():
                fh.write("%s = %s\n" % (k, v))
            fh.write(extra)

    def run_script(self, args, env=None):
        e = {k: v for k, v in os.environ.items() if not k.startswith(("PLAY_", "IOS_", "STORE_"))}
        e["STORE_CONF"] = self.conf
        e.update(env or {})
        return subprocess.run(["/bin/bash"] + args, cwd=self.dir, env=e, capture_output=True, text=True, timeout=60)


class Example1NothingPrivate(unittest.TestCase):
    def test_files_exist(self):
        names = [os.path.relpath(p, ROOT) for p in shipped_files()]
        for want in ("bin/store-play-release.sh", "bin/store-ios-upload.sh", "bin/store-check-16kb.py",
                     "skills/release-playstore/SKILL.md", "skills/release-appstore/SKILL.md"):
            self.assertIn(want, names)

    def test_no_email_long_id_or_company_word(self):
        for path in shipped_files():
            with open(path, errors="replace") as fh:
                text = fh.read()
            rel = os.path.relpath(path, ROOT)
            self.assertIsNone(re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text), rel + ": email")
            self.assertIsNone(re.search(r"\d{10,}", text), rel + ": 10-digit id")
            for word in ("nia" "gawan", "pos-app", "sdn bhd"):
                self.assertNotIn(word, text.lower(), rel + ": " + word)


class Example2MissingFact(Work):
    def test_missing_package_stops_with_one_line(self):
        facts = dict(PLAY_FACTS)
        del facts["store_android_package"]
        self.write_conf(facts)
        stub = os.path.join(self.dir, "opened")
        r = self.run_script([PLAY, "--dry-run", "x.aab"], {"STORE_OPEN_CMD": "touch " + stub})
        self.assertEqual(r.returncode, 1)
        lines = [l for l in (r.stdout + r.stderr).splitlines() if l.strip()]
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("store_android_package", lines[0])
        self.assertFalse(os.path.exists(stub))

    def test_missing_package_without_dry_run_too(self):
        facts = dict(PLAY_FACTS)
        del facts["store_android_package"]
        self.write_conf(facts)
        r = self.run_script([PLAY, "x.aab"])
        self.assertEqual(r.returncode, 1)
        self.assertIn("store_android_package", r.stdout + r.stderr)


class Example3PlayUrls(Work):
    def test_dry_run_prints_urls_and_opens_nothing(self):
        self.write_conf(PLAY_FACTS)
        stub = os.path.join(self.dir, "opened")
        opener = os.path.join(self.dir, "opener.sh")
        with open(opener, "w") as fh:
            fh.write("#!/bin/sh\necho \"$1\" >> %s\n" % stub)
        os.chmod(opener, 0o755)
        for track, path in (("internal", "tracks/internal-testing"), ("alpha", "tracks/closed-testing"),
                            ("beta", "tracks/open-testing"), ("production", "tracks/production")):
            r = self.run_script([PLAY, "--dry-run", "x.aab", track], {"PLAY_PUBLISH": "0", "STORE_OPEN_CMD": opener})
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("https://play.google.com/console/developers/111/app/222/%s?authuser=dev@example.test" % path,
                          r.stdout)
        self.assertFalse(os.path.exists(stub))

    def test_default_track_is_internal_and_bad_track_stops(self):
        self.write_conf(PLAY_FACTS)
        r = self.run_script([PLAY, "--dry-run", "x.aab"])
        self.assertIn("tracks/internal-testing", r.stdout)
        r = self.run_script([PLAY, "--dry-run", "x.aab", "nope"])
        self.assertEqual(r.returncode, 1)
        self.assertIn("nope", r.stdout + r.stderr)

    def test_notes_languages_default_and_filter(self):
        self.write_conf(PLAY_FACTS, "store_play_notes_langs = en-US, ms-MY\n")
        notes = os.path.join(self.dir, "n.txt")
        with open(notes, "w") as fh:
            fh.write("<en-US>one</en-US>\n<id-ID>two</id-ID>\n<ms-MY>tri</ms-MY>\n")
        r = self.run_script([PLAY, "--dry-run", "x.aab", "internal", notes])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("en-US", r.stdout)
        self.assertIn("ms-MY", r.stdout)
        self.assertNotIn("id-ID</", r.stdout)


class Example4IosIpa(Work):
    def test_finds_ipa_under_app_dir(self):
        self.write_conf(IOS_FACTS, "store_app_dir = app\n")
        d = os.path.join(self.dir, "app", "build", "ios", "ipa")
        os.makedirs(d)
        with open(os.path.join(d, "thing.ipa"), "w") as fh:
            fh.write("x")
        r = self.run_script([IOS, "--dry-run"], {"IOS_DELIVER": "0"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("build/ios/ipa/thing.ipa", r.stdout)

    def test_default_app_dir_is_dot(self):
        self.write_conf(IOS_FACTS)
        d = os.path.join(self.dir, "build", "ios", "ipa")
        os.makedirs(d)
        with open(os.path.join(d, "a.ipa"), "w") as fh:
            fh.write("x")
        r = self.run_script([IOS, "--dry-run"], {"IOS_DELIVER": "0"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("build/ios/ipa/a.ipa", r.stdout)

    def test_no_ipa_exits_one_with_one_line(self):
        self.write_conf(IOS_FACTS, "store_app_dir = app\n")
        r = self.run_script([IOS, "--dry-run"], {"IOS_DELIVER": "0"})
        self.assertEqual(r.returncode, 1)
        lines = [l for l in (r.stdout + r.stderr).splitlines() if l.strip()]
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("ipa", lines[0].lower())

    def test_missing_fact_names_it(self):
        facts = dict(IOS_FACTS)
        del facts["store_ios_bundle"]
        self.write_conf(facts)
        d = os.path.join(self.dir, "build", "ios", "ipa")
        os.makedirs(d)
        with open(os.path.join(d, "a.ipa"), "w") as fh:
            fh.write("x")
        r = self.run_script([IOS, "--dry-run"], {"IOS_DELIVER": "0"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("store_ios_bundle", r.stdout + r.stderr)


def fake_elf(align, bits64=True):
    """A minimal ELF with one PT_LOAD of the given p_align."""
    if bits64:
        hdr = bytearray(64)
        hdr[0:4] = b"\x7fELF"
        hdr[4] = 2
        struct.pack_into("<Q", hdr, 0x20, 64)
        struct.pack_into("<HH", hdr, 0x36, 56, 1)
        ph = bytearray(56)
        struct.pack_into("<I", ph, 0, 1)
        struct.pack_into("<Q", ph, 48, align)
    else:
        hdr = bytearray(52)
        hdr[0:4] = b"\x7fELF"
        hdr[4] = 1
        struct.pack_into("<I", hdr, 0x1C, 52)
        struct.pack_into("<HH", hdr, 0x2A, 32, 1)
        ph = bytearray(32)
        struct.pack_into("<I", ph, 0, 1)
        struct.pack_into("<I", ph, 28, align)
    return bytes(hdr + ph)


class Example4bPreflight(Work):
    def test_preflight_names_what_is_missing_and_needs_no_facts(self):
        r = self.run_script([IOS, "--preflight"], {"PATH": "/usr/bin:/bin"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("this machine lacks", r.stderr + r.stdout)
        self.assertIn("Flutter SDK", r.stderr + r.stdout)
        self.assertNotIn("missing repo fact", r.stderr + r.stdout)

    def test_skill_has_no_laptop_only_line(self):
        sk = open(os.path.join(ROOT, "skills", "release-appstore", "SKILL.md")).read()
        self.assertNotIn("laptop", sk.lower())
        self.assertIn("--preflight", sk)


class Example5Check16kb(Work):
    def make(self, name, libs):
        path = os.path.join(self.dir, name)
        with zipfile.ZipFile(path, "w") as z:
            for n, data in libs.items():
                z.writestr(n, data)
        return path

    def run_check(self, path):
        return subprocess.run([sys.executable, "-I", K16, path], capture_output=True, text=True, timeout=60)

    def test_aligned_passes(self):
        p = self.make("good.aab", {"base/lib/arm64-v8a/libgood.so": fake_elf(16384),
                                   "base/lib/armeabi-v7a/libold.so": fake_elf(4096, False)})
        r = self.run_check(p)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_unaligned_fails_and_names_file(self):
        p = self.make("bad.aab", {"base/lib/arm64-v8a/libbad.so": fake_elf(4096),
                                  "base/lib/arm64-v8a/libgood.so": fake_elf(16384)})
        r = self.run_check(p)
        self.assertEqual(r.returncode, 1)
        bad_lines = [l for l in r.stdout.splitlines() if l.startswith("BAD")]
        self.assertEqual(len(bad_lines), 1)
        self.assertIn("libbad.so", bad_lines[0])

    def test_missing_file_exits_nonzero(self):
        r = self.run_check(os.path.join(self.dir, "none.aab"))
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("Traceback", r.stderr)


class Example6Bash32(unittest.TestCase):
    def test_syntax_under_bin_bash(self):
        for s in (PLAY, IOS):
            r = subprocess.run(["/bin/bash", "-n", s], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_no_bash4_words(self):
        for s in (PLAY, IOS):
            with open(s) as fh:
                text = fh.read()
            code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
            self.assertNotIn("declare -A", code)
            self.assertNotIn("mapfile", code)
            self.assertNotIn("readarray", code)
            self.assertIsNone(re.search(r"\$\{[A-Za-z_]+(,,|\^\^)", code))


class Example7Skills(unittest.TestCase):
    def read(self, p):
        with open(p) as fh:
            return fh.read()

    def test_frontmatter(self):
        for p in SKILLS:
            m = re.match(r"---\n(.*?)\n---\n", self.read(p), re.S)
            self.assertIsNotNone(m, p)
            self.assertRegex(m.group(1), r"(?m)^name: release-(playstore|appstore)$")
            self.assertRegex(m.group(1), r"(?m)^description: .{20,}")

    def test_gates_and_switches(self):
        play, ios = (self.read(p) for p in SKILLS)
        for text in (play, ios):
            self.assertIn("owner", text.lower())
            self.assertIn("store_demo_check", text)
            self.assertIn("agent_repo.conf", text)
        self.assertIn("PLAY_PUBLISH=0", play)
        self.assertIn("PLAY_RESUME=1", play)
        self.assertIn("Save and publish", play)
        self.assertIn("IOS_DELIVER=0", ios)
        self.assertIn("2.3.10", ios)
        self.assertIn("submit for review", ios.lower())
        self.assertIn("store_export_compliance", ios)

    def test_every_fact_named_in_the_skills(self):
        text = self.read(SKILLS[0]) + self.read(SKILLS[1])
        for f in ("store_app_dir", "store_build_args", "store_android_package", "store_play_dev_id", "store_play_app_id",
                  "store_play_account", "store_play_notes_langs", "store_ios_bundle", "store_ios_apple_id",
                  "store_ios_team", "store_ios_notes_langs", "store_keystore_where", "store_symbols_dir"):
            self.assertIn(f, text)

    def test_map_and_setup_lines(self):
        m = self.read(os.path.join(ROOT, "rules", "map.md"))
        s = self.read(os.path.join(ROOT, "rules", "setup.md"))
        for w in ("release-playstore", "release-appstore", "bin/store-play-release.sh", "bin/store-ios-upload.sh",
                  "bin/store-check-16kb.py"):
            self.assertIn(w, m)
        self.assertIn("store_play_dev_id", s)


class FakeOrca(Work):
    """A PATH with an orca that always fails, and a stub opener that records every call."""

    def setUp(self):
        super().setUp()
        self.bin = os.path.join(self.dir, "fakebin")
        os.makedirs(self.bin)
        orca = os.path.join(self.bin, "orca")
        with open(orca, "w") as fh:
            fh.write("#!/bin/sh\nexit 1\n")
        os.chmod(orca, 0o755)
        self.stub = os.path.join(self.dir, "opened")
        self.opener = os.path.join(self.dir, "opener.sh")
        with open(self.opener, "w") as fh:
            fh.write("#!/bin/sh\necho \"$1\" >> %s\n" % self.stub)
        os.chmod(self.opener, 0o755)
        self.aab = os.path.join(self.dir, "x.aab")
        with open(self.aab, "w") as fh:
            fh.write("x")

    def play(self, args, env=None):
        e = {"PATH": self.bin + os.pathsep + os.environ["PATH"], "STORE_OPEN_CMD": self.opener}
        e.update(env or {})
        return self.run_script([PLAY] + args, e)


class FixB1OwnerGuard(FakeOrca):
    def test_alpha_beta_production_refused_without_owner_word(self):
        self.write_conf(PLAY_FACTS)
        for track in ("alpha", "beta", "production"):
            r = self.play([self.aab, track])
            self.assertEqual(r.returncode, 1, track)
            self.assertIn("PLAY_OWNER_OK", r.stdout + r.stderr, track)
        self.assertFalse(os.path.exists(self.stub))

    def test_internal_is_not_refused_by_the_guard(self):
        self.write_conf(PLAY_FACTS)
        r = self.play([self.aab, "internal"])
        self.assertNotIn("PLAY_OWNER_OK", r.stdout + r.stderr)
        self.assertIn("Orca", r.stdout + r.stderr)   # it got as far as the orca preflight
        self.assertFalse(os.path.exists(self.stub))

    def test_owner_word_lets_the_guard_pass(self):
        self.write_conf(PLAY_FACTS)
        for track in ("alpha", "beta", "production"):
            r = self.play([self.aab, track], {"PLAY_OWNER_OK": "1"})
            self.assertNotIn("PLAY_OWNER_OK", r.stdout + r.stderr, track)

    def test_staging_is_refused_too_without_owner_word(self):
        # PLAY_PUBLISH=0 still uploads a new bundle and burns the build number
        self.write_conf(PLAY_FACTS)
        for track in ("alpha", "beta", "production"):
            r = self.play([self.aab, track], {"PLAY_PUBLISH": "0"})
            self.assertEqual(r.returncode, 1, track)
            self.assertIn("PLAY_OWNER_OK", r.stdout + r.stderr, track)
        self.assertFalse(os.path.exists(self.stub))

    def test_staging_with_owner_word_passes_the_guard(self):
        self.write_conf(PLAY_FACTS)
        for track in ("alpha", "beta", "production"):
            r = self.play([self.aab, track], {"PLAY_PUBLISH": "0", "PLAY_OWNER_OK": "1"})
            self.assertNotIn("PLAY_OWNER_OK", r.stdout + r.stderr, track)

    def test_internal_staging_is_not_refused(self):
        self.write_conf(PLAY_FACTS)
        r = self.play([self.aab, "internal"], {"PLAY_PUBLISH": "0"})
        self.assertNotIn("PLAY_OWNER_OK", r.stdout + r.stderr)

    def test_dry_run_production_still_passes(self):
        self.write_conf(PLAY_FACTS)
        r = self.play(["--dry-run", self.aab, "production"], {"PLAY_PUBLISH": "0"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(self.stub))


class FixS3PlayArguments(FakeOrca):
    def test_unknown_flag_refused(self):
        self.write_conf(PLAY_FACTS)
        r = self.play(["--dry-runn", self.aab])
        self.assertEqual(r.returncode, 1)
        self.assertIn("--dry-runn", r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.stub))

    def test_missing_notes_file_refused_before_anything_opens(self):
        self.write_conf(PLAY_FACTS)
        r = self.play([self.aab, "internal", os.path.join(self.dir, "none.txt")])
        self.assertEqual(r.returncode, 1)
        self.assertIn("none.txt", r.stdout + r.stderr)
        self.assertNotIn("Orca", r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.stub))

    def test_notes_with_no_listing_language_refused(self):
        self.write_conf(PLAY_FACTS)
        notes = os.path.join(self.dir, "n.txt")
        with open(notes, "w") as fh:
            fh.write("<id-ID>x</id-ID>\n")
        for extra in ([], ["--dry-run"]):
            r = self.play(extra + [self.aab, "internal", notes])
            self.assertEqual(r.returncode, 1)
            self.assertNotIn("Orca", r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.stub))


class FixS6EmptyFact(Work):
    def test_empty_value_counts_as_missing(self):
        facts = dict(PLAY_FACTS)
        facts["store_play_dev_id"] = ""
        self.write_conf(facts)
        r = self.run_script([PLAY, "--dry-run", "x.aab"])
        self.assertEqual(r.returncode, 1)
        self.assertIn("store_play_dev_id", r.stdout + r.stderr)


def fake_ipa(path, bundle, short, build):
    import plistlib
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Payload/App.app/Info.plist", plistlib.dumps(
            {"CFBundleIdentifier": bundle, "CFBundleShortVersionString": short, "CFBundleVersion": build}))


class FixIos(Work):
    def test_version_and_build_come_from_the_ipa(self):
        self.write_conf(IOS_FACTS)
        d = os.path.join(self.dir, "build", "ios", "ipa")
        os.makedirs(d)
        fake_ipa(os.path.join(d, "a.ipa"), "com.example.app", "4.5.6", "77")
        r = self.run_script([IOS, "--dry-run"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, r"4\.5\.6")
        self.assertRegex(r.stdout, r"build 77")

    def test_other_bundle_id_refused(self):
        self.write_conf(IOS_FACTS)
        d = os.path.join(self.dir, "build", "ios", "ipa")
        os.makedirs(d)
        fake_ipa(os.path.join(d, "a.ipa"), "com.other.app", "1.0.0", "1")
        r = self.run_script([IOS, "--dry-run"])
        self.assertEqual(r.returncode, 1)
        self.assertIn("com.other.app", r.stdout + r.stderr)

    def test_build_dry_run_without_ipa_shows_build_line(self):
        self.write_conf(IOS_FACTS, "store_build_args = --dart-define=A=b\n")
        r = self.run_script([IOS, "--build", "--dry-run"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("flutter build ipa", r.stdout)
        self.assertIn("--dart-define=A=b", r.stdout)


class FixSkillText(unittest.TestCase):
    def read(self, p):
        with open(p) as fh:
            return fh.read()

    def test_play_skill_gates_and_dry_run(self):
        play = self.read(SKILLS[0])
        for w in ("PLAY_OWNER_OK", "--dry-run", "alpha, beta and production", "burns", "Add from library",
                  "last guard", "release name", "500", "licence"):
            self.assertIn(w, play, w)

    def test_ios_skill_lessons(self):
        ios = self.read(SKILLS[1])
        for w in ("Sending analysis", "empty draft", "500", "licence", "--dry-run"):
            self.assertIn(w, ios, w)


TRACK = os.path.join(ROOT, "bin", "store-check-track.py")


def tree_json(lines):
    import json
    return json.dumps({"ok": True, "result": {"snapshot": {"treeText": "\n".join(lines)}}})


MENU = ["  3 link Dashboard", "  4 link Internal testing", "  5 link Closed testing", "  6 link Open testing",
        "  7 link Production"]


class R1TrackHelper(Work):
    def check(self, track, lines):
        path = os.path.join(self.dir, "tree.json")
        with open(path, "w") as fh:
            fh.write(tree_json(lines))
        return subprocess.run([sys.executable, "-I", TRACK, path, track], capture_output=True, text=True, timeout=30)

    def test_matching_heading_passes(self):
        r = self.check("internal", MENU + ["  9 heading Create internal testing release"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for track, head in (("alpha", "Create closed testing release"), ("beta", "Edit open testing release"),
                            ("production", "Create production release")):
            self.assertEqual(self.check(track, MENU + ["  9 heading " + head]).returncode, 0, track)

    def test_other_track_heading_fails_even_with_menu_text(self):
        r = self.check("internal", MENU + ["  9 heading Create production release"])
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len([l for l in (r.stdout + r.stderr).splitlines() if l.strip()]), 1)

    def test_no_heading_and_no_path_fails_closed(self):
        r = self.check("internal", MENU)
        self.assertEqual(r.returncode, 1)

    def test_path_in_address_bar_maps_to_the_track(self):
        bar = "  2 text field Address and search bar https://x.test/console/developers/1/app/2/tracks/internal-testing/releases/3/prepare"
        self.assertEqual(self.check("internal", MENU + [bar]).returncode, 0)
        self.assertEqual(self.check("production", MENU + [bar]).returncode, 1)

    def test_menu_link_path_is_not_the_address_bar(self):
        r = self.check("internal", MENU + ["  8 link https://x.test/app/2/tracks/internal-testing"])
        self.assertEqual(r.returncode, 1)

    def test_heading_beats_path_when_they_differ(self):
        bar = "  2 text field Address and search bar https://x.test/app/2/tracks/internal-testing"
        r = self.check("internal", MENU + [bar, "  9 heading Create production release"])
        self.assertEqual(r.returncode, 1)

    def test_bad_input_fails_closed(self):
        path = os.path.join(self.dir, "t.json")
        with open(path, "w") as fh:
            fh.write("not json")
        r = subprocess.run([sys.executable, "-I", TRACK, path, "internal"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("Traceback", r.stderr)


class R2IosFactsFirst(Work):
    def test_missing_fact_stops_before_build_and_dry_run(self):
        for gone in ("store_ios_bundle", "store_ios_team"):
            facts = dict(IOS_FACTS)
            del facts[gone]
            self.write_conf(facts)
            r = self.run_script([IOS, "--build", "--dry-run"])
            self.assertEqual(r.returncode, 1, gone)
            lines = [l for l in (r.stdout + r.stderr).splitlines() if l.strip()]
            self.assertEqual(len(lines), 1, lines)
            self.assertIn(gone, lines[0])


class R3R4SkillText(unittest.TestCase):
    def read(self, p):
        with open(p) as fh:
            return fh.read()

    def test_ios_wording(self):
        ios = self.read(SKILLS[1])
        for w in ("ContentDelivery", "Stop", "no number was burned", "did not block twice; check it, do not assume"):
            self.assertIn(w, ios, w)

    def test_play_track_check_and_managed_save(self):
        play = self.read(SKILLS[0])
        for w in ("store-check-track.py", "heading", "fails closed", "finish those tracks by hand"):
            self.assertIn(w, play, w)


if __name__ == "__main__":
    unittest.main()
