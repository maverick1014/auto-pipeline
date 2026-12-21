"""bin/agent-ceo-watch.sh (the CEO watch: a plain background script, no LLM call per check).

EXAMPLES (brief ceo-watch, 2026-12-17), each with a stub orca and temp repos:
- a waiting prompt: one event, exit; the same prompt on the next sweep: no event
- a new open row in a repo's question store: an event
- a dead main manager (lock names a dead pid): an event
- a pane with open work silent longer than ceo_watch_silent_min: an event
- no live CEO: one line, exit; ceo_watch_min = 0: one line (off)
- one orca list per sweep, one read per pane of the ceo_repos repos, never a send
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, "bin", "agent-ceo-watch.sh")

STUB = """#!/usr/bin/env bash
echo "$*" >> "$ORCA_STUB/calls.log"
case "$2" in
  list) cat "$ORCA_STUB/list.json";;
  read) h=""; while [ $# -gt 0 ]; do [ "$1" = --terminal ] && h=$2; shift; done
        cat "$ORCA_STUB/read-$h.json" 2>/dev/null || echo '{"ok":false}';;
  *) echo '{"ok":false}';;
esac
"""


def git(path, *args):
    subprocess.run(["git", "-C", path, "-c", "user.name=t", "-c", "user.email=t@t"] + list(args), check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def lstart(pid):
    return subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                          env=dict(os.environ, LC_ALL="C")).stdout.strip()


class WatchCase(unittest.TestCase):

    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="ceowatch"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.home = os.path.join(self.base, "home")
        self.stub = os.path.join(self.base, "stub")
        self.bin = os.path.join(self.base, "bin")
        for d in (self.home, self.stub, self.bin):
            os.makedirs(d)
        with open(os.path.join(self.bin, "orca"), "w") as fh:
            fh.write(STUB)
        os.chmod(os.path.join(self.bin, "orca"), 0o755)
        self.repo = self.make_repo("alpha")
        self.ceo_repo = self.make_repo("ceo")
        with open(os.path.join(self.ceo_repo, "agent_repo.conf"), "w") as fh:
            fh.write("ceo_repos=%s\n" % self.repo)
        self.holder = subprocess.Popen(["sleep", "300"])
        self.addCleanup(self.holder.wait)
        self.addCleanup(self.holder.kill)
        self.register()
        self.panes = {}
        self.write_panes()

    def make_repo(self, name):
        path = os.path.join(self.base, name)
        os.makedirs(path)
        git(path, "init", "-q")
        git(path, "commit", "-q", "--allow-empty", "-m", "i")
        return path

    def register(self):
        os.makedirs(os.path.join(self.home, ".auto-pipeline"), exist_ok=True)
        with open(os.path.join(self.home, ".auto-pipeline", "ceo.json"), "w") as fh:
            json.dump({"repo": self.ceo_repo, "session": "s1", "pid": self.holder.pid,
                       "pid_start": lstart(self.holder.pid), "machine": "h", "assigned": "x"}, fh)

    def pane(self, handle, title, tail, path=None, age_min=0, status="running"):
        self.panes[handle] = {"title": title, "path": path or self.repo, "age": age_min, "tail": tail, "status": status}
        self.write_panes()

    def write_panes(self):
        now = int(time.time() * 1000)
        terms = [{"handle": h, "title": p["title"], "worktreePath": p["path"],
                  "lastOutputAt": now - int(p["age"] * 60000)} for h, p in self.panes.items()]
        with open(os.path.join(self.stub, "list.json"), "w") as fh:
            json.dump({"ok": True, "result": {"terminals": terms}}, fh)
        for h, p in self.panes.items():
            with open(os.path.join(self.stub, "read-%s.json" % h), "w") as fh:
                json.dump({"ok": True, "result": {"terminal": {"handle": h, "status": p["status"], "tail": p["tail"]}}}, fh)

    def sweep(self, **env):
        e = dict(os.environ, HOME=self.home, ORCA_STUB=self.stub, CLAUDE_PID=str(self.holder.pid), PATH=self.bin + os.pathsep + os.environ["PATH"])
        e.pop("ORCA_TERMINAL_HANDLE", None)
        e.pop("CLAUDE_PLUGIN_OPTION_CEO_WATCH_MIN", None)
        e.pop("CLAUDE_CONFIG_DIR", None)
        e.update(env)
        e["AGENT_TESTING"] = "1"
        e["AGENT_FAKE_CLAUDE_PID"] = e["CLAUDE_PID"]      # the caller's claude pid (the env alone is never trusted)
        res = subprocess.run(["bash", SCRIPT, "--once"], capture_output=True, text=True, env=e, timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def seam(self, env):
        """The claude pid test seam, as sweep() sets it: a long-running watch needs it too."""
        env["AGENT_TESTING"] = "1"
        env["AGENT_FAKE_CLAUDE_PID"] = env["CLAUDE_PID"]
        return env

    def events(self, out):
        return [l for l in out.splitlines() if l.startswith("EVENT ")]

    def calls(self):
        try:
            with open(os.path.join(self.stub, "calls.log")) as fh:
                return fh.read().splitlines()
        except OSError:
            return []

    def reset_calls(self):
        try:
            os.remove(os.path.join(self.stub, "calls.log"))
        except OSError:
            pass


FRESH = time.strftime("%Y-%m-%d %H:%M")      # an open row is "new" only for 30 min: UNSHOWN fires after that


PROMPT_TAIL = ["Bash command", "  rm -rf build", "Do you want to proceed?", "❯ 1. Yes", "  2. No"]


class Examples(WatchCase):

    def test_waiting_prompt_one_event_then_none(self):
        self.pane("term_1", "alpha Manager", PROMPT_TAIL)
        out = self.sweep()
        ev = self.events(out)
        self.assertEqual(len(ev), 1, out)
        self.assertIn("alpha term_1 PROMPT", ev[0])
        self.assertIn("Do you want to proceed?", ev[0])
        self.assertIn("agent-ceo-watch.sh", out)            # the NEXT line tells the CEO to run it again
        self.assertEqual(self.events(self.sweep()), [])     # the same prompt: no event

    def test_prompt_changed_fires_again(self):
        self.pane("term_1", "alpha Manager", PROMPT_TAIL)
        self.sweep()
        self.pane("term_1", "alpha Manager", ["Edit file x.py", "Do you want to make this edit?", "❯ 1. Yes"])
        self.assertEqual(len(self.events(self.sweep())), 1)

    def test_prompt_cleared_and_back_fires_again(self):
        self.pane("term_1", "alpha Manager", PROMPT_TAIL)
        self.sweep()
        self.pane("term_1", "alpha Manager", ["working", "❯"])
        self.assertEqual(self.events(self.sweep()), [])
        self.pane("term_1", "alpha Manager", PROMPT_TAIL)
        self.assertEqual(len(self.events(self.sweep())), 1)

    def test_new_question_row_in_the_store(self):
        store = os.path.join(self.repo, ".git", "agent_ask.txt")
        with open(store, "w") as fh:
            fh.write("Q1 | open | " + FRESH + " | Which colour? | rec blue | set 2026-12-17-1000\n")
        ev = self.events(self.sweep())
        self.assertEqual(len(ev), 1, ev)
        self.assertIn("alpha - QUESTION", ev[0])
        self.assertIn("Which colour?", ev[0])
        self.assertEqual(self.events(self.sweep()), [])
        with open(store, "a") as fh:
            fh.write("Q2 | open | " + FRESH + " | Ship it? | rec yes | set 2026-12-17-1000\n")
        ev = self.events(self.sweep())
        self.assertEqual(len(ev), 1, ev)
        self.assertIn("Ship it?", ev[0])

    def test_answered_row_is_no_event(self):
        with open(os.path.join(self.repo, ".git", "agent_ask.txt"), "w") as fh:
            fh.write("Q1 | answered | 2026-12-17 10:00 | Which colour? | rec blue | answer: blue\n")
        self.assertEqual(self.events(self.sweep()), [])

    def test_dead_manager_lock(self):
        dead = subprocess.Popen(["true"])
        dead.wait()
        with open(os.path.join(self.repo, ".git", "agent_main.lock"), "w") as fh:
            fh.write("%d 2026-12-17 09:00\n" % dead.pid)
        ev = self.events(self.sweep())
        self.assertEqual(len(ev), 1, ev)
        self.assertIn("MANAGER", ev[0])
        self.assertIn("dead", ev[0])
        self.assertEqual(self.events(self.sweep()), [])

    def test_live_manager_lock_is_quiet(self):
        with open(os.path.join(self.repo, ".git", "agent_main.lock"), "w") as fh:
            fh.write("%d 2026-12-17 09:00\n" % self.holder.pid)
        self.assertEqual(self.events(self.sweep()), [])

    def test_manager_pane_at_shell(self):
        self.pane("term_1", "alpha Manager", ["claude exited", "dana@host alpha %"])
        ev = self.events(self.sweep())
        self.assertEqual(len(ev), 1, ev)
        self.assertIn("alpha term_1 MANAGER", ev[0])

    def test_helper_finished_with_no_report(self):
        wt1 = os.path.join(self.base, "wt1")
        git(self.repo, "worktree", "add", "-q", "-b", "task", wt1)
        with open(os.path.join(wt1, "agent_state.txt"), "w") as fh:
            fh.write("progress: half done\n")
        self.pane("term_2", "task Helper", ["done editing", "dana@host wt1 %"], path=wt1)
        ev = self.events(self.sweep())
        self.assertEqual(len(ev), 1, ev)
        self.assertIn("NO-REPORT", ev[0])
        # a report line in its state file: no event
        with open(os.path.join(wt1, "agent_state.txt"), "a") as fh:
            fh.write("DONE PASS\n")
        self.assertEqual(self.events(self.sweep()), [])

    def test_silent_pane_with_open_work(self):
        with open(os.path.join(self.repo, "agent_todo.txt"), "w") as fh:
            fh.write("Task A | fast | build a thing\n")
        self.pane("term_1", "alpha Manager", ["thinking", "❯"], age_min=200)
        ev = self.events(self.sweep())
        self.assertEqual(len(ev), 1, ev)
        self.assertIn("alpha term_1 SILENT", ev[0])
        self.assertEqual(self.events(self.sweep()), [])

    def test_silent_pane_without_open_work_or_recent_is_quiet(self):
        self.pane("term_1", "alpha Manager", ["idle", "❯"], age_min=200)       # no todo line
        self.assertEqual(self.events(self.sweep()), [])
        with open(os.path.join(self.repo, "agent_todo.txt"), "w") as fh:
            fh.write("Task A | fast | build a thing\n")
        self.pane("term_1", "alpha Manager", ["busy", "❯"], age_min=3)         # open work, not silent
        self.assertEqual(self.events(self.sweep()), [])

    def test_no_ceo_exits_with_one_line(self):
        os.remove(os.path.join(self.home, ".auto-pipeline", "ceo.json"))
        out = self.sweep()
        self.assertEqual(len(out.strip().splitlines()), 1, out)
        self.assertIn("no live CEO", out)
        self.assertEqual(self.calls(), [])

    def test_dead_ceo_exits_with_one_line(self):
        self.holder.kill()
        self.holder.wait()
        out = self.sweep()
        self.assertEqual(len(out.strip().splitlines()), 1, out)
        self.assertEqual(self.calls(), [])

    def test_setting_zero_is_off(self):
        self.pane("term_1", "alpha Manager", PROMPT_TAIL)
        out = self.sweep(CLAUDE_PLUGIN_OPTION_CEO_WATCH_MIN="0")
        self.assertEqual(len(out.strip().splitlines()), 1, out)
        self.assertIn("off", out)
        self.assertEqual(self.calls(), [])

    def test_one_list_one_read_per_pane_never_a_send(self):
        self.pane("term_1", "alpha Manager", ["idle", "❯"])
        self.pane("term_2", "alpha helper", ["idle", "❯"])
        self.pane("term_3", "elsewhere", ["idle", "❯"], path=self.base)      # a repo outside ceo_repos: not read
        self.reset_calls()
        self.sweep()
        calls = self.calls()
        self.assertEqual(len([c for c in calls if c.startswith("terminal list")]), 1, calls)
        self.assertEqual(sorted(c.split("--terminal ")[1].split()[0] for c in calls if c.startswith("terminal read")),
                         ["term_1", "term_2"])
        self.assertFalse([c for c in calls if "send" in c], calls)
        self.assertEqual(len(calls), 3, calls)

    def test_own_pane_is_skipped(self):
        self.pane("term_9", "ceo Manager", PROMPT_TAIL)
        self.assertEqual(self.events(self.sweep(ORCA_TERMINAL_HANDLE="term_9")), [])

    def test_orca_down_is_one_event(self):
        os.remove(os.path.join(self.stub, "list.json"))
        ev = self.events(self.sweep())
        self.assertEqual(len(ev), 1, ev)
        self.assertIn("ORCA", ev[0])
        self.assertEqual(self.events(self.sweep()), [])


class FixOrder(WatchCase):

    def store(self, *rows):
        with open(os.path.join(self.repo, ".git", "agent_ask.txt"), "w") as fh:
            fh.write("".join(rows))

    def test_changing_line_below_a_prompt_fires_once(self):
        fill = ["f1", "f2", "f3", "f4", "f5"]
        self.pane("term_1", "alpha Manager", ["Do you want me to go on? (y/n)"] + fill + ["status 5 min"])
        self.assertEqual(len(self.events(self.sweep())), 1)
        self.pane("term_1", "alpha Manager", ["Do you want me to go on? (y/n)"] + fill + ["status 6 min"])
        self.assertEqual(self.events(self.sweep()), [])

    def test_stale_prompt_far_above_the_bottom_is_no_event(self):
        self.pane("term_1", "alpha Manager", ["Do you want me to go on? (y/n)"] + ["line %d" % i for i in range(14)])
        self.assertEqual(self.events(self.sweep()), [])

    def test_list_failure_keeps_seen_keys_and_runs_file_checks(self):
        self.pane("term_1", "alpha Manager", PROMPT_TAIL)
        self.assertEqual(len(self.events(self.sweep())), 1)
        os.remove(os.path.join(self.stub, "list.json"))
        self.store("Q1 | open | " + FRESH + " | Which colour? | rec blue | set a\n")
        kinds = sorted(l.split()[3].rstrip(":") for l in self.events(self.sweep()))
        self.assertEqual(kinds, ["ORCA", "QUESTION"])
        self.write_panes()
        self.assertEqual(self.events(self.sweep()), [])          # the prompt is not new again

    def test_read_failure_carries_the_panes_keys(self):
        self.pane("term_1", "alpha Manager", PROMPT_TAIL)
        self.assertEqual(len(self.events(self.sweep())), 1)
        os.remove(os.path.join(self.stub, "read-term_1.json"))
        self.assertEqual(self.events(self.sweep()), [])
        self.write_panes()
        self.assertEqual(self.events(self.sweep()), [])

    def test_second_run_exits_at_once(self):
        import fcntl
        os.makedirs(os.path.join(self.home, ".auto-pipeline"), exist_ok=True)
        with open(os.path.join(self.home, ".auto-pipeline", "ceo_watch.lock"), "w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            out = self.sweep(AGENT_CEO_WATCH_TAKEOVER_S="1")
        self.assertEqual(len(out.strip().splitlines()), 1, out)
        self.assertIn("holds the lock", out)
        self.assertEqual(self.calls(), [])

    def test_same_ceo_second_run_says_covered(self):
        env = dict(os.environ, HOME=self.home, ORCA_STUB=self.stub, CLAUDE_PID=str(self.holder.pid), AGENT_CEO_WATCH_SLICE_S="0.2",
                   PATH=self.bin + os.pathsep + os.environ["PATH"])
        env.pop("CLAUDE_CONFIG_DIR", None)
        self.seam(env)
        a = subprocess.Popen(["bash", SCRIPT], stdout=subprocess.PIPE, text=True, env=env)
        self.addCleanup(a.wait)
        self.addCleanup(a.kill)
        self.wait_lock("s1")
        out = self.sweep()
        self.assertEqual(len(out.strip().splitlines()), 1, out)
        self.assertIn("already running for you", out)

    def wait_lock(self, session):
        lock = os.path.join(self.home, ".auto-pipeline", "ceo_watch.lock")
        for _ in range(100):
            try:
                with open(lock) as fh:
                    if json.loads(fh.read()).get("session") == session:
                        return
            except (OSError, ValueError):
                pass
            time.sleep(0.1)
        self.fail("the watch never took the lock")

    def test_registry_moves_old_watch_stops_new_run_takes_over(self):
        env = dict(os.environ, HOME=self.home, ORCA_STUB=self.stub, CLAUDE_PID=str(self.holder.pid), AGENT_CEO_WATCH_SLICE_S="0.2",
                   PATH=self.bin + os.pathsep + os.environ["PATH"])
        env.pop("CLAUDE_CONFIG_DIR", None)
        self.seam(env)
        a = subprocess.Popen(["bash", SCRIPT], stdout=subprocess.PIPE, text=True, env=env)
        self.addCleanup(a.wait)
        self.addCleanup(a.kill)
        self.wait_lock("s1")
        seen = os.path.join(self.home, ".auto-pipeline", "ceo_watch_seen.json")
        for _ in range(100):                      # A finished its first sweep (it saves the seen-file), now sleeps
            if os.path.exists(seen):
                break
            time.sleep(0.1)
        holder_b = subprocess.Popen(["sleep", "300"])
        self.addCleanup(holder_b.wait)
        self.addCleanup(holder_b.kill)
        with open(os.path.join(self.home, ".auto-pipeline", "ceo.json"), "w") as fh:
            json.dump({"repo": self.ceo_repo, "session": "s2", "pid": holder_b.pid,
                       "pid_start": lstart(holder_b.pid), "machine": "h", "assigned": "x"}, fh)
        self.pane("term_1", "alpha Manager", PROMPT_TAIL)
        out = self.sweep(AGENT_CEO_WATCH_SLICE_S="0.2", CLAUDE_PID=str(holder_b.pid))
        self.assertEqual(len(self.events(out)), 1, out)                   # the B run got the lock and swept
        a_out = a.communicate(timeout=20)[0]
        self.assertIn("stops", a_out)                                     # the A watch stopped on the mismatch
        self.assertEqual(len(a_out.strip().splitlines()), 1, a_out)

    def test_question_sent_to_the_live_ceo_is_skipped(self):
        self.store("Q1 | open | " + FRESH + " | sent | rec a | via s1 | set a\n",
                   "Q2 | open | " + FRESH + " | old ceo | rec a | via older | set a\n",
                   "Q3 | open | " + FRESH + " | no via | rec a | set a\n")
        ev = self.events(self.sweep())
        self.assertEqual(len(ev), 2, ev)
        self.assertFalse([e for e in ev if "sent" in e.split(": ", 1)[1]])

    def test_first_run_cap(self):
        self.store(*["Q%d | open | " % i + FRESH + " | question %d | rec a | set a\n" % i for i in range(1, 26)])
        out = self.sweep()
        self.assertEqual(len(self.events(out)), 20, out)
        self.assertIn("+5 more", out)
        self.assertEqual(self.events(self.sweep()), [])

    def start_old_watch(self):
        env = dict(os.environ, HOME=self.home, ORCA_STUB=self.stub, CLAUDE_PID=str(self.holder.pid),
                   AGENT_CEO_WATCH_SLICE_S="0.2", PATH=self.bin + os.pathsep + os.environ["PATH"])
        env.pop("CLAUDE_CONFIG_DIR", None)
        self.seam(env)
        a = subprocess.Popen(["bash", SCRIPT], stdout=subprocess.PIPE, text=True, env=env)
        self.addCleanup(a.wait)
        self.addCleanup(a.kill)
        self.wait_lock("s1")
        seen = os.path.join(self.home, ".auto-pipeline", "ceo_watch_seen.json")
        for _ in range(100):
            if os.path.exists(seen):
                break
            time.sleep(0.1)
        return a

    def reassign(self, session, pid):
        with open(os.path.join(self.home, ".auto-pipeline", "ceo.json"), "w") as fh:
            json.dump({"repo": self.ceo_repo, "session": session, "pid": pid,
                       "pid_start": lstart(pid), "machine": "h", "assigned": "x"}, fh)

    def test_same_pid_new_session_old_watch_stops_new_run_takes_lock(self):
        a = self.start_old_watch()
        self.reassign("s2", self.holder.pid)
        self.pane("term_1", "alpha Manager", PROMPT_TAIL)
        out = self.sweep(AGENT_CEO_WATCH_SLICE_S="0.2")
        self.assertEqual(len(self.events(out)), 1, out)
        a_out = a.communicate(timeout=20)[0]
        self.assertIn("stops", a_out)
        self.wait_lock("s2")

    def test_same_session_new_pid_old_watch_stops_new_run_takes_lock(self):
        a = self.start_old_watch()
        holder_b = subprocess.Popen(["sleep", "300"])
        self.addCleanup(holder_b.wait)
        self.addCleanup(holder_b.kill)
        self.reassign("s1", holder_b.pid)
        self.pane("term_1", "alpha Manager", PROMPT_TAIL)
        out = self.sweep(AGENT_CEO_WATCH_SLICE_S="0.2", CLAUDE_PID=str(holder_b.pid))
        self.assertEqual(len(self.events(out)), 1, out)
        a_out = a.communicate(timeout=20)[0]
        self.assertIn("stops", a_out)

    def test_old_chat_is_not_the_registered_ceo_does_not_start(self):
        old = subprocess.Popen(["sleep", "300"])
        self.addCleanup(old.wait)
        self.addCleanup(old.kill)
        out = self.sweep(CLAUDE_PID=str(old.pid))
        self.assertEqual(len(out.strip().splitlines()), 1, out)
        self.assertIn("not the registered CEO", out)
        self.assertEqual(self.calls(), [])
        self.assertFalse(os.path.exists(os.path.join(self.home, ".auto-pipeline", "ceo_watch.lock")))

    def test_lock_held_line_says_run_again_in_a_minute(self):
        import fcntl
        os.makedirs(os.path.join(self.home, ".auto-pipeline"), exist_ok=True)
        with open(os.path.join(self.home, ".auto-pipeline", "ceo_watch.lock"), "w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            out = self.sweep(AGENT_CEO_WATCH_TAKEOVER_S="1")
        self.assertIn("run it again in a minute", out)

    def test_rules_say_one_watch_per_ceo(self):
        with open(os.path.join(ROOT, "rules", "ceo.md")) as fh:
            text = fh.read()
        self.assertIn("one watch per CEO", text)
        self.assertIn("a watch is already running for you", text)


class Unshown(WatchCase):
    """ceo-question-store: an open question older than ceo_question_unshown_min (30) that no CEO decide ever printed."""

    def row(self, minutes_ago, n=1, text="Keep the old API?"):
        made = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() - minutes_ago * 60))
        with open(os.path.join(self.repo, ".git", "agent_ask.txt"), "a") as fh:
            fh.write("Q%d | open | %s | %s | rec A | set a\n" % (n, made, text))
        return "alpha:%d@%s" % (n, "".join(c for c in made if c.isdigit()))

    def unshown(self, out):
        return [e for e in self.events(out) if " UNSHOWN" in e]

    def test_unshown_over_the_limit_is_one_event_once(self):
        self.row(45)
        out = self.sweep()
        ev = self.unshown(out)
        self.assertEqual(len(ev), 1, out)
        self.assertIn("alpha - UNSHOWN", ev[0])
        self.assertIn("Keep the old API?", ev[0])
        self.assertEqual(self.unshown(self.sweep()), [])                  # once

    def test_unshown_comes_back_after_60_min_while_still_not_shown(self):
        qid = self.row(45)
        self.assertEqual(len(self.unshown(self.sweep())), 1)
        seen_path = os.path.join(self.home, ".auto-pipeline", "ceo_watch_seen.json")
        with open(seen_path) as fh:
            seen = json.load(fh)
        key = [k for k in seen if k.startswith("UNSHOWN|")][0]
        self.assertTrue(seen[key].startswith(qid + "#"), seen)
        self.assertEqual(self.unshown(self.sweep()), [])                       # inside 60 min: quiet
        seen[key] = "%s#%d" % (qid, int(time.time()) - 59 * 60)
        with open(seen_path, "w") as fh:
            json.dump(seen, fh)
        self.assertEqual(self.unshown(self.sweep()), [])                       # 59 min: still quiet
        seen[key] = "%s#%d" % (qid, int(time.time()) - 61 * 60)
        with open(seen_path, "w") as fh:
            json.dump(seen, fh)
        self.assertEqual(len(self.unshown(self.sweep())), 1)                   # 61 min: once more
        self.assertEqual(self.unshown(self.sweep()), [])

    def test_a_young_question_is_not_unshown(self):
        self.row(10)
        self.assertEqual(self.unshown(self.sweep()), [])

    def test_a_question_a_ceo_decide_printed_is_not_unshown(self):
        qid = self.row(45)
        os.makedirs(os.path.join(self.home, ".auto-pipeline"), exist_ok=True)
        with open(os.path.join(self.home, ".auto-pipeline", "ceo_shown.json"), "w") as fh:
            json.dump({qid: int(time.time())}, fh)
        self.assertEqual(self.unshown(self.sweep()), [])

    def test_an_answered_question_is_not_unshown(self):
        with open(os.path.join(self.repo, ".git", "agent_ask.txt"), "w") as fh:
            fh.write("Q1 | answered | 2026-12-17 08:00 | Keep it? | rec A | answer: yes\n")
        self.assertEqual(self.unshown(self.sweep()), [])


class Printed(unittest.TestCase):

    def test_assign_and_start_print_the_run_line(self):
        sys.path.insert(0, os.path.join(ROOT, "bin"))
        import agent_ceo_registry as r
        text = r.watch_hint()
        self.assertIn("run_in_background", text)
        self.assertIn("agent-ceo-watch.sh", text)
        self.assertIn("run it again", text)
        with open(os.path.join(ROOT, "bin", "agent-start.sh")) as fh:
            self.assertIn("agent-ceo-watch.sh", fh.read())

    def test_rules_have_the_line(self):
        for name in ("ceo.md", "setup.md"):
            with open(os.path.join(ROOT, "rules", name)) as fh:
                self.assertIn("ceo_watch_min", fh.read())


if __name__ == "__main__":
    unittest.main()
