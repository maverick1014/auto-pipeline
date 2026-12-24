#!/usr/bin/env bash
# agent-version.sh — is the running plugin older than the newest installed one?
#
#   agent-version.sh running          the running version (folder name above bin/); from a dev checkout
#                                     (claude --plugin-dir): "<plugin.json version> (dev checkout <path> @<sha>)";
#                                     none found: a message on stderr, exit 1
#   agent-version.sh newest           "<NEWEST>\t<CACHE>/<NEWEST>", or nothing
#   agent-version.sh check            STALE -> "<RUNNING>\t<NEWEST>\t<CACHE>/<NEWEST>", exit 0
#                                     else nothing, exit 1
#   agent-version.sh files [ROOT]     the running plugin's files against the release commit of the marketplace copy
#                                     (<claude dir>/plugins/marketplaces/auto-pipeline): ok / TAMPERED (exit 1) /
#                                     unchecked; see agent_files_check.py
#   agent-version.sh hook             UserPromptSubmit hook: one STALE PLUGIN line per session; in an Orca pane it
#                                     also starts agent-reload.sh self (the session reloads itself), and says once
#                                     when that reload did not take
#
# CACHE = <claude dir>/plugins/cache/auto-pipeline/auto-pipeline, <claude dir> =
# $CLAUDE_CONFIG_DIR (when not empty) else $HOME/.claude. Versions are dotted digits
# only. The check path is plain bash: no python, no git. bash 3.2 safe.
# Spec: tests/test_stale_plugin_guard.py (CONTRACT, sections 1-3).
set -u

case "$0" in */*) _d=${0%/*}; [ -n "$_d" ] || _d=/;; *) _d=.;; esac   # dirname "$0" without a start
SELF_DIR=$(cd "$_d" 2>/dev/null && pwd -P)
CLAUDE_DIR="${CLAUDE_CONFIG_DIR:-${HOME:-}/.claude}"
CACHE="$CLAUDE_DIR/plugins/cache/auto-pipeline/auto-pipeline"

ver_newer() {
  local IFS=. i=0 n x y
  local -a a b
  a=($1); b=($2)
  n=${#a[@]}; [ "${#b[@]}" -gt "$n" ] && n=${#b[@]}
  while [ "$i" -lt "$n" ]; do
    x=$((10#${a[$i]:-0})); y=$((10#${b[$i]:-0}))
    [ "$x" -gt "$y" ] && return 0
    [ "$x" -lt "$y" ] && return 1
    i=$((i + 1))
  done
  return 1
}
is_version() {
  case "$1" in
    ""|*[!0-9.]*|.*|*.|*..*) return 1 ;;
  esac
  return 0
}

RUNNING=""
NEWEST=""
find_running() {
  local up name
  # dirname, then basename, of SELF_DIR (a real absolute path), without a start
  up=${SELF_DIR%/*}; [ -n "$up" ] || up=/
  name=${up##*/}; [ "$up" != / ] || name=/
  RUNNING=""
  is_version "$name" && RUNNING="$name"
  return 0
}
find_newest() {
  local cand name
  NEWEST=""
  for cand in "$CACHE"/*/; do
    cand=${cand%/}; name=${cand##*/}
    [ -f "$cand/bin/agent-start.sh" ] || continue
    is_version "$name" || continue
    if [ -z "$NEWEST" ] || ver_newer "$name" "$NEWEST"; then NEWEST="$name"; fi
  done 2>/dev/null
  return 0
}
# dev checkout: the version in plugin.json of CLAUDE_PLUGIN_ROOT (else the script's own root), with path and short sha
dev_running() {
  local root=${CLAUDE_PLUGIN_ROOT:-${SELF_DIR%/*}} pj v sha=""
  [ -d "$root" ] && root=$(cd "$root" 2>/dev/null && pwd -P)
  pj="$root/.claude-plugin/plugin.json"
  [ -f "$pj" ] || return 1
  v=$(sed -n 's/.*"version"[[:space:]]*:[[:space:]]*"\([0-9][0-9.]*\)".*/\1/p' "$pj" 2>/dev/null | head -1)
  is_version "$v" || return 1
  command -v git >/dev/null 2>&1 && sha=$(git -C "$root" rev-parse --short HEAD 2>/dev/null </dev/null)
  if [ -n "$sha" ]; then printf '%s (dev checkout %s @%s)\n' "$v" "$root" "$sha"
  else printf '%s (dev checkout %s)\n' "$v" "$root"; fi
}
is_stale() {
  find_running; find_newest
  [ -n "$RUNNING" ] && [ -n "$NEWEST" ] && ver_newer "$NEWEST" "$RUNNING"
}

# files [ROOT]: the release-hash check. Plain bash until a marketplace copy exists; then one python process.
cmd_files() {
  local root=${1:-} market="$CLAUDE_DIR/plugins/marketplaces/auto-pipeline"
  [ -n "$root" ] || root=${SELF_DIR%/*}
  if [ ! -d "$market" ]; then
    echo "PLUGIN FILES unchecked: no marketplace copy at $market"
    exit 0
  fi
  python3 "$SELF_DIR/agent_files_check.py" "$root" "$market" 2>/dev/null </dev/null
  local rc=$?
  [ "$rc" -le 1 ] || { echo "PLUGIN FILES unchecked: the check did not run"; exit 0; }
  exit "$rc"
}

usage() {
  echo "usage: agent-version.sh running|newest|check|hook|files" >&2
  exit 2
}

cmd_hook() {
  local IN="" sid cwd line tail told rf reloads
  [ -t 0 ] || IN=$(cat)
  is_stale || return 0
  sid=$(printf '%s' "$IN" | sed -n 's/.*"session_id" *: *"\([^"]*\)".*/\1/p' | head -1)
  cwd=$(printf '%s' "$IN" | sed -n 's/.*"cwd" *: *"\([^"]*\)".*/\1/p' | head -1)
  [ -n "$sid" ] || sid="${CLAUDE_CODE_SESSION_ID:-}"
  . "$SELF_DIR/agent-roots.sh" || return 0
  roots_read "$cwd" || return 0
  [ -f "$PROJECT_ROOT/agent_todo.txt" ] || return 0
  rf=""
  if [ -n "$sid" ]; then
    rf="$PROJECT_GITDIR/agent_stale_$sid.reload"
    told=""
    [ -f "$PROJECT_GITDIR/agent_stale_$sid" ] && told=$(head -1 "$PROJECT_GITDIR/agent_stale_$sid")
    if [ "$told" = "$NEWEST" ]; then
      # told before; the one more line: a reload sent for this version that did not take (once)
      if [ -f "$rf" ] && [ "$(sed -n 1p "$rf")" = "fail" ] && [ -z "$(sed -n 3p "$rf")" ]; then
        printf 'fail\n%s\ntold\n' "$(sed -n 2p "$rf")" > "$rf" 2>/dev/null
        printf 'STALE PLUGIN: the auto reload to %s did not run (%s): type /reload-plugins at the next quiet point. Rule: rules/traps.md (W16).\n' "$NEWEST" "$(sed -n 2p "$rf" | head -1)"
        return 0
      fi
      if [ -f "$rf" ] && [ "$(sed -n 1p "$rf")" = "$NEWEST" ] && [ -z "$(sed -n 2p "$rf")" ]; then
        printf '%s\ntold\n' "$NEWEST" > "$rf" 2>/dev/null
        printf 'STALE PLUGIN: the auto reload to %s did not take: restart with claude --resume %s. Rule: rules/traps.md (W16).\n' "$NEWEST" "$sid"
      fi
      return 0
    fi
    rm -f "${rf:?}" 2>/dev/null
    tail="(no restart; only if this line comes back: claude --resume $sid)."
  else
    tail="(no restart; only if this line comes back: claude --resume)."
  fi
  # in an Orca pane the session reloads itself (agent-reload.sh): the waiter is detached, the hook returns at once
  reloads=0
  if [ -x "$SELF_DIR/agent-reload.sh" ]; then
    if ( [ -d "$cwd" ] && cd "$cwd" 2>/dev/null; AGENT_RELOAD_SID="$sid" AGENT_RELOAD_ONLY_IF_STALE=1 \
         "$SELF_DIR/agent-reload.sh" self ) </dev/null >/dev/null 2>&1; then reloads=1; fi
  fi
  if [ "$reloads" = 1 ]; then
    printf 'STALE PLUGIN: this session runs %s, %s is installed. Call %s/%s/bin/... for every script and in every subagent brief. This session reloads itself at the next idle point: type nothing, no restart. Rule: rules/traps.md (W16).\n' \
      "$RUNNING" "$NEWEST" "$CACHE" "$NEWEST"
  else
    printf 'STALE PLUGIN: this session runs %s, %s is installed. Call %s/%s/bin/... for every script and in every subagent brief. Type /reload-plugins at the next quiet point %s Rule: rules/traps.md (W16).\n' \
      "$RUNNING" "$NEWEST" "$CACHE" "$NEWEST" "$tail"
  fi
  if [ -n "$sid" ]; then
    mkdir -p "$PROJECT_GITDIR" 2>/dev/null
    printf '%s\n' "$NEWEST" > "$PROJECT_GITDIR/agent_stale_$sid" 2>/dev/null
  fi
  return 0
}

case "${1:-}" in
  running)
    find_running
    if [ -n "$RUNNING" ]; then echo "$RUNNING"; exit 0; fi
    dev_running && exit 0
    echo "agent-version.sh: no plugin version found (not a cache version folder, no .claude-plugin/plugin.json at ${CLAUDE_PLUGIN_ROOT:-${SELF_DIR%/*}})" >&2
    exit 1 ;;
  newest)  find_newest; [ -n "$NEWEST" ] && printf '%s\t%s/%s\n' "$NEWEST" "$CACHE" "$NEWEST"; exit 0 ;;
  check)
    if is_stale; then printf '%s\t%s\t%s/%s\n' "$RUNNING" "$NEWEST" "$CACHE" "$NEWEST"; exit 0; fi
    exit 1 ;;
  hook)    cmd_hook 2>/dev/null; exit 0 ;;
  files)   cmd_files "${2:-}" ;;
  *)       usage ;;
esac
