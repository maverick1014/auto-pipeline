---
name: design-plan
description: Plan or rethink a design from the real flow, then ask the owner numbered questions with options and a recommendation. Use when the human asks to rethink, redesign, think again or plan the design.
---
# /design-plan — plan from the flow, not from the owner's idea (owner 2026-12-01)

Origin (shop-app, typed 2026-11-30 15:06): "you dont consider my own idea first. You just base on the flow and think will do." and "then cannot make use the result of 25 nov as the prove that migration no problem ya. because that on is only migrate those company alreayd being verified as no problem"

Words to the human: the Language setting.

1. Map the flow from the real source (code, data, docs): who does what, with which data, in which order. More than a few steps: draw it with the `flow-diagram` skill.
2. The questions come from that flow, never framed on the owner's own proposal.
3. Each question lists its options from the flow. The owner's proposal is one labelled option, weighed on the same points as the others.
4. Every recommendation names its evidence. A trial or sample says what it covers and what it leaves out. Pre-checked or hand-picked data never proves the general case: name the run that would (an unchecked or random sample, or all).
5. Output: numbered questions, each with its options and a recommendation (zh `建议`, en `Recommendation`). Many questions: the `question` skill's page. End with a decide section (`rules/human.md` shape).
- An Artifact page made here follows the `spec-page` skill (type, frame, build); its rules live there only.
