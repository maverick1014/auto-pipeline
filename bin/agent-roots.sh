#!/usr/bin/env bash
# agent-roots.sh — the two roots every other script needs. Sourced, never run.
#
#   . "$(dirname "$0")/agent-roots.sh"
#   roots_read [<cwd>]   sets PROJECT_CWD, PROJECT_ROOT, PROJECT_GITDIR, STATE_DIR
#   setting <key>        prints one setting (or fixed constant) as text, from
#                         agent_conf.py get; nothing and status 1 on any failure.
#                         A key that settings_read read already is answered from
#                         the shell variables: no python3 start.
#   settings_read <key>...  ONE `agent_conf.py get <key>...` call for all the keys;
#                         keeps the values in the shell variables _AP_S_<key>
#                         (names listed in _AP_SET_KEYS). A key that failed to
#                         read stays unread, so setting <key> asks python3 itself.
#                         The values live in this process only, never exported:
#                         a child script reads its own (a settings write between
#                         parent and child, or a test's own settings.json, must
#                         never be served stale). Read after a write, not before;
#                         settings_forget drops them (call it after agent_conf.py
#                         migrate or any other settings write in the same script).
#   roots_read reuse     the result is exported as AP_ROOTS_CWD / AP_ROOTS_ROOT /
#                         AP_ROOTS_GITDIR / AP_ROOTS_STATE, only when git answered
#                         all three (no fallback used). A child script that asks for
#                         the same PROJECT_CWD takes them without asking git again.
#   repo_set_up          true when "$PROJECT_ROOT/agent_todo.txt" is a file
#                         (call after roots_read)
#   agent_pid            this session's pid: $CLAUDE_PID, else the first
#                         claude/codex/opencode/gemini ancestor (shared with
#                         agent-start.sh and agent-close-case.sh)
#   role_read            this session's role (W10). Call after roots_read.
#                         Read only, never writes the lock. Sets LOCK, CLOSED, ME
#                         and role = spawned (AGENT_ROLE is set) | main (no lock,
#                         or the lock is ours) | closed (this session was released
#                         or replaced, and the lock is not ours) | second (a live
#                         main manager holds the lock) | takeover (the lock's pid
#                         is dead; a child repo whose own lock is dead or absent is main
#                         for its parent's live lock pid). From the lock: lpid, lsince ("<date> <time>"),
#                         lsid, lterm (empty when the lock has a "-"). From the
#                         closed list, role closed only: cwhy (released|replaced),
#                         cwhen. One copy of the logic, for agent-start.sh,
#                         agent-close-case.sh and agent-name.sh.
#   pid_alive <pid>      true when that process is running
#   holder_text          "pid <lpid> ("<repo> Manager"[, terminal <t>])[, since <s>]"
#   closed_lines <lead>  what a closed session is told (4 lines, lead starts the
#                         first). After role_read.
#
# Lock "$PROJECT_GITDIR/agent_main.lock", one line, written by agent-start.sh:
#   "<pid> <YYYY-MM-DD> <HH:MM> <sid> <terminal>"   ("-" when unknown; the old
#   "<pid> <date> <time>" still reads).
# Closed list "$PROJECT_GITDIR/agent_main.closed", written by agent-start.sh
# (--release, --take-over), one line per closed session:
#   "<pid> <released|replaced> <YYYY-MM-DD> <HH:MM>"   (dead pids pruned on write)
#
# PLUGIN root  = the folder above bin/. Read only: PRINCIPLES.md, rules/, GLOSSARY.md, NOTICE.md, the quiz,
#                agent_conf.py. No script writes here. The settings are not
#                in any file of PROJECT_ROOT: they live in Claude Code,
#                /plugin -> Installed -> auto-pipeline -> Configure.
# PROJECT root = the repo being worked on, found from the starting directory:
#                1. $1 (a hook's stdin cwd), 2. $CLAUDE_PROJECT_DIR, 3. $PWD.
#                A starting directory that does not exist falls back to $PWD.
#                PROJECT_ROOT is the main worktree of `git worktree list`, so a
#                script started inside a git worktree still writes the shared
#                files into the project's main repo.
#
# Per-project files live in PROJECT_ROOT: agent_todo.txt,
# agent_completed.txt, agent_ideas.txt, agent_worktree.txt,
# .secrets/. The main-manager lock, the closed list and the watch status (agent_watch.json) live in
# PROJECT_GITDIR, the project's shared git dir, or "$PROJECT_ROOT/.auto-pipeline" when there is
# no git (never ".git" — that name belongs to git, not us). agent_state.txt
# lives in STATE_DIR, the git toplevel of the directory the agent is in, so a
# worktree keeps its own.

_ap_src=${BASH_SOURCE[0]}
case "$_ap_src" in
  */*) _ap_dir=${_ap_src%/*}; [ -n "$_ap_dir" ] || _ap_dir=/;;
  *)   _ap_dir=.;;
esac
PLUGIN_ROOT=$(cd "$_ap_dir/.." && pwd -P)
unset _ap_src _ap_dir

# _ap_base <path>: basename as plain text work, result in _AP_BASE
_ap_base() {
  local s=$1
  s=${s%"${s##*[!/]}"}
  [ -n "$s" ] || { [ -z "$1" ] || s=/; }
  _AP_BASE=${s##*/}
  [ "$s" != / ] || _AP_BASE=/
}

roots_read() {
  local _wl _l _k _a _rest _out _ok=1
  start="${1:-${CLAUDE_PROJECT_DIR:-$PWD}}"
  [ -d "$start" ] || start="$PWD"
  PROJECT_CWD=$(cd "$start" && pwd -P)

  if [ "${AP_ROOTS_CWD:-}" = "$PROJECT_CWD" ] && [ -n "${AP_ROOTS_ROOT:-}" ] \
     && [ -n "${AP_ROOTS_GITDIR:-}" ] && [ -n "${AP_ROOTS_STATE:-}" ]; then
    PROJECT_ROOT=$AP_ROOTS_ROOT; PROJECT_GITDIR=$AP_ROOTS_GITDIR; STATE_DIR=$AP_ROOTS_STATE
    return 0
  fi

  # the first "worktree <path>" line (awk's $2: the first word of the path)
  PROJECT_ROOT=""
  _wl=$(git -C "$PROJECT_CWD" worktree list --porcelain 2>/dev/null || true)
  while IFS= read -r _l; do
    case "$_l" in
      "worktree "*) read -r _k _a _rest <<<"$_l"; PROJECT_ROOT=$_a; break;;
    esac
  done <<<"$_wl"
  [ -n "$PROJECT_ROOT" ] || { PROJECT_ROOT=$PROJECT_CWD; _ok=0; }

  # one rev-parse prints the common dir, then the toplevel. In a bare dir the
  # toplevel fails after the first line: that one line is the common dir.
  _out=$(git -C "$PROJECT_CWD" rev-parse --path-format=absolute \
           --git-common-dir --show-toplevel 2>/dev/null || true)
  case "$_out" in
    *$'\n'*) PROJECT_GITDIR=${_out%%$'\n'*}; STATE_DIR=${_out#*$'\n'};;
    *)       PROJECT_GITDIR=$_out; STATE_DIR="";;
  esac
  [ -n "$PROJECT_GITDIR" ] || { PROJECT_GITDIR="$PROJECT_ROOT/.auto-pipeline"; _ok=0; }
  [ -n "$STATE_DIR" ] || { STATE_DIR=$PROJECT_CWD; _ok=0; }
  # a plain-folder hub (hub-repo-mode, no git): the nearest folder up whose agent_repo.conf has managed_repos= is the root
  if [ "$_ok" = 0 ] && ! git -C "$PROJECT_CWD" rev-parse --git-dir >/dev/null 2>&1; then
    _wl=$PROJECT_CWD
    while [ -n "$_wl" ] && [ "$_wl" != / ]; do
      if [ -f "$_wl/agent_repo.conf" ]; then
        while IFS= read -r _l || [ -n "$_l" ]; do
          case "$_l" in managed_repos=*) PROJECT_ROOT=$_wl; PROJECT_GITDIR="$_wl/.auto-pipeline"; STATE_DIR=$_wl; break 2;; esac
        done 2>/dev/null <"$_wl/agent_repo.conf"
      fi
      _wl=${_wl%/*}
    done
  fi
  if [ "$_ok" = 1 ]; then
    export AP_ROOTS_CWD="$PROJECT_CWD" AP_ROOTS_ROOT="$PROJECT_ROOT" \
           AP_ROOTS_GITDIR="$PROJECT_GITDIR" AP_ROOTS_STATE="$STATE_DIR"
  fi
  return 0
}

: "${_AP_SET_KEYS:= }"

# settings_read <key>...: one python3 call for all keys (see the header)
settings_read() {
  local out line k v key keys=" "
  for key in "$@"; do
    case "$key" in ''|*[!a-z0-9_]*) ;; *) keys="$keys$key ";; esac
  done
  [ "$keys" != " " ] || return 0
  # shellcheck disable=SC2086
  set -- $keys
  if [ "$#" = 1 ]; then
    out=$(python3 "$PLUGIN_ROOT/bin/agent_conf.py" get "$1" 2>/dev/null </dev/null) || return 0
    printf -v "_AP_S_$1" '%s' "$out"
    case "$_AP_SET_KEYS" in *" $1 "*) ;; *) _AP_SET_KEYS="$_AP_SET_KEYS$1 ";; esac
    return 0
  fi
  out=$(python3 "$PLUGIN_ROOT/bin/agent_conf.py" get "$@" 2>/dev/null </dev/null || true)
  while IFS= read -r line; do
    case "$line" in *=*) ;; *) continue;; esac
    k=${line%%=*}; v=${line#*=}
    case "$keys" in *" $k "*) ;; *) continue;; esac
    printf -v "_AP_S_$k" '%s' "$v"
    case "$_AP_SET_KEYS" in *" $k "*) ;; *) _AP_SET_KEYS="$_AP_SET_KEYS$k ";; esac
  done <<<"$out"
  return 0
}

settings_forget() { _AP_SET_KEYS=" "; }

setting() {
  local out _n
  case "${_AP_SET_KEYS:- }" in
    *" $1 "*)
      _n="_AP_S_$1"; out=${!_n}
      [ -n "$out" ] || return 1
      printf '%s\n' "$out"
      return 0;;
  esac
  out=$(python3 "$PLUGIN_ROOT/bin/agent_conf.py" get "$1" 2>/dev/null </dev/null) || return 1
  [ -n "$out" ] || return 1
  printf '%s\n' "$out"
}

repo_set_up() { [ -n "${PROJECT_ROOT:-}" ] && [ -f "$PROJECT_ROOT/agent_todo.txt" ]; }

# tm_record_known <task> <dir>: true when <dir>/agent_state.txt holds a tm-pane LAUNCH record for <task>. This is the
# only thing that makes an env-less session a task manager: the todo line alone proves nothing (a Helper can sit in a
# task worktree). The record lives IN the worktree, so a pane on another machine (pc2) finds it too.
tm_record_known() {
  local _task=$1 _l
  [ -n "$_task" ] && [ -f "$2/agent_state.txt" ] || return 1
  while IFS= read -r _l || [ -n "$_l" ]; do
    case "$_l" in "LAUNCH "*": tm-pane | task ${_task} | "*) return 0;; esac
  done 2>/dev/null <"$2/agent_state.txt"
  return 1
}

# tm_task_known <task> <root> <dir>: a launcher's check (agent-resume): an open todo line of <root>, or a tm-pane record
# of <dir>. Never used to pick a role.
tm_task_known() {
  local _task=$1 _l
  [ -n "$_task" ] || return 1
  if [ -f "$2/agent_todo.txt" ]; then
    while IFS= read -r _l || [ -n "$_l" ]; do
      [ "${_l%% | *}" = "$_task" ] && return 0
    done 2>/dev/null <"$2/agent_todo.txt"
  fi
  tm_record_known "$_task" "$3"
}

# tm_record_write <dir> <task> [by]: add the tm-pane record of <task> to <dir>/agent_state.txt (once). Written at the
# worktree itself, on the machine that holds it, so a pane reopened without AGENT_ROLE (the default tab of
# `orca worktree create`, an orca restore) is still known as the task manager. Prints nothing; 1 when it cannot write.
tm_record_write() {
  local _dir=$1 _task=$2 _by=${3:-launcher} _f _last
  [ -n "$_task" ] && [ -d "$_dir" ] || return 1
  tm_record_known "$_task" "$_dir" && return 0
  _f="$_dir/agent_state.txt"
  if [ -s "$_f" ]; then _last=$(tail -c 1 "$_f" 2>/dev/null); [ -z "$_last" ] || printf '\n' >> "$_f" || return 1; fi
  printf 'LAUNCH tm_%s: tm-pane | task %s | %s Task Manager | since %s | pid %s | by %s\n' \
    "$_task" "$_task" "$_task" "$(date '+%Y-%m-%d %H:%M')" "$$" "$_by" >> "$_f" 2>/dev/null
}

# human_direct_here <dir> <sid>: true when this session is a Helper (human-direct) of <dir>: its helper-task file, or
# its human-direct line (own session id; no id known: the line with this process's pid).
human_direct_here() {
  local _dir=$1 _sid=$2 _l
  [ -z "$_sid" ] || [ ! -f "${PROJECT_GITDIR:-/nonexistent}/agent_helper_task_$_sid" ] || return 0
  [ -f "${PROJECT_ROOT:-}/agent_worktree.txt" ] || return 1
  while IFS= read -r _l || [ -n "$_l" ]; do
    case "$_l" in
      "$_dir | task manager, human-direct | "*)
        if [ -z "$_sid" ]; then   # no session id: only the line of this very process (its pid) is this session's
          [ -n "${ME:-}" ] && case "$_l" in *" | pid $ME | "*) return 0;; esac
        else
          case "$_l" in *" | session $_sid") return 0;; esac
        fi;;
    esac
  done 2>/dev/null <"$PROJECT_ROOT/agent_worktree.txt"
  return 1
}

# _ap_child_seat: role takeover -> main when this repo names a parent (both sides) whose live lock pid is ours
_ap_child_seat() {
  local _par _gc _pl _l _has=""
  # no new process for a repo without a parent (the speed tests count starts)
  while IFS= read -r _l || [ -n "$_l" ]; do
    case "$_l" in *parent_repo=*) _has=1; break;; esac
  done 2>/dev/null <"$PROJECT_ROOT/agent_repo.conf"
  [ -n "$_has" ] || return 0
  _par=$(python3 "$PLUGIN_ROOT/bin/agent_child.py" parent-of "$PROJECT_ROOT" 2>/dev/null) || return 0
  [ -n "$_par" ] || return 0
  _gc=$(git -C "$_par" rev-parse --path-format=absolute --git-common-dir 2>/dev/null) || return 0
  [ -f "$_gc/agent_main.lock" ] || return 0
  read -r _pl _ < "$_gc/agent_main.lock" 2>/dev/null || true
  if [ -n "$_pl" ] && [ "$_pl" = "$ME" ] && kill -0 "$_pl" 2>/dev/null; then role=main; child_seat=1; fi
  return 0
}

# _ap_hub_seat: role -> main when CLAUDE_PROJECT_DIR is a hub (managed_repos=) that lists this repo and its live lock pid is
# ours (hub-repo-mode); the managed repo's own seat is never read or taken
_ap_hub_seat() {
  local _pd=${CLAUDE_PROJECT_DIR:-} _has="" _l _hub _gc _pl
  [ -n "$_pd" ] && [ "$_pd" != "$PROJECT_ROOT" ] || return 0
  while IFS= read -r _l || [ -n "$_l" ]; do
    case "$_l" in managed_repos=*) _has=1; break;; esac
  done 2>/dev/null <"$_pd/agent_repo.conf"
  [ -n "$_has" ] || return 0
  _hub=$(python3 "$PLUGIN_ROOT/bin/agent_child.py" hub-of "$PROJECT_ROOT" "$_pd" 2>/dev/null) || return 0
  [ -n "$_hub" ] || return 0
  _gc=$(git -C "$_hub" rev-parse --path-format=absolute --git-common-dir 2>/dev/null) || _gc="$_hub/.auto-pipeline"
  [ -f "$_gc/agent_main.lock" ] || return 0
  read -r _pl _ < "$_gc/agent_main.lock" 2>/dev/null || true
  if [ -n "$_pl" ] && [ "$_pl" = "$ME" ] && kill -0 "$_pl" 2>/dev/null; then role=main; hub_seat=1; fi
  return 0
}

role_read() {
  local _d _t _p _row _l _f _n
  LOCK="$PROJECT_GITDIR/agent_main.lock"; CLOSED="$PROJECT_GITDIR/agent_main.closed"
  ME=$(agent_pid)
  role=main; child_seat=""; hub_seat=""; lpid=""; lsince=""; lsid=""; lterm=""; cwhy=""; cwhen=""
  if [ -f "$LOCK" ]; then
    read -r lpid _d _t lsid lterm < "$LOCK" 2>/dev/null || true
    lsince="${_d:-}${_t:+ $_t}"
    case "$lsid" in -) lsid="";; esac
    case "$lterm" in -) lterm="";; esac
  fi
  # a task manager pane that comes back without AGENT_ROLE (the default tab of `orca worktree create`, an orca restore, a
  # reload; also on another machine): the tm-pane record in its own worktree says it is one, so it is never a "<repo>
  # Manager" or "<repo> Helper" and never takes the lock. A Helper of that folder keeps its role.
  if [ -z "${AGENT_ROLE:-}" ] && [ -n "${STATE_DIR:-}" ] && [ "$STATE_DIR" != "${PROJECT_ROOT:-}" ]; then
    _n=${STATE_DIR##*/}
    if tm_record_known "$_n" "$STATE_DIR" && ! human_direct_here "$PROJECT_CWD" "${SID:-${CLAUDE_CODE_SESSION_ID:-}}"; then
      AGENT_ROLE=task-manager; export AGENT_ROLE
    fi
  fi
  if [ -n "${AGENT_ROLE:-}" ]; then role=spawned
  elif [ -f "$LOCK" ] && [ "$lpid" = "$ME" ]; then role=main
  else
    _row=""
    if [ -f "$CLOSED" ]; then
      # the first line whose first word is this pid (awk compared two numbers as numbers)
      while IFS= read -r _l || [ -n "$_l" ]; do
        read -r _f _n <<<"$_l"
        if [ "$_f" = "$ME" ]; then _row=$_l; break; fi
        case "$_f$ME" in
          ''|*[!0-9]*) ;;
          *) [ -n "$_f" ] && [ -n "$ME" ] && [ "${#_f}" -lt 15 ] && [ "${#ME}" -lt 15 ] \
               && [ "$((10#$_f))" = "$((10#$ME))" ] && { _row=$_l; break; };;
        esac
      done 2>/dev/null <"$CLOSED"
    fi
    if [ -n "$_row" ]; then
      role=closed
      read -r _p cwhy _d _t <<<"$_row"
      cwhen="${_d:-}${_t:+ $_t}"
    elif [ -f "$LOCK" ]; then
      if kill -0 "$lpid" 2>/dev/null; then role=second; else role=takeover; _ap_child_seat; fi
    else _ap_child_seat
    fi
    case "$role" in second|takeover|main) [ -n "$child_seat" ] || _ap_hub_seat;; esac
  fi
  return 0
}

pid_alive() { kill -0 "$1" 2>/dev/null; }

holder_text() {
  _ap_base "$PROJECT_ROOT"
  printf 'pid %s ("%s Manager"%s)%s' "$lpid" "$_AP_BASE" \
    "${lterm:+, terminal $lterm}" "${lsince:+, since $lsince}"
}

closed_lines() {
  local why b
  _ap_base "$PROJECT_ROOT"; b=$_AP_BASE
  case "$cwhy" in
    released) why="released after a whole-repo close case${cwhen:+, $cwhen}";;
    *)        why="another session took over${cwhen:+, $cwhen}";;
  esac
  printf '%s You are no longer the main manager of "%s" (%s). Do not act as the main manager.\n' \
    "$1" "$b" "$why"
  if [ -z "$lpid" ]; then
    echo "No main manager now: the next session the human opens becomes it."
  elif kill -0 "$lpid" 2>/dev/null; then
    echo "Main manager now: $(holder_text)."
  else
    echo "The lock names pid $lpid, which is gone: the next session the human opens becomes the main manager."
  fi
  echo "Your session name may still say \"$(basename "$PROJECT_ROOT") Manager\": ask the human once to type /rename $b Helper (with a task: /rename $b Helper - <Task Name>)"
  echo "Take over again only when the human asks. The human types it, except the three cases of W10. A live holder: first type your words as a normal prompt, then:"
  echo "! $PLUGIN_ROOT/bin/agent-start.sh --take-over --owner-quote \"<your words>\" --means \"take over the seat\""
}

agent_pid() {
  [ -n "${CLAUDE_PID:-}" ] && { echo "$CLAUDE_PID"; return; }
  local p c i tbl pid ppid comm
  local -a _pp _cm
  # one ps for the whole table; a pid it does not list is asked on its own, as before
  tbl=$(ps -A -o pid= -o ppid= -o comm= 2>/dev/null || true)
  while read -r pid ppid comm; do
    case "$pid" in ''|*[!0-9]*) continue;; esac
    case "$ppid" in ''|*[!0-9]*) continue;; esac
    _pp[$pid]=$ppid; _cm[$pid]=$comm
  done <<<"$tbl"
  p=$PPID
  for i in 1 2 3 4 5 6 7 8; do
    case "$p" in ''|*[!0-9]*) c=$(ps -o comm= -p "$p" 2>/dev/null | tr -d ' ');; *)
      if [ -n "${_pp[$p]+x}" ]; then c=${_cm[$p]// /}
      else c=$(ps -o comm= -p "$p" 2>/dev/null | tr -d ' '); fi;;
    esac
    case "$c" in *claude*|*codex*|*opencode*|*gemini*) echo "$p"; return;; esac
    case "$p" in
      ''|*[!0-9]*) p=$(ps -o ppid= -p "$p" 2>/dev/null | tr -d ' ');;
      *) if [ -n "${_pp[$p]+x}" ]; then p=${_pp[$p]}
         else p=$(ps -o ppid= -p "$p" 2>/dev/null | tr -d ' '); fi;;
    esac
    [ -z "$p" ] || [ "$p" = 1 ] && break
  done
  echo "$PPID"
}
