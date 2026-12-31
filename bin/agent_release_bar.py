"""agent_release_bar.py - the release test bar (release-changed-tests-bar; python3 stdlib only).

The repo fact release_full_run (agent_repo.conf): `off` (default) or `on`.
  on:  a release needs a green full run (agent_nightly.release_ok) or one skip quote, as before.
  off: a release needs the related tests of what changed since the last release: every task merged into the working
       branch since the production branch ("Merge <task> (W8)") has a RELATED TESTS pass at its merged head (the gate
       required it at the merge, the CHECK line in agent_state.txt is the record), and the commits that belong to no
       task and are not docs-only run their related tests (agent_level.py check --base <production>) once, green. The
       listed guard files then run whole, once, on the tip (not for a docs-only release; heavy ones are only noted).
       A green run of those tests is stored (agent_release_proof.json in the git common dir) and the next check of the
       same code uses it (requirements/release-proof-reuse.md).
Used by agent_nightly.release_ok (so --release-ok and the publish say the same).
"""

import hashlib
import json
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
BATCH_TASK = "batch"                 # the task key of the BATCH REVIEW line (rules/checks.md)
WT_NAME = "agent_release_wt_%d"
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
# the lines jest and vitest print for a failure (unittest and pytest names: agent_nightly.failed_tests)
FAIL_LINE = re.compile(r"^FAIL\s+\S|^\u25cf (?!Console$)\S|Cannot find module|\bModule \S.* was not found")
MAX_FAIL_LINES = 5
PLAN_LIMIT_S = 600                   # agent_level.py check over the whole release; a repo with 2761 test files: 338 changed files took 338 s, up to 1.8x on a busy machine
PROOF = "agent_release_proof.json"   # the stored green test run, in the git common dir
PROOF_MAX_S = 24 * 3600
SHA = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
PLUGIN_FILES = ("agent_level.py", "agent_release_bar.py", "agent_nightly.py", "agent_conf.py")
# what an install writes in a dependency folder (its mtime says nothing: test runs write caches there)
INSTALL_STATE = {"node_modules": (".pnpm/lock.yaml", ".package-lock.json", ".yarn-integrity", ".yarn-state.yml"),
                 "Pods": ("Manifest.lock",), "vendor": ("composer/installed.json",),
                 ".dart_tool": ("package_config.json",)}


def full_run_on(root, warn=False):
    """True when the repo fact release_full_run is on. Unset or empty is off (the default); a value that is neither on
    nor off counts as on (fail closed), with one SETTINGS warning line when warn. A test run sets AGENT_RELEASE_FULL_RUN
    (the default only: a fact in agent_repo.conf wins) so the older nightly tests keep their bar."""
    try:
        value = agent_conf.repo_conf(root)[0].get("release_full_run", "").strip().lower()
    except Exception:
        value = ""
    if not value:
        value = os.environ.get("AGENT_RELEASE_FULL_RUN", "").strip().lower()
    if value not in ("", "on", "off") and warn:
        sys.stderr.write("SETTINGS: release_full_run=%s in agent_repo.conf is not on or off, treated as on\n" % value)
    return value not in ("", "off")


class GitFailed(Exception):
    """git gave no answer: the release is refused (refusing), never judged on an empty text."""


GIT_WHAT = {"log": "list the commits since the last release", "rev-parse": "read the repo",
            "merge-base": "compare two commits", "diff": "list the files of a commit",
            "ls-tree": "list the files at the tip", "worktree": "make the worktree to run the tests in",
            "config": "read the repo", "show-ref": "read the repo", "symbolic-ref": "read the repo"}
# the exit codes that are an answer ("no"), not a failure. show-ref --exists: 2 absent, 129 a git before 2.43 has no
# such option (known limit: there a ref that cannot be read still counts as absent)
ANSWERS_NO = {("rev-parse", "--verify"): (1,), ("merge-base", "--is-ancestor"): (1,), ("config", "--local"): (1,),
              ("symbolic-ref", "--short"): (1,), ("show-ref", "--exists"): (2, 129)}


def git(root, *args, timeout=120):
    """(exit code, stdout). The exit codes of ANSWERS_NO are an answer; every other failure and a timeout raise
    GitFailed."""
    try:
        with subprocess.Popen(["git", "-C", root] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, errors="replace", start_new_session=True) as proc:
            try:
                out, said = proc.communicate(timeout=timeout)
            except BaseException:
                import agent_nightly
                agent_nightly.kill_group(proc)    # the group: the checkout child of a killed `worktree add` writes on
                raise
    except subprocess.TimeoutExpired:
        why = "it took over %d s" % timeout
    except (OSError, subprocess.SubprocessError) as exc:
        why = str(exc)
    else:
        if proc.returncode == 0 or proc.returncode in ANSWERS_NO.get(args[:2], ()):
            return proc.returncode, out.strip()
        lines = said.strip().splitlines()
        first = [l for l in lines if l.startswith("fatal:")] + lines
        why = "exit %d%s" % (proc.returncode, ": " + first[0][:200] if first else "")
    raise GitFailed("git could not %s (%s)" % (GIT_WHAT.get(args[0], args[0]), why))


NO_TIP = "git could not read the tip of the working branch (no commit or no answer)"


def refusing(fn):
    """A check whose (ok, line) is one refusal line when git gave no answer."""
    def run(*args):
        try:
            return fn(*args)
        except GitFailed as exc:
            return False, "NIGHTLY: release not ok: %s; run the check again" % exc
    return run


def ref_sha(root, ref):
    """The commit REF names, "" when there is no such ref. rev-parse exits 1 also for a ref file that cannot be read
    or is empty, or whose object is gone: absent is only what show-ref says is absent."""
    rc, sha = git(root, "rev-parse", "--verify", "-q", ref + "^{commit}")
    if rc == 0:
        return sha
    if git(root, "show-ref", "--exists", ref)[0] == 0:
        raise GitFailed("git could not read the repo (%s is there but names no commit)" % ref)
    return ""


def reader(root):
    """The strict git reader agent_conf takes in the release check: the text, "" for a "no", else GitFailed."""
    def read(*args):
        if args[:2] == ("rev-parse", "--verify"):
            return ref_sha(root, args[-1])
        rc, text = git(root, *args)
        return text if rc == 0 else ""
    return read


def commits(root, ref, tip):
    """[(sha, [parents], subject)] on the first-parent line of the working branch since ref, oldest first."""
    text = git(root, "log", "--first-parent", "--reverse", "--format=%H%x00%P%x00%s", "%s..%s" % (ref, tip))[1]
    rows = []
    for line in text.splitlines():
        sha, parents, subject = (line.split("\0") + ["", ""])[:3]
        rows.append((sha, parents.split(), subject))
    return rows


def docs_only_range(root, rng):
    import agent_level
    return agent_level.diff_docs_only(root, rng)


def task_result(root, task, block="RELATED TESTS"):
    """(verdict, at) of the newest line of BLOCK of the task in the main repo's agent_state.txt, else None."""
    import agent_checks
    res = agent_checks.read_results([os.path.join(root, "agent_state.txt")], task).get(block)
    return (res[0], res[3]) if res else None


def resolve(root, rev):
    """The full sha REV resolves to as a commit, else ''."""
    return git(root, "rev-parse", "--verify", "-q", rev + "^{commit}")[1] if rev else ""


def only_version(root, sha):
    """True when the commit changes plugin.json alone and only its version value."""
    import agent_nightly
    files = git(root, "diff", "--name-only", sha + "^", sha)[1].splitlines()
    return files == [".claude-plugin/plugin.json"] and agent_nightly.version_only(root, sha + "^", sha)


def failing_lines(output):
    """One line that names what failed in the output of a red run (at most MAX_FAIL_LINES names); the last 3 lines
    when nothing is recognised."""
    import agent_nightly
    lines = ANSI.sub("", output).strip().splitlines()
    found = agent_nightly.failed_tests("\n".join(lines))
    for line in (l.strip() for l in lines):
        if FAIL_LINE.search(line) and line not in found:
            found.append(line)
    if not found:
        return " / ".join(lines[-3:])
    more = len(found) - MAX_FAIL_LINES
    return " / ".join(x[:200] for x in found[:MAX_FAIL_LINES]) + (" (+%d more)" % more if more > 0 else "")


def planned_cmds(wt, ref, small=False):
    """([the RELATED TESTS command of the whole change since ref], "") or ([], why it is refused). A plan with no
    RELATED TESTS line or a heavy RELATED or GUARD one (NET) is refused; in the small run (after docs-only commits) a
    plan with neither line means no related test is due."""
    try:
        plan = subprocess.run([sys.executable, os.path.join(HERE, "agent_level.py"), wt, "check", "--base", ref],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, timeout=PLAN_LIMIT_S)
    except subprocess.TimeoutExpired:
        return [], ("the test plan of this release took over %d s; set release_full_run=on in agent_repo.conf and run "
                    "%s/agent-nightly.sh --start, a green full run takes its place" % (PLAN_LIMIT_S, HERE))
    except (OSError, subprocess.SubprocessError) as exc:
        return [], "the test plan of this release did not run: %s; run the check again" % exc
    if plan.returncode != 0:
        return [], "agent_level.py check failed: %s" % (plan.stderr.strip().splitlines() or ["no output"])[-1]
    m = RELATED_LINE.search(plan.stdout)
    cmds = []
    if not m:
        heavy = [l for l in plan.stdout.splitlines() if l.startswith("NET: RELATED TESTS")]
        if heavy or not small:
            return [], ("the plan has no RELATED TESTS line (%s)" % (heavy[0][:90] if heavy else "no related tests are planned for this change"))
    elif m.group(1).strip() == "none found" and m.group(2).strip() == "-":
        pass
    elif m.group(2).strip() in ("", "-"):
        return [], "the plan's RELATED TESTS line names no command to run"
    else:
        cmds.append(m.group(2).strip())
    net = [l for l in plan.stdout.splitlines() if l.startswith("NET: GUARD TESTS")]
    if net:
        return [], "the plan's guard tests are too heavy to run here (%s)" % net[0][:90]
    return cmds, ""


def guard_files(root, tip):
    """(the listed guard files the release runs whole, a note for the release line): none when they are heavy or
    related_cmd is not set. A file that is not at the tip is left out while another one is."""
    import agent_level
    conf = agent_conf.repo_conf(root)[0]
    listed = [g.strip() for g in conf.get("guard_tests", "").split(",") if g.strip()]
    if not listed:
        return [], ""
    if not conf.get("related_cmd", "").strip():
        return [], "; guard tests not run: related_cmd is not set"
    n = agent_level.seconds(conf, "guard_seconds")
    if n is not None and n > agent_conf.CONSTANTS["check_budget_s"]:
        return [], "; guard tests not run: heavy (guard_seconds=%d)" % n
    names = set(git(root, "ls-tree", "-r", "-z", "--name-only", "--full-tree", tip)[1].split("\0"))
    have = [g for g in listed if os.path.normpath(g) in names]
    lost = [g for g in listed if g not in have]
    if have and lost:
        return have, "; guard files not at the tip, left out: %s" % ", ".join(lost)
    return listed, ""            # none at the tip: the run is red


def related_run(root, tip, ref, guards=(), related=True, small=False):
    """Run the related tests of the whole change since ref (when related) and then the guard files GUARDS whole, in a
    short-lived worktree of tip. Returns (ok, reason). Only an explicit `RELATED TESTS: none found | run: -` runs no
    related test and is green (planned_cmds). The worktree gets the main checkout's dependency folders and
    full_link_files as symlinks, as the nightly's does."""
    import agent_nightly
    gitdir = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")[1]
    wt = agent_nightly.scratch_path(gitdir, WT_NAME % os.getpid())     # never under .git: jest ignores those paths
    agent_nightly.drop_scratch(root, wt)                                  # a killed run's leftover with this pid
    try:
        git(root, "worktree", "add", "-q", "--detach", wt, tip)
        cmds = []
        if related:
            planned, why = planned_cmds(wt, ref, small)
            if why:
                return False, why
            cmds = [("related", c) for c in planned]
        if guards:
            import agent_level
            cmds.append(("guard", agent_level.fill(agent_conf.repo_conf(root)[0]["related_cmd"], guards)))
        notes = []
        if cmds:                # linked only after the plan, so a link is never a changed file in it
            agent_nightly.link_deps(root, wt)
            notes = agent_nightly.link_files(root, wt)
            for note in notes:
                sys.stderr.write(note + "\n")
        said = "".join("; " + note for note in notes)
        for what, cmd in cmds:
            try:
                res = subprocess.run(cmd, shell=True, cwd=wt, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, universal_newlines=True, errors="replace", timeout=3600)
            except (OSError, subprocess.SubprocessError) as exc:
                return False, "the %s tests did not run: %s%s" % (what, exc, said)
            if res.returncode != 0:
                return False, "the %s tests are red (exit %d): %s%s" % (what, res.returncode, failing_lines(res.stdout), said)
        return True, ""
    finally:
        agent_nightly.drop_scratch(root, wt)      # unlinks first: the removal never reaches the main checkout


def digest(parts):
    whole = hashlib.sha256()
    for part in parts:
        data = part if isinstance(part, bytes) else str(part).encode("utf-8", "surrogateescape")
        whole.update(b"%d:" % len(data) + data)
    return whole.hexdigest()


def read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def conf_hash(root):
    """The repo conf in use (the managed one in a hub) without edge= lines, comments and empty lines."""
    lines = [l.strip() for l in read_bytes(agent_conf.conf_file(root)).splitlines()]
    return digest(l for l in lines if l and not l.startswith(b"#") and l.split(b"=", 1)[0].strip() != b"edge")


def plugin_id():
    import agent_update
    version = agent_update.installed_version(os.path.dirname(HERE))
    if not version:
        raise OSError("no plugin version")
    return "%s %s" % (version, digest(read_bytes(os.path.join(HERE, name)) for name in PLUGIN_FILES))


def links_hash(root):
    """One hash over what the test worktree gets as links from the main checkout: the full_link_files entries and the
    install state of the dependency folders."""
    import agent_nightly

    def fail(exc):
        raise exc
    parts = []
    for rel in agent_nightly.link_file_list(root):
        path = os.path.join(root, rel)
        if agent_nightly.unsafe_link_path(rel) or not os.path.lexists(path):
            continue
        parts.append(rel)
        if not os.path.isdir(path):
            parts.append(read_bytes(path))
            continue
        for base, dirs, files in os.walk(path, onerror=fail):
            dirs.sort()
            parts += [os.path.relpath(os.path.join(base, d), path) for d in dirs]
            for name in sorted(files):
                full = os.path.join(base, name)
                st = os.lstat(full)
                parts += [os.path.relpath(full, path), st.st_size, st.st_mtime_ns]
    for rel in agent_nightly.dep_places(root):
        parts.append(rel)
        for state in INSTALL_STATE.get(os.path.basename(rel), ()):
            path = os.path.join(root, rel, state)
            if os.path.isfile(path):
                parts += [state, read_bytes(path)]
    return digest(parts)


def proof_fields(root, tip, ref):
    """What a stored run is about; "" for a field that cannot be read (never equal to a stored one, never stored)."""
    def field(fn, *args):
        try:
            return fn(*args)
        except Exception:
            return ""
    return {"tip": tip, "prod": resolve(root, ref), "conf": field(conf_hash, root), "plugin": field(plugin_id),
            "links": field(links_hash, root)}


def read_proof(path):
    """The stored record, or None when there is none or anything in it is off."""
    try:
        with open(path, encoding="utf-8") as fh:
            rec = json.load(fh)
        texts = all(isinstance(rec[k], str) and rec[k] for k in ("tip", "prod", "conf", "plugin", "links", "finished"))
        if texts and SHA.match(rec["tip"]) and SHA.match(rec["prod"]) and isinstance(rec["related"], bool) \
                and isinstance(rec["guards"], list) and all(isinstance(g, str) for g in rec["guards"]):
            return rec
    except Exception:
        pass
    return None


def proof_counts(root, rec, now, guards, related):
    """True when the stored run REC covers the run that is due: the same production, conf, plugin and links, at most
    24 hours old, and its tip is the tip now or only docs-only commits lie between them."""
    import agent_nightly
    if any(rec[k] != now[k] for k in ("prod", "conf", "plugin", "links")):
        return False
    if (related and not rec["related"]) or not set(guards) <= set(rec["guards"]):
        return False
    done = agent_nightly.parse(rec["finished"])
    if done is None or not 0 <= (agent_nightly.now() - done).total_seconds() <= PROOF_MAX_S:
        return False
    if rec["tip"] == now["tip"]:
        return True
    try:
        old = resolve(root, rec["tip"])
    except GitFailed:
        return False             # a stored sha git does not know: run the tests, never refuse
    return bool(old) and git(root, "merge-base", "--is-ancestor", old, now["tip"])[0] == 0 \
        and docs_only_range(root, "%s..%s" % (old, now["tip"]))


def stored_run(root, tip, ref, guards, related):
    """related_run, or the stored green one in its place. Returns (ok, reason, the part of the release line that
    says a stored run was used). After docs-only commits the tests and guards that read them run first; when that is
    not green for any reason, the whole run decides."""
    import agent_nightly
    path = os.path.join(agent_nightly.common_dir(root), PROOF)
    now = proof_fields(root, tip, ref)
    rec = read_proof(path)
    if rec and proof_counts(root, rec, now, guards, related):
        said = ", tests of %s reused (%s)" % (rec["tip"][:7], rec["finished"])
        if rec["tip"] == tip:
            return True, "", said
        try:
            if related_run(root, tip, rec["tip"], guards, True, small=True)[0]:
                return True, "", said
        except Exception:
            pass
    try:
        os.unlink(path)          # a red or killed run leaves none
    except OSError:
        pass                     # no record, or one that cannot be written either (said below)
    ok, why = related_run(root, tip, now["prod"] or ref, guards, related)
    if ok and all(now.values()) and proof_fields(root, agent_nightly.tip_of(root), ref) == now:
        rec = dict(now, related=related, guards=list(guards),
                   finished=agent_nightly.now().strftime(agent_nightly.FMT))
        try:
            agent_nightly.atomic_write(path, json.dumps(rec) + "\n")
        except OSError as exc:
            sys.stderr.write("RELEASE: the test result is not stored (%s); the next check runs the tests again\n" % exc)
    return ok, why, ""


def prod_ref(root, prod):
    for cand in ("refs/remotes/origin/" + prod, "refs/heads/" + prod):
        if ref_sha(root, cand):
            return cand
    return None


def kind_of(root, ref, sha, parents, subject):
    """"task" (a W8 merge), "skip" (a sync of production, the version bump, a docs-only commit) or "direct"."""
    one = "%s^1..%s" % (sha, sha) if len(parents) > 1 else "%s^..%s" % (sha, sha)
    if TASK_MERGE.match(subject):
        return "task"
    if len(parents) > 1 and git(root, "merge-base", "--is-ancestor", parents[1], ref)[0] == 0:
        return "skip"
    if len(parents) == 1 and VERSION_BUMP.match(subject) and only_version(root, sha):
        return "skip"
    return "skip" if docs_only_range(root, one) else "direct"


def direct_commits(root, ref, tip):
    """The commits since ref that belong to no task and are not docs-only, oldest first."""
    return [sha for sha, parents, subject in commits(root, ref, tip) if kind_of(root, ref, sha, parents, subject) == "direct"]


@refusing
def batch_review(root, tip, prod):
    """direct-lane-small: (ok, why). Direct commits need a BATCH REVIEW pass of task `batch` at or after the newest of
    them, written by a reviewer the main manager launched for that task (a record dated at or before the pass), not by
    the main manager. Used on both release paths (release_full_run on and off)."""
    ref = prod_ref(root, prod)
    if not tip:
        raise GitFailed(NO_TIP)
    if not ref:
        return True, ""                      # the caller's own check says there is no production branch
    direct = direct_commits(root, ref, tip)
    if not direct:
        return True, ""
    import agent_checks
    res = agent_checks.read_results([os.path.join(root, "agent_state.txt")], BATCH_TASK).get("BATCH REVIEW")
    at = resolve(root, res[3]) if res and res[3] else ""
    why = ""
    if not res or res[0] != "pass":
        why = "no BATCH REVIEW pass"
    elif agent_checks.by_main_manager(res[1]):
        why = "the BATCH REVIEW pass is by the main manager"
    elif not agent_checks.launched(agent_checks.read_launches(agent_checks.common_dir(root), BATCH_TASK), "reviewer", res[4]):
        why = "no reviewer launched by the main manager for task %s before the BATCH REVIEW pass" % BATCH_TASK
    elif not at or git(root, "merge-base", "--is-ancestor", direct[-1], at)[0] != 0 \
            or git(root, "merge-base", "--is-ancestor", at, tip)[0] != 0:
        why = "the BATCH REVIEW pass is not at or after the newest direct commit"
    if why:
        return False, ("NIGHTLY: release not ok: %d direct commits need a BATCH REVIEW (task %s): %s (%s); launch it with "
                       "description `%s Reviewer: BATCH REVIEW`, agent type auto-pipeline:reviewer" % (
                           len(direct), BATCH_TASK, why, ", ".join(x[:7] for x in direct), BATCH_TASK))
    return True, ""


@refusing
def check(root, tip, prod):
    """(ok, line): the release_full_run=off bar for the working branch tip against the production branch prod."""
    ref = prod_ref(root, prod)
    if not tip:
        raise GitFailed(NO_TIP)
    if not ref:
        return False, "NIGHTLY: release not ok: no production branch %s to compare" % prod
    tasks, untested, direct = [], [], []
    for sha, parents, subject in commits(root, ref, tip):
        kind = kind_of(root, ref, sha, parents, subject)
        if kind == "task":
            task, head = TASK_MERGE.match(subject).group(1), parents[1] if len(parents) > 1 else sha
            tasks.append(task)
            if docs_only_range(root, "%s^1..%s" % (sha, sha) if len(parents) > 1 else "%s^..%s" % (sha, sha)):
                continue                     # the gate asks no test run for a document change
            for block in ("RELATED TESTS", "GUARD TESTS"):
                res = task_result(root, task, block)
                if res and res[0] == "fail":
                    return False, "NIGHTLY: release not ok: %s of %s failed at its merge (%s); fix it first" % (block, task, sha[:7])
            res = task_result(root, task)
            at = resolve(root, res[1]) if res and res[1] else ""
            if not res or res[0] != "pass" or at not in (head, sha):
                untested.append(task)        # no pass at its merged head: its tests run below, like a direct commit
        elif kind == "direct":
            direct.append(sha)
    if direct:
        ok, why = batch_review(root, tip, prod)
        if not ok:
            return False, why
    guards, note = ([], "") if docs_only_range(root, "%s...%s" % (ref, tip)) else guard_files(root, tip)
    reused = ""
    if untested or direct or guards:
        ok, why, reused = stored_run(root, tip, ref, guards, bool(untested or direct))
        if not ok:
            names = ", ".join(untested + [s[:7] for s in direct])
            return False, "NIGHTLY: release not ok: %s%s" % (why, " (%s)" % names if names else "")
    line = "release: no full run (release_full_run=off): %d tasks with related tests green" % len(tasks)
    if direct:
        line += ", %d direct commits tested" % len(direct)
    return True, line + (", guard tests green" if guards else "") + reused + note
