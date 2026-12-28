#!/usr/bin/env bash
# agent-guard.sh — the board-trust launch hook (PreToolUse / PostToolUse Agent|Task|Bash,
# SubagentStart, SubagentStop). Rules: requirements/board-trust.md.
#
# Bash builtins only on the fast path: a Bash call that does not mention
# "orca terminal|worktree" exits 0 at once and python never starts.
#
# Protocol with agent_guard.py: its last stdout line is exactly one of
#   OK              silent allow
#   WARN <line>     allow, <line> to stderr
#   BLOCK <line>    <line> to stderr, exit 2
# A line "POINT <line>" may come before the last line: a moment pointer (rules/*.md), turned here
# into the PreToolUse additionalContext JSON on stdout; never a gate.
# python never signals by exit code (python3 exits 2 for a missing script, which
# would look like a block). The one exception: a PreToolUse check that takes too long is ended by python's own
# timer (SIGPROF / SIGALRM) and is refused here, because a hook that times out lets the call through. An internal
# error in the checks of a Bash call is refused by agent_guard.py itself (a BLOCK line); every other python failure
# is "allowed". This wrapper exits non-zero only with 2.

IFS= read -r -d '' p

# pane-mode-cap: record this session's permission mode (the field PreToolUse carries; SessionStart does not)
# in <git common dir>/agent_mode_<sid>, on change only, for agent-settings.sh pane-mode. Builtins only
# (no process), no output, never changes the decision.
record_mode() {
  local re_m='"permission_mode"[[:space:]]*:[[:space:]]*"([A-Za-z]+)"' re_s='"session_id"[[:space:]]*:[[:space:]]*"([A-Za-z0-9][A-Za-z0-9_-]*)"'
  local re_c='"cwd"[[:space:]]*:[[:space:]]*"(/[^"\\]*)"' re_a='"agent_id"[[:space:]]*:'
  local mode sid d g gd line cd cur="" n
  [[ $p =~ $re_a ]] && return 0   # a subagent's own event: never the parent's file
  [[ $p =~ $re_m ]] || return 0
  mode=${BASH_REMATCH[1]}
  [[ $p =~ $re_s ]] || return 0
  sid=${BASH_REMATCH[1]}
  d=${CLAUDE_PROJECT_DIR:-$PWD}
  if [[ $p =~ $re_c ]]; then d=${BASH_REMATCH[1]}; fi   # the session's cwd first: where pane-mode runs
  while [[ $d == /?* ]]; do
    if [ -d "$d/.git" ]; then g="$d/.git"; break; fi
    if [ -f "$d/.git" ]; then
      IFS= read -r line < "$d/.git" || true
      gd=${line#gitdir: }
      case $gd in /*) ;; *) gd="$d/$gd";; esac
      g=$gd
      if [ -f "$gd/commondir" ]; then
        IFS= read -r cd < "$gd/commondir" || true
        case $cd in /*) g=$cd;; ?*) g="$gd/$cd";; esac
      fi
      break
    fi
    n=${d%/*}
    [ "${#n}" -lt "${#d}" ] || return 0
    d=$n
  done
  [ -n "${g:-}" ] && [ -d "$g" ] || return 0
  [ -f "$g/agent_mode_$sid" ] && { IFS= read -r cur < "$g/agent_mode_$sid" || true; }
  [ "$cur" = "$mode" ] || printf '%s\n' "$mode" > "$g/agent_mode_$sid"
}
record_mode 2>/dev/null || true

re_bash='"tool_name"[[:space:]]*:[[:space:]]*"Bash"'
re_orca='orca([[:space:]]|\\\\|\\n|\\t)+(terminal|worktree|orchestration)|agent-runtime\.sh.*(launch|type|close)|runtime_(launch|type|close)|agent-room\.sh[^[:alnum:]]{1,6}reserve-pane'
re_point='agent-file\.sh.*(todo.{1,8}add|checks.{1,8}gate)|agent-promote\.sh|git.*push'
# relay-verify hardening: python also runs for a write that may touch a protected path (transcripts, plugin dirs,
# a pack's bin): Bash only when the command text holds one of the words, Write/Edit/NotebookEdit only when the
# path does. Everything else stays a fast exit 0.
re_words='projects|plugins|agent_plugin_live_|agent_owner_|agent_task_blocks|\.claude/auto-pipeline/bin|\.auto-pipeline|ceo|agent_ceo_registry|resume|claude[^|;&]*[[:space:]]-r'   # resume: `claude --resume <the CEO session id>` is checked in python
re_secret='\.env|\.secrets|grep[[:space:]]([^|;&]*[[:space:]])?(-[A-Za-z]*[rR]|--recursive|--dereference-recursive|-d[[:space:]]*recurse)'   # secret-print-guard: a command naming a secret file, or a recursive grep, goes to python
re_never='agent_[[:alnum:]_.-]*\.txt|reset[^|;&]*--hard|(^|\\[nrt]|[^[:alnum:]_-])(rm|rmdir|mv)([^[:alnum:]_-]|$)'   # never-rules-guards: agent_*.txt, git reset --hard, rm / rmdir / mv go to python
re_split='[nrt](rm|rmdir|mv)([^[:alnum:]_-]|$)'   # the copy that keeps the JSON \n as n: a split rm right after a newline
re_cmd='"command"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)"'
re_wt='"tool_name"[[:space:]]*:[[:space:]]*"(Write|Edit|NotebookEdit)"'
re_path='"(file_path|notebook_path)"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)"'
# hub-repo-mode: a session of a hub (its agent_repo.conf has managed_repos=) sends every write and git command to python
hub=
if [ -n "${CLAUDE_PROJECT_DIR:-}" ]; then
  while IFS= read -r _hl || [ -n "$_hl" ]; do
    case "$_hl" in managed_repos=*) hub=1; break;; esac
  done 2>/dev/null <"$CLAUDE_PROJECT_DIR/agent_repo.conf"
fi
# the sessions of a hub task (task manager, workers, deputies): AP_HUB, or the project dir is a worktree the hub marked
if [ -z "$hub" ]; then
  if [ -n "${AP_HUB:-}" ]; then hub=1
  elif [ -n "${CLAUDE_PROJECT_DIR:-}" ] && [ -f "$CLAUDE_PROJECT_DIR/.git" ]; then
    read -r _hg < "$CLAUDE_PROJECT_DIR/.git" 2>/dev/null || true
    _hg=${_hg#gitdir: }
    [ -f "$_hg/agent_hub" ] && hub=1
  fi
fi
# what prefilter_max measures for a Bash call: the whole payload (a long description sends a short command to python,
# which reads more than the prefilter), and only in PostToolUse the command alone (a long tool output counts for
# nothing). A JSON string holds its quotes as \", so no text in the input or output is this key. A payload that also
# holds the PreToolUse key, or no event or another one, is measured whole.
re_pre='"hook_event_name"[[:space:]]*:[[:space:]]*"PreToolUse"'
re_post='"hook_event_name"[[:space:]]*:[[:space:]]*"PostToolUse"'
post=
if [[ $p =~ $re_post ]] && ! [[ $p =~ $re_pre ]]; then post=1; fi
shopt -s nocasematch   # file names ignore case on macOS: no spelling of a protected word skips python
re_rg='"tool_name"[[:space:]]*:[[:space:]]*"(Read|Grep)"'
# bash 3.2 takes seconds to strip quotes from a long text and a hook that times out lets the call through: a Bash
# payload (PostToolUse Bash: command) over this many characters skips the quote stripping and python decides
prefilter_max=1000
if [[ $p =~ $re_rg ]]; then
  # secret-print-guard: Read and Grep go to python only when the payload names a secret file (.env, .secrets)
  if [ "${#p}" -le "$prefilter_max" ]; then
    m=${p//[\"\'\\]/}
    [[ $m =~ $re_secret ]] || exit 0
  fi
elif [ -n "$hub" ] && { [[ $p =~ $re_wt ]] || [[ $p =~ $re_bash ]]; }; then
  :
elif [[ $p =~ $re_wt ]]; then
  if [[ $p =~ $re_path ]]; then
    wp=${BASH_REMATCH[2]}   # BASH_REMATCH is reset by the next match
    [[ $wp =~ $re_words ]] || [[ $wp =~ $re_never ]] || exit 0
  fi
elif [[ $p =~ $re_bash ]] && [[ $p =~ $re_cmd ]]; then
  c=${BASH_REMATCH[1]}
  size=${#p}
  [ -z "$post" ] || size=${#c}
  if [ "$size" -le "$prefilter_max" ] && ! [[ $p =~ $re_orca ]] && ! [[ $p =~ $re_point ]]; then
    n=${c//\\n/}                 # the JSON \n escapes (a backslash-newline), then quotes, backslashes, braces, commas
    n=${n//[\"\'\\\{\},]/}
    m=${c//[\"\'\\]/}           # secret-print-guard: quotes and backslashes out, the JSON \n kept
    # protected words are tested on the raw text and on both stripped copies: a quote or backslash inside hides none
    [[ $c =~ $re_words ]] || [[ $m =~ $re_words ]] || [[ $n =~ $re_words ]] || [[ $m =~ $re_never ]] || [[ $m =~ $re_split ]] || [[ $n =~ $re_never ]] || [[ $n =~ $re_secret ]] || [[ $n =~ pipeline|ceo ]] || [[ $n =~ $re_orca ]] || [[ $m =~ $re_orca ]] || [[ $m =~ $re_secret ]] || [[ $c =~ $re_never ]] || [[ $c == *\{* || $c == *\$\'* ]] || exit 0   # a brace group may split any word
  fi
fi
shopt -u nocasematch

py="$(dirname "$0")/agent_guard.py"
if [ ! -f "$py" ]; then
  echo "board guard: agent_guard.py missing; allowed" >&2
  exit 0
fi

out=$(printf '%s' "$p" | python3 "$py" 2>/dev/null)
rc=$?
last=${out##*$'\n'}
# agent_guard.py's own timer ended the check (SIGPROF 155, SIGALRM 142): refused, never let through
if [ "$rc" -eq 155 ] || [ "$rc" -eq 142 ]; then
  echo "board guard: this call takes too long to check; put long text in a file with the Write tool and run a short command" >&2
  exit 2
fi
if [ "$rc" -ne 0 ]; then
  echo "board guard: agent_guard.py failed (exit $rc); allowed" >&2
  exit 0
fi
point=
upd=
while IFS= read -r _l; do
  case "$_l" in
    "POINT "*) point=${_l#POINT };;
    "UPDATE "*) upd=${_l#UPDATE };;   # helper-model-apply: the launch's input with model and effort, one JSON line
  esac
done <<< "$out"
# one JSON object on stdout: the pointer (additionalContext) and the updated launch input (updatedInput) together
emit_point() {
  [ -n "$point$upd" ] || return 0
  local body=
  if [ -n "$point" ]; then
    point=${point//\\/\\\\}
    point=${point//\"/\\\"}
    body="\"additionalContext\": \"$point\""
  fi
  if [ -n "$upd" ]; then body="${body:+$body, }\"updatedInput\": $upd"; fi
  printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", %s}}\n' "$body"
}
case "$last" in
  OK) emit_point; exit 0;;
  "WARN "*) echo "${last#WARN }" >&2; emit_point; exit 0;;
  "BLOCK "*) echo "${last#BLOCK }" >&2; exit 2;;
  *) echo "board guard: agent_guard.py failed (exit $rc); allowed" >&2; exit 0;;
esac
