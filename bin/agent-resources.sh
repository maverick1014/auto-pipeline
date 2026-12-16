#!/usr/bin/env bash
# agent-resources.sh — RAM and CPU readers, sourced by other scripts.
#
#   . ./agent-resources.sh
#   ram_used              -> percent used, or -1 when it cannot tell
#   cpu_used               -> percent used, or -1 when it cannot tell
#   resources_read         -> reads once into RAM_USED and CPU_USED (skips if already set)
#   resources_line <cap>   -> "RESOURCES: RAM <n>% CPU <n>% (cap <n>%) -> OK" or "-> OVER CAP"
#   resources_ok <cap>     -> exit 0 when both readings are under the cap
#
# AGENT_FAKE_RAM and AGENT_FAKE_CPU, when set, replace the real readings.
# Meant to be sourced, not executed directly.
#
#   ./agent-resources.sh relief          run this file directly with this one
#                                        argument (S4) to bring load back under cap
#   ./agent-resources.sh stop-leftovers  run directly: stops only the pipeline's own
#                                        leftovers (finished test watches, orphan
#                                        watches, idle build daemons of this repo), prints "stopped ..." lines, no
#                                        human table, no RESOURCES line, no RAM/CPU read
#
# relief stops only what the pipeline owns: test-run watches
# (agent-watch.sh --all), and watches of repos with no live main manager. It never touches a process it
# does not own — the human's apps, other repos' sessions, Gradle or node
# runners are only ever listed in one table for the human to act on.
#
# AGENT_RELIEF_ONLY_UNDER=<folder>: relief only touches a process whose
# command line or working folder lies under that folder (checked against the
# folder as given and its resolved form, cd -P, for /var vs /private/var).
# Unset or empty -> everything, as before. Every kill path stops a loop's
# children too (a TERM to the loop pid alone can leave its `sleep` running
# for minutes).
#
# AGENT_RELIEF_REPO=<folder> (stop-leftovers only; relief never sets it):
# the orphan-watch pass leaves alone every watch whose repo root is not
# that folder (real paths compared). A watch whose folder is gone has no
# repo root: it is left alone too, unless its old working folder lies under
# that folder. Unset or empty -> every repo, as before.

ram_used() {
  if [ -n "${AGENT_FAKE_RAM:-}" ]; then echo "$AGENT_FAKE_RAM"; return; fi
  if [ "$(uname)" = Darwin ]; then
    f=$(memory_pressure 2>/dev/null | awk -F': ' '/free percentage/{gsub("%","",$2);print $2}')
    [ -n "$f" ] && echo $((100 - f)) || echo -1
  else
    awk '/MemTotal/{t=$2}/MemAvailable/{a=$2}END{if(t)printf "%d",(t-a)*100/t; else print -1}' /proc/meminfo
  fi
}
cpu_used() {
  if [ -n "${AGENT_FAKE_CPU:-}" ]; then echo "$AGENT_FAKE_CPU"; return; fi
  if [ "$(uname)" = Darwin ]; then
    i=$(top -l 2 -n 0 -s 1 2>/dev/null | awk '/CPU usage/{idle=$7}END{gsub("%","",idle);print idle}')
    [ -n "$i" ] && printf '%d\n' "${i%.*}" | awk '{print 100-$1}' || echo -1
  else
    read -r _ a b c d _ < /proc/stat; sleep 1; read -r _ a2 b2 c2 d2 _ < /proc/stat
    t=$(( (a2+b2+c2+d2)-(a+b+c+d) )); id=$(( d2-d ))
    [ "$t" -gt 0 ] && echo $(( (t-id)*100/t )) || echo -1
  fi
}

resources_read() {
  [ -n "${RAM_USED:-}" ] || RAM_USED=$(ram_used)
  [ -n "${CPU_USED:-}" ] || CPU_USED=$(cpu_used)
}

resources_line() {
  cap=$1
  resources_read
  r=$RAM_USED; c=$CPU_USED
  if [ "$r" -gt "$cap" ] || [ "$c" -gt "$cap" ]; then
    echo "RESOURCES: RAM ${r}% CPU ${c}% (cap ${cap}%) -> OVER CAP"
  else
    echo "RESOURCES: RAM ${r}% CPU ${c}% (cap ${cap}%) -> OK"
  fi
}

resources_ok() {
  cap=$1
  resources_read
  [ "$RAM_USED" -le "$cap" ] && [ "$CPU_USED" -le "$cap" ]
}

# ---- relief: only runs when this file is executed directly (see foot) ----

# AGENT_RELIEF_ONLY_UNDER=<folder>: true when $1 (a pid) is in scope --
# either its command line or its working folder lies under that folder.
# "Under" is a path boundary, not a plain substring (scope_a does not hold
# scope_abc): the cwd must equal the folder or start with "<folder>/", and
# the command line must contain "<folder>/".
# $2, when given, is a cwd already read by the caller (skips a second lsof).
# Unset/empty scope -> always in scope. Checked against the folder as given
# and its resolved form (cd -P), since a temp folder can resolve differently
# on macOS (/var vs /private/var).
relief_scope_ok() {
  pid=$1
  cwd=${2:-}
  scope="${AGENT_RELIEF_ONLY_UNDER:-}"
  [ -n "$scope" ] || return 0

  [ -n "$cwd" ] || cwd=$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | awk '/^n/{print substr($0,2); exit}')
  args=$(ps -o args= -p "$pid" 2>/dev/null || true)

  resolved=""
  if [ -d "$scope" ]; then
    resolved=$(cd -P "$scope" 2>/dev/null && pwd) || resolved=""
  fi

  for folder in "$scope" "$resolved"; do
    [ -n "$folder" ] || continue
    [ "$cwd" = "$folder" ] && return 0
    case "$cwd" in "$folder"/*) return 0 ;; esac
    case "$args" in *"$folder"/*) return 0 ;; esac
  done
  return 1
}

# Stops a loop pid and the children it left running: read `pgrep -P` before
# killing the loop, kill the loop, then kill those children. A TERM to the
# loop alone can leave its `sleep` running for minutes.
relief_stop_loop() {
  pid=$1
  children=$(pgrep -P "$pid" 2>/dev/null || true)
  kill "$pid" 2>/dev/null
  rc=$?
  for child in $children; do
    kill "$child" 2>/dev/null || true
  done
  return $rc
}

# Kills every "auto_pipeline_*/plugin/bin/agent-watch.sh|agent_watch.py" process:
# watches a test run started and left behind. This pattern only ever matches a
# throwaway test copy's own plugin tree, never a real install.
relief_kill_test_watches() {
  pids=$(pgrep -f 'auto_pipeline_[a-z0-9_]*/plugin/bin/agent[-_]watch\.(sh|py) --all' 2>/dev/null || true)
  n=0
  for pid in $pids; do
    relief_scope_ok "$pid" || continue
    relief_stop_loop "$pid" && n=$((n + 1))
  done
  echo "stopped $n test watches"
}

# Kills the test watches whose test is over: the same processes as
# relief_kill_test_watches, but only those whose ".../auto_pipeline_<x>"
# folder (taken out of the command line) no longer exists. A test still
# running keeps its loop. A folder that cannot be told (not an absolute path)
# is kept. Prints the count, also when it is 0.
relief_kill_finished_test_watches() {
  pids=$(pgrep -f 'auto_pipeline_[a-z0-9_]*/plugin/bin/agent[-_]watch\.(sh|py) --all' 2>/dev/null || true)
  n=0
  for pid in $pids; do
    relief_scope_ok "$pid" || continue
    test_args=$(ps -o args= -p "$pid" 2>/dev/null || true)
    test_folder=$(printf '%s\n' "$test_args" \
      | sed -En 's#(^|.*[[:space:]])([^[:space:]]*auto_pipeline_[a-z0-9_]*)/plugin/bin/agent[-_]watch\.(sh|py).*#\2#p' \
      | head -n 1)
    case "$test_folder" in /*) ;; *) continue ;; esac
    [ -e "$test_folder" ] && continue
    relief_stop_loop "$pid" && n=$((n + 1))
  done
  echo "stopped $n finished test watches"
}

# $1 resolved with cd -P when it exists, else as given (no trailing slash).
relief_realpath() {
  rp_in=${1%/}
  [ -n "$rp_in" ] || rp_in=$1
  ( cd -P "$rp_in" 2>/dev/null && pwd ) || echo "$rp_in"
}

# true when $1 is the folder $2 or lies under it.
relief_path_under() {
  case "$1" in "$2"|"$2"/*) return 0 ;; esac
  return 1
}

# Every other "agent-watch.sh --all" process still alive after
# relief_kill_test_watches: find the repo it watches, and stop it only when
# that repo's own main-manager lock is missing or its owner is dead.
relief_kill_orphan_watches() {
  if [ -n "${_RELIEF_ALL_WATCHES+x}" ]; then
    pids=$_RELIEF_ALL_WATCHES   # already asked by do_stop_leftovers
  else
    pids=$(pgrep -f 'agent[-_]watch\.(sh|py) --all' 2>/dev/null || true)
  fi
  only_repo="${AGENT_RELIEF_REPO:-}"
  only_repo_real=""
  if [ -n "$only_repo" ]; then
    only_repo=${only_repo%/}
    only_repo_real=$(relief_realpath "$only_repo")
  fi
  for pid in $pids; do
    # skip anything the test-watch pass above already owns/would have killed
    case "$(ps -o args= -p "$pid" 2>/dev/null)" in
      *auto_pipeline_*/plugin/bin/agent-watch.sh*|*auto_pipeline_*/plugin/bin/agent_watch.py*) continue ;;
    esac

    cwd=$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | awk '/^n/{print substr($0,2); exit}')
    [ -n "$cwd" ] || continue

    relief_scope_ok "$pid" "$cwd" || continue

    if [ ! -d "$cwd" ]; then
      # folder is gone (deleted E2E temp repo, deleted scratchpad clone):
      # nothing can run from a folder that no longer exists, so kill the
      # watch and any child it left running.
      # With AGENT_RELIEF_REPO set, only when that folder held it.
      if [ -n "$only_repo" ]; then
        relief_path_under "$cwd" "$only_repo" || relief_path_under "$cwd" "$only_repo_real" || continue
      fi
      relief_stop_loop "$pid"
      echo "stopped watch of $cwd (folder gone)"
      continue
    fi

    gitdir=$(git -C "$cwd" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)
    [ -n "$gitdir" ] || continue
    repo_root=$(git -C "$cwd" worktree list --porcelain 2>/dev/null \
                | awk '/^worktree /{print $2; exit}')
    [ -n "$repo_root" ] || repo_root=$(dirname "$gitdir")

    if [ -n "$only_repo" ]; then
      [ "$(relief_realpath "$repo_root")" = "$only_repo_real" ] || continue
    fi

    lock="$gitdir/agent_main.lock"
    lock_pid=""
    [ -f "$lock" ] && lock_pid=$(awk '{print $1; exit}' "$lock" 2>/dev/null || true)

    if [ -n "$lock_pid" ] && kill -0 "$lock_pid" 2>/dev/null; then
      continue
    fi

    repo_name=$(basename "$repo_root")
    relief_stop_loop "$pid"
    echo "stopped watch of $repo_name (no live main manager)"
  done
}

relief_what_suggest() {
  # $1 = comm (from ps -Ao rss,pcpu,pid,comm), $2 = full args for the same pid
  comm=$1; args=$2
  case "$comm" in
    *GradleDaemon*) echo "GradleDaemon|gradle --stop"; return ;;
  esac
  case "$args" in
    *GradleDaemon*) echo "GradleDaemon|gradle --stop"; return ;;
  esac
  case "$comm" in
    */claude|claude|*Claude*|*claude*)
      cwd=$(lsof -a -p "$pid_for_what" -d cwd -Fn 2>/dev/null | awk '/^n/{print substr($0,2); exit}')
      echo "claude session ${cwd:-?}|close from Orca if idle"; return ;;
  esac
  # Orca itself (the app and its helpers): a path under Orca.app/, or a comm
  # whose basename is exactly "Orca" or starts with "Orca Helper". A process
  # that merely has "orca" in a path (node vite in ~/orca/workspaces/...) is
  # not Orca, and falls through to the rows below.
  base=${comm##*/}
  case "$comm" in
    *Orca.app/*) echo "Orca|human decides"; return ;;
  esac
  case "$args" in
    *Orca.app/*) echo "Orca|human decides"; return ;;
  esac
  case "$base" in
    Orca|"Orca Helper"*) echo "Orca|human decides"; return ;;
  esac
  case "$comm" in
    node|*/node)
      case "$args" in
        *tsc*) echo "node tsc|let it finish"; return ;;
        *jest*) echo "node jest|let it finish"; return ;;
        *vite*) echo "node vite|let it finish"; return ;;
        *) echo "node|let it finish"; return ;;
      esac
      ;;
  esac
  echo "other|human decides"
}

relief_human_table() {
  echo "PROCESS | MB | CPU% | WHAT | SUGGEST"
  ps -Ao rss,pcpu,pid,comm 2>/dev/null | awk 'NR>1' | sort -rn -k1,1 | while read -r rss pcpu pid comm; do
    case "$comm" in
      /usr/libexec/*|/sbin/*|/System/*|kernel_task|launchd) continue ;;
    esac
    args=$(ps -o args= -p "$pid" 2>/dev/null || true)
    pid_for_what=$pid
    what_suggest=$(relief_what_suggest "$comm" "$args")
    what=${what_suggest%%|*}
    suggest=${what_suggest#*|}
    mb=$((rss / 1024))
    printf '%s | %s | %s | %s | %s\n' "$comm" "$mb" "$pcpu" "$what" "$suggest"
  done | head -8
}

do_relief() {
  relief_kill_test_watches
  relief_kill_orphan_watches
  relief_human_table
  resources_read
  if [ -z "${max_usage_percent:-}" ]; then
    max_usage_percent=$(python3 "$(dirname "${BASH_SOURCE[0]}")/agent_conf.py" get max_usage_percent 2>/dev/null </dev/null) || max_usage_percent=""
  fi
  resources_line "${max_usage_percent:-80}"
}

# Is there an agent_daemons.json in the git common dir of folder? Bash only, no process start (agent_daemons.py
# keeps its registry there). Unsure (no .git found, a relative gitdir file): yes, and python3 decides.
_daemon_registry_may_exist() {
  local d="$1" g
  while [ -n "$d" ] && [ "$d" != "/" ]; do
    if [ -d "$d/.git" ]; then [ -e "$d/.git/agent_daemons.json" ]; return; fi
    if [ -f "$d/.git" ]; then
      read -r _ g < "$d/.git" || return 0
      case "$g" in /*) ;; *) return 0 ;; esac
      g=${g%/worktrees/*}
      [ -e "$g/agent_daemons.json" ]; return
    fi
    d=${d%/*}
  done
  return 0
}

# The pipeline's own leftovers only: no human table, no RESOURCES line, no
# RAM/CPU reading.
do_stop_leftovers() {
  # idle build daemons of this repo and its worktrees (swap-relief): one "stopped <name> pid <n> (idle, from <path>)" line each
  # No registry file, no daemon of ours: then no python3 start at all (start and resume call this on every run).
  if _daemon_registry_may_exist "${AGENT_RELIEF_REPO:-$PWD}"; then
    python3 "$(dirname "${BASH_SOURCE[0]}")/agent_daemons.py" stop "${AGENT_RELIEF_REPO:-$PWD}" 2>/dev/null </dev/null || true
  fi
  # One pgrep for both passes: the test watches are a part of every watch, so no watch at all means
  # no test watch either (the usual case: the second pgrep is not started).
  _RELIEF_ALL_WATCHES=$(pgrep -f 'agent[-_]watch\.(sh|py) --all' 2>/dev/null || true)
  if [ -z "$_RELIEF_ALL_WATCHES" ]; then
    echo "stopped 0 finished test watches"
    return 0
  fi
  relief_kill_finished_test_watches
  relief_kill_orphan_watches
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  case "${1:-}" in
    relief) do_relief; exit 0 ;;
    stop-leftovers) do_stop_leftovers; exit 0 ;;
    *)
      echo "usage: agent-resources.sh relief|stop-leftovers" >&2
      exit 2
      ;;
  esac
fi
