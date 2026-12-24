#!/usr/bin/env python3
"""The transport layer to another remote machine (requirements/remote-ssh-transport.md, requirements/settings-cleanup.md 1).

A machine is reached through Orca (`orca ... --environment <name>`) or through ssh (`ssh <alias>`). The one setting
"Other remote machines (Auto job allocation)" lists `<name>`, `ssh:<alias>` or `orca:<name>` (agent_conf.extra_machines); the entry as typed is the
machine's name everywhere, and only the bare name (orca_name) goes to orca. The route is found here, once per process:
Orca first when it answers, else the ssh host that is the same machine when `ssh -o BatchMode=yes <host> true` answers,
else "" (unreachable). The ssh host of a plain name is the Host of .ssh/config at the address Orca knows for it, or,
when Orca knows no such name, the Host of that name. An Orca name and an ssh entry at one address are one machine
(machines). The callers (agent_allocate, agent_nightly) ask `method(name)` and use the Orca calls they always had, or
the ssh functions below: run a script on the machine, list the repos in its home, make / list / remove a worktree of a
repo. Nothing here starts a terminal.
"""

import glob
import ipaddress
import json
import os
import re
import shlex
import socket
import subprocess
import sys
import threading
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import agent_conf  # noqa: E402

CHECK_S = 15                                  # the reachability check of either method
SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=30"]
WORKTREES = ".claude/agent-remote-worktrees"  # under the machine's $HOME: every worktree an ssh run makes
METHODS = {}                                  # entry -> "orca" | "ssh": the method found for it in this process
FORCED = ("ssh", "orca")                      # the prefixes of an entry that fix its route
INCLUDE_DEPTH = 16                            # Include inside Include in .ssh/config: deeper is not followed
SEEN = {}                                     # every lookup of this process: the lists, the addresses, the ssh host of an entry
PARTNERS = {}                                 # Orca entry -> the listed ssh host at its address (machines)
LOCK = threading.RLock()                      # the lookups run from several threads (agent_allocate)


def orca_json(args, timeout):
    """The parsed JSON of one orca call, or None (not installed, a failure, not ok, timeout)."""
    try:
        res = subprocess.run(["orca"] + args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, universal_newlines=True, timeout=timeout)
        data = json.loads(res.stdout) if res.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if isinstance(data, dict) and data.get("ok") is False:
        return None
    return data


def split(entry):
    """(forced route, bare name) of an entry: ("ssh", "x") for `ssh:x`, ("orca", "x") for `orca:x`, ("", x) else."""
    head, sep, tail = str(entry).partition(":")
    if sep and head in FORCED:
        return head, tail.strip()
    return "", str(entry)


def orca_name(entry):
    """The bare name of an entry: what `--environment` (orca) and a Host line (ssh) know."""
    return split(entry)[1]


def _once(key, make):
    with LOCK:
        if key not in SEEN:
            SEEN[key] = make()
        return SEEN[key]


def endpoint_host(row):
    """The host of the preferred endpoint of one `orca environment list` row (the first one when none is marked), or
    "". An older endpoint never counts: its address may belong to another machine now."""
    points = [p for p in row.get("endpoints") or [] if isinstance(p, dict)]
    marked = row.get("preferredEndpointId")
    point = next((p for p in points if p.get("id") == marked), None) if marked else (points[0] if points else None)
    try:
        return urllib.parse.urlsplit(str((point or {}).get("endpoint") or "")).hostname or ""
    except ValueError:
        return ""


def fetch_environments(env=None):
    """({Orca environment name: address or ""}, "") of `orca environment list --json`, or (None, why)."""
    what = "orca environment list"
    try:
        res = subprocess.run(["orca", "environment", "list", "--json"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
                             timeout=CHECK_S, env=env)
    except FileNotFoundError:
        return None, "%s: orca is not installed" % what
    except (OSError, subprocess.SubprocessError) as exc:
        return None, "%s: %s" % (what, exc.__class__.__name__)
    try:
        data = json.loads(res.stdout) if res.returncode == 0 else None
    except ValueError:
        data = None
    inner = data.get("result") if isinstance(data, dict) and data.get("ok") is not False else None
    rows = inner.get("environments") if isinstance(inner, dict) else None
    if not isinstance(rows, list):
        return None, "%s: %s" % (what, ssh_why(res.stderr)[:160] if res.stderr.strip() else "no list")
    return {str(r["name"]): endpoint_host(r) for r in rows if isinstance(r, dict) and r.get("name")}, ""


def fetch_ssh_hosts(env=None):
    """(names, why): the names on the Host lines of the ssh config file (.ssh/config)
    and the files it includes, patterns (* ? !) left
    out. why is "" unless a file could not be read."""
    env = os.environ if env is None else env
    home = env.get("HOME") or os.path.expanduser("~")
    base = os.path.join(home, ".ssh")
    names, done, problems = [], set(), []

    def read(path, depth):
        real = os.path.realpath(path)
        if real in done or depth > INCLUDE_DEPTH:
            return
        done.add(real)
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                lines = fh.read().splitlines()
        except FileNotFoundError:
            return
        except OSError as exc:
            problems.append("%s cannot be read (%s)" % (path, exc.strerror or exc.__class__.__name__))
            return
        for line in lines:
            found = re.match(r"\s*([A-Za-z]+)(?:\s*=\s*|\s+)(.*)$", line)
            if not found or found.group(1).lower() not in ("host", "include"):
                continue
            try:
                words = shlex.split(found.group(2), comments=True)
            except ValueError:
                continue
            for word in words:
                if found.group(1).lower() == "host":
                    if not re.search(r"[*?!]", word) and word not in names:
                        names.append(word)
                    continue
                if word.split("/", 1)[0] == "~":
                    word = home + word[1:]
                for other in sorted(glob.glob(os.path.join(base, word))):      # an absolute word stays as it is
                    read(other, depth + 1)

    read(os.path.join(base, "config"), 0)
    return names, "; ".join(problems)


def fetch_ssh_address(host, env=None):
    """(address, why): the `hostname` line of `ssh -G <host>`, which connects to nothing."""
    try:
        res = subprocess.run(["ssh", "-G", "--", host], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, universal_newlines=True, timeout=CHECK_S, env=env)
    except (OSError, subprocess.SubprocessError) as exc:
        return "", "ssh -G %s: %s" % (host, exc.__class__.__name__)
    for line in res.stdout.splitlines() if res.returncode == 0 else []:
        key, _, value = line.partition(" ")
        if key == "hostname" and value.strip():
            return value.strip(), ""
    return "", "ssh -G %s: %s" % (host, ssh_why(res.stderr))


def environments():
    return _once(("environments",), fetch_environments)


def ssh_hosts():
    return _once(("hosts",), fetch_ssh_hosts)


def ssh_address(host):
    return _once(("address", host), lambda: fetch_ssh_address(host))


def _ips(host):
    """The IP addresses HOST resolves to, empty when it does not."""
    try:
        found = {str(item[4][0]).split("%")[0] for item in socket.getaddrinfo(host, None)}
        return {ipaddress.ip_address(ip) for ip in found}
    except (OSError, ValueError):
        return set()


def same_address(a, b):
    """True when A and B name one machine by address: equal text (case and a trailing dot ignored) or a common IP.
    Empty, not resolvable or loopback (also a name that resolves to it): False, a tunnel or a local VM proves nothing."""
    x, y = (str(v or "").strip().rstrip(".").lower() for v in (a, b))
    if not x or not y or "localhost" in (x, y):
        return False
    ours, theirs = _ips(x), _ips(y)
    for ip in ours | theirs:
        if (getattr(ip, "ipv4_mapped", None) or ip).is_loopback:
            return False
    return x == y or bool(ours & theirs)


def host_at(address, hosts, name, address_of):
    """(host, why): the first of HOSTS at ADDRESS, the one called NAME before the others; "" when none. why holds the
    lookups that failed."""
    problems = []
    for host in sorted(hosts, key=lambda h: h != name):
        found, why = address_of(host)
        if same_address(found, address):
            return host, ""
        if why:
            problems.append(why)
    return "", "; ".join(problems[:2])


def _find_ssh(entry):
    """(ssh host or "", why there is none, the lookups that failed) of one entry."""
    force, name = split(entry)
    if force == "ssh":
        return name, "", ""
    if force == "orca":
        return "", "", ""
    listed, list_why = environments()
    hosts, hosts_why = ssh_hosts()
    if listed is not None and name in listed:
        if not listed[name]:
            why = "Orca gives no address for it, so no ssh host can be matched"
            return "", why, hosts_why
        host, address_why = host_at(listed[name], hosts, name, ssh_address)
        if host:
            return host, "", ""
        failed = "; ".join(t for t in (address_why, hosts_why) if t)
        why = "no ssh host in .ssh/config at its address %s" % listed[name]
        return "", "; ".join(t for t in (why, failed) if t), failed
    if name in hosts:
        return name, "", ""
    failed = "; ".join(t for t in (list_why, hosts_why) if t)
    why = "no Orca environment and no ssh host of that name in .ssh/config (an entry ssh:<alias> names an ssh host)"
    return "", "; ".join(t for t in (why, failed) if t), failed


def _ssh_of(entry):
    with LOCK:
        if entry in PARTNERS:
            return PARTNERS[entry], "", ""

        def find():
            try:
                return _find_ssh(entry)
            except Exception as exc:
                why = "the ssh host lookup failed (%s: %s)" % (exc.__class__.__name__, exc)
                return "", why, why
        return _once(("ssh", entry), find)


def alias(name):
    """The ssh host of the machine NAME (an entry), "" when none."""
    return _ssh_of(name)[0]


def no_ssh_why(name):
    """Why the entry NAME has no ssh host ("" when it has one, or is `orca:`)."""
    return _ssh_of(name)[1]


def machines():
    """The other remote machines of this process: the listed entries, an ssh entry at the address of an Orca entry folded into
    it (the Orca entry's name, at the place of the first of the two; that ssh host is used when Orca does not answer).
    Fewer than two entries, or none that is ssh: the list as it is, nothing looked up."""
    entries = agent_conf.extra_machines()
    if len(entries) < 2:
        return entries
    return list(_once(("machines",) + tuple(entries), lambda: _fold(entries)))


def _fold(entries):
    hosts = ssh_hosts()[0] if any(split(e)[0] != "ssh" for e in entries) else []

    def may_be_ssh(entry):
        force, name = split(entry)
        return force == "ssh" or (not force and name in hosts)

    if not any(may_be_ssh(e) for e in entries) or all(split(e)[0] == "ssh" for e in entries):
        return entries
    listed = environments()[0] or {}
    orcas = [e for e in entries if split(e)[0] != "ssh" and listed.get(orca_name(e))]
    folded = {}                                              # ssh entry -> Orca entry
    for entry in orcas:
        free = [e for e in entries if may_be_ssh(e) and e not in folded and (split(e)[0] or orca_name(e) not in listed)]
        host, _why = host_at(listed[orca_name(entry)], [orca_name(e) for e in free], orca_name(entry), ssh_address)
        if host:
            found = next(e for e in free if orca_name(e) == host)
            folded[found] = entry
            PARTNERS[entry] = host
    out = []
    for entry in entries:
        entry = folded.get(entry, entry)
        if entry not in out:
            out.append(entry)
    return out


def route(name):
    """"orca", "ssh", "orca+ssh" or "none" for the entry NAME: Orca when it answered for it or lists it, ssh when a host
    is found."""
    force, bare = split(name)
    parts = []
    if force != "ssh" and (METHODS.get(name) == "orca" or bare in (environments()[0] or {})):
        parts.append("orca")
    if alias(name):
        parts.append("ssh")
    return "+".join(parts) or "none"


def check_note(name):
    """What the reachability check tried, for the one line that says a machine did not answer."""
    force, _bare = split(name)
    tried = ["orca terminal list, %d s" % CHECK_S] if force != "ssh" else []
    a, _why, failed = _ssh_of(name)
    if a:
        tried.append("ssh %s BatchMode, %d s" % (a, CHECK_S))
    elif failed:
        tried.append("no ssh host found: %s" % failed)
    return "; ".join(tried)


def reset():
    with LOCK:
        METHODS.clear()
        SEEN.clear()
        PARTNERS.clear()


def note_method(name, method):
    """A caller that found out (an Orca call answered, or ssh did) tells the layer, so nothing is asked twice."""
    METHODS[name] = method


def method(name):
    """"orca", "ssh" or "" for the machine NAME. Orca first (never for `ssh:`); ssh only when a host is found. Only an
    answer is kept."""
    if METHODS.get(name):
        return METHODS[name]
    force, bare = split(name)
    found = ""
    if force != "ssh" and orca_json(["terminal", "list", "--environment", bare, "--json"], CHECK_S) is not None:
        found = "orca"
    elif alias(name) and ssh_run(name, "true", CHECK_S)[0] == 0:
        found = "ssh"
    if found:
        METHODS[name] = found
    return found


def ssh_argv(name, remote_cmd="sh -s"):
    return ["ssh"] + SSH_OPTS + ["--", alias(name), remote_cmd]


KILL_GROUP = ('G=$(cat "$P/.nightly-run.pgid" 2>/dev/null)\n'
              'case "$G" in ""|*[!0-9]*) G="";; *) [ "$G" -gt 1 ] || G="";; esac\n'
              'if [ -n "$G" ]; then OK=""\n'
              '  if kill -0 "$G" 2>/dev/null; then\n'
              '    case "$(ps -o args= -p "$G" 2>/dev/null)" in *"$P/.nightly-run.sh"*) OK=1;; esac\n'
              '  else\n'
              '    ps -A -o pgid= -o args= 2>/dev/null | awk -v g="$G" -v p="$P/" '
              '\'$1==g && index($0,p)>0 {f=1} END{exit !f}\' && OK=1\n'
              '  fi\n'
              '  if [ -n "$OK" ]; then kill -TERM -- "-$G" 2>/dev/null; sleep 1; kill -KILL -- "-$G" 2>/dev/null; fi\n'
              'fi\n')       # only a group that is still this run's: its leader runs the script, or its members run under the worktree
PY_SETSID = ('import os,sys;os.setpgrp();open(".nightly-run.pgid","w").write(str(os.getpid()));'
             'os.execvp("bash",["bash",sys.argv[1]])')


def run_command(path):
    """The remote command that takes the run script on stdin and runs it as its OWN process group (setsid, else python3),
    its pgid in .nightly-run.pgid of the worktree: stop and cleanup kill the whole group, suite children included."""
    return ('cd %s && cat > .nightly-run.sh && if command -v setsid >/dev/null 2>&1; then exec setsid sh -c %s sh "$PWD/.nightly-run.sh"; '
            'else exec python3 -c %s "$PWD/.nightly-run.sh"; fi'
            % (shlex.quote(path), shlex.quote('echo $$ > .nightly-run.pgid; exec bash "$1"'), shlex.quote(PY_SETSID)))


def ssh_run(name, script, timeout=60, cwd=None):
    """(rc, stdout, stderr): SCRIPT (shell text, on stdin of `sh -s`) run on the machine NAME, in CWD when given.
    rc 255 = ssh itself failed; a timeout or a missing ssh is rc 255 too."""
    if not alias(name):
        return 255, "", "no ssh host for %s" % name
    text = ("cd %s || exit 97\n" % shell_quote(cwd) if cwd else "") + script + "\n"
    try:
        res = subprocess.run(ssh_argv(name), input=text, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             universal_newlines=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return 255, "", str(exc) or exc.__class__.__name__
    return res.returncode, res.stdout, res.stderr.strip()


def ssh_why(err):
    """A short reason from the stderr of ssh."""
    lines = [l for l in str(err).splitlines() if l.strip()]
    return (lines[-1] if lines else "no answer")[:160]


def shell_quote(text):
    return shlex.quote(str(text))


def repo_paths(name, timeout=30):
    """(paths, why): the git repos directly in the home of the machine, or one level under it (None and why on failure)."""
    script = 'for d in "$HOME"/*/ "$HOME"/*/*/; do [ -d "${d}.git" ] && echo "${d%/}"; done; true'
    rc, out, err = ssh_run(name, script, timeout)
    if rc != 0:
        return None, "ssh %s: %s" % (alias(name), ssh_why(err))
    return [l.strip() for l in out.splitlines() if l.strip().startswith("/")], ""


def worktree_create(name, repo, wt_name, base):
    """(path, why): a detached worktree of REPO (on the machine) at BASE, made under $HOME/.claude/agent-remote-worktrees."""
    script = ('P="$HOME"/%s/%s; mkdir -p "$(dirname "$P")"\n'
              'git -C %s fetch -q origin >/dev/null 2>&1\n'
              'E=$(git -C %s worktree add --detach "$P" %s 2>&1) || { echo "ERR $(printf %%s "$E" | tail -n 1)"; exit 1; }\n'
              'echo "WT $P"\n') % (WORKTREES, shell_quote(wt_name), shell_quote(repo), shell_quote(repo), shell_quote(base))
    rc, out, err = ssh_run(name, script, 180)
    for line in out.splitlines():
        if line.startswith("WT /"):
            return line[3:].strip(), ""
    why = next((l[4:] for l in out.splitlines() if l.startswith("ERR ")), "") or ssh_why(err) or "no path in the answer"
    return None, why


def worktree_list(name):
    """The paths of the worktrees an ssh run made on the machine (empty when none or not reachable)."""
    script = 'for d in "$HOME"/%s/*/; do [ -e "${d}.git" ] && echo "${d%%/}"; done; true' % WORKTREES
    rc, out, _ = ssh_run(name, script, 60)
    return [l.strip() for l in out.splitlines() if l.strip().startswith("/")] if rc == 0 else []


def kill_run(name, path):
    """Stop the run in the worktree PATH on the machine: its whole process group, TERM then KILL."""
    script = ('P=%s\ncase "$P" in "$HOME"/%s/?*) ;; *) exit 2;; esac\n' % (shell_quote(path), WORKTREES)) + KILL_GROUP
    ssh_run(name, script, 30)


def worktree_remove(name, path):
    """"" when the worktree PATH (under the ssh worktree folder) and any run left in it are gone, else a short reason."""
    script = ('P=%s\n'
              'case "$P" in "$HOME"/%s/?*) ;; *) echo "ERR not an ssh run worktree"; exit 2;; esac\n'
              + KILL_GROUP +
              'pkill -f "$P/.nightly-run.sh" 2>/dev/null\n'
              'C=$(cd "$P" 2>/dev/null && cd "$(git rev-parse --git-common-dir)" && pwd)\n'
              'cd "$HOME" || exit 1\n'
              '[ -z "$C" ] || git --git-dir="$C" worktree remove --force "$P" >/dev/null 2>&1\n'
              'rm -rf "$P"\n'
              '[ -z "$C" ] || git --git-dir="$C" worktree prune >/dev/null 2>&1\n'
              '[ ! -e "$P" ] || { echo "ERR still there"; exit 1; }\n') % (shell_quote(path), WORKTREES)
    rc, out, err = ssh_run(name, script, 90)
    if rc == 0:
        return ""
    return next((l[4:] for l in out.splitlines() if l.startswith("ERR ")), "") or ssh_why(err)
