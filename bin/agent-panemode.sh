# agent-panemode.sh — sourced, builtins only (starts no process). The one rank + cap for a new pane's permission mode.
#   pane_mode_cap <setting> <git common dir>   sets PANE_MODE (the setting, capped at this session's own mode) and
#                                              PANE_CAPPED=1 when it was lowered. Own mode = <git dir>/agent_mode_<sid>.
# Rank: plan < default|manual < acceptEdits < auto < bypassPermissions. Own mode missing, no/unsafe session id, or not
# in the rank: the setting. Only ever lowers.
pane_mode_rank() {
  case "$1" in plan) PANE_RANK=1;; default|manual) PANE_RANK=2;; acceptEdits) PANE_RANK=3;; auto) PANE_RANK=4;;
    bypassPermissions) PANE_RANK=5;; *) PANE_RANK=0;; esac
}
pane_mode_cap() {
  local want="$1" gd="${2:-}" sid="${CLAUDE_CODE_SESSION_ID:-}" own="" f rw ro
  PANE_MODE="$want"; PANE_CAPPED=0
  case "$sid" in ''|[!A-Za-z0-9]*|*[!A-Za-z0-9_-]*) return 0;; esac
  f="$gd/agent_mode_$sid"
  if [ -n "$gd" ] && [ -f "$f" ]; then IFS= read -r own < "$f" 2>/dev/null || own=""; fi
  pane_mode_rank "$want"; rw=$PANE_RANK
  pane_mode_rank "$own"; ro=$PANE_RANK
  if [ "$ro" -gt 0 ] && [ "$rw" -gt "$ro" ]; then PANE_MODE="$own"; PANE_CAPPED=1; fi
  return 0
}
