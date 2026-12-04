#!/usr/bin/env python3
"""Does the Play Console page in this window tree belong to the asked track? Fails closed.

    python3 store-check-track.py <tree.json> <internal|alpha|beta|production>

<tree.json> is the `orca computer get-app-state --json` output. The whole tree is never
searched for a track name: the console menu always lists every track. Only these count:
  1. heading lines (a line whose role is `heading`) that name a track, e.g.
     `heading Create internal testing release`;
  2. when no heading names a track, the address bar line (a line mentioning "address")
     with a `tracks/<id>` path: internal-testing, closed-testing, open-testing, production.
Exit 0 only when that evidence names the asked track and no other track. Exit 1, with one
line, when it names another track, or names none (no heading, no path, unreadable input).
"""
import json
import re
import sys

TITLES = {"internal": "internal testing", "alpha": "closed testing", "beta": "open testing", "production": "production"}
PATHS = {"internal": "internal-testing", "alpha": "closed-testing", "beta": "open-testing", "production": "production"}


def tree_text(path):
    with open(path) as fh:
        return json.load(fh)["result"]["snapshot"].get("treeText", "")


def named_by_headings(text):
    found = set()
    for line in text.splitlines():
        m = re.match(r"^\s*(?:\d+\s+)?heading\b(.*)$", line, re.I)
        if not m:
            continue
        low = m.group(1).lower()
        for track, title in TITLES.items():
            if title in low:
                found.add(track)
    return found


def named_by_address(text):
    found = set()
    for line in text.splitlines():
        low = line.lower()
        if "address" not in low:
            continue
        for track, seg in PATHS.items():
            if re.search(r"tracks/%s(?![\w-])" % re.escape(seg), low):
                found.add(track)
    return found


def main(argv):
    if len(argv) != 3 or argv[2] not in TITLES:
        print("usage: store-check-track.py <tree.json> <internal|alpha|beta|production>")
        return 1
    asked = argv[2]
    try:
        text = tree_text(argv[1])
    except (OSError, ValueError, KeyError, TypeError) as err:
        print("REFUSED: cannot read the window tree (%s)" % err.__class__.__name__)
        return 1
    named = named_by_headings(text) or named_by_address(text)
    if not named:
        print("REFUSED: no heading and no address-bar path names a track on this page")
        return 1
    if named != {asked}:
        print("REFUSED: the page names %s, the run asked for %s" % (", ".join(sorted(named)), asked))
        return 1
    print("ok: the page names the %s track" % asked)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
