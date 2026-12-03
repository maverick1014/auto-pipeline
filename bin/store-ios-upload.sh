#!/usr/bin/env bash
# =============================================================================
# store-ios-upload.sh — deliver an App Store IPA to App Store Connect through the
# Transporter app, with no new credentials. The general form of a script proven
# on one app. Run on the laptop that holds the signing account.
#
# Every app value is a repo fact in agent_repo.conf (never in this file):
#   store_app_dir        the Flutter app folder (default .), relative to the folder of agent_repo.conf
#   store_build_args     extra build flags for --build, e.g. --dart-define=KEY=value
#   store_ios_bundle     the bundle id (checked against the IPA)
#   store_ios_apple_id   the App Store Connect app (Apple) id
#   store_ios_team       the team id (checked against DistributionSummary.plist when it is there)
# A missing fact stops the script with one line that names it.
#
# WHY TRANSPORTER AND NOT altool: `xcrun altool --upload-app` needs an App Store
# Connect API key (an owner account-settings action: an agent never creates one).
# Transporter is already signed in on the machine. If an API key ever exists,
# prefer altool and drop the UI half of this script.
#
# EVERY UPLOAD BURNS A BUILD NUMBER, FOREVER. Apple never lets a build number be
# reused. Bump pubspec.yaml (X.Y.Z+N) before every delivery, never test-deliver
# a throwaway build, and know that a released marketing version cannot take a new build.
#
# USAGE
#   store-ios-upload.sh [--build] [--dry-run] [path-to.ipa]
#     no path   the newest <store_app_dir>/build/ios/ipa/*.ipa (none: exit 1)
#     --build   first run: flutter build ipa --release <store_build_args> --obfuscate --split-debug-info=build/symbols-ios
#     --dry-run print the IPA and the facts and stop: no Transporter, no tool call
#   IOS_DELIVER=0   load the package into Transporter and stop before DELIVER
#   IOS_DELIVER_X / IOS_DELIVER_Y  the DELIVER button, in window coordinates (default 661 180)
#   STORE_CONF      the agent_repo.conf to read (default: the git top level, else the current folder)
#
# bash 3.2 (macOS): no declare -A, mapfile or ${x,,}.
# =============================================================================
set -uo pipefail

log () { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
die () { echo "FATAL: $*" >&2; exit 1; }

# ---- repo facts -------------------------------------------------------------
if [ -n "${STORE_CONF:-}" ]; then
  CONF="$STORE_CONF"
else
  _top="$(git rev-parse --show-toplevel 2>/dev/null)" || _top="$PWD"
  CONF="$_top/agent_repo.conf"
fi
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
need_facts () {
  local k miss=""
  for k in "$@"; do [ -n "$(fact "$k")" ] || miss="$miss $k"; done
  [ -z "$miss" ] || die "missing repo fact(s) in $CONF:$miss"
}

# ---- arguments --------------------------------------------------------------
DRY=0; BUILD=0; IPA=""
case "${STORE_DRY_RUN:-0}" in 1) DRY=1 ;; esac
for _a in "$@"; do
  case "$_a" in
    --dry-run) DRY=1 ;;
    --build)   BUILD=1 ;;
    -h|--help) sed -n '2,36p' "$0"; exit 0 ;;
    -*) die "unknown flag: $_a" ;;
    *) IPA="$_a" ;;
  esac
done

CONF_DIR="$(cd "$(dirname "$CONF")" 2>/dev/null && pwd)" || CONF_DIR="$PWD"
APPDIR_FACT="$(fact store_app_dir .)"
case "$APPDIR_FACT" in /*) APPDIR="$APPDIR_FACT" ;; *) APPDIR="$CONF_DIR/$APPDIR_FACT" ;; esac
APPDIR="${APPDIR%/.}"
IPA_DIR="$APPDIR/build/ios/ipa"

# ---- 1. the IPA -------------------------------------------------------------
if [ "$BUILD" = "1" ] && [ -z "$IPA" ]; then
  if [ "$DRY" = "1" ]; then
    log "dry run: would build in $APPDIR (flutter build ipa --release $(fact store_build_args) --obfuscate --split-debug-info=build/symbols-ios)"
  else
    log "building a release IPA (this signs for App Store)"
    # --obfuscate needs --split-debug-info; build/symbols-ios decodes a Dart trace from this build:
    # commit it under store_symbols_dir (default crash-symbols) per version.
    # shellcheck disable=SC2046
    ( cd "$APPDIR" && flutter build ipa --release $(fact store_build_args) \
        --obfuscate --split-debug-info=build/symbols-ios ) || die "flutter build ipa failed"
  fi
fi
if [ -z "$IPA" ]; then
  IPA="$(ls -1t "$IPA_DIR"/*.ipa 2>/dev/null | head -1)"
  [ -n "$IPA" ] || die "no IPA under $IPA_DIR (build it first, or pass the path, or use --build)"
fi
[ -f "$IPA" ] || die "no such IPA: $IPA"
IPA="$(cd "$(dirname "$IPA")" && pwd)/$(basename "$IPA")"

need_facts store_ios_bundle store_ios_apple_id store_ios_team
BUNDLE="$(fact store_ios_bundle)"
APPLE_ID="$(fact store_ios_apple_id)"
TEAM="$(fact store_ios_team)"

log "IPA     : $IPA ($(du -h "$IPA" | cut -f1))"
log "bundle  : $BUNDLE   apple id: $APPLE_ID   team: $TEAM"

# The bundle id inside the IPA must be the fact: a wrong app burns a build number for nothing.
# An IPA that cannot be read here (not a zip, no plist) is skipped, never failed.
if command -v unzip >/dev/null 2>&1; then
  _got="$(unzip -p "$IPA" 'Payload/*.app/Info.plist' 2>/dev/null | python3 -c "
import plistlib,sys
try: print(plistlib.loads(sys.stdin.buffer.read()).get('CFBundleIdentifier',''))
except Exception: pass" 2>/dev/null)"
  if [ -n "$_got" ] && [ "$_got" != "$BUNDLE" ]; then
    die "the IPA's bundle id is $_got, the fact store_ios_bundle says $BUNDLE"
  fi
fi

# Show what is inside, so the build number is never a surprise.
if [ -f "$IPA_DIR/DistributionSummary.plist" ]; then
  python3 - "$IPA_DIR/DistributionSummary.plist" "$TEAM" <<'PY'
import plistlib,sys
d=plistlib.load(open(sys.argv[1],'rb'))
for k,v in d.items():
    for it in v:
        t=it.get('team',{}) or {}
        flag='' if sys.argv[2] in (t.get('id'), t.get('name'), None) else '   <- not the team in store_ios_team'
        print("   %s: version %s build %s team %s profile %s%s" % (k, it.get('versionNumber'), it.get('buildNumber'),
              t.get('name'), (it.get('profile',{}) or {}).get('name'), flag))
PY
fi

if [ "$DRY" = "1" ]; then
  log "dry run: Transporter not opened"
  exit 0
fi

# ---- 2. Transporter, signed in ---------------------------------------------
APP="Transporter"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT

ax () {   # ax <subcommand> [args...] -> "True ..." on success
  orca computer "$@" --app "$APP" --restore-window --no-screenshot --json 2>&1 \
    | python3 -c "import json,sys;d=json.load(sys.stdin);print(d.get('ok'),d.get('error',{}).get('message','')[:120])"
}
ax_state () {   # snapshot with retries; prints the json path
  local out="$TMP/tr.json" i
  for i in 1 2 3 4 5; do
    orca computer get-app-state --app "$APP" --restore-window --json >"$out" 2>&1
    python3 -c "import json,sys;sys.exit(0 if json.load(open('$out')).get('ok') else 1)" \
      && { echo "$out"; return 0; }
    sleep 2
  done
  return 1
}
ax_shot () { python3 -c "import json;print(json.load(open('$1'))['result'].get('screenshot',{}).get('path',''))"; }
ax_tree () { python3 -c "import json;print(json.load(open('$1'))['result']['snapshot'].get('treeText',''))"; }

orca computer permissions --json 2>/dev/null \
  | grep -q '"status": *"granted"' || die "grant Orca accessibility: orca computer permissions"

log "opening Transporter with the package"
open -a "$APP"; sleep 10
s="$(ax_state)" || die "Transporter did not become readable"
ax_tree "$s" | grep -q '@' || die "Transporter shows no signed-in Apple ID - the owner must sign in"

# `open -a Transporter <ipa>` adds the package with no file dialog.
open -a "$APP" "$IPA"

# ---- 3. wait for Transporter to validate ------------------------------------
log "waiting for the package to load and validate"
sleep 30
s="$(ax_state)" || die "cannot read Transporter after load"
log "screenshot: $(ax_shot "$s")"

# ---- 4. DELIVER -------------------------------------------------------------
# Transporter's rows are NOT exposed to accessibility (the tree shows only "Add Package"):
# DELIVER is clicked by COORDINATE. coordinateSpace is "window" and a screenshot is scale 2,
# so window_xy = screenshot_xy / 2. Check the screenshot above before trusting the default.
if [ "${IOS_DELIVER:-1}" != "1" ]; then
  log "IOS_DELIVER=0 - package loaded, stopping before DELIVER"; exit 0
fi
DX="${IOS_DELIVER_X:-661}"; DY="${IOS_DELIVER_Y:-180}"
log "clicking DELIVER at window ($DX,$DY) - verify against the screenshot above"
ax click --x "$DX" --y "$DY" | grep -q '^True' || die "DELIVER click failed"

# ---- 5. prove it ------------------------------------------------------------
# Success = the row reads DELIVERED and "THE APP HAS FINISHED PROCESSING" - not the progress bar.
log "waiting for delivery"
sleep 120
s="$(ax_state)" || die "cannot verify - open Transporter and look"
log "final screenshot: $(ax_shot "$s")"
log "Read that screenshot. Success: the row is DELIVERED and says the app has finished processing."
