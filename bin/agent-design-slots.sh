#!/usr/bin/env bash
# agent-design-slots.sh — which agent fills each design slot of this repo (requirements/phase-a-design-lane.md, Slots).
#
#   agent-design-slots.sh resolve            when check fails: that one check line, exit 1, no rows. Else one line per slot, in the order brief examples mock domain architect:
#                                            <slot>TAB<agent name>TAB<repo|plugin|none>
#                                            repo   = design.<slot> in agent_repo.conf names an existing .claude/agents/<name>.md
#                                            plugin = no key (or an empty one): the plugin's default agent design-<slot>
#                                            none   = domain with no key (that slot is skipped)
#   agent-design-slots.sh check              exit 0 when the keys are fine; else exit 1 with ONE line: an unknown
#                                            design.* key (names the 5 slots), an agent file that is missing, or one whose
#                                            frontmatter name: is absent or differs from the file name (launch is by that name)
#   agent-design-slots.sh set <slot> <agent> writes design.<slot>=<agent> into agent_repo.conf (the rest of the file stays);
#                                            an empty <agent> removes the key. Refuses an unknown slot or a missing file.
#
# The slots are fixed: nothing adds one. The repo's agents live in <main repo root>/.claude/agents/<name>.md.
# bash 3.2 safe. Roots from agent-roots.sh, the conf read from agent_conf.py.
set -u

case "$0" in */*) _d=${0%/*}; [ -n "$_d" ] || _d=/;; *) _d=.;; esac
SELF_DIR=$(cd "$_d" 2>/dev/null && pwd -P)
. "$SELF_DIR/agent-roots.sh"

SLOTS="brief examples mock domain architect"
SLOT_LIST="brief, examples, mock, domain, architect"

roots_read
CONF="$PROJECT_ROOT/agent_repo.conf"
AGENTS="$PROJECT_ROOT/.claude/agents"

bad_slot() { printf 'design slot "%s" is not one of: %s\n' "$1" "$SLOT_LIST"; }
bad_file() { printf 'design.%s=%s: .claude/agents/%s.md not found\n' "$1" "$2" "$2"; }

# bad_name <file name> <frontmatter name or empty>: Claude Code launches an agent by its frontmatter name
bad_name() {
  if [ -z "$2" ]; then printf '.claude/agents/%s.md has no name: in its frontmatter (it must be "%s")\n' "$1" "$1"
  else printf '.claude/agents/%s.md: frontmatter name "%s" differs from the file name "%s"\n' "$1" "$2" "$1"; fi
}

# fm_name <file>: the name: of the frontmatter (first block between --- lines), empty when none
fm_name() {
  local line n=0 v
  while IFS= read -r line || [ -n "$line" ]; do
    line=${line%$'\r'}
    if [ "$n" = 0 ]; then [ "$line" = "---" ] || return 0; n=1; continue; fi
    [ "$line" = "---" ] && return 0
    line=${line#"${line%%[![:space:]]*}"}
    case "$line" in
      name:*) v=${line#name:}; v=${v#"${v%%[![:space:]]*}"}
              case "$v" in "#"*) v="";; esac
              v=${v%%[[:space:]]#*}; v=${v%"${v##*[![:space:]]}"}
              v=${v#[\"\']}; v=${v%[\"\']}; printf '%s' "$v"; return 0;;
    esac
  done < "$1"
}

# name_ok <agent>: 0 when the file's frontmatter name is the file name; else prints the one refusing line, returns 1
name_ok() {
  local fm
  fm=$(fm_name "$AGENTS/$1.md")
  [ "$fm" = "$1" ] && return 0
  bad_name "$1" "$fm"; return 1
}

# valid_name <name>: a plain file name, no path part
valid_name() {
  case "$1" in
    ""|.*|*/*|*[!A-Za-z0-9._-]*) return 1;;
  esac
  return 0
}

is_slot() {
  local s
  for s in $SLOTS; do [ "$s" = "$1" ] && return 0; done
  return 1
}

# keys: the design.* keys of the conf as "slot<TAB>value" lines, "?<TAB>key" for an unknown key
# A failing design-keys prints ONE line to stderr (exit code, first stderr line) and gives no keys: the callers keep the defaults.
keys() {
  local out err rc first
  err=$(mktemp "${TMPDIR:-/tmp}/ap-design-keys.XXXXXX" 2>/dev/null) || err=/dev/null
  out=$(python3 "$SELF_DIR/agent_conf.py" design-keys "$PROJECT_ROOT" 2>"$err"); rc=$?
  if [ "$rc" != 0 ]; then
    first=$(head -n 1 "$err" 2>/dev/null)
    printf 'agent-design-slots: cannot read design slot settings (agent_conf.py design-keys exit %s): %s; using defaults\n' "$rc" "${first:-no message}" >&2
    out=""
  fi
  [ "$err" = /dev/null ] || rm -f "${err:?}"
  [ -z "$out" ] || printf '%s\n' "$out"
  return 0
}

# value_of <slot> <keys text>: the value of the slot's key, empty when none
value_of() {
  while IFS=$'\t' read -r k v; do
    [ "$k" = "$1" ] && { printf '%s' "$v"; return 0; }
  done <<<"$2"
  return 0
}

cmd_resolve() {
  local K s v kind name bad
  bad=$(cmd_check) || { printf '%s\n' "$bad"; return 1; }
  K=$(keys 2>/dev/null)
  for s in $SLOTS; do
    v=$(value_of "$s" "$K")
    if [ -n "$v" ]; then
      name=$v; kind=repo
    elif [ "$s" = domain ]; then
      name=""; kind=none
    else
      name="design-$s"; kind=plugin
    fi
    printf '%s\t%s\t%s\n' "$s" "$name" "$kind"
  done
}

cmd_check() {
  local K k v
  K=$(keys)
  while IFS=$'\t' read -r k v; do
    [ -n "$k" ] || continue
    if [ "$k" = "?" ]; then
      bad_slot "${v#design.}"; return 1
    fi
    [ -n "$v" ] || continue
    if ! valid_name "$v" || [ ! -f "$AGENTS/$v.md" ]; then
      bad_file "$k" "$v"; return 1
    fi
    name_ok "$v" || return 1
  done <<<"$K"
  return 0
}

cmd_set() {
  local slot=$1 agent=${2-} tmp line lk wrote=0
  if ! is_slot "$slot"; then bad_slot "$slot"; return 1; fi
  if [ -n "$agent" ] && { ! valid_name "$agent" || [ ! -f "$AGENTS/$agent.md" ]; }; then
    bad_file "$slot" "$agent"; return 1
  fi
  if [ -n "$agent" ]; then name_ok "$agent" || return 1; fi
  tmp="$CONF.tmp.$$"
  : > "$tmp" || { echo "design-slots: cannot write $CONF"; return 1; }
  if [ -f "$CONF" ]; then
    while IFS= read -r line || [ -n "$line" ]; do
      # the same key reading as agent_conf.py design_keys: a comment is skipped, the key is trimmed
      lk=${line%%=*}; lk=${lk#"${lk%%[![:space:]]*}"}; lk=${lk%"${lk##*[![:space:]]}"}
      case "$line" in
        *=*) ;;
        *) lk="";;
      esac
      case "${line#"${line%%[![:space:]]*}"}" in
        "#"*) lk="";;
      esac
      case "$lk" in
        "design.$slot")
          if [ -n "$agent" ] && [ "$wrote" = 0 ]; then printf 'design.%s=%s\n' "$slot" "$agent" >> "$tmp"; wrote=1; fi;;
        *) printf '%s\n' "$line" >> "$tmp";;
      esac
    done < "$CONF"
  fi
  if [ -n "$agent" ] && [ "$wrote" = 0 ]; then printf 'design.%s=%s\n' "$slot" "$agent" >> "$tmp"; fi
  if [ ! -s "$tmp" ] && [ ! -f "$CONF" ]; then rm -f "${tmp:?}"; return 0; fi
  mv "$tmp" "$CONF"
}

case "${1:-}" in
  resolve) cmd_resolve;;
  check)   cmd_check;;
  set)
    [ $# -ge 3 ] || { echo "usage: agent-design-slots.sh set <slot> <agent>"; exit 2; }
    cmd_set "$2" "$3";;
  *) echo "usage: agent-design-slots.sh resolve | check | set <slot> <agent>"; exit 2;;
esac
