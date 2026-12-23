# test-purge-standard

Owner 2026-12-23 (audit page https://claude.ai/artifact/QTu5oDSjfG9SLf6VVvNrtQ, "answered all in the artifect", "i choose 1A"):
"I want you use the most stirct attitude to review these tests, ensure in the future no rubbish test will be produce. same for those repo that installed this plugin. So for those unuse thing just brave to delete will do"

## Standard (plugin rule text, rules/tests.md; binds every repo with the plugin)
- Tests first, with a red proof, only for money, permission, approval and gate logic. Other code: a behaviour test when it pays; none for wording.
- A rule-wording change is a doc change: no test run, no EXAMPLES TEST.
- Seconds-long tests run on the laptop.
- Rubbish, never written, deleted when found: word-check tests (assert a phrase is in a rule/skill/doc/page text), internal count pins (a number of lines, rules, entries), doc tests, tests named after a task or fix round, duplicates, tests of removed features, demos.
- Unused code with zero callers is deleted too (brave delete). Requirement docs stay.

## Slices (one deputy at a time)
1. **purge**: delete every test in `requirements/test-purge/pins_delete.json` (707 tests, 48 files; target doc 502, other 81, source 56, page 51, mixed 17). Keep the 60 in `pins_keep.json`. A class or file left empty goes too; helpers left with no caller go too. Then remove zero-caller code found on the way. No other test changes.
2. **detector**: DIFF SCAN flags an added word-check test or count pin in Python, JS/TS and Dart test files (an assert of a string literal being `in` the text of a .md/.html/skill file, or of a literal count of lines/entries). A flag fails DIFF SCAN unless the line carries a reason.
3. **rule text**: the standard above into rules/tests.md and rules/checks.md (EXAMPLES TEST not planned for rule-text changes); /slim-testcase gets a first step "rubbish audit" by this standard.

## Examples
- A test asserting "never git reset" appears in PRINCIPLES.md: rubbish, deleted; a new one is flagged by DIFF SCAN.
- A test that a gate refuses a missing PR REVIEW line: kept.
- A diff changing only rules/*.md wording: no EXAMPLES TEST planned, no test run.
- A test named `test_round3_fix`: rubbish by name; kept only if it checks behaviour, renamed by what it checks.
