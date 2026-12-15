"""Tests of bin/agent_ceo.py and `agent-file.sh ceo board|questions`: the CEO's read-only view over many repos."""

import hashlib
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import ScriptCase

NOW = "2026-12-15 10:00"


class CeoCase(ScriptCase):
    script = "agent-file.sh"

    def setUp(self):
        super().setUp()
        self.city = os.path.join(self.repo.base, "cityhome")
        os.mkdir(self.city)

    def other(self, name, todo=()):
        path = self.repo.make_project(name)
        self.repo.git_init(path)
        with open(os.path.join(path, "agent_todo.txt"), "w") as fh:
            fh.write("".join(l + "\n" for l in todo))
        return os.path.realpath(path)

    def list_repos(self, *paths):
        self.repo.set_repo_conf("ceo_repos", ",".join(paths))

    def ceo(self, *args, ok=True, env=None):
        e = {"AGENT_FAKE_NOW": NOW, "AGENT_CITY_HOME": self.city}
        e.update(env or {})
        res = self.repo.run("agent-file.sh", "ceo", *args, env=e)
        if ok:
            self.assertOk(res)
        return res

    def board(self):
        return json.loads(self.ceo("board", "--json").stdout)

    def row(self, data, name):
        for r in data["repos"]:
            if r["repo"] == name:
                return r
        self.fail("no row %r in %r" % (name, data["repos"]))

    def digest(self, *roots):
        out = {}
        for root in roots:
            for folder, dirs, files in os.walk(root):
                for f in files:
                    full = os.path.join(folder, f)
                    if os.path.islink(full) or not os.path.exists(full):
                        continue
                    with open(full, "rb") as fh:
                        out[full] = hashlib.sha1(fh.read()).hexdigest()
        return out


class TestCeoBoard(CeoCase):
    def test_two_repos_with_their_open_task_counts(self):
        a = self.other("alpha", ["one | big | first | by main", "two | big | second | by main"])
        b = self.other("beta", ["three | big | third | by main"])
        self.list_repos(a, b)
        data = self.board()
        me = os.path.basename(os.path.realpath(self.repo.dir))
        self.assertEqual([r["repo"] for r in data["repos"]], [me, "alpha", "beta"])   # the current repo is always in
        self.assertEqual(self.row(data, "alpha")["open"], 2)
        self.assertEqual(self.row(data, "beta")["open"], 1)
        self.assertEqual(sorted(t["task"] for t in self.row(data, "alpha")["tasks"]), ["one", "two"])
        text = self.ceo("board").stdout
        self.assertIn("alpha", text)
        self.assertIn("beta", text)

    def test_manager_alive_dead_none(self):
        live = self.other("live")
        dead = self.other("dead")
        none = self.other("none")
        with open(os.path.join(live, ".git", "agent_main.lock"), "w") as fh:
            fh.write("%d 2026-12-15 09:00 - -\n" % os.getpid())
        with open(os.path.join(dead, ".git", "agent_main.lock"), "w") as fh:
            fh.write("999999 2026-12-15 09:00 - -\n")
        self.list_repos(live, dead, none)
        data = self.board()
        self.assertEqual(self.row(data, "live")["manager"], "alive")
        self.assertEqual(self.row(data, "dead")["manager"], "dead")
        self.assertEqual(self.row(data, "none")["manager"], "none")
        self.assertEqual(self.row(data, "none")["watch"], "none")

    def test_a_lock_pid_out_of_range_reads_dead(self):
        big = self.other("big")
        with open(os.path.join(big, ".git", "agent_main.lock"), "w") as fh:
            fh.write("99999999999999999999 2026-12-15 09:00 - -\n")
        self.list_repos(big)
        row = self.row(self.board(), "big")
        self.assertEqual(row["status"], "ok")
        self.assertEqual(row["manager"], "dead")

    def test_last_full_run(self):
        red = self.other("red")
        green = self.other("green")
        with open(os.path.join(red, ".git", "agent_nightly.json"), "w") as fh:
            json.dump({"result": "red", "failed": ["t1", "t2"], "commit": "abc"}, fh)
        with open(os.path.join(green, ".git", "agent_nightly.json"), "w") as fh:
            json.dump({"result": "green", "commit": "abc"}, fh)
        self.list_repos(red, green, self.other("never"))
        data = self.board()
        self.assertEqual(self.row(data, "red")["full_run"], "red 2")
        self.assertEqual(self.row(data, "green")["full_run"], "green")
        self.assertEqual(self.row(data, "never")["full_run"], "none")

    def test_a_missing_folder_is_a_row_not_a_crash(self):
        a = self.other("alpha")
        gone = os.path.join(self.repo.base, "not-there")
        self.list_repos(a, gone)
        res = self.ceo("board", "--json")
        data = json.loads(res.stdout)
        self.assertEqual(self.row(data, "not-there")["status"], "missing")
        self.assertEqual(self.row(data, "alpha")["status"], "ok")
        self.assertIn("missing", self.ceo("board").stdout)

    def test_a_broken_repo_is_an_error_row_and_the_rest_still_shows(self):
        a = self.other("alpha", ["one | big | first | by main"])
        bad = self.other("broken")
        os.remove(os.path.join(bad, "agent_todo.txt"))
        os.mkdir(os.path.join(bad, "agent_todo.txt"))      # unreadable as a file
        self.list_repos(bad, a)
        data = self.board()
        self.assertTrue(self.row(data, "broken")["status"].startswith("error:"), data)
        self.assertNotIn("\n", self.row(data, "broken")["status"])
        self.assertEqual(self.row(data, "alpha")["open"], 1)
        self.assertIn("error:", self.ceo("board").stdout)
        qs = json.loads(self.ceo("questions", "--json").stdout)
        self.assertTrue(any(r["repo"] == "broken" and r["status"].startswith("error:") for r in qs["repos"]), qs)

    def test_no_ceo_repos_falls_back_to_the_repos_list(self):
        shop = self.other("shop")
        with open(os.path.join(self.city, "world.json"), "w") as fh:
            json.dump({"v": 1, "territories": {shop + "/.git": {"name": "shop"}}, "order": [shop + "/.git"]}, fh)
        data = self.board()
        names = [r["repo"] for r in data["repos"]]
        self.assertIn("shop", names)
        self.assertIn(os.path.basename(os.path.realpath(self.repo.dir)), names)

    def test_nothing_is_written(self):
        a = self.other("alpha", ["one | big | first | by main"])
        b = self.other("beta", ["two | big | second | by main | waiting question since 2026-12-14 09:00: which?"])
        self.list_repos(a, b)
        before = self.digest(a, b)
        self.ceo("board")
        self.ceo("board", "--json")
        self.ceo("questions")
        self.ceo("questions", "--json")
        self.assertEqual(self.digest(a, b), before)


class TestCeoQuestions(CeoCase):
    def test_parked_and_todo_wait_across_repos(self):
        a = self.other("alpha", ["one | big | first | by main"])
        b = self.other("beta", ["two | big | second | by main | waiting question since 2026-12-14 09:00: which one?"])
        self.list_repos(a, b)
        res = self.repo.run("agent-file.sh", "park", "add", "keep the old API?", cwd=a,
                            env={"AGENT_FAKE_NOW": NOW})
        self.assertOk(res)
        data = json.loads(self.ceo("questions", "--json").stdout)
        qs = data["questions"]
        self.assertEqual(len(qs), 2, qs)
        by_repo = {q["repo"]["name"]: q for q in qs}
        self.assertEqual(set(by_repo), {"alpha", "beta"})
        self.assertEqual(by_repo["alpha"]["repo"]["path"], a)
        self.assertTrue(by_repo["alpha"]["id"].startswith("alpha:"), by_repo["alpha"]["id"])
        self.assertTrue(by_repo["beta"]["id"].startswith("beta:"), by_repo["beta"]["id"])
        self.assertEqual(len({q["id"] for q in qs}), 2)
        self.assertEqual(data["count"], 2)
        text = self.ceo("questions").stdout
        self.assertIn("alpha", text)
        self.assertIn("beta", text)
        self.assertIn("1.", text)


if __name__ == "__main__":
    unittest.main()
