"""settings-cleanup section 1: one machines setting (`extra_machines`), the route found per name.

Requirement: requirements/settings-cleanup.md section 1. An entry is `<name>`, `ssh:<alias>` or `orca:<name>`. A name is
reached through Orca, else through the ssh host that is the same machine: the host at the address Orca knows, or, when
Orca knows no such name, the host of that name in the ssh config file (.ssh/config). Orca and ssh are stubs (tests/test_agent_allocate.py,
tests/sshstub.py); the home folder is a fake one.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
from sshstub import SshMixin  # noqa: E402
from test_agent_allocate import AllocateCase  # noqa: E402

PID = "auto-pipeline@auto-pipeline"
OTHER = "192.0.2.77"


class MachineCase(SshMixin, AllocateCase):
    def setUp(self):
        super().setUp()
        self.stub_ssh()

    def host(self, alias=None, address=None, **kw):
        """An ssh host that holds the repo and the room rule: free memory 7000 MB."""
        self.ssh_host(alias, address, links=(os.path.basename(self.repo.dir),), **kw)
        self.install_room(alias)

    def listed(self):
        """{entry: its line} of agent-allocate.sh --list, this machine left out."""
        res = self.repo.run("agent-allocate.sh", "--list", env=self.env())
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        lines = res.stdout.splitlines()
        self.assertTrue(lines[0].startswith("local "), res.stdout)
        out = {}
        for line in lines[1:]:
            self.assertNotIn(line.split()[0], out, res.stdout)
            out[line.split()[0]] = line
        return out

    def environments(self):
        """The Orca environments a call was made to."""
        calls = [c.rstrip("\n").split("\t") for c in self.orca_calls()]
        return {c[c.index("--environment") + 1] for c in calls if "--environment" in c}


class TestTheRouteOfAName(MachineCase):
    def test_an_orca_name_with_no_ssh_host(self):
        self.machine("box-one", free=5000, address=self.ADDRESS)
        self.machines("box-one")
        line = self.listed()["box-one"]
        self.assertTrue(line.startswith("box-one route orca, answers over orca; "), line)
        self.assertIn("8 cores", line)

    def test_a_name_orca_does_not_know_is_the_ssh_host_of_that_name(self):
        self.machine("box-two", free=100, address=OTHER)
        self.host("box-one")
        self.machines("box-one")
        self.assertTrue(self.listed()["box-one"].startswith("box-one route ssh, answers over ssh; "))
        self.assertTrue(self.alloc("test").startswith("box-one most room, 7000 MB free"))

    def test_the_same_address_is_one_machine_orca_first(self):
        self.machine("box-one", free=5000, address=self.ADDRESS)
        self.host()
        self.machines("box-one")
        self.assertTrue(self.alloc("test").startswith("box-one most room, 5000 MB free"))
        self.assertTrue(self.listed()["box-one"].startswith("box-one route orca+ssh, answers over orca; "))
        self.assertEqual(self.ssh_calls(), [], "Orca answered: no ssh connection")

    def test_the_same_address_ssh_takes_over_when_orca_does_not_answer(self):
        self.machine("box-one", free=5000, address=self.ADDRESS, down=True)
        self.host()
        self.machines("box-one")
        self.assertTrue(self.listed()["box-one"].startswith("box-one route orca+ssh, answers over ssh; "))
        self.assertTrue(self.alloc("test").startswith("box-one most room, 7000 MB free"))
        self.assertEqual({c[0] for c in self.ssh_calls()}, {self.ALIAS})

    def test_a_host_at_another_address_is_another_machine(self):
        """Also with the same name, and also when it stands at an address the machine had before."""
        self.machine("box-one", free=5000, address=self.ADDRESS, old_address=OTHER, down=True)
        self.host("box-one", OTHER)
        self.machines("box-one")
        line = self.listed()["box-one"]
        self.assertTrue(line.startswith("box-one route orca, unreachable ("), line)
        self.assertTrue(self.alloc("test").startswith("local "))
        self.assertEqual(self.ssh_calls(), [], "a job must never go to a machine he did not name")

    def test_a_name_nobody_knows_says_what_is_missing(self):
        self.machine("box-two", free=100)
        self.ssh_config("Host *\n  ServerAliveInterval 30\nHost box-?ne !box-one\n  User someone\n")     # patterns name no machine
        self.machines("box-one")
        line = self.listed()["box-one"]
        self.assertTrue(line.startswith("box-one route none, unreachable ("), line)
        self.assertRegex(line, r"(?i)orca")
        self.assertIn(".ssh/config", line)
        self.assertEqual(self.ssh_calls(), [])

    def test_no_orca_list_falls_to_the_ssh_host_of_that_name(self):
        self.host("box-one")
        self.repo.no_orca()
        self.machines("box-one")
        self.assertTrue(self.listed()["box-one"].startswith("box-one route ssh, answers over ssh; "))

    def test_the_hosts_of_the_config_file(self):
        """Several names on one Host line, a key in any case, `=` as separator, and an included file."""
        self.host("box-a", config=False)
        self.host("box-b", config=False)
        self.host("box-c", config=False)
        self.ssh_config("Include more.d/*\n\n# Host box-x\nhost first box-a\n  HostName 192.0.2.10\n")
        self.ssh_config("Host=box-b\n", name="more.d/one")
        self.ssh_config("  Host \"box-c\"\n", name="more.d/two")
        self.machines("box-a", "box-b", "box-c", "box-x")
        self.repo.no_orca()
        got = self.listed()
        for name in ("box-a", "box-b", "box-c"):
            self.assertIn(" route ssh, answers over ssh; ", got[name])
        self.assertIn(" route none, ", got["box-x"])


class TestAForcedRoute(MachineCase):
    def test_ssh_never_asks_orca_for_it(self):
        self.machine("box-one", free=5000, address=self.ADDRESS)
        self.host("box-one")
        self.machines("ssh:box-one")
        self.assertTrue(self.listed()["ssh:box-one"].startswith("ssh:box-one route ssh, answers over ssh; "))
        self.assertTrue(self.alloc("test").startswith("ssh:box-one most room, 7000 MB free"))
        self.assertEqual(self.environments(), set())

    def test_ssh_needs_no_line_in_the_config_file(self):
        self.host("box-one", config=False)
        self.machines("ssh:box-one")
        self.assertTrue(self.alloc("test").startswith("ssh:box-one "))

    def test_orca_never_falls_to_ssh(self):
        self.machine("box-one", free=5000, address=self.ADDRESS)
        self.host()
        self.machines("orca:box-one")
        self.assertTrue(self.listed()["orca:box-one"].startswith("orca:box-one route orca, answers over orca; "))
        self.assertTrue(self.alloc("test").startswith("orca:box-one most room, 5000 MB free"))
        self.assertEqual(self.environments(), {"box-one"})
        open(os.path.join(self.pool, "box-one", "down"), "w").close()
        self.assertTrue(self.listed()["orca:box-one"].startswith("orca:box-one route orca, unreachable ("))
        self.assertTrue(self.alloc("test").startswith("local "))
        self.assertEqual(self.ssh_calls(), [])


class TestOneMachineListedTwice(MachineCase):
    def test_an_orca_name_and_an_ssh_host_at_one_address_are_one_line(self):
        self.machine("box-one", free=5000, address=self.ADDRESS)
        self.host()
        for entries in (("box-one", "ssh:" + self.ALIAS), ("ssh:" + self.ALIAS, "box-one"), (self.ALIAS, "box-one")):
            with self.subTest(entries=entries):
                self.machines(*entries)
                got = self.listed()
                self.assertEqual(list(got), ["box-one"])
                self.assertTrue(got["box-one"].startswith("box-one route orca+ssh, answers over orca; "), got)
                self.assertNotIn("next: ssh", self.alloc("test"))

    def test_two_addresses_stay_two_machines(self):
        self.machine("box-one", free=5000, address=OTHER)
        self.host()
        self.machines("box-one", "ssh:" + self.ALIAS)
        self.assertEqual(list(self.listed()), ["box-one", "ssh:" + self.ALIAS])
        self.assertTrue(self.alloc("test").startswith("ssh:%s most room, 7000 MB free; next: box-one 5000 MB" % self.ALIAS))


class TestSameAddress(unittest.TestCase):
    def same(self, a, b, known=()):
        import agent_remote
        known = dict(known)

        def lookup(host, *_, **__):
            if host not in known:
                raise socket.gaierror("unknown")
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in known[host]]
        with mock.patch.object(socket, "getaddrinfo", lookup):
            return agent_remote.same_address(a, b)

    def test_the_rule(self):
        names = {"box.lan": ["192.0.2.10"], "box.tail.example": ["192.0.2.55", "192.0.2.10"], "far.example": ["192.0.2.9"],
                 "192.0.2.10": ["192.0.2.10"], "here": ["127.0.0.1"], "127.0.0.1": ["127.0.0.1"]}
        for a, b, want in (("192.0.2.10", "192.0.2.10", True),
                           ("Box.Lan", "box.lan", True),                    # one name, no lookup needed
                           ("box.lan", "192.0.2.10", True),
                           ("box.lan", "box.tail.example", True),
                           ("far.example", "192.0.2.10", False),
                           ("gone.example", "192.0.2.10", False),           # a name nobody resolves is no match
                           ("", "", False),
                           ("127.0.0.1", "127.0.0.1", False),               # a tunnel or a local VM: never proof of one machine
                           ("localhost", "localhost", False),
                           ("here", "127.0.0.1", False)):
            with self.subTest(a=a, b=b):
                self.assertIs(self.same(a, b, names), want)
                self.assertIs(self.same(b, a, names), want)


class TestTheMoveOfTheSshHosts(MachineCase):
    """The value of the removed setting `extra_machine_ssh` goes into `extra_machines`, once, said in one line."""

    def setUp(self):
        super().setUp()
        self.claude("ok")

    def claude(self, mode):
        """`claude plugin configure <id> --values-stdin` writes the values it gets into settings.json, or fails."""
        self.repo.stub_tool("claude", r"""#!%s
import json, os, sys
if sys.argv[1:3] != ["plugin", "configure"]:
    sys.exit(0)
if %r == "fail":
    sys.stderr.write("boom\n")
    sys.exit(1)
cfg = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.environ["HOME"], ".claude")
path = os.path.join(cfg, "settings.json")
data = json.load(open(path)) if os.path.exists(path) else {}
data.setdefault("pluginConfigs", {}).setdefault("%s", {}).setdefault("options", {}).update(json.load(sys.stdin))
json.dump(data, open(path, "w"))
""" % (sys.executable, mode, PID))

    def stored(self, **options):
        self.repo._settings(lambda o: (o.clear(), o.update(options)))

    def options(self, folder=None):
        with open(os.path.join(folder or self.repo.claude_dir(), "settings.json")) as fh:
            return json.load(fh)["pluginConfigs"][PID]["options"]

    def move(self, env=None):
        res = subprocess.run([sys.executable, self.repo.script_path("agent_conf.py"), "migrate", self.repo.dir],
                             cwd=self.repo.dir, env=self.repo._env(env), capture_output=True, text=True, timeout=60)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return [l for l in res.stdout.splitlines() if l.strip()]

    def machines_now(self):
        return [m.strip() for m in self.options().get("extra_machines", "").split(",") if m.strip()]

    def assertMoved(self, old, want):
        out = self.move()
        self.assertEqual(self.machines_now(), want, out)
        self.assertEqual(len(out), 1, out)
        self.assertIn(old, out[0])
        self.assertIn(", ".join(want), out[0].replace(",", ", ").replace("  ", " "))
        self.assertEqual(self.move(), [], "said once")
        return out[0]

    def test_an_alias_at_the_address_of_its_orca_name_needs_no_entry(self):
        self.machine("box-one", free=100, address=self.ADDRESS, down=True)
        self.host()
        self.stored(extra_machines="box-one", extra_machine_ssh="box-one=" + self.ALIAS)
        self.assertMoved("box-one=" + self.ALIAS, ["box-one"])
        self.assertTrue(self.alloc("test").startswith("box-one most room, 7000 MB free"), "still reached over ssh")

    def test_a_name_orca_knows_is_taken_over_when_only_the_old_setting_had_it(self):
        self.machine("box-one", free=100, address=self.ADDRESS)
        self.host()
        self.stored(extra_machines="box-zero", extra_machine_ssh="box-one=" + self.ALIAS)
        self.assertMoved("box-one=" + self.ALIAS, ["box-zero", "box-one"])

    def test_an_alias_at_another_address_is_added_and_named(self):
        self.machine("box-one", free=100, address=OTHER)
        self.host()
        self.stored(extra_machines="box-one", extra_machine_ssh="box-one=" + self.ALIAS)
        self.assertMoved("box-one=" + self.ALIAS, ["box-one", "ssh:" + self.ALIAS])

    def test_an_alias_alone_is_an_ssh_machine(self):
        self.host()
        self.stored(extra_machine_ssh=self.ALIAS)
        self.assertMoved(self.ALIAS, ["ssh:" + self.ALIAS])
        self.assertTrue(self.alloc("test").startswith("ssh:%s most room" % self.ALIAS))

    def test_a_name_that_was_never_an_orca_name_goes_the_alias_stays(self):
        self.machine("box-two", free=100, address=OTHER)
        self.host()
        self.stored(extra_machines="box-two", extra_machine_ssh="my-server=" + self.ALIAS)
        self.assertMoved("my-server=" + self.ALIAS, ["box-two", "ssh:" + self.ALIAS])

    def test_no_orca_list_loses_no_machine(self):
        self.host()
        open(os.path.join(self.pool, "no_list"), "w").close()
        self.stored(extra_machines="box-one", extra_machine_ssh="box-one=" + self.ALIAS)
        self.assertMoved("box-one=" + self.ALIAS, ["box-one", "ssh:" + self.ALIAS])

    def test_an_entry_already_there_is_not_added_twice(self):
        self.host()
        self.stored(extra_machines="ssh:" + self.ALIAS, extra_machine_ssh="x=%s, %s" % (self.ALIAS, self.ALIAS))
        self.assertMoved(self.ALIAS, ["ssh:" + self.ALIAS])

    def test_both_removed_settings_end_in_the_one_list(self):
        self.host()
        self.stored(full_run_machine="box-zero", extra_machine_ssh=self.ALIAS)
        self.move()
        self.assertEqual(self.machines_now(), ["box-zero", "ssh:" + self.ALIAS])
        self.assertEqual(self.move(), [])

    def test_a_failed_move_is_said_at_every_start_until_it_works(self):
        self.host()
        self.stored(extra_machine_ssh=self.ALIAS)
        self.claude("fail")
        for _ in range(2):
            out = "\n".join(self.move())
            self.assertIn("SETTINGS MOVE FAILED:", out)
            self.assertIn("boom", out)
            self.assertIn("ssh:" + self.ALIAS, out)
        self.claude("ok")
        self.assertMoved(self.ALIAS, ["ssh:" + self.ALIAS])

    def test_a_value_only_the_shared_root_has_is_moved_by_a_profile(self):
        self.host()
        self.stored(extra_machine_ssh=self.ALIAS)                   # the root every Orca profile shares
        profile = os.path.join(self.repo.home, "claude-profiles", "aaaa1111", "home")
        os.makedirs(profile)
        env = {"CLAUDE_CONFIG_DIR": profile}
        out = self.move(env)
        self.assertEqual(len(out), 1, out)
        self.assertEqual(self.options(profile)["extra_machines"], "ssh:" + self.ALIAS)
        self.assertEqual(self.move(env), [])

    def test_nothing_stored_asks_nobody(self):
        self.stored(extra_machines="box-one")
        self.assertEqual(self.move(), [])
        self.assertEqual(self.orca_calls(), [])
        self.assertFalse(os.path.exists(self.ssh_log))


class TestTheSetting(unittest.TestCase):
    def test_the_list_is_as_typed_with_no_repeats_and_the_old_setting_is_not_read(self):
        import agent_conf
        self.assertNotIn("extra_machine_ssh", agent_conf.BY_KEY)
        home = tempfile.mkdtemp(prefix="machines_setting_")     # without it the real Configure of this machine is read
        self.addCleanup(shutil.rmtree, home, True)
        env = {"HOME": home, "CLAUDE_CONFIG_DIR": os.path.join(home, ".claude"),
               "CLAUDE_PLUGIN_OPTION_EXTRA_MACHINES": "box-one, ssh:box-two\nbox-one,, orca:box-three",
               "CLAUDE_PLUGIN_OPTION_EXTRA_MACHINE_SSH": "box-four=alias-four"}
        self.assertEqual(agent_conf.extra_machines(env), ["box-one", "ssh:box-two", "orca:box-three"])


if __name__ == "__main__":
    unittest.main()
