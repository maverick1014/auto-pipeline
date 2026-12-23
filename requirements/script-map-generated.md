# script-map-generated

Owner 2026-12-23 (question 1, answer "C, direct do it"; "done care about the frozen"): the hand-written script list in rules/map.md becomes a list printed from the scripts themselves.

## Change
- New command `agent-file.sh map` (or `bin/agent-map.sh`): prints one row per bin/ script and skill: name, one-line job, from the script's own header docstring/comment (and the skill's description).
- Each script without a usable one-line header gets one (one line each; no other change).
- rules/map.md keeps only its Read when line and one pointer: "which script does a job: run `agent-file.sh map`". Every fact in the old list that is not a script's job (e.g. "rules/ceo.md is read first by the CEO", promote `--paired`) moves to the rule file it belongs to, or to that script's header.
- PRINCIPLES.md "Read when ... which script does a job" points at the command.
- Requirement map requirements/rules-slim-third-map.md: the rules/map.md rows say where each moved.

## Examples
- `agent-file.sh map | grep promote` prints the promote script and its job.
- A new bin/ script with no header: the command prints it with "(no header)" and a test fails (a behaviour test: every bin/ script has a header).
