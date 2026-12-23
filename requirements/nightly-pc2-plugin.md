# nightly-pc2-plugin

Owner 2026-12-23 (audit page https://claude.ai/artifact/QTu5oDSjfG9SLf6VVvNrtQ, answered): a nightly full run on pc2 for this repo only (about 8 min, 900 MB); other repos stay off.

## Change (repo facts only, no code)
- agent_repo.conf: `nightly_auto=on`, `full_run_where=remote` (the full run goes only to the connected machine, pc2).
- Other repos keep their own `nightly_auto` (default off): nothing changes there.

## Examples
- After 22:00 with no heavy test running, the watch's housekeep pass starts this repo's nightly on pc2.
- pc2 has no room: the run waits, it never falls back to the laptop.
