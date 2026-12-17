"""Guard: a test transcript is real-shaped (dogfood 2026-12-17).

manager-on-demand passed 28 tests and would never have fired in real use: its fixtures began with a
timestamped record, while a real transcript begins with records that carry no timestamp (custom-title,
agent-name, mode, session-owner, file-history-snapshot). scripthelp.real_transcript writes that head.

    helper     the head has the five real types, in order, and no timestamp or content
    guard      no test file creates a transcript .jsonl by hand ("w" mode, a .jsonl path or a transcript
               variable) unless the line, or the line above it, says `# odd transcript: <why>`
    detector   the guard's own pattern flags a hand-written transcript and passes the helper and the comment
"""

import glob
import json
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from scripthelp import real_transcript, REAL_HEAD  # noqa: E402

CREATES = re.compile(r"""open\((.*),\s*["'][wax]b?["']|\.write_text\(""")
TRANSCRIPT = re.compile(r"""\.jsonl|\btp\b|\btpath\b|transcript""", re.I)
# file names that are not transcripts (a line is spared only when it names one of these files)
NOT_TRANSCRIPT = re.compile(r"""settings(\.local)?\.json|history\.jsonl|events\.jsonl|decisions\.jsonl|chat\.jsonl|"""
                            r"""agent_launches\.jsonl|calls\.jsonl|\bd2?\.jsonl|agent-disk-clean\.jsonl|\bdisk\.jsonl|agent_known_agents\.jsonl""")
ODD = "# odd transcript:"
LOOK_BACK = 8


def names_a_transcript(text):
    return bool(TRANSCRIPT.search(text)) and not NOT_TRANSCRIPT.search(text)


def hand_written(lines):
    """Line numbers (1-based) that create or append a transcript by hand without the helper or the odd comment.
    Direct: the open() line itself names a .jsonl path or a transcript variable. Two-line: open(NAME, ...) where
    NAME was assigned a .jsonl path in the last LOOK_BACK lines (the last assignment counts)."""
    bad = []
    for i, line in enumerate(lines):
        m = CREATES.search(line)
        if not m or NOT_TRANSCRIPT.search(line):
            continue
        hit = names_a_transcript(line)
        if not hit and m.group(1):
            arg = re.match(r"\s*([A-Za-z_][\w.]*)\s*$", m.group(1).split(",")[0])
            if arg:
                for j in range(i - 1, max(i - 1 - LOOK_BACK, -1), -1):
                    if re.match(r"\s*%s\s*=[^=]" % re.escape(arg.group(1)), lines[j]):
                        hit = names_a_transcript(lines[j])
                        break
        if not hit:
            continue
        if ODD in line or (i > 0 and ODD in lines[i - 1]):
            continue
        bad.append(i + 1)
    return bad


class TestTheHelper(unittest.TestCase):
    def test_the_head_is_the_real_one_without_timestamps(self):
        self.assertEqual([r["type"] for r in REAL_HEAD],
                         ["custom-title", "agent-name", "mode", "session-owner", "file-history-snapshot"])
        for r in REAL_HEAD:
            self.assertNotIn("timestamp", r)

    def test_the_helper_writes_head_then_records_and_appends_without_a_second_head(self):
        with tempfile.TemporaryDirectory() as d:
            p = real_transcript(os.path.join(d, "x", "t.jsonl"), [{"type": "user", "timestamp": "t"}])
            real_transcript(p, [{"type": "assistant"}], mode="a")
            with open(p) as fh:
                types = [json.loads(l)["type"] for l in fh]
            self.assertEqual(types, [r["type"] for r in REAL_HEAD] + ["user", "assistant"])
            p2 = real_transcript(os.path.join(d, "u.jsonl"), [{"type": "user"}], head=False)
            with open(p2) as fh:
                self.assertEqual(len(fh.readlines()), 1)


class TestTheGuard(unittest.TestCase):
    def test_no_test_writes_a_transcript_without_the_helper(self):
        found = []
        for path in sorted(glob.glob(os.path.join(HERE, "*.py"))):
            if os.path.basename(path) in ("scripthelp.py", os.path.basename(__file__)):
                continue
            with open(path, encoding="utf-8") as fh:
                for n in hand_written(fh.read().splitlines()):
                    found.append("%s:%d" % (os.path.basename(path), n))
        self.assertEqual(found, [], "write a transcript with scripthelp.real_transcript, or say why on the line "
                                     "above: '%s <why>'" % ODD)

    def test_the_detector_flags_a_hand_written_transcript_and_passes_the_exceptions(self):
        hand = ['with open(os.path.join(d, "s1.jsonl"), "w") as fh:']
        self.assertEqual(hand_written(hand), [1])
        self.assertEqual(hand_written(["with open(self.tp, 'w') as fh:"]), [1])
        self.assertEqual(hand_written(["# odd transcript: corrupt line"] + hand), [])
        self.assertEqual(hand_written(['with open(x, "w") as fh:  # odd transcript: empty file; "t.jsonl"']), [])
        self.assertEqual(hand_written(['with open(os.path.join(d, "events.jsonl"), "w") as fh:']), [])
        self.assertEqual(hand_written(['real_transcript(os.path.join(d, "s1.jsonl"), recs)']), [])

    def test_the_detector_flags_the_two_line_pattern_and_append_mode(self):
        two = ['path = os.path.join(d, "s1.jsonl")', "x = 1", 'with open(path, "w") as fh:']
        self.assertEqual(hand_written(two), [3])
        self.assertEqual(hand_written(['with open(os.path.join(d, "s1.jsonl"), "a") as fh:']), [1])
        self.assertEqual(hand_written(['p = "t.jsonl"', 'with open(p, "x") as fh:']), [2])
        self.assertEqual(hand_written(two[:2] + ["# odd transcript: empty", two[2]]), [])
        self.assertEqual(hand_written(['path = os.path.join(d, "s1.jsonl")', 'path = os.path.join(d, "x.txt")',
                                       'with open(path, "w") as fh:']), [])     # the last assignment counts
        self.assertEqual(hand_written(['path = os.path.join(d, "s1.jsonl")'] + ["x = 1"] * 9 + ['open(path, "w")']), [])
        self.assertEqual(hand_written(['log = os.path.join(h, "agent-disk-clean.jsonl")', 'open(log, "a")']), [])

    def test_the_exclusion_names_files_not_words(self):
        self.assertEqual(hand_written(['open(os.path.join(d, "history.jsonl"), "w")']), [])
        self.assertEqual(hand_written(['open(os.path.join(d, "decisions-s1.jsonl"), "w")']), [1])
        self.assertEqual(hand_written(['open(os.path.join(d, "history", "s1.jsonl"), "w")']), [1])


if __name__ == "__main__":
    unittest.main()
