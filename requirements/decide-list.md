# decide-list: owner questions are tracked, never dropped, never renumbered while open

Status: written from the owner's words (relayed by the registered CEO, 2026-12-16). It only writes down his words.

Owner words: "why the 需要你决定 everytime become different already, if not mistaken i got let autopipeline set the rules, the question cannot be remove until i answered it ya, and also the number should not be overlapped. why now you do this ? please check the problem and let auto-pipeline to fix it."

Seen (CEO session, 2026-12-16): an open question asked once and gone from the next reply; three open questions folded into one and renumbered; other replies restarted at 1 while questions were open; the heading varied (待你决定 / 需要你决定 / 要你决定), and a cron prompt text says 需要你决定. Root cause: rules/human.md H3 is text only; nothing tracks owner questions, so each reply rebuilds the list from memory.

## Rules

1. Every question to the owner from a main manager or the CEO is filed first: `agent-file.sh ask "<question>" --rec "<short reply, e.g. ok>"` (or the existing park/questions store, extended). It gets a stable number (Q<n>) that never changes and is never reused while any question is open; when none is open the next ask starts a new set at Q1 (decide-reset, owner 2026-12-16).
2. The decide section is printed by the tool, never written from memory: `agent-file.sh decide` prints the heading (zh `## 要你决定`, en `## To decide`, the Language setting) and every open question by its stable number with its recommendation; "无" / "none" when nothing is open.
3. A question stays open until the owner answers it (`agent-file.sh answer <n> "<his words>"`) or he drops it. It is never removed, merged or renumbered by an agent. Several open questions are never folded into one.
4. A mechanical check: a Stop hook reads the main manager's / CEO's last reply to the human. When questions are open, it flags a reply that has a decide section but leaves out an open question, shows a number that is not the question's own, or uses another heading. Flag = one line back to the session (block the stop once with the reason, never loop); no open questions and no decide section = silent.
5. Every prompt, skill, rule, cron or routine text that says 需要你决定 or 待你决定 says 要你决定 (zh) or To decide (en).

## Examples (become the failing tests)

| Case | Expected |
|---|---|
| ask A, ask B, answer A, ask C | open: Q1? no; Q2 B, Q3 C (numbers kept while B is open) |
| ask A, answer A, ask B | open: Q1 B (nothing open: a new set starts at 1; A stays in the store under its own set id) |
| decide with nothing open | `## 要你决定` then 无 |
| reply with heading 需要你决定 while Q2 open | flagged: wrong heading |
| reply lists Q3 only while Q2, Q3 open | flagged: Q2 missing |
| reply shows "1." for Q2 | flagged: number not its own |
| reply with no decide section and nothing open | silent |

## decide-format (owner 2026-12-17, relayed by the registered CEO)

Owner words: "for this part, i want you to arrange abit, if have a b c selection please make it indent line by line, all togehter very hard to read ya. then for the suggestion one put on the last line and with reason".

`ask "<q>" [--opt "A ..."]... --rec "<choice>" [--why "<reason>"]`; `decide` prints, per question: `**<n>.** <question>` (bold, so Markdown cannot renumber a list with gaps), each option on its own 3-space-indented line, the recommendation as the last line (zh `建议：<choice>，因为 <reason>`, en `Recommendation: <choice>, because <reason>`; no reason: the choice only). No options: question line, then the recommendation line. The old `ask "<q>" --rec "<reply>"` still works. The Stop hook and the owner-yes reading accept the shape; "7A", "7. A" and "7 ok" answer question 7.
