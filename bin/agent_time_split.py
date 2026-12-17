#!/usr/bin/env python3
"""time-split: the wait minutes per reason and the bounces per source, per lane (agent-file.sh time).

    agent_time_split.py <agent_completed.txt>...      one summary over the files given

A completed line written by `todo done` carries " | split wait=owner:10,queue:5 bounces=reviewer:1,gate:1 | data ...".
"none" is a known zero, "-" or no segment is "unknown" (an old line). Stdlib only.
"""
import re
import statistics
import sys

WAIT_REASONS = ("owner", "queue", "room", "hold", "other")
BOUNCE_SOURCES = ("manager", "reviewer", "check", "gate", "fullrun")


def parse_pairs(text):
    """"a:1,b:2" -> {"a": 1, "b": 2}; "none" -> {}; "-" or nothing -> None (unknown)."""
    if text in (None, "", "-"):
        return None
    if text == "none":
        return {}
    out = {}
    for pair in text.split(","):
        k, _, v = pair.partition(":")
        if k and v.isdigit():
            out[k] = out.get(k, 0) + int(v)
    return out


def read_records(paths):
    """[{lane, wait, bounces, wsplit, bsplit}] of every data line (dropped lines never count)."""
    recs = []
    for path in paths:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                lines = fh.read().split("\n")
        except IOError:
            continue
        for ln in lines:
            if not ln.strip() or "| dropped: " in ln or " | data " not in ln:
                continue
            head, data = ln.rsplit(" | data ", 1)
            keys = dict(w.split("=", 1) for w in data.split(" by=")[0].split() if "=" in w)
            wsplit = bsplit = None
            m = re.search(r" \| split wait=(\S*) bounces=(\S*)", head)
            if m:
                wsplit, bsplit = parse_pairs(m.group(1)), parse_pairs(m.group(2))
            num = lambda k: int(keys[k]) if keys.get(k, "-").isdigit() else None  # noqa: E731
            recs.append({"lane": keys.get("lane", "-") if keys.get("lane", "-") in ("fast", "full") else "unknown",
                         "wait": num("wait"), "bounces": num("bounces"), "wsplit": wsplit, "bsplit": bsplit})
    return recs


def fmt(n):
    return ("%d" % n) if float(n).is_integer() else ("%.1f" % n)


def summary(recs):
    out = []
    for lane in ("fast", "full", "unknown"):
        rs = [r for r in recs if r["lane"] == lane]
        if not rs:
            continue
        known = [r for r in rs if r["wsplit"] is not None]
        unk = [r for r in rs if r["wsplit"] is None]
        out.append("lane %s: %d tasks, wait split known for %d, unknown for %d" % (lane, len(rs), len(known), len(unk)))
        for reason in WAIT_REASONS:
            vals = [r["wsplit"].get(reason, 0) for r in known]
            hit = [v for v in vals if v > 0]
            med = statistics.median(hit) if hit else 0
            out.append("  wait %-8s tasks %3d  median %5s  total %6d" % (reason, len(hit), fmt(med), sum(vals)))
        out.append("  wait %-8s tasks %3d  median %5s  total %6d" % (
            "unknown", len(unk), fmt(statistics.median([r["wait"] for r in unk if r["wait"] is not None]) if any(r["wait"] is not None for r in unk) else 0),
            sum(r["wait"] or 0 for r in unk)))
        bknown = [r for r in rs if r["bsplit"] is not None]
        counts = dict((s, sum(r["bsplit"].get(s, 0) for r in bknown)) for s in BOUNCE_SOURCES + ("unknown",))
        counts["unknown"] += sum(r["bounces"] or 0 for r in rs if r["bsplit"] is None)
        total = sum(counts.values())
        parts = ["%s %d (%d%%)" % (s, counts[s], round(100.0 * counts[s] / total)) for s in BOUNCE_SOURCES + ("unknown",) if counts[s]]
        out.append("  bounces %d: %s" % (total, ", ".join(parts) if parts else "none"))
    return out


def main(argv):
    recs = read_records(argv)
    lines = summary(recs)
    print("time split (wait minutes per reason, bounces per source), %d tasks with data" % len(recs))
    for l in lines:
        print(l)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
