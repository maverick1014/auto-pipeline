#!/usr/bin/env bash
# =============================================================================
# store-play-release.sh — upload an Android App Bundle to Google Play and
# publish it to a track, driving Chrome through `orca computer` (macOS
# accessibility). The general form of a script proven end to end on one app.
#
# Every app value is a repo fact in agent_repo.conf (never in this file):
#   store_android_package   the application id (checked against the bundle)
#   store_play_dev_id       Play Console developer id (it is in the console URLs)
#   store_play_app_id       Play Console app id (it is in the console URLs)
#   store_play_account      the Google account for ?authuser= (Chrome's own profile is not switched)
#   store_play_notes_langs  release-notes languages, the store listing's own (default en-US)
#   store_release_history   optional: the release history file; every run ends with one RELEASE HISTORY: line
# A missing fact stops the script with one line that names it.
#
# USAGE
#   store-play-release.sh [--dry-run] <aab-path> [track] [notes-file]
#     track       internal (default) | alpha | beta | production
#     notes-file  plain text; wrapped in the first notes language if it has no tags
#     --dry-run   print the Play URL (and the notes languages) and stop: nothing is opened, no tool is called
#   PLAY_PUBLISH=0  upload the bundle and stage the release, do not publish (it still uploads and burns the build number, so on alpha, beta and production it needs PLAY_OWNER_OK=1 too; only --dry-run opens nothing)
#   PLAY_RESUME=1   the "Prepare release" page is already the front tab: start at the upload
#   PLAY_OWNER_OK=1 the owner's verified word: any upload to alpha, beta or production (PLAY_PUBLISH=0 too) is refused without it
#   PLAY_RELEASE_NAME  the release name expected on the track page at the end (with "Available to")
#   STORE_OPEN_CMD  a command that takes the URL and opens it (default: open -a "Google Chrome")
#   STORE_CONF      the agent_repo.conf to read (default: the git top level, else the current folder)
#
# WHY NOT THE CHROME EXTENSION: its file upload tool caps at 10 MB; a bundle is
# bigger, so it goes in through the native macOS Open panel, which only
# accessibility can drive.
#
# THE TRAPS THIS SCRIPT IS BUILT AROUND
#   1. `orca computer list-windows` returns [] for Chrome (no --restore-window).
#      Discover windows through `get-app-state --restore-window`.
#   2. Coordinate clicks fail ("no longer the focused topmost recipient") while
#      the browser window and the Open panel are both alive. Click by
#      --element-index; prefer the keyboard inside the panel.
#   3. Element indices are NOT stable across renders. Resolve every element by
#      its LABEL right before using it.
#   4. bash 3.2 (macOS): no declare -A, mapfile or ${x,,}. Use case.
# =============================================================================
set -uo pipefail

log () { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
die () { echo "FATAL: $*" >&2; exit 1; }

# ---- repo facts -------------------------------------------------------------
conf_file () {
  if [ -n "${STORE_CONF:-}" ]; then printf '%s\n' "$STORE_CONF"; return 0; fi
  local top
  top="$(git rev-parse --show-toplevel 2>/dev/null)" || top="$PWD"
  printf '%s\n' "$top/agent_repo.conf"
}
CONF="$(conf_file)"
fact () {   # fact <key> [default]: the value of the last "<key> = <value>" line, blanks trimmed at both ends
  local l v="" got="" key="$1"
  if [ -f "$CONF" ] && [ -r "$CONF" ]; then
    while IFS= read -r l || [ -n "$l" ]; do
      if [[ $l =~ ^[[:space:]]*${key}[[:space:]]*= ]]; then v="${l#*=}"; got=1; fi
    done < "$CONF"
  fi
  v="${v#"${v%%[![:space:]]*}"}"; v="${v%"${v##*[![:space:]]}"}"
  if [ -n "$got" ] && [ -n "$v" ]; then printf '%s\n' "$v"; else printf '%s\n' "${2:-}"; fi
}
need_facts () {   # need_facts <key>...: one line naming every missing fact, exit 1
  local k miss=""
  for k in "$@"; do [ -n "$(fact "$k")" ] || miss="$miss $k"; done
  [ -z "$miss" ] || die "missing repo fact(s) in $CONF:$miss"
}

track_path () {
  case "$1" in
    internal)   echo "tracks/internal-testing" ;;
    alpha)      echo "tracks/closed-testing" ;;
    beta)       echo "tracks/open-testing" ;;
    production) echo "tracks/production" ;;
    *)          return 1 ;;
  esac
}

# ---- arguments --------------------------------------------------------------
DRY=0
case "${STORE_DRY_RUN:-0}" in 1) DRY=1 ;; esac
ARGS=""
for _a in "$@"; do
  case "$_a" in
    --dry-run) DRY=1 ;;
    -h|--help) sed -n '2,39p' "$0"; exit 0 ;;
    -*) die "unknown flag: $_a" ;;
    *) ARGS="$ARGS|$_a" ;;
  esac
done
OLDIFS="$IFS"; IFS='|'; set -- $ARGS; IFS="$OLDIFS"; shift
AAB="${1:-}"
TRACK="${2:-internal}"
NOTES_FILE="${3:-}"
[ -n "$AAB" ] || die "usage: store-play-release.sh [--dry-run] <aab-path> [track] [notes-file]"

need_facts store_android_package store_play_dev_id store_play_app_id store_play_account
PKG="$(fact store_android_package)"
DEV_ID="$(fact store_play_dev_id)"
APP_ID="$(fact store_play_app_id)"
ACCOUNT="$(fact store_play_account)"
LANGS="$(fact store_play_notes_langs en-US)"
LANGS="$(printf '%s' "$LANGS" | tr ',' ' ')"
FIRST_LANG="${LANGS%% *}"

TRACK_PATH="$(track_path "$TRACK")" \
  || die "unknown track '$TRACK' (internal|alpha|beta|production)"
BASE="https://play.google.com/console/developers/${DEV_ID}/app/${APP_ID}/${TRACK_PATH}?authuser=${ACCOUNT}"
OVERVIEW="https://play.google.com/console/developers/${DEV_ID}/app/${APP_ID}/publishing?authuser=${ACCOUNT}"

# ---- release history line (exit 0 only; every run, --dry-run too) ------------
HIST_HERE="$(cd "$(dirname "$0")" && pwd)"
hist_line () {   # hist_line <exit status> <version> <build> <track>
  [ "$1" = "0" ] || return 0
  local hf pre="" v="${2:-<v>}" b="${3:-<b>}"
  hf="$(fact store_release_history)"
  if [ -z "$hf" ]; then
    echo "RELEASE HISTORY: skipped: store_release_history is not set in $CONF"
    return 0
  fi
  [ -z "${STORE_CONF:-}" ] || pre="STORE_CONF=\"$STORE_CONF\" "
  echo "RELEASE HISTORY: once the event is confirmed run: ${pre}python3 \"$HIST_HERE/store-release-history.py\" record --store play --event upload --track $4 --version $v --build $b"
}

# The release name "<build> (<version>)" fills the version and build when PLAY_RELEASE_NAME is set.
_rv=""; _rb=""
_pat='^([0-9]+)[[:space:]]*\(([^)]+)\)'
if [[ "${PLAY_RELEASE_NAME:-}" =~ $_pat ]]; then _rb="${BASH_REMATCH[1]}"; _rv="${BASH_REMATCH[2]}"; fi
trap '_rc=$?; hist_line "$_rc" "$_rv" "$_rb" "$TRACK"' EXIT

# Keep only the release-notes blocks of the listing's languages; wrap untagged text in the first one.
filter_notes () {   # stdin = notes; prints the kept notes; "dropped: <tags>" goes to stderr
  python3 -c '
import re, sys
langs = sys.argv[1].split()
text = sys.stdin.read().strip()
blocks = re.findall(r"<([A-Za-z]{2,3}-[A-Za-z0-9]{2,4})>(.*?)</\1>", text, re.S)
if not blocks:
    print("<%s>\n%s\n</%s>" % (langs[0], text, langs[0])); sys.exit(0)
keep = [(t, b) for t, b in blocks if t in langs]
drop = [t for t, b in blocks if t not in langs]
if drop:
    sys.stderr.write("dropped: %s\n" % " ".join(drop))
print("\n".join("<%s>%s</%s>" % (t, b, t) for t, b in keep))
' "$LANGS"
}

# The notes are checked before anything opens: a typo must never lead to a real upload.
if [ -n "$NOTES_FILE" ]; then
  [ -f "$NOTES_FILE" ] || die "no such notes file: $NOTES_FILE"
  [ -n "$(filter_notes < "$NOTES_FILE" 2>/dev/null)" ] \
    || die "no release-notes block of the listing languages ($LANGS) in $NOTES_FILE"
fi

if [ "$DRY" = "1" ]; then
  log "package : $PKG"
  log "track   : $TRACK"
  echo "URL $TRACK: $BASE"
  [ "$TRACK" = "production" ] && echo "URL overview: $OVERVIEW"
  if [ -n "$NOTES_FILE" ] && [ -f "$NOTES_FILE" ]; then
    kept="$(filter_notes < "$NOTES_FILE" 2>/dev/null | grep -o '^<[A-Za-z0-9-]*>' | tr -d '<>' | tr '\n' ' ')"
    log "notes languages kept: ${kept:-none} (listing languages: $LANGS)"
  else
    log "notes languages (listing): $LANGS"
  fi
  log "dry run: nothing opened"
  exit 0
fi

# The agent alone uploads only to the internal track. Any upload to alpha, beta (open testing is
# public) or production needs the owner's verified word, each time, whatever PLAY_PUBLISH says.
if [ "$TRACK" != "internal" ] && [ "${PLAY_OWNER_OK:-0}" != "1" ]; then
  die "$TRACK needs the owner's verified word: set PLAY_OWNER_OK=1 after it (PLAY_PUBLISH=0 does not lift this: staging still uploads the bundle and burns the build number; only --dry-run opens nothing)"
fi

APP="Google Chrome"
TMP="$(mktemp -d)"; trap '_rc=$?; [ -z "$TMP" ] || rm -rf "${TMP:?}"; hist_line "$_rc" "$_rv" "$_rb" "$TRACK"' EXIT

[ -f "$AAB" ] || die "no such AAB: $AAB"
AAB="$(cd "$(dirname "$AAB")" && pwd)/$(basename "$AAB")"
if command -v unzip >/dev/null 2>&1; then
  unzip -p "$AAB" base/manifest/AndroidManifest.xml 2>/dev/null | grep -aq "$PKG" \
    || log "WARNING: the bundle's manifest does not name $PKG - check it is the right app"
fi

open_url () {
  if [ -n "${STORE_OPEN_CMD:-}" ]; then "$STORE_OPEN_CMD" "$1"; else open -a "$APP" "$1"; fi
}

# ---- accessibility helpers --------------------------------------------------

# Snapshot Chrome's tree. Retries: --restore-window intermittently reports
# "no on-screen window" when Chrome sits on a Space that is not frontmost.
ax_state () {
  local out="$TMP/state.json" i
  for i in 1 2 3 4 5; do
    orca computer get-app-state --app "$APP" --restore-window --no-screenshot --json >"$out" 2>&1
    python3 -c "import json,sys; sys.exit(0 if json.load(open('$out')).get('ok') else 1)" && { echo "$out"; return 0; }
    sleep 2
  done
  return 1
}

# Element index whose tree line contains $2. Resolve immediately before use.
# $3 = "last" takes the last match (the dialog's button, not the page's).
ax_index () {
  python3 - "$1" "$2" "${3:-first}" <<'PY'
import json,sys
d=json.load(open(sys.argv[1]))
hit=None
for l in d['result']['snapshot'].get('treeText','').splitlines():
    if sys.argv[2] in l:
        hit=l.strip().split()[0]
        if sys.argv[3] != 'last': break
if hit: print(hit)
PY
}

ax_has () { grep -qF "$2" <(python3 -c "
import json;print(json.load(open('$1'))['result']['snapshot'].get('treeText',''))"); }

ax_click () {  # $1 = element index
  orca computer click --app "$APP" --element-index "$1" --restore-window --no-screenshot --json 2>&1 \
    | python3 -c "import json,sys;d=json.load(sys.stdin);sys.exit(0 if d.get('ok') else 1)"
}
ax_key   () { orca computer press-key --app "$APP" --key "$1" --restore-window --no-screenshot --json >/dev/null 2>&1; }
ax_hot   () { orca computer hotkey   --app "$APP" --key "$1" --restore-window --no-screenshot --json >/dev/null 2>&1; }
ax_type  () { orca computer type-text --app "$APP" --text "$1" --restore-window --no-screenshot --json >/dev/null 2>&1; }

# Click the first (or last) element matching a label, re-reading the tree first.
click_label () {  # $1 = label, $2 = human description, $3 = last
  local s i
  s="$(ax_state)" || die "cannot read Chrome ($2)"
  i="$(ax_index "$s" "$1" "${3:-first}")"
  [ -n "$i" ] || die "element not found: '$1' ($2)"
  ax_click "$i" || die "click failed on '$1' ($2)"
  log "clicked $2 (element $i)"
}

# The window tree in $s must name the asked track by its page heading or address-bar path (never the
# menu, which lists every track); anything else, or no evidence, stops the run. See store-check-track.py.
check_track () {  # $1 = where, for the message
  python3 "$(dirname "${BASH_SOURCE[0]}")/store-check-track.py" "$s" "$TRACK" >"$TMP/track.out" 2>&1 \
    || die "wrong track or no proof of it ($1): $(head -1 "$TMP/track.out") - not going on"
}

# ---- preflight --------------------------------------------------------------
log "AAB  : $AAB ($(du -h "$AAB" | cut -f1))"
log "track : $TRACK"
orca computer permissions --json 2>/dev/null \
  | grep -q '"status": *"granted"' || die "grant Orca accessibility: orca computer permissions"

# PLAY_RESUME=1: the "Prepare release" page is ALREADY the front tab (a previous run died
# after creating the draft) - skip opening the track and creating the release, start at the
# upload. Re-running from step 1 would open a second tab on the same draft.
if [ "${PLAY_RESUME:-0}" = "1" ]; then
  log "PLAY_RESUME=1 - continuing on the open Prepare release page"
else
# ---- 1. open the track ------------------------------------------------------
log "opening the $TRACK track"
open_url "$BASE"
sleep 8

# ---- 2. create the release --------------------------------------------------
# A track that already holds a draft shows "Edit release" instead. The track page renders
# its buttons AFTER the dashboard's own widgets, so a fixed sleep reads the tree too early:
# poll up to 60 s.
for _i in 1 2 3 4 5 6 7 8 9 10 11 12; do
  s="$(ax_state)" || die "cannot read Chrome (track page)"
  if ax_has "$s" "button Create new release" || ax_has "$s" "button Edit release"; then break; fi
  sleep 5
done
if ax_has "$s" "button Create new release"; then
  click_label "button Create new release" "Create new release"
elif ax_has "$s" "button Edit release"; then
  click_label "button Edit release" "Edit release (draft already exists)"
else
  die "neither 'Create new release' nor 'Edit release' on the $TRACK track page"
fi
fi

# ---- 3. upload the bundle ---------------------------------------------------
# The production prepare page renders slower than internal's: poll for the button.
for i in $(seq 1 15); do
  s="$(ax_state)" && ax_has "$s" "button Upload" && break
  sleep 4
done
ax_has "$s" "button Upload" || die "the Prepare release page never showed 'Upload'"
check_track "before the upload"
click_label "button Upload" "Upload"
sleep 3
s="$(ax_state)" || die "cannot read Chrome after Upload"
ax_has "$s" "Where:" || die "the native Open panel never appeared"

# Go-to-folder with the FULL FILE path. Typing the file (not the folder) makes the panel
# pre-select it. TWO Returns, not one: the first dismisses the Go-to-folder sheet and leaves
# the file SELECTED with Open still disabled; the second presses Open.
log "feeding the Open panel: $AAB"
ax_hot "Cmd+Shift+G"; sleep 1
ax_hot "Cmd+A"
ax_type "$AAB";       sleep 1
ax_key  Return;       sleep 3

BASENAME="$(basename "$AAB")"
s="$(ax_state)" || die "cannot read the Open panel"
ax_has "$s" "$BASENAME" || die "the panel never selected $BASENAME"
ax_key  Return;       sleep 3

# Verify the PAGE took the file - the panel closing proves nothing.
for i in $(seq 1 30); do
  s="$(ax_state)" && ax_has "$s" "button Remove $BASENAME" && break
  sleep 4
done
ax_has "$s" "button Remove $BASENAME" || die "Play never accepted $BASENAME"
log "bundle accepted by Play"

# ---- 4. release notes -------------------------------------------------------
if [ -n "$NOTES_FILE" ]; then
  NOTES="$(filter_notes < "$NOTES_FILE")" || die "cannot read the notes file"
  [ -n "$NOTES" ] || die "no release-notes block is in the listing languages ($LANGS)"
  log "writing release notes (languages: $LANGS)"
  # Typing drops the tail of a long multi-language block ("tag not closed", Next greyed out).
  # Paste the whole block from the clipboard: atomic, safe for dashes and CJK. Play also
  # refuses any language the STORE LISTING lacks ("Unsupported language translation found:
  # xx-XX"): strip that block and paste again, up to four times.
  for attempt in 1 2 3 4; do
    s="$(ax_state)" || die "cannot read Chrome before notes"
    i="$(ax_index "$s" "text entry area")"
    [ -n "$i" ] || i="$(ax_index "$s" "text area")"
    [ -n "$i" ] || die "no release-notes field on the page"
    ax_click "$i"; sleep 1
    printf '%s' "$NOTES" | pbcopy
    ax_hot "Cmd+A"; sleep 0.5
    ax_hot "Cmd+V"; sleep 3
    ax_key Tab;     sleep 4
    s="$(ax_state)" || die "cannot read Chrome after notes"
    ax_has "$s" "tag not closed" && die "release notes pasted with an unclosed tag - check $NOTES_FILE"
    ax_has "$s" "Release notes provided for 0 language" && die "release notes did not register"
    bad="$(python3 -c "
import json,re;t=json.load(open('$s'))['result']['snapshot'].get('treeText','')
m=re.search(r'Unsupported language translation found: ([A-Za-z-]+)',t);print(m.group(1) if m else '')")"
    [ -z "$bad" ] && break
    log "Play refuses release notes for $bad (not a store-listing language) - dropping that block"
    NOTES="$(printf '%s' "$NOTES" | python3 -c "
import re,sys;print(re.sub(r'<$bad>.*?</$bad>\\s*','',sys.stdin.read(),flags=re.S).rstrip())")"
  done
else
  log "no notes file given - leaving release notes empty"
fi

# ---- 5. review --------------------------------------------------------------
# The tree labels a greyed-out button "button (disabled) Next"; wait for the live one.
for i in $(seq 1 10); do
  s="$(ax_state)" && ax_has "$s" "button Next" && break
  sleep 3
done
click_label "button Next" "Next"
sleep 8

# Surface warnings/errors rather than clicking past them.
s="$(ax_state)" || die "cannot read the review page"
python3 - "$s" <<'PY'
import json,sys,re
t=json.load(open(sys.argv[1]))['result']['snapshot'].get('treeText','')
for l in t.splitlines():
    s=l.strip()
    if re.search(r'\b(Error|Warning|Warnings|no longer supports|deobfuscation|16 KB)\b', s):
        print('   REVIEW:', s[:160])
PY
# The review page ALWAYS carries the heading "Errors, warnings and messages": count the errors
# from the count line ("N Error"/"N Errors"), never from the heading.
ERRN="$(python3 -c "
import json,re;t=json.load(open('$s'))['result']['snapshot'].get('treeText','')
m=re.search(r'text (\\d+) Errors?\\b',t);print(m.group(1) if m else '0')")"
if [ "$ERRN" != "0" ]; then
  die "Play reported $ERRN ERROR(S) on this release - not publishing. Read the console."
fi

# The page must be the asked track's: refuse before any Save when it is not (bin/store-check-track.py:
# the page heading or the address-bar path, never the menu; no evidence at all also refuses).
check_track "review page"

# ---- 6. publish -------------------------------------------------------------
if [ "${PLAY_PUBLISH:-1}" != "1" ]; then
  log "PLAY_PUBLISH=0 - stopping with the release staged but unpublished"; exit 0
fi
# Production with managed publishing ON: the review page ends in "Save" ("changes will be
# saved in Publishing overview, ready for you to send for review"). Save, go to the overview
# and stop: the "Submit N change(s) for review" click is driven next, and the final Publish
# after approval is the owner's word, every time.
s="$(ax_state)" || die "cannot read the review page"
if ax_has "$s" "ready for you to send for review"; then
  [ "$TRACK" = "production" ] || die "the page offers the managed-publishing Save on the $TRACK track - not saving"
  click_label "button Save" "Save (managed publishing)"
  sleep 6
  s="$(ax_state)"
  ax_has "$s" "Your change has been saved" || die "Save did not confirm - check Play Console"
  click_label "button Go to overview" "Go to overview"
  log "SAVED under managed publishing - now on Publishing overview ($OVERVIEW); submit the change for review"
  exit 0
fi
click_label "button Save and publish" "Save and publish"
sleep 3
# A confirm dialog ("Publish change on Google Play?") repeats the same button label: the
# dialog's button is the LAST match, the page's is the first.
s="$(ax_state)" || true
if ax_has "$s" "Publish change on Google Play"; then
  click_label "button Save and publish" "confirm Save and publish (the dialog's)" last
fi
sleep 12

# ---- 7. prove it ------------------------------------------------------------
s="$(ax_state)" || die "cannot verify - check the console yourself"
# PLAY_RELEASE_NAME (e.g. the "N (X.Y.Z)" name): when set it must be on screen too.
if ax_has "$s" "Available to" && { [ -z "${PLAY_RELEASE_NAME:-}" ] || ax_has "$s" "$PLAY_RELEASE_NAME"; }; then
  log "PUBLISHED to $TRACK"
  python3 - "$s" <<'PY'
import json,sys
t=json.load(open(sys.argv[1]))['result']['snapshot'].get('treeText','')
for l in t.splitlines():
    if 'Latest release' in l or 'Released on' in l: print('   ', l.strip()[:160])
PY
else
  die "publish not confirmed on screen - check Play Console"
fi
