"""agent_release_bar.py - the release test bar (release-changed-tests-bar; python3 stdlib only).

The repo fact release_full_run (agent_repo.conf): `off` (default) or `on`.
  on:  a release needs a green full run (agent_nightly.release_ok) or one skip quote, as before.
  off: a release needs the related tests of what changed since the last release: every task merged into the working
       branch since the production branch ("Merge <task> (W8)") has a RELATED TESTS pass at its merged head (the gate
       required it at the merge, the CHECK line in agent_state.txt is the record), and the commits that belong to no
       task and are not docs-only run their related tests (agent_level.py check --base <production>) once, green.
Used by agent_nightly.release_ok (so --release-ok and the publish say the same).
"""

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import agent_conf  # noqa: E402

TASK_MERGE = re.compile(r"^Merge (.+) \(W8\)$")
VERSION_BUMP = re.compile(r"^Release \S+: version bump only$")
RELATED_LINE = re.compile(r"^RELATED TESTS: (.*?) \| run: (.*)$", re.M)
WT_NAME = "agent_release_wt_%d"


def full_run_on(root):
    """True when the repo fact release_full_run is on; unset, empty, off or anything else is off. A test run sets
    AGENT_RELEASE_FULL_RUN (the default only: a fact in agent_repo.conf wins) so the older nightly tests keep their bar."""
    try:
        value = agent_conf.repo_conf(root)[0].get("release_full_run", "").strip().lower()
    except Exception:
        value = ""
    if not value:
        value = os.environ.get("AGENT_RELEASE_FULL_RUN", "").strip().lower()
    return value == "on"


def git(root, *args, timeout=120):
    try:
        res = subprocess.run(["git", "-C", root] + list(args), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             universal_newlines=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return res.returncode, res.stdout.strip()


def commits(root, ref, tip):
    """[(sha, [parents], subject)] on the first-parent line of the working branch since ref, oldest first."""
    rc, text = git(root, "log", "--first-parent", "--reverse", "--format=%H%x00%P%x00%s", "%s..%s" % (ref, tip))
    rows = []
    for line in text.splitlines() if rc == 0 else []:
        sha, parents, subject = (line.split("\0") + ["", ""])[:3]
        rows.append((sha, parents.split(), subject))
    return rows


def docs_only_range(root, rng):
    import agent_level
    return agent_level.diff_docs_only(root, rng)


def task_result(root, task):
    """(verdict, at) of the newest RELATED TESTS line of the task in the main repo's agent_state.txt, else None."""
    import agent_checks
    res = agent_checks.read_results([os.path.join(root, "agent_state.txt")], task).get("RELATED TESTS")
    return (res[0], res[3]) if res else None


def related_run(root, tip, ref):
    """Run the related tests of the whole change since ref once, in a short-lived worktree of tip.
    Returns (ok, reason, ran): ran is False when the repo's plan names no run command."""
    gitdir = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")[1] or os.path.join(root, ".git")
    wt = os.path.join(gitdir, WT_NAME % os.getpid())
    if git(root, "worktree", "add", "-q", "--detach", wt, tip)[0] != 0:
        return False, "could not make the worktree to run the related tests in", False
    try:
        plan = subprocess.run([sys.executable, os.path.join(HERE, "agent_level.py"), wt, "check", "--base", ref],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, timeout=300)
        if plan.returncode != 0:
            return False, "agent_level.py check failed: %s" % (plan.stderr.strip().splitlines() or ["no output"])[-1], False
        m = RELATED_LINE.search(plan.stdout)
        cmd = m.group(2).strip() if m else "-"
        if not m or cmd in ("", "-"):
            return True, "", False
        try:
            res = subprocess.run(cmd, shell=True, cwd=wt, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, universal_newlines=True, timeout=3600)
        except (OSError, subprocess.SubprocessError) as exc:
            return False, "the related tests did not run: %s" % exc, True
        if res.returncode != 0:
            tail = " / ".join(res.stdout.strip().splitlines()[-3:])
            return False, "the related tests are red (exit %d): %s" % (res.returncode, tail), True
        return True, "", True
    finally:
        git(root, "worktree", "remove", "--force", wt)
        if os.path.exists(wt):
            import shutil
            shutil.rmtree(wt, ignore_errors=True)
        git(root, "worktree", "prune")


def check(root, tip, prod):
    """(ok, line): the release_full_run=off bar for the working branch tip against the production branch prod."""
    ref = None
    for cand in ("refs/remotes/origin/" + prod, "refs/heads/" + prod):
        if git(root, "rev-parse", "--verify", "-q", cand + "^{commit}")[0] == 0:
            ref = cand
            break
    if not ref or not tip:
        return False, "NIGHTLY: release not ok: no production branch %s or no working branch tip to compare" % prod
    tasks, untested, direct = [], [], []
    for sha, parents, subject in commits(root, ref, tip):
        m = TASK_MERGE.match(subject)
        if m:
            task, head = m.group(1), parents[1] if len(parents) > 1 else sha
            tasks.append(task)
            if docs_only_range(root, "%s^1..%s" % (sha, sha)) if len(parents) > 1 else docs_only_range(root, "%s^..%s" % (sha, sha)):
                continue                     # the gate asks no test run for a document change
            res = task_result(root, task)
            if res and res[0] == "fail":
                return False, "NIGHTLY: release not ok: RELATED TESTS of %s failed at its merge (%s); fix it first" % (task, sha[:7])
            at = res[1] if res else ""
            if not res or (at and at != head and git(root, "merge-base", "--is-ancestor", at, sha)[0] != 0):
                untested.append(task)        # no pass at its merged head: its tests run below with the others
        elif len(parents) > 1 or VERSION_BUMP.match(subject):
            continue                         # a sync of production, or the version bump
        elif not docs_only_range(root, "%s^..%s" % (sha, sha)):
            direct.append(sha)
    if untested or direct:
        ok, why, ran = related_run(root, tip, ref)
        if not ok:
            return False, "NIGHTLY: release not ok: %s (%s)" % (why, ", ".join(untested + [s[:7] for s in direct]))
    line = "release: no full run (release_full_run=off): %d tasks with related tests green" % len(tasks)
    if direct:
        line += ", %d direct commits tested" % len(direct)
    return True, line
