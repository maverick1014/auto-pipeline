#!/usr/bin/env bash
# agent-disk-clean.sh — the weekly laptop disk cleanup (macOS only). A script, never an agent.
#
#   agent-disk-clean.sh [--dry-run]   default: print what it would delete, with sizes and the total; deletes nothing
#   agent-disk-clean.sh --run         do the cleanup; one line of the result goes to the machine log
#   agent-disk-clean.sh --install [--weekday 0-6] [--time HH:MM]
#                                     copy this script and agent_disk_clean.py to $HOME/.local/bin and load a weekly
#                                     launchd job (default Sunday 03:00; launchd runs a missed slot at the next wake)
#   agent-disk-clean.sh --uninstall   unload the job, remove the plist and the copies
#   agent-disk-clean.sh --status      installed or not, and the last run line
#
# Safe set only: unused iOS simulator runtimes, ~/.gradle/caches/<version> and build-cache-1, the swiftpm cache,
# `brew cleanup -s`. Never repo build/ folders, git repos, Android NDKs, ~/.claude, Xcode Archives, the Chrome
# profile, ~/.cache/cf-build-flutter, ~/development/flutter. Log: ~/.claude/agent-disk-clean.jsonl
# (AGENT_DISK_CLEAN_LOG). `agent-file.sh ceo board` shows its last line. Logic: agent_disk_clean.py.
case "$0" in */*) _dd=${0%/*};; *) _dd=.;; esac
exec python3 "$(cd "${_dd:-/}" && pwd -P)/agent_disk_clean.py" "$@"
