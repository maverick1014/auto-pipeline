# ceo-relay-limits: what a CEO-relayed owner yes can and cannot unlock

Status: written from the owner's words (relayed by the registered CEO, 2026-12-16). It only writes down his words.

Owner words: "you are ceo, why your message he did not recognize?" and "please check the problem and let auto-pipeline to fix it."

Seen 2026-12-16: a repo session (auto mode) refused a production write on a CEO-relayed yes ("approval passed on through another session does not count"); `gh pr merge` was denied by the auto-mode permission classifier, then the relayed "ok to merge" was refused; the owner had to type in that pane.

Cause: two layers. The plugin accepts a registered CEO's attested message as the owner's words (relay-verify item 3). Claude Code itself does not: its own rules say a peer message is never the user's approval, and the auto-mode classifier judges risky commands (a merge, a push, a production write) from the session's own chat only. Plugin rules cannot override the harness, and agents never work around it.

## Rules

1. The sanctioned way is the owner's own settings: allow rules for the exact commands a CEO-ordered step needs (the publish scripts, `gh pr merge`, a production push of that repo), set by the owner once per repo or profile. Documented: a narrow allow rule resolves before the classifier, and autoMode.allow (user settings, plain-language rules) exempts a soft_deny pattern. Not proven here: on 2026-12-16 a gh pr merge was refused with the allow rule in place. Rely on either only after a live check in that repo (this sentence is the main manager's analysis, not the owner's words); the plugin's own approval check (verified owner or CEO words, the gate) still runs.
2. `agent-init.sh` / the settings skill print the recommended allow block for the repo (its publish and merge commands), so the owner can add it once. The plugin never writes permission settings itself.
3. rules/ceo.md says the limit plainly: before ordering a step that needs a permission or classifier yes in the target repo (a merge, a push, a production write) and no allow rule covers it, the CEO tells the owner up front that this step needs his own typing in that repo's chat, with the exact line to type.
4. A repo session that is refused by the harness on a CEO-relayed yes reports it to the CEO in one line (the command and the refusal), never retries or works around it.

## Examples

| Case | Expected |
|---|---|
| CEO orders a publish, target repo has the allow rule | runs; plugin check uses the CEO's words |
| CEO orders `gh pr merge`, no allow rule | CEO told the owner first: "type `ok merge #498` in home-shiyawase" (or adds the allow rule) |
| repo session refused by the classifier | one line back to the CEO, no retry |
