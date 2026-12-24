#!/usr/bin/env python3
"""agent-allocate.sh: the queue waiter (requirements/machine-pool.md). Where does a job go?

    agent-allocate.sh <job kind> [--repo <path>] [--mb N]     one line: <machine|local|queue> <reason>
    agent-allocate.sh --list                                  read only: this machine and each Extra machine: repos, size

Rules: no Extra machines = `local` at once, no remote call and no room call. Never remote: kind e2e or local, a repo in
the Configure list "Tests: never send these repos to another machine". Else the room of every listed machine and of this
one is read in parallel (the room rule `agent-room.sh check`, on a machine through ONE short Orca terminal, or one ssh
call when Orca does not answer for it and an ssh host is the same machine, or the entry is `ssh:`: agent_remote.py), a
machine without the repo or not reachable is skipped, the machine with the most free MB wins, no room anywhere = `queue`.
The repo is looked up with `orca repo list --environment <name>` (no terminal needed), or in the machine's home over ssh.
"""

import base64
import concurrent.futures
import os
import re
import subprocess
import sys
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import agent_conf  # noqa: E402
import agent_nightly as nightly  # noqa: E402
import agent_remote as remote  # noqa: E402

E2E_KIND_WORDS = re.compile(r"playwright|cypress|puppeteer|selenium|chromium|chrome|e2e", re.I)
PINNED_LOCAL = ("local",)                 # job kinds that never go to another machine (an E2E word in the kind is too)
PROBE_TITLE = "ap-allocate-probe"         # fixed title prefix of the probe terminal: a left-over one is found and closed by it
MACHINE_S = 60                            # total limit per machine (the caller's Bash call times out at 120 s)


OPEN = {}                                 # probe terminals made and not yet closed: handle -> environment
TOKEN = uuid.uuid4().hex[:12]             # this run's token: in every probe title and every probe answer line


class Budget:
    """One time budget (seconds, AGENT_ALLOCATE_MACHINE_S) counted from its creation: every call takes what is left."""

    def __init__(self, seconds=None):
        self.end = time.time() + (env_float("AGENT_ALLOCATE_MACHINE_S", MACHINE_S) if seconds is None else seconds)

    def left(self):
        return self.end - time.time()

    def t(self, cap):
        """A call timeout: at most CAP, at most what is left, at least 1 s."""
        return max(1.0, min(cap, self.left()))


def env_float(name, default):
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return float(default)


def wait_s():
    """The total wait for the results: the machine budget plus a grace (AGENT_ALLOCATE_GRACE_S, 10 s)."""
    return env_float("AGENT_ALLOCATE_MACHINE_S", MACHINE_S) + env_float("AGENT_ALLOCATE_GRACE_S", 10)


def room_cmd():
    return os.environ.get("AGENT_ALLOCATE_ROOM") or os.path.join(HERE, "agent-room.sh")


def never_remote(root):
    """True when this repo is in the Configure list 'Tests: never send these repos to another machine'."""
    if not root:
        return False
    try:
        raw = str(agent_conf.get("test_run_never_remote") or "")
    except Exception:
        return False
    never = [os.path.basename(os.path.expanduser(i.strip()).rstrip("/")).lower() for i in raw.split(",") if i.strip()]
    return bool(never) and (os.path.basename(nightly.main_root(root)).lower() in never
                            or nightly.repo_label(root).lower() in never)


def repo_names(root):
    return {os.path.basename(nightly.main_root(root)).lower(), nightly.repo_label(root).lower()}


def repos_on(env, budget):
    """(paths, why): the repo folders Orca knows on the machine, else those found in its home over ssh (it has an ssh
    host); None and the reason (both methods named) when neither answers. An `ssh:` entry is never asked through Orca.
    The method that answered is kept for probe_remote."""
    force, bare = remote.split(env)
    data, why = None, ""
    if force != "ssh":
        data, why = nightly.orca_call(["repo", "list", "--environment", bare, "--json"], budget.t(20))
    if data is None:
        if not remote.alias(env):
            return None, "; ".join(t for t in (why, remote.no_ssh_why(env)) if t)
        paths, why_ssh = remote.repo_paths(env, budget.t(20))
        if paths is None:
            return None, why_ssh if force == "ssh" else "orca: %s; %s" % (why or "no answer", why_ssh)
        remote.note_method(env, "ssh")
        return paths, ""
    remote.note_method(env, "orca")
    rows = nightly.result_of(data).get("repos") or []
    return [str(r.get("path")) for r in rows if isinstance(r, dict) and r.get("path")], ""


def find_repo(paths, names):
    for path in paths:
        if os.path.basename(path.rstrip("/")).lower() in names:
            return path
    return ""


def probe_script(token, mb):
    """The shell text that runs on the machine: the room rule and the size, one line APALLOC <token> <rc> <free MB> <cores> <RAM MB> <disk GB> <reason>."""
    return (
        'D="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"\n'
        'R=$(ls -d "$D"/plugins/cache/*/auto-pipeline/*/bin/agent-room.sh "$HOME"/.claude/plugins/cache/*/auto-pipeline/*/bin/agent-room.sh 2>/dev/null | sort -V | tail -n 1)\n'
        'if [ -z "$R" ]; then C=9; F=0; W=no_agent-room.sh_on_the_machine; else\n'
        '  W=$("$R" check %s 2>&1); C=$?\n'
        '  W=$(printf %%s "$W" | tail -n 1 | tr -c "A-Za-z0-9:.%%-" _)\n'
        '  F=$("$R" numbers 2>/dev/null | awk \'{print $3-$1-$2}\'); fi\n'
        '[ -n "$F" ] || F=0\n'
        'N=$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 0)\n'
        'M=$(sysctl -n hw.memsize 2>/dev/null | awk \'{print int($1/1048576)}\')\n'
        '[ -n "$M" ] || M=$(awk \'/MemTotal/{print int($2/1024)}\' /proc/meminfo 2>/dev/null)\n'
        'G=$(df -k . 2>/dev/null | awk \'NR==2{print int($4/1048576)}\')\n'
        'echo "APALLOC %s $C $F $N ${M:-0} ${G:-0} $W"\n'
    ) % (mb, token)


def close_probe(env, handle, budget):
    data, why = nightly.orca_call(["terminal", "close", "--terminal", handle, "--environment", remote.orca_name(env), "--json"], budget.t(10))
    if data is None:
        sys.stderr.write("agent-allocate.sh: could not close the probe terminal %s on %s (%s)\n" % (handle, env, why))
    else:
        OPEN.pop(handle, None)


def close_left_over(env, title, budget):
    """A create that timed out may still have made a terminal: list once, close only the one titled with THIS run's token."""
    data, why = nightly.orca_call(["terminal", "list", "--environment", remote.orca_name(env), "--json"], budget.t(10))
    if data is None:
        sys.stderr.write("agent-allocate.sh: could not list the terminals on %s to find a probe left over (%s)\n" % (env, why))
        return
    rows = nightly.result_of(data).get("terminals")
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict) and row.get("handle") and str(row.get("title") or "") == title:
            close_probe(env, str(row["handle"]), budget)


def cleanup_open():
    """Best effort before the exit: close every probe terminal still known, within 10 s in all."""
    budget = Budget(10)
    for handle, env in list(OPEN.items()):
        close_probe(env, handle, budget)


def read_tail(env, handle, budget):
    """The tail lines of the terminal, one direct `orca terminal read` whose timeout is the time left."""
    data, _ = nightly.orca_call(["terminal", "read", "--terminal", handle, "--limit", "50", "--environment", remote.orca_name(env),
                                 "--json"], budget.t(10))
    tail = (nightly.result_of(data).get("terminal") or {}).get("tail") if data else None
    return tail if isinstance(tail, list) else []


def probe_ssh(env, path, mb, budget):
    """The same answer as probe_remote, from ONE ssh call that runs the probe script in the repo folder PATH."""
    rc, out, err = remote.ssh_run(env, probe_script(TOKEN, mb), budget.t(30), cwd=path)
    pattern = re.compile(r"^APALLOC %s (\d+) (-?\d+) (\d+) (\d+) (\d+) (\S*)\s*$" % TOKEN)
    for line in out.splitlines():
        m = pattern.match(line.strip())
        if m:
            rc, free, cores, ram, disk, reason = m.groups()
            return {"ok": rc == "0", "free": int(free), "cores": int(cores), "ram_mb": int(ram),
                    "disk_gb": int(disk), "why": reason.replace("_", " ")}
    return {"ok": None, "why": "no answer from the probe (%s)" % remote.ssh_why(err)}


def probe_remote(env, path, mb, budget):
    """The room and size of machine ENV, through one short Orca terminal on its repo folder PATH (closed after), or
    through ssh when that is the method that answered for it.
    A dict {ok, free, cores, ram_mb, disk_gb, why}; ok None = the probe itself failed (why says how).
    Every call takes the time left of BUDGET; 10 s of it stay for the close."""
    if remote.METHODS.get(env) == "ssh":
        return probe_ssh(env, path, mb, budget)
    start = time.time()
    b64 = base64.b64encode(probe_script(TOKEN, mb).encode("utf-8")).decode("ascii")
    title = "%s-%s" % (PROBE_TITLE, TOKEN)
    data, why = nightly.orca_call(["terminal", "create", "--environment", remote.orca_name(env), "--worktree", "path:" + path,
                                   "--title", title,
                                   "--command", "echo %s | base64 -d | sh" % b64, "--json"], budget.t(30))
    handle = (nightly.result_of(data).get("terminal") or {}).get("handle") if data else None
    if not handle:
        close_left_over(env, title, budget)
        return {"ok": None, "why": "no terminal (%s)" % (why or "no handle")}
    OPEN[handle] = env
    pattern = re.compile(r"^APALLOC %s (\d+) (-?\d+) (\d+) (\d+) (\d+) (\S*)\s*$" % TOKEN)
    try:
        while True:
            for line in read_tail(env, handle, budget):
                m = pattern.match(str(line).strip())
                if m:
                    rc, free, cores, ram, disk, reason = m.groups()
                    return {"ok": rc == "0", "free": int(free), "cores": int(cores), "ram_mb": int(ram),
                            "disk_gb": int(disk), "why": reason.replace("_", " ")}
            if budget.left() <= 10 or time.time() - start >= env_float("AGENT_ALLOCATE_PROBE_S", 20):
                return {"ok": None, "why": "no answer from the probe in %d s" % (time.time() - start)}
            time.sleep(env_float("AGENT_ALLOCATE_POLL_S", 0.5))
    finally:
        close_probe(env, handle, budget)


def phys_ram_mb():
    try:
        return int(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1048576)
    except (ValueError, OSError, AttributeError):
        return 0


def probe_local(mb, budget=None):
    """The room of this machine by the room rule (its `check` and `numbers`), within the budget."""
    budget = budget or Budget()
    cmd = room_cmd()
    try:
        chk = subprocess.run([cmd, "check", str(mb)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, universal_newlines=True, timeout=budget.t(30))
        num = subprocess.run([cmd, "numbers"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, universal_newlines=True, timeout=budget.t(30))
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": None, "why": "the room rule failed (%s)" % (exc.__class__.__name__)}
    free = 0
    parts = num.stdout.split()
    if num.returncode == 0 and len(parts) >= 3:
        try:
            free = int(parts[2]) - int(parts[0]) - int(parts[1])
        except ValueError:
            free = 0
    lines = chk.stdout.strip().splitlines()
    return {"ok": chk.returncode == 0, "free": free, "cores": os.cpu_count() or 0, "ram_mb": phys_ram_mb(),
            "disk_gb": 0, "why": lines[-1] if lines else "no answer"}


def gb(mb):
    return "%g GB" % round(mb / 1024.0, 1)


def one_machine(env, names, mb):
    """Check one listed machine: (env, result) with result["skip"] set when it cannot take the job (an error too)."""
    try:
        return one_machine_try(env, names, mb)
    except Exception as exc:
        return env, {"skip": "check failed (%s: %s)" % (exc.__class__.__name__, exc)}


def one_machine_try(env, names, mb):
    budget = Budget()                          # one budget for this machine: repo list, create, reads, close
    paths, why = repos_on(env, budget)
    if paths is None:
        return env, {"skip": "unreachable (%s)" % (why or "no answer")}
    path = ""
    if names:
        path = find_repo(paths, names)
        if not path:
            return env, {"skip": "no repo %s there" % sorted(names)[0]}
    path = path or (paths[0] if paths else "")
    if not path:
        return env, {"skip": "no repo known there"}
    res = probe_remote(env, path, mb, budget)
    if res["ok"] is None:
        res["skip"] = "probe failed: " + res["why"]
    elif not res["ok"]:
        res["skip"] = "no room: " + res["why"]
    return env, res


def default_root():
    """The git top folder of the current folder, "" outside any repo."""
    return nightly.git(os.getcwd(), "rev-parse", "--show-toplevel")


def allocate(kind, root, mb):
    machines = agent_conf.extra_machines()
    if not machines:
        return "local no extra machines"
    if kind.lower() in PINNED_LOCAL or E2E_KIND_WORDS.search(kind):
        return "local %s jobs never go to another machine" % kind
    root = root or default_root()
    if not root:
        return "local no repo known (no --repo, not inside a repo): nothing is sent blind"
    if never_remote(root):
        return "local this repo is in the never-remote list"
    machines = remote.machines()                 # one machine listed twice is one candidate
    names = repo_names(root)
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=len(machines) + 1)
    deadline = time.time() + wait_s()            # ONE deadline for every result wait, not one per wait
    mine = pool.submit(probe_local, mb)
    theirs = [(m, pool.submit(one_machine, m, names, mb)) for m in machines]
    results = {}
    for m, f in theirs:
        try:
            results[m] = f.result(timeout=max(0.0, deadline - time.time()))[1]
        except Exception as exc:
            results[m] = {"skip": "no answer in time (%s)" % (exc.__class__.__name__)}
    try:
        me = mine.result(timeout=max(0.0, deadline - time.time()))
    except Exception as exc:
        me = {"ok": None, "why": "the room rule gave no answer (%s)" % exc.__class__.__name__}
    pool.shutdown(wait=False)
    cands, notes = [], []
    for order, name in enumerate(machines):
        res = results[name]
        if res.get("skip"):
            notes.append("%s skipped: %s" % (name, res["skip"]))
        else:
            cands.append((-res["free"], order, name, res))
    if me.get("ok"):
        cands.append((-me["free"], len(machines), "local", me))
    elif me.get("ok") is False:
        notes.append("local no room: %s" % me["why"])
    else:
        notes.append("local skipped: %s" % me["why"])
    if not cands:
        return "queue no machine has room (%s)" % "; ".join(notes)
    cands.sort(key=lambda c: c[:2])
    _, _, name, res = cands[0]
    others = ["%s %d MB" % (c[2], c[3]["free"]) for c in cands[1:]]
    why = "most room, %d MB free" % res["free"]
    return "%s %s" % (name, "; ".join([why] + (["next: " + ", ".join(others)] if others else []) + notes))


def list_machines(root):
    names = repo_names(root) if root else set()
    lines = ["local this machine, %d cores, %s RAM" % (os.cpu_count() or 0, gb(phys_ram_mb()))]
    machines = remote.machines()

    def view(env):
        budget = Budget()
        paths, why = repos_on(env, budget)
        route = remote.route(env)
        if paths is None:
            return "%s route %s, unreachable (%s)" % (env, route, why or "no answer")
        shown = ", ".join("%s (%s)" % (os.path.basename(p.rstrip("/")), p) for p in paths) or "none"
        size = "size unknown"
        if paths:
            res = probe_remote(env, paths[0], "unknown", budget)
            if res["ok"] is not None:
                size = "%d cores, %s RAM, %d GB disk free" % (res["cores"], gb(res["ram_mb"]), res["disk_gb"])
            else:
                size = "size unknown (%s)" % res["why"]
        return "%s route %s, answers over %s; %s; repos: %s" % (env, route, remote.METHODS.get(env), size, shown)

    if machines:
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=len(machines))
        futures = [(m, pool.submit(view, m)) for m in machines]
        deadline = time.time() + wait_s()
        for m, f in futures:
            try:
                lines.append(f.result(timeout=max(0.0, deadline - time.time())))
            except Exception as exc:
                lines.append("%s skipped: check failed (%s)" % (m, exc.__class__.__name__))
        pool.shutdown(wait=False)
    return lines


def main(argv):
    kind, root, mb, listing = "", "", "unknown", False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--list":
            listing = True
        elif a == "--repo" and i + 1 < len(argv):
            root = argv[i + 1]
            i += 1
        elif a == "--mb" and i + 1 < len(argv):
            mb = argv[i + 1]
            if mb != "unknown" and not re.fullmatch(r"\d+", mb):
                sys.stderr.write("agent-allocate.sh: --mb is a whole number of MB or unknown\n")
                return 2
            i += 1
        elif not a.startswith("-") and not kind:
            kind = a
        else:
            sys.stderr.write("usage: agent-allocate.sh <job kind> [--repo <path>] [--mb N] | --list\n")
            return 2
        i += 1
    if listing:
        print("\n".join(list_machines(root)))
        return 0
    if not kind:
        sys.stderr.write("usage: agent-allocate.sh <job kind> [--repo <path>] [--mb N] | --list\n")
        return 2
    print(allocate(kind, root, mb))
    return 0


def finish(code):
    """Flush the answer, close the probe terminals still known (best effort), and leave at once: a stuck thread never holds the process."""
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        cleanup_open()
    finally:
        sys.stderr.flush()
        os._exit(code)


def run(argv, leave=finish):
    """main() with a net: any exception still reaches finish(), so the probe terminals are closed."""
    try:
        code = main(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    except BaseException as exc:
        sys.stderr.write("agent-allocate.sh: failed (%s: %s)\n" % (exc.__class__.__name__, exc))
        code = 1
    leave(code)


if __name__ == "__main__":
    run(sys.argv[1:])
