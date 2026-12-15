"""The weekly laptop disk cleanup (bin/agent-disk-clean.sh). macOS only.

Safe set: unused iOS simulator runtimes, gradle version caches, the swiftpm cache, brew cleanup.
Every delete goes through rm_tree, which runs denied() first on the resolved path.
Each run appends one JSON line to the machine log; last_line() reads it for `status` and `ceo board`."""

import json
import os
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import time

LABEL = "com.autopipeline.disk-clean"
GB = 1024.0 ** 3
VERSION_DIR = re.compile(r"^\d+(\.\d+)+(-[A-Za-z0-9.]+)?$")
DAEMON = "org.gradle.launcher.daemon.bootstrap.GradleDaemon"
BUILD_PATTERNS = ("GradleWrapperMain", "org.gradle.launcher.GradleMain", "gradle-launcher", "GradleWorkerMain",
                  "Gradle Test Executor", "gradlew")
IDE_PATTERNS = ("Android Studio", "IntelliJ IDEA")
XCODE_NAMES = ("Xcode", "Simulator", "xcodebuild", "simctl")


class Refused(Exception):
    pass


class Skip(Exception):
    pass


class Fatal(Exception):
    pass


def home_dir():
    return os.path.expanduser("~")


def log_path():
    return os.environ.get("AGENT_DISK_CLEAN_LOG") or os.path.join(home_dir(), ".claude", "agent-disk-clean.jsonl")


NEVER = (".claude", "Library/Developer/Xcode/Archives", "Library/Application Support/Google/Chrome",
         "Library/Google/Chrome", ".cache/cf-build-flutter", "development/flutter")


def never_paths(home):
    """Each never-path as written and resolved: a symlinked ~/development/flutter protects its target too."""
    out = []
    for base in (os.path.abspath(home), os.path.realpath(home)):
        for p in NEVER:
            joined = os.path.join(base, p)
            for form in (joined, os.path.realpath(joined)):
                if form not in out:
                    out.append(form)
    return out


def denied(path, home):
    """True when `path` (resolved first, so a symlink is judged by its target) must never be deleted."""
    rp = os.path.realpath(path)
    low = rp.casefold()
    for n in never_paths(home):
        nl = n.casefold()
        if low == nl or low.startswith(nl + os.sep) or nl.startswith(low.rstrip(os.sep) + os.sep):
            return True
    for part in low.split(os.sep):
        if part in ("build", "ndk", "ndk-bundle") or part.startswith("android-ndk"):
            return True
    h = os.path.realpath(home)
    cur = rp
    while cur and cur != os.sep:
        if cur == h:
            break
        if os.path.lexists(os.path.join(cur, ".git")):
            return True
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return False


def rm_tree(path, home):
    """Delete `path` after the deny check. A symlink that is allowed loses only the link."""
    if denied(path, home):
        raise Refused("refused: %s (resolves to %s)" % (path, os.path.realpath(path)))
    if os.path.islink(path):
        os.unlink(path)
    elif os.path.isdir(path):
        def fail(func, p, exc):
            raise exc[1] if isinstance(exc, tuple) else exc
        shutil.rmtree(path, onerror=fail)
    elif os.path.lexists(path):
        os.unlink(path)


def tree_size(path):
    total = 0
    for folder, dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.lstat(os.path.join(folder, f)).st_size
            except OSError:
                pass
    return total


def gb(n):
    return "%.2f GB" % (n / GB)


def run_cmd(args, timeout=900):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)


class Unknown(Skip):
    """pgrep gave no clear yes or no: treated as busy."""


def running(name, exact=False):
    """True/False from pgrep (exit 0/1); any other exit, or a failed call, raises Unknown (counts as busy)."""
    args = ["pgrep", "-x", name] if exact else ["pgrep", "-f", name]
    try:
        rc = run_cmd(args, 20).returncode
    except (OSError, subprocess.SubprocessError) as exc:
        raise Unknown("cannot tell if %s runs (%s)" % (name, exc.__class__.__name__))
    if rc not in (0, 1):
        raise Unknown("cannot tell if %s runs (pgrep exit %d)" % (name, rc))
    return rc == 0


class Ctx:
    def __init__(self, mode, home):
        self.mode, self.home = mode, home
        self.dry = mode == "dry-run"
        self.errors, self.skipped, self.parts = [], [], {}
        self.would = 0

    def say(self, text):
        print(text)

    def error(self, part, msg):
        self.errors.append("%s: %s" % (part, msg))
        print("  ERROR %s: %s" % (part, msg))


def simctl_json(args):
    res = run_cmd(["xcrun", "simctl"] + args)
    if res.returncode != 0:
        raise RuntimeError("xcrun simctl %s failed: %s" % (" ".join(args), (res.stderr or res.stdout).strip()[:200]))
    return json.loads(res.stdout or "{}")


def runtimes_now():
    data = simctl_json(["runtime", "list", "-j"])
    items = data.values() if isinstance(data, dict) else data
    return {r["identifier"]: r for r in items if isinstance(r, dict) and r.get("identifier")}


def is_ios(rt):
    return "iphonesimulator" in str(rt.get("platformIdentifier", "")) or ".iOS-" in str(rt.get("runtimeIdentifier", ""))


def check_vanished(baseline, deleted, when):
    """Fatal when a runtime of the starting list that was not a target is gone from a fresh list."""
    try:
        now = set(runtimes_now())
    except Exception as exc:
        raise Fatal("cannot list runtimes after deleting %s: %s" % (when, exc))
    vanished = sorted(baseline - now - deleted)
    if vanished:
        raise Fatal("runtime vanished after deleting %s: %s" % (when, ", ".join(vanished)))


def part_simulator(ctx):
    if shutil.which("xcrun") is None:
        raise Skip("no xcrun")
    for name in XCODE_NAMES:
        if running(name, exact=True):
            raise Skip("%s is running" % name)
    sdk = run_cmd(["xcrun", "--sdk", "iphonesimulator", "--show-sdk-version"]).stdout.strip()
    if not sdk:
        raise RuntimeError("no iphonesimulator SDK version from xcrun")
    rts = runtimes_now()
    devices = simctl_json(["list", "devices", "-j"]).get("devices", {})
    used = {key for key, devs in devices.items() if devs}
    targets = []
    for rid, rt in rts.items():
        ver = str(rt.get("version", ""))
        if not is_ios(rt) or rt.get("deletable") is False:
            continue
        if rt.get("runtimeIdentifier") in used or ver == sdk or ver.startswith(sdk + "."):
            continue
        targets.append(rt)
    ctx.say("simulator runtimes (Xcode SDK %s, %d runtimes, %d unused):" % (sdk, len(rts), len(targets)))
    for rt in targets:
        size = int(rt.get("sizeBytes") or 0)
        ctx.say("  runtime %s iOS %s %s" % (rt["identifier"], rt.get("version", "?"), gb(size)))
        ctx.would += size
    if ctx.dry:
        ctx.say("  simctl delete unavailable")
        return
    baseline = set(rts)
    deleted = set()
    for rt in targets:
        res = run_cmd(["xcrun", "simctl", "runtime", "delete", rt["identifier"]])
        if res.returncode != 0:
            ctx.error("simulator", "delete %s failed: %s" % (rt["identifier"], (res.stderr or res.stdout).strip()[:200]))
        deleted.add(rt["identifier"])
        check_vanished(baseline, deleted, rt["identifier"])
    check_vanished(baseline, deleted, "the last target")   # one final look before `delete unavailable`
    res = run_cmd(["xcrun", "simctl", "delete", "unavailable"])
    if res.returncode != 0:
        ctx.error("simulator", "delete unavailable failed: %s" % (res.stderr or res.stdout).strip()[:200])


def gradle_busy():
    """A reason to leave Gradle alone, or "". A daemon alive may be busy (an IDE drives it with no client),
    and idle cannot be told here, so any daemon, client, worker or IDE counts. Unknown raises Unknown."""
    for pat in BUILD_PATTERNS + IDE_PATTERNS + (DAEMON,):
        if running(pat):
            return "a Gradle build, daemon or IDE may be busy (%s)" % pat
    return ""


def part_gradle(ctx):
    caches = os.path.join(ctx.home, ".gradle", "caches")
    if not os.path.isdir(caches):
        raise Skip("no ~/.gradle/caches")
    why = gradle_busy()
    if why:
        raise Skip(why)
    targets = [os.path.join(caches, n) for n in sorted(os.listdir(caches))
               if VERSION_DIR.match(n) or n == "build-cache-1"]
    sizes = [(t, tree_size(t)) for t in targets]
    ctx.say("gradle caches:")
    for t, s in sizes:
        ctx.say("  %s %s" % (t, gb(s)))
        ctx.would += s
    if ctx.dry or not targets:
        return
    why = gradle_busy()   # again, right before the deletes
    if why:
        raise Skip(why)
    for t, _s in sizes:
        try:
            rm_tree(t, ctx.home)
        except Exception as exc:
            ctx.error("gradle", str(exc))


def part_swiftpm(ctx):
    path = os.path.join(ctx.home, "Library", "Caches", "org.swift.swiftpm")
    if not os.path.lexists(path):
        raise Skip("no swiftpm cache")
    size = tree_size(path)
    ctx.say("swiftpm cache:\n  %s %s" % (path, gb(size)))
    ctx.would += size
    if not ctx.dry:
        rm_tree(path, ctx.home)


def part_brew(ctx):
    if shutil.which("brew") is None:
        raise Skip("no brew")
    args = ["brew", "cleanup", "-s"] + (["-n"] if ctx.dry else [])
    res = run_cmd(args)
    out = (res.stdout or "").strip()
    ctx.say("brew cleanup:\n  " + (out.splitlines()[-1] if out else "(nothing)"))
    if res.returncode != 0:
        raise RuntimeError("brew cleanup failed: %s" % (res.stderr or out).strip()[:200])
    m = re.search(r"approximately ([\d.]+)\s*([KMGT]?)B", out)
    if m and ctx.dry:
        ctx.would += float(m.group(1)) * 1024 ** ("BKMGT".index(m.group(2) or "B"))


PARTS = (("simulator", part_simulator), ("gradle", part_gradle), ("swiftpm", part_swiftpm), ("brew", part_brew))


def free_bytes(home):
    return shutil.disk_usage(home).free


def do_run(mode):
    home = home_dir()
    ctx = Ctx(mode, home)
    started = free_bytes(home)
    stopped = False
    for name, fn in PARTS:
        if stopped:
            ctx.skipped.append({"part": name, "reason": "run stopped"})
            continue
        before, would_before = free_bytes(home), ctx.would
        try:
            fn(ctx)
        except Skip as exc:
            ctx.skipped.append({"part": name, "reason": str(exc)})
            ctx.say("%s skipped: %s" % (name, exc))
        except Fatal as exc:
            ctx.error(name, str(exc))
            ctx.say("RUN STOPPED: %s" % exc)
            stopped = True
        except Exception as exc:
            ctx.error(name, str(exc).splitlines()[0] if str(exc) else exc.__class__.__name__)
        ctx.parts[name] = {"freed_gb": round(max(0, free_bytes(home) - before) / GB, 2),
                           "would_free_gb": round((ctx.would - would_before) / GB, 2)}
    freed = max(0, free_bytes(home) - started)
    entry = {"time": time.strftime("%Y-%m-%d %H:%M"), "kind": mode,
             "free_before_gb": round(started / GB, 2), "free_after_gb": round(free_bytes(home) / GB, 2),
             "freed_gb": round(freed / GB, 2), "would_free_gb": round(ctx.would / GB, 2),
             "parts": ctx.parts, "skipped": ctx.skipped, "errors": ctx.errors}
    if ctx.dry:
        print("total would free: %s" % gb(ctx.would))
    else:
        print("total freed: %s (free %s -> %s)" % (gb(freed), gb(started), gb(free_bytes(home))))
    try:
        path = log_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as fh:
            fh.write(json.dumps(entry) + "\n")
    except OSError as exc:
        print("ERROR cannot write the log: %s" % exc, file=sys.stderr)
        return 1
    return 1 if ctx.errors else 0


def last_line(path=None):
    """The one line of the last --run entry: freed, failed, or never run. Read only."""
    path = path or log_path()
    last = None
    try:
        with open(path) as fh:
            for raw in fh:
                try:
                    e = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(e, dict) and e.get("kind") == "run":
                    last = e
    except FileNotFoundError:
        return "disk clean: never run"
    except OSError as exc:
        return "disk clean: log unreadable: %s" % exc
    if last is None:
        return "disk clean: never run"
    day = str(last.get("time", "?"))[:10]
    if last.get("errors"):
        return "disk clean: %s failed: %s" % (day, last["errors"][0])
    return "disk clean: %s freed %.1f GB" % (day, float(last.get("freed_gb") or 0))


def paths(home):
    stable = os.path.join(home, ".local", "bin")
    return (stable, os.path.join(home, "Library", "LaunchAgents", LABEL + ".plist"))


def launchctl(*args):
    return run_cmd(["launchctl"] + list(args), 60)


def do_install(argv):
    weekday, hour, minute = 0, 3, 0
    i = 0
    while i < len(argv):
        if argv[i] == "--weekday" and i + 1 < len(argv) and argv[i + 1] in list("0123456"):
            weekday = int(argv[i + 1])
        elif argv[i] == "--time" and i + 1 < len(argv) and re.match(r"^([01]?\d|2[0-3]):[0-5]\d$", argv[i + 1]):
            hour, minute = (int(x) for x in argv[i + 1].split(":"))
        else:
            print("install: usage: --install [--weekday 0-6] [--time HH:MM]", file=sys.stderr)
            return 2
        i += 2
    home = home_dir()
    stable, plist = paths(home)
    src = os.path.dirname(os.path.abspath(__file__))
    os.makedirs(stable, exist_ok=True)
    for name in ("agent-disk-clean.sh", "agent_disk_clean.py"):
        s, d = os.path.join(src, name), os.path.join(stable, name)
        if not (os.path.exists(d) and os.path.samefile(s, d)):
            shutil.copy2(s, d)
        os.chmod(d, 0o755)
    os.makedirs(os.path.dirname(plist), exist_ok=True)
    data = {"Label": LABEL,
            "ProgramArguments": [os.path.join(stable, "agent-disk-clean.sh"), "--run"],
            "StartCalendarInterval": {"Weekday": weekday, "Hour": hour, "Minute": minute},
            "StandardOutPath": os.path.join(home, ".claude", "agent-disk-clean.out"),
            "StandardErrorPath": os.path.join(home, ".claude", "agent-disk-clean.out"),
            "EnvironmentVariables": {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
                                     "HOME": home}}
    with open(plist, "wb") as fh:
        plistlib.dump(data, fh)
    domain = "gui/%d" % os.getuid()
    launchctl("bootout", "%s/%s" % (domain, LABEL))   # idempotent: a job that is not loaded is fine
    res = launchctl("bootstrap", domain, plist)
    if res.returncode != 0:
        time.sleep(1)
        res = launchctl("bootstrap", domain, plist)
    if res.returncode != 0:
        print("install: launchctl bootstrap failed: %s" % (res.stderr or res.stdout).strip(), file=sys.stderr)
        return 1
    print("installed: %s (weekday %d, %02d:%02d), copies in %s" % (plist, weekday, hour, minute, stable))
    return 0


def do_uninstall():
    home = home_dir()
    stable, plist = paths(home)
    launchctl("bootout", "gui/%d/%s" % (os.getuid(), LABEL))
    for p in (plist, os.path.join(stable, "agent-disk-clean.sh"), os.path.join(stable, "agent_disk_clean.py")):
        if os.path.lexists(p):
            os.unlink(p)
    print("uninstalled")
    return 0


def do_status():
    _stable, plist = paths(home_dir())
    if os.path.exists(plist):
        try:
            with open(plist, "rb") as fh:
                when = plistlib.load(fh).get("StartCalendarInterval", {})
            print("schedule: installed (weekday %s %02d:%02d)" % (when.get("Weekday"), when.get("Hour", 0), when.get("Minute", 0)))
        except Exception as exc:
            print("schedule: installed, plist unreadable: %s" % exc)
    else:
        print("schedule: not installed")
    print(last_line())
    return 0


def main(argv):
    system = os.environ.get("AGENT_DISK_CLEAN_OS") or platform.system()
    if system != "Darwin":
        print("agent-disk-clean: macOS only, nothing to do on %s" % system)
        return 0
    verb = argv[0] if argv else "--dry-run"
    if verb in ("-h", "--help"):
        print("usage: agent-disk-clean.sh [--dry-run | --run | --install [--weekday 0-6] [--time HH:MM] | --uninstall | --status]")
        return 0
    if verb == "--install":
        return do_install(argv[1:])
    if len(argv) > 1 or verb not in ("--dry-run", "--run", "--uninstall", "--status"):
        print("agent-disk-clean: unknown argument; try -h", file=sys.stderr)
        return 2
    if verb == "--uninstall":
        return do_uninstall()
    if verb == "--status":
        return do_status()
    return do_run("run" if verb == "--run" else "dry-run")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
