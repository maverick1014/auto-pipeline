#!/usr/bin/env bash
# Assemble one spec page from the shared parts and a body file.
# Usage: build.sh [--stub] "<Title>" <body.html> <out.html> [part ...]
#   --stub (first argument, optional): puts <script> + stub.js + </script> right after <body>, before the body file (a check copy only)
#   body.html: the page's own <style> (optional) + <main>...</main> + its own scripts.
#   parts (js, added after the body in the order given): tabs views decisions tests components find
#   Brand colour: brand_color=#rrggbb in agent_repo.conf at the root of the git repo
#   you run this in (last line wins); unset or invalid keeps the standard blue.
#   A valid brand_color also sets --brand-ink, --brand-tint (light and dark) and --on-brand-ink.
#   Exit 2 on a bad call, a part named twice included (nothing is written).
set -euo pipefail
P="$(cd "$(dirname "$0")/parts" && pwd)"
KNOWN="tabs views decisions tests components find"

stub=0
if [ "${1:-}" = "--stub" ]; then stub=1; shift; fi
if [ "$#" -lt 3 ]; then
  echo "build.sh: usage: build.sh [--stub] \"<Title>\" <body.html> <out.html> [part ...] (parts: $KNOWN)" >&2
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

# brand colour block (empty when unset or invalid): see brand-css.sh
brandcss="$("$(dirname "$0")/brand-css.sh")"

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
  if [ -n "$brandcss" ]; then printf '%s\n' "$brandcss"; fi
  printf '</style>\n</head>\n<body>\n'
  if [ "$stub" -eq 1 ]; then printf '<script>\n'; cat "$(dirname "$0")/stub.js"; printf '</script>\n'; fi
  cat "$body"; printf '\n'
  for s in "$@"; do cat "$P/$s.js"; printf '\n'; done
  printf '</body>\n</html>\n'
} > "$tmp"
chmod 644 "$tmp"
mv "$tmp" "$out"
trap - EXIT
echo "built $out ($(wc -c < "$out" | tr -d ' ') bytes)"
