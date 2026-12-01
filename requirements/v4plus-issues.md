# v4plus-issues (plugin 0.51.0)

Source: 13 problems with plugin 0.50.0 that the v4-plus main manager recorded, sent here on the owner's verified order
(v4-plus 2026-12-01 09:07 "OK FOR ALL OF THE PLUGIN PROBLEM YOU RECORDED, SEND TO THE AUTO-PIPELINE MANAGER FOR
REVEIW"). Each was checked against the code at 7abb709. One task per row, fast lane, run side by side; the second to
merge resolves the conflict.

| # | Task | Problem (checked) | Fix |
|---|---|---|---|
| 1 | pane-guard | `agent_cleanup.py` `pane_why` closes every pane Orca marks `orphaned`, also a connected one; a pane a script made with `orca terminal create` is a headless pty, so housekeep killed a live task manager (about 4 h lost). The watch already keeps orphaned-but-connected panes (`agent_watch.py:365`) | `do_panes` and `do_remote_panes`: never close a pane that is connected, or whose worktree has an open todo line, or where a live agent runs. `runtime_launch` runs `orca terminal switch --terminal <handle>` after the create. `test_an_orphaned_pane_is_closed` changes: it locks the bug in |
| 2 | watch-no-tm | "not watched: no task manager pane" is a quiet line, never an event; after a pane is killed, `WATCH LOST` never fires | A task with an open todo line that goes from watched (or new) to "no task manager pane" gives one `WATCH LOST <name>: no task manager pane` event, once per loss |
| 3 | nightly-weight | the run weight is written for any exit (`agent_nightly.py:835`, `:1581`, `:1675`), so an exit-75 run stores 0 s and `run_limit` becomes 1200 s: the next real run is killed half way | store a new weight only on exit 0 or a memory stop; any other exit never lowers the stored time or MB (keep `max(old, new)`) |
| 4 | nightly-remote-deps | the remote nightly worktree is made with `--setup skip` and gets no dependency folders; `npx` waits for a "y" until the time limit | new repo key `full_setup_cmd=` (read from the commit like `full_cmd`), run after the checkout and before the run; `npm_config_yes=false` exported, so a missing package fails at once. Never `CI=1` (npx reads it as yes) |
| 5 | nightly-scratch | the local scratch tree is `.git/agent_nightly_wt`; jest ignores any path holding `/.git/`, so it finds no tests. "Full run machine" was NOT dropped by 0.50.0 (the key is there; here it reads maverick-pc2), but `plan` falls back to local without a word | scratch trees outside `.git` (temp dir + a hash of the git dir); one line names why a run that could go remote runs locally |
| 7 | level-data-comments | `data_scripts` matches before the comment check, so a comment-only edit plans DATA CHECK + OWNER SIGN | a modified data script whose diff is comment or whitespace only (`comment_shape`) is text: no DATA CHECK, no OWNER SIGN |
| 8 | level-doc-related | for a changed doc, RELATED TESTS greps raw test files and also matches the bare file stem: a doc named in a comment, or a stem like `README`, selects the full suite | for a doc: search tests with comments blanked (strings kept), match the path or the file name only, not the stem; `tests/test_rules_text.py` stays selected for rule files |
| 9 | task-name-slug | `todo add` takes "POS Variant Sync", the board guard's name pattern refuses it, so no reviewer or merge deputy can start | `todo add` refuses a name outside `[A-Za-z0-9][A-Za-z0-9._-]*` with one line that suggests the slug (`pos-variant-sync`) |
| 10 | takeover-fn | `agent-start.sh --take-over` runs `drop_human_direct` (line 216) before `keep_worktree_copy` is defined (line 1080): "command not found" | define the helpers before the `--take-over` block |
| 6 | sign-with-block | OWNER SIGN planned by DATA CHECK stays after a verified order removes DATA CHECK, and one owner prompt is tied to one action, so the owner answered twice for a one-line comment | owner 2026-12-01 "1a": when the question of one prompt names both `DATA CHECK` and `OWNER SIGN` for the same task, one verified yes covers the DATA CHECK removal and the OWNER SIGN (two claims, same prompt, same question). A question that names only one covers only that one. OWNER SIGN stays never removable; PR REVIEW too |
| 11 | quote-lines | (a) `--owner-quote` refuses a line break, while `agent-owner-order.sh verify` matches across line breaks; (b) a short numbered line ("5. ok") inside a longer answer is refused (short = whole prompt) | (a) the quote's line breaks become spaces (as verify reads them), not a refusal. (b) owner 2026-12-01 "2a": a short quote counts when it equals one whole line of the prompt, that line starts with the number N, the assistant message before it holds a numbered question N, `--question` is that question, and no other line of the same prompt starts with N |
| 12 | rethink-rules | owner correction in v4-plus, typed 2026-11-30 15:06, verified here: "ok i think like this this question ya, you dont consider my own idea first. You just base on the flow and think will do. then cannot make use the result of 25 nov as the prove that migration no problem ya. because that on is only migrate those company alreayd being verified as no problem". It answered a 35-question rethink page framed "step by step exactly along your 9 steps" that cited a 7-company trial (companies checked clean beforehand) as evidence | rule text, his words quoted: (a) when the owner asks to rethink a design, the questions and recommendations come from the flow itself, not framed on his own proposal; his proposal is weighed as one option among them; (b) a trial on pre-checked or hand-picked data is never cited as proof that the general case works; say what the sample covers |

## Examples (tests)

- 1: a connected orphaned pane, an orphaned pane of a worktree with an open todo line, a pane with a live agent: kept. A disconnected pane of a done task: closed, as today.
- 2: open todo task, its pane disappears: one WATCH LOST on that sweep, not again on the next; a task with no todo line: no event.
- 3: exit 75 after 0 s with a stored 3000 s: stays 3000 s, run_limit 6000 s. Exit 0 after 2900 s: 2900 s stored. Memory stop: peak stored.
- 4: `full_setup_cmd=pnpm install --frozen-lockfile` runs before `full_cmd` on the connected machine; none set: nothing extra runs; npx with a missing package fails without a question.
- 5: the local scratch path holds no `/.git/` part; a run with a machine set that goes local prints one line naming why.
- 7: comment-only edit of a data script: no DATA CHECK; one code line changed: DATA CHECK + OWNER SIGN, as today.
- 8: a doc named only in a test comment: that test not selected; a doc named as a string: selected; `rules/*.md` change still selects test_rules_text.
- 9: "POS Variant Sync" refused, the line names `pos-variant-sync`; `plugin-issues-to-ap` accepted.
- 10: `--take-over` prints no "command not found".
- 6: question "1. Skip DATA CHECK and sign OWNER SIGN for t?" + "ok": `todo checks t --remove "DATA CHECK"` and the OWNER SIGN check both accept that prompt; a question naming only DATA CHECK: the sign is refused as today; the same prompt for another task: refused.
- 11: a two-line quote verifies and is stored as one line. Prompt "1. ok\n2. no need\n5. ok" after a message with numbered questions 1, 2, 5: "5. ok" with --question of 5 accepted; "5. ok" when the message had no question 5: refused; a prompt with two lines starting "5.": refused; "ok" (no number) inside a longer prompt: refused as today.
- 12: the two rule lines are in the rule text with his words; test_rules_text and test_rules_structure pass.

Approved by the owner 2026-12-01 ("1a / 2a / 3ok"), except row 12, which waits for his yes after a fuller explanation.

## Not in this batch

- 13 (workers' test runs on the connected machine): a design task with its own requirement doc, 0.52.0.
