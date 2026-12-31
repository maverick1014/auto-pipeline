"""Helpers to run this plugin's shell scripts against a throwaway project.

Two roots, always separate in a test, because that is how the plugin is used:

    PLUGIN root   the folder above bin/. Holds PRINCIPLES.md, bin/, the quiz,
                  agent_conf.py. Read only.
    PROJECT root  the repo being worked on. Holds the four agent_*.txt,
                  .secrets/ and the lock. No settings file (settings-configure:
                  the settings live in Configure, i.e. the Claude config dir's
                  settings.json pluginConfigs; set_conf writes there).

`ScriptRepo.plugin` is the first, `ScriptRepo.dir` the second. A script is
always started by its absolute path inside the plugin, with the working
directory somewhere in the project, so every test proves the two-root rule.

No test ever calls the real orca. A stub named `orca` is put first on PATH and
prints canned JSON. Every call it receives is logged, one tab-separated line
per call, so a test can assert on the exact arguments.

Stub environment (set by run()):
    ORCA_STUB_LOG    file the stub appends its calls to
    ORCA_STUB_PS     file holding the JSON that `orca worktree ps --json` prints
    ORCA_STUB_SLEEP  seconds the stub waits before printing (slow-call tests)

Runtime detection reads the real machine: whether `orca` is on PATH, whether
CLAUDE_CODE_REMOTE is set, and whether a Claude in Chrome native host file sits
under $HOME. A test must be able to say no to each of those on a laptop that
says yes, so:

    no_orca()        deletes the stub AND drops every PATH directory that holds
                     a real `orca`, so the detection cannot fall through to the
                     machine's own install
    hide_tool(name)  the same for any other executable (chromium, npx, ...)
    stub_tool(...)   drop a throwaway executable into the stub directory
    fake_home()      an empty $HOME, so no native host file is found by accident
    install_native_host(...)  put one there on purpose
"""

import atexit
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin")
if BIN not in sys.path:
    sys.path.insert(0, BIN)

TESTS = os.path.dirname(os.path.abspath(__file__))
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)
from fasttools import direct_tools  # noqa: E402
import scriptequiv  # noqa: E402  (script-speed: old and new script on the same state, off unless AGENT_EQUIV_OLD)

direct_tools()   # test-slim-3: git and python3 without the macOS xcrun shim (tests/fasttools.py)

# Copied into the temp plugin's bin/ when they exist. A script still being
# written by another worker is simply skipped, so unrelated tests keep running.
COPY_BIN = [
    "agent-start.sh",
    "agent-file.sh",
    "agent-settings.sh",
    "agent-resume.sh",
    "agent-resources.sh",
    "agent-init.sh",
    "agent-roots.sh",
    "agent-panemode.sh",
    "agent-session-end.sh",  # session-cleanup: the SessionEnd hook
    "agent-runtime.sh",
    "agent_conf.py",
    "agent_update.py",
    "agent-city.sh",
    "agent-city-shim",
    "agent-city-hook.sh",
    "agent_city.py",
    "agent-city.html",
    "agent-close-case.sh",
    "agent-context.sh", "agent_context.py", "agent-reload.sh",   # context-auto-clear: the Stop hook, its decision, the self-typing waiter
    "agent-idle-close.sh", "agent-manager-open.sh", "agent_manager_open.py",   # manager-on-demand: the idle close and the reopen
    "agent_board.py",
    "agent_questions.py",
    "agent_decide.py", "agent-decide-hook.sh",   # decide-list: ask, decide, answer, drop and the Stop hook check
    "agent_disk_clean.py",   # disk-clean-weekly: the ceo board shows its last log line
    "agent_ceo.py",          # ceo-board: the CEO view over many repos, read only
    "agent-questions-page.html",
    "agent-name.sh",
    "agent_estimate.py", "agent_estimate_train.py",   # estimate-runner-cheap: the daily training
    "agent_forecast.py",     # estimate-improve: the end time (Monte Carlo), board, eta and backtest share it
    "agent_time_split.py",   # time-split: the wait and bounce split of agent-file.sh time
    "agent-cleanup.sh",
    "agent_cleanup.py",
    "agent_cleanfiles.py",   # clean-up: --files, rubbish docs and outdated agent_* lines
    "agent-watch.sh",
    "agent_watch.py",        # one-watcher: the --all engine and tell (requirements/one-watcher.md)
    "agent_watchfile.py",    # one-watcher: the status file and the targets, read only (board, start, resume)
    "agent-statusline.sh",
    "agent-housekeep.sh",
    "agent_housekeep.py",
    "agent-version.sh",      # stale-plugin-guard: running vs installed version, the hook
    "agent-reload.sh",       # auto-reload-plugins: the session types /reload-plugins into its own pane
    "agent-level.sh",        # test-levels: the risk level a diff needs
    "agent_level.py",
    "agent_privacy_scan.py", # public-repo-privacy-scan: agent_level imports it
    "agent_health.py",       # agent_housekeep and agent_nightly import it
    "agent_blocks.py",       # check-blocks: the one table of blocks and triggers
    "agent_checks.py",       # check-blocks: gate and next (agent-file.sh)
    "agent_repo_init.py",    # check-blocks: init writes agent_repo.conf v1 (agent-init.sh)
    "agent_memory_dir.py",  # memory-symlink-dir: init writes autoMemoryDirectory into the repo's settings.local.json
    "agent_user_settings.py",  # init-user-settings: init merges the user-level permission settings (agent-init.sh, agent-settings.sh)
    "agent-keyword.sh",     # approval-design C: the approval pointer reads the role (main manager only)
    "agent-board-warn.sh",   # check-blocks: board warnings into the main manager's context (hook)
    "agent-nightly.sh",      # check-blocks section 15: the nightly run, selection misses, release-ok
    "agent_nightly.py",
    "agent_release_bar.py",  # release-changed-tests-bar: release_ok without a full run (agent_nightly imports it)
    "agent-test-run.sh",    # check-blocks section 15: light or heavy by measured weight
    "agent-room.sh",         # check-blocks section 24: the memory gate and the reservation list
    "agent-allocate.sh", "agent_allocate.py",   # machine-pool: the queue waiter
    "agent_remote.py",       # remote-ssh-transport: Orca or ssh to an Extra machine (agent_nightly and agent_allocate import it)
    "agent-child-repo.sh", "agent_child.py",    # child-repo: the parent-child facts, assign and remove
    "agent-promote.sh", "agent_promote.py",      # check-blocks section 28: production only on the owner's yes, from green
    "agent_state.py",        # state-trim: state add / state trim
    "agent_followup.py",     # follow-up-todo: FOLLOW-UP lines of requirements/*.md (todo done, todo followups)
    "agent-autoclear.sh",    # state-trim: the auto /clear waiter
    "agent-resume-check.sh", "agent_resume.py",   # resume-reliable: did the session go on after a clear or compaction
    "agent-guard.sh",        # board-trust: the launch hook (bash prefilter)
    "agent_guard.py",        # board-trust: its logic
    "agent_secret_guard.py", "agent-secret.sh",   # secret-print-guard: the Bash check and the env-copy helper
    "agent-owner-order.sh",  # owner-relay: verify / line of a relayed owner order
    "agent-ceo.sh", "agent_ceo_registry.py",  # relay-verify C1: the optional CEO registry
    "agent_ceo_cloud.py",    # cloud-ceo: the CEO role in a cloud session
    "agent_owner_order.py",  # owner-relay: its logic (requirements/owner-relay.md)
    "agent_retention.py",  # transcript-retention: the cleanupPeriodDays reader (the refusal line of a verify)
    "agent_model.py",        # model-floor: the header check, the hook, the MODEL OK record
    "agent_share.py",        # agent-files: where the task files live, the history commits on ap-data
]

# Copied into the temp plugin's root.
COPY_PLUGIN = [
    "PRINCIPLES.md",
    "GLOSSARY.md",     # md-slim-principles: beside the core
    "NOTICE.md",
    "rules",           # md-slim-principles: the 22 rule files (a folder: copied whole)
    "skills/spec-page/parts",          # question-page-reskin: the question page is built from the spec-page parts
    "skills/spec-page/brand-css.sh",    # ... and the brand colour rule (the folder first, then the file)
]

# Per-project files. No agent.conf: a test starts from the Configure defaults.
PROJECT_TXT = [
    "agent_todo.txt",
    "agent_completed.txt",
    "agent_ideas.txt",
    "agent_worktree.txt",
]

# The log sits at <base>/claude_calls.log, found from the stub's own place
# (<base>/project/stubbin/claude), so a copied project needs no rewrite.
CLAUDE_STUB = r"""#!%(py)s
import json, os, sys
base = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
with open(os.path.join(base, "claude_calls.log"), "a") as fh:
    fh.write(json.dumps({"args": sys.argv[1:], "cwd": os.getcwd()}) + "\n")
# `plugin update <id> --scope S` moves that scope's entry to the newest version any entry runs or the cache holds (what the
# real one does from the marketplace clone); a test that needs "exit 0, nothing moved" writes the file <base>/claude_noop
cfg = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.environ.get("HOME", ""), ".claude")
ipath = os.path.join(cfg, "plugins", "installed_plugins.json")
if sys.argv[1:3] == ["plugin", "update"] and "--scope" in sys.argv and os.path.isfile(ipath) \
        and not os.path.exists(os.path.join(base, "claude_noop")):
    def vkey(v):
        return tuple(int(x) for x in v.split("."))
    try:
        inst = json.load(open(ipath))
        entries = inst["plugins"]["auto-pipeline@auto-pipeline"]
        seen = [e["version"] for e in entries if e.get("version")]
        cache = os.path.join(cfg, "plugins", "cache", "auto-pipeline", "auto-pipeline")
        if os.path.isdir(cache):
            seen += [n for n in os.listdir(cache) if os.path.isfile(os.path.join(cache, n, ".claude-plugin", "plugin.json"))]
        have = max(seen, key=vkey)
        scope = sys.argv[sys.argv.index("--scope") + 1]
        for e in entries:
            same = e.get("scope") == scope and (scope == "user" or os.path.realpath(e.get("projectPath", "")) == os.path.realpath(os.getcwd()))
            if same and vkey(e["version"]) < vkey(have):
                e["version"] = have
        json.dump(inst, open(ipath, "w"))
    except Exception:
        pass
"""

ORCA_STUB = r"""#!/usr/bin/env bash
# Test stub for orca. Never talks to the real app.
{ printf 'CALL'; for a in "$@"; do printf '\t%s' "$a"; done; printf '\n'; } >> "$ORCA_STUB_LOG"
[ -n "${ORCA_STUB_SLEEP:-}" ] && sleep "$ORCA_STUB_SLEEP"
# --environment <name>: answers come from $ORCA_STUB_DIR/env/<name>/ instead.
# A "down" file there: the paired machine is unreachable (exit 1).
# A "hang" file there: it never answers (sleeps 60 s).
env=""; prev=""
for a in "$@"; do [ "$prev" = "--environment" ] && env=$a; prev=$a; done
dir="${ORCA_STUB_DIR:-/nonexistent}"
if [ -n "$env" ]; then
  dir="$dir/env/$env"
  [ -e "$dir/hang" ] && sleep 60
  [ -e "$dir/down" ] && { echo "orca: environment $env is not reachable" >&2; exit 1; }
fi
answer() { if [ -f "$dir/$1" ]; then cat "$dir/$1"; else printf '{"ok":true,"result":{}}\n'; fi; }
case "${1:-} ${2:-}" in
  "worktree ps")
    if [ -n "$env" ]; then answer ps.json; else cat "$ORCA_STUB_PS"; fi;;
  "worktree list") answer list.json;;
  "repo list") answer repos.json;;
  "environment list") answer envs.json;;
  "terminal list") answer terminals.json;;
  "terminal create") answer create.json;;
  "worktree rm")
    # Same as Orca on a git worktree: git worktree remove, no --force unless
    # asked, so a dirty one is refused. Only ever a test fixture's worktree.
    p=""; force=""; prev=""
    for a in "$@"; do
      [ "$prev" = "--worktree" ] && p=${a#path:}
      [ "$a" = "--force" ] && force="--force"
      prev=$a
    done
    b=""; gd=""
    if [ -n "$p" ] && [ -z "$env" ]; then
      b=$(git -C "$p" symbolic-ref --short HEAD 2>/dev/null)
      gd=$(git -C "$p" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)
    fi
    if [ -n "$p" ] && [ -z "$env" ] && git -C "$p" worktree remove $force "$p" >/dev/null 2>&1; then
      # and, like Orca, its local branch when git calls it merged
      [ -n "$b" ] && [ -n "$gd" ] && git --git-dir="$gd" branch -d "$b" >/dev/null 2>&1
      printf '{"ok":true,"result":{}}\n'
    elif [ -n "$env" ]; then
      printf '{"ok":true,"result":{}}\n'
    else
      printf '{"ok":false,"error":{"code":"worktree_remove_failed"}}\n'; exit 1
    fi;;
  *) printf '{"ok":true,"result":{}}\n';;
esac
"""


# The first records of a real Claude Code transcript: metadata WITHOUT a timestamp (keys only, no content).
# A reader that assumes record 1 has a timestamp works on a hand-made fixture and never fires in real use
# (dogfood 2026-12-17, manager-on-demand). Every test transcript starts with this head.
def real_head(sid="s1"):
    return [
        {"type": "custom-title", "customTitle": "t", "sessionId": sid},
        {"type": "agent-name", "agentName": "n", "sessionId": sid},
        {"type": "mode", "mode": "auto", "sessionId": sid},
        {"type": "session-owner", "accountUuid": "a", "organizationUuid": "o", "sessionId": sid},
        {"type": "file-history-snapshot", "messageId": "m", "snapshot": {"messageId": "m", "timestamp": "2026-12-17T10:00:00.000Z", "trackedFileBackups": {}}, "isSnapshotUpdate": False},
    ]


REAL_HEAD = real_head()


def real_transcript(path, records, head=True, sid="s1", mode="w", raw_tail=None, ensure_ascii=True):
    """Write a real-shaped transcript .jsonl at path: REAL_HEAD (head=True), then the records, then raw_tail text.
    mode "a" appends (no head is written then). Makes the folder. Returns path."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, mode, encoding="utf-8") as fh:
        if head and mode == "w":
            for r in real_head(sid):
                fh.write(json.dumps(r) + "\n")
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=ensure_ascii) + "\n")
        if raw_tail is not None:
            fh.write(raw_tail)
    return path


def ps_json(worktrees):
    """Build the JSON `orca worktree ps --json` prints.

    Each item: {"path": str, "agents": [state, ...], "activity_min": int,
                "is_main": bool}

    lastActivityAt is the third signal: it moves only when the agent really
    does something. lastOutputAt is always fresh here on purpose, because a
    Claude Code pane redraws its screen every few seconds even when nobody is
    working. Real Orca behaves the same way, so a monitor that reads
    lastOutputAt never sees a quiet pane.
    """
    now_ms = int(time.time() * 1000)
    rows = []
    for item in worktrees:
        states = item.get("agents", [])
        rows.append(
            {
                "path": item["path"],
                "isMainWorktree": bool(item.get("is_main", False)),
                "displayName": item.get("module", os.path.basename(item["path"])),
                "lastActivityAt": now_ms - int(item.get("activity_min", 0)) * 60000,
                "lastOutputAt": now_ms,
                "liveTerminalCount": item.get("terminals", len(states)),
                "status": states[0] if states else "none",
                "agents": [
                    {"paneKey": "pane-%d" % i, "state": s, "agentType": "claude"}
                    for i, s in enumerate(states)
                ],
            }
        )
    return {"ok": True, "result": {"worktrees": rows}}


def children_of(pid):
    """The pids whose parent is `pid` (pgrep -P). Empty when none or gone."""
    out = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True,
                         text=True).stdout
    return [int(x) for x in out.split()]


def args_of(pid):
    """The command line of `pid` (ps -o args=), or "" when it is gone."""
    return subprocess.run(["ps", "-o", "args=", "-p", str(pid)],
                          capture_output=True, text=True).stdout.strip()


# test-slim: a seeded project costs five git starts (~0.1 s a test). Each test
# process builds one seeded template and every ScriptRepo() copies it (~0.03 s):
# same files, same stubs, its own folder. The template is rebuilt when older
# than TEMPLATE_MAX_AGE seconds, so a project's seed commit is never more than
# a minute old. AGENT_TEST_NO_TEMPLATE=1 builds every repo the slow way.
TEMPLATE_MAX_AGE = 60
_TEMPLATE = {"repo": None, "made": 0.0}


def _seeded_template():
    if _TEMPLATE["repo"] is None or time.time() - _TEMPLATE["made"] > TEMPLATE_MAX_AGE:
        if _TEMPLATE["repo"] is not None:
            _TEMPLATE["repo"].cleanup()
        _TEMPLATE["repo"] = ScriptRepo(template=False)
        _TEMPLATE["made"] = time.time()
    return _TEMPLATE["repo"]


def _drop_template():
    if _TEMPLATE["repo"] is not None:
        _TEMPLATE["repo"].cleanup()


atexit.register(_drop_template)


# script-speed: AGENT_CALL_TIMES=<file> appends one line per ScriptRepo.run call, "<script>\t<verb>\t<seconds>"
# (verb: the first argument, with the second for agent-file.sh todo), the seconds a call of the
# requirement's table. Off (unset) costs nothing.
CALL_TIMES = os.environ.get("AGENT_CALL_TIMES", "")


def _log_call_time(script, args, seconds):
    verb = args[0] if args else "-"
    if script == "agent-file.sh" and verb == "todo" and len(args) > 1:
        verb = "todo " + args[1]
    with open(CALL_TIMES, "a") as fh:
        fh.write("%s\t%s\t%.4f\n" % (os.path.basename(script), verb, seconds))


class ScriptRepo:
    """A throwaway plugin copy plus a throwaway project git repo."""

    def __init__(self, init_project=True, template=True):
        self.base = os.path.realpath(tempfile.mkdtemp(prefix="auto_pipeline_"))
        self.plugin = os.path.join(self.base, "plugin")
        self.plugin_bin = os.path.join(self.plugin, "bin")
        self.dir = os.path.join(self.base, "project")
        self.cwd = self.dir

        self.bin = os.path.join(self.dir, "stubbin")
        self.orca_log = os.path.join(self.base, "orca_calls.log")
        self.orca_ps = os.path.join(self.base, "orca_ps.json")
        self.orca_dir = os.path.join(self.base, "orca_stub")
        self.hidden = []
        self.home = None
        # the user-wide file a run sees (AUTO_PIPELINE_USER_CONF); absent
        # until a test writes it
        self.user_conf = os.path.join(self.base, "user", "auto-pipeline.conf")
        self.claude_log = os.path.join(self.base, "claude_calls.log")

        if init_project and template and not os.environ.get("AGENT_TEST_NO_TEMPLATE"):
            shutil.copytree(_seeded_template().base, self.base, symlinks=True,
                            dirs_exist_ok=True)
            return

        os.makedirs(self.orca_dir)
        os.makedirs(self.plugin_bin)
        os.makedirs(self.dir)
        os.mkdir(self.bin)

        stub = os.path.join(self.bin, "orca")
        with open(stub, "w") as fh:
            fh.write(ORCA_STUB)
        os.chmod(stub, 0o755)
        self._write_claude_stub()

        for name in COPY_BIN:
            src = os.path.join(BIN, name)
            if os.path.exists(src):
                shutil.copy2(src, os.path.join(self.plugin_bin, name))
        for name in COPY_PLUGIN:
            src = os.path.join(ROOT, name)
            if os.path.isdir(src):
                shutil.copytree(src, os.path.join(self.plugin, name))
            elif os.path.exists(src):
                shutil.copy2(src, os.path.join(self.plugin, name))

        if init_project:
            self.seed_project()

    def _write_claude_stub(self):
        # settings-configure: the migration and the plugin-scope sync call
        # `claude plugin configure|update`; a test never runs the real one.
        # Every call is logged to claude_calls.log (one JSON line: args, cwd).
        stub = os.path.join(self.bin, "claude")
        with open(stub, "w") as fh:
            fh.write(CLAUDE_STUB % {"py": sys.executable})
        os.chmod(stub, 0o755)

    # ---- fixture building ----

    def seed_project(self):
        """Give the project the per-project files a running pipeline has."""
        for name in PROJECT_TXT:
            open(os.path.join(self.dir, name), "w").close()
        open(self.orca_log, "w").close()
        self.set_panes([])
        self.git_init(self.dir)

    def git_init(self, path, commit_min_ago=0):
        subprocess.run(["git", "init", "-q", path], check=True,
                       capture_output=True)
        for key, value in (("user.email", "t@t.t"), ("user.name", "t")):
            subprocess.run(["git", "-C", path, "config", key, value], check=True,
                           capture_output=True)
        self.commit(path, commit_min_ago)

    def commit(self, path, minutes_ago=0):
        """Add one commit dated `minutes_ago` minutes in the past."""
        with open(os.path.join(path, "seed.txt"), "a") as fh:
            fh.write("x\n")
        when = time.strftime("%Y-%m-%dT%H:%M:%S",
                             time.localtime(time.time() - minutes_ago * 60))
        env = dict(os.environ, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
        subprocess.run(["git", "-C", path, "add", "-A"], check=True,
                       capture_output=True)
        subprocess.run(["git", "-C", path, "commit", "-q", "-m", "seed"],
                       check=True, capture_output=True, env=env)

    def make_worktree(self, module, commit_min_ago=0, as_repo=True):
        """Create a directory that stands in for a live worktree."""
        path = os.path.join(self.base, "wt_" + module)
        os.mkdir(path)
        if as_repo:
            self.git_init(path, commit_min_ago)
        return path

    def make_project(self, name="other"):
        """A second, empty project directory. Not a git repo yet."""
        path = os.path.join(self.base, name)
        os.mkdir(path)
        return path

    def set_worktree_lines(self, lines):
        """lines: list of (path, module, status)."""
        text = "".join(
            "%s | %s | %s | since 2026-09-21 10:00\n" % row for row in lines
        )
        with open(os.path.join(self.dir, "agent_worktree.txt"), "w") as fh:
            fh.write(text)

    def set_panes(self, worktrees):
        with open(self.orca_ps, "w") as fh:
            json.dump(ps_json(worktrees), fh)

    def set_orca_answer(self, name, data, env=None):
        """What the stub prints for one verb: list.json (worktree list),
        envs.json (environment list), terminals.json (terminal list), ps.json
        (worktree ps, with env only). env: the paired machine it answers for."""
        folder = self.orca_dir if env is None else os.path.join(
            self.orca_dir, "env", env)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, name), "w") as fh:
            json.dump(data, fh)

    def set_orca_env_state(self, env, state):
        """state: "down" (unreachable) or "hang" (never answers)."""
        folder = os.path.join(self.orca_dir, "env", env)
        os.makedirs(folder, exist_ok=True)
        open(os.path.join(folder, state), "w").close()

    # settings-configure: old agent.conf key -> Configure key (and value)
    CONF_KEY = {"fast_lane_deputy": "helper_model", "merge_deputy": "helper_model",
                "worker": "helper_model"}
    # owner 1A 2026-11-25: core paths are repo facts, in <project>/agent_repo.conf
    REPO_KEYS = ("level3_paths", "level4_paths", "core_paths")   # check-blocks: core_paths too
    BOOL_KEYS = ("auto_update", "auto_resume")
    NUMBER_KEYS = ("max_usage_percent", "watch_quiet_min",
                   "housekeep_interval_min", "city_port", "city_idle_min")

    def claude_dir(self):
        """The Claude config dir a run sees: <fake home>/.claude, else the
        throwaway no-claude-config dir."""
        if self.home is not None:
            return os.path.join(self.home, ".claude")
        return os.path.join(self.base, "no-claude-config")

    def _settings(self, change):
        folder = self.claude_dir()
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "settings.json")
        try:
            with open(path) as fh:
                data = json.load(fh)
        except Exception:
            data = {}
        options = data.setdefault("pluginConfigs", {}).setdefault(
            "auto-pipeline@auto-pipeline", {}).setdefault("options", {})
        change(options)
        with open(path, "w") as fh:
            json.dump(data, fh, indent=2)
        return path

    def set_conf(self, key, value, path=None):
        """Set one setting the way Configure stores it (settings.json
        pluginConfigs["auto-pipeline@auto-pipeline"].options). An old
        agent.conf key is mapped to its Configure key; a key that is a fixed
        constant now fails the test (rewrite it to the constant)."""
        import agent_conf  # noqa: E402  (bin/ is on sys.path for the tests)
        if path is not None:
            raise AssertionError("set_conf(path=...): there is no agent.conf any more")
        if key in self.REPO_KEYS:
            return self.set_repo_conf(key, value)
        new = self.CONF_KEY.get(key, key)
        if key in agent_conf.CONSTANTS:
            raise AssertionError("%s is a fixed constant now (%r)" % (key, agent_conf.CONSTANTS[key]))
        if new not in [s["key"] for s in agent_conf.SETTINGS]:
            raise AssertionError("%s is not a setting" % key)
        if new in self.BOOL_KEYS and isinstance(value, str):
            value = value in ("on", "yes", "true")
        elif new in self.NUMBER_KEYS and isinstance(value, str) and value.strip().lstrip("-").isdigit():
            value = int(value)
        return self._settings(lambda options: options.__setitem__(new, value))

    def set_repo_conf(self, key, value):
        """Set level3_paths / level4_paths in the project's committed agent_repo.conf."""
        full = os.path.join(self.dir, "agent_repo.conf")
        rows = []
        if os.path.exists(full):
            with open(full) as fh:
                rows = [l for l in fh.read().splitlines() if l.split("=", 1)[0].strip() != key]
        rows.append("%s=%s" % (key, value))
        with open(full, "w") as fh:
            fh.write("\n".join(rows) + "\n")
        return full

    def set_old_conf(self, text, name="agent.conf"):
        """Write an old-style agent.conf into the project (the migration reads it)."""
        full = os.path.join(self.dir, name)
        with open(full, "w") as fh:
            fh.write(text)
        return full

    def claude_calls(self):
        """The `claude` stub calls of this test, oldest first."""
        if not os.path.exists(self.claude_log):
            return []
        with open(self.claude_log) as fh:
            return [json.loads(line) for line in fh if line.strip()]

    # ---- what the machine looks like from inside a test ----

    def _path(self):
        """PATH for a test run: the stub directory first, hidden tools removed.

        A laptop with a real /usr/local/bin/orca must not leak into a test that
        is proving what happens with no orca at all, so every directory holding
        a hidden executable is dropped from PATH, not just the stub.
        """
        parts = [self.bin] + os.environ.get("PATH", "").split(os.pathsep)
        keep = []
        for folder in parts:
            if not folder or folder in keep:
                continue
            if any(self._has_exe(folder, name) for name in self.hidden):
                continue
            keep.append(folder)
        return os.pathsep.join(keep)

    @staticmethod
    def _has_exe(folder, name):
        full = os.path.join(folder, name)
        return os.path.isfile(full) and os.access(full, os.X_OK)

    def hide_tool(self, name):
        """Make `command -v <name>` find nothing, stub or real."""
        stub = os.path.join(self.bin, name)
        if os.path.exists(stub):
            os.remove(stub)
        if name not in self.hidden:
            self.hidden.append(name)

    def no_orca(self):
        """A machine with no Orca at all."""
        self.hide_tool("orca")

    def stub_tool(self, name, body="#!/usr/bin/env bash\nexit 0\n"):
        """Put a throwaway executable on PATH, ahead of anything real."""
        if name in self.hidden:
            self.hidden.remove(name)
        full = os.path.join(self.bin, name)
        with open(full, "w") as fh:
            fh.write(body)
        os.chmod(full, 0o755)
        return full

    def fake_home(self):
        """An empty $HOME, so no native host file is found by accident."""
        if self.home is None:
            self.home = os.path.join(self.base, "home")
            os.makedirs(self.home, exist_ok=True)
        return self.home

    # Where Claude in Chrome puts its native messaging host, per browser.
    NATIVE_HOST = "com.anthropic.claude_code_browser_extension.json"
    NATIVE_HOST_DIRS = {
        "chrome": "Library/Application Support/Google/Chrome/NativeMessagingHosts",
        "edge": "Library/Application Support/Microsoft Edge/NativeMessagingHosts",
        "chrome-linux": ".config/google-chrome/NativeMessagingHosts",
        "edge-linux": ".config/microsoft-edge/NativeMessagingHosts",
    }

    def install_native_host(self, browser="chrome"):
        """Say yes to Claude in Chrome for one browser."""
        home = self.fake_home()
        folder = os.path.join(home, self.NATIVE_HOST_DIRS[browser])
        os.makedirs(folder, exist_ok=True)
        full = os.path.join(folder, self.NATIVE_HOST)
        with open(full, "w") as fh:
            fh.write('{"name": "%s"}\n' % self.NATIVE_HOST[:-5])
        return full

    def enable_plugin(self, local=False, name="auto-pipeline@auto-pipeline"):
        """Write the project-scope settings file that turns this plugin on."""
        folder = os.path.join(self.dir, ".claude")
        os.makedirs(folder, exist_ok=True)
        full = os.path.join(
            folder, "settings.local.json" if local else "settings.json")
        with open(full, "w") as fh:
            json.dump({"enabledPlugins": {name: True}}, fh)
        return full

    def set_user_conf(self, text):
        """Write the user-wide file (personal-mode) this run sees."""
        os.makedirs(os.path.dirname(self.user_conf), exist_ok=True)
        with open(self.user_conf, "w") as fh:
            fh.write(text)
        return self.user_conf

    def unset_conf(self, key, path=None):
        """Drop a setting from Configure (it falls back to its default)."""
        new = self.CONF_KEY.get(key, key)
        return self._settings(lambda options: options.pop(new, None))

    def write_bin_script(self, name, body):
        """Drop a throwaway script next to the plugin's own scripts."""
        full = os.path.join(self.plugin_bin, name)
        with open(full, "w") as fh:
            fh.write(body)
        os.chmod(full, 0o755)
        return full

    def path(self, *parts):
        """A path inside the PROJECT."""
        return os.path.join(self.dir, *parts)

    def plugin_path(self, *parts):
        """A path inside the PLUGIN."""
        return os.path.join(self.plugin, *parts)

    def detach_scripts_to_worktree(self):
        """Run from a git worktree of the project instead of its main repo.

        The scripts are never in the project at all, so the only thing left to
        prove is that a script started from a worktree still writes the shared
        files into the project's main repo.
        """
        subprocess.run(["git", "-C", self.dir, "add", "-A"], check=True,
                       capture_output=True)
        dirty = subprocess.run(["git", "-C", self.dir, "status", "--porcelain"],
                               check=True, capture_output=True, text=True).stdout
        if dirty.strip():
            subprocess.run(["git", "-C", self.dir, "commit", "-q", "-m", "seed2"],
                           check=True, capture_output=True)
        worktree = self.dir + "_wt"
        subprocess.run(["git", "-C", self.dir, "worktree", "add", "-q",
                        "-b", "feature", worktree], check=True, capture_output=True)
        self.cwd = os.path.realpath(worktree)
        return self.cwd

    def stub_orca_down(self):
        """Make the stub fail the way orca does when the app is not running."""
        with open(os.path.join(self.bin, "orca"), "w") as fh:
            fh.write("#!/usr/bin/env bash\n"
                     "{ printf 'CALL'; for a in \"$@\"; do printf '\\t%s' \"$a\"; done; "
                     "printf '\\n'; } >> \"$ORCA_STUB_LOG\"\n"
                     "echo 'orca: daemon not running' >&2\n"
                     "exit 1\n")
        os.chmod(os.path.join(self.bin, "orca"), 0o755)

    def stub_orca_empty(self):
        """orca answers, successfully, with nothing at all.

        A real failure mode, and the same shape a sweep sees the moment the
        runtime stops being orca: the call succeeds and the output is empty.
        """
        with open(os.path.join(self.bin, "orca"), "w") as fh:
            fh.write("#!/usr/bin/env bash\n"
                     "{ printf 'CALL'; for a in \"$@\"; do printf '\\t%s' \"$a\"; done; "
                     "printf '\\n'; } >> \"$ORCA_STUB_LOG\"\n"
                     "exit 0\n")
        os.chmod(os.path.join(self.bin, "orca"), 0o755)

    def stub_orca_reads_stdin(self):
        """A stub that drains stdin, the way a real command can."""
        with open(os.path.join(self.bin, "orca"), "w") as fh:
            fh.write("#!/usr/bin/env bash\n"
                     "{ printf 'CALL'; for a in \"$@\"; do printf '\\t%s' \"$a\"; done; "
                     "printf '\\n'; } >> \"$ORCA_STUB_LOG\"\n"
                     "case \"${1:-} ${2:-}\" in\n"
                     "  \"worktree ps\") cat \"$ORCA_STUB_PS\";;\n"
                     "  *) cat >/dev/null 2>&1 || true; "
                     "printf '{\"ok\":true,\"result\":{}}\\n';;\n"
                     "esac\n")
        os.chmod(os.path.join(self.bin, "orca"), 0o755)

    def read(self, name):
        full = self.path(name)
        if not os.path.exists(full):
            return None
        with open(full) as fh:
            return fh.read()

    # ---- running ----

    def script_path(self, script):
        """Absolute path of a script: the plugin's bin/ first, else the project."""
        in_bin = os.path.join(self.plugin_bin, script)
        if os.path.exists(in_bin):
            return in_bin
        return os.path.join(self.dir, script)

    def _env(self, extra):
        env = dict(os.environ)
        env["PATH"] = self._path()
        env["ORCA_STUB_LOG"] = self.orca_log
        env["ORCA_STUB_PS"] = self.orca_ps
        env["ORCA_STUB_DIR"] = self.orca_dir
        # a cleanup sweep run by any test fetches and pushes only to the
        # fixture's own origin, and never waits long on a stub
        env.pop("AGENT_CLEANUP_DONE", None)
        env.setdefault("AGENT_RELEASE_FULL_RUN", "on")    # release-changed-tests-bar: the older release tests keep the nightly bar; its own tests set off
        env.setdefault("AGENT_RESUME_OFF", "1")       # resume-reliable: no detached resume check unless a test asks for one
        env.setdefault("AGENT_NO_TMP_SWEEP", "1")     # housekeep's temp sweep (machine-health): never on the real temp folder
        env.setdefault("AGENT_CLEANUP_TIMEOUT", "3")
        env.pop("ORCA_STUB_SLEEP", None)
        # the status line must not read the terminal the test run sits in (statusline-wide): width unknown unless
        # a test sets AGENT_STATUSLINE_WIDTH itself
        env["AGENT_STATUSLINE_WIDTH"] = "0"
        env.pop("AGENT_ROLE", None)
        env.pop("CLAUDE_PROJECT_DIR", None)
        env.pop("CLAUDE_CODE_REMOTE", None)
        env.pop("AGENT_RUNTIME", None)
        env.pop("TERM_PROGRAM", None)      # terminal-runtime: a run inside Terminal.app must not turn plain tests into terminal
        env.pop("AGENT_RUNTIME_OS", None)
        env.pop("AGENT_START_DEDUPE_SEC", None)
        # a test run started inside an Orca pane must not rename that pane
        env.pop("ORCA_TERMINAL_HANDLE", None)
        # the session a test run is started from; a quiz marker is keyed on
        # it, so a test that wants one sets it itself
        env.pop("CLAUDE_CODE_SESSION_ID", None)
        # the runner's own session pid decides the role; a test that needs a
        # live session sets CLAUDE_PID itself
        env.pop("CLAUDE_PID", None)
        env.pop("CLAUDECODE", None)
        # personal-mode: the user-wide file (~/.claude/auto-pipeline.conf) of
        # the machine running the tests never decides a test; a test that
        # wants one writes self.user_conf (set_user_conf) or sets the var
        env["AUTO_PIPELINE_USER_CONF"] = self.user_conf
        # decider-floor / auto-update: the runner's own model, effort and
        # Claude config dir never leak into a test
        for key in ("ANTHROPIC_MODEL", "CLAUDE_CODE_EFFORT_LEVEL", "CLAUDE_CONFIG_DIR",
                    "AUTO_PIPELINE_VERSION_URL"):
            env.pop(key, None)
        # auto-update writes the Claude config dir (settings.json,
        # plugins/known_marketplaces.json). A run without a fake $HOME gets a
        # config dir that does not exist, so the real ~/.claude is never
        # written or read; with a fake $HOME it is <fake home>/.claude
        if self.home is None:
            env["CLAUDE_CONFIG_DIR"] = os.path.join(self.base, "no-claude-config")
        for key in list(env):
            if key.startswith("CLAUDE_PLUGIN_OPTION_"):
                env.pop(key)
        if self.home is not None:
            env["HOME"] = self.home
        elif "HOME" not in (extra or {}):
            # a run with the real $HOME gets its own city home, so a test
            # never touches the owner's real one
            env["AGENT_CITY_HOME"] = os.path.join(self.base, "cityhome-default")
        # check-blocks section 24: a test never reads or writes the machine's real reservation list
        env.setdefault("AGENT_RESERVE_FILE", os.path.join(self.base, "reservations.json"))
        env.setdefault("AGENT_FAKE_RAM", "10")
        env.setdefault("AGENT_FAKE_CPU", "10")
        # a watch with a task on the queue sweeps past --max (room-check-one-rule): every test watch is capped at 3 extra sweeps
        env.setdefault("AGENT_WATCH_QUEUE_HOLD_SWEEPS", "3")
        # check-blocks section 44 F2: the scripts honour AGENT_FAKE_NOW only under this switch
        env.setdefault("AGENT_TESTING", "1")
        # the start only spawns the background update worker; a test runs it inline so its result shows in the same start
        env.setdefault("AUTO_PIPELINE_UPDATE_INLINE", "1")
        # relief run by a test stops only what lies under this test's own
        # temp tree, never another session's monitors or test runs
        env["AGENT_RELIEF_ONLY_UNDER"] = self.base
        env.update(extra or {})
        # ceo-parallel-resume: the scripts never trust the CLAUDE_PID env as the caller's claude pid (the real one comes
        # from the parent walk); in a test CLAUDE_PID stands for it, through the seam AGENT_FAKE_CLAUDE_PID
        if "AGENT_FAKE_CLAUDE_PID" not in (extra or {}):
            env.pop("AGENT_FAKE_CLAUDE_PID", None)
            if env.get("CLAUDE_PID"):
                env["AGENT_FAKE_CLAUDE_PID"] = env["CLAUDE_PID"]
        return env

    auto_batch_review = True       # a test that sets it False files no BATCH REVIEW before --release-ok (TestBatchReview)

    def file_batch_review(self):
        """direct-lane-small: a BATCH REVIEW pass at HEAD from a reviewer the main manager launched for task batch, so a
        --release-ok test that commits straight to the working branch still tests what it was written for."""
        import json as _json
        d = self.dir
        wb = subprocess.run(["git", "-C", d, "config", "--local", "auto-pipeline.workingbranch"],
                            capture_output=True, text=True).stdout.strip()
        head = ""
        for ref in (["refs/heads/" + wb] if wb else []) + ["HEAD"]:
            head = subprocess.run(["git", "-C", d, "rev-parse", "--verify", "-q", ref + "^{commit}"],
                                  capture_output=True, text=True).stdout.strip()
            if head:
                break
        if not head:
            return
        gd = subprocess.run(["git", "-C", d, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True).stdout.strip()
        with open(os.path.join(gd, "agent_launches.jsonl"), "a") as fh:
            fh.write(_json.dumps({"task": "batch", "type": "reviewer", "by": "main",
                                  "at": time.strftime("%Y-%m-%d %H:%M")}) + "\n")
        with open(os.path.join(gd, "info", "exclude"), "a") as fh:           # a later `git add -A` must not take the line
            fh.write("\nagent_state.txt\n")
        r = self.run("agent-file.sh", "check", "batch", "BATCH REVIEW", "pass", "--by", "reviewer",
                          "--evidence", "ok " + os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_agent_checks.py"),
                          "--commit", head)

    def run(self, script, *args, **kwargs):
        if self.auto_batch_review and (script == "agent-promote.sh" or (script == "agent-nightly.sh" and "--release-ok" in args)):
            self.file_batch_review()
        env = self._env(kwargs.pop("env", None))
        stdin = kwargs.pop("stdin", None)
        argv = [self.script_path(script)] + list(args)
        cwd = kwargs.pop("cwd", None) or self.cwd
        timeout = kwargs.pop("timeout", 90)
        # script-speed rule 2: AGENT_EQUIV_OLD=<ref> runs the old ref's script on a snapshot first (tests/scriptequiv.py)
        old = scriptequiv.run_old(self, argv, cwd, env, stdin, timeout, BIN, ROOT) if scriptequiv.on() else None
        began = time.time() if CALL_TIMES else 0
        result = subprocess.run(
            argv, cwd=cwd,
            env=env, capture_output=True, text=True,
            input=stdin if stdin is not None else "",
            timeout=timeout,
        )
        if CALL_TIMES:
            _log_call_time(script, args, time.time() - began)
        if old is not None:
            scriptequiv.compare(self, argv, old, result)
        return result

    def run_py(self, module, *args, **kwargs):
        """test-slim: run bin/<module>.py's main(argv) in this process (no bash,
        no new python), with the environment and working folder a script start
        gets. For the Python logic only: the .sh wrapper (roots, role, runtime
        kind) keeps its own real starts in the tests. Returns a CompletedProcess."""
        import contextlib
        import importlib.util
        import io
        from unittest import mock
        if module == "agent_promote" and self.auto_batch_review:
            self.file_batch_review()
        path = os.path.join(self.plugin_bin, module + ".py")
        mods = self.__dict__.setdefault("_py_modules", {})
        mod = mods.get(path)
        if mod is None:
            spec = importlib.util.spec_from_file_location("%s__inproc_%x" % (module, id(self)), path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mods[path] = mod
        env = self._env(kwargs.pop("env", None))
        stdin = kwargs.pop("stdin", None)
        cwd = kwargs.pop("cwd", None) or self.cwd
        if kwargs:
            raise TypeError("run_py: unknown arguments %s" % sorted(kwargs))
        out, err = io.StringIO(), io.StringIO()
        here = os.getcwd()
        code = 0
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(sys, "stdin", io.StringIO(stdin or "")), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            os.chdir(cwd)
            try:
                code = mod.main(list(args)) or 0
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
            finally:
                os.chdir(here)
        return subprocess.CompletedProcess([path] + list(args), code, out.getvalue(), err.getvalue())

    def popen(self, script, *args, **kwargs):
        env = self._env(kwargs.pop("env", None))
        return subprocess.Popen(
            [self.script_path(script)] + list(args),
            cwd=kwargs.pop("cwd", None) or self.cwd, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )

    # ---- what the stub saw ----

    def calls(self):
        with open(self.orca_log) as fh:
            rows = [line.rstrip("\n").split("\t") for line in fh if line.strip()]
        return [row[1:] for row in rows if row and row[0] == "CALL"]

    def create_calls(self):
        return [c for c in self.calls() if c[:2] == ["terminal", "create"]]

    def clear_calls(self):
        open(self.orca_log, "w").close()

    # ---- teardown ----

    def cleanup(self):
        shutil.rmtree(self.base, ignore_errors=True)


class ScriptCase(unittest.TestCase):
    """Base case: one fresh plugin copy and one fresh project per test."""

    script = None

    def setUp(self):
        if self.script and not os.path.exists(os.path.join(BIN, self.script)):
            self.fail("bin/%s does not exist yet. Write it." % self.script)
        self.repo = ScriptRepo()
        self.addCleanup(self.repo.cleanup)

    def assertOk(self, result):
        self.assertEqual(
            result.returncode, 0,
            "exit %d\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (result.returncode, result.stdout, result.stderr),
        )
        return result.stdout

    def lines(self, text):
        return [line.rstrip() for line in text.splitlines()]


def pointer_part(out):
    """The start part of a start output: everything before the rules block
    (md-slim-principles: the block opens with the core's first line,
    "# PRINCIPLES", and runs to the end). A hook-mode start has no rules block
    (it comes from the second entry, agent-start.sh --rules): all of it."""
    keep = []
    for line in out.splitlines(keepends=True):
        if line.rstrip("\n") == "# PRINCIPLES" or line.startswith("=== rules/output.md ==="):
            break
        keep.append(line)
    return "".join(keep)
