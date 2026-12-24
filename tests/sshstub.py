"""A fake `ssh` for the machine tests (requirements/remote-ssh-transport.md, requirements/settings-cleanup.md section 1).

State of the stub: $ORCA_STUB_DIR/ssh/<alias>/ with `home/` (the machine's home: the stub runs the remote command
in it, with HOME set to it), `hostname` (what `ssh -G <alias>` prints as the address) and a `down` flag (the host does
not answer). Every connection is logged, one line: `CALL<TAB><alias><TAB><remote command text>`, to
$ORCA_STUB_DIR/ssh.log; `ssh -G` connects to nothing and is logged as `CONFIG<TAB><alias>`. The hosts stand in
<fake home>/.ssh/config, never the real one. No real machine name appears in any test.
"""

import os

STUB = r'''#!/usr/bin/env python3
import os, sys
args = sys.argv[1:]
host, rest, i = None, [], 0
while i < len(args):
    a = args[i]
    if a == "-o":
        i += 2
        continue
    if a.startswith("-"):
        i += 1
        continue
    host, rest = a, args[i + 1:]
    break
D = os.environ["ORCA_STUB_DIR"]
if "-G" in args:                      # the real one prints the settings it would use, the typed name when none is set
    with open(os.path.join(D, "ssh.log"), "a") as fh:
        fh.write("CONFIG\t%s\n" % host)
    known = os.path.join(D, "ssh", host or "-", "hostname")
    print("host %s\nuser someone\nhostname %s\nport 22" % (host, open(known).read() if os.path.exists(known) else host))
    sys.exit(0)
data = sys.stdin.read()
with open(os.path.join(D, "ssh.log"), "a") as fh:
    fh.write("CALL\t%s\t%s\t%s\n" % (host, " ".join(rest), data.strip().replace("\n", " ; ")[:300]))
state = os.path.join(D, "ssh", host or "-")
if not os.path.isdir(state) or os.path.exists(os.path.join(state, "down")):
    sys.stderr.write("ssh: connect to host %s port 22: Connection refused\n" % host)
    sys.exit(255)
home = os.path.join(state, "home")
env = dict(os.environ, HOME=home)
env.pop("CLAUDE_CONFIG_DIR", None)
os.chdir(home)
import subprocess
sys.exit(subprocess.run(["sh", "-c", " ".join(rest) or "true"], input=data, universal_newlines=True, env=env).returncode)
'''

ROOM = """#!/bin/sh
case "$1" in
  check) echo "ROOM: ok"; exit 0;;
  numbers) echo "1000 0 8000 550";;
esac
"""


class SshMixin:
    """For a ScriptCase with a fake home: stub_ssh() once, ssh_machine() per machine."""

    ALIAS = "box-one-ssh"
    ADDRESS = "192.0.2.10"

    def stub_ssh(self):
        self.repo.stub_tool("ssh", STUB)
        self.ssh_log = os.path.join(self.repo.orca_dir, "ssh.log")

    def ssh_home(self, alias=None):
        return os.path.join(self.repo.orca_dir, "ssh", alias or self.ALIAS, "home")

    def ssh_config(self, text, name="config"):
        """Add TEXT to <fake home>/.ssh/<name>."""
        path = os.path.join(self.repo.fake_home(), ".ssh", name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as fh:
            fh.write(text)
        return path

    def ssh_host(self, alias=None, address=None, links=(), config=True):
        """A host the stub answers for, at ADDRESS; its home holds the repo under each name in LINKS."""
        alias = alias or self.ALIAS
        home = self.ssh_home(alias)
        os.makedirs(home, exist_ok=True)
        with open(os.path.join(os.path.dirname(home), "hostname"), "w") as fh:
            fh.write(address or self.ADDRESS)
        for link in links:
            target = os.path.join(home, link)
            if not os.path.lexists(target):
                os.symlink(self.repo.dir, target)
        if config:
            self.ssh_config("Host %s\n  HostName %s\n" % (alias, address or self.ADDRESS))
        return home

    def ssh_machine(self, name="box-one", alias=None, links=(), address=None):
        """The setting names the machine NAME; the ssh host ALIAS answers at ADDRESS."""
        home = self.ssh_host(alias, address, links)
        self.repo.set_conf("extra_machines", name)
        return home

    def ssh_down(self, alias=None):
        open(os.path.join(os.path.dirname(self.ssh_home(alias)), "down"), "w").close()

    def ssh_calls(self):
        try:
            with open(self.ssh_log) as fh:
                return [l.rstrip("\n").split("\t")[1:] for l in fh if l.startswith("CALL")]
        except OSError:
            return []

    def install_room(self, alias=None):
        """The plugin's room rule on the machine (what the probe script looks for under the machine's home)."""
        folder = os.path.join(self.ssh_home(alias), ".claude", "plugins", "cache", "mk", "auto-pipeline", "1", "bin")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "agent-room.sh")
        with open(path, "w") as fh:
            fh.write(ROOM)
        os.chmod(path, 0o755)

    def ssh_worktrees(self, alias=None):
        folder = os.path.join(self.ssh_home(alias), ".claude", "agent-remote-worktrees")
        return os.listdir(folder) if os.path.isdir(folder) else []
