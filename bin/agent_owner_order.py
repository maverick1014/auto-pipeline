"""Owner order check: did the owner really type these words? (owner-relay)

Read only. Rules: requirements/owner-relay.md. Python 3.9 stdlib only.
Usage (through agent-owner-order.sh):
  agent_owner_order.py <cwd> <session pid> verify|line [options]
Leader relay (requirements/leader-relay.md): verify --relayed-by-leader <transcript file> --quote "<words>"
--time "YYYY-MM-DD HH:MM". The file must lie directly in the Configure folder "Approval: Leader transcript
folder"; --time is this machine's local minute; only the quote is printed.
"""

import calendar
import datetime
import difflib
import glob
import json
import os
import platform
import re
import shlex
import subprocess
import sys
import time
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DEFAULT_HOURS = 24
DEFAULT_MIN_CHARS = 20
KIND_ORDER = ["assistant", "tool_result", "compact summary", "peer", "task notification",
              "meta", "system", "other", "injected", "agent-typed", "pasted"]
AGENT_HEADER = re.compile(r"\[[^\]\n]*\b(?:opus|sonnet|haiku|fable)\b[^\]\n]*\]"
                          r"|\bfrom\s+[^\n(]*?\bManager\s*\(\s*Claude\s+(?:opus|sonnet|haiku|fable)\b[^)\n]*\)", re.I)
PASTED_CLOSED = re.compile(r"<pasted_content\b[^>]*>.*?</pasted_content>", re.S)
PASTED_OPEN = re.compile(r"<pasted_content\b[^>]*>.*\Z", re.S)
# text put into a typed prompt by someone else: any XML-like block, and the named ones also left open
INJECTED_CLOSED = re.compile(r"<([a-z][a-z0-9_-]*)(?![a-z0-9_-])[^>]*>.*?</\1\s*>", re.S)
INJECTED_NAMES = ("system-reminder", "task-notification", "command-name", "command-message", "command-args",
                  "local-command-stdout", "local-command-stderr", "local-command-caveat", "bash-input",
                  "bash-stdout", "bash-stderr", "user-prompt-submit-hook", "agent-message", "teammate-message",
                  "channel")
INJECTED_OPEN = re.compile(r"<(?:" + "|".join(INJECTED_NAMES) + r")(?![a-z0-9_-])[^>]*>.*\Z", re.S)
INJECTED_STARTS = ("Another Claude session sent a message", "This session is being continued from a previous conversation")
LEADER_KEY = "leader_transcript_folder"


class Usage(Exception):
    pass


def normalise(text):
    return " ".join(unicodedata.normalize("NFC", text).split())


def width(text):
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in text)


def cut_pasted(text):
    return PASTED_OPEN.sub("", PASTED_CLOSED.sub("", text))


def cut_injected(text):
    """TEXT without the injected blocks (closed XML-like blocks; named ones also when left open)."""
    return INJECTED_OPEN.sub("", INJECTED_CLOSED.sub("", text))


def injected_whole(cut):
    """True when the prompt (after the cuts) is injected text as a whole."""
    return cut.strip().startswith(INJECTED_STARTS)


def shown(path):
    home = os.path.expanduser("~")
    if home and home != "/" and path.startswith(home + os.sep):
        return "~" + path[len(home):]
    return path


# ------------------------------------------------------------------ config

def conf_number(key, default):
    """The fixed constant KEY (agent_conf.CONSTANTS) as a whole number >= 1; DEFAULT when it cannot be read."""
    try:
        import agent_conf
        number = int(agent_conf.get(key))
    except Exception:
        return default
    return number if number >= 1 else default


# ------------------------------------------------------------------ where

def machine_name():
    fake = os.environ.get("AGENT_FAKE_HOST", "")
    if fake:
        return fake
    cmd = ["scutil", "--get", "LocalHostName"] if platform.system() == "Darwin" else ["hostname", "-s"]
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return ""


def config_homes():
    home = os.path.expanduser("~")
    cands = []
    if os.environ.get("CLAUDE_CONFIG_DIR"):
        cands.append(os.environ["CLAUDE_CONFIG_DIR"])
    cands.append(os.path.join(home, ".claude"))
    cands.extend(sorted(glob.glob(os.path.join(
        home, "Library", "Application Support", "orca", "claude-profiles", "*", "home"))))
    out, seen = [], set()
    for c in cands:
        real = os.path.realpath(c)
        if real not in seen:
            seen.add(real)
            out.append(c)
    return out


def clean_repo(repo):
    repo = os.path.expanduser(repo)
    if len(repo) > 1:
        repo = repo.rstrip("/") or "/"
    return repo


def project_folders(repo):
    names = []
    for p in (repo, os.path.realpath(repo)):
        n = re.sub(r"[^A-Za-z0-9]", "-", p)
        if n not in names:
            names.append(n)
    found, seen = [], set()
    for home in config_homes():
        for n in names:
            d = os.path.join(home, "projects", n)
            if os.path.isdir(d):
                real = os.path.realpath(d)
                if real not in seen:
                    seen.add(real)
                    found.append(d)
    return found


# ------------------------------------------------------------------ lines

def content_parts(msg):
    """(text items joined, tool_result item texts joined, has tool_result item)."""
    content = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(content, str):
        return content, "", False
    texts, results, has_result = [], [], False
    if isinstance(content, list):
        for item in content:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "text" and isinstance(item.get("text"), str):
                texts.append(item["text"])
            elif item.get("type") == "tool_result":
                has_result = True
                c = item.get("content")
                if isinstance(c, str):
                    results.append(c)
                elif isinstance(c, list):
                    results.extend(i["text"] for i in c if isinstance(i, dict)
                                   and i.get("type") == "text" and isinstance(i.get("text"), str))
    return "\n".join(texts), "\n".join(results), has_result


def flag(obj, key):
    value = obj.get(key)
    return value is not None and value is not False


def base_kind(obj, has_result):
    """L2 kinds before agent-typed / pasted; None for an owner-prompt candidate."""
    if obj.get("type") == "assistant":
        return "assistant"
    if "toolUseResult" in obj or has_result:
        return "tool_result"
    if flag(obj, "isCompactSummary"):
        return "compact summary"
    origin = obj.get("origin")
    okind = origin.get("kind") if isinstance(origin, dict) else None
    if okind == "peer":
        return "peer"
    if okind == "task-notification":
        return "task notification"
    if flag(obj, "isMeta"):
        return "meta"
    source = obj.get("promptSource")
    if source in ("system", "sdk"):
        return "system"
    if (not isinstance(origin, dict) or okind != "human" or flag(obj, "isSidechain")
            or source not in ("typed", "queued")):
        return "other"
    return None


CAVEAT_FIRST = "<local-command-caveat>"
# Local commands that leave the conversation as it is (owner-order-slash): they do not end the question window.
# Any other local command (/clear, /compact, /rewind, /resume, /branch, an unknown one) closes it as before.
QUIET_COMMANDS = frozenset("/" + n for n in (
    "reload-plugins model effort config status cost usage context memory plugin plugins mcp permissions hooks "
    "doctor help theme output-style agents ide statusline terminal-setup vim privacy-settings release-notes "
    "export").split())


def command_name(text):
    """The name in a record whose text opens with the slash-command tags ("/reload-plugins"), else None."""
    rest = text.lstrip()
    if not rest.startswith(("<command-name>", "<command-message>")):
        return None
    m = re.search(r"<command-name>\s*(.*?)\s*</command-name>", rest, re.S)
    return m.group(1) if m else None


def local_state(obj, text, has_result, caveat):
    """-> (skip, caveat) for the record the loop reads now. A local slash command (/reload-plugins) is the command
    record right after its caveat record (isMeta, no origin, no promptSource, text opens with the caveat tag): the
    flag is used up by the very next record, whatever its type. The command is skipped (no prompt, the question
    window stays) only when its name is in QUIET_COMMANDS."""
    if obj.get("type") != "user":
        return False, False
    if flag(obj, "isMeta"):
        real = "origin" not in obj and "promptSource" not in obj
        return False, real and text.lstrip().startswith(CAVEAT_FIRST)
    name = command_name(text) if (caveat and not has_result) else None
    return bool(name and name in QUIET_COMMANDS), False


COMMAND_TAG = re.compile(r"<(command-name|command-message|command-args)>(.*?)</\1>\s*", re.S)


def command_args(obj, has_result, text):
    """The <command-args> text of a slash command the human typed ("" when empty); None when OBJ is not one.

    Exact shape only: a user record, no isMeta, not a sidechain, no tool result, userType external, origin absent
    or human, promptSource absent, typed or queued, and the text is just the three command tags (each once)."""
    if (obj.get("type") != "user" or flag(obj, "isMeta") or flag(obj, "isSidechain") or has_result
            or "toolUseResult" in obj or obj.get("userType") != "external"):
        return None
    origin = obj.get("origin")
    if "origin" in obj and not (isinstance(origin, dict) and origin.get("kind") == "human"):
        return None
    if "promptSource" in obj and obj.get("promptSource") not in ("typed", "queued"):
        return None
    rest, found, pos = text.strip(), {}, 0
    while pos < len(rest):
        m = COMMAND_TAG.match(rest, pos)
        if not m or m.group(1) in found:
            return None
        found[m.group(1)] = m.group(2)
        pos = m.end()
    return found["command-args"] if len(found) == 3 else None


def queued_prompt(obj):
    """The words of a message the owner typed while the session was mid-turn (approval-verify B6), else None.

    Only the record Claude Code writes for it counts: type "attachment", attachment type "queued_command",
    commandMode "prompt", origin kind "human", humanTurn true, not a sidechain. The prompt field is read; the
    rendered reminder text and queue-operation lines never are."""
    if obj.get("type") != "attachment" or flag(obj, "isSidechain"):
        return None
    att = obj.get("attachment")
    if not isinstance(att, dict) or att.get("type") != "queued_command" or att.get("commandMode") != "prompt":
        return None
    origin = att.get("origin")
    if not (isinstance(origin, dict) and origin.get("kind") == "human") or att.get("humanTurn") is not True:
        return None
    prompt = att.get("prompt")
    if isinstance(prompt, str):
        return prompt
    if isinstance(prompt, list):
        return "\n".join(i["text"] for i in prompt
                         if isinstance(i, dict) and i.get("type") == "text" and isinstance(i.get("text"), str))
    return None


def record_id(obj):
    """The id of the prompt record: its uuid, else session id and timestamp (approval-verify, the claim key)."""
    uuid = obj.get("uuid")
    if isinstance(uuid, str) and uuid:
        return uuid
    return "%s@%s" % (obj.get("sessionId") or "-", obj.get("timestamp") or "-")


def agent_typed(cut_raw):
    for line in cut_raw.split("\n"):
        if line.strip():
            return bool(AGENT_HEADER.search(line)) or line.strip().startswith("OWNER ORDER ")
    return False


TS = re.compile(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(?:\.\d+)?(Z|[+-]\d\d:\d\d)")


def parse_ts(value):
    try:
        m = TS.fullmatch(value)
        if not m:
            return None
        y, mo, d, h, mi, sec = (int(m.group(i)) for i in range(1, 7))
        epoch = calendar.timegm(datetime.datetime(y, mo, d, h, mi, sec).timetuple())
        zone = m.group(7)
        if zone != "Z":
            off = int(zone[1:3]) * 3600 + int(zone[4:6]) * 60
            epoch -= off if zone[0] == "+" else -off
        return epoch
    except Exception:
        return None


def minute_of(epoch):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(epoch))


def is_alnum(c):
    return c.isascii() and c.isalnum()


def find_quote(text, quote):
    """Index of the first occurrence with good word edges, else -1 (L14)."""
    start = 0
    while True:
        idx = text.find(quote, start)
        if idx < 0:
            return -1
        end = idx + len(quote)
        ok = not (is_alnum(quote[0]) and idx > 0 and is_alnum(text[idx - 1]))
        if ok and is_alnum(quote[-1]) and end < len(text) and is_alnum(text[end]):
            ok = False
        if ok:
            return idx
        start = idx + 1


def snippet(text, quote):
    idx = find_quote(text, quote)
    start = max(0, idx - 20)
    piece = text[start:start + 80]
    return ("…" if start > 0 else "") + piece + ("…" if start + 80 < len(text) else "")


MARKS = re.compile(r"[*_`]")
HEADING = re.compile(r"^[ \t]*#+[ \t]*", re.M)
NUMBER_KEY = re.compile(r"\d+[.)]")


def plain(text):
    return normalise(MARKS.sub("", HEADING.sub("", text)))


BULLET = re.compile(r"^[ \t]*[-*][ \t]+")
SENTENCE_END = re.compile(r"(?:[.?!](?=\s|$)|[\u3002\uff1f\uff01])")
MAX_SPAN = 12
KEY_TOKEN = re.compile(r"(?:\d+|[A-Za-z])[.)]")


ITEM_TOKEN = re.compile(r"(?:Q(?=[0-9]))?([0-9]+)[.)](?=\s|$)")


REPO_TAG = re.compile(r"\[[^\]\s]+\]\s*")    # the CEO decide's "**[repo] n.**" item: the repo tag before the number


def item_starts(line, token=None):
    """-> [(position, number)] of the numbered questions that start in LINE: the first token at the line start, or a
    token that follows a finished sentence ("1. Publish u? 2. Publish v?"); never a number inside a sentence
    ("Bump to version 2. Then publish u?")."""
    out = []
    for m in (token or ITEM_TOKEN).finditer(line):
        pos = m.start()
        if pos == 0 or REPO_TAG.fullmatch(line[:pos]) or (line[pos - 1].isspace() and line[:pos].rstrip()[-1:] in ".?!\u3002\uff1f\uff01"):
            out.append((pos, str(int(m.group(1)))))
    return out


def message_units(before):
    """Whole units of an assistant message -> (the canonical text, the item id). Units: each line, each whole sentence
    inside a line, and each run of whole lines. Item id (approval-tail): the number N of the numbered question whose
    span (from its "N." to the next item's start, across lines) holds the unit's start; "0" before the first item or
    when the message has none. Canonical text: the item's own text when its line holds several items, else the line.
    A unit found twice keeps the first; a whole line wins."""
    units, whole, lines = {}, {}, []
    cur = "0"
    for raw in before.splitlines():
        line = plain(BULLET.sub("", raw))
        if not line:
            continue
        starts = item_starts(line)

        def item_at(pos, starts=starts, cur=cur):
            got = [n for p, n in starts if p <= pos]
            return got[-1] if got else cur

        def canon_at(pos, line=line, starts=starts):
            if len(starts) >= 2:
                for k, (p, n) in enumerate(starts):
                    if p <= pos and (k + 1 == len(starts) or starts[k + 1][0] > pos):
                        end = starts[k + 1][0] if k + 1 < len(starts) else len(line)
                        return line[p:end].strip()
            return line

        first = (canon_at(0), item_at(0))
        lines.append((line, first))
        whole.setdefault(line, first)
        start = 0
        for m in SENTENCE_END.finditer(line):
            piece = line[start:m.end()].strip()
            if KEY_TOKEN.fullmatch(piece):
                continue
            pos = start + (len(line[start:m.end()]) - len(line[start:m.end()].lstrip()))
            units.setdefault(piece, (canon_at(pos), item_at(pos)))
            token = ITEM_TOKEN.match(piece)
            if token and piece[token.end():].strip():     # the sentence without its "N." is a unit too
                units.setdefault(piece[token.end():].strip(), (canon_at(pos), item_at(pos)))
            start = m.end()
        cur = item_at(len(line))
    for i, (text, first) in enumerate(lines):     # a question broken over several whole lines (A. yes / B. wait)
        run = text
        for nxt, _ in lines[i + 1:i + MAX_SPAN]:
            run += " " + nxt
            units.setdefault(run, first)
    units.update(whole)
    return units


def canonical_match(question, before):
    """-> (canonical text, item id) of the assistant unit the question matched, or None (approval-tail): the question
    must be, whole, a line, a whole sentence or a run of whole lines of the assistant text before the prompt; a tail
    that is not there is no match. The claim key is the prompt plus the item id; the text is kept for display and
    for the DATA CHECK + OWNER SIGN pair test."""
    q = plain(question)
    if not q:
        return None
    return message_units(before).get(q)


LINE_NUMBER = re.compile(r"([0-9０-９]+)[.):、．）：](?![0-9０-９])")
NODOT_NUMBER = re.compile(r"([0-9０-９]+) (?=[^\s0-9０-９])")     # "2 ok": digits, one space, a non-digit (owner-order-nodot)


LETTER_NUMBER = re.compile(r"([0-9]+)\s?[A-Za-z](?![0-9A-Za-z])")     # "1A", "1 A", fullwidth "\uff11\uff21" (after NFKC)


def numbered_start(quote):
    """True when QUOTE may be a numbered answer: it starts with N and a separator, or with "N word" (the no-dot
    form still has to find a counting item N: numbered_verdict returns None when it does not)."""
    return bool(LINE_NUMBER.match(quote) or NODOT_NUMBER.match(quote)
                or LETTER_NUMBER.match(unicodedata.normalize("NFKC", quote)) or item_lead(clean_text(quote)))


DECIDE_MARK = "\x06"     # message_layout puts it before an item that stands under a decide heading
ASK_MARK = re.compile(r"[?\uff1f\x06]|\u5efa\u8bae\s*[:\uff1a]|recommend(?:ed|ation)\s*[:\uff1a]"
                      r"|[\uff08(][^\uff08()\uff09]*(?:\u5efa\u8bae|recommend(?:ed|ation))[^\uff08()\uff09]*[\uff09)]", re.I)
DECIDE_HEAD = re.compile(r"\u8981\u4f60\u51b3\u5b9a|\u9700\u8981\u4f60\u51b3\u5b9a|to decide", re.I)
NEGATED_HEAD = re.compile(
    r"(?:\u4e0d\u9700\u8981|\u4e0d\u7528|\u4e0d\u8981|\u65e0\u9700|\u6ca1\u6709|\u6ca1)(?:\u9700\u8981)?(?:\u8981)?\u4f60?\u51b3\u5b9a"
    r"|\b(?:nothing|no|none|nobody)\b[^.:;,()]{0,25}?\bdecide\b"
    r"|\b(?:do|does)(?:n['\u2019]t|\s+not)\s+(?:need|have)\s+to\s+decide"
    r"|\bnot\s+(?:yours|for\s+you)\s+to\s+decide", re.I)
_NOTHING = r"(?:\u65e0|\u6682\u65e0|\u6ca1\u6709|none|nothing|n/a)(?:\s+(?:for now|yet|so far))?"
NOTHING_AFTER = re.compile(r"[\s.\u3002]*" + _NOTHING + r"[\s.\u3002]*\Z", re.I)
NOTHING_BRACKET = re.compile(r"[\uff08(]\s*" + _NOTHING + r"\s*[\uff09)][\s.\u3002]*\Z", re.I)


def negated_head(title):
    """A decide heading that says there is nothing to decide: the negation is on the decide phrase, or the text after
    the colon is only 无 / 没有 / none / nothing / n/a. "(不急)", "or not", "(no rush)" do not negate it."""
    if NEGATED_HEAD.search(title):
        return True
    m = re.search(r"[:\uff1a]", title)
    return bool((m and NOTHING_AFTER.match(title[m.end():])) or NOTHING_BRACKET.search(title))


ITEM_LIKE = re.compile(r"\s*(?:Q(?=[0-9]))?[0-9]+[.)\uff0e\uff09:\uff1a\u3001]", re.I)
HEAD_LINE = re.compile(r"^[ \t]*(?:#+[ \t]*(.*)|\*\*([^*]+)\*\*[ \t]*[:\uff1a]?)[ \t]*$")
ITEM_FULL = re.compile(r"(?:Q(?=[0-9]))?([0-9]+)[.)\uff0e\uff09:\uff1a\u3001](?=\s|$)")
FENCE = re.compile(r"^[ \t]*(```|~~~)")
INLINE_CODE = re.compile(r"`[^`]*`")


def is_asked(text):
    """A question (owner-yes-friction): it holds "?" or "\uff1f", or a recommendation marker ("\u5efa\u8bae:" with either
    colon, "\u5efa\u8bae" inside brackets, "Recommended:" / "Recommendation:" or either inside brackets), or it stands under a decide heading."""
    return bool(ASK_MARK.search(text))


HIDE = str.maketrans("?\uff1f:\uff1a", "\x02\x03\x04\x05")
SHOW = str.maketrans({2: "?", 3: "\uff1f", 4: ":", 5: "\uff1a", 6: None})


def message_layout(before):
    """-> (lines, items, owners): the one parser of the assistant message BEFORE for the numbered path.
    lines: [(text, hidden)] of the non-blank lines outside fenced code, marks stripped ("?" ":" inside inline code are
    hidden in HIDDEN, same length). items: [(N, hidden own text)]: an item "N." starts at a line start (after list or
    bold marks) or after a finished sentence, with . ) \uff0e \uff09 : \uff1a \u3001 then a space or the line end;
    its span runs to the next item or a blank line. owners: per line [(from, to, item index or None)]."""
    lines, owners, items, cur, fence, decide = [], [], [], None, False, False
    all_lines = before.splitlines()
    for at, raw in enumerate(all_lines):
        if FENCE.match(raw):
            fence = not fence
            continue
        if fence:
            continue
        head = HEAD_LINE.match(raw)
        if head:     # a "#" heading or a bold label sets the section; only a heading that asks for a decision opens one
            title = head.group(1) if head.group(1) is not None else head.group(2)
            named = bool(DECIDE_HEAD.search(title)) and not negated_head(title)
            if head.group(1) is not None or named:
                decide = named
            elif decide and not ITEM_LIKE.match(title):     # a bold label that is no decide label and no item closes it
                decide = False
        hid = plain(BULLET.sub("", INLINE_CODE.sub(lambda m: m.group().translate(HIDE), raw)))
        if not hid:
            cur = None
            continue
        starts = item_starts(hid, ITEM_FULL)
        segs = []
        if not starts or starts[0][0] > 0:
            segs.append((0, starts[0][0] if starts else len(hid), cur))
        for k, (pos, n) in enumerate(starts):
            end = starts[k + 1][0] if k + 1 < len(starts) else len(hid)
            items.append([int(n), [], decide])
            cur = len(items) - 1
            segs.append((pos, end, cur))
        for x, y, k in segs:
            if k is not None:
                items[k][1].append(hid[x:y])
        lines.append((hid.translate(SHOW), hid))
        owners.append(segs)
    return lines, [(n, (DECIDE_MARK if d else "") + " ".join(t).strip()) for n, t, d in items], owners


def question_units(lines, q):
    """Positions (line, from, line, to) of the whole units equal to Q: a line, a whole sentence (with or without its
    "N."), a run of whole lines."""
    for i, (text, hid) in enumerate(lines):
        if text == q:
            yield i, 0, i, len(text)
        start = 0
        for m in SENTENCE_END.finditer(hid):
            seg = hid[start:m.end()]
            piece = seg.strip()
            a = start + len(seg) - len(seg.lstrip())
            b = a + len(piece)
            if not piece or KEY_TOKEN.fullmatch(piece):
                continue
            start = m.end()
            if text[a:b] == q:
                yield i, a, i, b
            tok = ITEM_FULL.match(piece)
            if tok and piece[tok.end():].strip():
                a2 = b - len(piece[tok.end():].strip())
                if text[a2:b] == q:
                    yield i, a2, i, b
        run = text
        for j in range(i + 1, min(len(lines), i + MAX_SPAN)):
            run += " " + lines[j][0]
            if run == q:
                yield i, 0, j, len(lines[j][0])


def only_item(items, n):
    """decide-reset: the index of the one counting item of the message when N is 1 and no item of the message is numbered
    1 (an answer "1." then means "the only question"); None for any other N, a message with two or more counting items,
    or an item 1."""
    if n != 1 or any(it[0] == n for it in items):
        return None
    asked = [k for k, it in enumerate(items) if is_asked(it[1])]
    return asked[0] if len(asked) == 1 else None


def lone_item(texts, decide, n, prompt, snip, quote):
    """only_item of the decide message, with two more conditions: no assistant record since the owner's last prompt
    holds an asked item 1, and a prompt of several lines has no other line that starts with the item's own number."""
    items = message_layout(texts[decide])[1]
    k = only_item(items, n)
    if k is None:
        return None
    for t in texts:
        if any(it[0] == n and is_asked(it[1]) for it in message_layout(t)[1]):
            return None
    if snip != quote:
        own = items[k][0]
        for line in prompt.splitlines():
            m = item_lead(clean_text(normalise(line)))
            if m and m[0] == own:
                return None
    return k


AUTO = "\x00auto"     # owner-order-multi: no --question; the asked item N is found by its number


def auto_question(question, quote):
    """No --question and a short numbered line "N. <answer>" (dot form): AUTO, the question is item N of the message."""
    if question is None and width(quote) < conf_number("owner_order_min_chars", DEFAULT_MIN_CHARS) \
            and LINE_NUMBER.match(quote):
        return AUTO
    return question


RUN_TOKEN = re.compile(r"\s*([0-9]+)\s?[A-Za-z](?![0-9A-Za-z])(?:[\s,;\u3001/]|-(?=[0-9]))*")


def letter_run(quote):
    """-> (item numbers, rest): the leading run of N-plus-letter tokens ("1A 2B", "1A, 2B", "1A\uff0c2B", "1A-2B", NFKC)
    and the text after it ("- note", "keep the old API ..."); ([], quote) when it does not start with one."""
    text, at, out = unicodedata.normalize("NFKC", quote).replace("\uff0c", ","), 0, []
    while True:
        m = RUN_TOKEN.match(text, at)
        if not m:
            return out, text[at:]
        out.append(int(m.group(1)))
        at = m.end()


def pure_letter_run(quote):
    """True when the whole quote is a run of N-plus-letter tokens, with at most a note after a dash ("1A", "1A 2B - go")."""
    ns, rest = letter_run(quote)
    rest = rest.strip()
    return bool(ns) and (not rest or rest[0] in "-\u2014\u2013:\uff1a")


def long_numbered(quote):
    """The forms a long (20 characters or more) answer is checked by number: "N." and N-plus-letter (the no-dot "N word" form only through long_fallthrough), so the
    position check (his whole numbered line, an asked item N) applies. No word of the answer is read: a long answer is his own
    sentence and its meaning is the main manager's --means (owner 2026-12-22)."""
    return bool(LINE_NUMBER.match(quote) or LETTER_NUMBER.match(unicodedata.normalize("NFKC", quote)))


LETTER_WHY = "the answer chooses option "
DOT_LETTER = re.compile(r"\s*([0-9]+)\s*[.):\u3001\uff0e\uff09\uff1a]\s*([B-Hb-h])(?![0-9A-Za-z])")


def letter_choice(quote, n):
    """owner-answer-letter: the option letter B..H the answer chooses for item N ("1B", "1 B", "1. B", "1C wait", "1A 2B" for
    item 2), else None. A is the recommendation and counts as a yes; a plain ok, 1 \u597d has no letter. Only B-H, so "1 I agree"
    and "1. Do it" are plain words."""
    text = unicodedata.normalize("NFKC", quote)
    at = 0
    while True:
        m = RUN_TOKEN.match(text, at)
        if not m:
            break
        if int(m.group(1)) == n:
            letter = re.search(r"[A-Za-z]", m.group(0).lstrip().lstrip("0123456789")).group(0).upper()
            return letter if "B" <= letter <= "H" else None
        at = m.end()
    d = DOT_LETTER.match(text)
    return d.group(2).upper() if d and int(d.group(1)) == n else None


YES_WORD = r"(?:ok|okay|yes|y|\u597d|\u597d\u7684|\u53ef\u4ee5|\u540c\u610f|\u884c)"
YES_TAIL = r"(?:[\s,]*(?:ya|yah|la|lah|please|thanks|\u5427|\u4e86|\u5566))*[\s]*[.!\u3002\uff01]*"
PLAIN_YES = re.compile(r"\s*([0-9]+)\s*[.):\u3001\uff0e\uff09\uff1a]?\s*" + YES_WORD + YES_TAIL + r"\s*", re.I)
DOT_ANY = re.compile(r"\s*([0-9]+)\s*[.):\u3001\uff0e\uff09\uff1a]\s*([A-Za-z])(?![0-9A-Za-z])(.*)", re.S)
STRAY_LETTER = re.compile(r"(?<![0-9A-Za-z])([B-Hb-h])(?![0-9A-Za-z])")
NOT_YES_WHY = "the answer is not a plain ok or the letter A for item "


def short_yes(quote, n):
    """owner-answer-letter, fail closed: for a short answer, item N is a yes only when its whole answer is the letter A (any
    case, fullwidth ok) or one plain ok word with at most trailing politeness (YES_WORD, YES_TAIL). A note after a dash
    behind a letter run ("1A 2B - go") is not part of any item. -> (yes, the letter chosen or None)."""
    text = unicodedata.normalize("NFKC", quote).strip()
    plain = PLAIN_YES.fullmatch(text)
    if plain:
        return int(plain.group(1)) == n, None
    toks, at = [], 0
    while True:
        m = RUN_TOKEN.match(text, at)
        if not m:
            break
        toks.append((int(m.group(1)), re.search(r"[A-Za-z]", m.group(0).lstrip("0123456789 ")).group(0).upper()))
        at = m.end()
    rest = ""
    if toks:
        rest = text[at:].strip()
    else:
        d = DOT_ANY.match(text)
        if d:
            toks, rest = [(int(d.group(1)), d.group(2).upper())], d.group(3).strip()
    if toks:
        mine = [l for k, l in toks if k == n]
        note = not rest or rest[0] in "-\u2014\u2013:\uff1a"
        if len(mine) == 1 and mine[0] == "A" and note:
            return True, None
        wrong = [l for l in mine if l not in ("A", "I")]     # "1 I agree": the word I is no option letter
        return False, (wrong[0] if wrong else None)
    stray = STRAY_LETTER.search(text)
    return False, stray.group(1).upper() if stray else None


def numbered_verdict(prompt, snip, quote, question, before, records=None, stamps=None):
    """See numbered_verdict_n. A multi answer "1A 2B" is tried token by token: the token whose N equals the question's item
    wins; a question that sits in no token's item is refused (the first token's verdict says why)."""
    if question is not None and question is not AUTO and not LINE_NUMBER.match(quote):
        run = letter_run(quote)[0]
        if len(run) >= 2:
            first = None
            for n in run:
                got = numbered_verdict_n(prompt, snip, quote, question, before, records, stamps, n)
                if got is not None and got[0] == "ok":
                    return got
                if got is not None and got[2] and got[2].startswith((LETTER_WHY, NOT_YES_WHY)):
                    return got     # the question is item N and the letter is not A: that is the cause to show
                first = first or got
            return first
    return numbered_verdict_n(prompt, snip, quote, question, before, records, stamps)


def numbered_verdict_n(prompt, snip, quote, question, before, records=None, stamps=None, force_n=None):
    """owner-answer-letter: numbered_verdict_n_core, then an "ok" whose answer chooses a letter other than A is a "fail"."""
    got = numbered_verdict_n_core(prompt, snip, quote, question, before, records, stamps, force_n)
    if got is None or got[0] != "ok":
        return got
    first = re.match(r"\s*([0-9]+)", unicodedata.normalize("NFKC", quote))
    n = force_n if force_n is not None else (int(first.group(1)) if first else got[1])
    if width(quote) < conf_number("owner_order_min_chars", DEFAULT_MIN_CHARS):
        yes, letter = short_yes(quote, n)     # a short answer: the accept list, nothing else is a yes
    else:
        letter, yes = letter_choice(quote, n), True     # a long answer: only a letter run ("1B ...") is read; its words are --means
    if not yes or letter:
        if letter:
            return "fail", n, "%s%s for item %d: only A or a plain ok approves it (a different letter is a choice, not a yes)" % (
                LETTER_WHY, letter, n), None
        return "fail", n, "%s%d: only A or a plain ok approves it (nothing else counts as a yes)" % (NOT_YES_WHY, n), None
    return got


def numbered_verdict_n_core(prompt, snip, quote, question, before, records=None, stamps=None, force_n=None):
    """The numbered path of a short answer (owner 2026-12-01; position rule owner-order-numbered). -> None when it does
    not apply (no QUESTION, or QUOTE does not start with N then . ) : 、 or their fullwidth forms). Else
    (state, N, why, canonical): "notline" (a longer prompt in which the quote is no whole numbered line, or another
    line of it starts with N: WHY says which), "absent" (the question stands nowhere in BEFORE), "fail" or "ok".
    The claim item is N itself. ok needs all of: SNIP (the owner prompt) is the quote, or the quote is one trimmed
    line of it that no other line starts with N; the question is a whole unit (line, sentence or run of whole lines)
    of BEFORE whose whole position lies inside the span of one item "N." of message_layout (never a substring
    elsewhere), read in the newest assistant record of BEFORE that holds it (RECORDS: the records since the last
    owner prompt); that item holds "?" or "\u5efa\u8bae:" / "Recommendation:"; no second item "N." of the message does."""
    m = LINE_NUMBER.match(quote) if question is not None else None
    nodot = False
    if question is not None and not m:
        m, nodot = NODOT_NUMBER.match(quote), True
    if question is not None and not m:
        # "1A": the number counts, as in "1. A", when the quote is only the tokens ("2A"); with words after it ("4K export ok",
        # "24h delay is fine") it is numbered only when the list has an asked item N, like the no-dot form
        m = LETTER_NUMBER.match(unicodedata.normalize("NFKC", quote))
        nodot = not pure_letter_run(quote)
    if not m:
        return None
    n = int(m.group(1)) if force_n is None else force_n
    # the decide message: the newest assistant record that holds ANY counting numbered item; no fallback to older ones
    texts = list(records) if records else [before]
    decide = len(texts) - 1
    for k in range(len(texts) - 1, -1, -1):
        if any(is_asked(it[1]) for it in message_layout(texts[k])[1]):
            decide = k
            break
    else:     # no counting item anywhere: the newest record with any numbered item gives the real cause
        for k in range(len(texts) - 1, -1, -1):
            if message_layout(texts[k])[1]:
                decide = k
                break
    if nodot and not any(it[0] == n and is_asked(it[1]) for it in message_layout(texts[decide])[1]) \
            and lone_item(texts, decide, n, prompt, snip, quote) is None:
        return None     # "N word" is numbered only when the newest counting list has a counting item N (or the only one)
    if snip != quote:
        lines = [normalise(l) for l in prompt.splitlines()]
        if quote not in lines:
            return "notline", n, None, None
        starts = [item_lead(clean_text(l)) for l in lines]
        if sum(1 for x in starts if x and x[0] == n) != 1:
            return "fail", n, "another line of the prompt also starts with %d" % n, None
    if question is AUTO:     # owner-order-multi: exactly one asked item N since the owner's last prompt, in the decide message
        items = message_layout(texts[decide])[1]
        every = [normalise(it[1].translate(SHOW)) for t in texts for it in message_layout(t)[1]
                 if it[0] == n and is_asked(it[1])]
        mine = [k for k, it in enumerate(items) if it[0] == n and is_asked(it[1])]
        # the same asked item N repeated word for word in later messages is one question (owner-yes-friction)
        if len(mine) == 1 and len(set(every)) == 1:
            return "ok", n, None, items[mine[0]][1].translate(SHOW)
        lone = lone_item(texts, decide, n, prompt, snip, quote)
        if lone is not None:
            return "ok", items[lone][0], None, items[lone][1].translate(SHOW)
        if every and not mine:
            why = "item %d is in an older message: give --question" % n
        elif len(mine) > 1 and len(set(every)) == 1:
            why = "item %d is asked twice in the newest message: give --question" % n
        elif every:
            why = "item %d is asked with different words: give --question" % n
        elif any(it[0] == n for it in items):
            why = "item %d has no '?' or \u5efa\u8bae marker (no question): give --question" % n
        else:
            why = "item %d not found in the newest question message: give --question" % n
        return "fail", n, why, None
    q = plain(question)
    lines, items, owners = message_layout(texts[decide])
    where = []
    seen = False
    for i, a, j, b in question_units(lines, q):
        seen = True
        found = set()
        for l in range(i, j + 1):
            lo = a if l == i else 0
            hi = b if l == j else len(lines[l][0])
            found.update(k for x, y, k in owners[l] if x < hi and y > lo)
        if len(found) == 1 and None not in found:
            where.append(found.pop())
    if not seen:
        if canonical_match(question, texts[decide]) is not None:
            fenced = any(FENCE.match(l) for l in texts[decide].splitlines())
            return "fail", n, "the question stands inside %s" % ("fenced code" if fenced else "code"), None
        if canonical_match(question, "\n".join(texts)) is None:
            return "absent", n, "the question is not in the assistant message before it", None
        if not any(it[0] == n for it in items):
            return "fail", n, 'the newest question list has no "%d." question' % n, None
        at = ""
        if stamps and len(stamps) == len(texts) and stamps[decide] is not None:
            at = " at " + minute_of(stamps[decide])
        return "fail", n, "a newer numbered question list stands in the assistant message" + at, None
    asked = [k for k, it in enumerate(items) if it[0] == n and is_asked(it[1])]
    mine = [k for k in where if items[k][0] == n]
    if mine:
        if len(asked) > 1:
            return "fail", n, 'two "%d." questions in the message before it' % n, None
        for k in mine:
            if k in asked:
                return "ok", n, None, items[k][1].translate(SHOW)
        return "fail", n, "item %d has no '?' or \u5efa\u8bae marker (no question)" % n, None
    lone = lone_item(texts, decide, n, prompt, snip, quote)
    if lone is not None and lone in where:     # decide-reset: "1." answers the one question of the message, whatever its number
        return "ok", items[lone][0], None, items[lone][1].translate(SHOW)
    if where:
        return "fail", n, "the question is item %d, not %d (the answer names item %d)" % (items[where[0]][0], n, n), None
    return "fail", n, 'the question is not a "%d." line of the assistant message before it' % n, None


def closest_item(question, before):
    """The asked item of the assistant text BEFORE that looks most like QUESTION (a fragment of it, a typo), or None."""
    q = plain(question or "")
    items = [it[1].translate(SHOW) for it in message_layout(before)[1] if is_asked(it[1])]
    best, score = None, 0.0
    for text in items:
        cut = plain(text)
        match = difflib.SequenceMatcher(None, q, cut).find_longest_match(0, len(q), 0, len(cut)).size
        ratio = max(match / max(1, len(q)), difflib.SequenceMatcher(None, q, cut).ratio())
        if ratio > score:
            best, score = text, ratio
    return best if score >= 0.3 else None


def missing_prefix(question, before):
    """The "N. " prefix the question lacks when it equals one asked item without it, else "" (owner-yes-multiblock)."""
    q = plain(question or "")
    for it in message_layout(before)[1]:
        if is_asked(it[1]):
            m = re.match(r"\s*(\d+[.)])\s+(.*)", it[1].translate(SHOW), re.S)
            if m and plain(m.group(2)) == q:
                return m.group(1) + " "
    return ""


def echoes_question(text, quote, question, before):
    """owner-yes-friction: a short answer that is the end of a prompt whose other words are only a copy of the question
    (the owner pastes the question line, then types "can proceed"). The copy must be, whole, the unit of BEFORE that
    the question names; any other word before the answer keeps the prompt "longer" ("ok but wait" never passes)."""
    if question is None or not text.endswith(quote):
        return False
    head = text[:len(text) - len(quote)].strip()
    got, asked = canonical_match(head, before) if head else None, canonical_match(question, before)
    return bool(got and asked and got == asked)


def numbered_line_answer(prompt, quote, question, before):
    got = numbered_verdict(prompt, normalise(prompt), quote, question, before)
    return bool(got) and got[0] == "ok"


def written_before(records, stamps, epoch, before):
    """A queued prompt carries the time he typed it but is written when delivered: assistant records written in
    between sit before it in the file. Only the records stamped at or before the prompt's time are "before" it (a
    record with no stamp is dropped). -> (records, stamps, the joined text)."""
    if not records:
        return records, stamps, before
    keep = [k for k, t in enumerate(stamps) if t is not None and t <= epoch]
    records, stamps = [records[k] for k in keep], [stamps[k] for k in keep]
    return records, stamps, "\n".join(records)


ZERO_WIDTH = re.compile("[\u200b-\u200d\ufeff\u2060\ufe0f\u20e3]")
CJK_ORDINAL = "\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341"
ITEM_LEAD = re.compile(r"[\s(\uff08\[\u3010#*_`+>\u2022\u00b7\u25e6\u25aa\u2023-]*(?:(?:q|item|no\.?)\s*)?(?:([0-9]+)(?![0-9])|([" + CJK_ORDINAL + r"])(?=[\u3001.]))"
                       r"[*_`)\]\uff09\u3011]*(?:\s*[.):\u3001\u3002\uff0e\uff1a:,;/\uff0c\uff1b-](?![0-9])|\s+(?=\S)|\s*$|(?=[A-Za-z](?![A-Za-z0-9]))|(?<=[)\]\uff09\u3011]))", re.I)


def clean_text(text):
    """NFKC (circled and fullwidth digits) with zero-width and keycap marks removed."""
    return unicodedata.normalize("NFKC", ZERO_WIDTH.sub("", text))


def item_lead(text):
    """THE number reader. -> (n, the words after the item number, the option letter B-H right after it or None) when TEXT starts
    with an item number in any common form ("(1)", "#1", "**1.**", "Q1.", "item 1:", "1-", "1,", "1/", "3A", "1B", "(1) B",
    one-two-three in CJK), else None. Callers pass clean_text(line)."""
    m = ITEM_LEAD.match(text)
    if not m:
        return None
    n = int(m.group(1)) if m.group(1) else CJK_ORDINAL.index(m.group(2)) + 1
    rest = text[m.end():].lstrip("*_` ").strip()
    lm = re.match(r"([A-Za-z])(?![A-Za-z0-9])", rest)
    letter = lm.group(1).upper() if lm and "B" <= lm.group(1).upper() <= "H" else None
    if letter and rest[:1].islower() and m.end() == m.end(1) and not text[:m.start(1)].strip(" \t*_`+>-"):
        letter = None     # "24h delay": a lower-case unit glued straight to a bare number is no letter ("#1b", "(1)b" are)
    return n, rest, letter


def other_line_starts(prompt, n, skip=None):
    """True when a line of PROMPT other than SKIP starts with item number N, in any form (item_lead)."""
    for line in (prompt or "").splitlines():
        text = normalise(clean_text(line))
        lead = item_lead(text)
        if lead and lead[0] == n and text != skip:
            return True
    return False


def quote_lines(prompt, quote):
    """The cleaned lines of the owner PROMPT that hold the cleaned QUOTE (the quote itself when none does)."""
    lines = [normalise(clean_text(l)) for l in (prompt or "").splitlines()]
    held = [l for l in lines if quote in l]
    return held or [quote]


def long_fallthrough(quote, question, prompt=None):
    """owner-answer-letter: an answer led by an item number in ANY form ("(1)", "#1", "Q1.", "1-", circled, CJK, zero-width
    marks, bullets) that was not read as a verified numbered claim. A SHORT one is a yes only when what follows the number is
    A or one plain ok word (short_yes); a letter B-H right after the number is refused naming it; the answer's number must be
    the numbered question's; the quote must be his WHOLE line and no other line may start with the same number. No word of a
    long answer is read. -> (n, reason) or None."""
    quote = normalise(clean_text(quote))
    lead = item_lead(quote)
    if not lead:
        return None
    n = lead[0]
    asked = item_lead(clean_text(question or "").lstrip())
    long_quote = width(quote) >= conf_number("owner_order_min_chars", DEFAULT_MIN_CHARS)
    if asked and asked[0] != n:     # the question is numbered and the answer is for another number: nothing is asked
        return n, "%d: this question asks item %d, not item %d" % (n, asked[0], n)
    if lead[2]:
        return n, "%d: the answer chooses option %s; only A or a plain ok approves it (a different letter is a choice, not a yes)" % (n, lead[2])
    if width(quote) < conf_number("owner_order_min_chars", DEFAULT_MIN_CHARS) \
            and not (not asked and (NODOT_NUMBER.match(quote) or LETTER_NUMBER.match(quote) or lead[1][:1].isdigit())):
        # only under an unnumbered question can a number-led quote be a plain answer ("4K export ok", "2 more days"); under a
        # numbered one it always follows short_yes ("1 2 ok" is no run of items)
        yes, letter = short_yes("%d. %s" % (n, lead[1]), n)
        if not yes or letter:
            return n, "%d: only A or a plain ok approves it%s" % (n, " (option %s is a choice, not a yes)" % letter if letter else " (nothing else counts as a yes)")
    for line in quote_lines(prompt, quote) if long_quote else ():     # a short quote inside a longer prompt is refused as a whole prompt
        if line != quote:
            return n, "%d: the quote is only part of his line; it must be his whole numbered line" % n
    if long_quote and prompt and other_line_starts(prompt, n, skip=quote):
        return n, "%d: another line of his prompt also starts with %d" % (n, n)
    return None


def numbered_claim(prompt, snip, quote, question, before, kind, records, stamps=None):
    """-> (kind, cause or None, claim) for an owner hit on the numbered path; claim = (canonical text, item id) or None."""
    got = numbered_verdict(prompt, snip, quote, question, before, records, stamps)
    if got is None:     # not numbered (the no-dot form with no counting item N): a plain answer, whole prompt only
        return ("longer" if snip != quote and numbered_start(quote) else kind), None, None
    state, n, why, canon = got
    if state == "ok":
        return kind, None, (canon, str(n))
    if state == "notline":
        return "longer", None, None
    if state == "absent" and snip == quote:
        return kind, None, "unasked"
    return "longer", (n, why), None


_C_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def local_epoch(text, fmt):
    """Local epoch of `text`. The ps start form ("%a %b %d %H:%M:%S %Y") is the C-locale one the registry stores:
    its names are read as English whatever the process locale."""
    try:
        text = text.strip()
        if "%b" in fmt:
            m = re.match(r"^[A-Za-z]{3} ([A-Za-z]{3}) +(\d+) (\d+:\d+:\d+) (\d+)$", text)
            if not m or m.group(1) not in _C_MONTHS:
                return None
            text = "%s %d %s %s" % (m.group(4), _C_MONTHS.index(m.group(1)) + 1, m.group(2), m.group(3))
            fmt = "%Y %m %d %H:%M:%S"
        return time.mktime(time.strptime(text, fmt))
    except Exception:
        return None


def ceo_pid(state):
    """(pid, earliest epoch) of the live registered CEO, or None. Reads the registry only when its file exists, once
    per run. A record counts only at or after the CEO process start and at or after the assignment."""
    if not state:
        found = None
        if os.path.isfile(os.path.join(os.path.expanduser("~"), ".auto-pipeline", "ceo.json")):
            try:
                import agent_ceo_registry
                live = agent_ceo_registry.live_ceo()
                if live:
                    started = local_epoch(live.get("pid_start") or "", "%a %b %d %H:%M:%S %Y")
                    assigned = local_epoch(live.get("assigned") or "", "%Y-%m-%d %H:%M")
                    if started is not None and assigned is not None:
                        found = (live.get("pid"), max(started, assigned))
            except Exception:
                found = None
        state.append(found)
    return state[0]


def ceo_body(obj, state):
    """The words of a cross-session message the harness attests as sent by the live CEO (origin.body), else None."""
    origin = obj.get("origin")
    if obj.get("type") != "user" or not isinstance(origin, dict) or origin.get("kind") != "peer":
        return None
    if flag(obj, "isSidechain") or origin.get("verifiedLocal") is not True or origin.get("handback"):
        return None
    pid, body = origin.get("verifiedPeerPid"), origin.get("body")
    if not isinstance(pid, int) or isinstance(pid, bool) or not isinstance(body, str):
        return None
    live = ceo_pid(state)
    if live is None or live[0] != pid:
        return None
    stamp = parse_ts(obj.get("timestamp") or "")
    return body if stamp is not None and stamp >= live[1] else None


def chain_before(entries, parents, obj):
    """owner-order-resubmit: -> (texts, stamps) of the assistant records on the parentUuid chain of the prompt OBJ
    since the last prompt on that chain; None when the record carries no usable chain (file order then).
    A prompt that is not on the chain (abandoned, edited or rewound sibling) closes nothing."""
    cur = obj.get("parentUuid")
    if not isinstance(cur, str) or cur not in parents:
        return None
    anc = set()
    while isinstance(cur, str) and cur and cur not in anc:
        anc.add(cur)
        cur = parents.get(cur)
    texts, stamps = [], []
    for kind, uuid, text, stamp in entries:
        if uuid not in anc:
            continue
        if kind == "c":
            texts, stamps = [], []
        else:
            texts.append(text)
            stamps.append(stamp)
    return texts, stamps


def replaced_by(prompts, parents, idx, obj):
    """owner-order-resubmit: the epoch of a LATER owner prompt that forked from the same point as the prompt OBJ
    (its chain, over logicalParentUuid, meets OBJ's chain but does not hold OBJ): the owner abandoned, edited or rewound OBJ; None when it stands."""
    mine, parent = obj.get("uuid"), obj.get("parentUuid")
    if not isinstance(mine, str) or not isinstance(parent, str) or parent not in parents:
        return None
    def walk(start):
        seen, cur = set(), start
        while isinstance(cur, str) and cur and cur not in seen:
            seen.add(cur)
            cur = parents.get(cur)
        return seen
    own = walk(parent)
    for j, uuid, up, epoch in prompts:
        if j <= idx or uuid == mine or not isinstance(up, str) or up not in parents:
            continue
        anc = walk(up)
        if anc & own and mine not in anc:     # the same conversation tree, and this prompt is not on its way
            return epoch
    return None


def search(repo, quote, hours, whole=False, question=None, ceo_only=False):
    """-> (owner matches in window, owner matches older, other hits, folders).

    whole: only a prompt that equals the quote counts as an owner match; a longer owner prompt
    holding it goes to others as kind "longer"."""
    now = time.time()
    cutoff = now - hours * 3600
    folders = project_folders(repo)
    files = []
    for d in folders:
        for p in glob.glob(os.path.join(glob.escape(d), "*.jsonl")):
            try:
                if os.path.isfile(p) and os.stat(p).st_mtime >= cutoff:
                    files.append((os.stat(p).st_mtime, p))
            except OSError:
                pass
    files.sort(reverse=True)
    owner_in, owner_old, others = {}, [], []
    unasked = []
    ceo_state = []
    for mtime, path in files:
        try:
            fh = open(path, "r", encoding="utf-8", errors="replace")
        except OSError:
            continue
        pending, pending_t = [], []
        parents, entries, prompts, objs = {}, [], [], []
        caveat = False
        with fh:
            for raw in fh:
                try:
                    objs.append(json.loads(raw))
                except Exception:
                    objs.append(None)
            for n, obj in enumerate(objs):
                if isinstance(obj, dict) and isinstance(obj.get("uuid"), str):
                    parents[obj["uuid"]] = obj.get("parentUuid") or obj.get("logicalParentUuid")
                    if obj.get("type") == "user" and base_kind(obj, content_parts(obj.get("message"))[2]) is None:
                        prompts.append((n, obj["uuid"], obj.get("parentUuid"), parse_ts(obj.get("timestamp") or "")))
            for idx, obj in enumerate(objs):
                if obj is None:
                    continue
                if not isinstance(obj, dict) or obj.get("type") not in ("user", "assistant", "attachment"):
                    continue
                queued = queued_prompt(obj) if obj.get("type") == "attachment" else None
                if obj.get("type") == "attachment" and queued is None:
                    caveat = False
                    continue
                cbody = None if queued is not None else ceo_body(obj, ceo_state)
                if queued is not None:
                    text, results, has_result = queued, "", False
                elif cbody is not None:
                    text, results, has_result = cbody, "", False
                else:
                    text, results, has_result = content_parts(obj.get("message"))
                skip, caveat = local_state(obj, text, has_result, caveat)
                if skip:
                    continue
                before = ""
                records, stamps = [], []
                args = None if (queued is not None or cbody is not None) else command_args(obj, has_result, text)
                if obj.get("type") == "assistant":
                    pending.append(text)
                    pending_t.append(parse_ts(obj.get("timestamp") or ""))
                    entries.append(("a", obj.get("uuid"), text, pending_t[-1]))
                elif queued is not None or args is not None or base_kind(obj, has_result) is None:
                    chained = chain_before(entries, parents, obj)
                    if chained is not None:
                        pending, pending_t = chained
                    before = "\n".join(pending)
                    records, stamps, pending, pending_t = pending, pending_t, [], []
                    entries.append(("c", obj.get("uuid"), "", None))
                elif cbody is not None:     # ceo-relay-letter: the question a CEO answer follows; his message does not consume it
                    chained = chain_before(entries, parents, obj)
                    cpend, cstamp = (pending, pending_t) if chained is None else chained
                    before, records, stamps = "\n".join(cpend), list(cpend), list(cstamp)
                    if question is not None and item_lead(clean_text(question).lstrip()):
                        pending, pending_t = [], []
                        entries.append(("c", obj.get("uuid"), "", None))     # a relayed answer to a numbered question closes it like an owner prompt
                epoch = parse_ts(obj.get("timestamp") or "")
                if epoch is None or epoch > now + 60:
                    continue
                records, stamps, before = written_before(records, stamps, epoch, before)
                full = normalise(text + "\n" + results)
                if find_quote(full, quote) < 0:
                    continue
                kind = None if (args is not None or queued is not None) else base_kind(obj, has_result)
                if cbody is not None:
                    kind = "ceo"
                cause = None
                snip_text = full
                prompt = text if args is None else args
                if args is not None and find_quote(normalise(args), quote) < 0:
                    kind = "other"
                relayed = False     # ceo-relay-letter: a CEO answer to a NUMBERED question takes the owner path below
                if kind == "ceo":
                    snip_text = normalise(cbody)
                    if whole and snip_text != quote:
                        kind = "longer"
                    elif question is not None and item_lead(clean_text(question).lstrip()):
                        kind, relayed, cut2 = "owner", True, cbody
                if kind is None:
                    cut = cut_pasted(prompt)
                    cut2 = cut_injected(cut)
                    stray = "<pasted_content" in cut or "</pasted_content>" in cut
                    if agent_typed(cut) or agent_typed(cut2):
                        kind = "agent-typed"
                    elif injected_whole(cut2):
                        kind = "injected"
                    elif not stray and find_quote(normalise(cut2), quote) >= 0:
                        kind, snip_text = "owner", normalise(cut2)
                    elif not stray and find_quote(normalise(cut), quote) >= 0:
                        kind = "injected"
                    else:
                        kind = "pasted"
                if ceo_only and kind != "ceo":
                    continue
                hit = (epoch, mtime, path, snippet(snip_text, quote), record_id(obj), None, None)
                if kind == "owner" and queued is None and cbody is None:
                    rep = replaced_by(prompts, parents, idx, obj)
                    if rep is not None:     # fail closed: a prompt the owner replaced is no answer
                        others.append(("replaced",) + hit[:5] + (rep, None))
                        continue
                claim = None
                cq = cp = cs = None
                if kind == "owner":     # ONE cleaned text for every number/letter check
                    cq, cp, cs = normalise(clean_text(quote)), clean_text(cut2), normalise(clean_text(snip_text))
                if kind == "owner" and whole:
                    if question is not None and numbered_start(cq):
                        kind, cause, claim = numbered_claim(cp, cs, cq, question, before, kind, records, stamps)
                    elif snip_text != quote and not echoes_question(snip_text, quote, question, before):
                        kind = "longer"
                elif kind == "owner" and question is not None and long_numbered(cq) \
                        and (cs == cq or cq in quote_lines(cp, cq)):
                    kind, cause, claim = numbered_claim(cp, cs, cq, question, before, kind, records, stamps)   # a long numbered answer too
                if kind in ("owner", "longer") and question is not None and not isinstance(claim, tuple) and claim != "unasked":
                    cause = cause or long_fallthrough(cq, question, cp)
                    if cause:
                        kind = "longer"
                if kind == "longer" and cause:
                    hit = hit[:5] + (cause, quote)
                if kind == "owner" and question is not None:
                    got = None if claim == "unasked" else (claim or canonical_match(question, before))
                    if got is None:
                        unasked.append(hit[:5] + (None, None, closest_item(question, before), missing_prefix(question, before)))
                        continue
                    hit = hit[:5] + got
                if kind == "ceo" or (relayed and kind == "owner"):
                    hit, kind = hit[:3] + (snippet(snip_text, quote),) + hit[4:] + (True,), "owner"
                if kind == "owner":
                    if epoch >= cutoff:
                        key = minute_of(epoch)
                        old = owner_in.get(key)
                        if old is None or mtime > old[1]:
                            owner_in[key] = hit
                    else:
                        owner_old.append(hit)
                else:
                    others.append((kind,) + hit)
    inside = sorted(owner_in.values(), key=lambda h: (h[0], h[1]), reverse=True)
    return inside, owner_old, others, folders, unasked


def article(kinds):
    return "an" if kinds[0][0] in "aeiou" else "a"


NOT_FOUND = "not found (paraphrased, or typed on another machine?)"


def retention_note():
    """The retention line (cleanupPeriodDays): a missing transcript may simply be deleted by Claude Code."""
    try:
        import agent_retention
        return agent_retention.line()
    except Exception:
        return ""


def retention_tail():
    note = retention_note()
    return "; " + note if note else ""


def reason(unasked, owner_old, others, folders, repo, hours, not_found=NOT_FOUND):
    longer = [o for o in others if o[0] == "longer"]
    others = [o for o in others if o[0] != "longer"]
    if not folders:
        homes = ", ".join(shown(h) for h in config_homes())
        return "no transcript for %s on this machine (looked in: %s)%s" % (repo, homes, retention_tail())
    replaced = [o for o in others if o[0] == "replaced"]
    if replaced and not unasked:
        newest = max(replaced, key=lambda o: o[1])
        return ("the owner prompt at %s was replaced by a later prompt at %s: it counts as nothing"
                % (minute_of(newest[1]), minute_of(newest[6])))
    if unasked:
        near = unasked[-1][7] if len(unasked[-1]) > 7 else None
        if near:
            lead = unasked[-1][8] if len(unasked[-1]) > 8 else ""
            if lead:    # owner-yes-multiblock: the whole item is meant, with its "N. "; nothing is matched without it
                return ("the question is not in the assistant message before that prompt: --question needs its number "
                        'prefix "%s" (the whole item); the item is: %s' % (lead, near))
            return ("the question is not in the assistant message before that prompt: "
                    "--question matches no whole item; the closest is: " + near)
        return "the question is not in the assistant message before that prompt"
    if owner_old:
        newest = max(owner_old, key=lambda h: h[0])
        return "older than %dh (newest %s)" % (hours, minute_of(newest[0]))
    failed = [o for o in longer if o[6]]
    if failed:
        newest = max(failed, key=lambda o: o[1])
        return '"%s" is numbered line %d of the owner prompt at %s, but %s' % (
            newest[7], newest[6][0], minute_of(newest[1]), newest[6][1])
    if longer:
        return "the quote is only part of a longer owner prompt; a short answer must be a whole prompt"
    if others:
        kinds = [k for k in KIND_ORDER if any(o[0] == k for o in others)]
        newest = max(others, key=lambda o: (o[1], o[2]))
        return "only in %s %s line (%s %s)" % (article(kinds), ", ".join(kinds),
                                              shown(newest[3]), minute_of(newest[1]))
    return not_found + retention_tail() if not_found == NOT_FOUND else not_found


# ------------------------------------------------------------------ args

def parse_args(argv, allowed):
    opts = {}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a not in allowed:
            raise Usage("unknown option: %s" % a)
        if a in opts:
            raise Usage("%s given twice" % a)
        if i + 1 >= len(argv):
            raise Usage("missing value for %s" % a)
        opts[a] = argv[i + 1]
        i += 2
    return opts


def parse_time(value):
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", value)
    if m:
        if int(m.group(1)) < 24 and int(m.group(2)) < 60:
            return ("clock", "%02d:%s" % (int(m.group(1)), m.group(2)))
        raise Usage("bad --time: %s" % value)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", value):
        try:
            datetime.datetime.strptime(value, "%Y-%m-%d %H:%M")
            return ("full", value)
        except ValueError:
            pass
    raise Usage("bad --time: %s (use HH:MM or \"YYYY-MM-DD HH:MM\")" % value)


def get_quote(opts):
    if "--quote" not in opts:
        raise Usage("missing --quote")
    quote = normalise(opts["--quote"])
    if not quote:
        raise Usage("--quote is empty")
    return quote


def short_hint():
    return 'a short answer needs --question "<the question it answered>"'


def get_question(opts):
    if "--question" not in opts:
        return None
    question = normalise(opts["--question"])
    if not question:
        raise Usage("--question is empty")
    return question


ACTION_ANSWER = re.compile(r"[\s(（\[【#*_`>-]*(?:TD\s?|td\s?|Td\s?|tD\s?|A\s?|a)[0-9]{1,2}(?![0-9A-Za-z])")
ACTION_WHY = ("the quote starts with TD<n> (or the old A<n>): it answers an item of the you-need-to-do section, never a decide question "
              "(decide items are numbered 1, 2 ...)")


def action_answer(quote, question):
    """youdo-prefix (owner 2026-12-17): "TD1 done" / "TD1 ok" is the answer to action TD1 (also "td 1 done", fullwidth "ＴＤ１"; the old "A1 done" still counts, same index).
    A TD1-led (or A1-led) quote that names a question is never read as a yes to it, short or long (never decide item 1). A 3-digit
    "TD100 ok" / "A100 ok" is no action number and passes."""
    return question is not None and bool(ACTION_ANSWER.match(unicodedata.normalize("NFKC", quote)))


def run_common(repo, quote, question=None):
    if action_answer(quote, question):
        return None, ACTION_WHY
    hours = conf_number("owner_order_hours", DEFAULT_HOURS)
    min_chars = conf_number("owner_order_min_chars", DEFAULT_MIN_CHARS)
    w = width(quote)
    short = w < min_chars
    if short and question is None:
        too_short = "quote too short (%d < %d): %s" % (w, min_chars, short_hint())
        if os.path.isfile(os.path.join(os.path.expanduser("~"), ".auto-pipeline", "ceo.json")):
            inside = search(repo, quote, hours, whole=True, ceo_only=True)[0]
            if inside:
                return inside, None
        return None, too_short
    inside, old, others, folders, unasked = search(repo, quote, hours, whole=short, question=question)
    if inside:
        return inside, None
    return None, reason(unasked, old, others, folders, repo, hours)


# ------------------------------------------------------------------ Leader's transcript

INJECTED_FIRST = ("<system-reminder", "<task-notification", "<local-command-", "<command-")
IMAGE_MARK = re.compile(r"\[Image #\d+\]")
LEADER_SOURCES = ("sdk", "typed", "queued")
WHY_C = ("his words cannot be told from the text Orca put into this prompt; "
         "he says it again in a new message or in the repo session")
WHY_BAD = "the last paragraph of that prompt is not his (a fence left open, or it starts with '[' or '>>>')"
WHY_TEXT = ("the quote is only in text Orca put into that prompt "
            "(a note, a fenced block or an earlier paragraph)")


def leader_kind(obj, has_result):
    """The record kind in Leader's chat; None for a candidate (his prompt may be in it)."""
    if obj.get("type") == "assistant":
        return "assistant"
    if "toolUseResult" in obj or has_result:
        return "tool_result"
    if flag(obj, "isMeta"):
        return "meta"
    if flag(obj, "isCompactSummary"):
        return "compact summary"
    origin = obj.get("origin")
    okind = origin.get("kind") if isinstance(origin, dict) else None
    if okind == "peer":
        return "peer"
    if okind == "task-notification":
        return "task notification"
    if obj.get("promptSource") == "system":
        return "system"
    source = obj.get("promptSource")
    if flag(obj, "isSidechain") or source not in LEADER_SOURCES:
        return "other"
    human = isinstance(origin, dict) and okind == "human"
    if source == "sdk":
        if "origin" in obj and not human:
            return "other"
    elif not human:
        return "other"
    return None


def is_header(line):
    return (line.startswith("[") and line.rstrip().endswith("]") and not IMAGE_MARK.match(line)
            and not AGENT_HEADER.search(line))


def his_part(text):
    """-> (state, his text): state "a" or "b" (his part found), "c" (cannot be told) or "bad"."""
    lines = text.split("\n")
    fence = [False] * len(lines)
    open_fence, unbalanced, any_mark = False, False, False
    for n, line in enumerate(lines):
        mark = line.rstrip()
        if mark == "<<<" and not open_fence:
            open_fence, any_mark = True, True
        elif mark == ">>>":
            any_mark = True
            if open_fence:
                open_fence = False
            else:
                unbalanced = True
        elif is_header(line):
            any_mark = True
        fence[n] = open_fence
    if not any_mark:
        return "a", text
    if unbalanced or open_fence:
        return "bad", ""
    blanks = [n for n, line in enumerate(lines) if not line.strip() and not fence[n]]
    if not blanks:
        return "bad", ""
    last = blanks[-1]
    j = last
    while j >= 0 and not lines[j].strip():
        j -= 1
    if j < 0 or not (lines[j].rstrip() == ">>>" or is_header(lines[j])):
        return "c", ""
    his = "\n".join(lines[last + 1:]).strip()
    if (not his or his.startswith("[")
            or any(l.rstrip() in ("<<<", ">>>") or is_header(l) for l in his.split("\n"))):
        return "bad", ""
    return "b", his


def scan_leader(fh, mtime, path, quote, now, cutoff, whole, question, acc):
    """Sort every record of Leader's transcript that holds QUOTE into ACC (owner_in by minute, owner_old,
    others, unasked, orca). -> (non-blank lines, lines that are JSON objects)."""
    owner_in, owner_old, others, unasked, orca = acc
    pending, pending_t = [], []
    caveat = False
    seen = objects = 0
    for raw in fh:
        if not raw.strip():
            continue
        seen += 1
        try:
            obj = json.loads(raw)
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        objects += 1
        if obj.get("type") not in ("user", "assistant"):
            continue
        text, results, has_result = content_parts(obj.get("message"))
        skip, caveat = local_state(obj, text, has_result, caveat)
        if skip:
            continue
        kind = leader_kind(obj, has_result)
        before = ""
        records, stamps = [], []
        if obj.get("type") == "assistant":
            pending.append(text)
            pending_t.append(parse_ts(obj.get("timestamp") or ""))
        elif kind is None:
            before = "\n".join(pending)
            records, stamps, pending, pending_t = pending, pending_t, [], []
        epoch = parse_ts(obj.get("timestamp") or "")
        if epoch is None or epoch > now + 60:
            continue
        records, stamps, before = written_before(records, stamps, epoch, before)
        if find_quote(normalise(text + "\n" + results), quote) < 0:
            continue
        hit = (epoch, mtime, path, "", record_id(obj), None, None)
        cause = None
        if kind is not None:
            others.append((kind,) + hit)
            continue
        if text.lstrip().startswith(INJECTED_FIRST):
            others.append(("injected",) + hit)
            continue
        if agent_typed(cut_injected(cut_pasted(text))):
            others.append(("agent-typed",) + hit)
            continue
        state, his = his_part(text)
        if state in ("c", "bad"):
            orca.append((state,) + hit)
            continue
        cut1 = cut_pasted(his)
        cut = cut_injected(cut1)
        if agent_typed(cut):
            kind = "agent-typed"
        elif injected_whole(cut):
            kind = "injected"
        else:
            cut_norm = normalise(cut)
            if "</pasted_content>" not in cut and find_quote(cut_norm, quote) >= 0:
                kind = "owner"
            elif find_quote(normalise(cut1), quote) >= 0:
                kind = "injected"
            elif find_quote(normalise(his), quote) >= 0:
                kind = "pasted"
            else:
                orca.append(("text",) + hit)
                continue
        claim = None
        cq = cp = cs = None
        if kind == "owner":     # ONE cleaned text for every number/letter check
            cq, cp, cs = normalise(clean_text(quote)), clean_text(cut), normalise(clean_text(cut_norm))
        if kind == "owner" and whole:
            if question is not None and numbered_start(cq):
                kind, cause, claim = numbered_claim(cp, cs, cq, question, before, kind, records, stamps)
            elif cut_norm != quote:
                kind = "longer"
        elif kind == "owner" and question is not None and long_numbered(cq) \
                and (cs == cq or cq in quote_lines(cp, cq)):
            kind, cause, claim = numbered_claim(cp, cs, cq, question, before, kind, records, stamps)   # a long numbered answer too
        if kind in ("owner", "longer") and question is not None and not isinstance(claim, tuple) and claim != "unasked":
            cause = cause or long_fallthrough(cq, question, cp)
            if cause:
                kind = "longer"
        if kind == "longer" and cause:
            hit = hit[:5] + (cause, quote)
        if kind == "owner" and question is not None:
            got = None if claim == "unasked" else (claim or canonical_match(question, before))
            if got is None:
                unasked.append(hit[:5] + (None, None, closest_item(question, before), missing_prefix(question, before)))
                continue
            hit = hit[:5] + got
        if kind == "owner":
            if epoch >= cutoff:
                key = minute_of(epoch)
                old = owner_in.get(key)
                if old is None or mtime > old[1]:
                    owner_in[key] = hit
            else:
                owner_old.append(hit)
        else:
            others.append((kind,) + hit)
    return seen, objects


def leader_reason(acc, folder, real, hours):
    owner_in, owner_old, others, unasked, orca = acc
    not_found = "no such prompt in Leader's transcript"
    longer_only = any(o[0] == "longer" for o in others) and all(o[0] == "longer" for o in others)
    if orca and not unasked and not owner_old and not longer_only:
        newest = max(orca, key=lambda o: o[1])
        return {"c": WHY_C, "bad": WHY_BAD}.get(newest[0], WHY_TEXT)
    return reason(unasked, owner_old, others, [folder], real, hours, not_found=not_found)


def leader_folder():
    """The Leader transcript folder from Configure only (never the env, never a default); "" = not set."""
    try:
        import agent_conf
        options, _ = agent_conf._read_options(os.environ)
        value, why = agent_conf._check(agent_conf.BY_KEY[LEADER_KEY], options.get(LEADER_KEY, ""))
    except Exception:
        return ""
    if why or not isinstance(value, str):
        return ""
    return os.path.expanduser(value) if value else ""


def leader_time(value):
    if re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", value):
        try:
            datetime.datetime.strptime(value, "%Y-%m-%d %H:%M")
            return value
        except ValueError:
            pass
    raise Usage("bad --time: %s (use \"YYYY-MM-DD HH:MM\")" % value)


def verify_leader(opts):
    """verify --relayed-by-leader <file> --quote ... --time ...: the quote in Leader's transcript."""
    if "--repo" in opts or "--machine" in opts:
        raise Usage("--relayed-by-leader does not go with --repo or --machine")
    path = opts["--relayed-by-leader"]
    if "--time" not in opts:
        raise Usage("missing --time")
    when = leader_time(opts["--time"])
    if not path or "\n" in path or "\r" in path or not os.path.expanduser(path).startswith("/"):
        raise Usage("--relayed-by-leader needs the absolute path of one transcript file")
    quote = get_quote(opts)
    question = auto_question(get_question(opts), quote)
    pre = "OWNER ORDER not verified: "
    if action_answer(quote, question):
        print(pre + ACTION_WHY)
        return 1
    given = shown(os.path.expanduser(path))
    folder = leader_folder()
    if not folder:
        print(pre + "no Leader folder is set (Configure: Approval: Leader transcript folder)")
        return 1
    try:
        folder_real = os.path.realpath(folder)
        if not os.path.isdir(folder_real):
            print("%sthe Leader folder is not a folder: %s" % (pre, shown(folder)))
            return 1
        real = os.path.realpath(os.path.expanduser(path))
        if (os.path.dirname(real) != folder_real or not real.endswith(".jsonl")
                or (os.path.lexists(real) and not os.path.isfile(real))):
            print("%snot Leader's transcript: %s" % (pre, given))
            return 1
    except (OSError, ValueError):
        print("%sthe transcript cannot be read: %s" % (pre, given))
        return 1
    limit = conf_number("leader_transcript_max_mb", 200)
    hours = conf_number("owner_order_hours", DEFAULT_HOURS)
    min_chars = conf_number("owner_order_min_chars", DEFAULT_MIN_CHARS)
    acc = ({}, [], [], [], [])
    short = width(quote) < min_chars
    try:
        with open(real, "r", encoding="utf-8", errors="replace") as fh:
            info = os.fstat(fh.fileno())
            if info.st_size > limit * 1024 * 1024:
                print("%sthe transcript is larger than %d MB: %s" % (pre, limit, shown(real)))
                return 1
            if info.st_size == 0:
                seen = objects = 0
            else:
                now = time.time()
                seen, objects = scan_leader(fh, info.st_mtime, real, quote, now, now - hours * 3600,
                                          short, question, acc)
    except (OSError, UnicodeError, ValueError):
        print("%sthe transcript cannot be read: %s" % (pre, given))
        return 1
    if not seen:
        print("%sthe transcript is empty: %s" % (pre, given))
        return 1
    if not objects:
        print("%sthe transcript is not JSON lines: %s" % (pre, given))
        return 1
    if short and question is None:
        print("%squote too short (%d < %d): %s" % (pre, width(quote), min_chars, short_hint()))
        return 1
    owner_in = acc[0]
    inside = sorted(owner_in.values(), key=lambda h: (h[0], h[1]), reverse=True)
    if inside:
        kept = [h for h in inside if minute_of(h[0]) == when]
        if not kept:
            print("%sthe time does not match (the prompt is at %s)" % (
                pre, ", ".join(minute_of(h[0]) for h in inside)))
            return 1
        print("OWNER ORDER verified %s %s" % (shown(real), minute_of(kept[0][0])))
        print('match: "%s"' % quote)
        if "--with-id" in opts:
            print("prompt: %s" % kept[0][4])
            if kept[0][5]:
                print("canonical: %s" % kept[0][5])
                print("item: %s" % kept[0][6])
        if question is not None and question is not AUTO:
            print('question: "%s"' % question)
        return 0
    print(pre + leader_reason(acc, folder_real, real, hours))
    return 1


def verify(argv):
    opts = parse_args(argv, ("--repo", "--quote", "--time", "--machine", "--question", "--relayed-by-leader", "--with-id", "--session"))
    if "--relayed-by-leader" in opts:
        return verify_leader(opts)
    if "--repo" not in opts:
        raise Usage("missing --repo")
    if not os.path.expanduser(opts["--repo"]).startswith("/"):
        raise Usage("--repo must be an absolute folder")
    quote = get_quote(opts)
    question = auto_question(get_question(opts), quote)
    when = parse_time(opts["--time"]) if "--time" in opts else None
    pre = "OWNER ORDER not verified: "
    if "--machine" in opts and opts["--machine"] != machine_name():
        print("%ssender on another machine (%s, this is %s)" % (pre, opts["--machine"], machine_name()))
        return 1
    repo = clean_repo(opts["--repo"])
    inside, why = run_common(repo, quote, question)
    if inside is None:
        print(pre + why)
        return 1
    if "--session" in opts:     # only this session's own transcript counts (<session id>.jsonl)
        mine = [h for h in inside if os.path.basename(str(h[2])) == opts["--session"] + ".jsonl"]
        if not mine:
            print("%sthe words are not in this session's own transcript (session %s)" % (pre, opts["--session"]))
            return 1
        inside = mine
    if when:
        kept = [h for h in inside if (minute_of(h[0]) if when[0] == "full" else minute_of(h[0])[11:]) == when[1]]
        if not kept:
            print("%sno owner prompt at %s (found at %s)" % (
                pre, opts["--time"], ", ".join(minute_of(h[0]) for h in inside)))
            return 1
        inside = kept
    if len(inside) > 1:
        print(pre + "several owner prompts hold the quote, pass --time")
        for h in inside:
            print('  %s %s "%s"' % (shown(h[2]), minute_of(h[0]), h[3]))
        return 1
    h = inside[0]
    print("OWNER ORDER verified %s %s" % (shown(h[2]), minute_of(h[0])))
    print('match: "%s"' % h[3])
    if len(h) > 7 and h[7]:
        print("by: CEO order (owner words)")
    if "--with-id" in opts:
        print("prompt: %s" % h[4])
        if h[5]:
            print("canonical: %s" % h[5])
            print("item: %s" % h[6])
    if question is not None and question is not AUTO:
        print('question: "%s"' % question)
    return 0


def git_toplevel(folder):
    try:
        out = subprocess.run(["git", "-C", folder, "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True, timeout=10).stdout.strip()
        return out or folder
    except Exception:
        return folder


def model_effort(pid):
    try:
        import agent_conf
        line = agent_conf._you_cli("main_manager", pid)
        m = re.match(r"YOU: (\S+) (\S+) ", line)
        if m:
            return m.group(1), m.group(2)
    except Exception:
        pass
    return "unknown", "unknown"


def line_cmd(cwd, pid, argv):
    opts = parse_args(argv, ("--quote", "--repo", "--question"))
    quote = get_quote(opts)
    question = auto_question(get_question(opts), quote)
    repo = (clean_repo(os.path.abspath(os.path.expanduser(opts["--repo"])))
            if "--repo" in opts else git_toplevel(cwd))
    inside, why = run_common(repo, quote, question)
    if inside is None:
        print("OWNER ORDER not found: " + why)
        return 1
    minute = minute_of(inside[0][0])
    machine = machine_name()
    model, effort = model_effort(pid)
    print("OWNER ORDER [%s %s] repo %s · machine %s · typed %s" % (model, effort, repo, machine, minute))
    print('"%s"' % quote)
    if question is not None and question is not AUTO:
        print('question: "%s"' % question)
    extra = " --question " + shlex.quote(question) if question not in (None, AUTO) else ""
    print("check: agent-owner-order.sh verify --repo %s --machine %s --time %s --quote %s%s" % (
        shlex.quote(repo), shlex.quote(machine), shlex.quote(minute), shlex.quote(quote), extra))
    return 0


CLEAR_TEXTS = ("AUTO CLEAR:", "/clear", "/goal ", "CLEARED:")


def session_transcripts(repo, session):
    """The transcript files <session>.jsonl of a repo: its project folders, else every project folder (F9)."""
    wanted = session + ".jsonl"
    folders = project_folders(repo)
    if not any(os.path.isfile(os.path.join(d, wanted)) for d in folders):
        # a session started in a subfolder lives in another project folder: look in every one (F9)
        for home in config_homes():
            folders += [os.path.dirname(x) for x in
                        glob.glob(os.path.join(glob.escape(home), "projects", "*", glob.escape(wanted)))]
    return [os.path.join(d, wanted) for d in folders]


def goal_open(cwd, argv):
    """goal-open --session <id> [--repo <folder>]: 'open' exit 0, 'none' exit 1, unreadable 'unknown' exit 2. Read only."""
    opts = parse_args(argv, ("--session", "--repo"))
    if "--session" not in opts:
        raise Usage("goal-open needs --session")
    repo = (clean_repo(os.path.abspath(os.path.expanduser(opts["--repo"])))
            if "--repo" in opts else git_toplevel(cwd))
    state, readable = "none", 0
    for path in session_transcripts(repo, opts["--session"]):
        try:
            fh = open(path, "r", encoding="utf-8", errors="replace")
        except OSError:
            continue
        readable += 1
        with fh:
            for raw in fh:
                try:
                    obj = json.loads(raw)
                except Exception:
                    continue
                if not isinstance(obj, dict):
                    continue
                if obj.get("type") == "attachment":
                    att = obj.get("attachment")
                    if isinstance(att, dict) and att.get("type") == "goal_status":
                        state = "none" if att.get("met") is not False else "open"
                elif obj.get("type") == "user":
                    text, _, has_result = content_parts(obj.get("message"))
                    if not has_result and "<command-name>/clear</command-name>" in text:
                        state = "none"
    if not readable:
        print("unknown: no transcript for session %s" % opts["--session"])
        return 2
    print(state)
    return 0 if state == "open" else 1


def human_quiet(cwd, argv):
    """human-quiet --session <id> --minutes <n> [--repo <folder>]: exit 0 'quiet' or 1 'typed <time>'. Read only."""
    opts = parse_args(argv, ("--session", "--minutes", "--repo"))
    if "--session" not in opts or "--minutes" not in opts:
        raise Usage("human-quiet needs --session and --minutes")
    try:
        minutes = int(opts["--minutes"])
    except ValueError:
        raise Usage("--minutes is a whole number")
    repo = (clean_repo(os.path.abspath(os.path.expanduser(opts["--repo"])))
            if "--repo" in opts else git_toplevel(cwd))
    fake = os.environ.get("AGENT_FAKE_NOW")
    now = time.time()
    if fake:
        try:
            now = time.mktime(time.strptime(fake, "%Y-%m-%d %H:%M"))
        except ValueError:
            pass
    newest = None
    paths = session_transcripts(repo, opts["--session"])
    readable = 0
    for path in paths:
        try:
            fh = open(path, "r", encoding="utf-8", errors="replace")
        except OSError:
            continue
        readable += 1
        with fh:
            for raw in fh:
                try:
                    obj = json.loads(raw)
                except Exception:
                    continue
                if not isinstance(obj, dict) or obj.get("type") != "user":
                    continue
                epoch = parse_ts(obj.get("timestamp") or "")
                if epoch is None or epoch > now + 60:
                    continue
                text, _, has_result = content_parts(obj.get("message"))
                if base_kind(obj, has_result) is not None or agent_typed(cut_pasted(text)):
                    continue
                if normalise(text).startswith(CLEAR_TEXTS):
                    continue
                if newest is None or epoch > newest:
                    newest = epoch
    if not readable:
        print("unknown: no transcript for session %s" % opts["--session"])
        return 2
    if newest is None or minutes <= 0 or now - newest >= minutes * 60:
        print("quiet")
        return 0
    print("typed " + minute_of(newest))
    return 1


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")
        except Exception:
            pass
    if len(argv) < 3:
        sys.stderr.write("usage: agent-owner-order.sh verify|line [options]\n")
        return 2
    cwd, pid, command, rest = argv[0], argv[1], argv[2], argv[3:]
    try:
        if command == "verify":
            return verify(rest)
        if command == "human-quiet":
            return human_quiet(cwd, rest)
        if command == "goal-open":
            return goal_open(cwd, rest)
        if command == "line":
            return line_cmd(cwd, pid or str(os.getppid()), rest)
        raise Usage("unknown command: %s" % command)
    except Usage as e:
        sys.stderr.write("agent-owner-order.sh: %s\n" % e)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
