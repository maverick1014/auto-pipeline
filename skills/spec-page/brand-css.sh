#!/usr/bin/env bash
# Print the brand-colour CSS block for a spec page, or nothing.
# Usage: brand-css.sh [dir]   (dir: any folder inside the repo; default the current folder)
#   Reads brand_color=#rrggbb from agent_repo.conf at the root of that git repo (last line wins).
#   Unset: prints nothing. Invalid: one warning on stderr, prints nothing (the standard blue stays).
#   Used by build.sh and by the question page writer, so the rule exists once.
set -euo pipefail
dir="${1:-.}"
root="$(cd "$dir" && git rev-parse --show-toplevel 2>/dev/null || true)"
[ -n "$root" ] && [ -f "$root/agent_repo.conf" ] || exit 0
raw="$(grep -E '^[[:space:]]*brand_color[[:space:]]*=' "$root/agent_repo.conf" | tail -n 1 || true)"
[ -n "$raw" ] || exit 0
val="$(printf '%s' "${raw#*=}" | tr -d '\r' | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
if ! printf '%s' "$val" | grep -Eq '^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$'; then
  echo "build.sh: brand_color in $root/agent_repo.conf is not a hex colour (#rrggbb); using the standard blue" >&2
  exit 0
fi
brand="$(printf '%s' "$val" | tr 'A-F' 'a-f')"
h="${brand#\#}"
if [ "${#h}" -eq 3 ]; then h="${h:0:1}${h:0:1}${h:1:1}${h:1:1}${h:2:1}${h:2:1}"; fi
r=$((16#${h:0:2})); g=$((16#${h:2:2})); b=$((16#${h:4:2}))
br=$(( (r*299 + g*587 + b*114) / 1000 ))
if [ "$br" -ge 60 ]; then share=55; else share=35; fi
if [ $(( (r*299 + g*587 + b*114) / 1000 )) -ge 150 ]; then on_ink="#14202c"; else on_ink="#ffffff"; fi
printf '/* brand_color */\n:root:not(#sp-brand), :root:not(#sp-brand)[data-theme] { --brand: %s; --brand-ink: color-mix(in srgb, %s 80%%, #000); --brand-tint: color-mix(in srgb, %s 8%%, #fff); --on-brand-ink: %s; }\n' "$brand" "$brand" "$brand" "$on_ink"
dark="--brand-ink: color-mix(in srgb, $brand ${share}%, #fff); --brand-tint: color-mix(in srgb, $brand 18%, #0f141b); --on-brand-ink: $on_ink;"
printf ':root:not(#sp-brand)[data-theme="dark"] { %s }\n' "$dark"
printf '@media (prefers-color-scheme: dark) { :root:not(#sp-brand):not([data-theme="light"]) { %s } }\n' "$dark"
