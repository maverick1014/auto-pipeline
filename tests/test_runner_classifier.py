"""e2e-classifier: a test run is a browser E2E run by its RUNNER, not by a file name or the free key label.

Requirement: requirements/tests-to-pc2.md (item 11). A guard test whose file name has "e2e" in it is vitest/node
tree scanning, no browser: it may go to the connected machine. A real browser runner stays on this machine.
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
import agent_nightly  # noqa: E402

GUARD_FILES = ["apps/plus/e2e-company-profile-fixture.guard.test.ts", "apps/plus/e2e-dictionary-locators.guard.test.ts",
               "apps/plus/e2e-report-page-drivers.guard.test.ts", "scripts/chrome-extension.spec.mjs"]


def e2e(*argv):
    return agent_nightly.is_browser_e2e(list(argv))


class TestNotE2E(unittest.TestCase):
    def test_v4_plus_guard_command_is_not_e2e(self):
        line = "bash scripts/test-related.sh " + " ".join(GUARD_FILES)
        self.assertFalse(e2e("sh", "-c", line))
        self.assertFalse(e2e("bash", "scripts/test-related.sh", *GUARD_FILES))

    def test_plain_test_runners_are_not_e2e(self):
        self.assertFalse(e2e("node", "--test", "scripts/ui-rules.guard.test.mjs"))
        self.assertFalse(e2e("pnpm", "exec", "vitest", "run", "apps/plus/e2e-x.guard.test.ts"))
        self.assertFalse(e2e("pnpm", "--filter", "plus", "test"))
        self.assertFalse(e2e("python3", "-m", "unittest", "tests/test_chrome_helper.py"))
        self.assertFalse(e2e("bash", "-c", "echo here"))

    def test_config_file_names_are_not_runners(self):
        self.assertFalse(e2e("cat", "playwright.config.ts"))


class TestStillE2E(unittest.TestCase):
    def test_browser_runners(self):
        self.assertTrue(e2e("npx", "playwright", "test"))
        self.assertTrue(e2e("npx", "playwright", "--version"))
        self.assertTrue(e2e("cypress", "run"))
        self.assertTrue(e2e("npx", "@playwright/test", "test"))
        self.assertTrue(e2e("node", "node_modules/.bin/puppeteer", "x"))
        self.assertTrue(e2e("selenium-side-runner", "a.side"))

    def test_e2e_scripts(self):
        self.assertTrue(e2e("pnpm", "test:e2e"))
        self.assertTrue(e2e("pnpm", "--filter", "plus", "e2e"))
        self.assertTrue(e2e("npm", "run", "e2e"))
        self.assertTrue(e2e("yarn", "test:e2e:ci"))

    def test_e2e_folder_as_target(self):
        self.assertTrue(e2e("npx", "something", "apps/plus/e2e/"))
        self.assertTrue(e2e("vitest", "run", "e2e"))

    def test_inside_a_shell_line(self):
        self.assertTrue(e2e("sh", "-c", "cd apps/plus && npx playwright test"))
        self.assertTrue(e2e("bash", "-c", "pnpm lint; pnpm test:e2e"))
        self.assertTrue(e2e("sh", "-c", "bash scripts/test-related.sh a.guard.test.ts && cypress run"))


class TestThroughRefusal(unittest.TestCase):
    def test_key_is_a_free_label(self):
        # key text alone never classifies: a key named e2e with a plain guard command is not refused as E2E
        import subprocess, tempfile
        d = tempfile.mkdtemp()
        subprocess.run(["git", "init", "-q", d], check=True)
        why = agent_nightly.remote_refusal(d, "e2e-guard", ["node", "--test", "x.guard.test.mjs"], ())
        self.assertNotIn("E2E", why)
        why = agent_nightly.remote_refusal(d, "related", ["npx", "playwright", "test"], ())
        self.assertIn("browser E2E", why)


if __name__ == "__main__":
    unittest.main()
