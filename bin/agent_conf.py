"""The one reader of the 22 auto-pipeline settings.

The settings live only in Claude Code: /plugin -> Installed -> auto-pipeline -> Configure.
They are stored in <claude config dir>/settings.json under
pluginConfigs["auto-pipeline@auto-pipeline"].options.<key>. The ONE shared source is the root,
~/.claude/settings.json (the profile of a Terminal session IS the root; a config dir that is not an Orca profile home
(<...>/claude-profiles/<id>/home) reads its own Configure only and never touches the root). Order of a read: the root, then this
profile's Configure value, then the hook env CLAUDE_PLUGIN_OPTION_<KEY>, then the default in SETTINGS. A profile value
changed in that profile's Configure since the last sync (stamp file <config dir>/auto-pipeline-sync.json) AND first seen
by the plugin after the root's last change of the key (never the file mtime; 2+ keys back to old values at once is a
restore from an older copy and is held; a tie keeps the root; a loser is said once, the other profiles are told) wins the
read and is copied to the root at the next session start by sync_root(). A key a profile lacks (a wipe) is read from
the root, never synced back as removed. Secret-like keys never go through the root. A stored value
that fails its check gives the next source and one warning line (warnings()).

CLI: agent_conf.py get <key> [<key> ...] | show | upgrade-models | sync-root [--take <key>[,<key>...]] | migrate <project root> | cli-model <spec>
     | you <role_key> <pid>

get <key> prints the value alone (status 2 and "unknown setting: <key>" on stderr for an
unknown key). get with 2 or more keys prints one line per key, in the given order,
"<key>=<value>", so bash can read it with `while IFS== read -r k v`. An unknown key prints
"<key>=" (empty value), writes the same stderr line, and the status is 2 after all keys
are printed. A value that holds a line break cannot be one line: that key prints as the bare
"<key>" (no "="), and the caller asks `get <key>` for it alone.

The old key=value files (a repo agent.conf, the user file) are read only by migrate(),
to move their values into Configure once.
"""

import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

PLUGIN_ID = "auto-pipeline@auto-pipeline"
CHANGE_LINE = "change: /plugin -> Installed -> auto-pipeline -> Configure"
REPO_FILE = "agent_repo.conf"
REPO_KEYS = ("level3_paths", "level4_paths")
CORE_LINE = "core paths of this repo: agent_repo.conf"
PERMISSION_MODES = ["acceptEdits", "auto", "bypassPermissions", "manual", "dontAsk", "plan"]
WORKING_BRANCH_DEFAULT = "ap-main-<name>"
RUNTIME_VALUES = ["auto", "orca", "terminal", "plain", "cloud"]
EFFORT_LEVELS = ["low", "medium", "high", "xhigh", "max"]
MANAGER_PICKS = ["opus-5.6:high", "opus-5.6:xhigh"]
HELPER_PICKS = ["sonnet-5.6:medium", "sonnet-5.6:low", "sonnet-5.6:high", "opus-5.6:medium"]
# Old plugin-shipped model values (every old pick and old default) -> the same effort on the 5.6 model. Only these
# exact strings are ever rewritten (upgrade_models, and in memory on every read); a custom value is never touched.
MODEL_UPGRADES = {
    "opus-5.5:high": "opus-5.6:high", "opus-5.5:xhigh": "opus-5.6:xhigh", "opus-5.5:medium": "opus-5.6:medium",
    "sonnet-5:low": "sonnet-5.6:low", "sonnet-5:medium": "sonnet-5.6:medium", "sonnet-5:high": "sonnet-5.6:high",
}
UPGRADE_KEYS = ("main_manager", "task_manager", "reviewer_model", "helper_model")


def _s(key, title, kind, default, description, **extra):
    item = {"key": key, "title": title, "type": kind, "description": description,
            "default": default}
    item.update(extra)
    return item


SETTINGS = [
    _s("language", "Basic: Language", "string", "en",
       "Language to talk to you in, e.g. en, zh, ms. Code, file names and rule text stay English."),
    _s("auto_update", "Basic: Auto update", "boolean", True,
       "Install a newer auto-pipeline by itself at the next start. Off: you run claude plugin update yourself."),
    _s("runtime", "Basic: Runtime (default auto)", "string", "auto",
       "How this machine runs agents. auto works it out, orca uses Orca terminals, terminal uses macOS Terminal.app windows, plain and cloud use subagents only.",
       options=RUNTIME_VALUES),
    _s("auto_resume", "Basic: Auto resume agents after restart", "boolean", True,
       "Resume the agents that were running by themselves when a main manager starts."),
    _s("working_branch", "Basic: Agent working branch (ap-main-<name>)", "string", WORKING_BRANCH_DEFAULT,
       "Branch that tasks merge into; init creates it and switches the main checkout to it. <name> becomes your git user name. The production branch (users) stays apart."),
    _s("main_manager", "Models: Main manager (model:effort)", "string", "opus-5.6:high",
       "Model and effort of the main manager. Floor: Opus 5.5 or above, or any Fable, effort medium or above.",
       options=MANAGER_PICKS),
    _s("task_manager", "Models: Task manager (model:effort)", "string", "opus-5.6:high",
       "Model and effort of a task manager. Floor: Opus 5.5 or above, or any Fable, effort medium or above.",
       options=MANAGER_PICKS),
    _s("reviewer_model", "Models: Reviewer (model:effort)", "string", "opus-5.6:high",
       "Model and effort of the reviewer of every diff. Floor: Opus 5.5 or above, or any Fable, effort medium or above.",
       options=MANAGER_PICKS),
    _s("helper_model", "Models: Worker (model:effort)", "string", "sonnet-5.6:medium",
       "Model and effort of the workers and every deputy (fast lane, merge, check, design); Helper chats keep the opener's level. Form: model-name:effort.",
       options=HELPER_PICKS),
    _s("permission_mode", "Permissions: Permission mode", "string", "bypassPermissions",
       "How much an agent may do without asking. bypassPermissions asks nothing; auto lets the model judge.",
       options=PERMISSION_MODES),
    _s("max_usage_percent", "Load: Max cap RAM/CPU use % (Avoid hang)", "number", 80,
       "Agents wait when RAM or CPU use would pass this cap, so the machine does not hang. Whole number, 1 to 100.", min=1, max=100),
    _s("max_sessions", "Load: Max agents at once", "number", 0,
       "Most agents with their own session (panes) at once on this machine; subagents do not count. A launch beyond it waits. 0 = by RAM: 4 at 8 GB or less, else 8. Whole number, 0 to 64.", min=0, max=64),
    _s("extra_machines", "Load: Other remote machines (Auto job allocation)", "string", "",
       "Your other machines that may take jobs, comma separated: name (Orca, else ssh), ssh:alias or orca:name. Empty = none. Personal: never in a repo file."),
    _s("test_run_never_remote", "Load: Repos that stay on this machine", "string", "",
       "Repo folder names (comma separated) whose test and type-check runs stay here, also when a deputy asks to send them. Empty = none. Personal: never written into a repo file."),
    _s("clear_quiet_min", "Context: Wait X min before auto clear (context will be auto saved)", "number", 30,
       "The auto clear waits until no human has typed in that pane for this many minutes. 0 = no wait. Whole number, 0 to 1440.",
       min=0, max=1440),
    _s("context_clear_at", "Context: Clear or compact at (tokens)", "number", 150000,
       "A manager or CEO session saves its state, then clears or compacts itself at this many tokens of context, or when its task closes. 0 = off. Whole number, 0 to 1000000.",
       min=0, max=1000000),
    _s("manager_idle_close", "Context: Close idle main manager when have CEO", "boolean", True,
       "With a live CEO and this repo in its ceo_repos: an idle main manager (nothing open, state saved, no human typing) closes itself; the CEO reopens it on demand. No CEO: nothing changes."),
    _s("watch_quiet_min", "Housekeep: Flag a task stuck after (min)", "number", 15,
       "Minutes a running task's state file may stay unchanged before the board flags it as not confirmed. 1 to 240.",
       min=1, max=240),
    _s("housekeep_interval_min", "Housekeep: Clean up every (min)", "number", 120,
       "Minutes between clean-up passes over leftovers. 0 = off. Whole number, 0 to 1440.",
       min=0, max=1440),
    _s("city_port", "City: Port", "number", 4777,
       "Port the agent city listens on, on 127.0.0.1 only. Whole number, 1024 to 65535.",
       min=1024, max=65535),
    _s("city_idle_min", "City: Close when unused (min)", "number", 30,
       "Minutes the agent city keeps running with no browser open, then it closes by itself. 1 to 240.",
       min=1, max=240),
    _s("ceo_watch_min", "CEO: Watch every (min)", "number", 5,
       "Minutes between the CEO watch sweeps (a plain background script, no LLM call). 0 = off. Whole number, 0 to 240.",
       min=0, max=240),
]

CONSTANTS = {
    "stage_brief": 1, "stage_register": 1, "stage_mock": 4, "stage_tests": 20,
    "stage_workers": 40, "stage_verify": 15, "stage_push": 2, "stage_report": 2,
    "stage_e2e": 10, "stage_merge": 5, "board_watch_sec": 60, "progress_eta_min_pct": 20,
    "statusline_refresh_sec": 60, "city_governor_wait_sec": 60, "estimate_target_pct": 50,
    "gate_big_diff_commits": 100, "estimate_bias_min": 5, "estimate_big_min": 120,
    "estimate_suspect_work_min": 480, "estimate_shared_rows": 3, "estimate_shared_work_min": 60,
    "estimate_shared_gap_min": 3, "state_keep_hours": 24, "watch_idle_cap_hours": 24, "watch_unheard_min": 5,
    "state_warn_lines": 300, "state_header_lines": 40, "state_trim_auto": "on",
    "compact_clear_at": 2, "compact_clear_check_sec": 30, "cleanup_days": 14,
    "docs_keep": "", "owner_order_hours": 24, "owner_order_min_chars": 20,
    "check_budget_s": 60, "unused_pane_min": 30,
    "nightly_hour": 22, "light_test_s": 120, "light_test_mb": 1024, "verify_box_min": 15,
    "share_net_timeout_s": 15, "share_offline_min": 5, "ceo_watch_silent_min": 90, "ceo_question_unshown_min": 30,
    "cleanup_group_rows": 50, "cleanup_progress_files": 500, "cleanup_progress_s": 10,   # cleanup-doc-folders
}

BY_KEY = {s["key"]: s for s in SETTINGS}
HELPER_ROLES = ("fast_lane_deputy", "merge_deputy", "worker", "interior_designer")   # city-office: the designer is a helper
# helper-model-apply: the ONE map of a plugin agent type to the setting that fixes its model and effort. The Agent
# hook (agent_guard.py) applies it at launch; a type that should follow another setting is a one-line change here.
AGENT_MODEL_SETTING = {
    "worker": "helper_model", "fast-lane-deputy": "helper_model", "merge-deputy": "helper_model",
    "check-deputy": "helper_model", "interior-designer": "helper_model",
    "design-architect": "helper_model", "design-brief": "helper_model", "design-examples": "helper_model",
    "design-mock": "helper_model",
    "reviewer": "reviewer_model",
}
DECIDER_KEYS = ("main_manager", "task_manager", "reviewer_model")
RETIRED_KEYS = ("max_agents", "heavy_test_slots")   # gone settings: an old value is ignored, never moved, never said
ROLE_KEYS = ["main_manager", "fast_lane_deputy", "merge_deputy", "task_manager", "worker", "interior_designer"]

ROLE_VALUE_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9.\-]*)(?:\[1m\])?:(low|medium|high|xhigh|max)$")
LANGUAGE_RE = re.compile(r"^[a-z]{2}(-[a-z]{2})?$")
MODEL_FAMILIES = ("opus", "sonnet", "haiku", "fable")
FLOOR_MESSAGE = ("A deciding role must run Opus 5.5 or above, or any Fable, "
                 "at effort medium or above.")
_OPUS_RE = re.compile(r"^opus-(\d+)(?:[.-](\d{1,2})(?!\d))?(?:[-.].*)?$")
TRUE_WORDS = ("true", "on", "yes", "1")
FALSE_WORDS = ("false", "off", "no", "0")


def user_config():
    """The plugin.json userConfig object, built from SETTINGS (same order)."""
    out = {}
    for s in SETTINGS:
        field = {"type": s["type"], "title": s["title"], "description": s["description"]}
        for name in ("options", "min", "max"):
            if name in s:
                field[name] = s[name]
        field["default"] = s["default"]
        out[s["key"]] = field
    return out


def text(value):
    """on/off for a bool, str() for the rest."""
    if isinstance(value, bool):
        return "on" if value else "off"
    return str(value)


def _wire(value):
    """A value as the string `claude plugin configure --values-stdin` takes."""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def config_dir(env=None):
    env = os.environ if env is None else env
    return env.get("CLAUDE_CONFIG_DIR") or os.path.join(env.get("HOME") or os.path.expanduser("~"), ".claude")


def display_path(path):
    """PATH as ~/<rest> when it is under $HOME, else unchanged."""
    try:
        home = os.path.expanduser("~").rstrip("/")
        if home and path.startswith(home + "/"):
            return "~/" + path[len(home) + 1:]
    except Exception:
        pass
    return path


# ------------------------------------------------------------------ checks

def _strip_context_suffix(name):
    """Drop a trailing "[1m]" (the 1M context marker) from a model name."""
    return name[:-4] if name.endswith("[1m]") else name


def _validate_role(value):
    if not isinstance(value, str) or not ROLE_VALUE_RE.match(value):
        return "Must look like model-name:effort, effort one of low, medium, high, xhigh, max."
    return None


def _meets_model_floor(model):
    """True for any Fable, the opus alias, or Opus 5.5 and above."""
    model = _strip_context_suffix(model)
    name = model[7:] if model.startswith("claude-") else model
    if name == "fable" or name.startswith("fable-") or name == "opus":
        return True
    match = _OPUS_RE.match(name)
    if not match:
        return False
    minor = int(match.group(2)) if match.group(2) else 0
    return (int(match.group(1)), minor) >= (5, 5)


def _validate_decider(value):
    message = _validate_role(value)
    if message:
        return message
    model, effort = value.rsplit(":", 1)
    if not _meets_model_floor(model) or effort == "low":
        return FLOOR_MESSAGE
    return None


def _validate_picker(setting, value):
    if value not in setting["options"]:
        return "Must be one of: " + ", ".join(setting["options"]) + "."
    return None


def _validate_language(value):
    if not isinstance(value, str) or not LANGUAGE_RE.match(value):
        return "Must be a 2-letter lowercase language code, optionally with a region, e.g. en, zh, en-us."
    return None


def _validate_globs(value):
    if not isinstance(value, str):
        return "Must be comma-separated globs."
    if value.strip() == "":
        return None
    for item in value.split(","):
        item = item.strip()
        if not item:
            return "Empty item. Use comma-separated globs, no empty item."
        if re.search(r"\s", item):
            return "No white space inside a glob: %s" % item
        if item.startswith("/"):
            return "A glob must not start with /: %s" % item
        if ".." in item.split("/"):
            return "A glob must not hold a .. part: %s" % item
    return None


def _split_globs(value):
    """(good items, [(bad item, why)]) of a comma-separated glob list: one bad item leaves only itself out."""
    good, bad = [], []
    for item in value.split(","):
        item = item.strip()
        why = _validate_globs(item) if item else "Empty item."
        if why:
            bad.append((item, why))
        else:
            good.append(item)
    return good, bad


def _to_number(value):
    """int from an int, a whole float or digits text; else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and re.match(r"^-?\d+$", value.strip()):
        return int(value.strip())
    return None


def _to_bool(value):
    if isinstance(value, bool):
        return value
    word = value.strip().lower() if isinstance(value, str) else None
    if word in TRUE_WORDS:
        return True
    if word in FALSE_WORDS:
        return False
    return None


def _number_problem(setting, value):
    number = _to_number(value)
    low, high = setting["min"], setting["max"]
    if number is None:
        return "Must be a whole number, %d to %d." % (low, high)
    if number < low or number > high:
        return "out of range %d-%d" % (low, high)
    return None


def _string_problem(key, value):
    setting = BY_KEY.get(key)
    if key in DECIDER_KEYS:
        return _validate_decider(value)
    if key in ("helper_model",) + HELPER_ROLES:
        return _validate_role(value)
    if key == "language":
        return _validate_language(value)
    if key in REPO_KEYS:
        return _validate_globs(value)
    if setting is not None and "options" in setting:
        return _validate_picker(setting, value)
    return None


def validate_value(key, value):
    """None when VALUE is allowed for KEY, else the reason. Keys without a rule pass."""
    setting = BY_KEY.get(key)
    if setting is not None and setting["type"] == "number":
        return _number_problem(setting, value)
    if setting is not None and setting["type"] == "boolean":
        return None if _to_bool(value) is not None else "Must be true or false."
    if key in CONSTANTS:
        return None
    return _string_problem(key, value)


def _check(setting, raw):
    """(value, None) when RAW fits SETTING, else (None, reason)."""
    key = setting["key"]
    why = validate_value(key, raw)
    if why:
        return None, why
    if setting["type"] == "number":
        return _to_number(raw), None
    if setting["type"] == "boolean":
        return _to_bool(raw), None
    return raw, None


# ------------------------------------------------------------------ reading

def _read_options(env):
    """(options dict, problem line or None) from settings.json. Never raises."""
    path = os.path.join(config_dir(env), "settings.json")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {}, None
    except Exception:
        return {}, "SETTINGS: %s cannot be read as JSON, defaults used" % display_path(path)
    try:
        options = data["pluginConfigs"][PLUGIN_ID]["options"]
    except Exception:
        return {}, None
    return (options, None) if isinstance(options, dict) else ({}, None)


SECRET_KEY_RE = re.compile(r"secret|token|passw|credential|api_?key|private", re.I)


def _read_options_at(path):
    """The auto-pipeline options of one settings.json, read only; {} on any problem."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            options = json.load(fh)["pluginConfigs"][PLUGIN_ID]["options"]
    except Exception:
        return {}
    return options if isinstance(options, dict) else {}


STAMP_FILE = "auto-pipeline-sync.json"


def _shared(key):
    """True when KEY is a known setting that the root shares: never a secret-like name."""
    return key in BY_KEY and not SECRET_KEY_RE.search(key)


def root_dir(env=None):
    """The user-level config dir under HOME, the one shared root of the settings; None when this env has no HOME to name it (a bare test env)."""
    env = os.environ if env is None else env
    home = env.get("HOME") or (os.path.expanduser("~") if env is os.environ else "")
    return os.path.join(home, ".claude") if home else None


def _root_path(env):
    """settings.json of the root, or None: this config dir IS the root (Terminal), is not an Orca profile home
    (<...>/claude-profiles/<id>/home: a plain or test config dir reads its own Configure only and never writes
    the root), or there is no root."""
    root = root_dir(env)
    if not root:
        return None
    try:
        cur = os.path.realpath(config_dir(env))
        if cur == os.path.realpath(root):
            return None
        if os.path.basename(cur) != "home" or os.path.basename(os.path.dirname(os.path.dirname(cur))) != "claude-profiles":
            return None
    except Exception:
        return None
    return os.path.join(root, "settings.json")


HIST_KEEP = 5


def _now():
    """The plugin's clock: the time it first sees a changed value (a test sets it)."""
    import time
    return time.time()


def _read_stamp(env):
    """This profile's sync stamp: synced {key: value last synced}, seen {key: {v, t}} (a changed value and the time
    the plugin first saw it), hist {key: [past synced values]}, seen_root {key: root value this profile last saw}.
    Each part is {} on any problem."""
    out = {"synced": {}, "seen": {}, "hist": {}, "seen_root": {}}
    try:
        with open(os.path.join(config_dir(env), STAMP_FILE), "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        return out
    if isinstance(data, dict):
        for part in out:
            if isinstance(data.get(part), dict):
                out[part] = data[part]
    return out


def _hist(hist, key):
    value = hist.get(key) if isinstance(hist, dict) else None
    return value if isinstance(value, list) else []


def _remember(hist, key, value):
    """HIST with VALUE appended to the key's past values (no repeat), the newest HIST_KEEP kept."""
    hist[key] = ([v for v in _hist(hist, key) if v != value] + [value])[-HIST_KEEP:]


def _write_json_atomic(path, data):
    """None on success, else the error class name. Symlink-safe (the target is rewritten, the link stays), atomic."""
    target = os.path.realpath(path)
    tmp = "%s.%d.tmp" % (target, os.getpid())
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        try:
            shutil.copymode(target, tmp)
        except OSError:
            pass
        os.replace(tmp, target)
    except Exception as exc:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return exc.__class__.__name__
    return None


ROOT_TIMES_FILE = "auto-pipeline-root-sync.json"
ROOT_LOCK_FILE = "auto-pipeline-root-sync.lock"
LOCK_WAIT_SEC = 5.0


def _mtime(path):
    try:
        return os.path.getmtime(os.path.realpath(path))
    except OSError:
        return 0.0


def _root_times(root_dir_path):
    """({key: {v, t, by}}, {key: [past root values]}) from the root's sync record: when each key was last written
    into the root by a sync, by which profile, and what it held before. ({}, {}) on any problem."""
    try:
        with open(os.path.join(root_dir_path, ROOT_TIMES_FILE), "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        return {}, {}
    times = data.get("times") if isinstance(data, dict) else None
    hist = data.get("hist") if isinstance(data, dict) else None
    return (times if isinstance(times, dict) else {}), (hist if isinstance(hist, dict) else {})


def _root_changed_at(key, root, times, root_mtime):
    """When KEY last changed in the root: the sync record's time while the root still holds that value, else the root
    file's mtime (someone edited it since)."""
    rec = times.get(key)
    if isinstance(rec, dict) and rec.get("v") == root.get(key) and isinstance(rec.get("t"), (int, float)):
        return rec["t"]
    return root_mtime


def _decide(env, options, root, times, rhist, root_mtime, now):
    """(wins {key: (raw, first seen)}, losers [(key, raw, root raw)], seen {key: {v, t}}, restored [keys held]).
    Only a shared, valid profile value that differs from this profile's stamp counts. Its change time is the time the
    plugin FIRST SAW it differ (kept in the stamp), never the file's mtime. It wins when the root lacks the key, or
    when the profile is stamped for the key and it was first seen strictly after the root's last change of the key
    (a revert to an old value is a change like any other). A tie keeps the root. The one exception is a RESTORE:
    2 or more stamped keys changed at once and every one equals a value from its own history (this profile's or the
    root's), i.e. the whole file went back to an older copy: all of them are held (RESTORED = those keys). A key the
    profile lacks is never here: a wipe is not a deletion."""
    stamp = _read_stamp(env)
    changed = [k for k, raw in options.items()
               if _shared(k) and _check(BY_KEY[k], _upgraded(k, raw))[1] is None
               and k in stamp["synced"] and raw != stamp["synced"][k]]
    restored = len(changed) >= 2 and all(
        options[k] in _hist(stamp["hist"], k) or options[k] in _hist(rhist, k) for k in changed)
    wins, losers, seen = {}, [], {}
    for key, raw in options.items():
        if not _shared(key) or _check(BY_KEY[key], _upgraded(key, raw))[1] is not None:
            continue
        if key in stamp["synced"] and raw == stamp["synced"][key]:
            continue
        rec = stamp["seen"].get(key)
        t = now
        if isinstance(rec, dict) and rec.get("v") == raw and isinstance(rec.get("t"), (int, float)):
            t = rec["t"]
        seen[key] = {"v": raw, "t": t}
        if key not in root:
            if not (restored and key in changed):
                wins[key] = (raw, t)
        elif root[key] != raw:
            if key in stamp["synced"] and not restored and t > _root_changed_at(key, root, times, root_mtime):
                wins[key] = (raw, t)
            else:
                losers.append((key, raw, root[key]))
    return wins, losers, seen, (changed if restored else [])


def _root_view(root_path):
    """(root options, times, past root values, root mtime) of the root; read only."""
    times, rhist = _root_times(os.path.dirname(root_path))
    return _read_options_at(root_path), times, rhist, _mtime(root_path)


def _lock_root(dir_path):
    """An exclusive flock on the lock file next to the root, waiting at most LOCK_WAIT_SEC; the fd, or None."""
    try:
        import fcntl
        import time
        fd = os.open(os.path.join(dir_path, ROOT_LOCK_FILE), os.O_RDWR | os.O_CREAT, 0o600)
    except Exception:
        return None
    deadline = time.time() + LOCK_WAIT_SEC
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except Exception:
            if time.time() >= deadline:
                try:
                    os.close(fd)
                except OSError:
                    pass
                return None
            time.sleep(0.05)


def _unlock_root(fd):
    try:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_UN)
    except Exception:
        pass
    try:
        os.close(fd)
    except OSError:
        pass


def _profile_id8(env):
    cur = os.path.realpath(config_dir(env))
    name = os.path.basename(os.path.dirname(cur)) if os.path.basename(cur) == "home" else os.path.basename(cur)
    return name[:8]


def _load_root(root_path):
    """The root file's JSON dict ({} when it does not exist yet), or None when it cannot be used."""
    try:
        with open(root_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except FileNotFoundError:
        return {} if os.path.isdir(os.path.dirname(root_path)) else None
    except Exception:
        return None


def _told_lines(env, root, times, wins, stamp):
    """One line per root value that another profile (or a hand edit) changed since this profile last saw it."""
    me = _profile_id8(env)
    lines = []
    for key, val in root.items():
        if not _shared(key) or key in wins or key not in stamp["seen_root"] or stamp["seen_root"][key] == val:
            continue
        rec = times.get(key)
        by = rec.get("by") if isinstance(rec, dict) and rec.get("v") == val else None
        if by == me:
            continue
        lines.append("SETTINGS: %s changed to %s %s (was %s here)"
                     % (key, text(val), ("by profile " + str(by)) if by else "in ~/.claude", text(stamp["seen_root"][key])))
    return lines


def _write_stamp(env, stamp, options, root_after, seen, ack):
    """Write this profile's stamp: the values seen, what is acknowledged (synced) when ACK, and the root values seen."""
    new = {part: dict(stamp[part]) for part in stamp}
    new["seen"] = {k: v for k, v in seen.items()}
    if ack:
        for k, v in options.items():
            if _shared(k):
                if k in new["synced"] and new["synced"][k] != v:
                    _remember(new["hist"], k, new["synced"][k])
                new["synced"][k] = v
        new["seen"] = {}
    new["seen_root"] = {k: v for k, v in root_after.items() if _shared(k)}
    if new != stamp:
        _write_json_atomic(os.path.join(config_dir(env), STAMP_FILE), new)


def sync_root(env=None):
    """Copy the profile Configure values that changed since the last sync into the root when they are the newest
    change (first seen after the root's last change of the key, not a stale old value; a tie keeps the root), under a
    lock next to the root, then stamp the profile. Only auto-pipeline options are written; every other key is kept.
    Never deletes a root key, never writes the profile's settings.json. A profile value that differs and loses is
    said once; a root value another profile changed is told to this profile. Returns the lines. Never raises."""
    try:
        env = dict(os.environ if env is None else env)
        root_path = _root_path(env)
        if not root_path:
            return []
        options, problem = _read_options(env)
        if problem or not options:
            return []
        if _load_root(root_path) is None:
            return []
        now = _now()
        stamp = _read_stamp(env)
        root, times, rhist, rmt = _root_view(root_path)
        wins, losers, seen, restored = _decide(env, options, root, times, rhist, rmt, now)
        lines = []
        root_after = dict(root)
        if wins:
            fd = _lock_root(os.path.dirname(root_path))
            if fd is None:
                _write_stamp(env, stamp, options, root_after, seen, False)   # first seen is kept for the next try
                return ["SETTINGS: ~/.claude is locked by another session (or cannot be locked), sync skipped, "
                        "profile values kept"]
            try:
                data = _load_root(root_path)       # read again under the lock: nothing another session wrote is lost
                if data is None:
                    return []
                root, times, rhist, rmt = _root_view(root_path)
                wins, losers, seen, restored = _decide(env, options, root, times, rhist, rmt, now)
                lines += _told_lines(env, root, times, wins, stamp)
                root_after = dict(root)
                if wins:
                    configs = data.setdefault("pluginConfigs", {})
                    plugin = configs.get(PLUGIN_ID) if isinstance(configs, dict) else None
                    if not isinstance(configs, dict) or (plugin is not None and not isinstance(plugin, dict)):
                        return []
                    plugin = configs.setdefault(PLUGIN_ID, {})
                    opts = plugin.get("options")
                    if not isinstance(opts, dict):
                        opts = plugin["options"] = {}
                    for k, (v, _t) in wins.items():
                        if k in opts:
                            _remember(rhist, k, opts[k])
                    opts.update({k: v for k, (v, _t) in wins.items()})
                    failed = _write_json_atomic(root_path, data)
                    if failed:
                        return ["SETTINGS: %s cannot be written (%s), profile values kept"
                                % (display_path(root_path), failed)]
                    root_after.update({k: v for k, (v, _t) in wins.items()})
                    who = _profile_id8(env)
                    new_times = dict(times)
                    for k, (v, t) in wins.items():
                        new_times[k] = {"v": v, "t": t, "by": who}
                    side = os.path.join(os.path.dirname(root_path), ROOT_TIMES_FILE)
                    failed = _write_json_atomic(side, {"times": new_times, "hist": rhist})
                    lines += ["SETTINGS: synced %s from profile %s to ~/.claude" % (k, who) for k in wins]
                    if failed:
                        lines.append("SETTINGS: %s cannot be written (%s), change times not recorded"
                                     % (display_path(side), failed))
            finally:
                _unlock_root(fd)
        else:
            lines += _told_lines(env, root, times, wins, stamp)
        who = _profile_id8(env)
        held = [(k, root_after[k]) for k in restored if k in root_after and root_after[k] != options[k]]
        local = [(k, options[k]) for k in restored if k not in root_after]
        if local:
            lines.append("SETTINGS: profile %s looks restored from an older copy: these values were NOT synced and stay "
                         "in this profile only (%s). To share one, run: %s take <key>"
                         % (who, ", ".join("%s=%s" % (k, text(v)) for k, v in local), _settings_script()))
        if held:
            lines.append("SETTINGS: profile %s looks restored from an older copy (%d keys went back at once): these "
                         "values were NOT synced and this profile now uses the ~/.claude values (%s). To keep one of "
                         "them, run: %s take <key>"
                         % (who, len(restored), ", ".join("%s=%s" % (k, text(v)) for k, v in held), _settings_script()))
        lines += ["SETTINGS: %s in profile %s is %s, root ~/.claude has %s (root kept)"
                  % (k, who, text(v), text(r)) for k, v, r in losers if k not in restored]
        _write_stamp(env, stamp, options, root_after, seen, True)
        return lines
    except Exception:
        return []


def _settings_script():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-settings.sh")


def take_root(keys, env=None):
    """Copy this profile's current value of each of KEYS to the root under the lock and record it as the newest
    change (the way to keep a value a restore hold left out). Refuses an unknown or secret-like key, a key
    this profile has no valid value for. Returns the lines. Never raises."""
    try:
        env = dict(os.environ if env is None else env)
        keys = [k for k in keys if k]
        if not keys:
            return ["SETTINGS: take needs a setting name"]
        for k in keys:
            if not _shared(k):
                return ["SETTINGS: %s cannot be taken (unknown or secret setting)" % k]
        root_path = _root_path(env)
        options, problem = _read_options(env)
        if not root_path or problem or _load_root(root_path) is None:
            return ["SETTINGS: ~/.claude settings cannot be used, nothing taken"]
        for k in keys:
            if k not in options or _check(BY_KEY[k], _upgraded(k, options[k]))[1] is not None:
                return ["SETTINGS: profile %s has no valid value for %s, nothing taken" % (_profile_id8(env), k)]
        fd = _lock_root(os.path.dirname(root_path))
        if fd is None:
            return ["SETTINGS: ~/.claude is locked by another session (or cannot be locked), nothing taken"]
        try:
            data = _load_root(root_path)
            if data is None:
                return ["SETTINGS: ~/.claude settings cannot be used, nothing taken"]
            root, times, rhist, _m = _root_view(root_path)
            configs = data.setdefault("pluginConfigs", {})
            plugin = configs.get(PLUGIN_ID) if isinstance(configs, dict) else None
            if not isinstance(configs, dict) or (plugin is not None and not isinstance(plugin, dict)):
                return ["SETTINGS: ~/.claude settings cannot be used, nothing taken"]
            plugin = configs.setdefault(PLUGIN_ID, {})
            opts = plugin.get("options")
            if not isinstance(opts, dict):
                opts = plugin["options"] = {}
            now, who = _now(), _profile_id8(env)
            new_times = dict(times)
            for k in keys:
                if k in opts and opts[k] != options[k]:
                    _remember(rhist, k, opts[k])
                opts[k] = options[k]
                new_times[k] = {"v": options[k], "t": now, "by": who}
            failed = _write_json_atomic(root_path, data)
            if failed:
                return ["SETTINGS: %s cannot be written (%s), nothing taken" % (display_path(root_path), failed)]
            side = os.path.join(os.path.dirname(root_path), ROOT_TIMES_FILE)
            times_failed = _write_json_atomic(side, {"times": new_times, "hist": rhist})
            stamp = _read_stamp(env)
            new = {part: dict(stamp[part]) for part in stamp}
            for k in keys:
                new["synced"][k] = options[k]
                new["seen"].pop(k, None)
                new["seen_root"][k] = options[k]
            if new != stamp:
                _write_json_atomic(os.path.join(config_dir(env), STAMP_FILE), new)
        finally:
            _unlock_root(fd)
        out = ["SETTINGS: %s taken from profile %s to ~/.claude" % (k, who) for k in keys]
        if times_failed:
            out.append("SETTINGS: %s cannot be written (%s), change times not recorded"
                       % (display_path(side), times_failed))
        return out
    except Exception:
        return ["SETTINGS: take failed, nothing changed"]


def _cmd_take(keys):
    """Print take_root's lines; exit 1 unless every key was taken."""
    import sys
    lines = take_root(keys)
    for line in lines:
        sys.stdout.write(line + "\n")
    return 0 if lines and all(" taken from profile " in l or "change times not recorded" in l for l in lines) else 1


def _upgraded(key, raw):
    """RAW as the 5.6 value when it is exactly an old plugin-shipped model value of a model key, else RAW."""
    if key in UPGRADE_KEYS and isinstance(raw, str) and raw in MODEL_UPGRADES:
        if raw.startswith("sonnet-") and key != "helper_model":
            return raw   # Sonnet was never a pick of a deciding role: that value is custom, and stays refused
        return MODEL_UPGRADES[raw]
    return raw


def upgrade_models(env=None):
    """Rewrite the old plugin-shipped model values in this profile's settings.json to the 5.6 ones. Only a model key
    whose stored value is exactly an old pick or old default; every other key and value stays. Atomic write.
    Returns the lines to print: one per change, or the problem line when the JSON cannot be read. Never raises."""
    env = dict(os.environ if env is None else env)
    path = os.path.join(config_dir(env), "settings.json")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return []
    except Exception:
        return ["SETTINGS: %s cannot be read as JSON, defaults used" % display_path(path)]
    try:
        options = data["pluginConfigs"][PLUGIN_ID]["options"]
    except Exception:
        return []
    if not isinstance(options, dict):
        return []
    lines = []
    for key in UPGRADE_KEYS:
        old = options.get(key)
        if isinstance(old, str) and _upgraded(key, old) != old:
            options[key] = _upgraded(key, old)
            lines.append("SETTINGS: %s %s -> %s (old plugin default, upgraded)" % (key, old, options[key]))
    if not lines:
        return []
    failed = _write_json_atomic(path, data)
    if failed:
        return ["SETTINGS: %s cannot be written (%s), old model values kept" % (display_path(path), failed)]
    return lines


def _resolve(key, env):
    """(value, source) for KEY. KeyError for an unknown key."""
    env = os.environ if env is None else env
    if key in CONSTANTS:
        return CONSTANTS[key], "constant"
    if key in HELPER_ROLES:
        key = "helper_model"
    setting = BY_KEY[key]
    options, _ = _read_options(env)
    root_path = _root_path(env) if _shared(key) else None
    root, times, rhist, rmt = _root_view(root_path) if root_path else ({}, {}, {}, 0.0)
    # a profile value changed since the last sync and newer than the root's wins; else the root; else this profile
    if root_path and key in _decide(env, options, root, times, rhist, rmt, _now())[0]:
        return _check(setting, _upgraded(key, options[key]))[0], "Configure"
    if key in root:
        value, why = _check(setting, _upgraded(key, root[key]))
        if why is None:
            return value, "~/.claude"
    if key in options:
        value, why = _check(setting, _upgraded(key, options[key]))
        if why is None:
            return value, "Configure"
    raw = env.get("CLAUDE_PLUGIN_OPTION_" + key.upper())
    if raw:
        value, why = _check(setting, _upgraded(key, raw))
        if why is None:
            return value, "env"
    return setting["default"], "default"


def extra_machines(env=None):
    """The other remote machines (0..N entries as typed, in order, no repeats): `<name>`, `ssh:<alias>` or `orca:<name>`
    (agent_remote.py finds the route)."""
    names = []
    for item in str(get("extra_machines", env) or "").replace("\n", ",").split(","):
        if item.strip() and item.strip() not in names:
            names.append(item.strip())
    return names


def get(key, env=None):
    """The value of KEY: Configure, else the env, else the default. KeyError if unknown."""
    return _resolve(key, env)[0]


def source(key, env=None):
    """Where get() found KEY: Configure, env, default or constant."""
    return _resolve(key, env)[1]


def _warning(setting, raw, why):
    key = setting["key"]
    phrase = "is " + why if why.startswith("out of range") else "is not valid (%s)" % why
    return "SETTINGS: %s=%s %s, default %s used" % (key, raw, phrase, text(setting["default"]))


def warnings(env=None):
    """The SETTINGS lines: a read problem, and one line per stored value that failed its check."""
    env = os.environ if env is None else env
    options, problem = _read_options(env)
    lines = [problem] if problem else []
    for setting in SETTINGS:
        if setting["key"] in options:
            _, why = _check(setting, options[setting["key"]])
            if why:
                lines.append(_warning(setting, options[setting["key"]], why))
    return lines


# ------------------------------------------------------------------ repo file

def repo_paths(project_root):
    """(dict, warnings) from <project root>/agent_repo.conf: level3_paths and level4_paths.
    A missing file or key is not in the dict; a bad glob list is left out with one warning.
    Never raises."""
    found, notes = {}, []
    try:
        with open(os.path.join(project_root, REPO_FILE), "r", encoding="utf-8") as fh:
            values = _parse_old(fh.read())
    except Exception:
        return found, notes
    for key in REPO_KEYS:
        if key not in values:
            continue
        why = _validate_globs(values[key])
        if why:
            notes.append("SETTINGS: %s=%s in %s is not valid (%s), left out" % (key, values[key], REPO_FILE, why))
        else:
            found[key] = values[key]
    return found, notes


DESIGN_SLOTS = ("brief", "examples", "mock", "domain", "architect")


def design_keys(project_root):
    """([(slot, agent name)], [bad key]) from the design.<slot> keys of <project root>/agent_repo.conf, in file
    order (the last value of a repeated key wins, an empty value is kept as ""). A bad key is any design.* key
    that is not one of the 5 DESIGN_SLOTS. Never raises."""
    slots, bad = {}, []
    try:
        with open(os.path.join(project_root, REPO_FILE), "r", encoding="utf-8") as fh:
            body = fh.read()
    except Exception:
        return [], bad
    for line in body.splitlines():
        if line.strip().startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if not key.startswith("design."):
            continue
        slot = key[7:]
        if slot in DESIGN_SLOTS:
            slots[slot] = value
        elif key not in bad:
            bad.append(key)
    return [(s, slots[s]) for s in DESIGN_SLOTS if s in slots], bad


BROAD_GLOBS = ("*", "**", "**/*", "*/**")


def not_db_too_broad(item):
    """True when a not_db_paths item has no folder, or a wildcard (* ? [) in its first path part: it would hide every migration."""
    return item in BROAD_GLOBS or "/" not in item or any(c in item.split("/", 1)[0] for c in "*?[")


REPO_V1_SINGLE = ("version", "production_branch", "prerelease_branch", "core_paths", "guard_tests", "build_cmd", "related_cmd", "related_scope", "full_cmd",
                  "test_config", "data_scripts", "real_data", "build_seconds", "guard_seconds", "build_mb",
                  "full_run_where", "release_full_run", "test_run_remote", "serial_keys", "nightly_auto", "api_paths", "ui_paths", "contract_paths", "rule_docs", "ui_standard", "review_docs", "doc_folders", "kept_docs", "registry_files", "not_db_paths", "protect_branches", "deploy_branch", "db_copy", "db_runbook", "ceo_repos", "ceo_github_repos", "ceo_publish", "ceo_always", "privacy_allow", "child_repos", "parent_repo", "managed_repos")
DB_COPY_OK = re.compile(r"^[A-Za-z0-9_.-]+$")       # db_copy: a name or an env var NAME
DB_RUNBOOK_OK = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./ -]*$")   # db_runbook: a relative path
REPO_V1_GLOBS = ("core_paths", "test_config", "data_scripts", "api_paths", "ui_paths", "contract_paths", "rule_docs", "ui_standard", "doc_folders", "kept_docs",
                 "registry_files", "not_db_paths")


def review_doc_ok(doc):
    """False for a review_docs doc that is absolute, has a .. part or has .secrets as a part."""
    parts = doc.replace("\\", "/").split("/")
    return not (doc.startswith(("/", "~")) or ".." in parts or ".secrets" in parts or (len(doc) > 1 and doc[1] == ":"))


def conf_file(project_root):
    """The agent_repo.conf to read for PROJECT_ROOT: its own; with none, for a repo the hub named by CLAUDE_PROJECT_DIR
    manages (hub-repo-mode), <hub>/managed/<name>.conf when that exists. Never raises."""
    own = os.path.join(project_root, REPO_FILE)
    if os.path.isfile(own):
        return own
    try:
        pd = os.environ.get("CLAUDE_PROJECT_DIR", "")
        if pd and os.path.isfile(os.path.join(pd, REPO_FILE)):
            import agent_child
            hub, name = agent_child.hub_of(project_root, pd)
            alt = os.path.join(hub, "managed", name + ".conf") if hub else ""
            if alt and os.path.isfile(alt):
                return alt
    except Exception:
        pass
    return own


def repo_conf(project_root):
    """(dict, warnings) from <project root>/agent_repo.conf v1. Single keys: core_paths, guard_tests,
    build_cmd, related_cmd, full_cmd, test_config, data_scripts, real_data, build_seconds, guard_seconds, api_paths, ui_paths (globs; SECURITY and CONTRACT CHECK), contract_paths (globs; the surface shared with a parent or child repo: a diff touching one plans CONTRACT CHECK), rule_docs (globs; the doc set of build-rules), doc_folders (folders or globs of the repo's own docs; clean-up never lists them), kept_docs (the same, the doc set the repo rules require; shown as kept (repo rule)), not_db_paths (globs; paths that are never a DB migration or schema, whatever their name), protect_branches (branch globs the clean-up never deletes, on top of its built-in list), deploy_branch (the one branch a host deploys from; clean-up never deletes it), db_copy (name or env var NAME of the data copy DB CHECK dry-runs on; never a secret value) and db_runbook (relative path of the migration runbook), registry_files (globs; a data file of the repo's tests that is no test config: it plans its own related tests, never every module or a sign), ui_standard (path of the UI standard doc), review_docs (<globs or fact name>:<docs>[;...]; the rule docs a reviewer opens for a diff touching the globs), production_branch (optional; missing = the repo default branch), child_repos (<name>:<abs path>[,...]; parent side) and parent_repo (<abs path>; child side) of a child repo: plain text, see agent_child.py; ceo_github_repos (<owner>/<name>[,...]; the repos the CEO of a cloud session hands work to) and ceo_publish (auto = that CEO publishes finished work by itself, the owner's standing yes; else it asks): plain text, see agent_ceo_cloud.py
    (the last value of a repeated key wins). "groups": [(module, command)] from group.<module>=, in file
    order. Old level3_paths and level4_paths are read as core paths (joined into core_paths). A bad glob
    list is left out with one warning. Never raises."""
    found, notes, groups, old, test_groups = {}, [], [], [], []
    try:
        with open(conf_file(project_root), "r", encoding="utf-8") as fh:
            body = fh.read()
    except Exception:
        return {"groups": groups, "weights": {}, "design": {}}, notes
    values = {}
    weights = {}
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if key.startswith("group.") and len(key) > 6:
            groups.append((key[6:], value))
        elif key.startswith("weight.") and len(key) > 7:
            weights[key[7:]] = value
        elif key.startswith("test_group_") and ":" in value:   # test_group_<name>=<test files> : <paths> (city-tests-when-needed)
            files, _, paths = value.partition(":")
            test_groups.append((key[11:], [i.strip() for i in files.split(",") if i.strip()],
                                [i.strip() for i in paths.split(",") if i.strip()]))
        else:
            values[key] = value
    for key in REPO_V1_SINGLE + REPO_KEYS:
        if key not in values:
            continue
        if key in REPO_V1_GLOBS and not values[key].strip():
            continue   # an empty list is none, never an "Empty item" warning
        if key in ("prerelease_branch", "production_branch", "deploy_branch") and not valid_branch_name(values[key]):
            notes.append("SETTINGS: %s=%s in %s is not a valid branch name, left out" % (key, values[key], REPO_FILE))
            continue
        if key in ("db_copy", "db_runbook"):   # a name or a path, never a connection string or a secret value (R2); the value is never echoed
            if not (DB_COPY_OK if key == "db_copy" else DB_RUNBOOK_OK).match(values[key]) or ".." in values[key]:
                notes.append("SETTINGS: %s in %s is not valid (a %s only, never a connection string or secret), left out"
                             % (key, REPO_FILE, "name or env var name" if key == "db_copy" else "relative path"))
                continue
        if key == "review_docs":
            good = []
            for item in [i.strip() for i in values[key].split(";") if i.strip()]:
                head, _, docs = item.partition(":")
                keep = []
                for d in [x.strip() for x in docs.split(",") if x.strip()]:
                    if review_doc_ok(d):
                        keep.append(d)
                    else:
                        notes.append("SETTINGS: review_docs doc '%s' left out (outside the repo or secret)" % d)
                if head.strip() and keep:
                    good.append(head.strip() + ":" + ",".join(keep))
                elif not docs.strip() or not head.strip():
                    notes.append("SETTINGS: review_docs entry '%s' in %s is not valid (want <globs>:<docs>), left out" % (item, REPO_FILE))
            values[key] = ";".join(good)
        elif key in ("core_paths", "api_paths", "ui_paths", "contract_paths", "rule_docs", "doc_folders", "kept_docs", "registry_files", "not_db_paths", "protect_branches") or key in REPO_KEYS:   # one bad item never drops the others
            good, bad = _split_globs(values[key])
            if key == "not_db_paths":   # too broad a glob would hide every migration
                bad += [(i, "too broad, name a folder like src/migration/**") for i in good if not_db_too_broad(i)]
                good = [i for i in good if not not_db_too_broad(i)]
            for item, why in bad:
                notes.append("SETTINGS: %s item '%s' in %s is not valid (%s), left out"
                             % (key, item, REPO_FILE, why))
            values[key] = ",".join(good)
        elif key in REPO_V1_GLOBS:
            why = _validate_globs(values[key])
            if why:
                notes.append("SETTINGS: %s=%s in %s is not valid (%s), left out" % (key, values[key], REPO_FILE, why))
                continue
        if key in REPO_KEYS:
            old.append(values[key])
        else:
            found[key] = values[key]
    core = [i.strip() for v in ([found.get("core_paths", "")] + old) for i in v.split(",") if i.strip()]
    if core:
        found["core_paths"] = ",".join(core)
    found["groups"] = groups
    found["test_groups"] = test_groups
    found["weights"] = weights
    found["design"] = dict(design_keys(project_root)[0])
    return found, notes


def paths_hit(globs, path):
    """True when PATH is one of GLOBS: the same file, a file inside a listed folder, or a fnmatch of it."""
    return any(path == g or path.startswith(g.rstrip("/") + "/") or fnmatch.fnmatchcase(path, g) for g in globs)


def groups_left_out(conf, changed):
    """The test file globs of every test_group_<name> fact whose paths the CHANGED paths do not touch (city-tests-when-needed)."""
    out = []
    for _name, files, paths in conf.get("test_groups", []):
        if not any(paths_hit(paths + files, p) for p in changed):   # a changed test file of the group runs too
            out += files
    return out


# ------------------------------------------------------------------ show

def _short(description):
    """The description up to its first sentence end (an 'e.g.' is not one)."""
    keep = description.replace("e.g.", "e\0g\0")
    cut = re.search(r"\.\s", keep)
    return (keep[:cut.start() + 1] if cut else keep).replace("\0", ".")


def _cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ")


def show_lines(env=None):
    """A Markdown table: Group (first row of a group only), Setting, Value (a * when not the default), What it does."""
    rows, last = ["| Group | Setting | Value | What it does |", "| --- | --- | --- | --- |"], None
    for s in SETTINGS:
        group, name = s["title"].split(": ", 1)
        value = get(s["key"], env)
        shown = text(value) + ("" if value == s["default"] else " *")
        rows.append("| %s | %s | %s | %s |" % (_cell(group if group != last else ""), _cell(name),
                                              _cell(shown), _cell(_short(s["description"]))))
        last = group
    return rows + warnings(env) + [CHANGE_LINE, CORE_LINE]


# ------------------------------------------------------------------ set (the agent changes a setting the owner asked for)

def find_setting(name):
    """The setting whose key, full title or title without its group matches NAME (case-insensitive), else None."""
    want = name.strip().lower()
    for s in SETTINGS:
        if want in (s["key"].lower(), s["title"].lower(), s["title"].split(": ", 1)[1].lower()):
            return s
    return None


def closest_titles(name, count=3):
    import difflib
    want = name.strip().lower()
    scored = []
    for s in SETTINGS:
        short = s["title"].split(": ", 1)[1]
        best = max(difflib.SequenceMatcher(None, want, c.lower()).ratio() for c in (s["key"], short))
        scored.append((-best, short))
    return [t for _, t in sorted(scored)[:count]]


def _verify_owner(quote, when, question, repo, env):
    """(typed minute, None) when agent-owner-order.sh verify accepts QUOTE as typed by the owner, else (None, why)."""
    cmd = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-owner-order.sh"), "verify",
           "--repo", repo, "--quote", quote]
    if when:
        cmd += ["--time", when]
    if question:
        cmd += ["--question", question]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, env=dict(env), cwd=repo,
                             stdin=subprocess.DEVNULL, timeout=120)
    except Exception as exc:
        return None, "owner words not verified: %s" % exc.__class__.__name__
    if res.returncode != 0:
        return None, " ".join((res.stdout + " " + res.stderr).split())[:300] or "owner words not verified"
    m = re.match(r"OWNER ORDER verified .+ (\d{4}-\d\d-\d\d \d\d:\d\d)\s*$", res.stdout.split("\n", 1)[0])
    return (m.group(1) if m else "-"), None


def _log_words(key, quote, typed, means, env, repo):
    """Best effort: one OWNER WORDS line in the repo's agent_state.txt. A failure never undoes the change."""
    line = 'OWNER WORDS setting %s: "%s" (typed %s) read as: %s' % (key, quote, typed or "-", means)
    try:
        subprocess.run([os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-file.sh"), "state", "add", line],
                       capture_output=True, text=True, env=dict(env), cwd=repo, stdin=subprocess.DEVNULL, timeout=60)
    except Exception:
        pass


def set_setting(name, value, quote, means, env=None, question=None, when=None, repo=None, verify=None):
    """(True, the one line printed) when the setting was written, else (False, the one-line reason).
    Order: the setting exists, the value fits, the owner's words are verified, claude plugin configure writes it."""
    env = os.environ if env is None else env
    repo = repo or os.getcwd()
    setting = find_setting(name)
    if setting is None:
        return False, "unknown setting: %s; closest: %s" % (name, ", ".join(closest_titles(name)))
    key = setting["key"]
    new, why = _check(setting, value)
    if why:
        return False, why
    if not (quote or "").strip():
        return False, "--owner-quote \"<his words>\" is needed: a setting changes only when the owner asked for it or approved it"
    typed, why = (verify or (lambda q, w, qu, r: _verify_owner(q, w, qu, r, env)))(quote, when, question, repo)
    if why:
        return False, "owner words not verified, nothing written: %s" % why
    old = text(get(key, env))
    failed = _run_configure({key: _wire(new)}, env)
    if failed:
        return False, "configure failed, nothing changed: %s" % failed
    _log_words(key, quote, typed, means or "change setting %s" % key, env, repo)
    return True, "set: %s: %s -> %s (takes effect at the next session start)" % (
        setting["title"].split(": ", 1)[1], old, text(new))


def _cmd_set(args):
    import sys
    pos, opts, i = [], {}, 0
    while i < len(args):
        if args[i] in ("--owner-quote", "--means", "--question", "--time") and i + 1 < len(args):
            opts[args[i]] = args[i + 1]
            i += 2
        else:
            pos.append(args[i])
            i += 1
    if len(pos) != 2:
        sys.stderr.write("usage: agent-settings.sh set <key|title> <value> --owner-quote \"<his words>\" "
                         "[--means \"<what>\"] [--question \"<q>\"] [--time <t>]\n")
        return 2
    ok, line = set_setting(pos[0], pos[1], opts.get("--owner-quote", ""), opts.get("--means"), os.environ,
                           opts.get("--question"), opts.get("--time"))
    (sys.stdout if ok else sys.stderr).write(line + "\n")
    return 0 if ok else 1


# ------------------------------------------------------------------ migration

USER_KEYS = ("permission_mode", "auto_update")
OLD_MAPS = {
    "auto_resume": ("auto_resume", {"yes": True, "no": False}),
    "auto_update": ("auto_update", {"on": True, "off": False}),
}


def user_conf_path(env=None):
    """The old user-wide file (read only by migrate): $AUTO_PIPELINE_USER_CONF, else ~/.claude/..."""
    env = os.environ if env is None else env
    if env.get("AUTO_PIPELINE_USER_CONF"):
        return env["AUTO_PIPELINE_USER_CONF"]
    return os.path.join(env.get("HOME") or os.path.expanduser("~"), ".claude", "auto-pipeline.conf")


def _parse_old(body):
    values = {}
    for line in body.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def _helper_candidate(values):
    for old in ("worker", "fast_lane_deputy", "merge_deputy"):
        if old in values:
            return values[old]
    return None


def _candidates(values, path, claimed):
    """(key, wire value, old name) moves and note lines for one old file."""
    moves, notes = [], []
    for old, value in values.items():
        key, mapped = old, value
        if old in RETIRED_KEYS:
            continue
        if old in CONSTANTS:
            if str(CONSTANTS[old]) != value:
                notes.append("fixed: %s=%s in %s is now fixed at %s" % (old, value, path, CONSTANTS[old]))
            continue
        if old in OLD_MAPS:
            key, table = OLD_MAPS[old]
            if value not in table:
                notes.append("skipped %s=%s from %s: not a value it knew" % (old, value, path))
                continue
            mapped = _wire(table[value])
        elif old in HELPER_ROLES + REPO_KEYS:
            continue
        elif old not in BY_KEY:
            if (old, value) != ("board_guard", "on"):   # "on" is what the guard always does now: nothing to say
                notes.append("dropped: %s=%s in %s is not a setting any more" % (old, value, path))
            continue
        if key in claimed:
            notes.append("skipped %s=%s from %s: the user file wins" % (old, value, path))
            continue
        moves.append((key, mapped, old))
    helper = _helper_candidate(values)
    if helper is not None:
        moves.append(("helper_model", helper, "worker"))
    return moves, notes


def _judge(moves, path, options):
    """Split MOVES into (payload dict, lines): moved later, kept/skipped now."""
    payload, lines = {}, []
    for key, wire, old in moves:
        setting = BY_KEY[key]
        why = validate_value(key, wire)
        if why:
            lines.append("skipped %s=%s from %s: %s" % (old, wire, path, why))
            continue
        value, _ = _check(setting, wire)
        if value == setting["default"]:
            continue
        if key in options:
            now, bad = _check(setting, options[key])
            if bad is None and now == value:
                continue
            shown = text(now) if bad is None else options[key]
            lines.append("kept %s=%s in Configure, skipped %s=%s from %s" % (key, shown, key, wire, path))
            continue
        payload[key] = wire
    return payload, lines


def _read_old(path):
    """(text, None) or (None, error)."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read(), None
    except Exception as exc:
        return None, "%s" % (exc.strerror or exc.__class__.__name__)


def _marker_path(env):
    return os.path.join(config_dir(env), "auto-pipeline-migrated.json")


def _marker(env):
    try:
        with open(_marker_path(env), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_marker(env, seen):
    data = _marker(env)
    data.update(seen)
    try:
        os.makedirs(config_dir(env), exist_ok=True)
        with open(_marker_path(env), "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
    except Exception:
        pass


def _run_configure(payload, env):
    """None on success, else the reason text."""
    claude = shutil.which("claude", path=env.get("PATH"))
    if not claude:
        return "claude was not found on PATH"
    try:
        res = subprocess.run([claude, "plugin", "configure", PLUGIN_ID, "--values-stdin"],
                             input=json.dumps(payload), capture_output=True, text=True,
                             env=dict(env), timeout=120)
    except Exception as exc:
        return "claude plugin configure failed: %s" % exc.__class__.__name__
    if res.returncode != 0:
        detail = (res.stderr or res.stdout or "").strip().splitlines()
        return detail[0] if detail else "claude plugin configure exited %d" % res.returncode
    return None


def _old_files(project_root, env):
    """[(real path, kind)] of the old files that exist: repo file first."""
    found = []
    repo = os.path.join(os.path.realpath(project_root), "agent.conf")
    user = user_conf_path(env)
    for path, kind in ((repo, "repo"), (user, "user")):
        if os.path.lexists(path):
            found.append((os.path.realpath(path), kind))
    return found


def _header(path):
    return ("SETTINGS MOVED: %s is not read any more. Settings live only in "
            "/plugin -> Installed -> auto-pipeline -> Configure" % path)


def _plan_file(path, kind, env, options, claimed):
    """(payload, lines, digest or None) for one old file."""
    body, err = _read_old(path)
    lines = [_header(path)]
    if body is None:
        return {}, lines + ["cannot read %s: %s" % (path, err)], None
    values = _parse_old(body)
    if kind == "user":
        extra = [k for k in values if k not in USER_KEYS]
        values = {k: v for k, v in values.items() if k in USER_KEYS}
        lines += ["dropped: %s=%s in %s is not read from the user file" % (k, _parse_old(body)[k], path)
                  for k in extra]
    moves, notes = _candidates(values, path, claimed if kind == "repo" else ())
    payload, judged = _judge(moves, path, options)
    return payload, lines + notes + judged, hashlib.sha256(body.encode("utf-8")).hexdigest()


def _user_claims(files, env):
    for path, kind in files:
        body, _ = _read_old(path)
        if kind == "user" and body is not None:
            return {k for k in _parse_old(body) if k in USER_KEYS}
    return set()


def _move_levels(project_root, old_path, body):
    """Old level3_paths / level4_paths into <project root>/agent_repo.conf. (lines, ok)."""
    old = _parse_old(body)
    lines, new = [], []
    target = os.path.join(project_root, REPO_FILE)
    try:
        with open(target, "r", encoding="utf-8") as fh:
            current = fh.read()
    except FileNotFoundError:
        current = ""
    except Exception as exc:
        return ["cannot read %s: %s" % (target, exc.strerror or exc.__class__.__name__)], False
    have = _parse_old(current)
    for key in REPO_KEYS:
        value = old.get(key, "")
        if not value:
            continue
        why = _validate_globs(value)
        if why:
            lines.append("skipped %s=%s from %s: %s" % (key, value, old_path, why))
        elif key not in have:
            new.append((key, value))
        elif have[key] != value:
            lines.append("kept %s=%s in %s, skipped %s=%s from %s" % (key, have[key], REPO_FILE, key, value, old_path))
    if new:
        text_out = current + ("" if not current or current.endswith("\n") else "\n")
        text_out += "".join("%s=%s\n" % kv for kv in new)
        try:
            with open(target, "w", encoding="utf-8") as fh:
                fh.write(text_out)
        except Exception as exc:
            return lines + ["cannot write %s: %s" % (target, exc.strerror or exc.__class__.__name__)], False
        lines.append("moved %s to %s (repo file, commit it)" % (", ".join(k for k, _ in new), REPO_FILE))
    return lines, True


OLD_MACHINE_KEY = "full_run_machine"   # dropped 2026-12-23: its value moves into extra_machines once


def _retire_old_machine(env, options):
    """The lines for a leftover "Full run machine (old)" value: moved into the other remote machines when that is empty, else
    said once as ignored. Said once per value (the marker file); a failed move is said every start."""
    old = str(options.get(OLD_MACHINE_KEY) or "").strip()
    if not old:
        return []
    extra = str(options.get("extra_machines") or "").strip()
    if extra == old or _marker(env).get(OLD_MACHINE_KEY) == old:
        return []
    if extra:
        _write_marker(env, {OLD_MACHINE_KEY: old})
        return ['settings: "Full run machine (old)" %s is ignored (it is gone); "Other remote machines (Auto job allocation)" has %s' % (old, extra)]
    failed = _run_configure({"extra_machines": old}, env)
    if failed:
        return ['SETTINGS MOVE FAILED: %s. Put "%s" into "Other remote machines (Auto job allocation)" in /plugin -> Installed -> auto-pipeline '
                '-> Configure ("Full run machine (old)" is gone)' % (failed, old)]
    _write_marker(env, {OLD_MACHINE_KEY: old})
    return ['settings: moved "Full run machine (old)" %s into "Other remote machines (Auto job allocation)"' % old]


OLD_SSH_KEY = "extra_machine_ssh"     # dropped 2026-12-24: its value moves into extra_machines once


def _moved_machines(old, env):
    """(machines, kept, why): the machines that count now plus those of the old value OLD (`<name>=<alias>`, an alias
    alone is an ssh-only machine); the `ssh:<alias>` entries kept because no Orca address matched; why Orca gave no
    list ("" when it did, or was not asked)."""
    import agent_remote as remote
    machines = extra_machines(env)
    new, kept = list(machines), []
    pairs = []
    for item in old.replace("\n", ",").split(","):
        name, sep, alias = (part.strip() for part in item.partition("="))
        if not sep:                                       # an alias alone; one that is a listed name is that name's host
            name, alias = (name if name in machines else ""), name
        if name or alias:
            pairs.append((name, alias or name))
    listed, why, hosts = None, "", []
    if any(name for name, _ in pairs):
        listed, why = remote.fetch_environments(env)
        hosts = remote.fetch_ssh_hosts(env)[0]
    for name, alias in pairs:
        entry = "ssh:" + alias
        if name:
            address = (listed or {}).get(name)
            if name not in new and "orca:" + name not in new and address is not None:
                new.append(name)
            # the name alone finds this host again: a Host of .ssh/config at the address Orca knows
            if (name in new and address and alias in hosts
                    and remote.same_address(remote.fetch_ssh_address(alias, env)[0], address)):
                continue
            # Orca knows no such name and the alias is the name: the plain entry is this host already
            if name in new and address is None and alias == name and alias in hosts:
                continue
        if entry not in new:
            new.append(entry)
            if name:
                kept.append(entry)
    return new, kept, why


def _retire_ssh_hosts(env):
    """The lines for a leftover "Load: Extra machine ssh hosts" value (this profile's, else the shared root's): its
    machines go into "Other remote machines (Auto job allocation)". Said once per value and profile (the marker file); a failed move every start."""
    old = str(_read_options(env)[0].get(OLD_SSH_KEY) or "").strip()
    root_path = _root_path(env)
    if not old and root_path:
        old = str(_read_options_at(root_path).get(OLD_SSH_KEY) or "").strip()
    if not old or _marker(env).get(OLD_SSH_KEY) == old:
        return []
    machines = extra_machines(env)
    new, kept, why = _moved_machines(old, env)
    shown = ", ".join(part.strip() for part in old.replace("\n", ",").split(",") if part.strip())
    said = 'settings: "Load: Extra machine ssh hosts" %s is gone; "Other remote machines (Auto job allocation)" ' % shown
    note = ""
    if kept:
        note = " (kept as %s: no Orca address matched%s)" % (", ".join(kept), "; " + why if why else "")
    extra = []
    if new != machines:
        value = ",".join(new)
        failed = _run_configure({"extra_machines": value}, env)
        if failed:
            return ['SETTINGS MOVE FAILED: %s. Put "%s" into "Other remote machines (Auto job allocation)" in /plugin -> Installed -> auto-pipeline '
                    '-> Configure ("Load: Extra machine ssh hosts" %s is gone)' % (failed, value, shown)]
        # an Orca profile: the shared root's older list would win the read, so the move is recorded there too
        if root_path:
            taken = take_root(["extra_machines"], env)
            if _read_options_at(root_path).get("extra_machines") != value:
                extra = taken
        said += "is now %s" % ", ".join(new)
    else:
        said += "already has %s" % (", ".join(new) or "nothing to add")
    _write_marker(env, {OLD_SSH_KEY: old})
    return [said + note] + extra


MOVED_KEYS = (OLD_MACHINE_KEY, OLD_SSH_KEY)   # they have their own move line
RETIRED_REPO_KEYS = ("task_files", "task_take", "data_branch", "private_names")


def _gone_stored(env):
    """One line naming the stored keys that are no setting any more, never a value (one held private names); each key
    said once per profile (the marker file)."""
    said = _marker(env).get("gone_keys") or []
    new = sorted(k for k in _read_options(env)[0] if k not in BY_KEY and k not in MOVED_KEYS and k not in said)
    if not new:
        return []
    _write_marker(env, {"gone_keys": said + new})
    return ["settings: removed, nothing reads them any more (still stored in Configure): %s" % ", ".join(new)]


def _repo_id(project_root):
    """One name for a repo and all its worktrees: the git common dir, else the folder."""
    try:
        res = subprocess.run(["git", "-C", project_root, "rev-parse", "--git-common-dir"],
                             capture_output=True, text=True, timeout=10)
        if res.returncode == 0 and res.stdout.strip():
            return os.path.realpath(os.path.join(project_root, res.stdout.strip()))
    except Exception:
        pass
    return os.path.realpath(project_root)


def _gone_repo_lines(project_root, env):
    """One line naming the retired lines of this repo's agent_repo.conf, never a value; once per repo, key and
    profile (the marker file)."""
    body, _ = _read_old(os.path.join(project_root, REPO_FILE))
    found = [k for k in _parse_old(body or "") if k in RETIRED_REPO_KEYS]
    if not found:
        return []
    done = _marker(env).get("gone_repo") or {}
    repo = _repo_id(project_root)
    said = done.get(repo) or []
    new = [k for k in found if k not in said]
    if not new:
        return []
    done[repo] = said + new
    _write_marker(env, {"gone_repo": done})
    return ["settings: %s holds lines nothing reads any more, delete them: %s" % (REPO_FILE, ", ".join(new))]


def migrate(project_root, env=None):
    """Move the old files' values into Configure, once. Returns the lines to print."""
    env = dict(os.environ if env is None else env)
    lines = _retire_old_machine(env, _read_options(env)[0])
    lines += _retire_ssh_hosts(env)
    lines += _gone_stored(env) + _gone_repo_lines(project_root, env)
    files = _old_files(project_root, env)
    marker = _marker(env)
    claimed = _user_claims(files, env)
    options, _ = _read_options(env)
    moved = []
    payload, seen = {}, {}
    for path, kind in files:
        part, part_lines, digest = _plan_file(path, kind, env, options, claimed)
        if digest is not None and marker.get(path) == digest:
            continue
        lines += part_lines
        if digest is not None:
            seen[path] = digest
        if kind == "repo" and digest is not None:
            body, _ = _read_old(path)
            level_lines, level_ok = _move_levels(project_root, path, body or "")
            lines += level_lines
            if not level_ok:
                seen.pop(path, None)
        for key, wire in part.items():
            payload[key] = wire
            moved.append("moved %s=%s from %s to Configure" % (key, wire, path))
    if payload:
        failed = _run_configure(payload, env)
        if failed:
            return lines + ["SETTINGS MOVE FAILED: %s. Run: claude plugin configure %s --values-stdin <<< '%s'"
                            % (failed, PLUGIN_ID, json.dumps(payload))]
        lines += moved
    if seen:
        _write_marker(env, seen)
    return lines


# ------------------------------------------------------------------ own model (YOU line)

def _text(value):
    return value if isinstance(value, str) and value else None


def _flag(args, name):
    """The value of --NAME X or --NAME=X in ARGS, the last one."""
    found = None
    for i, arg in enumerate(args):
        if not isinstance(arg, str):
            continue
        if arg == name and i + 1 < len(args):
            found = _text(args[i + 1]) or found
        elif arg.startswith(name + "="):
            found = _text(arg[len(name) + 1:]) or found
    return found


def _family_effort(model, model_settings):
    """The effortLevel of the newest claude-<family>-... entry for a bare family word."""
    family = re.sub(r"\[.*\]$", "", model)
    if family not in MODEL_FAMILIES:
        return None
    best, best_version = None, None
    for key, entry in model_settings.items():
        if not isinstance(key, str) or not key.startswith("claude-%s-" % family):
            continue
        effort = _text(entry.get("effortLevel")) if isinstance(entry, dict) else None
        if not effort:
            continue
        version = tuple(int(n) for n in re.findall(r"-(\d{1,2})(?=-|$)", key))
        if best_version is None or version > best_version:
            best, best_version = effort, version
    return best


def _role_value(env, role_key):
    """(value, where) of the role's model:effort from Configure/env/default."""
    try:
        return get(role_key, env), "%s %s" % (source(role_key, env), role_key)
    except Exception:
        return "", "unknown"


def _model_part(args, env, settings, role_model, where):
    model, src = _flag(args, "--model"), "flag"
    if not model:
        model, src = _text(env.get("ANTHROPIC_MODEL")), "env"
    if not model:
        model, src = _text(settings.get("model")), "settings.json"
    if not model:
        model, src = _text(role_model), where
    return (model, src) if model else ("unknown", "unknown")


def _effort_part(args, env, settings, model, role_effort, where):
    effort, src = _flag(args, "--effort"), "flag"
    if not effort:
        effort, src = _text(env.get("CLAUDE_CODE_EFFORT_LEVEL")), "env"
    if not effort:
        src = "settings.json"
        table = settings.get("modelSettings")
        if isinstance(table, dict) and model != "unknown":
            for key in (model, _strip_context_suffix(model)):
                entry = table.get(key)
                if isinstance(entry, dict) and _text(entry.get("effortLevel")):
                    effort = entry["effortLevel"]
                    break
            else:
                effort = _family_effort(model, table)
    if not effort:
        effort = _text(settings.get("effortLevel"))
    if not effort:
        effort, src = _text(role_effort), where
    return (effort, src) if effort else ("unknown", "unknown")


def _you(args, env, settings, conf, role_key):
    settings = settings if isinstance(settings, dict) else {}
    role, where = _role_value(env, role_key)
    role_model, role_effort = role.split(":", 1) if ":" in role else ("", "")
    model, model_src = _model_part(args, env, settings, role_model, where)
    effort, effort_src = _effort_part(args, env, settings, model, role_effort, where)
    return "YOU: %s %s (model: %s, effort: %s)" % (model, effort, model_src, effort_src)


def you_line(args, env, settings, conf, role_key):
    """The YOU line: own model and effort and where each came from. Never raises.
    CONF is kept for old callers and ignored: the role value comes from get()."""
    try:
        return _you(args, env, settings, conf, role_key)
    except Exception:
        return "YOU: unknown unknown (model: unknown, effort: unknown)"


def _you_cli(role_key, pid):
    try:
        out = subprocess.run(["ps", "-o", "args=", "-p", str(pid)], capture_output=True,
                             text=True, timeout=10).stdout
        args = out.split()
    except Exception:
        args = []
    settings = None
    try:
        with open(os.path.join(config_dir(), "settings.json"), "r", encoding="utf-8") as fh:
            settings = json.load(fh)
    except Exception:
        settings = None
    return you_line(args, dict(os.environ), settings, {}, role_key)


def cli_model(spec):
    """The model name the claude CLI takes, from a role value like
    opus-5.5:high or a bare model name. The ":effort" part is dropped. A
    trailing "[1m]" (1M context) of the model part is kept: the family rule
    runs first, then the suffix goes back on (opus-5.5[1m]:xhigh gives
    opus[1m], claude-opus-5-5[1m] stays as it is). A name
    that starts with opus, sonnet, haiku or fable becomes that family word
    (the CLI refuses fable-5.1, it takes fable); anything else, a full id like
    claude-fable-5-1 or a name this file has never seen, goes through
    unchanged. The one place with this rule: agent_city.py calls it and
    agent-resume.sh asks it with `agent_conf.py cli-model <spec>`."""
    head = spec.split(":", 1)[0]
    base = _strip_context_suffix(head)
    suffix = head[len(base):]
    for family in MODEL_FAMILIES:
        if base.startswith(family):
            return family + suffix
    return base + suffix


# ------------------------------------------------------------------ working branch


BRANCH_BAD = re.compile(r"[\s~^:?*\[\\]|\.\.|@\{|//|\.lock$|[./]$|^[./-]")


def valid_branch_name(name):
    """True for a name git accepts as a branch (the usual subset: no space, no ~ ^ : ? * [ backslash, no .., no leading - . /)."""
    return bool(name) and not BRANCH_BAD.search(name)


def _repo_branch_keys(repo):
    """{key: value} of prerelease_branch, production_branch and deploy_branch in agent_repo.conf; a value that is not
    a valid branch name is left out (repo_conf says so in a note). The first line of a key wins."""
    found, seen = {}, set()
    try:
        with open(conf_file(repo), encoding="utf-8", errors="replace") as fh:
            for line in fh.read().splitlines():
                m = re.match(r"^\s*(prerelease_branch|production_branch|deploy_branch)\s*=\s*(.*?)\s*$", line)
                if m and m.group(1) not in seen:      # a repeated key: the first line wins (as before)
                    seen.add(m.group(1))
                    if valid_branch_name(m.group(2)):
                        found[m.group(1)] = m.group(2)
    except OSError:
        pass
    return found


_DEFAULT_BRANCH_MEMO = {}   # repo root -> default branch, once per process (the statusline must not repeat git calls)


def default_branch(repo, read=None):
    """The repo's default branch: the target of origin/HEAD, else main when refs/heads/main or origin/main exists,
    else master when it exists, else the current branch (else main). Resolved once per process per repo.
    read(*git_args) -> text: the release check's strict reader (raises on a failed read); never from the memo."""
    if read:
        return _default_branch_uncached(repo, read)
    key = os.path.realpath(repo)
    if key not in _DEFAULT_BRANCH_MEMO:
        _DEFAULT_BRANCH_MEMO[key] = _default_branch_uncached(repo)
    return _DEFAULT_BRANCH_MEMO[key]


def _default_branch_uncached(repo, read=None):
    def git(*a):
        if read:
            return read(*a)
        try:
            r = subprocess.run(["git", "-C", repo] + list(a), stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=30)
            return r.stdout.decode(errors="replace").strip() if r.returncode == 0 else ""
        except (OSError, subprocess.SubprocessError):
            return ""
    head = git("symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD")
    if head.startswith("origin/"):
        return head[len("origin/"):]
    for name in ("main", "master"):
        if git("rev-parse", "--verify", "-q", "refs/heads/" + name) or \
                git("rev-parse", "--verify", "-q", "refs/remotes/origin/" + name):
            return name
    return git("symbolic-ref", "--short", "-q", "HEAD") or "main"


def production_branch(repo, read=None):
    """The prerelease branch of a repo, the branch tasks publish to (one function for everyone; the old name of the
    fact): prerelease_branch in agent_repo.conf, else production_branch (the old key), else the default branch
    (origin/HEAD, else main or master, else the current branch, else main)."""
    keys = _repo_branch_keys(repo)
    return keys.get("prerelease_branch") or keys.get("production_branch") or default_branch(repo, read)


prerelease_branch = production_branch


def deploy_branch(repo):
    """The branch a host deploys from: deploy_branch in agent_repo.conf, else the prerelease branch when only the
    old key production_branch is set (it was the deploy branch too), else the default branch."""
    keys = _repo_branch_keys(repo)
    if keys.get("deploy_branch"):
        return keys["deploy_branch"]
    if "production_branch" in keys and "prerelease_branch" not in keys:
        return keys["production_branch"]
    return default_branch(repo)


def deploy_line(prerelease, deploy):
    """The one line agents say after a publish (deploy-branch rule 3 and 4)."""
    if prerelease == deploy:
        return "published to %s (= deployed)" % prerelease
    return "published to %s, not deployed: merge %s into %s" % (prerelease, prerelease, deploy)


def branches_lines(repo):
    """Two aligned lines for the settings skill: the prerelease and the deploy branch of this repo, with where each
    value comes from."""
    keys = _repo_branch_keys(repo)
    pre, dep = production_branch(repo), deploy_branch(repo)
    pre_from = "agent_repo.conf" if ("prerelease_branch" in keys or "production_branch" in keys) else "default (origin/HEAD)"
    dep_from = "agent_repo.conf" if ("deploy_branch" in keys or ("production_branch" in keys and "prerelease_branch" not in keys)) \
        else "default (origin/HEAD)"
    return ["prerelease_branch  %s  (from %s)" % (pre, pre_from), "deploy_branch      %s  (from %s)" % (dep, dep_from),
            ("a merge into %s is the publish and the deploy" % pre) if pre == dep else
            ("a merge into %s is published, not deployed: merge %s into %s" % (pre, pre, dep))]


def _clean_name(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def user_name(repo):
    """The name of this clone's user as written: git user.name trimmed (case and spaces kept, a "|" or a line break
    becomes a space); empty: the login name; still empty: "user"."""
    def raw(text):
        return re.sub(r"[|\r\n]", " ", text).strip()
    try:
        r = subprocess.run(["git", "-C", repo, "config", "user.name"], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=30)
        who = raw(r.stdout.decode(errors="replace"))
    except (OSError, subprocess.SubprocessError):
        who = ""
    if not who:
        try:
            import getpass
            who = raw(getpass.getuser())
        except Exception:
            who = ""
    return who or "user"


def working_branch(repo, derive=False, read=None):
    """The working branch of this clone. Without derive: the stored git config auto-pipeline.workingbranch, or
    None when nothing is stored (nothing is stored by a read). With derive=True (init and the start only): the
    setting with <name> = git user.name cleaned (empty: the login name, else "user"), stored at once. A setting
    equal to the production branch is never used: the default form is used instead, with one stderr line."""
    def cfg(*a):
        if read:
            return read(*a)
        try:
            r = subprocess.run(["git", "-C", repo] + list(a), stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=30)
            return r.stdout.decode(errors="replace").strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    def named(form):
        return form.replace("<name>", _clean_name(user_name(repo)) or "user") if "<name>" in form else form
    stored = cfg("config", "--local", "--get", "auto-pipeline.workingbranch")
    if stored:
        if stored != production_branch(repo, read):
            return stored
        sys.stderr.write('working branch: "%s" is the production branch; using %s\n'
                         % (stored, named(WORKING_BRANCH_DEFAULT)))
        if not derive:
            return None
    elif not derive:
        return None

    try:
        value = str(get("working_branch")).strip() or WORKING_BRANCH_DEFAULT
    except Exception:
        value = WORKING_BRANCH_DEFAULT
    value = named(value)
    if value == production_branch(repo):
        default = named(WORKING_BRANCH_DEFAULT)
        sys.stderr.write('working branch: "%s" is the production branch; using %s\n' % (value, default))
        value = default
    cfg("config", "--local", "auto-pipeline.workingbranch", value)
    return value


# ------------------------------------------------------------------ CLI

USAGE = ("usage: agent_conf.py get <key> [<key> ...] | show | set <key|title> <value> --owner-quote <words> | upgrade-models | sync-root [--take <key>[,<key>...]] | migrate <project root> "
         "| cli-model <model[:effort]> | you <role_key> <pid> | working-branch <repo> | branches <repo> | stored-working-branch <repo> | design-keys <project root>\n")


def _cmd_get(key):
    import sys
    try:
        sys.stdout.write(text(get(key)) + "\n")
        return 0
    except KeyError:
        sys.stderr.write("unknown setting: %s\n" % key)
        return 2


def _cmd_get_many(keys):
    import sys
    code = 0
    for key in keys:
        try:
            value = text(get(key))
        except KeyError:
            sys.stderr.write("unknown setting: %s\n" % key)
            value, code = "", 2
        if "\n" in value or "\r" in value:
            sys.stdout.write(key + "\n")
        else:
            sys.stdout.write("%s=%s\n" % (key, value))
    return code


def _cmd_you(args):
    import sys
    try:
        line = _you_cli(args[0], args[-1])
    except Exception:
        line = "YOU: unknown unknown (model: unknown, effort: unknown)"
    sys.stdout.write(line + "\n")
    return 0


def _cmd_lines(make):
    import sys
    try:
        lines = make()
    except Exception as exc:
        lines = ["SETTINGS: %s" % exc.__class__.__name__]
    for line in lines:
        sys.stdout.write(line + "\n")
    return 0


def main(argv):
    import sys
    if len(argv) == 2 and argv[0] == "cli-model":
        sys.stdout.write(cli_model(argv[1]) + "\n")
        return 0
    if len(argv) == 2 and argv[0] == "get":
        return _cmd_get(argv[1])
    if len(argv) > 2 and argv[0] == "get":
        return _cmd_get_many(argv[1:])
    if len(argv) == 2 and argv[0] == "design-keys":
        slots, bad = design_keys(argv[1])
        for slot, value in slots:
            sys.stdout.write("%s\t%s\n" % (slot, value))
        for key in bad:
            sys.stdout.write("?\t%s\n" % key)
        return 0
    if len(argv) == 2 and argv[0] == "stored-working-branch":
        sys.stdout.write((working_branch(argv[1]) or "") + "\n")
        return 0
    if len(argv) == 2 and argv[0] == "working-branch":
        sys.stdout.write(working_branch(argv[1], derive=True) + "\n")
        return 0
    if argv == ["show"]:
        return _cmd_lines(show_lines)
    if argv and argv[0] == "set":
        return _cmd_set(argv[1:])
    if len(argv) == 2 and argv[0] == "branches":
        return _cmd_lines(lambda: branches_lines(argv[1]))
    if argv == ["sync-root"]:
        return _cmd_lines(sync_root)
    if len(argv) == 2 and argv[0] == "sync-root" and argv[1] == "--take":
        return _cmd_take([])
    if len(argv) == 3 and argv[0] == "sync-root" and argv[1] == "--take":
        return _cmd_take(argv[2].split(","))
    if argv == ["upgrade-models"]:
        return _cmd_lines(upgrade_models)
    if len(argv) == 2 and argv[0] == "migrate":
        return _cmd_lines(lambda: migrate(argv[1]))
    if len(argv) in (3, 4) and argv[0] == "you":
        return _cmd_you(argv[1:])
    sys.stderr.write(USAGE)
    return 2


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))
