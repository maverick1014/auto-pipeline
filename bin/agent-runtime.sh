#!/usr/bin/env bash
# agent-runtime.sh — which runtime this agent is in, and the only place that
# knows it. Orca is one way to run this pipeline, not the only one: the owner
# is half Orca, half the Claude app, and a cloud session is a third shape
# again. Every place that used to say `orca` asks this instead. Sourced, it
# defines the nine runtime_* functions (kind, ps, launch, close, browser, read,
# type, state, own_window) and runs nothing; run directly, it
# dispatches one verb.
#
#   bin/agent-runtime.sh kind                              orca | terminal | plain | cloud
#   bin/agent-runtime.sh ps                                the worktree JSON, or nothing
#   bin/agent-runtime.sh browser                           chrome | headless | none
#   bin/agent-runtime.sh launch <path> <title> <command>   open a pane (orca) or a tab of the Terminal window (terminal); prints its handle
#   bin/agent-runtime.sh read <handle>                     the contents of tab 1 of a Terminal window (terminal only);
#                                                          also: read <window id> [<tty>]
#   bin/agent-runtime.sh type <handle> <text>              type the text and return into tab 1 of the window (terminal only);
#                                                          then read the box back, repeat a bare Return (3 times at most)
#                                                          while the text is in it, else one UNSENT line and exit 1;
#                                                          also: type <window id> <tty> <text>
#   bin/agent-runtime.sh state <handle>                    live | ended | gone | unknown (terminal only)
#   bin/agent-runtime.sh own-window                        this session's <window id>:<tty>; else (or no answer in 5 s) nothing, exit 1
#   bin/agent-runtime.sh close <handle>                    close a pane (orca) or a Terminal window (terminal);
#                                                          terminal also: close <window id>
#   bin/agent-runtime.sh osa <what> [args]                 the AppleScript text only, runs nothing (the tests read it)
#   bin/agent-runtime.sh new-id "<ids old>" "<ids new>"    the one window id that is new
#   bin/agent-runtime.sh -h                                this help
#
# KIND is worked out fresh on every script run (every start of a script), never
# kept between runs, never written to a file, because the owner switches between
# Orca and the Claude app inside one day. Inside one run it can be asked once: a
# script that pins it with AGENT_RUNTIME (agent-resume.sh does, after its first
# runtime_kind, and its child agent-cleanup.sh then takes the pin) pays the
# probe once for that run:
#   0. $AGENT_RUNTIME is exactly orca, plain or cloud   -> that one, full stop
#   1. the `runtime` setting (Configure) is orca, plain or cloud -> that one, full stop
#   2. CLAUDE_CODE_REMOTE=true                         -> cloud
#   3. orca on PATH and `orca worktree ps --json`
#      answers inside 3 seconds                        -> orca
#      cut off at 3 seconds -> one more try, 3 seconds -> orca
#      (a busy Orca can miss one window)
#   4. no orca, macOS (uname Darwin; AGENT_RUNTIME_OS for a test) and
#      TERM_PROGRAM=Apple_Terminal                     -> terminal
#   5. anything else                                   -> plain
# terminal (macOS Terminal.app): the sessions are tabs of one window, and nothing takes the keyboard or the front (no
# Accessibility needed). AppleScript sees every tab as its own window with its own id, the session as its tab 1. A closed
# Terminal is started in the background with window tabbing on for that run only (`open -g ... -AppleWindowTabbingMode
# always`; no saved setting changes), and its one empty default window takes the session; a running one without any
# window is quit and started the same way. A running one with windows is never quit: the session is a plain `do script`,
# a tab when Terminal was started as above or the human's AppleWindowTabbingMode is `always`, else its own window and
# one line on stderr says the `defaults write` command (never run by the plugin). One launch at a time (a file lock), so
# two never take the same empty window; without the lock it is a plain `do script`. launch prints the handle
# terminal:<window id>:<tty> (the tty is read in the script that made the tab; a new window's id is that of the window
# whose tab 1 has that tty, never the front window's; none within 3 s: exit 1); read, type, close and state take it, and
# read, type and close also the bare window id. state: live = a claude process on the tty, ended = none, gone = window
# closed or tab 1 has another tty, unknown = Terminal gave another error. own-window finds it by the session's tty: tab 1 of a window only,
# because type always goes to tab 1 (a session in another tab has no window). A tab can be dragged elsewhere at any
# time, so type (and read with a tty) checks "tty of tab 1 is /dev/<tty>" and acts in ONE script: else error 1003 "tab
# changed", nothing typed or read (close with a handle: nothing killed or closed). read without a tty is for a human by hand only; scripts pass the tty. osascript is only called from here, and the script text is built by
# functions (_rt_osa_*) that the tests read as text. A Terminal session uses the default Claude home, an Orca pane its own profile home.
# The retry in step 3 is for a timeout only: an orca that answers fast with an
# error (app not running) is a real answer, plain at once, one call, no retry.
# `auto`, an empty value, a missing line, or any other value all fall through
# to the next step, at either tier.
#
# AGENT_RUNTIME is something a CALLER sets, never something this script writes
# or exports itself: a caller that already paid for the probe once (a
# resume run working the kind out at the top) can pass it down so
# every later runtime_ps/runtime_launch/runtime_close is free instead of
# probing again.
#
# The 3 second probe cannot use `timeout` (macOS has none): it backgrounds the
# call and polls in 0.1s steps, up to 30 steps, then kills it on the way out.
# The background call redirects stdin, stdout and stderr, so a caller piping
# our own stdout/stderr never inherits them and hangs waiting for them to
# close. Any temp file it needs lives under ${TMPDIR:-/tmp} and is always
# removed before the probe returns, timed out or not. Its exit code tells a
# cut-off call (2, worth one retry) apart from one that ran to completion,
# whether that was a success (0) or a real, fast error (1, no retry).
#
# plain and cloud are the same shape: no terminals, no panes, no watch.
# They differ only in the browser: Claude in Chrome can never reach a cloud
# VM, so cloud looks for a headless browser instead.

# agent-roots.sh again only when the caller has not sourced it already (no dirname start either way)
if ! declare -F setting >/dev/null 2>&1; then
  _rt_src=${BASH_SOURCE[0]}
  case "$_rt_src" in */*) _rt_dir=${_rt_src%/*}; [ -n "$_rt_dir" ] || _rt_dir=/;; *) _rt_dir=.;; esac
  . "$_rt_dir/agent-roots.sh"
  unset _rt_src _rt_dir
fi

# ---- kind ---------------------------------------------------------------

# The `runtime` setting (user level, Configure), read through `setting`: a script
# that read its settings in one call (settings_read) is answered from that read,
# for that run only (the values are never exported to a child script, never kept
# between runs); otherwise one fresh read. Prints nothing when it cannot be read.
_runtime_conf_value() {
  setting runtime 2>/dev/null || true
}

# The 3 second probe. Prints nothing. Exit code: 0 orca answered in time,
# 1 no orca on PATH or a real answer that was an error, 2 cut off at 3
# seconds (the only case worth a retry).
_runtime_probe_orca() {
  command -v orca >/dev/null 2>&1 || return 1
  local pid line rrc=0
  # The call runs in a background job of a child shell that prints the job's pid, then its exit
  # status when it is done. This shell waits on that pipe with `read -t 3`: it wakes the moment
  # the call ends (no polling, no sleep start), and cuts it off after 3 seconds. The child shell
  # and the call have no stdin, stderr or stdout of ours, so a caller piping our output never
  # waits on them. The answer itself is never read.
  exec 8< <(
    exec 2>/dev/null </dev/null
    orca worktree ps --json >/dev/null 2>&1 &
    echo "$!"
    wrc=0
    wait "$!" || wrc=$?
    echo "rc=$wrc"
  )
  read -r -u 8 pid || { exec 8<&-; return 1; }
  read -r -t 3 -u 8 line || rrc=$?
  if [ "$rrc" -eq 0 ]; then
    exec 8<&-
    [ "$line" = "rc=0" ] && return 0
    return 1
  fi
  # no answer line: cut off at 3 seconds (bash 3.2 gives plain 1 for that, bash 4 more than 128)
  kill -TERM "$pid" 2>/dev/null
  pkill -TERM -P "$pid" 2>/dev/null
  exec 8<&-
  return 2
}

runtime_kind() {
  local value rc
  case "${AGENT_RUNTIME:-}" in
    orca|terminal|plain|cloud) printf '%s\n' "$AGENT_RUNTIME"; return 0;;
  esac
  value=$(_runtime_conf_value)
  case "$value" in
    orca|terminal|plain|cloud) printf '%s\n' "$value"; return 0;;
  esac
  if [ "${CLAUDE_CODE_REMOTE:-}" = "true" ]; then
    echo cloud
    return 0
  fi
  value=$(_runtime_probe_kind)
  if [ "$value" = plain ] && [ "$(_rt_os)" = Darwin ] && [ "${TERM_PROGRAM:-}" = Apple_Terminal ]; then
    value=terminal
  fi
  printf '%s\n' "$value"
}

# The operating system (AGENT_RUNTIME_OS is for a test only).
_rt_os() {
  if [ -n "${AGENT_RUNTIME_OS:-}" ]; then printf '%s\n' "$AGENT_RUNTIME_OS"; else uname -s 2>/dev/null; fi
}

# Steps 3 and 4 only (no setting, no env): orca when `orca worktree ps --json` answers, else plain.
_runtime_probe_kind() {
  local rc=0
  _runtime_probe_orca || rc=$?
  if [ "$rc" -eq 2 ]; then
    rc=0
    _runtime_probe_orca || rc=$?
  fi
  if [ "$rc" -eq 0 ]; then
    echo orca
  else
    echo plain
  fi
}

# ---- ps -------------------------------------------------------------------

runtime_ps() {
  case "$(runtime_kind)" in
    orca) orca worktree ps --json;;
    *) return 0;;
  esac
}

# ---- launch / close ---------------------------------------------------------

runtime_launch() {
  local path title run_cmd kind
  if [ "${1:-}" = "--tab" ]; then
    echo "runtime: launch --tab was removed: launch opens a tab by itself (see -h)" >&2
    return 2
  fi
  path=$1; title=$2; run_cmd=$3
  kind=$(runtime_kind)
  case "$kind" in
    terminal) _rt_terminal_launch "$path" "$title" "$run_cmd"; return $?;;
    orca)
      local out rc handle
      rc=0
      out=$(orca terminal create \
        --worktree "path:$path" \
        --title "$title" \
        --command "$run_cmd" \
        --json) || rc=$?
      printf '%s\n' "$out"
      [ "$rc" -eq 0 ] || return "$rc"
      # A pane made from a script is headless (Orca calls it orphaned) until it is mounted: switch to it.
      # A failed switch prints one line and does not fail the launch.
      handle=$(printf '%s' "$out" | python3 -c '
import json, sys
def find(o):
    if isinstance(o, dict):
        if isinstance(o.get("handle"), str):
            return o["handle"]
        o = list(o.values())
    if isinstance(o, list):
        for v in o:
            h = find(v)
            if h:
                return h
    return ""
try:
    print(find(json.load(sys.stdin)))
except Exception:
    pass' 2>/dev/null)
      if [ -n "$handle" ] && ! orca terminal switch --terminal "$handle" >/dev/null 2>&1; then
        echo "runtime: could not switch to pane $handle (it stays headless)" >&2
      fi
      return 0
      ;;
    *)
      echo "runtime: $kind mode has no terminals, launch $title with the Agent tool (a subagent) instead" >&2
      return 1
      ;;
  esac
}

runtime_close() {
  local handle
  handle=$1
  case "$(runtime_kind)" in
    orca) orca terminal close --terminal "$handle" --json;;
    terminal)
      case "$handle" in
        terminal:*) _rt_handle "$handle" || return 1
          _rt_terminal_close "$_rt_hid" "$_rt_htty";;
        *) _rt_id_ok "$handle" || return 1
          _rt_terminal_close "$handle";;
      esac;;
    *) return 0;;
  esac
}

# ---- terminal (macOS Terminal.app) ------------------------------------------
# AppleScript text is built here and only here. Variable names avoid every reserved word (`before` and
# `after` are reserved: error -2741), so the id lists are oldIds and newIds.

# A string as an AppleScript string literal: backslash and double quote escaped, fenced in double quotes.
_rt_q() {
  local v=$1
  v=${v//\\/\\\\}
  v=${v//\"/\\\"}
  printf '"%s"' "$v"
}

_rt_id_ok() {
  case "${1:-}" in ''|*[!0-9]*) echo "runtime: not a Terminal window id: ${1:-}" >&2; return 1;; esac
}

# The one parser of a handle, "terminal:<window id>:<tty>": sets _rt_hid and _rt_htty.
_rt_handle() {
  local rest
  case "${1:-}" in
    terminal:*:*)
      rest=${1#terminal:}; _rt_hid=${rest%%:*}; _rt_htty=${rest#*:}
      _rt_id_ok "$_rt_hid" 2>/dev/null && _rt_tty_ok "$_rt_htty" 2>/dev/null && return 0;;
  esac
  echo "runtime: not a Terminal handle: ${1:-}" >&2
  return 1
}

_rt_osa_ids() {
  printf '%s\n' 'tell application "Terminal" to get id of every window'
}

# A new window: do script with no target opens one. The front window is not always that one (another window stays in
# front, or a Terminal that was closed opens its own default window first), so the id is that of the window whose tab 1
# has the new tty. It needs a moment to show up: 10 tries, 0.3 s apart. Answer "<id> /dev/<tty>", else "none /dev/<tty>".
_rt_osa_launch_window() {
  local line
  line="cd $(printf '%q' "$1") && $3"
  cat <<EOF
tell application "Terminal"
  set newTab to do script $(_rt_q "$line")
  set custom title of newTab to $(_rt_q "$2")
  set newTty to missing value
  repeat 10 times
    try
      set newTty to tty of newTab
    end try
    if newTty is not missing value then
      repeat with oneWindow in windows
        try
          if tty of tab 1 of oneWindow is newTty then return (id of oneWindow as text) & " " & newTty
        end try
      end repeat
    end if
    delay 0.3
  end repeat
  return "none " & (newTty as text)
end tell
EOF
}

# The one window of a Terminal that was just started, when it is one window with one tab: "<id> /dev/<tty>",
# else "windows <count>".
_rt_osa_free_window() {
  cat <<'EOF'
with timeout of 2 seconds
tell application "Terminal"
  if (count of windows) is 1 then
    if (count of tabs of window 1) is 1 then return (id of window 1 as text) & " " & (tty of tab 1 of window 1)
  end if
  return "windows " & (count of windows)
end tell
end timeout
EOF
}

# Quit a Terminal that has no window: the count and the quit in one script. Answers the count (0 = quit was sent).
_rt_osa_quit_empty() {
  cat <<'EOF'
with timeout of 5 seconds
tell application "Terminal"
  set n to count of windows
  if n is 0 then quit
  return n
end tell
end timeout
EOF
}

# <window id> <tty> <title> <command> <path>: into tab 1 of that empty window, only while it is still on that tty.
# Nothing after the do script can fail, so a caller that falls back on an error never starts the session twice.
_rt_osa_launch_in() {
  local line
  _rt_id_ok "$1" || return 1
  _rt_tty_ok "$2" || return 1
  line="cd $(printf '%q' "$5") && $4"
  cat <<EOF
tell application "Terminal"
  if tty of tab 1 of window id $1 is not "/dev/$2" then error "tab changed" number 1003
  set newTab to do script $(_rt_q "$line") in tab 1 of window id $1
  try
    set custom title of newTab to $(_rt_q "$3")
  end try
end tell
return "$1 /dev/$2"
EOF
}

_rt_tty_ok() {
  local n=""
  case "${1:-}" in ttys*) n=${1#ttys};; esac
  case "$n" in ''|*[!0-9]*) echo "runtime: not a tty name: ${1:-}" >&2; return 1;; esac
}

# _rt_osa_in_tab <window id> <tty> <statement>: the check and the statement in one script, so the tab cannot move in between
_rt_osa_in_tab() {
  _rt_id_ok "$1" || return 1
  _rt_tty_ok "$2" || return 1
  cat <<EOF
tell application "Terminal"
  if tty of tab 1 of window id $1 is "/dev/$2" then
    $3
  else
    error "tab changed" number 1003
  end if
end tell
EOF
}

# <window id> [<tty>]: without a tty, the form for a human by hand
_rt_osa_read() {
  _rt_id_ok "$1" || return 1
  if [ $# -ge 2 ]; then
    _rt_osa_in_tab "$1" "$2" "return contents of tab 1 of window id $1"
    return $?
  fi
  printf '%s\n' "tell application \"Terminal\" to get contents of tab 1 of window id $1"
}

# `do script` types the text and a return into what runs in the tab. Claude Code takes a long text (70+ characters)
# as a paste and leaves it unsent in its input box, so a second, empty `do script` (a bare Return) follows after a
# short delay (AGENT_RUNTIME_SUBMIT_S, default 0.5): type always submits. An empty box ignores the extra Return.
# runtime_type then reads the box back and repeats that Return while the text is still there (_rt_type_check).
_rt_osa_type() {
  local d="${AGENT_RUNTIME_SUBMIT_S:-0.5}"
  case "$d" in ''|*[!0-9.]*) d=0.5;; esac
  _rt_osa_in_tab "$1" "$2" "do script $(_rt_q "$3") in tab 1 of window id $1
    delay $d
    do script \"\" in tab 1 of window id $1"
}

# The id of the window whose tab 1 is on this tty ("ttysNNN"), else an empty answer. Tab 1 only: type goes to tab 1.
_rt_osa_window_of() {
  _rt_tty_ok "${1:-}" || return 1
  cat <<EOF
tell application "Terminal"
  repeat with oneWindow in windows
    try
      if tty of tab 1 of oneWindow is "/dev/$1" then return id of oneWindow
    end try
  end repeat
  return ""
end tell
EOF
}

_rt_osa_tty() {
  _rt_id_ok "$1" || return 1
  # a Terminal that does not answer holds the caller 5 seconds at most: error -1712 (state: unknown; close: nothing touched)
  printf '%s\n' "with timeout of 5 seconds" "tell application \"Terminal\" to get tty of tab 1 of window id $1" "end timeout"
}

_rt_osa_close() {
  _rt_id_ok "$1" || return 1
  printf '%s\n' "tell application \"Terminal\" to close window id $1 saving no"
}

# Runs one script; a failure prints its message.
_rt_osa_run() {
  local out rc=0
  out=$(osascript -e "$1" 2>&1) || rc=$?
  if [ "$rc" -ne 0 ]; then
    echo "runtime: osascript failed: $out" >&2
    return 1
  fi
  printf '%s\n' "$out"
}

# The processes on one tty that are targets: every one but the login and the tab's own shell (the shell whose PPID
# is the login pid). Nested shells (a tool shell, `bash script.sh`) are targets: a shell left on the tty makes
# Terminal raise the "terminate running processes?" sheet. Output: one pid per line. Live finding (macOS): `pkill -t`
# and `pgrep -t` match nothing (exit 1) while `ps -t` lists the tty fine, so ps is the one source. comm is a full path
# on macOS and may hold spaces: it is the rest of the line after pid and ppid, reduced to its basename.
_rt_tty_procs() {
  ps -t "$1" -o pid=,ppid=,comm= 2>/dev/null | awk '
    { pid=$1; ppid=$2; c=$0
      sub(/^[ \t]*[0-9]+[ \t]+[0-9]+[ \t]+/, "", c); sub(/[ \t]+$/, "", c)
      sub(/^-/, "", c); n=split(c, a, "/"); c=a[n]; sub(/^-/, "", c)
      P[NR]=pid; PP[NR]=ppid; C[NR]=c; if (c == "login") L[pid]=1 }
    END { for (i=1; i<=NR; i++) {
            if (C[i] == "login") continue
            if (PP[i] in L && C[i] ~ /^(zsh|bash|sh|fish|dash|ksh|tcsh)$/) continue
            print P[i] } }'
}

_rt_signal_tty() {
  local sig=$1 tty=$2 pids
  pids=$(_rt_tty_procs "$tty")
  [ -n "$pids" ] || return 0
  # shellcheck disable=SC2086
  "${AGENT_RUNTIME_KILL:-/bin/kill}" "-$sig" $pids >/dev/null 2>&1 || true
}

_rt_tty_wait_clear() {
  local tty=$1 i=0
  while [ "$i" -lt 20 ]; do
    [ -z "$(_rt_tty_procs "$tty")" ] && return 0
    i=$((i + 1))
    sleep "${AGENT_RUNTIME_POLL_S:-0.2}"
  done
  return 1
}

# The controlling tty of this process, else of the first ancestor that has one ("ttysNNN", or nothing).
_rt_own_tty() {
  local pid=$$ t i=0
  while [ "$i" -lt 30 ] && [ -n "$pid" ] && [ "$pid" -gt 1 ] 2>/dev/null; do
    t=$(ps -o tty= -p "$pid" 2>/dev/null | tr -d ' ')
    case "$t" in ''|'??'|'?') ;; *) printf '%s\n' "${t#/dev/}"; return 0;; esac
    pid=$(ps -o ppid= -p "$pid" 2>/dev/null | tr -d ' ')
    i=$((i + 1))
  done
  return 0
}

# Close a window whose session still runs. Terminal asks "terminate running processes?" and a sheet that is up is
# never dismissed by killing the process, so the order is: read the tty, end the processes on that tty only
# (TERM, wait, KILL for leftovers), only then close, then check the id is gone. No dialog is ever clicked.
# With a second argument (the tty of the handle), another tty in tab 1 means it is not that session: touch nothing.
_rt_terminal_close() {
  local id=$1 want=${2:-} s tty ids own
  s=$(_rt_osa_tty "$id") || return 1
  tty=$(_rt_osa_run "$s") || return 1
  case "$tty" in
    /dev/ttys[0-9]*) tty=${tty#/dev/};;
    *) echo "runtime: no tty for Terminal window $id (got: $tty)" >&2; return 1;;
  esac
  case "$tty" in *[!a-z0-9]*) echo "runtime: odd tty name: $tty" >&2; return 1;; esac
  if [ -n "$want" ] && [ "$want" != "$tty" ]; then
    echo "runtime: tab changed (1003): tab 1 of window $id is on $tty, not $want; nothing closed" >&2
    return 1
  fi
  own=$(_rt_own_tty)
  if [ -n "$own" ] && [ "$own" = "$tty" ]; then
    echo "runtime: window $id is the window this command runs in ($tty); close it by hand" >&2
    return 1
  fi
  _rt_signal_tty TERM "$tty"
  if ! _rt_tty_wait_clear "$tty"; then
    _rt_signal_tty KILL "$tty"
    _rt_tty_wait_clear "$tty" || true
  fi
  s=$(_rt_osa_close "$id") || return 1
  _rt_osa_run "$s" >/dev/null 2>&1 || true   # an error here is fine when the id is gone below
  ids=$(_rt_osa_run "$(_rt_osa_ids)") || return 1
  case ",$(printf '%s' "$ids" | tr -d ' ')," in
    *",$id,"*) echo "runtime: Terminal window $id is still open after close (a dialog may be waiting)" >&2; return 1;;
  esac
  return 0
}

# The handle of a launch answer "<window id> /dev/<tty>". Without a tty nothing can reach the window, so it is named.
_rt_launch_handle() {
  case "$1" in
    "none /dev/"*)
      echo "runtime: no Terminal window has tab 1 on ${1#none }; the session is open on that tty, close it by hand" >&2
      return 1;;
    none*) echo "runtime: the new Terminal session is open but gave no tty (answer: $1); close it by hand" >&2; return 1;;
  esac
  if ! _rt_handle "terminal:${1%% *}:${1#* /dev/}" 2>/dev/null; then
    echo "runtime: Terminal window ${1%% *} is open but gave no tty (answer: $1); close it by hand" >&2
    return 1
  fi
  printf 'terminal:%s:%s\n' "$_rt_hid" "$_rt_htty"
}

# Terminal's command line when this user's Terminal runs, else nothing. ps never starts it.
_rt_terminal_proc() {
  ps -xww -o command= 2>/dev/null | awk '/^\/[^ ]*\/Terminal\.app\/Contents\/MacOS\/Terminal($| )/ { print; exit }'
}

# The human's saved setting puts new windows into tabs (Terminal's own value wins over the global one).
_rt_tabbing_saved() {
  local v
  v=$(defaults read com.apple.Terminal AppleWindowTabbingMode 2>/dev/null) ||
    v=$(defaults read -g AppleWindowTabbingMode 2>/dev/null) || v=""
  [ "$v" = always ]
}

# Terminal is gone within about 5 s.
_rt_terminal_wait_gone() {
  local i=0 end=$((SECONDS + 5))
  while [ "$i" -lt 17 ] && [ "$SECONDS" -lt "$end" ]; do
    [ -z "$(_rt_terminal_proc)" ] && return 0
    i=$((i + 1))
    sleep "${AGENT_RUNTIME_POLL_S:-0.3}"
  done
  return 1
}

# Starts a closed Terminal in the background, window tabbing on for this run only. Sets _rt_free="<id> <tty>" when it
# then has exactly one window that holds only its login shell. No answer within about 5 s, more windows, something
# running in it: _rt_free stays empty. The argument is looked for in ps: a Terminal somebody else opened is not used.
_rt_terminal_start() {
  local i=0 end=$((SECONDS + 5)) out id tty
  open -g -a Terminal --args -AppleWindowTabbingMode always >/dev/null 2>&1 </dev/null || return 0
  while [ "$i" -lt 17 ] && [ "$SECONDS" -lt "$end" ]; do
    case "$(_rt_terminal_proc)" in
      *"-AppleWindowTabbingMode always"*)
        out=$(_rt_osa_timed "$(_rt_osa_free_window)") || out=""
        case "$out" in
          [0-9]*" /dev/ttys"*)
            id=${out%% *}; tty=${out#* /dev/}
            if _rt_id_ok "$id" 2>/dev/null && _rt_tty_ok "$tty" 2>/dev/null &&
               [ -n "$(ps -t "$tty" -o pid= 2>/dev/null)" ] && [ -z "$(_rt_tty_procs "$tty")" ]; then
              _rt_free="$id $tty"
              return 0
            fi;;
          ''|"windows 0") ;;
          "windows "*) return 0;;
        esac;;
    esac
    i=$((i + 1))
    sleep "${AGENT_RUNTIME_POLL_S:-0.3}"
  done
  return 0
}

# One launch at a time on this machine: a lock on fd 7, which ends with the process. Waits 30 s at most.
_rt_launch_lock() {
  local f=${AGENT_RUNTIME_LOCK:-$HOME/.claude/agent-terminal-launch.lock}
  mkdir -p "${f%/*}" 2>/dev/null || true
  { exec 7>>"$f"; } 2>/dev/null || return 1
  python3 -c '
import fcntl, sys, time
end = time.time() + 30
while True:
    try:
        fcntl.flock(7, fcntl.LOCK_EX | fcntl.LOCK_NB)
        break
    except OSError:
        if time.time() >= end:
            sys.exit(1)
        time.sleep(0.1)
' 2>/dev/null || { exec 7>&-; return 1; }
}

# <locked 0|1> <path> <title> <command>. Only the holder of the lock starts, quits or takes an empty window.
_rt_launch_session() {
  local locked=$1 path=$2 title=$3 run_cmd=$4 proc s="" handle _rt_free=""
  proc=$(_rt_terminal_proc)
  if [ "$locked" = 1 ]; then
    if [ -n "$proc" ] && [ "$(_rt_osa_timed "$(_rt_osa_quit_empty)")" = 0 ] && _rt_terminal_wait_gone; then
      proc=""
    fi
    [ -n "$proc" ] || _rt_terminal_start
  fi
  if [ -n "$_rt_free" ]; then
    s=$(_rt_osa_run "$(_rt_osa_launch_in "${_rt_free% *}" "${_rt_free#* }" "$title" "$run_cmd" "$path")") || s=""
  fi
  if [ -z "$s" ]; then
    s=$(_rt_osa_run "$(_rt_osa_launch_window "$path" "$title" "$run_cmd")") || return 1
  fi
  handle=$(_rt_launch_handle "$s") || return 1
  printf '%s\n' "$handle"
  case "$proc" in
    ''|*"-AppleWindowTabbingMode always"*) ;;
    *) _rt_tabbing_saved ||
         echo "runtime: the session opened as its own window because Terminal was already open; to make tabs the default run \`defaults write com.apple.Terminal AppleWindowTabbingMode always\`, then restart Terminal" >&2;;
  esac
  return 0
}

_rt_terminal_launch() {
  local locked=0 rc=0
  command -v osascript >/dev/null 2>&1 || { echo "runtime: osascript not found (terminal needs macOS)" >&2; return 1; }
  _rt_launch_lock && locked=1
  _rt_launch_session "$locked" "$@" || rc=$?
  [ "$locked" = 0 ] || exec 7>&-
  return "$rc"
}

runtime_read() {
  case "$(runtime_kind)" in
    terminal)
      local s
      case "${1:-}" in terminal:*) _rt_handle "$1" || return 1; set -- "$_rt_hid" "$_rt_htty";; esac
      s=$(_rt_osa_read "$@") || return 1
      _rt_osa_run "$s";;
    *) echo "runtime: read needs the terminal runtime" >&2; return 1;;
  esac
}

runtime_type() {
  case "$(runtime_kind)" in
    terminal)
      local s
      case "${1:-}" in terminal:*) _rt_handle "$1" || return 1; set -- "$_rt_hid" "$_rt_htty" "$2";; esac
      s=$(_rt_osa_type "$1" "$2" "$3") || return 1
      _rt_osa_run "$s" >/dev/null || return 1
      _rt_type_check "$1" "$2" "$3";;
    *) echo "runtime: type needs the terminal runtime" >&2; return 1;;
  esac
}

# _rt_unsent <text>: yes when the input box (the last prompt line to the next rule) still holds that text: typed, not
# sent. The one box reader (type, and AUTO CLEAR through the `unsent` verb). Reads stdin: an orca JSON answer or a
# window's screen text.
_rt_unsent() {
  UNSENT_NEEDLE=$1 python3 -c '
import json, os, sys
raw = sys.stdin.buffer.read().decode("utf-8", "replace")
try:
    t = json.loads(raw)["result"]["terminal"]["tail"]
    t = t.split("\n") if isinstance(t, str) else t
except Exception:
    t = raw.split("\n")
rule = lambda l: l.strip().startswith("─")
for i in range(len(t) - 1, 0, -1):
    if t[i].startswith("❯") and rule(t[i - 1]):
        j = i + 1
        while j < len(t) and not rule(t[j]):
            j += 1
        print("yes" if os.environ["UNSENT_NEEDLE"] in "".join(t[i:j]) else "no")
        break
else:
    print("no")
' 2>/dev/null || echo no
}

# After type: a long slash text can swallow its Return and stay in the box (exit 0 would be a lie). Read the box back
# and repeat a bare Return while the text is still there, at most 3 times; still there: one UNSENT line, return 1.
# Every Return goes through the same tty check as the text.
_rt_type_check() {
  local d="${AGENT_RUNTIME_SUBMIT_S:-0.5}" needle=${3%%$'\n'*} n=0 box
  case "$d" in ''|*[!0-9.]*) d=0.5;; esac
  needle=${needle:0:40}
  [ -n "$needle" ] || return 0
  sleep "$d"
  while :; do
    box=$(_rt_osa_run "$(_rt_osa_read "$1" "$2")") || { echo "runtime: type: cannot read the input box back" >&2; return 1; }
    [ "$(printf '%s' "$box" | _rt_unsent "$needle")" = yes ] || return 0
    if [ "$n" -ge 3 ]; then
      echo "UNSENT: the text is still in the input box of window $1 after 3 more Returns" >&2
      return 1
    fi
    n=$((n + 1))
    _rt_osa_run "$(_rt_osa_in_tab "$1" "$2" "do script \"\" in tab 1 of window id $1")" >/dev/null || return 1
    sleep "$d"
  done
}

# Is the session of this handle still there: the one place for that rule (watch, tell and resume ask it).
runtime_state() {
  [ "$(runtime_kind)" = terminal ] || { echo "runtime: state needs the terminal runtime" >&2; return 1; }
  _rt_handle "${1:-}" || return 1
  local s out rc=0
  s=$(_rt_osa_tty "$_rt_hid") || return 1
  out=$(osascript -e "$s" 2>&1) || rc=$?
  if [ "$rc" -ne 0 ]; then
    # -1728, -1719: there is no such window. Anything else (busy, timed out) says nothing about the session.
    case "$out" in *"(-1728)"*|*"(-1719)"*) echo gone;; *) echo unknown;; esac
  elif [ "$out" != "/dev/$_rt_htty" ]; then
    echo gone
  elif ps -t "$_rt_htty" -o comm= 2>/dev/null | awk '{ sub(/[ \t]+$/, ""); n=split($0, a, "/"); c=a[n]
         sub(/^[ \t]+/, "", c); if (c == "claude") found=1 } END { exit !found }'; then
    echo live
  else
    echo ended
  fi
}

# _rt_osa_timed <script>: osascript with a limit of 5 seconds (a compaction hook waits on it). Prints the answer;
# 1 = an error or cut off. No `timeout` on macOS: as _runtime_probe_orca, a child shell prints the call's pid, the
# call writes into the same pipe, then the child shell prints its exit status.
_rt_osa_timed() {
  local line pid="" out=""
  exec 8< <(
    exec 2>/dev/null </dev/null
    osascript -e "$1" &
    wpid=$!
    wrc=0
    echo "pid=$wpid"
    wait "$wpid" || wrc=$?
    echo "rc=$wrc"
  )
  while read -r -t 5 -u 8 line; do
    case "$line" in
      pid=*) pid=${line#pid=};;
      rc=*) exec 8<&-
        [ "$line" = "rc=0" ] || return 1
        printf '%s\n' "$out"
        return 0;;
      *) out=$line;;
    esac
  done
  if [ -n "$pid" ]; then
    pkill -TERM -P "$pid" 2>/dev/null
    kill -TERM "$pid" 2>/dev/null
  fi
  exec 8<&-
  return 1
}

# This session's "<window id>:<tty>". Silent: nothing and 1 when there is none, or outside the terminal runtime (asking
# Terminal from elsewhere would start it).
runtime_own_window() {
  local tty s id
  [ "$(runtime_kind)" = terminal ] || return 1
  tty=$(_rt_own_tty)
  [ -n "$tty" ] || return 1
  s=$(_rt_osa_window_of "$tty" 2>/dev/null) || return 1
  id=$(_rt_osa_timed "$s") || return 1
  case "$id" in ''|*[!0-9]*) return 1;; esac
  printf '%s:%s\n' "$id" "$tty"
}

# The text only, for the tests: osa <what> [args].
_rt_osa_text() {
  case "${1:-}" in
    launch-window) [ $# -eq 4 ] && _rt_osa_launch_window "$2" "$3" "$4";;
    launch-in) [ $# -eq 5 ] && _rt_osa_launch_in "$2" "$3" "$4" "$5" "/tmp";;
    free-window) _rt_osa_free_window;;
    quit-empty) _rt_osa_quit_empty;;
    ids) _rt_osa_ids;;
    tty) [ $# -eq 2 ] && _rt_osa_tty "$2";;
    read) { [ $# -eq 2 ] || [ $# -eq 3 ]; } && { shift; _rt_osa_read "$@"; };;
    type) [ $# -eq 4 ] && _rt_osa_type "$2" "$3" "$4";;
    window-of) [ $# -eq 2 ] && _rt_osa_window_of "$2";;
    close) [ $# -eq 2 ] && _rt_osa_close "$2";;
    *) return 2;;
  esac
}

# ---- browser ----------------------------------------------------------------

_runtime_native_host_present() {
  local name dir
  name="com.anthropic.claude_code_browser_extension.json"
  for dir in \
    "$HOME/Library/Application Support/Google/Chrome/NativeMessagingHosts" \
    "$HOME/Library/Application Support/Microsoft Edge/NativeMessagingHosts" \
    "$HOME/.config/google-chrome/NativeMessagingHosts" \
    "$HOME/.config/microsoft-edge/NativeMessagingHosts"
  do
    [ -f "$dir/$name" ] && return 0
  done
  return 1
}

_runtime_headless_available() {
  local name
  for name in chromium chromium-browser google-chrome; do
    command -v "$name" >/dev/null 2>&1 && return 0
  done
  command -v npx >/dev/null 2>&1 || return 1
  npx --no-install playwright --version >/dev/null 2>&1
}

runtime_browser() {
  local kind
  kind=$(runtime_kind)
  case "$kind" in
    cloud)
      if _runtime_headless_available; then echo headless; else echo none; fi
      ;;
    *)
      if _runtime_native_host_present; then echo chrome; else echo none; fi
      ;;
  esac
}

# ---- entry point --------------------------------------------------------

# Not named `usage`: this file is sourced by scripts that define their own
# `usage`, and a sourced function definition would silently replace theirs.
_runtime_usage() {
  cat <<'EOF'
agent-runtime.sh — which runtime this agent is in (orca | terminal | plain | cloud).

  bin/agent-runtime.sh kind                              orca | terminal | plain | cloud
  bin/agent-runtime.sh ps                                the worktree JSON, or nothing
  bin/agent-runtime.sh browser                           chrome | headless | none
  bin/agent-runtime.sh launch <path> <title> <command>   open a pane (orca) or a tab of the Terminal window (terminal); prints its handle
  bin/agent-runtime.sh read <handle>                     the contents of tab 1 of a Terminal window (terminal only);
                                                         also: read <window id> [<tty>]
  bin/agent-runtime.sh type <handle> <text>              type the text and return into tab 1 of the window (terminal only);
                                                         also: type <window id> <tty> <text>
                                                         then it reads the box back and repeats a bare Return (3 times at
                                                         most) while the text is still in it; still there: one UNSENT line, exit 1
  bin/agent-runtime.sh unsent <text>                     yes|no on stdin (a screen text or orca JSON): is that text still in the input box
  bin/agent-runtime.sh state <handle>                    live | ended | gone | unknown (terminal only)
  bin/agent-runtime.sh own-window                        this session's <window id>:<tty>; else nothing, exit 1
  bin/agent-runtime.sh close <handle>                    close a pane (orca) or a Terminal window (terminal);
                                                         terminal also: close <window id>
  bin/agent-runtime.sh -h                                this help
EOF
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  set -eu
  case "${1:-}" in
    -h|--help) _runtime_usage; exit 0;;
    kind) runtime_kind;;
    probe) _runtime_probe_kind;;
    ps) runtime_ps;;
    browser) runtime_browser;;
    launch) shift
      [ "${1:-}" = "--tab" ] || [ $# -eq 3 ] || { _runtime_usage; exit 2; }
      runtime_launch "$@";;
    read) shift
      case "${1:-}" in terminal:*) [ $# -eq 1 ];; *) [ $# -eq 1 ] || [ $# -eq 2 ];; esac || { _runtime_usage; exit 2; }
      runtime_read "$@";;
    type) shift
      case "${1:-}" in terminal:*) [ $# -eq 2 ];; *) [ $# -eq 3 ];; esac || { _runtime_usage; exit 2; }
      runtime_type "$@";;
    state) shift; [ $# -eq 1 ] || { _runtime_usage; exit 2; }; runtime_state "$1";;
    own-window) [ $# -eq 1 ] || { _runtime_usage; exit 2; }; runtime_own_window;;
    unsent) shift; [ $# -eq 1 ] || { _runtime_usage; exit 2; }; _rt_unsent "$1";;
    osa) shift; _rt_osa_text "$@";;
    close) shift; [ $# -eq 1 ] || { _runtime_usage; exit 2; }; runtime_close "$1";;
    *) _runtime_usage; exit 2;;
  esac
fi
