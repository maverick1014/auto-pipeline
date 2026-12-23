"""script-map-generated: `agent-file.sh map` prints every bin/ script and every skill with its one-line job,
taken from the script's own header and the skill's description. Behaviour tests only."""

import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
BIN = os.path.join(PLUGIN, "bin")


def run_map(*args):
    return subprocess.run(["bash", os.path.join(BIN, "agent-file.sh"), "map", *args], cwd=PLUGIN,
                          capture_output=True, text=True, timeout=60)


class MapCommand(unittest.TestCase):
    def test_prints_a_known_script_with_its_job(self):
        r = run_map()
        self.assertEqual(r.returncode, 0, r.stderr)
        row = [l for l in r.stdout.splitlines() if l.startswith("bin/agent-promote.sh")]
        self.assertEqual(len(row), 1, r.stdout)
        self.assertIn("production", row[0])

    def test_prints_a_skill_with_its_description(self):
        r = run_map()
        row = [l for l in r.stdout.splitlines() if l.startswith("skills/merge")]
        self.assertEqual(len(row), 1, r.stdout)
        self.assertIn("merge", row[0].split(None, 1)[1].lower())

    def test_every_script_and_skill_has_a_header(self):
        r = run_map()
        bad = [l for l in r.stdout.splitlines() if "(no header)" in l]
        self.assertEqual(bad, [], "scripts or skills without a header line: %s" % bad)
        names = {l.split()[0] for l in r.stdout.splitlines() if l.strip()}
        for f in os.listdir(BIN):
            if f.endswith((".sh", ".py")) or f == "agent-city-shim":
                self.assertIn("bin/" + f, names)
        for s in os.listdir(os.path.join(PLUGIN, "skills")):
            self.assertIn("skills/" + s, names)

    def test_a_script_with_no_header_prints_no_header(self):
        sys.path.insert(0, BIN)
        import agent_map
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "agent-x.sh")
            with open(p, "w") as fh:
                fh.write("#!/usr/bin/env bash\necho hi\n")
            self.assertEqual(agent_map.job_of(p), "(no header)")


if __name__ == "__main__":
    unittest.main()
