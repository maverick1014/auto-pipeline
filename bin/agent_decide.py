#!/usr/bin/env python3
"""agent_decide.py - the owner's question list (requirements/decide-list.md): `agent-file.sh ask|decide|answer|drop`
and the Stop hook check (agent-decide-hook.sh). Python 3.9, standard library only.

    agent_decide.py <store> <lang> <now> ask <question> <rec> [<why> [<option>...]]
                                       | decide | youdo [<action>...] | answer <n> <words> | drop <n> <words> | open
                                       | hook <role> <seen-file>      (the Stop payload JSON on stdin)

Store (one file, in the project's git dir, never in git): one line per question, appended, never removed:
    Q<n> | open | <date time> | <question> | rec <reply> [| why <reason>] [| opt <option>]... [| set ..]
    Q<n> | answered | <date time> | <question> | rec <reply> | answer: <his words>
    Q<n> | dropped | <date time> | <question> | rec <reply> | dropped: <his words>
Printed form (owner 2026-12-17): "**<n>.** <question>" (bold, so Markdown never renumbers a list with gaps), each option on its own
indented line (a letter "A." is added when the option has none), the recommendation as the last line ("建议：<choice>，因为 <reason>" /
"Recommendation: <choice>, because <reason>"; no reason: the choice only). A reply with "1." or "Q3." is still accepted by the hook. Numbers count inside a set (field
"set <YYYY-MM-DD-HHMM>", the time the set started; an old row without it is the set ""): while any question is open the next
number is the set's highest + 1, never reused or renumbered; when none is open the next ask starts a new set at Q1. Answered
and dropped rows stay with their set id. answer, drop and the hook act on the open question of that number only.
With a live CEO (agent_ceo_registry.live_ceo) and a caller that is not the CEO (its claude pid / session is not the
registered one): `ask` also prints "ASK VIA CEO: send to <CEO name>: [<repo>] Q<n> <q> (Recommended: <r>)" (the session
sends it with SendMessage; the plugin cannot), `decide` prints "(asked via CEO: Q1, Q3)" instead of the open questions,
and `answer <n> <words> --via-ceo` stores "answer (via CEO): <words>". The Stop hook accepts that form.
A refusal is one line on stderr, exit 1, nothing written.
"""
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
from contextlib import contextmanager

HEAD = {"zh": "## 要你决定", "en": "## To decide"}
NONE = {"zh": "无", "en": "none"}
DO_HEAD = {"zh": "## 需要你做", "en": "## You need to do"}     # actions only the human can do (rules/human.md H3)
DO_SECTION = re.compile(r"^\s{0,3}#{1,6}\s*(需要你做|你需要做|你要做|要你做|you need to do|you have to do)\s*[:：]?\s*$", re.I)
# a reply that asks the human directly: a bare "! cmd" line, "please click / paste / type / tick / sign in", "you need to ...",
# zh 请你 / 你需要 + 点击 / 输入 / 粘贴 / 勾选 / 登录. Never a bare verb: "1. Click Save" or "Type check passes" is report text.
ASK = re.compile(r"^\s*!\s+\S"
                 r"|\bplease\s+(?:click|paste|type|tick|sign in)\b"
                 r"|\byou\s+(?:need|have)\s+to\s+(?:click|paste|type|tick|sign in)\b"
                 r"|(?:(?<![申邀])请你?|你(?:需要|要|得)|您(?:需要|要))\s*(?:点击?|输入|粘贴|勾选|登录)", re.I)
REC_LINE = {"zh": "建议：%s，因为 %s", "en": "Recommendation: %s, because %s"}
REC_BARE = {"zh": "建议：%s", "en": "Recommendation: %s"}
OPT_LABEL = re.compile(r"^[A-Za-z](?:[.):]\s|：)")       # only "A." "A)" "A:" "A："; never "I think ..." or "a full rewrite"
OPT_NUMBER = re.compile(r"^\d+[.)]\s+")             # "1. Merge" is no label: the number goes, a letter comes (never a second item 1)
OPT_INDENT = "   "
HARD_BREAK = "  "      # two trailing spaces: Markdown keeps the line break
LINE = re.compile(r"^Q(\d+) \| (open|answered|dropped) \| ")
SECTION = re.compile(r"^\s{0,3}#{1,6}\s*(要你决定|需要你决定|待你决定|to decide)\s*[:：]?\s*$", re.I)
MD_HEAD = re.compile(r"^\s{0,3}#{1,6}\s")
ITEM = re.compile(r"^(?:[-*]\s+)?\**Q?(\d+)\s*[.、):：]")
VIA = re.compile(r"\(asked via CEO:\s*([^)]*)\)", re.I)
TAIL = 262144
SEEN_KEEP = 40


class Refuse(Exception):
    pass


def raw_lines(path):
    try:
        with open(path, "rb") as fh:
            return [l for l in fh.read().decode("utf-8", "replace").split("\n") if l]
    except OSError:
        return []


def read_store(path):
    return parse_rows(raw_lines(path))


def parse_rows(lines):
    rows = []
    for line in lines:
        m = LINE.match(line)
        if not m:
            continue
        f = line.split(" | ")
        via = [x[4:] for x in f[5:] if x.startswith("via ")]
        sets = [x[4:] for x in f[5:] if x.startswith("set ")]
        ans = [x for x in f[5:] if re.match(r"answer( \(via CEO\))?: ", x)]
        unseen = [x[11:] for x in f[5:] if x.startswith("ceo-unseen ")]
        rows.append({"n": int(m.group(1)), "state": f[1], "q": f[3] if len(f) > 3 else "", "set": sets[0] if sets else "",
                     "at": f[2] if len(f) > 2 else "", "ev": next((x[3:] for x in f[5:] if x.startswith("ev ")), ""),
                     "unseen": unseen[0] if unseen else None,
                     "opts": [x[4:] for x in f[5:] if x.startswith("opt ")],
                     "why": next((x[4:] for x in f[5:] if x.startswith("why ")), ""),
                     "ans": ans[0].split(": ", 1)[1] if ans else "",
                     "rec": f[4][4:] if len(f) > 4 and f[4].startswith("rec ") else "",
                     "via": via[0] if via else ""})
    return rows


def write_atomic(path, lines):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "wb") as fh:
        fh.write(("\n".join(lines) + "\n").encode("utf-8"))
    os.replace(tmp, path)


@contextmanager
def locked(path):
    """An exclusive flock on <store>.lock around a read-change-write: no lost line, no duplicate number."""
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    fh = open(path + ".lock", "a")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX)
        yield
    finally:
        fh.close()


def clean(what, text):
    text = (text or "").strip()
    if not text:
        raise Refuse("%s: the text is empty" % what)
    if " | " in text or "\n" in text or "\r" in text:
        raise Refuse("%s: the text must be one line without ' | '" % what)
    return text


def via_ceo():
    """The live CEO's registry dict when this caller is NOT the CEO (its questions go through the CEO), else None."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import agent_ceo_registry as reg
        data = reg.live_ceo()
        if not data:
            return None
        if reg.caller_ceo():
            return None
        return data if in_scope(data) else None
    except Exception:
        return None


def main_folder(repo):
    """The folder name of the main worktree of the project at repo (a worktree path gives its main checkout's name)."""
    return os.path.basename(main_root(repo))


def main_root(repo):
    """The real path of the main worktree of the project at repo (a worktree path gives its main checkout)."""
    repo = str(repo or "").rstrip("/")
    try:
        r = subprocess.run(["git", "-C", repo, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                           capture_output=True, text=True, timeout=10)
        common = r.stdout.strip()
        if r.returncode == 0 and common:
            common = common.rstrip("/")
            top = os.path.dirname(common) if os.path.basename(common) == ".git" else common
            return os.path.realpath(top)
    except Exception:
        pass
    return os.path.realpath(repo)


def in_scope(ceo):
    """True when this repo (AGENT_ASK_ROOT, by its main worktree) is in the CEO's scope: the ceo_repos= fact of the CEO
    repo's agent_repo.conf (a worktree of a listed repo counts as that repo); absent or empty = no repo is in scope
    (routing only; the board view keeps its own fallback). An unreadable conf or any doubt: False (the human)."""
    me = os.environ.get("AGENT_ASK_ROOT", "").strip()
    if not me:
        return False
    try:
        ceo_main = main_root(ceo.get("repo"))
        conf = os.path.join(ceo_main, "agent_repo.conf")
        if os.path.exists(conf):
            with open(conf, "r", encoding="utf-8") as fh:
                fh.read()
        import agent_ceo
        listed = [main_root(path) for path in agent_ceo.listed(ceo_main)]
        return main_root(me) in listed
    except Exception:
        return False


def ceo_name(data):
    """The CEO chat's name as agent-name.sh gives it: "<main worktree folder> Manager"."""
    return "%s Manager" % (main_folder(data.get("repo")) or "the")


def fwd_line(ceo, n, q, rec, why="", opts=()):
    text = q.strip() + (" Options: %s" % "; ".join(o.strip() for o in opts) if opts else "")
    rec = rec.strip() + (", because %s" % why.strip() if why and why.strip() else "")
    return ("ASK VIA CEO: send to %s (session %s; agent-ceo.sh show): [%s] Q%s %s (Recommended: %s)"
            % (ceo_name(ceo), ceo.get("session"), os.environ.get("AGENT_ASK_REPO") or "repo", n, text, rec))


def mark_via(path, nums, sid):
    """Record on the open lines nums which CEO session each was sent to (" | via <session>")."""
    with locked(path):
        lines = raw_lines(path)
        for i, line in enumerate(lines):
            m = LINE.match(line)
            if m and int(m.group(1)) in nums and m.group(2) == "open":
                f = line.split(" | ")
                # never the question text (field 4); the via field stays right after rec, the set field after it
                lines[i] = " | ".join(f[:5] + ["via %s" % sid] + [x for x in f[5:] if not x.startswith("via ")])
        write_atomic(path, lines)


def open_rows(path):
    # ascending by number (the store is append-only, but a hand edit or a merge may leave it out of order); equal numbers keep file order
    return sorted((r for r in read_store(path) if r["state"] == "open"), key=lambda r: r["n"])


def set_id(now, rows):
    """A new set id from the time the set starts ("2026-12-16 10:00" -> "2026-12-16-1000"), unique among the stored sets."""
    base = re.sub(r"[^0-9]+", "-", now.strip()).strip("-")
    parts = base.split("-")
    if len(parts) >= 5:
        base = "-".join(parts[:3]) + "-" + parts[3] + parts[4]
    used = set(r["set"] for r in rows)
    new, k = base, 1
    while new in used:
        k += 1
        new = "%s-%d" % (base, k)
    return new


def lettered(opts):
    """The options with a letter each: the caller's own "A. ..." label is kept, else the next letter is put in front."""
    out = []
    for i, o in enumerate(opts):
        o = clean("ask --opt", o)
        num = OPT_NUMBER.match(o)
        if num and o[num.end():].strip():
            o = o[num.end():].strip()
        out.append(o if OPT_LABEL.match(o) else "%s. %s" % (chr(ord("A") + i % 26), o))
    return out


_CJK, _CYR, _ARA, _DEV = u"\u3400-\u9fff\uf900-\ufaff", u"\u0400-\u04ff", u"\u0600-\u06ff\u0750-\u077f", u"\u0900-\u097f"
_BEN = u"\u0980-\u09ff"
# Language code -> (script regex, English name, native name). Latin-script languages (en, ms, id, vi, fr, de, es ...) are
# not in the table: a Latin question cannot be told from another Latin language, so they are never checked.
SCRIPT = {code: (re.compile(u"[%s]" % chars), name, native) for code, chars, name, native in (
    ("zh", _CJK, "Chinese", u"\u4e2d\u6587"),
    ("ja", u"\u3040-\u30ff" + _CJK, "Japanese", u"\u65e5\u672c\u8a9e"),
    ("ko", u"\uac00-\ud7af\u1100-\u11ff\u3130-\u318f", "Korean", u"\ud55c\uad6d\uc5b4"),
    ("ru", _CYR, "Russian", u"\u0420\u0443\u0441\u0441\u043a\u0438\u0439"), ("uk", _CYR, "Ukrainian", u"\u0423\u043a\u0440\u0430\u0457\u043d\u0441\u044c\u043a\u0430"),
    ("bg", _CYR, "Bulgarian", u"\u0411\u044a\u043b\u0433\u0430\u0440\u0441\u043a\u0438"), ("sr", _CYR, "Serbian", u"\u0421\u0440\u043f\u0441\u043a\u0438"),
    ("ar", _ARA, "Arabic", u"\u0627\u0644\u0639\u0631\u0628\u064a\u0629"), ("fa", _ARA, "Persian", u"\u0641\u0627\u0631\u0633\u06cc"), ("ur", _ARA, "Urdu", u"\u0627\u0631\u062f\u0648"),
    ("he", u"\u0590-\u05ff", "Hebrew", u"\u05e2\u05d1\u05e8\u05d9\u05ea"),
    ("th", u"\u0e00-\u0e7f", "Thai", u"\u0e44\u0e17\u0e22"),
    ("hi", _DEV, "Hindi", u"\u0939\u093f\u0928\u094d\u0926\u0940"), ("mr", _DEV, "Marathi", u"\u092e\u0930\u093e\u0920\u0940"), ("ne", _DEV, "Nepali", u"\u0928\u0947\u092a\u093e\u0932\u0940"),
    ("el", u"\u0370-\u03ff\u1f00-\u1fff", "Greek", u"\u0395\u03bb\u03bb\u03b7\u03bd\u03b9\u03ba\u03ac"),
    ("be", _CYR, "Belarusian", u"\u0411\u0435\u043b\u0430\u0440\u0443\u0441\u043a\u0430\u044f"),
    ("mk", _CYR, "Macedonian", u"\u041c\u0430\u043a\u0435\u0434\u043e\u043d\u0441\u043a\u0438"),
    ("kk", _CYR, "Kazakh", u"\u049a\u0430\u0437\u0430\u049b\u0448\u0430"),
    ("ky", _CYR, "Kyrgyz", u"\u041a\u044b\u0440\u0433\u044b\u0437\u0447\u0430"),
    ("mn", _CYR, "Mongolian", u"\u041c\u043e\u043d\u0433\u043e\u043b"),
    ("tg", _CYR, "Tajik", u"\u0422\u043e\u04b7\u0438\u043a\u04e3"),
    ("ps", _ARA, "Pashto", u"\u067e\u069a\u062a\u0648"),
    ("ckb", _ARA, "Central Kurdish", u"\u06a9\u0648\u0631\u062f\u06cc"),
    ("sd", _ARA, "Sindhi", u"\u0633\u0646\u068c\u064a"),
    ("ug", _ARA, "Uyghur", u"\u0626\u06c7\u064a\u063a\u06c7\u0631\u0686\u06d5"),
    ("sa", _DEV, "Sanskrit", u"\u0938\u0902\u0938\u094d\u0915\u0943\u0924\u092e\u094d"),
    ("mai", _DEV, "Maithili", u"\u092e\u0948\u0925\u093f\u0932\u0940"),
    ("bn", _BEN, "Bengali", u"\u09ac\u09be\u0982\u09b2\u09be"),
    ("as", _BEN, "Assamese", u"\u0985\u09b8\u09ae\u09c0\u09af\u09bc\u09be"),
    ("pa", u"\u0a00-\u0a7f", "Punjabi", u"\u0a2a\u0a70\u0a1c\u0a3e\u0a2c\u0a40"),
    ("gu", u"\u0a80-\u0aff", "Gujarati", u"\u0a97\u0ac1\u0a9c\u0ab0\u0abe\u0aa4\u0ac0"),
    ("or", u"\u0b00-\u0b7f", "Odia", u"\u0b13\u0b21\u0b3c\u0b3f\u0b06"),
    ("ta", u"\u0b80-\u0bff", "Tamil", u"\u0ba4\u0bae\u0bbf\u0bb4\u0bcd"),
    ("te", u"\u0c00-\u0c7f", "Telugu", u"\u0c24\u0c46\u0c32\u0c41\u0c17\u0c41"),
    ("kn", u"\u0c80-\u0cff", "Kannada", u"\u0c95\u0ca8\u0ccd\u0ca8\u0ca1"),
    ("ml", u"\u0d00-\u0d7f", "Malayalam", u"\u0d2e\u0d32\u0d2f\u0d3e\u0d33\u0d02"),
    ("si", u"\u0d80-\u0dff", "Sinhala", u"\u0dc3\u0dd2\u0d82\u0dc4\u0dbd"),
    ("my", u"\u1000-\u109f", "Burmese", u"\u1019\u103c\u1014\u103a\u1019\u102c"),
    ("km", u"\u1780-\u17ff", "Khmer", u"\u1781\u17d2\u1798\u17c2\u179a"),
    ("lo", u"\u0e80-\u0eff", "Lao", u"\u0ea5\u0eb2\u0ea7"),
    ("ka", u"\u10a0-\u10ff\u2d00-\u2d2f", "Georgian", u"\u10e5\u10d0\u10e0\u10d7\u10e3\u10da\u10d8"),
    ("hy", u"\u0530-\u058f", "Armenian", u"\u0540\u0561\u0575\u0565\u0580\u0565\u0576"),
    ("am", u"\u1200-\u137f", "Amharic", u"\u12a0\u121b\u122d\u129b"),
)}


def lang_off():
    """The old English-fixture tests only: AGENT_ASK_LANG_OFF=1 counts under the test seam (AGENT_TESTING=1 and a registry
    under the system temp folder, seam_ok of the registry module); the guard blocks an agent command that sets AGENT_TESTING."""
    if not os.environ.get("AGENT_ASK_LANG_OFF"):
        return False
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import agent_ceo_registry as reg
        return reg.seam_ok()
    except Exception:
        return False


def in_language(lang, question, rec):
    """The question and the recommendation are filed in the Language setting (owner 2026-12-18): a language with its own
    script (SCRIPT: zh ja ko, Cyrillic, Arabic, Hebrew, Thai, Devanagari, Greek) needs a character of that script in each;
    code, paths and identifiers stay English. The code is xx or xx-yy, matched on its first part (zh-tw is zh). Latin-script
    languages (en, ms, id, vi, fr, de, es ...) cannot be told apart and are never checked."""
    parts = (lang or "").lower().replace("_", "-").split("-")
    entry = None if "latn" in parts[1:] else SCRIPT.get(parts[0])      # sr-Latn and any -Latn code: Latin, never checked
    if entry and not lang_off():
        rx, name, native = entry
        for what, text in (("question", question), ("--rec", rec)):
            if not rx.search(text or ""):
                raise Refuse("ask: the %s has no %s: write the question in %s (%s); code, paths and identifiers stay English"
                             % (what, name, name, native))


def ask(path, now, question, rec, why="", opts=(), ev=""):
    """Numbers count inside a set: while any question is open the next number is the set's highest + 1 and none is ever
    renumbered; when none is open the next ask starts a new set at Q1 (the old rows stay, under their own set id)."""
    question = clean("ask", question)
    rec = clean("ask --rec", rec)
    why = clean("ask --why", why) if (why or "").strip() else ""
    opts = lettered(opts)
    ev = clean("ask --ev", ev) if (ev or "").strip() else ""      # the evidence or pointer (file + commit) the CEO can show
    with locked(path):
        rows = read_store(path)
        for r in rows:
            if r["state"] == "open" and r["q"] == question:
                return "%d (already open)" % r["n"]
        live = [r for r in rows if r["state"] == "open"]
        if live:
            cur = live[-1]["set"]
            n = max([r["n"] for r in rows if r["set"] == cur] + [0]) + 1
        else:
            cur, n = set_id(now, rows), 1
        tail = " | set %s" % cur if cur else ""
        extra = "".join([" | why %s" % why if why else ""] + [" | opt %s" % o for o in opts] + [" | ev %s" % ev if ev else ""])
        write_atomic(path, raw_lines(path) + ["Q%d | open | %s | %s | rec %s%s%s" % (n, now, question, rec, extra, tail)])
        return "%d" % n


def render(path, lang):
    out = [HEAD[lang]]
    rows = open_rows(path)
    ceo = is_ceo()          # the registered CEO: its own questions plus every repo's open owner questions (ceo-question-store)
    extra = ceo_lines(ceo, lang, os.environ.get("AGENT_ASK_ROOT", "")) if ceo else []
    if not rows and not extra:
        out.append(NONE[lang])
    elif rows and via_ceo():
        ceo = via_ceo()
        sid = ceo.get("session")
        sent = [r for r in rows if r["via"] == sid]
        resend = [r for r in rows if r["via"] != sid]
        if sent:
            out.append("(asked via CEO: %s)" % ", ".join("Q%d" % r["n"] for r in sent))
        for r in resend:        # never shown to nobody: sent to no CEO, or to another one: send it to this one now
            out.append(fwd_line(ceo, r["n"], r["q"], r["rec"], r["why"], r["opts"]))
        if resend:
            mark_via(path, set(r["n"] for r in resend), sid)
        return "\n".join(out)
    for k, r in enumerate(rows):
        # the question on its own line, each option on its own indented line, the recommendation last; the bold number
        # cannot be renumbered by Markdown (questions 1, 2, 3, 7 open must not show as 1-4)
        hard = HARD_BREAK if r["opts"] or r["rec"] else ""
        out.append("**%d.** %s%s" % (r["n"], r["q"], hard))
        out.extend("%s%s%s" % (OPT_INDENT, o, HARD_BREAK) for o in r["opts"])
        if r["rec"]:
            rec = REC_LINE[lang] % (r["rec"], r["why"]) if r["why"] else REC_BARE[lang] % r["rec"]
            # a hard break (not a blank line: that ends an owner_order item span) keeps it on its own line before the next question
            out.append(rec + (HARD_BREAK if k < len(rows) - 1 or extra else ""))
    if extra:
        out.extend(extra)
    return "\n".join(out)


def close(path, now, n, words, state, what, via=False):
    words = clean(what, words)
    m = re.fullmatch(r"Q?(\d+)", n.strip())
    if not m:
        raise Refuse("%s: the number is like 2 (got: %s)" % (what, n))
    num = int(m.group(1))
    with locked(path):
        lines = raw_lines(path)
        newest = None
        for i, line in enumerate(lines):
            mm = LINE.match(line)
            if not mm or int(mm.group(1)) != num:
                continue
            if mm.group(2) != "open":
                newest = mm.group(2)      # a closed one of an older or the newest set: only an open row of that number acts
                continue
            f = line.split(" | ")
            f[1] = state
            f.append(("answer (via CEO): " if via else "answer: " if state == "answered" else "dropped: ") + words)
            lines[i] = " | ".join(f)
            write_atomic(path, lines)
            return "%d %s" % (num, state)
    if newest:
        raise Refuse("%s: %d is already %s" % (what, num, newest))
    raise Refuse("%s: no question %d" % (what, num))


# ---------------------------------------------------------------- the CEO's shared question list (ceo-question-store)


def stamp_of(at):
    """The created stamp of a row for its id: the digits of its date time ("2026-12-17 10:05" -> "202612171005")."""
    return re.sub(r"[^0-9]", "", at or "")[:12]


def row_stamp(row):
    """The stamp part of a row's id: its created minute, plus "-k" when its set id carries a counter (two sets started in one
    minute: set_id() adds -2, -3), so a question re-asked in the same minute still gets a different id."""
    k = re.fullmatch(r"\d{4}-\d\d-\d\d-\d{4}-(\d+)", row.get("set") or "")
    return stamp_of(row["at"]) + ("-" + k.group(1) if k else "")


def qid(repo, row):
    """A stable id: repo + question number + created stamp (+ set counter), so a renumbered or re-asked question never collides."""
    return "%s:%d@%s" % (repo, row["n"], row_stamp(row))


def is_ceo():
    """The live registered CEO's dict when this caller IS the CEO (its real claude pid = the registered pid), else None.
    A second process with the CEO's session id (claude -p --resume) is not the CEO; CLAUDE_PID env is never trusted."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import agent_ceo_registry as reg
        return reg.caller_ceo()
    except Exception:
        return None


def ceo_lines(ceo, lang, own_root):
    """The decide lines of every ceo_repos repo's open owner questions, each tagged [repo] with its id, in the decide
    shape (bold number, indented options, recommendation last). Nothing is recorded as shown here: a question is shown
    only when a CEO reply carries its `[repo] n.` item (the Stop hook, ceo_hook)."""
    import agent_ceo
    root = main_root(ceo.get("repo")) if ceo.get("repo") else own_root
    out, shown = [], []
    me = os.path.realpath(own_root) if own_root else ""
    for q in agent_ceo.ask_questions(root, skip=[me, root]):
        hard = HARD_BREAK if q["options"] or q["rec"] else ""
        out.append("**[%s] %d.** %s%s" % (q["repo"]["name"], q["num"], q["title"], hard))
        out.append("%sid: %s | evidence: %s | store: %s%s" % (OPT_INDENT, q["id"], q["evidence"], q["pointer"], HARD_BREAK))
        out.extend("%s%s%s" % (OPT_INDENT, o["raw"], HARD_BREAK) for o in q["options"])
        if q["rec"]:
            out.append((REC_LINE[lang] % (q["rec"], q["why"]) if q["why"] else REC_BARE[lang] % q["rec"]) + HARD_BREAK)
        shown.append(q["id"])
    if out:
        out[-1] = out[-1].rstrip(" ")
    return out


def answer_ceo(path, now, num, stamp, words, ceo_note=True):
    """File the CEO's answer on the open row of that number: "answer (via CEO): <words>" and "ceo-unseen <now>" (the repo's
    manager has not read it yet; its next start prints it). A closed, missing or changed question (its created stamp is not
    the one asked) is refused with one line, nothing written. Returns the row's dict."""
    words = clean("answer", words)
    with locked(path):
        lines = raw_lines(path)
        closed = None
        for i, line in enumerate(lines):
            mm = LINE.match(line)
            if not mm or int(mm.group(1)) != num:
                continue
            if mm.group(2) != "open":
                closed = mm.group(2)
                continue
            row = parse_rows([line])[0]
            if stamp and row_stamp(row) != stamp:
                raise Refuse("answer: Q%d was asked again or changed (now created %s, your id says %s): list the questions again"
                             % (num, row_stamp(row), stamp))
            f = line.split(" | ")
            f[1] = "answered"
            f.append("answer (via CEO): " + words)
            f.append("ceo-unseen " + now)
            lines[i] = " | ".join(f)
            write_atomic(path, lines)
            return row
    if closed:
        raise Refuse("answer: Q%d is already %s, not open (list the questions again)" % (num, closed))
    raise Refuse("answer: no open question %d" % num)


def told(path, now, limit=3):
    """The lines "ANSWERED while you were away: Q<n> <question> -> <answer>" for the answers the CEO filed that this repo's
    manager has not read; each printed one is marked read (ceo-unseen -> ceo-seen). More than limit: the rest wait, one line says so.
    Nothing unread: a pure read, no lock file is made or touched."""
    if not any(" | ceo-unseen " in l for l in raw_lines(path)):
        return []
    with locked(path):
        lines = raw_lines(path)
        out, more = [], 0
        for i, line in enumerate(lines):
            mm = LINE.match(line)
            if not mm or mm.group(2) != "answered" or " | ceo-unseen " not in line:
                continue
            if len(out) >= limit:
                more += 1
                continue
            f = line.split(" | ")
            row = parse_rows([line])[0]
            out.append("ANSWERED while you were away: Q%d %s -> %s (by the CEO)" % (row["n"], row["q"][:80], row["ans"][:160]))
            lines[i] = " | ".join(("ceo-seen " + now) if x.startswith("ceo-unseen ") else x for x in f)
        if out:
            write_atomic(path, lines)
        if more:
            out.append("(+%d more answers waiting: agent-file.sh questions told)" % more)
        return out


# ---------------------------------------------------------------- the Stop hook check


def last_reply(payload):
    """The Stop payload's last_assistant_message; else the last assistant record with text in the transcript tail."""
    msg = payload.get("last_assistant_message")
    if isinstance(msg, str) and msg.strip():
        return msg
    transcript = payload.get("transcript_path")
    if not isinstance(transcript, str) or not transcript:
        return ""
    try:
        size = os.path.getsize(transcript)
        with open(transcript, "rb") as fh:
            if size > TAIL:
                fh.seek(size - TAIL)
            data = fh.read().decode("utf-8", "replace")
    except OSError:
        return ""
    for line in reversed(data.split("\n")):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if obj.get("type") != "assistant" or obj.get("isSidechain"):
            continue
        content = (obj.get("message") or {}).get("content")
        if isinstance(content, str):
            text = content
        elif isinstance(content, list):
            text = "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
        else:
            text = ""
        if text.strip():
            return text
    return ""


def decide_section(reply):
    """(heading text, [lines]) of the last decide section in the reply, or None."""
    lines = reply.split("\n")
    start = None
    for i, line in enumerate(lines):
        if SECTION.match(line):
            start = i
    if start is None:
        return None
    body = []
    for line in lines[start + 1:]:
        if re.match(r"^\s{0,3}#{1,6}\s", line):
            break
        body.append(line)
    return SECTION.match(lines[start]).group(1).strip(), body


def norm(text):
    return re.sub(r"[\s\W_]+", "", text.lower())


def flags(rows, lang, reply, via_sid=None):
    sec = decide_section(reply)
    if sec is None:
        lines = reply.split("\n")
        report = any(MD_HEAD.match(l) for l in lines) or len([l for l in lines if l.strip()]) >= 10
        if not report:
            return []
        return ["open question%s %s %s missing: end the reply with the agent-file.sh decide output"
                % ("s" if len(rows) > 1 else "", ", ".join("%d" % r["n"] for r in rows), "are" if len(rows) > 1 else "is")]
    heading, body = sec
    out = []
    want = HEAD[lang][3:]
    if heading != want:
        out.append("wrong heading '%s': use '%s'" % (heading, HEAD[lang]))
    shown = {}
    for line in body:
        m = ITEM.match(line)
        if m:
            shown.setdefault(int(m.group(1)), []).append(norm(line))
        for v in VIA.finditer(line):       # "(asked via CEO: Q1, Q3)": counts only for questions sent to the live CEO
            for num in re.findall(r"Q?(\d+)", v.group(1)):
                if via_sid and any(r["n"] == int(num) and r["via"] == via_sid for r in rows):
                    shown.setdefault(int(num), []).append("askedviaceo")
    by_n = dict((r["n"], r) for r in rows)
    for n in sorted(shown):
        if n not in by_n:
            out.append("number %d is not an open question's own number (open: %s)" % (n, ", ".join("%d" % k for k in sorted(by_n))))
    for r in rows:
        key = norm(r["q"])[:16]
        text_hit = [n for n, ls in shown.items() if key and any(key in l for l in ls)]
        if text_hit and r["n"] not in text_hit:
            out.append("question %d is shown as %s: keep its own number" % (r["n"], ", ".join(str(n) for n in text_hit)))
        elif r["n"] not in shown and not text_hit:
            out.append("open question %d is missing" % r["n"])
    return out


SEND_REASON = ("send it to the CEO: agent-file.sh ask, then SendMessage the ASK VIA CEO line; "
               "the repo window shows (asked via CEO: Qn)")


CEO_FILE = re.compile(r"CLAUDE\.md|settings(?:\.local)?\.json", re.I)
CEO_VERB = re.compile(r"\b(?:edit|add|change|allow|remove|put|write)\b|修改|添加|加入|改|删除|写入|加", re.I)
ANSWERED_MIN = 12      # normalised chars: a short old "ok?" never matches


def ceo_route(all_rows, reply, via_sid):
    """With a live CEO (via_sid = its session) every numbered item of the decide section must be a question sent to it
    (a store row with that number, open, "via <session>"); an item whose text equals an answered question is flagged
    with the owner's answer instead. Returns flag texts; a "none" section or the "(asked via CEO: ...)" form adds none."""
    sec = decide_section(reply) if via_sid else None
    if sec is None:
        return []
    out = []
    answered = [r for r in all_rows if r["state"] == "answered" and len(norm(r["q"])) >= ANSWERED_MIN]
    sent = set(r["n"] for r in all_rows if r["state"] == "open" and r["via"] == via_sid)
    for line in sec[1]:
        m = ITEM.match(line)
        if not m:
            continue
        if int(m.group(1)) in sent:
            continue                    # sent to the live CEO: never flagged
        hit = [r for r in answered if norm(r["q"]) in norm(line[m.end():])]
        if hit:
            out.append("item %s is already answered: %s" % (m.group(1), hit[-1]["ans"]))
        elif CEO_FILE.search(line) and CEO_VERB.search(line):   # an edit Claude Code forbids on a peer's word: the CEO makes it
            out.append("item %s asks to edit CLAUDE.md or settings: send it to the CEO as CEO-EDIT: <file> <exact change>, "
                       "not asked in the window" % m.group(1))
        else:
            out.append("item %s was not sent to the CEO: %s" % (m.group(1), SEND_REASON))
    return out


CEO_ITEM = re.compile(r"^\s*(?:[-*]\s+)?\**\[([^\]\s]+)\]\s*(\d+)\s*\.")


def ceo_hook(ceo, reply, own_store):
    """The registered CEO's own Stop check: every open repo question (the `[repo] n.` items its decide prints) must stand in the
    decide section of a reply. Items that do stand are recorded as shown (ceo_shown.json: the owner was shown them); items
    that do not are flagged. Returns flag texts."""
    try:
        import agent_ceo
        root = main_root(ceo.get("repo"))
        qs = agent_ceo.ask_questions(root, skip=[root])
    except Exception:
        return []
    agent_ceo.prune_shown([q["id"] for q in qs])
    if not qs:
        return []
    sec = decide_section(reply)
    if sec is None:
        lines = reply.split("\n")
        if any(MD_HEAD.match(l) for l in lines) or len([l for l in lines if l.strip()]) >= 10:
            return ["open repo question%s %s missing: end the reply with the agent-file.sh decide output (its `[repo] n.` items)"
                    % ("s" if len(qs) > 1 else "", ", ".join("[%s] %d" % (q["repo"]["name"], q["num"]) for q in qs))]
        return []
    have = set()
    for line in sec[1]:
        m = CEO_ITEM.match(line)
        if m:
            have.add((m.group(1), int(m.group(2))))
    hit = [q["id"] for q in qs if (q["repo"]["name"], q["num"]) in have]
    if hit:
        agent_ceo.mark_shown(hit)
    miss = [q for q in qs if (q["repo"]["name"], q["num"]) not in have]
    if not miss:
        return []
    return ["open repo question%s %s missing from the decide section (`**[repo] n.**` items of agent-file.sh decide): the owner has not been shown %s"
            % ("s" if len(miss) > 1 else "", ", ".join("[%s] %d" % (q["repo"]["name"], q["num"]) for q in miss),
               "them" if len(miss) > 1 else "it")]


def section_range(lines, rx):
    """(start, end) line indexes of the last section whose heading matches rx (end = the next heading or the end), or None."""
    start = None
    for i, line in enumerate(lines):
        if rx.match(line):
            start = i
    if start is None:
        return None
    end = len(lines)
    for j in range(start + 1, len(lines)):
        if MD_HEAD.match(lines[j]):
            end = j
            break
    return start, end


def is_report(lines):
    return any(MD_HEAD.match(l) for l in lines) or len([l for l in lines if l.strip()]) >= 10


def youdo_flags(lang, reply):
    """Heading, place and content of the you-need-to-do section (rules/human.md H3): present in a report, the right heading,
    before the decide section, and every ask of the human (a "! cmd" line, click, paste, 输入, 点 ...) under it. No store."""
    lines = reply.split("\n")
    do = section_range(lines, DO_SECTION)
    dec = section_range(lines, SECTION)
    out = []
    if do is not None:
        heading = DO_SECTION.match(lines[do[0]]).group(1).strip()
        if heading != DO_HEAD[lang][3:]:
            out.append("wrong heading '%s': use '%s'" % (heading, DO_HEAD[lang]))
        if dec is not None and dec[0] < do[0]:
            out.append("wrong order: '%s' goes before the decide section" % DO_HEAD[lang])
    skip = set()
    for rng in (do, dec):
        if rng:
            skip.update(range(rng[0], rng[1]))
    fenced, stray = False, []
    for i, l in enumerate(lines):
        if re.match(r"^\s*(```|~~~)", l):
            fenced = not fenced
            continue
        if fenced or i in skip or l.lstrip().startswith(">"):
            continue
        if ASK.search(l):
            stray.append(l.strip())
    if do is None and (is_report(lines) or stray):
        out.append("'%s' section missing: end the reply with it (无 / none when nothing)" % DO_HEAD[lang])
    if stray:
        out.append("an ask of the human sits outside it (%s): move it under '%s'" % (stray[0][:60], DO_HEAD[lang]))
    return out


def hook(path, lang, role, seen_path, payload):
    """The block JSON (once per reply) when the decide section of the last reply is wrong, else ''."""
    if payload.get("stop_hook_active") in (True, 1, "1", "true", "True") or payload.get("agent_id"):
        return ""
    rows = open_rows(path)
    session = payload.get("session_id")
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import agent_ceo_registry
        reg = agent_ceo_registry.live_ceo()
        me_ceo = bool(agent_ceo_registry.caller_ceo(session or ""))
    except Exception:
        reg, me_ceo = None, False
    if role != "main":
        if not me_ceo:
            return ""
    # the "(asked via CEO: ...)" form counts only for a live CEO and a session that is not the CEO's own
    via_sid = reg.get("session") if reg and session and not me_ceo and in_scope(reg) else None
    reply = last_reply(payload)
    if not reply:
        return ""
    found = (flags(rows, lang, reply, via_sid) if rows else []) + ceo_route(read_store(path), reply, via_sid)
    if reg and session and reg.get("session") == session:
        found += ceo_hook(reg, reply, path)
    do_found = youdo_flags(lang, reply)
    if not found and not do_found:
        return ""
    mark = hashlib.sha1(reply.encode("utf-8", "replace")).hexdigest()[:16]
    seen = raw_lines(seen_path)
    if mark in seen:
        return ""
    try:
        write_atomic(seen_path, (seen + [mark])[-SEEN_KEEP:])
    except OSError:
        return ""
    parts = []
    if found:
        parts.append("decide section: %s. Run agent-file.sh decide and paste its output." % "; ".join(found))
    if do_found:
        parts.append("you-need-to-do section: %s. Run agent-file.sh youdo (items as arguments) and paste its output before the decide section." % "; ".join(do_found))
    reason = " ".join(parts)
    return json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False)


def main(argv):
    if len(argv) < 4:
        sys.stderr.write("usage: agent_decide.py <store> <lang> <now> <command> [args]\n")
        return 1
    store, lang, now, cmd = argv[:4]
    args = argv[4:]
    code = os.environ.get("AGENT_ASK_LANG") or lang      # the raw Language setting (ask only); lang is zh or en for the text
    lang = "zh" if lang == "zh" else "en"
    try:
        if cmd == "ask" and len(args) >= 2:
            why, opts = (args[2] if len(args) > 2 else ""), args[3:]
            in_language(code, args[0], args[1])
            res = ask(store, now, args[0], args[1], why, opts, os.environ.get("AGENT_ASK_EV", ""))
            print(res)
            ceo = via_ceo()
            if ceo:
                print(fwd_line(ceo, res.split()[0], args[0], args[1], why, lettered(opts)))
                mark_via(store, {int(res.split()[0])}, ceo.get("session"))
        elif cmd == "youdo":
            print("\n".join([DO_HEAD[lang]] + (["**TD%d.** %s" % (i + 1, clean("youdo", a)) for i, a in enumerate(args)] or [NONE[lang]])))
        elif cmd == "decide" and not args:
            print(render(store, lang))
        elif cmd == "answer" and len(args) in (2, 3) and (len(args) == 2 or args[2] == "--via-ceo"):
            print(close(store, now, args[0], args[1], "answered", "answer", len(args) == 3))
        elif cmd == "drop" and len(args) == 2:
            print(close(store, now, args[0], args[1], "dropped", "drop"))
        elif cmd == "told" and not args:
            got = told(store, now)
            if got:
                print("\n".join(got))
        elif cmd == "open" and not args:
            return 0 if open_rows(store) else 1
        elif cmd == "hook" and len(args) == 2:
            try:
                payload = json.load(sys.stdin)
            except ValueError:
                payload = {}
            out = hook(store, lang, args[0], args[1], payload if isinstance(payload, dict) else {})
            if out:
                print(out)
        else:
            raise Refuse("usage: ask \"<question>\" [--opt \"<option>\"]... --rec \"<choice>\" [--why \"<reason>\"] | decide | answer <n> \"<his words>\" [--via-ceo] | drop <n> \"<his words>\"")
    except Refuse as e:
        sys.stderr.write("%s\n" % e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
