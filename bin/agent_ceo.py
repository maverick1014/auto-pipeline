#!/usr/bin/env python3
"""agent_ceo.py - the work behind `agent-file.sh ceo board|questions`: one read-only view over many repos.
Python 3.9, standard library plus the sibling modules.

    agent_ceo.py <root> <now> <lang> board|questions [--json]

The repo list: the ceo_repos= fact of <root>/agent_repo.conf (comma-separated absolute paths); absent or empty:
the list `agent-file.sh repos` prints. The current repo is always in. Nothing is written in any repo (no fetch,
merge, commit, no orca call); a repo that cannot be read gives one row (missing / error: <one line>), the rest still
prints.
"""

import json
import os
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
            "full_run": full_run_of(gitdir), "unheard": unheard_of(gitdir), "open": len(tasks), "tasks": tasks, "questions": asked["count"]}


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
    return "\n".join(out) + "\n"


def main(argv):
    if len(argv) < 4 or argv[3] not in ("board", "questions"):
        sys.stderr.write("usage: agent-file.sh ceo board|questions [--json]\n")
        return 1
    root, now, lang, cmd = argv[0], argv[1], argv[2], argv[3]
    rest = argv[4:]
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
