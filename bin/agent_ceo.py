#!/usr/bin/env python3
"""agent_ceo.py - the work behind `agent-file.sh ceo board|questions|answer`: one view over many repos.
Python 3.9, standard library plus the sibling modules.

    agent_ceo.py <root> <now> <lang> board|questions [--json]
    agent_ceo.py <root> <now> <lang> answer <repo> <n|id> "<his words>"

The repo list: the ceo_repos= fact of <root>/agent_repo.conf (comma-separated absolute paths); absent or empty:
the list `agent-file.sh repos` prints. The current repo is always in. Nothing is written in any repo (no fetch,
merge, commit, no orca call); a repo that cannot be read gives one row (missing / error: <one line>), the rest still
prints. Only `answer` writes (the live CEO only, the owner's words verified from the CEO's own transcript): the answer into
that repo's question store and a CEO ANSWER wake line into its agent_state.txt. Ask rows are listed with the id
<repo>:<n>@<created stamp> (ceo-question-store: the repo's store stays the one source).
"""

import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True      # read only: not even a .pyc beside the scripts
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def real(path):
    return os.path.realpath(os.path.expanduser(path))


def listed(root):
    """The ceo_repos paths of <root>/agent_repo.conf, in order; [] when absent or empty."""
    import agent_conf
    value = agent_conf.repo_conf(root)[0].get("ceo_repos", "")
    return [p.strip() for p in value.split(",") if p.strip()]


def repos_fallback(root):
    """The paths `agent-file.sh repos` prints (this repo and the world's territories)."""
    try:
        out = subprocess.run(["bash", os.path.join(HERE, "agent-file.sh"), "repos"], cwd=root,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return [root]
    return [l.strip() for l in out.stdout.splitlines() if l.strip()] if out.returncode == 0 else [root]


def repo_paths(root):
    """[(name, path as written or real, exists)] each repo once; the current repo included."""
    paths = listed(root) or repos_fallback(root)
    me = real(root)
    if me not in [real(p) for p in paths]:
        paths.insert(0, me)
    out, seen = [], set()
    for p in paths:
        rp = real(p)
        if rp in seen:
            continue
        seen.add(rp)
        out.append((os.path.basename(rp.rstrip("/")) or rp, rp, os.path.isdir(rp)))
    return out


def one_line(exc):
    text = " ".join(str(exc).split()) or exc.__class__.__name__
    return "error: %s" % text[:200]


def check_readable(path):
    """Raise when agent_todo.txt exists and cannot be read as a file (an unreadable one is an error row)."""
    todo = os.path.join(path, "agent_todo.txt")
    if os.path.lexists(todo):
        with open(todo, "rb") as fh:
            fh.read(1)


def manager_of(gitdir):
    lock = os.path.join(gitdir, "agent_main.lock") if gitdir else ""
    if not lock or not os.path.isfile(lock):
        return "none"
    import agent_watchfile as wf
    try:
        with open(lock, encoding="utf-8", errors="replace") as fh:
            word = (fh.read().split() or [""])[0]
        return "alive" if wf.pid_alive(int(word)) else "dead"
    except (OSError, ValueError, OverflowError):
        return "dead"


def watch_of(path, now):
    import agent_watchfile as wf
    status = wf.read_status(path)
    if status is None:
        return "none"
    return "alive" if wf.live(status, wf.parse_time(now)) else "dead"


def unheard_of(gitdir):
    """watch-lost-wake: how many wake lines no watch heard (a follower logged them; the next session watch prints them)."""
    try:
        with open(os.path.join(gitdir, "agent_watch_unheard.txt"), encoding="utf-8", errors="replace") as fh:
            return len([l for l in fh.read().splitlines() if l.strip()])
    except OSError:
        return 0


def full_run_of(gitdir):
    try:
        with open(os.path.join(gitdir, "agent_nightly.json"), encoding="utf-8") as fh:
            st = json.load(fh)
    except (OSError, ValueError, TypeError):
        return "none"
    if not isinstance(st, dict):
        return "none"
    if st.get("result") == "green":
        return "green"
    if st.get("result") == "red":
        failed = st.get("failed")
        return "red %d" % (len(failed) if isinstance(failed, list) else 0)
    return "none"


def board_row(name, path, now, lang):
    import argparse
    import agent_board
    import agent_questions
    import agent_watchfile as wf
    check_readable(path)
    gitdir = wf.git_common_dir(path)
    args = argparse.Namespace(root=path, state_dir=path, cwd=path, now=now, lang="en", host="-", self_mode=False)
    board = agent_board.build(args, records=False)
    tasks = [{"task": board.plain.get(key[3], cells[0]), "status": cells[2]} for key, cells, _i in
             sorted(board.rows, key=lambda r: r[0])]
    asked = agent_questions.Collector(path, path, path, now, lang).collect(False)
    return {"repo": name, "path": path, "status": "ok", "manager": manager_of(gitdir), "watch": watch_of(path, now),
            "full_run": full_run_of(gitdir), "unheard": unheard_of(gitdir), "open": len(tasks), "tasks": tasks,
            "questions": asked["count"] + len(ask_of(name, path))}


def board_data(root, now, lang):
    rows = []
    for name, path, exists in repo_paths(root):
        if not exists:
            rows.append({"repo": name, "path": path, "status": "missing"})
            continue
        try:
            rows.append(board_row(name, path, now, lang))
        except Exception as exc:
            rows.append({"repo": name, "path": path, "status": one_line(exc)})
    return {"repos": rows, "disk_clean": disk_clean_line()}


def disk_clean_line():
    """disk-clean-weekly: the one line of the last disk cleanup run (read only)."""
    try:
        import agent_disk_clean
        return agent_disk_clean.last_line()
    except Exception as exc:
        return "disk clean: unreadable: %s" % one_line(exc)


def board_text(data):
    out = ["CEO BOARD: %d repos" % len(data["repos"]), data["disk_clean"]]
    for r in data["repos"]:
        if r["status"] != "ok":
            out.append("%s | %s" % (r["repo"], r["status"]))
            continue
        out.append("%s | manager %s | watch %s | full run %s | open %d | questions %d"
                   % (r["repo"], r["manager"], r["watch"], r["full_run"], r["open"], r["questions"])
                   + (" | unheard %d (a wake no watch heard: tell the manager to restart its watch)" % r["unheard"]
                      if r.get("unheard") else ""))
        for t in r["tasks"]:
            out.append("  %s: %s" % (t["task"], t["status"]))
    return "\n".join(out) + "\n"


def gitdir_of(path):
    dot = os.path.join(path, ".git")
    if os.path.isdir(dot):
        return dot
    import agent_watchfile as wf
    return wf.git_common_dir(path)


def ask_store(path):
    gd = gitdir_of(path)
    return os.path.join(gd, "agent_ask.txt") if gd else ""


def shown_path():
    return os.path.join(os.path.expanduser("~"), ".auto-pipeline", "ceo_shown.json")


def shown_ids():
    """{question id: epoch it was first printed by a CEO decide}."""
    try:
        with open(shown_path(), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def mark_shown(ids):
    """Record that these ids were printed in a CEO decide (first time only). Never raises."""
    import time
    data = shown_ids()
    new = [i for i in ids if i not in data]
    if not new:
        return
    for i in new:
        data[i] = int(time.time())
    try:
        os.makedirs(os.path.dirname(shown_path()), exist_ok=True)
        tmp = "%s.tmp%d" % (shown_path(), os.getpid())
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, sort_keys=True)
        os.replace(tmp, shown_path())
    except OSError:
        pass


def prune_shown(open_ids):
    """Drop the ids that are no longer open (answered, dropped, asked again) from ceo_shown.json. Never raises."""
    data = shown_ids()
    keep = dict((i, t) for i, t in data.items() if i in set(open_ids))
    if len(keep) == len(data):
        return
    try:
        tmp = "%s.tmp%d" % (shown_path(), os.getpid())
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(keep, fh, sort_keys=True)
        os.replace(tmp, shown_path())
    except OSError:
        pass


def ask_questions(root, skip=()):
    """The open `ask` rows (the repo's own question store) of every repo of the ceo_repos list, minus the repos in skip
    (real paths; the CEO's own questions print first). Each: id, num, title, options [{raw, letter}], rec, why, evidence,
    pointer (the store file and question number: the CEO can always show where it is), created, repo {name, path}.
    A repo that cannot be read adds nothing here (`ceo questions` shows it as its error row)."""
    out = []
    for name, path, exists in repo_paths(root):
        if not exists or real(path) in [real(x) for x in skip if x]:
            continue
        try:
            out += ask_of(name, path)
        except Exception:
            continue
    return out


def ask_of(name, path):
    """The open `ask` rows of one repo (see ask_questions)."""
    import agent_decide
    store = ask_store(path)
    out = []
    for r in agent_decide.open_rows(store) if store else []:
        opts = [{"raw": o, "letter": o[:1], "text": o[3:].strip(), "rec": False} for o in r["opts"]]
        out.append({"id": agent_decide.qid(name, r), "num": r["n"], "title": r["q"], "options": opts, "rec": r["rec"],
                    "why": r["why"], "created": r["at"], "evidence": r["ev"] or "none given; see the store",
                    "pointer": "%s Q%d" % (store, r["n"]), "repo": {"name": name, "path": path}})
    return out


def questions_data(root, now, lang):
    import agent_questions
    repos, found = [], []
    for name, path, exists in repo_paths(root):
        if not exists:
            repos.append({"repo": name, "path": path, "status": "missing", "count": 0})
            continue
        try:
            check_readable(path)
            data = agent_questions.Collector(path, path, path, now, lang).collect(False)
            qs = []
            for q in data["questions"]:
                d = agent_questions.public(q)
                d["id"] = "%s:%s" % (name, d["id"])
                d["repo"] = {"name": name, "path": path}
                qs.append(d)
            for a in ask_of(name, path):
                qs.append({"id": a["id"], "title": a["title"], "kind": "ask", "options": a["options"], "rec": a["rec"],
                           "evidence": a["evidence"], "pointer": a["pointer"], "repo": a["repo"]})
            found += qs
            repos.append({"repo": name, "path": path, "status": "ok", "count": len(qs)})
        except Exception as exc:
            repos.append({"repo": name, "path": path, "status": one_line(exc), "count": 0})
    for i, q in enumerate(found, 1):
        q["n"] = i
    return {"count": len(found), "repos": repos, "questions": found}


def questions_text(data):
    out = ["QUESTIONS: %d" % data["count"]]
    for r in data["repos"]:
        mine = [q for q in data["questions"] if q["repo"]["path"] == r["path"]]
        if r["status"] != "ok":
            out += ["", "== %s: %s" % (r["repo"], r["status"])]
            continue
        if not mine:
            continue
        out += ["", "== %s (%s)" % (r["repo"], r["path"])]
        for q in mine:
            out.append("%d. [%s] %s" % (q["n"], q["id"], q["title"]))
            for o in q["options"]:
                if o.get("rec"):
                    out.append("   recommended: %s. %s" % (o["letter"], o["text"]))
            if q.get("kind") == "ask":
                out.append("   recommended: %s | evidence: %s | store: %s" % (q["rec"], q["evidence"], q["pointer"]))
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- answer

REF = re.compile(r"^(?:([^:@\s]+):)?Q?(\d+)(?:@(\d{1,12}(?:-\d+)?))?$")


def verify_words(ceo_repo, words, question):
    """(True, "") when the words are the owner's own, typed in the CEO's session (agent-owner-order.sh verify, the same check as
    a relayed owner order); else (False, one line why). A short answer needs the question it answered (--question)."""
    import contextlib
    import io
    import agent_owner_order as oo
    short = oo.width(words) < oo.conf_number("owner_order_min_chars", oo.DEFAULT_MIN_CHARS)
    why = "not found"
    for repo in [ceo_repo]:     # the registered CEO's own session folder, never the caller's cwd
        args = ["--repo", repo, "--quote", words] + (["--question", question] if short else [])
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = oo.verify(args)
        except oo.Usage as exc:
            return False, str(exc)
        if rc == 0:
            return True, ""
        why = " ".join(buf.getvalue().split()) or why
    return False, why


def cmd_answer(root, now, args):
    """ceo answer <repo> <n|id> "<words>": returns (exit code, lines)."""
    import contextlib
    import io
    import agent_decide
    import agent_state
    if len(args) != 3:
        return 1, ["usage: agent-file.sh ceo answer <repo> <n|id> \"<his words>\""]
    name, ref, words = args
    ceo = agent_decide.is_ceo()
    if not ceo:
        return 1, ["ceo answer refused: only the live registered CEO files an answer (no live CEO, or this is not its session)"]
    m = REF.match(ref.strip())
    if not m:
        return 1, ["ceo answer refused: the question is a number (3) or an id (repo:3@202612171005), got: %s" % ref]
    if m.group(1) and m.group(1) != name:
        return 1, ["ceo answer refused: the id names repo %s, not %s" % (m.group(1), name)]
    num, stamp = int(m.group(2)), m.group(3) or ""
    found = [(n, p, ok) for n, p, ok in repo_paths(root) if name in (n, p)]
    if not found:
        return 1, ["ceo answer refused: no repo %s in the CEO's list (ceo_repos)" % name]
    rname, path, ok = found[0]
    if not ok:
        return 1, ["ceo answer refused: repo %s is missing: %s" % (rname, path)]
    store = ask_store(path)
    rows = [r for r in agent_decide.read_store(store) if r["n"] == num] if store else []
    live = [r for r in rows if r["state"] == "open"]
    if not live:
        what = ("already %s" % rows[-1]["state"]) if rows else "not a question of that repo"
        return 1, ["ceo answer refused: %s Q%d is %s, nothing filed (list the questions again)" % (rname, num, what)]
    row = live[-1]
    if stamp and stamp != agent_decide.row_stamp(row):
        return 1, ["ceo answer refused: %s Q%d was asked again or changed (now %s, your id says %s); nothing filed"
                   % (rname, num, agent_decide.row_stamp(row), stamp)]
    if not stamp and agent_decide.qid(rname, row) not in shown_ids():
        return 1, ["ceo answer refused: %s Q%d was never shown to the owner in a CEO reply (a bare number cannot be checked): "
                   "use its full id %s from agent-file.sh decide; nothing filed" % (rname, num, agent_decide.qid(rname, row))]
    good, why = verify_words(ceo.get("repo") or root, words, row["q"])
    if not good:
        return 1, ["ceo answer refused: these are not the owner's words (%s); nothing filed" % why[:200]]
    try:
        agent_decide.answer_ceo(store, now, num, stamp or agent_decide.row_stamp(row), words)   # a bare number is pinned to the row checked above
    except agent_decide.Refuse as exc:
        return 1, ["ceo answer refused: %s" % exc]
    qid = agent_decide.qid(rname, row)
    mark_shown([qid])
    wake = "CEO ANSWER %s Q%d: %s" % (qid, num, words)
    out = ["ANSWER FILED: %s Q%d (%s) in %s" % (rname, num, qid, store)]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            agent_state.add(path, now, [wake])
        out.append("WAKE: line written in %s/agent_state.txt" % path)
    except Exception as exc:
        out.append("WAKE FAILED: %s (the answer is filed; the manager reads it at its next start)" % one_line(exc))
    state = manager_of(gitdir_of(path))
    if state == "alive":
        out.append("SEND NOW: SendMessage to \"%s Manager\": CEO answered Q%d (%s): read agent-file.sh questions"
                   % (rname, num, qid))
        out.append("(the manager is alive and its watch does not read the main agent_state.txt: this message is what wakes it; "
                   "the answer itself is filed in its store either way)")
    else:
        out.append("manager closed: the answer waits in the store; its next start prints ANSWERED while you were away: Q%d" % num)
    return 0, out


def main(argv):
    if len(argv) < 4 or argv[3] not in ("board", "questions", "answer"):
        sys.stderr.write("usage: agent-file.sh ceo board|questions [--json] | answer <repo> <n|id> \"<his words>\"\n")
        return 1
    root, now, lang, cmd = argv[0], argv[1], argv[2], argv[3]
    rest = argv[4:]
    if cmd == "answer":
        code, lines = cmd_answer(real(root), now, rest)
        sys.stdout.write("".join(l + "\n" for l in lines)) if code == 0 else sys.stderr.write("".join(l + "\n" for l in lines))
        return code
    if rest not in ([], ["--json"]):
        sys.stderr.write("ceo %s: unknown argument: %s (only --json)\n" % (cmd, " ".join(r for r in rest if r != "--json")))
        return 1
    data = (board_data if cmd == "board" else questions_data)(real(root), now, "zh" if lang == "zh" else "en")
    if rest:
        sys.stdout.write(json.dumps(data, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write((board_text if cmd == "board" else questions_text)(data))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
