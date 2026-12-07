#!/usr/bin/env bash
# agent-rules-sessions.sh — which rule docs agents really loaded and read (requirements/repo-rules.md, checks 2 and 3).
# Local only: reads the load log (the InstructionsLoaded hook, bin/agent-rules-loaded.sh) and this repo's session
# transcripts under $CLAUDE_CONFIG_DIR (else ~/.claude)/projects. Reports hold counts, short session ids and
# repo-relative paths only: no prompt text, no user name, no home path.
usage() {
  cat <<'USAGE'
usage: agent-rules-sessions.sh loads [--root <dir>]
       agent-rules-sessions.sh sessions [--last N] [--root <dir>]

loads      each rule doc of the repo (CLAUDE.md, AGENTS.md, ARCHITECTURE.md, UI_STANDARD.md, CODING_STANDARDS.md,
           GLOSSARY.md, docs/adr/*.md, .claude/rules/*.md, nested CLAUDE.md) with its load count and reasons
           from the log; a doc never loaded says `never loaded`.
sessions   the last N session transcripts (default 20): per scoped doc, how many sessions edited in scope before
           the doc was read or loaded. UI_STANDARD.md scope = ui_paths of agent_repo.conf; ARCHITECTURE.md scope =
           any code edit; docs/adr/*.md scope = the paths the ADR names in backticks. A Bash read
           (cat, sed, grep, ...) naming a doc counts as a read (heuristic). Reading a doc is not obeying it: check 4 grades the result.
--root     the repo (default: the repo of the current directory).
USAGE
}
case "$0" in */*) D="${0%/*}";; *) D=".";; esac
case "${1:-}" in
  -h|--help) usage; exit 0;;
  loads|sessions)
    command -v python3 >/dev/null 2>&1 || { echo "agent-rules-sessions.sh: python3 is needed" >&2; exit 2; }
    exec python3 -I "$D/agent_rules_sessions.py" "$@";;
  *) usage >&2; exit 2;;
esac
