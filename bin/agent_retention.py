#!/usr/bin/env python3
"""agent_retention.py: how long Claude Code keeps chat transcripts (settings key cleanupPeriodDays).

Claude Code deletes a transcript idle for more than cleanupPeriodDays (default 30). The owner's rule
(2026-12-17): chat history is disposable, the agent files are the record. So no step may depend on a
transcript older than this. days() reads the effective value: user settings (CLAUDE_CONFIG_DIR, else
~/.claude), then the project's .claude/settings.json and settings.local.json under the current folder
(later wins). Unset or unreadable = the Claude Code default, 30.
"""
import json
import os

DEFAULT_DAYS = 30
KEY = "cleanupPeriodDays"


def _files(cwd=None):
    cfg = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    out = [os.path.join(cfg, "settings.json")]
    base = cwd or os.getcwd()
    out += [os.path.join(base, ".claude", "settings.json"), os.path.join(base, ".claude", "settings.local.json")]
    return out


def days(cwd=None):
    """The effective retention in days (an int >= 0)."""
    found = DEFAULT_DAYS
    for path in _files(cwd):
        try:
            with open(path, encoding="utf-8") as fh:
                value = json.load(fh).get(KEY)
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            found = value
    return found


def line(n=None):
    """One clear line for a refusal: the words may be gone because of the retention."""
    n = days() if n is None else n
    return ("Claude Code deletes chat transcripts idle more than %d day%s (cleanupPeriodDays %d), "
            "so older owner words cannot be verified: ask the owner again" % (n, "" if n == 1 else "s", n))
