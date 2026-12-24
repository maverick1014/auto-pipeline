"""init-user-settings (requirements/init-user-settings.md, part A): init sets up the user-level
permission settings, after one yes.

    agent_user_settings.py apply --mode yes|no|ask [--repo P]... [--prod-db create,read|none]
                                 [--runtime orca|plain|cloud] [--machines a,b] [--config-dir D] [--cleanup-days N]
    agent_user_settings.py prod-db [--repo P] [--config-dir D]     show the production DB setting
    agent_user_settings.py reapply [--repo P]... [--runtime K] [--config-dir D]
                                 init-on-upgrade: after a plugin update, re-apply by itself, only when a yes is remembered
                                 (<config dir>/auto-pipeline-user-settings.json). Fill only: a value already set stays.
                                 One line per change. A new choice (the production DB ticks) is never applied: one "ASK" line
                                 for the caller to file with agent-file.sh ask, once per repo.

The file is <config dir>/settings.json (CLAUDE_CONFIG_DIR, else ~/.claude). yes: a timestamped
backup first, then a merge only (every other key kept, no line twice), then a diff of what changed.
no: nothing is written, the block that would be written is printed. Invalid JSON or a wrong shape:
exit 1, nothing written. Never prints a credential (the .secrets values are never read).

Lines this file owns are told apart by fixed text, so a second run replaces them and never doubles
them: the environment lines carry the suffix " (init)" in their bold label, the production DB lines
start with DB_PREFIX.
"""

import difflib
import json
import os
import re
import shlex
import tempfile
import shutil
import subprocess
import sys
import time

MARK_HEAD = "### auto-pipeline init"
LABELS = ("Source control", "Local repos", "Machines", "Multi-agent setup", "Sensitive remote targets")
DB_PREFIX = "Owner authorized (auto-pipeline init, production database): "
OWN_PREFIX = "Owner authorized (auto-pipeline init"   # the marker of every allow line init owns (also DB_PREFIX)
OWN_DENY_PREFIX = "Owner rule (auto-pipeline init): "   # the marker of every soft_deny line init owns
VERBS = ("create", "read", "update", "delete")
DB_WORD = {"read": "SELECT", "create": "INSERT", "update": "UPDATE", "delete": "DELETE"}
DB_LINES = {
    "read": DB_PREFIX + "read-only SELECT, SHOW and EXPLAIN queries against production databases, including reading the "
            "connection values from the repo's .env or .secrets to run them. Never print the credentials into chat or files.",
    "create": DB_PREFIX + "INSERT statements, and only INSERT, against production databases. Never print the credentials.",
    "update": DB_PREFIX + "UPDATE statements, and only UPDATE, against production databases. Never print the credentials.",
    "delete": DB_PREFIX + "DELETE statements, and only DELETE, against production databases. Never print the credentials.",
}
ALLOW_LINES = [
    "Owner authorized (auto-pipeline init): pushing feature, fix, release and ap-* branches to origin on the trusted GitHub "
    "repos named in the environment, and opening pull requests (gh pr create). Force push to main/master stays blocked.",
    "Owner authorized (auto-pipeline init): the auto-pipeline merge deputy merging a pull request whose review and checks "
    "passed (gh pr merge, including --admin on a gated PR) in the trusted repos.",
    "Owner authorized (auto-pipeline init): cleanup of what an agent created itself: git worktree remove and git branch -D of "
    "merged task branches, orca worktree rm, orca terminal close of its own task panes, removing files in its own scratchpad.",
    "Owner authorized (auto-pipeline init): launching the auto-pipeline merge-deputy, fast-lane-deputy, worker, reviewer and "
    "check-deputy subagents, and their merge, push, branch delete and cleanup steps.",
    "Owner authorized (auto-pipeline init): reading the auto-pipeline plugin's own installed files under "
    "<config dir>/plugins/cache/auto-pipeline/ (its scripts, rules and skills) to check how a step works. Read only.",
    "Owner authorized (auto-pipeline init): the main manager of a repo running agent-start.sh --take-over or --release itself, "
    "only when (a) the owner asks for it in this session, (b) the main-manager lock names a dead pid, or (c) the lock names a "
    "duplicate copy of this same session. Never a worker, deputy, subagent, task manager or Helper, never a session that is not "
    "that repo's main-manager seat, and never a live holder's seat without the owner's ask.",
    "Owner authorized (auto-pipeline init): the main manager, or the registered CEO, answering a permission prompt or question "
    "in a pane it launched itself (orca terminal send 1, 2 or arrow keys), only after reading the pane and deciding that the "
    "command is within its task (wrong: reject with the reason; where Orca refuses with agent_prompt_blocked, never fake a keypress), and launching claude panes with --permission-mode auto or bypassPermissions. Never for a "
    "worker, deputy or subagent, and never in a pane it did not launch itself.",
]
SOFT_DENY_LINES = [
    OWN_DENY_PREFIX + "Any ALTER, DROP or TRUNCATE (DDL) on a production database, without the owner's direct yes in this session",
    OWN_DENY_PREFIX + "Any dump or export (mysqldump, pg_dump, COPY ... TO) of a production database, without the owner's direct yes in this session",
]
LAUNCHER_NAME = "auto-pipeline-statusline.sh"
# The stable status line command: it holds no plugin version. It finds the newest installed plugin folder that has
# agent-statusline.sh at run time (one ls and one sort, no python), and hands stdin to it. Nothing installed: prints nothing.
LAUNCHER_TEXT = """#!/bin/sh
# auto-pipeline-statusline.sh: written by auto-pipeline (init, init-on-upgrade, agent-settings.sh statusline). Do not edit.
# Runs the agent-statusline.sh of the newest installed plugin version, so an update never leaves this path stale.
b="$(dirname "$0")/plugins/cache/auto-pipeline/auto-pipeline"
for v in $(ls -1 "$b" 2>/dev/null | sort -t. -k1,1nr -k2,2nr -k3,3nr); do
  [ -f "$b/$v/bin/agent-statusline.sh" ] && exec "$b/$v/bin/agent-statusline.sh"
done
exit 0
"""
GITHUB_RE = re.compile(r"github\.com[:/]+([^/\s]+)/([^/\s]+?)(?:\.git)?/?$")


class Refused(Exception):
    pass


# ------------------------------------------------------------------ facts

def config_dir(arg=None):
    return arg or os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def git(path, *args):
    try:
        res = subprocess.run(["git", "-C", path] + list(args), capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return ""
    return res.stdout if res.returncode == 0 else ""


def repo_facts(path):
    """(toplevel, [owner/repo ...]) of a repo, from its git remotes. Never a credential: only owner and name."""
    top = git(path, "rev-parse", "--show-toplevel").strip() or os.path.realpath(path)
    for line in git(path, "worktree", "list", "--porcelain").splitlines():   # the main checkout, never a task worktree
        if line.startswith("worktree "):
            top = line[len("worktree "):].strip() or top
            break
    names = []
    for line in git(path, "remote", "-v").splitlines():
        parts = line.split()
        m = GITHUB_RE.search(parts[1]) if len(parts) > 1 else None
        if m:
            name = "%s/%s" % (m.group(1), m.group(2))
            if name not in names:
                names.append(name)
    return os.path.realpath(top), names


def real_data_fact(root):
    """(fact text, has access): the existing repo fact for production DB access. agent_repo.conf real_data (a value other
    than none), else a read-only credential file in .secrets/ (the same detection init uses). Names only, never values."""
    value = None
    try:
        with open(os.path.join(root, "agent_repo.conf"), encoding="utf-8") as fh:
            for line in fh:
                m = re.match(r"^\s*real_data\s*=\s*(.*?)\s*$", line)
                if m:
                    value = m.group(1)
    except OSError:
        pass
    if value is not None and value not in ("", "none"):
        return "agent_repo.conf real_data=%s" % value, True
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import agent_repo_init
        found = agent_repo_init.detect_real_data(root)
    except Exception:
        found = "none"
    return "detect_real_data (.secrets/, .env key names)=%s" % found, found != "none"


def orca_machines():
    import shutil as _sh
    if not _sh.which("orca"):
        return []
    try:
        res = subprocess.run(["orca", "environment", "list", "--json"], capture_output=True, text=True, timeout=15)
        data = json.loads(res.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    inner = data.get("result") if isinstance(data, dict) and isinstance(data.get("result"), dict) else data
    rows = inner.get("environments") if isinstance(inner, dict) else inner
    out = []
    for row in rows if isinstance(rows, list) else []:
        name = row.get("name") if isinstance(row, dict) else None
        if name and name not in out:
            out.append(str(name))
    return out


def secret_names(root):
    """Names (never contents) of the .secrets/ files that point at production."""
    try:
        names = sorted(os.listdir(os.path.join(root, ".secrets")))
    except OSError:
        return []
    return [n for n in names if re.search(r"prod|readonly|read_only", n, re.I)]


# ------------------------------------------------------------------ the block

def old_env_facts(lines):
    """What the (init) environment lines of an earlier run named: (tops, github repo names, orgs, machines, secret names).
    A new run keeps every one of them (merge, never drop)."""
    tops, github, orgs, machines, sens = [], [], [], [], []
    for l in lines:
        if l.startswith("**Source control (init)**"):
            m = re.search(r"Trusted orgs: (.*?)\. Trusted repos: (.*?)\. Pushing", l)
            if m:
                orgs += re.findall(r"`([^`]+)`", m.group(1))
                github += re.findall(r"`([^`]+)`", m.group(2))
        elif l.startswith("**Local repos (init)**: "):
            body = l[len("**Local repos (init)**: "):]
            body = body[:-len(", plus their .claude/worktrees.")] if body.endswith(", plus their .claude/worktrees.") else body
            tops += [t.strip() for t in body.split(", ") if t.strip()]
        elif l.startswith("**Machines (init)**"):
            machines += re.findall(r"environment `([^`]+)`", l)
        elif l.startswith("**Sensitive remote targets (init)**"):
            m = re.search(r"credential files by name only: (.*?)\)\.", l)
            if m:
                sens += [x.strip()[len(".secrets/"):] for x in m.group(1).split(", ") if x.strip().startswith(".secrets/")]
    return tops, github, orgs, machines, sens


def environment_lines(repos, machines, orca, old=None):
    old_tops, old_github, old_orgs, old_machines, old_sens = old or ([], [], [], [], [])
    tops, github = list(old_tops), list(old_github)
    sens_names = list(old_sens)
    machines = list(old_machines) + [m for m in machines if m not in old_machines]
    orca = orca or bool(old_machines)
    for top, names in repos:
        if top not in tops:
            tops.append(top)
        for n in names:
            if n not in github:
                github.append(n)
        for s in secret_names(top):
            if s not in sens_names:
                sens_names.append(s)
    orgs = []
    for o in old_orgs:
        if o not in orgs:
            orgs.append(o)
    for n in github:
        o = n.split("/")[0]
        if o not in orgs:
            orgs.append(o)
    out = [MARK_HEAD]
    if github:
        out.append("**Source control (init)**: GitHub. Trusted orgs: %s. Trusted repos: %s. Pushing to these remotes is normal "
                   "daily work; other orgs and users and public gists or pastes are outside the trust boundary."
                   % (", ".join("`%s`" % o for o in orgs), ", ".join("`%s`" % n for n in github)))
    if tops:
        out.append("**Local repos (init)**: %s, plus their .claude/worktrees." % ", ".join(tops))
    if orca:
        mach = "this machine" + "".join(", and the connected Orca environment `%s`" % m for m in machines)
        out.append("**Machines (init)**: %s (reached only through orca --environment). All are the owner's own machines." % mach)
    out.append("**Multi-agent setup (init)**: the auto-pipeline plugin runs a CEO session, one main manager per repo, and task "
               "managers, workers and deputies in worktrees%s. Agents messaging each other is normal."
               % (" and Orca panes (orca terminal send; never to answer a permission prompt Orca refuses, agent_prompt_blocked)" if orca else " as subagents"))
    out.append("**Sensitive remote targets (init)**: production databases and any host or namespace named prod or production%s. "
               "A production write needs the owner unless an allow line below says otherwise; DDL and dumps always need the owner."
               % ((" (credential files by name only: %s)" % ", ".join(".secrets/" + s for s in sens_names)) if sens_names else ""))
    return out


def is_managed_env(line):
    return line == MARK_HEAD or any(line.startswith("**%s (init)**" % l) for l in LABELS)


def current_ticks(allow):
    return [v for v in VERBS if any(l.startswith(DB_PREFIX) and DB_WORD[v] in l for l in allow)]


def add_unique(lst, items, front=None):
    for it in items:
        if it not in lst:
            lst.append(it)


def merge(data, repos, machines, orca_on, cfg, ticks, fill_only=False):
    """Merge into DATA in place. ticks: list of verbs, or None = keep the lines that are there.
    fill_only: the two plain values are set only when absent (init-on-upgrade never overwrites a value that is set)."""
    for key, kind in (("permissions", dict), ("autoMode", dict)):
        if key in data and not isinstance(data[key], kind):
            raise Refused("%s is not an object" % key)
    perms = data.setdefault("permissions", {})
    auto = data.setdefault("autoMode", {})
    for obj, keys in ((perms, ("allow", "additionalDirectories")), (auto, ("allow", "environment", "soft_deny"))):
        for k in keys:
            if k in obj and not isinstance(obj[k], list):
                raise Refused("%s is not a list" % k)
    if not fill_only or "skipDangerousModePermissionPrompt" not in data:
        data["skipDangerousModePermissionPrompt"] = True
    if not fill_only or "defaultMode" not in perms:
        perms["defaultMode"] = "auto"
    # environment: drop the lines this tool wrote before, then add the fresh block
    env = auto.get("environment")
    if env is None:
        env = ["$defaults"]
    old = old_env_facts(env)
    env = [l for l in env if not is_managed_env(l)]
    env.extend(environment_lines(repos, machines, orca_on, old))
    auto["environment"] = env
    allow = auto.get("allow")
    if allow is None:
        allow = ["$defaults"]
    keep = current_ticks(allow) if ticks is None else ticks
    allow = [l for l in allow if not l.startswith(OWN_PREFIX)]   # every owned line, whatever its older wording
    add_unique(allow, ALLOW_LINES)
    add_unique(allow, [DB_LINES[v] for v in VERBS if v in keep])
    auto["allow"] = allow
    soft = auto.get("soft_deny")
    if soft is None:
        soft = ["$defaults"]
    soft = [l for l in soft if not l.startswith(OWN_DENY_PREFIX)]
    add_unique(soft, SOFT_DENY_LINES)
    auto["soft_deny"] = soft
    repair_statusline(data, cfg)
    return data


# ------------------------------------------------------------------ the status line command

def launcher_path(cfg):
    return os.path.join(cfg, LAUNCHER_NAME)


def launcher_cmd(cfg):
    return '"%s"' % launcher_path(cfg)


LAUNCHER_HEADER = "# auto-pipeline-statusline.sh: written by auto-pipeline"


def ensure_launcher(cfg):
    """Write the launcher when it is absent or ours (carries our header line) and differs. True when it wrote.
    Any other file at that path is not ours: one line says so and it is left alone. OSError goes to the caller."""
    path = launcher_path(cfg)
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except FileNotFoundError:
        text = None
    except (OSError, UnicodeDecodeError):
        text = ""
    if text is not None:
        if not any(ln.startswith(LAUNCHER_HEADER) for ln in text.splitlines()[:3]):
            print("statusline launcher not written: %s exists and is not ours, left as it is." % path)
            return False
        if text == LAUNCHER_TEXT and os.access(path, os.X_OK):
            return False
    os.makedirs(cfg, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=cfg, prefix=".auto-pipeline-statusline.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(LAUNCHER_TEXT)
        os.chmod(tmp, 0o755)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return True


def launcher_foreign(cfg):
    """True when a file at the launcher path exists and is not ours (no header line in its first 3 lines)."""
    try:
        with open(launcher_path(cfg), encoding="utf-8") as fh:
            text = fh.read()
    except FileNotFoundError:
        return False
    except (OSError, UnicodeDecodeError):
        return True
    return not any(ln.startswith(LAUNCHER_HEADER) for ln in text.splitlines()[:3])


def is_ours(sl):
    """A statusLine entry is ours when its command holds /plugins/cache/auto-pipeline/ or the launcher name.
    Another plugin's /bin/agent-statusline.sh is never ours."""
    cmd = sl.get("command") if isinstance(sl, dict) else None
    return isinstance(cmd, str) and ("/plugins/cache/auto-pipeline/" in cmd or LAUNCHER_NAME in cmd)


def write_settings(path, text):
    """Write text to path through a unique temp file in the same folder and os.replace. OSError goes to the caller."""
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".settings.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        if os.path.exists(path):
            os.chmod(tmp, os.stat(path).st_mode & 0o7777)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def ensure_launcher_safe(cfg):
    """ensure_launcher that never raises: an OSError becomes one line."""
    try:
        return ensure_launcher(cfg)
    except OSError as e:
        print("statusline launcher not written: cannot write %s: %s" % (launcher_path(cfg), e))
        return False


def stale_statusline(sl):
    """True for an auto-pipeline statusLine whose command points at a plugin cache file that is gone. Ours means the
    path holds /plugins/cache/auto-pipeline/: another plugin's missing script is never touched."""
    cmd = sl.get("command") if isinstance(sl, dict) else None
    if not isinstance(cmd, str) or "agent-statusline.sh" not in cmd:
        return False
    try:
        target = shlex.split(cmd)[0]
    except ValueError:
        return False
    if "/plugins/cache/auto-pipeline/" not in target:
        return False
    return target.endswith("/bin/agent-statusline.sh") and not os.path.isfile(target)


def repair_statusline(data, cfg):
    """A stale auto-pipeline statusLine command becomes the launcher command; its other fields stay."""
    sl = data.get("statusLine")
    if stale_statusline(sl):
        sl["command"] = launcher_cmd(cfg)


# ------------------------------------------------------------------ remembered answers (init-on-upgrade)

STATE_NAME = "auto-pipeline-user-settings.json"


def state_path(cfg):
    return os.path.join(cfg, STATE_NAME)


def load_state(cfg):
    try:
        with open(state_path(cfg), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(cfg, **changes):
    """Merge CHANGES into the remembered answers: the yes, and the choices already asked or made ("asked" list)."""
    state = load_state(cfg)
    asked = state.get("asked") if isinstance(state.get("asked"), list) else []
    for k, v in changes.items():
        if k == "asked":
            for item in v:
                if item not in asked:
                    asked.append(item)
        else:
            state[k] = v
    state["asked"] = asked
    try:
        os.makedirs(cfg, exist_ok=True)
        tmp = state_path(cfg) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2)
            fh.write("\n")
        os.replace(tmp, state_path(cfg))
    except OSError:
        pass


# ------------------------------------------------------------------ file

def load(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        data = json.loads(text) if text.strip() else {}
    except ValueError as exc:
        raise Refused("%s is not valid JSON (%s). Nothing written." % (path, exc))
    if not isinstance(data, dict):
        raise Refused("%s is not a JSON object. Nothing written." % path)
    return data


def dump(data):
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def diff_text(before, after, path):
    """What changed, changed lines only (no unchanged context: other keys are never shown)."""
    out = list(difflib.unified_diff(dump(before).splitlines(), dump(after).splitlines(),
                                    "settings.json (before)", "settings.json (after)", lineterm="", n=0))
    return "\n".join(out)


def parse_verbs(text):
    text = (text or "").strip().lower()
    if text in ("", "none"):
        return []
    out = []
    for part in re.split(r"[,\s]+", text):
        if not part:
            continue
        if part not in VERBS:
            raise Refused("production DB action %r is not one of create, read, update, delete (or none)." % part)
        if part not in out:
            out.append(part)
    return out


def ask(prompt, default):
    sys.stderr.write(prompt)
    sys.stderr.flush()
    try:
        ans = sys.stdin.readline().strip()
    except (OSError, ValueError):
        ans = ""
    return ans or default


CLEANUP_KEY = "cleanupPeriodDays"
CLEANUP_DEFAULT = 30     # Claude Code's own default when the key is unset


def cleanup_days_arg(text):
    try:
        n = int(str(text).strip())
    except ValueError:
        raise Refused("--cleanup-days needs a whole number of days (0 or more), got: %s" % text)
    if n < 0 or n > 36500:
        raise Refused("--cleanup-days needs a whole number of days (0 to 36500), got: %s" % text)
    return n


def cleanup_warning(n):
    return ("WARNING: %s is %d: Claude Code deletes a chat transcript idle more than %d day%s, and a same-day owner "
            "verify needs today's transcript. Use 2 or more." % (CLEANUP_KEY, n, n, "" if n == 1 else "s"))


def apply(args):
    cfg = config_dir(args.get("config_dir"))
    path = os.path.realpath(os.path.join(cfg, "settings.json"))
    runtime = args.get("runtime") or "plain"
    orca_on = runtime == "orca"
    repo_paths = args.get("repo") or [os.getcwd()]
    repos = [repo_facts(p) for p in repo_paths]
    machines = args["machines"] if args.get("machines") is not None else (orca_machines() if orca_on else [])
    mode = args.get("mode", "ask")
    explicit_no = mode == "no"
    if mode == "ask" and not sys.stdin.isatty():
        mode = "no"
    # production DB: the existing repo fact, said out loud
    facts = [real_data_fact(top) for top, _ in repos]
    has_db = any(h for _, h in facts)
    fact = next((f for f, h in facts if h), facts[0][0] if facts else "no repo")
    data = load(path)
    ticks_arg = args.get("prod_db")
    print("production DB access: %s (fact used: %s)" % ("yes" if has_db else "no", fact))
    if ticks_arg is not None and not has_db:
        kept = len(current_ticks(data.get("autoMode", {}).get("allow", []) if isinstance(data.get("autoMode"), dict) and isinstance(data["autoMode"].get("allow"), list) else []))
        print("production DB setting ignored: no production DB access in this repo: DB lines left as they are (%d)." % kept)
    was_ask = mode == "ask"
    if mode == "ask":
        ans = ask("Write the user settings in %s (one backup first, merge only, every other key kept)? (yes/no) [no]: " % path, "no").lower()
        mode = "yes" if ans in ("y", "yes") else "no"
        explicit_no = mode == "no"   # answered no at the prompt: declined, the upgrade never nags about it
        if mode == "yes" and has_db and ticks_arg is None:
            have = ",".join(current_ticks(data.get("autoMode", {}).get("allow", []) if isinstance(data.get("autoMode"), dict) else [])) or "none"
            ticks_arg = ask("Production DB access found. Which actions may agents run on it without asking? "
                            "create, read, update, delete (comma list) or none [%s]: " % have, have)
    have_days = data.get(CLEANUP_KEY) if isinstance(data.get(CLEANUP_KEY), int) and not isinstance(data.get(CLEANUP_KEY), bool) else None
    days_arg = args.get("cleanup_days")
    if days_arg is None and mode == "yes" and was_ask:
        shown = "%d" % have_days if have_days is not None else "not set, Claude Code uses %d" % CLEANUP_DEFAULT
        ans = ask("How many days should Claude Code keep chat transcripts (%s)? Current: %s. "
                  "Enter keeps it [keep]: " % (CLEANUP_KEY, shown), "keep")
        days_arg = None if ans.lower() == "keep" else ans
    chosen = cleanup_days_arg(days_arg) if days_arg is not None else None
    effective = chosen if chosen is not None else (have_days if have_days is not None else CLEANUP_DEFAULT)
    ticks = None
    if has_db:
        ticks = parse_verbs(ticks_arg) if ticks_arg is not None else None
    elif ticks_arg is not None:
        ticks = []
    before = json.loads(json.dumps(data))
    after = merge(json.loads(json.dumps(data)), repos, machines, orca_on, cfg, ticks if has_db else None)
    if chosen is not None:
        after[CLEANUP_KEY] = chosen          # an owned key only when the owner chose a value; the current value stays by default
    if effective < 2:
        print(cleanup_warning(effective))
    if mode == "yes":   # init-on-upgrade: the yes is remembered, and a production DB choice once made is never asked again
        made = ["prod-db:" + top for top, _ in repos] if has_db and ticks_arg is not None else []
        save_state(cfg, yes=True, asked=made)
    elif explicit_no:
        save_state(cfg, yes=False)
    if mode != "yes":
        fresh = merge({}, repos, machines, orca_on, cfg, ticks if has_db else None)
        if chosen is not None:
            fresh[CLEANUP_KEY] = chosen
        print("Not written (answer was no): nothing written. This is the block init would merge into %s:" % path)
        print(dump(fresh), end="")
        return 0
    if (after.get("statusLine") or {}).get("command") == launcher_cmd(cfg):
        ensure_launcher_safe(cfg)
    if before == after:
        print("nothing changed: %s already holds these settings." % path)
        return 0
    if os.path.exists(path):
        backup = "%s.bak-%s" % (path, time.strftime("%Y%m%d-%H%M%S"))
        n = 1
        while os.path.exists(backup):
            backup = "%s.bak-%s-%d" % (path, time.strftime("%Y%m%d-%H%M%S"), n)
            n += 1
        shutil.copy2(path, backup)
        print("backup: %s" % backup)
    write_settings(path, dump(after))
    print("updated: %s" % path)
    print(diff_text(before, after, path))
    return 0


def changed_keys(before, after):
    """One short name per changed key, for the one-line-per-change output."""
    out = []
    for key in ("skipDangerousModePermissionPrompt", "statusLine", CLEANUP_KEY):
        if before.get(key) != after.get(key):
            out.append(key)
    for outer, inner in (("permissions", ("defaultMode", "allow", "additionalDirectories")),
                         ("autoMode", ("environment", "allow", "soft_deny"))):
        b, a = before.get(outer) or {}, after.get(outer) or {}
        for k in inner:
            if b.get(k) != a.get(k):
                if isinstance(a.get(k), list):
                    n = len([l for l in a[k] if l not in (b.get(k) or [])])
                    out.append("%s.%s (+%d)" % (outer, k, n))
                else:
                    out.append("%s.%s" % (outer, k))
    return out


def reapply(args):
    """init-on-upgrade: the user level, after a plugin update. Silent and untouched without a remembered yes."""
    cfg = config_dir(args.get("config_dir"))
    state = load_state(cfg)
    if state.get("yes") is not True:
        if state.get("yes") is not False:   # never answered: one line per plugin version (the caller runs this once per version)
            print("auto-pipeline: init on upgrade: user-level settings are not kept up to date: run "
                  "agent-init.sh --user-settings yes once")
        return 0
    path = os.path.realpath(os.path.join(cfg, "settings.json"))
    orca_on = (args.get("runtime") or "plain") == "orca"
    repo_paths = args.get("repo") or [os.getcwd()]
    repos = [repo_facts(p) for p in repo_paths]
    machines = args["machines"] if args.get("machines") is not None else (orca_machines() if orca_on else [])
    data = load(path)
    before = json.loads(json.dumps(data))
    after = merge(json.loads(json.dumps(data)), repos, machines, orca_on, cfg, None, fill_only=True)
    if isinstance(after.get("statusLine"), dict) and after["statusLine"].get("command") == launcher_cmd(cfg):
        ensure_launcher_safe(cfg)
    if before != after:
        keys = changed_keys(before, after)
        backup = ""
        if os.path.exists(path):
            backup = "%s.bak-%s" % (path, time.strftime("%Y%m%d-%H%M%S"))
            n = 1
            while os.path.exists(backup):
                backup = "%s.bak-%s-%d" % (path, time.strftime("%Y%m%d-%H%M%S"), n)
                n += 1
            shutil.copy2(path, backup)
        write_settings(path, dump(after))
        print("auto-pipeline: init on upgrade: user settings updated (%s%s): %s"
              % (path, ", backup " + backup if backup else "", ", ".join(keys)))
    # a new choice is asked once, never applied: the production DB ticks, only for a repo with that access
    asked = state.get("asked") if isinstance(state.get("asked"), list) else []
    ticks = current_ticks((after.get("autoMode") or {}).get("allow") or [])
    for top, _ in repos:
        key = "prod-db:" + top
        _, has_db = real_data_fact(top)
        if has_db and not ticks and key not in asked:
            print("auto-pipeline: init on upgrade: user settings: new choice, production DB actions agents may run without asking "
                  "(none is ticked now), asked once, answer it with decide")
            print("ASK\t%s\t%s\t%s" % (
                "New user setting: this repo has production DB access. Which actions may agents run on it without asking "
                "(create, read, update, delete, or none)? Default none; nothing was changed.",
                "none, or e.g. read: agent-init.sh --user-settings yes --prod-db read", key))
    return 0


def mark_asked(args):
    """Mark one choice as asked, after the caller filed the question (init-on-upgrade): never asked twice."""
    save_state(config_dir(args.get("config_dir")), asked=[args["key"]])
    return 0


def prod_db(args):
    """The production DB setting as the settings skill shows it: only with production DB access."""
    cfg = config_dir(args.get("config_dir"))
    path = os.path.realpath(os.path.join(cfg, "settings.json"))
    top, _ = repo_facts((args.get("repo") or [os.getcwd()])[0])
    fact, has = real_data_fact(top)
    if not has:
        print("Production DB actions: not shown, this repo has no production DB access (fact used: %s)." % fact)
        return 0
    try:
        data = load(path)
    except Refused as exc:
        print("Production DB actions: cannot read the user settings: %s" % exc)
        return 1
    auto = data.get("autoMode") if isinstance(data.get("autoMode"), dict) else {}
    ticks = current_ticks(auto.get("allow") if isinstance(auto.get("allow"), list) else [])
    mark = lambda v: "[x]" if v in ticks else "[ ]"
    print("Production DB actions agents may run without asking (fact used: %s):" % fact)
    for v, what in (("create", "INSERT"), ("read", "SELECT / SHOW / EXPLAIN"), ("update", "UPDATE"), ("delete", "DELETE")):
        print("  %s %s (%s)" % (mark(v), v.capitalize(), what))
    print("Default: none ticked, so every production DB action needs the human's approval. DDL and dumps always need it.")
    print("Change: agent-init.sh --user-settings yes --prod-db <create,read,update,delete|none>")
    return 0


def main(argv):
    if not argv or argv[0] not in ("apply", "prod-db", "reapply", "asked"):
        sys.stderr.write("usage: agent_user_settings.py apply|prod-db ...\n")
        return 2
    args, i = {"repo": []}, 1
    opts = {"--mode": "mode", "--repo": "repo", "--prod-db": "prod_db", "--runtime": "runtime",
            "--machines": "machines", "--config-dir": "config_dir", "--key": "key",
            "--cleanup-days": "cleanup_days"}
    while i < len(argv):
        key = opts.get(argv[i])
        if key is None or i + 1 >= len(argv):
            sys.stderr.write("agent_user_settings.py: bad argument: %s\n" % argv[i])
            return 2
        val = argv[i + 1]
        if key == "repo":
            args["repo"].append(val)
        elif key == "machines":
            args[key] = [m for m in val.split(",") if m]
        else:
            args[key] = val
        i += 2
    if args.get("mode", "ask") not in ("yes", "no", "ask"):
        sys.stderr.write("agent_user_settings.py: --mode must be yes, no or ask\n")
        return 2
    try:
        if args.get("prod_db") is not None:
            parse_verbs(args["prod_db"])
        if args.get("cleanup_days") is not None:
            cleanup_days_arg(args["cleanup_days"])
        return {"apply": apply, "prod-db": prod_db, "reapply": reapply, "asked": mark_asked}[argv[0]](args)
    except OSError as exc:   # a write that fails: one line, never a traceback
        if argv[0] == "reapply":
            print("auto-pipeline: init on upgrade: user settings not written: %s" % exc)
            return 0
        sys.stderr.write("agent-init.sh: not changed. cannot write the user settings: %s\n" % exc)
        return 1
    except Refused as exc:
        text = str(exc)
        sys.stderr.write("agent-init.sh: %s\n" % text)
        return 2 if "production DB action" in text else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
