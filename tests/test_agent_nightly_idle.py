"""pc2-load-plan: the full run starts only when no other test run is live on the machine it will use."""

import json
import os
import subprocess
import sys
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from scripthelp import BIN  # noqa: E402
from test_agent_room import NetCase  # noqa: E402

WAIT_LINE = "NIGHTLY: waiting:"


class TestNightlyIdle(NetCase):
    script = "agent-nightly.sh"

    def setUp(self):
        super().setUp()
        self.git("config", "--local", "auto-pipeline.workingbranch", "ap-main-t")
        self.reserve = os.path.join(self.repo.base, "reserve.json")
        self.env = {"AGENT_FAKE_RAM": "10", "AGENT_FAKE_RAM_TOTAL_MB": "10000", "AGENT_RESERVE_FILE": self.reserve,
                    "AGENT_NIGHTLY_IDLE_POLL_S": "0.2"}

    def hold(self, seconds, kind="test"):
        holder = subprocess.Popen(["sleep", str(seconds)])
        self.addCleanup(holder.kill)
        threading.Thread(target=holder.wait, daemon=True).start()        # reap it, a zombie pid still reads as alive
        with open(self.reserve, "w") as fh:
            json.dump({"jobs": [{"pid": holder.pid, "mb": 100, "what": "a deputy test run", "repo": "y", "kind": kind,
                                 "by": "runner", "since": "2026-12-22 10:00"}]}, fh)
        return holder

    def nightly(self, *args, env=None):
        return self.repo.run("agent-nightly.sh", *args, env=dict(self.env, **(env or {})), timeout=120)

    def status(self):
        with open(os.path.join(self.gitdir(), "agent_nightly.json")) as fh:
            return json.load(fh)

    def test_a_live_test_run_makes_the_full_run_wait_and_say_so(self):
        self.hold(2)
        began = time.time()
        r = self.nightly("--start", "--wait")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.count(WAIT_LINE), 1, r.stdout)          # one waiting line, not one per poll
        self.assertGreaterEqual(time.time() - began, 1.5, "it started before the other run ended")
        self.assertNotIn("wait cap", r.stdout)
        self.assertEqual(self.status()["result"], "green")

    def test_no_live_run_starts_at_once(self):
        r = self.nightly("--start", "--wait")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn(WAIT_LINE, r.stdout)
        self.assertNotIn("wait cap", r.stdout)
        self.assertEqual(self.status()["result"], "green")

    def test_a_pane_reservation_is_not_a_test_run(self):
        self.hold(30, kind="pane")
        r = self.nightly("--start", "--wait")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn(WAIT_LINE, r.stdout)

    def test_the_cap_starts_it_with_a_note(self):
        self.hold(30)
        r = self.nightly("--start", "--wait", env={"AGENT_NIGHTLY_IDLE_WAIT_S": "1"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(WAIT_LINE, r.stdout)
        self.assertIn("wait cap", r.stdout)
        self.assertEqual(self.status()["result"], "green")

    def test_start_in_the_background_prints_the_waiting_line_first(self):
        self.hold(30)
        r = self.nightly("--start", env={"AGENT_NIGHTLY_IDLE_WAIT_S": "1"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(WAIT_LINE, r.stdout)
        self.assertIn("started in the background", r.stdout)
        for _ in range(60):                                   # let the background run finish before the folder goes
            time.sleep(0.5)
            try:
                if self.status()["result"] != "running":
                    break
            except (OSError, ValueError):
                pass

    def test_the_connected_machine_script_waits_only_when_asked(self):
        sys.path.insert(0, BIN)
        import agent_nightly
        waits = agent_nightly.remote_script("tok", cmd_b64="ZWNobyBoaQ==", idle_s=1800)
        self.assertIn("agent-room.sh", waits)
        self.assertIn("@@NIGHTLY-WAIT", waits)
        plain = agent_nightly.remote_script("tok", cmd_b64="ZWNobyBoaQ==", gate=True)
        self.assertNotIn("agent-room.sh", plain)              # a deputy test run never waits for idleness

    def test_the_machine_snippet_waits_then_notes_the_cap(self):
        sys.path.insert(0, BIN)
        import agent_nightly
        fake = os.path.join(self.repo.base, "fakebin")
        os.makedirs(fake)
        for name, body in (("agent-room.sh", '#!/bin/bash\necho "123 | 100 MB | test | a deputy run | repo | 2026-12-22"\n'),
                           ("agent-test-run.sh", "#!/bin/bash\n")):
            with open(os.path.join(fake, name), "w") as fh:
                fh.write(body)
            os.chmod(os.path.join(fake, name), 0o755)
        snippet = agent_nightly.idle_shell(1)
        res = subprocess.run(["bash", "-c", 'G=%s/agent-test-run.sh; T=tok; O=%s/o.log; %s'
                              % (fake, self.repo.base, snippet)], stdout=subprocess.PIPE, universal_newlines=True,
                             timeout=60)
        lines = res.stdout.splitlines()
        self.assertEqual([l for l in lines if l.startswith("@@NIGHTLY-WAIT ")], ["@@NIGHTLY-WAIT tok"], res.stdout)
        self.assertTrue(any(l.startswith("@@NIGHTLY-WAITED tok capped") for l in lines), res.stdout)


if __name__ == "__main__":
    unittest.main()
