#!/usr/bin/env python3
"""The transport layer to an Extra machine (requirements/remote-ssh-transport.md).

A machine is reached through Orca (`orca ... --environment <name>`) or through ssh (`ssh <alias>`). Each machine's ssh
alias is in the personal setting "Extra machines ssh backup" (agent_conf.extra_machine_ssh), never in a repo file. The
method is chosen here, once per machine and process: Orca first when it answers, else ssh when an alias is set and
`ssh -o BatchMode=yes <alias> true` answers, else "" (unreachable). The callers (agent_allocate, agent_nightly) ask
`method(name)` and use the Orca calls they always had, or the ssh functions below: run a script on the machine, list
the repos in its home, make / list / remove a worktree of a repo. Nothing here starts a terminal.
"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import agent_conf  # noqa: E402

CHECK_S = 15                                  # the reachability check of either method
SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=30"]
WORKTREES = ".claude/agent-remote-worktrees"  # under the machine's $HOME: every worktree an ssh run makes
METHODS = {}                                  # name -> "orca" | "ssh": the method found for it in this process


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


def alias(name):
    """The ssh alias set for the machine NAME, "" when none."""
    try:
        return agent_conf.extra_machine_ssh().get(name, "")
    except Exception:
        return ""


def check_note(name):
    """What the reachability check tried, for the one line that says a machine did not answer."""
    a = alias(name)
    return "orca terminal list, %d s" % CHECK_S + ("; ssh %s BatchMode, %d s" % (a, CHECK_S) if a else "")


def reset():
    METHODS.clear()


def note_method(name, method):
    """A caller that found out (an Orca call answered, or ssh did) tells the layer, so nothing is asked twice."""
    METHODS[name] = method


def method(name):
    """"orca", "ssh" or "" for the machine NAME. Orca first; ssh only when an alias is set. Only an answer is kept."""
    if METHODS.get(name):
        return METHODS[name]
    found = ""
    if orca_json(["terminal", "list", "--environment", name, "--json"], CHECK_S) is not None:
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
    import shlex
    return ('cd %s && cat > .nightly-run.sh && if command -v setsid >/dev/null 2>&1; then exec setsid sh -c %s sh "$PWD/.nightly-run.sh"; '
            'else exec python3 -c %s "$PWD/.nightly-run.sh"; fi'
            % (shlex.quote(path), shlex.quote('echo $$ > .nightly-run.pgid; exec bash "$1"'), shlex.quote(PY_SETSID)))


def ssh_run(name, script, timeout=60, cwd=None):
    """(rc, stdout, stderr): SCRIPT (shell text, on stdin of `sh -s`) run on the machine NAME, in CWD when given.
    rc 255 = ssh itself failed; a timeout or a missing ssh is rc 255 too."""
    if not alias(name):
        return 255, "", "no ssh alias set for %s" % name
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
    import shlex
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
