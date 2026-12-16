"""Tests of estimate-runner-cheap: the estimator trains once a day per machine (agent-file.sh estimate-train,
bin/agent_estimate_train.py); todo add and todo done only append the record.

EXAMPLES (the order of the brief, 2026-12-16): todo done appends and starts no training; a second train call the
same day is a no-op; no room means skipped with one logged line; the time limit kills a run that hangs;
estimate uses the stored model.
"""

import json
import multiprocessing
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import ROOT  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, "bin"))
import agent_estimate_train as aet  # noqa: E402
from test_agent_estimate import EstimateCase, steady, version, TRAIN_ENV, TODAY  # noqa: E402

DAY1 = "2026-10-05 16:00"
NIGHT = "2026-10-05 00:30"       # inside the 00:00-06:00 window


class TrainCase(EstimateCase):

    def setUp(self):
        super().setUp()
        self.marker = os.path.join(self.repo.base, "trained.marker")

    def train(self, now=NIGHT, env=None, *args):
        e = dict(TRAIN_ENV, AGENT_FAKE_NOW=now, AGENT_ESTIMATE_TRAIN_CMD='echo ran >> "%s"' % self.marker)
        e.update(env or {})
        return self.repo.run("agent-file.sh", "estimate-train", *args, env=e, timeout=60)

    def runs(self):
        if not os.path.exists(self.marker):
            return 0
        with open(self.marker) as fh:
            return len(fh.read().split())

    def gitfile(self, name):
        path = os.path.join(self.repo.dir, ".git", name)
        return open(path).read() if os.path.exists(path) else ""


class TestTodoDoneOnlyAppends(TrainCase):

    def mock_estimator(self):
        # the trainer is mocked: any call of the estimator (retrain, backtest, measure) leaves this file
        probe = os.path.join(self.repo.base, "estimator.called")
        self.repo.write_bin_script("agent_estimate.py", 'open(%r, "a").write("called\\n")\n' % probe)
        return probe

    def test_todo_done_appends_and_starts_no_training(self):
        self.completed(steady(40))
        self.model(checked=30, date=TODAY)               # a retrain and a measure would be due
        before = self.model_text()
        self.write("agent_todo.txt", "t-new | big | one shell script | est 50m | opened 2026-10-05 15:35 | by main\n")
        probe = self.mock_estimator()
        env = {"AGENT_FAKE_NOW": DAY1, "AGENT_CLEANUP_DONE": "1",
               "AGENT_ESTIMATE_TRAIN_CMD": 'echo ran >> "%s"' % self.marker}
        out = self.assertOk(self.repo.run("agent-file.sh", "todo", "done", "t-new", "--work", "25", "--wait", "0",
                                          "--lane", "full", "--mock", "no", "--type", "script", env=env))
        self.assertIn("todo done: t-new", out)
        self.assertIn(" | t-new | ", self.repo.read("agent_completed.txt"))
        time.sleep(1.5)                                   # a detached runner would have started by now
        self.assertFalse(os.path.exists(probe), "todo done called the estimator")
        self.assertEqual(self.runs(), 0)
        self.assertEqual(self.model_text(), before)
        for name in ("agent_estimate.queue", "agent_estimate.lock", "agent_estimate.log", "agent_estimate_train.stamp"):
            self.assertFalse(os.path.exists(os.path.join(self.repo.dir, ".git", name)), name)

    def test_todo_add_starts_no_training(self):
        self.completed(steady(40))
        self.model(checked=30, date=TODAY)
        probe = self.mock_estimator()
        self.assertOk(self.repo.run("agent-file.sh", "todo", "add", "t-new", "one shell script", "--est", "50",
                                    env={"AGENT_FAKE_NOW": DAY1}))
        time.sleep(1)
        self.assertFalse(os.path.exists(probe))


class TestOncePerDay(TrainCase):

    def test_a_second_train_call_the_same_day_is_a_no_op(self):
        self.assertOk(self.train())
        self.assertEqual(self.runs(), 1)
        self.assertEqual(self.gitfile("agent_estimate_train.stamp").strip(), "2026-10-05")
        self.assertOk(self.train(now="2026-10-05 05:59"))
        self.assertEqual(self.runs(), 1)

    def test_the_next_trigger_after_midnight_trains_once(self):
        self.assertOk(self.train())
        self.assertOk(self.train(now="2026-10-07 02:00"))  # a night missed: the next night trains once
        self.assertEqual(self.runs(), 2)
        self.assertEqual(self.gitfile("agent_estimate_train.stamp").strip(), "2026-10-07")

    def test_force_trains_again_today(self):
        self.assertOk(self.train())
        self.assertOk(self.train(NIGHT, None, "--force"))
        self.assertEqual(self.runs(), 2)


class TestNightWindow(TrainCase):

    def test_a_trigger_at_0900_does_nothing(self):
        out = self.assertOk(self.train(now="2026-10-05 09:00"))
        self.assertEqual(self.runs(), 0)
        self.assertEqual(out.strip(), "")
        self.assertEqual(self.gitfile("agent_estimate_train.stamp"), "")
        self.assertEqual(self.gitfile("agent_estimate.log"), "")

    def test_the_window_ends_at_0600(self):
        self.assertOk(self.train(now="2026-10-05 06:00"))
        self.assertEqual(self.runs(), 0)
        self.assertOk(self.train(now="2026-10-05 05:59"))
        self.assertEqual(self.runs(), 1)

    def test_a_trigger_at_0030_trains_once(self):
        self.assertOk(self.train(now="2026-10-05 00:30"))
        self.assertOk(self.train(now="2026-10-05 00:31"))
        self.assertEqual(self.runs(), 1)

    def test_force_works_at_any_hour(self):
        self.assertOk(self.train("2026-10-05 09:00", None, "--force"))
        self.assertEqual(self.runs(), 1)

    def test_no_room_in_the_window_keeps_the_day_open(self):
        self.assertOk(self.train(now="2026-10-05 00:10", env={"AGENT_FAKE_RAM": "99"}))
        self.assertEqual(self.runs(), 0)
        self.assertOk(self.train(now="2026-10-05 03:00"))
        self.assertEqual(self.runs(), 1)


class TestNoRoom(TrainCase):

    def test_no_room_skips_with_one_logged_line(self):
        out = self.assertOk(self.train(env={"AGENT_FAKE_RAM": "99"}))
        self.assertEqual(self.runs(), 0)
        said = [l for l in self.lines(out) if l.startswith("estimate train: skipped, no room")]
        self.assertEqual(len(said), 1, out)
        self.assertIn("estimate train: skipped, no room", self.gitfile("agent_estimate.log"))
        self.assertEqual(self.gitfile("agent_estimate_train.stamp"), "")      # not a trained day: a later trigger may run
        self.assertOk(self.train())
        self.assertEqual(self.runs(), 1)


class TestTimeLimit(TrainCase):

    def test_a_run_that_hangs_is_killed_at_the_limit(self):
        pidfile = os.path.join(self.repo.base, "hang.pid")
        t0 = time.monotonic()
        out = self.assertOk(self.train(env={"AGENT_ESTIMATE_TRAIN_LIMIT_S": "1",
                                            "AGENT_ESTIMATE_TRAIN_CMD": 'echo $$ > "%s"; sleep 60' % pidfile}))
        self.assertLess(time.monotonic() - t0, 30)
        self.assertIn("estimate train: killed after 1 s (time limit)", out)
        with open(pidfile) as fh:
            pid = int(fh.read())
        time.sleep(0.3)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        self.assertEqual(self.gitfile("agent_estimate_train.stamp").strip(), "2026-10-05")   # the day counts as trained


class TestEstimateReadsTheStoredModel(TrainCase):

    ARGS = ("estimate", "--lane", "full", "--mock", "no", "--type", "script", "one shell script")

    def test_estimate_uses_the_stored_model_and_trains_nothing(self):
        self.completed(steady(40))
        self.model(checked=30, date=TODAY, versions=[version(k=3, text=0, type=0.5)])
        before = self.model_text()
        out = self.assertOk(self.repo.run("agent-file.sh", *self.ARGS,
                                          env={"AGENT_FAKE_NOW": DAY1,
                                               "AGENT_ESTIMATE_TRAIN_CMD": 'echo ran >> "%s"' % self.marker}))
        self.assertIn("(estimator v1, 40 past tasks)", out)
        self.assertEqual(self.model_text(), before)
        self.assertEqual(self.runs(), 0)

    def forbid_backtest(self):
        """The estimator, with its backtest replaced by a call that dies and leaves a mark."""
        import shutil
        src = os.path.join(self.repo.plugin_bin, "agent_estimate.py")
        shutil.copy(src, os.path.join(self.repo.plugin_bin, "agent_estimate_real.py"))
        mark = os.path.join(self.repo.base, "backtest.called")
        self.repo.write_bin_script("agent_estimate.py", (
            "import os, sys\n"
            "sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\n"
            "import agent_estimate_real as m\n"
            "def boom(*a, **k):\n"
            "    open(%r, 'a').write('x')\n"
            "    raise SystemExit('backtest called')\n"
            "m.backtest = boom\n"
            "sys.exit(m.main(sys.argv))\n") % mark)
        return mark

    def test_estimate_makes_no_backtest_call_and_reads_the_stored_numbers(self):
        self.completed(steady(40))
        self.model(checked=30, date=TODAY, versions=[version(k=3, text=0, type=0.5)])
        stored = self.model_json()
        stored["stats"] = {"rows": 30, "errors": {k: {"n": 30, "median": 0.0, "p85": 0.5}
                                                  for k in ("rubric", "est", "fit", "repo", "blend")},
                           "fit_guess": None, "fit_plain": None, "fit_span": None}
        self.write("agent_estimate.txt", json.dumps(stored))
        mark = self.forbid_backtest()
        out = self.assertOk(self.repo.run("agent-file.sh", *self.ARGS, env={"AGENT_FAKE_NOW": DAY1}))
        self.assertFalse(os.path.exists(mark), "estimate called the backtest")
        m = re.search(r"estimate: (\d+)m work", out)
        p = re.search(r"p50 (\d+)m, p85 (\d+)m \(30 past errors\)", out)
        self.assertIsNotNone(p, out)
        self.assertEqual(int(p.group(1)), int(m.group(1)))                      # median error 0
        self.assertEqual(int(p.group(2)), int(round(int(m.group(1)) * 1.6487)))  # exp(0.5)

    def test_a_model_with_no_stored_numbers_makes_no_backtest_either(self):
        self.completed(steady(40))
        self.model(checked=30, date=TODAY, versions=[version(k=3, text=0, type=0.5)])
        mark = self.forbid_backtest()
        out = self.assertOk(self.repo.run("agent-file.sh", *self.ARGS, env={"AGENT_FAKE_NOW": DAY1}))
        self.assertFalse(os.path.exists(mark))
        self.assertIn("(0 past errors)", out)

    def test_the_training_stores_the_numbers(self):
        self.completed(steady(40))
        self.model(checked=40, date=TODAY, versions=[version(k=3, text=0, type=0.5)])
        out = self.assertOk(self.repo.run("agent-file.sh", "estimate-train", "--force",
                                          env=dict(TRAIN_ENV, AGENT_FAKE_NOW=NIGHT)))
        stats = self.model_json()["stats"]
        self.assertEqual(set(stats["errors"]), {"rubric", "est", "fit", "repo", "blend"})
        self.assertEqual(stats["errors"]["est"]["n"], 30)
        out = self.assertOk(self.repo.run("agent-file.sh", *self.ARGS, env={"AGENT_FAKE_NOW": DAY1}))
        self.assertIn("(30 past errors)", out)

    def test_no_stored_model_falls_back_to_the_rubric(self):
        self.completed(steady(40))
        out = self.assertOk(self.repo.run("agent-file.sh", *self.ARGS, env={"AGENT_FAKE_NOW": DAY1}))
        self.assertIn("(rubric v0, ", out)
        self.assertFalse(os.path.exists(self.repo.path("agent_estimate.txt")))


class TestFirstModelTrainsByItself(TrainCase):

    def test_the_automatic_path_makes_the_first_model(self):
        self.completed(steady(30))
        self.assertFalse(os.path.exists(self.repo.path("agent_estimate.txt")))
        env = dict(TRAIN_ENV, AGENT_FAKE_NOW=NIGHT)
        out = self.assertOk(self.repo.run("agent-file.sh", "estimate-train", env=env, timeout=120))
        self.assertIn("estimate retrain: v1 made from 30 tasks", out)
        data = self.model_json()
        self.assertEqual(data["current"], 1)
        self.assertIn("errors", data["stats"])

    def test_under_30_tasks_trains_nothing(self):
        self.completed(steady(20))
        env = dict(TRAIN_ENV, AGENT_FAKE_NOW=NIGHT)
        self.assertOk(self.repo.run("agent-file.sh", "estimate-train", env=env, timeout=120))
        self.assertFalse(os.path.exists(self.repo.path("agent_estimate.txt")))


class TestTheStartTrigger(TrainCase):
    """agent-start.sh starts the training detached, inside the window only, with no model file yet."""

    def start(self, now):
        env = dict(TRAIN_ENV, AGENT_FAKE_NOW=now, AGENT_ESTIMATE_TRAIN_CMD='echo ran >> "%s"' % self.marker)
        return self.repo.run("agent-start.sh", env=env, timeout=120)

    def wait_runs(self, want, seconds=20):
        end = time.time() + seconds
        while time.time() < end and self.runs() < want:
            time.sleep(0.2)
        return self.runs()

    def test_inside_the_window_it_starts_the_training(self):
        self.completed(steady(5))
        self.start(NIGHT)
        self.assertEqual(self.wait_runs(1), 1)

    def test_outside_the_window_it_starts_nothing(self):
        self.completed(steady(5))
        self.start("2026-10-05 09:00")
        time.sleep(2)
        self.assertEqual(self.runs(), 0)

    def test_a_second_start_the_same_night_starts_nothing(self):
        self.completed(steady(5))
        self.start(NIGHT)
        self.assertEqual(self.wait_runs(1), 1)
        self.start("2026-10-05 01:00")
        time.sleep(2)
        self.assertEqual(self.runs(), 1)


def _taker(gitdir, barrier, out, done):
    barrier.wait()
    out.put(aet.take_lock(gitdir))
    done.wait(30)


class TestTheLock(TrainCase):

    def lock(self, pid):
        with open(os.path.join(self.repo.dir, ".git", "agent_estimate_train.lock"), "w") as fh:
            fh.write("%d\n" % pid)

    def test_a_live_lock_skips_the_training(self):
        self.lock(os.getpid())
        out = self.assertOk(self.train())
        self.assertIn("estimate train: skipped, another training is running", out)
        self.assertEqual(self.runs(), 0)
        self.assertEqual(self.gitfile("agent_estimate_train.stamp"), "")

    def test_a_dead_lock_is_taken_over_and_removed_at_the_end(self):
        self.lock(999999)
        self.assertOk(self.train())
        self.assertEqual(self.runs(), 1)
        self.assertFalse(os.path.exists(os.path.join(self.repo.dir, ".git", "agent_estimate_train.lock")))

    def test_racing_takers_of_one_dead_lock_exactly_one_wins(self):
        gitdir = os.path.join(self.repo.dir, ".git")
        for _ in range(5):
            self.lock(999999)
            ctx = multiprocessing.get_context("fork")
            barrier, out, done = ctx.Barrier(6), ctx.Queue(), ctx.Event()
            procs = [ctx.Process(target=_taker, args=(gitdir, barrier, out, done)) for _ in range(6)]
            for p in procs:
                p.start()
            results = [out.get(timeout=30) for _ in procs]
            done.set()
            for p in procs:
                p.join(30)
            self.assertEqual(results.count(True), 1, results)
            os.remove(os.path.join(gitdir, "agent_estimate_train.lock"))
            left = [n for n in os.listdir(gitdir) if n.startswith("agent_estimate_train.lock") and not n.endswith(".guard")]
            self.assertEqual(left, [])

    def test_a_release_leaves_a_lock_of_another_pid(self):
        self.lock(os.getpid() + 1)
        aet.release_lock(os.path.join(self.repo.dir, ".git"))
        self.assertEqual(self.gitfile("agent_estimate_train.lock").strip(), str(os.getpid() + 1))

    def test_a_release_removes_the_own_lock(self):
        self.lock(os.getpid())
        aet.release_lock(os.path.join(self.repo.dir, ".git"))
        self.assertFalse(os.path.exists(os.path.join(self.repo.dir, ".git", "agent_estimate_train.lock")))


class TestStoredNumbers(TrainCase):

    def test_the_fit_range_is_the_one_a_backtest_gives(self):
        import io
        import importlib.util
        from test_agent_estimate_fit import alt, fit_version
        spec = importlib.util.spec_from_file_location("agent_estimate_under_test", os.path.join(ROOT, "bin", "agent_estimate.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.completed(alt(60, 10, 200))
        self.model(versions=[fit_version()])
        self.store_stats()
        out = self.assertOk(self.af("estimate", "--lane", "full", "--mock", "no", "--type", "server",
                                    "--guess", "200", "plain work"))
        first = re.match(r"^estimate: (\d+)m work, range (\d+)-(\d+)m \(fit ", out)
        self.assertIsNotNone(first, out)
        mid = int(first.group(1))
        rows = self.repo.run("agent-file.sh", "data", "--what").stdout
        tasks = m.learnable(m.read_tasks(io.StringIO(rows)))
        bt = m.backtest(tasks)
        want = m.span_of(sorted(r["task"]["work"] / float(r["fit"][0]) for r in bt["rows"]), mid)
        self.assertEqual((int(first.group(2)), int(first.group(3))), want)

    def test_a_stats_block_missing_a_key_counts_as_no_stats(self):
        self.completed(steady(40))
        self.model(checked=30, date=TODAY, versions=[version(k=3, text=0, type=0.5)])
        stored = self.model_json()
        stored["stats"] = {"errors": {k: {"n": 30, "median": 0.0, "p85": 0.5}
                                      for k in ("rubric", "est", "fit", "repo", "blend")}}   # no rows, no fits
        self.write("agent_estimate.txt", json.dumps(stored))
        out = self.assertOk(self.repo.run("agent-file.sh", "estimate", "--lane", "full", "--mock", "no",
                                          "--type", "script", "one shell script", env={"AGENT_FAKE_NOW": DAY1}))
        self.assertIn("(0 past errors)", out)


class TestFakeNowInTheStart(TrainCase):

    def start(self, now, testing):
        env = dict(TRAIN_ENV, AGENT_FAKE_NOW=now, AGENT_TESTING=testing,
                   AGENT_ESTIMATE_TRAIN_CMD='echo ran >> "%s"' % self.marker)
        return self.repo.run("agent-start.sh", env=env, timeout=120)

    def test_a_malformed_value_does_not_abort_the_start(self):
        self.completed(steady(5))
        for bad in ("garbage", "2026-10-05 xx:30", "2026-10-05 99999999999999999999:30"):
            res = self.start(bad, "1")
            self.assertNotIn("value too great", res.stdout + res.stderr)
            self.assertNotIn("unbound variable", res.stdout + res.stderr)
            self.assertOk(res)

    def test_the_trainer_ignores_the_fake_hour_without_testing(self):
        real = time.localtime().tm_hour
        fake = "2026-10-05 %02d:30" % ((real + 12) % 24)
        old = {k: os.environ.get(k) for k in ("AGENT_FAKE_NOW", "AGENT_TESTING")}
        try:
            os.environ["AGENT_FAKE_NOW"] = fake
            os.environ["AGENT_TESTING"] = "1"
            self.assertEqual(aet.hour_now(), (real + 12) % 24)
            os.environ.pop("AGENT_TESTING")
            self.assertIn(aet.hour_now(), (real, time.localtime().tm_hour))
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_without_testing_the_value_is_ignored(self):
        self.completed(steady(5))
        res = self.start("garbage", "0")
        self.assertOk(res)
        res = self.start(NIGHT, "0")
        self.assertOk(res)
        time.sleep(2)
        if time.localtime().tm_hour >= 6:                # the real clock is outside the window
            self.assertEqual(self.runs(), 0)
