#!/usr/bin/env python3
"""Auto-update helper for the auto-pipeline marketplace. Stdlib only, never raises.

  agent_update.py apply on|off      set autoUpdate on the marketplace entries
  agent_update.py notice <root>     print an UPDATE line when a newer version is known
  agent_update.py refresh           fetch the latest version into the cache
  agent_update.py sync <folder>...  update the stale plugin scopes this repo uses
  agent_update.py pull <folder>...   /auto-pipeline:update: update the user scope and the project scopes of those folders, print old -> new per scope
  agent_update.py others <newest> <bin> <folder>...   /auto-pipeline:update all: reload the other live sessions on an old version
  agent_update.py statusline on|off|refresh <plugin root>   the status line entry in Claude Code settings.json
  agent_update.py start ...         the start's python work in one process (agent-start.sh), see start_batch()
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

MARKETPLACE = "auto-pipeline"
PLUGIN_ID = "auto-pipeline@auto-pipeline"
LOCK_NAME = ".auto-pipeline-update.lock"
LOCK_FRESH_SECONDS = 600
STAMP_NAME = ".auto-pipeline-update.stamp"
LOG_NAME = ".auto-pipeline-update.log"
OUT_NAME = ".auto-pipeline-update.out"
FETCH_EVERY_SECONDS = 600     # a release reaches every installed scope within this long of a session start
CLOCK_SKEW_SECONDS = 60
STALE_SECONDS = 86400
BAK = ".bak-auto-pipeline"


def claude_dir(env=None):
    try:
        env = os.environ if env is None else env
        d = env.get("CLAUDE_CONFIG_DIR")
        if d:
            return d
        return os.path.join(env.get("HOME") or os.path.expanduser("~"), ".claude")
    except Exception:
        return os.path.join(os.path.expanduser("~"), ".claude")


def _load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _apply_file(path, on, getter):
    """Set autoUpdate on one file. Returns one status line."""
    try:
        if not os.path.isfile(path):
            return "%s: not found" % path
        with open(path, "rb") as fh:
            raw = fh.read()
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            return "%s: not valid JSON, untouched" % path
        if not isinstance(data, dict):
            return "%s: not a JSON object, untouched" % path
        entry = getter(data)
        if not isinstance(entry, dict):
            return "%s: no %s entry, untouched" % (path, MARKETPLACE)
        if isinstance(entry.get("autoUpdate"), bool) and entry["autoUpdate"] is on:
            return "%s: autoUpdate already %s" % (path, "true" if on else "false")
        if not os.path.lexists(path + BAK):
            shutil.copyfile(path, path + BAK)
        entry["autoUpdate"] = on
        out = json.dumps(data, indent=2, ensure_ascii=False)
        if raw.endswith(b"\n"):
            out += "\n"
        tmp = None
        try:
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".auto-pipeline-")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(out)
            shutil.copymode(path, tmp)
            os.replace(tmp, path)
            tmp = None
        finally:
            if tmp:
                try:
                    os.remove(tmp)
                except Exception:
                    pass
        return "%s: autoUpdate set to %s (backup %s)" % (path, "true" if on else "false", path + BAK)
    except Exception as e:
        return "%s: could not update (%s)" % (path, e.__class__.__name__)


def apply_auto_update(on, cdir):
    on = bool(on)
    lines = []
    try:
        lines.append(_apply_file(
            os.path.join(cdir, "settings.json"), on,
            lambda d: (d.get("extraKnownMarketplaces") or {}).get(MARKETPLACE)
            if isinstance(d.get("extraKnownMarketplaces"), dict) else None))
        lines.append(_apply_file(
            os.path.join(cdir, "plugins", "known_marketplaces.json"), on,
            lambda d: d.get(MARKETPLACE)))
    except Exception:
        pass
    return lines


def parse_version(s):
    try:
        if not isinstance(s, str) or not re.fullmatch(r"\d+(\.\d+)*", s):
            return None
        return tuple(int(p) for p in s.split("."))
    except Exception:
        return None


def _plugin_version(path):
    d = _load(path)
    if isinstance(d, dict) and isinstance(d.get("version"), str):
        return d["version"]
    return None


def installed_version(plugin_root):
    try:
        return _plugin_version(os.path.join(plugin_root, ".claude-plugin", "plugin.json"))
    except Exception:
        return None


def clone_version(cdir):
    try:
        clone = os.path.join(cdir, "plugins", "marketplaces", MARKETPLACE)
        version = _plugin_version(os.path.join(clone, ".claude-plugin", "plugin.json"))
        subject = None
        try:
            r = subprocess.run(
                ["git", "-C", clone, "log", "-1", "--format=%s", "--", ".claude-plugin/plugin.json"],
                capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL)
            if r.returncode == 0 and r.stdout.strip():
                subject = r.stdout.strip()
        except Exception:
            subject = None
        return (version, subject)
    except Exception:
        return (None, None)


def cache_path():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import agent_conf
    return agent_conf.user_conf_path() + ".latest.json"


def version_url(cdir, env=None):
    try:
        env = os.environ if env is None else env
        u = env.get("AUTO_PIPELINE_VERSION_URL")
        if u:
            return u
        d = _load(os.path.join(cdir, "plugins", "known_marketplaces.json"))
        src = d.get(MARKETPLACE, {}).get("source") if isinstance(d, dict) else None
        if isinstance(src, dict) and src.get("source") == "github" and isinstance(src.get("repo"), str) \
                and re.fullmatch(r"[\w.-]+/[\w.-]+", src["repo"]):
            return "https://raw.githubusercontent.com/%s/HEAD/.claude-plugin/plugin.json" % src["repo"]
    except Exception:
        pass
    return None


def refresh(url, cache, timeout=4, now=None):
    now = time.time() if now is None else now
    version = None
    try:
        import urllib.request
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            data = json.loads(resp.read(1 << 20).decode("utf-8"))
        if isinstance(data, dict) and isinstance(data.get("version"), str):
            version = data["version"]
    except Exception:
        version = None
    try:
        os.makedirs(os.path.dirname(os.path.abspath(cache)), exist_ok=True)
        with open(cache, "w", encoding="utf-8") as fh:
            json.dump({"checked": now, "version": version}, fh)
    except Exception:
        pass


def stale(cache, now=None):
    try:
        now = time.time() if now is None else now
        d = _load(cache)
        checked = d.get("checked") if isinstance(d, dict) else None
        if isinstance(checked, bool) or not isinstance(checked, (int, float)):
            return True
        return now - checked >= STALE_SECONDS
    except Exception:
        return True


def notice_line(plugin_root, cdir, cache):
    try:
        old = installed_version(plugin_root)
        cv, subject = clone_version(cdir)
        d = _load(cache)
        cached = d.get("version") if isinstance(d, dict) else None
        cands = [v for v in (cv, cached if isinstance(cached, str) else None) if parse_version(v)]
        if not old or not parse_version(old) or not cands:
            return None
        new = max(cands, key=parse_version)
        if parse_version(old) >= parse_version(new):
            return None
        head = "UPDATE: auto-pipeline %s available (you run %s)" % (new, old)
        if cv == new and subject:
            if len(subject) > 80:
                subject = subject[:77] + "..."
            head += ": " + subject
        return head + (". Auto update on: installs by itself within 10 min, then Orca sessions reload themselves at their next idle point, elsewhere /reload-plugins. "
                       "Off: claude plugin update auto-pipeline@auto-pipeline")
    except Exception:
        return None


def _conf():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import agent_conf
    return agent_conf


def _installed_entries(cdir):
    d = _load(os.path.join(cdir, "plugins", "installed_plugins.json"))
    try:
        entries = d["plugins"][PLUGIN_ID]
    except Exception:
        return []
    return [e for e in entries if isinstance(e, dict)] if isinstance(entries, list) else []


def _cache_versions(cdir):
    base = os.path.join(cdir, "plugins", "cache", MARKETPLACE, MARKETPLACE)
    try:
        names = os.listdir(base)
    except Exception:
        return []
    return [n for n in names if parse_version(n)
            and os.path.isfile(os.path.join(base, n, ".claude-plugin", "plugin.json"))]


def _clone_plugin_version(cdir):
    """The version the marketplace clone offers (no git call), or None."""
    try:
        return _plugin_version(os.path.join(cdir, "plugins", "marketplaces", MARKETPLACE, ".claude-plugin", "plugin.json"))
    except Exception:
        return None


def _newest(entries, cdir):
    found = [e.get("version") for e in entries] + _cache_versions(cdir) + [_clone_plugin_version(cdir)]
    found = [v for v in found if parse_version(v)]
    return max(found, key=parse_version) if found else None


def _stale_scopes(entries, newest):
    """[(scope, path or None, old version)]: EVERY installed scope that runs older than NEWEST (the user scope, and each
    project or local scope whose folder still exists). Not only this session's folders: a release must reach all of them."""
    out = []
    for e in entries:
        old, scope = e.get("version"), e.get("scope")
        if not parse_version(old) or parse_version(old) >= parse_version(newest):
            continue
        path = e.get("projectPath")
        if scope == "user":
            item = ("user", None, old)
        elif scope in ("project", "local") and isinstance(path, str) and os.path.isdir(path):
            item = (scope, os.path.realpath(path), old)
        else:
            continue
        if item not in out:
            out.append(item)
    return out


def _scope_version(cdir, scope, path):
    for e in _installed_entries(cdir):
        ep = e.get("projectPath")
        if e.get("scope") == scope and (scope == "user" or (isinstance(ep, str) and os.path.realpath(ep) == path)):
            return e.get("version")
    return None


def _command(scope, path):
    cmd = "claude plugin update %s --scope %s" % (PLUGIN_ID, scope)
    return "cd %s && %s" % (path, cmd) if path else cmd


def _stale_line(scope, path, old, new, why):
    where = "%s %s" % (scope, path) if path else scope
    return "STALE SCOPE: %s runs %s, newest %s; %s: %s" % (where, old, new, why, _command(scope, path))


def _run_update(scope, cwd, env):
    """None on success, else the reason text."""
    claude = shutil.which("claude", path=env.get("PATH"))
    if not claude:
        return "claude was not found on PATH"
    try:
        r = subprocess.run([claude, "plugin", "update", PLUGIN_ID, "--scope", scope], cwd=cwd,
                           capture_output=True, text=True, stdin=subprocess.DEVNULL,
                           env=dict(env), timeout=120)
    except Exception as e:
        return "claude plugin update failed: %s" % e.__class__.__name__
    if r.returncode == 0:
        return None
    detail = (r.stderr or r.stdout or "").strip().splitlines()
    return detail[0] if detail else "claude plugin update exited %d" % r.returncode


def _take_lock(lock, notes=None):
    """True when this call now holds the lock dir. A fresh one belongs to someone else. A stale one (older than
    LOCK_FRESH_SECONDS, or stamped in the future: a clock that jumped) is taken over and named in NOTES."""
    try:
        os.mkdir(lock)
        return True
    except FileExistsError:
        pass
    except Exception:
        return False
    try:
        age = time.time() - os.stat(lock).st_mtime
        if -CLOCK_SKEW_SECONDS <= age < LOCK_FRESH_SECONDS:
            return False
        shutil.rmtree(lock, ignore_errors=True)
        os.mkdir(lock)
        if notes is not None:
            notes.append("UPDATE LOCK: removed a stale update lock (%s) left by a session that died: %s"
                         % ("%d min old" % (age // 60) if age >= 0 else "dated in the future", lock))
        return True
    except Exception:
        return False


def _stamp_path(cdir):
    return os.path.join(cdir, "plugins", STAMP_NAME)


def _log_path(cdir):
    return os.path.join(cdir, "plugins", LOG_NAME)


def _read_stamp(cdir, now):
    """(due, tried, at). DUE: the marketplace fetch must run (a missing, unreadable or future stamp is due; only a stamp
    between now - FETCH_EVERY and now holds it back). TRIED: the scope updates of this window already ran (a scope that keeps
    failing is retried only after the next fetch)."""
    d = _load(_stamp_path(cdir))
    at = d.get("at") if isinstance(d, dict) else None
    if isinstance(at, bool) or not isinstance(at, (int, float)):
        return True, False, None
    age = now - at
    if age < -CLOCK_SKEW_SECONDS or age >= FETCH_EVERY_SECONDS:
        return True, False, at
    return False, bool(d.get("tried")), at


def _write_stamp(cdir, at, error, tried):
    """None when written, else the cause."""
    try:
        with open(_stamp_path(cdir), "w", encoding="utf-8") as fh:
            json.dump({"at": at, "error": error, "tried": bool(tried)}, fh)
        return None
    except Exception as e:
        return "%s: %s" % (e.__class__.__name__, getattr(e, "strerror", None) or e)


def _read_log(cdir):
    d = _load(_log_path(cdir))
    lines = d.get("lines") if isinstance(d, dict) else None
    return [l for l in lines if isinstance(l, str)] if isinstance(lines, list) else []


def _write_log(cdir, lines):
    try:
        with open(_log_path(cdir), "w", encoding="utf-8") as fh:
            json.dump({"at": time.time(), "lines": lines}, fh)
    except Exception:
        pass


def _lock_held(lock):
    """A fresh lock: another session is updating right now."""
    try:
        age = time.time() - os.stat(lock).st_mtime
        return -CLOCK_SKEW_SECONDS <= age < LOCK_FRESH_SECONDS
    except Exception:
        return False


def _fetch_line(why):
    return "UPDATE FAILED: could not fetch the newest %s (%s): run claude plugin marketplace update %s" % (MARKETPLACE, why, MARKETPLACE)


def _run_fetch(env):
    """None on success, else the reason text: claude plugin marketplace update (refreshes the marketplace clone, where
    claude plugin update reads the newest version from)."""
    claude = shutil.which("claude", path=env.get("PATH"))
    if not claude:
        return "claude was not found on PATH"
    try:
        r = subprocess.run([claude, "plugin", "marketplace", "update", MARKETPLACE], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, env=dict(env), timeout=60)
    except Exception as e:
        return "claude plugin marketplace update failed: %s" % e.__class__.__name__
    if r.returncode == 0:
        return None
    detail = (r.stderr or r.stdout or "").strip().splitlines()
    return detail[0] if detail else "claude plugin marketplace update exited %d" % r.returncode


def _update_scopes(stale, folders, newest, env, cdir):
    """Runs under the update lock (bg_sync). One line per scope: updated, or why it did not move."""
    lines = []
    for scope, path, old in stale:
        why = _run_update(scope, path or folders[0], env)
        if why is None:
            got = _scope_version(cdir, scope, path)
            if not (parse_version(got) and parse_version(got) >= parse_version(newest)):
                why = ("claude plugin update exited 0 but the scope still runs %s (the marketplace clone offers %s)"
                       % (got or "unknown", _clone_plugin_version(cdir) or "unknown"))
        if why:
            lines.append(_stale_line(scope, path, old, newest, why))
        elif path:
            lines.append("updated %s %s: %s -> %s, Orca sessions reload themselves at their next idle point; elsewhere type /reload-plugins" % (scope, path, old, newest))
        else:
            lines.append("updated user: %s -> %s, Orca sessions reload themselves at their next idle point; elsewhere type /reload-plugins" % (old, newest))
    return lines


def bg_sync(argv, env=None):
    """The background worker (agent_update.py bgsync <fetch 0|1> <stamp time> <folder>...): under the update lock it refreshes
    the marketplace clone when asked, runs claude plugin update for every stale scope, stamps the window as tried and leaves
    its result lines in the log, which the next start prints. Another session holding the lock: it ends, that one does the work."""
    try:
        env = dict(os.environ if env is None else env)
        cdir = claude_dir(env)
        fetch, at, folders = argv[0] == "1", float(argv[1]), list(argv[2:])
        lock = os.path.join(cdir, "plugins", LOCK_NAME)
        lines = []
        if not _take_lock(lock, lines):
            return 0
        try:
            err = _run_fetch(env) if fetch else None
            if err:
                lines.append(_fetch_line(err))
            entries = _installed_entries(cdir)
            newest = _newest(entries, cdir)
            stale = _stale_scopes(entries, newest) if newest else []
            if stale:
                lines += _update_scopes(stale, folders or [os.getcwd()], newest, env, cdir)
            why = _write_stamp(cdir, at, err, True)
            if why:
                lines.append("update stamp not written: %s" % why)
            _write_log(cdir, lines)
        finally:
            shutil.rmtree(lock, ignore_errors=True)
    except Exception as e:
        try:      # never silent: the next start prints this
            _write_log(claude_dir(env), ["UPDATE FAILED: update worker crashed: %s: %s" % (e.__class__.__name__, e)])
        except Exception:
            pass
    return 0


def _spawn_worker(fetch, at, folders, env):
    """Start bg_sync detached (output to plugins/.auto-pipeline-update.out). AUTO_PIPELINE_UPDATE_INLINE=1 (tests only) runs it
    here and waits. Returns None, or the cause when the worker could not be started."""
    try:
        args = ["1" if fetch else "0", repr(float(at))] + list(folders)
        if env.get("AUTO_PIPELINE_UPDATE_INLINE") == "1":
            bg_sync(args, env)
            return None
        cdir = claude_dir(env)
        out = open(os.path.join(cdir, "plugins", OUT_NAME), "a")
        try:
            subprocess.Popen([sys.executable, os.path.abspath(__file__), "bgsync"] + args, stdin=subprocess.DEVNULL,
                             stdout=out, stderr=out, start_new_session=True, close_fds=True, env=dict(env))
        finally:
            out.close()
        return None
    except Exception as e:
        return "%s: %s" % (e.__class__.__name__, getattr(e, "strerror", None) or e)


def sync_scopes(folders, env=None):
    """The start's part of the auto update. It makes NO claude call: it starts the background worker (bg_sync) when the
    window is due (fetch, then update every stale scope) or stale scopes are untried, and prints the last result the worker
    left (an update done, STALE SCOPE, UPDATE FAILED, UPDATE LOCK). A failing scope is retried only after the next fetch.
    Returns the lines to print. Never raises, never writes installed_plugins.json."""
    try:
        env = dict(os.environ if env is None else env)
        folders = [f for f in folders if isinstance(f, str)]
        cdir = claude_dir(env)
        entries = _installed_entries(cdir)
        newest = _newest(entries, cdir)
        stale = _stale_scopes(entries, newest) if newest else []
        if _conf().get("auto_update", env) is False:
            return [_stale_line(s, p, o, newest, "auto update is off") for s, p, o in stale]
        extra = []
        if entries:       # nothing installed from the marketplace (a --plugin-dir run): nothing to fetch or update
            now = time.time()
            due, tried, at = _read_stamp(cdir, now)
            lock = os.path.join(cdir, "plugins", LOCK_NAME)
            if _lock_held(lock):
                if stale:
                    extra.append("STALE SCOPE: %d scope%s older than %s (%s); another session is updating them now"
                                 % (len(stale), "" if len(stale) == 1 else "s", newest,
                                    ", ".join("%s %s" % (s, p) if p else s for s, p, _o in stale)))
            elif due or (stale and not tried):
                why = _write_stamp(cdir, now if due else at, None, not due)
                if why:
                    extra.append("update stamp not written: %s" % why)
                else:
                    why = _spawn_worker(due, now if due else at, folders, env)
                    if why:
                        extra.append("UPDATE FAILED: could not start the update worker: %s" % why)
        logged = _read_log(cdir)
        if not stale:      # fixed since (by hand or by another session): a failure line of the last run is out of date
            logged = [l for l in logged if not l.startswith("STALE SCOPE:")]
        keep = [l for l in logged if not l.startswith("updated ")]
        if keep != logged:      # re-read: a worker may have written a newer log since; drop only its "updated" lines
            _write_log(cdir, [l for l in _read_log(cdir) if not l.startswith("updated ")])
        return logged + extra
    except Exception:
        return []


# ------------------------------------------------------------------ pull: /auto-pipeline:update (agent-update.sh)

def pull_scopes(folders, env=None):
    """Update the user scope and the project scopes of FOLDERS (the repo, its worktrees, for the CEO also its ceo_repos), one at a time under the
    update lock, like sync. Returns (lines, ok): one "scope ...: old -> new" line per scope that changed, one
    "scope ...: failed: <cause>" line per scope that failed. Never raises."""
    try:
        env = dict(os.environ if env is None else env)
        cdir = claude_dir(env)
        entries = _installed_entries(cdir)
        real = [os.path.realpath(f) for f in folders if isinstance(f, str)]
        targets = []
        for e in entries:
            scope, path = e.get("scope"), e.get("projectPath")
            if scope == "user":
                t = ("user", None)
            elif scope in ("project", "local") and isinstance(path, str) and os.path.isdir(path) \
                    and os.path.realpath(path) in real:
                t = (scope, path)
            else:
                continue
            if t not in targets:
                targets.append(t)
        if not targets:
            targets = [("user", None)]
        before = {(e.get("scope"), e.get("projectPath") if e.get("scope") != "user" else None): e.get("version")
                  for e in entries}
        lock = os.path.join(cdir, "plugins", LOCK_NAME)
        notes = []
        if not _take_lock(lock, notes):
            return ["another session is updating (%s): wait a minute and run it again" % lock], False
        lines, ok = list(notes), True
        try:
            for scope, path in targets:
                where = "%s %s" % (scope, path) if path else scope
                why = _run_update(scope, path or os.getcwd(), env)
                if why:
                    ok = False
                    lines.append("scope %s: failed: %s (run: %s)" % (where, why, _command(scope, path)))
        finally:
            shutil.rmtree(lock, ignore_errors=True)
        after = {(e.get("scope"), e.get("projectPath") if e.get("scope") != "user" else None): e.get("version")
                 for e in _installed_entries(cdir)}
        for t in targets:
            old, new = before.get(t), after.get(t)
            if old != new and new:
                where = "%s %s" % (t[0], t[1]) if t[1] else t[0]
                lines.append("scope %s: %s -> %s" % (where, old or "unknown", new))
        return lines, ok
    except Exception as e:
        return ["pull failed: %s" % e.__class__.__name__], False


_VER_IN_PATH = re.compile(r"plugins/cache/%s/%s/(\d+(?:\.\d+)*)(?:/|\s|$)" % (MARKETPLACE, MARKETPLACE))


def _norm(text):
    return " ".join((text or "").split())


def _ps(args, env, timeout=30, gone_ok=False):
    """(stdout, cause): cause is "" on success, else one line. gone_ok: exit 1 with no text at all (a pid that does
    not exist) is an empty answer, not a failure."""
    try:
        r = subprocess.run(["ps"] + args, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                           env=dict(env, LC_ALL="C", LC_TIME="C", TZ="UTC"), timeout=timeout)   # procStart is UTC; lstart follows TZ
    except Exception as e:
        return "", "ps could not run: %s" % e.__class__.__name__
    if r.returncode != 0:
        detail = (r.stderr or "").strip().splitlines()
        if gone_ok and not detail and not r.stdout.strip():
            return "", ""
        return "", "ps failed: %s" % (detail[0] if detail else "exit %d" % r.returncode)
    return r.stdout, ""


def live_sessions(env=None):
    """([{pid, sid, handle, cwd, version, note}], [problem lines]): the live Claude sessions from Claude Code's own
    files, $CLAUDE_CONFIG_DIR/sessions/<pid>.json (and ~/.claude/sessions when that differs). A file counts only while
    its pid is alive and its procStart equals the pid's real start time (a reused pid does not). The handle is the
    pid's own ORCA_TERMINAL_HANDLE; the child rows of `ps eww -x` only give the plugin version (unknown = old).
    A file or ps answer that could not be read is a problem line, never skipped silently."""
    env = dict(os.environ if env is None else env)
    dirs = []
    for d in (os.path.join(claude_dir(env), "sessions"),
              os.path.join(env.get("HOME") or os.path.expanduser("~"), ".claude", "sessions")):
        if os.path.realpath(d) not in [os.path.realpath(x) for x in dirs]:
            dirs.append(d)
    problems, found, seen, nfiles, sids = [], [], set(), 0, set()
    me = env.get("CLAUDE_CODE_SESSION_ID", "")
    for d in dirs:
        try:
            names = sorted(n for n in os.listdir(d) if n.endswith(".json"))
        except FileNotFoundError:
            continue
        except Exception as e:
            problems.append("sessions folder %s unreadable: %s" % (d, e.__class__.__name__))
            continue
        for n in names:
            path = os.path.join(d, n)
            try:
                with open(path, encoding="utf-8") as fh:
                    data = json.load(fh)
                pid, sid = data["pid"], data["sessionId"]
                if not isinstance(pid, int) or not isinstance(sid, str) or not sid:
                    raise ValueError("pid or sessionId missing")
                start, cwd = data.get("procStart"), data.get("cwd") or ""
            except Exception as e:
                problems.append("sessions file %s unreadable: %s" % (path, e.__class__.__name__))
                continue
            if pid in seen:
                continue
            seen.add(pid)
            nfiles += 1
            sids.add(sid)
            out, cause = _ps(["-o", "lstart=", "-p", str(pid)], env, gone_ok=True)
            if cause:
                problems.append("session %s (pid %d): not checked, %s" % (sid, pid, cause))
                continue
            real_start = _norm(out)
            if not real_start or (isinstance(start, str) and _norm(start) != real_start):
                continue    # the process is gone (an orphan file) or the pid was reused
            found.append({"pid": pid, "sid": sid, "cwd": cwd, "handle": "", "version": ""})
    if not nfiles or (me and me not in sids):
        problems.append("no session file found for this session (sessions dir?)")
    if not found:
        if nfiles:
            problems.append("no session file matched a live pid (time compare?)")
        return [], problems
    scan, cause = _ps(["eww", "-x", "-o", "pid=,args="], env)
    if cause:
        problems.append("plugin versions unknown (%s): every session counts as old" % cause)
    rows = [r for r in scan.splitlines() if "CLAUDE_CODE_SESSION_ID=" in r]
    for s_ in found:
        out, cause = _ps(["eww", "-o", "args=", "-p", str(s_["pid"])], env)
        if cause:
            problems.append("session %s (pid %d): its pane handle could not be read (%s)" % (s_["sid"], s_["pid"], cause))
        else:
            h = re.search(r"ORCA_TERMINAL_HANDLE=(\S+)", out)
            s_["handle"] = h.group(1) if h else ""
        for row in rows:
            if "CLAUDE_CODE_SESSION_ID=" + s_["sid"] not in row.split() or re.match(r"\s*\d+\s+(?:\S*/)?(?:ps|grep)\s", row):
                continue
            v = re.search(r"CLAUDE_PLUGIN_ROOT=(\S+)", row)
            ver = _VER_IN_PATH.search(v.group(1) + " " if v else "") or _VER_IN_PATH.search(row)
            if ver:
                s_["version"] = ver.group(1)
                break
    return found, problems


def _is_ceo(sid, env):
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import agent_ceo_registry
        os.environ["HOME"] = env.get("HOME") or os.environ.get("HOME", "")
        return bool(sid) and bool(agent_ceo_registry.caller_ceo(sid))
    except Exception:
        return False


def reload_others(newest, folders, bin_dir, env=None):
    """Other live sessions still on a version below NEWEST. The CEO sees the whole machine; anyone else only the
    sessions whose cwd lies under FOLDERS (the repo and its worktrees). Orca ones reload through agent-reload.sh
    (their own handle and session id), the others get the step to type. Returns (lines, ok)."""
    env = dict(os.environ if env is None else env)
    me, my_handle = env.get("CLAUDE_CODE_SESSION_ID", ""), env.get("ORCA_TERMINAL_HANDLE", "")
    found, problems = live_sessions(env)
    ceo = _is_ceo(me, env)
    real = [os.path.realpath(f) for f in folders if isinstance(f, str)]
    want = parse_version(newest)
    lines, n = [], 0
    for s in found:
        if s["sid"] == me or (my_handle and s["handle"] == my_handle):
            continue
        if not ceo:
            cwd = os.path.realpath(s["cwd"]) if s["cwd"] else ""
            if not cwd or not any(cwd == f or cwd.startswith(f + os.sep) for f in real):
                continue
        have = parse_version(s["version"]) if s["version"] else None
        if have is not None and want is not None and have >= want:
            continue
        n += 1
        label = "session %s (%s)" % (s["sid"], "running %s" % s["version"] if s["version"] else "version unknown")
        if s["handle"] and shutil.which("orca", path=env.get("PATH")):
            e2 = dict(env, ORCA_TERMINAL_HANDLE=s["handle"], AGENT_RELOAD_SID=s["sid"])
            e2.pop("AGENT_RELOAD_GITDIR", None)
            cwd = s["cwd"] if s["cwd"] and os.path.isdir(s["cwd"]) else None
            try:
                r = subprocess.run([os.path.join(bin_dir, "agent-reload.sh"), "self"], capture_output=True, text=True,
                                   stdin=subprocess.DEVNULL, env=e2, cwd=cwd, timeout=60)
                said = " ".join((r.stdout or r.stderr or "").split())[:200]
                rc = r.returncode
            except Exception as ex:
                said, rc = ex.__class__.__name__, 1
            if rc == 0:
                lines.append("%s, Orca %s: reload queued (%s)" % (label, s["handle"], said))
            else:
                lines.append("%s, Orca %s: reload failed (%s): in that pane type /reload-plugins" % (label, s["handle"], said))
        else:
            lines.append("%s: no Orca pane found for it: in that session type /reload-plugins" % label)
    for p in problems:
        lines.append("all: not fully checked: %s" % p)
    if n == 0 and not problems:
        lines.append("no other live session %s is on an old version" % ("on this machine" if ceo else "of this repo"))
    return lines, not problems


# ------------------------------------------------------------------ statusline (agent-settings.sh statusline)

class _SLExit(BaseException):
    """The statusline function ends here: the exit code, what goes to stdout, what goes to stderr."""
    def __init__(self, code=0, out="", err=""):
        BaseException.__init__(self)
        self.code, self.out, self.err = code, out, err


def statusline_run(mode, root):
    """agent-settings.sh statusline on|off|refresh. Returns (exit code, stdout text, stderr text)."""
    try:
        _statusline(mode, root)
    except _SLExit as e:
        return e.code, e.out, e.err
    return 0, "", ""


def _statusline(mode, root):
    ac = _conf()
    n = ac.get("statusline_refresh_sec")
    d = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    path = os.path.join(d, "settings.json")
    refresh = mode == "refresh"
    if refresh:
        cache = os.path.realpath(os.path.join(d, "plugins", "cache")) + "/"
        target = None
        for cand in (root, os.environ.get("CLAUDE_PLUGIN_ROOT") or ""):
            if cand and os.path.realpath(cand).startswith(cache) and os.path.isfile(os.path.join(cand, "bin", "agent-statusline.sh")):
                target = cand
                break
        if target is None:
            raise _SLExit(0)
        root = target
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import agent_user_settings as aus
    cmd = aus.launcher_cmd(d)   # the stable launcher: no plugin version in it, so an update never leaves it stale

    def done():
        raise _SLExit(0, "" if refresh else "statusline %s: %s\n" % (mode, path))

    def stop(msg, notice=False):
        if refresh and not notice:
            raise _SLExit(0)
        raise _SLExit(1, "", msg + "\n")

    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except FileNotFoundError:
        if refresh:
            raise _SLExit(0)
        data = {}
    except Exception:
        stop("not changed. %s is not valid JSON, left as it is" % path)
    sl = data.get("statusLine")
    has = "statusLine" in data
    ours = aus.is_ours(sl)
    if has and not ours:
        stop("not changed. the statusLine in %s is not ours, left as it is" % path)
    if mode == "on":
        want = {"type": "command", "command": cmd}
        if n is not None:
            want["refreshInterval"] = n
        if aus.launcher_foreign(d):
            stop("not changed: %s exists and is not ours" % aus.launcher_path(d))
        try:
            aus.ensure_launcher(d)
        except OSError as e:
            stop("not changed. cannot write the launcher in %s: %s" % (d, e))
        if ours and sl == want:
            done()
        data["statusLine"] = want
    elif mode == "off":
        if not has:
            done()
        del data["statusLine"]
    else:
        if not ours:
            raise _SLExit(0)
        if aus.launcher_foreign(d):
            stop("not changed: %s exists and is not ours" % aus.launcher_path(d), notice=True)
        try:
            aus.ensure_launcher(d)
        except OSError as e:
            stop("not changed. cannot write the launcher in %s: %s" % (d, e), notice=True)
        if n is not None and sl.get("refreshInterval") == n and sl.get("command") == cmd:
            raise _SLExit(0)
        if n is None and sl.get("command") == cmd:
            raise _SLExit(0)
        sl["command"] = cmd
        if n is not None:
            sl["refreshInterval"] = n
    try:
        os.makedirs(d, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".settings.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, ensure_ascii=False)
                fh.write("\n")
            try:
                os.chmod(tmp, os.stat(path).st_mode & 0o777)
            except OSError:
                pass
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    except Exception as e:
        stop("not changed. cannot write %s: %s" % (path, e), notice=True)
    done()


# ------------------------------------------------------------------ the start's python work in one process

class _MemoSubprocess(object):
    """What agent_conf sees as `subprocess` during the start: a read-only git question (symbolic-ref, rev-parse)
    asked twice is answered the second time from memory, so git is asked once per value."""

    def __init__(self, real):
        self._real = real
        self.known = {}

    def __getattr__(self, name):
        return getattr(self._real, name)

    def run(self, cmd, *args, **kwargs):
        key = None
        if isinstance(cmd, list) and len(cmd) > 3 and cmd[0] == "git" and cmd[1] == "-C" and cmd[3] in ("symbolic-ref", "rev-parse"):
            key = tuple(cmd)
            if key in self.known:
                return self.known[key]
        result = self._real.run(cmd, *args, **kwargs)
        if key is not None:
            self.known[key] = result
        return result


def _section(out, name, body):
    out.append("@@AP:%s@@\n%s" % (name, body))


def start_batch(argv):
    """agent-start.sh's python work, in the order it had as separate calls:

        start <project root> <state dir> <plugin root> <role key> <pid> <flags> <key>,<key>...

    flags: "n" = UPDATE notice, auto update apply and the status line refresh; "w" = the WATCH line and the working
    branch; "t" = takeover (only with "w"). Prints sections, each "@@AP:<name>@@" on a line of its own, then the
    text: migrate, set (key=value lines of the keys), perm ("<mode> (from <where>)"), you, warn, sync, notice,
    watch, wb (the working branch name), prod (its production branch, then yes|no|? : refs/heads/<prod> exists).
    Every part may fail alone; a failed part prints an empty section."""
    out = []
    try:
        project, state_dir, plugin_root, role_key, pid, flags, keys = argv[:7]
    except ValueError:
        return 2
    ac = None
    try:
        ac = _conf()
    except Exception:
        pass
    memo = None
    if ac is not None and hasattr(ac, "subprocess"):
        memo = _MemoSubprocess(ac.subprocess)
        ac.subprocess = memo
    # 1. the old-file move first, so every read below sees the moved values
    body = ""
    try:
        try:
            if ac is None:
                raise ImportError("no agent_conf")
            lines = [l for l in ac.upgrade_models() if "cannot be read as JSON" not in l]   # the warn section says that one
            lines += ac.migrate(project)
            lines += ac.sync_root()   # after the move, so a moved value counts; never raises
        except ImportError:
            lines = []
        except Exception as exc:
            lines = ["SETTINGS: %s" % exc.__class__.__name__]
        body = "".join(line + "\n" for line in lines)
    except Exception:
        body = ""
    _section(out, "migrate", body)
    # 2. the values asked for (a value with a line break stays unread: the caller asks for it alone)
    body = ""
    for key in [k for k in keys.split(",") if k]:
        try:
            value = ac.text(ac.get(key))
        except Exception:
            continue
        if "\n" in value or "\r" in value:
            continue
        body += "%s=%s\n" % (key, value)
    _section(out, "set", body)
    body = ""
    try:
        body = "%s (from %s)\n" % (ac.text(ac.get("permission_mode")), ac.source("permission_mode"))
    except Exception:
        body = ""
    _section(out, "perm", body)
    body = ""
    try:
        try:
            line = ac._you_cli(role_key, pid)
        except Exception:
            line = "YOU: unknown unknown (model: unknown, effort: unknown)"
        body = line + "\n"
    except Exception:
        body = ""
    _section(out, "you", body)
    body = ""
    try:
        body = "".join(w + "\n" for w in ac.warnings() + ac.shared_lines(project))
    except Exception:
        body = ""
    _section(out, "warn", body)
    # 3. the stale plugin scopes
    body = ""
    try:
        body = "".join(line + "\n" for line in sync_scopes([state_dir, project]))
    except Exception:
        body = ""
    _section(out, "sync", body)
    # 4. UPDATE notice, auto update apply, status line refresh
    body = ""
    if "n" in flags:
        try:
            cdir = claude_dir()
            cache = cache_path()
            line = notice_line(plugin_root, cdir, cache)
            if line:
                body = line + "\n"
            if stale(cache) and version_url(cdir) is not None:
                _spawn_refresh()
        except Exception:
            pass
        try:
            au = ac.text(ac.get("auto_update"))
        except Exception:
            au = ""
        au = au.split(" (from ")[0]
        au = "off" if au == "off" else "on"
        try:
            apply_auto_update(au == "on", claude_dir())
        except Exception:
            pass
        try:
            code, _o, err = statusline_run("refresh", plugin_root)
            if code != 0 or err.strip():
                body += "status line refresh: %s\n" % (err.strip().splitlines() or ["failed"])[0]
        except Exception as e:
            body += "status line refresh: failed: %s\n" % e
        _section(out, "notice", body)
    else:
        _section(out, "notice", "")
    # 5. the WATCH line and the working branch
    watch, wb, prod = "", "", ""
    if "w" in flags:
        try:
            import agent_watchfile as w
            line = w.start_line(project, plugin_root, takeover="t" in flags)
            if line:
                watch = line + "\n"
        except Exception:
            watch = ""
        try:
            wb = ac.working_branch(project, derive=True) or ""
            wb = wb.rstrip("\n")
        except Exception:
            wb = ""
        if wb:
            try:
                p = ac.production_branch(project)
                local = "?"
                if memo is not None:
                    key = ("git", "-C", project, "rev-parse", "--verify", "-q", "refs/heads/" + p)
                    if key in memo.known:
                        local = "yes" if memo.known[key].returncode == 0 and memo.known[key].stdout.strip() else "no"
                prod = "%s\n%s\n" % (p, local)
            except Exception:
                prod = ""
    _section(out, "watch", watch)
    _section(out, "wb", wb + "\n" if wb else "")
    _section(out, "prod", prod)
    sys.stdout.write("".join(out))
    return 0


def _spawn_refresh():
    try:
        null = subprocess.DEVNULL
        subprocess.Popen([sys.executable, os.path.abspath(__file__), "refresh"],
                         stdin=null, stdout=null, stderr=null, start_new_session=True, close_fds=True)
    except Exception:
        pass


def main(argv):
    try:
        cmd = argv[0] if argv else ""
        if cmd == "apply":
            if len(argv) != 2 or argv[1] not in ("on", "off"):
                sys.stderr.write("usage: agent_update.py apply on|off\n")
                return 2
            for line in apply_auto_update(argv[1] == "on", claude_dir()):
                print(line)
            return 0
        if cmd == "notice":
            if len(argv) < 2:
                return 0
            cdir = claude_dir()
            cache = cache_path()
            line = notice_line(argv[1], cdir, cache)
            if line:
                print(line)
            if stale(cache) and version_url(cdir) is not None:
                _spawn_refresh()
            return 0
        if cmd == "refresh":
            url = version_url(claude_dir())
            if url is not None:
                refresh(url, cache_path())
            return 0
        if cmd == "sync":
            for line in sync_scopes(argv[1:]):
                print(line)
            return 0
        if cmd == "pull":      # pull <folder>...: exit 1 when a scope failed
            lines, ok = pull_scopes(argv[1:])
            for line in lines:
                print(line)
            return 0 if ok else 1
        if cmd == "ceo-repos":  # ceo-repos <root>: the ceo_repos of the CEO's conf when this session is the live CEO, else nothing
            try:
                if _is_ceo(os.environ.get("CLAUDE_CODE_SESSION_ID", ""), dict(os.environ)):
                    import agent_ceo
                    for p in agent_ceo.listed(argv[1]):
                        print(agent_ceo.real(p))
            except Exception as e:
                print("!ceo_repos not read: %s %s" % (e.__class__.__name__, e))
            return 0
        if cmd == "others":    # others <newest> <bin dir> <folder>...
            lines, ok = reload_others(argv[1], argv[3:], argv[2])
            for line in lines:
                print(line)
            return 0 if ok else 1
        sys.stderr.write("usage: agent_update.py apply on|off | notice <plugin_root> | refresh | ceo-repos <root> | sync <folder>... | pull <folder>... | others <newest> <bin> <folder>...\n")
        return 2
    except Exception:
        return 0


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "statusline":
        _code, _out, _err = statusline_run(sys.argv[2], sys.argv[3])
        sys.stdout.write(_out)
        sys.stderr.write(_err)
        sys.exit(_code)
    if len(sys.argv) >= 5 and sys.argv[1] == "bgsync":
        try:
            code = bg_sync(sys.argv[2:])
        except BaseException:
            code = 0
        sys.exit(code)
    if len(sys.argv) >= 2 and sys.argv[1] == "start":
        try:
            code = start_batch(sys.argv[2:])
        except BaseException:
            code = 0
        sys.exit(code)
    try:
        code = main(sys.argv[1:])
    except BaseException:
        code = 0
    sys.exit(code)
