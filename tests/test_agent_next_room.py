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


    def counting_allocator(self, answer):
        """A stub allocator: logs each call, prints ANSWER (AGENT_NEXT_ALLOCATE seam)."""
        log = os.path.join(self.repo.base, "alloc.calls")
        open(log, "w").close()
        body = '#!/usr/bin/env bash\necho x >> "%s"\necho "%s"\n' % (log, answer)
        return self.repo.stub_tool("count-alloc", body), log

    def calls(self, log):
        with open(log) as fh:
            return len(fh.read().split())

    def test_two_queued_tasks_and_room_for_two_panes_start_only_one_here(self):
        self.queue("q1")
        self.queue("q2")
        out = self.next(AGENT_FAKE_SWAP="300/3072", AGENT_ALLOCATE_ROOM="")
        starts = [l for l in out if l.startswith("START ")]
        self.assertEqual(len(starts), 1, out)
        self.assertEqual(len([l for l in out if l.startswith("WAIT q") and "one start per room check" in l]), 1, out)
        self.assertTrue(out[0].startswith("NEXT: 1 can start"), out)

    def test_two_queued_tasks_and_an_admitted_extra_machine_start_only_one(self):
        self.local(0, ok=False)
        self.machines("box-one")
        self.queue("q1")
        self.queue("q2")
        alloc, log = self.counting_allocator("box-one most room, 9000 MB free")
        out = self.next(AGENT_NEXT_ALLOCATE=alloc)
        starts = [l for l in out if l.startswith("START ")]
        self.assertEqual(len(starts), 1, out)
        self.assertIn("on box-one", starts[0])
        self.assertEqual(len([l for l in out if l.startswith("WAIT q")]), 1, out)

    def test_the_allocator_is_asked_once_in_15_minutes(self):
        self.local(0, ok=False)
        self.machines("box-one")
        self.queue("q1")
        alloc, log = self.counting_allocator("queue no machine has room (box-one skipped: no room: full)")
        first = self.next(AGENT_NEXT_ALLOCATE=alloc)
        second = self.next(AGENT_NEXT_ALLOCATE=alloc)
        self.assertEqual(self.calls(log), 1)
        self.assertEqual([l for l in first if l.startswith("WAIT")], [l for l in second if l.startswith("WAIT")])
        self.assertIn("box-one", second[1])

    def test_an_old_cached_answer_asks_the_allocator_again(self):
        self.local(0, ok=False)
        self.machines("box-one")
        self.queue("q1")
        alloc, log = self.counting_allocator("queue no machine has room (box-one skipped: no room: full)")
        self.next(AGENT_NEXT_ALLOCATE=alloc)
        self.next(AGENT_NEXT_ALLOCATE=alloc, AGENT_NEXT_ALLOCATE_TTL_S="0")
        self.assertEqual(self.calls(log), 2)


if __name__ == "__main__":
    unittest.main()
