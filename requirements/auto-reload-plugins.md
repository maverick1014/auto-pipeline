# auto-reload-plugins: a session reloads its own plugin at its next idle point

Owner words (2026-12-04, this repo's main manager session, right after he typed /reload-plugins himself): "can you just write a scirpt to auto run the reload plugin skill ?"

Today a session on an older plugin gets the STALE PLUGIN line, and the human must type `/reload-plugins` (rules/traps.md W16). After this task, a session inside an Orca pane types it into its own pane by itself, at its next idle point. The human types nothing.

## Proven first (2026-12-04, main manager session, laptop)

A background script in this session's own pane (`$ORCA_TERMINAL_HANDLE`): `orca terminal wait --for tui-idle` was satisfied 3 s after the turn ended (not during the turn). `orca terminal read` showed the input box as a lone `❯` line between two `─` rules. `orca terminal send --text "/reload-plugins" --enter` ran it: the pane showed `❯ /reload-plugins` and `⎿ Reloaded: 3 plugins · ...`.

## What ships

- `bin/agent-reload.sh self`: starts one detached waiter for this pane (`$ORCA_TERMINAL_HANDLE`) and returns at once. The waiter:
  1. `orca terminal wait --terminal <h> --for tui-idle`;
  2. reads the pane; sends only when the input box is a lone `❯` (the human types nothing, no menu, no permission dialog, no queued text). Anything else, including a tail it cannot parse: no send, wait 30 s, try again; give up after 60 min with one log line (fail closed);
  3. sends `/reload-plugins` with Enter, then reads the pane for the `Reloaded:` line and logs `sent` or `sent, not confirmed`.
  - One waiter per pane: a second `self` while one lives prints `RELOAD: already waiting` and starts nothing.
  - Not in an Orca pane (no `$ORCA_TERMINAL_HANDLE` or no `orca` command): one line `RELOAD: not in an Orca pane: type /reload-plugins`, exit 1, nothing started.
  - The log is one line per event, in the project's git dir (like agent_stale_<sid>), never in the repo tree.
- `bin/agent-version.sh hook`: when it prints the STALE PLUGIN line, it also runs `agent-reload.sh self`. The line then says the session reloads itself at the next idle point; outside Orca it keeps "Type /reload-plugins".
- The fallback that W16 promises but cannot fire today (the hook prints once per session per version): when the reload was sent for version N and the session still runs older than N at a later prompt, the hook prints once: `STALE PLUGIN: the auto reload to N did not take: restart with claude --resume <sid>`.
- bash 3.2 clean (no declare -A, mapfile, ${x,,}). The hook still never fails the prompt (exit 0, no output on its own error).
- Text: rules/traps.md W16 (the two STALE lines: the session reloads itself in Orca; the human types it elsewhere; restart only on the "did not take" line), rules/map.md (one line for agent-reload.sh), bin/agent_update.py ("run /reload-plugins to apply" -> sessions in Orca reload themselves at their next idle point; elsewhere type /reload-plugins).

## Examples (EXAMPLES TEST, with a stub `orca` on PATH that records its calls)

1. No `$ORCA_TERMINAL_HANDLE`: `agent-reload.sh self` exits 1 with the one `not in an Orca pane` line; the stub is never called.
2. Stub wait satisfied, stub read tail ends with `─── name ─`, `❯`, `───`: exactly one send, text `/reload-plugins`, with --enter; the log says `sent`.
3. The human has typed a draft: real Orca's read shows the box as a lone `❯` and puts the text in `result.terminal.draft` (found by the reviewer on 2026-12-04 in orcad-server.js and on a live pane). Stub read with a lone `❯` box and `"draft":"hello"`: no send. The old shape `❯ hello` in the box: no send too. With the try limit set to 1 for the test, the waiter ends with a log line `input box not empty`. A read whose `source` is not `screen`: no send.
4. Stub read shows a permission dialog (`❯ 1. Yes` with no lone `❯` box line): no send.
5. A second `self` for the same handle while the first waiter lives: `RELOAD: already waiting`, the stub sees one waiter only.
6. Stub wait fails (exit 1 or a timeout): no send, one log line, the waiter ends.
7. `agent-version.sh hook` with a stale running version and a stub orca: the STALE line says it reloads itself, and agent-reload.sh self ran once. Not stale: nothing started, no line.
8. Stale again at a later prompt after a reload was sent for the same newest version: the hook prints the `did not take: restart with claude --resume <sid>` line once; a third prompt prints nothing.
9. `bash -n` under /bin/bash passes for agent-reload.sh; it uses none of declare -A, mapfile, ${x,,}.

## Not in scope

- Reloading another session's pane (each session reloads itself; the main manager never manages other repos' sessions).
- Sessions outside Orca (plain terminal, cloud): they keep the typed `/reload-plugins`.
