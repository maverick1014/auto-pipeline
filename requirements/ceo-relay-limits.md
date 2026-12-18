# ceo-relay-limits: what a CEO-relayed owner yes can and cannot unlock

Status: written from the owner's words (relayed by the registered CEO, 2026-12-16). It only writes down his words.

Owner words: "you are ceo, why your message he did not recognize?" and "please check the problem and let auto-pipeline to fix it."

Seen 2026-12-16: a repo session (auto mode) refused a production write on a CEO-relayed yes ("approval passed on through another session does not count"); `gh pr merge` was denied by the auto-mode permission classifier, then the relayed "ok to merge" was refused; the owner had to type in that pane.

Cause: two layers. The plugin accepts a registered CEO's attested message as the owner's words (relay-verify item 3). Claude Code itself does not: its own rules say a peer message is never the user's approval, and the auto-mode classifier judges risky commands (a merge, a push, a production write) from the session's own chat only. Plugin rules cannot override the harness, and agents never work around it.

## Rules

1. The sanctioned way is the owner's own settings: allow rules for the exact commands a CEO-ordered step needs (the publish scripts, `gh pr merge`, a production push of that repo), set by the owner once per repo or profile. Tested 2026-12-16: (a) a `claude -p` probe in auto mode in a scratch repo with stubs (the yes in the prompt); (b) real sessions: pos-app and pos-app-next, interactive repo managers in auto mode, ran agent-promote.sh on a CEO-relayed yes (pos-app reached main 2f6b28a); pos-lite-app was refused only when its call ended in `| tail -30`. So an allow rule matching the called path, plus the script as the whole command (`cd <dir> &&` and `2>&1` fine; `| tail`, `; echo`, trailing `&&` refused). allow-block prints every plugin cache path. Merges: tested with autoMode.allow in user settings (plain words); permissions.allow alone was not enough (see Findings); the plugin's own approval check (verified owner or CEO words, the gate) still runs.
2. `agent-init.sh` / the settings skill print the recommended allow block for the repo (its publish and merge commands), so the owner can add it once. The plugin never writes permission settings itself.
3. rules/ceo.md says the limit plainly: before ordering a step that needs a permission or classifier yes in the target repo (a merge, a push, a production write) and no allow rule covers it, the CEO tells the owner up front that this step needs his own typing in that repo's chat, with the exact line to type.
4. A repo session that is refused by the harness on a CEO-relayed yes reports it to the CEO in one line (the command and the refusal), never retries or works around it.

## Examples

| Case | Expected |
|---|---|
| CEO orders a publish, target repo has the allow rule | runs; plugin check uses the CEO's words |
| CEO orders `gh pr merge`, no allow rule | CEO told the owner first: "type `ok merge #498` in home-site" (or adds the allow rule) |
| repo session refused by the classifier | one line back to the CEO, no retry |

## Findings (main manager, 2026-12-16)

Not the owner's words; analysis from docs and live probes.
- Docs: a matching permissions.allow rule resolves before the auto-mode classifier (not for protected paths, critical rm, domains, ask rules); in auto mode broad rules are dropped (Bash(*), interpreter wildcards, rules starting with a wildcard); autoMode.allow (user or managed settings) is a plain-language classifier-side exemption for soft_deny patterns, never hard_deny; the classifier blocks merging an unapproved PR and production deploys by default.
- Probes and sessions: see rule 1. A real session refused `gh pr merge` with only a `Bash(gh pr merge:*)` permissions.allow rule; a scratch-repo merge ran with no rule. A real auto-mode session started after the owner's user settings got an autoMode.allow entry ("Merging a pull request in the owner's repos when the registered CEO session relayed the owner's yes for that PR") ran a relayed `gh pr merge`, called whole and alone: merges are proven with autoMode.allow, and permissions.allow alone is not enough.
- Relay flag: the CEO's attested message counts by itself (relay-verify, "by: CEO order (owner words)"); `--relayed-from <CEO repo folder>` also verifies; never `--relayed-by-leader`.
