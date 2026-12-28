#!/usr/bin/env bash
# agent-init.sh — set up a project to use this plugin. Idempotent: running
# it twice changes not one byte.
#
#   bin/agent-init.sh              set up the current project
#   bin/agent-init.sh <dir>        set up that project
#   bin/agent-init.sh --permission-audit [--days N]
#                                  read only: denied tool calls of the last N days (default min(21, cleanupPeriodDays))
#                                  from the transcripts, grouped, with a fix hint each
#   bin/agent-init.sh --hub <name>:<abs path>[,<name>:<abs path>...] [<dir>]
#                                  hub-repo-mode: make <dir> (default: the current folder; created when missing) a hub: writes
#                                  the managed_repos= fact into its agent_repo.conf and creates the empty agent files. A plain
#                                  folder stays one (no git init, nothing pushed). A bad entry (not <name>:<abs path>, the path
#                                  not an existing folder, a name twice, the hub itself): one line, exit 1, nothing written.
#                                  Idempotent. Nothing else of init runs.
#   bin/agent-init.sh --mode ... / --auto-update ...
#                                  gone: exit 2, one line naming where settings live
#                                  (/plugin -> Installed -> auto-pipeline -> Configure)
#   bin/agent-init.sh --add-permissions [<dir>]
#                                  merge the permission block into the project's
#                                  .claude/settings.json (top-level
#                                  permissions.allow; other keys and entries
#                                  kept; no duplicates; file created when
#                                  missing). Invalid JSON or a wrong shape:
#                                  exit 1, file untouched. Nothing else is done.
#   bin/agent-init.sh --scope selected <repo path>...
#                                  run auto-pipeline only in those repos: merge
#                                  enabledPlugins["auto-pipeline@auto-pipeline"]=true
#                                  into each <repo>/.claude/settings.json (created
#                                  when missing, other keys kept), then set it false
#                                  in the user settings file (~/.claude/settings.json,
#                                  or $CLAUDE_CONFIG_DIR/settings.json; .bak copy
#                                  first). Invalid JSON anywhere: exit 1, nothing
#                                  written. One line per file changed.
#   bin/agent-init.sh --scope all  run in all repos: set it true in the user
#                                  settings file; repo files are left alone.
#   bin/agent-init.sh --no-measure [<dir>]
#                                  set up, but do not time the build and the guard tests
#   bin/agent-init.sh --no-branch [<dir>]
#                                  set up, but no working-branch step (the start makes the branch itself)
#   bin/agent-init.sh --here <dir>
#                                  write inside the git toplevel of <dir>, not the main worktree (the cloud pack uses it)
#   bin/agent-init.sh --user-settings yes|no|ask [--repo <path>]... [--prod-db create,read,update,delete|none] [<dir>]
#                                  set up the user settings file (~/.claude/settings.json, or
#                                  $CLAUDE_CONFIG_DIR/settings.json) once the user said yes (init-user-settings):
#                                  timestamped backup, then a merge only (every other key kept, no line twice),
#                                  then a diff of what changed; invalid JSON: exit 1, nothing written. It writes
#                                  skipDangerousModePermissionPrompt true, permissions.defaultMode auto, the
#                                  autoMode environment (from the git remotes of the --repo repos), the standard
#                                  autoMode.allow pipeline lines and the DDL/dump soft_deny lines. --prod-db (default none) ticks the production DB
#                                  verbs, used only when the repo has production DB access (agent_repo.conf
#                                  real_data, else a read-only file in .secrets/). no: writes nothing, prints
#                                  the block. ask: asks once on a terminal (no terminal = no).
#   bin/agent-init.sh --memory-dir [<dir>]
#                                  (memory-symlink-dir) when <config dir>/projects is a symlink (Orca), merge-write
#                                  autoMemoryDirectory (the real path of the MAIN repo's memory dir) into <dir>'s
#                                  .claude/settings.local.json (git-ignored, said out loud); a worktree <dir> gets
#                                  the main repo's. Plain terminal: nothing. Plain init does this for the repo too.
#   bin/agent-init.sh --memory-dir --task-manager <worktree>
#                                  dispatch only: also the tm-pane record of the task (a LAUNCH tm_<task> line) in the
#                                  worktree's own agent_state.txt, once, so a Claude tab reopened with no AGENT_ROLE
#                                  there (also on pc2) is still "<task> Task Manager". A plain --memory-dir never does.
#   bin/agent-init.sh --user-settings-show [<dir>]
#                                  show the production DB setting (only when the repo has that access)
#   bin/agent-init.sh --upgrade [--no-measure] [--no-branch] [<dir>]
#                                  init-on-upgrade (agent-start.sh runs it after a plugin update): the repo-level steps
#                                  again, through the same one entry point (repo_steps, so a new step joins by itself),
#                                  then the user-level re-apply when a yes is remembered. Merge only, a backup of the
#                                  touched files first (<git dir>/agent_init_backup/<time>/), one line per change, nothing
#                                  printed when nothing changed. A new user-level choice is filed once with agent-file.sh ask.
#   Install scope selected (the user entry enabledPlugins["auto-pipeline@auto-pipeline"] is false): a plain init and
#   --upgrade also turn the plugin on in the repo's .claude/settings.json (as --scope selected <repo>), one line says so.
#   bin/agent-init.sh -h           print this block, create nothing, exit 0
#
# Creates, only when missing, in the project root: the four agent_*.txt task
# files (empty), .secrets/ (empty dir) and AGENTS.md (one line pointing at this
# plugin: relative to the project root when the plugin is packed inside it, e.g.
# .claude/auto-pipeline; a cache install names the cache folder above the version and
# resolves the newest version when run; a dev checkout is not named). A line this script
# wrote earlier with another path is refreshed in place on a re-run and on --upgrade;
# other lines are never touched.
# Writes agent_repo.conf (this repo's facts, committed) when missing, or adds only the
# keys it lacks, never changing a value that is set (bin/agent_repo_init.py). It times
# the build and the guard tests once, only under the RAM/CPU cap, unless --no-measure.
# Writes no sharing fact into agent_repo.conf. The five agent_*.txt lines of .gitignore come from
# agent_share.py ignore (the place decides: data = present, tree = absent).
# Adds .secrets/, agent_state.txt, agent_monitor.txt, agent_monitor.txt.tmp.*,
# and .auto-pipeline/ to .gitignore, creating it when missing. Never
# overwrites a file already there.
#
# Asks nothing about the plugin's Configure settings: they live only in
# /plugin -> Installed -> auto-pipeline -> Configure. After the setup it prints
# the lines of an old agent file moved into Configure (agent_conf.py migrate),
# the lines of plugin scopes of this folder brought up to date (agent_update.py
# sync), then one line "settings: /plugin -> Installed -> auto-pipeline -> Configure".
# When the Permission mode setting is bypassPermissions and ~/.claude/settings.json
# lacks "skipDangerousModePermissionPrompt": true, one line says new panes stop on
# the bypass warning screen. A plain run only reads that file; --user-settings yes (init-user-settings,
# asked once on a terminal) is the one way init writes it, backup first.
#
# Ends by printing two blocks a human pastes himself, since a plugin cannot
# reach either place:
#   1. the Bash permission block, for the project's .claude/settings.json.
#   2. the cloud block, for a cloud session's Setup script. The default
#      cloud image already ships Playwright and Chromium, so paste this
#      line only if <plugin>/bin/agent-runtime.sh browser prints none there:
#          npx playwright install --with-deps chromium || true
#      Skip it if this repo never runs in a cloud session.
set -eu
. "$(dirname "$0")/agent-roots.sh"

case "${1:-}" in
  -h|--help) awk 'NR > 1 { if (/^#/) print; else exit }' "$0"; exit 0;;
  --permission-audit) shift; exec nice python3 "$(dirname "$0")/agent_permission_audit.py" "$@";;
  --hub) shift; exec python3 "$(dirname "$0")/agent_child.py" hub-init "$@";;
esac

# Plugin on/off per repo or per user. Python does the JSON. Args: all|selected,
# then repo paths. All files are checked first; any bad one = exit 1, no write.
scope_run() {
  python3 - "$@" <<'PY'
import json, os, shutil, sys

KEY = "auto-pipeline@auto-pipeline"
scope, repos = sys.argv[1], sys.argv[2:]
cfg = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
user = os.path.join(cfg, "settings.json")

def load(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path) as fh:
            text = fh.read()
        data = json.loads(text) if text.strip() else {}
    except ValueError as exc:
        sys.stderr.write("agent-init.sh: %s is not valid JSON (%s). Nothing written.\n" % (path, exc))
        sys.exit(1)
    if not isinstance(data, dict) or not isinstance(data.get("enabledPlugins", {}), dict):
        sys.stderr.write("agent-init.sh: %s has the wrong shape (enabledPlugins). Nothing written.\n" % path)
        sys.exit(1)
    return data

jobs = []
if scope == "selected":
    for r in repos:
        jobs.append((os.path.join(r, ".claude", "settings.json"), True, False))
    jobs.append((user, False, True))
else:
    jobs.append((user, True, True))
loaded = [(p, v, b, load(p)) for p, v, b in jobs]
for path, value, backup, data in loaded:
    ep = data.setdefault("enabledPlugins", {})
    if ep.get(KEY) is value:
        print("kept: %s (%s already %s)" % (path, KEY, str(value).lower()))
        continue
    existed = os.path.exists(path)
    ep[KEY] = value
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if backup and existed:
        shutil.copy2(path, path + ".bak")
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)
    print("updated: %s (%s set to %s)" % (path, KEY, str(value).lower()))
PY
}

SCOPE=""

ADD_PERMS=0
NO_MEASURE=""
NO_BRANCH=""
HERE=0
UPGRADE=0
US_MODE=""
US_SHOW=0
MEMDIR=0
TMREC=0
US_ARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --mode|--auto-update)
      echo "agent-init.sh: $1 is gone: settings change only in /plugin -> Installed -> auto-pipeline -> Configure" >&2
      exit 2;;
    --add-permissions) ADD_PERMS=1; shift;;
    --no-measure) NO_MEASURE="--no-measure"; shift;;
    --no-branch) NO_BRANCH="--no-branch"; shift;;
    --here) HERE=1; shift;;
    --upgrade) UPGRADE=1; shift;;
    --user-settings)
      case "${2:-}" in
        yes|no|ask) US_MODE="$2";;
        *) echo "agent-init.sh: --user-settings must be yes, no or ask, got: ${2:-}" >&2; exit 2;;
      esac
      shift 2;;
    --user-settings-show) US_SHOW=1; shift;;
    --memory-dir) MEMDIR=1; shift;;
    --task-manager) TMREC=1; shift;;
    --repo|--prod-db|--machines|--cleanup-days)
      [ $# -ge 2 ] || { echo "agent-init.sh: $1 needs a value" >&2; exit 2; }
      US_ARGS+=("$1" "$2"); shift 2;;
    --scope)
      case "${2:-}" in
        all|selected) SCOPE="$2";;
        *) echo "agent-init.sh: --scope must be all or selected, got: ${2:-}" >&2; exit 2;;
      esac
      shift 2;;
    *) break;;
  esac
done

if [ -n "$SCOPE" ]; then
  if [ "$SCOPE" = selected ]; then
    if [ $# -eq 0 ]; then
      echo "agent-init.sh: --scope selected needs at least one repo path" >&2
      exit 2
    fi
    for d in "$@"; do
      [ -d "$d" ] || { echo "agent-init.sh: no such directory: $d" >&2; exit 2; }
    done
  fi
  scope_run "$SCOPE" "$@"
  exit $?
fi

TARGET="${1:-}"
if [ -n "$TARGET" ] && [ ! -d "$TARGET" ]; then
  echo "agent-init.sh: no such directory: $TARGET" >&2
  exit 2
fi

roots_read "$TARGET"
ROOT="$PROJECT_ROOT"

# init-user-settings: the user-level settings file, only after a yes (logic in agent_user_settings.py)
user_settings() {
  local mode="$1"; shift
  local kind
  kind=$("$PLUGIN_ROOT/bin/agent-runtime.sh" kind 2>/dev/null </dev/null) || kind=plain
  [ -n "$kind" ] || kind=plain
  python3 "$PLUGIN_ROOT/bin/agent_user_settings.py" apply --mode "$mode" --runtime "$kind" "$@"
}
if [ "$MEMDIR" = 1 ]; then
  python3 "$PLUGIN_ROOT/bin/agent_memory_dir.py" apply --repo "${TARGET:-$PWD}"
  _mrc=$?
  # --task-manager (only dispatch passes it, right after `orca worktree create`, on the machine that holds the worktree,
  # a shell pane for a remote one; a human's plain --memory-dir never writes it): in a linked worktree also the tm-pane record in the worktree's own agent_state.txt. The default tab that
  # `worktree create` opens, and any pane an orca restore or a reload reopens, start with no AGENT_ROLE; the record
  # is how they still know they are "<task> Task Manager" (resume-keeps-name).
  _wd=$(cd "${TARGET:-$PWD}" 2>/dev/null && pwd -P) || _wd=""
  if [ -n "$_wd" ]; then
    _gd=$(git -C "$_wd" rev-parse --absolute-git-dir 2>/dev/null) || _gd=""
    _gc=$(git -C "$_wd" rev-parse --path-format=absolute --git-common-dir 2>/dev/null) || _gc=""
    if [ "$TMREC" = 1 ] && [ -n "$_gd" ] && [ -n "$_gc" ] && [ "$_gd" != "$_gc" ]; then
      tm_record_write "$_wd" "${_wd##*/}" init || echo "agent-init.sh: could not write the task manager record in $_wd/agent_state.txt" >&2
    fi
  fi
  exit $_mrc
fi
if [ "$US_SHOW" = 1 ]; then
  python3 "$PLUGIN_ROOT/bin/agent_user_settings.py" prod-db --repo "$ROOT"
  exit $?
fi
if [ -n "$US_MODE" ]; then
  case " ${US_ARGS[*]:-} " in *" --repo "*) ;; *) US_ARGS+=(--repo "$ROOT");; esac
  user_settings "$US_MODE" "${US_ARGS[@]}"
  exit $?
fi
# --here: write inside the given tree (its git toplevel), never the main worktree
if [ "$HERE" = 1 ] && [ -n "$TARGET" ]; then
  ROOT=$(git -C "$TARGET" rev-parse --show-toplevel 2>/dev/null || true)
  [ -n "$ROOT" ] || ROOT=$(cd "$TARGET" && pwd -P)
fi

# Merge the permission block into <root>/.claude/settings.json. Python does the
# JSON, so it is never edited by hand. Exit 0 = merged or already there,
# 1 = file not valid JSON or wrong shape (nothing written).
add_permissions() {
  python3 - "$ROOT/.claude/settings.json" <<'PY'
import json, os, sys

RULES = [
    "Bash(git push origin --delete *)",
    "Bash(git branch -d *)",
    "Bash(git worktree remove *)",
    "Bash(git worktree prune)",
    "Bash(orca worktree rm *)",
    "Bash(orca terminal close *)"
]
path = sys.argv[1]
data = {}
if os.path.exists(path):
    try:
        with open(path) as fh:
            text = fh.read()
        data = json.loads(text) if text.strip() else {}
    except ValueError as exc:
        sys.stderr.write("agent-init.sh: %s is not valid JSON (%s). Nothing written. Fix it, or paste the block yourself.\n" % (path, exc))
        sys.exit(1)
if not isinstance(data, dict):
    sys.stderr.write("agent-init.sh: %s is not a JSON object. Nothing written.\n" % path)
    sys.exit(1)
perms = data.setdefault("permissions", {})
if not isinstance(perms, dict):
    sys.stderr.write("agent-init.sh: permissions in %s is not an object. Nothing written.\n" % path)
    sys.exit(1)
allow = perms.setdefault("allow", [])
if not isinstance(allow, list):
    sys.stderr.write("agent-init.sh: permissions.allow in %s is not a list. Nothing written.\n" % path)
    sys.exit(1)
added = [r for r in RULES if r not in allow]
if not added and os.path.exists(path):
    print("kept: .claude/settings.json (permissions already there)")
    sys.exit(0)
allow.extend(added)
os.makedirs(os.path.dirname(path), exist_ok=True)
tmp = path + ".tmp"
with open(tmp, "w") as fh:
    json.dump(data, fh, indent=2)
    fh.write("\n")
os.replace(tmp, path)
print("updated: .claude/settings.json (%d permission rules added)" % len(added))
PY
}

ask_add_permissions() {
  [ -t 0 ] || return 0
  printf 'Add these permissions to .claude/settings.json for you? (yes/no) [no]: ' >&2
  ans=""
  read -r ans || ans=""
  ans=$(printf '%s' "$ans" | tr '[:upper:]' '[:lower:]')
  case "$ans" in
    y|yes) add_permissions || true;;
  esac
}

file_empty() {
  name="$1"
  path="$ROOT/$name"
  if [ -e "$path" ]; then
    echo "kept: $name"
  else
    : > "$path" || return 1
    echo "created: $name"
  fi
}

skip_warning_line() {
  local pm
  pm=$(python3 "$PLUGIN_ROOT/bin/agent_conf.py" get permission_mode 2>/dev/null </dev/null) || pm=""
  [ "$pm" = "bypassPermissions" ] || return 0
  if python3 - "$HOME/.claude/settings.json" <<'PY'
import json, sys
try:
    with open(sys.argv[1]) as f:
        d = json.load(f)
    ok = isinstance(d, dict) and d.get("skipDangerousModePermissionPrompt") is True
except Exception:
    ok = False
sys.exit(0 if ok else 1)
PY
  then
    return 0
  fi
  echo 'Note: new panes stop on the bypass warning screen until you add this to ~/.claude/settings.json yourself (this script never writes it): "skipDangerousModePermissionPrompt": true'
}

dir_secrets() {
  path="$ROOT/.secrets"
  if [ -d "$path" ]; then
    echo "kept: .secrets/"
  else
    mkdir -p "$path" || return 1
    echo "created: .secrets/"
  fi
}

file_agents_md() {
  path="$ROOT/AGENTS.md"
  local tail_txt=" first. No work until the quiz says PASS." vfpre vfsuf generic cfg cfgp rel folder rc isgeneric
  vfpre="\"\$(printf '%s\\n' \""
  vfsuf="\"/*/ | sort -V | tail -n 1)bin/agent-start.sh\""
  generic="Run the auto-pipeline plugin's bin/agent-start.sh$tail_txt"
  # The line must stay true after a plugin update and on every machine: a cache install
  # (<config>/plugins/cache/<m>/<n>/<version>) names the folder above the version, with the config folder unexpanded,
  # and the line resolves the newest version when it is run (printf, so an empty folder gives a missing absolute path
  # and fails loudly); a cache outside the config folder is named absolute; a packed plugin is relative; a dev checkout
  # (--plugin-dir, a worktree) is never written, its path dies with the checkout.
  cfg="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
  cfgp=$(cd "$cfg" 2>/dev/null && pwd -P) || cfgp="$cfg"
  isgeneric=0
  case "$PLUGIN_ROOT" in
    "$ROOT"/*) line="Run ${PLUGIN_ROOT#"$ROOT"/}/bin/agent-start.sh$tail_txt";;
    "$cfg"/plugins/cache/*/*/*|"$cfgp"/plugins/cache/*/*/*)
      rel="${PLUGIN_ROOT%/*}"; rel="${rel#"$cfg"/}"; rel="${rel#"$cfgp"/}"
      folder='${CLAUDE_CONFIG_DIR:-$HOME/.claude}'"/$rel"
      line="Run $vfpre$folder$vfsuf$tail_txt";;
    */plugins/cache/*/*/*) line="Run $vfpre${PLUGIN_ROOT%/*}$vfsuf$tail_txt";;
    *) line="$generic"; isgeneric=1;;
  esac
  # a symlink (to CLAUDE.md) is never written through
  if [ -L "$path" ]; then return 0; fi
  if [ -e "$path" ]; then
    # refresh in place the lines this script generated earlier (one path form, the version-free form, the generic
    # line; CRLF ends accepted), repeated ones collapse into the first; any other line is the user's and stays. A
    # generic (dev) run keeps a version-free line that is there. awk exits 0 changed, 2 found and equal, 1 none found.
    rc=0
    AGENTS_LINE="$line" AGENTS_TAIL="$tail_txt" AGENTS_GENERIC_LINE="$generic" AGENTS_IS_GENERIC="$isgeneric" \
      AGENTS_VFPRE="$vfpre" AGENTS_VFSUF="$vfsuf" awk '
      BEGIN { l = ENVIRON["AGENTS_LINE"]; t = ENVIRON["AGENTS_TAIL"]; n = length(t); gen = ENVIRON["AGENTS_GENERIC_LINE"]
              isg = ENVIRON["AGENTS_IS_GENERIC"]; pre = ENVIRON["AGENTS_VFPRE"]; suf = ENVIRON["AGENTS_VFSUF"]
              bad = "&;|$<>(){}*!" sprintf("%c%c%c", 34, 39, 96); cnt = 0; first = 0; drop = 0 }
      function isgen(b,   mid, p, i, kk, f) {
        if (substr(b, 1, 4) != "Run " || length(b) <= n + 4 || substr(b, length(b) - n + 1) != t) return 0
        if (b == gen) return 1
        mid = substr(b, 5, length(b) - 4 - n)
        if (index(mid, pre) == 1) {
          if (length(mid) > length(pre) + length(suf) && substr(mid, length(mid) - length(suf) + 1) == suf) {
            f = substr(mid, length(pre) + 1, length(mid) - length(pre) - length(suf))
            if (index(f, "\"") == 0 && index(f, "`") == 0 && index(f, ";") == 0 && index(f, "&") == 0 && index(f, "|") == 0 && index(f, "$(") == 0) return 2
          }
          return 0
        }
        kk = length("/bin/agent-start.sh")
        if (length(mid) <= kk || substr(mid, length(mid) - kk + 1) != "/bin/agent-start.sh") return 0
        p = substr(mid, 1, length(mid) - kk)
        for (i = 1; i <= length(p); i++) if (index(bad, substr(p, i, 1))) return 0
        if (substr(p, 1, 1) != "/" && index(p, " ")) return 0
        return 1
      }
      { raw = $0; cr = ""; if (sub(/\r$/, "")) cr = "\r"; k = isgen($0)
        cnt++; out[cnt] = raw; kind[cnt] = k; body[cnt] = $0; crs[cnt] = cr
        if (k) { if (!first) first = cnt; else drop++ ; if (k == 2 && vf == "") vf = $0 } }
      END { if (!first) exit 1
            eff = (isg == 1 && vf != "") ? vf : l; ch = (drop > 0 || body[first] != eff)
            for (i = 1; i <= cnt; i++) {
              if (kind[i] && i != first) continue
              if (i == first) print eff crs[i]; else print out[i]
            }
            exit ch ? 0 : 2 }' "$path" > "$path.tmp.$$" || rc=$?
    if [ "$rc" = 0 ]; then
      cat "$path.tmp.$$" > "$path" || { rm -f "${path:?}.tmp.$$"; return 1; }
      rm -f "${path:?}.tmp.$$"
      echo "updated: AGENTS.md"
      return 0
    fi
    rm -f "${path:?}.tmp.$$"
    if [ "$rc" = 2 ]; then
      echo "kept: AGENTS.md"
    elif [ "$UPGRADE" = 1 ]; then
      return 0   # init-on-upgrade never appends: an AGENTS.md of the user's own stays as it is
    else
      printf '%s\n' "$line" >> "$path" || return 1
      echo "appended: AGENTS.md"
    fi
  else
    printf '%s\n' "$line" > "$path" || return 1
    echo "created: AGENTS.md"
  fi
}

file_gitignore() {
  path="$ROOT/.gitignore"
  if [ -e "$path" ]; then
    status="kept"
  else
    : > "$path" || return 1
    status="created"
  fi
  for pat in ".secrets/" "agent_state.txt" "agent_monitor.txt" "agent_monitor.txt.tmp.*" ".auto-pipeline/" ".claude/worktrees/"; do
    grep -qxF "$pat" "$path" 2>/dev/null || printf '%s\n' "$pat" >> "$path" || return 1
  done
  echo "$status: .gitignore"
}

repo_conf() {
  local cap
  cap=$(setting max_usage_percent 2>/dev/null) || cap=80
  case "$cap" in ''|*[!0-9]*) cap=80;; esac
  python3 "$(dirname "$0")/agent_repo_init.py" "$ROOT" $NO_MEASURE $NO_BRANCH --cap "$cap" \
    --resources "$(dirname "$0")/agent-resources.sh" </dev/null \
    || { echo "agent_repo.conf: scan failed, nothing written"; return 1; }
}

# repo_steps: the ONE entry point of the repo-level init steps (idempotent, merge only). A plain init and
# the init-on-upgrade run (--upgrade) both call it: a step added here joins both by itself.
repo_steps() {
  local rc=0
  file_empty agent_todo.txt || rc=1   # not under set -e here (callers use ||)
  file_empty agent_completed.txt || rc=1   # not under set -e here (callers use ||)
  file_empty agent_ideas.txt || rc=1   # not under set -e here (callers use ||)
  file_empty agent_worktree.txt || rc=1   # not under set -e here (callers use ||)
  dir_secrets || rc=1   # not under set -e here (callers use ||)
  file_agents_md || rc=1   # not under set -e here (callers use ||)
  file_gitignore || rc=1   # not under set -e here (callers use ||)
  repo_conf || rc=1
  # the agent files are git-ignored by the place of agent_repo.conf (data: all five lines; tree, the cloud: none)
  python3 "$(dirname "$0")/agent_share.py" "$ROOT" ignore </dev/null 2>/dev/null || true
  # memory-symlink-dir: under Orca the memory dir goes through a symlink and every memory write asks; the repo's
  # git-ignored .claude/settings.local.json gets autoMemoryDirectory (a plain terminal: nothing). A refusal is said.
  python3 "$PLUGIN_ROOT/bin/agent_memory_dir.py" apply --repo "$ROOT" </dev/null || { echo "memory dir: not written (see the line above)."; rc=1; }
  enable_in_repo || rc=1
  return $rc
}

# Install scope "selected" (the user entry enabledPlugins["auto-pipeline@auto-pipeline"] is false): a repo that init sets
# up is turned on for itself, the same as --scope selected <repo>. Scope all, no entry, or already on: nothing.
enable_in_repo() {
  local need
  need=$(python3 - "$ROOT" <<'PY' 2>/dev/null
import json, os, sys
KEY = "auto-pipeline@auto-pipeline"
cfg = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
def entry(path):
    try:
        with open(path) as fh:
            d = json.load(fh)
        return d.get("enabledPlugins", {}).get(KEY)
    except Exception:
        return None
if entry(os.path.join(cfg, "settings.json")) is False:
    loc = entry(os.path.join(sys.argv[1], ".claude", "settings.local.json"))
    if loc is False:
        print("local-off")
    elif loc is not True and entry(os.path.join(sys.argv[1], ".claude", "settings.json")) is not True:
        print("enable")
PY
) || need=""
  if [ "$need" = local-off ]; then
    echo "plugin not enabled for this repo: .claude/settings.local.json turns it off here and overrides .claude/settings.json (remove that entry to turn it on)"
    return 0
  fi
  [ "$need" = enable ] || return 0
  scope_run selected "$ROOT" || return 1
  echo "plugin enabled for this repo: install scope is selected, so .claude/settings.json now turns auto-pipeline on here"
}

# tracked_snap: "<path> <blob hash>" of every tracked file that differs from the index (nothing outside a git repo).
tracked_snap() {
  local f h
  git -C "$ROOT" ls-files -m 2>/dev/null | while IFS= read -r f; do
    [ -f "$ROOT/$f" ] || continue
    h=$(git -C "$ROOT" hash-object -- "$ROOT/$f" 2>/dev/null) && printf '%s %s\n' "$f" "$h"
  done
}

# The tracked paths repo_steps may write (agent_*.txt, agent_repo.conf, AGENTS.md, .gitignore, .claude/settings.json).
# Only these are ever auto-committed; any other modified tracked file at report time (a user edit made during the
# start window) means no commit, only the line.
INIT_WRITES="agent_repo.conf .gitignore AGENTS.md .claude/settings.json agent_todo.txt agent_completed.txt agent_ideas.txt agent_worktree.txt"

# tracked_report: after the upgrade steps, a tracked file init changed never stays a silent dirty tree. Args: the
# snapshot from before, "clean" or "dirty" (the whole tree before). Clean before, on the working branch, no signing
# prompt possible, and every changed tracked file one of INIT_WRITES: commit only those paths (never push). Any other
# case, or a failed commit: one line with the exact commit command. Untracked and git-ignored files need no line.
tracked_report() {
  local before="$1" state="$2" after f files="" quoted="" cur wb msg q ok=1 sig paths=()
  git -C "$ROOT" rev-parse --git-dir >/dev/null 2>&1 || return 0
  after=$(tracked_snap)
  while IFS= read -r f; do
    [ -n "$f" ] || continue
    case "
$before
" in *"
$f
"*) continue;; esac
    f=${f% *}
    paths+=("$f"); files="${files:+$files }$f"
    printf -v q '%q' "$f"; quoted="${quoted:+$quoted }$q"
    case " $INIT_WRITES " in *" $f "*) ;; *) ok=0;; esac
  done <<EOF_AFTER
$after
EOF_AFTER
  [ -n "$files" ] || return 0
  msg="auto-pipeline init on upgrade: $files"
  if [ "$state" = clean ] && [ "$ok" = 1 ]; then
    cur=$(git -C "$ROOT" symbolic-ref --short -q HEAD 2>/dev/null) || cur=""
    wb=$(python3 "$PLUGIN_ROOT/bin/agent_conf.py" stored-working-branch "$ROOT" 2>/dev/null </dev/null) || wb=""
    sig=$(git -C "$ROOT" config --type=bool --get commit.gpgsign 2>/dev/null) || sig=""
    if [ -n "$cur" ] && [ "$cur" = "$wb" ] && [ "$sig" != true ] \
       && GIT_TERMINAL_PROMPT=0 GIT_EDITOR=true git -C "$ROOT" add -- "${paths[@]}" >/dev/null 2>&1 \
       && GIT_TERMINAL_PROMPT=0 GIT_EDITOR=true git -C "$ROOT" commit -q --no-verify -m "$msg" -- "${paths[@]}" </dev/null >/dev/null 2>&1; then
      echo "auto-pipeline: init on upgrade: committed (not pushed) the tracked files init changed: $files"
      return 0
    fi
  fi
  echo "auto-pipeline: init on upgrade: tracked files changed, not committed: $files. Commit them: git add -- $quoted && git commit -m \"$msg\" -- $quoted"
}

# init-on-upgrade: repo_steps again after a plugin update, then the user level. Prints one line per change only.
upgrade_run() {
  local gd="$PROJECT_GITDIR" bk f out line changed=0 kind uo rc=0 q rec key printed=""
  bk="$gd/agent_init_backup/$(date +%Y%m%d-%H%M%S)-$$"
  mkdir -p "$bk" 2>/dev/null || bk=""
  if [ -n "$bk" ]; then
    for f in agent_repo.conf .gitignore AGENTS.md; do
      [ -f "$ROOT/$f" ] && cp -p "$ROOT/$f" "$bk/$f"
    done
  fi
  local tstate=dirty tbefore
  git -C "$ROOT" rev-parse --git-dir >/dev/null 2>&1 && [ -z "$(git -C "$ROOT" status --porcelain 2>/dev/null)" ] && tstate=clean
  tbefore=$(tracked_snap)
  out=$(repo_steps 2>&1) || rc=$?
  local keys=""
  while IFS= read -r line; do
    case "$line" in
      ""|kept:*|"agent_repo.conf: kept"|"memory dir: unchanged"*|"memory dir: "*"nothing written"*|"memory dir: "*"nothing to fix"*) ;;
      "agent_repo.conf: added "*) keys="${keys:+$keys, }${line#agent_repo.conf: added }"; changed=1;;   # the new conf keys on one line
      *) echo "auto-pipeline: init on upgrade: $line"; printed="$printed|$line"; changed=1;;
    esac
  done <<EOF_STEPS
$out
EOF_STEPS
  [ -z "$keys" ] || echo "auto-pipeline: init on upgrade: agent_repo.conf: added $keys"
  if [ -n "$bk" ]; then
    for f in agent_repo.conf .gitignore AGENTS.md; do
      if [ -f "$bk/$f" ] && ! cmp -s "$bk/$f" "$ROOT/$f"; then
        case "$printed" in *"$f"*) ;; *) echo "auto-pipeline: init on upgrade: updated: $f";; esac
        changed=1
      fi
    done
    if [ "$changed" = 1 ]; then
      echo "auto-pipeline: init on upgrade: backup of the touched files: $bk"
    else
      rm -rf "${bk:?}" 2>/dev/null
      rmdir "${gd:?}/agent_init_backup" 2>/dev/null || true
    fi
  fi
  tracked_report "$tbefore" "$tstate"
  kind=$("$PLUGIN_ROOT/bin/agent-runtime.sh" kind 2>/dev/null </dev/null) || kind=plain
  [ -n "$kind" ] || kind=plain
  uo=$(python3 "$PLUGIN_ROOT/bin/agent_user_settings.py" reapply --runtime "$kind" --repo "$ROOT" 2>&1 </dev/null) || {
    echo "auto-pipeline: init on upgrade: user settings not re-applied: $uo"; uo=""; }
  while IFS= read -r line; do
    case "$line" in
      "") ;;
      ASK"$(printf '\t')"*)
        IFS=$'\t' read -r _ q rec key <<<"$line"
        # marked as asked only after the question is really filed: a failure is said and tried again next update
        if (cd "$ROOT" && "$PLUGIN_ROOT/bin/agent-file.sh" ask "$q" --rec "$rec" >/dev/null 2>&1); then
          python3 "$PLUGIN_ROOT/bin/agent_user_settings.py" asked --key "$key" </dev/null >/dev/null 2>&1 || true
        else
          echo "auto-pipeline: init on upgrade: user settings: the production DB question could not be filed (agent-file.sh ask failed), it is tried again at the next update"
        fi;;
      *) echo "$line";;
    esac
  done <<EOF_USER
$uo
EOF_USER
  return $rc
}

if [ "$ADD_PERMS" = 1 ]; then
  add_permissions
  exit $?
fi

if [ "$UPGRADE" = 1 ]; then
  upgrade_run
  exit $?
fi

repo_steps || exit 1   # a failing step stops a plain init (the cloud pack relies on it); only --upgrade is soft

# production DB: when nothing says so (no .secrets read-only file, no PROD key name in an .env file, no real_data fact),
# a terminal init asks once. No terminal = no question. The answer is remembered (git dir marker, and real_data on yes).
if [ -t 0 ] && [ "$(python3 "$PLUGIN_ROOT/bin/agent_repo_init.py" "$ROOT" --prod-state </dev/null 2>/dev/null)" = unknown ]; then
  printf 'Does this repo reach a production DB? (y/N) ' >&2
  pdb=""
  read -r pdb || pdb=""
  case "$pdb" in
    y|Y|yes|YES|Yes) python3 "$PLUGIN_ROOT/bin/agent_repo_init.py" "$ROOT" --prod-answer yes </dev/null; echo "real_data: set (you said this repo reaches a production DB)";;
    *) python3 "$PLUGIN_ROOT/bin/agent_repo_init.py" "$ROOT" --prod-answer no </dev/null;;
  esac
fi

skip_warning_line

cat <<'BLOCK'
{
  "permissions": {
    "allow": [
      "Bash(git push origin --delete *)",
      "Bash(git branch -d *)",
      "Bash(git worktree remove *)",
      "Bash(git worktree prune)",
      "Bash(orca worktree rm *)",
      "Bash(orca terminal close *)"
    ]
  }
}
BLOCK

echo "Those permission rules go into .claude/settings.json in this project."
echo "A plugin cannot add permission rules by itself: either paste the block, or run $PLUGIN_ROOT/bin/agent-init.sh --add-permissions and it merges them for you."
ask_add_permissions
# one question on a terminal; no terminal = no (prints the block, writes nothing)
if [ -t 0 ]; then
  user_settings ask --repo "$ROOT" ${US_ARGS[@]+"${US_ARGS[@]}"} || true
else
  echo "User settings (auto mode, pipeline allow lines): not written. Run $PLUGIN_ROOT/bin/agent-init.sh --user-settings yes to merge them (backup first), or --user-settings no to see the block."
fi
if [ -n "$NO_BRANCH" ]; then wb_cmd=stored-working-branch; else wb_cmd=working-branch; fi
wb_allow=$(python3 "$PLUGIN_ROOT/bin/agent_conf.py" "$wb_cmd" "$ROOT" 2>/dev/null </dev/null) || wb_allow=""
[ -n "$wb_allow" ] || wb_allow="<your working branch>"
echo "For the steps a CEO orders in this repo (publish, merge): print the allow lines with $PLUGIN_ROOT/bin/agent-settings.sh allow-block and add them yourself; the plugin never writes them (rules/ceo.md)."
echo "Optional: if the auto-mode classifier denies the push of your working branch, also allow \"Bash(git push origin $wb_allow)\"."

echo "For cloud sessions (claude.ai/code): the default cloud image already ships Playwright and Chromium. Paste this into the cloud environment's Setup script only if $PLUGIN_ROOT/bin/agent-runtime.sh browser prints none there, it is not a repo file, a plugin cannot set it:"
echo "npx playwright install --with-deps chromium || true"
echo "Skip this if you never run this repo in a cloud session."

python3 "$PLUGIN_ROOT/bin/agent_conf.py" migrate "$ROOT" 2>/dev/null </dev/null || true
python3 "$PLUGIN_ROOT/bin/agent_update.py" sync "$ROOT" 2>/dev/null </dev/null || true
echo "settings: /plugin -> Installed -> auto-pipeline -> Configure"
echo "Setup done. /auto-pipeline:settings shows the settings; it never changes them."
echo "Main commands: /auto-pipeline:todo (see all open tasks), /auto-pipeline:question (answer the agents' questions)."
