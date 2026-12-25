"""agent-files: where the agent files live, and a name on every record (requirements/agent-files.md).

Every agent file (agent_todo.txt, agent_ideas.txt, agent_worktree.txt, agent_completed.txt, agent_estimate.txt) is
git-ignored and untracked in the main checkout: no worktree gets a copy. The todo and the ideas are local, always
(sharing them through git was removed, requirements/settings-cleanup.md). agent_completed.txt and agent_estimate.txt also
go onto the fixed branch ap-data: whatever script writes one commits it there (git plumbing: HEAD and the index of the
checkout never move) and pushes `origin ap-data` at once. A push refused because the remote moved: fetch, merge, push
again. Any other failure: the work goes on, one line says so, the next write pushes it. No remote: commit only.
  agent_completed.txt   every new line of both sides stays; a line one side removed is removed
  agent_estimate.txt    ours
agent_repo.conf task_place=tree (written by the cloud pack only): the files stay tracked in the code tree, no ap-data.

The name = `git config user.name` of the clone, trimmed, spaces kept; git has none: the login name.
  idea add "<text> | <date> | by <name>", park add "... | by <name>", todo line " | owner <name>"
  idea list, board, questions   "[<name>]" beside the record (questions --json: "by")

Commands (bin/agent-file.sh):
  files show                    "files: place=<ap-data|tree>", then "<file>: local" or "<file>: in git" per agent file
  files sync                    fetch origin ap-data, merge, commit, push
  files move                    main checkout only: every tracked agent file leaves the code branch, content kept (a copy in
                                <git common dir>/agent-files-kept/), the ignore lines are written, the history goes onto
                                ap-data. Refused, nothing moves: outside the main checkout, a staged change of another file.
                                Run twice, the second run changes nothing. It never pushes the code branch.
  files set task_place <data|tree>   the fact in agent_repo.conf, one code-branch commit
"""

import atexit
import copy
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from scripthelp import ROOT, ScriptCase, ScriptRepo  # noqa: E402

AGENT_FILES = ("agent_todo.txt", "agent_ideas.txt", "agent_worktree.txt", "agent_completed.txt",
               "agent_estimate.txt")
LOCAL = ("agent_todo.txt", "agent_ideas.txt", "agent_worktree.txt")
DATA = "ap-data"
NOW = "2026-11-26 10:00"


def git(path, *args, env=None, check=True):
    r = subprocess.run(["git", "-C", path] + list(args), capture_output=True, text=True, env=env)
    if check and r.returncode != 0:
        raise AssertionError("git %s failed in %s:\n%s%s" % (" ".join(args), path, r.stdout, r.stderr))
    return r.stdout


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def head(path):
    return git(path, "rev-parse", "HEAD").strip()


def head_files(path):
    """The paths the HEAD commit changed."""
    return sorted(git(path, "show", "--name-only", "--format=", "HEAD").split())


def tip(path, ref=DATA):
    """The commit of a ref, "" when there is none."""
    return git(path, "rev-parse", "-q", "--verify", ref + "^{commit}", check=False).strip()


def data_file(path, name, ref=DATA):
    """A file as the data branch holds it, None when it is not there."""
    r = subprocess.run(["git", "-C", path, "show", "%s:%s" % (ref, name)], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def tracked(path, name):
    return git(path, "ls-files", "--", name).strip() != ""


def ignored(path, name):
    return subprocess.run(["git", "-C", path, "check-ignore", "-q", "--", name]).returncode == 0


def porcelain(path, name=None):
    args = ["status", "--porcelain", "--untracked-files=all"]
    if name:
        args += ["--", name]
    return git(path, *args)


def todo_line(name, owner=None, extra=""):
    line = "%s | small | the %s task | est 30m | opened 2026-11-26 09:00 | by main" % (name, name)
    if owner:
        line += " | owner %s" % owner
    return line + extra


def no_identity(base):
    home = os.path.join(base, "empty_home")
    os.makedirs(home, exist_ok=True)
    return {"HOME": home, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "XDG_CONFIG_HOME": home}


# test-slim-3: what a case builds in its setUp (repo, init, remote, clones) is built ONCE per process in a
# template folder and copied for every test (shutil.copytree, symlinks kept), like tests/scripthelp.py does for
# the plain seeded project. The copy keeps absolute paths in exactly one kind of file, a git "config" (the
# remote url of a clone): those are rewritten to the new folder. AGENT_TEST_NO_TEMPLATE=1 builds every test's
# fixture the slow way.
_TEMPLATES = {}


def _remap(value, old, new):
    """value with the folder `old` in every string replaced by `new`."""
    if isinstance(value, str):
        return value.replace(old, new)
    if isinstance(value, dict):
        return {_remap(k, old, new): _remap(v, old, new) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return type(value)(_remap(v, old, new) for v in value)
    return value


def _config_files(base):
    """The git config files under base that name base (a remote url): their relative paths."""
    found = []
    for folder, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d not in ("objects", "plugin")]
        if "config" in files:
            full = os.path.join(folder, "config")
            if base in read(full):
                found.append(os.path.relpath(full, base))
    return found


def _copy_of(template, configs):
    """A ScriptRepo that is a copy of the template repo, in a folder of its own."""
    base = os.path.realpath(tempfile.mkdtemp(prefix="auto_pipeline_"))
    shutil.copytree(template.base, base, symlinks=True, dirs_exist_ok=True)
    repo = ScriptRepo.__new__(ScriptRepo)
    for key, value in vars(template).items():
        setattr(repo, key, _remap(copy.copy(value), template.base, base))
    for rel in configs:
        full = os.path.join(base, rel)
        write(full, read(full).replace(template.base, base))
    return repo


def _drop_templates():
    for value in _TEMPLATES.values():
        if len(value) == 2:   # the packed project of Ex5
            shutil.rmtree(value[0].base, ignore_errors=True)
            continue
        value[0].cleanup()


atexit.register(_drop_templates)


class FilesCase(ScriptCase):
    """A project made by init in a fresh git repo (only seed.txt tracked before it).

    build() is the old setUp: it makes the fixture. setUp() runs it once per process (per build function and
    name, see template_extra) and gives every test a copy. A subclass changes build(), not setUp(), for what the
    copy should already hold; what must not be copied (a file that names its own folder) goes in its setUp()."""

    script = "agent-file.sh"
    name = "Dana"

    def template_extra(self):
        return ()

    def build(self):
        self.repo = ScriptRepo(init_project=False)
        self.dir = self.repo.dir
        self.repo.git_init(self.dir)
        git(self.dir, "config", "user.name", self.name)
        self.assertOk(self.repo.run("agent-init.sh", "--no-measure", "--no-branch"))

    def setUp(self):
        if os.environ.get("AGENT_TEST_NO_TEMPLATE"):
            self.build()
            self.addCleanup(self.repo.cleanup)
            return
        key = (type(self).build, self.name, self.template_extra())
        if key not in _TEMPLATES:
            scratch = type(self)(self._testMethodName)
            start = set(vars(scratch))
            scratch.build()
            attrs = {k: v for k, v in vars(scratch).items() if k not in start and k != "repo"}
            _TEMPLATES[key] = (scratch.repo, attrs, _config_files(scratch.repo.base))
        template, attrs, configs = _TEMPLATES[key]
        self.repo = _copy_of(template, configs)
        self.addCleanup(self.repo.cleanup)
        for name, value in attrs.items():
            setattr(self, name, _remap(copy.deepcopy(value), template.base, self.repo.base))

    def af(self, *args, cwd=None, ok=True, env=None):
        e = {"AGENT_FAKE_NOW": NOW}
        e.update(env or {})
        r = self.repo.run("agent-file.sh", *args, cwd=cwd or self.dir, env=e)
        self.assertNotIn("Traceback", r.stderr)
        if ok:
            self.assertOk(r)
        return r

    def conf(self, root=None):
        out = {}
        for line in read(os.path.join(root or self.dir, "agent_repo.conf")).splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
        return out

    def commit_all(self, path=None, msg="setup"):
        path = path or self.dir
        git(path, "add", "-A")
        git(path, "commit", "-q", "-m", msg, "--allow-empty")

    def make_remote(self):
        """A bare origin for this clone; the code branch pushed."""
        self.bare = os.path.join(self.repo.base, "remote.git")
        subprocess.run(["git", "init", "-q", "--bare", self.bare], check=True, capture_output=True)
        git(self.dir, "remote", "add", "origin", self.bare)
        self.branch = git(self.dir, "symbolic-ref", "--short", "HEAD").strip()
        git(self.dir, "push", "-q", "-u", "origin", self.branch)

    def refuse_data_pushes(self):
        hook = os.path.join(self.bare, "hooks", "pre-receive")
        write(hook, "#!/bin/sh\nwhile read old new ref; do\n  [ \"$ref\" = refs/heads/%s ] && "
                    "{ echo 'protected branch' >&2; exit 1; }\ndone\nexit 0\n" % DATA)
        os.chmod(hook, 0o755)
        return hook


class OldRepoCase(FilesCase):
    """A repo that tracks every agent file (the state before this task), with real lines in them."""

    def build(self):
        super().build()
        with open(os.path.join(self.dir, ".gitignore")) as fh:
            keep = [l for l in fh.read().splitlines() if l not in AGENT_FILES]
        write(os.path.join(self.dir, ".gitignore"), "".join(l + "\n" for l in keep))
        write(os.path.join(self.dir, "agent_todo.txt"), todo_line("t0") + "\n")
        write(os.path.join(self.dir, "agent_ideas.txt"), "an old idea | 2026-11-01 10:00 | by main\n")
        write(os.path.join(self.dir, "agent_worktree.txt"), "/tmp/wt | t0 | working | since 2026-11-26 09:00\n")
        write(os.path.join(self.dir, "agent_completed.txt"), "2026-11-01 | old | the old task | est 5m actual 5m\n")
        write(os.path.join(self.dir, "agent_estimate.txt"), '{"version": 1}\n')
        git(self.dir, "add", "-f", "--", *AGENT_FILES)
        self.commit_all(msg="old style: the agent files tracked")
        for name in AGENT_FILES:
            self.assertTrue(tracked(self.dir, name), name)


# ---------------------------------------------------------------- section 2 and 7: setup in a new repo


class Ex1SetupInANewRepo(FilesCase):
    def test_every_agent_file_is_ignored_and_not_listed(self):
        # section 2: in the main checkout every agent file is git-ignored and untracked (the history too: it lives
        # on ap-data; the example line "agent_completed.txt is not ignored" predates the data branch)
        status = porcelain(self.dir)
        for name in AGENT_FILES:
            with self.subTest(name=name):
                self.assertNotIn(name, status)
                self.assertTrue(ignored(self.dir, name), "%s is not ignored" % name)

    def test_init_writes_no_sharing_fact(self):
        # owner 2026-11-26 (TELL 3a14d2f4): the person's Configure is the default; only a repo value overrides it
        conf = self.conf()
        self.assertNotIn("task_files", conf)
        self.assertNotIn("task_take", conf)
        self.assertFalse(ignored(self.dir, "agent_repo.conf"))
        self.assertNotIn("data_branch", conf)

    def test_init_twice_changes_nothing(self):
        before = {n: read(os.path.join(self.dir, n)) for n in (".gitignore", "agent_repo.conf")}
        self.assertOk(self.repo.run("agent-init.sh", "--no-measure", "--no-branch"))
        self.assertEqual({n: read(os.path.join(self.dir, n)) for n in before}, before)

    def test_files_show_names_where_each_file_lives(self):
        out = self.af("files", "show").stdout
        self.assertEqual(out.splitlines()[0], "files: place=ap-data")
        for name in LOCAL:
            self.assertIn("%s: local" % name, out)
        self.assertIn("agent_completed.txt: in git", out)
        self.assertIn("agent_estimate.txt: in git", out)

# ---------------------------------------------------------------- section 5 and 7: the move command


class Ex2MoveARepoThatTracksTheTodo(OldRepoCase):
    def build(self):
        super().build()
        with open(os.path.join(self.dir, "agent_todo.txt"), "a") as fh:
            fh.write("".join(todo_line(n) + "\n" for n in ("a", "b", "c")))
        self.before = {n: read(os.path.join(self.dir, n)) for n in AGENT_FILES}
        self.out = self.af("files", "move").stdout

    def test_the_file_keeps_its_lines(self):
        self.assertEqual(read(os.path.join(self.dir, "agent_todo.txt")), self.before["agent_todo.txt"])

    def test_it_is_out_of_git(self):
        self.assertEqual(git(self.dir, "ls-files", "agent_todo.txt").strip(), "")
        self.assertTrue(ignored(self.dir, "agent_todo.txt"))
        self.assertNotIn("agent_todo.txt", porcelain(self.dir))

    def test_a_new_worktree_has_no_agent_file(self):
        wt = os.path.join(self.repo.base, "wt_new")
        git(self.dir, "worktree", "add", "-q", "-b", "new-task", wt)
        for name in AGENT_FILES:
            self.assertFalse(os.path.exists(os.path.join(wt, name)), name)

    def test_a_copy_goes_into_the_git_folder(self):
        gd = git(self.dir, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        copies = glob.glob(os.path.join(gd, "agent-files-kept", "agent_todo.txt*"))
        self.assertTrue(copies, "no copy under %s/agent-files-kept" % gd)
        self.assertIn(self.before["agent_todo.txt"], [read(c) for c in copies])

    def test_every_file_keeps_its_content_and_leaves_the_code_branch(self):
        for name in AGENT_FILES:
            with self.subTest(name=name):
                self.assertFalse(tracked(self.dir, name))
                self.assertEqual(read(os.path.join(self.dir, name)), self.before[name])

    def test_the_history_goes_onto_the_data_branch(self):
        self.assertEqual(data_file(self.dir, "agent_completed.txt"), self.before["agent_completed.txt"])
        self.assertEqual(data_file(self.dir, "agent_estimate.txt"), self.before["agent_estimate.txt"])
        self.assertIsNone(data_file(self.dir, "agent_todo.txt"), "a local todo went onto the data branch")
        self.assertIsNone(data_file(self.dir, "agent_worktree.txt"))

    def test_it_says_what_it_did_per_file(self):
        for name in LOCAL:
            self.assertIn("%s: local" % name, self.out)
        self.assertIn("agent_completed.txt: in git", self.out)
        self.assertIn("files move: done", self.out)

    def test_the_tree_is_clean_after_it(self):
        self.assertEqual(porcelain(self.dir).strip(), "", porcelain(self.dir))
        self.assertEqual(set(head_files(self.dir)) - {".gitignore"}, set(AGENT_FILES))

    def test_a_second_run_changes_nothing(self):
        sha, data = head(self.dir), tip(self.dir)
        gd = git(self.dir, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        copies = sorted(os.listdir(os.path.join(gd, "agent-files-kept")))
        files = {n: read(os.path.join(self.dir, n)) for n in AGENT_FILES + (".gitignore",)}
        out = self.af("files", "move").stdout
        self.assertEqual((head(self.dir), tip(self.dir)), (sha, data))
        self.assertEqual(sorted(os.listdir(os.path.join(gd, "agent-files-kept"))), copies)
        self.assertEqual({n: read(os.path.join(self.dir, n)) for n in files}, files)
        self.assertIn("files move: nothing changed", out)
        for name in LOCAL:
            self.assertIn("%s: local (already)" % name, out)


class TestMoveRefusals(OldRepoCase):
    def test_a_staged_product_file_is_refused_and_nothing_moves(self):
        with open(os.path.join(self.dir, "seed.txt"), "a") as fh:
            fh.write("product change\n")
        git(self.dir, "add", "seed.txt")
        sha = head(self.dir)
        r = self.af("files", "move", ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("staged", r.stderr)
        self.assertEqual(head(self.dir), sha)
        self.assertTrue(tracked(self.dir, "agent_todo.txt"))
        self.assertEqual(tip(self.dir), "")

    def test_it_runs_only_in_the_main_checkout(self):
        wt = os.path.join(self.repo.base, "wt_side")
        git(self.dir, "worktree", "add", "-q", "-b", "side", wt)
        r = self.af("files", "move", cwd=wt, ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("main checkout", r.stderr)


class TestTheMoveInTheOtherClone(OldRepoCase):
    """Both clones track the agent files; Dana moves and pushes; Lee Kim's move settles the pull."""

    def build(self):
        super().build()
        self.make_remote()
        self.b = os.path.join(self.repo.base, "leekim")
        subprocess.run(["git", "clone", "-q", self.bare, self.b], check=True, capture_output=True)
        git(self.b, "config", "user.name", "Lee Kim")
        git(self.b, "config", "user.email", "leekim@example.invalid")
        with open(os.path.join(self.b, "agent_todo.txt"), "a") as fh:
            fh.write(todo_line("his-local-task") + "\n")
        self.b_files = {n: read(os.path.join(self.b, n)) for n in LOCAL}
        self.af("files", "move")
        git(self.dir, "push", "-q")
        self.out = self.af("files", "move", cwd=self.b).stdout

    def test_his_local_files_keep_their_content(self):
        for name in LOCAL:
            self.assertEqual(read(os.path.join(self.b, name)), self.b_files[name], name)

    def test_he_is_at_the_upstream_and_nothing_is_tracked(self):
        self.assertEqual(head(self.b), head(self.dir))
        for name in AGENT_FILES:
            self.assertFalse(tracked(self.b, name), name)
            self.assertTrue(ignored(self.b, name), name)
        self.assertEqual(porcelain(self.b).strip(), "", porcelain(self.b))

    def test_his_history_is_the_shared_one(self):
        self.assertEqual(tip(self.b), tip(self.dir))
        self.assertEqual(read(os.path.join(self.b, "agent_completed.txt")), data_file(self.dir, "agent_completed.txt"))


class TestFilesSet(FilesCase):
    def build(self):
        super().build()
        self.commit_all()

    def test_the_place_is_committed_and_the_tree_makes_no_data_branch(self):
        self.af("files", "set", "task_place", "tree")
        self.assertEqual(self.conf().get("task_place"), "tree")
        self.assertEqual(head_files(self.dir), ["agent_repo.conf"])
        self.assertEqual(self.af("files", "show").stdout.splitlines()[0], "files: place=tree")
        self.af("todo", "add", "t", "small", "the t task", "30")
        self.af("todo", "done", "t", "--work", "20", "--type", "script", "--lane", "fast")
        self.assertEqual(tip(self.dir), "")

    def test_a_bad_value_and_the_removed_keys_are_refused(self):
        before = read(os.path.join(self.dir, "agent_repo.conf"))
        for key, value in (("task_place", "nowhere"), ("task_files", "ideas,todo"), ("task_take", "anyone"),
                           ("data_branch", "main")):
            with self.subTest(key=key):
                r = self.af("files", "set", key, value, ok=False)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
                self.assertEqual(read(os.path.join(self.dir, "agent_repo.conf")), before)


class TestTheOldSharingKeysDoNothing(FilesCase):
    """agent_repo.conf and Configure still hold the removed keys: the todo and the ideas are local all the same, the
    history goes onto ap-data, anybody works any task."""

    OLD = {"task_files": "ideas,todo", "task_take": "anyone", "data_branch": "team-data"}

    def build(self):
        super().build()
        path = os.path.join(self.dir, "agent_repo.conf")
        write(path, read(path) + "".join("%s = %s\n" % kv for kv in sorted(self.OLD.items())))
        self.commit_all()
        self.repo._settings(lambda options: options.update(self.OLD))

    def old_shared_todo(self):
        """ap-data as the removed feature left it: it holds a todo and ideas too."""
        entries = ""
        for name, text in (("agent_ideas.txt", "an old shared idea | 2026-11-01 10:00 | by Lee Kim\n"),
                           ("agent_todo.txt", todo_line("old-shared", owner="Lee Kim") + "\n")):
            tmp = os.path.join(self.repo.base, "blob")
            write(tmp, text)
            entries += "100644 blob %s\t%s\n" % (git(self.dir, "hash-object", "-w", tmp).strip(), name)
        tree = subprocess.run(["git", "-C", self.dir, "mktree"], input=entries, capture_output=True, text=True,
                              check=True).stdout.strip()
        sha = git(self.dir, "commit-tree", tree, "-m", "shared before").strip()
        git(self.dir, "update-ref", "refs/heads/" + DATA, sha)

    def test_the_todo_and_the_ideas_stay_local(self):
        self.old_shared_todo()
        out = self.af("files", "show").stdout
        self.assertEqual(out.splitlines()[0], "files: place=ap-data")
        for name in LOCAL:
            self.assertIn("%s: local" % name, out)
        before = tip(self.dir)
        self.af("idea", "add", "a local idea")
        self.af("todo", "add", "t", "small", "the t task", "30")
        self.af("files", "sync")
        self.assertEqual(tip(self.dir), before)
        self.assertNotIn("old-shared", read(os.path.join(self.dir, "agent_todo.txt")))
        self.assertNotIn("old shared", read(os.path.join(self.dir, "agent_ideas.txt")))
        self.af("todo", "done", "t", "--work", "5", "--type", "script", "--lane", "fast")
        self.assertIn("| t |", data_file(self.dir, "agent_completed.txt") or "")
        self.assertIn("old-shared", data_file(self.dir, "agent_todo.txt") or "", "what was shared is never deleted")

    def test_no_other_data_branch_is_made(self):
        self.af("todo", "add", "t", "small", "the t task", "30")
        self.af("todo", "done", "t", "--work", "5", "--type", "script", "--lane", "fast")
        self.assertIn("| t |", data_file(self.dir, "agent_completed.txt") or "")
        self.assertEqual(tip(self.dir, "team-data"), "")

    def test_the_task_of_another_person_is_worked(self):
        for extra in ("", " | assignee Sam", " | taken Sam"):
            with self.subTest(extra=extra):
                write(os.path.join(self.dir, "agent_todo.txt"), todo_line("t", owner="Lee Kim", extra=extra) + "\n")
                self.assertEqual(self.dispatch("t").returncode, 0)
                self.af("todo", "stage", "t", "brief")
                self.af("todo", "done", "t", "--work", "5", "--type", "script", "--lane", "fast")

    def dispatch(self, task):
        """The main manager of this clone launches '<task> Deputy' through the board guard."""
        gd = git(self.dir, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        write(os.path.join(gd, "agent_main.lock"), "%d 2026-11-26 09:00 s-main term_main\n" % os.getpid())
        cfg = os.path.join(self.repo.base, "cfg")
        os.makedirs(cfg, exist_ok=True)
        payload = {"session_id": "s1", "transcript_path": os.path.join(cfg, "t.jsonl"), "cwd": self.dir,
                   "permission_mode": "bypassPermissions", "hook_event_name": "PreToolUse", "tool_name": "Agent",
                   "tool_use_id": "toolu_%d" % len(os.listdir(cfg)),
                   "tool_input": {"description": "%s Deputy" % task, "prompt": "brief",
                                  "subagent_type": "auto-pipeline:fast-lane-deputy", "run_in_background": True}}
        r = self.repo.run("agent-guard.sh", cwd=self.dir, stdin=json.dumps(payload),
                          env={"CLAUDE_PID": str(os.getpid()), "CLAUDE_CONFIG_DIR": cfg, "AGENT_FAKE_NOW": NOW})
        self.assertNotIn("Traceback", r.stderr)
        return r

    def test_take_and_assign_are_no_commands(self):
        write(os.path.join(self.dir, "agent_todo.txt"), todo_line("t", owner="Dana") + "\n")
        for args in (("take", "t"), ("assign", "t", "Sam")):
            with self.subTest(args=args):
                self.assertEqual(self.af("todo", *args, ok=False).returncode, 2)
                self.assertEqual(read(os.path.join(self.dir, "agent_todo.txt")), todo_line("t", owner="Dana") + "\n")


class TestABarName(FilesCase):
    def test_a_bar_name_never_closes_a_task(self):
        # script-speed (TELL dddf2dd3): a name holding " | " is no todo line
        write(os.path.join(self.dir, "agent_todo.txt"), todo_line("t") + "\n")
        r = self.af("todo", "done", "t | small", "--work", "5", "--type", "script", "--lane", "fast", ok=False)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("no todo line named: t | small", r.stderr)
        self.assertEqual(read(os.path.join(self.dir, "agent_todo.txt")), todo_line("t") + "\n")


# ---------------------------------------------------------------- section 2 and 7: the writers commit to ap-data


class TestCeoNeverCommits(FilesCase):
    def test_a_ceo_run_that_changes_a_shared_file_makes_no_data_commit(self):
        self.commit_all()
        self.af("todo", "add", "t", "small", "the t task", "30")
        self.af("todo", "done", "t", "--work", "20", "--type", "script", "--lane", "fast")
        before = tip(self.dir)
        self.assertNotEqual(before, "")       # a shared write does commit: the control
        line = read(os.path.join(self.dir, "agent_completed.txt")).splitlines()[-1].replace("| t |", "| u |")
        self.repo.write_bin_script("agent_ceo.py", "#!/usr/bin/env python3\nopen('agent_completed.txt', 'a').write(%r + '\\n')\n" % line)
        self.af("ceo", "board")
        self.assertIn("| u |", read(os.path.join(self.dir, "agent_completed.txt")))   # the file did change
        self.assertEqual(tip(self.dir), before)


class Ex3TodoDoneCommitsTheHistory(FilesCase):
    def test_the_record_goes_onto_the_data_branch_and_the_checkout_does_not_move(self):
        self.commit_all()
        with open(os.path.join(self.dir, "seed.txt"), "a") as fh:
            fh.write("a product change in progress\n")
        git(self.dir, "add", "seed.txt")
        with open(os.path.join(self.dir, "seed.txt"), "a") as fh:
            fh.write("and an unstaged one\n")
        self.af("todo", "add", "t", "small", "the t task", "30")
        sha, staged = head(self.dir), git(self.dir, "diff", "--cached")
        self.af("todo", "done", "t", "--work", "20", "--type", "script", "--lane", "fast")
        done = read(os.path.join(self.dir, "agent_completed.txt"))
        self.assertIn("| t |", done)
        self.assertEqual(data_file(self.dir, "agent_completed.txt"), done)
        self.assertEqual(head(self.dir), sha, "HEAD moved")
        self.assertEqual(git(self.dir, "diff", "--cached"), staged, "the index moved")
        self.assertIn("and an unstaged one", read(os.path.join(self.dir, "seed.txt")))
        self.assertNotIn("agent_completed.txt", porcelain(self.dir))
        self.assertEqual(sorted(git(self.dir, "ls-tree", "--name-only", DATA).split()), ["agent_completed.txt"])

    def test_the_local_todo_never_goes_there(self):
        self.commit_all()
        self.af("todo", "add", "t", "small", "the t task", "30")
        self.af("todo", "stage", "t", "brief")
        self.assertEqual(tip(self.dir), "")

    def test_the_log_says_who_did_what(self):
        self.af("todo", "add", "t", "small", "the t task", "30")
        self.af("todo", "done", "t", "--work", "20", "--type", "script", "--lane", "fast")
        log = git(self.dir, "log", "--format=%an %s", DATA)
        self.assertIn("Dana", log)
        self.assertIn("todo done t", log)


class Ex12AFailedPushNeverBlocks(FilesCase):
    def test_todo_done_succeeds_and_the_next_write_pushes_both(self):
        self.commit_all()
        self.make_remote()
        hook = self.refuse_data_pushes()
        self.af("todo", "add", "t", "small", "the t task", "30")
        r = self.af("todo", "done", "t", "--work", "20", "--type", "script", "--lane", "fast")
        said = [l for l in (r.stdout + r.stderr).splitlines() if "not pushed" in l]
        self.assertEqual(len(said), 1, r.stdout + r.stderr)
        self.assertIn("| t |", read(os.path.join(self.dir, "agent_completed.txt")))
        self.assertEqual(tip(self.bare), "")
        os.remove(hook)
        self.af("todo", "add", "t2", "small", "the t2 task", "30")
        self.af("todo", "done", "t2", "--work", "20", "--type", "script", "--lane", "fast")
        self.assertEqual(tip(self.bare), tip(self.dir))
        remote = data_file(self.bare, "agent_completed.txt")
        self.assertIn("| t |", remote)
        self.assertIn("| t2 |", remote)


class Ex5TheCloudPackKeepsTheFilesInTheTree(unittest.TestCase):
    def setUp(self):
        # test-slim-3: the packed project is made once per process and copied for every test
        if "pack" not in _TEMPLATES:
            scratch = type(self)(self._testMethodName)
            scratch.build()
            _TEMPLATES["pack"] = (scratch, {k: v for k, v in vars(scratch).items()
                                            if k in ("src", "target", "env", "out")})
        scratch, attrs = _TEMPLATES["pack"]
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="agent_files_pack_"))
        self.addCleanup(shutil.rmtree, self.base, True)
        shutil.copytree(scratch.base, self.base, symlinks=True, dirs_exist_ok=True)
        for name, value in attrs.items():
            setattr(self, name, _remap(copy.deepcopy(value), scratch.base, self.base))

    def build(self):
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="agent_files_pack_"))
        self.src = os.path.join(self.base, "src")
        os.makedirs(self.src)
        # the same source parts as tests/test_agent_cloud_pack.py (md-slim-principles-2: rules/, GLOSSARY.md, NOTICE.md)
        for part in ("bin", "skills", "agents", "hooks", ".claude-plugin", "PRINCIPLES.md", "rules", "GLOSSARY.md",
                     "NOTICE.md"):
            full = os.path.join(ROOT, part)
            if os.path.isdir(full):
                shutil.copytree(full, os.path.join(self.src, part),
                                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            elif os.path.exists(full):
                shutil.copy2(full, os.path.join(self.src, part))
        self.target = os.path.join(self.base, "target")
        os.makedirs(self.target)
        subprocess.run(["git", "init", "-q", self.target], check=True, capture_output=True)
        git(self.target, "config", "user.name", "t")
        git(self.target, "config", "user.email", "t@t.t")
        write(os.path.join(self.target, "seed.txt"), "x\n")
        git(self.target, "add", "-A")
        git(self.target, "commit", "-q", "-m", "seed")
        env = dict(os.environ)
        for key in ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT", "AGENT_ROLE", "CLAUDE_CODE_REMOTE", "AGENT_RUNTIME",
                    "CLAUDE_CONFIG_DIR"):
            env.pop(key, None)
        env["HOME"] = os.path.join(self.base, "home")
        os.makedirs(env["HOME"])
        env["CLAUDE_CONFIG_DIR"] = os.path.join(self.base, "no-claude-config")
        env["AGENT_FAKE_RAM"] = "10"
        env["AGENT_FAKE_CPU"] = "10"
        self.env = env
        self.out = self.pack()

    def pack(self):
        r = subprocess.run([os.path.join(self.src, "bin", "agent-cloud-pack.sh"), self.target], cwd=self.base,
                           env=self.env, capture_output=True, text=True, input="", timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def test_the_place_alone_keeps_them_in_the_tree(self):
        conf = read(os.path.join(self.target, "agent_repo.conf"))
        self.assertIn("task_place=tree", conf.splitlines())
        self.assertNotIn("task_files", conf)
        r = subprocess.run([os.path.join(self.target, ".claude", "auto-pipeline", "bin", "agent-file.sh"), "files", "show"],
                           cwd=self.target, env=self.env, capture_output=True, text=True, input="", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines()[0], "files: place=tree")
        for name in ("agent_todo.txt", "agent_ideas.txt", "agent_completed.txt", "agent_estimate.txt"):
            self.assertIn("%s: in git" % name, r.stdout)

    def test_the_task_files_are_not_ignored(self):
        for name in ("agent_todo.txt", "agent_ideas.txt", "agent_completed.txt"):
            self.assertFalse(ignored(self.target, name), name)

    def test_the_printed_add_line_works(self):
        line = [l.strip() for l in self.out.splitlines() if l.strip().startswith("git add ")]
        self.assertEqual(len(line), 1, self.out)
        r = subprocess.run(line[0], shell=True, cwd=self.target, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        staged = git(self.target, "diff", "--cached", "--name-only").split()
        for name in ("agent_todo.txt", "agent_ideas.txt", "agent_completed.txt", "agent_repo.conf"):
            self.assertIn(name, staged)

    def test_a_write_in_the_tree_makes_no_data_branch(self):
        r = subprocess.run([os.path.join(self.target, ".claude", "auto-pipeline", "bin", "agent-file.sh"), "idea",
                            "add", "packed"], cwd=self.target, env=self.env, capture_output=True, text=True,
                           input="", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("packed", read(os.path.join(self.target, "agent_ideas.txt")))
        self.assertEqual(tip(self.target), "")

    def test_a_second_pack_changes_nothing(self):
        before = read(os.path.join(self.target, "agent_repo.conf")), read(os.path.join(self.target, ".gitignore"))
        self.pack()
        after = read(os.path.join(self.target, "agent_repo.conf")), read(os.path.join(self.target, ".gitignore"))
        self.assertEqual(before, after)


# ---------------------------------------------------------------- section 3: a name on every record


class TestNamesOnIdeasAndQuestions(FilesCase):
    def test_an_idea_carries_the_name(self):
        self.af("idea", "add", "a named idea")
        self.assertEqual(read(os.path.join(self.dir, "agent_ideas.txt")),
                         "a named idea | %s | by Dana\n" % NOW)

    def test_the_ideas_list_shows_the_name(self):
        self.af("idea", "add", "a named idea")
        out = self.af("idea", "list").stdout
        self.assertIn("[Dana]", out)
        self.assertIn("a named idea", out)

    def test_an_old_idea_shows_no_role_as_a_name(self):
        write(os.path.join(self.dir, "agent_ideas.txt"), "an old idea | 2026-11-01 10:00 | by main\n")
        self.assertNotIn("[main]", self.af("idea", "list").stdout)

    def test_a_name_with_a_space_is_kept_whole(self):
        git(self.dir, "config", "user.name", "Lee Kim")
        self.af("idea", "add", "his idea")
        self.assertTrue(read(os.path.join(self.dir, "agent_ideas.txt")).endswith(" | by Lee Kim\n"))
        self.assertIn("[Lee Kim]", self.af("idea", "list").stdout)

    def test_a_parked_question_carries_the_name(self):
        self.af("park", "add", "which DB for reports?")
        state = read(os.path.join(self.dir, "agent_state.txt"))
        line = [l for l in state.splitlines() if l.startswith("PARKED: which DB")][0]
        self.assertTrue(line.endswith(" | by Dana"), line)

    def test_the_question_list_shows_the_name(self):
        self.af("park", "add", "which DB for reports?")
        self.assertIn("[Dana]", self.af("questions").stdout)
        data = json.loads(self.af("questions", "--json").stdout)
        q = [x for x in data["questions"] if x["title"] == "which DB for reports?"][0]
        self.assertEqual(q.get("by"), "Dana")

    def test_no_git_name_takes_the_login_name(self):
        # TELL c4ec5b42: git has no name -> the login name; no prompt, no refusal
        import getpass
        git(self.dir, "config", "--unset", "user.name")
        env = no_identity(self.repo.base)
        self.af("park", "add", "a question?", env=env)
        line = [l for l in read(os.path.join(self.dir, "agent_state.txt")).splitlines()
                if l.startswith("PARKED: a question?")][0]
        self.assertTrue(line.endswith(" | by %s" % getpass.getuser()), line)
        self.af("idea", "add", "an idea", env=env)
        self.assertTrue(read(os.path.join(self.dir, "agent_ideas.txt")).endswith(" | by %s\n" % getpass.getuser()))

    def test_a_cleaned_name_is_the_same_person(self):
        # an old stored 'dana' matches 'Dana' (TELL c4ec5b42); shown raw as stored
        write(os.path.join(self.dir, "agent_ideas.txt"), "x | 2026-11-26 09:00 | by Lee Kim\n")
        self.assertIn("[Lee Kim]", self.af("idea", "list").stdout)


class Ex11TheBoardShowsTheOwner(FilesCase):
    def test_the_board_shows_the_owner_beside_the_task(self):
        write(os.path.join(self.dir, "agent_todo.txt"), todo_line("t", owner="Dana") + "\n")
        out = self.af("board", "--full").stdout     # board-simple: the owner suffix is in --full only
        row = [l for l in out.splitlines() if l.startswith("|") and " t " in l + " "]
        self.assertTrue(row, out)
        self.assertIn("[Dana]", row[0])

    def test_an_unnamed_task_shows_no_bracket(self):
        write(os.path.join(self.dir, "agent_todo.txt"), todo_line("t") + "\n")
        self.assertNotIn("[main]", self.af("board", "--full").stdout)


class Ex10ALocalTodoNeverAsksWhoYouAre(FilesCase):
    def test_no_command_asks(self):
        self.commit_all()
        git(self.dir, "config", "--unset", "user.name")
        git(self.dir, "config", "--unset", "user.email")
        env = no_identity(self.repo.base)
        outs = []
        for args in (("idea", "add", "x"), ("todo", "add", "t", "small", "the t task", "30"),
                     ("todo", "stage", "t", "brief"), ("park", "add", "q?"),
                     ("todo", "done", "t", "--work", "5", "--type", "script", "--lane", "fast")):
            r = self.af(*args, env=env)
            outs.append(r.stdout + r.stderr)
        text = "\n".join(outs).lower()
        for word in ("user.name", "who you are", "identity", "user.email"):
            self.assertNotIn(word, text)
        self.assertIn("| t |", data_file(self.dir, "agent_completed.txt") or "", "the record never reached ap-data")


# ---------------------------------------------------------------- section 4: two clones of one bare repo


class PairCase(FilesCase):
    """Dana's clone (self.dir) and Lee Kim's clone (self.b) of one bare repo."""

    def build(self):
        super().build()
        git(self.dir, "config", "user.email", "dana@example.invalid")
        self.commit_all()
        self.make_remote()
        self.af("todo", "add", "first", "small", "the first task", "30")
        self.af("todo", "done", "first", "--work", "5", "--type", "script", "--lane", "fast")
        self.b = os.path.join(self.repo.base, "leekim")
        subprocess.run(["git", "clone", "-q", self.bare, self.b], check=True, capture_output=True)
        git(self.b, "config", "user.name", "Lee Kim")
        git(self.b, "config", "user.email", "leekim@example.invalid")
        self.af("files", "move", cwd=self.b)

    def sync(self, path):
        return self.af("files", "sync", cwd=path)


class TestTheSharedSetup(PairCase):
    def test_his_clone_has_the_history_and_tracks_no_agent_file(self):
        self.assertIn("| first |", read(os.path.join(self.b, "agent_completed.txt")))
        self.assertEqual(tip(self.b), tip(self.dir))
        for name in AGENT_FILES:
            self.assertFalse(tracked(self.b, name), name)
        self.assertEqual(porcelain(self.b).strip(), "", porcelain(self.b))

class Ex9TwoPeopleFinishAtOnce(PairCase):
    def test_both_records_stay(self):
        self.af("todo", "add", "a", "small", "the a task", "30")
        self.af("todo", "add", "b", "small", "the b task", "30", cwd=self.b)
        self.af("todo", "done", "a", "--work", "10", "--type", "script", "--lane", "fast")
        self.af("todo", "done", "b", "--work", "10", "--type", "script", "--lane", "fast", cwd=self.b)
        for path in (self.dir, self.b):
            self.sync(path)
        for path in (self.dir, self.b):
            with self.subTest(clone=path):
                done = read(os.path.join(path, "agent_completed.txt"))
                self.assertIn("| a |", done)
                self.assertIn("| b |", done)
                self.assertEqual(porcelain(path).strip(), "", porcelain(path))
        self.assertEqual(tip(self.dir), tip(self.b))
        self.assertEqual(tip(self.bare), tip(self.dir))


class TestATeammateOnAnOlderPlugin(PairCase):
    """His older version still shares the todo on ap-data: this version never puts an older copy over his."""

    def put_todo(self, path, text):
        """What the older version does in the clone PATH: one commit on ap-data with this todo, pushed."""
        tmp = os.path.join(self.repo.base, "blob")
        write(tmp, text)
        blob = git(path, "hash-object", "-w", tmp).strip()
        rows = [l for l in git(path, "ls-tree", "refs/heads/" + DATA).splitlines() if not l.endswith("\tagent_todo.txt")]
        tree = subprocess.run(["git", "-C", path, "mktree"], input="\n".join(rows + ["100644 blob %s\tagent_todo.txt" % blob]) + "\n",
                              capture_output=True, text=True, check=True).stdout.strip()
        sha = git(path, "commit-tree", tree, "-p", tip(path), "-m", "his todo").strip()
        git(path, "update-ref", "refs/heads/" + DATA, sha)
        git(path, "push", "-q", "origin", "refs/heads/" + DATA)

    def test_his_newer_todo_stays_on_the_branch(self):
        self.put_todo(self.b, todo_line("his-first", owner="Lee Kim") + "\n")
        self.sync(self.dir)                                          # our tip now holds his first copy
        self.put_todo(self.b, todo_line("his-second", owner="Lee Kim") + "\n")
        self.af("todo", "add", "mine", "small", "my task", "30")
        self.af("todo", "done", "mine", "--work", "5", "--type", "script", "--lane", "fast")     # both sides moved
        self.sync(self.dir)
        self.assertEqual(tip(self.dir), tip(self.dir, "origin/" + DATA) or tip(self.dir))
        self.assertIn("his-second", data_file(self.dir, "agent_todo.txt") or "")
        self.assertIn("| mine |", data_file(self.dir, "agent_completed.txt") or "")


if __name__ == "__main__":
    unittest.main()
