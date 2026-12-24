"""room-check-one-rule: `agent-file.sh next` marks a queued task START only when the admission `agent-room.sh check <MB> --session`
uses would pass, here or on an Extra machine (agent-allocate.sh pane). A refusal prints one WAIT line with the reasons.
Room facts are stubs (AGENT_FAKE_*, the stub room and stub orca of test_agent_allocate); no real ssh or orca."""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from test_agent_allocate import AllocateCase  # noqa: E402


class NextRoom(AllocateCase):
    def queue(self, name="q1"):
        r = self.repo.run("agent-file.sh", "todo", "add", name, "small", "what " + name, "10")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.repo.run("agent-file.sh", "todo", "wait", name, "on", "queue")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def next(self, **extra):
        env = self.env()
        env.update({"AGENT_FAKE_RAM": "10", "AGENT_RESERVE_FILE": os.path.join(self.repo.base, "reserve.json")})
        env.update(extra)
        r = self.repo.run("agent-file.sh", "next", env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout.splitlines()

    def test_swap_over_the_limit_is_no_start_and_a_wait_line_says_why(self):
        self.queue()
        # the real room rule of agent-room.sh (no stub room)
        out = self.next(AGENT_FAKE_SWAP="2400/3072", AGENT_ALLOCATE_ROOM="")
        self.assertFalse(any(l.startswith("START q1") for l in out), out)
        wait = [l for l in out if l.startswith("WAIT q1:")]
        self.assertEqual(len(wait), 1, out)
        self.assertIn("swap 78%", wait[0])
        self.assertIn("> 70%", wait[0])
        self.assertTrue(out[0].startswith("NEXT: 0 can start"), out)

    def test_all_under_the_limits_is_a_start(self):
        self.queue()
        out = self.next(AGENT_FAKE_SWAP="300/3072", AGENT_ALLOCATE_ROOM="")
        self.assertTrue(any(l.startswith("START q1 | est 10m | what q1") for l in out), out)
        self.assertTrue(out[0].startswith("NEXT: 1 can start"), out)

    def test_local_full_and_an_extra_machine_with_room_is_a_start_naming_it(self):
        self.local(0, ok=False)
        self.machine("box-one", free=9000)
        self.machines("box-one")
        self.queue()
        out = self.next()
        starts = [l for l in out if l.startswith("START q1")]
        self.assertEqual(len(starts), 1, out)
        self.assertIn("box-one", starts[0])

    def test_nothing_has_room_is_one_wait_line_naming_each_machine(self):
        self.local(0, ok=False)
        self.machine("box-one", free=0, ok=False)
        self.machines("box-one")
        self.queue()
        out = self.next()
        wait = [l for l in out if l.startswith("WAIT q1:")]
        self.assertEqual(len(wait), 1, out)
        self.assertIn("box-one", wait[0])
        self.assertFalse(any(l.startswith("START") for l in out), out)


if __name__ == "__main__":
    unittest.main()
