#!/usr/bin/env bash
# Assemble one spec page from the shared parts and a body file.
# Usage: build.sh "<Title>" <body.html> <out.html> [part ...]
#   body.html: the page's own <style> (optional) + <main>...</main> + its own scripts.
#   parts (js, added after the body in the order given): tabs views decisions tests components
#   Brand colour: brand_color=#rrggbb in agent_repo.conf at the root of the git repo
#   you run this in (last line wins); unset or invalid keeps the standard blue.
#   A valid brand_color also sets --brand-ink, --brand-tint (light and dark) and --on-brand-ink.
#   Exit 2 on a bad call, a part named twice included (nothing is written).
set -euo pipefail
P="$(cd "$(dirname "$0")/parts" && pwd)"
KNOWN="tabs views decisions tests components"

if [ "$#" -lt 3 ]; then
  echo "build.sh: usage: build.sh \"<Title>\" <body.html> <out.html> [part ...] (parts: $KNOWN)" >&2
  exit 2
fi
title="$1"; body="$2"; out="$3"; shift 3
if [ ! -f "$body" ]; then
  echo "build.sh: body file not found: $body" >&2
  exit 2
fi
seen=" "
for s in "$@"; do
  case "$seen" in
    *" $s "*) echo "build.sh: part named twice: $s" >&2; exit 2 ;;
  esac
  seen="$seen$s "
  case " $KNOWN " in
    *" $s "*) ;;
    *) echo "build.sh: unknown part: $s (parts: $KNOWN)" >&2; exit 2 ;;
  esac
  if [ ! -f "$P/$s.js" ]; then
    echo "build.sh: part file missing: $P/$s.js" >&2
    exit 2
  fi
done

# brand colour from the repo's agent_repo.conf
brand=""
root="$(git rev-parse --show-toplevel 2>/dev/null || true)"
if [ -n "$root" ] && [ -f "$root/agent_repo.conf" ]; then
  raw="$(grep -E '^[[:space:]]*brand_color[[:space:]]*=' "$root/agent_repo.conf" | tail -n 1 || true)"
  if [ -n "$raw" ]; then
    val="$(printf '%s' "${raw#*=}" | tr -d '\r' | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
    if printf '%s' "$val" | grep -Eq '^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$'; then
      brand="$(printf '%s' "$val" | tr 'A-F' 'a-f')"
      h="${brand#\#}"
      if [ "${#h}" -eq 3 ]; then h="${h:0:1}${h:0:1}${h:1:1}${h:1:1}${h:2:1}${h:2:1}"; fi
      r=$((16#${h:0:2})); g=$((16#${h:2:2})); b=$((16#${h:4:2}))
      if [ $(( (r*299 + g*587 + b*114) / 1000 )) -ge 150 ]; then on_ink="#14202c"; else on_ink="#ffffff"; fi
    else
      echo "build.sh: brand_color in $root/agent_repo.conf is not a hex colour (#rrggbb); using the standard blue" >&2
    fi
  fi
fi

esc="$(printf '%s' "$title" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g')"
tmp="$(mktemp "$out.XXXXXX")"
trap 'rm -f "$tmp"' EXIT
{
  printf '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
  printf '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
  printf '<title>%s</title>\n' "$esc"
  cat "$P/head.html"
  printf '<style>\n'
  cat "$P/tokens.css"; printf '\n'
  cat "$P/frame.css"; printf '\n'
  cat "$P/components.css"; printf '\n'
  if [ -n "$brand" ]; then
    printf '/* brand_color */\n:root:not(#sp-brand), :root:not(#sp-brand)[data-theme] { --brand: %s; --brand-ink: color-mix(in srgb, %s 80%%, #000); --brand-tint: color-mix(in srgb, %s 8%%, #fff); --on-brand-ink: %s; }\n' "$brand" "$brand" "$brand" "$on_ink"
    dark="--brand-ink: color-mix(in srgb, $brand 55%, #fff); --brand-tint: color-mix(in srgb, $brand 18%, #0f141b); --on-brand-ink: $on_ink;"
    printf ':root:not(#sp-brand)[data-theme="dark"] { %s }\n' "$dark"
    printf '@media (prefers-color-scheme: dark) { :root:not(#sp-brand):not([data-theme="light"]) { %s } }\n' "$dark"
  fi
  printf '</style>\n</head>\n<body>\n'
  cat "$body"; printf '\n'
  for s in "$@"; do cat "$P/$s.js"; printf '\n'; done
  printf '</body>\n</html>\n'
} > "$tmp"
mv "$tmp" "$out"
trap - EXIT
echo "built $out ($(wc -c < "$out" | tr -d ' ') bytes)"
