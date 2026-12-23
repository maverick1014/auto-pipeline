# rules-slim-third

Owner 2026-12-23, audit page https://claude.ai/artifact/QTu5oDSjfG9SLf6VVvNrtQ, decision 4 "Slim the rules to one third": Approve.
Proposal approved: "keep a rule only where an agent must judge something"; "a rule that a script or hook already enforces leaves the reading list, and the script's own error message teaches it"; "Target: under one third of today's rule lines".

## Change
- Baseline: the rule lines agents read (PRINCIPLES.md + rules/*.md), counted at the task start (about 780 at the audit; measure again, by the same count the audit used, and state both).
- Target: under one third of the baseline, same meaning.
- A line a script or hook enforces leaves the rule text; the script's refusal message must name what to do (check each one: the message exists and says it; a message that does not is fixed in the script, one line).
- Each remaining rule is read at the step that needs it (the "Read when" lines), not up front.
- A table `requirements/rules-slim-third-map.md`: every old rule line -> its new place, or "enforced by <script>: <message>", or "dropped: <why>". A reviewer checks the table against the old text.
- Rules whose meaning changed or that are dropped without an enforcing script: listed for the owner, not applied until he answers.
- Tests: rule-wording only (no EXAMPLES TEST); the guard tests (test_rules_text, test_rules_structure) stay green, a guard test that only pins old wording is rubbish (W20) and goes.

## Examples
- "agent_*.txt are written only through bin/agent-file.sh": the guard refuses a direct write with a message naming agent-file.sh -> leaves the text, map row "enforced by agent-guard.sh".
- "Never git reset --hard in the main checkout": stays if no hook refuses it; else enforced row.
- A rule repeated in PRINCIPLES.md and rules/x.md: one place.
