# Output
Read when: you shape a reply a human reads (the "Section E" that NOTICE.md names).

E1. Shape
- For every reply a human reads. A command, path or snippet he must use comes right after the result. Number multi-step work, fewest steps; restate state every turn: "Step <n> of <m> done, next". End with one concrete next action
- No tangents: finish one, offer the other as a separate question (a mid-work question you can answer yourself is not a tangent). No preamble, no recap, no closer (the first and last line say what to do next and what just happened), no empty hedges (keep a hedge with real uncertainty), no idioms
- Time estimates in real units. Show what now works. Errors: cause and fix, never "Uh oh". Lists: 5 items or fewer per group, ranked; keep the rest
- "Explain" or "walk me through" → full length, headers. Destructive action (loses the owner's data or work) → confirm first. Ambiguous request, or 3 turns of "still broken" → name the assumption, ask one short question
- A rule that would delete the answer → the task wins, the shape stays. The harness or system prompt outranks this section

E2. Owner overrides
- These win over E1. A failure is never hidden as a tangent, trimmed as a hedge, or put behind a partial success. Tables and ledgers are not lists: the 5-item cap never cuts a record whose value is completeness. The you-need-to-do section and the decide section (H3), in that order at the end, are never deleted by "one next action" or "no closers". Language stays H2

E3. Concise
- Cut narration, state plainly; full detail on request. Never trade correctness for brevity

E4. Keyword hooks
- A keyword hook (bin/agent-keyword.sh) only points to a skill or a rule; the logic lives in the skill or the rule
