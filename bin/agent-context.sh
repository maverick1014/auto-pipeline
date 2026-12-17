#!/usr/bin/env bash
# agent-context.sh — Stop hook, the context guard (rules/context.md, tests/test_agent_context.py).
# A main manager, a task manager or the CEO whose context reaches the setting context_clear_at (tokens, 0 = off), or
# whose task just closed (`todo done` leaves agent_context_closed_<session id> in the git dir), saves its state, then
# clears (task closed) or compacts (over the limit, mid-work) itself at its next idle point. The decision is
# agent_context.py (transcript's last assistant usage); this script gates, queues and prints.
#   Orca pane: agent-reload.sh self --text /clear|/compact (types only into an empty input box after tui-idle, no owner question
#   open, no human typed for clear_quiet_min minutes, no agent of this session still running)
#   plain or cloud: one line to the human, "type /clear" or "type /compact"
# An idle main manager (nothing open, live CEO lists the repo, setting manager_idle_close) closes itself the same way:
# /exit typed by the waiter, then agent-idle-close.sh (waits for the pid to end, releases the seat, state line); plain: only a hint, "type /exit".
# Never for a subagent (agent_id), a worker or a deputy (AGENT_ROLE other than task-manager). Always exit 0.
# Stop hook output: {"decision":"block","reason":...} once, to make the session save its state; {"systemMessage":...}.
set -u
case "${AGENT_ROLE:-}" in ''|task-manager) ;; *) exit 0;; esac
[ -t 0 ] && exit 0
IN=$(cat 2>/dev/null) || IN=""
case "$IN" in *'"agent_id"'*) exit 0;; esac
case "$0" in */*) _d=${0%/*}; [ -n "$_d" ] || _d=/;; *) _d=.;; esac
SELF_DIR=$(cd "$_d" 2>/dev/null && pwd -P) || exit 0
. "$SELF_DIR/agent-roots.sh" 2>/dev/null || exit 0
{
  field() { printf '%s' "$IN" | sed -n 's/.*"'"$1"'" *: *"\([^"\\]*\)".*/\1/p' | head -n 1; }
  TP=$(field transcript_path); SID=$(field session_id); HCWD=$(field cwd)
  [ -n "$TP" ] && [ -f "$TP" ] || exit 0
  case "$SID" in ''|*[!A-Za-z0-9._-]*) exit 0;; esac
  ACTIVE=0
  printf '%s' "$IN" | grep -q '"stop_hook_active" *: *true' && ACTIVE=1
  roots_read "$HCWD"
  repo_set_up || exit 0
  role_read    # main, takeover, spawned (task manager) act; second and closed only as the registered CEO (decided in python)
  OUT=$(python3 "$SELF_DIR/agent_context.py" hook "$TP" "$SID" "$STATE_DIR/agent_state.txt" "$PROJECT_GITDIR/agent_ask.txt" "$PROJECT_GITDIR" "$ACTIVE" "$role" "$PROJECT_ROOT" </dev/null)
  case "$OUT" in NONE|'')   # nothing for the context: may an idle main manager close (manager-on-demand)?
    OUT=$(python3 "$SELF_DIR/agent_context.py" idle "$TP" "$SID" "$PROJECT_GITDIR/agent_ask.txt" "$PROJECT_GITDIR" "$ACTIVE" "$role" "$PROJECT_ROOT" "$STATE_DIR" "${ME:-}" </dev/null);;
  esac
  case "$OUT" in
    QUEUE*exit)
      rk=$( . "$SELF_DIR/agent-runtime.sh" && runtime_kind 2>/dev/null </dev/null ) || rk=""
      if [ "$rk" = orca ] && [ -n "${ORCA_TERMINAL_HANDLE:-}" ] && command -v orca >/dev/null 2>&1; then
        AGENT_RELOAD_GITDIR=$PROJECT_GITDIR AGENT_RELOAD_SID=$SID AGENT_CONTEXT_STATE_DIR=$STATE_DIR AGENT_CONTEXT_ROOT=$PROJECT_ROOT AGENT_CONTEXT_ME=$ME AGENT_CONTEXT_TRANSCRIPT=$TP AGENT_CONTEXT_QUEUED=$(date +%s) "$SELF_DIR/agent-reload.sh" self --text /exit >/dev/null 2>&1 </dev/null
        printf '{"systemMessage":"IDLE: nothing open, state saved. This manager closes itself at the next quiet point; the CEO reopens it on demand (S8)."}\n'
      else   # plain or cloud: a hint only, after the same holds and the quiet floor as the waiter; no state line, no release (a dead pid frees the seat)
        qm=$(python3 "$SELF_DIR/agent_conf.py" get clear_quiet_min 2>/dev/null </dev/null) || qm=""
        qm=$(printf '%s' "${qm%% (from *}" | tr -d '[:space:]'); case "$qm" in ''|*[!0-9]*) qm=30;; esac
        [ "$qm" -ge 10 ] || qm=10
        if [ "$(python3 "$SELF_DIR/agent_context.py" hold "$PROJECT_GITDIR" "$STATE_DIR" "$SID" "${ME:-}" "$PROJECT_ROOT" "$TP" "$(date +%s)" /exit 2>/dev/null </dev/null)" = ok ] \
           && "$SELF_DIR/agent-owner-order.sh" human-quiet --session "$SID" --minutes "$qm" --repo "$PROJECT_ROOT" >/dev/null 2>&1 </dev/null; then
          printf '{"systemMessage":"IDLE: nothing open; type /exit when done. The CEO reopens this manager on demand (S8)."}\n'
        fi
      fi;;
    BLOCK*)
      reason=${OUT#BLOCK$'\t'}; reason=${reason//\\/\\\\}; reason=${reason//\"/\\\"}
      printf '{"decision":"block","reason":"%s"}\n' "$reason";;
    NOTE*)
      why=${OUT#NOTE$'\t'}; why=${why//\\/}; why=${why//\"/}; why=$(printf '%s' "$why" | tr -d '\000-\037\177')
      printf '{"systemMessage":"%s"}\n' "$why";;
    QUEUE*)
      IFS=$'\t' read -r _ kind tokens at <<<"$OUT"
      ( cd "$STATE_DIR" && "$SELF_DIR/agent-file.sh" state add "CONTEXT /$kind queued: $tokens tokens (limit $at)" ) >/dev/null 2>&1
      rk=$( . "$SELF_DIR/agent-runtime.sh" && runtime_kind 2>/dev/null </dev/null ) || rk=""
      if [ "$rk" = orca ] && [ -n "${ORCA_TERMINAL_HANDLE:-}" ] && command -v orca >/dev/null 2>&1; then
        AGENT_RELOAD_GITDIR=$PROJECT_GITDIR AGENT_RELOAD_SID=$SID AGENT_CONTEXT_STATE_DIR=$STATE_DIR AGENT_CONTEXT_ROOT=$PROJECT_ROOT AGENT_CONTEXT_ME=$ME AGENT_CONTEXT_TRANSCRIPT=$TP AGENT_CONTEXT_QUEUED=$(date +%s) "$SELF_DIR/agent-reload.sh" self --text "/$kind" >/dev/null 2>&1 </dev/null
        printf '{"systemMessage":"CONTEXT: %s tokens. State saved, /%s queued for the next idle point (S8)."}\n' "$tokens" "$kind"
      elif [ "$kind" = clear ]; then
        printf '{"systemMessage":"CONTEXT: task closed, state saved. Type /clear (the start hook prints the state again) (S8)."}\n'
      else
        printf '{"systemMessage":"CONTEXT: %s tokens, state saved. Type /compact (S8)."}\n' "$tokens"
      fi;;
  esac
} 2>/dev/null
exit 0
